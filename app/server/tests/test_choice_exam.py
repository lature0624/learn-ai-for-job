# 用途：選擇題正式微驗證與正式題庫種子測試（2026-12-12，M15-3／M15-4）：判分與選項打亂、下發不含答案、交卷一次、
#       放棄作答記未通過、練習題不進正式抽題、正式題不進練習入口、種子檔校驗與冪等導入。模板 TEST-m154-*，號碼 +86 199 0000 1541。
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from pathpilot import attempts as att
from pathpilot import auth, choice_attempts, exam_seed, main, practice, skill_seed
from pathpilot.db import get_engine
from pathpilot.models import Question, QuestionTemplate, SmsCode, TestAttempt, User

client = TestClient(main.app)
E164, SK = "+8619900001541", "A0-2"
SIX_SETS = "ABCDEFG"  # 選擇題已擴到 6 卷的路線（M17-12c，2026-12-20 七條全部完成）；新路線擴完再加字母
CONTENT = {"stem": "選出正確答案", "items": [
    {"q": f"第 {i} 題", "type": "single", "options": ["甲", "乙", "丙", "丁"], "answer": [i % 4], "explain": f"解析{i}"} for i in range(3)]
    + [{"q": "多選", "type": "multi", "options": ["甲", "乙", "丙"], "answer": [0, 2], "explain": "解析3"},
       {"q": "判斷", "type": "tf", "options": ["正確", "錯誤"], "answer": [1], "explain": "解析4"}]}


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(SmsCode).where(SmsCode.phone == E164))
        c.execute(delete(User).where(User.phone == E164))
        ids = select(Question.id).where(Question.template_code.like("TEST-m154%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m154%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m154%")))


@pytest.fixture()
def env(monkeypatch):
    _cleanup()
    monkeypatch.setattr(main, "TEST_QUOTA", None)
    ids = {}
    with get_engine().begin() as c:
        c.execute(QuestionTemplate.__table__.insert().values(
            code="TEST-m154-c", skill_code=SK, kind="micro", qtype="choice", title="選擇題測試", time_limit_sec=300,
            variables={}, gen_instructions="t", needs_media=False, active=True))
        for k, prac in (("exam", False), ("prac", True)):
            ids[k] = c.execute(Question.__table__.insert().values(
                template_code="TEST-m154-c", skill_code=SK, kind="micro", qtype="choice", variables={}, combo_key=k,
                content=CONTENT, status="approved", media_status="none", gen_model="", practice_only=prac)
                .returning(Question.id)).scalar_one()
    sent = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    ip = {"CF-Connecting-IP": "test-m154"}
    assert client.post("/api/auth/sms/send", json={"phone": E164[3:]}, headers=ip).status_code == 200
    r = client.post("/api/auth/login", json={"phone": E164[3:], "code": sent[E164], "device_id": "dev-m154",
                                             "agree_terms": True, "agree_xborder": True}, headers=ip)
    assert r.status_code == 200, r.text
    yield {"ids": ids, "h": {"Authorization": f"Bearer {r.json()['token']}"}}
    _cleanup()


def _right(aid):
    return [sorted(choice_attempts.option_order(aid, n, it).index(k) for k in it["answer"])
            for n, it in enumerate(CONTENT["items"])]


def test_grade_pure():
    ans = _right(7)
    r = choice_attempts.grade(7, CONTENT, ans)
    assert r["passed"] and r["right"] == 5 and r["score"] == 1.0
    assert choice_attempts.grade(7, CONTENT, ans[:4] + [[]])["passed"] is True  # 4/5＝80% 通過
    assert choice_attempts.grade(7, CONTENT, ans[:3] + [[], []])["passed"] is False
    half = ans[:3] + [ans[3][:1], ans[4]]
    assert choice_attempts.grade(7, CONTENT, half)["choice_items"][3]["correct"] is False  # 多選漏選不給分
    for bad in (ans[:2], "x", ans[:4] + [[9]], ans[:4] + [["0"]], ans[:4] + [[True]]):
        with pytest.raises(att.TestError):
            choice_attempts.grade(7, CONTENT, bad)
    assert choice_attempts.option_order(7, 4, CONTENT["items"][4]) == [0, 1]
    assert len({tuple(choice_attempts.option_order(i, 0, CONTENT["items"][0])) for i in range(30)}) > 5


