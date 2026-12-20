# 用途：M9-7 後台種子評審（2026-12-02，PRD 第六節後台「種子評審」、F-REV-2）。
#   ① 列表：「專業崗位已驗證用戶」＝至少有 1 個已驗證工作身份（公司郵箱／社保強積金／作品主頁）的未封禁用戶；
#      可按公司或崗位關鍵詞過濾、按技能顯示該技能階段和評審授權；手機只給掩碼。
#   ② 查看證明：每個已驗證工作身份的佐證摘要。原件在出結論時已刪（M8-8 口徑），這裡只有保留下來的摘要：
#      公司郵箱→郵箱域名；社保／強積金→類型、AI 識別的單位名與月份、管理員結論和備註；作品主頁→平台、帳號、主頁地址、
#      自動核對或人工核對。
#   ③ 按技能授權：必須選定該用戶一個已驗證工作身份作依據（F-REV-2「通過工作身份驗證後」），備註必填；
#      沿用 reviewers.seed_grant（授權後一律待校準）；核實依據自動帶上工作身份，記操作日誌。
#      已是待校準或可接單的不重複授權（避免把可接單的評審員打回待校準）；暫停／撤銷的可重新授權（重新校準）。
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.engine import Connection

from . import reviewers
from .auth import mask_phone
from .identity import METHOD_NAME
from .identity_proofs import KINDS, summary
from .models import IdentityProof, PortfolioCheck, ReviewerGrant, Skill, User, UserSkillStatus, WorkIdentity
from .reviewers import ReviewerError

LIMIT = 100
STAGE_NAME = reviewers.STAGE_NAME


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _ident(w) -> dict:
    return {"id": w["id"], "method": w["method"], "method_name": METHOD_NAME.get(w["method"], w["method"]),
            "company": w["company"], "title": w["title"], "verified_at": _iso(w["verified_at"])}


def candidates(conn: Connection, q: str = "", skill_code: str | None = None, limit: int = LIMIT) -> dict:
    """專業崗位已驗證用戶列表（最近驗證在前）；skill_code 給定時帶該技能階段和評審授權。"""
    if skill_code:
        reviewers._skill(conn, skill_code)
    W = WorkIdentity
    cond = [W.status == "verified", User.status != "banned"]
    q = (q or "").strip()
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        cond.append(or_(W.company.ilike(like), W.title.ilike(like)))
    uq = (select(W.user_id, func.max(W.verified_at).label("last")).join(User, User.id == W.user_id)
          .where(*cond).group_by(W.user_id).order_by(func.max(W.verified_at).desc().nullslast(), W.user_id.desc()))
    rows = conn.execute(uq.limit(limit + 1)).all()
    more = len(rows) > limit
    uids = [r.user_id for r in rows[:limit]]
    if not uids:
        return {"items": [], "more": False, "skill": skill_code}
    phones = dict(conn.execute(select(User.id, User.phone).where(User.id.in_(uids))).all())
    idents: dict[int, list] = {u: [] for u in uids}
    for w in conn.execute(select(W.__table__).where(W.user_id.in_(uids), W.status == "verified")
                          .order_by(W.verified_at.desc())).mappings():
        idents[w["user_id"]].append(_ident(w))
    grants: dict[int, list] = {u: [] for u in uids}
    for g in conn.execute(select(ReviewerGrant.__table__).where(ReviewerGrant.user_id.in_(uids))
                          .order_by(ReviewerGrant.skill_code)).mappings():
        grants[g["user_id"]].append({"skill_code": g["skill_code"], **reviewers._grant_out(dict(g))})
    stages: dict[int, str] = {}
    if skill_code:
        stages = dict(conn.execute(select(UserSkillStatus.user_id, UserSkillStatus.stage).where(
            UserSkillStatus.user_id.in_(uids), UserSkillStatus.skill_code == skill_code)).all())
    items = []
    for u in uids:
        e = {"user_id": u, "phone_masked": mask_phone(phones.get(u) or ""), "identities": idents[u], "grants": grants[u]}
        if skill_code:
            st = stages.get(u) or "not_started"
            g = next((x for x in grants[u] if x["skill_code"] == skill_code), None)
            e.update({"stage": st, "stage_name": STAGE_NAME.get(st, st), "grant": g})
        items.append(e)
    return {"items": items, "more": more, "skill": skill_code}


