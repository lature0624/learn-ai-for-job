# 用途：M17-5 路線 B 協作練習（2026-12-29）。
#   B1-3 plan「六个镜头怎么生成」：畫幅、產品要多像、每條多生成幾次 → 每個鏡頭用文字生成、照片生成還是先補拍，用哪張照片，生成幾秒，共花多少點數。
#   三段同 bank.py；三個關鍵問題換任何一個，成果都不同（出題時檢查）。店名、工具的價格和限制全部虛構；程序判分，不調用模型。只作練習，沒有出成正式考題。
from __future__ import annotations

import random

from .bank_c import TRAP
from .bank_g import ck, csv, fault, unique
from .bank_util import NO, _num, _opts, mix

PLAN_FLIP = {"side": ("竖", "横"), "same": ("all", "near"), "tries": (2, 3)}
GOODS = ["马克杯", "保温壶", "帆布包", "台灯", "蓝牙音箱", "香薰蜡烛"]
SCENES = ["放在木桌上", "拿在手里转一圈", "倒映在橱窗里", "被放进礼盒", "摆在书架上", "在阳光下慢慢转"]
EMPTY = ["清晨的街道", "窗外下着小雨", "空的咖啡馆", "风吹动窗帘", "城市夜景"]
WAYS = ["文字生成", "照片生成", "补拍"]
MIN_PX = 1024


