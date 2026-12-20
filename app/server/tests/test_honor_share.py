# 用途：M12-3 榮耀分享卡與公開驗證測試（2026-12-07）：純函數（find_honor、still_holds、英文對照、分享圖尺寸）、
#       分享接口（未獲得 400、生成、重複返回同一條、升級後更新級別）、公開驗證頁（不含手機號、匿名編號）、
#       Open Badges 3.0 JSON-LD 結構、分享圖 PNG 與磁盤緩存、撤回後 410、降級後 410、注銷級聯刪除與緩存清理。
#       用真實 PostgreSQL；號碼 +86 199 0001 2301/2302，結束時清理。
from __future__ import annotations

import io
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import account, auth, honor_share, honors, main
from pathpilot.db import get_engine
from pathpilot.models import HonorAssertion, SmsCode, User, UserSkillStatus

client = TestClient(main.app)
PHONES = ["19900012301", "19900012302"]
E164 = ["+86" + p for p in PHONES]
Q = "?script=hans"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where(SmsCode.phone.in_(E164) | (SmsCode.ip == "test-m123")))
        s.execute(delete(User).where(User.phone.in_(E164)))
        s.commit()


def _login(monkeypatch, phone: str) -> dict:
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda p, code: sent.__setitem__(p, code))
    h = {"CF-Connecting-IP": "test-m123"}
    assert client.post("/api/auth/sms/send", json={"phone": phone}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": phone, "code": sent["+86" + phone], "device_id": "dev-m123" + phone[-4:],
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    return {"h": {"Authorization": f"Bearer {r.json()['token']}"}, "uid": r.json()["user"]["id"]}


@pytest.fixture()
def env(monkeypatch, tmp_path):
    _cleanup()
    monkeypatch.setattr(honor_share, "CARD_DIR", tmp_path / "honorcard")
    a = _login(monkeypatch, PHONES[0])
    yield {"a": a, "tmp": tmp_path}
    _cleanup()


def _set(uid: int, code: str, stage: str) -> None:
    with get_engine().begin() as c:
        vals = {"stage": stage, "stage_at": datetime.now(timezone.utc), "passed_count": 2}
        t = UserSkillStatus.__table__
        if c.execute(select(t.c.user_id).where(t.c.user_id == uid, t.c.skill_code == code)).first():
            c.execute(t.update().where(t.c.user_id == uid, t.c.skill_code == code).values(**vals))
        else:
            c.execute(t.insert().values(user_id=uid, skill_code=code, **vals))


def _route_skills(route: str, level: int) -> list[str]:
    with get_engine().connect() as c:
        return [s["code"] for s in honors._skills(c) if s["route"] == route and s["level_no"] == level and s["open"]]


# ---- 純函數 ----
def test_pure() -> None:
    wall = {"routes": [{"route": "A", "route_name": "AI 视觉设计", "stars": 2, "pioneer": {"rank": 3, "of": 100},
                        "badges": [{"code": "A0-1", "name": "构图", "stage": "platform_verified", "color": "blue",
                                    "color_name": "验证通过", "stars": 1, "rarity": {"text": "全站 5% 用户获得"}},
                                   {"code": "A0-2", "name": "x", "stage": "passed_1", "color": None}]}]}
    h = honor_share.find_honor(wall, "skill", "A0-1")
    assert h["level"] == "platform_verified" and h["color"] == "blue" and h["rarity"] == "全站 5% 用户获得"
    assert honor_share.find_honor(wall, "skill", "A0-2") is None
    assert honor_share.find_honor(wall, "stars", "A")["level"] == "2"
    assert "第 3 位" in honor_share.find_honor(wall, "pioneer", "A")["rarity"]
    assert honor_share.find_honor(wall, "pioneer", "B") is None
    assert honor_share.still_holds(h, "skill", "platform_initial")
    assert not honor_share.still_holds({"level": "platform_initial"}, "skill", "platform_verified")
    assert honor_share.still_holds({"level": "3"}, "stars", "2") and not honor_share.still_holds({"level": "1"}, "stars", "2")
    assert not honor_share.still_holds(None, "pioneer", "1")
    assert honor_share.english(h)["name"].endswith("Platform Verified")
    for fmt, size in honor_share.FORMATS.items():
        png = honor_share.render_card(h, fmt, "https://example.org/#/pages/badge/verify?t=x", "AI 视觉设计 · 二星", "2026-12-07")
        assert Image.open(io.BytesIO(png)).size == size


def test_share_verify_revoke(env) -> None:
    a, tmp = env["a"], env["tmp"]
    a0 = _route_skills("A", 0)
    assert client.post("/api/me/honors/share", json={"kind": "skill", "ref": a0[0]}).status_code == 401
    x = client.post("/api/me/honors/share" + Q, json={"kind": "skill", "ref": a0[0]}, headers=a["h"])
    assert x.status_code == 400 and x.json()["detail"]["code"] == "not_earned"
    assert client.post("/api/me/honors/share" + Q, json={"kind": "bad", "ref": "A"}, headers=a["h"]).status_code == 422
    _set(a["uid"], a0[0], "platform_initial")
    s1 = client.post("/api/me/honors/share" + Q, json={"kind": "skill", "ref": a0[0]}, headers=a["h"]).json()
    assert s1["level"] == "platform_initial" and s1["honor"]["color"] == "green"
    assert s1["verify_url"].endswith("/#/pages/badge/verify?t=" + s1["token"])
    s1b = client.post("/api/me/honors/share" + Q, json={"kind": "skill", "ref": a0[0]}, headers=a["h"]).json()
    assert s1b["token"] == s1["token"]
    # 升級後再分享：同一條更新級別、換新令牌，舊令牌失效
    _set(a["uid"], a0[0], "platform_verified")
    s2 = client.post("/api/me/honors/share" + Q, json={"kind": "skill", "ref": a0[0]}, headers=a["h"]).json()
    assert s2["level"] == "platform_verified" and s2["token"] != s1["token"]
    assert client.get(f"/api/badge/{s1['token']}").status_code == 404
    # 公開驗證頁：不需登錄、noindex、不含手機號
    r = client.get(f"/api/badge/{s2['token']}" + Q)
    assert r.status_code == 200 and "noindex" in r.headers["X-Robots-Tag"]
    v = r.json()
    assert v["valid"] and v["honor"]["color"] == "blue" and v["holder"]["name"] == "Transkill 用户"
    assert len(v["holder"]["ref"]) == 10 and PHONES[0] not in r.text and "同行" in v["criteria"]
    assert v["en"]["name"].endswith("Platform Verified")
    # Open Badges 3.0
    r = client.get(f"/api/badge/{s2['token']}/ob3")
    assert r.headers["content-type"].startswith("application/ld+json")
    ob = r.json()
    assert "OpenBadgeCredential" in ob["type"] and ob["@context"][0] == "https://www.w3.org/ns/credentials/v2"
    assert ob["credentialSubject"]["achievement"]["type"] == ["Achievement"]
    assert ob["credentialSubject"]["id"].startswith("urn:pathpilot:holder:") and ob["validFrom"].endswith("Z")
    assert client.get("/api/badge/issuer").json()["type"] == ["Profile"]
    # 分享圖：兩種版式、磁盤緩存
    for fmt, size in honor_share.FORMATS.items():
        r = client.get(f"/api/badge/{s2['token']}/image?fmt={fmt}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        assert Image.open(io.BytesIO(r.content)).size == size
    assert len(list((tmp / "honorcard").glob(f"{s2['token']}_*.png"))) == 2
    assert client.get(f"/api/badge/{s2['token']}/image?fmt=x").status_code == 422
    # 清單
    items = client.get("/api/me/honors/shares" + Q, headers=a["h"]).json()["items"]
    assert [i["token"] for i in items] == [s2["token"]]
    # 降級 → 410 lapsed
    _set(a["uid"], a0[0], "platform_initial")
    r = client.get(f"/api/badge/{s2['token']}" + Q)
    assert r.status_code == 410 and r.json()["detail"]["code"] == "lapsed"
    assert client.get(f"/api/badge/{s2['token']}/image").status_code == 410
    _set(a["uid"], a0[0], "employer_confirmed")  # 升高仍有效（不低於斷言級別）
    assert client.get(f"/api/badge/{s2['token']}" + Q).json()["honor"]["color"] == "purple"
    # 撤回 → 410 revoked，緩存刪除；再撤回 404
    assert client.delete(f"/api/me/honors/share/{s2['token']}" + Q, headers=a["h"]).json() == {"revoked": 1}
    r = client.get(f"/api/badge/{s2['token']}" + Q)
    assert r.status_code == 410 and r.json()["detail"]["code"] == "revoked"
    assert not list((tmp / "honorcard").glob(f"{s2['token']}_*.png"))
    assert client.delete(f"/api/me/honors/share/{s2['token']}" + Q, headers=a["h"]).status_code == 404
    assert client.get("/api/me/honors/shares" + Q, headers=a["h"]).json()["items"] == []
    # 撤回後再分享 → 新令牌有效
    s3 = client.post("/api/me/honors/share" + Q, json={"kind": "skill", "ref": a0[0]}, headers=a["h"]).json()
    assert s3["token"] not in (s1["token"], s2["token"]) and client.get(f"/api/badge/{s3['token']}").status_code == 200


def test_stars_share_and_account_delete(env) -> None:
    a, tmp = env["a"], env["tmp"]
    for c in _route_skills("A", 0):
        _set(a["uid"], c, "platform_verified")
    x = client.post("/api/me/honors/share" + Q, json={"kind": "stars", "ref": "A"}, headers=a["h"]).json()
    assert x["level"] == "1" and x["honor"]["name"] == "AI 视觉设计 · 一星"
    assert client.post("/api/me/honors/share" + Q, json={"kind": "pioneer", "ref": "Z"}, headers=a["h"]).status_code == 400
    assert client.get(f"/api/badge/{x['token']}/image?fmt=s").status_code == 200
    with get_engine().begin() as c:
        st = account.delete_account(c, a["uid"], media_root=tmp)
        assert st["honor_assertions"] == 1
        assert c.execute(select(HonorAssertion).where(HonorAssertion.user_id == a["uid"])).first() is None
    assert not list((tmp / "honorcard").glob("*.png"))
    assert client.get(f"/api/badge/{x['token']}").status_code == 404
