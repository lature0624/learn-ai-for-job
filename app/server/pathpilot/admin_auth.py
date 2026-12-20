# 用途：M9-1 後台獨立登錄（2026-12-02，PRD 第 7 節「後台獨立登錄和操作日誌」）。
#       後台帳號（scrypt 密碼）、登錄會話（8 小時，只存令牌摘要）、防刷（帳號連錯 5 次鎖 15 分鐘；
#       同一 IP 每小時失敗 20 次即拒）、操作日誌查詢。帳號只能在本機命令行管理：
#         .venv/bin/python -m pathpilot.admin_auth create <帳號>    # 交互輸入密碼（或從標準輸入讀一行）
#         .venv/bin/python -m pathpilot.admin_auth passwd <帳號> | disable <帳號> | enable <帳號> | list
from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import Connection, delete, func, insert, select, update

from .models import AdminAuditLog, AdminSession, AdminUser
from .qbank import audit

SESSION_HOURS = 8
MAX_FAILS = 5            # 帳號連續失敗次數上限
LOCK_MINUTES = 15
IP_FAILS_PER_HOUR = 20   # 同一 IP 每小時失敗上限
MIN_PW_LEN = 10
MIN_PW_LEN_SYM = 8  # 2026-12-04 用戶要求：含字母、數字和符號時可 8 位
_NAME = re.compile(r"^[a-z][a-z0-9_]{2,31}$")
_EMAIL = re.compile(r"^[a-z0-9._%+-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)+$")  # 2026-12-04 用戶要求帳號可用郵箱（≤32 位）
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}  # 約 16MB 內存


class AdminAuthError(Exception):
    """後台登錄錯誤；code 給前端判斷。"""

    def __init__(self, code: str, msg: str):
        super().__init__(msg)
        self.code, self.msg = code, msg


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(pw: str) -> str:
    """scrypt 哈希，格式 scrypt$n$r$p$鹽$摘要（base64）。"""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, dklen=32, **_SCRYPT)
    b = lambda x: base64.b64encode(x).decode()  # noqa: E731
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${b(salt)}${b(dk)}"


def verify_password(pw: str, stored: str) -> bool:
    """核對密碼；格式不對返回 False。"""
    try:
        kind, n, r, p, salt, dk = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(base64.b64decode(dk)))
        return hmac.compare_digest(got, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def check_password_rule(pw: str) -> None:
    """密碼規則：須同時含字母和數字，且至少 10 位；另含符號時至少 8 位。"""
    pw = pw or ""
    sym = re.search(r"[^A-Za-z0-9]", pw)
    if (not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw)
            or len(pw) < (MIN_PW_LEN_SYM if sym else MIN_PW_LEN)):
        raise AdminAuthError("weak_password",
                             f"密碼須同時含字母和數字，至少 {MIN_PW_LEN} 位；另含符號時至少 {MIN_PW_LEN_SYM} 位")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------- 帳號管理（命令行用） ----------------

def create_user(conn: Connection, username: str, pw: str, actor: str = "cli") -> int:
    """建立後台帳號；帳號為 3–32 位小寫字母開頭（字母數字下劃線），或不超過 32 位的小寫郵箱。返回 id。"""
    if not (_NAME.match(username or "") or (len(username) <= 32 and _EMAIL.match(username))):
        raise AdminAuthError("bad_username", "帳號須為 3–32 位小寫字母、數字或下劃線（字母開頭），或不超過 32 位的郵箱")
    check_password_rule(pw)
    if conn.execute(select(AdminUser.id).where(AdminUser.username == username)).first():
        raise AdminAuthError("exists", "帳號已存在")
    uid = conn.execute(insert(AdminUser).values(username=username, pw_hash=hash_password(pw))
                       .returning(AdminUser.id)).scalar_one()
    audit(conn, actor, "admin.user_create", username)
    return uid


