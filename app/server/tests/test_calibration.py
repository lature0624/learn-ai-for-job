# 用途：M6-2 評審員校準考核測試（2026-12-02，PRD F-REV-1／2）：打分純函數（偏差 ≤0.75、結論一致 ≥4/5）、
#       標定校準作品（須已評審、默認取原評審結果、可改寫、校驗、重複標定更新）、開考條件（須待校準、作品 ≥5、不抽本人作品）、
#       材料匿名（無 AI 預檢和原評審）、答卷校驗與回改、未答完不可交卷、通過→可接單、未通過 7 天後才可重考、
#       停用作品不再抽取、接口鑑權與路由。沿用 test_grading 的作品題（A1-1，號碼 +86 199 0000 4401）；評審員號碼 +86 199 0000 63xx。
from __future__ import annotations

import random
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, text, update
from test_grading import env, work_attempt  # noqa: F401 —— env 為 fixture

from pathpilot import auth, calibration, main, review, reviewers
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import CalibrationExam, ReviewerGrant, Skill, TestAttempt, User
from pathpilot.reviewers import ReviewerError

SK = "A1-1"
RV_PHONES = ["+8619900006301", "+8619900006302"]
ACTOR = "admin:pytest-m62"
TOKEN = "test-admin-token-m62"
ADM = {"X-Admin-Token": TOKEN, "X-Admin-Name": "pytest-m62"}
client = TestClient(main.app)


def _n() -> int:
    with get_engine().connect() as c:
        return len(c.execute(select(Skill.rubric).where(Skill.code == SK)).scalar_one())


def body(levels, deliv=(True, True), summary="总评"):
    return {"criteria": [{"no": i, "level": lv, "reason": "依据"} for i, lv in enumerate(levels, 1)],
            "deliverables": [{"no": i, "ok": ok, "reason": "" if ok else "不符"} for i, ok in enumerate(deliv, 1)],
            "summary": summary}


def reviewed(env, levels, deliv=(True, True)) -> int:
    """建一份已由管理員評審完的作品題答卷。"""
    aid = work_attempt(env)
    crit = [{"no": i, "name": f"c{i}", "level": lv, "reason": "r"} for i, lv in enumerate(levels, 1)]
    dv = [{"no": i, "name": "", "ok": ok, "reason": ""} for i, ok in enumerate(deliv, 1)]
    passed, _ = review.decide(crit, dv)
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(passed=passed, result={
            "passed": passed, "pending_review": False, "ai_precheck": {"summary": "AI 秘密"},
            "review": {"criteria": crit, "deliverables": dv, "summary": "s", "reviewer": "admin:x"}}))
    return aid


def _rv_cleanup():
    with get_engine().begin() as c:
        c.execute(delete(User).where(User.phone.in_(RV_PHONES)))
        c.execute(text("DELETE FROM admin_audit_log WHERE actor LIKE '%pytest-m62%'"))


@pytest.fixture()
def rv(env):
    """env（作品題答卷所屬用戶）＋ 評審員 r1（A1-1 種子、待校準）、r2（無授權）。"""
    _rv_cleanup()
    with get_engine().begin() as c:
        ids = [c.execute(User.__table__.insert().values(phone=p).returning(User.id)).scalar_one() for p in RV_PHONES]
        c.execute(ReviewerGrant.__table__.insert().values(user_id=ids[0], skill_code=SK, source="seed",
                                                          status="calibrating", note="t"))
    yield {**env, "r1": ids[0], "r2": ids[1]}
    _rv_cleanup()


def pool(env, k=6) -> list[int]:
    """標定 k 份校準作品：前 3 份通過（全 3 級），後面的不通過（第 1 條 1 級）。返回答卷 id。"""
    n, out = _n(), []
    for i in range(k):
        lv = [3] * n if i < 3 else [1] + [2] * (n - 1)
        aid = reviewed(env, lv)
        with get_engine().begin() as c:
            calibration.add_work(c, aid, ACTOR)
        out.append(aid)
    return out


def _std_answers(exam_id: int, uid: int, shift: int = 0) -> None:
    """按標準答案作答（shift 為每條級別偏移，夾在 1–4）。"""
    with get_engine().connect() as c:
        items = c.execute(select(CalibrationExam.items).where(CalibrationExam.id == exam_id)).scalar_one()
    for i, it in enumerate(items, 1):
        lv = [min(4, max(1, x + shift)) for x in it["std"]["criteria"]]
        with get_engine().begin() as c:
            calibration.answer(c, uid, exam_id, i, body(lv, it["std"]["deliverables"]))


