# 用途：M8-5 一對一幫扶後端測試（2026-12-02）：PRD 4.7 F-COM、F-REV-3、F-PTS。
#       帮扶码（無可幫扶技能不生成、重置舊碼失效）、預覽、申請（自己、技能不符、已驗證、重複、引流）、
#       接受／拒絕／撤回／結束權限與狀態、幫扶者上限、待處理 7 天過期、留言只雙方且只限幫扶中、
#       幫扶成功（peer_review._to_verified → 成功、積分、冪等）、派單避嫌 mentored／relation_blocked、注銷處理。
#       用真實 PostgreSQL；號碼 +86 199 0000 85xx，結束時清理。不調用真實模型。
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from pathpilot import account, auth, dispatch, main, mentoring, peer_review, points
from pathpilot.db import get_engine
from pathpilot.models import Mentorship, PointsLedger, SmsCode, User, UserSkillStatus

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000850{i}", f"+861990000850{i}") for i in range(1, 7)}
SK, SK2 = "A1-3", "B1-4"
Q = "?script=hans"


def _cleanup():
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_([e for _, e in PHONES.values()]))).scalars())
        s.execute(delete(Mentorship).where(Mentorship.note.like("测试%")))
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m85")))
        s.execute(delete(User).where(User.id.in_(ids)))
        s.commit()


def set_stage(uid: int, skill: str, stage: str):
    with get_engine().begin() as c:
        c.execute(insert(UserSkillStatus).values(user_id=uid, skill_code=skill, stage=stage)
                  .on_conflict_do_update(index_elements=["user_id", "skill_code"], set_={"stage": stage}))


