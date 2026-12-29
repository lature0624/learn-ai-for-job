# 用途：技能樹查詢（M2-2，2026-12-01）：按路線列出層級和技能（F-SKL-1）、技能詳情（F-SKL-2 的靜態部分）、
#       工具按地區給默認值（F-SKL-3）。
# M2-3（2026-12-01）：市場依據（內地／香港該路線 JD 中提到技能關鍵詞的份數＋招聘原句）、用戶當前狀態、
#       目標路線和地區（F-SKL-4）。
# M12-1（2026-12-07）：技能樹摘要附 prereqs（前端星圖連線、前置點亮提示）。
# M11-1（2026-12-06）：技能詳情的市場依據擴到 10 個採集市場（用戶地區仍只有內地／香港，不改登錄、語言）。
# 市場依據口徑：路線 A＝job_level.family「设计」、B＝「视频内容」；JD 標題＋全文＋判讀技能中出現任一 match_keywords
#       （不分大小寫的子串匹配）即計 1 份。這是關鍵詞粗算，頁面寫明「提到相關關鍵詞」。
from __future__ import annotations

import re
import threading
import time

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import Question, Skill, SkillTier, UserPref, UserSkillStatus
from .opportunity import AI_LEVELS, MARKETS as OPP_MARKETS, ROUTES as OPP_ROUTES, _platform, load_hidden, quote_hidden
from .skill_seed import KIT_NOTE, KIT_SKILLS, OPS_KIT, PC_NOTE, PC_SKILLS, REGIONS, ROUTE_TITLE_RE, ROUTES, STAGES
from .toolkits import tools_for

COMBO_LABEL = {"micro": "微驗證", "work": "作品驗證"}
SUMMARY = ("code", "name", "status", "needs_desktop")


def _combo_text(combo: list[dict]) -> str:
    """驗證組合的中文說明，如「微驗證 1 題＋作品驗證 1 題」。"""
    return "＋".join(f"{COMBO_LABEL[c['kind']]} {c['count']} 題" for c in combo)


def _rows(conn: Connection, route: str) -> tuple[list[dict], list[dict]]:
    t = [dict(r._mapping) for r in conn.execute(
        select(SkillTier.code, SkillTier.level_no, SkillTier.name, SkillTier.is_open)
        .where(SkillTier.route == route).order_by(SkillTier.sort))]
    s = [dict(r._mapping) for r in conn.execute(
        select(*[c for c in Skill.__table__.c]).where(Skill.route == route).order_by(Skill.tier, Skill.sort))]
    return t, s


def tree(conn: Connection, route: str, region: str = "mainland", user_id: int | None = None) -> dict:
    """技能樹：路線名、各層（未開放的層 skills 為空、coming_soon=True）、每項摘要、地區默認工具、
    市場依據份數；登錄時附每項的用戶狀態（未登錄 my=None）。"""
    tiers, skills = _rows(conn, route)
    mine = user_status(conn, user_id, [s["code"] for s in skills]) if user_id else None
    counts = basis_counts(conn, route, region)
    out = []
    for t in tiers:
        items = [{**{k: s[k] for k in SUMMARY}, "verify": _combo_text(s["verify_combo"]), "tools": tools_for(s["code"], region),
                  "jd_count": counts.get(s["code"], 0),
                  "prereqs": list(s["prereqs"] or []),  # M12-1：星圖連線與前置點亮規則
                  "my": mine.get(s["code"]) if mine is not None else None}
                 for s in skills if s["tier"] == t["code"] and t["is_open"]]
        out.append({"code": t["code"], "level_no": t["level_no"], "name": t["name"],
                    "coming_soon": not t["is_open"], "skills": items})
    return {"route": route, "route_name": ROUTES[route], "region": region, "region_name": REGIONS[region],
            "tiers": out, "jd_total": counts.get("_total", 0),
            "logged_in": user_id is not None,
            "stages": [{"code": c, "name": n} for c, n in STAGES]}


