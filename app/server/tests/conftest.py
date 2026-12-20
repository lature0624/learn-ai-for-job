# 用途：pytest 公共夾具（2026-12-01，M5-3）：測試中新增鏈接後的後台切題判斷一律不調真實 DeepSeek／不抓外網。
from __future__ import annotations

import os
from urllib.parse import urlsplit, urlunsplit

import pytest

from pathpilot.config import load_secrets

TEST_DB = os.environ.get("PP_TEST_DB", "pathpilot_test")  # 另開工作區並行測試時用別的庫，避免互相重建


def _test_db_url() -> str:
    """把正式庫地址換成測試庫名（同主機、同帳號）。"""
    url = os.environ.get("DATABASE_URL") or load_secrets()["DATABASE_URL"]
    return urlunsplit(urlsplit(url)._replace(path=f"/{TEST_DB}"))


# 2026-12-13：測試一律用獨立庫 pathpilot_test（dev/refresh_test_db.sh 重建）。之前跑在正式庫：線上 worker／cron 會搶走測試作答單，
# 測試也會領走真題和真實答卷（曾把 C0-1 三道真題記成「題圖文件缺失」滿 3 次）。模型地址一律指向不可達端口，測試不真實調用付費模型。
_DEAD = "http://127.0.0.1:9/v1"
os.environ.update(DATABASE_URL=_test_db_url(), DEEPSEEK_BASE_URL=_DEAD, DASHSCOPE_BASE_URL=_DEAD, ARK_BASE_URL=_DEAD,
                  OPENAI_BASE_URL=_DEAD, GEMINI_BASE_URL=_DEAD, ANTHROPIC_BASE_URL=_DEAD)

# 2026-12-01：生產開關寫在 .secrets/features.env／sms.env；測試固定用默認值（環境變量優先於 secrets 文件），不受線上開關影響
os.environ.update(TEST_PROMPT_GEN_OPEN="false", TEST_WORK_OPEN="false", TEST_FIRMWARE_OPEN="false", TEST_HWFILE_OPEN="false", TEST_LIVE_OPEN="false", GATEWAY_OPEN="false", SMS_PROVIDER="dev", LOGIN_REGIONS="CN,HK", BUDGET_ENFORCE="true",
                  # 2026-12-04：測試絕不真實發短信（.secrets/sms.env 已有阿里雲密鑰）
                  ALIYUN_SMS_ACCESS_KEY_ID="", ALIYUN_SMS_ACCESS_KEY_SECRET="", ALIYUN_SMS_ENDPOINT="127.0.0.1:9",
                  PGY_SMS_PASSWORD="", PGY_SMS_BASE="http://127.0.0.1:9",
                  ADMIN_TOKEN="test-only-admin-token",  # 不讀正式口令
                  QBANK_AUTO_APPROVE="0",  # M13-2e：舊測試按人工審核流程；免審在專門測試中打開
                  MAIL_PROVIDER="dev", MAIL_SMTP_HOST="127.0.0.1", MAIL_SMTP_PORT="9", MAIL_SMTP_PASSWORD="")


@pytest.fixture(autouse=True)
def _no_real_arrears(monkeypatch, tmp_path):
    """2026-12-13：欠費記錄是線上共用文件，測試一律用臨時文件，不讀也不寫正式的。"""
    from pathpilot import budget

    monkeypatch.setattr(budget, "ARREARS_FILE", tmp_path / "arrears_default.json")


@pytest.fixture
def need_jobs():
    """要用真實職缺統計的測試：公開版不含招聘數據，跳過。"""
    from sqlalchemy import text

    from pathpilot.db import get_engine

    with get_engine().connect() as c:
        if not c.execute(text("select 1 from src_jobs where source <> '示例' limit 1")).first():
            pytest.skip("沒有職缺數據")


@pytest.fixture(autouse=True)
def _no_real_linkcheck(monkeypatch):
    """把接口新增鏈接後的後台任務換成空操作；需要測時在用例裡自行替換。"""
    from pathpilot import linkcheck

    monkeypatch.setattr(linkcheck, "check_topic_bg", lambda link_id: None)


@pytest.fixture(autouse=True)
def _no_baseline_gate(monkeypatch):
    """M11-2：測試假題沒有純 AI 基線，默認關閉上線閘；test_baseline 自行打開。"""
    from pathpilot import baseline

    monkeypatch.setattr(baseline, "REQUIRE_BASELINE", False)


@pytest.fixture(autouse=True, scope="session")
def _only_test_db():
    """硬閘：實際連到的不是測試庫就整輪中止，絕不碰正式庫。"""
    from sqlalchemy import text

    from pathpilot.db import get_engine

    try:
        with get_engine().connect() as c:
            name = c.execute(text("select current_database()")).scalar_one()
    except Exception as e:  # noqa: BLE001
        pytest.exit(f"連不上測試庫 {TEST_DB}（{type(e).__name__}）：先跑 app/deploy/setup_test_db.sh 和 dev/refresh_test_db.sh", 1)
    if name != TEST_DB:
        pytest.exit(f"測試連到了 {name}，不是 {TEST_DB}，中止", 1)


@pytest.fixture(autouse=True, scope="session")
def _exclude_live_questions(_only_test_db):
    """線上已審核上架的真題（測試開始前已存在）不參與測試選題，避免與測試假題互相干擾。"""
    from sqlalchemy import select

    from pathpilot import attempts
    from pathpilot.db import get_engine
    from pathpilot.models import Question

    with get_engine().connect() as c:
        attempts.EXCLUDE_QIDS.update(c.execute(select(Question.id).where(Question.status == "approved")).scalars())
    yield
