# 用途：M8-5 一對一幫扶後端（2026-12-02）：PRD 4.7 F-COM「一對一幫扶」、F-REV-3、F-PTS「幫扶成功」。
#   - 幫扶者：該技能已到「平台驗證」或「僱主確認」；被幫扶者：該技能尚未到平台驗證；
#   - 申請：被幫扶者輸入幫扶者的 8 位「帮扶码」，選一項雙方都符合條件的技能，附一段說明 → 幫扶者接受／拒絕；
#   - 進行中雙方可互相留言（只雙方可見），任一方可結束；
#   - 被幫扶者在幫扶進行中把該技能升到平台驗證（peer_review._to_verified 調用 on_verified）→ 計「幫扶成功」，
#     幫扶自動結束，幫扶者得 SUCCESS_POINTS 積分（流水 kind=mentor_success、ref=mentorship:<id>）；
#   - 派單避嫌（F-REV-3「幫扶過」）：曾被接受過的幫扶關係（任一方向、含已結束）兩人互不評審 → dispatch.relation_blocked。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 不設公開幫扶者名單，只憑帮扶码（幫扶者自行分享，可重置，舊碼即失效）；不展示雙方身份，只標角色；
#   - 幫扶者同時最多 3 個進行中、10 個待處理申請；被幫扶者同一技能同時只能 1 個待處理或進行中；
#   - 待處理申請 7 天未處理自動失效；說明 0–200 字、留言 1–500 字，本機規則攔截引流和聯繫方式（只雙方可見，不走 AI 預審）；
#     每人每天最多發 50 條留言；
#   - 幫扶成功只計「進行中」期間升到平台驗證的；每段幫扶最多計 1 次；幫扶者得 20 分（＝兌換 1 次測試）；
#   - 帳號注銷：進行中／待處理的幫扶按結束處理，雙方留言刪除；幫扶記錄保留（該方置空），幫扶者的成功數不受被幫扶者注銷影響。
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.engine import Connection

from .community import CommunityError
from .links import ad_flags
from .models import MentorCode, Mentorship, MentorshipMessage, PointsLedger, Skill, UserSkillStatus

CODE_LEN = 8
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉易混的 0 O 1 I
MAX_ACTIVE_PER_MENTOR = 3
MAX_PENDING_PER_MENTOR = 10
PENDING_DAYS = 7
NOTE_MAX = 200
MSG_MAX = 500
MSG_DAILY = 50
SUCCESS_POINTS = 20
SUCCESS_KIND = "mentor_success"
VERIFIED = ("platform_verified", "employer_confirmed")
OPEN = ("pending", "active")
STATUS_NAME = {"pending": "待对方接受", "active": "帮扶中", "declined": "已拒绝", "cancelled": "已撤回",
               "expired": "已过期", "ended": "已结束", "succeeded": "帮扶成功"}
LOCK_BASE = 62_000_000

MS, MM = Mentorship, MentorshipMessage


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_code() -> str:
    """生成帮扶码（8 位，大寫字母＋數字，去掉易混字符）。"""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))


def norm_code(code: str) -> str:
    """用戶輸入的帮扶码：去空格、轉大寫。"""
    return "".join((code or "").split()).upper()[:CODE_LEN + 4]


# ---------------- 內部 ----------------

def _lock_user(conn: Connection, user_id: int) -> None:
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_BASE + user_id})


def _stage(conn: Connection, user_id: int, skill_code: str) -> str:
    return conn.execute(select(UserSkillStatus.stage).where(
        UserSkillStatus.user_id == user_id, UserSkillStatus.skill_code == skill_code)).scalar() or "not_started"


def verified_skills(conn: Connection, user_id: int) -> list[str]:
    """該用戶已到平台驗證或以上的技能（可作為幫扶者的技能）。"""
    return sorted(conn.execute(select(UserSkillStatus.skill_code).where(
        UserSkillStatus.user_id == user_id, UserSkillStatus.stage.in_(VERIFIED))).scalars())


