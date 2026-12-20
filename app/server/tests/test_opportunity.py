# 用途：機會頁計算（pathpilot.opportunity）與 /api/opp/* 接口測試。日期：2026-11-30（M1-2）。
# 計算部分用合成數據（不依賴數據庫）；接口部分讀真實鏡像表，只檢查結構和口徑。
import pytest
from fastapi.testclient import TestClient

from pathpilot import main
from pathpilot import opportunity as opp

client = TestClient(main.app)


def _row(i, market="中國內地", level="中级", sal=10000.0, ai=None, fam="设计", skills=("Photoshop",), ai_skills=()):
    return opp.Row(key=f"k{i}", market=market, source="獵聘", first_seen="2026-11-30", family=fam, level=level,
                   title_std="平面设计师", years=3, salary=sal, skills=list(skills), ai_level=ai,
                   ai_skills=list(ai_skills))


def _ds(rows):
    return opp.Dataset(rows=rows, as_of="2026-11-30T00:00:00+00:00", collected="2026-11-30")


def test_monthly_cny():
    assert opp.monthly_cny(8000, 12000, "CNY", "month") == 10000
    assert opp.monthly_cny(None, 120000, "CNY", "year") == 10000
    assert opp.monthly_cny(10000, 10000, "HKD", "month") == 8518
    assert opp.monthly_cny(10, 10, "XXX", "month") is None
    assert opp.monthly_cny(100, 100, "CNY", "month") is None  # 過低視為異常
    assert opp.monthly_cny(10000, 10000, "CNY", "week") is None


def test_ai_share_counts_required_and_bonus_only():
    rows = [_row(0, ai="必需"), _row(1, ai="加分"), _row(2, ai="只是提到"), _row(3), _row(4, market="香港", ai="必需"),
            _row(5, fam="视频内容", ai="必需")]
    r = opp.ai_share(_ds(rows), "A")
    assert r["total"] == {"n": 5, "required": 2, "bonus": 1, "share": 0.6}
    mk = {m["market"]: m for m in r["markets"]}
    assert mk["中國內地"]["n"] == 4 and mk["中國內地"]["share"] == 0.5
    assert mk["香港"]["share"] == 1.0
    assert opp.ai_share(_ds(rows), "B")["total"]["n"] == 1


def test_ladder_insufficient_sample_hidden():
    rows = [_row(i, level="入门", sal=8000 + i * 100) for i in range(5)] + [_row(9, level="资深", sal=20000)]
    r = opp.ladder(_ds(rows), "A")
    lv = {x["level"]: x for x in r["levels"]}
    assert lv["入门"]["enough"] and lv["入门"]["salary"] == {"median": 8200, "n": 5, "enough": True}
    assert lv["入门"]["titles"] == ["平面设计师"]
    assert not lv["资深"]["enough"] and lv["资深"]["salary"]["median"] is None and lv["资深"]["titles"] == []
    assert lv["管理"]["n"] == 0


def test_ladder_new_skills():
    rows = ([_row(i, level="入门", skills=("Photoshop",)) for i in range(5)]
            + [_row(10 + i, level="中级", skills=("ps", "AIGC")) for i in range(5)])
    lv = {x["level"]: x for x in opp.ladder(_ds(rows), "A")["levels"]}
    assert lv["入门"]["new_skills"] == ["Photoshop"]
    assert lv["中级"]["new_skills"] == ["AIGC"]  # ps 歸併為 Photoshop，不算新增


def test_compare_by_market():
    rows = [_row(i, sal=10000) for i in range(5)] + [_row(10 + i, market="香港", sal=20000) for i in range(3)]
    r = opp.compare(_ds(rows), "A", "中级")
    mk = {m["market"]: m["cells"]["中级"] for m in r["markets"]}
    assert mk["中國內地"] == {"median": 10000, "n": 5, "enough": True}
    assert mk["香港"]["median"] is None and mk["香港"]["n"] == 3


def test_ai_premium_requires_ten_each_side():
    rows = [_row(i, sal=12000, ai="必需") for i in range(10)] + [_row(20 + i, sal=8000) for i in range(10)]
    lv = {x["level"]: x for x in opp.ai_premium(_ds(rows), "A")["levels"]}
    assert lv["中级"]["shown"] and lv["中级"]["ai"]["median"] == 12000 and lv["中级"]["no_ai"]["median"] == 8000
    lv = {x["level"]: x for x in opp.ai_premium(_ds(rows[:-1]), "A")["levels"]}
    assert not lv["中级"]["shown"] and lv["中级"]["no_ai"] == {"median": None, "n": 9}


