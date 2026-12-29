# 用途：M5-1 學習視頻鏈接核心（2026-12-01）：PRD F-LNK-1/4/5。
#   - 鏈接規範化與平台識別（只收視頻平台白名單；白名單外一律攔截，等同攔截廣告和引流域名）；
#   - 標題／推薦理由中的引流文字攔截（微信號、QQ、手機號、「加V」「私信領取」等）；
#   - 排序：加權票的威爾遜置信下限 × 「看過此鏈接的用戶的測試通過率」係數；
#     新鏈接前 7 天進「新推薦」區；失效或 12 個月無票（且已上架滿 12 個月）下沉；
#   - 讀庫組裝某技能的鏈接列表（只讀，不含接口權限；接口在 M5-2）。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 置信度 95%（z=1.96）；已驗證該技能（平台驗證或以上）的投票權重 2，其他 1；
#   - 通過率係數＝平滑通過率 ÷ 技能整體通過率，限制在 [0.8, 1.2]；平滑用先驗 5 人；
#     「看過後通過」＝看過之後在該技能有交卷且至少 1 次通過；只統計看過後有交卷的人。
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import and_, func, select
from sqlalchemy.engine import Connection

from .models import LearnLink, LinkView, LinkVote, TestAttempt

Z = 1.96
NEW_DAYS = 7
STALE_DAYS = 365
VERIFIED_WEIGHT = 2
VERIFIED_STAGES = ("platform_verified", "employer_confirmed")  # 「已驗證該技能」
PASS_PRIOR_N = 5  # 通過率平滑的先驗人數
PASS_PRIOR_DEFAULT = 0.5  # 技能尚無交卷數據時的整體通過率
FACTOR_MIN, FACTOR_MAX = 0.8, 1.2

# 平台白名單：host 後綴 → 平台代碼（含各平台官方短鏈）
PLATFORM_HOSTS = {
    "bilibili.com": "bilibili", "b23.tv": "bilibili",
    "douyin.com": "douyin", "iesdouyin.com": "douyin",
    "xiaohongshu.com": "xiaohongshu", "xhslink.com": "xiaohongshu",
    "youtube.com": "youtube", "youtu.be": "youtube",
    "ixigua.com": "ixigua",
    "channels.weixin.qq.com": "weixin_channels",
    "v.qq.com": "tencent_video",
}
PLATFORM_NAMES = {"bilibili": "B站", "douyin": "抖音", "xiaohongshu": "小红书", "youtube": "YouTube",
                  "ixigua": "西瓜视频", "weixin_channels": "视频号", "tencent_video": "腾讯视频"}
LANGS = ("zh", "yue", "en", "other")
# 各平台要保留的參數（其他一律去掉，含 utm_、spm、share_ 等跟蹤參數）
_KEEP_PARAMS = {"youtube": {"v", "list", "t"}, "bilibili": {"p", "t"}, "tencent_video": {"vid"}}

_AD_PATTERNS = [
    (re.compile(r"(加|\+|➕)\s*(微|v|V|wx|WX|薇|威|q|Q|扣)"), "加微信／QQ"),
    (re.compile(r"(微信|vx|VX|wx|WX|v信|薇信|威信|qq|QQ|扣扣)[\s:：号號是为為]{0,4}[A-Za-z0-9_-]{5,}"), "聯繫方式"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "手機號"),
    (re.compile(r"私信(领取|領取|获取|獲取|拿)|(领取|領取)(资料|資料|课程|課程)|免费送|免費送|进群|進群|加群|扫码|掃碼"), "引流話術"),
    (re.compile(r"(优惠|優惠|折扣)码|(报名|報名)(链接|鏈接)|限时(特价|特價)"), "廣告話術"),
    (re.compile(r"https?://|www\.", re.I), "夾帶鏈接"),
]


