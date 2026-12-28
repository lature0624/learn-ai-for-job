# 用途：B1-4 現場上機題測試（M17-12e，2026-12-20）：參考答案按題面文字另外重算；開放狀態和抽題。
import re

from sqlalchemy import delete, insert, select, update

from pathpilot import attempts, live_data, live_fw, live_hw, live_ops, live_sch, live_shot, live_soft, live_task, live_ui, skill_seed
from pathpilot import sim_tasks as st
from pathpilot.db import get_engine
from pathpilot.models import Question, Skill, TestAttempt, User

P = [live_shot._no(live_task.attempt_seed(i)) for i in range(1, 300)]


def _st(key):
    t = live_shot.SHOT[key]
    return [(t.statement(p), t.expect(p).removeprefix("参考：")) for p in P]


def test_render():
    """題面簡體、不含答案、每次不同；鍵不撞；按錄屏題處理。"""
    from pathpilot.zh import t2s

    others = set(live_task.TASKS) | set(live_soft.SOFT) | set(live_ops.OPS) | set(live_data.DATA) | set(live_ui.UI) | set(live_fw.FW) | set(live_hw.HW) | set(live_sch.SCH)
    assert not set(live_shot.SHOT) & others
    for key, t in live_shot.SHOT.items():
        rows = _st(key)
        assert len(t.rubric) == 5 and len({s for s, _ in rows}) > 270, key
        for s, e in rows:
            assert "参考：" not in s and "下方填写" in s and len(s) < 1200 and "{" not in s + e and t2s(s) == s and t2s(e) == e
        assert all(t2s(x) == x for x in (*t.rubric, t.note_hint, t.title))
        ins = live_task.instance({"id": 5}, live_task.content_for(key))
        assert ins["soft"] and ins["rules"] == list(live_shot.RULES)
    assert all(t2s(x) == x for x in (*live_shot.RULES, live_shot.NOTICE))


def test_make():
    """參考答案裡的要求和題面一致。"""
    for s, e in _st("b14_1"):
        who, wear = re.search(r"^1\. (.+?)，(.+)$", s, re.M).groups()
        shop = re.search(r"招牌写着“(.+?)”", s)[1]
        need = re.search(r"连续 ([\d.]+) 秒没有问题", s)[1]
        assert who in e and wear in e and f"招牌“{shop}”" in e and f"连续 {need} 秒以上" in e


def test_cuts():
    """逐幀標記可用與否，再找最長的連續一段，和參考答案一致。"""
    for s, e in _st("b14_2"):
        pad = int(re.search(r"各多让 (\d) 帧", s)[1])
        rows = re.findall(r"^\d\. .+?：每秒 (\d+) 帧，共 (\d+) 帧；问题在(.+?)；成片需要 ([\d.]+) 秒$", s, re.M)
        got = re.findall(r"第 (\d+)–(\d+) 帧，([\d.]+) 秒，(可用|重做)", e)
        assert len(rows) == len(got) == 5
        for (fps, n, bad, need), (a, b, sec, verdict) in zip(rows, got):
            ok = [True] * (int(n) + 1)
            ok[0] = False
            for x, y in re.findall(r"第 (\d+)–(\d+) 帧", bad):
                assert 1 < int(x) < int(y) <= int(n)
                for f in range(max(1, int(x) - pad), min(int(n), int(y) + pad) + 1):
                    ok[f] = False
            runs, start = [], None
            for f in range(1, int(n) + 2):
                free = f <= int(n) and ok[f]
                if free and start is None:
                    start = f
                if not free and start is not None:
                    runs.append((f - start, start, f - 1))
                    start = None
            runs.sort(reverse=True)
            assert runs[0][1:] == (int(a), int(b)) and (len(runs) < 2 or runs[0][0] > runs[1][0])     # 最長的一段唯一
            assert abs(runs[0][0] / int(fps) - float(sec)) < .006 and (runs[0][0] / int(fps) >= float(need)) == (verdict == "可用")
        assert 2 <= sum(g[3] == "可用" for g in got) <= 3


def test_gate():
    """兩個百分比、放行線和複查時間重算一致；放行線不靠近臨界值。"""
    for s, e in _st("b14_3"):
        rows = [(x, int(a), int(b)) for x, a, b in re.findall(r"^\d\. (\S+) 分：可用 (\d+) 条，有问题 (\d+) 条$", s, re.M)]
        cap, mins = int(re.search(r"才不超过 (\d+)%", s)[1]), int(re.search(r"每条 (\d+) 分钟", s)[1])
        good, bad = sum(r[1] for r in rows), sum(r[2] for r in rows)
        miss, wrong = sum(r[2] for r in rows[:2]), sum(r[1] for r in rows[2:])
        assert f"漏掉 {miss} 条，{100 * miss / bad:.1f}%；冤枉 {wrong} 条，{100 * wrong / good:.1f}%" in e
        share = [sum(r[2] for r in rows[:k]) / sum(r[1] + r[2] for r in rows[:k]) * 100 for k in range(1, 6)]
        k = max(i for i, x in enumerate(share, 1) if x <= cap)
        assert f"最多放行到 {rows[k - 1][0]} 分" in e and all(x <= cap for x in share[:k]) and all(abs(x - cap) > .2 for x in share)
        left = sum(r[1] + r[2] for r in rows[k:])
        assert f"复查 {left} 条，{left * mins / 60:.1f} 小时" in e


def _open(monkeypatch):
    s = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: s)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題


def test_open(monkeypatch):
    """B1-4 有 3 道上機題可抽，鏡頭驗收模擬題不再抽到，組合改為選擇題＋上機題。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        skill_seed.seed(c)
        ids = live_shot.seed(c)["B1-4"]
        assert live_shot.seed(c)["B1-4"] == ids and len(ids) == 3
        st.seed(c)
        can = attempts.candidate_questions(c, 0, "B1-4")
        kinds = set(c.execute(select(Question.qtype).where(Question.id.in_(can))).scalars())
        assert set(ids) <= set(can) and "sim_task" not in kinds and {"choice", "live_task"} <= kinds
        combo, desk = c.execute(select(Skill.verify_combo, Skill.needs_desktop).where(Skill.code == "B1-4")).one()
        assert combo == skill_seed.MICRO1_WORK1 and desk
        c.rollback()


def test_draw_order(monkeypatch):
    """沒過選擇題時只出選擇題；過了就只出上機題。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        skill_seed.seed(c)
        c.execute(update(Question).where(Question.skill_code == "B1-4", Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        live_shot.seed(c)
        st.seed(c)
        uid = c.execute(insert(User).values(phone="+8619900001798", status="active").returning(User.id)).scalar_one()
        for _ in range(30):
            a, _new = attempts.start(c, uid, "B1-4")
            assert a["qtype"] in ("choice", "find_errors")
            c.execute(delete(TestAttempt).where(TestAttempt.user_id == uid))
        qid = c.execute(select(Question.id).where(Question.skill_code == "B1-4", Question.qtype == "choice", Question.practice_only.is_(False)).limit(1)).scalar_one()
        a, _new = attempts.start(c, uid, "B1-4")
        c.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(question_id=qid, qtype="choice", status="submitted", passed=True, finished_at=attempts.now()))
        for _ in range(15):
            b, _new = attempts.start(c, uid, "B1-4")
            assert b["qtype"] == "live_task"
            c.execute(delete(TestAttempt).where(TestAttempt.id == b["id"]))
        c.rollback()
