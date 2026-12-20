# 用途：C0-3「嵌入式 C 固件」現場上機題（2026-12-20，M17-12d）：3 個場景，沿用 live_task 的作答、上傳和評審流程。
#       原來的固件調試模擬題純 AI 能過，改作練習；正式考試換成「當場拿到一份需求，自己寫、自己跑、自己測，並連續錄屏」。
#       ① 需求和數據按作答 id 派生（params 只有材料編號 no，題面和參考答案都由 no 重算），每次作答不同。
#       ② 用真板或免費的網頁模擬器（例如 Wokwi）都可以；可以用 AI；評審由管理員做，參考答案只給評審員。
#       ③ 參考答案由程序算出；tests/test_live_fw.py 按題面文字另外重算一遍核對。
#       侷限：錄屏不能證明操作的是本人；純 AI 能做到什麼程度沒有測。改已有題面會同時改變已交卷作答的題面，要改請另加新題。
# 用法：cd app/server && .venv/bin/python -m pathpilot.live_fw   （冪等建題並直接上架）
from __future__ import annotations

from typing import Callable

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import live_task
from .live_soft import ACTOR, SOFT_LIMIT_SEC, SOFT_RUBRIC, _no, _rng
from .live_task import LiveTask

SKILLS = ("C0-3",)
NOTICE = "先过一道选择题，再做上机题：当场拿到需求，自己写程序、运行、测试并录屏，限时 2 小时。用开发板或免费的网页模拟器都可以；可以用 AI，但结果要自己核对"
FW_RULES = (
    "可以先写好、试好再录；录像里要把程序重新运行一遍，按题目逐项测试，只交一段连续视频，1–10 分钟，不要剪辑",
    "用网页模拟器就录屏（720p，5 分钟以内通常不超过 95MB）；用真板就拍清楚开发板、按键和灯，串口输出也要入镜",
    "开头和结尾出示挑战码：打在记事本上，或写在纸上，在画面里停 2 秒",
    "开发板和模拟器不限，例如 Arduino、ESP32、STM32，或免费的网页模拟器 Wokwi；可以用 AI 写代码，测试和核对要自己完成",
    "真板只用 USB 供电，不接市电；画面里不要出现密码、密钥和真实的个人资料",
)
STATES = ("关", "弱光", "强光")


def _task(title: str, stmt: Callable, rubric: list[str], expect: Callable, hint: str) -> LiveTask:
    """組一道上機題（評審表＝兩條通用＋三條本題）。"""
    return LiveTask("上机题：" + title, _no, stmt, SOFT_RUBRIC + rubric, lambda p: "参考：" + expect(p), hint,
                    soft=True, rules=FW_RULES, limit_sec=SOFT_LIMIT_SEC)


# ---------------- 1 一個按鍵控制燈 ----------------

