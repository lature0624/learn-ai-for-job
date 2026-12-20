# 用途：M12-5（a）努力線測試（2026-12-07）：純函數（等級曲線、連續天數、社群每日上限、日常成就）、
#       接口（未登錄 401、空帳號、交卷＋社群補記與上限、冪等、來源刪除不扣 XP、每日目標設置與校驗）。
#       用真實 PostgreSQL；號碼 +86 199 0001 2501，結束時清理。
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import auth, effort as ef, main
from pathpilot.db import get_engine
from pathpilot.models import CommunityPost, Question, SmsCode, TestAttempt, User, XpEvent

client = TestClient(main.app)
PHONE = "19900012501"
E164 = "+86" + PHONE
Q = "?script=hans"


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where(SmsCode.phone.in_([E164]) | (SmsCode.ip == "test-m125")))
        s.execute(delete(User).where(User.phone == E164))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda p, code: sent.__setitem__(p, code))
    h = {"CF-Connecting-IP": "test-m125"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE, "code": sent[E164], "device_id": "dev-m125",
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    yield {"h": {"Authorization": f"Bearer {r.json()['token']}"}, "uid": r.json()["user"]["id"]}
    _cleanup()


# ---- 純函數 ----
def test_level_curve() -> None:
    assert ef.level_of(0) == {"level": 1, "into": 0, "need": 50, "to_next": 50, "max": False}
    assert ef.level_of(49)["level"] == 1
    assert ef.level_of(50) | {} == {"level": 2, "into": 0, "need": 75, "to_next": 75, "max": False}
    assert ef.level_of(125)["level"] == 3 and ef.level_of(124)["to_next"] == 1
    assert ef.level_of(10 ** 9)["level"] == ef.MAX_LEVEL and ef.level_of(10 ** 9)["max"]


def test_streaks() -> None:
    t = date(2026, 12, 7)
    d = lambda n: t - timedelta(days=n)  # noqa: E731
    assert ef.streaks(set(), t) == {"current": 0, "best": 0, "today_done": False}
    # 今天未做：截至昨天的 3 天仍保留
    assert ef.streaks({d(1), d(2), d(3), d(10)}, t) == {"current": 3, "best": 3, "today_done": False}
    assert ef.streaks({d(0), d(1), d(5), d(6), d(7), d(8)}, t) == {"current": 2, "best": 4, "today_done": True}
    # 斷了兩天：當前 0
    assert ef.streaks({d(2), d(3)}, t)["current"] == 0


def test_caps_and_achievements() -> None:
    t = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)  # 北京 10:00
    items = [{"kind": "post", "ref": f"p:{i}", "at": t + timedelta(minutes=i), "xp": 5} for i in range(4)]
    items += [{"kind": "test_micro", "ref": "a:1", "at": t, "xp": 10},
              {"kind": "reply", "ref": "c:1", "at": t + timedelta(days=1), "xp": 3}]
    out = ef.apply_caps(items, {date(2026, 12, 7): 5})
    xp = {i["ref"]: i["xp"] for i in out}
    assert xp == {"a:1": 10, "p:0": 5, "p:1": 5, "p:2": 0, "p:3": 0, "c:1": 3}
    # 北京日界：UTC 16:30 屬於第二天
    assert ef.day_of(datetime(2026, 12, 7, 16, 30, tzinfo=timezone.utc)) == date(2026, 12, 8)
    a = {x["code"]: x for x in ef.achievements({"tests": 12, "best_streak": 5, "level": 3})}
    assert a["first_test"]["done"] and a["tests_10"]["done"] and a["streak_3"]["done"]
    assert not a["streak_7"]["done"] and a["streak_7"]["have"] == 5 and not a["first_review"]["done"]


# ---- 接口 ----
def test_api(env) -> None:
    assert client.get("/api/me/effort").status_code == 401
    h, uid = env["h"], env["uid"]
    r = client.get("/api/me/effort" + Q, headers=h).json()
    assert r["xp_total"] == 0 and r["level"]["level"] == 1 and r["today"]["goal"] == 10
    assert r["streak"]["current"] == 0 and len(r["week"]) == 7 and not any(a["done"] for a in r["achievements"])

    now = datetime.now(timezone.utc)
    with get_engine().begin() as c:
        q = c.execute(select(Question.id, Question.skill_code).limit(1)).first()
        assert q is not None
        c.execute(TestAttempt.__table__.insert().values(
            user_id=uid, question_id=q.id, skill_code=q.skill_code, kind="micro", qtype="find_errors",
            status="submitted", time_limit_sec=600, started_at=now - timedelta(minutes=5), deadline_at=now,
            finished_at=now, answers={}))
        c.execute(TestAttempt.__table__.insert().values(  # 超時作廢不給 XP
            user_id=uid, question_id=q.id, skill_code=q.skill_code, kind="micro", qtype="find_errors",
            status="expired", time_limit_sec=600, started_at=now - timedelta(minutes=5), deadline_at=now,
            finished_at=now, answers={}))
        pids = [c.execute(CommunityPost.__table__.insert().values(
            user_id=uid, skill_code=q.skill_code, kind="qa", title=f"测试帖 {i}", body="内容", status="active")
            .returning(CommunityPost.id)).scalar_one() for i in range(4)]

    r = client.get("/api/me/effort" + Q, headers=h).json()
    assert r["xp_total"] == 25          # 微驗證 10＋社群 15（上限，第 4 帖 0 分）
    assert r["today"] | {} == {"day": r["today"]["day"], "xp": 25, "goal": 10, "met": True}
    assert r["streak"] == {"current": 1, "best": 1, "today_done": True}
    a = {x["code"]: x["done"] for x in r["achievements"]}
    assert a["first_test"] and a["first_share"] and not a["first_review"]
    assert r["recent"][0]["xp"] > 0 and len(r["recent"]) == 4   # 0 分記錄不列出

    # 冪等＋來源刪除不扣
    with get_engine().begin() as c:
        c.execute(delete(CommunityPost).where(CommunityPost.id.in_(pids)))
    assert client.get("/api/me/effort" + Q, headers=h).json()["xp_total"] == 25
    with get_engine().connect() as c:
        assert c.execute(select(XpEvent.id).where(XpEvent.user_id == uid)).all().__len__() == 5

    # 每日目標
    assert client.put("/api/me/daily-goal", json={"goal": 15}, headers=h).status_code == 422
    assert client.put("/api/me/daily-goal" + Q, json={"goal": 30}, headers=h).json() == {"daily_goal": 30}
    r = client.get("/api/me/effort" + Q, headers=h).json()
    assert r["today"]["goal"] == 30 and r["today"]["met"] is False
