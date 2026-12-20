# 用途：M17-12b 電機調參模擬器（C1-4，2026-12-14）：一個帶編碼器的機械臂關節。先算編碼器計數、點動確認方向、定輸出上限，
#       再調 P、I、D 讓手臂快、準、穩地走到三個角度，最後設軟限位、斷線停機和急停。純函數，由 sim_tasks 調用。
#       判分：run() 按作答的設置把空載和帶載各跑一遍（2.5 ms 步進，5 ms 控制週期），按真實角度量過沖、到位時間、誤差、輸出抖動。
#       前端 utils/simMotor.js 的 run() 必須和這裡逐步一致（tests/sim-motor.test.mjs 有比對），改一邊要同時改另一邊。
# 作答：{count 每圈計數, dir 1|-1, lim 輸出上限 %, kp, ki, kd, soft 軟限位編號, wd 斷線多少毫秒停機（0＝不設）, stop 急停做法編號}。第 1 關只用 kp、ki、kd。
from __future__ import annotations

import math
import random

DT = 1 / 400          # 物理步長（秒）；每 2 步控制一次
TC = 2 * DT
TAU = .012            # 電流跟上指令的滯後
HOLD = 800            # 每個角度停留的步數（2 秒）
TAIL = 500            # 高手關最後多跑 1.25 秒，看被推之後能不能回來
ILIM, IZONE = 70, 10  # 積分限幅（%）；離目標 10° 以內才積分
PUSH = (2 * HOLD + 680, 40)      # 高手關：第 3 個角度停穩後推一下（開始步、持續步數）
BAND = 1.0
LIMS = [20, 40, 60, 80, 100]
RANGE = {"kp": [0, 40, .5], "ki": [0, 200, 5], "kd": [0, 2, .02]}
GAINS = [.5, 1.2, 3, 5]        # 驅動增益：每台不同，合格範圍隨之平移，所以沒有一組參數能通用；參考參數＝best ÷ 增益
WD = [0, 1, 2, 5, 40]            # 斷線停機：指令週期的倍數；5 倍合格
STOPS = [("brake", "先合上抱闸，同时切断电机电源"), ("cut", "直接切断电机电源，其他不管"), ("hold", "程序把目标改成当前角度，电机继续通电"), ("reverse", "让电机全力反转来刹车，停住后继续通电")]
# 要求：過沖（度）、到位時間（秒）、停穩誤差（度）、輸出抖動（%）
NEED = {1: (7, 1.4, 1.0, 40), 2: (7, 1.2, .5, 25), 3: (6.5, 1.2, .5, 25)}
BACK = .8             # 高手關：被推之後多久要回到 ±1°
# A 滿輸出角加速度、D 阻尼、fc 摩擦、g 重力（空載、帶載）、j 慣量倍數、push 推力、best 參考參數（輸出上限 60%、驅動增益 1 時）
PLANTS = [
    {"name": "桌面机械臂的大臂", "load": "夹着 0.5 公斤的零件", "A": 2900, "D": 7, "fc": 70, "g": [370, 660], "j": [1, 1.3], "push": 2600, "best": [14, 80, .8]},
    {"name": "分拣机的摆臂", "load": "托着一个包裹", "A": 3600, "D": 8, "fc": 100, "g": [500, 950], "j": [1, 1.35], "push": 3200, "best": [14, 80, .8]},
    {"name": "巡检机器人的相机臂", "load": "装上长焦镜头", "A": 2700, "D": 7, "fc": 65, "g": [340, 610], "j": [1, 1.3], "push": 2500, "best": [14, 80, .8]},
    {"name": "装配线的送料臂", "load": "送料盒装满", "A": 3000, "D": 7.2, "fc": 85, "g": [420, 780], "j": [1, 1.3], "push": 2800, "best": [14, 80, .8]}]
