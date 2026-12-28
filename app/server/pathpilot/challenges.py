# 用途：M8-6 每月挑戰後端（2026-12-02）：PRD 4.7 F-COM「每月挑戰：真實簡報，作品可同時作為一次正式作品驗證」、
#       F-PTS「積分來源：……每月挑戰」。
#   - 管理員：選一道已審核的作品題（kind=work、qtype=work_brief，簡報即「真實簡報」）＋標題、說明、開始和截止時間 → 草稿；
#     發佈後用戶可見；可取消（已參加的作答不受影響）。挑戰用的題不進普通測試抽題（attempts.candidate_questions 排除）。
#   - 用戶：挑戰進行中可「參加」＝為該題開一次作品驗證（test_attempts，kind=work），之後上傳、交卷、AI 預檢、
#     人工／同行評審全走現有作品題流程；評審通過即正式作品驗證通過（進技能卡）。
#   - 積分：交卷（非超時作廢）記參與分 JOIN_POINTS；評審通過再記 PASS_POINTS；按淨額對齊（申訴改判自動補記或撤銷）。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 參加算 1 次正式測試：受每週 2 道、每天 3 道、免費 6 道、未通過隔 24 小時同樣限制，也計入次數；
#   - 作答截止＝開題＋作品題時限（48 小時），但不晚於挑戰截止時間；截止前沒交卷按超時作廢、不記積分；
#   - 同時只能有一道作品題作答中；該技能有作答中的題、或有作答中的微驗證時不能參加；
#   - 做過該題的人不能參加；已被普通測試用過的題不能用作挑戰（防簡報外洩）；每題只能用於一個挑戰；
#   - 參與分 5、通過分 20（與幫扶成功相同）；挑戰被取消後已交卷的照常記分；
#   - 挑戰說明 ≤400 字、標題 4–40 字；開始到截止 1–45 天；只顯示人數，不公開參加者身份和作品。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection

from . import attempts as att
from . import points, quota, uploads
from .community import CommunityError
from .models import (ChallengeEntry, MonthlyChallenge, PointsLedger, Question, QuestionTemplate, Skill,
                     TestAttempt)

TITLE_MIN, TITLE_MAX = 4, 40
INTRO_MAX = 400
MIN_DAYS, MAX_DAYS = 1, 45
JOIN_POINTS, PASS_POINTS = 5, 20
JOIN_KIND, PASS_KIND = "challenge_join", "challenge_pass"
PHASE_NAME = {"upcoming": "未开始", "open": "进行中", "ended": "已截止", "cancelled": "已取消", "draft": "草稿"}
LIST_LIMIT = 24
LOCK_KEY = 63_000_000

MC, CE, A = MonthlyChallenge, ChallengeEntry, TestAttempt


def now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if v else None


def _err(status: int, code: str, msg: str) -> CommunityError:
    return CommunityError(status, code, msg)


def phase(ch: dict, t: datetime | None = None) -> str:
    """挑戰階段：draft／cancelled／upcoming／open／ended。"""
    if ch["status"] != "published":
        return ch["status"]
    t = t or now()
    if t < ch["starts_at"]:
        return "upcoming"
    return "open" if t < ch["ends_at"] else "ended"


def entry_state(a: dict | None) -> str:
    """參加者作答狀態：none 未參加／active 作答中／expired 超時作廢／pending 等待評審／passed 通過／failed 未通過。"""
    if not a:
        return "none"
    if a["status"] == "active":
        return "active"
    if a["status"] == "expired":
        return "expired"
    if a["passed"] is True:
        return "passed"
    return "failed" if a["passed"] is False else "pending"


STATE_NAME = {"none": "未参加", "active": "作答中", "expired": "超时未交卷", "pending": "已交卷，等待评审",
              "passed": "评审通过", "failed": "评审未通过"}


def used_question_ids():
    """挑戰佔用的題目 id 子查詢（普通測試抽題排除）。"""
    return select(MC.question_id)


# ---------------- 管理員 ----------------

def _validate(conn: Connection, body: dict) -> dict:
    title = (body.get("title") or "").strip()
    intro = (body.get("intro") or "").strip()
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        raise _err(400, "title", f"标题 {TITLE_MIN}–{TITLE_MAX} 字")
    if len(intro) > INTRO_MAX:
        raise _err(400, "intro", f"说明最多 {INTRO_MAX} 字")
    try:
        s, e = (datetime.fromisoformat(str(body.get(k))) for k in ("starts_at", "ends_at"))
    except ValueError:
        raise _err(400, "time", "开始、截止时间格式不对（ISO 8601，带时区）")
    if s.tzinfo is None or e.tzinfo is None:
        raise _err(400, "time", "开始、截止时间须带时区")
    if not timedelta(days=MIN_DAYS) <= e - s <= timedelta(days=MAX_DAYS):
        raise _err(400, "time", f"开始到截止须 {MIN_DAYS}–{MAX_DAYS} 天")
    if e <= now():
        raise _err(400, "time", "截止时间已过")
    qid = int(body.get("question_id") or 0)
    q = conn.execute(select(Question.skill_code, Question.kind, Question.qtype, Question.status, QuestionTemplate.active)
                     .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                     .where(Question.id == qid)).first()
    if q is None:
        raise _err(404, "question", "题目不存在")
    if q.kind != "work" or q.qtype != "work_brief" or q.status != "approved" or not q.active:
        raise _err(400, "question", "只能用已审核通过的作品题（真实简报）")
    if conn.execute(select(func.count()).select_from(MC).where(MC.question_id == qid)).scalar_one():
        raise _err(409, "question", "这道题已用于其他挑战")
    if conn.execute(select(func.count()).select_from(A).where(A.question_id == qid)).scalar_one():
        raise _err(409, "question", "这道题已有人做过，不能用作挑战（简报可能已外泄）")
    return {"title": title, "intro": intro, "skill_code": q.skill_code, "question_id": qid, "starts_at": s, "ends_at": e}


