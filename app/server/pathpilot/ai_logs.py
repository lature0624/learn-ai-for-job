# 用途：M11-3 作答允許 AI 與「AI 協作記錄」過程證據（2026-12-06）。
#   用戶 2026-12-06 決定：考試不禁止使用 AI；AI 對話記錄是過程證據、不影響分數；技能卡展示「AI 協作方式」
#   （用了哪些工具、提了幾輪、人工修正了哪裡）。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 每次作答最多 1 份記錄：工具（≤5 個，每個 ≤20 字）、輪數（可空，0–500）、人工修正說明（≤300 字）、
#     對話原文（≤20000 字）、截圖（≤3 張，JPG／PNG／WEBP ≤5MB，ffmpeg 重新編碼去 EXIF，0600）；
#   - 可填寫時間：作答中，或交卷後 24 小時內；超時作廢的作答不可填；刪除隨時可以；
#   - 不影響分數：評分、通過線、狀態階梯都不讀這張表（grading／finderr／progress 均未引用）；
#   - 展示：本人可看全部（含原文和截圖）；技能卡「AI 協作方式」只列已通過作答的工具、輪數、人工修正說明，
#     授權僱主看到的同此（技能設為對僱主顯示時），對話原文和截圖只本人可見，不對僱主、同行公開；
#   - 保存：隨帳號保存，注銷刪記錄和截圖目錄；作答記錄刪除時級聯刪除。
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import mediagen
from .community import CommunityError
from .config import get_settings
from .identity_proofs import _reencode
from .models import AiLog, TestAttempt
from .uploads import sniff

SUB = "ailog"
TOOLS_MAX, TOOL_LEN = 5, 20
ROUNDS_MAX = 500
FIX_MAX = 300
TEXT_MAX = 20000
SHOTS_MAX = 3
SHOT_MB = 5
EDIT_HOURS = 24
DIR_CAP_MB = 500
CARD_MAX = 3  # 技能卡每項技能最多列最近 3 次
LINK_TTL_SEC = 600
CHUNK = 1 << 20
ACCEPT = ("jpg", "png", "webp")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# 2026-12-13（用戶：有些題用不到協作記錄）：只有「AI 參與產出成品」的題型才收協作記錄。
# 選擇題、找錯題、操作模擬題考即時判斷；寫提示詞題的過程平台已逐條記錄；實物現場題有錄像——都不需要再填。
LOG_QTYPES = ("work_brief", "firmware", "hwfile")
POLICY_PLAIN = "本题可以使用 AI 工具。我们考的是你和 AI 一起做出的结果和判断。"
POLICY_CHOICE = "本题不可使用 AI 工具，也不可请他人代答：选择题考的是你自己懂不懂。逐题限时，答完不能返回。"  # M17-12
POLICY_SKILL = "模拟操作、作品等题可以使用 AI 工具，考的是你和 AI 一起做出的结果；选择题不可使用 AI，逐题限时。"  # 技能頁總說明
POLICY = "本题可以使用 AI 工具（如 DeepSeek、豆包、通义等）。我们考的是你和 AI 一起做出的结果和判断；" \
         "交卷后 24 小时内可以选填 AI 协作记录作为过程证据，不影响分数。"
POLICY_MCP = "用你自己的 AI 来做。问需求、验收和拿主意由你本人完成。"  # M19


def policy(qtype: str) -> str:
    """題目說明中的 AI 使用規則；不收協作記錄的題型不提記錄。"""
    if qtype == "choice":
        return POLICY_CHOICE
    if qtype == "mcp_task":
        return POLICY_MCP
    return POLICY if qtype in LOG_QTYPES else POLICY_PLAIN


def now() -> datetime:
    return datetime.now(timezone.utc)


def _err(status: int, code: str, msg: str) -> CommunityError:
    return CommunityError(status, code, msg)


