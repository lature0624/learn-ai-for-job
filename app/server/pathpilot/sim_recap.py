# 用途：M17-12b 數據復盤模擬器（B0-5，2026-12-14）：看留存曲線找掉點、按平時水平找出哪一步偏低，
#       再選原因、證據、改法，估算影響並定驗證辦法。由 sim_tasks 調用，全部由程序判分。
#       帳號、數據和評論都是模擬的；台詞和草圖沿用 sim_story 的產品。掉點和偏低的一步由程序按參數造出，答案確定。
from __future__ import annotations

import math
import random
from statistics import mean, median

from .sim_story import GOALS, PRODUCTS, _opts, best_frame, index

LOW = 0.75          # 低於平時水平的 75% 算偏低
RATE = 4.5          # 口播每秒字數
RULE = {"top": 4, "bottom": 14, "right": 4, "left": 4}      # 參考取景用，畫面下方留給台詞
COLS = [["see", "曝光"], ["play", "播放"], ["click", "点商品"], ["order", "下单"]]
STEPS = {"open": ("点开率", "play", "see"), "click": ("商品点击率", "click", "play"), "order": ("下单率", "order", "click")}
BASES = [["mean", "平均数"], ["median", "中位数"], ["max", "最高的一条"], ["last", "上一条"]]
# 掉點：原因, 改法, 只改表面的改法
DROPS = {
    "greet": ("开头先打招呼，迟迟没说买家的问题", "删掉打招呼，第 1 秒就说买家的问题", "保留打招呼，换一首更热闹的音乐"),
    "long": ("一个卖点讲得太久", "把讲得太久的那句剪短到 5 秒以内", "把讲得太久的那句字幕放大、加粗"),
    "repeat": ("同一个卖点说了两遍", "删掉重复说的那一遍", "第二遍换一种字幕颜色"),
    "off": ("中间插了一段和产品无关的话", "剪掉和产品无关的那一段", "给和产品无关的那一段配上音效"),
}
VAGUE_FIX = "把整条视频做得更有节奏感"
# 偏低的一步：每步兩種（原因, 證據, 改法）
LEAKS = {
    "open": [("封面标题没说清卖的是什么", "这条的封面写着“新品来了，快看”，平时的封面都直接写产品能解决的问题", "封面标题换成买家问得最多的那个问题"),
             ("封面标题太小，手机上看不清", "在手机列表里，这条封面的标题只有平时的三分之一大", "封面标题放大到平时的大小，文字不变")],
    "click": [("想买的人不知道去哪里点", "28 条评论在问“在哪里买？”，视频里一直没提商品链接", "讲完第一个卖点时，加一句“点左下角链接”"),
              ("一直没说价格，观众不敢点", "31 条评论在问“多少钱？”，口播和字幕都没有报价", "讲完第一个卖点时，加一句价格")],
    "order": [("商品页价格和置顶评论写的不一样", "置顶评论写 59 元，商品页标 79 元，17 人留言问为什么", "把商品页的价格改成和置顶评论一致"),
              ("买家要的颜色没有货", "商品页的黑色款显示“无货”，23 人问客服什么时候有", "补上黑色款的库存，到货前在商品页写明日期")],
}
NOISE = ["有 1 个人评论“不好看”", "这条比平时晚发了 1 小时", "点赞数比上一条多 40 个", "有 2 个人问能不能开发票", "同行昨天也发了一条类似的视频"]
BAD_FIX = ["提高内容质量，做得更吸引人", "封面、配乐、价格和口播一次全换掉", "再花 500 元投流，多拿一些曝光"]
PLAN = {"metric": ("先看哪个数", None),
        "n": ("发几条再下结论", ["发 3 条，每条都满 7 天再看", "发 1 条，当天晚上就看", "一直发，直到有一条变好为止"]),
        "line": ("怎样算改好了", ["3 条的中位数回到平时水平", "有一条比这次高就算", "超过上热门的那一条"])}


