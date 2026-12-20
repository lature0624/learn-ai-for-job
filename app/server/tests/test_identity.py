# 用途：M8-7 工作身份驗證①公司郵箱驗證碼測試（2026-12-02，PRD 4.9 F-IDV）。
#       免費／學校郵箱判斷、未開通 503、發碼與頻率限制、錯碼計次與上限、驗證通過與 label、重複域名、
#       上限、刪除、他人可見不含域名、不存明文郵箱、發送失敗不計次、30 天清理、注銷級聯。
#       用真實 PostgreSQL；號碼 +86 199 0000 87xx，結束時清理。不真實發信。
from __future__ import annotations

import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from pathpilot import account, auth, identity, main
from pathpilot.community import CommunityError
from pathpilot.db import get_engine
from pathpilot.models import IdentityEmailCode, SmsCode, User, WorkIdentity

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000870{i}", f"+861990000870{i}") for i in range(1, 3)}
Q = "?script=hans"


def _cleanup():
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_([e for _, e in PHONES.values()]))).scalars())
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m87")))
        s.execute(delete(User).where(User.id.in_(ids)))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    """2 個登錄用戶；發信開通並截獲郵件。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    mails: list[tuple[str, str]] = []
    monkeypatch.setattr(identity, "mail_open", lambda: True)
    monkeypatch.setattr(identity, "send_mail", lambda to, subj, body: mails.append((to, body)))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m87"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m87-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    yield {"h": h, "uid": uid, "mails": mails}
    _cleanup()


def _code(mails) -> str:
    return re.search(r"验证码是 (\d{6})", mails[-1][1]).group(1)


def _allow_resend(uid: int):
    with get_engine().begin() as c:
        c.execute(update(IdentityEmailCode).where(IdentityEmailCode.user_id == uid)
                  .values(created_at=IdentityEmailCode.created_at - timedelta(minutes=2)))


SEND = {"email": " Zhang.San@Example-Corp.COM ", "company": "示例科技有限公司", "title": "设计师"}


def test_domains() -> None:
    assert identity.is_free_domain("qq.com") and identity.is_free_domain("vip.qq.com")
    assert identity.is_free_domain("gmail.com") and identity.is_free_domain("netvigator.com")
    assert identity.is_free_domain("pku.edu.cn") and identity.is_free_domain("cuhk.edu.hk")
    assert not identity.is_free_domain("tencent.com") and not identity.is_free_domain("myqq.com")
    assert identity.normalize_email(" A.b@X.Com ") == ("a.b@x.com", "x.com")
    for bad in ("abc", "a@b", "a@@b.com", "a..b@c.com", "a@b..com"):
        with pytest.raises(CommunityError):
            identity.normalize_email(bad)


def test_closed_returns_503(env, monkeypatch) -> None:
    monkeypatch.setattr(identity, "mail_open", lambda: False)
    h = env["h"]["u1"]
    assert client.get("/api/identity" + Q, headers=h).json()["methods"]["email"] is False
    r = client.post("/api/identity/email/send" + Q, json=SEND, headers=h)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "mail_closed"


def test_send_verify_flow(env) -> None:
    h, uid, mails = env["h"]["u1"], env["uid"]["u1"], env["mails"]
    assert client.get("/api/identity").status_code == 401
    # 免費郵箱、學校郵箱、廣告、缺崗位
    for body, code in ((SEND | {"email": "a@qq.com"}, "free_email"), (SEND | {"email": "a@pku.edu.cn"}, "free_email"),
                       (SEND | {"company": "加微信 abc12345"}, "ad"), (SEND | {"title": ""}, "bad_title"),
                       (SEND | {"company": "A"}, "bad_company")):
        r = client.post("/api/identity/email/send" + Q, json=body, headers=h)
        assert r.status_code == 400 and r.json()["detail"]["code"] == code, (body, r.json())
    assert not mails
    r = client.post("/api/identity/email/send" + Q, json=SEND, headers=h)
    assert r.status_code == 200 and r.json()["domain"] == "example-corp.com", r.json()
    assert mails[-1][0] == "zhang.san@example-corp.com"
    # 不存明文郵箱
    with get_engine().connect() as c:
        row = c.execute(select(IdentityEmailCode.__table__).where(IdentityEmailCode.user_id == uid)).one()
        assert "zhang" not in str(tuple(row)).lower() and row.domain == "example-corp.com"
    # 60 秒內再發
    r = client.post("/api/identity/email/send" + Q, json=SEND, headers=h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_fast"
    code = _code(mails)
    wrong = "000000" if code != "000000" else "111111"
    r = client.post("/api/identity/email/verify" + Q, json={"email": SEND["email"], "code": wrong}, headers=h)
    assert r.status_code == 400 and "还可以试 4 次" in r.json()["detail"]["msg"]
    with get_engine().connect() as c:
        assert c.execute(select(IdentityEmailCode.attempts).where(IdentityEmailCode.user_id == uid)).scalar() == 1
    # 別人用不了我的碼
    r = client.post("/api/identity/email/verify" + Q, json={"email": SEND["email"], "code": code},
                    headers=env["h"]["u2"])
    assert r.status_code == 400 and r.json()["detail"]["code"] == "no_code"
    r = client.post("/api/identity/email/verify" + Q, json={"email": "zhang.san@example-corp.com", "code": code},
                    headers=h)
    assert r.status_code == 200, r.json()
    w = r.json()["identity"]
    assert w["status"] == "verified" and w["detail"] == "@example-corp.com"
    assert w["label"].startswith("已验证：示例科技有限公司 · 设计师 · 公司邮箱 · 20")
    # 碼已用
    r = client.post("/api/identity/email/verify" + Q, json={"email": SEND["email"], "code": code}, headers=h)
    assert r.status_code == 400
    # 同域名不重複
    _allow_resend(uid)
    r = client.post("/api/identity/email/send" + Q, json=SEND | {"email": "li@example-corp.com"}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "dup_domain"
    # 他人可見不含域名
    with get_engine().connect() as c:
        pub = identity.public_list(c, uid)
    assert len(pub) == 1 and "detail" not in pub[0] and pub[0]["label"] == w["label"]
    # 列表、刪除
    items = client.get("/api/identity" + Q, headers=h).json()["items"]
    assert [i["id"] for i in items] == [w["id"]]
    assert client.delete(f"/api/identity/{w['id']}" + Q, headers=env["h"]["u2"]).status_code == 404
    assert client.delete(f"/api/identity/{w['id']}" + Q, headers=h).status_code == 200
    assert client.get("/api/identity" + Q, headers=h).json()["items"] == []
    # 刪除後可重新驗證同域名
    r = client.post("/api/identity/email/send" + Q, json=SEND, headers=h)
    assert r.status_code == 200


def test_attempt_limit_and_daily(env) -> None:
    h, uid, mails = env["h"]["u1"], env["uid"]["u1"], env["mails"]
    assert client.post("/api/identity/email/send" + Q, json=SEND, headers=h).status_code == 200
    code = _code(mails)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(identity.MAX_ATTEMPTS):
        client.post("/api/identity/email/verify" + Q, json={"email": SEND["email"], "code": wrong}, headers=h)
    r = client.post("/api/identity/email/verify" + Q, json={"email": SEND["email"], "code": code}, headers=h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_many_attempts"
    # 每日上限
    for i in range(identity.USER_DAILY_MAX - 1):
        _allow_resend(uid)
        assert client.post("/api/identity/email/send" + Q, json=SEND | {"email": f"x{i}@corp{i}.cn"},
                           headers=h).status_code == 200
    _allow_resend(uid)
    r = client.post("/api/identity/email/send" + Q, json=SEND | {"email": "y@corpz.cn"}, headers=h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "daily_limit"
    # 發新碼後舊碼作廢
    with get_engine().connect() as c:
        live = c.execute(select(IdentityEmailCode.id).where(IdentityEmailCode.user_id == uid,
                                                            IdentityEmailCode.expires_at > identity.now())).all()
    assert len(live) == 1


def test_send_failure_not_counted(env, monkeypatch) -> None:
    h, uid = env["h"]["u1"], env["uid"]["u1"]

    def boom(*a):
        raise CommunityError(502, "mail_failed", "邮件发送失败，请稍后再试")
    monkeypatch.setattr(identity, "send_mail", boom)
    r = client.post("/api/identity/email/send" + Q, json=SEND, headers=h)
    assert r.status_code == 502
    with get_engine().connect() as c:
        assert c.execute(select(IdentityEmailCode.id).where(IdentityEmailCode.user_id == uid)).first() is None


def test_max_identities_purge_and_delete(env) -> None:
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    with get_engine().begin() as c:
        for i in range(identity.MAX_IDENTITIES):
            c.execute(WorkIdentity.__table__.insert().values(user_id=uid, method="email", company=f"公司{i}",
                                                             title="岗位", detail=f"@c{i}.com", status="verified",
                                                             verified_at=identity.now()))
    r = client.post("/api/identity/email/send" + Q, json=SEND, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "too_many"
    # 30 天清理
    with get_engine().begin() as c:
        c.execute(IdentityEmailCode.__table__.insert().values(
            user_id=uid, email_digest="x" * 64, domain="old.com", company="旧公司", code_digest="y" * 64,
            expires_at=identity.now(), created_at=identity.now() - timedelta(days=31)))
        assert identity.purge_codes(c) >= 1
    # 注銷級聯
    with get_engine().begin() as c:
        stats = account.delete_account(c, uid)
    assert stats["work_identities"] == identity.MAX_IDENTITIES
    with get_engine().connect() as c:
        assert c.execute(select(WorkIdentity.id).where(WorkIdentity.user_id == uid)).first() is None


def test_mailer_modes(tmp_path, monkeypatch) -> None:
    from pathpilot import config
    s = config.get_settings()
    monkeypatch.setattr(s, "MAIL_PROVIDER", "")
    assert identity.mail_open() is False
    with pytest.raises(CommunityError) as ei:
        identity.send_mail("a@b.com", "s", "b")
    assert ei.value.status == 503
    monkeypatch.setattr(s, "MAIL_PROVIDER", "smtp")
    monkeypatch.setattr(s, "MAIL_SMTP_HOST", "")
    assert identity.mail_open() is False
    monkeypatch.setattr(s, "MAIL_PROVIDER", "dev")
    monkeypatch.setattr(s, "MAIL_DEV_LOG", str(tmp_path / "m.log"))
    identity.send_mail("a@b.com", "主题", "验证码是 123456")
    assert "123456" in (tmp_path / "m.log").read_text() and oct((tmp_path / "m.log").stat().st_mode)[-3:] == "600"
