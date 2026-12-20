# 用途：M9-5 後台市場數據測試（2026-12-02）：統計結構、列表過濾、詳情原句指紋、更正（AI 級別／崗位族／剔除）疊加到機會頁和
#       技能市場依據、清除更正、隱藏單句／整個職缺原句及恢復、須原因、取值校驗、重複 409、不存在 404、操作日誌、只許本機。
#       用真實 PostgreSQL；在鏡像表插入 key 前綴 TEST-m95- 的合成職缺，後台帳號 t_m95*，結束時清理。
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from pathpilot import admin_auth, main, market_admin
from pathpilot import opportunity as opp
from pathpilot import skills as sk
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, AdminUser, MarketOverride, QuoteHidden

client = TestClient(main.app)
K1, K2 = "TEST-m95-job1", "TEST-m95-job2"
EV1, EV2 = "Proficient in Midjourney m95 for concept art", "熟练使用 Stable Diffusion m95 出图"
ADMIN, PW = "t_m95admin", "Testpass1234"
IPH = {"CF-Connecting-IP": "test-m95"}


def _cleanup():
    with Session(get_engine()) as s:
        for t in ("src_ai_llm", "src_job_level", "src_jobs"):
            s.execute(text(f"DELETE FROM {t} WHERE key LIKE 'TEST-m95-%'"))
        s.execute(delete(MarketOverride).where(MarketOverride.key.like("TEST-m95-%")))
        s.execute(delete(QuoteHidden).where(QuoteHidden.key.like("TEST-m95-%")))
        s.execute(delete(AdminUser).where(AdminUser.username.startswith("t_m95")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.startswith("admin:t_m95")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.ip.startswith("test-m95")))
        s.commit()
    opp.clear_cache()
    sk.clear_cache()


def _ins(c, key, ai_level, family, skills):
    c.execute(text("INSERT INTO src_jobs (key, market, source, url, title, company, description, first_seen, src_hash) "
                   "VALUES (:k, '中國內地', '獵聘', 'https://example.com/m95', 'm95 设计师', 'm95 公司', 'JD m95', "
                   "'2099-01-01', 'x')"), {"k": key})
    c.execute(text("INSERT INTO src_job_level (key, title_std, family, level, years, src_hash) "
                   "VALUES (:k, 'm95 平面设计师', :f, '中级', 3, 'x')"), {"k": key, "f": family})
    c.execute(text("INSERT INTO src_ai_llm (key, level, skills, at, src_hash) VALUES (:k, :l, CAST(:s AS JSONB), "
                   "'2099-01-01T10:00:00', 'x')"), {"k": key, "l": ai_level, "s": json.dumps(skills, ensure_ascii=False)})


@pytest.fixture()
def env():
    """K1：設計、必需、兩條原句；K2：其他崗位族、無。"""
    _cleanup()
    with get_engine().begin() as c:
        _ins(c, K1, "必需", "设计", [
            {"skill": "AI 出图 m95", "level": "必需", "tools": ["Midjourney"], "evidence": EV1, "evidence_zh": "熟练 Midjourney"},
            {"skill": "AI 出图 m95", "level": "加分", "tools": ["Stable Diffusion"], "evidence": EV2}])
        _ins(c, K2, "無", "其他", [])
        admin_auth.create_user(c, ADMIN, PW)
    r = client.post("/api/admin/login", json={"username": ADMIN, "password": PW}, headers=IPH)
    assert r.status_code == 200, r.text
    yield {"adm": {"X-Admin-Session": r.json()["token"]}}
    _cleanup()


def _opp_keys(route="A"):
    with get_engine().connect() as c:
        return {r.key: r for r in opp.get_dataset(c, fresh=True).rows if r.family == opp.ROUTES[route]["family"]}


def _opp_quotes():
    with get_engine().connect() as c:
        ds = opp.get_dataset(c, fresh=True)
    return [q["text"] for q in opp.quotes(ds, "A", "中國內地", limit=100000)["items"] if "m95" in q["text"]]


