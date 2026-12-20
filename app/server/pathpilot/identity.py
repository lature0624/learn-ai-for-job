# 用途：M8-7 工作身份驗證①公司郵箱驗證碼（2026-12-02，PRD 4.9 F-IDV）。
#   - 用戶填公司名、崗位、公司郵箱 → 發 6 位驗證碼到該郵箱 → 填碼即驗證通過（全自動）；
#   - 免費郵箱不算（PRD）：常見內地／香港／國際免費郵箱域名及其子域名一律拒絕；
#   - 資料頁只顯示「已驗證：公司 · 崗位 · 方式 · 時間」（label），不顯示郵箱；
#   - 發信通道：MAIL_PROVIDER 空＝未開通（503，前端顯示「暂未开放」）；dev＝寫開發日誌；smtp＝SMTP。
#   - M8-8（2026-12-02）社保／強積金見 identity_proofs.py；mine() 合併其草稿與不通過原因。
#   - M8-9（2026-12-02）作品主頁驗證碼見 identity_portfolio.py；mine() 合併進行中的驗證與不通過原因。
#   - work_identities 表供 M8-8 社保／強積金、M8-9 作品主頁共用（method 區分）。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 不存明文郵箱，只存 HMAC 摘要和域名；detail 顯示「@域名」只給本人看；
#   - 學校郵箱（.edu／.edu.cn／.edu.hk 等）也不算工作身份；教育背景用學校郵箱驗證見 education.py（M19-12）；
#   - 公司名由用戶填寫，不核對域名與公司名是否對應（管理員可在後台撤銷，M9）；
#   - 驗證碼 15 分鐘有效、每碼最多試 5 次；同一用戶 60 秒內只能發 1 次、24 小時最多 5 次；同一郵箱 24 小時最多 5 次；
#   - 每人最多 5 個有效工作身份；同一郵箱域名已驗證過不重複驗證（可先刪除再驗）；
#   - 發送記錄 30 天後刪除；用戶可自行刪除已驗證身份（狀態 revoked，不再顯示）；注銷隨帳號刪除。
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Callable

from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import Connection

from .community import CommunityError
from .config import PROJECT_ROOT, get_settings
from .links import ad_flags
from .models import IdentityEmailCode, WorkIdentity

CODE_TTL = timedelta(minutes=15)
RESEND_GAP = timedelta(seconds=60)
USER_DAILY_MAX = 5
EMAIL_DAILY_MAX = 5
MAX_ATTEMPTS = 5
MAX_IDENTITIES = 5
CODE_KEEP_DAYS = 30
COMPANY_MIN, COMPANY_MAX, TITLE_MAX = 2, 60, 30
METHOD_NAME = {"email": "公司邮箱", "social": "社保/强积金", "portfolio": "作品主页"}
STATUS_NAME = {"verified": "已验证", "pending": "审核中", "rejected": "未通过", "revoked": "已删除"}
BJ = timezone(timedelta(hours=8))

# 免費郵箱域名（含其子域名，如 vip.qq.com）；學校郵箱按後綴另判
FREE_DOMAINS = frozenset("""
qq.com foxmail.com 163.com 126.com yeah.net 188.com netease.com sina.com sina.cn sohu.com 139.com 189.cn wo.cn
aliyun.com 21cn.com tom.com 263.net 2980.com china.com outlook.com outlook.cn hotmail.com live.com live.cn msn.com
gmail.com googlemail.com yahoo.com yahoo.com.hk yahoo.com.tw ymail.com icloud.com me.com mac.com proton.me
protonmail.com pm.me gmx.com gmx.net mail.com aol.com zoho.com yandex.com mail.ru tutanota.com hey.com fastmail.com
netvigator.com hkbn.net biznetvigator.com ctimail.com i-cable.com myself.com email.com inbox.com hushmail.com
""".split())
EDU_SUFFIX = (".edu", ".edu.cn", ".edu.hk", ".edu.mo", ".edu.tw", ".ac.uk")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@([A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})+)$")


