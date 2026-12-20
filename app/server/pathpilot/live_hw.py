# 用途：C0-2「PCB 佈局與規格」、C0-4「3D 結構建模」現場上機題（2026-12-20，M17-12e）：每項 3 個場景，沿用 live_task 的作答、上傳和評審流程。
#       原來的佈線和外殼建模模擬題純 AI 能過，改作練習；正式考試換成「當場拿到一份需求，用免費的設計軟件自己畫、自己檢查，並連續錄屏」。
#       ① 尺寸和接線按作答 id 派生（params 只有材料編號 no，題面和參考答案都由 no 重算），每次作答不同；芯片、電機和設備都是虛構的。
#       ② 軟件不限，免費的就能做（KiCad、嘉立創 EDA；FreeCAD、Onshape）；可以用 AI；評審由管理員做，參考答案只給評審員。
#       ③ 參考答案由程序算出；tests/test_live_hw.py 按題面文字另外重算一遍核對。線寬公式為 IPC-2221 外層銅：I = 0.048 × ΔT^0.44 × A^0.725（A 為截面積，平方密耳）。
#       侷限：錄屏不能證明操作的是本人；純 AI 能做到什麼程度沒有測。改已有題面會同時改變已交卷作答的題面，要改請另加新題。
# 用法：cd app/server && .venv/bin/python -m pathpilot.live_hw   （冪等建題並直接上架）
from __future__ import annotations

import math
from typing import Callable

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import live_task
from .live_soft import ACTOR, SOFT_LIMIT_SEC, SOFT_RUBRIC, _lines, _no, _rng
from .live_task import LiveTask

SKILLS = ("C0-2", "C0-4")
NOTICE = "先过一道选择题，再做上机题：当场拿到需求，用设计软件画出来、检查并录屏，限时 2 小时。免费软件就能做；可以用 AI，但结果要自己核对"
_COMMON = ("可以先画好、试好再录；录像里要打开你的文件，按题目逐项操作和检查，只交一段连续视频，1–10 分钟，不要剪辑",
           "建议用电脑录屏（720p，5 分钟以内通常不超过 95MB）", "开头和结尾把挑战码打在记事本上，放在画面里停 2 秒")
PCB_RULES = (*_COMMON, "软件不限，例如免费的 KiCad 或嘉立创 EDA；可以用 AI 帮忙，画图和检查要自己完成", "画面里不要出现密码和真实的个人资料")
CAD_RULES = (*_COMMON, "软件不限，例如免费的 FreeCAD 或 Onshape；可以用 AI 帮忙，建模和检查要自己完成", "画面里不要出现密码和真实的个人资料")


def _task(title: str, stmt: Callable, rubric: list[str], expect: Callable, hint: str, rules: tuple) -> LiveTask:
    """組一道上機題（評審表＝兩條通用＋三條本題）。"""
    return LiveTask("上机题：" + title, _no, stmt, SOFT_RUBRIC + rubric, lambda p: "参考：" + expect(p), hint,
                    soft=True, rules=rules, limit_sec=SOFT_LIMIT_SEC)


def width_temp(amp: float, rise: float = 10) -> float:
    """外層 1 oz 銅按溫升算的最小線寬（mm，IPC-2221）。"""
    area = (amp / (.048 * rise ** .44)) ** (1 / .725)
    return area / 1.378 / 39.37


def width_drop(amp: float, length: float, mv: float) -> float:
    """按壓降算的最小線寬（mm）：銅電阻率 1.72e-8 Ω·m、厚 0.035 mm。"""
    return amp * 1.72e-5 * length / (.035 * mv / 1000)


# ---------------- C0-2 ① 畫一塊傳感器小板 ----------------

