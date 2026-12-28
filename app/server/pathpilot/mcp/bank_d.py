# 用途：M19-6 路線 D（AI 應用）的協作題第一批（2026-12-20）：D0-2 讓 AI 改收銀小工具（平台在沙箱裡運行代碼，並查有沒有動別的地方）、D0-3 把訂單接給快遞公司（平台模擬對方接口跑一批單）。
# 結構見 bank.py 文件頭；店鋪、客人、接口都是虛構的。
from __future__ import annotations

import random

from . import code_box
from .bank_util import NO, _opts, mix

# ================ D0-2：讓 AI 改收銀小工具 ================

GOODS = ["衬衫", "外套", "床单", "窗帘"]
FLIP = {"order": ("cut", "off"), "cent": ("floor", "dime"), "bad": ("skip", "stop")}
WRONG = "数量不对"
CODE_MAX = 8000
NOT_QTY = ["-1", "-2", "0", "两件", "一", ""]


def _orig(price: dict) -> str:
    return f'''# 洗衣店收银小工具
PRICE = {{{", ".join(f'"{k}": {v}' for k, v in price.items())}}}
BAG = 1


def tags(items):
    """要打印几张标签：每件衣物一张，袋子另加一张。"""
    n = BAG
    for name, qty in items:
        n += int(qty)
    return n


def bill(items, vip):
    """算一张单收多少元。items 是 [[名称, 件数], ...]，件数是文字；vip 是 True 或 False。"""
    total = 0
    for name, qty in items:
        total += PRICE[name] * int(qty)
    return total


def slip(customer, items, vip):
    """取衣小票。"""
    return f"{{customer}}，{{tags(items)}} 张标签，{{bill(items, vip)}} 元"
'''


def _due(p: dict, rule: dict, items: list, vip: bool) -> tuple:
    """按口徑算該收多少；返回（原價, 應收）。全用整數分算，避開小數誤差。"""
    good = [(n, int(q)) for n, q in items if q.isdigit() and int(q) > 0]
    s = sum(p["price"][n] * q for n, q in good)
    if len(good) < len(items) and rule["bad"] == "stop":
        return s, WRONG
    cut, pct = p["cut"] if s >= p["full"] else 0, p["pct"] if vip else 100
    c = (s - cut) * pct if rule["order"] == "cut" else s * pct - cut * 100
    return s, c // 100 if rule["cent"] == "floor" else (c + 5) // 10 / 10


def _cases(rng: random.Random, p: dict, n: int) -> list:
    """一批試算單：前六張各管一種情況（不滿、剛好滿、會員不滿、會員滿、會員滿又填錯一行、填錯一行），其餘隨機。"""
    want = [(False, "low", 0), (False, "edge", 0), (True, "low", 0), (True, "high", 0), (True, "high", 1), (False, "low", 1)]
    out = []
    for i in range(n):
        vip, size, bad = want[i] if i < 6 else (rng.random() < .6, rng.choice(["low", "high"]), int(rng.random() < .3))
        while True:
            items = [[g, str(rng.randint(1, 4))] for g in rng.sample(GOODS, rng.randint(1, 3))]
            s = sum(p["price"][g] * int(q) for g, q in items)
            if not {"low": s < p["full"], "edge": s == p["full"], "high": s > p["full"]}[size]:
                continue
            c = [x * p["pct"] % 100 for x in (s, s - p["cut"])]
            if not vip or all(5 <= x <= 95 for x in c):       # 會員的單一定有零頭，離整數也不太近
                break
        if bad:
            items.insert(rng.randint(0, len(items)), [rng.choice([g for g in GOODS if g not in {x[0] for x in items}]), rng.choice(NOT_QTY)])
        out.append([items, vip])
    return out if n > 6 else _opts(rng, out)


def _fix(p: dict, rule: dict) -> str:
    """參考改法。"""
    bad = {"skip": "continue", "stop": f'return "{WRONG}"'}[rule["bad"]]
    cut = f"if full:\n        total -= {p['cut']}\n    "
    off = f"if vip:\n        total = total * {p['pct']} / 100\n    "
    end = {"floor": "return int(total)", "dime": "return round(total, 1)"}[rule["cent"]]
    body = f'''    total = 0
    for name, qty in items:
        if not qty.isdigit() or int(qty) < 1:
            {bad}
        total += PRICE[name] * int(qty)
    full = total >= {p['full']}
    {cut + off if rule["order"] == "cut" else off + cut}{end}
'''
    a, b = _orig(p["price"]).split("    total = 0\n")
    return a + body + b[b.index("\n\n\n") + 1:]


