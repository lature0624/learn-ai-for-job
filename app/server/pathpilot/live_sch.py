# 用途：C0-1「原理圖讀圖與找錯」現場上機題（2026-12-20，M17-12e）：3 個場景，沿用 live_task 的作答、上傳和評審流程。
#       原來的萬用表排故模擬題純 AI 能過，改作練習；正式考試換成「當場拿到一份電路，先算、再用免費的電路仿真軟件搭出來驗證，並連續錄屏」。
#       ① 阻值、電壓和故障按作答 id 派生（params 只有材料編號 no，題面和參考答案都由 no 重算），每次作答不同；電路和設備都是虛構的。
#       ② 軟件不限（網頁版 Falstad、LTspice、KiCad 自帶仿真都可以）；可以用 AI；評審由管理員做，參考答案只給評審員。
#       ③ tests/test_live_sch.py 按題面文字用另一種算法重算核對。元件都按理想值算，不依賴二極管、三極管模型，不同軟件結果一致。
#       侷限：錄屏不能證明操作的是本人；純 AI 能做到什麼程度沒有測。改已有題面會同時改變已交卷作答的題面，要改請另加新題。
# 用法：cd app/server && .venv/bin/python -m pathpilot.live_sch   （冪等建題並直接上架）
from __future__ import annotations

from typing import Callable

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import live_task
from .live_hw import _COMMON
from .live_soft import ACTOR, SOFT_LIMIT_SEC, SOFT_RUBRIC, _lines, _no, _rng
from .live_task import LiveTask

SKILLS = ("C0-1",)
NOTICE = "先过一道选择题或找错题，再做上机题：当场拿到一份电路，先算，再用仿真软件搭出来验证，交截图或链接，限时 2 小时。免费软件就能做；可以用 AI，但结果要自己核对"
RULES = (*_COMMON, "软件不限，例如免费的网页版 Falstad、LTspice 或 KiCad 自带的仿真；可以用 AI 帮忙，搭电路和测量要自己完成", "不要出现密码和真实的个人资料")
E12 = [10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82]


def _task(title: str, stmt: Callable, rubric: list[str], expect: Callable, hint: str) -> LiveTask:
    """組一道上機題（評審表＝兩條通用＋三條本題）。"""
    return LiveTask("上机题：" + title, _no, stmt, SOFT_RUBRIC + rubric, lambda p: "参考：" + expect(p), hint,
                    soft=True, rules=RULES, limit_sec=SOFT_LIMIT_SEC)


def _k(ohm: float) -> str:
    """阻值寫法：1000 Ω 以上寫 kΩ。"""
    return f"{ohm / 1000:g} kΩ" if ohm >= 1000 else f"{ohm:g} Ω"


# ---------------- ① 分壓電路接上負載和濾波電容 ----------------

def _load(p: dict) -> dict:
    """分壓＋負載＋濾波；need＝帶載後最多低 5% 的最小標準阻值，和臨界值拉開 3% 以上。"""
    r = _rng(p, "schload")
    while True:
        v, r1, r2 = r.choice([5, 9, 12]), r.choice(E12) * 100, r.choice(E12) * 100
        rth = r1 * r2 / (r1 + r2)
        rl = r.choice([x * 100 for x in E12 if .8 <= x * 100 / rth <= 4] or [0])
        opts = [x * m for m in (100, 1000, 10000) for x in E12]
        need = next(x for x in opts if x >= 19 * rth)
        prev = max(x for x in opts if x < need)
        if rl and .25 < r2 / (r1 + r2) < .8 and need > 19 * rth * 1.03 and prev < 19 * rth * .97:
            break
    uf = r.choice([1, 2.2, 4.7, 10])
    vo = v * r2 / (r1 + r2)
    return {"v": v, "r1": r1, "r2": r2, "rl": rl, "uf": uf, "vo": vo, "vl": vo * rl / (rl + rth), "tau": rth * uf / 1000, "need": need}


