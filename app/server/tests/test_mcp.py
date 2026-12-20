# 用途：M19 MCP 協作題測試（2026-12-20）：出題自洽、OAuth（PKCE、一次性、輪換、斷開、回調地址）、MCP 協議、三段流程判分、越權。
from __future__ import annotations

import base64
import hashlib
import json
import random
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select, update

from pathpilot import attempts as att
from pathpilot import auth
from pathpilot.db import get_engine
from pathpilot.main import app
from pathpilot.mcp import oauth, practice, tasks
from pathpilot.mcp.bank import TASKS
from pathpilot.models import AuthSession, McpPractice, Question, QuestionTemplate, TestAttempt, User

PHONES = ("+8619900009191", "+8619900009192")
CB = "http://127.0.0.1:5555/cb"
VER = "v" * 50
CH = base64.urlsafe_b64encode(hashlib.sha256(VER.encode()).digest()).decode().rstrip("=")


def right(key: str, truth: dict) -> dict:
    """正確成果。"""
    r = truth["result"]
    return {"rows": [{"id": i, **x} for i, x in r["rows"].items()]} if key == "inbox" else r


@pytest.mark.parametrize("key", list(TASKS))
def test_bank(key):
    for s in range(60):
        pub, truth = TASKS[key]["build"](random.Random(s))
        ans = {"asked": truth["must"], "subs": [{"result": right(key, truth)}], "final": {"review": truth["review"], "decision": truth["decide"]}}
        assert tasks.grade(key, pub, truth, ans)["score"] == 100
        assert not tasks.grade(key, pub, truth, {**ans, "final": {**ans["final"], "decision": "x"}})["passed"]
        assert not tasks.grade(key, pub, truth, {**ans, "final": {**ans["final"], "review": {k: True for k in truth["review"]}}})["passed"]
        assert set(truth["replies"]) == {x["id"] for x in pub["ask"]} and 0 < sum(truth["review"].values()) < 5


@pytest.fixture()
def cl(monkeypatch):
    s = att.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(att, "get_settings", lambda: s)
    e, t = get_engine(), auth.now()
    with e.begin() as c:
        had = set(c.execute(select(Question.id).where(Question.qtype == "mcp_task")).scalars())
        qids = {x for v in tasks.seed(c).values() for x in v}
        assert qids == {x for v in tasks.seed(c).values() for x in v}
        ids = [c.execute(insert(User).values(phone=p).returning(User.id)).scalar_one() for p in PHONES]
        for i in ids:
            c.execute(insert(AuthSession).values(id=f"mcptest{i}", user_id=i, device_id="", ip="", created_at=t, expires_at=t + timedelta(hours=1)))
    monkeypatch.setattr(att, "EXCLUDE_QIDS", att.EXCLUDE_QIDS - qids)
    me = {"id": ids[0]}

    class C(TestClient):
        def request(self, method, url, **kw):
            """沒有另帶令牌時，用當前用戶的真實登錄會話。"""
            h = dict(kw.pop("headers", None) or {})
            if str(url) != "/api/mcp":
                h.setdefault("Authorization", "Bearer " + auth.issue_token(me["id"], f"mcptest{me['id']}", t + timedelta(hours=1)))
            return super().request(method, url, headers=h, **kw)
    yield C(app), me, ids
    with e.begin() as c:
        c.execute(delete(TestAttempt).where(TestAttempt.user_id.in_(ids)))
        c.execute(delete(User).where(User.id.in_(ids)))
        new = list(qids - had)
        codes = list(c.execute(select(Question.template_code).where(Question.id.in_(new)).distinct()).scalars())
        c.execute(delete(Question).where(Question.id.in_(new)))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.in_(codes)))


def link(c) -> dict:
    """走完授權，返回令牌。"""
    cid = c.post("/api/mcp/register", json={"client_name": "測試<b>工具", "redirect_uris": ["http://127.0.0.1:1/cb"]}).json()["client_id"]
    q = {"client_id": cid, "redirect_uri": CB, "response_type": "code", "code_challenge": CH, "code_challenge_method": "S256", "state": "s1", "resource": oauth.resource()}
    r = c.get("/api/mcp/authorize", params=q, follow_redirects=False)
    assert r.status_code == 302 and "/#/pages/mcp/consent?req=" in r.headers["location"]
    req = r.headers["location"].split("req=")[1]
    assert c.post("/api/mcp/request", json={"req": req}).json() == {"client": "測試b工具", "to": "这台电脑上的软件"}
    back = parse_qs(urlsplit(c.post("/api/mcp/consent", json={"req": req}).json()["to"]).query)
    assert back["state"] == ["s1"]
    f = {"grant_type": "authorization_code", "code": back["code"][0], "redirect_uri": CB, "client_id": cid, "code_verifier": VER}
    assert c.post("/api/mcp/token", data={**f, "code_verifier": "x" * 50}).json()["error"] == "invalid_grant"
    t = c.post("/api/mcp/token", data=f).json()
    assert c.post("/api/mcp/token", data=f).status_code == 400      # 授權碼只能用一次
    return {**t, "cid": cid, "req": req}