def _board(p: dict) -> dict:
    r = _rng(p, "hwboard")
    pins = r.sample(range(1, 9), 4)
    nets = ["VCC", "GND", "SDA", "SCL"]
    j2 = nets[:]
    r.shuffle(j2)
    a1, a2 = r.choice([(1, 2), (1, 2.5), (1.5, 2.5), (1.5, 3), (2, 3)])
    return {"L": r.randrange(36, 51, 2), "W": r.randrange(26, 35, 2), "edge": r.choice([3, 3.5, 4]), "u1": sorted(zip(pins, nets)), "j2": j2,
            "j1": r.choice([["VCC", "GND"], ["GND", "VCC"]]), "a1": a1, "a2": a2, "gap": r.choice([.2, .25]), "near": r.choice([3, 4])}


def _t_board() -> LiveTask:
    def stmt(p):
        d = _board(p)
        return (f"画一块双层传感器小板，并做到设计规则检查（DRC）没有错误。\n板子：{d['L']} × {d['W']} mm，四角各一个直径 3.2 mm 的安装孔，孔中心离相邻两条边都是 {d['edge']:g} mm。\n"
                f"接线：\nJ1（2 针）依次接 {'、'.join(d['j1'])}\nJ2（4 针）依次接 {'、'.join(d['j2'])}\nU1（SOIC-8 封装）：" + "，".join(f"{n} 脚接 {x}" for n, x in d["u1"]) + "，其余脚悬空\n"
                f"C1（100 nF）接在 VCC 和 GND 之间；R1、R2（4.7 kΩ）分别把 SDA、SCL 上拉到 VCC\n"
                f"规格：最小间距 {d['gap']:g} mm；J1 到 J2 的 VCC 和 GND 主线要走 {d['a1']:g} A，按外层 1 oz 铜、温升 10°C 用 IPC-2221 算最小线宽，接到 U1、C1、R1、R2 的支线可以细一些；C1 离 U1 的 VCC 脚不超过 {d['near']} mm。\n"
                "录像里要看到：① 原理图和接线；② 线宽是怎么算的，板上的主线实际多宽；③ 当场运行 DRC，没有错误，也没有没连上的线；"
                f"④ 故意把一根线挪近旁边的焊盘，再跑一次 DRC，看到报错后改回来；⑤ 需求改成 {d['a2']:g} A，重新算线宽，改好主线再跑一次 DRC；⑥ 3D 视图。\n"
                "下方填写：两种电流的最小线宽，左右和前后两个方向的安装孔中心距。")

    def expect(p):
        d = _board(p)
        return (f"最小线宽 {width_temp(d['a1']):.2f} mm 和 {width_temp(d['a2']):.2f} mm（相差 0.03 以内都算对，板上的线可以更宽）；"
                f"安装孔中心距 {d['L'] - 2 * d['edge']:g} mm 和 {d['W'] - 2 * d['edge']:g} mm")
    return _task("画一块传感器小板", stmt, ["接线和题目一致，尺寸、安装孔和线宽正确", "DRC 是当场跑的，没有错误和未连接；故意改错后能看到报错，并改了回来", "去耦电容紧靠芯片，改电流后只改了相关的线"],
                 expect, "两个最小线宽、两个孔距", PCB_RULES)


# ---------------- C0-2 ② 查出 AI 接線表的錯 ----------------

