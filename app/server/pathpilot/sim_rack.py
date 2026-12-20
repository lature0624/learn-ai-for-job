# 用途：M17-8③ 機櫃布線模擬器（E0-2，2026-12-14）：算空間、承重和供電選機櫃和 U 位，按布線單接端口，選模塊、線材、線長、走線和標籤，
#       壓一個水晶頭，再看鏈路燈和收光讀數處理不通的光纖。由 sim_tasks 調用，全部由程序判分，不調用模型；機房、設備和讀數都是虛構的，頁面已註明。
# 單一實現：鏈路通不通只由服務端 run() 算，前端按「測試」時走 act(op=run)，只看到燈和讀數，看不到故障原因。
# 安全界線：只把服務器自己的電源線插到已驗收的機櫃插座；不碰配電箱；不可用眼看光口。
from __future__ import annotations

import random

TOP_U = 24
LOW_U = 12                                    # 重設備最高不能超過的 U 位
HEAVY = 25
STOCK = [1, 1.5, 2, 2.5, 3, 5]                # 現成線長（米）
SPARE = (.2, .8)                              # 餘量（米）
COIL = (60, 100)                              # 盤線直徑（毫米）：半徑 ≥30，且放得進理線槽
MODS = {"sr10": ("10G", 850, "10G · 850nm · 多模"), "lr10": ("10G", 1310, "10G · 1310nm · 单模"), "sx1": ("1G", 850, "1G · 850nm · 多模"), "lx1": ("1G", 1310, "1G · 1310nm · 单模")}
CABLES = {"cat6": "Cat6 网线（灰色）", "om4": "OM4 多模光纤（水蓝色）", "os2": "OS2 单模光纤（黄色）", "tel": "Cat3 电话线（白色）"}
HARD_MODS = {"sr10": "10GBASE-SR 850nm", "lr10": "10GBASE-LR 1310nm", "sx1": "1000BASE-SX 850nm", "lx1": "1000BASE-LX 1310nm"}
HARD_CABLES = {"cat6": "外皮印字 CAT6 U/UTP", "om4": "外皮印字 OM4 50/125", "os2": "外皮印字 OS2 9/125", "tel": "外皮印字 CAT3 2PR"}
PATHS = {"L": "走左侧理线槽", "R": "走右侧理线槽", "X": "从机器背后直接横拉"}
LABELS = {"ok": "两端都贴，先写本端再写对端", "one": "只贴服务器这一端", "same": "两端贴一样的字", "top": "两端都贴，U 位写最高的一格"}
TIES = {"velcro": "魔术贴，绑到能轻轻转动", "zip": "尼龙扎带，用力拉紧", "none": "不绑，让线自然垂下"}
FIXES = {"": "不用处理", "clean": "清洁光纤端面", "swap": "对调一端的收发两芯", "look": "凑近看光纤有没有光"}
DEV = {"sw": ("交换机", 24, 8), "ms": ("管理交换机", 22, 8), "fp": ("光纤配线架", 20, 6), "A": ("插座 A 路", 0, 6), "B": ("插座 B 路", 0, 6)}
PORTS = {"p1": "电源 1", "p2": "电源 2", "mg": "管理口", "n1": "网口 1", "n2": "网口 2"}
WIRES = {"wo": "白橙", "o": "橙", "wg": "白绿", "b": "蓝", "wb": "白蓝", "g": "绿", "wn": "白棕", "n": "棕"}
T568B = ["wo", "o", "wg", "b", "wb", "g", "wn", "n"]
T568A = ["wg", "g", "wo", "b", "wb", "o", "wn", "n"]
LAW_PLACE = ["位置：空位要连续，放得下整台机器；U 位写机器最低的一格", f"重量：超过 {HEAVY} 公斤的设备，整台都要放在 U{LOW_U} 或以下；机柜剩余承重要够", "供电：一路断电时，另一路要独自带起整个机柜。所以 A 路 + B 路 + 新机器的电流，不能超过单路上限",
             "电流（A）= 功率（W）÷ 220"]
