# 用途：M17-9③ SQL 訓練的沙箱（2026-12-19）：在獨立子進程裡用內存 SQLite 執行用戶寫的一句查詢。由 sim_sql.box() 啟動，不單獨使用。
# 防護：只准 SELECT（authorizer 白名單，禁遞歸、PRAGMA、ATTACH、系統表）；函數用白名單；字符串、列數、指令數有上限；
#       進程限 160MB 內存、6 秒 CPU、不可寫文件；超限只影響這個子進程。
# 協議：標準輸入 JSON {"dbs": [{表: {"cols": [...], "rows": [...]}}], "sqls": [...], "max": 行數}，標準輸出 [[每庫每句 {"cols","rows","n","err"}]]。
import json
import math
import resource
import sqlite3
import sys

STEPS = 3000                    # 每 1000 條虛擬機指令回調一次，最多 300 萬條
ROWS = 2000                     # 結果超過這麼多行就中止
FUNCS = set("""count sum avg min max total round abs coalesce ifnull nullif iif substr substring length lower upper trim ltrim rtrim replace instr like glob
strftime date datetime time julianday group_concat row_number rank dense_rank lag lead first_value last_value ntile""".split())


def allow(code, a, b, db, via):
    """SQLite 授權回調：只放行查詢、讀普通表和白名單函數。"""
    if code == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if code == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_DENY if str(a).lower().startswith(("sqlite_", "pragma_", "json_")) else sqlite3.SQLITE_OK
    if code == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK if str(b).lower() in FUNCS else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_DENY


def val(v):
    """結果值轉成可安全寫入 JSON 的形式。"""
    if isinstance(v, bytes):
        return "（二进制）"
    if isinstance(v, float) and not math.isfinite(v):
        return str(v)
    return v[:200] if isinstance(v, str) else v


def load(db):
    """建庫；之後才打開授權和上限。"""
    c = sqlite3.connect(":memory:", isolation_level=None)
    for name, t in db.items():
        c.execute(f"CREATE TABLE {name} ({', '.join(t['cols'])})")
        c.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(t['cols']))})", t["rows"])
    c.text_factory = lambda b: b.decode("utf-8", "replace")
    for k, n in ((sqlite3.SQLITE_LIMIT_LENGTH, 4000), (sqlite3.SQLITE_LIMIT_SQL_LENGTH, 4000), (sqlite3.SQLITE_LIMIT_COLUMN, 30), (sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 60),
                 (sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 10), (sqlite3.SQLITE_LIMIT_ATTACHED, 0), (sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH, 60)):
        c.setlimit(k, n)
    c.set_authorizer(allow)
    return c


def run(c, sql):
    """執行一句查詢。"""
    left = [STEPS]

    def tick():
        left[0] -= 1
        return left[0] < 0

    c.set_progress_handler(tick, 1000)
    out = {"cols": [], "rows": [], "n": 0, "err": ""}
    try:
        cur = c.execute(sql)
        if cur.description is None:
            return {**out, "err": "empty"}
        rows = cur.fetchmany(ROWS + 1)
        if len(rows) > ROWS:
            return {**out, "err": "too many rows"}
        return {**out, "cols": [str(d[0])[:40] for d in cur.description], "rows": [[val(v) for v in r] for r in rows], "n": len(rows)}
    except MemoryError:
        return {**out, "err": "out of memory"}
    except Exception as e:  # noqa: BLE001  用戶的 SQL 什麼錯都可能有，一律當作文字回報
        return {**out, "err": str(e)[:200] or "error"}


def main():
    for k, n in ((resource.RLIMIT_AS, 160 << 20), (resource.RLIMIT_CPU, 6), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(k, (n, n))
    q = json.load(sys.stdin)
    out = []
    for db in q["dbs"]:
        c = load(db)
        out.append([{**r, "rows": r["rows"][:q["max"]]} for r in (run(c, s) for s in q["sqls"])])
        c.close()
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
