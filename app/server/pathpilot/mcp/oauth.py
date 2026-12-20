# 用途：M19 用戶的 AI 工具連接 Transkill 的授權（2026-12-20）。OAuth 2.1：授權碼＋PKCE（S256）、動態註冊、刷新令牌輪換；另有給不支持 OAuth 的工具用的連接碼。
#   令牌只能讀當前協作題、交成果，看不到手機號等資料，也交不了卷；庫裡只存 SHA-256 摘要，用戶可隨時斷開。平台不接觸用戶的模型密鑰。
#   client_id 是簽過名的註冊內容（名稱＋回調地址），不落庫；授權請求同樣簽名後交給網頁確認頁，10 分鐘內有效。
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from ..config import get_settings
from ..models import McpGrant, User

CODE_TTL = timedelta(minutes=5)
ACCESS_TTL = timedelta(days=7)
REFRESH_TTL = timedelta(days=90)
MANUAL_TTL = timedelta(days=90)
REQ_TTL_SEC = 600
MAX_GRANTS = 10          # 每人同時有效的連接數
SCOPE = "exam"
LOCAL = ("localhost", "127.0.0.1", "[::1]")


class OAuthError(Exception):
    """OAuth 標準錯誤：error 代碼＋說明。"""

    def __init__(self, error: str, desc: str, status: int = 400):
        super().__init__(desc)
        self.error, self.desc, self.status = error, desc, status


def now() -> datetime:
    return datetime.now(timezone.utc)


