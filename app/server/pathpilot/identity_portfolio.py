# 用途：M8-9 工作身份驗證③作品主頁驗證碼（2026-12-02，PRD 4.9 F-IDV）。
#   流程：用戶選平台（站酷／Behance／B 站／抖音／小紅書）、填主頁地址、公司（或工作室／自由職業）和崗位
#        → 平台給一個驗證碼（如 PP-7K3QX9），工作身份狀態「审核中」→ 用戶把驗證碼放到主頁簡介 → 點「核对」
#        → 服務端抓取主頁（B 站走公開名片接口）找到驗證碼即通過；抓不到（平台反爬、需登錄）可申請人工核對
#        → 後台管理員打開主頁看簡介，通過／不通過。通過後資料頁顯示「已验证：公司 · 岗位 · 作品主页 · 时间」。
#   安全：只抓白名單平台域名，地址由我們按帳號標識重新拼出（不直接用用戶給的地址），跳轉只跟同平台域名，限時限大小。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 驗證碼 7 天內有效；每次核對間隔 ≥ 30 秒，每個驗證碼最多核對 20 次；
#   - 至少自動核對過 1 次且未找到，才能申請人工核對；人工核對 30 天未處理按不通過（超时未审核）；
#   - 同一時間每人只能有 1 個進行中的作品主頁驗證；計入每人 5 個工作身份上限；
#   - 同一主頁（平台＋帳號）同一時間只能被一個 Transkill 帳號驗證或進行中；
#   - 公司欄可填工作室或「自由职业」；不核對主頁內容與公司是否對應（只證明主頁歸本人）；
#   - 只接受完整主頁地址，不接受短鏈接（v.douyin.com、xhslink.com、b23.tv），避免跳轉到任意地址；
#   - 不通過／過期／撤回的記錄 30 天後刪除；已通過的保留主頁地址以便後台撤銷；注銷隨帳號級聯刪除。
from __future__ import annotations

import html
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urljoin, urlsplit

from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import Connection, Engine

from .community import CommunityError
from .identity import MAX_IDENTITIES, _active_count, _check_text, view
from .models import PortfolioCheck, WorkIdentity

PLATFORMS = {"zcool": "站酷", "behance": "Behance", "bilibili": "B 站", "douyin": "抖音", "xiaohongshu": "小红书"}
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # 去掉易混的 0 O 1 I L
CODE_LEN = 6
CODE_DAYS = 7
CHECK_GAP = timedelta(seconds=30)
MAX_CHECKS = 20
DAILY_STARTS = 5
MANUAL_DAYS = 30
KEEP_DAYS = 30
NOTE_MAX = 200
FETCH_TIMEOUT = 8.0
FETCH_MAX_BYTES = 1536 * 1024
MAX_REDIRECTS = 3
UA = "Mozilla/5.0 (compatible; TranskillIdentityCheck/1.0)"
OPEN = ("waiting", "manual")
STAGE_NAME = {"waiting": "等待放验证码", "manual": "人工核对中", "verified": "已通过", "rejected": "未通过",
              "expired": "已过期", "withdrawn": "已撤回"}

# 平台允許的抓取域名（跳轉逐跳校驗）
HOSTS = {
    "zcool": re.compile(r"^([a-z0-9-]+\.)?zcool\.com\.cn$"),
    "behance": re.compile(r"^(www\.)?behance\.net$"),
    "bilibili": re.compile(r"^(api|space|www)\.bilibili\.com$"),
    "douyin": re.compile(r"^(www\.)?douyin\.com$"),
    "xiaohongshu": re.compile(r"^(www\.)?xiaohongshu\.com$"),
}
_ZCOOL_RESERVED = {"www", "my", "m", "static", "img", "passport", "help", "job", "edu", "api"}
_BEHANCE_RESERVED = {"gallery", "search", "joblist", "galleries", "assets", "live", "hire", "onboarding", "blog",
                     "about", "misc", "dev", "pro", "adobe", "for_you", "moodboard", "collection"}

Fetcher = Callable[[str, str], dict]


def now() -> datetime:
    return datetime.now(timezone.utc)


def _err(status: int, code: str, msg: str) -> CommunityError:
    return CommunityError(status, code, msg)


# ---------------- 主頁地址 ----------------

