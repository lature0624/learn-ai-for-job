# 用途：M17-12b 零件檢測台模擬器（C1-3，2026-12-14）：把一台「稱重＋相機」的檢測台調準，再跑一批零件：
#       ① 稱重：從記錄裡挑兩段穩定的讀數做兩點校準，再選中值濾波和平均點數，擋掉跳點、抵消皮帶震動；② 標定：用標準條算出每像素多少毫米；
#       ③ 識別：選光線、亮暗、門檻和缺口上限，用卡尺量過的試樣核對；④ 跑一批：機器先判，貼近界限的由人用卡尺複核（次數有限），再定開工點檢。
#       純函數，由 sim_tasks 調用，全部由程序判分。直徑和缺口由 tools/exam_art/gauge_build.py 對每張照片、每個門檻真的量過，存成 assets/gauge/{零件}.bin；照片是程序畫的。
#       前端 utils/simGauge.js 的 filterAt()、weightOf()、judge() 必須和這裡一致，measureOf() 必須和那張表一致（tests/sim-gauge.test.mjs 有比對）。
# 作答：{win [空載段起點, 砝碼段起點], med, avg, plate, ln [左, 右], light, dark 0|1, thr, notch, hand {零件序號: "ok"|"ng"}, keep}。第 1 關只用 light、dark、thr、notch。
#       人工複核的量測走 sim-act（body.part），真值只在服務端；沒有量過的零件不能改判。
from __future__ import annotations

import json
import math
import random
import struct
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "gauge"
LIGHTS = [("top", "顶光直射", "灯在相机旁边，直接照下来"), ("side", "低角度侧光", "灯贴着皮带，从左边照过来"), ("dome", "漫射光", "灯罩把光打散，四面都亮"), ("back", "背光", "灯在皮带下面，从下往上照")]
KEYS = [x[0] for x in LIGHTS]
NT, NP = 62, 48                     # 門檻檔數、每種零件幾個
THR, NOTCH = (4, 248, 4), (5, 40, 5)
MEDS, AVG = (1, 3, 5, 7), (1, 50)
LOG, SEG, SIG = 420, 60, 64         # 校準記錄長度、取平均的一段、每個零件過秤的讀數個數（每秒 100 個）
PLATES = [("flat", "平放在皮带上拍的"), ("high", "垫高 30 毫米拍的"), ("tilt", "一头翘起来拍的")]
KEEP = [("std", "每班开工前，用标准件和砝码各测一次，差得多就停线重校"), ("zero", "让程序每小时把平均值自动调回标准值"),
        ("rate", "只看总的准确率，超过 95% 就不用管"), ("late", "等客户投诉了，再重新校准")]
DEVICES = {
    "washer": {"name": "金属垫圈", "belt": "深色皮带，不透光", "nom": [16, 20, 24], "w": 12.0, "cal": 20},
    "rubber": {"name": "橡胶圈", "belt": "浅色半透明皮带，有污渍", "nom": [20, 24, 28], "w": 6.0, "cal": 10},
    "cookie": {"name": "饼干", "belt": "蓝色食品皮带，不透光，在黑白相机里是灰的", "nom": [40, 48, 56], "w": 15.0, "cal": 20}}
HAND = 4                            # 人工最多複核幾個
DIA, SCALE, GAIN, WERR = .8, .012, .01, .01      # 直徑誤差（像素）、比例誤差、校準誤差、稱重誤差（佔標準重量）
MIX = {1: {0: 6, 2: 2, 3: 3, 4: 1}, 2: {0: 8, 1: 3, 2: 2, 3: 2, 4: 1}, 3: {0: 10, 1: 4, 2: 2, 3: 2, 4: 2}}      # 一批零件的構成（kind 見 gauge_build.library）；其中 2 個正常件做成偏輕
SAMPLE = {0: 5, 1: 1, 2: 2, 3: 2, 4: 2}


@lru_cache
def meta() -> dict:
    return json.loads((ASSETS / "meta.json").read_text())


@lru_cache
def _table(dev: str) -> bytes:
    return (ASSETS / f"{dev}.bin").read_bytes()


