# 用途：M16 考後「技能樹成就＋距離目標的剩餘路徑」（2026-12-13，用戶：每次考試後應看到目前技能樹成就和距離目標的剩餘路徑）。
#       目標口徑：本路線中用戶加入目標的技能＋它們的前置；沒有加入過目標時＝該路線已開放的全部技能。
#       到達口徑：每項技能達到「平台初評」（至少通過 2 題且滿足驗證組合）；之後的同行／僱主確認不在用戶單方控制內，不算進距離。
#       M16-7（2026-12-13）：overview＝不綁定某次作答，供技能頁和「我的」頁隨時查看。
#       進度＝已通過的必要題數 ÷ 必要題數；before 為不含本次作答的進度，供前端播放「前進」動畫。
from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import attempts as att
from . import progress, quota, skills
from .models import Skill, TestAttempt

KIND_NAME = {"micro": "小测", "work": "作品"}


def need_of(combo: list) -> dict[str, int]:
    """到「平台初評」需通過的題數（按題類）：驗證組合；合計不足 2 題的補到 2 題（與 progress.platform_stage 一致）。"""
    need: dict[str, int] = {}
    for c in combo or []:
        need[c["kind"]] = need.get(c["kind"], 0) + int(c.get("count") or 0)
    short = 2 - sum(need.values())
    if short > 0:
        k = next(iter(need), "micro")
        need[k] = need.get(k, 0) + short
    return need


def remaining(need: dict[str, int], counts: dict[str, int], stage: str, lack: int = 0, recheck: bool = False,
              triad: bool = False) -> dict[str, int]:
    """還差的題數；已到平台初評或更高的不差。lack＝還差的動手題（M17-12）；recheck＝有未完成的複核，至少還差 1 題；
    triad＝三類各過一道的技能（M19-7），lack 是還差的題型數，補足的算作品驗證。"""
    if stage not in ("not_started", "passed_1"):
        rem = {k: 0 for k in need}
    else:
        rem = {k: max(0, n - counts.get(k, 0)) for k, n in need.items()}
    if triad and lack > sum(rem.values()) and stage in ("not_started", "passed_1") and "work" in rem:
        rem["work"] += lack - sum(rem.values())
    if (recheck or (lack and stage in ("not_started", "passed_1"))) and not sum(rem.values()) and need:
        rem[next(iter(need))] = 1
    return rem


def build(conn: Connection, attempt_id: int, user_id: int, region: str = "mainland") -> dict:
    """某次已結束作答的考後報告：技能樹（同 skills.tree）、目標進度前後、剩餘路徑、下一步。"""
    a = att.get(conn, attempt_id, user_id)
    if a["status"] == "active":
        raise att.TestError(409, "还没交卷")
    route = conn.execute(select(Skill.route).where(Skill.code == a["skill_code"])).scalar_one()
    return _report(conn, user_id, route, region, a) | {"compare": compare(conn, a, user_id)}


def _points(res: dict | None) -> int | None:
    """一次結果的分數（0–100）；沒有分數的題型返回 None。"""
    res = res or {}
    if res.get("total") and res.get("right") is not None:      # 選擇題按做對的題數
        return round(100 * res["right"] / res["total"])
    if not res.get("checks"):      # 放棄作答記 0 分但沒有逐項結果，拿來比沒有意義
        return None
    return round(res["score"]) if isinstance(res.get("score"), (int, float)) else None


def compare(conn: Connection, a: dict, user_id: int) -> dict | None:
    """M20（2026-12-28）和上一次同技能、同題型的作答比：分數變化、這次新做對的項目。沒有上一次、上一次超時或沒有分數時返回 None。"""
    T = TestAttempt
    if a["status"] != "submitted":
        return None
    old = conn.execute(select(T.result).where(T.user_id == user_id, T.skill_code == a["skill_code"], T.qtype == a["qtype"], T.id < a["id"], T.status == "submitted")
                       .order_by(T.id.desc()).limit(1)).scalar_one_or_none()
    new = conn.execute(select(T.result).where(T.id == a["id"])).scalar_one()
    x, y = _points(old), _points(new)
    if x is None or y is None:
        return None
    ok = lambda r, v: {c["name"] for c in (r.get("checks") or []) if isinstance(c, dict) and c.get("name") and bool(c.get("ok")) is v}  # noqa: E731
    return {"before": x, "now": y, "fixed": [n for n in (c.get("name") for c in new.get("checks") or [] if isinstance(c, dict)) if n in ok(new, True) & ok(old, False)]}


def overview(conn: Connection, user_id: int, route: str, region: str = "mainland") -> dict:
    """某條路線當前的目標進度、剩餘路徑和下一步（不綁定作答；skill_code 為空、before＝done）。"""
    return _report(conn, user_id, route, region, {"skill_code": "", "kind": "", "status": "", "passed": None})


