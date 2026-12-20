# 用途：蒲公英106短信供應商（SMS_PROVIDER=pgy）單元測試；不調真實接口。日期：2026-12-01
import hashlib

import pytest
from fastapi import HTTPException

from pathpilot import auth


class _St:
    SMS_PROVIDER = "pgy"
    SMS_SIGN = "无悠招聘"


def test_pgy_send_strips_country_code_and_builds_content(monkeypatch):
    seen = {}
    monkeypatch.setattr(auth, "pgy_call", lambda p: seen.update(p) or {"ReturnStatus": "Success", "SuccessCounts": 1})
    monkeypatch.setattr(auth, "get_settings", lambda: _St())
    auth.send_sms("+8613812345678", "012345")
    assert seen["action"] == "send" and seen["mobile"] == "13812345678"
    assert seen["content"].startswith("【无悠招聘】您的验证码是012345，5分钟内有效")


def test_pgy_rejects_hk_number(monkeypatch):
    monkeypatch.setattr(auth, "pgy_call", lambda p: pytest.fail("不應調接口"))
    with pytest.raises(HTTPException) as e:
        auth.pgy_send("+85291234567", "x")
    assert e.value.status_code == 400


@pytest.mark.parametrize("res", [{"ReturnStatus": "Faild", "Message": "用户名或密码错误"},
                                 {"ReturnStatus": "Success", "SuccessCounts": 0}])
def test_pgy_failure_is_503(monkeypatch, res):
    monkeypatch.setattr(auth, "pgy_call", lambda p: res)
    with pytest.raises(HTTPException) as e:
        auth.pgy_send("+8613812345678", "x")
    assert e.value.status_code == 503 and "用户名" not in e.value.detail


def test_pgy_network_error_is_503(monkeypatch):
    def boom(p):
        raise OSError("timeout")
    monkeypatch.setattr(auth, "pgy_call", boom)
    with pytest.raises(HTTPException) as e:
        auth.pgy_send("+8613812345678", "x")
    assert e.value.status_code == 503


def test_sign_formula_matches_doc_example():
    assert hashlib.md5(b"testmima20120701231212").hexdigest() == "5cc68982f55ac74348e3d819f868fbe1"


def test_login_regions_cn_only(monkeypatch):
    """2026-12-01 用戶定：暫時只開放內地手機號登錄。"""
    from pathpilot import main
    from pathpilot.config import get_settings

    monkeypatch.setenv("LOGIN_REGIONS", "CN")
    get_settings.cache_clear()
    try:
        assert main._phone("13812345678", "CN") == "+8613812345678"
        with pytest.raises(HTTPException) as e:
            main._phone("91234567", "HK")
        assert e.value.status_code == 400 and "内地" in e.value.detail
    finally:
        monkeypatch.setenv("LOGIN_REGIONS", "CN,HK")
        get_settings.cache_clear()
