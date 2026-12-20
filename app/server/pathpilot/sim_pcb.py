# 用途：M17-12b PCB 佈線模擬器（C0-2，2026-12-13）：在 1.5 mm 柵格的雙面板上畫線、打過孔、選去耦電容位置，按規格判分。純函數，由 sim_tasks 調用。
#       作答：{"cap": 位置編號或空, "edges": [[x, y, 方向(0 右／1 下), 層(0 頂／1 底), 線寬序號]…], "vias": [[x, y]…]}；每條邊長 1 格。
#       判分按幾何算：並查集求連通和短路，逐對算銅間距，再查線寬、禁佈區、電容距離；第 3 關加信號線長和過孔數上限。
#       線寬依據：IPC-2221 外層 1 oz 銅、溫升 10°C：1 A≈0.30 mm、2 A≈0.79 mm。參考解用 Dijkstra 逐網佈線（route()），只供出題定上限和測試用。
from __future__ import annotations

import heapq
import math
import random
from functools import lru_cache
from itertools import permutations

W, H, PITCH = 12, 14, 1.5
WIDTHS = [0.2, 0.5, 1.0, 1.5]        # mm
PAD, VIA, GAP = 1.0, 0.8, 0.3        # 焊盤邊長、過孔外徑、最小銅間距（mm）
NEED = {1: 0.3, 2: 0.8}              # 電源電流（A）→ 最小線寬（mm）
CAP_MAX = 3.0                        # 去耦電容電源腳到芯片電源腳的距離上限（mm）
NETS = ("VCC", "GND", "SDA", "SCL")
HOLES = [(0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1)]
# 芯片 8 個腳：左列 L0–L3 在 x=4，右列 R0–R3 在 x=7，行 5–8。各方案：網絡 → 腳
PINOUTS = [{"VCC": "L0", "GND": "L3", "SDA": "R0", "SCL": "R1"}, {"VCC": "L0", "GND": "R3", "SDA": "R1", "SCL": "R2"},
           {"VCC": "R0", "GND": "L3", "SDA": "L1", "SCL": "L2"}, {"VCC": "L3", "GND": "R2", "SDA": "L1", "SCL": "R0"}]
J2_ORDERS = [("VCC", "GND", "SDA", "SCL"), ("GND", "VCC", "SCL", "SDA"), ("VCC", "SDA", "SCL", "GND"), ("SCL", "SDA", "GND", "VCC")]


def _pin(code: str) -> tuple[int, int]:
    return (4 if code[0] == "L" else 7), 5 + int(code[1])


def _cap_pads(col: int, row: int) -> list[tuple[int, int, str]]:
    return [(col, row, "VCC"), (col + (1 if col == 4 else -1), row, "GND")]


def layout(p: tuple) -> dict:
    """參數 → 板子：焊盤、電容可選位置、禁佈區。p＝(方案, J1 反向, J2 次序, J2 在側邊, 鏡像, 去掉的遠位, 次序, 天線寬, 信號數)。"""
    pin, flip, order, side, mirror, drop, perm, ant, nsig = p
    use = PINOUTS[pin]
    nets = NETS[:2 + nsig]
    by_pad = {v: k for k, v in use.items() if k in nets}
    pads = [(x, 1, n, "J1", True) for x, n in zip((4, 6), ("GND", "VCC") if flip else ("VCC", "GND"))]
    for c in ("L0", "L1", "L2", "L3", "R0", "R1", "R2", "R3"):
        pads.append((*_pin(c), by_pad.get(c, ""), "U1", False))
    names = [n for n in J2_ORDERS[order] if n in nets]
    pads += [(1, 4 + 2 * i, n, "J2", True) if side else (3 + 2 * i, 12, n, "J2", True) for i, n in enumerate(names)]
    vx, vy = _pin(use["VCC"])
    near = (vx, 3 if vy == 5 else 10)
    far = [c for c in ((4, 3), (7, 3), (4, 10), (7, 10)) if c != near]
    far.pop(drop)
    spots = [near, *far]
    spots = [spots[i] for i in list(permutations(range(3)))[perm]]
    zone = [(W - 1 - i, y) for i in range(ant) for y in range(4, 9)]
    m = (lambda x: W - 1 - x) if mirror else (lambda x: x)
    return {"pads": [(m(x), y, n, part, th) for x, y, n, part, th in pads], "nets": nets,
            "caps": [[(m(x), y, n) for x, y, n in _cap_pads(*c)] for c in spots], "near": spots.index(near),
            "pin": (m(vx), vy), "zone": sorted((m(x), y) for x, y in zone)}


