# 用途：M17-12b AI 初稿修圖模擬器（A1-2，2026-12-14）：把一張有瑕疵的 AI 產品圖修到能發布：
#       ① 框選瑕疵、選修法（貼實物照片／AI 重畫／重打文字）；② 把貼上去的部分調到和畫面一致；③ 放品牌標誌和「AI 生成」標識。由 sim_tasks 調用，全部由程序判分。
#       圖片沿用 A1-3 圖質檢的場景和失真補丁（sim_qc），修好＝那一處改用正常圖；修法不對、沒框全都照實合成出來給用戶看，不另外提示對錯。
#       圖片地址＝加密編號（場景、失真、實物照片的色差）＋修改步驟，服務端無狀態合成。坐標：框選用千分比（x 佔寬、y 佔高）；標誌用畫面寬的百分比（y 也是）。
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import math
import random
import re
from functools import lru_cache
from itertools import combinations

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import sim_qc
from .config import get_settings

ASSETS = sim_qc.ASSETS
W, H = 900, 1200
TALL = 100 * H / W                  # 畫面高（以寬為 100）
OPS_MAX, OP_AREA = 10, .25          # 最多修改幾處；一次最多改畫面的 25%
COVER = .75                         # 瑕疵的主要範圍要框到這麼多才算修到
STEP = (-6, 6)                      # 調色滑桿
TOL = 1                             # 冷暖、明暗各差 1 步以內算一致
TOOLS = [["photo", "贴实物照片", "用棚拍的产品照片盖住。只拍了产品，没拍周围的东西"], ["redraw", "AI 重画", "让 AI 按周围的画面重新画。产品细节它会乱猜"],
         ["text", "重打文字", "抹掉原来的字，用字体重新打上去"]]
# 產品在圖上的範圍（左, 上, 右, 下，含一點餘量）：實物照片只能貼在這裡；AI 重畫這裡會走樣
PROD = {"radio": (.18, .21, .82, .67), "serum": (.32, .25, .62, .67), "clock": (.28, .23, .72, .645)}
# 標誌和標識不能壓住的地方
KEEP = {"radio": [(.2, .235, .8, .64)], "serum": [(.345, .27, .59, .66), (.6, .33, .84, .62), (.61, .54, 1, .73)], "clock": [(.29, .25, .71, .63)]}
# 失真 → 可用的修法, 主要範圍；產品本身只認實物照片，其他東西讓 AI 重畫
FIX = {"radio": {"text": (("text", "photo"), (.53, .473, .735, .508)), "knob": (("photo",), (.515, .53, .745, .585)), "knobmat": (("photo",), (.66, .53, .735, .583)),
                 "handle": (("photo",), (.63, .27, .75, .35)), "glass": (("redraw",), (.066, .53, .23, .71)), "shadow": (("redraw",), (.62, .69, .79, .75)),
                 "persp": (("redraw",), (.19, .69, .7, .825)), "edge": (("redraw",), (.79, .406, .995, .45))},
       "serum": {"spout": (("photo",), (.5, .283, .59, .318)), "capmat": (("photo",), (.41, .33, .53, .385)), "text": (("text",), (.64, .433, .775, .51)),
                 "shadow": (("redraw",), (.01, .655, .17, .73)), "finger": (("redraw",), (.605, .57, .78, .72)), "bent": (("redraw",), (.63, .59, .755, .68)), "edge": (("redraw",), (.82, .42, .995, .465))},
       "clock": {"dial": (("photo",), (.34, .355, .66, .575)), "bell": (("photo",), (.42, .245, .58, .32)), "bellmat": (("photo",), (.55, .266, .695, .355)), "leg": (("photo",), (.615, .57, .665, .63)),
                 "mug": (("redraw",), (.285, .622, .347, .695)), "shadow": (("redraw",), (.66, .685, .77, .735)), "persp": (("redraw",), (.23, .675, .7, .83)), "edge": (("redraw",), (.7, .42, .995, .466))}}
