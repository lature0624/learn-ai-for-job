# 用途：M8-4 學習小組後端測試（2026-12-02）：PRD 4.7 F-COM。
#       建組（技能、組名、引流攔截、每人 3 組上限）、邀請碼預覽／加入（大小寫空格、滿 5 人、重複加入、退出後重加）、
#       組長重置邀請碼、退出（轉組長、最後一人解散）、組內帖子只組員可見且不進公開列表／常見問題、非組員不能回覆舉報、
#       派單避嫌 shared_group／relation_blocked（含已退出）、帳號注銷按退出處理。
#       用真實 PostgreSQL；號碼 +86 199 0000 84xx，結束時清理。不調用真實模型。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import account, auth, budget, community, dispatch, groups, main
from pathpilot.db import get_engine
from pathpilot.models import SmsCode, StudyGroup, User

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000840{i}", f"+861990000840{i}") for i in range(1, 8)}
SK = "A1-3"
Q = "?script=hans"


def _cleanup():
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_([e for _, e in PHONES.values()]))).scalars())
        # 小組本身不隨用戶刪（組長置空），按測試組名前綴刪
        s.execute(delete(StudyGroup).where(StudyGroup.name.like("测试组%")))
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m84")))
        s.execute(delete(User).where(User.id.in_(ids)))
        s.commit()
    with get_engine().begin() as c:
        community.purge_orphan_reports(c)


