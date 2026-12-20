# 用途：M9-3 後台用戶管理測試（2026-12-02）：按 ID／後 4 位查找只給掩碼、概況計數、封禁須原因並踢下線、
#       封禁後不能登錄且不派評審單、解封恢復、代為注銷須二次確認並刪除帳號、操作日誌記後台帳號不記手機號、只許本機。
#       用真實 PostgreSQL；號碼 +86 199 0009 301x、後台帳號 t_m93*，結束時清理。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import admin_auth, auth, main, reviewers, user_admin
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, AdminUser, AuthSession, ReviewerGrant, SmsCode, User

client = TestClient(main.app)
PHONES = {"u1": ("19900093011", "+8619900093011"), "u2": ("19900093012", "+8619900093012")}
ADMIN, PW = "t_m93admin", "Testpass1234"
IPH = {"CF-Connecting-IP": "test-m93"}


def _cleanup():
    phones = [e for _, e in PHONES.values()]
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_(phones))).scalars())
        s.execute(delete(SmsCode).where(SmsCode.phone.in_(phones) | (SmsCode.ip == "test-m93")))
        s.execute(delete(User).where(User.phone.in_(phones)))
        s.execute(delete(AdminUser).where(AdminUser.username.startswith("t_m93")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.startswith("admin:t_m93")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.ip.startswith("test-m93")))
        for i in ids:
            s.execute(delete(AdminAuditLog).where(AdminAuditLog.target == f"user:{i}"))
        s.commit()


def _login(sent, key):
    p, e = PHONES[key]
    assert client.post("/api/auth/sms/send", json={"phone": p}, headers=IPH).status_code == 200
    return client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": "dev-m93-shared",
                                                "agree_terms": True, "agree_xborder": True}, headers=IPH)


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """2 個用戶（同一設備登錄）＋1 個後台帳號會話。"""
    _cleanup()
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key in PHONES:
        r = _login(sent, key)
        assert r.status_code == 200, r.text
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    with get_engine().begin() as c:
        admin_auth.create_user(c, ADMIN, PW)
    r = client.post("/api/admin/login", json={"username": ADMIN, "password": PW}, headers=IPH)
    assert r.status_code == 200, r.text
    yield {"h": h, "uid": uid, "adm": {"X-Admin-Session": r.json()["token"]}, "sent": sent}
    _cleanup()


