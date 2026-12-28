# 用途：M3-2c 答題流程（2026-12-01）。PRD 4.4：微驗證限時、不可返回修改；F-TST-8／9 找錯題評分。
#       ① 開題：從該技能「已審核通過＋題圖就緒」且用戶沒做過的題目中隨機選一題（F-TST-1 每人不同）；
#          同一時間只能有一道作答中的題（同技能重複開題＝續做原題）。
#       ② 下發：只給題幹、類別、項數、當前項的媒體（短時簽名鏈接）；絕不下發標註、出題方案、生成提示詞。
#       ③ 逐項作答：只能答「當前項」，答完即鎖定、跳下一項（不可返回修改）；最後一項答完自動交卷。
#       ④ 交卷：可提前交卷，未答項視為「沒圈任何點」；用 finderr.score 評分並落庫。
#       ⑤ 超時：截止時間＝開題時間＋限時；另給 GRACE_SEC 網絡寬限；超過即作廢（status=expired、不評分、記未通過）。
#       測試次數規則（每週 2 道等）在 M3-3 做，開題處預留 quota_check 掛點。
#       M4-1b（2026-12-01）寫提示詞題（prompt_gen）：下發題幹＋簡報（不含評分檢查點）；作答中可題內出圖（testgen）；
#          交卷＝提交最終提示詞＋選定 1 張已生成的圖；機器檢查不過即未通過，通過則「待 AI 評分」（M4-4 評分後寫 passed）。
#          開題受 TEST_PROMPT_GEN_OPEN 開關控制（AI 評分上線前默認關閉）。
#       M4-3（2026-12-01）作品驗證題（kind=work，qtype=work_brief）：48 小時窗口（模板 time_limit_sec），可分多次上傳、
#          自動保存（uploads.py）；交卷走機器檢查→待 AI 評分。開題受 TEST_WORK_OPEN 開關控制（默認關）。
#          同一時間「微驗證」和「作品驗證」各最多一道作答中（作品題 48 小時，不擋其他技能的微驗證）。
#       M8-6（2026-12-02）每月挑戰用的題（monthly_challenges.question_id）不進普通抽題，只能從挑戰參加。
#       M4-6（2026-12-01）作品題改為 AI 預檢＋人工評審決定通過（review.py）；下發結果去掉預檢和評審人身份。
#       M11-6（2026-12-06）規格題（qtype=hwfile）：上傳、入隊、worker 判分見 hw_attempts.py；開關 TEST_HWFILE_OPEN（默認關）。
#       M11-7（2026-12-07）實物現場題（qtype=live_task，kind=work）：本次參數＋挑戰碼見 live_task.py；上傳、交卷、AI 初判、
#          評審沿用作品題；開題受 TEST_LIVE_OPEN 控制（默認關）。
#       M11-5（2026-12-06）固件題（qtype=firmware）：試運行、交卷判分見 fw_attempts.py；開題受 TEST_FIRMWARE_OPEN 控制（默認關）。
from __future__ import annotations

import hashlib
import hmac
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.engine import Connection

from . import budget, finderr, progress, zh
from .config import get_settings
from .models import MonthlyChallenge, Question, QuestionMedia, QuestionTemplate, TestAttempt

GRACE_SEC = 10  # 網絡延遲寬限（秒）：截止後 10 秒內到達的作答仍接受
SUPPORTED_QTYPES = ("find_errors", "choice", "sim_task", "mcp_task")  # 始終開放的題型（choice 只出 practice_only=False 的正式題，見 choice_attempts）；寫提示詞題按開關加入（見 supported_qtypes）
FINAL_PROMPT_MAX = 1000


def supported_qtypes() -> tuple[str, ...]:
    """當前可開題的題型：找錯題＋（開關打開時）寫提示詞題、作品題。
    2026-12-13：DeepSeek 欠費時不開寫提示詞題——切題判斷不可用就生成不了圖，而交卷必須選 1 張生成圖，用戶只能等超時作廢。"""
    st = get_settings()
    return (SUPPORTED_QTYPES + (("prompt_gen",) if prompt_gen_open() else ())
            + (("work_brief",) if st.TEST_WORK_OPEN else ())
            + (("firmware",) if st.TEST_FIRMWARE_OPEN else ())
            + (("hwfile",) if st.TEST_HWFILE_OPEN else ())
            + (("live_task",) if st.TEST_LIVE_OPEN else ()))


