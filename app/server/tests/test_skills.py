# 用途：M2-2 技能樹測試（2026-12-01）：種子數據完整性（28 項、層級、驗證組合合計 2 題、前置技能）、
#       冪等寫入、/api/skills 接口（樹、即將開放、地區工具、詳情、404、參數校驗）。用真實 PostgreSQL（已遷移到 0004）。
from __future__ import annotations

import re

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from pathpilot import main, skill_seed
from pathpilot.db import get_engine
from pathpilot.models import Skill

client = TestClient(main.app)
AB = [s for s in skill_seed.SKILLS if s["route"] in skill_seed.ROUTES]  # 已開放路線（M15-1 起含 C）
CODES = {s["code"] for s in AB}
EVIDENCE = {"A1-4", "B1-5", "C1-5", "D1-5", "E1-5", "F1-5", "G1-5"}  # 作品證據類：1 道作品題


def test_seed_has_66_open_skills():
    """F-SKL-1＋M15-1：A0 4、A1 4、B0 5、B1 5、C0 5、C1 5、D0 4、D1 5（2026-12-13）、E0 5、E1 5（2026-12-14）、F0 5、F1 5（2026-12-19）、G0 4、G1 5（2026-12-20），共 66 項，代碼唯一且格式正確。"""
    assert len(AB) == len(CODES) == 68
    by = {}
    for s in AB:
        assert re.fullmatch(r"[ABCDEFG][01]-\d", s["code"])
        assert s["route"] == s["code"][0] and s["tier"] == s["code"][:2]
        by[s["tier"]] = by.get(s["tier"], 0) + 1
    assert by == {"A0": 4, "A1": 4, "B0": 5, "B1": 5, "C0": 5, "C1": 5, "D0": 4, "D1": 7, "E0": 5, "E1": 5, "F0": 5, "F1": 5, "G0": 4, "G1": 5}


def test_seed_fields_valid():
    """每項都有 JD 依據、評分表、必交證據、學習選題；驗證組合合計 2 題（作品證據 1 題，前置技能已過）。"""
    for s in AB:
        assert s["jd_basis"] and s["rubric"] and s["evidence"] and s["learn_topics"] and s["verify_methods"], s["code"]
        assert all(c["kind"] in ("micro", "work") and c["count"] > 0 for c in s["verify_combo"])
        total = sum(c["count"] for c in s["verify_combo"])
        assert total == (1 if s["code"] in EVIDENCE else 2), s["code"]
        assert set(s["prereqs"]) <= CODES and s["code"] not in s["prereqs"]
        assert all(k == k.lower() and len(k) >= 2 for k in s["match_keywords"]), s["code"]
    assert {s["code"] for s in AB if s["prereqs"]} == EVIDENCE | {"C1-1", "C1-2", "C1-3", "C1-4", "D1-1", "D1-2", "D1-3", "D1-4", "D1-6", "D1-7", "E1-1", "E1-2", "E1-3", "E1-4", "F1-1", "F1-2", "F1-3", "F1-4", "G1-1", "G1-2", "G1-3", "G1-4"}


def test_combo_all_confirmed():
    """2026-12-12 用戶定：驗證組合按現行做法全部通過。"""
    assert all(s["combo_confirmed"] for s in AB)


def test_seed_idempotent_and_in_db():
    """重複寫入不增加行數，庫中與種子一致。"""
    with get_engine().begin() as c:
        out = skill_seed.seed(c)
        assert (out["tiers"], out["skills"]) == (28, 68)  # A 至 G 各 4 層，共 66 項
        skill_seed.seed(c)
        assert c.execute(select(func.count()).select_from(Skill)).scalar() == 68
        names = dict(c.execute(select(Skill.code, Skill.name)).all())
    keep = set(out["kept_admin_edits"])  # M9-6：後台改過的技能種子不覆蓋
    assert {k: v for k, v in names.items() if k not in keep} == \
        {s["code"]: s["name"] for s in skill_seed.SKILLS if s["code"] not in keep}


def test_tree_api_route_a():
    """樹：4 層，0／1 層開放並有技能，2／3 層即將開放且無技能；狀態階梯 5 級。"""
    r = client.get("/api/skills/tree", params={"route": "A"})
    assert r.status_code == 200
    d = r.json()
    assert d["route_name"] == "AI 視覺設計" and d["region"] == "mainland"
    assert [t["code"] for t in d["tiers"]] == ["A0", "A1", "A2", "A3"]
    assert [t["coming_soon"] for t in d["tiers"]] == [False, False, True, True]
    assert [len(t["skills"]) for t in d["tiers"]] == [4, 4, 0, 0]
    assert [s["code"] for s in d["tiers"][1]["skills"]] == ["A1-1", "A1-2", "A1-3", "A1-4"]
    assert [s["name"] for s in d["stages"]] == ["未開始", "已過 1 題", "平台初評", "平台驗證", "僱主確認"]
    a13 = d["tiers"][1]["skills"][2]
    assert a13["verify"] == "微驗證 2 題" and a13["needs_desktop"] is False
    assert "match_keywords" not in a13
    # M12-1：摘要附前置技能代碼（星圖連線）
    assert d["tiers"][1]["skills"][3]["prereqs"] == ["A1-1", "A1-2", "A1-3"] and a13["prereqs"] == []


def test_tree_region_tools():
    """F-SKL-3：M15-2：內地和香港默認 AI 一律為國產工具；非 AI 軟件（CapCut、Premiere）按地區不變。"""
    m = client.get("/api/skills/tree", params={"route": "A", "region": "mainland"}).json()
    h = client.get("/api/skills/tree", params={"route": "A", "region": "hk"}).json()
    a11m = m["tiers"][1]["skills"][0]["tools"]
    a11h = h["tiers"][1]["skills"][0]["tools"]
    assert a11m == a11h == ["即夢", "豆包", "ComfyUI"]
    b = client.get("/api/skills/tree", params={"route": "B", "region": "hk"}).json()
    b01 = b["tiers"][0]["skills"][0]
    assert b01["code"] == "B0-1" and b01["tools"] == ["CapCut", "Premiere"]
    assert [len(t["skills"]) for t in b["tiers"]] == [5, 5, 0, 0]


def test_detail_api():
    """詳情：驗證組合說明、評分表、前置技能名稱、工具；內部字段不外露。"""
    d = client.get("/api/skills/A1-4").json()
    assert d["tier_name"] == "第一級 · 會用" and d["status"] == "open"
    assert d["verify"]["text"] == "作品驗證 1 題"
    assert [p["name"] for p in d["prereqs"]] == ["用提示詞生成設計素材", "AI 初稿人工修改", "識別 AI 圖失真"]
    assert "Photoshop" in d["tools"] and "即夢" in d["tools"]
    assert "match_keywords" not in d and "combo_confirmed" not in d
    b13 = client.get("/api/skills/B1-3", params={"region": "hk"}).json()
    assert b13["verify"]["text"] == "作品驗證 2 題" and b13["tools"] == ["即夢", "可靈", "豆包", "剪映"]
    a01 = client.get("/api/skills/A0-1").json()
    assert a01["verify"]["text"] == "微驗證 1 題＋作品驗證 1 題" and a01["verify"]["needs_desktop"] is True


def test_bad_params():
    """未知技能 404；路線或地區非法 422。"""
    assert client.get("/api/skills/Z9-9").status_code == 404
    assert client.get("/api/skills/tree", params={"route": "Z"}).status_code == 422
    assert client.get("/api/skills/tree", params={"route": "A", "region": "tw"}).status_code == 422
    assert client.get("/api/skills/A0-1", params={"region": "x"}).status_code == 422