def _ans(aid, h, n, picked):
    return client.post(f"/api/test/attempts/{aid}/choice-answer", json={"n": n, "picked": picked}, headers=h)


def test_flow(env):
    h = env["h"]
    r = client.post("/api/test/start", json={"skill_code": SK}, headers=h)
    assert r.status_code in (200, 201), r.text
    a = r.json()["attempt"]
    with get_engine().connect() as c:  # 只抽正式題，練習題不進
        assert c.execute(select(TestAttempt.question_id).where(TestAttempt.id == a["id"])).scalar_one() == env["ids"]["exam"]
        ids = [x["id"] for x in practice.list_for_skill(c, SK)["items"]]
        assert env["ids"]["prac"] in ids and env["ids"]["exam"] not in ids
        with pytest.raises(practice.PracticeError):
            practice.get(c, env["ids"]["exam"])  # 正式題不經練習入口洩露答案
    # M17-12：確認規則前不下發題目，也不能作答
    run = a["choice_run"]
    assert a["qtype"] == "choice" and "choice" not in a and run["item"] is None and not run["begun"] and run["total"] == 5
    assert "不可使用 AI" in a["ai_policy"]
    assert _ans(a["id"], h, 0, []).status_code == 409
    assert client.post(f"/api/test/attempts/{a['id']}/choice-begin", json={"agree": False}, headers=h).status_code == 400
    a = client.post(f"/api/test/attempts/{a['id']}/choice-begin", json={"agree": True}, headers=h).json()["attempt"]
    for n, p in enumerate(_right(a["id"])):
        run = a["choice_run"]
        assert run["n"] == n and 20 <= run["limit_sec"] <= 40 and run["left_ms"] > 0
        assert "解析" not in json.dumps(run, ensure_ascii=False) and "answer" not in json.dumps(run)
        r = _ans(a["id"], h, n, p)
        assert r.status_code == 200, r.text
        a = r.json()["attempt"]
        assert _ans(a["id"], h, n, p).status_code == 409  # 答完不能返回
    res = a["result"]
    assert res["passed"] is True and res["choice_items"][0]["explain"] and res["stage_change"]["after"] == "passed_1"


def test_item_timeout(env, monkeypatch):
    """當前題超時記未答並進入下一題；遲交不算分；沒開始就過期的直接刪除，不佔次數。"""
    h = env["h"]
    a = client.post("/api/test/start", json={"skill_code": SK}, headers=h).json()["attempt"]
    real = att.now
    monkeypatch.setattr(att, "now", lambda: real() + timedelta(seconds=400))
    with get_engine().begin() as c:
        att.expire_stale(c)
        assert c.execute(select(func.count()).select_from(TestAttempt).where(TestAttempt.id == a["id"])).scalar_one() == 0
    monkeypatch.setattr(att, "now", real)
    a = client.post("/api/test/start", json={"skill_code": SK}, headers=h).json()["attempt"]
    ans = _right(a["id"])
    client.post(f"/api/test/attempts/{a['id']}/choice-begin", json={"agree": True}, headers=h)
    monkeypatch.setattr(att, "now", lambda: real() + timedelta(seconds=50))
    a = client.get(f"/api/test/attempts/{a['id']}", headers=h).json()["attempt"]
    assert a["choice_run"]["n"] == 1  # 第 1 題已過時，自動到第 2 題
    monkeypatch.setattr(att, "now", lambda: real() + timedelta(seconds=100))
    a = _ans(a["id"], h, 1, ans[1]).json()["attempt"]  # 遲交：按未答
    assert a["choice_run"]["n"] == 2
    for n in (2, 3, 4):
        a = _ans(a["id"], h, n, ans[n]).json()["attempt"]
    r = a["result"]
    assert r["right"] == 3 and r["passed"] is False and r["choice_items"][0]["late"] and r["choice_items"][1]["late"]
    assert r["choice_items"][1]["mine"] == []


def test_limit_sec():
    f = choice_attempts.limit_sec
    assert f({"q": "短", "options": ["a"]}) == 20 and f({"q": "長" * 300, "options": []}) == 40
    assert f({"q": "字" * 60, "options": []}) == 22 and f({"q": "字" * 60, "options": [], "type": "multi", "images": [1]}) == 37