def test_stats_list_detail(env):
    h = env["adm"]
    r = client.get("/api/admin/market/stats?days=7", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["totals"]["jobs"] >= 2 and "ai_dist" in d and d["values"]["ai_level"][0] == "必需"
    r = client.get("/api/admin/market/jobs", params={"q": "m95"}, headers=h).json()
    assert r["total"] == 2 and {x["key"] for x in r["items"]} == {K1, K2}
    r = client.get("/api/admin/market/jobs", params={"q": "m95", "family": "设计", "ai_level": "必需"}, headers=h).json()
    assert [x["key"] for x in r["items"]] == [K1]
    det = client.get("/api/admin/market/job", params={"key": K1}, headers=h).json()
    assert det["raw"]["ai_level"] == "必需" and det["override"] is None and len(det["quotes"]) == 2
    assert det["quotes"][0]["qhash"] == opp.qhash(EV1) and det["quotes"][1]["text_zh"] is None
    assert client.get("/api/admin/market/job", params={"key": "TEST-m95-none"}, headers=h).status_code == 404


def test_override_applies_and_clears(env):
    h = env["adm"]
    assert K1 in _opp_keys() and K2 not in _opp_keys()
    # 須原因、取值校驗
    r = client.post("/api/admin/market/override", json={"key": K1, "ai_level": "無", "reason": ""}, headers=h)
    assert r.status_code == 400
    r = client.post("/api/admin/market/override", json={"key": K1, "ai_level": "很需要", "reason": "錯判"}, headers=h)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_value"
    # K1 改為「只是提到」→ 不再要求 AI，原句不出；K2 改為設計 → 進入路線 A
    r = client.post("/api/admin/market/override", json={"key": K1, "ai_level": "只是提到", "reason": "只是提到工具"}, headers=h)
    assert r.status_code == 200 and r.json()["action"] == "market.override"
    r = client.post("/api/admin/market/override", json={"key": K2, "family": "设计", "level": "资深", "reason": "是設計崗"}, headers=h)
    assert r.status_code == 200
    rows = _opp_keys()
    assert not rows[K1].needs_ai and rows[K2].level == "资深"
    assert _opp_quotes() == []
    # 相同內容重複 409
    r = client.post("/api/admin/market/override", json={"key": K1, "ai_level": "只是提到", "reason": "再改"}, headers=h)
    assert r.status_code == 409
    # 剔除 → 不計入
    r = client.post("/api/admin/market/override", json={"key": K2, "family": "设计", "exclude": True, "reason": "重複職缺"}, headers=h)
    assert r.status_code == 200 and K2 not in _opp_keys()
    lst = client.get("/api/admin/market/jobs", params={"q": "m95", "corrected": True}, headers=h).json()
    assert lst["total"] == 2
    # 清除 K1 更正 → 恢復必需、原句回來
    r = client.post("/api/admin/market/override", json={"key": K1, "reason": "恢復判讀"}, headers=h)
    assert r.status_code == 200 and r.json()["action"] == "market.override_clear"
    assert _opp_keys()[K1].needs_ai and len(_opp_quotes()) == 2
    r = client.post("/api/admin/market/override", json={"key": K1, "reason": "再清"}, headers=h)
    assert r.status_code == 409
    r = client.post("/api/admin/market/override", json={"key": "TEST-m95-none", "ai_level": "無", "reason": "不存在"}, headers=h)
    assert r.status_code == 404
    with get_engine().connect() as c:
        acts = [x for x, in c.execute(text("SELECT action FROM admin_audit_log WHERE actor = :a ORDER BY id"),
                                       {"a": f"admin:{ADMIN}"})]
    assert acts.count("market.override") == 3 and acts.count("market.override_clear") == 1


def test_quote_hide_and_show(env):
    h = env["adm"]
    h1 = opp.qhash(EV1)
    assert len(_opp_quotes()) == 2
    r = client.post("/api/admin/market/quote", json={"key": K1, "qhash": h1, "hidden": True, "reason": "版權待核"}, headers=h)
    assert r.status_code == 200, r.text
    assert _opp_quotes() == [EV2]
    assert client.post("/api/admin/market/quote", json={"key": K1, "qhash": h1, "hidden": True, "reason": "再隱"},
                       headers=h).status_code == 409
    assert client.post("/api/admin/market/quote", json={"key": K1, "qhash": "0" * 32, "hidden": True, "reason": "無此句"},
                       headers=h).status_code == 404
    assert client.post("/api/admin/market/quote", json={"key": K1, "qhash": "zz", "hidden": True, "reason": "格式"},
                       headers=h).status_code == 400
    # 整個職缺隱藏
    r = client.post("/api/admin/market/quote", json={"key": K1, "qhash": "*", "hidden": True, "reason": "整條不展示"}, headers=h)
    assert r.status_code == 200 and _opp_quotes() == []
    det = client.get("/api/admin/market/job", params={"key": K1}, headers=h).json()
    assert all(q["hidden"] for q in det["quotes"]) and det["all_hidden"]["reason"] == "整條不展示"
    # 技能市場依據也不出
    with get_engine().connect() as c:
        rows, hidden = sk._basis_load(c, "A")
    assert (K1, "*") in hidden and any(r["key"] == K1 for r in rows)
    # 恢復
    for qh in ("*", h1):
        assert client.post("/api/admin/market/quote", json={"key": K1, "qhash": qh, "hidden": False, "reason": "恢復展示"},
                           headers=h).status_code == 200
    assert len(_opp_quotes()) == 2
    corr = client.get("/api/admin/market/corrections", headers=h).json()
    assert not any(x["key"] == K1 for x in corr["hidden"])


def test_skill_basis_quote_filter(env):
    """技能市場依據的原句遵守隱藏。"""
    with get_engine().connect() as c:
        s = {"code": "A1-1", "route": "A", "match_keywords": ["m95"]}
        sk.clear_cache()
        before = market_admin.skills_mod.market_basis(c, s, "mainland")["quotes"]
    assert {q["text"] for q in before} == {EV1, EV2}
    client.post("/api/admin/market/quote", json={"key": K1, "qhash": opp.qhash(EV2), "hidden": True, "reason": "隱藏"},
                headers=env["adm"])
    with get_engine().connect() as c:
        after = sk.market_basis(c, s, "mainland")["quotes"]
    assert [q["text"] for q in after] == [EV1]


def test_local_only_and_auth(env):
    assert client.get("/api/admin/market/stats").status_code in (401, 403)
    r = client.get("/api/admin/market/stats", headers=env["adm"] | {"X-Forwarded-For": "8.8.8.8", "CF-Connecting-IP": "8.8.8.8"})
    assert r.status_code in (401, 403)


def test_basis_cache_reused_until_resync(monkeypatch, need_jobs):
    """過了 5 分鐘但沒有新同步：沿用緩存；同步時間變了：重算。"""
    monkeypatch.setattr(sk, "CACHE_SECONDS", 0)
    with get_engine().connect() as c:
        sk.clear_cache()
        a = sk._basis_load(c, "A")[0]
        assert sk._basis_load(c, "A")[0] is a
        c.execute(text("UPDATE app_meta SET value = value || 'x' WHERE key = 'jobs_sync_at'"))
        b = sk._basis_load(c, "A")[0]
        assert b is not a
        c.rollback()
    sk.clear_cache()


def test_basis_cache_holds_no_jd_text():
    """M15-5：市場依據緩存不留 JD 全文（曾使 API 內存越過上限、全站 504），非用戶地區不留原句。"""
    with get_engine().connect() as c:
        sk.clear_cache()
        for route in ("A", "B", "C"):
            rows, _ = sk._basis_load(c, route)
            assert all("txt" not in r and isinstance(r["hits"], frozenset) for r in rows)
            assert all(r["ai_skills"] is None for r in rows if r["market"] not in sk.MARKET_OF.values())
