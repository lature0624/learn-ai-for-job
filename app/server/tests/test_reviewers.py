# 用途：M6-1 同行評審員資格測試（2026-12-02，PRD F-REV-1／2／7）：
#       切換門檻（已驗證滿 10 人開啟）、過渡期平台初評可申請／正式期需平台驗證、申請冪等、未校準不可接單、
#       校準後可接單、正式期過渡評審員自動失去接單資格（種子不受影響）、後台種子授權（備註必填）、暫停／恢復／撤銷／資深、
#       接口鑑權、注銷級聯刪除。用真實 PostgreSQL；號碼 +86 199 0000 61xx，用無人使用的技能 B0-1 測門檻，結束時清理。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from pathpilot import auth, main, reviewers
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import ReviewerGrant, SmsCode, User, UserSkillStatus

client = TestClient(main.app)
SK = "A1-3"
PHONES = {f"u{i}": (f"199000061{i:02d}", f"+86199000061{i:02d}") for i in range(1, 4)}
FILL = [f"+86199000062{i:02d}" for i in range(12)]  # 湊已驗證人數用的假用戶（不登錄）
TOKEN = "test-admin-token-m61"
ADM = {"X-Admin-Token": TOKEN, "X-Admin-Name": "pytest-m61"}


def _cleanup():
    phones = [e for _, e in PHONES.values()] + FILL
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_(phones)) | (SmsCode.ip == "test-m61")))
        s.execute(delete(User).where(User.phone.in_(phones)))
        s.execute(text("DELETE FROM admin_audit_log WHERE actor LIKE '%pytest-m61%'"))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    """u1 A1-3 平台初評、u2 A1-3 平台驗證、u3 未開始；全部已登錄。"""
    _cleanup()
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(TOKEN))
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m61"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m61-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    with get_engine().begin() as c:
        for key, stage in (("u1", "platform_initial"), ("u2", "platform_verified")):
            c.execute(UserSkillStatus.__table__.insert().values(user_id=uid[key], skill_code=SK, stage=stage))
    yield {"h": h, "uid": uid}
    _cleanup()


def _fill_verified(skill: str, n: int) -> None:
    """建 n 個假用戶，該技能已到平台驗證（湊切換門檻）。"""
    with get_engine().begin() as c:
        for e in FILL[:n]:
            u = c.execute(User.__table__.insert().values(phone=e).returning(User.id)).scalar_one()
            c.execute(UserSkillStatus.__table__.insert().values(user_id=u, skill_code=skill, stage="platform_verified"))


def test_required_stages_pure():
    assert reviewers.required_stages(False) == ("platform_initial", "platform_verified", "employer_confirmed")
    assert reviewers.required_stages(True) == ("platform_verified", "employer_confirmed")


def test_threshold_counts_verified_only(env):
    with get_engine().connect() as c:
        base = reviewers.verified_count(c, "B0-1")
    need = reviewers.PEER_OPEN_MIN - base
    if need <= 0 or need > len(FILL):
        pytest.skip("B0-1 線上已驗證人數不適合本測試")
    _fill_verified("B0-1", need - 1)
    with get_engine().connect() as c:
        assert reviewers.skill_mode(c, "B0-1")["peer_open"] is False
    with get_engine().begin() as c:
        u = c.execute(User.__table__.insert().values(phone=FILL[need - 1]).returning(User.id)).scalar_one()
        c.execute(UserSkillStatus.__table__.insert().values(user_id=u, skill_code="B0-1", stage="employer_confirmed"))
    with get_engine().connect() as c:
        m = reviewers.skill_mode(c, "B0-1")
    assert m["peer_open"] is True and m["verified"] == reviewers.PEER_OPEN_MIN