# ---------------- 出題 ----------------

def _sec(text: str) -> int:
    return max(2, math.ceil(sum("一" <= c <= "鿿" for c in text) / RATE))


def _video(rng: random.Random, kinds: list[str], cta: str) -> list[dict]:
    """一條帶貨短片的逐段台詞；kinds＝要放進去的毛病。每段：text、art 草圖、kind、sec。"""
    d = PRODUCTS[rng.choice(list(PRODUCTS))]
    tp = d["topics"]
    top = rng.sample(list(tp), 3)
    seg = lambda text, art, kind="": {"text": text, "art": art, "kind": kind, "sec": _sec(text)}  # noqa: E731
    i, j = rng.sample(range(3), 2)
    out = [seg("大家好，欢迎来到我的频道，今天给大家带来一个好东西。", "x_calm", "greet")] if "greet" in kinds else []
    out += [seg(tp[top[0]][2], d["hook"][2]), seg(d["reveal"], d["show"][2])]
    for n, k in enumerate(top):
        long = "long" in kinds and n == i
        out.append(seg(tp[k][5 if long else 3], tp[k][8], "long" if long else ""))
        if "repeat" in kinds and n == j:
            out.append(seg("再跟大家说一遍，" + tp[k][3], tp[k][8], "repeat"))
    if "off" in kinds:
        out.insert(rng.randint(len(out) - 3, len(out)), seg("我们团队一共有二十个人，做这一行已经整整十年了。", "x_crowd", "off"))
    return [*out, seg(GOALS[cta][1], d["cta"][2])]


def _curve(rng: random.Random, segs: list[dict], bad: list[str]) -> tuple[list[float], list[float], list[dict]] | None:
    """逐秒留存（本條、平時）和掉點；兩個掉點太近返回 None（重抽）。"""
    total, t, drops = sum(s["sec"] for s in segs), 0, []
    for s in segs:
        if s["kind"] in bad:
            drops.append({"kind": s["kind"], "a": t + (3 if s["kind"] == "long" else 1 if s["kind"] == "greet" else 0), "cut": rng.uniform(.5, .58)})
        t += s["sec"]
    if any(y["a"] - x["a"] < 6 for x, y in zip(drops, drops[1:])):
        return None
    keep = rng.uniform(.984, .99)
    usual, mine = [100.0], [100.0]
    for k in range(1, total + 1):       # 開頭 3 秒和結尾 2 秒，平時也會掉
        u = {1: .86, 2: .92, 3: .95}.get(k, .93 if k > total - 2 else keep)
        usual.append(usual[-1] * u)
        f = math.prod(d["cut"] ** (1 / 3) for d in drops if d["a"] < k <= d["a"] + 3)
        mine.append(mine[-1] * min(1.0, u * f * rng.uniform(.994, 1.004)))
    for d in drops:
        d.update(b=d["a"] + 3)
        del d["cut"]
    return [round(x, 1) for x in mine], [round(x, 1) for x in usual], drops


def rate(row: dict, step: str) -> float:
    _, n, d = STEPS[step]
    return row[n] / row[d] if row[d] else 0.0


