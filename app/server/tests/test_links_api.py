# 用途：M5-2 學習鏈接接口測試（2026-12-01）：PRD F-LNK-1/2/3/5。
#       列表（分區、我的票、權限、不下發貢獻者 id）、新增（平台初評權限、欄位、引流、白名單、查重、每日上限）、
#       加入目標、投票（目標資格、自己的鏈接、可改可撤、已驗證權重 2）、看過（登錄才記）、舉報（一次、達 3 人隱藏）。
#       用真實 PostgreSQL；號碼 +86 199 0000 52xx、鏈接 BV1m52test*，結束時清理。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import auth, links, main
from pathpilot.db import get_engine
from pathpilot.models import LearnLink, LinkView, LinkVote, SmsCode, User, UserSkillStatus

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000520{i}", f"+861990000520{i}") for i in range(1, 6)}
SK = "A1-3"
BV = "https://www.bilibili.com/video/BV1m52test"


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(LearnLink).where(LearnLink.url.like("%BV1m52test%")))
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m52")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    """5 個登錄用戶：u1 平台初評（可新增）、u2 平台驗證、u3／u4／u5 未開始。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m52"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m52-{key}", "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    with get_engine().begin() as c:
        for key, stage in (("u1", "platform_initial"), ("u2", "platform_verified")):
            c.execute(UserSkillStatus.__table__.insert().values(user_id=uid[key], skill_code=SK, stage=stage))
    yield {"h": h, "uid": uid}
    _cleanup()


def body(n, **kw):
    return {"url": f"{BV}{n}/?spm_id_from=x", "title": f"Midjourney 参数入门 {n}", "lang": "zh",
            "duration_sec": 900, "is_free": True, "reason": "讲清楚了 --ar 和 --stylize 的用法，例子多"} | kw


def add(env, n, who="u1", **kw):
    return client.post(f"/api/skills/{SK}/links?script=hans", json=body(n, **kw), headers=env["h"][who])


def lst(env, who=None):
    r = client.get(f"/api/skills/{SK}/links?script=hans", headers=env["h"][who] if who else {})
    assert r.status_code == 200
    return r.json()


def _mine(d):
    return [x for sec in d["sections"].values() for x in sec if "BV1m52test" in x["url"]]


def test_list_anonymous_and_unknown_skill(env):
    d = lst(env)
    assert d["perm"]["logged_in"] is False and d["perm"]["can_add"] is False
    assert set(d["sections"]) == {"new", "main", "sunk"} and len(d["platforms"]) == 7
    assert client.get("/api/skills/ZZ-9/links").status_code == 404


def test_add_permission_and_validation(env):
    r = add(env, 1, who="u3")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "no_permission"
    assert add(env, 1, title="短").json()["detail"]["code"] == "bad_title"
    assert add(env, 1, reason="很好").json()["detail"]["code"] == "bad_reason"
    assert add(env, 1, lang="fr").json()["detail"]["code"] == "bad_lang"
    assert add(env, 1, duration_sec=30).json()["detail"]["code"] == "bad_duration"
    r = add(env, 1, url="https://example.com/v/1")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "not_video_platform"
    r = add(env, 1, reason="讲得很清楚，私信领取全套资料，加V：abc12345")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ad_text"
    r = add(env, 1)
    assert r.status_code == 200, r.text
    link = r.json()["link"]
    assert link["url"] == f"{BV}1" and link["platform"] == "bilibili"
    # 查重：手機版同一視頻 → 409；平台驗證者也可新增
    r = add(env, 1, who="u2", url=f"https://m.bilibili.com/video/BV1m52test1")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate"
    assert add(env, 2, who="u2").status_code == 200
    # 列表：在新推薦區，不下發貢獻者 id，mine 標記正確
    d = lst(env, "u1")
    items = {x["url"]: x for x in _mine(d)}
    assert items[f"{BV}1"]["section"] == "new" and items[f"{BV}1"]["mine"] is True
    assert items[f"{BV}2"]["mine"] is False and "user_id" not in items[f"{BV}1"]
    assert d["perm"]["can_add"] is True


def test_daily_limit(env, monkeypatch):
    monkeypatch.setattr(links, "DAILY_ADD_LIMIT", 2)
    assert add(env, 1).status_code == 200 and add(env, 2).status_code == 200
    r = add(env, 3)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "daily_limit"


