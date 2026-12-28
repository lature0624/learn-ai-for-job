# 用途：C0-3 現場上機題測試（M17-12d，2026-12-20）：參考答案按題面文字另外重算；抽題順序、開放狀態、驗證組合；
#       純 AI 能過的模擬題不再作正式題，但訓練場照常。
import re

from sqlalchemy import select, update

from pathpilot import attempts, live_data, live_fw, live_hw, live_ops, live_sch, live_shot, live_soft, live_task, live_ui, skill_seed
from pathpilot import sim_tasks as st
from pathpilot.db import get_engine
from pathpilot.models import Question, Skill

P = [live_fw._no(live_task.attempt_seed(i)) for i in range(1, 300)]


def _st(key):
    t = live_fw.FW[key]
    return [(t.statement(p), t.expect(p).removeprefix("参考：")) for p in P]


def _ints(rx, s):
    m = re.search(rx, s)
    assert m, (rx, s)
    return [int(x) for x in re.findall(r"\d+", m.group(1))]


def test_render():
    """題面簡體、不含答案、每次不同；鍵和其他路線不撞；按錄屏題處理。"""
    from pathpilot.zh import t2s

    assert not set(live_fw.FW) & (set(live_task.TASKS) | set(live_soft.SOFT) | set(live_ops.OPS) | set(live_data.DATA) | set(live_ui.UI))
    for key, t in live_fw.FW.items():
        rows = _st(key)
        assert len(t.rubric) == 5 and len({s for s, _ in rows}) > 290
        for s, e in rows:
            assert "参考：" not in s and "下方填写" in s and len(s) < 1200 and "{" not in s + e and t2s(s) == s and t2s(e) == e
        assert all(t2s(x) == x for x in (*t.rubric, t.note_hint, t.title))
        ins = live_task.instance({"id": 5}, live_task.content_for(key))
        assert ins["soft"] and ins["rules"] == list(live_fw.FW_RULES)
    assert all(t2s(x) == x for x in (*live_fw.FW_RULES, live_fw.NOTICE))


def test_key():
    """按鍵：抖動不理、長按關燈、短按循環；每份都同時有抖動和長按，時長離分界夠遠。"""
    for s, e in _st("c03_1"):
        long, deb = _ints(r"(按住满 \d+)", s)[0], _ints(r"(按下不足 \d+)", s)[0]
        hold = _ints(r"这么多毫秒：([\d、]+)", s)
        state, got = "关", []
        for h in hold:
            if h >= long:
                state = "关"
            elif h >= deb:
                state = {"关": "弱光", "弱光": "强光", "强光": "关"}[state]
            got.append(state)
        assert e.startswith("依次为 " + "、".join(got) + "；")
        assert sum(h < deb for h in hold) == 1 and sum(h >= long for h in hold) == 1 and all(min(abs(h - long), abs(h - deb)) >= 8 for h in hold)
        weak, strong = _ints(r"(弱光亮度 \d+%，强光亮度 \d+)", s)
        a, b = _ints(r"(PWM 弱光 \d+、强光 \d+)", e)
        assert abs(a - 2.55 * weak) <= .51 and abs(b - 2.55 * strong) <= .51


def test_battery():
    """報警：按題面的電阻和電壓換算回去，逐條數連續 3 次。"""
    for s, e in _st("c03_2"):
        r1, r2 = _ints(r"(上面的电阻 \d+ kΩ，下面的 \d+)", s)
        low, high = (float(re.search(w + r" ([\d.]+) V，连续", s).group(1)) for w in ("低于", "高于"))
        volt = [x / 4095 * 3.3 * (r1 + r2) / r2 for x in _ints(r"真实的 ADC）：([\d、]+)", s)]
        on, run, start, stop = False, 0, 0, 0
        for i, v in enumerate(volt, 1):
            assert min(abs(v - low), abs(v - high)) > .015      # 沒有一條貼著門限，四捨五入不影響結果
            run = run + 1 if (v > high if on else v < low) else 0
            if run == 3:
                on, run = not on, 0
                start, stop = (i, stop) if on else (start, i)
        assert [start, stop] == _ints(r"(第 \d+ 次读数后开始报警，第 \d+)", e) and 0 < start < stop and not on
        lo, hi = _ints(r"(门限读数 \d+ 和 \d+)", e)
        assert abs(lo / 4095 * 3.3 * (r1 + r2) / r2 - low) < .003 and abs(hi / 4095 * 3.3 * (r1 + r2) / r2 - high) < .003 and hi < 4095


