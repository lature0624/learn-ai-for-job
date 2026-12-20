# 用途：M9-6 後台技能樹與題庫（2026-12-02，PRD 第 5 節 F-ADM「技能樹與題庫：維護技能、評分表、題目模板；審核 AI 生成的題目；
#       查看各題通過率」）。審核題目沿用 M3-1 已有接口（/api/admin/questions），本模塊不重做。
#   - 技能可改：名稱、狀態（open／coming_soon）、市場依據說明、匹配關鍵詞、評分表、必交證據、學習選題方向。
#     驗證組合、前置技能、層級暫不開放後台修改（會改變全部用戶的狀態階梯，要改需重算，待用戶確認）。
#   - 模板可改：標題、限時、變量、出題要求、啟用（停用即不再抽到該模板的題，已在作答的不受影響）。
#   - 每次改動留版本（catalog_versions）：首次改動前自動補存 v1＝原始內容；之後每次存改動後的完整快照、改了哪些欄位、原因、操作人；
#     可從任一版本恢復（恢復本身也是新版本）；須寫原因、記操作日誌；種子腳本不覆蓋有版本記錄的代碼。
#   - 評分表條數變化：該技能有「等待評審」的作品題時拒絕（評審按條數逐條打分，會對不上）；校準作品標準答案條數對不上的會自動停用，
#     返回受影響的校準作品數提示管理員重新標定。
#   - 通過率：按技能匯總、按題目明細（作答數、通過、未通過〔含超時作廢〕、待評〔待 AI 評分／待評審〕、通過率＝通過／已出結果）。
from __future__ import annotations

from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Connection

from . import qbank
from . import skills as skills_mod
from .models import CatalogVersion, Question, QuestionTemplate, Skill, SkillTier, TestAttempt

REASON_MIN, REASON_MAX = 2, 200
SKILL_FIELDS = ("name", "status", "jd_basis", "match_keywords", "rubric", "evidence", "learn_topics")
TEMPLATE_FIELDS = ("title", "time_limit_sec", "variables", "gen_instructions", "active")
SKILL_STATUS = ("open", "coming_soon", "draft")  # draft：M13-5 未開放路線 C
TIME_MIN, TIME_MAX = 30, 7 * 24 * 3600


