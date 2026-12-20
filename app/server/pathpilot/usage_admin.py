# 用途：M9-4 後台用量與費用（2026-12-02，PRD 第 5 節 F-ADM「用量：按用戶、技能、模型看費用；異常用戶暫停」）。
#   - 數據源：gen_usage 用量賬（費用為估算，單價見 mediagen／budget）；職缺判讀 tokens 沿用 budget（不歸屬用戶和技能）。
#   - 按技能歸屬（PRD 未寫明，按最保守做法）：ref「a<答題ID>…」→ 答題的技能；「q<題ID>…」→ 題目的技能；
#     題庫模板代碼（如 B1-1-fix-script-v1）→ 模板的技能；其餘（社群預審 p…、鏈接 l…、證明識別 idp…）歸「不歸屬技能」。
#   - 按用戶：近 N 天費用前 50（掩碼手機號、本月題內出圖／視頻已用與上限、是否暫停）；單用戶明細按用途×模型＋最近 30 條。
#   - 用戶級暫停：只停該用戶的題內生成（含切題判斷；排隊中的在執行前取消、不計額度）；評分、評審、社群預審照常；
#     須寫原因、記操作日誌；全局預算保險絲（budget）不變。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Connection

from . import budget, qbank, testgen
from .auth import mask_phone
from .models import GenUsage, TestGeneration, User

TOP_USERS = 50
RECENT = 30
REASON_MIN, REASON_MAX = 2, 200
NO_SKILL = "—"
USER_MSG = testgen.USER_PAUSED_MSG


class UsageAdminError(Exception):
    """後台用量管理錯誤（status＝HTTP 狀態碼）。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def _iso(v):
    return v.isoformat() if v else None


# ref → 技能：答題、題目、題庫模板三種，其他為空
_SKILL_SQL = """
WITH g AS (
  SELECT u.*, substring(u.ref from '^a([0-9]+)')::bigint AS aid, substring(u.ref from '^q([0-9]+)')::bigint AS qid
  FROM gen_usage u WHERE u.created_at >= :since
)
SELECT coalesce(ta.skill_code, q.skill_code, qt.skill_code) AS skill, count(*) AS calls,
       coalesce(sum(g.units), 0) AS units, coalesce(sum(g.tokens), 0) AS tokens,
       coalesce(sum(g.est_cost_cny), 0) AS cny, count(DISTINCT g.user_id) AS users
