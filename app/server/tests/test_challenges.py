# 用途：M8-6 每月挑戰後端測試（2026-12-02）：PRD 4.7 F-COM、F-PTS。
#       後台新建校驗（題型、已用、已被做過、時間）、發佈／取消、未發佈不可見、挑戰題不進普通抽題、
#       未開始不公開簡報、參加（開作品驗證、截止不晚於挑戰截止、冪等、作答中擋、做過擋、次數規則）、
#       積分（交卷參與分、通過分、改判撤銷、冪等）、注銷級聯。用真實 PostgreSQL；模板 TEST-m86-*、號碼 +86 199 0000 86xx。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import attempts as att
from pathpilot import auth, challenges, main, points
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import (ChallengeEntry, MonthlyChallenge, PointsLedger, Question, QuestionTemplate, SmsCode,
                              TestAttempt, User)

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000860{i}", f"+861990000860{i}") for i in range(1, 4)}
TPL = "TEST-m86-work"
SK = "A1-1"
Q = "?script=hans"
ADMIN = {"X-Admin-Token": "", "X-Admin-Name": "pytest"}
CONTENT = {"stem": "为茶饮品牌做 1 张小红书封面", "brief": {"brand": "清新茶饮", "audience": "大学生", "goal": "新品种草",
                                                 "must_have": ["茶杯"], "must_not": ["人物"], "checklist": ["秘密"]},
           "deliverables": [{"name": "封面", "media": "image", "spec": "3:4"}], "process_required": ["最终提示词"]}


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m86")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m86%"))
        c.execute(delete(MonthlyChallenge).where(MonthlyChallenge.question_id.in_(ids)))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m86%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m86%")))


def _q(c, key: str, **kw) -> int:
    v = dict(template_code=TPL, skill_code=SK, kind="work", qtype="work_brief", variables={}, combo_key=key,
             content=CONTENT, status="approved", media_status="none", gen_model="fake") | kw
    return c.execute(Question.__table__.insert().values(**v).returning(Question.id)).scalar_one()


@pytest.fixture()
def env(monkeypatch):
    """作品題開關打開；3 道 A1-1 作品題（q1、q2 給挑戰，q3 普通）；3 個登錄用戶。"""
    _cleanup()
    monkeypatch.setattr(main, "TEST_QUOTA", None)
    ADMIN["X-Admin-Token"] = main.get_settings().ADMIN_TOKEN.get_secret_value() or "x"
    st = get_settings().model_copy(update={"TEST_WORK_OPEN": True})
    monkeypatch.setattr(att, "get_settings", lambda: st)
    with get_engine().begin() as c:
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code=SK, kind="work", qtype="work_brief", title="挑战测试", time_limit_sec=48 * 3600,
            variables={}, gen_instructions="t", needs_media=False, active=True))
        qs = {k: _q(c, f"m86{k}") for k in ("q1", "q2", "q3")}
        qs["micro"] = _q(c, "m86m", kind="micro", qtype="find_errors")
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m86"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m86-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    yield {"q": qs, "h": h, "uid": uid}
    _cleanup()


def _t(**kw) -> str:
    return (datetime.now(timezone.utc) + timedelta(**kw)).isoformat()


def create(qid, title="十二月挑战：茶饮封面", start=None, end=None):
    return client.post("/api/admin/challenges", headers=ADMIN, json={
        "title": title, "intro": "真实品牌需求", "question_id": qid,
        "starts_at": start or _t(hours=-1), "ends_at": end or _t(days=10)})


def published(qid, **kw) -> int:
    r = create(qid, **kw)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert client.post(f"/api/admin/challenges/{cid}/publish", headers=ADMIN).json()["status"] == "published"
    return cid


def join(env, cid, who="u1"):
    return client.post(f"/api/challenges/{cid}/join" + Q, headers=env["h"][who])


