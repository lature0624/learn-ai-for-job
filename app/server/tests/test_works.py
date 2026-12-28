# 用途：M21 作品發佈與點評、學生基本信息測試（2026-12-28）：默認不公開、缺技能或說明不能發、先審後公開、署名、點評、
#       改內容重審、審核途中改內容不放行、管理員處理過的不自動恢復、取消發佈和刪除連帶清理、越權、注銷。不調真實模型。
from __future__ import annotations

from sqlalchemy import func, select, update

from pathpilot import community, mentoring, profile
from pathpilot.db import get_engine
from pathpilot.models import CommunityPost, CommunityReply, CommunityReport, ProfileBasic, UserSkillStatus
from test_community import SK, client, env  # noqa: F401  共用登錄夾具和假審核

Q = "?script=hans"
WORK = {"kind": "portfolio", "name": "海报", "url": "https://example.com/p", "summary": "我负责排版和配色，用在社团招新", "skill_code": SK}


def _add(h, **kw) -> int:
    r = client.post("/api/profile/entries" + Q, json=WORK | kw, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["item"]["id"]


def _pub(h, pid, **kw):
    return client.post(f"/api/profile/entries/{pid}/publish{Q}", json=kw, headers=h)


def _mine(h, pid):
    return next(x for x in client.get("/api/profile" + Q, headers=h).json()["portfolio"] if x["id"] == pid)


def _feed(h=None):
    return [x for x in client.get("/api/community/posts?script=hans&kind=work", headers=h or {}).json()["items"] if x["url"].startswith("https://example.com/")]


def _set(post_id, **v):
    with get_engine().begin() as c:
        c.execute(update(CommunityPost).where(CommunityPost.id == post_id).values(**v))


def test_basic_and_steps(env) -> None:  # noqa: F811
    h = env["h"]["u1"]
    put = lambda **k: client.put("/api/profile/basic" + Q, json=k, headers=h)  # noqa: E731
    assert client.put("/api/profile/basic" + Q, json={}).status_code == 401
    d = client.get("/api/profile" + Q, headers=h).json()
    assert d["basic"]["nickname"] == "" and [x["done"] for x in d["steps"]] == [False] * 4
    for bad, code in (({"nickname": "字" * 21}, "bad_nickname"), ({"intro": "字" * 201}, "bad_intro"), ({"seeking": "x"}, "bad_seeking"), ({"intro": "加微信 abc12345"}, "ad")):
        r = put(**bad)
        assert r.status_code == 400 and r.json()["detail"]["code"] == code, r.text
    assert put(nickname=" 小 林 ", city="广州", seeking="intern", intro="会做海报").json()["basic"]["seeking_name"] == "找实习"
    assert put(nickname="小林", seeking="campus").json()["basic"] == {"nickname": "小林", "city": "", "seeking": "campus", "intro": "", "seeking_name": "找校招"}
    _add(h)
    assert [x["done"] for x in client.get("/api/profile" + Q, headers=h).json()["steps"]] == [True, False, True, False]
    with get_engine().begin() as c:  # 僱主視角跟隨同一個開關
        assert profile.for_employer(c, env["uid"]["u1"]) is None
        profile.set_employer_visible(c, env["uid"]["u1"], True)
        assert profile.for_employer(c, env["uid"]["u1"])["basic"]["nickname"] == "小林"


def test_publish_and_comment(env) -> None:  # noqa: F811
    h, h2 = env["h"]["u1"], env["h"]["u2"]
    pid = _add(h)
    assert _mine(h, pid)["post"] is None and _feed() == []  # 默認不公開
    assert _pub(h2, pid).status_code == 404 and client.post(f"/api/profile/entries/{pid}/publish", json={}).status_code == 401
    assert _pub(h, _add(h, skill_code="")).json()["detail"]["code"] == "no_skill"
    assert _pub(h, _add(h, summary="太短")).json()["detail"]["code"] == "short_note"
    assert _pub(h, pid, sign=True).json()["detail"]["code"] == "no_nickname"
    client.put("/api/profile/basic" + Q, json={"nickname": "小林"}, headers=h)
    assert _pub(h, pid, sign=True).status_code == 200
    assert _pub(h, pid).json()["detail"]["code"] == "published"
    x = _feed()[0]
    assert (x["title"], x["url"], x["author"], x["kind_name"], x["mine"]) == ("海报", WORK["url"], "小林", "作品", False)
    assert not {"user_id", "entry_id"} & set(x)
    assert client.post(f"/api/community/posts/{x['id']}/replies{Q}", json={"body": "标题再大一点"}, headers=h2).status_code == 200
    assert _mine(h, pid)["post"]["replies"] == 1
    assert client.post("/api/community/posts" + Q, json={"skill_code": SK, "kind": "work", "title": "直接发作品", "body": "不经过我的作品发布"}, headers=h2).status_code == 400
    p2 = _add(h2)
    _pub(h2, p2)
    assert next(i for i in _feed() if i["id"] != x["id"])["author"] == ""  # 默認不署名


def test_flagged_and_edit_recheck(env, monkeypatch) -> None:  # noqa: F811
    h = env["h"]["u1"]
    ok, bad = env["verdict"]["v"], {"ok": False, "category": "ad", "reason": "广告"}
    env["verdict"]["v"] = bad
    pid = _add(h)
    pub = _pub(h, pid).json()["post"]["id"]
    assert _feed() == [] and _mine(h, pid)["post"]["status"] == "hidden"
    env["verdict"]["v"] = ok
    edit = lambda **k: client.put(f"/api/profile/entries/{pid}{Q}", json=WORK | k, headers=h)  # noqa: E731
    assert edit(name="新海报").status_code == 200 and _feed()[0]["title"] == "新海报"  # AI 判違規的，改後重審
    env["verdict"]["v"] = bad
    edit(name="新海报", url="https://example.com/ad")
    assert _feed() == []  # 已公開的改了鏈接也要重審
    assert edit(summary="短").json()["detail"]["code"] == "short_note"
    env["verdict"]["v"] = ok
    for st, why in (("removed", "admin"), ("hidden", "reports")):  # 人工或舉報處理過的不自動恢復
        _set(pub, status=st, hide_reason=why)
        edit(name="再改" + why)
        assert _mine(h, pid)["post"]["status"] == st and _feed() == []

    _set(pub, status="pending", hide_reason="", ai_check=None)

    def swap(content):  # 審核期間作者換了鏈接
        _set(pub, url="https://example.com/swapped")
        return ok
    with get_engine().begin() as c:
        assert community.moderate_one(c, "post", pub, swap) == "skipped"
    assert _mine(h, pid)["post"]["status"] == "pending" and _feed() == []


def test_unpublish_delete_and_account(env, tmp_path) -> None:  # noqa: F811
    from pathpilot import account
    h, h2, uid = env["h"]["u1"], env["h"]["u2"], env["uid"]["u1"]
    a, b = _add(h), _add(h)
    pa, pb = (_pub(h, x).json()["post"]["id"] for x in (a, b))
    for p in (pa, pb):
        client.post(f"/api/community/posts/{p}/replies{Q}", json={"body": "不错"}, headers=h2)
        assert client.post(f"/api/community/post/{p}/report{Q}", json={"reason": "ad"}, headers=h2).status_code == 200
    n = lambda m, cond: _count(m, cond)  # noqa: E731
    assert client.delete(f"/api/profile/entries/{a}/publish{Q}", headers=h2).status_code == 404
    assert client.delete(f"/api/profile/entries/{a}/publish{Q}", headers=h).json() == {"ok": True}
    assert _mine(h, a)["post"] is None and client.delete(f"/api/profile/entries/{a}/publish{Q}", headers=h).status_code == 404
    assert client.delete(f"/api/profile/entries/{b}{Q}", headers=h).json() == {"ok": True}  # 刪作品＝帖子和點評一起刪
    assert n(CommunityPost, CommunityPost.id.in_([pa, pb])) == n(CommunityReply, CommunityReply.post_id.in_([pa, pb])) == 0
    assert n(CommunityReport, CommunityReport.target_id.in_([pa, pb])) == 0
    client.put("/api/profile/basic" + Q, json={"nickname": "小林"}, headers=h)
    _pub(h, a)
    with get_engine().begin() as c:
        account.delete_account(c, uid, tmp_path)
    assert n(ProfileBasic, ProfileBasic.user_id == uid) == n(CommunityPost, CommunityPost.user_id == uid) == 0


def test_mentor_unlock(env) -> None:  # noqa: F811
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    look = lambda: client.get("/api/mentor/mine" + Q, headers=h).json()["unlock"]  # noqa: E731
    assert look() == {"step": 0, "code": "", "name": ""}
    for code, stage, n, step in (("A1-1", "passed_1", 1, 1), (SK, "platform_initial", 2, 2)):
        with get_engine().begin() as c:
            c.execute(UserSkillStatus.__table__.insert().values(user_id=uid, skill_code=code, stage=stage, passed_count=n))
        assert (look()["step"], look()["code"]) == (step, code)  # 最接近的排前
    with get_engine().begin() as c:
        c.execute(update(UserSkillStatus).where(UserSkillStatus.user_id == uid, UserSkillStatus.skill_code == SK).values(stage="platform_verified"))
        assert mentoring.unlock(c, uid) is None
    assert look() is None and client.get("/api/mentor/mine" + Q, headers=h).json()["code"]


def _count(model, cond) -> int:
    with get_engine().connect() as c:
        return c.execute(select(func.count()).select_from(model).where(cond)).scalar_one()
