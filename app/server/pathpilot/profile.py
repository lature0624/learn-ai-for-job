# 用途：M19-13 個人資料（2026-12-20，用戶定：參考 LinkedIn；自己填的標「本人填写」，驗證過的標「已验证」）。
#   - 三部分：工作經歷、項目（本表 profile_entries）、教育（education.py）；全部選填，不填不影響其他功能；
#   - 工作經歷不另做驗證：本人已驗證的工作身份（公司郵箱、社保／強積金）和這條的公司、崗位都一致，且驗證時間在任職期內，才標「已验证」；
#     讀取時現算，刪掉工作身份或改了公司、崗位就自動變回「本人填写」；
#   - 作品主頁只證明主頁是本人的，不證明任職，不算；項目沒有驗證方式，一律「本人填写」。
# 口徑（自行決定，已記入 PROJECT_STATUS）：
#   - 對雇主顯示另設開關，默認關：原「對雇主顯示身份」只承諾顯示驗證過的內容，不能借它把本人填寫的也公開；
#   - 工作經歷最多 10 條、項目最多 10 條；刪除即真刪。
# M20（2026-12-28，用戶：註冊用戶可以展示自己的作品鏈接）：加「作品」，只填標題、鏈接、一句說明，可選對應技能；和項目一樣一律「本人填写」，共用同一個僱主開關。
# M21（2026-12-28，用戶：第一期面向學生；作品可發佈供他人品評）：
#   - 基本信息（暱稱、城市、在找什麼、自我介紹）全部選填，和經歷共用僱主開關；steps 告訴前端還差哪幾項；
#   - 作品發佈＝在社群建一條 kind=work 的帖子，須有對應技能和至少 10 字說明，先審後公開；取消發佈連同點評一起刪除；
#   - 已發佈的作品改了標題、說明、鏈接或技能要重新審；被舉報或管理員處理過的，改了也不會自動恢復。
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import community, education
from .identity import BJ, METHOD_NAME, _err, _len, now
from .links import ad_flags
from .models import CardProfileSetting, CommunityPost, CommunityReply, EducationRecord, ProfileBasic, Skill, UserSkillStatus, WorkIdentity
from .models import ProfileEntry as P

KINDS = {"portfolio": "作品", "work": "工作经历", "project": "项目"}
MAX_PER_KIND = 10
NAME_MIN, NAME_MAX, ROLE_MAX, SUMMARY_MAX, URL_MAX = 2, 60, 30, 300, 300
YEAR_MIN = 1950
SEEKING = {"intern": "找实习", "campus": "找校招", "parttime": "找兼职", "job": "找工作", "none": "暂时不找"}
BASIC_MAX = {"nickname": 20, "city": 20, "intro": 200}
WORK_NOTE_MIN = 10  # 公開發佈的作品說明最少字數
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
        raise _err(400, "bad_name", f"{'公司' if work else KINDS[kind]}名称需 {NAME_MIN}–{NAME_MAX} 字")
    if not (1 if work else 0) <= _len(role) <= ROLE_MAX:
        raise _err(400, "bad_role", f"岗位需 1–{ROLE_MAX} 字" if work else f"角色最多 {ROLE_MAX} 字")
    if _len(summary) > SUMMARY_MAX:
        raise _err(400, "bad_summary", f"介绍最多 {SUMMARY_MAX} 字")
    if ad_flags(name, role, summary):
        raise _err(400, "ad", "内容里不能有联系方式或广告")
    if kind == "portfolio":      # 作品不問時間和角色，記下添加的月份
        url = _clean_url(d.get("url") or "")
        if not url:
            raise _err(400, "bad_url", "请填写作品链接")
        ym = now().astimezone(BJ).strftime("%Y-%m")
        return {"kind": kind, "name": name, "role": "", "start_ym": ym, "end_ym": ym, "summary": summary, "url": url, "skill_code": (d.get("skill_code") or "").strip()}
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


def view(r, idents: list, names: dict | None = None) -> dict:
    """一條經歷或項目。"""
    way = proof_of(r, idents)
    return {"id": r.id, "kind": r.kind, "name": r.name, "role": r.role, "start_ym": r.start_ym, "end_ym": r.end_ym,
            "summary": r.summary, "url": r.url, "skill_code": r.skill_code, "skill_name": (names or {}).get(r.skill_code, ""), "status": "verified" if way else "self",
            "status_name": "已验证" if way else "本人填写", "method_name": way}


