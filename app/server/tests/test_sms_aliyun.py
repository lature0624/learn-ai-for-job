# 用途：阿里雲短信供應商（SMS_PROVIDER=aliyun）單元測試；不調真實接口。日期：2026-12-04
import json

import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from pathpilot import auth


class _St:
    SMS_PROVIDER = "aliyun"
    ALIYUN_SMS_ACCESS_KEY_ID = "LTAIxxxx"
    ALIYUN_SMS_ACCESS_KEY_SECRET = SecretStr("secret")
    ALIYUN_SMS_ENDPOINT = "dysmsapi.aliyuncs.com"
    ALIYUN_SMS_SIGN_NAME = "无悠大数据深圳"
    ALIYUN_SMS_TEMPLATE_CODE = "SMS_340220149"
    ALIYUN_SMS_TEMPLATE_CODE_INTL = ""


@pytest.fixture
def st(monkeypatch):
    s = _St()
    monkeypatch.setattr(auth, "get_settings", lambda: s)
    return s


def test_send_mainland(monkeypatch, st):
    seen = {}
    monkeypatch.setattr(auth, "aliyun_call", lambda p: seen.update(p) or {"Code": "OK", "BizId": "1"})
    auth.send_sms("+8613812345678", "012345")
    assert seen["PhoneNumbers"] == "13812345678" and seen["TemplateCode"] == "SMS_340220149"
    assert seen["SignName"] == "无悠大数据深圳" and json.loads(seen["TemplateParam"]) == {"code": "012345"}


def test_hk_without_intl_template_400(monkeypatch, st):
    monkeypatch.setattr(auth, "aliyun_call", lambda p: pytest.fail("不應調接口"))
    with pytest.raises(HTTPException) as e:
        auth.aliyun_send("+85291234567", "1")
    assert e.value.status_code == 400


def test_hk_with_intl_template(monkeypatch, st):
    st.ALIYUN_SMS_TEMPLATE_CODE_INTL = "SMS_9"
    seen = {}
    monkeypatch.setattr(auth, "aliyun_call", lambda p: seen.update(p) or {"Code": "OK"})
    auth.aliyun_send("+85291234567", "1")
    assert seen["PhoneNumbers"] == "85291234567" and seen["TemplateCode"] == "SMS_9"


def test_missing_key_503(monkeypatch, st):
    st.ALIYUN_SMS_ACCESS_KEY_ID = ""
    monkeypatch.setattr(auth, "aliyun_call", lambda p: pytest.fail("不應調接口"))
    with pytest.raises(HTTPException) as e:
        auth.aliyun_send("+8613812345678", "1")
    assert e.value.status_code == 503


@pytest.mark.parametrize("code,status", [("isv.BUSINESS_LIMIT_CONTROL", 429), ("isv.MOBILE_NUMBER_ILLEGAL", 400),
                                         ("isv.AMOUNT_NOT_ENOUGH", 503), ("SignatureDoesNotMatch", 503)])
def test_errors(monkeypatch, st, code, status):
    monkeypatch.setattr(auth, "aliyun_call", lambda p: {"Code": code, "Message": "内部信息"})
    with pytest.raises(HTTPException) as e:
        auth.aliyun_send("+8613812345678", "1")
    assert e.value.status_code == status and "内部" not in e.value.detail


def test_network_error_503(monkeypatch, st):
    def boom(p):
        raise OSError("x")
    monkeypatch.setattr(auth, "aliyun_call", boom)
    with pytest.raises(HTTPException) as e:
        auth.aliyun_send("+8613812345678", "1")
    assert e.value.status_code == 503