class LinkError(ValueError):
    """鏈接不合規（code 給前端判斷，message 為中文提示）。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def platform_of(host: str) -> str | None:
    """按 host 後綴識別視頻平台；不在白名單返回 None。"""
    host = (host or "").lower().rstrip(".")
    for suffix, code in PLATFORM_HOSTS.items():
        if host == suffix or host.endswith("." + suffix):
            return code
    return None


def normalize_url(raw: str) -> tuple[str, str, str]:
    """校驗並規範化鏈接；返回 (清洗後 url, 查重用 url_norm, 平台代碼)；不合規拋 LinkError。"""
    s = (raw or "").strip()
    # 用戶常把「標題＋鏈接」整段粘貼：取第一個 http(s) 鏈接
    m = re.search(r"https?://[^\s，。、“”\"'<>]+", s)
    if not m:
        raise LinkError("bad_url", "请粘贴以 http:// 或 https:// 开头的视频链接")
    s = m.group(0).rstrip(").,，。】」")
    if len(s) > 500:
        raise LinkError("bad_url", "链接太长")
    parts = urlsplit(s)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise LinkError("bad_url", "链接格式不正确")
    if parts.username or parts.password or (parts.port not in (None, 80, 443)):
        raise LinkError("bad_url", "链接格式不正确")
    host = parts.hostname.lower()
    plat = platform_of(host)
    if not plat:
        raise LinkError("not_video_platform",
                        "只收视频平台的链接（B站、抖音、小红书、YouTube、西瓜视频、视频号、腾讯视频）")
    keep = _KEEP_PARAMS.get(plat, set())
    q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False) if k in keep]  # 跟蹤參數全去掉
    host_n = host[4:] if host.startswith("www.") else host
    if host_n.startswith("m.") and plat in ("bilibili", "youtube"):
        host_n = host_n[2:]
    path = re.sub(r"/+$", "", parts.path) or "/"
    clean = urlunsplit(("https", host, path, urlencode(q), ""))
    norm = urlunsplit(("https", host_n, path.lower() if plat != "youtube" else path, urlencode(sorted(q)), ""))
    return clean, norm, plat


def ad_flags(*texts: str) -> list[str]:
    """檢查標題、推薦理由等文字中的廣告／引流痕跡；返回命中的類別（空＝乾淨）。"""
    hit: list[str] = []
    for t in texts:
        for pat, name in _AD_PATTERNS:
            if t and pat.search(t) and name not in hit:
                hit.append(name)
    return hit


def wilson_lower(up: float, total: float, z: float = Z) -> float:
    """威爾遜置信下限（支持加權票數）；total=0 返回 0。"""
    if total <= 0:
        return 0.0
    p = up / total
    z2 = z * z
    denom = 1 + z2 / total
    centre = p + z2 / (2 * total)
    margin = z * math.sqrt(max(p * (1 - p) / total + z2 / (4 * total * total), 0.0))
    return max(0.0, (centre - margin) / denom)


def pass_factor(viewers_passed: int, viewers_tested: int, prior: float | None) -> float:
    """看過此鏈接的用戶的通過率係數：平滑通過率 ÷ 技能整體通過率，限制在 [0.8, 1.2]。"""
    base = prior if prior and prior > 0 else PASS_PRIOR_DEFAULT
    smoothed = (viewers_passed + PASS_PRIOR_N * base) / (viewers_tested + PASS_PRIOR_N)
    return min(FACTOR_MAX, max(FACTOR_MIN, smoothed / base))


def section_of(created_at: datetime, last_vote_at: datetime | None, dead: bool, now: datetime) -> str:
    """分區：sunk 失效或 12 個月無票（上架滿 12 個月）；new 上架 7 天內；其餘 main。"""
    if dead:
        return "sunk"
    if now - created_at > timedelta(days=STALE_DAYS) and (
            last_vote_at is None or now - last_vote_at > timedelta(days=STALE_DAYS)):
        return "sunk"
    if now - created_at <= timedelta(days=NEW_DAYS):
        return "new"
    return "main"


def rank(items: list[dict], prior: float | None, now: datetime) -> dict[str, list[dict]]:
    """排序。items 每項需含 id、created_at、last_vote_at、dead、up_w、down_w、viewers_passed、viewers_tested。
    返回 {"new": [...按上架時間新到舊], "main": [...按 score 高到低], "sunk": [...按 score]}，每項補 score、wilson、factor、section。"""
    out: dict[str, list[dict]] = {"new": [], "main": [], "sunk": []}
    for it in items:
        w = wilson_lower(it["up_w"], it["up_w"] + it["down_w"])
        f = pass_factor(it["viewers_passed"], it["viewers_tested"], prior)
        sec = section_of(it["created_at"], it.get("last_vote_at"), it.get("dead", False), now)
        out[sec].append({**it, "wilson": round(w, 6), "factor": round(f, 6), "score": round(w * f, 6), "section": sec})
    out["new"].sort(key=lambda x: (x["created_at"], x["id"]), reverse=True)
    for k in ("main", "sunk"):
        # 同分時：票多者先、再按上架早者（避免新刷的票壓過長期口碑）
        out[k].sort(key=lambda x: (-x["score"], -(x["up_w"] + x["down_w"]), x["created_at"], x["id"]))
    return out


def skill_pass_rate(conn: Connection, skill_code: str) -> float | None:
    """技能整體通過率（按人）：有交卷的人中至少通過 1 次的比例；無數據返回 None。"""
    row = conn.execute(
        select(func.count(func.distinct(TestAttempt.user_id)),
               func.count(func.distinct(TestAttempt.user_id)).filter(TestAttempt.passed.is_(True)))
        .where(TestAttempt.skill_code == skill_code, TestAttempt.passed.is_not(None))).one()
    return (row[1] / row[0]) if row[0] else None


def collect(conn: Connection, skill_code: str) -> list[dict]:
    """讀出某技能所有展示中（active）鏈接及排序所需統計。"""
    links = conn.execute(select(LearnLink.__table__).where(
        LearnLink.skill_code == skill_code, LearnLink.status == "active")).all()
    if not links:
        return []
    ids = [l.id for l in links]
    votes = {r.link_id: r for r in conn.execute(
        select(LinkVote.link_id,
               func.coalesce(func.sum(LinkVote.weight).filter(LinkVote.value > 0), 0).label("up_w"),
               func.coalesce(func.sum(LinkVote.weight).filter(LinkVote.value < 0), 0).label("down_w"),
               func.count().filter(LinkVote.value > 0).label("up_n"),
               func.count().filter(LinkVote.value < 0).label("down_n"),
               func.max(LinkVote.updated_at).label("last_vote_at"))
        .where(LinkVote.link_id.in_(ids)).group_by(LinkVote.link_id))}
    # 看過後在該技能交過卷的人、其中有通過的人
    att = (select(LinkView.link_id, LinkView.user_id,
                  func.bool_or(TestAttempt.passed).label("ok"))
           .join(TestAttempt, and_(TestAttempt.user_id == LinkView.user_id,
                                   TestAttempt.skill_code == skill_code,
                                   TestAttempt.passed.is_not(None),
                                   TestAttempt.finished_at >= LinkView.first_at))
           .where(LinkView.link_id.in_(ids))
           .group_by(LinkView.link_id, LinkView.user_id)).subquery()
    tested = {r.link_id: r for r in conn.execute(
        select(att.c.link_id, func.count().label("n"), func.count().filter(att.c.ok).label("p"))
        .group_by(att.c.link_id))}
    views = dict(conn.execute(select(LinkView.link_id, func.count()).where(LinkView.link_id.in_(ids))
                              .group_by(LinkView.link_id)).all())
    out = []
    for l in links:
        v, t = votes.get(l.id), tested.get(l.id)
        out.append({
            "id": l.id, "url": l.url, "platform": l.platform, "platform_name": PLATFORM_NAMES.get(l.platform, l.platform),
            "title": l.title, "lang": l.lang, "duration_sec": l.duration_sec, "is_free": l.is_free,
            "reason": l.reason, "user_id": l.user_id, "created_at": l.created_at, "dead": l.dead, "verified_at": l.verified_at,
            "source": l.source,
            "up_w": int(v.up_w) if v else 0, "down_w": int(v.down_w) if v else 0,
            "up_n": int(v.up_n) if v else 0, "down_n": int(v.down_n) if v else 0,
            "last_vote_at": v.last_vote_at if v else None, "views": int(views.get(l.id, 0)),
            "viewers_tested": int(t.n) if t else 0, "viewers_passed": int(t.p) if t else 0,
        })
    return out


def ranked_for_skill(conn: Connection, skill_code: str, now: datetime | None = None) -> dict[str, list[dict]]:
    """某技能鏈接的分區排序結果（new／main／sunk）。"""
    now = now or datetime.now(timezone.utc)
    return rank(collect(conn, skill_code), skill_pass_rate(conn, skill_code), now)


# ======================================================================
# M5-2（2026-12-01）：學習鏈接接口的業務層（列表、新增、投票、看過、舉報、加入目標）。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 新增權限：該技能階段達「平台初評」或以上（F-LNK-2）；每人每天最多新增 5 條；
#   - 欄位：標題 4–80 字、推薦理由 10–300 字、時長 1 分鐘–10 小時、語言 zh／yue／en／other、是否免費；
#     標題或理由含引流文字 → 拒絕（不入庫）；同技能同一規範化鏈接 → 409 已有；
#   - 「加入目標」＝在該技能上點了加入目標（in_goal），或該技能所屬路線在用戶的目標路線（F-SKL-4）中；
#   - 不能給自己貢獻的鏈接投票或舉報；投票 value 1／-1，0＝撤回；權重按投票當時是否已驗證（平台驗證或以上）；
#   - 舉報：每人每鏈接一次；不同用戶未處理舉報達 3 次 → 自動隱藏（hide_reason=reports），待後台處理；
#   - 看過：只記登錄用戶首次點開時間；未登錄也返回鏈接但不記錄。
from sqlalchemy import delete as delete_, update  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402

from . import points  # noqa: E402
from .quota import TZ  # noqa: E402
from .models import LinkFavorite, LinkReport, Skill, UserPref, UserSkillStatus  # noqa: E402
from .skill_seed import DRAFT  # noqa: E402

ADD_STAGES = ("platform_initial", "platform_verified", "employer_confirmed")  # F-LNK-2 新增權限
DAILY_ADD_LIMIT = 5
REPORT_HIDE_THRESHOLD = 3
REPORT_REASONS = ("ad", "dead", "off_topic", "other")
TITLE_MIN, TITLE_MAX = 4, 80
REASON_MIN, REASON_MAX = 10, 300
DUR_MIN, DUR_MAX = 60, 36000


class LinkApiError(Exception):
    """接口層錯誤：status 為 HTTP 狀態碼，code 給前端判斷，msg 為簡體中文提示。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _skill(conn: Connection, code: str):
    s = conn.execute(select(Skill.code, Skill.route, Skill.status).where(Skill.code == code)).first()
    if not s or s.status == DRAFT:  # M13-5：未開放（draft）技能不收鏈接
        raise LinkApiError(404, "no_skill", "未知技能")
    return s


