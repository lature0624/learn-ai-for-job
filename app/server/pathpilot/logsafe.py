# 日誌脫敏（M10-6 第 5 部分，2026-12-05）
# 用途：uvicorn 訪問日誌與本項目應用日誌落盤（journald）前，把簽名鏈接 sig、帮扶码／令牌查詢參數、
#       Bearer 令牌、手機號遮掉。與 nginx 的 career_masked 日誌格式口徑一致。
from __future__ import annotations

import logging
import re
import sys

# 查詢串中的敏感參數值整體替換為 ***
_QS = re.compile(r"(?i)([?&](?:sig|code|token|access_token|password)=)[^&\s\"']+")
_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}")
# 內地手機號（可帶 +86／86 前綴）保留前 3 後 4；香港 +852 號碼保留後 4
_CN = re.compile(r"(?<!\d)((?:\+?86)?1[3-9]\d)\d{4}(\d{4})(?!\d)")
_HK = re.compile(r"(\+?852)\d{4}(\d{4})(?!\d)")


def redact(s: str) -> str:
    """把一段文本中的敏感值遮掉（冪等）。"""
    if not s:
        return s
    s = _QS.sub(r"\1***", s)
    s = _BEARER.sub(r"\1***", s)
    s = _CN.sub(r"\1****\2", s)
    return _HK.sub(r"\1****\2", s)


class RedactFilter(logging.Filter):
    """日誌過濾器：遮掉 msg 與 args 中的敏感值；args 保持原結構（uvicorn 訪問日誌格式化依賴元組）。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: redact(v) if isinstance(v, str) else v for k, v in record.args.items()}
        # 異常堆棧（如數據庫報錯帶參數值）先渲染再脫敏，Formatter 見 exc_text 已有就不再重渲染
        if record.exc_info and not record.exc_text:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
        elif record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True


_FILTER = RedactFilter()


def install() -> None:
    """給 uvicorn 已有的處理器掛過濾器；並給 pathpilot 日誌配一個帶過濾器的 stderr 處理器（INFO 起，不再上傳到 root）。"""
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", ""):
        for h in logging.getLogger(name).handlers:
            if _FILTER not in h.filters:
                h.addFilter(_FILTER)
    app_log = logging.getLogger("pathpilot")
    if not any(getattr(h, "_pathpilot_safe", False) for h in app_log.handlers):
        h = logging.StreamHandler(sys.stderr)
        h.setFormatter(logging.Formatter("%(levelname)s:     %(name)s %(message)s"))
        h.addFilter(_FILTER)
        h._pathpilot_safe = True  # type: ignore[attr-defined]
        app_log.addHandler(h)
        app_log.setLevel(logging.INFO)
        app_log.propagate = False
