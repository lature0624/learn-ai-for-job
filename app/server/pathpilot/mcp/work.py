# 用途：M19-11 作品題（work_brief，48 小時）的協作長版（2026-12-29）：用戶的 AI 工具經 MCP 讀簡報、逐項傳成品、寫說明和過程記錄，用戶在網頁驗收後自己交卷。
#   AI 交的內容只放在 answers.ai（每次覆蓋，n＝第幾版）和 answers.slots（文件 id → 第幾項成品，0＝過程文件），不直接改用戶的草稿；
#   用戶在作答頁點「用这一版」才填進草稿，所以網頁自動保存和 AI 同時寫不會互相覆蓋。評分仍走原有流程（機器檢查 → AI 預檢 → 評審）。
#   上傳憑證沿用 files.ticket，kind＝w、編號寫成 <答題id>x<第幾項>；用過的隨機碼記在 answers.mcp_used，同一地址只能用一次。
from __future__ import annotations

from typing import BinaryIO

from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from .. import attempts as att
from .. import uploads, zh
from ..models import Question, QuestionTemplate, TestAttempt

QTYPE = "work_brief"
SUBS_MAX = 20
KIND = {"image": "图片（JPG／PNG／WEBP）", "video": "视频（MP4／MOV）"}


def current(conn: Connection, user_id: int) -> dict | None:
    """用戶正在做的 48 小時作品題。"""
    att.expire_stale(conn, user_id)
    r = conn.execute(select(TestAttempt.__table__).where(TestAttempt.user_id == user_id, TestAttempt.status == "active", TestAttempt.qtype == QTYPE)
                     .order_by(TestAttempt.id.desc()).limit(1)).mappings().first()
    return dict(r) if r else None


def _lock(conn: Connection, aid: int, user_id: int) -> tuple[dict, dict]:
    """作答中的作品題；鎖住記錄再讀作答。返回（記錄, 作答）。"""
    a = att.get(conn, aid, user_id)
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "这道题不用这样交")
    att._check_open(conn, a)
    r = conn.execute(select(TestAttempt.answers, TestAttempt.status).where(TestAttempt.id == aid).with_for_update()).one()
    if r.status != "active":
        raise att.TestError(409, "本题已交卷")
    return a, dict(r.answers or {})


def _save(conn: Connection, aid: int, ans: dict) -> None:
    conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(answers=ans))