def test_give_up_fails(env):
    a = client.post("/api/test/start", json={"skill_code": SK}, headers=env["h"]).json()["attempt"]
    r = client.post(f"/api/test/attempts/{a['id']}/finish", headers=env["h"])
    assert r.status_code == 200 and r.json()["attempt"]["result"]["passed"] is False


def test_exam_seed_files_and_idempotent():
    docs = exam_seed.load()
    assert exam_seed.check(docs) == []
    assert {d["skill"] for d in docs} <= {s["code"] for s in skill_seed.SKILLS}
    with get_engine().connect() as c:
        exam_seed.seed(c, docs)
        n = sum(len(exam_seed.questions(d)) for d in docs)
        assert exam_seed.seed(c, docs) == {"created": 0, "skipped": n}
        rows = c.execute(select(Question.practice_only, Question.template_code).where(
            Question.source == exam_seed.SOURCE)).all()
        assert len(rows) >= n and all(p == ("-practice-choice-" in t) for p, t in rows)  # 練習題與正式題不混
        c.rollback()


def test_exam_seed_rejects_bad():
    bad = [{"skill": "A0-1", "choice": {"title": "t", "sets": [{"key": "x", "items": [["q", "single", ["a", "b"], [5], "e"]] * 3}]}}]
    with get_engine().connect() as c, pytest.raises(ValueError):
        exam_seed.seed(c, bad)


def test_manual_annotation_templates_retired():
    """M15-3：需人工標註答案的找錯題模板停用，重跑種子後仍停用；原理圖找錯不受影響。"""
    from pathpilot import qbank

    with get_engine().connect() as c:
        qbank.seed_templates(c)
        act = dict(c.execute(select(QuestionTemplate.code, QuestionTemplate.active).where(
            QuestionTemplate.code.in_(qbank.RETIRED_TEMPLATES))).all())
        assert len(act) == 2 and not any(act.values())
        with pytest.raises(ValueError):
            qbank.generate(c, qbank.RETIRED_TEMPLATES[0], 1)
        c.rollback()


def test_exam_seed_min_sets_and_unique():
    """每個選擇題技能檔至少 3 卷，已擴充的路線至少 6 卷（M17-12c）；同一技能各卷題目不重複，每卷 5 題。"""
    for d in exam_seed.load():
        sets = (d.get("choice") or {}).get("sets") or []
        if not sets:
            continue
        assert len(sets) >= (6 if d["skill"][0] in SIX_SETS else 3), d["skill"]
        assert all(len(s["items"]) == 5 for s in sets), d["skill"]
        qs = [i[0] for s in sets for i in s["items"]]
        assert len(set(qs)) == len(qs) and len({s["key"] for s in sets}) == len(sets), d["skill"]


def test_practice_two_sets_and_no_overlap():
    """M15-4：除純作品／實物技能外，每項技能合計至少 2 組練習；自擬練習題不與正式卷重複。"""
    for d in exam_seed.load():
        mine = (d.get("practice") or {}).get("sets") or []
        assert all(len(s["items"]) == 5 and s["topic"] for s in mine), d["skill"]
        qs = [i[0] for s in mine for i in s["items"]]
        exam = {i[0] for s in (d.get("choice") or {}).get("sets") or [] for i in s["items"]}
        assert len(set(qs)) == len(qs) and not set(qs) & exam, d["skill"]
    with get_engine().connect() as c:
        exam_seed.seed(c)
        for s in skill_seed.SKILLS:
            if s["code"] not in ("A1-4", "B1-5", "C1-5", "D1-5", "E1-5", "F1-5", "G1-5"):  # 第一級作品證據：只有作品題
                assert len(practice.list_for_skill(c, s["code"])["items"]) >= 2, s["code"]
        c.rollback()


def test_longest_option_is_not_the_answer_key():
    """單選題不能靠「選最長的選項」過關：正確項為唯一最長的比例，每項技能 ≤50%、正式卷合計 ≤35%。"""
    tot = hit = 0
    for d in exam_seed.load():
        for part in ("choice", "practice"):
            t = h = 0
            for s in (d.get(part) or {}).get("sets") or []:
                for _, typ, opts, ans, *_ in s["items"]:
                    if typ == "single":
                        n = [len(o) for o in opts]
                        t, h = t + 1, h + (n[ans[0]] == max(n) and n.count(max(n)) == 1)
            assert h <= max(t * 0.5, 1) or (part == "practice" and h * 3 <= t * 2), (d["skill"], part, h, t)
            if part == "choice":
                tot, hit = tot + t, hit + h
    assert hit <= tot * 0.35