def _stage(conn: Connection, user_id: int, code: str):
    return conn.execute(select(UserSkillStatus.stage, UserSkillStatus.in_goal).where(
        UserSkillStatus.user_id == user_id, UserSkillStatus.skill_code == code)).first()


def permissions(conn: Connection, user_id: int | None, skill_code: str) -> dict:
    """用戶在該技能鏈接區的權限：can_add 新增、can_vote 投票、weight 投票權重，並給不可用原因。"""
    if user_id is None:
        return {"logged_in": False, "can_add": False, "can_vote": False, "weight": 0, "in_goal": False,
                "add_hint": "登录后可参与", "vote_hint": "登录后可投票"}
    sk = _skill(conn, skill_code)
    st = _stage(conn, user_id, skill_code)
    stage = st.stage if st else "not_started"
    routes = conn.execute(select(UserPref.routes).where(UserPref.user_id == user_id)).scalar()
    in_goal = bool(st and st.in_goal) or sk.route in (routes or [])
    can_add = stage in ADD_STAGES
    return {"logged_in": True, "stage": stage, "in_goal": in_goal,
            "can_add": can_add, "add_hint": "" if can_add else "该技能达到「平台初评」后可推荐链接",
            "can_vote": in_goal, "vote_hint": "" if in_goal else "把该技能加入目标后可投票",
            "weight": VERIFIED_WEIGHT if stage in VERIFIED_STAGES else 1}


