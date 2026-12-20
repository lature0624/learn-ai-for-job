# 用途：M17-12b 調色與裁切模擬器（A0-4 色彩與構圖，2026-12-14）：把一張拍歪、偏色、雜亂的照片救回來：
#       ① 拉直，對照同一組裡已定稿的樣片調冷暖、明暗、對比、飽和；② 裁豎版封面；③ 裁橫幅並給標題選顏色。由 sim_tasks 調用，全部由程序判分。
#       素材是自製 3D 渲染（tools/exam_art/tone_scene.py），主體、雜物的位置由投影得出；拍歪和偏色由服務端按已知參數加上去，
#       所以「調對了沒有」可以和原圖逐塊比較，不用人工標註。圖片地址是加密編號，看不出參數。
#       坐標：照片內的點以照片中心為原點、照片寬為 1；裁切框 x、y＝框中心（在轉正後的坐標系裡）、w＝框寬。
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import itertools
import json
import math
import random
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .config import get_settings

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "tone"
PW, PH = 1500, 1000                 # 下發照片的像素
GW, GH = 36, 24                     # 小色塊圖
S_ORDER = ["car", "robot", "duck"]
# 主體：名稱、封面裡的占比（方向, 下限, 上限）、橫幅裡的占比、朝向的說法。範圍按「三分線＋不貼邊＋避開雜物」實際做得到的大小定，別寫做不到的值
SUBJ = {"car": ("小车", ("w", 50, 63), ("h", 42, 58), "车头"), "robot": ("机器人", ("h", 48, 64), ("h", 62, 80), "脸"), "duck": ("木鸭", ("h", 38, 47), ("h", 56, 74), "鸭嘴")}
SIDE = {"w": "宽度", "h": "高度"}
JUNK = {"can": "饮料罐", "tape": "胶带卷", "paper": "纸团", "strip": "插线板"}
KEYS = ("temp", "expo", "con", "sat")
NAMES = {"temp": "冷暖", "expo": "明暗", "con": "对比", "sat": "饱和"}
RANGE, ROT = (-8, 8), (-8.0, 8.0)
W_RANGE = (.15, 1.3)
COVERS, BANNERS = {"car": [(3, 4), (4, 5)], "robot": [(3, 4), (4, 5)], "duck": [(4, 5)]}, [(2, 1), (16, 9)]     # 木鴨太寬，3:4 幾乎沒有餘地
EDGE = .03                          # 主體離畫面邊緣至少 3%
INKS = ["#FFFFFF", "#1B2430", "#FFD166", "#C8322B", "#8C949C"]
TOL = {2: {"rot": .75, "third": 6.0, "cast": .31, "expo": 4.9, "con": .11, "sat": .15}, 3: {"rot": .5, "third": 4.0, "cast": .31, "expo": 4.9, "con": .11, "sat": .15}}
TOL[1] = TOL[2]
ZONE_W, ZONE_H = .40, (.20, .70)    # 橫幅標題區：占寬 40%，高度 20%～70%


@lru_cache(maxsize=1)
def index() -> dict:
    """素材索引：subj 主體外形、junk 雜物外形、grid 原圖的小色塊。"""
    return json.loads((ASSETS / "index.json").read_text())


# ---------------- 調色（前端 utils/simTone.js 同公式） ----------------

def _lin(v: float) -> float:
    return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4


def _srgb(v: float) -> float:
    v = min(1.0, max(0.0, v))
    return v * 12.92 if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055


def gains(a: dict) -> tuple[float, float, float]:
    """線性光下三個通道的倍數：冷暖每步紅增藍減 7%，明暗每步 1/6 檔。"""
    e = 2 ** (a["expo"] / 6)
    return e * 1.07 ** a["temp"], e, e * 1.07 ** -a["temp"]


def contrast_k(a: dict) -> float:
    return 1.07 ** a["con"]


def sat_k(a: dict) -> float:
    return 1.09 ** a["sat"]


def adjust(c: tuple, a: dict) -> tuple:
    """按四個滑桿調一個顏色（0～1）：先冷暖明暗，再以 0.45 為中心拉對比，最後調飽和。"""
    k, s = contrast_k(a), sat_k(a)
    v = [min(1.0, max(0.0, .45 + (_srgb(_lin(x) * g) - .45) * k)) for x, g in zip(c, gains(a))]
    y = .299 * v[0] + .587 * v[1] + .114 * v[2]
    return tuple(min(1.0, max(0.0, y + (x - y) * s)) for x in v)


