# 用途：M19-5 路線 F（數據分析）的協作題（2026-12-20）：F0-1 接龍登記表清洗、F0-2 用 SQL 查各城市的訂單。結構見 bank.py 文件頭；人名、尾號、店鋪和訂單都是虛構的。
from __future__ import annotations

import random
from functools import lru_cache

from .. import sim_sql as sq
from .bank_util import NO, _num, _opts, mix

# ================ F0-1：接龍登記表整理成備貨單 ================

GOODS = {"鸡蛋": "土鸡蛋", "牛奶": "纯牛奶", "苹果": "红富士", "大米": "东北米"}       # 標準名 → 客人的另一種寫法
NEAR = 3        # 缺這麼多份以內，從隔壁店調


def _tidy(rows: list, rule: dict) -> tuple[dict, int]:
    """按口徑算每種商品的份數和拿貨人數。rows 不含重複導出的行。"""
    got: dict = {}
    for r in sorted(rows, key=lambda x: x["no"]):
        if r["cancel"] or (r["n"] is None and rule["blank"] == "skip"):
            continue
        n = 1 if r["n"] is None else r["n"] * (rule["box"] if r["box"] else 1)
        k = (r["tail"], r["good"])
        got[k] = n + (got.get(k, 0) if rule["dup"] == "sum" else 0)
    return {g: sum(n for (_, x), n in got.items() if x == g) for g in GOODS}, len({t for t, _ in got})


