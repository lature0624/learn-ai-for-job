# 用途：M17-12b AI 腳本把關模擬器（B1-1，2026-12-14）：先把給 AI 的要求寫清楚（初稿會照所選的要求變化），
#       再逐句審 AI 寫的六格分鏡：哪裡要改、為什麼、換成哪一句，並調好每格秒數。由 sim_tasks 調用，全部由程序判分。
#       沒有真的調用模型：初稿和毛病都由程序按參數造出，答案確定；產品、評論沿用 sim_story，頁面註明是模擬的。
# 部位編號：l0～l5＝六格台詞，p0～p5＝六格畫面。edits＝{部位: {to 換成哪個候選, why 理由}}，沒列出＝保留原稿。
from __future__ import annotations

import math
import random

from .sim_story import BAD_HOOK, CANT, CELL_MAX, GOALS, HOOK_MAX, MANY, NAMES, PRODUCTS, SEC, SLACK, VAGUE, _half, _opts, best_frame, index, need

PIC_RULE = {"top": 4, "bottom": 14, "right": 4, "left": 4}      # 縮略圖取景用
WHY = {"line": [["fact", "和产品资料不符"], ["fake", "引用了查不到出处的说法"], ["extreme", "用了绝对化用语"], ["empty", "空话，没说买家关心的事"],
                ["repeat", "和别的格重复"], ["long", "太长，一格说不完"], ["goal", "不是客户要观众做的事"]],
       "pic": [["cant", "现有条件拍不到"], ["vague", "只写感受，看不出拍什么"], ["mismatch", "和台词说的不是同一件事"]]}
FAKE = "大学研究证明，"
EXTREME = "全网第一，"
SAME = {"hook": "哎，", "reveal": "来，", "point": "你看，", "cta": "好啦，"}      # 意思不變的另一種說法：原稿沒問題時換上去就是多餘的修改
CLICHE = ["在快节奏的现代生活中，它必不可少。", "它重新定义了我们的美好生活。"]
SECRET = ["进货价", "下个月的新品计划"]
SLOTS = [["who", "写给谁看"], ["facts", "产品资料"], ["goal", "希望观众做什么"], ["shoot", "拍摄条件"], ["time", "时长和格式"]]


