# 用途：M17-12b 一鍵成片把關模擬器（B1-2 AI 剪輯、字幕、配音提效，2026-12-14）：按客戶要求選好設定，AI 配音、上字幕、配畫面一次出片，
#       再逐句把關：聽出讀錯字、數字讀法不對、停頓斷錯的配音，選對朗讀標註重做；改錯字和斷錯行的字幕；換掉對不上或不夠長的畫面；調語速做到客戶要的時長。由 sim_tasks 調用，全部由程序判分。
#       沒有真的調用模型：配音是事先合成的固定音檔（tools/exam_art/dub_build.py），讀錯由同音字或拼接造成，答案確定；聲音地址是加密編號，看不出哪段有問題。產品和線稿沿用 sim_story。
# 作答：{set:{項:編號}, speed 語速, dub:[每句重做用的標註編號，""＝保留 AI 原來的], sub:[每句字幕編號], pic:[每句畫面編號]}
from __future__ import annotations

import base64
import hmac
import json
import math
import random
import re
from functools import lru_cache
from pathlib import Path

from .dub_text import LINES
from .sim_caption import _key
from .sim_story import NAMES, PRODUCTS, _opts, best_frame, index

ASSETS = Path(__file__).resolve().parent / "cited_data" / "assets" / "dub"
PIC_RULE = {"top": 4, "bottom": 14, "right": 4, "left": 4}
SPEEDS = [0.8, 0.9, 1.0, 1.1, 1.25, 1.4]
GAP = .3                    # 兩句之間留的空（秒）
PRODS, CELLS = list(LINES), ["hook", "show", "onehand", "wind", "dry", "light", "size", "warm", "leak", "open", "wash", "fit", "clamp", "touch", "wire", "bend", "wide", "cta"]
VOICE = ["女声", "男声"]
SETS = [["ratio", "画面比例"], ["sub", "字幕文字"], ["voice", "配音声音"], ["music", "背景音乐"]]
KIND = {"mis": "多音字读错", "num": "数字读法不对", "pause": "停顿断错", "typo": "有错字", "cut": "断行断错", "off": "画面和台词对不上", "short": "素材不够长"}


@lru_cache(maxsize=1)
def secs() -> dict:
    """每段配音的秒數：{產品_句_讀法_聲音: 秒}。"""
    return json.loads((ASSETS / "index.json").read_text())


# ---------------- 聲音 ----------------

def encode(prod: str, cell: str, var: int, voice: int, nonce: bytes) -> str:
    """哪一段聲音 → 不可讀的編號；nonce（6 字節）按題派生，同一段聲音每次編號不同。"""
    raw = bytes([PRODS.index(prod), CELLS.index(cell), var, voice, 0])
    body = nonce + bytes(a ^ b for a, b in zip(raw, _key(b"dub-enc", nonce, 5)))
    return base64.urlsafe_b64encode(body + _key(b"dub-mac", body, 7)).decode()


def audio(key: str) -> bytes | None:
    """按加密編號返回配音 mp3；無效返回 None。"""
    if not re.fullmatch(r"[\w-]{24}", key or "", re.ASCII):
        return None
    b = base64.urlsafe_b64decode(key)
    if not hmac.compare_digest(_key(b"dub-mac", b[:11], 7), b[11:]):
        return None
    p, c, n, v, _ = (x ^ y for x, y in zip(b[6:11], _key(b"dub-enc", b[:6], 5)))
    return (ASSETS / f"{PRODS[p]}_{CELLS[c]}_{n}_{v}.mp3").read_bytes()


# ---------------- 出題 ----------------