def detail(conn: Connection, code: str, region: str = "mainland", user_id: int | None = None) -> dict | None:
    """技能詳情；不存在返回 None。match_keywords、combo_confirmed 屬內部字段，不對外。
    M2-3 起附市場依據（兩地份數＋原句）、學習鏈接位（M5 前為空）、測試入口（M3 前不可用）、用戶狀態。"""
    row = conn.execute(select(*[c for c in Skill.__table__.c]).where(Skill.code == code)).first()
    if row is None:
        return None
    s = dict(row._mapping)
    if s["route"] not in ROUTES:  # M13-5：未開放路線（PENDING_ROUTES）對用戶等同不存在
        return None
    tier = conn.execute(select(SkillTier.name, SkillTier.is_open).where(SkillTier.code == s["tier"])).one()
    names = dict(conn.execute(select(Skill.code, Skill.name).where(Skill.code.in_(s["prereqs"] or [""]))).all())
    from . import courses
    from .frontier import updated_on
    return {
        "code": s["code"], "name": s["name"], "route": s["route"], "route_name": ROUTES[s["route"]],
        "tier": s["tier"], "tier_name": tier.name, "status": s["status"] if tier.is_open else "coming_soon",
        "region": region, "jd_basis": s["jd_basis"],
        "verify": {"methods": s["verify_methods"], "combo": s["verify_combo"], "text": _combo_text(s["verify_combo"]),
                   "needs_desktop": s["needs_desktop"],
                   "kit": KIT_NOTE if s["code"] in KIT_SKILLS else PC_NOTE if s["code"] in PC_SKILLS else OPS_KIT.get(s["code"])},  # M15-1：需自備實物器材
        "rubric": s["rubric"], "evidence": s["evidence"], "learn_topics": s["learn_topics"],
        "tools": tools_for(s["code"], region),
        "prereqs": [{"code": c, "name": names.get(c, c)} for c in s["prereqs"]],
        "market": market_basis(conn, s, region),
        "courses": courses.for_skill(s["code"]),  # M17-5b：外部圖文課程，只放鏈接
        "learn_links": [],  # M5 學習鏈接（用戶共建、點讚排序）上線前為空
        "test": _test_entry(conn, s["code"], tier.is_open, user_id), "updated_on": updated_on(conn, s["code"]),  # M17-4
        "my": user_status(conn, user_id, [s["code"]])[s["code"]] if user_id else None,
        "stages": [{"code": c, "name": n} for c, n in STAGES],
    }


def _test_entry(conn: Connection, code: str, tier_open: bool, user_id: int | None = None) -> dict:
    """測試入口（M3-2d）：該級已開放且有「已審核＋題圖就緒＋題型已開放」的微驗證題才可用；不按用戶區分。
    M3-3：已登錄時附 quota（次數狀態）；不可開新題時 available 仍為 True，由前端按 quota.allowed 顯示原因。"""
    from .attempts import prompt_gen_paused, skill_qtype_count, skill_question_count  # 延遲導入，避免循環依賴
    from . import ai_logs, live_data, live_fw, live_hw, live_ops, live_sch, live_shot, live_soft, live_ui
    n = skill_question_count(conn, code) if tier_open else 0
    paused = tier_open and prompt_gen_paused(conn, code)  # 2026-12-13：文字模型欠費，寫提示詞題暫停
    if n:
        out = {"available": True, "kind": "micro", "note": "手机上完成的限时小测，开始后计时，答完一项不能返回修改",
               "ai_policy": ai_logs.POLICY_SKILL, "quota": None}  # M11-3：作答允許 AI
        if paused:
            out["notice"] = "写提示词小测暂停（AI 服务恢复后自动开放）；现在开始的是作品题，48 小时内完成"
        if code in live_soft.SKILLS:  # M17-3b：兩步都過才到平台初評
            out["notice"] = "先过一道选择题，再做上机题：当场拿到材料，用自己的电脑和工具做完，交文件或链接，限时 2 小时"
        if code in live_ops.SKILLS:  # M17-8 ④b：同上
            out["notice"] = live_ops.notice(code)
        if code in live_data.SKILLS:  # M17-9 ④：同上
            out["notice"] = live_data.NOTICE
        if code in live_ui.SKILLS:  # M17-11 ④：同上
            out["notice"] = live_ui.NOTICE
        if code in live_fw.SKILLS:  # M17-12d：同上
            out["notice"] = live_fw.NOTICE
        if code in live_hw.SKILLS:  # M17-12e：同上
            out["notice"] = live_hw.NOTICE
        if code in live_sch.SKILLS:  # M17-12e：同上
            out["notice"] = live_sch.NOTICE
        if code in live_shot.SKILLS:  # M17-12e：同上
            out["notice"] = live_shot.NOTICE
        if conn.execute(select(Question.id).where(Question.skill_code == code, Question.qtype == "mcp_task", Question.status == "approved").limit(1)).first():
            out["notice"] = "先和你的 AI 一起做一道协作题，限时 1 小时；过了再做一道选择题"  # M19：有協作題的先出協作題
            if code in live_ops.HANDS:  # M19-7：拍實物的三類各過一道
                out["notice"] = ("先和你的 AI 一起做一道协作题，限时 1 小时；过了再做一道选择题，最后做一道动手题："
                                 "用自己的旧电脑或家里的小物件操作并连续录像，限时 2 小时")
        elif skill_question_count(conn, code, hands_on=True) == n == skill_qtype_count(conn, code, "work_brief"):  # M19-11：只有 48 小時作品題的技能
            out["note"] = "48 小时内完成，可以分多次做，内容自动保存"
            out["notice"] = "和你的 AI 一起做一件完整的作品：AI 可以直接把文件和说明交上来，你验收后交卷"
        if user_id:
            from . import quota
            out["quota"] = quota.status(conn, user_id, code)
        if user_id:
            from .attempts import last_attempt
            out["last_attempt"] = last_attempt(conn, user_id, code)  # M3-4：上次結果入口
        return out
    if paused:
        return {"available": False, "note": "写提示词小测暂停，AI 服务恢复后自动开放"}
    return {"available": False, "note": "这项技能的测试题还在准备中，题目审核完成后开放"}


