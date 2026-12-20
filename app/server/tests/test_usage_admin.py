# 用途：M9-4 後台用量與費用測試（2026-12-02）：按技能歸屬（答題 a…／題目 q…／題庫模板代碼／不歸屬）、按模型含失敗、
#       按用戶（掩碼、本月生成已用）、單用戶明細、暫停／恢復須原因、重複 409、不存在 404、暫停中的用戶列在後面、
#       操作日誌記後台帳號、只許本機。用真實 PostgreSQL；號碼 +86 199 0009 401x、模板 TEST-m94-*、後台帳號 t_m94*，結束時清理。
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import admin_auth, main, usage_admin
from pathpilot import attempts as att
from pathpilot.db import get_engine
from pathpilot.models import (AdminAuditLog, AdminUser, GenUsage, Question, QuestionTemplate, TestAttempt,
                              TestGeneration, User)

client = TestClient(main.app)
PHONES = ["+8619900094011", "+8619900094012"]
TPL = "TEST-m94-tpl"
ADMIN, PW = "t_m94admin", "Testpass1234"
IPH = {"CF-Connecting-IP": "test-m94"}


def _cleanup():
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_(PHONES))).scalars())
        s.execute(delete(GenUsage).where(GenUsage.user_id.in_(ids) | GenUsage.ref.like("TEST-m94%")))
        s.execute(delete(TestAttempt).where(TestAttempt.user_id.in_(ids)))
        s.execute(delete(User).where(User.phone.in_(PHONES)))
        qids = select(Question.id).where(Question.template_code == TPL)
        s.execute(delete(GenUsage).where(GenUsage.ref.like("q%") & GenUsage.task_id.like("m94%")))
        s.execute(delete(Question).where(Question.id.in_(qids)))
        s.execute(delete(QuestionTemplate).where(QuestionTemplate.code == TPL))
        s.execute(delete(AdminUser).where(AdminUser.username.startswith("t_m94")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.startswith("admin:t_m94")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.ip.startswith("test-m94")))
        s.commit()


@pytest.fixture()
def env():
    """2 個用戶、1 道 A1-3 題、u1 一次 A1-1 答題；用量賬：答題生成、題目出圖、模板出題、社群預審（不歸屬）。"""
    _cleanup()
    t = att.now()
    with get_engine().begin() as c:
        u1, u2 = (c.execute(User.__table__.insert().values(phone=p).returning(User.id)).scalar_one() for p in PHONES)
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code="B1-4", kind="micro", qtype="find_error", title="t", time_limit_sec=600,
            variables={}, gen_instructions="t", needs_media=False, active=True))
        qid = c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code="A1-3", kind="micro", qtype="find_error", variables={}, combo_key="m94",
            content={}, status="draft", media_status="none", gen_model="fake").returning(Question.id)).scalar_one()
        aid = c.execute(TestAttempt.__table__.insert().values(
            user_id=u1, question_id=qid, skill_code="A1-1", kind="work", qtype="work", status="active",
            time_limit_sec=600, started_at=t, deadline_at=t + timedelta(seconds=600), n_items=0, current_item=1,
            answers={}).returning(TestAttempt.id)).scalar_one()
        rows = [
            dict(kind="image", model="m94-img", purpose="test", ref=f"a{aid}#g1", user_id=u1, units=1, est_cost_cny=0.25, ok=True),
            dict(kind="image", model="m94-img", purpose="test", ref=f"a{aid}#g2", user_id=u1, units=0, est_cost_cny=0, ok=False),
            dict(kind="video", model="m94-vid", purpose="test", ref=f"a{aid}#g3", user_id=u1, units=1, est_cost_cny=1.5, ok=True),
            dict(kind="llm", model="m94-llm", purpose="score", ref=f"a{aid}", user_id=u1, units=1, tokens=900, est_cost_cny=0.01, ok=True),
            dict(kind="image", model="m94-img", purpose="qbank", ref=f"q{qid}#1", units=1, est_cost_cny=0.25, ok=True, task_id="m94"),
            dict(kind="llm", model="m94-llm", purpose="qbank", ref=TPL, units=1, tokens=500, est_cost_cny=0.002, ok=True),
            dict(kind="llm", model="m94-llm", purpose="community", ref="p0#mod", user_id=u2, units=1, est_cost_cny=0.003, ok=True),
        ]
        for r in rows:
            c.execute(GenUsage.__table__.insert().values(**r))
        c.execute(TestGeneration.__table__.insert().values(attempt_id=aid, user_id=u1, kind="image", prompt="p", status="done"))
        admin_auth.create_user(c, ADMIN, PW)
    r = client.post("/api/admin/login", json={"username": ADMIN, "password": PW}, headers=IPH)
    assert r.status_code == 200, r.text
    yield {"u1": u1, "u2": u2, "qid": qid, "aid": aid, "adm": {"X-Admin-Session": r.json()["token"]}}
    _cleanup()


