# 用途：M3-3 測試次數規則測試（2026-12-01）：PRD F-TST-3 四條規則——每技能每週 2 道、未通過隔 24 小時、
#       每技能免費 6 道、每天合計 3 道；北京時間自然日／自然週邊界；續做不計數；多項同時不滿足時的提示；
#       開題接口 429、次數狀態接口、技能詳情附次數。
#       用真實 PostgreSQL；直接寫入答題記錄並替換時鐘；模板 TEST-m33-*、號碼 +86 199 0000 33xx，結束時清理。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from pathpilot import attempts as att
from pathpilot import auth, main, quota
from pathpilot.db import get_engine
from pathpilot.models import Question, QuestionTemplate, SmsCode, TestAttempt, User

client = TestClient(main.app)
PHONE = ("19900003301", "+8619900003301")
TPL = "TEST-m33-tpl"
CST = timezone(timedelta(hours=8))
# 基準時間：2026-12-02（週三）北京時間 15:00
T0 = datetime(2026, 12, 2, 15, 0, tzinfo=CST)


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(SmsCode).where((SmsCode.phone == PHONE[1]) | (SmsCode.ip == "test-m33")))
        c.execute(delete(User).where(User.phone == PHONE[1]))  # 答題記錄級聯刪除
        ids = select(Question.id).where(Question.template_code == TPL)
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code == TPL))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code == TPL))


@pytest.fixture()
def env(monkeypatch):
    """1 個用戶、1 道題（只作答題記錄外鍵用）；時鐘固定在 T0。"""
    _cleanup()
    clock = {"t": T0}
    monkeypatch.setattr(att, "now", lambda: clock["t"])
    with get_engine().begin() as c:
        uid = c.execute(User.__table__.insert().values(phone=PHONE[1]).returning(User.id)).scalar_one()
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code="A1-3", kind="micro", qtype="find_errors", title="次數測試", time_limit_sec=300,
            variables={}, gen_instructions="t", needs_media=True, active=True))
        qid = c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code="A1-3", kind="micro", qtype="find_errors", variables={}, combo_key="c0",
            content={"stem": "x"}, status="pending", media_status="pending", gen_model="fake").returning(Question.id)).scalar_one()
    yield {"uid": uid, "qid": qid, "clock": clock}
    _cleanup()


def add(env, started: datetime, skill="A1-3", status="submitted", passed=True, finished: datetime | None = None):
    """寫入一條答題記錄（started 為開題時間；已結束的記錄 finished 默認開題後 5 分鐘）。"""
    fin = None if status == "active" else (finished or started + timedelta(minutes=5))
    with get_engine().begin() as c:
        c.execute(TestAttempt.__table__.insert().values(
            user_id=env["uid"], question_id=env["qid"], skill_code=skill, kind="micro", qtype="find_errors",
            status=status, time_limit_sec=300, started_at=started, deadline_at=started + timedelta(seconds=300),
            finished_at=fin, n_items=1, current_item=1, answers={},
            passed=None if status == "active" else passed))


def st(env, skill="A1-3", t=None):
    with get_engine().begin() as c:
        return quota.status(c, env["uid"], skill, t or env["clock"]["t"])


def test_week_boundaries():
    """北京時間自然週從週一 00:00 起；自然日 00:00 起（UTC 跨日不影響）。"""
    t = datetime(2026, 12, 6, 23, 30, tzinfo=CST)  # 週日深夜
    assert quota.week_start(t) == datetime(2026, 11, 30, tzinfo=CST)
    assert quota.week_start(datetime(2026, 12, 7, 0, 0, tzinfo=CST)) == datetime(2026, 12, 7, tzinfo=CST)
    # UTC 2026-12-01 17:00 ＝ 北京時間 12-02 01:00
    assert quota.day_start(datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 2, tzinfo=CST)


def test_fresh_user_allowed(env):
    s = st(env)
    assert s["allowed"] and not s["resume"] and s["reason_code"] is None
    assert (s["week_used"], s["day_used"], s["free_used"]) == (0, 0, 0)
    assert (s["week_limit"], s["day_limit"], s["free_limit"]) == (2, 3, 6)


def test_weekly_two_per_skill(env):
    """同技能本週已開 2 道 → 不可開，下週一 00:00 解除；其他技能不受影響；上週的不算。"""
    add(env, datetime(2026, 11, 29, 20, 0, tzinfo=CST))  # 上週日
    add(env, datetime(2026, 11, 30, 9, 0, tzinfo=CST))   # 本週一
    assert st(env)["allowed"] and st(env)["week_used"] == 1
    add(env, datetime(2026, 12, 1, 9, 0, tzinfo=CST))
    s = st(env)
    assert not s["allowed"] and s["reason_code"] == "weekly"
    assert datetime.fromisoformat(s["next_at"]) == datetime(2026, 12, 7, tzinfo=CST)
    assert st(env, "B1-4")["allowed"]
    assert st(env, t=datetime(2026, 12, 7, 0, 0, 1, tzinfo=CST))["allowed"]


