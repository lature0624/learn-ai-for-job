# 用途：M4-3 作品驗證上傳（2026-12-01）。PRD 4.4：作品驗證 48 小時內提交，可分多次完成，自動保存；
#       內容＝完整作品＋過程證據（工程文件、生成記錄、說明）；F-TST-7 可用自己的工具帳號完成，上傳成品和生成記錄截圖。
#       ① 上傳：只在作答中（48 小時窗口內）；成品（final）和過程文件（process）分開；按文件頭識別類型（不信擴展名），
#          大小按類型限制；每題最多 MAX_FILES 個、合計 ≤ MAX_TOTAL_MB；目錄總容量上限 DIR_CAP_MB，超過暫停上傳。
#          文件存 media/uploads/a<答題id>/<隨機碼>.<類型>；不用原文件名落盤；圖片／視頻用 ffprobe 量寬高時長。
#       ② 自動保存：草稿（說明、生成記錄文字、外部鏈接、每項成品對應的文件）存在 answers.draft，前端定時保存。
#       ③ 交卷：機器檢查（每項成品至少 1 個對應類型的文件、有過程證據、有說明）→ 不過＝未通過；過＝待 AI 評分（M4-4）。
#       ④ 查看：簽名鏈接（30 分鐘），只本人可取；圖片、視頻、PDF 頁面內查看，其他類型只列名不提供下載。
#       ⑤ 清理：未交卷（作廢）的答題 7 天後刪上傳文件。
#       ⑥ M4-3c：題內生成（已加水印）可一鍵存為成品（複製為本題的成品上傳）；本題有已完成的題內生成也算過程證據
#          （PRD 4.4 過程證據含「生成記錄」，平台記錄的生成過程最可靠）。
#       ⑦ M10-6（2026-12-04）安全自查第 3 部分：ftyp 只認視頻品牌（HEIC／AVIF／音頻等拒絕）；成品必須 ffprobe 能讀出
#          寬高（只有文件頭、內容是垃圾的拒絕）；像素數 > MAX_PIXELS 拒絕（防解壓炸彈：小文件解碼後佔用大量內存）。
#       ⑧ M11-7（2026-12-07）現場題（qtype=live_task）：成品只收視頻、單個上限 live_task.LIVE_VIDEO_MB；機器檢查改用
#          live_task.machine_check（1 段視頻、時長、讀數）；元數據疑點寫 result.live_flags（只給評審員）。
#       PRD 未寫明的口徑按最保守做法（已記入 PROJECT_STATUS 待確認）：大小和類型白名單、超時未交＝作廢、交卷後不可再改。
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from . import attempts as att
from . import mediagen
from .config import get_settings
from .models import Question, TestAttempt, TestGeneration, TestUpload

SUB = "uploads"
ROLES = ("final", "process")
# 類型 → (媒體大類, 大小上限 MB)；成品只收圖片和視頻
TYPES = {"jpg": ("image", 10), "png": ("image", 10), "webp": ("image", 10),
         "mp4": ("video", 50), "mov": ("video", 50),
         "pdf": ("doc", 10), "txt": ("doc", 1),
         "psd": ("project", 50), "zip": ("project", 50)}
FINAL_MEDIA = ("image", "video")
VIEWABLE = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "mp4": "video/mp4",
            "mov": "video/quicktime", "pdf": "application/pdf"}
MAX_FILES = 20
MAX_TOTAL_MB = 200
DIR_CAP_MB = 4000
LINK_TTL_SEC = 1800
REVIEW_HOURS = 72  # M4-6：作品題人工評審承諾時限（小時）
KEEP_DAYS = 7
NOTE_MAX = 3000
RECORD_MAX = 5000
LINKS_MAX = 5
NOTE_MIN = 20  # 交卷時「說明」最少字數
CHUNK = 1 << 20
# M10-6：單幀像素上限（5000 萬，約 8K×6K）；成品上傳時檢查，所有 ffmpeg 解碼用戶文件時亦以 -max_pixels 兜底
MAX_PIXELS = 50_000_000
# ISO BMFF（ftyp）中屬於圖片或音頻的品牌：不當作視頻收
_FTYP_NOT_VIDEO = (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1", b"avif", b"avis",
                   b"M4A ", b"M4B ", b"M4P ", b"jp2 ", b"crx ")


