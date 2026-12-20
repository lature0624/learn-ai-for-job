# 用途：M12-5（c）每週挑戰（2026-12-07，遊戲化討論稿「四之5、每週挑戰與聯賽：按技能路線分組，不分國家」）。
#       ① 每條技能路線（技能樹方向）一個週榜，所有國家用戶同榜；週＝北京時間週一 00:00 至週日 24:00。
#       ② 週榜只看努力線 XP（xp_events 按來源技能歸到路線）；不影響實力線總榜（M12-4）。
#       ③ 同 XP 按「最後一筆計分 XP 的時間」早者在前，再按用戶 id；只排本週該路線 XP>0 的用戶（參與者）。
#       ④ 名次展示沿用總榜口徑：參與人數 ≥ 20 給名次＋前 X%，否則只給百分位段、不列名次表；隱藏名次沿用總榜同一開關。
#       ⑤ 本週挑戰目標：該路線本週累計 WEEK_TARGET XP 即「本週挑戰完成」（只是提示和成就感，不發實力勳章）。
#       ⑥ 讀榜前補記本路線兩週內有活動的用戶（effort.sync 冪等），保證他人 XP 也已入賬；人數上限 SYNC_MAX。
#       口徑（PRD 未寫明，最保守，記待提醒）：週界北京時間、目標 40 XP、不設獎勵、跨國組隊留待後續。
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select, union
from sqlalchemy.engine import Connection

from . import effort
from .honors import route_name
from .leaderboard import MIN_BASE, TOP_N, BoardError, _check_route, _hidden, _routes, percentile_text
from .models import (CommunityPost, CommunityReply, LearnLink, ReviewAssignment, Skill, TestAttempt, User,
                     XpEvent)
from .quota import TZ

WEEK_TARGET = 40   # 本週該路線累計 40 XP 即完成本週挑戰（≈ 2 次微驗證＋1 份評審＋少量社群）
SYNC_MAX = 2000    # 讀榜前最多補記的用戶數


# ---- 純函數 ----
def week_start(d: date) -> date:
    """d 所在週的週一（純函數）。"""
    return d - timedelta(days=d.weekday())


def week_bounds(d: date) -> tuple[date, date]:
    """d 所在週的 [週一, 週日]（純函數）。"""
    s = week_start(d)
    return s, s + timedelta(days=6)


def days_left(today: date) -> int:
    """本週還剩幾天（含今天，純函數）：週一 7、週日 1。"""
    return 7 - today.weekday()


def rank_week(rows: list[dict]) -> list[dict]:
    """週榜排名（純函數）：rows=[{user_id, xp, at}]；只排 xp>0，XP 高在前、同 XP 早達到在前、再按 user_id。"""
    far = datetime.max
    ranked = sorted((r for r in rows if r["xp"] > 0),
                    key=lambda r: (-r["xp"], r["at"].replace(tzinfo=None) if r["at"] else far, r["user_id"]))
    return [dict(r, rank=i) for i, r in enumerate(ranked, 1)]


def challenge(xp: int, target: int = WEEK_TARGET) -> dict:
    """本週挑戰進度（純函數）。"""
    xp = max(0, int(xp))
    return {"xp": xp, "target": target, "done": xp >= target, "pct": min(100, xp * 100 // target) if target else 100,
            "to_go": max(0, target - xp)}


# ---- 讀數據 ----
def _utc_start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=TZ).astimezone(timezone.utc)


def _active_uids(conn: Connection, route: str, since: datetime) -> list[int]:
    """since 之後在該路線有任何 XP 來源活動的用戶（用於讀榜前補記）。"""
    sk = select(Skill.code).where(Skill.route == route)
    q = union(
        select(TestAttempt.user_id).where(TestAttempt.status == "submitted", TestAttempt.finished_at >= since,
                                          TestAttempt.skill_code.in_(sk)),
        select(ReviewAssignment.user_id).where(ReviewAssignment.status == "submitted",
                                               ReviewAssignment.closed_at >= since,
                                               ReviewAssignment.skill_code.in_(sk)),
        select(CommunityPost.user_id).where(CommunityPost.status == "active", CommunityPost.created_at >= since,
                                            CommunityPost.skill_code.in_(sk)),
        select(CommunityReply.user_id).join(CommunityPost, CommunityPost.id == CommunityReply.post_id)
        .where(CommunityReply.status == "active", CommunityReply.created_at >= since,
               CommunityPost.skill_code.in_(sk)),
        select(LearnLink.user_id).where(LearnLink.status == "active", LearnLink.created_at >= since,
                                        LearnLink.skill_code.in_(sk), LearnLink.user_id.is_not(None)),
    )
    return [int(u) for u in conn.execute(q).scalars()][:SYNC_MAX]