def _skill_names(conn: Connection, codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    return dict(conn.execute(select(Skill.code, Skill.name).where(Skill.code.in_(codes))).all())


def expire_pending(conn: Connection) -> int:
    """待處理超過 PENDING_DAYS 天的申請標為已過期；返回條數（讀列表前和 cron 都可調用，冪等）。"""
    t = now()
    return conn.execute(update(MS).where(MS.status == "pending", MS.created_at < t - timedelta(days=PENDING_DAYS))
                        .values(status="expired", ended_at=t, ended_by="expire")).rowcount


def _count(conn: Connection, *conds) -> int:
    return conn.execute(select(func.count()).select_from(MS).where(*conds)).scalar_one()


def success_count(conn: Connection, mentor_id: int) -> int:
    """幫扶成功數（給 M8-10 身份展示用）。"""
    return _count(conn, MS.mentor_id == mentor_id, MS.status == "succeeded")


def _get(conn: Connection, mid: int, user_id: int | None, lock: bool = False):
    """取幫扶記錄：不是當事人一律 404。"""
    if user_id is None:
        raise CommunityError(401, "login", "请先登录")
    q = select(MS).where(MS.id == mid)
    if lock:
        q = q.with_for_update()
    m = conn.execute(q).mappings().first()
    if not m or user_id not in (m["mentor_id"], m["mentee_id"]):
        raise CommunityError(404, "no_mentorship", "帮扶记录不存在")
    return m


def _out(conn: Connection, m, user_id: int, names: dict | None = None) -> dict:
    names = names if names is not None else _skill_names(conn, [m["skill_code"]])
    role = "mentor" if m["mentor_id"] == user_id else "mentee"
    out = {"id": m["id"], "role": role, "role_name": "我帮扶对方" if role == "mentor" else "对方帮扶我",
           "skill_code": m["skill_code"], "skill_name": names.get(m["skill_code"], m["skill_code"]),
           "status": m["status"], "status_name": STATUS_NAME.get(m["status"], m["status"]), "note": m["note"],
           "other_gone": (m["mentee_id"] if role == "mentor" else m["mentor_id"]) is None,
           "created_at": m["created_at"].isoformat(),
           "accepted_at": m["accepted_at"].isoformat() if m["accepted_at"] else None,
           "ended_at": m["ended_at"].isoformat() if m["ended_at"] else None}
    if role == "mentor" and m["mentee_id"] is not None:  # 幫扶者看得到對方在該技能的進度（申請即同意）
        from .progress import STAGE_NAME
        out["mentee_stage_name"] = STAGE_NAME.get(_stage(conn, m["mentee_id"], m["skill_code"]), "")
    return out


# ---------------- 帮扶码 ----------------

def _unique_code(conn: Connection) -> str:
    for _ in range(20):
        c = new_code()
        if not conn.execute(select(MentorCode.user_id).where(MentorCode.code == c)).first():
            return c
    raise RuntimeError("帮扶码生成失敗")


def my_code(conn: Connection, user_id: int, reset: bool = False) -> str | None:
    """我的帮扶码：有可幫扶技能時才生成（首次取用時建立）；reset 重置（舊碼即失效）。無可幫扶技能返回 None。"""
    if not verified_skills(conn, user_id):
        if reset:
            raise CommunityError(403, "not_mentor", "某项技能到「平台验证」后才能帮扶别人")
        return None
    cur = conn.execute(select(MentorCode.code).where(MentorCode.user_id == user_id)).scalar()
    if cur and not reset:
        return cur
    c = _unique_code(conn)
    if cur:
        conn.execute(update(MentorCode).where(MentorCode.user_id == user_id).values(code=c, created_at=now()))
    else:
        conn.execute(MentorCode.__table__.insert().values(user_id=user_id, code=c))
    return c


def _mentor_by_code(conn: Connection, code: str) -> int:
    uid = conn.execute(select(MentorCode.user_id).where(MentorCode.code == norm_code(code))).scalar()
    if uid is None or not verified_skills(conn, uid):
        raise CommunityError(404, "bad_code", "帮扶码无效")
    return uid


def preview(conn: Connection, user_id: int, code: str) -> dict:
    """憑帮扶码預覽：可申請的技能（對方已驗證、我未到平台驗證）、對方幫扶成功數、是否已滿。不透露身份。"""
    mentor = _mentor_by_code(conn, code)
    if mentor == user_id:
        raise CommunityError(400, "self", "不能申请自己帮扶")
    mine = set(verified_skills(conn, user_id))
    codes = [c for c in verified_skills(conn, mentor) if c not in mine]
    names = _skill_names(conn, codes)
    return {"skills": [{"code": c, "name": names.get(c, c)} for c in codes],
            "success_count": success_count(conn, mentor),
            "full": _count(conn, MS.mentor_id == mentor, MS.status == "active") >= MAX_ACTIVE_PER_MENTOR}


# ---------------- 申請、處理、結束 ----------------

def apply(conn: Connection, user_id: int, code: str, skill_code: str, note: str = "") -> dict:
    """被幫扶者憑帮扶码申請某技能的幫扶。"""
    note = (note or "").strip()
    if len(note) > NOTE_MAX:
        raise CommunityError(400, "bad_note", f"说明最多 {NOTE_MAX} 字")
    flags = ad_flags(note)
    if flags:
        raise CommunityError(400, "ad_text", "内容含引流或联系方式（" + "、".join(flags) + "），请删掉后再提交")
    mentor = _mentor_by_code(conn, code)
    if mentor == user_id:
        raise CommunityError(400, "self", "不能申请自己帮扶")
    if _stage(conn, mentor, skill_code) not in VERIFIED:
        raise CommunityError(400, "bad_skill", "对方这项技能还不能帮扶")
    if _stage(conn, user_id, skill_code) in VERIFIED:
        raise CommunityError(400, "already_verified", "你这项技能已到平台验证，不需要帮扶")
    for uid in sorted((user_id, mentor)):  # 固定順序加鎖，防死鎖
        _lock_user(conn, uid)
    expire_pending(conn)
    if _count(conn, MS.mentee_id == user_id, MS.skill_code == skill_code, MS.status.in_(OPEN)):
        raise CommunityError(409, "dup", "这项技能你已有待处理或进行中的帮扶")
    if _count(conn, MS.mentor_id == mentor, MS.status == "active") >= MAX_ACTIVE_PER_MENTOR:
        raise CommunityError(409, "mentor_full", f"对方已在帮扶 {MAX_ACTIVE_PER_MENTOR} 人，暂时不能申请")
    if _count(conn, MS.mentor_id == mentor, MS.status == "pending") >= MAX_PENDING_PER_MENTOR:
        raise CommunityError(409, "mentor_busy", "对方待处理的申请太多，请稍后再试")
    mid = conn.execute(MS.__table__.insert().values(mentor_id=mentor, mentee_id=user_id, skill_code=skill_code,
                                                    note=note).returning(MS.id)).scalar_one()
    return get(conn, user_id, mid)


def _need(m, user_id: int, role: str, status: str) -> None:
    if (m["mentor_id"] if role == "mentor" else m["mentee_id"]) != user_id:
        raise CommunityError(403, "not_allowed", "无权操作")
    if m["status"] != status:
        raise CommunityError(409, "bad_status", f"当前状态为「{STATUS_NAME.get(m['status'], m['status'])}」，不能操作")


def accept(conn: Connection, user_id: int, mid: int) -> dict:
    """幫扶者接受申請（進行中上限 3；被幫扶者已到平台驗證則不能接受）。"""
    _lock_user(conn, user_id)
    expire_pending(conn)
    m = _get(conn, mid, user_id, lock=True)
    _need(m, user_id, "mentor", "pending")
    if m["mentee_id"] is None:
        raise CommunityError(409, "gone", "对方已注销")
    if _stage(conn, m["mentee_id"], m["skill_code"]) in VERIFIED:
        raise CommunityError(409, "already_verified", "对方这项技能已到平台验证")
    if _stage(conn, user_id, m["skill_code"]) not in VERIFIED:
        raise CommunityError(403, "not_mentor", "你这项技能还不能帮扶")
    if _count(conn, MS.mentor_id == user_id, MS.status == "active") >= MAX_ACTIVE_PER_MENTOR:
        raise CommunityError(409, "mentor_full", f"你已在帮扶 {MAX_ACTIVE_PER_MENTOR} 人，先结束一段再接受")
    conn.execute(update(MS).where(MS.id == mid).values(status="active", accepted_at=now()))
    return get(conn, user_id, mid)


def decline(conn: Connection, user_id: int, mid: int) -> dict:
    """幫扶者拒絕申請。"""
    m = _get(conn, mid, user_id, lock=True)
    _need(m, user_id, "mentor", "pending")
    conn.execute(update(MS).where(MS.id == mid).values(status="declined", ended_at=now(), ended_by="mentor"))
    return get(conn, user_id, mid)


def cancel(conn: Connection, user_id: int, mid: int) -> dict:
    """被幫扶者撤回待處理的申請。"""
    m = _get(conn, mid, user_id, lock=True)
    _need(m, user_id, "mentee", "pending")
    conn.execute(update(MS).where(MS.id == mid).values(status="cancelled", ended_at=now(), ended_by="mentee"))
    return get(conn, user_id, mid)


def end(conn: Connection, user_id: int, mid: int) -> dict:
    """任一方結束進行中的幫扶（不計成功，不再能留言）。"""
    m = _get(conn, mid, user_id, lock=True)
    if m["status"] != "active":
        raise CommunityError(409, "bad_status", "只有帮扶中的记录可以结束")
    by = "mentor" if m["mentor_id"] == user_id else "mentee"
    conn.execute(update(MS).where(MS.id == mid).values(status="ended", ended_at=now(), ended_by=by))
    return get(conn, user_id, mid)


# ---------------- 幫扶成功 ----------------

def on_verified(conn: Connection, mentee_id: int, skill_code: str) -> int:
    """被幫扶者該技能升到平台驗證時調用：進行中的幫扶記為成功、自動結束，幫扶者記積分；返回成功段數（冪等）。"""
    rows = conn.execute(select(MS.id, MS.mentor_id).where(
        MS.mentee_id == mentee_id, MS.skill_code == skill_code, MS.status == "active").with_for_update()).all()
    t = now()
    for r in rows:
        conn.execute(update(MS).where(MS.id == r.id).values(status="succeeded", ended_at=t, ended_by="success"))
        ref = f"mentorship:{r.id}"
        if r.mentor_id is not None and not conn.execute(select(PointsLedger.id).where(
                PointsLedger.kind == SUCCESS_KIND, PointsLedger.ref == ref)).first():
            conn.execute(PointsLedger.__table__.insert().values(
                user_id=r.mentor_id, delta=SUCCESS_POINTS, kind=SUCCESS_KIND, ref=ref, actor_id=mentee_id))
    return len(rows)


# ---------------- 留言 ----------------

def _messages(conn: Connection, mid: int, user_id: int) -> list[dict]:
    rows = conn.execute(select(MM.id, MM.sender_id, MM.body, MM.created_at).where(MM.mentorship_id == mid)
                        .order_by(MM.created_at, MM.id)).all()
    return [{"id": r.id, "mine": r.sender_id == user_id, "body": r.body, "at": r.created_at.isoformat()} for r in rows]


def send(conn: Connection, user_id: int, mid: int, body: str) -> dict:
    """幫扶中雙方互相留言（本機引流攔截、每天上限）。"""
    body = (body or "").strip()
    if not 1 <= len(body) <= MSG_MAX:
        raise CommunityError(400, "bad_body", f"留言需 1–{MSG_MAX} 字")
    flags = ad_flags(body)
    if flags:
        raise CommunityError(400, "ad_text", "内容含引流或联系方式（" + "、".join(flags) + "），请删掉后再发送")
    m = _get(conn, mid, user_id)
    if m["status"] != "active":
        raise CommunityError(409, "bad_status", "只有帮扶中可以留言")
    _lock_user(conn, user_id)
    t = now()
    n = conn.execute(select(func.count()).select_from(MM).where(
        MM.sender_id == user_id, MM.created_at >= t - timedelta(days=1))).scalar_one()
    if n >= MSG_DAILY:
        raise CommunityError(429, "too_many", f"每天最多发 {MSG_DAILY} 条留言")
    conn.execute(MM.__table__.insert().values(mentorship_id=mid, sender_id=user_id, body=body))
    return {"messages": _messages(conn, mid, user_id)}


# ---------------- 查看 ----------------

def get(conn: Connection, user_id: int, mid: int) -> dict:
    """幫扶詳情（只當事人）：含雙方留言。"""
    m = _get(conn, mid, user_id)
    out = _out(conn, m, user_id)
    out["messages"] = _messages(conn, mid, user_id)
    return out


def unlock(conn: Connection, user_id: int) -> dict | None:
    """M21：還沒有帮扶码時，離「平台验证」最近的一項技能和做到第幾步；一項都沒過時返回 step 0。已解鎖返回 None。"""
    if verified_skills(conn, user_id):
        return None
    U = UserSkillStatus
    rows = conn.execute(select(U.skill_code, U.stage, Skill.name).join(Skill, Skill.code == U.skill_code)
                        .where(U.user_id == user_id, U.stage.in_(("passed_1", "platform_initial")))
                        .order_by((U.stage == "platform_initial").desc(), U.passed_count.desc(), U.updated_at.desc(), U.skill_code).limit(1)).first()
    if not rows:
        return {"step": 0, "code": "", "name": ""}
    return {"step": 2 if rows.stage == "platform_initial" else 1, "code": rows.skill_code, "name": rows.name}


def mine(conn: Connection, user_id: int) -> dict:
    """我的幫扶頁：我的帮扶码（有可幫扶技能時）、我幫扶的、幫扶我的、成功數、上限。"""
    expire_pending(conn)
    rows = conn.execute(select(MS).where(or_(MS.mentor_id == user_id, MS.mentee_id == user_id))
                        .order_by(MS.created_at.desc(), MS.id.desc()).limit(100)).mappings().all()
    names = _skill_names(conn, sorted({r["skill_code"] for r in rows} | set(verified_skills(conn, user_id))))
    items = [_out(conn, r, user_id, names) for r in rows]
    vs = verified_skills(conn, user_id)
    return {"code": my_code(conn, user_id), "mentor_skills": [{"code": c, "name": names.get(c, c)} for c in vs],
            "as_mentor": [i for i in items if i["role"] == "mentor"],
            "as_mentee": [i for i in items if i["role"] == "mentee"],
            "success_count": success_count(conn, user_id), "unlock": unlock(conn, user_id),
            "limits": {"max_active": MAX_ACTIVE_PER_MENTOR, "pending_days": PENDING_DAYS, "note_max": NOTE_MAX,
                       "msg_max": MSG_MAX, "success_points": SUCCESS_POINTS}}


# ---------------- 派單避嫌、注銷 ----------------

def mentored(conn: Connection, a: int, b: int) -> bool:
    """兩人之間是否有過被接受的幫扶（任一方向、含已結束），供派單 relation_blocked 使用。"""
    if a == b:
        return False
    return _count(conn, MS.accepted_at.is_not(None), or_(and_(MS.mentor_id == a, MS.mentee_id == b),
                                                          and_(MS.mentor_id == b, MS.mentee_id == a))) > 0


def on_account_delete(conn: Connection, user_id: int) -> dict:
    """帳號注銷前調用：待處理／進行中的按結束處理，刪掉相關幫扶的全部留言；記錄隨外鍵置空保留。"""
    t = now()
    mine_q = or_(MS.mentor_id == user_id, MS.mentee_id == user_id)
    ended = conn.execute(update(MS).where(mine_q, MS.status.in_(OPEN))
                         .values(status="ended", ended_at=t, ended_by="account")).rowcount
    ids = select(MS.id).where(mine_q).scalar_subquery()
    msgs = conn.execute(delete(MM).where(MM.mentorship_id.in_(ids))).rowcount
    conn.execute(delete(MentorCode).where(MentorCode.user_id == user_id))
    return {"mentorships_ended": ended, "mentor_messages": msgs}


def run() -> None:
    """命令行：把過期的待處理申請標為已過期（cron 用）。"""
    from .db import get_engine
    with get_engine().begin() as c:
        print(f"expired={expire_pending(c)}")


if __name__ == "__main__":
    run()
