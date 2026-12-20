# 用途：M11-4 考試網關 v0 測試（2026-12-06）。
#       純函數（請求清洗：文字限定、截長、參數白名單、max_tokens 夾緊；挑戰碼字符集）；
#       開關關閉一律 403；領取只限本人作答中、舊令牌作廢、用量沿用；令牌鑑權（無效／撤銷／作答結束）；
#       非流式與流式轉發（假上游，不調真實模型）、對外模型名替換、tokens 累計、請求日誌、gen_usage；
#       額度用完 429、單會話並發 429、未知模型 404、圖片內容 400、上游錯誤 502；挑戰碼下發與上限；
#       預留適配器未配置密鑰不列出；注銷級聯刪除；日誌清理。
#       用真實 PostgreSQL；測試模板 TEST-m114-*、號碼 +86 199 0000 114x，結束時清理。
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from pathpilot import account, auth, budget, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.gateway import adapters, core
from pathpilot.gateway import api as gw_api
from pathpilot.models import (GenUsage, GwLog, GwSession, Question, QuestionTemplate, SmsCode, TestAttempt, User)

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000114{i}", f"+861990000114{i}") for i in range(1, 3)}
Q = "?script=hans"
MSG = {"model": "fake-chat", "messages": [{"role": "system", "content": "你是助手"},
                                          {"role": "user", "content": "帮我找图里的排版问题"}]}


class FakeUp:
    """假上游響應。"""

    def __init__(self, status=200, body=None, lines=None):
        self.status, self._body, self._lines, self.closed = status, body or {}, lines or [], False

    def json(self):
        return self._body

    def lines(self):
        yield from self._lines

    def close(self):
        self.closed = True


class FakeAdapter:
    alias, provider, kind = "fake-chat", "fake", "llm"

    def __init__(self):
        self.calls, self.next = [], None

    def open(self, payload, stream):
        self.calls.append((payload, stream))
        if self.next:
            return self.next
        if stream:
            ch = lambda txt: "data: " + json.dumps({"id": "x", "model": "up-model", "choices": [{"delta": {"content": txt}}]})
            return FakeUp(lines=[ch("左上角"), "", ch("字号不一致"),
                                 "data: " + json.dumps({"id": "x", "model": "up-model", "choices": [],
                                                        "usage": {"prompt_tokens": 30, "completion_tokens": 12}}),
                                 "data: [DONE]"])
        return FakeUp(body={"id": "x", "model": "up-model", "choices": [{"message": {"role": "assistant", "content": "有 3 处问题"}}],
                            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}})


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m114")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m114%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m114%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m114%")))
        c.execute(delete(GenUsage).where(GenUsage.purpose == "gateway", GenUsage.model.like("fake:%")))


@pytest.fixture()
def env(monkeypatch):
    """2 個登錄用戶、1 道題；網關開關打開；假上游；預算不攔。"""
    _cleanup()
    st = get_settings().model_copy(update={"GATEWAY_OPEN": True})
    monkeypatch.setattr(gw_api, "get_settings", lambda: st)
    fake = FakeAdapter()
    monkeypatch.setattr(adapters, "registry", lambda: {"fake-chat": fake})
    monkeypatch.setattr(budget, "caps", lambda: {"day": 1e9, "month": 1e9})
    monkeypatch.setattr(budget, "is_paused", lambda c: False)
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m114"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m114-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    with get_engine().begin() as c:
        c.execute(insert(QuestionTemplate).values(code="TEST-m114-m", skill_code="A1-1", kind="micro", qtype="find_error",
                                                  title="t", time_limit_sec=600, variables={}, gen_instructions=""))
        qid = c.execute(insert(Question).values(template_code="TEST-m114-m", skill_code="A1-1", kind="micro",
                                                qtype="find_error", variables={}, combo_key="TEST-m114-m",
                                                content={"stem": "找出问题"}, status="draft").returning(Question.id)).scalar_one()
    yield {"h": h, "uid": uid, "qid": qid, "fake": fake}
    _cleanup()


