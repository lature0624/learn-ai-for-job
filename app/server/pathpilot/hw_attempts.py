# 用途：M11-6（c）H3 機器判分規格題（qtype=hwfile：3D 建模 STEP、PCB .kicad_pcb）接入題庫與作答流程。日期：2026-12-06。
#       ① 題目：每道題一個模板 HW-<task>-v1（kind=micro、限時 HW_TIME_LIMIT_SEC），content＝{task, family, stem}；
#          seed_questions 冪等建模板＋題目（status=pending，後台審核通過後才下發）。開題受 TEST_HWFILE_OPEN 開關控制（默認關）。
#       ② 規格（尺寸、孔位、線寬）按每次作答的 seed＝HMAC(JWT_SECRET, 作答 id) 生成：題面直接寫出本次規格，seed 本身不存庫、不下發。
#       ③ 上傳：PUT hw-file（multipart，≤5MB，按文件頭校驗 STEP／.kicad_pcb）存 media/hwfile/u<uid>/a<aid>.<ext>（0600），
#          可在交卷前反覆覆蓋；answers.file 記文件名、大小、sha256、時間。
#       ④ 交卷：POST hw-submit（或 finish）→ 狀態佔為 grading 並入隊；判分由獨立 worker 進程執行
#          （`python -m pathpilot.hw_attempts worker`，systemd 服務單獨限內存），因為 KiCad／gmsh 判分 RSS 約 150–200MB，
#          放在 API 進程（MemoryMax 256MB）內會撐爆。前端在 grading 狀態下輪詢。沒有上傳文件就交卷＝直接未通過。
#       ⑤ 判分：hwcheck.cad／hwcheck.pcb 逐項檢查，全部項通過才算通過（score＝通過項／總項，只作展示）；
#          全機與固件題共用文件鎖串行。worker 中斷：grading 超過 RECOVER_SEC 仍未出結果 → 退回作答中（未過截止）或作廢。
#       ⑥ 保存期限（保守口徑，記待提醒）：上傳文件判分後保留 FILE_KEEP_DAYS 天供申訴複核，到期由 worker 每日清理；注銷時刪整個用戶目錄。
from __future__ import annotations

import hashlib
import hmac
import os
import re
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from . import attempts as att
from . import progress
from .config import get_settings
from .hwcheck import cad, pcb
from .models import Question, QuestionTemplate, Skill, TestAttempt

QTYPE = "hwfile"
HW_TIME_LIMIT_SEC = 60 * 60   # 保守口徑：60 分鐘（建模／布線比固件題耗時，PRD 未寫明，記待提醒）
MAX_BYTES = 5 << 20
SUB = "hwfile"
RECOVER_SEC = 30 * 60         # 排隊＋判分超過 30 分鐘仍無結果視為 worker 中斷
FILE_KEEP_DAYS = 90
POLL_SEC = 3.0
_RUN_DIR = Path(__file__).resolve().parents[1] / ".run"
STARTER_BOARD = _RUN_DIR / "hw_starter" / "board.kicad_pcb"

# 題族：cad＝STEP 建模題，pcb＝KiCad 布線題
FAMILIES = {
    "cad": {"mod": cad, "ext": "step", "accept": ".step,.stp", "check": cad.check_step, "label": "STEP 文件"},
    "pcb": {"mod": pcb, "ext": "kicad_pcb", "accept": ".kicad_pcb", "check": pcb.check_pcb, "label": "board.kicad_pcb"},
}
TASKS = {k: ("cad", t.title) for k, t in cad.TASKS.items()} | {k: ("pcb", t.title) for k, t in pcb.TASKS.items()}


def media_root() -> Path:
    """上傳文件根目錄（測試可 monkeypatch）。"""
    from .mediagen import MEDIA_ROOT

    return MEDIA_ROOT


def root_dir() -> Path:
    return media_root() / SUB


def user_dir(user_id: int) -> Path:
    return root_dir() / f"u{int(user_id)}"


# ---------------- 題目種子 ----------------

def template_code(task_key: str, prefix: str = "HW") -> str:
    """規格題模板代碼。"""
    return f"{prefix}-{task_key}-v1"[:48]


