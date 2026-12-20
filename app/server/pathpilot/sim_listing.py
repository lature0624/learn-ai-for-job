# 用途：M17-12b 電商主圖模擬器（A0-3，2026-12-14）：按平台規範、產品資料和買家數據，做一套上架圖：
#       ① 搜索主圖（選賣點、擺產品和文字、配色）② 白底圖 ③ 詳情頁前三屏和導出格式。由 sim_tasks 調用，全部由程序判分。
#       平台規範是每題隨機給的模擬數值，不對應任何真實平台；產品資料也是虛構的。素材見 tools/exam_art/listing_build.py。
#       坐標：畫布為正方形，邊長 100；prod 的 s＝產品最長邊，x、y＝外框左上角；文字 size＝字號，行高 1.25，外框公式與前端 utils/simListing.js 一致。
from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "listing.json"
MARGIN = 4.0
BADGE = (26.0, 12.0)          # 平台活動角標寬、高
PRODUCT_WHITE = "#E6E7E9"     # 產品白瓷的代表色，用來算產品和底色分不分得開
SEP = 1.8
SIZE, SCALE = (3, 20), (20, 120)
BGS = {"light": [("#FFFFFF", "#EEF1F4"), ("#F6EBDD", "#E9D9C3"), ("#E4EEF6", "#CFE0EC")], "mid": [("#8E969E", "#79828B"), ("#D9A441", "#C58F2C")],
       "dark": [("#1F4E6B", "#12324A"), ("#245244", "#14352B"), ("#8A3524", "#6A2618"), ("#3B3550", "#262138")]}
INKS = ["#FFFFFF", "#FFD166", "#222B33", "#1D4ED8", "#9AA5B1"]
WHITES = ["#FFFFFF", "#F7F7F7", "#FFFDF5"]
EXTRAS = {"mark": "店铺水印", "border": "彩色边框", "shadow": "产品投影"}