def _att(env, who="u1", status="active", left_sec=300, kind="micro") -> int:
    t = datetime.now(timezone.utc)
    with get_engine().begin() as c:
        return c.execute(TestAttempt.__table__.insert().values(
            user_id=env["uid"][who], question_id=env["qid"], skill_code="A1-1", kind=kind, qtype="find_error",
            status=status, time_limit_sec=600, started_at=t - timedelta(seconds=600 - left_sec),
            deadline_at=t + timedelta(seconds=left_sec), answers={}).returning(TestAttempt.id)).scalar_one()


def _issue(env, aid, who="u1"):
    return client.post(f"/api/test/attempts/{aid}/gateway" + Q, headers=env["h"][who])


def _chat(tok, body=None):
    return client.post("/api/gw/v1/chat/completions", json=MSG if body is None else body,
                       headers={"Authorization": f"Bearer {tok}"})


# ---------------- 純函數 ----------------

def test_clean_request_pure():
    m, st, p, last = core.clean_request({**MSG, "stream": True, "max_tokens": 99999, "temperature": 0.3,
                                         "tools": [{"x": 1}], "user": "u"}, 500)
    assert m == "fake-chat" and st is True and last == "帮我找图里的排版问题"
    assert p["max_tokens"] == 500 and p["temperature"] == 0.3 and "tools" not in p and "user" not in p
    _, _, p, _ = core.clean_request({"model": "m", "messages": [{"role": "user", "content": [
        {"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}]}, 10**6)
    assert p["messages"][0]["content"] == "a\nb" and p["max_tokens"] == core.MAX_TOKENS_DEFAULT
    bad = [{"model": "m", "messages": []},
           {"model": "m", "messages": [{"role": "tool", "content": "x"}]},
           {"model": "m", "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "u"}}]}]},
           {"model": "m", "messages": [{"role": "user", "content": "字" * (core.MAX_CHARS + 1)}]},
           {"model": "m", "messages": [{"role": "user", "content": "x"}] * (core.MAX_MESSAGES + 1)},
           {"model": "m", "messages": [{"role": "user", "content": "x"}], "max_tokens": -1}]
    codes = []
    for b in bad:
        with pytest.raises(core.GwError) as ei:
            core.clean_request(b, 1000)
        codes.append(ei.value.code)
    assert codes == ["invalid_request", "invalid_request", "unsupported_content", "too_long", "too_many_messages",
                     "invalid_request"]
    c = core.new_challenge()
    assert len(c) == 6 and set(c) <= set(core.CHALLENGE_ALPHABET)


def test_reserved_adapters_need_keys(monkeypatch):
    from pydantic import SecretStr

    st = get_settings().model_copy(update={"OPENAI_API_KEY": None,
                                           "ANTHROPIC_API_KEY": SecretStr("k"), "ANTHROPIC_MODEL": "claude-x"})
    monkeypatch.setattr(adapters, "get_settings", lambda: st)
    reg = adapters.registry()
    assert "gpt" not in reg and "gemini" not in reg  # 無密鑰／無模型名不列出
    assert reg["claude"].provider == "anthropic" and reg["claude"].usage_in_stream is False


def test_qwen_disables_thinking(monkeypatch):
    """百煉 Qwen 上游帶 enable_thinking=false（避免思考 tokens 計費）；用戶不能覆蓋。"""
    from pydantic import SecretStr

    st = get_settings().model_copy(update={"DASHSCOPE_API_KEY": SecretStr("k"), "GATEWAY_QWEN_MODEL": "qwen-x",
                                           "DASHSCOPE_BASE_URL": "http://up.invalid/v1"})
    monkeypatch.setattr(adapters, "get_settings", lambda: st)
    ad = adapters.registry()["qwen"]
    sent = {}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def build_request(self, method, url, json=None, headers=None):
            sent.update(json)
            return None

        def send(self, req, stream=False):
            class R:
                status_code = 200

                def close(self):
                    pass
            return R()

        def close(self):
            pass

    monkeypatch.setattr(adapters.httpx, "Client", FakeClient)
    ad.open({"messages": [{"role": "user", "content": "hi"}], "enable_thinking": True}, True).close()
    assert sent["enable_thinking"] is False and sent["model"] == "qwen-x" and sent["stream_options"]["include_usage"]


# ---------------- 領取與鑑權 ----------------

def test_closed_switch(env, monkeypatch):
    aid = _att(env)
    tok = _issue(env, aid).json()["token"]
    st = get_settings().model_copy(update={"GATEWAY_OPEN": False})
    monkeypatch.setattr(gw_api, "get_settings", lambda: st)
    assert _issue(env, aid).json()["detail"]["code"] == "closed"
    r = _chat(tok)
    assert r.status_code == 403 and r.json()["error"]["code"] == "gateway_closed"
    assert client.get(f"/api/test/attempts/{aid}/gateway" + Q, headers=env["h"]["u1"]).json()["open"] is False


def test_issue_rules_and_auth(env):
    aid = _att(env)
    assert client.post(f"/api/test/attempts/{aid}/gateway").status_code == 401
    assert _issue(env, aid, "u2").status_code == 404  # 他人作答
    assert _issue(env, _att(env, status="submitted")).json()["detail"]["code"] == "not_active"
    assert _issue(env, _att(env, left_sec=-60)).json()["detail"]["code"] == "not_active"
    d = _issue(env, aid).json()
    assert d["token"].startswith("ppgw-") and d["base_url"].endswith("/api/gw/v1") and d["models"] == ["fake-chat"]
    assert d["limits"]["requests"] == 40 and len(d["challenge"]) == 6
    with get_engine().connect() as c:  # 庫裡不存明文
        assert c.execute(select(GwSession.token_hash).where(GwSession.attempt_id == aid)).scalar_one() == core.hash_token(d["token"])
    assert _chat("ppgw-nope").status_code == 401
    assert _chat("sk-xxx").json()["error"]["code"] == "invalid_api_key"
    assert client.get("/api/gw/v1/models", headers={"Authorization": f"Bearer {d['token']}"}).json()["data"][0]["id"] == "fake-chat"
    assert _chat(d["token"]).status_code == 200
    d2 = _issue(env, aid).json()  # 重新領取：舊令牌作廢、用量沿用、挑戰碼不變
    assert _chat(d["token"]).json()["error"]["code"] == "token_revoked"
    assert d2["used"]["requests"] == 1 and d2["challenge"] == d["challenge"]
    assert client.delete(f"/api/test/attempts/{aid}/gateway" + Q, headers=env["h"]["u1"]).json()["revoked"] == 1
    assert _chat(d2["token"]).status_code == 401
    # 作答結束即失效
    aid2 = _att(env)
    tok = _issue(env, aid2).json()["token"]
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid2).values(status="submitted"))
    r = _chat(tok)
    assert r.status_code == 403 and r.json()["error"]["code"] == "session_ended"


# ---------------- 轉發、日誌、額度 ----------------

def test_forward_nonstream_and_stream(env):
    aid = _att(env)
    tok = _issue(env, aid).json()["token"]
    r = _chat(tok, {**MSG, "max_tokens": 5000})
    assert r.status_code == 200 and r.json()["model"] == "fake-chat" and r.json()["choices"][0]["message"]["content"] == "有 3 处问题"
    payload, stream = env["fake"].calls[-1]
    assert stream is False and payload["max_tokens"] == core.MAX_TOKENS_CAP and "model" not in payload
    r = _chat(tok, {**MSG, "stream": True})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = [x for x in r.text.split("\n\n") if x]
    assert events[-1] == "data: [DONE]" and '"model": "fake-chat"' in events[0] and "up-model" not in r.text
    st = client.get(f"/api/test/attempts/{aid}/gateway" + Q, headers=env["h"]["u1"]).json()
    assert st["used"] == {"requests": 2, "tokens": 72}
    assert [x["status"] for x in st["logs"]] == ["ok", "ok"]
    assert st["logs"][0]["resp_text"] == "左上角字号不一致" and st["logs"][0]["stream"] is True
    assert st["logs"][1]["req_text"] == "帮我找图里的排版问题"
    with get_engine().connect() as c:
        rows = c.execute(select(GenUsage.purpose, GenUsage.tokens).where(GenUsage.ref == f"a{aid}")).all()
    assert sorted(rows) == [("gateway", 30), ("gateway", 42)]
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.ref == f"a{aid}", GenUsage.purpose == "gateway"))


def test_limits_and_errors(env):
    aid = _att(env)
    tok = _issue(env, aid).json()["token"]
    assert _chat(tok, {**MSG, "model": "gpt-9"}).json()["error"]["code"] == "model_not_found"
    img = {"model": "fake-chat", "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}]}
    assert _chat(tok, img).json()["error"]["code"] == "unsupported_content"
    env["fake"].next = FakeUp(status=500, body={"error": {"message": "boom"}})
    r = _chat(tok)
    assert r.status_code == 502 and r.json()["error"]["code"] == "upstream_500"
    env["fake"].next = None
    with get_engine().begin() as c:  # 模擬上一個請求還在進行
        c.execute(update(GwSession).where(GwSession.attempt_id == aid, GwSession.revoked.is_(False))
                  .values(busy_until=datetime.now(timezone.utc) + timedelta(seconds=60)))
    assert _chat(tok).json()["error"]["code"] == "concurrent"
    with get_engine().begin() as c:
        c.execute(update(GwSession).where(GwSession.attempt_id == aid, GwSession.revoked.is_(False))
                  .values(busy_until=None, used_requests=GwSession.max_requests))
    r = _chat(tok)
    assert r.status_code == 429 and r.json()["error"]["code"] == "quota_requests"
    with get_engine().begin() as c:
        c.execute(update(GwSession).where(GwSession.attempt_id == aid, GwSession.revoked.is_(False))
                  .values(used_requests=0, used_tokens=GwSession.max_tokens))
    assert _chat(tok).json()["error"]["code"] == "quota_tokens"
    logs = client.get(f"/api/test/attempts/{aid}/gateway" + Q, headers=env["h"]["u1"]).json()["logs"]
    assert [x["code"] for x in logs] == ["quota_tokens", "quota_requests", "concurrent", "upstream_500",
                                         "unsupported_content", "model_not_found"]
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.ref == f"a{aid}", GenUsage.purpose == "gateway"))


def test_budget_blocks(env, monkeypatch):
    aid = _att(env)
    tok = _issue(env, aid).json()["token"]
    monkeypatch.setattr(budget, "is_paused", lambda c: True)
    r = _chat(tok)
    assert r.status_code == 503 and r.json()["error"]["code"] == "budget" and env["fake"].calls == []


def test_challenge_cleanup_and_account_delete(env):
    aid = _att(env)
    assert client.post(f"/api/test/attempts/{aid}/gateway/challenge" + Q, headers=env["h"]["u1"]).json()["detail"]["code"] == "no_session"
    first = _issue(env, aid).json()["challenge"]
    n = None
    for _ in range(core.CHALLENGES_MAX - 1):
        r = client.post(f"/api/test/attempts/{aid}/gateway/challenge" + Q, headers=env["h"]["u1"]).json()
        n = r["count"]
    assert n == core.CHALLENGES_MAX
    assert client.post(f"/api/test/attempts/{aid}/gateway/challenge" + Q, headers=env["h"]["u1"]).json()["detail"]["code"] == "too_many"
    st = client.get(f"/api/test/attempts/{aid}/gateway" + Q, headers=env["h"]["u1"]).json()
    assert len(st["challenge"]) == 6 and first  # 狀態返回最新一個
    # 日誌清理：把會話和日誌改到 100 天前
    tok = _issue(env, aid).json()["token"]
    assert _chat(tok).status_code == 200
    old = datetime.now(timezone.utc) - timedelta(days=100)
    with get_engine().begin() as c:
        c.execute(update(GwLog).where(GwLog.attempt_id == aid).values(created_at=old))
        r = core.cleanup(c)
        assert r["logs"] >= 1
        assert c.execute(select(GwLog.id).where(GwLog.attempt_id == aid)).first() is None
        c.execute(delete(GenUsage).where(GenUsage.ref == f"a{aid}", GenUsage.purpose == "gateway"))
    # 注銷級聯刪除
    assert _chat(tok).status_code == 200
    with get_engine().begin() as c:
        stats = account.delete_account(c, env["uid"]["u1"])
        assert stats["gw_sessions"] >= 1 and stats["gw_logs"] >= 1
        assert c.execute(select(GwSession.id).where(GwSession.attempt_id == aid)).first() is None
