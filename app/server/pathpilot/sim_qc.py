# 用途：M17-12b AI 圖質檢模擬器（A1-3，2026-12-13）：對照實物參考圖檢查一批 AI 產品圖，點出失真位置、說出類型，沒問題的判「可以交付」。由 sim_tasks 調用。
#       圖片：三個自製 3D 場景，每種失真是一張補丁（tools/exam_art/qc_build.py 生成），按題目隨機組合，所以位置和類型都是確定的，不用人工標註。
#       圖片地址是加密的題圖編號（場景＋失真組合），前端和抓包都看不出哪裡有失真；合成在服務端做。
#       作答：{"images": [{"ok": 是否判可交付, "marks": [{"x","y": 圖上比例坐標, "cat": 類型}]}]}。
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import math
import random
import re
from functools import lru_cache
from itertools import combinations
from pathlib import Path

from PIL import Image

from .config import get_settings

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "qc"
PAD = 0.018          # 點在判定框外這麼近也算點中（佔圖寬的比例）
MARKS_MAX = 6
CATS = [("hand", "手和人体", "手指多了、少了，或弯折不自然"), ("text", "文字乱码", "像字又不是字，笔画拼错"),
        ("shape", "结构变形", "零件多了、少了、断开或没接上"), ("mat", "材质不对", "该是金属、玻璃的地方变成别的材料"),
        ("light", "光影倒影", "影子方向反了，镜子里的倒影对不上"), ("persp", "透视线条", "近小远大反了，被挡住的直线两边对不上")]
# 場景 → 產品名、核對清單、失真：代碼 → (可接受的類型, 位置和問題, 是否關鍵)；關鍵＝產品結構、產品文字、人體，漏掉會直接誤導顧客
SCENES = {
    "radio": ("复古收音机", ["机身文字是“晨音收音机”", "三个旋钮，都是金属的", "皮提手两端都接在机身上"], {
        "text": (("text",), "机身上的品牌名是乱码", True), "knob": (("shape",), "旋钮有四个，实物只有三个", True),
        "knobmat": (("mat",), "最右边的旋钮变成了木头，实物是金属", True), "handle": (("shape",), "提手右端断开，没有接到机身上", True),
        "glass": (("mat",), "左边的玻璃杯不透明，看不到杯子后面的桌面", False), "shadow": (("light",), "右边盆栽的影子朝左，别的影子都朝右", False),
        "persp": (("persp", "shape"), "书的远端反而更宽，近小远大反了", False), "booktext": (("text",), "书脊上的字是乱码", False),
        "edge": (("persp",), "收音机右边的桌沿比左边高，接不成一条直线", False)}),
    "serum": ("保湿精华液", ["包装盒文字是“清露 保湿精华液”", "泵头只有一个出液嘴，朝左", "瓶盖和泵头都是金属的"], {
        "spout": (("shape",), "泵头有两个出液嘴，实物只有一个", True), "capmat": (("mat",), "瓶盖变成了木头，实物是金属", True),
        "mirror": (("light",), "镜子里没有瓶子的倒影", False), "persp": (("persp", "shape"), "包装盒上宽下窄，边线歪斜", True),
        "text": (("text",), "包装盒上的字是乱码", True), "shadow": (("light",), "左边石头的影子朝左，别的影子都朝右", False),
        "finger": (("hand",), "手有六根手指", True), "bent": (("hand",), "有一根手指横着折到别的手指上", True),
        "edge": (("persp",), "包装盒右边的桌沿比左边高，接不成一条直线", False)}),
    "clock": ("双铃闹钟", ["表盘一圈 12 个刻度", "左右两个金属铃，中间是铃锤", "下面有两只脚"], {
        "dial": (("shape", "text"), "表盘有 14 个刻度，实物是 12 个", True), "bell": (("shape",), "有三个铃，中间的铃锤不见了", True),
        "bellmat": (("mat",), "右边的铃变成了粗糙的石头，实物是金属", True), "leg": (("shape",), "右脚不见了，闹钟悬空", True),
        "mug": (("shape",), "马克杯有两个把手", False), "shadow": (("light",), "右边笔筒的影子朝左，别的影子都朝右", False),
        "persp": (("persp", "shape"), "书的远端反而更宽，近小远大反了", False), "text": (("text",), "书脊上的字是乱码", False),
        "edge": (("persp",), "闹钟右边的桌沿比左边高，接不成一条直线", False)}),
}
EASY = {"radio": ("text", "knob", "handle", "glass", "persp", "booktext", "knobmat"), "serum": ("spout", "capmat", "persp", "text", "bent"),
        "clock": ("bell", "bellmat", "leg", "mug", "persp", "text")}
