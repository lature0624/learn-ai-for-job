# 用途：M6-7 評審積分測試（2026-12-02，PRD F-REV-8、F-PTS）：純函數（基礎分×質量係數、抽查 bad 記 0、未出結論不記）、
#       同行一致判定後即記分、冪等、申訴改判後對齊（補記／撤銷）、抽查 bad 撤銷與改判恢復、巡檢補漏。沿用 test_dispatch 的 rv fixture。
from __future__ import annotations

from sqlalchemy import func, select
from test_dispatch import ACTOR, rv, waiting  # noqa: F401 —— rv 為 fixture
from test_grading import env  # noqa: F401
from test_peer_review import att, body, dispatched, sub

from pathpilot import dispatch, points, review_qc
from pathpilot.db import get_engine
from pathpilot.models import PointsLedger, ReviewSpotcheck

WHY = "我认为成品符合简报要求，请复核"


def pts(uid: int) -> int:
    with get_engine().connect() as c:
        return int(c.execute(select(func.coalesce(func.sum(PointsLedger.delta), 0)).where(
            PointsLedger.user_id == uid, PointsLedger.kind == points.REVIEW_KIND)).scalar_one())


def rows() -> int:
    with get_engine().connect() as c:
        return c.execute(select(func.count()).select_from(PointsLedger).where(
            PointsLedger.kind == points.REVIEW_KIND)).scalar_one()


def test_review_want_pure():
    assert points.review_want(None, False) is None
    assert points.review_want({"score": 1.0}, False) == points.REVIEW_BASE
    assert points.review_want({"score": 0.5}, False) == 5
    assert points.review_want({"score": 1.0}, True) == 0
    assert points.review_want({"score": 1.7}, False) == points.REVIEW_BASE  # 夾在 0–1


def test_award_on_verdict_and_idempotent(rv):
    aid, m = dispatched(rv)
    us = list(m)
    sub(us[0], m[us[0]], body(3))
    assert pts(us[0]) == 0  # 未出結論不記
    sub(us[1], m[us[1]], body(3))
    sub(us[2], m[us[2]], body(3))
    assert att(aid)["passed"] is True
    for u in us:
        assert pts(u) == points.REVIEW_BASE  # 與最終結論完全一致 → 滿分
    n = rows()
    with get_engine().begin() as c:
        assert points.sync_review_awards(c)["written"] == 0  # 冪等
        dispatch.sweep(c)
    assert rows() == n


def test_appeal_upheld_realigns(rv):
    aid, m = dispatched(rv)
    for u, rid in m.items():
        sub(u, rid, body(2))
    assert att(aid)["passed"] is False
    before = {u: pts(u) for u in m}
    assert all(v == points.REVIEW_BASE for v in before.values())
    owner = att(aid)["user_id"]
    with get_engine().begin() as c:
        pid = review_qc.appeal(c, owner, aid, WHY)["id"]
        review_qc.resolve(c, pid, "uphold", "复核后成品符合要求", ACTOR)
    assert att(aid)["passed"] is True
    for u in m:
        assert pts(u) < before[u]  # 結論改為通過，原判未通過的評審係數下降，已記分部分撤銷


def test_spot_bad_revokes_and_restores(rv):
    aid, m = dispatched(rv)
    for u, rid in m.items():
        sub(u, rid, body(3))
    u, rid = next(iter(m.items()))
    with get_engine().begin() as c:
        sid = c.execute(ReviewSpotcheck.__table__.insert().values(
            week="2026-W49", assignment_id=rid, priority="").returning(ReviewSpotcheck.id)).scalar_one()
        review_qc.spot_check(c, sid, "bad", "理由与级别不符", ACTOR)
    assert pts(u) == 0
    with get_engine().begin() as c:
        review_qc.spot_check(c, sid, "ok", "", ACTOR)
    assert pts(u) == points.REVIEW_BASE