def parse_profile(platform: str, raw: str) -> tuple[str, str]:
    """解析主頁地址；返回 (帳號標識, 規整後主頁地址)。不支持的地址拋 400。"""
    if platform not in PLATFORMS:
        raise _err(400, "bad_platform", "请选择平台")
    s = "".join((raw or "").split())[:300]
    if s and not re.match(r"^https?://", s, re.I):
        s = "https://" + s
    sp = urlsplit(s)
    host, path = (sp.hostname or "").lower(), re.sub(r"/+$", "", sp.path or "")
    bad = _err(400, "bad_url", f"请填写{PLATFORMS[platform]}个人主页的完整地址（不支持短链接）")
    if platform == "zcool":
        m = re.fullmatch(r"/u/(\d{1,15})", path)
        if host in ("www.zcool.com.cn", "zcool.com.cn") and m:
            return f"u/{m.group(1)}", f"https://www.zcool.com.cn/u/{m.group(1)}"
        m = re.fullmatch(r"([a-z0-9][a-z0-9-]{1,39})\.zcool\.com\.cn", host)
        if m and m.group(1) not in _ZCOOL_RESERVED and path in ("",):
            return m.group(1), f"https://{m.group(1)}.zcool.com.cn/"
    elif platform == "behance":
        m = re.fullmatch(r"/([A-Za-z0-9_-]{2,40})", path)
        if host in ("www.behance.net", "behance.net") and m and m.group(1).lower() not in _BEHANCE_RESERVED:
            u = m.group(1).lower()
            return u, f"https://www.behance.net/{u}"
    elif platform == "bilibili":
        m = re.match(r"^/(\d{1,15})(/|$)", path + "/")
        if host == "space.bilibili.com" and m:
            return m.group(1), f"https://space.bilibili.com/{m.group(1)}"
    elif platform == "douyin":
        m = re.fullmatch(r"/user/([A-Za-z0-9_-]{8,100})", path)
        if host in ("www.douyin.com", "douyin.com") and m:
            return m.group(1), f"https://www.douyin.com/user/{m.group(1)}"
    elif platform == "xiaohongshu":
        m = re.fullmatch(r"/user/profile/([0-9a-fA-F]{24})", path)
        if host in ("www.xiaohongshu.com", "xiaohongshu.com") and m:
            u = m.group(1).lower()
            return u, f"https://www.xiaohongshu.com/user/profile/{u}"
    raise bad


def fetch_url(platform: str, account: str, profile_url: str) -> str:
    """實際抓取的地址：B 站用公開名片接口（簡介在 sign 欄），其餘抓規整後的主頁地址。"""
    if platform == "bilibili":
        return f"https://api.bilibili.com/x/web-interface/card?mid={account}"
    return profile_url


def new_code() -> str:
    """生成驗證碼，如 PP-7K3QX9。"""
    return "PP-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))


def has_code(body: str, code: str) -> bool:
    """頁面（HTML／JSON）裡是否有驗證碼；忽略大小寫、空白，允許省略連字符。"""
    text = html.unescape(body or "")
    text = re.sub(r"\\u002[dD]", "-", text)  # JSON 裡轉義的連字符
    flat = re.sub(r"\s+", "", text).upper()
    c = code.upper()
    return c in flat or c.replace("-", "") in flat


def http_fetch(platform: str, url: str) -> dict:
    """抓取主頁：返回 {status, body, error}；跳轉只跟同平台白名單域名，最多讀 1.5MB。"""
    import httpx

    cur = url
    try:
        with httpx.Client(timeout=FETCH_TIMEOUT, follow_redirects=False,
                          headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}) as cl:
            for _ in range(MAX_REDIRECTS + 1):
                sp = urlsplit(cur)
                if sp.scheme != "https" or not HOSTS[platform].match((sp.hostname or "").lower()):
                    return {"status": 0, "body": "", "error": "redirect_offsite"}
                with cl.stream("GET", cur) as r:
                    if r.is_redirect and r.headers.get("location"):
                        cur = urljoin(cur, r.headers["location"])
                        continue
                    buf = b""
                    for chunk in r.iter_bytes():
                        buf += chunk
                        if len(buf) >= FETCH_MAX_BYTES:
                            break
                    return {"status": r.status_code, "error": "",
                            "body": buf[:FETCH_MAX_BYTES].decode(r.encoding or "utf-8", errors="replace")}
            return {"status": 0, "body": "", "error": "too_many_redirects"}
    except Exception as e:  # noqa: BLE001 網絡錯誤一律當作「抓不到」
        return {"status": 0, "body": "", "error": type(e).__name__}


