# 用途：M8-4 學習小組後端（2026-12-02）：PRD 4.7 F-COM「學習小組 3–5 人」。
#   - 小組屬於一項技能；任何登錄用戶可建組（自己即組長），憑 8 位邀請碼加入，可隨時退出；
#   - 組內帖子沿用社群帖子（community_posts.group_id），同樣先審後發、可回覆、可舉報，只當前組員可見，不進公開列表；
#   - 派單避嫌（F-REV-3）：曾經同組（含已退出）的兩人互不評審 → dispatch.relation_blocked 調用 shared_group。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 人數上限 5；不足 3 人顯示「组队中，还差 n 人」，組內功能照常可用；
#   - 每人同時最多在 3 個小組；組名 2–20 字、簡介 0–200 字，本機規則攔截引流和聯繫方式（只組員和持邀請碼者可見，不走 AI 預審）；
#   - 邀請碼所有組員可見，組長可重置（舊碼即失效）；暫不設踢人（不良內容走舉報）；
#   - 組長退出 → 轉給最早加入的組員；最後一人退出 → 小組解散（closed），組內帖子保留不再展示；
#   - 不展示組員身份，只標「我」「组长」和人數；退出後看不到組內帖子，自己發的帖子留在組內（退出前可自行刪除）；
#   - 帳號注銷：先按退出處理（轉組長／解散），成員記錄隨帳號刪除。
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Connection

from .community import CommunityError
from .links import ad_flags
from .models import CommunityPost, Skill, StudyGroup, StudyGroupMember

MIN_SIZE, MAX_SIZE = 3, 5
MAX_GROUPS_PER_USER = 3
NAME_MIN, NAME_MAX = 2, 20
INTRO_MAX = 200
CODE_LEN = 8
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉易混的 0 O 1 I
LOCK_BASE = 61_000_000

G, M = StudyGroup, StudyGroupMember


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_code() -> str:
    """生成邀請碼（8 位，大寫字母＋數字，去掉易混字符）。"""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))


def norm_code(code: str) -> str:
    """用戶輸入的邀請碼：去空格、轉大寫。"""
    return "".join((code or "").split()).upper()[:CODE_LEN + 4]


def size_note(n: int) -> str:
    """人數說明：不足 3 人為組隊中。"""
    if n >= MAX_SIZE:
        return "已满员"
    if n < MIN_SIZE:
        return f"组队中，还差 {MIN_SIZE - n} 人"
    return f"还可加入 {MAX_SIZE - n} 人"


# ---------------- 內部 ----------------

def _lock_user(conn: Connection, user_id: int) -> None:
    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_BASE + user_id})


def _current_ids(conn: Connection, group_id: int) -> list[int]:
    """當前組員 id（按加入時間）。"""
    return list(conn.execute(select(M.user_id).where(M.group_id == group_id, M.left_at.is_(None))
                             .order_by(M.joined_at, M.user_id)).scalars())


def _my_count(conn: Connection, user_id: int) -> int:
    return conn.execute(select(func.count()).select_from(M).join(G, G.id == M.group_id).where(
        M.user_id == user_id, M.left_at.is_(None), G.status == "active")).scalar_one()


def is_member(conn: Connection, group_id: int, user_id: int | None) -> bool:
    """是否為仍有效小組的當前組員。"""
    if user_id is None:
        return False
    return conn.execute(select(func.count()).select_from(M).join(G, G.id == M.group_id).where(
        M.group_id == group_id, M.user_id == user_id, M.left_at.is_(None), G.status == "active")).scalar_one() > 0


def require_member(conn: Connection, group_id: int, user_id: int | None):
    """組內操作前檢查：不是當前組員一律 404（不透露小組是否存在）；返回小組行。"""
    if user_id is None:
        raise CommunityError(401, "login", "请先登录")
    if not is_member(conn, group_id, user_id):
        raise CommunityError(404, "no_group", "小组不存在或你不是组员")
    return conn.execute(select(G).where(G.id == group_id)).mappings().first()


