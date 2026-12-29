# 用途：前沿技能雷達（M17-1，2026-12-20；首版 2026-12-13 在 tools/skill_radar.py，已併入）。每週統計職缺庫裡各工具／做法的
#       職缺數、僱主數、地區數和原句，判定觀察／試學／正式／退役，並列出詞庫沒有收錄的新詞；結果存 radar_weeks、radar_items。
# 不調用任何模型：新詞取自每晚已判讀的工具名（ai_llm.tools）和技能名中帶英文字母的（job_level.skills），並要求在 JD 原文出現。
# 口徑：路線按職位名稱歸類，一份職缺可屬多條路線；只統計屬於任一路線的職缺；同一句話重複出現只算一條原句。
# 門檻見方案第五節（02-市场与技能情报/前沿技能更新機制-方案-20261213.md）：
#   watch 觀察＝≥5 家僱主；trial 試學＝再加 ≥2 地、≥10 條原句；需求再達 ≥20 家僱主時，有對應技能且正式題在架＝formal，否則＝ready（待補技能或題目）；
#   retire 退役建議＝曾達試學，其後連續 12 份快照的近 28 天數據都低於試學門檻。只是建議，不會自動下架任何內容；
#   「題目測過純 AI 基線」和「工具停服」程序看不出來，要人工核對。
# 漲跌：採集滿 8 週才算；近 28 天對前 28 天，只比兩段都跑過的同一批（地區, 搜尋詞），避免新加搜尋詞造成假漲跌。
# 用法：python -m pathpilot.radar snapshot [--date YYYY-MM-DD] [--dry-run] ；python -m pathpilot.radar report
from __future__ import annotations

import argparse
import collections
import json
import math
import re
import sqlite3
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, insert, select
from sqlalchemy.engine import Connection

from .jobsync import DEFAULT_SQLITE, open_sqlite
from .models import RadarItem, RadarWeek, Skill
from .route_titles import ROUTE_TITLE_RE

WINDOW, RECENT = 180, 28  # 門檻看近 6 個月；退役和漲跌看近 28 天
WATCH_FIRMS, TRIAL_MARKETS, TRIAL_QUOTES, FORMAL_FIRMS = 5, 2, 10, 20
RETIRE_WEEKS = 12
MIN_RECENT_JOBS = 100     # 近 28 天職缺少於此數時不累計低於門檻的週數（多半是採集出問題）
TREND_DAYS = 56
TREND_MIN_HITS = 20
STALE_DAYS = 3            # 職缺庫超過幾天沒更新就不出快照
EVIDENCE_MAX, EVIDENCE_PER_MARKET = 10, 3
ALL = "*"

ROUTE_RE = {k: re.compile(v.replace(r"\y", r"\b"), re.I) for k, v in {
    "A": r"graphic|visual design|brand design|視覺|视觉设计|平面|美工|创意设计|創意設計",
    "B": r"\bvideo|视频|視頻|影片|剪辑|剪輯|短剧|短劇|aigc|motion design|动画|動畫",
    "C": r"hardware eng|firmware|embedded|嵌入式|硬件|單片機|单片机|\bpcb\b|電子工程|电子工程|robotic|机器人|機器人",
    **ROUTE_TITLE_RE}.items()}