# ---- M2-3：市場依據 ----
MARKET_OF = {"mainland": "中國內地", "hk": "香港"}  # 用戶地區 → src_jobs.market（登錄、語言、地區偏好仍只有這兩地）
# M11-1（2026-12-06）：市場依據改為 10 地（不設國家隔閡）；用戶地區排第一，其餘按該路線 JD 份數從多到少
MARKET_NAME = {"中國內地": "內地", "香港": "香港", "美國": "美國", "加拿大": "加拿大", "英國": "英國", "日本": "日本",
               "新加坡": "新加坡", "法國": "法國", "德國": "德國", "澳大利亞": "澳大利亞"}
BASIS_MARKETS = tuple(OPP_MARKETS)
QUOTES_MAX = 5
_BASIS_SQL = """
SELECT j.key, j.market, j.source, j.first_seen, l.title_std,
       lower(coalesce(j.title,'') || ' ' || coalesce(j.description,'') || ' ' || coalesce(l.skills::text,'')) AS txt,
       coalesce(o.ai_level, a.level) AS ai_level, a.skills AS ai_skills
FROM src_job_level l JOIN src_jobs j ON j.key = l.key LEFT JOIN src_ai_llm a ON a.key = l.key
LEFT JOIN market_overrides o ON o.key = l.key
WHERE coalesce(o.family, l.family) = :fam AND j.market = ANY(:markets) AND NOT coalesce(o.exclude, false)
"""
# 路線 D（2026-12-13）按職位名稱歸類，直接讀職缺鏡像。2026-12-14 起判讀已有「AI应用」類別（機會頁用），但技能頁寫明的依據
# （各技能 jd_basis 的份數）是按職位名稱統計的，所以這裡口徑不變；要併回上式須同時重算 jd_basis
_BASIS_TITLE_SQL = """
SELECT j.key, j.market, j.source, j.first_seen, j.title AS title_std,
       lower(coalesce(j.title,'') || ' ' || coalesce(j.description,'')) AS txt,
       coalesce(o.ai_level, a.level) AS ai_level, a.skills AS ai_skills
FROM src_jobs j LEFT JOIN src_ai_llm a ON a.key = j.key LEFT JOIN market_overrides o ON o.key = j.key
WHERE j.title ~* :fam AND j.market = ANY(:markets) AND NOT coalesce(o.exclude, false)
"""
_bcache: dict = {}
_block = threading.Lock()
CACHE_SECONDS = 300
CACHE_MAX = 86400  # 職缺沒有重新同步時，緩存最多沿用一天


