# 用途：M19-5 路線 F（數據分析）的協作題第二批（2026-12-20）：F0-3 統一轉化率口徑再和上月比、F0-4 給老闆做一張圖。結構見 bank.py 文件頭；店鋪、訪客和數字都是虛構的。
from __future__ import annotations

import random

from .bank_util import NO, _num, _opts, mix

# ================ F0-3：報名率到底怎麼算 ================

WAYS = ["朋友圈", "公众号", "地铁广告"]
ALL = "全部"
SAY = {"by": {"visit": "按来访次数算，来一次算一次", "person": "按人数算，同一个人来几次都只算一个人"}, "staff": {"no": "员工账号不算", "yes": "员工账号也算"}, "undo": {"no": "报名后取消的不算报名", "yes": "报名后取消的也算报名"}}


def _rate(rows: list, rule: dict) -> dict:
    """按口徑算每個入口和全部的（來訪, 報名）。rows：(日期, 訪客, 入口, 報名)。"""
    ok = [r for r in rows if r[0].startswith("2026-11") and (rule["staff"] == "yes" or not r[1].startswith("员工"))]
    won = [r for r in ok if r[3] == "成功" or (r[3] == "取消" and rule["undo"] == "yes")]
    n = (lambda xs: len({x[1] for x in xs})) if rule["by"] == "person" else len
    return {w: (n([r for r in ok if w in (r[2], ALL)]), n([r for r in won if w in (r[2], ALL)])) for w in [*WAYS, ALL]}


