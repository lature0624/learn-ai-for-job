# 用途：機會頁（F-OPP-1～5）數據計算：AI 要求比例、晉級階梯、跨市場對比、AI 薪資差異、招聘原句。日期：2026-11-30（M1-2）。
# 數據：PostgreSQL 鏡像表 src_jobs／src_ai_llm／src_job_level（由 jobsync 每日同步）。
# 口徑：
#   - 路線 A＝job_level.family「设计」，路線 B＝「视频内容」，路線 C＝「AI硬件」（M11-1，2026-12-06），
#     路線 D＝「AI应用」（M17-3b，2026-12-14；軟件開發和 AI 應用崗，不論 JD 是否提到 AI），
#     路線 E＝「算力运维」（M17-8，2026-12-19；數據中心、機房、服務器硬件和算力集群的運維崗），
#     路線 F＝「数据分析」（M17-9，2026-12-19；數據分析、BI 和報表崗，不論 JD 是否提到 AI）；
#     路線 G＝「界面体验」（M17-11，2026-12-20；UI／UX、交互和數碼產品設計崗，不論 JD 是否提到 AI）；
#   - 「要求 AI」＝ai_llm.level 為「必需」或「加分」（無 ai_llm 行或「只是提到」「無」都不算）；
#   - AI 要求比例（ai_share）只算用不帶 AI 的詞搜到的職缺（2026-12-14）：用「AI视频」「LLM」搜來的本來就要求 AI，
#     混進去會虛高（內地視頻崗 24% 對 11%）；晉級階梯、薪資、原句仍用全部；
#   - 月薪折人民幣的匯率和換算與 tools/report_progression.py 完全一致（M1-3 用測試鎖定）；
#   - 薪資中位把重複招聘合併（2026-12-19）：同市場、同級別、同一僱主、同一薪資範圍只算一份。內地數據分析入門崗 33 份標價
#     有 19 份出自兩家僱主反覆發佈，不合併會顯示入門比中級高；份數、年資、技能、AI 比例仍按全部職缺；
#   - 樣本 < 5 的格子不給中位數（顯示「樣本不足」）；AI 薪資差異兩邊都 ≥ 10 才給數字。
#   - M9-5（2026-12-02）：疊加後台更正 market_overrides（AI 級別／崗位族／級別，剔除的不計入）；
#     quote_hidden 中的原句不展示（qhash＝原句 md5，「*」＝該職缺全部）。
from __future__ import annotations

import collections
import hashlib
import re
import statistics
import threading
import time
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.engine import Connection

# ---- 與 tools/report_progression.py 保持一致的常量 ----
FX = {"CNY": 1, "HKD": 0.8518, "USD": 6.6793, "GBP": 8.7189, "EUR": 7.2992, "JPY": 0.0420, "CAD": 4.6538,
      "AUD": 4.4256, "SGD": 5.15}
FX_DATE = "2026-11-24"
FX_ESTIMATED = ["SGD", "AUD"]
FX_NOTE = f"匯率為 {FX_DATE} 參考值（SGD、AUD 為估算），只用於粗略對比"
LEVELS = ["入门", "中级", "资深", "管理"]
ALIAS = {"adobe photoshop": "Photoshop", "photoshop": "Photoshop", "ps": "Photoshop", "adobe illustrator": "Illustrator",
         "illustrator": "Illustrator", "adobe indesign": "InDesign", "indesign": "InDesign", "aftereffects": "After Effects",
         "adobe after effects": "After Effects", "after effects": "After Effects", "ae": "After Effects",
         "adobe premiere pro": "Premiere", "premiere pro": "Premiere", "premiere": "Premiere", "pr": "Premiere",
         "adobe creative suite": "Adobe 全家桶", "adobe creative cloud": "Adobe 全家桶", "figma": "Figma",
         "capcut": "剪映", "剪映": "剪映", "davinci resolve": "达芬奇", "c4d": "C4D", "cinema 4d": "C4D",
         "rag": "RAG", "检索增强生成": "RAG", "检索增强生成（rag）": "RAG", "检索增强生成(rag)": "RAG", "rag开发": "RAG"}  # 路線 D（2026-12-14）