def _check_name_intro(name: str, intro: str) -> tuple[str, str]:
    name, intro = (name or "").strip(), (intro or "").strip()
    if not NAME_MIN <= len(name) <= NAME_MAX:
        raise CommunityError(400, "bad_name", f"组名需 {NAME_MIN}–{NAME_MAX} 字")
    if len(intro) > INTRO_MAX:
        raise CommunityError(400, "bad_intro", f"简介最多 {INTRO_MAX} 字")
    flags = ad_flags(name, intro)
    if flags:
        raise CommunityError(400, "ad_text", "内容含引流或联系方式（" + "、".join(flags) + "），请删掉后再提交")
    return name, intro


def _out(conn: Connection, g, user_id: int, with_code: bool = True) -> dict:
    ids = _current_ids(conn, g["id"])
    sk = conn.execute(select(Skill.name).where(Skill.code == g["skill_code"])).scalar() or g["skill_code"]
    out = {"id": g["id"], "skill_code": g["skill_code"], "skill_name": sk, "name": g["name"], "intro": g["intro"],
           "members": len(ids), "max_size": MAX_SIZE, "min_size": MIN_SIZE, "size_note": size_note(len(ids)),
           "forming": len(ids) < MIN_SIZE, "full": len(ids) >= MAX_SIZE, "is_owner": g["owner_id"] == user_id,
           "status": g["status"], "created_at": g["created_at"].isoformat()}
    if with_code:
        out["invite_code"] = g["invite_code"]
    return out


def _unique_code(conn: Connection) -> str:
    for _ in range(20):
        c = new_code()
        if not conn.execute(select(G.id).where(G.invite_code == c)).first():
            return c
    raise RuntimeError("邀請碼生成失敗")


# ---------------- 建組、加入、退出 ----------------

def create(conn: Connection, user_id: int, skill_code: str, name: str, intro: str = "") -> dict:
    """建組：自己為組長和第一位組員；受每人小組數上限約束。"""
    if not conn.execute(select(Skill.code).where(Skill.code == skill_code)).first():
        raise CommunityError(404, "no_skill", "未知技能")
    name, intro = _check_name_intro(name, intro)
    _lock_user(conn, user_id)
    if _my_count(conn, user_id) >= MAX_GROUPS_PER_USER:
        raise CommunityError(409, "too_many", f"每人最多同时加入 {MAX_GROUPS_PER_USER} 个小组")
    gid = conn.execute(G.__table__.insert().values(skill_code=skill_code, name=name, intro=intro, owner_id=user_id,
                                                   invite_code=_unique_code(conn)).returning(G.id)).scalar_one()
    conn.execute(M.__table__.insert().values(group_id=gid, user_id=user_id))
    return get(conn, user_id, gid)


def _by_code(conn: Connection, code: str, lock: bool = False):
    q = select(G).where(G.invite_code == norm_code(code), G.status == "active")
    if lock:
        q = q.with_for_update()
    g = conn.execute(q).mappings().first()
    if not g:
        raise CommunityError(404, "bad_code", "邀请码无效或小组已解散")
    return g


def preview(conn: Connection, user_id: int, code: str) -> dict:
    """憑邀請碼預覽小組（加入前確認）：不含邀請碼和組員信息。"""
    g = _by_code(conn, code)
    out = _out(conn, g, user_id, with_code=False)
    out["joined"] = is_member(conn, g["id"], user_id)
    return out


