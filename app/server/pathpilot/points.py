# 用途：M5-5 積分流水（2026-12-02）：PRD F-LNK-6「貢獻者被點讚、收藏時得積分」。
#   積分體系（換測試次數、身份）在 M8；本模塊只記流水、算餘額，不對用戶展示。
# 口徑（PRD 未寫明，按最保守做法先定，已記入 PROJECT_STATUS 待確認）：
#   - 每個點讚 +1、每個收藏 +1，不按投票權重加倍；
#   - 同一人對同一鏈接最多帶來 1 個點讚分、1 個收藏分：撤讚／改踩／取消收藏時記一條 -1 撤銷，
#     再讚再收藏再補回（按淨額對齊，反覆切換不會刷分）；
#   - 給自己的鏈接、貢獻者已注銷（鏈接已匿名化）時不記分；鏈接被隱藏／移除不扣已得分。
# M6-7 評審積分（2026-12-02，PRD F-REV-8、F-PTS「完成評審（含質量分係數）」），同樣只記不展示。口徑（最保守，已記待確認）：
#   - 只算已提交的同行評審單（普通／資深／標準作品），管理員評審、超時／收回／取消的單不記；
#   - 每單基礎 REVIEW_BASE=10 分 × 本單質量係數（＝該單與最終結論或標準答案的對比得分 0–1，同 review_qc 質量分算法），四捨五入；
#   - 真實作品要等出最終結論才記；申訴改判後係數隨之變，按淨額對齊補記或撤銷；
#   - 管理員抽查判「不合理」(bad) 的單記 0 分（已記的撤銷）；評審員本人注銷時流水隨帳號刪除。
# M8-1 積分兌換額外測試次數（2026-12-02，PRD F-PTS「積分用途：換額外測試次數」）。口徑（最保守，已記待確認）：
#   - EXCHANGE_COST=20 分換某項技能 1 次額外測試（流水 kind=test_credit、ref=skill:<代碼>、delta=-20）；
#   - 只有該技能免費次數和已兌換次數都用完、且當前沒有作答中的題時才能兌換（不能囤次數），每次只換 1 次；
#   - 兌換的次數永久有效、不退回；每週 2 道、每天 3 道、未通過隔 24 小時照常限制；
#   - 積分餘額可因撤銷（撤讚、申訴改判）變為負數，負數時不能兌換。
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from .models import LearnLink, PointsLedger

POINTS = {"link_upvote": 1, "link_favorite": 1}
EXCHANGE_COST = 20      # 換 1 次額外測試所需積分
CREDIT_KIND = "test_credit"
# 流水來源中文名（給用戶看）
KIND_LABEL = {"link_upvote": "学习链接被点赞", "link_favorite": "学习链接被收藏",
              "review": "完成同行评审", "test_credit": "兑换额外测试次数",
              "mentor_success": "帮扶成功", "challenge_join": "参加每月挑战",
              "challenge_pass": "每月挑战评审通过"}
REVIEW_BASE = 10        # 每份評審的基礎分（再乘質量係數）
REVIEW_KIND = "review"


def net(conn: Connection, user_id: int, kind: str, ref: str, actor_id: int | None) -> int:
    """某得分人在某來源、某觸發人下的淨積分。"""
    return int(conn.execute(select(func.coalesce(func.sum(PointsLedger.delta), 0)).where(
        PointsLedger.user_id == user_id, PointsLedger.kind == kind, PointsLedger.ref == ref,
        PointsLedger.actor_id == actor_id)).scalar_one())


def sync_link_award(conn: Connection, link_id: int, kind: str, actor_id: int, active: bool) -> int:
    """按當前狀態（是否點讚／收藏）對齊貢獻者從該觸發人處得到的積分；返回本次寫入的 delta（0 表示無變化）。"""
    if kind not in POINTS:
        raise ValueError(f"未知積分來源 {kind}")
    # 鎖住鏈接行，避免同一鏈接併發操作重複記分
    owner = conn.execute(select(LearnLink.user_id).where(LearnLink.id == link_id).with_for_update()).scalar()
    if owner is None or owner == actor_id:
        return 0
    ref = f"link:{link_id}"
    want = POINTS[kind] if active else 0
    delta = want - net(conn, owner, kind, ref, actor_id)
    if delta:
        conn.execute(PointsLedger.__table__.insert().values(
            user_id=owner, delta=delta, kind=kind, ref=ref, actor_id=actor_id))
    return delta


def balance(conn: Connection, user_id: int) -> int:
    """用戶積分餘額（全部流水之和）。"""
    return int(conn.execute(select(func.coalesce(func.sum(PointsLedger.delta), 0)).where(
        PointsLedger.user_id == user_id)).scalar_one())


# ---------------- M6-7 評審積分 ----------------

def review_want(compare: dict | None, spot_bad: bool) -> int | None:
    """一張已交評審單應得積分；compare 為 review_qc._compare 結果（None＝真實作品未出結論，暫不記）。"""
    if compare is None:
        return None
    if spot_bad:
        return 0
    return int(round(REVIEW_BASE * max(0.0, min(1.0, compare["score"]))))


