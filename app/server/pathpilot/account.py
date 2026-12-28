"""應用內注銷帳號（M10-1，2026-12-02）。

隱私政策承諾：注銷後刪除或匿名化個人信息。做法（立即執行，不設冷靜期）：
- 刪除：帳號（手機號）、登錄會話、設備記錄、目標路線偏好、技能狀態、作答記錄與成績、題內生成記錄、
  作品上傳記錄、點讚點踩、看過記錄、舉報記錄、收藏、本人積分流水（M5-5）、社群帖子回覆和舉報（M8-2）（以上靠 users 外鍵 ON DELETE CASCADE）；該手機號的驗證碼發送記錄；
  磁盤文件：media/testgen/u<用戶id>/、media/uploads/a<答題id>/、media/identity/u<用戶id>/（M8-8 社保／強積金截圖）。
- 匿名化：用戶提交的公開學習鏈接保留、貢獻者置空（learn_links.user_id ON DELETE SET NULL）；
  模型調用記賬（gen_usage）保留費用統計、用戶置空；他人積分流水中的觸發人置空（points_ledger.actor_id）。
- 記操作日誌：只記用戶 id 和各類刪除數量，不記手機號。
- 有題內生成正在排隊／生成中時暫不允許注銷（避免生成完成後把文件寫回已刪帳號的目錄）。
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.engine import Connection

from . import mediagen, qbank, testgen, uploads
from .models import (AiLog, GwLog, GwSession, CalibrationExam, Feedback, ChallengeEntry, EducationRecord, IdentityEmailCode, IdentityProof, PortfolioCheck, WorkIdentity, CommunityPost, CommunityReply, CommunityReport, EmployerCheck, WylaoGrant, LearnLink, McpPractice, LinkFavorite, LinkReport, LinkView, LinkVote, PointsLedger, ProfileBasic, ProfileEntry,
                     ReviewAppeal, ReviewAssignment,
                     ReviewerGrant, SmsCode, TestAttempt, TestGeneration, TestUpload, User)

log = logging.getLogger("pathpilot.account")

CONFIRM_TEXT = "注销"  # 前端二次確認後隨請求帶上，防誤調用


def _count(conn: Connection, model, user_id: int) -> int:
    return conn.execute(select(func.count()).select_from(model).where(model.user_id == user_id)).scalar() or 0


def _rmtree_under(base: Path, target: Path) -> bool:
    """只在 target 位於 base 之下時遞歸刪除目錄；返回是否刪了。"""
    base, target = base.resolve(), target.resolve()
    if base in target.parents and target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
        return True
    return False


def delete_account(conn: Connection, user_id: int, media_root: Path | None = None) -> dict:
    """注銷帳號：刪除／匿名化該用戶的全部個人信息和文件；返回各類數量（調用方負責事務提交）。"""
    root = media_root or mediagen.MEDIA_ROOT
    u = conn.execute(select(User.id, User.phone).where(User.id == user_id).with_for_update()).first()
    if u is None:
        raise HTTPException(404, "账号不存在")
    busy = conn.execute(select(func.count()).select_from(TestGeneration).where(
        TestGeneration.user_id == user_id, TestGeneration.status.in_(("queued", "running")))).scalar()
    if busy:
        raise HTTPException(409, "你有图片或视频正在生成，请等生成结束后再注销")
    aids = list(conn.execute(select(TestAttempt.id).where(TestAttempt.user_id == user_id)).scalars())
    # 上傳記錄的 attempt 一定屬於本人，但仍按上傳表補充，防遺漏
    aids = sorted(set(aids) | set(conn.execute(select(TestUpload.attempt_id).where(TestUpload.user_id == user_id)).scalars()))
    stats = {
        "attempts": len(aids),
        "generations": _count(conn, TestGeneration, user_id),
        "uploads": _count(conn, TestUpload, user_id),
        "votes": _count(conn, LinkVote, user_id),
        "views": _count(conn, LinkView, user_id),
        "reports": _count(conn, LinkReport, user_id),
        "favorites": _count(conn, LinkFavorite, user_id),
        "points_entries": _count(conn, PointsLedger, user_id),
        "reviewer_grants": _count(conn, ReviewerGrant, user_id),
        "calibration_exams": _count(conn, CalibrationExam, user_id),
        "review_assignments": _count(conn, ReviewAssignment, user_id),
        "review_appeals": _count(conn, ReviewAppeal, user_id),
        "wylao_grants": _count(conn, WylaoGrant, user_id),  # M7-4：授權記錄與僱主核實隨帳號級聯刪除
        "employer_checks": _count(conn, EmployerCheck, user_id),
        "links_anonymized": _count(conn, LearnLink, user_id),
        # M8-2：社群帖子、回覆、舉報隨帳號級聯刪除（不匿名保留）
        "community_posts": _count(conn, CommunityPost, user_id),
        "community_replies": _count(conn, CommunityReply, user_id),
        "community_reports": _count(conn, CommunityReport, user_id),
        "challenge_entries": _count(conn, ChallengeEntry, user_id),  # M8-6：挑戰參加記錄隨帳號級聯刪除
        "work_identities": _count(conn, WorkIdentity, user_id),  # M8-7：工作身份與郵箱驗證碼記錄隨帳號級聯刪除
        "identity_email_codes": _count(conn, IdentityEmailCode, user_id),
        "education_records": _count(conn, EducationRecord, user_id),  # M19-12：教育背景級聯刪除，證明截圖目錄同下
        "profile_basics": _count(conn, ProfileBasic, user_id),  # M21：基本信息級聯刪除
        "profile_entries": _count(conn, ProfileEntry, user_id),  # M19-13：工作經歷、項目級聯刪除
        "mcp_practices": _count(conn, McpPractice, user_id),  # M19-4：協作題練習級聯刪除
        "identity_proofs": _count(conn, IdentityProof, user_id),  # M8-8：社保／強積金證明記錄級聯刪除，文件見下
        "identity_portfolio_checks": _count(conn, PortfolioCheck, user_id),  # M8-9：作品主頁驗證記錄級聯刪除
        "feedbacks": _count(conn, Feedback, user_id),  # M10-8：意見反饋級聯刪除，截圖目錄見下
        "ai_logs": _count(conn, AiLog, user_id),  # M11-3：AI 協作記錄級聯刪除，截圖目錄見下
        "gw_sessions": _count(conn, GwSession, user_id),  # M11-4：考試網關會話和請求日誌級聯刪除
        "gw_logs": _count(conn, GwLog, user_id),
    }
    from . import groups  # M8-4：先按退出處理所在小組（轉組長／解散），成員記錄隨帳號刪除
    stats["groups_left"] = groups.on_account_delete(conn, user_id)
    from . import mentoring  # M8-5：進行中／待處理的幫扶按結束處理，相關留言刪除
    stats |= mentoring.on_account_delete(conn, user_id)
    from . import honor_share  # M12-3：公開驗證記錄隨帳號級聯刪除，分享圖緩存見下
    from .models import HonorAssertion
    honor_tokens = list(conn.execute(select(HonorAssertion.token).where(HonorAssertion.user_id == user_id)).scalars())
    stats["honor_assertions"] = len(honor_tokens)
    from .models import XpEvent  # M12-5：XP 流水與每日目標隨帳號級聯刪除
    stats["xp_events"] = _count(conn, XpEvent, user_id)
    stats["sms_codes"] = conn.execute(delete(SmsCode).where(SmsCode.phone == u.phone)).rowcount
    conn.execute(delete(User).where(User.id == user_id))  # 其餘表靠外鍵級聯刪除／置空
    from . import community  # 延遲導入：清掉指向已刪帖子／回覆的他人舉報
    community.purge_orphan_reports(conn)
    left = conn.execute(select(func.count()).select_from(LearnLink).where(LearnLink.user_id == user_id)).scalar()
    if left:  # 防外鍵定義被改：鏈接必須已匿名化
        raise RuntimeError("學習鏈接未匿名化")
    # 刪文件（數據庫事務失敗時文件已刪也無害：記錄指向的文件本就要刪）
    files = 0
    if _rmtree_under(root / testgen.SUB, root / testgen.SUB / f"u{user_id}"):
        files += 1
    up_root = uploads.root_dir(root)
    for aid in aids:
        if _rmtree_under(up_root, up_root / f"a{aid}"):
            files += 1
    honor_share.purge_user(user_id, honor_tokens, root / "honorcard")
    from . import identity_proofs  # M8-8：證明截圖目錄 media/identity/u<id>/
    if identity_proofs.remove_user_dir(user_id, root):
        files += 1
    from . import feedback  # M10-8：反饋截圖目錄 media/feedback/u<id>/
    if feedback.remove_user_dir(user_id, root):
        files += 1
    from . import ai_logs  # M11-3：AI 協作截圖目錄 media/ailog/u<id>/
    if ai_logs.remove_user_dir(user_id, root):
        files += 1
    from . import hw_attempts  # M11-6：規格題上傳文件 media/hwfile/u<id>/
    if hw_attempts.remove_user_dir(user_id):
        files += 1
    stats["dirs_removed"] = files
    qbank.audit(conn, "user", "account_delete", f"user:{user_id}", stats)
    log.info("注銷帳號 user=%s %s", user_id, stats)
    return stats