def admin_create(conn: Connection, body: dict, actor: str) -> dict:
    """新建挑戰（草稿）。"""
    v = _validate(conn, body)
    cid = conn.execute(MC.__table__.insert().values(**v, status="draft", created_by=actor[:40])
                       .returning(MC.id)).scalar_one()
    return admin_get(conn, cid)


def _load(conn: Connection, cid: int, lock: bool = False) -> dict:
    q = select(MC.__table__).where(MC.id == cid)
    r = conn.execute(q.with_for_update() if lock else q).mappings().first()
    if r is None:
        raise _err(404, "not_found", "挑战不存在")
    return dict(r)


def _counts(conn: Connection, cid: int) -> dict:
    rows = conn.execute(select(A.status, A.passed).select_from(CE).join(A, A.id == CE.attempt_id)
                        .where(CE.challenge_id == cid)).all()
    return {"joined": len(rows), "submitted": sum(1 for r in rows if r.status == "submitted"),
            "passed": sum(1 for r in rows if r.passed is True)}


def admin_get(conn: Connection, cid: int) -> dict:
    """後台看一個挑戰（含題號、人數）。"""
    ch = _load(conn, cid)
    return {**_base(conn, ch), "question_id": ch["question_id"], "status": ch["status"],
            "created_by": ch["created_by"], "counts": _counts(conn, cid)}


def admin_list(conn: Connection) -> dict:
    """後台列全部挑戰（新的在前）。"""
    ids = conn.execute(select(MC.id).order_by(MC.id.desc()).limit(100)).scalars()
    return {"items": [admin_get(conn, i) for i in ids]}


def admin_set(conn: Connection, cid: int, action: str) -> dict:
    """發佈（草稿→已發佈）或取消（草稿／已發佈→已取消）。"""
    ch = _load(conn, cid, lock=True)
    if action == "publish":
        if ch["status"] != "draft":
            raise _err(409, "state", "只有草稿可以发布")
        if ch["ends_at"] <= now():
            raise _err(409, "state", "截止时间已过，不能发布")
        new = "published"
    elif action == "cancel":
        if ch["status"] == "cancelled":
            raise _err(409, "state", "挑战已取消")
        new = "cancelled"
    else:
        raise _err(404, "action", "未知操作")
    conn.execute(MC.__table__.update().where(MC.id == cid).values(status=new))
    return admin_get(conn, cid)


# ---------------- 用戶 ----------------

def _base(conn: Connection, ch: dict, t: datetime | None = None) -> dict:
    name = conn.execute(select(Skill.name).where(Skill.code == ch["skill_code"])).scalar() or ch["skill_code"]
    ph = phase(ch, t)
    return {"id": ch["id"], "title": ch["title"], "intro": ch["intro"], "skill_code": ch["skill_code"],
            "skill_name": name, "starts_at": _iso(ch["starts_at"]), "ends_at": _iso(ch["ends_at"]),
            "phase": ph, "phase_name": PHASE_NAME[ph], "join_points": JOIN_POINTS, "pass_points": PASS_POINTS}


def _my_attempt(conn: Connection, user_id: int | None, cid: int) -> dict | None:
    if not user_id:
        return None
    r = conn.execute(select(A.id, A.status, A.passed, A.deadline_at).select_from(CE).join(A, A.id == CE.attempt_id)
                     .where(CE.challenge_id == cid, CE.user_id == user_id)).mappings().first()
    return dict(r) if r else None


def _view(conn: Connection, ch: dict, user_id: int | None, detail: bool = False) -> dict:
    out = _base(conn, ch)
    a = _my_attempt(conn, user_id, ch["id"])
    st = entry_state(a)
    c = _counts(conn, ch["id"])
    out |= {"participants": c["joined"], "passed_count": c["passed"],
            "mine": {"state": st, "state_name": STATE_NAME[st], "attempt_id": a["id"] if a else None,
                     "deadline_at": _iso(a["deadline_at"]) if a else None}}
    if detail and out["phase"] in ("open", "ended"):  # 簡報開始後才公開（未開始不提前外泄）
        content = conn.execute(select(Question.content).where(Question.id == ch["question_id"])).scalar() or {}
        content = uploads.brief_content(ch["skill_code"], content)
        b = content.get("brief") or {}
        out["brief"] = {"stem": content.get("stem", ""),
                        **{k: b.get(k) for k in ("brand", "audience", "goal", "must_have", "must_not")},
                        "deliverables": [{k: d.get(k) for k in ("name", "media", "spec")}
                                         for d in content.get("deliverables") or []],
                        "process_required": list(content.get("process_required") or [])}
    return out


