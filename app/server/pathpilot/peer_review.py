# 用途：M6-4 同行評審提交與結論（2026-12-02，PRD F-REV-4／5）。
#       ① 評審頁材料（task）：只給派給本人、未結束或已提交的單；材料匿名（不含考生、原評審、是否標準作品）；
#          AI 預檢只在本人提交後才給（F-REV-4「評審員提交後才能看到 AI 預評」）。
#       ② 提交（submit）：與管理員評審同一評分表校驗（每條 1–4 級＋理由必填、成品逐項符合、總評）；
#          可在圖上圈位置（marks：文件、相對座標框、視頻秒數、說明）；可勾「嚴重不合格」（須寫原因，本人結論即不通過）；
#          提交後不可修改；超時（過了 due_at）不可再交。
#       ③ 結論（verdict 純函數，conclude 寫庫）：
#          - 任一評審員（含資深）判「嚴重不合格」→ 立即不通過；
#          - 3 人都交後：一致 → 照結論；結論分歧且結論不同的任兩人評分表平均級別差 ≥ DIVERGE_MAD（1 級）＝分歧大 → 加派 1 名資深評審，
#            結論以資深評審為準；分歧不大 → 至少 2 人通過即通過；
#          - 找不到可派的資深評審 → 標「转管理员」留給後台評審（M4-6 頁面照常可評）。
#          寫入作答結果（匿名，下發給考生的每位評審只標「评审 1／2／3」），通過則重算狀態階梯；
#          正式期（技能已驗證者滿 10 人）且 3 位同行都判通過 → 平台初評升為「平台驗證」。
#       標準作品（std）單只記答卷，供 M6-5 算質量分，不影響任何結論。
#       口徑（分歧閾值、資深定案、嚴重不合格即否決、3 人全過才升平台驗證、找不到資深轉管理員）為最保守做法，已記待確認。
from __future__ import annotations

from datetime import datetime, timezone
from itertools import combinations
from statistics import median_low

from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from . import dispatch, points, progress, review, reviewers
from .models import ReviewAssignment, ReviewerGrant, TestAttempt, UserSkillStatus
from .qbank import audit
from .reviewers import ReviewerError

A = ReviewAssignment
DIVERGE_MAD = 1.0   # 兩位評審評分表平均級別差 ≥ 此值且結論不同＝分歧大
MARKS_MAX = 20      # 每份評審最多圈點數
NOTE_MAX = 200
DECIDING = ("real", "senior")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


# ---------------- 純函數 ----------------

def pair_mad(a: list[int], b: list[int]) -> float:
    """兩份評分表級別的平均絕對差。"""
    d = [abs(x - y) for x, y in zip(a, b)]
    return sum(d) / len(d) if d else 0.0


def verdict(peers: list[dict], senior: dict | None = None, need: int = dispatch.PEER_N) -> dict:
    """按已交的同行答卷（每份含 passed、severe、levels）定結論。
    返回 {state: pass|fail|wait|need_senior, reason, by}；by＝severe／unanimous／majority／senior。"""
    if any(p.get("severe") for p in peers) or (senior and senior.get("severe")):
        return {"state": "fail", "reason": "有评审员判定为「严重不合格」", "by": "severe"}
    if len(peers) < need:
        return {"state": "wait", "reason": f"已交 {len(peers)}/{need} 份", "by": ""}
    n_pass = sum(bool(p["passed"]) for p in peers)
    if n_pass in (0, len(peers)):
        ok = n_pass > 0
        return {"state": "pass" if ok else "fail", "by": "unanimous",
                "reason": f"{len(peers)} 位评审员一致判定" + ("通过" if ok else "未通过")}
    diverge = max((pair_mad(x["levels"], y["levels"]) for x, y in combinations(peers, 2)
                   if bool(x["passed"]) != bool(y["passed"])), default=0.0)
    if diverge >= DIVERGE_MAD:
        if senior is None:
            return {"state": "need_senior", "reason": "评审员意见分歧较大，加派资深评审", "by": ""}
        ok = bool(senior["passed"])
        return {"state": "pass" if ok else "fail", "by": "senior",
                "reason": "评审员意见分歧较大，由资深评审定案：" + ("通过" if ok else "未通过")}
    ok = n_pass >= 2
    return {"state": "pass" if ok else "fail", "by": "majority",
            "reason": f"{n_pass} 位评审员判定通过，{len(peers) - n_pass} 位判定未通过"}


