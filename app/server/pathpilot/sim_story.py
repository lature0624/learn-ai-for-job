# 用途：M17-12b 腳本與分鏡模擬器（B0-3，2026-12-14）：按買家評論和產品資料寫一條帶貨短片的腳本，給每格挑拍得到的畫面、
#       用 9:16 取景框框出主體、定每格秒數。由 sim_tasks 調用，全部由程序判分。
#       產品、評論數和平台遮擋都是模擬的；分鏡草圖由 tools/exam_art/story_build.py 生成，主體範圍（key）只留在後端。
#       坐標：草圖畫布 160×146；取景框 h＝框高、寬＝h×9/16，x、y＝左上角。平台遮擋按框的百分比計。
from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "story.json"
W, H, AR = 160.0, 146.0, 9 / 16
FRAME = (24.0, 146.0)        # 取景框高度範圍
LEFT = 4.0                   # 左邊留 4%
SEC = (1.0, 12.0)            # 每格秒數範圍，步長 0.5
HOOK_MAX, CELL_MAX, SLACK = 3.0, 5.0, 1.5
NAMES = ["开头", "亮产品", "卖点一", "卖点二", "卖点三", "结尾"]

# topics：主題 → (評論兩種問法, 資料（名稱, 內容）, 開頭鉤子, 口播, 與資料不符的口播, 屬實但太長的口播, 畫面, 主體, 草圖)
PRODUCTS = {
    "umb": {"name": "自动折叠伞", "who": "每天坐地铁的上班族", "reveal": "这把伞，专给赶路的人。", "topics": {
        "onehand": (("手里提着东西，怎么撑伞？", "能不能一只手打开？"), ("开合", "按一下伞柄上的按钮，自动撑开、自动收起"), "两手都占着，怎么撑伞？", "一只手按一下，自动撑开。", "喊一声开伞，它就自动撑开。",
                    "伞柄上面有一个黄色的小按钮，用大拇指轻轻按一下，伞就会自己慢慢撑开来。", "拇指按下伞柄上的按钮，伞撑开", "按着按钮的手", "u_onehand"),
        "wind": (("风一大就翻，这把呢？", "伞骨结不结实？"), ("伞骨", "10 根伞骨，6 级风不翻"), "风一吹，伞又翻了？", "十根伞骨，六级风也不翻。", "加粗伞骨，十二级台风也不翻。",
                 "整把伞一共用了十根加粗过的伞骨，就算在六级的大风里走路，伞面也不会被吹翻。", "她撑着伞顶风走，伞面没有翻", "整个人和撑开的伞", "u_wind"),
        "dry": (("湿伞放包里，会不会弄湿东西？", "收伞以后一直滴水吗？"), ("伞布", "拒水伞布，甩 3 下基本不滴水"), "湿伞一收，包也湿了？", "甩三下，基本不滴水。", "伞布永远不沾水，一滴也没有。",
                "伞布做过拒水的处理，下雨回来以后站在门口轻轻甩三下，上面的水珠基本就掉光了。", "水珠从伞面上滚落", "伞面上的水珠", "u_dry"),
        "light": (("每天背着，重不重？", "多少克？包已经很沉了"), ("重量", "280 克"), "包已经够沉，还要带伞？", "只有两百八十克，天天背也不累。", "只有八十克，比手机轻一半。",
                  "我们把整把伞放到电子秤上面称过，一共是两百八十克，每天放在包里背着也不会累。", "伞放在电子秤上，屏幕显示 280 克", "电子秤和上面的伞", "u_light"),
        "size": (("背包侧袋放得下吗？", "收起来有多长？"), ("收起长度", "26 厘米"), "伞太长，包里塞不下？", "收起二十六厘米，侧袋就能放。", "收起只有十厘米，裤兜就能放。",
                 "把伞收起来以后量一下，长度一共是二十六厘米，普通的双肩背包侧面口袋就能放下。", "手把收好的伞插进背包侧袋", "侧袋和正在放进去的伞", "u_size")},
        "hook": ("下雨，她两手提着东西，愁眉苦脸站在地铁口", "地铁出口和整个人", "u_hook"), "show": ("她把折叠伞举到胸前，对着镜头笑", "她的脸和手里的伞", "u_show"), "cta": ("收好的伞立在桌上，旁边是包装盒", "立着的伞", "u_cta"), "walk": "撑着伞",
        "have": ("地铁口、室内桌面", "产品和包装盒、提袋、背包、电子秤、洒水喷头、大风扇")},
    "cup": {"name": "弹盖保温杯", "who": "在办公室久坐的上班族", "reveal": "这个杯子，专给忙人用。", "topics": {
        "warm": (("早上装的热水，下午还热吗？", "到底能保温多久？"), ("保温", "95℃ 热水放 8 小时，仍有 60℃ 以上"), "忙到下午，水又凉了？", "放八小时，还有六十度以上。", "放三天三夜，还是一样滚烫。",
                 "早上八点钟灌进去刚刚烧开的热水，一直放到下午四点钟再打开来量，还有六十度以上。", "打开的杯口冒着热气，温度计显示 62℃", "杯口和温度计读数", "c_warm"),
        "leak": (("倒在包里会漏吗？", "杯子躺着放，水会不会出来？"), ("密封", "盖紧后倒置 24 小时不漏"), "包里的书，又被水泡了？", "盖紧倒过来，一滴都不漏。", "盖子不用盖紧，倒过来也不漏。",
                 "把盖子盖紧以后整个杯子倒过来放，底下垫着一张纸巾，过了一整天纸巾也还是干的。", "杯子倒过来悬在纸巾上方，纸巾是干的", "倒过来的杯子和下面的纸巾", "c_leak"),
        "open": (("开车时单手能打开吗？", "盖子要不要拧？"), ("杯盖", "按一下按钮，盖子弹开，不用拧"), "腾不出手，怎么拧盖？", "拇指一按，盖子就弹开。", "眼睛看一下，盖子就弹开。",
                 "杯盖的上面有一个黄颜色的小按钮，喝水的时候用大拇指按一下，盖子自己就会弹开。", "拇指按下杯盖上的按钮", "按着按钮的手", "c_open"),
        "wash": (("杯口小不小？刷子伸得进去吗？", "里面的茶垢怎么洗？"), ("杯口", "直径 5 厘米，普通杯刷能伸到底"), "杯底的茶垢，洗不到？", "杯口够宽，刷子一伸到底。", "杯子自己会洗，不用动手。",
                 "杯口的直径一共有五厘米宽，家里平时用的那种普通杯刷，可以一直伸到杯子最底下。", "杯刷伸进宽杯口，冒出泡沫", "杯口和刷头", "c_wash"),
        "fit": (("背包侧袋放得下吗？", "杯子粗不粗？"), ("杯身直径", "6.5 厘米"), "杯子太粗，侧袋放不下？", "杯身六厘米半，侧袋放得下。", "杯身两厘米，衣兜都放得下。",
                "我们用尺子量过杯子最粗的那个地方，直径是六厘米半，普通的背包侧面口袋放得下。", "手把杯子插进背包侧袋", "侧袋和正在放进去的杯子", "c_fit")},
        "hook": ("她坐在办公桌前，拿着杯子皱眉", "她的脸和手里的杯子", "c_hook"), "show": ("她把保温杯举到胸前，对着镜头笑", "她的脸和手里的杯子", "c_show"), "cta": ("保温杯立在桌上，旁边是包装盒", "立着的保温杯", "c_cta"), "walk": "拿着杯子",
        "have": ("办公室", "产品和包装盒、背包、温度计、纸巾、杯刷")},
    "lamp": {"name": "夹式充电台灯", "who": "晚上在家看书的学生", "reveal": "这盏灯，专给夜读的人。", "topics": {
        "clamp": (("桌子很厚，夹得住吗？", "桌面小，没地方放底座"), ("夹子", "能夹 1～6 厘米厚的桌板"), "桌子太小，放不下灯？", "六厘米的桌板，也夹得住。", "三十厘米的墙，也夹得住。",
                  "灯的底部可以换成夹子，桌板的厚度只要在一厘米到六厘米之间，把螺丝拧紧就不会晃。", "手拧紧夹在桌边的夹子", "桌边的夹子", "l_clamp"),
        "touch": (("亮度能不能调？", "太亮刺眼，有暗一点的档吗？"), ("亮度", "3 档，轻触底座切换"), "灯太亮，看得眼睛酸？", "手指一碰，三档亮度随意换。", "不用动手，它知道你想要多亮。",
                  "灯的底座上面有一排会发光的触摸点，用手指头轻轻碰一下，就能在三档亮度之间切换。", "指尖轻触底座上的亮度键", "指尖和亮度键", "l_touch"),
        "wire": (("要一直插着电吗？", "宿舍晚上断电怎么办？"), ("续航", "充满一次，最低档可用 20 小时"), "宿舍一断电，就没法看书？", "充满一次，最长用二十小时。", "永远不用充电，一直都有电。",
                 "这盏灯里面是装了电池的，充满一次电以后，用最低档的亮度最长可以连续亮二十小时。", "充电头插进底座，指示灯变绿", "充电口和指示灯", "l_wire"),
        "bend": (("灯杆能弯吗？", "角度能不能自己调？"), ("灯杆", "金属软管，可弯到任意角度并定住"), "灯光总照不到书上？", "灯杆随手弯，弯到哪停到哪。", "灯杆会自己跟着你的书转。",
                 "灯杆用的是金属做成的软管，用手把它弯到想要的角度以后松开，它就会停在那个位置。", "手把灯杆弯向另一边", "握着灯杆的手和弯曲处", "l_bend"),
        "wide": (("能照亮整本书吗？", "光是不是只有一小圈？"), ("照射范围", "约 60 厘米宽"), "书的另一半，总是黑的？", "光有六十厘米宽，整本书都亮。", "光有六米宽，整间房都亮。",
                 "我们在桌子上量过灯光照到的范围，大概是六十厘米宽，一本书摊开来左右两页都能照亮。", "暗房间里，灯光铺满摊开的书", "灯头、光和整本书", "l_wide")},
        "hook": ("房间很暗，她低头凑近看书，皱着眉", "她的脸和书", "l_hook"), "show": ("她把台灯举到胸前，对着镜头笑", "她的脸和手里的灯", "l_show"), "cta": ("台灯立在桌上，旁边是包装盒", "立着的台灯", "l_cta"), "walk": "拿着台灯",
        "have": ("书房", "产品和包装盒、书、充电线")},
}
# 拍不了的、看不出拍什麼的畫面：(畫面, 主體, 草圖, 原因)
CANT = [("无人机从高空俯拍整条街", "整条街", "x_drone", "没有无人机"), ("夕阳下，她在海边{walk}散步", "海边的她", "x_beach", "场地里没有海边"), ("二十个人一起举起{name}欢呼", "人群", "x_crowd", "演员只有 1 人")]
VAGUE = [("她站着，让人感到安心和可靠", "她", "x_calm"), ("整个画面体现品牌的高级感", "画面气氛", "x_luxe")]
BAD_HOOK = [("大家好，欢迎来到我的频道。", "greet"), ("我们公司成立于二零一零年。", "brand"), ("全网第一，史上最好用！", "extreme")]
GOALS = {"shop": ("点进商品页", "点左下角链接，去看看。"), "talk": ("在评论区提问", "还有问题，评论区问我。"), "fav": ("收藏这条视频", "先收藏，需要时再找出来。")}
MANY = "点赞收藏加关注，再评论转发，最后点链接下单。"
WHY = {"greet": "打招呼没有说到买家的问题", "brand": "公司历史不是买家关心的事", "extreme": "用了“第一、最”这类绝对化用语，广告法不允许"}


