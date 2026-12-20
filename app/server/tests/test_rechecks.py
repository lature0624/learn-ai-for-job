# 用途：M17-12 技能複核測試（2026-12-13）：選擇題單獨到不了平台初評；進階考試兩道不同題答錯、僱主否定觸發複核；
#       複核不佔次數；沒過退回、再過恢復；僱主只見「验证更新中」；說明與後台免複核；無模擬題的技能不生效。號碼 +86 199 0000 17xx。
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import delete, insert, select, update

from pathpilot import attempts as att
from pathpilot import card, journey, progress, quota, rechecks, sim_tasks
from pathpilot.db import get_engine
from pathpilot.models import EmployerCheck, Question, QuestionTemplate, SkillRecheck, TestAttempt, User, UserSkillStatus

PHONE = "+8619900001712"
BASIC, ADV, NOSIM = "A1-3", "C1-4", "D0-1"      # BASIC 要選仍有正式模擬題的技能（C0-1 在 M17-12e 降級）


def _cleanup(c):
    c.execute(delete(User).where(User.phone == PHONE))
    ids = select(Question.id).where(Question.template_code.like("TEST-m1712%"))
    c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
    c.execute(delete(Question).where(Question.template_code.like("TEST-m1712%")))
    c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m1712%")))


@pytest.fixture()
def env(monkeypatch):
    """一個用戶；BASIC 有 3 道模擬題（種子），ADV 有 3 道測試選擇題，各含 1 小題考 BASIC。"""
    monkeypatch.setattr(rechecks, "basic_links", lambda: {"基礎小題": BASIC, "無模擬題的基礎": NOSIM})
    with get_engine().begin() as c:
        _cleanup(c)
        sims = {i for ids in sim_tasks.seed(c).values() for i in ids}
        monkeypatch.setattr(att, "EXCLUDE_QIDS", att.EXCLUDE_QIDS - sims)
        uid = c.execute(insert(User).values(phone=PHONE, status="active").returning(User.id)).scalar_one()
        q = []
        for sk in (ADV, BASIC):
            c.execute(insert(QuestionTemplate).values(code=f"TEST-m1712-{sk}", skill_code=sk, kind="micro", qtype="choice", title="t",
                                                      time_limit_sec=300, variables={}, gen_instructions="t", needs_media=False, active=True))
            for k in range(3):
                q.append(c.execute(insert(Question).values(
                    template_code=f"TEST-m1712-{sk}", skill_code=sk, kind="micro", qtype="choice", variables={}, combo_key=str(k),
                    content={"items": [{"q": "基礎小題", "type": "tf", "options": ["對", "錯"], "answer": [0]},
                                       {"q": "無模擬題的基礎", "type": "tf", "options": ["對", "錯"], "answer": [0]}]},
                    status="approved", media_status="none", gen_model="").returning(Question.id)).scalar_one())
    yield {"uid": uid, "adv": q[:3], "basic": q[3:]}
    with get_engine().begin() as c:
        _cleanup(c)


def _stage(c, uid, code, stage):
    c.execute(delete(UserSkillStatus).where(UserSkillStatus.user_id == uid, UserSkillStatus.skill_code == code))
    c.execute(insert(UserSkillStatus).values(user_id=uid, skill_code=code, stage=stage, passed_count=2, stage_at=att.now()))


def _exam(c, uid, qid, skill, picked, qtype="choice"):
    """直接造一份已開始的選擇題並整卷判分。"""
    t = att.now()
    aid = c.execute(insert(TestAttempt).values(user_id=uid, question_id=qid, skill_code=skill, kind="micro", qtype=qtype, status="active",
                                               time_limit_sec=300, started_at=t, deadline_at=t + timedelta(seconds=300),
                                               answers={"choice": picked, "shown_at": t.isoformat()}).returning(TestAttempt.id)).scalar_one()
    return att.finish(c, aid, uid)


def _sim(c, uid, monkeypatch, ok, recheck=True):
    a, _ = att.start(c, uid, BASIC, recheck=recheck)
    assert a["qtype"] == "sim_task"
    monkeypatch.setattr(sim_tasks, "grade", lambda *x: {"passed": ok, "score": 100 if ok else 0, "checks": []})
    return sim_tasks.submit(c, a["id"], uid, {"x": 1})


def test_choice_alone_stops_at_passed_1(env, monkeypatch):
    uid = env["uid"]
    with get_engine().begin() as c:
        for q in env["basic"][:2]:
            r = _exam(c, uid, q, BASIC, [[0], [0]])
        assert r["passed"] and progress.recompute(c, uid, BASIC)["after"] == "passed_1"
        assert "只能证明你懂" in next(s for s in card.mine(c, uid)["skills"] if s["code"] == BASIC)["next"]
        step = next(s for s in journey.overview(c, uid, "A")["steps"] if s["code"] == BASIC)
        assert step["remaining"] == 1 and step["text"] == "模拟操作 1 题"
        a = _sim(c, uid, monkeypatch, True, recheck=False)  # 普通開題優先出動手題
        assert a["result"]["stage_change"]["after"] == "platform_initial"


def test_rule_waits_until_hands_on_exists(env):
    """沒有足夠動手題的技能暫不生效；已達到平台初評的不收回。"""
    uid = env["uid"]
    with get_engine().begin() as c:
        assert progress.hands_on_lack(c, uid, NOSIM) == 0 and progress.hands_on_lack(c, uid, BASIC) == 1
        _stage(c, uid, BASIC, "platform_initial")
        assert progress.recompute(c, uid, BASIC)["after"] == "platform_initial"