ROUTES = {"A": {"family": "设计", "name": "AI 视觉设计"}, "B": {"family": "视频内容", "name": "AI 视频内容"},
          "C": {"family": "AI硬件", "name": "AI 硬件与端侧"},  # M11-1（2026-12-06）加路線 C
          "D": {"family": "AI应用", "name": "AI 应用与自动化"},  # M17-3b（2026-12-14）加路線 D
          "E": {"family": "算力运维", "name": "算力与机房运维"},  # M17-8（2026-12-19）加路線 E
          "F": {"family": "数据分析", "name": "AI 协同数据分析"},  # M17-9（2026-12-19）加路線 F
          "G": {"family": "界面体验", "name": "AI 协同 UI/UX"}}  # M17-11（2026-12-20）加路線 G
# 帶 AI 的搜尋詞（src_jobs.query）；IA、KI 是法語、德語的 AI。「智能硬件」不算
AI_QUERY = re.compile(r"(?<![a-z])(ai|ia|ki|llm|aigc)(?![a-z])|人工智能|大模型|智能体|提示词|数据标注|machine learning|機械学習", re.I)
# M11-1：採集的 10 個市場（src_jobs.market 原值），機會頁固定全部列出，樣本不足由前端置灰
MARKETS = ("中國內地", "香港", "美國", "加拿大", "英國", "日本", "新加坡", "法國", "德國", "澳大利亞")
AI_LEVELS = ("必需", "加分")
ALL = "全部"
SAMPLE_SOURCE = "示例"  # 開源版自帶的虛構職缺
MIN_CELL = 5       # F-OPP-2/3：樣本 < 5 顯示「樣本不足」
MIN_PREMIUM = 10   # F-OPP-4：兩邊樣本都 ≥ 10 才展示
CACHE_SECONDS = 300


def norm_skill(skill: str) -> str:
    """技能名歸併（與 report_progression.norm 一致）。"""
    k = skill.strip().lower()
    return ALIAS.get(k, skill.strip())


def monthly_cny(lo, hi, cur, period):
    """把薪資折成月薪人民幣中位估計；無法判斷返回 None（與 report_progression.monthly_cny 一致）。"""
    if cur not in FX or not (lo or hi):
        return None
    v = ((lo or hi) + (hi or lo)) / 2
    if period == "year":
        v /= 12
    elif period == "hour":
        v *= 173
    elif period != "month":
        return None
    v *= FX[cur]
    return v if 1500 <= v <= 300000 else None


@dataclass
class Row:
    """一份設計／視頻崗位（job_level ⋈ jobs ⟕ ai_llm）。"""

    key: str
    market: str
    source: str
    first_seen: str | None
    family: str
    level: str | None
    title_std: str | None
    years: int | None
    salary: float | None
    skills: list
    ai_level: str | None
    ai_skills: list = field(default_factory=list)
    ai_query: bool = False  # 是用帶 AI 的詞搜到的，不計入 AI 要求比例
    pay_key: tuple | None = None  # 重複招聘的識別（僱主＋薪資範圍）；沒有僱主名的為 None，各算一份

    @property
    def needs_ai(self) -> bool:
        return self.ai_level in AI_LEVELS


@dataclass
class Dataset:
    rows: list[Row]
    as_of: str | None      # 最近一次同步時間（UTC ISO）
    collected: str | None  # 數據中最新的採集日期
    hidden: set = field(default_factory=set)  # M9-5：(key, qhash) 不展示的原句


def qhash(evidence: str) -> str:
    """原句指紋（去首尾空白後 md5）。"""
    return hashlib.md5((evidence or "").strip().encode("utf-8")).hexdigest()


