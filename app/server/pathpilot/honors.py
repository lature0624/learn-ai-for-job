# 用途：M12-2 實力勳章與稀有度（2026-12-07，遊戲化討論稿「實力線」，用戶 2026-12-06 同意）。
#       ① 技能勳章：每項技能一枚，顏色按 F-STA 階段：平台初評＝綠、平台驗證＝藍、僱主確認＝紫；超級勳章＝橙（規則表預留）。
#       ② ★ 技能等級：單項技能 ★＝所在層級 level_no＋1；路線星級＝從基本功起連續「本層開放技能全部 ≥ 平台驗證」的層數。
#       ③ 稀有度：每日統計全站獲得率（持有該階段或更高的人數 ÷ 該路線已開始的人數），不分國家；樣本 < MIN_BASE 不顯示百分比。
#       ④ 先驅：每條路線全站前 100 名驗證者（首個技能到平台驗證），授予後不收回；名次按驗證時間實時排序。
#       ⑤ 稱號可佩戴（每人 1 個）：路線星級稱號「<路線> · N星」、先驅稱號「先驱 · <路線>」。
#       保守口徑（記待提醒）：分母、★ 規則、超級勳章暫無定義、先驅以首個驗證技能時間計、樣本門檻 20。
#       ⑥ 褪色與續證提示（M12-5（d），2026-12-07）：沿用技能卡 F-STA「12 個月後提示重新驗證、只提示不撤銷」，
#          勳章自達到時間起 335 天進入「即將續證」，365 天起「褪色」；褪色只改展示，不撤銷、不降色、不影響 ★／總榜／先驅／稱號。
#          計時起點＝max(達到當前階段時間, 該技能最近一次通過的交卷時間)：在該技能再通過 1 題即續證，不改 stage_at（總榜同分口徑不變）。
#          保守口徑（記待提醒）：期限 365 天、提前 30 天提示、續證＝再通過 1 題（任何題類）。
#       努力線（XP、日常成就）不在本模塊。CLI：python -m pathpilot.honors daily
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import HonorPioneer, HonorRarity, Skill, SkillTier, TestAttempt, User, UserSkillStatus, UserTitle
from .skill_seed import ROUTES, STAGES

ORDER = [c for c, _ in STAGES]
# 階段 → 勳章顏色（通用稀有度色階；passed_1、not_started 不發勳章）
COLORS = {"platform_initial": "green", "platform_verified": "blue", "employer_confirmed": "purple"}
COLOR_NAMES = {"green": "平台初评", "blue": "验证通过", "purple": "雇主确认", "orange": "超级勋章"}
BADGE_STAGES = tuple(COLORS)
VERIFIED = ("platform_verified", "employer_confirmed")
PIONEER_N = 100
MIN_BASE = 20          # 路線已開始人數 < 20 時只顯示「样本不足」
KEEP_DAYS = 90         # 稀有度歷史保留天數
STAR_CN = "零一二三四五六七八九十"
# 超級勳章規則表（橙）：跨技能綜合實操題；綜合題尚未建，暫無定義。格式：
# {"key": "S-A-1", "name": "...", "route": "A", "requires": ["A1-1", ...], "min_stage": "platform_verified"}
SUPER_BADGES: list[dict] = []
RENEW_DAYS = 365       # 與 card.REVERIFY_DAYS 一致：滿 12 個月褪色
RENEW_SOON_DAYS = 30   # 到期前 30 天開始提示


class HonorError(Exception):
    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def route_name(r: str) -> str:
    """路線顯示名；未登記的路線用代碼。"""
    return ROUTES.get(r, f"路线 {r}")


def at_least(stage: str, floor: str) -> bool:
    """stage 是否不低於 floor（純函數）。"""
    return stage in ORDER and ORDER.index(stage) >= ORDER.index(floor)


def color_of(stage: str) -> str | None:
    """階段對應的勳章顏色；未到平台初評返回 None。"""
    return COLORS.get(stage)


def skill_stars(level_no: int) -> int:
    """單項技能的 ★ 數＝層級號＋1（基本功 ★1）。"""
    return int(level_no) + 1


def route_stars(skills: list[dict], stages: dict[str, str]) -> int:
    """路線星級：從第 0 層起，連續每層開放技能全部 ≥ 平台驗證的層數（純函數）。
    skills: [{code, level_no, open}]；stages: {code: stage}。沒有開放技能的層視為斷開。"""
    levels: dict[int, list[str]] = {}
    for s in skills:
        if s.get("open", True):
            levels.setdefault(int(s["level_no"]), []).append(s["code"])
    n = 0
    while n in levels and all(at_least(stages.get(c, "not_started"), "platform_verified") for c in levels[n]):
        n += 1
    return n