def _report(conn: Connection, user_id: int, route: str, region: str, a: dict) -> dict:
    """build／overview 共用：a 為剛結束的作答，或 overview 的空佔位。"""
    tree = skills.tree(conn, route, region, user_id)
    nodes = {s["code"]: {**s, "tier": t["code"], "tier_name": t["name"], "pos": i} for t in tree["tiers"] for i, s in enumerate(t["skills"])}
    combos = dict(conn.execute(select(Skill.code, Skill.verify_combo).where(Skill.code.in_(list(nodes)))).all())

    goal = [c for c, s in nodes.items() if s["my"]["in_goal"]]
    custom = bool(goal)
    want = set(goal or nodes)
    todo = list(want)
    while todo:  # 補上前置
        for p in nodes[todo.pop()]["prereqs"]:
            if p in nodes and p not in want:
                want.add(p)
                todo.append(p)

    total = done = done_before = 0
    triad = progress.triad_skills()
    steps = []
    for code in want:
        s = nodes[code]
        need = need_of(combos.get(code) or [])
        if code in triad and need:  # M19-7：協作題、動手題都算作品驗證，要過 2 道
            need = {**need, "work": max(need.get("work", 0), 2)}
        counts = progress.passed_counts(conn, user_id, code)
        rc = s["my"].get("recheck")
        tl = progress.triad_lack(conn, user_id, code) if code in triad and s["my"]["stage"] in ("not_started", "passed_1") else []
        lack = len(tl) or progress.hands_on_lack(conn, user_id, code)
        rem = remaining(need, counts, s["my"]["stage"], lack, bool(rc), code in triad)
        n, r = sum(need.values()), sum(rem.values())
        total, done = total + n, done + n - r
        before = n - r
        if code == a["skill_code"] and a["passed"]:  # 扣掉本次通過的 1 題
            c0 = {**counts, a["kind"]: max(0, counts.get(a["kind"], 0) - 1)}
            before = n - sum(remaining(need, c0, progress.platform_stage(c0, combos.get(code) or [])).values())
        done_before += min(before, n - r)
        if r:
            lock = [nodes[p]["name"] for p in s["prereqs"] if p in nodes and nodes[p]["my"]["stage"] == "not_started"]
            steps.append({"code": code, "name": s["name"], "tier": s["tier"], "tier_name": s["tier_name"], "remaining": r, "need": n,
                          "recheck": bool(rc),
                          "text": "复核 1 题（模拟操作）" if rc else "＋".join(f"{progress.TRIAD_NAME[t]} 1 题" for t in tl) if tl and len(tl) == r
                          else "模拟操作 1 题" if lack and r == 1 and rem.get("micro") and counts
                          else "＋".join(f"{KIND_NAME.get(k, k)} {v} 题" for k, v in rem.items() if v),
                          "jd_count": s["jd_count"], "testable": att.skill_question_count(conn, code) > 0, "locked": bool(lock), "needs": lock, "started": r < n})
    # 暫無正式題的排後（2026-12-13，如路線 D）；先做已開始的，再按層級、招聘需求從多到少；前置未點亮的排後
    steps.sort(key=lambda x: (not x["recheck"], x["locked"], not x["testable"], not x["started"], x["tier"], -x["jd_count"], x["code"]))

    nxt, q = None, None
    cur = next((s for s in steps if s["code"] == a["skill_code"]), None)
    if a["status"] in ("submitted", "expired") and a["passed"] is False:  # 沒過：先補這項
        q = quota.status(conn, user_id, a["skill_code"])
        nxt = {"kind": "retry", "code": a["skill_code"], "name": nodes[a["skill_code"]]["name"] if a["skill_code"] in nodes else a["skill_code"],
               "allowed": q["allowed"], "next_at": q["next_at"], "reason": q["reason"]}
    else:
        order = ([cur] if cur else []) + [s for s in steps if s is not cur]
        for s in order[:6]:
            if s["locked"]:
                continue
            if s["recheck"]:  # M17-12：到技能詳情頁開始複核，不佔次數
                nxt = {"kind": "go", "code": s["code"], "name": s["name"], "text": s["text"], "allowed": True, "next_at": None, "reason": None}
                break
            q = quota.status(conn, user_id, s["code"])
            if q["allowed"] or q["reason_code"] == "daily":
                nxt = {"kind": "go", "code": s["code"], "name": s["name"], "text": s["text"] if s["testable"] else "先做练习，正式考试准备中", "allowed": q["allowed"],
                       "next_at": q["next_at"], "reason": q["reason"]}
                break
    left = total - done
    return {"route": route, "route_name": tree["route_name"], "region_name": tree["region_name"], "tree": tree, "skill_code": a["skill_code"],
            "goal": {"custom": custom, "codes": sorted(want), "n_skills": len(want), "n_done": len(want) - len(steps)},
            "progress": {"total": total, "done": done, "before": done_before, "left": left,
                         "pct": round(100 * done / total) if total else 0, "pct_before": round(100 * done_before / total) if total else 0,
                         "min_days": math.ceil(left / quota.DAY_TOTAL)},
            "steps": steps, "next": nxt}
