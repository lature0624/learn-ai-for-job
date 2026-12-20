# 用途：M8-2 社群內容後端測試（2026-12-02）：PRD 4.7 F-COM。
#       發帖（登錄、類型、字數、引流攔截、每日上限）、先審後發（pending 只作者可見）、AI 預審（通過／違規／失敗滿 3 次交人工／預算）、
#       回覆（只回已發佈帖）、舉報（一次、自己的不行、3 人隱藏）、後台處理和常見問題、刪除自己的內容、不下發作者 id。
#       用真實 PostgreSQL；號碼 +86 199 0000 82xx，結束時清理（帖子隨用戶級聯刪除）。不調用真實模型。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import auth, budget, community, main
from pathpilot.db import get_engine
from pathpilot.models import CommunityPost, CommunityReply, CommunityReport, SmsCode, User

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000820{i}", f"+861990000820{i}") for i in range(1, 6)}
SK = "A1-3"
ADMIN = {"X-Admin-Token": "", "X-Admin-Name": "pytest"}


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m82")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()
    with get_engine().begin() as c:
        community.purge_orphan_reports(c)


@pytest.fixture()
def env(monkeypatch):
    """5 個登錄用戶；後台任務的 AI 預審換成假判斷（默認通過），預算放行。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    verdict = {"v": {"ok": True, "category": "none", "reason": "正常", "tokens": 10, "model": "fake"}}

    def fake(content):
        v = verdict["v"]
        if isinstance(v, Exception):
            raise v
        return v
    monkeypatch.setattr(community, "deepseek_moderate", fake)
    monkeypatch.setattr(budget, "check", lambda conn, purpose, now=None: {})
    s = main.get_settings()
    ADMIN["X-Admin-Token"] = s.ADMIN_TOKEN.get_secret_value() or "x"
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m82"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m82-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    yield {"h": h, "uid": uid, "verdict": verdict}
    _cleanup()


def post(env, who="u1", **kw):
    b = {"skill_code": SK, "kind": "qa", "title": "Midjourney 怎么固定角色", "body": "试了 --cref 但脸还是会变，有什么参数可以调？"} | kw
    return client.post("/api/community/posts?script=hans", json=b, headers=env["h"][who])


def get(env, pid, who=None):
    return client.get(f"/api/community/posts/{pid}?script=hans", headers=env["h"][who] if who else {})


def test_post_validation_and_login(env):
    b = {"skill_code": SK, "kind": "qa", "title": "标题标题", "body": "正文正文正文正文正文"}
    assert client.post("/api/community/posts", json=b).status_code == 401
    assert post(env, kind="chat").json()["detail"]["code"] == "bad_kind"
    assert post(env, skill_code="ZZ-9").status_code == 404
    assert post(env, title="短").json()["detail"]["code"] == "bad_title"
    assert post(env, body="太短").json()["detail"]["code"] == "bad_body"
    r = post(env, body="想要资料的加微信 abc12345 私信领取")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ad_text"


def test_pending_until_ai_then_visible(env, monkeypatch):
    monkeypatch.setattr(community, "moderate_bg", lambda t, i: None)  # 先不預審
    r = post(env)
    assert r.status_code == 200 and r.json()["post"]["status"] == "pending"
    pid = r.json()["post"]["id"]
    assert get(env, pid).status_code == 404 and get(env, pid, "u2").status_code == 404
    mine = get(env, pid, "u1").json()
    assert mine["post"]["mine"] and mine["post"]["status_name"] == "审核中" and not mine["can_reply"]
    lst = client.get(f"/api/community/posts?skill={SK}").json()
    assert pid not in [x["id"] for x in lst["items"]]
    assert pid in [x["id"] for x in client.get("/api/community/posts?mine=true", headers=env["h"]["u1"]).json()["items"]]
    assert client.get("/api/community/posts?mine=true").status_code == 401
    st = community.run(get_engine(), only={"post": [pid]})
    assert st == {"ok": 1}
    d = get(env, pid).json()
    assert d["post"]["status"] == "active" and "user_id" not in d["post"] and not d["post"]["mine"]
    lst = client.get(f"/api/community/posts?skill={SK}&kind=qa").json()
    assert pid in [x["id"] for x in lst["items"]] and len(lst["kinds"]) == 3


def test_ai_flag_fail_and_budget(env, monkeypatch):
    monkeypatch.setattr(community, "moderate_bg", lambda t, i: None)
    env["verdict"]["v"] = {"ok": False, "category": "leak", "reason": "索要答案", "tokens": 5, "model": "fake"}
    p1 = post(env).json()["post"]["id"]
    assert community.run(get_engine(), only={"post": [p1]}) == {"flagged": 1}
    assert get(env, p1, "u1").json()["post"]["status_name"] == "待人工处理" and get(env, p1).status_code == 404
    # 失敗 3 次後不再自動重試，留 pending 等人工
    env["verdict"]["v"] = RuntimeError("down")
    p2 = post(env).json()["post"]["id"]
    for _ in range(3):
        assert community.run(get_engine(), only={"post": [p2]}) == {"failed": 1}
    assert community.run(get_engine(), only={"post": [p2]}) == {}
    # 預算保險絲：不調用、留 pending
    def blocked(conn, purpose, now=None):
        raise budget.BudgetBlocked(purpose, "near", "x")
    monkeypatch.setattr(budget, "check", blocked)
    p3 = post(env).json()["post"]["id"]
    assert community.run(get_engine(), only={"post": [p3]}) == {"budget": 1}
    with get_engine().connect() as c:
        items = community.admin_list(c, "pending")["items"]
    assert {p2, p3} <= {x["id"] for x in items if x["target"] == "post"}


def test_reply_report_admin_faq_delete(env):
    pid = post(env).json()["post"]["id"]  # TestClient 同步執行後台任務 → 已預審通過
    assert get(env, pid).json()["post"]["status"] == "active"
    r = client.post(f"/api/community/posts/{pid}/replies?script=hans", json={"body": "可以试试 --cw 0 只参考脸"},
                    headers=env["h"]["u2"])
    assert r.status_code == 200
    rid = r.json()["reply"]["id"]
    # M10-6（2026-12-04）越權補測：別人的回覆不能刪（帖主也不行）
    assert client.delete(f"/api/community/replies/{rid}", headers=env["h"]["u1"]).status_code == 404
    op = client.post(f"/api/community/posts/{pid}/replies", json={"body": "谢谢，有用"}, headers=env["h"]["u1"]).json()
    d = get(env, pid).json()
    assert [x["id"] for x in d["replies"]] == [rid, op["reply"]["id"]] and d["post"]["replies"] == 2
    assert d["replies"][1]["is_op"] and not d["replies"][0]["is_op"]
    # 舉報：自己的不行、重複不行、3 人隱藏
    assert client.post(f"/api/community/reply/{rid}/report", json={"reason": "ad"}, headers=env["h"]["u2"]).status_code == 403
    assert client.post(f"/api/community/reply/{rid}/report", json={"reason": "bad"}, headers=env["h"]["u1"]).status_code == 400
    for who in ("u1", "u3"):
        assert client.post(f"/api/community/reply/{rid}/report", json={"reason": "ad"}, headers=env["h"][who]).json()["hidden"] is False
    assert client.post(f"/api/community/reply/{rid}/report", json={"reason": "ad"}, headers=env["h"]["u1"]).status_code == 409
    assert client.post(f"/api/community/reply/{rid}/report", json={"reason": "abuse"}, headers=env["h"]["u4"]).json()["hidden"] is True
    assert rid not in [x["id"] for x in get(env, pid).json()["replies"]]
    # 後台：鑑權、恢復、常見問題
    assert client.get("/api/admin/community?status=hidden").status_code == 403
    items = client.get("/api/admin/community?status=hidden", headers=ADMIN).json()["items"]
    it = [x for x in items if x["target"] == "reply" and x["id"] == rid][0]
    assert len(it["reports"]) == 3
    assert client.post(f"/api/admin/community/reply/{rid}/review", json={"action": "approve"}, headers=ADMIN).json()["status"] == "active"
    assert rid in [x["id"] for x in get(env, pid).json()["replies"]]
    assert pid not in [x["id"] for x in client.get(f"/api/skills/{SK}/faq").json()["items"]]
    assert client.post(f"/api/admin/community/posts/{pid}/faq", json={"on": True}, headers=ADMIN).json()["is_faq"]
    assert pid in [x["id"] for x in client.get(f"/api/skills/{SK}/faq?script=hans").json()["items"]]
    share = post(env, who="u3", kind="share", title="人像提示词模板", body="portrait, soft light, 85mm --ar 3:4").json()["post"]["id"]
    assert client.post(f"/api/admin/community/posts/{share}/faq", json={"on": True}, headers=ADMIN).status_code == 400
    # 刪除：別人的 404，自己的連回覆一起刪，舉報一併清掉
    assert client.delete(f"/api/community/posts/{pid}", headers=env["h"]["u2"]).status_code == 404
    assert client.delete(f"/api/community/posts/{pid}", headers=env["h"]["u1"]).json()["deleted"]
    with get_engine().connect() as c:
        assert c.execute(select(CommunityReply.id).where(CommunityReply.post_id == pid)).first() is None
        assert c.execute(select(CommunityReport.target_id).where(CommunityReport.target == "reply",
                                                                CommunityReport.target_id == rid)).first() is None


def test_daily_limit_and_reply_needs_active(env, monkeypatch):
    monkeypatch.setattr(community, "moderate_bg", lambda t, i: None)
    ids = [post(env, title=f"问题 {i} 怎么调参数").json()["post"]["id"] for i in range(community.DAILY_POSTS)]
    r = post(env, title="第六个问题怎么办")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "daily_limit"
    r = client.post(f"/api/community/posts/{ids[0]}/replies", json={"body": "还在审核"}, headers=env["h"]["u2"])
    assert r.status_code == 404
    with get_engine().begin() as c:
        c.execute(update(CommunityPost).where(CommunityPost.id == ids[0]).values(status="removed"))
    assert ids[0] not in [x["id"] for x in client.get("/api/community/posts?mine=true", headers=env["h"]["u1"]).json()["items"]]