# 產品文案：第一個是對的，其餘是常見的打錯
COPY = {"radio": ["晨音收音机", "晨音收录机", "晨音收音机机", "震音收音机"], "serum": ["清露 保湿精华液", "清露 保湿精化液", "清霜 保湿精华液", "清露 补水精华液"], "clock": []}
COPY_AT = {"radio": "机身文字", "serum": "包装盒文字"}
BRAND = {"radio": "晨音", "serum": "清露", "clock": "朝铃"}
INKS = ["#FFFFFF", "#1B2430", "#C9A15A", "#8C949C"]
SIZES = (3, 12)                     # 標誌和標識的字高（佔畫面寬的百分比）
BOX = {"logo": (3.3, 1.2), "tag": (3.6, 1.25)}      # 外框＝字高的幾倍（寬, 高），前端同一組數
MARGIN, LOGO_W, TAG_S, TAG_EDGE, RATIO = 4, (16, 28), (5, 7), 5, 4.5
ORDER = list(FIX)


# ---------------- 題圖編號（加密） ----------------

def _key(label: bytes, msg: bytes, n: int) -> bytes:
    k = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(k, b"retouch-" + label + msg, hashlib.sha256).digest()[:n]


def encode(t: dict, nonce: bytes) -> str:
    """場景、失真組合、實物照片的冷暖和明暗差 → 不可讀的編號。"""
    names = list(FIX[t["scene"]])
    raw = bytes([ORDER.index(t["scene"]), sum(1 << names.index(f) for f in t["faults"]), t["off"][0] + 8, t["off"][1] + 8])
    body = nonce + bytes(a ^ b for a, b in zip(raw, _key(b"enc", nonce, 4)))
    return base64.urlsafe_b64encode(body + _key(b"mac", body, 5)).decode()


def decode(key: str) -> dict | None:
    """編號還原；格式或校驗碼不對返回 None。"""
    if not re.fullmatch(r"[\w-]{20}", key or "", re.ASCII):
        return None
    b = base64.urlsafe_b64decode(key)
    if not hmac.compare_digest(_key(b"mac", b[:10], 5), b[10:]):
        return None
    raw = bytes(a ^ c for a, c in zip(b[6:10], _key(b"enc", b[:6], 4)))
    s = ORDER[raw[0]]
    return {"scene": s, "faults": [f for i, f in enumerate(FIX[s]) if raw[1] >> i & 1], "off": [raw[2] - 8, raw[3] - 8]}


# ---------------- 修改的效果 ----------------

def _area(b: tuple) -> float:
    return (b[2] - b[0]) * (b[3] - b[1])


def _cut(a: tuple, b: tuple) -> float:
    """兩個框重疊的面積。"""
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def on_product(scene: str, box: tuple) -> bool:
    return _cut(box, PROD[scene]) >= .6 * _area(box)


def cover(ops: list, tools: tuple, box: tuple) -> float:
    """瑕疵範圍裡，最後一次修改用對了修法的比例（後改的蓋住先改的）。"""
    n = 0
    for i in range(16):
        for j in range(16):
            x, y = box[0] + (box[2] - box[0]) * (i + .5) / 16, box[1] + (box[3] - box[1]) * (j + .5) / 16
            top = next((o for o in reversed(ops) if o["box"][0] <= x <= o["box"][2] and o["box"][1] <= y <= o["box"][3]), None)
            n += top is not None and top["tool"] in tools
    return n / 256


def healed(scene: str, f: str, ops: list) -> bool:
    return cover(ops, *FIX[scene][f]) >= COVER


def spent(ops: list) -> float:
    """修改過的面積佔畫面的比例（重疊只算一次）。"""
    im = Image.new("L", (300, 400))
    for o in ops:
        b = o["box"]
        ImageDraw.Draw(im).rectangle((b[0] * 300, b[1] * 400, b[2] * 300 - 1, b[3] * 400 - 1), fill=1)
    return im.histogram()[1] / 120000


def _tint(im: Image.Image, temp: int, expo: int) -> Image.Image:
    """線性光下調冷暖（每步紅增藍減 5%）和明暗（每步 1/7 檔）。"""
    out = []
    for g in (2 ** (expo / 7) * 1.05 ** temp, 2 ** (expo / 7), 2 ** (expo / 7) * 1.05 ** -temp):
        out += [min(255, round(255 * (min(1, (v / 255) ** 2.2 * g)) ** (1 / 2.2))) for v in range(256)]
    return im.point(out)


