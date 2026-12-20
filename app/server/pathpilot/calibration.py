# 用途：M6-2 評審員校準考核（2026-12-02，PRD F-REV-1／2）。
#       ① 校準作品（後台）：管理員從「已評審」的作品題答卷中標定，標準答案默認取原評審結果（評分表逐條級別、成品逐項符合、
#          通過結論），也可由管理員改寫；每技能 ≥ CALIB_N（5）份可用作品才可開考；可停用。
#       ② 考核（評審員）：授權狀態為「待校準」才可開考；隨機抽 5 份（不抽本人作品），標準答案在開考時快照；
#          逐份按正式評審同樣的格式作答（評分表每條 1–4 級＋理由、成品逐項符合＋理由、總評），可回改，5 份答完才可交卷。
#       ③ 判定：評分表級別平均絕對偏差 ≤ MAD_MAX（0.75 級）且通過／不通過結論與標準一致 ≥ AGREE_MIN（4/5 份）→ 通過，
#          調用 reviewers.mark_calibrated 轉為可接單；未通過隔 RETRY_DAYS（7）天可重考。
#       ④ 匿名：評審員看不到考生身份、原評審人、AI 預檢；考後只給偏差和一致份數，不公開標準答案（防題庫外泄）。
#       口徑（7 天、不給標準答案、無時限）為最保守做法，已記待確認。
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from . import review, reviewers
from .models import CalibrationExam, CalibrationWork, Question, TestAttempt
from .qbank import audit
from .reviewers import ReviewerError

CALIB_N = 5          # 每次考核份數，也是每技能最少可用校準作品數
MAD_MAX = 0.75       # 評分表級別平均絕對偏差上限
AGREE_MIN = 4        # 通過結論一致的最少份數
RETRY_DAYS = 7       # 未通過後重考間隔


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


# ---------------- 純函數 ----------------

def score(items: list[dict], answers: dict) -> dict:
    """按標準答案快照給考核打分：返回 {mad, agree, passed, per:[{no, dev, agree}]}。answers 鍵為序號字串。"""
    devs, agree, per = [], 0, []
    for i, it in enumerate(items, 1):
        std, ans = it["std"], answers.get(str(i)) or {}
        lv = [c["level"] for c in ans.get("criteria", [])]
        d = [abs(a - b) for a, b in zip(lv, std["criteria"])]
        devs += d
        mine, _ = review.decide(ans.get("criteria", []), ans.get("deliverables", []))
        ok = mine == bool(std["passed"])
        agree += ok
        per.append({"no": i, "dev": round(sum(d) / len(d), 2) if d else None, "agree": ok})
    mad = round(sum(devs) / len(devs), 3) if devs else 99.0
    return {"mad": mad, "agree": agree, "passed": mad <= MAD_MAX and agree >= AGREE_MIN, "per": per}


# ---------------- 校準作品（後台） ----------------

def _std_from(body: dict | None, rev: dict | None, n_rubric: int, n_deliv: int) -> dict:
    """標準答案：body 給了就用 body（逐條級別、成品符合），否則取原評審結果；passed 按評審同口徑重算。"""
    if body and body.get("criteria") is not None:
        crit = body.get("criteria")
        dv = body.get("deliverables") if body.get("deliverables") is not None else [True] * n_deliv
    elif rev:
        crit = [c["level"] for c in rev.get("criteria", [])]
        dv = [d["ok"] for d in rev.get("deliverables", [])]
    else:
        raise ReviewerError(409, "not_reviewed", "该答卷还没有评审结果，请填写标准级别")
    if not isinstance(crit, list) or len(crit) != n_rubric or any(
            not isinstance(x, int) or isinstance(x, bool) or x not in review.LEVELS for x in crit):
        raise ReviewerError(400, "bad_std", f"标准级别需为 {n_rubric} 个 1–4 的整数")
    if not isinstance(dv, list) or len(dv) != n_deliv or any(not isinstance(x, bool) for x in dv):
        raise ReviewerError(400, "bad_std", f"成品需逐项给出是否符合（共 {n_deliv} 项）")
    passed, _ = review.decide([{"name": "", "level": x} for x in crit], [{"no": i, "ok": x} for i, x in enumerate(dv, 1)])
    return {"criteria": crit, "deliverables": dv, "passed": passed}