def star_title(route: str, n: int) -> str:
    """路線星級稱號文案。"""
    return f"{route_name(route)} · {STAR_CN[n] if n < len(STAR_CN) else n}星"


def rarity_text(holders: int, base: int) -> dict:
    """獲得率展示（純函數）：樣本不足不給百分比；百分比保留 1 位小數，最低顯示 0.1%。"""
    if base < MIN_BASE:
        return {"rate": None, "text": "样本不足，暂不显示获得率"}
    pct = holders * 100.0 / base
    shown = max(round(pct, 1), 0.1) if holders else 0.0
    return {"rate": round(pct, 3), "text": f"全站 {shown:g}% 用户获得"}


def super_earned(rule: dict, stages: dict[str, str]) -> bool:
    """超級勳章規則是否滿足：requires 全部不低於 min_stage（純函數）。"""
    floor = rule.get("min_stage", "platform_verified")
    return bool(rule.get("requires")) and all(at_least(stages.get(c, "not_started"), floor) for c in rule["requires"])


def renew_state(stage_at: datetime | None, now: datetime | None = None) -> dict | None:
    """勳章續證狀態（純函數）：ok／soon（到期前 30 天內）／faded（已滿 12 個月）；只提示、不撤銷。"""
    if stage_at is None:
        return None
    now = now or datetime.now(timezone.utc)
    due = stage_at + timedelta(days=RENEW_DAYS)
    left = (due - now).total_seconds() / 86400
    if left <= 0:
        state, txt = "faded", "已超过 12 个月，勋章已褪色；再通过 1 题即可恢复光彩（不会撤销已有状态）"
    elif left <= RENEW_SOON_DAYS:
        state, txt = "soon", f"{max(1, int(-(-left // 1)))} 天后褪色，建议近期再做 1 题续证"
    else:
        state, txt = "ok", None
    return {"state": state, "due_at": due.isoformat(), "text": txt}


# ---- 讀數據 ----
def _skills(conn: Connection) -> list[dict]:
    rows = conn.execute(select(Skill.code, Skill.name, Skill.route, Skill.status, Skill.sort,
                               SkillTier.level_no, SkillTier.is_open)
                        .join(SkillTier, SkillTier.code == Skill.tier)
                        .where(Skill.route.in_(list(ROUTES)))  # M13-5：未開放路線（C）不進勳章牆
                        .order_by(Skill.route, SkillTier.level_no, Skill.sort, Skill.code)).all()
    return [{"code": r.code, "name": r.name, "route": r.route, "level_no": r.level_no,
             "open": bool(r.is_open and r.status == "open")} for r in rows]


def _stages(conn: Connection, user_id: int) -> dict[str, dict]:
    return {r.skill_code: {"stage": r.stage, "stage_at": r.stage_at} for r in conn.execute(
        select(UserSkillStatus.skill_code, UserSkillStatus.stage, UserSkillStatus.stage_at)
        .where(UserSkillStatus.user_id == user_id))}


def last_passed(conn: Connection, user_id: int) -> dict[str, datetime]:
    """本人各技能最近一次通過的交卷時間（續證計時用）。"""
    return {r.skill_code: r.last_at for r in conn.execute(
        select(TestAttempt.skill_code, func.max(TestAttempt.finished_at).label("last_at"))
        .where(TestAttempt.user_id == user_id, TestAttempt.status == "submitted", TestAttempt.passed.is_(True),
               TestAttempt.finished_at.is_not(None))
        .group_by(TestAttempt.skill_code))}


def proof_at(stage_at: datetime | None, last_pass: datetime | None) -> datetime | None:
    """最近一次證明時間（純函數）＝達到階段時間與最近通過時間的較晚者。"""
    xs = [x for x in (stage_at, last_pass) if x is not None]
    return max(xs) if xs else None


def _latest_rarity(conn: Connection) -> dict[tuple[str, str], tuple[int, int]]:
    day = conn.execute(select(func.max(HonorRarity.day))).scalar()
    if day is None:
        return {}
    return {(r.skill_code, r.stage): (r.holders, r.base) for r in conn.execute(
        select(HonorRarity.skill_code, HonorRarity.stage, HonorRarity.holders, HonorRarity.base)
        .where(HonorRarity.day == day))}


def _pioneers(conn: Connection, user_id: int) -> dict[str, int]:
    """本人的先驅路線 → 名次（按驗證時間實時排序）。"""
    sub = select(HonorPioneer.route, HonorPioneer.user_id,
                 func.row_number().over(partition_by=HonorPioneer.route,
                                        order_by=(HonorPioneer.verified_at, HonorPioneer.user_id)).label("rk")).subquery()
    return {r.route: int(r.rk) for r in conn.execute(select(sub.c.route, sub.c.rk).where(sub.c.user_id == user_id))}


