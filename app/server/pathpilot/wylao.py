# 用途：M7-4 wylao 側接口（2026-12-02，PRD 4.11 F-WYL；草稿 04-用户与需求/wylao技能卡接口需求草稿-20261130.md）。
#       ① 用戶授權／撤回：授權後得到隨機「授權碼」ref（用戶在 wylao 填寫，作兩系統間的候選人 ID，不外露手機號）；
#          每人同時 1 條有效，新授權即撤回舊的；授權須單獨勾選同意（資料提供給境外〔香港〕僱主）。
#       ② 服務端對服務端鑑權：HMAC-SHA256（共享密鑰 WYLAO_HMAC_SECRET 在 .secrets/wylao.env；未配置 → 503）；
#          簽名串＝時間戳\nMETHOD\n路徑\nsha256(請求體)，時間偏差 ≤ 300 秒。
#       ③ W1 查詢技能卡（僱主視角，文件鏈接轉公網絕對地址）、W2 回寫面試核實、W4 回寫入職回訪；
#          回寫只存匿名結果（場次／個案 ID、技能、結果、操作人角色、時間），不存僱主名稱和評語；一場一評；
#          正面結果（面試確認、回訪勝任）計入技能卡「僱主確認」來源；未達到／不勝任不展示，只觸發用戶複核（M17-12，rechecks.py），
#          複核期間技能卡該項 stage="updating"、stage_name=「验证更新中」；沒有考察只記不展示。
#       ④ 階梯：已到「平台驗證」且有正面僱主核實 → 「僱主確認」（保守：不跨級，待確認）。
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .config import get_settings
from .models import EmployerCheck, Skill, User, UserSkillStatus, WylaoGrant

RESULTS = {"interview": ("confirmed", "not_met", "not_assessed"), "onboard": ("competent", "not_competent")}
POSITIVE = ("confirmed", "competent")
INTERVIEW_MAX_SKILLS = 5  # W2：每場最多核實 5 項技能
GRANT_CONSENT = "我同意把我的技能卡（设为对雇主显示的部分）提供给 wylao 平台上的雇主查看（含香港雇主，属于向境外提供个人信息），并接受其回写面试核实和入职回访结果：确认的结果会计入技能卡；如果反馈某项技能不符，平台会请我复核这项技能，原因不对外公开。可随时撤回。"


class WylaoError(Exception):
    """wylao 對接錯誤：status 為 HTTP 狀態碼。"""

    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


# ---------------- 鑑權 ----------------

def sign(secret: str, ts: str, method: str, path: str, body: bytes) -> str:
    """計算簽名（hex）：HMAC-SHA256(secret, ts\\nMETHOD\\npath\\nsha256hex(body))。wylao 端按同法計算。"""
    msg = "\n".join([ts, method.upper(), path, hashlib.sha256(body or b"").hexdigest()])
    return hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()


def verify(ts: str | None, sig: str | None, method: str, path: str, body: bytes, now: datetime | None = None) -> None:
    """校驗 wylao 請求簽名；密鑰未配置 503，缺簽名／過期／不符 401。"""
    s = get_settings()
    secret = s.WYLAO_HMAC_SECRET.get_secret_value()
    if not secret:
        raise WylaoError(503, "not_configured", "wylao 对接未配置")
    if not ts or not sig or not ts.isdigit():
        raise WylaoError(401, "bad_signature", "缺少签名")
    if abs(int((now or _now()).timestamp()) - int(ts)) > s.WYLAO_MAX_SKEW_SEC:
        raise WylaoError(401, "stale", "时间戳超出允许范围")
    if not hmac.compare_digest(sign(secret, ts, method, path, body), sig.lower()):
        raise WylaoError(401, "bad_signature", "签名不符")


# ---------------- 用戶授權 ----------------

def _active(conn: Connection, user_id: int):
    return conn.execute(select(WylaoGrant).where(WylaoGrant.user_id == user_id, WylaoGrant.revoked_at.is_(None))
                        .order_by(WylaoGrant.id.desc()).limit(1)).first()


def _grant_out(r) -> dict:
    return {"ref": r.ref, "created_at": _iso(r.created_at), "read_count": r.read_count,
            "last_read_at": _iso(r.last_read_at)}


def grant_get(conn: Connection, user_id: int) -> dict:
    """本人當前的 wylao 授權（沒有則 grant 為 None），附回寫匯總和同意文本。"""
    r = _active(conn, user_id)
    checks = employer_counts(conn, user_id)
    return {"grant": _grant_out(r) if r else None, "consent_text": GRANT_CONSENT,
            "confirmed_skills": sum(1 for v in checks.values() if v["confirmed"])}


