# 用途：M6-5 同行評審申訴與質量控制（2026-12-02，PRD F-REV-5／6）。
#       ① 申訴（F-REV-5「被評者可申訴一次」）：作品題經同行評審判「未通過」的答卷，考生可在出結果後 APPEAL_DAYS 天內
#          申訴一次（寫理由）；管理員仲裁：upheld＝申訴成立，改判通過並重算狀態階梯（不因申訴升「平台驗證」）；
#          rejected＝維持原結論。仲裁須寫回覆，回覆下發給考生，仲裁人不下發。
#       ② 評審質量分（F-REV-6）：按評審員每技能算，對比對象＝標準作品的標準答案（權重 2）和已出結論的真實作品的最終結論
#          （含申訴改判；評分表級別對比最終合成級別）；每份得分＝0.5×結論一致＋0.5×(1－平均級別差/3)，加權平均×100；
#          樣本 < QUALITY_MIN_N 不出分；分數 < QUALITY_LOW 且樣本 ≥ 5 標「建议复核」。只給後台看，不自動處理。
#       ③ 串通偵測：a) 同評一份作品 ≥ COL_MIN 次的兩位評審，結論一致率 ≥ 90% 且其中 ≥ 30% 是「兩人都判通過、另有評審判未通過」
#          → 疑似一起放水；b) 同一評審員評同一考生 ≥ REPEAT_MIN 次且全部判通過 → 疑似關係評審。只標記給管理員看，不自動處理。
#       ④ 管理員每週抽查：每個北京時間 ISO 週，從該週已交的同行評審單（真實作品、資深）抽 10%（最少 3、最多 20），
#          質量分低或被串通標記的評審員優先；冪等（已抽過不重抽）；管理員逐條判 ok／bad 並寫備註，bad 計入質量分輸出。
#       口徑（申訴期 7 天、只限同行評審未通過、改判不升平台驗證、分數公式和閾值、抽查比例）為最保守做法，已記待確認。
from __future__ import annotations

import math
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import combinations
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from . import progress
from .models import ReviewAppeal, ReviewAssignment, ReviewSpotcheck, TestAttempt, User
from .qbank import audit
from .reviewers import ReviewerError

