# 用途：M11-2 純 AI 基線測試（2026-12-06）：通過線計算、模型輸出整理、跑基線寫回（強 AI 降練習題／弱 AI 不抬線／
#       中等 AI 抬線）、主模型失敗換備用、全部失敗記錯誤、預算擋下、排隊與取件、上線閘（沒基線不下發、練習題不下發）、
#       交卷按抬高後的通過線判分、後台接口。用真實 PostgreSQL；模板 TEST-m112-*，假評分器不調真實模型。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select

from pathpilot import attempts as att
from pathpilot import baseline, budget, finderr, grading, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, GenUsage, Question, QuestionMedia, QuestionTemplate

client = TestClient(main.app)
TPL = "TEST-m112-img"
TPL_FIX = "TEST-m112-fix"
ACTOR = "test-m112"
BOX = [0.4, 0.4, 0.2, 0.2]  # 每項的真實錯誤都在這裡；中心 (0.5, 0.5)
ERR_ITEMS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)  # 10 項各 1 處錯


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(Question).where(Question.template_code.like("TEST-m112%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m112%")))
        c.execute(delete(GenUsage).where(GenUsage.purpose == "baseline", GenUsage.ref.like("q%"),
                                         GenUsage.model.like("fake-%")))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.like(f"%{ACTOR}%")))


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """1 道就緒找錯題（10 項圖片，每項 1 處錯）＋1 道非找錯題；題圖為臨時文件，image_jpeg 換成讀文件名。"""
    _cleanup()
    s = get_settings()
    monkeypatch.setattr(s, "BASELINE_MODEL", "fake-strong")
    monkeypatch.setattr(s, "VISION_MODEL", "fake-main")
    monkeypatch.setattr(s, "VISION_MODEL_FAST", "fake-backup")
    monkeypatch.setattr(grading, "image_jpeg", lambda p: p.name.encode())  # 「圖片」內容＝文件名，假評分器據此知道是第幾項
    monkeypatch.setattr(budget, "check", lambda c, p: {"level": "ok"})
    real = baseline.eligible_cond  # 2026-12-13：只取本測試的題，不拿題庫真題跑（會多出大量無關調用）
    monkeypatch.setattr(baseline, "eligible_cond", lambda: real() & Question.template_code.like("TEST-m112%"))
    with get_engine().begin() as c:
        for code, qt in ((TPL, "find_errors"), (TPL_FIX, "fix_script")):
            c.execute(QuestionTemplate.__table__.insert().values(
                code=code, skill_code="A1-3", kind="micro", qtype=qt, title="基線測試", time_limit_sec=300,
                variables={}, gen_instructions="t", needs_media=qt == "find_errors", active=True))
        qid = c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code="A1-3", kind="micro", qtype="find_errors", variables={}, combo_key="b0",
            content={"stem": "找失真"}, status="approved", media_status="ready", gen_model="fake").returning(Question.id)).scalar_one()
        fix = c.execute(Question.__table__.insert().values(
            template_code=TPL_FIX, skill_code="A1-3", kind="micro", qtype="fix_script", variables={}, combo_key="b1",
            content={}, status="approved", media_status="none", gen_model="fake").returning(Question.id)).scalar_one()
        for i in range(1, 11):
            rel = f"qbank/q{qid}/{i:02d}.png"
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / rel).write_bytes(b"x")
            c.execute(QuestionMedia.__table__.insert().values(
                question_id=qid, item_no=i, media_type="image", file_rel=rel, width=100, height=100, status="annotated",
                annotations=[{"id": "e1", "category": "手指", "box": BOX, "t": None, "note": ""}] if i in ERR_ITEMS else []))
    yield {"qid": qid, "fix": fix, "root": tmp_path}
    _cleanup()


def grader_finding(n_found: int, calls: list | None = None, fail_models: tuple = ()):
    """假評分器：前 n_found 項圈中錯誤，其餘項不圈。"""
    def g(model, system, text, imgs):
        if calls is not None:
            calls.append(model)
        if model in fail_models:
            raise RuntimeError("模型不可用")
        no = int(imgs[0].decode().split(".")[0])
        marks = [{"x": 0.5, "y": 0.5, "category": "手指"}] if no <= n_found else []
        return {"out": {"marks": marks}, "tokens": 100, "model": model}
    return g


def _q(qid):
    with get_engine().connect() as c:
        return c.execute(select(Question.ai_baseline, Question.practice_only).where(Question.id == qid)).one()


# ---------------- 純函數 ----------------

def test_decide_and_pass_line():
    assert baseline.decide(0.0, 0.8) == (0.8, False)
    assert baseline.decide(0.75, 0.8) == (0.85, False)
    assert baseline.decide(0.8, 0.8) == (0.9, True)  # 基線 ≥ 原通過線 → 練習題
    assert baseline.decide(0.95, 0.8) == (1.0, True)  # 上限 1.0
    assert baseline.pass_line("find_errors", {}) == 0.8
    assert baseline.pass_line("find_errors", None) == 0.8
    assert baseline.pass_line("find_errors", {"best": 0.7, "margin": 0.1}) == 0.8
    assert baseline.pass_line("find_errors", {"best": 0.75}) == 0.85
    assert baseline.pass_line("fix_script", {"best": 0.9}) is None  # 不設基線的題型


