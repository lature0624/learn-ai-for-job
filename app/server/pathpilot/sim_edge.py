# 用途：M17-12b 端側 AI 部署模擬器（C1-2，2026-12-14）：把訓練好的小模型裝進單片機：
#       ① 讓攝像頭的畫面和訓練時一致（方向、顏色順序、數值範圍、裁切）；② 選裝得下、跑得動的模型和精度，選量化校準用的照片；
#       ③ 燒錄試跑，定報警門檻、連續幾幀才報警、來不及處理的幀怎麼辦。純函數，由 sim_tasks 調用，全部由程序判分。
#       識別分數不是編的：三個大小的網絡由 tools/exam_art/edge_build.py 真的訓練、量化、逐幀跑過，存成 assets/edge/{設備}.bin；體積、內存、計算量按網絡結構逐層算。
#       單片機的速度和剩餘空間是模擬值。前端 utils/simEdge.js 的 cost()／hits() 必須和這裡一致（tests/sim-edge.test.mjs 有比對）。
# 作答：{flip 0|1 轉 180 度, swap 0|1 紅藍對調, norm, fit, model, prec "f32"|"i8", calib 編號, thr 門檻 %, hold 連續幀數, queue 編號}。第 1 關只用 flip、swap、norm、fit、thr。
from __future__ import annotations

import json
import math
import random
import re
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "edge"
CLIPS, FRAMES, VARS = 48, 6, 3         # VARS：每台設備訓練了幾版網絡，合適的門檻各不相同
NORMS = [("255", "0 到 255", "不改，直接用原始像素"), ("01", "0 到 1", "像素 ÷ 255"), ("11", "−1 到 1", "像素 ÷ 127.5 − 1")]
FITS = [("stretch", "整幅压成正方形", "画面会变窄"), ("crop", "裁掉左右两边", "只留中间的正方形"), ("pad", "上下补黑边", "整幅都在，比例不变")]
MODELS = [("s", "小"), ("m", "中"), ("l", "大")]
CALIBS = [("good", "120 张训练照片，白天夜里各一半，按训练时的方法处理过"), ("night", "只用夜里的训练照片，按训练时的方法处理过"),
          ("raw", "120 张训练照片，直接用原始像素，没有处理"), ("blank", "8 张纯灰色的图，按训练时的方法处理过")]
QUEUES = [("latest", "只处理最新的一帧，来不及的丢掉"), ("queue", "每一帧都排队，一帧也不丢"), ("batch", "攒够 10 帧，再一起处理")]
PRE, SLOW = 8, 6                    # 每幀預處理毫秒數；沒有量化的小數運算慢幾倍
THR, HOLD = (5, 95, 5), (1, 5)
DEVICES = {
    "stove": {"name": "炉灶看火器", "on": "有明火", "off": "没有明火", "norm": "01", "fit": "crop", "hide": ["norm"], "odd": "锅边反光，有一帧看着像着火", "gone": "有一帧火苗被挡住",
              "job": "灶上有明火时提醒"},
    "door": {"name": "门口看护器", "on": "有人", "off": "没有人", "norm": "11", "fit": "pad", "hide": ["norm", "fit"], "odd": "玻璃反光里闪过一个人影，只有一帧", "gone": "有一帧人被挡住", "job": "门口有人时提醒"},
    "feeder": {"name": "宠物喂食器", "on": "有猫", "off": "没有猫", "norm": "11", "fit": "stretch", "hide": ["norm"], "odd": "玻璃反光里闪过一只猫，只有一帧", "gone": "有一帧猫被挡住", "job": "猫来了才出粮，狗来了不出"}}