ORDER = list(SCENES)


@lru_cache(maxsize=1)
def regions() -> dict:
    """素材索引：場景 → 失真 → {at 補丁位置, box 判定框列表, clash 不能同時出現的失真}。"""
    return json.loads((ASSETS / "regions.json").read_text())


# ---------------- 題圖編號（加密） ----------------

def _key(label: bytes, msg: bytes, n: int) -> bytes:
    k = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(k, b"qc-" + label + msg, hashlib.sha256).digest()[:n]


def encode(scene: str, faults: list[str], nonce: bytes) -> str:
    """場景＋失真組合 → 不可讀的編號；nonce（6 字節）按題派生，同一組合在不同題裡編號不同。"""
    names = list(SCENES[scene][2])
    raw = bytes([ORDER.index(scene)]) + sum(1 << names.index(f) for f in faults).to_bytes(2, "big")
    body = nonce + bytes(a ^ b for a, b in zip(raw, _key(b"enc", nonce, 3)))
    return base64.urlsafe_b64encode(body + _key(b"mac", body, 6)).decode()


def decode(key: str) -> tuple[str, tuple[str, ...]] | None:
    """編號還原；格式或校驗碼不對返回 None。"""
    if not re.fullmatch(r"[\w-]{20}", key or "", re.ASCII):
        return None
    b = base64.urlsafe_b64decode(key)
    body = b[:9]
    if not hmac.compare_digest(_key(b"mac", body, 6), b[9:]):
        return None
    raw = bytes(a ^ c for a, c in zip(body[6:], _key(b"enc", body[:6], 3)))
    scene, mask = ORDER[raw[0]], int.from_bytes(raw[1:], "big")
    return scene, tuple(f for i, f in enumerate(SCENES[scene][2]) if mask >> i & 1)


@lru_cache(maxsize=24)
def _compose(scene: str, faults: tuple[str, ...]) -> bytes:
    with Image.open(ASSETS / f"{scene}.jpg") as im:
        im = im.convert("RGB")
    for f in faults:
        with Image.open(ASSETS / f"{scene}_{f}.webp") as p:
            p = p.convert("RGBA")
            im.paste(p, tuple(regions()[scene][f]["at"]), p)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def image(key: str) -> bytes | None:
    """題圖或參考圖（ref_場景）的 JPEG；不存在返回 None。"""
    if key.startswith("ref_"):
        return (ASSETS / f"{key}.jpg").read_bytes() if key[4:] in SCENES else None
    d = decode(key)
    return _compose(*d) if d else None


# ---------------- 出題 ----------------

