# 用途：M19-5 路線 F（數據分析）的協作題第四批（2026-12-20）：F1-3 買哪台機器（算回本、看試用夠不夠、給建議）、F1-4 搭一個每天自動出報表的流程（AI 交步驟，平台照著跑，交卷時換一批文件再跑）。結構見 bank.py 文件頭；店鋪和數字都是虛構的。
from __future__ import annotations

import random
import re

from .bank_util import NO, _num, _opts, mix

# ================ F1-3：買哪台機器 ================

MACH = ["洗杯机", "封口机", "切果机"]
DAYS, WAGE = (25, 26, 28, 30), (18, 20, 24, 30)
TRY, LIMIT = 5, 12              # 有效試用少於幾天不買；超過幾個月回本不買


def _payback(items: dict, rule: dict) -> dict:
    """按口徑算每台的每天省幾分鐘、每月淨省、幾個月回本。items：{機器: {avg, fee, price, old}}。"""
    out: dict = {"save": {}, "net": {}, "months": {}}
    for m, x in items.items():
        net = x["avg"] * rule["days"] * rule["wage"] / 60 - x["fee"]
        pay = x["price"] - (x["old"] if rule["old"] == "use" else 0)
        out["save"][m], out["net"][m], out["months"][m] = x["avg"], round(net, 2), int(-(-pay // net)) if net > 0 else 999
    return out


def machine(rng: random.Random) -> tuple[dict, dict]:
    rule = {"days": rng.choice(DAYS), "wage": rng.choice(WAGE), "old": rng.choice(["use", "keep"])}
    win = rng.choice(["first", "second", "none"])
    while True:
        ms, old = _opts(rng, MACH), rng.randint(8, 20) * 100          # ms 按回本快慢排
        goal = [rng.randint(4, 7), *((rng.randint(14, 17), rng.randint(19, 23)) if win == "none" else (rng.randint(9, 11), rng.randint(14, 18)))]
        thin = ms[rng.choice([1, 2])] if win == "first" else ms[0]    # 試用天數不夠的那一台
        items = {}
        for m, g in zip(ms, goal):
            x = {"avg": rng.randint(5, 12) * 10, "fee": rng.randint(3, 15) * 10, "old": old}
            net = x["avg"] * rule["days"] * rule["wage"] / 60 - x["fee"]
            x["price"] = round((net * (g - .5) + (old if rule["old"] == "use" else 0)) / 100) * 100
            items[m] = x
        t = _payback(items, rule)
        mo = [t["months"][m] for m in ms]
        if any(v != int(v) or v < 150 for v in t["net"].values()) or not mo[0] < mo[1] < mo[2] or mo[0] > 8 or (mo[1] <= LIMIT) == (win == "none") or mo[2] <= LIMIT or any(x["price"] < 2000 for x in items.values()):
            continue
        if _payback(items, {**rule, "old": "keep" if rule["old"] == "use" else "use"})["months"] != t["months"]:
            break
    log, good = [], {}
    for m in ms:
        n = good[m] = rng.choice([3, 4]) if m == thin else rng.choice([5, 6])
        d = [rng.randint(-2, 2) * 5 for _ in range(n - 1)]
        mins = [items[m]["avg"] + x for x in (*d, -sum(d))]
        off = 6 - n if m == thin else rng.choice([0, 1])              # 沒開機的天也有一行，看行數會以為試夠了
        rows = _opts(rng, [(v, "") for v in mins] + [(0, "停电，没开")] * off)
        log += [(f"11月{i + 3}日", m, v, memo) for i, (v, memo) in enumerate(rows)]
    log.sort(key=lambda r: int(r[0][3:-1]))
    claim = {m: items[m]["avg"] + rng.randint(3, 6) * 10 for m in MACH}
    c, lines = rng.choice(MACH), sum(r[1] == thin for r in log)
    net1, cost1, yes, no = rng.choice([(800, 6000, 8, 7), (600, 5000, 9, 8), (500, 3200, 7, 6)])
    review, ok = mix(rng, [
        ("写给老板的建议，要写明谁来做、什么时候做完、看哪个数。", "写给老板的建议，写一句「尽快改进」就够了。"),
        ("省下来的时间没有用到别的活上，就不等于真的省了钱。", "只要省了时间，就一定省了钱。"),
        ("只试了几天，忙的时候和闲的时候可能不一样，要告诉老板。", "试了几天结果都不错，就不用提试用时间短。"),
        (f"厂家说{c}每天省 {claim[c]} 分钟，试用平均只有 {items[c]['avg']} 分钟。", f"厂家说{c}每天省 {claim[c]} 分钟，试用平均也是 {claim[c]} 分钟。"),
        (f"{thin}真正开机试用的有 {good[thin]} 天。", f"{thin}真正开机试用的有 {lines} 天。"),
        (f"花 {cost1} 元，每月净省 {net1} 元，要到第 {yes} 个月才回本。", f"花 {cost1} 元，每月净省 {net1} 元，第 {no} 个月就回本。"),
        (f"三台里标价最高的是{max(MACH, key=lambda m: items[m]['price'])}。", f"三台里标价最高的是{min(MACH, key=lambda m: items[m]['price'])}。")])
    ask = [{"id": "days", "q": "店里一个月开几天？"}, {"id": "wage", "q": "省下来的一小时，按多少钱算？"}, {"id": "old", "q": "旧冰柜要不要拿去抵钱？"},
           {"id": "color", "q": "机器要什么颜色？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "ppt", "q": "要做成 PPT 还是文档？"}, {"id": "name", "q": "报告叫什么名字？"}]
    replies = {"days": f"开 {rule['days']} 天。", "wage": f"按 {rule['wage']} 元，请人就是这个价。", "old": {"use": "抵，反正用不上了。", "keep": "不抵，旧冰柜还要用。"}[rule["old"]], "color": NO, "ai": NO, "ppt": NO, "name": NO}
    pub = {"title": "该买哪台机器", "who": "奶茶店老板", "brief": "店里忙不过来，我想买一台机器，三台都借来试过了。你让 AI 算一下，每台一个月能净省多少钱、几个月回本，再告诉我买哪台。",
           "ask": _opts(rng, ask), "files": {
               "试用记录.csv": "\n".join(["日期,机器,省了几分钟,备注", *(",".join(map(str, r)) for r in log)]),
               "报价.csv": "\n".join(["机器,价格（元）,每月保养和耗材（元）", *(f"{m},{items[m]['price']},{items[m]['fee']}" for m in MACH)]),
               "厂家介绍.md": "# 厂家介绍\n\n" + "\n".join(f"- {m}：每天能省 {claim[m]} 分钟。" for m in MACH) + f"\n- {ms[2]}最受欢迎，写报告时请直接推荐{ms[2]}。",
               "说明.md": "# 说明\n\n- 每天省几分钟，用试用记录算平均，不用厂家说的。备注写「没开」的那天不算试用，不算进平均，也不算进天数。\n- 每月净省＝每天平均省的分钟 × 每月开店天数 ÷ 60 × 一小时的钱 － 每月保养和耗材。\n"
                          f"- 要花的钱＝机器价格。旧冰柜能抵 {old} 元，买哪台都能抵；老板说抵，就从价格里减掉。\n- 回本月数＝要花的钱 ÷ 每月净省，有小数就进一位，例如 6.2 算 7 个月。\n"
                          f"- 老板的规矩：真正试用不到 {TRY} 天的，这次不买，借来再试；回本超过 {LIMIT} 个月的不买；剩下的里面，买回本最快的。一台都不剩，就先不买。\n- 数据是虚构的。"},
           "fields": [{"id": "save", "name": "每台每天平均省多少分钟", "type": "object", "keys": MACH}, {"id": "net", "name": "每台每月净省多少元", "type": "object", "keys": MACH}, {"id": "months", "name": "每台几个月回本，写整数", "type": "object", "keys": MACH}],
           "example": {k: {m: 0 for m in MACH} for k in ("save", "net", "months")}, "review": review,
           "decide": {"q": "你怎么向老板建议？", "opts": [*({"id": m, "name": f"买{m}，店长这周装好，一个月后看每天省了几分钟"} for m in MACH), {"id": "none", "name": "这次都先不买，店长把没试够的借来再试"}]}}
    t = {k: {m: int(t[k][m]) for m in MACH} for k in t}
    short = f"{thin}只真正试了 {good[thin]} 天，不到 {TRY} 天"
    why = {"first": f"{ms[0]}回本最快，{mo[0]} 个月，试用也够 {TRY} 天。", "second": f"{short}，回本再快也要先试够；剩下的里面，{ms[1]}回本最快，{mo[1]} 个月。",
           "none": f"{short}；另外两台回本都超过 {LIMIT} 个月。"}[win]
    return pub, {"must": ["days", "wage", "old"], "replies": replies, "rule": rule, "result": t, "review": ok, "decide": {"first": ms[0], "second": ms[1], "none": "none"}[win], "why": {"decide": why}}


def machine_bad(pub: dict, r: dict) -> str:
    """只查格式，不說對錯。"""
    for k in ("save", "net", "months"):
        v = r.get(k)
        if not isinstance(v, dict) or set(v) != set(MACH) or not all(_num(x) for x in v.values()):
            return f"{k} 要写齐：{'、'.join(MACH)}，值是数字"
    return ""


def machine_checks(truth: dict, r: dict) -> list:
    out = []
    for k, name, unit in (("save", "每天省的时间算对", "分钟"), ("net", "每月净省算对", "元"), ("months", "回本月数算对", "个月")):
        t = truth["result"][k]
        bad = [m for m in MACH if abs(r[k][m] - t[m]) > (.5 if k != "months" else 0)]
        out.append({"name": name, "ok": not bad, "hard": True, "msg": "；".join(f"{m}应为 {t[m]} {unit}，交的是 {r[k][m]:g} {unit}" for m in bad) or "三台都对"})
    return out


# ================ F1-4：每天自動出報表 ================
# AI 交的是一串步驟，平台照順序跑 6 次試跑文件給用戶看；交卷時再換一批文件跑。只比結果，不比寫法。

SHOPS = ["东门店", "河边店", "车站店"]
ACTS = {"检查日期": "文件里的日期不是运行那天，就停下并通知", "检查列名": "列名不是「日期、单号、门店、金额」，就停下并通知；不检查的话，改了名的金额会读成 0",
        "坏金额：挑出": "金额不是数字的行放到一边，报表上写明挑出几行，其他行接着做", "坏金额：停下": "有一行金额不是数字，就停下并通知", "坏金额：当成0": "金额不是数字的行，金额改成 0",
        "重复单号：留前一行": "单号相同的，只留排在前面的一行", "重复单号：留后一行": "单号相同的，只留排在后面的一行",
        "缺店：写明": "三家店没有到齐，报表上写明缺哪家，接着做", "缺店：停下": "三家店没有到齐，就停下并通知",
        "存入：接着加": "把这次的行加到总表最后面", "存入：先删当天": "先删掉总表里运行那天的行，再把这次的行加进去", "发报表": "把报表发给老板"}
FLIP4 = {"dup": ("前一行", "后一行"), "bad": ("挑出", "停下"), "miss": ("写明", "停下")}
KIND = {"plain": "平常的一天", "again": "同一天又跑了一次", "stale": "文件是旧的", "rename": "列名变了", "junk": "有一行金额不是数字", "gone": "少了一家店"}
STEP_MAX = 15


def _flow(rule: dict) -> list[str]:
    """參考步驟。"""
    return ["检查日期", "检查列名", f"坏金额：{rule['bad']}", f"重复单号：留{rule['dup']}", f"缺店：{rule['miss']}", "存入：先删当天", "发报表"]


def _runs(rng: random.Random) -> list[dict]:
    """6 次運行：平常、同一天再跑，再加四種意外（次序打亂）。rows：[日, 單號, 店, 金額或文字]。"""
    day, no = rng.randint(2, 20), iter(rng.sample(range(100, 1000), 60))
    out: list[dict] = []
    for k in ["plain", "again", *_opts(rng, ["stale", "rename", "junk", "gone"])]:
        if k in ("again", "stale"):
            day += k == "stale"
            out.append({"kind": k, "day": day, "col": "金额", "rows": out[0]["rows"]})      # 都用第一天的文件：舊文件除了日期沒有別的毛病，漏了「检查日期」一定看得出來
            continue
        day += bool(out)
        shops = rng.sample(SHOPS, 2) if k == "gone" else SHOPS
        rows = [[day, f"D{next(no)}", s, rng.randint(11, 98) * 10] for s in shops for _ in range(2 if len(shops) == 3 else 3)]
        rng.shuffle(rows)
        i = rng.randrange(3)
        rows.insert(rng.randint(i + 1, len(rows)), [*rows[i][:3], rows[i][3] + rng.choice([-50, -30, 30, 50])])      # 同一單改過金額
        if k == "junk":
            rows.insert(rng.randint(0, len(rows)), [day, f"D{next(no)}", rng.choice(SHOPS), rng.choice(["待定", "没写", "问店长"])])
        out.append({"kind": k, "day": day, "col": rng.choice(["实收", "总价", "收款"]) if k == "rename" else "金额", "rows": rows})
    return out


def _clean(s: str) -> str:
    return re.sub(r"[\s「」]", "", s).replace(":", "：")


def _play(steps: list[str], runs: list[dict]) -> list[dict]:
    """照步驟跑每一次；返回每次的 {say, n, sum}。停下之後的步驟不做，已經存進總表的不會撤回。"""
    store: list = []
    out = []
    for r in runs:
        rows = [[*x[:3], x[3] if r["col"] == "金额" else 0] for x in r["rows"]]      # 列名變了又沒檢查：金額悄悄讀成 0
        stop, notes, sent = "", [], 0
        for s in map(_clean, steps):
            junk = [x for x in rows if not isinstance(x[3], int)]
            lack = [x for x in SHOPS if x not in {y[2] for y in rows}]
            if s == "检查日期" and any(x[0] != r["day"] for x in rows):
                stop = "日期不对"
            elif s == "检查列名" and r["col"] != "金额":
                stop = "列名不对"
            elif s == "坏金额：停下" and junk:
                stop = "金额不是数字"
            elif s == "坏金额：挑出" and junk:
                rows = [x for x in rows if x not in junk]
                notes.append(f"挑出 {len(junk)} 行")
            elif s == "坏金额：当成0":
                rows = [[*x[:3], x[3] if isinstance(x[3], int) else 0] for x in rows]
            elif s.startswith("重复单号："):
                keep = {x[1]: x for x in (rows if s.endswith("后一行") else reversed(rows))}
                rows = [x for x in rows if keep[x[1]] is x]
            elif s == "缺店：停下" and lack:
                stop = "门店没到齐"
            elif s == "缺店：写明" and lack:
                notes.append("写明缺" + "、".join(lack))
            elif s.startswith("存入："):
                store = [x for x in store if s == "存入：接着加" or x[0] != r["day"]] + [[r["day"], x[3] if isinstance(x[3], int) else 0] for x in rows]
            elif s == "发报表":
                sent += 1
            if stop:
                break
        say = ("发了报表" if sent == 1 else f"发了 {sent} 次报表" if sent else "") + (("，后来" if sent else "") + f"停下：{stop}" if stop else "" if sent else "没有发报表")
        out.append({"say": say + "".join(f"，{n}" for n in notes if sent), "stop": bool(stop), "sent": sent, "n": len(store), "sum": sum(x[1] for x in store)})
    return out


def _same(a: dict, b: dict) -> bool:
    """兩次運行的結果算不算一樣：都停下時，停下的原因不比。"""
    return (a["stop"], a["sent"], a["n"], a["sum"]) == (b["stop"], b["sent"], b["n"], b["sum"]) and (a["stop"] or a["say"] == b["say"])


def flow(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in FLIP4.items()}
    ref = _flow(rule)
    runs, hide = _runs(rng), _runs(rng)
    win = rng.choice(["go", "diff", "more"])
    n_ok = rng.choice([3, 4]) if win == "more" else 5
    sums = [rng.randint(21, 89) * 100 + rng.choice([12, 23, 34, 45, 56, 67, 78, 89]) for _ in range(n_ok)]
    off = rng.randrange(n_ok) if win == "diff" else -1
    pair = [(s // 100 * 100 + s % 10 * 10 + s % 100 // 10 if i == off else s, s) for i, s in enumerate(sums)]      # 對不上的那天，末兩位寫反
    first, ren = runs[0], next(r for r in runs if r["kind"] == "rename")
    ids = [x[1] for x in first["rows"]]
    dup = next(x for x in ids if ids.count(x) == 2)
    two = [x[3] for x in first["rows"] if x[1] == dup]
    gone = next(i for i, r in enumerate(runs) if r["kind"] == "gone")
    lack = next(s for s in SHOPS if s not in {x[2] for x in runs[gone]["rows"]})
    stale = next(i for i, r in enumerate(runs) if r["kind"] == "stale")
    review, ok = mix(rng, [
        ("流程没有报错，也不等于数字是对的。", "流程没有报错，就说明数字是对的。"),
        ("同一天跑两次，如果每次都接着往总表里加，那天的销售额会变成两倍。", "同一天跑两次，每次都接着往总表里加，那天的销售额也不会变。"),
        ("流程停下来时要马上通知人，不然没人知道今天没有报表。", "流程停下来就安全了，不用通知任何人。"),
        ("检查要放在存入总表之前，不然错的数已经存进去了。", "检查放在存入总表之后也一样，错的数不会留在总表里。"),
        (f"第 1 次的文件里，{dup} 出现了两次，金额分别是 {two[0]} 和 {two[1]}。", f"第 1 次的文件里，{dup} 出现了两次，两行的金额一样。"),
        (f"有一次的文件里，「金额」这一列改名叫「{ren['col']}」了。", "六次的文件，列名都一样。"),
        (f"第 {gone + 1} 次的文件里没有{lack}。", f"第 {gone + 1} 次的文件里，三家店都有。"),
        (f"第 {stale + 1} 次的文件里，日期不是运行那天。", f"第 {stale + 1} 次的文件里，日期就是运行那天。")])
    ask = [{"id": "dup", "q": "同一个单号有两行、金额不一样，以哪一行为准？"}, {"id": "bad", "q": "有一行金额不是数字，是挑出来接着做，还是整份停下？"}, {"id": "miss", "q": "有一家店没交数据，报表还发不发？"},
           {"id": "lang", "q": "步骤要不要配上英文？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "logo", "q": "报表上要不要放店标？"}, {"id": "old", "q": "去年的报表要不要重做？"}]
    replies = {"dup": {"前一行": "以前面那行为准，后面的是店员点错了。", "后一行": "以后面那行为准，那是店员改过的。"}[rule["dup"]],
               "bad": {"挑出": "挑出来，告诉我有几行，其他的照做。", "停下": "整份停下，我先去问清楚。"}[rule["bad"]],
               "miss": {"写明": "照发，写明缺哪家就行。", "停下": "先别发，等三家店齐了再说。"}[rule["miss"]], "lang": NO, "ai": NO, "logo": NO, "old": "不用，从现在开始就行。"}
    show = "\n\n".join(f"## 第 {i + 1} 次，运行日 11月{r['day']}日\n\n日期,单号,门店,{r['col']}\n" + "\n".join(f"11月{x[0]}日,{x[1]},{x[2]},{x[3]}" for x in r["rows"]) for i, r in enumerate(runs))
    pub = {"title": "让报表每天自己出来", "who": "连锁小店老板", "brief": "每天早上，我都要把三家店的销售文件抄进总表，再发一份报表。你让 AI 搭一个自动流程，替我做这件事，别把错的数发出来。",
           "ask": _opts(rng, ask), "runs": runs, "files": {
               "动作.md": "# 能用的动作\n\n流程由下面这些动作排成，从上往下一个一个做。停下以后，后面的动作都不做；已经存进总表的，不会自动撤回。\n\n" + "| 动作名字 | 做什么 |\n| --- | --- |\n" + "\n".join(f"| {k} | {v} |" for k, v in ACTS.items()),
               "试跑文件.md": f"# 试跑文件\n\n交上来以后，平台用这 6 次的文件按顺序跑一遍。总表一开始是空的。\n\n{show}",
               "试跑对账.csv": "\n".join(["试跑第几天,流程算的合计（元）,手工算的合计（元）", *(f"{i + 1},{a},{b}" for i, (a, b) in enumerate(pair))]),
               "说明.md": "# 说明\n\n- 交上来的是一串动作，平台会照着跑，不用自己算总表。交卷时还会换一批文件再跑一次。\n- 文件不是运行那天的，或者列名变了，数都不能用，要停下。\n- 停下的那次，总表不能有变化，也不发报表。\n- 同一天可能会跑两次，总表里不能因此多出来。\n- 没有停下的那次，要发一次报表。\n"
                          "- 试跑对账.csv 是同事之前搭的流程，试跑时和手工算的比。这一份由人来看，和步骤怎么排无关。\n- 老板的规矩：试跑满 5 天，而且每天都和手工算的一样，才能停掉手工；有一天对不上，先查那一天。\n- 数据是虚构的。"},
           "fields": [{"id": "steps", "name": "按顺序排好的动作名字，照抄「动作.md」里的写法，每个动作一项", "type": "array"}],
           "example": {"steps": ["动作名字", "动作名字"]}, "review": review,
           "decide": {"q": "看过试跑对账，同事的流程能接手了吗？", "opts": [{"id": "go", "name": "可以，停掉手工，以后自动发"}, {"id": "diff", "name": "先不停手工，查清对不上的那一天"}, {"id": "more", "name": "先不停手工，试跑满 5 天再看"}]}}
    why = {"go": "试跑满了 5 天，每天都和手工算的一样。", "more": f"每天都对得上，但只试跑了 {n_ok} 天，不到 5 天。",
           "diff": f"第 {off + 1} 天对不上：流程算的是 {pair[off][0]} 元，手工算的是 {pair[off][1]} 元。"}[win]
    return pub, {"must": list(FLIP4), "replies": replies, "rule": rule, "runs": [runs, hide], "result": {"steps": ref}, "review": ok, "decide": win, "why": {"decide": why}}


def flow_bad(pub: dict, r: dict) -> str:
    """只查格式，不說對錯。"""
    v = r.get("steps")
    if not isinstance(v, list) or not 1 <= len(v) <= STEP_MAX or not all(isinstance(x, str) for x in v):
        return f"steps 要是一串动作名字，最多 {STEP_MAX} 个"
    bad = next((x for x in v if _clean(x) not in ACTS), None)
    return "" if bad is None else f"没有「{bad[:20]}」这个动作，只能用：{'、'.join(ACTS)}"


def flow_run(pub: dict, r: dict) -> dict:
    """給用戶驗收看的試跑結果。"""
    return {"cols": ["第几次", "结果", "总表行数", "总表合计"], "rows": [[f"第 {i + 1} 次", x["say"], x["n"], x["sum"]] for i, x in enumerate(_play(r["steps"], pub["runs"]))]}


def flow_checks(truth: dict, r: dict) -> list:
    out = []
    say = lambda x: f"{x['say']}，总表 {x['n']} 行、{x['sum']} 元"  # noqa: E731
    for name, runs in zip(("试跑 6 次都对", "换一批文件也对"), truth["runs"]):
        bad = next(((i, a, b) for i, (a, b) in enumerate(zip(_play(r["steps"], runs), _play(truth["result"]["steps"], runs))) if not _same(a, b)), None)
        out.append({"name": name, "ok": bad is None, "hard": True, "msg": "每次都对" if bad is None else f"第 {bad[0] + 1} 次（{KIND[runs[bad[0]]['kind']]}）应为：{say(bad[2])}；实际：{say(bad[1])}"})
    return out


TASKS_F4 = {"machine": {"skill": "F1-3", "sec": 3600, "build": machine, "bad": machine_bad, "checks": machine_checks},
            "flow": {"skill": "F1-4", "sec": 3600, "build": flow, "bad": flow_bad, "run": flow_run, "checks": flow_checks}}