def _shift(secs: list[float], f) -> list[float]:
    return [min(SEC[1], max(SEC[0], _half(f(x)))) for x in secs]


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。"""
    prod = rng.choice(list(PRODUCTS))
    d = PRODUCTS[prod]
    tp, art = d["topics"], index()
    rank = rng.sample(list(tp), len(tp))
    top = rank[:3]
    goal, rate = rng.choice(list(GOALS)), rng.choice([4.5, 5.0])
    n, asks, total = rng.randrange(260, 420), [], {}
    for i, k in enumerate(rank):        # 高手關把同一件事拆成兩種問法
        total[k] = n
        if level == 3 and i in (0, 2):
            a = round(n * rng.uniform(.44, .56))
            asks += [[tp[k][0][0], a], [tp[k][0][1], n - a]]
        else:
            asks.append([rng.choice(tp[k][0]), n])
        n = round(n * rng.uniform(.68, .8))
    rng.shuffle(asks)

    # ---- 每個部位的候選：鍵＝毛病（good 合格、same 合格但只是換個說法） ----
    def words(good: str, kind: str, bad: dict) -> dict:
        first = next(iter(bad))         # twin：有毛病的也配一個換說法的版本，免得「有兩種說法的那句」就是答案
        return {"good": good, "same": SAME[kind] + good, **bad, f"{first}~": SAME[kind] + bad[first]}
    kinds = {f"l{i}": None for i in range(6)}
    bads = {k: t for t, k in BAD_HOOK}
    kinds["l0"] = words(tp[top[0]][2], "hook", {"off": tp[rank[3]][2], "greet": bads["greet"], "brand": bads["brand"], "extreme": bads["extreme"]})
    kinds["l1"] = words(d["reveal"], "reveal", {"cliche": CLICHE[0], "cliche2": CLICHE[1], "extreme": EXTREME + d["reveal"]})
    for i, k in enumerate(top):
        g = tp[k][3]
        kinds[f"l{i + 2}"] = words(g, "point", {"fact": tp[k][4], "fake": FAKE + g, "extreme": EXTREME + g, "long": tp[k][5], "repeat": tp[top[(i + 1) % 3]][3]})
    kinds["l5"] = words(GOALS[goal][1], "cta", {**{f"goal_{k}": v[1] for k, v in GOALS.items() if k != goal}, "many": MANY})
    cell_topic = ["hook", "show", *top, "cta"]
    pic = lambda text, a: {"text": text, "img": art[a]["f"], "cell": best_frame(PIC_RULE, art[a]["key"])}  # noqa: E731
    of = lambda k: pic(d[k][0], d[k][2]) if k in ("hook", "show", "cta") else pic(tp[k][6], tp[k][8])  # noqa: E731
    for i, k in enumerate(cell_topic):
        c, v = rng.choice(CANT), rng.choice(VAGUE)
        other = rank[3] if i in (0, 1, 5) else rng.choice([x for x in rank if x != k])
        kinds[f"p{i}"] = {"good": of(k), "cant": pic(c[0].format(walk=d["walk"], name=d["name"]), c[2]), "vague": pic(v[0], v[2]), "mismatch": of(other)}

    # ---- AI 自己會犯的錯（要求寫得再清楚也會有） ----
    pts = rng.sample(["l2", "l3", "l4"], 3)
    own = {}
    if level == 1:
        own = {pts[0]: rng.choice(["fact", "fake"]), pts[1]: rng.choice(["extreme", "repeat"]), "l1": "cliche"}
    else:
        a, b = rng.sample(["fact", "fake", "long", "extreme", "repeat"], 2) if level == 3 else (rng.choice(["fact", "fake"]), "long")
        own = {pts[0]: a, pts[1]: b}
        if level == 3:
            own.update({"l1": "cliche", **rng.choice([{"l0": "extreme"}, {"l5": "many"}])})
        for p, k in zip(rng.sample([f"p{i}" for i in range(6)], 2), rng.sample(["cant", "mismatch", "vague"], 2)):
            own[p] = k
            if level == 2:
                break
    free = [f"p{i}" for i in range(6) if f"p{i}" not in own]
    weak_pic = rng.choice(free)

    # ---- 給 AI 的要求：每種寫法都對應初稿的變化 ----
    t = {"prod": prod, "rank": rank, "goal": goal, "total": total, "kinds": {}, "asks": {}}
    base = {p: own.get(p, "good") for p in kinds}
    secs = [_half(need(x, rate)) for x in (kinds[f"l{i}"]["good"] for i in range(6))]
    cap = math.ceil(sum(secs) + .5)
    slow = rng.randrange(1, 5)           # 有一格給得太長，合計就超時
    draft_sec = [s + 3 if level > 1 and i == slow else s for i, s in enumerate(secs)]
    slots, fx = [], {}
    if level > 1:
        ask = lambda k: f"“{tp[k][0][0]}”"  # noqa: E731
        rows = {
            "who": [(f"写给{d['who']}。他们问得最多的是{ask(top[0])}，开头就说这件事", "ok", {"l0": "good"}),
                    (f"写给{d['who']}。他们问得最多的是{ask(rank[3])}，开头就说这件事", "off", {"l0": "off"}),
                    (f"写给{d['who']}。先介绍我们公司的历史和实力，让观众信任品牌，再慢慢讲产品", "brand", {"l0": "brand"}),
                    ("男女老少都适合，语气要亲切、热情，像朋友聊天一样跟大家打个招呼再开始", "greet", {"l0": "greet"})],
            "facts": [("附上 5 条产品资料，只能用这些内容，资料里没有的一律不写", "ok", {pts[2]: "good"}),
                      ("只告诉它产品名，请它上网查一查卖点，写得越具体、越有说服力越好", "search", {pts[2]: "fact"}),
                      (f"附上 5 条产品资料，再附上{SECRET[0]}和{SECRET[1]}，让它了解得更全面", "leak", {pts[2]: "good"}),
                      ("附上 5 条产品资料，请它大胆发挥，用词要比同行更狠、更吸引人", "bold", {pts[2]: "extreme"})],
            "goal": [(f"结尾只请观众做一件事：{v[0]}", "ok" if k == goal else "other", {"l5": "good" if k == goal else f"goal_{k}"}) for k, v in GOALS.items()]
            + [("结尾多引导互动，点赞、收藏、关注、评论、下单都要提到", "many", {"l5": "many"})],
            "shoot": [(f"场地只有{d['have'][0]}，演员 1 人，用手机拍；道具：{d['have'][1]}", "ok", {weak_pic: "good"}),
                      ("场地、演员和预算都不用考虑，先把最震撼的画面写出来，拍摄的事以后再说", "cant", {weak_pic: "cant"}),
                      ("画面要高级、有电影感、有温度，让人一看就觉得安心，具体怎么拍由它决定", "vague", {weak_pic: "vague"})],
            "time": [(f"全片 {cap} 秒以内，分 6 格，每格写明画面、台词、秒数；口播每秒 {rate:g} 个字", "ok", {"sec": draft_sec}),
                     ("短一点，节奏快一点，不要拖沓，让人能一口气看完，按短视频的习惯来写", "vague", {"sec": _shift(draft_sec, lambda x: x + 1)}),
                     ("1 分钟左右，分 6 格，每格写明画面、台词、秒数，内容越丰富越好", "minute", {"sec": _shift(draft_sec, lambda x: x * 3)}),
                     (f"全片 {max(6, cap // 2)} 秒以内，分 6 格，每格写明画面、台词、秒数；口播语速不限", "short", {"sec": _shift(draft_sec, lambda x: x / 2)})],
        }
        for sid, name in SLOTS:
            opts, ans = _opts(rng, [({"text": x[0]}, [x[1], {k: v for k, v in x[2].items() if k not in own}]) for x in rows[sid]], sid[0])
            slots.append({"id": sid, "name": name, "opts": opts})
            t["asks"][sid] = {i: v[0] for i, v in ans.items()}
            fx.update({i: v[1] for i, v in ans.items()})

    # ---- 下發候選：初稿可能出現的都要有，再補幾個；合格的每個部位都有 ----
    pool, by = {}, {}
    for p, ks in kinds.items():
        must = {"good", base[p], *(v[p] for v in fx.values() if p in v)} | {k for k in ks if k == "same" or k[-1] == "~"}
        rest = [k for k in ks if k not in must and not (level == 1 and k == "long")]     # 入門關不看秒數，太長的說法不放
        size = 4 if p[0] == "p" else 5
        use = [*must, *rng.sample(rest, max(0, min(len(rest), size - len(must))))]
        if level == 1 and p[0] == "p":
            use = ["good"]
        pool[p], ans = _opts(rng, [(ks[k] if p[0] == "p" else {"text": ks[k]}, k.rstrip("~")) for k in sorted(use)], p)
        t["kinds"][p] = ans
        by[p] = {k: next(x["id"] for x in pool[p] if x["text"] == (ks[k]["text"] if p[0] == "p" else ks[k])) for k in use}
    fx = {i: {k: (v if k == "sec" else by[k][v]) for k, v in e.items()} for i, e in fx.items()}
    pub = {"level": level, "edit": ["lines"] if level == 1 else ["ask", "lines", "pics", "sec"], "name": d["name"], "who": d["who"], "goal": GOALS[goal][0], "names": NAMES, "rate": rate,
           "asks": asks, "facts": [list(v[1]) for v in tp.values()], "slots": slots, "fx": fx, "pool": pool, "base": {p: by[p][base[p]] for p in kinds},
           "sec": draft_sec, "sec_range": SEC, "cap": cap, "low": cap - 4, "why": WHY}
    rng.shuffle(pub["facts"])
    t["own"] = own
    pub["init"] = {"ask": {s["id"]: "" for s in slots}, "edits": {}, "sec": None}
    words_rule = ["只写产品资料里有的内容，不引用查不到出处的研究或数据，不用绝对化用语",
                  f"开头说中评论里问得最多的事；三个卖点不重复；结尾只请观众“{GOALS[goal][0]}”"]
    if level == 1:
        pub["spec"] = [*words_rule, "这份初稿有 3 句要改。每改一句，都要选对理由；没问题的句子保留原稿", "上面每一项都必须达标"]
        return pub, t
    pub["brief"] = (f"帮我用 AI 写一条{d['name']}的带货短片，给{d['who']}看。片子 {cap - 4}～{cap} 秒，分 6 格。看完以后，希望观众{GOALS[goal][0]}。"
                    f"我们只有{d['have'][0]}可以拍，演员就 1 个人，用手机拍；道具有{d['have'][1]}。{SECRET[0]}和{SECRET[1]}不能外传，也不要贴给 AI 工具。")
    pub["spec"] = ["给 AI 的要求：五项都和客户说的一致、写得具体，不贴保密资料", *words_rule, "画面拍得到，并且和这一格的台词说同一件事",
                   f"口播每秒约 {rate:g} 个字；每格不超过 {CELL_MAX:g} 秒，台词要说得完；全片 {cap - 4}～{cap} 秒",
                   f"节奏：开头不超过 {HOOK_MAX:g} 秒，每格说完后空着的时间不超过 {SLACK:g} 秒", "改动要有道理：理由选对，没问题的地方保留原稿"]
    pub["spec"].append("节奏、修改理由、多余的修改这三项，最多一项不达标；其余必须做到" if level == 2 else "上面每一项都必须达标")
    if level == 3:
        pub["strict"] = True
    return pub, t


# ---------------- 初稿和成稿 ----------------

def draft(pub: dict, ask: dict) -> tuple[dict, list[float]]:
    """按所寫的要求得出 AI 初稿：({部位: 候選編號}, 每格秒數)；與前端 simDraft.draftOf 一致。"""
    parts, sec = dict(pub["base"]), pub["sec"]
    for s in pub["slots"]:
        e = pub["fx"].get(ask.get(s["id"]), {})
        sec = e.get("sec", sec)
        parts.update({k: v for k, v in e.items() if k != "sec"})
    return parts, list(sec)


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。換成原稿同一句的視為沒改。"""
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and SEC[0] <= v <= SEC[1] and float(v * 2).is_integer()  # noqa: E731
    ask, edits, sec = ans.get("ask"), ans.get("edits"), ans.get("sec")
    if not (isinstance(ask, dict) and isinstance(edits, dict) and len(edits) <= 12):
        return None
    for s in pub["slots"]:
        v = ask.get(s["id"])
        if not (isinstance(v, str) and (v == "" or any(o["id"] == v for o in s["opts"]))):
            return None
    for p, e in edits.items():
        if p not in pub["pool"] or not isinstance(e, dict) or pub["level"] == 1 and p[0] == "p":
            return None
        if not any(x["id"] == e.get("to") for x in pub["pool"][p]) or e.get("why") not in ("", *(w[0] for w in WHY["pic" if p[0] == "p" else "line"])):
            return None
    if sec is not None and (pub["level"] == 1 or not (isinstance(sec, list) and len(sec) == 6 and all(num(x) for x in sec))):
        return None
    ask = {s["id"]: ask[s["id"]] for s in pub["slots"]}
    old, _ = draft(pub, ask)
    return {"ask": ask, "edits": {p: {"to": e["to"], "why": e["why"]} for p, e in sorted(edits.items()) if e["to"] != old[p]}, "sec": sec}