def judge(res: dict, code: str) -> str:
    """抓取結果判斷：found 找到／not_found 頁面正常但沒有／blocked 抓不到（反爬、需登錄、網絡）。"""
    st, body = res.get("status") or 0, res.get("body") or ""
    if 200 <= st < 300 and has_code(body, code):
        return "found"
    if 200 <= st < 300 and len(body) > 200:
        return "not_found"
    return "blocked"


# ---------------- 顯示 ----------------

def _check_view(r) -> dict:
    return {"id": r.id, "identity_id": r.identity_id, "platform": r.platform,
            "platform_name": PLATFORMS.get(r.platform, r.platform), "profile_url": r.profile_url, "code": r.code,
            "stage": r.stage, "stage_name": STAGE_NAME.get(r.stage, r.stage), "checks": r.checks,
            "max_checks": MAX_CHECKS, "last_result": r.last_result,
            "last_check_at": r.last_check_at.isoformat() if r.last_check_at else None,
            "expires_at": r.expires_at.isoformat() if r.expires_at else None,
            "can_manual": r.stage == "waiting" and r.checks > 0 and r.last_result in ("not_found", "blocked")}


def portfolio_of(conn: Connection, user_id: int) -> dict:
    """本人進行中的作品主頁驗證和不通過原因（供 identity.mine 合併）。"""
    P = PortfolioCheck
    cur = conn.execute(select(P.__table__).where(P.user_id == user_id, P.stage.in_(OPEN))
                       .order_by(P.id.desc()).limit(1)).first()
    notes = {r.identity_id: r.note for r in conn.execute(
        select(P.identity_id, P.note).where(P.user_id == user_id, P.stage.in_(("rejected", "expired")),
                                            P.identity_id.is_not(None))).all()}
    return {"current": _check_view(cur) if cur else None, "notes": notes,
            "platforms": [{"code": k, "name": v} for k, v in PLATFORMS.items()],
            "limits": {"code_days": CODE_DAYS, "max_checks": MAX_CHECKS, "check_gap": int(CHECK_GAP.total_seconds()),
                       "manual_days": MANUAL_DAYS}}


# ---------------- 用戶操作 ----------------

def _taken(conn: Connection, user_id: int, platform: str, account: str) -> str:
    """主頁是否已被驗證／進行中：self 本人、other 他人、空＝沒有。"""
    P, W = PortfolioCheck, WorkIdentity
    rows = conn.execute(select(P.user_id).join(W, W.id == P.identity_id).where(
        P.platform == platform, P.account == account,
        (P.stage.in_(OPEN)) | ((P.stage == "verified") & (W.status == "verified")))).scalars().all()
    if user_id in rows:
        return "self"
    return "other" if rows else ""


def _verified_by_other(conn: Connection, user_id: int, platform: str, account: str) -> bool:
    """同一主頁是否已被其他帳號驗證通過（核對通過前再查一次，防並發）。"""
    P, W = PortfolioCheck, WorkIdentity
    return conn.execute(select(P.id).join(W, W.id == P.identity_id).where(
        P.platform == platform, P.account == account, P.stage == "verified", W.status == "verified",
        P.user_id != user_id)).first() is not None


def start(conn: Connection, user_id: int, platform: str, url: str, company: str, title: str) -> dict:
    """發起作品主頁驗證：新增「审核中」工作身份並給出驗證碼。"""
    company, title = _check_text(company, title)
    account, profile = parse_profile(platform, url)
    conn.execute(select(func.pg_advisory_xact_lock(66_000_000 + user_id)))
    P, t = PortfolioCheck, now()
    if conn.execute(select(P.id).where(P.user_id == user_id, P.stage.in_(OPEN))).first():
        raise _err(409, "open", "你已有一个作品主页验证在进行中，请先完成或撤回")
    who = _taken(conn, user_id, platform, account)
    if who == "self":
        raise _err(409, "dup", "这个主页你已经验证过了")
    if who == "other":
        raise _err(409, "taken", "这个主页已被其他账号验证；如有疑问请在社群反馈")
    if conn.execute(select(func.count()).select_from(P).where(
            P.user_id == user_id, P.created_at > t - timedelta(hours=24))).scalar_one() >= DAILY_STARTS:
        raise _err(429, "daily_limit", f"24 小时内最多发起 {DAILY_STARTS} 次，请明天再试")
    if _active_count(conn, user_id) >= MAX_IDENTITIES:
        raise _err(409, "too_many", f"最多保留 {MAX_IDENTITIES} 个工作身份，可先删除不需要的")
    wid = conn.execute(WorkIdentity.__table__.insert().values(
        user_id=user_id, method="portfolio", company=company, title=title, detail=PLATFORMS[platform],
        status="pending", created_at=t, updated_at=t).returning(WorkIdentity.id)).scalar_one()
    cid = conn.execute(P.__table__.insert().values(
        user_id=user_id, identity_id=wid, platform=platform, account=account, profile_url=profile, code=new_code(),
        stage="waiting", expires_at=t + timedelta(days=CODE_DAYS), created_at=t, updated_at=t)
        .returning(P.id)).scalar_one()
    return {"check": _check_view(conn.execute(select(P.__table__).where(P.id == cid)).one())}


