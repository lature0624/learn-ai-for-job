# 用途：M3-2 找錯題引擎測試（2026-12-01）：評分（命中容差、時間窗、最大匹配、分類、查準／查全率邊界、通過線）、
#       標註校驗、題圖記錄流轉（建項→掛媒體→標註→media_status ready、換文件清標註）、後台接口鑑權與試評分。
#       用真實 PostgreSQL；測試模板代碼以 TEST-m32 開頭，結束時清理。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select

from pathpilot import finderr, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, Question, QuestionMedia, QuestionTemplate

client = TestClient(main.app)
ACTOR = "test-m32"


def ann(cat="手指", box=(0.4, 0.4, 0.2, 0.2), t=None, aid="e1"):
    """一個標註。"""
    return {"id": aid, "category": cat, "box": list(box), "t": t, "note": ""}


def mk(x, y, cat="手指", t=None):
    """一個圈點。"""
    d = {"x": x, "y": y, "category": cat}
    if t is not None:
        d["t"] = t
    return d


# ---------------- 評分（純函數） ----------------

def test_score_perfect_and_clean_items():
    truth = {1: [ann()], 2: [], 3: [ann("光影", (0.1, 0.1, 0.1, 0.1))]}
    r = finderr.score(truth, {1: [mk(0.5, 0.5)], 3: [mk(0.15, 0.15, "光影")]})
    assert (r["tp"], r["fp"], r["fn"]) == (2, 0, 0)
    assert r["precision"] == r["recall"] == r["category_accuracy"] == 1.0 and r["passed"]
    assert r["by_category"]["手指"] == {"total": 1, "found": 1}


def test_score_no_marks_and_no_errors():
    """全部乾淨且不圈 → 1/1 通過；有錯不圈 → 查準率 1、查全率 0、不通過。"""
    assert finderr.score({1: [], 2: []}, {})["passed"]
    r = finderr.score({1: [ann()]}, {})
    assert r["precision"] == 1.0 and r["recall"] == 0.0 and not r["passed"]
    assert r["items"][0]["missed"][0]["category"] == "手指"


def test_score_tolerance_edges():
    truth = {1: [ann(box=(0.4, 0.4, 0.2, 0.2))]}
    assert finderr.score(truth, {1: [mk(0.4 - 0.029, 0.5)]})["tp"] == 1  # 容差內
    assert finderr.score(truth, {1: [mk(0.4 - 0.04, 0.5)]})["tp"] == 0  # 容差外
    assert finderr.score(truth, {"1": [mk(0.5, 0.5)]})["tp"] == 1  # JSON 字符串鍵


def test_score_false_positive_on_clean_and_duplicate_marks():
    """乾淨圖上亂圈 → 誤報；同一錯誤圈兩次只算一次命中，另一次為誤報。"""
    truth = {1: [ann()], 2: []}
    r = finderr.score(truth, {1: [mk(0.5, 0.5), mk(0.45, 0.45)], 2: [mk(0.5, 0.5)]})
    assert (r["tp"], r["fp"], r["fn"]) == (1, 2, 0)
    assert r["precision"] == round(1 / 3, 4) and not r["passed"]
    assert len(r["items"][1]["false_marks"]) == 1


def test_score_max_matching_overlapping_boxes():
    """兩框重疊：貪心可能把第一點配給大框導致第二點落空；最大匹配應配成 2 對。"""
    big = ann(box=(0.0, 0.0, 1.0, 1.0), aid="big")
    small = ann(box=(0.1, 0.1, 0.1, 0.1), aid="small")
    r = finderr.score({1: [big, small]}, {1: [mk(0.15, 0.15), mk(0.8, 0.8)]})
    assert r["tp"] == 2 and r["fn"] == 0


def test_score_category_reported_not_required_by_default():
    truth = {1: [ann("手指")]}
    r = finderr.score(truth, {1: [mk(0.5, 0.5, "光影")]})
    assert r["tp"] == 1 and r["category_accuracy"] == 0.0 and r["passed"]
    assert r["items"][0]["wrong_category"][0]["truth"] == "手指"
    r2 = finderr.score(truth, {1: [mk(0.5, 0.5, "光影")]}, require_category=True)
    assert r2["tp"] == 0 and r2["fp"] == 1 and r2["fn"] == 1


