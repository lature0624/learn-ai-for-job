# 用途：M9-5 後台市場數據（2026-12-02，PRD 第 5 節 F-ADM「市場數據：查看每日採集和判讀結果；更正錯判；決定招聘原句是否可展示」）。
#   - 統計：鏡像表（src_jobs／src_ai_llm／src_job_level）近 N 天按採集日（first_seen）×市場的新增份數、按判讀日（at，北京時間）
#     的 AI 判讀／級別判讀份數、未判讀份數、AI 要求級別分佈、崗位族分佈（已疊加更正）、最後同步時間與摘要、更正／隱藏條數。
#   - 職缺列表：按市場、崗位族、AI 級別（均為更正後口徑）、關鍵詞、只看已更正 過濾分頁；單條詳情含 JD 前 3000 字、原判讀、更正、
#     每條原句（含中文翻譯、指紋、是否隱藏）。只許本機後台用，原站鏈接只給後台看。
#   - 更正：AI 要求級別、崗位族、級別、剔除（不計入任何統計），空值＝沿用判讀；須寫原因、記操作日誌；全部清空即刪除更正行。
#   - 原句展示：默認展示（沿用 M1／M2 已上線行為），後台可隱藏單句或整個職缺全部原句，也可恢復；須寫原因、記操作日誌。
#   - 改動後清空機會頁和技能市場依據的進程緩存（API 為單進程），公網即時生效。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from . import opportunity, qbank
from . import skills as skills_mod
from .models import MarketOverride, QuoteHidden

AI_VALUES = ("必需", "加分", "只是提到", "無")
FAMILY_VALUES = tuple(r["family"] for r in opportunity.ROUTES.values()) + ("其他",)
LEVEL_VALUES = tuple(opportunity.LEVELS)
REASON_MIN, REASON_MAX = 2, 200
JD_MAX = 3000
CST = timezone(timedelta(hours=8))