def test_clean_marks_and_prompt():
    cats = finderr.categories_for("A1-3")
    out = {"marks": [{"x": 1.5, "y": -0.2, "category": "亂寫"}, {"x": "bad"}, "x"] + [{"x": 0.1, "y": 0.1}] * 9}
    ms = baseline.clean_marks(out, cats, None)
    assert ms[0] == {"x": 1.0, "y": 0.0, "category": cats[0]} and len(ms) == finderr.MAX_MARKS_PER_ITEM
    assert finderr.validate_answers({1: ms}, {1}, "image", cats) == []
    vs = baseline.clean_marks({"marks": [{"x": 0.2, "y": 0.3, "frame": 9, "category": "畫面閃爍"}]},
                              finderr.categories_for("B1-4"), [0.5, 2.0, 3.5])
    assert vs[0]["t"] == 3.5 and vs[0]["category"] == "畫面閃爍"
    with pytest.raises(grading.GradeFormatError):
        baseline.clean_marks({"foo": 1}, cats, None)
    assert "frame" in baseline.fe_prompt(cats, [0.5, 1.0]) and "frame" not in baseline.fe_prompt(cats, None)
    assert baseline._frame_times(5.0, 3) == [0.5, 2.5, 4.5]


def test_finderr_score_line():
    """抬高後的通過線：查準查全 0.8 在原線通過、在 0.9 線不通過；thresholds 反映實際線。"""
    truth = {i: [{"id": "e", "category": "手指", "box": BOX, "t": None}] for i in range(1, 11)}
    ans = {i: [{"x": 0.5, "y": 0.5, "category": "手指"}] for i in range(1, 9)} | {9: [{"x": 0.05, "y": 0.05, "category": "手指"}],
                                                                                10: [{"x": 0.05, "y": 0.05, "category": "手指"}]}
    assert finderr.score(truth, ans)["passed"]
    r = finderr.score(truth, ans, line=0.9)
    assert not r["passed"] and r["thresholds"] == {"precision": 0.9, "recall": 0.9}
    assert finderr.score(truth, ans, line=0.5)["thresholds"]["precision"] == 0.8  # 不會低於原線


# ---------------- 跑基線 ----------------

def test_strong_ai_demotes_to_practice(env):
    calls = []
    nb = baseline.run_question(get_engine(), env["qid"], actor=ACTOR, grader=grader_finding(10, calls), media_root=env["root"])
    assert len(calls) == 30 and set(calls) == {"fake-strong"}  # 3 次 × 10 項，用基線模型
    assert nb["best"] == 1.0 and nb["line"] == 1.0 and nb["practice"] and len(nb["runs"]) == 3
    b, practice = _q(env["qid"])
    assert practice and b["model"] == "fake-strong"
    with get_engine().connect() as c:
        n = c.execute(select(GenUsage.id).where(GenUsage.purpose == "baseline", GenUsage.ref.like(f"q{env['qid']}#%"))).all()
        acts = set(c.execute(select(AdminAuditLog.action).where(AdminAuditLog.actor == ACTOR)).scalars())
    assert len(n) == 30 and "baseline.run" in acts


def test_weak_and_medium_ai(env):
    nb = baseline.run_question(get_engine(), env["qid"], actor=ACTOR, grader=grader_finding(0), media_root=env["root"])
    assert nb["best"] == 0.0 and nb["line"] == 0.8 and not nb["practice"]
    nb = baseline.run_question(get_engine(), env["qid"], actor=ACTOR, grader=grader_finding(7), media_root=env["root"])
    assert nb["best"] == 0.7 and nb["line"] == 0.8  # 0.7＋0.1
    assert not _q(env["qid"])[1]


def test_backup_model_and_total_failure(env):
    calls = []
    nb = baseline.run_question(get_engine(), env["qid"], actor=ACTOR, media_root=env["root"],
                               grader=grader_finding(5, calls, fail_models=("fake-strong",)))
    assert nb["best"] == 0.5 and calls.count("fake-strong") == 30 and calls.count("fake-main") == 30
    before = _q(env["qid"])[0]
    nb = baseline.run_question(get_engine(), env["qid"], actor=ACTOR, media_root=env["root"],
                               grader=grader_finding(5, fail_models=("fake-strong", "fake-main")))
    assert nb["error"].startswith("第 1 項模型作答失敗") and nb["tries"] == 1
    b, practice = _q(env["qid"])
    assert b["best"] == before["best"] and not practice  # 失敗不改原有分數
    with get_engine().connect() as c:
        fails = c.execute(select(GenUsage.id).where(GenUsage.purpose == "baseline", GenUsage.ok.is_(False),
                                                    GenUsage.ref == f"q{env['qid']}#1")).all()
    assert len(fails) >= 2


