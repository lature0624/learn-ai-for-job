# 用途：M10-8 內測意見反饋（2026-12-05）。
#   用戶在「我的 → 意见反馈」提交文字（必填）＋可選 1 張截圖；後台運營頁 /api/admin/ops#feedback 查看、看截圖、標已處理／重新打開。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 類型 bug（问题）／suggest（建议）／other（其他）；文字 5–1000 字；可附所在頁面（前端自動帶路由，≤100 字）；
#   - 截圖只收 JPG／PNG／WEBP、≤5MB、每條最多 1 張，須在提交後 10 分鐘內補傳（先建反饋再傳圖）；
#     上傳時用 ffmpeg 重新編碼去掉 EXIF（定位等），原文件不保存；權限 0600，只有後台可看；
#   - 限流：每人 24 小時最多 5 條（另有 nginx 全局 IP 限流）；
#   - 截圖保存：標已處理 30 天後刪除，未處理的最長保存 90 天；文字隨帳號保存，注銷時刪除（含截圖目錄）；
#   - 用戶可看自己最近 20 條反饋的狀態（待处理／已处理），後台備註不給用戶看。
from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from . import mediagen
from .community import CommunityError
from .identity_proofs import _reencode
from .models import Feedback
from .uploads import sniff

SUB = "feedback"
CATEGORIES = {"bug": "问题", "suggest": "建议", "other": "其他"}
BODY_MIN, BODY_MAX = 5, 1000
PAGE_MAX = 100
NOTE_MAX = 200
DAILY_MAX = 5
SHOT_MB = 5
SHOT_WINDOW_MIN = 10
SHOT_KEEP_DONE_DAYS = 30
SHOT_KEEP_MAX_DAYS = 90
DIR_CAP_MB = 300
MINE_LIMIT = 20
CHUNK = 1 << 20
ACCEPT = ("jpg", "png", "webp")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def now() -> datetime:
    return datetime.now(timezone.utc)


def _err(status: int, code: str, msg: str) -> CommunityError:
    return CommunityError(status, code, msg)


def root_dir(media_root: Path | None = None) -> Path:
    """反饋截圖根目錄 media/feedback。"""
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


# ---------------- 用戶 ----------------

def submit(conn: Connection, user_id: int, category: str, body: str, page: str = "") -> dict:
    """提交一條反饋（文字）；返回 id 和補傳截圖的期限（分鐘）。"""
    if category not in CATEGORIES:
        raise _err(400, "bad_category", "请选择反馈类型")
    body = _CTRL.sub("", body or "").strip()
    if len(body) < BODY_MIN:
        raise _err(400, "too_short", f"请至少写 {BODY_MIN} 个字，说清楚遇到的问题或建议")
    if len(body) > BODY_MAX:
        raise _err(400, "too_long", f"反馈最多 {BODY_MAX} 字")
    page = _CTRL.sub("", page or "").strip()[:PAGE_MAX]
    conn.execute(select(func.pg_advisory_xact_lock(66_000_000 + user_id)))
    n = conn.execute(select(func.count()).select_from(Feedback).where(
        Feedback.user_id == user_id, Feedback.created_at > now() - timedelta(hours=24))).scalar_one()
    if n >= DAILY_MAX:
        raise _err(429, "daily_limit", f"24 小时内最多提交 {DAILY_MAX} 条反馈，请明天再试")
    fid = conn.execute(Feedback.__table__.insert().values(
        user_id=user_id, category=category, body=body, page=page, created_at=now()).returning(Feedback.id)).scalar_one()
    return {"id": fid, "shot_minutes": SHOT_WINDOW_MIN}


def add_shot(conn: Connection, user_id: int, fid: int, filename: str, fobj: BinaryIO,
             media_root: Path | None = None) -> dict:
    """給自己剛提交的反饋補 1 張截圖（重新編碼去元數據）。"""
    r = conn.execute(select(Feedback.__table__).where(Feedback.id == fid, Feedback.user_id == user_id)
                     .with_for_update()).first()
    if not r:
        raise _err(404, "not_found", "没有找到这条反馈")
    if r.shot_rel or r.shot_deleted_at:
        raise _err(409, "has_shot", "每条反馈只能附 1 张截图")
    if r.created_at < now() - timedelta(minutes=SHOT_WINDOW_MIN):
        raise _err(409, "too_late", "已超过补传截图的时间，请重新提交反馈")
    if _dir_mb(root_dir(media_root)) > DIR_CAP_MB:
        raise _err(503, "full", "截图上传暂时繁忙，文字反馈已收到")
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
        rel = f"u{user_id}/f{fid}_{secrets.token_hex(6)}.jpg"
        dst = root_dir(media_root) / rel
        try:
            _reencode(raw, dst)
        except (subprocess.SubprocessError, OSError):
            dst.unlink(missing_ok=True)
            raise _err(400, "bad_image", "图片无法识别，请换一张截图")
        os.chmod(dst, 0o600)
    conn.execute(update(Feedback).where(Feedback.id == fid).values(shot_rel=rel))
    return {"ok": True}


