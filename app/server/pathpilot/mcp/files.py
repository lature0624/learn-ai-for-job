# 用途：M19-8 協作題交文件（2026-12-21）。圖片、視頻、工程文件不塞進對話：
#   ① AI 工具調用 MCP 工具 get_upload_url，拿到一個一次性上傳地址（15 分鐘內有效，只能用一次），用 curl -T 等把文件 PUT 上來；
#   ② 用戶也可以在網頁上手動上傳（AI 工具不能上傳文件時）；
#   ③ 交成果時，result 裡按題目的 uploads.field 寫文件編號；平台核對編號屬於本題、類型符合，再把文件信息存進這一版成果。
#   只有題目在 TASKS 裡寫了 uploads＝{field, media, max} 才收文件；類型、單個大小、每題總量沿用 uploads.py（按文件頭識別，不信擴展名）。
#   文件存 media/uploads/mcp/<a答題id|p練習id>/<隨機碼>.<類型>；不用原文件名落盤。查看用簽名鏈接（30 分鐘），只對圖片、視頻、PDF。
#   清理（每日 testgen cleanup）：作廢的考試 7 天後刪；練習和作答被刪掉後留下的文件一併刪。
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import shutil
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .. import attempts as att
from .. import mediagen, uploads
from ..config import get_settings
from ..models import McpFile, TestAttempt
from .bank import TASKS

SUB = "mcp"
TICKET_MIN = 15
LINK_TTL_SEC = 1800
KEEP_DAYS = 7
ROOT: Path | None = None      # 測試時改成臨時目錄；None＝mediagen.MEDIA_ROOT
MEDIA_NAME = {"image": "图片", "video": "视频", "doc": "PDF 或文字文件", "project": "工程文件（PSD／ZIP）"}


class FileError(att.TestError):
    """交文件出錯；code 對應 HTTP 狀態。"""

    __test__ = False


def spec(key: str) -> dict | None:
    """題目收文件的規定 {field, media, max}；不收文件返回 None。"""
    return TASKS[key].get("uploads")


def _sig(msg: str) -> str:
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()[:32]


# ---------------- 屬於誰 ----------------

def owner(conn: Connection, kind: str, oid: int, user_id: int) -> tuple[str, dict]:
    """作答中的協作題（kind＝a 考試、p 練習）；返回（題目鍵, 記錄）。不收文件、已交卷、別人的都報錯。"""
    if kind == "a":
        att.expire_stale(conn, user_id)
        a = att.get(conn, oid, user_id)
        att._check_open(conn, a)
        from . import tasks
        key = tasks._key(conn, a)
    elif kind == "p":
        from . import practice
        a = practice.get(conn, oid, user_id)
        if a["status"] != "active":
            raise FileError(409, "这次练习已交卷")
        key = a["task"]
    else:
        raise FileError(404, "没有找到这道题")
    if not spec(key):
        raise FileError(400, "这道题不用交文件")
    return key, a


def path_of(rel: str) -> Path:
    """文件在磁盤上的位置（M19-9 交成果時量文件用）。"""
    return (ROOT or mediagen.MEDIA_ROOT) / rel


def _where(kind: str, oid: int):
    return (McpFile.attempt_id == oid) if kind == "a" else (McpFile.practice_id == oid)


def live(conn: Connection, kind: str, oid: int) -> list[dict]:
    return [dict(r) for r in conn.execute(select(McpFile.__table__).where(_where(kind, oid), McpFile.deleted_at.is_(None)).order_by(McpFile.id)).mappings()]


# ---------------- 一次性上傳地址 ----------------

def ticket(kind: str, oid: int | str, user_id: int, name: str) -> str:
    """簽一個上傳憑證：屬於哪道題、誰、文件名、過期時間、隨機碼（用過即作廢）。"""
    exp = int(att.now().timestamp()) + TICKET_MIN * 60
    nm = base64.urlsafe_b64encode(Path(name or "").name[:120].encode()).decode().rstrip("=")
    body = f"{kind}{oid}.{user_id}.{secrets.token_hex(8)}.{exp}.{nm}"
    return f"{body}.{_sig('mcpup:' + body)}"


