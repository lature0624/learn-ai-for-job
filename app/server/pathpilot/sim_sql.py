# 用途：M17-9③ SQL 取數訓練（F0-2，2026-12-19）：一家模擬網店的四張表，用戶自己寫查詢、運行看結果；交卷時在眼前的數據和另一批數據上各跑一次，
#       結果都和參考一致才算對（寫死數字過不了）。由 sim_tasks 調用，全部由程序判分，不調用模型；店鋪、客人和訂單都是虛構的。
# 安全：用戶的 SQL 只在 sql_box.py 的子進程裡執行（只讀、限時、限內存）；參考答案和常見錯法是自己寫的，在本進程執行。
# 文字：庫裡的中文值只用簡繁寫法相同的詞（北京、水杯、未填…），因為頁面會做簡繁轉換，不同寫法會讓用戶照抄也查不到。
# 加題：在 task() 加一種，寫清 ref 和 traps（must=True 的錯法一定要和參考結果不同，build 會挑數據保證），再放進 PLAN。
from __future__ import annotations

import json
import random
import sqlite3
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

SQL_MAX = 2000
SHOW = 30                        # 試運行最多顯示的行數
TOL = .051                       # 數值誤差：百分比保留 1 位小數或不取整都算對
BOX = Path(__file__).with_name("sql_box.py")
_GATE = threading.BoundedSemaphore(2)      # 同時最多兩個沙箱，避免擠佔內存
CITIES = ["北京", "上海", "深圳", "杭州", "成都"]
PRICE = {"水杯": 39, "毛巾": 25, "背包": 168, "拖鞋": 45, "牙刷": 12}
CHANNELS = ["app", "web", "mini"]
COLS = {
    "customers": [["id", "客户编号"], ["city", "城市，可能没填（NULL）"], ["joined", "注册日期"]],
    "orders": [["id", "订单编号"], ["customer_id", "客户编号；没登录下的单是 NULL"], ["channel", "渠道：app、web、mini"], ["status", "状态：paid 已付款、done 已完成、cancel 已取消"],
               ["created_at", "下单时间，如 2026-10-31 09:20:00"], ["amount", "整张订单的金额（元）"]],
    "items": [["order_id", "订单编号；一张订单可以有几行"], ["product", "产品"], ["qty", "件数"], ["price", "单价（元）"]],
    "refunds": [["id", "退款编号"], ["order_id", "订单编号；一张订单可以退几次"], ["amount", "这一次退的金额（元）"]],
}
LAW = ["有效订单：status 不是 cancel 的订单", "下单时间带时分秒，按月取数时别漏掉最后一天", "列的顺序要和题目一样，列名随意，行的顺序随意", "交卷时会换一批数据再跑一次，不要把数字写死"]
PLAN = {1: ["channel", "buyers"], 2: ["channel", ("city", "rate"), "never"], 3: ["first", "compare", ("city", "rate"), "never"]}


# ================ 數據 ================

