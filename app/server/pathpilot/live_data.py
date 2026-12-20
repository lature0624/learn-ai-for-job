# 用途：路線 F「AI 協同數據分析」現場上機題（2026-12-19，M17-9 ④）：F0-1～F1-4 每項 3 個場景，沿用 live_task 的作答、上傳和評審流程。
#       ① 數據按作答 id 派生（params 只有材料編號 no，題面和參考答案都由 no 重算），每次作答不同；店名、人名、電話、單號全部虛構。
#       ② 考生用自己的表格工具、數據庫或腳本當場做完並連續錄屏，可以用 AI；評審由管理員做，參考答案只給評審員。
#       ③ 參考答案由程序算出；tests/test_route_f.py 按題面文字另外重算一遍核對（SQL 題在 SQLite 實際執行）。
#       侷限：錄屏不能證明操作的是本人，只能靠挑戰碼、本次材料和人工評審降低風險。
#       改已有題面會同時改變已交卷作答的題面和參考答案（都是重算的），要改請另加新題。
# 用法：cd app/server && .venv/bin/python -m pathpilot.live_data   （冪等建題並直接上架）
from __future__ import annotations

import statistics
from typing import Callable

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import live_task
from .live_soft import ACTOR, SOFT_LIMIT_SEC, SOFT_RUBRIC, _lines, _no, _rng
from .live_task import LiveTask

SKILLS = ("F0-1", "F0-2", "F0-3", "F0-4", "F0-5", "F1-1", "F1-2", "F1-3", "F1-4")
NOTICE = "先过一道选择题，再做上机题：当场拿到数据，用自己的电脑和工具做完并录屏，限时 2 小时。可以用 AI，但结果要自己核对"
DATA_RULES = (
    "可以先做好、核对好再录；录像里要把本次数据从头做一遍，只交一段连续视频，1–10 分钟，不要剪辑",
    "建议用电脑录屏（720p，5 分钟以内通常不超过 95MB）；也可以用手机拍屏幕，但文件会大很多",
    "开头和结尾把挑战码打在记事本上，放在画面里停 2 秒",
    "工具不限，免费的就够用：Excel、WPS 表格、SQLite、Python 等；可以用 AI，运行和核对要自己完成",
    "只用题目给的数据；画面里不要出现密码、密钥、公司数据和真实的个人资料",
)
SHOPS = ["东门店", "西湖店", "南站店", "北园店", "中环店", "新港店", "云山店", "江湾店"]
AREAS = ["华东", "华南", "华北", "西南"]


def _task(title: str, stmt: Callable, rubric: list[str], expect: Callable, hint: str) -> LiveTask:
    """組一道上機題（評審表＝兩條通用＋三條本題）。"""
    return LiveTask("上机题：" + title, _no, stmt, SOFT_RUBRIC + rubric, lambda p: "参考：" + expect(p), hint,
                    soft=True, rules=DATA_RULES, limit_sec=SOFT_LIMIT_SEC)


def _csv(head: str, rows: list) -> str:
    """表頭＋逐行逗號分隔。"""
    return "\n".join([head, *(",".join(map(str, r)) for r in rows)])


def _pairs(d: dict, unit: str = "") -> str:
    return "、".join(f"{k} {v}{unit}" for k, v in d.items())


def _sum_by(rows, key: int, val: int) -> dict:
    """按第 key 列匯總第 val 列，按首次出現排序。"""
    out: dict = {}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + r[val]
    return out


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _chg(x: float) -> str:
    """變化幅度的文字：上升／下降 x%。"""
    return f"{'上升' if x >= 0 else '下降'} {abs(x) * 100:.1f}%"


# ---------------- F0-1 表格清洗 ----------------