def test_fail_cooldown_24h(env):
    """未通過（含超時作廢）後同技能隔 24 小時；通過不受限；以最近一次結束的記錄為準。"""
    fin = T0 - timedelta(hours=2)
    add(env, fin - timedelta(minutes=5), passed=False, finished=fin)
    s = st(env)
    assert not s["allowed"] and s["reason_code"] == "cooldown"
    assert datetime.fromisoformat(s["cooldown_until"]) == fin + timedelta(hours=24)
    assert st(env, "B1-4")["allowed"]  # 只限同技能
    assert st(env, t=fin + timedelta(hours=24, seconds=1))["allowed"]


def test_expired_counts_as_fail(env):
    fin = T0 - timedelta(hours=1)
    add(env, fin - timedelta(minutes=6), status="expired", passed=False, finished=fin)
    assert st(env)["reason_code"] == "cooldown"


def test_pass_after_fail_clears_cooldown(env):
    add(env, T0 - timedelta(days=3), passed=False)
    add(env, T0 - timedelta(hours=1), passed=True)
    assert st(env)["allowed"] and st(env)["cooldown_until"] is None


def test_free_six_per_skill(env):
    """每技能累計 6 道免費（跨週累計）；用完後不可開、無解除時間；其他技能不受影響。"""
    for w in range(3):
        for k in range(2):
            add(env, T0 - timedelta(days=7 * (w + 1), hours=k))
    s = st(env)
    assert s["free_used"] == 6 and not s["allowed"] and s["reason_code"] == "free_used_up" and s["next_at"] is None
    assert "积分" in s["reason"]
    assert st(env, "B1-4")["allowed"]


def test_daily_three_total(env):
    """每人每天合計 3 道（跨技能）；北京時間次日 00:00 解除；昨天的不算。"""
    add(env, datetime(2026, 12, 1, 23, 50, tzinfo=CST), skill="B1-1")  # 昨天
    add(env, datetime(2026, 12, 2, 8, 0, tzinfo=CST), skill="A1-1")
    add(env, datetime(2026, 12, 2, 9, 0, tzinfo=CST), skill="B1-1")
    assert st(env, "A1-3")["allowed"] and st(env, "A1-3")["day_used"] == 2
    add(env, datetime(2026, 12, 2, 10, 0, tzinfo=CST), skill="B1-4")
    s = st(env, "A1-3")
    assert not s["allowed"] and s["reason_code"] == "daily"
    assert datetime.fromisoformat(s["next_at"]) == datetime(2026, 12, 3, tzinfo=CST)
    assert st(env, "A1-3", datetime(2026, 12, 3, 0, 0, 1, tzinfo=CST))["allowed"]


def test_multiple_blocks_report_latest(env):
    """同時被「每天」和「24 小時」卡住時，提示最晚解除的那一項。"""
    fin = T0 - timedelta(minutes=30)  # 冷卻到明天 14:30，晚於明天 00:00
    add(env, T0 - timedelta(hours=3), skill="A1-1")
    add(env, T0 - timedelta(hours=2), skill="B1-1")
    add(env, fin - timedelta(minutes=5), passed=False, finished=fin)
    s = st(env)
    assert s["reason_code"] == "cooldown" and datetime.fromisoformat(s["next_at"]) == fin + timedelta(hours=24)


def test_resume_not_blocked(env):
    """有同技能作答中的題時可續做（不計新數）；他技能被每天上限卡住。"""
    add(env, T0 - timedelta(hours=3), skill="A1-1")
    add(env, T0 - timedelta(hours=2), skill="B1-1")
    add(env, T0 - timedelta(minutes=1), status="active")
    s = st(env)
    assert s["allowed"] and s["resume"] and s["reason_code"] is None and s["day_used"] == 3
    assert st(env, "B1-4")["reason_code"] == "daily"


def test_check_raises_429_before_picking_question(env):
    """quota.check 經 attempts.start 掛點拋 429；可開時才進入選題（本測試無就緒題 → 409）。"""
    with get_engine().begin() as c:
        with pytest.raises(att.TestError) as e:
            att.start(c, env["uid"], "A1-3", quota_check=quota.check)
        assert e.value.code == 409  # 次數允許，但沒有可用題
    add(env, T0 - timedelta(hours=1), passed=False)
    with get_engine().begin() as c:
        with pytest.raises(att.TestError) as e:
            att.start(c, env["uid"], "A1-3", quota_check=quota.check)
        assert e.value.code == 429 and "24 小时" in e.value.msg


