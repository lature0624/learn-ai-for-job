# 用途：M17-12b 3D 結構建模模擬器（C0-4，2026-12-13）：看電路板圖紙，按「拉伸、抽殼、螺絲柱、開口」四步填尺寸，做一個裝得下它的外殼。純函數，由 sim_tasks 調用。
#       坐標：外殼左前下角為原點，X 向右、Y 向後、Z 向上，單位 mm。電路板的位置由螺絲柱決定（孔對柱），所以柱子偏了，間隙和開口會一起偏。
#       作答：{"L","W","H": 外形, "t": 壁厚, "h","D","d": 柱高／柱徑／螺絲孔徑, "x","y","dx","dy": 第一根柱的中心和間距, "cuts": [{"f": 面, "p": 沿該面的中心位置, "z": 中心高度, "w","h": 寬高}]}。
#       判分按實際幾何算間隙、壁厚、用料。前端 utils/simCad.js 的用料公式與 volume() 一致。
from __future__ import annotations

import math
import random

THICK = 1.6                 # 電路板厚
GAP, GAP_TOL = 0.5, 0.2     # 板子四周間隙
CUT_GAP, CUT_TOL = 0.5, 0.3  # 開口每邊間隙
FACES = {"front": "前面", "back": "后面", "left": "左面", "right": "右面"}
SCREWS = [("M2", 2.2, 1.6), ("M2.5", 2.7, 2.0), ("M3", 3.2, 2.5)]   # (螺絲, 板上過孔, 塑料柱自攻底孔)
DRILLS = [1.6, 2.0, 2.2, 2.5, 2.7, 3.2]
PORTS = [("USB-C 插座", 9.0, 3.2), ("传感器插座", 8.0, 5.8)]          # (名稱, 寬, 高)，底部貼著板面
KEYS = ("L", "W", "H", "t", "h", "D", "d", "x", "y", "dx", "dy")
EPS = 0.011


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, {}）；圖紙信息全部公開，答案由 ref() 按圖紙推出。第 1 關只填外形和柱位；第 3 關兩個開口、沒有裝配預覽。"""
    bl, bw = float(rng.randrange(60, 91, 5)), float(rng.randrange(40, 56, 5))
    ml, mr = rng.sample([3.5, 4.0, 4.5, 5.0, 6.0], 2)   # 左右、前後的孔邊距各不相同，量錯基準就會裝歪
    mf, mb = rng.sample([3.5, 4.0, 4.5, 5.0, 6.0], 2)
    screw, hole, drill = rng.choice(SCREWS)
    pin, tall, tmin = rng.choice([1.5, 2.0, 2.5]), float(rng.randrange(7, 15)), rng.choice([1.6, 2.0])
    far = level > 1
    board = {"L": bl, "W": bw, "T": THICK, "hole": hole, "dx": bl - ml - mr, "dy": bw - mf - mb, "pin": pin, "tall": tall,
             # 圖紙上孔位從哪條邊標註：進階起可能從右邊或後邊標，要自己換算
             "mx": {"from": "left", "v": ml}, "my": {"from": "front", "v": mf}}
    if far and rng.random() < 0.6:
        board["mx"] = {"from": "right", "v": mr}
    if level == 3 and rng.random() < 0.6:
        board["my"] = {"from": "back", "v": mb}
    ports = []
    if far:
        faces = rng.sample(["front", "back"], 1) + rng.sample(["left", "right"], 1)
        rng.shuffle(faces)
        for (name, w, h), f in zip(PORTS[:level - 1], faces):
            span, (a, b) = (bl, ("left", "right")) if f in ("front", "back") else (bw, ("front", "back"))
            side, v = rng.choice([a, b]), rng.randrange(28, int(span) + 1) / 2   # 離邊 14 mm 至板中線
            ports.append({"name": name, "f": f, "w": w, "h": h, "from": side, "v": v})
    pub = {"board": board, "ports": ports, "drills": DRILLS, "faces": [{"code": k, "name": v} for k, v in FACES.items()], "fit": level < 3, "level": level,
           "init": {"L": bl, "W": bw, "H": 12.0, "t": 1.0, "h": 2.0, "D": 4.0, "d": DRILLS[0], "x": 5.0, "y": 5.0, "dx": 30.0, "dy": 20.0,
                    "cuts": [{"f": "", "p": 15.0, "z": 6.0, "w": 6.0, "h": 3.0} for _ in ports]}}
    need = {"t": tmin, "screw": screw, "drill": drill, "dmax": drill + 4.5}
    pub["need"] = need
    good = ref(pub)
    need["vmax"] = math.ceil(volume(good) * 1.1 / 100) / 10
    pub["spec"] = [f"电路板四周各留 {GAP:g} mm 间隙（误差 {GAP_TOL:g} 以内）", "四根螺丝柱对准电路板的四个孔"]
    if level == 1:
        pub["fixed"] = {k: good[k] for k in ("H", "t", "h", "D", "d")}
        pub["init"].update(pub["fixed"])
        pub["spec"].append(f"壁厚 {good['t']:g} mm、高度和螺丝柱粗细已经定好，不用改")
    else:
        pub["spec"] += [f"每个插座都要有开口，开口比插座每边大 {CUT_GAP:g} mm（误差 {CUT_TOL:g} 以内）", f"壁厚至少 {tmin:g} mm", "板底焊脚离外壳底板至少 1 mm",
                        "最高的元件离外壳上沿 1 至 2 mm", f"用 {screw} 自攻螺丝固定；螺丝柱的孔壁至少 1.5 mm 厚，外径不超过 {need['dmax']:g} mm", f"塑料用量不超过 {need['vmax']:g} cm³"]
    if level == 3:
        pub["strict"] = True
    pub["tips"] = ["外壳坐标从外壳的左前下角量起，图纸尺寸从电路板的边量起，中间隔着一层壁厚和一道间隙"]
    if level > 1:
        pub["tips"] += [f"电路板架在螺丝柱上，板厚 {THICK:g} mm，插座和元件都在板面上方；外壳底板和侧壁一样厚",
                        "自攻螺丝的底孔要比螺丝细：" + "，".join(f"{n} 用 {c:g} mm" for n, _, c in SCREWS)]
    return pub, {}


def _near(m: dict, span: float, pitch: float = 0.0) -> float:
    """圖紙標註換算成離左邊／前邊的距離；pitch＝從遠邊標註時要再減去的孔距。"""
    return m["v"] if m["from"] in ("left", "front") else span - m["v"] - pitch


def holes0(b: dict) -> tuple[float, float]:
    """最靠左前的孔離電路板左邊、前邊的距離。"""
    return _near(b["mx"], b["L"], b["dx"]), _near(b["my"], b["W"], b["dy"])


def ref(pub: dict) -> dict:
    """參考解（出題算用料上限、測試和走查用）。"""
    b, q = pub["board"], pub["need"]
    t, (hx, hy) = q["t"], holes0(b)
    o, h = t + GAP, b["pin"] + 1
    face_z = t + h + b["T"]
    r = lambda v: round(v, 2)  # noqa: E731
    return {"L": r(b["L"] + 2 * o), "W": r(b["W"] + 2 * o), "H": r(face_z + b["tall"] + 1.5), "t": t, "h": r(h), "D": r(q["drill"] + 3), "d": q["drill"],
            "x": r(o + hx), "y": r(o + hy), "dx": b["dx"], "dy": b["dy"],
            "cuts": [{"f": p["f"], "p": r(o + _near(p, b["L"] if p["f"] in ("front", "back") else b["W"])), "z": r(face_z + p["h"] / 2),
                      "w": p["w"] + 2 * CUT_GAP, "h": p["h"] + 2 * CUT_GAP} for p in pub["ports"]]}


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答：全部為 0–200 的數；第 1 關的固定尺寸以題目為準。格式不對返回 None。"""
    def num(v):
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 200
        return round(float(v), 2) if ok else None

    out: dict = {k: num(ans.get(k)) for k in KEYS}
    out.update(pub.get("fixed") or {})
    cuts = ans.get("cuts")
    if None in out.values() or not isinstance(cuts, list) or len(cuts) != len(pub["ports"]):
        return None
    out["cuts"] = []
    for c in cuts:
        if not isinstance(c, dict) or c.get("f") not in ("", *FACES):
            return None
        row = {k: num(c.get(k)) for k in ("p", "z", "w", "h")}
        if None in row.values():
            return None
        out["cuts"].append({"f": c["f"], **row})
    return out