def _public(it: dict, my_votes: dict, my_reports: set, user_id: int | None,
            favs: dict | None = None, my_favs: set | None = None) -> dict:
    """下發給用戶端的鏈接字段（不含貢獻者 id 和排序內部統計）。"""
    return {"id": it["id"], "url": it["url"], "platform": it["platform"], "platform_name": it["platform_name"],
            "title": it["title"], "lang": it["lang"], "duration_sec": it["duration_sec"], "is_free": it["is_free"],
            "reason": it["reason"], "created_at": it["created_at"].isoformat(), "dead": it["dead"],
            "verified_on": it["verified_at"].astimezone(TZ).date().isoformat() if it.get("verified_at") else None,
            "up": it["up_n"], "down": it["down_n"], "views": it["views"], "section": it["section"],
            "mine": user_id is not None and it["user_id"] == user_id,
            "official": it.get("source") == "platform",  # M13-4 平台初始推荐（前端標籤；排序規則不變）
            "my_vote": my_votes.get(it["id"], 0), "reported": it["id"] in my_reports,
            "favs": (favs or {}).get(it["id"], 0), "my_fav": it["id"] in (my_favs or set())}


def list_for_skill(conn: Connection, skill_code: str, user_id: int | None, now: datetime | None = None) -> dict:
    """技能的鏈接列表：new／main／sunk 三區＋我的票＋我的未展示鏈接＋權限。"""
    _skill(conn, skill_code)
    r = ranked_for_skill(conn, skill_code, now)
    ids = [x["id"] for sec in r.values() for x in sec]
    my_votes: dict = {}
    my_reports: set = set()
    my_favs: set = set()
    favs: dict = {}
    mine_hidden: list = []
    if ids:
        favs = dict(conn.execute(select(LinkFavorite.link_id, func.count()).where(LinkFavorite.link_id.in_(ids))
                                 .group_by(LinkFavorite.link_id)).all())
    if user_id is not None:
        if ids:
            my_votes = dict(conn.execute(select(LinkVote.link_id, LinkVote.value).where(
                LinkVote.user_id == user_id, LinkVote.link_id.in_(ids))).all())
            my_reports = set(conn.execute(select(LinkReport.link_id).where(
                LinkReport.user_id == user_id, LinkReport.link_id.in_(ids))).scalars())
            my_favs = set(conn.execute(select(LinkFavorite.link_id).where(
                LinkFavorite.user_id == user_id, LinkFavorite.link_id.in_(ids))).scalars())
        mine_hidden = [{"id": h.id, "url": h.url, "title": h.title, "status": h.status,
                        "status_name": "审核中" if h.status == "hidden" else "已移除"}
                       for h in conn.execute(select(LearnLink.id, LearnLink.url, LearnLink.title, LearnLink.status)
                                             .where(LearnLink.skill_code == skill_code, LearnLink.user_id == user_id,
                                                    LearnLink.status != "active")
                                             .order_by(LearnLink.id.desc()).limit(20))]
    return {"skill_code": skill_code,
            "sections": {k: [_public(x, my_votes, my_reports, user_id, favs, my_favs) for x in v] for k, v in r.items()},
            "mine_hidden": mine_hidden, "perm": permissions(conn, user_id, skill_code),
            "langs": list(LANGS), "platforms": [{"code": k, "name": v} for k, v in PLATFORM_NAMES.items()]}


