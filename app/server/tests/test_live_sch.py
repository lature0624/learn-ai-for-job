# 用途：C0-1 現場上機題測試（M17-12e，2026-12-20）：參考答案按題面文字用節點電壓法另外重算；開放狀態和抽題。
import re

from sqlalchemy import delete, insert, select, update

from pathpilot import attempts, live_data, live_fw, live_hw, live_ops, live_sch, live_soft, live_task, live_ui, skill_seed
from pathpilot import sim_tasks as st
from pathpilot.db import get_engine
from pathpilot.models import Question, Skill, TestAttempt, User

P = [live_sch._no(live_task.attempt_seed(i)) for i in range(1, 300)]
E12 = (10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82)


def _st(key):
    t = live_sch.SCH[key]
    return [(t.statement(p), t.expect(p).removeprefix("参考：")) for p in P]


def _f(rx, s):
    """按正則取出各組數字。"""
    m = re.search(rx, s)
    assert m, (rx, s)
    return [float(x) for x in m.groups()]


def _r(x):
    """「4.7 kΩ」「820 Ω」→ 歐姆。"""
    n, u = x.split(" ")
    return float(n) * (1000 if u == "kΩ" else 1)


def _nodes(v, res):
    """節點電壓法解方程（和程序的串並聯寫法不同）：res＝[(節點, 節點, 歐姆)]，節點 V 為電源、G 為地。"""
    free = sorted({n for a, b, _ in res for n in (a, b)} - {"V", "G"})
    m, y = [[0.0] * len(free) for _ in free], [0.0] * len(free)
    for a, b, r in res:
        for x, z in ((a, b), (b, a)):
            if x in free:
                i = free.index(x)
                m[i][i] += 1 / r
                if z == "V":
                    y[i] += v / r
                elif z in free:
                    m[i][free.index(z)] -= 1 / r
    return {"V": v, "G": 0.0, **dict(zip(free, st._solve(m, y)))}


def test_render():
    """題面簡體、不含答案、每次不同；鍵不撞；按錄屏題處理。"""
    from pathpilot.zh import t2s

    others = set(live_task.TASKS) | set(live_soft.SOFT) | set(live_ops.OPS) | set(live_data.DATA) | set(live_ui.UI) | set(live_fw.FW) | set(live_hw.HW)
    assert not set(live_sch.SCH) & others
    for key, t in live_sch.SCH.items():
        rows = _st(key)
        assert len(t.rubric) == 5 and len({s for s, _ in rows}) > 285, key
        for s, e in rows:
            assert "参考：" not in s and "下方填写" in s and len(s) < 1200 and "{" not in s + e and t2s(s) == s and t2s(e) == e
        assert all(t2s(x) == x for x in (*t.rubric, t.note_hint, t.title))
        ins = live_task.instance({"id": 5}, live_task.content_for(key))
        assert ins["soft"] and ins["rules"] == list(live_sch.RULES)
    assert all(t2s(x) == x for x in (*live_sch.RULES, live_sch.NOTICE))


def test_load():
    """兩個電壓、時間和最小負載；時間用逐步積分另算。"""
    for s, e in _st("c01_1"):
        v, uf = _f(r"V1 为 (\d+) V", s) + _f(r"C1（([\d.]+) µF）", s)
        r1, r2, rl = (_r(re.search(n + r"（([\d.]+ k?Ω)）", s).group(1)) for n in ("R1", "R2", "负载 RL"))
        out = lambda x: _nodes(v, [("V", "A", r1), ("A", "G", r2), *([("A", "G", x)] if x else [])])["A"]  # noqa: E731,B023
        vo, vl, ms = _f(r"断开 ([\d.]+) V，合上 ([\d.]+) V.*?；([\d.]+) ms", e)
        assert abs(vo - out(0)) < .006 and abs(vl - out(rl)) < .006 and vl < vo * .85
        u, t, dt = 0.0, 0.0, ms / 5e5
        while u < .632 * out(0):
            u += ((v - u) / r1 - u / r2) / (uf * 1e-6) * dt
            t += dt
        assert abs(t * 1000 - ms) < ms * .01
        need = _r(re.search(r"最小选 ([\d.]+ k?Ω)", e).group(1))
        ok = [x * m for m in (100, 1000, 10000) for x in E12 if out(x * m) >= out(0) * .95]
        assert min(ok) == need and f"升到 {v:g} V" in e


def test_valve():
    """按要求逐條判對錯，和參考答案的 3 條一致；改好的寫法本身也合格。"""
    def fine(x, v, top, ma):
        if "电磁阀一端" in x:
            return x == f"电磁阀一端接 {v}V，另一端接 Q1 的漏极"
        if "源极" in x:
            return x.endswith("接地")
        if "IO1" in x:
            return x.endswith("栅极")
        if "栅极" in x:
            return x.endswith("下拉到地")
        if "D1" in x:
            return "负极接" in x
        if "ADC" in x:
            a, b = _f(r"经 (\d+) kΩ.*?经 (\d+) kΩ", x)
            return 2.4 < top * b / (a + b) <= 3
        if "IO2" in x:
            return abs(1300 / _f(r"经 (\d+) Ω", x)[0] - ma) < .05
        return x.endswith("连在一起")

    for s, e in _st("c01_2"):
        v, top = re.search(r"用 (\d+)V 供电，电源最高会到 (\d+)V", s).groups()
        ma = _f(r"要求电流 (\d+) mA", s)[0]
        rows = re.findall(r"^\d\. (.+)$", s, re.M)
        fix = {int(i): x for i, x in re.findall(r"第 (\d) 条应为「(.+?)」", e)}
        assert len(rows) == 8 and len(fix) == 3 and {i for i, x in enumerate(rows, 1) if not fine(x, v, float(top), ma)} == set(fix)
        assert all(fine(x, v, float(top), ma) for x in fix.values())
        a, b = _f(r"经 (\d+) kΩ.*?经 (\d+) kΩ", next(x for x in [*fix.values(), *rows] if "ADC" in x))
        assert abs(_f(r"ADC 脚 ([\d.]+) V", e)[0] - float(top) * b / (a + b)) < .006