LAW_POWER = "服务器的两根电源线要分别插到 A 路和 B 路。插座已由配电人员送电验收，你不用碰配电箱"
LAW_LINK = ["模块：两端的速率和波长都要一样。光纤要配模块：850nm 用多模，1310nm 用单模", "线长：两端各 0.5 米横向，加上两端相差的 U 数 × 0.045 米，再留 0.2–0.8 米余量", "走线：电源线走左侧理线槽，网线和光纤走右侧。不能横在机器背后，会挡住出风",
            "标签：两端都要贴。每一端先写本端位置，再写对端位置；U 位写最低的一格", "绑扎：用魔术贴，不能勒紧。光纤弯曲半径不小于 30 毫米，盘线直径不超过 100 毫米才放得进理线槽"]
LAW_WIRE = "水晶头：两端线序要一样。卡扣朝下、线朝自己，最左边是第 1 脚"
LAW_TEST = ["收光在 −1 到 −9 dBm 之间算正常。很弱：先核对模块和光纤类型，再清洁端面。两端都没有光：先核对模块和端口，再对调收发", "不能用眼睛看光口或光纤端面，激光看不见也会伤眼"]


# ================ 出題 ================

def _blocks(rng: random.Random, gaps: list[tuple[int, int]]) -> list[dict]:
    """除了 gaps（起點, 高度）以外的 U1–U19 都放上現有設備。"""
    free = {x for a, h in gaps for x in range(a, a + h)}
    out, u = [], 1
    while u < 20:
        if u in free:
            u += 1
            continue
        h = 1
        while h < 3 and u + h < 20 and u + h not in free and rng.random() < .7:
            h += 1
        out.append({"u": u, "h": h})
        u += h
    return out


def _rack(rng: random.Random, name: str, new: dict, bad: str) -> dict:
    """一個機櫃：bad＝空＝合適；power／weight／space＝只有這一項不夠。"""
    h, amp, cap = new["h"], new["w"] / 220, new["cap"]
    low = rng.randrange(h + 2, LOW_U - h + 1)              # 低處夠大的空位
    gaps = [(low, h + (low + h <= LOW_U and rng.random() < .5)), (14, h + 1)]
    if bad == "space":
        gaps[0] = (low, h - 1)
    elif low > h + 2:
        gaps.append((rng.randrange(2, low - h + 1), h - 1))    # 低處差 1U 的空位
    room = cap - amp                                       # 現有兩路電流之和的上限
    total = room + rng.uniform(.8, 1.6) if bad == "power" else room - rng.uniform(.6, 1.8)
    a = round(total * rng.uniform(.42, .58), 1)
    kg = new["kg"] - rng.randrange(4, 12) if bad == "weight" else new["kg"] + rng.randrange(20, 160)
    return {"id": name, "blocks": _blocks(rng, gaps), "a": a, "b": round(total - a, 1), "cap": cap, "kg": kg}


