# 用途：M17-5b 外部課程（2026-12-29 用戶同意納入）。
#   ① 技能頁「学」一欄：seed_data/courses.json，只放鏈接，不搬內容。
#   ② 每月看一次 AI 學習平台有沒有新課，只作新技能線索；開不開新技能仍由招聘決定，先問用戶。
#      已見過的課程存 app_meta 的 course_seen:<平台>（每門課 6 位校驗碼，單行上限 1024 字）；同時檢查 ① 的鏈接能否打開。
#      Google Skills 拒絕程序讀取（403），不繞過，由人手查看。
#   隨每週雷達運行，本月看過就跳過。
# 用法：python -m pathpilot.courses（立即看一次）
from __future__ import annotations

import json
import re
import zlib
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

PATH = Path(__file__).parent / "seed_data" / "courses.json"
ROW, KEEP = 140, 700  # 每行 140 門（單行 1024 字），每個平台最多記 700 門
SOURCES = [
    ("hf", "Hugging Face Learn", "https://huggingface.co/learn", r'href="/learn/([a-z0-9-]+)'),
    ("dl", "DeepLearning.AI", "https://www.deeplearning.ai/sitemap.xml", r"/(?:courses|short-courses)/([a-z0-9-]+)"),
    ("claude", "Claude 官方課程", "https://academy.claude.com/", r'href="/courses/([a-z0-9-]+)'),
    ("openai", "OpenAI Academy", "https://academy.openai.com/public/content", r"/public/(?:collections|videos)/([a-z0-9-]+)"),
]


def items() -> list[dict]:
    """全部課程鏈接。"""
    return json.loads(PATH.read_text(encoding="utf-8"))["items"]


def for_skill(code: str) -> list[dict]:
    """某技能的課程：[{name, by, lang, url}]。"""
    return [{k: x[k] for k in ("name", "by", "lang", "url")} for x in items() if code in x["codes"]]


def _sig(slug: str) -> str:
    return f"{zlib.crc32(slug.encode()) & 0xffffff:06x}"


def _get(conn: Connection, key: str) -> str:
    return conn.execute(text("SELECT value FROM app_meta WHERE key = :k"), {"k": key}).scalar() or ""


def _put(conn: Connection, key: str, value: str) -> None:
    conn.execute(text("INSERT INTO app_meta (key, value, updated_at) VALUES (:k, :v, now()) "
                      "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = now()"), {"k": key, "v": value})


def look(engine, client=None, force: bool = False, now: datetime | None = None) -> str:
    """看一次各平台新課和課程鏈接，返回報告；本月看過返回空串。先聯網再開事務。"""
    import httpx

    month = (now or datetime.now(timezone.utc)).strftime("%Y-%m")
    with engine.connect() as c:
        if not force and _get(c, "course_look") == month:
            return ""
    own = client is None
    client = client or httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})

    def page(url: str) -> tuple[int, str]:
        try:
            r = client.get(url)
            return r.status_code, r.text
        except httpx.HTTPError:
            return 0, ""

    try:
        got = {k: sorted(set(re.findall(pat, body))) if st == 200 else [] for k, _, url, pat in SOURCES for st, body in [page(url)]}
        dead = [x["name"] for x in items() if page(x["url"])[0] in (404, 410)]
    finally:
        if own:
            client.close()
    out = []
    with engine.begin() as c:
        for k, name, _, _ in SOURCES:
            if not got[k]:  # 打不開或改版：保留舊記錄
                out.append(f"{name}：讀不到課程，請人手查看")
                continue
            old = [x for i in range(KEEP // ROW) for x in _get(c, f"course_seen:{k}:{i}").split()]
            new = [s for s in got[k] if _sig(s) not in old]
            out.append(f"{name}：首次記錄 {len(new)} 門" if not old else f"{name}：新課 {len(new)}{'：' + '、'.join(new[:20]) if new else ''}")
            seen = (old + [_sig(s) for s in new])[-KEEP:]
            for i in range(0, len(seen), ROW):
                _put(c, f"course_seen:{k}:{i // ROW}", " ".join(seen[i:i + ROW]))
        _put(c, "course_look", month)
    out.append("Google Skills：不允許程序讀取，請人手查看")
    out.append(f"課程鏈接失效：{'、'.join(dead) if dead else '無'}")
    return "\n".join(out)


if __name__ == "__main__":
    from .db import get_engine

    print(look(get_engine(), force=True))