class UploadError(att.TestError):
    """上傳錯誤；code 對應 HTTP 狀態。"""

    __test__ = False


def sniff(head: bytes, name: str = "") -> str | None:
    """按文件頭識別類型；返回 TYPES 的鍵或 None（不支持）。txt 需為 UTF-8 且擴展名為 .txt／.md。"""
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp":
        if head[8:12] in _FTYP_NOT_VIDEO:
            return None
        return "mov" if head[8:10] == b"qt" else "mp4"
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"8BPS"):
        return "psd"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if name.lower().endswith((".txt", ".md")) and b"\x00" not in head:
        try:
            head.decode("utf-8")
            return "txt"
        except UnicodeDecodeError:
            # 頭部可能截斷在多字節字符中間：去掉最後 3 字節再試
            try:
                head[:-3].decode("utf-8")
                return "txt"
            except UnicodeDecodeError:
                return None
    return None


def root_dir(media_root: Path | None = None) -> Path:
    """上傳根目錄 media/uploads。"""
    return (media_root or mediagen.MEDIA_ROOT) / SUB


def _dir_mb(p: Path) -> float:
    if not p.is_dir():
        return 0.0
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6


def _work_attempt(conn: Connection, attempt_id: int, user_id: int, need_open: bool = True) -> dict:
    a = att.get(conn, attempt_id, user_id)
    if a["kind"] != "work":
        raise UploadError(400, "本题不是作品验证题")
    if need_open:
        att._check_open(conn, a)
    return a


def _locked(conn: Connection, a: dict) -> dict:
    """鎖住記錄重讀作答：網頁存草稿和 AI 經 MCP 交內容可能同時發生（M19-11）。"""
    return {**a, "answers": conn.execute(select(TestAttempt.answers).where(TestAttempt.id == a["id"]).with_for_update()).scalar_one()}


def _live(conn: Connection, attempt_id: int):
    return conn.execute(select(TestUpload.__table__).where(TestUpload.attempt_id == attempt_id,
                                                           TestUpload.deleted_at.is_(None))
                        .order_by(TestUpload.id)).mappings().all()


def probe(path: Path) -> dict:
    """ffprobe 量寬高時長；失敗返回 0。"""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=width,height:format=duration", "-of", "json", str(path)],
                             capture_output=True, timeout=30, check=True).stdout
        j = json.loads(out or b"{}")
        st = (j.get("streams") or [{}])[0]
        dur = float((j.get("format") or {}).get("duration") or 0)
        return {"width": int(st.get("width") or 0), "height": int(st.get("height") or 0),
                "duration_sec": dur if dur < 1e6 else 0}
    except Exception:  # noqa: BLE001 —— 量不出不阻止上傳，機器檢查時按 0 處理
        return {"width": 0, "height": 0, "duration_sec": 0}