def _wire(p: dict) -> dict:
    """芯片引腳、AI 的 8 條接線，其中 3 條錯；bad＝[(序號, 正確寫法)]。"""
    r = _rng(p, "hwwire")
    n = dict(zip(("VCC", "GND1", "GND2", "SDA", "SCL", "ADDR", "RST", "LED"), r.sample(range(1, 9), 8)))
    ma, high = r.choice([2, 2.5, 4, 5]), r.random() < .5
    res = round(1.3 / ma * 1000)
    want, other = ("3.3V", "GND") if high else ("GND", "3.3V")
    items = [(f"{n['VCC']} 脚（VCC）接 3.3V", f"{n['VCC']} 脚（VCC）接 5V"),
             (f"{n['GND1']} 脚和 {n['GND2']} 脚（GND）都接地", f"{n['GND1']} 脚（GND）接地，{n['GND2']} 脚（GND）悬空"),
             ("100 nF 电容一端接 VCC 脚，一端接地", "100 nF 电容串在 3.3V 和 VCC 脚之间"),
             (f"{n['SDA']} 脚（SDA）接单片机，用 4.7 kΩ 上拉到 3.3V", f"{n['SDA']} 脚（SDA）接单片机，用 4.7 kΩ 下拉到地"),
             (f"{n['SCL']} 脚（SCL）接单片机，用 4.7 kΩ 上拉到 3.3V", f"{n['SCL']} 脚（SCL）接单片机，用 4.7 kΩ 上拉到 5V"),
             (f"{n['ADDR']} 脚（ADDR）接 {want}", f"{n['ADDR']} 脚（ADDR）接 {other}"),
             (f"{n['RST']} 脚（RST）用 10 kΩ 上拉到 3.3V", f"{n['RST']} 脚（RST）直接接地"),
             (f"3.3V 经 {res} Ω 电阻和指示灯，接到 {n['LED']} 脚（LED）", f"3.3V 经 {max(10, round(res / 10))} Ω 电阻和指示灯，接到 {n['LED']} 脚（LED）")]
    wrong = set(r.sample(range(8), 3))
    rows = [(a, b, i in wrong) for i, (a, b) in enumerate(items)]
    r.shuffle(rows)
    return {"n": n, "ma": ma, "addr": "0x49" if high else "0x48", "rows": [b if w else a for a, b, w in rows], "bad": [(i, a) for i, (a, _, w) in enumerate(rows, 1) if w]}


def _t_wire() -> LiveTask:
    def stmt(p):
        d = _wire(p)
        return ("AI 给一块传感器板写了接线表，里面有 3 条是错的。对照芯片资料找出来、改好，再画成原理图。\n芯片资料（虚构）：\n"
                f"供电和所有引脚的电压都不能超过 3.6V；两个 GND 脚都必须接地；供电脚旁要有 100 nF 去耦电容\nI2C 的 SDA、SCL 要上拉到芯片的供电电压\nADDR 接地时地址是 0x48，接 3.3V 时是 0x49；本板要用 {d['addr']}\n"
                f"RST 为低电平时芯片一直复位，正常工作要保持高电平\nLED 脚导通时相当于接地；指示灯压降 2.0V，要求电流 {d['ma']:g} mA\n"
                f"AI 的接线表：\n{_lines(d['rows'])}\n"
                "录像里要看到：① 逐条对照资料，说明哪 3 条错、会造成什么后果；② 按改好的接线画出原理图，芯片符号的引脚号和接线表一致；③ 当场运行电气规则检查（ERC），逐条说明剩下的提示；"
                "④ 把其中一处改回 AI 的错误写法，再跑一次 ERC，看它能不能查出来，说明为什么不能只靠 ERC，然后改好。\n"
                "下方填写：哪 3 条错，各应该怎么接。")

    def expect(p):
        return "；".join(f"第 {i} 条应为「{a}」" for i, a in _wire(p)["bad"]) + "。其余 5 条没有问题"
    return _task("查出 AI 接线表的错", stmt, ["3 条错误都找对、改对，没有把正确的当成错的", "原理图和改好的接线一致，ERC 是当场跑的，剩下的提示说得清楚", "说得出每处错误的后果，也说得出 ERC 查不出哪一类错"],
                 expect, "哪 3 条错，各应该怎么接", PCB_RULES)


# ---------------- C0-2 ③ 定兩條供電線的寬度並導出生產文件 ----------------

