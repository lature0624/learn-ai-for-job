# 用途：M11-5（b）固件題（qtype=firmware）接入題庫與作答流程。日期：2026-12-06。
#       ① 題目：每道固件題一個模板 FW-<task>-v1（kind=micro、限時 FW_TIME_LIMIT_SEC），題目 content＝{task, stem, starter}；
#          seed_questions 冪等建模板＋題目（status=pending，後台審核通過後才下發）。技能代碼由調用方給（路線 C 技能未建，
#          見 PROJECT_STATUS 待提醒）。開題受 TEST_FIRMWARE_OPEN 開關控制（默認關）。
#       ② 隱藏輸入：seed＝HMAC(JWT_SECRET, 作答 id)，不存庫、不下發；每次作答不同，重測換新輸入。
#       ③ 試運行：固定公開樣例 1 組（與隱藏輸入無關），每次作答最多 SAMPLE_MAX 次；返回編譯錯誤、對錯和前 40 行串口輸出。
#       ④ 交卷：提交代碼 → 編譯＋隱藏輸入 N_CASES 組；得分＝通過組數／總組數，通過線＝baseline.pass_line（原線 1.0＝全部通過）。
#          只能交 1 次；提前交卷（finish）用最後保存的草稿判分，沒有草稿＝未通過。超時作廢沿用 attempts.expire_stale。
#       ⑤ 判分（g++ 編譯＋運行）在數據庫事務外執行；全機用文件鎖串行，避免同時多個編譯佔內存（本機內存緊）。
from __future__ import annotations

import fcntl
import hashlib
import hmac
import time
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from sqlalchemy import Integer, cast, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from . import attempts as att
from . import progress
from .config import get_settings
from .fwsim import tasks as fwt
from .fwsim.sandbox import MAX_SRC
from .models import Question, QuestionTemplate, Skill, TestAttempt

QTYPE = "firmware"
FW_TIME_LIMIT_SEC = 30 * 60  # 保守口徑：30 分鐘（可用 AI，PRD 未寫明，記待提醒）
SAMPLE_MAX = 20
CODE_MAX = MAX_SRC
# API 服務 PrivateTmp=true，與 cron 的 /tmp 不同，鎖文件放項目目錄，兩邊共用
LOCK_PATH = Path(__file__).resolve().parents[1] / ".run" / "fwsim.lock"
LOCK_WAIT_SEC = 60
STARTER = "void setup() {\n  Serial.begin(115200);\n}\n\nvoid loop() {\n}\n"


# ---------------- 題目種子 ----------------

def template_code(task_key: str, prefix: str = "FW") -> str:
    """固件題模板代碼。"""
    return f"{prefix}-{task_key}-v1"[:48]


def seed_questions(conn: Connection, skill_code: str, actor: str = "system", prefix: str = "FW") -> list[int]:
    """冪等為每道固件題建模板和 1 道題（pending，待後台審核）；返回題目 id。技能不存在拋 ValueError。"""
    if not conn.execute(select(Skill.code).where(Skill.code == skill_code)).first():
        raise ValueError(f"技能 {skill_code} 不存在")
    ids = []
    for key, task in fwt.TASKS.items():
        code = template_code(key, prefix)
        conn.execute(pg_insert(QuestionTemplate).values(
            code=code, skill_code=skill_code, kind="micro", qtype=QTYPE, title=task.title[:64],
            time_limit_sec=FW_TIME_LIMIT_SEC, variables={}, gen_instructions="（固件題由 fwsim 定義，不用模型出題）",
            needs_media=False, active=True).on_conflict_do_nothing(index_elements=["code"]))
        qid = conn.execute(select(Question.id).where(Question.template_code == code, Question.combo_key == key)).scalar()
        if qid is None:
            qid = conn.execute(Question.__table__.insert().values(
                template_code=code, skill_code=skill_code, kind="micro", qtype=QTYPE, variables={"task": key},
                combo_key=key, content={"task": key, "stem": task.statement, "starter": STARTER},
                status="pending", media_status="none", source="fwsim", gen_model="").returning(Question.id)).scalar_one()
            from .qbank import audit
            audit(conn, actor, "fw.seed", f"q{qid}", {"task": key, "skill": skill_code})
        ids.append(qid)
    return ids


# ---------------- 下發視圖 ----------------