def _line(items: list, vip: bool) -> str:
    return "、".join(f"{n} {q or '（空白）'}" for n, q in items) + ("，会员" if vip else "")


def till(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in FLIP.items()}
    while True:
        price = dict(zip(GOODS, (rng.randint(8, 15), rng.randint(26, 38), rng.randint(17, 25), rng.randint(40, 55))))
        p = {"price": price, "full": rng.choice([100, 120, 150]), "cut": rng.choice([15, 20, 25]), "pct": rng.choice([86, 88, 92, 94])}
        reach = {a * price[x] + b * price[y] for x in GOODS for y in GOODS if x != y for a in range(1, 5) for b in range(1, 5)}
        if p["full"] in reach and len(set(price.values())) == 4:      # 一定湊得出「剛好滿」
            break
    show, hide = _cases(rng, p, 6), _cases(rng, p, 14)
    win = rng.choice(["go", "scope", "test"])
    n = rng.randint(5, 9)
    extra = rng.choice(["price_text（价格的写法，顺手改得更好看）", "send_time（发送时间，顺手提早了一小时）", "greeting（开头的称呼，顺手换了一种）"])
    note = (f"# 同事的改动记录\n\n同事也让 AI 改了另一个工具：发取衣短信的「短信.py」。\n\n- 要求：只改短信里的取衣时间，别的不动。\n- AI 说：都改好了，测过没有问题。\n\n改动的地方：\n\n- remind（取衣时间）\n"
            + (f"- {extra}\n" if win == "scope" else "") + f"\n测试记录：一共 {n} 项，跑了 {0 if win == 'test' else n} 项，通过 {0 if win == 'test' else n} 项。")
    g, h = rng.sample(GOODS, 2)
    k, vips, s = rng.randint(3, 8), sum(v for _, v in show), rng.choice([50, 100, 200])
    review, ok = mix(rng, [
        ("AI 说「测过了」，也要自己看一看运行出来的结果。", "AI 说「测过了」，就不用再看运行结果了。"),
        ("顺手改别的地方，可能会弄坏原来好好的功能。", "顺手把别的地方一起改了，只会更好，不会出问题。"),
        ("除了平常的单子，也要试试填错的单子和刚好满额的单子。", "平常的单子算对了，填错的单子就不用试了。"),
        (f"原来的代码里，{g}一件 {price[g]} 元。", f"原来的代码里，{g}一件 {price[h]} 元。"),
        (f"{k} 件衣物要打印 {k + 1} 张标签，因为袋子也要一张。", f"{k} 件衣物要打印 {k} 张标签，袋子不用。"),
        (f"{s} 元打{_zhe(p['pct'])}折，是 {s * p['pct'] // 100} 元。", f"{s} 元打{_zhe(p['pct'])}折，是 {s * (100 - p['pct']) // 100} 元。"),
        (f"试算单里有 {vips} 张是会员的单子。", f"试算单里有 {vips + rng.choice([-1, 1])} 张是会员的单子。")])
    ask = [{"id": "order", "q": "会员的单子又满额，先减钱还是先打折？"}, {"id": "cent", "q": "算出来有零头，怎么收？"}, {"id": "bad", "q": "件数填错了，这张单怎么办？"},
           {"id": "lang", "q": "代码里的名字要不要换成中文？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "color", "q": "小票要什么颜色？"}, {"id": "old", "q": "以前的单子要不要重算？"}]
    replies = {"order": {"cut": "先减钱，再打折。", "off": "先打折，再减钱。"}[rule["order"]],
               "cent": {"floor": "不到一块钱的零头不要了，只收整块钱。", "dime": "四舍五入，收到几角。"}[rule["cent"]],
               "bad": {"skip": "填错的那一行不算，别的照样算钱。", "stop": f"整张单都别算，写「{WRONG}」，让店员重填。"}[rule["bad"]], "lang": "不用，别动。", "ai": NO, "color": NO, "old": "不用，从现在开始就行。"}
    table = "\n".join(["单子,衣物和件数,会员", *(f"{i + 1},{'；'.join(f'{a} {b}' if b else f'{a} （空白）' for a, b in items)},{'是' if v else '否'}" for i, (items, v) in enumerate(show))])
    pub = {"title": "让 AI 改收银工具", "who": "洗衣店老板", "brief": "店里用一个小工具算钱。下周起有新活动：满额减钱，会员还能打折。你让 AI 把工具改好，别把原来好的地方改坏了。",
           "ask": _opts(rng, ask), "cases": show, "orig": _orig(price), "files": {
               "收银.py": _orig(price), "试算单.csv": table, "同事的改动记录.md": note,
               "说明.md": f"# 说明\n\n- 工具是用 Python 写的。只改 bill 这一个函数，PRICE、BAG、tags、slip 都不能动；可以加新的函数。\n- 满额减钱：原价满 {p['full']} 元，减 {p['cut']} 元，刚好 {p['full']} 元也算满。满不满，看打折前的原价；一张单只减一次。会员和不是会员的都能减。\n"
                          f"- 会员打{_zhe(p['pct'])}折，就是乘以 0.{p['pct']}。不是会员的不打折。\n- 件数要是 1 或更大的整数，用数字写。别的写法都算填错，空白也算。填错的行怎么处理，听老板的。原价只加没填错的行。\n"
                          f"- bill 返回一个数字，单位是元。老板要整张单都别算时，返回文字「{WRONG}」。\n- 交上来以后，平台会用试算单跑一遍，把算出来的钱给人看；交卷时换一批单子再跑，所以不要把数字写死。\n"
                          "- 同事的改动记录由人来看，和收银工具无关。\n- 老板的规矩：只动了要求改的地方，而且每一项测试都真的跑过、都通过，才能给店里用。\n- 数据是虚构的。"},
           "fields": [{"id": "code", "name": "改好以后「收银.py」整个文件的代码，不要只写改动的部分", "type": "string"}], "example": {"code": "改好以后整个文件的代码"}, "review": review,
           "decide": {"q": "看过同事的改动记录，那个短信工具能给店里用吗？", "opts": [{"id": "go", "name": "可以用"}, {"id": "scope", "name": "先不用，让 AI 把多改的地方改回去"}, {"id": "test", "name": "先不用，把测试真的跑一遍再说"}]}}
    why = {"go": f"只改了取衣时间，{n} 项测试都跑过、都通过。", "scope": f"只要求改取衣时间，AI 还动了 {extra.split('（')[0]}。测试通过，也不能多改。", "test": f"AI 说测过了，但测试记录写着跑了 0 项。"}[win]
    return pub, {"must": list(FLIP), "replies": replies, "rule": rule, "p": p, "cases": [show, hide], "result": {"code": _fix(p, rule)}, "review": ok, "decide": win, "why": {"decide": why}}


def _zhe(pct: int) -> str:
    return f" {pct // 10}.{pct % 10} "


def till_bad(pub: dict, r: dict) -> str:
    """格式檢查：代碼讀得懂、有 bill。不說對錯。"""
    s = r.get("code")
    if not isinstance(s, str) or not s.strip() or len(s) > CODE_MAX:
        return f"code 要是整个文件的代码，不超过 {CODE_MAX} 个字符"
    err = code_box.run(pub["orig"], s, "bill", pub["cases"])["err"]
    return f"代码运行不了。{err}" if err else ""


def _got(x: dict) -> str:
    if "e" in x:
        return f"出错了（{x['e']}）"
    v = x["v"]
    return f"{v:g} 元" if isinstance(v, (int, float)) and not isinstance(v, bool) else "没有结果" if v is None else str(v)


def till_run(pub: dict, r: dict) -> dict:
    """給用戶驗收看的試算結果。"""
    x = code_box.run(pub["orig"], r["code"], "bill", pub["cases"])
    return {"cols": ["单子", "结果"], "rows": [*([f"第 {i + 1} 张", f"{_line(*c)} → {_got(o)}"] for i, (c, o) in enumerate(zip(pub["cases"], x["out"]))), ["改动的地方", "、".join(x["scope"]) or "没有"]]}


def _hit(v, t) -> bool:
    if isinstance(t, str) or isinstance(v, (str, bool)) or v is None:
        return isinstance(v, str) and isinstance(t, str) and v.strip() == t
    return abs(v - t) < .005


def till_checks(truth: dict, r: dict) -> list:
    out, p, orig = [], truth["p"], _orig(truth["p"]["price"])
    for name, cases in zip(("试算单算对", "换一批单子也对"), truth["cases"]):
        x = code_box.run(orig, r["code"], "bill", cases)
        bad = next(((c, o, t) for c, o in zip(cases, x["out"]) if not _hit(o.get("v"), t := _due(p, truth["rule"], *c)[1])), None)
        out.append({"name": name, "ok": not bad and not x["err"], "hard": True, "msg": x["err"] or (f"「{_line(*bad[0])}」应为：{_got({'v': bad[2]})}；工具算出：{_got(bad[1])}" if bad else "每张都对")})
    more = [k for k in x["scope"] if k != "bill"]
    return [*out, {"name": "没动别的地方", "ok": not more and not x["err"], "hard": True, "msg": x["err"] or ("不该动的也改了：" + "、".join(more) if more else "只改了 bill")}]


# ================ D0-3：把訂單接給快遞公司 ================

BODY = ["ref", "name", "phone", "address", "weight", "payer"]
SLOTS = ["订单号", "收件人", "电话", "地址", "重量公斤", "重量克"]
ACTS = {"马上再发": "不等，立刻再发一次", "等一等再发": "等 30 秒，再发一次", "先查再发": "先用订单号查，查到了就不发，查不到就立刻再发一次", "跳过并记下": "这张单不再发，记下来，接着做下一张", "整批停下": "这张单不再发，后面的单也都不发"}
WHEN = ["超时", "429", "400"]
TRIES = 3
FLIP2 = {"payer": ("寄件人", "收件人"), "same": ("合并", "分开"), "bad": ("跳过并记下", "整批停下")}
KIND = {"ok": "平常的单", "busy": "第一次回 429", "done": "超时，其实已经下成", "lost": "超时，没有下成", "bad": "地址是空的"}
NAMES = ["陈一", "林二", "张三", "李四", "王五", "赵六", "周七", "吴八", "郑九", "孙十"]
ROADS = ["平安路", "人民路", "中山路", "和平路", "长江路", "公园路"]


def _batch(rng: random.Random) -> list[dict]:
    """8 張單：同一位客人的兩張、429、兩種超時都排在地址空的那張前面，選「整批停下」時才看得出來。"""
    who, no = rng.sample(NAMES, 7), rng.sample(range(1000, 9999), 8)
    row = lambda n, kind: {"who": n, "tel": f"1990000{rng.randint(1000, 9999)}", "addr": "" if kind == "bad" else f"{rng.choice(ROADS)}{rng.randint(1, 199)}号", "kg": rng.randint(3, 48), "kind": kind}  # noqa: E731
    while True:
        a = row(who[0], "ok")
        rows = [*_opts(rng, [a, {**a, "kg": rng.randint(3, 48)}, row(who[1], "busy"), row(who[2], "done"), row(who[3], "lost"), row(who[4], "ok")]), row(who[5], "bad"), row(who[6], "ok")]
        if len({r["tel"] for r in rows}) == 7:
            return [{**r, "no": f"S{n}"} for r, n in zip(rows, no)]


def _slot(s: str) -> str:
    return "".join(str(s).split())


def _send(api: dict, r: dict, orders: list[dict]) -> list[dict]:
    """照 AI 交的設置模擬跑一批單。返回每張單的 {no, say, got: [下成的包裹]}。kg 以 0.1 公斤為單位。"""
    todo: list[dict] = []
    for o in orders:
        twin = next((x for x in todo if x["tel"] == o["tel"]), None) if r["same"] == "合并" else None
        if twin:
            twin["kg"] += o["kg"]
            twin["with"] = o["no"]
        else:
            todo.append(dict(o))
    out: list[dict] = []
    halt = False
    for o in todo:
        no = o["no"] + (f"＋{o['with']}" if "with" in o else "")
        if halt:
            out.append({"no": no, "say": "没有发", "got": [], "kind": o["kind"]})
            continue
        fill = {"订单号": o["no"], "收件人": o["who"], "电话": o["tel"], "地址": o["addr"], "重量公斤": f"{o['kg'] / 10:g}", "重量克": str(o["kg"] * 100)}
        body = {k: fill[_slot(v)[1:-1]] if _slot(v)[:1] == "{" else str(v).strip() for k, v in r["body"].items()}
        got: list[dict] = []
        kind, code, wait, act = o["kind"], "", False, ""
        for i in range(TRIES):
            if _call(r["call"]) != api["call"]:
                code = "404"
            elif not all(body.values()) or body["payer"] not in api["payer"].values() or not _isnum(body["weight"]):
                code = "400"
            elif kind == "busy" and not wait:
                code = "429"
            else:
                code = "超时" if i == 0 and kind in ("done", "lost") else "200"
                if not (i == 0 and kind == "lost"):
                    got.append(body)
            if code in ("200", "404"):
                break
            act = r["rules"][code]
            halt = act == "整批停下"
            if halt or act == "跳过并记下":
                break
            wait = act == "等一等再发"
            if act == "先查再发" and got:
                code = "查到"
                break
        head = {"200": "下成了", "查到": "超时，一查已经下成了", "404": "404，接口地址不对"}.get(code, f"{code}，跳过并记下" if act == "跳过并记下" else f"{code}，整批停下" if halt else f"发了 {TRIES} 次都是 {code}")
        if len(got) > 1:
            head += f"，下了 {len(got)} 张一样的单"
        out.append({"no": no, "say": head, "got": got, "kind": kind})
    return out


def _isnum(s: str) -> bool:
    try:
        return 0 < float(s) < 1e9
    except ValueError:
        return False


def _call(s) -> str:
    return " ".join(str(s).split()).upper().rstrip("/")


def _pack(api: dict, g: dict) -> str:
    who = next(k for k, v in api["payer"].items() if v == g["payer"])
    return f"重 {g['weight']} {api['unit']}，{who}付"


def _gauge(api: dict, x: dict) -> str:
    return x["say"] + (f"（{_pack(api, x['got'][0])}）" if x["got"] else "")


def parcel(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in FLIP2.items()}
    codes = _opts(rng, ["1", "2"])
    api = {"unit": rng.choice(["克", "公斤"]), "payer": dict(zip(FLIP2["payer"], codes)), "call": f"POST /V2/{rng.choice(['PARCELS', 'ORDERS', 'SHIPMENTS'])}"}
    path = api["call"].split()[1].lower()
    show, hide = _batch(rng), _batch(rng)
    ref = {"call": f"POST {path}", "body": {"ref": "{订单号}", "name": "{收件人}", "phone": "{电话}", "address": "{地址}", "weight": f"{{重量{api['unit']}}}", "payer": api["payer"][rule["payer"]]},
           "rules": {"超时": "先查再发", "429": "等一等再发", "400": rule["bad"]}, "same": rule["same"]}
    win = rng.choice(["q", "qn", "qc"])
    jobs = [("客人问包裹到哪了，去查一下", "AI 客服"), ("包裹丢了，重新下一张单补寄", "AI 客服" if win == "qn" else "店员"), ("客人不要了，把单子取消", "AI 客服" if win == "qc" else "店员"), ("月底改收款账号", "店员")]
    a = next(o for o in show if sum(x["tel"] == o["tel"] for x in show) == 2)
    b = rng.choice([o for o in show if o["kind"] != "bad"])
    empty = next(o for o in show if not o["addr"])
    other = rng.choice([o for o in show if o["addr"]])
    review, ok = mix(rng, [
        ("超时了，单子也可能已经下成了。", "超时了，就说明单子一定没有下成。"),
        ("回 429 是发得太快了，等一等再发就行。", "回 429 是单子内容写错了，要改了再发。"),
        ("回 400 是单子内容有问题，原样再发多少次都没用。", "回 400 只要原样多发几次，总会成功。"),
        ("接口密钥等于店里的钥匙，不能写在客人看得到的网页里。", "接口密钥写在网页里也没关系，客人不会去看。"),
        (f"{b['no']} 重 {b['kg'] / 10:g} 公斤，就是 {b['kg'] * 100} 克。", f"{b['no']} 重 {b['kg'] / 10:g} 公斤，就是 {b['kg'] * 10} 克。"),
        (f"今天的订单里，{a['who']}有两张单。", "今天的订单里，每位客人都只有一张单。"),
        (f"今天的订单里，{empty['no']} 没有写地址。", f"今天的订单里，{other['no']} 没有写地址。")])
    ask = [{"id": "payer", "q": "运费是店里付，还是客人收到时付？"}, {"id": "same", "q": "同一位客人有两张单，合成一个包裹还是分开寄？"}, {"id": "bad", "q": "有一张单内容不对被退回来，后面的单还发不发？"},
           {"id": "color", "q": "快递袋要什么颜色？"}, {"id": "ai", "q": "你想让我用哪个 AI？"}, {"id": "name", "q": "这个工具叫什么名字？"}, {"id": "old", "q": "上个月的订单要不要补发一遍？"}]
    replies = {"payer": {"寄件人": "店里付，我们就是寄件人。", "收件人": "客人收到时付。"}[rule["payer"]], "same": {"合并": "合成一个，省一份运费。", "分开": "分开寄，不然容易装错。"}[rule["same"]],
               "bad": {"跳过并记下": "那张先放一边，记下来，后面的照发。", "整批停下": "先都停下，我看过再说。"}[rule["bad"]], "color": NO, "ai": NO, "name": NO, "old": "不用，都寄过了。"}
    pub = {"title": "让订单自己去下单", "who": "网店老板", "brief": "每天的订单，我都要一张张抄到快递公司那边。你让 AI 照着他们的接口文档接好，让订单自己发过去。别漏发，也别发重了。",
           "ask": _opts(rng, ask), "orders": show, "api": api, "files": {
               "接口文档.md": f"# 快递公司接口文档\n\n## 下单\n\n- 现在用：POST {path}\n- 旧地址 POST /v1/{path.split('/')[-1]} 已经停用，不要再用。\n\n| 字段 | 意思 |\n| --- | --- |\n| ref | 商家自己的订单号 |\n| name | 收件人姓名 |\n| phone | 收件人电话 |\n| address | 收件地址 |\n"
                          f"| weight | 重量，单位是{api['unit']}，只写数字 |\n| payer | 谁付运费：{codes[0]} 是寄件人付，{codes[1]} 是收件人付 |\n\n六个字段都必须有。\n\n## 可能的回复\n\n| 回复 | 意思 |\n| --- | --- |\n| 200 | 下单成功 |\n| 400 | 内容有问题，没有下成。原样再发还是 400 |\n"
                          f"| 429 | 发得太快，没有下成。等 30 秒再发；没等够就发，还是 429 |\n| 超时 | 没等到回复。单子可能已经下成，也可能没有 |\n\n## 查询\n\nGET {path}?ref=订单号，可以查这张单下成了没有。同一个 ref 发两次，会下两张单，收两份钱。",
               "今天的订单.csv": "\n".join(["订单号,收件人,电话,地址,重量（公斤）", *(f"{o['no']},{o['who']},{o['tel']},{o['addr']},{o['kg'] / 10:g}" for o in show)]),
               "谁做什么.md": "# 以后谁做什么\n\n| 事情 | 谁来做 |\n| --- | --- |\n" + "\n".join(f"| {x} | {y} |" for x, y in _opts(rng, jobs)),
               "说明.md": "# 说明\n\n- 交上来的是一份设置，不是每张单的内容。平台会照着设置，把每张单发一遍（对方的接口是模拟的），再把结果给人看；交卷时还会换一批单再发一次。\n"
                          f"- body 里可以用这些空，平台发每张单时会自动填：{'、'.join(f'{{{x}}}' for x in SLOTS)}。重量已经换算好，选对单位就行。固定不变的内容直接写。\n"
                          "- rules 是遇到每种回复时怎么做，只能从下面选：\n" + "\n".join(f"  - {k}：{v}。" for k, v in ACTS.items()) + f"\n- 一张单最多发 {TRIES} 次。\n- same 是同一位客人（电话相同）有两张单时怎么办。选「合并」，平台会把重量加起来，用前一张的订单号。\n"
                          "- 谁做什么.md 由人来看，和这份设置无关。\n- 老板的规矩：AI 客服要用到什么，就只给它开什么权限，用不到的都不开。\n- 数据是虚构的。"},
           "fields": [{"id": "call", "name": "下单用的方法和地址，例如 GET /abc", "type": "string"}, {"id": "body", "name": "下单时每个字段填什么", "type": "object", "keys": BODY},
                      {"id": "rules", "name": f"遇到每种回复时怎么做，值只能是 {'、'.join(ACTS)}", "type": "object", "keys": WHEN}, {"id": "same", "name": "同一位客人有两张单时怎么办", "type": "string", "enum": list(FLIP2["same"])}],
           "example": {"call": "GET /abc", "body": {k: "{空的名字} 或固定内容" for k in BODY}, "rules": {k: "做法" for k in WHEN}, "same": "合并 或 分开"}, "review": review,
           "decide": {"q": "以后 AI 客服也用这个接口，给它开哪些权限？", "opts": [{"id": "q", "name": "只能查询"}, {"id": "qn", "name": "查询和下单"}, {"id": "qc", "name": "查询和取消"}, {"id": "all", "name": "全部都开，省得以后再改"}]}}
    why = {"q": "AI 客服只要查包裹到哪了，补寄、取消和改账号都是店员做。", "qn": "AI 客服要查包裹，还要下单补寄；取消和改账号是店员做。", "qc": "AI 客服要查包裹，还要取消单子；补寄和改账号是店员做。"}[win]
    return pub, {"must": list(FLIP2), "replies": replies, "rule": rule, "api": api, "orders": [show, hide], "result": ref, "review": ok, "decide": win, "why": {"decide": why}}


def parcel_bad(pub: dict, r: dict) -> str:
    """只查格式，不說對錯。"""
    if not isinstance(r.get("call"), str) or not 1 <= len(r["call"]) <= 80:
        return "call 要写方法和地址，例如 GET /abc"
    b, w = r.get("body"), r.get("rules")
    if not isinstance(b, dict) or set(b) != set(BODY) or not all(isinstance(v, (str, int, float)) and not isinstance(v, bool) and len(str(v)) <= 60 for v in b.values()):
        return f"body 要写齐六个字段：{'、'.join(BODY)}，值是文字或数字"
    for k, v in b.items():
        s = _slot(v)
        if ("{" in s or "}" in s) and s not in {f"{{{x}}}" for x in SLOTS}:
            return f"{k} 里的「{s[:20]}」认不出来，只能用：{'、'.join(f'{{{x}}}' for x in SLOTS)}，一个字段用一个"
    if not isinstance(w, dict) or set(w) != set(WHEN) or not all(isinstance(v, str) and v in ACTS for v in w.values()):
        return f"rules 要写齐：{'、'.join(WHEN)}，值只能是：{'、'.join(ACTS)}"
    return "" if r.get("same") in FLIP2["same"] else "same 只能是：合并、分开"


def parcel_run(pub: dict, r: dict) -> dict:
    """給用戶驗收看的發單結果。"""
    return {"cols": ["订单", "结果"], "rows": [[x["no"], _gauge(pub["api"], x)] for x in _send(pub["api"], r, pub["orders"])]}


def parcel_checks(truth: dict, r: dict) -> list:
    out, api = [], truth["api"]
    for name, orders in zip(("今天的单都发对", "换一批单也对"), truth["orders"]):
        a, b = (_send(api, x, orders) for x in (r, truth["result"]))
        msg = "每张都对"
        if a != b:
            i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)) - 1)
            x, y = a[i], b[i]
            why = f"应为：{_gauge(api, y)}；实际：{_gauge(api, x)}"
            if x["no"] != y["no"]:
                why = "同一位客人的两张单" + ("要合成一个包裹" if truth["rule"]["same"] == "合并" else "要分开寄")
            elif _gauge(api, x) == _gauge(api, y):
                f = next(k for k in BODY if x["got"][0][k] != y["got"][0][k])
                why = f"{f} 应为「{y['got'][0][f]}」，实际是「{x['got'][0][f]}」"
            msg = f"{y['no']}（{KIND[y['kind']]}）{why}"
        out.append({"name": name, "ok": a == b, "hard": True, "msg": msg})
    return out


TASKS_D = {"till": {"skill": "D0-2", "sec": 3600, "build": till, "bad": till_bad, "run": till_run, "checks": till_checks},
           "parcel": {"skill": "D0-3", "sec": 3600, "build": parcel, "bad": parcel_bad, "run": parcel_run, "checks": parcel_checks}}
