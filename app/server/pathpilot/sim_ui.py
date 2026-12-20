# 用途：M17-11③ 界面把關訓練（G0-4，2026-12-20）：AI 做好一頁手機界面，用戶用灰階、大字、點擊區三種檢查方式找問題，改顏色、大小、間距和文字，只改有問題的地方。
#       由 sim_tasks 調用，全部由程序判分，不調用模型；對比度按 WCAG 2 的公式計算，前端 utils/simUi.js 有同一套算法（改一邊要同時改另一邊，sim-ui.test.mjs 逐項比對）。
# 加錯法：在 FAULTS 加名字、在 _break 寫怎樣弄錯，再讓 _issues 查得出；build 不另外記對錯。
from __future__ import annotations

import random

TAP, GAP = 44, 8                       # 本題客戶的要求；WCAG 2.2 AA 的下限是 24，另有例外
GRAYS = ["#C2C2C2", "#9A9A9A", "#868686", "#6B6B6B", "#333333"]
BLUES = ["#9CC9F5", "#5AA7EE", "#2F80D0", "#1B64B0", "#0D3F75"]
INKS = ["#FFFFFF", "#F3E3C3", "#5C6670", "#111111"]
BRANDS = ["#FFB020", "#2FBF71", "#35B8E0", "#1F5FBF", "#A3243B"]      # 前三種要配深色字，後兩種要配白字
PHOTOS = [("#33444F", "#DCE9F2"), ("#4A3A2C", "#F2E3CC"), ("#2E4A38", "#E4EFD8")]   # 照片最暗處、最亮處
SHADES, HS, LINK_HS, BOXES, GAPS = [0, 25, 50, 70], [32, 40, 44, 52], [20, 32, 44, 48], [24, 32, 44, 52], [0, 4, 8, 16]
CUES, ERRS = ("color", "big", "text"), ("red", "shake", "tip")
LAW = ["普通文字和背景的对比度至少 4.5:1；24px 以上的大字至少 3:1", "输入框的边框和背景至少 3:1，看得出在哪里填", "文字压在照片上，最亮和最暗的地方都要达标",
       f"能点的地方至少 {TAP}×{TAP}，相邻两个至少隔 {GAP}", "不能只靠颜色表达意思", "图标按钮要有读屏能念的名称，说清楚点了会怎样", "系统字号调大后，按钮上的字不能被切掉"]
SCENES = [
    {"app": "社区医院", "title": "明天的预约", "note": "请提前 15 分钟到 2 楼签到", "hero": "秋冬流感疫苗开约", "field": "手机号", "tip": "手机号少了 1 位", "states": [["内科", "已确认"], ["验血", "等待付款"]],
     "item": "内科 上午 9:30", "edit": "修改预约时间", "name": "取消这个预约", "main": "确认预约并支付 25 元挂号费", "link": "联系护士站"},
    {"app": "街角面馆", "title": "您的订单", "note": "预计 35 分钟送到，下雨可能晚一点", "hero": "新到手工牛肉面", "field": "门牌号", "tip": "还没有填门牌号", "states": [["牛肉面", "正在做"], ["酸梅汤", "已售完"]],
     "item": "牛肉面 × 2", "edit": "修改牛肉面的数量", "name": "从订单里删掉牛肉面", "main": "提交订单并支付 68 元餐费", "link": "联系店家"},
    {"app": "小区物业", "title": "本月电费", "note": "每月 20 日前交，逾期会短信提醒", "hero": "楼顶花园本周开放", "field": "户号", "tip": "户号应为 10 位数字", "states": [["11 月", "已交"], ["12 月", "还没交"]],
     "item": "12 月账单", "edit": "给 12 月账单加备注", "name": "删除 12 月账单提醒", "main": "确认户号并支付 126 元电费", "link": "联系物业"},
]
NAME = {"title": "页面标题", "note": "说明小字", "hero": "照片上的大字", "field": "输入框", "status": "状态标记", "icons": "图标按钮", "main": "主按钮", "link": "文字链接"}
FAULTS = {"title": ["fg"], "note": ["fg"], "hero": ["shade"], "field": ["line", "err"], "status": ["cue"], "icons": ["box", "gap", "name"], "main": ["fg", "h", "grow"], "link": ["fg", "h"]}
EASY = {"fg", "h", "cue"}
KINDS = {1: ["title", "note", "status", "main"], 2: ["title", "note", "field", "status", "icons", "main", "link"], 3: ["hero", "title", "note", "field", "status", "icons", "main", "link"]}
N_FAULT, N_CLEAN = {1: 3, 2: 6, 3: 8}, {1: 1, 2: 2, 3: 2}