def load_hidden(conn: Connection) -> set:
    """後台隱藏的原句集合 {(key, qhash 或 "*")}。"""
    return {(k, h) for k, h in conn.execute(text("SELECT key, qhash FROM quote_hidden")).all()}


def quote_hidden(hidden: set, key: str, evidence: str) -> bool:
    """該原句是否被後台隱藏（單句或整個職缺）。"""
    return bool(hidden) and ((key, "*") in hidden or (key, qhash(evidence)) in hidden)


_SQL = """
SELECT j.key, j.market, j.company, j.source, j.first_seen, j.query, coalesce(o.family, l.family) AS family,
       coalesce(o.level, l.level) AS level, l.title_std, l.years,
       l.sal_min, l.sal_max, l.currency, l.period, l.skills, coalesce(o.ai_level, a.level) AS ai_level,
       a.skills AS ai_skills
FROM src_job_level l JOIN src_jobs j ON j.key = l.key
LEFT JOIN src_ai_llm a ON a.key = l.key
LEFT JOIN market_overrides o ON o.key = l.key
WHERE coalesce(o.family, l.family) = ANY(:fams) AND NOT coalesce(o.exclude, false)
"""


def _pay_key(r) -> tuple | None:
    """重複招聘的識別：僱主名（不分大小寫和首尾空白）＋原始薪資範圍；沒有僱主名返回 None。"""
    who = (r["company"] or "").strip().lower()
    return (who, r["sal_min"], r["sal_max"], r["currency"], r["period"]) if who else None


def load(conn: Connection) -> Dataset:
    """從鏡像表讀取各路線的全部崗位。"""
    fams = [r["family"] for r in ROUTES.values()]
    rows = []
    for r in conn.execute(text(_SQL), {"fams": fams}).mappings():
        rows.append(Row(
            key=r["key"], market=r["market"] or "未知", source=r["source"] or "", first_seen=r["first_seen"],
            family=r["family"], level=r["level"], title_std=r["title_std"], years=r["years"],
            salary=monthly_cny(r["sal_min"], r["sal_max"], r["currency"], r["period"]),
            skills=[s for s in (r["skills"] or []) if isinstance(s, str)],
            ai_level=r["ai_level"],
            ai_skills=[s for s in (r["ai_skills"] or []) if isinstance(s, dict)],
            ai_query=bool(AI_QUERY.search(r["query"] or "")),
            pay_key=_pay_key(r),
        ))
    as_of = conn.execute(text("SELECT value FROM app_meta WHERE key = 'jobs_sync_at'")).scalar()
    collected = max((r.first_seen for r in rows if r.first_seen), default=None)
    return Dataset(rows=rows, as_of=as_of, collected=collected, hidden=load_hidden(conn))


# ---- 進程內緩存：數據每天只同步一次，5 分鐘緩存足夠 ----
_cache: dict = {"t": 0.0, "ds": None}
_lock = threading.Lock()


def get_dataset(conn: Connection, *, fresh: bool = False) -> Dataset:
    """取緩存的數據集；過期或 fresh=True 時重新讀取。"""
    with _lock:
        if fresh or _cache["ds"] is None or time.monotonic() - _cache["t"] > CACHE_SECONDS:
            _cache["ds"] = load(conn)
            _cache["t"] = time.monotonic()
        return _cache["ds"]


def clear_cache() -> None:
    """清空緩存（測試用）。"""
    with _lock:
        _cache["ds"] = None


# ---- 計算 ----
def _pick(ds: Dataset, route: str, market: str = ALL, level: str | None = None) -> list[Row]:
    fam = ROUTES[route]["family"]
    return [r for r in ds.rows if r.family == fam and (market == ALL or r.market == market)
            and (level is None or r.level == level)]


def _pays(rows: list[Row]) -> list[float]:
    """有標價的月薪；同市場、同級別、同僱主、同薪資範圍的重複招聘只算一份。"""
    return list({(r.market, r.level, r.pay_key or r.key): r.salary for r in rows if r.salary}.values())