def test_search_and_overview(env):
    adm, uid = env["adm"], env["uid"]
    assert client.get("/api/admin/users", params={"q": "3011"}).status_code == 403
    assert client.get("/api/admin/users", params={"q": "3011"}, headers={**adm, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
    d = client.get("/api/admin/users", params={"q": "3011"}, headers=adm).json()
    assert d["mode"] == "last4" and [x["id"] for x in d["items"]] == [uid["u1"]]
    assert d["items"][0]["phone_masked"] == "199****3011"
    assert "19900093011" not in str(d)
    if len(str(uid["u2"])) != 4:      # 測試庫的編號會一路漲；剛好 4 位時純數字按手機尾號查，要寫 id:
        d = client.get("/api/admin/users", params={"q": str(uid["u2"])}, headers=adm).json()
        assert d["mode"] == "id" and [x["id"] for x in d["items"]] == [uid["u2"]]
    d = client.get("/api/admin/users", params={"q": f"id:{uid['u2']}"}, headers=adm).json()
    assert [x["id"] for x in d["items"]] == [uid["u2"]]
    assert client.get("/api/admin/users", params={"q": "abc"}, headers=adm).status_code == 400
    o = client.get(f"/api/admin/users/{uid['u1']}", headers=adm).json()
    assert o["status"] == "active" and o["counts"]["sessions_active"] == 1 and o["counts"]["devices"] == 1
    assert o["counts"]["other_accounts_on_devices"] == 1 and o["points"] == 0
    assert o["delete_confirm"] == f"注销{uid['u1']}" and "19900093011" not in str(o)
    assert client.get("/api/admin/users/999999999", headers=adm).status_code == 404


def test_ban_kicks_out_blocks_login_and_dispatch(env, monkeypatch):
    adm, uid, h, sent = env["adm"], env["uid"], env["h"], env["sent"]
    u = uid["u1"]
    assert client.get("/api/auth/me", headers=h["u1"]).status_code == 200
    assert client.post(f"/api/admin/users/{u}/ban", json={"reason": " "}, headers=adm).status_code == 400
    r = client.post(f"/api/admin/users/{u}/ban", json={"reason": "刷题 作弊"}, headers=adm)
    assert r.status_code == 200 and r.json()["sessions_revoked"] == 1
    assert client.post(f"/api/admin/users/{u}/ban", json={"reason": "再次"}, headers=adm).status_code == 409
    assert client.get("/api/auth/me", headers=h["u1"]).status_code in (401, 403)
    assert client.get("/api/auth/me", headers=h["u2"]).status_code == 200  # 他人不受影響
    with get_engine().connect() as c:
        assert c.execute(select(AuthSession.revoked_at).where(AuthSession.user_id == u)).scalar() is not None
    # 封禁後再登錄被拒
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    with get_engine().begin() as c:  # 跳過 60 秒重發限制
        c.execute(delete(SmsCode).where(SmsCode.phone == PHONES["u1"][1]))
    assert _login(sent, "u1").status_code == 403
    o = client.get(f"/api/admin/users/{u}", headers=adm).json()
    assert o["status"] == "banned" and o["ban_reason"] == "刷题 作弊" and o["banned_at"]
    # 種子評審授權仍在，但封禁期間不可接單
    with get_engine().begin() as c:
        c.execute(ReviewerGrant.__table__.insert().values(user_id=u, skill_code="A1-1", source="seed", status="active"))
        assert reviewers.is_active(c, u, "A1-1") is False
    # 解封
    assert client.post(f"/api/admin/users/{uid['u2']}/unban", json={"reason": "誤操作"}, headers=adm).status_code == 409
    assert client.post(f"/api/admin/users/{u}/unban", json={"reason": "申訴通過"}, headers=adm).status_code == 200
    with get_engine().connect() as c:
        assert reviewers.is_active(c, u, "A1-1") is True
        row = c.execute(select(User.status, User.ban_reason, User.banned_at).where(User.id == u)).first()
        assert tuple(row) == ("active", "", None)
        logs = c.execute(select(AdminAuditLog.actor, AdminAuditLog.action, AdminAuditLog.detail)
                         .where(AdminAuditLog.target == f"user:{u}").order_by(AdminAuditLog.id)).all()
    assert [(a, b) for a, b, _ in logs] == [("admin:" + ADMIN, "user.ban"), ("admin:" + ADMIN, "user.unban")]
    assert "19900093011" not in str(logs)
    with get_engine().begin() as c:
        c.execute(delete(SmsCode).where(SmsCode.phone == PHONES["u1"][1]))
    assert _login(sent, "u1").status_code == 200


def test_admin_delete_needs_confirm(env):
    adm, uid = env["adm"], env["uid"]
    u = uid["u2"]
    url = f"/api/admin/users/{u}/delete"
    assert client.post(url, json={"confirm": "注销", "reason": "用戶來信要求"}, headers=adm).status_code == 400
    assert client.post(url, json={"confirm": f"注销{uid['u1']}", "reason": "用戶來信要求"}, headers=adm).status_code == 400
    assert client.post(url, json={"confirm": f"注销{u}", "reason": ""}, headers=adm).status_code == 400
    r = client.post(url, json={"confirm": f"注销{u}", "reason": "用戶來信要求"}, headers=adm)
    assert r.status_code == 200 and r.json()["stats"]["attempts"] == 0
    with get_engine().connect() as c:
        assert c.execute(select(User.id).where(User.id == u)).first() is None
        assert c.execute(select(User.id).where(User.id == uid["u1"])).first() is not None
        acts = list(c.execute(select(AdminAuditLog.action).where(AdminAuditLog.target == f"user:{u}")).scalars())
    assert "user.admin_delete" in acts and "account_delete" in acts
    assert client.post(url, json={"confirm": f"注销{u}", "reason": "再刪"}, headers=adm).status_code == 404


def test_reason_rules():
    with pytest.raises(user_admin.UserAdminError):
        user_admin._reason("a")
    with pytest.raises(user_admin.UserAdminError):
        user_admin._reason("x" * 201)
    assert user_admin._reason("  多  空格  ") == "多 空格"
