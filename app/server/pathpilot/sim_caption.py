# 用途：M17-12b 字幕對時與混音模擬器（B0-2 字幕、包裝、調色、音效，2026-12-14）：給一條豎屏帶貨短片收尾：
#       ① 把自動生成的字幕對準聲音、改掉識別錯的字；② 把字幕放到不擋產品、不被平台界面蓋住的位置；③ 拉平人聲、說話時壓低音樂、做到平台響度。由 sim_tasks 調用，全部由程序判分。
#       聲音是逐句合成的口播，由服務端按題拼接（間隔、每句音量隨機），每句從哪到哪是已知的，不用人工標註；音頻地址是加密編號，頁面數據裡不帶答案。
#       響度按 BS.1770（K 計權、400 毫秒塊、雙門限）計算；前端 utils/simCaption.js 用同一公式對聲音本身計算，讀數和判分一致。峰值按「人聲峰值＋音樂峰值」估算，偏保守。
#       時間單位＝格，1 格 50 毫秒。畫面坐標：寬＝100，高＝FH；字幕 y＝中心高度的百分比，size＝字高占畫面寬的百分比。
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import random
import re
from array import array
from functools import lru_cache
from pathlib import Path

from .caption_text import SCRIPTS
from .config import get_settings

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "caption"
FS, TICK = 16000, 800               # 取樣率；一格的取樣點數
ORDER = list(SCRIPTS)
FH = 1600 / 9
PROD = {"mug": ("prod_mug", .10, .91, (24, 34)), "lamp": ("prod_lamp", .03, .94, (24, 30)), "shoe": ("prod_shoe", .14, .84, (26, 40))}    # 圖、產品在圖裡的上下邊、圖的擺放高度範圍
UI = {"top": 14, "bottom": 80, "side_x": 85, "side_y": 45}      # 平台界面：頂部、底部標題區、右側按鈕列（% ）
SIZE_MIN = 5.0
TOL = {1: 4, 2: 4, 3: 3}            # 字幕開始時間的允許誤差（格）
END = (-2, 12)                      # 字幕結束相對這句說完的範圍（格）
SPREAD, SPEECH, GAP, LOUD, PEAK = 3.0, (15.0, 30.0), (6.0, 12.0), (-17.0, -15.0), -1.0
RANGE = {"clip": (-12, 12), "music": (-40, 0), "duck": (0, 24), "master": (-12, 18)}
PAD = 2                             # 說話前後各 2 格也壓低音樂


@lru_cache(maxsize=1)
def index() -> dict:
    """聲音索引：voice 每句、music 每段的逐格 K 計權能量 e 和峰值 p。"""
    return json.loads((ASSETS / "index.json").read_text())


def db(x: float) -> float:
    return 10 ** (x / 20)


def loud(e: float) -> float:
    """平均能量 → LUFS。"""
    return -.691 + 10 * math.log10(max(e, 1e-12))


def integrated(e: list[float]) -> float:
    """整段響度：400 毫秒塊、每 100 毫秒一塊，先去掉低於 -70 的，再去掉比平均低 10 以上的。"""
    bl = [sum(e[i:i + 8]) / 8 for i in range(0, len(e) - 7, 2)]
    for gate in (lambda b: -70, lambda b: loud(sum(b) / len(b)) - 10):
        if not bl:
            return -70.0
        g = gate(bl)
        bl = [x for x in bl if loud(x) > g]
    return loud(sum(bl) / len(bl)) if bl else -70.0


# ---------------- 聲音 ----------------

def _key(label: bytes, msg: bytes, n: int) -> bytes:
    k = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(k, b"caption-" + label + msg, hashlib.sha256).digest()[:n]