def _key(p: dict) -> dict:
    """消抖、長按、亮度和一串按壓；out＝每次按完的狀態。"""
    r = _rng(p, "fwkey")
    deb, long, duty = r.choice([20, 30, 40, 50]), r.choice([800, 1000, 1200, 1500]), (r.choice([10, 15, 20, 25]), r.choice([70, 80, 90]))
    short = lambda: r.randint(deb * 3, long // 2)  # noqa: E731
    hold = [short(), r.randint(4, deb - 8), short(), long + r.randint(200, 900), short(), short(), short()]
    tail = hold[1:]
    r.shuffle(tail)
    hold = [hold[0], *tail]
    s, out = 0, []
    for h in hold:
        s = s if h < deb else 0 if h >= long else (s + 1) % 3
        out.append(STATES[s])
    return {"deb": deb, "long": long, "duty": duty, "pwm": [round(255 * d / 100) for d in duty], "hold": hold, "out": out}


def _t_key() -> LiveTask:
    def stmt(p):
        d = _key(p)
        return ("写一段固件，用一个按键控制一盏灯，并当场测试。\n"
                f"需求：\n1. 短按依次切换：关 → 弱光 → 强光 → 关\n2. 按住满 {d['long']} 毫秒算长按，不管什么状态都关灯\n3. 按下不足 {d['deb']} 毫秒算抖动，不理会\n"
                f"4. 弱光亮度 {d['duty'][0]}%，强光亮度 {d['duty'][1]}%，用 PWM 调光\n5. 每次状态改变，串口打印一行\n"
                f"测试：从关灯开始，依次按住这么多毫秒：{'、'.join(map(str, d['hold']))}。\n"
                "录像里要看到：① 接线，按键用上拉还是下拉，为什么；② 先推出每次按完应该是什么状态，再测试。手按不准的时长，用程序模拟按键输入；③ 串口结果和推算逐条对照；"
                "④ 指出代码里消抖、长按各在哪几行；⑤ 把消抖时间临时改成 0，再按几次或再跑一遍，说明有什么不同，然后改回来。\n"
                "下方填写：每次按完的状态，弱光和强光的 PWM 数值（按 0–255 算）。")

    def expect(p):
        d = _key(p)
        return f"依次为 {'、'.join(d['out'])}；PWM 弱光 {d['pwm'][0]}、强光 {d['pwm'][1]}（相差 2 以内都算对）。按键接地用上拉、接电源用下拉"
    return _task("用一个按键控制灯", stmt, ["每次按完的状态和两个 PWM 数值都正确，是程序当场跑出来的", "抖动不误触发，长按只触发一次，松手后不会再多算一次短按",
                                            "能指出消抖和长按的代码，说得出消抖改成 0 的影响"], expect, "每次按完的状态、两个 PWM 数值")


# ---------------- 2 電池低電量報警 ----------------

def _bat(p: dict) -> dict:
    """分壓、兩個門限和一串讀數；連續 3 次才改變狀態。"""
    r = _rng(p, "fwbat")
    r1, r2 = r.choice([(100, 100), (200, 100), (150, 100), (220, 100)])
    low = r.choice([3.0, 3.1, 3.2, 3.3])
    high = round(low + r.choice([.2, .3]), 1)
    cnt = lambda v: round(v * r2 / (r1 + r2) / 3.3 * 4095)  # noqa: E731
    lo, hi = cnt(low), cnt(high)
    below, mid, above = (lambda: lo - r.randint(15, 60)), (lambda: r.randint(lo + 12, hi - 12)), (lambda: hi + r.randint(15, 60))
    rows = [above(), below(), below(), above(), below(), below(), below(), mid(), above(), above(), mid(), above(), above(), above()]
    on, n, out = False, 0, []
    for x in rows:
        n = n + 1 if (x > hi if on else x < lo) else 0
        if n == 3:
            on, n = not on, 0
        out.append("响" if on else "停")
    return {"r1": r1, "r2": r2, "low": low, "high": high, "lo": lo, "hi": hi, "rows": rows, "out": out,
            "on": out.index("响") + 1, "off": len(out) - out[::-1].index("响") + 1}


def _t_bat() -> LiveTask:
    def stmt(p):
        d = _bat(p)
        return ("写一段固件，监测电池电压，电量低时报警，并当场测试。\n"
                f"电路：电池经两个电阻分压后接到 ADC，上面的电阻 {d['r1']} kΩ，下面的 {d['r2']} kΩ；ADC 是 12 位（0–4095），参考电压 3.3 V。\n"
                f"需求：\n1. 电池电压低于 {d['low']:.1f} V，连续 3 次读数都这样，才开始报警\n2. 报警后，高于 {d['high']:.1f} V，连续 3 次读数都这样，才停止\n3. 中间只要有一次不满足，就重新数\n"
                f"测试读数（依次送进程序，代替真实的 ADC）：{'、'.join(map(str, d['rows']))}\n"
                "录像里要看到：① 当场算出两个门限对应的读数；② 程序逐条处理这些读数，串口打印第几次、读数、是否报警；③ 和你推算的结果对照；"
                "④ 用可调电阻或模拟器的旋钮接上真的 ADC 输入，慢慢调低再调高，看到报警开始和停止；⑤ 把两个门限临时改成一样，说明读数在门限附近晃动时会怎样，然后改回来。\n"
                "下方填写：两个门限的读数，第几次读数后开始报警、第几次后停止。")

    def expect(p):
        d = _bat(p)
        return f"门限读数 {d['lo']} 和 {d['hi']}（相差 5 以内都算对）；第 {d['on']} 次读数后开始报警，第 {d['off']} 次后停止；前面只连续 2 次偏低，不报警"
    return _task("做一个低电量报警", stmt, ["两个门限的读数、报警开始和停止的时刻都正确", "连续 3 次的计数会重新开始，没有因为一两次读数误报警", "真的 ADC 输入也试过，说得出为什么要用两个不同的门限"],
                 expect, "两个门限的读数、第几次开始和停止")


# ---------------- 3 幾件事同時做，互不卡住 ----------------

def _multi(p: dict) -> dict:
    """兩盞燈和一個計數；計數按整段時間算，millis 回繞的經過時間另算。"""
    r = _rng(p, "fwmulti")
    a, b = r.choice([200, 250, 300, 400]), r.choice([700, 900, 1100, 1300])
    sec = r.choice([20, 25, 30])
    b2 = r.choice([x for x in (500, 600, 800) if x != b])
    left, now = r.randint(1, 9) * 1000 + r.randint(0, 999), r.randint(1, 9) * 1000 + r.randint(0, 999)
    n = lambda t: sec * 1000 // t  # noqa: E731
    return {"a": a, "b": b, "b2": b2, "sec": sec, "na": n(a), "nb": n(b), "nb2": n(b2), "last": 2 ** 32 - left, "now": now, "gap": left + now}


def _t_multi() -> LiveTask:
    def stmt(p):
        d = _multi(p)
        return ("写一段固件，让三件事同时进行、互不卡住，并当场测试。\n"
                f"需求：\n1. 灯 A 每 {d['a']} 毫秒翻转一次（亮变灭、灭变亮都算一次）\n2. 灯 B 每 {d['b']} 毫秒翻转一次\n3. 按键随时有反应：按下后 50 毫秒内，串口打印一行\n"
                f"4. 运行满 {d['sec']} 秒时，串口打印灯 A、灯 B 各翻转了几次\n再改一次需求：灯 B 改为每 {d['b2']} 毫秒翻转一次，其余不变。\n"
                "录像里要看到：① 程序没有用 delay 等待，指出每件事的计时在哪一行；② 运行得到第一次的次数，和你算的对照；③ 两盏灯闪的时候连按几次键，每次都有反应；④ 改需求时改了哪几行，再运行得到第二次的次数；"
                f"⑤ millis() 存在 32 位无符号数里，约 49.7 天后从 0 重新数。上次记下 {d['last']}，现在读到 {d['now']}，当场用程序算出过了多少毫秒，说明为什么要写成「现在减上次」。\n"
                "下方填写：两次运行中灯 A、灯 B 的翻转次数，以及第 ⑤ 步的毫秒数。")

    def expect(p):
        d = _multi(p)
        return (f"第一次 A {d['na']} 次、B {d['nb']} 次；改后 A {d['na']} 次、B {d['nb2']} 次（每个数差 1 次都算对，因为结束那一刻可能刚好要翻转）；经过 {d['gap']} 毫秒")
    return _task("让几件事同时进行", stmt, ["两次运行的翻转次数和经过的毫秒数都正确", "没有用 delay 卡住程序，灯在闪的时候按键仍然每次都有反应", "改需求只动了相关的行，说得出为什么计时要用减法"],
                 expect, "两次的翻转次数、经过的毫秒数")


FW: dict[str, LiveTask] = {"c03_1": _t_key(), "c03_2": _t_bat(), "c03_3": _t_multi()}


def seed(conn: Connection) -> dict[str, list[int]]:
    """冪等建題並把待審的直接上架（後台下架過的不動）；返回 {技能: 題目 id}。"""
    from . import qbank
    from .models import Question

    out = {"C0-3": live_task.seed_questions(conn, "C0-3", ACTOR, list(FW), "CLIVE")}
    for qid in out["C0-3"]:
        if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
            qbank.review(conn, qid, "approve", ACTOR, "前期免审")
    return out


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