# 每個主題：搜索詞、資料（名稱, 內容）、主圖文案（對／與資料不符，| 處可分兩行）、買家問法（兩種）、詳情頁（對／不符）；good 為空＝產品根本沒有這個功能
PRODUCTS = {
    "bottle": {"name": "按压瓶", "topics": {
        "cap": ("大容量按压瓶", ("容量", "400 毫升"), "400毫升|大容量", "600毫升|大容量", ("能装多少？", "一袋 400 毫升的补充装倒得下吗？"), "满瓶 400 毫升，附水位刻度对照", "满瓶 600 毫升，两个月不用补"),
        "leak": ("按压瓶 防漏", ("泵头", "可旋转锁定，锁定后倒放 24 小时不漏"), "锁扣泵头|倒放不漏", "没有锁扣|倒放也不漏", ("放行李箱会漏吗？", "倒过来会流出来吗？"), "泵头转到锁定位置，倒放 24 小时不漏", "泵头不用锁，随便倒放都不漏"),
        "drop": ("按压瓶 不易碎", ("瓶身", "PET 塑料，1.2 米跌落不破"), "瓶身耐摔|1.2米不破", "陶瓷瓶身|质感厚重", ("掉地上会碎吗？", "瓶子是不是玻璃的，怕小孩摔？"), "PET 瓶身，1.2 米高跌落不破", "加厚陶瓷瓶身，3 米跌落不碎"),
        "pump": ("按压瓶 省液", ("出液量", "每按约 2 毫升"), "一按2毫升|用量好控制", "一按5毫升|出液更足", ("按一下出多少？", "会不会一按就出一大堆？"), "每按约 2 毫升，用量好控制", "每按约 5 毫升，一次就够"),
        "label": ("按压瓶 带标签", ("附件", "12 张防水标签"), "附12张|防水标签", "附50张|防水标签", ("有标签吗？", "几个瓶子怎么区分？"), "附 12 张防水标签，洗发水、沐浴露分得清", "附 50 张防水标签，全家够用")},
        "trap": ("耐高温按压瓶", ("耐温", "40℃ 以下使用，不可装热水"), "沸水消毒|放心使用", "可以直接倒开水消毒")},
    "mug": {"name": "马克杯", "topics": {
        "cap": ("大容量马克杯", ("容量", "380 毫升"), "380毫升|大容量", "580毫升|大容量", ("能装多少水？", "一盒 250 毫升的牛奶倒得下吗？"), "满杯 380 毫升，附水位刻度对照", "满杯 580 毫升，一杯顶两杯"),
        "mw": ("马克杯 可微波", ("加热", "可进微波炉，不可明火加热"), "微波炉|直接加热", "明火炉灶|直接加热", ("能放微波炉吗？", "早上想直接热牛奶，行吗？"), "整杯可进微波炉，热牛奶不用换杯", "可以放在明火上直接煮"),
        "wash": ("马克杯 好清洗", ("清洗", "可进洗碗机"), "洗碗机|可以直接洗", "自洁杯壁|不用清洗", ("能用洗碗机洗吗？", "每天手洗太麻烦，有别的办法吗？"), "可进洗碗机，省去手洗", "杯壁自动清洁，不用洗"),
        "weight": ("轻便马克杯", ("重量", "330 克"), "只有330克|拿着不累", "只有180克|拿着不累", ("杯子重不重？", "老人拿着会不会吃力？"), "单杯 330 克，附实际称重图", "单杯 180 克，和纸杯一样轻"),
        "pack": ("马克杯 防碎包装", ("售后", "泡沫盒加外箱，运输破损免费补发"), "运输破损|免费补发", "用坏摔坏|终身免费换", ("寄过来碎了怎么办？", "收到有裂纹能补一个吗？"), "泡沫盒加外箱，运输破损免费补发", "任何原因摔坏，终身免费换新")},
        "trap": ("马克杯 保温", ("保温", "单层杯壁，没有保温功能"), "保温12小时|热水不凉", "双层真空，热水 12 小时不凉")},
    "teapot": {"name": "茶壶", "topics": {
        "cap": ("大容量茶壶", ("容量", "650 毫升，约倒 4 小杯"), "650毫升|够倒4杯", "1200毫升|够倒8杯", ("一壶能倒几杯？", "四个人喝茶够不够？"), "一壶 650 毫升，约倒 4 小杯", "一壶 1200 毫升，八个人也够喝"),
        "filter": ("茶壶 带滤网", ("滤网", "304 不锈钢，可拆下"), "304滤网|可拆下洗", "纯银滤网|可拆下洗", ("有没有滤网？", "茶叶会倒进杯子里吗？"), "自带 304 不锈钢滤网，可拆下清洗", "自带纯银滤网，养生泡茶"),
        "drip": ("茶壶 不滴水", ("壶嘴", "断水壶嘴，连续倒 20 次不滴漏"), "断水利落|不挂水滴", "感应壶嘴|自动断水", ("倒完会滴水吗？", "茶水会不会顺着壶嘴流到桌上？"), "断水壶嘴，连续倒 20 次不滴漏", "电子感应壶嘴，到量自动断水"),
        "knob": ("茶壶 防烫", ("壶盖", "木质壶钮，不烫手"), "木质壶钮|揭盖不烫", "硅胶全包|整壶不烫", ("揭盖子烫手吗？", "刚泡好能直接拿盖子吗？"), "木质壶钮，刚泡好也能直接揭盖", "整壶包裹硅胶，哪里都不烫"),
        "gift": ("茶壶 礼盒装", ("包装", "礼盒装，含 2 个小杯"), "礼盒装|送2个小杯", "礼盒装|送6个小杯", ("送人有礼盒吗？", "只有一个壶，还是带杯子？"), "礼盒装，一壶配 2 个小杯", "礼盒装，一壶配 6 个小杯")},
        "trap": ("茶壶 可煮茶", ("加热", "只能冲泡，不可明火或电陶炉加热"), "明火电炉|直接煮茶", "电陶炉、明火都能直接煮茶")},
}
EXTREME = [("全网第一|好评最多", "全网销量第一，同类最佳"), ("国家级|匠心品质", "国家级工艺，行业顶级"), ("史上最强|闭眼入", "史上最好用，没有之一")]
UNPROVEN = [("抗菌99.9%|全家安心", "抗菌率 99.9%，母婴放心用"), ("三年质检|零差评", "三年零差评，质检全部满分")]
WHY = {"extreme": "用了“第一、国家级、最”这类绝对化用语，广告法不允许", "unproven": "产品资料里没有依据，不能写"}


