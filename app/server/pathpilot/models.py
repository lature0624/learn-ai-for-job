# 用途：ORM 模型。日期：2026-11-30（M0-3，只有元信息表；業務表在後續里程碑加入）。
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class AppMeta(Base):
    """系統鍵值元信息（如數據同步時間）。"""

    __tablename__ = "app_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(1024), default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ---- M1-1（2026-11-30）：職缺數據鏡像表，由 pathpilot.jobsync 從 data/jobs/jobs.sqlite3 同步 ----
from sqlalchemy import Float, Integer, Text  # noqa: E402
from sqlalchemy.dialects.postgresql import JSONB  # noqa: E402


class SrcJob(Base):
    """職缺原文（鏡像 sqlite jobs 表）。"""

    __tablename__ = "src_jobs"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    market: Mapped[str | None] = mapped_column(Text, index=True)
    source: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    date_posted: Mapped[str | None] = mapped_column(Text)
    salary: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    query: Mapped[str | None] = mapped_column(Text)
    first_seen: Mapped[str | None] = mapped_column(Text)
    last_seen: Mapped[str | None] = mapped_column(Text)
    ai_title: Mapped[int | None] = mapped_column(Integer)
    ai_body: Mapped[object | None] = mapped_column(JSONB)
    src_hash: Mapped[str] = mapped_column(String(32))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SrcAiLlm(Base):
    """DeepSeek 判讀的 AI 要求（鏡像 sqlite ai_llm 表；skills 內含 evidence／evidence_zh）。"""

    __tablename__ = "src_ai_llm"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    level: Mapped[str | None] = mapped_column(Text)
    uses: Mapped[object | None] = mapped_column(JSONB)
    is_ai_role: Mapped[int | None] = mapped_column(Integer)
    seniority: Mapped[str | None] = mapped_column(Text)
    years: Mapped[int | None] = mapped_column(Integer)
    skills: Mapped[object | None] = mapped_column(JSONB)
    model: Mapped[str | None] = mapped_column(Text)
    tokens: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[str | None] = mapped_column(Text)
    src_hash: Mapped[str] = mapped_column(String(32))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SrcJobLevel(Base):
    """崗位級別與薪資判讀（鏡像 sqlite job_level 表）。"""

    __tablename__ = "src_job_level"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    title_std: Mapped[str | None] = mapped_column(Text)
    family: Mapped[str | None] = mapped_column(Text, index=True)
    level: Mapped[str | None] = mapped_column(Text)
    years: Mapped[int | None] = mapped_column(Integer)
    sal_min: Mapped[float | None] = mapped_column(Float)
    sal_max: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(Text)
    period: Mapped[str | None] = mapped_column(Text)
    skills: Mapped[object | None] = mapped_column(JSONB)
    manages: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(Text)
    tokens: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[str | None] = mapped_column(Text)
    src_hash: Mapped[str] = mapped_column(String(32))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M2-1（2026-12-01）：手機號登錄 ----
from sqlalchemy import BigInteger, ForeignKey, Index, text  # noqa: E402


