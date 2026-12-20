# 用途：M3-2f 找錯題自然出錯候選測試（2026-12-01）：自然提示詞不含瑕疵要求、輪流出候選（每場景 3 個）、
#       每日上限停止、失敗只記賬、判定校驗（有錯需標框、已放入不可改判）、按方案比例湊題（不夠報差額、
#       優先同場景、寫入標註後 ready）、後台接口權限與流程。不調真實方舟；用真實 PostgreSQL，沿用 test_finderr 夾具。
from __future__ import annotations

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select, update

from pathpilot import candidates, finderr, mediagen
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import GenUsage, Question, QuestionCandidate
from test_finderr import ACTOR, client, qids  # noqa: F401  夾具


def _plan(qid, flawed_nos=(1, 2, 3, 4, 5, 6, 7)):
    """把測試題方案改為：指定項有埋錯，其餘乾淨。"""
    content = {"stem": "找錯", "items": [{"no": i, "gen_prompt": f"場景{i}",
                                         "planted_errors": [{"category": "手指"}] if i in flawed_nos else []}
                                        for i in range(1, 11)]}
    with get_engine().begin() as c:
        c.execute(update(Question).where(Question.id == qid).values(content=content))


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    calls = []

    def gen(kind, prompt):
        calls.append((kind, prompt))
        if "BOOM" in prompt:
            raise RuntimeError("模擬失敗")
        return {"data": b"x", "ext": "jpg" if kind == "image" else "mp4", "tokens": 0 if kind == "image" else 50000,
                "model": "fake-model", "task_id": ""}

    monkeypatch.setattr(mediagen, "probe", lambda p: (1024, 1024, 0.0) if p.suffix == ".jpg" else (854, 480, 5.04))
    monkeypatch.setattr(mediagen, "DAILY_CAP", {"image": 10_000, "video": 10_000})
    monkeypatch.setattr(mediagen, "MEDIA_ROOT", tmp_path)
    yield {"gen": gen, "calls": calls, "root": tmp_path}
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.ref.like("q%c%-%"), GenUsage.model == "fake-model"))
        c.execute(delete(GenUsage).where(GenUsage.ref.like("q%c%-%"), GenUsage.ok.is_(False),
                                         GenUsage.error == "模擬失敗"))


def ann(cat="手指", t=None):
    return {"id": "e1", "category": cat, "box": [0.1, 0.1, 0.2, 0.2], "t": t, "note": "手指多一根"}


def test_natural_prompt():
    p = candidates.natural_prompt("image", "客廳沙發上的女性")
    assert p.startswith("客廳沙發上的女性") and "瑕疵" not in p and "變形" not in p and "水印" in p
    assert candidates.natural_prompt("video", "店員走過貨架") == "店員走過貨架"