def need(u: int, dev: str) -> float:
    """兩端之間的走線長度（米，未含餘量）。"""
    return 1 + abs(DEV[dev][1] - u) * .045


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關機器已上架、只接兩條線；第 2 關起要選位置、接五條線、壓水晶頭、排故障。"""
    new = rng.choice([{"h": 2, "kg": 28, "w": 990, "cap": 12.8}, {"h": 3, "kg": 36, "w": 1430, "cap": 12.8}] if level < 3 else [{"h": 3, "kg": 38, "w": 1540, "cap": 12.8}, {"h": 4, "kg": 45, "w": 3080, "cap": 25.6}])
    kinds = ["", "power", rng.choice(["space", "weight"])] if level < 3 else ["", "power", "weight"]
    names = [f"{rng.choice('ABCD')}{n:02d}" for n in rng.sample(range(1, 20), 3)]
    rng.shuffle(kinds)
    racks = [_rack(rng, n, new, k) for n, k in zip(names, kinds)]
    good = kinds.index("")
    far = {"n1": "sr10", "n2": "lr10"}
    sw = rng.sample(range(1, 9), 5)
    fp, ms = rng.sample(range(1, 7), 3), rng.sample(range(1, 9), 4)
    pa, pb = rng.sample(range(1, 7), 3), rng.sample(range(1, 7), 3)
    want = {"n1": f"sw{sw[0]}", "n2": f"fp{fp[0]}", "mg": f"ms{ms[0]}"}
    if rng.random() < .5:                                  # 哪個網口走哪條線不固定
        want["n1"], want["n2"], far = want["n2"], want["n1"], {"n1": "lr10", "n2": "sr10"}
    used = [f"sw{x}" for x in sw[2:]] + [f"fp{x}" for x in fp[2:]] + [f"ms{x}" for x in ms[2:]] + [f"A{x}" for x in pa] + [f"B{x}" for x in pb]
    links = ["mg", "n1"] if level == 1 else ["p1", "p2", "mg", "n1", "n2"]
    faults = {"n1": "", "n2": ""}
    if level > 1:
        faults = rng.choice([{"n1": a, "n2": b} for a, b in ([("clean", ""), ("", "clean"), ("swap", ""), ("", "swap")] if level == 2 else [("clean", "swap"), ("swap", "clean"), ("clean", "clean"), ("swap", "swap")])])
    wire = T568B if level < 3 else rng.choice([T568A, T568B])
    mix = lambda d: [[k, d[k]] for k in rng.sample(list(d), len(d))]  # noqa: E731
    mods, cables = (HARD_MODS, HARD_CABLES) if level == 3 else ({k: v[2] for k, v in MODS.items()}, CABLES)
    fixed = None
    if level == 1:
        b = next(x for x in range(1, LOW_U) if _fits(racks[good], x, new["h"]))
        racks, fixed, good = [racks[good]], {"rack": racks[good]["id"], "u": b}, 0
    sheet = [{"id": x, "text": f"{PORTS[x]} → {DEV[want[x][:2]][0]} {want[x][2:]} 口", "far": mods[far[x]] if x in far else ""} for x in links if x in want]
    pub = {"new": {**new, "ports": [[x, PORTS[x]] for x in links]}, "racks": racks, "fixed": fixed, "sheet": sheet, "used": used, "devs": [[k, v[0], v[1], v[2]] for k, v in DEV.items() if level > 1 or v[1]],
           "mods": mix(mods), "cables": mix(cables), "stock": STOCK, "paths": [[k, v] for k, v in PATHS.items()], "labels": rng.sample(list(LABELS), 4), "ties": mix(TIES), "fixes": [[k, v] for k, v in FIXES.items()],
           "wires": [[k, WIRES[k]] for k in rng.sample(T568B, 8)] if level > 1 else [], "far_wire": (wire[::-1] if level == 3 else wire) if level > 1 else [], "flip": level == 3, "hard": level == 3,
           "law": [*(LAW_PLACE + [LAW_POWER] if level > 1 else []), *LAW_LINK, *([LAW_WIRE] if level > 1 else []), *LAW_TEST], "level": level,
           "init": {"rack": fixed["rack"] if fixed else "", "u": fixed["u"] if fixed else 1, "links": {x: {"to": "", "mod": "", "cable": "", "len": 0, "path": "", "label": ""} for x in links}, "wire": [], "coil": 30, "tie": "", "fix": {x: "" for x in links if x in far} if level > 1 else {}}}
    return pub, {"level": level, "good": racks[good]["id"], "want": want, "far": far, "faults": faults, "wire": wire}


# ================ 現場狀態 ================

def _fits(rack: dict, u: int, h: int) -> bool:
    """從 u 起連續 h 格都空著，而且不碰上方的交換機和配線架。"""
    busy = {x for b in rack["blocks"] for x in range(b["u"], b["u"] + b["h"])} | set(range(20, TOP_U + 1))
    return not busy & set(range(u, u + h))


def place_why(pub: dict, a: dict) -> str:
    """位置哪裡不行；可以就返回空。"""
    r, n = next((x for x in pub["racks"] if x["id"] == a["rack"]), None), pub["new"]
    if not r:
        return "还没有选机柜"
    if not _fits(r, a["u"], n["h"]):
        return f"U{a['u']} 起没有连续 {n['h']}U 空位"
    if n["kg"] > HEAVY and a["u"] + n["h"] - 1 > LOW_U:
        return f"机器重 {n['kg']} 公斤，放得太高"
    if r["kg"] < n["kg"]:
        return f"机柜只剩 {r['kg']} 公斤承重，机器重 {n['kg']} 公斤"
    amp = round(r["a"] + r["b"] + n["w"] / 220, 1)
    return f"一路断电时，另一路要带 {amp}A，超过上限 {r['cap']}A" if amp > r["cap"] else ""


def _map(a: dict, truth: dict) -> list[int]:
    """壓好的水晶頭：第 i 腳通到對端第幾腳。"""
    return [truth["wire"].index(w) + 1 for w in a["wire"]]


def run(pub: dict, truth: dict, a: dict) -> dict:
    """接好後測試每條數據線：燈亮不亮、收光多少。只給讀數，不說原因。"""
    out = {}
    r = next((x for x in pub["racks"] if x["id"] == a["rack"]), None)
    if not r or not _fits(r, a["u"], pub["new"]["h"]):
        return {"op": "run", "msg": "机器还没有放进空位，测不了。", "links": {}}
    for x, y in a["links"].items():
        if x in ("p1", "p2"):
            out[x] = {"up": bool(y["to"]), "text": "有电" if y["to"] else "没有插电源"}
        elif not y["to"] or not y["cable"]:
            out[x] = {"up": False, "text": "还没有接线"}
        elif x == "mg":
            pins = list(range(1, 9)) if pub["level"] == 1 else _map(a, truth)
            if y["cable"] != "cat6" or not y["to"].startswith("ms"):
                out[x] = {"up": False, "text": "灯不亮，接头或端口不合"}
            elif len(pins) < 8:
                out[x] = {"up": False, "text": "灯不亮，水晶头还没压好"}
            else:                                           # 直通或整組交叉時燈會亮（網口會自動適應），但線序是否一樣要看測線儀
                up = pins == list(range(1, 9)) or pins == [3, 6, 1, 4, 5, 2, 7, 8]
                out[x] = {"up": up, "text": "灯亮" if up else "灯不亮", "pins": pins}
        elif y["cable"] not in ("om4", "os2") or not y["mod"]:
            out[x] = {"up": False, "text": "灯不亮，没有装模块或插不进光口"}
        else:
            far = "" if y["to"][:2] == "ms" else next((truth["far"][k] for k, v in truth["want"].items() if v == y["to"] and k in truth["far"]), "")
            fault, fix = truth["faults"][x], a["fix"].get(x, "")
            m, f = MODS[y["mod"]], MODS[far] if far else None
            rx = -3.2 if x == "n1" else -4.1
            dark = not f or (fault == "swap") != (fix == "swap")   # 收發本來就對的，對調後反而沒光
            if not dark:
                if m[1] != f[1]:
                    rx = -30.0
                elif (y["cable"] == "om4") != (m[1] == 850):
                    rx = -24.6 if m[1] == 850 else -16.8
                if fault == "clean" and fix != "clean":
                    rx -= 14.5
            up = not dark and rx >= -9 and m[0] == f[0]
            out[x] = {"up": up, "text": "灯亮" if up else "灯不亮", "rx": "没有光" if dark else f"{rx:.1f} dBm"}
    return {"op": "run", "msg": "测试完成。", "links": out}


# ================ 作答與判分 ================

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不合規返回 None。空字符串和 0 表示還沒選。"""
    if not isinstance(ans, dict) or not isinstance(ans.get("links"), dict) or not isinstance(ans.get("fix"), dict):
        return None
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    one = lambda v, keys: isinstance(v, str) and (v == "" or v in keys)  # noqa: E731
    u, coil, wire = ans.get("u"), ans.get("coil"), ans.get("wire")
    if not one(ans.get("rack"), [r["id"] for r in pub["racks"]]) or not num(u) or u != int(u) or not 1 <= u <= TOP_U or not num(coil) or not 0 <= coil <= 300 or not one(ans.get("tie"), TIES):
        return None
    if not isinstance(wire, list) or len(wire) > 8 or not all(isinstance(w, str) and w in WIRES for w in wire) or len(set(wire)) != len(wire):
        return None
    ports = {f"{d[0]}{n}" for d in pub["devs"] for n in range(1, d[3] + 1)} - set(pub["used"])
    links = {}
    for x in pub["init"]["links"]:
        y = ans["links"].get(x)
        if not isinstance(y, dict) or not (one(y.get("to"), ports) and one(y.get("mod"), MODS) and one(y.get("cable"), CABLES) and one(y.get("path"), PATHS) and one(y.get("label"), LABELS)):
            return None
        if not num(y.get("len")) or y["len"] not in (0, *STOCK) or y["to"] and (x in ("p1", "p2")) != (y["to"][0] in "AB"):
            return None
        links[x] = {k: y[k] for k in ("to", "mod", "cable", "len", "path", "label")}
    tos = [y["to"] for y in links.values() if y["to"]]
    if len(set(tos)) != len(tos):                            # 一個口只能插一條線
        return None
    fix = {x: ans["fix"].get(x, "") for x in pub["init"]["fix"]}
    if not all(isinstance(v, str) and v in FIXES for v in fix.values()):
        return None
    f = pub["fixed"]
    return {"rack": f["rack"] if f else ans["rack"], "u": f["u"] if f else int(u), "links": links, "wire": wire, "coil": coil, "tie": ans["tie"], "fix": fix}