def set_password(conn: Connection, username: str, pw: str, actor: str = "cli") -> None:
    """重設密碼並登出該帳號全部會話、解除鎖定。"""
    check_password_rule(pw)
    uid = conn.execute(select(AdminUser.id).where(AdminUser.username == username)).scalar()
    if uid is None:
        raise AdminAuthError("not_found", "帳號不存在")
    conn.execute(update(AdminUser).where(AdminUser.id == uid)
                 .values(pw_hash=hash_password(pw), fail_count=0, locked_until=None))
    conn.execute(delete(AdminSession).where(AdminSession.admin_id == uid))
    audit(conn, actor, "admin.passwd", username)


def set_status(conn: Connection, username: str, active: bool, actor: str = "cli") -> None:
    """停用／啟用帳號；停用即登出全部會話。"""
    uid = conn.execute(select(AdminUser.id).where(AdminUser.username == username)).scalar()
    if uid is None:
        raise AdminAuthError("not_found", "帳號不存在")
    conn.execute(update(AdminUser).where(AdminUser.id == uid)
                 .values(status="active" if active else "disabled", fail_count=0, locked_until=None))
    if not active:
        conn.execute(delete(AdminSession).where(AdminSession.admin_id == uid))
    audit(conn, actor, "admin.enable" if active else "admin.disable", username)


def list_users(conn: Connection) -> list[dict]:
    """後台帳號列表（不含密碼摘要）。"""
    rows = conn.execute(select(AdminUser.id, AdminUser.username, AdminUser.status, AdminUser.locked_until,
                               AdminUser.last_login_at, AdminUser.created_at).order_by(AdminUser.id)).mappings()
    return [dict(r) for r in rows]


# ---------------- 登錄與會話 ----------------

def _ip_fails(conn: Connection, ip: str) -> int:
    since = _now() - timedelta(hours=1)
    return conn.execute(select(func.count()).select_from(AdminAuditLog).where(
        AdminAuditLog.action == "admin.login_fail", AdminAuditLog.ip == ip[:64],
        AdminAuditLog.created_at >= since)).scalar_one()


def login(conn: Connection, username: str, pw: str, ip: str) -> dict:
    """登錄；成功返回 {token, username, expires_at}。失敗統一提示，不透露帳號是否存在；寫操作日誌。
    注意：失敗時也要提交事務（失敗計數、日誌），調用方須在異常前 commit——這裡不拋異常，改返回 error。"""
    if _ip_fails(conn, ip) >= IP_FAILS_PER_HOUR:
        return {"error": AdminAuthError("ip_limited", "嘗試次數過多，請 1 小時後再試")}
    u = conn.execute(select(AdminUser.__table__).where(
        AdminUser.username == (username or "")[:32])).mappings().first()
    now = _now()
    if u and u["locked_until"] and u["locked_until"] > now:
        audit(conn, "admin:" + u["username"], "admin.login_fail", u["username"], {"why": "locked"}, ip)
        return {"error": AdminAuthError("locked", "帳號已暫時鎖定，請稍後再試")}
    ok = bool(u) and u["status"] == "active" and verify_password(pw or "", u["pw_hash"])
    if not u:
        verify_password(pw or "", hash_password("x"))  # 抹平時間差
    if not ok:
        # M10-6：不存在的帳號名可能是誤輸入的密碼，只記前 2 字＋長度
        who = (username or "")[:32] if u else f"{(username or '')[:2]}***({len(username or '')})"
        if u:
            fc = u["fail_count"] + 1
            vals = {"fail_count": fc}
            if fc >= MAX_FAILS:
                vals = {"fail_count": 0, "locked_until": now + timedelta(minutes=LOCK_MINUTES)}
            conn.execute(update(AdminUser).where(AdminUser.id == u["id"]).values(**vals))
        audit(conn, "admin:?", "admin.login_fail", who, {}, ip)
        return {"error": AdminAuthError("bad_login", "帳號或密碼錯誤")}
    token = secrets.token_urlsafe(32)
    exp = now + timedelta(hours=SESSION_HOURS)
    conn.execute(delete(AdminSession).where(AdminSession.expires_at < now))
    conn.execute(insert(AdminSession).values(token_hash=_token_hash(token), admin_id=u["id"], ip=ip[:64],
                                             expires_at=exp))
    conn.execute(update(AdminUser).where(AdminUser.id == u["id"])
                 .values(fail_count=0, locked_until=None, last_login_at=now))
    audit(conn, "admin:" + u["username"], "admin.login", u["username"], {}, ip)
    return {"token": token, "username": u["username"], "expires_at": exp.isoformat()}