def test_board():
    """逐個試 24 種單一故障，只有參考答案那一種和讀數相符。"""
    net = [("V", "A"), ("A", "G"), ("A", "B"), ("B", "G"), ("B", "C"), ("C", "G")]
    kinds = {"断开": lambda r: 1e12, "短路": lambda r: .01, "阻值变成标称的 10 倍": lambda r: r * 10, "阻值只有标称的十分之一": lambda r: r / 10}
    for s, e in _st("c01_3"):
        v = _f(r"电源 (\d+) V", s)[0]
        rs = [_r(x) for x in re.findall(r"^R\d（([\d.]+ k?Ω)）接在", s, re.M)]
        assert len(rs) == 6
        volt = lambda x: [_nodes(v, [(*n, r) for n, r in zip(net, x)])[k] for k in "ABC"]  # noqa: E731,B023
        assert all(abs(a - b) < .006 for a, b in zip(_f(r"C 点 ([\d.]+) V、([\d.]+) V、([\d.]+) V", e), volt(rs)))
        cases = {(i, k): volt([f(r) if j == i else r for j, r in enumerate(rs)]) for i in range(6) for k, f in kinds.items()}
        for n in "甲乙":
            seen = _f(n + r"号板：A 点 ([\d.]+) V，B 点 ([\d.]+) V，C 点 ([\d.]+) V", s)
            part, kind, ma = re.search(n + r"号板 R(\d) (.+?)，总电流 ([\d.]+) mA", e).groups()
            assert [c for c, u in cases.items() if max(abs(a - b) for a, b in zip(u, seen)) < .05] == [(int(part) - 1, kind)]
            fixed = [kinds[kind](r) if j == int(part) - 1 else r for j, r in enumerate(rs)]
            if fixed[0] > 1:      # R1 短路時 A 點等於電源，電流改從下游算
                assert abs(float(ma) - (v - cases[(int(part) - 1, kind)][0]) / fixed[0] * 1000) < .02
            else:
                u = cases[(int(part) - 1, kind)]
                assert abs(float(ma) - ((u[0] / fixed[1]) + (u[0] - u[1]) / fixed[2]) * 1000) < .02


def test_open(monkeypatch):
    """C0-1 有 3 道上機題可抽，排故模擬題不再抽到，組合改為選擇題＋上機題。"""
    s = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: s)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題
    with get_engine().connect() as c:
        skill_seed.seed(c)
        ids = live_sch.seed(c)["C0-1"]
        assert live_sch.seed(c)["C0-1"] == ids and len(ids) == 3
        st.seed(c)
        can = attempts.candidate_questions(c, 0, "C0-1")
        kinds = set(c.execute(select(Question.qtype).where(Question.id.in_(can))).scalars())
        assert set(ids) <= set(can) and "sim_task" not in kinds and {"choice", "live_task"} <= kinds
        combo, desk = c.execute(select(Skill.verify_combo, Skill.needs_desktop).where(Skill.code == "C0-1")).one()
        assert combo == skill_seed.MICRO1_WORK1 and desk
        c.rollback()


def test_draw_order(monkeypatch):
    """沒過基礎題時只出選擇題或找錯題；過了任一道就只出上機題。"""
    s = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: s)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())
    with get_engine().connect() as c:
        skill_seed.seed(c)
        c.execute(update(Question).where(Question.skill_code == "C0-1", Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        live_sch.seed(c)
        st.seed(c)
        uid = c.execute(insert(User).values(phone="+8619900001799", status="active").returning(User.id)).scalar_one()
        seen, basic = {}, {}
        for _ in range(60):
            a, _new = attempts.start(c, uid, "C0-1")
            seen[a["qtype"]] = seen.get(a["qtype"], 0) + 1
            basic[a["qtype"]] = a["question_id"]
            c.execute(delete(TestAttempt).where(TestAttempt.user_id == uid))
        assert "choice" in seen and set(seen) <= {"choice", "find_errors"}
        for kind, qid in basic.items():
            a, _new = attempts.start(c, uid, "C0-1")
            c.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(question_id=qid, qtype=kind, status="submitted", passed=True, finished_at=attempts.now()))
            for _ in range(15):
                b, _new = attempts.start(c, uid, "C0-1")
                assert b["qtype"] == "live_task", kind
                c.execute(delete(TestAttempt).where(TestAttempt.id == b["id"]))
            c.execute(delete(TestAttempt).where(TestAttempt.user_id == uid))
        c.rollback()