def _table(rng: random.Random, level: int, leak: str) -> tuple[list[dict], dict]:
    """本條和之前幾條的數據；重抽到「偏低的只有一步、用平均數會誤判另一步」為止。"""
    while True:
        norm = {"open": rng.uniform(.06, .09), "click": rng.uniform(.045, .07), "order": rng.uniform(.07, .1)}
        trap = rng.choice([s for s in STEPS if s != leak])

        def row(see: float, mult: dict | None = None, jit: float = .05) -> dict:
            r, m = {"see": round(see, -2)}, mult or {}
            for s, (_, n, d) in STEPS.items():
                r[n] = round(r[d] * norm[s] * m.get(s, 1) * rng.uniform(1 - jit, 1 + jit))
            return {k: int(v) for k, v in r.items()}
        see = lambda: rng.uniform(240000, 320000)  # noqa: E731
        me = row(see(), {leak: rng.uniform(.5, .62), trap: rng.uniform(.95, .98)}, .02)
        old = [{**row(see()), "note": ""} for _ in range(6 if level < 3 else 5)]
        hot = {trap: rng.uniform(3.6, 4.2), leak: rng.uniform(1.6, 2.2)}
        old.append({**row(see() * 3, hot), "note": "上了热门"})
        if level == 3:
            old.append({**row(see() / 6, {"order": .3, "click": .7}), "note": "只发了 1 天"})
            old.append({**row(see() * 6, {"open": .5, "click": .6, "order": .7}), "note": "花钱投流"})
        rng.shuffle(old)
        ok = [r for r in old if r["note"] not in ("只发了 1 天", "花钱投流")]
        med = {s: median(rate(r, s) for r in ok) for s in STEPS}
        avg = mean(rate(r, trap) for r in ok)
        rel = {s: rate(me, s) / med[s] for s in STEPS}
        if rel[leak] < .68 and all(rel[s] > .85 for s in STEPS if s != leak) and rate(me, trap) / avg < .72 and not old[0]["note"]:
            return [{"id": f"r{len(old) - i}", "name": f"第 {len(old) - i} 条", **r} for i, r in enumerate(old)], {"me": me, "med": med, "gain": me["order"] * (1 / rel[leak] - 1), "trap": trap}


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。"""
    leak, var = rng.choice(list(STEPS)), rng.randrange(2)
    n_bad = 2 if level == 3 else 1
    while True:     # 毛病：前 n_bad 個造成掉點，其餘只是放著、觀眾沒走（看數據，不憑感覺）
        kinds = rng.sample(list(DROPS), n_bad + (level > 1))
        segs = _video(rng, kinds, "fav" if leak == "click" else "shop")
        got = _curve(rng, segs, kinds[:n_bad])
        if got:
            break
    mine, usual, drops = got
    t = {"drops": drops, "usual": usual, "leak": leak}
    art = index()
    pub = {"level": level, "edit": ["curve"] if level == 1 else ["curve", "steps", "plan"], "n_drop": n_bad, "total": len(mine) - 1, "curve": mine,
           "segs": [{"text": s["text"], "sec": s["sec"], "img": art[s["art"]]["f"], "cell": best_frame(RULE, art[s["art"]]["key"])} for s in segs]}
    if level < 3:
        pub["usual"] = usual
    else:
        pub["usual_at"] = [[k, round(usual[k])] for k in (3, 10, 20) if k < len(usual) - 3] + [[len(usual) - 1, round(usual[-1])]]
    pub["causes"], t["causes"] = _opts(rng, [({"text": v[0]}, k) for k, v in DROPS.items()], "c")
    fixes = [({"text": v[1]}, k) for k, v in DROPS.items()] + [({"text": DROPS[k][2]}, "half") for k in kinds[:n_bad]] + [({"text": VAGUE_FIX}, "vague")]
    pub["fixes"], t["fixes"] = _opts(rng, fixes, "f")
    pub["init"] = {"drops": [{"t": None, "cause": "", "fix": ""} for _ in range(n_bad)]}
    pub["spec"] = [f"找出 {n_bad} 处掉点：观众走得明显比平时快的地方。开头和结尾平时也会掉一些，不算", "原因：只看掉点那几秒的画面和台词，别处看着不顺眼、但观众没走的，先不动", "改法：说得出具体改哪里，而且能去掉这个原因"]
    if level == 1:
        return pub, t
    rows, x = _table(rng, level, leak)
    t.update(x, var=var)
    pub.update(rows=rows, me={"id": "me", "name": "这一条", "note": "", **x["me"]}, cols=COLS, steps=[{"id": k, "name": v[0], "n": v[1], "d": v[2]} for k, v in STEPS.items()], bases=BASES, low=LOW)
    if level == 3:      # 高手關不給算式
        for s in pub["steps"]:
            del s["n"], s["d"]
    pub["why"], t["why"] = _opts(rng, [({"text": v[0]}, [k, i]) for k, z in LEAKS.items() for i, v in enumerate(z)], "w")
    pub["proof"], t["proof"] = _opts(rng, [({"text": LEAKS[leak][var][1]}, 1)] + [({"text": n}, 0) for n in rng.sample(NOISE, 4 if level == 3 else 3)], "e")
    other = rng.choice([s for s in STEPS if s != leak])
    pub["cure"], t["cure"] = _opts(rng, [({"text": LEAKS[leak][i][2]}, [leak, i]) for i in (0, 1)] + [({"text": LEAKS[other][0][2]}, [other, 0])] + [({"text": b}, ["bad", i]) for i, b in enumerate(BAD_FIX)], "u")
    pub["plan"], t["plan"] = [], {}
    for k, (name, opts) in PLAN.items():
        names = [v[0] for v in STEPS.values()] + ["完播率"] if k == "metric" else opts
        good = STEPS[leak][0] if k == "metric" else opts[0]
        items, ans = _opts(rng, [({"text": o}, int(o == good)) for o in names], k[0])
        pub["plan"].append({"id": k, "name": name, "opts": items})
        t["plan"].update(ans)
    pub["init"].update(skip=[], base="", steps={k: "" for k in STEPS}, why="", proof="", cure="", gain=None, plan={k: "" for k in PLAN})
    pub["spec"] += [f"先定“平时水平”：选一个不会被个别视频带偏的算法。低于平时水平的 {LOW:.0%} 算偏低，三步里只有一步偏低"]
    if level == 3:
        pub["spec"] += ["发布不满 7 天、花钱投流的视频不能拿来比，先剔除；自然上热门的留着", "偏低的那一步：选出原因、能证明它的证据，以及只改这一处的改法",
                        "估算影响：这一步回到平时水平、其他不变，能多出几单（误差 10% 以内）", "验证办法：看对的数、条数够、有明确的达标线", "上面每一项都必须达标"]
        pub["strict"] = True
    else:
        pub["spec"] += ["偏低的那一步：选出原因、能证明它的证据，以及只改这一处的改法", "估算影响：这一步回到平时水平、其他不变，能多出几单（误差 10% 以内）。多出的单数＝下单数 × 平时 ÷ 这条 − 下单数",
                        "验证办法：看对的数、条数够、有明确的达标线", "证据、估算影响、验证办法这三项，最多一项不达标；其余必须做到"]
    return pub, t


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。"""
    num = lambda v, a, b: isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    has = lambda v, rows: isinstance(v, str) and (v == "" or any(x["id"] == v for x in rows))  # noqa: E731
    ds = ans.get("drops")
    if not (isinstance(ds, list) and len(ds) == pub["n_drop"]):
        return None
    for d in ds:
        if not (isinstance(d, dict) and has(d.get("cause"), pub["causes"]) and has(d.get("fix"), pub["fixes"])
                and (d.get("t") is None or num(d["t"], 0, pub["total"]) and float(d["t"] * 2).is_integer())):
            return None
    out = {"drops": [{k: d.get(k) for k in ("t", "cause", "fix")} for d in ds]}
    if pub["level"] == 1:
        return out
    sk, st, pl = ans.get("skip"), ans.get("steps"), ans.get("plan")
    ids = {r["id"] for r in pub["rows"]}
    if not (isinstance(sk, list) and all(isinstance(x, str) and x in ids for x in sk) and len(set(sk)) == len(sk) and len(sk) < len(ids)
            and ans.get("base") in ("", *(b[0] for b in BASES)) and isinstance(st, dict) and all(st.get(k) in ("", "low", "ok") for k in STEPS)
            and all(has(ans.get(k), pub[k]) for k in ("why", "proof", "cure")) and (ans.get("gain") is None or num(ans["gain"], 0, 1e6))
            and isinstance(pl, dict) and all(has(pl.get(p["id"]), p["opts"]) for p in pub["plan"])):
        return None
    return {**out, "skip": list(sk), "base": ans["base"], "steps": {k: st[k] for k in STEPS}, "gain": ans.get("gain"), "plan": {k: pl[k] for k in PLAN}, **{k: ans[k] for k in ("why", "proof", "cure")}}


