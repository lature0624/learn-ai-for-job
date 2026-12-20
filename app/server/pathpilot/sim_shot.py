# 用途：M17-12b AI 鏡頭驗收模擬器（B1-4，2026-12-13）：逐幀檢查幾個短鏡頭，標出瑕疵出現在哪裡、屬於哪一類，再決定截取哪一段用，或者整條重做。由 sim_tasks 調用。
#       鏡頭：三個自製 3D 動畫（tools/exam_art/shot_scene.py 渲染、shot_build.py 打包），每種瑕疵另有一套補丁幀，按題目隨機拼到任意一段；閃爍在合成時加。
#       瑕疵在哪幾幀由程序決定，答案確定，不用人工標註。畫面以「一張大圖裝 48 幀」下發，地址是加密編號，前端和抓包都看不出瑕疵位置。
#       作答：{"shots": [{"marks": [{"t": 第幾幀（0 起）, "cat": 類型}], "use": "cut"|"redo"|"", "in": 起始幀, "out": 結束幀（含）}]}。
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import random
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .config import get_settings

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "shot"
W, H, FPS = 480, 270, 10
RAW, N, COLS = 56, 48, 6      # 素材總幀數、每題下發的連續幀數、大圖每行幀數
MARKS_MAX, FAULTS_MAX = 6, 4
NEEDS = (10, 15, 20, 25, 30, 35, 40)    # 成片需要的長度（幀）
CATS = [("flicker", "画面闪烁", "整个画面忽明忽暗"), ("ident", "前后变样", "人物或物体的零件、样子中途变了"), ("clip", "穿模", "两个东西互相穿过去"),
        ("text", "文字乱码", "字变成认不出的笔画"), ("phys", "违反物理", "悬空、自己动、脚不动却在前进")]
KINDS = [c[0] for c in CATS]
GAINS = (.70, 1.22, .82, 1.30, .74, 1.16)       # 閃爍：相鄰幀的亮度倍數
# 場景 → 鏡頭名、分鏡要求、核對清單、瑕疵說明
SCENES = {
    "car": ("玩具车", "小车从左开到右，绕开绿色积木，经过招牌", ["招牌写着“晨风玩具”", "车顶有一大一小两件行李"], {
        "flicker": "画面忽明忽暗", "ident": "车顶的行李不见了", "clip": "小车直接穿过了积木", "text": "招牌上的字变成乱码", "phys": "小车离开桌面，飘在半空"}),
    "robot": ("小机器人", "机器人从左走到右，绕开仙人掌，经过招牌", ["招牌写着“欢迎光临”", "机器人戴黑色礼帽，眼睛是圆的"], {
        "flicker": "画面忽明忽暗", "ident": "黑礼帽变成红尖帽，圆眼睛变成横条", "clip": "机器人直接穿过了仙人掌", "text": "招牌上的字变成乱码", "phys": "腿停住不迈步，身体还在往前滑"}),
    "tea": ("茶叶罐", "茶叶罐在转台上转动，木球落下，弹几下后停住", ["罐身写着“山野茶”", "盖子上是金色圆钮"], {
        "flicker": "画面忽明忽暗", "ident": "盖子上的圆钮变成了扁条", "text": "罐身上的字变成乱码", "phys": "停住的木球自己飘了起来"}),
}
ORDER = list(SCENES)


@lru_cache(maxsize=1)
def index() -> dict:
    """素材索引：場景 → 瑕疵 → {frames: {幀: [大圖位置 x, y, 寬, 高, 貼到畫面的 x, y]}, bad: 瑕疵所在幀, seen: 幀 → 改動像素數}。"""
    d = json.loads((ASSETS / "index.json").read_text())
    return {s: {k: {"frames": {int(f): r for f, r in v["frames"].items()}, "bad": v["bad"], "seen": {int(f): n for f, n in v["seen"].items()}} for k, v in x.items()} for s, x in d.items()}


# ---------------- 鏡頭編號（加密） ----------------