def act(pub: dict, truth: dict, body: dict) -> dict | None:
    """作答中測試一次鏈路；次數不限，不影響判分。"""
    a = clean(body.get("ans"), pub)
    return run(pub, truth, a) if body.get("op") == "run" and a else None


def _len_ok(u: int, to: str, n: float) -> bool:
    return bool(to) and SPARE[0] - 1e-9 <= n - need(u, to[:2]) <= SPARE[1] + 1e-9


def ref(pub: dict, truth: dict) -> dict:
    """參考作答。"""
    rack = next(r for r in pub["racks"] if r["id"] == truth["good"])
    u = pub["fixed"]["u"] if pub["fixed"] else next(x for x in range(1, LOW_U) if _fits(rack, x, pub["new"]["h"]))
    links = {}
    for x in pub["init"]["links"]:
        if x in ("p1", "p2"):
            d = "A" if x == "p1" else "B"
            links[x] = {"to": next(f"{d}{n}" for n in range(1, 7) if f"{d}{n}" not in pub["used"]), "mod": "", "cable": "", "len": 0, "path": "L", "label": ""}
            continue
        to, far = truth["want"][x], truth["far"].get(x, "")
        links[x] = {"to": to, "mod": far, "cable": {"": "cat6", "sr10": "om4", "lr10": "os2"}[far], "len": next(n for n in STOCK if _len_ok(u, to, n)), "path": "R", "label": "ok"}
    return {"rack": rack["id"], "u": u, "links": links, "wire": list(truth["wire"]) if truth["level"] > 1 else [], "coil": 80, "tie": "velcro", "fix": {x: truth["faults"][x] for x in pub["init"]["fix"]}}