def aggregate(answers: list[dict], rubric: list[str]) -> tuple[list[dict], list[dict]]:
    """多位評審合成下發用的評分表（每條取中位級別，理由按「评审 n」列出）和成品判斷（過半符合即符合）。"""
    crit = []
    for i, name in enumerate(rubric):
        lv = median_low([a["criteria"][i]["level"] for a in answers])
        why = "；".join(f"评审 {k}：{a['criteria'][i]['reason']}" for k, a in enumerate(answers, 1))
        crit.append({"no": i + 1, "name": name, "level": lv, "level_name": review.LEVELS[lv], "reason": why})
    dv = []
    for j, d in enumerate(answers[0]["deliverables"] if answers else []):
        oks = [a["deliverables"][j]["ok"] for a in answers]
        why = "；".join(f"评审 {k}：{a['deliverables'][j]['reason']}" for k, a in enumerate(answers, 1)
                       if a["deliverables"][j]["reason"])
        dv.append({"no": d["no"], "name": d.get("name", ""), "ok": sum(oks) * 2 > len(oks), "reason": why})
    return crit, dv


def clean_marks(marks, file_ids: set[int], n_rubric: int) -> list[dict]:
    """校驗圈點：[{file_id, box:[x,y,w,h]（0–1 相對值）, t（視頻秒數，可選）, criterion（第幾條，可選）, note}]。"""
    if marks in (None, []):
        return []
    if not isinstance(marks, list) or len(marks) > MARKS_MAX:
        raise ReviewerError(400, "bad_marks", f"圈点最多 {MARKS_MAX} 处")
    out = []
    for i, m in enumerate(marks, 1):
        if not isinstance(m, dict) or m.get("file_id") not in file_ids:
            raise ReviewerError(400, "bad_marks", f"第 {i} 处圈点的文件不存在")
        box = m.get("box")
        if (not isinstance(box, list) or len(box) != 4
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in box)):
            raise ReviewerError(400, "bad_marks", f"第 {i} 处圈点位置无效")
        x, y, w, h = (float(v) for v in box)
        if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1 and x + w <= 1.001 and y + h <= 1.001):
            raise ReviewerError(400, "bad_marks", f"第 {i} 处圈点位置无效")
        t = m.get("t")
        if t is not None and (isinstance(t, bool) or not isinstance(t, (int, float)) or t < 0):
            raise ReviewerError(400, "bad_marks", f"第 {i} 处圈点时间无效")
        cno = m.get("criterion")
        if cno is not None and (not isinstance(cno, int) or isinstance(cno, bool) or not 1 <= cno <= n_rubric):
            raise ReviewerError(400, "bad_marks", f"第 {i} 处圈点对应的评分项无效")
        out.append({"file_id": m["file_id"], "box": [round(v, 4) for v in (x, y, w, h)],
                    "t": round(float(t), 1) if t is not None else None, "criterion": cno,
                    "note": str(m.get("note") or "").strip()[:NOTE_MAX]})
    return out


# ---------------- 評審頁 ----------------

def _own(conn: Connection, user_id: int, rid: int, lock: bool = False) -> dict:
    q = select(A.__table__).where(A.id == rid, A.user_id == user_id)
    r = conn.execute(q.with_for_update() if lock else q).mappings().first()
    if not r:
        raise ReviewerError(404, "no_task", "评审任务不存在")
    return dict(r)


def _precheck(d: dict) -> dict:
    pc = d.get("precheck") or {}
    return {k: pc.get(k) for k in ("state", "criteria", "deliverables", "summary", "doubts", "suggestions")}


def task(conn: Connection, user_id: int, rid: int) -> dict:
    """評審頁材料（匿名）；已提交的附本人答卷和 AI 預檢。"""
    r = _own(conn, user_id, rid)
    if r["status"] not in (dispatch.OPEN, "submitted"):
        raise ReviewerError(409, "task_closed", "该任务已" + dispatch.STATUS_NAME.get(r["status"], "结束"))
    try:
        d = review.detail(conn, r["attempt_id"])
    except review.ReviewError:
        raise ReviewerError(410, "work_gone", "该作品已删除")
    keep = ("stem", "brief", "deliverables", "process_required", "rubric", "files", "draft", "generations",
            "live", "live_flags")  # M11-7 現場題：本次任務、挑戰碼、讀數參考、元數據疑點
    done = r["status"] == "submitted"
    return {"id": rid, "skill_code": r["skill_code"], "status": r["status"],
            "status_name": dispatch.STATUS_NAME.get(r["status"], r["status"]), "due_at": _iso(r["due_at"]),
            "hours_left": round((r["due_at"] - _now()).total_seconds() / 3600, 1) if not done else None,
            **{k: d[k] for k in keep}, "answer": r["answer"] if done else None,
            "ai_precheck": _precheck(d) if done else None,
            "rule": {"pass_level": review.PASS_LEVEL, "marks_max": MARKS_MAX}}


def _waiting(conn: Connection, aid: int, lock: bool = False) -> dict | None:
    q = select(TestAttempt.__table__).where(TestAttempt.id == aid)
    a = conn.execute(q.with_for_update() if lock else q).mappings().first()
    return dict(a) if a and dispatch._waiting(a) else None