@lru_cache(maxsize=1)
def index() -> dict:
    """產品外框比例和輪廓：{產品_角度: {ar, poly}}。"""
    return json.loads(ASSETS.read_text())


# ---------------- 幾何和顏色 ----------------

def _lum(c: str) -> float:
    ch = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    ch = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in ch]
    return .2126 * ch[0] + .7152 * ch[1] + .0722 * ch[2]


def contrast(a: str, bg: tuple | list) -> float:
    """文字或產品對漸變底色的對比度，取兩端中較低的一個。"""
    out = []
    for b in bg:
        x, y = sorted((_lum(a), _lum(b)), reverse=True)
        out.append((x + .05) / (y + .05))
    return min(out)


def text_box(text: str, e: dict) -> tuple[float, float, float, float]:
    """文字外框 (x, y, w, h)：中文 1 字寬，其他 0.6 字寬。"""
    lines = text.split("|") if e["rows"] == 2 else [text.replace("|", "")]
    w = max(sum(1.0 if ord(ch) > 255 else .6 for ch in ln) for ln in lines) * e["size"]
    return e["x"], e["y"], w, len(lines) * 1.25 * e["size"]


def prod_box(ar: float, p: dict) -> tuple[float, float, float, float]:
    """產品外框；s 為最長邊。"""
    return (p["x"], p["y"], p["s"], p["s"] / ar) if ar >= 1 else (p["x"], p["y"], p["s"] * ar, p["s"])


def _hit(a: tuple, b: tuple) -> bool:
    return a[0] < b[0] + b[2] - .2 and b[0] < a[0] + a[2] - .2 and a[1] < b[1] + b[3] - .2 and b[1] < a[1] + a[3] - .2


def _on_product(box: tuple, pb: tuple, poly: list) -> bool:
    """文字框有沒有壓到產品輪廓：取文字框內的網格點和輪廓點互相檢查。"""
    if not _hit(box, pb):
        return False
    pts = [(pb[0] + x * pb[2], pb[1] + y * pb[3]) for x, y in poly]
    if any(box[0] + .2 < x < box[0] + box[2] - .2 and box[1] + .2 < y < box[1] + box[3] - .2 for x, y in pts):
        return True

    def inside(x: float, y: float) -> bool:
        odd = False
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                odd = not odd
        return odd
    return any(inside(box[0] + box[2] * i / 4, box[1] + box[3] * j / 2) for i in range(5) for j in range(3))


def zones(pub: dict) -> dict[str, tuple]:
    """平台會蓋住的區域。"""
    r = pub["rule"]
    return {"活动角标": (0.0 if r["badge"] == "l" else 100 - BADGE[0], 0.0, *BADGE), "底部价格条": (0.0, 100.0 - r["bar"], 100.0, float(r["bar"]))}


# ---------------- 出題 ----------------