def _mine_open(conn: Connection, user_id: int, cid: int, lock: bool = False):
    q = select(PortfolioCheck.__table__).where(PortfolioCheck.id == cid, PortfolioCheck.user_id == user_id)
    r = conn.execute(q.with_for_update() if lock else q).first()
    if not r:
        raise _err(404, "not_found", "没有找到这个验证")
    return r


def check(engine: Engine, user_id: int, cid: int, fetcher: Fetcher | None = None) -> dict:
    """核對一次：抓主頁找驗證碼（抓取在事務外進行）；找到即通過。返回 {result, check, identity?}。"""
    fetcher = fetcher or http_fetch
    P, t = PortfolioCheck, now()
    with engine.begin() as c:
        r = _mine_open(c, user_id, cid, lock=True)
        if r.stage != "waiting":
            raise _err(409, "not_waiting", "这个验证不在等待核对状态")
        if r.expires_at <= t:
            raise _err(409, "expired", "验证码已过期，请撤回后重新发起")
        if r.checks >= MAX_CHECKS:
            raise _err(429, "too_many_checks", "核对次数已用完，可申请人工核对或撤回后重新发起")
        if r.last_check_at and t - r.last_check_at < CHECK_GAP:
            raise _err(429, "too_fast", f"请 {int((CHECK_GAP - (t - r.last_check_at)).total_seconds()) + 1} 秒后再核对")
        # 先佔位計次，避免並發重複抓取
        c.execute(update(P).where(P.id == cid).values(checks=P.checks + 1, last_check_at=t, updated_at=t))
    result = judge(fetcher(r.platform, fetch_url(r.platform, r.account, r.profile_url)), r.code)
    with engine.begin() as c:
        cur = _mine_open(c, user_id, cid, lock=True)
        if cur.stage != "waiting":  # 抓取期間被撤回
            return {"result": "skip", "check": _check_view(cur)}
        out: dict = {"result": result}
        if result == "found" and _verified_by_other(c, user_id, cur.platform, cur.account):
            result = out["result"] = "taken"
        if result == "found":
            t2 = now()
            c.execute(update(WorkIdentity).where(WorkIdentity.id == cur.identity_id).values(
                status="verified", verified_at=t2, updated_at=t2))
            c.execute(update(P).where(P.id == cid).values(stage="verified", last_result="found", decided_by="auto",
                                                          decided_at=t2, updated_at=t2))
            w = c.execute(select(WorkIdentity.__table__).where(WorkIdentity.id == cur.identity_id)).one()
            out["identity"] = view(w)
        else:
            c.execute(update(P).where(P.id == cid).values(last_result=result[:16], updated_at=now()))
        out["check"] = _check_view(c.execute(select(P.__table__).where(P.id == cid)).one())
        return out


def request_manual(conn: Connection, user_id: int, cid: int) -> dict:
    """申請人工核對（自動核對過至少 1 次且未找到）；管理員會打開主頁查看簡介。"""
    r = _mine_open(conn, user_id, cid, lock=True)
    if r.stage != "waiting":
        raise _err(409, "not_waiting", "这个验证不在等待核对状态")
    if not (r.checks > 0 and r.last_result in ("not_found", "blocked")):
        raise _err(400, "check_first", "请先把验证码放到主页简介并点「核对」；自动核对不成功时再申请人工核对")
    t = now()
    conn.execute(update(PortfolioCheck).where(PortfolioCheck.id == cid).values(stage="manual", manual_at=t, updated_at=t))
    return {"check": _check_view(conn.execute(select(PortfolioCheck.__table__).where(PortfolioCheck.id == cid)).one()),
            "manual_days": MANUAL_DAYS}


