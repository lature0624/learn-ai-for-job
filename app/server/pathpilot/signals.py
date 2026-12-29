# 用途：M17-7 早期信號（2026-12-29）：每週讀 AI 工具的官方發佈記錄和選定的 GitHub 教程倉庫，在「前沿」頁列「工具刚更新」。
#   - 工具取官方最新正式發佈（releases/latest）；教程倉庫取正文路徑最近一次改動，不看倉庫最後提交（改個時間戳也會變）。
#   - 只供參考：不進雷達統計，不改變任何技術的狀態；能不能學、能不能考仍由招聘決定。
#   - 來源在 seed_data/signals.json；結果存 app_meta 的 signal:<倉庫>。單個來源失敗時保留上次結果。每週一隨雷達快照更新。
# 用法：python -m pathpilot.signals
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

PATH = Path(__file__).parent / "seed_data" / "signals.json"
SHOW_DAYS = 30      # 只列近 30 天有更新的
API = "https://api.github.com/repos/"


def items() -> list[dict]:
    """全部來源。"""
    return json.loads(PATH.read_text(encoding="utf-8"))["items"]


def ver(tag: str) -> str:
    """發佈標籤 → 版本號：rust-v0.180.0 → 0.180.0，n8n@3.7.6 → 3.7.6，日期式的原樣。"""
    m = re.search(r"\d+\.\d[\w.-]*", tag) or re.search(r"\d[\d-]*$", tag)
    return m[0][:40] if m else ""


def probe(it: dict, client) -> dict | None:
    """讀一個來源，返回 {version, on}；失敗返回 None。"""
    try:
        if "path" in it:
            r = client.get(f"{API}{it['repo']}/commits", params={"path": it["path"], "per_page": 1})
            r.raise_for_status()
            c = r.json()[0]
            return {"version": "", "on": c["commit"]["committer"]["date"][:10]}
        r = client.get(f"{API}{it['repo']}/releases/latest")
        r.raise_for_status()
        d = r.json()
        return {"version": ver(str(d["tag_name"])), "on": d["published_at"][:10]}
    except Exception:  # noqa: BLE001  單個來源出錯不影響其他
        return None


def load(conn: Connection) -> dict:
    """上次結果 {工具名: {version, on}}；每個來源存一行（app_meta 單行上限 1024 字）。"""
    rows = dict(conn.execute(text("SELECT key, value FROM app_meta WHERE key LIKE 'signal:%'")).all())
    return {it["name"]: json.loads(rows[k]) for it in items() if (k := f"signal:{it['repo']}"[:64]) in rows}


def update(engine, client=None) -> tuple[int, list[str]]:
    """讀全部來源並保存，返回（成功數, 失敗的工具名）。先聯網再開事務。"""
    import httpx

    own = client is None
    client = client or httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    try:
        got = {it["name"]: probe(it, client) for it in items()}
    finally:
        if own:
            client.close()
    good = [(f"signal:{it['repo']}"[:64], got[it["name"]]) for it in items() if got[it["name"]]]
    with engine.begin() as conn:
        for k, v in good:
            conn.execute(text("INSERT INTO app_meta (key, value, updated_at) VALUES (:k, :v, now()) ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = now()"),
                         {"k": k, "v": json.dumps(v)})
    return len(good), [k for k, v in got.items() if not v]


def recent(conn: Connection, now: datetime | None = None) -> list[dict]:
    """近 30 天有更新的，新的在前：[{name, what, codes, version, on, url}]。"""
    cut = ((now or datetime.now(timezone.utc)) - timedelta(days=SHOW_DAYS)).date().isoformat()
    old = load(conn)
    out = [{"name": it["name"], "what": it["what"], "codes": it["codes"], "url": f"https://github.com/{it['repo']}" + ("" if "path" in it else "/releases"), **old[it["name"]]} for it in items() if it["name"] in old and old[it["name"]]["on"] >= cut]
    return sorted(out, key=lambda x: x["on"], reverse=True)


if __name__ == "__main__":
    from .db import get_engine

    n, bad = update(get_engine())
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} signals 成功 {n}，失敗 {len(bad)}：{'、'.join(bad)}")