def _basis_load(conn: Connection, route: str) -> tuple[list[dict], set]:
    """某路線 10 地的 JD 及後台隱藏原句集合（進程緩存）。滿 5 分鐘後只查一次同步時間，
    沒有新同步就繼續用，不重算（2026-12-14：路線 D 重算要約 4 秒）；後台改更正、原句或技能時會 clear_cache。每行 hits＝命中的技能代碼集合。
    2026-12-13（M15-5）：JD 全文只在流式讀取時用來算命中，不留在緩存；原句只留用戶地區（內地／香港）的。
    之前三條路線的全文常駐內存，路線 C 開放後 API 超過 MemoryHigh 被內核限速，全站 504。"""
    hit = _bcache.get(route)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:     # 新鮮的直接用，不等別的路線重算（2026-12-20）
        return hit[1], hit[2]
    with _block:      # 重算逐條來，避免幾條同時算時內存疊高
        hit = _bcache.get(route)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1], hit[2]
        synced = conn.execute(text("SELECT value FROM app_meta WHERE key = 'jobs_sync_at'")).scalar()
        if hit and hit[3] == synced and time.monotonic() - hit[4] < CACHE_MAX:
            _bcache[route] = (time.monotonic(), *hit[1:])
            return hit[1], hit[2]
        kws = {c: list(k or []) for c, k in conn.execute(
            select(Skill.code, Skill.match_keywords).where(Skill.route == route)).all()}
        hidden = load_hidden(conn)
        quote_markets, rows, seen = set(MARKET_OF.values()), [], {}
        by_title = ROUTE_TITLE_RE.get(route)
        for r in conn.execute(text(_BASIS_TITLE_SQL if by_title else _BASIS_SQL),
                              {"fam": by_title or OPP_ROUTES[route]["family"], "markets": list(BASIS_MARKETS)},
                              execution_options={"yield_per": 200}).mappings():
            d = dict(r)
            txt = d.pop("txt")
            hits = frozenset(c for c, k in kws.items() if _hit(txt, k))
            d["hits"] = seen.setdefault(hits, hits)  # 相同組合共用一個對象
            if d["market"] not in quote_markets or d["ai_level"] not in AI_LEVELS:
                d["ai_skills"] = None
            rows.append(d)
        now = time.monotonic()
        _bcache[route] = (now, rows, hidden, synced, now)
        return rows, hidden


def warm() -> None:
    """逐條算好所有路線的市場依據（2026-12-20：重啟後每條要約 5 秒，七條排隊時第一位用戶會等半分鐘）。"""
    from .db import get_engine
    for route in ROUTES:
        with get_engine().connect() as c:
            _basis_load(c, route)


def keep_warm() -> None:
    """正式服務啟動後在背景線程運行：先算好，之後每隔一段時間續期；職缺同步後也由它重算。"""
    import logging
    while True:
        try:
            warm()
        except Exception:  # noqa: BLE001  算不了就下一輪再試，頁面請求仍會自己算
            logging.getLogger(__name__).warning("市場依據預算失敗", exc_info=True)
        time.sleep(CACHE_SECONDS + 10)


def _basis_rows(conn: Connection, route: str) -> list[dict]:
    """某路線 10 地的 JD（已疊加後台更正）。"""
    return _basis_load(conn, route)[0]


def clear_cache() -> None:
    """清空市場依據緩存（測試用）。"""
    with _block:
        _bcache.clear()


def _hit(txt: str, kws: list[str]) -> bool:
    """任一關鍵詞命中（txt 已轉小寫）；以「=」開頭的須整詞匹配，前後不可緊接英文字母或數字。"""
    return any(re.search(rf"(?<![a-z0-9]){re.escape(k[1:])}(?![a-z0-9])", txt) if k[0] == "=" else k in txt for k in kws)


def basis_counts(conn: Connection, route: str, region: str) -> dict:
    """技能樹用：該地區該路線每項技能命中的 JD 份數；_total 為該地區該路線 JD 總數。"""
    m = MARKET_OF[region]
    rows = [r for r in _basis_rows(conn, route) if r["market"] == m]
    codes = conn.execute(select(Skill.code).where(Skill.route == route)).scalars().all()
    out = {c: sum(c in r["hits"] for r in rows) for c in codes}
    out["_total"] = len(rows)
    return out