class CatalogError(Exception):
    """後台技能樹與題庫錯誤（status＝HTTP 狀態碼）。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _reason(reason: str) -> str:
    why = (reason or "").strip()
    if not REASON_MIN <= len(why) <= REASON_MAX:
        raise CatalogError(400, "reason", f"請填寫原因（{REASON_MIN}–{REASON_MAX} 字）")
    return why


def _str(v, name: str, lo: int, hi: int) -> str:
    if not isinstance(v, str) or not lo <= len(v.strip()) <= hi:
        raise CatalogError(400, "bad_value", f"{name}需為 {lo}–{hi} 字")
    return v.strip()


def _strlist(v, name: str, lo_n: int, hi_n: int, hi_len: int) -> list[str]:
    if not isinstance(v, list):
        raise CatalogError(400, "bad_value", f"{name}需為列表")
    out = []
    for x in v:
        s = _str(x, f"{name}每項", 1, hi_len)
        if s in out:
            raise CatalogError(400, "bad_value", f"{name}有重複項：{s}")
        out.append(s)
    if not lo_n <= len(out) <= hi_n:
        raise CatalogError(400, "bad_value", f"{name}需 {lo_n}–{hi_n} 項")
    return out


def _clean_skill(f: str, v):
    if f == "name":
        return _str(v, "名稱", 1, 64)
    if f == "status":
        if v not in SKILL_STATUS:
            raise CatalogError(400, "bad_value", "狀態只能是 open 或 coming_soon")
        return v
    if f == "jd_basis":
        if not isinstance(v, str) or len(v) > 1000:
            raise CatalogError(400, "bad_value", "市場依據說明需為 0–1000 字")
        return v.strip()
    if f == "match_keywords":
        return _strlist(v, "匹配關鍵詞", 1, 40, 40)
    if f == "rubric":
        return _strlist(v, "評分表", 1, 10, 80)
    if f == "evidence":
        return _strlist(v, "必交證據", 0, 10, 120)
    if f == "learn_topics":
        return _strlist(v, "學習選題方向", 0, 10, 120)
    raise CatalogError(400, "bad_field", f"不可修改的欄位：{f}")


def _clean_template(f: str, v):
    if f == "title":
        return _str(v, "標題", 1, 64)
    if f == "time_limit_sec":
        if not isinstance(v, int) or isinstance(v, bool) or not TIME_MIN <= v <= TIME_MAX:
            raise CatalogError(400, "bad_value", f"限時需為 {TIME_MIN}–{TIME_MAX} 秒的整數")
        return v
    if f == "variables":
        if not isinstance(v, dict) or not 1 <= len(v) <= 10:
            raise CatalogError(400, "bad_value", "變量需為 1–10 個「名稱: [取值…]」")
        out = {}
        for k, vals in v.items():
            out[_str(k, "變量名", 1, 16)] = _strlist(vals, f"變量「{k}」的取值", 1, 30, 80)
        return out
    if f == "gen_instructions":
        return _str(v, "出題要求", 10, 4000)
    if f == "active":
        if not isinstance(v, bool):
            raise CatalogError(400, "bad_value", "啟用需為 true／false")
        return v
    raise CatalogError(400, "bad_field", f"不可修改的欄位：{f}")


_KINDS = {
    "skill": (Skill, Skill.code, SKILL_FIELDS, _clean_skill),
    "template": (QuestionTemplate, QuestionTemplate.code, TEMPLATE_FIELDS, _clean_template),
}


def _kind(kind: str):
    if kind not in _KINDS:
        raise CatalogError(400, "bad_kind", "kind 只能是 skill 或 template")
    return _KINDS[kind]


def _snapshot(conn: Connection, kind: str, code: str) -> dict:
    model, pk, fields, _ = _kind(kind)
    r = conn.execute(select(*[getattr(model, f) for f in fields]).where(pk == code)).mappings().first()
    if not r:
        raise CatalogError(404, "not_found", "技能不存在" if kind == "skill" else "模板不存在")
    return {f: r[f] for f in fields}


def edited_codes(conn: Connection, kind: str) -> set[str]:
    """後台改過（有版本記錄）的代碼；表未建（舊遷移裡跑種子）時返回空集。"""
    if conn.execute(text("SELECT to_regclass('catalog_versions')")).scalar() is None:
        return set()
    return set(conn.execute(select(CatalogVersion.code).where(CatalogVersion.kind == kind).distinct()).scalars())


def _pending_reviews(conn: Connection, skill_code: str) -> int:
    return conn.execute(select(func.count()).select_from(TestAttempt).where(
        TestAttempt.skill_code == skill_code, TestAttempt.status == "submitted", TestAttempt.passed.is_(None),
        TestAttempt.result["pending_review"].as_boolean().is_(True))).scalar_one()


def _calib_mismatch(conn: Connection, skill_code: str, n_rubric: int) -> int:
    from .models import CalibrationWork

    n = 0  # 與 calibration._usable 同口徑：條數一致才可抽
    for std in conn.execute(select(CalibrationWork.std).where(CalibrationWork.skill_code == skill_code,
                                                              CalibrationWork.active.is_(True))).scalars():
        if len((std or {}).get("criteria") or []) != n_rubric:
            n += 1
    return n


def _apply(conn: Connection, kind: str, code: str, patch: dict, reason: str, actor: str, ip: str,
           action: str, extra: dict | None = None) -> dict:
    """校驗→補存 v1→更新→存新版本→記日誌→清緩存；返回新版本號、改了哪些欄位和提示。"""
    model, pk, fields, clean = _kind(kind)
    why = _reason(reason)
    if not isinstance(patch, dict) or not patch:
        raise CatalogError(400, "no_change", "沒有要修改的內容")
    cur = _snapshot(conn, kind, code)
    new = {f: clean(f, v) for f, v in patch.items()}
    changed = [f for f in fields if f in new and new[f] != cur[f]]
    if not changed:
        raise CatalogError(400, "no_change", "內容與當前一致，未修改")
    notes = []
    if kind == "skill" and "rubric" in changed and len(new["rubric"]) != len(cur["rubric"] or []):
        pend = _pending_reviews(conn, code)
        if pend:
            raise CatalogError(409, "pending_reviews",
                               f"該技能有 {pend} 份作品等待評審，評分表條數暫不能改（可先改措辭，條數不變）")
        mis = _calib_mismatch(conn, code, len(new["rubric"]))
        if mis:
            notes.append(f"有 {mis} 份校準作品的標準答案條數與新評分表不一致，已暫停抽取，請重新標定")
    last = conn.execute(select(func.max(CatalogVersion.version_no)).where(
        CatalogVersion.kind == kind, CatalogVersion.code == code)).scalar()
    if last is None:
        conn.execute(CatalogVersion.__table__.insert().values(
            kind=kind, code=code, version_no=1, snapshot=cur, changed=[], reason="原始內容（首次後台修改前自動保存）",
            created_by="system"))
        last = 1
    vals = {f: new[f] for f in changed}
    conn.execute(update(model).where(pk == code).values(**vals))
    snap = cur | vals
    no = last + 1
    conn.execute(CatalogVersion.__table__.insert().values(
        kind=kind, code=code, version_no=no, snapshot=snap, changed=changed, reason=why, created_by=actor[:48]))
    qbank.audit(conn, actor, action, code, {"version": no, "changed": changed, "reason": why} | (extra or {}), ip)
    skills_mod.clear_cache()
    return {"ok": True, "kind": kind, "code": code, "version_no": no, "changed": changed, "notes": notes}


def update_skill(conn: Connection, code: str, patch: dict, reason: str, actor: str, ip: str = "") -> dict:
    """修改一項技能的可編輯欄位（留版本）。"""
    return _apply(conn, "skill", code, patch, reason, actor, ip, "catalog.skill.edit")


def update_template(conn: Connection, code: str, patch: dict, reason: str, actor: str, ip: str = "") -> dict:
    """修改一個題目模板的可編輯欄位（留版本）。"""
    return _apply(conn, "template", code, patch, reason, actor, ip, "catalog.template.edit")


def versions(conn: Connection, kind: str, code: str) -> dict:
    """某技能／模板的全部版本（新到舊）。"""
    _kind(kind)
    rows = conn.execute(select(CatalogVersion.__table__).where(CatalogVersion.kind == kind, CatalogVersion.code == code)
                        .order_by(CatalogVersion.version_no.desc())).mappings()
    return {"kind": kind, "code": code, "items": [
        {**dict(r), "created_at": r["created_at"].isoformat()} for r in rows]}


def restore(conn: Connection, version_id: int, reason: str, actor: str, ip: str = "") -> dict:
    """把技能／模板恢復到某個版本的內容（恢復本身存為新版本）。"""
    v = conn.execute(select(CatalogVersion.__table__).where(CatalogVersion.id == version_id)).mappings().first()
    if not v:
        raise CatalogError(404, "not_found", "版本不存在")
    _, _, fields, _ = _kind(v["kind"])
    patch = {f: v["snapshot"][f] for f in fields if f in v["snapshot"]}
    return _apply(conn, v["kind"], v["code"], patch, reason, actor, ip, f"catalog.{v['kind']}.restore",
                  {"from_version": v["version_no"]})


# ---- 查看 ----
def _rate(p: int, f: int):
    return round(p / (p + f), 3) if p + f else None


def _attempt_counts(conn: Connection, group_col):
    a = TestAttempt
    q = select(group_col, func.count().label("done"),
               func.count().filter(a.passed.is_(True)).label("passed"),
               func.count().filter(a.passed.is_(False)).label("failed"),
               func.count().filter(a.passed.is_(None)).label("pending")
               ).where(a.status.in_(("submitted", "expired"))).group_by(group_col)
    return {r[0]: {"done": r.done, "passed": r.passed, "failed": r.failed, "pending": r.pending,
                   "pass_rate": _rate(r.passed, r.failed)} for r in conn.execute(q)}


def list_skills(conn: Connection) -> dict:
    """全部技能概覽：層級、狀態、評分表條數、模板數、已上架題數、作答與通過率、是否後台改過及最新版本號。"""
    att = _attempt_counts(conn, TestAttempt.skill_code)
    tpl_n = dict(conn.execute(select(QuestionTemplate.skill_code, func.count()).group_by(QuestionTemplate.skill_code)).all())
    q_n = dict(conn.execute(select(Question.skill_code, func.count()).where(Question.status == "approved")
                            .group_by(Question.skill_code)).all())
    ver = dict(conn.execute(select(CatalogVersion.code, func.max(CatalogVersion.version_no))
                            .where(CatalogVersion.kind == "skill").group_by(CatalogVersion.code)).all())
    rows = conn.execute(select(Skill.code, Skill.route, Skill.tier, Skill.name, Skill.status, Skill.rubric,
                               SkillTier.name.label("tier_name"))
                        .join(SkillTier, SkillTier.code == Skill.tier).order_by(Skill.route, Skill.tier, Skill.sort)).all()
    empty = {"done": 0, "passed": 0, "failed": 0, "pending": 0, "pass_rate": None}
    return {"items": [{"code": r.code, "route": r.route, "tier": r.tier, "tier_name": r.tier_name, "name": r.name,
                       "status": r.status, "rubric_n": len(r.rubric or []), "templates": tpl_n.get(r.code, 0),
                       "approved": q_n.get(r.code, 0), "attempts": att.get(r.code, empty),
                       "version_no": ver.get(r.code)} for r in rows]}


def skill_detail(conn: Connection, code: str) -> dict:
    """單項技能：可編輯欄位、只讀欄位（驗證組合等）、名下模板、版本數。"""
    snap = _snapshot(conn, "skill", code)
    ro = conn.execute(select(Skill.route, Skill.tier, Skill.verify_methods, Skill.verify_combo, Skill.combo_confirmed,
                             Skill.needs_desktop, Skill.prereqs).where(Skill.code == code)).mappings().one()
    tpls = [dict(r) for r in conn.execute(select(QuestionTemplate.code, QuestionTemplate.kind, QuestionTemplate.qtype,
                                                 QuestionTemplate.title, QuestionTemplate.active)
                                          .where(QuestionTemplate.skill_code == code).order_by(QuestionTemplate.code)).mappings()]
    return {"code": code, "editable": snap, "readonly": dict(ro), "templates": tpls,
            "pending_reviews": _pending_reviews(conn, code), "versions": versions(conn, "skill", code)["items"]}


def template_detail(conn: Connection, code: str) -> dict:
    """單個模板：可編輯欄位、只讀欄位、版本。"""
    snap = _snapshot(conn, "template", code)
    ro = conn.execute(select(QuestionTemplate.skill_code, QuestionTemplate.kind, QuestionTemplate.qtype,
                             QuestionTemplate.needs_media).where(QuestionTemplate.code == code)).mappings().one()
    return {"code": code, "editable": snap, "readonly": dict(ro), "versions": versions(conn, "template", code)["items"]}


def pass_rates(conn: Connection, skill_code: str = "", template_code: str = "", limit: int = 100, offset: int = 0) -> dict:
    """各題通過率（按作答數倒序）：只列有作答或已上架的題；可按技能或模板過濾。"""
    att = _attempt_counts(conn, TestAttempt.question_id)
    cond = []
    if skill_code:
        cond.append(Question.skill_code == skill_code)
    if template_code:
        cond.append(Question.template_code == template_code)
    rows = conn.execute(select(Question.id, Question.skill_code, Question.template_code, Question.qtype, Question.status,
                               Question.variables).where(*cond)).all()
    empty = {"done": 0, "passed": 0, "failed": 0, "pending": 0, "pass_rate": None}
    items = [{"id": r.id, "skill_code": r.skill_code, "template_code": r.template_code, "qtype": r.qtype,
              "status": r.status, "variables": r.variables, **att.get(r.id, empty)}
             for r in rows if r.id in att or r.status == "approved"]
    items.sort(key=lambda x: (-x["done"], -x["id"]))
    return {"total": len(items), "items": items[offset:offset + limit]}