def _week_rows(conn: Connection, route: str, start: date) -> list[dict]:
    """某路線某週各有效用戶的 XP 合計與最後計分時間。"""
    end = start + timedelta(days=6)
    rows = conn.execute(
        select(XpEvent.user_id, func.sum(XpEvent.xp).label("xp"), func.max(XpEvent.occurred_at).label("at"))
        .join(Skill, Skill.code == XpEvent.skill_code).join(User, User.id == XpEvent.user_id)
        .where(Skill.route == route, User.status == "active", XpEvent.xp > 0,
               XpEvent.day >= start, XpEvent.day <= end)
        .group_by(XpEvent.user_id)).all()
    return [{"user_id": r.user_id, "xp": int(r.xp), "at": r.at} for r in rows]


def _sync_route(conn: Connection, route: str, since_day: date) -> None:
    for uid in _active_uids(conn, route, _utc_start(since_day)):
        effort.sync(conn, uid)


def _mine(ranked: list[dict], total: int, uid: int) -> dict:
    row = next((r for r in ranked if r["user_id"] == uid), None)
    out = percentile_text(row["rank"] if row else None, total)
    if row is None:
        out["text"] = "本周在这条路线获得 XP 即可上榜"
    return out


def board(conn: Connection, route: str, user_id: int, now: datetime | None = None) -> dict:
    """某路線本週週榜：參與人數、本人週 XP／挑戰進度／名次、前 TOP_N 名（人數 ≥ MIN_BASE 才列）、上週本人結果。"""
    from .honor_share import holder_ref
    _check_route(conn, route)
    today = effort.day_of(now or datetime.now(timezone.utc))
    start, end = week_bounds(today)
    last = start - timedelta(days=7)
    _sync_route(conn, route, last)
    ranked = rank_week(_week_rows(conn, route, start))
    total = len(ranked)
    me = _mine(ranked, total, user_id)
    my_xp = next((r["xp"] for r in ranked if r["user_id"] == user_id), 0)
    me.update({"xp": my_xp, "hidden": bool(_hidden(conn, {user_id}))})
    rows, note = [], ""
    if total >= MIN_BASE:
        top = ranked[:TOP_N]
        hid = _hidden(conn, {r["user_id"] for r in top})
        for r in top:
            is_me = r["user_id"] == user_id
            if r["user_id"] in hid and not is_me:
                rows.append({"rank": r["rank"], "hidden": True, "name": "已隐藏名次的用户", "xp": None})
            else:
                rows.append({"rank": r["rank"], "hidden": False, "me": is_me, "xp": r["xp"],
                             "name": f"Transkill 用户 {holder_ref(r['user_id'])[:6]}"})
    else:
        note = f"本周参与人数不足 {MIN_BASE} 人，暂不列名次表，只显示百分位段"
    lranked = rank_week(_week_rows(conn, route, last))
    lmine = _mine(lranked, len(lranked), user_id)
    lxp = next((r["xp"] for r in lranked if r["user_id"] == user_id), 0)
    return {"route": route, "route_name": route_name(route), "week": {"start": start.isoformat(), "end": end.isoformat(),
            "days_left": days_left(today)}, "total": total, "me": me, "challenge": challenge(my_xp),
            "rows": rows, "top_n": TOP_N, "note": note,
            "last_week": {"start": last.isoformat(), "xp": lxp, "done": lxp >= WEEK_TARGET,
                          "text": lmine["text"] if lxp else "上周未参与"},
            "rule": f"按本周在这条路线获得的 XP 排名（周一至周日，北京时间）；同 XP 先达到者在前；不分国家，全站同榜。"
                    f"本周累计 {WEEK_TARGET} XP 即完成本周挑战。周榜只看努力，不影响实力总榜"}


def my_weekly(conn: Connection, user_id: int, now: datetime | None = None) -> dict:
    """本人本週各路線 XP 與挑戰進度（給努力線頁；只補記本人，不算他人名次）。"""
    effort.sync(conn, user_id)
    today = effort.day_of(now or datetime.now(timezone.utc))
    start, end = week_bounds(today)
    xp = {r: int(x) for r, x in conn.execute(
        select(Skill.route, func.sum(XpEvent.xp)).join(Skill, Skill.code == XpEvent.skill_code)
        .where(XpEvent.user_id == user_id, XpEvent.day >= start, XpEvent.day <= end).group_by(Skill.route))}
    routes = [dict(challenge(xp.get(r, 0)), route=r, route_name=route_name(r)) for r in _routes(conn)]
    return {"week": {"start": start.isoformat(), "end": end.isoformat(), "days_left": days_left(today)},
            "target": WEEK_TARGET, "routes": routes}


__all__ = ["BoardError", "board", "my_weekly", "week_start", "week_bounds", "days_left", "rank_week", "challenge"]