def test_transition_apply_calibrate_and_api(env):
    h, uid = env["h"], env["uid"]
    r = client.get("/api/me/reviewer?script=hans", headers=h["u1"])
    assert r.status_code == 200
    it = {x["skill_code"]: x for x in r.json()["items"]}[SK]
    assert it["eligible"] is True and it["grant"] is None and it["can_review"] is False
    # 未開始的用戶不能申請
    r = client.post(f"/api/me/reviewer/{SK}/apply?script=hans", headers=h["u3"])
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_eligible"
    assert client.get("/api/me/reviewer", headers=h["u3"]).json()["items"] == []
    # 未登錄
    assert client.get("/api/me/reviewer").status_code == 401
    # 過渡期平台初評可申請 → 待校準，冪等
    r = client.post(f"/api/me/reviewer/{SK}/apply?script=hans", headers=h["u1"])
    assert r.status_code == 200 and r.json()["grant"]["status"] == "calibrating" and r.json()["eligible"] is False
    r2 = client.post(f"/api/me/reviewer/{SK}/apply?script=hans", headers=h["u1"])
    assert r2.status_code == 200 and r2.json()["grant"]["status"] == "calibrating"
    with get_engine().begin() as c:
        assert reviewers.is_active(c, uid["u1"], SK) is False
        g = reviewers.mark_calibrated(c, uid["u1"], SK)
        assert g["status"] == "active" and g["calibrated_at"]
        assert reviewers.is_active(c, uid["u1"], SK) is True
        with pytest.raises(reviewers.ReviewerError) as e:
            reviewers.mark_calibrated(c, uid["u3"], SK)
        assert e.value.status == 404
    it = {x["skill_code"]: x for x in client.get("/api/me/reviewer", headers=h["u1"]).json()["items"]}[SK]
    assert it["can_review"] is True
    # 不存在的技能
    assert client.post("/api/me/reviewer/ZZ-9/apply", headers=h["u1"]).status_code == 404


def test_peer_open_drops_transition_reviewer_but_not_seed(env, monkeypatch):
    uid = env["uid"]
    with get_engine().begin() as c:
        reviewers.apply(c, uid["u1"], SK)
        reviewers.mark_calibrated(c, uid["u1"], SK)
        reviewers.seed_grant(c, uid["u3"], SK, "admin:pytest-m61", "社保记录核实：某设计公司")
        reviewers.mark_calibrated(c, uid["u3"], SK)
    monkeypatch.setattr(reviewers, "PEER_OPEN_MIN", 1)  # 已有 u2 平台驗證 → 進入正式期
    with get_engine().begin() as c:
        assert reviewers.skill_mode(c, SK)["peer_open"] is True
        assert reviewers.is_active(c, uid["u1"], SK) is False  # 過渡期評審員不再可接單
        assert reviewers.is_active(c, uid["u3"], SK) is True  # 種子不看階段
        e = reviewers.eligibility(c, uid["u2"], SK)
        assert e["eligible"] is True
    # 正式期平台初評不能新申請（刪掉 u1 授權後再試）
    with get_engine().begin() as c:
        c.execute(delete(ReviewerGrant).where(ReviewerGrant.user_id == uid["u1"]))
        e = reviewers.eligibility(c, uid["u1"], SK)
        assert e["eligible"] is False and "平台验证" in e["reason"]


