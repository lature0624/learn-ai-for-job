# 用途：M11-4 考試網關路由（2026-12-06）。
#   用戶端（需登錄，只限本人作答）：
#     POST   /api/test/attempts/{aid}/gateway            領取臨時令牌（明文只返回一次）、Base URL、可用模型、限額、挑戰碼
#     GET    /api/test/attempts/{aid}/gateway            查看狀態和最近請求日誌
#     DELETE /api/test/attempts/{aid}/gateway            撤銷令牌
#     POST   /api/test/attempts/{aid}/gateway/challenge  下發新的隨機挑戰碼
#   網關端（Bearer 考試令牌，OpenAI 兼容）：
#     GET  /api/gw/v1/models
#     POST /api/gw/v1/chat/completions（支持 stream=true，SSE 透傳）
#   錯誤一律用 OpenAI 格式 {"error": {"message", "type", "code"}}。
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .. import auth, budget
from ..community import CommunityError
from ..config import get_settings
from ..db import get_engine
from . import adapters, core

router = APIRouter()
BODY_MAX = 256 * 1024
ScriptQ = Query("hant", pattern="^(hans|hant)$")


def base_url() -> str:
    """給用戶填到工具裡的 Base URL。"""
    return get_settings().PUBLIC_BASE_URL.rstrip("/") + "/api/gw/v1"


def _models() -> list[str]:
    return sorted(adapters.registry())


def _closed():
    if not get_settings().GATEWAY_OPEN:
        raise CommunityError(403, "closed", "考试 AI 通道尚未开放")


def _user_call(fn, script: str):
    from ..main import _out  # 延遲導入：main 在末尾 include 本路由

    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except CommunityError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@router.post("/api/test/attempts/{aid}/gateway")