def _t_load() -> LiveTask:
    def stmt(p):
        d = _load(p)
        return ("看懂一个分压电路，先用笔算，再搭出来仿真，两边对上。\n电路：\n"
                f"电源 V1 为 {d['v']} V，负极接地\nR1（{_k(d['r1'])}）接在 V1 正极和 A 点之间\nR2（{_k(d['r2'])}）接在 A 点和地之间\nC1（{d['uf']:g} µF）接在 A 点和地之间，刚通电时没有电\n"
                f"负载 RL（{_k(d['rl'])}）经开关 S1 接在 A 点和地之间，S1 先断开\n"
                "交的内容里要看到：① 先把算式写出来：S1 断开和合上时，A 点稳定后各是多少伏；② 搭好电路，逐个元件指出它在图上的位置和作用；③ 仿真量出这两个电压，和算的对照；"
                "④ S1 断开，从刚通电开始看 A 点的波形，用光标量出升到稳定值 63.2% 用了多少毫秒，说明这个时间由哪些元件决定；"
                "⑤ 负载换多大，A 点合上开关后才最多低 5%：从 E12 系列（10、12、15、18、22、27、33、39、47、56、68、82 及其十倍、百倍……）里选最小的阻值，换上去再量一次；⑥ 把 R2 断开，先说 A 点会变成多少伏，再仿真确认。\n"
                "下方填写：S1 断开和合上时的电压，升到 63.2% 的时间，选出的负载阻值。")

    def expect(p):
        d = _load(p)
        return f"断开 {d['vo']:.2f} V，合上 {d['vl']:.2f} V（相差 1% 以内都算对）；{d['tau']:.2f} ms（相差 3% 以内都算对）；负载最小选 {_k(d['need'])}。R2 断开且 S1 断开时，A 点升到 {d['v']} V"
    return _task("算准分压电路，再仿真验证", stmt, ["两个电压、时间和负载阻值都正确", "电路和题目一致，读数是实际仿真量出来的，并和笔算对照", "说得出负载为什么会拉低电压、时间由什么决定，断开 R2 前先说对了结果"],
                 expect, "两个电压、时间、负载阻值")


# ---------------- ② 查出 AI 電路說明的錯 ----------------

def _valve(p: dict) -> dict:
    """電磁閥驅動板：AI 的 8 條接法，其中 3 條錯；bad＝[(序號, 正確寫法)]。"""
    r = _rng(p, "schvalve")
    v, top = r.choice([(12, 15), (24, 28)])
    ma, low = r.choice([2, 4, 5]), 10 if r.random() < .5 else 20
    up = next(x for x in (39, 47, 56, 68, 82, 100, 120, 150, 180, 220) if top * low / (low + x) <= 3)      # 最高電壓時不超過 3.0 V 的最小上臂
    led = round(1.3 / ma * 1000)
    items = [(f"电磁阀一端接 {v}V，另一端接 Q1 的漏极", "电磁阀一端接 3.3V，另一端接 Q1 的漏极"),
             ("Q1 的源极接地", "Q1 的源极接 3.3V"),
             ("单片机的 IO1 经 100 Ω 电阻接 Q1 的栅极", "单片机的 IO1 经 100 Ω 电阻接 Q1 的漏极"),
             ("Q1 的栅极用 10 kΩ 电阻下拉到地", "Q1 的栅极用 10 kΩ 电阻上拉到 3.3V"),
             (f"二极管 D1 并在电磁阀两端，负极接 {v}V 那一端", f"二极管 D1 并在电磁阀两端，正极接 {v}V 那一端"),
             (f"{v}V 经 {up} kΩ 电阻接单片机的 ADC 脚，ADC 脚再经 {low} kΩ 电阻接地", f"{v}V 经 {low} kΩ 电阻接单片机的 ADC 脚，ADC 脚再经 {up} kΩ 电阻接地"),
             (f"单片机的 IO2 经 {led} Ω 电阻和指示灯接地", f"单片机的 IO2 经 {max(10, round(led / 10))} Ω 电阻和指示灯接地"),
             (f"单片机的地和 {v}V 电源的地连在一起", f"单片机的地和 {v}V 电源的地分开，不相连")]
    wrong = set(r.sample(range(8), 3))
    rows = [(a, b, i in wrong) for i, (a, b) in enumerate(items)]
    r.shuffle(rows)
    return {"v": v, "top": top, "ma": ma, "up": up, "low": low, "adc": top * low / (low + up), "rows": [b if w else a for a, b, w in rows], "bad": [(i, a) for i, (a, _, w) in enumerate(rows, 1) if w]}