def sync_review_awards(conn: Connection, attempt_id: int | None = None, assignment_id: int | None = None) -> dict:
    """按當前結論／抽查狀態對齊評審積分（冪等，可反覆跑）；可限某答卷或某單。返回 {checked, written, delta}。"""
    from . import review_qc  # 延遲導入，避免循環
    from .models import ReviewAssignment as RA, ReviewSpotcheck, TestAttempt

    q = (select(RA.id, RA.user_id, RA.skill_code, RA.kind, RA.std, RA.answer, RA.attempt_id, RA.closed_at,
                TestAttempt.user_id.label("owner"), TestAttempt.passed, TestAttempt.result)
         .join(TestAttempt, TestAttempt.id == RA.attempt_id).where(RA.status == "submitted"))
    if attempt_id is not None:
        q = q.where(RA.attempt_id == attempt_id)
    if assignment_id is not None:
        q = q.where(RA.id == assignment_id)
    rows = conn.execute(q).mappings().all()
    st = {"checked": len(rows), "written": 0, "delta": 0}
    if not rows:
        return st
    ids = [r["id"] for r in rows]
    bad = set(conn.execute(select(ReviewSpotcheck.assignment_id).where(
        ReviewSpotcheck.assignment_id.in_(ids), ReviewSpotcheck.verdict == "bad")).scalars())
    refs = {f"review:{i}" for i in ids}
    have: dict[tuple[int, str], int] = {}
    for u, ref, n in conn.execute(select(PointsLedger.user_id, PointsLedger.ref, func.sum(PointsLedger.delta))
                                  .where(PointsLedger.kind == REVIEW_KIND, PointsLedger.ref.in_(refs))
                                  .group_by(PointsLedger.user_id, PointsLedger.ref)).all():
        have[(u, ref)] = int(n)
    for r in rows:
        want = review_want(review_qc._compare(r), r["id"] in bad)
        ref = f"review:{r['id']}"
        cur = have.get((r["user_id"], ref), 0)
        if want is None:
            want = 0  # 未出結論不記；若已記過（結論被撤回，理論上不發生）則撤銷
        delta = want - cur
        if delta:
            conn.execute(PointsLedger.__table__.insert().values(
                user_id=r["user_id"], delta=delta, kind=REVIEW_KIND, ref=ref, actor_id=None))
            st["written"] += 1
            st["delta"] += delta
    return st


# ---------------- M8-1 積分兌換額外測試次數 ----------------

def credits(conn: Connection, user_id: int, skill_code: str) -> int:
    """該用戶該技能已兌換的額外測試次數（累計）。"""
    spent = conn.execute(select(func.coalesce(func.sum(PointsLedger.delta), 0)).where(
        PointsLedger.user_id == user_id, PointsLedger.kind == CREDIT_KIND,
        PointsLedger.ref == f"skill:{skill_code}")).scalar_one()
    return int(-int(spent) // EXCHANGE_COST)


def history(conn: Connection, user_id: int, limit: int = 50) -> list[dict]:
    """本人積分流水（最新在前；不含觸發人，保護他人身份）。"""
    rows = conn.execute(select(PointsLedger.delta, PointsLedger.kind, PointsLedger.ref, PointsLedger.created_at)
                        .where(PointsLedger.user_id == user_id)
                        .order_by(PointsLedger.created_at.desc(), PointsLedger.id.desc()).limit(limit)).all()
    out = []
    for r in rows:
        skill = r.ref.split(":", 1)[1] if r.kind == CREDIT_KIND and r.ref.startswith("skill:") else None
        out.append({"delta": r.delta, "kind": r.kind, "label": KIND_LABEL.get(r.kind, r.kind),
                    "skill_code": skill, "at": r.created_at.isoformat() if r.created_at else None})
    return out


def summary(conn: Connection, user_id: int) -> dict:
    """本人積分頁：餘額、兌換單價、最近流水。"""
    return {"balance": balance(conn, user_id), "exchange_cost": EXCHANGE_COST, "items": history(conn, user_id)}


class ExchangeError(Exception):
    """兌換失敗（code 為 HTTP 狀態碼）。"""

    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code, self.msg = code, msg


def exchange(conn: Connection, user_id: int, skill_code: str) -> dict:
    """用 EXCHANGE_COST 積分換該技能 1 次額外測試；返回新的次數狀態和餘額。"""
    from . import quota
    from .models import Skill
    if conn.execute(select(func.count()).select_from(Skill).where(Skill.code == skill_code)).scalar_one() == 0:
        raise ExchangeError(404, "技能不存在")
    quota.lock(conn, user_id)  # 與開題同一把用戶鎖，防止併發重複兌換
    st = quota.status(conn, user_id, skill_code)
    if st["resume"]:
        raise ExchangeError(409, "这项技能有作答中的题，请先完成")
    if st["free_used"] < st["free_limit"]:
        raise ExchangeError(409, "这项技能还有可用次数，用完后再兑换")
    bal = balance(conn, user_id)
    if bal < EXCHANGE_COST:
        raise ExchangeError(409, f"积分不足：兑换 1 次需要 {EXCHANGE_COST} 积分，当前 {bal}")
    conn.execute(PointsLedger.__table__.insert().values(
        user_id=user_id, delta=-EXCHANGE_COST, kind=CREDIT_KIND, ref=f"skill:{skill_code}", actor_id=None))
    return {"balance": bal - EXCHANGE_COST, "quota": quota.status(conn, user_id, skill_code)}