def join(conn: Connection, user_id: int, code: str) -> dict:
    """憑邀請碼加入：小組有效、未滿 5 人、本人未在組內、未超每人小組數；退出過的可重新加入。"""
    _lock_user(conn, user_id)
    g = _by_code(conn, code, lock=True)  # 鎖小組行，併發加入不超員
    if is_member(conn, g["id"], user_id):
        raise CommunityError(409, "already", "你已经在这个小组里")
    if len(_current_ids(conn, g["id"])) >= MAX_SIZE:
        raise CommunityError(409, "full", f"小组已满 {MAX_SIZE} 人")
    if _my_count(conn, user_id) >= MAX_GROUPS_PER_USER:
        raise CommunityError(409, "too_many", f"每人最多同时加入 {MAX_GROUPS_PER_USER} 个小组")
    t = now()
    n = conn.execute(update(M).where(M.group_id == g["id"], M.user_id == user_id).values(joined_at=t, left_at=None)).rowcount
    if not n:
        conn.execute(M.__table__.insert().values(group_id=g["id"], user_id=user_id, joined_at=t))
    return get(conn, user_id, g["id"])


def _leave(conn: Connection, group_id: int, user_id: int) -> dict:
    """退出處理（已確認是組員）：組長退出轉給最早加入的組員；無人則解散。"""
    t = now()
    g = conn.execute(select(G).where(G.id == group_id).with_for_update()).mappings().first()
    conn.execute(update(M).where(M.group_id == group_id, M.user_id == user_id).values(left_at=t))
    rest = _current_ids(conn, group_id)
    if not rest:
        conn.execute(update(G).where(G.id == group_id).values(status="closed", closed_at=t, owner_id=None))
        return {"left": True, "closed": True}
    if g["owner_id"] == user_id or g["owner_id"] is None:
        conn.execute(update(G).where(G.id == group_id).values(owner_id=rest[0]))
    return {"left": True, "closed": False}


def leave(conn: Connection, user_id: int, group_id: int) -> dict:
    """本人退出小組。"""
    require_member(conn, group_id, user_id)
    return {"id": group_id} | _leave(conn, group_id, user_id)


def reset_code(conn: Connection, user_id: int, group_id: int) -> dict:
    """組長重置邀請碼（舊碼即失效）。"""
    g = require_member(conn, group_id, user_id)
    if g["owner_id"] != user_id:
        raise CommunityError(403, "not_owner", "只有组长可以重置邀请码")
    c = _unique_code(conn)
    conn.execute(update(G).where(G.id == group_id).values(invite_code=c))
    return {"id": group_id, "invite_code": c}


def on_account_delete(conn: Connection, user_id: int) -> int:
    """帳號注銷前調用：逐個小組按退出處理；返回處理的小組數。"""
    gids = list(conn.execute(select(M.group_id).join(G, G.id == M.group_id).where(
        M.user_id == user_id, M.left_at.is_(None), G.status == "active")).scalars())
    for gid in gids:
        _leave(conn, gid, user_id)
    return len(gids)


# ---------------- 查看 ----------------

def get(conn: Connection, user_id: int, group_id: int) -> dict:
    """小組詳情（只當前組員）：含邀請碼、人數、我是否組長、組內帖子數。"""
    g = require_member(conn, group_id, user_id)
    out = _out(conn, g, user_id)
    out["posts"] = conn.execute(select(func.count()).select_from(CommunityPost).where(
        CommunityPost.group_id == group_id, CommunityPost.status == "active")).scalar_one()
    return out


def mine(conn: Connection, user_id: int) -> dict:
    """我當前所在的小組（新加入在前）。"""
    rows = conn.execute(select(G).join(M, M.group_id == G.id).where(
        M.user_id == user_id, M.left_at.is_(None), G.status == "active").order_by(M.joined_at.desc())).mappings().all()
    return {"items": [_out(conn, g, user_id) for g in rows], "max_groups": MAX_GROUPS_PER_USER,
            "max_size": MAX_SIZE, "min_size": MIN_SIZE}


# ---------------- 派單避嫌 ----------------

def shared_group(conn: Connection, a: int, b: int) -> bool:
    """兩人是否曾在同一小組（含已退出、已解散），供派單 relation_blocked 使用。"""
    if a == b:
        return False
    m2 = StudyGroupMember.__table__.alias("m2")
    return conn.execute(select(func.count()).select_from(M).join(m2, m2.c.group_id == M.group_id).where(
        M.user_id == a, m2.c.user_id == b)).scalar_one() > 0
