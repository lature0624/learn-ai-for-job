# 用途：M11-6（f）原理圖找錯題測試（2026-12-07）：全部場景×故障可繪製、標註框合法、乾淨圖無標註；
#       plan 按 seed 確定、10 個場景不重複、乾淨 2–3 項；content 通過 qbank.validate；
#       建題入庫（自動標註、media_status ready、status pending、冪等）、類別按題目切換為原理圖 6 類；
#       作答流程：用簡體類別按標準答案圈點全對 → 通過，下發視圖不洩露標註說明。
#       用真實 PostgreSQL；模板 TEST-m116f-*、號碼 +86 199 0000 3611，結束時清理。
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import auth, finderr, main, qbank, sch_findfault, zh
from pathpilot.db import get_engine
from pathpilot.hwcheck import schematic as S
from pathpilot.models import Question, QuestionMedia, QuestionTemplate, SmsCode, TestAttempt, User

client = TestClient(main.app)
PHONE = ("19900003611", "+8619900003611")
PREFIX = "TEST-m116f-SCH"
SKILL = "A1-3"  # 借用現有技能（路線 C 技能未建）；類別由 content.cat_set 決定


# ---------------- 純繪製 ----------------

@pytest.mark.parametrize("scene", list(S.SCENES))
def test_render_all_variants(scene):
    _, faults, _ = S.SCENES[scene]
    for f in (None,) + faults:
        data, anns = S.render(scene, f, 7)
        im = Image.open(io.BytesIO(data))
        assert im.format == "JPEG" and im.width == S.W and 300 < im.height <= S.H + 120
        if f is None:
            assert anns == []
            continue
        assert len(anns) == 1
        a = anns[0]
        assert a["category"] in qbank.SCH_ERR and 0 < len(a["note"]) <= 200
        x, y, w, h = a["box"]
        assert 0 <= x and 0 <= y and w > 0.02 and h > 0.02 and x + w <= 1.0001 and y + h <= 1.0001
        assert finderr.validate_annotations(anns, "image", qbank.SCH_ERR) == []
    with pytest.raises(ValueError):
        S.render(scene, "nope", 1)


def test_values_vary_with_seed():
    outs = {S.render("led", None, s)[0] for s in range(12)}
    assert len(outs) > 1  # 限流電阻阻值隨 seed 變化


def test_plan_deterministic_and_balanced():
    for seed in range(30):
        p = S.plan(seed)
        assert p == S.plan(seed) and [i["no"] for i in p] == list(range(1, 11))
        assert len({i["scene"] for i in p}) == 10
        assert sum(1 for i in p if i["fault"] is None) in (2, 3)
    assert S.plan(1) != S.plan(2)


def test_content_passes_qbank_validate(tmp_path):
    items = S.write_set(5, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{i:02d}.jpg" for i in range(1, 11)]
    c = sch_findfault.build_content(items)
    assert qbank.validate("find_errors", c, "A") == []
    assert finderr.categories_for("A1-3", c) == qbank.SCH_ERR
    assert finderr.categories_for("H3-1") == qbank.SCH_ERR and finderr.categories_for("A1-3") == qbank.IMG_ERR


# ---------------- 入庫與作答 ----------------

def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone == PHONE[1]) | (SmsCode.ip == "test-m116f")))
        s.execute(delete(User).where(User.phone == PHONE[1]))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m116f%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m116f%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m116f%")))


@pytest.fixture()
def env(monkeypatch, tmp_path):
    _cleanup()
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(main, "TEST_QUOTA", None)
    with get_engine().begin() as c:
        qid = sch_findfault.seed_question(c, SKILL, seed=42, actor="test", prefix=PREFIX, media_root=tmp_path)
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    hd = {"CF-Connecting-IP": "test-m116f"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE[0]}, headers=hd).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE[0], "code": sent[PHONE[1]], "device_id": "dev-m116f",
                                              "agree_terms": True, "agree_xborder": True}, headers=hd)
    yield {"qid": qid, "root": tmp_path, "h": {"Authorization": f"Bearer {r.json()['token']}"}}
    _cleanup()


