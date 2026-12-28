# 用途：M3-4 狀態階梯更新與結果頁報告（2026-12-01）。
#       PRD 4.5 F-STA：未開始 → 已過 1 題 → 平台初評（過 2 道不同題目，F-TST-2）→ 平台驗證 → 僱主確認。
#       ① recompute：按用戶已通過的「不同題目」重算平台來源的階段；只在 未開始／已過 1 題／平台初評 三級之間變動，
#          已到平台驗證或僱主確認的不降級（那兩級由 M6 同行評審、wylao 接入寫入）。
#          2026-12-12 M15-0d：作品題由平台管理員代評通過且已到平台初評 → 直接升平台驗證（與同行評審同效）。
#          平台初評的保守口徑：通過題數 ≥ 2 且滿足該技能驗證組合（如「微驗證 1＋作品驗證 1」需各類題數都夠）；
#          作品驗證在 M4 上線前，組合含作品題的技能最多到「已過 1 題」（已記待確認）。
#       ② report：交卷或作廢後的結果頁內容（F-TST-8）：是否通過、各項評分、漏掉的問題和原因（只給位置描述，
#          不給標註座標）、下一題可做時間、按弱項推薦學習方向（M5 學習鏈接上線前只給選題方向）、階梯變化。
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import Skill, TestAttempt, UserSkillStatus
from .skill_seed import STAGES

STAGE_NAME = dict(STAGES)
PLATFORM_STAGES = ("not_started", "passed_1", "platform_initial")  # 本模塊可寫的階段；更高階段不降級
WEAK_RATIO = 0.8  # 某類問題找到比例低於此值算弱項


def passed_counts(conn: Connection, user_id: int, skill_code: str) -> dict[str, int]:
    """該用戶在該技能上已通過的不同題目數，按題類（micro／work）分。"""
    rows = conn.execute(select(TestAttempt.kind, func.count(func.distinct(TestAttempt.question_id)))
                        .where(TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code,
                               TestAttempt.status == "submitted", TestAttempt.passed.is_(True))
                        .group_by(TestAttempt.kind)).all()
    return {k: int(n) for k, n in rows}


HANDS_ON_MIN = 3  # 該技能至少有幾道非選擇題正式題，「必須動手」的要求才生效（題太少時用戶一旦沒過就無題可考）


def hands_on_lack(conn: Connection, user_id: int, skill_code: str) -> int:
    """M17-12（2026-12-13 用戶同意）：選擇題只證明「懂」，到平台初評須另過 1 道非選擇題。還差返回 1，不差或要求未生效返回 0。
    M19-7：三類各過一道的技能返回還差的題型數。"""
    from . import attempts  # 延遲導入，避免循環

    t = triad_lack(conn, user_id, skill_code)
    if t:
        return len(t)
    if conn.execute(select(TestAttempt.id).where(
            TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code, TestAttempt.status == "submitted",
            TestAttempt.passed.is_(True), TestAttempt.qtype != "choice").limit(1)).first():
        return 0
    return int(attempts.skill_question_count(conn, skill_code, hands_on=True) >= HANDS_ON_MIN)


# M19-7（2026-12-21）：拍實物的技能三類題各過一道才到平台初評（協作題和動手題都算 work，不另分會讓動手題被跳過）
TRIAD = ("mcp_task", "live_task", "choice")
TRIAD_NAME = {"mcp_task": "协作题", "live_task": "动手题", "choice": "选择题"}


def triad_skills() -> set[str]:
    """要三類各過一道的技能：路線 E 拍實物的 5 項（路線 C 改造時加進來）。"""
    from .live_ops import HANDS  # 延遲導入

    return set(HANDS)


def triad_lack(conn: Connection, user_id: int, skill_code: str) -> list[str]:
    """還沒通過的題型（按 TRIAD 順序）；不在名單或可下發題型不足兩類時返回空表。"""
    if skill_code not in triad_skills():
        return []
    from . import attempts  # 延遲導入，避免循環

    have = [t for t in TRIAD if attempts.skill_qtype_count(conn, skill_code, t)]
    if len(have) < 2:
        return []
    passed = set(conn.execute(select(TestAttempt.qtype).where(
        TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code, TestAttempt.status == "submitted",
        TestAttempt.passed.is_(True))).scalars())
    return [t for t in have if t not in passed]