def encode(t: dict, nonce: bytes) -> str:
    """拼接參數 → 不可讀、長度固定的編號；nonce（6 字節）按題派生。"""
    n = len(t["at"])
    raw = bytes([ORDER.index(t["script"]), t["voice"], n, t["total"] // 2] + [v for s, _ in t["at"] for v in divmod(s, 256)] + [o + 32 for o in t["off"]]).ljust(23, b"\0")
    body = nonce + bytes(a ^ b for a, b in zip(raw, _key(b"enc", nonce, 23)))
    return base64.urlsafe_b64encode(body + _key(b"mac", body, 7)).decode()


def audio(key: str) -> bytes | None:
    """按加密編號返回口播 WAV；無效返回 None。"""
    if not re.fullmatch(r"[\w-]{48}", key or "", re.ASCII):
        return None
    b = base64.urlsafe_b64decode(key)
    body = b[:-7]
    if not hmac.compare_digest(_key(b"mac", body, 7), b[-7:]):
        return None
    return _wav(bytes(x ^ y for x, y in zip(body[6:], _key(b"enc", body[:6], 23))))


@lru_cache(maxsize=8)
def _wav(r: bytes) -> bytes:
    n = r[2]
    out = array("h", bytes(r[3] * 2 * TICK * 2))
    for i in range(n):
        p = array("h", (ASSETS / f"{ORDER[r[0]]}_{r[1]}_{i}.pcm").read_bytes())
        g, s = db(r[4 + 2 * n + i] - 32), (r[4 + 2 * i] * 256 + r[5 + 2 * i]) * TICK
        out[s:s + len(p)] = array("h", [max(-32768, min(32767, round(v * g))) for v in p])
    b = out.tobytes()
    le = lambda v, k: v.to_bytes(k, "little")  # noqa: E731
    return b"RIFF" + le(36 + len(b), 4) + b"WAVEfmt " + le(16, 4) + le(1, 2) + le(1, 2) + le(FS, 4) + le(FS * 2, 4) + le(2, 2) + le(16, 2) + b"data" + le(len(b), 4) + b


def levels(t: dict, a: dict) -> dict:
    """混音讀數：rows 每句人聲、voice 人聲平均、speech／gap 說話時和空檔的音樂、total 整體響度、peak 峰值（dB）。"""
    iv, im = index()["voice"], index()["music"][t["script"]]
    gm, ms, n = db(a["music"]), db(a["master"]), t["total"]
    e, p, low = [0.0] * n, [0.0] * n, [False] * n
    rows = []
    for i, (s, end) in enumerate(t["at"]):
        g, v = db(t["off"][i] + a["clip"][i]), iv[f"{t['script']}_{t['voice']}_{i}"]
        for k in range(end - s):
            e[s + k], p[s + k] = v["e"][k] * g * g, v["p"][k] * g
        for k in range(max(0, s - PAD), min(n, end + PAD)):
            low[k] = True
        rows.append(loud(sum(e[s:end]) / (end - s)))
    sp = [x for s, end in t["at"] for x in e[s:end]]
    for k in range(n):
        g, j = gm * (db(-a["duck"]) if low[k] else 1), k % len(im["e"])
        e[k], p[k] = (e[k] + im["e"][j] * g * g) * ms * ms, (p[k] + im["p"][j] * g) * ms
    m = loud(sum(im["e"]) / len(im["e"])) + a["music"]
    add = a["master"]
    return {"rows": [r + add for r in rows], "voice": loud(sum(sp) / len(sp)) + add, "speech": m - a["duck"] + add, "gap": m + add, "total": integrated(e), "peak": 20 * math.log10(max(max(p), 1e-6))}


# ---------------- 出題 ----------------

def _draft(rng: random.Random, t: dict, level: int) -> list[dict]:
    """自動字幕的草稿：第 1 關三句各自偏移，第 2 關整體偏移再加兩句更歪，第 3 關句句不同。"""
    n, total = len(t["at"]), t["total"]
    far = lambda a, b: rng.choice([-1, 1]) * rng.randint(a, b)  # noqa: E731
    if level == 2:
        sh = [far(8, 14)] * n
        for i in rng.sample(range(n), 2):
            sh[i] += (1 if sh[i] > 0 else -1) * rng.randint(5, 9)
    else:
        sh = [far(7, 15) for _ in range(n)]
        if level == 1:
            sh[rng.randrange(n)] = 0
    out = []
    for i, (s, e) in enumerate(t["at"]):
        a = max(0, s + sh[i])
        b = min(total, max(a + 10, e + sh[i] + rng.choice([-9, -6, 0, 3, 16])))
        out.append({"s": a, "e": b, "pick": t["right"][i] if i not in t["typo"] else t["typo"][i]})
    return out


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 答案）。第 1 關只對時；第 2、3 關加改錯字、字幕位置和混音，第 3 關沒有波形和分項讀數。"""
    n = 4 if level == 1 else 6
    script, voice = rng.choice(ORDER), rng.randrange(2)
    d, iv = SCRIPTS[script], index()["voice"]
    at, s = [], rng.randint(14, 24)     # 開頭至少留 0.7 秒，字幕往前偏也有餘地
    for i in range(n):
        e = s + len(iv[f"{script}_{voice}_{i}"]["e"])
        at.append((s, e))
        s = e + rng.randint(9, 20)
    total = at[-1][1] + rng.randint(14, 22)
    total += total % 2
    opts = [rng.sample(list(x), 3) for x in d["lines"][:n]]
    right = [o.index(x[0]) for o, x in zip(opts, d["lines"])]
    typo = {} if level == 1 else {i: rng.choice([k for k in range(3) if k != right[i]]) for i in rng.sample(range(n), level)}
    off = [0] * n
    if level > 1:
        off = [rng.choice([-1, 0, 0, 1]) for _ in range(n)]
        bad = rng.sample(range(n), level - 1)
        off[bad[0]] = -rng.randint(8, 10)
        if level == 3:
            off[bad[1]] = rng.randint(5, 7)
    pic, p0, p1, (lo, hi) = PROD[script]
    oy = rng.randint(lo, hi)
    t = {"level": level, "script": script, "voice": voice, "at": at, "total": total, "off": off, "right": right, "typo": typo, "prod": [oy + 100 * p0, oy + 100 * p1]}
    good = mix_ref(t)
    chars = max(len(x[0]) for x in d["lines"][:n])
    size = _size(chars)
    init = {"cues": _draft(rng, t, level), "y": 92.0, "size": 3.5, "clip": [0] * n, "music": rng.choice([-3, -1, 0]), "duck": 0, "master": rng.choice([-10, -8, 10, 12])}
    if level == 1:
        init.update(good, y=_place(t, size), size=size)
    tol = TOL[level] / 20
    spec = [f"每句字幕和声音同时出现，误差不超过 {tol:g} 秒", "这句话说完再消失：最多提前 0.1 秒，最多多留 0.6 秒", "同一时间只有一句字幕，前后不重叠"]
    if level > 1:
        spec += ["语音识别写错的字全部改对，拿不准就回听", f"字幕不挡产品，也不被平台的标题、按钮挡住；字号不小于画面宽的 {SIZE_MIN:g}%",
                 f"各句人声的响度相差不超过 {SPREAD:g}", f"说话时音乐比人声低 {SPEECH[0]:g}～{SPEECH[1]:g}；没人说话时音乐回来，比人声低 {GAP[0]:g}～{GAP[1]:g}",
                 f"整体响度在 {LOUD[0]:g} 到 {LOUD[1]:g} LUFS 之间，峰值不超过 {PEAK:g} dB",
                 "字幕消失时间、字号、空档音乐这三项，最多一项不达标；其余必须做到" if level == 2 else "上面每一项都必须达标"]
    pub = {"level": level, "name": d["name"], "src": f"/api/sim/caption/{encode(t, rng.randbytes(6))}.wav", "music": f"/static/sim/caption/{script}.wav", "pic": pic, "oy": oy, "prod": [round(v, 1) for v in t["prod"]], "ui": UI,
           "fh": round(FH, 3), "total": total, "opts": opts, "edit": ["time"] if level == 1 else ["time", "text", "place", "mix"], "wave": level < 3, "parts": level == 2, "range": {k: list(v) for k, v in RANGE.items()}, "init": init, "spec": spec}
    if level == 3:
        pub["strict"] = True
    return pub, t


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。本關不能改的項目用預設值。"""
    num = lambda v, a, b: isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b  # noqa: E731
    whole = lambda v, a, b: isinstance(v, int) and num(v, a, b)  # noqa: E731
    n, N = len(pub["opts"]), pub["total"]
    cues, clip = ans.get("cues"), ans.get("clip")
    if not (isinstance(cues, list) and len(cues) == n and all(isinstance(c, dict) and whole(c.get("s"), 0, N) and whole(c.get("e"), 0, N) and c["s"] < c["e"] and whole(c.get("pick"), 0, 2) for c in cues)):
        return None
    if not (isinstance(clip, list) and len(clip) == n and all(whole(v, *RANGE["clip"]) for v in clip) and all(whole(ans.get(k), *RANGE[k]) for k in ("music", "duck", "master"))):
        return None
    if not (num(ans.get("y"), 0, 100) and num(ans.get("size"), 2, 12)):
        return None
    a = {"cues": [{k: c[k] for k in ("s", "e", "pick")} for c in cues], "clip": list(clip), **{k: ans[k] for k in ("y", "size", "music", "duck", "master")}}
    if pub["level"] == 1:
        a.update({k: v for k, v in pub["init"].items() if k != "cues"})
        for c, i in zip(a["cues"], pub["init"]["cues"]):
            c["pick"] = i["pick"]
    return a


def place_check(t: dict, chars: int, y: float, size: float) -> list[str]:
    """字幕位置的問題：擋產品、被平台界面蓋住、超出畫面。"""
    w, h, c = chars * size, size * 1.35, y / 100 * FH
    top, bot, out = c - h / 2, c + h / 2, []
    if top < UI["top"] / 100 * FH - .01:
        out.append("被顶部的账号栏挡住")
    if bot > UI["bottom"] / 100 * FH + .01:
        out.append("被底部的标题区挡住")
    if 50 + w / 2 > UI["side_x"] and bot > UI["side_y"] / 100 * FH and top < UI["bottom"] / 100 * FH:
        out.append("最长的一句会碰到右侧按钮")
    elif w > 92:
        out.append("最长的一句放不进画面")
    if top < t["prod"][1] and bot > t["prod"][0]:
        out.append("挡住了产品")
    return out


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    lv, tol, cues = pub["level"], TOL[pub["level"]], a["cues"]
    words = SCRIPTS[t["script"]]["lines"]
    sec = lambda v: f"{v / 20:.2f}"  # noqa: E731
    late = [(i, c["s"] - s) for i, (c, (s, _)) in enumerate(zip(cues, t["at"])) if abs(c["s"] - s) > tol]
    tail = [(i, c["e"] - e) for i, (c, (_, e)) in enumerate(zip(cues, t["at"])) if not END[0] <= c["e"] - e <= END[1]]
    over = [i for i in range(1, len(cues)) if cues[i]["s"] < cues[i - 1]["e"]]
    say = lambda xs, a1, b1: "；".join(f"第 {i + 1} 句{b1 if d > 0 else a1} {sec(abs(d))} 秒" for i, d in xs)  # noqa: E731
    checks = [{"name": "字幕出现对准声音", "ok": not late, "hard": True, "msg": say(late, "早了", "晚了") or "每句都对准了"},
              {"name": "字幕消失时间", "ok": not tail, "hard": lv == 1, "msg": say(tail, "还没说完就消失，早了", "说完后多留了") or "说完再消失，没有拖太久"},
              {"name": "字幕不重叠", "ok": not over, "hard": True, "msg": "重叠：" + "、".join(f"第 {i} 句和第 {i + 1} 句" for i in over) if over else "前后没有重叠"}]
    if lv > 1:
        typo = [i for i, c in enumerate(cues) if c["pick"] != t["right"][i]]
        chars = max(len(x[0]) for x in words[:len(cues)])
        bad = place_check(t, chars, a["y"], a["size"])
        m = levels(t, a)
        mid = sorted(m["rows"])[len(cues) // 2]
        gap = max(m["rows"]) - min(m["rows"])
        far = max(range(len(cues)), key=lambda i: abs(m["rows"][i] - mid))
        d1, d2 = m["voice"] - m["speech"], m["voice"] - m["gap"]
        rd = lambda v: round(v + 1e-9, 1)  # noqa: E731
        checks += [
            {"name": "错字改对", "ok": not typo, "hard": True, "msg": "；".join(f"第 {i + 1} 句应为「{words[i][0]}」" for i in typo) or "文字和口播一致"},
            {"name": "字幕位置安全", "ok": not bad, "hard": True, "msg": "；".join(bad) or "不挡产品，也没有被界面挡住"},
            {"name": "字号看得清", "ok": a["size"] >= SIZE_MIN, "msg": f"字号 {a['size']:g}%，要求不小于 {SIZE_MIN:g}%"},
            {"name": "人声平稳", "ok": rd(gap) <= SPREAD, "hard": True, "msg": f"各句最多相差 {gap:.1f}" + ("" if rd(gap) <= SPREAD else f"；第 {far + 1} 句明显{'偏小' if m['rows'][far] < mid else '偏大'}")},
            {"name": "说话时音乐让开", "ok": SPEECH[0] <= rd(d1) <= SPEECH[1], "hard": True, "msg": f"说话时音乐比人声低 {d1:.1f}，要求 {SPEECH[0]:g}～{SPEECH[1]:g}"},
            {"name": "空档音乐回来", "ok": GAP[0] <= rd(d2) <= GAP[1], "msg": f"没人说话时音乐比人声低 {d2:.1f}，要求 {GAP[0]:g}～{GAP[1]:g}"},
            {"name": "整体响度", "ok": LOUD[0] <= rd(m["total"]) <= LOUD[1], "hard": True, "msg": f"{m['total']:.1f} LUFS，要求 {LOUD[0]:g} 到 {LOUD[1]:g}"},
            {"name": "峰值不爆音", "ok": rd(m["peak"]) <= PEAK, "hard": True, "msg": f"峰值约 {m['peak']:.1f} dB，要求不超过 {PEAK:g}"}]
    k = sum(c["ok"] for c in checks)
    passed = k >= len(checks) - (lv == 2) and all(c["ok"] for c in checks if c.get("hard"))
    view = {**{x: pub[x] for x in ("level", "src", "music", "total", "opts", "pic", "oy", "ui", "fh")}, "at": [list(x) for x in t["at"]], "mine": a, "good": ref(pub, t)}
    return {"passed": passed, "score": round(100 * k / len(checks)), "checks": checks, "caption": view}


# ---------------- 參考答案 ----------------

def _size(chars: int) -> float:
    """最長一句不碰右側按鈕的最大字號（半檔）。"""
    return min(6.5, math.floor(2 * (UI["side_x"] - 50.5) * 2 / chars) / 2)


def _place(t: dict, size: float) -> float:
    """產品下方、底部標題區上方的中間。"""
    return round((t["prod"][1] + UI["bottom"] / 100 * FH) / 2 / FH * 200) / 2


def mix_ref(t: dict) -> dict:
    """參考混音：每句補回偏差，空檔音樂低 9，說話時再壓 10，總音量調到 -16。"""
    a = {"clip": [-v for v in t["off"]], "music": -9, "duck": 10, "master": 0}
    a["master"] = round(-16 - levels(t, a)["total"])
    return a


def ref(pub: dict, t: dict) -> dict:
    """參考做法；測試、講評和走查用。"""
    size = _size(max(len(x[0]) for x in SCRIPTS[t["script"]]["lines"][:len(t["at"])]))
    return {"cues": [{"s": s, "e": e + 3, "pick": r} for (s, e), r in zip(t["at"], t["right"])], "y": _place(t, size), "size": size, **mix_ref(t)}