def test_by_skill_model_user(env):
    with get_engine().connect() as c:
        sk = {x["skill"]: x for x in usage_admin.by_skill(c, 1)}
        assert sk["A1-1"]["calls"] >= 4 and sk["A1-1"]["est_cny"] >= 1.76 and sk["A1-1"]["name"]
        assert sk["A1-3"]["est_cny"] >= 0.25  # 題目出圖按題目技能
        assert "B1-4" in sk  # 模板出題按模板技能
        assert usage_admin.NO_SKILL in sk and sk[usage_admin.NO_SKILL]["name"] == "不归属技能"
        md = {x["model"]: x for x in usage_admin.by_model(c, 1)}
        assert md["m94-img"]["calls"] == 3 and md["m94-img"]["failed"] == 1 and md["m94-img"]["est_cny"] == 0.5
        us = {x["user_id"]: x for x in usage_admin.by_user(c, 1)}
        assert us[env["u1"]]["est_cny"] == 1.76 and us[env["u1"]]["phone_masked"] == "199****4011"
        assert us[env["u1"]]["month_gen"] == {"image": 1, "video": 0} and us[env["u1"]]["month_limit"]["image"] == 40
        assert us[env["u1"]]["gen_paused"] is False
        d = usage_admin.user_detail(c, env["u1"], 1)
        assert d["est_cny"] == 1.76 and len(d["recent"]) == 4 and "phone" not in d
        with pytest.raises(usage_admin.UsageAdminError) as e:
            usage_admin.user_detail(c, 10**15)
        assert e.value.status == 404


def test_api_pause_resume(env):
    adm, u1, u2 = env["adm"], env["u1"], env["u2"]
    assert client.get("/api/admin/usage").status_code == 403  # 未登錄＝公網判斷（無本機頭）或 401
    r = client.get("/api/admin/usage?days=1", headers=adm)
    assert r.status_code == 200 and {"budget", "by_skill", "by_model", "by_user", "by_purpose_model"} <= set(r.json())
    assert client.get("/api/admin/usage", headers={**adm, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
    p = f"/api/admin/usage/users/{u2}"
    assert client.post(p + "/pause", json={"reason": " "}, headers=adm).status_code == 400
    assert client.post(p + "/resume", json={"reason": "恢復"}, headers=adm).status_code == 409
    assert client.post(p + "/pause", json={"reason": "異常刷量"}, headers=adm).json()["ok"]
    assert client.post(p + "/pause", json={"reason": "異常刷量"}, headers=adm).status_code == 409
    d = client.get(p + "?days=1", headers=adm).json()
    assert d["gen_paused"] and d["gen_pause_reason"] == "異常刷量"
    assert client.get(f"/api/admin/users/{u2}", headers=adm).json()["gen_paused"] is True
    assert client.post("/api/admin/usage/users/999999999999/pause", json={"reason": "xx"}, headers=adm).status_code == 404
    with get_engine().connect() as c:  # 暫停中且費用不在前列也會列出
        assert any(x["user_id"] == u2 and x["gen_paused"] for x in usage_admin.by_user(c, 1))
        logs = c.execute(select(AdminAuditLog.actor, AdminAuditLog.action).where(AdminAuditLog.target == f"user:{u2}")).all()
    assert (f"admin:{ADMIN}", "usage.user_pause") in logs
    assert client.post(p + "/resume", json={"reason": "已核實"}, headers=adm).json()["ok"]
    assert client.get(p, headers=adm).json()["gen_paused"] is False
    with get_engine().begin() as c:
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.target.in_([f"user:{u1}", f"user:{u2}"])))