def data(seed: int, m: int) -> dict:
    """一家店兩個多月的數據（m＝要查的月份）；特意放進月底的單、只有取消單的客戶、沒登錄的單、多行明細和多次退款。"""
    rng = random.Random(seed)
    cust = [[i, None if i % 8 == 3 else rng.choice(CITIES), f"2026-{rng.randrange(1, m):02d}-{rng.randrange(1, 29):02d}"] for i in range(1, 31)]
    start, cur, nxt = datetime(2026, m - 1, 1), datetime(2026, m, 1), datetime(2026, m + 1, 1)
    span = int((nxt - start).total_seconds() // 60) + 5 * 1440
    last = int((nxt - start).total_seconds() // 60) - 1440          # 最後一天零點
    late = {last + x for x in rng.sample(range(480, 1380), 4)}
    times = sorted(late | set(rng.sample(range(span), 140)))
    only = set(rng.sample(range(len(times)), 5))                     # 給「只有取消單」的客戶
    orders, items, refunds = [], [], []
    for n, t in enumerate(times):
        at = start + timedelta(minutes=t)
        who, status = None if rng.random() < .12 else rng.randrange(1, 27), "cancel" if rng.random() < .16 else rng.choice(["paid", "done", "done"])
        if n in only and t not in late:
            who, status = rng.choice([27, 28]), "cancel"
        elif t in late:
            status = "paid"
        goods = [p for p in PRICE if not (p == "牙刷" and at < cur or p == "拖鞋" and at >= cur)]      # 各有一種產品只在其中一個月賣
        rows = [[1001 + n, p, rng.randrange(1, 4), PRICE[p]] for p in rng.sample(goods, rng.choice([1, 2, 2, 3]))]
        total = sum(r[2] * r[3] for r in rows)
        items += rows
        orders.append([1001 + n, who, rng.choice(CHANNELS), status, at.strftime("%Y-%m-%d %H:%M:%S"), total])
        if rng.random() < (.5 if status == "cancel" else .2):
            part = total if status == "cancel" else max(2, total * rng.randrange(2, 8) // 10)
            for x in [part // 2, part - part // 2] if rng.random() < .5 else [part]:
                refunds.append([len(refunds) + 1, 1001 + n, x])
    rows = {"customers": cust, "orders": orders, "items": items, "refunds": refunds}
    return {k: {"cols": [c[0] for c in COLS[k]], "rows": v} for k, v in rows.items()}


# ================ 題目 ================

def task(kind: str, m: int) -> dict:
    """一道題：題面、要輸出的列、提示、參考查詢、常見錯法 [(查詢, 原因, must)]；第一個錯法同時當作「AI 寫的初稿」。"""
    a, b, end = f"2026-{m:02d}-01", f"2026-{m + 1:02d}-01", f"2026-{m:02d}-{(datetime(2026, m + 1, 1) - timedelta(days=1)).day}"
    prev = f"2026-{m - 1:02d}-01"
    mon = f"o.created_at >= '{a}' AND o.created_at < '{b}'"
    ok = "o.status <> 'cancel'"
    cut = f"o.created_at >= '{a}' AND o.created_at <= '{end}'"
    if kind == "channel":
        q = lambda w: f"SELECT o.channel, COUNT(*) AS orders, SUM(o.amount) AS amount\nFROM orders o\nWHERE {w}\nGROUP BY o.channel"  # noqa: E731
        return {"name": "各渠道的订单", "text": f"{m} 月每个渠道有多少张有效订单，合计多少钱？", "cols": ["渠道", "订单数", "金额"], "tip": "用 WHERE 选出有效订单和月份，再用 GROUP BY 按渠道分组。",
                "ref": q(f"{ok}\n  AND {mon}"), "traps": [(q(f"{ok}\n  AND {cut}"), f"漏了 {m} 月最后一天：'{end} 09:20:00' 比 '{end}' 大，要写成小于下个月 1 日", True),
                                                              (q(mon), "把已取消的订单也算进去了", True), (q(ok), f"没有限定 {m} 月", True), (q(f"o.status = 'done' AND {mon}"), "只算了已完成的，漏了已付款（paid）的订单", True)]}
    if kind == "buyers":
        q = lambda x, w: f"SELECT {x} AS buyers\nFROM orders o\nWHERE {w}"  # noqa: E731
        good = f"{ok}\n  AND {mon}"
        return {"name": "下过单的客户数", "text": f"{m} 月有多少个不同的客户下过有效订单？没登录下的单不算。", "cols": ["客户数"], "tip": "同一个客户可能下好几单，数人数要去重：COUNT(DISTINCT 列名)。它会自动跳过 NULL。",
                "ref": q("COUNT(DISTINCT o.customer_id)", good), "traps": [(q("COUNT(o.customer_id)", good), "同一个客户下几单就数了几次，要用 COUNT(DISTINCT …)", True), (q("COUNT(*)", good), "数的是订单，不是客户", True),
                                                                             (q("COUNT(DISTINCT o.customer_id)", mon), "把只有取消单的客户也算进去了", False), (q("COUNT(DISTINCT o.customer_id)", ok), f"没有限定 {m} 月", False),
                                                                             (q("COUNT(DISTINCT o.customer_id)", f"{ok} AND {cut}"), f"漏了 {m} 月最后一天", False)]}
    if kind == "city":
        pre = "(SELECT order_id, SUM(qty) AS qty FROM items GROUP BY order_id)"
        q = lambda city, j, it, w: f"SELECT {city} AS city, SUM(o.amount) AS amount, SUM(i.qty) AS qty\nFROM orders o\n{j} customers c ON c.id = o.customer_id\nJOIN {it} i ON i.order_id = o.id\nWHERE {w}\nGROUP BY {city}"  # noqa: E731
        cc, good = "COALESCE(c.city, '未填')", f"{ok}\n  AND {mon}"
        return {"name": "各城市的金额和件数", "text": f"{m} 月每个城市的有效订单，合计多少钱、多少件？城市没填的、没登录下的单，都归到“未填”。", "cols": ["城市", "金额", "件数"], "tip": "一张订单有几行明细，直接连接会让订单金额重复相加。先把明细按订单合并，再连接。",
                "ref": q(cc, "LEFT JOIN", pre, good), "traps": [(q(cc, "LEFT JOIN", "items", good), "订单连上多行明细后，订单金额被重复相加。先把 items 按订单合并，再连接", True), (q(cc, "JOIN", pre, good), "用 JOIN 连客户表，没登录的订单被丢掉了，要用 LEFT JOIN", True),
                                                                    (q("c.city", "LEFT JOIN", pre, good), "空的城市没有写成“未填”", True), (q(cc, "LEFT JOIN", pre, mon), "把已取消的订单也算进去了", True), (q(cc, "LEFT JOIN", pre, f"{ok} AND {cut}"), f"漏了 {m} 月最后一天", True)]}
    if kind == "rate":
        pre = "(SELECT order_id, SUM(amount) AS amount FROM refunds GROUP BY order_id)"
        q = lambda j, it, w, h="100.0": f"SELECT o.channel, ROUND({h} * SUM(COALESCE(r.amount, 0)) / SUM(o.amount), 1) AS rate\nFROM orders o\n{j} {it} r ON r.order_id = o.id\nWHERE {w}\nGROUP BY o.channel"  # noqa: E731
        good = f"{ok}\n  AND {mon}"
        return {"name": "各渠道的退款率", "text": f"{m} 月下的有效订单，每个渠道的退款率是多少？退款率 = 这些订单的退款总额 ÷ 订单总金额 × 100，保留 1 位小数，不写百分号。", "cols": ["渠道", "退款率"], "tip": "一张订单可能退几次，直接连接会让订单金额重复相加。没退过款的订单也要算进分母。",
                "ref": q("LEFT JOIN", pre, good), "traps": [(q("LEFT JOIN", "refunds", good), "一张订单退几次，订单金额就在分母里加了几次。先把 refunds 按订单合并，再连接", True), (q("JOIN", pre, good), "用 JOIN 只剩下退过款的订单，分母太小，要用 LEFT JOIN", True),
                                                            (q("LEFT JOIN", pre, mon), "把已取消的订单也算进去了", True), (q("LEFT JOIN", pre, good, "100"), "整数除整数会丢掉小数，要乘 100.0", False), (q("LEFT JOIN", pre, f"{ok} AND {cut}"), f"漏了 {m} 月最后一天", False)]}
    if kind == "never":
        return {"name": "从没下过有效订单的客户", "text": "哪些客户从来没有下过有效订单？不限月份；只有取消单的客户也要列出来。", "cols": ["客户编号"], "tip": "可以用 NOT EXISTS。用 NOT IN 时要小心：名单里只要有一个 NULL，结果就会是空的。",
                "ref": "SELECT c.id\nFROM customers c\nWHERE NOT EXISTS (\n  SELECT 1 FROM orders o\n  WHERE o.customer_id = c.id AND o.status <> 'cancel'\n)",
                "traps": [("SELECT c.id\nFROM customers c\nWHERE c.id NOT IN (\n  SELECT o.customer_id FROM orders o\n  WHERE o.status <> 'cancel'\n)", "名单里有 NULL（没登录的订单），NOT IN 就一行也查不出来。先排除 NULL，或改用 NOT EXISTS", True),
                          ("SELECT c.id FROM customers c LEFT JOIN orders o ON o.customer_id = c.id WHERE o.id IS NULL", "漏了只有取消单的客户", True),
                          ("SELECT DISTINCT c.id FROM customers c LEFT JOIN orders o ON o.customer_id = c.id WHERE o.id IS NULL OR o.status = 'cancel'", "把下过有效订单、又取消过别的单的客户也列进来了", True)]}
    if kind == "first":
        q = lambda w: f"WITH f AS (\n  SELECT o.customer_id, o.channel,\n    ROW_NUMBER() OVER (PARTITION BY o.customer_id ORDER BY o.created_at) AS rn\n  FROM orders o\n  WHERE {w}\n)\nSELECT channel, COUNT(*) AS customers\nFROM f\nWHERE rn = 1\nGROUP BY channel"  # noqa: E731
        return {"name": "客户第一单来自哪里", "text": "每个客户的第一张有效订单来自哪个渠道？按渠道数人数。不限月份；没登录下的单不算。", "cols": ["渠道", "客户数"], "tip": "",
                "ref": q(f"{ok} AND o.customer_id IS NOT NULL"), "traps": [("SELECT o.channel, COUNT(DISTINCT o.customer_id) AS customers\nFROM orders o\nWHERE o.status <> 'cancel'\nGROUP BY o.channel", "数的是在每个渠道下过单的客户，同一个人会在几个渠道各算一次。要先找出每人的第一单", True),
                                                                              (q("o.customer_id IS NOT NULL"), "把已取消的订单当成了第一单", False), (q(ok), "没登录的订单（NULL）被当成了一个客户", True)]}
    q = lambda el, w: f"SELECT i.product,\n  SUM(CASE WHEN o.created_at < '{a}' THEN i.qty{el} END) AS prev,\n  SUM(CASE WHEN o.created_at >= '{a}' THEN i.qty{el} END) AS cur\nFROM orders o\nJOIN items i ON i.order_id = o.id\nWHERE {w}\nGROUP BY i.product"  # noqa: E731
    two = lambda x, y: f"(SELECT i.product, SUM(i.qty) AS qty FROM orders o JOIN items i ON i.order_id = o.id WHERE o.status <> 'cancel' AND o.created_at >= '{x}' AND o.created_at < '{y}' GROUP BY i.product)"  # noqa: E731
    rng2 = f"o.created_at >= '{prev}' AND o.created_at < '{b}'"
    return {"name": "两个月的销量对比", "text": f"每种产品在 {m - 1} 月和 {m} 月的有效订单里各卖了多少件？只在其中一个月卖过的也要列出来，没卖的月份写 0。", "cols": ["产品", f"{m - 1} 月件数", f"{m} 月件数"], "tip": "",
            "ref": q(" ELSE 0", f"{ok}\n  AND {rng2}"), "traps": [(f"SELECT x.product, x.qty AS prev, y.qty AS cur\nFROM {two(prev, a)} x\nJOIN {two(a, b)} y ON y.product = x.product", "只剩下两个月都卖过的产品，漏了只卖过一个月的", True),
                                                                   (q("", f"{ok} AND {rng2}"), "没卖的月份是空的（NULL），要写成 0", True), (q(" ELSE 0", rng2), "把已取消的订单也算进去了", True),
                                                                   (q(" ELSE 0", f"{ok} AND o.created_at >= '{prev}' AND o.created_at <= '{end}'"), f"漏了 {m} 月最后一天", True), (q(" ELSE 0", f"{ok} AND o.created_at >= '{prev}'"), f"把 {m + 1} 月的订单也算进 {m} 月了", False)]}


def _open(db: dict) -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    for name, t in db.items():
        c.execute(f"CREATE TABLE {name} ({', '.join(t['cols'])})")
        c.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(t['cols']))})", t["rows"])
    return c


def same(a: list, b: list) -> bool:
    """兩個結果是否一致：行的順序不論，數值容許四捨五入的誤差，空值和 0 不同。"""
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    key = lambda r: [(0, "") if v is None else (1, f"{v:020.1f}") if num(v) else (2, str(v)) for v in r]  # noqa: E731
    eq = lambda x, y: abs(x - y) <= TOL if num(x) and num(y) else type(x) is type(y) and x == y  # noqa: E731
    return len(a) == len(b) and all(len(x) == len(y) and all(map(eq, x, y)) for x, y in zip(sorted(a, key=key), sorted(b, key=key)))


def _fit(db: dict, tasks: list[dict]) -> bool:
    """這批數據能不能分辨出每種必須分辨的錯法。"""
    c = _open(db)
    for t in tasks:
        good = c.execute(t["ref"]).fetchall()
        if not good or any(must and same(c.execute(s).fetchall(), good) for s, _, must in t["traps"]):
            return False
    return True


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關單表兩題；第 2 關三題，其中一題改 AI 寫錯的初稿；第 3 關四題，沒有提示和核對數。"""
    m = rng.choice([9, 10, 11])
    kinds = [rng.choice(k) if isinstance(k, tuple) else k for k in PLAN[level]]
    if level > 1:
        rng.shuffle(kinds)
    tasks = [task(k, m) for k in kinds]
    seeds: list[int] = []
    while len(seeds) < 2:
        s = rng.getrandbits(32)
        if _fit(data(s, m), tasks):
            seeds.append(s)
    db = data(seeds[0], m)
    draft = {1: "channel", 2: next((k for k in kinds if k in ("city", "rate")), ""), 3: rng.choice(kinds)}[level]
    start = {k: "SELECT o.channel, COUNT(*) AS orders\nFROM orders o\nGROUP BY o.channel" if level == 1 else t["traps"][0][0] for k, t in zip(kinds, tasks) if k == draft}
    known = ""
    if level < 3:
        total, n = _open(db).execute("SELECT SUM(amount), COUNT(*) FROM orders WHERE status <> 'cancel' AND created_at >= ? AND created_at < ?", (f"2026-{m:02d}-01", f"2026-{m + 1:02d}-01")).fetchone()
        known = f"财务给的核对数：{m} 月有效订单共 {n} 张，合计 {total} 元。"
    pub = {"tables": [{"name": k, "cols": COLS[k], "n": len(t["rows"]), "rows": t["rows"][:5]} for k, t in db.items()], "law": LAW, "known": known, "level": level,
           "tasks": [{"name": t["name"], "text": t["text"], "cols": t["cols"], "tip": t["tip"] if level < 3 else "", "draft": ("skeleton" if level == 1 else "ai") if k in start else ""} for k, t in zip(kinds, tasks)],
           "init": {"sql": [start.get(k, "") for k in kinds]}}
    return pub, {"level": level, "m": m, "kinds": kinds, "seeds": seeds}


# ================ 執行 ================

def tidy(sql: str) -> str:
    """手機輸入法常把引號、逗號、括號打成全角或彎的，先換回半角；去掉末尾分號。"""
    return sql.translate(str.maketrans("‘’“”，（）；＝＜＞＊　\u00a0", "''\"\",();=<>*  ")).strip().rstrip("; \n\t")


def box(dbs: list[dict], sqls: list[str], top: int) -> list[list[dict]]:
    """在沙箱子進程執行；整個進程掛掉時返回超限，不影響 API。"""
    try:
        with _GATE:
            r = subprocess.run([sys.executable, "-I", "-S", str(BOX)], input=json.dumps({"dbs": dbs, "sqls": sqls, "max": top}), capture_output=True, text=True, timeout=12, env={})
        return json.loads(r.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        if len(sqls) > 1:                                   # 一句拖垮整批時逐句重跑，別連累其他題
            one = [box(dbs, [s], top) for s in sqls]
            return [[x[d][0] for x in one] for d in range(len(dbs))]
        return [[{"cols": [], "rows": [], "n": 0, "err": "interrupted"}] for _ in dbs]


BIG = "结果太大，已经停下。检查连接条件有没有漏写"


def say(err: str) -> str:
    """SQLite 的報錯換成看得懂的中文，保留出錯的名字。"""
    tail = err.split(":", 1)[-1].strip()
    for k, v in (("no such column", f"没有这一列：{tail}"), ("no such table", f"没有这张表：{tail}"), ("no such function", f"没有这个函数：{tail}"), ("ambiguous column", f"几张表都有这一列，要写明是哪张表的：{tail}"),
                 ("syntax error", f"语法不对，出错的地方在 {err.split(':')[0].replace('near', '').strip()} 附近"), ("incomplete input", "这句还没有写完，可能少了括号或后半句"), ("unrecognized token", f"有看不懂的符号：{tail}"),
                 ("misuse of aggregate", "SUM、COUNT 这类合计不能写在 WHERE 里，要写在 HAVING 里"), ("misuse of window", "窗口函数不能写在 WHERE 里，先放进子查询"), ("one statement", "一次只能运行一句"), ("not authorized", "这里只能查询，不能改数据，也不支持这个函数或写法"),
                 ("prohibited", "这里只能查询，不支持这张表或这一列"), ("interrupted", "查询太慢，已经停下。检查连接条件有没有漏写"), ("too many rows", "结果超过 2000 行。检查连接条件有没有漏写"), ("out of memory", BIG), ("disk", BIG), ("codec", "有看不懂的符号"), ("null character", "有看不懂的符号"),
                 ("empty", "还没有写查询"), ("wrong number of arguments", "函数的参数个数不对")):
        if k in err:
            return v
    return f"运行出错：{err}"


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不合規返回 None。"""
    q = ans.get("sql") if isinstance(ans, dict) else None
    if not isinstance(q, list) or len(q) != len(pub["tasks"]) or not all(isinstance(x, str) and len(x) <= SQL_MAX for x in q):
        return None
    return {"sql": q}


def act(pub: dict, truth: dict, body: dict) -> dict | None:
    """運行其中一題的查詢；次數不限，只給結果，不說對錯。"""
    a, i = clean(body.get("ans"), pub), body.get("part")
    if body.get("op") != "run" or not a or not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(a["sql"]):
        return None
    r = box([data(truth["seeds"][0], truth["m"])], [tidy(a["sql"][i])], SHOW)[0][0]
    return {"op": "run", "part": i, **r, "err": say(r["err"]) if r["err"] else ""}


# ================ 判分 ================

def ref(pub: dict, truth: dict) -> dict:
    """參考作答。"""
    return {"sql": [task(k, truth["m"])["ref"] for k in truth["kinds"]]}


def _cell(r) -> str:
    return "、".join("空" if v is None else f"{v:g}" if isinstance(v, float) else str(v) for v in r)


def _diff(t: dict, got: dict, good: list, traps: list) -> str:
    """結果哪裡不對：先看是不是常見錯法，再說列數、行數和第一處不同。"""
    if got["err"]:
        return say(got["err"])
    rows = got["rows"]
    for (_, why, _), bad in zip(t["traps"], traps):
        if same(rows, bad) and not same(bad, good):
            return why
    if len(got["cols"]) != len(t["cols"]):
        return f"要 {len(t['cols'])} 列（{'、'.join(t['cols'])}），你查出 {len(got['cols'])} 列"
    if got["n"] != len(good):
        return f"应有 {len(good)} 行，你查出 {got['n']} 行"
    miss = next((r for r in good if not any(same([r], [x]) for x in rows)), None)
    return f"应有一行是“{_cell(miss)}”，你的结果里没有" if miss else "有重复的行"


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """判分：每題在眼前的數據和另一批數據上都要和參考一致；全部做對才過關。"""
    tasks, dbs = [task(k, truth["m"]) for k in truth["kinds"]], [data(s, truth["m"]) for s in truth["seeds"]]
    got = box(dbs, [tidy(x) for x in a["sql"]], 2000)
    cons = [_open(d) for d in dbs]
    checks, rows = [], []
    for i, t in enumerate(tasks):
        why = ""
        for d, c in enumerate(cons):
            good = [list(r) for r in c.execute(t["ref"])]
            if got[d][i]["err"] or not same(got[d][i]["rows"], good):
                why = ("眼前的数据算对了，换一批数据就不对：" if d else "") + _diff(t, got[d][i], good, [[list(r) for r in c.execute(s)] for s, _, _ in t["traps"]])
                break
        checks.append({"name": f"第 {i + 1} 题：{t['name']}", "ok": not why, "hard": True, "msg": why or "两批数据都对"})
        rows.append({"title": t["name"], "ok": not why, "text": t["text"], "yours": a["sql"][i].strip(), "good": t["ref"], "note": why})
    n = sum(x["ok"] for x in checks)
    return {"passed": n == len(checks), "score": round(100 * n / len(checks)), "checks": checks, "sql": {"rows": rows}}