def test_missing_media_and_wrong_qtype(env):
    (env["root"] / f"qbank/q{env['qid']}/03.png").unlink()
    nb = baseline.run_question(get_engine(), env["qid"], actor=ACTOR, grader=grader_finding(10), media_root=env["root"])
    assert "第 3 項題圖文件缺失" in nb["error"]
    with pytest.raises(ValueError):
        baseline.run_question(get_engine(), env["fix"], actor=ACTOR, grader=grader_finding(10))


def test_budget_blocked(env, monkeypatch):
    def blocked(c, p):
        assert p == "baseline"
        raise budget.BudgetBlocked(p, "near", budget.USER_MSG[p])
    monkeypatch.setattr(budget, "check", blocked)
    calls = []
    with get_engine().begin() as c:
        baseline.queue(c, env["qid"], ACTOR)
    out = baseline.run_due(get_engine(), grader=grader_finding(10, calls), media_root=env["root"])
    assert any(o.get("id") == env["qid"] and "blocked" in o for o in out) and calls == []
    assert "queued_at" in _q(env["qid"])[0]  # 仍在排隊


def test_queue_and_due(env):
    eng = get_engine()
    with eng.connect() as c:
        assert env["qid"] in baseline.due_ids(c, 100)  # 就緒、沒基線 → 自動取件
    baseline.run_question(eng, env["qid"], actor=ACTOR, grader=grader_finding(0), media_root=env["root"])
    with eng.connect() as c:
        assert env["qid"] not in baseline.due_ids(c, 100)  # 已有基線
    with eng.begin() as c:
        baseline.queue(c, env["qid"], ACTOR)
        assert env["qid"] in baseline.due_ids(c, 100)
        with pytest.raises(ValueError):
            baseline.queue(c, env["fix"], ACTOR)
    out = baseline.run_due(eng, limit=100, grader=grader_finding(3), media_root=env["root"])
    assert any(o["id"] == env["qid"] and o["best"] == 0.3 for o in out)
    assert "queued_at" not in _q(env["qid"])[0]
    with eng.begin() as c:  # 自動取件失敗滿 3 次不再自動跑
        c.execute(Question.__table__.update().where(Question.id == env["qid"]).values(ai_baseline={"tries": 3, "error": "x"}))
    with eng.connect() as c:
        assert env["qid"] not in baseline.due_ids(c, 100)


def test_serving_gate_and_finish_line(env, monkeypatch):
    """上線閘：沒基線不下發；有基線可下發；練習題不下發。"""
    monkeypatch.setattr(baseline, "REQUIRE_BASELINE", True)
    eng = get_engine()
    with eng.connect() as c:
        assert env["qid"] not in att.candidate_questions(c, -1, "A1-3", ("micro",))
    baseline.run_question(eng, env["qid"], actor=ACTOR, grader=grader_finding(7), media_root=env["root"])
    with eng.connect() as c:
        assert env["qid"] in att.candidate_questions(c, -1, "A1-3", ("micro",))
        assert env["fix"] not in att.candidate_questions(c, -1, "A1-3", ("micro",))  # fix_script 未開放（與基線無關）
    baseline.run_question(eng, env["qid"], actor=ACTOR, grader=grader_finding(9), media_root=env["root"])
    with eng.connect() as c:
        assert env["qid"] not in att.candidate_questions(c, -1, "A1-3", ("micro",))
        n_practice = att.skill_question_count(c, "A1-3")
    monkeypatch.setattr(baseline, "REQUIRE_BASELINE", False)
    with eng.begin() as c:
        c.execute(Question.__table__.update().where(Question.id == env["qid"]).values(practice_only=False))
    with eng.connect() as c:
        assert att.skill_question_count(c, "A1-3") == n_practice + 1


def test_admin_endpoints(env, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_TOKEN", SecretStr("test-admin-token-m112"))
    monkeypatch.setattr(s, "ADMIN_ALLOW_PROXY", False)
    h = {"X-Admin-Token": "test-admin-token-m112", "X-Admin-Name": ACTOR}
    real = baseline.eligible_cond
    monkeypatch.setattr(baseline, "eligible_cond", lambda: real() & (Question.template_code == TPL))  # 不把線上真題排隊
    assert client.post(f"/api/admin/qbank/questions/{env['qid']}/baseline").status_code == 403
    r = client.post(f"/api/admin/qbank/questions/{env['qid']}/baseline", headers=h)
    assert r.status_code == 200 and "queued_at" in r.json()["ai_baseline"]
    assert client.post(f"/api/admin/qbank/questions/{env['fix']}/baseline", headers=h).status_code == 400
    assert client.post("/api/admin/qbank/questions/999999999999/baseline", headers=h).status_code == 404
    r = client.post("/api/admin/qbank/baseline/requeue-all", headers=h)
    assert r.status_code == 200 and r.json()["queued"] >= 1
    q = client.get(f"/api/admin/qbank/questions?template_code={TPL}", headers=h).json()["items"][0]
    assert "ai_baseline" in q and q["practice_only"] is False
