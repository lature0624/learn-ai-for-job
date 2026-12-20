# 用途：手機號驗證碼登錄、JWT 會話、同一設備多帳號提示（PRD 4.12 F-ACC、第 7 節「登錄防刷」）。
# 日期：2026-12-01（M2-1）。
# 說明：
#   - 本期只服務中國用戶：支持中國內地（+86 1[3-9]xxxxxxxxx）和香港（+852 [4-9]xxxxxxx）手機號。
#   - 短信供應商未定（[阻塞:短信]）：SMS_PROVIDER=dev 時驗證碼只寫入開發日誌文件，不發短信、不在接口返回。
#   - 驗證碼只存 HMAC 摘要；JWT 只帶 sid，會話可撤銷（登出、封禁）。
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import PROJECT_ROOT, get_settings
from .db import get_session
from .models import AuthSession, DeviceLogin, SmsCode, User

log = logging.getLogger("pathpilot.auth")

# ---- 規則常量（防刷；改動需同步單元測試） ----
CODE_TTL_S = 300          # 驗證碼有效期 5 分鐘
RESEND_GAP_S = 60         # 同一號碼 60 秒內只能發一次
PHONE_DAILY_MAX = 10      # 同一號碼 24 小時內最多發 10 次
IP_HOURLY_MAX = 20        # 同一 IP 1 小時內最多發 20 次
MAX_ATTEMPTS = 5          # 每個驗證碼最多試 5 次
JWT_ALG = "HS256"

_CN = re.compile(r"^1[3-9]\d{9}$")
_HK = re.compile(r"^[4-9]\d{7}$")
_DEVICE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def now() -> datetime:
    """當前 UTC 時間（測試可替換）。"""
    return datetime.now(timezone.utc)


# ---------------- 手機號 ----------------

def normalize_phone(raw: str, region: str | None = None) -> str | None:
    """把用戶輸入的手機號轉成 E.164（+86… 或 +852…）；不合法返回 None。

    region：'CN' 或 'HK'（前端區號選擇）；輸入已帶 +86／+852 時以輸入為準。
    """
    if not raw:
        return None
    s = re.sub(r"[\s\-()]", "", str(raw))
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("+86"):
        num, reg = s[3:], "CN"
    elif s.startswith("+852"):
        num, reg = s[4:], "HK"
    elif s.startswith("+"):
        return None  # 本期不支持其他國家／地區
    else:
        num = s
        reg = (region or "").upper() or ("CN" if len(s) == 11 else "HK" if len(s) == 8 else "")
    if reg == "CN" and _CN.match(num):
        return "+86" + num
    if reg == "HK" and _HK.match(num):
        return "+852" + num
    return None


def mask_phone(phone: str) -> str:
    """顯示用掩碼：+8613812345678 → 138****5678；+85291234567 → +852 91****67。"""
    if phone.startswith("+86") and len(phone) == 14:
        n = phone[3:]
        return f"{n[:3]}****{n[-4:]}"
    if phone.startswith("+852") and len(phone) == 12:
        n = phone[4:]
        return f"+852 {n[:2]}****{n[-2:]}"
    return phone[:3] + "****"


def valid_device_id(device_id: str | None) -> str:
    """前端隨機生成的設備標識；不合法時當作沒有（返回空字符串）。"""
    return device_id if device_id and _DEVICE.match(device_id) else ""


def client_ip(request: Request) -> str:
    """取客戶端 IP：優先 Cloudflare 的 CF-Connecting-IP，其次 X-Real-IP，最後連接地址。"""
    for h in ("cf-connecting-ip", "x-real-ip"):
        v = (request.headers.get(h) or "").strip()
        if v:
            return v[:64]
    return (request.client.host if request.client else "")[:64]


# ---------------- 驗證碼 ----------------

def _secret() -> bytes:
    s = get_settings().JWT_SECRET.get_secret_value()
    if not s:
        raise HTTPException(503, "登录服务未配置")
    return s.encode()


def code_digest(phone: str, code: str) -> str:
    """驗證碼摘要：HMAC-SHA256(secret, phone:code)。"""
    return hmac.new(_secret(), f"{phone}:{code}".encode(), hashlib.sha256).hexdigest()


def gen_code() -> str:
    """6 位數字驗證碼。"""
    return f"{secrets.randbelow(1_000_000):06d}"


def dev_log_path() -> Path:
    """開發模式驗證碼日誌位置（已被 git 忽略）。"""
    p = get_settings().SMS_DEV_LOG
    return Path(p) if p else PROJECT_ROOT / "automation" / "log" / "sms_dev.log"