def seed_questions(conn: Connection, skill_code: str, actor: str = "system", prefix: str = "HW",
                   tasks: list[str] | None = None) -> list[int]:
    """冪等為每道規格題建模板和 1 道題（pending，待後台審核）；返回題目 id。技能不存在拋 ValueError。"""
    if not conn.execute(select(Skill.code).where(Skill.code == skill_code)).first():
        raise ValueError(f"技能 {skill_code} 不存在")
    ids = []
    for key in tasks or list(TASKS):
        family, title = TASKS[key]
        code = template_code(key, prefix)
        conn.execute(pg_insert(QuestionTemplate).values(
            code=code, skill_code=skill_code, kind="micro", qtype=QTYPE, title=title[:64],
            time_limit_sec=HW_TIME_LIMIT_SEC, variables={}, gen_instructions="（規格題由 hwcheck 定義，不用模型出題）",
            needs_media=False, active=True).on_conflict_do_nothing(index_elements=["code"]))
        qid = conn.execute(select(Question.id).where(Question.template_code == code, Question.combo_key == key)).scalar()
        if qid is None:
            qid = conn.execute(Question.__table__.insert().values(
                template_code=code, skill_code=skill_code, kind="micro", qtype=QTYPE, variables={"task": key},
                combo_key=key, content={"task": key, "family": family, "stem": title},
                status="pending", media_status="none", source="hwcheck", gen_model="").returning(Question.id)).scalar_one()
            from .qbank import audit
            audit(conn, actor, "hw.seed", f"q{qid}", {"task": key, "skill": skill_code})
        ids.append(qid)
    return ids


# ---------------- seed 與題目 ----------------