def _median_cell(values: list[float], min_n: int = MIN_CELL) -> dict:
    """中位數格子：樣本不足時 median 為 None。"""
    n = len(values)
    ok = n >= min_n
    return {"median": round(statistics.median(values)) if ok else None, "n": n, "enough": ok}


def meta(ds: Dataset) -> dict:
    """路線、市場（含各路線份數；M11-1 起 10 個採集市場即使 0 份也列出）、級別、日期。"""
    markets = collections.Counter((r.market, r.family) for r in ds.rows)
    names = sorted({r.market for r in ds.rows} | set(MARKETS), key=lambda m: (-sum(v for (mk, _), v in markets.items() if mk == m), m))
    return {
        "routes": [{"id": k, "name": v["name"], "family": v["family"]} for k, v in ROUTES.items()],
        "markets": [{"name": m, "counts": {k: markets[(m, v["family"])] for k, v in ROUTES.items()}} for m in names],
        "levels": LEVELS, "sample": bool(ds.rows) and all(r.source == SAMPLE_SOURCE for r in ds.rows),
        "as_of": ds.as_of, "collected": ds.collected, "fx_note": FX_NOTE,
        # M18-4：「我的 → 数据说明」頁用，門檻和匯率只在這裡定義
        "fx": FX, "fx_date": FX_DATE, "fx_estimated": FX_ESTIMATED, "min_cell": MIN_CELL, "min_premium": MIN_PREMIUM,
    }


def ai_share(ds: Dataset, route: str) -> dict:
    """F-OPP-1：各市場「要求會用 AI」（必需＋加分）的比例，附樣本量；不含用帶 AI 的詞搜到的職缺（excluded 為剔除份數）。"""
    def cell(rows: list[Row]) -> dict:
        n = len(rows)
        req = sum(r.ai_level == "必需" for r in rows)
        bonus = sum(r.ai_level == "加分" for r in rows)
        return {"n": n, "required": req, "bonus": bonus,
                "share": round((req + bonus) / n, 4) if n else None}

    picked = _pick(ds, route)
    rows = [r for r in picked if not r.ai_query]
    by = collections.defaultdict(list, {m: [] for m in MARKETS})  # M11-1：0 份的採集市場也給格子（前端顯示樣本不足）
    for r in rows:
        by[r.market].append(r)
    markets = sorted(({"market": m, **cell(v)} for m, v in by.items()), key=lambda x: (-x["n"], x["market"]))
    return {"route": route, "total": cell(rows), "markets": markets, "excluded": len(picked) - len(rows),
             "as_of": ds.as_of, "collected": ds.collected}


def _top_skills(rows: list[Row], k: int) -> list[str]:
    c = collections.Counter(norm_skill(s) for r in rows for s in r.skills)
    return [s for s, _ in c.most_common(k)]


def ladder(ds: Dataset, route: str, market: str = ALL) -> dict:
    """F-OPP-2：入門→中級→資深→管理，每級常見職位名、年資中位、月薪中位、常見技能、新增技能。"""
    rows = _pick(ds, route, market)
    seen: set[str] = set()
    out = []
    for lv in LEVELS:
        L = [r for r in rows if r.level == lv]
        titles = [t for t, _ in collections.Counter(r.title_std for r in L if r.title_std).most_common(3)]
        yrs = [r.years for r in L if r.years is not None]
        top = _top_skills(L, 6)
        new = [s for s in top if s not in seen]
        seen.update(_top_skills(L, 10))
        out.append({
            "level": lv, "n": len(L), "enough": len(L) >= MIN_CELL,
            "titles": titles if len(L) >= MIN_CELL else [],
            "years": {"median": statistics.median(yrs) if len(yrs) >= MIN_CELL else None, "n": len(yrs)},
            "salary": _median_cell(_pays(L)),
            "skills": top if len(L) >= MIN_CELL else [],
            "new_skills": new if len(L) >= MIN_CELL else [],
        })
    return {"route": route, "market": market, "levels": out, "as_of": ds.as_of, "collected": ds.collected,
            "fx_note": FX_NOTE}


