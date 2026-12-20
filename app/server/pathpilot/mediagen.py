# 用途：M3-2b 找錯題題圖／鏡頭生成（2026-12-01）。按出題方案的 gen_prompt＋埋錯清單調火山方舟：
#       出圖 Seedream（doubao-seedream-5-5，2026-12-04 起；原 5-0-pro，1024×1024，同步返回）、出視頻 Seedance（doubao-seedance-2-0-fast，
#       480p、5 秒，異步任務輪詢）。結果存 app/media/qbank/q<題號>/NN.jpg|mp4，用 ffprobe 量寬高時長後
#       finderr.attach_media 掛接（狀態 generated，等人工標註）。
#       每次調用（含失敗）寫 gen_usage 用量賬（M4-2 預算保險絲沿用）；費用為估算，單價見 PRICE_*。
#       保守閘：單次命令最多生成 MAX_PER_RUN 項；題庫用途每日上限 DAILY_CAP（按 gen_usage 計）。
from __future__ import annotations

import base64
import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import func, insert, select
from sqlalchemy.engine import Connection

from . import budget, finderr
from .config import PROJECT_ROOT
from .models import GenUsage, QuestionMedia

MEDIA_ROOT = PROJECT_ROOT / "app" / "media"
IMAGE_MODEL = "doubao-seedream-5-5-261028"  # 2026-12-04 用戶定改用 Seedream 5.5（實測 1024x1024 出圖正常）；之前用 5-0-pro-260628
VIDEO_MODEL = "doubao-seedance-2-0-fast-260128"  # 2026-12-01 用戶確認默認 Seedance 2.0 fast； 帶版本號；不帶版本號會 404（2026-12-01 實測）
IMAGE_SIZE = "1024x1024"
VIDEO_RES, VIDEO_SEC, VIDEO_RATIO = "480p", 5, "16:9"
# 估算單價（元）：Seedream 5.5 按張（暫沿用 4.0 估價，待按實際賬單改）；Seedance 按輸出 tokens（每百萬）。待用戶按實際賬單確認後改。
PRICE_IMAGE_CNY = 0.20
PRICE_VIDEO_CNY_PER_MTOK = 15.0
PRICE_VISION_CNY_PER_MTOK = 6.0  # M4-4 看圖評分（qwen3.8-flash／qwen3-vl-plus）按總 tokens 每百萬估，偏高估待確認
MAX_PER_RUN = 10
DAILY_CAP = {"image": 20, "video": 10}  # 題庫用途每日上限（成功＋失敗都計）

# 生成器簽名：(kind, prompt) -> {"data": bytes, "ext": str, "tokens": int, "task_id": str}
Generator = Callable[[str, str], dict]


def build_prompt(media_type: str, gen_prompt: str, planted: list[dict]) -> str:
    """把場景提示詞和埋錯清單合成生成提示詞：有埋錯就明確要求畫出該瑕疵，無埋錯就要求自然無瑕疵。"""
    base = gen_prompt.strip()
    if not planted:
        tail = "畫面自然、真實，人物肢體、文字和物體結構都正確，沒有任何變形或瑕疵。"
    else:
        flaws = "；".join(f"{p.get('where', '')}：{p.get('looks_like', '')}" for p in planted if isinstance(p, dict))
        tail = f"（出題用素材）請在畫面中刻意保留以下 AI 生成常見瑕疵，其餘部分保持自然：{flaws}。"
    if media_type == "image":
        tail += "畫面中不要出現任何文字、水印或標誌。"
    return f"{base}\n{tail}"[:1800]


def estimate_cost(kind: str, units: int, tokens: int) -> float:
    """按估算單價計費（元，保留 4 位）；kind=llm 為 DeepSeek 按 tokens 計。"""
    if kind == "llm":
        return budget.llm_cost(tokens)
    if kind == "vision":  # M4-4 看圖評分（百煉），按 tokens 估
        return round(max(0, tokens) / 1_000_000 * PRICE_VISION_CNY_PER_MTOK, 4)
    if kind == "image":
        return round(units * PRICE_IMAGE_CNY, 4)
    return round(tokens / 1_000_000 * PRICE_VIDEO_CNY_PER_MTOK, 4)


