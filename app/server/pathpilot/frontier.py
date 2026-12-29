# 用途：「前沿」頁（M17-4，2026-12-29）：把每週雷達快照（radar.py）整理成用戶看得懂的幾組：本週新見、剛起步、正在升溫、僱主要得最多、還沒有課、快過時。
# 口徑：① 只用最近一份快照，數字是近 180 天的僱主數；② 雷達的「新詞」多數是新加搜尋詞帶進來的舊技術（DFM、EKS），
#   所以只列一半以上原句同時提到 AI 的；③ 原句沿用機會頁規則：不給公司名、不給原站鏈接，後台隱藏的不出，含電話郵箱的不出；
#   ④ 雷達的退役和漲跌滿足條件才有（漲跌要採集滿 8 週），沒有就返回空列表，不編。
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from .models import Question, RadarItem, RadarWeek, Skill
from . import signals
from .opportunity import load_hidden, quote_hidden
from .radar import COMMON, TERM_RE

# 詞庫每項一句大白話（radar.TERMS 的鍵；測試保證不缺）
WHAT = {
    "AI 智能體": "能自己分步驟、用工具把一件事做完的 AI",
    "智能體框架（LangChain／LangGraph 等）": "搭智能體用的現成代碼工具",
    "RAG 知識庫問答": "讓 AI 先查公司資料再回答，少亂編",
    "向量數據庫": "按意思找資料的數據庫，知識庫問答常用",
    "MCP 工具接入": "讓 AI 連上文件、軟件和網站的統一接口",
    "AI 編程（Claude Code／Codex／Cursor）": "用 AI 寫代碼、改代碼、查錯",
    "AI 效果評測（evals）": "用一批題目量出 AI 做得準不準",
    "上下文工程": "決定給 AI 看哪些資料、按什麼次序看",
    "提示詞設計": "把要求寫清楚，讓 AI 一次做對",
    "AI 治理與合規": "管好 AI 的風險、權限和法規要求",
    "低代碼工作流（Dify／Coze／n8n）": "不寫或少寫代碼，把幾步工作自動串起來",
    "剪映／CapCut": "剪片、加字幕、配音",
    "Figma": "畫界面、做可點的原型",
    "Midjourney": "用文字出圖",
    "ComfyUI": "用節點搭出圖流程，能重複跑",
    "Stable Diffusion": "可以裝在自己電腦上的出圖模型",
    "Adobe Firefly": "Adobe 自家的出圖和改圖 AI",
    "Nano Banana": "用一句話改圖的 AI",
    "LoRA 微調": "用少量樣本教模型固定的風格或說法",
    "可靈 Kling": "用文字或圖片生成視頻",
    "即夢／Seedance": "用文字或圖片生成圖片和視頻",
    "Runway（視頻）": "生成和修改視頻鏡頭",
    "Veo": "用文字生成視頻",
    "Sora": "用文字生成視頻",
    "數字人": "用虛擬人物出鏡講解",
    "AI 原型（Figma Make／Lovable／v0）": "說出想法就生成可點的界面",
    "大模型推理部署（vLLM 等）": "把大模型裝到服務器上，跑得快、花得少",
    "端側 AI": "讓模型在手機、攝像頭這類設備上直接跑",
}
AI_NEAR = re.compile(r"(?<![A-Za-z])(?:AI|LLMs?|RAG|GenAI)(?![A-Za-z])|agentic|\bagents?\b|claude|codex|cursor|copilot|langchain|大模型|大语言模型|智能体|智能體|机器学习|量化", re.I)
CONTACT = re.compile(r"@|https?://|www\.|\d[\d\s\-()]{7,}\d|微信|whats\s?app|telegram", re.I)
NEAR_MARKETS = ("中國內地", "香港")
QUOTE_MAX, TOP_N, NEW_N = 160, 8, 10


