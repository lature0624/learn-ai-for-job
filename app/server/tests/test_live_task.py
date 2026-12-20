# 用途：M11-7 實物現場題測試（2026-12-07）：參數與挑戰碼確定且按作答不同、種子冪等 pending、開關關不下發、
#       作答視圖（題面、挑戰碼、不含參考值）、成品只收 1 段視頻、機器檢查（時長、讀數、元數據疑點只給評審員）、
#       交卷待評審、AI 初判材料（首尾幀＋挑戰碼）、評審表用本題 rubric（管理員評審通過）。
#       用真實 PostgreSQL；模板 TEST-m117-*、號碼 +86 199 0000 37xx，結束時清理。需要 ffmpeg。
from __future__ import annotations

import io
import shutil
import subprocess
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import attempts as att
from pathpilot import auth, grading, live_task, main, mediagen, review
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import Question, QuestionTemplate, SmsCode, TestAttempt, User

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="需要 ffmpeg")

client = TestClient(main.app)
PHONES = {"u1": ("19900003701", "+8619900003701"), "u2": ("19900003702", "+8619900003702")}
PREFIX = "TEST-m117"
SKILL = "A1-3"  # 借用現有技能（路線 C 技能未建）


def _video(path, sec: float, creation: str | None = None) -> bytes:
    """生成 sec 秒的小 mp4；可寫入元數據創建時間。"""
    args = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=s=160x120:r=5:d={sec}",
            "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast"]
    if creation:
        args += ["-metadata", f"creation_time={creation}"]
    subprocess.run(args + [str(path)], check=True, capture_output=True, timeout=120)
    return path.read_bytes()


@pytest.fixture(scope="module")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("m117")
    return {"ok": _video(d / "ok.mp4", 65), "short": _video(d / "short.mp4", 5),
            "old": _video(d / "old.mp4", 65, "2020-01-01T00:00:00Z")}


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m117")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like(f"{PREFIX}%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like(f"{PREFIX}%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like(f"{PREFIX}%")))


def _seed(tasks):
    with get_engine().begin() as c:
        qids = live_task.seed_questions(c, SKILL, actor="test", tasks=tasks, prefix=PREFIX)
        c.execute(update(Question).where(Question.id.in_(qids)).values(status="approved"))
    return qids


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """現場題開關打開、媒體目錄指向臨時目錄、2 個登錄用戶。"""
    _cleanup()
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(mediagen, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(main, "TEST_QUOTA", None)
    st = get_settings().model_copy(update={"TEST_LIVE_OPEN": True})
    monkeypatch.setattr(att, "get_settings", lambda: st)
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    toks = {}
    for key, (p, e) in PHONES.items():
        h = {"CF-Connecting-IP": "test-m117"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=h).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m117-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=h)
        toks[key] = {"Authorization": f"Bearer {r.json()['token']}"}
    yield {"h": toks, "root": tmp_path}
    _cleanup()


def _start(h):
    r = client.post("/api/test/start", json={"skill_code": SKILL}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["attempt"]


def _up(aid, h, data, role="final", name="v.mp4"):
    return client.post(f"/api/test/attempts/{aid}/uploads", files={"file": (name, io.BytesIO(data))},
                       data={"role": role}, headers=h)


def _note(aid, h, note):
    return client.put(f"/api/test/attempts/{aid}/draft", json={"note": note}, headers=h)


# ---------------- 純函數 ----------------

def test_params_and_code_deterministic_and_vary():
    for key, t in live_task.TASKS.items():
        a, b = {"id": 101}, {"id": 102}
        c = live_task.content_for(key)
        i1, i1b = live_task.instance(a, c), live_task.instance(dict(a), c)
        assert i1 == i1b  # 同一作答重算一致
        assert len(i1["code"]) == 4 and set(i1["code"]) <= set(live_task.CODE_ALPHABET)
        assert i1["statement"] and i1["expect"].startswith("参考")
        assert len(c["rubric"]) == 5 and c["rubric"][:2] == live_task.COMMON_RUBRIC
    codes = {live_task.challenge_code(i) for i in range(1, 60)}
    assert len(codes) > 50  # 挑戰碼按作答不同
    ps = {str(live_task.TASKS["led_gpio_current"].make_params(live_task.attempt_seed(i))) for i in range(1, 40)}
    assert len(ps) > 10
    p = live_task.TASKS["led_gpio_current"].make_params(live_task.attempt_seed(7))
    assert p["from_gpio"] != p["to_gpio"]
    assert live_task.task_of({"task": "led_gpio_current"}) is None  # 沒有 live 標記不算現場題


def test_seed_idempotent_pending():
    _cleanup()
    try:
        with get_engine().begin() as c:
            a = live_task.seed_questions(c, SKILL, prefix=PREFIX)
            b = live_task.seed_questions(c, SKILL, prefix=PREFIX)
            assert a == b and len(a) == len(live_task.TASKS)
            rows = c.execute(select(Question.status, Question.kind, Question.qtype).where(Question.id.in_(a))).all()
            assert {tuple(r) for r in rows} == {("pending", "work", "live_task")}
            with pytest.raises(ValueError):
                live_task.seed_questions(c, "ZZ-404", prefix=PREFIX)
    finally:
        _cleanup()


def test_closed_flag_not_served(env, monkeypatch):
    qids = _seed(None)
    monkeypatch.setattr(att, "get_settings", lambda: get_settings())  # 開關關
    with get_engine().connect() as c:
        assert not set(qids) & set(att.candidate_questions(c, 0, SKILL))


# ---------------- 作答流程 ----------------

def test_view_upload_rules_and_submit(env, vids):
    _seed(["led_gpio_current"])
    h = env["h"]["u1"]
    a = _start(h)
    aid, lv = a["id"], a["live"]
    assert a["qtype"] == "live_task" and lv["code"] == live_task.challenge_code(aid)
    assert f"GPIO {lv['params']['to_gpio']}" in lv["statement"] and "expect" not in lv
    assert a["rubric"] == lv["rubric"] and len(lv["rules"]) >= 3
    # 成品只收視頻；圖片作成品拒收
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=64x48", "-frames:v", "1",
                        "-f", "mjpeg", "-"], capture_output=True, check=True)
    assert _up(aid, h, r.stdout, name="a.jpg").status_code == 415
    assert _up(aid, h, r.stdout, role="process", name="a.jpg").status_code == 200  # 讀數照片作過程文件
    # 太短：上傳可以，交卷機器檢查不過 → 未通過
    assert _up(aid, h, vids["short"]).status_code == 200
    assert _up(aid, h, vids["ok"]).status_code == 409  # 只能 1 段
    assert _note(aid, h, "4.1 mA").status_code == 200
    r = client.post(f"/api/test/attempts/{aid}/finish", headers=h)
    assert r.status_code == 200, r.text
    res = r.json()["attempt"]["result"]
    assert res["passed"] is False and "时长" in res["reason"]


