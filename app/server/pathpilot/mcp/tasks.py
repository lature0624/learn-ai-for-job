# 用途：M19 協作題流程（qtype=mcp_task，2026-12-20）：開題 → 人問需求 → AI 經 MCP（或網頁粘貼）交成果 → 人驗收並交卷 → 程序判分。
#   作答存 test_attempts.answers＝{asked:[問題], subs:[{at, via, result, note}], final:{review, decision}}；題目按作答 id 派生，不存庫。
#   練習（mcp/practice.py）共用本文件的提問、交成果、判分函數，只是存在另一張表。
#   成果只查格式，不提前說對錯；最多交 SUBS_MAX 版，以最後一版為準。判分由平台程序完成，不看用戶用了哪個模型。
from __future__ import annotations

import json
import random
from functools import lru_cache

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from .. import attempts as att
from .. import progress
from ..models import Question, QuestionTemplate, TestAttempt
from .bank import PICK, TASKS

QTYPE = "mcp_task"
SUBS_MAX = 5
RESULT_MAX = 60_000     # 成果 JSON 最長字符數
NOTE_MAX = 500


@lru_cache(maxsize=256)
def build(key: str, aid: int) -> tuple[dict, dict]:
    """按作答派生題目（同一作答每次相同）。返回值只讀，不要改。"""
    from ..live_task import attempt_seed

    return TASKS[key]["build"](random.Random(attempt_seed(aid)))


def _key(conn: Connection, a: dict) -> str:
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "本题不是协作题")
    return conn.execute(select(Question.content["task"].as_string()).where(Question.id == a["question_id"])).scalar_one()


def _open(conn: Connection, aid: int, user_id: int) -> tuple[dict, str, dict]:
    """作答中的題；鎖住記錄再讀作答，避免網頁和 AI 同時寫互相覆蓋。"""
    a = att.get(conn, aid, user_id)
    att._check_open(conn, a)
    key = _key(conn, a)
    r = conn.execute(select(TestAttempt.answers, TestAttempt.status).where(TestAttempt.id == aid).with_for_update()).one()
    if r.status != "active":
        raise att.TestError(409, "本题已交卷")
    return a, key, dict(r.answers or {})


def _save(conn: Connection, aid: int, ans: dict) -> None:
    conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(answers=ans))


def public(key: str, pub: dict, truth: dict, ans: dict, up: dict | None = None) -> dict:
    """作答頁內容：老闆的話、可問的問題和已得到的答覆、材料、交付格式；交過成果後才下發驗收部分。up＝交文件部分（M19-8，題目收文件時）。"""
    subs = ans.get("subs") or []
    out = {"task": key, "pick": PICK, "subs_max": SUBS_MAX, "uploads": up, **{k: pub[k] for k in ("title", "who", "brief", "ask", "fields", "example")},
           "asked": replies(pub, truth, ans.get("asked") or []), "files": pub["files"] if ans.get("asked") else {}, "n_subs": len(subs), "last": subs[-1] if subs else None, "final": ans.get("final")}
    if subs:
        out |= {"review": pub["review"], "decide": pub["decide"]}
    return out


def add_ask(pub: dict, ans: dict, ids: list) -> dict:
    """檢查並記下提問；返回新的作答。"""
    if ans.get("asked"):
        raise att.TestError(409, "已经问过了")
    if len(set(ids)) != PICK or len(ids) != PICK or not set(ids) <= {x["id"] for x in pub["ask"]}:
        raise att.TestError(400, f"请选 {PICK} 个问题")
    return {**ans, "asked": ids}