def read_ticket(t: str) -> dict:
    """驗憑證；返回 {kind, oid, user_id, nonce, name}。"""
    parts = (t or "").split(".")
    if len(parts) != 6 or not hmac.compare_digest(_sig("mcpup:" + ".".join(parts[:5])), parts[5]):
        raise FileError(403, "上传地址无效")
    ko, uid, nonce, exp, nm = parts[:5]
    oid, _, no = ko[1:].partition("x")      # M19-11 作品題寫成 w<答題id>x<第幾項>
    if not (ko[:1] in ("a", "p", "w") and oid.isdigit() and (no.isdigit() if ko[0] == "w" else ko[1:].isdigit()) and uid.isdigit() and exp.isdigit()):
        raise FileError(403, "上传地址无效")
    if int(exp) < att.now().timestamp():
        raise FileError(410, "上传地址已过期，请让 AI 重新调用 get_upload_url")
    try:
        name = base64.urlsafe_b64decode(nm + "=" * (-len(nm) % 4)).decode()
    except ValueError:
        name = ""
    return {"kind": ko[0], "oid": int(oid), "no": int(no or 0), "user_id": int(uid), "nonce": nonce, "name": name}


def upload_url(conn: Connection, kind: str, oid: int, user_id: int, name: str) -> dict:
    """給 AI 工具的上傳說明（先檢查還能不能交）。"""
    from .oauth import resource

    key, _ = owner(conn, kind, oid, user_id)
    sp, have = spec(key), live(conn, kind, oid)
    if len(have) >= sp["max"]:
        raise FileError(409, f"这道题最多交 {sp['max']} 个文件，请让用户在网页上删掉不要的再传")
    url = f"{resource()}/upload/{ticket(kind, oid, user_id, name)}"
    return {"url": url, "method": "PUT", "how": f'curl -sS -T "<本地文件路径>" "{url}"', "one_time": True, "expires_in_min": TICKET_MIN,
            "accept": [MEDIA_NAME[m] for m in sp["media"]], "max_mb": max(mb for _, (m, mb) in uploads.TYPES.items() if m in sp["media"]),
            "files_left": sp["max"] - len(have), "then": f"上传成功会返回文件编号，交成果时把编号写进 {sp['field']}"}


# ---------------- 保存 ----------------

def save(conn: Connection, kind: str, oid: int, user_id: int, name: str, fobj: BinaryIO, via: str, nonce: str | None = None,
         media_root: Path | None = None) -> dict:
    """保存一個文件（流式寫盤、邊寫邊限大小）；nonce＝上傳憑證的隨機碼，同一憑證只能用一次。返回文件項。"""
    key, _ = owner(conn, kind, oid, user_id)
    sp = spec(key)
    conn.execute(select(func.pg_advisory_xact_lock(7_305_100_000_000 + user_id)))      # 防並發繞過數量和總量限制
    if nonce and conn.execute(select(McpFile.id).where(McpFile.ticket == nonce)).first():
        raise FileError(409, "这个上传地址已经用过了，请让 AI 重新调用 get_upload_url")
    have = live(conn, kind, oid)
    if len(have) >= min(sp["max"], uploads.MAX_FILES):
        raise FileError(409, f"这道题最多交 {sp['max']} 个文件，请先删掉不要的")
    base = media_root or mediagen.MEDIA_ROOT
    if uploads._dir_mb(uploads.root_dir(base)) >= uploads.DIR_CAP_MB:
        raise FileError(503, "上传空间暂时已满，请稍后再试")
    head = fobj.read(4096)
    name = Path(name or "").name[:120]
    ftype = uploads.sniff(head, name)
    media, cap_mb = uploads.TYPES.get(ftype, ("", 0))
    if media not in sp["media"]:
        raise FileError(415, "这道题只收" + "、".join(MEDIA_NAME[m] for m in sp["media"]))
    limit = min(cap_mb * 1_000_000, uploads.MAX_TOTAL_MB * 1_000_000 - sum(r["size_bytes"] for r in have))
    rel = f"{uploads.SUB}/{SUB}/{kind}{oid}/{secrets.token_hex(12)}.{ftype}"
    dst = base / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    h, size = hashlib.sha256(), 0
    try:
        with open(dst, "wb") as out:
            chunk = head
            while chunk:
                size += len(chunk)
                if size > limit:
                    raise FileError(413, f"{ftype.upper()} 文件不能超过 {cap_mb}MB" if size > cap_mb * 1_000_000 else f"每题文件合计不能超过 {uploads.MAX_TOTAL_MB}MB")
                h.update(chunk)
                out.write(chunk)
                chunk = fobj.read(uploads.CHUNK)
        if size == 0:
            raise FileError(400, "文件是空的")
        meta = uploads.probe(dst) if media in uploads.FINAL_MEDIA else {"width": 0, "height": 0, "duration_sec": 0}
        if media in uploads.FINAL_MEDIA and (meta["width"] <= 0 or meta["height"] <= 0):
            raise FileError(415, "无法识别这个文件，可能已损坏或不是有效的图片／视频")
        if meta["width"] * meta["height"] > uploads.MAX_PIXELS:
            raise FileError(413, f"画面尺寸过大（{meta['width']}×{meta['height']}），请缩小到 5000 万像素以内")
        with conn.begin_nested():
            fid = conn.execute(McpFile.__table__.insert().values(
                user_id=user_id, attempt_id=oid if kind == "a" else None, practice_id=oid if kind == "p" else None, ticket=nonce, via=via[:60],
                orig_name=name, ftype=ftype, media=media, file_rel=rel, size_bytes=size, sha256=h.hexdigest(), **meta).returning(McpFile.id)).scalar_one()
    except IntegrityError:
        dst.unlink(missing_ok=True)
        raise FileError(409, "这个上传地址已经用过了，请让 AI 重新调用 get_upload_url")
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
    return item(conn.execute(select(McpFile.__table__).where(McpFile.id == fid)).mappings().one())


