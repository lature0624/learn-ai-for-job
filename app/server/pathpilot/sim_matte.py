# 用途：M17-12b 摳圖合成模擬器（A0-1，2026-12-14）：從三張棚拍照裡選機位對得上的一張，用鋼筆點描出輪廓（含把手孔），
#       放進場景照，配好大小、光的方向、色調和影子。由 sim_tasks 調用。
#       素材是自製 3D 渲染（tools/exam_art/matte_scene.py、matte_build.py），機位和燈光已知，所以正確的大小、影子位置都由投影算出，不用人工標註。
#       場景照由服務端加色調、可左右翻轉，地址是加密編號，看不出機位和光位。
#       坐標：照片內的點＝佔照片寬的比例（照片為正方形）；x、y＝產品底部中心在場景中的位置（佔場景寬、高）；
#       size＝照片寬 ÷ 場景寬；tip＝影子頂端相對底部中心的偏移，以「照片寬」為單位（跟著產品一起縮放）。
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import math
import random
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from .config import get_settings

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "matte"
PTS_MAX = 60                        # 每條路徑最多點數
STEPS = 8                           # 兩點之間的曲線分段數，前端同值
TEMPS, BRIGHTS = (-4, 4), (-4, 2)   # 色溫、亮度可調範圍（步）
DARKS = (15, 30, 45, 60, 75)        # 影子濃淡可選值（%）
SIZE = (0.1, 1.6)
PRODUCTS = {"bottle": ("按压瓶", 1.74, "17.5", .55), "mug": ("马克杯", .95, "9.5", .84), "teapot": ("茶壶", 1.12, "12", 1.06)}  # 名稱、影子高度、標註高度（厘米）、外伸半徑
THEMES = {"wood": "木桌", "stone": "石纹台面", "cloth": "绿色桌布"}
P_ORDER, T_ORDER = list(PRODUCTS), list(THEMES)
JAR_R, JAR_H = .45, .9
SPOT = (-.55, -.25)                 # 參考擺放位置（桌面坐標）
TOL = {1: .015, 2: .012, 3: .009}   # 描邊容許偏差（佔照片寬）
GROUPS = {1: ["cut", "place"], 2: ["photo", "cut", "place", "flip", "color", "shadow"], 3: ["photo", "cut", "place", "flip", "color", "shadow"]}


@lru_cache(maxsize=1)
def index() -> dict:
    """素材索引：cfg 機位和燈光、photos 輪廓、scenes 白瓷罐亮度和影子濃淡。"""
    return json.loads((ASSETS / "index.json").read_text())


# ---------------- 投影 ----------------

def _cam(pitch: float, lens: float, aim: float) -> tuple:
    t, d = math.radians(pitch), index()["cfg"]["dist"]
    return math.sin(t), math.cos(t), (-d * math.cos(t), aim + d * math.sin(t)), lens / 36


def _project(cam: tuple, p: tuple, ratio: float) -> tuple[float, float, float]:
    """世界坐標 → (x, y, 每單位長度佔畫面寬的比例)；x、y 都以畫面寬為單位，ratio＝高／寬。"""
    s, c, (cy, cz), f = cam
    vy, vz = p[1] - cy, p[2] - cz
    z = vy * c - vz * s
    return .5 + f * p[0] / z, ratio / 2 - f * (vy * s + vz * c) / z, f / z


def scene_cam(pi: int) -> tuple:
    s = index()["cfg"]["scene"]
    return _cam(index()["cfg"]["pitch"][pi], s["lens"], s["aim"])


def _ratio() -> float:
    s = index()["cfg"]["scene"]
    return s["h"] / s["w"]


def photo_base(prod: str, pi: int) -> tuple[float, float, float]:
    """產品底部中心在照片中的位置和比例。"""
    ph = index()["cfg"]["photo"]
    return _project(_cam(index()["cfg"]["pitch"][pi], ph["lens"][prod], ph["aim"][prod]), (0, 0, 0), 1)


