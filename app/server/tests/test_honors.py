# 用途：M12-2 實力勳章與稀有度測試（2026-12-07）：純函數（顏色、★、路線星級、獲得率文案、超級勳章規則、稱號清單）、
#       勳章牆接口（顏色／★／獲得率）、佩戴稱號（未獲得 400、佩戴、取下）、先驅授予與名次、每日稀有度統計、
#       同行評審升平台驗證時即時授予先驅的掛鈎。用真實 PostgreSQL；號碼 +86 199 0001 2201/2202，結束時清理。
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import auth, honors, main
from pathpilot.db import get_engine
from pathpilot.models import HonorPioneer, HonorRarity, SmsCode, User, UserSkillStatus, UserTitle

client = TestClient(main.app)
PHONES = ["19900012201", "19900012202"]
E164 = ["+86" + p for p in PHONES]
Q = "?script=hans"
TEST_DAY = date(2000, 1, 1)


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where(SmsCode.phone.in_(E164) | (SmsCode.ip == "test-m122")))
        s.execute(delete(User).where(User.phone.in_(E164)))
        s.execute(delete(HonorRarity).where(HonorRarity.day == TEST_DAY))
        s.commit()


def _login(monkeypatch, phone: str) -> dict:
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda p, code: sent.__setitem__(p, code))
    h = {"CF-Connecting-IP": "test-m122"}
    assert client.post("/api/auth/sms/send", json={"phone": phone}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": phone, "code": sent["+86" + phone], "device_id": "dev-m122" + phone[-4:],
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    return {"h": {"Authorization": f"Bearer {r.json()['token']}"}, "uid": r.json()["user"]["id"]}


@pytest.fixture()
def env(monkeypatch):
    _cleanup()
    a = _login(monkeypatch, PHONES[0])
    b = _login(monkeypatch, PHONES[1])
    yield {"a": a, "b": b}
    _cleanup()


def _set(uid: int, code: str, stage: str, at: datetime | None = None) -> None:
    with get_engine().begin() as c:
        vals = {"stage": stage, "stage_at": at or datetime.now(timezone.utc), "passed_count": 2}
        c.execute(UserSkillStatus.__table__.insert().values(user_id=uid, skill_code=code, **vals))


def _route_skills(route: str, level: int) -> list[str]:
    with get_engine().connect() as c:
        return [s["code"] for s in honors._skills(c) if s["route"] == route and s["level_no"] == level and s["open"]]


# ---- 純函數 ----
def test_pure() -> None:
    assert honors.color_of("platform_initial") == "green" and honors.color_of("platform_verified") == "blue"
    assert honors.color_of("employer_confirmed") == "purple" and honors.color_of("passed_1") is None
    assert honors.skill_stars(0) == 1 and honors.skill_stars(1) == 2
    assert honors.at_least("employer_confirmed", "platform_verified") and not honors.at_least("passed_1", "platform_initial")
    sk = [{"code": "x0a", "level_no": 0}, {"code": "x0b", "level_no": 0}, {"code": "x1a", "level_no": 1},
          {"code": "x2a", "level_no": 2, "open": False}]
    assert honors.route_stars(sk, {}) == 0
    assert honors.route_stars(sk, {"x0a": "platform_verified", "x0b": "platform_initial"}) == 0
    assert honors.route_stars(sk, {"x0a": "platform_verified", "x0b": "employer_confirmed"}) == 1
    assert honors.route_stars(sk, {"x0a": "platform_verified", "x0b": "platform_verified", "x1a": "platform_verified"}) == 2
    # 只有第 1 層驗證、第 0 層沒有 → 0 星（必須連續）
    assert honors.route_stars(sk, {"x1a": "platform_verified"}) == 0
    assert honors.rarity_text(3, 10)["rate"] is None and "样本不足" in honors.rarity_text(3, 10)["text"]
    assert honors.rarity_text(1, 40) == {"rate": 2.5, "text": "全站 2.5% 用户获得"}
    assert honors.rarity_text(1, 5000)["text"] == "全站 0.1% 用户获得"
    assert honors.rarity_text(0, 40)["text"] == "全站 0% 用户获得"
    rule = {"requires": ["x0a", "x1a"], "min_stage": "platform_verified"}
    assert not honors.super_earned(rule, {"x0a": "platform_verified"})
    assert honors.super_earned(rule, {"x0a": "platform_verified", "x1a": "employer_confirmed"})
    assert not honors.super_earned({"requires": []}, {})
    ts = honors.titles_for({"A": 2, "B": 0}, {"B": 7})
    assert [t["key"] for t in ts] == ["pioneer:B", "stars:A"]
    assert ts[0]["name"] == "先驱 · AI 視頻內容" and ts[1]["name"] == "AI 視覺設計 · 二星"


# ---- 接口 ----
def test_honors_api_and_title(env) -> None:
    a = env["a"]
    assert client.get("/api/me/honors").status_code == 401
    r = client.get("/api/me/honors" + Q, headers=a["h"]).json()
    assert {x["route"] for x in r["routes"]} >= {"A", "B"} and r["titles"] == [] and r["worn"] is None
    assert all(b["color"] is None for x in r["routes"] for b in x["badges"])
    assert [l["color"] for l in r["legend"]] == ["green", "blue", "purple", "orange"]
    # 未獲得的稱號不能佩戴
    x = client.put("/api/me/title" + Q, json={"key": "stars:A"}, headers=a["h"])
    assert x.status_code == 400 and x.json()["detail"]["code"] == "title_not_earned"
    # A 路線基本功全部驗證 → 一星；某技能初評 → 綠
    a0 = _route_skills("A", 0)
    a1 = _route_skills("A", 1)
    for c in a0:
        _set(a["uid"], c, "platform_verified")
    _set(a["uid"], a1[0], "platform_initial")
    r = client.get("/api/me/honors" + Q, headers=a["h"]).json()
    ra = next(x for x in r["routes"] if x["route"] == "A")
    assert ra["stars"] == 1 and ra["earned"] == len(a0) + 1
    b0 = next(b for b in ra["badges"] if b["code"] == a0[0])
    assert b0["color"] == "blue" and b0["stars"] == 1 and b0["color_name"] == "验证通过" and b0["earned_at"]
    b1 = next(b for b in ra["badges"] if b["code"] == a1[0])
    assert b1["color"] == "green" and b1["stars"] == 2
    assert "stars:A" in [t["key"] for t in r["titles"]]
    # 佩戴 → 返回稱號；取下
    x = client.put("/api/me/title" + Q, json={"key": "stars:A"}, headers=a["h"]).json()
    assert x["worn"]["name"] == "AI 视觉设计 · 一星"
    assert client.get("/api/me/honors" + Q, headers=a["h"]).json()["worn"]["key"] == "stars:A"
    # 稱號不再滿足（降回初評）→ 不顯示佩戴
    with get_engine().begin() as c:
        c.execute(UserSkillStatus.__table__.update().where(UserSkillStatus.user_id == a["uid"],
                                                          UserSkillStatus.skill_code == a0[0]).values(stage="platform_initial"))
    assert client.get("/api/me/honors" + Q, headers=a["h"]).json()["worn"] is None
    assert client.put("/api/me/title" + Q, json={"key": None}, headers=a["h"]).json() == {"worn": None}
    with get_engine().connect() as c:
        assert c.execute(select(UserTitle).where(UserTitle.user_id == a["uid"])).first() is None


def test_pioneers_and_rarity(env, monkeypatch) -> None:
    a, b = env["a"], env["b"]
    code = _route_skills("B", 0)[0]
    t0 = datetime(2001, 1, 1, tzinfo=timezone.utc)  # 早於任何真實用戶，保證排在前面
    _set(a["uid"], code, "employer_confirmed", t0 + timedelta(days=1))
    _set(b["uid"], code, "platform_verified", t0)
    with get_engine().begin() as c:
        before = c.execute(select(HonorPioneer).where(HonorPioneer.route == "B")).all()
        n = honors.award_pioneers(c, "B")
        mine = c.execute(select(HonorPioneer.user_id).where(HonorPioneer.user_id.in_([a["uid"], b["uid"]]))).scalars().all()
        if len(before) <= honors.PIONEER_N - 2:
            assert n >= 2 and set(mine) == {a["uid"], b["uid"]}
            # 再跑一次不重複
            assert honors.award_pioneers(c, "B") == 0
        # 已滿額：容量檢查
        monkeypatch.setattr(honors, "PIONEER_N", 0)
        assert honors.award_pioneers(c, "B") == 0
    monkeypatch.setattr(honors, "PIONEER_N", 100)
    rb = client.get("/api/me/honors" + Q, headers=b["h"]).json()
    ra = client.get("/api/me/honors" + Q, headers=a["h"]).json()
    pb = next(x for x in rb["routes"] if x["route"] == "B")["pioneer"]
    pa = next(x for x in ra["routes"] if x["route"] == "B")["pioneer"]
    assert pb["rank"] < pa["rank"] and pb["of"] == 100
    assert "pioneer:B" in [t["key"] for t in rb["titles"]]
    assert client.put("/api/me/title" + Q, json={"key": "pioneer:B"}, headers=b["h"]).json()["worn"]["name"] == "先驱 · AI 视频内容"
    # 每日稀有度：用測試日期寫入；分母含兩個測試用戶
    with get_engine().begin() as c:
        rows = honors.compute_rarity(c, TEST_DAY)
        assert rows == len(honors._skills(c)) * 3
        got = {r.stage: (r.holders, r.base) for r in c.execute(
            select(HonorRarity).where(HonorRarity.day == TEST_DAY, HonorRarity.skill_code == code))}
        assert got["platform_initial"][0] >= 2 and got["platform_verified"][0] >= 2 and got["employer_confirmed"][0] >= 1
        assert got["platform_initial"][1] >= 2
    # 注銷（刪用戶）→ 先驅行級聯刪除
    with get_engine().begin() as c:
        c.execute(delete(User).where(User.id == a["uid"]))
        assert c.execute(select(HonorPioneer).where(HonorPioneer.user_id == a["uid"])).first() is None


def test_on_verified_hook_isolated(env, monkeypatch) -> None:
    """授予失敗不影響外層事務（savepoint）。"""
    a = env["a"]

    def boom(conn, route=None):
        raise RuntimeError("x")

    monkeypatch.setattr(honors, "award_pioneers", boom)
    with get_engine().begin() as c:
        honors.on_verified(c, a["uid"], _route_skills("A", 0)[0])
        assert c.execute(select(User.id).where(User.id == a["uid"])).scalar() == a["uid"]


# ---- M12-5（d）褪色與續證提示 ----
def test_renew_pure() -> None:
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)
    assert honors.renew_state(None, now) is None
    assert honors.renew_state(now - timedelta(days=100), now)["state"] == "ok"
    s = honors.renew_state(now - timedelta(days=350), now)
    assert s["state"] == "soon" and s["text"].startswith("15 天后褪色")
    f = honors.renew_state(now - timedelta(days=366), now)
    assert f["state"] == "faded" and "不会撤销" in f["text"]
    old, new = now - timedelta(days=400), now - timedelta(days=3)
    assert honors.proof_at(old, new) == new and honors.proof_at(old, None) == old and honors.proof_at(None, None) is None


