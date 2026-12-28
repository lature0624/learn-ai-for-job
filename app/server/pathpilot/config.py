# 用途：讀取 Transkill 後端配置。來源依次為：環境變量 > ./.secrets/*.env。
# 日期：2026-11-30（M0-3）。密鑰一律用 SecretStr 保存，repr／日誌不會顯示明文。
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# career 項目根目錄（app/server/pathpilot/config.py 往上三級）
PROJECT_ROOT = Path(__file__).resolve().parents[3]
SECRETS_DIR = Path(os.environ.get("PATHPILOT_SECRETS_DIR", PROJECT_ROOT / ".secrets"))


def parse_env_file(path: Path) -> dict[str, str]:
    """解析簡單的 KEY=VALUE 文件（忽略空行、# 註釋、export 前綴與引號）。"""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, val = line.split("=", 1)
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        out[key.strip()] = val
    return out


def load_secrets(secrets_dir: Path = SECRETS_DIR) -> dict[str, str]:
    """合併 secrets 目錄下全部 *.env（按文件名排序，後者覆蓋前者）。"""
    merged: dict[str, str] = {}
    if secrets_dir.is_dir():
        for f in sorted(secrets_dir.glob("*.env")):
            merged.update(parse_env_file(f))
    return merged


def normalize_db_url(url: str) -> str:
    """把 postgresql:// 統一成 SQLAlchemy psycopg3 驅動寫法。"""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class Settings(BaseSettings):
    """後端運行配置。"""

    model_config = SettingsConfigDict(extra="ignore", case_sensitive=True)

    APP_ENV: str = "dev"
    DATABASE_URL: SecretStr = SecretStr("")
    DEEPSEEK_API_KEY: SecretStr | None = None
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-chat"
    ARK_API_KEY: SecretStr | None = None
    ARK_BASE_URL: str = ""
    DASHSCOPE_API_KEY: SecretStr | None = None
    DASHSCOPE_BASE_URL: str = ""
    VISION_MODEL: str = "qwen3.8-flash"
    VISION_MODEL_FAST: str = "qwen3-vl-plus"
    BASELINE_MODEL: str = ""  # M11-2 純 AI 基線用的「當前可用最強模型」；空＝用 VISION_MODEL
    # M2-1（2026-12-01）登錄：JWT 簽名密鑰在 .secrets/auth.env；短信供應商未定前 SMS_PROVIDER=dev（驗證碼只寫日誌）
    JWT_SECRET: SecretStr = SecretStr("")
    JWT_TTL_DAYS: int = 30
    SMS_PROVIDER: str = "dev"
    SMS_DEV_LOG: str = ""
    # 2026-12-01 用戶提供蒲公英106短信（HTTP2.0 JSON 接口；帳號密碼在 .secrets/sms.env）；SMS_PROVIDER=pgy 時啟用
    PGY_SMS_BASE: str = ""  # 供應商地址，放 .secrets/sms.env
    PGY_SMS_USERID: str = ""
    PGY_SMS_ACCOUNT: str = ""
    PGY_SMS_PASSWORD: SecretStr = SecretStr("")
    SMS_SIGN: str = "无悠招聘"
    # 2026-12-04 用戶定改用阿里雲短信 Dysmsapi 2017-05-25 SendSms（SMS_PROVIDER=aliyun）；AccessKey 放 .secrets/sms.env
    ALIYUN_SMS_ACCESS_KEY_ID: str = ""
    ALIYUN_SMS_ACCESS_KEY_SECRET: SecretStr = SecretStr("")
    ALIYUN_SMS_ENDPOINT: str = "dysmsapi.aliyuncs.com"
    ALIYUN_SMS_SIGN_NAME: str = "无悠大数据深圳"
    ALIYUN_SMS_TEMPLATE_CODE: str = "SMS_340220149"   # 內地驗證碼模板，變量 ${code}
    ALIYUN_SMS_TEMPLATE_CODE_INTL: str = ""            # 港澳台／國際模板；空＝香港號碼暫不支持
    # M8-7（2026-12-02）公司郵箱驗證碼發信：MAIL_PROVIDER 空＝未開通（接口返回 503）；dev＝只寫開發日誌；
    # smtp＝SMTP（SSL 465 或 STARTTLS 587），帳號放 .secrets/mail.env（MAIL_SMTP_HOST/PORT/USER/PASSWORD/FROM）
    MAIL_PROVIDER: str = ""
    MAIL_DEV_LOG: str = ""
    MAIL_SMTP_HOST: str = ""
    MAIL_SMTP_PORT: int = 465
    MAIL_SMTP_USER: str = ""
    MAIL_SMTP_PASSWORD: SecretStr = SecretStr("")
    MAIL_FROM: str = ""
    MAIL_FROM_NAME: str = "Transkill"
    # 2026-12-01 用戶定：暫時只考慮內地手機號用戶；登錄只接受這些地區（逗號分隔 CN,HK）
    LOGIN_REGIONS: str = "CN"
    # M10-1（2026-12-02）登錄時記錄同意的協議／政策版本；須與 08-数据与隐私合规 最新文本的「版本」一致（測試核對）
    LEGAL_VERSION: str = "v1.4"  # 2026-12-28：基本信息和作品發佈（M21）
    # M3-1（2026-12-01）後台臨時口令（.secrets/admin.env）；M9 做正式後台登錄前，後台接口只接受本機直連（不經 nginx）
    ADMIN_TOKEN: SecretStr = SecretStr("")
    ADMIN_ALLOW_PROXY: bool = False
    # M4-1b（2026-12-01）寫提示詞題對用戶開放開題的開關；AI 評分（M4-4）上線前默認關閉，避免交卷後長期「待評分」
    TEST_PROMPT_GEN_OPEN: bool = False
    # M4-3（2026-12-01）作品驗證題（48 小時窗口、上傳作品和過程文件）對用戶開放開題的開關；同理 AI 評分上線前默認關閉
    TEST_WORK_OPEN: bool = False
    # M11-5（2026-12-06）固件題（模擬器判分）對用戶開放開題的開關；路線 C 技能樹未定，默認關閉
    TEST_FIRMWARE_OPEN: bool = False
    # M11-6：H3 規格題（STEP／KiCad 文件上傳、worker 判分）開題開關（默認關，路線 C 技能樹建好且 worker 部署後再開）
    TEST_HWFILE_OPEN: bool = False
    # M11-7（2026-12-07）實物現場題（隨機任務＋挑戰碼、連續錄像、AI 初判＋同行評審）開題開關（默認關，路線 C 技能樹建好再開）
    TEST_LIVE_OPEN: bool = False
    # M4-2（2026-12-01）預算保險絲：所有模型調用合計每月上限（PRD ¥2,000）；每日上限 PRD 未定，暫取 ¥70（約月上限／30）
    BUDGET_MONTH_CNY: float = 2000.0
    BUDGET_DAY_CNY: float = 70.0
    # 2026-12-01 用戶定：不在乎模型預算與餘額，只設每用戶操作次數和冷卻；生產在 .secrets/features.env 設 false（用量照記）
    BUDGET_ENFORCE: bool = True
    # M7-4（2026-12-02）wylao 服務端對服務端共享密鑰（.secrets/wylao.env）；未配置時 wylao 接口一律 503
    WYLAO_HMAC_SECRET: SecretStr = SecretStr("")
    WYLAO_MAX_SKEW_SEC: int = 300
    # 對外給出文件鏈接時的公網前綴（wylao 端需要絕對地址）
    PUBLIC_BASE_URL: str = "https://gohk.work"  # 2026-12-20 正式域名
    # M11-4（2026-12-06）考試網關 v0：OpenAI 兼容接口，只在作答中的考試會話內可用。前端入口未上線前默認關閉（GATEWAY_OPEN）
    GATEWAY_OPEN: bool = False
    GATEWAY_QWEN_MODEL: str = ""  # 空＝用 VISION_MODEL（百煉）
    # 預留適配器（OpenAI 兼容端點；未配置密鑰即不列出）：OpenAI、Claude（Anthropic OpenAI 兼容層）
    # 2026-12-13：provider google（Gemini）全禁，GEMINI_* 配置已刪除。
    OPENAI_API_KEY: SecretStr | None = None
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = ""
    ANTHROPIC_API_KEY: SecretStr | None = None
    ANTHROPIC_BASE_URL: str = "https://api.anthropic.com/v1"
    ANTHROPIC_MODEL: str = ""

    @property
    def db_url(self) -> str:
        """可直接給 SQLAlchemy 用的數據庫地址（含密碼，勿打印）。"""
        return normalize_db_url(self.DATABASE_URL.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    """讀取配置：secrets 文件作默認值，環境變量優先。"""
    secrets = load_secrets()
    env_overrides = {k: v for k, v in os.environ.items() if k in Settings.model_fields}
    data = {k: v for k, v in secrets.items() if k in Settings.model_fields}
    data.update(env_overrides)
    return Settings(**data)
