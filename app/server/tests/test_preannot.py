# 用途：M13-3 找錯題候選 AI 預標註測試（2026-12-12）：提示詞只列該題類別、模型輸出校驗（非法類別／越界框丟棄、
#       視頻按幀序號換算時段）、寫入 ai_preannot 不改 status、主模型失敗換備用、跳過已預標註、一鍵採用走 decide。
#       後台一鍵採用接口（權限、無預標註 400、採用後 summary、已判定 400、不存在 404、標註頁含預標註面板）。
#       不調真實百煉；用真實 PostgreSQL，沿用 test_finderr／test_candidates 夾具。
from __future__ import annotations

import pytest
from sqlalchemy import delete, select

from pathpilot import candidates, grading, preannot
from pathpilot.db import get_engine
from pathpilot.models import GenUsage, QuestionCandidate
from pathpilot.qbank import IMG_ERR, SHOT_ERR
from test_candidates import _plan, fake  # noqa: F401  夾具
from test_finderr import ACTOR, admin_token, client, qids  # noqa: F401  夾具


@pytest.fixture()
def media(monkeypatch):
    monkeypatch.setattr(grading, "image_jpeg", lambda p: b"jpg")
    monkeypatch.setattr(grading, "video_frames", lambda p, d, n=4: [b"f"] * 4)
    yield
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.ref.like("c%pre"), GenUsage.model.like("fake%")))


