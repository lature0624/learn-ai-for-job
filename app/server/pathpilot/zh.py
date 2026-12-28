# 用途：繁體→簡體轉換（M2-3，2026-12-01）。種子和說明文字按來源文檔用繁體存庫；用戶端（中國內地／香港用戶）
#       默認顯示簡體，由接口按 script=hans 轉換。只轉字符串值，不轉字典鍵。
from __future__ import annotations

import re
from functools import lru_cache

from opencc import OpenCC

_cc = OpenCC("t2s")
# 2026-12-20：OpenCC 的 t2s 不轉「著」（跟著、接著），簡體頁會露出繁體字；除「显著、著作、著名」等本來就寫「著」的詞外，一律轉「着」
_ZHE = re.compile(r"(?<![显名原论专编巨土昭卓译遗拙合])著(?![作名者述称录书])")


@lru_cache(maxsize=4096)
def t2s(s: str) -> str:
    """單個字符串繁轉簡（帶緩存）。"""
    return _ZHE.sub("着", _cc.convert(s))


RAW_KEYS = frozenset({"draft", "draft_ai"})  # 用戶自己寫的內容（M4-3 作品題草稿）原樣返回，不轉簡體，避免自動保存時改寫用戶原文


def to_hans(obj):
    """遞歸把 dict／list 中的字符串值轉成簡體（RAW_KEYS 下的內容除外）；其他類型原樣返回。"""
    if isinstance(obj, str):
        return t2s(obj)
    if isinstance(obj, list):
        return [to_hans(x) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k in RAW_KEYS else to_hans(v)) for k, v in obj.items()}
    return obj
