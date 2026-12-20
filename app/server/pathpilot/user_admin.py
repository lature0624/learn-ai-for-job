# 用途：M9-3 後台用戶管理（2026-12-02，PRD 第 5 節 F-ADM「用戶：帳號、封禁、數據刪除」）。
#   - 查找：按用戶 ID 或手機號後 4 位；只返回掩碼手機號，完整號碼不出後台接口。
#   - 概況：帳號狀態、註冊／最近登錄、協議版本、有效會話與設備數、同設備其他帳號數、各類記錄數、積分餘額、技能階段。
#   - 封禁：須寫原因（2–200 字）；立即撤銷該用戶全部登錄會話（踢下線），之後登錄 403；評審派單自動排除（reviewers.is_active）。
#   - 解封：恢復 active，清空原因（歷史留在操作日誌）。
#   - 代為注銷：沿用 account.delete_account；二次確認＝請求帶 confirm「注销<用戶ID>」。
#   所有寫操作記操作日誌（actor＝後台帳號），日誌只記用戶 id，不記手機號。
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from . import account, points, qbank
from .auth import mask_phone
from .models import (AuthSession, CommunityPost, CommunityReply, DeviceLogin, LearnLink, ReviewerGrant, TestAttempt,
                     TestGeneration, TestUpload, User, UserSkillStatus, WorkIdentity)

SEARCH_LIMIT = 50
REASON_MIN, REASON_MAX = 2, 200