def _hit(d: dict, t: float | None) -> bool:
    return t is not None and max(.5, d["a"] - 1) <= t <= d["b"] + 1


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    checks = []

    def add(name: str, bad: list[str], good: str, hard: bool = True) -> None:
        checks.append({"name": name, "ok": not bad, "hard": hard, "msg": "；".join(bad) or good})
    span = lambda d: f"第 {d['a']}～{d['b']} 秒"  # noqa: E731
    left = list(a["drops"])
    pair = []
    for d in t["drops"]:        # 每個掉點配一個標記，順序不限
        m = next((x for x in left if _hit(d, x["t"])), None)
        if m:
            left.remove(m)
        pair.append((d, m))
    fell = lambda d: f"{span(d)}从 {pub['curve'][d['a']]:.0f}% 掉到 {pub['curve'][d['b']]:.0f}%，平时只从 {t['usual'][d['a']]:.0f}% 到 {t['usual'][d['b']]:.0f}%"  # noqa: E731
    add("找到掉点", [f"漏了{fell(d)}" for d, m in pair if not m], "；".join(fell(d) for d, _ in pair))
    add("掉点的原因", [f"{span(d)}的原因是“{DROPS[d['kind']][0]}”" for d, m in pair if not m or t["causes"].get(m["cause"]) != d["kind"]], "和那几秒的画面、台词对得上")
    bad = []
    for d, m in pair:
        k = t["fixes"].get(m["fix"]) if m else None
        if k != d["kind"]:
            bad.append({"half": "只改了表面，原因还在", "vague": "没说具体改哪里", None: f"{span(d)}还没有选改法" if m else f"{span(d)}没有标出来"}.get(k, "改的不是这一处的问题") + f"。应当“{DROPS[d['kind']][1]}”")
    add("掉点的改法", bad, "去掉了观众离开的原因")
    if pub["level"] > 1:
        me, med, leak, name = t["me"], t["med"], t["leak"], STEPS[t["leak"]][0]
        if pub["level"] == 3:
            need = {r["id"] for r in pub["rows"] if r["note"] in ("只发了 1 天", "花钱投流")}
            more = [r["name"] for r in pub["rows"] if r["id"] in set(a["skip"]) - need]
            add("剔除不能比的视频", [f"{r['name']}（{r['note']}）要剔除" for r in pub["rows"] if r["id"] in need - set(a["skip"])] + ([f"{'、'.join(more)}可以拿来比，不该剔除"] if more else []), "发布天数不够和投流的都剔除了")
        trap = STEPS[t["trap"]][0]
        why = {"": "还没有选", "mean": f"平均数被上热门的那条拉高了，会把正常的{trap}误看成偏低", "max": "最高的一条是特例，不是平时水平", "last": "只看上一条，碰巧高低都会看错"}
        add("平时水平的算法", [] if a["base"] == "median" else [why[a["base"]] + "；应当用中位数"], "中位数不会被上热门的那条带偏")
        pct = lambda s: f"{STEPS[s][0]}这条 {rate(me, s):.1%}、平时 {med[s]:.1%}"  # noqa: E731
        bad = [pct(s) + ("，偏低" if s == leak else "，算正常") for s in STEPS if a["steps"][s] != ("low" if s == leak else "ok")]
        add("找出偏低的一步", bad, pct(leak) + "，只有平时的 " + f"{rate(me, leak) / med[leak]:.0%}")
        real = LEAKS[leak][t["var"]]
        w = t["why"].get(a["why"])
        add("偏低的原因", [] if w == [leak, t["var"]] else [("还没有选" if not w else f"这影响的是{STEPS[w[0]][0]}，不是{name}" if w[0] != leak else "没有任何数据或评论支持这个原因") + f"。应当是“{real[0]}”"], "原因和偏低的一步对得上")
        add("证据", [] if t["proof"].get(a["proof"]) else [("这条说明不了原因" if a["proof"] else "还没有选") + f"。能证明的是“{real[1]}”"], "证据直接指向原因", False)
        c = t["cure"].get(a["cure"])
        msg = "还没有选" if not c else ["没说具体改哪里", "一次全换，变好了也不知道是哪一处起作用", "原因没解决，投流只会让更多人在同一步离开"][c[1]] if c[0] == "bad" else "改的不是这个原因"
        add("偏低的改法", [] if c == [leak, t["var"]] else [f"{msg}。应当“{real[2]}”"], "只改这一处，改完看得出效果")
        g = t["gain"]
        ok = a["gain"] is not None and abs(a["gain"] - g) <= max(2, g * .1)
        calc = f"{me['order']} × {med[leak]:.1%} ÷ {rate(me, leak):.1%} − {me['order']} ≈ {g:.0f} 单"
        add("估算影响", [] if ok else [("还没有填" if a["gain"] is None else f"填了 {a['gain']:g} 单") + f"，算法是 {calc}"], calc, False)
        bad = [f"{p['name']}：应当“{next(o['text'] for o in p['opts'] if t['plan'][o['id']])}”" for p in pub["plan"] if not t["plan"].get(a["plan"][p["id"]])]
        add("验证办法", bad, "看对的数、条数够、达标线明确", False)
    n = sum(c["ok"] for c in checks)
    soft = sum(not c["ok"] for c in checks if not c["hard"])
    passed = all(c["ok"] for c in checks if c["hard"]) and soft <= (1 if pub["level"] == 2 else 0)
    return {"passed": passed, "score": round(100 * n / len(checks)), "checks": checks,
            "recap": {"curve": pub["curve"], "usual": t["usual"], "segs": pub["segs"], "mine": [d["t"] for d in a["drops"] if d["t"] is not None],
                      "drops": [{"a": d["a"], "b": d["b"], "cause": DROPS[d["kind"]][0], "fix": DROPS[d["kind"]][1]} for d in t["drops"]],
                      "steps": [{"name": v[0], "me": round(100 * rate(t["me"], k), 1), "usual": round(100 * t["med"][k], 1), "low": k == t["leak"]} for k, v in STEPS.items()] if pub["level"] > 1 else []}}


# ---------------- 參考答案 ----------------

def ref(pub: dict, t: dict) -> dict:
    """參考做法：測試和走查用。"""
    pick = lambda group, v: next(i for i, x in t[group].items() if x == v)  # noqa: E731
    out = {"drops": [{"t": d["a"] + 1.0, "cause": pick("causes", d["kind"]), "fix": pick("fixes", d["kind"])} for d in t["drops"]]}
    if pub["level"] == 1:
        return out
    real = [t["leak"], t["var"]]
    return {**out, "skip": [r["id"] for r in pub["rows"] if pub["level"] == 3 and r["note"] in ("只发了 1 天", "花钱投流")], "base": "median", "steps": {k: "low" if k == t["leak"] else "ok" for k in STEPS},
            "why": pick("why", real), "proof": pick("proof", 1), "cure": pick("cure", real), "gain": round(t["gain"]),
            "plan": {p["id"]: next(o["id"] for o in p["opts"] if t["plan"][o["id"]]) for p in pub["plan"]}}