def test_generate_round_robin(qids, fake):
    q = qids["img"]
    _plan(q)
    with get_engine().begin() as c:
        r = candidates.generate(c, q, limit=12, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
        assert r["done"] == mediagen.MAX_PER_RUN and r["remaining"] == 30 - mediagen.MAX_PER_RUN
        rows = candidates.list_candidates(c, q)
        assert [(x["src_item"], x["seq"]) for x in rows] == [(i, 1) for i in range(1, 11)]  # 先每個場景第 1 個
        assert all(x["status"] == "generated" and x["file_rel"].startswith(f"qbank/q{q}/cand/") for x in rows)
        assert (fake["root"] / rows[0]["file_rel"]).is_file()
        assert all("瑕疵" not in p for _, p in fake["calls"])
        r2 = candidates.generate(c, q, limit=2, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
        assert [(x["src"], x["seq"]) for x in r2["items"]] == [(1, 2), (2, 2)]
        s = candidates.summary(c, q)
        assert s["need"] == {"flawed": 7, "clean": 3} and s["counts"] == {"generated": 12} and s["to_generate"] == 18
        n_ok = c.execute(select(GenUsage).where(GenUsage.ref.like(f"q{q}c%"), GenUsage.ok.is_(True))).all()
        assert len(n_ok) == 12


def test_generate_cap_failure_dry_run(qids, fake, monkeypatch):
    q = qids["shot"]
    _plan(q)
    with get_engine().begin() as c:
        c.execute(update(Question).where(Question.id == q).values(content={"stem": "x", "items": [
            {"no": 1, "gen_prompt": "BOOM", "planted_errors": []}, {"no": 2, "gen_prompt": "ok", "planted_errors": []}]}))
        d = candidates.generate(c, q, limit=2, gen=fake["gen"], dry_run=True)
        assert len(d["items"]) == 2 and not fake["calls"]
        r = candidates.generate(c, q, limit=2, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
        assert r["failed"] == 1 and r["done"] == 1  # 失敗不建記錄，下次重試
        rows = candidates.list_candidates(c, q)
        assert len(rows) == 1 and rows[0]["media_type"] == "video" and rows[0]["duration_sec"] == 5.04
        monkeypatch.setattr(mediagen, "DAILY_CAP", {"image": 0, "video": 0})
        r = candidates.generate(c, q, limit=2, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
        assert r["skipped"] == 1 and r["done"] == 0  # 到上限即停


def _mk(c, q, src, seq, kind="image"):
    return c.execute(QuestionCandidate.__table__.insert().values(
        question_id=q, src_item=src, seq=seq, media_type=kind, gen_prompt=f"場景{src}", file_rel=f"qbank/q{q}/cand/{src}-{seq}.jpg",
        width=1024, height=1024, gen_model="fake", annotations=[]).returning(QuestionCandidate.id)).scalar_one()


def test_decide_and_fill(qids):
    q = qids["img"]
    _plan(q)
    with get_engine().begin() as c:
        ids = {(s, k): _mk(c, q, s, k) for s in range(1, 11) for k in (1, 2)}
        with pytest.raises(ValueError):
            candidates.decide(c, ids[(1, 1)], "flawed", [], ACTOR)  # 有錯需標框
        with pytest.raises(ValueError):
            candidates.decide(c, ids[(1, 1)], "flawed", [ann("畫面閃爍")], ACTOR)  # 類別不符
        with pytest.raises(ValueError):
            candidates.decide(c, ids[(1, 1)], "maybe", [], ACTOR)
        r = candidates.decide(c, ids[(1, 1)], "flawed", [ann()], ACTOR)
        assert r["status"] == "flawed" and r["annotations"][0]["category"] == "手指" and r["decided_by"] == ACTOR
        # 場景 2–6 的第 1 個有錯（共 6 個，還差 1），場景 8 的兩個乾淨、場景 1 第 2 個乾淨（3 個），其他棄用
        for s in range(2, 7):
            candidates.decide(c, ids[(s, 1)], "flawed", [ann()], ACTOR)
        for key in ((8, 1), (8, 2), (1, 2)):
            candidates.decide(c, ids[key], "clean", [ann()], ACTOR)  # 乾淨會清空標註
        candidates.decide(c, ids[(9, 1)], "discarded", [], ACTOR)
        with pytest.raises(ValueError, match="有錯還差 1 個"):
            candidates.fill(c, q, ACTOR)
        candidates.decide(c, ids[(7, 2)], "flawed", [ann(), ann() | {"id": "e2"}], ACTOR)
        out = candidates.fill(c, q, ACTOR)
        assert out["media_status"] == "ready" and len(out["filled"]) == 10
        by_item = {f["item"]: f for f in out["filled"]}
        assert by_item[1]["candidate"] == ids[(1, 1)] and by_item[7]["candidate"] == ids[(7, 2)]  # 優先同場景
        assert by_item[8]["verdict"] == "clean" and by_item[8]["candidate"] in (ids[(8, 1)], ids[(8, 2)])
        media = {m["item_no"]: m for m in finderr.list_media(c, q)}
        assert len(media[7]["annotations"]) == 2 and media[8]["annotations"] == [] and media[1]["gen_prompt"] == "場景1"
        assert all(m["status"] == "annotated" for m in media.values())
        assert candidates.summary(c, q)["counts"]["used"] == 10
        with pytest.raises(ValueError, match="不能改判"):
            candidates.decide(c, ids[(1, 1)], "discarded", [], ACTOR)
        assert candidates.fill(c, q, ACTOR)["filled"] == []  # 已全部標完：沒有空位，重複調用不放入


@pytest.fixture()
def admin_token(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_TOKEN", SecretStr("test-admin-token-m32f"))
    return {"X-Admin-Token": "test-admin-token-m32f", "X-Admin-Name": ACTOR}


def test_admin_candidate_api(admin_token, qids, tmp_path, monkeypatch):
    q = qids["img"]
    _plan(q, flawed_nos=(1,))
    import pathpilot.main as m
    monkeypatch.setattr(m, "MEDIA_ROOT", tmp_path)
    with get_engine().begin() as c:
        cid = _mk(c, q, 1, 1)
    (tmp_path / f"qbank/q{q}/cand").mkdir(parents=True)
    (tmp_path / f"qbank/q{q}/cand/1-1.jpg").write_bytes(b"\xff\xd8\xff")
    assert client.get(f"/api/admin/qbank/questions/{q}/candidates").status_code == 403
    r = client.get(f"/api/admin/qbank/questions/{q}/candidates", headers=admin_token)
    assert r.status_code == 200 and r.json()["summary"]["need"] == {"flawed": 1, "clean": 9}
    assert client.get(f"/api/admin/qbank/candidates/{cid}/file", headers=admin_token).status_code == 200
    assert client.get(f"/api/admin/qbank/candidates/{cid}/file", headers=admin_token | {"X-Forwarded-For": "1.2.3.4"}).status_code == 403
    assert client.put(f"/api/admin/qbank/candidates/{cid}/decision", headers=admin_token,
                      json={"verdict": "flawed", "annotations": []}).status_code == 400
    r = client.put(f"/api/admin/qbank/candidates/{cid}/decision", headers=admin_token,
                   json={"verdict": "flawed", "annotations": [ann()]})
    assert r.status_code == 200 and r.json()["summary"]["counts"] == {"flawed": 1}
    r = client.post(f"/api/admin/qbank/questions/{q}/candidates/fill", headers=admin_token)
    assert r.status_code == 400 and "乾淨還差 9 個" in r.json()["detail"]
    assert client.put("/api/admin/qbank/candidates/999999999/decision", headers=admin_token,
                      json={"verdict": "clean"}).status_code == 404