# 詞庫：名稱 → (正則, 對應技能代碼)。代碼為空＝技能樹還沒有對應內容
TERMS: dict[str, tuple[str, tuple[str, ...]]] = {
    "AI 智能體": (r"\bai agents?\b|agentic|multi.?agent|智能体|智能體|aiエージェント", ("D1-2",)),
    "智能體框架（LangChain／LangGraph 等）": (r"langchain|langgraph|crewai|\bautogen\b|semantic kernel|llama.?index", ("D1-2",)),
    "RAG 知識庫問答": (r"\brag\b(?! status| rating| report)|retrieval.augmented|检索增强|檢索增強", ("D1-1",)),
    "向量數據庫": (r"vector (data ?base|db|store)|\bpgvector\b|\bpinecone\b|\bmilvus\b|\bqdrant\b|\bweaviate\b|向量数据库|向量資料庫|bases? (de données )?vectorielles?|vektordatenbank", ("D1-1",)),
    "MCP 工具接入": (r"\bmcps?\b(?=.{0,200}(agent|llm|\bai\b|智能))|model context protocol", ("D0-3",)),
    "AI 編程（Claude Code／Codex／Cursor）": (r"claude\s?code|\bcodex\b|\bcursor\b(?=.{0,80}(copilot|claude|codex|\bai\b|windsurf))|github copilot", ("D0-2",)),
    "AI 效果評測（evals）": (r"\bevals\b|llm evaluation|大模型.{0,6}评测|模型评测", ("D1-4",)),
    "上下文工程": (r"context engineering|上下文工程", ("D0-1",)),
    "提示詞設計": (r"prompt (engineering|design|writing)|提示词|提示詞|プロンプト", ("D0-1", "A1-1")),
    "AI 治理與合規": (r"ai governance|responsible ai|eu ai act|nist ai rmf|iso/iec 42001", ("D0-4",)),
    "低代碼工作流（Dify／Coze／n8n）": (r"\bdify\b|\bcoze\b|扣子|\bn8n\b|\bzapier\b|power automate", ("D1-3",)),
    "剪映／CapCut": (r"剪映|capcut", ("B0-1",)),
    "Figma": (r"\bfigma\b", ("G0-3", "A0-2")),
    "Midjourney": (r"midjourney", ("A1-1",)),
    "ComfyUI": (r"comfy\s?ui", ("A1-1",)),
    "Stable Diffusion": (r"stable\s?diffusion", ("A1-1",)),
    "Adobe Firefly": (r"\bfirefly\b", ("A1-1",)),
    "Nano Banana": (r"nano.?banana", ()),
    "LoRA 微調": (r"\bqlora\b|\blora\b(?=.{0,60}(fine.?tun|\bsft\b|\bdpo\b|\bpeft\b|微调|微調|训练|模型|controlnet|comfyui))"
                  r"|(fine.?tun|\bsft\b|\bpeft\b|微调|微調|stable diffusion|controlnet|comfyui)[^\n]{0,60}\blora\b", ("D1-7",)),
    "可靈 Kling": (r"可灵|可靈|\bkling\b", ("B1-3",)),
    "即夢／Seedance": (r"即梦|即夢|seedance|seedream|jimeng", ("B1-3",)),
    "Runway（視頻）": (r"\brunway(ml)?\b(?=.{0,120}(pika|sora|kling|可灵|midjourney|veo|luma|aigc|\bai\b))", ("B1-3",)),
    "Veo": (r"\bveo\s?\d?\b(?=.{0,120}(sora|kling|runway|可灵|midjourney|\bai\b))", ("B1-3",)),
    "Sora": (r"\bsora\b", ("B1-3",)),
    "數字人": (r"数字人|數字人|digital humans?\b|ai avatar", ("B1-2",)),
    "AI 原型（Figma Make／Lovable／v0）": (r"figma make|\blovable\b(?=.{0,80}(bolt|v0|cursor|figma|\bai\b))|\bv0\b(?=.{0,80}(bolt|lovable|cursor|figma))", ("G1-2",)),
    "大模型推理部署（vLLM 等）": (r"\bvllm\b|\bsglang\b|tensorrt-llm|llama\.cpp|\bollama\b", ("D1-6",)),
    "端側 AI": (r"端侧|端側|(?<!cutting[- ])(?<!leading[- ])(?<!bleeding[- ])\bedge ai\b|tinyml|on-device (ai|ml|inference)", ("C1-2",)),
}
TERM_RE = {k: re.compile(v[0], re.I | re.S) for k, v in TERMS.items()}

# 新詞過濾：只由泛稱組成的詞、早已普及的通用技術，不算「新」
GENERIC = frozenset("""ai ml llm llms api apis rest restful sdk sdks tool tools model models generative genai gen agent agents agentic large language
 machine deep learning data science analysis analytics cloud based platform platforms system systems software hardware design designer development engineering
 automation workflow workflows pipeline pipelines video image text content creation editing code coding assistant assistants and of for the with to in on or
 nlp ocr gpu gpus cpu ui ux app apps web seo sem kpi crm erp sop it pc b2b b2c saas qa test testing project management product marketing communication
 english ki ia chatbot chatbots computer vision neural network networks natural processing framework frameworks service services
 app server database databases big security technical support customer management training sales c r go""".split())
