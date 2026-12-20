# 用途：M2-3 測試（2026-12-01）：目標路線和地區（登錄才可讀寫、校驗、更新）、技能樹／詳情的市場依據、
#       學習鏈接位與測試入口、登錄可選的用戶狀態、簡體輸出。用真實 PostgreSQL；測試號碼 +86 199 0000 2xxx，結束時清理。
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert
from sqlalchemy.orm import Session

from pathpilot import auth, main, skills
from pathpilot.db import get_engine
from pathpilot.models import SmsCode, User, UserSkillStatus

client = TestClient(main.app)
PHONE = "19900002001"
E164 = "+86" + PHONE


def _cleanup() -> None:
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone == E164) | (SmsCode.ip == "test-m23")))
        s.execute(delete(User).where(User.phone == E164))  # prefs、狀態、會話級聯刪除
        s.commit()


@pytest.fixture()
def token(monkeypatch):
    """登錄一個測試帳號，返回 (token, user_id)。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h = {"CF-Connecting-IP": "test-m23"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE, "code": sent[E164], "device_id": "dev-m23aaaaa", "agree_terms": True, "agree_xborder": True}, headers=h)
    assert r.status_code == 200
    yield r.json()["token"], r.json()["user"]["id"]
    _cleanup()


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_prefs_need_login():
    """未登錄讀寫偏好 401。"""
    assert client.get("/api/me/prefs").status_code == 401
    assert client.put("/api/me/prefs", json={"routes": ["A"], "region": "hk"}).status_code == 401


def test_prefs_roundtrip(token):
    """F-SKL-4：未設置為 null；可多選路線、去重排序；可改地區；非法值 400／422。"""
    tok, _ = token
    assert client.get("/api/me/prefs", headers=H(tok)).json() == {"prefs": None}
    r = client.put("/api/me/prefs", json={"routes": ["B", "A", "B"], "region": "hk"}, headers=H(tok))
    assert r.status_code == 200 and r.json()["prefs"] == {"routes": ["A", "B"], "region": "hk"}
    client.put("/api/me/prefs", json={"routes": ["B"], "region": "mainland"}, headers=H(tok))
    assert client.get("/api/me/prefs", headers=H(tok)).json()["prefs"] == {"routes": ["B"], "region": "mainland"}
    assert client.put("/api/me/prefs", json={"routes": ["Z"], "region": "hk"}, headers=H(tok)).status_code == 400
    assert client.put("/api/me/prefs", json={"routes": [], "region": "hk"}, headers=H(tok)).status_code == 422
    assert client.put("/api/me/prefs", json={"routes": ["A"], "region": "tw"}, headers=H(tok)).status_code == 422


def test_tree_market_counts_and_anonymous(need_jobs):
    """樹：每項有 JD 份數（≤ 總數），內地總數 > 香港；未登錄 my 為空。"""
    skills.clear_cache()
    m = client.get("/api/skills/tree", params={"route": "A"}).json()
    h = client.get("/api/skills/tree", params={"route": "A", "region": "hk"}).json()
    assert m["logged_in"] is False and m["jd_total"] > h["jd_total"] > 0
    for d in (m, h):
        for t in d["tiers"][:2]:
            for s in t["skills"]:
                assert 0 <= s["jd_count"] <= d["jd_total"] and s["my"] is None
    a01 = m["tiers"][0]["skills"][0]
    assert a01["code"] == "A0-1" and a01["jd_count"] > 0


def test_detail_market_basis():
    """詳情：兩地份數（當前地區排前）、原句不超過 5 條且無 URL、學習鏈接位為空、測試入口不可用。"""
    d = client.get("/api/skills/A0-1", params={"region": "hk"}).json()
    mk = d["market"]
    assert [x["region"] for x in mk["markets"]][:2] == ["hk", "mainland"]
    # M11-1：10 地都列出，內地／香港之後按 JD 總數從多到少
    assert len(mk["markets"]) == 10 and {x["market"] for x in mk["markets"]} == set(skills.BASIS_MARKETS)
    rest = [x["total"] for x in mk["markets"][2:]]
    assert rest == sorted(rest, reverse=True) and all(x["region_name"] for x in mk["markets"])
    for x in mk["markets"]:
        assert 0 <= x["hit"] <= x["total"] and (x["share"] is None or 0 <= x["share"] <= 1)
    assert len(mk["quotes"]) <= 5 and mk["quotes_total"] >= len(mk["quotes"])
    assert all("url" not in q and q["text"] for q in mk["quotes"])
    assert d["learn_links"] == [] and d["test"]["available"] is False and d["my"] is None
    b13 = client.get("/api/skills/B1-3").json()["market"]
    assert b13["markets"][0]["region"] == "mainland"


def test_basis_counts_match_keywords():
    """份數與「標題＋全文＋判讀技能含任一關鍵詞」的直接 SQL 計算一致。"""
    from sqlalchemy import text
    skills.clear_cache()
    with get_engine().connect() as c:
        kws = c.execute(text("SELECT match_keywords FROM skills WHERE code='B0-1'")).scalar()
        n = c.execute(text("""SELECT count(*) FROM src_job_level l JOIN src_jobs j ON j.key=l.key
            WHERE l.family='视频内容' AND j.market='中國內地' AND lower(coalesce(j.title,'')||' '||coalesce(j.description,'')
            ||' '||coalesce(l.skills::text,'')) LIKE ANY(:p)"""), {"p": [f"%{k}%" for k in kws]}).scalar()
    t = client.get("/api/skills/tree", params={"route": "B"}).json()
    assert t["tiers"][0]["skills"][0]["jd_count"] == n


def test_user_status_when_logged_in(token):
    """登錄後樹和詳情附狀態：無記錄為未開始；有記錄按記錄返回；無效 token 當匿名。"""
    tok, uid = token
    t = client.get("/api/skills/tree", params={"route": "A"}, headers=H(tok)).json()
    assert t["logged_in"] is True
    assert all(s["my"]["stage"] == "not_started" for tr in t["tiers"][:2] for s in tr["skills"])
    with get_engine().begin() as c:
        c.execute(insert(UserSkillStatus).values(user_id=uid, skill_code="A1-3", stage="passed_1", passed_count=1,
                                                 stage_at=datetime.now(timezone.utc)))
    d = client.get("/api/skills/A1-3", headers=H(tok)).json()
    assert d["my"]["stage"] == "passed_1" and d["my"]["stage_name"] == "已過 1 題" and d["my"]["sources"]["platform"] == 1
    assert d["my"]["sources"]["peer"] is None and d["my"]["stage_at"]
    bad = client.get("/api/skills/A1-3", headers={"Authorization": "Bearer xxx"})
    assert bad.status_code == 200 and bad.json()["my"] is None


def test_script_hans():
    """script=hans 輸出簡體（字典鍵不變），默認仍為繁體原文。"""
    d = client.get("/api/skills/A1-3", params={"script": "hans"}).json()
    assert d["name"] == "识别 AI 图失真" and "verify" in d and d["verify"]["text"] == "微验证 2 题"
    t = client.get("/api/skills/tree", params={"route": "A", "script": "hans"}).json()
    assert [s["name"] for s in t["stages"]] == ["未开始", "已过 1 题", "平台初评", "平台验证", "雇主确认"]
    assert client.get("/api/skills/A1-3").json()["name"] == "識別 AI 圖失真"
    assert client.get("/api/skills/A1-3", params={"script": "x"}).status_code == 422


def test_logged_in_parallel_requests_do_not_exhaust_pool(token):
    """2026-12-19 線上事故：登錄校驗佔著連接時接口又要第二條，並發 ≥5 就互相鎖死 30 秒後報 500。"""
    import time
    from concurrent.futures import ThreadPoolExecutor

    tok, _ = token
    urls = ["/api/skills/tree?route=" + r for r in "ABCDEF"] * 2 + ["/api/me/prefs"] * 4
    for u in urls[:6]:
        client.get(u)      # 先算好職缺統計（首次約 16 秒），下面只量有沒有鎖死
    t = time.monotonic()
    with TestClient(main.app) as tc, ThreadPoolExecutor(16) as ex:
        codes = list(ex.map(lambda u: tc.get(u, headers=H(tok)).status_code, urls))
    assert codes == [200] * len(urls)
    assert time.monotonic() - t < 20   # 鎖死時至少要等滿 30 秒