def add(conn: Connection, user_id: int, skill_code: str, url: str, title: str, lang: str,
        duration_sec: int, is_free: bool, reason: str, now: datetime | None = None) -> dict:
    """新增鏈接（權限、欄位、引流、查重、每日上限）；返回新鏈接 id 和狀態。"""
    now = now or datetime.now(timezone.utc)
    perm = permissions(conn, user_id, skill_code)
    if not perm["can_add"]:
        raise LinkApiError(403, "no_permission", perm["add_hint"])
    title, reason = (title or "").strip(), (reason or "").strip()
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        raise LinkApiError(400, "bad_title", f"标题需 {TITLE_MIN}–{TITLE_MAX} 字")
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        raise LinkApiError(400, "bad_reason", f"推荐理由需 {REASON_MIN}–{REASON_MAX} 字")
    if lang not in LANGS:
        raise LinkApiError(400, "bad_lang", "语言不正确")
    if not isinstance(duration_sec, int) or not DUR_MIN <= duration_sec <= DUR_MAX:
        raise LinkApiError(400, "bad_duration", "时长需在 1 分钟到 10 小时之间")
    try:
        clean, norm, plat = normalize_url(url)
    except LinkError as e:
        raise LinkApiError(400, e.code, str(e))
    flags = ad_flags(title, reason)
    if flags:
        raise LinkApiError(400, "ad_text", "标题或推荐理由含引流内容（" + "、".join(flags) + "），请删掉后再提交")
    since = now - timedelta(days=1)
    n = conn.execute(select(func.count()).select_from(LearnLink).where(
        LearnLink.user_id == user_id, LearnLink.created_at >= since)).scalar_one()
    if n >= DAILY_ADD_LIMIT:
        raise LinkApiError(429, "daily_limit", f"每天最多推荐 {DAILY_ADD_LIMIT} 条，明天再来")
    dup = conn.execute(select(LearnLink.id, LearnLink.status).where(
        LearnLink.skill_code == skill_code, LearnLink.url_norm == norm)).first()
    if dup:
        raise LinkApiError(409, "duplicate", "这个链接已经有人推荐过了" if dup.status == "active"
                           else "这个链接已经有人提交过，正在审核或已被移除")
    new_id = conn.execute(pg_insert(LearnLink).values(
        skill_code=skill_code, user_id=user_id, url=clean, url_norm=norm, platform=plat, title=title, lang=lang,
        duration_sec=duration_sec, is_free=bool(is_free), reason=reason, status="active")
        .on_conflict_do_nothing(constraint="uq_learn_links_skill_url").returning(LearnLink.id)).scalar()
    if new_id is None:  # 併發提交同一鏈接
        raise LinkApiError(409, "duplicate", "这个链接已经有人推荐过了")
    return {"id": new_id, "status": "active", "url": clean, "platform": plat}