def ground(pi: int, x: float, y: float) -> tuple[float, float] | None:
    """場景中的一點（未翻轉；以畫面寬為單位）→ 桌面坐標；在地平線以上返回 None。"""
    s, c, (cy, cz), f = scene_cam(pi)
    u, v = (x - .5) / f, (_ratio() / 2 - y) / f
    dz = -s + v * c
    if dz > -1e-3:
        return None
    k = cz / -dz
    return u * k, cy + (c + v * s) * k


def shadow_at(truth: dict, g: tuple[float, float]) -> tuple[float, float]:
    """產品放在桌面 g 處時，影子頂端相對底部的偏移（以場景寬為單位，未翻轉）。"""
    az, el, *_ = index()["cfg"]["scene"]["lights"][truth["light"]]
    h = PRODUCTS[truth["prod"]][1]
    k, a, cam = h / math.tan(math.radians(el)), math.radians(az), scene_cam(truth["pitch"])
    p, q = _project(cam, (*g, 0), _ratio()), _project(cam, (g[0] + k * math.cos(a), g[1] - k * math.sin(a), 0), _ratio())
    return q[0] - p[0], q[1] - p[1]


def size_at(truth: dict, g: tuple[float, float], pi: int) -> float:
    """產品放在桌面 g 處時，用第 pi 個機位的照片，正確的 size。"""
    return _project(scene_cam(truth["pitch"]), (*g, 0), _ratio())[2] / photo_base(truth["prod"], pi)[2]


# ---------------- 圖片 ----------------

def gains(temp: int, bright: int) -> tuple[float, float, float]:
    """色溫（正＝偏暖）和亮度的三通道倍數；前端同公式。"""
    n = abs(temp)
    c = (1, 1 - .035 * n, 1 - .095 * n) if temp > 0 else (1 - .085 * n, 1 - .025 * n, 1)
    k = .88 ** -bright
    return tuple(x * k for x in c)


def _key(label: bytes, msg: bytes, n: int) -> bytes:
    k = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(k, b"matte-" + label + msg, hashlib.sha256).digest()[:n]


def encode(t: dict, nonce: bytes) -> str:
    """場景參數 → 不可讀的編號；nonce（6 字節）按題派生。"""
    raw = bytes([T_ORDER.index(t["theme"]), t["pitch"], t["light"], int(t["mirror"]), t["temp"] + 8, t["bright"] + 8, P_ORDER.index(t["prod"])])
    body = nonce + bytes(a ^ b for a, b in zip(raw, _key(b"enc", nonce, len(raw))))
    return base64.urlsafe_b64encode(body + _key(b"mac", body, 8)).decode()


def decode(key: str) -> tuple | None:
    """編號還原為 (場景, 機位, 光, 翻轉, 色溫, 亮度, 產品)；無效返回 None。"""
    if not re.fullmatch(r"[\w-]{28}", key or "", re.ASCII):
        return None
    b = base64.urlsafe_b64decode(key)
    body = b[:-8]
    if not hmac.compare_digest(_key(b"mac", body, 8), b[-8:]):
        return None
    r = bytes(x ^ y for x, y in zip(body[6:], _key(b"enc", body[:6], len(body) - 6)))
    return T_ORDER[r[0]], r[1], r[2], bool(r[3]), r[4] - 8, r[5] - 8, P_ORDER[r[6]]


@lru_cache(maxsize=24)
def _scene(theme: str, pi: int, li: int, mirror: bool, temp: int, bright: int, prod: str) -> bytes:
    """場景照：先把白瓷罐的亮度調到和產品照的白色一致，再加色溫和亮度。"""
    k = index()["photos"][f"{prod}_{pi}"]["white"] / index()["scenes"][f"{theme}_{pi}{li}"]["white"]
    with Image.open(ASSETS / f"scene_{theme}_{pi}{li}.jpg") as im:
        im = im.convert("RGB")
    if mirror:
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    lut = [min(255, round(v * k * g)) for g in gains(temp, bright) for v in range(256)]
    buf = io.BytesIO()
    im.point(lut).save(buf, "JPEG", quality=88)
    return buf.getvalue()


