# 用途：M11-4 考試網關核心（2026-12-06）：考試會話臨時令牌、限時限額、隨機挑戰碼、請求清洗、請求日誌、清理。
# 口徑（PRD 未寫明，按最保守、最容易改的做法先定，已記 PROJECT_STATUS 待確認）：
#   - 只在「作答中」的考試會話內可用：令牌綁定一次 status=active 的作答，到期＝作答截止＋10 秒寬限；
#     作答交卷／作廢、用戶重新領取（舊令牌作廢）或撤銷即失效；GATEWAY_OPEN 關閉時一律不可用；
#   - 限額：微驗證每會話 40 次請求、6 萬 tokens；作品驗證 150 次、30 萬 tokens；單次 max_tokens ≤ 2048；
#     同一會話同一時間只允許 1 個請求（busy_until 180 秒自動釋放）；全進程最多 3 個並發上游請求（服務限內存 256M）；
#   - 請求只接受文本（content 為字符串或 text 片段列表），≤ 50 條消息、合計 ≤ 24000 字；只透傳
#     temperature／top_p／max_tokens／stop／presence_penalty／frequency_penalty／seed／response_format；
#   - 日誌：每次請求一條（含被拒），保存最後一條用戶消息前 2000 字和回答前 4000 字，只本人和後台可見，
#     90 天刪除；注銷隨用戶級聯刪除；費用記 gen_usage（purpose=gateway），預算保險絲同題內生成（near 即停）。
from __future__ import annotations

import hashlib
import secrets
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from ..community import CommunityError
from ..models import GwLog, GwSession, TestAttempt

TOKEN_PREFIX = "ppgw-"
GRACE_SEC = 10
LIMITS = {"micro": (40, 60_000), "work": (150, 300_000)}  # (請求數, tokens)
MAX_TOKENS_CAP, MAX_TOKENS_DEFAULT = 2048, 1024
MAX_MESSAGES, MAX_CHARS = 50, 24_000
BUSY_SEC = 180
GLOBAL_CONCURRENCY = 3
REQ_LOG_CHARS, RESP_LOG_CHARS = 2000, 4000
LOG_KEEP_DAYS = 90
CHALLENGE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # 去掉易混的 0O1IL
CHALLENGE_LEN, CHALLENGES_MAX = 6, 20
PASS_PARAMS = ("temperature", "top_p", "stop", "presence_penalty", "frequency_penalty", "seed", "response_format")
ROLES = ("system", "user", "assistant")

_slots = threading.BoundedSemaphore(GLOBAL_CONCURRENCY)


