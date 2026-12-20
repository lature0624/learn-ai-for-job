# 用途：M17-9③ 看板把關訓練（F0-4，2026-12-19）：AI 做好一塊經營看板，用戶逐張對照源數據，改圖表類型、縱軸、單位、標題、數字和沒過完的月份。
#       由 sim_tasks 調用，全部由程序判分，不調用模型；店鋪、數據和問卷都是虛構的。圖在前端即時重畫（utils/simDash.js），判分只看設定，不看畫面。
# 加錯法：在 FAULTS 加名字、在 _break 寫怎樣弄錯，再讓 _issues 查得出；build 不另外記對錯，參考答案就是弄錯之前的設定。
from __future__ import annotations

import math
import random

CHANNELS = ["小程序", "App", "网页", "门店"]
WHY = ["价格便宜", "质量好", "送货快", "朋友推荐", "售后好"]
AGES = ["18–24 岁", "25–34 岁", "35–44 岁", "45 岁以上"]
TYPES, TAILS = ("line", "bar", "pie"), ("same", "mark", "drop")
LAW = ["柱形图用来比大小，纵轴必须从 0 开始；折线图可以不从 0 开始", "折线图只用来看随时间的变化", "饼图只用来看占比：每人只算一次，各份加起来是 100%",
       "还没过完的月份，要标明或者不画", "数字和单位要和源数据一致", "标题只写这份数据能证明的事"]
FAULTS = {"trend": ["pie", "crop", "tail", "val", "unit", "title"], "channel": ["line", "crop", "val", "unit", "title"],
          "multi": ["pie", "crop", "val", "unit", "title"], "share": ["line", "crop", "val", "unit", "title"]}
EASY = {"pie", "line", "crop", "val"}                                  # 第 1 關只出這幾種
SHAPE = {"pie", "line", "crop"}                                       # 都會改圖表類型，同一張圖只出一種
NAME = {"trend": "每月销售额", "channel": "各渠道销售额", "multi": "购买原因", "share": "客人年龄", "conv": "转化率", "aov": "客单价", "growth": "销售额增长"}


# ================ 數據 ================

def _data(rng: random.Random) -> dict:
    """五個完整月份加一個沒過完的月份；各渠道合計等於最後一個完整月份的銷售額。數據不合用時重抽。"""
    while True:
        m, day = rng.choice([8, 9, 10, 11]), rng.randrange(8, 15)
        full = [rng.randrange(300000, 620000) for _ in range(5)]
        full[4] = int(full[3] * rng.uniform(1.12, 1.35))
        rank = sorted(full)
        if rank[-1] - rank[-2] < 15000 or rank[1] - rank[0] < 15000 or rank[-1] > 680000:
            continue
        sales = full + [int(full[4] * day / 30 * rng.uniform(.85, 1.05))]
        w = [rng.uniform(1, 2.6) for _ in CHANNELS]
        part = [int(full[4] * x / sum(w)) for x in w]
        part[0] += full[4] - sum(part)
        order = sorted(part)
        if not 1.5 <= order[-1] / order[0] <= 2.7 or order[-1] - order[-2] < 12000:
            continue
        valid = [round(p / rng.uniform(80, 260)) for p in part]
        cancel = [round(v * rng.uniform(.06, .16)) for v in valid]
        visit = [round(v / rng.uniform(.02, .12)) for v in valid]
        conv, aov = 100 * sum(valid) / sum(visit), sum(part) / sum(valid)
        if abs(conv - sum(100 * a / b for a, b in zip(valid, visit)) / 4) < .6 or abs(aov - sum(a / b for a, b in zip(part, valid)) / 4) < 6:
            continue
        n = rng.choice([200, 250, 400])
        why = [round(n * (p + rng.uniform(-.03, .03))) for p in rng.sample([.61, .47, .36, .25, .15], 5)]
        a = [rng.uniform(.14, .42) for _ in AGES]
        age = [round(n * x / sum(a)) for x in a]
        age[3] += n - sum(age)
        top = sorted(age)
        if min(age) < .1 * n or top[-1] > .44 * n or top[-1] - top[-2] < .05 * n:
            continue
        return {"m": m, "day": day, "sales": sales, "store": [int(x * rng.uniform(.2, .45)) for x in sales], "part": part, "valid": valid, "cancel": cancel, "visit": visit, "n": n, "why": why, "age": age}


