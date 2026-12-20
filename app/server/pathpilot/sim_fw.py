# 用途：M17-12b 固件調試模擬器（C0-3，2026-12-13）：一塊帶按鍵和燈的控制板，按接線配引腳、看示波器定消抖、按需求填狀態轉移表、算 PWM 比較值和 ADC 門限。純函數，由 sim_tasks 調用。
#       作答：{"pull": none|up|down, "act": 按下時讀到的電平 0／1, "deb": 消抖毫秒, "long": 長按毫秒, "table": [狀態][事件] → 狀態, "cmp": [弱光, 強光], "adc": 門限}。
#       判分：引腳、消抖、長按由 1 ms 步進的程序真跑一遍隱藏按鍵（events()），再逐格核對轉移表和算數值。前端 utils/simFw.js 用同一套消抖算法供試運行。
from __future__ import annotations

import random

PULLS = ("none", "up", "down")
DEBS = [0, 5, 10, 20, 30, 50, 100, 200]
LONGS = [300, 500, 800, 1000, 1500, 2000]
# (抖動時電平最長保持的毫秒, 最短一次按壓的毫秒)：DEBS 裡恰好 1 個合格（大於前者、不大於後者）
BOUNCE = [(7, 15), (12, 28), (16, 28), (24, 45), (33, 70)]
FLOAT = 130   # 引腳懸空時電平亂跳的間隔（毫秒）
STATES = ("关灯", "弱光", "强光")
EVENTS = {"short": "短按", "long": "长按", "idle": "长时间没人按"}
# 短按、長按規則：(說明, 短按 → 目標, 長按 → 目標)，下標為當前狀態
RULES = [("短按依次切换：关灯 → 弱光 → 强光 → 关灯", "长按：不管什么状态，都关灯", (1, 2, 0), (0, 0, 0)),
         ("短按依次切换：关灯 → 强光 → 弱光 → 关灯", "长按：关着时直接开强光，亮着时关灯", (2, 0, 1), (2, 0, 0)),
         ("短按只管开关：关着时开弱光，亮着时关灯", "长按：弱光和强光互换，关着时没反应", (1, 0, 0), (0, 2, 1)),
         ("短按：弱光和强光互换，关着时没反应", "长按管开关：关着时开弱光，亮着时关灯", (0, 2, 1), (1, 0, 0))]