def now() -> datetime:
    return datetime.now(timezone.utc)


def _err(status: int, code: str, msg: str) -> CommunityError:
    return CommunityError(status, code, msg)


def _len(s: str) -> int:
    return len(s or "")


# ---------------- 郵箱判斷 ----------------

def normalize_email(raw: str) -> tuple[str, str]:
    """規整郵箱（去空白、轉小寫）並返回 (email, domain)；格式不對拋 400。"""
    e = "".join((raw or "").split()).lower()
    m = _EMAIL.match(e) if len(e) <= 200 else None
    if not m or ".." in e:
        raise _err(400, "bad_email", "邮箱格式不正确")
    return e, m.group(1)


def is_free_domain(domain: str) -> bool:
    """是否免費郵箱或學校郵箱域名（含子域名）。"""
    d = domain.lower().strip(".")
    parts = d.split(".")
    for i in range(len(parts) - 1):
        if ".".join(parts[i:]) in FREE_DOMAINS:
            return True
    return any(d.endswith(s) or d == s[1:] for s in EDU_SUFFIX)


def _secret() -> bytes:
    from .auth import _secret as auth_secret  # 與登錄驗證碼共用 JWT_SECRET 派生
    return auth_secret()


def email_digest(email: str) -> str:
    """郵箱 HMAC 摘要（不存明文郵箱）。"""
    return hmac.new(_secret(), f"idv-email:{email}".encode(), hashlib.sha256).hexdigest()


def code_digest(email: str, code: str) -> str:
    """驗證碼摘要。"""
    return hmac.new(_secret(), f"idv-code:{email}:{code}".encode(), hashlib.sha256).hexdigest()


# ---------------- 發信 ----------------

def mail_open() -> bool:
    """發信通道是否已開通。"""
    s = get_settings()
    if s.MAIL_PROVIDER == "dev":
        return True
    if s.MAIL_PROVIDER == "smtp":
        return bool(s.MAIL_SMTP_HOST and s.MAIL_FROM)
    return False


def dev_log_path() -> Path:
    """開發模式郵件日誌（已被 git 忽略的 automation/log）。"""
    p = get_settings().MAIL_DEV_LOG
    return Path(p) if p else PROJECT_ROOT / "automation" / "log" / "mail_dev.log"


def send_mail(to: str, subject: str, body: str) -> None:
    """發送一封純文本郵件；未開通拋 503，SMTP 失敗拋 502。"""
    s = get_settings()
    if s.MAIL_PROVIDER == "dev":
        path = dev_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(f"{now().isoformat(timespec='seconds')}\t{to}\t{subject}\t{body!r}\n")
        return
    if not mail_open():
        raise _err(503, "mail_closed", "公司邮箱验证暂未开放")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((s.MAIL_FROM_NAME, s.MAIL_FROM))
    msg["To"] = to
    msg.set_content(body)
    try:
        if s.MAIL_SMTP_PORT == 465:
            srv = smtplib.SMTP_SSL(s.MAIL_SMTP_HOST, 465, timeout=15, context=ssl.create_default_context())
        else:
            srv = smtplib.SMTP(s.MAIL_SMTP_HOST, s.MAIL_SMTP_PORT, timeout=15)
            srv.starttls(context=ssl.create_default_context())
        with srv:
            if s.MAIL_SMTP_USER:
                srv.login(s.MAIL_SMTP_USER, s.MAIL_SMTP_PASSWORD.get_secret_value())
            srv.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        raise _err(502, "mail_failed", "邮件发送失败，请稍后再试") from e


