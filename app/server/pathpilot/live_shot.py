# 用途：B1-4「檢查鏡頭可用性」現場上機題（2026-12-20，M17-12e）：3 個場景，沿用 live_task 的作答、上傳和評審流程。
#       原來的鏡頭驗收模擬題純 AI 能過一半（第 2 關 4／8、第 3 關 5／8），改作練習；正式考試換成「當場拿到要求，自己用 AI 出鏡頭、逐幀檢查、截取，並連續錄屏」。
#       ① 要求和數據按作答 id 派生（params 只有材料編號 no，題面和參考答案都由 no 重算），每次作答不同；店名和鏡頭都是虛構的。
#       ② AI 視頻工具和剪輯軟件不限，免費額度就夠（最多出 2 條 5 秒鏡頭）；可以用 AI；評審由管理員做，參考答案只給評審員。
#       ③ 算得出的部分由 tests/test_live_shot.py 按題面文字另外重算核對；第 1 題的瑕疵因人而異，沒有固定答案，由評審員對照錄像看。
#       侷限：錄屏不能證明操作的是本人；純 AI 能做到什麼程度沒有測。改已有題面會同時改變已交卷作答的題面，要改請另加新題。
# 用法：cd app/server && .venv/bin/python -m pathpilot.live_shot   （冪等建題並直接上架）
from __future__ import annotations

from typing import Callable

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import live_task
from .live_soft import ACTOR, SOFT_LIMIT_SEC, SOFT_RUBRIC, _lines, _no, _rng
from .live_task import LiveTask

SKILLS = ("B1-4",)
NOTICE = "先过一道选择题，再做上机题：当场拿到要求，用 AI 出镜头、逐帧检查、截取并录屏，限时 2 小时。免费额度和免费软件就够用；可以用 AI，但结果要自己核对"
RULES = (
    "可以先出好镜头、检查好再录；录像里要打开镜头文件，按题目逐项操作，只交一段连续视频，1–10 分钟，不要剪辑",
    "建议用电脑录屏（720p，5 分钟以内通常不超过 95MB）",
    "开头和结尾把挑战码打在记事本上，放在画面里停 2 秒",
    "工具不限：出镜头可以用即梦、可灵等，逐帧看和截取可以用剪映、达芬奇等；可以用 AI，检查和判断要自己完成",
    "镜头里的人和店都用虚构的，不要用真人照片；画面里不要出现密码和真实的个人资料",
)
CATS = ("画面闪烁", "前后变样", "穿模", "文字乱码", "违反物理")


def _task(title: str, stmt: Callable, rubric: list[str], expect: Callable, hint: str) -> LiveTask:
    """組一道上機題（評審表＝兩條通用＋三條本題）。"""
    return LiveTask("上机题：" + title, _no, stmt, SOFT_RUBRIC + rubric, lambda p: "参考：" + expect(p), hint,
                    soft=True, rules=RULES, limit_sec=SOFT_LIMIT_SEC)


# ---------------- ① 自己出兩條鏡頭，逐幀驗收 ----------------

def _make(p: dict) -> dict:
    """鏡頭要求：人物、動作、道具、招牌字和成片需要的秒數；每一樣都是 AI 容易出錯的地方。"""
    r = _rng(p, "shotmake")
    return {"who": r.choice(["戴圆框眼镜的店员", "穿围裙的师傅", "扎马尾的女生", "留短胡子的男生"]),
            "wear": r.choice(["胸前有三颗扣子", "左手戴一只手表", "戴一顶条纹帽子", "围一条红色围巾"]),
            "act": r.choice(["把热水倒进玻璃杯", "把一本书放回书架", "用双手打开一个纸盒", "把一颗苹果放进篮子"]),
            "shop": r.choice(["山野", "晨风", "小满", "青禾"]) + r.choice(["茶铺", "书店", "花房", "面包店"]),
            "need": r.choice([1.5, 2.0, 2.5, 3.0])}


def _t_make() -> LiveTask:
    def stmt(p):
        d = _make(p)
        return ("用 AI 出两条同样要求的镜头，逐帧验收，决定截取还是重做。\n镜头要求：\n"
                f"1. {d['who']}，{d['wear']}\n2. 动作：{d['act']}，动作要做完\n3. 背后的招牌写着“{d['shop']}”\n4. 每条约 5 秒，成片需要其中连续 {d['need']:g} 秒没有问题的画面\n"
                "录像里要看到：① 写给 AI 的提示词，以及两条镜头的文件；② 每条先按正常速度放一遍，再逐帧看人物、手、招牌和物体接触的地方；"
                f"③ 按五类记下每处问题从第几秒到第几秒：{'、'.join(CATS)}，没有的写没有；④ 拿一处正常但容易误会的地方（例如反光、运动模糊），说明为什么不算问题；"
                "⑤ 每条决定截取还是重做：能截取的截出来，从头到尾再放一遍；要重做的，改好提示词里对应的一句。\n"
                "下方填写：每条的问题（时间和类别），每条截取还是重做，截取的起止时间。")

    def expect(p):
        d = _make(p)
        return (f"没有固定答案，请对照录像核对。镜头应有{d['who']}、{d['wear']}、{d['act']}、招牌“{d['shop']}”；截取的一段要连续 {d['need']:g} 秒以上，不含已记下的问题；"
                "重点看手指、招牌文字、物体接触处和人物前后是否一致")
    return _task("出两条镜头，逐帧验收", stmt, ["两条镜头都逐帧看过，录像里看得到的明显问题都记下了，时间和类别正确", "没有把正常的画面当成问题，说得出理由", "截取的一段没有问题、长度够用；重做的改对了提示词里的地方"],
                 expect, "每条的问题，截取还是重做，起止时间")


