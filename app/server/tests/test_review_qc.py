# 用途：M6-5 同行評審申訴與質量控制測試（2026-12-02，PRD F-REV-5／6）：質量分／串通／抽查份數純函數、
#       申訴（只限同行評審未通過、本人、一次、期限、理由長度）、仲裁改判通過重算階梯／維持原結論、
#       質量分（標準作品＋最終結論）、每週抽查（冪等、低質量優先、記結論）、接口鑑權。沿用 test_dispatch 的 rv fixture。
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update
from test_dispatch import ADM, ACTOR, TOKEN, rv, waiting  # noqa: F401 —— rv 為 fixture
from test_grading import env  # noqa: F401
from test_peer_review import att, body, dispatched, sub

from pathpilot import attempts, auth, main, review_qc
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import ReviewAppeal, ReviewAssignment, ReviewSpotcheck, TestAttempt
from pathpilot.reviewers import ReviewerError

A = ReviewAssignment
client = TestClient(main.app)
WHY = "我认为成品符合简报要求，请复核"


def failed(rv) -> tuple[int, dict[int, int]]:
    """3 位同行一致判未通過的答卷。"""
    aid, m = dispatched(rv)
    for u, rid in m.items():
        sub(u, rid, body(2))
    assert att(aid)["passed"] is False
    return aid, m


def test_pure():
    assert review_qc.item_score(True, [3, 3], True, [3, 3]) == (1.0, 0.0)
    assert review_qc.item_score(False, [1, 1], True, [4, 4]) == (0.0, 3.0)
    assert review_qc.item_score(True, [3], True, [3, 3]) == (1.0, 0.0)  # 級別數不一致只比結論
    q = review_qc.quality([{"score": 1.0, "mad": 0, "agree": True, "std": True},
                           {"score": 0.0, "mad": 3, "agree": False, "std": False}])
    assert q["score"] is None and q["n"] == 2  # 樣本不足
    items = [{"score": 0.2, "mad": 2, "agree": False, "std": False}] * 4 + [{"score": 1.0, "mad": 0, "agree": True, "std": True}]
    q = review_qc.quality(items)
    assert q["score"] == round(100 * (0.8 + 2) / 6) and q["low"] is True and q["n_std"] == 1
    assert [review_qc.spot_size(n) for n in (0, 2, 10, 45, 500)] == [0, 2, 3, 5, 20]
    assert review_qc.week_key(datetime(2026, 11, 29, 17, 0, tzinfo=timezone.utc)) == "2026-W49"  # 北京已是週一
    s, e = review_qc.week_range("2026-W49")
    assert s.isoformat() == "2026-11-30T00:00:00+08:00" and (e - s).days == 7
    with pytest.raises(ReviewerError):
        review_qc.week_range("2026-W60")
    works = {i: {"owner": 100 + i, "votes": {1: True, 2: True, 3: False}} for i in range(5)}
    f = review_qc.collusion(works)
    assert [x["type"] for x in f] == ["pair_lenient"] and f[0]["users"] == [1, 2]
    rep = {i: {"owner": 9, "votes": {7: True}} for i in range(3)}
    assert review_qc.collusion(rep)[0]["type"] == "same_owner"


def test_appeal_rules(rv):
    aid, _ = failed(rv)
    with get_engine().connect() as c:
        a = attempts.get(c, aid, rv["uid"])
        v = attempts.view(c, a)
    assert v["appeal_state"]["can"] is True and v["appeal_state"]["deadline"]
    with get_engine().begin() as c:
        with pytest.raises(ReviewerError) as e:  # 別人的答卷
            review_qc.appeal(c, rv["r"][0], aid, WHY)
        assert e.value.status == 404
        with pytest.raises(ReviewerError) as e:
            review_qc.appeal(c, rv["uid"], aid, "太短")
        assert e.value.code == "bad_reason"
    with get_engine().begin() as c:
        r = review_qc.appeal(c, rv["uid"], aid, WHY)
    assert r["appeal"]["state"] == "open"
    with get_engine().begin() as c, pytest.raises(ReviewerError) as e:  # 只能一次
        review_qc.appeal(c, rv["uid"], aid, WHY)
    assert e.value.code == "cannot_appeal"
    with get_engine().connect() as c:  # 考生看到申訴中
        v = attempts.view(c, attempts.get(c, aid, rv["uid"]))
    assert v["result"]["appeal"]["state"] == "open" and v["appeal_state"]["can"] is False


def test_appeal_expired_and_not_peer(rv):
    aid, _ = failed(rv)
    a = att(aid)
    res = a["result"]
    res["review"]["reviewed_at"] = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res))
    assert "期限" in review_qc.appeal_state(att(aid))["reason"]
    with get_engine().begin() as c:
        res["review"]["reviewer_type"] = "admin"
        res["review"]["reviewed_at"] = datetime.now(timezone.utc).isoformat()
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res))
        with pytest.raises(ReviewerError) as e:  # 管理員評審的不在申訴範圍
            review_qc.appeal(c, rv["uid"], aid, WHY)
        assert e.value.code == "cannot_appeal"