class MarketAdminError(Exception):
    """後台市場數據錯誤（status＝HTTP 狀態碼）。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _reason(reason: str) -> str:
    why = (reason or "").strip()
    if not REASON_MIN <= len(why) <= REASON_MAX:
        raise MarketAdminError(400, "reason", f"請填寫原因（{REASON_MIN}–{REASON_MAX} 字）")
    return why


def _clear_caches() -> None:
    opportunity.clear_cache()
    skills_mod.clear_cache()


def _iso(v):
    return v.isoformat() if v else None


# ---- 統計 ----
def stats(conn: Connection, days: int = 14) -> dict:
    """近 N 天採集與判讀統計＋整體分佈＋同步狀態。"""
    since = (datetime.now(CST).date() - timedelta(days=days - 1)).isoformat()
    collected = [dict(r) for r in conn.execute(text(
        "SELECT first_seen AS day, market, count(*) AS n FROM src_jobs WHERE first_seen >= :s "
        "GROUP BY 1, 2 ORDER BY 1 DESC, 3 DESC"), {"s": since}).mappings()]
    judged = {}
    for name, tbl in (("ai", "src_ai_llm"), ("level", "src_job_level")):
        for d, n in conn.execute(text(
                f"SELECT substr(at, 1, 10) AS day, count(*) FROM {tbl} WHERE substr(at, 1, 10) >= :s GROUP BY 1"),
                {"s": since}).all():
            judged.setdefault(d, {"day": d, "ai": 0, "level": 0})[name] = n
    totals = conn.execute(text(
        "SELECT (SELECT count(*) FROM src_jobs) AS jobs, (SELECT count(*) FROM src_ai_llm) AS ai, "
        "(SELECT count(*) FROM src_job_level) AS level, "
        "(SELECT count(*) FROM src_jobs j WHERE NOT EXISTS (SELECT 1 FROM src_ai_llm a WHERE a.key = j.key)) AS no_ai, "
        "(SELECT count(*) FROM src_jobs j WHERE NOT EXISTS (SELECT 1 FROM src_job_level l WHERE l.key = j.key)) AS no_level"
    )).mappings().one()
    ai_dist = [dict(r) for r in conn.execute(text(
        "SELECT coalesce(o.ai_level, a.level, '未判讀') AS ai_level, count(*) AS n FROM src_jobs j "
        "LEFT JOIN src_ai_llm a ON a.key = j.key LEFT JOIN market_overrides o ON o.key = j.key "
        "WHERE NOT coalesce(o.exclude, false) GROUP BY 1 ORDER BY 2 DESC")).mappings()]
    fam_dist = [dict(r) for r in conn.execute(text(
        "SELECT coalesce(o.family, l.family, '未判讀') AS family, j.market, count(*) AS n FROM src_jobs j "
        "LEFT JOIN src_job_level l ON l.key = j.key LEFT JOIN market_overrides o ON o.key = j.key "
        "WHERE NOT coalesce(o.exclude, false) GROUP BY 1, 2 ORDER BY 1, 3 DESC")).mappings()]
    meta = dict(conn.execute(text(
        "SELECT key, value FROM app_meta WHERE key IN ('jobs_sync_at', 'jobs_sync_summary')")).all())
    return {
        "days": days, "since": since,
        "collected": collected,
        "judged": sorted(judged.values(), key=lambda x: x["day"], reverse=True),
        "totals": dict(totals),
        "ai_dist": ai_dist, "family_dist": fam_dist,
        "sync_at": meta.get("jobs_sync_at"), "sync_summary": meta.get("jobs_sync_summary"),
        "overrides": conn.execute(select(func.count()).select_from(MarketOverride)).scalar_one(),
        "excluded": conn.execute(select(func.count()).select_from(MarketOverride)
                                 .where(MarketOverride.exclude.is_(True))).scalar_one(),
        "hidden_quotes": conn.execute(select(func.count()).select_from(QuoteHidden)).scalar_one(),
        "values": {"ai_level": AI_VALUES, "family": FAMILY_VALUES, "level": LEVEL_VALUES},
    }


# ---- 列表與詳情 ----
_LIST_SQL = """
SELECT j.key, j.market, j.source, j.title, j.company, j.first_seen,
       a.level AS ai_level_raw, l.family AS family_raw, l.level AS level_raw, l.title_std,
       coalesce(o.ai_level, a.level) AS ai_level, coalesce(o.family, l.family) AS family,
       coalesce(o.level, l.level) AS level, coalesce(o.exclude, false) AS excluded,
       (o.key IS NOT NULL) AS corrected, coalesce(jsonb_array_length(CASE WHEN jsonb_typeof(a.skills) = 'array'
         THEN a.skills END), 0) AS n_skills