def test_seed_sync_updates_only_unattempted(env):
    """--sync 只更新沒有作答記錄的題；有人作答過的題保持原內容。"""
    items = [[f"第 {i} 題", "tf", ["正確", "錯誤"], [0], "解析"] for i in range(3)]
    doc = {"skill": SK, "choice": {"title": "t", "sets": [{"key": "TEST-m154-sync", "items": items}]}}
    new = json.loads(json.dumps(doc))
    new["choice"]["sets"][0]["items"][0][4] = "新解析"
    with get_engine().connect() as c:
        assert exam_seed.seed(c, [doc])["created"] == 1
        assert exam_seed.seed(c, [new]) == {"created": 0, "skipped": 1}
        assert exam_seed.seed(c, [new], sync=True) == {"created": 0, "skipped": 0, "updated": 1}
        q = c.execute(select(Question.id, Question.content).where(Question.combo_key == "TEST-m154-sync")).one()
        assert q.content["items"][0]["explain"] == "新解析"
        uid = c.execute(select(User.id).where(User.phone == E164)).scalar_one()
        c.execute(TestAttempt.__table__.insert().values(user_id=uid, question_id=q.id, skill_code=SK, kind="micro",
                                                        qtype="choice", time_limit_sec=300,
                                                        started_at=func.now(), deadline_at=func.now()))
        assert exam_seed.seed(c, [doc], sync=True)["updated"] == 0
        c.rollback()


@pytest.mark.parametrize("part", ["choice", "practice"])
def test_multi_and_tf_have_no_answer_pattern(part):
    """M15-4b／M15-7：正式卷和自擬練習組分別檢查，多選題正確項個數 2／3／4 混合（任一種佔比 20%–50%），判斷題「正確」佔 40%–60%，同一技能的判斷題不全同。"""
    multi, tf = [], []
    for d in exam_seed.load():
        mine = []
        for s in (d.get(part) or {}).get("sets") or []:
            for _, typ, opts, ans, *_ in s["items"]:
                if typ == "multi":
                    assert 2 <= len(ans) <= len(opts), (d["skill"], s["key"])
                    multi.append(len(ans))
                elif typ == "tf":
                    assert opts == ["正確", "錯誤"], (d["skill"], s["key"])  # 判斷題不打亂，選項順序固定
                    mine.append(ans[0])
        assert part == "practice" or len(mine) < 2 or len(set(mine)) == 2, d["skill"]  # 練習每技能只有 2 道，不強制
        tf += mine
    for n in (2, 3, 4):
        assert 0.2 <= multi.count(n) / len(multi) <= 0.5, (n, multi.count(n))
    assert 0.4 <= tf.count(0) / len(tf) <= 0.6


def test_image_choice_signed_and_preferred(env):
    """M16-3：看圖題優先抽；下發只有簽名鏈接、不含文件名；「圖 N」選項不打亂；偽造、過期、越界拒絕；交卷後仍能看圖講評。"""
    from pathpilot import cited

    cited.sync_media()
    c2 = json.loads(json.dumps(CONTENT))
    c2["items"][0].update(options=["圖 1", "圖 2"], answer=[1],
                          images=[{"label": "1", "file": "cited/exam/b04_v1_3a.jpg"}, {"label": "2", "file": "cited/exam/b04_v1_3b.jpg"}])
    with get_engine().begin() as c:
        c.execute(Question.__table__.insert().values(
            template_code="TEST-m154-c", skill_code=SK, kind="micro", qtype="choice", variables={}, combo_key="pic",
            content=c2, status="approved", media_status="none", gen_model="", practice_only=False))
        sims = set(c.execute(select(Question.id).where(Question.qtype == "sim_task")).scalars())
    old, att.EXCLUDE_QIDS = att.EXCLUDE_QIDS, att.EXCLUDE_QIDS | sims   # 本技能另有操作模擬題，這裡只看選擇題之間的優先
    try:
        a = client.post("/api/test/start", json={"skill_code": SK}, headers=env["h"]).json()["attempt"]
    finally:
        att.EXCLUDE_QIDS = old
    a = client.post(f"/api/test/attempts/{a['id']}/choice-begin", json={"agree": True}, headers=env["h"]).json()["attempt"]
    it = a["choice_run"]["item"]
    assert it["options"] == ["圖 1", "圖 2"] and [m["label"] for m in it["images"]] == ["1", "2"]
    assert "b04_" not in json.dumps(a)
    u = it["images"][1]["url"]
    r = client.get(u)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get(u.replace("/0/1?", "/0/0?")).status_code == 403
    assert client.get(u[:-3] + "xyz").status_code == 403
    assert client.get(f"/api/test/choice-img/{a['id']}/0/1?exp=1&sig={att.sign_media(a['id'], 1001, 1)}").status_code == 410
    r = _ans(a["id"], env["h"], 0, [1])
    assert "images" not in r.json()["attempt"]["choice_run"]["item"]
    r = client.post(f"/api/test/attempts/{a['id']}/finish", headers=env["h"])  # 放棄：已答的照判
    assert r.status_code == 200 and r.json()["attempt"]["result"]["choice_items"][0]["correct"] is True
    assert client.get(r.json()["attempt"]["choice"][0]["images"][0]["url"]).status_code == 200