def save(conn: Connection, attempt_id: int, user_id: int, role: str, filename: str, fobj: BinaryIO,
         media_root: Path | None = None) -> dict:
    """保存一個上傳文件（流式寫盤、邊寫邊限大小）；返回該文件的列表項。"""
    if role not in ROLES:
        raise UploadError(400, "文件用途只能是成品或过程文件")
    a = _work_attempt(conn, attempt_id, user_id)
    # 用戶級咨詢鎖：防並發上傳繞過數量和總量限制
    conn.execute(select(func.pg_advisory_xact_lock(7_305_000_000_000 + user_id)))
    live = _live(conn, a["id"])
    if len(live) >= MAX_FILES:
        raise UploadError(409, f"每题最多上传 {MAX_FILES} 个文件，请先删除不需要的")
    root = root_dir(media_root)
    if _dir_mb(root) >= DIR_CAP_MB:
        raise UploadError(503, "上传空间暂时已满，请稍后再试")
    used = sum(r["size_bytes"] for r in live)
    head = fobj.read(4096)
    name = Path(filename or "").name[:120]
    ftype = sniff(head, name)
    if ftype is None:
        raise UploadError(415, "不支持的文件类型：请上传 JPG／PNG／WEBP 图片、MP4／MOV 视频、PDF、PSD、ZIP 或 TXT")
    media, cap_mb = TYPES[ftype]
    soft = False
    if a["qtype"] == "live_task":
        from . import live_task
        content = conn.execute(select(Question.content).where(Question.id == a["question_id"])).scalar_one() or {}
        soft = live_task.is_soft(content.get("task"))
    if role == "final" and soft:  # 2026-12-28：上機題交圖片、PDF、視頻都可以，不限一段錄像
        if ftype not in VIEWABLE:
            raise UploadError(415, "成品请交图片、PDF 或视频；工程文件请放到「工程文件」")
        if media == "video":
            cap_mb = live_task.LIVE_VIDEO_MB
    elif role == "final" and media not in FINAL_MEDIA:
        raise UploadError(415, "成品只能是图片或视频；工程文件和文档请作为过程文件上传")
    if a["qtype"] == "live_task" and role == "final" and not soft:  # M11-7：實物現場題成品只收 1 段視頻
        if media != "video":
            raise UploadError(415, "现场题的成品只能是视频；读数照片请作为过程文件上传")
        if any(r["role"] == "final" for r in live):
            raise UploadError(409, "现场题只能交 1 段视频，请先删除已上传的视频再重新上传")
        cap_mb = live_task.LIVE_VIDEO_MB
    limit = min(cap_mb * 1_000_000, MAX_TOTAL_MB * 1_000_000 - used)
    d = root / f"a{a['id']}"
    d.mkdir(parents=True, exist_ok=True)
    rel = f"{SUB}/a{a['id']}/{secrets.token_hex(12)}.{ftype}"
    dst = (media_root or mediagen.MEDIA_ROOT) / rel
    h = hashlib.sha256()
    size = 0
    try:
        with open(dst, "wb") as out:
            chunk = head
            while chunk:
                size += len(chunk)
                if size > limit:
                    if size > cap_mb * 1_000_000:
                        raise UploadError(413, f"{ftype.upper()} 文件不能超过 {cap_mb}MB")
                    raise UploadError(413, f"每题上传合计不能超过 {MAX_TOTAL_MB}MB")
                h.update(chunk)
                out.write(chunk)
                chunk = fobj.read(CHUNK)
        if size == 0:
            raise UploadError(400, "文件是空的")
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
    meta = probe(dst) if media in FINAL_MEDIA else {"width": 0, "height": 0, "duration_sec": 0}
    if role == "final" and media in FINAL_MEDIA:
        bad = None
        if meta["width"] <= 0 or meta["height"] <= 0:
            bad = UploadError(415, "无法识别该文件，可能已损坏或不是有效的图片／视频，请重新导出后上传")
        elif meta["width"] * meta["height"] > MAX_PIXELS:
            bad = UploadError(413, f"画面尺寸过大（{meta['width']}×{meta['height']}），请缩小到 5000 万像素以内再上传")
        if bad is not None:
            dst.unlink(missing_ok=True)
            raise bad
    uid = conn.execute(TestUpload.__table__.insert().values(
        attempt_id=a["id"], user_id=user_id, role=role, orig_name=name, ftype=ftype, media=media, file_rel=rel,
        size_bytes=size, sha256=h.hexdigest(), **meta).returning(TestUpload.id)).scalar_one()
    row = conn.execute(select(TestUpload.__table__).where(TestUpload.id == uid)).mappings().one()
    return _item(row)


def gen_name(gid: int, ext: str) -> str:
    """題內生成存為成品時的文件名（也用來防止重複存）。"""
    return f"题内生成-{gid}.{ext}"


def from_generation(conn: Connection, attempt_id: int, user_id: int, gid: int, media_root: Path | None = None) -> dict:
    """把本題一個已完成的題內生成（加水印後文件）複製為成品上傳；同一生成只能存一次。返回該文件的列表項。"""
    a = _work_attempt(conn, attempt_id, user_id)
    g = conn.execute(select(TestGeneration.status, TestGeneration.file_rel).where(
        TestGeneration.id == gid, TestGeneration.attempt_id == a["id"], TestGeneration.user_id == user_id)).first()
    if g is None:
        raise UploadError(404, "生成记录不存在")
    if g.status != "done" or not g.file_rel:
        raise UploadError(409, "这条生成还没完成或已清理")
    src = (media_root or mediagen.MEDIA_ROOT) / g.file_rel
    if not src.is_file():
        raise UploadError(410, "生成文件已清理")
    name = gen_name(gid, src.suffix.lstrip(".").lower() or "jpg")
    if any(r["orig_name"] == name for r in _live(conn, a["id"])):
        raise UploadError(409, "这条生成已经存为成品")
    with open(src, "rb") as f:
        return save(conn, a["id"], user_id, "final", name, f, media_root)


