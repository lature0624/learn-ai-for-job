# 用途：M8-10 身份展示（2026-12-02，PRD 4.10 F-PTS、4.9 F-IDV）。
#       匯總用戶的身份：評審員（可接單的技能）、資深評審、種子評審、幫扶成功數、已驗證工作身份。
#       顯示位置：本人「我的」頁、本人技能卡；僱主視角（分享鏈接／wylao）只在本人打開「對雇主顯示身份」後才帶上。
#       保守口徑（待用戶確認）：① 評審員類身份只計 status=active（已校準、未暫停／撤銷）；種子評審須 active 才顯示；
#       ② 對雇主顯示默認關閉（工作身份含公司和崗位，屬本人主動公開的信息）；③ 同行視角、社群帖子暫不顯示身份。
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import education, identity, mentoring
from .models import CardProfileSetting, ReviewerGrant, Skill

DEFAULT_EMPLOYER_VISIBLE = False


def roles(grants: list[dict], names: dict[str, str]) -> list[dict]:
    """由評審授權算出身份標籤（純函數）：評審員／資深評審／種子評審，各附技能名清單；只計 active。"""
    act = [g for g in grants if g["status"] == "active"]
    out = []
    for key, name, pick in (("reviewer", "评审员", lambda g: True),
                            ("senior", "资深评审", lambda g: g["senior"]),
                            ("seed", "种子评审", lambda g: g["source"] == "seed")):
        codes = sorted(g["skill_code"] for g in act if pick(g))
        if codes:
            out.append({"key": key, "name": name, "skills": [names.get(c, c) for c in codes]})
    return out


def labels(b: dict) -> list[str]:
    """把身份匯總轉成一行一條的展示文案（純函數，前端也有同名實現）。"""
    out = [f"{r['name']}（{'、'.join(r['skills'])}）" for r in b.get("roles", [])]
    if b.get("mentor_success"):
        out.append(f"帮扶成功 {b['mentor_success']} 人")
    out += [w["label"] for w in b.get("work_identities", []) + b.get("education", []) if w.get("label")]
    return out


def collect(conn: Connection, user_id: int) -> dict:
    """本人身份匯總（評審身份、幫扶成功數、已驗證工作身份），不含開關。"""
    gs = [dict(r._mapping) for r in conn.execute(
        select(ReviewerGrant.skill_code, ReviewerGrant.status, ReviewerGrant.senior, ReviewerGrant.source)
        .where(ReviewerGrant.user_id == user_id))]
    names = dict(conn.execute(select(Skill.code, Skill.name).where(
        Skill.code.in_([g["skill_code"] for g in gs]))).all()) if gs else {}
    wi = [{"label": w["label"], "method": w.get("method"), "verified_at": w.get("verified_at")}
          for w in identity.public_list(conn, user_id)]
    b = {"roles": roles(gs, names), "mentor_success": mentoring.success_count(conn, user_id), "work_identities": wi,
         "education": education.public_list(conn, user_id)}  # M19-12：只有驗證過的
    b["labels"] = labels(b)
    return b


def employer_visible(conn: Connection, user_id: int) -> bool:
    """本人是否打開「對雇主顯示身份」（沒有記錄＝默認關）。"""
    v = conn.execute(select(CardProfileSetting.badges_employer_visible)
                     .where(CardProfileSetting.user_id == user_id)).scalar_one_or_none()
    return DEFAULT_EMPLOYER_VISIBLE if v is None else bool(v)


def mine(conn: Connection, user_id: int) -> dict:
    """本人視角：身份匯總＋對雇主顯示開關。"""
    b = collect(conn, user_id)
    b["employer_visible"] = employer_visible(conn, user_id)
    return b


def set_employer_visible(conn: Connection, user_id: int, value: bool) -> dict:
    """設置「對雇主顯示身份」開關（分享鏈接和 wylao 僱主看到的技能卡）。"""
    v = bool(value)
    conn.execute(insert(CardProfileSetting).values(user_id=user_id, badges_employer_visible=v)
                 .on_conflict_do_update(index_elements=["user_id"],
                                        set_={"badges_employer_visible": v, "updated_at": datetime.now(timezone.utc)}))
    return {"employer_visible": v}


def for_employer(conn: Connection, user_id: int) -> dict | None:
    """僱主視角身份：開關關閉或沒有任何身份時返回 None。"""
    if not employer_visible(conn, user_id):
        return None
    b = collect(conn, user_id)
    return b if b["labels"] else None
