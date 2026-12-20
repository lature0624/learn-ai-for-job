# 用途：M19-13 個人資料（2026-12-20，用戶定：參考 LinkedIn；自己填的標「本人填写」，驗證過的標「已验证」）。
#   - 三部分：工作經歷、項目（本表 profile_entries）、教育（education.py）；全部選填，不填不影響其他功能；
#   - 工作經歷不另做驗證：本人已驗證的工作身份（公司郵箱、社保／強積金）和這條的公司、崗位都一致，且驗證時間在任職期內，才標「已验证」；
#     讀取時現算，刪掉工作身份或改了公司、崗位就自動變回「本人填写」；
#   - 作品主頁只證明主頁是本人的，不證明任職，不算；項目沒有驗證方式，一律「本人填写」。
# 口徑（自行決定，已記入 PROJECT_STATUS）：
#   - 對雇主顯示另設開關，默認關：原「對雇主顯示身份」只承諾顯示驗證過的內容，不能借它把本人填寫的也公開；
#   - 工作經歷最多 10 條、項目最多 10 條；刪除即真刪。
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import education
from .identity import BJ, METHOD_NAME, _err, _len, now
from .links import ad_flags
from .models import CardProfileSetting, EducationRecord, WorkIdentity
from .models import ProfileEntry as P

KINDS = {"work": "工作经历", "project": "项目"}
MAX_PER_KIND = 10
NAME_MIN, NAME_MAX, ROLE_MAX, SUMMARY_MAX, URL_MAX = 2, 60, 30, 300, 300
YEAR_MIN = 1950
PROOF_METHODS = ("email", "social")
_YM = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")


def _clean_url(raw: str) -> str:
    """項目鏈接：只收 http(s) 公網域名，不收帶帳號密碼的地址。"""
    u = (raw or "").strip()
    if not u:
        return ""
    try:
        p = urlsplit(u)
        host = p.hostname or ""
        ok = p.scheme in ("http", "https") and not p.username and not p.password
    except ValueError:
        ok, host = False, ""
    if not ok or not re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", host) or re.search(r"[\s<>\"'\\]", u) or len(u) > URL_MAX:
        raise _err(400, "bad_url", "链接需以 http:// 或 https:// 开头")
    return u


def _clean(d: dict) -> dict:
    """校驗並規整一條工作經歷或項目。"""
    kind = d.get("kind")
    if kind not in KINDS:
        raise _err(400, "bad_kind", "类型不正确")
    work = kind == "work"
    name, role = (" ".join((d.get(k) or "").split()) for k in ("name", "role"))
    summary = (d.get("summary") or "").strip()
    if not NAME_MIN <= _len(name) <= NAME_MAX:
        raise _err(400, "bad_name", f"{'公司' if work else '项目'}名称需 {NAME_MIN}–{NAME_MAX} 字")
    if not (1 if work else 0) <= _len(role) <= ROLE_MAX:
        raise _err(400, "bad_role", f"岗位需 1–{ROLE_MAX} 字" if work else f"角色最多 {ROLE_MAX} 字")
    if _len(summary) > SUMMARY_MAX:
        raise _err(400, "bad_summary", f"介绍最多 {SUMMARY_MAX} 字")
    if ad_flags(name, role, summary):
        raise _err(400, "ad", "内容里不能有联系方式或广告")
    a, b, cur = d.get("start_ym") or "", d.get("end_ym") or "", now().astimezone(BJ).strftime("%Y-%m")
    if not _YM.fullmatch(a) or a > cur or int(a[:4]) < YEAR_MIN:
        raise _err(400, "bad_time", "开始时间不正确")
    if b and (not _YM.fullmatch(b) or b > cur or b < a):
        raise _err(400, "bad_time", "结束时间不正确")
    return {"kind": kind, "name": name, "role": role, "start_ym": a, "end_ym": b, "summary": summary,
            "url": "" if work else _clean_url(d.get("url") or "")}


def _norm(s: str) -> str:
    return "".join((s or "").split()).lower()


def proof_of(r, idents: list) -> str:
    """這條工作經歷由哪種方式證實；沒有返回空（純函數）。"""
    if r.kind != "work":
        return ""
    for w in idents:
        ym = w.verified_at.astimezone(BJ).strftime("%Y-%m") if w.verified_at else ""
        if (w.method in PROOF_METHODS and w.status == "verified" and ym and r.start_ym <= ym and (not r.end_ym or ym <= r.end_ym)
                and _norm(w.company) == _norm(r.name) and _norm(w.title) == _norm(r.role)):
            return METHOD_NAME[w.method]
    return ""