def grant_create(conn: Connection, user_id: int, agree: bool) -> dict:
    """授權 wylao 讀取：須 agree=True；撤回舊授權後新建（授權碼更換）。"""
    if agree is not True:
        raise WylaoError(400, "need_consent", "需要先勾选同意")
    now = _now()
    conn.execute(update(WylaoGrant).where(WylaoGrant.user_id == user_id, WylaoGrant.revoked_at.is_(None))
                 .values(revoked_at=now))
    ref = "pp_" + secrets.token_urlsafe(15)  # 23 字元、120 位隨機
    r = conn.execute(insert(WylaoGrant).values(user_id=user_id, ref=ref).returning(WylaoGrant)).first()
    _audit(conn, "user", "wylao.grant", f"user:{user_id}", {})
    return {"grant": _grant_out(r)}


def grant_revoke(conn: Connection, user_id: int) -> dict:
    """撤回授權：之後 wylao 不能再讀取或回寫；已回寫的匿名結果保留。"""
    n = conn.execute(update(WylaoGrant).where(WylaoGrant.user_id == user_id, WylaoGrant.revoked_at.is_(None))
                     .values(revoked_at=_now())).rowcount
    if n:
        _audit(conn, "user", "wylao.revoke", f"user:{user_id}", {})
    return {"revoked": n}


def _resolve(conn: Connection, ref) -> tuple[int, int]:
    """授權碼 → (grant_id, user_id)：不存在 404；已撤回或帳號停用 410。"""
    if not isinstance(ref, str) or not ref or len(ref) > 32:
        raise WylaoError(404, "unknown_candidate", "授权码不存在")
    r = conn.execute(select(WylaoGrant.id, WylaoGrant.user_id, WylaoGrant.revoked_at, User.status)
                     .join(User, User.id == WylaoGrant.user_id).where(WylaoGrant.ref == ref)).first()
    if r is None:
        raise WylaoError(404, "unknown_candidate", "授权码不存在")
    if r.revoked_at is not None or r.status != "active":
        raise WylaoError(410, "revoked", "候选人已撤回授权")
    return r.id, r.user_id


# ---------------- 僱主核實計數與階梯 ----------------

def employer_counts(conn: Connection, user_id: int) -> dict[str, dict]:
    """每項技能的正面僱主核實計數：{skill: {confirmed, interview, onboard}}（只計正面結果）。"""
    out: dict[str, dict] = {}
    for code, kind, n in conn.execute(select(EmployerCheck.skill_code, EmployerCheck.kind, func.count())
                                      .where(EmployerCheck.user_id == user_id, EmployerCheck.result.in_(POSITIVE))
                                      .group_by(EmployerCheck.skill_code, EmployerCheck.kind)):
        d = out.setdefault(code, {"confirmed": 0, "interview": 0, "onboard": 0})
        d[kind] = int(n)
        d["confirmed"] += int(n)
    return out


def sync_stage(conn: Connection, user_id: int, skill_code: str) -> dict | None:
    """有正面僱主核實且已到平台驗證 → 升「僱主確認」；返回階梯變化或 None。"""
    pos = conn.execute(select(func.count()).select_from(EmployerCheck).where(
        EmployerCheck.user_id == user_id, EmployerCheck.skill_code == skill_code,
        EmployerCheck.result.in_(POSITIVE))).scalar() or 0
    if not pos:
        return None
    r = conn.execute(update(UserSkillStatus).where(UserSkillStatus.user_id == user_id,
                                                   UserSkillStatus.skill_code == skill_code,
                                                   UserSkillStatus.stage == "platform_verified")
                     .values(stage="employer_confirmed", stage_at=_now(), updated_at=func.now()))
    return {"before": "platform_verified", "after": "employer_confirmed"} if r.rowcount else None


# ---------------- W1 查詢技能卡 ----------------

def _abs(url: str) -> str:
    return get_settings().PUBLIC_BASE_URL.rstrip("/") + url if url and url.startswith("/") else url


def card_for(conn: Connection, ref) -> dict:
    """W1：按授權碼返回僱主視角技能卡（文件鏈接轉絕對地址、附最近驗證日期和重新驗證提示日期）；讀取計數 +1。"""
    from . import card  # 延遲導入：card 依賴本模塊的 employer_counts

    gid, uid = _resolve(conn, ref)
    d = card.employer_view(conn, uid)
    for s in d["skills"]:
        s["last_verified_at"] = s.get("stage_at")
        rv = card.reverify(s["stage"], datetime.fromisoformat(s["stage_at"]) if s.get("stage_at") else None)
        s["reverify_at"] = rv["due_at"] if rv else None
        for w in s["works"]:
            for f in w["files"]:
                f["url"] = _abs(f["url"])
    d["summary_brief"] = {"platform_verified": d["summary"].get("platform_verified", 0),
                          "employer_confirmed": d["summary"].get("employer_confirmed", 0),
                          "practicing": d["summary"].get("passed_1", 0) + d["summary"].get("platform_initial", 0)}
    d["candidate_ref"] = ref
    conn.execute(update(WylaoGrant).where(WylaoGrant.id == gid)
                 .values(read_count=WylaoGrant.read_count + 1, last_read_at=_now()))
    return d