def on_identity_removed(conn: Connection, user_id: int, wid: int) -> None:
    """本人刪除工作身份時：進行中／已通過的作品主頁驗證改為撤回（30 天後刪記錄；identity.remove 調用）。"""
    t = now()
    conn.execute(update(PortfolioCheck).where(PortfolioCheck.user_id == user_id, PortfolioCheck.identity_id == wid,
                                              PortfolioCheck.stage.in_(OPEN + ("verified",)))
                 .values(stage="withdrawn", decided_at=t, updated_at=t))


# ---------------- 後台 ----------------

def _age_days(t: datetime | None) -> float:
    return (now() - t).total_seconds() / 86400 if t else 0.0


def admin_list(conn: Connection) -> list[dict]:
    """待人工核對的作品主頁（申請先後）：主頁地址、驗證碼、最近自動核對結果。"""
    P = PortfolioCheck
    rows = conn.execute(select(P.__table__, WorkIdentity.company, WorkIdentity.title)
                        .join(WorkIdentity, WorkIdentity.id == P.identity_id)
                        .where(P.stage == "manual").order_by(P.manual_at)).all()
    return [{"id": r.id, "user_id": r.user_id, "platform": r.platform, "platform_name": PLATFORMS.get(r.platform, ""),
             "profile_url": r.profile_url, "code": r.code, "company": r.company, "title": r.title,
             "checks": r.checks, "last_result": r.last_result,
             "manual_at": r.manual_at.isoformat() if r.manual_at else None,
             "days": round(_age_days(r.manual_at), 1)} for r in rows]


def decide(conn: Connection, cid: int, action: str, note: str, actor: str) -> dict:
    """管理員人工核對：approve＝主頁簡介裡看到驗證碼，工作身份改已驗證；reject＝不通過（note 給用戶看）。"""
    note = (note or "").strip()[:NOTE_MAX]
    if action not in ("approve", "reject"):
        raise _err(400, "bad_action", "action 只能是 approve／reject")
    if action == "reject" and not note:
        raise _err(400, "need_note", "不通过需要写明原因（用户能看到）")
    P = PortfolioCheck
    r = conn.execute(select(P.__table__).where(P.id == cid).with_for_update()).first()
    if not r or r.stage != "manual":
        raise _err(409, "not_pending", "这个验证不在人工核对状态")
    t = now()
    if action == "approve" and _verified_by_other(conn, r.user_id, r.platform, r.account):
        raise _err(409, "taken", "这个主页已被其他账号验证")
    vals: dict = {"status": "verified" if action == "approve" else "rejected", "updated_at": t}
    if action == "approve":
        vals["verified_at"] = t
    conn.execute(update(WorkIdentity).where(WorkIdentity.id == r.identity_id).values(**vals))
    stage = "verified" if action == "approve" else "rejected"
    conn.execute(update(P).where(P.id == cid).values(stage=stage, note=note, decided_by=actor[:48], decided_at=t,
                                                     updated_at=t))
    return {"ok": True, "stage": stage}


# ---------------- 清理 ----------------

def cleanup(conn: Connection) -> dict:
    """每日清理：驗證碼 7 天過期（未申請人工）；人工核對 30 天未處理按不通過；已結束未通過的 30 天後刪除。"""
    P, t, out = PortfolioCheck, now(), {"expired": 0, "manual_expired": 0, "purged": 0}
    for r in conn.execute(select(P.__table__).where(P.stage == "waiting", P.expires_at <= t)).all():
        conn.execute(update(P).where(P.id == r.id).values(stage="expired", note=f"验证码已过期（{CODE_DAYS} 天），请重新发起",
                                                         decided_by="system", decided_at=t, updated_at=t))
        conn.execute(update(WorkIdentity).where(WorkIdentity.id == r.identity_id).values(status="rejected", updated_at=t))
        out["expired"] += 1
    for r in conn.execute(select(P.__table__).where(P.stage == "manual",
                                                    P.manual_at < t - timedelta(days=MANUAL_DAYS))).all():
        conn.execute(update(P).where(P.id == r.id).values(stage="expired", note=f"超过 {MANUAL_DAYS} 天未审核，请重新发起",
                                                         decided_by="system", decided_at=t, updated_at=t))
        conn.execute(update(WorkIdentity).where(WorkIdentity.id == r.identity_id).values(status="rejected", updated_at=t))
        out["manual_expired"] += 1
    out["purged"] = conn.execute(delete(P).where(P.stage.in_(("rejected", "expired", "withdrawn")),
                                                 P.decided_at < t - timedelta(days=KEEP_DAYS))).rowcount
    return out
