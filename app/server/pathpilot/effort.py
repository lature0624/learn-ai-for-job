# 用途：M12-5（a）努力線後端（2026-12-07，遊戲化討論稿「二之一、兩條線」：努力線多給、常給、不會失去，XP 不進總榜）。
#       ① XP 流水 xp_events：從現有來源補記（冪等，(user, kind, ref) 唯一），只增不減——來源之後被刪、被隱藏也不扣；
#          來源與分值見 SOURCES：交卷（微驗證 10、作品題 30，超時作廢不給）、提交同行評審 15、
#          社群發帖 5／回覆 3／學習鏈接 5（三者合計每天最多 COMMUNITY_DAY_CAP=15，防刷）。
#       ② 角色等級：Lv1 起，Lv L→L+1 需 50＋25×(L−1) XP，最高 99（純函數 level_of）。
#       ③ 每日目標：10／20／30／50 XP 可選，默認 10（≈ 1 次微驗證，最容易達成）。
#       ④ 連續天數：北京時間每天有任何 XP 即算 1 天；今天還沒有時，截至昨天的連續天數仍保留（今天內補上不斷）。
#       ⑤ 日常成就：按累計數據判定的固定規則表 ACHIEVEMENTS（只看努力線，不給實力勳章）。
#       口徑（PRD 未寫明，按最保守做法先定，記待提醒）：分值、上限、等級曲線、日界（UTC+8，國際化時改用戶時區）。
#       調用時機：GET /api/me/effort 時先 sync 本人；不需要定時任務。
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import (ArenaPlay, CommunityPost, CommunityReply, EffortPref, LearnLink, ReviewAssignment, TestAttempt,
                     XpEvent)
from .quota import TZ
from .sim_tasks import SIMS, token_level

GOAL_OPTIONS = (10, 20, 30, 50)
DEFAULT_GOAL = 10
MAX_LEVEL = 99
COMMUNITY_DAY_CAP = 15
CAPPED = {"post", "reply", "link"}
LOCK_NS = 1205   # pg_advisory_xact_lock(LOCK_NS, user_id)：同一用戶的補記串行
RECENT_N = 10

# kind → (XP, 中文名)
XP_RULES = {
    "test_micro": (10, "完成一次微验证"),
    "test_work": (30, "提交一次作品验证"),
    "review": (15, "完成一份同行评审"),
    "post": (5, "在社群发帖"),
    "reply": (3, "在社群回复"),
    "link": (5, "推荐学习链接"),
    "arena_daily": (10, "今日挑战过关"),   # M16-5：每天最多 1 次
    "arena": (3, "训练场过关"),             # M16-5：同一训练每天只记首次过关
    "arena_level": (5, "训练场新关卡"),     # M16-5b：每个训练每一关只记首次通过
}

# 日常成就：(代碼, 名稱, 說明, 指標, 門檻)
ACHIEVEMENTS = (
    ("first_test", "第一步", "完成第一次测试", "tests", 1),
    ("tests_10", "勤练十次", "累计完成 10 次测试", "tests", 10),
    ("first_review", "热心评审", "完成第一份同行评审", "reviews", 1),
    ("reviews_10", "评审达人", "累计完成 10 份同行评审", "reviews", 10),
    ("first_share", "乐于分享", "第一次在社群发帖、回复或推荐链接", "community", 1),
    ("streak_3", "三天不断", "连续 3 天有进展", "best_streak", 3),
    ("streak_7", "一周坚持", "连续 7 天有进展", "best_streak", 7),
    ("streak_30", "月度坚持", "连续 30 天有进展", "best_streak", 30),
    ("goal_7", "目标达人", "累计 7 天达成每日目标", "goal_days", 7),
    ("level_5", "小有所成", "角色达到 5 级", "level", 5),
    ("level_10", "渐入佳境", "角色达到 10 级", "level", 10),
)


class EffortError(Exception):
    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


# ---- 純函數 ----
def day_of(t: datetime) -> date:
    """北京時間日期（純函數）。"""
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(TZ).date()


def level_cost(lv: int) -> int:
    """Lv lv → lv+1 所需 XP（純函數）。"""
    return 50 + 25 * (lv - 1)


def level_of(xp: int) -> dict:
    """累計 XP → 等級、本級已得、升級所需、升級還差（純函數）；滿級 into=need=0。"""
    lv, left = 1, max(0, int(xp))
    while lv < MAX_LEVEL and left >= level_cost(lv):
        left -= level_cost(lv)
        lv += 1
    if lv >= MAX_LEVEL:
        return {"level": MAX_LEVEL, "into": 0, "need": 0, "to_next": 0, "max": True}
    need = level_cost(lv)
    return {"level": lv, "into": left, "need": need, "to_next": need - left, "max": False}