# 單片機：剩餘 Flash、剩餘內存（KB）、每毫秒能算多少千次、攝像頭幾毫秒一幀。roomy＝大模型也裝得下、跑得動
CHIPS = {"flash": ([12, 14, 16], [6], [1.4, 1.5, 1.7], 50), "ram": ([28, 32], [3, 3.5], [1.4, 1.5, 1.7], 50), "slow": ([28, 32], [6], [1.4, 1.5, 1.7], 50), "roomy": ([28, 32], [5, 6], [4, 4.2, 4.5], 25)}
LIMS = [(1, 1), (1, 0), (0, 1), (2, 1)]        # 漏報、誤報各最多幾段
RESP = {1: 600, 2: 600, 3: 450}
WIDE = 12                           # 參考的連續幀數下，達標的門檻最多幾檔（共 19 檔）：太多就等於不用定門檻


@lru_cache
def meta() -> dict:
    return json.loads((ASSETS / "meta.json").read_text())


@lru_cache
def _table(dev: str) -> bytes:
    return (ASSETS / f"{dev}.bin").read_bytes()


def scores(dev: str, key: str) -> list[list[int]] | None:
    """一種設定下 48 段、每段 6 幀的分數（0～100）。key 七位數字：第幾版網絡、方向錯、顏色錯、數值範圍、裁切、模型、精度（0＝不量化，1～4＝校準數據）；不合法返回 None。"""
    if dev not in DEVICES or not re.fullmatch(r"[0-2][01][01][0-2][0-2][0-2][0-4]", key or "", re.ASCII):
        return None
    i = 0
    for d, n in zip(key, (VARS, 2, 2, 3, 3, 3, 5)):
        i = i * n + int(d)
    n = CLIPS * FRAMES
    b = _table(dev)[i * n:(i + 1) * n]
    return [list(b[k:k + FRAMES]) for k in range(0, n, FRAMES)]


def level_of(s: list[int], hold: int) -> int:
    """這段片子連續 hold 幀都達到的最高分：門檻不高於它就會報警。"""
    return max(min(s[i:i + hold]) for i in range(FRAMES - hold + 1))


def cost(pub: dict, model: str, prec: str) -> dict:
    """體積（KB）、內存（KB）、每幀毫秒數、實際多少毫秒處理一幀。"""
    z, c = pub["nets"][model], pub["chip"]
    b = 4 if prec == "f32" else 1
    ms = PRE + z["mac"] / 1000 / c["speed"] * (SLOW if prec == "f32" else 1)
    return {"flash": (z["w"] * b + z["b"] * 4) / 1024, "ram": z["peak"] * b / 1024, "ms": ms, "step": math.ceil(ms / c["gap"]) * c["gap"]}


def respond(k: dict, hold: int) -> float:
    """目標出現到報警最慢多少毫秒：等到連續 hold 次處理，再加最後一次計算。"""
    return hold * k["step"] + k["ms"]


def _usable(pub: dict, clips: list[dict], s: list, model: str, lim: tuple) -> dict[int, list[int]]:
    """某個模型（量化、校準正確、輸入一致）下，每個連續幀數有哪些門檻達標。"""
    k = cost(pub, model, "i8")
    if k["flash"] > pub["chip"]["flash"] or k["ram"] > pub["chip"]["ram"]:
        return {}
    out = {}
    for h in range(HOLD[0], HOLD[1] + 1):
        if respond(k, h) > pub["resp"]:
            continue
        v = [(c["on"], level_of(s[c["i"]], h)) for c in clips]
        ok = [t for t in range(THR[0], THR[1] + 1, THR[2]) if sum(on and x < t for on, x in v) <= lim[0] and sum(not on and x >= t for on, x in v) <= lim[1]]
        if ok:
            out[h] = ok
    return out


def _wrong(d: dict, n0: int, f0: int) -> list[tuple[int, int]]:
    """資料沒寫的項目選錯時的各種（數值範圍, 裁切）編號。"""
    return [(a, f0) for a in range(len(NORMS)) if "norm" in d["hide"] and a != n0] + [(n0, b) for b in range(len(FITS)) if "fit" in d["hide"] and b != f0]