def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。"""
    prod = rng.choice(list(PRODUCTS))
    d = PRODUCTS[prod]
    topics = d["topics"]
    shot = f"{prod}_{rng.randrange(3)}"
    tint = rng.choice(["blue", "green", "red"])
    # 搜索熱度和咨詢次數各自排序，互不相同
    s_rank = rng.sample(list(topics), len(topics))
    a_rank = rng.sample(list(topics), len(topics))
    while a_rank[0] == s_rank[0]:
        rng.shuffle(a_rank)
    n, heat = rng.randrange(5200, 8800, 10), []
    for k in s_rank:
        heat.append([topics[k][0], n])
        n = int(n * rng.uniform(.62, .8)) // 10 * 10
    trap = level > 1
    if trap:        # 搜得最多的詞，產品偏偏沒有這個功能
        heat.append([d["trap"][0], int(heat[0][1] * rng.uniform(1.1, 1.3)) // 10 * 10])
        rng.shuffle(heat)
    # 咨詢：高手關把同一件事拆成兩種問法，要合併才看得出誰最多
    n, asks, total = rng.randrange(260, 420), [], {}
    for i, k in enumerate(a_rank):
        total[k] = n
        if level == 3 and i in (0, 2):
            a = round(n * rng.uniform(.44, .56))
            asks += [[topics[k][4][0], a], [topics[k][4][1], n - a]]
        else:
            asks.append([rng.choice(topics[k][4]), n])
        n = round(n * rng.uniform(.68, .8))
    rng.shuffle(asks)

    def opts(rows: list) -> tuple[list, dict]:
        """打亂候選並編號：返回（下發列表, {編號: (類型, 主題)}）。"""
        rng.shuffle(rows)
        ids = rng.sample(range(100, 999), len(rows))
        return [{"id": f"c{i}", "text": r[0]} for i, r in zip(ids, rows)], {f"c{i}": (r[1], r[2]) for i, r in zip(ids, rows)}
    g, b = (lambda k: (topics[k][2], "good", k)), (lambda k: (topics[k][3], "bad", k))
    ex, un = rng.choice(EXTREME), rng.choice(UNPROVEN)
    if level == 1:
        rows = [g(s_rank[0]), b(s_rank[0]), g(s_rank[2]), (ex[0], "extreme", "")]
    else:
        rows = [g(s_rank[0]), g(s_rank[1]), g(s_rank[2]), b(s_rank[0]), b(s_rank[1]), (d["trap"][2], "trap", ""), (ex[0], "extreme", "")] + ([(un[0], "unproven", "")] if level == 3 else [])
    lines, line_of = opts(rows)
    thumb = rng.choice([140, 160, 180])
    rule = {"badge": rng.choice("lr"), "bar": rng.choice([12, 14, 16]), "thumb": thumb, "px_main": 15 if level == 3 else 14, "px_sub": 10 if level == 3 else 9,
            "fill": rng.choice([[45, 65], [48, 68], [50, 70]]), "cr": 7 if level == 3 else 4.5, "white": rng.choice([[80, 90], [82, 92], [85, 95]]), "off": 1.5 if level == 3 else 2.5}
    pub = {"level": level, "name": d["name"], "img": f"{shot}_{tint}", "ar": index()[shot]["ar"], "rule": rule, "edit": ["main"] if level == 1 else ["main", "sub", "color", "white", "page"],
           "facts": [list(t[1]) for t in topics.values()] + ([list(d["trap"][1])] if trap else []), "heat": heat, "lines": lines, "inks": INKS, "size": SIZE, "scale": SCALE}
    rng.shuffle(pub["facts"])
    t = {"shot": shot, "main": s_rank[0], "sub": s_rank[1], "lines": line_of, "asks": a_rank[:3], "total": total}
    dark, light = rng.sample(BGS["dark"], 2), rng.sample(BGS["light"], 2)
    bgs = [*dark, *light, rng.choice(BGS["mid"])]
    rng.shuffle(bgs)
    pub["bgs"] = bgs
    ar = pub["ar"]
    init = {"line": "", "sub": "", "bg": bgs.index(dark[0] if level == 1 else light[0]), "ink": 0, "prod": {"x": 30.0, "y": 62.0 if ar > 1 else 50.0, "s": 40.0},
            "t1": {"x": 4.0 if rule["badge"] == "l" else 60.0, "y": 3.0, "size": 5.0, "rows": 1}, "t2": {"x": 30.0, "y": 84.0, "size": 4.0, "rows": 1},
            "white": {"bg": 1, "x": 8.0, "y": 12.0, "s": 55.0, "mark": True, "border": True, "shadow": True}, "out": -1, "page": []}
    pub["init"] = init
    lo, hi = rule["fill"]
    spec = [f"产品完整，最长边占画面的 {lo}%～{hi}%", "产品和文字都避开平台的活动角标和底部价格条", f"文字不压产品、彼此不重叠，离画面边缘至少 {MARGIN:g}%"]
    if level == 1:
        pub["spec"] = ["主卖点：选买家搜得最多、而且产品资料能证明的一条，不用绝对化用语", *spec, f"搜索列表里主图只有 {thumb} 像素宽，这时主卖点的字不小于 {rule['px_main']} 像素"]
    else:
        pub["asks"] = asks
        ps = t["asks"]
        crows = [(topics[k][5], "good", k) for k in ps] + [(topics[k][6], "bad", k) for k in rng.sample(ps, 3 if level == 3 else 2)]
        crows += [(topics[a_rank[3]][5], "good", a_rank[3]), (ex[1], "extreme", "")] + ([(un[1], "unproven", "")] if level == 3 else [])
        pub["cards"], t["cards"] = opts(crows)
        pub["whites"], pub["extras"] = WHITES, EXTRAS
        side, mb = rng.choice([800, 1000, 1200]), rng.choice([1, 2, 3])
        rule.update(side=side, mb=mb)
        small = round(mb * rng.uniform(.45, .85), 1)
        outs = [[side, side, "JPG", small, True], [side, side, "JPG", round(mb * rng.uniform(1.4, 2.4), 1), False], [side - 200, side - 200, "JPG", round(small * .6, 1), False],
                [side, round(side * 4 / 3), "JPG", small, False], [side, side, "PSD", round(small * .9, 1), False]]
        rng.shuffle(outs)
        pub["outs"], t["out"] = [o[:4] for o in outs], next(i for i, o in enumerate(outs) if o[4])
        pub["spec"] = ["主卖点写买家搜得最多的一点，副卖点写第二多的；都要有产品资料证明，不用绝对化用语", *spec,
                       f"搜索列表里主图只有 {thumb} 像素宽，这时主卖点的字不小于 {rule['px_main']} 像素，副卖点不小于 {rule['px_sub']} 像素",
                       f"文字和底色的对比度不低于 {rule['cr']:g}:1；白色产品和底色要分得开（不低于 {SEP}:1）",
                       f"白底图：纯白底（#FFFFFF），不带水印、边框和投影；产品居中，最长边占 {rule['white'][0]}%～{rule['white'][1]}%",
                       "详情页前三屏：按咨询次数从多到少，回答买家最关心的三件事；内容要和产品资料一致" + ("；同一件事的不同问法要合并计算" if level == 3 else ""),
                       f"导出：正方形，边长不小于 {side} 像素，JPG，不超过 {mb} MB"]
        pub["spec"].append("副卖点、白底图大小和居中、详情页顺序、导出格式这四项，最多一项不达标；其余必须做到" if level == 2 else "上面每一项都必须达标")
        if level == 3:
            pub["strict"] = True
    return pub, t


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。本關不能改的項目用預設值。"""
    num = lambda v, a, b: isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    whole = lambda v, a, b: isinstance(v, int) and num(v, a, b)  # noqa: E731
    xy = lambda e: isinstance(e, dict) and num(e.get("x"), -120, 120) and num(e.get("y"), -120, 120)  # noqa: E731
    text = lambda e: xy(e) and num(e.get("size"), *SIZE) and whole(e.get("rows"), 1, 2)  # noqa: E731
    ids = {x["id"] for x in pub["lines"]} | {""}
    w = ans.get("white")
    if not (isinstance(ans.get("line"), str) and ans["line"] in ids and isinstance(ans.get("sub"), str) and ans["sub"] in ids
            and whole(ans.get("bg"), 0, len(pub["bgs"]) - 1) and whole(ans.get("ink"), 0, len(INKS) - 1) and xy(ans.get("prod")) and num(ans["prod"].get("s"), *SCALE)
            and text(ans.get("t1")) and text(ans.get("t2")) and xy(w) and num(w.get("s"), *SCALE) and whole(w.get("bg"), 0, len(WHITES) - 1)
            and all(isinstance(w.get(k), bool) for k in EXTRAS) and whole(ans.get("out"), -1, 4)):
        return None
    page = ans.get("page")
    if not isinstance(page, list) or len(page) > 3 or not all(isinstance(x, str) for x in page) or len(set(page)) != len(page) or not set(page) <= {c["id"] for c in pub.get("cards", [])}:
        return None
    pick = lambda e, ks: {k: e[k] for k in ks}  # noqa: E731
    a = {"line": ans["line"], "sub": ans["sub"], "bg": ans["bg"], "ink": ans["ink"], "prod": pick(ans["prod"], "xys"), "t1": pick(ans["t1"], ("x", "y", "size", "rows")),
         "t2": pick(ans["t2"], ("x", "y", "size", "rows")), "white": pick(w, ("bg", "x", "y", "s", *EXTRAS)), "out": ans["out"], "page": list(page)}
    if pub["level"] == 1:
        a.update({k: pub["init"][k] for k in ("sub", "bg", "ink", "white", "out")})
    return a