def streaks(days: set[date], today: date) -> dict:
    """連續天數（純函數）：current＝截至今天（今天沒有則截至昨天）的連續天數；best＝歷史最長；today_done＝今天是否已有進展。"""
    today_done = today in days
    end = today if today_done else today - timedelta(days=1)
    cur = 0
    while end - timedelta(days=cur) in days:
        cur += 1
    best, run, prev = 0, 0, None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        best, prev = max(best, run), d
    return {"current": cur, "best": max(best, cur), "today_done": today_done}


def apply_caps(items: list[dict], used: dict[date, int]) -> list[dict]:
    """社群類每日上限（純函數）：items 按時間排序 [{kind, ref, at, xp}]；used＝各日已記的社群 XP。
    超上限的部分截斷（可能給 0 分，0 分也記一條以免日後重算）；返回帶最終 xp 與 day 的列表。"""
    used = dict(used)
    out = []
    for it in sorted(items, key=lambda x: (x["at"], x["kind"], x["ref"])):
        d = day_of(it["at"])
        xp = it["xp"]
        if it["kind"] in CAPPED:
            xp = max(0, min(xp, COMMUNITY_DAY_CAP - used.get(d, 0)))
            used[d] = used.get(d, 0) + xp
        out.append(dict(it, xp=xp, day=d))
    return out


def achievements(stats: dict) -> list[dict]:
    """日常成就判定（純函數）：stats 含 tests／reviews／community／best_streak／goal_days／level。"""
    out = []
    for code, name, desc, key, need in ACHIEVEMENTS:
        have = int(stats.get(key, 0))
        out.append({"code": code, "name": name, "desc": desc, "need": need,
                    "have": min(have, need), "done": have >= need})
    return out


# ---- 補記 ----
def _pending(conn: Connection, uid: int) -> list[dict]:
    """各來源中尚未記入 xp_events 的事件。"""
    done = {(k, r) for k, r in conn.execute(select(XpEvent.kind, XpEvent.ref).where(XpEvent.user_id == uid))}
    items: list[dict] = []

    def add(kind: str, ref: str, at: datetime | None, skill: str | None) -> None:
        if at is not None and (kind, ref) not in done:
            items.append({"kind": kind, "ref": ref, "at": at, "xp": XP_RULES[kind][0], "skill": skill})

    for r in conn.execute(select(TestAttempt.id, TestAttempt.kind, TestAttempt.finished_at, TestAttempt.skill_code)
                          .where(TestAttempt.user_id == uid, TestAttempt.status == "submitted")):
        add("test_work" if r.kind == "work" else "test_micro", f"a:{r.id}", r.finished_at, r.skill_code)
    for r in conn.execute(select(ReviewAssignment.id, ReviewAssignment.closed_at, ReviewAssignment.skill_code)
                          .where(ReviewAssignment.user_id == uid, ReviewAssignment.status == "submitted")):
        add("review", f"r:{r.id}", r.closed_at, r.skill_code)
    for r in conn.execute(select(CommunityPost.id, CommunityPost.created_at, CommunityPost.skill_code)
                          .where(CommunityPost.user_id == uid, CommunityPost.status == "active")):
        add("post", f"p:{r.id}", r.created_at, r.skill_code)
    for r in conn.execute(select(CommunityReply.id, CommunityReply.created_at, CommunityPost.skill_code)
                          .join(CommunityPost, CommunityPost.id == CommunityReply.post_id)
                          .where(CommunityReply.user_id == uid, CommunityReply.status == "active")):
        add("reply", f"c:{r.id}", r.created_at, r.skill_code)
    for r in conn.execute(select(LearnLink.id, LearnLink.created_at, LearnLink.skill_code)
                          .where(LearnLink.user_id == uid, LearnLink.status == "active")):
        add("link", f"l:{r.id}", r.created_at, r.skill_code)
    skill_of = {k: v["skill"] for k, v in SIMS.items()}
    for r in conn.execute(select(ArenaPlay.sim, ArenaPlay.daily, ArenaPlay.created_at, ArenaPlay.token)
                          .where(ArenaPlay.user_id == uid, ArenaPlay.passed).order_by(ArenaPlay.id)):
        ref = f"d:{r.daily}" if r.daily else f"{r.sim}:{day_of(r.created_at)}"
        add("arena_daily" if r.daily else "arena", ref, r.created_at, skill_of.get(r.sim))
        done.add(("arena_daily" if r.daily else "arena", ref))
        if r.token.count(".") == 2:  # 帶關卡的局（今日挑戰和舊局不算闖關）
            ref = f"{r.sim}:{token_level(r.token)}"
            add("arena_level", ref, r.created_at, skill_of.get(r.sim))
            done.add(("arena_level", ref))
    return items