def _power(p: dict) -> dict:
    """兩條線：A 長而壓降要求嚴（壓降決定線寬），B 短而電流大（溫升決定線寬）。"""
    r = _rng(p, "hwpower")
    while True:
        a = (r.choice([.8, 1, 1.2, 1.5]), r.randrange(50, 91, 5), r.randrange(20, 51, 5))
        b = (r.choice([2, 2.5, 3]), r.randrange(10, 26, 5), r.randrange(60, 121, 10))
        wa, wb = (width_temp(a[0]), width_drop(*a)), (width_temp(b[0]), width_drop(*b))
        if wa[1] > wa[0] + .15 and wb[0] > wb[1] + .15 and wa[1] < 4:
            break
    rows = [(*a, *wa), (*b, *wb)]
    if r.random() < .5:
        rows.reverse()
    return {"rows": rows, "L": r.randrange(106, 131, 2), "W": r.randrange(30, 51, 2)}


def _t_power() -> LiveTask:
    def stmt(p):
        d = _power(p)
        return (f"给一块 {d['L']} × {d['W']} mm 的板画两条供电线，定好线宽，并导出生产文件。两条线都走顶层，每条线两端各接一个 2 针插座，另一针接地，底层整面铺地。\n"
                + "\n".join(f"供电线 {n}：电流 {i:g} A，走线长 {ln} mm，线上的压降不超过 {mv} mV" for n, (i, ln, mv, *_) in zip("AB", d["rows"]))
                + "\n计算条件：外层铜厚 0.035 mm（1 oz）；温升不超过 10°C，按 IPC-2221 算；铜的电阻率取 1.72×10⁻⁸ Ω·m；只算供电线本身的压降。\n"
                "录像里要看到：① 每条线按温升和按压降各算一次，说明最后取哪个；② 板上两条线的长度（相差 2 mm 以内）和宽度；③ 当场运行 DRC，没有错误；④ 导出 Gerber 和钻孔文件，用查看器打开，逐层核对板框、顶层、底层、阻焊和钻孔；"
                "⑤ 在查看器里量出两条线的宽度，和设计的对照。\n下方填写：两条线按温升、按压降各需要多宽，最后取多宽。")

    def expect(p):
        return "；".join(f"供电线 {n} 按温升 {t:.2f} mm、按压降 {v:.2f} mm，至少取 {max(t, v):.2f} mm（由{'压降' if v > t else '温升'}决定）" for n, (_, _, _, t, v) in zip("AB", _power(p)["rows"])) + "。相差 0.03 以内都算对，实际可以更宽"
    return _task("定供电线宽并导出生产文件", stmt, ["四个计算结果正确，每条线都取了较宽的那个", "DRC 没有错误，板上的长度和宽度与计算一致", "Gerber 和钻孔文件当场导出、逐层核对，并在查看器里量过宽度"],
                 expect, "两条线各两个算出的宽度和最后取值", PCB_RULES)


# ---------------- C0-4 ① 照圖建支架，再改板厚 ----------------

def _bracket(p: dict) -> dict:
    r = _rng(p, "hwbracket")
    t, t2 = r.choice([(3, 4), (3, 5), (4, 5), (4, 6), (5, 4)])
    g = r.randrange(12, 21, 2)
    d2 = r.choice([6, 8, 10])
    d = {"L": r.randrange(60, 101, 5), "W": r.randrange(34, 51, 2), "t": t, "t2": t2, "g": g, "r": r.choice([4, 5, 6]), "d1": r.choice([4.5, 5.5, 6.5]), "d2": d2,
         "a": r.choice([10, 12, 14]), "b": r.choice([10, 12]), "mat": r.choice([("PETG", 1.27), ("ABS", 1.04), ("铝合金", 2.70)])}
    d["c"] = max(t, t2) + g + d2 // 2 + r.choice([4, 6, 8])
    d["H"] = d["c"] + d2 // 2 + r.choice([8, 10, 12])
    return d