def _pick(rng: random.Random, scene: str, n: int, pool: tuple[str, ...]) -> list[str]:
    """抽 n 種互不重疊的失真，類型盡量不重複（先隨機打亂，再取類型最多的一組）。"""
    reg, info = regions()[scene], SCENES[scene][2]
    sets = [c for c in combinations(rng.sample(pool, len(pool)), n) if not any(y in reg[x]["clash"] or x in reg[y]["clash"] for x, y in combinations(c, 2))]
    top = max(len({info[f][0][0] for f in c}) for c in sets)
    return list(rng.choice([c for c in sets if len({info[f][0][0] for f in c}) == top]))


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 答案）。第 1 關 1 張圖、告訴有幾處；第 2 關 3 張圖、可能有一張沒問題；第 3 關沒有核對清單、要全部找對。"""
    if level == 1:
        s = rng.choice(ORDER)
        plan = [(s, _pick(rng, s, 3, EASY[s]))]
    else:
        counts = rng.choice([(0, 2, 3), (1, 2, 2), (0, 2, 2), (1, 1, 3)] if level == 2 else [(0, 3, 3), (1, 2, 4), (2, 2, 3), (0, 2, 4)])
        plan = [(s, _pick(rng, s, n, tuple(SCENES[s][2]))) for s, n in zip(rng.sample(ORDER, 3), rng.sample(counts, 3))]
    imgs = [{"src": f"/api/sim/qc/{encode(s, f, rng.randbytes(6))}.jpg", "ref": f"/api/sim/qc/ref_{s}.jpg", "name": SCENES[s][0],
             "facts": SCENES[s][1] if level < 3 else []} for s, f in plan]
    pub = {"images": imgs, "cats": [{"code": c, "name": n, "tip": t} for c, n, t in CATS], "marks_max": MARKS_MAX, "level": level}
    if level == 1:
        pub["total"] = len(plan[0][1])
        pub["spec"] = [f"这张图有 {pub['total']} 处失真，全部找出来", "每处选对类型，最多错 1 处", "最多误标 1 处"]
    else:
        pub["spec"] = ["每张图都要有结论：有失真就标出来，没问题就选“可以交付”",
                       "失真最多漏 1 处；产品结构、产品文字和手的问题一处都不能漏" if level == 2 else "失真全部找出来",
                       "最多误标 1 处" if level == 2 else "不能误标", "类型最多选错 1 处" if level == 2 else "类型全部选对"]
        if level == 3:
            pub["strict"] = True
    pub["tips"] = ["主光从左边来，正常的影子都朝右", "背景虚化、金属反光、旋钮朝向不同，都是正常的"]
    return pub, {"images": [{"scene": s, "faults": f} for s, f in plan]}


def ref(truth: dict) -> dict:
    """參考答案（測試和走查用）：每處失真點在判定框中心。"""
    out = []
    for t in truth["images"]:
        marks = []
        for f in t["faults"]:
            x0, y0, x1, y1 = regions()[t["scene"]][f]["box"][0]
            marks.append({"x": round((x0 + x1) / 2, 4), "y": round((y0 + y1) / 2, 4), "cat": SCENES[t["scene"]][2][f][0][0]})
        out.append({"ok": not marks, "marks": marks})
    return {"images": out}


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。"""
    rows, codes = ans.get("images"), {c[0] for c in CATS}
    if not isinstance(rows, list) or len(rows) != len(pub["images"]):
        return None
    out = []
    for r in rows:
        marks = r.get("marks") if isinstance(r, dict) else None
        if not isinstance(marks, list) or len(marks) > MARKS_MAX or not isinstance(r.get("ok"), bool):
            return None
        for m in marks:
            if not isinstance(m, dict) or m.get("cat") not in codes or not all(
                    isinstance(m.get(k), (int, float)) and not isinstance(m.get(k), bool) and math.isfinite(m[k]) and 0 <= m[k] <= 1 for k in "xy"):
                return None
        out.append({"ok": r["ok"], "marks": [{k: m[k] for k in ("x", "y", "cat")} for m in marks]})
    return {"images": out}


def _inside(m: dict, boxes: list) -> bool:
    return any(b[0] - PAD <= m["x"] <= b[2] + PAD and b[1] - PAD * .75 <= m["y"] <= b[3] + PAD * .75 for b in boxes)