def rpc(c, tok, method, params=None, **kw):
    return c.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}, **kw}, headers={"Authorization": f"Bearer {tok}"})


def tool(c, tok, name, /, **args):
    r = rpc(c, tok, "tools/call", {"name": name, "arguments": args}).json()["result"]
    return r["content"][0]["text"], r["isError"]


def test_oauth(cl):
    c, me, ids = cl
    r = c.post("/api/mcp", json={})
    assert r.status_code == 401 and "/.well-known/oauth-protected-resource/api/mcp" in r.headers["www-authenticate"]
    assert c.get("/.well-known/oauth-protected-resource/api/mcp").json()["resource"] == oauth.resource()
    assert c.get("/.well-known/oauth-authorization-server").json()["code_challenge_methods_supported"] == ["S256"]
    for bad in ("http://evil.com/cb", "javascript://x/%0aalert(1)", "data://x/y", "https://a@b.com/x", "https://a.com/#x"):
        assert c.post("/api/mcp/register", json={"redirect_uris": [bad]}).status_code == 400, bad
    assert oauth.ok_redirect("cursor://anysphere.cursor-mcp/oauth/callback") and oauth.ok_redirect("https://claude.ai/api/mcp/auth_callback")
    t = link(c)
    # 換回調地址、改過的請求都不行
    assert c.get("/api/mcp/authorize", params={"client_id": t["cid"], "redirect_uri": "https://evil.com/cb", "response_type": "code", "code_challenge": CH, "code_challenge_method": "S256"}, follow_redirects=False).status_code == 400
    assert c.post("/api/mcp/consent", json={"req": "a" + t["req"]}).status_code == 400
    assert "error=access_denied" in c.post("/api/mcp/consent", json={"req": t["req"], "allow": False}).json()["to"]
    assert rpc(c, t["access_token"], "ping").json()["result"] == {}
    n = c.post("/api/mcp/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": t["cid"]}).json()
    assert rpc(c, t["access_token"], "ping").status_code == 401 and rpc(c, n["access_token"], "ping").status_code == 200
    assert c.post("/api/mcp/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": t["cid"]}).status_code == 400
    g = c.get("/api/mcp/grants").json()["grants"]
    assert len(g) == 1
    me["id"] = ids[1]
    assert c.delete(f"/api/mcp/grants/{g[0]['id']}").status_code == 404      # 別人的斷不了
    me["id"] = ids[0]
    assert c.delete(f"/api/mcp/grants/{g[0]['id']}").status_code == 200 and rpc(c, n["access_token"], "ping").status_code == 401
    a, b = (c.post("/api/mcp/manual").json()["token"] for _ in range(2))
    assert rpc(c, a, "ping").status_code == 401 and rpc(c, b, "ping").status_code == 200


