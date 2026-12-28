# 用途：M19-5 路線 F（數據分析）的協作題第三批（2026-12-20）：F0-5 新辦法值不值得換（平均／中間數、試得公不公平）、F1-2 生意少在哪裡（先補數據、再拆開、原因要對得上時間）。結構見 bank.py 文件頭；店鋪和數字都是虛構的。
from __future__ import annotations

import random
from statistics import mean, median

from .bank_util import NO, _num, _opts, mix

# ================ F0-5：新的叫號辦法要不要換 ================

TWO = ["旧办法", "新办法"]
LONG, GAP = 30, 3               # 超過幾分鐘算等太久；少幾分鐘以上才值得換
FLIP = {"mid": ("mean", "median"), "gone": ("in", "out"), "time": ("all", "busy")}


def _wait(rows: list, rule: dict) -> dict:
    """按口徑算每種辦法的桌數、一般等多久、等太久的桌數。rows：(號, 時段, 辦法, 分鐘, 結果)。"""
    out = {"n": {}, "typical": {}, "long": {}}
    for w in TWO:
        v = [r[3] for r in rows if r[2] == w and (rule["gone"] == "in" or r[4] == "入座") and (rule["time"] == "all" or r[1] == "晚市")]
        out["n"][w], out["long"][w] = len(v), sum(x > LONG for x in v)
        out["typical"][w] = round((mean if rule["mid"] == "mean" else median)(v), 1) if v else 0.0
    return out


def _other(rule: dict, k: str, flip: dict) -> dict:
    """只把口徑 k 換成另一種。"""
    return {**rule, k: next(x for x in flip[k] if x != rule[k])}


