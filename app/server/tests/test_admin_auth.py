# 用途：M9-1 後台獨立登錄測試（2026-12-02）：密碼哈希與規則、建帳號、登錄／會話鑑權（日誌記 admin:<帳號>）、
#       連錯 5 次鎖定、停用即踢下線、改密碼後舊會話失效、登出、經代理 403、操作日誌查詢、命令行。
#       用真實 PostgreSQL；測試帳號 t_m91*，IP test-m91*，結束時清理。
from __future__ import annotations

import io
import sys

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import admin_auth, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, AdminUser

client = TestClient(main.app)
NAME = "t_m91admin"
PW = "Testpass1234"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(AdminUser).where(AdminUser.username.startswith("t_m91")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.ip.startswith("test-m91")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.target.startswith("t_m91")))
        s.commit()


@pytest.fixture()
def acct():
    _cleanup()
    with get_engine().begin() as c:
        admin_auth.create_user(c, NAME, PW)
    yield
    _cleanup()


def _login(pw=PW, ip="test-m91a", name=NAME):
    return client.post("/api/admin/login", json={"username": name, "password": pw}, headers={"CF-Connecting-IP": ip})


def test_password_hash_and_rule():
    h = admin_auth.hash_password("abc123defg")
    assert h.startswith("scrypt$") and admin_auth.verify_password("abc123defg", h)
    assert not admin_auth.verify_password("abc123defh", h) and not admin_auth.verify_password("x", "bad")
    admin_auth.check_password_rule("ab12cd3$")  # 8 位含符號可
    for bad in ("short1", "onlyletters", "1234567890", "ab1$cd2", "abcdefg$", "1234567$"):
        with pytest.raises(admin_auth.AdminAuthError):
            admin_auth.check_password_rule(bad)


def test_create_rules(acct):
    with get_engine().begin() as c:
        with pytest.raises(admin_auth.AdminAuthError) as e:
            admin_auth.create_user(c, NAME, PW)
        assert e.value.code == "exists"
        with pytest.raises(admin_auth.AdminAuthError):
            admin_auth.create_user(c, "Bad Name", PW)
        with pytest.raises(admin_auth.AdminAuthError):
            admin_auth.create_user(c, "Bad@Mail.com", PW)
        with pytest.raises(admin_auth.AdminAuthError):
            admin_auth.create_user(c, "t_m91weak", "weak")
        assert NAME in [u["username"] for u in admin_auth.list_users(c)]


def test_login_session_and_audit(acct):
    r = _login()
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    h = {"X-Admin-Session": tok}
    me = client.get("/api/admin/me", headers=h).json()
    assert me == {"actor": "admin:" + NAME, "account": True}
    # 會話可用於現有後台接口
    assert client.get("/api/admin/budget", headers=h).status_code == 200
    assert client.get("/api/admin/me", headers={"X-Admin-Session": "nope"}).status_code == 401
    # 經反向代理一律 403
    assert client.post("/api/admin/login", json={"username": NAME, "password": PW},
                       headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 403
    assert client.get("/api/admin/me", headers={**h, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
    lg = client.get(f"/api/admin/audit?action=admin.login&target={NAME}", headers=h).json()
    assert lg["total"] >= 1 and lg["items"][0]["actor"] == "admin:" + NAME
    assert client.post("/api/admin/logout", headers=h).status_code == 200
    assert client.get("/api/admin/me", headers=h).status_code == 401


def test_lockout_and_unknown(acct):
    r = _login(name="t_m91nobody", pw="whatever1x")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "bad_login"
    for _ in range(admin_auth.MAX_FAILS):
        assert _login(pw="Wrongpass999", ip="test-m91b").status_code == 401
    r = _login(ip="test-m91b")  # 正確密碼也被鎖
    assert r.status_code == 429 and r.json()["detail"]["code"] == "locked"
    with get_engine().begin() as c:  # 命令行重設密碼即解鎖
        admin_auth.set_password(c, NAME, "Newpass56789")
    assert _login(pw="Newpass56789", ip="test-m91b").status_code == 200


def test_ip_limit(acct, monkeypatch):
    monkeypatch.setattr(admin_auth, "IP_FAILS_PER_HOUR", 2)
    for _ in range(2):
        _login(name="t_m91x", pw="Wrongpass999", ip="test-m91c")
    r = _login(ip="test-m91c")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "ip_limited"


def test_disable_and_change_password(acct, monkeypatch):
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr("tok-m91"))
    tok = _login().json()["token"]
    h = {"X-Admin-Session": tok}
    # 共用口令仍可用，但不能改帳號密碼
    assert client.get("/api/admin/me", headers={"X-Admin-Token": "tok-m91"}).json()["account"] is False
    assert client.post("/api/admin/me/password", json={"old": PW, "new": "Another12345"},
                       headers={"X-Admin-Token": "tok-m91"}).status_code == 400
    r = client.post("/api/admin/me/password", json={"old": "wrong", "new": "Another12345"}, headers=h)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_password"
    assert client.post("/api/admin/me/password", json={"old": PW, "new": "short"}, headers=h).status_code == 400
    assert client.post("/api/admin/me/password", json={"old": PW, "new": "Another12345"}, headers=h).status_code == 200
    assert client.get("/api/admin/me", headers=h).status_code == 401  # 改密碼後須重新登錄
    tok2 = _login(pw="Another12345").json()["token"]
    with get_engine().begin() as c:
        admin_auth.set_status(c, NAME, False)
    assert client.get("/api/admin/me", headers={"X-Admin-Session": tok2}).status_code == 401
    assert _login(pw="Another12345").status_code == 401
    with get_engine().begin() as c:
        admin_auth.set_status(c, NAME, True)
        c.execute(update(AdminUser).where(AdminUser.username == NAME).values(fail_count=0))
    assert _login(pw="Another12345").status_code == 200


def test_cli(monkeypatch, capsys):
    _cleanup()
    try:
        monkeypatch.setattr(sys, "stdin", io.StringIO("Clipass12345\n"))
        assert admin_auth.cli(["create", "t_m91cli"]) == 0
        assert admin_auth.cli(["disable", "t_m91cli"]) == 0
        assert admin_auth.cli(["disable", "t_m91none"]) == 1
        assert admin_auth.cli(["bogus"]) == 2
        assert admin_auth.cli(["list"]) == 0
        assert "t_m91cli" in capsys.readouterr().out
        with get_engine().connect() as c:
            assert c.execute(select(AdminUser.status).where(AdminUser.username == "t_m91cli")).scalar() == "disabled"
    finally:
        _cleanup()
