# 用途：M13-2 引用題導入測試（2026-12-11）：許可白名單（拒 NC／ND）、署名必填、第一批數據文件全部合規、
#       導入為 pending＋source=cited＋冪等、作答視圖下發出處。用真實 PostgreSQL；測試條目 ref 以 TEST-m132 開頭，結束時清理。
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, select

from pathpilot import attempts, cited, qbank
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, Question

BATCH = cited.DATA_DIR / "batch1_20261211.json"
ACTOR = "test-m132"


def _items() -> list[dict]:
    return json.loads(BATCH.read_text(encoding="utf-8"))["items"]


@pytest.fixture()
def conn():
    with get_engine().begin() as c:
        qbank.seed_templates(c)
        yield c
        c.execute(delete(Question).where(Question.variables["來源條目"].astext.like("TEST-m132%")))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor == ACTOR))


def test_license_whitelist():
    for ok in ("CC BY 4.0", "CC BY-SA 3.0", "CC0", "Apache-2.0", "MIT", "公有領域"):
        assert cited.license_ok(ok), ok
    for bad in ("CC BY-NC-SA 4.0", "CC BY-NC 4.0", "CC BY-ND 4.0", "All rights reserved", "", "GPL-3.0"):
        assert not cited.license_ok(bad), bad


def test_attribution_required_fields():
    a = _items()[0]["attribution"]
    assert cited.validate_attribution(a) == []
    b = dict(a, url="http://x", license="CC BY-NC 4.0")
    del b["author"]
    errs = "；".join(cited.validate_attribution(b))
    assert "author" in errs and "NC" in errs and "https" in errs


def test_batch_file_all_valid():
    tpls = {t["code"]: t for t in qbank.TEMPLATES}
    items = _items()
    assert len({i["ref"] for i in items}) == len(items)  # 來源條目不重複
    for it in items:
        t = tpls[it["template_code"]]
        assert cited.validate_attribution(it["attribution"]) == [], it["ref"]
        assert qbank.validate(t["qtype"], it["content"], t["skill_code"][:1], it["variables"]) == [], it["ref"]


def test_import_pending_idempotent_and_view(conn):
    it = copy.deepcopy(_items()[0])
    it["ref"] = "TEST-m132-a"
    bad = copy.deepcopy(it)
    bad["ref"] = "TEST-m132-bad"
    bad["attribution"]["license"] = "CC BY-NC-SA 4.0"
    r = cited.import_items(conn, [it, bad], actor=ACTOR)
    assert (r["created"], r["failed"]) == (1, 1) and "許可" in r["errors"][0]
    q = conn.execute(select(Question.__table__).where(Question.id == r["ids"][0])).one()
    assert (q.status, q.source, q.media_status) == ("pending", "cited", "none")
    assert q.attribution["license"] == "Apache-2.0"
    assert cited.import_items(conn, [it], actor=ACTOR)["skipped"] == 1  # 冪等

    now = datetime.now(timezone.utc)
    att = {"id": 0, "user_id": 0, "question_id": q.id, "skill_code": q.skill_code, "qtype": q.qtype, "kind": q.kind,
           "status": "expired", "time_limit_sec": 600, "started_at": now, "deadline_at": now, "n_items": 0,
           "answers": {}, "current_item": 1}
    v = attempts.view(conn, att)
    assert v["attribution"]["url"] == "https://github.com/google-research/parti"
    assert v["attribution"]["line"].startswith("改編自 PartiPrompts") and v["attribution"]["line"].endswith("已修改")


def test_no_attribution_for_platform_questions():
    assert cited.public_attribution({}) is None and cited.credit_line(None) == ""


def test_ops_page_shows_attribution():
    """M13-2（b）：後台題目審核頁顯示引用題出處（來源、許可、原文鏈接）。"""
    from fastapi.testclient import TestClient

    from pathpilot import main

    t = TestClient(main.app).get("/api/admin/ops").text
    assert "attrCell(x.attribution)" in t and "生成／出處" in t


# ---------------- M13-2（c）選擇題（練習題）：B0-4／B0-5 ----------------

BATCH2 = cited.DATA_DIR / "batch2_20261211.json"


def _choice_ok() -> dict:
    return {"stem": "練習", "items": [
        {"q": "單選", "type": "single", "options": ["甲", "乙"], "answer": [1], "explain": "因為乙"},
        {"q": "多選", "type": "multi", "options": ["甲", "乙", "丙"], "answer": [0, 2]},
        {"q": "判斷", "type": "tf", "options": ["正確", "錯誤"], "answer": [0]}]}