def add_result(key: str, pub: dict, ans: dict, result, note: str, via: str, live: list | None = None) -> dict:
    """檢查格式並加一版成果；返回新的作答。live＝本題已上傳的文件（題目收文件時核對 result 裡的編號）。"""
    if not ans.get("asked"):
        raise att.TestError(409, "请先在 Transkill 网页上向客户问清需求，再交成果")
    subs = list(ans.get("subs") or [])
    if len(subs) >= SUBS_MAX:
        raise att.TestError(409, f"最多交 {SUBS_MAX} 版，请在网页上用最后一版完成验收")
    if not isinstance(result, dict) or len(json.dumps(result, ensure_ascii=False)) > RESULT_MAX:
        raise att.TestError(400, "成果要是一个 JSON 对象，并且不要太长")
    from .files import check_refs
    used = check_refs(key, result, live or [])
    bad = TASKS[key]["bad"](pub, result)
    if bad:
        raise att.TestError(400, "格式不对：" + bad)
    keep = {f["id"]: result[f["id"]] for f in pub["fields"]}
    if "frun" in TASKS[key]:         # M19-9 收文件的題：交來時量文件（尺寸、背景、顏色等），判分用量出的數
        from .files import path_of
        rows = {r["id"]: r for r in live or []}
        run = TASKS[key]["frun"](pub, keep, {u["id"]: path_of(rows[u["id"]]["file_rel"]) for u in used})
    subs.append({"at": att.now().isoformat(timespec="seconds"), "via": via[:60], "result": keep, "note": str(note or "")[:NOTE_MAX], **({"files": used} if used else {}),
                 **({"run": TASKS[key]["run"](pub, keep)} if "run" in TASKS[key] else {}), **({"run": run} if "frun" in TASKS[key] else {})})
    return {**ans, "subs": subs}


def add_final(key: str, pub: dict, truth: dict, ans: dict, review: dict, decision: str) -> tuple[dict, dict]:
    """檢查驗收內容並判分；返回（新的作答, 結果）。"""
    if not ans.get("subs"):
        raise att.TestError(409, "还没有收到 AI 的成果")
    if set(review) != {x["id"] for x in pub["review"]} or not all(isinstance(v, bool) for v in review.values()) or decision not in {o["id"] for o in pub["decide"]["opts"]}:
        raise att.TestError(400, "还有没判断的内容")
    ans = {**ans, "final": {"review": review, "decision": decision}}
    res = grade(key, pub, truth, ans)
    return ans, {**res, "reason": "达到通过要求" if res["passed"] else "未达到通过要求"}


def replies(pub: dict, truth: dict, asked: list) -> list:
    return [{"id": x["id"], "q": x["q"], "a": truth["replies"][x["id"]]} for x in pub["ask"] if x["id"] in asked]


def view_extra(conn: Connection, a: dict) -> dict:
    """正式作答頁的內容。"""
    from .files import listing
    key = _key(conn, a)
    return public(key, *build(key, a["id"]), a["answers"] or {}, listing(conn, "a", a["id"], key))


def ask(conn: Connection, aid: int, user_id: int, ids: list) -> dict:
    """① 向老闆提問：只有一次機會，正好 PICK 個。"""
    _, key, ans = _open(conn, aid, user_id)
    _save(conn, aid, add_ask(build(key, aid)[0], ans, ids))
    return att.get(conn, aid, user_id)


def submit_result(conn: Connection, aid: int, user_id: int, result, note: str, via: str) -> int:
    """② 交一版成果；只查格式。返回第幾版。"""
    from .files import live
    _, key, ans = _open(conn, aid, user_id)
    ans = add_result(key, build(key, aid)[0], ans, result, note, via, live(conn, "a", aid))
    _save(conn, aid, ans)
    return len(ans["subs"])