def test_score_pure():
    std = {"criteria": [3, 3, 3], "deliverables": [True], "passed": True}
    items = [{"std": std}] * 5
    good = {str(i): {"criteria": [{"name": "", "level": 3}] * 3, "deliverables": [{"no": 1, "ok": True}]} for i in range(1, 6)}
    s = calibration.score(items, good)
    assert s == {"mad": 0.0, "agree": 5, "passed": True, "per": s["per"]} and all(p["agree"] for p in s["per"])
    # 每條偏 1 級 → 偏差 1.0 > 0.75 不通過（結論仍一致：4 級也通過）
    up = {k: {**v, "criteria": [{"name": "", "level": 4}] * 3} for k, v in good.items()}
    assert calibration.score(items, up)["passed"] is False
    # 2 份判不通過（1 條 2 級）→ 偏差 2/15≈0.13 但一致只有 3/5 → 不通過
    mix = dict(good)
    for k in ("1", "2"):
        mix[k] = {**good[k], "criteria": [{"name": "", "level": 2}] + [{"name": "", "level": 3}] * 2}
    s = calibration.score(items, mix)
    assert s["agree"] == 3 and s["mad"] < calibration.MAD_MAX and s["passed"] is False
    # 1 份不一致 → 4/5 通過
    mix.pop("2")
    mix["2"] = good["2"]
    assert calibration.score(items, mix)["passed"] is True


def test_add_work_rules(rv):
    n = _n()
    raw = work_attempt(rv)  # 未評審
    with get_engine().begin() as c, pytest.raises(ReviewerError) as e:
        calibration.add_work(c, raw, ACTOR)
    assert e.value.status == 409
    aid = reviewed(rv, [4] * n)
    with get_engine().begin() as c:
        w = calibration.add_work(c, aid, ACTOR, note="样例")
    assert w["std"]["criteria"] == [4] * n and w["std"]["passed"] is True and w["std"]["deliverables"] == [True, True]
    for bad in ({"criteria": [3] * (n - 1)}, {"criteria": [5] * n}, {"criteria": [3] * n, "deliverables": [True]}):
        with get_engine().begin() as c, pytest.raises(ReviewerError) as e:
            calibration.add_work(c, aid, ACTOR, bad)
        assert e.value.status == 400
    with get_engine().begin() as c:  # 改寫標準答案（成品 2 不符 → 不通過），同一答卷只一條
        w2 = calibration.add_work(c, aid, ACTOR, {"criteria": [3] * n, "deliverables": [True, False]})
        assert w2["id"] == w["id"] and w2["std"]["passed"] is False
        assert len([x for x in calibration.admin_works(c, SK)["items"] if x["attempt_id"] == aid]) == 1


def test_start_conditions_and_anonymous_material(rv):
    with get_engine().connect() as c:
        assert calibration.status(c, rv["r2"], SK)["can_start"] is False      # 無授權
        s = calibration.status(c, rv["r1"], SK)
    if s["can_start"]:
        pytest.skip("線上 A1-1 已有足夠校準作品，不適合本測試")
    assert "准备中" in s["reason"]
    aids = pool(rv, 6)
    # 作品作者本人即使有授權也抽不到自己的作品 → 不能開考
    with get_engine().begin() as c:
        c.execute(ReviewerGrant.__table__.insert().values(user_id=rv["uid"], skill_code=SK, source="seed",
                                                          status="calibrating", note="t"))
        assert calibration.status(c, rv["uid"], SK)["can_start"] is False
    with get_engine().begin() as c, pytest.raises(ReviewerError) as e:
        calibration.start(c, rv["r2"], SK)
    assert e.value.status == 403
    with get_engine().begin() as c:
        s = calibration.start(c, rv["r1"], SK, random.Random(1))
        again = calibration.start(c, rv["r1"], SK)
    assert s["exam"]["n"] == 5 and again["exam"]["id"] == s["exam"]["id"]
    with get_engine().connect() as c:
        items = c.execute(select(CalibrationExam.items).where(CalibrationExam.id == s["exam"]["id"])).scalar_one()
        assert {it["attempt_id"] for it in items} <= set(aids) and len({it["attempt_id"] for it in items}) == 5
        w = calibration.work(c, rv["r1"], s["exam"]["id"], 1)
        flat = repr(w)
        assert "AI 秘密" not in flat and "admin:x" not in flat and "precheck" not in w and "review" not in w
        assert len(w["rubric"]) == _n() and w["files"] and w["answer"] is None and w["unavailable"] is False
        with pytest.raises(ReviewerError):
            calibration.work(c, rv["r2"], s["exam"]["id"], 1)               # 別人的考核
        with pytest.raises(ReviewerError):
            calibration.work(c, rv["r1"], s["exam"]["id"], 6)