# ---------------- W2／W4 回寫 ----------------

def _parse_at(v) -> datetime:
    if not isinstance(v, str):
        raise WylaoError(400, "bad_time", "时间格式不对")
    try:
        t = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        raise WylaoError(400, "bad_time", "时间格式不对")
    if t.tzinfo is None:
        raise WylaoError(400, "bad_time", "时间需带时区")
    if t > _now() + timedelta(minutes=5):
        raise WylaoError(400, "bad_time", "时间不能晚于现在")
    return t


def write_checks(conn: Connection, kind: str, body: dict) -> dict:
    """W2（kind=interview）／W4（kind=onboard）回寫；全部校驗通過才寫入（一場一評：同結果重發視為重複，不同結果 409）。"""
    if kind not in RESULTS or not isinstance(body, dict):
        raise WylaoError(400, "bad_request", "请求格式不对")
    _, uid = _resolve(conn, body.get("candidate_ref"))
    ext = body.get("interview_id" if kind == "interview" else "case_id")
    if not isinstance(ext, str) or not ext.strip() or len(ext) > 64:
        raise WylaoError(400, "bad_ext_id", "缺少面试场次 ID" if kind == "interview" else "缺少办理个案 ID")
    ext = ext.strip()
    at = _parse_at(body.get("at"))
    role = body.get("actor_role") or ""
    if not isinstance(role, str) or len(role) > 32:
        raise WylaoError(400, "bad_role", "操作人角色过长")
    items = body.get("items")
    if not isinstance(items, list) or not items:
        raise WylaoError(400, "bad_items", "缺少技能核实项")
    want: dict[str, str] = {}
    for it in items:
        code = it.get("skill_code") if isinstance(it, dict) else None
        res = it.get("result") if isinstance(it, dict) else None
        if not isinstance(code, str) or res not in RESULTS[kind]:
            raise WylaoError(400, "bad_items", f"结果只能是 {'／'.join(RESULTS[kind])}")
        if code in want and want[code] != res:
            raise WylaoError(400, "bad_items", f"技能 {code} 重复且结果不同")
        want[code] = res
    known = set(conn.execute(select(Skill.code).where(Skill.code.in_(want))).scalars())
    if set(want) - known:
        raise WylaoError(400, "unknown_skill", "技能不存在：" + "、".join(sorted(set(want) - known)))
    prev = {r.skill_code: r.result for r in conn.execute(select(EmployerCheck.skill_code, EmployerCheck.result).where(
        EmployerCheck.kind == kind, EmployerCheck.ext_id == ext, EmployerCheck.user_id == uid))}
    clash = [c for c, r in want.items() if c in prev and prev[c] != r]
    if clash:
        raise WylaoError(409, "already_recorded", "一场一评，已记录不同结果：" + "、".join(sorted(clash)))
    if kind == "interview" and len(set(prev) | set(want)) > INTERVIEW_MAX_SKILLS:
        raise WylaoError(400, "too_many", f"每场面试最多核实 {INTERVIEW_MAX_SKILLS} 项技能")
    new = {c: r for c, r in want.items() if c not in prev}
    changes = {}
    for c, r in new.items():
        conn.execute(insert(EmployerCheck).values(user_id=uid, skill_code=c, kind=kind, ext_id=ext, result=r,
                                                  actor_role=role.strip(), occurred_at=at))
        from . import rechecks  # M17-12：否定結果 → 請用戶做一次複核（不公開、不直接改狀態）
        rechecks.on_employer(conn, uid, c, r, kind)
        if r in POSITIVE:
            chg = sync_stage(conn, uid, c)
            if chg:
                changes[c] = chg
    _audit(conn, "wylao", f"wylao.{kind}", f"user:{uid}",
           {"n_new": len(new), "n_dup": len(want) - len(new), "upgraded": sorted(changes)})
    return {"recorded": sorted(new), "duplicate": sorted(set(want) - set(new)), "stage_changes": changes}


def _audit(conn: Connection, actor: str, action: str, target: str, detail: dict) -> None:
    from .qbank import audit
    audit(conn, actor, action, target, detail, "")


def canonical_body(d: dict) -> bytes:
    """測試／wylao 示例用：把 dict 序列化成請求體（緊湊 UTF-8）。"""
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()