TARGETS = [[60, 20, 95], [45, 100, 15], [30, 75, 10], [70, 25, 90], [50, 95, 35], [25, 80, 40]]
LINES, RATIOS = [11, 13, 16], [50, 60, 64]


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關編碼器、方向、上限已配好，只調空載；第 3 關多一級同步帶、要抗推、不給讀數。"""
    p = rng.choice(PLANTS)
    tg = rng.choice(TARGETS)
    lines, ratio, belt = rng.choice(LINES), rng.choice(RATIOS), 2 if level == 3 else 1
    count, wire = lines * 4 * ratio * belt, rng.choice([1, -1])
    stall = rng.choice([4.0, 5.0, 6.0])
    amp = round(stall * rng.choice([.64, .68, .72]), 1)
    lo, hi = rng.choice([-30, -25, -20]), rng.choice([120, 125, 130])
    per = rng.choice([20, 40, 50])
    gain = rng.choice(GAINS)
    need = NEED[level]
    pub = {"level": level, "edit": ["pid"] if level == 1 else ["enc", "pid", "safe"], "name": p["name"], "load": p["load"], "targets": tg, "stops": [lo, hi],
           "phys": {**{k: p[k] for k in ("A", "D", "fc", "g", "j", "push")}, "cpr": count, "wire": wire, "gain": gain}, "need": list(need), "back": BACK if level == 3 else None, "range": RANGE,
           "loads": 1 if level == 1 else 2}
    t = {"best": [round(round(b / gain / RANGE[k][2]) * RANGE[k][2], 2) for k, b in zip(RANGE, p["best"])], "count": count, "dir": wire, "lim": 60}
    spec = [f"依次走到 {tg[0]}°、{tg[1]}°、{tg[2]}°，每个角度停 2 秒", f"冲过头不超过 {need[0]}°", f"{need[1]} 秒内进入目标 ±1°，之后不再出来", f"停稳后误差不超过 {need[2]}°",
            f"停稳后电机输出的抖动不超过 {need[3]}%"]
    if level == 1:
        pub["fixed"] = {"count": count, "dir": wire, "lim": 60}
        pub["init"] = {"kp": 1, "ki": 0, "kd": 0}
        pub["spec"] = spec
        return pub, t
    pub["enc"] = {"lines": lines, "ratio": ratio, "belt": belt}
    pub["amp"] = {"stall": stall, "max": amp}
    m = rng.choice([5, 6, 8])
    top = max(tg)
    soft = [("ok", lo + m, hi - m), ("none", lo, hi), ("near", lo + 2, hi - 2), ("short", lo + m, top - 10)]
    rng.shuffle(soft)
    stops = STOPS[:]
    rng.shuffle(stops)
    pub["lims"] = LIMS
    pub["soft"] = [{"id": f"s{i}", "lo": a, "hi": b} for i, (_, a, b) in enumerate(soft)]
    pub["wd"] = [x * per for x in WD]
    pub["stop"] = [{"id": f"e{i}", "text": x[1], "act": x[0]} for i, x in enumerate(stops)]
    pub["init"] = {"count": 0, "dir": 0, "lim": 100, "kp": 1, "ki": 0, "kd": 0, "soft": "", "wd": -1, "stop": ""}
    pub["spec"] = [*spec, f"空载和{p['load']}都要达标"] + ([f"停稳后被人推一下，{BACK} 秒内回到 ±1°"] if level == 3 else []) + [
        f"电机电流任何时候都不能超过 {amp} A", f"挡块在 {lo}° 和 {hi}°，程序限制的角度离挡块至少 5°，三个角度都要走得到",
        f"上位机每 {per} 毫秒发一条指令。偶尔连丢 2 条不能停机，但断线后 {per * 8 / 1000:g} 秒内必须停", "按下急停后电机不能再有动力，手臂也不能掉下来"]
    t.update(soft=next(f"s{i}" for i, x in enumerate(soft) if x[0] == "ok"), wd=5 * per, stop=next(f"e{i}" for i, x in enumerate(stops) if x[0] == "brake"), per=per)
    return pub, t


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；返回完整設置，格式不對返回 None。"""
    def num(v, lo, hi):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi

    if not all(num(ans.get(k), *RANGE[k][:2]) for k in RANGE):
        return None
    out = {k: round(round(ans[k] / RANGE[k][2]) * RANGE[k][2], 2) for k in RANGE}
    if pub["level"] == 1:
        return {**out, **pub["fixed"]}
    ids = lambda k: [x["id"] for x in pub[k]] + [""]  # noqa: E731
    if not num(ans.get("count"), 0, 999999) or ans["count"] != int(ans["count"]) or ans.get("dir") not in (-1, 0, 1) or isinstance(ans["dir"], bool):
        return None
    if ans.get("lim") not in pub["lims"] or ans.get("wd") not in [*pub["wd"], -1] or isinstance(ans["wd"], bool) or ans.get("soft") not in ids("soft") or ans.get("stop") not in ids("stop"):
        return None
    return {**out, "count": int(ans["count"]), **{k: ans[k] for k in ("dir", "lim", "soft", "wd", "stop")}}


def ref(pub: dict, t: dict) -> dict:
    """參考解（測試、走查和講評用）。"""
    kp, ki, kd = t["best"]
    out = {"kp": kp, "ki": ki, "kd": kd}
    return out if pub["level"] == 1 else {**out, **{k: t[k] for k in ("count", "dir", "lim", "soft", "wd", "stop")}}


def span(pub: dict, c: dict) -> tuple[float, float]:
    """軟限位：目標角度會被夾在這個範圍裡；沒設＝挡块之間。"""
    s = next((x for x in pub.get("soft", []) if x["id"] == c.get("soft")), None)
    return (s["lo"], s["hi"]) if s else tuple(pub["stops"])