def queue(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in FLIP.items()}
    win = rng.choice(["swap", "stay", "redo"])
    shift = 1 if win == "stay" else 8
    while True:
        no = rng.sample(range(100, 1000), 26)
        rows = []
        for i, x in enumerate(no):
            w = TWO[i % 2]
            m = rng.randint(12, 38) - (shift if w == TWO[1] else 0)
            rows.append([x, "晚市" if i % 13 < 8 else "午市", w, max(m, 4), "入座"])
        big = rng.sample(range(26), 2)
        for i in big:
            rows[i][3] = rng.randint(66, 95)                  # 一兩桌等得特別久，把平均數拉高
        for i in rng.sample([i for i in range(26) if i not in big], 5):
            rows[i][4], rows[i][3] = "走了", rng.randint(18, 48)
        if any(r[3] == LONG for r in rows) or rows[big[0]][3] == rows[big[1]][3]:
            continue
        t = _wait(rows, rule)
        gap = t["typical"][TWO[0]] - t["typical"][TWO[1]]
        if not (-4 <= gap <= GAP - 1 if win == "stay" else GAP + 1 <= gap <= 14) or min(t["n"].values()) < 5:
            continue
        if all(any(abs(_wait(rows, _other(rule, k, FLIP))["typical"][w] - t["typical"][w]) >= .3 for w in TWO) for k in FLIP):
            break
    dup = rng.sample(rows, rng.choice([2, 3]))
    table = _opts(rng, [*rows, *dup])
    say = lambda m: f"{m // 60}小时{m % 60}分" if m >= 60 else f"{m}分"  # noqa: E731
    top = max(rows, key=lambda r: r[3])
    gone = sum(r[4] == "走了" for r in rows)
    m = rows[big[0]][3]
    review, ok = mix(rng, [
        ("有一两桌等得特别久时，平均数会被拉高，中间数变化不大。", "有一两桌等得特别久时，中间数会被拉得很高，平均数变化不大。"),
        ("试的桌数越少，结果越可能是碰巧。", "每种办法都试了十几桌，结果就不可能是碰巧。"),
        (f"有 {len(dup)} 个排队号在表里出现了两次。", f"有 {len(dup) + rng.choice([1, 2])} 个排队号在表里出现了两次。"),
        (f"「{say(m)}」换成分钟是 {m} 分钟。", f"「{say(m)}」换成分钟是 {100 + m % 60} 分钟。"),
        (f"重复的去掉以后，等到一半走掉的有 {gone} 桌。", f"重复的去掉以后，等到一半走掉的有 {gone + rng.choice([-1, 1, 2])} 桌。"),
        ("用新办法的桌等得短，也可能是别的原因，要看两边试的时候情况是不是一样。", "只要用新办法的桌等得短，就证明是新办法的功劳。"),
        (f"整张表里等得最久的那一桌，用的是{top[2]}。", f"整张表里等得最久的那一桌，用的是{next(w for w in TWO if w != top[2])}。")])
    ask = [{"id": "mid", "q": "「一般等多久」怎么算：大家的平均，还是排在最中间的那一桌？"}, {"id": "gone", "q": "等到一半走掉的桌，算不算？"}, {"id": "time", "q": "看全天，还是只看晚市？"},
           {"id": "ppt", "q": "要做成 PPT 还是表格？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "name", "q": "新办法要起个什么名字？"}, {"id": "year", "q": "要不要和去年比？"}]
    replies = {"mid": {"mean": "算平均，等的时间加起来，除以桌数。", "median": "看最中间的那一桌，别让一两桌特别久的把数拉高。"}[rule["mid"]],
               "gone": {"in": "算，他们也等了，等到走的时候为止。", "out": "不算，只看最后坐下来吃饭的。"}[rule["gone"]],
               "time": {"all": "看全天，午市晚市都算。", "busy": "只看晚市，中午本来就不用怎么等。"}[rule["time"]], "ppt": NO, "ai": NO, "name": NO, "year": "这次不用。"}
    how = "第一周全用旧办法，第二周全用新办法。第二周门口修路，来吃饭的人比第一周少了一半。" if win == "redo" else "两周里，每来一桌就抽一次签，抽到哪种就用哪种。两种办法是同一批服务员、同样的桌子。"
    pub = {"title": "新办法值不值得换", "who": "火锅店老板", "brief": "客人老嫌等位太久。我试了一种新的叫号办法，要花钱才能一直用。你让 AI 算一下，一般要等多久，有没有变快，再告诉我换不换。",
           "ask": _opts(rng, ask), "files": {
               "等位记录.csv": "\n".join(["排队号,时段,办法,等了多久,结果", *(f"{r[0]},{r[1]},{r[2]},{say(r[3])},{r[4]}" for r in table)]),
               "怎么试的.md": f"# 怎么试的\n\n{how}",
               "说明.md": f"# 说明\n\n- 每行是一桌客人。排队号相同的是同一桌，导出时多出来一行，只能算一次。\n- 结果一栏：「入座」是等到了位子，「走了」是等到一半走掉，时间记到走的时候。\n- 找最中间的那一桌：先从短到长排好；桌数是双数时，取中间两桌的平均。\n"
                          f"- 两种办法要在同样的情况下试，才能比。情况不一样，就要重新试。\n- 老板的规矩：一般等位时间少 {GAP} 分钟以上，就先换过去，接着记数；少得不到 {GAP} 分钟，不换。\n- 数据是虚构的。"},
           "fields": [{"id": "n", "name": "算进去的桌数", "type": "object", "keys": TWO}, {"id": "typical", "name": "一般等多久（分钟），按客户说的算法，保留一位小数", "type": "object", "keys": TWO},
                      {"id": "long", "name": f"算进去的桌里，等了超过 {LONG} 分钟的桌数", "type": "object", "keys": TWO}],
           "example": {k: {w: 0 for w in TWO} for k in ("n", "typical", "long")}, "review": review,
           "decide": {"q": "你怎么告诉老板？", "opts": [{"id": "swap", "name": "换成新办法，接着记数"}, {"id": "stay", "name": "先不换"}, {"id": "redo", "name": "这次试得不公平，重新试过再说"}]}}
    a, b = (t["typical"][w] for w in TWO)
    why = {"redo": "第二周门口修路，客人少了一半，本来就不用等那么久，看不出是不是新办法的功劳。",
           "swap": f"抽签来试，是公平的。一般等位从 {a} 分钟变成 {b} 分钟，少了 {GAP} 分钟以上。",
           "stay": f"抽签来试，是公平的。但一般等位从 {a} 分钟变成 {b} 分钟，没有少到 {GAP} 分钟。"}[win]
    return pub, {"must": list(FLIP), "replies": replies, "rule": rule, "result": t, "review": ok, "decide": win, "why": {"decide": why}}


def queue_bad(pub: dict, r: dict) -> str:
    """只查格式，不說對錯。"""
    for k in ("n", "typical", "long"):
        v = r.get(k)
        if not isinstance(v, dict) or set(v) != set(TWO) or not all(_num(x) for x in v.values()):
            return f"{k} 要写齐：{'、'.join(TWO)}，值是数字"
    return ""


def queue_checks(truth: dict, r: dict) -> list:
    out = []
    for k, name, unit, tol in (("n", "桌数算对", "桌", 0), ("typical", "一般等多久算对", "分钟", .11), ("long", "等太久的桌数对", "桌", 0)):
        t = truth["result"][k]
        bad = [w for w in TWO if abs(r[k][w] - t[w]) > tol]
        out.append({"name": name, "ok": not bad, "hard": True, "msg": "；".join(f"{w}应为 {t[w]:g} {unit}，交的是 {r[k][w]:g} {unit}" for w in bad) or "两种办法都对"})
    return out


# ================ F1-2：生意少在哪裡 ================

STORES = ["东门店", "河边店", "车站店", "学校店", "公园店"]
GOODS = ["面包", "蛋糕", "饮料"]
NOW, OCT, LAST = "2026-11", "2026-10", "2025-11"
FLIP2 = {"base": (OCT, LAST), "bulk": ("in", "out"), "fee": ("cut", "keep")}


def _delta(rows: list, rule: dict) -> dict:
    """按口徑算每個（店, 品類）11 月比對照月多了多少。rows：(月, 店, 品類, 類型, 金額, 抽成)。"""
    out: dict = {}
    for m, s, g, kind, amt, fee in rows:
        if m in (NOW, rule["base"]) and (kind == "零售" or rule["bulk"] == "in"):
            out[s, g] = out.get((s, g), 0) + (1 if m == NOW else -1) * (amt - (fee if rule["fee"] == "cut" else 0))
    return out


def _group(d: dict) -> dict:
    """（店, 品類）的變化 → 成果的三項。"""
    s, g = min(d, key=d.get)
    return {"shop": {x: sum(v for k, v in d.items() if k[0] == x) for x in dict.fromkeys(k[0] for k in d)}, "kind": {x: sum(v for k, v in d.items() if k[1] == x) for x in GOODS}, "worst": {"店": s, "品类": g}}


def drop(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in FLIP2.items()}
    while True:
        shops = rng.sample(STORES, 3)
        cells = [(s, g) for s in shops for g in GOODS]
        x, y, z, u, w = rng.sample(cells, 5)                  # x：11 月突然少；y：年中就少了；z：11 月漏傳；u、w：有公司團購
        rows = []
        add = lambda m, c, amt, kind="零售": rows.append((m, *c, kind, amt * 100, max(1, round(amt * rng.uniform(.05, .18))) * 100 if kind == "零售" else 0))  # noqa: E731
        for c in cells:
            b, j = rng.randint(58, 85), lambda: rng.randint(-3, 3)  # noqa: B023
            v = {LAST: b + j(), OCT: b + j(), NOW: b + j()}
            if c == x:
                v = {LAST: b - rng.randint(6, 10), OCT: b, NOW: b - rng.randint(24, 30)}
            elif c == y:
                v[OCT] = b - rng.randint(32, 38)
                v[LAST], v[NOW] = b, v[OCT] + rng.randint(-2, 2)
            elif c == z:
                v[NOW] = b - rng.randint(6, 9)
                lost = rng.randint(36, 42)
                v[NOW] -= lost
            for m in (LAST, OCT, NOW):
                add(m, c, v[m])
        add(NOW, u, rng.randint(12, 20), "公司团购")
        for m in (LAST, OCT):
            add(m, w, rng.randint(8, 14), "公司团购")
        late = (NOW, *z, "零售", lost * 100, rng.randint(2, 5) * 100)
        full = [*rows, late]
        d = _delta(full, rule)
        low = sorted(d.values())
        worst = {b: min(_delta(full, {**rule, "base": b}).items(), key=lambda kv: kv[1])[0] for b in (OCT, LAST)}
        miss = _delta(rows, rule)                             # 沒加補錄：會以為漏傳的那一塊跌得最多
        if (worst == {OCT: x, LAST: y} and low[1] - low[0] >= 400 and min(miss, key=miss.get) == z and sum(low) <= -1000
                and all((e := _delta(full, _other(rule, k, FLIP2))) != d and min(e, key=e.get) == worst[rule["base"]] for k in ("bulk", "fee"))):
            break
    res = _group(d)
    a, (s1, g1) = worst[rule["base"]], rng.choice(cells)
    ev = {"new": f"11月1日起，{x[0]}做{x[1]}的师傅回了老家，{x[1]}每天只做一半。", "old": f"今年6月起，{y[0]}隔壁开了一家新店，也卖{y[1]}，卖得更便宜。",
          "late": f"12月1日起，{a[0]}的{a[1]}涨价两成。", "small": f"11月10日起，{z[0]}的{z[1]}换了包装，有几位客人说不好看。"}
    order = _opts(rng, ev)
    ids = {k: f"e{i + 1}" for i, k in enumerate(order)}
    win = "new" if rule["base"] == OCT else "old"
    old_amt = next(r[4] for r in rows if r[:4] == (OCT, s1, g1, "零售"))
    up, down = rng.randint(5, 20) * 100, rng.randint(25, 50) * 100
    n_bulk = sum(r[3] != "零售" for r in rows)
    p0, p1, yes, no = rng.choice([(8000, 6000, 25, 33), (5000, 4000, 20, 25), (6000, 3000, 50, 100), (10000, 6000, 40, 67)])
    review, ok = mix(rng, [
        ("总数少了，也可能有的店是多的，要分开看。", "总数少了，说明每家店都少了。"),
        ("一件事发生在生意变差之前，也不一定就是原因。", "一件事发生在生意变差之前，就一定是原因。"),
        ("补录里的钱，流水里没有，要加上去。", "补录里的钱，流水里已经有了，不用再加。"),
        (f"一家店少了 {down} 元，另一家多了 {up} 元，合起来是少了 {down - up} 元。", f"一家店少了 {down} 元，另一家多了 {up} 元，合起来是少了 {down + up} 元。"),
        (f"从 {p0} 元变成 {p1} 元，是少了 {yes}%。", f"从 {p0} 元变成 {p1} 元，是少了 {no}%。"),
        (f"流水里一共有 {n_bulk} 笔公司团购。", f"流水里一共有 {n_bulk + rng.choice([-1, 1])} 笔公司团购。"),
        (f"2026 年 10 月，{s1}的{g1}零售卖了 {old_amt} 元。", f"2026 年 10 月，{s1}的{g1}零售卖了 {old_amt + rng.choice([-1000, 1000])} 元。")])
    ask = [{"id": "base", "q": "「少了」是和上个月比，还是和去年 11 月比？"}, {"id": "bulk", "q": "公司团购的大单算不算？"}, {"id": "fee", "q": "外卖平台抽走的钱，要不要扣掉？"},
           {"id": "color", "q": "表格用什么颜色？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "ppt", "q": "要做成 PPT 还是文档？"}, {"id": "next", "q": "要不要顺便算 12 月的目标？"}]
    replies = {"base": {OCT: "和上个月比，就是 10 月。", LAST: "和去年 11 月比。"}[rule["base"]], "bulk": {"in": "算，都是卖出去的。", "out": "不算，那是碰上的，不是天天有。"}[rule["bulk"]],
               "fee": {"cut": "要扣，我看到手的钱。", "keep": "不用扣，我看卖出去多少。"}[rule["fee"]], "color": NO, "ai": NO, "ppt": NO, "next": "先不用，弄清楚为什么少了再说。"}
    head = "月份,店,品类,类型,金额（元）,平台抽成（元）"
    line = lambda r: ",".join(map(str, r))  # noqa: E731
    pub = {"title": "生意少在哪里", "who": "面包店老板", "brief": "11 月的生意比以前少了，店长们各说各的原因。你让 AI 把账拆开，看看是哪家店、哪样东西少得最多，再告诉我最可能是哪件事造成的。",
           "ask": _opts(rng, ask), "files": {
               "流水.csv": "\n".join([head, *map(line, _opts(rng, rows))]), "补录.csv": "\n".join([head, line(late)]), "店里的事.md": "# 店里的事\n\n" + "\n".join(f"- {ev[k]}" for k in order),
               "说明.md": f"# 说明\n\n- 11 月有几天，{z[0]}的收银机断网，{z[1]}有一部分账没有传到流水里，后来记在「补录.csv」。流水里没有这一部分，要加上。\n- 多了还是少了＝11 月的钱 － 对照那个月的钱。少了写负数，多了写正数。\n"
                          "- 流水里有三个月的数，只用得上其中两个月。\n- 找原因要对得上三样：哪家店、哪样东西、什么时候开始的。\n- 数据是虚构的。"},
           "fields": [{"id": "shop", "name": "每家店多了或少了多少（元），少了写负数", "type": "object", "keys": shops}, {"id": "kind", "name": "每样东西多了或少了多少（元），三家店合在一起", "type": "object", "keys": GOODS},
                      {"id": "worst", "name": "少得最多的是哪家店的哪样东西（按「一家店的一样东西」来比，一共 9 块）", "type": "object", "keys": ["店", "品类"]}],
           "example": {"shop": {s: 0 for s in shops}, "kind": {g: 0 for g in GOODS}, "worst": {"店": shops[0], "品类": GOODS[0]}}, "review": review,
           "decide": {"q": "少得最多的那一块，最可能是哪件事造成的？", "opts": [{"id": ids[k], "name": ev[k]} for k in order]}}
    why = f"少得最多的是{a[0]}的{a[1]}，比{'上个月' if win == 'new' else '去年 11 月'}少了 {-d[a]} 元。店、东西和时间都对得上的只有这一件；12 月才发生的事，不会让 11 月变少。"
    return pub, {"must": list(FLIP2), "replies": replies, "rule": rule, "result": res, "review": ok, "decide": ids[win], "why": {"decide": why}}


def drop_bad(pub: dict, r: dict) -> str:
    """只查格式，不說對錯。"""
    shops = pub["fields"][0]["keys"]
    for k, names in (("shop", shops), ("kind", GOODS)):
        v = r.get(k)
        if not isinstance(v, dict) or set(v) != set(names) or not all(_num(x) for x in v.values()):
            return f"{k} 要写齐：{'、'.join(names)}，值是数字，少了写负数"
    w = r.get("worst")
    return "" if isinstance(w, dict) and set(w) == {"店", "品类"} and w["店"] in shops and w["品类"] in GOODS else f"worst 要写「店」和「品类」：店只能是{'、'.join(shops)}；品类只能是{'、'.join(GOODS)}"


def drop_checks(truth: dict, r: dict) -> list:
    t, out = truth["result"], []
    for k, name in (("shop", "每家店的变化算对"), ("kind", "每样东西的变化算对")):
        bad = [x for x in t[k] if abs(r[k][x] - t[k][x]) > .5]
        out.append({"name": name, "ok": not bad, "hard": True, "msg": "；".join(f"{x}应为 {t[k][x]} 元，交的是 {r[k][x]:g} 元" for x in bad) or "三个都对"})
    w = t["worst"]
    return [*out, {"name": "找对少得最多的一块", "ok": r["worst"] == w, "hard": True, "msg": f"应为{w['店']}的{w['品类']}" + ("" if r["worst"] == w else f"，交的是{r['worst']['店']}的{r['worst']['品类']}")}]


TASKS_F3 = {"queue": {"skill": "F0-5", "sec": 3600, "build": queue, "bad": queue_bad, "checks": queue_checks},
            "drop": {"skill": "F1-2", "sec": 3600, "build": drop, "bad": drop_bad, "checks": drop_checks}}