def _ban(b: dict) -> set[tuple[int, int]]:
    """禁佈的柵格點：安裝孔周圍（含斜向 1 格）和天線淨空區。"""
    return {(x, y) for hx, hy in HOLES for x in range(W) for y in range(H) if abs(x - hx) <= 1 and abs(y - hy) <= 1} | set(b["zone"])


def _pads(b: dict, cap: int | None) -> list[tuple]:
    return b["pads"] + ([(x, y, n, "C1", False) for x, y, n in b["caps"][cap]] if cap is not None else [])


def _path(starts: set, goals: set, blocked: set) -> list | None:
    """多起點 Dijkstra；節點 (x, y, 層)，走 1 格代價 1，換層代價 3。"""
    dist, prev = {s: 0 for s in starts}, {}
    heap = [(0, s) for s in sorted(starts)]
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist[n]:
            continue
        if n in goals:
            out = [n]
            while n in prev:
                n = prev[n]
                out.append(n)
            return out[::-1]
        x, y, z = n
        step = [((x + dx, y + dy, z), 1) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if 0 <= x + dx < W and 0 <= y + dy < H]
        if (x, y, 1 - z) not in blocked:
            step.append(((x, y, 1 - z), 3))
        for q, c in step:
            if q not in blocked and d + c < dist.get(q, 1 << 30):
                dist[q], prev[q] = d + c, n
                heapq.heappush(heap, (d + c, q))
    return None


def _try(b: dict, order: tuple, power_w: int) -> dict | None:
    pads = _pads(b, b["near"])
    ban = {(x, y, z) for x, y in _ban(b) for z in (0, 1)}
    cells = lambda p: {(p[0], p[1], 0), (p[0], p[1], 1)} if p[4] else {(p[0], p[1], 0)}  # noqa: E731
    used: dict[str, set] = {n: set() for n in order}
    edges, vias = {}, set()
    for net in order:
        block = set(ban)
        for p in pads:
            if p[2] != net:
                block |= cells(p)
        for n, s in used.items():
            if n != net:
                block |= s
        mine = [p for p in pads if p[2] == net]
        tree, todo = cells(mine[0]), [cells(p) for p in mine[1:]]
        while todo:
            path = _path(tree, set().union(*todo), block)
            if path is None:
                return None
            for (x, y, z), (u, v, w) in zip(path, path[1:]):
                if z != w:
                    if not any((x, y) == p[:2] and p[4] for p in pads):   # 通孔焊盤本身就連通兩層
                        vias.add((x, y))
                    tree |= {(x, y, 0), (x, y, 1)}
                else:
                    edges[(min(x, u), min(y, v), int(x == u), z)] = power_w if net in ("VCC", "GND") else 0
            hit = next(t for t in todo if path[-1] in t)
            todo.remove(hit)
            tree |= set(path) | hit
        used[net] = tree
    return {"cap": b["near"], "edges": [[*k, w] for k, w in sorted(edges.items())], "vias": [list(v) for v in sorted(vias)]}


