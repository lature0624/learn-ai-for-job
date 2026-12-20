# 用途：M19-12 教育背景測試（2026-12-20）：學校郵箱判斷、表單校驗、郵箱驗證（與工作身份的碼不通用、次數合併）、改動後作廢、
#       證明上傳→後台確認（可改學校專業）／不通過／撤回／超時、刪圖、身份展示和僱主開關、越權、刪除和注銷。
#       號碼 +86 199 0000 96xx，結束時清理；不真實發信，媒體寫臨時目錄。
from __future__ import annotations

import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import account, auth, badges, education, identity, identity_proofs, main, mediagen
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import EducationRecord, IdentityEmailCode, IdentityProof, SmsCode, User, WorkIdentity
from test_identity_proofs import png  # noqa: F401  共用測試圖片

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000960{i}", f"+861990000960{i}") for i in (1, 2)}
Q = "?script=hans"
ADM = {"X-Admin-Token": "test-admin-token-m19", "X-Admin-Name": "pytest-m19"}
Y = identity.now().astimezone(identity.BJ).year
EDU = {"school": "示例大学", "major": "视觉传达", "degree": "bachelor", "studying": True, "start_year": Y - 1, "end_year": Y + 3}
MAIL = "stu@mail.example.edu.cn"


def _cleanup():
    with Session(get_engine()) as s:
        phones = [e for _, e in PHONES.values()]
        s.execute(delete(SmsCode).where((SmsCode.phone.in_(phones)) | (SmsCode.ip == "test-m1912")))
        s.execute(delete(User).where(User.phone.in_(phones)))
        s.commit()


