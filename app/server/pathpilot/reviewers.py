# 用途：M6-1 同行評審員資格與授權（2026-12-02，PRD F-REV-1／2／7）。
#       ① 切換門檻（F-REV-7）：某技能「平台驗證」及以上的用戶滿 PEER_OPEN_MIN（10）人才開啟正式同行評審（peer_open）。
#       ② 申請資格（F-REV-1）：
#          - 正式期（peer_open）：該技能已到平台驗證或僱主確認；
#          - 過渡期（未滿 10 人）：用戶 2026-12-01 定「之後由該技能已達成（平台初評或以上）的用戶評」，故平台初評及以上可申請。
#          「級別 ≥ 被評作品」：評審只限同一技能，級別自然相同（已記待確認）。
#       ③ 種子評審（F-REV-2）：管理員按技能授權（工作身份驗證 M8 上線前由管理員自行核實，備註必填）。
#       ④ 授權後一律先「待校準」（calibrating），通過校準考核（M6-2）才「可接單」（active）；管理員可暫停、撤銷、恢復、設資深。
#       ⑤ is_active：可接單＝授權 active，且 peer 來源仍滿足當前階段要求（技能切到正式期後，過渡期的平台初評評審員自動失去接單資格）。
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import ReviewerGrant, Skill, User, UserSkillStatus
from .qbank import audit
from .skill_seed import STAGES

PEER_OPEN_MIN = 10  # F-REV-7：已驗證者滿 10 人開啟同行評審
VERIFIED_STAGES = ("platform_verified", "employer_confirmed")
INITIAL_PLUS = ("platform_initial",) + VERIFIED_STAGES
STATUSES = {"calibrating": "待校准", "active": "可接单", "suspended": "已暂停", "revoked": "已撤销"}
SOURCES = {"peer": "同行申请", "seed": "种子评审"}
ACTIONS = ("suspend", "revoke", "restore", "senior_on", "senior_off")
STAGE_NAME = dict(STAGES)