@lru_cache(maxsize=256)
def route(p: tuple, amp: int) -> dict | None:
    """參考解：信號先佈，換網絡次序直到全部佈通。"""
    b = layout(p)
    w = next(i for i, x in enumerate(WIDTHS) if x >= NEED[amp])
    for order in permutations(b["nets"][::-1]):
        r = _try(b, order, w)
        if r:
            return r
    return None


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 判分參數）。第 1 關 3 個網絡、電容已放好；第 3 關沒有飛線，限信號線長和過孔數。"""
    amp = rng.choice([1, 2])
    p = (rng.randrange(len(PINOUTS)), rng.random() < 0.5, rng.randrange(len(J2_ORDERS)), rng.random() < 0.5, rng.random() < 0.5,
         rng.randrange(3), rng.randrange(6), {1: 0, 2: 2, 3: 3}[level], 1 if level == 1 else 2)
    b = layout(p)
    spec = ["相同颜色的焊盘全部连通，不同网络不能短路", f"不同网络的铜之间至少留 {GAP} mm",
            f"电源 VCC 和地 GND 要走 {amp} A 电流，线宽要够（看下面的线宽表）", "安装孔周围" + ("和天线净空区里" if b["zone"] else "") + "不能走线，两层都不行"]
    if level > 1:
        spec.append(f"去耦电容 C1 要紧靠芯片：它的 VCC 脚离 U1 的 VCC 脚不超过 {CAP_MAX:g} mm")
    pub = {"w": W, "h": H, "pitch": PITCH, "widths": WIDTHS, "pad": PAD, "via": VIA, "nets": list(b["nets"]), "holes": [list(x) for x in HOLES],
           "pads": [{"x": x, "y": y, "net": n, "part": t, "th": th} for x, y, n, t, th in b["pads"]],
           "caps": [[{"x": x, "y": y, "net": n} for x, y, n in c] for c in b["caps"]], "zone": [list(z) for z in b["zone"]],
           "cap": b["near"] if level == 1 else None, "rats": level < 3, "spec": spec,
           "tips": ["线宽表（外层 1 oz 铜、温升 10°C）：1 A 至少 0.3 mm，2 A 至少 0.8 mm", "线越宽越能过电流，但离旁边的焊盘会更近，太宽会违反间距",
                    "同一层的线不能交叉。要跨过去，就打过孔换到另一层", "带孔的焊盘（J1、J2）两层都通，方形贴片焊盘只在顶层"]}
    t = {"p": p, "amp": amp}
    if level == 3:
        ref = route(p, amp)
        t["len_max"] = round((sum(e[4] == 0 for e in ref["edges"]) + 4) * PITCH, 1)
        t["via_max"] = len(ref["vias"]) + 1
        spec += [f"SDA 和 SCL 两条信号线合计不超过 {t['len_max']:g} mm", f"过孔不超过 {t['via_max']} 个"]
        pub.update(strict=True, via_max=t["via_max"])
    return pub, t


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；第 1 關電容位置以題目給定為準。"""
    def ints(v, tops):
        return isinstance(v, list) and len(v) == len(tops) and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < n for x, n in zip(v, tops))

    es, vs, cap = ans.get("edges"), ans.get("vias"), ans.get("cap")
    if not isinstance(es, list) or not isinstance(vs, list) or len(es) > 2 * 2 * W * H or len(vs) > W * H:
        return None
    if not all(ints(e, (W, H, 2, 2, len(WIDTHS))) and e[0] + (e[2] == 0) < W and e[1] + (e[2] == 1) < H for e in es) or not all(ints(v, (W, H)) for v in vs):
        return None
    if pub["cap"] is not None:
        cap = pub["cap"]
    elif cap is not None and not ints([cap], (len(pub["caps"]),)):
        return None
    return {"cap": cap, "edges": {tuple(e[:4]): e[4] for e in es}, "vias": sorted({tuple(v) for v in vs})}


def _dist(a: tuple, b: tuple) -> float:
    """兩個軸對齊矩形（x0, y0, x1, y1）的距離；單位 mm。"""
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0), max(a[1] - b[3], b[1] - a[3], 0))


def analyse(b: dict, a: dict) -> dict:
    """按作答的銅求連通、短路、間距：返回 {open: 未連通網絡, short: 短路網絡組, gap: 最小間距, near: 間距不足的位置, net_of: 邊 → 網絡}。"""
    up: dict = {}

    def find(n):
        up.setdefault(n, n)
        while up[n] != n:
            up[n] = up[up[n]]
            n = up[n]
        return n

    pads = _pads(b, a["cap"])
    ends = {e: ((e[0], e[1], e[3]), (e[0] + (e[2] == 0), e[1] + (e[2] == 1), e[3])) for e in a["edges"]}
    for s, t in ends.values():
        up[find(s)] = find(t)
    for x, y in a["vias"] + [p[:2] for p in pads if p[4]]:
        up[find((x, y, 0))] = find((x, y, 1))
    # 沒有網絡的焊盤（空腳）各自算一個網絡，碰到就是短路
    groups: dict = {}
    for p in pads:
        groups.setdefault(find((p[0], p[1], 0)), set()).add(p[2] or f"U1 空脚 {p[0]}-{p[1]}")
    short = sorted({tuple(sorted(g)) for g in groups.values() if len(g) > 1})
    opened = [n for n in b["nets"] if len({find((p[0], p[1], 0)) for p in pads if p[2] == n}) > 1]
    # 間距：銅塊 (層, 矩形, 外擴, 連通塊)；矩形外擴 r 後的間距＝矩形距離 − r1 − r2
    k = PITCH
    items = [(e[3], (s[0] * k, s[1] * k, t[0] * k, t[1] * k), WIDTHS[a["edges"][e]] / 2, find(s)) for e, (s, t) in ends.items()]
    items += [(z, (x * k, y * k, x * k, y * k), VIA / 2, find((x, y, z))) for x, y in a["vias"] for z in (0, 1)]
    items += [(z, (p[0] * k,  p[1] * k, p[0] * k, p[1] * k), PAD / 2, find((p[0], p[1], z))) for p in pads for z in ((0, 1) if p[4] else (0,))]
    net = lambda g: groups.get(g, {g})  # noqa: E731
    low, at = 99.0, None
    for i, (z1, r1, w1, g1) in enumerate(items):
        for z2, r2, w2, g2 in items[i + 1:]:
            if z1 != z2 or g1 == g2 or abs(r1[0] - r2[0]) > 2 * k or abs(r1[1] - r2[1]) > 2 * k or net(g1) == net(g2):
                continue
            d = _dist(r1, r2) - w1 - w2
            if d < low - 1e-9:
                low, at = d, (round((r1[0] + r2[0]) / 2 / k), round((r1[1] + r2[1]) / 2 / k))
    return {"open": opened, "short": short, "gap": low, "at": at, "net_of": {e: groups.get(find(s), set()) for e, (s, _) in ends.items()}}