def test_vote_rules_and_weight(env):
    lid = add(env, 1).json()["link"]["id"]
    vote = lambda who, v: client.post(f"/api/links/{lid}/vote", json={"value": v}, headers=env["h"][who])  # noqa: E731
    assert client.post(f"/api/links/{lid}/vote", json={"value": 1}).status_code == 401
    r = vote("u3", 1)  # 未加入目標
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_in_goal"
    assert vote("u1", 1).json()["detail"]["code"] == "own_link"
    # 加入目標後可投；目標路線含該技能路線也算
    g = client.put(f"/api/skills/{SK}/goal", json={"in_goal": True}, headers=env["h"]["u3"])
    assert g.status_code == 200 and g.json()["perm"]["can_vote"] is True
    assert client.put("/api/me/prefs", json={"routes": ["A"], "region": "mainland"}, headers=env["h"]["u2"]).status_code == 200
    r = vote("u3", 1)
    assert r.status_code == 200 and r.json()["weight"] == 1 and r.json()["up"] == 1
    r = vote("u2", -1)  # 平台驗證 → 權重 2
    assert r.json()["weight"] == 2 and (r.json()["up"], r.json()["down"]) == (1, 1)
    # 可改可撤
    assert vote("u3", -1).json()["down"] == 2
    assert vote("u3", 0).json()["down"] == 1
    assert vote("u3", 5).status_code == 400
    with get_engine().begin() as c:
        rows = {r.user_id: (r.value, r.weight) for r in c.execute(select(LinkVote.user_id, LinkVote.value, LinkVote.weight)
                                                                    .where(LinkVote.link_id == lid))}
    assert rows == {env["uid"]["u2"]: (-1, 2)}
    assert [x["my_vote"] for x in _mine(lst(env, "u2"))] == [-1]
    # 移出目標後不能再投（u3 路線未選）
    client.put(f"/api/skills/{SK}/goal", json={"in_goal": False}, headers=env["h"]["u3"])
    assert vote("u3", 1).status_code == 403


def test_view_records_only_logged_in(env):
    lid = add(env, 1).json()["link"]["id"]
    r = client.post(f"/api/links/{lid}/view")
    assert r.status_code == 200 and r.json()["recorded"] is False and r.json()["url"] == f"{BV}1"
    for _ in range(2):
        assert client.post(f"/api/links/{lid}/view", headers=env["h"]["u3"]).json()["recorded"] is True
    with get_engine().begin() as c:
        n = c.execute(select(LinkView.user_id).where(LinkView.link_id == lid)).all()
    assert len(n) == 1
    assert _mine(lst(env))[0]["views"] == 1
    assert client.post("/api/links/999999999/view").status_code == 404


def test_report_threshold_hides(env):
    lid = add(env, 1).json()["link"]["id"]
    rep = lambda who, reason="ad": client.post(f"/api/links/{lid}/report", json={"reason": reason}, headers=env["h"][who])  # noqa: E731
    assert rep("u1").json()["detail"]["code"] == "own_link"
    assert rep("u2", "spam").status_code == 400
    assert rep("u2").json() == {"id": lid, "reported": True, "hidden": False}
    assert rep("u2").status_code == 409
    assert _mine(lst(env, "u2"))[0]["reported"] is True
    assert rep("u3", "dead").json()["hidden"] is False
    assert rep("u4", "off_topic").json()["hidden"] is True
    with get_engine().begin() as c:
        st = c.execute(select(LearnLink.status, LearnLink.hide_reason).where(LearnLink.id == lid)).one()
    assert tuple(st) == ("hidden", "reports")
    # 隱藏後不在列表、不能投票／點開；貢獻者能看到「审核中」
    assert _mine(lst(env)) == []
    assert client.post(f"/api/links/{lid}/view").status_code == 404
    hid = lst(env, "u1")["mine_hidden"]
    assert [(x["id"], x["status_name"]) for x in hid] == [(lid, "审核中")]
    assert rep("u5").status_code == 404


def test_set_goal_keeps_stage(env):
    with get_engine().begin() as c:
        c.execute(update(UserSkillStatus).where(UserSkillStatus.user_id == env["uid"]["u1"]).values(passed_count=2))
    r = client.put(f"/api/skills/{SK}/goal", json={"in_goal": True}, headers=env["h"]["u1"])
    assert r.status_code == 200
    with get_engine().begin() as c:
        row = c.execute(select(UserSkillStatus.stage, UserSkillStatus.passed_count, UserSkillStatus.in_goal)
                        .where(UserSkillStatus.user_id == env["uid"]["u1"], UserSkillStatus.skill_code == SK)).one()
    assert tuple(row) == ("platform_initial", 2, True)
    assert client.put("/api/skills/ZZ-9/goal", json={"in_goal": True}, headers=env["h"]["u1"]).status_code == 404


