# 用途：M6-3 同行評審派單測試（2026-12-02，PRD F-REV-3／4／6）：挑人純函數、可派不足不派（仍由管理員評）、
#       派 3 人（排除本人、不可接單、互評、單滿）、任務列表匿名、管理員評審後取消未完成單、巡檢（超時回收補派、
#       失去資格回收、補派未派的答卷）、每 10 單混入標準作品（快照標準答案、不派本人作品）、接口鑑權。
#       沿用 test_grading 的作品題（A1-1，考生 +86 199 0000 4401）；評審員號碼 +86 199 0000 64xx。
from __future__ import annotations

import random
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, text, update
from test_calibration import reviewed
from test_grading import env, work_attempt  # noqa: F401 —— env 為 fixture

from pathpilot import auth, calibration, dispatch, main, review
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import ReviewAssignment, ReviewerGrant, Skill, TestAttempt, User

SK = "A1-1"
RV_PHONES = [f"+86199000064{i:02d}" for i in range(1, 6)]
ACTOR = "admin:pytest-m63"
TOKEN = "test-admin-token-m63"
ADM = {"X-Admin-Token": TOKEN, "X-Admin-Name": "pytest-m63"}
client = TestClient(main.app)
A = ReviewAssignment


def _n() -> int:
    with get_engine().connect() as c:
        return len(c.execute(select(Skill.rubric).where(Skill.code == SK)).scalar_one())


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(User).where(User.phone.in_(RV_PHONES)))
        c.execute(text("DELETE FROM admin_audit_log WHERE actor LIKE '%pytest-m63%'"))


@pytest.fixture()
def rv(env):
    """env（考生）＋ 5 位評審員：r[0..3] 已校準可接單，r[4] 待校準。"""
    _cleanup()
    with get_engine().begin() as c:
        others = c.execute(select(ReviewerGrant.user_id).where(ReviewerGrant.skill_code == SK,
                                                               ReviewerGrant.status == "active")).scalars().all()
        assert not others, "數據庫裡已有 A1-1 可接單評審員，測試會受影響"
        ids = [c.execute(User.__table__.insert().values(phone=p).returning(User.id)).scalar_one() for p in RV_PHONES]
        for i, u in enumerate(ids):
            c.execute(ReviewerGrant.__table__.insert().values(
                user_id=u, skill_code=SK, source="seed", status="active" if i < 4 else "calibrating", note="t"))
    yield {**env, "r": ids}
    _cleanup()


def waiting(env) -> int:
    """一份等待評審的作品題答卷。"""
    aid = work_attempt(env)
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(
            passed=None, result={"passed": None, "pending_review": True, "pending_ai": False, "machine_check": []}))
    return aid


def _set(uid: int, status: str):
    with get_engine().begin() as c:
        c.execute(update(ReviewerGrant).where(ReviewerGrant.user_id == uid, ReviewerGrant.skill_code == SK)
                  .values(status=status))


def _assigned(aid: int, status: str = "assigned") -> list[int]:
    with get_engine().connect() as c:
        return list(c.execute(select(A.user_id).where(A.attempt_id == aid, A.status == status, A.kind == "real")).scalars())


def test_pure():
    load = {1: 2, 2: 0, 3: 1, 4: 0}
    got = dispatch.pick([1, 2, 3, 4], load, 3, random.Random(1))
    assert set(got[:2]) == {2, 4} and got[2] == 3
    assert [dispatch.need_std(n) for n in (0, 1, 9, 10, 11, 20)] == [False, False, False, True, False, True]


def test_not_enough_stays_admin(rv):
    _set(rv["r"][2], "suspended")
    _set(rv["r"][3], "revoked")
    aid = waiting(rv)
    with get_engine().begin() as c:
        r = dispatch.try_dispatch(c, aid)
    assert r["dispatched"] is False and r["reason"] == "not_enough" and r["available"] == 2
    assert _assigned(aid) == []
    with get_engine().connect() as c:  # 後台待評審列表照常出現，無同行概況
        assert next(x for x in review.pending(c) if x["id"] == aid)["peer"] is None


def test_dispatch_and_admin_cancel(rv):
    aid = waiting(rv)
    with get_engine().begin() as c:
        assert dispatch.try_dispatch(c, aid)["dispatched"] is True
        assert dispatch.try_dispatch(c, aid)["reason"] == "already"
    got = _assigned(aid)
    assert len(got) == 3 and set(got) <= set(rv["r"][:4]) and rv["uid"] not in got
    with get_engine().connect() as c:
        t = dispatch.my_tasks(c, got[0])
        assert len(t["todo"]) == 1
        item = t["todo"][0]
        assert "attempt_id" not in item and "kind" not in item and "user_id" not in item and 23 < item["hours_left"] <= 24
        assert next(x for x in review.pending(c) if x["id"] == aid)["peer"] == {"open": 3, "submitted": 0, "closed": 0}
    n = _n()
    b = {"criteria": [{"no": i, "level": 3, "reason": "r"} for i in range(1, n + 1)],
         "deliverables": [{"no": 1, "ok": True, "reason": ""}, {"no": 2, "ok": True, "reason": ""}], "summary": "s"}
    with get_engine().begin() as c:  # 管理員先評完 → 未完成的同行單取消
        review.submit(c, aid, b, ACTOR)
    assert _assigned(aid) == [] and len(_assigned(aid, "cancelled")) == 3


