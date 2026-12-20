# 用途：把 data/jobs/jobs.sqlite3 的 jobs、ai_llm、job_level 增量同步到 PostgreSQL 鏡像表
#       （src_jobs、src_ai_llm、src_job_level）。日期：2026-11-30（M1-1）。
# 做法：逐行計算內容哈希，只寫入新增或變化的行；源中已不存在的行從鏡像刪除（完全鏡像）。
# 保護：源表行數驟降（< 目標的 50%）時中止，避免 sqlite 損壞或採集異常清空鏡像；--force 可跳過。
# 運行：cd app/server && .venv/bin/python -m pathpilot.jobsync [--sqlite 路徑] [--dry-run] [--force]
# 接在每日 02:40 採集＋判讀任務之後（crontab 同一行末尾）。
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from .config import PROJECT_ROOT

DEFAULT_SQLITE = PROJECT_ROOT / "data" / "jobs" / "jobs.sqlite3"
SHRINK_GUARD = 0.5  # 源行數低於目標的這個比例即中止
BATCH = 500

# 源表 → (目標表, 欄位列表, JSON 欄位)
TABLES: dict[str, tuple[str, list[str], set[str]]] = {
    "jobs": (
        "src_jobs",
        ["key", "market", "source", "url", "title", "company", "location", "date_posted", "salary",
         "description", "query", "first_seen", "last_seen", "ai_title", "ai_body"],
        {"ai_body"},
    ),
    "ai_llm": (
        "src_ai_llm",
        ["key", "level", "uses", "is_ai_role", "seniority", "years", "skills", "model", "tokens", "at"],
        {"uses", "skills"},
    ),
    "job_level": (
        "src_job_level",
        ["key", "title_std", "family", "level", "years", "sal_min", "sal_max", "currency", "period",
         "skills", "manages", "model", "tokens", "at"],
        {"skills"},
    ),
}


class SyncAborted(RuntimeError):
    """同步被保護規則中止。"""


@dataclass
class TableResult:
    """單表同步結果。"""

    source: int = 0
    inserted: int = 0
    updated: int = 0
    deleted: int = 0
    unchanged: int = 0


@dataclass
class SyncResult:
    """整體同步結果。"""

    tables: dict[str, TableResult] = field(default_factory=dict)
    seconds: float = 0.0

    def summary(self) -> str:
        """一行摘要。"""
        parts = [f"{t}: 源{r.source} 新{r.inserted} 改{r.updated} 刪{r.deleted} 同{r.unchanged}"
                 for t, r in self.tables.items()]
        return "；".join(parts) + f"（{self.seconds:.1f}s）"


def _parse_json(v):
    """sqlite 中的 JSON 文本轉對象；無法解析時原樣保存為 JSON 字符串。"""
    if v is None or v == "":
        return None
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return v


def _clean(v):
    """去掉 PostgreSQL 文本不接受的 NUL 字符（部分 JD 原文帶有）。"""
    return v.replace("\x00", "") if isinstance(v, str) else v


def row_hash(values: list) -> str:
    """一行原始值的 md5（用於判斷是否變化）。"""
    raw = json.dumps(values, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def open_sqlite(path: Path) -> sqlite3.Connection:
    """只讀打開 sqlite（採集寫入時等待最多 30 秒）。"""
    if not path.is_file():
        raise FileNotFoundError(f"找不到 {path}")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)


def sync_table(src: sqlite3.Connection, conn: Connection, name: str, *, force: bool = False,
               dry_run: bool = False) -> TableResult:
    """同步一張表；調用方負責事務。"""
    target, cols, json_cols = TABLES[name]
    res = TableResult()
    rows = src.execute(f"SELECT {', '.join(cols)} FROM {name}").fetchall()
    res.source = len(rows)
    existing = dict(conn.execute(text(f"SELECT key, src_hash FROM {target}")).all())
    if existing and not force and res.source < len(existing) * SHRINK_GUARD:
        raise SyncAborted(f"{name}: 源 {res.source} 行 < 鏡像 {len(existing)} 行的 {SHRINK_GUARD:.0%}，中止（--force 可跳過）")

    changed: list[dict] = []
    seen: set[str] = set()
    for r in rows:
        key = r[0]
        if key is None or key in seen:
            continue
        seen.add(key)
        h = row_hash(list(r))
        old = existing.get(key)
        if old == h:
            res.unchanged += 1
            continue
        if old is None:
            res.inserted += 1
        else:
            res.updated += 1
        vals = [_clean(v) for v in r]
        rec = {c: (_parse_json(v) if c in json_cols else v) for c, v in zip(cols, vals)}
        for c in json_cols:  # JSONB 參數需序列化
            rec[c] = None if rec[c] is None else json.dumps(rec[c], ensure_ascii=False).replace("\\u0000", "")
        rec["src_hash"] = h
        changed.append(rec)
    gone = [k for k in existing if k not in seen]
    res.deleted = len(gone)
    if dry_run:
        return res

    if changed:
        col_list = cols + ["src_hash"]
        vals = ", ".join(f"CAST(:{c} AS JSONB)" if c in json_cols else f":{c}" for c in col_list)
        upd = ", ".join(f"{c} = EXCLUDED.{c}" for c in col_list if c != "key")
        stmt = text(
            f"INSERT INTO {target} ({', '.join(col_list)}, synced_at) VALUES ({vals}, now()) "
            f"ON CONFLICT (key) DO UPDATE SET {upd}, synced_at = now()"
        )
        for i in range(0, len(changed), BATCH):
            conn.execute(stmt, changed[i:i + BATCH])
    for i in range(0, len(gone), BATCH):
        conn.execute(text(f"DELETE FROM {target} WHERE key = ANY(:keys)"), {"keys": gone[i:i + BATCH]})
    return res


def sync_all(sqlite_path: Path, conn: Connection, *, force: bool = False, dry_run: bool = False) -> SyncResult:
    """同步三張表並在 app_meta 記錄最後同步時間和摘要；調用方負責提交。"""
    t0 = time.monotonic()
    out = SyncResult()
    src = open_sqlite(sqlite_path)
    try:
        for name in TABLES:
            out.tables[name] = sync_table(src, conn, name, force=force, dry_run=dry_run)
    finally:
        src.close()
    out.seconds = time.monotonic() - t0
    if not dry_run:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for k, v in (("jobs_sync_at", now), ("jobs_sync_summary", out.summary()[:1000])):
            conn.execute(
                text("INSERT INTO app_meta (key, value, updated_at) VALUES (:k, :v, now()) "
                     "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                {"k": k, "v": v},
            )
    return out


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    ap = argparse.ArgumentParser(description="jobs.sqlite3 → PostgreSQL 增量同步")
    ap.add_argument("--sqlite", type=Path, default=DEFAULT_SQLITE)
    ap.add_argument("--dry-run", action="store_true", help="只統計不寫入")
    ap.add_argument("--force", action="store_true", help="跳過行數驟降保護")
    a = ap.parse_args(argv)
    from .db import get_engine

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with get_engine().begin() as conn:  # 單一事務：任一表失敗則全部回滾
            res = sync_all(a.sqlite, conn, force=a.force, dry_run=a.dry_run)
    except (SyncAborted, FileNotFoundError, sqlite3.Error, SQLAlchemyError) as e:
        print(f"{stamp} jobsync 失敗：{str(e).splitlines()[0][:300]}", file=sys.stderr)
        return 2
    print(f"{stamp} jobsync{'（dry-run）' if a.dry_run else ''} {res.summary()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
