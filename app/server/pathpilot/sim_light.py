# 用途：M16-4 布光模擬器（B0-4，2026-12-13）：三盞燈（主燈、輔燈、輪廓燈）拖位置、調高度／功率／柔硬，按客戶要求布光。純函數，由 sim_tasks 調用。
#       物理模型：照度 E＝功率÷距離²×cos(入射角)；臉部兩個測光點朝向左右 45°；25% 功率、2 米、正對＝F5.6。前端 utils/simLight.js 用同一公式。
#       方位 az：0＝相機方向，正數＝畫面右側，±180＝人物正後方；步進 15°。高度 el：0 平齊、40 斜上方、75 頭頂。
from __future__ import annotations

import math
import random

AZS, ELS = list(range(-165, 181, 15)), [0, 40, 75]
DS = [1.0, 1.5, 2.0, 2.5, 3.0]
PS = [3, 4, 6, 9, 12, 18, 25, 35, 50, 70, 100]   # 功率 %，每格半檔
KEYS = ("key", "fill", "back")
NAME = {"key": "主灯", "fill": "辅灯", "back": "轮廓灯"}
EL_NAME = {0: "与脸平齐", 40: "斜上方", 75: "头顶"}
E0 = 0.25 / 4       # F5.6 對應的照度
DARK = 1e-6         # 低於此照度視為沒有光（cos90° 的浮點殘差也算沒有光）
TOL = 0.5           # 曝光、明暗對比容許誤差（檔）
F_STOPS = {"4": -1, "5.6": 0, "8": 1}
# 布光風格：效果描述、可接受的主光方位和高度、參考解方位、亮暗差（檔）
STYLES = {
    "loop": {"say": "整张脸基本都亮，只在鼻子另一侧留一小块影子，亲切自然", "az": (15, 30), "el": (40,), "ref": 30, "stops": 1, "name": "环形光"},
    "rem": {"say": "暗的那侧脸颊上留出一块三角形亮斑，有故事感", "az": (30, 45), "el": (40,), "ref": 45, "stops": 2, "name": "伦勃朗光"},
    "split": {"say": "只亮半边脸，另外半边沉进暗处，有悬念感", "az": (75, 90, 105), "el": (0, 40), "ref": 90, "stops": 3, "name": "侧光"},
}
USE = {"loop": "美妆口播", "rem": "人物访谈", "split": "悬疑短剧海报"}


def strength(x: dict) -> float:
    """燈打到人物位置的照度（不計入射角）；關燈為 0。"""
    return x["p"] / 100 / x["d"] ** 2 if x["on"] else 0.0


def face(lights: dict, side: int) -> float:
    """臉部一側測光點的照度；side＝1 畫面右側、-1 左側。"""
    s = 0.0
    for x in lights.values():
        s += strength(x) * max(0.0, math.cos(math.radians(x["az"] - 45 * side)) * math.cos(math.radians(x["el"])))
    return s


def stops(e: float, ref: float) -> float:
    """相差幾檔，截在 ±9；低於 DARK 視為沒有光。"""
    return max(-9.0, min(9.0, math.log2(max(e, DARK) / max(ref, DARK))))


def seen(x: dict) -> str:
    """燈是否入鏡或擋鏡頭；沒有問題返回空串。"""
    if not x["on"] or x["el"]:
        return ""
    return "立在人物背后，会拍进画面" if abs(x["az"]) >= 150 else "挡在镜头正前方" if abs(x["az"]) <= 15 else ""


