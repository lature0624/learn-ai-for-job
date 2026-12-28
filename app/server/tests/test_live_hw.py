# 用途：C0-2、C0-4 現場上機題測試（M17-12e，2026-12-20）：參考答案按題面文字另外重算；開放狀態和抽題。
import math
import re

from sqlalchemy import select, update

from pathpilot import attempts, live_data, live_fw, live_hw, live_ops, live_soft, live_task, live_ui, skill_seed
from pathpilot import sim_tasks as st
from pathpilot.db import get_engine
from pathpilot.models import Question, Skill

P = [live_hw._no(live_task.attempt_seed(i)) for i in range(1, 300)]


def _st(key):
    t = live_hw.HW[key]
    return [(t.statement(p), t.expect(p).removeprefix("参考：")) for p in P]


def _f(rx, s):
    """按正則取出各組數字。"""
    m = re.search(rx, s)
    assert m, (rx, s)
    return [float(x) for x in m.groups()]


def _w(i):
    """溫升 10°C 的線寬：反過來用二分法解 IPC-2221，和程序的寫法不同。"""
    lo, hi = .01, 10
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if .048 * 10 ** .44 * (mid / .0254 * .035 / .0254) ** .725 > i else (mid, hi)
    return lo


def test_render():
    """題面簡體、不含答案、每次不同；鍵不撞；按錄屏題處理。"""
    from pathpilot.zh import t2s

    others = set(live_task.TASKS) | set(live_soft.SOFT) | set(live_ops.OPS) | set(live_data.DATA) | set(live_ui.UI) | set(live_fw.FW)
    assert not set(live_hw.HW) & others
    for key, t in live_hw.HW.items():
        rows = _st(key)
        assert len(t.rubric) == 5 and len({s for s, _ in rows}) > 285, key
        for s, e in rows:
            assert "参考：" not in s and "下方填写" in s and len(s) < 1200 and "{" not in s + e and t2s(s) == s and t2s(e) == e
        assert all(t2s(x) == x for x in (*t.rubric, t.note_hint, t.title))
        ins = live_task.instance({"id": 5}, live_task.content_for(key))
        assert ins["soft"] and ins["rules"] == list(live_hw.PCB_RULES if key.startswith("c02") else live_hw.CAD_RULES)
    assert all(t2s(x) == x for x in (*live_hw.PCB_RULES, *live_hw.CAD_RULES, live_hw.NOTICE))
    assert abs(_w(1) - .30) < .005 and abs(_w(2) - .78) < .01      # 已知值：1 A 約 0.30 mm、2 A 約 0.78 mm


def test_board():
    """線寬和孔距；四個網絡在 U1 各一腳、J2 各一針。"""
    for s, e in _st("c02_1"):
        length, width, edge = _f(r"板子：(\d+) × (\d+) mm.*?都是 ([\d.]+) mm", s)
        a1, a2 = _f(r"主线要走 ([\d.]+) A", s) + _f(r"需求改成 ([\d.]+) A", s)
        w1, w2 = _f(r"最小线宽 ([\d.]+) mm 和 ([\d.]+) mm", e)
        assert abs(w1 - _w(a1)) < .015 and abs(w2 - _w(a2)) < .015 and a1 < a2
        assert _f(r"中心距 ([\d.]+) mm 和 ([\d.]+) mm", e) == [length - 2 * edge, width - 2 * edge]
        u1 = re.findall(r"(\d) 脚接 (\w+)", s)
        j2 = re.search(r"J2（4 针）依次接 (.+)", s).group(1).split("、")
        assert sorted(x for _, x in u1) == sorted(j2) == ["GND", "SCL", "SDA", "VCC"] and len({n for n, _ in u1}) == 4


