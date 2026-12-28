# 用途：M19-4 協作題練習（2026-12-20）：和正式協作題同一套流程和判分，但存在 mcp_practices，不寫 test_attempts，
#   所以不計階段、勳章、總榜，也不佔測試次數；可重複做，交完就看逐項講評。
#   題目按練習 id 另外派生（和正式作答的編號不通用）。正在做協作題考試時不能開練習，AI 工具只會領到考試題。
from __future__ import annotations

import hashlib
import hmac
import random
from functools import lru_cache

from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import Connection

from .. import attempts as att
from ..models import McpPractice as P
from . import tasks, work
from .bank import TASKS

KEEP = 20       # 每人最多保留幾條記錄


def keys_of(skill: str) -> list[str]:
    """該技能可練習的協作題。"""
    return [k for k, m in TASKS.items() if m["skill"] == skill]


@lru_cache(maxsize=256)
def build(key: str, pid: int) -> tuple[dict, dict]:
    """按練習 id 派生題目；返回值只讀。"""
    k = att.get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return TASKS[key]["build"](random.Random(int(hmac.new(k, f"mcppractice:{pid}".encode(), hashlib.sha256).hexdigest()[:15], 16)))


def get(conn: Connection, pid: int, user_id: int, lock: bool = False) -> dict:
    """讀自己的練習；不存在或是別人的 → 404。"""
    q = select(P.__table__).where(P.id == pid, P.user_id == user_id)
    r = conn.execute(q.with_for_update() if lock else q).mappings().first()
    if r is None:
        raise att.TestError(404, "没有找到这次练习")
    return dict(r)


def content(p: dict, conn: Connection | None = None) -> dict:
    """題目內容（同正式題的下發規則）；給 conn 時帶上交文件部分。"""
    from .files import listing
    return tasks.public(p["task"], *build(p["task"], p["id"]), p["answers"] or {}, listing(conn, "p", p["id"], p["task"]) if conn is not None else None)


def view(conn: Connection, p: dict) -> dict:
    """網頁視圖；exam＝有協作題考試正在進行，AI 工具此時領到的是考試題。"""
    return {"id": p["id"], "skill_code": p["skill_code"], "status": p["status"], "mcp": content(p, conn), "result": p["result"], "exam": bool(p["status"] == "active" and (tasks.current(conn, p["user_id"]) or work.current(conn, p["user_id"])))}


def start(conn: Connection, user_id: int, skill: str, fresh: bool = False) -> dict:
    """開練習：同技能有沒做完的就接著做；fresh 時丟掉它另開一道。"""
    from .. import quota

    keys = keys_of(skill)
    if not keys:
        raise att.TestError(404, "这项技能还没有协作练习")
    quota.lock(conn, user_id)       # 連點兩下不會開出兩道
    if tasks.current(conn, user_id):
        raise att.TestError(409, "你有一道协作题考试还没交卷，先完成它")
    act = conn.execute(select(P.id).where(P.user_id == user_id, P.skill_code == skill, P.status == "active").order_by(P.id.desc()).limit(1)).scalar()
    if act and not fresh:
        conn.execute(update(P).where(P.id == act).values(updated_at=func.clock_timestamp()))     # AI 工具領最近打開的一道
        return view(conn, get(conn, act, user_id))
    if act:
        conn.execute(delete(P).where(P.id == act))
    last = conn.execute(select(P.task).where(P.user_id == user_id, P.skill_code == skill).order_by(P.id.desc()).limit(1)).scalar()
    key = random.SystemRandom().choice([k for k in keys if k != last] or keys)
    pid = conn.execute(P.__table__.insert().values(user_id=user_id, skill_code=skill, task=key, updated_at=func.clock_timestamp()).returning(P.id)).scalar_one()
    old = select(P.id).where(P.user_id == user_id).order_by(P.updated_at.desc(), P.id.desc()).offset(KEEP)
    conn.execute(delete(P).where(P.id.in_(old)).execution_options(synchronize_session=False))
    return view(conn, get(conn, pid, user_id))


def current(conn: Connection, user_id: int) -> dict | None:
    """AI 工具要領的練習：最近打開的、還沒交卷的一道。"""
    r = conn.execute(select(P.__table__).where(P.user_id == user_id, P.status == "active").order_by(P.updated_at.desc(), P.id.desc()).limit(1)).mappings().first()
    return dict(r) if r else None


def _open(conn: Connection, pid: int, user_id: int) -> tuple[dict, dict, dict]:
    """鎖住並返回（練習, 題目, 答案）；交過卷的不能再改。"""
    p = get(conn, pid, user_id, lock=True)
    if p["status"] != "active":
        raise att.TestError(409, "这次练习已交卷")
    return p, *build(p["task"], pid)


def _save(conn: Connection, pid: int, **v) -> None:
    conn.execute(update(P).where(P.id == pid).values(updated_at=func.clock_timestamp(), **v))


def ask(conn: Connection, pid: int, user_id: int, ids: list) -> dict:
    """① 提問。"""
    p, pub, _ = _open(conn, pid, user_id)
    _save(conn, pid, answers=tasks.add_ask(pub, p["answers"] or {}, ids))
    return view(conn, get(conn, pid, user_id))


def submit_result(conn: Connection, pid: int, user_id: int, result, note: str, via: str) -> int:
    """② 交一版成果；返回第幾版。"""
    from .files import live
    p, pub, _ = _open(conn, pid, user_id)
    ans = tasks.add_result(p["task"], pub, p["answers"] or {}, result, note, via, live(conn, "p", pid))
    _save(conn, pid, answers=ans)
    return len(ans["subs"])


def submit(conn: Connection, pid: int, user_id: int, review: dict, decision: str) -> dict:
    """③ 驗收並交卷，返回逐項講評。"""
    p, pub, truth = _open(conn, pid, user_id)
    ans, res = tasks.add_final(p["task"], pub, truth, p["answers"] or {}, review, decision)
    _save(conn, pid, answers=ans, result=res, status="submitted")
    return view(conn, get(conn, pid, user_id))