def submit(conn: Connection, user_id: int, rid: int, body: dict) -> dict:
    """提交評審（只能一次）；真實作品單和資深單提交後試出結論。返回 {submitted, passed（本人結論）, ai_precheck}。"""
    r = _own(conn, user_id, rid, lock=True)
    if r["status"] == "submitted":
        raise ReviewerError(409, "already", "已提交，不能修改")
    if r["status"] != dispatch.OPEN:
        raise ReviewerError(409, "task_closed", "该任务已" + dispatch.STATUS_NAME.get(r["status"], "结束"))
    if r["due_at"] < _now():
        raise ReviewerError(409, "overdue", "已超过评审时限，任务将被收回")
    if r["kind"] in DECIDING and not _waiting(conn, r["attempt_id"]):
        dispatch._close(conn, [rid], "cancelled")
        raise ReviewerError(409, "task_closed", "该作品已出结果，任务已取消")
    try:
        d = review.detail(conn, r["attempt_id"])
    except review.ReviewError:
        raise ReviewerError(410, "work_gone", "该作品已删除")
    rubric = d["rubric"]
    if not rubric:
        raise ReviewerError(409, "no_rubric", "该技能没有评分表，无法评审")
    deliv = [{"no": x.get("no", i), "name": x.get("name", "")} for i, x in enumerate(d["deliverables"], 1)]
    try:
        crit, dv, summary = review._validate(body, rubric, deliv)
    except review.ReviewError as x:
        raise ReviewerError(400, "bad_answer", getattr(x, "msg", None) or str(x))
    severe = body.get("severe") is True
    severe_reason = str(body.get("severe_reason") or "").strip()[:review.REASON_MAX]
    if severe and not severe_reason:
        raise ReviewerError(400, "bad_answer", "判定「严重不合格」需写原因")
    marks = clean_marks(body.get("marks"), {f["id"] for f in d["files"]}, len(rubric))
    passed = False if severe else review.decide(crit, dv)[0]
    ans = {"criteria": crit, "deliverables": dv, "summary": summary, "severe": severe,
           "severe_reason": severe_reason if severe else "", "marks": marks, "passed": passed, "at": _now().isoformat()}
    conn.execute(update(A).where(A.id == rid).values(status="submitted", answer=ans, closed_at=_now()))
    if r["kind"] in DECIDING:
        conclude(conn, r["attempt_id"])
    points.sync_review_awards(conn, attempt_id=r["attempt_id"])  # M6-7：標準作品即記；真實作品出結論後記
    return {"submitted": True, "passed": passed, "ai_precheck": _precheck(d)}


# ---------------- 結論 ----------------

def _answers(conn: Connection, aid: int) -> tuple[list[dict], dict | None]:
    rows = conn.execute(select(A.kind, A.answer, A.user_id).where(A.attempt_id == aid, A.kind.in_(DECIDING),
                                                                   A.status == "submitted").order_by(A.closed_at, A.id)).all()
    peers = [{**r.answer, "uid": r.user_id} for r in rows if r.kind == "real"]
    sen = next(({**r.answer, "uid": r.user_id} for r in rows if r.kind == "senior"), None)
    return peers, sen


def _levels(a: dict) -> list[int]:
    return [c["level"] for c in a["criteria"]]


def escalate(conn: Connection, aid: int, skill_code: str) -> int | None:
    """加派 1 名資深評審（可接單、資深、不是考生和已派過的人、手上未滿）；已有未完成的資深單則不重派。返回單 id 或 None。"""
    if conn.execute(select(A.id).where(A.attempt_id == aid, A.kind == "senior", A.status.in_((dispatch.OPEN, "submitted")))
                    ).first():
        return None
    cand = dispatch.candidates(conn, aid, skill_code)
    seniors = set(conn.execute(select(ReviewerGrant.user_id).where(ReviewerGrant.skill_code == skill_code,
                                                                   ReviewerGrant.senior.is_(True))).scalars())
    cand = [u for u in cand if u in seniors]
    if not cand:
        return None
    u = dispatch.pick(cand, dispatch.open_load(conn, cand), 1)[0]
    return dispatch._insert(conn, aid, u, skill_code, "senior")


def _mark(conn: Connection, aid: int, res: dict, **kw) -> None:
    if any(res.get(k) != v for k, v in kw.items()):
        res.update(kw)
        conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res))


