# 用途：M17-5 學習內容保鮮報告（2026-12-29）：① 學習鏈接 90 天內核實過的比例（目標 ≥95%）；
#   ② 雷達裡已達「試學」以上滿 7 天的技術，還缺哪樣：沒有對應技能、沒有學習鏈接、沒有動手練習、沒有客戶任務。
#   每週一隨雷達快照寫進 radar.log；只讀，不改任何內容。
# 用法：python -m pathpilot.freshness
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from . import radar, sim_tasks
from .mcp import bank
from .models import LearnLink, Question

DAYS, KIT_DAYS = 90, 7
CLIENT = ("work_brief", "mcp_task", "live_task")      # 以真實客戶場景出題的題型：作品簡報、AI 協作題、現場上機題


def links(conn: Connection, now: datetime | None = None) -> tuple[int, int]:
    """（90 天內核實過的條數, 展示中的總條數）；已標失效的不算展示中。"""
    cut = (now or datetime.now(timezone.utc)) - timedelta(days=DAYS)
    r = conn.execute(select(func.count().filter(LearnLink.verified_at >= cut), func.count())
                     .select_from(LearnLink).where(LearnLink.status == "active", LearnLink.dead.is_(False))).one()
    return int(r[0]), int(r[1])


def gaps(conn: Connection) -> list[tuple[str, str]]:
    """[(技術, 缺什麼)]：達到「試學」以上滿 7 天還沒配齊的。"""
    got = radar.latest(conn)
    if not got:
        return []
    head, items = got
    linked = set(conn.execute(select(LearnLink.skill_code).where(LearnLink.status == "active", LearnLink.dead.is_(False)).distinct()).scalars())
    tasks = set(conn.execute(select(Question.skill_code).where(Question.status == "approved", Question.qtype.in_(CLIENT)).distinct()).scalars())
    hands = {v["skill"] for v in sim_tasks.SIMS.values()} | {v["skill"] for v in bank.TASKS.values()}      # 訓練場，或不計分的 AI 協作練習
    out = []
    for i in items:
        if i["kind"] != "term" or i["route"] != radar.ALL or i["state"] not in ("trial", "ready", "formal") or (head["as_of"] - i["state_since"]).days < KIT_DAYS:
            continue
        codes = set(i["codes"] or [])
        miss = ["對應技能"] if not codes else [n for n, have in (("學習鏈接", linked), ("動手練習", hands), ("客戶任務", tasks)) if not codes & have]
        if miss:
            out.append((i["name"], "、".join(miss)))
    return out


def report(conn: Connection) -> str:
    """一段文字。"""
    ok, n = links(conn)
    g = gaps(conn)
    return f"保鮮：學習鏈接 {DAYS} 天內核實 {ok}/{n}；滿 {KIT_DAYS} 天未配齊 {len(g)} 項" + "".join(f"\n  {a}：缺{b}" for a, b in g)


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().connect() as c:
        print(report(c))