def ref_lights(t: dict) -> dict:
    """參考解：主光取風格的標準方位，枚舉功率和距離使曝光、對比最接近目標。"""
    st, s = STYLES[t["style"]], t["side"]
    goal = E0 * 2 ** F_STOPS[t["f"]]
    best = None
    for kp in PS:
        key = {"on": True, "az": s * st["ref"], "el": st["el"][-1], "d": 1.5, "p": kp, "soft": t["soft"]}
        for fd in DS:
            for fp in PS:
                li = {"key": key, "fill": {"on": True, "az": -s * 30, "el": 40, "d": fd, "p": fp, "soft": True}}
                if strength(li["fill"]) >= strength(key):
                    continue
                a, b = face(li, s), face(li, -s)
                cost = abs(stops(a, goal)) + abs(stops(a, b) - st["stops"])
                if best is None or cost < best[0] - 1e-9:
                    best = (cost, li, a)
    _, li, a = best
    back = {"on": True, "az": -s * 135, "el": 40, "soft": False}
    back.update(min(({"d": d, "p": p} for d in DS for p in PS), key=lambda x: abs(stops(x["p"] / 100 / x["d"] ** 2, a))))
    return {**li, "back": back}


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 答案）。第 1 關只調主燈；第 3 關沒有測光表且全部做到。"""
    t = {"style": rng.choice(sorted(STYLES)), "side": rng.choice([-1, 1]), "soft": rng.random() < 0.5, "f": rng.choice(sorted(F_STOPS))}
    st, s = STYLES[t["style"]], t["side"]
    init = {  # 起始布光：主燈在另一側且柔硬相反、輔燈過強、輪廓燈入鏡
        "key": {"on": True, "az": -s * rng.choice([60, 120]), "el": 75, "d": rng.choice([1.0, 3.0]), "p": rng.choice([3, 100]), "soft": not t["soft"]},
        "fill": {"on": True, "az": s * rng.choice([45, 60]), "el": 0, "d": 1.0, "p": rng.choice([50, 70]), "soft": False},
        "back": {"on": True, "az": rng.choice([165, 180, -165]), "el": 0, "d": 2.0, "p": rng.choice([3, 4]), "soft": True}}
    if level == 1:
        good = ref_lights(t)
        init["fill"], init["back"] = good["fill"], good["back"]
    side = "左" if s < 0 else "右"
    n = st["stops"]
    spec = [f"主光从画面{side}侧打来：{st['say']}", "鼻子的影子往斜下方落，眼窝不能全黑" if st["el"] == (40,) else "主光不要从头顶往下打",
            "影子边缘柔和，过渡慢" if t["soft"] else "影子边缘清晰、利落", f"相机定在 F{t['f']}：脸的亮面测光为 F{t['f']}，误差不超过半档"]
    if level > 1:
        spec += [f"脸的暗面比亮面暗 {n} 档，误差不超过半档", "辅光要比主光弱，而且不能打出第二个清晰的影子", "头和肩膀边缘有一道轮廓光，从背后斜上方打，强度与脸的亮面相差 1 档以内"]
    spec.append("灯不能拍进画面，也不能挡住镜头")
    pub = {"use": USE[t["style"]], "f": t["f"], "init": init, "spec": spec, "ds": DS, "ps": PS, "els": ELS, "names": NAME,
           "edit": ["key"] if level == 1 else list(KEYS), "meter": level < 3,
           "tips": ["功率减半，暗 1 档；功率加倍，亮 1 档", "灯离人的距离加倍，暗 2 档"]}
    if level == 3:
        pub["strict"] = True
        pub["tips"].append("测光表坏了。已知：1 盏灯 25% 功率、离人 2 米、正对着照，测光是 F5.6；斜着照会再暗一些")
    return pub, t


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；不可調的燈一律用題目給定的設置。"""
    li = ans.get("lights")
    out = {}
    for k in KEYS:
        x = pub["init"][k] if k not in pub["edit"] else li.get(k) if isinstance(li, dict) else None
        if not isinstance(x, dict) or any(isinstance(x.get(n), bool) or x.get(n) not in v for n, v in (("az", AZS), ("el", ELS), ("d", DS), ("p", PS))) \
                or not isinstance(x.get("on"), bool) or not isinstance(x.get("soft"), bool):
            return None
        out[k] = {n: x[n] for n in ("on", "az", "el", "d", "p", "soft")}
    return out


def _where(x: dict) -> str:
    a = x["az"]
    return ("相机方向" if a == 0 else "人物正后方" if a == 180 else f"画面{'右' if a > 0 else '左'}侧 {abs(a)}°") + "、" + EL_NAME[x["el"]]


