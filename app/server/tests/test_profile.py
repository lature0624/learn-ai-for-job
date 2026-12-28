# 用途：M19-13 個人資料測試（2026-12-20）：表單校驗、上限、越權、已驗證的判定（公司、崗位、任職期、驗證方式）、
#       僱主開關（默認關、和身份開關互不影響、不透露審核情況）、公開分享頁、注銷。號碼沿用 test_education 的夾具。
from __future__ import annotations

import re
from datetime import timedelta
from types import SimpleNamespace as NS

from sqlalchemy import insert, select, update

from pathpilot import account, card, identity, journey, profile
from pathpilot.db import get_engine
from pathpilot.models import EducationRecord, ProfileEntry, Question, TestAttempt, UserSkillStatus, WorkIdentity
from test_education import EDU, Q, _add, client, env  # noqa: F401  共用登錄夾具

CUR = identity.now().astimezone(identity.BJ).strftime("%Y-%m")
WORK = {"kind": "work", "name": "示例科技", "role": "设计师", "start_ym": "2020-03"}
PROJ = {"kind": "project", "name": "校园导航", "start_ym": "2021-01", "end_ym": "2021-06", "url": "https://example.com/nav"}


def _post(h, body):
    return client.post("/api/profile/entries" + Q, json=body, headers=h)


def _ok(h, body) -> dict:
    r = _post(h, body)
    assert r.status_code == 200, r.text
    return r.json()["item"]


def _ident(uid, **kw):
    t = identity.now()
    with get_engine().begin() as c:
        c.execute(insert(WorkIdentity).values(**{"user_id": uid, "method": "email", "company": "示例科技", "title": "设计师",
                                                 "detail": "@example-corp.com", "status": "verified", "verified_at": t} | kw))


def test_form_limits_ownership(env) -> None:  # noqa: F811
    h, h2 = env["h"]["u1"], env["h"]["u2"]
    assert client.get("/api/profile").status_code == 401
    d = client.get("/api/profile" + Q, headers=h).json()
    assert {k: v for k, v in d.items() if k not in ("basic", "steps", "seeking")} == {"portfolio": [], "work": [], "project": [], "education": [], "skills": [], "employer_visible": False, "max": 10}
    for base, bad, code in ((WORK, {"kind": "x"}, "bad_kind"), (WORK, {"name": "甲"}, "bad_name"), (WORK, {"role": " "}, "bad_role"),
                            (WORK, {"role": "字" * 31}, "bad_role"), (WORK, {"summary": "字" * 301}, "bad_summary"),
                            (WORK, {"start_ym": "2020-13"}, "bad_time"), (WORK, {"start_ym": "2999-01"}, "bad_time"),
                            (WORK, {"end_ym": "2020-02"}, "bad_time"), (WORK, {"end_ym": "2999-01"}, "bad_time"),
                            (WORK, {"summary": "加微信 abc12345"}, "ad"), (PROJ, {"url": "javascript:alert(1)"}, "bad_url"),
                            (PROJ, {"url": "https://a:b@example.com"}, "bad_url"), (PROJ, {"url": "http://127.0.0.1/x"}, "bad_url"),
                            (PROJ, {"url": "http://[::1"}, "bad_url")):
        r = _post(h, base | bad)
        assert r.status_code == 400 and r.json()["detail"]["code"] == code, (bad, r.text)
    w, p = _ok(h, WORK | {"url": "https://example.com"}), _ok(h, PROJ)
    assert w["url"] == "" and w["status_name"] == "本人填写" and p["url"] == PROJ["url"] and p["role"] == ""
    u = f"/api/profile/entries/{w['id']}"
    assert client.put(u + Q, json=WORK, headers=h2).status_code == 404 and client.delete(u + Q, headers=h2).status_code == 404
    assert client.put(u + Q, json=PROJ, headers=h).status_code == 404  # 類型不能改
    assert client.put(u + Q, json=WORK | {"role": "主管"}, headers=h).json()["item"]["role"] == "主管"
    old = _ok(h, WORK | {"start_ym": "2010-01", "end_ym": "2015-01"})
    assert [x["id"] for x in client.get("/api/profile" + Q, headers=h).json()["work"]] == [w["id"], old["id"]]  # 在職的在前
    for _ in range(8):
        _ok(h, WORK)
    assert _post(h, WORK).json()["detail"]["code"] == "too_many"
    assert client.delete(u + Q, headers=h).json() == {"ok": True}
    _ok(h, WORK)