def image(key: str) -> bytes | None:
    """場景照（加密編號）或產品照（photo_產品_機位）的 JPEG；無效返回 None。"""
    if re.fullmatch(r"photo_[a-z]+_[0-2]", key or ""):
        return (ASSETS / f"{key}.jpg").read_bytes() if key[6:] in index()["photos"] else None
    d = decode(key)
    return _scene(*d) if d else None


# ---------------- 出題 ----------------

def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 答案）。第 1 關只摳圖、擺放、定大小；第 2、3 關全部自己來，第 3 關要求更嚴。"""
    prod = "bottle" if level == 1 else rng.choice(["mug", "teapot"])
    t = {"prod": prod, "theme": rng.choice(T_ORDER), "pitch": rng.randrange(3), "light": rng.randrange(3), "mirror": rng.random() < .5,
         "temp": rng.choice([-4, -3, -2, 2, 3, 4]), "bright": rng.choice([-3, -2, -1, 0]), "level": level}
    order = [t["pitch"]] if level == 1 else rng.sample(range(3), 3)
    t["order"] = order
    name, _, cm, _ = PRODUCTS[prod]
    photos = []
    for pi in order:
        bx, by, f = photo_base(prod, pi)
        a = math.radians(index()["cfg"]["pitch"][pi])
        photos.append({"src": f"/api/sim/matte/photo_{prod}_{pi}.jpg", "base": [round(bx, 4), round(by, 4)], "k": round(math.sin(a), 4), "hh": round(PRODUCTS[prod][1] * math.cos(a) * f, 4)})
    init = {"photo": 0, "cuts": [{"outer": [], "hole": []} for _ in photos], "flip": False, "x": .5, "y": .82, "size": .75 if level == 1 else .7,
            "temp": 0, "bright": 0, "tip": [-.18, -.08], "soft": False, "dark": 1}
    if level == 1:      # 入門：光向、色調、影子都已調好
        good = ref(t)
        init.update({k: good[k] for k in ("flip", "temp", "bright", "tip", "soft", "dark")})
    cfg = index()["cfg"]["scene"]
    pub = {"name": name, "scene": f"/api/sim/matte/{encode(t, rng.randbytes(6))}.jpg", "w": cfg["w"], "h": cfg["h"], "photos": photos, "init": init, "edit": GROUPS[level],
           "hole": level > 1, "pts_max": PTS_MAX, "temps": list(TEMPS), "brights": list(BRIGHTS), "darks": list(DARKS), "size": list(SIZE), "level": level,
           "facts": [f"{name}实际高 {cm} 厘米", "场景里的白瓷罐高 9 厘米，直径 9 厘米"]}
    if level == 1:
        pub["spec"] = ["沿瓶子边缘抠干净，不带进灰色背景，也不切掉瓶身", "放在空的桌面上，不碰到白瓷罐", "大小和白瓷罐成比例，离镜头近的要大一些"]
    else:
        pub["spec"] = ["选一张拍摄角度和场景一致的照片", f"沿{name}边缘抠干净，把手中间的背景也要抠掉", "放在空的桌面上，不碰到白瓷罐；大小和白瓷罐成比例",
                       "受光的一边和场景一致", "冷暖和明暗与场景一致：白色部分要和白瓷罐的白差不多", "影子的方向、长短、软硬、浓淡和白瓷罐的影子一致"]
        pub["spec"].append("角度、抠图、摆放位置、受光方向必须做到；大小、色调、影子方向长短、影子软硬浓淡这四项，最多一项不达标" if level == 2 else "下面每一项都必须达标，描边误差更小")
        if level == 3:
            pub["strict"] = True
    pub["tips"] = ["点要落在边缘上，弯的地方点密一些", "直角和尖角用“尖角点”，圆弧用“圆滑点”"] + (
        ["看杯口、罐口的椭圆：越扁，机位越低", "影子和产品在底部相接；影子越长，光越低"] if level > 1 else ["按一个点可以拖动，放大镜里看得更清楚"])
    return pub, t


def _simplify(pts: list, eps: float) -> list:
    """道格拉斯－普克抽稀（閉合輪廓從最遠的兩點切開）。"""
    def rec(a: list) -> list:
        (x0, y0), (x1, y1) = a[0], a[-1]
        n = math.hypot(x1 - x0, y1 - y0) or 1e-9
        d, i = max((abs((x1 - x0) * (p[1] - y0) - (y1 - y0) * (p[0] - x0)) / n, i) for i, p in enumerate(a))
        return rec(a[:i + 1])[:-1] + rec(a[i:]) if d > eps and 0 < i < len(a) - 1 else [a[0], a[-1]]
    far = max(range(len(pts)), key=lambda i: math.dist(pts[0], pts[i]))
    return rec(pts[:far + 1])[:-1] + rec(pts[far:] + [pts[0]])[:-1]


def outline(prod: str, pi: int) -> tuple[list, list | None]:
    """真實輪廓：(外輪廓, 把手孔或 None)。"""
    d = index()["photos"][f"{prod}_{pi}"]
    return d["outer"], (d["holes"][0] if d["holes"] else None)


def ref(t: dict) -> dict:
    """參考答案（測試、講評和走查用）。"""
    n = t["order"].index(t["pitch"])
    cuts = [{"outer": [], "hole": []} for _ in t["order"]]
    out, hole = outline(t["prod"], t["pitch"])
    cuts[n] = {"outer": [[*p, 0] for p in _simplify(out, .0035)], "hole": [[*p, 0] for p in _simplify(hole, .003)] if hole else []}
    x, y, _ = _project(scene_cam(t["pitch"]), (*SPOT, 0), _ratio())
    size = size_at(t, SPOT, t["pitch"])
    dx, dy = shadow_at(t, SPOT)
    real = index()["scenes"][f"{t['theme']}_{t['pitch']}{t['light']}"]["dark"] * 100
    m = -1 if t["mirror"] else 1
    return {"photo": n, "cuts": cuts, "flip": t["mirror"], "x": round(.5 + m * (x - .5), 4), "y": round(y / _ratio(), 4), "size": round(size, 4), "temp": t["temp"], "bright": t["bright"],
            "tip": [round(m * dx / size, 4), round(dy / size, 4)], "soft": t["light"] == 1, "dark": min(range(len(DARKS)), key=lambda i: abs(DARKS[i] - real))}


# ---------------- 判分 ----------------

def curve(pts: list) -> list[tuple[float, float]]:
    """鋼筆路徑 → 折線：圓滑點用前後兩點的方向作切線，尖角點走直線；前端 utils/simMatte.js 同公式。"""
    n, out = len(pts), []

    def tan(i: int, a, b) -> tuple[float, float]:
        ln = math.dist(a[:2], b[:2])
        if not pts[i][2]:
            return b[0] - a[0], b[1] - a[1]
        p, q = pts[i - 1], pts[(i + 1) % n]
        d = math.dist(p[:2], q[:2]) or 1e-9
        return (q[0] - p[0]) / d * ln, (q[1] - p[1]) / d * ln
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        if not a[2] and not b[2]:
            out.append((a[0], a[1]))
            continue
        ma, mb = tan(i, a, b), tan((i + 1) % n, a, b)
        for k in range(STEPS):
            s = k / STEPS
            h = (2 * s ** 3 - 3 * s * s + 1, s ** 3 - 2 * s * s + s, 3 * s * s - 2 * s ** 3, s ** 3 - s * s)
            out.append(tuple(h[0] * a[j] + h[1] * ma[j] + h[2] * b[j] + h[3] * mb[j] for j in (0, 1)))
    return out


def _sample(poly: list, step: float = .008) -> list[tuple[float, float]]:
    """沿閉合折線等距取點。"""
    out, carry = [], 0.0
    for a, b in zip(poly, poly[1:] + poly[:1]):
        ln = math.dist(a, b)
        s = carry
        while s < ln:
            out.append((a[0] + (b[0] - a[0]) * s / ln, a[1] + (b[1] - a[1]) * s / ln))
            s += step
        carry = s - ln
    return out


def _near(pts: list, poly: list) -> list[float]:
    """各點到閉合折線的距離。"""
    segs = [(a[0], a[1], b[0] - a[0], b[1] - a[1], (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 or 1e-12) for a, b in zip(poly, poly[1:] + poly[:1])]
    out = []
    for x, y in pts:
        best = 9.0
        for ax, ay, dx, dy, n2 in segs:
            s = ((x - ax) * dx + (y - ay) * dy) / n2
            s = 0 if s < 0 else 1 if s > 1 else s
            d = (x - ax - s * dx) ** 2 + (y - ay - s * dy) ** 2
            if d < best:
                best = d
        out.append(math.sqrt(best))
    return out


def edge(mine: list, real: list, tol: float) -> dict:
    """描邊和真實輪廓比較：out 帶進背景的比例、cut 切掉產品的比例、lost 沒描到的比例、worst 最大偏差。"""
    n = 600
    im = Image.new("1", (n, n))
    ImageDraw.Draw(im).polygon([(x * n, y * n) for x, y in real], fill=1)
    ps, rs = _sample(mine), _sample(real)
    if not ps or len(ps) > 5 * len(rs):     # 描得遠比輪廓長，必是亂描，不必細算
        return {"out": 0.0, "cut": 1.0, "lost": 1.0, "worst": 1.0}
    dp, dr = _near(ps, real), _near(rs, mine)
    inside = [bool(im.getpixel((min(n - 1, max(0, int(x * n))), min(n - 1, max(0, int(y * n)))))) for x, y in ps]
    return {"out": sum(d > tol and not i for d, i in zip(dp, inside)) / len(ps), "cut": sum(d > tol and i for d, i in zip(dp, inside)) / len(ps),
            "lost": sum(d > tol for d in dr) / len(rs), "worst": max(*dp, *dr)}


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。本關不能改的項目一律用預設值。"""
    num = lambda v, a, b: isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    whole = lambda v, a, b: num(v, a, b) and isinstance(v, int)  # noqa: E731
    path = lambda ps: isinstance(ps, list) and len(ps) <= PTS_MAX and all(isinstance(p, list) and len(p) == 3 and num(p[0], 0, 1) and num(p[1], 0, 1) and p[2] in (0, 1) for p in ps)  # noqa: E731
    cuts = ans.get("cuts")
    if not isinstance(cuts, list) or len(cuts) != len(pub["photos"]) or not all(isinstance(c, dict) and path(c.get("outer")) and path(c.get("hole")) for c in cuts):
        return None
    tip = ans.get("tip")
    if not (whole(ans.get("photo"), 0, len(cuts) - 1) and num(ans.get("x"), -.5, 1.5) and num(ans.get("y"), -.5, 1.5) and num(ans.get("size"), *SIZE)
            and whole(ans.get("temp"), *TEMPS) and whole(ans.get("bright"), *BRIGHTS) and whole(ans.get("dark"), 0, len(DARKS) - 1)
            and isinstance(tip, list) and len(tip) == 2 and all(num(v, -4, 4) for v in tip) and isinstance(ans.get("flip"), bool) and isinstance(ans.get("soft"), bool)):
        return None
    a = {k: ans[k] for k in ("photo", "x", "y", "size", "temp", "bright", "tip", "flip", "soft", "dark")}
    a["cuts"] = [{k: [[p[0], p[1], int(p[2])] for p in c[k]] for k in ("outer", "hole")} for c in cuts]
    for g, ks in (("flip", ("flip",)), ("color", ("temp", "bright")), ("shadow", ("tip", "soft", "dark"))):
        if g not in pub["edit"]:
            a.update({k: pub["init"][k] for k in ks})
    return a