def test_quotes_filters_and_no_full_jd():
    sk = [{"skill": "用 AI 出圖", "level": "必需", "tools": ["Midjourney"], "evidence": "Use Midjourney daily",
           "evidence_zh": "每天使用 Midjourney"},
          {"skill": "AI 辦公", "level": "只是提到", "evidence": "x"},
          {"skill": "AI 視頻", "level": "加分", "tools": [], "evidence": "会用可灵"}]
    rows = [_row(0, market="美國", ai="必需", ai_skills=sk), _row(1, ai=None, ai_skills=sk)]
    r = opp.quotes(_ds(rows), "A")
    assert r["total"] == 2
    first = r["items"][0]
    assert first["text_zh"] == "每天使用 Midjourney" and first["platform"] == "獵聘"
    assert "url" not in first and "description" not in first
    assert next(i for i in r["items"] if i["text"] == "会用可灵")["text_zh"] is None  # 中文原句不重複翻譯
    assert opp.quotes(_ds(rows), "A", skill="midjourney")["total"] == 1  # 按工具匹配
    assert opp.quotes(_ds(rows), "A", ai_level="加分")["total"] == 1
    assert opp.quotes(_ds(rows), "A", market="中國內地")["total"] == 0
    assert opp.quotes(_ds(rows), "A", limit=1)["items"].__len__() == 1


def test_quotes_dedupe():
    """同一句對應兩項技能、或被兩份職缺照抄，只列一次。"""
    sk = [{"skill": s, "level": "必需", "tools": [], "evidence": "熟悉 RAG"} for s in ("檢索", "問答")]
    rows = [_row(i, ai="必需", ai_skills=sk) for i in range(2)] + [_row(5, market="香港", ai="必需", ai_skills=sk)]
    assert opp.quotes(_ds(rows), "A")["total"] == 2
    assert opp.quotes(_ds(rows), "A", market="香港")["total"] == 1


def test_repeated_ads_count_once():
    """同一僱主同一薪資範圍的重複招聘，薪資只算一份；份數不變；換市場、換薪資或沒有僱主名的各算各的。"""
    def ad(i, sal, who, **k):
        r = _row(i, sal=sal, **k)
        r.pay_key = (who, sal, sal, "CNY", "month") if who else None
        return r
    rows = [ad(i, 30000.0, "甲") for i in range(20)] + [ad(100 + i, 10000.0, f"乙{i}") for i in range(5)]
    lv = opp.ladder(_ds(rows), "A", "中國內地")["levels"][1]
    assert lv["n"] == 25 and lv["salary"] == {"median": 10000, "n": 6, "enough": True}
    cell = opp.compare(_ds(rows), "A", "中级")["markets"][0]["cells"]["中级"]
    assert cell == {"median": 10000, "n": 6, "enough": True}
    assert len(opp._pays([ad(1, 1e4, "甲"), ad(2, 1e4, "甲", market="香港"), ad(3, 2e4, "甲"), ad(4, 1e4, ""), ad(5, 1e4, "")])) == 5
    ai = [ad(200 + i, 50000.0, "甲", ai="必需") for i in range(12)]   # 12 份是同一則，不夠 10 份樣本
    assert opp.ai_premium(_ds(rows + ai), "A")["levels"][1]["ai"] == {"median": None, "n": 1}
    f = opp._pay_key
    base = {"sal_min": 1, "sal_max": 2, "currency": "CNY", "period": "month"}
    assert f({"company": " ACME ", **base}) == f({"company": "acme", **base}) and f({"company": " ", **base}) is None


def test_platform_name():
    assert opp._platform("feed-a:jobbank.gc.ca") == "jobbank.gc.ca"
    assert opp._platform("Indeed") == "Indeed"


# ---- 接口（真實鏡像數據） ----
def test_api_meta_and_share(need_jobs):
    opp.clear_cache()
    m = client.get("/api/opp/meta").json()
    assert [r["id"] for r in m["routes"]] == ["A", "B", "C", "D", "E", "F", "G"]
    assert {x["name"] for x in m["markets"]} >= set(opp.MARKETS)  # M11-1：10 地固定列出
    assert any(x["name"] == "中國內地" for x in m["markets"]) and m["levels"] == opp.LEVELS
    assert m["fx"] == opp.FX and m["fx_date"] in m["fx_note"] and set(m["fx_estimated"]) <= set(m["fx"])  # M18-4 数据说明頁
    assert (m["min_cell"], m["min_premium"]) == (opp.MIN_CELL, opp.MIN_PREMIUM)
    r = client.get("/api/opp/ai-share", params={"route": "A"})
    assert r.status_code == 200
    t = r.json()["total"]
    assert t["n"] > 0 and 0 <= t["share"] <= 1
    assert sum(x["n"] for x in r.json()["markets"]) == t["n"]


def test_api_endpoints_ok():
    for path, params in [("ladder", {"route": "A", "market": "中國內地"}), ("ladder", {"route": "B"}),
                         ("compare", {"route": "A", "level": "中级"}), ("ai-premium", {"route": "B"}),
                         ("quotes", {"route": "A", "limit": 5})]:
        r = client.get(f"/api/opp/{path}", params=params)
        assert r.status_code == 200, (path, r.text)
    assert len(client.get("/api/opp/quotes", params={"route": "A", "limit": 5}).json()["items"]) <= 5