@pytest.fixture()
def env(monkeypatch):
    """6 個登錄用戶；u1 為 A1-3、B1-4 已驗證的幫扶者。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m85"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m85-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    set_stage(uid["u1"], SK, "platform_verified")
    set_stage(uid["u1"], SK2, "employer_confirmed")
    yield {"h": h, "uid": uid}
    _cleanup()


def code_of(env, who="u1"):
    return client.get("/api/mentor/mine" + Q, headers=env["h"][who]).json()["code"]


def apply(env, who, code, skill=SK, note="测试：想学找错"):
    return client.post("/api/mentorships" + Q, json={"code": code, "skill_code": skill, "note": note},
                       headers=env["h"][who])


def act(env, who, mid, action):
    return client.post(f"/api/mentorships/{mid}/{action}" + Q, headers=env["h"][who])


def test_pure():
    c = mentoring.new_code()
    assert len(c) == 8 and all(ch in mentoring.CODE_ALPHABET for ch in c)
    assert mentoring.norm_code(" ab cd 23ef ") == "ABCD23EF"


def test_code_preview_apply(env):
    h = env["h"]
    assert client.get("/api/mentor/mine" + Q).status_code == 401
    me2 = client.get("/api/mentor/mine" + Q, headers=h["u2"]).json()
    assert me2["code"] is None and me2["mentor_skills"] == []
    assert client.post("/api/mentor/code/reset" + Q, headers=h["u2"]).status_code == 403
    code = code_of(env)
    assert len(code) == 8 and code_of(env) == code  # 穩定
    # 預覽
    assert client.get("/api/mentor/preview" + Q + f"&code={code}", headers=h["u1"]).json()["detail"]["code"] == "self"
    set_stage(env["uid"]["u2"], SK2, "platform_verified")  # u2 已驗證 B1-4 → 只能申請 A1-3
    pv = client.get("/api/mentor/preview" + Q + f"&code={code.lower()}", headers=h["u2"]).json()
    assert [s["code"] for s in pv["skills"]] == [SK] and pv["success_count"] == 0 and pv["full"] is False
    assert client.get("/api/mentor/preview" + Q + "&code=ZZZZZZZZ", headers=h["u2"]).status_code == 404
    # 申請：各種不合法
    assert apply(env, "u2", code, skill=SK2).json()["detail"]["code"] == "already_verified"
    assert apply(env, "u2", code, skill="A1-1").json()["detail"]["code"] == "bad_skill"
    assert apply(env, "u2", code, note="测试 加微信 abc12345").status_code == 400
    assert apply(env, "u1", code).json()["detail"]["code"] == "self"
    r = apply(env, "u2", code)
    assert r.status_code == 200, r.text
    m = r.json()["mentorship"]
    assert m["status"] == "pending" and m["role"] == "mentee" and m["messages"] == []
    assert apply(env, "u2", code).json()["detail"]["code"] == "dup"
    # 重置帮扶码：舊碼失效
    new = client.post("/api/mentor/code/reset" + Q, headers=h["u1"]).json()["code"]
    assert new != code and apply(env, "u3", code).status_code == 404 and apply(env, "u3", new).status_code == 200
    mine1 = client.get("/api/mentor/mine" + Q, headers=h["u1"]).json()
    assert len(mine1["as_mentor"]) == 2 and mine1["as_mentee"] == []
    assert mine1["as_mentor"][0]["mentee_stage_name"]  # 幫扶者看得到對方進度


def test_flow_limits_messages(env):
    h, code = env["h"], code_of(env)
    mid = apply(env, "u2", code).json()["mentorship"]["id"]
    # 權限：申請人不能接受；第三人看不到
    assert act(env, "u2", mid, "accept").status_code == 403
    assert client.get(f"/api/mentorships/{mid}" + Q, headers=h["u3"]).status_code == 404
    assert act(env, "u1", mid, "nope").status_code == 404
    # 待處理時不能留言
    assert client.post(f"/api/mentorships/{mid}/messages" + Q, json={"body": "你好"}, headers=h["u2"]).status_code == 409
    assert act(env, "u1", mid, "accept").json()["mentorship"]["status"] == "active"
    assert act(env, "u2", mid, "cancel").status_code == 409
    # 留言
    r = client.post(f"/api/mentorships/{mid}/messages" + Q, json={"body": "请问怎么找手指错误"}, headers=h["u2"])
    assert r.status_code == 200 and r.json()["messages"][0]["mine"] is True
    assert client.post(f"/api/mentorships/{mid}/messages" + Q, json={"body": "加我微信 abc12345"},
                       headers=h["u1"]).status_code == 400
    assert client.post(f"/api/mentorships/{mid}/messages" + Q, json={"body": "  "}, headers=h["u1"]).status_code == 400
    d = client.get(f"/api/mentorships/{mid}" + Q, headers=h["u1"]).json()["mentorship"]
    assert d["role"] == "mentor" and d["messages"][0]["mine"] is False
    assert client.post(f"/api/mentorships/{mid}/messages" + Q, json={"body": "x"}, headers=h["u3"]).status_code == 404
    # M10-6（2026-12-04）越權補測：第三人不能結束、撤回、接受別人的幫扶
    for a in ("end", "cancel", "accept", "decline"):
        assert act(env, "u3", mid, a).status_code == 404, a
    # 上限：進行中 3 個
    ids = {who: apply(env, who, code).json()["mentorship"]["id"] for who in ("u3", "u4", "u5")}
    for who in ("u3", "u4"):
        assert act(env, "u1", ids[who], "accept").status_code == 200
    m5 = ids["u5"]  # 滿 3 個前已申請的待處理
    assert apply(env, "u6", code).json()["detail"]["code"] == "mentor_full"
    assert act(env, "u1", m5, "accept").json()["detail"]["code"] == "mentor_full"
    # 結束一段後可接受；拒絕、撤回
    assert act(env, "u2", mid, "end").json()["mentorship"]["status"] == "ended"
    assert client.post(f"/api/mentorships/{mid}/messages" + Q, json={"body": "再见"}, headers=h["u2"]).status_code == 409
    assert act(env, "u1", m5, "accept").status_code == 200
    assert act(env, "u1", ids["u3"], "end").json()["mentorship"]["status"] == "ended"  # 幫扶者也可結束
    m6 = apply(env, "u2", code, skill=SK2).json()["mentorship"]["id"]
    assert act(env, "u1", m6, "decline").json()["mentorship"]["status"] == "declined"
    m7 = apply(env, "u2", code, skill=SK2).json()["mentorship"]["id"]
    assert act(env, "u2", m7, "cancel").json()["mentorship"]["status"] == "cancelled"
    # 待處理 7 天過期
    m8 = apply(env, "u2", code, skill=SK2).json()["mentorship"]["id"]
    with get_engine().begin() as c:
        c.execute(update(Mentorship).where(Mentorship.id == m8).values(
            created_at=mentoring.now() - timedelta(days=mentoring.PENDING_DAYS + 1)))
    mine = client.get("/api/mentor/mine" + Q, headers=h["u2"]).json()
    assert {i["id"]: i["status"] for i in mine["as_mentee"]}[m8] == "expired"
    assert act(env, "u1", m8, "accept").status_code == 409


def test_success_and_relation(env):
    h, uid, code = env["h"], env["uid"], code_of(env)
    mid = apply(env, "u2", code).json()["mentorship"]["id"]
    with get_engine().begin() as c:  # 待處理不算幫扶過
        assert mentoring.mentored(c, uid["u1"], uid["u2"]) is False
    act(env, "u1", mid, "accept")
    with get_engine().begin() as c:
        assert mentoring.mentored(c, uid["u2"], uid["u1"]) is True
        assert dispatch.relation_blocked(c, uid["u1"], uid["u2"]) is True
        assert dispatch.relation_blocked(c, uid["u1"], uid["u3"]) is False
    # 被幫扶者平台初評 → 平台驗證：計成功、自動結束、幫扶者得分
    set_stage(uid["u2"], SK, "platform_initial")
    with get_engine().begin() as c:
        bal0 = points.balance(c, uid["u1"])
        chg = peer_review._to_verified(c, uid["u2"], SK, {"before": "platform_initial"})
        assert chg["after"] == "platform_verified"
        assert mentoring.on_verified(c, uid["u2"], SK) == 0  # 冪等：已不在進行中
        assert points.balance(c, uid["u1"]) == bal0 + mentoring.SUCCESS_POINTS
        assert mentoring.success_count(c, uid["u1"]) == 1
    d = client.get(f"/api/mentorships/{mid}" + Q, headers=h["u2"]).json()["mentorship"]
    assert d["status"] == "succeeded"
    pts = client.get("/api/me/points" + Q, headers=h["u1"]).json()
    assert pts["points"]["items"][0]["label"] == "帮扶成功"
    assert client.get("/api/mentor/preview" + Q + f"&code={code}", headers=h["u3"]).json()["success_count"] == 1
    with get_engine().begin() as c:  # 結束後仍避嫌
        assert dispatch.relation_blocked(c, uid["u2"], uid["u1"]) is True


def test_account_delete(env):
    h, uid, code = env["h"], env["uid"], code_of(env)
    mid = apply(env, "u2", code).json()["mentorship"]["id"]
    act(env, "u1", mid, "accept")
    client.post(f"/api/mentorships/{mid}/messages" + Q, json={"body": "你好"}, headers=h["u1"])
    pend = apply(env, "u3", code).json()["mentorship"]["id"]
    with get_engine().begin() as c:
        st = account.delete_account(c, uid["u1"])
    assert st["mentorships_ended"] == 2 and st["mentor_messages"] == 1
    d = client.get(f"/api/mentorships/{mid}" + Q, headers=h["u2"]).json()["mentorship"]
    assert d["status"] == "ended" and d["other_gone"] is True and d["messages"] == []
    assert client.get(f"/api/mentorships/{pend}" + Q, headers=h["u3"]).json()["mentorship"]["status"] == "ended"
    with get_engine().begin() as c:
        assert c.execute(select(PointsLedger.id).where(PointsLedger.user_id == uid["u1"])).first() is None