def send_sms(phone: str, code: str) -> None:
    """發送驗證碼。dev：只寫開發日誌（權限 600）；其他供應商未接入時返回 503。"""
    provider = get_settings().SMS_PROVIDER
    if provider == "dev":
        path = dev_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(f"{now().isoformat(timespec='seconds')}\t{phone}\t{code}\n")
        return
    if provider == "pgy":
        pgy_send(phone, f"【{get_settings().SMS_SIGN}】您的验证码是{code}，{CODE_TTL_S // 60}分钟内有效。如非本人操作请忽略。")
        return
    if provider == "aliyun":
        aliyun_send(phone, code)
        return
    raise HTTPException(503, "短信服务暂未开通")


def pgy_call(params: dict) -> dict:
    """調蒲公英106 HTTP2.0 JSON 接口（v2sms.aspx）。簽名＝md5(帳號＋密碼＋時間戳)，32 位小寫。"""
    import json
    import urllib.parse
    import urllib.request
    st = get_settings()
    ts = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d%H%M%S")
    sign = hashlib.md5((st.PGY_SMS_ACCOUNT + st.PGY_SMS_PASSWORD.get_secret_value() + ts).encode()).hexdigest()
    body = urllib.parse.urlencode({"userid": st.PGY_SMS_USERID, "timestamp": ts, "sign": sign, "rt": "json", **params})
    with urllib.request.urlopen(st.PGY_SMS_BASE.rstrip("/") + "/v2sms.aspx", body.encode(), timeout=15) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def pgy_send(phone: str, content: str) -> dict:
    """發一條短信；供應商失敗或網絡錯誤一律 503（不向用戶暴露供應商報錯）。"""
    num = phone[3:] if phone.startswith("+86") else phone
    if not (num.isdigit() and len(num) == 11):
        # 蒲公英為內地 106 通道，香港號碼暫不支持（待用戶另定香港短信供應商）
        raise HTTPException(400, "香港手机号暂不支持短信验证码，请使用内地手机号")
    try:
        res = pgy_call({"action": "send", "mobile": num, "content": content, "sendTime": "", "extno": ""})
    except Exception as e:  # noqa: BLE001
        log.warning("pgy sms error: %s", type(e).__name__)
        raise HTTPException(503, "短信发送失败，请稍后再试") from None
    if res.get("ReturnStatus") != "Success" or int(res.get("SuccessCounts") or 0) < 1:
        log.warning("pgy sms failed: %s", res.get("Message"))
        raise HTTPException(503, "短信发送失败，请稍后再试")
    return res