def _dirty(p: dict) -> dict:
    """髒訂單表：10 張單，其中 1 張重複 3 次、1 張金額互相矛盾、1 張金額空白。"""
    r = _rng(p, "dirty")
    base = [(f"D{n}", r.randint(1, 28), r.choice(AREAS[:3]), r.randint(80, 990)) for n in r.sample(range(1000, 10000), 10)]
    day = [lambda d: f"2026-04-{d:02d}", lambda d: f"2026/4/{d}", lambda d: f"4月{d}日"]
    amt = [lambda a: f"{a}", lambda a: f"¥{a}", lambda a: f"{a}元"]

    def show(b, i):
        return (b[0], day[i % 3](b[1]), b[2] + ("区" if i % 2 else ""), amt[(i // 2) % 3](b[3]))
    rows = [show(b, r.randrange(12)) for b in base]
    i0 = r.randrange(3)
    rows += [show(base[0], i0), show(base[0], i0 + 1), show((*base[1][:3], base[1][3] + r.randint(5, 60)), r.randrange(12))]
    rows[2] = (*rows[2][:3], "")
    r.shuffle(rows)
    good = [base[0], *base[3:]]
    return {"rows": rows, "good": good, "bad": [base[1][0], base[2][0]], "total": sum(b[3] for b in good)}


def _match(p: dict) -> dict:
    """工時表和門店表匹配：編號丟了前導零或多了空格，另有一個不存在的編號。"""
    r = _rng(p, "match")
    ids = r.sample(range(1, 90), 4)
    shops = [(f"{i:03d}", n) for i, n in zip(ids, r.sample(SHOPS, 4))]
    ghost = r.choice([x for x in range(91, 99)])
    rows = [(c, r.randint(12, 60) / 2) for c, _ in shops for _ in range(2)] + [(f"{ghost:03d}", r.randint(12, 40) / 2)]
    r.shuffle(rows)
    show = [(c if i % 3 == 0 else str(int(c)) if i % 3 == 1 else f" {c}", f"{h:g}") for i, (c, h) in enumerate(rows)]
    by = {n: f"{sum(h for c, h in rows if c == k):g}" for k, n in shops}
    return {"shops": shops, "rows": show, "by": by, "ghost": f"{ghost:03d}", "lost": f"{sum(h for c, h in rows if c == f'{ghost:03d}'):g}",
            "total": f"{sum(h for _, h in rows):g}"}


def _stock(p: dict) -> dict:
    """兩倉庫存：品名寫法和單位不統一，一行負數。"""
    r = _rng(p, "stock")
    goods = r.sample([("A4纸", "a4 纸", 5), ("订书机", "订书机（大）", 12), ("中性笔", "中性 笔", 24), ("文件夹", "文件夹 ", 10)], 3)
    rows, by, neg = [], {}, None
    for i, (n, alt, box) in enumerate(goods):
        a, b, c = r.randint(3, 20), r.randint(11, 90), r.randint(2, 9)
        rows += [("甲仓", n, a, "箱"), ("乙仓", alt, b, "件"), ("乙仓", n, c, "箱")]
        by[n] = (a + c) * box + b
        if i == 0:
            neg = ("甲仓", n, -r.randint(2, 9), "件")
    rows.append(neg)
    r.shuffle(rows)
    return {"rows": rows, "by": by, "neg": neg, "alias": [f"「{a.strip()}」就是「{n}」" for n, a, _ in goods if a.strip() != n],
            "box": "，".join(f"{n}每箱 {b} 件" for n, _, b in goods)}


def _f01(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            return ("把下面的订单表清洗成可以汇总的表，再按地区求和。工具不限。\n"
                    "规则：「华东区」和「华东」是同一地区；单号、日期、地区、金额都相同的是重复，只留一条；同一单号但金额不同，或金额空白的，整张单标「待核对」，不计入合计，也不能当成 0。\n"
                    f"数据（年份都是 2026，金额单位是元）：\n{_csv('单号,日期,地区,金额', _dirty(p)['rows'])}\n"
                    "录像里要看到：① 原始数据另存一份不改；② 日期、地区、金额各统一成一种格式，金额能求和；③ 找出重复和待核对的单；④ 当场得出各地区合计；"
                    "⑤ 核对：原始行数＝保留的行＋去掉的重复行＋待核对的行。\n下方填写：有效单数、各地区合计、总合计、待核对的单号。")

        def expect(p):
            d = _dirty(p)
            return (f"原始 {len(d['rows'])} 行，去掉重复 2 行，待核对 {'、'.join(sorted(d['bad']))}（共 3 行），有效 {len(d['good'])} 单；"
                    f"{_pairs(_sum_by(d['good'], 2, 3), ' 元')}；总合计 {d['total']} 元")
        return _task("清洗一张订单表", stmt, ["有效单数、各地区合计和总合计都正确", "重复和待核对分开处理，空白没有当成 0，矛盾的金额没有自己选一个",
                                              "保留了原始数据，行数核对得上"], expect, "有效单数、各地区合计、总合计、待核对的单号")
    if k == 1:
        def stmt(p):
            d = _match(p)
            return ("把工时表按门店编号匹配到门店名称，算出每家店的总工时。\n"
                    f"门店表：\n{_csv('编号,门店', d['shops'])}\n工时表（从另一个系统导出，有的编号丢了前面的 0，有的前面多了空格）：\n{_csv('编号,工时', d['rows'])}\n"
                    "录像里要看到：① 直接匹配时有哪些行匹配不到；② 把编号统一成 3 位文本；③ 用查找函数、数据库连接或脚本重新匹配；④ 当场得出每家店的总工时；"
                    "⑤ 找出在门店表里不存在的编号，单独列出；⑥ 核对：各店合计＋匹配不到的工时＝原始总工时。\n下方填写：每家店的工时、匹配不到的编号和工时、原始总工时。")

        def expect(p):
            d = _match(p)
            return f"{_pairs(d['by'], ' 小时')}；匹配不到的是 {d['ghost']}，{d['lost']} 小时；原始总工时 {d['total']} 小时"
        return _task("匹配门店和工时", stmt, ["每家店的工时都正确，是当场匹配得出的", "编号的问题用统一的方法处理，不是逐行手改",
                                              "匹配不到的编号单独列出，没有删掉或硬配，总数核对得上"], expect, "每家店的工时、匹配不到的编号、原始总工时")

    def stmt(p):
        d = _stock(p)
        return (f"把两个仓库的库存合并，换算成「件」，算出每种商品的总数。\n换算：{d['box']}。" + (f"{'，'.join(d['alias'])}。" if d["alias"] else "") + "数量是负数的行标「待核对」，不计入合计。\n"
                f"数据：\n{_csv('仓库,商品,数量,单位', d['rows'])}\n"
                "录像里要看到：① 原始数据另存一份不改；② 品名统一成一种写法；③ 用公式或脚本换算单位，不是心算后填数；④ 用透视表、公式或脚本得出每种商品的总件数；"
                "⑤ 挑一种商品手算核对；⑥ 说明负数可能是什么原因、应该找谁核实。\n下方填写：每种商品的总件数、待核对的是哪一行、手算的是哪一种。")

    def expect(p):
        d = _stock(p)
        return f"{_pairs(d['by'], ' 件')}；待核对的是 {d['neg'][0]}{d['neg'][1]} {d['neg'][2]} 件这一行（可能是漏记入库、重复出库或录入错误，应找仓库核实）"
    return _task("合并两个仓库的库存", stmt, ["每种商品的总件数都正确", "单位用公式或脚本换算，品名处理方法统一", "负数单独标出并说明找谁核实，手算核对了一种"],
                 expect, "每种商品的总件数、待核对的行、手算的是哪一种")


# ---------------- F0-2 SQL 取數 ----------------

def _ins(table: str, cols: str, rows: list) -> str:
    """建表＋插入語句（SQLite 和 MySQL 都能用）。"""
    v = lambda x: "NULL" if x is None else f"'{x}'" if isinstance(x, str) else str(x)  # noqa: E731
    return f"CREATE TABLE {table} ({cols});\nINSERT INTO {table} VALUES\n" + ",\n".join("(" + ",".join(map(v, r)) + ")" for r in rows) + ";"


def _sql_month(p: dict) -> dict:
    """按城市匯總 4 月已付款訂單：含月底最後一天晚上、5 月 1 日零時、未付款和城市為空的單。"""
    r = _rng(p, "sqlmonth")
    ids = r.sample(range(100, 1000), 10)
    cities = r.sample(["上海", "广州", "北京", "成都"], 2)
    t = lambda m, d: f"2026-{m:02d}-{d:02d} {r.randint(9, 21):02d}:{r.randint(0, 59):02d}:00"  # noqa: E731
    fix = [(cities[0], "paid", f"2026-04-30 {r.randint(18, 23)}:{r.randint(10, 59)}:00"), (cities[1], "paid", "2026-05-01 00:00:00"),
           (None, "paid", t(4, 12)), (cities[0], "unpaid", t(4, 9)), (cities[1], "paid", t(3, 31)), (cities[1], "paid", "2026-04-01 00:00:00")]
    rest = [(r.choice([*cities, None]), r.choice(["paid", "paid", "unpaid"]), t(4, r.randint(2, 28))) for _ in range(4)]
    rows = [(i, c, s, r.randint(50, 900), w) for i, (c, s, w) in zip(ids, fix + rest)]
    r.shuffle(rows)
    by: dict = {}
    for _, c, s, a, w in rows:
        if s == "paid" and w.startswith("2026-04"):
            n, m = by.get(c or "未填写", (0, 0))
            by[c or "未填写"] = (n + 1, m + a)
    return {"sql": _ins("orders", "id INT, city VARCHAR(20), status VARCHAR(10), amount INT, created_at DATETIME", rows),
            "by": dict(sorted(by.items(), key=lambda x: (-x[1][1], x[0])))}


def _sql_join(p: dict) -> dict:
    """客戶、訂單、明細三表：運費按單只算一次，沒有下單的客戶顯示 0。"""
    r = _rng(p, "sqljoin")
    names = r.sample(["青禾", "白石", "远山", "晴川", "南枝", "北辰"], 4)
    cus = list(enumerate(names, 1))
    owner = r.sample([1, 2, 3, 4], 3)
    ids = r.sample(range(100, 1000), 5)
    orders = [(i, c, r.randint(5, 20)) for i, c in zip(ids, [*owner, owner[0], owner[1]])]
    items = [(o[0], r.randint(1, 4), r.randint(10, 90)) for j, o in enumerate(orders) for _ in range(3 if j == 0 else r.randint(1, 2))]
    by = {n: (sum(o[1] == c for o in orders), sum(q * u for i, q, u in items if any(o[0] == i and o[1] == c for o in orders)),
              sum(o[2] for o in orders if o[1] == c)) for c, n in cus}
    return {"sql": "\n".join([_ins("customers", "id INT, name VARCHAR(20)", cus), _ins("orders", "id INT, customer_id INT, freight INT", orders),
                              _ins("items", "order_id INT, qty INT, price INT", items)]), "by": by}


def _sql_last(p: dict) -> dict:
    """每位客戶最近一張已付款訂單，和上一張已付款訂單相比。"""
    r = _rng(p, "sqllast")
    cs = [f"C{i}" for i in r.sample(range(10, 100), 3)]
    rows, ids, want = [], iter(r.sample(range(100, 1000), 12)), {}
    for c in cs:
        days = sorted(r.sample(range(1, 28), 4))
        paid = [True, True, True, True]
        paid[r.choice([1, 3])] = False
        amts = r.sample(range(50, 900), 4)
        mine = [(next(ids), c, "paid" if f else "cancelled", a, f"2026-04-{d:02d} {r.randint(9, 21):02d}:00:00") for d, f, a in zip(days, paid, amts)]
        ok = [m for m in mine if m[2] == "paid"]
        want[c] = (ok[-1][0], ok[-1][3], ok[-1][3] - ok[-2][3])
        rows += mine
    r.shuffle(rows)
    return {"sql": _ins("orders", "id INT, customer VARCHAR(10), status VARCHAR(10), amount INT, created_at DATETIME", rows), "want": want}


SQL_HOW = "在自己的数据库里做，SQLite、MySQL、PostgreSQL 都可以（PostgreSQL 把 DATETIME 换成 TIMESTAMP）。先建表：\n"


def _f02(k: int) -> LiveTask:
    if k == 0:
        def expect(p):
            return "；".join(f"{c} {n} 单、{a} 元" for c, (n, a) in _sql_month(p)["by"].items()) + "。加入 5 月 1 日零点的单后，结果不变"
        return _task("按城市汇总一个月的订单", lambda p: (
            f"{SQL_HOW}{_sql_month(p)['sql']}\n"
            "写一条查询：2026 年 4 月已付款（paid）的订单，每个城市有几单、金额合计多少，按金额从高到低；城市为空的显示「未填写」。\n"
            "录像里要看到：① 建表；② 查询原文和运行结果；③ 说明怎样保证 4 月 30 日晚上的单算进去、5 月的单不算；④ 再插入一张 2026-05-01 00:00:00 已付款的单，重跑，结果应该不变；"
            "⑤ 换一种方法核对一个城市，例如把明细列出来加一遍。\n下方填写：每个城市的单数和金额。"), [
            "每个城市的单数和金额都正确，是当场查出来的", "月底和月初的边界处理正确，加入 5 月的单后结果不变", "城市为空的单单独显示，没有漏掉；用另一种方法核对过一个城市"],
            expect, "每个城市的单数和金额")
    if k == 1:
        def expect(p):
            return "；".join(f"{n}：{o} 单，商品 {g} 元，运费 {f} 元" for n, (o, g, f) in _sql_join(p)["by"].items()) + "。直接把三张表连起来求和，运费会被重复计算"
        return _task("连接三张表，不重复计算", lambda p: (
            f"{SQL_HOW}{_sql_join(p)['sql']}\n"
            "写一条查询，列出每位客户的：订单数、商品金额（qty×price）、运费合计。运费是每张订单收一次；没有下过单的客户也要列出，三项都显示 0。\n"
            "录像里要看到：① 建表；② 查询原文和运行结果；③ 故意把三张表直接连起来求运费合计，展示错在哪里；④ 核对：各客户运费合计＝orders 表的运费总和。\n"
            "下方填写：每位客户的三个数字，并说明你怎样避免重复计算。"), [
            "每位客户的订单数、商品金额和运费都正确", "讲清楚了为什么直接连接会重复计算，并当场展示", "没有下单的客户显示 0；运费和原表总和核对得上"],
            expect, "每位客户的三个数字，怎样避免重复计算")

    def expect(p):
        return "；".join(f"{c}：最近一单 {i}，{a} 元，比上一单{'多' if d > 0 else '少'} {abs(d)} 元" for c, (i, a, d) in sorted(_sql_last(p)["want"].items()))
    return _task("找出每位客户最近一单", lambda p: (
        f"{SQL_HOW}{_sql_last(p)['sql']}\n"
        "写一条查询：每位客户最近一张已付款（paid）订单的单号和金额，以及比他上一张已付款订单多或少多少元。已取消的单不算。\n"
        "录像里要看到：① 建表；② 查询原文和运行结果，建议用窗口函数；③ 逐段说明查询在做什么；④ 把一位客户的订单按时间列出来，人工核对；"
        "⑤ 说明先筛选再编号，和先编号再筛选，结果为什么可能不同。\n下方填写：每位客户的单号、金额和差额。"), [
        "每位客户的单号、金额和差额都正确", "能逐段说明查询，讲清楚了筛选和编号的先后", "人工核对了一位客户"], expect, "每位客户的单号、金额和差额")


# ---------------- F0-3 指標口徑 ----------------

def _visits(p: dict) -> dict:
    """訪問記錄：TEST 是員工測試帳號；有人來過多次、有人下單兩次。"""
    r = _rng(p, "visits")
    v = [f"V{i}" for i in r.sample(range(10, 100), 7)]
    rows = [(x, 0) for x in v] + [(v[0], 1), (v[0], 1), (v[1], 1), (v[2], 0), (v[3], 0)]
    if r.random() < .5:
        rows[6] = (v[6], 1)
    rows += [("TEST", 1), ("TEST", 1)]
    r.shuffle(rows)
    ok = [x for x in rows if x[0] != "TEST"]
    return {"rows": rows, "vis": len(ok), "people": len({x for x, _ in ok}), "o_vis": sum(y for _, y in ok), "o_people": len({x for x, y in ok if y})}


def _repeat(p: dict) -> dict:
    """訂單記錄（3、4 月）：兩種復購率口徑。"""
    r = _rng(p, "repeat")
    n = r.randint(7, 9)
    c = [f"K{i}" for i in r.sample(range(10, 100), n + 2)]
    apr, a, b = c[:n], set(c[:r.randint(2, 3)]), set(r.sample(c[:n], r.randint(4, 5)))
    rows = [(x, f"2026-04-{r.randint(1, 30):02d}") for x in [*apr, *a]] + [(x, f"2026-03-{r.randint(1, 31):02d}") for x in [*b, *c[n:]]]
    r.shuffle(rows)
    return {"rows": rows, "n": n, "a": len(a), "b": len(b)}


def _compare(p: dict) -> dict:
    """月中對比：本月只過了 d 天。"""
    r = _rng(p, "compare")
    d, last = r.randint(9, 16), r.randint(200, 400)
    now, yoy = last + r.choice([-1, 1]) * r.randint(12, 60), last - r.randint(20, 90)
    full = last * 30 // d + r.randint(10, 60)
    c0 = r.randint(20, 40) / 10
    c1 = round(c0 + r.choice([-1, 1]) * r.randint(3, 9) / 10, 1)
    goal = now + (30 - d) * r.randint(22, 40)
    return {"d": d, "now": now, "last": last, "full": full, "yoy": yoy, "c0": c0, "c1": c1, "goal": goal}


def _f03(k: int) -> LiveTask:
    if k == 0:
        def expect(p):
            d = _visits(p)
            return (f"排除 TEST 后，按访问算 {d['o_vis']}÷{d['vis']}＝{_pct(d['o_vis'] / d['vis'])}，按访客算 {d['o_people']}÷{d['people']}＝{_pct(d['o_people'] / d['people'])}；"
                    "定义写清分子、分母、时间、去重和排除条件即可，选哪一种要说得出理由")
        return _task("把转化率说清楚", lambda p: (
            "运营和产品两个部门报的「转化率」不一样。请用同一份数据算出两种口径，再写一条统一的定义。\n"
            f"4 月 1 日的访问记录（每行一次访问；下单 1＝这次访问下了单；TEST 是员工测试账号，要排除）：\n{_csv('访客,下单', _visits(p)['rows'])}\n"
            "录像里要看到：① 当场算出「按访问」的转化率：有下单的访问数÷访问数；② 当场算出「按访客」的转化率：下过单的访客数÷访客数，同一访客只算一次；③ 不排除 TEST 会差多少；"
            "④ 写出统一的指标定义：名称、公式、时间范围、去重方法、排除条件、数据来源；⑤ 说明你建议用哪一种、适合回答什么问题。\n下方填写：两种转化率的分子、分母和结果，以及你写的定义。"), [
            "两种转化率的分子、分母和结果都正确，已排除测试账号", "指标定义写全了公式、时间、去重、排除条件和来源", "说清楚了两种口径各适合回答什么问题"],
            expect, "两种转化率的分子、分母、结果，和统一的定义")
    if k == 1:
        def expect(p):
            d = _repeat(p)
            return (f"4 月客户 {d['n']} 人；口径甲 {d['a']}÷{d['n']}＝{_pct(d['a'] / d['n'])}，口径乙 {d['b']}÷{d['n']}＝{_pct(d['b'] / d['n'])}；"
                    "乙只看得到 3 月的记录，更早买过的老客户会被当成新客户")
        return _task("两种复购率", lambda p: (
            "同一份订单，用两种口径算 4 月的复购率。\n口径甲：4 月内下单 2 次或以上的客户÷4 月下过单的客户。\n口径乙：4 月下过单、而且 3 月也下过单的客户÷4 月下过单的客户。\n"
            f"订单记录（每行一张单）：\n{_csv('客户,日期', _repeat(p)['rows'])}\n"
            "录像里要看到：① 当场算出 4 月的客户数，同一客户只算一次；② 用公式、透视表、SQL 或脚本算出两种复购率；③ 各挑一位客户，指出他为什么算或不算；"
            "④ 说明口径乙受什么限制（只有 3 月和 4 月的记录）；⑤ 写出报表上应该附的一句口径说明。\n下方填写：两种复购率的分子、分母和结果，以及口径说明。"), [
            "两种复购率的分子、分母和结果都正确", "分别举例说明了哪位客户算、哪位不算", "说出了只有两个月记录的限制，并写了口径说明"],
            expect, "两种复购率的分子、分母、结果，和口径说明")

    def expect(p):
        d = _compare(p)
        return (f"环比 {_chg(d['now'] / d['last'] - 1)}，同比 {_chg(d['now'] / d['yoy'] - 1)}；转化率{'上升' if d['c1'] > d['c0'] else '下降'} {abs(d['c1'] - d['c0']):.1f} 个百分点，"
                f"相对{_chg(d['c1'] / d['c0'] - 1)}；剩下 {30 - d['d']} 天平均每天要 {(d['goal'] - d['now']) / (30 - d['d']):.1f} 万元；和上月全月比不公平，因为天数不同")

    def stmt(p):
        d = _compare(p)
        return (f"今天是 6 月 {d['d']} 日结束时，请写一段业绩对比。\n数据：\n{_lines([f'本月 1–{d["d"]} 日销售额 {d["now"]} 万元', f'上月 1–{d["d"]} 日 {d["last"]} 万元，上月全月 {d["full"]} 万元', f'去年 6 月 1–{d["d"]} 日 {d["yoy"]} 万元', f'转化率：上月同期 {d["c0"]:.1f}%，本月 {d["c1"]:.1f}%', f'本月目标 {d["goal"]} 万元，6 月有 30 天'])}\n"
                "录像里要看到：① 在表格里用公式算出环比（和上月同期比）和同比；② 转化率的变化分别用百分点和相对百分比表示；③ 要达到目标，剩下的日子平均每天要卖多少；"
                "④ 说明为什么不能拿本月累计和上月全月比；⑤ 写出 3 句以内的文字，每个数字都带上和什么比。\n下方填写：各项结果和你写的文字。")
    return _task("写一段公平的业绩对比", stmt, ["环比、同比、百分点、相对变化和每日所需都正确", "没有和上月全月比，讲清楚了原因", "文字里每个数字都说明了和什么比，百分点和百分比没有混用"],
                 expect, "各项结果和业绩文字")


# ---------------- F0-4 圖表與看板 ----------------

def _trend(p: dict) -> dict:
    r = _rng(p, "trend")
    v = r.sample(range(210, 420), 11)
    d = r.randint(6, 12)
    part = r.randint(8, 12) * d
    return {"v": v, "d": d, "part": part, "hi": v.index(max(v)) + 1, "lo": v.index(min(v)) + 1}


def _bars(p: dict) -> dict:
    r = _rng(p, "bars")
    start = r.randint(16, 18) * 10
    v = r.sample(range(start + 20, start + 90), 7)
    rows = [(n, x, x + r.choice([-1, 1]) * r.randint(5, 25)) for n, x in zip(r.sample(SHOPS, 7), v)]
    return {"rows": rows, "start": start, "real": max(v) / min(v), "seen": (max(v) - start) / (min(v) - start),
            "order": sorted(rows, key=lambda x: -x[1]), "miss": [n for n, x, t in rows if x < t]}


def _board(p: dict) -> dict:
    """看板數據：4 週 × 3 渠道（單數、銷售額、退款）。"""
    r = _rng(p, "board")
    ch = ["网店", "门店", "直播"]
    rows = []
    for w in range(1, 5):
        for c in ch:
            n = r.randint(20, 90)
            s = n * r.randint(40, 120)
            rows.append((f"第{w}周", c, n, s, s * r.randint(2, 12) // 100))
    pick = r.choice(ch)

    def card(rs):
        n, s, b = (sum(x[i] for x in rs) for i in (2, 3, 4))
        return f"单数 {n}，净销售额 {s - b} 元，客单价 {s / n:.1f} 元，退款率 {_pct(b / s)}"
    return {"rows": rows, "pick": pick, "all": card(rows), "one": card([x for x in rows if x[1] == pick])}


def _f04(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _trend(p)
            rows = [(f"{i}月", x) for i, x in enumerate(d["v"], 1)] + [("12月", d["part"])]
            return (f"用下面的数据做一张走势图，给老板看今年的销售情况。注意 12 月只有 1–{d['d']} 日的数据。\n{_csv('月份,销售额（万元）', rows)}\n"
                    "录像里要看到：① 当场从数据做出图，图表类型适合看走势；② 12 月没过完，要让人一眼看得出，或者不画并写明；③ 图上有单位、时间范围、数据来源，标题写出一个结论；"
                    "④ 标出最高和最低的完整月份；⑤ 对照源数据核对图上两个点；⑥ 把其中一个月的数字改掉，图跟着变，再改回来。\n下方填写：最高、最低的完整月份和数值、你的标题、12 月怎样处理。")

        def expect(p):
            d = _trend(p)
            return (f"完整月份最高是 {d['hi']} 月 {max(d['v'])} 万元，最低是 {d['lo']} 月 {min(d['v'])} 万元；12 月只有 {d['d']} 天，平均每天 {d['part'] / d['d']:g} 万元，"
                    "不能说成大跌；用折线图最合适")
        return _task("做一张走势图", stmt, ["图表类型合适，是当场由数据生成的，改数后图跟着变", "没过完的月份标明或不画，标题没有说成大跌", "最高、最低月份正确，单位、时间范围和来源齐全"],
                     expect, "最高、最低的完整月份、标题、12 月怎样处理")
    if k == 1:
        def stmt(p):
            d = _bars(p)
            return (f"比较 7 家门店的销售额。用同一份数据做两张柱形图或条形图，说明截断坐标轴会怎样误导人。\n{_csv('门店,销售额（万元）,目标（万元）', d['rows'])}\n"
                    f"录像里要看到：① 图甲：坐标轴从 0 开始，按销售额从高到低排；② 图乙：坐标轴从 {d['start']} 开始；③ 用公式算出销售额最高的是最低的几倍，以及在图乙里最长的柱子是最短的几倍；"
                    "④ 在图甲里标出没有达到目标的门店；⑤ 说明应该交哪一张、为什么；⑥ 对照源数据核对两家店。\n下方填写：两个倍数、门店从高到低的次序、没有达标的门店。")

        def expect(p):
            d = _bars(p)
            return (f"实际是 {d['real']:.2f} 倍，图乙看起来是 {d['seen']:.2f} 倍；次序 {'、'.join(x[0] for x in d['order'])}；"
                    f"没有达标：{'、'.join(d['miss']) or '没有，全部达标'}；应交图甲")
        return _task("看清截断坐标轴的误导", stmt, ["两个倍数、次序和没有达标的门店都正确", "两张图当场生成，图甲从 0 开始并已排序", "讲清楚了图乙为什么误导，并选择交图甲"],
                     expect, "两个倍数、门店次序、没有达标的门店")

    def stmt(p):
        d = _board(p)
        return (f"用下面的数据做一个能按渠道筛选的小看板，工具不限。\n{_csv('周,渠道,单数,销售额（元）,退款（元）', d['rows'])}\n"
                "口径：净销售额＝销售额－退款；客单价＝销售额÷单数；退款率＝退款÷销售额。\n"
                "看板最上面放 4 个数：单数、净销售额、客单价、退款率；下面放一张按周看净销售额的图。\n"
                f"录像里要看到：① 4 个数用公式或透视表算出，不是手填；② 先看全部渠道，再筛选「{d['pick']}」，4 个数和图一起变；③ 口径写在看板上；④ 用源数据核对筛选后的一个数；"
                "⑤ 说明为什么不能把各周的退款率直接平均。\n"
                f"下方填写：全部渠道的 4 个数，和「{d['pick']}」的 4 个数。")
    return _task("做一个能筛选的小看板", stmt, ["全部渠道和指定渠道的 4 个数都正确", "筛选后数字和图一起变，不是手填", "口径写在看板上，讲清楚了比率为什么不能直接平均，并核对过一个数"],
                 lambda p: f"全部渠道：{_board(p)['all']}。{_board(p)['pick']}：{_board(p)['one']}。各周销售额不同，比率要用合计的退款÷合计的销售额", "全部渠道和指定渠道各 4 个数")


# ---------------- F0-5 統計判讀 ----------------

def _wait(p: dict) -> dict:
    r = _rng(p, "wait")
    v = [r.randint(22, 38) for _ in range(13)] + [r.randint(110, 150), r.randint(160, 220)]
    r.shuffle(v)
    return {"v": v, "mean": statistics.mean(v), "med": statistics.median(v), "late": sum(x > 45 for x in v)}


def _z(na: int, xa: int, nb: int, xb: int) -> tuple[float, float, float]:
    """兩個比例之差（b−a）、合併標準誤的 z、差值的 95% 誤差範圍。"""
    a, b, m = xa / na, xb / nb, (xa + xb) / (na + nb)
    return b - a, (b - a) / (m * (1 - m) * (1 / na + 1 / nb)) ** .5, 1.96 * (a * (1 - a) / na + b * (1 - b) / nb) ** .5


def _ab(p: dict) -> dict:
    """A/B 測試：一半機會差異明顯，一半機會看不出差異（|z| 避開 1.5–2.5）。"""
    r = _rng(p, "ab")
    clear = r.random() < .5
    while True:
        na, nb = r.randint(1900, 2100), r.randint(1900, 2100)
        xa, xb = r.randint(90, 130), r.randint(95, 200)
        d, z, m = _z(na, xa, nb, xb)
        if (z > 2.5 and d > m) if clear else 0 < z < 1.5:
            return {"na": na, "xa": xa, "nb": nb, "xb": xb, "d": d, "z": z, "m": m, "clear": clear}


def _survey(p: dict) -> dict:
    """滿意度調查：甲、乙隨機抽樣；丙只問了會員。"""
    r = _rng(p, "survey")
    clear = r.random() < .5
    shops = r.sample(SHOPS, 3)
    while True:
        n1, n2 = (r.randint(350, 600), r.randint(350, 600)) if clear else (r.randint(40, 70), r.randint(40, 70))
        x1, x2 = round(n1 * r.uniform(.6, .72)), round(n2 * r.uniform(.73, .88))
        d, z, m = _z(n1, x1, n2, x2)
        if (z > 2.5 and d > m) if clear else .5 < z < 1.5:
            break
    n3 = r.randint(80, 150)
    one = lambda n, x: 1.96 * ((x / n) * (1 - x / n) / n) ** .5  # noqa: E731
    return {"shops": shops, "n": (n1, n2, n3), "x": (x1, x2, round(n3 * r.uniform(.92, .97))), "m1": one(n1, x1), "m2": one(n2, x2), "d": d, "m": m, "clear": clear}


def _f05(k: int) -> LiveTask:
    if k == 0:
        def expect(p):
            d = _wait(p)
            return (f"平均数 {d['mean']:.1f} 分钟，中位数 {d['med']:g} 分钟，超过 45 分钟的有 {d['late']} 单（{_pct(d['late'] / 15)}）；去掉两个最大值后平均数是 "
                    f"{statistics.mean(sorted(d['v'])[:-2]):.1f} 分钟；一般情况用中位数，两单超长的要单独说明，不能删掉不提")
        return _task("平均数还是中位数", lambda p: (
            "老板问：「我们送一单一般要多久？」请用 15 单的配送时间回答。两单特别久的已经核实是真的，不是录错。\n"
            f"配送时间（分钟）：{'、'.join(map(str, _wait(p)['v']))}\n"
            "录像里要看到：① 在表格或脚本里当场算出平均数、中位数、超过 45 分钟的单数和占比；② 做一张看得出分布的图；③ 去掉最大的两单再算一次平均数和中位数，比较哪个变得多；"
            "④ 说明回答老板时用哪个数、为什么，那两单怎样交代；⑤ 写出给老板的一句话。\n下方填写：平均数、中位数、超时单数和占比、给老板的一句话。"), [
            "平均数、中位数、超时单数和占比都正确", "当场比较了去掉两单前后的变化，讲清楚了平均数容易受极端值影响", "回答用词恰当，没有把两单真实的超时隐藏掉"],
            expect, "平均数、中位数、超时单数和占比、给老板的一句话")
    if k == 1:
        def stmt(p):
            d = _ab(p)
            return ("判断一次 A/B 测试能不能说明新版更好。用户随机分到两版，测试按计划做满 14 天。\n"
                    f"旧版：{d['na']} 人，{d['xa']} 人下单。新版：{d['nb']} 人，{d['xb']} 人下单。\n"
                    "录像里要看到：① 当场算出两版的转化率和相差几个百分点；② 用表格公式、脚本或统计工具算出差值的 95% 置信区间或 p 值，说明用的是什么方法；"
                    "③ 做一次模拟：两组都用旧版的转化率随机生成同样的人数，重复 100 次，数一数有几次会误判为「有差异」（以 p 小于 0.05 为准）；④ 根据结果说明能不能说新版更好；"
                    "⑤ 说明上线前还要看什么。\n下方填写：两版转化率、差值的范围或 p 值、100 次里误判几次、你的结论。")

        def expect(p):
            d = _ab(p)
            return (f"旧版 {d['xa'] / d['na'] * 100:.2f}%，新版 {d['xb'] / d['nb'] * 100:.2f}%，相差 {d['d'] * 100:.2f} 个百分点，95% 区间约 {(d['d'] - d['m']) * 100:.2f} 到 {(d['d'] + d['m']) * 100:.2f} 个百分点，"
                    f"z≈{d['z']:.2f}；" + ("区间不含 0，可以说新版转化率更高" if d["clear"] else "区间包含 0，数据不足以说新版更好，也不能说两版一样") + "；模拟误判次数应在 5 次左右，0–12 次都正常")
        return _task("判断一次 A/B 测试", stmt, ["两版转化率、差值和区间（或 p 值）都正确，说明了方法", "当场做了 100 次模拟并数出误判次数，知道约 5 次是正常的",
                                                  "结论和数据一致，没有把「看不出差异」说成「没有差异」，也提到了上线前还要看什么"], expect, "两版转化率、区间或 p 值、误判几次、结论")

    def stmt(p):
        d = _survey(p)
        a, b, c = d["shops"]
        return ("三家门店各做了满意度调查，老板想说「谁最好」。请判断数据支不支持。\n"
                f"{_csv('门店,受访人数,满意人数,怎样找人', [(a, d['n'][0], d['x'][0], '随机抽取当月顾客'), (b, d['n'][1], d['x'][1], '随机抽取当月顾客'), (c, d['n'][2], d['x'][2], '只问了老会员')])}\n"
                f"录像里要看到：① 当场算出三家的满意率；② 算出{a}和{b}的 95% 误差范围：1.96×√（比例×（1－比例）÷人数）；③ 判断{a}和{b}的差别，是不是可能只是抽样造成的，写出依据；"
                f"④ 做一次模拟：假设真实满意率是 70%，随机抽 30 人和抽 300 人各重复 20 次，比较结果的最高和最低；⑤ 说明{c}为什么不能直接和另外两家比。\n"
                "下方填写：三家满意率、两家的误差范围、你的判断、模拟结果。")

    def expect(p):
        d = _survey(p)
        a, b, c = d["shops"]
        r1, r2, r3 = (x / n for x, n in zip(d["x"], d["n"]))
        return (f"{a} {_pct(r1)}±{_pct(d['m1'])}，{b} {_pct(r2)}±{_pct(d['m2'])}，{c} {_pct(r3)}；{b}比{a}高 {d['d'] * 100:.1f} 个百分点，差值的 95% 误差范围约 ±{d['m'] * 100:.1f} 个百分点，"
                + (f"可以说{b}较高" if d["clear"] else "差别可能只是抽样造成的，不能下结论") + f"；{c}只问老会员，样本有偏差，不能比较；抽 300 人的结果应比抽 30 人集中得多")
    return _task("满意度调查能不能比", stmt, ["三家满意率和两家的误差范围都正确", "对两家差别的判断和计算一致，模拟是当场跑出来的", "说清楚了只问老会员会造成偏差，没有因为数字最高就说它最好"],
                 expect, "三家满意率、误差范围、判断、模拟结果")


# ---------------- F1-1 用 AI 分析並核對 ----------------

def _members(p: dict) -> dict:
    r = _rng(p, "members")
    lv = ["金卡", "银卡", "普通"]
    names = r.sample([a + b for a in "赵钱孙李周吴" for b in ("小明", "小雨", "大海", "晓云")], 10)
    rows = [(n, f"199 0000 {r.randint(1000, 9999)}", lv[i % 3], r.randint(60, 980), r.randint(1, 9)) for i, n in enumerate(names)]
    r.shuffle(rows)
    g = {k: [x for x in rows if x[2] == k] for k in lv}
    return {"rows": rows, "by": {k: (len(v), sum(x[3] for x in v), sum(x[3] for x in v) / sum(x[4] for x in v)) for k, v in g.items()}}


def _claims(p: dict) -> dict:
    """AI 寫的報告：5 句可核對的話裡 2 句錯；第 6 句是沒有依據的原因。"""
    r = _rng(p, "claims")
    names = ["东区", "南区", "西区", "北区", "中区"]
    while True:
        a = r.sample(range(120, 400), 5)
        b = [max(60, x + r.choice([-1, 1]) * r.randint(10, 70)) for x in a]
        up = [y - x for x, y in zip(a, b)]
        sa, sb = sum(a), sum(b)
        if len(set(up)) == 5 and len(set(b)) == 5 and max(up) > 0 and 0 < sum(u < 0 for u in up) < 5 and abs(sb / sa - 1) > .02 \
                and names[up.index(max(up))] != names[b.index(max(b))]:
            break
    big, top, down = names[up.index(max(up))], names[b.index(max(b))], sum(u < 0 for u in up)
    share = max(b) / sb
    right = [f"本月合计 {sb} 万元", f"本月合计比上月{_chg(sb / sa - 1)}", f"增加金额最多的是{big}，增加 {max(up)} 万元", f"本月最高的是{top}，占合计的 {_pct(share)}", f"有 {down} 个区比上月下降"]
    wrong = [f"本月合计 {sb + r.choice([-30, -20, 20, 30])} 万元", f"本月合计比上月{_chg(1 - sb / sa)}", f"增加金额最多的是{top}，增加 {max(up)} 万元",
             f"本月最高的是{top}，占合计的 {_pct(share + r.choice([-.06, .06]))}", f"有 {down + 1 if down < 4 else down - 1} 个区比上月下降"]
    bad = sorted(r.sample(range(5), 2))
    return {"rows": list(zip(names, a, b)), "says": [wrong[i] if i in bad else right[i] for i in range(5)] + [r.choice(["下降的区是因为对手降价", "下降的区是因为天气太热", "下降的区是因为店员流失"])],
            "fix": [(i + 1, right[i]) for i in bad]}


def _aisql(p: dict) -> dict:
    """AI 寫錯的 SQL：內連接明細後重複計算運費，並漏掉沒有明細的單。"""
    r = _rng(p, "aisql")
    cs = r.sample(["上海", "广州", "北京", "成都"], 2)
    orders = [(i, cs[j % 2], r.randint(5, 25)) for j, i in enumerate(r.sample(range(100, 1000), 6))]
    many, none = r.sample(range(6), 2)
    items = [(o[0], r.choice(["杯子", "毛巾", "雨伞", "台灯"])) for j, o in enumerate(orders) for _ in range(0 if j == none else 3 if j == many else 1)]
    good = {c: (sum(o[1] == c for o in orders), sum(o[2] for o in orders if o[1] == c)) for c in cs}
    f = {o[0]: o for o in orders}
    bad = {c: (sum(f[i][1] == c for i, _ in items), sum(f[i][2] for i, _ in items if f[i][1] == c)) for c in cs}
    return {"sql": _ins("orders", "id INT, city VARCHAR(20), freight INT", orders) + "\n" + _ins("items", "order_id INT, product VARCHAR(20)", items), "good": good, "bad": bad}


AI_SQL = "SELECT o.city, COUNT(*) AS orders, SUM(o.freight) AS freight\nFROM orders o JOIN items i ON i.order_id = o.id\nGROUP BY o.city;"


def _f11(k: int) -> LiveTask:
    if k == 0:
        return _task("先脱敏，再让 AI 分析", lambda p: (
            f"用 AI 分析会员消费，但不能把个人信息交给外部 AI。\n{_csv('姓名,电话,等级,消费额（元）,单数', _members(p)['rows'])}\n"
            "录像里要看到：① 先做出脱敏后的表，说明去掉了什么、为什么分析不需要它；② 当场把脱敏后的表交给 AI，要求按等级给出人数、消费额合计、平均每单金额（消费额合计÷单数合计），并写清这个口径；"
            "③ 另用透视表、公式或 SQL 自己算一遍；④ 逐个对照 AI 的数字，指出对错；⑤ 保存提示词和 AI 的原始回答。画面里可以出现题目给的虚构姓名，不要出现真实资料。\n"
            "下方填写：每个等级的人数、合计、平均每单金额，以及 AI 有没有算错。"), [
            "交给 AI 的内容里没有姓名和电话", "每个等级的三个数字都正确，平均每单用合计相除", "用独立的方法核对了 AI 的每个数字，并说明有没有错"],
            lambda p: "；".join(f"{k} {n} 人，合计 {s} 元，平均每单 {a:.1f} 元" for k, (n, s, a) in _members(p)["by"].items()) + "；姓名和电话都应去掉",
            "每个等级的三个数字、AI 有没有算错")
    if k == 1:
        return _task("核对 AI 写的报告", lambda p: (
            f"AI 根据下面的表写了一份报告，里面有错。请逐句核对，改好再交。\n{_csv('区域,上月（万元）,本月（万元）', _claims(p)['rows'])}\nAI 的报告：\n{_lines(_claims(p)['says'])}\n"
            "录像里要看到：① 在表格里用公式重算每一句涉及的数字；② 逐句标「正确」「错误」或「没有依据」；③ 错误的写出正确数字；④ 没有依据的，说明还需要什么数据才能判断；⑤ 给出改好的全文。\n"
            "下方填写：哪几句错、正确的是什么，哪一句没有依据。"), [
            "两句错误都找出来并改对，没有把正确的改错", "每一句都用公式重算过，不是只问 AI 对不对", "没有依据的原因没有保留，说明了还要什么数据"],
            lambda p: "；".join(f"第 {i} 句错，应为「{t}」" for i, t in _claims(p)["fix"]) + "；第 6 句没有依据；其余正确", "哪几句错、正确的是什么、哪一句没有依据")

    def expect(p):
        d = _aisql(p)
        f = lambda x: "；".join(f"{c} {n} 单、运费 {m} 元" for c, (n, m) in x.items())  # noqa: E731
        return f"AI 的查询得出：{f(d['bad'])}。正确结果：{f(d['good'])}。错在一张单有多行商品时重复计算，没有商品明细的单又被漏掉；只查 orders 表就够"
    return _task("改对 AI 写的查询", lambda p: (
        f"AI 写的查询能运行，但结果不对。任务：每个城市有几张订单、运费合计多少，所有订单都要算。\n{SQL_HOW}{_aisql(p)['sql']}\nAI 写的查询：\n{AI_SQL}\n"
        "录像里要看到：① 原样运行 AI 的查询，记下结果；② 用 orders 表的总单数和总运费对照，证明它错了；③ 找出错在哪几张单；④ 改好再运行，可以让 AI 帮忙，但要说明改了什么；"
        "⑤ 用另一种方法核对改好的结果。\n下方填写：AI 的结果、正确结果、错误的原因。"), [
        "AI 的结果和正确结果都写对了，是当场运行得出的", "指出了重复计算和漏单两个原因，并指到具体的单", "用总数或另一种方法核对了改好的结果"],
        expect, "AI 的结果、正确结果、错误的原因")


# ---------------- F1-2 變動歸因 ----------------
FACTORS = ("访客数", "转化率", "客单价")


def _split(p: dict) -> dict:
    """三個渠道兩個月：一個渠道因一個因素大跌，其餘小幅波動。"""
    r = _rng(p, "split")
    ch, bad, fac = ["搜索", "广告", "老客户"], r.randrange(3), r.randrange(3)
    rows = []
    for i, c in enumerate(ch):
        v, n, u = r.randint(40, 60) * 100, r.randint(40, 60), r.randint(80, 150)   # 訪客、每千人下單數、客單價
        m = [r.uniform(.98, 1.03) for _ in range(3)]
        if i == bad:
            m = [r.uniform(.99, 1.01) for _ in range(3)]
            m[fac] = r.uniform(.55, .68)
        v2, o1 = round(v * m[0]), round(v * n / 1000)
        o2, u2 = round(v2 * (o1 / v) * m[1]), round(u * m[2])
        rows.append((c, v, o1, o1 * u, v2, o2, o2 * u2))
    b = rows[bad]
    return {"rows": rows, "bad": ch[bad], "fac": FACTORS[fac], "diff": {x[0]: x[6] - x[3] for x in rows},
            "chg": (b[4] / b[1] - 1, (b[5] / b[4]) / (b[2] / b[1]) - 1, (b[6] / b[5]) / (b[3] / b[2]) - 1)}


def _mix(p: dict) -> dict:
    """結構變化：兩個渠道轉化率都上升，整體卻下降。"""
    r = _rng(p, "mix")
    a0, b0 = r.randint(55, 70) * 100, r.randint(30, 45) * 100
    a1, b1 = r.randint(30, 42) * 100, r.randint(80, 100) * 100
    ra, rb = r.randint(70, 90), r.randint(15, 25)                 # 每千人下單數
    sa, sb = ra + r.randint(3, 6), rb + r.randint(2, 4)
    x = [(a0, a0 * ra // 1000), (b0, b0 * rb // 1000), (a1, a1 * sa // 1000), (b1, b1 * sb // 1000)]
    t = lambda i, j: (x[i][1] + x[j][1]) / (x[i][0] + x[j][0])  # noqa: E731
    keep = (a0 * x[2][1] / a1 + b0 * x[3][1] / b1) / (a0 + b0)
    return {"x": x, "before": t(0, 1), "after": t(2, 3), "keep": keep}


def _gap(p: dict) -> dict:
    """訂單突降：一個平台有兩天數據沒收齊（記成 0），另一個平台從某天起真的下降。"""
    r = _rng(p, "gap")
    ps = r.sample(["小程序", "网站", "App"], 3)
    lost, fall = r.randint(2, 7), r.randint(5, 7)                  # 缺數從第 lost 天起兩天；下降從第 fall 天起
    real = [[r.randint(90, 110), r.randint(80, 100), r.randint(45, 60) if d >= fall else r.randint(88, 108)] for d in range(1, 11)]
    show = [[0 if d in (lost, lost + 1) else x[0], x[1], x[2]] for d, x in enumerate(real, 1)]
    pay = [sum(x) for x in real]
    miss = {d: real[d - 1][0] for d in (lost, lost + 1)}
    f = [x[2] for x in real]
    return {"ps": ps, "rows": [(f"{d}日", *s, t) for d, (s, t) in enumerate(zip(show, pay), 1)], "miss": miss, "fall": fall,
            "a": statistics.mean(f[:fall - 1]), "b": statistics.mean(f[fall - 1:])}


def _f12(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _split(p)
            head = "渠道,上月访客,上月订单,上月销售额,本月访客,本月订单,本月销售额"
            return (f"本月销售额下降了，请找出主要来自哪个渠道、哪个因素。\n{_csv(head, d['rows'])}\n（销售额单位是元；销售额＝访客数×转化率×客单价，转化率＝订单÷访客，客单价＝销售额÷订单）\n"
                    "录像里要看到：① 当场算出总销售额变了多少；② 算出每个渠道的变化金额，加起来等于总变化；③ 对下降最多的渠道，算出访客数、转化率、客单价各变了百分之几；"
                    "④ 指出主要因素；⑤ 说明数据只能告诉你降在哪里，真正的原因还要查什么，列出至少两项要查的记录。\n下方填写：总变化、各渠道的变化、主要渠道和因素、接下来查什么。")

        def expect(p):
            d = _split(p)
            return (f"总变化 {sum(d['diff'].values()):+d} 元；{'，'.join(f'{c} {x:+d} 元' for c, x in d['diff'].items())}；主要来自{d['bad']}的{d['fac']}"
                    f"（{'，'.join(f'{n}{_chg(x)}' for n, x in zip(FACTORS, d['chg']))}）")
        return _task("拆解销售额下降", stmt, ["总变化和各渠道的变化都正确，加起来对得上", "主要渠道和因素正确，三个因素都算过", "没有把猜测写成原因，列出了要查的具体记录"],
                     expect, "总变化、各渠道变化、主要渠道和因素、接下来查什么")
    if k == 1:
        def stmt(p):
            x = _mix(p)["x"]
            rows = [("老客户", *x[0], *x[2]), ("广告新客", *x[1], *x[3])]
            return (f"两类访客的转化率都上升了，整体转化率却下降。请解释为什么，并算给老板看。\n{_csv('类别,上月访客,上月订单,本月访客,本月订单', rows)}\n"
                    "录像里要看到：① 当场算出两类访客和整体在两个月的转化率；② 算出两类访客的占比怎样变；③ 假设访客占比和上月一样，只用本月的转化率，整体会是多少；"
                    "④ 做一张图或表，让人看得出是结构变化；⑤ 说明这算不算坏消息，还要看哪些数字。\n下方填写：两个月的整体转化率、按上月占比重算的结果、你的解释。")

        def expect(p):
            d = _mix(p)
            r = [o / v for v, o in d["x"]]
            return (f"老客户 {r[0] * 100:.2f}%→{r[2] * 100:.2f}%，广告新客 {r[1] * 100:.2f}%→{r[3] * 100:.2f}%；整体 {d['before'] * 100:.2f}%→{d['after'] * 100:.2f}%；"
                    f"按上月占比重算是 {d['keep'] * 100:.2f}%；原因是转化率低的广告新客占比变大；是不是坏消息要看总订单、广告费和利润")
        return _task("整体下降、各部分上升", stmt, ["各类和整体的转化率都正确", "按上月占比重算的结果正确，证明了是结构变化", "没有直接说业绩变差，说明了还要看订单总数、成本或利润"],
                     expect, "两个月的整体转化率、按上月占比重算的结果、解释")

    def stmt(p):
        d = _gap(p)
        return (f"报表显示最近订单少了。请分清哪些是数据没收齐，哪些是真的下降。\n{_csv('日期,' + ','.join(d['ps']) + ',支付系统总笔数', d['rows'])}\n（支付系统独立记录，每张订单对应一笔付款）\n"
                "录像里要看到：① 当场算出每天三个平台的合计，和支付系统对照；② 找出对不上的日期和平台，推算漏了多少单；③ 补上以后再看走势，做一张图；④ 找出真的下降的平台，从哪天开始，前后每天平均多少；"
                "⑤ 说明这两个问题各应该找谁、先查什么。\n下方填写：漏数的平台、日期和单数，真的下降的平台、开始日期和前后平均。")

    def expect(p):
        d = _gap(p)
        return (f"{d['ps'][0]}：{'、'.join(f'{k} 日漏 {v} 单' for k, v in d['miss'].items())}，是数据没收齐；{d['ps'][2]}从 {d['fall']} 日起真的下降，"
                f"之前平均每天 {d['a']:.1f} 单，之后 {d['b']:.1f} 单（{_chg(d['b'] / d['a'] - 1)}）；{d['ps'][1]}正常")
    return _task("分清漏数和真的下降", stmt, ["漏数的平台、日期和单数都正确，是和支付系统对照得出的", "真的下降的平台、开始日期和前后平均都正确", "先排除数据问题再说业务，两个问题分别写明找谁、查什么"],
                 expect, "漏数的平台、日期、单数，真的下降的平台、日期、前后平均")


# ---------------- F1-3 結論與建議 ----------------

def _promo(p: dict) -> dict:
    r = _rng(p, "promo")
    while True:
        days, cost, gain = r.randint(5, 10), r.randint(20, 40), r.randint(25, 45)
        price, off = cost + gain, r.randint(6, 12)
        base, sold, fee = r.randint(40, 80), r.randint(90, 190), r.randint(10, 60) * 100
        net = days * (sold * (gain - off) - base * gain) - fee
        if abs(net) > 1500:
            need = (days * base * gain + fee) / (days * (gain - off))
            return {"days": days, "cost": cost, "price": price, "sale": price - off, "base": base, "sold": sold, "fee": fee, "net": net, "need": int(need) + (need > int(need))}


def _tool(p: dict) -> dict:
    """買不買工具：全員使用和試用反映的實際使用率兩種情況。"""
    r = _rng(p, "tool")
    while True:
        n, save, pay = r.randint(10, 24), r.randint(3, 8), r.randint(40, 80)
        fee, once, use = r.randint(60, 200), r.randint(6, 20) * 1000, r.choice([40, 50, 60])
        if save * pay * use % 100:   # 只用算得出整數元的組合
            continue
        full, real = n * (save * pay - fee), n * save * pay * use // 100 - n * fee
        if full > 800 and real > 300 and once / real < 40:
            up = lambda x: -(-once // x)  # noqa: E731
            return {"n": n, "save": save, "pay": pay, "fee": fee, "once": once, "use": use, "full": full, "real": real, "m1": up(full), "m2": up(real)}


def _site(p: dict) -> dict:
    """三個選址：正常情況和客流少兩成時的每月利潤，兩種情況的最佳選擇不同。"""
    r = _rng(p, "site")
    while True:
        rows = [(n, r.randint(8, 60) * 1000, r.randint(30, 120) * 50, r.randint(30, 60)) for n in ("甲址", "乙址", "丙址")]
        a = [v * u * 60 // 100 - rent for _, rent, v, u in rows]
        b = [v * 80 // 100 * u * 60 // 100 - rent for _, rent, v, u in rows]
        i, j = a.index(max(a)), b.index(max(b))
        sa, sb = sorted(a), sorted(b)
        if i != j and sb[2] > 2000 and sa[2] - sa[1] > 500 and sb[2] - sb[1] > 500 and sa[0] > 0:
            return {"rows": rows, "a": a, "b": b, "i": rows[i][0], "j": rows[j][0]}


REPORT = ("当场写成一页报告：第一句是结论，接着是依据；建议写明做什么、谁负责、何时完成、看哪个指标；最后写明数据的不足")
R_REPORT = "报告先说结论；建议写明了负责人、期限和指标"


def _f13(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _promo(p)
            return (f"一次促销刚结束，老板问：「赚了还是亏了？下个月要不要再做？」\n数据：促销 {d['days']} 天；平时售价 {d['price']} 元，促销价 {d['sale']} 元，每件成本 {d['cost']} 元；"
                    f"平时每天卖 {d['base']} 件，促销期间每天卖 {d['sold']} 件；另付广告费 {d['fee']} 元。\n"
                    "录像里要看到：① 在表格里用公式算出：和不做促销相比，多赚或少赚多少（要扣掉本来就会有的利润和广告费）；② 算出促销期间每天至少卖多少件才不亏；"
                    f"③ {REPORT}；④ 对着报告用 1 分钟讲给老板听，先说结论。\n"
                    "下方填写：多赚或少赚多少、每天至少卖几件、要不要再做。")

        def expect(p):
            d = _promo(p)
            return (f"和不做促销相比{'多赚' if d['net'] > 0 else '少赚'} {abs(d['net'])} 元；每天至少卖 {d['need']} 件才不亏；不足之处包括：促销后销量可能回落（提前购买）、"
                    "没有算带来的新客户和其他商品")
        return _task("促销赚了还是亏了", stmt, ["多赚或少赚的金额正确，扣掉了平时的利润和广告费", f"每天至少卖几件算对；{R_REPORT}", "口头汇报先说结论，并主动说明促销后销量等没有算进去的因素"],
                     expect, "多赚或少赚多少、每天至少卖几件、要不要再做")
    if k == 1:
        def stmt(p):
            d = _tool(p)
            return (f"公司在考虑给 {d['n']} 个人买一个 AI 工具，请给出建议。\n数据：每人每月收费 {d['fee']} 元；一次性培训和设置费 {d['once']} 元；供应商说每人每月能省 {d['save']} 小时；"
                    f"每小时人工成本 {d['pay']} 元；试用一个月后，实际省下的时间只有供应商说的 {d['use']}%。\n"
                    "录像里要看到：① 在表格里用公式算出两种情况每月净省多少：按供应商的说法、按试用的结果；② 各要几个月（向上取整）才能收回一次性费用；③ 改动一个假设，看结果怎样变；"
                    f"④ {REPORT}；⑤ 用 1 分钟讲给负责人听，先说结论，并说明「省下的时间」不等于「省下的钱」。\n下方填写：两种情况每月净省、收回月数、你的建议。")

        def expect(p):
            d = _tool(p)
            return (f"按供应商的说法每月净省 {d['full']} 元，{d['m1']} 个月收回；按试用结果每月净省 {d['real']} 元，{d['m2']} 个月收回；建议应以试用结果为准，"
                    "省下的时间要真的用在别的工作上才算收益，可以先小范围买")
        return _task("要不要买这个工具", stmt, ["两种情况的每月净省和收回月数都正确", f"建议以试用结果为依据；{R_REPORT}", "说明了省时间不等于省钱，当场改过一个假设"],
                     expect, "两种情况每月净省、收回月数、建议")

    def stmt(p):
        d = _site(p)
        return (f"要开一家新店，有三个地址可选，请给出建议。\n{_csv('地址,月租（元）,预计每月客人,平均每人消费（元）', d['rows'])}\n毛利率都是 60%，其他费用相同，先不计。每月利润＝客人×人均消费×60%－月租。\n"
                "录像里要看到：① 在表格里用公式算出三个地址的每月利润；② 假设客人都少两成，重算一次；③ 比较两种情况下哪个最好；"
                f"④ {REPORT}；⑤ 用 1 分钟讲给老板听：先说选哪个，再说什么情况下会改变主意。\n下方填写：三个地址在两种情况下的利润、你的选择和理由。")

    def expect(p):
        d = _site(p)
        f = lambda v: "、".join(f"{x[0]} {y} 元" for x, y in zip(d["rows"], v))  # noqa: E731
        return (f"预计情况：{f(d['a'])}，最好是{d['i']}；客人少两成：{f(d['b'])}，最好是{d['j']}；选哪个都可以，但理由要和数字一致，并说明客人数只是预计，应先实地数人流")
    return _task("选哪个店址", stmt, ["三个地址两种情况的利润都正确", f"看出两种情况下最好的地址不同；{R_REPORT}", "选择的理由和数字一致，说明了客人数只是预计、怎样核实"],
                 expect, "两种情况下的利润、选择和理由")


# ---------------- F1-4 分析流程自動化 ----------------

def _daily(p: dict) -> dict:
    r = _rng(p, "daily")
    shops = r.sample(SHOPS, 3)
    days = sorted(r.sample(range(1, 29), 3))
    f = {f"2026-04-{d:02d}.csv": [(s, r.randint(5, 40), r.randint(200, 1900)) for s in shops] for d in days}
    flat = [x for v in f.values() for x in v]
    return {"files": f, "gone": r.choice(list(f)), "n": _sum_by(flat, 0, 1), "by": _sum_by(flat, 0, 2), "total": sum(x[2] for x in flat)}


def _schema(p: dict) -> dict:
    r = _rng(p, "schema")
    mk = lambda: [(f"S{i}", r.choice(AREAS[:2]), r.randint(50, 900)) for i in r.sample(range(100, 1000), 4)]  # noqa: E731
    a, b, c = mk(), mk(), mk()
    k = r.randrange(4)
    c[k] = (*c[k][:2], r.choice(["待定", "abc", "-"]))
    good = [x for x in c if not isinstance(x[2], str)]
    return {"a": a, "b": b, "c": c, "ta": sum(x[2] for x in a), "tc": sum(x[2] for x in good), "row": c[k][0], "new": r.choice(["交易金额", "实收", "订单金额"])}


def _upsert(p: dict) -> dict:
    r = _rng(p, "upsert")
    ids = [f"T{i}" for i in r.sample(range(100, 1000), 7)]
    a = [(i, r.randint(50, 900)) for i in ids[:5]]
    same, chg = r.sample(a, 2)
    b = [same, (chg[0], chg[1] + r.randint(10, 90)), *((i, r.randint(50, 900)) for i in ids[5:])]
    r.shuffle(b)
    end = {**dict(a), **dict(b)}
    return {"a": a, "b": b, "t1": sum(x for _, x in a), "n2": len(end), "t2": sum(end.values()), "chg": chg[0], "dup": sum(x for _, x in a + b + b)}


AUTO = "语言不限，可以让 AI 写脚本，但要说得出每一段在做什么。"


def _f14(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _daily(p)
            return (f"写一个脚本，把每天的销售文件合并成汇总表。{AUTO}\n先按下面的文件名和内容建 3 个文件：\n"
                    + "\n".join(f"【{n}】\n{_csv('门店,单数,销售额', v)}" for n, v in d["files"].items())
                    + "\n录像里要看到：① 运行脚本，生成每家店的单数和销售额合计；② 不改任何东西再运行一次，结果一样，没有翻倍；"
                    f"③ 把 {d['gone']} 移走再运行，脚本要停下并说明缺哪个文件，不能悄悄给出不完整的汇总；④ 放回文件再运行，恢复正常；⑤ 打开汇总表，手算核对一家店；⑥ 给别人看的 3 行使用说明。\n"
                    "下方填写：每家店的单数和销售额、总销售额、缺文件时的提示。")

        def expect(p):
            d = _daily(p)
            return "；".join(f"{s} {d['n'][s]} 单、{d['by'][s]} 元" for s in d["by"]) + f"；总销售额 {d['total']} 元；缺 {d['gone']} 时应停下并写出文件名"
        return _task("自动合并每日文件", stmt, ["每家店的结果和总数都正确，是脚本当场生成的", "重跑一次结果不变；缺文件时停下并说明缺哪个", "手算核对了一家店，使用说明让别人能照着运行"],
                     expect, "每家店的结果、总销售额、缺文件时的提示")
    if k == 1:
        def stmt(p):
            d = _schema(p)
            h = "单号,地区,金额"
            return (f"写一个会检查数据的汇总脚本。{AUTO}\n先建 3 个文件：\n【a.csv】\n{_csv(h, d['a'])}\n【b.csv】（来源系统改了列名）\n{_csv(h.replace('金额', d['new']), d['b'])}\n【c.csv】\n{_csv(h, d['c'])}\n"
                    "脚本要求：列名不是「单号、地区、金额」就停下并说明哪一列不对；金额不是数字的行不计入合计，但要列出单号；每次运行都往日志文件追加一行：时间、文件名、结果。\n"
                    "录像里要看到：① 依次对三个文件运行；② 三次的输出；③ 打开日志，看到三行记录；④ 说明列名变了为什么不能让脚本自己猜；⑤ 指出脚本里做检查的是哪几行。\n"
                    "下方填写：a.csv 和 c.csv 的合计、c.csv 里有问题的单号、b.csv 的提示。")

        def expect(p):
            d = _schema(p)
            return f"a.csv 合计 {d['ta']} 元；b.csv 应停下，提示缺少「金额」、多了「{d['new']}」；c.csv 合计 {d['tc']} 元，有问题的是 {d['row']}"
        return _task("会检查数据的脚本", stmt, ["两个合计和有问题的单号都正确", "列名不对时停下并说明，没有把它当成 0 或自己猜", "日志有三行记录，能指出做检查的代码"],
                     expect, "两个合计、有问题的单号、b.csv 的提示")

    def stmt(p):
        d = _upsert(p)
        return (f"写一个脚本，把订单文件导入数据库（SQLite 就可以），重复运行不能重复入库。{AUTO}\n先建两个文件：\n【batch1.csv】\n{_csv('单号,金额', d['a'])}\n【batch2.csv】\n{_csv('单号,金额', d['b'])}\n"
                "规则：同一单号只能有一行；后导入的文件里金额有变化，就更新成新的金额。\n"
                "录像里要看到：① 导入 batch1，查出行数和合计；② 导入 batch2，再查；③ 把 batch2 再导入一次，行数和合计不变；④ 指出靠什么保证不重复（例如主键或唯一约束）；"
                "⑤ 查出被更新的那张单，对照两个文件；⑥ 说明导入到一半出错怎么办。\n下方填写：三次导入后各有几行、合计多少，哪张单被更新。")

    def expect(p):
        d = _upsert(p)
        return (f"batch1 后 5 行、{d['t1']} 元；batch2 后 {d['n2']} 行、{d['t2']} 元；再导入一次不变；被更新的是 {d['chg']}；如果没有去重，会变成 {d['dup']} 元；"
                "出错时应整批回滚（事务），再重跑")
    return _task("重复运行不会重复入库", stmt, ["三次导入后的行数和合计都正确", "靠主键、唯一约束或同等方法保证不重复，能指出是哪一行代码", "查到了被更新的单，说明了中途出错时整批撤回再重跑"],
                 expect, "三次导入后的行数和合计、哪张单被更新")


_MAKE: dict[str, Callable[[int], LiveTask]] = dict(zip(SKILLS, (_f01, _f02, _f03, _f04, _f05, _f11, _f12, _f13, _f14)))
DATA: dict[str, LiveTask] = {f"{s.lower().replace('-', '')}_{k + 1}": f(k) for s, f in _MAKE.items() for k in range(3)}


def keys_of(skill: str) -> list[str]:
    """該技能的 3 個上機題鍵。"""
    return [k for k in DATA if k.startswith(skill.lower().replace("-", "") + "_")]


def seed(conn: Connection) -> dict[str, list[int]]:
    """冪等建題並把待審的直接上架（後台下架過的不動）；返回 {技能: 題目 id}。"""
    from . import qbank
    from .models import Question

    out = {s: live_task.seed_questions(conn, s, ACTOR, keys_of(s), "FLIVE") for s in SKILLS}
    for qid in (i for v in out.values() for i in v):
        if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
            qbank.review(conn, qid, "approve", ACTOR, "前期免审")
    return out


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
