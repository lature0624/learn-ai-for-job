# 用途：M8-10 身份展示測試（2026-12-02，PRD F-PTS）：純函數（只計 active、資深／種子分列、文案）、
#       本人技能卡帶身份、對雇主顯示開關（默認關→分享頁無身份；打開→分享頁有身份；無身份時為 None）、接口鑑權。
#       用真實 PostgreSQL；號碼 +86 199 0000 8101，結束時清理。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import auth, badges, card, identity, main
from pathpilot.db import get_engine
from pathpilot.models import Mentorship, ReviewerGrant, SmsCode, User, WorkIdentity

client = TestClient(main.app)
PHONE = "19900008101"
E164 = "+86" + PHONE
Q = "?script=hans"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone == E164) | (SmsCode.ip == "test-m810")))
        s.execute(delete(Mentorship).where(Mentorship.note == "测试m810"))
        s.execute(delete(User).where(User.phone == E164))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h = {"CF-Connecting-IP": "test-m810"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE, "code": sent[E164], "device_id": "dev-m810aaaa",
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    yield {"h": {"Authorization": f"Bearer {r.json()['token']}"}, "uid": r.json()["user"]["id"]}
    _cleanup()


def test_roles_pure() -> None:
    gs = [{"skill_code": "A1-1", "status": "active", "senior": True, "source": "seed"},
          {"skill_code": "B1-1", "status": "active", "senior": False, "source": "peer"},
          {"skill_code": "A1-2", "status": "calibrating", "senior": False, "source": "seed"},
          {"skill_code": "A1-3", "status": "suspended", "senior": True, "source": "peer"}]
    rs = badges.roles(gs, {"A1-1": "甲", "B1-1": "乙"})
    assert [(r["key"], r["skills"]) for r in rs] == [("reviewer", ["甲", "乙"]), ("senior", ["甲"]), ("seed", ["甲"])]
    assert badges.roles([], {}) == []
    ls = badges.labels({"roles": rs[:1], "mentor_success": 2, "work_identities": [{"label": "已验证：某公司"}]})
    assert ls == ["评审员（甲、乙）", "帮扶成功 2 人", "已验证：某公司"]
    assert badges.labels({"roles": [], "mentor_success": 0, "work_identities": []}) == []


def test_badges_card_and_share(env) -> None:
    h, uid = env["h"], env["uid"]
    # 未登錄 401
    assert client.get("/api/me/badges").status_code == 401
    # 無身份
    r = client.get("/api/me/badges" + Q, headers=h).json()
    assert r["labels"] == [] and r["employer_visible"] is False
    with get_engine().begin() as c:
        c.execute(ReviewerGrant.__table__.insert().values(user_id=uid, skill_code="A1-1", source="seed",
                                                          status="active", senior=True))
        c.execute(ReviewerGrant.__table__.insert().values(user_id=uid, skill_code="B1-1", source="peer",
                                                          status="calibrating"))
        c.execute(Mentorship.__table__.insert().values(mentor_id=uid, mentee_id=None, skill_code="A1-1",
                                                       note="测试m810", status="succeeded"))
        c.execute(WorkIdentity.__table__.insert().values(user_id=uid, method="email", company="测试公司", title="设计师",
                                                         detail="@t.com", status="verified", verified_at=identity.now()))
        c.execute(WorkIdentity.__table__.insert().values(user_id=uid, method="email", company="待审公司", title="",
                                                         detail="@p.com", status="pending"))
    r = client.get("/api/me/badges" + Q, headers=h).json()
    assert [x["key"] for x in r["roles"]] == ["reviewer", "senior", "seed"]
    assert r["mentor_success"] == 1
    assert len(r["work_identities"]) == 1 and "测试公司" in r["work_identities"][0]["label"]
    assert "@t.com" not in str(r)  # 不含郵箱域名
    assert len(r["labels"]) == 5
    # 本人技能卡帶身份
    me = client.get("/api/me/card" + Q, headers=h).json()
    assert me["badges"]["labels"] == r["labels"] and me["badges"]["employer_visible"] is False
    # 默認關：分享頁不帶身份
    with get_engine().begin() as c:
        tok = card.share_create(c, uid)["link"]["token"]
    assert client.get(f"/api/card/share/{tok}" + Q).json()["badges"] is None
    # 打開：分享頁帶身份（僱主視角同樣不含郵箱域名）
    assert client.put("/api/me/badges" + Q, json={"employer_visible": True}, headers=h).json()["employer_visible"] is True
    d = client.get(f"/api/card/share/{tok}" + Q).json()
    assert d["badges"]["labels"] == r["labels"] and "@t.com" not in str(d)
    assert client.put("/api/me/badges" + Q, json={}, headers=h).status_code == 422
    # 打開但沒有任何身份 → None
    with get_engine().begin() as c:
        c.execute(delete(ReviewerGrant).where(ReviewerGrant.user_id == uid))
        c.execute(delete(Mentorship).where(Mentorship.note == "测试m810"))
        c.execute(delete(WorkIdentity).where(WorkIdentity.user_id == uid))
        assert badges.for_employer(c, uid) is None
    # 關回去
    client.put("/api/me/badges" + Q, json={"employer_visible": False}, headers=h)
    with get_engine().begin() as c:
        assert badges.employer_visible(c, uid) is False
        assert c.execute(select(User.id).where(User.id == uid)).scalar_one() == uid