def test_pure():
    t = datetime.now(timezone.utc)
    ch = {"status": "published", "starts_at": t + timedelta(hours=1), "ends_at": t + timedelta(days=2)}
    assert challenges.phase(ch, t) == "upcoming"
    assert challenges.phase(ch, t + timedelta(days=1)) == "open"
    assert challenges.phase(ch, t + timedelta(days=3)) == "ended"
    assert challenges.phase(ch | {"status": "draft"}, t) == "draft"
    assert challenges.entry_state(None) == "none"
    assert challenges.entry_state({"status": "submitted", "passed": None}) == "pending"
    assert challenges.entry_state({"status": "submitted", "passed": False}) == "failed"
    assert challenges.entry_state({"status": "expired", "passed": False}) == "expired"


def test_admin_create_validate(env):
    q = env["q"]
    assert client.get("/api/admin/challenges").status_code == 403
    assert create(q["micro"]).status_code == 400                     # 不是作品題
    assert create(q["q1"], title="短").status_code == 400
    assert create(q["q1"], start=_t(hours=-1), end=_t(hours=2)).status_code == 400   # 不足 1 天
    assert create(q["q1"], start=_t(days=-1), end=_t(days=50)).status_code == 400    # 超 45 天
    assert create(q["q1"], start="2026-12-01T00:00:00", end=_t(days=3)).status_code == 400  # 無時區
    assert create(999999999).status_code == 404
    r = create(q["q1"])
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["skill_code"] == SK
    assert create(q["q1"]).status_code == 409                         # 一題只用於一個挑戰
    cid = r.json()["id"]
    # 草稿不可見
    assert client.get("/api/challenges" + Q).json()["items"] == [] or all(
        i["id"] != cid for i in client.get("/api/challenges" + Q).json()["items"])
    assert client.get(f"/api/challenges/{cid}" + Q).status_code == 404
    assert join(env, cid).status_code == 404
    assert client.post(f"/api/admin/challenges/{cid}/publish", headers=ADMIN).json()["status"] == "published"
    assert client.post(f"/api/admin/challenges/{cid}/publish", headers=ADMIN).status_code == 409
    assert client.post(f"/api/admin/challenges/{cid}/bogus", headers=ADMIN).status_code == 404
    assert any(i["id"] == cid for i in client.get("/api/admin/challenges", headers=ADMIN).json()["items"])
    # 普通測試已做過的題不能用作挑戰
    with get_engine().begin() as c:
        t = datetime.now(timezone.utc)
        c.execute(TestAttempt.__table__.insert().values(
            user_id=env["uid"]["u3"], question_id=q["q2"], skill_code=SK, kind="work", qtype="work_brief",
            status="expired", time_limit_sec=10, started_at=t, deadline_at=t, answers={}))
    assert create(q["q2"]).status_code == 409


def test_challenge_question_excluded_from_normal_draw(env):
    cid = published(env["q"]["q1"])
    with get_engine().begin() as c:
        cands = att.candidate_questions(c, env["uid"]["u1"], SK)
    assert env["q"]["q1"] not in cands and env["q"]["q3"] in cands
    # 普通開題不會抽到挑戰題 q1
    r = client.post("/api/test/start" + Q, json={"skill_code": SK}, headers=env["h"]["u2"])
    assert r.status_code == 200
    with get_engine().begin() as c:
        assert c.execute(select(TestAttempt.question_id).where(TestAttempt.id == r.json()["attempt"]["id"])).scalar() != env["q"]["q1"]
    # u2 有作答中的同技能題 → 不能參加
    assert join(env, cid, "u2").status_code == 409


def test_upcoming_hides_brief(env):
    cid = published(env["q"]["q1"], start=_t(days=1), end=_t(days=5))
    d = client.get(f"/api/challenges/{cid}" + Q).json()["challenge"]
    assert d["phase"] == "upcoming" and "brief" not in d
    assert join(env, cid).status_code == 409


