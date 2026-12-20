# 用途：M12-5（c）每週挑戰測試（2026-12-07）：純函數（週界、剩餘天數、週榜排序、挑戰進度）、
#       接口（未登錄 401、未知路線 404、交卷後 XP 歸到題目所屬路線、他人 XP 讀榜前補記、人數 < 20 不列名次表、本人各路線進度）。
#       用真實 PostgreSQL；號碼 +86 199 0001 2511／2512，結束時清理。
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import auth, main, weekly as wk
from pathpilot.db import get_engine
from pathpilot.models import Question, Skill, SmsCode, TestAttempt, User, XpEvent

client = TestClient(main.app)
PHONES = ["19900012511", "19900012512"]
E164 = ["+86" + p for p in PHONES]
Q = "?script=hans"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where(SmsCode.phone.in_(E164) | (SmsCode.ip == "test-m125c")))
        s.execute(delete(User).where(User.phone.in_(E164)))
        s.commit()


def _login(phone: str, sent: dict) -> tuple[dict, int]:
    h = {"CF-Connecting-IP": "test-m125c"}
    assert client.post("/api/auth/sms/send", json={"phone": phone}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": phone, "code": sent["+86" + phone], "device_id": "dev-m125c",
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["user"]["id"]


@pytest.fixture()
def env(monkeypatch):
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda p, code: sent.__setitem__(p, code))
    users = [_login(p, sent) for p in PHONES]
    yield users
    _cleanup()


# ---- 純函數 ----
def test_pure() -> None:
    sun, mon, wed = date(2026, 12, 6), date(2026, 12, 7), date(2026, 12, 9)
    assert wk.week_start(wed) == mon and wk.week_start(mon) == mon and wk.week_start(sun) == date(2026, 11, 30)
    assert wk.week_bounds(wed) == (mon, date(2026, 12, 13))
    assert wk.days_left(mon) == 7 and wk.days_left(sun) == 1
    t = datetime(2026, 12, 7, 1, tzinfo=timezone.utc)
    rows = [{"user_id": 3, "xp": 20, "at": t}, {"user_id": 1, "xp": 20, "at": t + timedelta(hours=1)},
            {"user_id": 2, "xp": 35, "at": t}, {"user_id": 4, "xp": 0, "at": t}]
    assert [(r["user_id"], r["rank"]) for r in wk.rank_week(rows)] == [(2, 1), (3, 2), (1, 3)]
    assert wk.challenge(0) == {"xp": 0, "target": 40, "done": False, "pct": 0, "to_go": 40}
    assert wk.challenge(55) | {} == {"xp": 55, "target": 40, "done": True, "pct": 100, "to_go": 0}


# ---- 接口 ----
def test_api(env) -> None:
    (h1, u1), (h2, u2) = env
    assert client.get("/api/me/weekly").status_code == 401
    assert client.get("/api/weekly/ZZ" + Q, headers=h1).status_code == 404
    now = datetime.now(timezone.utc)
    with get_engine().begin() as c:
        q = c.execute(select(Question.id, Question.skill_code, Skill.route)
                      .join(Skill, Skill.code == Question.skill_code).limit(1)).first()
        assert q is not None
        for uid, n in ((u1, 1), (u2, 2)):
            for _ in range(n):
                c.execute(TestAttempt.__table__.insert().values(
                    user_id=uid, question_id=q.id, skill_code=q.skill_code, kind="micro", qtype="find_errors",
                    status="submitted", time_limit_sec=600, started_at=now - timedelta(minutes=5),
                    deadline_at=now, finished_at=now, answers={}))

    # 本人進度：只補記本人
    r = client.get("/api/me/weekly" + Q, headers=h1).json()
    mine = {x["route"]: x for x in r["routes"]}
    assert mine[q.route]["xp"] == 10 and not mine[q.route]["done"] and r["target"] == 40
    assert r["week"]["days_left"] in range(1, 8)
    with get_engine().connect() as c:
        assert c.execute(select(XpEvent.skill_code).where(XpEvent.user_id == u1)).scalar() == q.skill_code
        assert c.execute(select(XpEvent.id).where(XpEvent.user_id == u2)).first() is None

    # 週榜：讀榜前補記他人（u2 未打開過努力線頁）
    b = client.get(f"/api/weekly/{q.route}" + Q, headers=h1).json()
    assert b["total"] >= 2 and b["me"]["xp"] == 10 and b["challenge"]["to_go"] == 30
    assert b["last_week"]["xp"] == 0 and b["last_week"]["text"] == "上周未参与"
    with get_engine().connect() as c:
        assert c.execute(select(XpEvent.xp).where(XpEvent.user_id == u2)).all().__len__() == 2
    if b["total"] < 20:
        assert b["rows"] == [] and b["me"]["rank"] is None and b["me"]["band"]
    b2 = client.get(f"/api/weekly/{q.route}" + Q, headers=h2).json()
    assert b2["me"]["xp"] == 20