def _active_link(conn: Connection, link_id: int):
    l = conn.execute(select(LearnLink.id, LearnLink.skill_code, LearnLink.user_id, LearnLink.url, LearnLink.status)
                     .where(LearnLink.id == link_id)).first()
    if not l or l.status != "active":
        raise LinkApiError(404, "no_link", "链接不存在或已隐藏")
    return l


def vote(conn: Connection, user_id: int, link_id: int, value: int) -> dict:
    """投票：1 讚、-1 踩、0 撤回；每人每鏈接一票可改；權重按投票當時是否已驗證該技能。"""
    if value not in (1, -1, 0):
        raise LinkApiError(400, "bad_value", "投票值不正确")
    l = _active_link(conn, link_id)
    if l.user_id == user_id:
        raise LinkApiError(403, "own_link", "不能给自己推荐的链接投票")
    perm = permissions(conn, user_id, l.skill_code)
    if not perm["can_vote"]:
        raise LinkApiError(403, "not_in_goal", perm["vote_hint"])
    if value == 0:
        conn.execute(delete_(LinkVote).where(LinkVote.link_id == link_id, LinkVote.user_id == user_id))
    else:
        stmt = pg_insert(LinkVote).values(link_id=link_id, user_id=user_id, value=value, weight=perm["weight"])
        conn.execute(stmt.on_conflict_do_update(
            index_elements=[LinkVote.link_id, LinkVote.user_id],
            set_={"value": value, "weight": perm["weight"], "updated_at": func.now()}))
    points.sync_link_award(conn, link_id, "link_upvote", user_id, value == 1)  # F-LNK-6 被點讚得分
    c = conn.execute(select(func.count().filter(LinkVote.value > 0), func.count().filter(LinkVote.value < 0))
                     .where(LinkVote.link_id == link_id)).one()
    return {"id": link_id, "my_vote": value, "up": int(c[0]), "down": int(c[1]), "weight": perm["weight"]}


def view(conn: Connection, user_id: int | None, link_id: int) -> dict:
    """點開鏈接：登錄用戶記首次看過時間；返回跳轉地址。"""
    l = _active_link(conn, link_id)
    if user_id is not None:
        conn.execute(pg_insert(LinkView).values(link_id=link_id, user_id=user_id).on_conflict_do_nothing())
    return {"id": link_id, "url": l.url, "recorded": user_id is not None}


