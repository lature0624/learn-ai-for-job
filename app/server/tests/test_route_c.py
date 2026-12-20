# 用途：路線 C「AI 硬件與端側」測試（M13-5 入庫；2026-12-12 M15-1 正式開放）：
#       種子 C0 5 項＋C1 5 項（含作品證據）一律 open、0／1 層開放；用戶端詳情、技能樹、勳章牆、排行路線、學習鏈接、偏好均可用；
#       需實物的技能標「自備器材」；未開放機制（draft 技能、PENDING_ROUTES）仍有效。
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from pathpilot import honors, leaderboard, links, main, skill_seed, skills
from pathpilot.db import get_engine
from pathpilot.models import Skill

client = TestClient(main.app)
C = [s for s in skill_seed.SKILLS if s["route"] == "C"]


def _seed():
    with get_engine().begin() as c:
        skill_seed.seed(c)


def test_route_c_seed_is_open_and_valid():
    """C 路線 10 項全部開放，前置只指向 C 內技能；0、1 層開放，2、3 層即將開放。"""
    assert "C" in skill_seed.ROUTES and not skill_seed.PENDING_ROUTES
    codes = {s["code"] for s in C}
    assert len(C) == len(codes) == 10
    assert {s["tier"] for s in C} == {"C0", "C1"}
    for s in C:
        assert re.fullmatch(r"C[01]-\d", s["code"])
        assert s["status"] == "open" and s["combo_confirmed"], s["code"]
        assert s["jd_basis"] and s["rubric"] and s["evidence"] and s["learn_topics"] and s["verify_methods"]
        assert set(s["prereqs"]) <= codes and s["code"] not in s["prereqs"]
        assert all(k == k.lower() for k in s["match_keywords"]), s["code"]
    assert [t["is_open"] for t in skill_seed.tiers() if t["route"] == "C"] == [True, True, False, False]


def test_route_c_visible_to_users():
    """詳情 200、樹有 5＋5 項、勳章牆／排行路線含 C、學習鏈接可列；實物技能標自備器材。"""
    _seed()
    d = client.get("/api/skills/C0-1").json()
    assert d["status"] == "open" and d["route_name"] == "AI 硬件與端側" and "电路仿真" in client.get("/api/skills/C0-1", params={"script": "hans"}).json()["verify"]["kit"]
    kit = client.get("/api/skills/C0-5", params={"script": "hans"}).json()["verify"]["kit"]
    assert "自备" in kit and "100–200" in kit
    t = client.get("/api/skills/tree", params={"route": "C"}).json()
    assert [len(x["skills"]) for x in t["tiers"]] == [5, 5, 0, 0]
    assert client.get("/api/skills/tree", params={"route": "Z"}).status_code == 422
    with get_engine().connect() as c:
        assert sum(s["route"] == "C" for s in honors._skills(c)) == 10
        assert "C" in leaderboard._routes(c)
        links.list_for_skill(c, "C0-3", None)


def test_draft_mechanism_still_hides():
    """draft 技能不收鏈接；不在 ROUTES 的路線詳情視同不存在（日後加新路線用）。"""
    with get_engine().connect() as c:
        c.execute(update(Skill).where(Skill.code == "C0-3").values(status=skill_seed.DRAFT))
        with pytest.raises(links.LinkApiError) as e:
            links.list_for_skill(c, "C0-3", None)
        assert e.value.status == 404
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(skills, "ROUTES", {"A": "AI 視覺設計"})
            assert skills.detail(c, "C0-3") is None
        c.rollback()
