# 用途：M7-1 技能卡本人視角與可見範圍（2026-12-02，PRD 4.8 F-CARD、4.5 F-STA）。
#       ① mine：本人看到的技能卡——每項技能的全部狀態、各來源明細（平台題／人工評審／同行評審／僱主確認，
#          分開列、不合成總分）、評審要點（評分表＋最近一次作品評審的逐條級別）、市場依據（兩地 JD 份數）、
#          下一步、12 個月重新驗證提示（只提示不撤銷）、作品清單、每項可見範圍；頂部匯總只分別計數。
#       ② set_visibility：每項可設「對授權僱主顯示」和「作品開放給同行」（作品默認只對授權僱主可見）。
#       僱主確認來源（wylao 回寫，M7-4）：只計正面結果（面試確認、入職回訪勝任），分面試／回訪計數。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import reviewers, skills
from .models import Skill, SkillCardSetting, SkillTier, TestAttempt, TestUpload, UserSkillStatus
from .skill_seed import ROUTES, STAGES

STAGE_NAME = dict(STAGES)
ORDER = [c for c, _ in STAGES]
REVERIFY_DAYS = 365  # F-STA：12 個月後提示重新驗證
KIND_NAME = {"micro": "微验证", "work": "作品验证"}
DEFAULT_VIS = {"employer_visible": True, "works_peer_visible": False}


