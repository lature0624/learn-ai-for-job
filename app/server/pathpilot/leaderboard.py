# 用途：M12-4 全站總榜（2026-12-07，遊戲化討論稿「二之三、排名」，用戶 2026-12-06 定：不按國家，按技能樹方向全站總人數排名）。
#       ① 每條路線（技能樹方向）一個總榜，所有國家用戶同榜。
#       ② 實力分＝該路線內階段 ≥ 平台驗證的技能 ★ 之和（★＝層級＋1，越高層權重越大）；努力線 XP 不進總榜。
#       ③ 同分按「達到當前分數的時間」（計分技能 stage_at 的最大值）早者在前，再按用戶 id。
#       ④ 總人數＝該路線已開始（至少已過 1 題）的有效用戶；實力分 0 的用戶計入總人數但不上榜（無名次）。
#       ⑤ 顯示「第 N 名 / 總人數」與「前 X%」；總人數 < MIN_BASE（20）只顯示百分位段（前 10%／25%／50%／后 50%），不列名次表。
#       ⑥ 用戶可隱藏名次：仍計入總人數、仍佔名次位置；榜單上該行只顯示「已隐藏」，本人仍能看到自己的名次。
#       保守口徑（記待提醒）：僱主確認與平台驗證同權；榜單只列前 TOP_N 名、匿名編號＋路線星級，不顯示稱號和手機號；實時計算不緩存。
from __future__ import annotations

import math
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .honors import VERIFIED, _skills, route_name, route_stars, skill_stars, star_title
from .models import LeaderboardHidden, Skill, User, UserSkillStatus
from .skill_seed import ROUTES

MIN_BASE = 20     # 路線人數 < 20 只顯示百分位段
TOP_N = 50        # 榜單列出前 50 名
BANDS = ((10, "前 10%"), (25, "前 25%"), (50, "前 50%"))


class BoardError(Exception):
    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


# ---- 純函數 ----
def score_of(skills: list[dict], stages: dict[str, dict]) -> tuple[int, datetime | None]:
    """實力分與達成時間：階段 ≥ 平台驗證的技能 ★ 之和；時間＝計分技能 stage_at 最大值（純函數）。
    skills: [{code, level_no}]；stages: {code: {stage, stage_at}}。"""
    total, at = 0, None
    for s in skills:
        v = stages.get(s["code"])
        if v and v["stage"] in VERIFIED:
            total += skill_stars(s["level_no"])
            t = v.get("stage_at")
            if t is not None and (at is None or t > at):
                at = t
    return total, at


def rank_rows(rows: list[dict]) -> list[dict]:
    """排名（純函數）：rows=[{user_id, score, at}]；只排 score>0，分高在前、同分早達成在前、再按 user_id。
    返回帶 rank（1 起）的已排序列表。"""
    far = datetime.max.replace(tzinfo=None)
    ranked = sorted((r for r in rows if r["score"] > 0),
                    key=lambda r: (-r["score"], (r["at"].replace(tzinfo=None) if r["at"] else far), r["user_id"]))
    return [dict(r, rank=i) for i, r in enumerate(ranked, 1)]


def percentile_text(rank: int | None, total: int) -> dict:
    """名次展示（純函數）：總人數 ≥ MIN_BASE 給名次＋前 X%（向上取整，最低 1%）；否則只給百分位段。"""
    if rank is None or total <= 0:
        return {"rank": None, "total": total, "pct": None, "band": None, "text": "验证第一项技能后即可上榜"}
    frac = rank * 100.0 / total
    if total < MIN_BASE:
        band = next((t for lim, t in BANDS if frac <= lim), "后 50%")
        return {"rank": None, "total": total, "pct": None, "band": band,
                "text": f"{band}（路线人数不足 {MIN_BASE}，暂只显示百分位段）"}
    pct = max(1, math.ceil(frac))
    return {"rank": rank, "total": total, "pct": pct, "band": None, "text": f"第 {rank:,} 名 / {total:,} 人 · 前 {pct}%"}


# ---- 讀數據 ----
def _route_data(conn: Connection, route: str) -> tuple[list[dict], dict[int, dict[str, dict]], set[int]]:
    """該路線技能、各有效用戶的階段、已開始的用戶集合。"""
    skills = [s for s in _skills(conn) if s["route"] == route]
    rows = conn.execute(select(UserSkillStatus.user_id, UserSkillStatus.skill_code, UserSkillStatus.stage,
                               UserSkillStatus.stage_at)
                        .join(Skill, Skill.code == UserSkillStatus.skill_code)
                        .join(User, User.id == UserSkillStatus.user_id)
                        .where(Skill.route == route, User.status == "active",
                               UserSkillStatus.stage != "not_started")).all()
    by_user: dict[int, dict[str, dict]] = {}
    for r in rows:
        by_user.setdefault(r.user_id, {})[r.skill_code] = {"stage": r.stage, "stage_at": r.stage_at}
    return skills, by_user, set(by_user)