def test_seed_images_exist_and_used():
    """M16-3：看圖題的圖片都在倉庫內、單張 ≤200KB、沒有無用文件；A0-4／B0-4／A1-3 各有 3 卷看圖題，每題都有圖。"""
    from pathpilot import cited

    root = cited.DATA_DIR / "assets" / "exam"
    used = set()
    for d in exam_seed.load():
        for q in exam_seed.questions(d):
            used |= {m["file"].rsplit("/", 1)[1] for it in q["content"].get("items") or [] for m in it.get("images") or []}
        if d["skill"] in ("A0-4", "B0-4", "A1-3"):
            assert sum(all(len(i) > 5 for i in s["items"]) for s in d["choice"]["sets"]) == 3, d["skill"]
        if d["skill"] == "C0-5":   # M16-3b：只有練習題（正式題是實物現場題），三組都看圖
            assert "choice" not in d and [s["key"] for s in d["practice"]["sets"]] == ["p1", "p2", "p3"]
            assert all(len(i) > 5 for s in d["practice"]["sets"] for i in s["items"])
    assert used == {f.name for f in root.iterdir()}
    assert all(f.stat().st_size <= 200_000 for f in root.iterdir())


def test_c05_image_practice_flow():
    """M16-3b：C0-5 看圖練習不登錄可做，下發帶圖、不含答案和解析，圖片可取，全對得 5/5。"""
    from pathpilot import cited

    cited.sync_media()
    with get_engine().begin() as c:
        exam_seed.seed(c)
    mine = [x for x in client.get("/api/skills/C0-5/practice").json()["items"] if x["title"].startswith("硬件")]
    assert len(mine) == 3
    key = {s["topic"]: s["items"] for d in exam_seed.load() if d["skill"] == "C0-5" for s in d["practice"]["sets"]}
    for m in mine:
        q = client.get(f"/api/practice/{m['id']}").json()
        assert all(it["images"] and set(it) == {"q", "type", "options", "images"} for it in q["items"])
        for im in (i for it in q["items"] for i in it["images"]):
            assert client.get(im["url"]).headers["content-type"] == "image/jpeg"
        with get_engine().connect() as c:
            topic = c.execute(select(Question.variables).where(Question.id == m["id"])).scalar_one()["主題"]
        r = client.post(f"/api/practice/{m['id']}/check", json={"answers": [i[3] for i in key[topic]]}).json()
        assert r["right"] == r["total"] == 5


def test_seed_hold_stays_pending_until_released():
    """M17-3b：帶 hold 的題只入庫為待審；刪掉 hold 再導入才開放（借用 D1-5 作品簡報，該題已於 2026-12-14 開放）。"""
    import copy

    doc = next(d for d in exam_seed.load() if d["skill"] == "D1-5")
    doc = copy.deepcopy(doc)
    doc["work"]["hold"] = "測試"
    doc["work"]["briefs"][0]["key"] = "TEST-hold"
    with get_engine().connect() as c:
        st = lambda: c.execute(select(Question.status).where(Question.skill_code == "D1-5", Question.combo_key == "TEST-hold")).scalar_one()  # noqa: E731
        exam_seed.seed(c, [doc])
        exam_seed.seed(c, [doc])
        assert st() == "pending"
        del doc["work"]["hold"]
        exam_seed.seed(c, [doc])
        assert st() == "approved"
        c.rollback()