def test_seed_question_ready_and_idempotent(env):
    qid = env["qid"]
    with get_engine().begin() as c:
        q = c.execute(select(Question.__table__).where(Question.id == qid)).mappings().one()
        assert q["status"] == "pending" and q["media_status"] == "ready" and q["source"] == "schematic"
        assert q["content"]["cat_set"] == "sch" and len(q["content"]["items"]) == 10
        rows = c.execute(select(QuestionMedia.__table__).where(QuestionMedia.question_id == qid)).mappings().all()
        assert len(rows) == 10 and all(r["status"] == "annotated" and r["media_type"] == "image" for r in rows)
        assert all((env["root"] / r["file_rel"]).is_file() for r in rows)
        assert sum(1 for r in rows if r["annotations"]) in (7, 8)
        assert finderr.categories_of(c, qid) == qbank.SCH_ERR
        assert sch_findfault.seed_question(c, SKILL, seed=42, prefix=PREFIX, media_root=env["root"]) == qid
        with pytest.raises(ValueError):
            sch_findfault.seed_question(c, "ZZ-404", seed=1, prefix=PREFIX, media_root=env["root"])


def test_attempt_flow_perfect_answers_pass(env):
    qid, h = env["qid"], env["h"]
    with get_engine().begin() as c:
        c.execute(update(Question).where(Question.id == qid).values(status="approved"))
        truth = finderr.truth_items(c, qid)
    r = client.post("/api/test/start", json={"skill_code": SKILL}, headers=h)
    assert r.status_code == 200, r.text
    a = r.json()["attempt"]
    assert a["n_items"] == 10 and a["time_limit_sec"] == sch_findfault.TIME_LIMIT_SEC
    assert set(a["categories"]) == {zh.t2s(x) for x in qbank.SCH_ERR} or set(a["categories"]) == set(qbank.SCH_ERR)
    leak = next(an["note"] for anns in truth.values() for an in anns)
    assert leak not in r.text and "planted" not in r.text
    for no in range(1, 11):
        marks = [{"x": an["box"][0] + an["box"][2] / 2, "y": an["box"][1] + an["box"][3] / 2,
                  "category": zh.t2s(an["category"])} for an in truth[no]]
        rr = client.post(f"/api/test/attempts/{a['id']}/items/{no}", json={"marks": marks}, headers=h)
        assert rr.status_code == 200, rr.text
    with get_engine().connect() as c:
        st = c.execute(select(TestAttempt.status, TestAttempt.passed).where(TestAttempt.id == a["id"])).one()
    assert st.status == "submitted" and st.passed is True


def test_baseline_uses_schematic_prompt(env):
    """純 AI 基線：原理圖題用 SCH_SYSTEM 與原理圖類別；全不圈 → 查全率 0。"""
    from pathpilot import baseline
    from pathpilot.models import GenUsage

    seen = []

    def grader(mdl, system, text, imgs):
        seen.append((system, text))
        return {"out": {"marks": []}, "tokens": 1, "model": "fake-sch"}

    with get_engine().connect() as c:
        m = baseline.load_fe(c, env["qid"], media_root=env["root"])
    assert tuple(m["cats"]) == qbank.SCH_ERR
    try:
        ans, _ = baseline.answer_fe(get_engine(), env["qid"], m, "fake-sch", grader)
        assert len(seen) == 10 and all(s == baseline.SCH_SYSTEM and "極性接反" in t for s, t in seen)
        assert baseline.score_fe(m, ans, 0)["recall"] == 0.0
    finally:
        with get_engine().begin() as c:
            c.execute(delete(GenUsage).where(GenUsage.purpose == "baseline", GenUsage.model == "fake-sch"))
