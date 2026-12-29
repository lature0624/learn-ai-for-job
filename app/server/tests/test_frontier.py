# 用途：M17-4「前沿」頁接口（2026-12-29）：分組、新詞過濾、原句挑選（隱藏、聯絡方式、中文優先）、沒有快照時為空、技能頁更新日期。
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert

from pathpilot import frontier as f
from pathpilot import main, radar
from pathpilot.db import get_engine
from pathpilot.models import RadarItem, RadarWeek
from pathpilot.opportunity import qhash

W = date(2099, 1, 5)


def ev(q, market="美國", key="k1"):
    return {"key": key, "market": market, "company": "某公司", "title": "t", "quote": q}


def item(name, state, kind="term", firms=9, **kw):
    return {"week": W, "kind": kind, "route": "*", "name": name, "jobs": firms, "firms": firms, "quotes": 3, "jobs_28": firms, "markets": {"美國": 5, "香港": 4}, "routes": {"D": 3, "A": 5},
            "evidence": [ev("Build AI agents for clients every day")], "codes": [], "state": state, "state_since": W, "low_weeks": 0, "is_new": False, "trend": None} | kw


@pytest.fixture()
def conn():
    with get_engine().connect() as c:
        t = c.begin()
        yield c
        t.rollback()


def test_words_complete():
    assert set(f.WHAT) == set(radar.TERMS)


def test_groups(conn, monkeypatch):
    monkeypatch.setattr(f.signals, "recent", lambda c: [])
    conn.execute(insert(RadarWeek).values(week=W, as_of=W, collect_from=W, jobs={}, jobs_28={}))
    rows = [item("AI 智能體", "formal", firms=90, codes=["D1-2"]), item("Veo", "trial"), item("LoRA 微調", "ready"), item("Midjourney", "retire", codes=["A1-1"]), item("Figma", "formal", trend="up"),
            item("opencode", "watch", "word", is_new=True), item("dfm", "watch", "word", is_new=True, evidence=[ev("PCB layout and DFM review")]),
            item("vs code", "watch", "word", is_new=True), item("bases vectorielles vector db", "watch", "word", is_new=True), item("oldword", "watch", "word")]
    conn.execute(insert(RadarItem), rows)
    d = f.view(conn)
    g = {k: [x["name"] for x in v] for k, v in d["groups"].items()}
    assert g == {"fresh": ["opencode"], "tools": [], "early": ["Veo"], "up": ["Figma"], "top": ["AI 智能體"], "gap": ["LoRA 微調"], "retire": ["Midjourney"]}
    top = d["groups"]["top"][0]
    assert top["skills"][0]["code"] == "D1-2" and top["routes"] == ["A", "D"] and top["markets"] == 2 and "某公司" not in str(d) and "k1" not in str(d)


def test_quote():
    zh, en = ev("熟練使用智能體框架，能獨立做項目", "中國內地", "k2"), ev("Hands on experience with agent frameworks")
    assert f.pick_quote([en, zh], set())["market"] == "中國內地"
    assert f.pick_quote([en, zh], {("k2", "*")})["market"] == "美國"
    assert f.pick_quote([en], {("k1", qhash(en["quote"]))}) is None
    for bad in ("發簡歷到 hr@a.com", "Call +852 6123 4567 now", "加微信詳談"):
        assert f.pick_quote([ev(bad)], set()) is None
    assert f.pick_quote([ev("ck Record: shipping AI agents")], set())["text"].startswith("…Record")
    assert len(f.pick_quote([ev("長" * 500)], set())["text"]) == f.QUOTE_MAX + 1


def test_empty_and_api(conn):
    conn.execute(delete(RadarWeek))
    assert f.view(conn) == {"week": None, "groups": {k: [] for k in ("fresh", "tools", "early", "up", "top", "gap", "retire")}}
    c = TestClient(main.app)
    r = c.get("/api/frontier?script=hans")
    assert r.status_code == 200 and set(r.json()) >= {"week", "groups"}
    d = c.get("/api/skills/A1-1").json()
    d = d.get("skill") or d
    assert d["updated_on"] is None or d["updated_on"].startswith("20")