def platform_stage(counts: dict[str, int], combo: list, lack: int = 0) -> str:
    """按已通過題數和驗證組合算平台來源階段（純函數）；lack＝還差的動手題數（hands_on_lack）。"""
    total = sum(counts.values())
    if total <= 0:
        return "not_started"
    need = {}
    for c in combo or []:
        if isinstance(c, dict) and c.get("kind"):
            need[c["kind"]] = need.get(c["kind"], 0) + int(c.get("count") or 0)
    combo_ok = all(counts.get(k, 0) >= n for k, n in need.items())
    if total >= 2 and combo_ok and not lack:
        return "platform_initial"
    return "passed_1"


def admin_reviewed(conn: Connection, user_id: int, skill_code: str) -> bool:
    """是否有經平台管理員評審通過的作品題（M15-0d：管理員代評與同行評審同效）。"""
    return conn.execute(select(TestAttempt.id).where(
        TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code, TestAttempt.kind == "work",
        TestAttempt.status == "submitted", TestAttempt.passed.is_(True),
        TestAttempt.result["review"]["reviewer_type"].as_string() == "admin").limit(1)).first() is not None


def recompute(conn: Connection, user_id: int, skill_code: str) -> dict:
    """重算並保存該用戶該技能的階段；返回 {before, after, upgraded, passed_count}。保留 in_goal 等其他字段。"""
    from . import rechecks  # M17-12：非選擇題通過 → 複核通過並恢復原階段

    rechecked = rechecks.on_pass(conn, user_id, skill_code)
    combo = conn.execute(select(Skill.verify_combo).where(Skill.code == skill_code)).scalar_one_or_none() or []
    counts = passed_counts(conn, user_id, skill_code)
    total = sum(counts.values())
    cur = conn.execute(select(UserSkillStatus.stage, UserSkillStatus.passed_count)
                       .where(UserSkillStatus.user_id == user_id, UserSkillStatus.skill_code == skill_code)
                       .with_for_update()).first()
    before = cur.stage if cur else "not_started"
    new = platform_stage(counts, combo, hands_on_lack(conn, user_id, skill_code))
    if rechecks.held(conn, user_id, skill_code):
        new = "passed_1"  # 待重新驗證期間不升
    elif before == "platform_initial":
        new = "platform_initial"  # 動手要求生效前已達到的不收回
    after = before if before not in PLATFORM_STAGES else new  # 更高階段不動
    vals = {"stage": after, "passed_count": total}
    if after != before:
        vals["stage_at"] = datetime.now(timezone.utc)
    if cur is None and after == "not_started" and total == 0:
        pass  # 沒有通過記錄也沒有狀態行：不建空行
    else:
        stmt = insert(UserSkillStatus).values(user_id=user_id, skill_code=skill_code, **vals)
        conn.execute(stmt.on_conflict_do_update(index_elements=[UserSkillStatus.user_id, UserSkillStatus.skill_code],
                                                set_={**vals, "updated_at": func.now()}))
    if after == "platform_initial" and admin_reviewed(conn, user_id, skill_code):
        # M15-0d（2026-12-12 用戶定）：初期由平台管理員代評，通過即與同行評審同效，升「平台驗證」（不論作品題與微驗證先後）
        from . import peer_review  # 延遲導入，避免循環

        after = peer_review._to_verified(conn, user_id, skill_code, {"after": after})["after"]
    order = [c for c, _ in STAGES]
    return {"rechecked": rechecked, "before": before, "before_name": STAGE_NAME.get(before, before), "after": after,
            "after_name": STAGE_NAME.get(after, after), "upgraded": order.index(after) > order.index(before),
            "passed_count": total, "counts": counts, "combo": combo}


# ---------------- 結果頁報告 ----------------