def test_choice_validate():
    assert qbank.validate("choice", _choice_ok()) == []
    bad = _choice_ok()
    bad["items"][0]["answer"] = [0, 1]          # 單選多答案
    bad["items"][1]["answer"] = [3]             # 越界
    bad["items"][2]["options"] = ["對", "錯", "不知"]  # 判斷題 3 個選項
    errs = "；".join(qbank.validate("choice", bad))
    assert "第 1 小題單選" in errs and "第 2 小題答案序號" in errs and "第 3 小題判斷題" in errs
    assert qbank.validate("choice", {"stem": "x", "items": _choice_ok()["items"][:2]})  # 少於 3 小題
    dup = _choice_ok()
    dup["items"][1]["options"] = ["甲", "甲", "丙"]
    assert qbank.validate("choice", dup)
    tf = _choice_ok()
    tf["items"][0]["answer"] = [True]           # bool 不算序號
    assert qbank.validate("choice", tf)


def test_batch2_file_all_valid_and_practice_templates():
    tpls = {t["code"]: t for t in qbank.TEMPLATES}
    items = json.loads(BATCH2.read_text(encoding="utf-8"))["items"]
    assert {i["template_code"][:4] for i in items} == {"B0-4"}  # B0-5 OpenStax 複核為 NC，不導入
    for it in items:
        t = tpls[it["template_code"]]
        assert t["qtype"] in qbank.PRACTICE_QTYPES
        assert cited.validate_attribution(it["attribution"]) == [], it["ref"]
        assert qbank.validate(t["qtype"], it["content"], t["skill_code"][:1], it["variables"]) == [], it["ref"]


def test_choice_import_is_practice_only_not_served(conn):
    it = copy.deepcopy(json.loads(BATCH2.read_text(encoding="utf-8"))["items"][0])
    it["ref"] = "TEST-m132-choice"
    r = cited.import_items(conn, [it], actor=ACTOR)
    assert r["created"] == 1, r["errors"]
    q = conn.execute(select(Question.__table__).where(Question.id == r["ids"][0])).one()
    assert (q.status, q.qtype, q.practice_only) == ("pending", "choice", True)
    conn.execute(Question.__table__.update().where(Question.id == q.id).values(status="approved"))
    # 上架後仍不進正式抽題（練習題＋選擇題不在開放題型）
    assert q.id not in attempts.candidate_questions(conn, -1, q.skill_code, kinds=("micro", "work"))


def test_import_auto_approve_prelaunch(conn, monkeypatch):
    """M13-2e：前期免審開時引用題通過校驗即 approved；許可不合規的照舊拒收。"""
    monkeypatch.setenv("QBANK_AUTO_APPROVE", "1")
    it = copy.deepcopy(_items()[0])
    it["ref"] = "TEST-m132-auto"
    bad = copy.deepcopy(it)
    bad["ref"] = "TEST-m132-auto-bad"
    bad["attribution"]["license"] = "CC BY-ND 4.0"
    r = cited.import_items(conn, [it, bad], actor=ACTOR)
    assert (r["created"], r["failed"]) == (1, 1)
    q = conn.execute(select(Question.__table__).where(Question.id == r["ids"][0])).one()
    assert (q.status, q.reviewed_by) == ("approved", qbank.AUTO_REVIEWER) and "前期免審" in q.review_note


BATCH3 = cited.DATA_DIR / "batch3_20261211.json"


def test_batch3_file_all_valid():
    """M13-2g：第三輪文字題——A0-4 Wikiversity（CC BY-SA，練習選擇題）＋A1-1 GenEval（MIT，帶檢查點）全部合規。"""
    tpls = {t["code"]: t for t in qbank.TEMPLATES}
    items = json.loads(BATCH3.read_text(encoding="utf-8"))["items"]
    assert {i["template_code"] for i in items} == {"A0-4-choice-v1", "A1-1-prompt-brief-v1"}
    assert len({i["ref"] for i in items}) == len(items)
    for it in items:
        t = tpls[it["template_code"]]
        assert cited.validate_attribution(it["attribution"]) == [], it["ref"]
        assert qbank.validate(t["qtype"], it["content"], t["skill_code"][:1], it["variables"]) == [], it["ref"]
        if t["skill_code"] == "A0-4":
            assert t["qtype"] in qbank.PRACTICE_QTYPES
            assert it["attribution"]["license"].upper().startswith("CC BY-SA")  # 改編須同許可
            assert "未使用頁內任何圖片" in it["attribution"]["modified"]
        else:
            assert it["ref"].startswith("geneval-") and it["attribution"]["license"] == "MIT"


