# 用途：M11-5（b）固件題接入作答流程測試（2026-12-06）：種子建題（pending、冪等）、開關關不下發、開題下發題面不含 seed、
#       草稿、試運行（公開樣例、限次）、交卷（隱藏輸入判分、只能交 1 次、錯誤代碼未通過）、finish 用草稿判分、
#       grading 中斷恢復、純 AI 基線 firmware 登記（假模型）。
#       用真實 PostgreSQL；模板 TEST-m115-*、號碼 +86 199 0000 35xx，結束時清理。需要 g++ 與 bwrap。
from __future__ import annotations

import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import attempts as att
from pathpilot import auth, baseline, fw_attempts, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import Question, QuestionTemplate, SmsCode, TestAttempt, User

pytestmark = pytest.mark.skipif(not (shutil.which("g++") and shutil.which("bwrap")), reason="需要 g++ 與 bwrap")

client = TestClient(main.app)
PHONES = {"u1": ("19900003501", "+8619900003501"), "u2": ("19900003502", "+8619900003502")}
PREFIX = "TEST-m115-FW"
SKILL = "A1-3"  # 測試借用現有技能（路線 C 技能未建）
REF = Path(__file__).parent / "fwsim_ref"
ALARM_OK = (REF / "alarm_ok.ino").read_text(encoding="utf-8")
BUTTON_OK = (REF / "button_ok.ino").read_text(encoding="utf-8")
WRONG = 'void setup(){ Serial.begin(115200); Serial.println("READY"); }\nvoid loop(){ delay(100); }\n'


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m115")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m115%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m115%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m115%")))


@pytest.fixture()
def env(monkeypatch):
    """開關打開；兩道固件題（已審核）、2 個登錄用戶。"""
    _cleanup()
    monkeypatch.setattr(main, "TEST_QUOTA", None)
    st = get_settings().model_copy(update={"TEST_FIRMWARE_OPEN": True})
    monkeypatch.setattr(att, "get_settings", lambda: st)
    with get_engine().begin() as c:
        qids = fw_attempts.seed_questions(c, SKILL, actor="test", prefix=PREFIX)
        c.execute(update(Question).where(Question.id.in_(qids)).values(status="approved"))
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    toks = {}
    for key, (p, e) in PHONES.items():
        h = {"CF-Connecting-IP": "test-m115"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=h).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m115-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=h)
        toks[key] = {"Authorization": f"Bearer {r.json()['token']}"}
    yield {"qids": qids, "h": toks}
    _cleanup()