def _say_edge(e: dict) -> str:
    out = [f"{round(e[k] * 100)}% 的边{w}" for k, w in (("out", "带进了背景"), ("cut", "切到了产品")) if e[k] >= .005]
    if e["lost"] > .05 and e["lost"] > e["out"] + e["cut"]:
        out.append(f"有 {round(e['lost'] * 100)}% 的轮廓没描到")
    return "，".join(out) or "贴着边缘"


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    lv, strict, tol = pub["level"], bool(pub.get("strict")), TOL[pub["level"]]
    pi = t["order"][a["photo"]]
    name, _, _, rad = PRODUCTS[t["prod"]]
    real, hole = outline(t["prod"], pi)
    mine = {k: curve(a["cuts"][a["photo"]][k]) if len(a["cuts"][a["photo"]][k]) > 2 else [] for k in ("outer", "hole")}
    share, worst = {1: (.14, 4), 2: (.12, 4), 3: (.08, 3)}[lv]     # 按人手描邊的抖動（約 1.5 像素）試算定的
    fine = lambda e: e["out"] + e["cut"] <= share and e["lost"] <= share and e["worst"] <= worst * tol  # noqa: E731
    e = edge(mine["outer"], real, tol) if mine["outer"] else None
    checks = []
    if "photo" in pub["edit"]:
        d = index()["cfg"]["pitch"]
        checks.append({"name": "拍摄角度", "ok": pi == t["pitch"], "hard": True,
                       "msg": "照片和场景的角度一致" if pi == t["pitch"] else f"照片的机位太{'高' if d[pi] > d[t['pitch']] else '低'}了，应选照片 {'ABC'[t['order'].index(t['pitch'])]}"})
    checks.append({"name": "边缘抠干净", "ok": bool(e) and fine(e), "hard": True, "msg": _say_edge(e) + (f"；最大偏差是照片宽的 {e['worst'] * 100:.1f}%" if not fine(e) else "") if e else "还没有描出轮廓"})
    if pub["hole"]:
        h = edge(mine["hole"], hole, tol) if mine["hole"] else None
        if h:       # 孔的內外相反
            h = {**h, "out": h["cut"], "cut": h["out"]}
        checks.append({"name": "把手中间抠掉", "ok": bool(h) and fine(h), "hard": True, "msg": _say_edge(h) if h else "把手中间还留着原来的背景"})

    m, r = (-1 if t["mirror"] else 1), _ratio()
    x, y = .5 + m * (a["x"] - .5), a["y"] * r
    g = ground(t["pitch"], x, y)
    where = _where(t, g, x, y)
    checks.append({"name": "摆放位置", "ok": not where, "hard": True, "msg": where or "稳稳放在空的桌面上"})
    if g is None or g[1] > 3.2 or g[1] < -4:
        g = SPOT        # 沒放在桌面上時，其餘項目按參考位置算
    good = size_at(t, g, pi)
    q = a["size"] / good
    lim = {1: .15, 2: .13, 3: .09}[lv]
    checks.append({"name": "大小比例", "ok": abs(q - 1) <= lim, "hard": lv == 1, "msg": "大小合适" if abs(q - 1) <= lim else f"放在这里，{name}比实际{'大' if q > 1 else '小'}了 {abs(q - 1) * 100:.0f}%"})
    if "flip" in pub["edit"]:
        side = "右" if t["mirror"] else "左"
        checks.append({"name": "受光方向", "ok": a["flip"] == t["mirror"], "hard": True, "msg": f"场景的光从{side}边来，" + (f"{name}也是{side}边亮" if a["flip"] == t["mirror"] else f"{name}却是另一边亮，应该{'左右翻转' if t['mirror'] else '用原来的方向'}")})
    if "color" in pub["edit"]:
        dt, db = a["temp"] - t["temp"], a["bright"] - t["bright"]
        ok = max(abs(dt), abs(db)) <= 1 if not strict else abs(dt) + abs(db) <= 1
        say = [w for w in (("偏暖" if dt > 0 else "偏冷") + f" {abs(dt)} 档" if dt else "", ("偏亮" if db > 0 else "偏暗") + f" {abs(db)} 档" if db else "") if w]
        checks.append({"name": "色调明暗", "ok": ok, "msg": f"和场景相比{'、'.join(say)}" + ("，在容许范围内" if ok else "") if say else "和场景一致"})
    if "shadow" in pub["edit"]:
        dx, dy = shadow_at(t, g)
        want = (m * dx / good, dy / good)
        ln, got = math.hypot(*want), math.hypot(*a["tip"])
        off = math.dist(want, a["tip"])
        ok = off <= max((.2 if strict else .28) * ln, .05)
        turn = abs(math.degrees(math.atan2(want[0] * a["tip"][1] - want[1] * a["tip"][0], want[0] * a["tip"][0] + want[1] * a["tip"][1])))
        say = [w for w in (f"方向差了 {turn:.0f} 度" if turn > 8 else "", f"影子太{'长' if got > ln else '短'}，应是现在的 {ln / max(got, 1e-6):.1f} 倍" if abs(got / ln - 1) > .15 else "") if w]
        checks.append({"name": "影子方向长短", "ok": ok, "msg": "和白瓷罐的影子一致" if ok else "，".join(say) or "和白瓷罐的影子有偏差"})
        real_d = index()["scenes"][f"{t['theme']}_{t['pitch']}{t['light']}"]["dark"] * 100
        soft = t["light"] == 1
        dd = DARKS[a["dark"]] - real_d
        say = [w for w in (f"场景的影子边缘{'柔和' if soft else '清楚'}" if a["soft"] != soft else "", f"影子太{'深' if dd > 0 else '浅'}" if abs(dd) > 18 else "") if w]
        checks.append({"name": "影子软硬浓淡", "ok": not say, "msg": "，".join(say) or "和场景的影子一致"})
    n = sum(c["ok"] for c in checks)
    passed = n >= len(checks) - (lv == 2) and all(c["ok"] for c in checks if c.get("hard"))
    thin = lambda ps: [[round(p[0], 4), round(p[1], 4)] for p in ps]  # noqa: E731
    # 講評：真實輪廓、自己的描邊，另附參考答案供前端畫出參考成品
    view = {"scene": pub["scene"], "w": pub["w"], "h": pub["h"], "darks": pub["darks"], "photos": pub["photos"], "mine": a, "ref": ref(t),
            "real": [thin(p) for p in (real, hole) if p], "path": [thin(p) for p in mine.values() if p]}
    return {"passed": passed, "score": round(100 * n / len(checks)), "checks": checks, "matte": view}