def test_submit_pending_review_flags_precheck_and_review(env, vids, monkeypatch):
    _seed(["divider_measure"])
    h = env["h"]["u1"]
    a = _start(h)
    aid = a["id"]
    assert _up(aid, h, vids["old"]).status_code == 200
    r = client.post(f"/api/test/attempts/{aid}/finish", headers=h)
    assert r.json()["attempt"]["result"]["passed"] is False  # 沒填讀數
    with get_engine().begin() as c:  # 退回作答中再補讀數
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(status="active", result=None, passed=None,
                                                                            finished_at=None))
    assert _note(aid, h, "R上 2.18k，R下 4.65k，5.02V，3.40V").status_code == 200
    r = client.post(f"/api/test/attempts/{aid}/finish", headers=h)
    out = r.json()["attempt"]
    assert out["result"]["passed"] is None and out["result"]["pending_review"] is True
    assert "live_flags" not in out["result"]  # 元數據疑點不下發給考生
    with get_engine().begin() as c:
        row = c.execute(select(TestAttempt.result).where(TestAttempt.id == aid)).scalar_one()
        assert row["live_flags"] and "早于发题时间" in row["live_flags"][0]
        a_db = dict(c.execute(select(TestAttempt.__table__).where(TestAttempt.id == aid)).mappings().one())
        # AI 初判材料：首尾幀、挑戰碼、讀數包在 <<< >>>、評審表用本題 rubric
        m = grading.build_materials(c, a_db, env["root"])
        code = live_task.challenge_code(aid)
        assert len(m["images"]) == live_task.LIVE_FRAMES and "开头" in m["labels"][0] and "结尾" in m["labels"][-1]
        assert code in m["text"] and "<<<R上" in m["text"] and "参考" in m["text"]
        assert m["rubric"] == live_task.TASKS["divider_measure"].rubric and len(m["deliverables"]) == 1
        # 評審員詳情：本次任務、挑戰碼、參考值、疑點
        d = review.detail(c, aid)
        assert d["live"]["code"] == code and d["live"]["expect"] and d["live_flags"]
        assert d["rubric"] == m["rubric"]
    # AI 初判（假模型）只寫預檢
    seen = {}

    def fake(model, system, text, images):
        seen["n"] = len(images)
        return {"out": {"criteria": [{"no": i, "level": 3, "reason": "可见"} for i in range(1, 6)],
                        "deliverables": [{"no": 1, "ok": True, "reason": "ok"}], "summary": "s", "doubts": ["挑战码看不清"]},
                "tokens": 10, "model": model}
    monkeypatch.setattr(grading.budget, "check", lambda c, p: None)
    assert grading.grade_one(get_engine(), aid, grader=fake, media_root=env["root"]) == "prechecked"
    assert seen["n"] == live_task.LIVE_FRAMES
    # 管理員按本題 5 條評審表評審通過
    body = {"criteria": [{"no": i, "level": 3, "reason": "依据充分"} for i in range(1, 6)],
            "deliverables": [{"no": 1, "ok": True, "reason": "连续录像"}], "summary": "现场完成"}
    with get_engine().begin() as c:
        out = review.submit(c, aid, body, "test-admin")
    assert out["passed"] is True


def test_metadata_time_ok_no_flag(env, vids):
    _seed(["solder_header"])
    h = env["h"]["u1"]
    a = _start(h)
    assert _up(a["id"], h, vids["ok"]).status_code == 200  # 無創建時間元數據 → 不記疑點
    assert _note(a["id"], h, "导通，相邻不导通").status_code == 200
    client.post(f"/api/test/attempts/{a['id']}/finish", headers=h)
    with get_engine().connect() as c:
        res = c.execute(select(TestAttempt.result).where(TestAttempt.id == a["id"])).scalar_one()
    assert res["pending_review"] is True and not res.get("live_flags")
    assert live_task.MIN_SEC <= 65 <= live_task.MAX_SEC and timedelta(seconds=live_task.EARLY_TOL_SEC)