def record_usage(conn: Connection, kind: str, model: str, purpose: str, ref: str, units: int, tokens: int,
                 ok: bool, error: str = "", task_id: str = "", user_id: int | None = None) -> None:
    """寫一條生成用量賬（失敗也記，units=0）。"""
    conn.execute(insert(GenUsage).values(
        kind=kind, model=model[:64], purpose=purpose[:16], ref=ref[:64], user_id=user_id, units=units,
        tokens=tokens, est_cost_cny=estimate_cost(kind, units, tokens) if ok else 0, ok=ok,
        error=error[:500], task_id=task_id[:80]))


def used_today(conn: Connection, kind: str, purpose: str = "qbank") -> int:
    """近 24 小時某用途某類型的調用次數（含失敗）。"""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    return int(conn.execute(select(func.count()).select_from(GenUsage).where(
        GenUsage.kind == kind, GenUsage.purpose == purpose, GenUsage.created_at >= since)).scalar() or 0)


def probe(path: Path) -> tuple[int, int, float]:
    """用 ffprobe 量寬、高、時長（圖片時長為 0）。"""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    d = json.loads(out)
    st = (d.get("streams") or [{}])[0]
    dur = (d.get("format") or {}).get("duration")
    try:
        dur_f = float(dur) if dur not in (None, "N/A") else 0.0
    except ValueError:
        dur_f = 0.0
    return int(st.get("width") or 0), int(st.get("height") or 0), dur_f


# ---------------- 方舟調用（密鑰從配置讀，不打印） ----------------

def _ark():
    import httpx

    from .config import get_settings

    s = get_settings()
    if not s.ARK_API_KEY or not s.ARK_BASE_URL:
        raise RuntimeError("未配置 ARK_API_KEY／ARK_BASE_URL")
    return httpx, s.ARK_BASE_URL.rstrip("/"), {"Authorization": f"Bearer {s.ARK_API_KEY.get_secret_value()}"}


def ark_generate(kind: str, prompt: str, poll_every: float = 10.0, max_wait: float = 600.0) -> dict:
    """真實調用方舟生成一項；返回 {"data","ext","tokens","task_id","model"}。失敗拋 RuntimeError（訊息不含密鑰）。"""
    httpx, base, hdr = _ark()
    if kind == "image":
        r = httpx.post(f"{base}/images/generations", headers=hdr, timeout=180, json={
            "model": IMAGE_MODEL, "prompt": prompt, "size": IMAGE_SIZE, "n": 1,
            "response_format": "b64_json", "watermark": False})
        if r.status_code >= 400:
            raise RuntimeError(f"出圖 HTTP {r.status_code}: {r.text[:300]}")
        d = r.json()
        img = (d.get("data") or [{}])[0]
        if not img.get("b64_json"):
            raise RuntimeError(f"出圖無結果: {str(d)[:300]}")
        return {"data": base64.b64decode(img["b64_json"]), "ext": "jpg", "model": d.get("model", IMAGE_MODEL),
                "tokens": int((d.get("usage") or {}).get("total_tokens", 0)), "task_id": ""}
    body = {"model": VIDEO_MODEL, "content": [{"type": "text", "text": prompt}], "resolution": VIDEO_RES,
            "duration": VIDEO_SEC, "ratio": VIDEO_RATIO, "watermark": False, "generate_audio": False}
    r = httpx.post(f"{base}/contents/generations/tasks", headers=hdr, timeout=60, json=body)
    if r.status_code == 400 and "generate_audio" in r.text:  # 型號不支持該參數時去掉重試
        body.pop("generate_audio")
        r = httpx.post(f"{base}/contents/generations/tasks", headers=hdr, timeout=60, json=body)
    if r.status_code >= 400:
        raise RuntimeError(f"建視頻任務 HTTP {r.status_code}: {r.text[:300]}")
    tid = r.json().get("id", "")
    t0 = time.monotonic()
    while True:
        time.sleep(poll_every)
        g = httpx.get(f"{base}/contents/generations/tasks/{tid}", headers=hdr, timeout=60)
        if g.status_code >= 400:
            raise RuntimeError(f"查任務 {tid} HTTP {g.status_code}: {g.text[:300]}")
        d = g.json()
        st = d.get("status")
        if st == "succeeded":
            url = (d.get("content") or {}).get("video_url")
            v = httpx.get(url, timeout=180, follow_redirects=True)
            v.raise_for_status()
            return {"data": v.content, "ext": "mp4", "model": d.get("model", VIDEO_MODEL), "task_id": tid,
                    "tokens": int((d.get("usage") or {}).get("completion_tokens")
                                  or (d.get("usage") or {}).get("total_tokens") or 0)}
        if st in ("failed", "expired", "cancelled"):
            raise RuntimeError(f"視頻任務 {tid} {st}: {str(d.get('error'))[:300]}")
        if time.monotonic() - t0 > max_wait:
            raise RuntimeError(f"視頻任務 {tid} 超時 {max_wait:.0f} 秒（狀態 {st}）")