def test_wire():
    """按芯片資料逐條判對錯，和參考答案的 3 條一致；改好的寫法本身也合格。"""
    def fine(x, addr, ma):
        if "VCC 脚" in x and "电容" in x:
            return "一端接 VCC 脚，一端接地" in x
        if "（VCC）" in x:
            return x.endswith("接 3.3V")
        if "（GND）" in x:
            return "悬空" not in x
        if "SDA" in x or "SCL" in x:
            return x.endswith("上拉到 3.3V")
        if "ADDR" in x:
            return x.endswith("接 3.3V") == (addr == "0x49")
        if "RST" in x:
            return x.endswith("上拉到 3.3V")
        return abs((3.3 - 2.0) / _f(r"经 (\d+) Ω", x)[0] * 1000 - ma) < .05

    for s, e in _st("c02_2"):
        addr, ma = re.search(r"本板要用 (0x\d+)", s).group(1), _f(r"要求电流 ([\d.]+) mA", s)[0]
        rows = re.findall(r"^\d\. (.+)$", s, re.M)
        fix = {int(i): x for i, x in re.findall(r"第 (\d) 条应为「(.+?)」", e)}
        assert len(rows) == 8 and {i for i, x in enumerate(rows, 1) if not fine(x, addr, ma)} == set(fix) and len(fix) == 3
        assert all(fine(x, addr, ma) for x in fix.values())


def test_power():
    """兩條線各按溫升、壓降另算；一條由溫升決定，一條由壓降決定。"""
    for s, e in _st("c02_3"):
        why = set()
        for n in "AB":
            i, length, mv = _f(rf"供电线 {n}：电流 ([\d.]+) A，走线长 (\d+) mm，线上的压降不超过 (\d+) mV", s)
            t, v, top = _f(rf"供电线 {n} 按温升 ([\d.]+) mm、按压降 ([\d.]+) mm，至少取 ([\d.]+) mm", e)
            ohm = 1.72e-8 * (length / 1000) / (v / 1000 * .035 / 1000)
            assert abs(t - _w(i)) < .015 and abs(i * ohm * 1000 - mv) < mv * .05 and top == max(t, v) and abs(t - v) > .1
            why.add(t > v)
            assert length + 10 < _f(r"一块 (\d+) ×", s)[0]
        assert why == {True, False}


def test_bracket():
    """體積用逐層切片的辦法另算；孔不碰三角筋和邊。"""
    for s, e in _st("c04_1"):
        length, width, t = _f(r"左右长 (\d+)，前后宽 (\d+)，厚 (\d+)", s)
        high, r, g = _f(r"总高 (\d+)", s) + _f(r"居中，厚 (\d+)", s) + _f(r"直角边都是 (\d+)", s)
        d1, a, b = _f(r"直径 ([\d.]+)，孔中心离左边、右边各 (\d+)，离前边 (\d+)", s)
        d2, c = _f(r"直径 (\d+)，左右居中，孔中心离底板底面 (\d+)", s)
        rho, t2 = _f(r"密度 ([\d.]+)", s) + _f(r"板厚改成 (\d+)", s)
        for word, k in (("改之前", t), ("改之后", t2)):
            n = 400
            rib = sum(g * (1 - (i + .5) / n) * r * g / n for i in range(n))
            vol = (length * width - 2 * math.pi * (d1 / 2) ** 2) * k + (length * (high - k) - math.pi * (d2 / 2) ** 2) * k + rib
            v, m = _f(word + r" ([\d.]+) cm³、([\d.]+) g", e)
            assert abs(v - vol / 1000) < .02 and abs(m - vol / 1000 * rho) < .1
            assert c - d2 / 2 > k + g and c + d2 / 2 < high and b + d1 / 2 < width - k and a + d1 / 2 < length / 2 - r