def _entries(conn: Connection, user_id: int) -> dict:
    """工作經歷和項目：進行中的在前，其餘按結束、開始時間倒序。"""
    idents = conn.execute(select(WorkIdentity.__table__).where(WorkIdentity.user_id == user_id, WorkIdentity.status == "verified")).all()
    rows = conn.execute(select(P.__table__).where(P.user_id == user_id)).all()
    rows.sort(key=lambda r: (r.end_ym or "9999-99", r.start_ym, r.id), reverse=True)
    codes = {r.skill_code for r in rows if r.skill_code}
    names = dict(conn.execute(select(Skill.code, Skill.name).where(Skill.code.in_(codes))).all()) if codes else {}
    return {k: [view(r, idents, names) for r in rows if r.kind == k] for k in KINDS}


def _skills(conn: Connection, user_id: int) -> list[dict]:
    """作品可以對應的技能：本人過過題的，最近的在前。"""
    U = UserSkillStatus
    return [{"code": c, "name": n} for c, n in conn.execute(select(Skill.code, Skill.name).join(U, U.skill_code == Skill.code)
                                                            .where(U.user_id == user_id, U.passed_count > 0).order_by(U.updated_at.desc(), Skill.code))]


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


def basic(conn: Connection, user_id: int) -> dict:
    """基本信息；沒填過各項為空。"""
    B = ProfileBasic
    r = conn.execute(select(B.nickname, B.city, B.seeking, B.intro).where(B.user_id == user_id)).mappings().first()
    out = dict(r) if r else {"nickname": "", "city": "", "seeking": "", "intro": ""}
    return out | {"seeking_name": SEEKING.get(out["seeking"], "")}


def save_basic(conn: Connection, user_id: int, d: dict) -> dict:
    """保存基本信息（全部選填）。"""
    v = {k: " ".join((d.get(k) or "").split()) for k in ("nickname", "city")} | {"intro": (d.get("intro") or "").strip(), "seeking": d.get("seeking") or ""}
    for k, name in (("nickname", "昵称"), ("city", "城市"), ("intro", "自我介绍")):
        if _len(v[k]) > BASIC_MAX[k]:
            raise _err(400, "bad_" + k, f"{name}最多 {BASIC_MAX[k]} 字")
    if v["seeking"] and v["seeking"] not in SEEKING:
        raise _err(400, "bad_seeking", "请选择在找什么")
    if ad_flags(v["nickname"], v["city"], v["intro"]):
        raise _err(400, "ad", "内容里不能有联系方式或广告")
    conn.execute(insert(ProfileBasic).values(user_id=user_id, **v)
                 .on_conflict_do_update(index_elements=["user_id"], set_=v | {"updated_at": now()}))
    return {"basic": basic(conn, user_id)}


def _posts(conn: Connection, user_id: int) -> dict:
    """本人已發佈作品的狀態：{作品編號: {id, status, status_name, replies, author}}。"""
    C, R = CommunityPost, CommunityReply
    n = select(func.count()).select_from(R).where(R.post_id == C.id, R.status == "active").scalar_subquery()
    return {r.entry_id: {"id": r.id, "status": r.status, "status_name": community.STATUS_NAMES.get(r.status, r.status), "replies": r.n, "author": r.author}
            for r in conn.execute(select(C.entry_id, C.id, C.status, C.author, n.label("n")).where(C.user_id == user_id, C.entry_id.is_not(None)))}


def publish(conn: Connection, user_id: int, pid: int, sign: bool = False) -> dict:
    """把一件作品發佈到伙伴頁供人點評：先審後公開；sign 為真時署暱稱。"""
    e = conn.execute(select(P.__table__).where(P.id == pid, P.user_id == user_id, P.kind == "portfolio").with_for_update()).first()
    if not e:
        raise _err(404, "not_found", "没有找到这件作品")
    if conn.execute(select(CommunityPost.id).where(CommunityPost.entry_id == pid)).first():
        raise _err(409, "published", "这件作品已经发布了")
    if not e.skill_code:
        raise _err(400, "no_skill", "请先选择作品对应的技能")
    if _len(e.summary) < WORK_NOTE_MIN:
        raise _err(400, "short_note", f"请先写说明，至少 {WORK_NOTE_MIN} 字：你做了哪部分、用在哪里")
    name = basic(conn, user_id)["nickname"] if sign else ""
    if sign and not name:
        raise _err(400, "no_nickname", "请先在个人资料里填昵称")
    conn.execute(select(func.pg_advisory_xact_lock(58_000_000 + user_id)))  # 和發帖共用每日上限
    community._daily(conn, CommunityPost, user_id, community.DAILY_POSTS, "发布", now())
    conn.execute(CommunityPost.__table__.insert().values(user_id=user_id, skill_code=e.skill_code, kind="work", title=e.name, body=e.summary,
                                                         url=e.url, author=name, entry_id=pid, status="pending"))
    return {"post": _posts(conn, user_id)[pid]}


