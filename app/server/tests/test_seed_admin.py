# 用途：M9-7 後台種子評審測試（2026-12-02）：專業崗位已驗證用戶列表（只含已驗證、排除封禁、關鍵詞過濾、技能階段與授權）、
#       查看證明（郵箱域名／社保識別摘要／作品主頁核對方式）、按技能授權（須已驗證身份作依據、備註必填、待校準、
#       已是評審員 409、撤銷後可重新授權、封禁 409、操作日誌）、接口鑑權。
#       用真實 PostgreSQL；號碼 +86 199 0000 97xx，結束時清理。
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from pathpilot import main, reviewers, seed_admin
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.identity_proofs import now
from pathpilot.models import IdentityProof, PortfolioCheck, ReviewerGrant, User, UserSkillStatus, WorkIdentity

client = TestClient(main.app)
SK = "A1-3"
PH = [f"+86199000097{i:02d}" for i in range(4)]
TOKEN = "test-admin-token-m97"
ADM = {"X-Admin-Token": TOKEN, "X-Admin-Name": "pytest-m97"}
CO = "m97测试设计公司"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(User).where(User.phone.in_(PH)))
        s.execute(text("DELETE FROM admin_audit_log WHERE actor LIKE '%pytest-m97%'"))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    """u0 郵箱＋社保已驗證、A1-3 平台初評；u1 作品主頁已驗證；u2 只有審核中身份；u3 已驗證但封禁。"""
    _cleanup()
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(TOKEN))
    t = now()
    ids: dict = {}
    with get_engine().begin() as c:
        u = [c.execute(User.__table__.insert().values(phone=p).returning(User.id)).scalar_one() for p in PH]
        c.execute(User.__table__.update().where(User.id == u[3]).values(status="banned", ban_reason="m97"))
        W = WorkIdentity.__table__

        def wi(uid, method, company, title, status="verified", detail="", dt=0):
            return c.execute(W.insert().values(user_id=uid, method=method, company=company, title=title, detail=detail,
                                               status=status, verified_at=(t - timedelta(minutes=dt)) if status == "verified" else None)
                             .returning(W.c.id)).scalar_one()
        ids["email"] = wi(u[0], "email", CO, "视觉设计师", detail="m97design.cn", dt=5)
        ids["social"] = wi(u[0], "social", CO, "视觉设计师", dt=3)
        c.execute(IdentityProof.__table__.insert().values(
            user_id=u[0], identity_id=ids["social"], kind="cn_social", company=CO, title="视觉设计师", files=[],
            stage="approved", ai_status="done", note="", decided_by="admin:x", decided_at=t, submitted_at=t,
            files_deleted_at=t, ai_result={"doc_type": "社保", "employers": [CO], "months": ["2026-10"],
                                           "company_match": True, "raw": "不應返回"}))
        ids["pf"] = wi(u[1], "portfolio", "自由职业", "剪辑师", dt=1)
        c.execute(PortfolioCheck.__table__.insert().values(
            user_id=u[1], identity_id=ids["pf"], platform="zcool", account="m97acc", profile_url="https://www.zcool.com.cn/u/m97",
            code="PP-M97", stage="verified", checks=1, last_result="found", last_check_at=t, expires_at=t + timedelta(days=1)))
        wi(u[2], "social", "m97审核中公司", "运营", status="pending")
        ids["banned"] = wi(u[3], "email", "m97封禁公司", "设计", detail="m97ban.cn")
        c.execute(UserSkillStatus.__table__.insert().values(user_id=u[0], skill_code=SK, stage="platform_initial"))
    yield u, ids
    _cleanup()