def digest(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def base() -> str:
    return get_settings().PUBLIC_BASE_URL.rstrip("/")


def resource() -> str:
    return base() + "/api/mcp"


# ---- 簽名內容（client_id、授權請求） ----

def _mac(kind: str, body: str) -> str:
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return base64.urlsafe_b64encode(hmac.new(key, f"mcp-{kind}:{body}".encode(), hashlib.sha256).digest()[:18]).decode()


def _pack(kind: str, d: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{body}.{_mac(kind, body)}"


def _unpack(kind: str, s: str) -> dict | None:
    body, _, mac = (s or "").partition(".")
    if not mac or len(s) > 6000 or not hmac.compare_digest(mac.encode(), _mac(kind, body).encode()):
        return None
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def ok_redirect(u) -> bool:
    """回調地址：https、本機 http，或桌面軟件自己的協議（如 cursor://）；不收網頁能執行的協議。"""
    if not isinstance(u, str) or not 8 <= len(u) <= 500 or re.search(r"[\s\x00-\x1f\\]", u):
        return False
    try:
        p = urlsplit(u)
        host = p.hostname
    except ValueError:
        return False
    if p.fragment or p.username or p.password:
        return False
    if p.scheme == "https":
        return bool(host)
    if p.scheme == "http":
        return host in ("localhost", "127.0.0.1", "::1")
    return bool(re.fullmatch(r"[a-z][a-z0-9+.\-]{2,30}", p.scheme)) and p.scheme not in ("javascript", "data", "file", "blob", "vbscript", "about", "ftp", "view-source") and "://" in u


def register(body: dict) -> dict:
    """RFC 7591 動態註冊（只收公開客戶端，不發密鑰）。"""
    uris = body.get("redirect_uris")
    if not isinstance(uris, list) or not 1 <= len(uris) <= 5 or not all(ok_redirect(u) for u in uris):
        raise OAuthError("invalid_redirect_uri", "redirect_uris 不可用")
    name = re.sub(r"[\x00-\x1f<>]", "", str(body.get("client_name") or "AI 工具")).strip()[:40] or "AI 工具"
    return {"client_id": _pack("client", {"n": name, "u": uris}), "client_name": name, "redirect_uris": uris, "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": SCOPE}


def _same_redirect(reg: str, got: str) -> bool:
    """完全一致；本機回調允許端口不同（RFC 8252）。"""
    if reg == got:
        return True
    a, b = urlsplit(reg), urlsplit(got)
    return a.scheme == b.scheme == "http" and a.hostname == b.hostname and a.hostname in ("localhost", "127.0.0.1", "::1") and (a.path, a.query) == (b.path, b.query)


def begin(q: dict) -> str:
    """檢查授權請求，返回交給網頁確認頁的簽名內容。回調地址不可信時拋錯，由接口直接顯示，不跳轉。"""
    c = _unpack("client", q.get("client_id") or "")
    uri = q.get("redirect_uri") or ""
    if not c:
        raise OAuthError("invalid_client", "这个 AI 工具没有注册，请在工具里重新连接")
    if not ok_redirect(uri) or not any(_same_redirect(u, uri) for u in c["u"]):
        raise OAuthError("invalid_request", "回调地址和注册的不一致")
    if q.get("response_type") != "code" or q.get("code_challenge_method") != "S256" or not re.fullmatch(r"[\w\-]{43}", q.get("code_challenge") or "", re.ASCII):
        raise OAuthError("invalid_request", "需要 response_type=code 和 PKCE（S256）")
    if q.get("resource") and q["resource"].rstrip("/") not in (resource(), base()):
        raise OAuthError("invalid_target", "resource 不是本站")
    return _pack("req", {"n": c["n"], "u": uri, "c": q["code_challenge"], "s": str(q.get("state") or "")[:1000], "i": digest(q["client_id"])[:32], "t": int(time.time())})


def read_req(req: str) -> dict:
    d = _unpack("req", req)
    if not d or time.time() - d["t"] > REQ_TTL_SEC:
        raise OAuthError("invalid_request", "连接请求已过期，请在 AI 工具里重新连接")
    return d


def req_view(req: str) -> dict:
    """確認頁顯示：工具名（工具自己報的）和授權後跳回哪裡。"""
    d = read_req(req)
    p = urlsplit(d["u"])
    return {"client": d["n"], "to": "这台电脑上的软件" if p.hostname in ("localhost", "127.0.0.1", "::1") or p.scheme not in ("http", "https") else p.hostname}


def _back(d: dict, **q) -> str:
    q |= {"state": d["s"]} if d["s"] else {}
    q["iss"] = base()
    return d["u"] + ("&" if "?" in d["u"] else "?") + urlencode(q)


def _room(conn: Connection, user_id: int) -> None:
    """超過上限時斷開最久沒用的連接。"""
    G = McpGrant
    live = list(conn.execute(select(G.id).where(G.user_id == user_id, G.revoked_at.is_(None)).order_by(func.coalesce(G.last_used_at, G.created_at).desc())).scalars())
    if len(live) >= MAX_GRANTS:
        conn.execute(update(G).where(G.id.in_(live[MAX_GRANTS - 1:])).values(revoked_at=now()))


def consent(conn: Connection, user_id: int, req: str, allow: bool) -> str:
    """用戶在網頁上點了同意或拒絕；返回要跳回的地址。"""
    d = read_req(req)
    if not allow:
        return _back(d, error="access_denied")
    _room(conn, user_id)
    code = secrets.token_urlsafe(32)
    conn.execute(McpGrant.__table__.insert().values(user_id=user_id, client=d["n"], client_digest=d["i"], code_digest=digest(code), code_expires_at=now() + CODE_TTL,
                                                    challenge=d["c"], redirect_uri=d["u"], created_at=now()))
    return _back(d, code=code)


def _issue(conn: Connection, gid: int) -> dict:
    a, r, t = "tsk_" + secrets.token_urlsafe(32), "tsr_" + secrets.token_urlsafe(32), now()
    conn.execute(update(McpGrant).where(McpGrant.id == gid).values(access_digest=digest(a), access_expires_at=t + ACCESS_TTL, refresh_digest=digest(r), refresh_expires_at=t + REFRESH_TTL))
    return {"access_token": a, "token_type": "Bearer", "expires_in": int(ACCESS_TTL.total_seconds()), "refresh_token": r, "scope": SCOPE}


def token(conn: Connection, f: dict) -> dict:
    """換令牌：授權碼只能用一次；刷新後舊令牌作廢。"""
    G, t, cid = McpGrant, now(), digest(f.get("client_id") or "")[:32]
    if f.get("grant_type") == "authorization_code":
        g = conn.execute(select(G.__table__).where(G.code_digest == digest(f.get("code") or ""), G.revoked_at.is_(None)).with_for_update()).first()
        want = base64.urlsafe_b64encode(hashlib.sha256((f.get("code_verifier") or "").encode()).digest()).decode().rstrip("=")
        if not g or g.access_digest or g.code_expires_at < t or g.client_digest != cid or g.redirect_uri != f.get("redirect_uri") or not hmac.compare_digest(g.challenge, want):
            raise OAuthError("invalid_grant", "授权码无效或已过期")
        conn.execute(update(G).where(G.id == g.id).values(code_digest=None))
        return _issue(conn, g.id)
    if f.get("grant_type") == "refresh_token":
        g = conn.execute(select(G.__table__).where(G.refresh_digest == digest(f.get("refresh_token") or ""), G.revoked_at.is_(None)).with_for_update()).first()
        if not g or g.client_digest != cid or g.refresh_expires_at < t:
            raise OAuthError("invalid_grant", "连接已失效，请重新连接")
        return _issue(conn, g.id)
    raise OAuthError("unsupported_grant_type", "不支持的 grant_type")


def manual(conn: Connection, user_id: int) -> str:
    """連接碼：給不支持網頁授權的工具，明文只返回一次。重新生成會作廢上一個。"""
    conn.execute(update(McpGrant).where(McpGrant.user_id == user_id, McpGrant.client_digest == "manual", McpGrant.revoked_at.is_(None)).values(revoked_at=now()))
    _room(conn, user_id)
    a = "tsk_" + secrets.token_urlsafe(32)
    conn.execute(McpGrant.__table__.insert().values(user_id=user_id, client="连接码", client_digest="manual", access_digest=digest(a), access_expires_at=now() + MANUAL_TTL, created_at=now()))
    return a


def resolve(conn: Connection, authorization: str | None) -> dict | None:
    """Bearer 令牌 → {id, user_id, client}；無效、已斷開或賬號停用返回 None。"""
    s = (authorization or "").strip()
    if not s.lower().startswith("bearer tsk_"):
        return None
    G = McpGrant
    g = conn.execute(select(G.id, G.user_id, G.client).join(User, User.id == G.user_id).where(
        G.access_digest == digest(s[7:].strip()), G.revoked_at.is_(None), G.access_expires_at > now(), User.status == "active")).mappings().first()
    if g:
        conn.execute(update(G).where(G.id == g["id"]).values(last_used_at=now()))
    return dict(g) if g else None


def grants(conn: Connection, user_id: int) -> list[dict]:
    """我的連接（只列能用的）。"""
    G, t = McpGrant, now()
    rows = conn.execute(select(G.id, G.client, G.created_at, G.last_used_at).where(G.user_id == user_id, G.revoked_at.is_(None), G.access_digest.is_not(None),
                        func.coalesce(G.refresh_expires_at, G.access_expires_at) > t).order_by(G.id.desc())).all()
    return [{"id": r.id, "client": r.client, "created_at": r.created_at.isoformat(), "last_used_at": r.last_used_at.isoformat() if r.last_used_at else None} for r in rows]


def revoke(conn: Connection, user_id: int, gid: int) -> bool:
    return bool(conn.execute(update(McpGrant).where(McpGrant.id == gid, McpGrant.user_id == user_id, McpGrant.revoked_at.is_(None)).values(revoked_at=now())).rowcount)