def spoil(c: tuple, t: dict) -> tuple:
    """adjust 的逆運算：把正常的顏色弄壞，用同一組參數調回來就復原（截斷除外）。"""
    y = .299 * c[0] + .587 * c[1] + .114 * c[2]
    v = [min(1.0, max(0.0, .45 + (y + (x - y) / sat_k(t) - .45) / contrast_k(t))) for x in c]
    return tuple(_srgb(_lin(x) / g) for x, g in zip(v, gains(t)))


def _stats(cs: list) -> dict:
    """一組顏色的平均明度、明度起伏、顏色濃淡（離平均色的距離，不受偏色影響）、紅藍比。"""
    labs, red, blue = [], 0.0, 0.0
    for c in cs:
        r, g, b = (_lin(x) for x in c)
        red, blue = red + r, blue + b
        f = [v ** (1 / 3) if v > .008856 else 7.787 * v + 16 / 116 for v in ((.4124 * r + .3576 * g + .1805 * b) / .9505, .2126 * r + .7152 * g + .0722 * b, (.0193 * r + .1192 * g + .9505 * b) / 1.089)]
        labs.append((116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])))
    n = len(labs)
    m = [sum(x[i] for x in labs) / n for i in range(3)]
    return {"l": m[0], "rb": red / max(blue, 1e-6), "std": math.sqrt(sum((x[0] - m[0]) ** 2 for x in labs) / n), "c": math.sqrt(sum((x[1] - m[1]) ** 2 + (x[2] - m[2]) ** 2 for x in labs) / n)}


def measure(t: dict, a: dict) -> dict:
    """調完的照片和原圖比：cast 紅藍比的差（對數，每步冷暖約 0.135）、expo 明度差、con 起伏比、sat 濃度比。"""
    good = [tuple(v / 255 for v in c) for c in index()[t["pic"]]["grid"]]
    p, q = _stats([adjust(spoil(c, t), a) for c in good]), _stats(good)
    return {"cast": math.log(p["rb"] / q["rb"]), "expo": p["l"] - q["l"], "con": p["std"] / q["std"] - 1, "sat": p["c"] / q["c"] - 1}


# ---------------- 幾何 ----------------

def _turn(p: tuple, deg: float) -> tuple:
    a = math.radians(deg)
    return p[0] * math.cos(a) - p[1] * math.sin(a), p[0] * math.sin(a) + p[1] * math.cos(a)


def zoom(deg: float) -> float:
    """原圖轉 deg 度後，裡面放得下的同比例畫面最多占多大（＝下發照片寬 ÷ 原圖寬）。"""
    a, r = math.radians(abs(deg)), PW / PH
    return 1 / (math.cos(a) + r * math.sin(a))


def _flat(p: list, mirror: bool) -> tuple:
    """原圖比例坐標（x 占寬、y 也以寬為單位）→ 以中心為原點，含翻轉。"""
    x = p[0] - .5
    return (-x if mirror else x), p[1] - PH / PW / 2


def view_poly(poly: list, t: dict, rot: float) -> list:
    """外形上的點在「用戶轉了 rot 度之後」的坐標。"""
    z = zoom(t["tilt"])
    return [tuple(v / z for v in _turn(_flat(p, t["mirror"]), t["tilt"] + rot)) for p in poly]


def frame(crop: dict, ar: float) -> tuple[float, float, float, float]:
    """裁切框（左, 上, 寬, 高）。"""
    h = crop["w"] / ar
    return crop["x"] - crop["w"] / 2, crop["y"] - h / 2, crop["w"], h


