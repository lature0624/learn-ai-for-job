# 用途：M4-6 作品題人工評審測試（2026-12-01）：待評審列表（超時標紅、預檢狀態）、評審詳情（評分表、文件鏈接、AI 預檢疑點）、
#       評審輸入校驗、通過口徑（每條 ≥3 且成品都符合）、通過後重算階梯、考生端看不到預檢和評審人、每份只評一次、
#       等待評審不觸發 24 小時重測間隔且評審未通過從評審時間起算、未預檢也可評審（之後不再預檢）、後台接口鑑權與操作日誌。
#       沿用 test_grading 的測試用戶和題目（模板 TEST-m44-*、號碼 +86 199 0000 4401）；不調用真實模型。
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text, update
from test_grading import _row, env, fake, work_attempt  # noqa: F401 —— env 為 fixture

from pathpilot import attempts as att
from pathpilot import grading, quota, review
from pathpilot.db import get_engine
from pathpilot.models import TestAttempt, UserSkillStatus

ACTOR = "admin:pytest-m46"


def _n() -> int:
    with get_engine().connect() as c:
        return len(c.execute(select(grading.Skill.rubric).where(grading.Skill.code == "A1-1")).scalar_one())


def waiting(env, hours_ago: float = 0) -> int:
    """建一份已交卷、等待評審的作品題答卷（finished_at 為 hours_ago 小時前）。"""
    aid = work_attempt(env)
    t = att.now() - timedelta(hours=hours_ago)
    with get_engine().begin() as c:
        res = dict(c.execute(select(TestAttempt.result).where(TestAttempt.id == aid)).scalar_one())
        res.update({"pending_review": True, "reason": "已交卷，等待评审"})
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res, finished_at=t))
    return aid


def body(levels, deliv=(True, True), reason="依据", summary="总评"):
    return {"criteria": [{"no": i, "level": lv, "reason": reason} for i, lv in enumerate(levels, 1)],
            "deliverables": [{"no": i, "ok": ok, "reason": "" if ok else "不符"} for i, ok in enumerate(deliv, 1)],
            "summary": summary}


@pytest.fixture(autouse=True)
def _audit_cleanup():
    yield
    with get_engine().begin() as c:
        c.execute(text("DELETE FROM admin_audit_log WHERE actor LIKE '%pytest-m46%'"))


def test_pending_list_overdue_and_detail(env):
    a_old = waiting(env, hours_ago=80)
    a_new = waiting(env, hours_ago=1)
    assert grading.grade_one(get_engine(), a_new, fake([3] * _n(), deliv=[True, True]), env["root"]) == "prechecked"
    with get_engine().connect() as c:
        items = {x["id"]: x for x in review.pending(c)}
        assert items[a_old]["overdue"] is True and items[a_old]["precheck"] == "pending"
        assert items[a_new]["overdue"] is False and items[a_new]["precheck"] == "done"
        d = review.detail(c, a_new)
    assert len(d["rubric"]) == _n() and d["pending_review"] is True and d["precheck"]["state"] == "done"
    assert len(d["precheck"]["criteria"]) == _n() and "model" not in d["precheck"]
    assert [x["no"] for x in d["deliverables"]] == [1, 2]
    assert {f["role"] for f in d["files"]} == {"final", "process"} and any(f["url"] for f in d["files"])
    assert d["draft"]["note"].startswith("先定调性")
    with get_engine().connect() as c, pytest.raises(att.TestError) as e:
        review.detail(c, 10**9)
    assert e.value.code == 404


def test_validation(env):
    aid = waiting(env)
    n = _n()
    bad = [
        body([3] * (n - 1)),                        # 項數不符
        {**body([3] * n), "deliverables": [{"no": 1, "ok": True}]},  # 成品數不符
        body([3] * (n - 1) + [5]),                  # 級別超範圍
        body([3] * n, reason=""),                   # 理由缺
        body([3] * n, deliv=(True, False)) | {"deliverables": [{"no": 1, "ok": True}, {"no": 2, "ok": False}]},
        body([3] * n, summary=" "),                 # 總評缺
    ]
    for b in bad:
        with get_engine().begin() as c, pytest.raises(att.TestError) as e:
            review.submit(c, aid, b, ACTOR)
        assert e.value.code == 400
    with get_engine().begin() as c, pytest.raises(att.TestError):
        review.submit(c, aid, body([3] * n), ACTOR, reviewer_type="robot")
    assert _row(aid)["passed"] is None


def test_decide():
    c3 = [{"name": "a", "level": 3}, {"name": "b", "level": 4}]
    assert review.decide(c3, [{"no": 1, "ok": True}])[0] is True
    ok, why = review.decide([{"name": "a", "level": 2}], [{"no": 2, "ok": False}])
    assert ok is False and "a" in why and "成品 2" in why


