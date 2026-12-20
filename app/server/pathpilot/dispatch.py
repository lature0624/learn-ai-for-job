# 用途：M6-3 同行評審派單（2026-12-02，PRD F-REV-3／4／6）。
#       ① 派單：作品題交卷進入「等待評審」後，若該技能有足夠（PEER_N＝3）可派的評審員，就派 3 人；不足則不派，
#          仍由後台管理員評審（沿用 M4-6），之後每次巡檢（sweep）再試。
#       ② 可派＝reviewers.is_active（已校準可接單）、不是考生本人、手上未完成的單 < MAX_OPEN、
#          與考生不構成互評（考生曾被派過該評審員的作品即避開）、沒有其他利益關係（同組／幫扶／邀請／機構，M8 才有數據，先留鉤子）。
#          多人可派時優先手上單少的，同樣少的隨機。
#       ③ 匿名雙盲：評審員任務列表不含考生信息；考生結果不含評審員身份（attempts._public_result 不下發）；任務列表也不區分標準作品。
#       ④ 時限：每單 ASSIGN_HOURS（24）小時；超時或評審員失去接單資格→回收並補派 1 人（不再派給已派過的人）；補不到就少於 3 人，
#          管理員仍可在後台評審。答卷已出結論（含管理員評審）或不再等待評審→未完成的單取消。
#       ⑤ 標準作品（F-REV-6）：評審員在某技能每接 STD_EVERY（10）單真實作品，混入 1 份 M6-2 的校準作品（不派本人作品、
#          不派他做過的校準考核作品和已派過的），標準答案在派單時快照，供 M6-5 算質量分。
#       口徑（24 小時、最多 5 單、互評按「考生評過誰就不派誰」、不足 3 人不派）為最保守做法，已記待確認。
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from . import reviewers
from .models import CalibrationExam, CalibrationWork, ReviewAssignment, ReviewerGrant, Skill, TestAttempt