def test_protocol(cl):
    c, *_ = cl
    tok = c.post("/api/mcp/manual").json()["token"]
    r = rpc(c, tok, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert r["protocolVersion"] == "2025-06-18" and r["serverInfo"]["name"] == "transkill"
    assert rpc(c, tok, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-11-25"
    h = {"Authorization": f"Bearer {tok}"}
    assert c.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h).status_code == 202
    assert [t["name"] for t in rpc(c, tok, "tools/list").json()["result"]["tools"]] == ["get_task", "read_file", "submit_result"]
    assert rpc(c, tok, "nope").json()["error"]["code"] == -32601
    assert rpc(c, tok, "tools/call", {"name": "nope"}).json()["error"]["code"] == -32602
    assert c.post("/api/mcp", content=b"{", headers=h).status_code == 400 and c.post("/api/mcp", json=3, headers=h).status_code == 400
    assert c.get("/api/mcp").status_code == 405
    assert c.post("/api/mcp", content=b'"' + b"x" * 300_000 + b'"', headers=h).status_code == 413
    assert tool(c, tok, "get_task")[1] is True      # 沒有進行中的題


@pytest.mark.parametrize("key", list(TASKS))
def test_flow(cl, key):
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], TASKS[key]["skill"])
    assert a["qtype"] == "mcp_task"     # 有協作題就先出
    aid, tok = a["id"], c.post("/api/mcp/manual").json()["token"]
    pub, truth = tasks.build(key, aid)
    ask = lambda x: c.post(f"/api/test/attempts/{aid}/mcp/ask?script=hans", json={"ids": x})  # noqa: E731
    assert "问清需求" in tool(c, tok, "get_task")[0] and tool(c, tok, "submit_result", result=right(key, truth))[1]
    assert ask(truth["must"][:2]).status_code == 400 and ask([truth["must"][0]] * 3).status_code == 400
    v = ask(truth["must"]).json()["attempt"]["mcp"]
    assert len(v["asked"]) == 3 and "review" not in v and ask(truth["must"]).status_code == 409
    t, bad = tool(c, tok, "get_task")
    d = json.loads(t)
    assert not bad and len(d["client_answers"]) == 3 and "review" not in t
    for f in d["files"]:
        assert tool(c, tok, "read_file", name=f) == (pub["files"][f], False)
    assert tool(c, tok, "read_file", name="../x")[1] and tool(c, tok, "submit_result", result={"x": 1})[0].startswith("格式不对")
    for junk in (None, [], "x", {"rows": [1]}, {"rows": None}, {"sales": 1, "orders": True, "best": []}):
        assert tool(c, tok, "submit_result", result=junk)[1]
    me["id"] = ids[1]       # 別人的題
    assert c.post(f"/api/test/attempts/{aid}/mcp/result", json={"result": right(key, truth)}).status_code == 404
    other = c.post("/api/mcp/manual").json()["token"]
    assert tool(c, other, "get_task")[1]
    me["id"] = ids[0]
    assert tool(c, tok, "submit_result", result=right(key, truth), note="好了") == ("已收到第 1 版。请让用户回到 Transkill 网页验收。", False)
    assert c.post(f"/api/test/attempts/{aid}/mcp/result", json={"result": right(key, truth)}).json()["attempt"]["mcp"]["n_subs"] == 2
    send = lambda rv, dc: c.post(f"/api/test/attempts/{aid}/mcp/submit?script=hans", json={"review": rv, "decision": dc})  # noqa: E731
    assert send({}, truth["decide"]).status_code == 400 and send(truth["review"], "x").status_code == 400
    r = send(truth["review"], truth["decide"]).json()["attempt"]
    assert r["status"] == "submitted" and r["result"]["passed"] and r["result"]["score"] == 100 and r["result"]["sim"] == "mcp"
    assert send(truth["review"], truth["decide"]).status_code in (409, 410) and tool(c, tok, "get_task")[1]


@pytest.mark.parametrize("key", list(TASKS))
def test_review_varies(key):
    """初稿哪幾條錯每次不同：照背上一次的答案過不了；每條出現過對和錯。"""
    seen = {}
    for s in range(400):
        pub, truth = TASKS[key]["build"](random.Random(s))
        assert len(pub["review"]) == 5 and 2 <= list(truth["review"].values()).count(False) <= 3
        seen.setdefault(tuple(truth["review"].values()), 0)
    assert len(seen) >= 15


