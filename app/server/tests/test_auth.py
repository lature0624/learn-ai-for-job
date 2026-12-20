# 用途：M2-1 手機號驗證碼登錄測試（2026-12-01）：號碼規範、防刷規則、驗證碼核對、JWT 會話、登出、封禁、同一設備多帳號。
# 用真實 PostgreSQL；測試號碼用 +86 199 0000 xxxx 段，IP 用 test- 前綴，結束時清理。
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from pathpilot import auth, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import SmsCode, User
from sqlalchemy.orm import Session

client = TestClient(main.app)
P1, P2 = "19900001001", "19900001002"
E1, E2 = "+86" + P1, "+86" + P2
TEST_PHONES = [E1, E2]


def _cleanup() -> None:
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_(TEST_PHONES)) | (SmsCode.ip.like("test-%"))))
        s.execute(delete(User).where(User.phone.in_(TEST_PHONES)))  # 會話、設備記錄級聯刪除
        s.commit()


@pytest.fixture(autouse=True)
def env(monkeypatch):
    """每個測試前後清理；攔截發碼，記下明文驗證碼。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    yield sent
    _cleanup()


def send(phone=P1, ip="test-1", region=None):
    return client.post("/api/auth/sms/send", json={"phone": phone, "region": region}, headers={"CF-Connecting-IP": ip})


def do_login(sent, phone=P1, e164=E1, device="dev-aaaaaaaa", code=None):
    return client.post("/api/auth/login", json={"phone": phone, "code": code or sent[e164], "device_id": device, "agree_terms": True, "agree_xborder": True},
                       headers={"CF-Connecting-IP": "test-1"})


def shift(monkeypatch, seconds):
    """把時鐘往後撥。"""
    base = auth.now()
    monkeypatch.setattr(auth, "now", lambda: base + timedelta(seconds=seconds))


def test_normalize_and_mask() -> None:
    assert auth.normalize_phone("138 1234 5678") == "+8613812345678"
    assert auth.normalize_phone("+86-138-1234-5678") == "+8613812345678"
    assert auth.normalize_phone("008613812345678") == "+8613812345678"
    assert auth.normalize_phone("91234567") == "+85291234567"
    assert auth.normalize_phone("91234567", "HK") == "+85291234567"
    assert auth.normalize_phone("+852 6123 4567") == "+85261234567"
    for bad in ["", "12812345678", "1381234567", "31234567", "+14155550100", "abc", "91234567x"]:
        assert auth.normalize_phone(bad) is None, bad
    assert auth.normalize_phone("13812345678", "HK") is None
    assert auth.mask_phone("+8613812345678") == "138****5678"
    assert auth.mask_phone("+85291234567") == "+852 91****67"
    assert auth.valid_device_id("abc") == "" and auth.valid_device_id("dev-aaaaaaaa") == "dev-aaaaaaaa"


def test_send_rejects_bad_phone(env) -> None:
    r = send("12345")
    assert r.status_code == 400 and not env


def test_login_flow_me_logout(env) -> None:
    r = send()
    assert r.status_code == 200, r.text
    assert r.json()["resend_after"] == 60 and r.json()["expires_in"] == 300
    code = env[E1]
    assert len(code) == 6 and code.isdigit()
    with Session(get_engine()) as s:  # 數據庫不存明文
        assert code not in s.scalar(select(SmsCode.code_hash).where(SmsCode.phone == E1))
    r = do_login(env)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["is_new"] is True and b["user"]["phone_masked"] == "199****1001"
    assert b["other_accounts_on_device"] == 0
    h = {"Authorization": "Bearer " + b["token"]}
    assert client.get("/api/auth/me", headers=h).json()["user"]["id"] == b["user"]["id"]
    # 同一驗證碼不能再用
    assert do_login(env).status_code == 400
    # 登出後 token 失效
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_me_requires_valid_token() -> None:
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer xxx"}).status_code == 401
    import jwt as pyjwt
    forged = pyjwt.encode({"sub": "1", "sid": "x", "exp": 9999999999}, "wrong-secret", algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + forged}).status_code == 401


def test_second_login_not_new(env, monkeypatch) -> None:
    send(); do_login(env)
    shift(monkeypatch, 61)
    send(); r = do_login(env)
    assert r.status_code == 200 and r.json()["is_new"] is False


def test_resend_gap_and_daily_limit(env, monkeypatch) -> None:
    assert send().status_code == 200
    r = send()
    assert r.status_code == 429 and "秒后" in r.json()["detail"]
    for i in range(1, auth.PHONE_DAILY_MAX):
        shift(monkeypatch, 61 * i)
        assert send(ip=f"test-{i}").status_code == 200, i
    shift(monkeypatch, 61 * auth.PHONE_DAILY_MAX)
    r = send(ip="test-x")
    assert r.status_code == 429 and "明天" in r.json()["detail"]


def test_ip_hourly_limit(env, monkeypatch) -> None:
    # 不同號碼、同一 IP：第 21 次被拒
    phones = [f"1990000{2000 + i}" for i in range(auth.IP_HOURLY_MAX + 1)]
    TEST_PHONES.extend("+86" + p for p in phones)
    for p in phones[:-1]:
        assert send(p, ip="test-ip").status_code == 200
    assert send(phones[-1], ip="test-ip").status_code == 429
    assert send(phones[-1], ip="test-other").status_code == 200


def test_wrong_code_attempts(env) -> None:
    send()
    good = env[E1]
    bad = "000000" if good != "000000" else "111111"
    for i in range(auth.MAX_ATTEMPTS):
        r = do_login(env, code=bad)
        assert r.status_code == 400
    assert "过多" in r.json()["detail"]
    # 超次後正確驗證碼也不行
    assert do_login(env, code=good).status_code == 400


def test_code_expires(env, monkeypatch) -> None:
    send()
    shift(monkeypatch, auth.CODE_TTL_S + 1)
    r = do_login(env)
    assert r.status_code == 400 and "失效" in r.json()["detail"]


def test_banned_user(env, monkeypatch) -> None:
    send(); tok = do_login(env).json()["token"]
    with Session(get_engine()) as s:
        s.scalar(select(User).where(User.phone == E1)).status = "banned"; s.commit()
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + tok}).status_code == 403
    shift(monkeypatch, 61)
    send()
    assert do_login(env).status_code == 403


def test_device_multi_account_hint(env, monkeypatch) -> None:
    send(P1); assert do_login(env, P1, E1).json()["other_accounts_on_device"] == 0
    send(P2); assert do_login(env, P2, E2).json()["other_accounts_on_device"] == 1
    # 另一台設備不提示
    shift(monkeypatch, 61)
    send(P2); assert do_login(env, P2, E2, device="dev-bbbbbbbb").json()["other_accounts_on_device"] == 0


def test_dev_sms_log(tmp_path, monkeypatch) -> None:
    """開發模式：驗證碼寫入日誌文件，權限 600。"""
    monkeypatch.undo()  # 恢復真實 send_sms
    log = tmp_path / "sms.log"
    monkeypatch.setattr(get_settings(), "SMS_DEV_LOG", str(log))
    auth.send_sms(E1, "123456")
    assert log.read_text().strip().endswith(f"{E1}\t123456")
    assert oct(log.stat().st_mode & 0o777) == "0o600"
    monkeypatch.setattr(get_settings(), "SMS_PROVIDER", "aliyun")
    with pytest.raises(Exception):
        auth.send_sms(E1, "123456")


def test_purge_sms_codes(env) -> None:
    """M10-0：超過 30 天的驗證碼發送記錄被刪，近期的保留。"""
    t = auth.now()
    with Session(get_engine()) as s:
        s.add(SmsCode(phone=E2, code_hash="x", ip="test-old", created_at=t - timedelta(days=31), expires_at=t))
        s.add(SmsCode(phone=E2, code_hash="y", ip="test-new", created_at=t - timedelta(days=29), expires_at=t))
        s.commit()
        assert auth.purge_sms_codes(s) >= 1
        left = set(s.scalars(select(SmsCode.ip).where(SmsCode.phone == E2)))
    assert left == {"test-new"}