def test_api_quota_and_start_429(env, monkeypatch):
    """接口：/api/test/quota 需登錄並返回狀態；被限時 /api/test/start 返回 429 和原因；技能詳情附 quota。"""
    assert client.get("/api/test/quota", params={"skill_code": "A1-3"}).status_code == 401
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    hh = {"CF-Connecting-IP": "test-m33"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE[0]}, headers=hh).status_code == 200
    tok = client.post("/api/auth/login", json={"phone": PHONE[0], "code": sent[PHONE[1]], "device_id": "dev-m33", "agree_terms": True, "agree_xborder": True},
                      headers=hh).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    q = client.get("/api/test/quota", params={"skill_code": "A1-3"}, headers=h).json()["quota"]
    assert q["allowed"] and q["week_limit"] == 2
    for k in range(3):
        add(env, T0 - timedelta(hours=3 - k), skill="B1-1")
    r = client.post("/api/test/start", json={"skill_code": "A1-3"}, headers=h)
    assert r.status_code == 429 and "明天" in r.json()["detail"]
    q = client.get("/api/test/quota", params={"skill_code": "A1-3", "script": "hant"}, headers=h).json()["quota"]
    assert q["reason_code"] == "daily" and "明天" in q["reason"]
    d = client.get("/api/skills/A1-3", headers=h).json()
    if d["test"]["available"]:  # 有就緒真題時才附次數
        assert d["test"]["quota"]["reason_code"] == "daily"


# ---------------- M8-1 積分兌換額外測試次數（2026-12-02） ----------------
from pathpilot import points  # noqa: E402
from pathpilot.models import PointsLedger  # noqa: E402


def give(env, n):
    with get_engine().begin() as c:
        c.execute(PointsLedger.__table__.insert().values(user_id=env["uid"], delta=n, kind="review", ref="review:test-m81"))


def ex(env, skill="A1-3"):
    with get_engine().begin() as c:
        return points.exchange(c, env["uid"], skill)


def test_exchange_rules(env):
    """M8-1：次數未用完不能換；積分不足不能換；換後該技能上限 +1、其他技能不變；用完再換；扣分記流水。"""
    give(env, 45)
    with pytest.raises(points.ExchangeError) as e:
        ex(env)
    assert e.value.code == 409 and "还有可用次数" in e.value.msg
    for w in range(3):
        for k in range(2):
            add(env, T0 - timedelta(days=7 * (w + 1), hours=k))
    r = ex(env)
    assert r["balance"] == 25 and r["quota"]["allowed"] and r["quota"]["free_limit"] == 7 and r["quota"]["bought"] == 1
    with pytest.raises(points.ExchangeError):  # 換到的次數未用，不能囤
        ex(env)
    assert st(env, "B1-4")["free_limit"] == 6
    add(env, T0 - timedelta(hours=2))
    s = st(env)
    assert not s["allowed"] and s["reason_code"] == "free_used_up" and "1 次兑换次数" in s["reason"]
    assert ex(env)["balance"] == 5
    add(env, T0 - timedelta(days=1))  # 用掉第 2 次兌換
    with pytest.raises(points.ExchangeError) as e:
        ex(env)
    assert "积分不足" in e.value.msg
    with get_engine().begin() as c:
        sm = points.summary(c, env["uid"])
    assert sm["balance"] == 5 and sm["exchange_cost"] == 20
    assert [i["kind"] for i in sm["items"]].count("test_credit") == 2
    assert sm["items"][0]["skill_code"] == "A1-3" and sm["items"][0]["label"] == "兑换额外测试次数"


def test_exchange_blocked_when_active_or_unknown(env):
    """作答中不能換；不存在的技能 404。"""
    give(env, 100)
    for k in range(6):
        add(env, T0 - timedelta(days=30 + k))
    add(env, T0 - timedelta(minutes=1), status="active")
    with pytest.raises(points.ExchangeError) as e:
        ex(env)
    assert e.value.code == 409 and "作答中" in e.value.msg
    with pytest.raises(points.ExchangeError) as e:
        ex(env, "ZZ-9")
    assert e.value.code == 404


def test_api_points(env, monkeypatch):
    """接口：/api/me/points 需登錄；兌換失敗返回 409 原因。"""
    assert client.get("/api/me/points").status_code == 401
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    hh = {"CF-Connecting-IP": "test-m33"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE[0]}, headers=hh).status_code == 200
    tok = client.post("/api/auth/login", json={"phone": PHONE[0], "code": sent[PHONE[1]], "device_id": "dev-m33",
                                               "agree_terms": True, "agree_xborder": True}, headers=hh).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    give(env, 3)
    p = client.get("/api/me/points", headers=h).json()["points"]
    assert p["balance"] == 3 and p["items"][0]["label"] == "完成同行评审"
    r = client.post("/api/me/points/exchange", json={"skill_code": "A1-3"}, headers=h)
    assert r.status_code == 409