def mine(conn: Connection, user_id: int) -> dict:
    """本人最近的反饋（只給狀態，不給後台備註）。"""
    rows = conn.execute(select(Feedback.__table__).where(Feedback.user_id == user_id)
                        .order_by(Feedback.id.desc()).limit(MINE_LIMIT)).all()
    return {"items": [{"id": r.id, "category": r.category, "category_name": CATEGORIES.get(r.category, r.category),
                       "body": r.body, "has_shot": bool(r.shot_rel), "status": r.status,
                       "status_name": "已处理" if r.status == "done" else "待处理",
                       "created_at": r.created_at.isoformat()} for r in rows],
            "categories": [{"code": k, "name": v} for k, v in CATEGORIES.items()],
            "limits": {"body_min": BODY_MIN, "body_max": BODY_MAX, "daily": DAILY_MAX, "shot_mb": SHOT_MB}}


# ---------------- 後台 ----------------

def admin_list(conn: Connection, status: str = "open", limit: int = 200) -> dict:
    """反饋列表（open 按先後、done 按處理時間倒序），帶用戶手機尾號；另給待處理總數。"""
    from .models import User
    if status not in ("open", "done"):
        status = "open"
    F = Feedback
    order = F.created_at if status == "open" else F.handled_at.desc()
    rows = conn.execute(select(F.__table__, User.phone).join(User, User.id == F.user_id)
                        .where(F.status == status).order_by(order).limit(limit)).all()
    n_open = conn.execute(select(func.count()).select_from(F).where(F.status == "open")).scalar_one()
    return {"open": n_open, "items": [{
        "id": r.id, "user_id": r.user_id, "phone_tail": (r.phone or "")[-4:], "category": r.category,
        "category_name": CATEGORIES.get(r.category, r.category), "body": r.body, "page": r.page,
        "has_shot": bool(r.shot_rel), "shot_deleted": r.shot_deleted_at is not None, "status": r.status,
        "admin_note": r.admin_note, "handled_by": r.handled_by,
        "handled_at": r.handled_at.isoformat() if r.handled_at else None,
        "created_at": r.created_at.isoformat()} for r in rows]}


def admin_shot(conn: Connection, fid: int, media_root: Path | None = None) -> Path:
    """後台查看截圖。"""
    rel = conn.execute(select(Feedback.shot_rel).where(Feedback.id == fid)).scalar()
    p = _shot_path(rel or "", media_root)
    if not p:
        raise _err(404, "not_found", "截图不存在或已删除")
    return p


def handle(conn: Connection, fid: int, action: str, note: str, actor: str) -> dict:
    """標已處理（done）／重新打開（reopen）；備註只後台可見。"""
    if action not in ("done", "reopen"):
        raise _err(400, "bad_action", "action 只能是 done／reopen")
    r = conn.execute(select(Feedback.status).where(Feedback.id == fid).with_for_update()).first()
    if not r:
        raise _err(404, "not_found", "没有找到这条反馈")
    want = "done" if action == "done" else "open"
    if r.status == want:
        raise _err(409, "same_status", "已是该状态")
    vals: dict = {"status": want, "admin_note": (note or "").strip()[:NOTE_MAX], "handled_by": actor[:48]}
    vals["handled_at"] = now() if want == "done" else None
    conn.execute(update(Feedback).where(Feedback.id == fid).values(**vals))
    return {"ok": True, "status": want}


def open_count(conn: Connection) -> int:
    """待處理反饋數（後台待辦）。"""
    return conn.execute(select(func.count()).select_from(Feedback).where(Feedback.status == "open")).scalar_one()


# ---------------- 清理與注銷 ----------------

def cleanup(conn: Connection, media_root: Path | None = None) -> dict:
    """每日清理截圖：已處理滿 30 天、或提交滿 90 天的刪除（文字保留）。"""
    F, t = Feedback, now()
    rows = conn.execute(select(F.id, F.shot_rel).where(
        F.shot_rel != "",
        ((F.status == "done") & (F.handled_at < t - timedelta(days=SHOT_KEEP_DONE_DAYS)))
        | (F.created_at < t - timedelta(days=SHOT_KEEP_MAX_DAYS)))).all()
    for r in rows:
        p = _shot_path(r.shot_rel, media_root)
        if p:
            p.unlink()
        conn.execute(update(F).where(F.id == r.id).values(shot_rel="", shot_deleted_at=t))
    return {"shots_deleted": len(rows)}


def remove_user_dir(user_id: int, media_root: Path | None = None) -> bool:
    """注銷：刪 media/feedback/u<id>/（記錄隨帳號級聯刪除）。"""
    base, target = root_dir(media_root).resolve(), user_dir(user_id, media_root).resolve()
    if base in target.parents and target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
        return True
    return False


if __name__ == "__main__":  # 定時清理：python -m pathpilot.feedback cleanup
    from .db import get_engine

    if sys.argv[1:] != ["cleanup"]:
        sys.exit("用法：python -m pathpilot.feedback cleanup")
    with get_engine().begin() as c:
        print(now().isoformat(), "feedback cleanup", cleanup(c))