def prompt_gen_open() -> bool:
    """寫提示詞題當前是否可開題：開關打開且文字模型可用。"""
    return get_settings().TEST_PROMPT_GEN_OPEN and not budget.llm_down()


def prompt_gen_paused(conn: Connection, skill_code: str) -> bool:
    """該技能有正式的寫提示詞題，但因文字模型欠費暫停開題（技能頁據此說明）。"""
    if not get_settings().TEST_PROMPT_GEN_OPEN or prompt_gen_open():
        return False
    return conn.execute(select(Question.id).where(Question.skill_code == skill_code, Question.qtype == "prompt_gen",
                                                  Question.status == "approved", Question.practice_only.is_(False))
                        .limit(1)).first() is not None


def open_kinds() -> tuple[str, ...]:
    """當前可開題的題類：微驗證＋（作品題或現場題開關打開時）作品驗證。"""
    st = get_settings()
    return ("micro", "work") if st.TEST_WORK_OPEN or st.TEST_LIVE_OPEN else ("micro",)


class TestError(Exception):
    """答題流程錯誤；code 對應 HTTP 狀態。"""

    __test__ = False

    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code = code
        self.msg = msg


def now() -> datetime:
    """當前 UTC 時間（測試可替換）。"""
    return datetime.now(timezone.utc)


# ---------------- 平台故障作廢（2026-12-13，M15-10） ----------------

VOID_REASON = "AI 服务暂停，本题无法生成图片。本次作答不计次数，也不影响重测"


def _void_outage(conn: Connection, *cond) -> int:
    """文字模型欠費期間，把符合條件、仍在作答、且沒有任何已生成圖片可交的寫提示詞題記為 void：
    不算未通過、不佔次數（quota 不計 void）、不觸發重測間隔。已有圖片的可以照常交卷，不在此列。"""
    if not budget.llm_down():
        return 0
    from .models import TestGeneration

    has_img = select(TestGeneration.id).where(TestGeneration.attempt_id == TestAttempt.id, TestGeneration.kind == "image",
                                              TestGeneration.status == "done").exists()
    r = conn.execute(update(TestAttempt).where(TestAttempt.status == "active", TestAttempt.qtype == "prompt_gen", ~has_img, *cond)
                     .values(status="void", finished_at=now(), passed=None, result={"void": "llm_down"})
                     .execution_options(synchronize_session=False))
    return r.rowcount or 0


# ---------------- 選題與開題 ----------------

# 測試隔離（2026-12-01）：pytest 與線上共用數據庫，conftest 把線上已上架真題 id 放入此集合，測試選題時排除
EXCLUDE_QIDS: set[int] = set()


def _servable():
    """M11-2 正式抽題條件（延遲導入，避免 baseline→grading→attempts 循環導入）。"""
    from . import baseline

    return baseline.servable_cond()


def candidate_questions(conn: Connection, user_id: int, skill_code: str,
                        kinds: tuple[str, ...] | None = None) -> list[int]:
    """可下發給該用戶的題目 id：已通過審核、題圖就緒（需題圖時）、題類和題型已開放、該用戶未做過。"""
    done = select(TestAttempt.question_id).where(TestAttempt.user_id == user_id)
    q = (select(Question.id).join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
         .where(Question.skill_code == skill_code, Question.status == "approved",
                Question.kind.in_(kinds if kinds is not None else open_kinds()),
                Question.qtype.in_(supported_qtypes()), QuestionTemplate.active.is_(True),
                (QuestionTemplate.needs_media.is_(False)) | (Question.media_status == "ready"),
                Question.id.not_in(done)))
    q = q.where(Question.id.not_in(select(MonthlyChallenge.question_id)))  # M8-6：挑戰用的題不進普通抽題
    q = q.where(_servable())  # M11-2：練習題不進正式抽題；找錯題須已跑純 AI 基線
    if EXCLUDE_QIDS:
        q = q.where(Question.id.not_in(EXCLUDE_QIDS))
    return list(conn.execute(q.order_by(Question.id)).scalars())


def skill_question_count(conn: Connection, skill_code: str, hands_on: bool = False) -> int:
    """該技能可下發的題目數（不按用戶過濾），用於技能詳情的測試入口是否可用；hands_on＝只數非選擇題（M17-12）。"""
    q = (select(func.count(Question.id)).join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
         .where(Question.skill_code == skill_code, Question.status == "approved", Question.kind.in_(open_kinds()),
                Question.qtype.in_(supported_qtypes()), QuestionTemplate.active.is_(True),
                (QuestionTemplate.needs_media.is_(False)) | (Question.media_status == "ready"),
                Question.id.not_in(select(MonthlyChallenge.question_id)), _servable()))
    if hands_on:
        q = q.where(Question.qtype != "choice")
    if EXCLUDE_QIDS:
        q = q.where(Question.id.not_in(EXCLUDE_QIDS))
    return int(conn.execute(q).scalar_one())