FROM g
LEFT JOIN test_attempts ta ON ta.id = g.aid
LEFT JOIN questions q ON q.id = g.qid
LEFT JOIN question_templates qt ON g.aid IS NULL AND g.qid IS NULL AND qt.code = g.ref
GROUP BY 1 ORDER BY cny DESC, calls DESC
"""


def by_skill(conn: Connection, days: int) -> list[dict]:
    """近 N 天按技能匯總（含技能名）；無法歸屬的合為「—」。"""
    names = dict(conn.execute(text("SELECT code, name FROM skills")).all())
    rows = conn.execute(text(_SKILL_SQL), {"since": _since(days)}).mappings().all()
    return [{"skill": r["skill"] or NO_SKILL, "name": names.get(r["skill"], "不归属技能" if not r["skill"] else ""),
             "calls": int(r["calls"]), "units": int(r["units"]), "tokens": int(r["tokens"]),
             "users": int(r["users"]), "est_cny": round(float(r["cny"]), 4)} for r in rows]


def by_model(conn: Connection, days: int) -> list[dict]:
    """近 N 天按模型匯總（含失敗次數）。"""
    rows = conn.execute(select(GenUsage.kind, GenUsage.model, func.count(),
                               func.count().filter(GenUsage.ok.is_(False)), func.sum(GenUsage.units),
                               func.sum(GenUsage.tokens), func.sum(GenUsage.est_cost_cny))
                        .where(GenUsage.created_at >= _since(days)).group_by(GenUsage.kind, GenUsage.model)
                        .order_by(func.sum(GenUsage.est_cost_cny).desc())).all()
    return [{"kind": k, "model": m, "calls": int(c), "failed": int(f), "units": int(u or 0), "tokens": int(t or 0),
             "est_cny": round(float(cny or 0), 4)} for k, m, c, f, u, t, cny in rows]


def _month_gen(conn: Connection, user_ids: list[int]) -> dict[int, dict]:
    """本月（北京時間自然月）題內生成已用張數／鏡頭數（口徑同 testgen：排隊、生成中、已完成、已清理都計）。"""
    if not user_ids:
        return {}
    ms = testgen.month_start(datetime.now(timezone.utc))
    rows = conn.execute(select(TestGeneration.user_id, TestGeneration.kind, func.count())
                        .where(TestGeneration.user_id.in_(user_ids), TestGeneration.created_at >= ms,
                               TestGeneration.status.in_(testgen.COUNTED))
                        .group_by(TestGeneration.user_id, TestGeneration.kind)).all()
    out = {u: {"image": 0, "video": 0} for u in user_ids}
    for u, k, n in rows:
        out[int(u)][k] = int(n)
    return out


def _user_rows(conn: Connection, ids: list[int]) -> dict[int, dict]:
    rows = conn.execute(select(User.id, User.phone, User.status, User.gen_paused_at, User.gen_pause_reason)
                        .where(User.id.in_(ids))).mappings().all() if ids else []
    return {r["id"]: {"phone_masked": mask_phone(r["phone"]), "status": r["status"],
                      "gen_paused": r["gen_paused_at"] is not None, "gen_paused_at": _iso(r["gen_paused_at"]),
                      "gen_pause_reason": r["gen_pause_reason"] or ""} for r in rows}


def by_user(conn: Connection, days: int) -> list[dict]:
    """近 N 天費用最高的用戶（前 50）；另把暫停中但不在前 50 的用戶附在後面，方便恢復。"""
    rows = conn.execute(select(GenUsage.user_id, func.count(), func.sum(GenUsage.units), func.sum(GenUsage.est_cost_cny))
                        .where(GenUsage.created_at >= _since(days), GenUsage.user_id.is_not(None))
                        .group_by(GenUsage.user_id).order_by(func.sum(GenUsage.est_cost_cny).desc(), GenUsage.user_id)
                        .limit(TOP_USERS)).all()
    stat = {int(u): {"calls": int(c), "units": int(n or 0), "est_cny": round(float(cny or 0), 4)} for u, c, n, cny in rows}
    paused = [int(u) for u in conn.execute(select(User.id).where(User.gen_paused_at.is_not(None))).scalars()
              if int(u) not in stat]
    ids = list(stat) + paused
    info, mon = _user_rows(conn, ids), _month_gen(conn, ids)
    zero = {"calls": 0, "units": 0, "est_cny": 0.0}
    return [{"user_id": u, **stat.get(u, zero), **info.get(u, {}), "month_gen": mon.get(u, {}),
             "month_limit": dict(testgen.MONTHLY)} for u in ids if u in info]


def summary(conn: Connection, days: int = 30) -> dict:
    """後台用量頁數據：預算狀態、按技能、按模型、按用途（沿用 budget.breakdown）、按用戶。"""
    bd = budget.breakdown(conn, days)
    return {"days": days, "budget": budget.status(conn), "by_skill": by_skill(conn, days), "by_model": by_model(conn, days),
            "by_purpose_model": bd["by_purpose_model"], "by_day": bd["by_day"], "jobs": bd["jobs"],
            "by_user": by_user(conn, days)}


def user_detail(conn: Connection, user_id: int, days: int = 30) -> dict:
    """單用戶近 N 天用量：按用途×模型匯總、最近 30 條（ref 只到答題／生成編號，不含提示詞）。"""
    info = _user_rows(conn, [user_id]).get(user_id)
    if info is None:
        raise UsageAdminError(404, "not_found", "帳號不存在")
    since = _since(days)
    agg = conn.execute(select(GenUsage.purpose, GenUsage.kind, GenUsage.model, func.count(),
                              func.count().filter(GenUsage.ok.is_(False)), func.sum(GenUsage.units),
                              func.sum(GenUsage.est_cost_cny))
                       .where(GenUsage.user_id == user_id, GenUsage.created_at >= since)
                       .group_by(GenUsage.purpose, GenUsage.kind, GenUsage.model)).all()
    recent = conn.execute(select(GenUsage.created_at, GenUsage.purpose, GenUsage.kind, GenUsage.model, GenUsage.ref,
                                 GenUsage.units, GenUsage.est_cost_cny, GenUsage.ok)
                          .where(GenUsage.user_id == user_id).order_by(GenUsage.id.desc()).limit(RECENT)).all()
    return {"user_id": user_id, "days": days, **info, "month_gen": _month_gen(conn, [user_id])[user_id],
            "month_limit": dict(testgen.MONTHLY),
            "by_purpose_model": [{"purpose": p, "kind": k, "model": m, "calls": int(c), "failed": int(f),
                                  "units": int(u or 0), "est_cny": round(float(cny or 0), 4)}
                                 for p, k, m, c, f, u, cny in agg],
            "recent": [{"at": _iso(t), "purpose": p, "kind": k, "model": m, "ref": r, "units": int(u),
                        "est_cny": round(float(cny or 0), 4), "ok": bool(ok)} for t, p, k, m, r, u, cny, ok in recent],
            "est_cny": round(sum(float(x[6] or 0) for x in agg), 4)}


def _reason(reason: str) -> str:
    s = " ".join((reason or "").split())
    if not (REASON_MIN <= len(s) <= REASON_MAX):
        raise UsageAdminError(400, "bad_reason", f"請填寫原因（{REASON_MIN}–{REASON_MAX} 字）")
    return s


def _lock(conn: Connection, user_id: int):
    r = conn.execute(select(User.id, User.gen_paused_at, User.gen_pause_reason).where(User.id == user_id)
                     .with_for_update()).first()
    if r is None:
        raise UsageAdminError(404, "not_found", "帳號不存在")
    return r


def pause(conn: Connection, user_id: int, reason: str, actor: str, ip: str = "") -> dict:
    """暫停用戶的題內生成：記原因；排隊中的生成改失敗（不計額度）；已在生成中的讓它完成。已暫停時 409。"""
    why = _reason(reason)
    r = _lock(conn, user_id)
    if r.gen_paused_at is not None:
        raise UsageAdminError(409, "already_paused", "該用戶的生成已是暫停狀態")
    t = datetime.now(timezone.utc)
    conn.execute(update(User).where(User.id == user_id).values(gen_paused_at=t, gen_pause_reason=why))
    n = conn.execute(update(TestGeneration).where(TestGeneration.user_id == user_id, TestGeneration.status == "queued")
                     .values(status="failed", error=USER_MSG + "（不计额度）", finished_at=t)).rowcount
    qbank.audit(conn, actor, "usage.user_pause", f"user:{user_id}", {"reason": why, "queued_cancelled": n}, ip)
    return {"ok": True, "queued_cancelled": n}


def resume(conn: Connection, user_id: int, reason: str, actor: str, ip: str = "") -> dict:
    """恢復用戶的題內生成；原因同樣必填（記日誌）。未暫停時 409。"""
    why = _reason(reason)
    r = _lock(conn, user_id)
    if r.gen_paused_at is None:
        raise UsageAdminError(409, "not_paused", "該用戶的生成不是暫停狀態")
    conn.execute(update(User).where(User.id == user_id).values(gen_paused_at=None, gen_pause_reason=""))
    qbank.audit(conn, actor, "usage.user_resume", f"user:{user_id}",
                {"reason": why, "pause_reason": r.gen_pause_reason, "paused_at": _iso(r.gen_paused_at)}, ip)
    return {"ok": True}