def _half(v: float, up: bool) -> float:
    return (math.ceil if up else math.floor)(v * 2) / 2


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關設定和畫面已配好，只查配音和字幕；第 3 關問題更多，不顯示定稿文案和每句秒數。"""
    prod = rng.choice(PRODS)
    d, ls, art = PRODUCTS[prod], LINES[prod], index()
    tops = rng.sample(list(d["topics"]), 3)
    cells = ["hook", "show", *tops, "cta"]
    voice = rng.randrange(2)
    len_of = lambda i, n, v: secs()[f"{prod}_{cells[i]}_{n}_{v}"]  # noqa: E731
    nf = {1: 2, 2: 2, 3: 3}[level]      # 配音、字幕各錯幾句；畫面 1 句對不上、1～2 句不夠長

    # ---- 語速：只有一檔能做到客戶要的時長 ----
    speed = 1.0 if level == 1 else rng.choice([.9, 1.1, 1.25])
    total = lambda s: sum(len_of(i, 0, voice) / s + GAP for i in range(6))  # noqa: E731
    low, cap = _half(total(speed) - .6, False), _half(total(speed) + .6, True)

    # ---- 哪幾句有問題：配音至少一句讀錯、一句停頓斷錯 ----
    kinds = [[k[0] for k in ls[c]["bads"]] for c in cells]
    while True:
        pick = {i: rng.randrange(2) for i in rng.sample(range(6), nf)}
        ks = [kinds[i][n] for i, n in pick.items()]
        if "pause" in ks and any(k != "pause" for k in ks):
            break
    ai_dub = [pick[i] + 1 if i in pick else 0 for i in range(6)]
    bad_sub = rng.sample(range(6), nf)
    ai_sub = ["good"] * 6
    for n, i in enumerate(bad_sub):
        ai_sub[i] = "cut" if n == 0 else rng.choice(["typo0", "typo1"])
    ai_pic = ["good"] * 6
    if level > 1:
        for n, i in enumerate(rng.sample(range(6), nf)):
            ai_pic[i] = "off0" if n == 0 else "short"

    t = {"prod": prod, "cells": cells, "voice": voice, "speed": speed, "ai_dub": ai_dub, "dub": [], "sub": [], "pic": [], "set": {}}
    key = lambda c, n: [encode(prod, c, n, v, rng.randbytes(6)) for v in (0, 1)]  # noqa: E731
    pics = {c: {"text": x[0], "img": art[x[2]]["f"], "cell": best_frame(PIC_RULE, art[x[2]]["key"])} for c, x in
            [(k, d[k]) for k in ("hook", "show", "cta")] + [(k, v[6:9]) for k, v in d["topics"].items()]}
    rows, init = [], {"set": {}, "speed": 1.0, "dub": [""] * 6, "sub": [], "pic": []}
    for i, c in enumerate(cells):
        x, sec = ls[c], lambda n: [len_of(i, n, v) for v in (0, 1)]  # noqa: B023,E731
        dub, ans = _opts(rng, [({"mark": m, "src": key(c, n), "sec": sec(n)}, n) for n, m in enumerate([x["good"][0], x["bads"][0][1], x["bads"][1][1]])], f"d{i}")
        t["dub"].append(ans)
        sub, ans = _opts(rng, [({"text": s}, k) for k, s in (("good", x["text"].replace("，", "\n")), ("typo0", x["typo"][0].replace("，", "\n")), ("typo1", x["typo"][1].replace("，", "\n")), ("cut", x["cut"].replace("/", "\n")))], f"s{i}")
        t["sub"].append(ans)
        init["sub"].append(next(k for k, v in ans.items() if v == ai_sub[i]))
        need = len_of(i, 0, voice) / speed + GAP
        others = rng.sample([k for k in pics if k != c], 2)
        long = lambda: _half(need + rng.uniform(.4, 2.2), True)  # noqa: B023,E731
        clip, ans = _opts(rng, [({**pics[p], "sec": s}, k) for k, p, s in (("good", c, long()), ("short", c, _half(need * rng.uniform(.5, .7), False)), ("off0", others[0], long()), ("off1", others[1], long()))], f"p{i}")
        t["pic"].append(ans)
        init["pic"].append(next(k for k, v in ans.items() if v == ai_pic[i]))
        rows.append({"name": NAMES[i], "ai": {"src": key(c, ai_dub[i]), "sec": sec(ai_dub[i])}, "dub": dub, "sub": sub, "pic": clip})

    # ---- 設定 ----
    other = VOICE[1 - voice]
    opt = {"ratio": [("9:16 竖屏", "ok", 0), ("16:9 横屏", "bad", 0), ("1:1 方形", "bad", 0)],
           "sub": [("简体中文", "ok", 0), ("繁体中文", "bad", 0), ("英文", "bad", 0)],
           "voice": [(f"{VOICE[voice]}，授权说明：可用于商业视频", "ok", voice), (f"{other}，授权说明：可用于商业视频", "bad", 1 - voice), (f"{VOICE[voice]}，授权说明：仅限个人学习", "lic", voice), (f"从一位主播的视频里克隆的{VOICE[voice]}，很受欢迎", "lic", voice)],
           "music": [("轻快，来自平台的商用曲库", "ok", 0), ("最近很火的流行歌，从别人的视频里录下来的", "lic", 0), ("轻快，网上下载的，写着“禁止商用”", "lic", 0)]}
    sets = []
    for sid, name in SETS:
        rw, ans = _opts(rng, [({"text": a, **({"v": v} if sid == "voice" else {})}, k) for a, k, v in opt[sid]], sid[0])
        t["set"][sid] = ans
        init["set"][sid] = next(k for k, v in ans.items() if v == "ok") if level == 1 else ""
        sets.append({"id": sid, "name": name, "opts": rw})
    pub = {"level": level, "edit": ["dub", "sub"] if level == 1 else ["set", "dub", "sub", "pic", "speed"], "name": d["name"], "sets": sets, "speeds": SPEEDS, "gap": GAP, "low": low, "cap": cap,
           "facts": [list(v[1]) for v in d["topics"].values()], "script": [ls[c]["text"] for c in cells] if level < 3 else [], "rows": rows, "init": init}
    base = ["配音：字音和数字读法正确，停顿断在意思完整的地方", "字幕：没有错字，换行不把一个词拆开"]
    if level == 1:
        pub["spec"] = [*base, "这条片子有 2 句配音、2 条字幕要改；没问题的配音不用重做", "上面每一项都必须达标"]
        return pub, t
    pub["brief"] = (f"帮我用一键成片做一条{d['name']}的带货短片，发在竖屏短视频平台上，{low:g}～{cap:g} 秒。配音用{VOICE[voice]}，字幕用简体中文。"
                    "这是商业视频，声音和音乐都要有商用授权。文案我已经定稿，一个字都不要改。")
    pub["spec"] = ["设定和客户说的一致；声音、音乐都能商用", *base, "画面：和这一句台词说的是同一件事，素材长度够这一句用", f"总时长 {low:g}～{cap:g} 秒（每句之间留 {GAP:g} 秒），用语速来调",
                   "没问题的配音不用重做", "字幕断行、素材长度、多余的重做这三项，最多一项不达标；其余必须做到" if level == 2 else "上面每一项都必须达标"]
    if level == 3:
        pub["strict"] = True
    return pub, t


# ---------------- 判分 ----------------

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。本關不能改的項目用預設值。"""
    st, n = ans.get("set"), len(pub["rows"])
    has = lambda v, opts, blank=False: isinstance(v, str) and (blank and v == "" or any(o["id"] == v for o in opts))  # noqa: E731
    if not (isinstance(st, dict) and all(has(st.get(s["id"]), s["opts"], True) for s in pub["sets"])):
        return None
    if isinstance(ans.get("speed"), bool) or ans.get("speed") not in SPEEDS:
        return None
    for k in ("dub", "sub", "pic"):
        v = ans.get(k)
        if not (isinstance(v, list) and len(v) == n and all(has(x, r[k], k == "dub") for x, r in zip(v, pub["rows"]))):
            return None
    a = {"set": {s["id"]: st[s["id"]] for s in pub["sets"]}, "speed": ans["speed"], **{k: list(ans[k]) for k in ("dub", "sub", "pic")}}
    if pub["level"] == 1:
        a.update({k: pub["init"][k] for k in ("set", "speed", "pic")})
    return a