def skill_qtype_count(conn: Connection, skill_code: str, qtype: str) -> int:
    """該技能某題型可下發的題目數（不按用戶過濾；M19-7 三類各過一道用）。"""
    q = (select(func.count(Question.id)).join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
         .where(Question.skill_code == skill_code, Question.status == "approved", Question.qtype == qtype,
                Question.kind.in_(open_kinds()), Question.qtype.in_(supported_qtypes()), QuestionTemplate.active.is_(True),
                (QuestionTemplate.needs_media.is_(False)) | (Question.media_status == "ready"), _servable()))
    if EXCLUDE_QIDS:
        q = q.where(Question.id.not_in(EXCLUDE_QIDS))
    return int(conn.execute(q).scalar_one())


def expire_stale(conn: Connection, user_id: int | None = None) -> int:
    """把超過截止＋寬限仍在作答中的記錄標為 expired（作廢、未通過）；平台欠費造成的標為 void（不計次）；返回條數。"""
    t = now()
    cond = [TestAttempt.status == "active", TestAttempt.deadline_at + timedelta(seconds=GRACE_SEC) < t]
    if user_id is not None:
        cond.append(TestAttempt.user_id == user_id)
    # M17-12：選擇題開了但沒點「開始」（沒看到任何題目）→ 直接刪除，不算作答也不佔次數
    conn.execute(delete(TestAttempt).where(*cond, TestAttempt.qtype == "choice", ~TestAttempt.answers.has_key("shown_at"))
                 .execution_options(synchronize_session=False))
    voided = _void_outage(conn, *cond)  # M15-10：平台欠費造成的不算用戶超時
    r = conn.execute(update(TestAttempt).where(*cond).values(status="expired", finished_at=t, passed=False))
    from .fw_attempts import recover_stuck  # M11-5：固件題判分中途中斷的記錄

    recover_stuck(conn, user_id)
    from .hw_attempts import recover_stuck as hw_recover  # M11-6：規格題 worker 中斷的記錄

    hw_recover(conn, user_id)
    return (r.rowcount or 0) + voided


def _actives(conn: Connection, user_id: int) -> list[dict]:
    rows = conn.execute(select(TestAttempt.__table__).where(TestAttempt.user_id == user_id, TestAttempt.status == "active")
                        .order_by(TestAttempt.id.desc())).mappings().all()
    return [dict(r) for r in rows]


def progress_triad() -> set[str]:
    """三類各過一道的技能（見 progress.triad_skills）。"""
    from .progress import triad_skills  # 延遲導入，避免循環

    return triad_skills()


