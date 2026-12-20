# 用途：M19-12 教育背景（2026-12-20，用戶定：必須滿足在校學生的教育背景資料和認證）。
#   - 用戶自己填學校、專業、學歷、在讀／畢業、入學和畢業年份；不驗證也能用全部功能；
#   - 驗證二選一：①學校郵箱驗證碼（identity 的發碼和核碼）；②學信網在線驗證報告／學生證截圖（identity_proofs 的上傳和
#     後台確認，出結論即刪圖，不用 AI 識別）；
#   - 驗證過的顯示「已验证：学校 · 专业 · 方式 · 时间」，經 badges 顯示在「我的」、技能卡和僱主頁（同一個「對雇主顯示身份」開關）。
# 口徑（自行決定，已記入 PROJECT_STATUS）：
#   - 學校郵箱只證明學校，專業和學歷仍是本人填寫，所以顯示時帶上郵箱域名，僱主自己看得出是哪所學校；
#   - 改了學校、專業或學歷，驗證作廢、須重驗；只改在讀／畢業和年份不影響；
#   - 每人最多 5 條；同一時間只能有 1 份學歷證明在審核；刪除時清空內容、保留空記錄，避免靠刪除繞過發碼次數限制；
#   - 沒有專用域名的海外學校（如加拿大、德國）郵箱不認，改用學生證。
from __future__ import annotations

import re
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection

from . import identity, identity_proofs
from .identity import BJ, _err, _len, now
from .links import ad_flags
from .models import EducationRecord as E
from .models import IdentityEmailCode, IdentityProof

DEGREES = {"vocational": "中专", "college": "大专", "bachelor": "本科", "master": "硕士", "doctor": "博士", "other": "其他"}
STATUS_NAME = {"self": "本人填写", "pending": "审核中", "verified": "已验证", "rejected": "未通过"}
METHOD_NAME = {"email": "学校邮箱", "proof": "学历证明"}
MAX_RECORDS = 5
SCHOOL_MIN, SCHOOL_MAX, MAJOR_MAX = 2, 60, 40
YEAR_MIN, YEARS_AHEAD = 1950, 10
# 學校郵箱域名：x.edu、x.edu.cn、x.ac.uk 等；edu.kg 可任意註冊，不算
_SCHOOL_DOMAIN = re.compile(r"(^|\.)[a-z0-9-]+\.(edu|(edu|ac)\.[a-z]{2})$")
_OPEN_SUFFIX = (".edu.kg",)


def is_school_domain(domain: str) -> bool:
    """是否學校郵箱域名（只有 edu.cn 這類後綴本身不算）。"""
    d = (domain or "").lower().strip(".")
    if re.fullmatch(r"(edu|ac)\.[a-z]{2}", d) or d.endswith(_OPEN_SUFFIX):
        return False
    return bool(_SCHOOL_DOMAIN.search(d))


def _clean(d: dict) -> dict:
    """校驗並規整表單。"""
    school, major = " ".join((d.get("school") or "").split()), " ".join((d.get("major") or "").split())
    if not SCHOOL_MIN <= _len(school) <= SCHOOL_MAX:
        raise _err(400, "bad_school", f"学校名称需 {SCHOOL_MIN}–{SCHOOL_MAX} 字")
    if not 1 <= _len(major) <= MAJOR_MAX:
        raise _err(400, "bad_major", f"专业需 1–{MAJOR_MAX} 字")
    if ad_flags(school, major):
        raise _err(400, "ad", "学校或专业里不能有联系方式或广告")
    if d.get("degree") not in DEGREES:
        raise _err(400, "bad_degree", "请选择学历")
    studying, a, b, y = bool(d.get("studying")), int(d.get("start_year") or 0), int(d.get("end_year") or 0), now().astimezone(BJ).year
    if not YEAR_MIN <= a <= y:
        raise _err(400, "bad_year", "入学年份不正确")
    if not a <= b <= y + YEARS_AHEAD:
        raise _err(400, "bad_year", "毕业年份不正确")
    if studying and b < y:
        raise _err(400, "bad_year", "在读的预计毕业年份不能早于今年")
    if not studying and b > y:
        raise _err(400, "bad_year", "还没毕业请选「在读」")
    return {"school": school, "major": major, "degree": d["degree"], "studying": studying, "start_year": a, "end_year": b}