def test_multi():
    """翻轉次數逐毫秒數；millis 回繞按 32 位無符號相減。"""
    for s, e in _st("c03_3")[:60]:
        a, b = _ints(r"灯 A 每 (\d+)", s)[0], _ints(r"灯 B 每 (\d+)", s)[0]
        b2, sec = _ints(r"灯 B 改为每 (\d+)", s)[0], _ints(r"运行满 (\d+)", s)[0]
        count = lambda t: sum(ms % t == 0 for ms in range(1, sec * 1000 + 1))  # noqa: E731
        last, now = _ints(r"上次记下 (\d+)", s)[0], _ints(r"现在读到 (\d+)", s)[0]
        assert last < 2 ** 32 and now < last and b2 != b
        assert _ints(r"第一次 (A \d+ 次、B \d+)", e) == [count(a), count(b)] and _ints(r"改后 (A \d+ 次、B \d+)", e) == [count(a), count(b2)]
        assert _ints(r"经过 (\d+)", e) == [(now - last) & 0xFFFFFFFF]


def _open(monkeypatch):
    s = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: s)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題


def test_open_and_sims_demoted(monkeypatch):
    """上機題開放；降級的模擬題不再抽到，訓練場照常；降級後每項技能到平台初評仍要過作品或上機題。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        skill_seed.seed(c)
        c.execute(update(Question).where(Question.skill_code == "C0-3", Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        live_fw.seed(c)
        assert live_fw.seed(c) == live_fw.seed(c)
        live_hw.seed(c)      # C0-2、C0-4 的上機題（M17-12e）
        live_sch.seed(c)     # C0-1 的上機題（M17-12e）
        live_shot.seed(c)    # B1-4 的上機題（M17-12e）
        st.seed(c)
        combo = dict(c.execute(select(Skill.code, Skill.verify_combo)).all())
        for sim, m in st.SIMS.items():
            if "baseline" not in m:
                continue
            assert m["formal"] is False
            rows = c.execute(select(Question.practice_only, Question.ai_baseline).where(Question.template_code == f"{m['skill']}-sim-{sim}-v1")).all()
            assert all(r.practice_only and r.ai_baseline["best"] == 1.0 for r in rows), sim
            assert any(x["kind"] == "work" for x in combo[m["skill"]]), sim
            works = attempts.candidate_questions(c, 0, m["skill"], ("work",))
            assert works, sim      # 有作品題或上機題可做，不會卡住
            assert not set(attempts.candidate_questions(c, 0, m["skill"])) & set(c.execute(select(Question.id).where(Question.qtype == "sim_task")).scalars())
        assert attempts.skill_question_count(c, "C0-3", hands_on=True) == 3
        c.rollback()
    d = st.practice_new("fw")
    assert d["formal"] is False


def test_candidates(monkeypatch):
    """選擇題和上機題都可下發（先出選擇題的次序由 attempts.start 統一處理，見各路線測試）。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        c.execute(update(Question).where(Question.skill_code == "C0-3", Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        live_fw.seed(c)
        st.seed(c)
        ids = attempts.candidate_questions(c, 0, "C0-3")
        assert set(c.execute(select(Question.qtype).where(Question.id.in_(ids))).scalars()) == {"choice", "live_task"}
        c.rollback()