def start(conn: Connection, user_id: int, skill_code: str, rng: random.Random | None = None,
          quota_check: Callable[[Connection, int, str], None] | None = None, recheck: bool = False) -> tuple[dict, bool]:
    """開題；返回 (答題記錄, 是否新開)。已有同技能作答中的題＝續做；其他技能有作答中的微驗證 → 409；
    其他技能有作答中的作品題 → 只能開微驗證；無可用題 → 409。"""
    expire_stale(conn, user_id)
    acts = _actives(conn, user_id)
    for act in acts:
        if act["skill_code"] == skill_code:
            return act, False
    busy = {a["kind"]: a for a in acts}
    if "micro" in busy:
        raise TestError(409, f"你有一道 {busy['micro']['skill_code']} 的题还在作答中，请先完成或等待超时")
    kinds = tuple(k for k in open_kinds() if k not in busy)
    rid = None
    if recheck:  # M17-12 複核：只出模擬操作題（參數每次不同，做過的也可再做），不佔測試次數
        from . import quota, rechecks

        quota.lock(conn, user_id)
        rid = rechecks.attempt_for(conn, user_id, skill_code)
    elif quota_check:
        quota_check(conn, user_id, skill_code)  # M3-3：不滿足時拋 TestError(429, ...)
    cands = rechecks.sim_questions(conn, skill_code) if recheck else candidate_questions(conn, user_id, skill_code, kinds)
    if not cands:
        if "work" in busy and candidate_questions(conn, user_id, skill_code):
            raise TestError(409, f"你有一道 {busy['work']['skill_code']} 的作品题还在进行中，完成后才能开新的作品题")
        raise TestError(409, "这项技能暂时没有可用的题目，请稍后再来")
    # M16（2026-12-13）：有操作模擬題時優先出，避免用戶一直只遇到純文字選擇題
    sims = list(conn.execute(select(Question.id).where(Question.id.in_(cands), Question.qtype == "sim_task")).scalars())
    # M16-3：有看圖作答的選擇題（小題帶 images）時，不再出純文字選擇題；作品、找錯等其他題型照常一起抽
    ch = conn.execute(select(Question.id, Question.content.path_exists(cast("$.items[*].images[0]", JSONPATH)).label("pic"))
                      .where(Question.id.in_(cands), Question.qtype == "choice")).all()
    plain = {r.id for r in ch if not r.pic} if any(r.pic for r in ch) else set()
    lives = set(conn.execute(select(Question.id).where(Question.id.in_(cands), Question.qtype == "live_task")).scalars())
    # M17-12e：既有找錯題又有上機題的技能（C0-1），找錯題和選擇題同等：過其中一道就直接出上機題，不再重複考基礎
    errs = set(conn.execute(select(Question.id).where(Question.id.in_(cands), Question.qtype == "find_errors")).scalars()) if lives else set()
    # M17-12：已過一道選擇題的，接下來優先出動手題（單靠選擇題到不了平台初評）
    if len(ch) < len(cands) and conn.execute(select(TestAttempt.id).where(
            TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code, TestAttempt.qtype.in_(("choice", "find_errors") if lives else ("choice",)),
            TestAttempt.passed.is_(True)).limit(1)).first():
        plain = {r.id for r in ch} | errs
        ch = []
    # M17-3b（2026-12-14）：還沒過選擇題時先出選擇題，不直接抽到要錄像的兩小時上機題（不影響沒有選擇題的技能）
    elif ch:
        plain |= lives
    # M19（2026-12-20 用戶定）：MCP 協作題是主方向，有就先出
    mcps = list(conn.execute(select(Question.id).where(Question.id.in_(cands), Question.qtype == "mcp_task")).scalars())
    # 已過協作題、還沒過基礎題的，下一道先出基礎題（平台初評要兩類各一道，不能等 3 道協作題都做完）
    if mcps and ch and set(conn.execute(select(TestAttempt.kind).where(TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code, TestAttempt.passed.is_(True))).scalars()) == {"work"}:
        plain |= set(mcps)
        mcps = []
    # M19-7：三類各過一道的技能，協作題過了就不再出協作題，選擇題過了接著出動手題
    if mcps and skill_code in progress_triad() and conn.execute(select(TestAttempt.id).where(
            TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code, TestAttempt.qtype == "mcp_task",
            TestAttempt.passed.is_(True)).limit(1)).first():
        plain |= set(mcps)
        mcps = []
    # M16-4：兩者都有的技能（B0-4）操作題和看圖題一起抽，看圖題不會被操作題擠掉
    qid = (rng or random.SystemRandom()).choice(mcps if mcps else sims + [r.id for r in ch if r.pic] if sims else [x for x in cands if x not in plain])
    q = conn.execute(select(Question.__table__, QuestionTemplate.time_limit_sec)
                     .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                     .where(Question.id == qid)).mappings().one()
    n_items = len(finderr.truth_items(conn, qid)) if q["qtype"] == "find_errors" else 0
    t = now()
    aid = conn.execute(TestAttempt.__table__.insert().values(
        user_id=user_id, question_id=qid, skill_code=skill_code, kind=q["kind"], qtype=q["qtype"], status="active",
        time_limit_sec=q["time_limit_sec"], started_at=t, deadline_at=t + timedelta(seconds=q["time_limit_sec"]),
        n_items=n_items, current_item=1, answers={}, recheck_id=rid).returning(TestAttempt.id)).scalar_one()
    return get(conn, aid, user_id), True


def get(conn: Connection, attempt_id: int, user_id: int) -> dict:
    """讀自己的答題記錄（順帶處理超時）；不存在或不屬於該用戶 → 404。"""
    expire_stale(conn, user_id)
    r = conn.execute(select(TestAttempt.__table__).where(TestAttempt.id == attempt_id,
                                                         TestAttempt.user_id == user_id)).mappings().first()
    if r is None:
        raise TestError(404, "答题记录不存在")
    return dict(r)


# ---------------- 下發視圖（不含答案） ----------------

