# 用途：M8-9 工作身份驗證③作品主頁驗證碼測試（2026-12-02，PRD 4.9 F-IDV）。
#       主頁地址解析（5 平台、短鏈接／保留路徑拒絕）、驗證碼匹配、抓取判斷、發起（進行中只 1 個、同主頁他人佔用）、
#       核對（間隔、找到即通過、沒找到、抓不到）、申請人工、後台通過／不通過、撤回、清理過期、接口與 mine 合併。
#       用真實 PostgreSQL；號碼 +86 199 0000 89xx，結束時清理；不訪問外網（抓取用假函數）。
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import auth, identity_portfolio as ipf, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import PortfolioCheck, SmsCode, User, WorkIdentity

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000890{i}", f"+861990000890{i}") for i in range(1, 3)}
Q = "?script=hans"
TOKEN = "test-admin-token-m89"
ADM = {"X-Admin-Token": TOKEN, "X-Admin-Name": "pytest-m89"}
BODY = {"platform": "bilibili", "url": "https://space.bilibili.com/123456?spm=x", "company": "独立工作室", "title": "视频剪辑"}


def _cleanup():
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_([e for _, e in PHONES.values()]))).scalars())
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m89")))
        s.execute(delete(User).where(User.id.in_(ids)))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    """2 個登錄用戶；後台口令；抓取用可控的假函數。"""
    _cleanup()
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(TOKEN))
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    page = {"res": {"status": 200, "body": "x" * 300}}
    calls: list = []

    def fake(platform, url):
        calls.append((platform, url))
        return page["res"]
    monkeypatch.setattr(ipf, "http_fetch", fake)
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m89"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m89-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    yield {"h": h, "uid": uid, "page": page, "calls": calls}
    _cleanup()


def _rewind(cid: int, sec: int = 60) -> None:
    """把上次核對時間往前撥，繞過 30 秒間隔。"""
    with get_engine().begin() as c:
        c.execute(update(PortfolioCheck).where(PortfolioCheck.id == cid).values(
            last_check_at=ipf.now() - timedelta(seconds=sec)))


def _start(env, key="u1", body=None):
    r = client.post("/api/identity/portfolio" + Q, json=body or BODY, headers=env["h"][key])
    assert r.status_code == 200, r.json()
    return r.json()["check"]


def test_parse_profile() -> None:
    assert ipf.parse_profile("zcool", "https://www.zcool.com.cn/u/12345") == ("u/12345", "https://www.zcool.com.cn/u/12345")
    assert ipf.parse_profile("zcool", "abcde.zcool.com.cn") == ("abcde", "https://abcde.zcool.com.cn/")
    assert ipf.parse_profile("behance", "https://www.behance.net/SomeOne/") == ("someone", "https://www.behance.net/someone")
    assert ipf.parse_profile("bilibili", "https://space.bilibili.com/99/video")[0] == "99"
    assert ipf.parse_profile("douyin", "https://www.douyin.com/user/MS4wLjABAAAAxyz_-12")[0] == "MS4wLjABAAAAxyz_-12"
    assert ipf.parse_profile("xiaohongshu", "https://www.xiaohongshu.com/user/profile/5f" + "a" * 22)[0] == "5f" + "a" * 22
    for plat, bad in [("douyin", "https://v.douyin.com/abc/"), ("bilibili", "https://b23.tv/xyz"),
                      ("xiaohongshu", "https://xhslink.com/a/b"), ("behance", "https://www.behance.net/gallery"),
                      ("zcool", "https://www.zcool.com.cn/work/abc"), ("zcool", "https://evil.com/u/1"),
                      ("bilibili", "https://space.bilibili.com.evil.com/1"), ("nope", "https://x.com")]:
        with pytest.raises(ipf.CommunityError):
            ipf.parse_profile(plat, bad)
    assert ipf.fetch_url("bilibili", "99", "") == "https://api.bilibili.com/x/web-interface/card?mid=99"


def test_code_and_judge() -> None:
    c = ipf.new_code()
    assert c.startswith("PP-") and len(c) == 9 and not set(c[3:]) & set("01OIL")
    assert ipf.has_code("<p>简介：作品集 pp-7k3 qx9</p>", "PP-7K3QX9")
    assert ipf.has_code('{"sign":"PP7K3QX9 合作请私信"}', "PP-7K3QX9")
    assert ipf.has_code('{"sign":"PP\\u002d7K3QX9"}', "PP-7K3QX9")
    assert not ipf.has_code("PP-7K3QX8", "PP-7K3QX9")
    assert ipf.judge({"status": 200, "body": "a" * 300 + "PP-7K3QX9"}, "PP-7K3QX9") == "found"
    assert ipf.judge({"status": 200, "body": "a" * 300}, "PP-7K3QX9") == "not_found"
    assert ipf.judge({"status": 200, "body": "short"}, "PP-7K3QX9") == "blocked"
    assert ipf.judge({"status": 403, "body": "a" * 300}, "PP-7K3QX9") == "blocked"
    assert ipf.judge({"status": 0, "body": "", "error": "redirect_offsite"}, "PP-7K3QX9") == "blocked"