def to_name(to: str) -> str:
    """端口的說法。"""
    if not to:
        return "没有接"
    d = to[:-1]
    return f"{DEV[d][0]} {to[-1]} 口"


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """判分（純函數）：位置、端口、線材、線序、故障必須對；線長、走線、標籤、綁扎前兩關容許一項沒做到。"""
    lv, good = truth["level"], ref(pub, truth)
    cabs, mods = dict(map(tuple, pub["cables"])), dict(map(tuple, pub["mods"]))
    rows, miss = [], {k: [] for k in ("port", "kit", "len", "path", "label")}
    for x, y in a["links"].items():
        name, g, bad = PORTS[x], good["links"][x], []
        if x in ("p1", "p2"):
            other = a["links"]["p2" if x == "p1" else "p1"]["to"]
            if not y["to"]:
                bad.append("port")
                yours = "没有插"
            else:
                if other and other[0] == y["to"][0]:
                    bad.append("port")
                yours = to_name(y["to"])
            ref_text = "两根电源线，一根插 A 路，一根插 B 路；走左侧理线槽"
        else:
            if y["to"] != g["to"]:
                bad.append("port")
            if y["cable"] != g["cable"] or y["mod"] != g["mod"] and x != "mg":
                bad.append("kit")
            if not _len_ok(a["u"], truth["want"][x], y["len"]):
                bad.append("len")
            if y["label"] != "ok":
                bad.append("label")
            say = lambda k, t: "，".join([to_name(k["to"]), *([mods.get(k["mod"], "没有装模块")] if x != "mg" else []), cabs.get(k["cable"], "没有选线"), f"{t} 米" if t else "没有选线长"])  # noqa: E731,B023
            lens = [n for n in STOCK if _len_ok(a["u"], truth["want"][x], n)]
            yours, ref_text = say(y, f"{y['len']:g}" if y["len"] else ""), say(g, " 或 ".join(f"{n:g}" for n in lens))
        if y["path"] != g["path"]:
            bad.append("path")
        for k in bad:
            miss[k].append(name)
        why = {"path": f"走线：{PATHS.get(y['path'], '没有选')}，应该{PATHS[g['path']]}", "label": f"标签：{LABELS.get(y['label'], '没有贴')}，应该{LABELS['ok']}"}
        note = "。".join(why[k] for k in bad if k in why)
        if "len" in bad:
            note = f"两端相差 {abs(DEV[truth['want'][x][:2]][1] - a['u'])}U，走线约 {need(a['u'], truth['want'][x][:2]):.2f} 米，再留 0.2–0.8 米。" + note
        rows.append({"title": name, "ok": not bad, "yours": yours, "good": ref_text, "note": note + ("。" if note and not note.endswith("。") else "")})
    c = lambda name, bad, good_text, text, hard=True: {"name": name, "ok": not bad, "hard": hard, "msg": f"{'、'.join(bad)}{text}" if bad else good_text}  # noqa: E731
    checks = []
    if lv > 1:
        why = place_why(pub, a)
        n = pub["new"]
        rows.insert(0, {"title": "机柜和 U 位", "ok": not why, "yours": f"{a['rack'] or '没有选机柜'} U{a['u']}" + (f"：{why}" if why else ""), "good": f"{good['rack']} U{good['u']}",
                        "note": "；".join(f"{r['id']}：A 路 {r['a']}A + B 路 {r['b']}A + 新机器 {n['w'] / 220:.1f}A = {r['a'] + r['b'] + n['w'] / 220:.1f}A，上限 {r['cap']}A，剩余承重 {r['kg']} 公斤" for r in pub["racks"]) + "。"})
        checks.append({"name": "位置放对", "ok": not why, "hard": True, "msg": why or "空间、承重和供电都够"})
    checks += [c("端口接对", miss["port"], "都接到了布线单写的口", "：没有接到布线单写的口，或两根电源线插在同一路"), c("模块和线材匹配", miss["kit"], "速率、波长和光纤都对得上", "：模块或线材不匹配")]
    if lv > 1:
        ok = a["wire"] == truth["wire"]
        names = " ".join(WIRES[w] for w in truth["wire"])
        pins = _map(a, truth)
        rows.append({"title": "水晶头线序", "ok": ok, "yours": " ".join(WIRES[w] for w in a["wire"]) or "没有压", "good": names, "note": "" if ok else f"对端{'是卡扣朝上拍的，第 1 脚在最右边，' if pub['flip'] else ''}按 {'T568A' if truth['wire'] == T568A else 'T568B'} 压好，两端要一样。"})
        checks.append({"name": "两端线序一样", "ok": ok, "hard": True, "msg": "8 根线都对上了" if ok else "水晶头还没有压完" if len(pins) < 8 else "接错的脚：" + "、".join(f"{i + 1}→{p}" for i, p in enumerate(pins) if p != i + 1)})
        off = [x for x, v in a["fix"].items() if v != truth["faults"][x]]
        tell = {"clean": "收光很弱，但模块和光纤都对，是端面脏了", "swap": "模块、光纤和端口都对，两端却没有光，是收发接反了", "": "这条链路本来就正常"}
        for x in a["fix"]:
            f = truth["faults"][x]
            rows.append({"title": f"{PORTS[x]} 的故障", "ok": x not in off, "yours": FIXES[a["fix"][x]], "good": FIXES[f], "note": tell[f] + "。"})
        eye = "look" in a["fix"].values()
        checks.append({"name": "故障处理对", "ok": not off, "hard": True, "msg": ("不能用眼睛看光纤，激光看不见也会伤眼。" if eye else "") + (f"{'、'.join(PORTS[x] for x in off)}：处理方法不对" if off else "光链路都正常了")})
    tied = [t for t, ok in (("用魔术贴，不要勒紧", a["tie"] == "velcro"), (f"盘线直径 {a['coil']:g} 毫米，应该在 60–100 毫米之间（半径不小于 30 毫米）", COIL[0] <= a["coil"] <= COIL[1])) if not ok]
    checks += [c("线长合适", miss["len"], "余量都在 0.2–0.8 米之间", "：太长或太短", False), c("走线不挡风", miss["path"], "电源线走左侧，数据线走右侧", "：没有走规定的理线槽", False), c("标签写对", miss["label"], "两端都写清了本端和对端", "：标签不合规定", False),
               {"name": "弯曲和绑扎", "ok": not tied, "hard": False, "msg": "；".join(tied) or "没有急弯，也没有勒紧"}]
    ok, n_ok = all(x["ok"] for x in checks if x["hard"]), sum(x["ok"] for x in checks)
    return {"passed": ok and n_ok >= len(checks) - (lv < 3), "score": round(100 * n_ok / len(checks)), "checks": checks, "rack": {"rows": rows}}