def task(conn: Connection, a: dict) -> dict:
    """get_task 的內容：簡報、逐項成品、已傳的文件、還缺什麼。"""
    q = conn.execute(select(Question.content, QuestionTemplate.title).join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                     .where(Question.id == a["question_id"])).one()
    c = uploads.brief_content(a["skill_code"], q.content or {})
    ans = a["answers"] or {}
    slots, ai = ans.get("slots") or {}, ans.get("ai") or {}
    return zh.to_hans({
        "task": q.title, "mode": "exam", "type": "48 小时作品", "request": c.get("stem", ""),
        "brief": {k: v for k, v in (c.get("brief") or {}).items() if k in ("brand", "audience", "goal", "must_have", "must_not") and v},
        "deliverables": [{"no": d["no"], "name": d["name"], "spec": d["spec"], "accept": KIND.get(d["media"], d["media"])} for d in uploads.deliverables(conn, a["question_id"])],
        "process_required": list(c.get("process_required") or []),
        "how": "每件成品做好后调用 get_upload_url，deliverable 填第几项（过程文件填 0），再把文件传上去；全部传完调用 submit_result。"
               "需要用户本人动手、拍摄、试用或拿主意的部分，请用户来做，不要编造。用户在网页上验收后自己交卷。",
        "result_format": [{"id": "note", "name": f"制作说明：思路、用了什么工具、AI 和人各做了什么、还有什么不足，{uploads.NOTE_MIN}–{uploads.NOTE_MAX} 字"},
                          {"id": "record", "name": f"过程记录：关键提示词、参数、改了几版、为什么改，不超过 {uploads.RECORD_MAX} 字"},
                          {"id": "links", "name": f"选填，作品链接列表，最多 {uploads.LINKS_MAX} 条"},
                          {"id": "files", "name": "选填，每项成品用哪些文件编号；不写就用每项已上传的全部文件"}],
        "result_example": {"note": "……", "record": "……", "links": [], "files": {"1": [12]}},
        "uploaded": [{"id": r["id"], "name": r["orig_name"], "deliverable": slots.get(str(r["id"])), "width": r["width"], "height": r["height"], "seconds": round(r["duration_sec"] or 0, 1)}
                     for r in uploads._live(conn, a["id"])],
        "versions_submitted": ai.get("n", 0), "time_left_min": max(0, int((a["deadline_at"] - att.now()).total_seconds() // 60))})


def upload_url(conn: Connection, a: dict, name: str, no) -> dict:
    """給 AI 工具一個一次性上傳地址；no＝第幾項成品，0＝過程文件。"""
    from . import files as mf
    from .oauth import resource

    dv = {d["no"]: d for d in uploads.deliverables(conn, a["question_id"])}
    if isinstance(no, bool) or not isinstance(no, int) or (no != 0 and no not in dv):
        raise att.TestError(400, f"请写 deliverable：第几项成品（1 到 {len(dv)}），过程文件写 0")
    left = uploads.MAX_FILES - len(uploads._live(conn, a["id"]))
    if left <= 0:
        raise att.TestError(409, f"这道题最多传 {uploads.MAX_FILES} 个文件，请让用户在网页上删掉不要的再传")
    url = f"{resource()}/upload/{mf.ticket('w', f'{a['id']}x{no}', a['user_id'], name)}"
    media = dv[no]["media"] if no else None
    cap = {m: mb for m, mb in uploads.TYPES.values()}
    return {"url": url, "method": "PUT", "how": f'curl -sS -T "<本地文件路径>" "{url}"', "one_time": True, "expires_in_min": mf.TICKET_MIN,
            "accept": KIND[media] if no else "截图、PDF、TXT、PSD、ZIP、视频", "max_mb": cap[media] if no else max(cap.values()), "files_left": left,
            "then": "全部传完后调用 submit_result 交说明和过程记录"}


def from_ticket(conn: Connection, k: dict, fobj: BinaryIO, media_root=None) -> dict:
    """AI 工具用一次性地址上傳；記下屬於哪一項。"""
    aid, no = k["oid"], k["no"]
    a, ans = _lock(conn, aid, k["user_id"])
    used = list(ans.get("mcp_used") or [])
    if k["nonce"] in used:
        raise att.TestError(409, "这个上传地址已经用过了，请让 AI 重新调用 get_upload_url")
    if no:
        want = {d["no"]: d["media"] for d in uploads.deliverables(conn, a["question_id"])}.get(no)
        head = fobj.read(4096)
        fobj.seek(0)
        got = uploads.TYPES.get(uploads.sniff(head, k["name"]) or "", ("",))[0]
        if got != want:
            raise att.TestError(415, f"第 {no} 项要交{KIND.get(want, '')}")
    it = uploads.save(conn, aid, k["user_id"], "final" if no else "process", k["name"], fobj, media_root)
    _save(conn, aid, {**ans, "mcp_used": [*used, k["nonce"]][-200:], "slots": {**(ans.get("slots") or {}), str(it["id"]): no}})
    return it


def submit_result(conn: Connection, aid: int, user_id: int, result, note: str, via: str) -> str:
    """收 AI 的一版（只查格式）；返回給 AI 的話：第幾版、還缺什麼。不改用戶的草稿。"""
    a, ans = _lock(conn, aid, user_id)
    if not isinstance(result, dict):
        raise att.TestError(400, "成果要是一个 JSON 对象，按 result_format 填写")
    ai = ans.get("ai") or {}
    if ai.get("n", 0) >= SUBS_MAX:
        raise att.TestError(409, f"最多交 {SUBS_MAX} 版，请让用户在网页上用最后一版")
    if not all(isinstance(result.get(k) or "", str) for k in ("note", "record")) or not isinstance(result.get("links") or [], list):
        raise att.TestError(400, "格式不对：note 和 record 要写文字，links 要写列表")
    live = {r["id"]: r for r in uploads._live(conn, aid)}
    dv = uploads.deliverables(conn, a["question_id"])
    pick = result.get("files")
    if pick is None:
        pick = {}
        for fid, no in (ans.get("slots") or {}).items():
            if no and int(fid) in live:
                pick.setdefault(str(no), []).append(int(fid))
        pick = {k: sorted(v)[-4:] for k, v in pick.items()}      # 每項最多 4 個，用最近傳的
    if not isinstance(pick, dict):
        raise att.TestError(400, "格式不对：files 要写成 {\"第几项\": [文件编号]}")
    media = {str(d["no"]): d["media"] for d in dv}
    for no, ids in pick.items():
        if no not in media or not isinstance(ids, list) or len(ids) > 4 or not all(isinstance(i, int) and i in live and live[i]["role"] == "final" and live[i]["media"] == media[no] for i in ids):
            raise att.TestError(400, f"格式不对：files 里第 {str(no)[:10]} 项的文件编号不存在、类型不对或超过 4 个")
    d = uploads.clean_draft({**{k: result.get(k) for k in ("note", "record", "links")}, "deliverables": pick}, len(dv), set(live))
    n = ai.get("n", 0) + 1
    _save(conn, aid, {**ans, "ai": {**d, "n": n, "at": att.now().isoformat(timespec="seconds"), "via": via[:60], "say": str(note or "")[:500]}})
    lack = [f"第 {x['no']} 项「{x['name']}」还没有文件" for x in dv if not d["deliverables"].get(str(x["no"]))]
    if len(d["note"].strip()) < uploads.NOTE_MIN:
        lack.append(f"制作说明不到 {uploads.NOTE_MIN} 字")
    if len(d["record"].strip()) < uploads.NOTE_MIN and not any(r["role"] == "process" for r in live.values()):
        lack.append("没有过程记录或过程文件")
    return zh.to_hans(f"已收到第 {n} 版。" + (f"还缺：{'；'.join(lack)}。补好后可以再交一版。" if lack else "请让用户回到 Transkill 网页验收，满意后由用户自己交卷。"))