def test_case():
    """外形、凸邊、兩次高度和體積；換高元件後一定會撞到蓋子；螺絲柱不碰側壁。"""
    for s, e in _st("c04_2"):
        bl, bw, m, tall = _f(r"电路板：(\d+) × (\d+)，厚 1.6.*?都是 ([\d.]+)；板面上最高的元件高 (\d+)", s)
        t, gap, h, od, d, top = _f(r"底厚都是 ([\d.]+)，.*?留 ([\d.]+) 间隙；.*?起高 ([\d.]+)，外径 (\d+)，中间的孔直径 ([\d.]+)、.*?上沿 ([\d.]+)", s)
        tall2 = _f(r"换成高 (\d+) 的", s)[0]
        assert tall2 - tall > top and gap + m > od / 2 and (od - d) / 2 >= 1.25
        ln, wd, hi, vol, lip1, lip2, hi2, vol2 = _f(r"盒身 ([\d.]+) × ([\d.]+) × ([\d.]+) mm、([\d.]+) cm³；凸边外侧 ([\d.]+) × ([\d.]+) mm；改之后高 ([\d.]+) mm、([\d.]+) cm³", e)
        near = lambda x, y: abs(x - y) < .006  # noqa: E731
        assert near(ln, bl + 2 * gap + 2 * t) and near(wd, bw + 2 * gap + 2 * t) and near(lip1, ln - 2 * t - .4) and near(lip2, wd - 2 * t - .4)
        for q, k, v in ((hi, tall, vol), (hi2, tall2, vol2)):
            assert near(q, t + h + 1.6 + k + top)
            walls = 2 * t * (ln + wd - 2 * t) * (q - t)      # 四面側壁
            assert abs(v * 1000 - (ln * wd * t + walls + 4 * h * math.pi * (od ** 2 - d ** 2) / 4)) < 6


def test_mount():
    """按要求逐個判 AI 的尺寸，錯的 3 個和參考答案一致；螺絲長度只有一個可選。"""
    for s, e in _st("c04_3"):
        body, boss, pitch, deep = _f(r"机身 ([\d.]+) × .*?直径 ([\d.]+)、高 2 .*?中心距 (\d+)，孔深 ([\d.]+)", s)
        t, rim, f, edge = _f(r"安装板厚 (\d+)，.*?多出 (\d+)", s) + _f(r"固定孔直径 ([\d.]+)，孔中心离相邻两条边都是 (\d+)", s)
        lo, top = _f(r"拧入至少 (\d+)，最多 (\d+)", s)
        screws = [x for x in (6, 8, 10, 12, 14) if lo <= x - t <= top]
        side = body + 2 * rim
        want = [side, boss + .5, pitch, 3.4, side - 2 * edge, f, screws[0]]
        ai = [float(x) for x in re.findall(r"^\d\. \D+([\d.]+)$", s.split("AI 给的尺寸：")[1], re.M)]
        fix = {int(i): float(v) for i, v in re.findall(r"第 (\d) 个\D+应为 ([\d.]+?)[；。]", e)}
        assert len(screws) == 1 and top < deep and len(ai) == 7 and ai[6] in (6, 8, 10, 12, 14)
        assert fix == {i: w for i, (w, g) in enumerate(zip(want, ai), 1) if w != g} and len(fix) == 3
        vol = t * (side ** 2 - math.pi * ((want[1] / 2) ** 2 + 4 * 1.7 ** 2 + 4 * (f / 2) ** 2))
        assert abs(_f(r"体积 ([\d.]+) cm³", e)[0] - vol / 1000) < .006
        assert pitch / 2 * 2 ** .5 > want[1] / 2 + 1.7 + 1 and side / 2 - edge - f / 2 > body / 2      # 孔不相碰，固定螺絲不被機身擋住


def test_open(monkeypatch):
    """兩項技能各有 3 道上機題可抽，模擬題不再抽到，組合改為選擇題＋上機題。"""
    s = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: s)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題
    with get_engine().connect() as c:
        skill_seed.seed(c)
        c.execute(update(Question).where(Question.skill_code.in_(live_hw.SKILLS), Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        first = live_hw.seed(c)
        assert live_hw.seed(c) == first
        st.seed(c)
        for code in live_hw.SKILLS:
            assert len(first[code]) == 3 == attempts.skill_question_count(c, code, hands_on=True)
            ids = attempts.candidate_questions(c, 0, code)
            assert set(c.execute(select(Question.qtype).where(Question.id.in_(ids))).scalars()) == {"choice", "live_task"}
            combo, desk = c.execute(select(Skill.verify_combo, Skill.needs_desktop).where(Skill.code == code)).one()
            assert combo == skill_seed.MICRO1_WORK1 and desk
        c.rollback()