def _loose(clips: list[dict], bad: list, lim: tuple) -> bool:
    """2026-12-20：選錯時只要有一個連續幀數和門檻能達標，這一局就不能用（少數密鑰下會抽到）。"""
    for s in bad:
        for h in range(HOLD[0], HOLD[1] + 1):
            v = [(c["on"], level_of(s[c["i"]], h)) for c in clips]
            if any(sum(on and x < t for on, x in v) <= lim[0] and sum(not on and x >= t for on, x in v) <= lim[1] for t in range(THR[0], THR[1] + 1, THR[2])):
                return True
    return False


def build(rng: random.Random, level: int) -> tuple[dict, dict]:
    """一局：返回 (公開內容, 參考答案)。"""
    dev = rng.choice(list(DEVICES))
    d = DEVICES[dev]
    info = meta()["dev"][dev]
    big = level > 1 and dev != "stove" and rng.random() < .5        # 這一局只有大模型夠準
    per = 6 if level == 1 else 8
    n0, f0 = [x[0] for x in NORMS].index(d["norm"]), [x[0] for x in FITS].index(d["fit"])
    for k in range(400):
        ver = rng.randrange(VARS)
        sc = [scores(dev, f"{ver}00{n0}{f0}{m}1") for m in range(3)]
        big = big and k < 300
        fl, ram, sp, gap = CHIPS["roomy" if big else rng.choice(["flash", "ram", "slow"])]
        pub = {"chip": {"flash": rng.choice(fl), "ram": rng.choice(ram), "speed": rng.choice(sp), "gap": gap}, "nets": meta()["size"], "resp": RESP[level]}
        lim = rng.choice(LIMS[:3] if big or level == 1 else LIMS)
        idx = [i for on in (1, 0) for ng in (0, 1) for i in rng.sample([i for i, x in enumerate(info) if x["on"] == on and x["night"] == ng], per)]
        clips = [{"i": i, "on": info[i]["on"], "night": info[i]["night"]} for i in idx]
        use = {m: _usable(pub, clips, sc[j], m, lim) for j, (m, _) in enumerate(MODELS)}
        best = "l" if big else "m"
        hold = 2 if level == 1 else max(use[best], key=lambda h: len(use[best][h]), default=0)      # noqa: B023
        ok = use[best].get(hold, [])
        if not 4 <= len(ok) <= WIDE or (big and (use["s"] or use["m"])):
            continue
        if level == 3 and _loose(clips, [scores(dev, f"{ver}00{a}{b}{[m for m, _ in MODELS].index(best)}1") for a, b in _wrong(d, n0, f0)], lim):
            continue
        break
    else:
        raise RuntimeError("edge：沒有找到可行的一局")
    rng.shuffle(clips)
    thr = ok[len(ok) // 2]
    start = next(x for x in rng.sample([10, 90], 2) + [5, 95] if x not in ok)       # 開局的門檻一定不合適
    mount, need = rng.choice([0, 1]), rng.choice([0, 1])
    if not mount and not need:      # 至少有一處裝法或接法和訓練時不同
        mount, need = rng.choice([(0, 1), (1, 0), (1, 1)])
    train = rng.choice(["RGB", "BGR"])
    cam = train[::-1] if need else train
    cal, qs = CALIBS[:], QUEUES[:]
    rng.shuffle(cal)
    rng.shuffle(qs)
    hide = d["hide"] if level == 3 else []
    name = lambda t, k: next(x[1] for x in t if x[0] == k)  # noqa: E731
    card = [["照片方向", "正着拍的"], ["颜色顺序", train], ["数值范围", "训练的人没有写" if "norm" in hide else name(NORMS, d["norm"])], ["画面裁切", "训练的人没有写" if "fit" in hide else name(FITS, d["fit"])], ["输入大小", "24 × 24 像素，彩色"]]
    c = pub["chip"]
    n = 2 * per
    pub.update({"level": level, "dev": dev, "ver": ver, "name": d["name"], "on": d["on"], "off": d["off"], "edit": ["in", "thr"] if level == 1 else ["in", "net", "thr", "run"],
                "card": card, "hide": hide, "cam": {"mount": mount, "order": cam, "text": [f"{'倒着装，画面是反的' if mount else '正着装'}", f"颜色顺序 {cam}", "像素 0 到 255", "96 × 72 像素，是长方形"]}, "train": train,
                "norms": [list(x) for x in NORMS], "fits": [list(x) for x in FITS], "models": [list(x) for x in MODELS], "calib": [{"id": f"c{i}", "p": [y[0] for y in CALIBS].index(x[0]) + 1, "text": x[1]} for i, x in enumerate(cal)],
                "queue": [{"id": x[0], "text": x[1]} for x in qs], "clips": clips, "lim": list(lim), "thr": list(THR), "holds": list(HOLD), "pre": PRE, "slow": SLOW,
                "spec": [f"{d['job']}，不联网，在单片机上自己识别", f"{n} 段{d['on']}的片子，最多漏报 {lim[0]} 段", f"{n} 段{d['off']}的片子，最多误报 {lim[1]} 段"] + ([] if level == 1 else [
                    f"从{d['on']}到发出提醒，最慢 {RESP[level]} 毫秒", f"模型不能超过剩余的 Flash {c['flash']} KB，运行时不能超过剩余的内存 {c['ram']:g} KB", "连续开几个月，反应不能越来越慢"])})
    pub["init"] = {"flip": 0, "swap": 0, "norm": "255", "fit": "", "thr": start} if level == 1 else {"flip": 0, "swap": 0, "norm": "255", "fit": "", "model": "", "prec": "f32", "calib": "", "thr": start, "hold": 1, "queue": ""}
    if level == 1:
        pub["fixed"] = {"model": "m", "prec": "i8", "calib": next(x["id"] for x in pub["calib"] if x["p"] == 1), "hold": 2, "queue": "latest"}
    t = {"flip": mount, "swap": need, "norm": d["norm"], "fit": d["fit"], "model": best, "prec": "i8", "calib": next(x["id"] for x in pub["calib"] if x["p"] == 1), "thr": thr, "hold": hold, "queue": "latest"}
    return pub, t


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；返回完整設置，格式不對返回 None。"""
    a = {**ans, **pub.get("fixed", {})}
    whole = lambda v, lo, hi: isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi  # noqa: E731
    if not all(whole(a.get(k), lo, hi) for k, lo, hi in (("flip", 0, 1), ("swap", 0, 1), ("thr", *THR[:2]), ("hold", *HOLD))) or a["thr"] % THR[2]:
        return None
    ids = {"norm": [x[0] for x in NORMS], "fit": [x[0] for x in FITS] + [""], "model": [x[0] for x in MODELS] + [""], "prec": ["f32", "i8"], "calib": [x["id"] for x in pub["calib"]] + [""], "queue": [x[0] for x in QUEUES] + [""]}
    if not all(isinstance(a.get(k), str) and a[k] in v for k, v in ids.items()):
        return None
    return {k: a[k] for k in ("flip", "swap", "norm", "fit", "model", "prec", "calib", "thr", "hold", "queue")}


def ref(pub: dict, t: dict) -> dict:
    """參考解（測試、走查和講評用）。"""
    return {k: t[k] for k in pub["init"]}


def key_of(pub: dict, c: dict) -> str:
    """設定 → 分數表編號；還沒選齊返回空串。"""
    p = 0 if c["prec"] == "f32" else next((x["p"] for x in pub["calib"] if x["id"] == c["calib"]), -1)
    if not c["fit"] or not c["model"] or p < 0:
        return ""
    ix = lambda t, k: [x[0] for x in t].index(k)  # noqa: E731
    return f"{pub['ver']}{int(c['flip'] != pub['cam']['mount'])}{int(bool(c['swap']) != (pub['cam']['order'] != pub['train']))}{ix(NORMS, c['norm'])}{ix(FITS, c['fit'])}{ix(MODELS, c['model'])}{p}"


def alarms(pub: dict, c: dict) -> list[bool] | None:
    """每段片子有沒有報警；裝不下、內存不夠或沒選齊返回 None。"""
    key = key_of(pub, c)
    if not key:
        return None
    k = cost(pub, c["model"], c["prec"])
    if k["flash"] > pub["chip"]["flash"] or k["ram"] > pub["chip"]["ram"]:
        return None
    s = scores(pub["dev"], key)
    return [level_of(s[x["i"]], c["hold"]) >= c["thr"] for x in pub["clips"]]


def count(pub: dict, al: list[bool], night: int | None = None) -> tuple[int, int]:
    """漏報、誤報段數；night 給 0／1 時只數白天／夜裡。"""
    z = [(x["on"], a) for x, a in zip(pub["clips"], al) if night is None or x["night"] == night]
    return sum(1 for on, a in z if on and not a), sum(1 for on, a in z if not on and a)


def grade(pub: dict, t: dict, c: dict) -> dict:
    """逐項判分；c 為 clean() 的結果。第 2 關（＝正式題）校準照片、反應時間、來不及的幀三項最多一項不達標，其餘必須做到。"""
    lv, d, chip = pub["level"], DEVICES[pub["dev"]], pub["chip"]
    checks = []

    def add(name, ok, msg, hard=True):
        checks.append({"name": name, "ok": bool(ok), "msg": msg, **({"hard": True} if hard else {})})

    nm = lambda tb, k: next((x[1] for x in tb if x[0] == k), "还没有选")  # noqa: E731
    mount, need = pub["cam"]["mount"], pub["cam"]["order"] != pub["train"]
    add("画面方向", c["flip"] == mount, ("摄像头倒着装，转 180 度后和训练照片一致" if mount else "摄像头正着装，不用转") if c["flip"] == mount else "摄像头倒着装，画面要转 180 度，模型没有见过倒着的照片" if mount else "摄像头本来就是正的，转了反而倒过来")
    add("颜色顺序", bool(c["swap"]) == need, f"摄像头给 {pub['cam']['order']}，训练用 {pub['train']}，" + (("红蓝对调后一致" if need else "本来就一致") if bool(c["swap"]) == need else "红和蓝会颠倒，" + ("要对调" if need else "不该对调")))
    ok = c["norm"] == t["norm"]
    add("数值范围", ok, f"训练时是 {nm(NORMS, t['norm'])}" + ("，一致" if ok else f"，你给的是 {nm(NORMS, c['norm'])}，模型收到的数值和训练时对不上"))
    ok = c["fit"] == t["fit"]
    add("画面裁切", ok, f"训练时是“{nm(FITS, t['fit'])}”" + ("，一致" if ok else f"，你选的是“{nm(FITS, c['fit'])}”，东西的形状或位置会变" if c["fit"] else "，还没有选"))
    k = cost(pub, c["model"], c["prec"]) if c["model"] else None
    none = "还没有选模型"
    if lv > 1:
        ok = k and k["flash"] <= chip["flash"]
        add("装得下", ok, none if not k else f"模型 {k['flash']:.1f} KB，剩余 Flash {chip['flash']} KB" + ("" if ok else "，装不下"))
        ok = k and k["ram"] <= chip["ram"]
        add("内存够用", ok, none if not k else f"运行时要 {k['ram']:.1f} KB，剩余 {chip['ram']:g} KB" + ("" if ok else "，一启动就会报内存不足" + ("。改成 8 位整数，内存只要四分之一" if c["prec"] == "f32" else "")))
        p = CALIBS[next((x["p"] for x in pub["calib"] if x["id"] == c["calib"]), 0) - 1][0] if c["calib"] else ""
        add("校准照片", c["prec"] == "i8" and p == "good", "没有量化，用不上校准照片" if c["prec"] == "f32" else {"": "还没有选", "good": "白天夜里都有，处理方法也和训练时一样，量出来的范围才准", "night": "只量了夜里的范围，白天的画面更亮，超出的部分会被截掉",
            "raw": "没有处理的像素比训练时大很多，量出来的范围太宽，细节全丢了", "blank": "纯灰图里什么都没有，量出来的范围太窄，真实画面会被截掉"}[p], False)
    al = alarms(pub, c)
    for name, i, word in (("漏报", 0, d["on"]), ("误报", 1, d["off"])):
        n = sum(1 for x in pub["clips"] if x["on"] == 1 - i)
        if al is None:
            add(name, False, "设备没有跑起来，测不了")
            continue
        v = count(pub, al)[i]
        parts = "，".join(f"{w} {count(pub, al, g)[i]} 段" for g, w in ((0, "白天"), (1, "夜里")))
        ok = v <= pub["lim"][i]
        why = "" if ok else "。先把前面不对的设定改好" if any(not x["ok"] for x in checks) else ("。门槛太高，或者要求连续的帧数太多" if i == 0 else "。门槛太低，或者只看一帧就报警") + ("；也可能是模型太小" if lv > 1 else "")
        add(name, ok, f"{n} 段{word}的片子里{name} {v} 段（{parts}），要求最多 {pub['lim'][i]} 段" + why)
    if lv > 1:
        r = respond(k, c["hold"]) if k else 0
        add("反应时间", k and r <= pub["resp"], none if not k else f"每帧要算 {k['ms']:.0f} 毫秒，连续 {c['hold']} 帧才报警，最慢 {r:.0f} 毫秒，要求 {pub['resp']} 毫秒以内", False)
        q = c["queue"]
        fast = bool(k) and k["ms"] <= chip["gap"]
        msg = {"": "还没有选", "latest": "永远看最新的画面，反应不会越来越慢", "batch": "要先等 10 帧，还要 10 倍的内存存画面",
               "queue": "这个模型算得比摄像头快，排队不会积压" if fast else none if not k else f"摄像头 {chip['gap']} 毫秒来一帧，模型要算 {k['ms']:.0f} 毫秒，开机 1 分钟就落后 {60 * (1 - chip['gap'] / k['ms']):.0f} 秒"}[q]
        add("来不及的帧", q == "latest" or (q == "queue" and fast), msg, False)
    n = sum(x["ok"] for x in checks)
    best = {**c, **ref(pub, t)}
    bl = alarms(pub, best)
    info = meta()["dev"][pub["dev"]]
    wrong = []
    for x, a in zip(pub["clips"], al or []):
        if bool(x["on"]) != a:
            odd = info[x["i"]]["odd"] >= 0
            wrong.append({"i": x["i"], "night": x["night"], "kind": "漏报" if x["on"] else "误报", "why": (d["gone"] if x["on"] else d["odd"]) if odd else ""})
    sides = [["画面", lambda z: "转 180 度" if z["flip"] else "不转"], ["颜色", lambda z: "红蓝对调" if z["swap"] else "不变"], ["数值范围", lambda z: nm(NORMS, z["norm"])], ["裁切", lambda z: nm(FITS, z["fit"])]]
    if lv > 1:
        sides += [["模型", lambda z: f"{nm(MODELS, z['model'])}，{'8 位整数' if z['prec'] == 'i8' else '32 位小数'}" if z["model"] else "还没有选"], ["连续几帧", lambda z: f"{z['hold']} 帧"]]
    sides += [["门槛", lambda z: f"{z['thr']}%"]]
    sides += [["漏报 / 误报", lambda z: "没有跑起来" if (y := alarms(pub, z)) is None else "{} 段 / {} 段".format(*count(pub, y))]]
    edge = {"dev": pub["dev"], "mount": mount, "rows": [[a, f(c), f(best)] for a, f in sides], "wrong": wrong, "ran": al is not None, "best": list(count(pub, bl))}
    return {"passed": n >= len(checks) - (lv < 3) and all(x["ok"] for x in checks if x.get("hard")), "score": round(100 * n / len(checks)), "checks": checks, "edge": edge}