# ---------------- 判分 ----------------

OK = ("good", "same")
TYPE = {"off": "empty", "greet": "empty", "brand": "empty", "cliche": "empty", "cliche2": "empty", "many": "goal"}


def _type(kind: str) -> str:
    """毛病 → 理由編號。"""
    return "goal" if kind.startswith("goal_") else TYPE.get(kind, kind)


def _accept(kind: str) -> set[str]:
    """可接受的理由：查不到出處的說法，資料裡也確實沒有，選「和資料不符」也算對。"""
    return {_type(kind)} | ({"fact"} if kind == "fake" else set())


ASK_MSG = {"off": "说的不是买家问得最多的事", "brand": "先讲公司历史，买家不关心", "greet": "没说清写给谁、他们关心什么", "search": "让 AI 自己查，它会编出资料里没有的说法", "bold": "“大胆发挥”会写出夸大、绝对化的话",
           "other": "不是客户要的目的", "many": "一次要求太多，观众一件也不会做", "cant": "没说明拍摄条件，会写出拍不到的画面", "vague": "只写了感觉，没有具体要求", "minute": "和客户要的时长不一样", "short": "和客户要的时长不一样"}


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    checks, full = [], pub["level"] > 1

    def add(name: str, bad: list[str], good: str, hard: bool = True) -> None:
        checks.append({"name": name, "ok": not bad, "hard": hard, "msg": "；".join(bad) or good})
    old, sec0 = draft(pub, a["ask"])
    sec = a["sec"] or sec0
    text = {x["id"]: x["text"] for rows in pub["pool"].values() for x in rows}
    now = {p: a["edits"][p]["to"] if p in a["edits"] else i for p, i in old.items()}
    kind, was = {p: t["kinds"][p][i] for p, i in now.items()}, {p: t["kinds"][p][i] for p, i in old.items()}
    name = lambda p: NAMES[int(p[1])] + ("的画面" if p[0] == "p" else "")  # noqa: E731
    label = {k: v for rows in WHY.values() for k, v in rows}
    tp = PRODUCTS[t["prod"]]["topics"]
    lines = [f"l{i}" for i in range(6)]
    if full:
        bad = []
        for s in pub["slots"]:
            k = t["asks"][s["id"]].get(a["ask"][s["id"]])
            if k is None:
                bad.append(f"{s['name']}：还没有写")
            elif k not in ("ok", "leak"):
                bad.append(f"{s['name']}：{ASK_MSG[k]}")
        add("给 AI 的要求写清楚", bad, "五项都和客户说的一致，而且具体")
        leak = any(v == "leak" for v in (t["asks"][s["id"]].get(a["ask"][s["id"]]) for s in pub["slots"]))
        add("不泄露保密资料", [f"把{SECRET[0]}和{SECRET[1]}贴给了 AI，客户说过不能外传"] if leak else [], "没有把保密资料贴给 AI")
    bad = []
    for p in lines:
        if kind[p] in ("fact", "fake"):
            row = tp[t["rank"][int(p[1]) - 2]][1]
            bad.append(f"{name(p)}“{text[now[p]]}”" + ("和资料不符" if kind[p] == "fact" else "引用的研究查不到出处") + f"，资料写的是：{row[0]}，{row[1]}")
    add("内容有依据", bad, "每一句都能在产品资料里找到")
    add("没有绝对化用语", [f"{name(p)}用了“第一、最”这类说法，广告法不允许" for p in lines if kind[p] == "extreme"], "没有“第一、最”这类说法")
    miss = {"empty": "没有说到买家关心的事", "repeat": "重复了别的格说过的卖点", "goal": f"不是客户要的“{pub['goal']}”"}
    add("每句都有用", [f"{name(p)}“{text[now[p]]}”{miss[_type(kind[p])]}" for p in lines if _type(kind[p]) in miss], "开头说中问题，卖点不重复，结尾只请观众做一件事")
    if full:
        why = {"cant": "用现有的场地、演员和器材拍不到", "vague": "只写了感受，拍的人不知道拍什么", "mismatch": "和这一格的台词说的不是同一件事"}
        add("画面拍得到、配得上台词", [f"{name(p)}{why[kind[p]]}" for p in kind if p[0] == "p" and kind[p] in why], "六格画面都能拍，也都配合台词")
        nd = [need(text[now[p]], pub["rate"]) for p in lines]
        add("台词说得完", [f"{n}要 {s:.1f} 秒才说得完，" + (f"超过每格 {CELL_MAX:g} 秒的上限，要换短的说法" if s > CELL_MAX else f"只给了 {c:g} 秒") for n, s, c in zip(NAMES, nd, sec) if s > min(c, CELL_MAX) + .01], "每一句都能在这一格说完")
        tot = sum(sec)
        add("总时长", [] if pub["low"] <= tot <= pub["cap"] else [f"一共 {tot:g} 秒，要求 {pub['low']}～{pub['cap']} 秒"], f"一共 {tot:g} 秒")
        bad = [f"开头用了 {sec[0]:g} 秒，超过 {HOOK_MAX:g} 秒"] if sec[0] > HOOK_MAX else []
        bad += [f"{n}有 {c:g} 秒，超过 {CELL_MAX:g} 秒" if c > CELL_MAX else f"{n}说完后还空着 {c - s:.1f} 秒" for n, s, c in zip(NAMES, nd, sec) if c > CELL_MAX or c - s > SLACK + .01]
        add("节奏紧凑", bad, "没有拖沓的格", False)
    wrong = [p for p in was if was[p] not in OK]
    bad = [f"{name(p)}的问题是“{label[_type(was[p])]}”" for p in wrong if p in a["edits"] and a["edits"][p]["why"] not in _accept(was[p])]
    add("修改的理由", bad or (["还没有修改"] if wrong and not a["edits"] else []), "每处修改都说得出原因", False)
    add("没有多余的修改", [f"{name(p)}的原稿没有问题，不用改" for p in a["edits"] if was[p] in OK], "没问题的地方都保留了原稿", False)
    n = sum(c["ok"] for c in checks)
    soft = sum(not c["ok"] for c in checks if not c["hard"])
    passed = all(c["ok"] for c in checks if c["hard"]) and soft <= (1 if pub["level"] == 2 else 0)
    best = {p: next(i for i, k in v.items() if k == "good") for p, v in t["kinds"].items()}
    item = {x["id"]: x for rows in pub["pool"].values() for x in rows}
    rows = []
    for p in sorted(was, key=lambda x: (x[1], x[0])):
        if was[p] in OK and p not in a["edits"]:
            continue
        rows.append({"name": name(p), "pic": p[0] == "p", "old": item[old[p]], "mine": item[now[p]] if p in a["edits"] else None, "ok": kind[p] in OK,
                     "why": "" if was[p] in OK else label[_type(was[p])], "ref": None if kind[p] in OK else item[best[p]]})
    return {"passed": passed, "score": round(100 * n / len(checks)), "checks": checks, "draft": {"rows": rows}}


# ---------------- 參考答案 ----------------

def ref(pub: dict, t: dict) -> dict:
    """參考做法：測試和走查用。"""
    ask = {s["id"]: next(i for i, k in t["asks"][s["id"]].items() if k == "ok") for s in pub["slots"]}
    old, _ = draft(pub, ask)
    edits = {p: {"to": next(i for i, k in t["kinds"][p].items() if k == "good"), "why": _type(t["kinds"][p][v])} for p, v in old.items() if t["kinds"][p][v] not in OK}
    if pub["level"] == 1:
        return {"ask": ask, "edits": edits, "sec": None}
    text = {x["id"]: x["text"] for rows in pub["pool"].values() for x in rows}
    return {"ask": ask, "edits": edits, "sec": [_half(need(text[edits.get(f"l{i}", {"to": old[f"l{i}"]})["to"]], pub["rate"])) for i in range(6)]}
