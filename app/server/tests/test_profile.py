# 用途：M19-13 個人資料測試（2026-12-20）：表單校驗、上限、越權、已驗證的判定（公司、崗位、任職期、驗證方式）、
#       僱主開關（默認關、和身份開關互不影響、不透露審核情況）、公開分享頁、注銷。號碼沿用 test_education 的夾具。
from __future__ import annotations

import re
from datetime import timedelta
from types import SimpleNamespace as NS

from sqlalchemy import insert, select, update

from pathpilot import account, card, identity, profile
from pathpilot.db import get_engine
from pathpilot.models import EducationRecord, ProfileEntry, WorkIdentity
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
    assert client.get("/api/profile" + Q, headers=h).json() == {"work": [], "project": [], "education": [], "employer_visible": False, "max": 10}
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
