# 用途：路線 G「AI 協同 UI／UX」現場上機題（2026-12-20，M17-11 ④）：G0-1～G1-4 每項 3 個場景，沿用 live_task 的作答、上傳和評審流程。
#       ① 需求和數據按作答 id 派生（params 只有材料編號 no，題面和參考答案都由 no 重算），每次作答不同；產品和人物全部虛構（G1-1 第 3 題走查真實的公開網站）。
#       ② 考生用自己的設計工具當場做完並連續錄屏，可以用 AI；評審由管理員做，參考答案只給評審員。畫得好不好由評審看，參考答案只管算得出的部分。
#       ③ 參考答案由程序算出；tests/test_route_g.py 按題面文字另外重算一遍核對。
#       侷限：錄屏不能證明操作的是本人，只能靠挑戰碼、本次材料和人工評審降低風險。
#       改已有題面會同時改變已交卷作答的題面和參考答案（都是重算的），要改請另加新題。
# 用法：cd app/server && .venv/bin/python -m pathpilot.live_ui   （冪等建題並直接上架）
from __future__ import annotations

import math
import statistics
from typing import Callable

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import live_task
from .live_data import _csv
from .live_soft import ACTOR, SOFT_LIMIT_SEC, SOFT_RUBRIC, _lines, _no, _rng
from .live_task import LiveTask
from .sim_ui import ratio

SKILLS = ("G0-1", "G0-2", "G0-3", "G0-4", "G1-1", "G1-2", "G1-3", "G1-4")
NOTICE = "先过一道选择题，再做上机题：当场拿到需求，用自己的电脑和设计工具做完并录屏，限时 2 小时。可以用 AI，但结果要自己核对"
UI_RULES = (
    "可以先做好、核对好再录；录像里要把关键步骤重做一遍，并展示成品，只交一段连续视频，1–10 分钟，不要剪辑",
    "建议用电脑录屏（720p，5 分钟以内通常不超过 95MB）；也可以用手机拍屏幕，但文件会大很多",
    "开头和结尾把挑战码打在记事本上，放在画面里停 2 秒",
    "工具不限，免费的就够用：Figma、即时设计、MasterGo、网页等；可以用 AI，核对和修改要自己完成",
    "只用题目给的内容；画面里不要出现密码、密钥、公司文件和真实的个人资料",
)


def _task(title: str, stmt: Callable, rubric: list[str], expect: Callable, hint: str) -> LiveTask:
    """組一道上機題（評審表＝兩條通用＋三條本題）。"""
    return LiveTask("上机题：" + title, _no, stmt, SOFT_RUBRIC + rubric, lambda p: "参考：" + expect(p), hint,
                    soft=True, rules=UI_RULES, limit_sec=SOFT_LIMIT_SEC)


def _n(x: float) -> str:
    """最多一位小數。"""
    return f"{round(x + 1e-9, 1):g}"


def _yuan(cents: int) -> str:
    return f"{cents / 100:.2f}"


# ---------------- G0-1 用戶流程與信息架構 ----------------