def _start(h):
    r = client.post("/api/test/start", json={"skill_code": SKILL}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["attempt"]


def _ok_code(a):
    return ALARM_OK if "传感器" in a["title"] else BUTTON_OK


def test_seed_idempotent_pending():
    _cleanup()
    try:
        with get_engine().begin() as c:
            a = fw_attempts.seed_questions(c, SKILL, prefix=PREFIX)
            b = fw_attempts.seed_questions(c, SKILL, prefix=PREFIX)
            assert a == b and len(a) == 2
            st = set(c.execute(select(Question.status).where(Question.id.in_(a))).scalars())
            assert st == {"pending"}
            with pytest.raises(ValueError):
                fw_attempts.seed_questions(c, "ZZ-404", prefix=PREFIX)
    finally:
        _cleanup()


def test_closed_flag_not_served(env, monkeypatch):
    monkeypatch.setattr(att, "get_settings", lambda: get_settings())  # 開關關
    with get_engine().connect() as c:
        assert not set(env["qids"]) & set(att.candidate_questions(c, 0, SKILL))


def test_view_draft_sample_submit(env):
    h = env["h"]["u1"]
    a = _start(h)
    assert a["qtype"] == "firmware" and a["firmware"]["samples_left"] == fw_attempts.SAMPLE_MAX
    assert "setup" in a["firmware"]["starter"] and "seed" not in str(a["firmware"]).lower()
    aid = a["id"]
    r = client.put(f"/api/test/attempts/{aid}/fw-draft", json={"code": "// 草稿"}, headers=h)
    assert r.status_code == 200 and r.json()["attempt"]["firmware"]["code"] == "// 草稿"
    # 試運行：編譯錯誤
    r = client.post(f"/api/test/attempts/{aid}/fw-run", json={"code": "void setup( {"}, headers=h)
    assert r.status_code == 200 and r.json()["sample"]["compiled"] is False
    # 試運行：正確代碼通過公開樣例，有串口回顯
    r = client.post(f"/api/test/attempts/{aid}/fw-run", json={"code": _ok_code(a)}, headers=h)
    sm = r.json()["sample"]
    assert sm["compiled"] and sm["ok"] and sm["lines"]
    assert r.json()["samples_left"] == fw_attempts.SAMPLE_MAX - 2
    # 他人不可操作
    assert client.post(f"/api/test/attempts/{aid}/fw-run", json={"code": WRONG}, headers=env["h"]["u2"]).status_code == 404
    # 交卷：正確代碼全部隱藏組通過
    r = client.post(f"/api/test/attempts/{aid}/fw-submit", json={"code": _ok_code(a)}, headers=h)
    assert r.status_code == 200, r.text
    res = r.json()["attempt"]["result"]
    assert res["passed"] is True and res["passed_cases"] == res["n_cases"] == 5
    # 只能交 1 次
    assert client.post(f"/api/test/attempts/{aid}/fw-submit", json={"code": WRONG}, headers=h).status_code == 409
    assert client.post(f"/api/test/attempts/{aid}/fw-run", json={"code": WRONG}, headers=h).status_code == 409


def test_wrong_code_fails_and_finish_uses_draft(env):
    h = env["h"]["u1"]
    a = _start(h)
    client.put(f"/api/test/attempts/{a['id']}/fw-draft", json={"code": WRONG}, headers=h)
    r = client.post(f"/api/test/attempts/{a['id']}/finish", headers=h)
    assert r.status_code == 200, r.text
    res = r.json()["attempt"]["result"]
    assert res["passed"] is False and res["compiled"] is True and res["passed_cases"] < 5
    assert all("msg" in x for x in res["cases"])


def test_sample_limit(env, monkeypatch):
    h = env["h"]["u1"]
    a = _start(h)
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(answers={"samples": fw_attempts.SAMPLE_MAX}))
    r = client.post(f"/api/test/attempts/{a['id']}/fw-run", json={"code": WRONG}, headers=h)
    assert r.status_code == 429


def test_recover_stuck_grading(env, monkeypatch):
    h = env["h"]["u1"]
    a = _start(h)
    old = (att.now() - timedelta(seconds=600)).isoformat()
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(status="grading", answers={"grading_at": old}))
    r = client.get(f"/api/test/attempts/{a['id']}", headers=h)
    assert r.json()["attempt"]["status"] == "active"


def test_baseline_firmware(env, monkeypatch):
    qid = env["qids"][0]
    with get_engine().connect() as c:
        task = c.execute(select(Question.content).where(Question.id == qid)).scalar_one()["task"]
    good = ALARM_OK if task == "fw_sensor_alarm" else BUTTON_OK
    calls = []

    def fake_llm(system, user):
        calls.append(1)
        return {"code": WRONG if len(calls) < 3 else good}, 100, "fake-ds"

    monkeypatch.setattr(baseline, "FW_LLM", fake_llm)
    monkeypatch.setattr(baseline.budget, "check", lambda c, p: {})
    nb = baseline.run_question(get_engine(), qid, actor="test")
    assert len(nb["runs"]) == 3 and nb["best"] == 1.0 and nb["practice"] is True and nb["line"] == 1.0
    with get_engine().connect() as c:
        assert c.execute(select(Question.practice_only).where(Question.id == qid)).scalar_one() is True
        assert qid in list(c.execute(select(Question.id).where(baseline.eligible_cond(), Question.id == qid)).scalars())