def photos(dev: str, light: str) -> str | None:
    """48 張照片接成一串，每像素一個字符（chr(48＋級數)，一級＝亮度 4）。"""
    return (ASSETS / f"{dev}_{light}.txt").read_text() if dev in DEVICES and light in KEYS else None


def measure(dev: str, i: int, light: str, dark: int, thr: int) -> tuple[float, int] | None:
    """照片裡量到的 (直徑像素, 缺口%)；沒找到零件返回 None。"""
    k = ((KEYS.index(light) * 2 + int(dark)) * NT + thr // 4 - 1) * NP + i
    b, n = _table(dev), 4 * 2 * NT * NP
    area = struct.unpack_from("<H", b, 2 * k)[0]
    return (2 * math.sqrt(area / math.pi), b[2 * n + k]) if area else None


def filter_at(sig: list[int], med: int, avg: int, end: int) -> float:
    """第 end 個讀數時的濾波結果：先取最近 med 個的中值，再平均最近 avg 個。"""
    out = []
    for j in range(max(0, end - avg + 1), end + 1):
        w = sorted(sig[max(0, j - med + 1):j + 1])
        out.append(w[len(w) // 2])
    return sum(out) / len(out)


def calib(pub: dict, c: dict) -> tuple[float, float]:
    """兩段讀數的平均值（空載、放砝碼）。"""
    log = pub["log"]
    return tuple(sum(log[a:a + SEG]) / SEG for a in c["win"])


def weight_of(pub: dict, c: dict, sig: list[int]) -> float:
    """一個零件過秤的重量（克）。"""
    z, f = calib(pub, c)
    return (filter_at(sig, c["med"], c["avg"], SIG - 1) - z) / (f - z) * pub["cal"] if f != z else 0.0


def scale_of(pub: dict, c: dict) -> float:
    """每像素多少毫米；第 1 關已給定，沒標定返回 0。"""
    return pub["scale"] if pub["level"] == 1 else pub["bar"] / (c["ln"][1] - c["ln"][0]) if c["plate"] else 0.0


def judge(pub: dict, c: dict, i: int, sig: list[int] | None = None) -> dict:
    """機器對一個零件的判定：{dia, notch, w, why}；why 為空＝良品。"""
    m = measure(pub["dev"], i, c["light"], c["dark"], c["thr"]) if c["light"] else None
    s = scale_of(pub, c)
    if not m or not s:
        return {"dia": None, "notch": None, "w": None, "why": ["没找到零件"]}
    d = m[0] * s
    w = weight_of(pub, c, sig) if sig else None
    why = (["直径"] if abs(d - pub["nom"]) > pub["tol"] else []) + (["缺口"] if m[1] > c["notch"] else []) + (["偏轻"] if w is not None and w < pub["min"] else [])
    return {"dia": d, "notch": m[1], "w": w, "why": why}


def _truth(pub: dict, i: int, w: float | None = None) -> dict:
    """真實情況（卡尺、精密天平）；bad＝不良原因。"""
    x = meta()["dev"][pub["dev"]][i]
    d = round(x["d"] * pub["nom"] / meta()["d0"], 2)
    bad = (["直径"] if abs(round(d - pub["nom"], 2)) > pub["tol"] else []) + (["缺口"] if x["n"] > meta()["notch"] else []) + (["偏轻"] if w is not None and w < pub["min"] else [])
    return {"dia": d, "notch": round(x["n"]), "w": w, "bad": bad}


def _pulse(r: random.Random, sh: dict, w: float) -> list[int]:
    """一個重 w 克的零件上秤後的讀數：落秤晃動、皮帶震動、雜訊和個別跳點。"""
    ph, up = r.uniform(0, 2 * math.pi), r.choice([1, -1])       # 同一次過秤的跳點方向相同，單靠平均抵消不掉
    hit = {r.randrange(SIG - 10, SIG - 1), r.randrange(SIG - 30, SIG - 12), r.randrange(5, 30)}
    out = []
    for n in range(SIG):
        v = 0.0 if n < 6 else w * (1 - math.exp(-(n - 6) / 3) * math.cos((n - 6) * .9))
        v += sh["amp"] * math.sin(2 * math.pi * n / sh["per"] + ph) + r.gauss(0, sh["sig"]) + (up * sh["jump"] if n in hit else 0)
        out.append(round(sh["zero"] + sh["gain"] * v))
    return out


def _log(r: random.Random, sh: dict, cal: float) -> tuple[list[int], list[int]]:
    """校準記錄：開機漂移 → 空載穩定 → 放砝碼晃動 → 穩定 → 有人碰到秤台。返回 (讀數, 兩段穩定區的起止)。"""
    a, b, e = r.randrange(50, 66), r.randrange(160, 176), r.randrange(338, 352)
    ph, set_ = r.uniform(0, 6.28), b + r.randrange(55, 70)
    sgn = r.choice([1, -1])
    out = []
    for n in range(LOG):
        v = cal if n >= b else 0.0
        if n < a:
            v += sgn * cal * .35 * (1 - n / a)
        if b <= n < set_:
            v += cal * .5 * (.45 + .55 * math.cos((n - b) * .21)) * (1 - (n - b) / (set_ - b))      # 手還壓著秤台，讀數偏高又在晃
        if n >= e:
            v += cal * .3 * min(1, (n - e) / 15)
        v += sh["amp"] * math.sin(2 * math.pi * n / sh["per"] + ph) + r.gauss(0, sh["sig"])
        out.append(round(sh["zero"] + sh["gain"] * v))
    return out, [a, b, set_, e]


def _see(dev: str, idx: list[int]) -> dict[tuple, list[int]]:
    """這些零件下，哪些 (光線, 亮暗, 缺口上限) 有哪些門檻能全部量準並分清缺口。"""
    lib, out = meta()["dev"][dev], {}
    for li in KEYS:
        for dk in (0, 1):
            for t in range(THR[0], THR[1] + 1, THR[2]):
                m = [(lib[i], measure(dev, i, li, dk, t)) for i in idx]
                if any(y is None or (x["n"] == 0 and abs(y[0] - x["d"]) > DIA - .2) for x, y in m):
                    continue
                for q in range(NOTCH[0], NOTCH[1] + 1, NOTCH[2]):
                    if all((y[1] > q) == (x["n"] > meta()["notch"]) for x, y in m):
                        out.setdefault((li, dk, q), []).append(t)
    return out


def _pick(rng: random.Random, lib: list[dict], mix: dict, skip: list[int] = ()) -> list[int]:
    return [i for k, n in mix.items() for i in rng.sample([i for i, x in enumerate(lib) if x["k"] == k and i not in skip], n)]


def build(rng: random.Random, level: int) -> tuple[dict, dict]:
    """一局：返回 (公開內容, 參考答案)。"""
    dev = rng.choice(list(DEVICES))
    d, lib = DEVICES[dev], meta()["dev"][dev]
    nom, w0 = rng.choice(d["nom"]), d["w"]
    s = nom / meta()["d0"]
    pub = {"level": level, "dev": dev, "name": d["name"], "belt": d["belt"], "nom": nom, "tol": round(nom * .025, 2), "min": round(w0 * .95, 1), "cut": meta()["notch"], "w0": w0,
           "size": [meta()["w"], meta()["h"]], "edit": ["see"] if level == 1 else ["scale", "ruler", "see", "run"], "lights": [list(x) for x in LIGHTS], "thr": list(THR), "notches": list(NOTCH), "err": round(DIA * s, 2)}
    start = {"light": "", "dark": 0, "thr": 4 * rng.choice([3, 60]), "notch": rng.choice([5, 40])}
    for _ in range(300):
        smp = _pick(rng, lib, MIX[1] if level == 1 else SAMPLE)
        use = _see(dev, smp)
        if use and not any(k[2] in (5, 40) for k in use):      # 開局的缺口上限（5 或 40）一定不合適
            break
    else:
        raise RuntimeError("gauge：沒有找到可行的試樣")
    rng.shuffle(smp)
    key = max(use, key=lambda k: (len(use[k]), -abs(k[2] - meta()["notch"])))
    see = {"light": key[0], "dark": key[1], "thr": use[key][len(use[key]) // 2], "notch": key[2]}
    pub["samples"] = [{"i": i, "dia": _truth(pub, i)["dia"], "cut": _truth(pub, i)["notch"]} for i in smp]
    spec = [f"直径 {nom} 毫米，允许差 {pub['tol']:g} 毫米", f"边缘缺口不能深过半径的 {pub['cut']}%"]
    if level == 1:
        pub.update({"scale": s, "spec": spec + [f"相机量出的直径和卡尺相差不超过 {pub['err']:g} 毫米（有缺口的不比直径）", "12 个试样的缺口要全部判对"], "init": start})
        return pub, see

    sh = {"zero": rng.randrange(7800, 8700), "gain": rng.uniform(520, 760) / w0, "per": rng.choice([10, 12, 15]), "amp": w0 * rng.uniform(.18, .22), "sig": w0 * .012, "jump": w0 * 1.3}
    log, zone = _log(rng, sh, d["cal"])
    tests = [{"w": w, "sig": _pulse(rng, sh, w)} for w in (round(w0 * .8, 1), w0, round(w0 * 1.2, 1))]
    pub.update({"log": log, "cal": d["cal"], "tests": tests, "werr": round(w0 * WERR, 2), "bar": next(b for b in (60, 50, 40, 30, 25, 20, 15) if 64 <= b / s <= 88), "meds": list(MEDS), "avg": list(AVG), "hand": HAND})
    px = pub["bar"] / s
    plates = []
    for k, name in PLATES:
        q = px * {"flat": 1, "high": 1.11, "tilt": .91}[k]
        x0 = rng.uniform(3, 93 - q)
        plates.append({"k": k, "text": name, "x": [round(x0, 2), round(x0 + q, 2)]})
    rng.shuffle(plates)
    flat = next(i for i, x in enumerate(plates) if x["k"] == "flat")
    pub["plates"] = [{"id": f"p{i}", "text": x["text"], "x": x["x"], "tilt": x["k"] == "tilt"} for i, x in enumerate(plates)]
    ln = [round(v * 2) / 2 for v in plates[flat]["x"]]
    win = [5 * round((a + b - SEG) / 10) for a, b in ((zone[0], zone[1]), (zone[2], zone[3]))]
    base = {"win": win, "plate": f"p{flat}", "ln": ln, **see}
    ok = [(m, n) for m in MEDS[1:] for n in range(sh["per"], AVG[1] + 1, sh["per"]) if max(abs(weight_of(pub, {**base, "med": m, "avg": n}, x["sig"]) - x["w"]) for x in tests) <= pub["werr"]]
    if not ok or any(abs(judge(pub, base, x["i"])["dia"] - x["dia"]) > pub["err"] for x in pub["samples"] if not x["cut"]):      # 標準條只能對到半像素，參考解也要留夠餘地
        return build(rng, level)
    flt = min(ok, key=lambda x: (x[0] != 3, abs(x[1] - 30)))
    base.update({"med": flt[0], "avg": flt[1]})
    for _ in range(300):
        idx = _pick(rng, lib, MIX[level], smp)
        rng.shuffle(idx)
        size = [judge(pub, base, i) for i in idx]          # 先看直徑和缺口，合用才算重量
        if any(m["dia"] is None for m in size) or not any(_truth(pub, i)["bad"] and not m["why"] for i, m in zip(idx, size)):
            continue
        light = set(rng.sample([i for i in idx if lib[i]["k"] == 0], 2))
        ws = [round(w0 * (rng.uniform(.84, .9) if i in light else rng.uniform(.985, 1.03)), 2) for i in idx]
        batch = [{"i": i, "sig": _pulse(rng, sh, w)} for i, w in zip(idx, ws)]
        real = [_truth(pub, i, w) for i, w in zip(idx, ws)]
        mach = [judge(pub, base, x["i"], x["sig"]) for x in batch]
        near = sorted((n for n in range(len(idx)) if not set(mach[n]["why"]) - {"直径"}), key=lambda n: abs(abs(mach[n]["dia"] - nom) - pub["tol"]))[:HAND]
        left = [n for n in range(len(idx)) if bool(mach[n]["why"]) != bool(real[n]["bad"])]
        if left and not set(left) - set(near) and any(real[n]["bad"] for n in left):      # 不複核一定會漏掉不良，複核貼近界限的就夠
            break
    else:
        return build(rng, level)
    keep = KEEP[:]
    rng.shuffle(keep)
    pub.update({"batch": batch, "keep": [{"id": f"k{i}", "text": x[1]} for i, x in enumerate(keep)],
                "spec": spec + [f"重量不低于 {pub['min']:g} 克", f"不良品一个也不能漏，良品最多误判 1 个，这一批共 {len(batch)} 个", f"人工最多用卡尺复核 {HAND} 个", f"试称误差不超过 {pub['werr']:g} 克", f"相机量出的直径和卡尺相差不超过 {pub['err']:g} 毫米（有缺口的不比直径）"],
                "init": {"win": [0, 180], "med": 1, "avg": 1, "plate": "", "ln": [30.0, 66.0], **start, "hand": {}, "keep": ""}})
    t = {**base, "hand": {str(n): "ng" if real[n]["bad"] else "ok" for n in near}, "keep": f"k{[x[0] for x in keep].index('std')}", "ws": ws, "per": sh["per"], "zone": zone, "counts": [sh["zero"], sh["gain"]]}
    return pub, t


def ref(pub: dict, t: dict) -> dict:
    """參考解（測試、走查和講評用）。"""
    return {k: t[k] for k in pub["init"]}


def ref_acts(t: dict) -> list[dict]:
    """參考解要先量的零件（測試和走查用）。"""
    return [{"part": int(n)} for n in t.get("hand", {})]


def read(pub: dict, t: dict, n: object) -> dict:
    """人工複核一個零件：卡尺、天平和肉眼看到的缺口。n 不合法返回空字典。"""
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(pub.get("batch", [])):
        return {}
    x = _truth(pub, pub["batch"][n]["i"], t["ws"][n])
    return {"part": n, "dia": x["dia"], "w": x["w"], "cut": x["notch"]}


def measured(pub: dict, acts: list) -> list[int]:
    """量過的零件（去重，最多 HAND 個）。"""
    out = []
    for a in acts:
        n = a.get("part") if isinstance(a, dict) else None
        if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < len(pub.get("batch", [])) and n not in out:
            out.append(n)
    return out[:HAND]


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。"""
    whole = lambda v, lo, hi, st=1: isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi and (v - lo) % st == 0  # noqa: E731
    if ans.get("light") not in ("", *KEYS) or not isinstance(ans.get("light"), str) or not whole(ans.get("dark"), 0, 1) or not whole(ans.get("thr"), *THR) or not whole(ans.get("notch"), *NOTCH):
        return None
    c = {k: ans[k] for k in ("light", "dark", "thr", "notch")}
    if pub["level"] == 1:
        return c
    win, ln, hand = ans.get("win"), ans.get("ln"), ans.get("hand")
    if not (isinstance(win, list) and len(win) == 2 and all(whole(v, 0, LOG - SEG, 5) for v in win)) or ans.get("med") not in MEDS or not whole(ans.get("med"), 1, 7) or not whole(ans.get("avg"), *AVG):
        return None
    if not (isinstance(ln, list) and len(ln) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= pub["size"][0] and v * 2 == int(v * 2) for v in ln) and ln[1] - ln[0] >= 5):
        return None
    if not (isinstance(hand, dict) and len(hand) <= HAND and all(k in {str(n) for n in range(len(pub["batch"]))} and v in ("ok", "ng") for k, v in hand.items())):
        return None
    if ans.get("plate") not in ["", *(x["id"] for x in pub["plates"])] or ans.get("keep") not in ["", *(x["id"] for x in pub["keep"])]:
        return None
    return {**c, "win": win, "med": ans["med"], "avg": ans["avg"], "plate": ans["plate"], "ln": ln, "hand": hand, "keep": ans["keep"]}


def final(pub: dict, c: dict, done: list[int]) -> list[tuple[dict, bool]]:
    """每個零件的機器判定和最終是否收下（量過的以人工改判為準）。"""
    out = []
    for n, x in enumerate(pub["batch"]):
        m = judge(pub, c, x["i"], x["sig"])
        h = c["hand"].get(str(n)) if n in done else None
        out.append((m, h == "ok" if h else not m["why"]))
    return out


def grade(pub: dict, t: dict, c: dict, acts: list) -> dict:
    """逐項判分；c 為 clean() 的結果。第 2 關（＝正式題）人工複核、開工點檢兩項最多一項不達標，其餘必須做到。"""
    lv, checks = pub["level"], []

    def add(name, ok, msg, hard=True):
        checks.append({"name": name, "ok": bool(ok), "msg": msg, **({"hard": True} if hard else {})})

    s0 = pub["nom"] / meta()["d0"]
    best = ref(pub, t)
    if lv > 1:
        z, f = calib(pub, c)
        w0, (zero, gain) = pub["w0"], t["counts"]
        e = [(zero + gain * v - z) / (f - z) * pub["cal"] - v if abs(f - z) > 1 else 99 for v in (0, w0)]
        bad = [n for n, a, (lo, hi) in (("空载", c["win"][0], t["zone"][:2]), ("放砝码", c["win"][1], t["zone"][2:])) if a < lo - 3 or a + SEG > hi + 3]
        ok = max(map(abs, e)) <= GAIN * w0
        add("砝码校准", ok, "两段都取在读数稳定的地方" if ok else "、".join(bad) + "那一段没有取在稳定的地方，把晃动或漂移也平均进去了" if bad else "两段取反了或取得太偏，换算出来的重量不准")
        er = [weight_of(pub, c, x["sig"]) - x["w"] for x in pub["tests"]]
        k = max(er, key=abs)
        ok = abs(k) <= pub["werr"]
        why = "" if ok else "。先把砝码校准做好" if not checks[0]["ok"] else "。没有挡掉个别跳点" if c["med"] == 1 else "。平均的点数太少，皮带震动没有抵消" if c["avg"] < t["per"] else "。平均的点数太多，把零件还没放稳的读数也算进去了" if c["avg"] + c["med"] > 48 else f"。震动每 {t['per']} 个读数来回一次，平均的点数取它的整数倍才抵消得干净"
        add("试称", ok, f"三次试称最大差 {abs(k):.2f} 克，要求 {pub['werr']:g} 克以内" + why)
        s = scale_of(pub, c)
        ok = s and abs(s / s0 - 1) <= SCALE
        add("相机标定", ok, "还没有选标准条的照片" if not s else f"每像素 {s:.3f} 毫米" + ("，和实际相符" if ok else f"，实际约 {s0:.3f} 毫米。" + ("标准条要和零件在同一高度、放平了拍" if c["plate"] != t["plate"] else "两条线要对准标准条的两端")))
    res = [(x, judge(pub, c, x["i"])) for x in pub["samples"]]
    lost = sum(m["dia"] is None for _, m in res)
    none = "还没有选光线" if not c["light"] else "相机还没有标定" if not scale_of(pub, c) else f"{len(res)} 个试样里有 {lost} 个找不到，零件和皮带没有分开"
    if lost:
        add("零件直径", False, none)
        add("缺口判定", False, none)
    else:
        e = max(abs(m["dia"] - x["dia"]) for x, m in res if not x["cut"])
        ok = e <= pub["err"] + 1e-9
        add("零件直径", ok, f"试样和卡尺最大差 {e:.2f} 毫米，要求 {pub['err']:g} 毫米以内" + ("" if ok else "。先把相机标定好" if lv > 1 and not checks[2]["ok"] else "。光线不合适，或者门槛偏了，边缘会多算或少算"))
        miss, fa = (sum((m["notch"] > c["notch"]) != b and (x["cut"] > pub["cut"]) == b for x, m in res) for b in (True, False))
        add("缺口判定", not miss and not fa, "试样的缺口全部判对" if not miss and not fa else f"漏掉 {miss} 个，误判 {fa} 个。" + ("上限太高，深缺口也放过了" if miss else "上限太低，或者边缘没有分干净，小毛边也算成缺口"))
    gauge = {"dev": pub["dev"], "light": t["light"], "wrong": []}
    rows = [["光线", lambda z: next((x[1] for x in LIGHTS if x[0] == z["light"]), "还没有选")], ["门槛", lambda z: f"比 {z['thr']} 暗的算零件" if z["dark"] else f"不低于 {z['thr']} 的算零件"], ["缺口上限", lambda z: f"{z['notch']}%"]]
    if lv > 1:
        done = measured(pub, acts)
        real = [_truth(pub, x["i"], w) for x, w in zip(pub["batch"], t["ws"])]
        fin = final(pub, c, done)
        for name, want, lim in (("漏掉的不良", True, 0), ("误判的良品", False, 1)):
            bad = [n for n, (r, (_, take)) in enumerate(zip(real, fin)) if bool(r["bad"]) == want and take == want]
            txt = "、".join(f"{n + 1} 号" for n in bad[:6])
            add(name, len(bad) <= lim, f"{sum(bool(r['bad']) == want for r in real)} 个{'不良品' if want else '良品'}里{'漏掉' if want else '误判'} {len(bad)} 个" + (f"（{txt}{'等' if len(bad) > 6 else ''}）" if bad else "") + f"，要求最多 {lim} 个")
            for n in bad:
                r, m = real[n], fin[n][0]
                why = f"实际{'、'.join(r['bad'])}不合格" if want else "实际合格"
                num = f"卡尺 {r['dia']:.2f} 毫米，机器量到 {m['dia']:.2f} 毫米" if m["dia"] is not None else "机器没有找到零件"
                gauge["wrong"].append({"i": pub["batch"][n]["i"], "n": n + 1, "kind": "漏掉" if want else "误判", "why": f"{why}。{num}；天平 {r['w']:.2f} 克" + (f"，秤上 {m['w']:.2f} 克" if m["w"] is not None else "") + (f"；缺口 {r['notch']}%" if r["notch"] else "")})
        bad = [n for n in done if str(n) in c["hand"] and (c["hand"][str(n)] == "ng") != bool(real[n]["bad"])]
        idle = [n for n in done if str(n) not in c["hand"]]
        add("人工复核", done and not bad and not idle, "一个也没有用卡尺复核，贴近界限的零件只靠机器不可靠" if not done else f"量了 {len(done)} 个，" + ("、".join(f"{n + 1} 号" for n in bad) + "的结论和卡尺、天平对不上" if bad else "有的量了却没有下结论" if idle else "结论都对"), False)
        add("开工点检", c["keep"] == t["keep"], {"std": "用标准件和砝码点检，偏了马上知道", "zero": "自动把平均值调回标准值，会把真的偏差盖住", "rate": "良品占多数时，漏掉不良品，总准确率照样很高", "late": "等到投诉，有问题的货早就发出去了", "": "还没有选"}[
            next((k for k, x in KEEP if any(y["id"] == c["keep"] and y["text"] == x for y in pub["keep"])), "")], False)
        rows = [["滤波", lambda z: f"中值 {z['med']} 个，平均 {z['avg']} 个"], ["每像素", lambda z: f"{v:.3f} 毫米" if (v := scale_of(pub, z)) else "没有标定"]] + rows + [["复核", lambda z: "、".join(f"{int(n) + 1} 号" for n in sorted(z["hand"], key=int)) or "没有复核"]]
        gauge["per"] = t["per"]
    gauge["rows"] = [[a, fn(c), fn(best)] for a, fn in rows]
    n = sum(x["ok"] for x in checks)
    return {"passed": n >= len(checks) - (lv < 3) and all(x["ok"] for x in checks if x.get("hard")), "score": round(100 * n / len(checks)), "checks": checks, "gauge": gauge}