def rate(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(list(v)) for k, v in SAY.items()}
    pct = lambda t: round(100 * t[ALL][1] / t[ALL][0], 1)  # noqa: E731
    while True:
        who = [f"V{i}" for i in rng.sample(range(100, 1000), 18)]
        day = lambda: f"2026-11-{rng.randint(1, 30):02d}"  # noqa: E731
        rows = [(day(), v, rng.choice(WAYS), "") for v in who[:15]]
        rows += [(day(), v, rng.choice([w for w in WAYS if w != r[2]]), "") for v, r in zip(who[:2], rows)]      # 兩個人從兩個入口來過
        rows += [(day(), r[1], r[2], "") for r in rng.sample(rows[2:15], 4)]                                    # 有人從同一個入口又來
        for i in rng.sample(range(len(rows)), 9):
            rows[i] = (*rows[i][:3], "成功")
        for i in rng.sample([i for i, r in enumerate(rows) if not r[3]], rng.randint(2, 4)):
            rows[i] = (*rows[i][:3], "取消")
        staff = [(day(), f"员工{rng.randint(1, 3):02d}", rng.choice(WAYS), x) for x in ["成功"] * rng.randint(2, 4) + [""]]
        out = [(d, v, rng.choice(WAYS), x) for d, v, x in list(zip(("2026-10-31", "2026-12-01", "2026-12-01"), who[15:], ("成功", "", "成功")))[:rng.choice([2, 3])]]
        rows = _opts(rng, rows + staff + out)
        t = _rate(rows, rule)
        now = pct(t)
        if all(abs(pct(_rate(rows, {**rule, k: x})) - now) >= 1.5 for k, v in SAY.items() for x in v if x != rule[k]) and min(t[w][0] for w in WAYS) >= 3 and now < 80:
            break
    same = rng.random() < .5                                  # 一半機會：10 月報表的算法和這次不同，不能直接比
    old = dict(rule)
    if not same:
        k = rng.choice(list(SAY))
        old[k] = next(x for x in SAY[k] if x != rule[k])
    up = rng.random() < .5
    last = round(now + (-1 if up else 1) * rng.randint(30, 90) / 10, 1)
    win = "diff" if not same else "up" if up else "down"
    nov = [r for r in rows if r[0].startswith("2026-11")]
    n_staff, n_undo, n_out = len(staff), sum(r[3] == "取消" for r in nov), len(out)
    a = rng.randint(10, 30)
    review, ok = mix(rng, [
        ("有人从两个入口都来过。按人数算时，三个入口的人数加起来会比总人数多。", "按人数算时，三个入口的人数加起来就是总人数。"),
        (f"报名率从 {a}% 变成 {a + 2}%，是涨了 2 个百分点。", f"报名率从 {a}% 变成 {a + 2}%，是涨了 2%。"),
        (f"表里有 {n_out} 行不是 11 月的，不能算进来。", "表里的每一行都是 11 月的，全部要算。"),
        (f"员工账号在 11 月一共来过 {n_staff} 次。", f"员工账号在 11 月一共来过 {n_staff + rng.choice([-1, 1, 2])} 次。"),
        (f"11 月有 {n_undo} 次报名后来取消了。", f"11 月有 {n_undo + rng.choice([1, 2])} 次报名后来取消了。"),
        ("一个人来了 3 次、报了 1 次名，按次数算和按人数算，报名率不一样。", "一个人来了 3 次、报了 1 次名，按次数算和按人数算，报名率都是三分之一。"),
        ("来的人最多的入口，报名率不一定最高。", "来的人最多的入口，报名率一定最高。")])
    ask = [{"id": "by", "q": "同一个人来了几次，算几次还是算一个人？"}, {"id": "staff", "q": "员工自己的账号算不算？"}, {"id": "undo", "q": "报了名又取消的，还算报名吗？"},
           {"id": "ppt", "q": "要做成 PPT 还是表格？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "year", "q": "要不要和去年比？"}, {"id": "name", "q": "这个数叫「报名率」还是「转化率」？"}]
    replies = {"by": {"visit": "来一次算一次，报名也按次数算。", "person": "只算一个人。报名也一样，报过名的算一个人。"}[rule["by"]],
               "staff": {"no": "不算，那是自己人在试页面。来访和报名都去掉。", "yes": "算，员工也是自己来报课的。"}[rule["staff"]],
               "undo": {"no": "不算报名，但他来过，来访照样算。", "yes": "算，报过就算，取消我另外看。"}[rule["undo"]], "ppt": NO, "ai": NO, "year": "这次不用。", "name": NO}
    pub = {"title": "把报名率算成一个数", "who": "培训班负责人", "brief": "体验课 11 月的报名率，运营和客服报的数不一样。你让 AI 按我的算法算一遍，三个入口也分开算。再告诉我，比 10 月是涨了还是跌了。",
           "ask": _opts(rng, ask), "files": {
               "来访记录.csv": "\n".join(["日期,访客,入口,报名", *(",".join(r) for r in rows)]),
               "10月报表.md": "# 10 月体验课报名率\n\n" + f"- 报名率：{last}%\n- 算法：" + "；".join(SAY[k][old[k]] for k in SAY) + "。",
               "说明.md": f"# 说明\n\n- 来访记录每行是一次来访。报名一栏：空着是没报名，「成功」是报了名，「取消」是报了名又取消。\n- 访客编号相同就是同一个人；「员工」开头的是员工账号。\n- 只看 2026 年 11 月。导出时多带了前后几天的记录。\n"
                          f"- 报名率＝报名 ÷ 来访。「{ALL}」要从整张表算，不是把三个入口的报名率平均。\n- 两个月的算法一样，才能比涨跌；有一处不一样，就要先按同一种算法重算。\n- 数据是虚构的。"},
           "fields": [{"id": "come", "name": "11 月来访数（分母）", "type": "object", "keys": [*WAYS, ALL]}, {"id": "won", "name": "11 月报名数（分子）", "type": "object", "keys": [*WAYS, ALL]},
                      {"id": "rate", "name": "全部的报名率，写百分数，保留一位小数，例如 12.3", "type": "number"}],
           "example": {"come": {w: 0 for w in [*WAYS, ALL]}, "won": {w: 0 for w in [*WAYS, ALL]}, "rate": 0}, "review": review,
           "decide": {"q": "和 10 月比，你怎么告诉客户？", "opts": [{"id": "up", "name": "比 10 月涨了"}, {"id": "down", "name": "比 10 月跌了"}, {"id": "diff", "name": "10 月的算法不一样，要先重算才能比"}]}}
    why = f"10 月和这次的算法一样，10 月是 {last}%，11 月是 {now}%，可以直接比。" if same else f"10 月报表写的是「{SAY[k][old[k]]}」，和客户这次说的不一样，两个数不能直接比。"
    truth = {"must": ["by", "staff", "undo"], "replies": replies, "rule": rule, "old": old, "result": {"come": {w: x[0] for w, x in t.items()}, "won": {w: x[1] for w, x in t.items()}, "rate": now},
             "review": ok, "decide": win, "why": {"decide": why}}
    return pub, truth


def rate_bad(pub: dict, r: dict) -> str:
    """只查格式，不說對錯。"""
    for k in ("come", "won"):
        v = r.get(k)
        if not isinstance(v, dict) or set(v) != {*WAYS, ALL} or not all(_num(x) for x in v.values()):
            return f"{k} 要写齐：{'、'.join([*WAYS, ALL])}，值是数字"
    return "" if _num(r.get("rate")) else "rate 要是数字，例如 12.3"


def rate_checks(truth: dict, r: dict) -> list:
    t, out = truth["result"], []
    for k, name in (("come", "来访数算对"), ("won", "报名数算对")):
        bad = [w for w in t[k] if r[k][w] != t[k][w]]
        out.append({"name": name, "ok": not bad, "hard": True, "msg": "；".join(f"{w}应为 {t[k][w]}，交的是 {r[k][w]:g}" for w in bad) or "三个入口和全部都对"})
    ok = abs(r["rate"] - t["rate"]) < .11
    return [*out, {"name": "报名率算对", "ok": ok, "hard": True, "msg": f"{t['won'][ALL]} ÷ {t['come'][ALL]} ＝ {t['rate']}%" + ("" if ok else f"，交的是 {r['rate']:g}%")}]


# ================ F0-4：給老闆看的一張圖 ================

SHOPS = ["东门店", "河边店", "车站店", "学校店", "公园店", "市场店"]
WEEKS = [f"第{i}周" for i in range(1, 6)]
KINDS = ["折线图", "柱状图", "饼图"]


def _draw(rows: list, rule: dict) -> tuple[dict, float]:
    """按口徑算圖上的點和平均每單金額。rows：(週, 店, 單數, 銷售額, 退款)。"""
    ok = [r for r in rows if rule["part"] == "in" or r[0] != WEEKS[-1]]
    amt = lambda r: r[3] - (r[4] if rule["back"] == "cut" else 0)  # noqa: E731
    i = 0 if rule["goal"] == "week" else 1
    return {k: sum(amt(r) for r in ok if r[i] == k) for k in dict.fromkeys(r[i] for r in ok)}, round(sum(map(amt, ok)) / sum(r[2] for r in ok), 1)


def board(rng: random.Random) -> tuple[dict, dict]:
    rule = {"goal": rng.choice(["week", "shop"]), "back": rng.choice(["cut", "keep"]), "part": rng.choice(["in", "out"])}
    top = lambda p: max(p, key=p.get)  # noqa: E731
    while True:
        shops, days = rng.sample(SHOPS, 3), rng.choice([2, 3])
        rows = []
        for w in WEEKS:
            for s in shops:
                n = rng.randint(6, 14) if w == WEEKS[-1] else rng.randint(20, 45)
                amt = n * rng.randint(18, 32) // 10 * 10
                rows.append((w, s, n, amt, amt * rng.randint(3, 28) // 100 // 10 * 10))
        pts, avg = _draw(rows, rule)
        if top(pts) == top(_draw(rows, {**rule, "back": "keep" if rule["back"] == "cut" else "cut"})[0]):
            continue                                          # 扣不扣退款要會換掉第一名；先查這項，其餘重抽的少
        best = {g: top(_draw(rows, {**rule, "goal": g})[0]) for g in ("week", "shop")}
        flip = {g: top(_draw(rows, {**rule, "goal": g, "back": "keep" if rule["back"] == "cut" else "cut"})[0]) for g in best}
        orders = {s: sum(r[2] for r in rows if r[1] == s) for s in shops}
        v = sorted(pts.values())
        each = [_draw([r for r in rows if r[1] == s], rule)[1] for s in shops]
        # 各店先平均再平均的錯法和正確值不同
        if (v[-1] - v[-2] >= 20 and len(set(orders.values())) == 3 and abs(sum(each) / 3 - avg) >= .3
                and all(abs(_draw(rows, {**rule, k: x})[1] - avg) >= .2 for k, x in (("back", "keep" if rule["back"] == "cut" else "cut"), ("part", "out" if rule["part"] == "in" else "in")))):
            break
    neg = set(rng.sample(range(15), 4))                       # 有的退款寫成負數，意思一樣
    table = []
    for i, r in enumerate(rows):
        table.append((*r[:4], -r[4] if i in neg else r[4]))
        if i % 3 == 2:
            g = rows[i - 2:i + 1]
            table.append((r[0], "合计", sum(x[2] for x in g), sum(x[3] for x in g), sum(x[4] for x in g)))
    back = {s: sum(r[4] for r in rows if r[1] == s) for s in shops}
    one, busy = rng.choice(shops), top(orders)
    review, ok = mix(rng, [
        (f"{WEEKS[-1]}只有 {days} 天的数，不能拿来和前面的整周比高低。", f"{WEEKS[-1]}比{WEEKS[-2]}少了很多，说明生意突然变差了。"),
        ("平均每单金额，要用总金额除以总单数。", "先算出三家店各自的平均每单金额，再把三个数平均，就是总的平均每单金额。"),
        ("表里的「合计」行是三家店加好的数，不能再加一遍。", "把「合计」行也一起加进去，才是总数。"),
        ("柱状图的纵轴要从 0 开始，不然差距看起来会比实际大。", "柱状图的纵轴不从 0 开始，差距看得更清楚，也更准确。"),
        (f"五周加起来，{one}一共退款 {back[one]} 元。", f"五周加起来，{one}一共退款 {back[one] + rng.choice([-20, 20, 30])} 元。"),
        (f"五周加起来，单数最多的是{busy}。", f"五周加起来，单数最多的是{rng.choice([s for s in shops if s != busy])}。"),
        ("要看每周的变化，饼图不合适。", "要看每周的变化，用饼图最清楚。")])
    ask = [{"id": "goal", "q": "你想看每周的变化，还是比哪家店卖得多？"}, {"id": "back", "q": "退掉的钱要从金额里扣掉吗？"}, {"id": "part", "q": f"{WEEKS[-1]}还没过完，要不要算进去？"},
           {"id": "color", "q": "图用什么颜色？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "font", "q": "字要多大？"}, {"id": "last", "q": "要不要放上去年的数？"}]
    replies = {"goal": {"week": "看每周的变化，三家店合在一起。", "shop": "比哪家店卖得多，几周合在一起。"}[rule["goal"]], "back": {"cut": "要扣，我看实际收到的。", "keep": "不用扣，我看卖出去多少。"}[rule["back"]],
               "part": {"in": "算进去，有多少算多少，我知道它没过完。", "out": "先不算，等过完再说。"}[rule["part"]], "color": NO, "ai": NO, "font": NO, "last": "不用，就看这几周。"}
    g = rule["goal"]
    name = {"week": "{}卖得最好", "shop": "{}卖得最多"}
    opts = [{"id": f"{k}:{x}", "name": name[k].format(x)} for k in best for x in dict.fromkeys((best[k], flip[k]))]
    if len(opts) < 4:                                         # 另一種看法的兩個第一名可能相同，補一個
        k = "shop" if g == "week" else "week"
        x = rng.choice([x for x in (shops if k == "shop" else WEEKS[:4]) if x != best[k]])
        opts.append({"id": f"{k}:{x}", "name": name[k].format(x)})
    opts.append({"id": "drop", "name": f"{WEEKS[-1]}生意大跌"})
    pub = {"title": "给老板做一张图", "who": "奶茶店老板", "brief": "我有三家店，每周一想看一眼生意。你让 AI 把这五周的数做成一张图，再算出平均每单多少钱。图上只写一句标题，写什么你来定。",
           "ask": _opts(rng, ask), "files": {
               "每周流水.csv": "\n".join(["周,店,单数,销售额（元）,退款（元）", *(",".join(map(str, r)) for r in table)]),
               "说明.md": f"# 说明\n\n- {WEEKS[-1]}只有 {days} 天的数，还没过完。\n- 每周最后一行「合计」是系统自动加的，等于那一周三家店相加。\n- 退款有的写成负数，有的写成正数，意思一样，都是退掉的钱。\n"
                          "- 看变化用折线图，比大小用柱状图，看各占多少用饼图。\n- 平均每单金额＝图里算进去的总金额 ÷ 同样范围的总单数。金额扣不扣退款，两处要一致；单数不因退款减少。\n- 数据是虚构的。"},
           "fields": [{"id": "chart", "name": "图的类型", "type": "string", "enum": KINDS}, {"id": "points", "name": "图上的每个点和它的金额（元）。看每周变化就一周一个点，比店就一家店一个点；名字照表里写，没算进去的不要写", "type": "object"},
                      {"id": "avg", "name": "平均每单金额（元），保留一位小数", "type": "number"}],
           "example": {"chart": KINDS[0], "points": {"名字1": 0, "名字2": 0}, "avg": 0}, "names": {"week": WEEKS, "shop": shops}, "review": review,
           "decide": {"q": "标题要回答客户想看的事，写哪一句？", "opts": _opts(rng, opts)}}
    truth = {"must": ["goal", "back", "part"], "replies": replies, "rule": rule, "result": {"chart": KINDS[0] if g == "week" else KINDS[1], "points": pts, "avg": avg}, "review": ok, "decide": f"{g}:{best[g]}",
             "why": {"decide": f"客户想看的是{'每周的变化' if g == 'week' else '哪家店卖得多'}，按他的算法，{best[g]}最高，{pts[best[g]]} 元。"}}
    return pub, truth


def board_bad(pub: dict, r: dict) -> str:
    """只查格式，不說對錯。"""
    if r.get("chart") not in KINDS:
        return f"chart 只能是：{'、'.join(KINDS)}"
    p = r.get("points")
    if not isinstance(p, dict) or len(p) < 2 or not all(_num(x) for x in p.values()) or not any(set(p) <= set(n) for n in pub["names"].values()):
        return "points 的名字要照表里写，要么全是周，要么全是店，值是数字"
    return "" if _num(r.get("avg")) else "avg 要是数字"


def board_checks(truth: dict, r: dict) -> list:
    t = truth["result"]
    a, b = t["points"], r["points"]
    if set(b) - set(a) and not set(b) & set(a):
        msg = f"客户想看的是{'每周的变化，一周一个点' if truth['rule']['goal'] == 'week' else '哪家店卖得多，一家店一个点'}"
    else:
        msg = "；".join([f"{k}应为 {a[k]} 元，" + (f"交的是 {b[k]:g} 元" if k in b else "图上没有") for k in a if k not in b or abs(a[k] - b[k]) > .5] + [f"{k}不该算进去" for k in b if k not in a])
    ok = abs(r["avg"] - t["avg"]) < .11
    return [{"name": "图选对", "ok": r["chart"] == t["chart"], "hard": True, "msg": f"应该用{t['chart']}" + ("" if r["chart"] == t["chart"] else f"，交的是{r['chart']}")},
            {"name": "图上的数对", "ok": not msg, "hard": True, "msg": msg or "每个点都对"},
            {"name": "平均每单算对", "ok": ok, "hard": True, "msg": f"应为 {t['avg']} 元" + ("" if ok else f"，交的是 {r['avg']:g} 元")}]


TASKS_F2 = {"rate": {"skill": "F0-3", "sec": 3600, "build": rate, "bad": rate_bad, "checks": rate_checks},
            "board": {"skill": "F0-4", "sec": 3600, "build": board, "bad": board_bad, "checks": board_checks}}