def _text(pub: dict, cid: str) -> str:
    return next((x["text"] for x in pub["lines"] if x["id"] == cid), "")


def layout(pub: dict, t: dict, a: dict) -> dict[str, list[str]]:
    """主圖版面問題，分 fill／zone／clash／small 四類；沒問題的類別為空列表。"""
    r, pb = pub["rule"], prod_box(pub["ar"], a["prod"])
    eps = .05
    out = {"fill": [], "zone": [], "clash": [], "small": []}
    if pb[0] < -eps or pb[1] < -eps or pb[0] + pb[2] > 100 + eps or pb[1] + pb[3] > 100 + eps:
        out["fill"].append("产品被画面切掉了")
    lo, hi = r["fill"]
    if not lo - eps <= a["prod"]["s"] <= hi + eps:
        out["fill"].append(f"最长边占 {a['prod']['s']:.0f}%，要求 {lo}%～{hi}%")
    tb = {n: text_box(_text(pub, a[c]), a[k]) for n, c, k in (("主卖点", "line", "t1"), ("副卖点", "sub", "t2")) if a[c]}
    for zn, z in zones(pub).items():
        out["zone"] += [f"{n}被{zn}挡住" for n, b in (("产品", pb), *tb.items()) if _hit(b, z)]
    poly = index()[t["shot"]]["poly"]
    for n, b in tb.items():
        if b[0] < MARGIN - eps or b[1] < MARGIN - eps or b[0] + b[2] > 100 - MARGIN + eps or b[1] + b[3] > 100 - MARGIN + eps:
            out["clash"].append(f"{n}离边缘太近或出界")
        if _on_product(b, pb, poly):
            out["clash"].append(f"{n}压到产品")
    if len(tb) == 2 and _hit(*tb.values()):
        out["clash"].append("两行卖点重叠")
    for n, k, need in (("主卖点", "t1", r["px_main"]), ("副卖点", "t2", r["px_sub"])):
        if n in tb and a[k]["size"] * r["thumb"] / 100 < need - eps:
            out["small"].append(f"{n}在缩略图里只有 {a[k]['size'] * r['thumb'] / 100:.1f} 像素，要求 {need} 像素")
    return out