def test_exclusions(rv):
    r = rv["r"]
    # r0 是另一份作品的考生，且該作品曾派給本題考生 → 互評關係，r0 不派
    with get_engine().begin() as c:
        other = c.execute(TestAttempt.__table__.insert().values(
            user_id=r[0], question_id=rv["qid"]["work_brief"], skill_code=SK, kind="work", qtype="work_brief",
            status="submitted", time_limit_sec=600, started_at=dispatch._now(), deadline_at=dispatch._now(), answers={}, passed=True,
            result={}).returning(TestAttempt.id)).scalar_one()
        dispatch._insert(c, other, rv["uid"], SK)
    # r1 手上單已滿
    with get_engine().begin() as c:
        for _ in range(dispatch.MAX_OPEN):
            dispatch._insert(c, waiting(rv), r[1], SK)
    aid = waiting(rv)
    with get_engine().connect() as c:
        cand = dispatch.candidates(c, aid, SK)
    assert set(cand) == {r[2], r[3]}  # r4 待校準也不派
    with get_engine().begin() as c:
        assert dispatch.try_dispatch(c, aid)["reason"] == "not_enough"


def test_sweep_expire_recall_refill(rv):
    r = rv["r"]
    _set(r[3], "suspended")
    aid = waiting(rv)
    with get_engine().begin() as c:
        assert dispatch.try_dispatch(c, aid)["dispatched"] is True
    first = _assigned(aid)
    assert set(first) == set(r[:3])
    with get_engine().begin() as c:  # r0 超時；r1 被暫停；r3 恢復可接單
        c.execute(update(A).where(A.attempt_id == aid, A.user_id == r[0]).values(due_at=dispatch._now() - timedelta(minutes=1)))
    _set(r[1], "suspended")
    _set(r[3], "active")
    with get_engine().begin() as c:
        st = dispatch.sweep(c)
    assert st["expired"] >= 1 and st["recalled"] >= 1 and st["refilled"] >= 1
    assert set(_assigned(aid)) == {r[2], r[3]}  # 只剩 r3 可補，補不足仍保留
    assert _assigned(aid, "expired") == [r[0]] and _assigned(aid, "recalled") == [r[1]]
    # 之前不足而未派的答卷，巡檢時人數夠了會派
    _set(r[1], "active")
    _set(r[2], "suspended")
    with get_engine().begin() as c:
        c.execute(delete(A).where(A.attempt_id == aid))
    _set(r[2], "active")
    aid2 = waiting(rv)
    with get_engine().begin() as c:
        dispatch.sweep(c)
    assert len(_assigned(aid)) == 3 and len(_assigned(aid2)) == 3


def test_std_mixed_in(rv, monkeypatch):
    monkeypatch.setattr(dispatch, "STD_EVERY", 1)
    n = _n()
    base = reviewed(rv, [3] * n)
    with get_engine().begin() as c:
        calibration.add_work(c, base, ACTOR)
    aid = waiting(rv)
    with get_engine().begin() as c:
        assert dispatch.try_dispatch(c, aid)["dispatched"] is True
    with get_engine().connect() as c:
        std = c.execute(select(A.user_id, A.std, A.attempt_id).where(A.kind == "std", A.attempt_id == base)).all()
        assert len(std) == 3 and all(s.std["criteria"] == [3] * n for s in std)
        u = std[0].user_id
        assert len(dispatch.my_tasks(c, u)["todo"]) == 2  # 標準作品與真實作品同樣列出、不區分
    aid2 = waiting(rv)  # 已派過的標準作品不再派給同一人
    with get_engine().begin() as c:
        dispatch.try_dispatch(c, aid2)
    with get_engine().connect() as c:
        real = set(c.execute(select(A.user_id).where(A.kind == "real", A.attempt_id.in_([aid, aid2]))).scalars())
        stds = list(c.execute(select(A.user_id).where(A.kind == "std", A.attempt_id == base)).scalars())
        assert len(stds) == len(set(stds)) == len(real) and rv["uid"] not in stds


def test_endpoints(rv, monkeypatch):
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(TOKEN))
    assert client.get("/api/admin/review-assignments").status_code == 403
    aid = waiting(rv)
    r = client.post("/api/admin/review-assignments/sweep", headers=ADM)
    assert r.status_code == 200 and r.json()["dispatched"] >= 1
    items = client.get(f"/api/admin/review-assignments?attempt={aid}", headers=ADM).json()["items"]
    assert len(items) == 3 and all(len(x["phone_tail"]) == 4 for x in items)
    uid = items[0]["user_id"]
    main.app.dependency_overrides[auth.current_user] = lambda: SimpleNamespace(id=uid)
    try:
        t = client.get("/api/me/review-tasks").json()
        assert len(t["todo"]) == 1 and t["max_open"] == dispatch.MAX_OPEN
    finally:
        main.app.dependency_overrides.pop(auth.current_user, None)