# ================ 對比度 ================

def _rgb(c: str) -> list[int]:
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


def _lum(c) -> float:
    """相對亮度（WCAG 2）。"""
    r, g, b = ((v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4) for v in (x / 255 for x in (_rgb(c) if isinstance(c, str) else c)))
    return .2126 * r + .7152 * g + .0722 * b


def ratio(a, b) -> float:
    """兩個顏色的對比度，1–21。"""
    x, y = sorted((_lum(a), _lum(b)))
    return (y + .05) / (x + .05)


def ratios(p: dict, a: dict, page: str) -> list[tuple[float, float]]:
    """一處元素的 [(對比度, 下限)]；沒有對比度要求的返回空。"""
    k = p["kind"]
    if k == "hero":
        return [(ratio(a["fg"], [v * (100 - a["shade"]) / 100 for v in _rgb(c)]), 3) for c in p["photo"]]
    if k in ("title", "note", "link"):
        return [(ratio(a["fg"], page), 3 if k == "title" else 4.5)]
    if k == "main":
        return [(ratio(a["fg"], p["bg"]), 4.5)]
    return [(ratio(a["line"], page), 3)] if k == "field" else []


# ================ 出題 ================

def _part(kind: str, s: dict, brand: str, photo: tuple, page: str, rng: random.Random) -> tuple[dict, dict]:
    """一處元素：(可下發的內容和可選項, 正確設定)。"""
    ok = lambda cs, bg, need: [c for c in cs if ratio(c, bg) >= need]  # noqa: E731
    p: dict = {"kind": kind, "name": NAME[kind]}
    if kind in ("title", "note"):
        return {**p, "text": s[kind], "opts": {"fg": GRAYS}}, {"fg": rng.choice(ok(GRAYS, page, 3 if kind == "title" else 4.5)[:2])}
    if kind == "hero":
        return {**p, "text": s["hero"], "photo": list(photo), "opts": {"fg": ["#FFFFFF", "#111111"], "shade": SHADES}}, {"fg": "#FFFFFF", "shade": rng.choice([50, 70])}
    if kind == "field":
        return {**p, "text": s["field"], "tip": s["tip"], "opts": {"line": GRAYS, "err": list(ERRS)}}, {"line": rng.choice(ok(GRAYS, page, 3)[:2]), "err": "tip"}
    if kind == "status":
        return {**p, "states": s["states"], "opts": {"cue": list(CUES)}}, {"cue": "text"}
    if kind == "icons":
        names = [s["name"], "按钮", "trash_02.png", "红色图标"]
        rng.shuffle(names)
        return {**p, "text": s["item"], "edit": s["edit"], "opts": {"box": BOXES, "gap": GAPS, "name": names}}, {"box": rng.choice([44, 52]), "gap": rng.choice([8, 16]), "name": s["name"]}
    if kind == "main":
        return {**p, "text": s["main"], "bg": brand, "opts": {"fg": INKS, "h": HS, "grow": [False, True]}}, {"fg": ok(INKS, brand, 4.5)[0], "h": rng.choice([44, 52]), "grow": True}
    return {**p, "text": s["link"], "opts": {"fg": BLUES, "h": LINK_HS}}, {"fg": rng.choice(ok(BLUES, page, 4.5)), "h": rng.choice([44, 48])}


