# 用途：M17-11③ AI 頁面驗收訓練（G1-3，2026-12-20）：對照需求和組件規則，改好 AI 做的一頁：編造的功能和數字、不統一的按鈕、用錯的組件、漏掉的空白／失敗／長內容狀態、沒有防誤刪。
#       由 sim_tasks 調用，全部由程序判分，不調用模型。和 sim_ui（對比度、點擊區）不重複。前端只負責畫，不判對錯。
# 加錯法：在 FAULTS 加名字、在 _break 寫怎樣弄錯，再讓 _issues 查得出；build 不另外記對錯。
from __future__ import annotations

import random

RADIUS = 12
LAW = {"fact": "页面上的数字都要有依据，需求里没有的不能写", "menu": "需求里的功能一个不少，没有的功能先拿掉", "list": "内容很长时也要看得到全文", "pick": "只能选一个用单选，能选几个用复选；开关只用来打开或关掉一项设置",
       "btns": f"按钮圆角统一 {RADIUS}；一页只有一个实心按钮", "danger": "按钮上写明点了会做什么；怕点错的操作要先问一句，或者给时间撤销", "empty": "没有内容时，说清为什么是空的，并给一个能点的下一步", "error": "加载失败时，说清什么没加载出来，并给重试按钮"}
SCENES = [
    {"app": "街道图书馆", "title": "我的借阅", "data": "每人最多借 {a} 本，这位读者已借 {b} 本", "num": "还能借 {n} 本", "claims": ["98% 的读者推荐", "全市借阅量第一"],
     "feats": ["续借", "预约图书", "到期提醒"], "fakes": ["导出借阅报告", "AI 荐书", "读书排行榜"], "short": ["三国演义", "城南旧事"], "long": ["中国古代建筑史图解：从宫殿到民居（修订版）第一册", "中国古代建筑史图解：从宫殿到民居（修订版）第二册"], "names": "书名要看得到全文，分册写在最后",
     "picks": [("取书地点", ["总馆", "东区分馆", "地铁站书柜"], "radio"), ("提醒方式", ["短信", "微信", "电话"], "check")], "main": "预约图书", "second": "查看规则", "del": "取消预约", "done": "预约已取消",
     "empty": "你还没有借书", "go": "去找一本", "error": "网络断了，借阅记录没有加载出来"},
    {"app": "小区健身房", "title": "我的课程", "data": "这张卡共 {a} 节课，已经上了 {b} 节", "num": "还剩 {n} 节课", "claims": ["会员平均瘦 8 斤", "已有 12 万人加入"],
     "feats": ["约课", "请假", "联系教练"], "fakes": ["直播回放", "积分商城", "体型预测"], "short": ["瑜伽", "动感单车"], "long": ["零基础肩颈放松瑜伽小班课，自带瑜伽垫（周三晚 7 点）", "零基础肩颈放松瑜伽小班课，自带瑜伽垫（周五晚 8 点）"], "names": "课名要看得到全文，上课时间写在最后",
     "picks": [("上课教练", ["王教练", "李教练", "陈教练"], "radio"), ("想练的部位", ["肩颈", "腰腹", "腿"], "check")], "main": "约课", "second": "查看课表", "del": "退掉这节课", "done": "课已退掉",
     "empty": "你还没有约课", "go": "去约第一节", "error": "网络断了，课程没有加载出来"},
    {"app": "楼下驿站", "title": "我的快递", "data": "这个手机号共有 {a} 件快递，已经取走 {b} 件", "num": "还有 {n} 件没取", "claims": ["99.9% 准时送达", "附近最受欢迎的驿站"],
     "feats": ["查取件码", "请人代取", "寄快递"], "fakes": ["快递保险", "驾车导航", "包裹 3D 预览"], "short": ["牙膏", "雨伞"], "long": ["加厚防水旅行收纳袋六件套（深蓝色） 取件码 3-2-1086", "加厚防水旅行收纳袋六件套（深蓝色） 取件码 5-1-2093"], "names": "快递名称要看得到全文，取件码写在最后",
     "picks": [("送货时间", ["上午", "下午", "晚上"], "radio"), ("代取人", ["家人", "邻居", "同事"], "check")], "main": "查取件码", "second": "营业时间", "del": "删除这条记录", "done": "记录已删除",
     "empty": "现在没有要取的快递", "go": "寄一件快递", "error": "网络断了，快递列表没有加载出来"},
]
NAME = {"fact": "顶部数字", "list": "列表", "pick": "选择", "menu": "功能入口", "btns": "两个按钮", "danger": "防止点错", "empty": "没有内容时", "error": "加载失败时"}
VIEW = {"empty": "empty", "error": "error", "list": "long"}      # 要換到哪個狀態才看得清；其餘在正常狀態
FAULTS = {"fact": ("num", "claim"), "list": ("wrap",), "pick": ("comp",), "menu": ("extra", "lost"), "btns": ("radius", "second"), "danger": ("act", "label"), "empty": ("msg", "go"), "error": ("msg", "go")}
EASY = ("extra", "radius", "second", "act", "go")
KINDS = {1: ["menu", "btns", "danger", "empty"], 2: ["fact", "list", "menu", "btns", "danger", "empty", "error"], 3: ["fact", "list", "pick", "menu", "btns", "danger", "empty", "error"]}
N_FAULT, N_CLEAN = {1: 3, 2: 6, 3: 8}, {1: 1, 2: 2, 3: 2}
VAGUE = {"empty": ["暂无数据", "空空如也～"], "error": ["Error 500: null", "出错了"], "danger": ["确定", "好的"]}


