# 用途：繁轉簡測試（2026-12-20）：「著」按詞區分，頁面不露出繁體寫法。
from pathpilot import exam_seed
from pathpilot.zh import t2s, to_hans


def test_zhe_by_word():
    assert t2s("影子跟著車一起移動，順著光線") == "影子跟着车一起移动，顺着光线"
    assert t2s("差異顯著，受著作權保護；著名的名著、原著") == "差异显著，受著作权保护；著名的名著、原著"
    assert t2s("跟着") == "跟着"


def test_seed_text_has_no_stray_zhe():
    """題庫轉簡體後，剩下的「著」只出現在「显著／著作」等詞裡。"""
    import json
    import re

    text = json.dumps(to_hans(exam_seed.load()), ensure_ascii=False)
    assert "着" in text and not re.findall(r"(?<!显)著(?!作|名)", text)