COMMON = frozenset(x.strip() for x in """python, java, javascript, typescript, c++, c#, c/c++, sql, nosql, mysql, postgresql, mongodb, redis, sql server, html, css, html5, html/css,
 react, vue, angular, node.js, nodejs, next.js, php, ruby, scala, rust, kotlin, swift, golang, bash, powershell, git, github, gitlab, github actions, jira, confluence,
 docker, kubernetes, k8s, terraform, ansible, jenkins, linux, unix, windows, macos, aws, azure, gcp, google, google cloud, google cloud platform, microsoft, microsoft azure,
 azure devops, ci/cd, devops, agile, scrum, excel, word, powerpoint, outlook, office, microsoft office, ms office, microsoft excel, microsoft word, microsoft powerpoint,
 microsoft 365, office 365, google workspace, sharepoint, teams, microsoft teams, slack, notion, trello, asana, photoshop, illustrator, indesign, premiere, premiere pro,
 after effects, adobe, adobe photoshop, adobe illustrator, adobe indesign, adobe premiere pro, adobe premiere, adobe after effects, adobe creative suite,
 adobe creative cloud, creative cloud, creative suite, lightroom, adobe acrobat, canva, final cut pro, davinci resolve, cinema 4d, blender, maya, 3ds max, coreldraw,
 autocad, solidworks, matlab, labview, altium designer, verilog, vhdl, fpga, rtos, arm, spi, i2c, uart, can, usb, tcp/ip, http, https, json, xml, yaml, graphql,
 spring, spring boot, django, flask, net, .net, asp.net, pandas, numpy, scikit-learn, tensorflow, pytorch, keras, opencv, spark, hadoop, kafka, airflow, tableau, power bi,
 power query, dax, looker, sap, salesforce, oracle, servicenow, wordpress, shopify, google analytics, google ads, facebook, instagram, tiktok, youtube, linkedin, twitter,
 c语言, pcb设计, make, lora, vs code, visual studio, visual studio code, pydantic""".replace("\n", " ").split(","))  # make 和動詞分不開；lora 有無線通信的同名詞，由 TERMS 帶上下文認

_ESC = re.compile(r"\\([-_.*+#&()\[\]~>|!`])")
_NL = re.compile(r"(?:&#)?x5c;n")  # 國聘部分 JD 的轉義殘缺：「x5c;n」＝換行，「xff1a;」＝「：」
_ENT = re.compile(r"(?:&#)?x([0-9a-f]{4});")
_SPLIT = re.compile(r"[。！？；\n•●▪]+|(?<=[a-z0-9)][.!?;])\s+")


def clean(s: str | None) -> str:
    """JD 原文去 Markdown 轉義和粗體標記（源文有「AI\\-enabled」這類寫法）。"""
    s = _ENT.sub(lambda m: chr(int(m[1], 16)), _NL.sub("\n", s or ""))
    return _ESC.sub(r"\1", s).replace("**", "")


def quote_at(body: str, pos: int, width: int = 160) -> str:
    """取命中位置所在的一句；過長時截取命中處前後。"""
    start, end = 0, len(body)
    for m in _SPLIT.finditer(body, max(0, pos - 600), min(len(body), pos + 600)):
        if m.end() <= pos:
            start = m.end()
        elif m.start() > pos:
            end = m.start()
            break
    if pos - start > width // 2 and end - start > width:
        start = pos - width // 2
    return " ".join(body[start:min(end, start + width)].split()).strip("-*# ·")


def norm_word(w: object) -> str:
    """工具名統一寫法：全半形、大小寫、空白。"""
    return " ".join(unicodedata.normalize("NFKC", str(w)).lower().split()).strip(" .,;:·")