def attempt_seed(attempt_id: int) -> int:
    """該作答的規格 seed（由密鑰派生，不存庫）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return int(hmac.new(key, f"hw:{attempt_id}".encode(), hashlib.sha256).hexdigest()[:12], 16)


def _task(conn: Connection, qid: int) -> tuple[str, str]:
    """(task, family)；配置錯誤拋 500。"""
    c = conn.execute(select(Question.content).where(Question.id == qid)).scalar_one() or {}
    task = c.get("task") or ""
    if task not in TASKS:
        raise att.TestError(500, "题目配置错误")
    return task, TASKS[task][0]


def view_extra(conn: Connection, attempt: dict) -> dict:
    """作答頁附加字段：本次題面（含本次規格）、題族、可接受擴展名、已上傳文件、是否有初始工程。"""
    task, family = _task(conn, attempt["question_id"])
    fam = FAMILIES[family]
    f = (attempt["answers"] or {}).get("file")
    return {"task": task, "family": family, "statement": fam["mod"].statement(task, attempt_seed(attempt["id"])),
            "accept": fam["accept"], "file_label": fam["label"], "max_bytes": MAX_BYTES,
            "file": {k: f[k] for k in ("name", "size", "at")} if f else None,
            "starter": family == "pcb"}


# ---------------- 初始工程 ----------------

def ensure_starter_board() -> Path:
    """確保緩存的 PCB 初始板存在（需 KiCad；由 worker／CLI 生成，API 進程只讀）。"""
    if not STARTER_BOARD.exists():
        pcb.make_starter_board(STARTER_BOARD)
    return STARTER_BOARD


def starter(conn: Connection, attempt_id: int, user_id: int) -> tuple[str, bytes]:
    """下載本次作答的初始工程 zip（只 PCB 題；作答中或已交卷均可下載）；返回 (文件名, 內容)。"""
    a = att.get(conn, attempt_id, user_id)
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "本题不是规格题")
    task, family = _task(conn, a["question_id"])
    if family != "pcb":
        raise att.TestError(404, "本题没有初始工程")
    if not STARTER_BOARD.exists():
        raise att.TestError(503, "初始工程准备中，请稍后再试")
    return f"pcb-a{a['id']}.zip", pcb.starter_zip(attempt_seed(a["id"]), STARTER_BOARD)


# ---------------- 上傳、交卷 ----------------

def _file_path(user_id: int, attempt_id: int, family: str) -> Path:
    return user_dir(user_id) / f"a{int(attempt_id)}.{FAMILIES[family]['ext']}"


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w.\-（）() ]+", "_", os.path.basename(name or ""))[:80]
    return name or "upload"


def save_file(conn: Connection, attempt_id: int, user_id: int, filename: str, fp: BinaryIO) -> dict:
    """保存（覆蓋）本題上傳文件；校驗大小與文件頭。返回最新作答記錄。"""
    a = att.get(conn, attempt_id, user_id)
    att._check_open(conn, a)
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "本题不是规格题")
    _, family = _task(conn, a["question_id"])
    data = fp.read(MAX_BYTES + 1)
    err = FAMILIES[family]["check"](data)
    if err:
        raise att.TestError(400, err)
    dst = _file_path(user_id, a["id"], family)
    dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = dst.with_name(dst.name + ".part")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, dst)
    meta = {"name": _safe_name(filename), "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "at": att.now().isoformat()}
    conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active")
                 .values(answers=_merge({"file": meta})))
    return att.get(conn, attempt_id, user_id)


def _merge(patch: dict):
    """answers JSONB 合併（answers || patch）。"""
    return func.coalesce(TestAttempt.answers, literal({}, JSONB)).op("||")(literal(patch, JSONB))


def submit(conn: Connection, attempt_id: int, user_id: int) -> dict:
    """交卷：有上傳文件 → 狀態 grading 入隊，由 worker 判分；沒有文件 → 直接記未通過。返回最新作答記錄。"""
    a = att.get(conn, attempt_id, user_id)
    att._check_open(conn, a)
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "本题不是规格题")
    _, family = _task(conn, a["question_id"])
    f = (a["answers"] or {}).get("file")
    if not f or not _file_path(user_id, a["id"], family).exists():
        _write_result(conn, a, {"passed": False, "error": "没有上传文件", "checks": [], "measured": {}})
        return att.get(conn, attempt_id, user_id)
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active")
                     .values(status="grading", answers=_merge({"grading_at": att.now().isoformat()})))
    if not r.rowcount:
        raise att.TestError(409, "本题已交卷")
    return att.get(conn, attempt_id, user_id)


def _write_result(conn: Connection, a: dict, g: dict, from_status: str = "active") -> bool:
    """寫判分結果（逐項對錯＋提示）；全部項通過才算通過。返回是否寫入（狀態已變則 False）。"""
    checks = g.get("checks") or []
    ok_n = sum(1 for x in checks if x["ok"])
    n = len(checks)
    passed = bool(g.get("passed")) and n > 0 and ok_n == n
    score = round(ok_n / n, 4) if n else 0.0
    res = {"passed": passed, "error": (g.get("error") or "")[:300],
           "checks": [{"key": x["key"], "ok": bool(x["ok"]), "msg": (x.get("msg") or "")[:400]} for x in checks],
           "passed_checks": ok_n, "n_checks": n, "score": score, "line": 1.0, "measured": g.get("measured") or {},
           "reason": "全部检查项通过" if passed else (g.get("error") or f"检查项通过 {ok_n}/{n}，需全部通过")}
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == from_status).values(
        status="submitted", finished_at=att.now(), result=res, passed=passed, precision=score, recall=score,
        answers=_merge({"graded_at": att.now().isoformat()})))
    if not r.rowcount:
        return False
    if passed:
        chg = progress.recompute(conn, a["user_id"], a["skill_code"])
        res = {**res, "stage_change": {k: chg[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}}
        conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(result=res))
    return True


# ---------------- worker ----------------

def _grade_file(task: str, family: str, data: bytes, seed: int) -> dict:
    """調用對應判分器（測試可替換）。"""
    return FAMILIES[family]["mod"].grade(task, data, seed)


def grade_one(engine: Engine, attempt_id: int) -> bool:
    """判一條 grading 中的規格題；返回是否寫入結果。判分本身出錯：退回作答中讓用戶重交。"""
    from .fw_attempts import _grade_lock

    with engine.begin() as c:
        row = c.execute(select(TestAttempt.__table__).where(
            TestAttempt.id == attempt_id, TestAttempt.qtype == QTYPE, TestAttempt.status == "grading")).mappings().first()
        if not row:
            return False
        a = dict(row)
        task, family = _task(c, a["question_id"])
    p = _file_path(a["user_id"], a["id"], family)
    try:
        data = p.read_bytes()
    except OSError:
        data = b""
    try:
        if data:
            with _grade_lock():
                g = _grade_file(task, family, data, attempt_seed(a["id"]))
        else:
            g = {"passed": False, "error": "上传文件已丢失，请重新上传", "checks": [], "measured": {}}
    except Exception:
        with engine.begin() as c:
            c.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "grading")
                      .values(status="active"))
        raise
    with engine.begin() as c:
        return _write_result(c, a, g, from_status="grading")


def pending_ids(conn: Connection, limit: int = 10) -> list[int]:
    """排隊中的規格題作答（先交先判）。"""
    return list(conn.execute(select(TestAttempt.id).where(TestAttempt.qtype == QTYPE, TestAttempt.status == "grading")
                             .order_by(TestAttempt.finished_at.nulls_first(), TestAttempt.id).limit(limit)).scalars())


def recover_stuck(conn: Connection, user_id: int | None = None, older_than_sec: int = RECOVER_SEC) -> int:
    """grading 超過 older_than_sec 仍無結果（worker 停了）：退回作答中（未過截止）或作廢；返回條數。"""
    t = att.now()
    cond = [TestAttempt.status == "grading", TestAttempt.qtype == QTYPE]
    if user_id is not None:
        cond.append(TestAttempt.user_id == user_id)
    n = 0
    for r in conn.execute(select(TestAttempt.id, TestAttempt.deadline_at, TestAttempt.answers).where(*cond)).all():
        at = datetime.fromisoformat((r.answers or {}).get("grading_at") or "1970-01-01T00:00:00+00:00")
        if (t - at).total_seconds() <= older_than_sec:
            continue
        late = r.deadline_at + timedelta(seconds=att.GRACE_SEC) < t
        conn.execute(update(TestAttempt).where(TestAttempt.id == r.id, TestAttempt.status == "grading").values(
            **({"status": "expired", "finished_at": t, "passed": False} if late else {"status": "active"})))
        n += 1
    return n


def cleanup_files(conn: Connection, keep_days: int = FILE_KEEP_DAYS) -> int:
    """刪除已結束超過 keep_days 天的作答上傳文件；返回刪除數。作答中／排隊中的不刪。"""
    base = root_dir()
    if not base.is_dir():
        return 0
    cutoff = att.now() - timedelta(days=keep_days)
    n = 0
    for p in base.glob("u*/a*.*"):
        m = re.fullmatch(r"a(\d+)\.(step|kicad_pcb)", p.name)
        if not m:
            continue
        r = conn.execute(select(TestAttempt.status, TestAttempt.finished_at).where(TestAttempt.id == int(m.group(1)))).first()
        if r is None or (r.status in ("submitted", "expired", "void") and r.finished_at and r.finished_at < cutoff):
            p.unlink(missing_ok=True)
            n += 1
    return n


def remove_user_dir(user_id: int) -> bool:
    """注銷：刪 media/hwfile/u<id>/。"""
    base, target = root_dir().resolve(), user_dir(user_id).resolve()
    if base in target.parents and target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
        return True
    return False


def worker(engine: Engine, once: bool = False) -> int:
    """判分循環：每 POLL_SEC 秒取排隊中的作答逐條判分；每天清理一次過期文件。once＝只跑一輪（測試／cron）。"""
    import logging

    log = logging.getLogger("pathpilot.hw_attempts")
    try:
        if pcb.kicad_available():
            ensure_starter_board()
    except Exception:  # noqa: BLE001
        log.exception("生成 PCB 初始板失敗")
    done, last_clean = 0, 0.0
    while True:
        with engine.connect() as c:
            ids = pending_ids(c)
        for aid in ids:
            try:
                done += int(grade_one(engine, aid))
            except Exception:  # noqa: BLE001
                log.exception("規格題判分失敗 attempt=%s", aid)
        if time.monotonic() - last_clean > 86400:
            with engine.begin() as c:
                recover_stuck(c)
                n = cleanup_files(c)
            if n:
                log.info("清理過期規格題文件 %d 個", n)
            last_clean = time.monotonic()
        if once:
            return done
        time.sleep(POLL_SEC)


def main(argv: list[str] | None = None) -> int:
    """CLI：seed --skill <代碼>（建題）｜starter（生成初始板緩存）｜worker [--once]（判分循環）。"""
    import argparse
    import logging

    from .db import get_engine

    p = argparse.ArgumentParser(prog="pathpilot.hw_attempts")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--skill", required=True)
    sub.add_parser("starter")
    w = sub.add_parser("worker")
    w.add_argument("--once", action="store_true")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if a.cmd == "seed":
        with get_engine().begin() as c:
            print("questions:", seed_questions(c, a.skill, actor="cli"))
    elif a.cmd == "starter":
        print(ensure_starter_board())
    else:
        print("graded:", worker(get_engine(), once=a.once))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