def bracket_volume(d: dict, t: float) -> float:
    """支架體積（mm³）：底板＋立板（扣掉重疊的板厚）＋三角筋－三個孔。"""
    return d["L"] * d["W"] * t + d["L"] * (d["H"] - t) * t + d["g"] ** 2 / 2 * d["r"] - math.pi / 4 * t * (2 * d["d1"] ** 2 + d["d2"] ** 2)


def _t_bracket() -> LiveTask:
    def stmt(p):
        d = _bracket(p)
        return (f"照尺寸建一个 L 形支架，量出体积和质量，再改一次板厚。单位都是 mm。\n底板：左右长 {d['L']}，前后宽 {d['W']}，厚 {d['t']}\n立板：立在底板最后面，左右和底板一样长，厚 {d['t']}，从底板底面量起总高 {d['H']}\n"
                f"三角筋：左右居中，厚 {d['r']}，在底板上面和立板前面之间，两条直角边都是 {d['g']}\n底板两个通孔：直径 {d['d1']:g}，孔中心离左边、右边各 {d['a']}，离前边 {d['b']}\n"
                f"立板一个通孔：直径 {d['d2']}，左右居中，孔中心离底板底面 {d['c']}\n材料：{d['mat'][0]}，密度 {d['mat'][1]:.2f} g/cm³；不倒圆角。\n"
                f"录像里要看到：① 从草图到实体的每一步，尺寸是标注上去的，不是拖出来的；② 软件量出的体积，算出质量；③ 把板厚改成 {d['t2']}（底板和立板一起改，其余尺寸不变），模型自动更新、没有报错，再量一次体积；"
                "④ 导出一张带尺寸的工程图（主视、俯视、侧视），并导出 STEP 文件。\n下方填写：改之前和改之后的体积、质量。")

    def expect(p):
        d = _bracket(p)
        return "；".join(f"{w} {bracket_volume(d, t) / 1000:.2f} cm³、{bracket_volume(d, t) / 1000 * d['mat'][1]:.1f} g" for w, t in (("改之前", d["t"]), ("改之后", d["t2"]))) + "（相差 1% 以内都算对）"
    return _task("照尺寸建支架，再改板厚", stmt, ["两次的体积和质量都正确，是软件当场量出来的", "草图有完整的尺寸标注，改板厚时只改尺寸，模型跟着更新", "工程图三个视图和尺寸齐全，STEP 文件已导出"],
                 expect, "两次的体积和质量", CAD_RULES)


# ---------------- C0-4 ② 給電路板做外殼，裝配檢查 ----------------

def _case(p: dict) -> dict:
    r = _rng(p, "hwcase")
    d = {"bl": r.randrange(56, 91, 2), "bw": r.randrange(36, 57, 2), "m": r.choice([4, 4.5, 5]), "t": r.choice([1.6, 2, 2.4]), "gap": r.choice([.5, .8, 1]), "h": r.choice([3, 3.5, 4]),
         "D": r.choice([5, 6]), "d": r.choice([2, 2.5]), "tall": r.randrange(8, 16), "top": r.choice([1, 1.5, 2])}
    d["tall2"] = d["tall"] + int(d["top"]) + r.choice([2, 3])      # 一定高過原來的上沿，看得到干涉
    d["L"], d["W"] = (round(d[k] + 2 * (d["gap"] + d["t"]), 2) for k in ("bl", "bw"))
    return d


def case_height(d: dict, tall: float) -> float:
    """盒身總高：底板＋柱高＋電路板＋元件＋頂部空隙。"""
    return round(d["t"] + d["h"] + 1.6 + tall + d["top"], 2)


def case_volume(d: dict, high: float) -> float:
    """盒身體積（mm³）：外形減內腔，加四根帶盲孔的柱。"""
    return d["L"] * d["W"] * high - (d["L"] - 2 * d["t"]) * (d["W"] - 2 * d["t"]) * (high - d["t"]) + math.pi * (d["D"] ** 2 - d["d"] ** 2) * d["h"]