def conclude(conn: Connection, aid: int) -> dict:
    """按已交的同行答卷試出結論並寫入答卷；返回 verdict（另含 senior_task／to_admin）。"""
    a = _waiting(conn, aid, lock=True)
    if a is None:
        return {"state": "closed", "reason": "", "by": ""}
    peers, sen = _answers(conn, aid)
    v = verdict([{"passed": p["passed"], "severe": p["severe"], "levels": _levels(p)} for p in peers],
                {"passed": sen["passed"], "severe": sen["severe"]} if sen else None)
    res = dict(a["result"] or {})
    if v["state"] == "wait":
        return v
    if v["state"] == "need_senior":
        sid = escalate(conn, aid, a["skill_code"])
        open_sen = conn.execute(select(A.id).where(A.attempt_id == aid, A.kind == "senior", A.status == dispatch.OPEN)).first()
        _mark(conn, aid, res, peer_state="senior" if open_sen else "to_admin")
        return {**v, "senior_task": sid, "to_admin": not open_sen}
    return {**v, **_write(conn, a, res, peers, sen, v)}


def _write(conn: Connection, a: dict, res: dict, peers: list[dict], sen: dict | None, v: dict) -> dict:
    aid, uid, code = a["id"], a["user_id"], a["skill_code"]
    passed = v["state"] == "pass"
    used = peers + ([sen] if sen else [])
    rubric = review._rubric(conn, code, a["question_id"])
    crit, dv = aggregate(used, rubric)
    pub = [{"no": k, "senior": x is sen, "passed": x["passed"], "severe": x["severe"],
            "severe_reason": x["severe_reason"], "criteria": x["criteria"], "deliverables": x["deliverables"],
            "summary": x["summary"], "marks": x["marks"]} for k, x in enumerate(used, 1)]
    t = _now()
    res.update({"passed": passed, "pending_ai": False, "pending_review": False, "reason": "同行评审" + v["reason"],
                "review": {"criteria": crit, "deliverables": dv,
                           "summary": "\n".join(f"评审 {p['no']}：{p['summary']}" for p in pub),
                           "pass_level": review.PASS_LEVEL, "reviewer_type": "peer", "reviewed_at": t.isoformat(),
                           "decided_by": v["by"], "peers": pub}})
    res.pop("peer_state", None)
    res.pop("ai_last_error", None)
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == aid, TestAttempt.passed.is_(None))
                     .values(result=res, passed=passed))
    if not r.rowcount:
        return {"written": False}
    chg = None
    if passed:
        c = progress.recompute(conn, uid, code)
        chg = {k: c[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}
        if verify_ok(conn, code, peers, sen):
            chg = _to_verified(conn, uid, code, chg)
        res["stage_change"] = chg
        conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res))
    dispatch.cancel_open(conn, aid)
    audit(conn, "peer", "review.peer", f"a{aid}", {"passed": passed, "by": v["by"], "n": len(used)}, "")
    return {"written": True, "stage_change": chg}


def verify_ok(conn: Connection, skill_code: str, peers: list[dict], sen: dict | None) -> bool:
    """正式期（已驗證滿 10 人）且至少 3 位同行判通過、無資深否決 → 可升平台驗證。"""
    if not reviewers.skill_mode(conn, skill_code)["peer_open"]:
        return False
    return sum(bool(p["passed"]) for p in peers) >= dispatch.PEER_N and (sen is None or sen["passed"])


def _to_verified(conn: Connection, uid: int, code: str, chg: dict) -> dict:
    """平台初評 → 平台驗證（其他階段不動：組合未滿足不跳級、更高階段不降）。"""
    r = conn.execute(update(UserSkillStatus).where(UserSkillStatus.user_id == uid, UserSkillStatus.skill_code == code,
                                                   UserSkillStatus.stage == "platform_initial")
                     .values(stage="platform_verified", stage_at=_now()))
    if r.rowcount:
        chg = {**chg, "after": "platform_verified", "after_name": progress.STAGE_NAME["platform_verified"], "upgraded": True}
        from . import mentoring  # M8-5：幫扶進行中升到平台驗證 → 計幫扶成功
        mentoring.on_verified(conn, uid, code)
        from . import honors  # M12-2：路線前 100 名驗證者即時授予「先驅」
        honors.on_verified(conn, uid, code)
        from . import wylao  # M7-4：之前已有僱主正面核實的，到平台驗證即升僱主確認
        if wylao.sync_stage(conn, uid, code):
            chg = {**chg, "after": "employer_confirmed", "after_name": progress.STAGE_NAME["employer_confirmed"]}
    return chg


def sweep(conn: Connection) -> int:
    """巡檢補做：有同行已交、仍在等待評審的答卷再試出結論（資深單超時後重新加派）；返回出結論數。"""
    aids = conn.execute(select(A.attempt_id).where(A.kind.in_(DECIDING), A.status == "submitted").distinct()).scalars().all()
    n = 0
    for aid in aids:
        if _waiting(conn, aid):
            n += conclude(conn, aid).get("written", False)
    return n
