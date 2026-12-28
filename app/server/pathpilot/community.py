# 用途：M8-2 社群內容後端（2026-12-02）：PRD 4.7 F-COM。
#   - 帖子三類：qa 技能問答（可由管理員標為常見問題）／share 提示詞、參數、模板分享／critique 練習作品求點評（不計入驗證，
#     與正式評審分開）；每帖屬於一項技能；帖子下可回覆。
#   - 需登錄（登錄即手機號驗證）才能發帖、回覆、舉報；瀏覽不需登錄，下發內容不含作者 id、手機號。
#   - 內容審核＝本機規則攔截（引流、聯繫方式，沿用 links.ad_flags）＋AI 預審（DeepSeek）＋舉報＋後台人工處理。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 先審後發：新帖／回覆先為 pending，只作者可見；AI 預審通過才展示；AI 判違規 → hidden 待後台；
#     AI 不可用（未配置、出錯滿 3 次、預算保險絲）→ 留在 pending 等後台人工處理，不放行；
#   - 違規類別：廣告引流、聯繫方式、辱罵攻擊、色情暴力、違法、泄露測試題目或答案、與技能學習無關；
#   - 舉報：每人每條一次，不同用戶未處理舉報達 3 → 自動隱藏待後台；
#   - 頻率：每人每天發帖 5、回覆 30；標題 4–60 字、正文 10–2000 字、回覆 2–1000 字；
#   - 作者可刪除自己的帖子（連同其下回覆）和回覆；帳號注銷時其帖子和回覆一併刪除（不匿名保留）；
#   - 作品求點評暫只支持文字（圖片附件另做）；不展示作者身份，只標「我」和「楼主」。
# M8-4（2026-12-02）：帖子可屬於學習小組（group_id），組內帖子只當前組員可見、可回覆、可舉報，不進公開列表和常見問題；
#   技能取小組的技能；審核流程與公開帖子相同。
# M21（2026-12-28，用戶：作品可發佈供他人品評）：kind=work 由 profile.publish 從「我的作品」發佈，不能直接發帖；帶鏈接，默認不署名，
#   點評就是回覆；審核期間作品被改過，那次審核結論作廢，重新審。
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import Integer, and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from . import budget, mediagen
from .links import ad_flags
from .models import CommunityPost, CommunityReply, CommunityReport, Skill

KINDS = ("qa", "share", "critique")
KIND_NAMES = {"qa": "技能问答", "share": "提示词／参数／模板分享", "critique": "练习作品求点评", "work": "作品"}
TITLE_MIN, TITLE_MAX = 4, 60
BODY_MIN, BODY_MAX = 10, 2000
REPLY_MIN, REPLY_MAX = 2, 1000
DAILY_POSTS, DAILY_REPLIES = 5, 30
REPORT_HIDE_THRESHOLD = 3
REPORT_REASONS = ("ad", "abuse", "leak", "off_topic", "other")
AI_MAX_TRIES = 3
PAGE_SIZE = 20
BATCH = 30
STATUS_NAMES = {"pending": "审核中", "active": "已发布", "hidden": "待人工处理", "removed": "已移除"}
CATEGORIES = ("ad", "contact", "abuse", "porn", "illegal", "leak", "off_topic")

MOD_SYSTEM = """你是職業技能學習社群的內容預審員。社群只討論 AI 相關職業技能的學習（提問、分享提示詞參數模板、作品求點評）。
判斷用戶內容是否可以發佈。以下任一情況判為不可發佈，category 取對應代碼：
- ad：廣告、引流、推銷課程或服務、刷單；
- contact：留微信／QQ／手機號／群號等私下聯繫方式；
- abuse：辱罵、人身攻擊、歧視；
- porn：色情、血腥暴力；
- illegal：違法違規、政治敏感、詐騙、侵犯他人隱私；
- leak：泄露或索要平台測試的題目、答案、評分標準以求作弊；
- off_topic：與技能學習完全無關（閒聊灌水、無意義字符）。
用戶展示自己的作品（標題、說明、作品鏈接、署名）供人點評屬正常；鏈接域名明顯是賭博、色情、釣魚或推廣購買的不可發佈。
討論提示詞、參數、工具用法、作品優缺點、求職經驗都屬正常。拿不準時判可發佈（後續有舉報和人工處理）。
只輸出 JSON：{"ok": true 或 false, "category": "代碼或 none", "reason": "一句話理由（簡體中文，30 字內）"}"""