def where_text(box, t=None) -> str:
    """把標註框 [x,y,w,h]（相對值）換成「畫面左上」之類的位置描述；視頻附秒數。不外露座標。"""
    pos = ""
    if isinstance(box, (list, tuple)) and len(box) == 4:
        cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
        v = "上" if cy < 1 / 3 else ("下" if cy > 2 / 3 else "")
        h = "左" if cx < 1 / 3 else ("右" if cx > 2 / 3 else "")
        if v and h:
            pos = f"画面{h}{v}"  # 左上、右下…
        elif h:
            pos = f"画面{h}侧"
        elif v:
            pos = f"画面{v}部"
        else:
            pos = "画面中间"
    if isinstance(t, (list, tuple)) and len(t) == 2:
        pos += f"（约第 {t[0]:g}–{t[1]:g} 秒）"
    elif isinstance(t, (int, float)):
        pos += f"（约第 {t:g} 秒）"
    return pos


def weak_categories(result: dict) -> list[dict]:
    """弱項：找到比例 < 80% 或有選錯類型的問題類別，按找到比例升序。"""
    wrong: dict[str, int] = {}
    for it in result.get("items") or []:
        for w in it.get("wrong_category") or []:
            wrong[w["truth"]] = wrong.get(w["truth"], 0) + 1
    out = []
    for name, c in (result.get("by_category") or {}).items():
        ratio = c["found"] / c["total"] if c["total"] else 1.0
        if ratio < WEAK_RATIO or wrong.get(name):
            out.append({"category": name, "found": c["found"], "total": c["total"], "wrong_type": wrong.get(name, 0)})
    out.sort(key=lambda x: (x["found"] / x["total"] if x["total"] else 1.0, -x["wrong_type"]))
    return out


def _peer_pending(conn: Connection, skill_code: str, stage: str) -> dict | None:
    from . import reviewers  # 延遲導入，避免循環

    return reviewers.peer_pending(conn, skill_code, stage)


def report(conn: Connection, attempt: dict) -> dict | None:
    """已結束答題的結果頁內容（作答中返回 None）。"""
    if attempt["status"] not in ("submitted", "expired", "void"):
        return None
    from . import quota  # 延遲導入：quota 依賴 attempts

    res = attempt.get("result") or {}
    missed, false_marks = [], []
    for it in res.get("items") or []:
        for m in it.get("missed") or []:
            missed.append({"item_no": it["item_no"], "category": m["category"], "where": where_text(m.get("box"), m.get("t")),
                           "reason": (m.get("note") or "").strip() or None})
        for f in it.get("false_marks") or []:
            false_marks.append({"item_no": it["item_no"], "category": f.get("category"),
                                "where": where_text([f.get("x", 0.5), f.get("y", 0.5), 0, 0], f.get("t"))})
    q = quota.status(conn, attempt["user_id"], attempt["skill_code"])
    topics = conn.execute(select(Skill.learn_topics).where(Skill.code == attempt["skill_code"])).scalar_one_or_none() or []
    st = conn.execute(select(UserSkillStatus.stage, UserSkillStatus.passed_count)
                      .where(UserSkillStatus.user_id == attempt["user_id"],
                             UserSkillStatus.skill_code == attempt["skill_code"])).first()
    stage = st.stage if st else "not_started"
    weak = weak_categories(res) if attempt["status"] == "submitted" else []
    return {
        "missed": missed, "false_marks": false_marks,
        "weak": weak,
        "learn": {"topics": list(topics), "links": [],  # M5 學習鏈接上線後按弱項給視頻
                  "note": "技能详情页有学习视频推荐，可按上面的方向挑选"},
        "next": {"allowed": q["allowed"], "next_at": q["next_at"], "reason": q["reason"]},
        "stage": {"code": stage, "name": STAGE_NAME.get(stage, stage), "passed_count": st.passed_count if st else 0,
                  "change": res.get("stage_change"),  # 交卷當時的階梯變化（finish 寫入）
                  "peer_pending": _peer_pending(conn, attempt["skill_code"], stage)},  # M6-6：F-REV-7「待同行」
        "stages": [{"code": c, "name": n} for c, n in STAGES],
    }
