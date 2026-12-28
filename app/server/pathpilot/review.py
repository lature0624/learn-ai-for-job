# 用途：M4-6 作品題人工評審（2026-12-01，用戶定；M6 同行評審前的過渡）。
#       流程：作品題交卷→機器檢查→AI 預檢（grading.py，只給評審員參考，不下發、不決定通過）→等待評審（pending_review）。
#       本模塊：① 待評審列表（按交卷先後，超過 REVIEW_HOURS 未評標 overdue，後台標紅）；
#              ② 評審詳情（簡報、成品清單、成品與過程文件的查看鏈接、生成記錄、說明、公開評分表、機器檢查、AI 預檢與疑點）；
#              ③ 寫評審結果：評分表每條 1–4 級＋理由、成品逐項符合／不符合＋理由、總評；
#                 通過＝每條 ≥3 且每項成品都符合（與 AI 評分同口徑）；寫結果後重算狀態階梯；記操作日誌。
#       評審人類型預留 admin／peer：本期只有後台管理員評審（admin）；之後由「該技能已達平台初評或以上的用戶」評審（peer，M6 接入）。
#       下發給考生的評審結果不含評審人身份（見 attempts._public_result）。
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from . import attempts as att
from . import live_task, progress, uploads
from .models import Question, Skill, TestAttempt, TestGeneration
from .qbank import audit

PASS_LEVEL = 3
LEVELS = {1: "不合格", 2: "勉强", 3: "合格", 4: "优秀"}
REVIEWER_TYPES = ("admin", "peer")
REASON_MAX = 500
SUMMARY_MAX = 1000


class ReviewError(att.TestError):
    """評審錯誤；code 對應 HTTP 狀態。"""


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _due(a: dict) -> datetime | None:
    return a["finished_at"] + timedelta(hours=uploads.REVIEW_HOURS) if a["finished_at"] else None


def _waiting(conn: Connection):
    return (select(TestAttempt.__table__).where(TestAttempt.kind == "work", TestAttempt.status == "submitted",
                                                TestAttempt.passed.is_(None),
                                                TestAttempt.result["pending_review"].as_boolean().is_(True)))


def _precheck_state(res: dict) -> str:
    if res.get("ai_precheck"):
        return "done"
    return "stuck" if res.get("ai_stuck") else "pending"


def pending(conn: Connection) -> list[dict]:
    """待評審答卷（按交卷先後）；overdue＝已超過評審時限。"""
    t = att.now()
    out = []
    for r in conn.execute(_waiting(conn).order_by(TestAttempt.finished_at, TestAttempt.id)).mappings():
        due = _due(r)
        out.append({"id": r["id"], "skill_code": r["skill_code"], "question_id": r["question_id"],
                    "finished_at": _iso(r["finished_at"]), "due_at": _iso(due), "overdue": bool(due and due < t),
                    "hours_waiting": round((t - r["finished_at"]).total_seconds() / 3600, 1) if r["finished_at"] else None,
                    "precheck": _precheck_state(r["result"] or {}),
                    "peer_state": (r["result"] or {}).get("peer_state")})
    from . import dispatch  # M6-3：同行派單概況（未派為空）
    peer = dispatch.peer_summary(conn, [x["id"] for x in out])
    for x in out:
        x["peer"] = peer.get(x["id"])
    return out


def _load(conn: Connection, aid: int, lock: bool = False) -> dict:
    q = select(TestAttempt.__table__).where(TestAttempt.id == aid)
    r = conn.execute(q.with_for_update() if lock else q).mappings().first()
    if r is None or r["kind"] != "work":
        raise ReviewError(404, "作品题答卷不存在")
    return dict(r)


def _rubric(conn: Connection, skill_code: str, question_id: int | None = None) -> list[str]:
    """評審表：默認用技能的公開評分表；M11-7 現場題（content.live）用本題自帶的評審表。"""
    if question_id is not None:
        c = conn.execute(select(Question.content).where(Question.id == question_id)).scalar_one_or_none() or {}
        if c.get("live") and c.get("rubric"):
            return [str(x) for x in c["rubric"] if str(x).strip()]
    r = conn.execute(select(Skill.rubric).where(Skill.code == skill_code)).scalar_one_or_none() or []
    return [str(x) for x in r if str(x).strip()]


def detail(conn: Connection, aid: int) -> dict:
    """評審詳情（給後台評審員）：材料、公開評分表、AI 預檢（參考）、已有評審結果。"""
    a = _load(conn, aid)
    res = a["result"] or {}
    content = conn.execute(select(Question.content).where(Question.id == a["question_id"])).scalar_one() or {}
    content = uploads.brief_content(a["skill_code"], content)
    lst = uploads.listing(conn, a)
    gens = conn.execute(select(TestGeneration.id, TestGeneration.kind, TestGeneration.prompt, TestGeneration.status)
                        .where(TestGeneration.attempt_id == aid).order_by(TestGeneration.id)).all()
    pc = res.get("ai_precheck")
    due = _due(a)
    return {
        "id": aid, "skill_code": a["skill_code"], "question_id": a["question_id"], "status": a["status"],
        "passed": a["passed"], "pending_review": bool(res.get("pending_review")) and a["passed"] is None,
        "started_at": _iso(a["started_at"]), "finished_at": _iso(a["finished_at"]), "due_at": _iso(due),
        "overdue": bool(due and due < att.now() and a["passed"] is None),
        "stem": content.get("stem", ""), "brief": content.get("brief") or {},
        "deliverables": lst["deliverables"], "process_required": list(content.get("process_required") or []),
        "rubric": _rubric(conn, a["skill_code"], a["question_id"]),
        "live": live_task.reviewer_extra(conn, a), "live_flags": list(res.get("live_flags") or []),
        "files": lst["items"], "draft": lst["draft"],
        "generations": [{"id": g.id, "kind": g.kind, "prompt": g.prompt, "status": g.status} for g in gens],
        "machine_check": res.get("machine_check") or [],
        "precheck": {"state": _precheck_state(res),
                     **({k: pc.get(k) for k in ("criteria", "deliverables", "summary", "doubts", "suggestions")} if pc else {})},
        "review": res.get("review"),
    }


