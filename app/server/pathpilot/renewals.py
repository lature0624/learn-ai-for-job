# 用途：M17-6 勳章「補新」（2026-12-29）：某項技能的能力內容有實質變化時，已有勳章的人答 3–5 題（只考新增部分），全對後勳章標新版本。
#   - 免費、可重試、不佔測試次數；不補不收回，勳章顏色、★、總榜都不變。
#   - 更新內容在 seed_data/skill_updates.json：{"items":[{"skill","version":"2027 版","since":"2027-01-15","note":"改了什麼","questions":[{"q","options":[..],"answer":0,"why"}]}]}
#     只在能力真的變了才加；工具改名、換版本不算（那是工具包的事）。
#   - since 之後才拿到勳章的，考的已是新內容，直接算新版本，不用補。
#   - 答案不下發；答錯只告訴哪幾題不對。題目和選項次序每次按人和技能固定打亂。
from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import SkillRenewal
from .quota import TZ

PATH = Path(__file__).parent / "seed_data" / "skill_updates.json"
MAX_TRIES, TRY_WINDOW = 10, timedelta(hours=1)      # 防止逐個選項試答案


class RenewError(Exception):
    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def validate(items: list[dict]) -> list[dict]:
    """檢查格式：3–5 題、選項不重複、答案在範圍內；返回按日期排好的清單。"""
    for it in items:
        date.fromisoformat(it["since"])
        assert it["skill"] and it["version"] and len(it["version"]) <= 20 and it["note"], it
        assert 3 <= len(it["questions"]) <= 5, f"{it['skill']} 要 3–5 題"
        for q in it["questions"]:
            assert q["q"] and q["why"] and 3 <= len(set(q["options"])) == len(q["options"]) and 0 <= q["answer"] < len(q["options"]), q
    return sorted(items, key=lambda x: x["since"])


@lru_cache(maxsize=1)
def items() -> list[dict]:
    """全部更新。"""
    return validate(json.loads(PATH.read_text(encoding="utf-8"))["items"])


def latest(code: str, today: date | None = None) -> dict | None:
    """某技能已生效的最近一次更新。"""
    day = (today or datetime.now(TZ).date()).isoformat()
    return next((x for x in reversed(items()) if x["skill"] == code and x["since"] <= day), None)


def passed(conn: Connection, user_id: int) -> dict[str, set[str]]:
    """本人補過的版本 {技能: {版本}}。"""
    out: dict[str, set[str]] = {}
    for c, v in conn.execute(select(SkillRenewal.skill_code, SkillRenewal.version).where(SkillRenewal.user_id == user_id, SkillRenewal.passed_at.is_not(None))):
        out.setdefault(c, set()).add(v)
    return out


def state(code: str, earned_at: datetime | None, done: set[str]) -> dict:
    """一枚勳章的 {version（顯示的版本，原版為空）, update（可補的更新，沒有為 None）}。"""
    u = latest(code)
    if not u or earned_at is None:
        return {"version": "", "update": None}
    if u["version"] in done or earned_at.astimezone(TZ).date().isoformat() >= u["since"]:
        return {"version": u["version"], "update": None}
    old = [x["version"] for x in items() if x["skill"] == code and (x["version"] in done or earned_at.astimezone(TZ).date().isoformat() >= x["since"])]
    return {"version": old[-1] if old else "", "update": {"version": u["version"], "note": u["note"], "n": len(u["questions"])}}


def _order(user_id: int, u: dict) -> list[tuple[int, list[int]]]:
    """[(題號, 選項次序)]，同一人同一次更新固定。"""
    rnd = random.Random(f"{user_id}:{u['skill']}:{u['version']}")
    qs = list(range(len(u["questions"])))
    rnd.shuffle(qs)
    return [(i, rnd.sample(range(len(u["questions"][i]["options"])), len(u["questions"][i]["options"]))) for i in qs]


def _open(conn: Connection, user_id: int, code: str) -> dict:
    """可補的更新；沒有勳章、沒有更新或已補過時報錯。"""
    from . import honors

    st = honors._stages(conn, user_id).get(code)
    if not st or not honors.color_of(st["stage"]):
        raise RenewError(403, "no_badge", "拿到这项技能的勋章后才能补新")
    if not state(code, st["stage_at"], passed(conn, user_id).get(code, set()))["update"]:
        raise RenewError(404, "no_update", "这项技能没有要补的新内容")
    return latest(code)


def paper(conn: Connection, user_id: int, code: str) -> dict:
    """補新題（不含答案）。"""
    u = _open(conn, user_id, code)
    return {"skill": code, "version": u["version"], "note": u["note"],
            "questions": [{"q": u["questions"][i]["q"], "options": [u["questions"][i]["options"][k] for k in o]} for i, o in _order(user_id, u)]}


def submit(conn: Connection, user_id: int, code: str, answers: list[int]) -> dict:
    """交答案：全對即標新版本；否則返回哪幾題不對。"""
    u = _open(conn, user_id, code)
    order = _order(user_id, u)
    if len(answers) != len(order):
        raise RenewError(422, "incomplete", "还有题没有作答")
    T, now = SkillRenewal, datetime.now(timezone.utc)
    conn.execute(insert(T).values(user_id=user_id, skill_code=code, version=u["version"]).on_conflict_do_nothing())
    where = (T.user_id == user_id, T.skill_code == code, T.version == u["version"])
    r = conn.execute(select(T.tries, T.window_at).where(*where).with_for_update()).one()
    fresh = r.window_at is None or now - r.window_at > TRY_WINDOW
    if not fresh and r.tries >= MAX_TRIES:
        raise RenewError(429, "too_many", "试得太快了，请一小时后再来")
    wrong = [n for n, ((i, o), a) in enumerate(zip(order, answers)) if not 0 <= a < len(o) or o[a] != u["questions"][i]["answer"]]
    conn.execute(T.__table__.update().where(*where).values(tries=1 if fresh else r.tries + 1, window_at=now if fresh else r.window_at, passed_at=None if wrong else func.now()))
    return {"passed": not wrong, "version": u["version"], "wrong": wrong, "why": [] if wrong else [u["questions"][i]["why"] for i, _ in order]}
