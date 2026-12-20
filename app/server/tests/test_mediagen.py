# 用途：M3-2b 題圖生成測試（2026-12-01）：提示詞合成（有／無埋錯）、費用估算、假生成器跑通「生成→寫文件→
#       量寬高→記賬→掛接 generated」、失敗記賬不掛接、每日上限跳過、單次上限、dry-run 不調用、ffprobe 實測。
#       不調用真實方舟；用真實 PostgreSQL，沿用 test_finderr 的測試題夾具（TEST-m32 開頭，結束清理）。
from __future__ import annotations

import shutil
import subprocess

import pytest
from sqlalchemy import delete, select

from pathpilot import budget, mediagen
from pathpilot.db import get_engine
from pathpilot.models import GenUsage, QuestionMedia
from test_finderr import ACTOR, qids  # noqa: F401  夾具

from pathpilot import finderr


def _init(qid):
    with get_engine().begin() as c:
        finderr.init_media(c, qid, ACTOR)


def _clean_usage(qid):
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.ref.like(f"q{qid}#%")))


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    """假生成器＋假 ffprobe；返回調用記錄列表。"""
    calls = []

    def gen(kind, prompt):
        calls.append((kind, prompt))
        if "BOOM" in prompt:
            raise RuntimeError("模擬失敗")
        return {"data": b"x", "ext": "jpg" if kind == "image" else "mp4", "tokens": 0 if kind == "image" else 50000,
                "model": "fake-model", "task_id": "t1" if kind == "video" else ""}

    monkeypatch.setattr(mediagen, "probe", lambda p: (1024, 1024, 0.0) if p.suffix == ".jpg" else (854, 480, 5.04))
    monkeypatch.setattr(mediagen, "DAILY_CAP", {"image": 10_000, "video": 10_000})
    return {"gen": gen, "calls": calls, "root": tmp_path}


def test_build_prompt():
    p = mediagen.build_prompt("image", "客廳沙發上的女性", [{"where": "右手", "looks_like": "六根手指", "category": "手指"}])
    assert "客廳沙發上的女性" in p and "右手：六根手指" in p and "不要出現任何文字" in p
    clean = mediagen.build_prompt("video", "店員走過貨架", [])
    assert "沒有任何變形" in clean and "文字、水印" not in clean
    assert len(mediagen.build_prompt("image", "長" * 5000, [])) <= 1800


def test_estimate_cost_llm():
    assert mediagen.estimate_cost("llm", 1, 1_000_000) == budget.PRICE_LLM_CNY_PER_MTOK


def test_estimate_cost():
    assert mediagen.estimate_cost("image", 3, 0) == round(3 * mediagen.PRICE_IMAGE_CNY, 4)
    assert mediagen.estimate_cost("video", 1, 1_000_000) == mediagen.PRICE_VIDEO_CNY_PER_MTOK