def root_dir(media_root: Path | None = None) -> Path:
    """截圖根目錄 media/ailog。"""
    return (media_root or mediagen.MEDIA_ROOT) / SUB


def user_dir(user_id: int, media_root: Path | None = None) -> Path:
    """某用戶的截圖目錄（注銷時整個刪除）。"""
    return root_dir(media_root) / f"u{user_id}"


def _dir_mb(p: Path) -> float:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6 if p.is_dir() else 0.0


def _shot_path(rel: str, media_root: Path | None) -> Path | None:
    """截圖絕對路徑；不在根目錄下或不存在返回 None。"""
    if not rel:
        return None
    root = root_dir(media_root).resolve()
    p = (root_dir(media_root) / rel).resolve()
    return p if root in p.parents and p.is_file() else None


def _attempt(conn: Connection, user_id: int, attempt_id: int):
    a = conn.execute(select(TestAttempt.id, TestAttempt.user_id, TestAttempt.status, TestAttempt.finished_at, TestAttempt.qtype)
                     .where(TestAttempt.id == attempt_id)).first()
    if not a or a.user_id != user_id:
        raise _err(404, "not_found", "没有找到这次作答")
    return a


def editable(status: str, finished_at: datetime | None, t: datetime | None = None) -> bool:
    """可填寫：作答中，或已交卷 24 小時內（純函數）。"""
    t = t or now()
    if status == "active":
        return True
    return status == "submitted" and finished_at is not None and finished_at > t - timedelta(hours=EDIT_HOURS)


def _check_editable(a) -> None:
    if a.qtype not in LOG_QTYPES:
        raise _err(409, "not_needed", "这道题不需要填写 AI 协作记录")
    if not editable(a.status, a.finished_at):
        if a.status in ("expired", "void"):
            raise _err(409, "expired", "这次作答已作废，不能填写 AI 协作记录")
        raise _err(409, "too_late", f"只能在作答中或交卷后 {EDIT_HOURS} 小时内填写")


def clean_tools(tools) -> list[str]:
    """工具清單去控制字符、去空、去重（不分大小寫）、截長；超過 5 個報錯（純函數）。"""
    out, seen = [], set()
    for t in tools or []:
        t = _CTRL.sub("", str(t)).strip()[:TOOL_LEN]
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    if len(out) > TOOLS_MAX:
        raise _err(400, "too_many_tools", f"最多填 {TOOLS_MAX} 个工具")
    return out


# ---------------- 本人 ----------------

def save(conn: Connection, user_id: int, attempt_id: int, tools, rounds: int | None,
         human_fix: str, log_text: str) -> dict:
    """保存（新建或覆蓋）一次作答的 AI 協作記錄；不改動作答的評分。"""
    a = _attempt(conn, user_id, attempt_id)
    _check_editable(a)
    tools = clean_tools(tools)
    if rounds is not None and not (0 <= int(rounds) <= ROUNDS_MAX):
        raise _err(400, "bad_rounds", f"轮数请填 0–{ROUNDS_MAX}")
    human_fix = _CTRL.sub("", human_fix or "").strip()
    log_text = _CTRL.sub("", (log_text or "").replace("\r\n", "\n")).strip()
    if len(human_fix) > FIX_MAX:
        raise _err(400, "fix_too_long", f"人工修正说明最多 {FIX_MAX} 字")
    if len(log_text) > TEXT_MAX:
        raise _err(400, "text_too_long", f"对话记录最多 {TEXT_MAX} 字，可只贴关键几轮或改传截图")
    if not (tools or human_fix or log_text):
        raise _err(400, "empty", "请至少填写用了哪些工具、人工修正说明或对话记录中的一项")
    vals = {"tools": tools, "rounds": None if rounds is None else int(rounds), "human_fix": human_fix,
            "log_text": log_text, "updated_at": now()}
    conn.execute(insert(AiLog).values(attempt_id=attempt_id, user_id=user_id, shots=[], created_at=now(), **vals)
                 .on_conflict_do_update(index_elements=[AiLog.attempt_id], set_=vals))
    return get(conn, user_id, attempt_id)


