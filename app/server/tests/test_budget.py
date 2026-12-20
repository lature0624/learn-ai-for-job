# 用途：M4-2 預算保險絲測試（2026-12-01）：分級口徑（ok／near／over、每日上限、手動暫停、評分 110% 硬上限）、
#       北京時間日／月起點、用量賬與職缺判讀 tokens 計入花費、手動暫停寫 app_meta、後台接口（口令＋本機、操作日誌）。
#       用真實 PostgreSQL；測試賬目 ref 以 TEST-m42 開頭，結束清理並恢復暫停開關原值。
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, text

from pathpilot import budget, main, mediagen
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, GenUsage

client = TestClient(main.app)
ACTOR = "test-m42"


@pytest.fixture()
def clean():
    with get_engine().connect() as c:
        orig = budget.is_paused(c)
    yield
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.ref.like("TEST-m42%")))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.like(f"%{ACTOR}%")))
        budget.set_paused(c, orig)


def _status(monkeypatch, day, month, caps=(70.0, 2000.0), paused=False):
    """用假花費算分級：since 為本月起點時返回 month，否則返回 day。"""
    now = datetime(2026, 12, 15, 4, 0, tzinfo=timezone.utc)  # 北京時間 12 月 15 日 12:00
    mstart = budget.month_start(now)
    monkeypatch.setattr(budget, "spent", lambda conn, since: {"ledger": 0, "jobs": 0,
                                                              "total": month if since == mstart else day})
    monkeypatch.setattr(budget, "caps", lambda: {"day": caps[0], "month": caps[1]})
    monkeypatch.setattr(budget, "is_paused", lambda conn: paused)
    return budget.status(None, now)


def test_levels(monkeypatch):
    st = _status(monkeypatch, 10, 500)
    assert st["level"] == "ok" and all(st["allow"].values()) and not st["reasons"]
    st = _status(monkeypatch, 10, 1600)  # 本月 80%
    assert st["level"] == "near" and st["allow"] == {"test": False, "qbank": False, "score": True, "jobs": True, "links": False, "community": False, "identity": False, "baseline": False, "gateway": False}
    assert "80%" in st["reasons"][0]
    st = _status(monkeypatch, 70, 500)  # 今日達上限
    assert st["level"] == "near" and "今日费用已达上限" in st["reasons"]
    st = _status(monkeypatch, 0, 0, paused=True)
    assert st["level"] == "near" and st["paused"] and not st["allow"]["test"]
    st = _status(monkeypatch, 10, 2000)  # 本月 100%
    assert st["level"] == "over" and st["allow"] == {"test": False, "qbank": False, "score": True, "jobs": False, "links": False, "community": False, "identity": False, "baseline": False, "gateway": False}
    st = _status(monkeypatch, 10, 2200)  # 110% 評分也停
    assert not st["allow"]["score"]
    st = _status(monkeypatch, 0, 0, caps=(0, 0))  # 上限設 0 ＝ 全停
    assert st["level"] == "over"


def test_check_raises(monkeypatch):
    _status(monkeypatch, 10, 1600)
    with pytest.raises(budget.BudgetBlocked) as e:
        budget.check(None, "test")
    assert e.value.level == "near" and "暂停" in e.value.msg
    assert budget.check(None, "score")["level"] == "near"
    with pytest.raises(ValueError):
        budget.check(None, "bogus")


def test_time_boundaries():
    t = datetime(2026, 11, 30, 16, 30, tzinfo=timezone.utc)  # 北京時間 12 月 1 日 00:30
    assert budget.day_start(t).day == 1 and budget.month_start(t).month == 12
    t2 = datetime(2026, 11, 30, 15, 59, tzinfo=timezone.utc)  # 北京時間 11 月 30 日 23:59
    assert budget.month_start(t2).month == 11


def test_spent_counts_ledger_and_jobs(clean):
    now = datetime.now(timezone.utc)
    with get_engine().begin() as c:
        before = budget.spent(c, budget.day_start(now))
        mediagen.record_usage(c, "image", "fake", "test", "TEST-m42-a", 1, 0, True)
        mediagen.record_usage(c, "llm", "fake", "qbank", "TEST-m42-b", 1, 1_000_000, True)
        mediagen.record_usage(c, "video", "fake", "test", "TEST-m42-c", 0, 0, False, "失敗不計費")
        after = budget.spent(c, budget.day_start(now))
        assert round(after["ledger"] - before["ledger"], 2) == round(mediagen.PRICE_IMAGE_CNY + budget.PRICE_LLM_CNY_PER_MTOK, 2)
        assert after["jobs"] == before["jobs"]
        assert after["total"] == round(after["ledger"] + after["jobs"], 2)
        bd = budget.breakdown(c, 1)
        assert any(r["purpose"] == "qbank" and r["kind"] == "llm" for r in bd["by_purpose_model"])
        assert "tokens" in bd["jobs"]
    # 職缺判讀：鏡像有 tokens 才計（本月應有採集判讀數據；沒有時只驗證非負）
    with get_engine().connect() as c:
        jt = budget._jobs_tokens(c, budget.month_start(now))
        assert jt >= 0 and budget.spent(c, budget.month_start(now))["jobs"] == round(budget.llm_cost(jt), 2)


def test_pause_flag(clean):
    with get_engine().begin() as c:
        budget.set_paused(c, True)
        assert budget.is_paused(c) and budget.status(c)["paused"]
        budget.set_paused(c, False)
        assert not budget.is_paused(c)


@pytest.fixture()
def admin(monkeypatch):
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr("test-admin-token-m42"))
    return {"X-Admin-Token": "test-admin-token-m42", "X-Admin-Name": ACTOR}


def test_admin_endpoints(clean, admin):
    assert client.get("/api/admin/budget", headers={"X-Admin-Token": "wrong"}).status_code == 403
    assert client.get("/api/admin/budget", headers={**admin, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
    r = client.get("/api/admin/budget?days=7", headers=admin)
    assert r.status_code == 200 and r.json()["status"]["caps"]["month"] == 2000.0 and r.json()["breakdown"]["days"] == 7
    r = client.post("/api/admin/budget/pause", json={"paused": True}, headers=admin)
    assert r.status_code == 200 and r.json()["status"]["paused"] and not r.json()["status"]["allow"]["test"]
    r = client.post("/api/admin/budget/pause", json={"paused": False}, headers=admin)
    assert r.status_code == 200 and not r.json()["status"]["paused"]
    with get_engine().connect() as c:
        acts = c.execute(text("SELECT action FROM admin_audit_log WHERE actor LIKE :a ORDER BY id"),
                         {"a": f"%{ACTOR}%"}).scalars().all()
    assert acts == ["budget.pause", "budget.resume"]


def test_not_enforced_ignores_spend(monkeypatch):
    """2026-12-01 用戶定：BUDGET_ENFORCE=false 時不按花費限制，只有管理員手動暫停生效。"""
    monkeypatch.setenv("BUDGET_ENFORCE", "false")
    get_settings.cache_clear()
    try:
        st = _status(monkeypatch, 500, 99999)
        assert st["level"] == "ok" and all(st["allow"].values()) and st["enforce"] is False
        st = _status(monkeypatch, 0, 0, paused=True)
        assert st["level"] == "near" and not st["allow"]["test"] and st["allow"]["score"]
    finally:
        monkeypatch.setenv("BUDGET_ENFORCE", "true")
        get_settings.cache_clear()