def resolve(conn: Connection, token: str) -> dict | None:
    """憑會話令牌找後台帳號（未過期且帳號 active）；返回 {id, username} 或 None。"""
    if not token or len(token) > 128:
        return None
    r = conn.execute(select(AdminUser.id, AdminUser.username).join(AdminSession, AdminSession.admin_id == AdminUser.id)
                     .where(AdminSession.token_hash == _token_hash(token), AdminSession.expires_at > _now(),
                            AdminUser.status == "active")).mappings().first()
    return dict(r) if r else None


def logout(conn: Connection, token: str) -> None:
    """登出（刪除該會話）。"""
    conn.execute(delete(AdminSession).where(AdminSession.token_hash == _token_hash(token or "")))


def change_password(conn: Connection, admin_id: int, old: str, new: str, ip: str) -> None:
    """本人改密碼：須核對舊密碼；成功後登出全部會話（須重新登錄）。"""
    u = conn.execute(select(AdminUser.__table__).where(AdminUser.id == admin_id)).mappings().first()
    if not u or not verify_password(old or "", u["pw_hash"]):
        raise AdminAuthError("bad_password", "舊密碼不正確")
    if old == new:
        raise AdminAuthError("same_password", "新密碼不能與舊密碼相同")
    check_password_rule(new)
    conn.execute(update(AdminUser).where(AdminUser.id == admin_id).values(pw_hash=hash_password(new)))
    conn.execute(delete(AdminSession).where(AdminSession.admin_id == admin_id))
    audit(conn, "admin:" + u["username"], "admin.passwd", u["username"], {"self": True}, ip)


# ---------------- 操作日誌查詢 ----------------

def audit_list(conn: Connection, action: str = "", actor: str = "", target: str = "",
               limit: int = 50, offset: int = 0) -> dict:
    """操作日誌倒序分頁；action 按前綴（如 "admin." "links."）、actor／target 按完全相等過濾。"""
    conds = []
    if action:
        conds.append(AdminAuditLog.action.startswith(action[:32], autoescape=True))
    if actor:
        conds.append(AdminAuditLog.actor == actor[:48])
    if target:
        conds.append(AdminAuditLog.target == target[:64])
    total = conn.execute(select(func.count()).select_from(AdminAuditLog).where(*conds)).scalar_one()
    rows = conn.execute(select(AdminAuditLog.__table__).where(*conds)
                        .order_by(AdminAuditLog.id.desc()).limit(limit).offset(offset)).mappings()
    return {"total": total, "items": [{**dict(r), "created_at": r["created_at"].isoformat()} for r in rows]}


# ---------------- 命令行 ----------------

def _read_pw(prompt: str) -> str:
    if sys.stdin.isatty():
        a = getpass.getpass(prompt)
        if a != getpass.getpass("再輸入一次："):
            raise AdminAuthError("mismatch", "兩次輸入不一致")
        return a
    return sys.stdin.readline().rstrip("\n")


def cli(argv: list[str]) -> int:
    """命令行入口：create／passwd／disable／enable／list。"""
    from .db import get_engine
    if not argv or argv[0] not in {"create", "passwd", "disable", "enable", "list"} \
            or (argv[0] != "list" and len(argv) < 2):
        print("用法：python -m pathpilot.admin_auth create|passwd|disable|enable <帳號> ｜ list")
        return 2
    cmd = argv[0]
    try:
        with get_engine().begin() as c:
            if cmd == "list":
                for u in list_users(c):
                    print(u["id"], u["username"], u["status"], u["last_login_at"] or "-")
            elif cmd == "create":
                create_user(c, argv[1], _read_pw("密碼："))
            elif cmd == "passwd":
                set_password(c, argv[1], _read_pw("新密碼："))
            else:
                set_status(c, argv[1], cmd == "enable")
    except AdminAuthError as e:
        print("錯誤：" + e.msg)
        return 1
    if cmd != "list":
        print("完成")
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