def _deliv_n(conn: Connection, qid: int) -> int:
    content = conn.execute(select(Question.content).where(Question.id == qid)).scalar_one() or {}
    return len(content.get("deliverables") or [])


def add_work(conn: Connection, attempt_id: int, actor: str, body: dict | None = None, note: str = "", ip: str = "") -> dict:
    """把一份已評審的作品題答卷標定為校準作品（已標定的則更新標準答案並重新啟用）。"""
    a = conn.execute(select(TestAttempt.__table__).where(TestAttempt.id == attempt_id)).mappings().first()
    if not a or a["kind"] != "work":
        raise ReviewerError(404, "no_attempt", "作品题答卷不存在")
    res = a["result"] or {}
    if a["status"] != "submitted" or a["passed"] is None or not res.get("review"):
        raise ReviewerError(409, "not_reviewed", "只能选已评审完的作品")
    rubric = review._rubric(conn, a["skill_code"])
    std = _std_from(body, res.get("review"), len(rubric), _deliv_n(conn, a["question_id"]))
    std["n_rubric"] = len(rubric)
    vals = {"skill_code": a["skill_code"], "std": std, "note": (note or "").strip()[:200], "created_by": actor[:48],
            "active": True}
    w = conn.execute(select(CalibrationWork.id).where(CalibrationWork.attempt_id == attempt_id)).scalar()
    if w:
        conn.execute(update(CalibrationWork).where(CalibrationWork.id == w).values(**vals))
    else:
        w = conn.execute(CalibrationWork.__table__.insert().values(attempt_id=attempt_id, **vals)
                         .returning(CalibrationWork.id)).scalar_one()
    audit(conn, actor, "calib.work", f"a{attempt_id}", {"std": std}, ip)
    return {"id": w, "attempt_id": attempt_id, "skill_code": a["skill_code"], "std": std, "active": True}


def set_work_active(conn: Connection, work_id: int, active: bool, actor: str, ip: str = "") -> dict:
    """停用／啟用校準作品（停用後不再抽取；已開考的按快照評分）。"""
    r = conn.execute(update(CalibrationWork).where(CalibrationWork.id == work_id).values(active=active)
                     .returning(CalibrationWork.attempt_id))
    if r.first() is None:
        raise ReviewerError(404, "no_work", "校准作品不存在")
    audit(conn, actor, "calib.work_" + ("on" if active else "off"), f"w{work_id}", {}, ip)
    return {"id": work_id, "active": active}


def _usable(conn: Connection, skill_code: str, exclude_user: int | None = None) -> list[dict]:
    """可抽取的校準作品：啟用、標準答案條數與當前評分表一致、（可選）不是本人作品。"""
    n = len(review._rubric(conn, skill_code))
    q = (select(CalibrationWork.id, CalibrationWork.attempt_id, CalibrationWork.std, TestAttempt.user_id)
         .join(TestAttempt, TestAttempt.id == CalibrationWork.attempt_id)
         .where(CalibrationWork.skill_code == skill_code, CalibrationWork.active.is_(True)))
    out = []
    for r in conn.execute(q.order_by(CalibrationWork.id)):
        if len(r.std.get("criteria") or []) != n or (exclude_user and r.user_id == exclude_user):
            continue
        out.append({"work_id": r.id, "attempt_id": r.attempt_id, "std": r.std})
    return out


def admin_works(conn: Connection, skill_code: str | None = None) -> dict:
    """後台校準作品列表（含標準答案、是否可用）及各技能可用數。"""
    q = select(CalibrationWork.__table__)
    if skill_code:
        q = q.where(CalibrationWork.skill_code == skill_code)
    items = [{**{k: _iso(v) for k, v in dict(r).items()}} for r in
             conn.execute(q.order_by(CalibrationWork.skill_code, CalibrationWork.id)).mappings()]
    codes = sorted({i["skill_code"] for i in items})
    return {"items": items, "usable": {c: len(_usable(conn, c)) for c in codes}, "need": CALIB_N}


def admin_exams(conn: Connection, skill_code: str | None = None) -> list[dict]:
    """後台考核記錄（最近 200 條）。"""
    q = select(CalibrationExam.__table__)
    if skill_code:
        q = q.where(CalibrationExam.skill_code == skill_code)
    return [{"id": r["id"], "user_id": r["user_id"], "skill_code": r["skill_code"], "status": r["status"],
             "answered": len(r["answers"] or {}), "mad": r["mad"], "agree": r["agree"],
             "started_at": _iso(r["started_at"]), "finished_at": _iso(r["finished_at"])}
            for r in conn.execute(q.order_by(CalibrationExam.id.desc()).limit(200)).mappings()]