def is_candidate(w: str, tree: frozenset[str] = frozenset()) -> bool:
    """是否值得列為新詞：不是詞庫已有、技能樹已有、泛稱或通用技術。"""
    if not 2 <= len(w) <= 40 or w in COMMON or w in tree or any(r.search(w) for r in TERM_RE.values()):
        return False
    return not all(t in GENERIC for t in re.split(r"[\s/()&+,-]+", w) if t)


@dataclass
class Hit:
    """一個詞在一條路線裡的累計。"""

    jobs: int = 0
    jobs_28: int = 0
    firms: set = field(default_factory=set)
    quotes: set = field(default_factory=set)
    firms_28: set = field(default_factory=set)
    quotes_28: set = field(default_factory=set)
    markets: collections.Counter = field(default_factory=collections.Counter)
    markets_28: set = field(default_factory=set)
    routes: collections.Counter = field(default_factory=collections.Counter)
    evidence: list = field(default_factory=list)
    cur: int = 0   # 漲跌用：近 28 天、前 28 天（同一批搜尋詞）
    prev: int = 0

    def add(self, job: dict, quote: str) -> None:
        """記一份職缺。"""
        qk = re.sub(r"\W+", "", quote).lower()[:80]
        self.jobs += 1
        self.markets[job["market"]] += 1
        if job["firm"]:
            self.firms.add(job["firm"])
        if qk not in self.quotes and self._room(job["market"]):
            self.evidence.append({"key": job["key"], "market": job["market"], "company": job["company"] or "", "title": job["title"] or "", "quote": quote})
        self.quotes.add(qk)
        if job["recent"]:
            self.jobs_28 += 1
            self.markets_28.add(job["market"])
            self.quotes_28.add(qk)
            if job["firm"]:
                self.firms_28.add(job["firm"])
        self.cur += job["half"] == 1
        self.prev += job["half"] == 2

    def _room(self, market: str) -> bool:
        return len(self.evidence) < EVIDENCE_MAX and sum(e["market"] == market for e in self.evidence) < EVIDENCE_PER_MARKET


def demand(firms: int, markets: int, quotes: int) -> str:
    """只看職缺需求的級別：none／watch／trial／ready。"""
    if firms < WATCH_FIRMS:
        return "none"
    if markets < TRIAL_MARKETS or quotes < TRIAL_QUOTES:
        return "watch"
    return "ready" if firms >= FORMAL_FIRMS else "trial"


def trend_of(cur: int, cur_n: int, prev: int, prev_n: int) -> str | None:
    """兩段占比的漲跌：相差 ≥25% 且兩比例檢驗 |z| ≥ 2 才算漲或跌；樣本不足為 None。"""
    if not cur_n or not prev_n or cur + prev < TREND_MIN_HITS:
        return None
    a, b, p = cur / cur_n, prev / prev_n, (cur + prev) / (cur_n + prev_n)
    se = math.sqrt(p * (1 - p) * (1 / cur_n + 1 / prev_n))
    if not se or abs(a - b) / se < 2 or (b and 0.8 < a / b < 1.25):
        return "flat"
    return "up" if a > b else "down"


def _both_halves(src: sqlite3.Connection, as_of: date) -> set:
    """兩個 28 天都實際跑過的（地區, 搜尋詞）。"""
    mid, lo, hi = (as_of - timedelta(days=d) for d in (RECENT, TREND_DAYS, 0))
    seen = collections.defaultdict(set)
    for market, query, day in src.execute("SELECT DISTINCT market, query, substr(started,1,10) FROM runs WHERE seen > 0"):
        if lo.isoformat() < day <= hi.isoformat():
            seen[(market, query)].add(day > mid.isoformat())
    return {k for k, v in seen.items() if len(v) == 2}