def _key(label: bytes, msg: bytes, n: int) -> bytes:
    k = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return hmac.new(k, b"shot-" + label + msg, hashlib.sha256).digest()[:n]


def encode(scene: str, off: int, faults: list[dict], nonce: bytes) -> str:
    """場景＋起始幀＋瑕疵區間 → 不可讀、長度固定的編號；nonce（6 字節）按題派生。faults＝[{kind, a, b}]（素材幀號，含 a 不含 b）。"""
    raw = bytes([ORDER.index(scene), off] + [x for f in faults for x in (KINDS.index(f["kind"]) + 1, f["a"], f["b"])]).ljust(2 + 3 * FAULTS_MAX, b"\0")
    body = nonce + bytes(a ^ b for a, b in zip(raw, _key(b"enc", nonce, len(raw))))
    return base64.urlsafe_b64encode(body + _key(b"mac", body, 7)).decode()


def decode(key: str) -> tuple[str, int, tuple] | None:
    """編號還原為 (場景, 起始幀, ((瑕疵, a, b)…))；格式或校驗碼不對返回 None。"""
    if not re.fullmatch(r"[\w-]{36}", key or "", re.ASCII):
        return None
    b = base64.urlsafe_b64decode(key)
    body = b[:-7]
    if not hmac.compare_digest(_key(b"mac", body, 7), b[-7:]):
        return None
    raw = bytes(x ^ y for x, y in zip(body[6:], _key(b"enc", body[:6], len(body) - 6)))
    fs = tuple((KINDS[raw[i] - 1], raw[i + 1], raw[i + 2]) for i in range(2, len(raw), 3) if raw[i])
    return ORDER[raw[0]], raw[1], fs