# ================ 出題 ================

def _part(kind: str, s: dict, rng: random.Random) -> tuple[dict, dict, str]:
    """一處元素：(可下發的內容和可選項, 正確設定, 需求裡的一句；沒有則空)。"""
    p: dict = {"kind": kind, "name": NAME[kind], "view": VIEW.get(kind, "normal")}
    mix = lambda xs: rng.sample(xs, len(xs))  # noqa: E731
    if kind == "fact":
        a = rng.randint(5, 9)
        b = rng.randint(1, a - 1)
        nums = [s["num"].format(n=n) for n in (a - b, a, a + b)]
        return {**p, "claim": rng.choice(s["claims"]), "opts": {"num": mix(nums), "claim": [True, False]}}, {"num": nums[0], "claim": False}, s["data"].format(a=a, b=b)
    if kind == "list":
        return {**p, "short": s["short"], "long": s["long"], "opts": {"wrap": ["over", "cut", "wrap"]}}, {"wrap": "wrap"}, s["names"]
    if kind == "pick":
        label, items, comp = rng.choice(s["picks"])
        return {**p, "label": label, "items": items, "opts": {"comp": ["radio", "check", "switch"]}}, {"comp": comp}, f"{label}：{'、'.join(items)}，{'只能选一个' if comp == 'radio' else '可以选几个'}"
    if kind == "menu":
        items = mix([*s["feats"], rng.choice(s["fakes"])])
        return {**p, "items": items, "opts": {f"m{i}": [True, False] for i in range(4)}}, {f"m{i}": x in s["feats"] for i, x in enumerate(items)}, f"这一版只做三个功能：{'、'.join(s['feats'])}"
    if kind == "btns":
        return {**p, "main": s["main"], "second": s["second"], "opts": {"radius": [4, RADIUS, 24], "second": ["fill", "line"]}}, {"radius": RADIUS, "second": "line"}, f"最重要的操作是“{s['main']}”"
    if kind == "danger":
        return {**p, "done": s["done"], "opts": {"label": mix([s["del"], *VAGUE[kind]]), "act": ["now", "confirm", "undo"]}}, {"label": s["del"], "act": rng.choice(["confirm", "undo"])}, f"用户可以{s['del']}，要防止点错"
    return {**p, "btn": s["go"] if kind == "empty" else "重试", "opts": {"msg": mix([s[kind], *VAGUE[kind]]), "go": [False, True]}}, {"msg": s[kind], "go": True}, ""