class CardError(Exception):
    """技能卡操作錯誤：status 為 HTTP 狀態碼。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def reverify(stage: str, stage_at: datetime | None, now: datetime | None = None) -> dict | None:
    """12 個月重新驗證提示（純函數）：已過 1 題或以上且達到時間已知時給 {due_at, due}；只提示、不撤銷。"""
    if stage == "not_started" or stage_at is None:
        return None
    due_at = stage_at + timedelta(days=REVERIFY_DAYS)
    return {"due_at": due_at.isoformat(), "due": (now or _now()) >= due_at,
            "text": "已超过 12 个月，建议重新做一题确认（不会撤销现有状态）" if (now or _now()) >= due_at else None}


def next_step(stage: str, counts: dict[str, int], combo: list, peer_pending: dict | None = None, hands_lack: int = 0,
              triad: list[str] | None = None) -> str:
    """下一步建議（純函數）：按當前階段和驗證組合給一句話；triad＝三類各過一道時還沒過的題型（M19-7）。"""
    if stage == "passed_1" and triad:
        from .progress import TRIAD_NAME

        return "再通过" + "、".join(f"1 道{TRIAD_NAME[t]}" for t in triad) + "即可到「平台初评」"
    if stage == "not_started":
        first = (combo or [{"kind": "micro"}])[0].get("kind", "micro")
        return f"先完成 1 道{KIND_NAME.get(first, '微验证')}题，开始积累这项技能的证明"
    if stage == "passed_1":
        need = {}
        for c in combo or []:
            if isinstance(c, dict) and c.get("kind"):
                need[c["kind"]] = need.get(c["kind"], 0) + int(c.get("count") or 0)
        lack = [f"{KIND_NAME.get(k, k)} {n - counts.get(k, 0)} 道" for k, n in need.items() if counts.get(k, 0) < n]
        if not lack and sum(counts.values()) < 2:
            lack = [f"任意 {2 - sum(counts.values())} 道不同题目"]
        if not lack and hands_lack:  # M17-12：選擇題只證明「懂」
            return "选择题只能证明你懂。再通过 1 道模拟操作等动手题，即可到「平台初评」"
        return "再通过" + "、".join(lack) + "即可到「平台初评」"
    if stage == "platform_initial":
        if peer_pending:
            return peer_pending["text"]
        return "下一步：作品题经平台评审员或 3 位已验证同行评审通过，可升「平台验证」"
    if stage == "platform_verified":
        return "下一步：授权给 wylao 雇主，面试或入职回访确认后可到「雇主确认」"
    return "已到最高阶段；各来源记录会继续累积"


def _settings(conn: Connection, user_id: int) -> dict[str, dict]:
    return {r.skill_code: {"employer_visible": r.employer_visible, "works_peer_visible": r.works_peer_visible}
            for r in conn.execute(select(SkillCardSetting).where(SkillCardSetting.user_id == user_id))}


def _attempt_stats(conn: Connection, user_id: int) -> dict[str, dict]:
    """每項技能的作答統計：已通過的不同題目（按題類）、未通過次數、評審來源計數、作品清單、最近一次作品評審。"""
    rows = conn.execute(select(TestAttempt.id, TestAttempt.skill_code, TestAttempt.kind, TestAttempt.question_id,
                               TestAttempt.status, TestAttempt.passed, TestAttempt.finished_at, TestAttempt.result)
                        .where(TestAttempt.user_id == user_id, TestAttempt.status.in_(("submitted", "expired")))
                        .order_by(TestAttempt.finished_at.desc().nullslast(), TestAttempt.id.desc())).all()
    files = dict(conn.execute(select(TestUpload.attempt_id, func.count()).where(
        TestUpload.user_id == user_id, TestUpload.deleted_at.is_(None)).group_by(TestUpload.attempt_id)).all())
    out: dict[str, dict] = {}
    for r in rows:
        s = out.setdefault(r.skill_code, {"passed_q": {"micro": set(), "work": set()}, "failed": 0, "pending": 0,
                                          "admin_review": 0, "peer_review": 0, "works": [], "last_review": None,
                                          "last_passed_review": None})
        res = r.result or {}
        rv = res.get("review") or {}
        if r.passed is True:
            s["passed_q"].setdefault(r.kind, set()).add(r.question_id)
            if rv.get("reviewer_type") == "peer":
                s["peer_review"] += 1
            elif rv:
                s["admin_review"] += 1
        elif r.passed is False or r.status == "expired":
            s["failed"] += 1
        else:
            s["pending"] += 1  # 已交卷待評分／待評審
        if r.kind == "work" and r.status == "submitted":
            s["works"].append({"attempt_id": r.id, "finished_at": _iso(r.finished_at),
                               "passed": r.passed, "n_files": int(files.get(r.id, 0))})
        if rv.get("criteria") and r.passed is True and s["last_passed_review"] is None:
            s["last_passed_review"] = _review_brief(r.id, r.passed, rv)
        if rv.get("criteria") and s["last_review"] is None:
            s["last_review"] = _review_brief(r.id, r.passed, rv)
    return out


def _review_brief(attempt_id: int, passed, rv: dict) -> dict:
    """一次作品評審的逐條級別摘要（不含理由）。"""
    return {"attempt_id": attempt_id, "passed": passed, "reviewer_type": rv.get("reviewer_type"),
            "reviewed_at": rv.get("reviewed_at"),
            "criteria": [{"no": c.get("no"), "name": c.get("name"), "level": c.get("level"),
                          "level_name": c.get("level_name")} for c in rv["criteria"]]}


def _routes(conn: Connection, user_id: int, touched: set[str]) -> list[str]:
    """技能卡包含的路線：目標路線 ∪ 有記錄的技能所在路線；都沒有則兩條路線都列。"""
    pref = skills.get_prefs(conn, user_id)
    rs = set(pref["routes"]) if pref else set()
    if touched:
        rs |= set(conn.execute(select(Skill.route).where(Skill.code.in_(touched))).scalars())
    return sorted(rs or ROUTES.keys())


def mine(conn: Connection, user_id: int) -> dict:
    """本人視角技能卡（F-CARD 本人：全部狀態、各來源明細、評審要點、市場依據、下一步、每項可見範圍）。"""
    st = {r.skill_code: r for r in conn.execute(select(UserSkillStatus).where(UserSkillStatus.user_id == user_id))}
    stats = _attempt_stats(conn, user_id)
    vis = _settings(conn, user_id)
    from . import wylao  # 延遲導入：wylao.card_for 依賴本模塊
    emp = wylao.employer_counts(conn, user_id)
    touched = {c for c, r in st.items() if r.stage != "not_started"} | set(stats) | set(emp)
    routes = _routes(conn, user_id, touched)
    pref = skills.get_prefs(conn, user_id)
    region = pref["region"] if pref else "mainland"
    q = (select(Skill.code, Skill.name, Skill.route, Skill.tier, Skill.verify_combo, Skill.rubric, SkillTier.name.label("tier_name"))
         .join(SkillTier, SkillTier.code == Skill.tier)
         .where(Skill.route.in_(routes), SkillTier.is_open.is_(True)).order_by(Skill.route, SkillTier.sort, Skill.sort))
    sk_rows = conn.execute(q).all()
    basis = {r: skills.basis_counts(conn, r, region) for r in routes}
    now = _now()
    from . import ai_logs  # M11-3：技能卡「AI 協作方式」
    collab = ai_logs.card_summaries(conn, user_id)
    from . import honors  # M12-5（d）：重驗提示與勳章褪色同一計時起點（再通過 1 題即續證）
    last_pass = honors.last_passed(conn, user_id)
    from . import progress, rechecks  # M17-12 複核狀態、已複核標記、進階佐證
    rcs, rc_ok, adv = rechecks.active(conn, user_id), rechecks.passed_codes(conn, user_id), rechecks.advanced_proof(conn, user_id)
    items, summary = [], {"employer_confirmed": 0, "platform_verified": 0, "platform_initial": 0, "practicing": 0}
    for s in sk_rows:
        r = st.get(s.code)
        stage = r.stage if r else "not_started"
        a = stats.get(s.code) or {"passed_q": {}, "failed": 0, "pending": 0, "admin_review": 0, "peer_review": 0,
                                  "works": [], "last_review": None, "last_passed_review": None}
        counts = {k: len(v) for k, v in a["passed_q"].items() if v}
        pp = reviewers.peer_pending(conn, s.code, stage)
        rc = rcs.get(s.code)
        if rc:
            pass  # 待複核／待重新驗證的不計入各階段數
        elif stage in summary:
            summary[stage] += 1
        elif stage == "passed_1":
            summary["practicing"] += 1
        items.append({
            "code": s.code, "name": s.name, "route": s.route, "route_name": ROUTES[s.route], "tier_name": s.tier_name,
            "stage": stage, "stage_name": rc["label"] if rc else STAGE_NAME.get(stage, stage), "stage_at": _iso(r.stage_at) if r else None,
            "recheck": rc, "rechecked": s.code in rc_ok, "advanced_proof": adv.get(s.code, []) if stage != "not_started" else [],
            "sources": {  # 各來源分開列，不合成總分（F-STA）
                "platform": {"micro": counts.get("micro", 0), "work": counts.get("work", 0),
                             "failed": a["failed"], "pending": a["pending"]},
                "review": {"admin": a["admin_review"], "peer": a["peer_review"]},
                "employer": emp.get(s.code, {"confirmed": 0, "interview": 0, "onboard": 0}),  # M7-4 wylao 回寫
            },
            "review_points": {"rubric": list(s.rubric or []), "last": a["last_review"],
                              "last_passed": a["last_passed_review"]},
            "market": {"region": region, "jd_count": basis[s.route].get(s.code, 0), "jd_total": basis[s.route].get("_total", 0)},
            "next": rc["text"] if rc else next_step(stage, counts, s.verify_combo, pp,
                                                    progress.hands_on_lack(conn, user_id, s.code) if stage == "passed_1" else 0,
                                                    progress.triad_lack(conn, user_id, s.code) if stage == "passed_1" else None),
            "peer_pending": pp,
            "reverify": reverify(stage, honors.proof_at(r.stage_at if r else None, last_pass.get(s.code)) if r else None, now),
            "works": a["works"],
            "ai_collab": collab.get(s.code, []),  # M11-3：已通過作答的工具／輪數／人工修正（不含原文）
            "visibility": vis.get(s.code, dict(DEFAULT_VIS)),
        })
    from . import badges, profile  # 延遲導入，避免循環依賴
    return {"summary": summary, "consistent": len(rc_ok), "routes": routes, "region": region, "skills": items,
            "badges": badges.mine(conn, user_id),  # M8-10 身份展示（含對雇主顯示開關）
            "profile_employer_visible": profile.employer_visible(conn, user_id),  # M19-13 個人資料開關
            "stages": [{"code": c, "name": n} for c, n in STAGES],
            "note": "各来源分开显示，不合成总分；失败记录只有你自己能看到"}


def set_visibility(conn: Connection, user_id: int, skill_code: str, body: dict) -> dict:
    """設置某項技能的可見範圍；只改傳入的欄位（布爾值），返回保存後的設置。"""
    if conn.execute(select(Skill.code).where(Skill.code == skill_code)).scalar_one_or_none() is None:
        raise CardError(404, "skill_not_found", "技能不存在")
    vals = {}
    for k in DEFAULT_VIS:
        if k in body and body[k] is not None:
            if not isinstance(body[k], bool):
                raise CardError(400, "bad_value", f"{k} 需为是或否")
            vals[k] = body[k]
    if not vals:
        raise CardError(400, "nothing", "没有要修改的设置")
    cur = _settings(conn, user_id).get(skill_code, dict(DEFAULT_VIS))
    new = {**cur, **vals}
    stmt = insert(SkillCardSetting).values(user_id=user_id, skill_code=skill_code, **new)
    conn.execute(stmt.on_conflict_do_update(index_elements=[SkillCardSetting.user_id, SkillCardSetting.skill_code],
                                            set_={**new, "updated_at": func.now()}))
    return {"code": skill_code, "visibility": new}


# ---------------- M7-2 僱主視角與同行視角（2026-12-02，PRD 4.8 F-CARD） ----------------
# 僱主（wylao，需授權）：只含已過 1 題及以上、且本人設為「對授權僱主顯示」的技能；只給正面來源計數
#   （不含失敗、作廢、待評）、已通過作品的成品文件（短時簽名鏈接，不含原文件名）、「如何驗證」說明、評分表要點
#   （最近一次已通過作品評審的逐條級別，不含評審理由）；有僱主確認的技能標 highlight；不含手機號、其他僱主名稱和評語。
# 同行：只給本人設為「作品開放給同行」的技能，且只含已通過作品的成品文件；不含失敗記錄和來源明細。
# 授權校驗（分享鏈接 M7-3、wylao M7-4）由調用方負責，本節只做投影。

UPDATING = "updating"  # 僱主視角專用：複核中


def rechecks_label() -> str:
    from .rechecks import EMPLOYER_LABEL

    return EMPLOYER_LABEL


SHOWN_STAGES = ("passed_1", "platform_initial", "platform_verified", "employer_confirmed")
HOW_VERIFIED = {
    "micro": "平台微验证：限时在线作答，机器按标准答案评分",
    "work": "平台作品验证：按简报在限定时间内交作品，AI 预检后由评审员按评分表逐条评定",
    "admin": "平台评审员人工评审",
    "peer": "3 位已通过校准考核的同行匿名评审",
    "employer": "雇主在面试或入职回访中确认",
}
STAGE_HOW = {
    "passed_1": "已通过 1 道平台题目",
    "platform_initial": "已通过 2 道不同题目（满足该技能的验证组合），机器或 AI 评定",
    "platform_verified": "在平台初评基础上，作品经平台评审员或 3 位已验证同行匿名评审通过",
    "employer_confirmed": "已有雇主在面试或入职回访中确认这项技能",
}


def how_verified(item: dict) -> list[str]:
    """「如何驗證」說明（純函數）：按階段和實際有記錄的正面來源給說明句。"""
    src = item["sources"]
    out = [STAGE_HOW.get(item["stage"], "")]
    for k, n in (("micro", src["platform"]["micro"]), ("work", src["platform"]["work"]),
                 ("admin", src["review"]["admin"]), ("peer", src["review"]["peer"]),
                 ("employer", src["employer"]["confirmed"])):
        if n:
            out.append(f"{HOW_VERIFIED[k]}（{n}）")
    return [x for x in out if x]


def to_employer(item: dict, files: dict[int, list[dict]] | None = None) -> dict | None:
    """把本人視角的一項技能投影成僱主視角（純函數）；不應展示時返回 None。"""
    if item["stage"] not in SHOWN_STAGES or not item["visibility"].get("employer_visible", True):
        return None
    if item.get("recheck"):  # M17-12：複核期間僱主只看到「验证更新中」，不給階段、來源、原因
        return {"code": item["code"], "name": item["name"], "route": item["route"], "route_name": item["route_name"],
                "tier_name": item["tier_name"], "stage": UPDATING, "stage_name": rechecks_label(), "stage_at": None, "highlight": False,
                "sources": {"platform": {"micro": 0, "work": 0}, "review": {"admin": 0, "peer": 0}, "employer": {"confirmed": 0}},
                "how_verified": [], "rechecked": False, "advanced_proof": [], "review_points": {"rubric": [], "last": None},
                "works": [], "ai_collab": []}
    src = item["sources"]
    last = item["review_points"].get("last_passed") or item["review_points"].get("last")
    points = None
    if last and last.get("passed") is True:  # 只給最近一次已通過作品評審的逐條級別，不含理由
        points = [{"no": c.get("no"), "name": c.get("name"), "level": c.get("level"),
                   "level_name": c.get("level_name")} for c in last.get("criteria") or []]
    works = [{"attempt_id": w["attempt_id"], "finished_at": w["finished_at"],
              "files": (files or {}).get(w["attempt_id"], [])}
             for w in item["works"] if w.get("passed") is True]
    return {
        "code": item["code"], "name": item["name"], "route": item["route"], "route_name": item["route_name"],
        "tier_name": item["tier_name"], "stage": item["stage"], "stage_name": item["stage_name"],
        "stage_at": item["stage_at"], "highlight": item["stage"] == "employer_confirmed" or src["employer"]["confirmed"] > 0,
        "sources": {"platform": {"micro": src["platform"]["micro"], "work": src["platform"]["work"]},
                    "review": dict(src["review"]), "employer": {"confirmed": src["employer"]["confirmed"]}},
        "how_verified": how_verified(item),
        "rechecked": bool(item.get("rechecked")), "advanced_proof": list(item.get("advanced_proof") or []),
        "review_points": {"rubric": list(item["review_points"].get("rubric") or []), "last": points},
        "works": works,
        "ai_collab": [{k: c[k] for k in ("finished_at", "tools", "rounds", "human_fix")}
                      for c in item.get("ai_collab") or []],  # M11-3：只給摘要，對話原文和截圖不對僱主公開
    }


def to_peer(item: dict, files: dict[int, list[dict]] | None = None) -> dict | None:
    """把本人視角的一項技能投影成同行視角（純函數）：只在開放給同行且有已通過作品時返回。"""
    if not item["visibility"].get("works_peer_visible", False):
        return None
    works = [{"attempt_id": w["attempt_id"], "finished_at": w["finished_at"],
              "files": (files or {}).get(w["attempt_id"], [])}
             for w in item["works"] if w.get("passed") is True]
    if not works:
        return None
    return {"code": item["code"], "name": item["name"], "route_name": item["route_name"],
            "stage": item["stage"], "stage_name": STAGE_NAME.get(item["stage"], item["stage"]), "works": works}  # 不帶複核狀態


def _final_files(conn: Connection, user_id: int, attempt_ids: list[int]) -> dict[int, list[dict]]:
    """已通過作品的成品文件（只限可頁面內查看的類型，短時簽名鏈接，不含原文件名）。"""
    if not attempt_ids:
        return {}
    from . import uploads
    rows = conn.execute(select(TestUpload.id, TestUpload.attempt_id, TestUpload.ftype, TestUpload.media,
                               TestUpload.width, TestUpload.height, TestUpload.duration_sec)
                        .where(TestUpload.user_id == user_id, TestUpload.attempt_id.in_(attempt_ids),
                               TestUpload.role == "final", TestUpload.deleted_at.is_(None),
                               TestUpload.file_rel != "", TestUpload.ftype.in_(tuple(uploads.VIEWABLE)))
                        .order_by(TestUpload.id)).all()
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(r.attempt_id, []).append({"id": r.id, "media": r.media, "ftype": r.ftype, "width": r.width,
                                                 "height": r.height, "duration_sec": r.duration_sec,
                                                 "url": uploads.file_url(r.id)})
    return out


def _passed_work_ids(items: list[dict]) -> list[int]:
    return [w["attempt_id"] for s in items for w in s["works"] if w.get("passed") is True]


def employer_view(conn: Connection, user_id: int) -> dict:
    """僱主視角技能卡（授權後由分享頁／wylao 調用）：只含已過 1 題及以上且設為顯示的技能。"""
    me = mine(conn, user_id)
    cand = [s for s in me["skills"] if s["stage"] in SHOWN_STAGES and s["visibility"].get("employer_visible", True)]
    files = _final_files(conn, user_id, _passed_work_ids(cand))
    items = [x for x in (to_employer(s, files) for s in cand) if x]
    items.sort(key=lambda x: (not x["highlight"], -(ORDER.index(x["stage"]) if x["stage"] in ORDER else 0), x["route"], x["code"]))
    summary = {k: sum(1 for x in items if x["stage"] == k) for k in SHOWN_STAGES}
    from . import badges, profile  # M19-13 個人資料另有開關；M8-10：本人打開「對雇主顯示身份」才帶上，否則為 None
    return {"skills": items, "summary": summary, "consistent": sum(1 for x in items if x["rechecked"]), "badges": badges.for_employer(conn, user_id), "profile": profile.for_employer(conn, user_id), "stages": [{"code": c, "name": n} for c, n in STAGES if c in SHOWN_STAGES],
            "note": "只显示本人设为可见、已通过至少 1 道题的技能；各来源分开显示，不合成总分"}


def peer_view(conn: Connection, user_id: int) -> dict:
    """同行視角（社群）：只含本人設為「作品開放給同行」的技能的已通過作品。"""
    me = mine(conn, user_id)
    cand = [s for s in me["skills"] if s["visibility"].get("works_peer_visible", False)]
    files = _final_files(conn, user_id, _passed_work_ids(cand))
    return {"skills": [x for x in (to_peer(s, files) for s in cand) if x]}


# ---------------- M7-3 分享鏈接（2026-12-02，PRD 4.8 F-CARD） ----------------
# 保守口徑（待用戶確認）：默認 30 天（可選 7／30／90 天）、可隨時撤回、每人同時只有 1 條有效（新建即撤回舊的）；
# 公開頁只給僱主視角（同 employer_view），不含手機號；每次打開計 1 次訪問；過期／撤回／帳號停用後不可訪問。
import secrets  # noqa: E402

from sqlalchemy import update  # noqa: E402

from .models import CardShareLink, User  # noqa: E402

SHARE_DAYS = (7, 30, 90)
SHARE_DEFAULT_DAYS = 30
SHARE_PATH = "/pages/card/share?t="  # H5 公開分享頁路徑（M7-5 前端）


def _link_out(r) -> dict:
    return {"token": r.token, "path": SHARE_PATH + r.token, "created_at": _iso(r.created_at),
            "expires_at": _iso(r.expires_at), "view_count": r.view_count, "last_viewed_at": _iso(r.last_viewed_at)}


def _active(conn: Connection, user_id: int, now: datetime):
    return conn.execute(select(CardShareLink).where(
        CardShareLink.user_id == user_id, CardShareLink.revoked_at.is_(None), CardShareLink.expires_at > now)
        .order_by(CardShareLink.id.desc()).limit(1)).first()


def share_get(conn: Connection, user_id: int) -> dict:
    """本人當前有效的分享鏈接（沒有則 link 為 None）。"""
    r = _active(conn, user_id, _now())
    return {"link": _link_out(r) if r else None, "days_options": list(SHARE_DAYS), "default_days": SHARE_DEFAULT_DAYS}


def share_create(conn: Connection, user_id: int, days: int | None = None) -> dict:
    """生成分享鏈接：先撤回本人所有未撤回的舊鏈接，再新建一條（每人同時 1 條）。"""
    days = SHARE_DEFAULT_DAYS if days is None else days
    if days not in SHARE_DAYS:
        raise CardError(400, "bad_days", "有效期只能选 " + "／".join(f"{d} 天" for d in SHARE_DAYS))
    now = _now()
    conn.execute(update(CardShareLink).where(CardShareLink.user_id == user_id, CardShareLink.revoked_at.is_(None))
                 .values(revoked_at=now))
    tok = secrets.token_urlsafe(18)  # 24 字元、144 位隨機
    r = conn.execute(insert(CardShareLink).values(user_id=user_id, token=tok, expires_at=now + timedelta(days=days))
                     .returning(CardShareLink)).first()
    return {"link": _link_out(r)}


def share_revoke(conn: Connection, user_id: int) -> dict:
    """撤回本人所有有效分享鏈接；返回撤回條數（沒有也不報錯）。"""
    n = conn.execute(update(CardShareLink).where(CardShareLink.user_id == user_id, CardShareLink.revoked_at.is_(None))
                     .values(revoked_at=_now())).rowcount
    return {"revoked": n}


def share_view(conn: Connection, token: str) -> dict:
    """公開分享頁數據（僱主視角，不需登錄）：鏈接不存在 404；撤回／過期／帳號停用 410；有效則訪問計數 +1。"""
    if not token or len(token) > 40:
        raise CardError(404, "not_found", "链接不存在")
    now = _now()
    r = conn.execute(select(CardShareLink.id, CardShareLink.user_id, CardShareLink.expires_at, CardShareLink.revoked_at,
                            User.status).join(User, User.id == CardShareLink.user_id)
                     .where(CardShareLink.token == token)).first()
    if r is None:
        raise CardError(404, "not_found", "链接不存在")
    if r.revoked_at is not None or r.expires_at <= now or r.status != "active":
        raise CardError(410, "gone", "链接已失效（已过期或已被本人撤回）")
    conn.execute(update(CardShareLink).where(CardShareLink.id == r.id)
                 .values(view_count=CardShareLink.view_count + 1, last_viewed_at=now))
    d = employer_view(conn, r.user_id)
    d["expires_at"] = _iso(r.expires_at)
    return d