def _visible(conn: Connection, cid: int) -> dict:
    ch = _load(conn, cid)
    if ch["status"] != "published":
        raise _err(404, "not_found", "挑战不存在")
    return ch


def list_public(conn: Connection, user_id: int | None) -> dict:
    """已發佈的挑戰（進行中、未開始在前，再按截止時間新到舊）；登錄時附自己的參加狀態。"""
    if user_id:
        sync_awards(conn, user_id=user_id)
    rows = [dict(r) for r in conn.execute(select(MC.__table__).where(MC.status == "published")
                                          .order_by(MC.ends_at.desc()).limit(LIST_LIMIT)).mappings()]
    order = {"open": 0, "upcoming": 1, "ended": 2}
    rows.sort(key=lambda r: order[phase(r)])
    return {"items": [_view(conn, r, user_id) for r in rows]}


def get(conn: Connection, user_id: int | None, cid: int) -> dict:
    """挑戰詳情（開始後含簡報）。"""
    if user_id:
        sync_awards(conn, user_id=user_id)
    return {"challenge": _view(conn, _visible(conn, cid), user_id, detail=True)}


def join(conn: Connection, user_id: int, cid: int) -> dict:
    """參加挑戰＝為該題開一次作品驗證；已參加則原樣返回。"""
    quota.lock(conn, user_id)  # 與開題、兌換同一把用戶鎖
    ch = _visible(conn, cid)
    if conn.execute(select(CE.id).where(CE.challenge_id == cid, CE.user_id == user_id)).first():
        return get(conn, user_id, cid)
    t = now()
    if phase(ch, t) != "open":
        raise _err(409, "phase", "挑战未开始或已截止")
    if conn.execute(select(func.count()).select_from(A).where(A.user_id == user_id,
                                                              A.question_id == ch["question_id"])).scalar_one():
        raise _err(409, "done", "你已做过这道题，不能参加本次挑战")
    att.expire_stale(conn, user_id)
    for a in conn.execute(select(A.skill_code, A.kind).where(A.user_id == user_id, A.status == "active")).all():
        if a.skill_code == ch["skill_code"]:
            raise _err(409, "busy", "这项技能有作答中的题，请先完成再参加挑战")
        raise _err(409, "busy", f"你有一道 {a.skill_code} 的{'作品' if a.kind == 'work' else ''}题还在作答中，请先完成")
    st = quota.status(conn, user_id, ch["skill_code"], t)
    if not st["allowed"]:
        raise _err(429, "quota", st["reason"] or "暂时不能测试这项技能")
    tl = conn.execute(select(QuestionTemplate.time_limit_sec).join(Question, Question.template_code == QuestionTemplate.code)
                      .where(Question.id == ch["question_id"])).scalar_one()
    deadline = min(t + timedelta(seconds=tl), ch["ends_at"])
    aid = conn.execute(A.__table__.insert().values(
        user_id=user_id, question_id=ch["question_id"], skill_code=ch["skill_code"], kind="work", qtype="work_brief",
        status="active", time_limit_sec=int((deadline - t).total_seconds()), started_at=t, deadline_at=deadline,
        n_items=0, current_item=1, answers={}).returning(A.id)).scalar_one()
    conn.execute(CE.__table__.insert().values(challenge_id=cid, user_id=user_id, attempt_id=aid))
    return get(conn, user_id, cid)


# ---------------- 積分 ----------------

def sync_awards(conn: Connection, user_id: int | None = None, challenge_id: int | None = None) -> int:
    """按作答當前狀態對齊挑戰積分（交卷記參與分、通過記通過分；改判按淨額補記或撤銷）；返回寫入條數。"""
    q = (select(CE.challenge_id, CE.user_id, A.status, A.passed).select_from(CE).join(A, A.id == CE.attempt_id)
         .where(A.status != "active"))
    if user_id is not None:
        q = q.where(CE.user_id == user_id)
    if challenge_id is not None:
        q = q.where(CE.challenge_id == challenge_id)
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_KEY})  # 防併發重複記分
    n = 0
    for r in conn.execute(q).all():
        ref = f"challenge:{r.challenge_id}"
        submitted = r.status == "submitted"
        for kind, want in ((JOIN_KIND, JOIN_POINTS if submitted else 0),
                           (PASS_KIND, PASS_POINTS if submitted and r.passed is True else 0)):
            delta = want - points.net(conn, r.user_id, kind, ref, None)
            if delta:
                conn.execute(PointsLedger.__table__.insert().values(
                    user_id=r.user_id, delta=delta, kind=kind, ref=ref, actor_id=None))
                n += 1
    return n