def test_fade_api_keeps_stars(env) -> None:
    a = env["a"]
    a0 = _route_skills("A", 0)
    old = datetime.now(timezone.utc) - timedelta(days=400)
    for c in a0:
        _set(a["uid"], c, "platform_verified", old)
    r = client.get("/api/me/honors" + Q, headers=a["h"]).json()
    ra = next(x for x in r["routes"] if x["route"] == "A")
    # 褪色只改展示：顏色、★、路線星級、稱號照舊
    assert ra["stars"] == 1 and ra["faded"] == len(a0) and "stars:A" in [t["key"] for t in r["titles"]]
    b0 = next(b for b in ra["badges"] if b["code"] == a0[0])
    assert b0["faded"] is True and b0["color"] == "blue" and b0["renew"]["state"] == "faded"
    assert {x["code"] for x in r["renew"]} >= set(a0)
    # 未獲得的勳章沒有 renew 字段
    assert all("renew" not in b for b in ra["badges"] if not b["color"])


def test_renewals(env, monkeypatch) -> None:
    """M17-6：有勳章且早於更新的人可補新；答案不下發，全對標新版本，不改勳章；之後才拿到的直接算新版本；限次數。"""
    from pathpilot import renewals as rn
    code = "A1-1"
    qs = [{"q": f"題{i}", "options": [f"{i}甲", f"{i}乙", f"{i}丙", f"{i}丁"], "answer": 2, "why": "因為"} for i in range(3)]
    up = rn.validate([{"skill": code, "version": "2020 版", "since": "2020-01-01", "note": "新增一项", "questions": qs}])
    rn.validate(rn.items())          # 正式文件格式正確
    with pytest.raises(AssertionError):
        rn.validate([up[0] | {"questions": qs[:2]}])
    monkeypatch.setattr(rn, "items", lambda: up)
    a, b = env["a"], env["b"]
    url = f"/api/me/renewals/{code}{Q}"
    badge = lambda u: next(x for r in client.get("/api/me/honors" + Q, headers=u["h"]).json()["routes"] for x in r["badges"] if x["code"] == code)  # noqa: E731
    assert client.get(url).status_code == 401 and client.get(url, headers=a["h"]).status_code == 403
    _set(a["uid"], code, "platform_verified", datetime(2019, 5, 1, tzinfo=timezone.utc))
    _set(b["uid"], code, "platform_initial")
    x = badge(a)
    assert x["version"] == "" and x["update"] == {"version": "2020 版", "note": "新增一项", "n": 3} and x["color"] == "blue"
    assert badge(b)["version"] == "2020 版" and badge(b)["update"] is None and client.get(url, headers=b["h"]).status_code == 404
    p = client.get(url, headers=a["h"]).json()
    assert "answer" not in str(p) and "因" not in str(p) and p == client.get(url, headers=a["h"]).json()
    good = [next(k for k, o in enumerate(q["options"]) if o.endswith("丙")) for q in p["questions"]]
    bad = [(good[0] + 1) % 4, *good[1:]]
    post = lambda ans: client.post(url, json={"answers": ans}, headers=a["h"])  # noqa: E731
    assert post(good[:2]).status_code == 422 and post([-1, 9, 9]).json()["wrong"] == [0, 1, 2]
    r = post(bad).json()
    assert r["passed"] is False and r["wrong"] == [0] and r["why"] == [] and badge(a)["version"] == ""
    for _ in range(rn.MAX_TRIES - 2):
        assert post(bad).status_code == 200
    assert post(good).status_code == 429
    with get_engine().begin() as c:
        c.execute(rn.SkillRenewal.__table__.update().where(rn.SkillRenewal.user_id == a["uid"]).values(window_at=datetime(2020, 1, 1, tzinfo=timezone.utc)))
    r = post(good).json()
    assert r["passed"] and len(r["why"]) == 3
    x = badge(a)
    assert x["version"] == "2020 版" and x["update"] is None and x["color"] == "blue" and x["earned_at"].startswith("2019-05-01")
    assert client.get(url, headers=a["h"]).status_code == 404