def cell_secs(pub: dict, a: dict) -> list[float]:
    """每句在片子裡占多少秒；與前端 simDub.cellSecs 一致。"""
    v = next((o["v"] for s in pub["sets"] if s["id"] == "voice" for o in s["opts"] if o["id"] == a["set"]["voice"]), 0)
    return [(next((o["sec"] for o in r["dub"] if o["id"] == i), None) or r["ai"]["sec"])[v] / a["speed"] + pub["gap"] for r, i in zip(pub["rows"], a["dub"])]


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。"""
    checks, full = [], pub["level"] > 1

    def add(name: str, bad: list[str], good: str, hard: bool = True) -> None:
        checks.append({"name": name, "ok": not bad, "hard": hard, "msg": "；".join(bad) or good})
    ls = [LINES[t["prod"]][c] for c in t["cells"]]
    ai = t["ai_dub"]
    dub = [t["dub"][i][x] if x else ai[i] for i, x in enumerate(a["dub"])]
    sub, pic = [t["sub"][i][x] for i, x in enumerate(a["sub"])], [t["pic"][i][x] for i, x in enumerate(a["pic"])]
    bads = [ls[i]["bads"][n - 1] if n else None for i, n in enumerate(dub)]
    text = {o["id"]: o for r in pub["rows"] for k in ("dub", "sub", "pic") for o in r[k]}
    sec = cell_secs(pub, a)
    if full:
        bad, lic = [], []
        for s in pub["sets"]:
            k = t["set"][s["id"]].get(a["set"][s["id"]])
            now = next((o["text"] for o in s["opts"] if o["id"] == a["set"][s["id"]]), "")
            if k is None:
                bad.append(f"{s['name']}：还没有选")
            elif k == "bad":
                bad.append(f"{s['name']}选了“{now}”，和客户说的不一样")
            elif k == "lic":
                lic.append(f"{s['name']}选了“{now}”，不能用在商业视频里")
        add("设定符合要求", bad, "比例、字幕文字、声音和音乐都按客户说的选了")
        add("声音和音乐可以商用", lic, "没有用未经授权的声音和音乐")
    add("读音正确", [f"{NAMES[i]}：{b[3]}" for i, b in enumerate(bads) if b and b[0] != "pause"], "字音和数字读法都对")
    add("停顿自然", [f"{NAMES[i]}：{b[3]}" for i, b in enumerate(bads) if b and b[0] == "pause"], "停顿都断在意思完整的地方")
    add("字幕没有错字", [f"{NAMES[i]}：“{text[a['sub'][i]]['text'].replace(chr(10), '，')}”，定稿是“{ls[i]['text']}”" for i, k in enumerate(sub) if k.startswith("typo")], "字幕和定稿文案一致")
    add("字幕断行", [f"{NAMES[i]}的字幕把一个词拆成了两行" for i, k in enumerate(sub) if k == "cut"], "换行都断在意思完整的地方", pub["level"] == 1)
    if full:
        add("画面对得上台词", [f"{NAMES[i]}说“{ls[i]['text']}”，画面却是“{text[a['pic'][i]]['text']}”" for i, k in enumerate(pic) if k.startswith("off")], "六句台词都配对了画面")
        add("素材长度够用", [f"{NAMES[i]}要 {s:.1f} 秒，素材只有 {text[x]['sec']:g} 秒，后面会黑屏" for i, (x, s) in enumerate(zip(a["pic"], sec)) if text[x]["sec"] + .01 < s], "每一句的画面都够长", False)
        tot = sum(sec)
        add("总时长", [] if pub["low"] <= round(tot, 2) <= pub["cap"] else [f"一共 {tot:.1f} 秒，要求 {pub['low']:g}～{pub['cap']:g} 秒"], f"一共 {tot:.1f} 秒")
    add("没有多余的重做", [f"{NAMES[i]}原来的配音没有问题，不用重做" for i, x in enumerate(a["dub"]) if x and not ai[i]], "没问题的配音都保留了", pub["level"] == 1)
    n, soft = sum(c["ok"] for c in checks), sum(not c["ok"] for c in checks if not c["hard"])
    passed = all(c["ok"] for c in checks if c["hard"]) and soft <= (1 if pub["level"] == 2 else 0)

    # ---- 講評：有問題的和改過的逐處列出，配音可以再聽 ----
    rows, v = [], t["voice"]
    for i, r in enumerate(pub["rows"]):
        good = {k: next(o for o in r[k] if t[k][i][o["id"]] == g) for k, g in (("dub", 0), ("sub", "good"), ("pic", "good"))}
        if ai[i] or dub[i] or a["dub"][i]:
            b = ls[i]["bads"][ai[i] - 1] if ai[i] else None
            mine = text.get(a["dub"][i])
            rows.append({"name": NAMES[i], "what": "配音", "ok": not dub[i], "why": f"{KIND[b[0]]}：{b[3]}" if b else "原来的配音没有问题", "old": {"text": "AI 原来的读法", "src": r["ai"]["src"][v]},
                         "mine": {"text": mine["mark"], "src": mine["src"][v]} if mine else None, "ref": {"text": good["dub"]["mark"], "src": good["dub"]["src"][v]} if dub[i] else None})
        for k, what, now in (("sub", "字幕", sub[i]), ("pic", "画面", pic[i])):
            was = t[k][i][pub["init"][k][i]]
            if was == now == "good":
                continue
            item = lambda o: {"text": o["text"].replace("\n", " / ")} if k == "sub" else {"text": f"{o['text']}（{o['sec']:g} 秒）", "img": o["img"], "cell": o["cell"]}  # noqa: B023,E731
            kind = lambda x: KIND.get(x.rstrip("01"), "")  # noqa: E731
            rows.append({"name": NAMES[i], "what": what, "ok": now == "good", "why": kind(was) or "原来的没有问题", "old": item(text[pub["init"][k][i]]),
                         "mine": item(text[a[k][i]]) if a[k][i] != pub["init"][k][i] else None, "ref": item(good[k]) if now != "good" else None})
    return {"passed": passed, "score": round(100 * n / len(checks)), "checks": checks, "dub": {"rows": rows}}


# ---------------- 參考答案 ----------------

def ref(pub: dict, t: dict) -> dict:
    """參考做法：測試和走查用。"""
    at = lambda m, g: next(i for i, k in m.items() if k == g)  # noqa: E731
    return {"set": {s: at(m, "ok") for s, m in t["set"].items()}, "speed": t["speed"], "dub": [at(m, 0) if b else "" for m, b in zip(t["dub"], t["ai_dub"])],
            "sub": [at(m, "good") for m in t["sub"]], "pic": [at(m, "good") for m in t["pic"]]}