def gw_issue(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """為作答中的考試領取考試 AI 通道臨時令牌。"""
    def run(c):
        _closed()
        return core.issue(c, user.id, aid, _models(), base_url())
    return _user_call(run, script)


@router.get("/api/test/attempts/{aid}/gateway")
def gw_status(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """查看考試 AI 通道狀態和最近請求日誌（不含令牌）。"""
    return _user_call(lambda c: {**core.status(c, user.id, aid, _models()), "open": get_settings().GATEWAY_OPEN,
                                 "base_url": base_url()}, script)


@router.delete("/api/test/attempts/{aid}/gateway")
def gw_revoke(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """撤銷該作答的考試令牌。"""
    return _user_call(lambda c: core.revoke(c, user.id, aid), script)


@router.post("/api/test/attempts/{aid}/gateway/challenge")
def gw_challenge(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """下發新的隨機挑戰碼。"""
    def run(c):
        _closed()
        return core.rotate_challenge(c, user.id, aid)
    return _user_call(run, script)


# ---------------- OpenAI 兼容端 ----------------

def _err(e: core.GwError) -> JSONResponse:
    typ = {400: "invalid_request_error", 401: "authentication_error", 403: "permission_error",
           404: "not_found_error", 429: "rate_limit_error"}.get(e.status, "api_error")
    return JSONResponse({"error": {"message": e.msg, "type": typ, "code": e.code}}, status_code=e.status,
                        headers={"Cache-Control": "no-store"})


def _auth(authorization: str | None):
    if not get_settings().GATEWAY_OPEN:
        raise core.GwError(403, "gateway_closed", "考试 AI 通道尚未开放")
    with get_engine().begin() as c:
        return core.authenticate(c, authorization)


@router.get("/api/gw/v1/models")
def gw_models(authorization: str | None = Header(None)):
    """列出當前可用模型（需考試令牌）。"""
    try:
        _auth(authorization)
    except core.GwError as e:
        return _err(e)
    return {"object": "list", "data": [{"id": m, "object": "model", "owned_by": "pathpilot"} for m in _models()]}


def _reject(s, model: str, stream: bool, e: core.GwError, req_text: str = "") -> JSONResponse:
    with get_engine().begin() as c:
        core.finish(c, s, model=model, provider="", kind="llm", stream=stream, status="rejected", code=e.code,
                    prompt_tokens=0, completion_tokens=0, latency_ms=0, req_text=req_text, resp_text="",
                    reserved=False, billed=False)
    return _err(e)


def _settle(s, ad, stream, status, code, usage, latency_ms, req_text, resp_text):
    pt = int((usage or {}).get("prompt_tokens") or 0)
    ct = int((usage or {}).get("completion_tokens") or 0)
    if not usage and status == "ok":  # 上游沒給 usage：粗估
        ct = core.estimate_tokens(resp_text)
    with get_engine().begin() as c:
        core.finish(c, s, model=ad.alias, provider=ad.provider, kind=ad.kind, stream=stream, status=status, code=code,
                    prompt_tokens=pt, completion_tokens=ct, latency_ms=latency_ms, req_text=req_text,
                    resp_text=resp_text, reserved=True, billed=True)


@router.post("/api/gw/v1/chat/completions")
async def gw_chat(request: Request, authorization: str | None = Header(None)):
    """OpenAI 兼容 Chat Completions（只在作答中的考試會話內可用；限時、限額、單會話不並發）。"""
    try:
        s = _auth(authorization)
    except core.GwError as e:
        return _err(e)
    raw = await request.body()
    if len(raw) > BODY_MAX:
        return _reject(s, "", False, core.GwError(413, "too_large", "请求太大"))
    try:
        body = json.loads(raw or b"null")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _reject(s, "", False, core.GwError(400, "invalid_json", "请求体不是合法 JSON"))
    try:
        model, stream, payload, last_user = core.clean_request(body, s.max_tokens - s.used_tokens)
    except core.GwError as e:
        return _reject(s, str((body or {}).get("model") or "") if isinstance(body, dict) else "", False, e)
    ad = adapters.registry().get(model)
    if not ad:
        return _reject(s, model, stream, core.GwError(404, "model_not_found", f"没有这个模型：{model}"), last_user)
    try:
        with get_engine().begin() as c:
            budget.check(c, "gateway")
            core.reserve(c, s)
    except budget.BudgetBlocked as b:
        return _reject(s, model, stream, core.GwError(503, "budget", b.msg), last_user)
    except core.GwError as e:
        return _reject(s, model, stream, e, last_user)
    if not core.acquire_slot():
        _settle(s, ad, stream, "rejected", "server_busy", None, 0, last_user, "")
        return _err(core.GwError(503, "server_busy", "考试 AI 通道繁忙，请稍后再试"))
    t0 = time.monotonic()
    try:
        up = ad.open(payload, stream)
    except Exception as e:  # noqa: BLE001
        core.release_slot()
        _settle(s, ad, stream, "error", "upstream_unreachable", None, int((time.monotonic() - t0) * 1000), last_user,
                type(e).__name__)
        return _err(core.GwError(502, "upstream_unreachable", "模型服务暂时连不上，请稍后再试"))
    if up.status != 200:
        d = up.json()
        up.close()
        core.release_slot()
        msg = str(((d or {}).get("error") or {}).get("message") or "")[:200]
        _settle(s, ad, stream, "error", f"upstream_{up.status}", None, int((time.monotonic() - t0) * 1000), last_user,
                msg)
        st = 400 if up.status in (400, 422) else 502
        return _err(core.GwError(st, f"upstream_{up.status}", "模型服务返回错误" + (f"：{msg}" if st == 400 and msg else "")))
    if not stream:
        try:
            d = up.json()
        finally:
            up.close()
            core.release_slot()
        text = ""
        try:
            text = d["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            pass
        _settle(s, ad, False, "ok", "", d.get("usage"), int((time.monotonic() - t0) * 1000), last_user, text)
        d["model"] = ad.alias
        return JSONResponse(d, headers={"Cache-Control": "no-store"})

    def gen():
        buf, usage, status, code = [], None, "ok", ""
        try:
            for line in up.lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    ch = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if ch.get("usage"):
                    usage = ch["usage"]
                for c in ch.get("choices") or []:
                    piece = (c.get("delta") or {}).get("content")
                    if piece and sum(map(len, buf)) < core.RESP_LOG_CHARS:
                        buf.append(piece)
                ch["model"] = ad.alias
                yield f"data: {json.dumps(ch, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:  # noqa: BLE001
            status, code = "error", "stream_broken"
            buf.append(f"[{type(e).__name__}]")
        finally:
            up.close()
            core.release_slot()
            _settle(s, ad, True, status, code, usage, int((time.monotonic() - t0) * 1000), last_user, "".join(buf))

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