def compare(ds: Dataset, route: str, level: str | None = None) -> dict:
    """F-OPP-3：同一級別在各市場的月薪中位和樣本量；不指定級別時返回四級。"""
    lvls = [level] if level else LEVELS
    rows = _pick(ds, route)
    markets = sorted({r.market for r in rows})
    table = []
    for m in markets:
        cells = {lv: _median_cell(_pays([r for r in rows if r.market == m and r.level == lv]))
                 for lv in lvls}
        table.append({"market": m, "cells": cells})
    table.sort(key=lambda x: (-sum(c["n"] for c in x["cells"].values()), x["market"]))
    return {"route": route, "levels": lvls, "markets": table, "as_of": ds.as_of, "fx_note": FX_NOTE}


def ai_premium(ds: Dataset, route: str, market: str = ALL) -> dict:
    """F-OPP-4：同級別要求 AI 與不要求 AI 的月薪中位；兩邊樣本都 ≥ 10 才給數字。"""
    rows = _pick(ds, route, market)
    out = []
    for lv in LEVELS:
        ai = _pays([r for r in rows if r.level == lv and r.needs_ai])
        no = _pays([r for r in rows if r.level == lv and not r.needs_ai])
        shown = len(ai) >= MIN_PREMIUM and len(no) >= MIN_PREMIUM
        out.append({
            "level": lv, "shown": shown,
            "ai": {"median": round(statistics.median(ai)) if shown else None, "n": len(ai)},
            "no_ai": {"median": round(statistics.median(no)) if shown else None, "n": len(no)},
        })
    return {"route": route, "market": market, "levels": out, "min_n": MIN_PREMIUM, "as_of": ds.as_of,
            "note": "只展示兩邊樣本都 ≥ 10 的格子；是招聘信息中的薪資中位，不代表學會後的收入", "fx_note": FX_NOTE}


def _platform(source: str) -> str:
    """來源平台名（外部數據導入的去掉前綴）。"""
    return source.split(":", 1)[1] if source.startswith("feed-") and ":" in source else source


def quotes(ds: Dataset, route: str, market: str = ALL, level: str | None = None, skill: str | None = None,
           ai_level: str | None = None, limit: int = 20, offset: int = 0) -> dict:
    """F-OPP-5：招聘原句（只給判讀抽出的短句，不給完整 JD、不給投遞或原站鏈接）。"""
    kw = (skill or "").strip().lower()
    items, seen = [], set()  # 同一市場同一句只列一次（一句常對應幾項技能，2026-12-14）
    for r in _pick(ds, route, market, level):
        if not r.needs_ai:
            continue
        for s in r.ai_skills:
            lv = s.get("level")
            if lv not in AI_LEVELS or (ai_level and lv != ai_level):
                continue
            ev = (s.get("evidence") or "").strip()
            if not ev or quote_hidden(ds.hidden, r.key, ev):
                continue
            tools = [t for t in (s.get("tools") or []) if isinstance(t, str)]
            if kw and kw not in (s.get("skill") or "").lower() and not any(kw in t.lower() for t in tools):
                continue
            if (r.market, ev) in seen:
                continue
            seen.add((r.market, ev))
            zh = (s.get("evidence_zh") or "").strip()
            items.append({
                "skill": s.get("skill"), "ai_level": lv, "tools": tools,
                "text": ev[:300], "text_zh": zh[:300] if zh and zh != ev else None,
                "market": r.market, "level": r.level, "title": r.title_std,
                "platform": _platform(r.source), "date": r.first_seen,
            })
    items.sort(key=lambda x: (x["date"] or "", x["ai_level"] == "必需"), reverse=True)
    return {"route": route, "total": len(items), "items": items[offset:offset + limit], "as_of": ds.as_of}