def _bbox(poly: list, f: tuple) -> tuple:
    """外形在裁切框裡的範圍（左, 上, 右, 下，0～1）。"""
    xs, ys = [(p[0] - f[0]) / f[2] for p in poly], [(p[1] - f[1]) / f[3] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def blank(f: tuple, rot: float) -> bool:
    """裁切框是否露出照片以外的空白。"""
    for x, y in ((f[0], f[1]), (f[0] + f[2], f[1]), (f[0], f[1] + f[3]), (f[0] + f[2], f[1] + f[3])):
        u, v = _turn((x, y), -rot)
        if abs(u) > .5 + .002 or abs(v) > PH / PW / 2 + .002:
            return True
    return False


def zone(right: bool) -> tuple[float, float, float, float]:
    """橫幅裡標題區的範圍（左, 上, 右, 下）。"""
    x = 1 - .05 - ZONE_W if right else .05
    return x, ZONE_H[0], x + ZONE_W, ZONE_H[1]


def _lum(c: tuple) -> float:
    r, g, b = (_lin(x) for x in c)
    return .2126 * r + .7152 * g + .0722 * b


def ink_fit(t: dict, a: dict, f: tuple) -> list[float]:
    """各標題顏色在標題區裡的最差對比度（去掉最差的 5% 取樣點）。"""
    grid, z, box = index()[t["pic"]]["grid"], zoom(t["tilt"]), zone(t["right"])
    ls = []
    for i in range(12):
        for j in range(6):
            p = f[0] + f[2] * (box[0] + (box[2] - box[0]) * (i + .5) / 12), f[1] + f[3] * (box[1] + (box[3] - box[1]) * (j + .5) / 6)
            u, v = _turn((p[0] * z, p[1] * z), -(t["tilt"] + a["rot"]))
            x, y = int(((-u if t["mirror"] else u) + .5) * GW), int((v * PW / PH + .5) * GH)
            c = grid[min(GH - 1, max(0, y)) * GW + min(GW - 1, max(0, x))]
            ls.append(_lum(adjust(spoil(tuple(q / 255 for q in c), t), a)))
    out = []
    for ink in INKS:
        k = _lum(tuple(int(ink[i:i + 2], 16) / 255 for i in (1, 3, 5)))
        out.append(sorted((max(k, v) + .05) / (min(k, v) + .05) for v in ls)[3])
    return out


# ---------------- 圖片 ----------------

def _key(label: bytes, msg: bytes, n: int) -> bytes:
    k = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(k, b"tone-" + label + msg, hashlib.sha256).digest()[:n]


def encode(t: dict, nonce: bytes, ref_pic: bool = False) -> str:
    """照片參數 → 不可讀的編號；nonce（6 字節）按題派生。"""
    n, v = t["pic"].split("_")
    raw = bytes([S_ORDER.index(n), 2 if ref_pic else "ab".index(v), int(t["mirror"]), round(t["tilt"] * 2) + 32, *(t[k] + 16 for k in KEYS)])
    body = nonce + bytes(a ^ b for a, b in zip(raw, _key(b"enc", nonce, len(raw))))
    return base64.urlsafe_b64encode(body + _key(b"mac", body, 7)).decode()


def decode(key: str) -> tuple | None:
    """編號還原為 (圖名, 翻轉, 歪斜, 四個偏移)；無效返回 None。"""
    if not re.fullmatch(r"[\w-]{28}", key or "", re.ASCII):
        return None
    b = base64.urlsafe_b64decode(key)
    body = b[:-7]
    if not hmac.compare_digest(_key(b"mac", body, 7), b[-7:]):
        return None
    r = bytes(x ^ y for x, y in zip(body[6:], _key(b"enc", body[:6], len(body) - 6)))
    return f"{S_ORDER[r[0]]}_{'abr'[r[1]]}", bool(r[2]), (r[3] - 32) / 2, tuple(x - 16 for x in r[4:])


@lru_cache(maxsize=16)
def _picture(pic: str, mirror: bool, tilt: float, off: tuple) -> bytes:
    """照片：翻轉、拍歪並裁掉空角、弄壞顏色；樣片（_r）只翻轉。"""
    with Image.open(ASSETS / f"{pic}.jpg") as im:
        im = im.convert("RGB")
    if mirror:
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if pic.endswith("_r"):
        im = im.resize((900, 600), Image.Resampling.LANCZOS)
    else:
        w, h = im.size
        z, a = zoom(tilt) * w / PW, math.radians(tilt)      # 下發照片的點 (X, Y) → 原圖的點
        c, s = math.cos(a) * z, math.sin(a) * z
        im = im.transform((PW, PH), Image.Transform.AFFINE, (c, s, w / 2 - c * PW / 2 - s * PH / 2, -s, c, h / 2 + s * PW / 2 - c * PH / 2), Image.Resampling.BICUBIC)
        t = dict(zip(KEYS, off))
        k = 1 / sat_k(t)        # 與 spoil 同序：飽和 → 對比 → 明暗冷暖
        lr, lg, lb = .299 * (1 - k), .587 * (1 - k), .114 * (1 - k)
        im = im.convert("RGB", (lr + k, lg, lb, 0, lr, lg + k, lb, 0, lr, lg, lb + k, 0))
        im = im.point([round(255 * _srgb(_lin(min(1.0, max(0.0, .45 + (v / 255 - .45) / contrast_k(t)))) / g)) for g in gains(t) for v in range(256)])
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def image(key: str) -> bytes | None:
    """按加密編號返回照片或樣片的 JPEG；無效返回 None。"""
    d = decode(key)
    return _picture(*d) if d else None


# ---------------- 出題 ----------------

def _rule(side: str, lo: int, hi: int) -> dict:
    return {"side": side, "lo": lo, "hi": hi}


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 答案）。第 1 關只拉直和裁封面；第 2、3 關加調色和橫幅，第 3 關沒有取色讀數和輔助線。"""
    n = rng.choice(S_ORDER)
    t = {"pic": f"{n}_{rng.choice('ab')}", "mirror": rng.random() < .5, "tilt": rng.choice([-1, 1]) * rng.choice([2.5, 3.0, 3.5, 4.0, 4.5]), "level": level, **dict.fromkeys(KEYS, 0)}
    t["right"] = not t["mirror"]        # 主體朝右，標題和留白就在右邊
    if level > 1:
        # 參數＝要調回來的步數：偏冷或偏暖、偏暗或略過曝（淺色場景不出過曝，會丟細節）、發灰、色彩寡淡或過濃
        t.update(temp=rng.choice([-5, -4, -3, 3, 4, 5]), expo=rng.choice([3, 4, 5] if n == "robot" else [-3, 3, 4, 5]), con=rng.choice([3, 4, 5]), sat=rng.choice([-3, 3, 4, 5]))
    name, cv, bn, head = SUBJ[n]
    cover, banner = rng.choice(COVERS[n]), rng.choice(BANNERS)
    pub = {"level": level, "name": name, "src": f"/api/sim/tone/{encode(t, rng.randbytes(6))}.jpg", "ref": f"/api/sim/tone/{encode(t, rng.randbytes(6), True)}.jpg" if level > 1 else "",
           "ph": round(PH / PW, 6), "cover": {"ar": list(cover), **_rule(*cv)}, "range": list(RANGE), "rots": list(ROT), "wr": list(W_RANGE),
           "edit": ["rot", "cover"] if level == 1 else ["rot", "color", "cover", "banner"], "grid": level < 3, "pick": level == 2,
           "init": {"rot": 0.0, **dict.fromkeys(KEYS, 0), "cover": {"x": 0.0, "y": 0.0, "w": round(PH / PW * cover[0] / cover[1], 4)}, "banner": {"x": 0.0, "y": 0.0, "w": 1.0}, "ink": -1}}
    tol, junk = TOL[level], "、".join(JUNK[k] for k, _ in index()[t["pic"]]["junk"])
    spec = ["拉直照片，让桌沿水平", f"封面 {cover[0]}:{cover[1]}：{name}完整，{SIDE[cv[0]]}占画面的 {cv[1]}%～{cv[2]}%，离四边至少 {EDGE:.0%}",
            f"封面里{name}的中心放在竖向三分线上（误差 {tol['third']:g}% 以内），{head}朝着的一侧多留空间", f"桌上的杂物（{junk}）不能出现在画面里", "裁切不能露出照片外的空白"]
    if level > 1:
        pub.update(banner={"ar": list(banner), **_rule(*bn), "zone": [round(v, 4) for v in zone(t["right"])]}, inks=INKS)
        spec = [spec[0], "冷暖、明暗、对比、饱和调到和样片一致（同一组图，同一个灯光）", *spec[1:3],
                f"横幅 {banner[0]}:{banner[1]}：{name}完整，{SIDE[bn[0]]}占画面的 {bn[1]}%～{bn[2]}%，离四边至少 {EDGE:.0%}；{'右' if t['right'] else '左'}侧虚线框留给标题，{name}不能进去", *spec[3:],
                "横幅标题的颜色要看得清：和标题区画面的对比度不低于 4.5:1",
                "对比、饱和、标题颜色这三项，最多一项不达标；其余必须做到" if level == 2 else "上面每一项都必须达标"]
        if level == 3:
            pub["strict"] = True
    pub["spec"] = spec
    return pub, t


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。本關不能改的項目用預設值。"""
    num = lambda v, a, b: isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    whole = lambda v, a, b: isinstance(v, int) and num(v, a, b)  # noqa: E731
    crop = lambda e: isinstance(e, dict) and num(e.get("x"), -1, 1) and num(e.get("y"), -1, 1) and num(e.get("w"), *W_RANGE)  # noqa: E731
    if not (num(ans.get("rot"), *ROT) and all(whole(ans.get(k), *RANGE) for k in KEYS) and crop(ans.get("cover")) and crop(ans.get("banner")) and whole(ans.get("ink"), -1, len(INKS) - 1)):
        return None
    a = {"rot": ans["rot"], **{k: ans[k] for k in KEYS}, **{k: {c: ans[k][c] for c in "xyw"} for k in ("cover", "banner")}, "ink": ans["ink"]}
    if pub["level"] == 1:
        a.update({k: pub["init"][k] for k in (*KEYS, "banner", "ink")})
    return a


def crop_check(pub: dict, t: dict, a: dict, which: str) -> dict[str, list[str]]:
    """一張裁切的問題：size 主體完整和占比、junk 雜物、place 位置（封面：三分線；橫幅：不進標題區）、blank 空白角。"""
    r, d = pub[which], index()[t["pic"]]
    f = frame(a[which], r["ar"][0] / r["ar"][1])
    b = _bbox(view_poly(d["subj"], t, a["rot"]), f)
    out = {"size": [], "junk": [], "place": [], "blank": ["露出了照片外的空白"] if blank(f, a["rot"]) else []}
    if min(b[0], b[1], 1 - b[2], 1 - b[3]) < EDGE - .002:
        out["size"].append(f"{pub['name']}{'被切掉了' if min(b[0], b[1], 1 - b[2], 1 - b[3]) < 0 else '离边缘太近'}")
    v = 100 * (b[2] - b[0] if r["side"] == "w" else b[3] - b[1])
    if not r["lo"] - .5 <= v <= r["hi"] + .5:
        out["size"].append(f"{SIDE[r['side']]}占 {v:.0f}%，要求 {r['lo']}%～{r['hi']}%")
    for k, p in d["junk"]:
        j = _bbox(view_poly(p, t, a["rot"]), f)
        if j[0] < 1 and j[2] > 0 and j[1] < 1 and j[3] > 0 and _inside(view_poly(p, t, a["rot"]), f):
            out["junk"].append(JUNK[k])
    if which == "cover":
        want, mid = (1 / 3 if t["right"] else 2 / 3), (b[0] + b[2]) / 2
        if abs(mid - want) * 100 > TOL[pub["level"]]["third"] + .05:
            out["place"].append(f"中心在画面宽度的 {mid:.0%}，应在 {want:.0%} 附近，{SUBJ[t['pic'].split('_')[0]][3]}朝向的一侧留空")
    else:
        z = r["zone"]
        if b[0] < z[2] and b[2] > z[0] and b[1] < z[3] and b[3] > z[1]:
            out["place"].append(f"{pub['name']}进了标题区")
    return out


def _inside(poly: list, f: tuple) -> bool:
    """凸外形和裁切框是否真的相交（分離軸：框的兩個方向已由外框判斷，這裡查外形各邊）。"""
    cs = [(f[0], f[1]), (f[0] + f[2], f[1]), (f[0] + f[2], f[1] + f[3]), (f[0], f[1] + f[3])]
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        nx, ny = y1 - y0, x0 - x1
        side = [(x - x0) * nx + (y - y0) * ny for x, y in poly]
        s = 1 if sum(side) < 0 else -1
        if min(s * ((x - x0) * nx + (y - y0) * ny) for x, y in cs) > 1e-9:
            return False
    return True


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    lv, tol = pub["level"], TOL[pub["level"]]
    left = t["tilt"] + a["rot"]
    checks = [{"name": "拉直", "ok": abs(left) <= tol["rot"] + .01, "hard": True, "msg": "桌沿水平" if abs(left) < .05 else f"桌沿还斜 {abs(left):.1f}°（{tol['rot']:g}° 以内算直）"}]
    if lv > 1:
        m = measure(t, a)
        say = {"cast": ("整体偏黄，要调冷一点", "整体偏蓝，要调暖一点"), "expo": ("比样片亮，要压暗一点", "比样片暗，要提亮一点"),
               "con": ("对比太强，要减一点", "画面发灰，要加对比"), "sat": ("颜色太浓，要减饱和", "颜色太淡，要加饱和")}
        for k, name, key in (("cast", "冷暖和样片一致", "temp"), ("expo", "明暗和样片一致", "expo"), ("con", "对比度和样片一致", "con"), ("sat", "饱和度和样片一致", "sat")):
            ok = abs(m[k]) <= tol[k]
            d = t[key] - a[key]
            checks.append({"name": name, "ok": ok, "hard": k in ("cast", "expo"), "msg": ("调到位了" if ok else say[k][0 if m[k] > 0 else 1]) + (f"；参考值 {t[key]:+d}，你调的是 {a[key]:+d}" if d else "")})
    n = pub["name"]
    for which, cn in (("cover", "封面"), ("banner", "横幅"))[:1 if lv == 1 else 2]:
        p = crop_check(pub, t, a, which)
        say = p["size"] + p["blank"]
        checks.append({"name": f"{cn}：主体完整、大小合适", "ok": not say, "hard": True, "msg": "；".join(say) or f"{n}完整，大小合适"})
        checks.append({"name": f"{cn}：没有杂物", "ok": not p["junk"], "hard": True, "msg": "还能看到：" + "、".join(p["junk"]) if p["junk"] else "画面干净"})
        checks.append({"name": "封面：主体位置" if which == "cover" else "横幅：给标题留位", "ok": not p["place"], "hard": True, "msg": "；".join(p["place"]) or ("在三分线上，朝向一侧留了空间" if which == "cover" else "标题区是空的")})
    if lv > 1:
        f = frame(a["banner"], pub["banner"]["ar"][0] / pub["banner"]["ar"][1])
        c = ink_fit(t, a, f)[a["ink"]] if a["ink"] >= 0 else 0
        checks.append({"name": "标题颜色看得清", "ok": c >= 4.5, "msg": "还没有选颜色" if a["ink"] < 0 else f"和背景的对比度约 {c:.1f}:1，要求 4.5:1"})
    k = sum(c["ok"] for c in checks)
    passed = k >= len(checks) - (lv == 2) and all(c["ok"] for c in checks if c.get("hard"))
    view = {**{x: pub[x] for x in ("level", "name", "src", "ref", "ph", "cover")}, "mine": a, "good": ref(pub, t)}
    if lv > 1:
        view.update(banner=pub["banner"], inks=INKS)
    return {"passed": passed, "score": round(100 * k / len(checks)), "checks": checks, "tone": view}


# ---------------- 參考答案 ----------------

def ref(pub: dict, t: dict) -> dict:
    """參考做法：轉正、參數調回原圖；裁切逐格試大小和位置，優先取「大小、位置各偏一點也仍合格」的一種。測試、講評和走查用。"""
    a = {"rot": -t["tilt"], **{k: t[k] for k in KEYS}, "ink": -1}
    subj = view_poly(index()[t["pic"]]["subj"], t, a["rot"])
    for which in ("cover", "banner"):
        a[which] = dict(pub["init"][which])
        if which not in pub["edit"]:
            continue
        r = pub[which]
        ar = r["ar"][0] / r["ar"][1]
        x0, x1, y0, y1 = min(p[0] for p in subj), max(p[0] for p in subj), min(p[1] for p in subj), max(p[1] for p in subj)
        mid = (r["lo"] + r["hi"]) / 2

        def fits(c: dict) -> bool:
            return not any(crop_check(pub, t, {**a, which: c}, which).values())

        first = best = None
        for pc, u, bot in itertools.product(sorted(range(r["lo"] + 1, r["hi"]), key=lambda v: abs(v - mid)), [1 / 3] if which == "cover" else [.30, .33, .27, .36, .24, .39, .21],
                                            (.10, .14, .07, .18, .22, .27, .32, .05, .38, .44)):
            w = (x1 - x0) / pc * 100 if r["side"] == "w" else (y1 - y0) / pc * 100 * ar
            h = w / ar
            c = {"x": round((x0 + x1) / 2 + (.5 - u) * w * (1 if t["right"] else -1), 4), "y": round(y1 + bot * h - h / 2, 4), "w": round(w, 4)}
            if not fits(c):
                continue
            first = first or c
            if all(fits({**c, k: c[k] + d * (.016 if k == "w" else .012) * w}) for k in "xyw" for d in (-1, 1)):
                best = c
                break
        a[which] = best or first or a[which]
    if "banner" in pub["edit"]:
        c = ink_fit(t, a, frame(a["banner"], pub["banner"]["ar"][0] / pub["banner"]["ar"][1]))
        a["ink"] = max(range(len(c)), key=lambda i: c[i])
    return a
