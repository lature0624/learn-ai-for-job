# 用途：M16-5 訓練場學習鉤子（2026-12-13）。
#       ① 今日挑戰：按北京日期派生 token，全站同一天做同一局（各訓練輪換），當天可重做直到過關，次日換題；
#       ② 登錄後把每局成績存服務端：每局只記第一次提交（看過講評再交不算），今日挑戰取當天最好成績；連勝、最好分數由記錄推算；
#       ③ 計入努力線（effort.py）：當天挑戰過關 10 XP；同一訓練每天首次過關 3 XP。不進實力總榜、不計驗證，不抽獎、不付費加速。
#       ④ 分難度關卡（M16-5b）：每個訓練 3 關，過了第 N 關解鎖 N+1；通關最高關由 token 推算，首次通過每關另記 5 XP（一次性）。
#          解鎖只在界面上引導，接口不攔（直接挑戰高關不影響別人，也不計驗證）。
#       未登錄照常可玩，成績只存瀏覽器本地。
from __future__ import annotations

import hashlib
import hmac
from datetime import date, datetime, timezone

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import sim_tasks as st
from .config import get_settings
from .models import ArenaPlay
from .quota import TZ

# M17-5：每週一的今日挑戰換成「AI 工具挑戰」，只在考核 AI 工具用法的訓練裡輪換
AI_SINCE = date(2027, 1, 4)
AI_SIMS = ("agent", "shot", "aiui", "qc", "aifw", "retouch", "api", "dub", "edge", "draft")
KEEP = 2000   # 推算連勝時最多讀取的近期局數


def today(now: datetime | None = None) -> date:
    """北京時間今天。"""
    return (now or datetime.now(timezone.utc)).astimezone(TZ).date()


def ai_day(d: date) -> bool:
    """這天是不是「AI 工具挑戰」（每週一）。"""
    return d >= AI_SINCE and d.weekday() == 0


def daily_token(d: date) -> str:
    """某天的挑戰 token（HMAC 派生，事先猜不到；格式與普通訓練局相同）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    pool = [k for k, v in st.SIMS.items() if v.get("since", d) <= d]
    sim = AI_SIMS[d.toordinal() // 7 % len(AI_SIMS)] if ai_day(d) else pool[d.toordinal() % len(pool)]
    return f"{sim}.{hmac.new(key, f'arena-daily:{d.isoformat()}'.encode(), hashlib.sha256).hexdigest()[:16]}"


def records(plays: list[tuple[str, int, bool]]) -> dict[str, dict]:
    """按時間順序的 (訓練, 分數, 是否過關) → 各訓練的局數、當前連勝、最高連勝、最好分數（純函數；鍵名與前端本地記錄一致）。"""
    out: dict[str, dict] = {}
    for sim, score, ok in plays:
        r = out.setdefault(sim, {"n": 0, "streak": 0, "max": 0, "best": 0})
        r["n"] += 1
        r["streak"] = r["streak"] + 1 if ok else 0
        r["max"], r["best"] = max(r["max"], r["streak"]), max(r["best"], score)
    return out


def record(conn: Connection, user_id: int, token: str, res: dict, now: datetime | None = None) -> None:
    """記一局：普通局只認第一次提交；今日挑戰可重做，保留最好分數，過關後不會變回未過關。"""
    d = today(now)
    daily = d if token == daily_token(d) else None
    q = insert(ArenaPlay).values(user_id=user_id, token=token, sim=res["sim"], daily=daily, score=res["score"],
                                 passed=res["passed"], created_at=now or func.now())
    if daily is None:
        conn.execute(q.on_conflict_do_nothing(constraint="uq_arena_plays_user_token"))
        return
    conn.execute(q.on_conflict_do_update(constraint="uq_arena_plays_user_token", set_={
        "score": func.greatest(ArenaPlay.score, q.excluded.score), "passed": ArenaPlay.passed | q.excluded.passed,
        # 已過關的保留過關時刻，XP 記在首次過關當天
        "created_at": case((ArenaPlay.passed, ArenaPlay.created_at), else_=q.excluded.created_at)}))


def my_records(conn: Connection, user_id: int) -> dict[str, dict]:
    """本人各訓練的局數、連勝、最好分數。"""
    rows = conn.execute(select(ArenaPlay.sim, ArenaPlay.score, ArenaPlay.passed)
                        .where(ArenaPlay.user_id == user_id).order_by(ArenaPlay.id.desc()).limit(KEEP)).all()
    out = records([tuple(r) for r in rows[::-1]])
    cleared: dict[str, int] = {}
    # 已通過的最高關不受 KEEP 限制，避免玩得多了反而退關
    for sim, token in conn.execute(select(ArenaPlay.sim, ArenaPlay.token).where(ArenaPlay.user_id == user_id, ArenaPlay.passed)):
        cleared[sim] = max(cleared.get(sim, 0), st.token_level(token))
    return {k: {**v, "lv": cleared.get(k, 0)} for k, v in out.items()}


def settle(conn: Connection, user_id: int, token: str, res: dict) -> dict:
    """存成績並返回結算頁要的 {rec（lv＝已通過的最高關）, best（刷新最好分數）, up（首次通過更高一關）, daily（是否今日挑戰）}。"""
    old = my_records(conn, user_id).get(res["sim"])
    record(conn, user_id, token, res)
    rec = my_records(conn, user_id)[res["sim"]]
    return {"rec": rec, "up": rec["lv"] > (old["lv"] if old else 0), "best": bool(old and res["score"] > old["best"]),
            "daily": token == daily_token(today())}


def board(conn: Connection, user_id: int | None, now: datetime | None = None) -> dict:
    """訓練場首頁：訓練列表、今日挑戰（題目、全站過關人數、本人結果）、本人各訓練成績（未登錄 recs 為 None）。"""
    d = today(now)
    sim = daily_token(d).split(".")[0]
    n = conn.execute(select(func.count()).select_from(ArenaPlay).where(ArenaPlay.daily == d, ArenaPlay.passed)).scalar_one()
    mine, recs = None, None
    if user_id:
        recs = my_records(conn, user_id)
        m = conn.execute(select(ArenaPlay.score, ArenaPlay.passed).where(ArenaPlay.user_id == user_id, ArenaPlay.daily == d)).first()
        mine = {"score": m.score, "passed": m.passed} if m else None
    return {"items": st.practice_list(), "recs": recs,
            "daily": {"date": d.isoformat(), "sim": sim, "ai": ai_day(d), "title": st.SIMS[sim]["title"], "scene": st.SIMS[sim]["scene"],
                      "cleared": int(n), "mine": mine}}