@lru_cache(maxsize=1)
def index() -> dict:
    """草圖資料：{名稱: {f 文件名, key 主體外框, ph 人高}}。"""
    return json.loads(ASSETS.read_text())


def chars(text: str) -> int:
    """口播字數：只數漢字。"""
    return sum("一" <= c <= "鿿" for c in text)


def need(text: str, rate: float) -> float:
    """說完一句要多少秒。"""
    return chars(text) / rate


def _half(v: float) -> float:
    """向上取到 0.5 秒。"""
    return math.ceil(v * 2 - 1e-6) / 2


# ---------------- 出題 ----------------

def _opts(rng: random.Random, rows: list, tag: str) -> tuple[list, dict]:
    """打亂候選並編號（tag＝編號前綴，各組不重）：rows＝[(下發字段, 答案)]，返回（下發列表, {編號: 答案}）。"""
    rng.shuffle(rows)
    ids = [f"{tag}{i}" for i in rng.sample(range(100, 999), len(rows))]
    return [{"id": i, **r[0]} for i, r in zip(ids, rows)], {i: r[1] for i, r in zip(ids, rows)}


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。"""
    prod = rng.choice(list(PRODUCTS))
    d = PRODUCTS[prod]
    tp = d["topics"]
    rank = rng.sample(list(tp), len(tp))
    n, asks, total = rng.randrange(260, 420), [], {}
    for i, k in enumerate(rank):        # 高手關把同一件事拆成兩種問法，要合併才看得出誰最多
        total[k] = n
        if level == 3 and i in (0, 2):
            a = round(n * rng.uniform(.44, .56))
            asks += [[tp[k][0][0], a], [tp[k][0][1], n - a]]
        else:
            asks.append([rng.choice(tp[k][0]), n])
        n = round(n * rng.uniform(.68, .8))
    rng.shuffle(asks)
    goal = rng.choice(list(GOALS))
    rate = rng.choice([4.5, 5.0])
    t = {"prod": prod, "rank": rank, "total": total, "goal": goal}
    line = lambda text, kind, topic="": ({"text": text}, [kind, topic])  # noqa: E731
    hooks = [line(tp[rank[0]][2], "good", rank[0]), line(tp[rank[3]][2], "good", rank[3])] + [line(*x) for x in (rng.sample(BAD_HOOK, 2) if level < 3 else BAD_HOOK)]
    if level == 3:
        hooks.append(line(tp[rank[2]][2], "good", rank[2]))
    pts = [line(tp[k][3], "good", k) for k in rank[:3 if level == 1 else 4]] + [line(tp[k][4], "bad", k) for k in (rank[:1] if level == 1 else rng.sample(rank[:3], 3 if level == 3 else 2))]
    if level > 1:
        pts += [line(tp[k][5], "long", k) for k in rng.sample(rank[:3], 2 if level == 3 else 1)]
    ctas = [line(v[1], "good", k) for k, v in GOALS.items()] + ([line(MANY, "many")] if level > 1 else [])
    pub = {"level": level, "name": d["name"], "who": d["who"], "goal": GOALS[goal][0], "rate": rate, "names": NAMES, "reveal": d["reveal"], "asks": asks, "facts": [list(v[1]) for v in tp.values()],
           "edit": ["script"] if level == 1 else ["script", "shot", "time"], "frame": FRAME, "sec": SEC, "size": [W, H]}
    rng.shuffle(pub["facts"])
    for k, rows, tag in (("hooks", hooks, "h"), ("points", pts, "p"), ("ctas", ctas, "e")):
        pub[k], t[k] = _opts(rng, rows, tag)
    # 畫面：六格用得到的＋第四個賣點＋拍不了的＋看不出拍什麼的
    art = index()
    pic = lambda text, see, a, kind, topic: ({"text": text, "see": see, "img": art[a]["f"], "ph": art[a]["ph"]}, [kind, topic, a])  # noqa: E731
    pics = [pic(*d[k], "ok", k) for k in ("hook", "show", "cta")] + [pic(*tp[k][6:9], "ok", k) for k in rank[:3 if level == 1 else 4]]
    if level > 1:
        pics += [pic(x[0].format(walk=d["walk"], name=d["name"]), x[1], x[2], "cant", x[3]) for x in rng.sample(CANT, 3 if level == 3 else 2)]
        pics += [pic(*x, "vague", "") for x in rng.sample(VAGUE, 2 if level == 3 else 1)]
    pub["pics"], t["pics"] = _opts(rng, pics, "v")
    if level == 3:
        for x in pub["pics"]:
            del x["see"]
    rule = {"top": rng.choice([8, 9, 10]), "bottom": rng.choice([20, 22, 24]), "right": rng.choice([14, 15, 16]), "left": LEFT, "fill": 60 if level == 3 else 50}
    pub["rule"] = rule
    best = [_half(need(x, rate)) for x in (tp[rank[0]][2], d["reveal"], *(tp[k][3] for k in rank[:3]), GOALS[goal][1])]
    cap = math.ceil(sum(best) + .5)
    rule.update(cap=cap, low=cap - 4)
    pub["init"] = {"hook": "", "points": [], "cta": "", "cells": [{"pic": "", "x": 0.0, "y": 0.0, "h": FRAME[1], "sec": 2.0} for _ in NAMES]}
    s1 = ["开头：一句话说中评论里问得最多的那件事，不打招呼、不讲公司历史、不用绝对化用语", "卖点：选评论里问得最多的三件事，按次数从多到少排；内容要和产品资料一致" + ("；同一件事的不同问法要合并计算" if level == 3 else ""),
          f"结尾：只请观众做一件事，就是客户要的“{GOALS[goal][0]}”"]
    if level == 1:
        pub["spec"] = s1
        # 入門關畫面、取景和秒數已配好，預覽時按所選台詞自動帶出
        by = {v[1]: k for k, v in t["pics"].items()}
        pub["auto"] = {cid: _cell(t, rule, by[v[1]], need(next(x["text"] for x in pub["points"] if x["id"] == cid), rate)) for cid, v in t["points"].items()}
        pub["auto"].update({k: _cell(t, rule, by[k], s) for k, s in (("hook", 2.5), ("show", 2.0), ("cta", 2.5))})
    else:
        pub["spec"] = [*s1, f"口播每秒约 {rate:g} 个字；每格不超过 {CELL_MAX:g} 秒，台词要在这一格里说得完",
                       "六格用六张不同的画面；每张都要和这一格的台词说同一件事，而且用现有的场地、演员和器材拍得到；只写感受、看不出拍什么的不算", "取景：主体完整，不被平台的按钮、文案和顶部栏挡住",
                       f"景别：主体的宽或高，至少占可用区域（没被挡住的部分）的 {rule['fill']}%", f"节奏：开头不超过 {HOOK_MAX:g} 秒，每格说完后空着的时间不超过 {SLACK:g} 秒", f"总时长 {cap - 4}～{cap} 秒"]
        pub["spec"].append("卖点顺序、景别、节奏这三项，最多一项不达标；其余必须做到" if level == 2 else "上面每一项都必须达标")
        pub["have"] = [["场地", d["have"][0]], ["演员", "1 人"], ["器材", "手机、三脚架、补光灯"], ["道具", d["have"][1]]]
        if level == 3:
            pub["strict"] = True
    return pub, t


# ---------------- 取景 ----------------

def safe(rule: dict, c: dict) -> tuple[float, float, float, float]:
    """取景框裡沒被平台擋住的區域 (x1, y1, x2, y2)。"""
    w = c["h"] * AR
    return c["x"] + w * rule["left"] / 100, c["y"] + c["h"] * rule["top"] / 100, c["x"] + w * (1 - rule["right"] / 100), c["y"] + c["h"] * (1 - rule["bottom"] / 100)


def view(rule: dict, c: dict, key: list) -> tuple[list[str], float]:
    """主體在取景框裡的問題和佔比（主體寬、高佔可用區域的較大者，%）。"""
    x1, y1, x2, y2 = safe(rule, c)
    kx, ky, kw, kh = key
    eps, w = .4, c["h"] * AR
    cut = kx < c["x"] - eps or ky < c["y"] - eps or kx + kw > c["x"] + w + eps or ky + kh > c["y"] + c["h"] + eps
    out = ["主体被切掉了"] if cut else [n for n, bad in (("主体太靠左边", kx < x1 - eps), ("被顶部栏挡住", ky < y1 - eps), ("被右侧按钮挡住", kx + kw > x2 + eps), ("被底部文案挡住", ky + kh > y2 + eps)) if bad]
    return out, 100 * max(kw / (x2 - x1), kh / (y2 - y1))


def best_frame(rule: dict, key: list) -> dict:
    """參考取景：主體放在可用區域正中，佔 88%；放不下畫布時盡量靠近。"""
    kx, ky, kw, kh = key
    sw, sh = (100 - rule["left"] - rule["right"]) / 100 * AR, (100 - rule["top"] - rule["bottom"]) / 100
    h = min(FRAME[1], max(FRAME[0], max(kw / sw, kh / sh) / .88))
    x = kx + kw / 2 - h * AR * (rule["left"] + 100 - rule["right"]) / 200
    y = ky + kh / 2 - h * (rule["top"] + 100 - rule["bottom"]) / 200
    return {"x": round(min(W - h * AR, max(0, x)), 2), "y": round(min(H - h, max(0, y)), 2), "h": round(h, 2)}


def _cell(t: dict, rule: dict, pid: str, sec: float) -> dict:
    return {"pic": pid, **best_frame(rule, index()[t["pics"][pid][2]]["key"]), "sec": _half(sec)}


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。入門關只收台詞。"""
    num = lambda v, a, b: isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    has = lambda v, k: isinstance(v, str) and (v == "" or any(x["id"] == v for x in pub[k]))  # noqa: E731
    pts, cells = ans.get("points"), ans.get("cells")
    if not (has(ans.get("hook"), "hooks") and has(ans.get("cta"), "ctas") and isinstance(pts, list) and len(pts) <= 3 and all(x and has(x, "points") for x in pts) and len(set(pts)) == len(pts)
            and isinstance(cells, list) and len(cells) == len(NAMES)):
        return None
    for c in cells:
        if not (isinstance(c, dict) and has(c.get("pic"), "pics") and num(c.get("h"), *FRAME) and num(c.get("x"), -.01, W - c["h"] * AR + .01) and num(c.get("y"), -.01, H - c["h"] + .01)
                and num(c.get("sec"), *SEC) and float(c["sec"] * 2).is_integer()):
            return None
    out = {"hook": ans["hook"], "points": list(pts), "cta": ans["cta"], "cells": [{k: c[k] for k in ("pic", "x", "y", "h", "sec")} for c in cells]}
    if pub["level"] == 1:
        auto = [pub["auto"]["hook"], pub["auto"]["show"], *[pub["auto"][x] for x in pts], *[pub["init"]["cells"][0]] * (3 - len(pts)), pub["auto"]["cta"]]
        out["cells"] = [dict(c) for c in auto]
    return out


