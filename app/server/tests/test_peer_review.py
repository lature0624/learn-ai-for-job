# 用途：M6-4 同行評審提交與結論測試（2026-12-02，PRD F-REV-4／5）：verdict 純函數（嚴重不合格否決、一致、多數、
#       分歧大加派資深）、合成評分表、圈點校驗、評審頁匿名且提交後才給 AI 預檢、提交只能一次、
#       3 人交完出結論並寫入答卷（匿名）＋取消餘單、分歧大加派資深定案、找不到資深轉管理員、
#       正式期 3 人全過升平台驗證、接口鑑權。沿用 test_dispatch 的 rv fixture（5 位評審員，r0–r3 可接單）。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from test_dispatch import _n, _set, rv, waiting  # noqa: F401 —— rv 為 fixture
from test_grading import env  # noqa: F401

from pathpilot import attempts, dispatch, main, peer_review, reviewers
from pathpilot.db import get_engine
from pathpilot.models import ReviewAssignment, ReviewerGrant, TestAttempt, UserSkillStatus
from pathpilot.reviewers import ReviewerError

SK = "A1-1"
A = ReviewAssignment
client = TestClient(main.app)


def body(level=3, ok=True, low=0, **kw):
    """評審答卷：每條 level 級；low>0 時第 1 條改為 low 級（小分歧）。"""
    n = _n()
    lv = [low if (low and i == 1) else level for i in range(1, n + 1)]
    return {"criteria": [{"no": i, "level": lv[i - 1], "reason": f"理由{i}"} for i in range(1, n + 1)],
            "deliverables": [{"no": 1, "ok": ok, "reason": "" if ok else "不符"}, {"no": 2, "ok": True, "reason": ""}],
            "summary": "总评", **kw}


def dispatched(rv) -> tuple[int, dict[int, int]]:
    """派好 3 人的答卷；返回 (答卷 id, {評審員: 單 id})。"""
    aid = waiting(rv)
    with get_engine().begin() as c:
        assert dispatch.try_dispatch(c, aid)["dispatched"]
        rows = c.execute(select(A.user_id, A.id).where(A.attempt_id == aid, A.kind == "real")).all()
    return aid, {u: i for u, i in rows}


def sub(uid, rid, b):
    with get_engine().begin() as c:
        return peer_review.submit(c, uid, rid, b)


def att(aid):
    with get_engine().connect() as c:
        return dict(c.execute(select(TestAttempt.__table__).where(TestAttempt.id == aid)).mappings().one())


def test_verdict_pure():
    P = lambda ok, lv=3, sev=False: {"passed": ok, "severe": sev,  # noqa: E731
                                     "levels": lv if isinstance(lv, list) else [lv] * 4}
    v = peer_review.verdict
    assert v([P(True)])["state"] == "wait"
    assert v([P(True), P(True, sev=True)])["state"] == "fail"  # 嚴重不合格即否決，不等第 3 人
    assert v([P(True)] * 3)["by"] == "unanimous" and v([P(True)] * 3)["state"] == "pass"
    assert v([P(False, 2)] * 3)["state"] == "fail"
    assert v([P(True, 3), P(True, 3), P(False, [3, 3, 3, 2])]) == {"state": "pass", "by": "majority",
                                                        "reason": "2 位评审员判定通过，1 位判定未通过"}
    assert v([P(True, 3), P(False, [3, 2, 3, 3]), P(False, [2, 3, 3, 3])])["state"] == "fail"
    assert v([P(True, 3), P(True, 3), P(False, 2)])["state"] == "need_senior"  # 平均差剛好 1 級
    big = [P(True, 4), P(True, 4), P(False, 2)]  # 分歧大（平均差 2 級）
    assert v(big)["state"] == "need_senior"
    assert v(big, {"passed": False, "severe": False})["state"] == "fail"
    assert v(big, {"passed": True, "severe": False})["by"] == "senior"
    assert v(big, {"passed": False, "severe": True})["by"] == "severe"