class User(Base):
    """用戶帳號（手機號唯一；E.164 格式，如 +8613800138000）。"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # M10-1（2026-12-02）：最近一次登錄時同意的協議／政策版本與時間；出境單獨同意時間
    legal_version: Mapped[str] = mapped_column(String(16), default="", server_default="")
    legal_agreed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    xborder_agreed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # M9-3（2026-12-02）：後台封禁（status=banned）的原因與時間；解封時清空（歷史見操作日誌）
    ban_reason: Mapped[str] = mapped_column(String(200), default="", server_default="")
    banned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # M9-4（2026-12-02）：後台暫停該用戶的題內模型生成（非空＝暫停中）與原因；恢復時清空（歷史見操作日誌）
    gen_paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gen_pause_reason: Mapped[str] = mapped_column(String(200), default="", server_default="")


class SmsCode(Base):
    """短信驗證碼（只存 HMAC 摘要；5 分鐘有效、最多試 5 次）。"""

    __tablename__ = "sms_codes"
    __table_args__ = (
        Index("ix_sms_codes_phone_created", "phone", "created_at"),
        Index("ix_sms_codes_ip_created", "ip", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20))
    code_hash: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(Base):
    """登錄會話（JWT 內帶 sid；登出或封禁時撤銷）。"""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[str] = mapped_column(String(64), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceLogin(Base):
    """設備與帳號的登錄關係（用於「同一設備多帳號」提示，F-ACC）。"""

    __tablename__ = "device_logins"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M2-2（2026-12-01）：技能樹（F-SKL-1／2／3）與用戶技能狀態（F-STA） ----
from sqlalchemy import Boolean, PrimaryKeyConstraint  # noqa: E402


class SkillTier(Base):
    """技能樹的層級：每條路線 4 層（0 基本功、1 會用、2 能控制、3 能自動化）；is_open=False 顯示「即將開放」。"""

    __tablename__ = "skill_tiers"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)  # 如 A0、B3
    route: Mapped[str] = mapped_column(String(1), index=True)
    level_no: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(32))
    is_open: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    sort: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Skill(Base):
    """單項技能（首批 A0／A1／B0／B1 共 18 項，來源見 pathpilot/skill_seed.py）。"""

    __tablename__ = "skills"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)  # 如 A1-3
    route: Mapped[str] = mapped_column(String(1), index=True)
    tier: Mapped[str] = mapped_column(String(8), ForeignKey("skill_tiers.code"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="open", server_default="open")  # open／coming_soon
    jd_basis: Mapped[str] = mapped_column(Text, default="")  # 市場依據說明（設計文檔中的 JD 比例或原句）
    match_keywords: Mapped[object] = mapped_column(JSONB, default=list)  # 匹配招聘原句的關鍵詞（M2-3 統計 JD 數用）
    verify_methods: Mapped[object] = mapped_column(JSONB, default=list)  # 驗證方式：規格實操／找錯題／可控生成／作品＋過程…
    verify_combo: Mapped[object] = mapped_column(JSONB, default=list)  # [{"kind":"micro"|"work","count":n}]，合計 2 題＝平台初評
    combo_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # 驗證組合是否來自已確認文檔
    needs_desktop: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # 作品驗證需電腦
    rubric: Mapped[object] = mapped_column(JSONB, default=list)  # 評分表要點
    evidence: Mapped[object] = mapped_column(JSONB, default=list)  # 必交證據
    learn_topics: Mapped[object] = mapped_column(JSONB, default=list)  # 學習視頻鏈接的選題方向
    prereqs: Mapped[object] = mapped_column(JSONB, default=list)  # 前置技能代碼


class UserSkillStatus(Base):
    """用戶在每項技能上的狀態（F-STA 階梯；各來源分開記錄，不合成總分）。"""

    __tablename__ = "user_skill_status"
    __table_args__ = (PrimaryKeyConstraint("user_id", "skill_code"),)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    stage: Mapped[str] = mapped_column(String(24), default="not_started", server_default="not_started")
    passed_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 已通過的不同題目數
    in_goal: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # 是否加入目標（F-LNK-3 投票資格用）
    stage_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 達到當前階段的時間（12 個月重驗提示）
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---- M2-3（2026-12-01）：用戶的目標路線和地區（F-SKL-4；未登錄時只存前端本地） ----
class UserPref(Base):
    """用戶選擇的目標路線（可多選）和地區；登錄用戶跨設備同步。"""

    __tablename__ = "user_prefs"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    routes: Mapped[object] = mapped_column(JSONB, default=list)  # ["A"]、["B"] 或 ["A","B"]
    region: Mapped[str] = mapped_column(String(16), default="mainland", server_default="mainland")  # mainland／hk
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---- M3-1（2026-12-01）：題庫（F-TST-1：模板＋變量組合，DeepSeek 生成，管理員審核後入庫）與後台操作日誌 ----
from sqlalchemy import UniqueConstraint  # noqa: E402


class QuestionTemplate(Base):
    """題目模板：一項技能的一種題型；variables 為可組合的變量（行業、用途、尺寸、平台、風格、限制…）。"""

    __tablename__ = "question_templates"

    code: Mapped[str] = mapped_column(String(48), primary_key=True)  # 如 B1-1-fix-script-v1
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # micro／work
    qtype: Mapped[str] = mapped_column(String(24))  # fix_script／prompt_gen／find_errors…
    title: Mapped[str] = mapped_column(String(64))
    time_limit_sec: Mapped[int] = mapped_column(Integer)
    variables: Mapped[object] = mapped_column(JSONB, default=dict)  # {"行業":[...],"用途":[...]}
    gen_instructions: Mapped[str] = mapped_column(Text, default="")  # 給 DeepSeek 的出題要求
    needs_media: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # 需要題圖／鏡頭（M3-2 製作）
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Question(Base):
    """題目實例：模板＋一組變量；status 為 pending→approved／rejected，approved 可 retired。"""

    __tablename__ = "questions"
    __table_args__ = (UniqueConstraint("template_code", "combo_key", name="uq_questions_template_combo"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    template_code: Mapped[str] = mapped_column(String(48), ForeignKey("question_templates.code"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    qtype: Mapped[str] = mapped_column(String(24))
    variables: Mapped[object] = mapped_column(JSONB, default=dict)  # 本題選中的變量值
    combo_key: Mapped[str] = mapped_column(String(40))  # 變量組合的哈希（同模板不重複）
    content: Mapped[object] = mapped_column(JSONB, default=dict)  # 題幹、材料、答案要點（答案不下發給用戶）
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending", index=True)
    media_status: Mapped[str] = mapped_column(String(12), default="none", server_default="none")  # none／pending／ready
    source: Mapped[str] = mapped_column(String(16), default="deepseek", server_default="deepseek")
    gen_model: Mapped[str] = mapped_column(String(48), default="")
    gen_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    review_note: Mapped[str] = mapped_column(String(500), default="", server_default="")
    reviewed_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # M11-2（2026-12-06）：純 AI 基線（baseline.py）；practice_only＝基線已達原通過線，降為練習題不進正式抽題
    ai_baseline: Mapped[object] = mapped_column(JSONB, default=dict, server_default="{}")
    practice_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # M13-2（2026-12-11）：引用／改編自外部開放來源的題目署名（source="cited"）；空字典＝平台自出題。見 cited.py
    attribution: Mapped[object] = mapped_column(JSONB, default=dict, server_default="{}")


class AdminAuditLog(Base):
    """後台操作日誌（PRD 安全要求：後台獨立登錄和操作日誌）。"""

    __tablename__ = "admin_audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(48))
    action: Mapped[str] = mapped_column(String(32), index=True)
    target: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[object] = mapped_column(JSONB, default=dict)
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class QuestionMedia(Base):
    """找錯題的題圖／鏡頭（M3-2，2026-12-01）：每題 10 項，一項一個媒體文件；annotations 為人工標註的真實錯誤
    （以實際生成結果為準，不照抄出題方案）。status：pending（未生成）→ generated（已生成待標註）→ annotated。"""

    __tablename__ = "question_media"
    __table_args__ = (UniqueConstraint("question_id", "item_no", name="uq_question_media_item"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    item_no: Mapped[int] = mapped_column(Integer)  # 1–10
    media_type: Mapped[str] = mapped_column(String(8))  # image／video
    gen_prompt: Mapped[str] = mapped_column(Text, default="")  # 生成提示詞（來自出題方案，可人工改）
    file_rel: Mapped[str] = mapped_column(String(200), default="", server_default="")  # app/media 下的相對路徑
    width: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    height: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_sec: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    gen_model: Mapped[str] = mapped_column(String(48), default="", server_default="")
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending")
    annotations: Mapped[object] = mapped_column(JSONB, default=list)  # [{"id","category","box":[x,y,w,h],"t":[s,e]|null,"note"}]
    annotated_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    annotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M3-2b（2026-12-01）：生成模型用量賬，M4-2 預算保險絲沿用 ----
from sqlalchemy import Boolean, Numeric  # noqa: E402


class GenUsage(Base):
    """每次調用出圖／出視頻模型記一條（失敗也記）；est_cost_cny 為按估算單價算的費用。"""

    __tablename__ = "gen_usage"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(8), index=True)  # image／video
    model: Mapped[str] = mapped_column(String(64), default="")
    purpose: Mapped[str] = mapped_column(String(16), index=True)  # qbank（題庫出題）／test（用戶答題，M4）
    ref: Mapped[str] = mapped_column(String(64), default="")  # 如 q41#3
    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    units: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 成功張數／鏡頭數
    tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    est_cost_cny: Mapped[float] = mapped_column(Numeric(10, 4), default=0, server_default="0")
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(Text, default="", server_default="")
    task_id: Mapped[str] = mapped_column(String(80), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ---- M3-2c（2026-12-01）：答題記錄（開題、限時、逐項作答不可返回、交卷評分、超時作廢） ----
class TestAttempt(Base):
    """一次答題：status active（作答中）→ submitted（已交卷評分）／expired（超時作廢）／
    void（2026-12-13：平台欠費無法作答而作廢，passed 為空、不計次數）。
    answers 為逐項答卷 {item_no: [圈點]}；current_item 為當前可作答項（之前的項已鎖定）。"""

    __tablename__ = "test_attempts"
    __test__ = False  # 防止 pytest 把類名當測試收集

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("questions.id", ondelete="RESTRICT"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # micro／work
    qtype: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(12), default="active", server_default="active", index=True)
    time_limit_sec: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    n_items: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    current_item: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    answers: Mapped[object] = mapped_column(JSONB, default=dict)
    result: Mapped[object | None] = mapped_column(JSONB)  # 評分明細（finderr.score 的輸出）
    passed: Mapped[bool | None] = mapped_column(Boolean)
    precision: Mapped[float | None] = mapped_column(Float)
    recall: Mapped[float | None] = mapped_column(Float)
    recheck_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("skill_rechecks.id", ondelete="SET NULL"))  # M17-12 複核作答


class SkillRecheck(Base):
    """M17-12（2026-12-13）技能複核：進階考試反覆出錯或僱主核實不符時觸發，只請用戶再做一道模擬操作，不標「不誠信」。
    reason：advanced／employer（只對本人和後台可見）；status：open → passed／failed（failed 後再考過 → passed）；
    prior_stage：觸發時的階段，沒通過時退回、之後通過即恢復；closed_by：test／admin。"""

    __tablename__ = "skill_rechecks"
    __table_args__ = (Index("uq_skill_rechecks_active", "user_id", "skill_code", unique=True,
                            postgresql_where=text("status <> 'passed'")),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"))
    reason: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(8), default="open", server_default="open")
    prior_stage: Mapped[str] = mapped_column(String(24))
    evidence: Mapped[object] = mapped_column(JSONB, default=dict, server_default="{}")
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    closed_by: Mapped[str] = mapped_column(String(8), default="", server_default="")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---- M4-1（2026-12-01）：題內生成（F-TST-4／5／6） ----
class TestGeneration(Base):
    """答題中的一次出圖／生視頻請求：queued → running → done／failed；不切題 → rejected；7 天清理 → deleted。
    file_rel 只存加水印後的文件（原圖不落盤）。"""

    __tablename__ = "test_generations"
    __test__ = False

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # image／video
    prompt: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="queued", server_default="queued", index=True)
    judge_reason: Mapped[str] = mapped_column(Text, default="", server_default="")  # 切題判斷理由
    file_rel: Mapped[str] = mapped_column(String(200), default="", server_default="")
    width: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    height: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_sec: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    error: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # M4-7（2026-12-01）：每技能長期保留最好的 5 個（keep_best）；被擠出時記 evicted_at，從該時刻起按保留期計時
    keep_best: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", index=True)
    evicted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---- M4-3（2026-12-01）：作品驗證上傳（成品＋過程文件；F-TST-7） ----
class TestUpload(Base):
    """作品驗證題的一個上傳文件：role＝final（成品）／process（過程證據：工程文件、生成記錄截圖、說明文檔）。
    文件存 app/media/uploads/a<答題id>/，文件名為隨機碼（不用原文件名）；刪除只標 deleted_at 並刪文件。"""

    __tablename__ = "test_uploads"
    __test__ = False

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(8))  # final／process
    orig_name: Mapped[str] = mapped_column(String(120), default="")
    ftype: Mapped[str] = mapped_column(String(8))  # jpg／png／webp／mp4／mov／pdf／psd／zip／txt
    media: Mapped[str] = mapped_column(String(8))  # image／video／doc／project
    file_rel: Mapped[str] = mapped_column(String(200), default="", server_default="")
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    width: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    height: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_sec: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---- M5-1（2026-12-01）：學習視頻鏈接（F-LNK-1～5：只收視頻鏈接、投票、看過記錄、舉報） ----
class LearnLink(Base):
    """技能的學習視頻鏈接；status：active 展示／hidden 舉報達閾值或 AI 判不切題暫隱藏／removed 後台刪除。"""

    __tablename__ = "learn_links"
    __table_args__ = (UniqueConstraint("skill_code", "url_norm", name="uq_learn_links_skill_url"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), index=True)  # 貢獻者
    url: Mapped[str] = mapped_column(String(500))
    url_norm: Mapped[str] = mapped_column(String(500))  # 規範化後用於查重（去跟蹤參數、統一 host）
    platform: Mapped[str] = mapped_column(String(16))  # bilibili／douyin／xiaohongshu／youtube／ixigua／weixin_channels…
    title: Mapped[str] = mapped_column(String(120))
    lang: Mapped[str] = mapped_column(String(8))  # zh／yue／en／other
    duration_sec: Mapped[int] = mapped_column(Integer)
    is_free: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    reason: Mapped[str] = mapped_column(String(300))  # 推薦理由
    # M13-4（2026-12-12）：來源 user 用戶推薦／platform 平台初始推荐（平台系統帳號，user_id 為空、不可登錄、不得積分）
    source: Mapped[str] = mapped_column(String(12), default="user", server_default="user")
    status: Mapped[str] = mapped_column(String(12), default="active", server_default="active", index=True)
    hide_reason: Mapped[str] = mapped_column(String(32), default="", server_default="")  # reports／off_topic／admin
    ai_check: Mapped[object | None] = mapped_column(JSONB)  # 切題判斷 {on_topic, reason, model, at}
    dead: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # 每週檢查判為失效
    dead_checks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 連續失效次數
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 最近一次失效檢查
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # M17-5：最近一次確認能打開（結果不確定的不算）
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class LinkVote(Base):
    """投票：每人每鏈接一票可改（value +1 點讚／-1 點踩）；weight 在投票時按是否已驗證該技能記 1 或 2。"""

    __tablename__ = "link_votes"
    __table_args__ = (PrimaryKeyConstraint("link_id", "user_id"),)

    link_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("learn_links.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    value: Mapped[int] = mapped_column(Integer)
    weight: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class LinkView(Base):
    """看過記錄：登錄用戶點開鏈接時記一次（首次時間），用於「看過此鏈接的用戶的測試通過率」。"""

    __tablename__ = "link_views"
    __table_args__ = (PrimaryKeyConstraint("link_id", "user_id"),)

    link_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("learn_links.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LinkReport(Base):
    """舉報：每人每鏈接一次；reason：ad 廣告引流／dead 失效／off_topic 不切題／other；resolved 後台處理後置真。"""

    __tablename__ = "link_reports"
    __table_args__ = (PrimaryKeyConstraint("link_id", "user_id"),)

    link_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("learn_links.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(12))
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M5-5（2026-12-02）：學習鏈接收藏、積分流水（F-LNK-6；積分體系在 M8，先只記流水不展示） ----
class LinkFavorite(Base):
    """收藏：每人每鏈接一條；收藏者注銷時級聯刪除。"""

    __tablename__ = "link_favorites"
    __table_args__ = (PrimaryKeyConstraint("link_id", "user_id"),)

    link_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("learn_links.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PointsLedger(Base):
    """積分流水（只追加）：user_id 得分人；delta 正為得分、負為撤銷；kind 如 link_upvote／link_favorite；
    ref 為來源對象（如 link:12）；actor_id 為觸發人（注銷後置空，流水保留）。同一 (user, kind, ref, actor) 的淨額即當前應得分。"""

    __tablename__ = "points_ledger"
    __table_args__ = (Index("ix_points_ledger_src", "kind", "ref", "actor_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    delta: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(24))
    ref: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M3-2f（2026-12-01）：找錯題「自然出錯＋人工挑選」候選 ----
class QuestionCandidate(Base):
    """找錯題候選題圖／鏡頭：不在提示詞中要求瑕疵，按題目每項場景各出多個候選；標註員判為
    flawed（有自然錯誤並標框）／clean（確認乾淨）／discarded（棄用）；湊夠比例後由 fill 放入 question_media（used）。"""

    __tablename__ = "question_candidates"
    __table_args__ = (UniqueConstraint("question_id", "src_item", "seq", name="uq_question_candidate"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    src_item: Mapped[int] = mapped_column(Integer)  # 來自出題方案第幾項的場景
    seq: Mapped[int] = mapped_column(Integer)  # 同一場景第幾個候選（1 起）
    media_type: Mapped[str] = mapped_column(String(8))
    gen_prompt: Mapped[str] = mapped_column(Text, default="")
    file_rel: Mapped[str] = mapped_column(String(200), default="", server_default="")
    width: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    height: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_sec: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    gen_model: Mapped[str] = mapped_column(String(48), default="", server_default="")
    status: Mapped[str] = mapped_column(String(12), default="generated", server_default="generated", index=True)
    annotations: Mapped[object] = mapped_column(JSONB, default=list)
    decided_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_item: Mapped[int | None] = mapped_column(Integer)  # 放入題目第幾項
    # M13-3（2026-12-12）：百煉視覺模型預標註 {verdict, annotations, reason, model, tokens, at} 或 {error}；僅供參考
    ai_preannot: Mapped[object] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M6-1（2026-12-02）：同行評審員資格（F-REV-1／2／7）；校準、派單、評分在 M6-2 起 ----
class ReviewerGrant(Base):
    """評審員按技能授權：source＝peer（用戶申請）／seed（管理員授權的種子評審）；
    status＝calibrating（待校準）／active（可接單）／suspended（暫停）／revoked（撤銷）；senior＝資深評審（分歧加派用）；
    quality＝評審質量分（M6-5 計算，未算為空）。用戶注銷時級聯刪除。"""

    __tablename__ = "reviewer_grants"
    __table_args__ = (PrimaryKeyConstraint("user_id", "skill_code"),)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    source: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12), default="calibrating", server_default="calibrating", index=True)
    senior: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    quality: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    granted_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    calibrated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M6-2（2026-12-02）：校準考核（F-REV-1／2） ----
class CalibrationWork(Base):
    """校準作品：管理員從已評審的作品題答卷中標定，記標準答案（評分表逐條級別、成品逐項符合、通過結論）。
    attempt_id 唯一；原答卷隨用戶注銷級聯刪除；active＝False 為停用（不再抽取，已開始的考核按快照評分）。"""

    __tablename__ = "calibration_works"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), unique=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    std: Mapped[object] = mapped_column(JSONB)  # {criteria: [級別], deliverables: [bool], passed: bool}
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CalibrationExam(Base):
    """一次校準考核：status active（作答中）→ passed／failed。
    items 為抽到的作品及標準答案快照 [{work_id, attempt_id, std}]；answers 為 {序號: 評審答卷}；
    mad＝評分表級別平均絕對偏差，agree＝通過結論與標準一致的份數。用戶注銷時級聯刪除。"""

    __tablename__ = "calibration_exams"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    status: Mapped[str] = mapped_column(String(8), default="active", server_default="active")
    items: Mapped[object] = mapped_column(JSONB)
    answers: Mapped[object] = mapped_column(JSONB, default=dict)
    mad: Mapped[float | None] = mapped_column(Float)
    agree: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---- M6-3（2026-12-02）：同行評審派單（F-REV-3／4／6） ----
class ReviewAssignment(Base):
    """派給評審員的一單：kind＝real（考生作品）／std（混入的標準作品，F-REV-6，std 為標準答案快照）；
    status＝assigned（待評）→ submitted（已交，M6-4）／expired（超時回收）／recalled（評審員失去接單資格回收）／
    cancelled（答卷已由他人出結論或不再等待評審）。user_id 為評審員；(attempt_id, user_id) 唯一，同一份作品不會派給同一人兩次。
    answer 為評審答卷（M6-4 寫入）。評審員或考生注銷時級聯刪除。"""

    __tablename__ = "review_assignments"
    __table_args__ = (UniqueConstraint("attempt_id", "user_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    kind: Mapped[str] = mapped_column(String(8), default="real", server_default="real")
    status: Mapped[str] = mapped_column(String(10), default="assigned", server_default="assigned", index=True)
    std: Mapped[object | None] = mapped_column(JSONB)
    answer: Mapped[object | None] = mapped_column(JSONB)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReviewAppeal(Base):
    """M6-5 申訴（F-REV-5「被評者可申訴一次」）：每份答卷最多一次（attempt_id 唯一）；status＝open（待仲裁）→
    upheld（申訴成立，改判通過）／rejected（維持原結論）。resolved_by 為仲裁管理員（不下發給考生）。考生注銷時級聯刪除。"""

    __tablename__ = "review_appeals"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open", index=True)
    reply: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[str | None] = mapped_column(String(48))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReviewSpotcheck(Base):
    """M6-5 管理員每週抽查（F-REV-6）：week＝北京時間 ISO 週（如 2026-W49），抽該週已交的同行評審單；
    verdict＝空（待查）／ok（評得合理）／bad（評得不合理）。評審單刪除時級聯刪除。"""

    __tablename__ = "review_spotchecks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    assignment_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("review_assignments.id", ondelete="CASCADE"),
                                               unique=True)
    week: Mapped[str] = mapped_column(String(10), index=True)
    priority: Mapped[str] = mapped_column(String(16), default="", server_default="")
    verdict: Mapped[str | None] = mapped_column(String(8))
    note: Mapped[str | None] = mapped_column(Text)
    checked_by: Mapped[str | None] = mapped_column(String(48))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---- M7-1（2026-12-02）：技能卡可見範圍（F-CARD：本人每項可設可見範圍；作品默認只對授權僱主可見） ----
class SkillCardSetting(Base):
    """用戶對技能卡每項技能的可見設置；沒有記錄＝默認（對授權僱主顯示、作品不對同行開放）。
    employer_visible：該項是否出現在僱主視角（授權僱主／分享鏈接）；
    works_peer_visible：該項作品是否開放給同行（社群中「同行可見」）。"""

    __tablename__ = "skill_card_settings"
    __table_args__ = (PrimaryKeyConstraint("user_id", "skill_code"),)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"))
    employer_visible: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    works_peer_visible: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CardShareLink(Base):
    """M7-3 技能卡分享鏈接（2026-12-02）：公開只讀僱主視角；每人同時只有 1 條有效（新建即撤回舊的）；
    token 為隨機不可猜的鏈接碼；過期或撤回後不可訪問；view_count 為訪問計數。"""

    __tablename__ = "card_share_links"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(40), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    view_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---- M7-4（2026-12-02）：wylao 對接（PRD 4.11 F-WYL；接口草稿 04-用户与需求/wylao技能卡接口需求草稿-20261130.md） ----
class WylaoGrant(Base):
    """用戶授權 wylao 讀取技能卡的記錄。ref 為隨機授權碼（用戶在 wylao 填寫，作為兩系統之間的候選人 ID，
    不外露手機號）；每人同時只有 1 條有效（新授權即撤回舊的）；撤回後 wylao 不能再讀取或回寫。"""

    __tablename__ = "wylao_grants"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    ref: Mapped[str] = mapped_column(String(32), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmployerCheck(Base):
    """wylao 回寫的僱主核實（W2 面試核實、W4 入職回訪）；只存匿名結果，不存僱主名稱和評語。
    kind：interview／onboard；ext_id：wylao 面試場次 ID 或辦理個案 ID；result：
    interview → confirmed／not_met／not_assessed，onboard → competent／not_competent。
    同一 (kind, ext_id, user, skill) 只記一次（一場一評）；not_met／not_competent 只記不展示（用於校準題庫）。"""

    __tablename__ = "employer_checks"
    __table_args__ = (UniqueConstraint("kind", "ext_id", "user_id", "skill_code", name="uq_employer_checks_once"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"))
    kind: Mapped[str] = mapped_column(String(16))
    ext_id: Mapped[str] = mapped_column(String(64))
    result: Mapped[str] = mapped_column(String(16))
    actor_role: Mapped[str] = mapped_column(String(32), default="", server_default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M8-2（2026-12-02）：社群內容（PRD 4.7 F-COM）：帖子、回覆、舉報 ----
class CommunityPost(Base):
    """社群帖子。kind：qa 技能問答／share 提示詞參數模板分享／critique 練習作品求點評（不計入驗證）。
    status：pending 待預審（AI 未出結論或不可用，只作者可見，後台可人工處理）／active 展示／
    hidden AI 判違規或舉報達閾值，待後台處理／removed 後台移除。is_faq：管理員標為常見問題（只限 qa）。"""

    __tablename__ = "community_posts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    kind: Mapped[str] = mapped_column(String(12), index=True)
    title: Mapped[str] = mapped_column(String(80))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending", index=True)
    hide_reason: Mapped[str] = mapped_column(String(32), default="", server_default="")  # ai／reports／admin
    ai_check: Mapped[object | None] = mapped_column(JSONB)  # 預審 {ok, category, reason, model, at, tries, by}
    # M8-4：學習小組內帖子（只組員可見，不進公開列表）；NULL＝公開社群帖子
    group_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("study_groups.id", ondelete="CASCADE"), index=True)
    # M21：kind=work 是從「我的作品」發佈的，entry_id 指向那件作品（刪作品時帖子和點評一併刪除）；author 為本人選擇署的暱稱，空＝不署名
    entry_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("profile_entries.id", ondelete="CASCADE"), unique=True)
    url: Mapped[str] = mapped_column(String(300), default="", server_default="")
    author: Mapped[str] = mapped_column(String(20), default="", server_default="")
    is_faq: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    faq_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CommunityReply(Base):
    """帖子回覆；status 與帖子相同（pending／active／hidden／removed）；帖子刪除時級聯刪除。"""

    __tablename__ = "community_replies"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("community_posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending", index=True)
    hide_reason: Mapped[str] = mapped_column(String(32), default="", server_default="")
    ai_check: Mapped[object | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CommunityReport(Base):
    """社群舉報：每人每條內容一次；target：post／reply；reason：ad／abuse／leak／off_topic／other。"""

    __tablename__ = "community_reports"
    __table_args__ = (PrimaryKeyConstraint("target", "target_id", "user_id"),)

    target: Mapped[str] = mapped_column(String(8))
    target_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(12))
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M8-4（2026-12-02）：學習小組（PRD 4.7 F-COM「學習小組 3–5 人」）----


class StudyGroup(Base):
    """學習小組：屬於一項技能；邀請碼加入；status：active／closed（最後一人退出即解散）。owner 退出時轉給最早加入的組員。"""

    __tablename__ = "study_groups"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    intro: Mapped[str] = mapped_column(String(400), default="", server_default="")
    owner_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    invite_code: Mapped[str] = mapped_column(String(12), unique=True)
    status: Mapped[str] = mapped_column(String(8), default="active", server_default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StudyGroupMember(Base):
    """小組成員：left_at 為空＝當前組員；退出後保留記錄（派單「同組」避嫌按曾經同組計）。"""

    __tablename__ = "study_group_members"
    __table_args__ = (PrimaryKeyConstraint("group_id", "user_id"),)

    group_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("study_groups.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---- M8-5（2026-12-02）：一對一幫扶（PRD 4.7 F-COM、F-REV-3、F-PTS「幫扶成功」）----


class MentorCode(Base):
    """幫扶者的帮扶码（每人一個，可重置）：被幫扶者憑碼申請。"""

    __tablename__ = "mentor_codes"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Mentorship(Base):
    """幫扶關係：status pending／active／declined／cancelled／expired／ended／succeeded。
    accepted_at 非空＝曾被接受（派單避嫌用）；注銷時該方置空，記錄保留（幫扶成功數不受對方注銷影響）。"""

    __tablename__ = "mentorships"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    mentor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    mentee_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"))
    note: Mapped[str] = mapped_column(String(400), default="", server_default="")
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[str] = mapped_column(String(12), default="", server_default="")  # mentor／mentee／expire／success／account


class MentorshipMessage(Base):
    """幫扶留言（只雙方可見；注銷時相關幫扶的留言全部刪除）。"""

    __tablename__ = "mentorship_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    mentorship_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("mentorships.id", ondelete="CASCADE"), index=True)
    sender_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M8-6（2026-12-02）：每月挑戰（PRD 4.7 F-COM「每月挑戰：真實簡報，作品可同時作為一次正式作品驗證」）----
class MonthlyChallenge(Base):
    """每月挑戰：管理員選一道已審核的作品題（真實簡報）發佈；status draft／published／cancelled。
    參加＝為該題開一次作品驗證（test_attempts），截止時間不晚於 ends_at。挑戰用的題不進普通測試抽題。"""

    __tablename__ = "monthly_challenges"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(120))
    intro: Mapped[str] = mapped_column(String(1200), default="", server_default="")
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), index=True)
    question_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("questions.id", ondelete="RESTRICT"), unique=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(12), default="draft", server_default="draft", index=True)
    created_by: Mapped[str] = mapped_column(String(40), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChallengeEntry(Base):
    """挑戰參加記錄（每人每個挑戰 1 條）；attempt_id 指向該次作品驗證；注銷時隨帳號刪除。"""

    __tablename__ = "challenge_entries"
    __table_args__ = (UniqueConstraint("challenge_id", "user_id", name="uq_challenge_entry"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    challenge_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("monthly_challenges.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    attempt_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="SET NULL"),
                                                   unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EducationRecord(Base):
    """M19-12 教育背景（2026-12-20）：status self／pending／verified／rejected／removed；method email／proof。
    detail 只存學校郵箱域名；removed 時學校和專業已清空。"""

    __tablename__ = "education_records"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    school: Mapped[str] = mapped_column(String(60))
    major: Mapped[str] = mapped_column(String(40))
    degree: Mapped[str] = mapped_column(String(12))
    studying: Mapped[bool] = mapped_column(Boolean)
    start_year: Mapped[int] = mapped_column(Integer)
    end_year: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="self", server_default="self", index=True)
    method: Mapped[str] = mapped_column(String(16), default="", server_default="")
    detail: Mapped[str] = mapped_column(String(120), default="", server_default="")
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ProfileBasic(Base):
    """M21 個人資料的基本信息（2026-12-28，第一期面向學生）：全部選填；seeking 為 profile.SEEKING 的代碼，空＝沒填。"""

    __tablename__ = "profile_basics"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    nickname: Mapped[str] = mapped_column(String(20), default="", server_default="")
    city: Mapped[str] = mapped_column(String(20), default="", server_default="")
    seeking: Mapped[str] = mapped_column(String(12), default="", server_default="")
    intro: Mapped[str] = mapped_column(String(200), default="", server_default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ProfileEntry(Base):
    """M19-13 個人資料的一條工作經歷或項目（2026-12-20）：kind work／project／portfolio（M20 作品，url 必填，skill_code 選填）；name 公司、項目或作品名；
    start_ym、end_ym 為 YYYY-MM，end_ym 空＝至今。是否驗證過由 profile.proof_of 現算，不存。"""

    __tablename__ = "profile_entries"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(60))
    role: Mapped[str] = mapped_column(String(30), default="", server_default="")
    start_ym: Mapped[str] = mapped_column(String(7))
    end_ym: Mapped[str] = mapped_column(String(7), default="", server_default="")
    summary: Mapped[str] = mapped_column(String(300), default="", server_default="")
    url: Mapped[str] = mapped_column(String(300), default="", server_default="")
    skill_code: Mapped[str] = mapped_column(String(16), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---- M8-7（2026-12-02）：工作身份驗證（PRD 4.9 F-IDV）；首期公司郵箱驗證碼，社保／強積金、作品主頁在 M8-8／M8-9 共用本表 ----
class WorkIdentity(Base):
    """已驗證（或待確認）的工作身份：method email／social／portfolio；status verified／pending／rejected／revoked。
    資料頁只顯示「已驗證：公司 · 崗位 · 方式 · 時間」；detail 只存不敏感的佐證摘要（如郵箱域名），不存完整郵箱。"""

    __tablename__ = "work_identities"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(16))
    company: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(30), default="", server_default="")
    detail: Mapped[str] = mapped_column(String(120), default="", server_default="")
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending", index=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class IdentityEmailCode(Base):
    """公司郵箱驗證碼發送記錄：只存郵箱 HMAC 摘要、域名和驗證碼摘要，不存明文郵箱和驗證碼；30 天後刪除。"""

    __tablename__ = "identity_email_codes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    email_digest: Mapped[str] = mapped_column(String(64), index=True)
    domain: Mapped[str] = mapped_column(String(120))
    edu_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("education_records.id", ondelete="CASCADE"),
                                               nullable=True, index=True)  # M19-12：非空＝驗證這條教育背景，不算工作身份
    company: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(30), default="", server_default="")
    code_digest: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip: Mapped[str] = mapped_column(String(64), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class IdentityProof(Base):
    """M8-8 社保／強積金證明（2026-12-02）：用戶上傳打碼截圖 → AI 識別單位名和日期 → 管理員確認。
    stage draft／submitted／approved／rejected／withdrawn／expired；files＝[{rel, size}]，核驗後刪原件並清空；
    ai_result 只存單位名、月份範圍、是否一致等識別摘要；出結論後只保留摘要。"""

    __tablename__ = "identity_proofs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    identity_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("work_identities.id", ondelete="CASCADE"),
                                                    nullable=True, index=True)
    edu_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("education_records.id", ondelete="CASCADE"),
                                               nullable=True, index=True)  # M19-12：學歷證明；company／title 存學校／專業
    kind: Mapped[str] = mapped_column(String(12), default="", server_default="")
    company: Mapped[str] = mapped_column(String(60), default="", server_default="")
    title: Mapped[str] = mapped_column(String(30), default="", server_default="")
    files: Mapped[object] = mapped_column(JSONB, default=list, server_default="[]")
    stage: Mapped[str] = mapped_column(String(12), default="draft", server_default="draft", index=True)
    ai_status: Mapped[str] = mapped_column(String(12), default="none", server_default="none", index=True)
    ai_tries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ai_result: Mapped[object | None] = mapped_column(JSONB, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    decided_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    files_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PortfolioCheck(Base):
    """M8-9 作品主頁驗證碼（2026-12-02）：用戶把平台給的驗證碼放到站酷／Behance／B 站／抖音／小紅書主頁簡介，
    服務端抓取核對；抓不到可申請人工核對。stage waiting／manual／verified／rejected／expired／withdrawn。
    profile_url 是用戶公開主頁地址，只給本人和後台看；account 為平台內帳號標識（同一主頁只能被一個帳號驗證）。"""

    __tablename__ = "identity_portfolio_checks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    identity_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("work_identities.id", ondelete="CASCADE"),
                                                    nullable=True, index=True)
    platform: Mapped[str] = mapped_column(String(16))
    account: Mapped[str] = mapped_column(String(120), index=True)
    profile_url: Mapped[str] = mapped_column(String(300))
    code: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String(12), default="waiting", server_default="waiting", index=True)
    checks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_result: Mapped[str] = mapped_column(String(16), default="", server_default="")
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    decided_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manual_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---- M8-10（2026-12-02）：身份展示開關（F-PTS） ----
class CardProfileSetting(Base):
    """用戶級技能卡設置；沒有記錄＝默認。badges_employer_visible：身份（評審員、幫扶成功、工作身份）
    是否出現在僱主視角（分享鏈接／wylao），默認關；profile_employer_visible 同理，管個人資料（M19-13）。用戶注銷時級聯刪除。"""

    __tablename__ = "card_profile_settings"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    badges_employer_visible: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    profile_employer_visible: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---- M9-1（2026-12-02）：後台獨立登錄（PRD 第 7 節「後台獨立登錄和操作日誌」） ----
class AdminUser(Base):
    """後台帳號；只能用本機命令行 `python -m pathpilot.admin_auth` 建立／改密碼／停用。
    pw_hash 為 scrypt；連續登錄失敗 fail_count 達上限即 locked_until 鎖定。"""

    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(32), unique=True)
    pw_hash: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="active", server_default="active")
    fail_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdminSession(Base):
    """後台登錄會話；只存令牌 SHA-256 摘要。帳號刪除時級聯刪除。"""

    __tablename__ = "admin_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    admin_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("admin_users.id", ondelete="CASCADE"), index=True)
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MarketOverride(Base):
    """M9-5（2026-12-02）：後台更正職缺判讀（AI 要求級別、崗位族、級別、剔除）；空值＝沿用判讀結果。
    獨立於鏡像表，jobsync 重寫 src_* 不影響；機會頁、技能市場依據讀取時疊加。"""

    __tablename__ = "market_overrides"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    ai_level: Mapped[str | None] = mapped_column(String(8), nullable=True)
    family: Mapped[str | None] = mapped_column(String(16), nullable=True)
    level: Mapped[str | None] = mapped_column(String(8), nullable=True)
    exclude: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    reason: Mapped[str] = mapped_column(String(200), default="", server_default="")
    updated_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class QuoteHidden(Base):
    """M9-5（2026-12-02）：後台決定不展示的招聘原句；qhash＝原句 md5，「*」＝該職缺全部原句。"""

    __tablename__ = "quote_hidden"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    qhash: Mapped[str] = mapped_column(String(32), primary_key=True)
    reason: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CatalogVersion(Base):
    """M9-6（2026-12-02）：後台改技能／題目模板留版本；snapshot＝該版本完整可編輯欄位，v1＝首次後台改動前的原始內容。
    種子腳本（skill_seed／qbank.seed_templates）不覆蓋有版本記錄的代碼，後台改動不被重跑種子沖掉。"""

    __tablename__ = "catalog_versions"
    __table_args__ = (UniqueConstraint("kind", "code", "version_no", name="uq_catalog_versions_kind_code_no"),
                      Index("ix_catalog_versions_kind_code", "kind", "code"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(12))  # skill／template
    code: Mapped[str] = mapped_column(String(48))
    version_no: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[object] = mapped_column(JSONB)
    changed: Mapped[object] = mapped_column(JSONB, default=list, server_default="[]")
    reason: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Feedback(Base):
    """M10-8 內測意見反饋（2026-12-05）：用戶在「我的」提交文字＋可選 1 張截圖，後台運營頁查看並標處理。
    category bug／suggest／other；status open／done；shot_rel 為截圖相對 media/feedback 的路徑（刪除後置空）。"""

    __tablename__ = "feedbacks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(12), default="other", server_default="other")
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    page: Mapped[str] = mapped_column(String(100), default="", server_default="")
    shot_rel: Mapped[str] = mapped_column(String(120), default="", server_default="")
    shot_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(8), default="open", server_default="open", index=True)
    admin_note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    handled_by: Mapped[str] = mapped_column(String(48), default="", server_default="")
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class AiLog(Base):
    """M11-3 AI 協作記錄（2026-12-06）：每次作答最多 1 份，過程證據，不影響分數。
    tools 工具名列表；rounds 對話輪數（可空）；human_fix 人工修正說明；log_text 對話原文（只本人可見）；
    shots 截圖相對 media/ailog 的路徑列表（≤3，只本人可見）。"""

    __tablename__ = "test_ai_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tools: Mapped[object] = mapped_column(JSONB, default=list, server_default="[]")
    rounds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    human_fix: Mapped[str] = mapped_column(String(300), default="", server_default="")
    log_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    shots: Mapped[object] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- M11-4（2026-12-06）：考試網關 v0（OpenAI 兼容、按作答會話發臨時令牌、限時限額、請求日誌） ----
from sqlalchemy import Boolean as _GwBool  # noqa: E402


class GwSession(Base):
    """考試網關會話：綁定一次作答中的 attempt；token_hash 為臨時令牌 sha256（明文只在發放時返回一次）。
    到期＝作答截止；作答結束、重新發放或用戶撤銷即失效。challenges 為下發過的隨機挑戰碼 [{code, at}]。"""

    __tablename__ = "gw_sessions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    max_requests: Mapped[int] = mapped_column(Integer)
    max_tokens: Mapped[int] = mapped_column(Integer)
    used_requests: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    used_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    busy_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked: Mapped[bool] = mapped_column(_GwBool, default=False, server_default="false")
    challenges: Mapped[object] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GwLog(Base):
    """考試網關請求日誌：每次請求一條（含被拒的）；req_text／resp_text 截斷保存，只本人與後台可見。"""

    __tablename__ = "gw_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("gw_sessions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    attempt_id: Mapped[int] = mapped_column(BigInteger, index=True)
    model: Mapped[str] = mapped_column(String(64), default="", server_default="")
    provider: Mapped[str] = mapped_column(String(16), default="", server_default="")
    stream: Mapped[bool] = mapped_column(_GwBool, default=False, server_default="false")
    status: Mapped[str] = mapped_column(String(12))  # ok／error／rejected
    code: Mapped[str] = mapped_column(String(32), default="", server_default="")
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    req_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    resp_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ---- M12-2（2026-12-07）：實力勳章稀有度、先驅、佩戴稱號 ----
from sqlalchemy import Date  # noqa: E402


class HonorRarity(Base):
    """每日統計的全站勳章獲得率：某天、某技能、某階段（含更高階段）的持有人數／該路線已開始人數。"""

    __tablename__ = "honor_rarity"
    __table_args__ = (PrimaryKeyConstraint("day", "skill_code", "stage"),)

    day: Mapped[object] = mapped_column(Date)
    skill_code: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String(24))
    route: Mapped[str] = mapped_column(String(1), index=True)
    holders: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    base: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HonorPioneer(Base):
    """每條路線全站前 100 名驗證者（先驅）：一經授予不收回；名次按 verified_at 實時排序，注銷即釋放。"""

    __tablename__ = "honor_pioneers"
    __table_args__ = (PrimaryKeyConstraint("route", "user_id"),)

    route: Mapped[str] = mapped_column(String(1))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    awarded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserTitle(Base):
    """用戶佩戴的稱號（每人 1 個；空＝不佩戴）。title_key 如 stars:A、pioneer:B。"""

    __tablename__ = "user_titles"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    title_key: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class HonorAssertion(Base):
    """M12-3（2026-12-07）榮耀公開驗證記錄：用戶分享時才生成；kind＝skill／stars／pioneer，ref＝技能代碼或路線，
    level＝階段或星數。每人每項 1 條（撤回後再分享換新令牌）；注銷級聯刪除。"""

    __tablename__ = "honor_assertions"
    __table_args__ = (UniqueConstraint("user_id", "kind", "ref"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(32), unique=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    ref: Mapped[str] = mapped_column(String(16))
    level: Mapped[str] = mapped_column(String(24))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LeaderboardHidden(Base):
    """M12-4（2026-12-07）隱藏總榜名次的用戶（有記錄＝隱藏；仍計入總人數、仍佔名次）；注銷級聯刪除。"""

    __tablename__ = "leaderboard_hidden"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


from datetime import date  # noqa: E402

from sqlalchemy import Date  # noqa: E402


class XpEvent(Base):
    """M12-5（2026-12-07）努力線 XP 流水：由 effort.sync 從各來源（交卷、同行評審、社群、學習鏈接）補記；
    只增不減（努力線不會失去）；(user_id, kind, ref) 唯一保證冪等；day＝北京時間日期；注銷級聯刪除。"""

    __tablename__ = "xp_events"
    __table_args__ = (UniqueConstraint("user_id", "kind", "ref", name="uq_xp_events_user_kind_ref"),
                      Index("ix_xp_events_user_day", "user_id", "day"),
                      Index("ix_xp_events_skill_day", "skill_code", "day"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(24))
    ref: Mapped[str] = mapped_column(String(48))
    xp: Mapped[int] = mapped_column(Integer)
    skill_code: Mapped[str | None] = mapped_column(String(16))  # M12-5（c）來源所屬技能 → 路線，用於每週挑戰
    day: Mapped[date] = mapped_column(Date)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EffortPref(Base):
    """M12-5（2026-12-07）每日目標 XP（10／20／30／50，默認 10）；注銷級聯刪除。"""

    __tablename__ = "effort_prefs"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    daily_goal: Mapped[int] = mapped_column(Integer, default=10, server_default="10")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ArenaPlay(Base):
    """M16-5（2026-12-13）訓練場成績：登錄用戶每局一行，(user_id, token) 唯一；daily＝該局是哪天的今日挑戰（普通局為空）；注銷級聯刪除。"""

    __tablename__ = "arena_plays"
    __table_args__ = (UniqueConstraint("user_id", "token", name="uq_arena_plays_user_token"),
                      Index("ix_arena_plays_daily", "daily"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    token: Mapped[str] = mapped_column(String(32))
    sim: Mapped[str] = mapped_column(String(16))
    daily: Mapped[date | None] = mapped_column(Date)
    score: Mapped[int] = mapped_column(Integer)
    passed: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RadarWeek(Base):
    """M17-1（2026-12-20）前沿雷達每週一份快照；week＝該週週一，同週重跑覆蓋。jobs／jobs_28＝各路線近 180／28 天的職缺數。"""

    __tablename__ = "radar_weeks"

    week: Mapped[date] = mapped_column(Date, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date)  # 統計截止日
    collect_from: Mapped[date] = mapped_column(Date)  # 職缺庫最早採集日
    jobs: Mapped[object] = mapped_column(JSONB)
    jobs_28: Mapped[object] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RadarItem(Base):
    """M17-1 快照中的一項：kind＝term（詞庫）／word（未收錄的新詞）；route＝A–G 或 *（全部路線合計）。口徑見 pathpilot/radar.py。"""

    __tablename__ = "radar_items"
    __table_args__ = (PrimaryKeyConstraint("week", "kind", "route", "name"),)

    week: Mapped[date] = mapped_column(Date, ForeignKey("radar_weeks.week", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(4))
    route: Mapped[str] = mapped_column(String(1))
    name: Mapped[str] = mapped_column(String(64))
    jobs: Mapped[int] = mapped_column(Integer)
    firms: Mapped[int] = mapped_column(Integer)
    quotes: Mapped[int] = mapped_column(Integer)  # 不重複的職缺原句數
    jobs_28: Mapped[int] = mapped_column(Integer)
    markets: Mapped[object] = mapped_column(JSONB)  # {地區: 職缺數}
    routes: Mapped[object] = mapped_column(JSONB)  # {路線: 職缺數}，只在 route＝* 時有
    evidence: Mapped[object] = mapped_column(JSONB)  # [{key, market, company, title, quote}]
    codes: Mapped[object] = mapped_column(JSONB)  # 對應的技能代碼
    state: Mapped[str] = mapped_column(String(8))  # none／watch／trial／ready／formal／retire
    state_since: Mapped[date] = mapped_column(Date)
    low_weeks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_new: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    trend: Mapped[str | None] = mapped_column(String(4))  # up／down／flat；樣本或週數不足為空


class ToolkitCheck(Base):
    """M17-2（2026-12-20）工具包每週核對結果；工具本身的名稱、地區、所屬技能在 seed_data/toolkits.json。"""

    __tablename__ = "toolkit_checks"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    version: Mapped[str | None] = mapped_column(String(40))  # 沒有公開版本號的為空
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 最後一次核對通過
    fails: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 連續不過的次數
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(240))


class McpGrant(Base):
    """M19（2026-12-20）用戶的 AI 工具與 Transkill 的連接（OAuth 授權或連接碼）。只存令牌摘要；令牌只能讀當前協作題和交成果。"""

    __tablename__ = "mcp_grants"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    client: Mapped[str] = mapped_column(String(60))  # 工具自己報的名稱
    client_digest: Mapped[str] = mapped_column(String(64))  # client_id 摘要；連接碼為 manual
    code_digest: Mapped[str | None] = mapped_column(String(64), index=True)
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    challenge: Mapped[str | None] = mapped_column(String(64))
    redirect_uri: Mapped[str | None] = mapped_column(String(500))
    access_digest: Mapped[str | None] = mapped_column(String(64), index=True)
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refresh_digest: Mapped[str | None] = mapped_column(String(64), index=True)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class McpPractice(Base):
    """M19-4（2026-12-20）協作題練習：不計分，和正式作答分開存；answers、result 結構同協作題作答。"""

    __tablename__ = "mcp_practices"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"))
    task: Mapped[str] = mapped_column(String(40))  # 題目鍵，見 mcp/bank.py TASKS
    status: Mapped[str] = mapped_column(String(12), default="active", server_default="active")  # active／submitted
    answers: Mapped[object] = mapped_column(JSONB, default=dict, server_default="{}")
    result: Mapped[object | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class McpFile(Base):
    """M19-8（2026-12-21）協作題交的文件：AI 工具用一次性地址上傳（ticket＝憑證隨機碼，唯一）或用戶在網頁上傳；
    屬於一道考試（attempt_id）或一次練習（practice_id）。文件存 media/uploads/mcp/，刪除只標 deleted_at 並刪文件。"""

    __tablename__ = "mcp_files"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    attempt_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("test_attempts.id", ondelete="CASCADE"), index=True)
    practice_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("mcp_practices.id", ondelete="CASCADE"), index=True)
    ticket: Mapped[str | None] = mapped_column(String(32), unique=True)
    via: Mapped[str] = mapped_column(String(60), default="", server_default="")
    orig_name: Mapped[str] = mapped_column(String(120), default="", server_default="")
    ftype: Mapped[str] = mapped_column(String(8))
    media: Mapped[str] = mapped_column(String(8))
    file_rel: Mapped[str] = mapped_column(String(200), default="", server_default="")
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    width: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    height: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_sec: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SkillRenewal(Base):
    """M17-6（2026-12-29）勳章補新：某人對某技能某次內容更新的答題次數和通過時間；沒通過不影響原勳章。"""

    __tablename__ = "skill_renewals"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    skill_code: Mapped[str] = mapped_column(String(16), ForeignKey("skills.code"), primary_key=True)
    version: Mapped[str] = mapped_column(String(20), primary_key=True)
    tries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 本小時內交了幾次
    window_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    passed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