@pytest.mark.parametrize("key", list(TASKS))
def test_practice(cl, key):
    """練習：MCP 能領到、交完看講評、可重複；不寫正式作答，也不佔次數；別人看不到。"""
    c, me, ids = cl
    sk, tok = TASKS[key]["skill"], c.post("/api/mcp/manual").json()["token"]
    assert c.get(f"/api/skills/{sk}/practice").json()["coop"] is True and c.get("/api/skills/A0-1/practice").json()["coop"] is False
    go = lambda **k: c.post("/api/mcp/practice?script=hans", json={"skill": sk, **k})  # noqa: E731
    assert c.post("/api/mcp/practice", json={"skill": "A0-1"}).status_code == 404
    p = go().json()["practice"]
    pid, u = p["id"], f"/api/mcp/practice/{p['id']}"
    assert go().json()["practice"]["id"] == pid     # 沒做完就接著做
    pub, truth = practice.build(key, pid)
    assert pub["files"] != tasks.build(key, pid)[0]["files"]    # 和同編號的正式題不同
    assert p["mcp"]["files"] == {} and "review" not in p["mcp"] and "问清需求" in tool(c, tok, "get_task")[0]
    v = c.post(f"{u}/ask", json={"ids": truth["must"]}).json()["practice"]
    assert len(v["mcp"]["asked"]) == 3 and "review" not in v["mcp"]
    d = json.loads(tool(c, tok, "get_task")[0])
    assert d["mode"] == "practice" and "time_left_min" not in d
    assert tool(c, tok, "read_file", name=d["files"][0]) == (pub["files"][d["files"][0]], False)
    assert c.post(f"{u}/submit", json={"review": truth["review"], "decision": truth["decide"]}).status_code == 409
    assert not tool(c, tok, "submit_result", result=right(key, truth))[1]
    me["id"] = ids[1]
    assert c.get(u).status_code == 404 and c.post(f"{u}/result", json={"result": right(key, truth)}).status_code == 404
    me["id"] = ids[0]
    wrong = {k: not x for k, x in truth["review"].items()}
    r = c.post(f"{u}/submit", json={"review": wrong, "decision": truth["decide"]}).json()["practice"]
    assert r["status"] == "submitted" and r["result"]["passed"] is False and any(not x["ok"] and x["msg"] for x in r["result"]["checks"])
    assert c.post(f"{u}/submit", json={"review": truth["review"], "decision": truth["decide"]}).status_code == 409 and tool(c, tok, "get_task")[1]
    n = go().json()["practice"]
    assert n["id"] != pid and go(fresh=True).json()["practice"]["id"] != n["id"] and c.get(f"/api/mcp/practice/{n['id']}").status_code == 404
    with get_engine().connect() as conn:
        assert not conn.execute(select(TestAttempt.id).where(TestAttempt.user_id == ids[0])).first()


def test_practice_and_exam(cl, monkeypatch):
    """考試優先：考試中不能開練習，AI 領到的是考試題；舊記錄只留最近幾條；AI 領最近打開的練習。"""
    c, me, ids = cl
    monkeypatch.setattr(practice, "KEEP", 3)
    tok = c.post("/api/mcp/manual").json()["token"]
    new = lambda sk, **k: c.post("/api/mcp/practice", json={"skill": sk, **k})  # noqa: E731
    title = lambda: practice.current(conn, ids[0])["skill_code"]  # noqa: E731
    a, b = new("F1-1").json()["practice"], new("D0-1").json()["practice"]
    with get_engine().connect() as conn:
        assert title() == "D0-1"
    assert new("F1-1").json()["practice"]["id"] == a["id"]
    with get_engine().connect() as conn:
        assert title() == "F1-1"
    with get_engine().begin() as conn:
        e, _ = att.start(conn, ids[0], "F1-1")
    r = new("D0-1")
    assert r.status_code == 409 and "考试" in r.json()["detail"]
    assert c.get(f"/api/mcp/practice/{b['id']}").json()["practice"]["exam"] is True
    truth = tasks.build("budget", e["id"])[1]
    c.post(f"/api/test/attempts/{e['id']}/mcp/ask", json={"ids": truth["must"]})
    d = json.loads(tool(c, tok, "get_task")[0])
    assert d["mode"] == "exam" and d["time_left_min"] > 0
    with get_engine().begin() as conn:
        att.finish(conn, e["id"], ids[0])
        for _ in range(5):
            conn.execute(insert(McpPractice).values(user_id=ids[0], skill_code="F1-1", task="budget", status="submitted"))
    new("D0-1", fresh=True)
    with get_engine().connect() as conn:
        assert len(conn.execute(select(McpPractice.id).where(McpPractice.user_id == ids[0])).all()) == 3


def test_give_up(cl):
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], "F1-1")
        r = att.finish(conn, a["id"], ids[0])
        assert r["status"] == "submitted" and r["passed"] is False
        assert att.view(conn, r)["result"]["sim"] == "mcp"
        assert conn.execute(select(Question.kind).where(Question.id == a["question_id"])).scalar() == "work"


def test_basics_after_pass(cl):
    """過了一道協作題後先出基礎題；基礎題也過了，協作題才再出。"""
    c, me, ids = cl
    with get_engine().connect() as conn:
        att.EXCLUDE_QIDS.difference_update(conn.execute(select(Question.id).where(Question.skill_code == "F1-1", Question.qtype == "choice")).scalars())
        for want in ("mcp_task", "choice", "mcp_task"):
            a, _ = att.start(conn, ids[0], "F1-1")
            assert a["qtype"] == want
            conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(status="submitted", passed=True))
        conn.rollback()