def judge(t: dict, row: dict) -> dict:
    """一張圖：found 找到的失真（值＝類型對不對）、missed 漏掉的、wrong 誤標的標記序號（從 1 起）。"""
    info, reg = SCENES[t["scene"]][2], regions()[t["scene"]]
    cand = [[f for f in t["faults"] if _inside(m, reg[f]["box"])] for m in row["marks"]]
    found = {}
    for f in t["faults"]:
        hit = [m["cat"] in info[f][0] for m, c in zip(row["marks"], cand) if f in c and (m["cat"] in info[f][0] or len(c) == 1)]
        if hit:
            found[f] = any(hit)
    return {"found": found, "missed": [f for f in t["faults"] if f not in found], "wrong": [i + 1 for i, c in enumerate(cand) if not c]}


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    strict, many = bool(pub.get("strict")), len(pub["images"]) > 1
    slack = 0 if strict else 1
    res = [judge(t, r) for t, r in zip(truth["images"], a["images"])]
    cat = {c[0]: c[1] for c in CATS}
    at = lambda i: f"图 {i + 1}：" if many else ""  # noqa: E731
    say = lambda i, f: at(i) + SCENES[truth["images"][i]["scene"]][2][f][1]  # noqa: E731
    total = sum(len(t["faults"]) for t in truth["images"])
    missed = [(i, f) for i, r in enumerate(res) for f in r["missed"]]
    key = [(i, f) for i, f in missed if SCENES[truth["images"][i]["scene"]][2][f][2]]
    wrong = [(i, n) for i, r in enumerate(res) for n in r["wrong"]]
    miscat = [(i, f) for i, r in enumerate(res) for f, ok in r["found"].items() if not ok]
    checks = [{"name": "失真找全", "ok": len(missed) <= (slack if many else 0), "hard": True,
               "msg": f"找到 {total - len(missed)} / {total} 处" + ("。漏了：" + "；".join(say(i, f) for i, f in missed) if missed else "")}]
    if many:
        bad = []
        for i, (t, r, j) in enumerate(zip(truth["images"], a["images"], res)):
            if not t["faults"] and not (r["ok"] and not r["marks"]):
                bad.append(f"图 {i + 1} 没有失真，可以交付" + ("" if r["marks"] else "，但你没有给结论"))
            elif t["faults"] and (r["ok"] or not j["found"]):
                bad.append(f"图 {i + 1} 有失真，不能交付")
        checks.append({"name": "交付判断", "ok": not bad, "hard": True, "msg": "；".join(bad) if bad else "每张图能不能交付都判断对了"})
        checks.append({"name": "关键问题没漏", "ok": not key, "hard": True,
                       "msg": "漏了会误导顾客的问题：" + "；".join(say(i, f) for i, f in key) if key else "产品结构、产品文字和手的问题都找到了"})
    checks.append({"name": "没有误标", "ok": len(wrong) <= slack, "hard": True,
                   "msg": "这些标记的位置没有失真：" + "、".join(f"{at(i)}第 {n} 个" for i, n in wrong) if wrong else "标记的位置都有问题"})
    checks.append({"name": "类型判断", "ok": bool(total - len(missed)) and len(miscat) <= slack, "hard": True,
                   "msg": "选错类型：" + "；".join(f"{say(i, f)}，属于“{cat[SCENES[truth['images'][i]['scene']][2][f][0][0]]}”" for i, f in miscat) if miscat
                   else "类型都选对了" if total > len(missed) else "还没有找到失真"})
    n = sum(c["ok"] for c in checks)
    # 講評圖：每處失真的框、是否找到、自己的標記
    reveal = [{"src": p["src"], "marks": [{"x": m["x"], "y": m["y"]} for m in r["marks"]],
               "faults": [{"text": SCENES[t["scene"]][2][f][1], "found": f in j["found"], "boxes": regions()[t["scene"]][f]["box"]} for f in t["faults"]]}
              for p, t, r, j in zip(pub["images"], truth["images"], a["images"], res)]
    return {"passed": n == len(checks), "score": round(100 * n / len(checks)), "checks": checks, "reveal": reveal}