def test_pass_recomputes_stage_and_hides_reviewer(env):
    aid = waiting(env)
    with get_engine().begin() as c:
        out = review.submit(c, aid, body([3] * _n()), ACTOR)
    assert out["passed"] is True and out["stage_change"]["after"] in ("passed_1", "platform_verified")
    r = _row(aid)
    assert r["passed"] is True and r["result"]["pending_review"] is False
    rv = r["result"]["review"]
    assert rv["reviewer"] == ACTOR and rv["reviewer_type"] == "admin" and rv["overdue"] is False
    with get_engine().connect() as c:
        pub = att.view(c, att.get(c, aid, env["uid"]))["result"]
        st = c.execute(select(UserSkillStatus.stage).where(UserSkillStatus.user_id == env["uid"],
                                                           UserSkillStatus.skill_code == "A1-1")).scalar_one()
        logs = c.execute(text("SELECT action, target FROM admin_audit_log WHERE actor = :a"), {"a": ACTOR}).all()
    assert st == out["stage_change"]["after"]
    assert "reviewer" not in pub["review"] and pub["review"]["criteria"][0]["level"] == 3
    assert pub["passed"] is True and pub["pending_review"] is False and "ai_precheck" not in pub
    assert ("review.submit", f"a{aid}") in [tuple(x) for x in logs]
    with get_engine().begin() as c, pytest.raises(att.TestError) as e:  # 每份只評一次
        review.submit(c, aid, body([1] * _n()), ACTOR)
    assert e.value.code == 409
    with get_engine().connect() as c:
        assert aid not in [x["id"] for x in review.pending(c)]


def test_admin_review_upgrades_to_verified(env):
    """M15-0d：管理員代評與同行同效——已到平台初評且有管理員評過的作品題 → 平台驗證；AI 評過的不算。"""
    from pathpilot import progress

    aid = waiting(env)
    with get_engine().begin() as c:
        assert progress.admin_reviewed(c, env["uid"], "A1-1") is False
        review.submit(c, aid, body([3] * _n()), ACTOR)
        assert progress.admin_reviewed(c, env["uid"], "A1-1") is True
    with get_engine().connect() as c, pytest.MonkeyPatch.context() as mp:  # 不提交：只驗證階梯計算
        mp.setattr(progress, "platform_stage", lambda *a: "passed_1")
        c.execute(text("UPDATE user_skill_status SET stage='passed_1' WHERE user_id=:u AND skill_code='A1-1'"), {"u": env["uid"]})
        assert progress.recompute(c, env["uid"], "A1-1")["after"] == "passed_1"  # 組合未滿足不跳級
        mp.setattr(progress, "platform_stage", lambda *a: "platform_initial")
        r = progress.recompute(c, env["uid"], "A1-1")
        assert r["after"] == "platform_verified" and r["after_name"] == "平台驗證" and r["upgraded"] is True
        c.rollback()


def test_cooldown_waits_for_review(env):
    aid = waiting(env, hours_ago=2)
    with get_engine().connect() as c:  # 等待評審：不算未通過，無重測間隔
        assert quota.status(c, env["uid"], "A1-1")["cooldown_until"] is None
    with get_engine().begin() as c:
        out = review.submit(c, aid, body([2] + [3] * (_n() - 1)), ACTOR)
    assert out["passed"] is False and out["stage_change"] is None
    with get_engine().connect() as c:
        cu = quota.status(c, env["uid"], "A1-1")["cooldown_until"]
    rv = datetime.fromisoformat(_row(aid)["result"]["review"]["reviewed_at"])
    assert cu and abs((datetime.fromisoformat(cu) - rv - timedelta(hours=quota.FAIL_COOLDOWN_H)).total_seconds()) < 2


def test_review_before_precheck_then_grader_skips(env):
    aid = waiting(env)
    with get_engine().begin() as c:
        review.submit(c, aid, body([4] * _n(), deliv=(True, False)), ACTOR)
    r = _row(aid)
    assert r["passed"] is False and r["result"]["pending_ai"] is False and "成品 2" in r["result"]["reason"]
    with get_engine().connect() as c:
        assert aid not in grading.pending_ids(c, 1000)
    assert grading.grade_one(get_engine(), aid, fake([3] * _n(), deliv=[True, True]), env["root"]) == "skip"


def test_admin_review_endpoints(env, monkeypatch):
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from pathpilot import main

    monkeypatch.setattr(grading.get_settings(), "ADMIN_TOKEN", SecretStr("test-admin-token-m46"))
    h = {"X-Admin-Token": "test-admin-token-m46", "X-Admin-Name": "pytest-m46"}
    cl = TestClient(main.app)
    aid = waiting(env, hours_ago=73)
    assert cl.get("/api/admin/reviews", headers={"X-Admin-Token": "wrong"}).status_code == 403
    assert cl.get("/api/admin/reviews", headers={**h, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
    r = cl.get("/api/admin/reviews", headers=h).json()
    assert r["hours"] == 72 and r["overdue"] >= 1 and aid in [x["id"] for x in r["items"]]
    assert cl.get(f"/api/admin/reviews/{aid}", headers=h).json()["id"] == aid
    assert cl.post(f"/api/admin/reviews/{aid}", headers=h, json=body([3])).status_code == 400
    ok = cl.post(f"/api/admin/reviews/{aid}", headers=h, json=body([3] * _n()))
    assert ok.status_code == 200 and ok.json()["passed"] is True
    assert _row(aid)["result"]["review"]["overdue"] is True
    assert cl.post(f"/api/admin/reviews/{aid}", headers=h, json=body([3] * _n())).status_code == 409


def test_admin_review_page_local_only(monkeypatch):
    """評審頁（M4-6b）：本機直連 200、noindex、不緩存、頁面不含口令；經反代 403；頁面調用的接口路徑與後端一致。"""
    from fastapi.testclient import TestClient

    from pathpilot import main

    monkeypatch.setattr(grading.get_settings(), "ADMIN_ALLOW_PROXY", False)
    cl = TestClient(main.app)
    r = cl.get("/api/admin/review")
    assert r.status_code == 200 and "作品題評審" in r.text and "noindex" in r.headers["x-robots-tag"]
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    assert "/api/admin/reviews" in r.text and "test-admin-token" not in r.text
    assert cl.get("/api/admin/review", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 403