def test_api_premium_never_leaks_small_samples():
    for route in "AB":
        for x in client.get("/api/opp/ai-premium", params={"route": route}).json()["levels"]:
            if x["ai"]["n"] < 10 or x["no_ai"]["n"] < 10:
                assert not x["shown"] and x["ai"]["median"] is None and x["no_ai"]["median"] is None


def test_api_goals_matches_single_endpoints():
    """目標頁的合併接口與逐條接口完全一致；未知市場 400。"""
    d = client.get("/api/opp/goals", params={"market": "中國內地"}).json()
    assert list(d["routes"]) == list(opp.ROUTES)
    for r, x in d["routes"].items():
        q = {"route": r, "market": "中國內地"}
        assert x["ladder"] == client.get("/api/opp/ladder", params=q).json()
        assert x["premium"] == client.get("/api/opp/ai-premium", params=q).json()
    assert client.get("/api/opp/goals", params={"market": "火星"}).status_code == 400


def test_api_validation():
    assert client.get("/api/opp/ai-share", params={"route": "Z"}).status_code == 422
    assert client.get("/api/opp/ladder", params={"route": "A", "market": "火星"}).status_code == 400
    assert client.get("/api/opp/compare", params={"route": "A", "level": "专家"}).status_code == 400
    assert client.get("/api/opp/quotes", params={"route": "A", "limit": 500}).status_code == 422


def test_ai_share_excludes_ai_queries():
    """用帶 AI 的詞搜到的職缺不計入比例，其他區塊照算。"""
    rows = [_row(i, ai="必需" if i < 2 else None) for i in range(10)] + [_row(20 + i, ai="必需") for i in range(10)]
    for r in rows[10:]:
        r.ai_query = True
    ds = _ds(rows)
    s = opp.ai_share(ds, "A")
    assert (s["total"]["n"], s["total"]["share"], s["excluded"]) == (10, 0.2, 10)
    assert sum(x["n"] for x in opp.ladder(ds, "A")["levels"]) == 20
    for q in ("AI视频", "LLM", "generative AI", "KI Automatisierung", "chef de produit IA", "大模型", "生成AI"):
        assert opp.AI_QUERY.search(q), q
    for q in ("software engineer", "視頻剪輯", "video editor", "智能硬件产品经理", "Elektronikentwickler", "email", None):
        assert not opp.AI_QUERY.search(q or ""), q


@pytest.mark.parametrize("rid,family,name", [("D", "AI应用", "AI 应用与自动化"), ("E", "算力运维", "算力与机房运维"),
                                             ("F", "数据分析", "AI 协同数据分析"), ("G", "界面体验", "AI 协同 UI/UX")])
def test_route_d_to_g(rid, family, name):
    """M17-3b ⑤、M17-8 ⑥、M17-9 ⑥：路線 D、E、F 各接口可用。"""
    opp.clear_cache()
    d = next(r for r in client.get("/api/opp/meta").json()["routes"] if r["id"] == rid)
    assert d["family"] == family and d["name"] == name
    for path in ("ai-share", "ladder", "ai-premium", "quotes", "compare"):
        r = client.get(f"/api/opp/{path}", params={"route": rid})
        assert r.status_code == 200, (path, r.text)


def test_route_c_hardware():
    """M11-1：路線 C（AI硬件）各接口可用；10 地都有 AI 比例格子；樣本不足不給比例／中位數；
    0 份的採集市場也能按市場查詢（不報 400）。"""
    opp.clear_cache()
    m = client.get("/api/opp/meta").json()
    c = next(r for r in m["routes"] if r["id"] == "C")
    assert c["family"] == "AI硬件" and c["name"] == "AI 硬件与端侧"
    s = client.get("/api/opp/ai-share", params={"route": "C"}).json()
    assert {x["market"] for x in s["markets"]} >= set(opp.MARKETS)
    for x in s["markets"]:
        assert x["n"] or x["share"] is None
    for mk in opp.MARKETS:
        for path in ("ladder", "ai-premium", "quotes"):
            r = client.get(f"/api/opp/{path}", params={"route": "C", "market": mk})
            assert r.status_code == 200, (path, mk, r.text)
    for x in client.get("/api/opp/ladder", params={"route": "C"}).json()["levels"]:
        for v in x.values():
            if isinstance(v, dict) and "enough" in v and not v["enough"]:
                assert v.get("median") is None
    assert client.get("/api/opp/compare", params={"route": "C"}).status_code == 200
    # M15-1：技能樹已開放 C
    assert client.get("/api/skills/tree", params={"route": "C"}).status_code == 200