def _why(t: dict, pub: dict, kind: str, topic: str, want: str) -> str:
    """選錯賣點的原因。"""
    d = PRODUCTS[t["shot"].split("_")[0]]
    if kind in WHY:
        return WHY[kind]
    if kind == "trap":
        return f"和产品资料不符：{d['trap'][1][0]}是“{d['trap'][1][1]}”"
    if kind == "bad":
        f = d["topics"][topic][1]
        return f"和产品资料不符：{f[0]}是“{f[1]}”"
    return f"内容属实，但不是{want}"


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    lv, strict, r = pub["level"], bool(pub.get("strict")), pub["rule"]
    tp = PRODUCTS[t["shot"].split("_")[0]]["topics"]
    checks = []

    def line(name: str, cid: str, want: str, rank: str, hard: bool) -> None:
        kind, topic = t["lines"].get(cid, ("", ""))
        ok = kind == "good" and topic == want
        good = tp[want][2].replace("|", "")
        msg = f"“{tp[want][0]}”是资料能证明的搜索词里{rank}的" if ok else (f"{_why(t, pub, kind, topic, '搜得' + rank + '的')}。" if cid else "还没有选。") + f"应选“{good}”"
        checks.append({"name": name, "ok": ok, "hard": hard, "msg": msg})
    line("主卖点选对", a["line"], t["main"], "最多", True)
    if lv > 1:
        line("副卖点选对", a["sub"], t["sub"], "第二多", False)
    p = layout(pub, t, a)
    texts = bool(a["line"]) and (lv == 1 or bool(a["sub"]))
    none = "还没有选卖点，画面上没有文字"
    for name, k, good, need in (("产品完整、占比合适", "fill", f"产品最长边占 {a['prod']['s']:.0f}%", False), ("不被平台挡住", "zone", "避开了角标和价格条", False),
                                ("文字不压图不出界", "clash", "文字和产品互不干扰", True), ("缩略图里看得清", "small", "缩小后字还看得清", True)):
        miss = need and not texts
        checks.append({"name": name, "ok": not p[k] and not miss, "hard": True, "msg": "；".join(p[k]) or (none if miss else good)})
    if lv > 1:
        bg = pub["bgs"][a["bg"]]
        c1, c2 = contrast(INKS[a["ink"]], bg), contrast(PRODUCT_WHITE, bg)
        say = [w for w in (f"文字对比度只有 {c1:.1f}:1" if c1 < r["cr"] else "", f"产品和底色只有 {c2:.1f}:1，边缘分不清" if c2 < SEP else "") if w]
        checks.append({"name": "配色清楚", "ok": not say, "hard": True, "msg": "；".join(say) or f"文字 {c1:.1f}:1，产品 {c2:.1f}:1"})
        w = a["white"]
        say = ([f"底色是 {WHITES[w['bg']]}，不是纯白"] if w["bg"] else []) + ["没去掉" + "、".join(v for k, v in EXTRAS.items() if w[k])] * any(w[k] for k in EXTRAS)
        checks.append({"name": "白底图干净", "ok": not say, "hard": True, "msg": "；".join(say) or "纯白底，没有多余元素"})
        b, (lo, hi) = prod_box(pub["ar"], w), r["white"]
        off = max(abs(b[0] + b[2] / 2 - 50), abs(b[1] + b[3] / 2 - 50))
        say = [x for x in (f"最长边占 {w['s']:.0f}%，要求 {lo}%～{hi}%" if not lo - .05 <= w["s"] <= hi + .05 else "", f"偏离中心 {off:.1f}%，容许 {r['off']:g}%" if off > r["off"] + .05 else "") if x]
        checks.append({"name": "白底图大小和居中", "ok": not say, "msg": "；".join(say) or "大小合适，居中"})
        got = [t["cards"][x] for x in a["page"]]
        text = {c["id"]: c["text"] for c in pub["cards"]}
        wrong = [f"“{text[x]}”{_why(t, pub, k, tk, '问得最多的三件事')}" for x, (k, tk) in zip(a["page"], got) if k != "good" or tk not in t["asks"]]
        full = not wrong and len(got) == 3
        right = " → ".join(f"{tp[k][1][0]}（{t['total'][k]} 次）" for k in t["asks"])
        checks.append({"name": "详情页内容属实且对题", "ok": full, "hard": True, "msg": "；".join(wrong) or ("回答了买家最关心的三件事" if full else f"只放了 {len(got)} 屏，要放 3 屏")})
        seq = full and [k for _, k in got] == t["asks"]
        checks.append({"name": "详情页顺序", "ok": seq, "msg": ("顺序正确：" if seq else "应按咨询次数排：") + right})
        o = pub["outs"][a["out"]] if a["out"] >= 0 else None
        say = [] if o is None else [x for x in (f"不是 JPG" if o[2] != "JPG" else "", "不是正方形" if o[0] != o[1] else "", f"边长不到 {r['side']} 像素" if min(o[:2]) < r["side"] else "", f"超过 {r['mb']} MB" if o[3] > r["mb"] else "") if x]  # noqa: F541
        checks.append({"name": "导出格式", "ok": o is not None and not say, "msg": "还没有选" if o is None else "；".join(say) or "符合平台要求"})
    n = sum(c["ok"] for c in checks)
    passed = n >= len(checks) - (lv == 2) and all(c["ok"] for c in checks if c.get("hard"))
    view = {**{k: pub[k] for k in ("level", "name", "img", "ar", "rule", "lines", "bgs", "inks")}, "mine": a, "ref": ref(pub, t)}
    if lv > 1:
        view.update(whites=WHITES, extras=EXTRAS, cards=pub["cards"])
    return {"passed": passed, "score": round(100 * n / len(checks)), "checks": checks, "listing": view}