def _evidence(conn: Connection, w) -> dict:
    """單個已驗證工作身份的佐證摘要。"""
    out = _ident(w)
    if w["method"] == "email":
        out["evidence"] = {"email_domain": w["detail"]}
    elif w["method"] == "social":
        p = conn.execute(select(IdentityProof.__table__).where(IdentityProof.identity_id == w["id"])
                         .order_by(IdentityProof.id.desc())).mappings().first()
        out["evidence"] = None if not p else {
            "proof_id": p["id"], "kind": p["kind"], "kind_name": KINDS.get(p["kind"], p["kind"]),
            "filled_company": p["company"], "ai_status": p["ai_status"], "ai_summary": summary(p["ai_result"]),
            "decided_by": p["decided_by"], "decided_at": _iso(p["decided_at"]), "note": p["note"],
            "files_deleted": p["files_deleted_at"] is not None}
    elif w["method"] == "portfolio":
        p = conn.execute(select(PortfolioCheck.__table__).where(PortfolioCheck.identity_id == w["id"])
                         .order_by(PortfolioCheck.id.desc())).mappings().first()
        out["evidence"] = None if not p else {
            "platform": p["platform"], "account": p["account"], "profile_url": p["profile_url"],
            "how": "人工核对" if p["decided_by"] else "自动核对（主页找到验证码）",
            "decided_by": p["decided_by"], "decided_at": _iso(p["decided_at"] or p["last_check_at"]), "note": p["note"]}
    else:
        out["evidence"] = None
    return out


def detail(conn: Connection, user_id: int) -> dict:
    """單個用戶：已驗證工作身份及佐證、各技能階段、全部評審授權（含備註）。"""
    u = conn.execute(select(User.id, User.phone, User.status).where(User.id == user_id)).first()
    if not u:
        raise ReviewerError(404, "no_user", "用户不存在")
    ws = conn.execute(select(WorkIdentity.__table__).where(WorkIdentity.user_id == user_id,
                                                           WorkIdentity.status == "verified")
                      .order_by(WorkIdentity.verified_at.desc())).mappings().all()
    stages = [{"skill_code": r.skill_code, "stage": r.stage, "stage_name": STAGE_NAME.get(r.stage, r.stage)}
              for r in conn.execute(select(UserSkillStatus.skill_code, UserSkillStatus.stage).where(
                  UserSkillStatus.user_id == user_id, UserSkillStatus.stage != "not_started")
                  .order_by(UserSkillStatus.skill_code))]
    grants = [{"skill_code": g["skill_code"], **reviewers._grant_out(dict(g)), "note": g["note"],
               "granted_by": g["granted_by"]}
              for g in conn.execute(select(ReviewerGrant.__table__).where(ReviewerGrant.user_id == user_id)
                                    .order_by(ReviewerGrant.skill_code)).mappings()]
    skills = [{"code": s.code, "name": s.name} for s in
              conn.execute(select(Skill.code, Skill.name).where(Skill.status == "open").order_by(Skill.route, Skill.sort))]
    return {"user_id": u.id, "phone_masked": mask_phone(u.phone or ""), "status": u.status,
            "identities": [_evidence(conn, w) for w in ws], "stages": stages, "grants": grants, "skills": skills}


def grant(conn: Connection, user_id: int, skill_code: str, identity_id: int, note: str, actor: str,
          ip: str = "") -> dict:
    """按技能授權種子評審：須選該用戶一個已驗證工作身份作依據、備註必填；授權後待校準；記操作日誌。"""
    note = (note or "").strip()
    if not note:
        raise ReviewerError(400, "note_required", "请填写核实依据（如看过哪些作品、为何能评该技能）")
    u = conn.execute(select(User.status).where(User.id == user_id)).first()
    if not u:
        raise ReviewerError(404, "no_user", "用户不存在")
    if u.status == "banned":
        raise ReviewerError(409, "banned", "该账号已封禁，不能授权")
    w = conn.execute(select(WorkIdentity.__table__).where(
        WorkIdentity.id == identity_id, WorkIdentity.user_id == user_id)).mappings().first()
    if not w or w["status"] != "verified":
        raise ReviewerError(409, "no_identity", "请选择该用户一个已验证的工作身份作依据")
    reviewers._skill(conn, skill_code)
    g = reviewers._grant(conn, user_id, skill_code, lock=True)
    if g and g["status"] in ("calibrating", "active"):
        raise ReviewerError(409, "already", f"该用户已是此技能评审员（{reviewers.STATUSES[g['status']]}），无需再授权")
    basis = " · ".join(x for x in (w["company"], w["title"], METHOD_NAME.get(w["method"], w["method"])) if x)
    full = f"工作身份#{w['id']} {basis}；{note}"[:200]
    return reviewers.seed_grant(conn, user_id, skill_code, actor, full, ip)  # 內含操作日誌 reviewer.seed