class ReviewerError(Exception):
    """評審員資格錯誤：status 為 HTTP 狀態碼，code 給前端判斷，msg 為簡體中文提示。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _skill(conn: Connection, code: str):
    s = conn.execute(select(Skill.code, Skill.name, Skill.status).where(Skill.code == code)).first()
    if not s:
        raise ReviewerError(404, "no_skill", "技能不存在")
    return s


def verified_count(conn: Connection, skill_code: str) -> int:
    """該技能已到平台驗證或僱主確認的用戶數。"""
    return int(conn.execute(select(func.count()).select_from(UserSkillStatus).where(
        UserSkillStatus.skill_code == skill_code, UserSkillStatus.stage.in_(VERIFIED_STAGES))).scalar() or 0)


def skill_mode(conn: Connection, skill_code: str) -> dict:
    """技能的同行評審階段：verified 已驗證人數、need 門檻、peer_open 是否已開啟正式同行評審。"""
    n = verified_count(conn, skill_code)
    return {"verified": n, "need": PEER_OPEN_MIN, "peer_open": n >= PEER_OPEN_MIN}


def peer_pending(conn: Connection, skill_code: str, stage: str) -> dict | None:
    """F-REV-7「待評審」標示（M6-6；M15-0d 改由平台管理員代評）：停在平台初評且該技能未開啟正式同行評審時返回 {verified, need, text}，否則 None。"""
    if stage != "platform_initial":
        return None
    m = skill_mode(conn, skill_code)
    if m["peer_open"]:
        return None
    return {"verified": m["verified"], "need": m["need"],
            "text": "待评审：作品题经平台评审员评审通过即可升「平台验证」"}  # M15-0d：初期由平台管理員代評


def required_stages(peer_open: bool) -> tuple[str, ...]:
    """申請評審員所需的本人階段（純函數）。"""
    return VERIFIED_STAGES if peer_open else INITIAL_PLUS


def _stage(conn: Connection, user_id: int, skill_code: str) -> str:
    return conn.execute(select(UserSkillStatus.stage).where(UserSkillStatus.user_id == user_id,
                                                           UserSkillStatus.skill_code == skill_code)).scalar() or "not_started"


def _grant(conn: Connection, user_id: int, skill_code: str, lock: bool = False) -> dict | None:
    q = select(ReviewerGrant.__table__).where(ReviewerGrant.user_id == user_id, ReviewerGrant.skill_code == skill_code)
    r = conn.execute(q.with_for_update() if lock else q).mappings().first()
    return dict(r) if r else None


def _grant_out(g: dict | None) -> dict | None:
    if not g:
        return None
    return {"source": g["source"], "source_name": SOURCES.get(g["source"], g["source"]), "status": g["status"],
            "status_name": STATUSES.get(g["status"], g["status"]), "senior": g["senior"],
            "calibrated_at": _iso(g["calibrated_at"]), "status_at": _iso(g["status_at"])}


def eligibility(conn: Connection, user_id: int, skill_code: str) -> dict:
    """用戶在某技能上能否申請評審員；返回 {eligible, reason, stage, mode, grant}。"""
    s = _skill(conn, skill_code)
    mode = skill_mode(conn, skill_code)
    stage = _stage(conn, user_id, skill_code)
    g = _grant(conn, user_id, skill_code)
    need = required_stages(mode["peer_open"])
    if s.status != "open":
        ok, reason = False, "该技能暂未开放"
    elif g:
        ok, reason = False, "已" + ("申请" if g["source"] == "peer" else "获授权") + "，当前状态：" + STATUSES.get(g["status"], g["status"])
    elif stage not in need:
        ok, reason = False, "需要该技能达到「" + ("平台验证" if mode["peer_open"] else "平台初评") + "」或以上"
    else:
        ok, reason = True, ""
    return {"skill_code": skill_code, "skill_name": s.name, "eligible": ok, "reason": reason, "stage": stage,
            "stage_name": STAGE_NAME.get(stage, stage), "mode": mode, "grant": _grant_out(g)}


def is_active(conn: Connection, user_id: int, skill_code: str) -> bool:
    """可接單：授權為 active 且帳號未被封禁（M9-3）；同行來源還須仍滿足當前階段要求（種子評審不看本人階段）。"""
    g = _grant(conn, user_id, skill_code)
    if not g or g["status"] != "active":
        return False
    if conn.execute(select(User.status).where(User.id == user_id)).scalar() != "active":
        return False  # 封禁期間不派單；巡檢會回收其未完成的單並補派
    if g["source"] == "seed":
        return True
    return _stage(conn, user_id, skill_code) in required_stages(skill_mode(conn, skill_code)["peer_open"])


def overview(conn: Connection, user_id: int) -> dict:
    """「我的評審資格」：本人已達平台初評或以上、或已有授權的技能逐項列出。"""
    codes = set(conn.execute(select(UserSkillStatus.skill_code).where(
        UserSkillStatus.user_id == user_id, UserSkillStatus.stage.in_(INITIAL_PLUS))).scalars())
    codes |= set(conn.execute(select(ReviewerGrant.skill_code).where(ReviewerGrant.user_id == user_id)).scalars())
    items = []
    for code in sorted(codes):
        e = eligibility(conn, user_id, code)
        e["can_review"] = is_active(conn, user_id, code)
        items.append(e)
    return {"items": items, "peer_open_min": PEER_OPEN_MIN}


def apply(conn: Connection, user_id: int, skill_code: str) -> dict:
    """用戶申請成為某技能評審員（同行來源）→ 待校準；已有授權則原樣返回。"""
    e = eligibility(conn, user_id, skill_code)
    if e["grant"]:
        return e
    if not e["eligible"]:
        raise ReviewerError(403, "not_eligible", e["reason"])
    stmt = insert(ReviewerGrant).values(user_id=user_id, skill_code=skill_code, source="peer", status="calibrating",
                                        note=("正式期" if e["mode"]["peer_open"] else "过渡期") + "申请，阶段 " + e["stage"])
    conn.execute(stmt.on_conflict_do_nothing())
    return eligibility(conn, user_id, skill_code)


def seed_grant(conn: Connection, user_id: int, skill_code: str, actor: str, note: str, ip: str = "") -> dict:
    """管理員授權種子評審（F-REV-2）→ 待校準；備註必填（寫明核實依據）。已有授權的改為種子來源並重新待校準。"""
    _skill(conn, skill_code)
    note = (note or "").strip()
    if not note:
        raise ReviewerError(400, "note_required", "请填写核实依据")
    if not conn.execute(select(User.id).where(User.id == user_id)).first():
        raise ReviewerError(404, "no_user", "用户不存在")
    vals = {"source": "seed", "status": "calibrating", "note": note[:200], "granted_by": actor[:48],
            "calibrated_at": None, "status_at": _now()}
    stmt = insert(ReviewerGrant).values(user_id=user_id, skill_code=skill_code, **vals)
    conn.execute(stmt.on_conflict_do_update(index_elements=[ReviewerGrant.user_id, ReviewerGrant.skill_code], set_=vals))
    audit(conn, actor, "reviewer.seed", f"u{user_id}:{skill_code}", {"note": note[:200]}, ip)
    return _grant_out(_grant(conn, user_id, skill_code))


def mark_calibrated(conn: Connection, user_id: int, skill_code: str) -> dict:
    """校準考核通過（M6-2 調用）：待校準 → 可接單；其他狀態不動（暫停／撤銷的不因校準恢復）。"""
    g = _grant(conn, user_id, skill_code, lock=True)
    if not g:
        raise ReviewerError(404, "no_grant", "未申请评审资格")
    if g["status"] == "calibrating":
        t = _now()
        conn.execute(update(ReviewerGrant).where(ReviewerGrant.user_id == user_id, ReviewerGrant.skill_code == skill_code)
                     .values(status="active", calibrated_at=t, status_at=t))
    return _grant_out(_grant(conn, user_id, skill_code))


def admin_action(conn: Connection, user_id: int, skill_code: str, action: str, actor: str, note: str = "",
                 ip: str = "") -> dict:
    """後台操作：suspend 暫停／revoke 撤銷／restore 恢復（已校準→可接單，未校準→待校準）／senior_on|off 資深。記操作日誌。"""
    if action not in ACTIONS:
        raise ReviewerError(400, "bad_action", "未知操作")
    g = _grant(conn, user_id, skill_code, lock=True)
    if not g:
        raise ReviewerError(404, "no_grant", "没有该评审授权")
    vals: dict = {}
    if action == "suspend":
        vals = {"status": "suspended"}
    elif action == "revoke":
        vals = {"status": "revoked"}
    elif action == "restore":
        vals = {"status": "active" if g["calibrated_at"] else "calibrating"}
    elif action in ("senior_on", "senior_off"):
        if action == "senior_on" and g["status"] != "active":
            raise ReviewerError(409, "not_active", "只有可接单的评审员可设为资深")
        vals = {"senior": action == "senior_on"}
    if "status" in vals and vals["status"] != g["status"]:
        vals["status_at"] = _now()
        if vals["status"] in ("suspended", "revoked"):
            vals["senior"] = False
    if note:
        vals["note"] = note.strip()[:200]
    conn.execute(update(ReviewerGrant).where(ReviewerGrant.user_id == user_id, ReviewerGrant.skill_code == skill_code)
                 .values(**vals))
    audit(conn, actor, "reviewer." + action, f"u{user_id}:{skill_code}", {"note": note[:200]}, ip)
    return _grant_out(_grant(conn, user_id, skill_code))


def admin_list(conn: Connection, skill_code: str | None = None, status: str | None = None) -> dict:
    """後台評審員名單（含本人當前階段、質量分）及各技能切換門檻進度。手機號只顯示後 4 位。"""
    q = (select(ReviewerGrant.__table__, User.phone, UserSkillStatus.stage)
         .join(User, User.id == ReviewerGrant.user_id)
         .outerjoin(UserSkillStatus, (UserSkillStatus.user_id == ReviewerGrant.user_id)
                    & (UserSkillStatus.skill_code == ReviewerGrant.skill_code)))
    if skill_code:
        q = q.where(ReviewerGrant.skill_code == skill_code)
    if status:
        q = q.where(ReviewerGrant.status == status)
    items = []
    for r in conn.execute(q.order_by(ReviewerGrant.skill_code, ReviewerGrant.created_at)).mappings():
        items.append({"user_id": r["user_id"], "phone_tail": (r["phone"] or "")[-4:], "skill_code": r["skill_code"],
                      "stage": r["stage"] or "not_started", **_grant_out(r), "quality": r["quality"], "note": r["note"],
                      "granted_by": r["granted_by"], "created_at": _iso(r["created_at"])})
    skills = [{"code": c, **skill_mode(conn, c)} for c in conn.execute(
        select(Skill.code).where(Skill.status == "open").order_by(Skill.route, Skill.tier, Skill.sort)).scalars()]
    return {"items": items, "skills": skills}