def market_basis(conn: Connection, s: dict, region: str) -> dict:
    """技能詳情用：10 地份數（當前地區排第一，其餘按 JD 總數從多到少）＋當前地區最多 5 條招聘原句
    （只給判讀短句＋中文翻譯，不給原站鏈接）。region 為內地／香港時給地區代碼，其餘市場 region 為市場原名。"""
    rows, hidden = _basis_load(conn, s["route"])
    kws = s["match_keywords"] or []
    code_of = {v: k for k, v in MARKET_OF.items()}
    markets = []
    for mk in BASIS_MARKETS:
        R = [r for r in rows if r["market"] == mk]
        hit = sum(s["code"] in r["hits"] for r in R)
        rg = code_of.get(mk, mk)
        markets.append({"region": rg, "region_name": REGIONS.get(rg) or MARKET_NAME.get(mk, mk), "market": mk,
                        "hit": hit, "total": len(R), "share": round(hit / len(R), 4) if R else None})
    markets.sort(key=lambda x: (x["region"] != region, x["region"] not in MARKET_OF, -x["total"], x["market"]))
    quotes = []
    for r in rows:
        if r["market"] != MARKET_OF[region] or r["ai_level"] not in AI_LEVELS:
            continue
        for q in r["ai_skills"] or []:
            if not isinstance(q, dict) or q.get("level") not in AI_LEVELS:
                continue
            ev = (q.get("evidence") or "").strip()
            tools = " ".join(t for t in (q.get("tools") or []) if isinstance(t, str))
            if not ev or not _hit(f"{q.get('skill') or ''} {ev} {tools}".lower(), kws) \
                    or quote_hidden(hidden, r["key"], ev):
                continue
            zh = (q.get("evidence_zh") or "").strip()
            quotes.append({"text": ev[:300], "text_zh": zh[:300] if zh and zh != ev else None,
                           "title": r["title_std"], "platform": _platform(r["source"] or ""), "date": r["first_seen"]})
    quotes.sort(key=lambda x: x["date"] or "", reverse=True)
    return {"markets": markets, "quotes": quotes[:QUOTES_MAX], "quotes_total": len(quotes),
            "note": "按招聘信息中提到相关关键词的份数粗算；原句为 AI 从招聘信息中摘出的短句"}


# ---- M2-3：用戶狀態 ----
STAGE_NAME = dict(STAGES)


def user_status(conn: Connection, user_id: int, codes: list[str]) -> dict:
    """用戶在給定技能上的狀態；沒有記錄的為「未開始」。各來源分開給（同行、僱主在 M6、wylao 接入前為空）。"""
    got = {r.skill_code: r for r in conn.execute(select(*UserSkillStatus.__table__.c).where(
        UserSkillStatus.user_id == user_id, UserSkillStatus.skill_code.in_(codes)))}
    from . import rechecks
    rcs = rechecks.active(conn, user_id)
    out = {}
    for c in codes:
        r = got.get(c)
        stage = r.stage if r else "not_started"
        out[c] = {"stage": stage, "stage_name": STAGE_NAME.get(stage, stage),
                  "passed_count": r.passed_count if r else 0, "in_goal": bool(r and r.in_goal),
                  "stage_at": r.stage_at.isoformat() if r and r.stage_at else None,
                  "sources": {"platform": r.passed_count if r else 0, "peer": None, "employer": None},
                  "peer_pending": None}
        rc = rcs.get(c)
        out[c]["recheck"] = rc  # M17-12：待複核／待重新驗證（只給本人）
        if rc:
            out[c]["stage_name"] = rc["label"]
        if stage == "platform_initial":  # M6-6：F-REV-7「待同行」標示
            from . import reviewers
            out[c]["peer_pending"] = reviewers.peer_pending(conn, c, stage)
    return out


# ---- M2-3：目標路線和地區（F-SKL-4） ----
def get_prefs(conn: Connection, user_id: int) -> dict | None:
    """讀用戶的目標路線和地區；未設置返回 None。"""
    r = conn.execute(select(UserPref.routes, UserPref.region).where(UserPref.user_id == user_id)).first()
    return {"routes": list(r.routes), "region": r.region} if r else None


def set_prefs(conn: Connection, user_id: int, routes: list[str], region: str) -> dict:
    """保存目標路線（去重、按 A、B 排序）和地區；返回保存後的值。"""
    rs = sorted(set(routes))
    stmt = insert(UserPref).values(user_id=user_id, routes=rs, region=region)
    conn.execute(stmt.on_conflict_do_update(index_elements=[UserPref.user_id],
                                            set_={"routes": rs, "region": region, "updated_at": text("now()")}))
    return {"routes": rs, "region": region}