def _gen(q, fake, n=3):  # noqa: F811
    _plan(q)
    with get_engine().begin() as c:
        candidates.generate(c, q, limit=n, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
        return [x["id"] for x in candidates.list_candidates(c, q)]


def grader_with(out, fail_first=False):
    calls = []

    def g(model, system, text, imgs):
        calls.append((model, text, len(imgs)))
        if fail_first and len(calls) == 1:
            raise RuntimeError("主模型掛了")
        return {"out": out, "tokens": 100, "model": "fake-" + model}
    g.calls = calls
    return g


def test_prompt_lists_only_categories():
    p = preannot.build_prompt("image", IMG_ERR, "客廳沙發")
    assert all(c in p for c in IMG_ERR) and "客廳沙發" in p and "frame" not in p
    v = preannot.build_prompt("video", SHOT_ERR, "店員", 4)
    assert "4 帧" in v and "frame" in v


def test_normalize_drops_invalid_and_maps_frames():
    out = {"verdict": "flawed", "errors": [
        {"category": "手指", "box": [0.1, 0.1, 0.2, 0.2], "note": "六指"},
        {"category": "不存在", "box": [0.1, 0.1, 0.2, 0.2]},
        {"category": "光影", "box": [0.1, 0.1, -0.2, 0.2]}, "垃圾"]}
    r = preannot.normalize(out, "image", IMG_ERR, 0, 1)
    assert r["verdict"] == "flawed" and len(r["annotations"]) == 1 and r["dropped"] == 3
    assert r["annotations"][0]["t"] is None
    v = preannot.normalize({"errors": [{"category": "畫面閃爍", "box": [0, 0, 1, 1], "frame": 4}]}, "video", SHOT_ERR, 5.0, 4)
    t = v["annotations"][0]["t"]
    assert t[0] <= 4.5 <= t[1] and t[1] <= 5.0
    assert preannot.normalize({"verdict": "flawed", "errors": []}, "image", IMG_ERR, 0, 1)["verdict"] == "unsure"


def test_normalize_accepts_simplified_categories():
    """M13-3（c）：模型用簡體回答類別（材质、透视、肢体异常）也要對回繁體類別，不能整框丟掉。"""
    out = {"verdict": "flawed", "errors": [
        {"category": "材质", "box": [0.1, 0.1, 0.2, 0.2]}, {"category": " 透视 ", "box": [0.5, 0.5, 0.2, 0.2]},
        {"category": "文字乱码", "box": [0.3, 0.3, 0.1, 0.1]}]}
    r = preannot.normalize(out, "image", IMG_ERR, 0, 1)
    assert r["dropped"] == 0 and [a["category"] for a in r["annotations"]] == ["材質", "透視", "文字亂碼"]
    v = preannot.normalize({"errors": [{"category": "肢体异常", "box": [0, 0, 1, 1], "frame": 1}]}, "video", SHOT_ERR, 5.0, 4)
    assert v["annotations"][0]["category"] == "肢體異常"
    assert preannot.match_category("其他", IMG_ERR) is None and preannot.match_category(None, IMG_ERR) is None


def test_fix_box_and_unsure():
    """M13-3（c）：0–1000 刻度、角座標、輕微越界的框修正後保留；丟棄的框記原因；模型判有錯但無合格框→unsure。"""
    assert preannot.fix_box([100, 200, 300, 100]) == [0.1, 0.2, 0.3, 0.1]
    assert preannot.fix_box([0.6, 0.5, 0.9, 0.8]) == [0.6, 0.5, 0.3, 0.3]  # 角座標
    assert preannot.fix_box([0.9, 0.1, 0.15, 0.2]) == [0.9, 0.1, 0.1, 0.2]  # 越界裁回
    assert preannot.fix_box("x") == "x" and preannot.fix_box([0, 0, 0, 0]) == [0, 0, 0, 0]
    r = preannot.normalize({"verdict": "flawed", "errors": [{"category": "其他", "box": [0.1, 0.1, 0.1, 0.1]}]},
                           "image", IMG_ERR, 0, 1)
    assert r["verdict"] == "unsure" and r["dropped"] == 1 and r["drops"][0]["raw"]["category"] == "其他"
    assert "類別" in r["drops"][0]["why"][0]
    assert preannot.normalize({"verdict": "clean", "errors": []}, "image", IMG_ERR, 0, 1)["verdict"] == "clean"


def test_adopt_refuses_unsure(qids, fake, media):  # noqa: F811
    q = qids["img"]
    cid = _gen(q, fake, 1)[0]
    g = grader_with({"verdict": "flawed", "errors": [{"category": "其他", "box": [0.1, 0.1, 0.1, 0.1]}]})
    with get_engine().begin() as c:
        assert preannot.annotate_one(c, cid, grader=g, media_root=fake["root"])["verdict"] == "unsure"
        with pytest.raises(ValueError):
            preannot.adopt(c, cid, ACTOR)


def test_run_writes_preannot_keeps_status(qids, fake, media):  # noqa: F811
    q = qids["img"]
    ids = _gen(q, fake)
    g = grader_with({"verdict": "flawed", "reason": "手指異常",
                     "errors": [{"category": "手指", "box": [0.2, 0.3, 0.1, 0.1], "note": "多一根"}]}, fail_first=True)
    with get_engine().begin() as c:
        r = preannot.run(c, q, limit=2, grader=g, media_root=fake["root"], actor=ACTOR)
        assert r["done"] == 2 and r["failed"] == 0
        assert g.calls[0][0] != g.calls[1][0]  # 主模型失敗後換備用
        rows = {x["id"]: x for x in candidates.list_candidates(c, q)}
        p = rows[ids[0]]["ai_preannot"]
        assert p["verdict"] == "flawed" and p["annotations"][0]["category"] == "手指" and p["model"].startswith("fake-")
        assert all(x["status"] == "generated" and x["annotations"] == [] for x in rows.values())
        assert preannot.pending(c, q) == [ids[2]]  # 已預標註的跳過
        n_fail = c.execute(select(GenUsage).where(GenUsage.ref == f"c{ids[0]}pre", GenUsage.ok.is_(False))).all()
        assert len(n_fail) == 1


def test_video_and_missing_file(qids, fake, media):  # noqa: F811
    q = qids["shot"]
    ids = _gen(q, fake, 2)
    g = grader_with({"verdict": "clean", "errors": []})
    with get_engine().begin() as c:
        r = preannot.annotate_one(c, ids[0], grader=g, media_root=fake["root"], actor=ACTOR)
        assert r["verdict"] == "clean" and g.calls[0][2] == 4
        (fake["root"] / candidates.get(c, ids[1])["file_rel"]).unlink()
        r2 = preannot.annotate_one(c, ids[1], grader=g, media_root=fake["root"], actor=ACTOR)
        assert "error" in r2 and len(g.calls) == 1


def test_adopt(qids, fake, media):  # noqa: F811
    q = qids["img"]
    ids = _gen(q, fake, 2)
    with get_engine().begin() as c:
        with pytest.raises(ValueError):
            preannot.adopt(c, ids[0], ACTOR)
        preannot.annotate_one(c, ids[0], grader=grader_with(
            {"errors": [{"category": "文字亂碼", "box": [0.5, 0.5, 0.2, 0.1]}]}), media_root=fake["root"], actor=ACTOR)
        r = preannot.adopt(c, ids[0], ACTOR)
        assert r["status"] == "flawed" and r["annotations"][0]["category"] == "文字亂碼"
        st = c.execute(select(QuestionCandidate.status).where(QuestionCandidate.id == ids[1])).scalar_one()
        assert st == "generated"


def test_admin_adopt_api(admin_token, qids, fake, media):  # noqa: F811
    q = qids["img"]
    ids = _gen(q, fake, 2)
    with get_engine().begin() as c:
        preannot.annotate_one(c, ids[0], grader=grader_with({"verdict": "clean", "errors": []}),
                              media_root=fake["root"], actor=ACTOR)
    url = f"/api/admin/qbank/candidates/{ids[0]}/adopt"
    assert client.post(url).status_code == 403
    assert client.post(url, headers=admin_token | {"X-Forwarded-For": "1.2.3.4"}).status_code == 403
    assert client.post(f"/api/admin/qbank/candidates/{ids[1]}/adopt", headers=admin_token).status_code == 400
    r = client.get(f"/api/admin/qbank/questions/{q}/candidates", headers=admin_token)
    assert r.json()["items"][0]["ai_preannot"]["verdict"] == "clean"
    r = client.post(url, headers=admin_token)
    assert r.status_code == 200 and r.json()["item"]["status"] == "clean"
    assert r.json()["summary"]["counts"].get("clean") == 1
    assert client.post("/api/admin/qbank/candidates/999999999/adopt", headers=admin_token).status_code == 404
    html = client.get("/api/admin/annotate").text
    assert "ai_adopt" in html and "/adopt" in html