Moderator = Callable[[str], dict]


class CommunityError(Exception):
    """接口層錯誤：status 為 HTTP 狀態碼，code 給前端判斷，msg 為簡體中文提示。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def now() -> datetime:
    return datetime.now(timezone.utc)


def _skill(conn: Connection, code: str):
    s = conn.execute(select(Skill.code, Skill.name).where(Skill.code == code)).first()
    if not s:
        raise CommunityError(404, "no_skill", "未知技能")
    return s


def _check_text(*texts: str) -> None:
    """本機規則攔截引流和聯繫方式（同學習鏈接）。"""
    flags = ad_flags(*texts)
    if flags:
        raise CommunityError(400, "ad_text", "内容含引流或联系方式（" + "、".join(flags) + "），请删掉后再提交")


def _daily(conn: Connection, model, user_id: int, limit: int, what: str, t: datetime) -> None:
    n = conn.execute(select(func.count()).select_from(model).where(
        model.user_id == user_id, model.created_at >= t - timedelta(days=1))).scalar_one()
    if n >= limit:
        raise CommunityError(429, "daily_limit", f"每天最多{what} {limit} 次，明天再来")


# ---------------- 發帖、回覆、刪除 ----------------

def _group_guard(conn: Connection, group_id: int | None, user_id: int | None) -> None:
    """組內內容：只當前組員可見可操作，否則 404。"""
    if group_id is not None:
        from . import groups  # 延遲導入：groups 依賴本模塊
        if not groups.is_member(conn, group_id, user_id):
            raise CommunityError(404, "not_found", "内容不存在或你不是组员")


def create_post(conn: Connection, user_id: int, skill_code: str, kind: str, title: str, body: str,
                at: datetime | None = None, group_id: int | None = None) -> dict:
    """發帖：校驗類型、字數、引流、每日上限；寫入 pending 等 AI 預審。group_id 給定時發到小組（須是組員，技能取小組的）。"""
    t = at or now()
    if kind not in KINDS:
        raise CommunityError(400, "bad_kind", "帖子类型不正确")
    if group_id is not None:
        from . import groups
        skill_code = groups.require_member(conn, group_id, user_id)["skill_code"]
    _skill(conn, skill_code)
    title, body = (title or "").strip(), (body or "").strip()
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        raise CommunityError(400, "bad_title", f"标题需 {TITLE_MIN}–{TITLE_MAX} 字")
    if not BODY_MIN <= len(body) <= BODY_MAX:
        raise CommunityError(400, "bad_body", f"正文需 {BODY_MIN}–{BODY_MAX} 字")
    _check_text(title, body)
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 58_000_000 + user_id})  # 併發發帖不超上限
    _daily(conn, CommunityPost, user_id, DAILY_POSTS, "发帖", t)
    pid = conn.execute(CommunityPost.__table__.insert().values(
        user_id=user_id, skill_code=skill_code, kind=kind, title=title, body=body, status="pending", group_id=group_id)
        .returning(CommunityPost.id)).scalar_one()
    return {"id": pid, "status": "pending", "status_name": STATUS_NAMES["pending"], "group_id": group_id}


def _post(conn: Connection, post_id: int, lock: bool = False):
    q = select(CommunityPost).where(CommunityPost.id == post_id)
    if lock:
        q = q.with_for_update()
    return conn.execute(q).mappings().first()


def create_reply(conn: Connection, user_id: int, post_id: int, body: str, at: datetime | None = None) -> dict:
    """回覆：只能回覆已發佈的帖子；寫入 pending 等 AI 預審。"""
    t = at or now()
    p = _post(conn, post_id)
    if not p or p["status"] != "active":
        raise CommunityError(404, "no_post", "帖子不存在或未发布")
    _group_guard(conn, p["group_id"], user_id)
    body = (body or "").strip()
    if not REPLY_MIN <= len(body) <= REPLY_MAX:
        raise CommunityError(400, "bad_body", f"回复需 {REPLY_MIN}–{REPLY_MAX} 字")
    _check_text(body)
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 58_000_000 + user_id})
    _daily(conn, CommunityReply, user_id, DAILY_REPLIES, "回复", t)
    rid = conn.execute(CommunityReply.__table__.insert().values(post_id=post_id, user_id=user_id, body=body,
                                                                status="pending").returning(CommunityReply.id)).scalar_one()
    return {"id": rid, "post_id": post_id, "status": "pending", "status_name": STATUS_NAMES["pending"]}


def delete_own(conn: Connection, user_id: int, target: str, target_id: int) -> dict:
    """作者刪除自己的帖子（連同回覆）或回覆；不是本人的返回 404。"""
    model = CommunityPost if target == "post" else CommunityReply
    n = conn.execute(delete(model).where(model.id == target_id, model.user_id == user_id)).rowcount
    if not n:
        raise CommunityError(404, "not_found", "内容不存在")
    conn.execute(delete(CommunityReport).where(CommunityReport.target == target, CommunityReport.target_id == target_id))
    if target == "post":  # 回覆已級聯刪除，清掉其舉報
        purge_orphan_reports(conn)
    return {"deleted": True, "target": target, "id": target_id}


def purge_orphan_reports(conn: Connection) -> int:
    """刪除指向已不存在帖子／回覆的舉報（刪帖、注銷帳號後調用）；返回刪除數。"""
    n = 0
    for target, table in (("post", "community_posts"), ("reply", "community_replies")):
        n += conn.execute(text(f"DELETE FROM community_reports r WHERE r.target = :t AND NOT EXISTS "
                               f"(SELECT 1 FROM {table} x WHERE x.id = r.target_id)"), {"t": target}).rowcount
    return n


# ---------------- 瀏覽 ----------------

def _post_out(p, user_id: int | None, replies_n: int = 0, reported: bool = False, skill_name: str = "") -> dict:
    """下發給用戶端的帖子字段（不含作者 id、AI 預審細節）。"""
    return {"id": p["id"], "skill_code": p["skill_code"], "skill_name": skill_name, "kind": p["kind"],
            "kind_name": KIND_NAMES[p["kind"]], "title": p["title"], "body": p["body"],
            "status": p["status"], "status_name": STATUS_NAMES.get(p["status"], p["status"]),
            "is_faq": bool(p["is_faq"]), "created_at": p["created_at"].isoformat(), "replies": replies_n,
            "mine": user_id is not None and p["user_id"] == user_id, "reported": reported, "group_id": p["group_id"],
            "url": p["url"], "author": p["author"]}


def _visible(model, user_id: int | None):
    """展示條件：已發佈；作者本人另可見自己 pending／hidden 的內容。"""
    if user_id is None:
        return model.status == "active"
    return or_(model.status == "active", and_(model.user_id == user_id, model.status.in_(("pending", "hidden"))))


def _reply_counts(conn: Connection, ids: list[int]) -> dict:
    if not ids:
        return {}
    return dict(conn.execute(select(CommunityReply.post_id, func.count()).where(
        CommunityReply.post_id.in_(ids), CommunityReply.status == "active").group_by(CommunityReply.post_id)).all())


def _my_reports(conn: Connection, user_id: int | None, target: str, ids: list[int]) -> set:
    if user_id is None or not ids:
        return set()
    return set(conn.execute(select(CommunityReport.target_id).where(
        CommunityReport.user_id == user_id, CommunityReport.target == target,
        CommunityReport.target_id.in_(ids))).scalars())


def list_posts(conn: Connection, user_id: int | None, skill_code: str | None = None, kind: str | None = None,
               mine: bool = False, page: int = 1, group_id: int | None = None) -> dict:
    """帖子列表（新帖在前）：可按技能、類型篩選；mine 只看自己的（含審核中）；group_id 看小組內帖子（須是組員）。
    公開列表和 mine 都不含小組帖子。"""
    if kind is not None and kind not in KIND_NAMES:
        raise CommunityError(400, "bad_kind", "帖子类型不正确")
    if skill_code:
        _skill(conn, skill_code)
    if mine and user_id is None:
        raise CommunityError(401, "login", "请先登录")
    if group_id is not None:
        if user_id is None:
            raise CommunityError(401, "login", "请先登录")
        _group_guard(conn, group_id, user_id)
        cond = [_visible(CommunityPost, user_id), CommunityPost.group_id == group_id]
    elif mine:
        cond = [CommunityPost.user_id == user_id, CommunityPost.status != "removed", CommunityPost.group_id.is_(None)]
    else:
        cond = [_visible(CommunityPost, user_id), CommunityPost.group_id.is_(None)]
    if skill_code:
        cond.append(CommunityPost.skill_code == skill_code)
    if kind:
        cond.append(CommunityPost.kind == kind)
    page = max(1, min(int(page or 1), 500))
    total = conn.execute(select(func.count()).select_from(CommunityPost).where(*cond)).scalar_one()
    rows = conn.execute(select(CommunityPost.__table__, Skill.name.label("skill_name"))
                        .join(Skill, Skill.code == CommunityPost.skill_code).where(*cond)
                        .order_by(CommunityPost.id.desc()).limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).mappings().all()
    ids = [r["id"] for r in rows]
    cnt, rep = _reply_counts(conn, ids), _my_reports(conn, user_id, "post", ids)
    return {"items": [_post_out(r, user_id, cnt.get(r["id"], 0), r["id"] in rep, r["skill_name"]) for r in rows],
            "page": page, "page_size": PAGE_SIZE, "total": int(total),
            "kinds": [{"code": k, "name": n} for k, n in KIND_NAMES.items()]}


def get_post(conn: Connection, user_id: int | None, post_id: int) -> dict:
    """帖子詳情＋回覆（舊到新）；未發佈的只作者可見。"""
    p = conn.execute(select(CommunityPost.__table__, Skill.name.label("skill_name"))
                     .join(Skill, Skill.code == CommunityPost.skill_code)
                     .where(CommunityPost.id == post_id, _visible(CommunityPost, user_id))).mappings().first()
    if not p:
        raise CommunityError(404, "no_post", "帖子不存在或未发布")
    if p["group_id"] is not None:
        _group_guard(conn, p["group_id"], user_id)
    rs = conn.execute(select(CommunityReply).where(CommunityReply.post_id == post_id, _visible(CommunityReply, user_id))
                      .order_by(CommunityReply.id).limit(500)).mappings().all()
    rrep = _my_reports(conn, user_id, "reply", [r["id"] for r in rs])
    replies = [{"id": r["id"], "body": r["body"], "status": r["status"],
                "status_name": STATUS_NAMES.get(r["status"], r["status"]), "created_at": r["created_at"].isoformat(),
                "mine": user_id is not None and r["user_id"] == user_id, "is_op": r["user_id"] == p["user_id"],
                "reported": r["id"] in rrep} for r in rs]
    out = _post_out(p, user_id, sum(1 for r in rs if r["status"] == "active"),
                    post_id in _my_reports(conn, user_id, "post", [post_id]), p["skill_name"])
    return {"post": out, "replies": replies, "can_reply": user_id is not None and p["status"] == "active"}


def faq(conn: Connection, skill_code: str, limit: int = 20) -> dict:
    """技能的常見問題（管理員標記的已發佈問答，最新標記在前）。"""
    _skill(conn, skill_code)
    rows = conn.execute(select(CommunityPost.id, CommunityPost.title, CommunityPost.body, CommunityPost.faq_at)
                        .where(CommunityPost.skill_code == skill_code, CommunityPost.kind == "qa",
                               CommunityPost.group_id.is_(None),
                               CommunityPost.is_faq.is_(True), CommunityPost.status == "active")
                        .order_by(CommunityPost.faq_at.desc().nulls_last(), CommunityPost.id.desc()).limit(limit)).all()
    return {"skill_code": skill_code, "items": [{"id": r.id, "title": r.title, "body": r.body[:300]} for r in rows]}


# ---------------- 舉報 ----------------

def report(conn: Connection, user_id: int, target: str, target_id: int, reason: str, note: str = "") -> dict:
    """舉報帖子或回覆：每人每條一次；不能舉報自己的；不同用戶未處理舉報達閾值 → 自動隱藏待後台。"""
    if target not in ("post", "reply"):
        raise CommunityError(400, "bad_target", "举报对象不正确")
    if reason not in REPORT_REASONS:
        raise CommunityError(400, "bad_reason", "举报原因不正确")
    model = CommunityPost if target == "post" else CommunityReply
    row = conn.execute(select(model.id, model.user_id, model.status).where(model.id == target_id).with_for_update()).first()
    if not row or row.status != "active":
        raise CommunityError(404, "not_found", "内容不存在或已隐藏")
    gid = conn.execute(select(CommunityPost.group_id).where(
        CommunityPost.id == (target_id if target == "post" else
                             select(CommunityReply.post_id).where(CommunityReply.id == target_id).scalar_subquery()))).scalar()
    _group_guard(conn, gid, user_id)
    if row.user_id == user_id:
        raise CommunityError(403, "own", "不能举报自己的内容")
    got = conn.execute(pg_insert(CommunityReport).values(
        target=target, target_id=target_id, user_id=user_id, reason=reason, note=(note or "").strip()[:200])
        .on_conflict_do_nothing().returning(CommunityReport.target_id)).scalar()
    if got is None:
        raise CommunityError(409, "already_reported", "你已经举报过这条内容")
    n = conn.execute(select(func.count()).select_from(CommunityReport).where(
        CommunityReport.target == target, CommunityReport.target_id == target_id,
        CommunityReport.resolved.is_(False))).scalar_one()
    hidden = n >= REPORT_HIDE_THRESHOLD
    if hidden:
        conn.execute(update(model).where(model.id == target_id, model.status == "active")
                     .values(status="hidden", hide_reason="reports"))
    return {"target": target, "id": target_id, "reported": True, "hidden": hidden}


# ---------------- AI 預審 ----------------

def deepseek_moderate(content: str) -> dict:
    """用 DeepSeek 預審一條內容；失敗拋異常。返回 {ok, category, reason, tokens, model}。"""
    from .qbank import deepseek_llm

    out, tok, model = deepseek_llm(MOD_SYSTEM, f"用戶內容：<<<{content}>>>", temperature=0.2)
    if not isinstance(out.get("ok"), bool):
        raise ValueError("輸出缺 ok")
    cat = str(out.get("category") or "none")
    return {"ok": out["ok"], "category": cat if cat in CATEGORIES else ("none" if out["ok"] else "other"),
            "reason": str(out.get("reason") or "")[:200], "tokens": int(tok or 0), "model": model}


def _material(conn: Connection, target: str, row) -> str:
    """送預審的文字：帖子＝技能＋類型＋標題＋正文；回覆＝所屬帖子標題＋回覆。"""
    if target == "post":
        sk = conn.execute(select(Skill.name).where(Skill.code == row["skill_code"])).scalar() or row["skill_code"]
        extra = f"\n作品鏈接：{row['url']}\n署名：{row['author'] or '無'}" if row["kind"] == "work" else ""
        return f"技能：{sk}\n類型：{KIND_NAMES[row['kind']]}\n標題：{row['title']}\n正文：{row['body']}{extra}"
    pt = conn.execute(select(CommunityPost.title).where(CommunityPost.id == row["post_id"])).scalar() or ""
    return f"所回覆帖子標題：{pt}\n回覆：{row['body']}"


def _pending_cond(model):
    """待預審：pending、未由後台處理、失敗未滿 3 次。"""
    return and_(model.status == "pending",
                or_(model.ai_check.is_(None),
                    and_(model.ai_check["ok"].astext.is_(None), model.ai_check["by"].astext.is_(None),
                         func.coalesce(model.ai_check["tries"].astext.cast(Integer), 0) < AI_MAX_TRIES)))


def moderate_one(conn: Connection, target: str, target_id: int, judge: Moderator | None = None) -> str:
    """預審一條內容，返回 ok／flagged／skipped／budget／failed。"""
    judge = judge or deepseek_moderate
    model = CommunityPost if target == "post" else CommunityReply
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": (59_000_000 if target == "post" else 60_000_000) + target_id})
    row = conn.execute(select(model).where(model.id == target_id, _pending_cond(model))).mappings().first()
    if not row:
        return "skipped"
    try:
        budget.check(conn, "community")
    except budget.BudgetBlocked:
        return "budget"
    ref = f"{'p' if target == 'post' else 'r'}{target_id}#mod"
    prev = dict(row["ai_check"] or {})
    try:
        v = judge(_material(conn, target, row))
    except Exception as e:  # noqa: BLE001 預審失敗：留在 pending，計失敗次數（滿 3 次交後台人工）
        if budget.is_arrears(e):
            return "budget"  # 服務商欠費：不計次數，充值後補審
        conn.execute(update(model).where(model.id == target_id).values(
            ai_check={"ok": None, "tries": int(prev.get("tries") or 0) + 1, "error": type(e).__name__,
                      "at": now().isoformat()}))
        mediagen.record_usage(conn, "llm", "deepseek", "community", ref, 0, 0, False, error=type(e).__name__,
                              user_id=row["user_id"])
        return "failed"
    if "tokens" in v:
        mediagen.record_usage(conn, "llm", v.get("model") or "deepseek", "community", ref, 1, int(v["tokens"]), True,
                              user_id=row["user_id"])
    ok = v.get("ok") is True
    vals = {"ai_check": {"ok": ok, "category": v.get("category", "none"), "reason": v.get("reason", ""),
                         "model": v.get("model", ""), "at": now().isoformat()},
            "status": "active" if ok else "hidden", "hide_reason": "" if ok else "ai"}
    same = [model.id == target_id, model.status == "pending"]
    if target == "post":  # 審核期間作者改過作品：這次結論不算，留在 pending 重審
        same += [getattr(CommunityPost, k) == row[k] for k in ("title", "body", "url", "skill_code")]
    if not conn.execute(update(model).where(*same).values(**vals)).rowcount:
        return "skipped"
    return "ok" if ok else "flagged"


def run(engine: Engine, n: int = BATCH, judge: Moderator | None = None, only: dict | None = None) -> dict:
    """批量預審（cron 補漏）：先帖子後回覆，每條獨立事務；預算暫停時整批停。only={'post':[…],'reply':[…]} 限定（測試用）。"""
    st: dict[str, int] = {}
    for target, model in (("post", CommunityPost), ("reply", CommunityReply)):
        q = select(model.id).where(_pending_cond(model))
        if only is not None:
            q = q.where(model.id.in_(only.get(target) or [-1]))
        with engine.connect() as c:
            ids = list(c.execute(q.order_by(model.id).limit(n)).scalars())
        for i in ids:
            with engine.begin() as c:
                r = moderate_one(c, target, i, judge)
            st[r] = st.get(r, 0) + 1
            if r == "budget":
                return st
    return st


def moderate_bg(target: str, target_id: int) -> None:
    """接口新增後的後台任務：預審一條；任何錯誤吞掉（cron 會補）。"""
    from .db import get_engine

    try:
        with get_engine().begin() as c:
            moderate_one(c, target, target_id)
    except Exception:  # noqa: BLE001
        pass


# ---------------- 後台處理 ----------------

def admin_list(conn: Connection, status: str = "pending", limit: int = 100) -> dict:
    """後台列待處理內容（pending 待預審／人工、hidden 違規或被舉報、active、removed），含 AI 預審和舉報情況。"""
    out = []
    for target, model in (("post", CommunityPost), ("reply", CommunityReply)):
        rows = conn.execute(select(model).where(model.status == status).order_by(model.id).limit(limit)).mappings().all()
        ids = [r["id"] for r in rows]
        reps: dict = {}
        if ids:
            for tid, reason, note in conn.execute(select(CommunityReport.target_id, CommunityReport.reason,
                                                         CommunityReport.note).where(
                    CommunityReport.target == target, CommunityReport.target_id.in_(ids),
                    CommunityReport.resolved.is_(False))).all():
                reps.setdefault(tid, []).append({"reason": reason, "note": note})
        for r in rows:
            it = {"target": target, "id": r["id"], "user_id": r["user_id"], "body": r["body"], "status": r["status"],
                  "hide_reason": r["hide_reason"], "ai_check": r["ai_check"], "reports": reps.get(r["id"], []),
                  "created_at": r["created_at"].isoformat()}
            if target == "post":
                if r["url"]:
                    it["body"] += f"\n作品链接：{r['url']}" + (f"\n署名：{r['author']}" if r["author"] else "")
                it |= {"skill_code": r["skill_code"], "kind": r["kind"], "title": r["title"], "is_faq": r["is_faq"],
                       "group_id": r["group_id"]}
            else:
                it["post_id"] = r["post_id"]
            out.append(it)
    out.sort(key=lambda x: x["created_at"])
    return {"status": status, "items": out}


def admin_review(conn: Connection, target: str, target_id: int, action: str) -> dict:
    """後台處理：approve 發佈（含恢復被隱藏的）／remove 移除；同時把該內容的舉報標為已處理。"""
    if target not in ("post", "reply") or action not in ("approve", "remove"):
        raise ValueError("參數不正確")
    model = CommunityPost if target == "post" else CommunityReply
    row = conn.execute(select(model.id, model.ai_check).where(model.id == target_id).with_for_update()).first()
    if not row:
        raise LookupError(target_id)
    ai = dict(row.ai_check or {}) | {"by": "admin", "admin_action": action, "admin_at": now().isoformat()}
    vals = {"status": "active", "hide_reason": ""} if action == "approve" else {"status": "removed", "hide_reason": "admin"}
    if action == "remove" and target == "post":
        vals["is_faq"] = False
    conn.execute(update(model).where(model.id == target_id).values(ai_check=ai, **vals))
    conn.execute(update(CommunityReport).where(CommunityReport.target == target, CommunityReport.target_id == target_id)
                 .values(resolved=True))
    return {"target": target, "id": target_id, "status": vals["status"]}


def admin_set_faq(conn: Connection, post_id: int, on: bool) -> dict:
    """後台把已發佈的技能問答標為／取消常見問題。"""
    p = _post(conn, post_id, lock=True)
    if not p:
        raise LookupError(post_id)
    if on and (p["kind"] != "qa" or p["status"] != "active" or p["group_id"] is not None):
        raise ValueError("只有已发布的公开技能问答可以标为常见问题")
    conn.execute(update(CommunityPost).where(CommunityPost.id == post_id).values(
        is_faq=on, faq_at=now() if on else None))
    return {"id": post_id, "is_faq": on}


if __name__ == "__main__":  # cron：python -m pathpilot.community run
    import json
    import sys

    from .db import get_engine

    if len(sys.argv) > 1 and sys.argv[1] == "run":
        print(datetime.now().isoformat(timespec="seconds"), json.dumps(run(get_engine()), ensure_ascii=False))
    else:
        print("用法：python -m pathpilot.community run")