def add_shot(conn: Connection, user_id: int, attempt_id: int, filename: str, fobj: BinaryIO,
             media_root: Path | None = None) -> dict:
    """加 1 張對話截圖（最多 3 張；重新編碼去元數據；須先保存文字記錄）。"""
    a = _attempt(conn, user_id, attempt_id)
    _check_editable(a)
    r = conn.execute(select(AiLog.id, AiLog.shots).where(AiLog.attempt_id == attempt_id).with_for_update()).first()
    if not r:
        raise _err(409, "no_log", "请先保存工具或说明，再上传截图")
    shots = list(r.shots or [])
    if len(shots) >= SHOTS_MAX:
        raise _err(409, "shots_full", f"最多上传 {SHOTS_MAX} 张截图")
    if _dir_mb(root_dir(media_root)) > DIR_CAP_MB:
        raise _err(503, "full", "截图上传暂时繁忙，请稍后再试")
    head = fobj.read(16)
    ext = sniff(head, filename)
    if ext not in ACCEPT:
        raise _err(400, "bad_type", "截图只支持 JPG、PNG、WEBP 图片")
    udir = user_dir(user_id, media_root)
    udir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=udir) as td:
        raw = Path(td) / f"in.{ext}"
        size = len(head)
        with open(raw, "wb") as out:
            out.write(head)
            while chunk := fobj.read(CHUNK):
                size += len(chunk)
                if size > SHOT_MB * 1_000_000:
                    raise _err(413, "too_big", f"截图不能超过 {SHOT_MB}MB")
                out.write(chunk)
        rel = f"u{user_id}/a{attempt_id}_{secrets.token_hex(6)}.jpg"
        dst = root_dir(media_root) / rel
        try:
            _reencode(raw, dst)
        except (subprocess.SubprocessError, OSError):
            dst.unlink(missing_ok=True)
            raise _err(400, "bad_image", "图片无法识别，请换一张截图")
        os.chmod(dst, 0o600)
    shots.append(rel)
    conn.execute(AiLog.__table__.update().where(AiLog.id == r.id).values(shots=shots, updated_at=now()))
    return get(conn, user_id, attempt_id)


def del_shot(conn: Connection, user_id: int, attempt_id: int, n: int, media_root: Path | None = None) -> dict:
    """刪除第 n 張截圖（從 0 起；刪除不受 24 小時限制）。"""
    _attempt(conn, user_id, attempt_id)
    r = conn.execute(select(AiLog.id, AiLog.shots).where(AiLog.attempt_id == attempt_id).with_for_update()).first()
    shots = list((r.shots if r else None) or [])
    if not (0 <= n < len(shots)):
        raise _err(404, "not_found", "截图不存在")
    p = _shot_path(shots.pop(n), media_root)
    if p:
        p.unlink()
    conn.execute(AiLog.__table__.update().where(AiLog.id == r.id).values(shots=shots, updated_at=now()))
    return get(conn, user_id, attempt_id)


def delete(conn: Connection, user_id: int, attempt_id: int, media_root: Path | None = None) -> dict:
    """刪除整份記錄和截圖（隨時可以）。"""
    _attempt(conn, user_id, attempt_id)
    r = conn.execute(select(AiLog.id, AiLog.shots).where(AiLog.attempt_id == attempt_id)).first()
    if not r:
        raise _err(404, "not_found", "还没有 AI 协作记录")
    for rel in r.shots or []:
        p = _shot_path(rel, media_root)
        if p:
            p.unlink()
    conn.execute(AiLog.__table__.delete().where(AiLog.id == r.id))
    return get(conn, user_id, attempt_id)