def _t_valve() -> LiveTask:
    def stmt(p):
        d = _valve(p)
        return ("AI 给一块电磁阀驱动板写了接法，里面有 3 条是错的。对照要求找出来、改好，再画成原理图并仿真。\n要求和资料（虚构）：\n"
                f"电磁阀用 {d['v']}V 供电，电源最高会到 {d['top']}V；由 N 沟道 MOS 管 Q1 在低端开关，栅极 3.3V 就能完全导通\n单片机用 3.3V 供电，IO1 输出高电平时阀门打开；单片机复位时 IO1 悬空，阀门必须关着\n"
                f"阀门断电时线圈会产生高压，要用二极管续流\n单片机任何引脚的电压都不能超过 3.3V；ADC 脚用来量电源电压，电源最高时不超过 3.0V\n指示灯由 IO2 输出 3.3V 点亮，压降 2.0V，要求电流 {d['ma']} mA\n"
                f"AI 的接法：\n{_lines(d['rows'])}\n"
                "交的内容里要看到：① 逐条对照要求，说明哪 3 条错、会造成什么后果；② 按改好的接法画出完整的原理图（电磁阀可以用电感串电阻代替）；③ 仿真阀门打开、再关断，看 Q1 漏极的电压；"
                "④ 去掉 D1 再关断一次，比较漏极电压的差别，然后改回来；⑤ 电源调到最高，量 ADC 脚的电压。\n下方填写：哪 3 条错，各应该怎么接；电源最高时 ADC 脚的电压。")

    def expect(p):
        d = _valve(p)
        return "；".join(f"第 {i} 条应为「{a}」" for i, a in d["bad"]) + f"。其余 5 条没有问题；电源最高时 ADC 脚 {d['adc']:.2f} V"
    return _task("查出 AI 驱动电路的错", stmt, ["3 条错误都找对、改对，没有把正确的当成错的，ADC 电压正确", "原理图和改好的接法一致，打开和关断是实际仿真的", "说得出每处错误的后果，也看得懂有没有续流二极管时漏极电压的差别"],
                 expect, "哪 3 条错、各应该怎么接，ADC 脚的电压")


# ---------------- ③ 由讀數反推壞了哪個元件 ----------------

FAULTS = [("open", "断开"), ("short", "短路"), ("x10", "阻值变成标称的 10 倍"), ("d10", "阻值只有标称的十分之一")]


def ladder(v: float, rs: list[float]) -> tuple[list[float], float]:
    """三級電阻網絡：返回 ([A, B, C 點電壓], 電源電流 mA)。rs＝R1～R6。"""
    par = lambda a, b: a * b / (a + b)  # noqa: E731
    r1, r2, r3, r4, r5, r6 = rs
    zb = par(r4, r5 + r6)
    za = par(r2, r3 + zb)
    a = v * za / (r1 + za)
    b = a * zb / (r3 + zb)
    return [a, b, b * r6 / (r5 + r6)], v / (r1 + za) * 1000


def broken(rs: list[float], i: int, kind: str) -> list[float]:
    """第 i 個電阻換成故障後的阻值。"""
    return [{"open": 1e12, "short": 1e-3, "x10": x * 10, "d10": x / 10}[kind] if j == i else x for j, x in enumerate(rs)]