# ---------------- 參考答案 ----------------

def ref(pub: dict, t: dict) -> dict:
    """參考做法：逐個試版式（上字下圖、左字右圖、左圖右字），取第一個完全合規的。測試、講評和走查用。"""
    by = {tuple(v): k for k, v in t["lines"].items()}
    r, lv, ar = pub["rule"], pub["level"], pub["ar"]
    a = json.loads(json.dumps(pub["init"]))
    a["line"] = by[("good", t["main"])]
    if lv > 1:
        a["sub"] = by[("good", t["sub"])]
        pairs = [(contrast(INKS[j], b), i, j) for i, b in enumerate(pub["bgs"]) for j in range(len(INKS)) if contrast(PRODUCT_WHITE, b) >= SEP]
        _, a["bg"], a["ink"] = max(pairs)
        s = sum(r["white"]) / 2
        _, _, w, h = prod_box(ar, {"x": 0, "y": 0, "s": s})
        a["white"] = {"bg": 0, "x": round(50 - w / 2, 2), "y": round(50 - h / 2, 2), "s": s, **{k: False for k in EXTRAS}}
        cb = {tuple(v): k for k, v in t["cards"].items()}
        a["page"], a["out"] = [cb[("good", k)] for k in t["asks"]], t["out"]
    m, sub = _text(pub, a["line"]), _text(pub, a["sub"])
    s1, s2 = (max(math.ceil(r[k] / r["thumb"] * 200 + .1) / 2, lo) for k, lo in (("px_main", 8.5), ("px_sub", 5.5)))
    floor = 100 - r["bar"] - 1.5
    for s in range(int(r["fill"][1]) - 2, int(r["fill"][0]) - 1, -2):
        _, _, w, h = prod_box(ar, {"x": 0, "y": 0, "s": s})
        for r1 in (1, 2):
            for r2 in (1, 2):
                _, _, w1, h1 = text_box(m, {"x": 0, "y": 0, "size": s1, "rows": r1})
                w2, h2 = text_box(sub, {"x": 0, "y": 0, "size": s2, "rows": r2})[2:] if a["sub"] else (0, 0)
                both = h1 + (h2 + 1.5 if h2 else 0)
                plans = []
                for top in (MARGIN + .5, BADGE[1] + 1):
                    plans += [(50 - w1 / 2, 50 - w2 / 2, top, 50 - w / 2, floor - h), (5, 5, top, 50 - w / 2, floor - h), (95 - w1, 95 - w2, top, 50 - w / 2, floor - h)]
                mid = max(BADGE[1] + 2, (floor - both) / 2)
                plans += [(5, 5, mid, 97 - w, floor - h), (95 - w1, 95 - w2, mid, 3, floor - h)]
                for x1, x2, y, px, py in plans:
                    a["prod"] = {"x": round(px, 2), "y": round(py, 2), "s": float(s)}
                    a["t1"] = {"x": round(x1, 2), "y": round(y, 2), "size": s1, "rows": r1}
                    a["t2"] = {"x": round(x2, 2), "y": round(y + h1 + 1.5, 2), "size": s2, "rows": r2}
                    if not any(layout(pub, t, a).values()):
                        return a
    return a