def titles_for(stars: dict[str, int], pioneers: dict[str, int]) -> list[dict]:
    """可佩戴稱號清單（純函數）：先驅在前，再路線星級。"""
    out = [{"key": f"pioneer:{r}", "name": f"先驱 · {route_name(r)}", "kind": "pioneer", "rank": rk}
           for r, rk in sorted(pioneers.items())]
    out += [{"key": f"stars:{r}", "name": star_title(r, n), "kind": "stars", "stars": n}
            for r, n in sorted(stars.items()) if n > 0]
    return out


def mine(conn: Connection, user_id: int, now: datetime | None = None) -> dict:
    """本人實力勳章牆：各路線星級、技能勳章（顏色、★、獲得率）、超級勳章、先驅、可佩戴稱號與當前佩戴。"""
    skills = _skills(conn)
    st = _stages(conn, user_id)
    stage_of = {c: v["stage"] for c, v in st.items()}
    rar = _latest_rarity(conn)
    pio = _pioneers(conn, user_id)
    lp = last_passed(conn, user_id)
    from . import renewals
    done = renewals.passed(conn, user_id)
    routes, stars = [], {}
    for r in sorted({s["route"] for s in skills}):
        rs = [s for s in skills if s["route"] == r]
        n = route_stars(rs, stage_of)
        stars[r] = n
        badges = []
        for s in rs:
            stage = stage_of.get(s["code"], "not_started")
            col = color_of(stage)
            item = {"code": s["code"], "name": s["name"], "stars": skill_stars(s["level_no"]), "open": s["open"],
                    "stage": stage, "color": col, "color_name": COLOR_NAMES.get(col) if col else None,
                    "earned_at": st[s["code"]]["stage_at"].isoformat() if col and st[s["code"]]["stage_at"] else None}
            if col:
                h, b = rar.get((s["code"], stage), (0, 0))
                item["rarity"] = rarity_text(h, b)
                item["renew"] = renew_state(proof_at(st[s["code"]]["stage_at"], lp.get(s["code"])), now)
                item |= renewals.state(s["code"], st[s["code"]]["stage_at"], done.get(s["code"], set()))      # M17-6：版本和可補的新內容
                item["faded"] = bool(item["renew"] and item["renew"]["state"] == "faded")
            badges.append(item)
        sup = [{"key": x["key"], "name": x["name"], "color": "orange", "earned": super_earned(x, stage_of)}
               for x in SUPER_BADGES if x.get("route") == r]
        routes.append({"route": r, "route_name": route_name(r), "stars": n,
                       "earned": sum(1 for b in badges if b["color"]), "total": sum(1 for b in badges if b["open"]),
                       "faded": sum(1 for b in badges if b.get("faded")),
                       "renew_soon": sum(1 for b in badges if (b.get("renew") or {}).get("state") == "soon"),
                       "badges": badges, "super": sup,
                       "pioneer": {"rank": pio[r], "of": PIONEER_N} if r in pio else None})
    titles = titles_for(stars, pio)
    worn = conn.execute(select(UserTitle.title_key).where(UserTitle.user_id == user_id)).scalar_one_or_none()
    worn_t = next((t for t in titles if t["key"] == worn), None)  # 已不滿足的稱號自動不顯示
    renew = [{"code": b["code"], "name": b["name"], "route": x["route"], **b["renew"]}
             for x in routes for b in x["badges"] if (b.get("renew") or {}).get("state") in ("soon", "faded")]
    renew.sort(key=lambda z: z["due_at"])
    return {"routes": routes, "titles": titles, "worn": worn_t, "renew": renew,
            "legend": [{"color": c, "name": n} for c, n in COLOR_NAMES.items()],
            "super_note": "超级勋章（跨技能综合实操）即将开放" if not SUPER_BADGES else ""}


def worn_title(conn: Connection, user_id: int) -> dict | None:
    """本人當前佩戴且仍滿足的稱號（給「我的」頁、分享卡用）。"""
    return mine(conn, user_id)["worn"]


def set_title(conn: Connection, user_id: int, key: str | None) -> dict:
    """佩戴稱號；key 為空＝取下。只能佩戴自己已獲得的稱號。"""
    if not key:
        conn.execute(delete(UserTitle).where(UserTitle.user_id == user_id))
        return {"worn": None}
    t = next((x for x in mine(conn, user_id)["titles"] if x["key"] == key), None)
    if t is None:
        raise HonorError(400, "title_not_earned", "还没有获得这个称号")
    conn.execute(insert(UserTitle).values(user_id=user_id, title_key=key).on_conflict_do_update(
        index_elements=["user_id"], set_={"title_key": key, "updated_at": func.now()}))
    return {"worn": t}