def from_ticket(conn: Connection, t: str, fobj: BinaryIO, media_root: Path | None = None) -> dict:
    """AI 工具用一次性地址上傳。"""
    k = read_ticket(t)
    if k["kind"] == "w":
        from . import work
        return work.from_ticket(conn, k, fobj, media_root)
    return save(conn, k["kind"], k["oid"], k["user_id"], k["name"], fobj, "AI 工具", k["nonce"], media_root)


def delete(conn: Connection, kind: str, oid: int, user_id: int, fid: int, media_root: Path | None = None) -> None:
    """刪掉作答中題目的一個文件（交過的版本裡仍記著它的名字，但看不到了）。"""
    owner(conn, kind, oid, user_id)
    r = conn.execute(select(McpFile.file_rel).where(McpFile.id == fid, _where(kind, oid), McpFile.deleted_at.is_(None))).first()
    if r is None:
        raise FileError(404, "文件不存在")
    _unlink(r.file_rel, media_root)
    conn.execute(update(McpFile).where(McpFile.id == fid).values(deleted_at=att.now(), file_rel=""))


def _unlink(rel: str, media_root: Path | None) -> None:
    base = (media_root or mediagen.MEDIA_ROOT)
    p = (base / rel).resolve() if rel else None
    if p and (uploads.root_dir(base) / SUB).resolve() in p.parents:
        p.unlink(missing_ok=True)


# ---------------- 列表、查看、核對成果 ----------------

def sign(fid: int, exp: int) -> str:
    return _sig(f"mcpfile:{fid}:{exp}")


def item(r) -> dict:
    """一個文件的信息（給網頁和 AI）。"""
    url = None
    if r["ftype"] in uploads.VIEWABLE and r["file_rel"]:
        exp = int(att.now().timestamp()) + LINK_TTL_SEC
        url = f"/api/mcp/file/{r['id']}?exp={exp}&sig={sign(r['id'], exp)}"
    return {"id": r["id"], "name": r["orig_name"], "ftype": r["ftype"], "media": r["media"], "size_bytes": r["size_bytes"],
            "width": r["width"], "height": r["height"], "duration_sec": r["duration_sec"], "via": r["via"], "url": url}


def listing(conn: Connection, kind: str, oid: int, key: str) -> dict | None:
    """作答頁的「交文件」部分；題目不收文件返回 None。"""
    sp = spec(key)
    if not sp:
        return None
    return {"field": sp["field"], "media": list(sp["media"]), "max": sp["max"], "items": [item(r) for r in live(conn, kind, oid)],
            "accept": ",".join("." + t for t, (m, _) in uploads.TYPES.items() if m in sp["media"])}


