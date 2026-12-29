# 用途：路線 D「AI 應用與自動化」測試（2026-12-13 用戶令新增）：開放可見、練習可做、正式考試＝選擇題＋現場上機題（M17-3b ④b）、
#       市場依據按職位名稱歸類、關鍵詞整詞匹配。
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from pathpilot import attempts, exam_seed, honors, live_soft, live_task, leaderboard, main, practice, skill_seed, skills
from pathpilot.db import get_engine
from pathpilot.mcp import tasks
from pathpilot.models import Question, QuestionTemplate

client = TestClient(main.app)
D = skill_seed.SKILLS_D

COOP = ("D0-1", "D0-2", "D0-3", "D0-4", "D1-1", "D1-2", "D1-3", "D1-4", "D1-6", "D1-7")        # 已有協作題的技能（M19-6 每批加）


@pytest.fixture(autouse=True)
def _seed():
    with get_engine().begin() as c:
        skill_seed.seed(c)
        exam_seed.seed(c)
        live_soft.seed(c)
        tasks.seed(c)
    skills.clear_cache()


def test_visible_and_practice_ready():
    """樹 4＋7 項全部開放；除作品證據外每項 2 組練習、每組 5 題；勳章牆和排行含 D。"""
    t = client.get("/api/skills/tree", params={"route": "D", "script": "hans"}).json()
    assert [len(x["skills"]) for x in t["tiers"]] == [4, 7, 0, 0] and t["route_name"] == "AI 应用与自动化"
    with get_engine().connect() as c:
        for s in D:
            items = [i for i in practice.list_for_skill(c, s["code"])["items"] if not i["source"]]  # 只數自編練習；引用題另計（公開版已隨內容包上架）
            assert len(items) == (0 if s["code"] == "D1-5" else 2) and all(i["n_items"] == 5 for i in items)
        assert "D" in leaderboard._routes(c) and sum(s["route"] == "D" for s in honors._skills(c)) == 11


def test_formal_exam_open(monkeypatch):
    """每項 6 卷選擇題＋3 道上機題都已上架；平台初評要兩類各過一道；技能頁說明要錄屏和自備電腦。"""
    st = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: st)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題
    with get_engine().connect() as c:
        for s in D:
            rows = c.execute(select(Question.qtype, Question.status, QuestionTemplate.time_limit_sec)
                             .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                             .where(Question.skill_code == s["code"], Question.practice_only.is_(False))).all()
            if s["code"] == "D1-5":
                assert [(r.qtype, r.status) for r in rows] == [("work_brief", "approved")]
                continue
            assert sorted((r.qtype, r.status) for r in rows) == [("choice", "approved")] * 6 + [("live_task", "approved")] * 3 + [("mcp_task", "approved")] * (3 if s["code"] in COOP else 0), s["code"]
            assert {r.time_limit_sec for r in rows if r.qtype == "live_task"} == {7200}
            assert attempts.skill_question_count(c, s["code"], hands_on=True) == (6 if s["code"] in COOP else 3)
            assert {x["kind"]: x["count"] for x in s["verify_combo"]} == {"micro": 1, "work": 1}
    d = client.get("/api/skills/D1-4", params={"script": "hans"}).json()
    assert d["test"]["available"] is True and "协作题" in d["test"]["notice"] and "电脑" in d["verify"]["kit"]