def _code_mail(code: str) -> tuple[str, str]:
    mins = int(CODE_TTL.total_seconds() // 60)
    return ("Transkill 工作身份验证码",
            f"您好：\n\n您正在 Transkill 验证工作身份，验证码是 {code}，{mins} 分钟内有效。\n"
            "如非本人操作，请忽略本邮件，您的邮箱不会被记录。\n\nTranskill")


# ---------------- 顯示 ----------------

def view(w: WorkIdentity | object, mine: bool = True) -> dict:
    """工作身份顯示：label 即資料頁文案「已验证：公司 · 岗位 · 方式 · 时间」；detail 只給本人。"""
    t = w.verified_at.astimezone(BJ).strftime("%Y-%m-%d") if w.verified_at else ""
    parts = [w.company] + ([w.title] if w.title else []) + [METHOD_NAME.get(w.method, w.method)] + ([t] if t else [])
    out = {"id": w.id, "method": w.method, "method_name": METHOD_NAME.get(w.method, w.method),
           "company": w.company, "title": w.title, "status": w.status,
           "status_name": STATUS_NAME.get(w.status, w.status),
           "verified_at": w.verified_at.isoformat() if w.verified_at else None,
           "label": "已验证：" + " · ".join(parts) if w.status == "verified" else ""}
    if mine:
        out["detail"] = w.detail
    return out


def _check_text(company: str, title: str) -> tuple[str, str]:
    company, title = (company or "").strip(), (title or "").strip()
    if not (COMPANY_MIN <= _len(company) <= COMPANY_MAX):
        raise _err(400, "bad_company", f"公司名称需 {COMPANY_MIN}–{COMPANY_MAX} 字")
    if not (1 <= _len(title) <= TITLE_MAX):
        raise _err(400, "bad_title", f"岗位需 1–{TITLE_MAX} 字")
    if ad_flags(company, title):
        raise _err(400, "ad", "公司名称或岗位里不能有联系方式或广告")
    return company, title


def _active_count(conn: Connection, user_id: int) -> int:
    return conn.execute(select(func.count()).select_from(WorkIdentity).where(
        WorkIdentity.user_id == user_id, WorkIdentity.status.in_(("verified", "pending")))).scalar_one()


def _domain_verified(conn: Connection, user_id: int, domain: str) -> bool:
    return conn.execute(select(WorkIdentity.id).where(
        WorkIdentity.user_id == user_id, WorkIdentity.method == "email", WorkIdentity.status == "verified",
        WorkIdentity.detail == f"@{domain}")).first() is not None


# ---------------- 用戶操作 ----------------

def mine(conn: Connection, user_id: int) -> dict:
    """我的工作身份（不含已刪除）＋各方式是否開放、限制。"""
    rows = conn.execute(select(WorkIdentity.__table__).where(WorkIdentity.user_id == user_id,
                                                             WorkIdentity.status != "revoked")
                        .order_by(WorkIdentity.id.desc())).all()
    from . import identity_proofs  # M8-8：社保／強積金草稿、不通過原因
    from . import identity_portfolio  # M8-9：作品主頁驗證
    proof = identity_proofs.proof_of(conn, user_id)
    pf = identity_portfolio.portfolio_of(conn, user_id)
    notes = proof["notes"] | pf["notes"]
    items = [view(r) for r in rows]
    for it in items:
        if it["status"] == "rejected" and it["id"] in notes:
            it["note"] = notes[it["id"]]
    return {"items": items, "proof": {k: v for k, v in proof.items() if k != "notes"},
            "portfolio": {k: v for k, v in pf.items() if k != "notes"},
            "methods": {"email": mail_open(), "social": True, "portfolio": True},
            "limits": {"max": MAX_IDENTITIES, "code_minutes": int(CODE_TTL.total_seconds() // 60),
                       "company_max": COMPANY_MAX, "title_max": TITLE_MAX}}


def public_list(conn: Connection, user_id: int) -> list[dict]:
    """他人可見的已驗證工作身份（只 label 所需欄位，不含郵箱域名）；供資料頁／技能卡（M8-10）。"""
    rows = conn.execute(select(WorkIdentity.__table__).where(WorkIdentity.user_id == user_id,
                                                             WorkIdentity.status == "verified")
                        .order_by(WorkIdentity.verified_at.desc())).all()
    return [view(r, mine=False) for r in rows]


def send_email_code(conn: Connection, user_id: int, email: str, company: str, title: str, ip: str = "") -> dict:
    """發公司郵箱驗證碼；返回 {sent, domain, expires_in, resend_in}。"""
    email, domain = normalize_email(email)
    company, title = _check_text(company, title)
    if is_free_domain(domain):
        raise _err(400, "free_email", "请使用公司邮箱；个人免费邮箱和学校邮箱不能用于工作身份验证")
    if not mail_open():
        raise _err(503, "mail_closed", "公司邮箱验证暂未开放")
    if _domain_verified(conn, user_id, domain):
        raise _err(409, "dup_domain", "这个公司邮箱域名你已经验证过了")
    if _active_count(conn, user_id) >= MAX_IDENTITIES:
        raise _err(409, "too_many", f"最多保留 {MAX_IDENTITIES} 个工作身份，可先删除不需要的")
    return issue_code(conn, user_id, email, domain, company, title, ip, _code_mail)


def _scope(edu_id: int | None):
    """驗證碼用途：工作身份（edu_id 為空）或某條教育背景，互不通用。"""
    return IdentityEmailCode.edu_id.is_(None) if edu_id is None else IdentityEmailCode.edu_id == edu_id


def issue_code(conn: Connection, user_id: int, email: str, domain: str, company: str, title: str, ip: str,
               mail: Callable[[str], tuple[str, str]], edu_id: int | None = None) -> dict:
    """發驗證碼並記錄；次數限制按用戶和郵箱合併計算（工作身份、教育背景共用）。"""
    t, ed = now(), email_digest(email)
    conn.execute(select(func.pg_advisory_xact_lock(64_000_000 + user_id)))
    C = IdentityEmailCode
    last = conn.execute(select(func.max(C.created_at)).where(C.user_id == user_id)).scalar()
    if last and t - last < RESEND_GAP:
        raise _err(429, "too_fast", f"请 {int((RESEND_GAP - (t - last)).total_seconds()) + 1} 秒后再发送")
    day = t - timedelta(hours=24)
    if conn.execute(select(func.count()).select_from(C).where(C.user_id == user_id, C.created_at > day)).scalar_one() \
            >= USER_DAILY_MAX:
        raise _err(429, "daily_limit", f"24 小时内最多发送 {USER_DAILY_MAX} 次，请明天再试")
    if conn.execute(select(func.count()).select_from(C).where(C.email_digest == ed, C.created_at > day)).scalar_one() \
            >= EMAIL_DAILY_MAX:
        raise _err(429, "email_limit", "这个邮箱今天收到的验证码太多了，请明天再试")
    code = f"{secrets.randbelow(1_000_000):06d}"
    # 舊碼作廢：同一用戶同一用途只保留最新一條未用驗證碼
    conn.execute(update(C).where(C.user_id == user_id, _scope(edu_id), C.used_at.is_(None), C.expires_at > t).values(expires_at=t))
    conn.execute(C.__table__.insert().values(user_id=user_id, email_digest=ed, domain=domain, edu_id=edu_id, company=company,
                                             title=title, code_digest=code_digest(email, code),
                                             expires_at=t + CODE_TTL, ip=(ip or "")[:64], created_at=t))
    subject, body = mail(code)
    send_mail(email, subject, body)  # 失敗拋錯 → 事務回滾，不計次數
    return {"sent": True, "domain": domain, "expires_in": int(CODE_TTL.total_seconds()),
            "resend_in": int(RESEND_GAP.total_seconds())}


def consume_code(conn: Connection, user_id: int, email: str, code: str, edu_id: int | None = None):
    """核對驗證碼並作廢；返回發碼記錄。錯誤拋 bad_code，由接口層另開事務記次數。"""
    email, _ = normalize_email(email)
    code = "".join((code or "").split())
    C, t = IdentityEmailCode, now()
    row = conn.execute(select(C.__table__).where(C.user_id == user_id, C.email_digest == email_digest(email), _scope(edu_id),
                                                 C.used_at.is_(None), C.expires_at > t)
                       .order_by(C.id.desc()).limit(1).with_for_update()).first()
    if not row:
        raise _err(400, "no_code", "验证码已过期或未发送，请重新获取")
    if row.attempts >= MAX_ATTEMPTS:
        raise _err(429, "too_many_attempts", "错误次数太多，请重新获取验证码")
    if not re.fullmatch(r"\d{6}", code) or not hmac.compare_digest(row.code_digest, code_digest(email, code)):
        left = MAX_ATTEMPTS - row.attempts - 1
        raise _err(400, "bad_code", f"验证码不正确，还可以试 {left} 次" if left > 0 else "验证码不正确，请重新获取")
    conn.execute(update(C).where(C.id == row.id).values(used_at=t))
    return row


def verify_email(conn: Connection, user_id: int, email: str, code: str) -> dict:
    """核對驗證碼；通過即新增一條已驗證的工作身份並返回。"""
    row, t = consume_code(conn, user_id, email, code), now()
    domain = row.domain
    if _domain_verified(conn, user_id, domain):
        raise _err(409, "dup_domain", "这个公司邮箱域名你已经验证过了")
    if _active_count(conn, user_id) >= MAX_IDENTITIES:
        raise _err(409, "too_many", f"最多保留 {MAX_IDENTITIES} 个工作身份，可先删除不需要的")
    wid = conn.execute(WorkIdentity.__table__.insert().values(
        user_id=user_id, method="email", company=row.company, title=row.title, detail=f"@{domain}",
        status="verified", verified_at=t, created_at=t, updated_at=t).returning(WorkIdentity.id)).scalar_one()
    w = conn.execute(select(WorkIdentity.__table__).where(WorkIdentity.id == wid)).one()
    return {"identity": view(w)}


def record_bad_attempt(conn: Connection, user_id: int, email: str, edu_id: int | None = None) -> None:
    """記一次驗證碼錯誤（verify_email 拋 bad_code 後由接口層在新事務調用）。"""
    try:
        email, _ = normalize_email(email)
    except CommunityError:
        return
    C = IdentityEmailCode
    rid = conn.execute(select(C.id).where(C.user_id == user_id, C.email_digest == email_digest(email), _scope(edu_id),
                                          C.used_at.is_(None), C.expires_at > now())
                       .order_by(C.id.desc()).limit(1)).scalar()
    if rid:
        conn.execute(update(C).where(C.id == rid).values(attempts=C.attempts + 1))


def remove(conn: Connection, user_id: int, wid: int) -> dict:
    """本人刪除一個工作身份（狀態改 revoked，不再顯示）。"""
    n = conn.execute(update(WorkIdentity).where(WorkIdentity.id == wid, WorkIdentity.user_id == user_id,
                                                WorkIdentity.status != "revoked")
                     .values(status="revoked", updated_at=now())).rowcount
    if not n:
        raise _err(404, "not_found", "没有找到这个工作身份")
    from . import identity_proofs  # M8-8：審核中的證明改撤回並刪原件
    identity_proofs.on_identity_removed(conn, user_id, wid)
    from . import identity_portfolio  # M8-9：進行中的作品主頁驗證改撤回
    identity_portfolio.on_identity_removed(conn, user_id, wid)
    return {"ok": True}


def purge_codes(conn: Connection, days: int = CODE_KEEP_DAYS) -> int:
    """刪除超過保存期的郵箱驗證碼發送記錄（每日 cleanup 調用）。"""
    return conn.execute(delete(IdentityEmailCode).where(
        IdentityEmailCode.created_at < now() - timedelta(days=days))).rowcount