def sign_media(attempt_id: int, item_no: int, exp: int) -> str:
    """題圖鏈接簽名（HMAC，密鑰同登錄密鑰）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(key, f"media:{attempt_id}:{item_no}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def media_url(attempt: dict, item_no: int) -> str:
    """當前項題圖的簽名鏈接，有效到截止＋寬限。"""
    exp = int((attempt["deadline_at"] + timedelta(seconds=GRACE_SEC)).timestamp())
    return f"/api/test/media/{attempt['id']}/{item_no}?exp={exp}&sig={sign_media(attempt['id'], item_no, exp)}"


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _public_result(res: dict | None) -> dict | None:
    """交卷後下發的評分：去掉漏掉項的標註座標和說明（結果頁另給位置描述和原因，見 progress.report）。"""
    if not res:
        return res
    items = [{**it, "missed": [{k: v for k, v in m.items() if k not in ("box", "note")} for m in it.get("missed") or []]}
             for it in res.get("items") or []]
    # M4-4b：AI 評分的內部字段（重試次數、模型報錯、模型名、送圖數）不下發；需人工處理只給布爾標記
    out = {k: v for k, v in res.items() if k not in ("ai_tries", "ai_last_error", "live_flags")}
    out["items"] = items
    if res.get("ai"):
        out["ai"] = {k: v for k, v in res["ai"].items() if k not in ("model", "images", "image_model")}
    if "ai_stuck" in res:
        out["ai_stuck"] = bool(res["ai_stuck"])
    # M4-6 作品題：AI 預檢只給評審員，不下發；等待評審期間不顯示 AI 評分狀態；評審結果不含評審人身份
    if "pending_review" in res or "review" in res or "ai_precheck" in res:
        for k in ("ai_precheck", "ai_stuck", "ai"):
            out.pop(k, None)
        out["pending_ai"] = False
        out["pending_review"] = bool(res.get("pending_review"))
        if res.get("review"):
            out["review"] = {k: v for k, v in res["review"].items() if k not in ("reviewer", "overdue")}
    return out


def last_attempt(conn: Connection, user_id: int, skill_code: str) -> dict | None:
    """該用戶在該技能上最近一次已結束的答題（技能詳情「上次结果」入口）。"""
    expire_stale(conn, user_id)
    r = conn.execute(select(TestAttempt.id, TestAttempt.status, TestAttempt.passed, TestAttempt.finished_at)
                     .where(TestAttempt.user_id == user_id, TestAttempt.skill_code == skill_code,
                            TestAttempt.status.in_(("submitted", "expired")))
                     .order_by(TestAttempt.finished_at.desc(), TestAttempt.id.desc())).first()
    # passed 為 None＝已交卷待 AI 評分（寫提示詞題）
    return {"id": r.id, "status": r.status, "passed": None if r.passed is None and r.status == "submitted" else bool(r.passed),
            "finished_at": _iso(r.finished_at)} if r else None


def _ai_policy(qtype: str) -> str:
    from .ai_logs import policy  # 延遲導入：ai_logs→identity_proofs 依賴鏈較長

    return policy(qtype)


def view(conn: Connection, attempt: dict) -> dict:
    """用戶端視圖：作答中只給題幹和當前項媒體；結束後附評分（作廢不評分）。"""
    if attempt["qtype"] == "choice" and attempt["status"] == "active":  # M17-12：當前小題已超時則記未答並換下一題
        from . import choice_attempts

        attempt = choice_attempts.tick(conn, attempt)
    q = conn.execute(select(Question.content, Question.attribution, QuestionTemplate.title)
                     .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                     .where(Question.id == attempt["question_id"])).one()
    remaining = max(0, int((attempt["deadline_at"] - now()).total_seconds()))
    out = {"id": attempt["id"], "skill_code": attempt["skill_code"], "qtype": attempt["qtype"], "title": q.title,
           "stem": (q.content or {}).get("stem", ""), "status": attempt["status"],
           "time_limit_sec": attempt["time_limit_sec"], "started_at": _iso(attempt["started_at"]),
           "deadline_at": _iso(attempt["deadline_at"]), "remaining_sec": remaining if attempt["status"] == "active" else 0,
           "n_items": attempt["n_items"], "answered": len(attempt["answers"] or {}),
           "max_marks_per_item": finderr.MAX_MARKS_PER_ITEM,
           "categories": list(finderr.categories_for(attempt["skill_code"], q.content)),
           "media_type": finderr.media_type_for(attempt["skill_code"]), "current": None, "result": None,
           "recheck": bool(attempt.get("recheck_id")), "ai_policy": _ai_policy(attempt["qtype"])}  # M11-3：題目說明統一寫「可以使用 AI 工具」
    from .cited import public_attribution  # M13-2：引用題出處（作答頁、結果頁都顯示）

    out["attribution"] = public_attribution(q.attribution)
    if attempt["qtype"] == "prompt_gen":
        b = (q.content or {}).get("brief") or {}
        out["brief"] = {k: b.get(k) for k in ("brand", "audience", "must_have", "must_not")}  # 不下發評分檢查點
        out["final"] = (attempt["answers"] or {}).get("final")
    elif attempt["qtype"] == "firmware":
        from . import fw_attempts

        out["firmware"] = fw_attempts.view_extra(conn, attempt)
    elif attempt["qtype"] == "choice":  # M15-4 選擇題正式微驗證
        from . import choice_attempts

        if attempt["status"] == "active":  # M17-12：作答中一次只下發當前一題
            out["choice_run"] = choice_attempts.run_view(attempt, q.content or {})
        else:
            out["choice"] = choice_attempts.view_items(attempt["id"], q.content or {}, choice_attempts.img_exp(attempt))
    elif attempt["qtype"] == "sim_task":  # M16 操作模擬題
        from . import sim_tasks

        out["sim"] = sim_tasks.view_extra(conn, attempt)
    elif attempt["qtype"] == "mcp_task":  # M19 協作題
        from .mcp import tasks as mcp_tasks

        out["mcp"] = mcp_tasks.view_extra(conn, attempt)
    elif attempt["qtype"] == "hwfile":
        from . import hw_attempts

        out["hwfile"] = hw_attempts.view_extra(conn, attempt)
    elif attempt["kind"] == "work":
        from . import uploads  # 延遲導入：uploads 依賴 attempts
        from .models import Skill

        c = uploads.brief_content(attempt["skill_code"], q.content or {})
        out["stem"] = c.get("stem", "")
        b = c.get("brief") or {}
        out["brief"] = {k: b.get(k) for k in ("brand", "audience", "goal", "must_have", "must_not")}
        out["process_required"] = list(c.get("process_required") or [])
        sk = conn.execute(select(Skill.rubric, Skill.needs_desktop).where(Skill.code == attempt["skill_code"])).first()
        out["rubric"] = list(sk.rubric or []) if sk else []  # 評分表公開（PRD 第 9 節「公開評分表」）
        out["needs_desktop"] = bool(sk.needs_desktop) if sk else False
        out["work"] = uploads.listing(conn, attempt)
        if attempt["qtype"] == "live_task":  # M11-7：本次任務參數、挑戰碼、錄像要求、本題評審表
            from . import live_task

            out["live"] = live_task.view_extra(conn, attempt)
            out["rubric"] = out["live"]["rubric"]
    if attempt["status"] == "active" and attempt["current_item"] <= attempt["n_items"]:
        no = attempt["current_item"]
        m = conn.execute(select(QuestionMedia.media_type, QuestionMedia.width, QuestionMedia.height,
                                QuestionMedia.duration_sec).where(QuestionMedia.question_id == attempt["question_id"],
                                                                  QuestionMedia.item_no == no)).one()
        out["current"] = {"item_no": no, "media_type": m.media_type, "width": m.width, "height": m.height,
                          "duration_sec": m.duration_sec, "media_url": media_url(attempt, no)}
        if no < attempt["n_items"]:  # M10-5（PRD 第 10 節「微驗證題圖片預載」）：下一項簽名鏈接，前端後台預取
            out["next_media_url"] = media_url(attempt, no + 1)
    if attempt["status"] == "submitted":
        out["result"] = _public_result(attempt["result"])
        if attempt["qtype"] == "prompt_gen" and (out["result"] or {}).get("pending_ai") and budget.llm_down():
            out["result"]["grading_paused"] = True  # 2026-12-13：欠費期間如實說明評分會延遲
        if attempt.get("kind") == "work" and attempt["qtype"] != "mcp_task":  # M6-5：同行評審未通過可申訴一次
            from . import review_qc
            out["appeal_state"] = review_qc.appeal_state(attempt)
    elif attempt["status"] == "expired":
        out["result"] = {"passed": False, "expired": True, "reason": "超时未交卷，本次作答作废"}
    elif attempt["status"] == "void":
        out["result"] = {"passed": None, "expired": True, "void": True, "reason": VOID_REASON}
    out["report"] = progress.report(conn, attempt)  # M3-4 結果頁（作答中為 None）
    return out


# ---------------- 作答與交卷 ----------------

def _check_open(conn: Connection, attempt: dict) -> None:
    if attempt["status"] == "expired":
        raise TestError(410, "已超时，本次作答作废")
    if attempt["status"] == "void":
        raise TestError(410, "已作废：" + VOID_REASON)
    if attempt["status"] != "active":
        raise TestError(409, "本题已交卷")


def _norm_cat(m, cats: tuple[str, ...]):
    """用戶端顯示簡體類別名；提交時把簡體類別換回存庫的繁體名。"""
    if isinstance(m, dict) and isinstance(m.get("category"), str):
        back = {zh.t2s(c): c for c in cats}
        if m["category"] in back:
            m = {**m, "category": back[m["category"]]}
    return m


def answer_item(conn: Connection, attempt_id: int, user_id: int, item_no: int, marks: list) -> dict:
    """提交當前項的圈點（可為空＝判斷無錯）；只能答當前項，答完鎖定；最後一項答完自動交卷。返回最新記錄。"""
    a = get(conn, attempt_id, user_id)
    _check_open(conn, a)
    if a["qtype"] != "find_errors":
        raise TestError(400, "本题不是逐项作答的题型")
    if item_no != a["current_item"]:
        raise TestError(409, f"只能作答第 {a['current_item']} 项，已答的项不可返回修改")
    cats = finderr.categories_of(conn, a["question_id"])
    marks = [_norm_cat(m, cats) for m in marks]
    errs = finderr.validate_answers({item_no: marks}, {item_no}, finderr.media_type_for(a["skill_code"]), cats)
    if errs:
        raise TestError(400, "；".join(errs))
    answers = dict(a["answers"] or {})
    answers[str(item_no)] = [{k: m[k] for k in ("x", "y", "category", "t") if k in m} for m in marks]
    # 條件更新防止同一項並發重複提交
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active",
                                               TestAttempt.current_item == item_no)
                     .values(answers=answers, current_item=item_no + 1))
    if not r.rowcount:
        raise TestError(409, "该项已提交")
    if item_no >= a["n_items"]:
        return finish(conn, attempt_id, user_id)
    return get(conn, attempt_id, user_id)


def finish(conn: Connection, attempt_id: int, user_id: int) -> dict:
    """交卷評分（可提前交；未答項按未圈點計）；返回最新記錄。"""
    a = get(conn, attempt_id, user_id)
    _check_open(conn, a)
    if a["qtype"] == "prompt_gen":
        if _void_outage(conn, TestAttempt.id == a["id"]):  # M15-10：生成不了圖時放棄，不算未通過
            return get(conn, attempt_id, user_id)
        return _finish_prompt(conn, a, None, None)
    if a["qtype"] == "firmware":  # 固件題判分在事務外執行，由接口層調 fw_attempts.submit
        raise TestError(400, "固件题请提交代码交卷")
    if a["qtype"] == "choice":  # M15-4：放棄作答＝已答的照判，未答算錯
        from . import choice_attempts

        return choice_attempts.submit(conn, attempt_id, user_id)
    if a["qtype"] == "sim_task":  # M16：放棄作答
        from . import sim_tasks

        return sim_tasks.submit(conn, attempt_id, user_id, None)
    if a["qtype"] == "mcp_task":  # M19：放棄作答
        from .mcp import tasks as mcp_tasks

        return mcp_tasks.submit(conn, attempt_id, user_id, None)
    if a["qtype"] == "hwfile":  # M11-6 規格題：入隊由 worker 判分
        from . import hw_attempts

        return hw_attempts.submit(conn, attempt_id, user_id)
    if a["kind"] == "work":
        from . import uploads

        return uploads.submit(conn, attempt_id, user_id)
    truth = finderr.truth_items(conn, a["question_id"])
    from . import baseline  # M11-2：通過線＝max(原通過線, 純 AI 基線＋margin)

    qb = conn.execute(select(Question.ai_baseline).where(Question.id == a["question_id"])).scalar_one_or_none()
    res = finderr.score(truth, a["answers"] or {}, line=baseline.pass_line(a["qtype"], qb))
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active").values(
        status="submitted", finished_at=now(), result=res, passed=res["passed"],
        precision=res["precision"], recall=res["recall"]))
    if not r.rowcount:
        raise TestError(409, "本题已交卷")
    # M3-4：交卷後重算狀態階梯，並把當時的變化記入結果（結果頁顯示「升到平台初評」等）
    if res["passed"]:
        chg = progress.recompute(conn, user_id, a["skill_code"])
        res = {**res, "stage_change": {k: chg[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}}
        conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(result=res))
    return get(conn, attempt_id, user_id)


# ---------------- 寫提示詞題交卷（M4-1b） ----------------

def machine_check(conn: Connection, attempt: dict, final_prompt: str | None, gen_id: int | None) -> dict:
    """寫提示詞題的機器檢查：有最終提示詞、選了本題已完成的 1 張圖；返回 {ok, checks, gen}。"""
    from .models import TestGeneration

    g = None
    if gen_id is not None:
        g = conn.execute(select(TestGeneration.id, TestGeneration.prompt, TestGeneration.width, TestGeneration.height)
                         .where(TestGeneration.id == gen_id, TestGeneration.attempt_id == attempt["id"],
                                TestGeneration.kind == "image", TestGeneration.status == "done")).first()
    checks = [{"name": "提交了最终提示词", "ok": bool(final_prompt)},
              {"name": "选定了 1 张本题内生成的图片", "ok": g is not None}]
    return {"ok": all(c["ok"] for c in checks), "checks": checks,
            "gen": {"id": g.id, "prompt": g.prompt, "width": g.width, "height": g.height} if g else None}


def _finish_prompt(conn: Connection, a: dict, final_prompt: str | None, gen_id: int | None) -> dict:
    mc = machine_check(conn, a, final_prompt, gen_id)
    if mc["ok"]:
        res = {"passed": None, "pending_ai": True, "machine_check": mc["checks"], "chosen_gen_id": gen_id,
               "reason": "已交卷，等待 AI 按评分表评分"}
        passed = None
    else:
        res = {"passed": False, "pending_ai": False, "machine_check": mc["checks"], "chosen_gen_id": gen_id,
               "reason": "未通过机器检查：" + "、".join(c["name"] for c in mc["checks"] if not c["ok"])}
        passed = False
    answers = {"final": {"prompt": final_prompt, "gen_id": gen_id}} if final_prompt or gen_id else (a["answers"] or {})
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"], TestAttempt.status == "active").values(
        status="submitted", finished_at=now(), answers=answers, result=res, passed=passed))
    if not r.rowcount:
        raise TestError(409, "本题已交卷")
    return get(conn, a["id"], a["user_id"])


def submit_prompt(conn: Connection, attempt_id: int, user_id: int, final_prompt: str, gen_id: int | None) -> dict:
    """寫提示詞題交卷：最終提示詞＋選定的生成圖；機器檢查不過＝未通過，通過＝待 AI 評分。"""
    a = get(conn, attempt_id, user_id)
    _check_open(conn, a)
    if a["qtype"] != "prompt_gen":
        raise TestError(400, "本题不是写提示词题")
    final_prompt = (final_prompt or "").strip()
    if not final_prompt or len(final_prompt) > FINAL_PROMPT_MAX:
        raise TestError(400, f"最终提示词需 1–{FINAL_PROMPT_MAX} 字")
    if gen_id is not None and not machine_check(conn, a, final_prompt, gen_id)["gen"]:
        raise TestError(400, "所选图片不存在或还没生成完成")
    return _finish_prompt(conn, a, final_prompt, gen_id)


# ---------------- 題圖文件 ----------------

def media_file(conn: Connection, attempt_id: int, item_no: int, exp: int, sig: str, media_root: Path) -> Path:
    """校驗簽名鏈接並返回題圖文件路徑：簽名正確、未過期、記錄作答中、且是當前項或下一項（預載用；已答的項不再提供）。"""
    if not hmac.compare_digest(sign_media(attempt_id, item_no, exp), sig or ""):
        raise TestError(403, "链接无效")
    if exp < now().timestamp():
        raise TestError(410, "链接已过期")
    expire_stale(conn)
    a = conn.execute(select(TestAttempt.__table__).where(TestAttempt.id == attempt_id)).mappings().first()
    if a is None or a["status"] != "active" or item_no not in (a["current_item"], a["current_item"] + 1):
        raise TestError(410, "该项已不可查看")
    rel = conn.execute(select(QuestionMedia.file_rel).where(QuestionMedia.question_id == a["question_id"],
                                                            QuestionMedia.item_no == item_no)).scalar_one_or_none()
    if not rel:
        raise TestError(404, "题图不存在")
    p = (media_root / rel).resolve()
    if media_root.resolve() not in p.parents or not p.is_file():
        raise TestError(404, "题图不存在")
    return p