def _f(e: float) -> str:
    """照度 → 光圈讀數。"""
    return f"F{5.657 * math.sqrt(e / E0):.1f}" if e > DARK else "没有光"


def grade(pub: dict, t: dict, li: dict) -> dict:
    """按客戶要求逐項判分；li 為 clean() 的結果。"""
    st, s, one, strict = STYLES[t["style"]], t["side"], len(pub["edit"]) == 1, bool(pub.get("strict"))
    key, fill, back = li["key"], li["fill"], li["back"]
    side = "左" if s < 0 else "右"
    goal = E0 * 2 ** F_STOPS[t["f"]]
    a, b = face(li, s), face(li, -s)
    off, gap, rim = stops(a, goal), stops(a, b) if a > 0 else 0.0, stops(strength(back), a) if a > 0 else 9.0
    hidden = [f"{NAME[k]}{seen(x)}" for k, x in li.items() if seen(x)]
    lo, hi = st["az"][0], st["az"][-1]
    fill_why = ("辅灯没有开" if not fill["on"] else "辅灯是硬光，会多出一个清晰的影子，换成柔光" if not fill["soft"]
                else "辅灯比主灯还强" if strength(fill) >= strength(key) else "辅灯应放在相机这一侧，提亮脸的暗面" if abs(fill["az"]) > 75 else "")
    back_why = ("轮廓灯没有开" if not back["on"] else "轮廓灯要放到人物背后" if abs(back["az"]) < 120 else "轮廓灯要升到斜上方" if not back["el"]
                else f"轮廓灯比脸的亮面{'亮' if rim > 0 else '暗'} {abs(rim):.1f} 档" if abs(rim) > 1 + 1e-6 else "")
    checks = [
        {"name": "主光方向", "ok": key["on"] and key["az"] * s in st["az"], "hard": True,
         "msg": ("主灯没有开" if not key["on"] else f"主灯在{_where(key)}") + f"。{st['name']}要放在画面{side}侧 {lo}°–{hi}°"},
        {"name": "主光高度", "ok": key["on"] and key["el"] in st["el"],
         "msg": f"主灯{EL_NAME[key['el']]}" + ("，眼窝会发黑" if key["el"] == 75 else "，鼻影不会往下落" if key["el"] not in st["el"] else "，高度合适")},
        {"name": "影子边缘", "ok": key["on"] and key["soft"] == t["soft"], "msg": f"主灯用了{'柔光箱，影子边缘柔和' if key['soft'] else '裸灯，影子边缘清晰'}；客户要{'柔和' if t['soft'] else '清晰'}的"},
        {"name": "曝光", "ok": abs(off) <= TOL + 1e-6, "hard": True, "msg": f"亮面测光 {_f(a)}，目标 F{t['f']}" + ("" if abs(off) <= TOL + 1e-6 else "，太亮" if off > 0 else "，太暗")},
        {"name": "明暗对比", "ok": a > 0 and abs(gap - st["stops"]) <= TOL + 1e-6, "hard": True,
         "msg": ("暗面完全没有光" if b <= DARK else f"暗面比亮面暗 {gap:.1f} 档") + f"，目标 {st['stops']} 档" + ("" if abs(gap - st["stops"]) <= TOL + 1e-6 else "。辅灯调弱或移远" if gap < st["stops"] else "。辅灯调强或移近")},
        {"name": "辅光", "ok": not fill_why, "msg": fill_why or "辅光柔和，也比主光弱"},
        {"name": "轮廓光", "ok": not back_why, "msg": back_why or "轮廓光把人和背景分开了"},
        {"name": "灯位不穿帮", "ok": not hidden, "msg": "；".join(hidden) or "灯都在画面外"}]
    if one:
        checks = [c for c in checks if c["name"] not in ("明暗对比", "辅光", "轮廓光")]
    n = sum(c["ok"] for c in checks)
    return {"passed": n >= len(checks) - (not strict) and all(c["ok"] for c in checks if c.get("hard")), "score": round(100 * n / len(checks)), "checks": checks}