def delete(conn: Connection, attempt_id: int, user_id: int, upload_id: int, media_root: Path | None = None) -> None:
    """刪除自己作答中題目的一個上傳文件（交卷後不可刪）；同時從草稿的成品對應中移除。"""
    a = _locked(conn, _work_attempt(conn, attempt_id, user_id))
    r = conn.execute(select(TestUpload.file_rel).where(TestUpload.id == upload_id, TestUpload.attempt_id == a["id"],
                                                       TestUpload.deleted_at.is_(None))).first()
    if r is None:
        raise UploadError(404, "文件不存在")
    _unlink(r.file_rel, media_root)
    conn.execute(update(TestUpload).where(TestUpload.id == upload_id).values(deleted_at=att.now(), file_rel=""))
    draft = dict((a["answers"] or {}).get("draft") or {})
    if draft.get("deliverables"):
        draft["deliverables"] = {k: [x for x in v if x != upload_id] for k, v in draft["deliverables"].items()}
        conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"])
                     .values(answers={**(a["answers"] or {}), "draft": draft}))


def _unlink(rel: str, media_root: Path | None) -> None:
    if not rel:
        return
    base = root_dir(media_root).resolve()
    p = ((media_root or mediagen.MEDIA_ROOT) / rel).resolve()
    if base in p.parents:
        p.unlink(missing_ok=True)


# ---------------- 草稿（自動保存） ----------------

# M19-11（2026-12-29）：純軟件的作品題不再要操作錄像，改交截圖（12-28 用戶同意：只有必須動手的題保留拍攝）
NO_VIDEO = {
    "D1-5": "2–4 張：一次正常使用、一次刁難輸入、一次出錯或轉人工，看得清輸入和結果",
    "E1-5": "2–4 張：故障出現、查出原因、修好後驗證，看得清命令和輸出",
    "F1-5": "1–4 張：從原始數據重跑一次，看得到步驟和報告裡的一個關鍵數字",
    "G1-5": "2–4 張：主要流程從第一屏到最後一屏按次序拼好，加一張出錯的情況；原型有鏈接的，寫在作品鏈接裡",
}


def brief_content(skill_code: str, content: dict) -> dict:
    """作品題的實際要求：軟件類的「操作錄像」換成「運行截圖」（只在讀取時換，不改題庫；成品項數和次序不變）。"""
    dv = content.get("deliverables") or []
    if skill_code not in NO_VIDEO or not any(d.get("name") == "操作錄像" for d in dv):
        return content
    return {**content, "stem": str(content.get("stem") or "").replace("操作錄像", "運行截圖"),
            "deliverables": [{"name": "運行截圖", "media": "image", "spec": NO_VIDEO[skill_code]} if d.get("name") == "操作錄像" else d for d in dv]}


def deliverables(conn: Connection, question_id: int) -> list[dict]:
    """題目要求的成品清單 [{no, name, media, spec}]（no 從 1 起）。"""
    r = conn.execute(select(Question.content, Question.skill_code).where(Question.id == question_id)).one()
    c = brief_content(r.skill_code, r.content or {})
    return [{"no": i, "name": d.get("name", ""), "media": d.get("media", "image"), "spec": d.get("spec", "")}
            for i, d in enumerate(c.get("deliverables") or [], 1)]


def clean_draft(draft: dict, n_deliv: int, live_ids: set[int]) -> dict:
    """校驗並整理草稿：說明、生成記錄文字、外部鏈接（http/https，≤5 條）、每項成品對應的已上傳文件 id。"""
    if not isinstance(draft, dict):
        raise UploadError(400, "草稿格式错误")
    note = str(draft.get("note") or "")
    record = str(draft.get("record") or "")
    if len(note) > NOTE_MAX:
        raise UploadError(400, f"说明不能超过 {NOTE_MAX} 字")
    if len(record) > RECORD_MAX:
        raise UploadError(400, f"生成记录不能超过 {RECORD_MAX} 字")
    links = [str(x).strip() for x in (draft.get("links") or []) if str(x).strip()]
    if len(links) > LINKS_MAX or any(len(x) > 300 or not x.startswith(("http://", "https://")) for x in links):
        raise UploadError(400, f"外部链接最多 {LINKS_MAX} 条，需以 http:// 或 https:// 开头")
    dv: dict[str, list[int]] = {}
    for k, v in (draft.get("deliverables") or {}).items():
        if not (str(k).isdigit() and 1 <= int(k) <= n_deliv) or not isinstance(v, list):
            raise UploadError(400, "成品对应格式错误")
        ids = [int(x) for x in v if isinstance(x, int) and x in live_ids]
        if ids:
            dv[str(int(k))] = ids[:4]
    n = draft.get("ai_n")
    return {"note": note, "record": record, "links": links, "deliverables": dv, **({"ai_n": n} if isinstance(n, int) and n > 0 else {})}  # ai_n＝用戶用了 AI 交的第幾版


