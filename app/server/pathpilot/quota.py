# 用途：M3-3 測試次數規則（2026-12-01）。PRD F-TST-3：
#       ① 每項技能每週可開始 2 道；② 未通過（交卷未過或超時作廢）後隔 24 小時才能重測該技能；
#       ③ 每項技能累計免費 6 道，之後用積分換（M8-1：每兌換 1 次，該技能上限加 1，見 points.exchange）；④ 每人每天合計最多 3 道。
#       PRD 未寫明的口徑按最保守做法先定（已記入 PROJECT_STATUS 待確認）：
#       - 「週」「天」按北京時間自然週（週一 00:00 起）和自然日計；
#       - 每次「開題」都算 1 道（含之後作廢、提前交卷）；續做作答中的題不再計數；
#       - 通過後仍可再測，同樣計數；
#       - 多項同時不滿足時，提示最晚解除的那一項（免費次數用完優先提示）。
#       - M4-6：作品題等待人工評審期間不計未通過；評審未通過的重測間隔從評審時間起算。
#       - M15-10：平台欠費導致無法作答而作廢（status=void）的不計入任何次數，也不觸發重測間隔。
#       開題時在事務內對該用戶加 PostgreSQL 事務級咨詢鎖，防止並發開題繞過限額。
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection

from .models import TestAttempt

TZ = ZoneInfo("Asia/Shanghai")  # 本期只服務內地及香港，均為 UTC+8
WEEK_PER_SKILL = 2     # 每技能每週可開始道數
FAIL_COOLDOWN_H = 24   # 未通過後的重測間隔（小時）
FREE_PER_SKILL = 6     # 每技能累計免費道數
DAY_TOTAL = 3          # 每人每天合計道數
LOCK_NS = 7_303_000_000_000  # 咨詢鎖鍵空間（加 user_id），避免與其他用途衝突


def _now() -> datetime:
    from .attempts import now  # 與答題流程共用時鐘（測試可替換 attempts.now）
    return now()


def day_start(t: datetime) -> datetime:
    """t 所在北京時間自然日的 00:00（帶時區）。"""
    lt = t.astimezone(TZ)
    return lt.replace(hour=0, minute=0, second=0, microsecond=0)


def week_start(t: datetime) -> datetime:
    """t 所在北京時間自然週（週一起）的 00:00（帶時區）。"""
    d = day_start(t)
    return d - timedelta(days=d.weekday())


def _iso(v: datetime | None) -> str | None:
    return v.astimezone(timezone.utc).isoformat() if v else None


def status(conn: Connection, user_id: int, skill_code: str, t: datetime | None = None) -> dict:
    """該用戶該技能的次數狀態：已用／上限、是否可開新題、不可開的原因和解除時間（UTC ISO）。
    有同技能作答中的題時 resume=True、allowed=True（續做不計數）。"""
    t = t or _now()
    A = TestAttempt
    mine = (A.user_id == user_id) & (A.status != "void") & A.recheck_id.is_(None)  # M17-12：複核作答不計次數； M15-10：平台故障作廢的不計次數、不觸發重測間隔
    ws, ds = week_start(t), day_start(t)
    week_used = conn.execute(select(func.count()).where(mine, A.skill_code == skill_code, A.started_at >= ws)).scalar_one()
    day_used = conn.execute(select(func.count()).where(mine, A.started_at >= ds)).scalar_one()
    free_used = conn.execute(select(func.count()).where(mine, A.skill_code == skill_code)).scalar_one()
    from . import points  # 延遲導入，避免循環
    bought = points.credits(conn, user_id, skill_code)
    free_limit = FREE_PER_SKILL + bought
    resume = conn.execute(select(func.count()).where(A.user_id == user_id, A.skill_code == skill_code, A.status == "active")).scalar_one() > 0
    last = conn.execute(select(A.passed, A.status, A.finished_at, A.result).where(mine, A.skill_code == skill_code,
                                                                                  A.status != "active")
                        .order_by(A.finished_at.desc().nulls_last(), A.id.desc()).limit(1)).first()
    cooldown_until = None
    res = (last.result or {}) if last is not None else {}
    # M4-6：作品題等待評審期間不算未通過、不觸發重測間隔；評審判未通過後從評審時間起算
    waiting_review = last is not None and last.passed is None and bool(res.get("pending_review"))
    if last is not None and not last.passed and last.finished_at is not None and not waiting_review:
        base = last.finished_at
        rv = (res.get("review") or {}).get("reviewed_at")
        if rv:
            try:
                base = max(base, datetime.fromisoformat(rv))
            except ValueError:
                pass
        cu = base + timedelta(hours=FAIL_COOLDOWN_H)
        if cu > t:
            cooldown_until = cu

    blocks: list[tuple[str, datetime | None, str]] = []
    if free_used >= free_limit:
        msg = (f"这项技能的 {FREE_PER_SKILL} 次免费测试" + (f"和 {bought} 次兑换次数" if bought else "")
               + f"已用完，可用 {points.EXCHANGE_COST} 积分兑换 1 次")
        blocks.append(("free_used_up", None, msg))
    if cooldown_until:
        blocks.append(("cooldown", cooldown_until, f"上次未通过，需间隔 {FAIL_COOLDOWN_H} 小时才能重测这项技能"))
    if week_used >= WEEK_PER_SKILL:
        blocks.append(("weekly", ws + timedelta(days=7), f"这项技能本周已测 {WEEK_PER_SKILL} 次，下周一可再测"))
    if day_used >= DAY_TOTAL:
        blocks.append(("daily", ds + timedelta(days=1), f"今天已测 {DAY_TOTAL} 次（所有技能合计），明天可再测"))

    reason_code = reason = next_at = None
    if blocks and not resume:
        perm = [b for b in blocks if b[1] is None]
        code, nxt, msg = perm[0] if perm else max(blocks, key=lambda b: b[1])
        reason_code, reason, next_at = code, msg, nxt
    return {
        "allowed": resume or not blocks, "resume": resume,
        "reason_code": reason_code, "reason": reason, "next_at": _iso(next_at),
        "week_used": week_used, "week_limit": WEEK_PER_SKILL,
        "day_used": day_used, "day_limit": DAY_TOTAL,
        "free_used": free_used, "free_limit": free_limit, "bought": bought,
        "exchange_cost": points.EXCHANGE_COST,
        "cooldown_until": _iso(cooldown_until),
    }


def lock(conn: Connection, user_id: int) -> None:
    """加用戶級事務咨詢鎖（開題、兌換次數共用）。"""
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_NS + int(user_id)})


def check(conn: Connection, user_id: int, skill_code: str) -> None:
    """開新題前調用（attempts.start 的 quota_check）：加用戶級事務鎖後檢查，不滿足拋 TestError(429)。"""
    from .attempts import TestError
    lock(conn, user_id)
    st = status(conn, user_id, skill_code)
    if not st["allowed"]:
        raise TestError(429, st["reason"])