def test_admin_seed_actions_and_auth(env):
    uid = env["uid"]
    assert client.get("/api/admin/reviewers").status_code == 403
    assert client.get("/api/admin/reviewers", headers={"X-Admin-Token": "wrong"}).status_code == 403
    # 備註必填
    r = client.post("/api/admin/reviewers/seed", json={"user_id": uid["u3"], "skill_code": SK, "note": " "}, headers=ADM)
    assert r.status_code == 400
    r = client.post("/api/admin/reviewers/seed", json={"user_id": 10**12, "skill_code": SK, "note": "x"}, headers=ADM)
    assert r.status_code == 404
    r = client.post("/api/admin/reviewers/seed", json={"user_id": uid["u3"], "skill_code": SK, "note": "公司邮箱核实"},
                    headers=ADM)
    assert r.status_code == 200 and r.json()["source"] == "seed" and r.json()["status"] == "calibrating"
    # 未校準不能設資深
    r = client.post(f"/api/admin/reviewers/{uid['u3']}/{SK}", json={"action": "senior_on"}, headers=ADM)
    assert r.status_code == 409
    with get_engine().begin() as c:
        reviewers.mark_calibrated(c, uid["u3"], SK)
    r = client.post(f"/api/admin/reviewers/{uid['u3']}/{SK}", json={"action": "senior_on"}, headers=ADM)
    assert r.status_code == 200 and r.json()["senior"] is True
    r = client.post(f"/api/admin/reviewers/{uid['u3']}/{SK}", json={"action": "suspend", "note": "抽查偏差大"}, headers=ADM)
    assert r.json()["status"] == "suspended" and r.json()["senior"] is False
    with get_engine().connect() as c:
        assert reviewers.is_active(c, uid["u3"], SK) is False
        # 暫停後校準不會自動恢復
        assert reviewers.mark_calibrated(c, uid["u3"], SK)["status"] == "suspended"
    r = client.post(f"/api/admin/reviewers/{uid['u3']}/{SK}", json={"action": "restore"}, headers=ADM)
    assert r.json()["status"] == "active"
    r = client.post(f"/api/admin/reviewers/{uid['u3']}/{SK}", json={"action": "revoke"}, headers=ADM)
    assert r.json()["status"] == "revoked"
    assert client.post(f"/api/admin/reviewers/{uid['u2']}/{SK}", json={"action": "revoke"}, headers=ADM).status_code == 404
    assert client.post(f"/api/admin/reviewers/{uid['u3']}/{SK}", json={"action": "boom"}, headers=ADM).status_code == 422
    # 名單：只顯示手機後 4 位；門檻進度
    d = client.get(f"/api/admin/reviewers?skill={SK}", headers=ADM).json()
    mine = [x for x in d["items"] if x["user_id"] == uid["u3"]]
    assert mine and mine[0]["phone_tail"] == PHONES["u3"][1][-4:] and "phone" not in mine[0]
    assert any(s["code"] == SK and s["need"] == reviewers.PEER_OPEN_MIN for s in d["skills"])
    assert client.get("/api/admin/reviewers?status=revoked", headers=ADM).status_code == 200
    with get_engine().connect() as c:
        acts = set(c.execute(text("SELECT action FROM admin_audit_log WHERE actor LIKE '%pytest-m61%'")).scalars())
    assert {"reviewer.seed", "reviewer.senior_on", "reviewer.suspend", "reviewer.restore", "reviewer.revoke"} <= acts


def test_account_delete_cascades_grant(env):
    uid, h = env["uid"], env["h"]
    client.post(f"/api/me/reviewer/{SK}/apply", headers=h["u1"])
    r = client.post("/api/me/delete", json={"confirm": "注销"}, headers=h["u1"])
    assert r.status_code == 200
    with get_engine().connect() as c:
        assert c.execute(select(ReviewerGrant).where(ReviewerGrant.user_id == uid["u1"])).first() is None


def test_peer_pending_label(env, monkeypatch):
    """M6-6：F-REV-7「待同行」——平台初評且技能未開啟正式同行評審時標示；開啟後或其他階段不標。"""
    from pathpilot import skills
    uid = env["uid"]
    monkeypatch.setattr(reviewers, "PEER_OPEN_MIN", 10 ** 6)
    with get_engine().connect() as c:
        p = reviewers.peer_pending(c, SK, "platform_initial")
        assert p and p["need"] == 10 ** 6 and "待评审" in p["text"]
        assert reviewers.peer_pending(c, SK, "passed_1") is None
        st = skills.user_status(c, uid["u1"], [SK])[SK]
        assert st["peer_pending"] and st["peer_pending"]["need"] == 10 ** 6
        assert skills.user_status(c, uid["u2"], [SK])[SK]["peer_pending"] is None
    monkeypatch.setattr(reviewers, "PEER_OPEN_MIN", 1)  # u2 已驗證 → 已開啟
    with get_engine().connect() as c:
        assert reviewers.peer_pending(c, SK, "platform_initial") is None
