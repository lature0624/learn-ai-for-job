# 用途：M4-2 預算保險絲（2026-12-01）。PRD 第 6 節：所有模型調用合計每月上限 ¥2,000；後台設每日、每月保險絲，
#       接近上限時先停新開的作品驗證生成，保留評分；職缺判讀可降頻。
#       ① 費用來源：gen_usage 用量賬（出圖、生視頻、DeepSeek 題庫生成與切題判斷；M4-4 看圖評分也記這裡）
#          ＋職缺判讀 tokens（PG 鏡像 src_ai_llm／src_job_level，`at` 為北京時間；每日同步後才計入，最多落後一天）。
#       ② 時間口徑：北京時間自然日、自然月。
#       ③ 分級（PRD 未寫明的數值按最保守做法，已記 PROJECT_STATUS 待確認）：
#          ok    ：一切照常；
#          near  ：本月 ≥ 80% 或今日 ≥ 每日上限，或管理員手動暫停 → 停新的題內生成（test）和題庫出題／出圖（qbank）；
#                  評分（score）、職缺判讀（jobs）照常；
#          over  ：本月 ≥ 100% → 再停職缺判讀（jobs）；評分保留到本月 110%（SCORE_HARD_RATIO）為止。
#       ④ 只做「是否允許新調用」的判斷，不中斷已在進行中的調用。
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection

from .config import PROJECT_ROOT, get_settings
from .models import GenUsage, SrcAiLlm, SrcJobLevel
from .quota import TZ

NEAR_RATIO = 0.8
SCORE_HARD_RATIO = 1.1
PURPOSES = ("test", "qbank", "score", "jobs", "links", "community", "identity", "baseline", "gateway")  # gateway：M11-4 考試網關（同 test，near 即停）  # baseline：M11-2 純 AI 基線（同 qbank）  # identity：M8-8 證明識別； links：M5-3 學習鏈接切題判斷；community：M8-2 社群預審（均同 qbank，near 即停）
PAUSE_KEY = "budget_pause"
# DeepSeek（deepseek-chat）估算單價：按總 tokens 每百萬 ¥4（輸入／輸出混合偏高估），待用戶按實際賬單確認
PRICE_LLM_CNY_PER_MTOK = 4.0


class BudgetBlocked(Exception):
    """預算保險絲生效，不允許發起新調用。"""

    def __init__(self, purpose: str, level: str, msg: str):
        super().__init__(msg)
        self.purpose, self.level, self.msg = purpose, level, msg


ARREARS_MARKS = ("insufficient_balance", "Insufficient Balance", "Arrearage", "AccountOverdue", "overdue-payment")
ARREARS_FILE = PROJECT_ROOT / "automation" / "state" / "arrears.json"


def is_arrears(e: BaseException) -> bool:
    """模型服務商帳號欠費／餘額不足（2026-12-12）：視同暫停、不計失敗重試次數，充值後自動續跑；並記錄供 opswatch 告警。"""
    resp = getattr(e, "response", None)
    if resp is None:
        return False
    try:
        hit = resp.status_code == 402 or (resp.status_code in (400, 403) and any(m in resp.text for m in ARREARS_MARKS))
        if hit:
            note_arrears(str(resp.request.url.host))
        return hit
    except Exception:  # noqa: BLE001 讀不到響應正文：按普通失敗處理
        return False


