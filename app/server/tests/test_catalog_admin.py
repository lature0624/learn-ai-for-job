# 用途：M9-6 後台技能樹與題庫測試（2026-12-02）：技能／模板修改留版本（首次補存 v1）、校驗、無改動 400、須原因、
#       恢復版本、評分表條數在有待評審作品時 409、種子不覆蓋後台改過的代碼、各題通過率口徑、停用模板不再抽題、只許本機、操作日誌。
#       用真實 PostgreSQL；建臨時技能 TST-m96（掛 A0 層）、模板 TST-m96-tpl、題目、測試用戶 1990000096x，結束時清理。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from pathpilot import admin_auth, catalog_admin, main, qbank, skill_seed
from pathpilot.db import get_engine
from pathpilot.models import (AdminAuditLog, AdminUser, CatalogVersion, Question, QuestionTemplate, Skill,
                              TestAttempt, User)

client = TestClient(main.app)
SK, TPL = "TST-m96", "TST-m96-tpl"
ADMIN, PW = "t_m96admin", "Testpass1234"
IPH = {"CF-Connecting-IP": "test-m96"}
PHONE = "19900000961"


def _cleanup():
    with Session(get_engine()) as s:
        uid = s.execute(select(User.id).where(User.phone == PHONE)).scalar()
        if uid:
            s.execute(delete(TestAttempt).where(TestAttempt.user_id == uid))
            s.execute(delete(User).where(User.id == uid))
        s.execute(delete(TestAttempt).where(TestAttempt.skill_code == SK))
        s.execute(delete(Question).where(Question.skill_code == SK))
        s.execute(delete(QuestionTemplate).where(QuestionTemplate.code == TPL))
        s.execute(delete(Skill).where(Skill.code == SK))
        s.execute(delete(CatalogVersion).where(CatalogVersion.code.in_((SK, TPL))))
        s.execute(delete(AdminUser).where(AdminUser.username.startswith("t_m96")))
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.startswith("admin:t_m96")))
        s.commit()


@pytest.fixture()
def env():
    _cleanup()
    with get_engine().begin() as c:
        c.execute(Skill.__table__.insert().values(
            code=SK, route="A", tier="A0", sort=96, name="m96 技能", status="open", jd_basis="m96", match_keywords=["m96kw"],
            verify_methods=["作品"], verify_combo=[{"kind": "work", "count": 1}], rubric=["條一", "條二"],
            evidence=[], learn_topics=[], prereqs=[]))
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code=SK, kind="work", qtype="work_brief", title="m96 模板", time_limit_sec=600,
            variables={"行業": ["甲", "乙"]}, gen_instructions="m96 出題要求十個字以上", needs_media=False, active=True))
        qids = [c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code=SK, kind="work", qtype="work_brief", variables={"行業": v}, combo_key=f"m96{v}",
            content={}, status="approved").returning(Question.id)).scalar_one() for v in ("甲", "乙")]
        uid = c.execute(User.__table__.insert().values(phone=PHONE).returning(User.id)).scalar_one()
        admin_auth.create_user(c, ADMIN, PW)
    r = client.post("/api/admin/login", json={"username": ADMIN, "password": PW}, headers=IPH)
    assert r.status_code == 200, r.text
    yield {"adm": {"X-Admin-Session": r.json()["token"]}, "qids": qids, "uid": uid}
    _cleanup()


def _attempt(c, uid, qid, status, passed, result=None):
    c.execute(text("INSERT INTO test_attempts (user_id, question_id, skill_code, kind, qtype, status, time_limit_sec, "
                   "started_at, deadline_at, answers, result, passed) VALUES (:u, :q, :s, 'work', 'work_brief', :st, 600, now(), "
                   "now() + interval '10 min', '{}'::jsonb, CAST(:r AS JSONB), :p)"),
              {"u": uid, "q": qid, "s": SK, "st": status, "r": __import__("json").dumps(result or {}), "p": passed})