def pick_quote(evidence: list, hidden: set) -> dict | None:
    """挑一句給用戶看：中文優先、不太短也不太長；沒有合適的返回 None。"""
    ok = [e for e in evidence or [] if e.get("quote") and not quote_hidden(hidden, e.get("key") or "", e["quote"]) and not CONTACT.search(e["quote"])]
    if not ok:
        return None
    e = min(ok, key=lambda x: (x.get("market") not in NEAR_MARKETS, len(x["quote"]) < 15, len(x["quote"]) > QUOTE_MAX))
    q = re.sub(r"^(?:\d{1,2}\s*[.、．)）]|[-*•·])\s*", "", " ".join(e["quote"].split()))      # 去掉原文的編號
    if re.match(r"[a-zà-ÿ]\S* ", q):      # 雷達按字數截句，句首常是半個詞
        q = "…" + q.split(" ", 1)[1]
    return {"text": q[:QUOTE_MAX] + ("…" if len(q) > QUOTE_MAX else ""), "market": e.get("market") or ""}


def _about_ai(evidence: list) -> bool:
    qs = [e.get("quote") or "" for e in evidence or []]
    return bool(qs) and sum(bool(AI_NEAR.search(q)) for q in qs) * 2 > len(qs)


def view(conn: Connection) -> dict:
    """「前沿」頁內容；還沒有快照時 week 為 None、各組為空。"""
    groups: dict[str, list] = {k: [] for k in ("fresh", "tools", "early", "up", "top", "gap", "retire")}
    w = conn.execute(select(RadarWeek.week, RadarWeek.as_of).order_by(RadarWeek.week.desc()).limit(1)).first()
    if w is None:
        return {"week": None, "groups": groups}
    hidden = load_hidden(conn)
    rows = conn.execute(select(RadarItem.__table__).where(RadarItem.week == w.week, RadarItem.route == "*").order_by(RadarItem.firms.desc(), RadarItem.name)).mappings().all()
    tools = signals.recent(conn)
    names = dict(conn.execute(select(Skill.code, Skill.name).where(Skill.code.in_({c for r in [*rows, *tools] for c in r["codes"] or []} or {""}))).all())

    def card(r) -> dict:
        return {"name": r["name"], "what": WHAT.get(r["name"], ""), "firms": r["firms"], "markets": len(r["markets"] or {}), "routes": sorted(r["routes"] or {}, key=lambda k: -r["routes"][k]),
                "skills": [{"code": c, "name": names[c]} for c in r["codes"] or [] if c in names], "quote": pick_quote(r["evidence"], hidden)}
    groups["tools"] = [{"name": t["name"], "what": t["what"], "routes": sorted({c[0] for c in t["codes"]}), "version": t["version"], "on": t["on"], "url": t["url"],
                        "skills": [{"code": c, "name": names[c]} for c in t["codes"] if c in names]} for t in tools]       # M17-7：只供參考，不影響下面各組
    for r in rows:
        if r["kind"] == "word":
            known = r["name"] in COMMON or any(p.search(r["name"]) for p in TERM_RE.values())       # 老詞，或詞庫已有的另一種寫法
            if r["is_new"] and not known and _about_ai(r["evidence"]) and len(groups["fresh"]) < NEW_N:
                x = card(r)
                if not x["quote"] or x["quote"] not in [y["quote"] for y in groups["fresh"]]:       # 同一句帶出的幾個詞只列一個
                    groups["fresh"].append(x)
        elif r["state"] == "retire":
            groups["retire"].append(card(r))
        elif r["trend"] == "up":
            groups["up"].append(card(r))
        elif r["is_new"]:
            groups["fresh"].insert(0, card(r))
        elif r["state"] in ("watch", "trial"):
            groups["early"].append(card(r))
        elif r["state"] == "ready":
            groups["gap"].append(card(r))
        elif r["state"] == "formal" and len(groups["top"]) < TOP_N:
            groups["top"].append(card(r))
    return {"week": w.week.isoformat(), "as_of": w.as_of.isoformat(), "groups": groups}


def updated_on(conn: Connection, code: str) -> str | None:
    """技能頁「內容更新於」：該技能最近一次上架題目的日期。"""
    d = conn.execute(select(func.max(Question.created_at)).where(Question.skill_code == code, Question.status == "approved")).scalar()
    return d.date().isoformat() if d else None