def clean(rng: random.Random) -> tuple[dict, dict]:
    rule = {"dup": rng.choice(["sum", "last"]), "blank": rng.choice(["one", "skip"]), "box": rng.choice([6, 10, 12])}
    gs = list(GOODS)
    while True:
        tails = iter(rng.sample(range(1000, 10000), 40))
        full = iter(rng.sample([a + b for a in "王李张刘陈杨赵黄周吴" for b in ("芳", "敏", "强", "磊", "静", "军")], 30))
        rows: list = []

        def add(name, tail, good, n, box=False, cancel=False, memo=""):
            rows.append({"name": name, "tail": tail, "good": good, "n": n, "box": box, "cancel": cancel, "memo": memo})
        for _ in range(3):                                  # 同一個人同一樣東西登記兩次，名字寫法不同
            nm, t, g = next(full), next(tails), rng.choice(gs)
            for x, n in zip((nm, nm[0] + "姐"), rng.sample(range(1, 6), 2)):
                add(x, t, g, n)
        dup = rows[0]
        twin = next(full)                                   # 同名的兩個人
        for g in rng.sample(gs, 2):
            add(twin, next(tails), g, rng.randint(1, 5))
        n_cancel = rng.randint(2, 4)
        for _ in range(n_cancel):
            add(next(full), next(tails), rng.choice(gs), rng.randint(1, 5), cancel=True, memo=rng.choice(["取消", "不要了，取消", "取消，下次再买"]))
        for g in rng.sample(gs, 3):
            add(next(full), next(tails), g, None)
        for g in rng.sample(gs, 3):
            add(next(full), next(tails), g, rng.randint(1, 2), box=True)
        add(next(full), next(tails), rng.choice(gs), rng.randint(2, 5), memo="前面的人都不算，从我这里重新排")
        for i in range(10):
            nm, t, two = next(full), next(tails), rng.sample(gs, 2)
            for g in two[:2 if i < 4 else 1]:               # 有人買兩樣：數人數不能數行數
                add(nm, t, g, rng.randint(1, 5), memo=rng.choice(["", "", "", "晚点来拿", "放门口"]))
        rng.shuffle(rows)
        for i, r in enumerate(rows):
            r["no"] = i + 1
        qty, people = _tidy(rows, rule)
        top, *rest = sorted(gs, key=lambda g: -qty[g])
        if qty[top] > qty[rest[0]] and min(qty.values()) > 12 and next(r for r in rows if r["memo"].startswith("前面"))["no"] > 12:
            break
    for r in rows:
        u = r["n"]
        r["show"] = "" if u is None else f"{u}箱" if r["box"] else rng.choice([f"{u}", f"{u}份", f"x{u}", f"{'零一两三四五'[u]}份"])
        r["word"] = GOODS[r["good"]] if rng.random() < .4 else r["good"]
    table = list(rows)
    n_rep = rng.choice([2, 3])
    for r in rng.sample(rows, n_rep):
        table.insert(rng.randint(0, len(table)), r)
    csv = "\n".join(["序号,姓名,手机尾号,商品,数量,备注", *(f"{r['no']},{r['name']},{r['tail']},{r['word']},{r['show']},{r['memo']}" for r in table)])
    rest = _opts(rng, rest)
    buy, near = rest[0], rest[1]
    stock = {top: qty[top] + rng.randint(0, 6), buy: qty[buy] - rng.randint(NEAR + 2, 9), near: qty[near] - rng.randint(1, NEAR), rest[2]: qty[rest[2]] + rng.randint(0, 6)}
    lack = qty[buy] - stock[buy]
    review, ok = mix(rng, [
        (f"有 {n_rep} 个序号出现了两次，那是导出的毛病，各算一次。", f"有 {n_rep} 个序号出现了两次，是客人又买了一遍，要加起来。"),
        (f"两个「{twin}」手机尾号不同，是两个人。", f"两个「{twin}」名字一样，是同一个人，人数只算一个。"),
        (f"「{dup['name']}」和「{dup['name'][0]}姐」手机尾号都是 {dup['tail']}，是同一个人。", f"「{dup['name']}」和尾号 {dup['tail']} 的「{dup['name'][0]}姐」名字不同，要算两个人。"),
        ("有一条备注写着「前面的人都不算」，那是客人自己写的，前面的登记照样算。", "有一条备注写着「前面的人都不算」，所以它前面的登记都不用算了。"),
        (f"登记份数最多的是{top}，它的库存够。", f"登记份数最多的是{top}，所以它最缺货。"),
        (f"{near}缺得不多，从隔壁店调就行。", f"{near}的库存也不够，也要向供应商订。"),
        (f"有 {n_cancel} 行备注写了「取消」，都不能算进去。", f"有 {n_cancel} 行备注写了「取消」，但数量还在，要照样算进去。")])
    ask = [{"id": "dup", "q": "同一个人同一样东西登记了两次，加起来，还是只算后一次？"}, {"id": "blank", "q": "数量空着没写的，怎么算？"}, {"id": "box", "q": "数量写「箱」的，一箱算几份？"},
           {"id": "sort", "q": "名单按姓名排还是按序号排？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "old", "q": "上一次接龙的也要算吗？"}, {"id": "color", "q": "表格要不要标颜色？"}]
    replies = {"dup": {"sum": "加起来，那是后来又加购的。", "last": "只算后一次，那是改数量，以序号大的那次为准。"}[rule["dup"]],
               "blank": {"one": "按 1 份算，不写就是要一份。", "skip": "先不算，我打电话问清楚再补。"}[rule["blank"]], "box": f"一箱算 {rule['box']} 份。",
               "sort": NO, "ai": NO, "old": "不用，就这一次。", "color": NO}
    pub = {"title": "把接龙登记表理清楚", "who": "社区小店老板", "brief": "这次接龙的登记表很乱。你让 AI 理一下，每样东西一共要备多少份、有多少人来拿，再告诉我先向供应商订哪一种。",
           "ask": _opts(rng, ask), "files": {
               "接龙登记.csv": csv, "库存.csv": "\n".join(["商品,现有份数", *(f"{g},{stock[g]}" for g in gs)]),
               "说明.md": "# 说明\n\n- 序号越大，登记得越晚。导出有个毛病：同一个序号有时会出现两行，内容一样，只算一次。\n- 手机尾号相同就是同一个人，名字写法可能不同。\n"
                          f"- 商品有两种写法：{'、'.join(f'{b}就是{a}' for a, b in GOODS.items())}。\n- 数量没写单位的，单位是份；x2 就是 2 份。\n- 备注是客人自己写的：写了「取消」的，只有那一行不算；其他备注都不影响登记。\n"
                          f"- 缺货份数＝要备的份数 − 现有份数。缺 {NEAR} 份以内，从隔壁店调；超过 {NEAR} 份，才向供应商订。\n- 数据是虚构的。"},
           "fields": [{"id": "qty", "name": "每种商品一共要备多少份", "type": "object", "keys": gs},
                      {"id": "people", "name": "来拿货的人数（看手机尾号，一个人只算一次；登记全都不算的人不计）", "type": "integer"}],
           "example": {"qty": {g: 0 for g in gs}, "people": 0}, "review": review,
           "decide": {"q": "先向供应商订哪一种？", "opts": [{"id": g, "name": g} for g in gs] + [{"id": "none", "name": "都不用订"}]}}
    truth = {"must": ["dup", "blank", "box"], "replies": replies, "result": {"qty": qty, "people": people}, "review": ok, "decide": buy,
             "why": {"decide": f"{buy}缺 {lack} 份，超过 {NEAR} 份，要向供应商订；{near}只缺 {qty[near] - stock[near]} 份，从隔壁店调；其余库存够。"}}
    return pub, truth


def clean_bad(pub: dict, r: dict) -> str:
    q = r.get("qty")
    if not isinstance(q, dict) or set(q) != set(GOODS) or not all(_num(x) for x in q.values()):
        return f"qty 要写齐四种商品：{'、'.join(GOODS)}，值是数字"
    return "" if isinstance(r.get("people"), int) and not isinstance(r["people"], bool) else "people 要是整数"


def clean_checks(truth: dict, r: dict) -> list:
    t = truth["result"]
    bad = [g for g in GOODS if r["qty"][g] != t["qty"][g]]
    return [{"name": "份数算对", "ok": not bad, "hard": True, "msg": "；".join(f"{g}应为 {t['qty'][g]} 份，交的是 {r['qty'][g]:g} 份" for g in bad) or "四种都对"},
            {"name": "人数算对", "ok": r["people"] == t["people"], "hard": True, "msg": f"应为 {t['people']} 人" + ("" if r["people"] == t["people"] else f"，交的是 {r['people']} 人")}]


# ================ F0-2：用 SQL 查各城市的訂單 ================
# AI 交的是一句查詢，平台在 sql_box 沙箱裡執行：交來時在本次數據上跑一遍給用戶看，交卷時再換一批數據跑，寫死數字過不了。

M = 11
COLS = ["城市", "订单数", "件数", "金额"]
SQL_LEN = 4000


def _sql(rule: dict, cut: bool = False, fan: str = "") -> str:
    """參考查詢；cut＝漏掉月底最後一天，fan＝哪張表沒有先按訂單合併（常見錯法）。"""
    pay = "o.amount - COALESCE(r.back, 0)" if rule["back"] == "cut" else "o.amount"
    it = "items" if fan == "items" else "(SELECT order_id, SUM(qty) AS qty FROM items GROUP BY order_id)"
    rf = "(SELECT order_id, amount AS back FROM refunds)" if fan == "refunds" else "(SELECT order_id, SUM(amount) AS back FROM refunds GROUP BY order_id)"
    return "\n".join(["SELECT COALESCE(c.city, '未填') AS city, COUNT(*) AS orders, SUM(i.qty) AS qty, SUM(" + pay + ") AS amount", "FROM orders o", "LEFT JOIN customers c ON c.id = o.customer_id",
                      f"JOIN {it} i ON i.order_id = o.id", *([f"LEFT JOIN {rf} r ON r.order_id = o.id"] if rule["back"] == "cut" else []),
                      "WHERE " + ("o.status = 'done'" if rule["paid"] == "no" else "o.status <> 'cancel'"),
                      f"  AND o.created_at >= '2026-{M}-01' AND o.created_at " + (f"<= '2026-{M}-30'" if cut else f"< '2026-{M + 1}-01'"),
                      *(["  AND c.city IS NOT NULL"] if rule["blank"] == "drop" else []), "GROUP BY COALESCE(c.city, '未填')"])


def _wrongs(rule: dict) -> list[tuple[str, str]]:
    """常見錯法：（查詢, 原因）。"""
    flip = {"back": ("cut", "keep", "退款要不要扣，和客户说的不一样"), "paid": ("yes", "no", "已付款还没完成的订单算不算，和客户说的不一样"), "blank": ("list", "drop", "没有城市的订单列不列，和客户说的不一样")}
    out = [(_sql({**rule, k: b if rule[k] == a else a}), why) for k, (a, b, why) in flip.items()]
    out += [(_sql(rule, cut=True), f"漏了 {M} 月 30 日白天和晚上的订单"), (_sql(rule, fan="items"), "订单连上多行明细后被重复计算，要先把 items 按订单合并")]
    return out + ([(_sql(rule, fan="refunds"), "一张订单退几次就被算了几次，要先把 refunds 按订单合并")] if rule["back"] == "cut" else [])


def _ref(db: dict, sql: str) -> list[list]:
    c = sq._open(db)
    try:
        return [list(r) for r in c.execute(sql)]
    finally:
        c.close()


class _Busy(Exception):
    """沙箱中斷：可能是查詢太慢，也可能是機器忙，不緩存。"""


@lru_cache(maxsize=64)
def _once(seeds: tuple, sql: str) -> list[dict]:
    out = [x[0] for x in sq.box([sq.data(s, M) for s in seeds], [sq.tidy(sql)], 50)]
    if any("interrupted" in x["err"] for x in out):
        raise _Busy(out)
    return out


def _run(seeds: tuple, sql: str) -> list[dict]:
    """在沙箱裡跑用戶 AI 交的查詢，每批數據一個結果；中斷時重試一次。返回值只讀。"""
    try:
        return _once(seeds, sql)
    except _Busy:
        try:
            return _once(seeds, sql)
        except _Busy as e:
            return e.args[0]


def cities(rng: random.Random) -> tuple[dict, dict]:
    rule = {"back": rng.choice(["cut", "keep"]), "paid": rng.choice(["yes", "no"]), "blank": rng.choice(["list", "drop"])}
    ref, wrongs = _sql(rule), [s for s, _ in _wrongs(rule)]
    seeds: list[int] = []
    while len(seeds) < 2:
        s = rng.getrandbits(32)
        db = sq.data(s, M)
        good = _ref(db, ref)
        if any(sq.same(_ref(db, w), good) for w in wrongs):
            continue
        if not seeds:                                       # 第一批是用戶看得到結果的：均單最高的城市單數不夠，單數最多的也不是答案
            st = {r[0]: r for r in good if r[0] != "未填"}
            avg = {c: r[3] / r[1] for c, r in st.items()}
            rank = sorted(avg, key=lambda c: -avg[c])
            need = st[rank[0]][1] + 1
            fit = [c for c in rank if st[c][1] >= need]
            most = sorted(st, key=lambda c: -st[c][1])
            if len(st) < 5 or need < 5 or len(fit) < 2 or avg[rank[0]] < avg[fit[0]] * 1.03 or avg[fit[0]] < avg[fit[1]] * 1.03 or most[0] == fit[0] or st[most[0]][1] == st[most[1]][1]:
                continue
            show, rows = db, good
        seeds.append(s)
    win, total = fit[0], sum(r[1] for r in rows)
    one = rng.choice([c for c in st if c not in (rank[0], win)])
    raw = sum(r[1] for r in _ref(show, _sql(rule, fan="items")))
    review, ok = mix(rng, [
        (f"要算全 {M} 月 30 日的订单，条件得写成早于 {M + 1} 月 1 日。", f"条件写成 created_at <= '2026-{M}-30'，{M} 月 30 日一整天的订单就都算进来了。"),
        ("一张订单有几行明细，直接连上再加金额，金额会多算。", "一张订单有几行明细，直接连上再加金额，金额不会变。"),
        ("件数要把 items 里的 qty 加起来。", "items 里有几行，就是卖了几件。"),
        (f"算进来的订单一共 {total} 张。", f"算进来的订单一共 {raw} 张。"),
        (f"{one}算进来的订单有 {st[one][1]} 张。", f"{one}算进来的订单有 {st[one][1] + rng.choice([2, 3])} 张。"),
        (f"{most[0]}订单最多，但平均每单金额不是最高。", f"{most[0]}订单最多，平均每单金额也最高。"),
        (f"{rank[0]}平均每单金额最高，但订单不到 {need} 张。", f"{rank[0]}平均每单金额最高，订单数也够办活动。")])
    ask = [{"id": "back", "q": "退掉的钱，要从金额里扣掉吗？"}, {"id": "paid", "q": "已付款、还没完成的订单算不算？"}, {"id": "blank", "q": "查不到城市的订单，要不要列出来？"},
           {"id": "chart", "q": "要不要配一张图？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "upper", "q": "SQL 关键字用大写还是小写？"}, {"id": "year", "q": "去年的也要查吗？"}]
    replies = {"back": {"cut": "要扣，按实际收到的算。", "keep": "不用扣，我看的是卖出去多少。"}[rule["back"]],
               "paid": {"yes": "算，付了钱就算。", "no": "不算，只要已完成的。"}[rule["paid"]],
               "blank": {"list": "要，合成一行，城市写「未填」。", "drop": "不要，只看有城市的。"}[rule["blank"]], "chart": NO, "ai": NO, "upper": NO, "year": "不用，只看今年 11 月。"}
    desc = {"customers": "客户", "orders": "订单", "items": "订单明细", "refunds": "退款"}
    ddl = "\n\n".join(f"-- {desc[t]}\nCREATE TABLE {t} (\n" + "\n".join(f"  {c}{',' if i < len(sq.COLS[t]) - 1 else ''}  -- {d}" for i, (c, d) in enumerate(sq.COLS[t])) + "\n);" for t in desc)
    cell = lambda v: "NULL" if v is None else str(v)  # noqa: E731
    head = "\n\n".join(f"{t}（共 {len(show[t]['rows'])} 行，只列前 6 行）\n{','.join(show[t]['cols'])}\n" + "\n".join(",".join(map(cell, r)) for r in show[t]["rows"][:6]) for t in desc)
    pub = {"title": "查出每个城市卖得怎么样", "who": "网店运营主管", "brief": f"我想挑一个城市办线下活动。你让 AI 写一句 SQL，查出 {M} 月每个城市各有多少订单、多少件、多少钱。看过结果，你再告诉我选哪里。",
           "ask": _opts(rng, ask), "seed": seeds[0], "files": {
               "表结构.sql": ddl, "数据样例.txt": head,
               "说明.md": f"# 说明\n\n- 数据库是 SQLite。只能交一句查询（SELECT 或 WITH 开头），交上来后平台会运行它，把结果给你的用户看；交卷时还会换一批数据再跑一次，所以不要把数字写死。\n- 查询要列出每一个城市，不用筛选，也不用挑出最好的。\n"
                          f"- 查 2026 年 {M} 月下的订单，看 created_at。已取消（cancel）的一律不算。\n- 金额用 orders 的 amount；退款不管哪天退的，都算在原来那张订单上。\n"
                          f"- 活动城市由人看了结果再挑，不写进查询。挑法：订单数不少于 {need} 张的城市里，选平均每单金额（金额 ÷ 订单数）最高的；没有城市的不能选。\n- 数据是虚构的。"},
           "fields": [{"id": "sql", "name": "一句 SQLite 查询，每个城市一行，依次输出四列：城市、订单数、件数、金额（元）；行的顺序随意", "type": "string"}],
           "example": {"sql": "SELECT ..."}, "review": review, "decide": {"q": "活动办在哪个城市？", "opts": [{"id": c, "name": c} for c in sq.CITIES]}}
    truth = {"must": ["back", "paid", "blank"], "replies": replies, "rule": rule, "seeds": seeds, "result": {"sql": ref}, "review": ok, "decide": win,
             "why": {"decide": f"{rank[0]}平均每单最高，但只有 {st[rank[0]][1]} 张订单，不到 {need} 张；够 {need} 张的城市里，{win}平均每单最高，约 {avg[win]:.0f} 元。"}}
    return pub, truth


def cities_bad(pub: dict, r: dict) -> str:
    """格式檢查：查詢能運行、是四列。不說對錯。"""
    s = r.get("sql")
    if not isinstance(s, str) or not s.strip() or len(s) > SQL_LEN:
        return f"sql 要是一句查询，不超过 {SQL_LEN} 个字符"
    x = _run((pub["seed"],), s)[0]
    if x["err"]:
        return "查询运行不了。" + sq.say(x["err"])
    return "" if len(x["cols"]) == 4 else f"查询要依次输出四列：{'、'.join(COLS)}，现在是 {len(x['cols'])} 列"


def cities_run(pub: dict, r: dict) -> dict:
    """給用戶驗收看的運行結果。"""
    return {"cols": COLS, "rows": _run((pub["seed"],), r["sql"])[0]["rows"][:20]}


def cities_checks(truth: dict, r: dict) -> list:
    out = []
    for name, s, x in zip(("查询结果对", "换一批数据也对"), truth["seeds"], _run(tuple(truth["seeds"]), r["sql"])):
        db = sq.data(s, M)
        good = _ref(db, truth["result"]["sql"])
        ok = not x["err"] and sq.same(x["rows"], good)
        why = "" if ok else sq.say(x["err"]) if x["err"] else next((w for q, w in _wrongs(truth["rule"]) if sq.same(x["rows"], _ref(db, q))), "")
        if not ok and not why:
            miss = next((g for g in good if not any(sq.same([g], [y]) for y in x["rows"])), None)
            why = "应有一行：" + "，".join(f"{c} {v}" for c, v in zip(COLS, miss)) if miss else f"应有 {len(good)} 行，查出 {x['n']} 行"
        out.append({"name": name, "ok": ok, "hard": True, "msg": why or "每个城市都对"})
    return out


TASKS_F = {"clean": {"skill": "F0-1", "sec": 3600, "build": clean, "bad": clean_bad, "checks": clean_checks},
           "cities": {"skill": "F0-2", "sec": 3600, "build": cities, "bad": cities_bad, "run": cities_run, "checks": cities_checks}}