def _where(t: dict, g: tuple | None, x: float, y: float) -> str:
    """擺放位置的問題；沒問題返回空串。x、y 以畫面寬為單位（未翻轉）。"""
    if g is None or g[1] > 3.2:
        return "没有放在桌面上，看起来是飘着的"
    if g[1] > 1.9:
        return "太靠后，碰到后面的摆件了"
    jar, (sp, cp, _, _), r = index()["cfg"]["scene"]["ref"], scene_cam(t["pitch"]), _ratio()
    _, h, _, rad = PRODUCTS[t["prod"]]
    if math.dist(g, jar) < JAR_R + rad * .85:
        return "碰到白瓷罐了"

    def frame(p: tuple, height: float, side: float) -> tuple:
        """立在 p 處的物體在畫面上的外框；底面半徑按 0.42 算。"""
        u, v, k = _project(scene_cam(t["pitch"]), (*p, 0), r)
        return u - side * k, v - (height * cp + .42 * sp) * k, u + side * k, v + .42 * sp * k
    a, b = frame(g, h, rad), frame(jar, JAR_H, JAR_R)
    if a[0] < 0 or a[1] < 0 or a[2] > 1 or a[3] > r:
        return "产品超出画面了"
    over = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return "和白瓷罐叠在一起了" if over > .06 * (b[2] - b[0]) * (b[3] - b[1]) else ""
