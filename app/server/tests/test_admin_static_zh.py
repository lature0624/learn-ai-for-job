# 用途：M10-3e 回歸（2026-12-04）：後台本機頁面統一用繁體，不得混入簡體字；
#       並檢查用戶管理空查詢在前端攔下（M10-3f）。
import re
from pathlib import Path

from opencc import OpenCC

STATIC = Path(__file__).resolve().parents[1] / "pathpilot" / "static"
PAGES = ["admin.html", "ops.html", "annotate.html", "review.html", "idproof.html"]
_CC = OpenCC("s2t")
ALLOW = set("台群")  # s2t 會改成「臺／羣」的異體，後台頁習慣用「台／群」


def test_admin_pages_traditional_only():
    """後台各頁不含常見簡體字。"""
    for name in PAGES:
        text = (STATIC / name).read_text(encoding="utf-8")
        hits = {(i + 1, ch) for i, line in enumerate(text.splitlines())
                for ch in re.findall(r"[\u4e00-\u9fff]", line) if ch not in ALLOW and _CC.convert(ch) != ch}
        assert not hits, f"{name} 含簡體字：{sorted(hits)[:10]}"


def test_user_search_blocks_empty_query():
    """用戶管理空查詢在前端攔下，不請求接口。"""
    text = (STATIC / "admin.html").read_text(encoding="utf-8")
    body = text[text.index("async function searchUsers"):]
    assert body.index('if(!$("uq").value.trim())') < body.index("/api/admin/users?")


def test_ops_choice_questions_readable():
    """M13-2（d）2026-12-11：題目審核頁選擇題按小題顯示，正確答案標記，內容經 esc 轉義。"""
    text = (STATIC / "ops.html").read_text(encoding="utf-8")
    assert 'x.qtype==="choice"?choiceCell(c)' in text
    body = text[text.index("const choiceCell"):]
    body = body[:body.index("\n// ")]
    for frag in ("esc(it.q", "esc(o)", "esc(it.explain)", "ans.has(i)"):
        assert frag in body