def test_generate_attach_and_ledger(qids, fake):
    q = qids["img"]
    _init(q)
    try:
        with get_engine().begin() as c:
            r = mediagen.generate_for_question(c, q, limit=2, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
        assert r["done"] == 2 and r["failed"] == 0
        assert (fake["root"] / f"qbank/q{q}/01.jpg").read_bytes() == b"x"
        with get_engine().connect() as c:
            m = {x.item_no: x for x in c.execute(select(QuestionMedia.__table__).where(QuestionMedia.question_id == q)).all()}
            assert m[1].status == m[2].status == "generated" and m[3].status == "pending"
            assert (m[1].width, m[1].height, m[1].file_rel, m[1].gen_model) == (1024, 1024, f"qbank/q{q}/01.jpg", "fake-model")
            u = c.execute(select(GenUsage.__table__).where(GenUsage.ref.like(f"q{q}#%")).order_by(GenUsage.id)).all()
            assert len(u) == 2 and all(x.ok and x.units == 1 and x.purpose == "qbank" for x in u)
            assert float(u[0].est_cost_cny) == mediagen.PRICE_IMAGE_CNY
            # 再跑一次只取尚未生成的項
            r2 = mediagen.generate_for_question(c, q, limit=1, gen=fake["gen"], actor=ACTOR, dry_run=True)
            assert r2["items"][0]["item"] == 3
    finally:
        _clean_usage(q)


def test_video_duration_and_tokens(qids, fake):
    q = qids["shot"]
    _init(q)
    try:
        with get_engine().begin() as c:
            r = mediagen.generate_for_question(c, q, items=[2], gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
            assert r["done"] == 1 and r["items"][0]["file"].endswith("02.mp4")
            it = c.execute(select(QuestionMedia.__table__).where(QuestionMedia.question_id == q, QuestionMedia.item_no == 2)).one()
            assert it.duration_sec == pytest.approx(5.04) and it.media_type == "video"
            u = c.execute(select(GenUsage.__table__).where(GenUsage.ref == f"q{q}#2")).one()
            assert u.tokens == 50000 and u.task_id == "t1" and float(u.est_cost_cny) == mediagen.estimate_cost("video", 1, 50000)
    finally:
        _clean_usage(q)


def test_failure_recorded_not_attached(qids, fake):
    q = qids["img"]
    _init(q)
    try:
        with get_engine().begin() as c:
            c.execute(QuestionMedia.__table__.update().where(QuestionMedia.question_id == q, QuestionMedia.item_no == 1)
                      .values(gen_prompt="BOOM"))
            r = mediagen.generate_for_question(c, q, items=[1, 2], gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
            assert r["failed"] == 1 and r["done"] == 1 and "模擬失敗" in r["items"][0]["error"]
            st = c.execute(select(QuestionMedia.status).where(QuestionMedia.question_id == q, QuestionMedia.item_no == 1)).scalar_one()
            assert st == "pending"
            bad = c.execute(select(GenUsage.__table__).where(GenUsage.ref == f"q{q}#1")).one()
            assert not bad.ok and bad.units == 0 and float(bad.est_cost_cny) == 0
    finally:
        _clean_usage(q)


def test_daily_cap_and_run_cap(qids, fake, monkeypatch):
    q = qids["img"]
    _init(q)
    try:
        with get_engine().begin() as c:
            monkeypatch.setattr(mediagen, "DAILY_CAP", {"image": mediagen.used_today(c, "image"), "video": 0})
            r = mediagen.generate_for_question(c, q, limit=3, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
            assert r["skipped"] == 3 and r["done"] == 0 and not fake["calls"]
            monkeypatch.setattr(mediagen, "MAX_PER_RUN", 2)
            r = mediagen.generate_for_question(c, q, limit=99, gen=fake["gen"], dry_run=True)
            assert len(r["items"]) == 2 and not fake["calls"]  # dry-run 不調用
    finally:
        _clean_usage(q)


def test_budget_fuse_skips(qids, fake, monkeypatch):
    """M4-2：預算保險絲生效時題庫出圖跳過、不調模型。"""
    q = qids["img"]
    _init(q)
    monkeypatch.setattr(budget, "caps", lambda: {"day": 1e9, "month": 0.0})
    try:
        with get_engine().begin() as c:
            r = mediagen.generate_for_question(c, q, limit=2, gen=fake["gen"], actor=ACTOR, media_root=fake["root"])
            assert r["skipped"] == 2 and r["done"] == 0 and not fake["calls"]
            assert "保险丝" in r["items"][0]["error"]
    finally:
        _clean_usage(q)


def test_requires_init(qids, fake):
    with get_engine().begin() as c, pytest.raises(ValueError):
        mediagen.generate_for_question(c, qids["img"], gen=fake["gen"], media_root=fake["root"])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="無 ffmpeg")
def test_probe_real_files(tmp_path):
    img, vid = tmp_path / "a.jpg", tmp_path / "b.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=64x48", "-frames:v", "1", str(img)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=64x48:d=1", "-pix_fmt", "yuv420p", str(vid)], check=True)
    assert mediagen.probe(img)[:2] == (64, 48)
    w, h, d = mediagen.probe(vid)
    assert (w, h) == (64, 48) and d == pytest.approx(1.0, abs=0.1)