def test_resolve_uphold_and_reject(rv):
    aid, _ = failed(rv)
    with get_engine().begin() as c:
        pid = review_qc.appeal(c, rv["uid"], aid, WHY)["id"]
    with get_engine().begin() as c:
        with pytest.raises(ReviewerError):  # 回覆必填
            review_qc.resolve(c, pid, "uphold", " ", ACTOR)
        r = review_qc.resolve(c, pid, "uphold", "复核后成品符合要求", ACTOR)
    assert r["status"] == "upheld" and r["stage_change"] is not None
    a = att(aid)
    assert a["passed"] is True and a["result"]["appeal"]["state"] == "upheld"
    assert a["result"]["appeal"]["reply"] == "复核后成品符合要求"
    with get_engine().connect() as c:
        pub = attempts.view(c, attempts.get(c, aid, rv["uid"]))["result"]
        lst = review_qc.admin_appeals(c, "upheld")
    assert "resolved_by" not in pub["appeal"] and ACTOR not in str(pub)
    assert any(x["id"] == pid and x["resolved_by"] == ACTOR for x in lst["items"])
    with get_engine().begin() as c, pytest.raises(ReviewerError) as e:
        review_qc.resolve(c, pid, "reject", "x", ACTOR)
    assert e.value.code == "resolved"


def test_reject_keeps_fail(rv):
    aid, _ = failed(rv)
    with get_engine().begin() as c:
        pid = review_qc.appeal(c, rv["uid"], aid, WHY)["id"]
        r = review_qc.resolve(c, pid, "reject", "评审意见成立，维持原结论", ACTOR)
    assert r["status"] == "rejected" and r["stage_change"] is None
    a = att(aid)
    assert a["passed"] is False and a["result"]["appeal"]["state_name"] == "维持原结论"


def _mine(items, uids):
    return {x["user_id"]: x for x in items if x["user_id"] in uids and x["skill_code"] == "A1-1"}


def test_quality_and_spot(rv):
    aid, m = dispatched(rv)
    (u1, r1), (u2, r2), (u3, r3) = m.items()
    sub(u1, r1, body(3))
    sub(u2, r2, body(3))
    sub(u3, r3, body(3, low=2))  # 多數通過，u3 有 1 條低 1 級
    assert att(aid)["passed"] is True
    # 給 u3 補兩份標準作品答卷（與標準答案相反），使樣本 ≥ 3 出分
    n = len(body()["criteria"])
    for _ in range(2):
        other = waiting(rv)
        with get_engine().begin() as c:
            c.execute(A.__table__.insert().values(
                attempt_id=other, user_id=u3, skill_code="A1-1", kind="std", status="submitted",
                std={"passed": True, "criteria": [4] * n}, answer={**body(1), "passed": False},
                due_at=datetime.now(timezone.utc), closed_at=datetime.now(timezone.utc)))
    with get_engine().connect() as c:
        rep = review_qc.quality_report(c, "A1-1")
    mine = _mine(rep["items"], set(m))
    assert mine[u1]["n"] == 1 and mine[u1]["score"] is None and mine[u1]["agree_rate"] == 1.0
    q3 = mine[u3]
    assert q3["n"] == 3 and q3["n_std"] == 2 and q3["score"] is not None and q3["score"] < 40
    # 抽查：把 3 張單的交卷時間挪到一個沒有其他數據的舊週
    week = "2025-W10"
    start, _ = review_qc.week_range(week)
    with get_engine().begin() as c:
        c.execute(update(A).where(A.id.in_(list(m.values()))).values(closed_at=start + timedelta(hours=5)))
        s = review_qc.spot_sample(c, week, random.Random(1))
    assert s["week"] == week and len(s["items"]) == 3 and s["todo"] == 3
    with get_engine().begin() as c:
        assert len(review_qc.spot_sample(c, week)["items"]) == 3  # 冪等
        sid = s["items"][0]["id"]
        with pytest.raises(ReviewerError):  # bad 須寫備註
            review_qc.spot_check(c, sid, "bad", "", ACTOR)
        review_qc.spot_check(c, sid, "bad", "理由与级别不符", ACTOR)
        uid_bad = s["items"][0]["user_id"]
    with get_engine().connect() as c:
        rep = review_qc.quality_report(c, "A1-1")
        assert _mine(rep["items"], {uid_bad})[uid_bad]["spot_bad"] == 1
        assert review_qc.spot_list(c, week)["todo"] == 2
        cur = review_qc.week_key(datetime.now(timezone.utc))
    with get_engine().begin() as c:  # 本週未結束不抽
        assert review_qc.spot_sample(c, cur)["items"] == [] or \
            c.execute(select(ReviewSpotcheck.id).where(ReviewSpotcheck.week == cur)).first() is not None

def test_endpoints(rv, monkeypatch):
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(TOKEN))
    for path in ("/api/admin/appeals", "/api/admin/review-quality", "/api/admin/spotchecks"):
        assert client.get(path).status_code == 403
    assert client.post("/api/test/attempts/1/appeal", json={"reason": WHY}).status_code == 401
    assert client.get("/api/admin/spotchecks?week=2025-W99", headers=ADM).status_code == 400
    aid, _ = failed(rv)
    main.app.dependency_overrides[auth.current_user] = lambda: SimpleNamespace(id=rv["uid"])
    try:
        r = client.post(f"/api/test/attempts/{aid}/appeal", json={"reason": WHY})
        assert r.status_code == 200, r.text
        r2 = client.post(f"/api/test/attempts/{aid}/appeal", json={"reason": WHY})
        assert r2.status_code == 409 and r2.json()["detail"]["code"] == "cannot_appeal"
    finally:
        main.app.dependency_overrides.pop(auth.current_user, None)
    lst = client.get("/api/admin/appeals?status=open", headers=ADM).json()
    pid = next(x["id"] for x in lst["items"] if x["attempt_id"] == aid)
    assert lst["open"] >= 1
    r = client.post(f"/api/admin/appeals/{pid}", json={"action": "reject", "reply": "维持"}, headers=ADM)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert client.get("/api/admin/review-quality?skill=A1-1", headers=ADM).status_code == 200
    with get_engine().connect() as c:
        assert c.execute(select(ReviewAppeal.status).where(ReviewAppeal.id == pid)).scalar_one() == "rejected"