@pytest.fixture()
def env(monkeypatch):
    """7 個登錄用戶；AI 預審換成假判斷（通過），預算放行。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    monkeypatch.setattr(community, "deepseek_moderate",
                        lambda content: {"ok": True, "category": "none", "reason": "正常", "tokens": 1, "model": "fake"})
    monkeypatch.setattr(budget, "check", lambda conn, purpose, now=None: {})
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m84"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m84-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    yield {"h": h, "uid": uid}
    _cleanup()


def mk(env, who="u1", name="测试组一", **kw):
    return client.post("/api/groups" + Q, json={"skill_code": SK, "name": name, "intro": "一起练"} | kw,
                       headers=env["h"][who])


def join(env, who, code):
    return client.post("/api/groups/join" + Q, json={"code": code}, headers=env["h"][who])


def test_pure():
    c = groups.new_code()
    assert len(c) == 8 and all(ch in groups.CODE_ALPHABET for ch in c)
    assert groups.norm_code(" ab cd 23ef ") == "ABCD23EF"
    assert groups.size_note(1) == "组队中，还差 2 人" and groups.size_note(5) == "已满员"
    assert groups.size_note(3) == "还可加入 2 人"


def test_create_join_leave(env):
    assert client.post("/api/groups" + Q, json={"skill_code": SK, "name": "测试组"}).status_code == 401
    assert mk(env, name="甲").json()["detail"]["code"] == "bad_name"
    assert mk(env, name="测试组 加微信 abc12345").status_code == 400
    assert mk(env, skill_code="ZZ-9").status_code == 404
    r = mk(env)
    assert r.status_code == 200, r.text
    g = r.json()["group"]
    assert g["members"] == 1 and g["is_owner"] and g["forming"] and g["size_note"] == "组队中，还差 2 人"
    gid, code = g["id"], g["invite_code"]
    # 預覽：不含邀請碼；非組員看詳情 404
    p = client.get(f"/api/groups/preview{Q}&code={code.lower()}", headers=env["h"]["u2"]).json()["group"]
    assert "invite_code" not in p and not p["joined"] and p["members"] == 1
    assert client.get(f"/api/groups/{gid}{Q}", headers=env["h"]["u2"]).status_code == 404
    # M10-6（2026-12-04）越權補測：非組員不能退組、重置邀請碼、看組內帖子列表
    assert client.post(f"/api/groups/{gid}/leave{Q}", headers=env["h"]["u2"]).status_code == 404
    assert client.post(f"/api/groups/{gid}/invite/reset{Q}", headers=env["h"]["u2"]).status_code == 404
    assert client.get(f"/api/community/posts{Q}&group={gid}", headers=env["h"]["u2"]).status_code == 404
    assert join(env, "u2", "XXXXXXXX").status_code == 404
    for i, who in enumerate(["u2", "u3", "u4", "u5"], start=2):
        r = join(env, who, " " + code.lower()[:4] + " " + code.lower()[4:])
        assert r.status_code == 200, r.text
        assert r.json()["group"]["members"] == i and not r.json()["group"]["is_owner"]
    assert join(env, "u2", code).json()["detail"]["code"] == "already"
    assert join(env, "u6", code).json()["detail"]["code"] == "full"
    # 重置邀請碼：只組長；舊碼失效
    assert client.post(f"/api/groups/{gid}/invite/reset{Q}", headers=env["h"]["u2"]).status_code == 403
    new = client.post(f"/api/groups/{gid}/invite/reset{Q}", headers=env["h"]["u1"]).json()["invite_code"]
    assert new != code
    # 組長退出 → 轉給最早加入的 u2；u6 用新碼加入
    assert client.post(f"/api/groups/{gid}/leave{Q}", headers=env["h"]["u1"]).json() == {"id": gid, "left": True,
                                                                                         "closed": False}
    assert client.get(f"/api/groups/{gid}{Q}", headers=env["h"]["u2"]).json()["group"]["is_owner"]
    assert join(env, "u6", code).status_code == 404
    assert join(env, "u6", new).status_code == 200
    # 退出後可重新加入
    assert join(env, "u1", new).json()["detail"]["code"] == "full"
    client.post(f"/api/groups/{gid}/leave{Q}", headers=env["h"]["u6"])
    assert join(env, "u1", new).status_code == 200
    mine = client.get("/api/groups/mine" + Q, headers=env["h"]["u1"]).json()
    assert [x["id"] for x in mine["items"]] == [gid]
    # 全部退出 → 解散，邀請碼失效
    for who in ["u1", "u2", "u3", "u4"]:
        assert not client.post(f"/api/groups/{gid}/leave{Q}", headers=env["h"][who]).json()["closed"]
    assert client.post(f"/api/groups/{gid}/leave{Q}", headers=env["h"]["u5"]).json()["closed"]
    assert join(env, "u7", new).status_code == 404
    assert client.get("/api/groups/mine" + Q, headers=env["h"]["u1"]).json()["items"] == []


def test_per_user_limit(env):
    codes = [mk(env, name=f"测试组{i}").json()["group"]["invite_code"] for i in range(3)]
    assert mk(env, name="测试组超").json()["detail"]["code"] == "too_many"
    other = mk(env, who="u2", name="测试组乙").json()["group"]["invite_code"]
    assert join(env, "u1", other).json()["detail"]["code"] == "too_many"
    assert len(codes) == 3


def test_group_posts_private(env):
    g = mk(env).json()["group"]
    gid = g["id"]
    join(env, "u2", g["invite_code"])
    # 非組員不能發到小組
    b = {"skill_code": "B1-4", "kind": "qa", "title": "组内提问标题", "body": "组内讨论的正文内容足够长", "group_id": gid}
    assert client.post("/api/community/posts" + Q, json=b, headers=env["h"]["u3"]).status_code == 404
    r = client.post("/api/community/posts" + Q, json=b, headers=env["h"]["u1"])
    assert r.status_code == 200, r.text
    pid = r.json()["post"]["id"]
    with get_engine().connect() as c:  # 技能取小組的
        assert community.get_post(c, env["uid"]["u1"], pid)["post"]["skill_code"] == SK
    # 組員看得到；非組員、未登錄看不到；公開列表、mine、常見問題都不含
    lst = client.get(f"/api/community/posts{Q}&group={gid}", headers=env["h"]["u2"]).json()
    assert [x["id"] for x in lst["items"]] == [pid] and lst["items"][0]["group_id"] == gid
    assert client.get(f"/api/community/posts{Q}&group={gid}", headers=env["h"]["u3"]).status_code == 404
    assert client.get(f"/api/community/posts{Q}&group={gid}").status_code == 401
    assert client.get(f"/api/community/posts/{pid}{Q}", headers=env["h"]["u2"]).status_code == 200
    assert client.get(f"/api/community/posts/{pid}{Q}", headers=env["h"]["u3"]).status_code == 404
    assert client.get(f"/api/community/posts/{pid}{Q}").status_code == 404
    pub = client.get(f"/api/community/posts{Q}&skill={SK}", headers=env["h"]["u1"]).json()["items"]
    assert pid not in [x["id"] for x in pub]
    assert pid not in [x["id"] for x in client.get(f"/api/community/posts{Q}&mine=true", headers=env["h"]["u1"]).json()["items"]]
    with get_engine().begin() as c:
        with pytest.raises(ValueError):
            community.admin_set_faq(c, pid, True)
    # 回覆、舉報：組員可，非組員 404
    assert client.post(f"/api/community/posts/{pid}/replies{Q}", json={"body": "我也想知道"},
                       headers=env["h"]["u3"]).status_code == 404
    r = client.post(f"/api/community/posts/{pid}/replies{Q}", json={"body": "我也想知道"}, headers=env["h"]["u2"])
    assert r.status_code == 200, r.text
    rid = r.json()["reply"]["id"]
    assert client.post(f"/api/community/reply/{rid}/report{Q}", json={"reason": "ad"},
                       headers=env["h"]["u3"]).status_code == 404
    assert client.post(f"/api/community/reply/{rid}/report{Q}", json={"reason": "ad"},
                       headers=env["h"]["u1"]).status_code == 200
    assert client.get(f"/api/groups/{gid}{Q}", headers=env["h"]["u2"]).json()["group"]["posts"] == 1
    # 退出後看不到
    client.post(f"/api/groups/{gid}/leave{Q}", headers=env["h"]["u2"])
    assert client.get(f"/api/community/posts/{pid}{Q}", headers=env["h"]["u2"]).status_code == 404


def test_relation_blocked_and_account_delete(env, tmp_path):
    u = env["uid"]
    g = mk(env).json()["group"]
    join(env, "u2", g["invite_code"])
    join(env, "u3", g["invite_code"])
    client.post(f"/api/groups/{g['id']}/leave{Q}", headers=env["h"]["u3"])
    with get_engine().connect() as c:
        assert dispatch.relation_blocked(c, u["u1"], u["u2"]) and dispatch.relation_blocked(c, u["u2"], u["u1"])
        assert dispatch.relation_blocked(c, u["u3"], u["u1"])  # 已退出仍避嫌
        assert not dispatch.relation_blocked(c, u["u1"], u["u4"])
        assert not groups.shared_group(c, u["u1"], u["u1"])
    # 組長注銷 → 轉給 u2
    with get_engine().begin() as c:
        st = account.delete_account(c, u["u1"], media_root=tmp_path)
    assert st["groups_left"] == 1
    with get_engine().connect() as c:
        assert groups.get(c, u["u2"], g["id"])["is_owner"]