def test_score_prefers_same_category_match():
    """同一點落在兩個不同類別的框內時，優先配給同類別，分類正確率最大。"""
    a1 = ann("手指", (0.4, 0.4, 0.2, 0.2), aid="a")
    a2 = ann("光影", (0.4, 0.4, 0.2, 0.2), aid="b")
    r = finderr.score({1: [a1, a2]}, {1: [mk(0.5, 0.5, "光影")]})
    assert r["tp"] == 1 and r["category_accuracy"] == 1.0
    assert r["items"][0]["missed"][0]["id"] == "a"


def test_score_video_time_window():
    truth = {1: [ann("畫面閃爍", t=[2.0, 3.0])]}
    assert finderr.score(truth, {1: [mk(0.5, 0.5, "畫面閃爍", t=3.9)]})["tp"] == 1
    assert finderr.score(truth, {1: [mk(0.5, 0.5, "畫面閃爍", t=4.2)]})["tp"] == 0
    assert finderr.score(truth, {1: [mk(0.5, 0.5, "畫面閃爍")]})["tp"] == 0  # 缺時間不命中


def test_score_pass_threshold_exactly_80():
    """10 個錯誤找到 8 個、圈 10 點中 8 個命中 → 查準 0.8、查全 0.8 → 通過；再少一個不通過。"""
    truth = {i: [ann(aid=f"e{i}")] for i in range(1, 11)}
    ans = {i: [mk(0.5, 0.5)] for i in range(1, 9)} | {9: [mk(0.05, 0.05)], 10: [mk(0.05, 0.05)]}
    r = finderr.score(truth, ans)
    assert (r["precision"], r["recall"], r["passed"]) == (0.8, 0.8, True)
    ans[8] = [mk(0.05, 0.05)]
    assert not finderr.score(truth, ans)["passed"]


def test_validate_answers():
    cats = finderr.IMG_ERR
    assert finderr.validate_answers({"1": [mk(0.1, 0.1)]}, {1}, "image", cats) == []
    assert finderr.validate_answers({"11": []}, {1}, "image", cats)
    assert finderr.validate_answers({1: [mk(1.2, 0.1)]}, {1}, "image", cats)
    assert finderr.validate_answers({1: [mk(0.1, 0.1, "亂寫")]}, {1}, "image", cats)
    assert finderr.validate_answers({1: [mk(0.1, 0.1)] * 6}, {1}, "image", cats)
    assert finderr.validate_answers({1: [mk(0.1, 0.1, "畫面閃爍")]}, {1}, "video", finderr.SHOT_ERR)  # 缺 t
    assert finderr.validate_answers([], {1}, "image", cats)


def test_validate_annotations():
    cats = finderr.IMG_ERR
    assert finderr.validate_annotations([], "image", cats) == []
    assert finderr.validate_annotations([ann()], "image", cats) == []
    assert finderr.validate_annotations([ann(box=(0.9, 0.1, 0.2, 0.1))], "image", cats)  # 超出畫面
    assert finderr.validate_annotations([ann(box=(0.1, 0.1, 0, 0.1))], "image", cats)  # 寬為 0
    assert finderr.validate_annotations([ann(cat="畫面閃爍")], "image", cats)
    assert finderr.validate_annotations([ann(t=[1, 2])], "image", cats)  # 圖片不應有時段
    assert finderr.validate_annotations([ann(), ann()], "image", cats)  # id 重複
    sc = finderr.SHOT_ERR
    assert finderr.validate_annotations([ann("畫面閃爍", t=[1, 2])], "video", sc, 5.0) == []
    assert finderr.validate_annotations([ann("畫面閃爍", t=[1, 6])], "video", sc, 5.0)  # 超出時長
    assert finderr.validate_annotations([ann("畫面閃爍")], "video", sc, 5.0)  # 缺時段
    assert finderr.validate_annotations([ann()] * 7, "image", cats)


# ---------------- 題圖記錄（數據庫） ----------------

T_IMG = "TEST-m32-img"
T_SHOT = "TEST-m32-shot"
T_FIX = "TEST-m32-fix"


def _content(n=10):
    return {"stem": "找錯", "items": [{"no": i, "gen_prompt": f"提示詞{i}", "planted_errors": []} for i in range(1, n + 1)]}


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(Question).where(Question.template_code.like("TEST-m32%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m32%")))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.like(f"%{ACTOR}%")))