def test_skill_edit_versions_restore(env):
    h = env["adm"]
    r = client.put(f"/api/admin/catalog/skills/{SK}", json={"fields": {"name": "m96 新名"}, "reason": "x"}, headers=h)
    assert r.status_code == 400  # 原因太短
    r = client.put(f"/api/admin/catalog/skills/{SK}", json={"fields": {"name": "m96 新名", "rubric": ["條一改", "條二"]},
                                                            "reason": "改措辭"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["version_no"] == 2 and set(r.json()["changed"]) == {"name", "rubric"}
    d = client.get(f"/api/admin/catalog/skills/{SK}", headers=h).json()
    assert d["editable"]["name"] == "m96 新名" and d["readonly"]["verify_combo"] == [{"kind": "work", "count": 1}]
    vs = d["versions"]
    assert [v["version_no"] for v in vs] == [2, 1] and vs[1]["snapshot"]["name"] == "m96 技能"
    # 無改動
    r = client.put(f"/api/admin/catalog/skills/{SK}", json={"fields": {"name": "m96 新名"}, "reason": "再改"}, headers=h)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "no_change"
    # 不可改欄位、取值錯誤
    for f in ({"verify_combo": []}, {"status": "closed"}, {"rubric": []}, {"rubric": ["a", "a"]}):
        assert client.put(f"/api/admin/catalog/skills/{SK}", json={"fields": f, "reason": "測試"}, headers=h).status_code == 400
    # 恢復 v1
    r = client.post(f"/api/admin/catalog/versions/{vs[1]['id']}/restore", json={"reason": "改回原樣"}, headers=h)
    assert r.status_code == 200 and r.json()["version_no"] == 3
    with get_engine().connect() as c:
        assert c.execute(select(Skill.name, Skill.rubric).where(Skill.code == SK)).one() == ("m96 技能", ["條一", "條二"])
        acts = set(c.execute(select(AdminAuditLog.action).where(AdminAuditLog.actor == f"admin:{ADMIN}")).scalars())
    assert {"catalog.skill.edit", "catalog.skill.restore"} <= acts
    assert client.post("/api/admin/catalog/versions/999999999/restore", json={"reason": "不存在"}, headers=h).status_code == 404
    assert client.get("/api/admin/catalog/skills/NOPE", headers=h).status_code == 404


def test_rubric_count_blocked_by_pending_review(env):
    h = env["adm"]
    with get_engine().begin() as c:
        _attempt(c, env["uid"], env["qids"][0], "submitted", None, {"pending_review": True})
    r = client.put(f"/api/admin/catalog/skills/{SK}", json={"fields": {"rubric": ["條一", "條二", "條三"]},
                                                            "reason": "加一條"}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "pending_reviews"
    # 條數不變可改
    r = client.put(f"/api/admin/catalog/skills/{SK}", json={"fields": {"rubric": ["條一甲", "條二"]}, "reason": "改措辭"},
                   headers=h)
    assert r.status_code == 200


def test_template_edit_and_inactive(env):
    h = env["adm"]
    bad = [{"time_limit_sec": 5}, {"time_limit_sec": True}, {"variables": {}}, {"variables": {"行業": []}},
           {"active": "no"}, {"gen_instructions": "短"}, {"kind": "micro"}]
    for f in bad:
        assert client.put(f"/api/admin/catalog/templates/{TPL}", json={"fields": f, "reason": "測試"}, headers=h).status_code == 400
    r = client.put(f"/api/admin/catalog/templates/{TPL}", json={
        "fields": {"time_limit_sec": 900, "variables": {"行業": ["甲", "乙", "丙"]}, "active": False}, "reason": "延長並停用"},
        headers=h)
    assert r.status_code == 200, r.text
    d = client.get(f"/api/admin/catalog/templates/{TPL}", headers=h).json()
    assert d["editable"]["active"] is False and d["editable"]["time_limit_sec"] == 900 and len(d["versions"]) == 2
    with get_engine().connect() as c:
        stats = {t["code"]: t for t in qbank.template_stats(c)}
    assert stats[TPL]["combos_total"] == 3 and stats[TPL]["active"] is False


def test_seed_keeps_admin_edits(env):
    h = env["adm"]
    real = skill_seed.SKILLS[0]["code"]
    with get_engine().begin() as c:
        orig = c.execute(select(Skill.name).where(Skill.code == real)).scalar_one()
        # 模擬「後台改過」：為真實技能寫一條版本記錄（不改內容），種子重跑時應跳過它
        c.execute(CatalogVersion.__table__.insert().values(kind="skill", code=real, version_no=1, snapshot={}, changed=[],
                                                           reason="m96 測試", created_by="admin:t_m96admin"))
        c.execute(Skill.__table__.update().where(Skill.code == real).values(name="m96 臨時名"))
        out = skill_seed.seed(c)
        assert real in out["kept_admin_edits"]
        assert c.execute(select(Skill.name).where(Skill.code == real)).scalar_one() == "m96 臨時名"
        # 撤銷：刪版本、恢復名稱，再跑種子應覆蓋回種子值
        c.execute(delete(CatalogVersion).where(CatalogVersion.code == real, CatalogVersion.reason == "m96 測試"))
        skill_seed.seed(c)
        assert c.execute(select(Skill.name).where(Skill.code == real)).scalar_one() == orig


def test_pass_rates(env):
    h = env["adm"]
    q1, q2 = env["qids"]
    with get_engine().begin() as c:
        _attempt(c, env["uid"], q1, "submitted", True)
        _attempt(c, env["uid"], q1, "expired", False)
        _attempt(c, env["uid"], q1, "submitted", None, {"pending_review": True})
        _attempt(c, env["uid"], q1, "active", None)  # 作答中不計
    d = client.get(f"/api/admin/catalog/passrates?skill={SK}", headers=h).json()
    by = {x["id"]: x for x in d["items"]}
    assert by[q1]["done"] == 3 and by[q1]["passed"] == 1 and by[q1]["failed"] == 1 and by[q1]["pending"] == 1
    assert by[q1]["pass_rate"] == 0.5 and by[q2]["done"] == 0 and by[q2]["pass_rate"] is None
    assert d["items"][0]["id"] == q1
    s = {x["code"]: x for x in client.get("/api/admin/catalog/skills", headers=h).json()["items"]}
    assert s[SK]["attempts"]["done"] == 3 and s[SK]["approved"] == 2 and s[SK]["templates"] == 1 and s[SK]["rubric_n"] == 2


def test_local_only_and_auth(env):
    assert client.get("/api/admin/catalog/skills").status_code in (401, 403)
    r = client.get("/api/admin/catalog/skills",
                   headers=env["adm"] | {"X-Forwarded-For": "8.8.8.8", "CF-Connecting-IP": "8.8.8.8"})
    assert r.status_code in (401, 403)
    assert catalog_admin.REASON_MIN == 2
