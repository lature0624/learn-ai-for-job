# 用途：M17-12 技能複核與進階佐證（2026-12-13，用戶同意「選擇題定位」規則的第 3 條）。
#       觸發：① 進階考試（第一級及以上）中，同一項基礎技能的小題在 2 道不同的考題上答錯（未答、超時不算）；
#             ② 僱主回寫某項技能「未達到／不勝任」。兩者都只請用戶再做一道模擬操作，不直接判不達標，更不標「不誠信」。
#       結果：通過 → 恢復正常，記「已複核」；沒通過 → 退回「待重新驗證」（階段降到已過 1 題），隔 24 小時可再做，通過即恢復原階段。
#       沒有模擬操作題的技能：只記錄，不影響任何展示（_ready 為假），等模擬題上線後才生效；期間用作品等非選擇題通過也算複核通過。
#       展示：本人看到「待复核／待重新验证」和原因；僱主只看到「验证更新中」，看不到原因。複核作答不佔測試次數。
#       進階佐證：用非選擇題通過了進階技能 → 給對應的基礎技能加一條「進階技能佐證」。
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import Question, Skill, SkillRecheck, TestAttempt, UserSkillStatus

LINKS_FILE = Path(__file__).parent / "seed_data" / "basic_links.json"  # 進階選擇題小題題幹 → 所考的基礎技能
WRONG_EXAMS = 2          # 同一基礎技能在幾道不同考題上出錯才觸發
COOLDOWN_H = 24          # 複核沒通過後的間隔
NOTE_MAX = 300
NEGATIVE = ("not_met", "not_competent")
REASON_TEXT = {"advanced": "你在进阶考试中，有两道不同的题都答错了这项基础能力的内容",
               "employer": "有雇主在面试或入职回访中反馈，这项技能和验证结果不一致"}
LABEL = {"open": "待复核", "failed": "待重新验证"}
EMPLOYER_LABEL = "验证更新中"
# 進階技能 → 它實際用到的基礎技能（技能表的前置關係之外，人工補充）
EXTRA_BASICS = {"A1-2": ("A0-2",), "B1-1": ("B0-3",), "B1-2": ("B0-1", "B0-2")}


class RecheckError(Exception):
    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _now() -> datetime:
    from .attempts import now

    return now()


def _iso(v):
    return v.astimezone(timezone.utc).isoformat() if v else None


@lru_cache(maxsize=1)
def basic_links() -> dict[str, str]:
    return json.loads(LINKS_FILE.read_text(encoding="utf-8")) if LINKS_FILE.exists() else {}


# ---------------- 題目 ----------------

def sim_questions(conn: Connection, skill_code: str) -> list[int]:
    """該技能可用於複核的模擬操作題（參數按作答派生，同一道題可重做）。"""
    return list(conn.execute(select(Question.id).where(
        Question.skill_code == skill_code, Question.qtype == "sim_task", Question.status == "approved",
        Question.practice_only.is_(False)).order_by(Question.id)).scalars())


def _ready(conn: Connection, codes) -> set[str]:
    return set(conn.execute(select(Question.skill_code).distinct().where(
        Question.skill_code.in_(list(codes)), Question.qtype == "sim_task", Question.status == "approved",
        Question.practice_only.is_(False))).scalars())


# ---------------- 讀取 ----------------

def active(conn: Connection, user_id: int) -> dict[str, dict]:
    """本人生效中的複核：{技能: {id, status, label, reason, note, can_start, next_at}}；沒有模擬題的技能不返回。"""
    rows = conn.execute(select(SkillRecheck.__table__).where(SkillRecheck.user_id == user_id, SkillRecheck.status != "passed")).all()
    if not rows:
        return {}
    ready = _ready(conn, [r.skill_code for r in rows])
    out = {}
    for r in rows:
        if r.skill_code not in ready:
            continue
        nxt = None
        if r.status == "failed":
            last = conn.execute(select(func.max(TestAttempt.finished_at)).where(TestAttempt.recheck_id == r.id)).scalar()
            if last and last + timedelta(hours=COOLDOWN_H) > _now():
                nxt = last + timedelta(hours=COOLDOWN_H)
        out[r.skill_code] = {
            "id": r.id, "status": r.status, "label": LABEL[r.status], "reason": REASON_TEXT[r.reason], "note": r.note,
            "can_start": nxt is None, "next_at": _iso(nxt),
            "text": ("做一道几分钟的模拟操作就能恢复，不占测试次数。" if r.status == "open"
                     else "上次复核没有通过。补学后再做一道模拟操作，通过即恢复原来的状态。")}
    return out