# ---------------- 為題目生成並掛接 ----------------

def pending_items(conn: Connection, qid: int) -> list[int]:
    """題目中尚未生成媒體的項號。"""
    return list(conn.execute(select(QuestionMedia.item_no).where(
        QuestionMedia.question_id == qid, QuestionMedia.status == "pending").order_by(QuestionMedia.item_no)).scalars())


def generate_for_question(conn: Connection, qid: int, items: list[int] | None = None, limit: int | None = None,
                          gen: Generator | None = None, actor: str = "system", dry_run: bool = False,
                          media_root: Path | None = None) -> dict:
    """為找錯題生成媒體並掛接：指定 items 就生成這些項，否則取未生成的前 limit 項（默認 1）；受 MAX_PER_RUN 和 DAILY_CAP 限制。
    每項單獨提交事務由調用方負責（本函數每項結束不 commit）；返回 {done, failed, skipped, items:[...]}。"""
    gen = gen or ark_generate
    root = media_root or MEDIA_ROOT
    rows = {r["item_no"]: r for r in finderr.list_media(conn, qid)}
    if not rows:
        raise ValueError("題目尚無題圖記錄，先 media/init")
    todo = items if items else pending_items(conn, qid)
    if limit is None:
        limit = len(todo) if items else 1
    todo = [n for n in todo if n in rows][:max(0, min(limit, MAX_PER_RUN))]
    out = {"done": 0, "failed": 0, "skipped": 0, "items": []}
    for no in todo:
        r = rows[no]
        kind = r["media_type"]
        prompt = build_prompt(kind, r["gen_prompt"], r["planned_errors"])
        if dry_run:
            out["items"].append({"item": no, "kind": kind, "prompt": prompt})
            continue
        try:  # M4-2 預算保險絲
            budget.check(conn, "qbank")
        except budget.BudgetBlocked as e:
            out["skipped"] += 1
            out["items"].append({"item": no, "error": e.msg})
            continue
        if used_today(conn, kind) >= DAILY_CAP[kind]:
            out["skipped"] += 1
            out["items"].append({"item": no, "error": f"{kind} 今日題庫生成已達上限 {DAILY_CAP[kind]}"})
            continue
        ref = f"q{qid}#{no}"
        try:
            res = gen(kind, prompt)
        except Exception as e:  # noqa: BLE001 失敗記賬後繼續下一項
            record_usage(conn, kind, IMAGE_MODEL if kind == "image" else VIDEO_MODEL, "qbank", ref, 0, 0, False, str(e))
            out["failed"] += 1
            out["items"].append({"item": no, "error": str(e)[:300]})
            continue
        rel = f"qbank/q{qid}/{no:02d}.{res['ext']}"
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(res["data"])
        w, h, dur = probe(path)
        record_usage(conn, kind, res.get("model", ""), "qbank", ref, 1, int(res.get("tokens", 0)), True,
                     task_id=res.get("task_id", ""))
        finderr.attach_media(conn, qid, no, rel, w, h, dur if kind == "video" else 0.0, res.get("model", ""), actor)
        out["done"] += 1
        out["items"].append({"item": no, "file": rel, "w": w, "h": h, "dur": round(dur, 2) if kind == "video" else 0.0,
                             "tokens": int(res.get("tokens", 0)), "est_cny": estimate_cost(kind, 1, int(res.get("tokens", 0)))})
    return out


def usage_summary(conn: Connection, days: int = 30) -> list[dict]:
    """近 N 天按類型、用途匯總：次數、成功數、tokens、估算費用。"""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    q = select(GenUsage.kind, GenUsage.purpose, func.count(), func.sum(GenUsage.units), func.sum(GenUsage.tokens),
               func.sum(GenUsage.est_cost_cny)).where(GenUsage.created_at >= since).group_by(GenUsage.kind, GenUsage.purpose)
    return [{"kind": k, "purpose": p, "calls": c, "ok_units": int(u or 0), "tokens": int(t or 0), "est_cny": float(m or 0)}
            for k, p, c, u, t, m in conn.execute(q)]
