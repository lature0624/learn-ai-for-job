# 用途：M5-3 學習鏈接自動檢查測試（2026-12-01）：PRD F-LNK-5。
#       頁面標題簡介解析、失效判斷（404／平台失效頁／不確定）、抓頁只跟白名單跳轉、切題判斷（切題／不切題隱藏／
#       失敗計次 3 次停／預算暫停／用量記賬）、每週失效連續 2 次才標 dead、恢復取消 dead、後台恢復／移除、
#       接口新增後觸發後台判斷。假判斷器與假抓取，不調真實 DeepSeek、不訪問外網。鏈接 BV1m53test*，結束時清理。
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select

from pathpilot import budget, linkcheck, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import GenUsage, LearnLink, LinkReport, User

client = TestClient(main.app)
PHONES = ["+8619900005301", "+8619900005302", "+8619900005303"]


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.purpose == "links", GenUsage.ref.like("l%#topic"),
                                         GenUsage.model.like("fake%")))
        c.execute(delete(LearnLink).where(LearnLink.url.like("%BV1m53test%") | LearnLink.url.like("%v=m53test%")))
        c.execute(delete(User).where(User.phone.in_(PHONES)))


@pytest.fixture()
def db(monkeypatch):
    _cleanup()
    monkeypatch.setattr(budget, "check", lambda conn, purpose, now=None: {"level": "ok"})
    with get_engine().begin() as c:
        uids = [c.execute(User.__table__.insert().values(phone=p).returning(User.id)).scalar_one() for p in PHONES]
    yield {"uids": uids}
    _cleanup()


def _link(n, status="active", platform="bilibili", **kw):
    url = (f"https://www.bilibili.com/video/BV1m53test{n}" if platform == "bilibili"
           else f"https://www.youtube.com/watch?v=m53test{n:04d}")
    with get_engine().begin() as c:
        return c.execute(LearnLink.__table__.insert().values(
            skill_code="A1-3", user_id=None, url=url, url_norm=url.lower(), platform=platform,
            title=f"Midjourney 参数入门 {n}", lang="zh", duration_sec=600, is_free=True,
            reason="讲清楚了 --ar 的用法", status=status, **kw).returning(LearnLink.id)).scalar_one()


def _get(lid):
    with get_engine().connect() as c:
        return c.execute(select(LearnLink).where(LearnLink.id == lid)).mappings().one()


PAGE = ('<html><head><title>Midjourney 参数 10 分钟讲透_哔哩哔哩</title>'
        '<meta name="description" content="讲解 --ar、--stylize 的用法 &amp; 对比"></head></html>')


def ok_fetch(url):
    return {"status": 200, "final_url": url, "body": PAGE, "error": ""}


def judge_of(on_topic, seen=None):
    def j(text, skill, meta):
        if seen is not None:
            seen.append((text, skill, meta))
        return {"on_topic": on_topic, "reason": "测试理由", "tokens": 321, "model": "fake-ds"}
    return j


def bad_judge(text, skill, meta):
    raise RuntimeError("down")


# ---------- 純函數 ----------
def test_parse_meta():
    m = linkcheck.parse_meta(PAGE)
    assert m["title"].startswith("Midjourney 参数") and m["desc"] == "讲解 --ar、--stylize 的用法 & 对比"
    m = linkcheck.parse_meta('<meta property="og:title" content="OG 标题"><meta content="简介" property="og:description">')
    assert m == {"title": "OG 标题", "desc": "简介"}
    assert linkcheck.parse_meta("") == {"title": "", "desc": ""}


def test_classify_dead():
    c = linkcheck.classify_dead
    assert c("bilibili", {"status": 200, "final_url": "https://www.bilibili.com/video/BV1", "body": PAGE}) == "alive"
    assert c("bilibili", {"status": 404, "final_url": "x", "body": ""}) == "dead"
    assert c("youtube", {"status": 410, "final_url": "x", "body": ""}) == "dead"
    assert c("bilibili", {"status": 200, "final_url": "https://www.bilibili.com/404", "body": ""}) == "dead"
    assert c("bilibili", {"status": 200, "final_url": "u", "body": "啊叻？视频不见了"}) == "dead"
    assert c("youtube", {"status": 200, "final_url": "u", "body": '"playabilityStatus":{"status":"ERROR"'}) == "dead"
    for st in (0, 403, 429, 500, 503):  # 不確定不計數
        assert c("bilibili", {"status": st, "final_url": "u", "body": ""}) == "unknown"
    assert c("bilibili", {"status": 0, "final_url": "u", "body": "", "error": "redirect_offsite"}) == "unknown"