def aliyun_call(params: dict) -> dict:
    """調阿里雲短信 RPC 接口 SendSms（2017-05-25），簽名方式 ACS3-HMAC-SHA256（V3），參數走查詢串、POST 空體。"""
    import json
    import urllib.error
    import urllib.parse
    import urllib.request
    import uuid
    st = get_settings()
    host = st.ALIYUN_SMS_ENDPOINT
    q = lambda v: urllib.parse.quote(str(v), safe="-_.~")  # noqa: E731
    query = "&".join(f"{q(k)}={q(v)}" for k, v in sorted(params.items()))
    body_hash = hashlib.sha256(b"").hexdigest()
    headers = {
        "host": host,
        "x-acs-action": "SendSms",
        "x-acs-version": "2017-05-25",
        "x-acs-date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "x-acs-signature-nonce": uuid.uuid4().hex,
        "x-acs-content-sha256": body_hash,
    }
    signed = ";".join(sorted(headers))
    canon = "\n".join(["POST", "/", query, *(f"{k}:{headers[k]}" for k in sorted(headers)), "", signed, body_hash])
    sts = "ACS3-HMAC-SHA256\n" + hashlib.sha256(canon.encode()).hexdigest()
    sig = hmac.new(st.ALIYUN_SMS_ACCESS_KEY_SECRET.get_secret_value().encode(), sts.encode(), hashlib.sha256).hexdigest()
    headers["Authorization"] = (f"ACS3-HMAC-SHA256 Credential={st.ALIYUN_SMS_ACCESS_KEY_ID},"
                                f"SignedHeaders={signed},Signature={sig}")
    req = urllib.request.Request(f"https://{host}/?{query}", data=b"", headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except urllib.error.HTTPError as e:  # 4xx/5xx 也帶 JSON（Code/Message）
        return json.loads(e.read().decode("utf-8", "ignore") or "{}")


def aliyun_send(phone: str, code: str) -> dict:
    """阿里雲發驗證碼；內地用內地模板，香港須另配港澳台模板。失敗一律 503，不向用戶暴露供應商報錯。"""
    import json
    st = get_settings()
    if phone.startswith("+86"):
        num, tpl = phone[3:], st.ALIYUN_SMS_TEMPLATE_CODE
    elif phone.startswith("+852") and st.ALIYUN_SMS_TEMPLATE_CODE_INTL:
        num, tpl = phone[1:], st.ALIYUN_SMS_TEMPLATE_CODE_INTL
    else:
        raise HTTPException(400, "香港手机号暂不支持短信验证码，请使用内地手机号")
    if not st.ALIYUN_SMS_ACCESS_KEY_ID or not st.ALIYUN_SMS_ACCESS_KEY_SECRET.get_secret_value():
        raise HTTPException(503, "短信服务暂未开通")
    try:
        res = aliyun_call({"PhoneNumbers": num, "SignName": st.ALIYUN_SMS_SIGN_NAME, "TemplateCode": tpl,
                           "TemplateParam": json.dumps({"code": code}, separators=(",", ":"))})
    except Exception as e:  # noqa: BLE001
        log.warning("aliyun sms error: %s", type(e).__name__)
        raise HTTPException(503, "短信发送失败，请稍后再试") from None
    if res.get("Code") != "OK":
        log.warning("aliyun sms failed: %s %s", res.get("Code"), res.get("Message"))
        if res.get("Code") in ("isv.BUSINESS_LIMIT_CONTROL", "isv.DAY_LIMIT_CONTROL"):
            raise HTTPException(429, "该手机号发送过于频繁，请稍后再试")
        if res.get("Code") == "isv.MOBILE_NUMBER_ILLEGAL":
            raise HTTPException(400, "手机号格式不正确")
        raise HTTPException(503, "短信发送失败，请稍后再试")
    return res


@dataclass
class SendResult:
    """發碼結果（給前端倒計時用）。"""

    resend_after: int
    expires_in: int
    dev_mode: bool


def request_code(db: Session, phone: str, ip: str) -> SendResult:
    """按防刷規則生成並發送驗證碼；超限拋 429。"""
    t = now()
    last = db.scalar(select(func.max(SmsCode.created_at)).where(SmsCode.phone == phone))
    if last is not None and (t - last).total_seconds() < RESEND_GAP_S:
        wait = RESEND_GAP_S - int((t - last).total_seconds())
        raise HTTPException(429, f"请 {wait} 秒后再获取验证码")
    n_phone = db.scalar(select(func.count()).select_from(SmsCode).where(
        SmsCode.phone == phone, SmsCode.created_at > t - timedelta(days=1)))
    if n_phone >= PHONE_DAILY_MAX:
        raise HTTPException(429, "该号码今天获取验证码次数过多，请明天再试")
    if ip:
        n_ip = db.scalar(select(func.count()).select_from(SmsCode).where(
            SmsCode.ip == ip, SmsCode.created_at > t - timedelta(hours=1)))
        if n_ip >= IP_HOURLY_MAX:
            raise HTTPException(429, "操作过于频繁，请稍后再试")
    code = gen_code()
    db.add(SmsCode(phone=phone, code_hash=code_digest(phone, code), ip=ip, created_at=t,
                   expires_at=t + timedelta(seconds=CODE_TTL_S)))
    db.flush()
    send_sms(phone, code)  # 發送失敗會拋錯，事務不提交
    db.commit()
    return SendResult(RESEND_GAP_S, CODE_TTL_S, get_settings().SMS_PROVIDER == "dev")


SMS_KEEP_DAYS = 30  # M10-0（2026-12-02）：隱私政策承諾驗證碼發送記錄保存 30 天


def purge_sms_codes(db: Session, days: int = SMS_KEEP_DAYS) -> int:
    """刪除超過 days 天的驗證碼發送記錄（每日清理調用）；返回刪除數。"""
    from sqlalchemy import delete
    n = db.execute(delete(SmsCode).where(SmsCode.created_at < now() - timedelta(days=days))).rowcount
    db.commit()
    return n


def check_code(db: Session, phone: str, code: str) -> None:
    """核對最新一條未用驗證碼；錯誤計次，超次或過期作廢。失敗拋 400。"""
    t = now()
    row = db.scalar(select(SmsCode).where(SmsCode.phone == phone, SmsCode.used_at.is_(None))
                    .order_by(SmsCode.created_at.desc()).limit(1).with_for_update())
    if row is None or row.expires_at <= t or row.attempts >= MAX_ATTEMPTS:
        raise HTTPException(400, "验证码已失效，请重新获取")
    ok = bool(re.fullmatch(r"\d{6}", code or "")) and hmac.compare_digest(row.code_hash, code_digest(phone, code))
    if not ok:
        row.attempts += 1
        db.commit()
        left = MAX_ATTEMPTS - row.attempts
        raise HTTPException(400, f"验证码错误，还可尝试 {left} 次" if left > 0 else "验证码错误次数过多，请重新获取")
    row.used_at = t


# ---------------- 會話 ----------------

def issue_token(user_id: int, sid: str, exp: datetime) -> str:
    """簽發 JWT（sub=用戶 id，sid=會話 id）。"""
    return jwt.encode({"sub": str(user_id), "sid": sid, "iat": int(now().timestamp()), "exp": int(exp.timestamp())},
                      _secret(), algorithm=JWT_ALG)


@dataclass
class LoginResult:
    """登錄結果。"""

    token: str
    expires_at: datetime
    user: User
    is_new: bool
    other_accounts_on_device: int


def login(db: Session, phone: str, code: str, device_id: str, ip: str, legal_version: str = "") -> LoginResult:
    """驗證碼登錄（新號碼自動註冊）；記錄設備和同意的協議版本（M10-1），返回同一設備上的其他帳號數。"""
    check_code(db, phone, code)
    t = now()
    user = db.scalar(select(User).where(User.phone == phone))
    is_new = user is None
    if is_new:
        user = User(phone=phone, status="active", created_at=t)
        db.add(user)
        db.flush()
    elif user.status != "active":
        db.commit()  # 驗證碼已用掉
        raise HTTPException(403, "账号已停用，如有疑问请联系客服")
    user.last_login_at = t
    if legal_version:  # M10-1：每次登錄都重新勾選同意，記最近一次的版本與時間
        user.legal_version = legal_version
        user.legal_agreed_at = t
        user.xborder_agreed_at = t
    others = 0
    if device_id:
        dl = db.get(DeviceLogin, (device_id, user.id))
        if dl is None:
            db.add(DeviceLogin(device_id=device_id, user_id=user.id, first_at=t, last_at=t))
        else:
            dl.last_at = t
        others = db.scalar(select(func.count()).select_from(DeviceLogin).where(
            DeviceLogin.device_id == device_id, DeviceLogin.user_id != user.id)) or 0
    sid = secrets.token_hex(16)
    exp = t + timedelta(days=get_settings().JWT_TTL_DAYS)
    db.add(AuthSession(id=sid, user_id=user.id, device_id=device_id, ip=ip, created_at=t, expires_at=exp))
    db.commit()
    if others:
        log.info("同一設備多帳號：user=%s others=%s", user.id, others)
    return LoginResult(issue_token(user.id, sid, exp), exp, user, is_new, others)


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "请先登录")
    return authorization[7:].strip()