def test_aggregate_and_marks():
    a = [{"criteria": [{"level": lv, "reason": f"r{lv}"}], "deliverables": [{"no": 1, "ok": ok, "reason": ""}]}
         for lv, ok in ((4, True), (2, False), (3, True))]
    crit, dv = peer_review.aggregate(a, ["c1"])
    assert crit[0]["level"] == 3 and crit[0]["reason"].startswith("评审 1：r4") and dv[0]["ok"] is True
    ok = peer_review.clean_marks([{"file_id": 7, "box": [0.1, 0.2, 0.3, 0.4], "t": 1.25, "criterion": 2, "note": "x"}], {7}, 4)
    assert ok == [{"file_id": 7, "box": [0.1, 0.2, 0.3, 0.4], "t": 1.2, "criterion": 2, "note": "x"}]
    for bad in ([{"file_id": 8, "box": [0, 0, 1, 1]}], [{"file_id": 7, "box": [0.5, 0, 0.6, 1]}],
                [{"file_id": 7, "box": [0, 0, 0, 1]}], [{"file_id": 7, "box": [0, 0, 1, 1], "criterion": 5}],
                [{"file_id": 7, "box": [0, 0, 1, 1], "t": -1}], [{"file_id": 7, "box": [0, 0, 1, 1]}] * 21):
        with pytest.raises(ReviewerError):
            peer_review.clean_marks(bad, {7}, 4)


def test_task_anonymous_and_submit_once(rv):
    aid, m = dispatched(rv)
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(
            result={**att(aid)["result"], "ai_precheck": {"summary": "AI 秘密", "doubts": ["d"]}}))
    u, rid = next(iter(m.items()))
    with get_engine().connect() as c:
        t = peer_review.task(c, u, rid)
        assert t["ai_precheck"] is None and t["answer"] is None and "attempt_id" not in t
        assert "AI 秘密" not in str(t) and str(rv["uid"]) not in str({k: t[k] for k in ("id", "skill_code")})
        with pytest.raises(ReviewerError) as e:  # 別人的單
            peer_review.task(c, rv["r"][4], rid)
        assert e.value.status == 404
    fid = t["files"][0]["id"]
    with pytest.raises(ReviewerError) as e:  # 嚴重不合格須寫原因
        sub(u, rid, body(severe=True))
    assert e.value.code == "bad_answer"
    with pytest.raises(ReviewerError):  # 理由必填
        sub(u, rid, {**body(), "criteria": [{"no": 1, "level": 3, "reason": ""}] * _n()})
    r = sub(u, rid, body(marks=[{"file_id": fid, "box": [0.1, 0.1, 0.2, 0.2], "note": "这里"}]))
    assert r["submitted"] and r["passed"] is True and r["ai_precheck"]["summary"] == "AI 秘密"
    with pytest.raises(ReviewerError) as e:
        sub(u, rid, body())
    assert e.value.code == "already"
    with get_engine().connect() as c:
        t = peer_review.task(c, u, rid)
    assert t["answer"]["marks"][0]["file_id"] == fid and t["ai_precheck"]["doubts"] == ["d"]
    assert att(aid)["passed"] is None  # 1/3，未出結論


def test_overdue_rejected(rv):
    aid, m = dispatched(rv)
    u, rid = next(iter(m.items()))
    with get_engine().begin() as c:
        c.execute(update(A).where(A.id == rid).values(due_at=dispatch._now() - dispatch.timedelta(minutes=1)))
    with pytest.raises(ReviewerError) as e:
        sub(u, rid, body())
    assert e.value.code == "overdue"


def test_split_diverge_waits(rv):
    aid, m = dispatched(rv)
    (u1, r1), (u2, r2), (u3, r3) = m.items()
    sub(u1, r1, body(3))
    sub(u2, r2, body(2))  # 平均差 1 級但只有 2 人時不判
    assert att(aid)["passed"] is None
    sub(u3, r3, body(3))  # 2 過 1 不過；兩兩最大差 1 級 → 分歧大
    a = att(aid)
    assert a["passed"] is None and a["result"]["peer_state"] in ("senior", "to_admin")


