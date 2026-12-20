# 用途：M7-3 技能卡分享鏈接測試（2026-12-02，PRD F-CARD）：生成（默認 30 天、有效期校驗、每人同時 1 條）、
#       撤回、公開只讀頁（僱主視角、不含手機號、noindex、訪問計數、過期／撤回 410、不存在 404、帳號停用 410）、接口鑑權。
#       用真實 PostgreSQL；號碼 +86 199 0000 73xx，結束時清理。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from pathpilot import auth, card, main
from pathpilot.db import get_engine
from pathpilot.models import CardShareLink, SmsCode, User, UserPref, UserSkillStatus

client = TestClient(main.app)
PHONE = "19900007301"
E164 = "+86" + PHONE


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone == E164) | (SmsCode.ip == "test-m73")))
        uids = select(User.id).where(User.phone == E164)
        s.execute(delete(UserSkillStatus).where(UserSkillStatus.user_id.in_(uids)))
        s.execute(delete(User).where(User.phone == E164))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    """登錄測試用戶；A1-1 已過 1 題、A1-3 未開始。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h = {"CF-Connecting-IP": "test-m73"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE, "code": sent[E164], "device_id": "dev-m73aaaaa",
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    tok, uid = r.json()["token"], r.json()["user"]["id"]
    with get_engine().begin() as c:
        c.execute(insert(UserSkillStatus).values(user_id=uid, skill_code="A1-1", stage="passed_1", passed_count=1,
                                                 stage_at=datetime.now(timezone.utc)))
        c.execute(insert(UserPref).values(user_id=uid, routes=["A"], region="mainland"))
    yield {"h": {"Authorization": f"Bearer {tok}"}, "uid": uid}
    _cleanup()


def test_share_lifecycle(env):
    """生成→公開頁可看且計數→再生成撤回舊的→撤回後 410；不存在 404；有效期校驗。"""
    h = env["h"]
    assert client.get("/api/me/card/share", headers=h).json()["link"] is None
    assert client.post("/api/me/card/share", json={"days": 15}, headers=h).status_code == 400
    l1 = client.post("/api/me/card/share", json={}, headers=h).json()["link"]
    exp = datetime.fromisoformat(l1["expires_at"])
    assert timedelta(days=29, hours=23) < exp - datetime.now(timezone.utc) <= timedelta(days=30)
    assert l1["path"].endswith(l1["token"]) and len(l1["token"]) >= 24
    r = client.get(f"/api/card/share/{l1['token']}?script=hans")
    assert r.status_code == 200 and "noindex" in r.headers["X-Robots-Tag"] and r.headers["Cache-Control"] == "no-store"
    d = r.json()
    assert [s["code"] for s in d["skills"]] == ["A1-1"] and E164 not in r.text and PHONE not in r.text
    client.get(f"/api/card/share/{l1['token']}")
    cur = client.get("/api/me/card/share", headers=h).json()["link"]
    assert cur["token"] == l1["token"] and cur["view_count"] == 2 and cur["last_viewed_at"]
    l2 = client.post("/api/me/card/share", json={"days": 7}, headers=h).json()["link"]
    assert l2["token"] != l1["token"] and l2["view_count"] == 0
    assert client.get(f"/api/card/share/{l1['token']}").status_code == 410  # 舊的已撤回
    with get_engine().connect() as c:
        n = c.execute(select(CardShareLink).where(CardShareLink.user_id == env["uid"],
                                                  CardShareLink.revoked_at.is_(None))).all()
        assert len(n) == 1  # 每人同時 1 條
    assert client.delete("/api/me/card/share", headers=h).json()["revoked"] == 1
    assert client.get(f"/api/card/share/{l2['token']}").status_code == 410
    assert client.get("/api/me/card/share", headers=h).json()["link"] is None
    assert client.get("/api/card/share/nonexistent-token-xyz").status_code == 404


def test_share_expired_and_disabled(env):
    """過期 410；帳號停用 410；未登錄不能生成。"""
    assert client.post("/api/me/card/share", json={}).status_code == 401
    tok = client.post("/api/me/card/share", json={"days": 90}, headers=env["h"]).json()["link"]["token"]
    with get_engine().begin() as c:
        c.execute(update(User).where(User.id == env["uid"]).values(status="disabled"))
    assert client.get(f"/api/card/share/{tok}").status_code == 410
    with get_engine().begin() as c:
        c.execute(update(User).where(User.id == env["uid"]).values(status="active"))
        c.execute(update(CardShareLink).where(CardShareLink.token == tok)
                  .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
    assert client.get(f"/api/card/share/{tok}").status_code == 410
    with get_engine().connect() as c:
        assert card.share_get(c, env["uid"])["link"] is None


def test_share_view_respects_visibility(env):
    """設為不對僱主顯示的技能不出現在分享頁。"""
    tok = client.post("/api/me/card/share", json={}, headers=env["h"]).json()["link"]["token"]
    assert client.put("/api/me/card/A1-1/visibility", json={"employer_visible": False}, headers=env["h"]).status_code == 200
    assert client.get(f"/api/card/share/{tok}").json()["skills"] == []