def _t_case() -> LiveTask:
    def stmt(p):
        d = _case(p)
        return (f"给一块电路板做盒身和盖子，装起来检查会不会碰。单位都是 mm。\n电路板：{d['bl']} × {d['bw']}，厚 1.6，四角各一个安装孔，孔中心离相邻两条边都是 {d['m']:g}；板面上最高的元件高 {d['tall']}\n"
                f"盒身：壁厚和底厚都是 {d['t']:g}，上面敞开；电路板四周各留 {d['gap']:g} 间隙；四根螺丝柱从底板上面起高 {d['h']:g}，外径 {d['D']}，中间的孔直径 {d['d']:g}、深和柱高相同（不穿透底板），柱中心对准安装孔；电路板平放在柱顶，最高的元件离盒身上沿 {d['top']:g}\n"
                f"盖子：平板厚 {d['t']:g}，外形和盒身一样大；下面一圈高 2 的凸边插进盒身，凸边外侧每边比盒身内壁小 0.2\n"
                "录像里要看到：① 盒身、盖子和电路板（连同最高的元件）都建出来；② 装配在一起，剖开看间隙，运行干涉检查；③ 软件量出盒身的体积；"
                f"④ 最高的元件换成高 {d['tall2']} 的，先让它撞上盖子、看到干涉，再改盒身高度，重新检查并再量一次盒身体积。\n下方填写：盒身外形的长宽高和体积，凸边外侧的长宽，改之后的高度和体积。")

    def expect(p):
        d = _case(p)
        a, b = case_height(d, d["tall"]), case_height(d, d["tall2"])
        lip = [round(d[k] + 2 * d["gap"] - .4, 2) for k in ("bl", "bw")]
        return (f"盒身 {d['L']:g} × {d['W']:g} × {a:g} mm、{case_volume(d, a) / 1000:.2f} cm³；凸边外侧 {lip[0]:g} × {lip[1]:g} mm；改之后高 {b:g} mm、{case_volume(d, b) / 1000:.2f} cm³"
                "（体积相差 1% 以内都算对）")
    return _task("给电路板做外壳并检查装配", stmt, ["外形、凸边和两次的高度、体积都正确", "电路板和最高的元件都建了出来，剖面和干涉检查是当场做的", "换高元件后先看到干涉，再改高度解决，其他尺寸没有乱"],
                 expect, "长宽高和体积、凸边长宽、改之后的高度和体积", CAD_RULES)


# ---------------- C0-4 ③ 改對 AI 給的安裝板尺寸 ----------------

MOTORS = [(28, 23, 22), (35, 26, 22), (42, 31, 22), (56, 47, 38)]      # (機身邊長, 螺絲孔距, 凸台直徑)


def _mount(p: dict) -> dict:
    """AI 給 7 個尺寸，3 個錯；each 正確值由要求唯一推出。"""
    r = _rng(p, "hwmount")
    s, pitch, boss = r.choice(MOTORS)
    s, boss = s + r.choice([0, .5, 1]), boss - r.choice([0, .5, 1])
    grip, t, edge, rim, f = r.choice([4, 5]), r.choice([3, 4, 5, 6]), r.choice([5, 6]), r.choice([11, 12, 13]), r.choice([4.5, 5.5])
    side = s + 2 * rim
    screw = next(x for x in (6, 8, 10, 12, 14) if grip <= x - t <= grip + 1)
    names = ["板的边长", "中心孔直径", "电机螺丝孔的中心距", "电机螺丝孔直径", "四角固定孔的中心距", "四角固定孔直径", "螺丝长度"]
    good = [side, boss + .5, pitch, 3.4, side - 2 * edge, f, screw]
    wrong = [s + rim, boss - .5, pitch + r.choice([-2, 2]), 3, side - edge, f - 1, r.choice([x for x in (6, 8, 10, 12, 14) if x != screw and abs(x - screw) <= 4])]
    bad = sorted(r.sample(range(7), 3))
    return {"s": s, "pitch": pitch, "boss": boss, "grip": grip, "t": t, "edge": edge, "rim": rim, "f": f, "names": names, "good": good,
            "ai": [wrong[i] if i in bad else good[i] for i in range(7)], "bad": bad}