def passed_codes(conn: Connection, user_id: int) -> set[str]:
    """最近一次複核已通過、且現在沒有未結束複核的技能（正面展示「已複核」）。"""
    rows = conn.execute(select(SkillRecheck.skill_code, SkillRecheck.status).where(SkillRecheck.user_id == user_id)).all()
    return {c for c, s in rows if s == "passed"} - {c for c, s in rows if s != "passed"}


def advanced_proof(conn: Connection, user_id: int) -> dict[str, list[str]]:
    """基礎技能 → 已用非選擇題通過的進階技能名稱。"""
    rows = conn.execute(select(Skill.code, Skill.name, Skill.prereqs).distinct().join(TestAttempt, TestAttempt.skill_code == Skill.code)
                        .where(TestAttempt.user_id == user_id, TestAttempt.status == "submitted", TestAttempt.passed.is_(True),
                               TestAttempt.qtype != "choice").order_by(Skill.code)).all()
    out: dict[str, list[str]] = {}
    for r in rows:
        for b in dict.fromkeys([*(r.prereqs or []), *EXTRA_BASICS.get(r.code, ())]):
            out.setdefault(b, []).append(r.name)
    return out


# ---------------- 觸發 ----------------

def _open(conn: Connection, user_id: int, skill_code: str, reason: str, evidence: dict) -> bool:
    """開一條複核；用戶在該技能還沒有任何通過記錄、或已有未結束的複核 → 不開。"""
    stage = conn.execute(select(UserSkillStatus.stage).where(UserSkillStatus.user_id == user_id,
                                                             UserSkillStatus.skill_code == skill_code)).scalar()
    if stage in (None, "not_started"):
        return False
    r = conn.execute(insert(SkillRecheck).values(user_id=user_id, skill_code=skill_code, reason=reason, prior_stage=stage,
                                                 evidence=evidence, opened_at=_now()).on_conflict_do_nothing().returning(SkillRecheck.id)).first()
    if r:
        _audit(conn, "recheck.open", f"recheck:{r.id}", {"skill": skill_code, "reason": reason})
    return bool(r)


def on_employer(conn: Connection, user_id: int, skill_code: str, result: str, kind: str) -> bool:
    """僱主回寫：否定結果才觸發；「沒有考察」和正面結果不觸發。"""
    return result in NEGATIVE and _open(conn, user_id, skill_code, "employer", {"kind": kind, "result": result})


def on_advanced(conn: Connection, user_id: int, skill_code: str) -> list[str]:
    """進階選擇題交卷後調用：統計上次複核之後，每項基礎技能在幾道不同考題上答錯，夠數就觸發。返回新觸發的技能。"""
    links = basic_links()
    if skill_code[1:2] == "0" or not links:  # 基本功考試不觸發
        return []
    since = dict(conn.execute(select(SkillRecheck.skill_code, func.max(SkillRecheck.closed_at))
                              .where(SkillRecheck.user_id == user_id).group_by(SkillRecheck.skill_code)).all())
    wrong: dict[str, dict[int, int]] = {}
    for a in conn.execute(select(TestAttempt.question_id, TestAttempt.finished_at, TestAttempt.result, Question.content)
                          .join(Question, Question.id == TestAttempt.question_id)
                          .where(TestAttempt.user_id == user_id, TestAttempt.qtype == "choice", TestAttempt.status == "submitted",
                                 func.substr(TestAttempt.skill_code, 2, 1) != "0")):
        for it, r in zip((a.content or {}).get("items") or [], (a.result or {}).get("choice_items") or []):
            b = links.get(it.get("q", ""))
            if not b or r.get("correct") or not r.get("mine"):  # 沒答或超時不算「答錯」
                continue
            if since.get(b) and a.finished_at <= since[b]:
                continue
            wrong.setdefault(b, {})[a.question_id] = 1
    return [b for b, qs in sorted(wrong.items())
            if len(qs) >= WRONG_EXAMS and _open(conn, user_id, b, "advanced", {"questions": sorted(qs)})]


# ---------------- 做複核 ----------------

def attempt_for(conn: Connection, user_id: int, skill_code: str) -> int:
    """開始複核前的檢查：返回複核 id；不能做時拋 TestError。"""
    from .attempts import TestError

    r = active(conn, user_id).get(skill_code)
    if r is None:
        raise TestError(409, "这项技能现在不需要复核")
    if not r["can_start"]:
        raise TestError(429, f"上次复核未通过，需间隔 {COOLDOWN_H} 小时才能再做")
    return r["id"]


