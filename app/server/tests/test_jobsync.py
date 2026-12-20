# 用途：pathpilot.jobsync 測試（真實 PostgreSQL，事務內執行後回滾，不影響鏡像數據）。日期：2026-11-30（M1-1）。
import json
import sqlite3

import pytest
from sqlalchemy import text

from pathpilot import jobsync
from pathpilot.db import get_engine

SCHEMA = """
CREATE TABLE jobs (key TEXT PRIMARY KEY, market TEXT, source TEXT, url TEXT, title TEXT, company TEXT,
  location TEXT, date_posted TEXT, salary TEXT, description TEXT, query TEXT,
  first_seen TEXT, last_seen TEXT, ai_title INTEGER, ai_body TEXT);
CREATE TABLE ai_llm (key TEXT PRIMARY KEY, level TEXT, uses TEXT, is_ai_role INTEGER,
  seniority TEXT, years INTEGER, skills TEXT, model TEXT, tokens INTEGER, at TEXT);
CREATE TABLE job_level (key TEXT PRIMARY KEY, title_std TEXT, family TEXT, level TEXT,
  years INTEGER, sal_min REAL, sal_max REAL, currency TEXT, period TEXT, skills TEXT, manages INTEGER,
  model TEXT, tokens INTEGER, at TEXT);
"""
K = "test://jobsync/"


def _job(i, title="平面设计师"):
    return (f"{K}{i}", "內地", "t", f"u{i}", title, "c", "上海", "", "8-12K", "JD", "q",
            "2026-11-30", "2026-11-30", 0, "[]")


@pytest.fixture
def src(tmp_path):
    p = tmp_path / "jobs.sqlite3"
    con = sqlite3.connect(p)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [_job(i) for i in range(4)])
    skills = [{"skill": "AI 出圖", "level": "必需", "evidence": "use Midjourney", "evidence_zh": "使用 Midjourney"}]
    con.execute("INSERT INTO ai_llm VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"{K}0", "必需", json.dumps(["AI 出圖"]), 0, "中級", 3, json.dumps(skills, ensure_ascii=False),
                 "m", 10, "2026-11-30T00:00:00"))
    con.execute("INSERT INTO job_level VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f"{K}0", "平面设计师", "设计", "中级", 3, 8000.0, 12000.0, "CNY", "month", '["PS"]', 0, "m", 10, "x"))
    con.commit()
    con.close()
    return p


@pytest.fixture
def conn():
    """事務連接：測試結束回滾；先清空鏡像表（事務內），使測試只看到自己的數據。"""
    c = get_engine().connect()
    tx = c.begin()
    for t in ("src_jobs", "src_ai_llm", "src_job_level"):
        c.execute(text(f"DELETE FROM {t}"))
    yield c
    tx.rollback()
    c.close()


def _count(c, t):
    return c.execute(text(f"SELECT count(*) FROM {t}")).scalar()


def test_initial_then_noop(src, conn):
    r = jobsync.sync_all(src, conn)
    assert r.tables["jobs"].inserted == 4 and r.tables["ai_llm"].inserted == 1
    assert _count(conn, "src_jobs") == 4
    # JSON 欄位成為 JSONB，可按鍵查詢中文翻譯
    zh = conn.execute(text("SELECT skills->0->>'evidence_zh' FROM src_ai_llm")).scalar()
    assert zh == "使用 Midjourney"
    assert conn.execute(text("SELECT sal_max FROM src_job_level")).scalar() == 12000.0
    r2 = jobsync.sync_all(src, conn)
    assert r2.tables["jobs"].unchanged == 4 and r2.tables["jobs"].inserted == r2.tables["jobs"].updated == 0
    assert conn.execute(text("SELECT value FROM app_meta WHERE key='jobs_sync_summary'")).scalar()


def test_update_and_delete(src, conn):
    jobsync.sync_all(src, conn)
    s = sqlite3.connect(src)
    s.execute("UPDATE jobs SET title='视频剪辑师', last_seen='2026-12-01' WHERE key=?", (f"{K}1",))
    s.execute("DELETE FROM jobs WHERE key=?", (f"{K}3",))
    s.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", _job(9))
    s.commit()
    s.close()
    r = jobsync.sync_all(src, conn)
    t = r.tables["jobs"]
    assert (t.inserted, t.updated, t.deleted, t.unchanged) == (1, 1, 1, 2)
    assert conn.execute(text("SELECT title FROM src_jobs WHERE key=:k"), {"k": f"{K}1"}).scalar() == "视频剪辑师"
    assert _count(conn, "src_jobs") == 4


def test_shrink_guard(src, conn):
    jobsync.sync_all(src, conn)
    s = sqlite3.connect(src)
    s.execute("DELETE FROM jobs WHERE key<>?", (f"{K}0",))
    s.commit()
    s.close()
    with pytest.raises(jobsync.SyncAborted):
        jobsync.sync_all(src, conn)
    r = jobsync.sync_all(src, conn, force=True)
    assert r.tables["jobs"].deleted == 3


def test_dry_run_writes_nothing(src, conn):
    r = jobsync.sync_all(src, conn, dry_run=True)
    assert r.tables["jobs"].inserted == 4
    assert _count(conn, "src_jobs") == 0


def test_missing_sqlite(tmp_path, conn):
    with pytest.raises(FileNotFoundError):
        jobsync.sync_all(tmp_path / "nope.sqlite3", conn)


def test_nul_bytes_stripped(src, conn):
    s = sqlite3.connect(src)
    s.execute("UPDATE jobs SET description=?, ai_body=? WHERE key=?", ("a\x00b", '["x\\u0000y"]', f"{K}0"))
    s.commit()
    s.close()
    jobsync.sync_all(src, conn)
    assert conn.execute(text("SELECT description FROM src_jobs WHERE key=:k"), {"k": f"{K}0"}).scalar() == "ab"
    assert conn.execute(text("SELECT ai_body->>0 FROM src_jobs WHERE key=:k"), {"k": f"{K}0"}).scalar() == "xy"