IDLES = [("强光变弱光，弱光关灯", (0, 0, 1)), ("亮着就直接关灯", (0, 0, 0)), ("强光变弱光，弱光保持不变", (0, 1, 1))]
IDLE_SEC = 5
VREF = 3.3


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 判分參數）。第 1 關只有開關燈；第 3 關加低電量保護和無人操作，沒有串口日誌。"""
    wire, (bounce, hold) = rng.choice(["gnd", "vcc"]), rng.choice(BOUNCE)
    t: dict = {"wire": wire, "bounce": bounce, "hold": hold}
    spec = ["没人按时不能误触发", "按一次只算一次，最短的那种按压也要认得出"]
    pub = {"wire": wire, "bounce": bounce if level == 1 else None, "hold": hold if level == 1 else None, "debs": DEBS, "longs": LONGS, "log": level < 3,
           # 示波器抓到的一次最短按壓：[是否接通, 毫秒]
           "cap": [[0, 12], [1, 3], [0, 2], [1, bounce], [0, bounce], [1, hold], [0, bounce], [1, bounce], [0, 14]]}
    if level == 1:
        t["table"] = [[1], [0]]
        pub.update(states=["关灯", "亮灯"], events=["short"], led=None, bat=None)
        spec.append("短按：关着就开灯，亮着就关灯")
    else:
        s, lg, a, b = rng.choice(RULES)
        t["long"] = rng.choice(LONGS[2:])
        t["table"] = [[a[i], b[i]] for i in range(3)]
        top, lo = rng.choice([500, 1000, 2000]), rng.choice([0, 1])
        duty = [rng.choice([10, 15, 20, 30]), rng.choice([70, 80, 90])]
        t["cmp"] = [top * (100 - d if lo else d) // 100 for d in duty]
        t["top"] = top
        spec += [s, lg, f"按住满 {t['long'] / 1000:g} 秒算长按", f"弱光亮度 {duty[0]}%，强光亮度 {duty[1]}%"]
        pub.update(states=list(STATES), events=["short", "long"], led={"top": top, "low": bool(lo)}, bat=None)
    if level == 3:
        name, c = rng.choice(IDLES)
        for i in range(3):
            t["table"][i].append(c[i])
        bits, (r1, r2) = rng.choice([10, 12]), rng.choice([(100, 100), (200, 100), (100, 200)])
        cut = rng.choice([3.0, 3.1, 3.2, 3.4])
        t["adc_max"] = 2 ** bits - 1
        t["adc"] = round(cut * r2 / (r1 + r2) / VREF * t["adc_max"])
        spec += [f"{IDLE_SEC} 秒没人按：{name}", f"电池低于 {cut:g} V 时强制关灯"]
        pub.update(events=["short", "long", "idle"], idle=IDLE_SEC, bat={"bits": bits, "max": t["adc_max"], "r1": r1, "r2": r2, "vref": VREF}, strict=True)
    pub["spec"] = spec
    pub["tips"] = ["按键没按下时，引脚什么都没接，电平会乱跳。要用内部电阻把它固定在和按下时相反的电平",
                   "消抖时间要比抖动时电平保持的最长时间长，又不能比最短的一次按压长"]
    return pub, t


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；返回補齊字段的配置，格式不對返回 None。"""
    def num(v, top):
        return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= top

    tb, n, m = ans.get("table"), len(pub["states"]), len(pub["events"])
    if ans.get("pull") not in PULLS or not num(ans.get("act"), 1) or ans.get("deb") not in DEBS or isinstance(ans["deb"], bool):
        return None
    if not isinstance(tb, list) or len(tb) != n or not all(isinstance(r, list) and len(r) == m and all(num(x, n - 1) for x in r) for r in tb):
        return None
    out = {"pull": ans["pull"], "act": ans["act"], "deb": ans["deb"], "table": tb, "long": None}
    if pub["led"]:
        c = ans.get("cmp")
        if not num(ans.get("long"), 10000) or ans["long"] not in LONGS or not isinstance(c, list) or len(c) != 2 or not all(num(x, 99999) for x in c):
            return None
        out.update(long=ans["long"], cmp=c)
    if pub["bat"]:
        if not num(ans.get("adc"), 99999):
            return None
        out["adc"] = ans["adc"]
    return out


def press(hold: int, b: int, gap: int = 400) -> list[tuple[int, int]]:
    """一次帶抖動的按壓：[(是否接通, 毫秒)]，前後各留 gap 毫秒空閒。"""
    return [(0, gap), (1, b), (0, b), (1, hold), (0, b), (1, b), (0, gap)]


