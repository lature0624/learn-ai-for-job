# 用途：M11-3 作答允許 AI 與 AI 協作記錄測試（2026-12-06）。
#       純函數（可填寫窗口、工具清單清洗）；保存校驗（空、超長、輪數、工具數）、只限本人、作廢不可填、交卷超 24 小時不可填；
#       保存不改分數（passed／result／precision 不變）；截圖（先存文字、類型、重新編碼 0600、最多 3 張、簽名鏈接、刪除）；
#       技能卡「AI 協作方式」只列已通過作答且不含原文，僱主視角同樣不含原文；題目說明（作答視圖 ai_policy）；
#       刪除整份記錄；注銷刪記錄和目錄；未登錄 401。
#       用真實 PostgreSQL；測試模板 TEST-m113-*、號碼 +86 199 0000 113x，結束時清理；媒體寫到臨時目錄。
from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from pathpilot import account, ai_logs, attempts, auth, card, main, mediagen
from pathpilot.db import get_engine
from pathpilot.models import AiLog, Question, QuestionTemplate, SmsCode, TestAttempt, User, UserPref

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000113{i}", f"+861990000113{i}") for i in range(1, 3)}
Q = "?script=hans"
OK = {"tools": ["DeepSeek", "豆包"], "rounds": 6, "human_fix": "AI 漏了右上角的错位，我对照规范手动补上",
      "log_text": "我：帮我看这张图有哪些排版问题\nAI：……"}


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m113")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m113%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m113%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m113%")))