def _book(p: dict) -> dict:
    """預約規則和四個人的情況：能不能預約、退多少。"""
    r = _rng(p, "book")
    near, free, cap, fee = r.choice([2, 3, 4, 6]), r.choice([12, 24, 36, 48]), r.choice([2, 3, 4]), r.randint(20, 90) * 2
    ask = [(r.randrange(cap), r.randint(near, 60)), (cap, r.randint(near, 60)), (r.randrange(cap), r.randint(1, near - 1))]
    r.shuffle(ask)
    back = r.choice([r.randint(free, 80), r.randint(1, free - 1)])
    say = ["名额用完，要先完成或取消一个" if h >= cap else "离开始太近，要改选别的时段" if t < near else "可以预约" for h, t in ask]
    return {"what": r.choice(["理发", "羽毛球场", "体检", "宠物洗澡", "钢琴课"]), "near": near, "free": free, "cap": cap, "fee": fee,
            "ask": ask, "say": say, "back": back, "refund": fee if back >= free else fee // 2}


def _sort(p: dict) -> dict:
    """卡片分類結果：每項內容三個類別的人數。"""
    r = _rng(p, "sort")
    cats, n = ["我的订单", "账户设置", "帮助中心"], r.choice([20, 25, 40, 50])
    items = r.sample([("退款进度", 0), ("修改手机号", 1), ("开发票", 0), ("催发货", 0), ("注销账号", 1), ("联系客服", 2), ("修改收货地址", 1), ("使用教程", 2),
                      ("投诉建议", 2), ("消息提醒开关", 1)], 7)
    rows, out = [], []
    for i, (name, home) in enumerate(items):
        top = math.ceil(n * r.uniform(.62, .9)) if i % 3 else int(n * r.uniform(.46, .58))
        sec = r.randint((n - top) // 2 + 1, min(n - top, top - 1))
        o1, o2 = r.sample([k for k in range(3) if k != home], 2)
        v = [0, 0, 0]
        v[home], v[o1], v[o2] = top, sec, n - top - sec
        rows.append((name, *v))
        out.append((name, cats[home], top / n, cats[o1] if top / n < .6 else ""))
    pair = list(zip(rows, out))
    r.shuffle(pair)
    return {"n": n, "cats": cats, "rows": [a for a, _ in pair], "out": [b for _, b in pair]}


def _funnel(p: dict) -> dict:
    """註冊流程漏斗：每步人數和這一步能不能去掉。"""
    r = _rng(p, "funnel")
    steps = [("输入手机号", "必须"), ("输入验证码", "必须"), *r.sample([("选择所在城市", "可以自动取得"), ("上传头像", "可以以后再填"), ("填写生日", "可以以后再填"),
             ("选择兴趣", "可以以后再填"), ("填写公司名称", "可以以后再填"), ("选择语言", "可以自动取得")], 3), ("同意协议", "必须")]
    loss = r.sample(range(4, 34, 3), len(steps))
    start = now = r.randint(20, 60) * 100
    rows, keep = [], 1.0
    for (s, k), x in zip(steps, loss):
        out = round(now * (100 - x) / 100)
        rows.append((s, now, out, k))
        if k == "必须":
            keep *= out / now
        now = out
    worst = max(rows, key=lambda t: 1 - t[2] / t[1])
    return {"rows": rows, "start": start, "end": now, "worst": worst[0], "rate": 1 - worst[2] / worst[1], "new": round(start * keep)}


def _g01(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _book(p)
            people = "\n".join(f"{w}：手上有 {h} 个未完成的预约，想约 {t} 小时后的时段" for w, (h, t) in zip("甲乙丙", d["ask"]))
            return (f"画出「预约{d['what']}」的用户流程图，从打开页面到预约成功，再到取消。\n规则（按这个顺序检查）：\n"
                    + _lines(["没有登录的先登录，登录后回到刚才选的时段", f"每人最多有 {d['cap']} 个未完成的预约，已经有 {d['cap']} 个就不能再约",
                              f"离开始不足 {d['near']} 小时的时段不能预约", "付款时发现时段刚被别人约走",
                              f"付款 {d['fee']} 元；离开始 {d['free']} 小时或以上取消全额退，不足 {d['free']} 小时退一半"])
                    + f"\n四个人的情况：\n{people}\n丁：已经付款，在开始前 {d['back']} 小时取消\n"
                    "录像里要看到：① 完整流程图；② 每个出错的分支都写明用户看到什么、下一步去哪里，没有断头路；③ 用鼠标沿着流程图走一遍四个人的路线；④ 说明第 4 条规则你怎样处理、为什么。\n"
                    "下方填写：甲、乙、丙能不能预约和原因，丁退多少钱。")

        def expect(p):
            d = _book(p)
            return "；".join(f"{w}：{s}" for w, s in zip("甲乙丙", d["say"])) + f"；丁退 {d['refund']} 元。时段被约走时，应说明原因、没有扣款或自动退回，并带用户改选别的时段"
        return _task("画一个带出错分支的流程", stmt, ["四个人的结果都正确", "每个出错分支都有提示和下一步，没有断头路；登录后回到刚才选的时段", "流程图从头到尾看得懂，判断和页面分得清，没有多余步骤"],
                     expect, "甲、乙、丙能不能预约和原因，丁退多少钱")
    if k == 1:
        def stmt(p):
            d = _sort(p)
            return (f"{d['n']} 名用户做了卡片分类，把下面的内容分到三个类别里。按结果排出一个手机上的菜单。\n"
                    f"每项内容放进各类别的人数：\n{_csv('内容,' + ','.join(d['cats']), d['rows'])}\n"
                    "规则：放到人数最多的类别；如果最多的那一类不到 60%，说明用户想法不一致，要在人数第二多的类别里也放一个入口。\n"
                    "录像里要看到：① 当场算出每项的最高比例；② 画出菜单页和三个类别页，可以点进去再返回；③ 想法不一致的内容在两处都找得到；④ 挑一个你觉得用户看不懂的名称，改成更清楚的说法并说明理由；"
                    "⑤ 说明怎样验证这个菜单好不好找。\n下方填写：每项内容放在哪里、最高比例，哪几项要放两个入口。")

        def expect(p):
            d = _sort(p)
            return "；".join(f"{n}：{c}（{x:.0%}）" + (f"，另在{s}放入口" if s else "") for n, c, x, s in d["out"])
        return _task("按卡片分类结果排菜单", stmt, ["每项内容的位置和比例都正确，两个入口的内容没有漏", "菜单可以点进去再返回，名称用的是用户的说法", "说出了验证方法，例如让用户找东西，记录第一下点哪里"],
                     expect, "每项内容的位置和比例，哪几项放两个入口")

    def stmt(p):
        d = _funnel(p)
        return (f"下面是一个注册流程每一步的人数。找出问题，重画一个更短的流程。\n{_csv('步骤,进入人数,完成人数,这项资料', d['rows'])}\n"
                "规则：标「必须」的步骤保留；「可以自动取得」的改成自动填好，用户能改；「可以以后再填」的移到注册完成之后。\n"
                "录像里要看到：① 当场算出每一步的流失率（没有完成的人数÷进入人数）和全程完成率；② 指出流失率最高的一步；③ 新流程的每一个页面，可以点着走完；④ 移走的资料以后在哪里填；"
                "⑤ 估算新流程的完成人数：假设去掉的步骤不再有人流失，其余步骤的流失率不变；⑥ 说明这个估算为什么可能不准。\n"
                "下方填写：流失率最高的一步和比例、原来的全程完成率、新流程的步骤、估算的完成人数。")

    def expect(p):
        d = _funnel(p)
        return (f"流失率最高的是「{d['worst']}」，{d['rate']:.1%}；原来全程完成率 {d['end'] / d['start']:.1%}；保留 {'、'.join(x[0] for x in d['rows'] if x[3] == '必须')}；"
                f"估算完成约 {d['new']} 人（四舍五入相差几人也算对）。估算不准的原因：留下来的人可能不同，其余步骤的流失率也会变")
    return _task("把注册流程改短", stmt, ["流失率、完成率和估算人数都正确", "新流程只留必须的步骤，自动填好的资料用户能改，移走的资料有地方补填", "说清楚了估算的前提和不准的原因，没有当成保证"],
                 expect, "流失最高的一步、原完成率、新流程、估算人数")


# ---------------- G0-2 線框與版式 ----------------

def _grid(p: dict) -> dict:
    """手機和電腦兩種寬度的卡片寬度、行數。"""
    r = _rng(p, "grid")
    w, m, g = r.choice([360, 375, 390, 393, 412, 414, 430]), r.choice([12, 16, 20, 24]), r.choice([8, 10, 12, 16])
    dw, box, dg, col = r.choice([1280, 1366, 1440, 1536, 1920]), r.choice([960, 1080, 1120, 1200]), r.choice([16, 20, 24, 32]), r.choice([3, 4])
    n = r.randint(7, 15)
    return {"w": w, "m": m, "g": g, "dw": dw, "box": box, "dg": dg, "col": col, "n": n, "a": (w - 2 * m - g) / 2, "b": (box - dg * (col - 1)) / col,
            "side": (dw - box) / 2, "ra": -(-n // 2), "rb": -(-n // col)}


def _fold(p: dict) -> dict:
    """首屏放得下哪幾塊：按需要的人數從多到少往下排。"""
    r = _rng(p, "fold")
    h, top, bot, gap = r.choice([667, 720, 780, 800, 844, 852, 896]), r.choice([44, 48, 56, 64]), r.choice([56, 64, 72, 83]), r.choice([8, 12, 16])
    names = r.sample(["搜索框", "待付款订单", "附近门店", "优惠券", "热卖商品", "物流进度", "会员等级", "品牌故事", "常用功能"], 7)
    room, used, fit = h - top - bot, 0, []
    while True:   # 七塊加起來一定超過第一屏
        rows = list(zip(names, (r.randint(6, 26) * 8 for _ in names), r.sample(range(5, 90), 7)))
        if sum(x[1] for x in rows) > room:
            break
    order = sorted(rows, key=lambda x: -x[2])
    for x in order:
        need = x[1] + (gap if fit else 0)
        if used + need > room:
            break
        used += need
        fit.append(x[0])
    return {"h": h, "top": top, "bot": bot, "gap": gap, "rows": rows, "room": room, "order": [x[0] for x in order], "fit": fit, "left": room - used}


WORDS = ["不锈钢", "保温杯", "家用大容量", "带茶隔", "可拆洗", "便携", "办公室", "冬季", "加厚", "防摔", "礼盒装", "双层真空", "送杯刷", "学生", "车载"]


def _states(p: dict) -> dict:
    """商品列表的三個名稱各佔幾行。"""
    r = _rng(p, "states")
    w, m, pic, gap, size = r.choice([360, 375, 390, 412]), r.choice([12, 16, 20]), r.choice([104, 112, 120, 128]), r.choice([8, 12, 16]), r.choice([15, 16, 17])
    names = ["".join(r.sample(WORDS, k)) for k in (2, 7, 15)]
    r.shuffle(names)
    per = (w - 2 * m - pic - gap) // size
    return {"w": w, "m": m, "pic": pic, "gap": gap, "size": size, "names": names, "room": w - 2 * m - pic - gap, "per": per, "ln": [-(-len(x) // per) for x in names]}


def _g02(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _grid(p)
            return (f"同一个商品列表有 {d['n']} 件商品，画出手机和电脑两个版式的线框。\n"
                    f"手机：屏幕宽 {d['w']}，左右边距各 {d['m']}，每行 2 张卡片，间距 {d['g']}。\n"
                    f"电脑：屏幕宽 {d['dw']}，内容区最宽 {d['box']} 并居中，每行 {d['col']} 张卡片，间距 {d['dg']}。\n"
                    "录像里要看到：① 当场算出两种卡片的宽度，再按算出的数字画；② 两张线框都用真实长度的商品名和价格，不要用假字；③ 选中卡片，让画面显示它的宽度；④ 最后一行放不满时怎样处理；"
                    "⑤ 说明从手机到电脑，除了每行张数，你还改了什么。\n下方填写：手机和电脑的卡片宽度（最多一位小数）、电脑内容区两侧各留多宽、两种版式各有几行。")

        def expect(p):
            d = _grid(p)
            return f"手机卡片宽 {_n(d['a'])}，共 {d['ra']} 行；电脑卡片宽 {_n(d['b'])}，共 {d['rb']} 行；电脑两侧各留 {_n(d['side'])}。最后一行应靠左，不要拉宽"
        return _task("同一页做手机和电脑两个版式", stmt, ["卡片宽度、留白和行数都正确，画出来的和算出来的一致", "间距统一、对齐整齐，用的是真实长度的内容", "说明了两种屏幕的不同处理，不只是把手机版放大"],
                     expect, "两种卡片宽度、电脑两侧留白、行数")
    if k == 1:
        def stmt(p):
            d = _fold(p)
            return (f"安排一个购物首页的第一屏。屏幕高 {d['h']}，顶部栏占 {d['top']}，底部导航占 {d['bot']}，两块内容之间的间距是 {d['gap']}。\n"
                    f"内容块（高度；需要它的用户比例 %）：\n{_csv('内容,高度,需要的用户', d['rows'])}\n"
                    "规则：按需要的用户从多到少，由上往下排；遇到第一块放不完整的就停，后面的都放到第二屏。第一块上方和最后一块下方不另外留间距。\n"
                    "录像里要看到：① 当场算出可用高度和每块放进去之后剩多少；② 按真实高度画出第一屏线框；③ 怎样让用户知道下面还有内容；④ 最重要的一个操作是什么，怎样突出；"
                    "⑤ 说明如果老板要求把「品牌故事」放到最上面，你怎样回应。\n下方填写：可用高度、第一屏完整放得下的内容（按次序）、剩下多少高度。")

        def expect(p):
            d = _fold(p)
            return f"可用高度 {d['room']}；从多到少是 {'、'.join(d['order'])}；第一屏放得下 {'、'.join(d['fit'])}，剩 {d['left']}"
        return _task("安排第一屏放什么", stmt, ["可用高度、次序和剩余高度都正确", "线框按真实高度画，只突出一个主要操作，看得出下面还有内容", "用数据回应老板的要求，并给出可行的折中做法"],
                     expect, "可用高度、第一屏的内容、剩余高度")

    def stmt(p):
        d = _states(p)
        return (f"画一个手机商品列表，把各种状态画齐。屏幕宽 {d['w']}，左右边距各 {d['m']}，图片宽 {d['pic']}，图片和文字间距 {d['gap']}，商品名字号 {d['size']}。\n"
                f"商品名（按每个汉字的宽度等于字号来算）：\n{_lines(d['names'])}\n"
                "规则：商品名最多显示两行，超出的用省略号。\n"
                "录像里要看到：① 当场算出文字区的宽度、每行放得下几个字、三个名称各需要几行；② 用三个真实名称画出列表；③ 再画三种状态：正在加载、没有商品、加载失败；④ 没有商品和加载失败都有用户可以点的下一步；"
                "⑤ 名称被截断后，用户在哪里看得到全名。\n下方填写：文字区宽度、每行几个字、三个名称各需要几行，哪几个会被截断。")

    def expect(p):
        d = _states(p)
        cut = [str(i) for i, x in enumerate(d["ln"], 1) if x > 2]
        return (f"文字区宽 {d['room']}，每行 {d['per']} 个字；三个名称各需 {'、'.join(map(str, d['ln']))} 行；会被截断的是第 {'、'.join(cut)} 个")
    return _task("把列表页的状态画齐", stmt, ["宽度、字数和行数都正确，画出来的和算出来的一致", "加载、空白、失败三种状态齐全，后两种有明确的下一步", "长名称按规则截断，能看到全名的地方说得清楚"],
                 expect, "文字区宽度、每行字数、各需几行、哪些被截断")


# ---------------- G0-3 組件與設計系統 ----------------

def _hex(r, lo: int, hi: int) -> str:
    return "#" + "".join(f"{r.randint(lo, hi):02X}" for _ in range(3))


def _tokens(p: dict) -> dict:
    """顏色盤點：五種用途，每種有兩三個相近的值；主要按鈕和鏈接剛好同色。"""
    r = _rng(p, "tokens")
    rows, out, moved = [], [], 0
    same = f"#{r.randint(0, 40):02X}{r.randint(70, 120):02X}{r.randint(200, 255):02X}"
    for use, lo, hi in (("主要按钮", 0, 0), ("链接文字", 0, 0), ("次要文字", 90, 120), ("卡片背景", 240, 252), ("分割线", 215, 232)):
        vals: list[str] = [same] if not hi else []
        while len(vals) < 3:
            v = _hex(r, lo, hi) if hi else f"#{r.randint(0, 40):02X}{r.randint(70, 120):02X}{r.randint(200, 255):02X}"
            if v not in vals:
                vals.append(v)
        cnt = sorted(r.sample(range(2, 40), 3), reverse=True)
        rows += [(use, v, c) for v, c in zip(vals, cnt)]
        out.append((use, vals[0]))
        moved += cnt[1] + cnt[2]
    r.shuffle(rows)
    return {"rows": rows, "out": out, "moved": moved, "all": sum(x[2] for x in rows)}


def _variants(p: dict) -> dict:
    """按鈕組件：變體數和三個按鈕的寬度。"""
    r = _rng(p, "variants")
    types = ["主要", "次要", "文字"] + (["危险"] if r.random() < .5 else [])
    states = ["默认", "按下", "不可用", "加载中"] + (["键盘选中"] if r.random() < .5 else [])
    sizes = [("大", r.choice([48, 52, 56]), r.choice([16, 17, 18]), r.choice([20, 24, 28])), ("中", r.choice([44, 46]), r.choice([15, 16]), r.choice([14, 16, 18])),
             ("小", r.choice([32, 36]), r.choice([12, 13, 14]), r.choice([8, 10, 12]))]
    icon, gap = r.choice([16, 18, 20]), r.choice([4, 6, 8])
    words = r.sample(["保存", "提交订单", "重新加载", "查看全部记录", "下一步", "添加收货地址"], 3)
    use = [(t, s, i == 1) for i, (t, s) in enumerate(zip(words, r.sample(sizes, 3)))]
    wid = [len(t) * s[2] + 2 * s[3] + (icon + gap if ic else 0) for t, s, ic in use]
    return {"types": types, "states": states, "sizes": sizes, "icon": icon, "gap": gap, "use": use, "wid": wid, "n": (len(types) * 3 - 1) * len(states)}


def _impact(p: dict) -> dict:
    """公用按鈕加高後，哪些頁面的容器放不下。"""
    r = _rng(p, "impact")
    a, b = r.choice([36, 38, 40]), r.choice([44, 46, 48])
    rows, over, off, auto = [], [], [], 0
    cut = r.sample(range(6), 2)
    for i, s in enumerate(r.sample(["登录页", "购物车", "商品页", "个人页", "设置页", "客服页", "订单页", "活动页"], 6)):
        n, g = r.randint(2, 5), r.choice([8, 12, 16])
        need = n * b + (n - 1) * g
        box = need + (r.randint(0, 30) if i % 2 else -r.randint(1, n * (b - a)))
        rows.append((s, n, g, box, "已脱离组件" if i in cut else "使用组件"))
        if need > box:
            over.append((s, need, need - box))
        if i in cut:
            off.append(s)
        else:
            auto += n
    return {"a": a, "b": b, "rows": rows, "over": over, "off": off, "auto": auto}


def _g03(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            return ("整理一个产品里用乱了的颜色，做成设计变量。\n"
                    f"盘点结果：\n{_csv('用途,颜色,使用处数', _tokens(p)['rows'])}\n"
                    "规则：同一用途只留一个颜色，选用得最多的；用途不同，就算颜色刚好相同，也要分开命名；名称按用途取，不按颜色取。\n"
                    "录像里要看到：① 当场整理出每种用途保留哪个颜色；② 在设计工具里建好这些颜色变量或样式；③ 用它们做一张小卡片，包含按钮、链接、次要文字、背景和分割线；"
                    "④ 把「主要按钮」的变量改成另一个颜色，按钮跟着变，链接不变；⑤ 说明以后别人要加新颜色时，应先做什么。\n"
                    "下方填写：每种用途的变量名和颜色、一共要改多少处。")

        def expect(p):
            d = _tokens(p)
            return "；".join(f"{u} {v}" for u, v in d["out"]) + f"；共 {d['all']} 处，要改 {d['moved']} 处。主要按钮和链接文字颜色相同，也应是两个变量"
        return _task("把用乱的颜色整理成变量", stmt, ["五种用途保留的颜色和要改的处数都正确", "变量按用途命名；改主要按钮的颜色时，按钮变而链接不变", "卡片用的全是变量，没有直接写色值；说明了加新颜色前先查现有的"],
                     expect, "每种用途的变量名和颜色、要改多少处")
    if k == 1:
        def stmt(p):
            d = _variants(p)
            size = "\n".join(f"{n}号：高 {h}，字号 {f}，左右内边距各 {q}" for n, h, f, q in d["sizes"])
            use = "\n".join(f"{i}. 「{t}」，{s[0]}号" + ("，前面带图标" if ic else "") for i, (t, s, ic) in enumerate(d["use"], 1))
            return (f"做一个按钮组件，变体要齐全。\n类型：{'、'.join(d['types'])}\n状态：{'、'.join(d['states'])}\n尺寸：\n{size}\n"
                    f"图标宽 {d['icon']}，图标和文字间距 {d['gap']}。例外：文字类型没有大号。\n要用到的三个按钮（每个汉字的宽度按字号算）：\n{use}\n"
                    "录像里要看到：① 当场算出一共有多少个变体；② 组件里类型、状态和尺寸可以切换；③ 用组件做出三个按钮，宽度跟着文字变；④ 改一次组件的圆角，三个按钮一起变；"
                    "⑤ 展示「不可用」和「加载中」，说明分别什么时候用；⑥ 写两条使用说明：什么时候用、什么时候不该用。\n下方填写：变体总数、三个按钮的宽度。")

        def expect(p):
            d = _variants(p)
            return (f"变体 {d['n']} 个（{len(d['types'])} 类 × 3 种尺寸，减去 1 个例外，再乘 {len(d['states'])} 种状态）；"
                    + "；".join(f"「{t}」宽 {w}" for (t, _, _), w in zip(d["use"], d["wid"])))
        return _task("做一个变体齐全的按钮组件", stmt, ["变体总数和三个宽度都正确", "三个按钮都来自同一个组件，宽度随文字变，改一次全部生效", "不可用和加载中分得清，使用说明写了什么时候不该用"],
                     expect, "变体总数、三个按钮的宽度")

    def stmt(p):
        d = _impact(p)
        return (f"公用按钮的高度要从 {d['a']} 改成 {d['b']}。改之前先查清影响。\n各页面的按钮竖着排列，放在固定高度的容器里：\n{_csv('页面,按钮数,按钮间距,容器高度,状态', d['rows'])}\n"
                "「已脱离组件」的按钮不会跟着组件变，要手动改。\n"
                f"录像里要看到：① 当场算出每个页面改成 {d['b']} 之后需要的高度，和容器比较；② 在设计工具里做一个组件，重现其中一个放不下的页面，改高度后看到溢出；③ 修好它：让容器跟着内容变高，而不是压缩按钮；"
                "④ 列出要手动改的页面；⑤ 写一段给同事的更新说明：改了什么、影响哪些页面、谁要做什么。\n"
                "下方填写：哪些页面放不下、各差多少，哪些要手动改，有几个按钮会自动更新。")

    def expect(p):
        d = _impact(p)
        return ("放不下的是 " + "、".join(f"{s}（需要 {n}，差 {x}）" for s, n, x in d["over"]) + f"；要手动改的是 {'、'.join(d['off'])}；自动更新 {d['auto']} 个按钮")
    return _task("改公用组件前先查影响", stmt, ["放不下的页面、差多少和手动改的页面都正确", "用组件重现了溢出，并让容器跟着内容变高", "更新说明写清楚改了什么、影响哪里、谁要做什么"],
                 expect, "放不下的页面和差多少、手动改的页面、自动更新几个")


# ---------------- G0-4 無障礙與可讀性 ----------------

TEXTS = [("正文 16px", 4.5), ("提示文字 13px", 4.5), ("标题 28px", 3.0), ("按钮文字 16px", 4.5), ("表示状态的图标", 3.0)]


def _contrast(p: dict) -> dict:
    """五對顏色：至少兩對不達標、至少兩對達標，都離門檻有一段距離。"""
    r = _rng(p, "contrast")
    want = [True, True, False, False, r.random() < .5]
    r.shuffle(want)
    rows, out = [], []
    for (name, need), ok in zip(TEXTS, want):
        while True:
            c = [r.randint(0, 235) for _ in range(3)]
            fg, bg = "#%02X%02X%02X" % tuple(c), r.choice(["#FFFFFF", "#F5F7FA", "#FFF7E6", "#1F2430"])
            x = ratio(fg, bg)
            if x > 1.6 and (x >= need + .15 if ok else x <= need - .15):
                break
        rows.append((name, fg, bg))
        out.append((name, x, need, ok))
    return {"rows": rows, "out": out}


def _bar(p: dict) -> dict:
    """工具欄：可點範圍加到 44、間隔 8 之後放不放得下，放不下的收進「更多」。"""
    r = _rng(p, "bar")
    w, m, size = r.choice([320, 360, 375, 390, 412]), r.choice([8, 12, 16]), r.choice([18, 20, 22, 24])
    names = r.sample(["返回", "搜索", "分享", "收藏", "下载", "打印", "删除", "编辑", "评论", "翻译"], r.randint(6, 9))
    rows = list(zip(names, r.sample(range(3, 99), len(names))))
    n, room = len(rows), w - 2 * m
    need, most = 44 * n + 8 * (n - 1), (room + 8) // 52
    order = [x[0] for x in sorted(rows, key=lambda x: -x[1])]
    show = order if need <= room else order[:most - 1]
    return {"w": w, "m": m, "size": size, "rows": rows, "room": room, "need": need, "most": most, "show": show, "hide": order[len(show):], "pad": (44 - size) / 2}


def _focus(p: dict) -> dict:
    """結帳頁的可操作元素：正確次序（由上到下、由左到右）、沒有文字的要補名稱。"""
    r = _rng(p, "focus")
    mid = [[("姓名输入框", "有")], [("电话输入框", "有")], [("地址输入框", "有"), ("定位图标", "无")], [("优惠码输入框", "有"), ("「使用」按钮", "有")],
           [("减号图标", "无"), ("加号图标", "无"), ("垃圾桶图标", "无")], [("备注输入框", "有")]]
    lines = [[("返回箭头", "无"), ("问号图标", "无")], *r.sample(mid, 5), [("「提交订单」按钮", "有")]]
    y, els = r.randint(10, 30), []
    for ln in lines:
        x = r.randint(10, 24)
        for name, txt in ln:
            els.append((name, x, y, txt))
            x += r.randint(80, 110)
        y += r.randint(56, 90)
    order = [e[0] for e in els]
    bad = list(range(1, len(els) + 1))
    while bad == sorted(bad):
        r.shuffle(bad)
    rows = [(*e, b) for e, b in zip(els, bad)]
    r.shuffle(rows)
    return {"rows": rows, "order": order, "mute": [e[0] for e in els if e[3] == "无"]}


NAMES = {"返回箭头": "返回", "问号图标": "帮助", "定位图标": "使用当前位置", "减号图标": "减少一件", "加号图标": "增加一件", "垃圾桶图标": "删除商品"}


def _g04(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            return ("核对一页界面的文字对比度，把不达标的改好。\n"
                    f"{_csv('内容,文字或图标颜色,背景颜色', _contrast(p)['rows'])}\n"
                    "要求（WCAG 2.2 AA 级）：普通文字至少 4.5:1；24px 或以上的大字至少 3:1；表示状态的图标至少 3:1。\n"
                    "录像里要看到：① 用对比度工具或公式逐对算出比值，不能只凭眼睛看；② 做出这一页，先用原来的颜色；③ 只改不达标的颜色，达标的不动，改后再算一次；④ 把页面变成灰色，说明状态图标不靠颜色怎样分辨；"
                    "⑤ 说明品牌色不达标又不能改时，还有什么办法。\n下方填写：五对颜色的比值、哪些不达标，以及改后的颜色和比值。")

        def expect(p):
            return "；".join(f"{n} {x:.2f}:1，{'达标' if ok else f'不达标（要 {need:g}:1）'}" for n, x, need, ok in _contrast(p)["out"]) + "。比值相差 0.1 以内算对；改后的颜色不限，重新算达标就可以"
        return _task("算出对比度并改好", stmt, ["五个比值和判断都正确，是用工具或公式算的", "不达标的改后重新算过并达标，原来达标的没有改", "状态除了颜色还有文字或图形；说出了品牌色的可行做法，例如加深背景、放大文字或换位置"],
                     expect, "五个比值、哪些不达标、改后的颜色和比值")
    if k == 1:
        def stmt(p):
            d = _bar(p)
            return (f"改好一条手机工具栏。屏幕宽 {d['w']}，左右边距各 {d['m']}，图标大小都是 {d['size']}×{d['size']}，原来一个挨一个。\n"
                    f"图标和每天点击次数：\n{_csv('图标,每天点击', d['rows'])}\n"
                    "要求：每个图标的可点范围是 44×44，范围之间相隔 8；图标本身不放大。放不下时，最后一个位置改成「更多」，点击次数最少的收进「更多」里。\n"
                    "录像里要看到：① 当场算出全部放进一行需要多宽、够不够；② 每个图标四周要加多少；③ 做出工具栏，用半透明色块显示可点范围；④ 如果有「更多」，展示点开后的样子；"
                    "⑤ 给每个图标写上读屏软件会读的名称；⑥ 说明「删除」这类操作怎样防止误点。\n"
                    "下方填写：可用宽度、需要的宽度、图标四周各加多少、工具栏留下哪些图标、哪些收进「更多」。")

        def expect(p):
            d = _bar(p)
            tail = f"一行最多 {d['most']} 个位置，留下 {'、'.join(d['show'])}，加上「更多」；收进去的是 {'、'.join(d['hide'])}" if d["hide"] else "放得下，不需要「更多」"
            return f"可用宽度 {d['room']}，需要 {d['need']}；图标四周各加 {_n(d['pad'])}；{tail}"
        return _task("把工具栏改到点得准", stmt, ["宽度、四周加多少和留下的图标都正确", "看得到每个可点范围是 44×44、相隔 8，图标本身没有放大", "每个图标都有名称，误点后有确认或撤销"],
                     expect, "可用宽度、需要的宽度、加多少、留下和收起的图标")

    def stmt(p):
        return ("AI 做的结账页，用键盘按 Tab 时跳来跳去，读屏软件也读不出图标是什么。把它改好。\n"
                f"可以操作的元素（x、y 是左上角位置；y 相同的在同一行）：\n{_csv('元素,x,y,有没有文字,AI 给的次序', _focus(p)['rows'])}\n"
                "规则：次序由上到下，同一行由左到右；没有文字的图标要补上名称，名称说的是作用，不是图案。\n"
                "录像里要看到：① 按位置重画这一页；② 在每个元素上标出正确次序；③ 给没有文字的图标写上名称；④ 画出键盘停在某个元素上时的样子，一眼看得出；⑤ 电话填错时，画出提示：写明哪里错、怎样改，不能只把边框变红；"
                "⑥ 说明页面上的装饰图片应怎样处理。\n下方填写：正确次序、每个图标补的名称。")

    def expect(p):
        d = _focus(p)
        return f"次序：{'→'.join(d['order'])}；要补名称的：{'、'.join(f'{x}（例如「{NAMES[x]}」）' for x in d['mute'])}。装饰图片应让读屏软件跳过"
    return _task("让键盘和读屏也能用", stmt, ["次序完全正确，没有漏掉元素", "每个没有文字的图标都有名称，说的是作用而不是图案", "键盘停留的样子明显；出错提示有文字，写明怎样改"],
                 expect, "正确次序、每个图标的名称")


# ---------------- G1-1 可用性走查與用戶測試 ----------------

ISSUES = ["付款页点「返回」，已填的地址全部消失", "提交后没有任何反应", "搜索没有结果时是空白页", "优惠券过期了仍然显示可用", "字号调大后按钮文字被切掉", "退出登录没有确认",
          "图片放大后关不掉", "验证码输错时只写「错误 500」", "列表往下翻后回不到原来的位置", "日期只能手动输入"]


def _triage(p: dict) -> dict:
    """六個問題：嚴重程度 4 的先修，其餘按人數×嚴重程度；按次序放進本週的天數。"""
    r = _rng(p, "triage")
    while True:
        sev = [4, r.choice([4, 3]), *(r.randint(1, 3) for _ in range(4))]
        rows = [(s, r.randint(2, 60) * 10, v, r.choice([.5, 1, 1.5, 2, 3])) for s, v in zip(r.sample(ISSUES, 6), sev)]
        key = [(x[2] == 4, x[1] if x[2] == 4 else x[1] * x[2]) for x in rows]
        if len(set(key)) == 6:
            break
    r.shuffle(rows)
    order = sorted(rows, key=lambda x: (x[2] != 4, -(x[1] if x[2] == 4 else x[1] * x[2])))
    days, used, fit = r.choice([4, 5, 6]), 0.0, []
    for x in order:
        if used + x[3] > days:
            break
        used += x[3]
        fit.append(x[0])
    return {"rows": rows, "order": order, "days": days, "fit": fit, "used": used}


TRIALS = ["找到上个月的账单", "把送货时间改到周六", "申请退款", "关掉促销短信", "给朋友送一张礼品卡"]


def _trial(p: dict) -> dict:
    """兩個任務的測試記錄。"""
    r = _rng(p, "trial")
    n, ts = r.choice([5, 6, 7]), r.sample(TRIALS, 2)
    rows, out = [], []
    for t in ts:
        res = ["自己完成"] * r.randint(2, n - 1)
        res += [r.choice(["提示后完成", "放弃"]) for _ in range(n - len(res))]
        r.shuffle(res)
        sec = r.sample(range(25, 240), n)
        rows += [(f"用户{i}", t, x, s) for i, (x, s) in enumerate(zip(res, sec), 1)]
        ok = [s for x, s in zip(res, sec) if x == "自己完成"]
        out.append((t, len(ok), statistics.median(ok), res.count("提示后完成"), res.count("放弃")))
    r.shuffle(rows)
    return {"n": n, "rows": rows, "out": out}


SITES = ["公共图书馆", "城市地铁", "博物馆", "天气预报", "大学招生", "医院门诊介绍", "政府办事指南", "公园或景区"]
HUNT = ["开放时间", "联系电话", "交通路线", "收费标准", "最新通知", "常见问题", "预约方法", "地图"]
CHECKS = [("只用键盘按 Tab，能走到主要操作，看得出停在哪里", "停留的位置看得见，次序合理，没有卡在某处"), ("搜索一个不存在的词", "说明没有结果，并给出下一步，不是空白页"),
          ("把窗口变窄到手机宽度", "没有横向滚动，菜单和文字仍然可用"), ("把浏览器缩放调大", "文字没有重叠或被切掉"), ("量两处文字的对比度", "用工具给出比值，按 4.5:1 或 3:1 判断"),
          ("看主要的图片和图标有没有文字说明", "用浏览器检查工具看到说明文字，或指出缺少"), ("点进三层以后返回", "知道自己在哪里，能一步回到上一层"), ("看链接和按钮的文字，单独拿出来能不能看懂", "指出「点击这里」「更多」这类不清楚的文字")]


def _walk(p: dict) -> dict:
    r = _rng(p, "walk")
    return {"site": r.choice(SITES), "hunt": r.sample(HUNT, 2), "w": r.choice([320, 360, 375, 390, 414]), "zoom": r.choice([150, 175, 200]), "checks": r.sample(CHECKS, 4)}


def _g11(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _triage(p)
            return (f"走查发现了 6 个问题，本周只有 {d['days']} 天可以修。排出先后次序。\n"
                    f"{_csv('问题,影响人数,严重程度,修复天数', d['rows'])}\n"
                    "规则：严重程度 4（做不完事）的先修，同是 4 的按影响人数从多到少；其余按「影响人数×严重程度」从大到小。按次序放进本周，遇到第一个放不下的就停。\n"
                    "录像里要看到：① 当场算出每个问题的分数并排好；② 把排第一的问题写成完整记录：在哪里、做了什么、结果怎样、应该怎样；③ 画出排第一的问题改好后的界面；④ 说明怎样确认真的修好了；"
                    "⑤ 给老板的三句话：本周修什么、不修什么、有什么影响。\n下方填写：六个问题的次序、本周修哪几个、共用几天。")

        def expect(p):
            d = _triage(p)
            rows = "；".join(f"{i}）{x[0]}（{'严重程度 4' if x[2] == 4 else f'{x[1] * x[2]} 分'}）" for i, x in enumerate(d["order"], 1))
            return f"{rows}。本周修前 {len(d['fit'])} 个，共 {d['used']:g} 天"
        return _task("给可用性问题排先后", stmt, ["次序、本周修几个和天数都正确", "排第一的问题写明了位置、操作、结果和期望，别人能照着重现", "改好后的界面真的解决了问题，并说明按原步骤重做来确认"],
                     expect, "六个问题的次序、本周修哪几个、共几天")
    if k == 1:
        def stmt(p):
            d = _trial(p)
            return (f"{d['n']} 名用户各做了两个任务，整理成一页测试结论。\n{_csv('用户,任务,结果,用时（秒）', d['rows'])}\n"
                    "规则：只有「自己完成」算成功，提示后完成的不算；用时只看自己完成的人，取中位数。\n"
                    "录像里要看到：① 当场算出每个任务的成功人数、用时中位数、提示后完成和放弃的人数；② 一页结论，写「几人中的几人」，不要只写百分比；③ 指出应先改哪个任务，为什么；"
                    f"④ 说明为什么不能说「全部用户中有这个比例的人会失败」；⑤ 给下一轮测试写两个任务，不能在任务里提示答案。\n"
                    "下方填写：每个任务的成功人数和用时中位数、提示后完成和放弃的人数。")

        def expect(p):
            d = _trial(p)
            return "；".join(f"「{t}」{d['n']} 人中 {a} 人自己完成，用时中位数 {m:g} 秒，提示后完成 {h} 人，放弃 {g} 人" for t, a, m, h, g in d["out"]) + "。人数少，只能找出问题，不能推算全部用户的比例"
        return _task("整理用户测试记录", stmt, ["两个任务的四个数字都正确，提示后完成的没有算成功", "结论写明几人中的几人，没有推算到全部用户", "下一轮的任务写的是用户要达到的目的，没有提示按钮名称或位置"],
                     expect, "每个任务的成功人数、用时中位数、提示和放弃人数")

    def stmt(p):
        d = _walk(p)
        return (f"当场走查一个真实的公开网站：自选一个「{d['site']}」类网站，不要登录，不要提交任何资料，只看不改。\n"
                f"先做两件事：找到「{d['hunt'][0]}」和「{d['hunt'][1]}」，记下各点了几下、走了哪些弯路。\n再做四项检查（窄窗口用 {d['w']} 宽，缩放用 {d['zoom']}%）：\n"
                + _lines([c for c, _ in d["checks"]]) + "\n"
                "录像里要看到：① 网址和打开的过程；② 两件事和四项检查都当场做一遍，包括没有问题的；③ 挑出最该改的两个问题，写明在哪里、做了什么、结果怎样、影响谁；④ 给其中一个问题画出改好后的样子；"
                "⑤ 说明你一个人走查看不出什么，要找用户测什么。\n下方填写：网址、两件事各点几下、四项检查的结果、最该改的两个问题。")

    def expect(p):
        d = _walk(p)
        return ("没有固定答案，对照录像核对。" + "；".join(f"{i}）{c}：{w}" for i, (c, w) in enumerate(d["checks"], 1)) + "。没有问题的项目也要写明；没有登录和提交资料")
    return _task("走查一个真实网站", stmt, ["两件事和四项检查都当场做了，结果和录像一致，没有把没看到的写成问题", "两个问题写明了位置、操作、结果和影响，别人能照着重现", "改好后的样子解决了问题；说明了一个人走查的局限"],
                 expect, "网址、各点几下、四项检查结果、两个问题")


# ---------------- G1-2 用 AI 做可點原型 ----------------

def _split(p: dict) -> dict:
    """分帳：加服務費後每人付多少（向下取整到分），剩下的由付款人承擔。"""
    r = _rng(p, "split")
    rate, cap = r.choice([5, 8, 10, 12, 15]), r.choice([10, 12, 20])
    cases = [(r.randint(50, 900) * 100 + r.randrange(0, 100, 5), r.choice([3, 6, 7, 9])) for _ in range(2)]
    res = []
    for c, n in cases:
        t = (c * (100 + rate) + 50) // 100
        res.append((t, t // n, t - t // n * n))
    return {"rate": rate, "cap": cap, "cases": cases, "res": res}


def _otp(p: dict) -> dict:
    """驗證碼登錄：按時間順序的操作和每一步應看到什麼。"""
    r = _rng(p, "otp")
    gap, cap, lock = r.choice([30, 45, 60, 90]), r.choice([2, 3, 4]), r.choice([5, 10, 15])
    t = r.randint(5, 12)
    ev = [(t, "输错")]
    ev.append((r.randint(t + 3, gap - 5), "点重新发送"))
    ev.append((gap + r.randint(1, 9), "点重新发送"))
    for _ in range(cap - 1):
        ev.append((ev[-1][0] + r.randint(6, 15), "输错"))
    at = ev[-1][0]
    ev += [(at + r.randint(10, 60), "输对"), (at + lock * 60 + r.randint(5, 50), "输对")]
    out, sent, bad, until = [], 0, 0, -1
    for s, a in ev:
        if s < until:
            out.append("仍在锁定，不能登录，显示还要等多久")
        elif a == "点重新发送":
            if s - sent < gap:
                out.append(f"不能发送，还要等 {gap - (s - sent)} 秒")
            else:
                sent = s
                out.append("发送成功，重新倒数")
        elif a == "输错":
            bad += 1
            if bad >= cap:
                until, bad = s + lock * 60, 0
                out.append(f"锁定 {lock} 分钟")
            else:
                out.append(f"提示输错，还可以试 {cap - bad} 次")
        else:
            out.append("登录成功")
    return {"gap": gap, "cap": cap, "lock": lock, "ev": ev, "out": out}


def _cart(p: dict) -> dict:
    """購物車：滿減和運費，需求改了門檻後再算一次。"""
    r = _rng(p, "cart")
    a, off, fr = r.randint(15, 25) * 10, r.randint(2, 5) * 10, r.randint(6, 15)
    b, free = a + r.randint(4, 9) * 10, r.randint(9, 14) * 10

    def pay(x, t):
        y = x - (off if x >= t else 0)
        return y + (fr if y < free else 0)
    carts = [r.randint(20, 80), r.randint(a, b - 1), r.randint(b, b + 150)]
    r.shuffle(carts)
    return {"a": a, "b": b, "off": off, "fr": fr, "free": free, "carts": carts, "r1": [pay(x, a) for x in carts], "r2": [pay(x, b) for x in carts]}


AI_PROTO = "用任何 AI 工具生成可点的原型，再自己检查和修改。"


def _g12(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _split(p)
            return (f"做一个「聚餐分账」的手机原型，真的能算。{AI_PROTO}\n需求：输入餐费和人数，显示加上服务费后的总额和每人付多少。\n"
                    + _lines([f"服务费是餐费的 {d['rate']}%，总额四舍五入到分", "每人付的钱算到分，除不尽的部分舍去，剩下的几分由付款人承担，并显示出来",
                              f"人数只能是 2 到 {d['cap']} 的整数，不对时说明怎样改，不能算出错误结果"])
                    + "\n测试数据：\n" + _csv("测试,餐费（元）,人数", [(f"第{i}组", _yuan(c), n) for i, (c, n) in zip("一二", d["cases"])]) + f"\n第三组,100.00,{d['cap'] + 1}\n"
                    "录像里要看到：① 给 AI 的要求原文，写明用户、任务、规则和屏幕尺寸；② AI 第一版的样子；③ 当场输入三组数据；④ 手算核对其中一组；⑤ 你改了 AI 的哪些地方、为什么。\n"
                    "下方填写：前两组的总额、每人付多少、剩下几分，第三组显示什么，以及你改了什么。")

        def expect(p):
            d = _split(p)
            return "；".join(f"第{i}组：总额 {_yuan(t)} 元，每人 {_yuan(e)} 元，剩 {x} 分" for i, (t, e, x) in zip("一二", d["res"])) + f"；第三组应提示人数只能是 2 到 {d['cap']}，不显示金额"
        return _task("用 AI 做一个能算的原型", stmt, ["前两组结果都正确，第三组有提示而没有给出金额", "给 AI 的要求写明了用户、任务、规则和尺寸", "手算核对过，说得出改了 AI 的哪些地方和原因"],
                     expect, "前两组的总额、每人付多少、剩几分，第三组的提示")
    if k == 1:
        def stmt(p):
            d = _otp(p)
            return (f"做一个「验证码登录」的手机原型，把失败的情况也做出来。{AI_PROTO}不用真的发短信，界面上放几个按钮模拟「输对」「输错」和时间就可以。\n"
                    + _lines([f"每次发送后要等 {d['gap']} 秒才能重新发送，倒数时显示还剩几秒", f"累计输错 {d['cap']} 次就锁定 {d['lock']} 分钟；重新发送不会清零输错的次数",
                              "锁定期间输对也不能登录；锁定结束后次数清零，同一个验证码仍然可用"])
                    + "\n按顺序演示这些操作（从第一次发送起计时）：\n" + _csv("次序,第几秒,操作", [(i, s, a) for i, (s, a) in enumerate(d["ev"], 1)]) + "\n"
                    "录像里要看到：① 给 AI 的要求原文；② 按顺序演示每一步和当时的画面；③ 锁定时用户能做什么，例如换一种登录方式；④ 没有网络时的画面；⑤ AI 第一版漏了哪些情况。\n"
                    "下方填写：每一步应显示什么，以及 AI 漏了什么。")

        def expect(p):
            d = _otp(p)
            return "；".join(f"{i}）第 {s} 秒{a}：{o}" for i, ((s, a), o) in enumerate(zip(d["ev"], d["out"]), 1))
        return _task("把失败的情况也做进原型", stmt, ["每一步显示的内容都符合规则", "提示写明原因和下一步；锁定和没有网络时用户仍有路可走", "指出了 AI 第一版漏掉的情况，并补上了"],
                     expect, "每一步应显示什么、AI 漏了什么")

    def stmt(p):
        d = _cart(p)
        return (f"做一个购物车结算的原型，再按新需求改一处，确认其他地方没有被改坏。{AI_PROTO}\n第一版规则：\n"
                + _lines([f"商品金额满 {d['a']} 元减 {d['off']} 元", f"减完之后不足 {d['free']} 元，加运费 {d['fr']} 元；达到 {d['free']} 元免运费", "差多少可以满减，要显示出来"])
                + f"\n新需求：满减的门槛由 {d['a']} 元改为 {d['b']} 元，其他不变。\n测试用的商品金额：{'、'.join(f'{x} 元' for x in d['carts'])}\n"
                "录像里要看到：① 第一版当场算出三个应付金额；② 给 AI 的修改要求原文，写明只改哪里、哪些不能动；③ 改后再算三个金额；④ 把改前改后并排，逐处核对文字、按钮和样式有没有被顺手改掉；"
                "⑤ 说明如果 AI 改坏了别的地方，你怎样退回。\n下方填写：改前和改后的三个应付金额，以及 AI 有没有改动别的地方。")

    def expect(p):
        d = _cart(p)
        return f"商品金额 {'、'.join(map(str, d['carts']))} 元，改前应付 {'、'.join(map(str, d['r1']))} 元，改后应付 {'、'.join(map(str, d['r2']))} 元；页面上的门槛文字也要跟着改"
    return _task("只改一处，不改坏别的", stmt, ["改前和改后的六个金额都正确，页面上的门槛文字也改了", "修改要求写明只改哪里、哪些不能动", "并排核对过改前改后，说得出怎样退回"],
                 expect, "改前和改后的应付金额、别的地方有没有变")


# ---------------- G1-3 AI 界面的檢查與修改 ----------------

PRODUCTS = [
    {"name": "图书馆借书", "feat": ["搜索图书", "扫码借书", "预约图书", "续借", "查看借阅记录", "到期提醒"], "fake": ["积分商城", "语音找书", "好友读书排行", "AI 推荐书单"],
     "facts": [("每人最多借 {} 本", 3, 12), ("借期 {} 天", 14, 45), ("可以续借 {} 次", 1, 4)]},
    {"name": "社区快递柜", "feat": ["查看取件码", "扫码开柜", "授权家人代取", "延长保管", "查看历史包裹", "联系客服"], "fake": ["包裹保险", "送货上门", "寄件返现", "人脸开柜"],
     "facts": [("免费保管 {} 小时", 12, 48), ("超时每天收 {} 元", 1, 5), ("最多授权 {} 人", 2, 6)]},
    {"name": "健身房约课", "feat": ["查看课表", "预约课程", "取消预约", "候补排队", "查看上课记录", "联系教练"], "fake": ["热量排行榜", "直播课", "器材商城", "AI 体态分析"],
     "facts": [("每节课最多 {} 人", 8, 30), ("最多同时约 {} 节", 2, 6), ("开课前 {} 小时可以取消", 2, 12)]},
]
CLAIMS = ["{}% 的用户表示满意", "已有 {} 万人在用", "比同类产品快 {} 倍"]


def _audit(p: dict) -> dict:
    """需求和 AI 頁面：漏掉一兩個功能、多出兩個、一個數字寫錯、一句沒有來源的宣傳。"""
    r = _rng(p, "audit")
    x = r.choice(PRODUCTS)
    vals = [r.randint(lo, hi) for _, lo, hi in x["facts"]]
    spec = [f.format(v) for (f, _, _), v in zip(x["facts"], vals)]
    k = r.randrange(3)
    wrong = x["facts"][k][0].format(vals[k] + r.randint(1, 5))
    miss, fake = r.sample(x["feat"], r.choice([1, 2])), r.sample(x["fake"], 2)
    claim = r.choice(CLAIMS).format(r.randint(3, 98))
    feats = [f for f in x["feat"] if f not in miss] + fake
    facts = [wrong if i == k else s for i, s in enumerate(spec)] + [claim]
    r.shuffle(feats)
    r.shuffle(facts)
    return {"name": x["name"], "feat": x["feat"], "spec": spec, "feats": feats, "facts": facts, "miss": miss, "fake": fake, "wrong": wrong, "right": spec[k], "claim": claim}


def _uniform(p: dict) -> dict:
    """三頁八個按鈕對照規則：圓角、高度、字號不對，一頁有兩個主要按鈕。"""
    r = _rng(p, "uniform")
    rule = {"圆角": r.choice([4, 6, 8, 12]), "高度": r.choice([44, 46, 48]), "字号": r.choice([15, 16, 17])}
    pages = r.sample(["登录页", "地址页", "付款页", "订单页", "资料页"], 3)
    rows = [[pg, t, kind, *rule.values()] for pg, ts in zip(pages, (["保存", "取消", "帮助"], ["继续", "返回", "联系客服"], ["提交", "稍后再说"]))
            for t, kind in zip(ts, ("主要", "次要", "次要"))]
    two = r.choice([1, 4, 7])
    rows[two][2] = "主要"
    bad = []
    for i, f in zip(r.sample(range(8), 4), ["圆角", "高度", "字号", r.choice(["圆角", "高度"])]):
        col, v = 3 + list(rule).index(f), rule[f]
        rows[i][col] = v + r.choice([-4, -2, 2, 4]) if f != "字号" else v + r.choice([-2, -1, 1, 2])
        bad.append((i, rows[i][0], rows[i][1], f, rows[i][col], v))
    return {"rule": rule, "rows": rows, "bad": sorted(bad), "two": rows[two][0]}


def _claims(p: dict) -> dict:
    """AI 的五條自查結論，其中幾條是錯的。"""
    r = _rng(p, "claims")
    wrong = [True, True, False, False, r.random() < .5]
    r.shuffle(wrong)
    while True:
        fg = "#%02X%02X%02X" % tuple(r.randint(40, 200) for _ in range(3))
        x = ratio(fg, "#FFFFFF")
        if (2.2 < x < 4.3) if wrong[0] else (4.7 < x < 9):
            break
    w, h = r.randint(60, 160), r.randint(28, 42) if wrong[1] else r.randint(44, 56)
    prices = [r.randint(9, 199) for _ in range(4)]
    total = sum(prices) + (r.choice([-20, -10, 10, 20]) if wrong[2] else 0)
    n = r.randint(6, 11)
    head = n + (r.choice([-1, 1, 2]) if wrong[3] else 0)
    size, per = r.choice([14, 15, 16]), r.randint(9, 14)
    room, chars = size * per + r.randint(0, size - 1), per + (r.randint(1, 4) if wrong[4] else -r.randint(0, 3))
    data = [f"正文颜色 {fg}，背景 #FFFFFF，字号 15", f"「提交」按钮宽 {w}、高 {h}", f"四件商品的价格：{'、'.join(map(str, prices))} 元", f"列表里实际有 {n} 条记录",
            f"按钮的文字区宽 {room}，字号 {size}，文字有 {chars} 个汉字（每个汉字的宽度等于字号）"]
    say = ["正文对比度符合 4.5:1 的要求", "「提交」按钮符合 44×44 的要求", f"合计 {total} 元，计算正确", f"标题「共 {head} 条」和列表一致", "按钮文字一行放得下"]
    fix = [f"对比度是 {x:.2f}:1", f"高 {h}，宽 {w}", f"合计是 {sum(prices)} 元", f"实际 {n} 条", f"文字宽 {chars * size}，区域宽 {room}"]
    return {"data": data, "say": say, "fix": fix, "wrong": wrong}


def _g13(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _audit(p)
            return (f"AI 按需求做了一个「{d['name']}」的首页，对照需求验收并改好。\n需求里的功能：{'、'.join(d['feat'])}。\n需求里的规则：{'；'.join(d['spec'])}。\n"
                    f"AI 页面上的功能：{'、'.join(d['feats'])}。\nAI 页面上的文字：{'；'.join(d['facts'])}。\n"
                    "录像里要看到：① 先按 AI 的内容重现这一页；② 逐条对照，标出多出来的、漏掉的、写错的和没有来源的；③ 改好的页面，和需求完全一致；④ 改完从头再对一遍；"
                    "⑤ 说明多出来的功能为什么不能「先留着」；⑥ 写一句下次给 AI 的要求，减少这类问题。\n下方填写：多出来的、漏掉的、写错的、没有来源的各是什么。")

        def expect(p):
            d = _audit(p)
            return f"多出 {'、'.join(d['fake'])}；漏掉 {'、'.join(d['miss'])}；写错的是「{d['wrong']}」，应为「{d['right']}」；没有来源的是「{d['claim']}」"
        return _task("对照需求验收 AI 的页面", stmt, ["多出、漏掉、写错和没有来源的都找齐，没有误报", "改好的页面和需求一致，改完重新核对过", "说明了保留没有的功能会让用户白点、让开发误做；给 AI 的要求具体可用"],
                     expect, "多出、漏掉、写错、没有来源的各是什么")
    if k == 1:
        def stmt(p):
            d = _uniform(p)
            return (f"AI 一次做了 3 页，按钮不统一。对照规则找出来并改好。\n规则：{'，'.join(f'{a} {v}' for a, v in d['rule'].items())}；每页只能有一个主要按钮。\n"
                    f"AI 做的按钮：\n{_csv('页面,按钮文字,类型,' + ','.join(d['rule']), d['rows'])}\n"
                    "录像里要看到：① 逐个对照，标出不符合的地方；② 先做一个按钮组件，再用它重做 3 页；③ 哪一页有两个主要按钮，你保留哪一个、为什么；④ 点选两个改过的按钮，显示它们的数值；"
                    "⑤ 说明为什么用组件改，而不是逐个改数值；⑥ 除了按钮，还应检查页面之间的哪些一致性。\n下方填写：每一处不符合的页面、按钮、现在的值和应有的值，以及哪一页有两个主要按钮。")

        def expect(p):
            d = _uniform(p)
            return "；".join(f"{pg}「{t}」{f} {a}，应为 {b}" for _, pg, t, f, a, b in d["bad"]) + f"；{d['two']}有两个主要按钮"
        return _task("把 AI 做的几页改到统一", stmt, ["不符合的地方全部找齐，没有误报", "三页的按钮都来自同一个组件，数值符合规则，每页一个主要按钮", "说清楚了保留哪个主要按钮的理由，以及用组件改的好处"],
                     expect, "每一处不符合的地方、哪页有两个主要按钮")

    def stmt(p):
        d = _claims(p)
        return (f"AI 做完一页后，自己写了五条检查结论。不要相信它，逐条核对。\n页面数据：\n{_lines(d['data'])}\nAI 的结论（次序和上面对应）：\n{_lines(d['say'])}\n"
                "录像里要看到：① 按数据做出这一页；② 五条逐条核对，对比度要用工具或公式算，尺寸要在设计工具里量，金额要重新加；③ 改好不符合的地方；④ 改后重新核对；"
                "⑤ 说明为什么让同一个 AI 再检查一次还不够。\n下方填写：五条结论各是对还是错、实际的数值，以及你怎样改。")

    def expect(p):
        d = _claims(p)
        return "；".join(f"{i}）{'错' if w else '对'}，{f}" for i, (w, f) in enumerate(zip(d["wrong"], d["fix"]), 1))
    return _task("核对 AI 的自查结论", stmt, ["五条判断和实际数值都正确", "每一条都用工具、测量或重新计算来核对，不是再问一次 AI", "错的都改好并重新核对，对的没有改动"],
                 expect, "五条各是对还是错、实际数值、怎样改")


# ---------------- G1-4 交付規格 ----------------

def _spec(p: dict) -> dict:
    """一張卡片的絕對座標，換算成內邊距、間距和導出尺寸。"""
    r = _rng(p, "spec")
    cx, cy, pad, w = r.randint(10, 40), r.randint(80, 300), r.choice([12, 16, 20]), r.choice([160, 168, 172, 180])
    gaps, hs = [r.choice([4, 6, 8, 10, 12, 16]) for _ in range(3)], [r.randint(90, 140), r.choice([20, 22, 24, 40, 44]), r.choice([18, 20, 24]), r.choice([44, 46, 48])]
    rows, y = [], cy + pad
    for name, h, g in zip(["图片", "标题", "价格", "按钮"], hs, [*gaps, 0]):
        rows.append((name, cx + pad, y, w - 2 * pad, h))
        y += h + g
    return {"rows": [("卡片", cx, cy, w, y + pad - cy), *rows], "pad": pad, "gaps": gaps, "h": y + pad - cy, "img": (w - 2 * pad, hs[0])}


def _accept(p: dict) -> dict:
    """驗收：截圖像素換算成設計尺寸，相差超過 1 的要改。"""
    r = _rng(p, "accept")
    scale = r.choice([2, 3])
    items = [("按钮高度", 44, 52), ("按钮圆角", 6, 14), ("标题字号", 18, 24), ("正文行高", 20, 26), ("卡片间距", 8, 20), ("左右边距", 12, 24), ("图标大小", 20, 28)]
    spec = [(n, r.randint(a, b)) for n, a, b in items]
    off = set(r.sample(range(7), 3))
    rows, bad = [], []
    for i, (n, v) in enumerate(spec):
        real = v + (r.choice([-4, -3, 3, 4, 5]) if i in off else 0)
        rows.append((n, v, real * scale + (r.choice([-1, 0, 1]) if i not in off else 0)))
        if i in off:
            bad.append((n, real, v))
    return {"scale": scale, "rows": rows, "bad": bad}


TITLES = ["周末去海边露营要带的东西清单", "新手怎样挑第一台咖啡机", "三个人合租怎样分水电费最公平", "下雨天带孩子去哪里玩比较好", "旧手机里的照片怎样搬到新电脑"]


def _format(p: dict) -> dict:
    """消息列表的顯示規則：紅點、時間、閱讀數、標題。"""
    r = _rng(p, "format")
    cap, limit = r.choice([9, 99, 999]), r.randint(7, 10)
    nums = [0, r.randint(1, cap), cap + r.randint(1, 400)]
    mins = [r.choice([0]), r.randint(1, 59), r.randint(61, 1439), r.randint(1441, 9000)]
    reads = [r.randint(100, 9999), r.randint(10001, 999999)]
    t = r.choice(TITLES)
    r.shuffle(nums)
    r.shuffle(mins)

    def when(m):
        return "刚刚" if m < 1 else f"{m} 分钟前" if m < 60 else f"{m // 60} 小时前" if m < 1440 else f"{m // 1440} 天前"
    big = reads[1] // 1000
    return {"cap": cap, "limit": limit, "nums": nums, "mins": mins, "reads": reads, "title": t,
            "o1": ["不显示" if n == 0 else f"{cap}+" if n > cap else str(n) for n in nums], "o2": [when(m) for m in mins],
            "o3": [str(reads[0]), f"{big / 10:.1f} 万"], "o4": t if len(t) <= limit else t[:limit - 1] + "…"}


def _g14(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            return ("设计稿里的一张商品卡片只有绝对位置，开发没法照着做。把它写成交付规格。\n"
                    f"1 倍稿的位置和大小：\n{_csv('元素,x,y,宽,高', _spec(p)['rows'])}\n"
                    "录像里要看到：① 按数据重现这张卡片；② 当场算出内边距、上下元素之间的间距和整张卡片的高度；③ 规格图上标出间距、字号、颜色用途和可点范围；④ 写明哪些尺寸固定、哪些跟着内容变，标题变成三行时怎样处理；"
                    "⑤ 导出图片的 2 倍和 3 倍版本，显示文件的像素；⑥ 把图片换成加载失败的样子。\n"
                    "下方填写：内边距、三个间距（图片到标题、标题到价格、价格到按钮）、卡片高度、图片 2 倍和 3 倍的像素。")

        def expect(p):
            d = _spec(p)
            w, h = d["img"]
            return f"内边距四边都是 {d['pad']}；间距依次 {'、'.join(map(str, d['gaps']))}；卡片高 {d['h']}；图片 2 倍 {w * 2}×{h * 2}，3 倍 {w * 3}×{h * 3}"
        return _task("把设计稿写成开发能用的规格", stmt, ["内边距、间距和导出像素都正确", "规格写的是间距和用途名称，不是绝对位置；写明哪些固定、哪些随内容变", "长标题和图片加载失败都有说明"],
                     expect, "内边距、三个间距、卡片高度、两种导出像素")
    if k == 1:
        def stmt(p):
            d = _accept(p)
            return (f"开发做好了一页，你来验收。手机截图是 {d['scale']} 倍图，量到的是像素，要先换算回设计尺寸。\n"
                    f"{_csv('项目,规格,截图量到的像素', d['rows'])}\n规则：换算后和规格相差 1 以内算合格，超过 1 的要改。\n"
                    "录像里要看到：① 当场换算每一项；② 按规格和实际各画一个，并排看出差别；③ 给每个不合格的项目写一条反馈：在哪里、现在多少、应该多少；④ 按影响排出先改哪个，说明理由；"
                    "⑤ 说明除了尺寸，还要在真机上试哪三件事；⑥ 开发说「差几个像素没关系」，你怎样回应。\n下方填写：不合格的项目、实际的设计尺寸和应有的尺寸。")

        def expect(p):
            d = _accept(p)
            return "不合格的是 " + "；".join(f"{n}：实际 {a}，应为 {b}" for n, a, b in d["bad"]) + "；其余合格"
        return _task("验收开发做好的页面", stmt, ["不合格的三项和换算后的尺寸都正确，没有误报", "每条反馈都写明位置、现在多少、应该多少", "说出了要在真机上试的内容，例如长文字、断网、点击反馈；回应对事，说得出影响"],
                     expect, "不合格的项目、实际和应有的尺寸")

    def stmt(p):
        d = _format(p)
        return ("给消息列表写一份文字和数字的显示规格，让开发不用再问。\n规则：\n"
                + _lines([f"未读数：0 不显示；超过 {d['cap']} 显示 {d['cap']}+", "时间：不足 1 分钟显示「刚刚」；不足 1 小时显示「几分钟前」；不足 24 小时显示「几小时前」；再久显示「几天前」，不足一小时或一天的零头舍去",
                          "阅读数：不足 1 万直接显示；1 万或以上显示「几点几万」，保留一位小数，多余的直接舍去，不四舍五入", f"标题：最多 {d['limit']} 个字，超出时显示前 {d['limit'] - 1} 个字加省略号"])
                + f"\n测试数据：\n未读数：{'、'.join(map(str, d['nums']))}\n距离现在的分钟数：{'、'.join(map(str, d['mins']))}\n阅读数：{'、'.join(map(str, d['reads']))}\n标题：{d['title']}\n"
                "录像里要看到：① 当场推出每个数据应显示什么；② 用这些数据画出列表，没有挤在一起或溢出；③ 规格表，每条规则都有例子和刚好在分界上的例子；④ 再找出两种规则没有写到的情况，写明你的处理；"
                "⑤ 说明为什么阅读数不四舍五入时要写明。\n下方填写：每个数据应显示什么，以及你补的两种情况。")

    def expect(p):
        d = _format(p)
        return f"未读数：{'、'.join(d['o1'])}；时间：{'、'.join(d['o2'])}；阅读数：{'、'.join(d['o3'])}；标题：{d['o4']}。没有写到的情况例如：没有标题、时间在将来、阅读数读不到"
    return _task("写清楚文字和数字怎样显示", stmt, ["每个数据的显示都正确", "规格表里每条规则有例子，也有刚好在分界上的例子", "补出了两种规则没有写到的情况，处理方法合理"],
                 expect, "每个数据应显示什么、补的两种情况")


_MAKE: dict[str, Callable[[int], LiveTask]] = dict(zip(SKILLS, (_g01, _g02, _g03, _g04, _g11, _g12, _g13, _g14)))
UI: dict[str, LiveTask] = {f"{s.lower().replace('-', '')}_{k + 1}": f(k) for s, f in _MAKE.items() for k in range(3)}


def keys_of(skill: str) -> list[str]:
    """該技能的 3 個上機題鍵。"""
    return [k for k in UI if k.startswith(skill.lower().replace("-", "") + "_")]


def seed(conn: Connection) -> dict[str, list[int]]:
    """冪等建題並把待審的直接上架（後台下架過的不動）；返回 {技能: 題目 id}。"""
    from . import qbank
    from .models import Question

    out = {s: live_task.seed_questions(conn, s, ACTOR, keys_of(s), "GLIVE") for s in SKILLS}
    for qid in (i for v in out.values() for i in v):
        if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
            qbank.review(conn, qid, "approve", ACTOR, "前期免审")
    return out


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