def label(r) -> str:
    """已驗證文案；未驗證返回空。學校郵箱帶域名，不含完整郵箱。"""
    if r.status != "verified":
        return ""
    way = METHOD_NAME.get(r.method, r.method) + (f" {r.detail}" if r.method == "email" and r.detail else "")
    t = r.verified_at.astimezone(BJ).strftime("%Y-%m-%d") if r.verified_at else ""
    return "已验证：" + " · ".join(x for x in (r.school, r.major, way, t) if x)


def view(r) -> dict:
    """本人視角的一條教育背景。"""
    return {"id": r.id, "school": r.school, "major": r.major, "degree": r.degree, "degree_name": DEGREES.get(r.degree, r.degree),
            "studying": r.studying, "start_year": r.start_year, "end_year": r.end_year, "status": r.status,
            "status_name": STATUS_NAME.get(r.status, r.status), "method": r.method, "label": label(r),
            "note": r.note if r.status == "rejected" else ""}


def _get(conn: Connection, user_id: int, eid: int):
    r = conn.execute(select(E.__table__).where(E.id == eid, E.user_id == user_id, E.status != "removed")
                     .with_for_update()).first()
    if not r:
        raise _err(404, "not_found", "没有找到这条教育背景")
    return r


def _view_of(conn: Connection, eid: int) -> dict:
    return view(conn.execute(select(E.__table__).where(E.id == eid)).one())


def mine(conn: Connection, user_id: int) -> dict:
    """我的教育背景（新的在前），附每條的證明草稿、選項和郵箱驗證是否開放。"""
    rows = conn.execute(select(E.__table__).where(E.user_id == user_id, E.status != "removed")
                        .order_by(E.end_year.desc(), E.id.desc())).all()
    return {"items": [view(r) | {"draft": identity_proofs.draft_of(conn, user_id, r.id)} for r in rows],
            "degrees": [{"code": k, "name": v} for k, v in DEGREES.items()],
            "kinds": [{"code": k, "name": v} for k, v in identity_proofs.EDU_KINDS.items()],
            "email_open": identity.mail_open(), "max": MAX_RECORDS}


def public_list(conn: Connection, user_id: int) -> list[dict]:
    """他人可見的教育背景：只有驗證過的。"""
    rows = conn.execute(select(E.__table__).where(E.user_id == user_id, E.status == "verified")
                        .order_by(E.end_year.desc(), E.id.desc())).all()
    return [{"label": label(r), "method": r.method, "verified_at": r.verified_at.isoformat() if r.verified_at else None}
            for r in rows]


def save(conn: Connection, user_id: int, data: dict, eid: int | None = None) -> dict:
    """新增或修改；改了學校、專業、學歷則驗證作廢。"""
    v, t = _clean(data), now()
    if eid is None:
        conn.execute(select(func.pg_advisory_xact_lock(66_000_000 + user_id)))
        if conn.execute(select(func.count()).select_from(E).where(E.user_id == user_id, E.status != "removed")).scalar_one() \
                >= MAX_RECORDS:
            raise _err(409, "too_many", f"最多填 {MAX_RECORDS} 条教育背景")
        eid = conn.execute(E.__table__.insert().values(user_id=user_id, status="self", created_at=t, updated_at=t, **v)
                           .returning(E.id)).scalar_one()
        return {"item": _view_of(conn, eid)}
    r = _get(conn, user_id, eid)
    if r.status == "pending":
        raise _err(409, "pending", "审核中不能修改，可先撤回")
    if any(getattr(r, k) != v[k] for k in ("school", "major", "degree")):
        v |= {"status": "self", "method": "", "detail": "", "note": "", "verified_at": None}
    conn.execute(update(E).where(E.id == eid).values(updated_at=t, **v))
    return {"item": _view_of(conn, eid)}


def remove(conn: Connection, user_id: int, eid: int, media_root: Path | None = None) -> dict:
    """刪除：先刪證明截圖，再清空內容。"""
    _get(conn, user_id, eid)
    identity_proofs.withdraw_edu(conn, user_id, eid, media_root)
    conn.execute(update(IdentityProof).where(IdentityProof.edu_id == eid).values(company="", title=""))
    conn.execute(update(IdentityEmailCode).where(IdentityEmailCode.edu_id == eid).values(company="", expires_at=now()))
    conn.execute(update(E).where(E.id == eid).values(status="removed", school="", major="", method="", detail="", note="",
                                                     verified_at=None, updated_at=now()))
    return {"ok": True}