def volume(c: dict) -> float:
    """塑料用量（mm³）：外形減內腔，加四根空心柱，減開口。"""
    v = c["L"] * c["W"] * c["H"] - max(0, c["L"] - 2 * c["t"]) * max(0, c["W"] - 2 * c["t"]) * max(0, c["H"] - c["t"])
    v += 4 * math.pi / 4 * max(0, c["D"] ** 2 - c["d"] ** 2) * c["h"]
    for k in c["cuts"]:
        if k["f"]:
            span = c["L"] if k["f"] in ("front", "back") else c["W"]
            v -= max(0, min(span, k["p"] + k["w"] / 2) - max(0, k["p"] - k["w"] / 2)) * max(0, min(c["H"], k["z"] + k["h"] / 2) - max(0, k["z"] - k["h"] / 2)) * c["t"]
    return v


def grade(pub: dict, t: dict, c: dict) -> dict:
    """逐項判分；c 為 clean() 的結果。"""
    b, q = pub["board"], pub["need"]
    hx, hy = holes0(b)
    bx, by, top = c["x"] - hx, c["y"] - hy, c["t"] + c["h"] + b["T"]   # 裝上後電路板左前角的位置、板面高度

    def side(names, start, size, outer):
        g = [start - c["t"], outer - c["t"] - start - size]
        bad = [f"{n}{'撞进外壁' if v < 0 else '只有'} {abs(v):.1f} mm" if v < GAP else f"{n}有 {v:.1f} mm" for n, v in zip(names, g) if abs(v - GAP) > GAP_TOL + EPS]
        return {"name": f"{names[0][0]}{names[1][0]}间隙", "ok": not bad, "hard": True, "msg": "、".join(bad) + f"，要求各 {GAP:g} mm。外形＝板子＋两道间隙＋两层壁厚，第一根柱的位置＝壁厚＋间隙＋孔到板边的距离" if bad else "间隙合适"}

    pitch = [f"{n}应为 {w:g} mm，你填了 {g:g} mm" for n, w, g in (("左右孔距", b["dx"], c["dx"]), ("前后孔距", b["dy"], c["dy"])) if abs(w - g) > 0.1 + EPS]
    checks = [side(("左边", "右边"), bx, b["L"], c["L"]), side(("前边", "后边"), by, b["W"], c["W"]),
              {"name": "螺丝孔对位", "ok": not pitch, "hard": True, "msg": "；".join(pitch) if pitch else "四根柱都对准了孔"}]
    for p, k in zip(pub["ports"], c["cuts"]):
        along = p["f"] in ("front", "back")
        mid = (bx if along else by) + _near(p, b["L"] if along else b["W"])
        gaps = {("左侧" if along else "前侧"): k["w"] / 2 - k["p"] + mid - p["w"] / 2, ("右侧" if along else "后侧"): k["p"] + k["w"] / 2 - mid - p["w"] / 2,
                "下方": top - k["z"] + k["h"] / 2, "上方": k["z"] + k["h"] / 2 - top - p["h"]}
        bad = [f"{n}{'挡住' if v < 0 else '留了'} {abs(v):.1f} mm" for n, v in gaps.items() if abs(v - CUT_GAP) > CUT_TOL + EPS]
        msg = f"插座朝{FACES[p['f']]}，你{'开在' + FACES[k['f']] if k['f'] else '还没有选面'}" if k["f"] != p["f"] else "、".join(bad) + f"，要求每边 {CUT_GAP:g} mm。按你的柱位和柱高，插座中心在 {mid:.1f}，高 {top + p['h'] / 2:.1f}" if bad else "插头能顺利插入"
        checks.append({"name": f"{p['name']}开口", "ok": k["f"] == p["f"] and not bad, "hard": True, "msg": msg})
    if pub["level"] > 1:
        low, head, wall, v = c["h"] - b["pin"], c["H"] - top - b["tall"], (c["D"] - c["d"]) / 2, volume(c) / 1000
        bolt = ([f"{q['screw']} 的底孔应为 {q['drill']:g} mm，你选了 {c['d']:g} mm"] if abs(c["d"] - q["drill"]) > EPS else []) + (
            [f"孔壁只有 {max(0, wall):.2g} mm，容易裂"] if wall < 1.5 - EPS else []) + ([f"外径 {c['D']:g} mm 太粗，会碰到旁边的元件"] if c["D"] > q["dmax"] + EPS else [])
        checks += [
            {"name": "壁厚", "ok": c["t"] >= q["t"] - EPS, "msg": f"壁厚 {c['t']:g} mm，要求至少 {q['t']:g} mm"},
            {"name": "底部空间", "ok": low >= 1 - EPS, "msg": f"焊脚长 {b['pin']:g} mm，柱高 {c['h']:g} mm，" + ("焊脚顶到底板了" if low <= 0 else f"还剩 {low:.1f} mm")},
            {"name": "顶部空间", "ok": 1 - EPS <= head <= 2 + EPS, "msg": f"最高的元件{'高出外壳' if head < 0 else '离上沿'} {abs(head):.1f} mm，要求 1 至 2 mm。高度＝底板＋柱高＋板厚＋元件高＋余量"},
            {"name": "螺丝柱", "ok": not bolt, "msg": "；".join(bolt) if bolt else "底孔和孔壁都合适"},
            {"name": "塑料用量", "ok": v <= q["vmax"] + 0.005, "msg": f"用了 {v:.1f} cm³，上限 {q['vmax']:g} cm³"}]
    n = sum(x["ok"] for x in checks)
    return {"passed": n >= len(checks) - (not pub.get("strict")) and all(x["ok"] for x in checks if x.get("hard")), "score": round(100 * n / len(checks)), "checks": checks}