def view_extra(conn: Connection, attempt: dict) -> dict:
    """作答頁附加字段：題目說明（Markdown）、起始代碼、當前草稿、試運行剩餘次數、上次試運行結果。"""
    c = conn.execute(select(Question.content).where(Question.id == attempt["question_id"])).scalar_one() or {}
    a = attempt["answers"] or {}
    out = {"statement": c.get("stem", ""), "starter": c.get("starter") or STARTER,
           "code": (a.get("final") or {}).get("code") or a.get("draft") or "",
           "samples_left": max(0, SAMPLE_MAX - int(a.get("samples", 0))), "code_max": CODE_MAX,
           "n_cases": fwt.N_CASES, "last_sample": a.get("last_sample")}
    return out


# ---------------- 鎖與 seed ----------------

def attempt_seed(attempt_id: int) -> int:
    """該作答的隱藏輸入 seed（由密鑰派生，不存庫）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return int(hmac.new(key, f"fw:{attempt_id}".encode(), hashlib.sha256).hexdigest()[:12], 16)


@contextmanager
def _grade_lock():
    """全機串行判分；等待超過 LOCK_WAIT_SEC 拋 503。"""
    LOCK_PATH.parent.mkdir(exist_ok=True)
    LOCK_PATH.touch(exist_ok=True)
    with open(LOCK_PATH, "r+") as f:
        t0 = time.monotonic()
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() - t0 > LOCK_WAIT_SEC:
                    raise att.TestError(503, "判分繁忙，请稍后再试")
                time.sleep(0.2)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _load_open(engine: Engine, attempt_id: int, user_id: int) -> tuple[dict, str]:
    """讀作答中的固件題（含超時處理）；返回 (作答記錄, 題目 task)。"""
    with engine.begin() as c:
        a = att.get(c, attempt_id, user_id)
        att._check_open(c, a)
        if a["qtype"] != QTYPE:
            raise att.TestError(400, "本题不是固件题")
        task = (conn_content(c, a["question_id"]).get("task") or "")
    if task not in fwt.TASKS:
        raise att.TestError(500, "题目配置错误")
    return a, task


def conn_content(conn: Connection, qid: int) -> dict:
    """題目 content。"""
    return conn.execute(select(Question.content).where(Question.id == qid)).scalar_one() or {}


def _check_code(code: str) -> str:
    code = code or ""
    if not code.strip():
        raise att.TestError(400, "代码为空")
    if len(code.encode("utf-8")) > CODE_MAX:
        raise att.TestError(400, "代码过长（上限 20KB）")
    return code


def _merge(patch: dict):
    """answers JSONB 合併（answers || patch）。"""
    return func.coalesce(TestAttempt.answers, literal({}, JSONB)).op("||")(literal(patch, JSONB))


def _samples_used():
    return func.coalesce(cast(TestAttempt.answers["samples"].astext, Integer), 0)


# ---------------- 草稿、試運行、交卷 ----------------

def save_draft(conn: Connection, attempt_id: int, user_id: int, code: str) -> dict:
    """保存代碼草稿（提前交卷時用）。"""
    a = att.get(conn, attempt_id, user_id)
    att._check_open(conn, a)
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "本题不是固件题")
    if len((code or "").encode("utf-8")) > CODE_MAX:
        raise att.TestError(400, "代码过长（上限 20KB）")
    conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active")
                 .values(answers={**(a["answers"] or {}), "draft": code}))
    return att.get(conn, attempt_id, user_id)


def run_sample(engine: Engine, attempt_id: int, user_id: int, code: str) -> dict:
    """試運行公開樣例（每次作答最多 SAMPLE_MAX 次，同時保存草稿）；返回 {sample, samples_left}。"""
    code = _check_code(code)
    a, task = _load_open(engine, attempt_id, user_id)
    used = int((a["answers"] or {}).get("samples", 0))
    if used >= SAMPLE_MAX:
        raise att.TestError(429, f"试运行次数已用完（每题 {SAMPLE_MAX} 次）")
    # 先佔用次數再判分（防並發繞過上限）
    with engine.begin() as c:
        r = c.execute(update(TestAttempt).where(
            TestAttempt.id == a["id"], TestAttempt.status == "active", _samples_used() == used)
            .values(answers=_merge({"samples": used + 1, "draft": code})))
        if not r.rowcount:
            raise att.TestError(409, "上一次试运行还没结束，请稍候")
    with _grade_lock():
        res = fwt.sample(task, code)
    with engine.begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == a["id"])
                  .values(answers=_merge({"last_sample": {k: res[k] for k in ("compiled", "ok")}})))
    return {"sample": res, "samples_left": max(0, SAMPLE_MAX - used - 1)}


def submit(engine: Engine, attempt_id: int, user_id: int, code: str | None) -> dict:
    """交卷判分：code 為 None 時用草稿；返回最新作答記錄。截止＋寬限前到達即受理（判分耗時不算超時）。"""
    a, task = _load_open(engine, attempt_id, user_id)
    if code is None:
        code = (a["answers"] or {}).get("draft") or ""
    if code.strip():
        code = _check_code(code)
    # 先把狀態佔為 grading 防重複交卷；grading 不會被 expire_stale 作廢（判分耗時不算超時）
    with engine.begin() as c:
        r = c.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active")
                      .values(status="grading", answers=_merge({"grading_at": att.now().isoformat()})))
        if not r.rowcount:
            raise att.TestError(409, "本题已交卷")
    try:
        if code.strip():
            with _grade_lock():
                g = fwt.grade(task, code, attempt_seed(a["id"]))
        else:
            g = {"passed": False, "compiled": False, "error": "没有提交代码", "cases": []}
    except Exception:
        with engine.begin() as c:  # 判分本身出錯：退回作答中，讓用戶重交
            c.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "grading")
                      .values(status="active"))
        raise
    return _finish(engine, a, code, g)


def _finish(engine: Engine, a: dict, code: str, g: dict) -> dict:
    from . import baseline  # 延遲導入：baseline→grading→attempts

    n = len(g["cases"]) or fwt.N_CASES
    ok_n = sum(1 for x in g["cases"] if x["ok"])
    score = round(ok_n / n, 4) if g["compiled"] else 0.0
    with engine.begin() as c:
        qb = c.execute(select(Question.ai_baseline).where(Question.id == a["question_id"])).scalar_one_or_none()
        line = baseline.pass_line(QTYPE, qb)
        passed = bool(g["compiled"]) and score >= line
        # 逐組結果只給對錯和提示（提示含期望與實際輸出，不含隱藏輸入本身）
        res = {"passed": passed, "compiled": bool(g["compiled"]), "compile_error": g.get("error", "")[:1500],
               "cases": [{"no": i + 1, "ok": x["ok"], "msg": x["msg"][:300]} for i, x in enumerate(g["cases"])],
               "passed_cases": ok_n, "n_cases": n, "score": score, "line": line,
               "reason": "全部隐藏测试组通过" if passed else
               ("编译未通过" if not g["compiled"] else f"隐藏测试组通过 {ok_n}/{n}，需全部通过")}
        answers = {k: v for k, v in (a["answers"] or {}).items() if k != "draft"} | {"final": {"code": code}}
        r = c.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "grading").values(
            status="submitted", finished_at=att.now(), answers=answers, result=res, passed=passed,
            precision=score, recall=score))
        if not r.rowcount:
            raise att.TestError(409, "本题已交卷")
        if passed:
            chg = progress.recompute(c, a["user_id"], a["skill_code"])
            res = {**res, "stage_change": {k: chg[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}}
            c.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(result=res))
        return att.get(c, a["id"], a["user_id"])


def recover_stuck(conn: Connection, user_id: int | None = None, older_than_sec: int = 300) -> int:
    """判分中途進程退出留下的 grading 記錄（超過 older_than_sec）：退回 active（未過截止）或作廢；返回條數。"""
    from datetime import datetime

    t = att.now()
    cond = [TestAttempt.status == "grading", TestAttempt.qtype == QTYPE]  # 規格題由 hw_attempts 按更長時限恢復
    if user_id is not None:
        cond.append(TestAttempt.user_id == user_id)
    rows = [r for r in conn.execute(select(TestAttempt.id, TestAttempt.deadline_at, TestAttempt.answers).where(*cond)).all()
            if (t - datetime.fromisoformat((r.answers or {}).get("grading_at") or "1970-01-01T00:00:00+00:00")).total_seconds()
            > older_than_sec]
    for r in rows:
        late = r.deadline_at + timedelta(seconds=att.GRACE_SEC) < t
        conn.execute(update(TestAttempt).where(TestAttempt.id == r.id, TestAttempt.status == "grading").values(
            **({"status": "expired", "finished_at": t, "passed": False} if late else {"status": "active"})))
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    """CLI：python -m pathpilot.fw_attempts seed --skill <技能代碼>（建固件題模板和待審題目）。"""
    import argparse

    from .db import get_engine

    p = argparse.ArgumentParser(prog="pathpilot.fw_attempts")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--skill", required=True)
    a = p.parse_args(argv)
    with get_engine().begin() as c:
        print("questions:", seed_questions(c, a.skill, actor="cli"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