def _break(a: dict, p: dict, good: dict, f: str, rng: random.Random) -> None:
    """按錯法 f 弄錯一處。"""
    if f in ("extra", "lost"):       # 多出需求沒有的，或漏掉需求有的
        k = rng.choice([k for k, v in good.items() if v == (f == "lost")])
        a[k] = not a[k]
    elif f == "act":
        a[f] = "now"
    else:
        a[f] = rng.choice([v for v in p["opts"][f] if v != a[f]])


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關 4 處 3 個問題；第 2 關 7 處 6 個；第 3 關 8 處 8 個；後兩關都有兩處沒問題。"""
    s, kinds = rng.choice(SCENES), KINDS[level]
    made = [_part(k, s, rng) for k in kinds]
    clean_ones = set(rng.sample(range(len(kinds)), N_CLEAN[level]))
    pool = {i: [f for f in FAULTS[k] if level > 1 or f in EASY] for i, k in enumerate(kinds) if i not in clean_ones}
    plan = {i: [rng.choice(fs)] for i, fs in pool.items()}
    for _ in range(N_FAULT[level] - len(plan)):
        i, f = rng.choice([(i, f) for i, fs in pool.items() for f in fs if f not in plan[i]])
        plan[i].append(f)
    init = []
    for i, (p, good, _) in enumerate(made):
        a = dict(good)
        for f in plan.get(i, []):
            _break(a, p, good, f, rng)
        init.append(a)
    pub = {"level": level, "app": s["app"], "title": s["title"], "parts": [p for p, _, _ in made], "brief": [b for _, _, b in made if b], "law": [LAW[k] for k in kinds] if level < 3 else [],
           "told": {1: "有 3 处问题，还有 1 处完全没问题。", 2: "有的地方不止一个问题，也有完全没问题的。", 3: ""}[level], "init": {"parts": init}}
    return pub, {"level": level, "good": [g for _, g, _ in made]}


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


def _issues(p: dict, a: dict, good: dict) -> list[str]:
    """一處元素還有哪些問題。"""
    k, out = p["kind"], []
    if k == "fact":
        if a["num"] != good["num"]:
            out.append(f"“{a['num']}”和需求里的数字对不上，应是“{good['num']}”")
        if a["claim"]:
            out.append(f"“{p['claim']}”没有依据，是 AI 编的")
    elif k == "list" and a["wrap"] != "wrap":
        out.append("名称太长时伸出屏幕，后半截看不到" if a["wrap"] == "over" else "名称太长时被省略，两条看起来一样")
    elif k == "pick" and a["comp"] != good["comp"]:
        out.append(f"{'只能选一个' if good['comp'] == 'radio' else '可以选几个'}，却用了{ {'radio': '单选', 'check': '复选', 'switch': '开关'}[a['comp']] }")
    elif k == "menu":
        for i, x in enumerate(p["items"]):
            if a[f"m{i}"] != good[f"m{i}"]:
                out.append(f"需求里没有“{x}”，是 AI 加的" if a[f"m{i}"] else f"需求里有“{x}”，页面上没有")
    elif k == "btns":
        if a["radius"] != RADIUS:
            out.append(f"圆角是 {a['radius']}，规则是 {RADIUS}")
        if a["second"] == "fill":
            out.append("两个按钮都是实心，看不出先点哪个")
    elif k == "danger":
        if a["label"] != good["label"]:
            out.append(f"按钮只写“{a['label']}”，不知道点了会怎样")
        if a["act"] == "now":
            out.append("一点就生效，点错了没法挽回")
    elif k in ("empty", "error"):
        if a["msg"] != good["msg"]:
            out.append(f"“{a['msg']}”没有说清{'为什么是空的' if k == 'empty' else '什么没加载出来'}")
        if not a["go"]:
            out.append("没有下一步可以点" if k == "empty" else "没有重试按钮，只能退出去")
    return out


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """判分：有問題的都改好、沒問題的沒有動，才過關；參考以外的合格改法也算對。"""
    checks, rows = [], []
    for p, x, y, good in zip(pub["parts"], pub["init"]["parts"], a["parts"], truth["good"]):
        was, left = _issues(p, x, good), _issues(p, y, good)
        moved = not was and x != y
        ok = not left and not moved
        msg = "；".join(left) if left else "改对了" if was else "本来就没问题"
        if moved:
            msg = "这处本来没问题，不用改" + (f"；改完反而：{msg}" if left else "")
        checks.append({"name": p["name"], "ok": ok, "hard": True, "msg": msg})
        rows.append({"part": p, "ok": ok, "was": was, "left": left, "moved": moved, "yours": y, "good": good})
    n = sum(x["ok"] for x in checks)
    return {"passed": n == len(checks), "score": round(100 * n / len(checks)), "checks": checks, "aiui": {"rows": rows}}
