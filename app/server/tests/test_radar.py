# 用途：前沿技能雷達測試（M17-1，2026-12-20）：詞庫誤判、原句截取、門檻、新詞、漲跌開關、退役週數、重跑覆蓋、過期職缺庫不出快照。
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, func, select

from pathpilot import radar
from pathpilot.db import get_engine
from pathpilot.models import RadarItem, RadarWeek

D = date(2027, 3, 7)  # 週日；該週週一＝3-1


@pytest.fixture()
def conn():
    with get_engine().connect() as c:
        t = c.begin()
        c.execute(delete(RadarWeek))
        yield c
        t.rollback()


class Db:
    """只含雷達用到的欄位的臨時職缺庫。"""

    def __init__(self):
        self.c = sqlite3.connect(":memory:")
        self.c.executescript("CREATE TABLE jobs(key, market, title, company, description, query, first_seen, last_seen);"
                             "CREATE TABLE ai_llm(key, skills); CREATE TABLE job_level(key, skills);"
                             "CREATE TABLE runs(started, market, query, seen);")
        self.n = 0

    def job(self, desc, day=D, market="美國", firm=None, title="AI Engineer", tools=(), skills=(), query="ai"):
        self.n += 1
        k = f"k{self.n}"
        self.c.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)", (k, market, title, firm or f"公司{self.n}", desc, query, day.isoformat(), D.isoformat()))
        if tools:
            self.c.execute("INSERT INTO ai_llm VALUES(?,?)", (k, json.dumps([{"skill": "x", "tools": list(tools)}])))
        if skills:
            self.c.execute("INSERT INTO job_level VALUES(?,?)", (k, json.dumps(list(skills))))

    def many(self, n, text, **kw):
        for i in range(n):
            self.job(f"Intro line {self.n}. Must know {text} case {self.n}. Bye.", market=("美國", "英國")[i % 2], **kw)


def _get(items, name, route="*"):
    return next((i for i in items if i["name"] == name and i["route"] == route), None)


@pytest.mark.parametrize("term,text,hit", [
    ("LoRA 微調", "wireless: BLE, LoRa, NFC and firmware", False),
    ("LoRA 微調", "LoRA/SFT fine-tuning of models", True),
    ("LoRA 微調", "熟悉 Stable Diffusion、LoRA", True),
    ("端側 AI", "leverage cutting edge AI to drive value", False),
    ("端側 AI", "build Edge AI products", True),
    ("數字人", "Digital humanitarian response", False),
    ("Runway（視頻）", "the startup has 24 months of runway", False),
    ("Runway（視頻）", "Runway, Pika, Kling", True),
    ("MCP 工具接入", "MCP certified professional", False),
    ("向量數據庫", "a vector database", True),
])
def test_term_false_positives(term, text, hit):
    assert bool(radar.TERM_RE[term].search(text)) is hit


def test_terms_codes_exist_and_quote():
    from pathpilot import skill_seed
    from pathpilot.models import Skill

    assert skill_seed.ROUTES
    with get_engine().connect() as c:
        have = set(c.execute(select(Skill.code)).scalars())
    assert {x for t in radar.TERMS.values() for x in t[1]} <= have
    body = radar.clean(r"First one. We use AI\-enabled **ComfyUI** daily! Last one.")
    assert radar.quote_at(body, body.index("ComfyUI")) == "We use AI-enabled ComfyUI daily!"
    assert radar.clean("要求xff1a;x5c;n会RAG") == "要求：\n会RAG"
    long = "字" * 300 + "剪映" + "尾" * 300
    q = radar.quote_at(long, 300)
    assert "剪映" in q and len(q) <= 160


@pytest.mark.parametrize("firms,markets,quotes,want", [
    (4, 9, 99, "none"), (5, 1, 99, "watch"), (19, 2, 9, "watch"), (5, 2, 10, "trial"), (19, 2, 10, "trial"), (20, 2, 10, "ready"), (99, 1, 99, "watch")])
def test_demand_thresholds(firms, markets, quotes, want):
    assert radar.demand(firms, markets, quotes) == want


def test_snapshot_counts_and_states(conn, monkeypatch):
    monkeypatch.setattr("pathpilot.attempts.skill_question_count", lambda c, code: 1 if code == "D1-1" else 0)
    db = Db()
    db.many(20, "RAG")
    db.many(20, "vLLM")
    db.many(12, "Midjourney")
    for _ in range(12):  # 同一家公司反覆發同一句：只算 1 家、1 條原句
        db.job("We need ComfyUI now.", firm="刷屏公司")
    db.job("RAG RAG RAG.", title="Nurse")  # 不屬於任何路線
    db.job("RAG.", day=D - timedelta(days=181))  # 超出 180 天
    head, items = radar.build(conn, db.c, D)
    assert head["week"] == date(2027, 3, 1) and head["jobs"]["*"] == 64
    rag = _get(items, "RAG 知識庫問答")
    assert (rag["jobs"], rag["firms"], rag["quotes"], rag["markets"], rag["state"]) == (20, 20, 20, {"美國": 10, "英國": 10}, "formal")
    assert rag["routes"] == {"D": 20} and _get(items, "RAG 知識庫問答", "D")["jobs"] == 20
    assert len(rag["evidence"]) == 6 and all("RAG" in e["quote"] for e in rag["evidence"])  # 每地最多 3 條
    assert _get(items, "大模型推理部署（vLLM 等）")["state"] == "ready" and _get(items, "Midjourney")["state"] == "trial"
    comfy = _get(items, "ComfyUI")
    assert (comfy["jobs"], comfy["firms"], comfy["quotes"], comfy["state"]) == (12, 1, 1, "none")


