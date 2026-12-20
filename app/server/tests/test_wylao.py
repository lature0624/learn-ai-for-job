# 用途：M7-4 wylao 側接口測試（2026-12-02，PRD F-WYL）：HMAC 鑑權（未配置 503、缺簽名／過期／不符 401）、
#       用戶授權／撤回（須同意、每人 1 條、撤回後 410）、W1 讀取（僱主視角、不含手機號、讀取計數）、
#       W2 面試核實（一場一評、重發冪等、不同結果 409、每場 ≤5 項、未達到只記不展示、平台驗證→僱主確認）、
#       W4 入職回訪、平台驗證晚到時補升。用真實 PostgreSQL；號碼 +86 199 0000 74xx，結束時清理。
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from pathpilot import auth, card, main, peer_review, wylao
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import EmployerCheck, SmsCode, User, UserPref, UserSkillStatus, WylaoGrant

client = TestClient(main.app)
PHONE = "19900007401"
E164 = "+86" + PHONE
SECRET = "test-wylao-secret"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone == E164) | (SmsCode.ip == "test-m74")))
        uids = select(User.id).where(User.phone == E164)
        s.execute(delete(EmployerCheck).where(EmployerCheck.user_id.in_(uids)))
        s.execute(delete(UserSkillStatus).where(UserSkillStatus.user_id.in_(uids)))
        s.execute(delete(User).where(User.phone == E164))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    """登錄測試用戶；A1-1 平台驗證、A1-3 已過 1 題、A1-2 平台初評；配置測試密鑰。"""
    _cleanup()
    monkeypatch.setattr(get_settings(), "WYLAO_HMAC_SECRET", SecretStr(SECRET))
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h = {"CF-Connecting-IP": "test-m74"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE, "code": sent[E164], "device_id": "dev-m74aaaaa",
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    tok, uid = r.json()["token"], r.json()["user"]["id"]
    now = datetime.now(timezone.utc)
    with get_engine().begin() as c:
        for code, stage in (("A1-1", "platform_verified"), ("A1-3", "passed_1"), ("A1-2", "platform_initial")):
            c.execute(insert(UserSkillStatus).values(user_id=uid, skill_code=code, stage=stage, passed_count=1, stage_at=now))
        c.execute(insert(UserPref).values(user_id=uid, routes=["A"], region="mainland"))
    yield {"h": {"Authorization": f"Bearer {tok}"}, "uid": uid}
    _cleanup()


def _signed(method: str, path: str, body: dict | None = None, ts: int | None = None, secret: str = SECRET):
    raw = wylao.canonical_body(body) if body is not None else b""
    t = str(ts if ts is not None else int(time.time()))
    hd = {"X-Wylao-Timestamp": t, "X-Wylao-Signature": wylao.sign(secret, t, method, path, raw),
          "Content-Type": "application/json"}
    return raw, hd


def _get_card(ref: str, **kw):
    _, hd = _signed("GET", "/api/wylao/v1/card", **kw)
    return client.get("/api/wylao/v1/card", params={"candidate_ref": ref}, headers=hd)


def _post(kind: str, body: dict, **kw):
    path = f"/api/wylao/v1/{kind}-checks"
    raw, hd = _signed("POST", path, body, **kw)
    return client.post(path, content=raw, headers=hd)


def _stage(uid: int, code: str) -> str:
    with get_engine().connect() as c:
        return c.execute(select(UserSkillStatus.stage).where(UserSkillStatus.user_id == uid,
                                                             UserSkillStatus.skill_code == code)).scalar()


def _at(minutes=-30) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def test_hmac_verify(monkeypatch):
    """未配置 503；缺簽名、過期、不符 401；正確通過。"""
    monkeypatch.setattr(get_settings(), "WYLAO_HMAC_SECRET", SecretStr(""))
    with pytest.raises(wylao.WylaoError) as e:
        wylao.verify("1", "x", "GET", "/p", b"")
    assert e.value.status == 503
    assert _get_card("pp_x").status_code == 503
    monkeypatch.setattr(get_settings(), "WYLAO_HMAC_SECRET", SecretStr(SECRET))
    ts = str(int(time.time()))
    good = wylao.sign(SECRET, ts, "POST", "/p", b"{}")
    wylao.verify(ts, good, "POST", "/p", b"{}")
    for args in ((None, good, b"{}"), (ts, wylao.sign("other", ts, "POST", "/p", b"{}"), b"{}"), (ts, good, b"{1}"),
                 (str(int(time.time()) - 400), wylao.sign(SECRET, str(int(time.time()) - 400), "POST", "/p", b"{}"), b"{}")):
        with pytest.raises(wylao.WylaoError) as e:
            wylao.verify(args[0], args[1], "POST", "/p", args[2])
        assert e.value.status == 401
    assert _get_card("pp_x", secret="wrong").status_code == 401


def test_grant_and_card(env):
    """須同意；W1 讀到僱主視角、不含手機號、計數；重新授權換碼；撤回後 410；不存在 404。"""
    h = env["h"]
    assert client.get("/api/me/wylao", headers=h).json()["grant"] is None
    assert client.post("/api/me/wylao", json={"agree": False}, headers=h).status_code == 400
    assert client.post("/api/me/wylao", json={"agree": True}).status_code == 401
    ref = client.post("/api/me/wylao", json={"agree": True}, headers=h).json()["grant"]["ref"]
    r = _get_card(ref)
    assert r.status_code == 200 and PHONE not in r.text and r.headers["Cache-Control"] == "no-store"
    d = r.json()
    codes = [s["code"] for s in d["skills"]]
    assert set(codes) == {"A1-1", "A1-2", "A1-3"} and codes[0] == "A1-1"
    assert d["summary_brief"] == {"platform_verified": 1, "employer_confirmed": 0, "practicing": 2}
    assert all(s["reverify_at"] and s["last_verified_at"] for s in d["skills"])
    g = client.get("/api/me/wylao", headers=h).json()["grant"]
    assert g["read_count"] == 1 and g["last_read_at"]
    ref2 = client.post("/api/me/wylao", json={"agree": True}, headers=h).json()["grant"]["ref"]
    assert ref2 != ref and _get_card(ref).status_code == 410 and _get_card(ref2).status_code == 200
    with get_engine().connect() as c:
        assert len(c.execute(select(WylaoGrant).where(WylaoGrant.user_id == env["uid"],
                                                      WylaoGrant.revoked_at.is_(None))).all()) == 1
    assert client.delete("/api/me/wylao", headers=h).json()["revoked"] == 1
    assert _get_card(ref2).status_code == 410
    assert _post("interview", {"candidate_ref": ref2, "interview_id": "iv1", "at": _at(),
                               "items": [{"skill_code": "A1-1", "result": "confirmed"}]}).status_code == 410
    assert _get_card("pp_nonexistent").status_code == 404


def test_interview_checks(env):
    """W2：確認→平台驗證升僱主確認；已過 1 題只計來源不升級；未達到只記不展示；冪等、409、≤5 項、校驗。"""
    ref = client.post("/api/me/wylao", json={"agree": True}, headers=env["h"]).json()["grant"]["ref"]
    body = {"candidate_ref": ref, "interview_id": "iv-100", "at": _at(), "actor_role": "interviewer",
            "items": [{"skill_code": "A1-1", "result": "confirmed"}, {"skill_code": "A1-3", "result": "confirmed"},
                      {"skill_code": "A1-2", "result": "not_met"}]}
    r = _post("interview", body)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["recorded"] == ["A1-1", "A1-2", "A1-3"] and list(d["stage_changes"]) == ["A1-1"]
    assert _stage(env["uid"], "A1-1") == "employer_confirmed" and _stage(env["uid"], "A1-3") == "passed_1"
    again = _post("interview", body).json()
    assert again["recorded"] == [] and again["duplicate"] == ["A1-1", "A1-2", "A1-3"]
    bad = {**body, "items": [{"skill_code": "A1-2", "result": "confirmed"}]}
    assert _post("interview", bad).status_code == 409
    six = {**body, "interview_id": "iv-200",
           "items": [{"skill_code": c, "result": "not_assessed"} for c in ("A0-1", "A0-2", "A0-3", "A0-4", "A1-1", "A1-2")]}
    assert _post("interview", six).status_code == 400
    for b in ({**body, "interview_id": ""}, {**body, "at": "yesterday"}, {**body, "at": _at(60)},
              {**body, "items": [{"skill_code": "ZZ-9", "result": "confirmed"}]},
              {**body, "items": [{"skill_code": "A1-1", "result": "competent"}]}):
        assert _post("interview", b).status_code == 400
    mine = {s["code"]: s for s in client.get("/api/me/card", headers=env["h"]).json()["skills"]}
    assert mine["A1-1"]["sources"]["employer"] == {"confirmed": 1, "interview": 1, "onboard": 0}
    assert mine["A1-3"]["sources"]["employer"]["confirmed"] == 1
    assert mine["A1-2"]["sources"]["employer"]["confirmed"] == 0  # 未達到只記不展示
    emp = {s["code"]: s for s in _get_card(ref).json()["skills"]}
    assert emp["A1-1"]["highlight"] and emp["A1-3"]["highlight"] and not emp["A1-2"]["highlight"]
    with get_engine().connect() as c:
        assert c.execute(select(EmployerCheck.result).where(EmployerCheck.user_id == env["uid"],
                                                            EmployerCheck.skill_code == "A1-2")).scalar() == "not_met"


def test_onboard_and_late_verify(env):
    """W4：回訪勝任計入；平台初評時只記，之後同行評審升平台驗證即補升僱主確認。"""
    ref = client.post("/api/me/wylao", json={"agree": True}, headers=env["h"]).json()["grant"]["ref"]
    r = _post("onboard", {"candidate_ref": ref, "case_id": "case-9", "at": _at(),
                          "items": [{"skill_code": "A1-2", "result": "competent"}]})
    assert r.status_code == 200 and r.json()["stage_changes"] == {}
    assert _stage(env["uid"], "A1-2") == "platform_initial"
    with get_engine().begin() as c:
        chg = peer_review._to_verified(c, env["uid"], "A1-2", {"before": "platform_initial"})
    assert chg["after"] == "employer_confirmed" and _stage(env["uid"], "A1-2") == "employer_confirmed"
    with get_engine().connect() as c:
        assert card.mine(c, env["uid"])["summary"]["employer_confirmed"] == 1