@pytest.fixture()
def qids():
    """建圖片找錯、鏡頭找錯、改腳本各 1 題；返回 {img, shot, fix} → id。"""
    _cleanup()
    base = {"kind": "micro", "time_limit_sec": 300, "gen_instructions": "測試", "active": True, "variables": {}}
    out = {}
    with get_engine().begin() as c:
        for code, skill, qtype, key in ((T_IMG, "A1-3", "find_errors", "img"), (T_SHOT, "B1-4", "find_errors", "shot"),
                                        (T_FIX, "B1-1", "fix_script", "fix")):
            c.execute(QuestionTemplate.__table__.insert().values(
                base | {"code": code, "skill_code": skill, "qtype": qtype, "title": "t", "needs_media": qtype == "find_errors"}))
            out[key] = c.execute(Question.__table__.insert().values(
                template_code=code, skill_code=skill, kind="micro", qtype=qtype, variables={}, combo_key=code,
                content=_content(), status="pending", media_status="pending", gen_model="fake").returning(Question.id)).scalar_one()
    yield out
    _cleanup()


def _ms(qid):
    with get_engine().connect() as c:
        return c.execute(select(Question.media_status).where(Question.id == qid)).scalar_one()


def test_media_flow_to_ready(qids):
    q = qids["img"]
    with get_engine().begin() as c:
        assert finderr.init_media(c, q, ACTOR) == 10
        assert finderr.init_media(c, q, ACTOR) == 0  # 冪等
        items = finderr.list_media(c, q)
        assert [i["item_no"] for i in items] == list(range(1, 11)) and items[0]["media_type"] == "image"
        with pytest.raises(ValueError):  # 未生成不能標註
            finderr.annotate(c, q, 1, [], ACTOR)
        with pytest.raises(ValueError):  # 路徑不安全
            finderr.attach_media(c, q, 1, "../etc/passwd", 10, 10)
        for i in range(1, 11):
            finderr.attach_media(c, q, i, f"qbank/{q}/{i}.jpg", 1024, 1024, gen_model="fake", actor=ACTOR)
        for i in range(1, 10):
            finderr.annotate(c, q, i, [ann()] if i % 2 else [], ACTOR)
    assert _ms(q) == "pending"
    with get_engine().begin() as c:
        with pytest.raises(ValueError):
            finderr.annotate(c, q, 10, [ann(cat="畫面閃爍")], ACTOR)
        finderr.annotate(c, q, 10, [ann()], ACTOR)
    assert _ms(q) == "ready"
    with get_engine().begin() as c:
        truth = finderr.truth_items(c, q)
        assert len(truth) == 10 and len(truth[1]) == 1 and truth[2] == []
        finderr.attach_media(c, q, 3, f"qbank/{q}/3b.jpg", 1024, 1024, actor=ACTOR)  # 換文件 → 清標註
        assert finderr.truth_items(c, q)[3] == []
    assert _ms(q) == "pending"


def test_media_video_and_wrong_type(qids):
    with get_engine().begin() as c:
        finderr.init_media(c, qids["shot"], ACTOR)
        assert finderr.list_media(c, qids["shot"])[0]["media_type"] == "video"
        finderr.attach_media(c, qids["shot"], 1, "qbank/x/1.mp4", 854, 480, 5.0, actor=ACTOR)
        with pytest.raises(ValueError):
            finderr.annotate(c, qids["shot"], 1, [ann("畫面閃爍", t=[4, 6])], ACTOR)
        finderr.annotate(c, qids["shot"], 1, [ann("畫面閃爍", t=[4, 5])], ACTOR)
        with pytest.raises(ValueError):
            finderr.init_media(c, qids["fix"], ACTOR)
        with pytest.raises(KeyError):
            finderr.init_media(c, 10**12, ACTOR)
    with get_engine().connect() as c:
        n = c.execute(select(QuestionMedia.id).where(QuestionMedia.question_id == qids["shot"])).all()
    assert len(n) == 10


# ---------------- 後台接口 ----------------