def scan(src: sqlite3.Connection, as_of: date, tree: frozenset[str] = frozenset()) -> dict:
    """掃一遍職缺庫，返回各路線職缺數、詞庫命中和新詞命中（未套門檻）。"""
    since, recent = as_of - timedelta(days=WINDOW), as_of - timedelta(days=RECENT)
    first, last = src.execute("SELECT min(first_seen), max(last_seen) FROM jobs").fetchone()
    if not first:
        raise RuntimeError("職缺庫是空的")
    first_day, last_day = date.fromisoformat(first[:10]), date.fromisoformat(last[:10])
    trend_ok = (as_of - first_day).days >= TREND_DAYS
    same = _both_halves(src, as_of) if trend_ok else set()
    jobs, jobs_28, cur_n, prev_n = (collections.Counter() for _ in range(4))
    terms, words = collections.defaultdict(Hit), collections.defaultdict(Hit)
    cand: dict[str, bool] = {}
    rows = src.execute(
        "SELECT j.key, j.market, j.title, j.company, j.description, j.query, substr(j.first_seen,1,10), a.skills, l.skills FROM jobs j "
        "LEFT JOIN ai_llm a ON a.key=j.key LEFT JOIN job_level l ON l.key=j.key "
        "WHERE substr(j.first_seen,1,10) > ? AND substr(j.first_seen,1,10) <= ? ORDER BY j.first_seen DESC, j.key", (since.isoformat(), as_of.isoformat()))
    for key, market, title, company, desc, query, seen, ai, level in rows:
        routes = [r for r, rx in ROUTE_RE.items() if rx.search(title or "")]
        if not routes:
            continue
        half = 0
        if (market, query) in same:
            half = 1 if seen > recent.isoformat() else 2 if seen > (as_of - timedelta(days=TREND_DAYS)).isoformat() else 0
        job = {"key": key, "market": market, "title": title, "company": company, "firm": (company or "").strip().lower(),
               "recent": seen > recent.isoformat(), "half": half}
        for r in (*routes, ALL):
            jobs[r] += 1
            jobs_28[r] += job["recent"]
            cur_n[r] += half == 1
            prev_n[r] += half == 2
        body = f"{clean(title)}\n{clean(desc)}"
        for name, rx in TERM_RE.items():
            m = rx.search(body)
            if m:
                q = quote_at(body, m.start())
                for r in (*routes, ALL):
                    terms[(r, name)].add(job, q)
                terms[(ALL, name)].routes.update(routes)
        low = None
        for w in _words(ai, level):
            if w not in cand:
                cand[w] = is_candidate(w, tree)
            if not cand[w]:
                continue
            low = body.lower() if low is None else low
            m = re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", low)
            if m:
                words[(ALL, w)].add(job, quote_at(body, min(m.start(), len(body) - 1)))
                words[(ALL, w)].routes.update(routes)
    return {"first": first_day, "last": last_day, "trend_ok": trend_ok, "jobs": jobs, "jobs_28": jobs_28, "cur_n": cur_n, "prev_n": prev_n,
            "term": terms, "word": words}


def _words(ai: str | None, level: str | None) -> set[str]:
    """一份職缺已判讀出的工具名；技能名只取帶英文字母的（中文技能名多是泛稱）。"""
    out = set()
    for raw, is_ai in ((ai, True), (level, False)):
        try:
            data = json.loads(raw) if raw else []
        except ValueError:
            continue
        for x in data if isinstance(data, list) else []:
            if is_ai:
                out.update(norm_word(t) for t in ((x.get("tools") or []) if isinstance(x, dict) else []))
            elif isinstance(x, str) and re.search("[A-Za-z]", x):
                out.add(norm_word(x))
    return out - {""}


def _prev(conn: Connection, week: date) -> tuple[dict, set, set, bool]:
    """上一份快照的各項、曾達試學的項、以前出現過的新詞、是否已有更早的快照。"""
    last = conn.execute(select(RadarWeek.week).where(RadarWeek.week < week).order_by(RadarWeek.week.desc()).limit(1)).scalar()
    if not last:
        return {}, set(), set(), False
    I = RadarItem
    prev = {(r.kind, r.route, r.name): r for r in conn.execute(select(I.kind, I.route, I.name, I.state, I.state_since, I.low_weeks).where(I.week == last))}
    ever = {tuple(r) for r in conn.execute(select(I.kind, I.route, I.name).where(I.week < week, I.state.in_(("trial", "ready", "formal", "retire"))).distinct())}
    known = set(conn.execute(select(I.name).where(I.week < week, I.kind == "word").distinct()).scalars())
    return prev, ever, known, True