# ---------------- ② 按驗收記錄算出能用的一段 ----------------

def _cuts(p: dict) -> dict:
    """五條鏡頭的幀率、總幀數、問題區間和需要的秒數；兩頭各讓幾幀後算最長可用段。rows＝[(名稱, fps, 總幀, 區間, 需要秒數)]。"""
    r = _rng(p, "shotcut")
    pad = r.choice([2, 3, 4])
    while True:
        rows, out = [], []
        for name in r.sample(["倒茶", "开门", "翻书", "切面包", "系围裙", "递杯子", "擦桌子", "挂招牌"], 5):
            fps = r.choice([24, 25, 30])
            n = fps * 5
            k = r.choice([1, 2, 2, 3])
            at = sorted(r.sample(range(6, n - 14), k))
            bad = [(a, a + r.randint(2, 9), r.choice(CATS)) for a in at]
            if any(y[0] - x[1] < 8 for x, y in zip(bad, bad[1:])):
                bad = bad[:1]
            a, b = span(n, [x[:2] for x in bad], pad)
            need = r.choice([1.5, 2.0, 2.5, 3.0])
            rows.append((name, fps, n, bad, need))
            out.append((a, b, b - a + 1 >= need * fps))
        free = [gaps(n, [x[:2] for x in bad], pad) for _, _, n, bad, _ in rows]
        clear = all(abs((b - a + 1) / fps - need) > .15 for (a, b, _), (_, fps, _, _, need) in zip(out, rows))
        only = all(len(g) < 2 or g[0][1] - g[0][0] > g[1][1] - g[1][0] + 4 for g in free)      # 最長的一段要唯一
        if clear and only and sum(x[2] for x in out) in (2, 3) and len({x[1] for x in rows}) > 1:
            return {"pad": pad, "rows": rows, "out": out}


def gaps(n: int, bad: list[tuple[int, int]], pad: int) -> list[tuple[int, int]]:
    """各段可用畫面 [起, 止]（含），問題兩側各讓 pad 幀；由長到短。"""
    out, s = [], 1
    for a, b in bad:
        out.append((s, a - 1 - pad))
        s = b + 1 + pad
    out.append((s, n))
    return sorted((g for g in out if g[1] >= g[0]), key=lambda g: g[0] - g[1])


def span(n: int, bad: list[tuple[int, int]], pad: int) -> tuple[int, int]:
    """最長的一段可用畫面。"""
    return gaps(n, bad, pad)[0]


def _t_cuts() -> LiveTask:
    def stmt(p):
        d = _cuts(p)
        rows = [f"{name}：每秒 {fps} 帧，共 {n} 帧；问题在" + "、".join(f"第 {a}–{b} 帧（{c}）" for a, b, c in bad) + f"；成片需要 {need:g} 秒" for name, fps, n, bad, need in d["rows"]]
        return ("按验收记录算出每条镜头能用的一段，再当场截一条给大家看。\n规则：\n"
                f"1. 帧号从 1 开始，区间包含首尾两帧\n2. 问题前后各多让 {d['pad']} 帧，免得截到没看清的画面；镜头的开头和结尾不用让\n3. 只用连续的一段，不拼接、不变速；长度不够就重做\n"
                f"验收记录：\n{_lines(rows)}\n"
                "录像里要看到：① 用表格或程序算出每条最长的可用段，逐条说明算式；② 手算核对其中一条；③ 打开自己用 AI 出的一条镜头（约 5 秒，内容不限），先看清它每秒多少帧、一共多少帧；"
                "④ 逐帧检查这条镜头，按同样的规则截出最长的可用段，截点要准到帧；⑤ 把截好的一段从头到尾放一遍，指出截点前后各是什么画面。\n"
                "下方填写：五条镜头各用第几帧到第几帧、合多少秒，哪几条要重做；自己那条镜头的帧率和截取的帧号。")

    def expect(p):
        d = _cuts(p)
        return "；".join(f"{i}）{row[0]} 第 {a}–{b} 帧，{(b - a + 1) / row[1]:.2f} 秒，{'可用' if ok else '重做'}" for i, (row, (a, b, ok)) in enumerate(zip(d["rows"], d["out"]), 1)) + "（秒数相差 0.05 以内都算对）。自己那条镜头没有固定答案，对照录像核对"
    return _task("算准能用的一段，截到帧", stmt, ["五条镜头的帧号、秒数和去留都正确，手算核对过一条", "看清了自己那条镜头的帧率，截点准到帧，截出的一段没有问题", "说得出为什么要多让几帧，以及每条重做的理由"],
                 expect, "五条的帧号、秒数和去留；自己那条的帧率和截取帧号")