def _hidden(conn: Connection, uids: set[int] | None = None) -> set[int]:
    q = select(LeaderboardHidden.user_id)
    if uids is not None:
        q = q.where(LeaderboardHidden.user_id.in_(uids or {0}))
    return set(conn.execute(q).scalars())


def _ranked(conn: Connection, route: str) -> tuple[list[dict], list[dict], int, dict[int, dict[str, dict]]]:
    """該路線技能、排名列表、總人數、各用戶階段。"""
    skills, by_user, started = _route_data(conn, route)
    rows = []
    for uid, st in by_user.items():
        sc, at = score_of(skills, st)
        rows.append({"user_id": uid, "score": sc, "at": at})
    return skills, rank_rows(rows), len(started), by_user


def _routes(conn: Connection) -> list[str]:
    # M13-5：只列已開放路線（路線 C 入庫為 draft，不出現在排行和週挑戰）
    return sorted(set(conn.execute(select(Skill.route).distinct()).scalars()) & set(ROUTES))


def _check_route(conn: Connection, route: str) -> None:
    if route not in _routes(conn):
        raise BoardError(404, "route_not_found", "没有这条技能路线")


def board(conn: Connection, route: str, user_id: int) -> dict:
    """某路線全站總榜：總人數、本人名次（含隱藏狀態）、前 TOP_N 名（人數 ≥ MIN_BASE 才列）。"""
    from .honor_share import holder_ref
    _check_route(conn, route)
    skills, ranked, total, by_user = _ranked(conn, route)
    hidden_me = bool(_hidden(conn, {user_id}))
    me_row = next((r for r in ranked if r["user_id"] == user_id), None)
    me = percentile_text(me_row["rank"] if me_row else None, total)
    me.update({"score": me_row["score"] if me_row else 0, "hidden": hidden_me})
    rows, note = [], ""
    if total >= MIN_BASE:
        top = ranked[:TOP_N]
        hid = _hidden(conn, {r["user_id"] for r in top})
        for r in top:
            is_me = r["user_id"] == user_id
            if r["user_id"] in hid and not is_me:
                rows.append({"rank": r["rank"], "hidden": True, "name": "已隐藏名次的用户", "score": None, "stars": None})
                continue
            st = {c: v["stage"] for c, v in by_user.get(r["user_id"], {}).items()}
            n = route_stars(skills, st)
            rows.append({"rank": r["rank"], "hidden": False, "me": is_me, "score": r["score"], "stars": n,
                         "name": f"Transkill 用户 {holder_ref(r['user_id'])[:6]}",
                         "label": star_title(route, n) if n else ""})
    else:
        note = f"路线人数不足 {MIN_BASE} 人，暂不列名次表，只显示百分位段"
    return {"route": route, "route_name": route_name(route), "total": total, "me": me, "rows": rows,
            "top_n": TOP_N, "note": note,
            "rule": "实力分＝已验证技能的 ★ 之和（层级越高 ★ 越多）；同分先达成者在前；不分国家，全站同榜"}


def my_ranks(conn: Connection, user_id: int) -> dict:
    """本人各路線名次摘要（給勳章頁／我的頁）。"""
    out = []
    for r in _routes(conn):
        _, ranked, total, _ = _ranked(conn, r)
        me_row = next((x for x in ranked if x["user_id"] == user_id), None)
        item = percentile_text(me_row["rank"] if me_row else None, total)
        item.update({"route": r, "route_name": route_name(r), "score": me_row["score"] if me_row else 0})
        out.append(item)
    return {"routes": out, "hidden": bool(_hidden(conn, {user_id}))}


def set_hidden(conn: Connection, user_id: int, hidden: bool) -> dict:
    """隱藏／公開本人名次（仍計入總人數）。"""
    if hidden:
        conn.execute(insert(LeaderboardHidden).values(user_id=user_id).on_conflict_do_nothing())
    else:
        conn.execute(delete(LeaderboardHidden).where(LeaderboardHidden.user_id == user_id))
    return {"hidden": bool(hidden)}