# ---------------- 考核（評審員） ----------------

def _active_exam(conn: Connection, user_id: int, skill_code: str, lock: bool = False) -> dict | None:
    q = select(CalibrationExam.__table__).where(CalibrationExam.user_id == user_id, CalibrationExam.skill_code == skill_code,
                                                CalibrationExam.status == "active")
    r = conn.execute(q.with_for_update() if lock else q).mappings().first()
    return dict(r) if r else None


def _last_fail(conn: Connection, user_id: int, skill_code: str) -> datetime | None:
    return conn.execute(select(func.max(CalibrationExam.finished_at)).where(
        CalibrationExam.user_id == user_id, CalibrationExam.skill_code == skill_code,
        CalibrationExam.status == "failed")).scalar()


def _exam_out(e: dict) -> dict:
    return {"id": e["id"], "status": e["status"], "n": len(e["items"]),
            "answered": sorted(int(k) for k in (e["answers"] or {})), "started_at": _iso(e["started_at"])}


def status(conn: Connection, user_id: int, skill_code: str) -> dict:
    """校準狀態：授權狀態、進行中考核、上次結果、能否開考及原因、重考時間。"""
    reviewers._skill(conn, skill_code)
    g = reviewers._grant(conn, user_id, skill_code)
    e = _active_exam(conn, user_id, skill_code)
    last = conn.execute(select(CalibrationExam.__table__).where(
        CalibrationExam.user_id == user_id, CalibrationExam.skill_code == skill_code,
        CalibrationExam.status != "active").order_by(CalibrationExam.id.desc()).limit(1)).mappings().first()
    fail_at = _last_fail(conn, user_id, skill_code)
    retry_at = fail_at + timedelta(days=RETRY_DAYS) if fail_at else None
    pool = len(_usable(conn, skill_code, user_id))
    can, reason = True, ""
    if not g:
        can, reason = False, "请先申请评审资格"
    elif g["status"] != "calibrating":
        can, reason = False, "当前状态：" + reviewers.STATUSES.get(g["status"], g["status"]) + "，无需校准"
    elif e:
        can, reason = True, "有进行中的校准考核"
    elif retry_at and retry_at > _now():
        can, reason = False, "上次未通过，可在 " + retry_at.astimezone(timezone(timedelta(hours=8))).strftime("%m-%d %H:%M") + " 后重考"
    elif pool < CALIB_N:
        can, reason = False, "校准作品还在准备中"
    return {"skill_code": skill_code, "grant": reviewers._grant_out(g), "can_start": can, "reason": reason,
            "exam": _exam_out(e) if e else None, "retry_at": _iso(retry_at) if retry_at and retry_at > _now() else None,
            "last": {"status": last["status"], "mad": last["mad"], "agree": last["agree"],
                     "finished_at": _iso(last["finished_at"])} if last else None,
            "rule": {"n": CALIB_N, "mad_max": MAD_MAX, "agree_min": AGREE_MIN, "retry_days": RETRY_DAYS}}


def start(conn: Connection, user_id: int, skill_code: str, rng: random.Random | None = None) -> dict:
    """開始校準考核（已有進行中的則續做）：隨機抽 CALIB_N 份可用校準作品，快照標準答案。"""
    s = status(conn, user_id, skill_code)
    if s["exam"]:
        return s
    if not s["can_start"]:
        raise ReviewerError(409 if s["grant"] else 403, "cannot_start", s["reason"])
    reviewers._grant(conn, user_id, skill_code, lock=True)  # 串行化同一用戶的開考
    if _active_exam(conn, user_id, skill_code):
        return status(conn, user_id, skill_code)
    picks = (rng or random.SystemRandom()).sample(_usable(conn, skill_code, user_id), CALIB_N)
    conn.execute(CalibrationExam.__table__.insert().values(user_id=user_id, skill_code=skill_code, items=picks, answers={}))
    return status(conn, user_id, skill_code)