def _arrears_update(host: str, at: int | None) -> None:
    """更新欠費記錄：at 為時間戳則記入，None 則清除；先寫臨時文件再替換，寫失敗不影響業務。"""
    try:
        d = json.loads(ARREARS_FILE.read_text(encoding="utf-8")) if ARREARS_FILE.exists() else {}
        if at is None:
            if host not in d:
                return
            del d[host]
        else:
            d[host] = at
        ARREARS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = ARREARS_FILE.with_name(f"{ARREARS_FILE.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(ARREARS_FILE)
    except (OSError, ValueError):
        pass


def note_arrears(host: str) -> None:
    """記錄某服務商最近一次欠費報錯時間（只記主機名）。"""
    _arrears_update(host, int(time.time()))


def note_ok(base_url: str) -> None:
    """某服務商有一次成功調用（2026-12-13，M15-7）：清除欠費記錄，巡檢據此報「已恢復」。"""
    _arrears_update(urlsplit(base_url).hostname or "", None)


def in_arrears(base_url: str) -> bool:
    """該服務商目前是否有未清除的欠費記錄（2026-12-13）；讀不到記錄按沒有處理。"""
    try:
        return (urlsplit(base_url).hostname or "") in json.loads(ARREARS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False


def llm_down() -> bool:
    """文字模型（DeepSeek）是否因欠費停用：切題判斷和提示詞評分都靠它，停用時不下發寫提示詞題。"""
    return in_arrears(get_settings().DEEPSEEK_BASE_URL)


def probe_deepseek() -> bool:
    """有 DeepSeek 欠費記錄時查一次餘額（免費接口），已可用即清除記錄；返回是否已恢復。
    寫提示詞題停發後可能長時間沒有調用，不能只靠「成功調用一次」來恢復。"""
    import httpx

    s = get_settings()
    if not s.DEEPSEEK_API_KEY or not in_arrears(s.DEEPSEEK_BASE_URL):
        return False
    try:
        r = httpx.get(f"{s.DEEPSEEK_BASE_URL.rstrip('/')}/user/balance", timeout=15,
                      headers={"Authorization": f"Bearer {s.DEEPSEEK_API_KEY.get_secret_value()}"})
        r.raise_for_status()
        ok = r.json().get("is_available") is True
    except Exception:  # noqa: BLE001 查詢失敗：維持欠費狀態，下次再查
        return False
    if ok:
        note_ok(s.DEEPSEEK_BASE_URL)
    return ok


def llm_cost(tokens: int) -> float:
    """DeepSeek 調用按 tokens 估算費用（元）。"""
    return round(max(0, tokens) / 1_000_000 * PRICE_LLM_CNY_PER_MTOK, 4)


def day_start(t: datetime) -> datetime:
    """t 所在北京時間自然日 00:00。"""
    return t.astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)


def month_start(t: datetime) -> datetime:
    """t 所在北京時間自然月 1 日 00:00。"""
    return day_start(t).replace(day=1)


def caps() -> dict:
    """每日、每月上限（元），可在 .secrets 或環境變量用 BUDGET_DAY_CNY／BUDGET_MONTH_CNY 覆蓋。"""
    s = get_settings()
    return {"day": float(s.BUDGET_DAY_CNY), "month": float(s.BUDGET_MONTH_CNY)}


def _jobs_tokens(conn: Connection, since: datetime) -> int:
    key = since.astimezone(TZ).strftime("%Y-%m-%dT%H:%M:%S")  # 鏡像 at 為北京時間無時區字符串
    n = 0
    for tbl in (SrcAiLlm, SrcJobLevel):
        n += int(conn.execute(select(func.coalesce(func.sum(tbl.tokens), 0)).where(tbl.at >= key)).scalar() or 0)
    return n


def spent(conn: Connection, since: datetime) -> dict:
    """since 起的估算費用：{"ledger": 用量賬, "jobs": 職缺判讀, "total": 合計}（元）。"""
    ledger = float(conn.execute(select(func.coalesce(func.sum(GenUsage.est_cost_cny), 0))
                                .where(GenUsage.created_at >= since)).scalar() or 0)
    jobs = llm_cost(_jobs_tokens(conn, since))
    return {"ledger": round(ledger, 2), "jobs": round(jobs, 2), "total": round(ledger + jobs, 2)}


def is_paused(conn: Connection) -> bool:
    """管理員是否手動暫停生成。"""
    v = conn.execute(text("SELECT value FROM app_meta WHERE key = :k"), {"k": PAUSE_KEY}).scalar()
    return v == "1"


def set_paused(conn: Connection, paused: bool) -> None:
    """管理員手動暫停／恢復生成（寫 app_meta）。"""
    conn.execute(text("INSERT INTO app_meta (key, value, updated_at) VALUES (:k, :v, now()) "
                      "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                 {"k": PAUSE_KEY, "v": "1" if paused else "0"})


def _allowed(level: str, purpose: str, month_ratio: float) -> bool:
    if purpose == "score":
        return month_ratio < SCORE_HARD_RATIO
    if level == "ok":
        return True
    if level == "near":
        return purpose == "jobs"
    return False


def status(conn: Connection, now: datetime | None = None) -> dict:
    """當前預算狀態：今日／本月花費與上限、分級、各用途是否允許、原因。"""
    t = now or datetime.now(timezone.utc)
    cp = caps()
    day, mon = spent(conn, day_start(t)), spent(conn, month_start(t))
    m_ratio = mon["total"] / cp["month"] if cp["month"] > 0 else 9.9
    d_ratio = day["total"] / cp["day"] if cp["day"] > 0 else 9.9
    paused = is_paused(conn)
    reasons = []
    if m_ratio >= 1:
        level = "over"
        reasons.append("本月费用已达上限")
    elif m_ratio >= NEAR_RATIO or d_ratio >= 1 or paused:
        level = "near"
        if m_ratio >= NEAR_RATIO:
            reasons.append(f"本月费用已达上限的 {int(NEAR_RATIO * 100)}%")
        if d_ratio >= 1:
            reasons.append("今日费用已达上限")
        if paused:
            reasons.append("管理员已暂停生成")
    else:
        level = "ok"
    # 2026-12-01 用戶定：不按模型預算限制，只靠每用戶操作次數和冷卻時間；用量照記。僅管理員手動暫停仍生效
    enforce = get_settings().BUDGET_ENFORCE
    if not enforce:
        level = "near" if paused else "ok"
        reasons = ["管理员已暂停生成"] if paused else []
    nxt_day = day_start(t) + timedelta(days=1)  # 北京時間無夏令時
    nxt_mon = (month_start(t) + timedelta(days=32)).replace(day=1)
    return {"level": level, "reasons": reasons, "paused": paused, "caps": cp, "enforce": enforce,
            "day": {**day, "ratio": round(d_ratio, 4), "resets_at": nxt_day.astimezone(timezone.utc).isoformat()},
            "month": {**mon, "ratio": round(m_ratio, 4), "resets_at": nxt_mon.astimezone(timezone.utc).isoformat()},
            "allow": {p: _allowed(level, p, m_ratio if enforce else 0.0) for p in PURPOSES}}


USER_MSG = {"test": "生成服务今日暂停，请稍后再试（不影响作答和交卷）",
            "qbank": "预算保险丝已生效，暂停题库生成",
            "score": "评分服务暂停，结果稍后补出",
            "jobs": "预算保险丝已生效，暂停职缺判读",
            "links": "预算保险丝已生效，暂停链接切题检查",
            "community": "预算保险丝已生效，社群内容转人工审核",
            "identity": "预算保险丝已生效，证明识别暂停（管理员仍可人工确认）",
            "baseline": "预算保险丝已生效，暂停纯 AI 基线测试",
            "gateway": "考试 AI 通道今日暂停，请改用你自己的 AI 工具（不影响作答和交卷）"}


def check(conn: Connection, purpose: str, now: datetime | None = None) -> dict:
    """發起某用途的新模型調用前檢查；不允許時拋 BudgetBlocked（msg 可直接給用戶看），允許時返回狀態。"""
    if purpose not in PURPOSES:
        raise ValueError(purpose)
    st = status(conn, now)
    if not st["allow"][purpose]:
        raise BudgetBlocked(purpose, st["level"], USER_MSG[purpose])
    return st


def breakdown(conn: Connection, days: int = 30) -> dict:
    """近 N 天用量賬明細：按用途×類型×模型、按用戶（前 20）、按日；另附職缺判讀 tokens。"""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    by_pm = conn.execute(select(GenUsage.purpose, GenUsage.kind, GenUsage.model, func.count(),
                                func.sum(GenUsage.units), func.sum(GenUsage.tokens), func.sum(GenUsage.est_cost_cny))
                         .where(GenUsage.created_at >= since)
                         .group_by(GenUsage.purpose, GenUsage.kind, GenUsage.model)).all()
    by_user = conn.execute(select(GenUsage.user_id, func.count(), func.sum(GenUsage.est_cost_cny))
                           .where(GenUsage.created_at >= since, GenUsage.user_id.is_not(None))
                           .group_by(GenUsage.user_id).order_by(func.sum(GenUsage.est_cost_cny).desc()).limit(20)).all()
    dcol = func.date(func.timezone("Asia/Shanghai", GenUsage.created_at))
    by_day = conn.execute(select(dcol, func.sum(GenUsage.est_cost_cny)).where(GenUsage.created_at >= since)
                          .group_by(dcol).order_by(dcol)).all()
    jt = _jobs_tokens(conn, since)
    return {"days": days,
            "by_purpose_model": [{"purpose": p, "kind": k, "model": m, "calls": int(c), "units": int(u or 0),
                                  "tokens": int(tk or 0), "est_cny": round(float(cny or 0), 4)}
                                 for p, k, m, c, u, tk, cny in by_pm],
            "by_user": [{"user_id": int(uid), "calls": int(c), "est_cny": round(float(cny or 0), 4)} for uid, c, cny in by_user],
            "by_day": [{"date": str(d), "est_cny": round(float(cny or 0), 4)} for d, cny in by_day],
            "jobs": {"tokens": jt, "est_cny": llm_cost(jt)}}


if __name__ == "__main__":  # 命令行：python -m pathpilot.budget status｜allow <用途>（允許退出碼 0，否則 3）
    import json
    import sys

    from .db import get_engine

    args = sys.argv[1:]
    with get_engine().begin() as c:
        st = status(c)
    if args == ["status"]:
        print(json.dumps(st, ensure_ascii=False, indent=1))
    elif len(args) == 2 and args[0] == "allow" and args[1] in PURPOSES:
        ok = st["allow"][args[1]]
        print(f"{args[1]}: {'允許' if ok else '暫停'}（{st['level']}，本月 ¥{st['month']['total']}／{st['caps']['month']}）")
        sys.exit(0 if ok else 3)
    else:
        sys.exit("用法：python -m pathpilot.budget status｜allow test|qbank|score|jobs")