def on_pass(conn: Connection, user_id: int, skill_code: str) -> bool:
    """該技能有一次通過時調用（progress.recompute）：複核開始後有非選擇題通過 → 複核通過；曾退回的恢復原階段。"""
    r = conn.execute(select(SkillRecheck.__table__).where(SkillRecheck.user_id == user_id, SkillRecheck.skill_code == skill_code,
                                                          SkillRecheck.status != "passed").with_for_update()).first()
    if r is None:
        return False
    ok = conn.execute(select(TestAttempt.id).where(
        TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code, TestAttempt.status == "submitted",
        TestAttempt.passed.is_(True), TestAttempt.qtype != "choice", TestAttempt.started_at >= r.opened_at).limit(1)).first()
    if not ok:
        return False
    _close(conn, r, "test")
    return True


def _close(conn: Connection, r, by: str) -> None:
    conn.execute(update(SkillRecheck).where(SkillRecheck.id == r.id).values(status="passed", closed_by=by, closed_at=_now()))
    if r.status == "failed":  # 恢復觸發前的階段
        conn.execute(update(UserSkillStatus).where(UserSkillStatus.user_id == r.user_id, UserSkillStatus.skill_code == r.skill_code,
                                                   UserSkillStatus.stage.in_(("not_started", "passed_1")))
                     .values(stage=r.prior_stage, updated_at=func.now()))


def on_fail(conn: Connection, recheck_id: int | None) -> None:
    """複核作答沒通過：退回「待重新驗證」（階段降到已過 1 題，原階段記在 prior_stage）。"""
    if not recheck_id:
        return
    r = conn.execute(select(SkillRecheck.__table__).where(SkillRecheck.id == recheck_id, SkillRecheck.status == "open")
                     .with_for_update()).first()
    if r is None:
        return
    cur = conn.execute(select(UserSkillStatus.stage).where(UserSkillStatus.user_id == r.user_id,
                                                           UserSkillStatus.skill_code == r.skill_code)).scalar()
    conn.execute(update(SkillRecheck).where(SkillRecheck.id == r.id).values(status="failed", prior_stage=cur or r.prior_stage))
    conn.execute(update(UserSkillStatus).where(UserSkillStatus.user_id == r.user_id, UserSkillStatus.skill_code == r.skill_code)
                 .values(stage="passed_1", updated_at=func.now()))


def held(conn: Connection, user_id: int, skill_code: str) -> bool:
    """是否處於「待重新驗證」：期間重算階梯不得升回（選擇題通過不能代替複核）。"""
    return conn.execute(select(SkillRecheck.id).where(SkillRecheck.user_id == user_id, SkillRecheck.skill_code == skill_code,
                                                      SkillRecheck.status == "failed")).first() is not None


def set_note(conn: Connection, user_id: int, rid: int, text: str) -> dict:
    """用戶說明情況；平台管理員在後台查看，認為成立可直接免複核。"""
    text = (text or "").strip()
    if not text or len(text) > NOTE_MAX:
        raise RecheckError(400, "bad_note", f"说明需为 1–{NOTE_MAX} 字")
    n = conn.execute(update(SkillRecheck).where(SkillRecheck.id == rid, SkillRecheck.user_id == user_id, SkillRecheck.status != "passed")
                     .values(note=text)).rowcount
    if not n:
        raise RecheckError(404, "not_found", "没有进行中的复核")
    return {"id": rid, "note": text}


# ---------------- 後台 ----------------

def admin_list(conn: Connection) -> list[dict]:
    """未結束的複核；有用戶說明的在前。"""
    rows = conn.execute(select(*SkillRecheck.__table__.c, Skill.name.label("skill_name")).join(Skill, Skill.code == SkillRecheck.skill_code)
                        .where(SkillRecheck.status != "passed").order_by((SkillRecheck.note == "").asc(), SkillRecheck.id).limit(200)).all()
    ready = _ready(conn, {r.skill_code for r in rows} or {""})
    return [{"id": r.id, "user_id": r.user_id, "skill_code": r.skill_code, "skill_name": r.skill_name, "reason": r.reason, "status": r.status,
             "evidence": r.evidence, "note": r.note, "effective": r.skill_code in ready, "opened_at": _iso(r.opened_at)} for r in rows]


def admin_waive(conn: Connection, rid: int, actor: str, ip: str = "") -> dict:
    """說明成立：免複核，恢復原狀態。"""
    r = conn.execute(select(SkillRecheck.__table__).where(SkillRecheck.id == rid, SkillRecheck.status != "passed").with_for_update()).first()
    if r is None:
        raise RecheckError(404, "not_found", "沒有這條未結束的複核")
    _close(conn, r, "admin")
    _audit(conn, "recheck.waive", f"recheck:{rid}", {"skill": r.skill_code}, actor, ip)
    return {"id": rid, "status": "passed"}


def _audit(conn: Connection, action: str, target: str, detail: dict, actor: str = "system", ip: str = "") -> None:
    from .qbank import audit

    audit(conn, actor, action, target, detail, ip)