@pytest.fixture()
def env(monkeypatch, tmp_path):
    _cleanup()
    monkeypatch.setattr(mediagen, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(ADM["X-Admin-Token"]))
    sent, mails, h, uid = {}, [], {}, {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    monkeypatch.setattr(identity, "mail_open", lambda: True)
    monkeypatch.setattr(identity, "send_mail", lambda to, subj, body: mails.append((to, subj, body)))
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m1912"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m1912-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key], uid[key] = {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["user"]["id"]
    yield {"h": h, "uid": uid, "mails": mails, "root": tmp_path}
    _cleanup()


def _add(h, **kw) -> int:
    r = client.post("/api/education" + Q, json=EDU | kw, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["item"]["id"]


def _item(h, eid) -> dict:
    return next(x for x in client.get("/api/education" + Q, headers=h).json()["items"] if x["id"] == eid)


def _code(env) -> str:
    return re.search(r"验证码是 (\d{6})", env["mails"][-1][2]).group(1)


def _later(uid):
    with get_engine().begin() as c:
        c.execute(update(IdentityEmailCode).where(IdentityEmailCode.user_id == uid)
                  .values(created_at=IdentityEmailCode.created_at - timedelta(minutes=2)))


def _proof(h, eid, png, kind="chsi") -> int:  # noqa: F811
    r = client.post(f"/api/education/{eid}/proof/files" + Q, files={"file": ("a.png", png)}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/education/{eid}/proof/submit" + Q, json={"kind": kind, "masked": True}, headers=h)
    assert r.status_code == 200 and r.json()["item"]["status"] == "pending", r.text
    with get_engine().connect() as c:
        return c.execute(select(IdentityProof.id).where(IdentityProof.edu_id == eid, IdentityProof.stage == "submitted")).scalar_one()


def test_school_domain() -> None:
    for d in ("pku.edu.cn", "stu.pku.edu.cn", "mit.edu", "cuhk.edu.hk", "ox.ac.uk", "u-tokyo.ac.jp"):
        assert education.is_school_domain(d), d
    for d in ("edu.cn", "ac.uk", "edu", "qq.com", "tencent.com", "fakeedu.cn", "x.edu.kg", "edu.com", "x.edu.com", ""):
        assert not education.is_school_domain(d), d


def test_form_and_ownership(env) -> None:
    h, h2 = env["h"]["u1"], env["h"]["u2"]
    assert client.get("/api/education").status_code == 401
    for bad, code in (({"school": "甲"}, "bad_school"), ({"major": " "}, "bad_major"), ({"degree": "x"}, "bad_degree"),
                      ({"start_year": Y + 1}, "bad_year"), ({"end_year": Y - 2}, "bad_year"), ({"end_year": Y + 11}, "bad_year"),
                      ({"start_year": Y - 5, "end_year": Y - 1}, "bad_year"), ({"studying": False}, "bad_year"),
                      ({"major": "加微信 abc12345"}, "ad")):
        r = client.post("/api/education" + Q, json=EDU | bad, headers=h)
        assert r.status_code == 400 and r.json()["detail"]["code"] == code, (bad, r.text)
    eid = _add(h)
    x = _item(h, eid)
    assert x["status"] == "self" and x["status_name"] == "本人填写" and x["label"] == "" and x["draft"] is None
    u = f"/api/education/{eid}"
    assert client.put(u + Q, json=EDU, headers=h2).status_code == 404
    assert client.delete(u + Q, headers=h2).status_code == 404
    assert client.post(u + "/email/send" + Q, json={"email": MAIL}, headers=h2).status_code == 404
    assert client.post(u + "/proof/submit" + Q, json={"kind": "chsi", "masked": True}, headers=h2).status_code == 404
    for _ in range(4):
        _add(h)
    assert client.post("/api/education" + Q, json=EDU, headers=h).json()["detail"]["code"] == "too_many"


def test_email_flow(env) -> None:
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    eid = _add(h)
    u = f"/api/education/{eid}/email/"
    assert client.post(u + "send" + Q, json={"email": "a@qq.com"}, headers=h).json()["detail"]["code"] == "not_school"
    r = client.post(u + "send" + Q, json={"email": MAIL}, headers=h)
    assert r.status_code == 200 and r.json()["domain"] == "mail.example.edu.cn" and "教育背景" in env["mails"][-1][1]
    code = _code(env)
    # 這個碼不能拿去當工作身份
    assert client.post("/api/identity/email/verify" + Q, json={"email": MAIL, "code": code}, headers=h).json()["detail"]["code"] == "no_code"
    # 發碼間隔和工作身份合併計算
    w = {"email": "a@example-corp.com", "company": "示例科技", "title": "设计师"}
    assert client.post("/api/identity/email/send" + Q, json=w, headers=h).status_code == 429
    bad = "000000" if code != "000000" else "111111"
    assert client.post(u + "verify" + Q, json={"email": MAIL, "code": bad}, headers=h).json()["detail"]["code"] == "bad_code"
    with get_engine().connect() as c:
        assert c.execute(select(IdentityEmailCode.attempts).where(IdentityEmailCode.user_id == uid)).scalar_one() == 1
    # 再發公司郵箱的碼，不會把學校的碼作廢；公司的碼也不能驗證教育背景
    _later(uid)
    assert client.post("/api/identity/email/send" + Q, json=w, headers=h).status_code == 200
    assert client.post(u + "verify" + Q, json={"email": w["email"], "code": _code(env)}, headers=h).json()["detail"]["code"] == "no_code"
    r = client.post(u + "verify" + Q, json={"email": MAIL, "code": code}, headers=h)
    assert r.status_code == 200, r.text
    lab = r.json()["item"]["label"]
    assert lab.startswith("已验证：示例大学 · 视觉传达 · 学校邮箱 @mail.example.edu.cn · ") and "stu@" not in lab
    with get_engine().connect() as c:
        assert not c.execute(select(WorkIdentity.id).where(WorkIdentity.user_id == uid)).first()  # 不算工作身份
        assert lab in badges.mine(c, uid)["labels"]
        assert badges.for_employer(c, uid) is None  # 默認不給僱主看
    assert client.put("/api/me/badges" + Q, json={"employer_visible": True}, headers=h).status_code == 200
    with get_engine().connect() as c:
        assert badges.for_employer(c, uid)["labels"] == [lab]
    assert client.post(u + "send" + Q, json={"email": MAIL}, headers=h).json()["detail"]["code"] == "verified"
    # 改年份、在讀狀態不影響；改專業要重驗
    r = client.put(f"/api/education/{eid}" + Q, json=EDU | {"end_year": Y + 4}, headers=h)
    assert r.json()["item"]["status"] == "verified"
    r = client.put(f"/api/education/{eid}" + Q, json=EDU | {"major": "工业设计"}, headers=h)
    assert r.json()["item"]["status"] == "self" and r.json()["item"]["label"] == ""
    with get_engine().connect() as c:
        assert badges.for_employer(c, uid) is None


def test_delete_keeps_send_limit(env) -> None:
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    for i in range(identity.USER_DAILY_MAX):
        eid = _add(h)
        assert client.post(f"/api/education/{eid}/email/send" + Q, json={"email": f"s{i}@x.edu"}, headers=h).status_code == 200
        assert client.delete(f"/api/education/{eid}" + Q, headers=h).status_code == 200
        _later(uid)
    eid = _add(h)
    r = client.post(f"/api/education/{eid}/email/send" + Q, json={"email": "s9@x.edu"}, headers=h)
    assert r.json()["detail"]["code"] == "daily_limit"
    with get_engine().connect() as c:
        gone = c.execute(select(EducationRecord.school, EducationRecord.major).where(
            EducationRecord.user_id == uid, EducationRecord.status == "removed")).all()
        assert len(gone) == 5 and set(gone) == {("", "")}
        assert set(c.execute(select(IdentityEmailCode.company).where(IdentityEmailCode.user_id == uid)).scalars()) == {""}


def test_proof_approve_and_reject(env, png) -> None:  # noqa: F811
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    eid = _add(h)
    u = f"/api/education/{eid}/proof"
    assert client.post(u + "/submit" + Q, json={"kind": "chsi", "masked": True}, headers=h).json()["detail"]["code"] == "no_files"
    r = client.post(u + "/files" + Q, files={"file": ("a.png", png)}, headers=h)
    assert client.get(r.json()["draft"]["files"][0]["url"]).status_code == 200
    assert client.get("/api/identity" + Q, headers=h).json()["proof"]["draft"] is None  # 不混進工作身份的草稿
    for body, code in (({"kind": "cn_social", "masked": True}, "bad_kind"), ({"kind": "chsi", "masked": False}, "not_masked")):
        assert client.post(u + "/submit" + Q, json=body, headers=h).json()["detail"]["code"] == code
    assert client.delete(u + "/files/0" + Q, headers=h).json()["draft"]["files"] == []
    pid = _proof(h, eid, png)
    with get_engine().connect() as c:
        assert pid not in identity_proofs.pending_ids(c, 1000)  # 不送 AI
    assert client.put(f"/api/education/{eid}" + Q, json=EDU, headers=h).json()["detail"]["code"] == "pending"
    e2 = _add(h, school="另一大学")
    assert client.post(f"/api/education/{e2}/proof/files" + Q, files={"file": ("a.png", png)}, headers=h).json()["detail"]["code"] == "pending"
    d = client.get(f"/api/admin/identity-proofs/{pid}", headers=ADM).json()
    assert d["edu"] is True and d["kind_name"] == "学信网在线验证报告" and d["company"] == "示例大学" and d["title"] == "视觉传达"
    r = client.post(f"/api/admin/identity-proofs/{pid}", json={"action": "reject", "note": "看不到学校名称"}, headers=ADM)
    assert r.status_code == 200, r.text
    x = _item(h, eid)
    assert x["status"] == "rejected" and x["note"] == "看不到学校名称"
    assert not list((env["root"] / "identity").rglob("*.jpg"))
    pid = _proof(h, eid, png, "student_card")
    r = client.post(f"/api/admin/identity-proofs/{pid}", json={"action": "approve", "company": "示例理工大学", "title": "数字媒体"}, headers=ADM)
    assert r.status_code == 200, r.text
    x = _item(h, eid)
    assert x["status"] == "verified" and x["label"].startswith("已验证：示例理工大学 · 数字媒体 · 学历证明 · ") and x["note"] == ""
    assert not list((env["root"] / "identity").rglob("*.jpg"))


def test_withdraw_expire_delete_account(env, png) -> None:  # noqa: F811
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    eid = _add(h)
    assert client.delete(f"/api/education/{eid}/proof" + Q, headers=h).status_code == 409
    _proof(h, eid, png)
    assert client.delete(f"/api/education/{eid}/proof" + Q, headers=h).json()["item"]["status"] == "self"
    assert not list((env["root"] / "identity").rglob("*.jpg"))
    pid = _proof(h, eid, png)
    with get_engine().begin() as c:
        c.execute(update(IdentityProof).where(IdentityProof.id == pid).values(submitted_at=identity.now() - timedelta(days=31)))
        assert identity_proofs.cleanup(c, env["root"])["expired"] >= 1
    x = _item(h, eid)
    assert x["status"] == "rejected" and "30 天" in x["note"]
    _proof(h, eid, png)
    assert client.delete(f"/api/education/{eid}" + Q, headers=h).status_code == 200  # 審核中也能刪，圖一起刪
    assert not list((env["root"] / "identity").rglob("*.jpg"))
    assert client.get("/api/education" + Q, headers=h).json()["items"] == []
    with get_engine().begin() as c:
        assert account.delete_account(c, uid, env["root"])["education_records"] == 1
        assert not c.execute(select(EducationRecord.id).where(EducationRecord.user_id == uid)).first()