def test_pass_flow(rv):
    pool(rv, 5)
    with get_engine().begin() as c:
        eid = calibration.start(c, rv["r1"], SK, random.Random(2))["exam"]["id"]
    with get_engine().begin() as c, pytest.raises(ReviewerError) as e:
        calibration.answer(c, rv["r1"], eid, 1, body([3] * _n(), summary=" "))
    assert e.value.status == 400
    with get_engine().begin() as c:
        calibration.answer(c, rv["r1"], eid, 1, body([1] * _n()))            # 先亂填，之後回改
    with get_engine().begin() as c, pytest.raises(ReviewerError) as e:
        calibration.finish(c, rv["r1"], eid)
    assert e.value.status == 400 and "未评" in e.value.msg
    _std_answers(eid, rv["r1"])
    with get_engine().begin() as c:
        r = calibration.finish(c, rv["r1"], eid)
    assert r["passed"] is True and r["mad"] == 0 and r["agree"] == 5 and r["grant"]["status"] == "active"
    assert "std" not in repr(r)
    with get_engine().connect() as c:
        assert reviewers.is_active(c, rv["r1"], SK) is True
        s = calibration.status(c, rv["r1"], SK)
    assert s["can_start"] is False and s["last"]["status"] == "passed"
    with get_engine().begin() as c, pytest.raises(ReviewerError) as e:
        calibration.finish(c, rv["r1"], eid)
    assert e.value.status == 409


def test_fail_then_retry_after_7_days(rv):
    aids = pool(rv, 6)
    with get_engine().begin() as c:
        eid = calibration.start(c, rv["r1"], SK, random.Random(3))["exam"]["id"]
    _std_answers(eid, rv["r1"], shift=1)   # 每條高 1 級（夾頂），偏差 > 0.75
    with get_engine().begin() as c:
        r = calibration.finish(c, rv["r1"], eid)
    assert r["passed"] is False and r["retry_at"]
    with get_engine().connect() as c:
        s = calibration.status(c, rv["r1"], SK)
        assert s["can_start"] is False and "重考" in s["reason"] and reviewers.is_active(c, rv["r1"], SK) is False
    with get_engine().begin() as c:
        c.execute(update(CalibrationExam).where(CalibrationExam.id == eid).values(
            finished_at=calibration._now() - timedelta(days=calibration.RETRY_DAYS, minutes=1)))
        assert calibration.status(c, rv["r1"], SK)["can_start"] is True
        # 停用 2 份 → 只剩 4 份可用 → 不能開考
        works = {x["attempt_id"]: x["id"] for x in calibration.admin_works(c, SK)["items"]}
        for a in aids[:2]:
            calibration.set_work_active(c, works[a], False, ACTOR)
        assert calibration.status(c, rv["r1"], SK)["can_start"] is False


def test_endpoints(rv, monkeypatch):
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(TOKEN))
    assert client.get("/api/admin/calibration/works").status_code == 403
    aids = [reviewed(rv, [3] * _n()) for _ in range(5)]
    for a in aids:
        r = client.post("/api/admin/calibration/works", json={"attempt_id": a, "note": "n"}, headers=ADM)
        assert r.status_code == 200, r.text
    assert client.get(f"/api/admin/calibration/works?skill={SK}", headers=ADM).json()["usable"][SK] >= 5
    main.app.dependency_overrides[auth.current_user] = lambda: SimpleNamespace(id=rv["r1"])
    try:
        assert client.get(f"/api/me/reviewer/{SK}/calibration").json()["can_start"] is True
        eid = client.post(f"/api/me/reviewer/{SK}/calibration").json()["exam"]["id"]
        assert client.post(f"/api/me/calibration/{eid}/finish").json()["detail"]["code"] == "incomplete"
        for i in range(1, 6):
            assert client.get(f"/api/me/calibration/{eid}/{i}").status_code == 200
            r = client.post(f"/api/me/calibration/{eid}/{i}", json=body([3] * _n()))
            assert r.status_code == 200, r.text
        r = client.post(f"/api/me/calibration/{eid}/finish")
        assert r.status_code == 200 and r.json()["passed"] is True
    finally:
        main.app.dependency_overrides.pop(auth.current_user, None)
    ex = client.get(f"/api/admin/calibration/exams?skill={SK}", headers=ADM).json()["items"]
    assert any(x["id"] == eid and x["status"] == "passed" for x in ex)
    wid = client.get(f"/api/admin/calibration/works?skill={SK}", headers=ADM).json()["items"][0]["id"]
    assert client.post(f"/api/admin/calibration/works/{wid}", json={"active": False}, headers=ADM).json()["active"] is False