FROM src_jobs j LEFT JOIN src_ai_llm a ON a.key = j.key LEFT JOIN src_job_level l ON l.key = j.key
LEFT JOIN market_overrides o ON o.key = j.key
WHERE {where}
"""


def list_jobs(conn: Connection, market: str = "", family: str = "", ai_level: str = "", q: str = "",
              corrected: bool = False, limit: int = 50, offset: int = 0) -> dict:
    """職缺列表（更正後口徑過濾；新採集的排前）。"""
    conds, p = ["true"], {}
    if market:
        conds.append("j.market = :market")
        p["market"] = market[:32]
    if family:
        conds.append("coalesce(o.family, l.family, '未判讀') = :family")
        p["family"] = family[:16]
    if ai_level:
        conds.append("coalesce(o.ai_level, a.level, '未判讀') = :ai")
        p["ai"] = ai_level[:8]
    if q.strip():
        conds.append("(j.title ILIKE :q OR j.company ILIKE :q OR l.title_std ILIKE :q OR j.key = :qk)")
        kw = q.strip()[:100].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        p["q"], p["qk"] = f"%{kw}%", q.strip()
    if corrected:
        conds.append("o.key IS NOT NULL")
    sql = _LIST_SQL.format(where=" AND ".join(conds))
    total = conn.execute(text(f"SELECT count(*) FROM ({sql}) t"), p).scalar_one()
    rows = conn.execute(text(sql + " ORDER BY j.first_seen DESC NULLS LAST, j.key LIMIT :lim OFFSET :off"),
                        p | {"lim": limit, "off": offset}).mappings()
    items = [dict(r) | {"platform": opportunity._platform(r["source"] or "")} for r in rows]
    return {"total": total, "items": items}


def job_detail(conn: Connection, key: str) -> dict:
    """單條職缺：JD 前 3000 字、原判讀與更正、每條原句（含指紋與是否隱藏）。"""
    j = conn.execute(text(
        "SELECT j.key, j.market, j.source, j.url, j.title, j.company, j.location, j.salary, j.first_seen, "
        "j.last_seen, j.description, a.level AS ai_level, a.skills AS ai_skills, a.model AS ai_model, a.at AS ai_at, "
        "l.family, l.level, l.title_std, l.years, l.at AS level_at FROM src_jobs j "
        "LEFT JOIN src_ai_llm a ON a.key = j.key LEFT JOIN src_job_level l ON l.key = j.key WHERE j.key = :k"),
        {"k": key}).mappings().first()
    if not j:
        raise MarketAdminError(404, "not_found", "找不到這條職缺（可能已在源數據中刪除）")
    o = conn.execute(select(MarketOverride.__table__).where(MarketOverride.key == key)).mappings().first()
    hidden = {h: dict(reason=r, by=b, at=_iso(t)) for h, r, b, t in conn.execute(
        select(QuoteHidden.qhash, QuoteHidden.reason, QuoteHidden.created_by, QuoteHidden.created_at)
        .where(QuoteHidden.key == key)).all()}
    quotes = []
    for s in (j["ai_skills"] if isinstance(j["ai_skills"], list) else []):
        if not isinstance(s, dict):
            continue
        ev = (s.get("evidence") or "").strip()
        if not ev:
            continue
        h = opportunity.qhash(ev)
        quotes.append({"qhash": h, "skill": s.get("skill"), "level": s.get("level"),
                       "tools": [t for t in (s.get("tools") or []) if isinstance(t, str)],
                       "text": ev[:300], "text_zh": (s.get("evidence_zh") or "").strip()[:300] or None,
                       "hidden": h in hidden or "*" in hidden, "hidden_info": hidden.get(h)})
    desc = j["description"] or ""
    out = {k: j[k] for k in ("key", "market", "source", "url", "title", "company", "location", "salary",
                             "first_seen", "last_seen", "title_std", "years")}
    out |= {
        "platform": opportunity._platform(j["source"] or ""),
        "description": desc[:JD_MAX], "description_cut": len(desc) > JD_MAX,
        "raw": {"ai_level": j["ai_level"], "family": j["family"], "level": j["level"],
                "ai_model": j["ai_model"], "ai_at": j["ai_at"], "level_at": j["level_at"]},
        "override": ({k: o[k] for k in ("ai_level", "family", "level", "exclude", "reason", "updated_by")}
                     | {"updated_at": _iso(o["updated_at"])}) if o else None,
        "all_hidden": hidden.get("*"),
        "quotes": quotes,
    }
    return out


# ---- 更正 ----
def _check(v, allowed, name):
    v = (v or "").strip() or None
    if v is not None and v not in allowed:
        raise MarketAdminError(400, "bad_value", f"{name} 只能是：{'、'.join(allowed)}（留空＝沿用判讀）")
    return v


def set_override(conn: Connection, key: str, ai_level: str | None, family: str | None, level: str | None,
                 exclude: bool, reason: str, actor: str, ip: str = "") -> dict:
    """寫入／修改／清除一條判讀更正；全部空且不剔除＝清除。"""
    why = _reason(reason)
    if not conn.execute(text("SELECT 1 FROM src_jobs WHERE key = :k"), {"k": key}).first():
        raise MarketAdminError(404, "not_found", "找不到這條職缺")
    vals = {"ai_level": _check(ai_level, AI_VALUES, "AI 要求"), "family": _check(family, FAMILY_VALUES, "崗位族"),
            "level": _check(level, LEVEL_VALUES, "級別"), "exclude": bool(exclude)}
    old = conn.execute(select(MarketOverride.__table__).where(MarketOverride.key == key)).mappings().first()
    before = {k: old[k] for k in vals} if old else None
    if not any(v for v in vals.values()):
        if not old:
            raise MarketAdminError(409, "no_change", "沒有更正可清除")
        conn.execute(delete(MarketOverride).where(MarketOverride.key == key))
        action = "market.override_clear"
    else:
        if before == vals:
            raise MarketAdminError(409, "no_change", "與現有更正相同")
        row = vals | {"reason": why, "updated_by": actor[:48], "updated_at": func.now()}
        conn.execute(pg_insert(MarketOverride).values(key=key, **row)
                     .on_conflict_do_update(index_elements=["key"], set_=row))
        action = "market.override"
    qbank.audit(conn, actor, action, f"job:{key}"[:64],
                {"key": key, "before": before, "after": vals if action == "market.override" else None, "reason": why}, ip)
    _clear_caches()
    return {"ok": True, "action": action}


def set_quote(conn: Connection, key: str, qh: str, hidden: bool, reason: str, actor: str, ip: str = "") -> dict:
    """隱藏或恢復一條原句（qh＝原句指紋；「*」＝該職缺全部原句）。"""
    why = _reason(reason)
    qh = (qh or "").strip()
    if qh != "*" and not (len(qh) == 32 and all(c in "0123456789abcdef" for c in qh)):
        raise MarketAdminError(400, "bad_hash", "原句指紋格式不對")
    if not conn.execute(text("SELECT 1 FROM src_jobs WHERE key = :k"), {"k": key}).first():
        raise MarketAdminError(404, "not_found", "找不到這條職缺")
    exists = conn.execute(select(QuoteHidden.key).where(QuoteHidden.key == key, QuoteHidden.qhash == qh)).first()
    if hidden:
        if exists:
            raise MarketAdminError(409, "no_change", "已經隱藏")
        if qh != "*":
            det = job_detail(conn, key)
            if not any(q["qhash"] == qh for q in det["quotes"]):
                raise MarketAdminError(404, "quote_not_found", "這條職缺沒有該原句")
        conn.execute(pg_insert(QuoteHidden).values(key=key, qhash=qh, reason=why, created_by=actor[:48]))
    else:
        if not exists:
            raise MarketAdminError(409, "no_change", "沒有被隱藏")
        conn.execute(delete(QuoteHidden).where(QuoteHidden.key == key, QuoteHidden.qhash == qh))
    qbank.audit(conn, actor, "market.quote_hide" if hidden else "market.quote_show", f"job:{key}"[:64],
                {"key": key, "qhash": qh, "reason": why}, ip)
    _clear_caches()
    return {"ok": True}


def list_corrections(conn: Connection, limit: int = 100) -> dict:
    """最近的更正和隱藏原句（便於覆核）。"""
    ov = [dict(r) | {"updated_at": _iso(r["updated_at"])} for r in conn.execute(
        select(MarketOverride.__table__).order_by(MarketOverride.updated_at.desc()).limit(limit)).mappings()]
    hd = [dict(r) | {"created_at": _iso(r["created_at"])} for r in conn.execute(
        select(QuoteHidden.__table__).order_by(QuoteHidden.created_at.desc()).limit(limit)).mappings()]
    return {"overrides": ov, "hidden": hd}