BATCH4 = cited.DATA_DIR / "batch4_20261211.json"
# 數據集中非商用或自定許可的模型（不得出現在引用題圖片中）
EXCLUDED_MODELS = ("SDXL-Turbo", "SDXLTurbo", "Stable Cascade", "StableCascade", "SD3", "Playground", "HunyuanDiT",
                   "Kolors", "FLUX.1-dev", "FLUX1dev")


def test_batch4_file_all_valid():
    """M13-2g（b）：GenAI-Bench（CC BY 4.0）對比題——模板只供引用導入、圖片齊全、只含開源模型、答案序號合法。"""
    cited.sync_media()
    tpls = {t["code"]: t for t in qbank.TEMPLATES}
    items = json.loads(BATCH4.read_text(encoding="utf-8"))["items"]
    assert {i["template_code"] for i in items} == {"A1-3-choice-v1", "A1-2-choice-v1"}
    for it in items:
        t = tpls[it["template_code"]]
        assert t["qtype"] in qbank.PRACTICE_QTYPES and it["attribution"]["license"] == "CC BY 4.0"
        assert cited.validate_attribution(it["attribution"]) == [], it["ref"]
        assert qbank.validate(t["qtype"], it["content"], "A", it["variables"]) == [], it["ref"]
        assert cited.missing_images(it["content"]) == [], it["ref"]
        for x in it["content"]["items"]:
            assert len(x["images"]) == 2
            used = x["explain"].split("圖 A＝")[1]
            assert not any(m in used for m in EXCLUDED_MODELS), used


def test_choice_image_validate():
    base = {"q": "哪張可交付？", "type": "single", "options": ["A", "B"], "answer": [0]}
    good = [{"label": "A", "file": "cited/genai-bench/ig61-l.jpg"}, {"label": "B", "file": "cited/x/y_2.png"}]
    assert qbank._choice_errs([base | {"images": good}] * 3) == []
    for bad in (["cited/../etc/passwd.jpg"], ["/etc/passwd"], ["qbank/a.jpg"], ["cited/a.gif"], ["cited/A.jpg"]):
        imgs = [{"label": "A", "file": bad[0]}]
        assert qbank._choice_errs([base | {"images": imgs}] * 3), bad
    assert qbank._choice_errs([base | {"images": good * 3}] * 3)  # 超過 4 張
    assert qbank._choice_errs([base | {"images": [good[0], good[0]]}] * 3)  # 標籤重複
    assert cited.image_path("cited/../../server/pathpilot/main.jpg") is None


def test_cited_only_template_not_generated(conn):
    qbank.seed_templates(conn)
    with pytest.raises(ValueError):
        qbank.generate(conn, "A1-3-choice-v1", 1, llm=lambda s, u: ({}, 0, "x"))


def test_import_rejects_missing_image(conn):
    it = copy.deepcopy(json.loads(BATCH4.read_text(encoding="utf-8"))["items"][0])
    it["ref"] = "TEST-m132-missing"
    it["content"]["items"][0]["images"][0]["file"] = "cited/genai-bench/no-such-file.jpg"
    out = cited.import_items(conn, [it], actor=ACTOR)
    assert out["created"] == 0 and out["failed"] == 1 and "不存在" in out["errors"][0]


BATCH5 = cited.DATA_DIR / "batch5_20261211.json"
# VideoFeedback 中閉源商業、非商用或許可不明的生成模型（目錄名），不得出現在 B1-4 引用題中
VF_EXCLUDED = ("Pika", "Sora", "Stable Video", "ModelScope", "ZeroScope", "VideoCrafter", "LVDM", "LaVie")


def test_batch5_videofeedback_b14():
    """M13-2g（c）：VideoFeedback（Apache-2.0）→B1-4 鏡頭判讀——只供引用導入、每小題 4 幀齊全、只含開源許可模型、答案依人工分。"""
    cited.sync_media()
    tpls = {t["code"]: t for t in qbank.TEMPLATES}
    assert "B1-4-choice-v1" in qbank.CITED_ONLY_TEMPLATES and tpls["B1-4-choice-v1"]["skill_code"] == "B1-4"
    items = json.loads(BATCH5.read_text(encoding="utf-8"))["items"]
    assert len(items) == 2
    for it in items:
        t = tpls[it["template_code"]]
        assert t["code"] == "B1-4-choice-v1" and it["attribution"]["license"] == "Apache-2.0"
        assert cited.validate_attribution(it["attribution"]) == [], it["ref"]
        assert qbank.validate(t["qtype"], it["content"], "B", it["variables"]) == [], it["ref"]
        assert cited.missing_images(it["content"]) == [], it["ref"]
        for x in it["content"]["items"]:
            assert len(x["images"]) == 4 and x["type"] == "single"
            model = x["explain"].split("生成模型 ")[1]
            assert model.startswith(("Hotshot-XL", "AnimateDiff")), model
            assert not any(m in model for m in VF_EXCLUDED), model


