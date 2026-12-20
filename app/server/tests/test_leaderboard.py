# 用途：M12-4 全站總榜測試（2026-12-07）：純函數（實力分、排名與同分規則、名次／百分位段文案）、
#       接口（未登錄 401、未知路線 404、本人名次、隱藏名次後榜上顯示「已隐藏」且本人仍可見、取消隱藏）。
#       用真實 PostgreSQL（可能已有真實用戶）：只斷言測試用戶之間的相對次序；號碼 +86 199 0001 2401/2402，結束時清理。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import auth, honors, leaderboard as lb, main
from pathpilot.db import get_engine
from pathpilot.models import LeaderboardHidden, SmsCode, User, UserSkillStatus

client = TestClient(main.app)
PHONES = ["19900012401", "19900012402"]
E164 = ["+86" + p for p in PHONES]
Q = "?script=hans"
T0 = datetime(2001, 1, 1, tzinfo=timezone.utc)


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where(SmsCode.phone.in_(E164) | (SmsCode.ip == "test-m124")))
        s.execute(delete(User).where(User.phone.in_(E164)))
        s.commit()


def _login(monkeypatch, phone: str) -> dict:
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda p, code: sent.__setitem__(p, code))
    h = {"CF-Connecting-IP": "test-m124"}
    assert client.post("/api/auth/sms/send", json={"phone": phone}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": phone, "code": sent["+86" + phone], "device_id": "dev-m124" + phone[-4:],
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    return {"h": {"Authorization": f"Bearer {r.json()['token']}"}, "uid": r.json()["user"]["id"]}


@pytest.fixture()
def env(monkeypatch):
    _cleanup()
    yield {"a": _login(monkeypatch, PHONES[0]), "b": _login(monkeypatch, PHONES[1])}
    _cleanup()


def _set(uid: int, code: str, stage: str, at: datetime) -> None:
    with get_engine().begin() as c:
        c.execute(UserSkillStatus.__table__.insert().values(user_id=uid, skill_code=code, stage=stage,
                                                            stage_at=at, passed_count=2))


# ---- 純函數 ----
def test_pure() -> None:
    sk = [{"code": "x0", "level_no": 0}, {"code": "y0", "level_no": 0}, {"code": "x1", "level_no": 1}]
    t1, t2 = T0, T0 + timedelta(days=3)
    assert lb.score_of(sk, {}) == (0, None)
    # 初評不計分；驗證 ★1；僱主確認同權；高層 ★2
    assert lb.score_of(sk, {"x0": {"stage": "platform_initial", "stage_at": t1}}) == (0, None)
    assert lb.score_of(sk, {"x0": {"stage": "platform_verified", "stage_at": t1},
                            "x1": {"stage": "employer_confirmed", "stage_at": t2}}) == (3, t2)
    rows = [{"user_id": 5, "score": 3, "at": t2}, {"user_id": 9, "score": 3, "at": t1},
            {"user_id": 2, "score": 1, "at": t1}, {"user_id": 1, "score": 0, "at": None},
            {"user_id": 4, "score": 3, "at": t1}]
    assert [(r["user_id"], r["rank"]) for r in lb.rank_rows(rows)] == [(4, 1), (9, 2), (5, 3), (2, 4)]
    # 名次文案
    assert lb.percentile_text(None, 30)["text"].startswith("验证第一项")
    p = lb.percentile_text(128, 12430)
    assert p["rank"] == 128 and p["pct"] == 2 and p["text"] == "第 128 名 / 12,430 人 · 前 2%"
    assert lb.percentile_text(1, 500)["pct"] == 1
    # 人數 < 20：只給百分位段，不給名次
    assert lb.percentile_text(1, 10) | {} == {"rank": None, "total": 10, "pct": None, "band": "前 10%",
                                             "text": "前 10%（路线人数不足 20，暂只显示百分位段）"}
    assert lb.percentile_text(2, 10)["band"] == "前 25%" and lb.percentile_text(5, 10)["band"] == "前 50%"
    assert lb.percentile_text(9, 10)["band"] == "后 50%"


# ---- 接口 ----
def _codes(route: str, level: int) -> list[str]:
    with get_engine().connect() as c:
        return [s["code"] for s in honors._skills(c) if s["route"] == route and s["level_no"] == level]


def test_api(env, monkeypatch) -> None:
    a, b = env["a"], env["b"]
    assert client.get("/api/leaderboard/A").status_code == 401
    x = client.get("/api/leaderboard/ZZ" + Q, headers=a["h"])
    assert x.status_code == 404 and x.json()["detail"]["code"] == "route_not_found"
    r = client.get("/api/leaderboard/A" + Q, headers=a["h"]).json()
    assert r["me"]["rank"] is None and r["me"]["score"] == 0 and r["me"]["hidden"] is False and "不分国家" in r["rule"]
    total0 = r["total"]
    # a：A 路線 2 項基本功驗證（早、★2）；b：1 項基本功驗證＋1 項第 1 層驗證（晚、★3）
    a0, a1 = _codes("A", 0), _codes("A", 1)
    _set(a["uid"], a0[0], "platform_verified", T0)
    _set(a["uid"], a0[1], "platform_verified", T0)
    _set(b["uid"], a0[0], "platform_verified", T0 + timedelta(days=1))
    _set(b["uid"], a1[0], "employer_confirmed", T0 + timedelta(days=2))
    # 強制人數門檻為 1，檢查名次表
    monkeypatch.setattr(lb, "MIN_BASE", 1)
    ra = client.get("/api/leaderboard/A" + Q, headers=a["h"]).json()
    assert ra["total"] == total0 + 2 and ra["me"]["score"] == 2
    rb = client.get("/api/leaderboard/A" + Q, headers=b["h"]).json()
    assert rb["me"]["score"] == 3 and rb["me"]["rank"] < ra["me"]["rank"]
    assert rb["me"]["text"].startswith(f"第 {rb['me']['rank']} 名")
    mine_b = [row for row in rb["rows"] if row.get("me")]
    assert len(mine_b) == 1 and mine_b[0]["score"] == 3 and mine_b[0]["name"].startswith("Transkill 用户 ")
    # a 的路線星級：基本功全驗證才 1 星
    with get_engine().connect() as c:
        n_a0 = len([s for s in honors._skills(c) if s["route"] == "A" and s["level_no"] == 0 and s["open"]])
    row_a = next(row for row in ra["rows"] if row.get("me"))
    assert row_a["stars"] == (1 if n_a0 == 2 else 0)
    # a 隱藏名次：b 看到 a 那一行是「已隐藏」，總人數不變；a 自己仍能看到名次
    assert client.put("/api/me/rank-hidden" + Q, json={"hidden": True}, headers=a["h"]).json() == {"hidden": True}
    rb2 = client.get("/api/leaderboard/A" + Q, headers=b["h"]).json()
    assert rb2["total"] == ra["total"]
    hid = [row for row in rb2["rows"] if row["rank"] == ra["me"]["rank"]]
    assert hid and hid[0]["hidden"] is True and hid[0]["score"] is None
    ra2 = client.get("/api/leaderboard/A" + Q, headers=a["h"]).json()
    assert ra2["me"]["hidden"] is True and ra2["me"]["rank"] == ra["me"]["rank"]
    s = client.get("/api/me/ranks" + Q, headers=a["h"]).json()
    assert s["hidden"] is True and {x["route"] for x in s["routes"]} >= {"A", "B"}
    assert next(x for x in s["routes"] if x["route"] == "A")["score"] == 2
    assert client.put("/api/me/rank-hidden" + Q, json={"hidden": False}, headers=a["h"]).json() == {"hidden": False}
    with get_engine().connect() as c:
        assert c.execute(select(LeaderboardHidden).where(LeaderboardHidden.user_id == a["uid"])).first() is None
    # 人數門檻恢復：真實路線人數 < 20 時不列名次表、只給百分位段
    monkeypatch.setattr(lb, "MIN_BASE", 10 ** 6)
    r3 = client.get("/api/leaderboard/A" + Q, headers=b["h"]).json()
    assert r3["rows"] == [] and r3["note"] and r3["me"]["rank"] is None and r3["me"]["band"]