class GwError(Exception):
    """網關錯誤；status HTTP 狀態，code 機器碼，msg 中文提示（用 OpenAI 錯誤格式返回）。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def now() -> datetime:
    """當前 UTC 時間（測試可替換）。"""
    return datetime.now(timezone.utc)


def hash_token(tok: str) -> str:
    """令牌 sha256（庫裡只存這個）。"""
    return hashlib.sha256(tok.encode()).hexdigest()


def new_challenge() -> str:
    """6 位隨機挑戰碼（大寫字母＋數字，去掉易混字符）。"""
    return "".join(secrets.choice(CHALLENGE_ALPHABET) for _ in range(CHALLENGE_LEN))


# ---------------- 用戶端：領取、查看、撤銷、挑戰碼 ----------------

def _attempt(conn: Connection, user_id: int, attempt_id: int):
    a = conn.execute(select(TestAttempt.id, TestAttempt.user_id, TestAttempt.status, TestAttempt.kind,
                            TestAttempt.deadline_at).where(TestAttempt.id == attempt_id)).first()
    if not a or a.user_id != user_id:
        raise CommunityError(404, "not_found", "没有找到这次作答")
    return a


def _live(conn: Connection, user_id: int, attempt_id: int):
    """本人該作答當前有效的會話（沒有返回 None）。"""
    return conn.execute(select(GwSession).where(
        GwSession.attempt_id == attempt_id, GwSession.user_id == user_id, GwSession.revoked.is_(False),
        GwSession.expires_at > now()).order_by(GwSession.id.desc()).limit(1)).first()


def _view(s, models: list[str]) -> dict:
    ch = list(s.challenges or [])
    return {"expires_at": s.expires_at.isoformat(), "models": models,
            "limits": {"requests": s.max_requests, "tokens": s.max_tokens, "max_tokens_per_request": MAX_TOKENS_CAP},
            "used": {"requests": s.used_requests, "tokens": s.used_tokens},
            "challenge": ch[-1]["code"] if ch else None}


def issue(conn: Connection, user_id: int, attempt_id: int, models: list[str], base_url: str) -> dict:
    """為作答中的考試發放臨時令牌（舊令牌作廢；用量沿用，不因重新領取而重置）；明文令牌只返回這一次。"""
    a = _attempt(conn, user_id, attempt_id)
    t = now()
    if a.status != "active" or a.deadline_at + timedelta(seconds=GRACE_SEC) <= t:
        raise CommunityError(409, "not_active", "只能在作答中使用考试 AI 通道")
    if not models:
        raise CommunityError(503, "no_model", "考试 AI 通道暂时没有可用模型")
    old = _live(conn, user_id, attempt_id)
    used_r, used_t = (old.used_requests, old.used_tokens) if old else (0, 0)
    challenges = list(old.challenges or []) if old else [{"code": new_challenge(), "at": t.isoformat()}]
    conn.execute(update(GwSession).where(GwSession.attempt_id == attempt_id, GwSession.revoked.is_(False))
                 .values(revoked=True))
    mr, mt = LIMITS.get(a.kind, LIMITS["micro"])
    tok = TOKEN_PREFIX + secrets.token_urlsafe(32)
    sid = conn.execute(insert(GwSession).values(
        attempt_id=attempt_id, user_id=user_id, token_hash=hash_token(tok),
        expires_at=a.deadline_at + timedelta(seconds=GRACE_SEC), max_requests=mr, max_tokens=mt,
        used_requests=used_r, used_tokens=used_t, challenges=challenges).returning(GwSession.id)).scalar_one()
    s = conn.execute(select(GwSession).where(GwSession.id == sid)).first()
    return {"token": tok, "base_url": base_url, **_view(s, models),
            "note": "令牌只显示这一次；作答结束自动失效。可填入任何支持 OpenAI 接口的工具（Base URL＋API Key）。"}


def status(conn: Connection, user_id: int, attempt_id: int, models: list[str], logs: int = 50) -> dict:
    """本人查看該作答的網關狀態（不含令牌）和最近請求日誌。"""
    _attempt(conn, user_id, attempt_id)
    s = _live(conn, user_id, attempt_id)
    rows = conn.execute(select(GwLog).where(GwLog.attempt_id == attempt_id, GwLog.user_id == user_id)
                        .order_by(GwLog.id.desc()).limit(logs)).all()
    return {"active": bool(s), **(_view(s, models) if s else {}),
            "logs": [{"at": r.created_at.isoformat(), "model": r.model, "stream": r.stream, "status": r.status,
                      "code": r.code, "tokens": r.prompt_tokens + r.completion_tokens, "latency_ms": r.latency_ms,
                      "req_text": r.req_text, "resp_text": r.resp_text} for r in rows]}


def revoke(conn: Connection, user_id: int, attempt_id: int) -> dict:
    """撤銷該作答的全部令牌。"""
    _attempt(conn, user_id, attempt_id)
    n = conn.execute(update(GwSession).where(GwSession.attempt_id == attempt_id, GwSession.user_id == user_id,
                                             GwSession.revoked.is_(False)).values(revoked=True)).rowcount
    return {"revoked": n}


def rotate_challenge(conn: Connection, user_id: int, attempt_id: int) -> dict:
    """下發一個新的隨機挑戰碼（實物／現場題用；每會話最多 20 次）。"""
    _attempt(conn, user_id, attempt_id)
    s = _live(conn, user_id, attempt_id)
    if not s:
        raise CommunityError(409, "no_session", "请先领取考试 AI 通道")
    ch = list(s.challenges or [])
    if len(ch) >= CHALLENGES_MAX:
        raise CommunityError(429, "too_many", f"挑战码每场最多下发 {CHALLENGES_MAX} 次")
    item = {"code": new_challenge(), "at": now().isoformat()}
    conn.execute(update(GwSession).where(GwSession.id == s.id).values(challenges=ch + [item]))
    return {"challenge": item["code"], "at": item["at"], "count": len(ch) + 1}


# ---------------- 網關端：鑑權、清洗、預留、結算、日誌 ----------------

def authenticate(conn: Connection, bearer: str | None):
    """按 Bearer 令牌找會話並檢查仍在作答中；返回 GwSession 行。"""
    tok = (bearer or "").removeprefix("Bearer ").strip()
    if not tok.startswith(TOKEN_PREFIX):
        raise GwError(401, "invalid_api_key", "考试令牌无效")
    s = conn.execute(select(GwSession).where(GwSession.token_hash == hash_token(tok))).first()
    if not s:
        raise GwError(401, "invalid_api_key", "考试令牌无效")
    if s.revoked:
        raise GwError(401, "token_revoked", "考试令牌已作废，请在作答页重新领取")
    a = conn.execute(select(TestAttempt.status, TestAttempt.deadline_at).where(TestAttempt.id == s.attempt_id)).first()
    t = now()
    if s.expires_at <= t or not a or a.status != "active" or a.deadline_at + timedelta(seconds=GRACE_SEC) <= t:
        raise GwError(403, "session_ended", "考试已结束，考试 AI 通道已关闭")
    return s


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for p in content:
            if not isinstance(p, dict) or p.get("type") != "text" or not isinstance(p.get("text"), str):
                raise GwError(400, "unsupported_content", "考试 AI 通道 v0 只支持文字消息")
            parts.append(p["text"])
        return "\n".join(parts)
    raise GwError(400, "invalid_request", "messages.content 格式不对")


def clean_request(body: dict, remaining_tokens: int) -> tuple[str, bool, dict, str]:
    """校驗並清洗請求（純函數）：返回 (對外模型名, 是否流式, 上游 payload, 最後一條用戶消息)。"""
    if not isinstance(body, dict):
        raise GwError(400, "invalid_request", "请求体必须是 JSON 对象")
    model = body.get("model")
    if not isinstance(model, str) or not model:
        raise GwError(400, "invalid_request", "缺少 model")
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        raise GwError(400, "invalid_request", "缺少 messages")
    if len(msgs) > MAX_MESSAGES:
        raise GwError(400, "too_many_messages", f"每次最多 {MAX_MESSAGES} 条消息")
    out, total, last_user = [], 0, ""
    for m in msgs:
        if not isinstance(m, dict) or m.get("role") not in ROLES:
            raise GwError(400, "invalid_request", "messages.role 只能是 system／user／assistant")
        txt = _text_of(m.get("content"))
        total += len(txt)
        if m["role"] == "user":
            last_user = txt
        out.append({"role": m["role"], "content": txt})
    if total > MAX_CHARS:
        raise GwError(400, "too_long", f"消息合计不能超过 {MAX_CHARS} 字")
    payload: dict = {"messages": out}
    for k in PASS_PARAMS:
        if k in body and body[k] is not None:
            payload[k] = body[k]
    mt = body.get("max_tokens") or body.get("max_completion_tokens") or MAX_TOKENS_DEFAULT
    if not isinstance(mt, int) or mt < 1:
        raise GwError(400, "invalid_request", "max_tokens 必须是正整数")
    payload["max_tokens"] = max(1, min(mt, MAX_TOKENS_CAP, remaining_tokens))
    return model, bool(body.get("stream")), payload, last_user


def reserve(conn: Connection, s) -> None:
    """原子地預留一次請求：檢查額度和單會話並發，used_requests＋1、標記忙碌。"""
    t = now()
    if s.used_requests >= s.max_requests:
        raise GwError(429, "quota_requests", f"本场考试 AI 通道请求次数已用完（{s.max_requests} 次）")
    if s.used_tokens >= s.max_tokens:
        raise GwError(429, "quota_tokens", f"本场考试 AI 通道 tokens 已用完（{s.max_tokens}）")
    n = conn.execute(update(GwSession).where(
        GwSession.id == s.id, GwSession.used_requests < GwSession.max_requests,
        (GwSession.busy_until.is_(None)) | (GwSession.busy_until <= t))
        .values(used_requests=GwSession.used_requests + 1, busy_until=t + timedelta(seconds=BUSY_SEC))).rowcount
    if n != 1:
        raise GwError(429, "concurrent", "上一个请求还没结束，请稍后再试")


def acquire_slot() -> bool:
    """取一個全局上游並發名額（不等待）。"""
    return _slots.acquire(blocking=False)


def release_slot() -> None:
    """歸還全局上游並發名額。"""
    try:
        _slots.release()
    except ValueError:
        pass


def finish(conn: Connection, s, *, model: str, provider: str, kind: str, stream: bool, status: str, code: str,
           prompt_tokens: int, completion_tokens: int, latency_ms: int, req_text: str, resp_text: str,
           reserved: bool, billed: bool) -> None:
    """結算一次請求：累加 tokens、釋放忙碌、寫請求日誌；調用過上游的記 gen_usage（purpose=gateway）。"""
    tokens = max(0, prompt_tokens) + max(0, completion_tokens)
    if reserved:
        conn.execute(update(GwSession).where(GwSession.id == s.id)
                     .values(used_tokens=GwSession.used_tokens + tokens, busy_until=None))
    conn.execute(insert(GwLog).values(
        session_id=s.id, user_id=s.user_id, attempt_id=s.attempt_id, model=model[:64], provider=provider[:16],
        stream=stream, status=status, code=code[:32], prompt_tokens=max(0, prompt_tokens),
        completion_tokens=max(0, completion_tokens), latency_ms=max(0, latency_ms),
        req_text=(req_text or "")[:REQ_LOG_CHARS], resp_text=(resp_text or "")[:RESP_LOG_CHARS]))
    if billed:
        from .. import mediagen

        mediagen.record_usage(conn, kind, f"{provider}:{model}", "gateway", f"a{s.attempt_id}",
                              1 if status == "ok" else 0, tokens, status == "ok", "" if status == "ok" else code,
                              user_id=s.user_id)


def estimate_tokens(text: str) -> int:
    """上游沒返回 usage 時按字數粗估（中文約 1 字 1 token，偏高估）。"""
    return len(text or "")


def cleanup(conn: Connection, days: int = LOG_KEEP_DAYS) -> dict:
    """刪除 days 天前的請求日誌和已過期會話（會話刪除級聯刪日誌）。"""
    cut = now() - timedelta(days=days)
    n_log = conn.execute(delete(GwLog).where(GwLog.created_at < cut)).rowcount
    n_ses = conn.execute(delete(GwSession).where(GwSession.expires_at < cut)).rowcount
    return {"logs": n_log, "sessions": n_ses}


if __name__ == "__main__":  # 命令行：python -m pathpilot.gateway.core cleanup
    import json
    import sys

    from ..db import get_engine

    if sys.argv[1:] != ["cleanup"]:
        sys.exit("用法：python -m pathpilot.gateway.core cleanup")
    with get_engine().begin() as c:
        print(json.dumps(cleanup(c), ensure_ascii=False))