# ---------------- ③ 核對 AI 的驗收結論，定放行的分數 ----------------

def _gate(p: dict) -> dict:
    """AI 給鏡頭打分（越高越可能有問題）和人工複查的結果；cut＝能直接放行的最高分數檔。rows＝[(分數檔, 可用, 有問題)]。"""
    r = _rng(p, "shotgate")
    bands = ["0–19", "20–39", "40–59", "60–79", "80–100"]
    cap, mins = r.choice([2, 3, 4, 5]), r.choice([3, 4, 5, 6])
    while True:
        good = [r.randint(60, 90), r.randint(35, 60), r.randint(18, 34), r.randint(6, 15), r.randint(1, 6)]
        bad = [r.randint(0, 2), r.randint(1, 4), r.randint(5, 12), r.randint(14, 26), r.randint(24, 40)]
        rate, g, b = [], 0, 0
        for x, y in zip(good, bad):
            g, b = g + x, b + y
            rate.append(100 * b / (g + b))
        k = sum(x <= cap for x in rate)
        if k in (1, 2) and rate == sorted(rate) and all(abs(x - cap) > .25 for x in rate):
            break
    miss, wrong = sum(bad[:2]), sum(good[2:])
    return {"cap": cap, "mins": mins, "rows": list(zip(bands, good, bad)), "k": k, "rate": rate[k - 1], "left": sum(good[k:]) + sum(bad[k:]), "miss": miss, "wrong": wrong,
            "missp": 100 * miss / sum(bad), "wrongp": 100 * wrong / sum(good)}


def _t_gate() -> LiveTask:
    def stmt(p):
        d = _gate(p)
        rows = [f"{b} 分：可用 {x} 条，有问题 {y} 条" for b, x, y in d["rows"]]
        return ("AI 会给每条镜头打分，分数越高越可能有问题。先算它准不准，再亲手核对它的结论。\n"
                f"上个月的镜头，人工全部复查过，结果是：\n{_lines(rows)}\n"
                f"要求：\n1. AI 现在把 40 分以上的判为有问题，算出它漏掉了百分之几的问题镜头，又冤枉了百分之几的可用镜头\n2. 重新定放行线：从 0 分往上，最多放行到哪一档，放行的镜头里有问题的才不超过 {d['cap']}%\n"
                f"3. 没有放行的全部人工复查，每条 {d['mins']} 分钟，算出上个月一共要多少小时\n"
                "录像里要看到：① 用表格或程序算出以上结果，并手算核对一个；② 打开自己用 AI 出的一条镜头（约 5 秒，要有人物的手和一块写字的招牌），截几帧交给 AI，请它列出问题；"
                "③ 逐条回到原镜头逐帧核对，每条标明说对了、说错了还是看不出；④ 自己再从头看一遍，找出它漏掉的，没有漏的也要说明看过哪些地方；⑤ 说明只给 AI 看几张截图，哪一类问题它看不出来。\n"
                "下方填写：漏掉和冤枉的百分比，放行到哪一档，复查的小时数；AI 说对几条、说错几条、漏了几条。")

    def expect(p):
        d = _gate(p)
        return (f"漏掉 {d['miss']} 条，{d['missp']:.1f}%；冤枉 {d['wrong']} 条，{d['wrongp']:.1f}%；最多放行到 {d['rows'][d['k'] - 1][0]} 分，放行的镜头里有问题的占 {d['rate']:.1f}%；"
                f"复查 {d['left']} 条，{d['left'] * d['mins'] / 60:.1f} 小时。只看截图看不出闪烁、前后变样和动作是否合理。AI 说对说错几条没有固定答案，对照录像核对")
    return _task("核对 AI 的验收结论", stmt, ["两个百分比、放行的分数档和复查小时数都正确", "AI 的每条结论都回到原镜头逐帧核对过，对错判断和画面一致", "找出了 AI 漏掉的问题，或说清楚看过哪些地方；说得出截图看不出哪类问题"],
                 expect, "两个百分比，放行到哪一档，复查小时数；AI 说对、说错、漏掉几条")


SHOT: dict[str, LiveTask] = {"b14_1": _t_make(), "b14_2": _t_cuts(), "b14_3": _t_gate()}


def seed(conn: Connection) -> dict[str, list[int]]:
    """冪等建題並把待審的直接上架（後台下架過的不動）；返回 {技能: 題目 id}。"""
    from . import qbank
    from .models import Question

    ids = live_task.seed_questions(conn, "B1-4", ACTOR, list(SHOT), "BLIVE")
    for qid in ids:
        if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
            qbank.review(conn, qid, "approve", ACTOR, "前期免审")
    return {"B1-4": ids}


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