def grade(pub: dict, t: dict, a: dict) -> dict:
    """按規格逐項判分；a 為 clean() 的結果。"""
    b = layout(t["p"])
    r = analyse(b, a)
    strict = bool(pub.get("strict"))
    need = NEED[t["amp"]]
    thin = [WIDTHS[w] for e, w in a["edges"].items() if r["net_of"][e] & {"VCC", "GND"} and WIDTHS[w] < need]
    ban = _ban(b)
    bad = sorted({(n[0], n[1]) for e in a["edges"] for n in ((e[0], e[1]), (e[0] + (e[2] == 0), e[1] + (e[2] == 1))) if n in ban} | {v for v in a["vias"] if v in ban})
    where = lambda p: f"第 {p[0] + 1} 列第 {p[1] + 1} 行"  # noqa: E731
    drawn = bool(a["edges"])
    checks = [
        {"name": "全部连通", "ok": not r["open"], "hard": True, "msg": "还没连通：" + "、".join(r["open"]) if r["open"] else "每个网络都连通了"},
        {"name": "没有短路", "ok": drawn and not r["short"], "hard": True,
         "msg": "短路：" + "；".join(" 和 ".join(g) for g in r["short"]) if r["short"] else "不同网络没有碰在一起" if drawn else "还没有走线"},
        {"name": "铜间距", "ok": drawn and r["gap"] >= GAP - 1e-6, "hard": True,
         "msg": "还没有走线" if not drawn else f"最小间距 {max(r['gap'], 0):.2f} mm，要求 {GAP} mm" + ("" if r["gap"] >= GAP - 1e-6 else f"；最近处在{where(r['at'])}附近，把线改细或绕开")},
        {"name": "电源线宽", "ok": not thin and not {"VCC", "GND"} & set(r["open"]),
         "msg": f"最细的一段 {min(thin)} mm，走 {t['amp']} A 至少要 {need} mm" if thin else "电源和地还没连通" if {"VCC", "GND"} & set(r["open"]) else f"VCC 和 GND 都不小于 {need} mm"},
        {"name": "禁布区", "ok": drawn and not bad, "hard": True, "msg": f"有铜进了禁布区：{where(bad[0])}" + (f"等 {len(bad)} 处" if len(bad) > 1 else "") if bad else "安装孔" + ("和天线" if b["zone"] else "") + "周围没有铜" if drawn else "还没有走线"}]
    if pub["cap"] is None:
        d = None
        if a["cap"] is not None:
            x, y, _ = b["caps"][a["cap"]][0]
            d = math.hypot(x - b["pin"][0], y - b["pin"][1]) * PITCH
        checks.append({"name": "去耦电容位置", "ok": d is not None and d <= CAP_MAX + 1e-6,
                       "msg": "没有放 C1" if d is None else f"C1 离芯片电源脚 {d:.1f} mm，要求不超过 {CAP_MAX:g} mm" + ("" if d <= CAP_MAX + 1e-6 else "。离得远，芯片突然用电时电容来不及补")})
    if strict:
        sig = sum(bool(r["net_of"][e] & {"SDA", "SCL"}) for e in a["edges"]) * PITCH
        so = {"SDA", "SCL"} & set(r["open"])
        checks += [{"name": "信号线长度", "ok": not so and sig <= t["len_max"] + 1e-6, "msg": "信号线还没连通" if so else f"合计 {sig:g} mm，上限 {t['len_max']:g} mm"},
                   {"name": "过孔数量", "ok": drawn and len(a["vias"]) <= t["via_max"], "msg": f"用了 {len(a['vias'])} 个，上限 {t['via_max']} 个"}]
    n = sum(c["ok"] for c in checks)
    return {"passed": n >= len(checks) - (not strict) and all(c["ok"] for c in checks if c.get("hard")), "score": round(100 * n / len(checks)), "checks": checks}