def test_candidates_and_detail(env):
    u, ids = env
    with get_engine().connect() as c:
        d = seed_admin.candidates(c, "m97")
        got = [x["user_id"] for x in d["items"]]
        assert u[0] in got and u[1] not in got  # 關鍵詞匹配公司「m97…」，u1 是自由職業
        assert u[2] not in got and u[3] not in got  # 只有審核中／已封禁的不列
        d = seed_admin.candidates(c, "", SK, limit=1000)
        e0 = next(x for x in d["items"] if x["user_id"] == u[0])
        assert {w["method"] for w in e0["identities"]} == {"email", "social"}
        assert e0["stage"] == "platform_initial" and e0["grant"] is None and "****" in e0["phone_masked"]
        assert any(x["user_id"] == u[1] for x in d["items"])
        assert seed_admin.candidates(c, "剪辑")["items"][0]["user_id"] == u[1]
        with pytest.raises(reviewers.ReviewerError):
            seed_admin.candidates(c, "", "NOPE-9")
        det = seed_admin.detail(c, u[0])
        ev = {w["method"]: w["evidence"] for w in det["identities"]}
        assert ev["email"] == {"email_domain": "m97design.cn"}
        assert ev["social"]["ai_summary"] == {"doc_type": "社保", "employers": [CO], "months": ["2026-10"],
                                             "company_match": True}
        assert ev["social"]["files_deleted"] is True and ev["social"]["kind_name"] == "内地社保缴费记录"
        assert det["stages"] == [{"skill_code": SK, "stage": "platform_initial", "stage_name": reviewers.STAGE_NAME["platform_initial"]}]
        pf = seed_admin.detail(c, u[1])["identities"][0]["evidence"]
        assert pf["platform"] == "zcool" and pf["how"].startswith("自动")
        assert seed_admin.detail(c, u[2])["identities"] == []


def test_grant_rules(env):
    u, ids = env
    with get_engine().begin() as c:
        with pytest.raises(reviewers.ReviewerError) as e:
            seed_admin.grant(c, u[0], SK, ids["email"], " ", "admin:pytest-m97")
        assert e.value.code == "note_required"
        with pytest.raises(reviewers.ReviewerError) as e:  # 別人的身份不能作依據
            seed_admin.grant(c, u[0], SK, ids["pf"], "看过作品集", "admin:pytest-m97")
        assert e.value.code == "no_identity"
        with pytest.raises(reviewers.ReviewerError) as e:
            seed_admin.grant(c, u[3], SK, ids["banned"], "看过作品集", "admin:pytest-m97")
        assert e.value.code == "banned"
        g = seed_admin.grant(c, u[0], SK, ids["social"], "看过 12 张商品图作品", "admin:pytest-m97")
        assert g["source"] == "seed" and g["status"] == "calibrating"
        note = c.execute(select(ReviewerGrant.note).where(ReviewerGrant.user_id == u[0])).scalar_one()
        assert note.startswith(f"工作身份#{ids['social']} {CO} · 视觉设计师 · 社保/强积金；看过")
        with pytest.raises(reviewers.ReviewerError) as e:
            seed_admin.grant(c, u[0], SK, ids["email"], "再授一次", "admin:pytest-m97")
        assert e.value.code == "already" and e.value.status == 409
        reviewers.admin_action(c, u[0], SK, "revoke", "admin:pytest-m97", "测试撤销")
        g = seed_admin.grant(c, u[0], SK, ids["email"], "重新核实", "admin:pytest-m97")
        assert g["status"] == "calibrating"
        n = c.execute(text("SELECT count(*) FROM admin_audit_log WHERE actor='admin:pytest-m97' AND action='reviewer.seed'")).scalar()
        assert n == 2
        assert not reviewers.is_active(c, u[0], SK)  # 待校準不可接單


def test_api(env):
    u, ids = env
    assert client.get("/api/admin/seed-reviewers").status_code in (401, 403)
    r = client.get("/api/admin/seed-reviewers", params={"q": "m97", "skill": SK}, headers=ADM)
    assert r.status_code == 200 and r.json()["items"][0]["user_id"] == u[0]
    r = client.get(f"/api/admin/seed-reviewers/{u[0]}", headers=ADM)
    assert r.status_code == 200 and len(r.json()["identities"]) == 2 and any(s["code"] == SK for s in r.json()["skills"])
    assert client.get("/api/admin/seed-reviewers/999999999", headers=ADM).status_code == 404
    r = client.post(f"/api/admin/seed-reviewers/{u[0]}/grant", headers=ADM,
                    json={"skill_code": SK, "identity_id": ids["email"], "note": ""})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "note_required"
    r = client.post(f"/api/admin/seed-reviewers/{u[0]}/grant", headers=ADM,
                    json={"skill_code": SK, "identity_id": ids["email"], "note": "看过作品"})
    assert r.status_code == 200 and r.json()["status"] == "calibrating"
    r = client.get("/api/admin/seed-reviewers", params={"q": "m97", "skill": SK}, headers=ADM)
    assert r.json()["items"][0]["grant"]["source"] == "seed"