def brief(conn: Connection, kind: str, oid: int, key: str) -> dict | None:
    """get_task 裡給 AI 看的文件部分。"""
    sp = spec(key)
    if not sp:
        return None
    return {"field": sp["field"], "accept": [MEDIA_NAME[m] for m in sp["media"]], "max": sp["max"], "how": "调用 get_upload_url 拿上传地址；用户也可能已在网页上传",
            "uploaded": [{"id": r["id"], "name": r["orig_name"], "type": r["ftype"]} for r in live(conn, kind, oid)]}


def check_refs(key: str, result: dict, rows: list[dict]) -> list[dict]:
    """交成果時核對文件編號：屬於本題、沒刪、沒重複、至少 1 個。返回這些文件的信息（存進這一版）。"""
    sp = spec(key)
    if not sp:
        return []
    ids, have = result.get(sp["field"]), {r["id"]: r for r in rows}
    if not isinstance(ids, list) or not ids or not all(isinstance(x, int) and not isinstance(x, bool) for x in ids):
        raise FileError(400, f"格式不对：{sp['field']} 要写上传后拿到的文件编号（数字列表）")
    if len(set(ids)) != len(ids) or not set(ids) <= set(have):
        raise FileError(400, f"格式不对：{sp['field']} 里有不存在或重复的文件编号，已上传的是：" + ("、".join(str(i) for i in have) or "（还没有）"))
    return [{"id": i, "name": have[i]["orig_name"], "ftype": have[i]["ftype"], "media": have[i]["media"], "sha256": have[i]["sha256"]} for i in ids]


def file_path(conn: Connection, fid: int, exp: int, sig: str, media_root: Path) -> tuple[Path, str]:
    """校驗簽名並返回（路徑, MIME）。"""
    if not hmac.compare_digest(sign(fid, exp), sig or ""):
        raise FileError(403, "链接无效")
    if exp < att.now().timestamp():
        raise FileError(410, "链接已过期")
    r = conn.execute(select(McpFile.ftype, McpFile.file_rel).where(McpFile.id == fid, McpFile.deleted_at.is_(None))).first()
    if r is None or not r.file_rel or r.ftype not in uploads.VIEWABLE:
        raise FileError(410, "文件已删除")
    p = (media_root / r.file_rel).resolve()
    if (uploads.root_dir(media_root) / SUB).resolve() not in p.parents or not p.is_file():
        raise FileError(404, "文件不存在")
    return p, uploads.VIEWABLE[r.ftype]


# ---------------- 清理 ----------------

def cleanup(conn: Connection, media_root: Path | None = None, days: int = KEEP_DAYS) -> dict:
    """作廢超過 days 天的考試的文件；再刪磁盤上沒有記錄對應的文件（練習、作答、用戶被刪後留下的），只刪一天前的。"""
    t, base = att.now(), media_root or mediagen.MEDIA_ROOT
    att.expire_stale(conn)
    stale = select(TestAttempt.id).where(TestAttempt.status.in_(("expired", "void")), TestAttempt.finished_at < t - timedelta(days=days))
    rows = conn.execute(select(McpFile.id, McpFile.file_rel).where(McpFile.deleted_at.is_(None), McpFile.attempt_id.in_(stale))).all()
    for fid, rel in rows:
        _unlink(rel, base)
        conn.execute(update(McpFile).where(McpFile.id == fid).values(deleted_at=t, file_rel=""))
    keep = set(conn.execute(select(McpFile.file_rel).where(McpFile.file_rel != "")).scalars())
    root, n = uploads.root_dir(base) / SUB, 0
    if root.is_dir():
        for f in root.rglob("*"):
            if f.is_file() and str(f.relative_to(base)) not in keep and f.stat().st_mtime < t.timestamp() - 86400:
                f.unlink(missing_ok=True)
                n += 1
        for d in root.iterdir():
            if d.is_dir() and not any(d.iterdir()):
                shutil.rmtree(d, ignore_errors=True)
    return {"deleted": len(rows), "orphans": n}

