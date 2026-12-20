# 用途：M13-2f 練習入口測試（2026-12-11）：只列已上架＋practice_only＋本地判分題；作答視圖不洩露答案；
#       判分逐題對錯、多選順序無關、格式校驗；不寫作答記錄。用真實 PostgreSQL；測試條目 ref 以 TEST-m132f 開頭，結束時清理。
from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from pathpilot import cited, main, qbank
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, Question, TestAttempt as Attempt

BATCH2 = cited.DATA_DIR / "batch2_20261211.json"
ACTOR = "test-m132f"


@pytest.fixture()
def qid():
    """導入一組測試選擇題並上架，返回題號；結束清理。"""
    it = copy.deepcopy(json.loads(BATCH2.read_text(encoding="utf-8"))["items"][0])
    it["ref"] = "TEST-m132f-1"
    with get_engine().begin() as c:
        qbank.seed_templates(c)
        out = cited.import_items(c, [it], actor=ACTOR)
        q = out["ids"][0]
        c.execute(update(Question).where(Question.id == q).values(status="approved"))
    yield q
    with get_engine().begin() as c:
        c.execute(delete(Question).where(Question.variables["來源條目"].astext.like("TEST-m132f%")))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor == ACTOR))


def _content(q: int) -> dict:
    with get_engine().connect() as c:
        return c.execute(select(Question.content).where(Question.id == q)).scalar_one()


def test_list_and_view_hide_answers(qid):
    cl = TestClient(main.app)
    r = cl.get("/api/skills/B0-4/practice?script=hans")
    assert r.status_code == 200
    row = next(x for x in r.json()["items"] if x["id"] == qid)
    assert row["n_items"] == len(_content(qid)["items"]) and row["source"]
    v = cl.get(f"/api/practice/{qid}").json()
    assert v["items"] and v["attribution"]["license"]
    for it in v["items"]:
        assert set(it) == {"q", "type", "options", "images"}  # 不下發 answer／explain
    assert "answer" not in json.dumps(v["items"])


def test_check_scoring_and_no_records(qid):
    cl = TestClient(main.app)
    its = _content(qid)["items"]
    with get_engine().connect() as c:
        n0 = c.execute(select(func.count()).select_from(Attempt)).scalar_one()
    right = [list(reversed(it["answer"])) for it in its]  # 順序無關
    r = cl.post(f"/api/practice/{qid}/check", json={"answers": right}).json()
    assert r["right"] == r["total"] == len(its) and all(x["correct"] for x in r["items"])
    assert all("explain" in x for x in r["items"]) and r["attribution"]
    blank = [[] for _ in its]
    r = cl.post(f"/api/practice/{qid}/check", json={"answers": blank}).json()
    assert r["right"] == 0 and r["items"][0]["answer"] == sorted(its[0]["answer"])
    with get_engine().connect() as c:
        assert c.execute(select(func.count()).select_from(Attempt)).scalar_one() == n0


def test_check_validation(qid):
    cl = TestClient(main.app)
    n = len(_content(qid)["items"])
    assert cl.post(f"/api/practice/{qid}/check", json={"answers": [[0]]}).status_code == 400
    assert cl.post(f"/api/practice/{qid}/check", json={"answers": [[9]] * n}).status_code == 400


def test_hidden_when_not_live(qid):
    cl = TestClient(main.app)
    for vals in ({"status": "retired"}, {"status": "approved", "practice_only": False}):
        with get_engine().begin() as c:
            c.execute(update(Question).where(Question.id == qid).values(**vals))
        assert cl.get(f"/api/practice/{qid}").status_code == 404
        assert qid not in [x["id"] for x in cl.get("/api/skills/B0-4/practice").json()["items"]]


# ---- M13-2g（b，2026-12-11）帶題內圖片的對比選擇題 ----
BATCH4 = cited.DATA_DIR / "batch4_20261211.json"


@pytest.fixture()
def img_qid():
    """導入一組 GenAI-Bench 對比題並上架（先補齊引用素材），返回題號；結束清理。"""
    cited.sync_media()
    it = copy.deepcopy(json.loads(BATCH4.read_text(encoding="utf-8"))["items"][0])
    it["ref"] = "TEST-m132f-img"
    with get_engine().begin() as c:
        qbank.seed_templates(c)
        out = cited.import_items(c, [it], actor=ACTOR)
        assert out["created"] == 1, out
        q = out["ids"][0]
        c.execute(update(Question).where(Question.id == q).values(status="approved"))
    yield q
    with get_engine().begin() as c:
        c.execute(delete(Question).where(Question.variables["來源條目"].astext.like("TEST-m132f%")))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor == ACTOR))


def test_practice_images_served(img_qid):
    cl = TestClient(main.app)
    v = cl.get(f"/api/practice/{img_qid}").json()
    imgs = v["items"][0]["images"]
    assert [m["label"] for m in imgs] == ["A", "B"]
    assert "file" not in json.dumps(v)  # 不洩露本地路徑
    r = cl.get(imgs[1]["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and len(r.content) > 1000
    for bad in (f"/api/practice/{img_qid}/img/0/2", f"/api/practice/{img_qid}/img/99/0", f"/api/practice/{img_qid}/img/-1/0"):
        assert cl.get(bad).status_code == 404, bad
    with get_engine().begin() as c:
        c.execute(update(Question).where(Question.id == img_qid).values(status="retired"))
    assert cl.get(imgs[0]["url"]).status_code == 404  # 下架後圖片也不再提供