# ---- 先驅 ----
def award_pioneers(conn: Connection, route: str | None = None) -> int:
    """補發先驅：每條路線按首個驗證技能時間取前 100 名（已授予的不收回、不重排）；返回新授予人數。
    事務級咨詢鎖防止並發超發。"""
    routes = [route] if route else sorted({r for r in conn.execute(select(Skill.route).distinct()).scalars()
                                           if r in ROUTES})  # M13-5：只算已開放路線
    added = 0
    for r in routes:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"honor_pioneer:{r}"})
        have = conn.execute(select(func.count()).select_from(HonorPioneer).where(HonorPioneer.route == r)).scalar()
        room = PIONEER_N - int(have)
        if room <= 0:
            continue
        first = func.min(UserSkillStatus.stage_at).label("first_at")
        cand = conn.execute(
            select(UserSkillStatus.user_id, first)
            .join(Skill, Skill.code == UserSkillStatus.skill_code)
            .join(User, User.id == UserSkillStatus.user_id)
            .where(Skill.route == r, UserSkillStatus.stage.in_(VERIFIED), User.status == "active",
                   UserSkillStatus.stage_at.is_not(None),
                   UserSkillStatus.user_id.not_in(select(HonorPioneer.user_id).where(HonorPioneer.route == r)))
            .group_by(UserSkillStatus.user_id).order_by(first, UserSkillStatus.user_id).limit(room)).all()
        for c in cand:
            conn.execute(insert(HonorPioneer).values(route=r, user_id=c.user_id, verified_at=c.first_at)
                         .on_conflict_do_nothing())
        added += len(cand)
    return added


def on_verified(conn: Connection, user_id: int, skill_code: str) -> None:
    """技能升到平台驗證時調用：即時補發該路線先驅（失敗不影響評審結論，次日 daily 再補）。"""
    try:
        r = conn.execute(select(Skill.route).where(Skill.code == skill_code)).scalar_one_or_none()
        if r:
            with conn.begin_nested():
                award_pioneers(conn, r)
    except Exception as e:  # noqa: BLE001
        print("honors.on_verified 失敗", user_id, skill_code, repr(e), file=sys.stderr)


# ---- 每日稀有度統計 ----
def compute_rarity(conn: Connection, day: date | None = None) -> int:
    """統計某天（默認今天 UTC）全站各技能各勳章階段的持有人數與路線分母，寫入 honor_rarity；返回寫入行數。
    分母＝該路線至少通過 1 題（階段 ≥ 已過 1 題）的有效用戶；持有＝階段不低於該勳章階段。"""
    day = day or datetime.now(timezone.utc).date()
    active = select(User.id).where(User.status == "active")
    rows = conn.execute(select(UserSkillStatus.user_id, UserSkillStatus.skill_code, UserSkillStatus.stage, Skill.route)
                        .join(Skill, Skill.code == UserSkillStatus.skill_code)
                        .where(UserSkillStatus.user_id.in_(active), UserSkillStatus.stage != "not_started")).all()
    base: dict[str, set] = {}
    by_skill: dict[str, list[str]] = {}
    for r in rows:
        base.setdefault(r.route, set()).add(r.user_id)
        by_skill.setdefault(r.skill_code, []).append(r.stage)
    n = 0
    for s in _skills(conn):
        for stg in BADGE_STAGES:
            holders = sum(1 for x in by_skill.get(s["code"], ()) if at_least(x, stg))
            vals = {"route": s["route"], "holders": holders, "base": len(base.get(s["route"], ()))}
            conn.execute(insert(HonorRarity).values(day=day, skill_code=s["code"], stage=stg, **vals)
                         .on_conflict_do_update(index_elements=["day", "skill_code", "stage"], set_=vals))
            n += 1
    conn.execute(delete(HonorRarity).where(HonorRarity.day < day - timedelta(days=KEEP_DAYS)))
    return n


def daily(conn: Connection) -> dict:
    """每日任務：補發先驅＋統計稀有度。"""
    return {"pioneers_added": award_pioneers(conn), "rarity_rows": compute_rarity(conn)}


if __name__ == "__main__":  # 每日：python -m pathpilot.honors daily
    from .db import get_engine

    if sys.argv[1:] != ["daily"]:
        sys.exit("用法：python -m pathpilot.honors daily")
    with get_engine().begin() as c:
        print(datetime.now(timezone.utc).isoformat(), "honors daily", daily(c))
