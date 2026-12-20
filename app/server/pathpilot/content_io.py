# 用途：開源版的建庫和內容包（2026-12-20）。
#   export DIR：把技能樹、已上架題目、平台精選學習鏈接導出為 JSONL（不含用戶數據、職缺原文、待審題、需要媒體文件的找錯題）；
#   init DIR：沒有職缺時補一份虛構的示例職缺，讓「選目標」能走通（頁面標明是示例）；空庫按現行模型建表並標記到最新遷移（歷史遷移帶有會變的種子數據，不能從零重跑），再導入內容；已有表則只做遷移，有題就不再導入。
# 用法：python -m pathpilot.content_io export ../../content ｜ init ../../content
from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

from .db import Base, get_engine
from .opportunity import LEVELS, ROUTES, SAMPLE_SOURCE

# 表名 → 導出條件（按外鍵先後排列）
TABLES = {
    "skill_tiers": "true",
    "skills": "true",
    "question_templates": "code in (select template_code from questions where status = 'approved' and media_status = 'none')",
    "questions": "status = 'approved' and media_status = 'none'",
    "learn_links": "user_id is null and source = 'platform' and status = 'active'",
}
DROP = {"questions": ("gen_tokens", "reviewed_by", "review_note")}  # 內部記錄，不導出


def export(conn: Connection, out: Path) -> dict:
    """導出到 out/<表>.jsonl；返回各表行數。"""
    out.mkdir(parents=True, exist_ok=True)
    n = {}
    for t, cond in TABLES.items():
        pk = inspect(conn).get_pk_constraint(t)["constrained_columns"]
        rows = [r[0] for r in conn.execute(text(f"select row_to_json(x) from {t} x where {cond} order by {', '.join(pk)}"))]
        for r in rows:
            for k in DROP.get(t, ()):
                r.pop(k, None)
        (out / f"{t}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        n[t] = len(rows)
    return n


def load(conn: Connection, src: Path) -> dict:
    """導入內容包；已有題目時不動。"""
    if conn.execute(text("select count(*) from questions")).scalar():
        return {}
    n = {}
    for t in TABLES:
        rows = [json.loads(x) for x in (src / f"{t}.jsonl").read_text(encoding="utf-8").splitlines() if x]
        known = {c["name"] for c in inspect(conn).get_columns(t)}
        for r in rows:
            if not set(r) <= known:
                raise SystemExit(f"{t}.jsonl 有不認識的字段：{sorted(set(r) - known)}")
            cols = ", ".join(r)
            conn.execute(text(f"insert into {t} ({cols}) select {cols} from jsonb_populate_record(null::{t}, cast(:r as jsonb)) on conflict do nothing"), {"r": json.dumps(r, ensure_ascii=False)})
        n[t] = len(rows)
        if rows and "id" in rows[0]:
            conn.execute(text(f"select setval(pg_get_serial_sequence('{t}', 'id'), (select max(id) from {t}))"))
    return n


# 示例職缺：路線 → (職位名, 四個級別的月薪, 技能)。薪資是取整的虛構數，不是市場統計。
SAMPLE = {
    "A": ("视觉设计师", (8000, 12000, 20000, 30000), ["Photoshop", "Figma"]), "B": ("视频剪辑师", (8000, 12000, 20000, 30000), ["剪映", "Premiere"]),
    "C": ("端侧 AI 工程师", (12000, 20000, 30000, 45000), ["C++", "Python"]), "D": ("AI 应用工程师", (12000, 20000, 30000, 45000), ["Python", "RAG"]),
    "E": ("算力运维工程师", (9000, 14000, 22000, 32000), ["Linux", "Docker"]), "F": ("数据分析师", (9000, 14000, 22000, 32000), ["SQL", "Excel"]),
    "G": ("界面设计师", (9000, 14000, 22000, 32000), ["Figma", "可用性测试"]),
}


def sample_jobs(conn: Connection) -> int:
    """空庫時補示例職缺；返回條數。已有任何職缺就不動。"""
    if conn.execute(text("select 1 from src_jobs limit 1")).first():
        return 0
    jobs, levels = [], []
    for market, cur in (("中國內地", "CNY"), ("香港", "HKD")):
        for route, (title, pays, skills) in SAMPLE.items():
            for lv, pay in zip(LEVELS, pays):
                for i in range(6):
                    key = f"sample:{cur}:{route}:{lv}:{i}"
                    jobs.append({"k": key, "m": market, "s": SAMPLE_SOURCE, "t": f"{title}（示例）", "c": f"示例公司 {i + 1}", "d": "2026-12-20"})
                    levels.append({"k": key, "t": title, "f": ROUTES[route]["family"], "l": lv, "y": LEVELS.index(lv) * 3, "a": pay - 1000, "b": pay + 1000, "c": cur, "s": json.dumps(skills, ensure_ascii=False)})
    conn.execute(text("insert into src_jobs (key, market, source, title, company, first_seen, last_seen, src_hash) values (:k, :m, :s, :t, :c, :d, :d, md5(:k))"), jobs)
    conn.execute(text("insert into src_job_level (key, title_std, family, level, years, sal_min, sal_max, currency, period, skills, manages, src_hash)"
                      " values (:k, :t, :f, :l, :y, :a, :b, :c, 'month', cast(:s as jsonb), 0, md5(:k))"), levels)
    return len(jobs)


def init(src: Path) -> None:
    """建表或遷移，然後導入內容。"""
    from alembic import command
    from alembic.config import Config

    from . import models  # noqa: F401  註冊全部表

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    e = get_engine()
    if inspect(e).has_table("alembic_version"):
        command.upgrade(cfg, "head")
    else:
        Base.metadata.create_all(e)
        command.stamp(cfg, "head")
    with e.begin() as c:
        print("導入內容", load(c, src) or "已有，跳過")
        print("示例職缺", sample_jobs(c) or "已有職缺，跳過")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("export", "init"):
        sys.exit("用法：python -m pathpilot.content_io export|init <目錄>")
    if sys.argv[1] == "export":
        with get_engine().connect() as c0:
            print(export(c0, Path(sys.argv[2])))
    else:
        init(Path(sys.argv[2]))
