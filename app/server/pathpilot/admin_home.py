# 用途：M9-2 後台總入口的待辦計數（2026-12-02）。
#       逐項沿用各模塊現有的後台列表口徑計數（待審題、待標註候選、待評審作品、申訴、社群待處理／被隱藏、
#       隱藏鏈接、身份證明、作品主頁人工核對）；某一項出錯只把該項記為 null，不影響其他項。
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from . import feedback, identity_portfolio, identity_proofs, linkcheck, qbank, rechecks, review, review_qc
from .models import CommunityPost, CommunityReply, QuestionCandidate

log = logging.getLogger(__name__)

# 入口卡片：key → (名稱, 本機頁面地址；空＝暫只有接口，M9-8 補頁面)
MODULES: dict[str, tuple[str, str]] = {
    "questions_pending": ("待審核題目", "/api/admin/ops#questions"),
    "candidates_unjudged": ("待挑選標註的候選圖／鏡頭", "/api/admin/annotate"),
    "reviews_pending": ("待評審作品", "/api/admin/review"),
    "appeals_open": ("待仲裁申訴", "/api/admin/ops#appeals"),
    "community_pending": ("社群待人工預審", "/api/admin/ops#community"),
    "community_hidden": ("社群被隱藏（違規／舉報）", "/api/admin/ops#community"),
    "links_hidden": ("被隱藏的學習鏈接（舉報／不切題）", "/api/admin/ops#links"),
    "idproofs_submitted": ("待確認社保／強積金、學歷證明", "/api/admin/idproof"),
    "portfolio_manual": ("待人工核對作品主頁", "/api/admin/idproof"),
    "rechecks_noted": ("技能複核待看說明", "/api/admin/ops#rechecks"),  # M17-12
    "feedback_open": ("待處理意見反饋", "/api/admin/ops#feedback"),  # M10-8
}


def _count_community(conn: Connection, status: str) -> int:
    return sum(conn.execute(select(func.count()).select_from(m).where(m.status == status)).scalar_one()
               for m in (CommunityPost, CommunityReply))


def _counters(conn: Connection) -> dict:
    return {
        "questions_pending": lambda: qbank.list_questions(conn, "pending", None, None, 1, 0)["total"],
        "candidates_unjudged": lambda: conn.execute(select(func.count()).select_from(QuestionCandidate).where(
            QuestionCandidate.status == "generated")).scalar_one(),
        "reviews_pending": lambda: len(review.pending(conn)),
        "appeals_open": lambda: review_qc.admin_appeals(conn, "open")["open"],
        "community_pending": lambda: _count_community(conn, "pending"),
        "community_hidden": lambda: _count_community(conn, "hidden"),
        "links_hidden": lambda: len(linkcheck.admin_list(conn, "hidden", 500)),
        "idproofs_submitted": lambda: len(identity_proofs.admin_list(conn)),
        "portfolio_manual": lambda: len(identity_portfolio.admin_list(conn)),
        "rechecks_noted": lambda: sum(1 for x in rechecks.admin_list(conn) if x["note"]),
        "feedback_open": lambda: feedback.open_count(conn),
    }


def todo(conn: Connection) -> dict:
    """後台待辦計數：items 按 MODULES 順序，count 為 null 表示該項統計失敗；另給超時未評數。"""
    items = []
    for key, fn in _counters(conn).items():
        name, page = MODULES[key]
        try:
            with conn.begin_nested():  # 單項失敗回滾到保存點，不污染整個事務
                n = int(fn())
        except Exception:  # noqa: BLE001 — 入口頁只做彙總，單項失敗不可拖垮整頁
            log.exception("admin todo 計數失敗：%s", key)
            n = None
        items.append({"key": key, "name": name, "count": n, "page": page})
    overdue = None
    try:
        with conn.begin_nested():
            overdue = sum(1 for x in review.pending(conn) if x["overdue"])
    except Exception:  # noqa: BLE001
        log.exception("admin todo 超時未評統計失敗")
    return {"items": items, "reviews_overdue": overdue}