def test_choice_before_live(monkeypatch):
    """還沒過選擇題時只抽選擇題，不會直接抽到兩小時上機題。"""
    import random

    from pathpilot.models import User

    st = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: st)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題
    with get_engine().connect() as c:
        uid = c.execute(User.__table__.insert().values(phone="+8619900003790").returning(User.id)).scalar_one()
        c.execute(update(Question).where(Question.skill_code == "G0-2", Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        for i in range(8):
            sp = c.begin_nested()
            a, _ = attempts.start(c, uid, "G0-2", rng=random.Random(i))
            assert a["qtype"] == "choice"
            sp.rollback()
        c.rollback()


# ---------------- 現場上機題（live_soft） ----------------

def _p(i):
    return live_soft._no(live_task.attempt_seed(i))


def test_soft_tasks_render():
    """24 道題：同一作答重算一致、不同作答不同；題面為簡體、不含參考答案；實物題不受影響。"""
    from pathpilot.zh import t2s

    assert len(live_soft.SOFT) == 30 and not set(live_soft.SOFT) & set(live_task.TASKS)
    for key, t in live_soft.SOFT.items():
        assert len(t.rubric) == 5 and len(t.title) <= 64 and live_task.content_for(key)["process_required"]
        seen = set()
        for i in range(1, 40):
            p = _p(i)
            s, e = t.statement(p), t.expect(p)
            assert s == t.statement(dict(p)) and e.startswith("参考") and "参考：" not in s and "{" not in s + e, key
            assert len(s) < 1600
            seen.add(s)
        assert len(seen) >= 36, key  # 知識庫題的數字組合較少，偶有重複；挑戰碼仍按作答不同
        assert t2s(s) == s and t2s(e) == e and all(t2s(x) == x for x in t.rubric), key
    ins = live_task.instance({"id": 5}, live_task.content_for("d11_1"))
    assert ins["soft"] and "不用录屏" in ins["rules"][0]
    assert not live_task.instance({"id": 5}, live_task.content_for("led_gpio_current"))["soft"]


def test_soft_answers():
    """參考答案正確：編程題手算一例、改需求後合計必變；評測題恰好一條標錯；智能體題只有一筆自動辦。"""
    for i in range(1, 300):
        p = _p(i)
        for k in range(3):
            d = live_soft._code(p, k)
            assert d["a"] != d["b"] and d["a"] > 0 and len(d["rows"]) == 6
            rows, n, right = live_soft._evals(p, k)
            truth = {t: lab for lab, ts in live_soft.POOLS[k][1].items() for t in ts}
            assert [j for j, (t, c) in enumerate(rows, 1) if truth[t] != c] == [n] and truth[rows[n - 1][0]] == right
            _, _, ag = live_soft._agent(p, k)
            assert sum(w.startswith("自动") for _, w in ag) == 1 and len(ag) == 5
            ins, want = live_soft._flow(p, k)
            assert len(ins) == len(want) == 6 and len({x.split("：")[0] for x in ins}) == 5
            _, _, ex = live_soft._extract(p, k)
            assert sum("未提供" in x for x in ex) == 1
            v = live_soft._kb(p, k)
            assert v["a"] != v["x"]


def test_code_totals_recomputed():
    """按題面文字重新算一遍運費、工資和優惠，與參考合計一致（防止內部算法和題面規則不符）。"""
    import math
    import re

    for i in range(1, 120):
        p = _p(i)
        d = live_soft._code(p, 0)
        first, more, far = map(int, re.findall(r"(\d+) 元", d["rules"]))
        tot = 0
        for x in d["rows"]:
            g = int(x.split(" ")[0])
            tot += first + max(0, math.ceil((g - 1000) / 1000)) * more + (far if "偏远" in x else 0)
        assert tot * 100 == d["a"]
        d = live_soft._code(p, 1)
        rate, pay = int(re.search(r"时薪 (\d+)", d["rules"])[1]), 0.0
        for x in d["rows"]:
            h, m = map(int, re.findall(r"(\d+) ", x))
            t = h + (0.5 if m >= 30 else 0)
            pay += t * rate * 2 if "周末" in x else min(t, 8) * rate + max(0, t - 8) * rate * 1.5
        assert round(pay * 100) == d["a"]
        d = live_soft._code(p, 2)
        full, cut = map(int, re.findall(r"满 (\d+) 元减 (\d+)", d["rules"])[0])
        off, s = int(re.search(r"按 (\d+)%", d["rules"])[1]), 0.0
        for x in d["rows"]:
            y = int(x.split(" ")[0])
            y -= cut if y >= full else 0
            s += y if "非会员" in x else y * off / 100
        assert round(s * 100) == d["a"]


def test_lab_api(monkeypatch):
    """練習接口：密鑰不對 401、單號不存在 404、429 等夠再試成功、慢單和空金額；結果與參考答案一致。"""
    no = _p(3)["no"]
    key, orders = live_soft.lab_key(no), live_soft._lab(no)
    assert sorted(o["kind"] for o in orders.values()) == ["bad", "busy", "missing", "ok", "ok", "ok", "slow"]
    oid = {o["kind"]: i for i, o in orders.items()}
    f = live_soft.lab_order
    assert f(no, oid["ok"], "x")[0] == 401 and f(no, oid["ok"], "密钥")[0] == 401 and f(no + 1, oid["ok"], key)[0] == 401
    assert f(no, oid["missing"], key)[0] == 404 and f(no, "T0", key)[0] == 404
    assert f(no, oid["slow"], key)[3] > 3 and f(no, oid["bad"], key)[1]["amount"] is None
    for t in range(12):
        c, _, h, _ = f(no, oid["busy"], key, at=1200 + t)
        assert c == (429 if t < 8 else 200)
        if c == 429:
            assert f(no, oid["busy"], key, at=1200 + t + int(h["Retry-After"]))[0] == 200
    r = client.get(f"/api/lab/{no}/orders/{oid['ok']}", headers={"X-Lab-Key": key})
    assert r.status_code == 200 and r.json()["amount"] == orders[oid["ok"]]["amount"]
    assert client.get(f"/api/lab/{no}/orders/{oid['ok']}").status_code == 401


def test_market_basis_by_title(need_jobs):
    """市場依據按職位名稱歸類：10 地都列、有命中、不出現 src_job_level 依賴。"""
    d = client.get("/api/skills/D1-2", params={"region": "hk"}).json()
    ms = d["market"]["markets"] if "market" in d else d["market_basis"]["markets"]
    assert len(ms) == 10 and sum(m["hit"] for m in ms) > 100
    assert all(m["hit"] <= m["total"] for m in ms)


def test_whole_word_keyword():
    """「=」開頭整詞匹配：modify 不算 dify、Vertrag 不算 rag。"""
    assert not skills._hit("you may modify it; vertrag unterschreiben", ["=dify", "=rag"])
    assert skills._hit("build rag, then evaluate", ["=rag"]) and skills._hit("用dify搭建", ["=dify"])
    assert skills._hit("modify", ["dify"])