class UserAdminError(Exception):
    """後台用戶管理錯誤（status＝HTTP 狀態碼）。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if v else None


def _row(r) -> dict:
    return {"id": r["id"], "phone_masked": mask_phone(r["phone"]), "status": r["status"],
            "created_at": _iso(r["created_at"]), "last_login_at": _iso(r["last_login_at"]),
            "ban_reason": r["ban_reason"] or "", "banned_at": _iso(r["banned_at"])}


_COLS = (User.id, User.phone, User.status, User.created_at, User.last_login_at, User.ban_reason, User.banned_at)


def search(conn: Connection, q: str) -> dict:
    """查找帳號：q 為用戶 ID（純數字且不是 4 位）、或手機號後 4 位（4 位數字）；可加前綴「id:」強制按 ID。"""
    q = (q or "").strip()
    by_id = q.lower().startswith("id:")
    if by_id:
        q = q[3:].strip()
    if not q.isdigit() or len(q) > 18:
        raise UserAdminError(400, "bad_query", "請輸入用戶 ID 或手機號後 4 位")
    if by_id or len(q) != 4:
        rows = conn.execute(select(*_COLS).where(User.id == int(q))).mappings().all()
        mode = "id"
    else:
        rows = conn.execute(select(*_COLS).where(User.phone.like(f"%{q}")).order_by(User.id.desc())
                            .limit(SEARCH_LIMIT + 1)).mappings().all()
        mode = "last4"
    more = len(rows) > SEARCH_LIMIT
    return {"mode": mode, "items": [_row(r) for r in rows[:SEARCH_LIMIT]], "more": more}


def _get(conn: Connection, user_id: int, lock: bool = False):
    q = select(*_COLS).where(User.id == user_id)
    if lock:
        q = q.with_for_update()
    r = conn.execute(q).mappings().first()
    if r is None:
        raise UserAdminError(404, "not_found", "帳號不存在")
    return r


def _cnt(conn: Connection, model, user_id: int, *cond) -> int:
    return conn.execute(select(func.count()).select_from(model).where(model.user_id == user_id, *cond)).scalar() or 0


def overview(conn: Connection, user_id: int) -> dict:
    """帳號概況（不含完整手機號、不含作答內容）。"""
    r = _get(conn, user_id)
    t = _now()
    u = conn.execute(select(User.legal_version, User.legal_agreed_at, User.gen_paused_at, User.gen_pause_reason)
                     .where(User.id == user_id)).first()
    devices = list(conn.execute(select(DeviceLogin.device_id).where(DeviceLogin.user_id == user_id)).scalars())
    others = 0
    if devices:
        others = conn.execute(select(func.count(func.distinct(DeviceLogin.user_id))).where(
            DeviceLogin.device_id.in_(devices), DeviceLogin.user_id != user_id)).scalar() or 0
    stages = conn.execute(select(UserSkillStatus.stage, func.count()).where(
        UserSkillStatus.user_id == user_id, UserSkillStatus.stage != "not_started")
        .group_by(UserSkillStatus.stage)).all()
    counts = {
        "sessions_active": _cnt(conn, AuthSession, user_id, AuthSession.revoked_at.is_(None), AuthSession.expires_at > t),
        "devices": len(devices),
        "other_accounts_on_devices": others,
        "attempts": _cnt(conn, TestAttempt, user_id),
        "attempts_passed": _cnt(conn, TestAttempt, user_id, TestAttempt.passed.is_(True)),
        "generations": _cnt(conn, TestGeneration, user_id),
        "generations_busy": _cnt(conn, TestGeneration, user_id, TestGeneration.status.in_(("queued", "running"))),
        "uploads": _cnt(conn, TestUpload, user_id),
        "links": _cnt(conn, LearnLink, user_id),
        "community_posts": _cnt(conn, CommunityPost, user_id),
        "community_replies": _cnt(conn, CommunityReply, user_id),
        "reviewer_grants_active": _cnt(conn, ReviewerGrant, user_id, ReviewerGrant.status == "active"),
        "work_identities_verified": _cnt(conn, WorkIdentity, user_id, WorkIdentity.status == "verified"),
    }
    return _row(r) | {"legal_version": u.legal_version if u else "", "legal_agreed_at": _iso(u.legal_agreed_at if u else None),
                      "gen_paused": bool(u and u.gen_paused_at), "gen_pause_reason": (u.gen_pause_reason if u else "") or "",
                      "points": points.balance(conn, user_id), "skill_stages": {s: n for s, n in stages},
                      "counts": counts}


def _reason(reason: str) -> str:
    s = " ".join((reason or "").split())
    if not (REASON_MIN <= len(s) <= REASON_MAX):
        raise UserAdminError(400, "bad_reason", f"請填寫原因（{REASON_MIN}–{REASON_MAX} 字）")
    return s


def ban(conn: Connection, user_id: int, reason: str, actor: str, ip: str = "") -> dict:
    """封禁：狀態改 banned、記原因、撤銷全部登錄會話；已封禁時 409。返回撤銷的會話數。"""
    why = _reason(reason)
    r = _get(conn, user_id, lock=True)
    if r["status"] == "banned":
        raise UserAdminError(409, "already_banned", "該帳號已是封禁狀態")
    t = _now()
    conn.execute(update(User).where(User.id == user_id).values(status="banned", ban_reason=why, banned_at=t))
    n = conn.execute(update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
                     .values(revoked_at=t)).rowcount
    qbank.audit(conn, actor, "user.ban", f"user:{user_id}", {"reason": why, "sessions_revoked": n, "from": r["status"]}, ip)
    return {"ok": True, "sessions_revoked": n}


def unban(conn: Connection, user_id: int, reason: str, actor: str, ip: str = "") -> dict:
    """解封：恢復 active、清空封禁原因；原因同樣必填（記日誌）。未封禁時 409。"""
    why = _reason(reason)
    r = _get(conn, user_id, lock=True)
    if r["status"] != "banned":
        raise UserAdminError(409, "not_banned", "該帳號不是封禁狀態")
    conn.execute(update(User).where(User.id == user_id).values(status="active", ban_reason="", banned_at=None))
    qbank.audit(conn, actor, "user.unban", f"user:{user_id}",
                {"reason": why, "ban_reason": r["ban_reason"], "banned_at": _iso(r["banned_at"])}, ip)
    return {"ok": True}


def confirm_text(user_id: int) -> str:
    """後台代為注銷的二次確認文字。"""
    return f"{account.CONFIRM_TEXT}{user_id}"


def delete(conn: Connection, user_id: int, confirm: str, reason: str, actor: str, ip: str = "",
           media_root: Path | None = None) -> dict:
    """後台代為注銷：校驗二次確認與原因後沿用 account.delete_account；另記一條後台操作日誌。"""
    why = _reason(reason)
    if (confirm or "").strip() != confirm_text(user_id):
        raise UserAdminError(400, "confirm", f"請輸入「{confirm_text(user_id)}」確認注銷")
    _get(conn, user_id)
    stats = account.delete_account(conn, user_id, media_root)  # 生成中 409、不存在 404（HTTPException）
    qbank.audit(conn, actor, "user.admin_delete", f"user:{user_id}", {"reason": why, **stats}, ip)
    return {"ok": True, "stats": stats}