def test_advanced_errors_open_recheck(env):
    uid, (q1, q2, q3) = env["uid"], env["adv"]
    with get_engine().begin() as c:
        _stage(c, uid, BASIC, "platform_verified")
        _stage(c, uid, NOSIM, "platform_initial")
        _exam(c, uid, q1, ADV, [[], []])  # 沒答不算答錯
        _exam(c, uid, q2, ADV, [[1], [1]])
        assert not rechecks.active(c, uid)  # 只錯 1 道不觸發
        _exam(c, uid, q3, ADV, [[1], [1]])
        got = rechecks.active(c, uid)
        assert set(got) == {BASIC} and got[BASIC]["status"] == "open"  # 沒有模擬題的技能只記錄，不影響展示
        rows = {r.skill_code: r for r in c.execute(select(SkillRecheck.__table__).where(SkillRecheck.user_id == uid))}
        assert set(rows) == {BASIC, NOSIM} and rows[BASIC].evidence == {"questions": sorted([q2, q3])}
        assert all(x["stage_name"] != "验证更新中" for x in card.employer_view(c, uid)["skills"] if x["code"] == NOSIM)


def test_employer_negative_flow(env, monkeypatch):
    uid = env["uid"]
    with get_engine().begin() as c:
        assert not rechecks.on_employer(c, uid, BASIC, "not_met", "interview")  # 沒有任何通過記錄：不觸發
        _stage(c, uid, BASIC, "platform_verified")
        c.execute(insert(EmployerCheck).values(user_id=uid, skill_code=BASIC, kind="interview", ext_id="x", result="not_met", occurred_at=att.now()))
        assert not rechecks.on_employer(c, uid, BASIC, "not_assessed", "interview")
        assert rechecks.on_employer(c, uid, BASIC, "not_met", "interview") and not rechecks.on_employer(c, uid, BASIC, "not_met", "interview")
        e = next(x for x in card.employer_view(c, uid)["skills"] if x["code"] == BASIC)
        assert e["stage"] == "updating" and e["stage_name"] == "验证更新中" and not e["how_verified"] and "recheck" not in e
        assert "雇主" not in str(e) and "platform_verified" not in str(e)
        mine = next(x for x in card.mine(c, uid)["skills"] if x["code"] == BASIC)
        assert mine["stage_name"] == "待复核" and mine["recheck"]["can_start"]

        before = quota.status(c, uid, BASIC)["free_used"]
        _sim(c, uid, monkeypatch, False)
        assert quota.status(c, uid, BASIC)["free_used"] == before and quota.status(c, uid, BASIC)["allowed"]  # 不佔次數、不觸發重測間隔
        r = rechecks.active(c, uid)[BASIC]
        st = lambda: c.execute(select(UserSkillStatus.stage).where(UserSkillStatus.user_id == uid, UserSkillStatus.skill_code == BASIC)).scalar_one()  # noqa: E731
        assert r["status"] == "failed" and not r["can_start"] and st() == "passed_1"
        with pytest.raises(att.TestError):
            att.start(c, uid, BASIC, recheck=True)
        for q in env["basic"][:2]:  # 選擇題通過不能代替複核
            _exam(c, uid, q, BASIC, [[0], [0]])
        assert st() == "passed_1"
        c.execute(update(TestAttempt).where(TestAttempt.user_id == uid, TestAttempt.recheck_id.is_not(None)).values(finished_at=att.now() - timedelta(hours=25)))
        a = _sim(c, uid, monkeypatch, True)
        assert a["result"]["rechecked"] and st() == "platform_verified" and not rechecks.active(c, uid)
        v = card.employer_view(c, uid)
        assert next(x for x in v["skills"] if x["code"] == BASIC)["rechecked"] and v["consistent"] == 1


def test_note_and_waive(env):
    uid = env["uid"]
    with get_engine().begin() as c:
        _stage(c, uid, BASIC, "platform_initial")
        rechecks.on_employer(c, uid, BASIC, "not_competent", "onboard")
        rid = rechecks.active(c, uid)[BASIC]["id"]
        for bad in ("", "x" * 301):
            with pytest.raises(rechecks.RecheckError):
                rechecks.set_note(c, uid, rid, bad)
        with pytest.raises(rechecks.RecheckError):
            rechecks.set_note(c, uid + 1, rid, "別人的")
        rechecks.set_note(c, uid, rid, "岗位内容和面试时说的不一样")
        assert rechecks.admin_list(c)[0]["note"].startswith("岗位")
        rechecks.admin_waive(c, rid, "test")
        assert not rechecks.active(c, uid) and BASIC in rechecks.passed_codes(c, uid)


def test_advanced_proof(env):
    uid = env["uid"]
    with get_engine().begin() as c:
        _exam(c, uid, env["adv"][0], ADV, [[0], [0]])
        assert rechecks.advanced_proof(c, uid) == {}  # 選擇題通過不算佐證
        c.execute(update(TestAttempt).where(TestAttempt.user_id == uid).values(qtype="firmware"))
        assert set(rechecks.advanced_proof(c, uid)) == {"C0-3", "C0-4"}


def test_links_file_valid():
    """小題對照表：題幹都真實存在於進階選擇題，指向同路線的基本功。"""
    rechecks.basic_links.cache_clear()
    links = rechecks.basic_links()
    with get_engine().connect() as c:
        have = {}
        for r in c.execute(select(Question.skill_code, Question.content).where(Question.qtype == "choice", Question.practice_only.is_(False))):
            for it in (r.content or {}).get("items") or []:
                have[it.get("q")] = r.skill_code
    assert links and all(q in have and have[q][0] == b[0] and have[q][1] != "0" and b[1] == "0" for q, b in links.items())