def view(r, idents: list) -> dict:
    """一條經歷或項目。"""
    way = proof_of(r, idents)
    return {"id": r.id, "kind": r.kind, "name": r.name, "role": r.role, "start_ym": r.start_ym, "end_ym": r.end_ym,
            "summary": r.summary, "url": r.url, "status": "verified" if way else "self",
            "status_name": "已验证" if way else "本人填写", "method_name": way}


def _entries(conn: Connection, user_id: int) -> dict:
    """工作經歷和項目：進行中的在前，其餘按結束、開始時間倒序。"""
    idents = conn.execute(select(WorkIdentity.__table__).where(WorkIdentity.user_id == user_id, WorkIdentity.status == "verified")).all()
    rows = conn.execute(select(P.__table__).where(P.user_id == user_id)).all()
    rows.sort(key=lambda r: (r.end_ym or "9999-99", r.start_ym, r.id), reverse=True)
    return {k: [view(r, idents) for r in rows if r.kind == k] for k in KINDS}


def employer_visible(conn: Connection, user_id: int) -> bool:
    """本人是否打開「對雇主顯示個人資料」（沒有記錄＝關）。"""
    return bool(conn.execute(select(CardProfileSetting.profile_employer_visible)
                             .where(CardProfileSetting.user_id == user_id)).scalar_one_or_none())


def set_employer_visible(conn: Connection, user_id: int, value: bool) -> dict:
    """設置個人資料是否出現在僱主視角；不影響身份開關。"""
    v = bool(value)
    conn.execute(insert(CardProfileSetting).values(user_id=user_id, profile_employer_visible=v)
                 .on_conflict_do_update(index_elements=["user_id"],
                                        set_={"profile_employer_visible": v, "updated_at": datetime.now(timezone.utc)}))
    return {"employer_visible": v}


def mine(conn: Connection, user_id: int) -> dict:
    """本人視角：工作經歷、項目、教育和開關。"""
    edu = education.mine(conn, user_id)["items"]
    return _entries(conn, user_id) | {"education": [{k: v for k, v in x.items() if k != "draft"} for x in edu],
                                      "employer_visible": employer_visible(conn, user_id), "max": MAX_PER_KIND}


def for_employer(conn: Connection, user_id: int) -> dict | None:
    """僱主視角：開關關閉或沒有內容返回 None；審核中、未通過的教育背景一律只標「本人填写」，不透露審核情況。"""
    if not employer_visible(conn, user_id):
        return None
    E = EducationRecord
    rows = conn.execute(select(E.__table__).where(E.user_id == user_id, E.status != "removed")
                        .order_by(E.end_year.desc(), E.id.desc())).all()
    edu = []
    for r in rows:
        ok = r.status == "verified"
        edu.append({k: v for k, v in education.view(r).items()
                    if k in ("school", "major", "degree_name", "studying", "start_year", "end_year")}
                   | {"status": "verified" if ok else "self", "status_name": "已验证" if ok else "本人填写",
                      "method_name": education.METHOD_NAME.get(r.method, "") if ok else ""})
    out = {k: [{a: b for a, b in x.items() if a != "id"} for x in v] for k, v in _entries(conn, user_id).items()} | {"education": edu}
    return out if any(out.values()) else None


def save(conn: Connection, user_id: int, data: dict, pid: int | None = None) -> dict:
    """新增或修改一條；類型不能改。"""
    v, t = _clean(data), now()
    if pid is None:
        conn.execute(select(func.pg_advisory_xact_lock(67_000_000 + user_id)))
        if conn.execute(select(func.count()).select_from(P).where(P.user_id == user_id, P.kind == v["kind"])).scalar_one() >= MAX_PER_KIND:
            raise _err(409, "too_many", f"{KINDS[v['kind']]}最多填 {MAX_PER_KIND} 条")
        pid = conn.execute(P.__table__.insert().values(user_id=user_id, created_at=t, updated_at=t, **v).returning(P.id)).scalar_one()
    elif not conn.execute(update(P).where(P.id == pid, P.user_id == user_id, P.kind == v["kind"]).values(updated_at=t, **v)).rowcount:
        raise _err(404, "not_found", "没有找到这条内容")
    return {"item": next(x for x in _entries(conn, user_id)[v["kind"]] if x["id"] == pid)}


def remove(conn: Connection, user_id: int, pid: int) -> dict:
    """刪除一條。"""
    if not conn.execute(delete(P).where(P.id == pid, P.user_id == user_id)).rowcount:
        raise _err(404, "not_found", "没有找到这条内容")
    return {"ok": True}
