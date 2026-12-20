# 用途：工具包（M17-2，2026-12-20）。技能（能力）只認代碼；常用工具的名稱、地區和所屬技能在 seed_data/toolkits.json，
#       換工具只改那個文件再重啟 API，不動技能樹、題目和勳章。
# 每週自動核對一次：GitHub 最新發佈版，或官網仍出現產品名；版本、最後核實日期存 toolkit_checks。
# 核對不過只記錄和告警，不會自動下架工具；沒有 check 的（實物器材、官網擋程序訪問的）要人工核對。
# 用法：python -m pathpilot.toolkits check（有工具連續 2 次不過時退出碼 1，由 cronwrap 告警）；python -m pathpilot.toolkits report
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .models import ToolkitCheck

PATH = Path(__file__).parent / "seed_data" / "toolkits.json"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
TIMEOUT = 25
ALERT_FAILS = 2                   # 連續幾次核對不過才告警（單次多半是網絡問題）
RECOUNT = timedelta(days=1)       # 一天內重跑不重複累計失敗次數


@lru_cache(maxsize=1)
def items() -> list[dict]:
    """全部工具包，按顯示順序。"""
    return json.loads(PATH.read_text(encoding="utf-8"))["items"]


def label(it: dict) -> str:
    """顯示名；改過名的帶上舊名，方便對照招聘和教程。"""
    return f"{it['name']}（原{it['former']}）" if it.get("former") else it["name"]


def tools_for(code: str, region: str) -> list[str]:
    """某技能在某地區的常用工具。"""
    return [label(it) for it in items() if code in it["skills"][region]]


def probe(it: dict, client) -> tuple[str | None, str | None]:
    """核對一個工具，返回（版本, 錯誤）；錯誤為 None 即通過。"""
    c = it["check"]
    url = f"https://api.github.com/repos/{c['repo']}/releases/latest" if "repo" in c else c["url"]
    try:
        r = client.get(url)
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}"
        if "repo" in c:
            return str(r.json()["tag_name"])[:40], None
    except Exception as e:  # 單個工具出錯不影響其他工具
        return None, f"{type(e).__name__}: {e}"[:200]
    if c["expect"] not in r.text:
        return None, f"頁面沒有「{c['expect']}」，可能已改名或停服"
    if "version" not in c:
        return None, None
    m = re.search(c["version"], r.text)
    return (m[1][:40], None) if m else (None, "頁面上找不到版本號")


def record(conn: Connection, key: str, version: str | None, error: str | None, now: datetime) -> int:
    """寫入一次核對結果，返回連續失敗次數。失敗時保留上次的版本和核實日期。"""
    T = ToolkitCheck
    old = conn.execute(select(T.fails, T.failed_at).where(T.key == key)).first()
    if error is None:
        v = {"version": version, "verified_at": now, "fails": 0, "failed_at": None, "error": None}
    elif old and old.failed_at and now - old.failed_at < RECOUNT:
        v = {"fails": old.fails, "error": error}
    else:
        v = {"fails": (old.fails if old else 0) + 1, "failed_at": now, "error": error}
    conn.execute(insert(T).values(key=key, **v).on_conflict_do_update(index_elements=["key"], set_=v))
    return v["fails"]


def check(engine, client=None, now: datetime | None = None) -> dict[str, tuple[int, str]]:
    """核對全部可核對的工具，返回 {工具: (連續失敗次數, 錯誤)}。先聯網再開事務，不佔着數據庫連接。"""
    import httpx

    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": UA})
    try:
        got = {it["key"]: probe(it, client) for it in items() if it.get("check")}
    finally:
        if own:
            client.close()
    now, bad = now or datetime.now(timezone.utc), {}
    with engine.begin() as conn:
        for key, (version, error) in got.items():
            n = record(conn, key, version, error, now)
            if error:
                bad[key] = (n, error)
    return bad


def report(conn: Connection) -> str:
    """工具包現況，Markdown 表。"""
    rows = {r.key: r for r in conn.execute(select(ToolkitCheck.__table__))}
    out = ["| 工具 | 版本 | 最後核實 | 內地 | 香港 | 備註 |", "|---|---|---|---|---|---|"]
    for it in items():
        r = rows.get(it["key"])
        note = "人工核對" if not it.get("check") else r.error if r and r.error else "" if r else "未核對"
        day = f"{r.verified_at.astimezone():%Y-%m-%d}" if r and r.verified_at else "—"
        out.append(f"| {label(it)} | {(r and r.version) or '—'} | {day} | {'、'.join(it['skills']['mainland']) or '—'} | "
                   f"{'、'.join(it['skills']['hk']) or '—'} | {note} |")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    """命令行入口。"""
    from .db import get_engine

    if argv == ["report"]:
        with get_engine().connect() as conn:
            print(report(conn))
        return 0
    if argv != ["check"]:
        print("用法：python -m pathpilot.toolkits check|report", file=sys.stderr)
        return 2
    bad = check(get_engine())
    total = sum(bool(it.get("check")) for it in items())
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} toolkits 核對 {total} 個，通過 {total - len(bad)} 個")
    for key, (n, error) in bad.items():
        print(f"  不過：{key}（連續 {n} 次）{error}")
    return 1 if any(n >= ALERT_FAILS for n, _ in bad.values()) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