def build(conn: Connection, src: sqlite3.Connection, as_of: date) -> tuple[dict, list[dict]]:
    """算出一份快照（不寫庫）：(radar_weeks 行, radar_items 行列表)。"""
    from .attempts import skill_question_count

    week = as_of - timedelta(days=as_of.weekday())
    skills = conn.execute(select(Skill.code, Skill.match_keywords)).all()
    tree = frozenset(norm_word(k.lstrip("=")) for s in skills for k in (s.match_keywords or []))
    codes_in_tree = {s.code for s in skills}
    s = scan(src, as_of, tree)
    if (as_of - s["last"]).days > STALE_DAYS:
        raise RuntimeError(f"職缺庫停在 {s['last']}，超過 {STALE_DAYS} 天沒更新，不出快照")
    exam = {c: skill_question_count(conn, c) > 0 for t in TERMS.values() for c in t[1] if c in codes_in_tree}
    prev, ever, known, has_prev = _prev(conn, week)
    recent_ok = (as_of - s["first"]).days >= RECENT
    items = []
    for kind in ("term", "word"):
        hits = dict(s[kind])
        if kind == "term":  # 已完全沒人提的詞也要留一行，才能累計退役週數
            hits.update({(r, n): Hit() for k, r, n in ever if k == kind and n in TERMS and (r, n) not in hits})
        for (route, name), h in hits.items():
            k = (kind, route, name)
            if kind == "word" and len(h.firms) < WATCH_FIRMS:
                continue
            codes = [c for c in TERMS[name][1] if c in codes_in_tree] if kind == "term" else []
            state = demand(len(h.firms), len(h.markets), len(h.quotes))
            if state == "ready" and any(exam[c] for c in codes):
                state = "formal"
            low = prev[k].low_weeks if k in prev else 0
            if recent_ok and s["jobs_28"][route] >= MIN_RECENT_JOBS:
                low = low + 1 if demand(len(h.firms_28), len(h.markets_28), len(h.quotes_28)) in ("none", "watch") else 0
            if k in ever and low >= RETIRE_WEEKS:
                state = "retire"
            items.append({
                "week": week, "kind": kind, "route": route, "name": name, "jobs": h.jobs, "firms": len(h.firms), "quotes": len(h.quotes),
                "jobs_28": h.jobs_28, "markets": dict(h.markets.most_common()), "routes": dict(h.routes.most_common()),
                "evidence": h.evidence if route == ALL else [], "codes": codes, "state": state,
                "state_since": prev[k].state_since if k in prev and prev[k].state == state else week, "low_weeks": low,
                "is_new": kind == "word" and has_prev and name not in known,
                "trend": trend_of(h.cur, s["cur_n"][route], h.prev, s["prev_n"][route]) if s["trend_ok"] else None})
    return ({"week": week, "as_of": as_of, "collect_from": s["first"], "jobs": dict(s["jobs"]), "jobs_28": dict(s["jobs_28"])}, items)


def save(conn: Connection, head: dict, items: list[dict]) -> None:
    """寫入快照；同一週重跑先刪後寫。調用方負責提交。"""
    conn.execute(delete(RadarWeek).where(RadarWeek.week == head["week"]))
    conn.execute(insert(RadarWeek), [head])
    if items:
        conn.execute(insert(RadarItem), items)


STATE_NAME = {"formal": "正式", "ready": "需求達標，待補技能或題目", "trial": "試學", "watch": "觀察", "retire": "退役建議", "none": "未達觀察"}
TREND_NAME = {"up": "升", "down": "降", "flat": "平", None: "—"}