# ---------------- 驗證 ----------------

def _for_verify(conn: Connection, user_id: int, eid: int):
    r = _get(conn, user_id, eid)
    if r.status == "verified":
        raise _err(409, "verified", "这条教育背景已经验证过了")
    if r.status == "pending":
        raise _err(409, "pending", "学历证明正在审核，可先撤回")
    return r


def _mail(code: str) -> tuple[str, str]:
    mins = int(identity.CODE_TTL.total_seconds() // 60)
    return ("Transkill 教育背景验证码", f"您好：\n\n您正在 Transkill 验证教育背景，验证码是 {code}，{mins} 分钟内有效。\n"
            "如非本人操作，请忽略本邮件，您的邮箱不会被记录。\n\nTranskill")


def send_code(conn: Connection, user_id: int, eid: int, email: str, ip: str = "") -> dict:
    """向學校郵箱發驗證碼；次數限制和公司郵箱合併計算。"""
    r = _for_verify(conn, user_id, eid)
    email, domain = identity.normalize_email(email)
    if not is_school_domain(domain):
        raise _err(400, "not_school", "这不是学校邮箱，可以改用学生证或学信网报告")
    if not identity.mail_open():
        raise _err(503, "mail_closed", "学校邮箱验证暂未开放")
    return identity.issue_code(conn, user_id, email, domain, r.school, "", ip, _mail, eid)


def verify_code(conn: Connection, user_id: int, eid: int, email: str, code: str) -> dict:
    """核對驗證碼，通過即標為已驗證。"""
    _for_verify(conn, user_id, eid)
    row = identity.consume_code(conn, user_id, email, code, eid)
    t = now()
    conn.execute(update(E).where(E.id == eid).values(status="verified", method="email", detail=f"@{row.domain}", note="",
                                                     verified_at=t, updated_at=t))
    return {"item": _view_of(conn, eid)}


def add_file(conn: Connection, user_id: int, eid: int, filename: str, fobj: BinaryIO, media_root: Path | None = None) -> dict:
    """上傳一張學歷證明截圖到草稿。"""
    _for_verify(conn, user_id, eid)
    return identity_proofs.add_file(conn, user_id, filename, fobj, media_root, eid)


def remove_file(conn: Connection, user_id: int, eid: int, n: int, media_root: Path | None = None) -> dict:
    """刪草稿裡的第 n 張。"""
    _for_verify(conn, user_id, eid)
    return identity_proofs.remove_file(conn, user_id, n, media_root, eid)


def submit(conn: Connection, user_id: int, eid: int, kind: str, masked: bool) -> dict:
    """提交學歷證明，等管理員確認。"""
    r = _for_verify(conn, user_id, eid)
    identity_proofs.submit_edu(conn, user_id, eid, r.school, r.major, kind, masked)
    conn.execute(update(E).where(E.id == eid).values(status="pending", note="", updated_at=now()))
    return {"item": _view_of(conn, eid), "review_days": identity_proofs.REVIEW_DAYS}


def withdraw(conn: Connection, user_id: int, eid: int, media_root: Path | None = None) -> dict:
    """撤回審核中的證明並刪圖，回到「本人填写」。"""
    if _get(conn, user_id, eid).status != "pending":
        raise _err(409, "not_pending", "没有审核中的证明")
    identity_proofs.withdraw_edu(conn, user_id, eid, media_root)
    conn.execute(update(E).where(E.id == eid).values(status="self", updated_at=now()))
    return {"item": _view_of(conn, eid)}


def on_proof_decided(conn: Connection, eid: int, ok: bool, note: str = "", school: str = "", major: str = "") -> None:
    """證明出結論（identity_proofs.decide／cleanup 調用）；通過時可按證明改學校和專業。"""
    t = now()
    vals: dict = {"status": "verified" if ok else "rejected", "note": "" if ok else note, "updated_at": t}
    if ok:
        vals |= {"method": "proof", "detail": "", "verified_at": t}
        school, major = school.strip(), major.strip()
        if school and not SCHOOL_MIN <= _len(school) <= SCHOOL_MAX or _len(major) > MAJOR_MAX:
            raise _err(400, "bad_school", "学校或专业长度不对")
        vals |= ({"school": school} if school else {}) | ({"major": major} if major else {})
    conn.execute(update(E).where(E.id == eid, E.status == "pending").values(**vals))