# ---- M5-5（2026-12-02）：收藏與貢獻積分流水（F-LNK-6） ----
def _ledger(uid):
    from pathpilot.models import PointsLedger
    with get_engine().begin() as c:
        return [(r.kind, r.delta) for r in c.execute(select(PointsLedger.kind, PointsLedger.delta)
                                                      .where(PointsLedger.user_id == uid).order_by(PointsLedger.id))]


def test_upvote_points_no_farming(env):
    lid = add(env, 1).json()["link"]["id"]
    vote = lambda who, v: client.post(f"/api/links/{lid}/vote", json={"value": v}, headers=env["h"][who])  # noqa: E731
    client.put(f"/api/skills/{SK}/goal", json={"in_goal": True}, headers=env["h"]["u3"])
    assert vote("u3", 1).status_code == 200
    assert vote("u3", 1).status_code == 200  # 重複點讚不重複記分
    assert _ledger(env["uid"]["u1"]) == [("link_upvote", 1)]
    vote("u3", -1)  # 改踩 → 撤銷
    vote("u3", 0)
    vote("u3", 1)  # 再讚 → 補回
    assert _ledger(env["uid"]["u1"]) == [("link_upvote", 1), ("link_upvote", -1), ("link_upvote", 1)]
    # 已驗證者點讚權重 2 但積分仍 +1；點踩不記分
    client.put("/api/me/prefs", json={"routes": ["A"], "region": "mainland"}, headers=env["h"]["u2"])
    assert vote("u2", 1).json()["weight"] == 2
    with get_engine().begin() as c:
        from pathpilot import points
        assert points.balance(c, env["uid"]["u1"]) == 2
    assert _ledger(env["uid"]["u3"]) == [] and _ledger(env["uid"]["u2"]) == []


def test_favorite_and_points(env):
    lid = add(env, 1).json()["link"]["id"]
    fav = lambda who, on: client.post(f"/api/links/{lid}/favorite", json={"on": on}, headers=env["h"][who])  # noqa: E731
    assert client.post(f"/api/links/{lid}/favorite", json={"on": True}).status_code == 401
    r = fav("u4", True)  # 收藏不需加入目標
    assert r.status_code == 200 and r.json() == {"id": lid, "my_fav": True, "favs": 1}
    assert fav("u4", True).json()["favs"] == 1
    r = fav("u1", True)  # 可收藏自己的鏈接，但不記分
    assert r.json()["favs"] == 2
    assert _ledger(env["uid"]["u1"]) == [("link_favorite", 1)]
    x = _mine(lst(env, "u4"))[0]
    assert x["my_fav"] is True and x["favs"] == 2
    assert _mine(lst(env))[0]["my_fav"] is False
    m = client.get("/api/me/favorites?script=hans", headers=env["h"]["u4"]).json()["items"]
    assert [(i["id"], i["skill_code"], i["platform_name"]) for i in m] == [(lid, SK, "B站")]
    assert fav("u4", False).json() == {"id": lid, "my_fav": False, "favs": 1}
    assert _ledger(env["uid"]["u1"]) == [("link_favorite", 1), ("link_favorite", -1)]
    assert client.get("/api/me/favorites", headers=env["h"]["u4"]).json()["items"] == []
    assert client.post("/api/links/999999999/favorite", json={"on": True}, headers=env["h"]["u4"]).status_code == 404
    # 鏈接隱藏後：我的收藏不列、不能再收藏，已得分不扣
    fav("u5", True)
    with get_engine().begin() as c:
        c.execute(update(LearnLink).where(LearnLink.id == lid).values(status="hidden"))
    assert client.get("/api/me/favorites", headers=env["h"]["u5"]).json()["items"] == []
    assert fav("u5", False).status_code == 404
    assert sum(d for _, d in _ledger(env["uid"]["u1"])) == 1


def test_contributor_deleted_no_points(env):
    lid = add(env, 1).json()["link"]["id"]
    with get_engine().begin() as c:
        c.execute(update(LearnLink).where(LearnLink.id == lid).values(user_id=None))  # 等同貢獻者已注銷
    assert client.post(f"/api/links/{lid}/favorite", json={"on": True}, headers=env["h"]["u4"]).status_code == 200
    from pathpilot.models import PointsLedger
    with get_engine().begin() as c:
        assert c.execute(select(PointsLedger.id).where(PointsLedger.ref == f"link:{lid}")).all() == []