def test_proof_rule() -> None:
    t = identity.now()
    e = lambda **k: NS(**({"kind": "work", "name": "示例科技", "role": "设计师", "start_ym": "2020-03", "end_ym": ""} | k))  # noqa: E731
    w = lambda **k: NS(**({"method": "email", "status": "verified", "company": "示例科技", "title": "设计师", "verified_at": t} | k))  # noqa: E731
    assert profile.proof_of(e(), [w()]) == "公司邮箱" and profile.proof_of(e(name="示例 科技"), [w()]) == "公司邮箱"
    assert profile.proof_of(e(), [w(method="social")]) == "社保/强积金"
    for ent, idt in ((e(), w(company="另一公司")), (e(), w(title="总监")), (e(), w(method="portfolio")), (e(), w(status="pending")),
                     (e(), w(verified_at=None)), (e(end_ym="2021-01"), w()), (e(kind="project"), w()),
                     (e(start_ym=CUR), w(verified_at=t - timedelta(days=62)))):
        assert profile.proof_of(ent, [idt]) == "", (ent, idt)


def test_employer_switch_and_delete(env) -> None:  # noqa: F811
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    _ident(uid)
    w = _ok(h, WORK)
    assert w["status"] == "verified" and w["method_name"] == "公司邮箱"
    _ok(h, PROJ)
    eid = _add(h)
    with get_engine().begin() as c:
        c.execute(update(EducationRecord).where(EducationRecord.id == eid).values(status="rejected", note="看不清"))
        assert profile.for_employer(c, uid) is None  # 默認關
    # 只打開身份開關，不會帶出本人填寫的內容
    client.put("/api/me/badges" + Q, json={"employer_visible": True}, headers=h)
    with get_engine().connect() as c:
        assert card.employer_view(c, uid)["profile"] is None
    r = client.put("/api/profile/visibility" + Q, json={"employer_visible": True}, headers=h)
    assert r.json() == {"employer_visible": True}
    assert client.get("/api/me/card" + Q, headers=h).json()["profile_employer_visible"] is True
    assert client.get("/api/me/badges" + Q, headers=h).json()["employer_visible"] is True  # 互不覆蓋
    token = re.search(r"[?&]t=([\w-]+)", client.post("/api/me/card/share" + Q, json={"days": 7}, headers=h).text).group(1)
    r = client.get(f"/api/card/share/{token}" + Q)
    assert r.status_code == 200, r.text
    d = r.json()["profile"]
    assert (d["work"][0]["status_name"], d["project"][0]["status_name"]) == ("已验证", "本人填写") and "id" not in d["work"][0]
    edu = d["education"][0]
    assert edu["school"] == EDU["school"] and edu["status_name"] == "本人填写" and "看不清" not in r.text and "note" not in edu
    # 刪掉工作身份，標記跟著變
    wid = client.get("/api/identity" + Q, headers=h).json()["items"][0]["id"]
    client.delete(f"/api/identity/{wid}" + Q, headers=h)
    assert client.get("/api/profile" + Q, headers=h).json()["work"][0]["status"] == "self"
    with get_engine().begin() as c:
        assert account.delete_account(c, uid, env["root"])["profile_entries"] == 2
        assert not c.execute(select(ProfileEntry.id).where(ProfileEntry.user_id == uid)).first()