def mount_volume(d: dict) -> float:
    """改對後安裝板的體積（mm³）。"""
    side, c, _, m, _, f, _ = d["good"]
    return (side ** 2 - math.pi / 4 * (c ** 2 + 4 * m ** 2 + 4 * f ** 2)) * d["t"]


def _t_mount() -> LiveTask:
    def stmt(p):
        d = _mount(p)
        return ("AI 给一个电机安装板定了尺寸，其中 3 个是错的。对照要求找出来、改好，建模并装上电机检查。单位都是 mm，电机是虚构的。\n"
                f"电机：机身 {d['s']:g} × {d['s']:g}；正面中间有一个直径 {d['boss']:g}、高 2 的圆凸台；四个 M3 螺丝孔排成正方形，中心距 {d['pitch']}，孔深 {d['grip'] + 1.5:g}\n"
                f"要求：\n1. 正方形安装板厚 {d['t']}，电机居中，板的每条边比机身多出 {d['rim']}\n2. 中心孔比凸台直径大 0.5\n3. M3 螺丝的过孔直径 3.4\n4. 四角固定孔直径 {d['f']:g}，孔中心离相邻两条边都是 {d['edge']}\n"
                f"5. 螺丝穿过安装板拧进电机，拧入至少 {d['grip']}，最多 {d['grip'] + 1}，免得顶到孔底；螺丝长度只有 6、8、10、12、14 可选\n"
                f"AI 给的尺寸：\n{_lines([f'{n} {v:g}' for n, v in zip(d['names'], d['ai'])])}\n"
                "录像里要看到：① 逐条核对，说明哪 3 个错、装的时候会出什么问题；② 按改好的尺寸建安装板，再建一个简单的电机；③ 装配起来，剖开看凸台、螺丝孔和拧入深度，运行干涉检查；"
                "④ 把其中一处改回 AI 的错误尺寸，看装配哪里对不上，再改好；⑤ 软件量出安装板的体积。\n下方填写：哪 3 个错、各应该是多少，以及改好后安装板的体积。")

    def expect(p):
        d = _mount(p)
        return "；".join(f"第 {i + 1} 个{d['names'][i]}应为 {d['good'][i]:g}" for i in d["bad"]) + f"。其余 4 个没有问题；安装板体积 {mount_volume(d) / 1000:.2f} cm³（相差 1% 以内都算对）"
    return _task("改对 AI 给的安装板尺寸", stmt, ["3 个错误都找对、改对，体积正确", "安装板和电机装配在一起，剖面和干涉检查是当场做的", "说得出每个错误装配时会怎样，改回错误尺寸后指得出哪里对不上"],
                 expect, "哪 3 个错、各应该是多少，安装板体积", CAD_RULES)


HW: dict[str, LiveTask] = {"c02_1": _t_board(), "c02_2": _t_wire(), "c02_3": _t_power(), "c04_1": _t_bracket(), "c04_2": _t_case(), "c04_3": _t_mount()}


def seed(conn: Connection) -> dict[str, list[int]]:
    """冪等建題並把待審的直接上架（後台下架過的不動）；返回 {技能: 題目 id}。"""
    from . import qbank
    from .models import Question

    out = {}
    for code in SKILLS:
        key = code.lower().replace("-", "")
        out[code] = live_task.seed_questions(conn, code, ACTOR, [k for k in HW if k.startswith(key)], "CLIVE")
        for qid in out[code]:
            if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
                qbank.review(conn, qid, "approve", ACTOR, "前期免审")
    return out


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