A = ReviewAssignment
BJ = ZoneInfo("Asia/Shanghai")
APPEAL_DAYS = 7         # 出結果後可申訴的天數
REASON_MIN, REASON_MAX = 10, 1000
REPLY_MAX = 1000
QUALITY_MIN_N = 3       # 出質量分的最少樣本數
QUALITY_LOW = 60        # 低於此分（且樣本 ≥ 5）標「建议复核」
STD_WEIGHT = 2          # 標準作品權重
COL_MIN = 5             # 兩位評審同評 ≥ 此數才做串通判斷
COL_SAME = 0.9          # 結論一致率門檻
COL_LENIENT = 0.3       # 「兩人都過、另有人判不過」佔比門檻
REPEAT_MIN = 3          # 同一評審員評同一考生次數門檻
SPOT_RATE, SPOT_MIN, SPOT_MAX = 0.1, 3, 20
APPEAL_STATUS = {"open": "仲裁中", "upheld": "申诉成立", "rejected": "维持原结论"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _dt(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


# ---------------- 純函數 ----------------

def item_score(mine_passed: bool, mine_levels: list[int], ref_passed: bool, ref_levels: list[int]) -> tuple[float, float]:
    """單份對比：返回 (得分 0–1, 平均級別差)。級別數不一致時只比結論。"""
    agree = 1.0 if bool(mine_passed) == bool(ref_passed) else 0.0
    if ref_levels and len(mine_levels) == len(ref_levels):
        mad = sum(abs(a - b) for a, b in zip(mine_levels, ref_levels)) / len(ref_levels)
        return 0.5 * agree + 0.5 * max(0.0, 1 - mad / 3), mad
    return agree, 0.0


def quality(items: list[dict]) -> dict:
    """items＝[{score, mad, agree, std}]；返回 {score（0–100 或 None）, n, n_std, agree_rate, mad, low}。"""
    n = len(items)
    if not n:
        return {"score": None, "n": 0, "n_std": 0, "agree_rate": None, "mad": None, "low": False}
    w = [STD_WEIGHT if it["std"] else 1 for it in items]
    sc = round(100 * sum(x * it["score"] for x, it in zip(w, items)) / sum(w)) if n >= QUALITY_MIN_N else None
    return {"score": sc, "n": n, "n_std": sum(1 for it in items if it["std"]),
            "agree_rate": round(sum(it["agree"] for it in items) / n, 2),
            "mad": round(sum(it["mad"] for it in items) / n, 2),
            "low": sc is not None and sc < QUALITY_LOW and n >= 5}


def collusion(works: dict[int, dict]) -> list[dict]:
    """works＝{attempt_id: {owner, votes: {reviewer: passed}}}；返回串通疑點列表。"""
    pair = defaultdict(lambda: {"n": 0, "same": 0, "lenient": 0})
    rep = defaultdict(lambda: {"n": 0, "pass": 0})
    for w in works.values():
        votes = w["votes"]
        for u, ok in votes.items():
            r = rep[(u, w["owner"])]
            r["n"] += 1
            r["pass"] += bool(ok)
        for a, b in combinations(sorted(votes), 2):
            p = pair[(a, b)]
            p["n"] += 1
            p["same"] += votes[a] == votes[b]
            p["lenient"] += bool(votes[a] and votes[b] and any(not v for k, v in votes.items() if k not in (a, b)))
    out = []
    for (a, b), p in sorted(pair.items()):
        if p["n"] >= COL_MIN and p["same"] / p["n"] >= COL_SAME and p["lenient"] / p["n"] >= COL_LENIENT:
            out.append({"type": "pair_lenient", "users": [a, b], "n": p["n"], "same": p["same"], "lenient": p["lenient"],
                        "desc": f"同评 {p['n']} 份，结论一致 {p['same']} 份，其中 {p['lenient']} 份两人都判通过而另有评审判未通过"})
    for (u, owner), r in sorted(rep.items()):
        if r["n"] >= REPEAT_MIN and r["pass"] == r["n"]:
            out.append({"type": "same_owner", "users": [u], "owner": owner, "n": r["n"],
                        "desc": f"评同一考生 {r['n']} 次，全部判通过"})
    return out


def spot_size(total: int) -> int:
    """每週抽查份數：10%，最少 3、最多 20，不超過總數。"""
    return min(total, SPOT_MAX, max(SPOT_MIN, math.ceil(total * SPOT_RATE)))


def week_key(t: datetime) -> str:
    """北京時間 ISO 週，如 2026-W49。"""
    y, w, _ = t.astimezone(BJ).isocalendar()
    return f"{y}-W{w:02d}"


def week_range(week: str) -> tuple[datetime, datetime]:
    """ISO 週 → [北京時間週一 00:00, 下週一 00:00)。"""
    try:
        y, w = week.split("-W")
        start = datetime.fromisocalendar(int(y), int(w), 1).replace(tzinfo=BJ)
    except ValueError:
        raise ReviewerError(400, "bad_week", "周次无效")
    return start, start + timedelta(days=7)


# ---------------- 申訴 ----------------

def _attempt(conn: Connection, aid: int, lock: bool = False) -> dict:
    q = select(TestAttempt.__table__).where(TestAttempt.id == aid)
    a = conn.execute(q.with_for_update() if lock else q).mappings().first()
    if not a:
        raise ReviewerError(404, "no_attempt", "答卷不存在")
    return dict(a)


def appeal_state(a: dict) -> dict:
    """答卷能否申訴：{can, reason, deadline}。只限同行評審判未通過、出結果後 APPEAL_DAYS 天內、未申訴過。"""
    res = a.get("result") or {}
    rv = res.get("review") or {}
    if res.get("appeal"):
        return {"can": False, "reason": "每份作品只能申诉一次", "deadline": None}
    if a.get("kind") != "work" or a.get("passed") is not False or rv.get("reviewer_type") != "peer":
        return {"can": False, "reason": "只有同行评审判定未通过的作品可以申诉", "deadline": None}
    at = _dt(rv.get("reviewed_at"))
    deadline = at + timedelta(days=APPEAL_DAYS) if at else None
    if not deadline or deadline < _now():
        return {"can": False, "reason": f"已超过申诉期限（出结果后 {APPEAL_DAYS} 天内）", "deadline": _iso(deadline)}
    return {"can": True, "reason": "", "deadline": _iso(deadline)}


def appeal(conn: Connection, user_id: int, aid: int, reason: str) -> dict:
    """考生申訴（每份答卷一次）；答卷結果標 appeal.state＝open。"""
    a = _attempt(conn, aid, lock=True)
    if a["user_id"] != user_id:
        raise ReviewerError(404, "no_attempt", "答卷不存在")
    st = appeal_state(a)
    if not st["can"]:
        raise ReviewerError(409, "cannot_appeal", st["reason"])
    reason = (reason or "").strip()
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        raise ReviewerError(400, "bad_reason", f"申诉理由需 {REASON_MIN}–{REASON_MAX} 字")
    t = _now()
    pid = conn.execute(ReviewAppeal.__table__.insert().values(attempt_id=aid, user_id=user_id, skill_code=a["skill_code"],
                                                              reason=reason, created_at=t).returning(ReviewAppeal.id)
                       ).scalar_one()
    res = dict(a["result"] or {})
    res["appeal"] = {"state": "open", "state_name": APPEAL_STATUS["open"], "reason": reason, "at": t.isoformat()}
    conn.execute(update(TestAttempt).where(TestAttempt.id == aid).values(result=res))
    return {"id": pid, "appeal": res["appeal"]}


def resolve(conn: Connection, appeal_id: int, action: str, reply: str, actor: str, ip: str = "") -> dict:
    """管理員仲裁：uphold＝改判通過並重算階梯；reject＝維持原結論。須寫回覆（下發給考生）。"""
    if action not in ("uphold", "reject"):
        raise ReviewerError(400, "bad_action", "仲裁结果无效")
    reply = (reply or "").strip()[:REPLY_MAX]
    if not reply:
        raise ReviewerError(400, "bad_reply", "需写仲裁回复")
    p = conn.execute(select(ReviewAppeal.__table__).where(ReviewAppeal.id == appeal_id).with_for_update()).mappings().first()
    if not p:
        raise ReviewerError(404, "no_appeal", "申诉不存在")
    if p["status"] != "open":
        raise ReviewerError(409, "resolved", "该申诉已仲裁")
    a = _attempt(conn, p["attempt_id"], lock=True)
    status = "upheld" if action == "uphold" else "rejected"
    t = _now()
    conn.execute(update(ReviewAppeal).where(ReviewAppeal.id == appeal_id)
                 .values(status=status, reply=reply, resolved_by=actor[:48], resolved_at=t))
    res = dict(a["result"] or {})
    res["appeal"] = {**(res.get("appeal") or {}), "state": status, "state_name": APPEAL_STATUS[status], "reply": reply,
                     "resolved_at": t.isoformat()}
    chg = None
    vals = {"result": res}
    if status == "upheld":
        res["reason"] = "申诉成立，经管理员仲裁改判通过"
        res["passed"] = True
        vals["passed"] = True
    conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(**vals))
    if status == "upheld":
        c = progress.recompute(conn, a["user_id"], a["skill_code"])
        chg = {k: c[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}
        res["stage_change"] = chg
        conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(result=res))
    from . import points  # M6-7：改判後評審積分按新結論對齊
    points.sync_review_awards(conn, attempt_id=a["id"])
    audit(conn, actor, "review.appeal", f"a{a['id']}", {"appeal": appeal_id, "status": status}, ip)
    return {"id": appeal_id, "status": status, "stage_change": chg}


def admin_appeals(conn: Connection, status: str | None = None) -> dict:
    """後台申訴列表（待仲裁在前；含考生手機後 4 位、原同行評審結論）。"""
    q = (select(ReviewAppeal.__table__, User.phone, TestAttempt.result)
         .join(User, User.id == ReviewAppeal.user_id).join(TestAttempt, TestAttempt.id == ReviewAppeal.attempt_id))
    if status:
        q = q.where(ReviewAppeal.status == status)
    items = []
    for r in conn.execute(q.order_by((ReviewAppeal.status != "open"), ReviewAppeal.id.desc()).limit(300)).mappings():
        rv = (r["result"] or {}).get("review") or {}
        items.append({"id": r["id"], "attempt_id": r["attempt_id"], "user_id": r["user_id"],
                      "phone_tail": (r["phone"] or "")[-4:], "skill_code": r["skill_code"], "reason": r["reason"],
                      "status": r["status"], "status_name": APPEAL_STATUS.get(r["status"], r["status"]),
                      "reply": r["reply"], "resolved_by": r["resolved_by"], "created_at": _iso(r["created_at"]),
                      "resolved_at": _iso(r["resolved_at"]), "decided_by": rv.get("decided_by"),
                      "peers": rv.get("peers") or []})
    return {"items": items, "open": sum(1 for x in items if x["status"] == "open"), "appeal_days": APPEAL_DAYS}


# ---------------- 質量分與串通偵測 ----------------

def _rows(conn: Connection, skill_code: str | None):
    q = (select(A.id, A.user_id, A.skill_code, A.kind, A.std, A.answer, A.attempt_id, A.closed_at,
                TestAttempt.user_id.label("owner"), TestAttempt.passed, TestAttempt.result)
         .join(TestAttempt, TestAttempt.id == A.attempt_id).where(A.status == "submitted"))
    if skill_code:
        q = q.where(A.skill_code == skill_code)
    return conn.execute(q).mappings().all()


def _levels(x: dict | None) -> list[int]:
    return [c["level"] for c in (x or {}).get("criteria") or [] if isinstance(c, dict)]


def _compare(r) -> dict | None:
    """一張已交單的對比結果；真實作品未出最終結論的返回 None。"""
    ans = r["answer"] or {}
    mine_p, mine_l = bool(ans.get("passed")), _levels(ans)
    if r["kind"] == "std":
        std = r["std"] or {}
        s, mad = item_score(mine_p, mine_l, bool(std.get("passed")), list(std.get("criteria") or []))
        return {"score": s, "mad": mad, "agree": mine_p == bool(std.get("passed")), "std": True}
    if r["passed"] is None:
        return None
    s, mad = item_score(mine_p, mine_l, bool(r["passed"]), _levels((r["result"] or {}).get("review")))
    return {"score": s, "mad": mad, "agree": mine_p == bool(r["passed"]), "std": False}


def quality_report(conn: Connection, skill_code: str | None = None) -> dict:
    """後台質量報告：每位評審員每技能的質量分、抽查 bad 數，以及串通疑點。"""
    rows = _rows(conn, skill_code)
    per: dict[tuple[int, str], list[dict]] = defaultdict(list)
    works: dict[int, dict] = {}
    for r in rows:
        c = _compare(r)
        if c is not None:
            per[(r["user_id"], r["skill_code"])].append(c)
        if r["kind"] in ("real", "senior"):
            w = works.setdefault(r["attempt_id"], {"owner": r["owner"], "skill_code": r["skill_code"], "votes": {}})
            w["votes"][r["user_id"]] = bool((r["answer"] or {}).get("passed"))
    bad = defaultdict(int)
    for u, code, n in conn.execute(select(A.user_id, A.skill_code, func.count()).join(ReviewSpotcheck,
                                   ReviewSpotcheck.assignment_id == A.id).where(ReviewSpotcheck.verdict == "bad")
                                   .group_by(A.user_id, A.skill_code)).all():
        bad[(u, code)] = n
    uids = {u for u, _ in per} | {u for u, _ in bad}
    phones = dict(conn.execute(select(User.id, User.phone).where(User.id.in_(uids))).all()) if uids else {}
    items = []
    for key in sorted(set(per) | set(bad)):
        u, code = key
        q = quality(per.get(key, []))
        items.append({"user_id": u, "phone_tail": (phones.get(u) or "")[-4:], "skill_code": code, **q,
                      "spot_bad": bad.get(key, 0)})
    by_skill = defaultdict(dict)
    for aid, w in works.items():
        by_skill[w["skill_code"]][aid] = w
    flags = [{**f, "skill_code": code} for code, ws in sorted(by_skill.items()) for f in collusion(ws)]
    return {"items": items, "flags": flags,
            "rule": {"min_n": QUALITY_MIN_N, "low": QUALITY_LOW, "std_weight": STD_WEIGHT, "col_min": COL_MIN,
                     "repeat_min": REPEAT_MIN}}


# ---------------- 每週抽查 ----------------

def spot_sample(conn: Connection, week: str | None = None, rng: random.Random | None = None) -> dict:
    """抽某週（默認上週）的抽查單；已抽過則直接返回。質量分低或被標串通的評審員的單優先。"""
    week = week or week_key(_now() - timedelta(days=7))
    start, end = week_range(week)
    have = conn.execute(select(func.count()).select_from(ReviewSpotcheck).where(ReviewSpotcheck.week == week)).scalar()
    if not have and end <= _now():
        pool = conn.execute(select(A.id, A.user_id, A.skill_code).where(
            A.status == "submitted", A.kind.in_(("real", "senior")), A.closed_at >= start, A.closed_at < end,
            ~select(ReviewSpotcheck.id).where(ReviewSpotcheck.assignment_id == A.id).exists())).all()
        if pool:
            rep = quality_report(conn)
            low = {(x["user_id"], x["skill_code"]) for x in rep["items"] if x["low"]}
            flagged = {(u, f["skill_code"]) for f in rep["flags"] for u in f["users"]}
            pri = {}
            for p in pool:
                k = (p.user_id, p.skill_code)
                pri[p.id] = "low_quality" if k in low else "collusion" if k in flagged else ""
            ids = [p.id for p in pool]
            (rng or random).shuffle(ids)
            ids.sort(key=lambda i: pri[i] == "")
            for i in ids[:spot_size(len(ids))]:
                conn.execute(ReviewSpotcheck.__table__.insert().values(assignment_id=i, week=week, priority=pri[i]))
    return spot_list(conn, week)


def spot_list(conn: Connection, week: str) -> dict:
    """某週抽查列表（含評審員手機後 4 位、答卷 id、評審結論、最終結論）。"""
    q = (select(ReviewSpotcheck.__table__, A.user_id, A.attempt_id, A.skill_code, A.kind, A.answer, User.phone,
                TestAttempt.passed.label("final"))
         .join(A, A.id == ReviewSpotcheck.assignment_id).join(User, User.id == A.user_id)
         .join(TestAttempt, TestAttempt.id == A.attempt_id).where(ReviewSpotcheck.week == week))
    items = [{"id": r["id"], "assignment_id": r["assignment_id"], "attempt_id": r["attempt_id"], "user_id": r["user_id"],
              "phone_tail": (r["phone"] or "")[-4:], "skill_code": r["skill_code"], "kind": r["kind"],
              "priority": r["priority"], "reviewer_passed": bool((r["answer"] or {}).get("passed")),
              "severe": bool((r["answer"] or {}).get("severe")), "final_passed": r["final"],
              "verdict": r["verdict"], "note": r["note"], "checked_by": r["checked_by"], "checked_at": _iso(r["checked_at"])}
             for r in conn.execute(q.order_by(ReviewSpotcheck.id)).mappings()]
    return {"week": week, "items": items, "todo": sum(1 for x in items if not x["verdict"]),
            "rule": {"rate": SPOT_RATE, "min": SPOT_MIN, "max": SPOT_MAX}}


def spot_check(conn: Connection, spot_id: int, verdict: str, note: str, actor: str, ip: str = "") -> dict:
    """管理員記錄抽查結論 ok／bad（bad 須寫備註）；可改判。"""
    if verdict not in ("ok", "bad"):
        raise ReviewerError(400, "bad_verdict", "抽查结论无效")
    note = (note or "").strip()[:REPLY_MAX]
    if verdict == "bad" and not note:
        raise ReviewerError(400, "bad_note", "判定不合理需写备注")
    r = conn.execute(update(ReviewSpotcheck).where(ReviewSpotcheck.id == spot_id)
                     .values(verdict=verdict, note=note, checked_by=actor[:48], checked_at=_now())
                     .returning(ReviewSpotcheck.week)).first()
    if not r:
        raise ReviewerError(404, "no_spot", "抽查项不存在")
    from . import points  # M6-7：抽查判 bad 的單積分記 0（可改判恢復）
    aid = conn.execute(select(ReviewSpotcheck.assignment_id).where(ReviewSpotcheck.id == spot_id)).scalar()
    points.sync_review_awards(conn, assignment_id=aid)
    audit(conn, actor, "review.spot", f"s{spot_id}", {"verdict": verdict}, ip)
    return {"id": spot_id, "verdict": verdict, "week": r.week}