def test_join_flow_and_points(env):
    end = datetime.now(timezone.utc) + timedelta(hours=30)
    cid = published(env["q"]["q1"], end=end.isoformat())
    lst = client.get("/api/challenges" + Q).json()["items"]
    me = next(i for i in lst if i["id"] == cid)
    assert me["phase"] == "open" and me["mine"]["state"] == "none" and me["participants"] == 0
    d = client.get(f"/api/challenges/{cid}" + Q, headers=env["h"]["u1"]).json()["challenge"]
    assert d["brief"]["brand"] == "清新茶饮" and "checklist" not in d["brief"] and d["brief"]["deliverables"][0]["spec"] == "3:4"
    r = join(env, cid)
    assert r.status_code == 200, r.text
    mine = r.json()["challenge"]["mine"]
    assert mine["state"] == "active" and mine["attempt_id"]
    aid = mine["attempt_id"]
    with get_engine().begin() as c:
        a = c.execute(select(TestAttempt.__table__).where(TestAttempt.id == aid)).mappings().one()
    assert a["question_id"] == env["q"]["q1"] and a["kind"] == "work"
    assert abs((a["deadline_at"] - end).total_seconds()) < 2          # 截止不晚於挑戰截止（30h < 48h）
    # 冪等；作品題頁面按技能續做同一題
    assert join(env, cid).json()["challenge"]["mine"]["attempt_id"] == aid
    assert client.post("/api/test/start" + Q, json={"skill_code": SK}, headers=env["h"]["u1"]).json()["attempt"]["id"] == aid
    # 交卷（模擬）→ 參與分；通過 → 通過分；改判 → 撤銷通過分
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(
            status="submitted", finished_at=datetime.now(timezone.utc), result={"pending_review": True}))
    d = client.get(f"/api/challenges/{cid}" + Q, headers=env["h"]["u1"]).json()["challenge"]
    assert d["mine"]["state"] == "pending" and d["participants"] == 1
    uid = env["uid"]["u1"]
    with get_engine().begin() as c:
        assert points.balance(c, uid) == challenges.JOIN_POINTS
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(passed=True))
        assert challenges.sync_awards(c, challenge_id=cid) == 1
        assert challenges.sync_awards(c, challenge_id=cid) == 0
        assert points.balance(c, uid) == challenges.JOIN_POINTS + challenges.PASS_POINTS
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(passed=False))
        challenges.sync_awards(c)
        assert points.balance(c, uid) == challenges.JOIN_POINTS
    hist = client.get("/api/me/points" + Q, headers=env["h"]["u1"]).json()["points"]["items"]
    assert any(i["label"] == "参加每月挑战" for i in hist)
    # 取消後不可見、不能再參加，已記積分保留
    assert client.post(f"/api/admin/challenges/{cid}/cancel", headers=ADMIN).json()["status"] == "cancelled"
    assert join(env, cid, "u2").status_code == 404
    with get_engine().begin() as c:
        assert points.balance(c, uid) == challenges.JOIN_POINTS


def test_join_blocks(env, monkeypatch):
    cid = published(env["q"]["q1"])
    # 做過該題 → 不能參加
    with get_engine().begin() as c:
        t = datetime.now(timezone.utc)
        c.execute(TestAttempt.__table__.insert().values(
            user_id=env["uid"]["u2"], question_id=env["q"]["q1"], skill_code=SK, kind="work", qtype="work_brief",
            status="expired", time_limit_sec=10, started_at=t, deadline_at=t, finished_at=t, passed=False, answers={}))
    assert join(env, cid, "u2").status_code == 409
    # 次數規則：超時作廢不給積分；次數用完 → 429
    from pathpilot import quota
    monkeypatch.setattr(quota, "FREE_PER_SKILL", 0)
    r = join(env, cid, "u3")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "quota"
    monkeypatch.setattr(quota, "FREE_PER_SKILL", 6)
    aid = join(env, cid, "u3").json()["challenge"]["mine"]["attempt_id"]
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(status="expired", passed=False))
        challenges.sync_awards(c, user_id=env["uid"]["u3"])
        assert points.balance(c, env["uid"]["u3"]) == 0
    assert client.get(f"/api/challenges/{cid}" + Q, headers=env["h"]["u3"]).json()["challenge"]["mine"]["state"] == "expired"


def test_account_delete_cascades(env, tmp_path):
    from pathpilot import account
    cid = published(env["q"]["q1"])
    assert join(env, cid).status_code == 200
    with get_engine().begin() as c:
        st = account.delete_account(c, env["uid"]["u1"], media_root=tmp_path)
    assert st["challenge_entries"] == 1
    with get_engine().begin() as c:
        assert c.execute(select(ChallengeEntry).where(ChallengeEntry.challenge_id == cid)).first() is None