def _break(a: dict, p: dict, f: str, page: str, level: int, rng: random.Random) -> None:
    """按錯法 f 弄錯一處；第 2 關起錯得更接近合格線。"""
    if f in ("fg", "line"):
        bad = [c for c in p["opts"][f] if any(r < need for r, need in ratios(p, {**a, f: c}, page))]
        a[f] = rng.choice(bad if level == 1 else sorted(bad, key=lambda c: -ratio(c, p.get("bg", page)))[:2])
    elif f in ("h", "box"):
        a[f] = rng.choice([v for v in p["opts"][f] if v < TAP])
    elif f == "gap":
        a[f] = rng.choice([0, 4])
    elif f == "shade":
        a[f] = rng.choice([0, 25])
    elif f == "name":
        a[f] = rng.choice([x for x in p["opts"]["name"] if x != a["name"]])
    elif f == "grow":
        a[f] = False
    else:
        a[f] = rng.choice(["color", "big"] if f == "cue" else ["red", "shake"])


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關 4 處 3 個問題；第 2 關 7 處 6 個；第 3 關 8 處 8 個；後兩關都有兩處沒問題。"""
    s, page = rng.choice(SCENES), rng.choice(["#FFFFFF", "#F6F3EC"])
    brand, photo, kinds = rng.choice(BRANDS), rng.choice(PHOTOS), KINDS[level]
    made = [_part(k, s, brand, photo, page, rng) for k in kinds]
    clean_ones = set(rng.sample(range(len(kinds)), N_CLEAN[level]))
    pool = {i: [f for f in FAULTS[k] if level > 1 or f in EASY] for i, k in enumerate(kinds) if i not in clean_ones}
    plan = {i: [rng.choice(fs)] for i, fs in pool.items()}
    for _ in range(N_FAULT[level] - len(plan)):
        i, f = rng.choice([(i, f) for i, fs in pool.items() for f in fs if f not in plan[i]])
        plan[i].append(f)
    init = []
    for i, (p, good) in enumerate(made):
        a = dict(good)
        for f in plan.get(i, []):
            _break(a, p, f, page, level, rng)
        init.append(a)
    pub = {"level": level, "app": s["app"], "page": page, "parts": [p for p, _ in made], "law": LAW if level == 2 else [LAW[i] for i in (0, 3, 4)] if level == 1 else [],
           "told": {1: "这一页有 3 处问题，还有 1 处完全没问题。", 2: "有的地方不止一个问题，也有完全没问题的。", 3: ""}[level], "init": {"parts": init}}
    return pub, {"level": level, "good": [g for _, g in made]}


# ================ 判分 ================

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答：每個設定都必須是題目給的選項，否則返回 None。"""
    ps = ans.get("parts") if isinstance(ans, dict) else None
    if not isinstance(ps, list) or len(ps) != len(pub["parts"]):
        return None
    out = []
    for a, p in zip(ps, pub["parts"]):
        if not isinstance(a, dict) or any(not any(type(a.get(k)) is type(v) and a[k] == v for v in vs) for k, vs in p["opts"].items()):
            return None
        out.append({k: a[k] for k in p["opts"]})
    return {"parts": out}


def ref(pub: dict, truth: dict) -> dict:
    """參考作答。"""
    return {"parts": truth["good"]}


def show(r: float) -> str:
    """對比度顯示：捨去到兩位，避免 4.499 顯示成 4.5。"""
    return f"{int(r * 100 + 1e-9) / 100:g}:1"


def _issues(p: dict, a: dict, page: str) -> list[str]:
    """一處元素還有哪些問題。"""
    out, k = [], p["kind"]
    low = [(r, need) for r, need in ratios(p, a, page) if r < need]
    if low:
        r, need = min(low)
        out.append({"hero": f"照片上有的地方看不清字，最低只有 {show(r)}，要 {need}:1", "field": f"边框太浅，只有 {show(r)}，要 {need}:1"}.get(k, f"文字看不清，对比度只有 {show(r)}，要 {need}:1"))
    if a.get("h", TAP) < TAP:
        out.append(f"点击区只有 {a['h']} 高，要 {TAP}")
    if k == "main" and not a["grow"]:
        out.append("高度写死了，系统字号调大后字会被切掉")
    if k == "icons":
        if a["box"] < TAP:
            out.append(f"点击区只有 {a['box']}×{a['box']}，要 {TAP}×{TAP}")
        if a["gap"] < GAP:
            out.append(f"两个按钮只隔 {a['gap']}，容易按错，要 {GAP}")
        if a["name"] in ("按钮", "trash_02.png", "红色图标"):
            out.append(f"读屏会念“{a['name']}”，听的人不知道点了会怎样")
    if k == "status" and a["cue"] != "text":
        out.append("只靠颜色区分，分不清颜色的人看不出状态")
    if k == "field" and a["err"] != "tip":
        out.append("填错时没有文字说明，不知道错在哪里")
    return out


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """判分：有問題的都改好、沒問題的沒有動，才過關；參考以外的合格改法也算對。"""
    checks, rows = [], []
    for p, x, y, good in zip(pub["parts"], pub["init"]["parts"], a["parts"], truth["good"]):
        was, left = _issues(p, x, pub["page"]), _issues(p, y, pub["page"])
        moved = not was and x != y
        ok = not left and not moved
        msg = "；".join(left) if left else "改对了" if was else "本来就没问题"
        if moved:
            msg = "这处本来没问题，不用改" + (f"；改完反而：{msg}" if left else "")
        checks.append({"name": p["name"], "ok": ok, "hard": True, "msg": msg})
        rows.append({"part": p, "ok": ok, "was": was, "left": left, "moved": moved, "yours": y, "good": good})
    n = sum(x["ok"] for x in checks)
    return {"passed": n == len(checks), "score": round(100 * n / len(checks)), "checks": checks, "ui": {"page": pub["page"], "rows": rows}}