def test_fetch_refuses_offsite_redirect(monkeypatch):
    import httpx

    def handler(req):
        if req.url.host == "b23.tv":
            return httpx.Response(302, headers={"location": "https://evil.example.com/x"})
        raise AssertionError("不應訪問白名單外域名")
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    r = linkcheck.fetch("https://b23.tv/abc")
    assert r["error"] == "redirect_offsite" and r["status"] == 0


def test_fetch_follows_whitelist_redirect(monkeypatch):
    import httpx

    def handler(req):
        if req.url.host == "b23.tv":
            return httpx.Response(302, headers={"location": "https://www.bilibili.com/video/BV1x"})
        return httpx.Response(200, text=PAGE, headers={"content-type": "text/html; charset=utf-8"})
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    r = linkcheck.fetch("https://b23.tv/abc")
    assert r["status"] == 200 and r["final_url"].endswith("BV1x") and "Midjourney" in r["body"]


# ---------- 切題判斷 ----------
def test_topic_on_and_off(db):
    a, b = _link(1), _link(2)
    seen = []
    with get_engine().begin() as c:
        assert linkcheck.check_topic(c, a, judge_of(True, seen), ok_fetch) == "on_topic"
        assert linkcheck.check_topic(c, b, judge_of(False), ok_fetch) == "off_topic"
        assert linkcheck.check_topic(c, a, judge_of(False), ok_fetch) == "skipped"  # 已有結論不重判
    text, skill, meta = seen[0]
    assert "Midjourney 参数入门 1" in text and "B站" in text and skill["code"] == "A1-3"
    assert meta["title"].startswith("Midjourney 参数")  # 頁面標題送進判斷
    la, lb = _get(a), _get(b)
    assert la["status"] == "active" and la["ai_check"]["on_topic"] is True
    assert lb["status"] == "hidden" and lb["hide_reason"] == "off_topic" and lb["ai_check"]["reason"] == "测试理由"
    with get_engine().connect() as c:
        rows = c.execute(select(GenUsage).where(GenUsage.purpose == "links", GenUsage.ref.in_([f"l{a}#topic", f"l{b}#topic"]))).all()
    assert len(rows) == 2 and all(r.tokens == 321 and r.kind == "llm" for r in rows)


def test_topic_failure_retries_then_stops(db):
    a = _link(3)
    with get_engine().begin() as c:
        for i in range(linkcheck.TOPIC_MAX_TRIES):
            assert linkcheck.check_topic(c, a, bad_judge, ok_fetch) == "failed"
            assert _get(a)["status"] == "active"  # 失敗期間照常展示
        assert linkcheck.check_topic(c, a, judge_of(False), ok_fetch) == "skipped"  # 3 次後不再自動判
    assert _get(a)["ai_check"]["tries"] == 3
    with get_engine().begin() as c:
        c.execute(delete(GenUsage).where(GenUsage.ref == f"l{a}#topic"))


def test_topic_page_unavailable_still_judges(db):
    a = _link(4)
    seen = []
    with get_engine().begin() as c:
        assert linkcheck.check_topic(c, a, judge_of(True, seen),
                                     lambda u: {"status": 0, "final_url": u, "body": "", "error": "ConnectError"}) == "on_topic"
    assert seen[0][2] == {"title": "", "desc": ""}


def test_topic_budget_blocked(db, monkeypatch):
    a, b = _link(5), _link(6)

    def blocked(conn, purpose, now=None):
        assert purpose == "links"
        raise budget.BudgetBlocked(purpose, "near", "x")
    monkeypatch.setattr(budget, "check", blocked)
    st = linkcheck.run_topic(get_engine(), 50, judge_of(False), ok_fetch, only=[a, b])
    assert st.get("budget") == 1 and _get(a)["ai_check"] is None and _get(b)["ai_check"] is None


def test_run_topic_batch_skips_hidden(db):
    a, b = _link(7), _link(8, status="hidden")
    st = linkcheck.run_topic(get_engine(), 500, judge_of(True), ok_fetch, only=[a, b])
    assert st == {"on_topic": 1}
    assert _get(a)["ai_check"]["on_topic"] is True and _get(b)["ai_check"] is None