def save_draft(conn: Connection, attempt_id: int, user_id: int, draft: dict) -> dict:
    """自動保存草稿（覆蓋），記錄保存時間；返回整理後的草稿。"""
    a = _locked(conn, _work_attempt(conn, attempt_id, user_id))
    live = {r["id"] for r in _live(conn, a["id"])}
    d = clean_draft(draft, len(deliverables(conn, a["question_id"])), live)
    d["saved_at"] = att.now().isoformat()
    conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active")
                 .values(answers={**(a["answers"] or {}), "draft": d}))
    return d


# ---------------- 機器檢查與交卷 ----------------

def machine_check(conn: Connection, a: dict) -> dict:
    """作品題機器檢查：每項成品至少對應 1 個類型相符的成品文件；有過程證據（過程文件或生成記錄文字）；說明 ≥ NOTE_MIN 字。"""
    if a["qtype"] == "live_task":  # M11-7 現場題另有口徑
        from . import live_task
        return live_task.machine_check(conn, a, [dict(r) for r in _live(conn, a["id"])], mediagen.MEDIA_ROOT)
    live = {r["id"]: r for r in _live(conn, a["id"])}
    draft = (a["answers"] or {}).get("draft") or {}
    mapping = draft.get("deliverables") or {}
    checks = []
    for d in deliverables(conn, a["question_id"]):
        ids = [i for i in mapping.get(str(d["no"]), []) if i in live and live[i]["role"] == "final"
               and live[i]["media"] == d["media"]]
        kind = "图片" if d["media"] == "image" else "视频"
        checks.append({"name": f"成品 {d['no']}「{d['name']}」已上传{kind}", "ok": bool(ids)})
    has_gen = conn.execute(select(func.count()).select_from(TestGeneration).where(
        TestGeneration.attempt_id == a["id"], TestGeneration.status == "done")).scalar_one() > 0
    has_proc = (any(r["role"] == "process" for r in live.values()) or has_gen
                or len((draft.get("record") or "").strip()) >= NOTE_MIN)
    checks.append({"name": "提交了过程证据（过程文件、生成记录或题内生成）", "ok": has_proc})
    checks.append({"name": f"写了制作说明（不少于 {NOTE_MIN} 字）", "ok": len((draft.get("note") or "").strip()) >= NOTE_MIN})
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


def submit(conn: Connection, attempt_id: int, user_id: int) -> dict:
    """作品題交卷（交後不可再改）：機器檢查不過＝未通過；通過＝AI 預檢＋等待人工評審（M4-6）。返回最新記錄。"""
    a = _work_attempt(conn, attempt_id, user_id)
    mc = machine_check(conn, a)
    files = [r["id"] for r in _live(conn, a["id"])]
    if mc["ok"]:  # M4-6：通過機器檢查→AI 預檢（只給評審員）＋等待人工評審（72 小時內出結果）
        res = {"passed": None, "pending_ai": True, "pending_review": True, "machine_check": mc["checks"], "files": files,
               "reason": f"已交卷，等待评审（预计 {REVIEW_HOURS} 小时内出结果）",
               "review_due_at": (att.now() + timedelta(hours=REVIEW_HOURS)).isoformat()}
        passed = None
    else:
        res = {"passed": False, "pending_ai": False, "machine_check": mc["checks"], "files": files,
               "reason": "未通过机器检查：" + "、".join(c["name"] for c in mc["checks"] if not c["ok"])}
        passed = False
    if mc.get("flags"):  # M11-7：現場題元數據疑點，只給評審員
        res["live_flags"] = mc["flags"]
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active")
                     .values(status="submitted", finished_at=att.now(), result=res, passed=passed))
    if not r.rowcount:
        raise UploadError(409, "本题已交卷")
    if passed is None:  # M6-3：可派評審員足夠時派給 3 位同行，否則仍由管理員評審
        from . import dispatch
        dispatch.try_dispatch(conn, a["id"])
    return att.get(conn, a["id"], user_id)