def report(conn: Connection, user_id: int, link_id: int, reason: str, note: str = "") -> dict:
    """舉報：每人每鏈接一次；不同用戶未處理舉報達閾值 → 自動隱藏待後台處理。"""
    if reason not in REPORT_REASONS:
        raise LinkApiError(400, "bad_reason", "举报原因不正确")
    l = _active_link(conn, link_id)
    if l.user_id == user_id:
        raise LinkApiError(403, "own_link", "不能举报自己推荐的链接")
    note = (note or "").strip()[:200]
    got = conn.execute(pg_insert(LinkReport).values(link_id=link_id, user_id=user_id, reason=reason, note=note)
                       .on_conflict_do_nothing().returning(LinkReport.link_id)).scalar()
    if got is None:
        raise LinkApiError(409, "already_reported", "你已经举报过这个链接")
    n = conn.execute(select(func.count()).select_from(LinkReport).where(
        LinkReport.link_id == link_id, LinkReport.resolved.is_(False))).scalar_one()
    hidden = n >= REPORT_HIDE_THRESHOLD
    if hidden:
        conn.execute(update(LearnLink).where(LearnLink.id == link_id, LearnLink.status == "active")
                     .values(status="hidden", hide_reason="reports"))
    return {"id": link_id, "reported": True, "hidden": hidden}


def set_goal(conn: Connection, user_id: int, skill_code: str, in_goal: bool) -> dict:
    """把技能加入或移出目標（user_skill_status.in_goal；保留階段等其他字段）。"""
    _skill(conn, skill_code)
    stmt = pg_insert(UserSkillStatus).values(user_id=user_id, skill_code=skill_code, in_goal=in_goal)
    conn.execute(stmt.on_conflict_do_update(index_elements=[UserSkillStatus.user_id, UserSkillStatus.skill_code],
                                            set_={"in_goal": in_goal, "updated_at": func.now()}))
    return {"skill_code": skill_code, "in_goal": in_goal, "perm": permissions(conn, user_id, skill_code)}



def favorite(conn: Connection, user_id: int, link_id: int, on: bool) -> dict:
    """收藏／取消收藏（登錄即可，可收藏自己的鏈接但不記分）；同步貢獻者的收藏積分。"""
    _active_link(conn, link_id)
    if on:
        conn.execute(pg_insert(LinkFavorite).values(link_id=link_id, user_id=user_id).on_conflict_do_nothing())
    else:
        conn.execute(delete_(LinkFavorite).where(LinkFavorite.link_id == link_id, LinkFavorite.user_id == user_id))
    points.sync_link_award(conn, link_id, "link_favorite", user_id, on)  # F-LNK-6 被收藏得分
    n = conn.execute(select(func.count()).select_from(LinkFavorite).where(LinkFavorite.link_id == link_id)).scalar_one()
    return {"id": link_id, "my_fav": on, "favs": int(n)}


def my_favorites(conn: Connection, user_id: int, limit: int = 100) -> dict:
    """我的收藏（只列仍在展示的鏈接，新收藏在前）。"""
    rows = conn.execute(select(LearnLink.id, LearnLink.skill_code, Skill.name, LearnLink.url, LearnLink.platform,
                               LearnLink.title, LearnLink.lang, LearnLink.duration_sec, LearnLink.is_free,
                               LearnLink.dead, LinkFavorite.created_at)
                        .join(LearnLink, LearnLink.id == LinkFavorite.link_id)
                        .join(Skill, Skill.code == LearnLink.skill_code)
                        .where(LinkFavorite.user_id == user_id, LearnLink.status == "active")
                        .order_by(LinkFavorite.created_at.desc()).limit(limit)).all()
    return {"items": [{"id": r.id, "skill_code": r.skill_code, "skill_name": r.name, "url": r.url,
                       "platform": r.platform, "platform_name": PLATFORM_NAMES.get(r.platform, r.platform),
                       "title": r.title, "lang": r.lang, "duration_sec": r.duration_sec, "is_free": r.is_free,
                       "dead": r.dead, "fav_at": r.created_at.isoformat()} for r in rows]}