def script(pub: dict, a: dict) -> list[str]:
    """六格的台詞；還沒選的為空串。"""
    tx = {x["id"]: x["text"] for k in ("hooks", "points", "ctas") for x in pub[k]}
    return [tx.get(a["hook"], ""), pub["reveal"], *[tx[a["points"][i]] if i < len(a["points"]) else "" for i in range(3)], tx.get(a["cta"], "")]


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    d, r, rank = PRODUCTS[t["prod"]], pub["rule"], t["rank"]
    tp, lines, checks = d["topics"], script(pub, a), []

    def add(name: str, bad: list[str], good: str, hard: bool = True) -> None:
        checks.append({"name": name, "ok": not bad, "hard": hard, "msg": "；".join(bad) or good})
    q = lambda k: f"“{tp[k][0][0]}”"  # noqa: E731
    kind, topic = t["hooks"].get(a["hook"], ("", ""))
    bad = [] if kind == "good" and topic == rank[0] else [("还没有选" if not kind else WHY.get(kind) or f"说的不是问得最多的事。问得最多的是{q(rank[0])}（{t['total'][rank[0]]} 次）") + f"。参考：“{tp[rank[0]][2]}”"]
    add("开头说中买家的问题", bad, f"说中了问得最多的事（{t['total'][rank[0]]} 次）")
    got = [t["points"][x] for x in a["points"]]
    bad = [f"只选了 {len(got)} 个，要选 3 个"] if len(got) < 3 else []
    bad += [f"“{tp[k][4]}”和产品资料不符：{tp[k][1][0]}是“{tp[k][1][1]}”" for kd, k in got if kd == "bad"]
    add("卖点和产品资料一致", bad, "每一句都有资料依据")
    order = " → ".join(f"{tp[k][1][0]}（{t['total'][k]} 次）" for k in rank[:3])
    add("卖点顺序", [] if [k for _, k in got] == rank[:3] else ["应按评论次数排：" + order], "从买家最关心的说起：" + order, False)
    kind, topic = t["ctas"].get(a["cta"], ("", ""))
    bad = [] if kind == "good" and topic == t["goal"] else [("还没有选" if not kind else "一次要求太多，观众一件也不会做" if kind == "many" else f"客户要的是“{pub['goal']}”，这句请观众做的是“{GOALS[topic][0]}”")]
    add("结尾只请观众做一件事", bad, f"只请观众“{pub['goal']}”")
    if pub["level"] > 1:
        cells = a["cells"]
        want = ["hook", "show", *[k for _, k in got], *[""] * (3 - len(got)), "cta"]
        pk = [t["pics"].get(c["pic"], ("", "", "")) for c in cells]
        bad = [f"{n}还没有选画面" for n, p in zip(NAMES, pk) if not p[0]]
        bad += [f"{n}拍不了：{p[1]}" if p[0] == "cant" else f"{n}只写了感受，拍摄的人不知道要拍什么" for n, p in zip(NAMES, pk) if p[0] in ("cant", "vague")]
        add("画面都拍得到", bad, "现有的场地、演员和器材都够用")
        # 2026-12-20（M17-12d）：亮產品和結尾的兩張畫面都只是展示產品，題面沒有說哪張在前，對調也算對（原來會判錯）；同一張用兩次不算
        both = ("show", "cta")
        bad = [f"{n}的画面和台词说的不是同一件事" for n, p, w in zip(NAMES, pk, want) if p[0] == "ok" and w and p[1] != w and not (w in both and p[1] in both)]
        if pk[1][0] == "ok" and pk[1][1] in both and pk[1][1] == pk[-1][1]:
            bad.append("亮产品和结尾用了同一个画面")
        none = all(not p[0] for p in pk)
        add("画面配合台词", bad or (["还没有选画面"] if none else []), "每一格画面都在证明台词")
        looks = [(n, *view(r, c, index()[p[2]]["key"])) for n, c, p in zip(NAMES, cells, pk) if p[0]]
        see = {k: v for k, v in [(NAMES[i], _see(d, p)) for i, p in enumerate(pk) if p[0]]}
        add("主体完整、不被挡住", [f"{n}：{'、'.join(p)}（主体是{see[n]}）" for n, p, _ in looks if p] or (["还没有选画面"] if none else []), "六格的主体都看得清")
        add("景别合适", [f"{n}的主体只占 {f:.0f}%，再推近一些" for n, _, f in looks if f < r["fill"] - .5] or (["还没有选画面"] if none else []), f"主体都占可用区域的 {r['fill']}% 以上", False)
        nd = [need(x, pub["rate"]) for x in lines]
        miss = [f"{n}还没有台词" for n, x in zip(NAMES, lines) if not x]
        bad = [f"{n}要 {s:.1f} 秒才说得完，" + (f"超过每格 {CELL_MAX:g} 秒的上限，要换短的说法" if s > CELL_MAX else f"只给了 {c['sec']:g} 秒") for n, s, c in zip(NAMES, nd, cells) if s > min(c["sec"], CELL_MAX) + .01]
        add("台词说得完", miss + bad, "每一句都能在这一格说完")
        bad = [f"开头用了 {cells[0]['sec']:g} 秒，超过 {HOOK_MAX:g} 秒"] if cells[0]["sec"] > HOOK_MAX else []
        bad += [f"{n}有 {c['sec']:g} 秒，超过 {CELL_MAX:g} 秒" for n, c in zip(NAMES, cells) if c["sec"] > CELL_MAX]
        bad += [f"{n}说完后还空着 {c['sec'] - s:.1f} 秒" for n, s, c, x in zip(NAMES, nd, cells, lines) if x and c["sec"] - s > SLACK + .01 and c["sec"] <= CELL_MAX]
        add("节奏紧凑", miss[:1] + bad, "没有拖沓的镜头", False)
        tot = sum(c["sec"] for c in cells)
        add("总时长", miss[:1] or [] if r["low"] <= tot <= r["cap"] else [f"一共 {tot:g} 秒，要求 {r['low']}～{r['cap']} 秒"], f"一共 {tot:g} 秒")
    n = sum(c["ok"] for c in checks)
    soft = sum(not c["ok"] for c in checks if not c["hard"])
    passed = all(c["ok"] for c in checks if c["hard"]) and soft <= (1 if pub["level"] == 2 else 0)
    rf = ref(pub, t)
    pack = lambda x: {"cells": x["cells"], "lines": script(pub, x)}  # noqa: E731
    return {"passed": passed, "score": round(100 * n / len(checks)), "checks": checks,
            "story": {"level": pub["level"], "names": NAMES, "rule": r, "rate": pub["rate"], "pics": pub["pics"], "mine": pack(a), "ref": pack(rf)}}


def _see(d: dict, p: list) -> str:
    """畫面的主體說明（講評用）。"""
    if p[0] == "ok":
        return d[p[1]][1] if p[1] in ("hook", "show", "cta") else d["topics"][p[1]][7]
    return next(x[1] for x in (*CANT, *VAGUE) if x[2] == p[2])


# ---------------- 參考答案 ----------------

def ref(pub: dict, t: dict) -> dict:
    """參考做法：測試、講評和走查用。"""
    by = {k: {tuple(v): i for i, v in t[k].items()} for k in ("hooks", "points", "ctas")}
    pid = {v[1]: i for i, v in t["pics"].items() if v[0] == "ok"}
    top = t["rank"][:3]
    a = {"hook": by["hooks"][("good", top[0])], "points": [by["points"][("good", k)] for k in top], "cta": by["ctas"][("good", t["goal"])], "cells": pub["init"]["cells"]}
    a["cells"] = [_cell(t, pub["rule"], pid[k], need(x, pub["rate"])) for k, x in zip(("hook", "show", *top, "cta"), script(pub, a))]
    return a