def sync(conn: Connection, uid: int) -> int:
    """把本人各來源的新事件補記進 xp_events（冪等）；返回本次新增 XP。"""
    conn.execute(text("SELECT pg_advisory_xact_lock(:ns, :uid)"), {"ns": LOCK_NS, "uid": int(uid)})
    items = _pending(conn, uid)
    if not items:
        return 0
    days = {day_of(i["at"]) for i in items if i["kind"] in CAPPED}
    used: dict[date, int] = {}
    if days:
        used = {d: int(x) for d, x in conn.execute(
            select(XpEvent.day, func.sum(XpEvent.xp)).where(
                XpEvent.user_id == uid, XpEvent.kind.in_(CAPPED), XpEvent.day.in_(days)).group_by(XpEvent.day))}
    rows = apply_caps(items, used)
    conn.execute(insert(XpEvent).values([
        {"user_id": uid, "kind": r["kind"], "ref": r["ref"], "xp": r["xp"], "day": r["day"], "occurred_at": r["at"],
         "skill_code": r.get("skill")}
        for r in rows]).on_conflict_do_nothing(constraint="uq_xp_events_user_kind_ref"))
    return sum(r["xp"] for r in rows)


# ---- 讀與設置 ----
def get_goal(conn: Connection, uid: int) -> int:
    """本人每日目標 XP（未設置＝默認）。"""
    g = conn.execute(select(EffortPref.daily_goal).where(EffortPref.user_id == uid)).scalar()
    return int(g) if g in GOAL_OPTIONS else DEFAULT_GOAL


def set_goal(conn: Connection, uid: int, goal: int) -> dict:
    """設置每日目標（只能選 GOAL_OPTIONS）。"""
    if goal not in GOAL_OPTIONS:
        raise EffortError(422, "bad_goal", f"每日目标只能选 {'／'.join(map(str, GOAL_OPTIONS))} XP")
    conn.execute(insert(EffortPref).values(user_id=uid, daily_goal=goal).on_conflict_do_update(
        index_elements=["user_id"], set_={"daily_goal": goal, "updated_at": func.now()}))
    return {"daily_goal": goal}


def summary(conn: Connection, uid: int, now: datetime | None = None) -> dict:
    """努力線總覽：先補記，再給 XP、等級、今日目標、連續天數、近 7 天、日常成就、最近記錄。"""
    sync(conn, uid)
    now = now or datetime.now(timezone.utc)
    today = day_of(now)
    goal = get_goal(conn, uid)
    by_day = {d: int(x) for d, x in conn.execute(
        select(XpEvent.day, func.sum(XpEvent.xp)).where(XpEvent.user_id == uid).group_by(XpEvent.day))}
    kinds = {k: int(n) for k, n in conn.execute(
        select(XpEvent.kind, func.count()).where(XpEvent.user_id == uid).group_by(XpEvent.kind))}
    total = sum(by_day.values())
    lv = level_of(total)
    st = streaks({d for d, x in by_day.items() if x > 0}, today)
    goal_days = sum(1 for x in by_day.values() if x >= goal)
    stats = {"tests": kinds.get("test_micro", 0) + kinds.get("test_work", 0), "reviews": kinds.get("review", 0),
             "community": kinds.get("post", 0) + kinds.get("reply", 0) + kinds.get("link", 0),
             "best_streak": st["best"], "goal_days": goal_days, "level": lv["level"]}
    today_xp = by_day.get(today, 0)
    week = [{"day": (today - timedelta(days=i)).isoformat(), "xp": by_day.get(today - timedelta(days=i), 0)}
            for i in range(6, -1, -1)]
    recent = [{"kind": r.kind, "label": XP_RULES.get(r.kind, (0, r.kind))[1], "xp": r.xp,
               "at": r.occurred_at.isoformat()} for r in conn.execute(
        select(XpEvent.kind, XpEvent.xp, XpEvent.occurred_at).where(XpEvent.user_id == uid, XpEvent.xp > 0)
        .order_by(XpEvent.occurred_at.desc(), XpEvent.id.desc()).limit(RECENT_N))]
    return {"xp_total": total, "level": lv,
            "today": {"day": today.isoformat(), "xp": today_xp, "goal": goal, "met": today_xp >= goal},
            "goal_options": list(GOAL_OPTIONS), "streak": st, "goal_days": goal_days, "week": week,
            "achievements": achievements(stats), "recent": recent,
            "rules": [{"kind": k, "xp": v[0], "label": v[1]} for k, v in XP_RULES.items()],
            "community_day_cap": COMMUNITY_DAY_CAP}