@pytest.fixture(scope="module")
def png(tmp_path_factory) -> bytes:
    p = tmp_path_factory.mktemp("img") / "a.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=320x200", "-frames:v", "1", str(p)],
                   check=True)
    return p.read_bytes()


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """2 個登錄用戶；A1-1 建 1 道微驗證題；媒體目錄指向臨時目錄。"""
    _cleanup()
    monkeypatch.setattr(mediagen, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m113"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m113-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    with get_engine().begin() as c:
        c.execute(insert(QuestionTemplate).values(code="TEST-m113-m", skill_code="A1-1", kind="micro", qtype="work_brief",
                                                  title="t", time_limit_sec=600, variables={}, gen_instructions=""))
        qid = c.execute(insert(Question).values(template_code="TEST-m113-m", skill_code="A1-1", kind="micro",
                                                qtype="work_brief", variables={}, combo_key="TEST-m113-m",
                                                content={"stem": "找出问题"}, status="draft").returning(Question.id)).scalar_one()
    yield {"h": h, "uid": uid, "qid": qid, "root": tmp_path}
    _cleanup()


def _att(env, who="u1", status="submitted", passed=True, age_min=10) -> int:
    t = datetime.now(timezone.utc) - timedelta(minutes=age_min)
    with get_engine().begin() as c:
        return c.execute(TestAttempt.__table__.insert().values(
            user_id=env["uid"][who], question_id=env["qid"], skill_code="A1-1", kind="micro", qtype="work_brief",
            status=status, time_limit_sec=600, started_at=t, deadline_at=t + timedelta(seconds=600),
            finished_at=None if status == "active" else t + timedelta(seconds=300), answers={}, passed=passed,
            precision=0.9, recall=0.85, result={"passed": passed, "precision": 0.9}).returning(TestAttempt.id)).scalar_one()


def _put(h, aid, body=None):
    return client.put(f"/api/test/attempts/{aid}/ai-log" + Q, json=OK if body is None else body, headers=h)


def _shot(h, aid, data, name="a.png"):
    return client.post(f"/api/test/attempts/{aid}/ai-log/shots" + Q, files={"file": (name, data)}, headers=h)


# ---------------- 純函數 ----------------

def test_editable_and_clean_tools():
    t = datetime(2027, 1, 2, tzinfo=timezone.utc)
    assert ai_logs.editable("active", None, t)
    assert ai_logs.editable("submitted", t - timedelta(hours=23), t)
    assert not ai_logs.editable("submitted", t - timedelta(hours=25), t)
    assert not ai_logs.editable("expired", t - timedelta(minutes=1), t)
    assert ai_logs.clean_tools([" DeepSeek ", "deepseek", "", "豆包\x07", "x" * 30]) == ["DeepSeek", "豆包", "x" * 20]
    with pytest.raises(Exception):
        ai_logs.clean_tools(list("abcdef"))


# ---------------- 保存與校驗 ----------------

def test_save_validation_and_ownership(env):
    h1, h2 = env["h"]["u1"], env["h"]["u2"]
    aid = _att(env)
    assert client.get(f"/api/test/attempts/{aid}/ai-log").status_code == 401
    g = client.get(f"/api/test/attempts/{aid}/ai-log" + Q, headers=h1).json()
    assert g["editable"] is True and g["log"] is None and "可以使用 AI" in g["policy"] and "不影响分数" in g["note"]
    assert _put(h1, aid, {"tools": [], "human_fix": " ", "log_text": ""}).json()["detail"]["code"] == "empty"
    assert _put(h1, aid, {"tools": list("abcdef")}).json()["detail"]["code"] == "too_many_tools"
    assert _put(h1, aid, {"tools": ["x"], "human_fix": "字" * 301}).json()["detail"]["code"] == "fix_too_long"
    assert _put(h1, aid, {"tools": ["x"], "log_text": "字" * 20001}).json()["detail"]["code"] == "text_too_long"
    assert _put(h1, aid, {"tools": ["x"], "rounds": -1}).status_code == 422
    assert _put(h2, aid).status_code == 404  # 他人作答
    r = _put(h1, aid)
    assert r.status_code == 200, r.text
    log = r.json()["log"]
    assert log["tools"] == ["DeepSeek", "豆包"] and log["rounds"] == 6 and log["log_text"].startswith("我：")
    r = _put(h1, aid, {"tools": ["ChatGPT"], "rounds": None, "human_fix": "改了配色"})  # 覆蓋
    assert r.json()["log"]["tools"] == ["ChatGPT"] and r.json()["log"]["rounds"] is None
    with get_engine().connect() as c:
        assert c.execute(select(AiLog.id).where(AiLog.attempt_id == aid)).all().__len__() == 1


def test_window_expired_and_late(env):
    h = env["h"]["u1"]
    assert _put(h, _att(env, status="active", passed=None)).status_code == 200  # 作答中可填
    assert _put(h, _att(env, status="expired", passed=None)).json()["detail"]["code"] == "expired"
    late = _att(env, age_min=25 * 60)
    assert _put(h, late).json()["detail"]["code"] == "too_late"
    assert client.get(f"/api/test/attempts/{late}/ai-log" + Q, headers=h).json()["editable"] is False


def test_save_does_not_change_score(env):
    aid = _att(env, passed=False)
    with get_engine().connect() as c:
        before = c.execute(select(TestAttempt.passed, TestAttempt.result, TestAttempt.precision, TestAttempt.recall,
                                  TestAttempt.status).where(TestAttempt.id == aid)).one()
    assert _put(env["h"]["u1"], aid).status_code == 200
    with get_engine().connect() as c:
        after = c.execute(select(TestAttempt.passed, TestAttempt.result, TestAttempt.precision, TestAttempt.recall,
                                 TestAttempt.status).where(TestAttempt.id == aid)).one()
    assert tuple(before) == tuple(after)


# ---------------- 截圖 ----------------

def test_shots(env, png):
    h, h2 = env["h"]["u1"], env["h"]["u2"]
    aid = _att(env)
    assert _shot(h, aid, png).json()["detail"]["code"] == "no_log"
    _put(h, aid)
    assert _shot(h, aid, b"not an image at all", "a.txt").json()["detail"]["code"] == "bad_type"
    assert _shot(h2, aid, png).status_code == 404
    for _ in range(3):
        r = _shot(h, aid, png)
        assert r.status_code == 200, r.text
    assert _shot(h, aid, png).json()["detail"]["code"] == "shots_full"
    shots = r.json()["log"]["shots"]
    assert len(shots) == 3
    f = client.get(shots[0]["url"])
    assert f.status_code == 200 and f.content[:2] == b"\xff\xd8" and "no-store" in f.headers["cache-control"]
    assert client.get(shots[0]["url"].replace("sig=", "sig=0")).status_code == 403
    files = list((env["root"] / "ailog" / f"u{env['uid']['u1']}").glob("*.jpg"))
    assert len(files) == 3 and all(p.stat().st_mode & 0o777 == 0o600 for p in files)
    r = client.delete(f"/api/test/attempts/{aid}/ai-log/shots/0" + Q, headers=h)
    assert len(r.json()["log"]["shots"]) == 2
    assert len(list((env["root"] / "ailog" / f"u{env['uid']['u1']}").glob("*.jpg"))) == 2
    assert client.delete(f"/api/test/attempts/{aid}/ai-log/shots/5" + Q, headers=h).status_code == 404
    r = client.delete(f"/api/test/attempts/{aid}/ai-log" + Q, headers=h)  # 刪整份
    assert r.status_code == 200 and r.json()["log"] is None
    assert not list((env["root"] / "ailog" / f"u{env['uid']['u1']}").glob("*.jpg"))
    assert client.delete(f"/api/test/attempts/{aid}/ai-log" + Q, headers=h).status_code == 404


# ---------------- 技能卡與題目說明 ----------------

def test_card_ai_collab_and_policy(env):
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    ok = _att(env, passed=True, age_min=20)
    bad = _att(env, passed=False, age_min=10)
    _put(h, ok)
    _put(h, bad, {"tools": ["Kimi"], "human_fix": "未通过的这次"})
    with get_engine().begin() as c:
        c.execute(insert(UserPref).values(user_id=uid, routes=["A"], region="mainland"))
    with get_engine().connect() as c:
        me = card.mine(c, uid)
        a = attempts.view(c, dict(c.execute(select(TestAttempt.__table__).where(TestAttempt.id == ok)).mappings().one()))
    s = next(x for x in me["skills"] if x["code"] == "A1-1")
    assert len(s["ai_collab"]) == 1  # 只列已通過的作答
    col = s["ai_collab"][0]
    assert col["tools"] == ["DeepSeek", "豆包"] and col["rounds"] == 6 and "log_text" not in col
    emp = card.to_employer({**s, "stage": "passed_1"})
    assert emp["ai_collab"][0]["human_fix"].startswith("AI 漏了") and set(emp["ai_collab"][0]) == {
        "finished_at", "tools", "rounds", "human_fix"}
    assert "可以使用 AI" in a["ai_policy"]
    r = client.get("/api/me/card" + Q, headers=h)
    assert r.status_code == 200 and "log_text" not in r.text and "AI 漏了" in r.text


def test_account_delete_removes_logs(env, png):
    h, uid = env["h"]["u2"], env["uid"]["u2"]
    aid = _att(env, who="u2")
    _put(h, aid)
    assert _shot(h, aid, png).status_code == 200
    d = env["root"] / "ailog" / f"u{uid}"
    assert d.is_dir()
    with get_engine().begin() as c:
        stats = account.delete_account(c, uid, env["root"])
    assert stats["ai_logs"] == 1 and not d.exists()
    with get_engine().connect() as c:
        assert not c.execute(select(AiLog.id).where(AiLog.user_id == uid)).first()
