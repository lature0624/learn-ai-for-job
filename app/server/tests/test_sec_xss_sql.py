# 用途：M10-6 第 4 部分回歸（2026-12-05）：SQL 注入與 XSS 靜態約束。
#   ① 後端 text() 不得用 f-string／format 拼接變量，例外只限白名單中的常量表名／條件拼接；
#   ② 後台本機頁 innerHTML 模板中用戶文本字段必須 esc()，不得有單引號屬性插值；
#   ③ 前端不得用 v-html／innerHTML；
#   ④ 用戶提交的鏈接、作品主頁地址只收 http(s)，規整後不可能是 javascript: 等。
import ast
import re
from pathlib import Path

import pytest

from pathpilot import identity_portfolio, links

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "pathpilot"
STATIC = PKG / "static"
WEB_SRC = ROOT.parent / "web" / "src"
PAGES = ["admin.html", "ops.html", "annotate.html", "review.html", "idproof.html"]

# 已逐條核對的動態 SQL：花括號內只會是代碼內常量（表名或固定條件串），值全部綁定參數
SQL_FSTRING_ALLOW = {
    ("community.py", "{table}"),
    ("market_admin.py", "{tbl}"),
    ("market_admin.py", "{sql}"),
    ("jobsync.py", "{target}"),
    ("jobsync.py", "{', '.join(cols)}"),
    ("jobsync.py", "{name}"),
    ("jobsync.py", "{', '.join(col_list)}"),
    ("jobsync.py", "{vals}"),
    ("jobsync.py", "{upd}"),
    # SQL 訓練（M17-9③）：表名和列名來自 sim_sql.COLS 常量，只建內存 SQLite，不碰正式庫；用戶的查詢在 sql_box 子進程只讀執行
    ("sim_sql.py", "{name}"),
    ("sim_sql.py", "{', '.join(t['cols'])}"),
    # content_io：表名和條件是代碼內常量，列名已按真實表結構核對（只供命令行導入內容包）
    ("content_io.py", "{', '.join(pk)}"),
    ("content_io.py", "{cols}"),
    ("content_io.py", "{cond}"),
    ("content_io.py", "{t}"),
    ("sql_box.py", "{name}"),
    ("sql_box.py", "{', '.join(t['cols'])}"),
}
USER_TEXT = r"(body|nickname|name|title|reason|note|text|content|company|account|summary|comment|message|desc|url|prompt)"


def _sql_placeholders(path: Path) -> list[str]:
    """用 ast 找 text()／execute() 首參為 f-string 的調用，返回其中插值的源碼片段。"""
    src = path.read_text(encoding="utf-8")
    out = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.JoinedStr):
            fn = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if fn in ("text", "execute"):
                out += ["{" + ast.get_source_segment(src, v.value) + "}"
                        for v in node.args[0].values if isinstance(v, ast.FormattedValue)]
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "text"
                and node.args and isinstance(node.args[0], ast.Call)
                and getattr(node.args[0].func, "attr", "") == "format"):
            out.append(".format")
    return out


def test_sql_no_unlisted_interpolation():
    """text(f"...") 等動態 SQL 中的插值只允許白名單項（已核對為代碼內常量）。"""
    bad = [(f.name, ph) for f in PKG.glob("*.py") for ph in _sql_placeholders(f)
           if (f.name, ph) not in SQL_FSTRING_ALLOW]
    assert not bad, f"未核對的 SQL 拼接：{bad}"


def test_admin_pages_escape_user_text():
    """後台頁模板裡用戶文本字段一律經 esc()；不得有單引號屬性插值（部分頁 esc 不轉義單引號）。"""
    for name in PAGES:
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "const esc=" in text, name
        raw = re.findall(r"\$\{[A-Za-z_.]*\." + USER_TEXT + r"\}", text)
        assert not raw, f"{name} 未轉義的用戶字段：{raw}"
        assert not re.search(r"=\s*'\$\{", text), f"{name} 有單引號屬性插值"


def test_frontend_no_raw_html():
    """H5 前端不得用 v-html／innerHTML／rich-text 渲染內容（Vue 模板自動轉義）。"""
    hits = []
    for f in list(WEB_SRC.rglob("*.vue")) + list(WEB_SRC.rglob("*.js")):
        if re.search(r"v-html|innerHTML|<rich-text", f.read_text(encoding="utf-8")):
            hits.append(str(f.relative_to(WEB_SRC)))
    assert not hits, hits


@pytest.mark.parametrize("raw", [
    "javascript:alert(1)", "JavaScript://www.bilibili.com/%0aalert(1)", "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)", "https://www.bilibili.com\"><script>alert(1)</script>",
])
def test_link_url_scheme_safe(raw):
    """學習鏈接：非 http(s) 拒收；能通過的結果必為 http(s) 且不含引號尖括號。"""
    try:
        url, _, _ = links.normalize_url(raw)
    except links.LinkError:
        return
    assert re.match(r"^https?://", url) and not re.search(r"[\"'<>]", url), url


@pytest.mark.parametrize("platform", ["zcool", "behance", "bilibili"])
@pytest.mark.parametrize("raw", [
    "javascript:alert(1)", "javascript://space.bilibili.com/123%0aalert(1)",
    "https://space.bilibili.com/123\"onmouseover=alert(1)", "data:text/html,x",
])
def test_profile_url_scheme_safe(platform, raw):
    """作品主頁地址：只輸出規整後的 https 地址，否則 400。"""
    try:
        _, url = identity_portfolio.parse_profile(platform, raw)
    except Exception as e:  # CommunityError
        assert getattr(e, "status", 400) == 400
        return
    assert url.startswith("https://") and not re.search(r"[\"'<>]", url), url
