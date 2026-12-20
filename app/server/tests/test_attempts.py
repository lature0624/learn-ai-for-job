# 用途：M3-2c 答題流程測試（2026-12-01）：選題（只選已審核＋題圖就緒＋未做過）、續做與單題作答中限制、
#       下發不含答案、逐項作答不可返回、最後一項自動交卷與評分、提前交卷、超時作廢（含寬限）、簡體類別、
#       題圖簽名鏈接（當前項才可取、已答項 410、簽名錯 403）、他人記錄 404。
#       用真實 PostgreSQL；測試模板 TEST-m32c-*、號碼 +86 199 0000 32xx，結束時清理。
from __future__ import annotations

import json
import random
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import attempts as att
from pathpilot import auth, main
from pathpilot.db import get_engine
from pathpilot.models import Question, QuestionMedia, QuestionTemplate, SmsCode, TestAttempt, User

client = TestClient(main.app)
PHONES = {"u1": ("19900003201", "+8619900003201"), "u2": ("19900003202", "+8619900003202")}
TPL = "TEST-m32c-img"
N = 3
SECRET_NOTE = "答案說明-不應下發"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m32c")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))  # 答題記錄級聯刪除
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m32c%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m32c%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m32c%")))


def _truth(no):
    """第 1 項有一處手指錯，其餘乾淨。"""
    if no == 1:
        return [{"id": "e1", "category": "文字亂碼", "box": [0.4, 0.4, 0.2, 0.2], "t": None, "note": SECRET_NOTE}]
    return []


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """建 1 個模板、2 道已審核就緒的題（各 3 項圖片）、1 道待審題；登錄 2 個用戶；題圖放臨時目錄。"""
    _cleanup()
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(main, "TEST_QUOTA", None)  # 次數規則另見 test_quota.py
    qids = []
    with get_engine().begin() as c:
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code="A1-3", kind="micro", qtype="find_errors", title="找錯測試", time_limit_sec=300,
            variables={}, gen_instructions="t", needs_media=True, active=True))
        for k, (st, ms) in enumerate((("approved", "ready"), ("approved", "ready"), ("pending", "ready"))):
            qid = c.execute(Question.__table__.insert().values(
                template_code=TPL, skill_code="A1-3", kind="micro", qtype="find_errors", variables={}, combo_key=f"c{k}",
                content={"stem": "請找出失真", "items": [{"no": i, "gen_prompt": "秘密提示詞", "planted_errors": [{"x": 1}]}
                                                         for i in range(1, N + 1)]},
                status=st, media_status=ms, gen_model="fake").returning(Question.id)).scalar_one()
            for i in range(1, N + 1):
                rel = f"qbank/q{qid}/{i:02d}.png"
                (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
                (tmp_path / rel).write_bytes(b"\x89PNG-fake-" + str(i).encode())
                c.execute(QuestionMedia.__table__.insert().values(
                    question_id=qid, item_no=i, media_type="image", gen_prompt="秘密提示詞", file_rel=rel, width=1024,
                    height=1024, status="annotated", annotations=_truth(i)))
            qids.append(qid)
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    toks = {}
    for key, (p, e) in PHONES.items():
        h = {"CF-Connecting-IP": "test-m32c"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=h).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m32c-{key}", "agree_terms": True, "agree_xborder": True}, headers=h)
        toks[key] = {"Authorization": f"Bearer {r.json()['token']}"}
    yield {"qids": qids, "h": toks, "root": tmp_path}
    _cleanup()


def shift(monkeypatch, seconds):
    base = att.now()
    monkeypatch.setattr(att, "now", lambda: base + timedelta(seconds=seconds))


def start(h, skill="A1-3"):
    return client.post("/api/test/start", json={"skill_code": skill}, headers=h)


def test_need_login():
    assert client.post("/api/test/start", json={"skill_code": "A1-3"}).status_code == 401


def test_start_hides_answers_and_resumes(env):
    r = start(env["h"]["u1"])
    assert r.status_code == 200, r.text
    a = r.json()["attempt"]
    assert a["status"] == "active" and a["n_items"] == N and a["current"]["item_no"] == 1
    assert a["remaining_sec"] > 290 and a["title"] == "找錯測試" and "文字亂碼" in a["categories"]
    raw = r.text
    for leak in ("秘密提示詞", "planted", SECRET_NOTE, "annotations", "box", "question_id"):
        assert leak not in raw, leak
    # 只會選已審核的題（第 3 題待審）
    with get_engine().connect() as c:
        qid = c.execute(select(TestAttempt.question_id).where(TestAttempt.id == a["id"])).scalar_one()
    assert qid in env["qids"][:2]
    # 同技能再開＝續做同一記錄；其他技能作答中 → 409
    assert start(env["h"]["u1"]).json()["attempt"]["id"] == a["id"]
    assert start(env["h"]["u1"], "B1-4").status_code == 409
    # 簡體輸出
    hans = client.get(f"/api/test/attempts/{a['id']}?script=hans", headers=env["h"]["u1"]).json()["attempt"]
    assert "文字乱码" in hans["categories"]


def test_full_flow_sequential_and_score(env):
    h = env["h"]["u1"]
    a = start(h).json()["attempt"]
    aid = a["id"]
    # 不能跳項
    assert client.post(f"/api/test/attempts/{aid}/items/2", json={"marks": []}, headers=h).status_code == 409
    # 格式錯誤 400
    bad = client.post(f"/api/test/attempts/{aid}/items/1", json={"marks": [{"x": 2, "y": 0.5, "category": "手指"}]}, headers=h)
    assert bad.status_code == 400
    # 第 1 項：簡體類別名也接受，且命中
    r = client.post(f"/api/test/attempts/{aid}/items/1", json={"marks": [{"x": 0.5, "y": 0.5, "category": "文字乱码"}]},
                    headers=h)
    assert r.status_code == 200 and r.json()["attempt"]["current"]["item_no"] == 2
    # 已答項不可返回修改
    assert client.post(f"/api/test/attempts/{aid}/items/1", json={"marks": []}, headers=h).status_code == 409
    client.post(f"/api/test/attempts/{aid}/items/2", json={"marks": []}, headers=h)
    r = client.post(f"/api/test/attempts/{aid}/items/3", json={"marks": []}, headers=h)
    a = r.json()["attempt"]
    assert a["status"] == "submitted" and a["current"] is None
    assert a["result"]["passed"] and a["result"]["precision"] == 1.0 and a["result"]["recall"] == 1.0
    assert a["result"]["by_category"]["文字亂碼"] == {"total": 1, "found": 1}
    with get_engine().connect() as c:
        row = c.execute(select(TestAttempt.__table__).where(TestAttempt.id == aid)).mappings().one()
    assert row["passed"] is True and row["answers"]["1"][0]["category"] == "文字亂碼"
    # 交卷後不能再答或再交
    assert client.post(f"/api/test/attempts/{aid}/finish", headers=h).status_code == 409
    # 再開同技能 → 換一道沒做過的題；兩道都做過 → 409 無題
    a2 = start(h).json()["attempt"]
    assert a2["id"] != aid
    assert client.post(f"/api/test/attempts/{a2['id']}/finish", headers=h).json()["attempt"]["status"] == "submitted"
    r = start(h)
    assert r.status_code == 409 and "没有可用" in r.json()["detail"]


def test_finish_early_counts_unanswered_as_no_marks(env):
    h = env["h"]["u1"]
    aid = start(h).json()["attempt"]["id"]
    a = client.post(f"/api/test/attempts/{aid}/finish", headers=h).json()["attempt"]
    assert a["status"] == "submitted" and a["result"]["recall"] == 0.0 and not a["result"]["passed"]
    assert a["result"]["items"][0]["missed"][0]["category"] == "文字亂碼"  # 交卷後才顯示漏掉的問題


def test_timeout_grace_and_expire(env, monkeypatch):
    h = env["h"]["u1"]
    aid = start(h).json()["attempt"]["id"]
    shift(monkeypatch, 300 + att.GRACE_SEC - 2)  # 寬限內仍可作答
    assert client.post(f"/api/test/attempts/{aid}/items/1", json={"marks": []}, headers=h).status_code == 200
    shift(monkeypatch, 300 + att.GRACE_SEC + 5)
    r = client.post(f"/api/test/attempts/{aid}/items/2", json={"marks": []}, headers=h)
    assert r.status_code == 410
    a = client.get(f"/api/test/attempts/{aid}", headers=h).json()["attempt"]
    assert a["status"] == "expired" and a["result"]["expired"] and a["result"]["passed"] is False
    with get_engine().connect() as c:
        assert c.execute(select(TestAttempt.passed).where(TestAttempt.id == aid)).scalar_one() is False
    # 作廢後可開新題（換題）
    a2 = start(h).json()["attempt"]
    assert a2["id"] != aid and a2["status"] == "active"


def test_other_user_cannot_see(env):
    aid = start(env["h"]["u1"]).json()["attempt"]["id"]
    assert client.get(f"/api/test/attempts/{aid}", headers=env["h"]["u2"]).status_code == 404
    assert client.post(f"/api/test/attempts/{aid}/finish", headers=env["h"]["u2"]).status_code == 404
    # M10-6（2026-12-04）越權補測：他人不能代答當前項、不能交寫提示詞卷；本人記錄不受影響
    assert client.post(f"/api/test/attempts/{aid}/items/1", json={"marks": []}, headers=env["h"]["u2"]).status_code == 404
    assert client.post(f"/api/test/attempts/{aid}/submit-prompt", json={"prompt": "x"},
                       headers=env["h"]["u2"]).status_code == 404
    a = client.get(f"/api/test/attempts/{aid}", headers=env["h"]["u1"]).json()["attempt"]
    assert a["status"] == "active" and a["current"]["item_no"] == 1


def test_media_signed_and_current_only(env, monkeypatch):
    h = env["h"]["u1"]
    a = start(h).json()["attempt"]
    url = a["current"]["media_url"]
    r = client.get(url)
    assert r.status_code == 200 and r.content.endswith(b"-1") and "no-store" in r.headers["cache-control"]
    assert client.get(url.replace("sig=", "sig=0")).status_code == 403
    assert client.get(url.replace("/1?", "/2?")).status_code == 403  # 簽名綁定項號
    # M10-5 預載：作答第 1 項時可取第 2 項；第 3 項（再往後）不提供；最後一項無 next_media_url
    nxt = a["next_media_url"]
    assert "/2?" in nxt and client.get(nxt).content.endswith(b"-2")
    exp = int(nxt.split("exp=")[1].split("&")[0])
    assert client.get(f"/api/test/media/{a['id']}/3?exp={exp}&sig={att.sign_media(a['id'], 3, exp)}").status_code == 410
    client.post(f"/api/test/attempts/{a['id']}/items/1", json={"marks": []}, headers=h)
    assert client.get(url).status_code == 410  # 已答的項不再提供
    url2 = client.get(f"/api/test/attempts/{a['id']}", headers=h).json()["attempt"]["current"]["media_url"]
    assert client.get(url2).content.endswith(b"-2")
    shift(monkeypatch, 400)
    assert client.get(url2).status_code == 410


def test_quota_hook_and_random_choice(env):
    """quota_check 掛點可拒絕開題（M3-3 用）；選題用傳入的隨機源。"""
    with get_engine().begin() as c:
        uid = c.execute(select(User.id).where(User.phone == PHONES["u1"][1])).scalar_one()

        def deny(conn, user_id, skill):
            raise att.TestError(429, "本周次数已用完")

        with pytest.raises(att.TestError) as e:
            att.start(c, uid, "A1-3", quota_check=deny)
        assert e.value.code == 429
        a, new = att.start(c, uid, "A1-3", rng=random.Random(1))
        assert new and a["question_id"] in env["qids"][:2]
        assert json.dumps(att.view(c, a), ensure_ascii=False).count("秘密") == 0


def test_skill_detail_test_entry(env):
    """M3-2d：技能詳情的測試入口——有已審核＋就緒的題才可用；題目下架後不可用。"""
    d = client.get("/api/skills/A1-3").json()
    assert d["test"]["available"] is True and d["test"]["kind"] == "micro"
    with get_engine().begin() as c:
        assert att.skill_question_count(c, "A1-3") >= 2
        c.execute(Question.__table__.update().where(Question.template_code == TPL).values(status="retired"))
        n_other = att.skill_question_count(c, "A1-3")
    d = client.get("/api/skills/A1-3").json()
    assert d["test"]["available"] is (n_other > 0)
    assert client.get("/api/skills/A0-1").json()["test"]["available"] is False