def _tables(d: dict, level: int) -> dict:
    """源數據表。高手關不給合計：每月要把線上和門店相加，訂單要自己減去取消的。"""
    m, hard = d["m"], level == 3
    mon = [f"{m - 5 + i} 月" for i in range(6)]
    t1 = {"name": "每月销售额（元）", "note": f"数据到 {m} 月 {d['day']} 日", "cols": ["月份", "线上", "门店"] if hard else ["月份", "销售额"],
          "rows": [[x, s - o, o] if hard else [x, s] for x, s, o in zip(mon, d["sales"], d["store"])]}
    cols = ["渠道", "销售额（元）", "全部订单", "其中取消", "访客"] if hard else ["渠道", "销售额（元）", "订单", "访客"]
    rows = [[c, p, v + x, x, u] if hard else [c, p, v, u] for c, p, v, x, u in zip(CHANNELS, d["part"], d["valid"], d["cancel"], d["visit"])]
    if not hard:
        rows.append(["合计", *(sum(r[i] for r in rows) for i in range(1, 4))])
    t2 = {"name": f"{m - 1} 月各渠道", "note": "销售额不含已取消的订单" + ("；算订单数时要减去取消的" if hard else ""), "cols": cols, "rows": rows}
    t3 = {"name": "问卷：为什么在这里买？", "note": f"可以多选，共 {d['n']} 人回答", "cols": ["原因", "人数"], "rows": [list(x) for x in zip(WHY, d["why"])]}
    t4 = {"name": "问卷：您的年龄？", "note": f"每人选一项，共 {d['n']} 人回答", "cols": ["年龄", "人数"], "rows": [list(x) for x in zip(AGES, d["age"])]}
    return {"trend": t1, "growth": t1, "channel": t2, "conv": t2, "aov": t2, "multi": t3, "share": t4}


# ================ 卡片 ================

def _card(kind: str, d: dict, rng: random.Random) -> tuple[dict, dict, list, dict]:
    """一張卡片：(可下發的題面, 正確設定, 源數據原值, 單位換算)。"""
    m = d["m"]
    if kind in ("conv", "aov", "growth"):
        s, v, u = sum(d["part"]), sum(d["valid"]), sum(d["visit"])
        ask, unit, val = {"conv": (f"{m - 1} 月全店转化率 = 有效订单 ÷ 访客 × 100", "%", 100 * v / u), "aov": (f"{m - 1} 月全店客单价 = 销售额 ÷ 有效订单", "元", s / v),
                          "growth": (f"{m - 1} 月销售额比 {m - 2} 月增长多少？", "%", 100 * (d["sales"][4] / d["sales"][3] - 1))}[kind]
        return {"kind": kind, "kpi": True, "name": NAME[kind], "ask": ask, "unit": unit}, {"val": round(val, 1)}, [val], {}
    money = kind in ("trend", "channel")
    raw = {"trend": d["sales"], "channel": d["part"], "multi": d["why"], "share": d["age"]}[kind]
    labels = {"trend": [f"{m - 5 + i} 月" for i in range(6)], "channel": CHANNELS, "multi": WHY, "share": AGES}[kind]
    scale = {"元": 1, "万元": 10000} if money else {"%": d["n"] / 100, "人": 1}
    vals = [round(x / (10000 if money else d["n"] / 100), 1) for x in raw]
    pool = raw[:5] if kind == "trend" else raw
    top, low = labels[raw.index(max(pool))], labels[raw.index(min(pool))]
    if kind == "trend":
        ask = "这半年每个月卖了多少？"
        titles = [f"{labels[0][:-2]}–{labels[4]}里，{top}最高，{low}最低", f"{m} 月销售额大跌", f"{top}的促销让销售额冲到最高"]
    elif kind == "channel":
        ask, k = f"{m - 1} 月哪个渠道卖得多？", max(raw) / min(raw)
        titles = [f"{top}卖得最多，约是{low}的 {k:.1f} 倍", f"{top}卖得最多，约是{low}的 {k * rng.uniform(1.6, 2.2):.1f} 倍", f"{top}的客人最满意，所以卖得最多"]
    elif kind == "multi":
        ask, w = "每个原因有百分之几的人选？", max(vals)
        titles = [f"选“{top}”的人最多，占 {w:g}%", f"全部原因里，“{top}”一项就占了 {w:g}%，其他都不重要", f"只要改进“{low}”，销售额就会上升"]
    else:
        ask, w = "各年龄的客人各占多少？", max(vals)
        titles = [f"{top}的客人最多，占 {w:g}%", f"超过一半的客人是 {top}", f"{top}的客人花钱最多"]
    right = titles[0]
    rng.shuffle(titles)
    good = {"type": {"trend": rng.choice(["line", "bar"]), "channel": "bar", "multi": "bar", "share": rng.choice(["pie", "bar"])}[kind], "zero": True, "unit": "万元" if money else "%",
            "title": titles.index(right), "vals": vals, "tail": rng.choice(["mark", "drop"]) if kind == "trend" else "same"}
    return {"kind": kind, "kpi": False, "name": NAME[kind], "ask": ask, "labels": list(labels), "units": ["元", "万元", "单", "%"] if money else ["%", "人", "元"], "titles": titles,
            "part": f"{m} 月只到 {d['day']} 日" if kind == "trend" else ""}, good, list(raw), scale