def unpublish(conn: Connection, user_id: int, pid: int) -> dict:
    """取消發佈：帖子和點評一起刪除，作品仍留在個人資料裡。"""
    if not conn.execute(delete(CommunityPost).where(CommunityPost.entry_id == pid, CommunityPost.user_id == user_id)).rowcount:
        raise _err(404, "not_found", "这件作品没有发布")
    community.purge_orphan_reports(conn)
    return {"ok": True}


def _sync_post(conn: Connection, pid: int) -> int | None:
    """作品改過後同步已發佈的帖子；內容有變就回到審核中，返回要重審的帖子編號。"""
    C = CommunityPost
    p = conn.execute(select(C.__table__).where(C.entry_id == pid).with_for_update()).first()
    if not p:
        return None
    e = conn.execute(select(P.__table__).where(P.id == pid)).first()
    v = {"title": e.name, "body": e.summary, "url": e.url, "skill_code": e.skill_code}
    if all(getattr(p, k) == x for k, x in v.items()):
        return None
    if not e.skill_code or _len(e.summary) < WORK_NOTE_MIN:
        raise _err(400, "short_note", f"已发布的作品要有对应技能和至少 {WORK_NOTE_MIN} 字说明；不想公开可先取消发布")
    again = p.status in ("active", "pending") or p.hide_reason == "ai"
    conn.execute(update(C).where(C.id == p.id).values(**v, **({"status": "pending", "hide_reason": "", "ai_check": None} if again else {})))
    return p.id if again else None


def _steps(d: dict) -> list[dict]:
    """學生資料的四步，按順序；前端據此提示下一步。"""
    b = d["basic"]
    return [{"code": "basic", "name": "基本信息", "done": bool(b["nickname"] and b["seeking"])}, {"code": "education", "name": "教育", "done": bool(d["education"])},
            {"code": "portfolio", "name": "作品", "done": bool(d["portfolio"])}, {"code": "experience", "name": "项目或实习", "done": bool(d["project"] or d["work"])}]


def mine(conn: Connection, user_id: int) -> dict:
    """本人視角：基本信息、教育、作品（含發佈狀態）、項目、經歷和開關。"""
    edu = education.mine(conn, user_id)["items"]
    out = _entries(conn, user_id) | {"education": [{k: v for k, v in x.items() if k != "draft"} for x in edu], "basic": basic(conn, user_id)}
    posts = _posts(conn, user_id)
    for x in out["portfolio"]:
        x["post"] = posts.get(x["id"])
    return out | {"steps": _steps(out), "seeking": [{"code": k, "name": n} for k, n in SEEKING.items()],
                  "skills": _skills(conn, user_id), "employer_visible": employer_visible(conn, user_id), "max": MAX_PER_KIND}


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
    b = basic(conn, user_id)
    if any(b.values()):
        out["basic"] = b
    return out if any(out.values()) else None


def save(conn: Connection, user_id: int, data: dict, pid: int | None = None) -> dict:
    """新增或修改一條；類型不能改。"""
    v, t = _clean(data), now()
    if v.get("skill_code") and not conn.execute(select(Skill.code).where(Skill.code == v["skill_code"])).first():
        raise _err(400, "bad_skill", "没有这项技能")
    if pid is not None and v["kind"] == "portfolio":      # 改標題或鏈接不改變添加的月份
        v = {k: x for k, x in v.items() if k not in ("start_ym", "end_ym")}
    if pid is None:
        conn.execute(select(func.pg_advisory_xact_lock(67_000_000 + user_id)))
        if conn.execute(select(func.count()).select_from(P).where(P.user_id == user_id, P.kind == v["kind"])).scalar_one() >= MAX_PER_KIND:
            raise _err(409, "too_many", f"{KINDS[v['kind']]}最多填 {MAX_PER_KIND} 条")
        pid = conn.execute(P.__table__.insert().values(user_id=user_id, created_at=t, updated_at=t, **v).returning(P.id)).scalar_one()
    elif not conn.execute(update(P).where(P.id == pid, P.user_id == user_id, P.kind == v["kind"]).values(updated_at=t, **v)).rowcount:
        raise _err(404, "not_found", "没有找到这条内容")
    again = _sync_post(conn, pid) if v["kind"] == "portfolio" else None
    return {"item": next(x for x in _entries(conn, user_id)[v["kind"]] if x["id"] == pid)} | ({"recheck": again} if again else {})


def remove(conn: Connection, user_id: int, pid: int) -> dict:
    """刪除一條。"""
    if not conn.execute(delete(P).where(P.id == pid, P.user_id == user_id)).rowcount:
        raise _err(404, "not_found", "没有找到这条内容")
    community.purge_orphan_reports(conn)  # 作品的帖子和點評已級聯刪除
    return {"ok": True}