def test_unknown_words_and_new_flag(conn):
    db = Db()
    db.many(6, "Zorblex", tools=["Zorblex", "Claude Code", "Python", "AI tools", "Phantomtool"])
    db.many(4, "Rarething", tools=["rarething"])
    db.many(5, "Skillio", skills=["Skillio", "沟通能力"])
    head, items = radar.build(conn, db.c, D)
    words = {i["name"]: i for i in items if i["kind"] == "word"}
    # 已有、通用、泛稱、原文找不到、不足 5 家、純中文技能名都不列
    assert set(words) == {"zorblex", "skillio"} and not any(w["is_new"] for w in words.values())  # 第一份快照是基準
    radar.save(conn, head, items)
    db.many(6, "Nextbig", tools=["Nextbig"])
    for i in items:
        i["routes"] = {"A": 1, "D": 6, "B": 2}
    assert "| zorblex |  | 6 | 2 | 6 | D、B、A |" in radar.report(head, items)
    words = {i["name"]: i["is_new"] for i in radar.build(conn, db.c, D + timedelta(days=1))[1] if i["kind"] == "word"}
    assert words == {"zorblex": False, "skillio": False, "nextbig": True}


def test_trend_needs_eight_weeks_and_same_queries(conn):
    db = Db()
    for q, days in (("ai", (1, 40)), ("new", (1,))):
        for d in days:
            db.c.execute("INSERT INTO runs VALUES(?,?,?,?)", ((D - timedelta(days=d)).isoformat() + "T02:40:00", "美國", q, 9))
    def add(n, text, day, q="ai"):
        for _ in range(n):
            db.job(f"{text} {db.n}.", day=day, query=q)
    add(40, "RAG", D - timedelta(days=5)); add(60, "other", D - timedelta(days=5))
    add(10, "RAG", D - timedelta(days=40)); add(90, "other", D - timedelta(days=40))
    add(50, "vLLM", D - timedelta(days=5), "new")  # 新加的搜尋詞不參與漲跌
    assert all(i["trend"] is None for i in radar.build(conn, db.c, D)[1])  # 採集不滿 56 天
    db.job("old", day=D - timedelta(days=56))
    items = radar.build(conn, db.c, D)[1]
    assert _get(items, "RAG 知識庫問答")["trend"] == "up" and _get(items, "大模型推理部署（vLLM 等）")["trend"] is None
    assert radar.trend_of(40, 100, 40, 100) == "flat" and radar.trend_of(10, 100, 40, 100) == "down" and radar.trend_of(9, 100, 10, 100) is None


def test_retire_after_twelve_low_weeks(conn):
    db = Db()
    db.many(12, "Midjourney", day=D - timedelta(days=30))  # 近 28 天沒人提，但仍在 180 天內
    for _ in range(100):
        db.job(f"other {db.n}.")
    states = []
    for w in range(13):
        # 每週把「其他」職缺移到當週，模擬採集正常
        day = D + timedelta(weeks=w)
        db.c.execute("UPDATE jobs SET last_seen=?", (day.isoformat(),))
        db.c.execute("UPDATE jobs SET first_seen=? WHERE description LIKE 'other%'", (day.isoformat(),))
        head, items = radar.build(conn, db.c, day)
        radar.save(conn, head, items)
        m = _get(items, "Midjourney")
        states.append((m["state"], m["low_weeks"]))
    assert states[0] == ("trial", 1) and states[10] == ("trial", 11) and states[11] == ("retire", 12) and states[12][0] == "retire"
    db.many(12, "Midjourney", day=day)  # 又有人要了
    assert _get(radar.build(conn, db.c, day)[1], "Midjourney")["state"] == "ready"  # 兩批合計 24 家


def test_low_weeks_not_counted_when_collection_thin(conn):
    db = Db()
    db.many(12, "Midjourney", day=D - timedelta(days=30))
    db.job("other")
    assert _get(radar.build(conn, db.c, D)[1], "Midjourney")["low_weeks"] == 0


def test_rerun_same_week_overwrites_and_report(conn):
    db = Db()
    db.many(6, "RAG")
    for _ in range(2):
        radar.save(conn, *radar.build(conn, db.c, D))
    assert conn.execute(select(func.count()).select_from(RadarWeek)).scalar() == 1
    txt = radar.report(*radar.latest(conn))
    assert "| RAG 知識庫問答 | 6 | 100.0% | 6 | 2 | 6 | — | 觀察 | D1-1 |" in txt


def test_stale_or_empty_db_fails(conn):
    db = Db()
    with pytest.raises(RuntimeError, match="空的"):
        radar.build(conn, db.c, D)
    db.job("RAG")
    with pytest.raises(RuntimeError, match="沒更新"):
        radar.build(conn, db.c, D + timedelta(days=4))