def _board(p: dict) -> dict:
    """兩塊同樣的板各壞一個電阻；任何別的單一故障都會和讀數差 0.1 V 以上，所以答案唯一。"""
    r = _rng(p, "schboard")
    while True:
        v, rs = r.choice([9, 12]), [r.choice(E12[:9]) * 100 for _ in range(6)]
        every = {(i, k): ladder(v, broken(rs, i, k)) for i in range(6) for k, _ in FAULTS}
        good = ladder(v, rs)
        clear = [f for f, (u, _) in every.items() if all(max(abs(x - y) for x, y in zip(u, w)) > .1 for w in [good[0], *(g for h, (g, _) in every.items() if h != f)])]
        if len(clear) < 12:
            continue
        one, two = r.sample(clear, 2)
        if one[0] != two[0] and one[1] != two[1]:
            return {"v": v, "rs": rs, "good": good, "bad": [(f, *every[f]) for f in (one, two)]}


def _t_board() -> LiveTask:
    def stmt(p):
        d = _board(p)
        seen = "\n".join(f"{n}号板：A 点 {u[0]:.2f} V，B 点 {u[1]:.2f} V，C 点 {u[2]:.2f} V" for n, (_, u, _) in zip("甲乙", d["bad"]))
        place = ["电源正极和 A 点之间", " A 点和地之间", " A 点和 B 点之间", " B 点和地之间", " B 点和 C 点之间", " C 点和地之间"]
        return ("两块一样的电路板各坏了一个电阻，只有通电时的电压读数。推出坏的是哪个，再仿真证明。\n"
                f"电路（电源 {d['v']} V，负极接地）：\n" + "\n".join(f"R{i}（{_k(x)}）接在{w}" for i, (x, w) in enumerate(zip(d["rs"], place), 1)) + f"\n读数（对地）：\n{seen}\n"
                "每块板只坏一个电阻，可能是：断开、短路、阻值变成标称的 10 倍、阻值只有标称的十分之一。\n"
                "交的内容里要看到：① 搭出没坏的电路，量出 A、B、C 三点的正常电压；② 对比读数，说明怎么一步步缩小范围，不要只把每种情况都试一遍；③ 在仿真里做出你判断的故障，三点电压都和读数对上（相差 0.02 V 以内）；"
                "④ 每块板再试一个你排除掉的故障，指出哪一点的电压对不上；⑤ 量出两块坏板的电源总电流。\n下方填写：正常时三点的电压；两块板各坏了哪个电阻、怎么坏的；两块坏板的电源总电流。")

    def expect(p):
        d = _board(p)
        return "正常时 A、B、C 点 " + "、".join(f"{x:.2f} V" for x in d["good"][0]) + "；" + "；".join(
            f"{n}号板 R{i + 1} {dict(FAULTS)[k]}，总电流 {ma:.2f} mA" for n, ((i, k), _, ma) in zip("甲乙", d["bad"])) + "（电流相差 2% 以内都算对）"
    return _task("由读数反推坏了哪个元件", stmt, ["正常电压、两处故障和总电流都正确", "故障是实际在仿真里做出来的，三点电压和读数对得上", "说得出缩小范围的理由，也指得出被排除的故障哪一点对不上"],
                 expect, "正常的三个电压，两处故障，两个总电流")


SCH: dict[str, LiveTask] = {"c01_1": _t_load(), "c01_2": _t_valve(), "c01_3": _t_board()}


def seed(conn: Connection) -> dict[str, list[int]]:
    """冪等建題並把待審的直接上架（後台下架過的不動）；返回 {技能: 題目 id}。"""
    from . import qbank
    from .models import Question

    ids = live_task.seed_questions(conn, "C0-1", ACTOR, list(SCH), "CLIVE")
    for qid in ids:
        if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
            qbank.review(conn, qid, "approve", ACTOR, "前期免审")
    return {"C0-1": ids}


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