def resolve_session(db: Session, token: str) -> tuple[User, AuthSession]:
    """校驗 JWT 與會話狀態，返回（用戶, 會話）；無效拋 401／403。"""
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALG], options={"require": ["exp", "sub", "sid"]})
    except jwt.PyJWTError:
        raise HTTPException(401, "登录已过期，请重新登录") from None
    sess = db.get(AuthSession, str(payload["sid"]))
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now() or str(sess.user_id) != payload["sub"]:
        raise HTTPException(401, "登录已过期，请重新登录")
    user = db.get(User, sess.user_id)
    if user is None or user.status != "active":
        raise HTTPException(403, "账号已停用")
    return user, sess


def current_session(authorization: str | None = Header(None), db: Session = Depends(get_session)) -> tuple[User, AuthSession]:
    """FastAPI 依賴：需要登錄的接口用（返回用戶和會話）。"""
    us = resolve_session(db, _bearer(authorization))
    db.commit()  # 立即歸還連接，原因見 optional_user
    return us


def current_user(us: tuple[User, AuthSession] = Depends(current_session)) -> User:
    """FastAPI 依賴：需要登錄的接口用（只返回用戶）。"""
    return us[0]


def logout(db: Session, sess: AuthSession) -> None:
    """撤銷當前會話。"""
    s = db.get(AuthSession, sess.id)
    if s is not None and s.revoked_at is None:
        s.revoked_at = now()
        db.commit()


def user_view(u: User) -> dict:
    """返回給前端的用戶信息（手機號只給掩碼）。"""
    return {"id": u.id, "phone_masked": mask_phone(u.phone), "created_at": u.created_at.isoformat() if u.created_at else None}


def optional_user(authorization: str | None = Header(None), db: Session = Depends(get_session)) -> User | None:
    """FastAPI 依賴（M2-3）：登錄可選的接口用；未帶或無效 token 返回 None（不報錯，前端仍可匿名瀏覽）。"""
    if not authorization:
        return None
    try:
        return resolve_session(db, _bearer(authorization))[0]
    except HTTPException:
        return None
    finally:
        # 2026-12-19：校驗完立即歸還連接。以前佔到請求結束，接口本身又要第二條連接，5 個並發就把連接池（5 條）互相鎖死，
        # 一個登錄用戶打開社群頁（同時讀 6 條路線）會讓整站停 30 秒並報 500。會話設了 expire_on_commit=False，用戶對象照常可用。
        db.commit()