@lru_cache(maxsize=12)
def _sheet(scene: str, off: int, faults: tuple) -> bytes:
    """合成 48 幀大圖：正常幀打底，瑕疵區間貼補丁，閃爍區間改亮度。"""
    idx = index()[scene]
    out = Image.new("RGB", (W * COLS, H * (N // COLS)))
    with Image.open(ASSETS / f"{scene}.jpg") as base:
        cols = base.width // W
        base = base.convert("RGB")
    for i in range(N):
        f = i + off
        out.paste(base.crop((f % cols * W, f // cols * H, (f % cols + 1) * W, (f // cols + 1) * H)), (i % COLS * W, i // COLS * H))
    for kind, a, b in faults:
        if kind == "flicker":
            for k, f in enumerate(range(a, b)):
                at = ((f - off) % COLS * W, (f - off) // COLS * H)
                im = out.crop((*at, at[0] + W, at[1] + H))
                out.paste(im.point([min(255, round(v * GAINS[k % len(GAINS)])) for v in range(256)] * 3), at)
            continue
        with Image.open(ASSETS / f"{scene}_{kind}.webp") as p:
            p = p.convert("RGBA")
        for f in range(max(a, off), min(b, off + N)):
            x, y, w, h, dx, dy = idx[kind]["frames"][f]
            if w:
                im = p.crop((x, y, x + w, y + h))
                out.paste(im, ((f - off) % COLS * W + dx, (f - off) // COLS * H + dy), im)
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def image(key: str) -> bytes | None:
    """鏡頭大圖的 JPEG；編號無效返回 None。"""
    d = decode(key)
    return _sheet(*d) if d else None


# ---------------- 出題 ----------------

def _place(rng: random.Random, scene: str, kinds: list[str], off: int, lens: tuple[int, int]) -> list[dict] | None:
    """給每種瑕疵定區間；互不重疊且相隔至少 4 幀，放不下返回 None。a、b＝貼補丁的素材幀區間，bad＝看得出問題的畫面幀（0–47）。"""
    idx, used, out = index()[scene], [], []
    for k in sorted(kinds, key=lambda k: (k not in ("phys", "clip"), k != "ident")):    # 先放位置固定的，再放到結尾的
        if k in ("phys", "clip"):
            fr = sorted(idx[k]["frames"])
            a, b, bad = fr[0], fr[-1] + 1, (idx[k]["bad"][0], idx[k]["bad"][-1] + 1)
        else:
            n = rng.randint(*lens)
            if k == "ident":        # 變了就不會變回來
                b, a = off + N, off + N - rng.randint(8, 24)
            else:
                a = rng.randint(off + 2, off + N - n - 1)
                b = a + n
            bad = (a, b)
            if k != "flicker" and min(idx[k]["seen"].get(f, 0) for f in range(a, b)) < 120:     # 被擋住、看不清的位置不用
                return None
        # 補丁之間按貼圖範圍避開；閃爍是整幅調亮度，只需避開別的瑕疵看得見的幀
        for k2, a2, b2, bad2 in used:
            x, y = ((bad, bad2) if "flicker" in (k, k2) else ((a, b), (a2, b2)))
            if x[0] < y[1] + 4 and y[0] < x[1] + 4:
                return None
        if bad[0] < off + 2 or bad[1] - bad[0] < 3 or (k != "ident" and bad[1] > off + N):
            return None
        used.append((k, a, b, bad))
        out.append({"kind": k, "a": max(a, off), "b": min(b, off + N), "bad": [bad[0] - off, min(bad[1] - off, N)]})
    return sorted(out, key=lambda f: f["bad"][0])


def runs(faults: list[dict]) -> list[list[int]]:
    """沒有瑕疵的連續幀區間 [起, 止)。"""
    out, p = [], 0
    for f in faults:
        if f["bad"][0] > p:
            out.append([p, f["bad"][0]])
        p = max(p, f["bad"][1])
    return out + ([[p, N]] if p < N else [])


def _shot(rng: random.Random, scene: str, n: int, level: int, want: str) -> dict:
    """抽一個鏡頭：n 處瑕疵，want＝cut（有一段夠用）或 redo（沒有一段夠長）。"""
    lens = {1: (8, 13), 2: (5, 10), 3: (3, 6)}[level]
    pool = [k for k in SCENES[scene][3] if level > 1 or (scene, k) != ("robot", "phys")]
    for k in range(10 ** 6):
        if k % 80 == 0:         # 同一組瑕疵多試幾個位置再換，免得位置固定的穿模很少出現
            kinds = rng.sample(pool, n)
        off = rng.randint(0, RAW - N)
        fs = _place(rng, scene, kinds, off, lens)
        if fs is None:
            continue
        top = max(b - a for a, b in runs(fs))
        ok = [x for x in NEEDS if x <= top - 3] if want == "cut" else [x for x in NEEDS if x >= top + 4][:1]
        if ok:
            return {"scene": scene, "off": off, "faults": fs, "need": rng.choice(ok[-2:]), "use": want}
    raise RuntimeError("素材索引不對，抽不出鏡頭")


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """出題：返回（可下發內容, 答案）。第 1 關 1 個鏡頭、告訴有幾處；第 2 關 3 個鏡頭；第 3 關沒有核對清單、瑕疵更短、要全部找對。"""
    if level == 1:
        shots = [_shot(rng, rng.choice(ORDER), 2, 1, "cut")]
    else:
        counts = rng.choice([(0, 1, 2), (1, 1, 2), (1, 2, 2), (0, 2, 2)] if level == 2 else [(0, 2, 3), (1, 2, 3), (2, 2, 2), (1, 2, 2)])
        want = {0: "cut"}
        rest = [i for i, c in enumerate(counts) if c]
        redo = rng.choice([i for i in rest if counts[i] > 1])
        shots = [_shot(rng, s, c, level, "redo" if i == redo else want.get(c, "cut")) for i, (s, c) in enumerate(zip(rng.sample(ORDER, 3), counts))]
        rng.shuffle(shots)
    pub = {"shots": [{"src": f"/api/sim/shot/{encode(t['scene'], t['off'], t['faults'], rng.randbytes(6))}.jpg", "name": SCENES[t["scene"]][0], "brief": SCENES[t["scene"]][1],
                      "facts": SCENES[t["scene"]][2] if level < 3 else [], "need": t["need"]} for t in shots],
           "cats": [{"code": c, "name": n, "tip": t} for c, n, t in CATS], "frames": N, "fps": FPS, "cols": COLS, "w": W, "h": H, "marks_max": MARKS_MAX, "level": level}
    if level == 1:
        pub["total"] = len(shots[0]["faults"])
        pub["spec"] = [f"这个镜头有 {pub['total']} 处瑕疵，全部标出来", "每处选对类型，最多错 1 处；最多误标 1 处", "截出一段没有瑕疵、长度够用的画面"]
    else:
        pub["spec"] = ["每个镜头都要有结论：有一段够用就截取，没有就重做", "截取的一段不能有瑕疵，长度要够",
                       "瑕疵最多漏 1 处" if level == 2 else "瑕疵全部标出来", "最多误标 1 处，类型最多选错 1 处" if level == 2 else "不能误标，类型全部选对"]
        if level == 3:
            pub["strict"] = True
    pub["tips"] = ["先正常速度看一遍，再慢放或逐帧看人物、文字和物体接触的地方", "人和物体的样子以镜头开头为准", "镜头可以没有瑕疵"][:3 if level > 1 else 2]
    return pub, {"shots": shots}


def ref(truth: dict) -> dict:
    """參考答案（測試和走查用）：標在瑕疵中間，截取最長的一段好畫面。"""
    out = []
    for t in truth["shots"]:
        a, b = max(runs(t["faults"]), key=lambda r: r[1] - r[0])
        out.append({"marks": [{"t": sum(f["bad"]) // 2, "cat": f["kind"]} for f in t["faults"]], "use": t["use"], "in": a, "out": b - 1})
    return {"shots": out}


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。"""
    frame = lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v < N  # noqa: E731
    rows = ans.get("shots")
    if not isinstance(rows, list) or len(rows) != len(pub["shots"]):
        return None
    out = []
    for r in rows:
        marks = r.get("marks") if isinstance(r, dict) else None
        if not isinstance(marks, list) or len(marks) > MARKS_MAX or r.get("use") not in ("", "cut", "redo") or not (frame(r.get("in")) and frame(r.get("out"))):
            return None
        if not all(isinstance(m, dict) and frame(m.get("t")) and m.get("cat") in KINDS for m in marks):
            return None
        out.append({"marks": [{"t": m["t"], "cat": m["cat"]} for m in marks], "use": r["use"], "in": r["in"], "out": r["out"]})
    return {"shots": out}


def judge(t: dict, row: dict) -> dict:
    """一個鏡頭：found 找到的瑕疵序號（值＝類型對不對）、missed 漏掉的、wrong 誤標的標記序號（從 1 起；同一處標到第 3 次起也算，防止亂標）、cut 截取的問題說明（沒問題為空）。"""
    hit = [[i for i, f in enumerate(t["faults"]) if f["bad"][0] - 1 <= m["t"] <= f["bad"][1]] for m in row["marks"]]
    found = {}
    for i, f in enumerate(t["faults"]):
        mine = [m["cat"] == f["kind"] for m, h in zip(row["marks"], hit) if i in h]
        if mine:
            found[i] = any(mine)
    cut = ""
    if row["use"] == "cut":
        n = row["out"] - row["in"] + 1
        # 邊界上多帶 1 幀不算錯
        dirty = [f for f in t["faults"] if row["in"] < f["bad"][1] - 1 and row["out"] > f["bad"][0]]
        if dirty:
            cut = "截取的一段里还有瑕疵：" + "、".join(SCENES[t["scene"]][3][f["kind"]] for f in dirty)
        elif n < t["need"]:
            cut = f"只截了 {max(0, n) / FPS:.1f} 秒，需要 {t['need'] / FPS:.1f} 秒"
    return {"found": found, "missed": [i for i in range(len(t["faults"])) if i not in found], "wrong": [i + 1 for i, h in enumerate(hit) if not h or sum(h == x for x in hit[:i]) > 1], "cut": cut}


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    many, slack = len(pub["shots"]) > 1, 0 if pub.get("strict") else 1
    ts, rows = truth["shots"], a["shots"]
    res = [judge(t, r) for t, r in zip(ts, rows)]
    cat = {c[0]: c[1] for c in CATS}
    at = lambda i: f"镜头 {i + 1}：" if many else ""  # noqa: E731
    sec = lambda f: f"{f['bad'][0] / FPS:.1f}–{f['bad'][1] / FPS:.1f} 秒"  # noqa: E731
    say = lambda i, k: f"{at(i)}{sec(ts[i]['faults'][k])}，{SCENES[ts[i]['scene']][3][ts[i]['faults'][k]['kind']]}"  # noqa: E731
    total = sum(len(t["faults"]) for t in ts)
    missed = [(i, k) for i, r in enumerate(res) for k in r["missed"]]
    miscat = [(i, k) for i, r in enumerate(res) for k, ok in r["found"].items() if not ok]
    wrong = [(i, n) for i, r in enumerate(res) for n in r["wrong"]]
    bad, cuts = [], [at(i) + r["cut"] for i, r in enumerate(res) if r["cut"]]
    for i, (t, r) in enumerate(zip(ts, rows)):
        top = max(y - x for x, y in runs(t["faults"])) / FPS
        if r["use"] != t["use"]:
            bad.append(at(i) + (f"最长的一段好画面有 {top:.1f} 秒，够用，不必重做" if t["use"] == "cut" else f"最长的一段好画面只有 {top:.1f} 秒，不够 {t['need'] / FPS:.1f} 秒，应该重做") + ("" if r["use"] else "；你没有给结论"))
    checks = [
        {"name": "瑕疵找全", "ok": len(missed) <= (slack if many else 0), "hard": True,
         "msg": f"找到 {total - len(missed)} / {total} 处" + ("。漏了：" + "；".join(say(i, k) for i, k in missed) if missed else "")},
        {"name": "能用还是重做", "ok": not bad, "hard": True, "msg": "；".join(bad) if bad else "每个镜头的去留都判断对了" if many else "判断对了"},
        {"name": "截取的范围", "ok": not cuts and any(r["use"] == "cut" for r in rows), "hard": True, "msg": "；".join(cuts) if cuts else "截取的画面没有瑕疵，长度够用" if any(r["use"] == "cut" for r in rows) else "没有截取任何画面"},
        {"name": "没有误标", "ok": len(wrong) <= slack, "hard": True, "msg": "这些标记的位置没有瑕疵，或同一处重复标了太多次：" + "、".join(f"{at(i)}第 {n} 个" for i, n in wrong) if wrong else "标记的位置都有问题" if total > len(missed) else "没有标错位置"},
        {"name": "类型判断", "ok": total > len(missed) and len(miscat) <= slack, "hard": True,
         "msg": "选错类型：" + "；".join(f"{say(i, k)}，属于“{cat[ts[i]['faults'][k]['kind']]}”" for i, k in miscat) if miscat else "类型都选对了" if total > len(missed) else "还没有找到瑕疵"}]
    n = sum(c["ok"] for c in checks)
    # 講評：每個鏡頭的瑕疵區間、代表幀、自己的標記和截取範圍
    reveal = [{"src": p["src"], "name": p["name"], "need": t["need"], "use": t["use"], "mine": {"use": r["use"], "in": r["in"], "out": r["out"], "marks": [m["t"] for m in r["marks"]]},
               "faults": [{"text": SCENES[t["scene"]][3][f["kind"]], "cat": cat[f["kind"]], "found": k in j["found"], "a": f["bad"][0], "b": f["bad"][1], "t": sum(f["bad"]) // 2} for k, f in enumerate(t["faults"])]}
              for p, t, r, j in zip(pub["shots"], ts, rows, res)]
    return {"passed": n == len(checks), "score": round(100 * n / len(checks)), "checks": checks, "shots": reveal}