def test_portfolio(env) -> None:  # noqa: F811
    """M20 作品：鏈接必填、不問時間；技能要存在；默認不公開，打開開關後分享頁才有，標「本人填写」；本人過過題的技能可選。"""
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    work = {"kind": "portfolio", "name": "门店海报", "url": "https://example.com/p", "summary": "我定的版式", "skill_code": "A0-2"}
    for bad, code in (({"url": ""}, "bad_url"), ({"url": "javascript:alert(1)"}, "bad_url"), ({"name": "字"}, "bad_name"), ({"skill_code": "Z9-9"}, "bad_skill"), ({"summary": "加微信 abc12345"}, "ad")):
        r = _post(h, work | bad)
        assert r.status_code == 400 and r.json()["detail"]["code"] == code, (bad, r.text)
    x = _ok(h, work)
    assert (x["url"], x["start_ym"], x["status_name"]) == (work["url"], CUR, "本人填写") and x["skill_name"]
    with get_engine().begin() as c:
        c.execute(update(ProfileEntry).where(ProfileEntry.id == x["id"]).values(start_ym="2026-01", end_ym="2026-01"))
        c.execute(insert(UserSkillStatus).values(user_id=uid, skill_code="A0-2", stage="passed_1", passed_count=1))
    r = client.put(f"/api/profile/entries/{x['id']}" + Q, json=work | {"name": "新海报", "skill_code": ""}, headers=h).json()["item"]
    assert (r["name"], r["start_ym"], r["skill_name"]) == ("新海报", "2026-01", "")      # 修改不動添加的月份
    assert client.put(f"/api/profile/entries/{x['id']}" + Q, json=work, headers=env["h"]["u2"]).status_code == 404
    assert [s["code"] for s in client.get("/api/profile" + Q, headers=h).json()["skills"]] == ["A0-2"]
    with get_engine().connect() as c:
        assert profile.for_employer(c, uid) is None
    client.put("/api/profile/visibility" + Q, json={"employer_visible": True}, headers=h)
    with get_engine().connect() as c:
        d = profile.for_employer(c, uid)["portfolio"]
    assert [(p["name"], p["status"]) for p in d] == [("新海报", "self")] and "id" not in d[0]


def test_compare(env) -> None:  # noqa: F811
    """M20 和上次比：同技能同題型、已交卷的上一次；放棄、超時、沒有上一次時不比。"""
    uid = env["uid"]["u1"]
    ck = lambda *v: {"score": round(100 * sum(v) / len(v)), "checks": [{"name": n, "ok": bool(x)} for n, x in zip("甲乙丙丁", v)]}  # noqa: E731
    with get_engine().connect() as c:
        qid, code, kind = c.execute(select(Question.id, Question.skill_code, Question.kind).where(Question.qtype == "mcp_task").limit(1)).one()
        t = identity.now()

        def go(res, status="submitted", qtype="mcp_task"):
            i = c.execute(insert(TestAttempt).values(user_id=uid, skill_code=code, question_id=qid, kind=kind, qtype=qtype, status=status, started_at=t, deadline_at=t, time_limit_sec=60, result=res).returning(TestAttempt.id)).scalar_one()
            return journey.compare(c, {"id": i, "status": status, "skill_code": code, "qtype": qtype}, uid)
        assert go(ck(1, 0, 0, 1)) is None
        assert go({"right": 3, "total": 5, "score": .6}, qtype="choice") is None
        assert go(ck(1, 1, 0, 1)) == {"before": 50, "now": 75, "fixed": ["乙"]}
        assert go({"right": 4, "total": 5, "score": .8}, qtype="choice") == {"before": 60, "now": 80, "fixed": []}
        assert go(None, status="expired") is None and go(ck(1, 1, 1, 0)) == {"before": 75, "now": 75, "fixed": ["丙"]}
        assert go({"score": 0, "checks": []}) is None and go(ck(1, 1, 1, 1)) is None
        c.rollback()