# ---------- 失效檢查 ----------
def test_dead_needs_two_consecutive(db):
    a = _link(9)
    dead = lambda u: {"status": 404, "final_url": u, "body": "", "error": ""}  # noqa: E731
    unk = lambda u: {"status": 503, "final_url": u, "body": "", "error": ""}  # noqa: E731
    with get_engine().begin() as c:
        assert linkcheck.check_dead_one(c, a, dead) == "dead"
    l = _get(a)
    assert l["dead_checks"] == 1 and l["dead"] is False and l["checked_at"] is not None and l["verified_at"] is None
    with get_engine().begin() as c:
        assert linkcheck.check_dead_one(c, a, unk) == "unknown"  # 不確定不清零也不加
        assert _get(a)["dead_checks"] == 1
        assert linkcheck.check_dead_one(c, a, dead) == "dead"
    assert _get(a)["dead"] is True and _get(a)["dead_checks"] == 2
    with get_engine().begin() as c:
        assert linkcheck.check_dead_one(c, a, ok_fetch) == "alive"  # 恢復可訪問
    assert _get(a)["dead"] is False and _get(a)["dead_checks"] == 0


def test_dead_intermittent_resets(db):
    a = _link(10)
    dead = lambda u: {"status": 404, "final_url": u, "body": "", "error": ""}  # noqa: E731
    with get_engine().begin() as c:
        linkcheck.check_dead_one(c, a, dead)
        linkcheck.check_dead_one(c, a, ok_fetch)
        linkcheck.check_dead_one(c, a, dead)
    assert _get(a)["dead"] is False and _get(a)["dead_checks"] == 1


def test_run_dead_weekly_window(db):
    now = linkcheck.now()
    a = _link(11, platform="youtube", checked_at=now - timedelta(days=2))  # 最近查過 → 跳過
    b = _link(12, platform="youtube", checked_at=now - timedelta(days=8))
    c_ = _link(13, platform="youtube")
    bili = _link(14)  # B站改由深圳端檢查，本機不請求
    seen = []

    def f(u):
        seen.append(u)
        return ok_fetch(u)
    linkcheck.run_dead(get_engine(), 1000, f, pause=0, only=[a, b, c_, bili])
    assert len(seen) == 2
    urls = {_get(x)["url"] for x in (b, c_)}
    assert urls <= set(seen) and _get(a)["url"] not in seen


# ---------- 後台處理與接口 ----------
@pytest.fixture()
def admin(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_TOKEN", SecretStr("test-admin-token-m53"))
    monkeypatch.setattr(s, "ADMIN_ALLOW_PROXY", False)
    return {"X-Admin-Token": "test-admin-token-m53", "X-Admin-Name": "pytest-m53"}


def test_admin_review(db, admin):
    a = _link(14)
    with get_engine().begin() as c:
        linkcheck.check_topic(c, a, judge_of(False), ok_fetch)
        c.execute(LinkReport.__table__.insert().values(link_id=a, user_id=db["uids"][0], reason="off_topic"))
    assert client.get("/api/admin/links", headers={"X-Admin-Token": "wrong"}).status_code == 403
    r = client.get("/api/admin/links?status=hidden", headers=admin)
    assert r.status_code == 200
    it = next(x for x in r.json()["items"] if x["id"] == a)
    assert it["hide_reason"] == "off_topic" and it["reports"][0]["reason"] == "off_topic"
    r = client.post(f"/api/admin/links/{a}/review", json={"action": "restore"}, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "active"
    l = _get(a)
    assert l["status"] == "active" and l["ai_check"]["by"] == "admin" and l["ai_check"]["on_topic"] is True
    with get_engine().begin() as c:
        assert linkcheck.check_topic(c, a, judge_of(False), ok_fetch) == "skipped"  # 不再被 AI 重判
        assert c.execute(select(LinkReport.resolved).where(LinkReport.link_id == a)).scalar_one() is True
    assert client.post(f"/api/admin/links/{a}/review", json={"action": "remove"}, headers=admin).json()["status"] == "removed"
    assert client.post(f"/api/admin/links/{a}/review", json={"action": "x"}, headers=admin).status_code == 422
    assert client.post("/api/admin/links/999999999/review", json={"action": "remove"}, headers=admin).status_code == 404


def test_add_triggers_background_check(db, monkeypatch):
    """接口新增後會排後台判斷（conftest 默認空操作，這裡換成記錄）。"""
    from pathpilot import auth, links

    called = []
    monkeypatch.setattr(linkcheck, "check_topic_bg", lambda lid: called.append(lid))
    monkeypatch.setattr(links, "add", lambda c, uid, code, *a: {"id": 4242, "status": "active"})
    monkeypatch.setattr(main.app, "dependency_overrides", {auth.current_user: lambda: type("U", (), {"id": 1})()})
    r = client.post("/api/skills/A1-3/links", json={"url": "https://www.bilibili.com/video/BV1m53testX",
                                                    "title": "t", "lang": "zh", "duration_sec": 600, "reason": "r"})
    assert r.status_code == 200 and called == [4242]