@pytest.fixture()
def admin_token(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_TOKEN", SecretStr("test-admin-token-m32"))
    monkeypatch.setattr(s, "ADMIN_ALLOW_PROXY", False)
    return {"X-Admin-Token": "test-admin-token-m32", "X-Admin-Name": ACTOR}


def test_admin_media_api(admin_token, qids):
    q = qids["img"]
    assert client.post(f"/api/admin/qbank/questions/{q}/media/init").status_code == 403
    assert client.post(f"/api/admin/qbank/questions/{q}/media/init",
                       headers=admin_token | {"X-Forwarded-For": "1.2.3.4"}).status_code == 403
    r = client.post(f"/api/admin/qbank/questions/{q}/media/init", headers=admin_token)
    assert r.status_code == 200 and r.json()["created"] == 10
    assert client.post(f"/api/admin/qbank/questions/{qids['fix']}/media/init", headers=admin_token).status_code == 400
    assert client.get("/api/admin/qbank/questions/999999999999/media", headers=admin_token).status_code == 404
    url = f"/api/admin/qbank/questions/{q}/media/1/annotations"
    assert client.put(url, json={"annotations": []}, headers=admin_token).status_code == 400  # 未生成
    with get_engine().begin() as c:
        for i in range(1, 11):
            finderr.attach_media(c, q, i, f"qbank/{q}/{i}.jpg", 800, 800, actor=ACTOR)
    r = client.put(url, json={"annotations": [ann()]}, headers=admin_token)
    assert r.status_code == 200 and r.json()["media_status"] == "pending"
    assert client.put(f"/api/admin/qbank/questions/{q}/media/11/annotations", json={"annotations": []},
                      headers=admin_token).status_code == 404
    s = client.post(f"/api/admin/qbank/questions/{q}/score", json={"answers": {"1": [mk(0.5, 0.5)]}}, headers=admin_token)
    assert s.status_code == 200 and s.json()["tp"] == 1
    assert client.post(f"/api/admin/qbank/questions/{q}/score", json={"answers": {"1": [mk(2, 0.5)]}},
                       headers=admin_token).status_code == 400
    with get_engine().connect() as c:
        acts = set(c.execute(select(AdminAuditLog.action).where(AdminAuditLog.actor.like(f"%{ACTOR}%"))).scalars())
    assert {"finderr.init_media", "finderr.annotate"} <= acts


# ---------------- M3-2e 後台標註頁（2026-12-01） ----------------

def test_annotate_page_local_only(monkeypatch):
    """標註頁：本機直連 200 且帶 noindex；經反代 403；頁面不含口令。"""
    monkeypatch.setattr(get_settings(), "ADMIN_ALLOW_PROXY", False)
    r = client.get("/api/admin/annotate")
    assert r.status_code == 200 and "找錯題標註" in r.text and "noindex" in r.headers["x-robots-tag"]
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/api/admin/annotate", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 403


def test_admin_meta_and_media_file(admin_token, qids, tmp_path, monkeypatch):
    """meta 給類別與媒體類型；媒體文件需口令、路徑限制在媒體根目錄內。"""
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    q, s = qids["img"], qids["shot"]
    assert client.get(f"/api/admin/qbank/questions/{q}/meta").status_code == 403
    m = client.get(f"/api/admin/qbank/questions/{q}/meta", headers=admin_token).json()
    assert m["media_type"] == "image" and m["categories"] == list(finderr.IMG_ERR) and m["max_ann"] == finderr.MAX_ANN_PER_ITEM
    assert client.get(f"/api/admin/qbank/questions/{s}/meta", headers=admin_token).json()["media_type"] == "video"
    assert client.get(f"/api/admin/qbank/questions/{qids['fix']}/meta", headers=admin_token).status_code == 400
    assert client.get("/api/admin/qbank/questions/999999999999/meta", headers=admin_token).status_code == 404
    url = f"/api/admin/qbank/questions/{q}/media/1/file"
    assert client.get(url, headers=admin_token).status_code == 404  # 未建項
    with get_engine().begin() as c:
        finderr.init_media(c, q, ACTOR)
    assert client.get(url, headers=admin_token).status_code == 404  # 未生成
    (tmp_path / "qbank").mkdir()
    (tmp_path / "qbank" / "a.jpg").write_bytes(b"\xff\xd8fakejpg")
    (tmp_path.parent / f"outside-{q}.jpg").write_bytes(b"x")
    with get_engine().begin() as c:
        finderr.attach_media(c, q, 1, "qbank/a.jpg", 10, 10, actor=ACTOR)
        finderr.attach_media(c, q, 2, "qbank/missing.jpg", 10, 10, actor=ACTOR)
        # 繞過 attach_media 的路徑檢查，模擬庫內被寫入越界路徑
        c.execute(QuestionMedia.__table__.update().where(QuestionMedia.question_id == q, QuestionMedia.item_no == 3)
                  .values(file_rel=f"../outside-{q}.jpg", status="generated"))
    assert client.get(url).status_code == 403
    assert client.get(url, headers=admin_token | {"X-Forwarded-For": "1.2.3.4"}).status_code == 403
    r = client.get(url, headers=admin_token)
    assert r.status_code == 200 and r.content == b"\xff\xd8fakejpg" and "no-store" in r.headers["cache-control"]
    assert client.get(f"/api/admin/qbank/questions/{q}/media/2/file", headers=admin_token).status_code == 404
    assert client.get(f"/api/admin/qbank/questions/{q}/media/3/file", headers=admin_token).status_code == 404