def grade(key: str, pub: dict, truth: dict, ans: dict) -> dict:
    """三段各自判分：成果、核對、決定都對才過；問需求沒問全只扣分（沒問到的口徑會讓成果出錯）。"""
    asked, final = ans.get("asked") or [], ans.get("final") or {}
    missed = [x["q"] for x in pub["ask"] if x["id"] in truth["must"] and x["id"] not in asked]
    wrong = [f"「{x['text'].rstrip('。')}」其实{'是对的' if truth['review'][x['id']] else '不对'}" for x in pub["review"] if (final.get("review") or {}).get(x["id"]) is not truth["review"][x["id"]]]
    names = {o["id"]: o["name"] for o in pub["decide"]["opts"]}
    checks = [{"name": "需求问到点上", "ok": not missed, "msg": "没问到：" + "；".join(missed) if missed else "影响结果的三件事都问清了"},
              *TASKS[key]["checks"](truth, ans["subs"][-1]["result"], *((ans["subs"][-1].get("run") or {},) if "frun" in TASKS[key] else ())),
              {"name": "看出初稿的错", "ok": not wrong, "hard": True, "msg": "；".join(wrong) if wrong else "五条都判断对了"},
              {"name": "拿对主意", "ok": final.get("decision") == truth["decide"], "hard": True, "msg": f"应选「{names[truth['decide']]}」。{truth['why']['decide']}"}]
    return {"passed": all(c["ok"] for c in checks if c.get("hard")), "score": round(100 * sum(c["ok"] for c in checks) / len(checks)), "checks": checks}


def submit(conn: Connection, aid: int, user_id: int, review: dict | None, decision: str = "") -> dict:
    """③ 驗收並交卷（只能一次）；review 為 None＝放棄。"""
    a, key, ans = _open(conn, aid, user_id)
    if review is None:
        res = {"passed": False, "score": 0, "checks": [], "reason": "放弃作答"}
    else:
        ans, res = add_final(key, *build(key, aid), ans, review, decision)
    res["sim"] = "mcp"      # 結果頁沿用模擬題的逐項講評
    conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(status="submitted", finished_at=att.now(), answers=ans, result=res, passed=res["passed"]))
    if res["passed"]:
        chg = progress.recompute(conn, user_id, a["skill_code"])
        res = {**res, "stage_change": {k: chg[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}}
        conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res))
    return att.get(conn, aid, user_id)


def current(conn: Connection, user_id: int) -> dict | None:
    """用戶正在做的協作題（AI 工具不用知道題號）。"""
    att.expire_stale(conn, user_id)
    r = conn.execute(select(TestAttempt.__table__).where(TestAttempt.user_id == user_id, TestAttempt.status == "active", TestAttempt.qtype == QTYPE)
                     .order_by(TestAttempt.id.desc()).limit(1)).mappings().first()
    return dict(r) if r else None


def seed(conn: Connection) -> dict:
    """冪等建模板和題目並上架；每題 3 道（內容按作答派生，每次不同）。"""
    from ..qbank import audit

    out = {}
    for key, m in TASKS.items():
        if m.get("practice"):       # 只作練習，不建正式題
            continue
        code = f"{m['skill']}-mcp-{key}-v1"
        title = build(key, 0)[0]["title"]
        conn.execute(pg_insert(QuestionTemplate).values(code=code, skill_code=m["skill"], kind="work", qtype=QTYPE, title=title, time_limit_sec=m["sec"], variables={},
                                                        gen_instructions="（協作題由 mcp.bank 程序出題和判分）", needs_media=False, active=True).on_conflict_do_nothing(index_elements=["code"]))
        out[key] = []
        for i in (1, 2, 3):
            ck = f"{key}-{i}"
            qid = conn.execute(select(Question.id).where(Question.template_code == code, Question.combo_key == ck)).scalar()
            if qid is None:
                qid = conn.execute(Question.__table__.insert().values(template_code=code, skill_code=m["skill"], kind="work", qtype=QTYPE, variables={"task": key}, combo_key=ck,
                                   content={"task": key, "stem": title}, status="approved", media_status="none", source="mcp", gen_model="").returning(Question.id)).scalar_one()
                audit(conn, "auto-prelaunch", "mcp.seed", f"q{qid}", {"task": key, "skill": m["skill"]})
            out[key].append(qid)
    return out


if __name__ == "__main__":  # python -m pathpilot.mcp.tasks：建題
    from ..db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