def run(pub: dict, c: dict, load: int) -> dict:
    """跑一遍三個角度。返回 th 每步真實角度、u 每次控制的輸出（%）、hit 撞到擋塊的步（沒撞為 -1）。"""
    p, (lo, hi), (slo, shi) = pub["phys"], pub["stops"], span(pub, c)
    acc, damp, g, j, cpr = p["A"], p["D"], p["g"][load], p["j"][load], p["cpr"]
    f, kp, ki, kd = p["fc"] / j, c["kp"] * p["gain"], c["ki"] * p["gain"], c["kd"] * p["gain"]
    th = w = ua = integ = last = df = u = 0.0
    ths, us, hit = [], [], -1
    n = 3 * HOLD + (TAIL if pub["back"] else 0)
    for k in range(n):
        if hit < 0:
            if k % 2 == 0:
                # 程序讀到的角度：編碼器原始計數 × 接線方向 × 設定方向 ÷ 設定的每圈計數
                m = math.floor(th / 360 * cpr + .5) * p["wire"] * c["dir"] / c["count"] * 360
                e = min(shi, max(slo, pub["targets"][min(2, k // HOLD)])) - m
                if abs(e) < IZONE:
                    integ = max(-ILIM, min(ILIM, integ + ki * e * TC))
                df += .4 * ((m - last) / TC - df)
                last = m
                u = max(-c["lim"], min(c["lim"], kp * e + integ - kd * df))
            ua += (u - ua) * DT / TAU
            a = (acc * ua / 100 - g * math.cos(th * math.pi / 180)) / j
            if pub["back"] and PUSH[0] <= k < PUSH[0] + PUSH[1]:
                a -= p["push"] / j
            if abs(w) < 2 and abs(a) < f:
                w = 0.0
            else:
                w += (a - damp * w - (f if w > 0 or (w == 0 and a > 0) else -f)) * DT
            th += w * DT
            if th <= lo or th >= hi:      # 撞到擋塊：保護跳閘，後面不再動
                th, hit, u = min(hi, max(lo, th)), k, 0.0
        if k % 2 == 0:
            us.append(u)
        ths.append(th)
    return {"th": ths, "u": us, "hit": hit}


def measure(pub: dict, r: dict) -> dict:
    """量一次運行的結果（取三個角度裡最差的）：over 過沖、settle 到位時間（沒穩住為 None）、err 停穩誤差、jit 輸出抖動、back 被推後恢復時間。"""
    out = {"over": 0.0, "settle": 0.0, "err": 0.0, "jit": 0.0, "back": None}
    prev = 0
    for i, g in enumerate(pub["targets"]):
        end = PUSH[0] if pub["back"] and i == 2 else (i + 1) * HOLD
        s, d = r["th"][i * HOLD:end], 1 if g > prev else -1
        out["over"] = max(out["over"], max((x - g) * d for x in s))
        bad = max((k for k, x in enumerate(s) if abs(x - g) > BAND), default=-1) + 1
        out["settle"] = None if out["settle"] is None or bad > len(s) - 80 else max(out["settle"], bad * DT)
        out["err"] = max(out["err"], abs(sum(s[-160:]) / 160 - g))
        q = r["u"][end // 2 - 80:end // 2]
        out["jit"] = max(out["jit"], max(q) - min(q))
        prev = g
    if pub["back"]:
        s = r["th"][PUSH[0]:]
        bad = max((k for k, x in enumerate(s) if abs(x - pub["targets"][2]) > BAND), default=-1) + 1
        out["back"] = None if bad > len(s) - 40 else bad * DT
    return out


def grade(pub: dict, t: dict, c: dict) -> dict:
    """逐項判分；c 為 clean() 的結果。第 2 關（＝正式題）到位時間、軟限位、斷線停機最多一項不達標，其餘必須做到。"""
    lv, need = pub["level"], pub["need"]
    names = ["空载", "带载"][:pub["loads"]]
    ready = c["count"] > 0 and c["dir"] != 0
    runs = [run(pub, c, i) for i in range(pub["loads"])] if ready else []
    ms = [measure(pub, r) for r in runs]
    enc = c["count"] == t["count"] and c["dir"] == t["dir"]
    crash = any(r["hit"] >= 0 for r in runs)
    checks = []

    def add(name, ok, msg, hard=False):
        checks.append({"name": name, "ok": bool(ok), "msg": msg, **({"hard": True} if hard else {})})

    if lv > 1:
        e = pub["enc"]
        how = f"{e['lines']} 线 × 4 倍频 × 减速比 {e['ratio']}" + (f" × 同步带 {e['belt']}" if e["belt"] > 1 else "") + f" ＝ {t['count']}"
        add("每圈计数", c["count"] == t["count"], how if c["count"] == t["count"] else f"应为 {how}，你填了 {c['count']}。填错后程序读到的角度和真实角度对不上", True)
        add("编码器方向", c["dir"] == t["dir"], "方向和电机一致" if c["dir"] == t["dir"] else "还没有选方向" if not c["dir"] else "方向反了：手臂往上抬，程序却以为在往下，会越推越猛，直到撞上挡块", True)
        a = pub["amp"]
        amp = a["stall"] * c["lim"] / 100
        add("电流不超限", amp <= a["max"], f"最大电流 {a['stall']:g} A × {c['lim']}% ＝ {amp:.1f} A，" + (f"没有超过 {a['max']} A" if amp <= a["max"] else f"超过了 {a['max']} A，堵转时会烧驱动"), True)

    def perf(name, key, lim, unit, fix, hard=False):
        vals = [m[key] for m in ms]
        ok = bool(ms) and not crash and all(v is not None and v <= lim + 1e-9 for v in vals)
        if not ms:
            msg = "编码器还没设好，手臂跑不起来"
        elif crash:
            msg = "手臂失控，撞到了挡块。" + ("先减小 P" if enc else "先改好编码器的计数和方向")
        else:
            msg = "，".join(f"{n} " + ("一直没有稳住" if v is None else f"{max(0, v):.2f}{unit}" if key in ("settle", "err", "back") else f"{max(0, v):.1f}{unit}") for n, v in zip(names, vals)) + f"，要求 ≤ {lim:g}{unit}"
            msg += "" if ok else "。" + (fix if enc else "先改好编码器的计数和方向")
        add(name, ok, msg, hard)

    perf("停得准", "err", need[2], "°", "重力一直往下拉，只靠 P 会差一点，要加 I 补上", True)
    perf("不冲过头", "over", need[0], "°", "加大 D，或者减小 P", True)
    perf("到位时间", "settle", need[1], " 秒", "太慢就加大 P 和 I，来回摆就加大 D")
    perf("输出不抖", "jit", need[3], "%", "P 或 D 太大时，编码器的一格跳动也会被放大成抖动", True)
    if lv == 3:
        perf("被推后回得来", "back", pub["back"], " 秒", "P 和 I 太小，顶不住外力")
    if lv > 1:
        a, b = span(pub, c)
        lo, hi = pub["stops"]
        miss = [x for x in pub["targets"] if not a <= x <= b]
        far = a - lo >= 5 and hi - b >= 5
        add("软限位", c["soft"] and far and not miss, "还没有选" if not c["soft"] else f"走不到 {miss[0]}°" if miss else f"离挡块只有 {a - lo}°，停不住时会撞上" if not far else f"{a}° 到 {b}°，离挡块够远，三个角度都走得到")
        ok = c["wd"] == t["wd"]
        add("断线停机", ok, "还没有选" if c["wd"] < 0 else "没有设断线停机，断线后手臂会一直动" if c["wd"] == 0 else f"{c['wd']} 毫秒没收到指令就停，" + (
            "丢 2 条不会误停，断线也停得及时" if ok else f"偶尔丢 2 条就会误停（指令每 {t['per']} 毫秒一条）" if c["wd"] < t["wd"] else "断线后要等太久才停"))
        act = next((x["act"] for x in pub["stop"] if x["id"] == c["stop"]), "")
        add("急停", act == "brake", {"": "还没有选", "brake": "抱闸撑住手臂，电机没有动力", "cut": "电机没了力气，手臂会自己掉下来", "hold": "电机还通着电，程序出错时照样会动",
                                    "reverse": "电机还通着电，而且猛地反转会把手臂甩出去"}[act], True)
    n = sum(x["ok"] for x in checks)
    r = [run(pub, {**c, **ref(pub, t)}, i) for i in range(pub["loads"])]
    thin = lambda x: [round(v, 1) for v in x["th"][::20]]  # noqa: E731
    motor = {"targets": pub["targets"], "stops": pub["stops"], "hold": HOLD * DT, "step": 20 * DT, "best": {k: ref(pub, t)[k] for k in RANGE}, "mine": {k: c[k] for k in RANGE},
             "push": PUSH[0] * DT if pub["back"] else None, "runs": [{"name": names[i] if i == 0 else pub["load"], "ref": thin(r[i]), "you": thin(runs[i]) if ready else []} for i in range(pub["loads"])]}
    return {"passed": n >= len(checks) - (lv < 3) and all(x["ok"] for x in checks if x.get("hard")), "score": round(100 * n / len(checks)), "checks": checks, "motor": motor}