def _slip(v: float, rng: random.Random) -> float:
    """抄錯一個數：十位和個位對調；看不出差別時改成差幾的數。"""
    w, dec = int(v), round(v - int(v), 1)
    x = round(w % 10 * 10 + w // 10 + dec, 1)
    if 10 <= w < 100 and w % 10 and abs(x - v) >= 4:
        return x
    return round(v + rng.choice([4, 5, 6, 7]), 1)


def _break(a: dict, kind: str, f: str, d: dict, rng: random.Random) -> None:
    """按錯法 f 弄錯一張圖。"""
    if f in ("pie", "line"):
        a["type"] = f
    elif f == "crop":
        a["type"], a["zero"] = "bar", False
    elif f == "tail":
        a["tail"] = "same"
    elif f == "unit":
        a["unit"] = "元" if kind in ("trend", "channel") else "人"
    elif f == "title":
        a["title"] = rng.choice([i for i in range(3) if i != a["title"]])
    else:
        i = rng.randrange(5 if kind == "trend" else len(a["vals"]))
        a["vals"][i] = _slip(a["vals"][i], rng)


def _trap(kind: str, d: dict, level: int, rng: random.Random) -> tuple[float, str]:
    """關鍵數字的算錯：(錯的數, 錯在哪裡)。"""
    v, allo = d["valid"], [a + b for a, b in zip(d["valid"], d["cancel"])]
    if kind == "growth":
        return 100 * (1 - d["sales"][3] / d["sales"][4]), f"除错了：要除以 {d['m'] - 2} 月，不是 {d['m'] - 1} 月"
    if level == 3 and rng.random() < .5:
        return (100 * sum(allo) / sum(d["visit"]) if kind == "conv" else sum(d["part"]) / sum(allo)), "把已取消的订单也算进去了"
    each = [100 * a / b for a, b in zip(v, d["visit"])] if kind == "conv" else [a / b for a, b in zip(d["part"], v)]
    return sum(each) / 4, "直接把四个渠道的数平均了：各渠道人数和订单数不同，要用合计相除"


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關 3 張圖 2 處錯；第 2 關 5 張 5 處；第 3 關 6 張 8 處。每關都有一張完全沒問題。"""
    d = _data(rng)
    kpi = {1: [], 2: [rng.choice(["conv", "aov"])], 3: [rng.choice(["conv", "aov"]), "growth"]}[level]
    kinds = kpi + (["trend", "channel", rng.choice(["multi", "share"])] if level == 1 else ["trend", "channel", "multi", "share"])
    made = [_card(k, d, rng) for k in kinds]
    charts = [i for i, k in enumerate(kinds) if k in FAULTS]
    clean_one = rng.choice(charts)
    plan: list[list[str]] = [[] for _ in kinds]
    left = {1: 2, 2: 5, 3: 8}[level]
    for i, k in enumerate(kinds):
        if i != clean_one:
            plan[i] = [rng.choice([f for f in FAULTS[k] if level > 1 or f in EASY]) if k in FAULTS else "val"]
            left -= 1
    while left:
        i = rng.choice([c for c in charts if c != clean_one and len(plan[c]) < 3])
        f = rng.choice([f for f in FAULTS[kinds[i]] if f not in plan[i] and not (f in SHAPE and SHAPE & set(plan[i]))])
        plan[i].append(f)
        left -= 1
    init, traps = [], []
    for k, (_, good, _, _), fs in zip(kinds, made, plan):
        a, why = {**good, **({"vals": good["vals"][:]} if "vals" in good else {})}, ""
        if k not in FAULTS:
            if fs:
                v, why = _trap(k, d, level, rng)
                a["val"] = round(v, 1)
        for f in fs if k in FAULTS else []:
            _break(a, k, f, d, rng)
        if level == 1 and k == "trend":
            a["tail"] = good["tail"]
        init.append(a)
        traps.append(why)
    tb = _tables(d, level)
    cards = [{**c[0], "table": tb[k], "ctl": [] if k not in FAULTS else ["type", "zero", "unit"] + (["title"] if level > 1 else []) + (["tail"] if level > 1 and k == "trend" else [])} for k, c in zip(kinds, made)]
    pub = {"level": level, "cards": cards, "law": LAW if level < 3 else [], "told": {1: "这 3 张图里一共有 2 处问题，有一张完全没问题。", 2: "有的图不止一处问题，也有完全没问题的。", 3: ""}[level], "init": {"cards": init}}
    return pub, {"level": level, "good": [c[1] for c in made], "raw": [c[2] for c in made], "scale": [c[3] for c in made], "traps": traps}


# ================ 判分 ================

def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < 1e9


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不合規返回 None。數字沒填用 None 表示。"""
    cs = ans.get("cards") if isinstance(ans, dict) else None
    if not isinstance(cs, list) or len(cs) != len(pub["cards"]):
        return None
    out = []
    for a, c in zip(cs, pub["cards"]):
        if not isinstance(a, dict):
            return None
        if c["kpi"]:
            if a.get("val") is not None and not _num(a["val"]):
                return None
            out.append({"val": a.get("val")})
            continue
        v, t = a.get("vals"), a.get("title")
        if (a.get("type") not in TYPES or not isinstance(a.get("zero"), bool) or a.get("unit") not in c["units"] or a.get("tail") not in TAILS
                or not isinstance(t, int) or isinstance(t, bool) or not 0 <= t < len(c["titles"]) or not isinstance(v, list) or len(v) != len(c["labels"]) or not all(x is None or _num(x) for x in v)):
            return None
        out.append({k: a[k] for k in ("type", "zero", "unit", "title", "vals", "tail")})
    return {"cards": out}


def ref(pub: dict, truth: dict) -> dict:
    """參考作答。"""
    return {"cards": truth["good"]}


def _issues(c: dict, a: dict, good: dict, raw: list, scale: dict, trap: str = "") -> list[str]:
    """一張卡片還有哪些問題。"""
    if c["kpi"]:
        if a["val"] is None:
            return ["还没有填数字"]
        if abs(a["val"] - raw[0]) <= (.6 if c["unit"] == "元" else .06):
            return []
        return [f"应是 {good['val']:g} {c['unit']}" + (f"。{trap}" if trap else "")]
    out, k = [], c["kind"]
    if a["type"] == "line" and k != "trend":
        out.append("这些类别没有先后顺序，不能用折线图连起来")
    if a["type"] == "pie":
        out += {"trend": ["看每个月的变化要用折线图或柱形图，不能用饼图"], "channel": ["比大小要用柱形图，饼图很难看出差多少"], "multi": ["可以多选，各项加起来超过 100%，不能用饼图"]}.get(k, [])
    if a["type"] == "bar" and not a["zero"]:
        out.append("柱形图的纵轴没有从 0 开始，差距被夸大了")
    part = k == "trend"
    if part and a["tail"] == "same":
        out.append(f"{c['part']}，没有标明，看起来像大跌")
    idx = range(len(raw) - (part and a["tail"] == "drop"))
    tol = 600 if "万元" in scale else .51 * scale["%"]
    off = lambda u: [i for i in idx if a["vals"][i] is None or abs(a["vals"][i] * scale[u] - raw[i]) > tol]  # noqa: E731
    best = min(scale, key=lambda u: (len(off(u)), u != a["unit"]))
    if best != a["unit"]:
        out.append(f"单位不对：图上的数字是“{best}”，不是“{a['unit']}”")
    for i in off(best):
        out.append(f"“{c['labels'][i]}”的数字和源数据对不上，应是 {raw[i] / scale[best]:.1f}".removesuffix(".0") + f" {best}")
    if a["title"] != good["title"]:
        out.append(f"标题“{c['titles'][a['title']]}”，这份数据证明不了")
    return out


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """判分：每張卡片都沒有問題才過關；參考以外的合理做法（如不畫未滿月、改用元）也算對。"""
    checks, rows = [], []
    for i, c in enumerate(pub["cards"]):
        was, now = (_issues(c, x["cards"][i], truth["good"][i], truth["raw"][i], truth["scale"][i], truth["traps"][i] if x["cards"][i].get("val") == pub["init"]["cards"][i].get("val") else "") for x in (pub["init"], a))
        msg = "；".join(now) if now else "改对了" if was else "本来就没问题"
        checks.append({"name": c["name"], "ok": not now, "hard": True, "msg": ("这张本来没问题，被改错了：" if now and not was else "") + msg})
        rows.append({"card": {k: v for k, v in c.items() if k not in ("table", "ctl")}, "ok": not now, "was": was, "left": now, "yours": a["cards"][i], "good": truth["good"][i]})
    n = sum(x["ok"] for x in checks)
    return {"passed": n == len(checks), "score": round(100 * n / len(checks)), "checks": checks, "dash": {"rows": rows}}