def _validate(body: dict, rubric: list[str], deliv: list[dict]) -> tuple[list[dict], list[dict], str]:
    errs = []
    cr = body.get("criteria") if isinstance(body.get("criteria"), list) else []
    if len(cr) != len(rubric):
        raise ReviewError(400, f"评分表共 {len(rubric)} 条，需逐条评级")
    crit = []
    for i, (c, name) in enumerate(zip(cr, rubric), 1):
        lv = c.get("level") if isinstance(c, dict) else None
        reason = str(c.get("reason") or "").strip() if isinstance(c, dict) else ""
        if not isinstance(lv, int) or isinstance(lv, bool) or lv not in LEVELS:
            errs.append(f"第 {i} 条级别需为 1–4")
        elif not reason:
            errs.append(f"第 {i} 条需写理由")
        else:
            crit.append({"no": i, "name": name, "level": lv, "level_name": LEVELS[lv], "reason": reason[:REASON_MAX]})
    dv_in = body.get("deliverables") if isinstance(body.get("deliverables"), list) else []
    if len(dv_in) != len(deliv):
        raise ReviewError(400, f"成品共 {len(deliv)} 项，需逐项判断")
    dv = []
    for d, g in zip(deliv, dv_in):
        ok = g.get("ok") if isinstance(g, dict) else None
        reason = str(g.get("reason") or "").strip() if isinstance(g, dict) else ""
        if not isinstance(ok, bool):
            errs.append(f"成品 {d['no']} 需判断是否符合要求")
        elif not ok and not reason:
            errs.append(f"成品 {d['no']} 不符合要求时需写原因")
        else:
            dv.append({"no": d["no"], "name": d.get("name", ""), "ok": ok, "reason": reason[:REASON_MAX]})
    summary = str(body.get("summary") or "").strip()
    if not summary:
        errs.append("需写总评")
    if errs:
        raise ReviewError(400, "；".join(errs))
    return crit, dv, summary[:SUMMARY_MAX]


def decide(crit: list[dict], dv: list[dict]) -> tuple[bool, str]:
    """通過＝評分表每條 ≥ PASS_LEVEL 且每項成品都符合要求；返回 (是否通過, 原因)。"""
    low = [c for c in crit if c["level"] < PASS_LEVEL]
    bad = [d for d in dv if not d["ok"]]
    if not low and not bad:
        return True, "评审通过：评分表每项都达到「合格」及以上，成品都符合要求"
    parts = []
    if low:
        parts.append("未达「合格」的评分项：" + "、".join(c["name"] for c in low))
    if bad:
        parts.append("不符合要求的成品：" + "、".join(f"成品 {d['no']}" for d in bad))
    return False, "评审未通过。" + "；".join(parts)


def submit(conn: Connection, aid: int, body: dict, reviewer: str, reviewer_type: str = "admin", ip: str = "") -> dict:
    """寫評審結果（每份答卷只評一次）；通過則重算狀態階梯；記操作日誌。返回 {passed, reason, stage_change}。"""
    if reviewer_type not in REVIEWER_TYPES:
        raise ReviewError(400, "评审人类型无效")
    a = _load(conn, aid, lock=True)
    res = dict(a["result"] or {})
    if a["status"] != "submitted" or a["passed"] is not None or not res.get("pending_review"):
        raise ReviewError(409, "该答卷不在等待评审状态")
    content = conn.execute(select(Question.content).where(Question.id == a["question_id"])).scalar_one() or {}
    content = uploads.brief_content(a["skill_code"], content)
    deliv = [{"no": i, "name": d.get("name", "")} for i, d in enumerate(content.get("deliverables") or [], 1)]
    rubric = _rubric(conn, a["skill_code"], a["question_id"])
    if not rubric:
        raise ReviewError(409, "该技能没有评分表，无法评审")
    crit, dv, summary = _validate(body, rubric, deliv)
    passed, reason = decide(crit, dv)
    t = att.now()
    due = _due(a)
    res.update({"passed": passed, "pending_ai": False, "pending_review": False, "reason": reason,
                "review": {"criteria": crit, "deliverables": dv, "summary": summary, "pass_level": PASS_LEVEL,
                           "reviewer_type": reviewer_type, "reviewer": reviewer[:64], "reviewed_at": t.isoformat(),
                           "overdue": bool(due and due < t)}})
    res.pop("ai_last_error", None)
    res.pop("peer_state", None)
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == aid, TestAttempt.passed.is_(None))
                     .values(result=res, passed=passed))
    if not r.rowcount:
        raise ReviewError(409, "该答卷已评审")
    chg = None
    if passed:
        c = progress.recompute(conn, a["user_id"], a["skill_code"])
        chg = {k: c[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}
        res["stage_change"] = chg
        conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res))
    from . import dispatch  # M6-3：已出結論，取消未完成的同行評審單
    dispatch.cancel_open(conn, aid)
    from . import points  # M6-7：已交同行單按管理員結論記評審積分
    points.sync_review_awards(conn, attempt_id=aid)
    audit(conn, reviewer, "review.submit", f"a{aid}", {"passed": passed, "type": reviewer_type}, ip)
    return {"passed": passed, "reason": reason, "stage_change": chg}