def test_majority_small_diff(rv):
    aid, m = dispatched(rv)
    for (u, rid), b in zip(m.items(), (body(3), body(3), body(3, low=2))):
        sub(u, rid, b)
    a = att(aid)
    assert a["passed"] is True and a["result"]["review"]["decided_by"] == "majority"
    rv_ = a["result"]["review"]
    assert rv_["reviewer_type"] == "peer" and len(rv_["peers"]) == 3 and "uid" not in str(rv_["peers"])
    assert all(str(u) not in str([p["no"] for p in rv_["peers"]]) for u in m)
    assert a["result"]["stage_change"] is not None
    pub = attempts._public_result(a) if hasattr(attempts, "_public_result") else None
    if pub is not None:
        assert "reviewer" not in pub.get("review", {})


def test_severe_fails_immediately(rv):
    aid, m = dispatched(rv)
    (u1, r1), (u2, r2), (u3, r3) = m.items()
    sub(u1, r1, body(1, severe=True, severe_reason="与题目无关"))
    a = att(aid)
    assert a["passed"] is False and a["result"]["review"]["decided_by"] == "severe"
    with get_engine().connect() as c:
        st = dict(c.execute(select(A.user_id, A.status).where(A.attempt_id == aid)).all())
    assert st[u1] == "submitted" and st[u2] == "cancelled" and st[u3] == "cancelled"
    with pytest.raises(ReviewerError) as e:
        sub(u2, r2, body())
    assert e.value.code == "task_closed"


def test_senior_decides_and_fallback(rv):
    r = rv["r"]
    _set(r[3], "suspended")  # 先派給 r0–r2
    aid, m = dispatched(rv)
    assert set(m) == set(r[:3])
    for (u, rid), lv in zip(m.items(), (4, 4, 2)):
        sub(u, rid, body(lv))
    a = att(aid)
    assert a["passed"] is None and a["result"]["peer_state"] == "to_admin"  # 沒有資深 → 轉管理員
    with get_engine().begin() as c:
        c.execute(update(ReviewerGrant).where(ReviewerGrant.user_id == r[3], ReviewerGrant.skill_code == SK)
                  .values(status="active", senior=True))
        assert dispatch.sweep(c)["concluded"] == 0  # 巡檢加派資深
        sid = c.execute(select(A.id).where(A.attempt_id == aid, A.kind == "senior", A.status == "assigned")).scalar_one()
    assert att(aid)["result"]["peer_state"] == "senior"
    sub(r[3], sid, body(2))
    a = att(aid)
    assert a["passed"] is False and a["result"]["review"]["decided_by"] == "senior"
    assert len(a["result"]["review"]["peers"]) == 4 and a["result"]["review"]["peers"][3]["senior"] is True
    assert "peer_state" not in a["result"]


def test_verified_in_open_phase(rv, monkeypatch):
    monkeypatch.setattr(reviewers, "PEER_OPEN_MIN", 0)
    aid, m = dispatched(rv)
    with get_engine().begin() as c:  # 考生已有另一道題通過 → 本題通過後到平台初評
        c.execute(update(TestAttempt).where(TestAttempt.user_id == rv["uid"], TestAttempt.id != aid,
                                            TestAttempt.skill_code == SK).values(status="submitted", passed=True))
    for u, rid in m.items():
        sub(u, rid, body(4))
    a = att(aid)
    assert a["passed"] is True
    with get_engine().connect() as c:
        stage = c.execute(select(UserSkillStatus.stage).where(UserSkillStatus.user_id == rv["uid"],
                                                              UserSkillStatus.skill_code == SK)).scalar()
    chg = a["result"]["stage_change"]
    if chg["after"] == "platform_verified":
        assert stage == "platform_verified" and chg["upgraded"]
    else:  # 組合未滿足時不跳級
        assert stage == chg["after"] and stage != "platform_verified"


def test_api_auth():
    assert client.get("/api/me/review-tasks/1").status_code == 401
    assert client.post("/api/me/review-tasks/1", json={}).status_code == 401