PEER_N = 3          # 每份作品評審人數（F-REV-4）
ASSIGN_HOURS = 24   # 每單時限
MAX_OPEN = 5        # 每位評審員同時未完成的單上限（含標準作品）
STD_EVERY = 10      # 每 10 單真實作品混入 1 份標準作品（F-REV-6）
OPEN = "assigned"
STATUS_NAME = {"assigned": "待评", "submitted": "已交", "expired": "超时回收", "recalled": "资格变更回收",
               "cancelled": "已取消"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


A = ReviewAssignment


# ---------------- 純函數 ----------------

def pick(candidates: list[int], load: dict[int, int], n: int, rng: random.Random | None = None) -> list[int]:
    """從候選中挑 n 人：先按手上未完成單數升序，同數隨機。"""
    c = list(candidates)
    (rng or random).shuffle(c)
    c.sort(key=lambda u: load.get(u, 0))
    return c[:n]


def need_std(real_count: int) -> bool:
    """接到第 real_count 單真實作品後是否該混入標準作品。"""
    return real_count > 0 and real_count % STD_EVERY == 0


# ---------------- 關係與候選 ----------------

def _owner(conn: Connection, aid: int) -> int:
    return conn.execute(select(TestAttempt.user_id).where(TestAttempt.id == aid)).scalar_one()


def reviewed_pairs(conn: Connection, owner_id: int) -> set[int]:
    """互評避開：owner 曾被派過誰的作品，這些人就不再派 owner 的作品（否則成互評對）。
    單向重複評同一人不算互評，不避開（否則小技能很快無人可派）。"""
    return set(conn.execute(select(TestAttempt.user_id).join(A, A.attempt_id == TestAttempt.id)
                            .where(A.user_id == owner_id, A.kind == "real")).scalars())


def relation_blocked(conn: Connection, owner_id: int, reviewer_id: int) -> bool:
    """同組／幫扶／同一邀請關係／同一機構（F-REV-3）。已接入「曾經同組」（M8-4）、「幫扶過」（M8-5）；其他接入時只改這裡。"""
    from . import groups, mentoring  # 延遲導入
    return groups.shared_group(conn, owner_id, reviewer_id) or mentoring.mentored(conn, owner_id, reviewer_id)


def open_load(conn: Connection, user_ids: list[int]) -> dict[int, int]:
    """各評審員手上未完成的單數。"""
    if not user_ids:
        return {}
    rows = conn.execute(select(A.user_id, func.count()).where(A.user_id.in_(user_ids), A.status == OPEN)
                        .group_by(A.user_id)).all()
    return {u: n for u, n in rows}


def candidates(conn: Connection, aid: int, skill_code: str) -> list[int]:
    """這份答卷當前可派的評審員（已排除本人、已派過、互評、利益關係、手上單滿、不可接單的）。"""
    owner = _owner(conn, aid)
    granted = list(conn.execute(select(ReviewerGrant.user_id).where(ReviewerGrant.skill_code == skill_code,
                                                                    ReviewerGrant.status == "active")).scalars())
    had = set(conn.execute(select(A.user_id).where(A.attempt_id == aid)).scalars())
    pairs = reviewed_pairs(conn, owner)
    load = open_load(conn, granted)
    out = []
    for u in granted:
        if u == owner or u in had or u in pairs or load.get(u, 0) >= MAX_OPEN:
            continue
        if not reviewers.is_active(conn, u, skill_code) or relation_blocked(conn, owner, u):
            continue
        out.append(u)
    return out


# ---------------- 派單 ----------------

def _waiting(a) -> bool:
    res = a["result"] or {}
    return (a["kind"] == "work" and a["status"] == "submitted" and a["passed"] is None
            and bool(res.get("pending_review")))


def _insert(conn: Connection, aid: int, uid: int, skill_code: str, kind: str = "real", std=None) -> int:
    t = _now()
    return conn.execute(A.__table__.insert().values(attempt_id=aid, user_id=uid, skill_code=skill_code, kind=kind,
                                                    std=std, assigned_at=t, due_at=t + timedelta(hours=ASSIGN_HOURS))
                        .returning(A.id)).scalar_one()


def _maybe_std(conn: Connection, uid: int, skill_code: str) -> int | None:
    """評審員接完第 10、20… 單真實作品後混入 1 份標準作品；沒有合適的校準作品就跳過。"""
    n = conn.execute(select(func.count()).select_from(A).where(A.user_id == uid, A.skill_code == skill_code,
                                                                A.kind == "real")).scalar()
    if not need_std(n):
        return None
    seen = set(conn.execute(select(A.attempt_id).where(A.user_id == uid)).scalars())
    for items in conn.execute(select(CalibrationExam.items).where(CalibrationExam.user_id == uid)).scalars():
        seen |= {it.get("attempt_id") for it in items or []}
    pool = conn.execute(select(CalibrationWork.attempt_id, CalibrationWork.std)
                        .join(TestAttempt, TestAttempt.id == CalibrationWork.attempt_id)
                        .where(CalibrationWork.skill_code == skill_code, CalibrationWork.active.is_(True),
                               TestAttempt.user_id != uid)).all()
    pool = [p for p in pool if p.attempt_id not in seen]
    if not pool:
        return None
    p = random.choice(pool)
    return _insert(conn, p.attempt_id, uid, skill_code, "std", p.std)


def _assign(conn: Connection, aid: int, skill_code: str, uids: list[int]) -> list[int]:
    out = []
    for u in uids:
        out.append(_insert(conn, aid, u, skill_code))
        _maybe_std(conn, u, skill_code)
    return out


def try_dispatch(conn: Connection, aid: int) -> dict:
    """首次派單：答卷在等待評審、還沒派過、可派評審員 ≥ PEER_N 才派；返回 {dispatched, n, reason}。"""
    a = conn.execute(select(TestAttempt.__table__).where(TestAttempt.id == aid).with_for_update()).mappings().first()
    if a is None or not _waiting(a):
        return {"dispatched": False, "n": 0, "reason": "not_waiting"}
    if conn.execute(select(func.count()).select_from(A).where(A.attempt_id == aid, A.kind == "real")).scalar():
        return {"dispatched": False, "n": 0, "reason": "already"}
    cand = candidates(conn, aid, a["skill_code"])
    if len(cand) < PEER_N:
        return {"dispatched": False, "n": 0, "reason": "not_enough", "available": len(cand)}
    chosen = pick(cand, open_load(conn, cand), PEER_N)
    _assign(conn, aid, a["skill_code"], chosen)
    return {"dispatched": True, "n": len(chosen), "reason": ""}


def _close(conn: Connection, ids: list[int], status: str) -> None:
    if ids:
        conn.execute(update(A).where(A.id.in_(ids), A.status == OPEN).values(status=status, closed_at=_now()))


def cancel_open(conn: Connection, aid: int) -> int:
    """答卷已出結論：取消該答卷所有未完成的真實作品單和資深評審單（M6-4）；返回取消數。"""
    ids = list(conn.execute(select(A.id).where(A.attempt_id == aid, A.kind.in_(("real", "senior")),
                                               A.status == OPEN)).scalars())
    _close(conn, ids, "cancelled")
    return len(ids)


def _refill(conn: Connection, aid: int, skill_code: str) -> int:
    """回收後補派：補到「未完成＋已交」= PEER_N；返回補派人數。"""
    have = conn.execute(select(func.count()).select_from(A).where(
        A.attempt_id == aid, A.kind == "real", A.status.in_((OPEN, "submitted")))).scalar()
    lack = PEER_N - have
    if lack <= 0:
        return 0
    cand = candidates(conn, aid, skill_code)
    chosen = pick(cand, open_load(conn, cand), lack)
    _assign(conn, aid, skill_code, chosen)
    return len(chosen)


def sweep(conn: Connection) -> dict:
    """巡檢（定時任務每 10 分鐘）：① 取消已出結論答卷的單；② 回收超時單和失去資格評審員的單並補派；
    ③ 未派過的等待評審答卷再試派單；④ 有同行已交的答卷再試出結論（M6-4）。標準作品單超時只回收不補派。返回各項計數。"""
    t = _now()
    st = {"cancelled": 0, "expired": 0, "recalled": 0, "refilled": 0, "dispatched": 0, "concluded": 0}
    rows = conn.execute(select(A.id, A.attempt_id, A.user_id, A.skill_code, A.kind, A.due_at, TestAttempt.status,
                               TestAttempt.passed, TestAttempt.kind.label("akind"), TestAttempt.result)
                        .join(TestAttempt, TestAttempt.id == A.attempt_id).where(A.status == OPEN)).mappings().all()
    touched: dict[int, str] = {}
    for r in rows:
        waiting = r["kind"] == "std" or _waiting({"kind": r["akind"], "status": r["status"], "passed": r["passed"],
                                                   "result": r["result"]})
        if not waiting:
            _close(conn, [r["id"]], "cancelled")
            st["cancelled"] += 1
        elif r["due_at"] < t:
            _close(conn, [r["id"]], "expired")
            st["expired"] += 1
            if r["kind"] == "real":
                touched[r["attempt_id"]] = r["skill_code"]
        elif not reviewers.is_active(conn, r["user_id"], r["skill_code"]):
            _close(conn, [r["id"]], "recalled")
            st["recalled"] += 1
            if r["kind"] == "real":
                touched[r["attempt_id"]] = r["skill_code"]
    for aid, code in touched.items():
        st["refilled"] += _refill(conn, aid, code)
    undispatched = conn.execute(
        select(TestAttempt.id).where(TestAttempt.kind == "work", TestAttempt.status == "submitted",
                                     TestAttempt.passed.is_(None),
                                     TestAttempt.result["pending_review"].as_boolean().is_(True),
                                     ~select(A.id).where(A.attempt_id == TestAttempt.id, A.kind == "real").exists())
        .order_by(TestAttempt.finished_at)).scalars().all()
    for aid in undispatched:
        st["dispatched"] += bool(try_dispatch(conn, aid)["dispatched"])
    from . import peer_review  # M6-4：已有同行交卷的答卷再試出結論（資深單超時重派）
    st["concluded"] = peer_review.sweep(conn)
    from . import points  # M6-7：評審積分全量對齊（冪等，補漏）
    st["review_points"] = points.sync_review_awards(conn)["written"]
    return st


# ---------------- 查詢 ----------------

def my_tasks(conn: Connection, user_id: int) -> dict:
    """評審員的任務列表（匿名：不含考生、不區分標準作品）：待評在前，最近 30 條已結束的在後。"""
    t = _now()
    names = dict(conn.execute(select(Skill.code, Skill.name)).all())
    q = select(A.id, A.skill_code, A.status, A.assigned_at, A.due_at, A.closed_at).where(A.user_id == user_id)
    todo = conn.execute(q.where(A.status == OPEN).order_by(A.due_at)).all()
    done = conn.execute(q.where(A.status != OPEN).order_by(A.id.desc()).limit(30)).all()

    def out(r):
        return {"id": r.id, "skill_code": r.skill_code, "skill_name": names.get(r.skill_code, r.skill_code),
                "status": r.status, "status_name": STATUS_NAME.get(r.status, r.status),
                "assigned_at": _iso(r.assigned_at), "due_at": _iso(r.due_at), "closed_at": _iso(r.closed_at),
                "hours_left": round((r.due_at - t).total_seconds() / 3600, 1) if r.status == OPEN else None}
    return {"todo": [out(r) for r in todo], "done": [out(r) for r in done], "assign_hours": ASSIGN_HOURS,
            "max_open": MAX_OPEN}


def peer_summary(conn: Connection, aids: list[int]) -> dict[int, dict]:
    """後台用：每份答卷的同行派單概況 {aid: {open, submitted, closed}}（只計真實作品單）。"""
    if not aids:
        return {}
    out: dict[int, dict] = {}
    for aid, s, n in conn.execute(select(A.attempt_id, A.status, func.count()).where(
            A.attempt_id.in_(aids), A.kind == "real").group_by(A.attempt_id, A.status)).all():
        d = out.setdefault(aid, {"open": 0, "submitted": 0, "closed": 0})
        d["open" if s == OPEN else "submitted" if s == "submitted" else "closed"] += n
    return out


def admin_list(conn: Connection, attempt_id: int | None = None, status: str | None = None) -> dict:
    """後台派單列表（含評審員手機後 4 位、是否標準作品）。"""
    from .models import User
    q = select(A.__table__, User.phone).join(User, User.id == A.user_id)
    if attempt_id:
        q = q.where(A.attempt_id == attempt_id)
    if status:
        q = q.where(A.status == status)
    items = [{"id": r["id"], "attempt_id": r["attempt_id"], "user_id": r["user_id"],
              "phone_tail": (r["phone"] or "")[-4:], "skill_code": r["skill_code"], "kind": r["kind"],
              "status": r["status"], "status_name": STATUS_NAME.get(r["status"], r["status"]),
              "assigned_at": _iso(r["assigned_at"]), "due_at": _iso(r["due_at"]), "closed_at": _iso(r["closed_at"])}
             for r in conn.execute(q.order_by(A.id.desc()).limit(500)).mappings()]
    return {"items": items, "peer_n": PEER_N, "assign_hours": ASSIGN_HOURS, "max_open": MAX_OPEN, "std_every": STD_EVERY}


if __name__ == "__main__":  # 定時巡檢：python -m pathpilot.dispatch sweep
    import sys

    from .db import get_engine

    if sys.argv[1:] != ["sweep"]:
        sys.exit("用法：python -m pathpilot.dispatch sweep")
    with get_engine().begin() as c:
        r = sweep(c)
        from . import challenges  # M8-6：順帶對齊每月挑戰積分（評審出結果後補記）
        r["challenge_points"] = challenges.sync_awards(c)
    if any(r.values()):
        print(_now().isoformat(), "dispatch sweep", r)