# ---------------- 列表與查看 ----------------

def sign(upload_id: int, exp: int) -> str:
    """上傳文件查看鏈接簽名（HMAC）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(key, f"upload:{upload_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def file_url(upload_id: int) -> str:
    """短時簽名查看鏈接。"""
    exp = int(att.now().timestamp()) + LINK_TTL_SEC
    return f"/api/test/upload/{upload_id}/file?exp={exp}&sig={sign(upload_id, exp)}"


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _item(r) -> dict:
    return {"id": r["id"], "role": r["role"], "name": r["orig_name"], "ftype": r["ftype"], "media": r["media"],
            "size_bytes": r["size_bytes"], "width": r["width"], "height": r["height"],
            "duration_sec": r["duration_sec"], "created_at": _iso(r["created_at"]),
            "url": file_url(r["id"]) if r["ftype"] in VIEWABLE and r["file_rel"] else None}


def listing(conn: Connection, a: dict) -> dict:
    """作品題的上傳文件、草稿、成品清單和限制（下發給本人）。"""
    live = _live(conn, a["id"])
    return {"open": a["status"] == "active", "items": [_item(r) for r in live], "draft_ai": (a["answers"] or {}).get("ai"),
            "draft": (a["answers"] or {}).get("draft") or {}, "deliverables": deliverables(conn, a["question_id"]),
            "limits": {"max_files": MAX_FILES, "max_total_mb": MAX_TOTAL_MB, "used_bytes": sum(r["size_bytes"] for r in live),
                       "types": {k: {"media": m, "max_mb": mb} for k, (m, mb) in TYPES.items()},
                       "note_min": NOTE_MIN, "links_max": LINKS_MAX}}


def file_path(conn: Connection, upload_id: int, exp: int, sig: str, media_root: Path) -> tuple[Path, str]:
    """校驗簽名並返回 (文件路徑, MIME)；只有可頁面內查看的類型提供。"""
    if not hmac.compare_digest(sign(upload_id, exp), sig or ""):
        raise UploadError(403, "链接无效")
    if exp < att.now().timestamp():
        raise UploadError(410, "链接已过期")
    r = conn.execute(select(TestUpload.ftype, TestUpload.file_rel, TestUpload.deleted_at)
                     .where(TestUpload.id == upload_id)).first()
    if r is None or r.deleted_at is not None or not r.file_rel:
        raise UploadError(410, "文件已删除")
    if r.ftype not in VIEWABLE:
        raise UploadError(415, "该类型文件不提供在线查看")
    p = (media_root / r.file_rel).resolve()
    if root_dir(media_root).resolve() not in p.parents or not p.is_file():
        raise UploadError(404, "文件不存在")
    return p, VIEWABLE[r.ftype]


# ---------------- 清理 ----------------

def cleanup(conn: Connection, media_root: Path | None = None, days: int = KEEP_DAYS) -> dict:
    """刪除未交卷（作廢）答題中、結束超過 days 天的上傳文件；返回刪除數。"""
    t = att.now()
    att.expire_stale(conn)
    stale = select(TestAttempt.id).where(TestAttempt.status == "expired", TestAttempt.finished_at < t - timedelta(days=days))
    rows = conn.execute(select(TestUpload.id, TestUpload.file_rel, TestUpload.attempt_id).where(
        TestUpload.deleted_at.is_(None), TestUpload.attempt_id.in_(stale))).all()
    for uid, rel, aid in rows:
        _unlink(rel, media_root)
        conn.execute(update(TestUpload).where(TestUpload.id == uid).values(deleted_at=t, file_rel=""))
    for aid in {r.attempt_id for r in rows}:
        d = root_dir(media_root) / f"a{aid}"
        if d.is_dir() and not any(d.iterdir()):
            shutil.rmtree(d, ignore_errors=True)
    return {"deleted": len(rows)}