@lru_cache(maxsize=24)
def _patch(scene: str, f: str) -> tuple[Image.Image, tuple]:
    with Image.open(ASSETS / f"{scene}_{f}.webp") as p:
        return p.convert("RGBA"), tuple(sim_qc.regions()[scene][f]["at"])


@lru_cache(maxsize=3)
def _base(scene: str) -> Image.Image:
    with Image.open(ASSETS / f"{scene}.jpg") as im:
        return im.convert("RGB")


@lru_cache(maxsize=32)
def _compose(scene: str, faults: tuple, ops: tuple, temp: int, expo: int) -> bytes:
    """按修改步驟合成；ops＝((修法, 左, 上, 右, 下), …)，temp、expo＝實物照片還差幾步。"""
    rows = [{"tool": o[0], "box": o[1:]} for o in ops]
    px = [tuple(round(v * s) for v, s in zip(o["box"], (W, H, W, H))) for o in rows]
    mask = {t[0]: Image.new("L", (W, H)) for t in TOOLS}
    for o, b in zip(rows, px):
        for k, m in mask.items():
            m.paste(255 if k == o["tool"] else 0, b)
    im = _base(scene).copy()
    for f in faults:
        if healed(scene, f, rows) and "text" not in FIX[scene][f][0]:
            continue
        p, at = _patch(scene, f)
        a, done = p.getchannel("A"), Image.new("L", p.size)
        for k in FIX[scene][f][0]:      # 已用對修法的部分露出正常圖，其餘還是瑕疵
            done = ImageChops.lighter(done, mask[k].crop((*at, at[0] + p.width, at[1] + p.height)))
        im.paste(p, at, ImageChops.multiply(a, ImageChops.invert(done.filter(ImageFilter.GaussianBlur(2)))))
    for o, b in zip(rows, px):
        part = im.crop(b)
        w, h = part.size
        if o["tool"] == "redraw" and on_product(scene, o["box"]):       # 產品被重畫：線條走樣
            n, m, wide = max(2, h // 8), 6, im.crop((b[0] - 6, b[1], b[2] + 6, b[3]))
            mesh = []
            for i in range(n):
                y0, y1, d0, d1 = i * h // n, (i + 1) * h // n, m + 5 * math.sin(i * 1.9), m + 5 * math.sin((i + 1) * 1.9)
                mesh.append(((0, y0, w, y1), (d0, y0, d1, y1, w + d1, y1, w + d0, y0)))
            part = wide.transform(part.size, Image.Transform.MESH, mesh, Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(1.2))
        elif o["tool"] == "photo":
            part = _tint(part if on_product(scene, o["box"]) else Image.new("RGB", (w, h), (196, 195, 197)), temp, expo)
        elif o["tool"] == "text":       # 抹掉原字：用框的上下邊緣的顏色過渡
            top, bot = (part.crop(q).resize((1, 1), Image.Resampling.BOX) for q in ((0, 0, w, max(1, h // 12)), (0, h - max(1, h // 12), w, h)))
            two = Image.new("RGB", (1, 2))
            two.paste(top, (0, 0))
            two.paste(bot, (0, 1))
            part = two.resize((w, h), Image.Resampling.BILINEAR)
        else:
            continue
        im.paste(part, b[:2], mask[o["tool"]].crop(b).filter(ImageFilter.GaussianBlur(1)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=86)
    return buf.getvalue()


_OP = re.compile(r"([prt])\.(\d{1,4})\.(\d{1,4})\.(\d{1,4})\.(\d{1,4})", re.ASCII)


def query(a: dict) -> str:
    """作答 → 圖片地址的參數；前端 utils/simRetouch.js 同一寫法。"""
    return f"?o={'~'.join('.'.join([o['tool'][0], *map(str, o['box'])]) for o in a['ops'])}&t={a['temp']}&e={a['expo']}"


def _box_ok(b: list) -> bool:
    return 0 <= b[0] < b[2] <= 1000 and 0 <= b[1] < b[3] <= 1000 and b[2] - b[0] >= 15 and b[3] - b[1] >= 15 and (b[2] - b[0]) * (b[3] - b[1]) <= OP_AREA * 1e6


def image(key: str, o: str = "", t: int = 0, e: int = 0) -> bytes | None:
    """按編號和修改步驟出圖；參數不對返回 None。"""
    d = decode(key)
    if not d or len(o) > 400 or not all(STEP[0] <= v <= STEP[1] for v in (t, e)):
        return None
    ops = []
    for s in o.split("~") if o else []:
        m = _OP.fullmatch(s)
        b = [int(v) for v in m.groups()[1:]] if m else []
        if not m or not _box_ok(b) or len(ops) >= OPS_MAX:
            return None
        ops.append(({"p": "photo", "r": "redraw", "t": "text"}[m[1]], *(v / 1000 for v in b)))
    return _compose(d["scene"], tuple(d["faults"]), tuple(ops), d["off"][0] + t, d["off"][1] + e)


# ---------------- 標誌和標識 ----------------

def el_box(k: str, e: dict) -> tuple:
    return e["x"], e["y"], e["x"] + BOX[k][0] * e["s"], e["y"] + BOX[k][1] * e["s"]


def _lum(c: tuple) -> float:
    r, g, b = ((v / 255 / 12.92 if v / 255 <= .04045 else ((v / 255 + .055) / 1.055) ** 2.4) for v in c)
    return .2126 * r + .7152 * g + .0722 * b


@lru_cache(maxsize=3)
def _lums(scene: str) -> list[list[float]]:
    im = _base(scene).resize((60, 80), Image.Resampling.BOX)
    return [[_lum(im.getpixel((x, y))) for x in range(60)] for y in range(80)]


def ratio(scene: str, b: tuple, ink: str) -> float:
    """顏色和框內背景的對比度（去掉最差的一成）。"""
    k, g = _lum(tuple(int(ink[i:i + 2], 16) for i in (1, 3, 5))), _lums(scene)
    xs = range(max(0, int(b[0] * .6)), min(59, int(b[2] * .6)) + 1)
    vs = sorted((max(k, v) + .05) / (min(k, v) + .05) for y in range(max(0, int(b[1] * .6)), min(79, int(b[3] * .6)) + 1) for x in xs for v in [g[y][x]])
    return vs[len(vs) // 10] if vs else 1.0


def el_bad(scene: str, a: dict, k: str) -> list[str]:
    """標誌（logo）或標識（tag）哪裡不合要求。"""
    e, b, bad = a[k], el_box(k, a[k]), []
    gap = min(b[0], b[1], 100 - b[2], TALL - b[3])
    if k == "logo":
        if gap < MARGIN - .01:
            bad.append(f"离画面边缘不到 {MARGIN}%")
        if not LOGO_W[0] - .01 <= b[2] - b[0] <= LOGO_W[1] + .01:
            bad.append(f"宽度是画面的 {b[2] - b[0]:.0f}%")
    else:
        if gap < 1 - .01:
            bad.append("出了画面" if gap < 0 else "贴住了画面边缘")
        elif gap > TAG_EDGE + .01:
            bad.append("没有放在画面边上")
        if not TAG_S[0] <= e["s"] <= TAG_S[1]:
            bad.append(f"字高是画面宽的 {e['s']:g}%")
    if any(_cut(b, (q[0] * 100, q[1] * TALL, q[2] * 100, q[3] * TALL)) > .5 for q in KEEP[scene]):
        bad.append("压住了产品" if scene != "serum" else "压住了产品、包装或手")
    if k == "tag" and _cut(b, el_box("logo", a["logo"])) > .5:
        bad.append("和品牌标志重叠")
    r = ratio(scene, b, INKS[e["ink"]])
    if r < RATIO:
        bad.append(f"颜色和背景太接近（对比度 {r:.1f}:1）")
    return bad


# ---------------- 出題 ----------------

def _faults(rng: random.Random, scene: str, n: int) -> list[str]:
    """抽 n 處互不重疊的瑕疵，至少一處要貼實物照片、一處要重畫。"""
    fx, reg = FIX[scene], sim_qc.regions()[scene]
    pad = lambda b: (b[0] - .01, b[1] - .01, b[2] + .01, b[3] + .01)  # noqa: E731
    ok = [c for c in combinations(fx, n) if any(fx[f][0] == ("photo",) for f in c) and any(fx[f][0] == ("redraw",) for f in c)
          and not any(y in reg[x]["clash"] or x in reg[y]["clash"] or _cut(pad(fx[x][1]), pad(fx[y][1])) for x, y in combinations(c, 2))]
    return list(rng.choice(ok))


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：（可下發內容, 答案）。第 1 關只修瑕疵；第 2 關加調色和品牌；第 3 關不告訴有幾處、沒有核對清單。"""
    scene = rng.choice(ORDER)
    n = {1: 3, 2: 4}.get(level) or rng.choice([4, 5])
    if level == 3 and scene == "clock":
        n = 4
    off = [0, 0] if level == 1 else [rng.choice([-1, 1]) * rng.randint(3, 5), rng.choice([-1, 1]) * rng.randint(3, 5)]
    t = {"scene": scene, "faults": sorted(_faults(rng, scene, n)), "off": off}
    need = [_area(FIX[scene][f][1]) for f in t["faults"]]
    t["cap"] = math.ceil(100 * (1.8 * sum(need) + .02 * n))
    copies = COPY[scene][:]
    if copies:
        rng.shuffle(copies)
        t["copy"] = copies.index(COPY[scene][0])
    name, facts, _ = sim_qc.SCENES[scene]
    line = f"{COPY_AT[scene]}以客户给的文案为准：“{COPY[scene][0]}”" if copies else ""
    pub = {"level": level, "edit": ["fix"] if level == 1 else ["fix", "tone", "brand"], "name": name, "src": f"/api/sim/retouch/{encode(t, rng.randbytes(6))}.jpg", "ref": f"/api/sim/qc/ref_{scene}.jpg",
           "facts": ([line] if line else []) + [f for f in facts if "文字" not in f and level < 3], "tools": TOOLS[:3 if copies else 2], "copies": copies, "ops_max": OPS_MAX, "op_area": OP_AREA, "cap": t["cap"],
           "init": {"ops": [], "temp": 0, "expo": 0}}
    pub["tips"] = ["主光从左边来，正常的影子都朝右", "框小了会有残留，框大了会碰到没问题的地方。修完点一下图片，放大检查"]
    if level < 3:
        pub["tips"].insert(0, "产品本身要和实物一模一样，其他东西只要看起来自然")
    pub["spec"] = [f"修好全部 {n} 处瑕疵" if level == 1 else "瑕疵全部修好，最多漏 1 处；产品上的瑕疵一处都不能漏" if level == 2 else "瑕疵全部修好，一处都不能漏", "产品必须和实物一致，不能让 AI 重画",
                   "没问题的地方不要改" + ("，最多多改 1 处" if level < 3 else ""), f"修改的面积合计不超过画面的 {t['cap']}%：是修图，不是重做"]
    if level > 1:
        pub.update(brand=BRAND[scene], inks=INKS, sizes=SIZES, el=BOX, range=STEP)
        pub["init"].update(logo={"x": 40, "y": 60, "s": 4, "ink": 3}, tag={"x": 42, "y": 78, "s": 3, "ink": 3})
        pub["spec"] += ["贴上去的实物照片，冷暖和明暗要和周围一致，看不出接缝", f"品牌标志：离边缘至少 {MARGIN}%，宽度占画面 {LOGO_W[0]}%～{LOGO_W[1]}%，不压产品" + ("、包装和手" if scene == "serum" else "") + "，看得清",
                        f"“AI 生成”标识：放在画面边上（离边缘 1%～{TAG_EDGE}%），字高占画面宽 {TAG_S[0]}%～{TAG_S[1]}%，不压产品和标志，看得清", "看得清：颜色和背景的对比度不低于 4.5:1",
                        "没问题的地方、修改面积、品牌标志这三项，最多一项不达标；其余必须做到" if level == 2 else "上面每一项都必须达标"]
        pub["strict"] = level == 3
    else:
        pub["spec"].append("修改面积和“没问题的地方”这两项，最多一项不达标；其余必须做到")
    return pub, t


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。"""
    whole = lambda v, a, b: isinstance(v, int) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    num = lambda v, a, b: isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    ops, tools = ans.get("ops"), [t[0] for t in pub["tools"]]
    if not isinstance(ops, list) or len(ops) > OPS_MAX or not all(whole(ans.get(k), *STEP) for k in ("temp", "expo")):
        return None
    for o in ops:
        b = o.get("box") if isinstance(o, dict) else None
        if not (isinstance(b, list) and len(b) == 4 and all(whole(v, 0, 1000) for v in b) and _box_ok(b) and o.get("tool") in tools):
            return None
        if o["tool"] == "text" and not whole(o.get("copy"), 0, len(pub["copies"]) - 1):
            return None
    out = {"ops": [{"tool": o["tool"], "box": list(o["box"]), "copy": o["copy"] if o["tool"] == "text" else None} for o in ops], "temp": ans["temp"], "expo": ans["expo"]}
    if pub["level"] == 1:
        return out
    for k in BOX:
        e = ans.get(k)
        if not (isinstance(e, dict) and num(e.get("x"), -50, 150) and num(e.get("y"), -50, 200) and num(e.get("s"), *SIZES) and whole(e.get("ink"), 0, len(INKS) - 1)):
            return None
        out[k] = {q: e[q] for q in ("x", "y", "s", "ink")}
    return out


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    s, fx, checks, level = t["scene"], FIX[t["scene"]], [], pub["level"]
    ops = [{**o, "box": tuple(v / 1000 for v in o["box"])} for o in a["ops"]]
    tool = {x[0]: x[1] for x in TOOLS}

    def add(name: str, bad: list[str], good: str, hard: bool = True) -> None:
        checks.append({"name": name, "ok": not bad, "hard": hard, "msg": "；".join(bad) or good})

    rows = []
    for f in t["faults"]:
        tools, box = fx[f]
        mine = [o for o in ops if _cut(o["box"], box) > .1 * _area(box)]
        ok, why = healed(s, f, ops), ""
        if ok and any(o["tool"] == "text" and o["copy"] != t["copy"] for o in mine):
            ok, why = False, f"文字打错了，应当是“{COPY[s][0]}”"
        elif not ok:
            use = f"应当用“{tool[tools[0]]}”"
            why = f"没有修，{use}" if not mine else f"用了“{tool[mine[-1]['tool']]}”，{use}" if mine[-1]["tool"] not in tools else "没有框完整，还有残留"
        rows.append({"f": f, "ok": ok, "why": why, "text": sim_qc.SCENES[s][2][f][1], "prod": "photo" in tools or "text" in tools, "how": tool[tools[0]], "box": box})
    say = lambda r: f"{r['text']}：{r['why']}"  # noqa: E731
    prod, rest = [r for r in rows if r["prod"] and not r["ok"]], [r for r in rows if not r["prod"] and not r["ok"]]
    warp = [i + 1 for i, o in enumerate(ops) if o["tool"] == "redraw" and on_product(s, o["box"])]
    grey = [i + 1 for i, o in enumerate(ops) if o["tool"] == "photo" and not on_product(s, o["box"])]
    nth = lambda ns: "第 " + "、".join(map(str, ns)) + " 处修改"  # noqa: E731
    add("产品和实物一致", [say(r) for r in prod] + ([f"{nth(warp)}让 AI 重画了产品，细节会走样"] if warp else []), "产品上的瑕疵都按实物修好了")
    slack = 1 if level == 2 else 0
    left = "；".join(say(r) for r in rest)
    checks.append({"name": "其他瑕疵", "ok": len(rest) <= slack and not grey, "hard": True, "msg": "；".join(x for x in (left, f"{nth(grey)}贴了实物照片，但照片里没有这个地方，留下一块灰色" if grey else "") if x) or "都修好了，看起来自然"})
    waste = [i + 1 for i, o in enumerate(ops) if not any(_cut(o["box"], fx[f][1]) > 0 for f in t["faults"])]
    checks.append({"name": "没有乱改", "ok": bool(ops) and len(waste) <= (0 if level == 3 else 1), "hard": False, "msg": f"{nth(waste)}，那里没有瑕疵" if waste else "改的都是有问题的地方" if ops else "还没有修改"})
    used = 100 * spent(ops)
    add("修改面积", ["还没有修改"] if not ops else [f"改了画面的 {used:.0f}%，上限 {t['cap']}%"] if used > t["cap"] + .5 else [], f"改了画面的 {used:.0f}%，上限 {t['cap']}%", False)
    if level > 1:
        dt, de = t["off"][0] + a["temp"], t["off"][1] + a["expo"]
        bad = [x for x in (f"贴的部分偏{'暖' if dt > 0 else '冷'} {abs(dt)} 步" if abs(dt) > TOL else "", f"偏{'亮' if de > 0 else '暗'} {abs(de)} 步" if abs(de) > TOL else "") if x]
        if not any(o["tool"] == "photo" for o in ops):
            bad = ["没有贴实物照片，产品还没修好"]
        add("拼接处颜色", bad, "和周围一致，看不出接缝")
        add("品牌标志", el_bad(s, a, "logo"), "位置、大小和颜色都合适", False)
        add("AI 生成标识", el_bad(s, a, "tag"), "放在边上，看得清")
    n, soft = sum(c["ok"] for c in checks), sum(not c["ok"] for c in checks if not c["hard"])
    best = ref(pub, t)
    return {"passed": all(c["ok"] for c in checks if c["hard"]) and soft <= (0 if level == 3 else 1), "score": round(100 * n / len(checks)), "checks": checks,
            "retouch": {"before": pub["src"], "mine": pub["src"] + query(a), "good": pub["src"] + query(best), "brand": pub.get("brand", ""), "inks": INKS, "el": BOX,
                        "copies": pub["copies"], "a": a, "best": best, "faults": [{k: r[k] for k in ("text", "ok", "how", "box")} for r in rows]}}


# ---------------- 參考答案 ----------------

@lru_cache(maxsize=8)
def _places(scene: str) -> tuple[dict, dict]:
    """標誌和標識各找一個合要求的位置：標誌靠上，標識靠下角。"""
    far = {"x": -40, "y": -40, "s": 5, "ink": 0}
    for s in (6, 5.5, 5):
        for y in (MARGIN + 1, 8, 12):
            for x in (MARGIN + 1, 95 - BOX["logo"][0] * s, 50 - BOX["logo"][0] * s / 2):
                for ink in range(len(INKS)):
                    logo = {"x": round(x, 1), "y": y, "s": s, "ink": ink}
                    if el_bad(scene, {"logo": logo, "tag": far}, "logo"):
                        continue
                    for ty in (TALL - 2.5 - BOX["tag"][1] * 5.5, 3):
                        for tx in (97.5 - BOX["tag"][0] * 5.5, 2.5):
                            for k in range(len(INKS)):
                                tag = {"x": round(tx, 1), "y": round(ty, 1), "s": 5.5, "ink": k}
                                if not el_bad(scene, {"logo": logo, "tag": tag}, "tag"):
                                    return logo, tag
    raise LookupError(scene)


def ref(pub: dict, t: dict) -> dict:
    """參考做法：測試、走查和講評用。"""
    ops = []
    for f in t["faults"]:
        tools, b = FIX[t["scene"]][f]
        x, y = .008, .008
        box = [max(0, round(1000 * (b[0] - x))), max(0, round(1000 * (b[1] - y))), min(1000, round(1000 * (b[2] + x))), min(1000, round(1000 * (b[3] + y)))]
        ops.append({"tool": tools[0], "box": box, "copy": t["copy"] if tools[0] == "text" else None})
    out = {"ops": ops, "temp": -t["off"][0], "expo": -t["off"][1]}
    if pub["level"] > 1:
        logo, tag = _places(t["scene"])
        out.update(logo=dict(logo), tag=dict(tag))
    return out