def test_batch5_import_practice_only(conn):
    """B1-4 引用題導入後為 practice_only，練習入口可列出，不進正式抽題。"""
    items = json.loads(BATCH5.read_text(encoding="utf-8"))["items"]
    for n, it in enumerate(items):
        it["ref"] = f"TEST-m132-vf{n}"
    out = cited.import_items(conn, items, actor=ACTOR)
    assert (out["created"], out["failed"]) == (2, 0), out["errors"]
    rows = conn.execute(select(Question.practice_only, Question.qtype, Question.skill_code)
                        .where(Question.id.in_(out["ids"]))).all()
    assert all(r.practice_only and r.qtype == "choice" and r.skill_code == "B1-4" for r in rows)


BATCH6 = cited.DATA_DIR / "batch6_20261212.json"


def test_batch6_genai_bench_more():
    """M13-2g（d）：HPDv2 不標生成模型不用，改由 GenAI-Bench 開源模型條目補 A1-3／A1-2；不與 batch4 條目重複，答案分佈不單一。"""
    cited.sync_media()
    tpls = {t["code"]: t for t in qbank.TEMPLATES}
    items = json.loads(BATCH6.read_text(encoding="utf-8"))["items"]
    old = json.loads(BATCH4.read_text(encoding="utf-8"))["items"]
    used_old = {m["file"] for it in old for x in it["content"]["items"] for m in x["images"]}
    assert {i["template_code"] for i in items} == {"A1-3-choice-v1", "A1-2-choice-v1"}
    answers = set()
    for it in items:
        t = tpls[it["template_code"]]
        assert it["attribution"]["license"] == "CC BY 4.0" and "HPDv2" not in it["attribution"]["source"]
        assert cited.validate_attribution(it["attribution"]) == [], it["ref"]
        assert qbank.validate(t["qtype"], it["content"], "A", it["variables"]) == [], it["ref"]
        assert cited.missing_images(it["content"]) == [], it["ref"]
        for x in it["content"]["items"]:
            assert len(x["images"]) == 2 and not ({m["file"] for m in x["images"]} & used_old)
            used = x["explain"].split("圖 A＝")[1]
            assert not any(m in used for m in EXCLUDED_MODELS), used
            answers.add(x["answer"][0])
    assert answers == {0, 1, 2}


@pytest.mark.parametrize("name,want", [
    ("batch7_20261212.json", {"C0-1": 2, "C0-5": 2, "C1-3": 2, "C1-4": 2}),
    ("batch8_20261213.json", {"C0-2": 1, "C0-3": 2})])
def test_socratic_route_c(conn, name, want):
    """M15-4：Socratic Electronics（CC BY，附作者答案）→ 路線 C 練習題；只供引用導入、入庫為 practice_only。"""
    qbank.seed_templates(conn)
    tpls = {t["code"]: t for t in qbank.TEMPLATES}
    items = json.loads((cited.DATA_DIR / name).read_text(encoding="utf-8"))["items"]
    per = {}
    for n, it in enumerate(items):
        t = tpls[it["template_code"]]
        per[t["skill_code"]] = per.get(t["skill_code"], 0) + 1
        assert t["code"] in qbank.CITED_ONLY_TEMPLATES
        assert it["attribution"]["url"].startswith("https://www.ibiblio.org/kuphaldt/socratic/output/")
        assert cited.validate_attribution(it["attribution"]) == [], it["ref"]
        assert qbank.validate(t["qtype"], it["content"], "C", it["variables"]) == [], it["ref"]
        it["ref"] = f"TEST-m132-soc{n}"
    assert per == want
    out = cited.import_items(conn, items, actor=ACTOR)
    assert (out["created"], out["failed"]) == (len(items), 0), out["errors"]
    assert all(conn.execute(select(Question.practice_only).where(Question.id.in_(out["ids"]))).scalars())