def report(head: dict, items: list[dict], words: int = 40) -> str:
    """快照轉 Markdown。"""
    jobs, out = head["jobs"], []
    out.append(f"# 前沿雷達 {head['week']}（截止 {head['as_of']}，職缺從 {head['collect_from']} 起，共 {jobs.get(ALL, 0)} 份）")
    for route in (ALL, *ROUTE_RE):
        rows = sorted((i for i in items if i["kind"] == "term" and i["route"] == route and i["state"] != "none"), key=lambda i: (-i["jobs"], i["name"]))
        if not rows:
            continue
        out.append(f"\n## {'全部路線' if route == ALL else '路線 ' + route}（{jobs.get(route, 0)} 份）\n\n| 工具／做法 | 職缺 | 占比 | 僱主 | 地區 | 原句 | 漲跌 | 狀態 | 技能 |\n|---|---|---|---|---|---|---|---|---|")
        out += [f"| {i['name']} | {i['jobs']} | {i['jobs'] / jobs[route]:.1%} | {i['firms']} | {len(i['markets'])} | {i['quotes']} | {TREND_NAME[i['trend']]} | "
                f"{STATE_NAME[i['state']]} | {'、'.join(i['codes']) or '無'} |" if jobs.get(route) else f"| {i['name']} | 0 |" for i in rows]
    ws = sorted((i for i in items if i["kind"] == "word"), key=lambda i: (not i["is_new"], -i["firms"], i["name"]))
    out.append(f"\n## 詞庫沒有的詞（共 {len(ws)} 個，列前 {min(words, len(ws))} 個）\n\n| 詞 | 本週新增 | 僱主 | 地區 | 原句 | 路線 | 例句 |\n|---|---|---|---|---|---|---|")
    for i in ws[:words]:
        q = i["evidence"][0]["quote"].replace("|", "／")[:90] if i["evidence"] else ""
        top = sorted(i["routes"], key=lambda r: (-i["routes"][r], r))[:3]  # JSONB 不保留鍵的順序，讀出後要自己按份數排
        out.append(f"| {i['name']} | {'是' if i['is_new'] else ''} | {i['firms']} | {len(i['markets'])} | {i['quotes']} | {'、'.join(top)} | {q} |")
    return "\n".join(out)


def latest(conn: Connection) -> tuple[dict, list[dict]] | None:
    """最近一份快照。"""
    head = conn.execute(select(RadarWeek.__table__).order_by(RadarWeek.week.desc()).limit(1)).mappings().first()
    if not head:
        return None
    return dict(head), [dict(r) for r in conn.execute(select(RadarItem.__table__).where(RadarItem.week == head["week"])).mappings()]


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    ap = argparse.ArgumentParser(description="前沿技能雷達")
    ap.add_argument("cmd", choices=("snapshot", "report"))
    ap.add_argument("--date", type=date.fromisoformat, default=None, help="統計截止日，默認今天")
    ap.add_argument("--sqlite", type=Path, default=DEFAULT_SQLITE)
    ap.add_argument("--dry-run", action="store_true", help="只印報告，不寫庫")
    a = ap.parse_args(argv)
    from .db import get_engine

    if a.cmd == "report":
        with get_engine().connect() as conn:
            got = latest(conn)
        print(report(*got) if got else "還沒有快照")
        return 0
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        src = open_sqlite(a.sqlite)
        try:
            with get_engine().begin() as conn:
                head, items = build(conn, src, a.date or date.today())
                if not a.dry_run:
                    save(conn, head, items)
        finally:
            src.close()
    except (RuntimeError, FileNotFoundError, sqlite3.Error) as e:
        print(f"{stamp} radar 失敗：{str(e)[:300]}", file=sys.stderr)
        return 2
    if a.dry_run:
        print(report(head, items))
        return 0
    n = collections.Counter(i["state"] for i in items if i["route"] == ALL and i["kind"] == "term")
    new = [i["name"] for i in items if i["is_new"]]
    print(f"{stamp} radar {head['week']} 職缺 {head['jobs'].get(ALL, 0)}；" + "、".join(f"{STATE_NAME[k]} {v}" for k, v in n.items())
          + f"；未收錄詞 {sum(i['kind'] == 'word' for i in items)}，本週新增 {len(new)}{'：' + '、'.join(new[:20]) if new else ''}")
    from . import courses, freshness, signals

    n, bad = signals.update(get_engine())        # M17-7：官方發佈記錄，只在「前沿」頁列出，不進統計
    print(f"官方更新：成功 {n}，失敗 {len(bad)}{'：' + '、'.join(bad) if bad else ''}")
    if rep := courses.look(get_engine()):        # M17-5b：每月看一次學習平台新課，只作線索
        print(rep)
    with get_engine().connect() as conn:
        print(freshness.report(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
