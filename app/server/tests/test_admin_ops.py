# 用途：M9-8 後台運營頁測試（2026-12-02）：頁面只許本機、沿用帳號會話、引用的接口都存在、首頁待辦卡片指向運營頁錨點。
from __future__ import annotations

import re

from fastapi.testclient import TestClient

from pathpilot import admin_home, main

client = TestClient(main.app)


def test_ops_page_local_only_and_session():
    r = client.get("/api/admin/ops")
    assert r.status_code == 200 and "noindex" in r.headers["x-robots-tag"] and r.headers["x-frame-options"] == "DENY"
    t = r.text
    assert 'sessionStorage.getItem("pp_admin_sess")' in t and '"X-Admin-Session":ss' in t and "/api/admin/home" in t
    assert "X-Admin-Token" not in t  # 運營頁只接受帳號會話，不收共用口令
    assert client.get("/api/admin/ops", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 403


def test_ops_page_endpoints_exist():
    t = client.get("/api/admin/ops").text
    used = set(re.findall(r'/api/admin/[a-z\-]+', t))
    routes = {r.path for r in main.app.routes}
    for u in used:
        assert any(p == u or p.startswith(u + "/") for p in routes), u
    for anchor in ("links", "community", "appeals", "reviewers", "spot", "challenges", "questions", "calib", "dispatch"):
        assert f'id="{anchor}"' in t


def test_home_cards_point_to_ops():
    pages = {k: v[1] for k, v in admin_home.MODULES.items()}
    assert pages["appeals_open"] == "/api/admin/ops#appeals"
    assert pages["questions_pending"] == "/api/admin/ops#questions"
    assert pages["links_hidden"] == "/api/admin/ops#links"
    assert pages["community_pending"].startswith("/api/admin/ops#") and pages["community_hidden"].startswith("/api/admin/ops#")
    t = client.get("/api/admin/ops").text
    for p in pages.values():
        if p.startswith("/api/admin/ops#"):
            assert f'id="{p.split("#")[1]}"' in t


def test_ops_page_b_sections_use_existing_endpoints():
    """M9-8（b）：題目審核、校準作品、派單三區引用的接口都在，且所有首頁卡片都有頁面。"""
    t = client.get("/api/admin/ops").text
    for u in ("/api/admin/qbank/questions", "/api/admin/calibration/works", "/api/admin/calibration/exams",
              "/api/admin/review-assignments", "/api/admin/review-assignments/sweep"):
        assert u in t, u
    assert all(v[1] for v in admin_home.MODULES.values())