def _own_exam(conn: Connection, user_id: int, exam_id: int, lock: bool = False) -> dict:
    q = select(CalibrationExam.__table__).where(CalibrationExam.id == exam_id, CalibrationExam.user_id == user_id)
    r = conn.execute(q.with_for_update() if lock else q).mappings().first()
    if not r:
        raise ReviewerError(404, "no_exam", "校准考核不存在")
    return dict(r)


def work(conn: Connection, user_id: int, exam_id: int, no: int) -> dict:
    """考核第 no 份作品的評審材料（匿名：不含考生、原評審、AI 預檢）及本人已填的答卷。"""
    e = _own_exam(conn, user_id, exam_id)
    if e["status"] != "active":
        raise ReviewerError(409, "exam_done", "该考核已结束")
    if not 1 <= no <= len(e["items"]):
        raise ReviewerError(404, "no_item", "没有这一份")
    it = e["items"][no - 1]
    try:
        d = review.detail(conn, it["attempt_id"])
    except review.ReviewError:
        d = None
    base = {"exam_id": exam_id, "no": no, "n": len(e["items"]), "answer": (e["answers"] or {}).get(str(no))}
    if d is None:  # 原作品已因用戶注銷刪除：仍可按快照作答，但材料不可看
        return {**base, "unavailable": True, "rubric": review._rubric(conn, e["skill_code"]),
                "deliverables": [{"no": i} for i in range(1, len(it["std"]["deliverables"]) + 1)]}
    keep = ("stem", "brief", "deliverables", "process_required", "rubric", "files", "draft", "generations")
    return {**base, "unavailable": False, **{k: d[k] for k in keep}}


def answer(conn: Connection, user_id: int, exam_id: int, no: int, body: dict) -> dict:
    """保存第 no 份的評審答卷（與正式評審同一校驗；交卷前可回改）。"""
    e = _own_exam(conn, user_id, exam_id, lock=True)
    if e["status"] != "active":
        raise ReviewerError(409, "exam_done", "该考核已结束")
    if not 1 <= no <= len(e["items"]):
        raise ReviewerError(404, "no_item", "没有这一份")
    std = e["items"][no - 1]["std"]
    rubric = review._rubric(conn, e["skill_code"])
    if len(rubric) != len(std["criteria"]):
        raise ReviewerError(409, "rubric_changed", "评分表已更新，请联系管理员")
    deliv = [{"no": i, "name": ""} for i in range(1, len(std["deliverables"]) + 1)]
    try:
        crit, dv, summary = review._validate(body, rubric, deliv)
    except review.ReviewError as x:
        raise ReviewerError(400, "bad_answer", x.msg if hasattr(x, "msg") else str(x))
    ans = dict(e["answers"] or {})
    ans[str(no)] = {"criteria": crit, "deliverables": dv, "summary": summary, "at": _now().isoformat()}
    conn.execute(update(CalibrationExam).where(CalibrationExam.id == exam_id).values(answers=ans))
    return {"exam_id": exam_id, "answered": sorted(int(k) for k in ans), "n": len(e["items"])}


def finish(conn: Connection, user_id: int, exam_id: int) -> dict:
    """交卷：5 份都答完才可交；按偏差和結論一致數判定，通過則轉為可接單。返回結果（不含標準答案）。"""
    e = _own_exam(conn, user_id, exam_id, lock=True)
    if e["status"] != "active":
        raise ReviewerError(409, "exam_done", "该考核已结束")
    ans = e["answers"] or {}
    miss = [i for i in range(1, len(e["items"]) + 1) if str(i) not in ans]
    if miss:
        raise ReviewerError(400, "incomplete", "还有未评的作品：第 " + "、".join(map(str, miss)) + " 份")
    s = score(e["items"], ans)
    t = _now()
    conn.execute(update(CalibrationExam).where(CalibrationExam.id == exam_id).values(
        status="passed" if s["passed"] else "failed", mad=s["mad"], agree=s["agree"], finished_at=t))
    grant = None
    if s["passed"]:
        grant = reviewers.mark_calibrated(conn, user_id, e["skill_code"])
    return {"passed": s["passed"], "mad": s["mad"], "agree": s["agree"], "n": len(e["items"]),
            "per": s["per"], "grant": grant,
            "retry_at": None if s["passed"] else _iso(t + timedelta(days=RETRY_DAYS)),
            "rule": {"mad_max": MAD_MAX, "agree_min": AGREE_MIN}}