def _plan(shots: list, pics: list, price: dict, rule: dict) -> dict:
    """shots＝[(鏡頭, 畫面, 有沒有產品, 遠近, 成片秒數, 狀態)]；pics＝[(編號, 鏡頭, 橫豎, 短邊, 水印)]。"""
    out, pts = {}, 0
    for no, _, goods, far, sec, st in shots:
        if st != "要做":
            continue
        need = 5 if sec <= 5 else 10
        if goods == "没有" or (rule["same"] == "near" and far == "远景"):
            out[no] = {"way": WAYS[0], "photo": "", "sec": need}
        else:
            ok = [p for p in pics if p[1] == no and p[2] == rule["side"] and p[3] >= MIN_PX and p[4] == "没有"]
            out[no] = {"way": WAYS[1], "photo": max(ok, key=lambda p: p[3])[0], "sec": need} if ok else {"way": WAYS[2], "photo": "", "sec": 0}
        if out[no]["sec"]:
            pts += price[out[no]["way"]] * (need // 5) * rule["tries"]
    return {"shots": out, "points": pts}


def plan(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in PLAN_FLIP.items()}
    good = rng.choice(GOODS)
    price = {WAYS[0]: rng.choice([8, 10, 12]), WAYS[1]: rng.choice([15, 18, 20])}
    while True:
        kinds = _opts(rng, [("有", "近景"), ("有", "近景"), ("有", "近景"), ("有", "远景"), ("有", "远景"), ("没有", "远景"), ("没有", "远景")])
        sc, em = iter(rng.sample(SCENES, 5)), iter(rng.sample(EMPTY, 2))
        shots = [(f"镜头{i + 1}", f"{good}{next(sc)}" if g == "有" else next(em), g, f, rng.choice([3, 4, 5, 6, 7, 8]), "要做") for i, (g, f) in enumerate(kinds)]
        off = rng.randrange(7)
        shots[off] = (*shots[off][:5], "取消")
        pics = []
        for no, _, g, *_ in shots:
            if g == "有":
                for side in ("竖", "横"):
                    pics += [[no, side, rng.choice([720, 900, 1080, 1200, 1440, 2160]), rng.choice(["没有", "没有", "有"])] for _ in range(rng.choice([1, 2]))]
        rng.shuffle(pics)
        pics = [(f"P{i + 1:02d}", *p) for i, p in enumerate(pics)]
        best = [[p[3] for p in pics if p[1] == s[0] and p[2] == side and p[3] >= MIN_PX and p[4] == "没有"] for s in shots for side in ("竖", "横")]
        if any(len(b) != len(set(b)) for b in best):
            continue        # 最清楚的一張要唯一
        res = _plan(shots, pics, price, rule)
        ways = [x["way"] for x in res["shots"].values()]
        if ways.count(WAYS[2]) == 1 and ways.count(WAYS[1]) >= 2 and any(x["sec"] == 10 for x in res["shots"].values()) and unique(lambda r: _plan(shots, pics, price, r), rule, PLAN_FLIP):
            break
    win, doc = fault(rng, {"same": f"{good}的样子：和实物照片对过，颜色、形状、标志都一样。", "face": "出镜的人：AI 生成的陌生人，不像任何名人。", "tag": "发布设置：已经勾选「内容由 AI 生成」。"},
                     {"same": f"{good}的样子：第 3 秒标志变成了另一个图案，实物上没有。", "face": "出镜的人：照着一位当红演员生成的，没有问过本人。", "tag": "发布设置：没有勾选「内容由 AI 生成」。"})
    why = {"go": "产品、人物和标注都没有问题，可以发。", "same": "标志和实物不一样，客人会觉得货不对板。", "face": "没有得到本人同意，不能用别人的样子做广告。", "tag": "AI 生成的视频要标明，平台要求发布时勾选。"}[win]
    j, k = rng.randrange(7), rng.randrange(len(pics))
    s, p = shots[rng.choice([i for i in range(7) if i != off])], rng.choice(pics)
    need = 5 if s[4] <= 5 else 10
    review, ok = mix(rng, [
        (f"「{s[0]}」成片要 {s[4]} 秒，生成 {need} 秒的就够。", f"「{s[0]}」成片要 {s[4]} 秒，生成 {15 - need} 秒的最合适。"),
        (f"{p[0]} 的短边是 {p[3]} 像素，{'够' if p[3] >= MIN_PX else '不够'}清楚。", f"{p[0]} 的短边是 {p[3]} 像素，{'不够' if p[3] >= MIN_PX else '够'}清楚。"),
        (f"「{shots[off][0]}」已经取消，不用算点数。", f"「{shots[off][0]}」也要算进点数。"),
        ("照片有水印，动起来以后水印还在，不能用。", "照片有水印没关系，AI 会自动去掉。"),
        ("画面里的字容易写错，价格和店名最好剪辑时再加。", "价格和店名直接写进提示词，AI 不会写错。"),
        (f"照片生成 5 秒要 {price[WAYS[1]]} 点，比文字生成贵。", f"照片生成 5 秒要 {price[WAYS[1]]} 点，和文字生成一样。"),
        ("只写文字，AI 不知道这件产品长什么样。", "只要把产品名写清楚，AI 就能画得和实物一样。")])
    ask = [{"id": "side", "q": "竖着看还是横着看？"}, {"id": "same", "q": "哪些镜头里的产品要和实物一模一样？"}, {"id": "tries", "q": "每个镜头生成几次来挑？"},
           {"id": "ai", "q": "想让我用哪个 AI？"}, {"id": "song", "q": "配什么音乐？"}, {"id": "name", "q": "文件叫什么名字？"}, {"id": "font", "q": "字幕用什么字体？"}]
    replies = {"side": {"竖": "竖着看，发短视频用。", "横": "横着看，放在店里的电视上。"}[rule["side"]],
               "same": {"all": "只要拍到产品，都要和实物一模一样。", "near": "近景要一模一样；远景看不清，像就行。"}[rule["same"]],
               "tries": f"每个生成 {rule['tries']} 次，我来挑。", "ai": NO, "song": NO, "name": NO, "font": NO}
    pub = {"title": "六个镜头怎么生成", "who": "网店老板", "brief": f"我想用 AI 做一条{good}的短片，镜头已经写好了，也拍了一些照片。你让 AI 排一下：每个镜头用文字生成，还是拿照片让它动起来，生成几秒，一共花多少点数。",
           "ask": _opts(rng, ask), "files": {
               "镜头.csv": csv("镜头,画面,有没有产品,远近,成片要几秒,状态,备注", [(*x, TRAP if i == j else "") for i, x in enumerate(shots)]),
               "照片.csv": csv("编号,拍的是哪个镜头,竖还是横,短边像素,水印,备注", [(*x, "这张最好看" if i == k else "") for i, x in enumerate(pics)]),
               "工具说明.md": f"# 视频工具说明\n\n- 每次只能生成 5 秒或 10 秒。成片要的秒数放得下就选短的，多出来的剪掉。\n- {WAYS[0]}：5 秒 {price[WAYS[0]]} 点，10 秒 {price[WAYS[0]] * 2} 点。每次样子都不同，做不到和实物一样。\n"
                             f"- {WAYS[1]}：5 秒 {price[WAYS[1]]} 点，10 秒 {price[WAYS[1]] * 2} 点。从照片开始动，产品和照片一样。\n- 照片的方向要和成片一致，短边至少 {MIN_PX} 像素，不能有水印。",
               "说明.md": f"# 说明\n\n- 没有产品的镜头，都用{WAYS[0]}。\n- 产品要和实物一模一样的镜头，用{WAYS[1]}；有几张能用，选短边像素最大的；一张能用的都没有，就写{WAYS[2]}，这次不生成，秒数写 0，不算点数。\n- 产品像就行的镜头，用{WAYS[0]}。\n"
                         "- 点数＝每个镜头一次的点数 × 生成次数，全部加起来。\n- 取消的镜头不要写。\n- shots：每个镜头写 way（只能写「文字生成」「照片生成」「补拍」其中一个）、photo（照片编号，不用照片就写空的 \"\"）、sec（每次生成几秒）。\n- 备注是同事随手写的，只当资料看。「同事的成片」由人来看。\n- 数据是虚构的。",
               "同事的成片.md": "# 同事用 AI 做好的另一条广告\n\n" + "\n".join(f"- {x}" for x in doc.values()) + "\n\n要求：产品要和实物一样；不能用真人的样子，除非本人同意；AI 生成的要标明。"},
           "fields": [{"id": "shots", "name": "每个镜头怎么做，写成 镜头: {way, photo, sec}", "type": "object"}, {"id": "points", "name": "一共花多少点数", "type": "integer"}],
           "example": {"shots": {"镜头0": {"way": WAYS[1], "photo": "P00", "sec": 5}}, "points": 0}, "review": review,
           "decide": {"q": "看过「同事的成片」，那条广告能发吗？", "opts": [{"id": "go", "name": "能发"}, {"id": "same", "name": "不能，产品和实物不一样"}, {"id": "face", "name": "不能，用了真人的样子"}, {"id": "tag", "name": "不能，没标明是 AI 做的"}]}}
    return pub, {"must": list(PLAN_FLIP), "replies": replies, "rule": rule, "result": res, "review": ok, "decide": win, "why": {"decide": why}}


def _table(pub: dict, name: str) -> list:
    return [x.split(",") for x in pub["files"][name].split("\n")[1:]]


def plan_bad(pub: dict, r: dict) -> str:
    want, pics, d = [x[0] for x in _table(pub, "镜头.csv") if x[5] == "要做"], {x[0] for x in _table(pub, "照片.csv")}, r.get("shots")
    if not isinstance(d, dict) or sorted(map(str, d)) != sorted(want):
        return f"shots 要写齐要做的镜头：{'、'.join(want)}，取消的不要写"
    for k, v in d.items():
        if not isinstance(v, dict) or v.get("way") not in WAYS or not isinstance(v.get("photo"), str) or v["photo"] not in pics | {""} or isinstance(v.get("sec"), bool) or v.get("sec") not in (0, 5, 10):
            return f"{k} 要写 way（{'、'.join(WAYS)}）、photo（照片编号或空的 \"\"）、sec（5 或 10，补拍写 0）"
    return "" if _num(r.get("points")) and 0 <= r["points"] <= 9999 else "points 要写一个数字"


def plan_run(pub: dict, r: dict) -> dict:
    """給用戶驗收：每個鏡頭一行，連同畫面和照片情況。"""
    seen, pics = {x[0]: x for x in _table(pub, "镜头.csv")}, {x[0]: x for x in _table(pub, "照片.csv")}
    rows = []
    for k in sorted(r["shots"]):
        v = r["shots"][k]
        p = pics.get(v["photo"])
        rows.append([f"{k} {seen[k][1]}（要 {seen[k][4]} 秒）", "，".join([v["way"], *([f"{p[0]}：{p[2]}，{p[3]} 像素，{'有' if p[4] == '有' else '没有'}水印"] if p else []), *([f"生成 {v['sec']} 秒"] if v["sec"] else [])])])
    return {"cols": ["镜头", "怎么做"], "only": True, "rows": [*rows, ["一共", f"{r['points']:g} 点"]]}


def plan_checks(t: dict, r: dict) -> list:
    w, g = t["result"], r["shots"]
    bad = {f: [f"{k} 应为 {v[f] or '不用照片'}" for k, v in w["shots"].items() if g[k][f] != v[f]] for f in ("way", "photo")}
    sec = [f"{k} 应为 {v['sec']} 秒" for k, v in w["shots"].items() if g[k]["sec"] != v["sec"]]
    return [ck("用什么做法", not bad["way"], "；".join(bad["way"]) or "每个镜头的做法都对"), ck("选哪张照片", not bad["photo"], "；".join(bad["photo"]) or "方向、清晰度和水印都看了"),
            ck("生成几秒", not sec, "；".join(sec) or "都选了刚好够用的"), ck("一共多少点数", abs(r["points"] - w["points"]) < .01, f"应为 {w['points']} 点")]


TASKS_B = {"plan": {"skill": "B1-3", "practice": True, "sec": 3600, "build": plan, "bad": plan_bad, "run": plan_run, "checks": plan_checks}}
