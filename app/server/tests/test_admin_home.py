# 用途：M9-2 後台總入口測試（2026-12-02）：入口頁只許本機、待辦計數結構與鑑權、單項失敗記 null 不拖垮整頁、
#       現有後台頁沿用會話。用真實 PostgreSQL；測試帳號 t_m92*，結束時清理。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from pathpilot import admin_auth, admin_home, main
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, AdminUser

client = TestClient(main.app)
NAME = "t_m92admin"
PW = "Testpass1234"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(AdminUser).where(AdminUser.username.startswith("t_m92")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.ip.startswith("test-m92")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.target.startswith("t_m92")))
        s.commit()


@pytest.fixture()
def sess():
    _cleanup()
    with get_engine().begin() as c:
        admin_auth.create_user(c, NAME, PW)
    r = client.post("/api/admin/login", json={"username": NAME, "password": PW}, headers={"CF-Connecting-IP": "test-m92"})
    assert r.status_code == 200, r.text
    yield {"X-Admin-Session": r.json()["token"]}
    _cleanup()


def test_home_page_local_only():
    r = client.get("/api/admin/home")
    assert r.status_code == 200 and "pp_admin_sess" in r.text and "/api/admin/todo" in r.text
    assert "noindex" in r.headers["x-robots-tag"]
    assert client.get("/api/admin/home", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 403


def test_todo_requires_auth_and_shape(sess):
    assert client.get("/api/admin/todo").status_code == 403
    assert client.get("/api/admin/todo", headers={"X-Admin-Session": "nope"}).status_code == 401
    assert client.get("/api/admin/todo", headers={**sess, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
    d = client.get("/api/admin/todo", headers=sess).json()
    assert d["actor"] == "admin:" + NAME and d["account"] is True
    assert [x["key"] for x in d["items"]] == list(admin_home.MODULES)
    for x in d["items"]:
        assert isinstance(x["count"], int) and x["count"] >= 0, x
    assert isinstance(d["reviews_overdue"], int)


def test_todo_single_failure_is_null(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(admin_home.linkcheck, "admin_list", boom)
    with get_engine().connect() as c:
        d = admin_home.todo(c)
    by = {x["key"]: x["count"] for x in d["items"]}
    assert by["links_hidden"] is None
    assert isinstance(by["questions_pending"], int) and isinstance(by["portfolio_manual"], int)


@pytest.mark.parametrize("page", ["annotate", "review", "idproof"])
def test_pages_use_session(page):
    t = client.get(f"/api/admin/{page}").text
    assert 'sessionStorage.getItem("pp_admin_sess")' in t and '"X-Admin-Session":ss' in t and "/api/admin/home" in t