def test_auto_verify_flow(env) -> None:
    h = env["h"]["u1"]
    d = client.get("/api/identity" + Q, headers=h).json()
    assert d["methods"]["portfolio"] is True and len(d["portfolio"]["platforms"]) == 5 and d["portfolio"]["current"] is None
    ck = _start(env)
    assert ck["stage"] == "waiting" and ck["profile_url"] == "https://space.bilibili.com/123456" and not ck["can_manual"]
    # 進行中只能 1 個
    r = client.post("/api/identity/portfolio" + Q, json={**BODY, "url": "https://space.bilibili.com/7"}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "open"
    # 同一主頁他人不能同時發起
    r = client.post("/api/identity/portfolio" + Q, json=BODY, headers=env["h"]["u2"])
    assert r.json()["detail"]["code"] == "taken"
    # 第一次核對：沒找到
    r = client.post(f"/api/identity/portfolio/{ck['id']}/check" + Q, headers=h).json()
    assert r["result"] == "not_found" and r["check"]["can_manual"] and r["check"]["checks"] == 1
    assert env["calls"][-1] == ("bilibili", "https://api.bilibili.com/x/web-interface/card?mid=123456")
    # 間隔不足
    r = client.post(f"/api/identity/portfolio/{ck['id']}/check" + Q, headers=h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_fast"
    # 放上驗證碼後再核對：通過
    _rewind(ck["id"])
    env["page"]["res"] = {"status": 200, "body": '{"data":{"card":{"sign":"作品集 ' + ck["code"] + '"}}}' + " " * 200}
    r = client.post(f"/api/identity/portfolio/{ck['id']}/check" + Q, headers=h).json()
    assert r["result"] == "found" and r["identity"]["status"] == "verified"
    assert r["identity"]["label"].startswith("已验证：独立工作室 · 视频剪辑 · 作品主页 · ")
    d = client.get("/api/identity" + Q, headers=h).json()
    assert d["portfolio"]["current"] is None and d["items"][0]["detail"] == "B 站"
    # 已驗證的主頁：本人再發起 dup，他人 taken
    assert client.post("/api/identity/portfolio" + Q, json=BODY, headers=h).json()["detail"]["code"] == "dup"
    assert client.post("/api/identity/portfolio" + Q, json=BODY, headers=env["h"]["u2"]).json()["detail"]["code"] == "taken"
    # 本人刪除後他人可發起
    assert client.delete(f"/api/identity/{r['identity']['id']}" + Q, headers=h).status_code == 200
    with get_engine().connect() as c:
        assert c.execute(select(PortfolioCheck.stage).where(PortfolioCheck.id == ck["id"])).scalar() == "withdrawn"
    assert client.post("/api/identity/portfolio" + Q, json=BODY, headers=env["h"]["u2"]).status_code == 200


def test_manual_flow_and_withdraw(env) -> None:
    h = env["h"]["u1"]
    ck = _start(env, body={**BODY, "platform": "douyin", "url": "https://www.douyin.com/user/MS4wLjABAAAAabcdef"})
    # 未核對不能申請人工
    r = client.post(f"/api/identity/portfolio/{ck['id']}/manual" + Q, headers=h)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "check_first"
    env["page"]["res"] = {"status": 403, "body": ""}
    assert client.post(f"/api/identity/portfolio/{ck['id']}/check" + Q, headers=h).json()["result"] == "blocked"
    r = client.post(f"/api/identity/portfolio/{ck['id']}/manual" + Q, headers=h).json()
    assert r["check"]["stage"] == "manual"
    # 人工中不能自動核對；他人不能操作
    _rewind(ck["id"])
    assert client.post(f"/api/identity/portfolio/{ck['id']}/check" + Q, headers=h).status_code == 409
    assert client.post(f"/api/identity/portfolio/{ck['id']}/manual" + Q, headers=env["h"]["u2"]).status_code == 404
    # 後台
    assert client.get("/api/admin/identity-portfolio").status_code in (401, 403)
    items = client.get("/api/admin/identity-portfolio", headers=ADM).json()["items"]
    it = next(x for x in items if x["id"] == ck["id"])
    assert it["code"] == ck["code"] and it["profile_url"].startswith("https://www.douyin.com/user/")
    assert client.post(f"/api/admin/identity-portfolio/{ck['id']}", json={"action": "reject"}, headers=ADM).status_code == 400
    r = client.post(f"/api/admin/identity-portfolio/{ck['id']}", json={"action": "reject", "note": "简介里没有验证码"},
                    headers=ADM)
    assert r.json()["stage"] == "rejected"
    d = client.get("/api/identity" + Q, headers=h).json()
    w = next(x for x in d["items"] if x["id"] == ck["identity_id"])
    assert w["status"] == "rejected" and w["note"] == "简介里没有验证码"
    # 再發起一次 → 人工通過
    ck2 = _start(env, body={**BODY, "platform": "xiaohongshu", "url": "https://www.xiaohongshu.com/user/profile/" + "b" * 24})
    env["page"]["res"] = {"status": 200, "body": "登录后查看" * 50}
    assert client.post(f"/api/identity/portfolio/{ck2['id']}/check" + Q, headers=h).json()["result"] == "not_found"
    client.post(f"/api/identity/portfolio/{ck2['id']}/manual" + Q, headers=h)
    r = client.post(f"/api/admin/identity-portfolio/{ck2['id']}", json={"action": "approve"}, headers=ADM)
    assert r.json()["stage"] == "verified"
    assert client.post(f"/api/admin/identity-portfolio/{ck2['id']}", json={"action": "approve"}, headers=ADM).status_code == 409
    with get_engine().connect() as c:
        assert c.execute(select(WorkIdentity.status).where(WorkIdentity.id == ck2["identity_id"])).scalar() == "verified"
    # 撤回進行中的
    ck3 = _start(env, body={**BODY, "platform": "behance", "url": "behance.net/tester"})
    assert client.delete(f"/api/identity/{ck3['identity_id']}" + Q, headers=h).status_code == 200
    with get_engine().connect() as c:
        assert c.execute(select(PortfolioCheck.stage).where(PortfolioCheck.id == ck3["id"])).scalar() == "withdrawn"


def test_limits_and_cleanup(env) -> None:
    h = env["h"]["u1"]
    ck = _start(env, body={**BODY, "platform": "zcool", "url": "https://www.zcool.com.cn/u/555"})
    with get_engine().begin() as c:
        c.execute(update(PortfolioCheck).where(PortfolioCheck.id == ck["id"]).values(checks=ipf.MAX_CHECKS))
    r = client.post(f"/api/identity/portfolio/{ck['id']}/check" + Q, headers=h)
    assert r.json()["detail"]["code"] == "too_many_checks"
    with get_engine().begin() as c:
        c.execute(update(PortfolioCheck).where(PortfolioCheck.id == ck["id"]).values(
            checks=0, expires_at=ipf.now() - timedelta(minutes=1)))
    assert client.post(f"/api/identity/portfolio/{ck['id']}/check" + Q, headers=h).json()["detail"]["code"] == "expired"
    with get_engine().begin() as c:
        out = ipf.cleanup(c)
        assert out["expired"] >= 1
        assert c.execute(select(PortfolioCheck.stage).where(PortfolioCheck.id == ck["id"])).scalar() == "expired"
        assert c.execute(select(WorkIdentity.status).where(WorkIdentity.id == ck["identity_id"])).scalar() == "rejected"
    ck2 = _start(env, body={**BODY, "platform": "zcool", "url": "https://www.zcool.com.cn/u/556"})
    with get_engine().begin() as c:
        c.execute(update(PortfolioCheck).where(PortfolioCheck.id == ck2["id"]).values(
            stage="manual", manual_at=ipf.now() - timedelta(days=ipf.MANUAL_DAYS + 1)))
        ipf.cleanup(c)
        assert c.execute(select(PortfolioCheck.stage).where(PortfolioCheck.id == ck2["id"])).scalar() == "expired"
        # 結束 30 天後刪除
        c.execute(update(PortfolioCheck).where(PortfolioCheck.id == ck["id"]).values(
            decided_at=ipf.now() - timedelta(days=ipf.KEEP_DAYS + 1)))
        assert ipf.cleanup(c)["purged"] >= 1
        assert c.execute(select(PortfolioCheck.id).where(PortfolioCheck.id == ck["id"])).first() is None
    # 地址不對、公司空
    r = client.post("/api/identity/portfolio" + Q, json={**BODY, "url": "https://v.douyin.com/x", "platform": "douyin"},
                    headers=h)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_url"
    assert client.post("/api/identity/portfolio" + Q, json={**BODY, "company": ""}, headers=h).status_code == 400