def events(segs: list[tuple[int, int]], c: dict, wire: str) -> list[str]:
    """按配置逐毫秒跑一遍按鍵程序，返回識別到的事件。"""
    out: list[str] = []
    stable, n, held, fired, t = False, 0, 0, False, 0
    for on, ms in segs:
        for _ in range(ms):
            v = (0 if wire == "gnd" else 1) if on else {"up": 1, "down": 0}.get(c["pull"], (t // FLOAT) % 2)
            t += 1
            p = v == c["act"]
            n = n + 1 if p != stable else 0
            if n and n >= c["deb"]:
                stable, n = p, 0
                if p:
                    held, fired = 0, False
                elif not fired:
                    out.append("short")
            elif stable:
                held += 1
            if stable and not fired and c["long"] and held >= c["long"]:
                fired = True
                out.append("long")
    return out


def ref(t: dict) -> dict:
    """參考解（測試和走查用）。"""
    up = t["wire"] == "gnd"
    return {"pull": "up" if up else "down", "act": 0 if up else 1, "deb": next(d for d in DEBS if t["bounce"] < d <= t["hold"]),
            "long": t.get("long", LONGS[0]), "table": t["table"], "cmp": t.get("cmp", [0, 0]), "adc": t.get("adc", 0)}


def grade(pub: dict, t: dict, c: dict) -> dict:
    """逐項判分；c 為 clean() 的結果。"""
    run = lambda segs: events(segs, c, t["wire"])  # noqa: E731
    b, h = t["bounce"], t["hold"]
    good = ref(t)
    idle = run([(0, 3000)])
    many = run(press(160, b) * 3 + press(160, b // 2))
    quick = run(press(h, b // 2) * 3)
    stuck = {"up": 1, "down": 0}.get(c["pull"]) == c["act"]   # 空閒電平被當成按下（第 1 關沒有長按，看不出事件，要單獨查）
    pin = c["pull"] == good["pull"] and c["act"] == good["act"]
    side = ("GND，按下读到 0，要用上拉电阻" if t["wire"] == "gnd" else "3.3 V，按下读到 1，要用下拉电阻")
    checks = [
        {"name": "空闲不误触发", "ok": not idle and not stuck, "hard": True, "msg": (f"没人按，程序却一直认为按着。按键接{side}" if stuck else f"没人按，3 秒里误触发 {len(idle)} 次。按键接{side}" if idle else "没人按时很安静")},
        {"name": "按一次只算一次", "ok": many == ["short"] * 4, "hard": True,
         "msg": "按 4 次，程序认出 4 次" if many == ["short"] * 4 else f"按 4 次，程序认出 {len(many)} 次。" + (f"抖动时电平最长保持 {b} ms，消抖时间要比它长" if pin else f"先检查引脚设置：按键接{side}")},
        {"name": "短促按压", "ok": quick == ["short"] * 3,
         "msg": f"最短的按压只有 {h} ms，" + ("都认得出" if quick == ["short"] * 3 else f"按 3 次认出 {len(quick)} 次。" + ("消抖时间不能比它长" if c["deb"] > h else "先把上面的问题改好"))}]
    if pub["led"]:
        lo, hi = run(press(t["long"] - 120, b // 2)), run(press(t["long"] + 120, b // 2))
        checks.append({"name": "长按判定", "ok": lo == ["short"] and hi == ["long"],
                       "msg": f"要求按满 {t['long'] / 1000:g} 秒算长按，你设的是 {c['long'] / 1000:g} 秒"})
    wrong = [f"{pub['states'][i]}时{EVENTS[e]}应该{'保持不变' if t['table'][i][j] == i else '到' + pub['states'][t['table'][i][j]]}"
             for i in range(len(pub["states"])) for j, e in enumerate(pub["events"]) if c["table"][i][j] != t["table"][i][j]]
    checks.append({"name": "状态切换", "ok": not wrong, "hard": True, "msg": "；".join(wrong) if wrong else "每种状态、每种操作都对"})
    if pub["led"]:
        top = t["top"]
        bad = [f"{n}应写 {w}，你写了 {g}" for n, w, g in zip(STATES[1:], t["cmp"], c["cmp"]) if abs(w - g) > top * 0.02]
        checks.append({"name": "亮度", "ok": not bad, "msg": ("；".join(bad) + f"。一个周期 {top} 拍" + ("，灯是低电平点亮，高电平的时间越长越暗" if pub["led"]["low"] else "，高电平的时间占多少，灯就有多亮")) if bad else "弱光和强光的亮度都对"})
    if pub["bat"]:
        q = pub["bat"]
        ok = abs(c["adc"] - t["adc"]) <= q["max"] * 0.01
        checks.append({"name": "低电量保护", "ok": ok, "msg": "电量门限正确" if ok else f"门限应约为 {t['adc']}，你写了 {c['adc']}。先算分压后的电压，再除以 {q['vref']} V，乘以 {q['max']}"})
    n = sum(x["ok"] for x in checks)
    return {"passed": n >= len(checks) - (not pub.get("strict")) and all(x["ok"] for x in checks if x.get("hard")), "score": round(100 * n / len(checks)), "checks": checks}