def sign(attempt_id: int, n: int, exp: int) -> str:
    """截圖查看鏈接簽名（HMAC）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(key, f"ailog:{attempt_id}:{n}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def shot_url(attempt_id: int, n: int) -> str:
    """本人查看截圖的短時簽名鏈接。"""
    exp = int(now().timestamp()) + LINK_TTL_SEC
    return f"/api/test/ai-log/{attempt_id}/shots/{n}?exp={exp}&sig={sign(attempt_id, n, exp)}"


def shot_file(conn: Connection, attempt_id: int, n: int, exp: int, sig: str, media_root: Path | None = None) -> Path:
    """按簽名鏈接取截圖文件。"""
    if exp < now().timestamp() or not hmac.compare_digest(sig, sign(attempt_id, n, exp)):
        raise _err(403, "bad_sig", "链接已失效，请刷新页面")
    shots = conn.execute(select(AiLog.shots).where(AiLog.attempt_id == attempt_id)).scalar() or []
    p = _shot_path(shots[n], media_root) if 0 <= n < len(shots) else None
    if not p:
        raise _err(404, "not_found", "截图不存在")
    return p


def get(conn: Connection, user_id: int, attempt_id: int) -> dict:
    """本人查看某次作答的 AI 協作記錄（含原文和截圖鏈接）、能否填寫、規則說明。"""
    a = _attempt(conn, user_id, attempt_id)
    r = conn.execute(select(AiLog.__table__).where(AiLog.attempt_id == attempt_id)).first()
    log = None
    if r:
        log = {"tools": list(r.tools or []), "rounds": r.rounds, "human_fix": r.human_fix, "log_text": r.log_text,
               "shots": [{"n": i, "url": shot_url(attempt_id, i)} for i in range(len(r.shots or []))],
               "updated_at": r.updated_at.isoformat() if r.updated_at else None}
    return {"applicable": a.qtype in LOG_QTYPES,
            "editable": a.qtype in LOG_QTYPES and editable(a.status, a.finished_at), "policy": policy(a.qtype), "log": log,
            "limits": {"tools": TOOLS_MAX, "tool_len": TOOL_LEN, "rounds": ROUNDS_MAX, "fix": FIX_MAX,
                       "text": TEXT_MAX, "shots": SHOTS_MAX, "shot_mb": SHOT_MB, "hours": EDIT_HOURS},
            "note": "工具、轮数和人工修正说明会显示在技能卡「AI 协作方式」（已通过的作答）；对话原文和截图只有你自己能看到。不影响分数。"}


# ---------------- 技能卡 ----------------

def card_summaries(conn: Connection, user_id: int) -> dict[str, list[dict]]:
    """技能卡「AI 協作方式」：每項技能最近 3 次已通過作答的工具、輪數、人工修正說明（不含原文和截圖）。"""
    A = TestAttempt
    rows = conn.execute(select(A.id, A.skill_code, A.finished_at, AiLog.tools, AiLog.rounds, AiLog.human_fix)
                        .join(AiLog, AiLog.attempt_id == A.id)
                        .where(A.user_id == user_id, A.status == "submitted", A.passed.is_(True))
                        .order_by(A.finished_at.desc().nullslast(), A.id.desc())).all()
    out: dict[str, list[dict]] = {}
    for r in rows:
        lst = out.setdefault(r.skill_code, [])
        if len(lst) < CARD_MAX and (r.tools or r.human_fix):
            lst.append({"attempt_id": r.id, "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                        "tools": list(r.tools or []), "rounds": r.rounds, "human_fix": r.human_fix})
    return out


# ---------------- 注銷 ----------------

def remove_user_dir(user_id: int, media_root: Path | None = None) -> bool:
    """注銷：刪 media/ailog/u<id>/（記錄隨帳號級聯刪除）。"""
    base, target = root_dir(media_root).resolve(), user_dir(user_id, media_root).resolve()
    if base in target.parents and target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
        return True
    return False
