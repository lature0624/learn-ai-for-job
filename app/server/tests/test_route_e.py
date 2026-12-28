# 用途：路線 E「算力與機房運維」測試（M17-8，2026-12-14）：開放可見、練習可做、正式考試＝選擇題＋現場題（④b，live_ops）、
#       現場題的參考答案按題面文字重算一遍、市場依據只收運維類職位（銷售、設計、售前不收）、安全界線寫明。
from __future__ import annotations

import ipaddress
import os
import random
import re
import shutil
import socket
import statistics
import subprocess
import time
import urllib.request
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from pathpilot import attempts, exam_seed, honors, leaderboard, live_ops, live_task, main, practice, skill_seed, skills
from pathpilot.db import get_engine
from pathpilot.mcp import tasks as mcp_tasks
from pathpilot.models import Question, QuestionTemplate
from pathpilot.route_titles import ROUTE_TITLE_RE

client = TestClient(main.app)
E = skill_seed.SKILLS_E
COOP = ("E0-1", "E0-2", "E0-3", "E0-4", "E0-5", "E1-1", "E1-2", "E1-3", "E1-4")        # 已有協作題的技能（M19-7 每批加）


@pytest.fixture(autouse=True)
def _seed():
    with get_engine().begin() as c:
        skill_seed.seed(c)
        exam_seed.seed(c)
        live_ops.seed(c)
        mcp_tasks.seed(c)       # 協作題上架（冪等）；測試庫抄自正式庫時新題可能還沒入庫
    skills.clear_cache()


def test_visible_and_practice_ready():
    """樹 5＋5 項全部開放；除作品證據外每項 2 組練習、每組 5 題；勳章牆和排行含 E。"""
    t = client.get("/api/skills/tree", params={"route": "E", "script": "hans"}).json()
    assert [len(x["skills"]) for x in t["tiers"]] == [5, 5, 0, 0] and t["route_name"] == "算力与机房运维"
    with get_engine().connect() as c:
        for s in E:
            items = practice.list_for_skill(c, s["code"])["items"]
            assert len(items) == (0 if s["code"] == "E1-5" else 2) and all(i["n_items"] == 5 for i in items)
        assert "E" in leaderboard._routes(c) and sum(s["route"] == "E" for s in honors._skills(c)) == 10


def _open(monkeypatch):
    st = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: st)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題


def test_formal_exam_open(monkeypatch):
    """每項 6 卷選擇題＋3 道現場題、E1-5 一道作品題都已上架；兩類各過一道才到平台初評；每項寫明自備物品。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        for s in E:
            rows = c.execute(select(Question.qtype, Question.status, QuestionTemplate.time_limit_sec)
                             .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                             .where(Question.skill_code == s["code"], Question.practice_only.is_(False))).all()
            got = sorted((r.qtype, r.status) for r in rows)
            if s["code"] == "E1-5":
                assert got == [("work_brief", "approved")]
                continue
            assert got == [("choice", "approved")] * 6 + [("live_task", "approved")] * 3 + [("mcp_task", "approved")] * (3 if s["code"] in COOP else 0), s["code"]
            assert {r.time_limit_sec for r in rows if r.qtype == "live_task"} == {7200}
            assert attempts.skill_question_count(c, s["code"], hands_on=True) == (6 if s["code"] in COOP else 3)
            assert {x["kind"]: x["count"] for x in s["verify_combo"]} == {"micro": 1, "work": 1}
    for s in E:
        d = client.get(f"/api/skills/{s['code']}", params={"script": "hans"}).json()
        assert d["test"]["available"] is True and "需自备" in d["verify"]["kit"], s["code"]
        if s["code"] != "E1-5":
            n = d["test"]["notice"]
            assert "协作题" in n if s["code"] in COOP else ("动手题" in n) == (s["code"] in live_ops.HANDS) and "只证明基本" in n
            assert s["needs_desktop"] == (s["code"] in live_ops.SCREEN), s["code"]


def test_choice_before_live(monkeypatch):
    """動手題排在最後：拍實物的技能什麼都沒過時只抽協作題，不抽動手題（M19-7 起路線 E 每項都有協作題）。"""
    from pathpilot.models import User

    _open(monkeypatch)
    with get_engine().connect() as c:
        uid = c.execute(User.__table__.insert().values(phone="+8619900003791").returning(User.id)).scalar_one()
        for k in live_ops.HANDS:
            for i in range(4):
                sp = c.begin_nested()
                a, _ = attempts.start(c, uid, k, rng=random.Random(i))
                assert a["qtype"] == "mcp_task", k
                sp.rollback()
        c.rollback()


def test_triad_rule(monkeypatch):
    """M19-7：拍實物的技能（5 項都已有協作題），協作題→選擇題→動手題依次出，三類各過一道才到平台初評；錄屏的技能不受影響。"""
    from datetime import datetime, timezone

    from pathpilot import card, journey, progress
    from pathpilot.models import TestAttempt, User

    _open(monkeypatch)
    assert progress.triad_skills() == set(live_ops.HANDS)
    with get_engine().connect() as c:
        uid = c.execute(User.__table__.insert().values(phone="+8619900003792").returning(User.id)).scalar_one()
        mq = c.execute(select(Question.id).where(Question.skill_code == "E1-3", Question.qtype == "mcp_task",
                                                 Question.status == "approved").limit(1)).scalar_one()
        assert all(progress.triad_lack(c, uid, k) == ["mcp_task", "live_task", "choice"] for k in live_ops.HANDS)   # 5 項都有自己的協作題，規則生效
        assert progress.triad_lack(c, uid, "E0-3") == []

        def first(i=0):
            sp = c.begin_nested()
            a, _ = attempts.start(c, uid, "E1-3", rng=random.Random(i))
            sp.rollback()
            return a["qtype"]

        def passed(qtype):
            qid = mq if qtype == "mcp_task" else c.execute(select(Question.id).where(
                Question.skill_code == "E1-3", Question.qtype == qtype, Question.status == "approved").limit(1)).scalar_one()
            kind = "micro" if qtype == "choice" else "work"
            t = datetime.now(timezone.utc)
            c.execute(TestAttempt.__table__.insert().values(
                user_id=uid, question_id=qid, skill_code="E1-3", kind=kind, qtype=qtype, status="submitted", passed=True,
                time_limit_sec=60, started_at=t, deadline_at=t, finished_at=t, n_items=0, current_item=1, answers={}))
            return progress.recompute(c, uid, "E1-3")["after"]

        assert {first(i) for i in range(6)} == {"mcp_task"}
        assert passed("mcp_task") == "passed_1"
        assert {first(i) for i in range(6)} == {"choice"}
        assert progress.triad_lack(c, uid, "E1-3") == ["live_task", "choice"]
        assert passed("choice") == "passed_1"          # 舊規則下這裡已到平台初評
        assert {first(i) for i in range(6)} == {"live_task"}
        assert progress.hands_on_lack(c, uid, "E1-3") == 1
        assert card.next_step("passed_1", {"micro": 1, "work": 1}, [], triad=["live_task"]) == "再通过1 道动手题即可到「平台初评」"
        assert journey.remaining({"micro": 1, "work": 2}, {"micro": 1, "work": 1}, "passed_1", 1, triad=True) == {"micro": 0, "work": 1}
        assert journey.remaining({"micro": 1, "work": 2}, {}, "not_started", 3, triad=True) == {"micro": 1, "work": 2}
        assert passed("live_task") == "platform_initial"
        c.rollback()
    d = client.get("/api/skills/E1-3", params={"script": "hans"}).json()
    assert "协作题" in d["test"]["notice"]


# ---------------- 現場題（live_ops） ----------------

P = [live_ops._no(live_task.attempt_seed(i)) for i in range(1, 300)]


def _st(key):
    """逐份材料給出（參數、題面、參考答案）。"""
    t = live_ops.OPS[key]
    return [(p, t.statement(p), t.expect(p)) for p in P]


def _ints(rx, s):
    return [int(x.replace(",", "")) for x in re.search(rx, s).groups()]


def test_ops_render():
    """27 道題：同一作答重算一致、題面為簡體且不含參考答案；實物題和錄屏題的錄法分開；都寫明安全要求。"""
    from pathpilot.live_soft import SOFT
    from pathpilot.zh import t2s

    assert len(live_ops.OPS) == 27 and not set(live_ops.OPS) & (set(live_task.TASKS) | set(SOFT))
    for key, t in live_ops.OPS.items():
        assert len(t.rubric) == 5 and len(t.title) <= 64
        for p, s, e in _st(key)[:40]:
            assert s == t.statement(dict(p)) and e.startswith("参考") and "参考：" not in s and len(s) < 1800, key
            assert "{" not in (s.replace("${f", "") + e), key   # 只有磁盤題的命令本來就有大括號
        assert t2s(s) == s and t2s(e) == e and all(t2s(x) == x for x in (*t.rubric, t.note_hint)), key
        ins = live_task.instance({"id": 5}, live_task.content_for(key))
        assert ins["soft"] == t.soft and ("不用录屏" in "".join(ins["rules"])) == t.soft
        assert ("不带电拆装" in "".join(ins["rules"])) == (not t.soft)
    assert all(t2s(x) == x for x in (*live_ops.HAND_RULES, *live_ops.SCREEN_RULES, *map(live_ops.notice, live_ops.SKILLS)))


def test_ops_rack_and_cable():
    """布線單恰好一對重複端口；紙帶機櫃按題面規則重擺一遍，U 位和超重結論一致。"""
    over = set()
    for _, s, e in _st("e02_2"):
        ports = re.findall(r"SW1-端口 (\d+)", s)
        dup = [i for i, x in enumerate(ports, 1) if ports.count(x) == 2]
        assert len(ports) == 4 and len(dup) == 2 and list(map(int, re.findall(r"第 (\d) 条", e))) == dup
    for _, s, e in _st("e02_3"):
        busy = {int(x) for x in re.findall(r"U(\d+)", re.search("已占用：(.+?)。", s)[1])}
        cap = _ints(r"承重 (\d+) 公斤", s)[0]
        devs = [(n, int(h), int(w)) for n, h, w in re.findall(r"(存储|服务器|交换机) (\d)U、(\d+) 公斤", s)]
        tot = sum(w for *_, w in devs)
        devs.sort(key=lambda x: -x[2])
        over.add(tot > cap)
        assert len(busy) == 3 and len(devs) == 3 and f"总重 {tot} 公斤" in e and ("交换机不装" in e) == (tot > cap)
        for n, h, _ in devs[:2] if tot > cap else devs:
            u = next(u for u in range(1, 14 - h) if not busy & set(range(u, u + h)))
            busy |= set(range(u, u + h))
            assert re.search(rf"{n} 在 U{u}(–U{u + h - 1})?(；|$)", e) and (h == 1 or f"U{u}–U{u + h - 1}" in e)
    assert over == {True, False}


def test_ops_linux():
    """日誌次數從題面數得出；磁盤題只有刪最大那份舊日誌才夠，而且一份就夠。"""
    for _, s, e in _st("e03_1"):
        ce = Counter(re.findall(r"error on (DIMM_\w+)", s))
        dev, = set(re.findall(r"dev (sd\w)", s))
        assert len(ce) == 2 and all(f"{k} {v} 次" in e for k, v in ce.items()) and f"以 {ce.most_common(1)[0][0]} 最多" in e
        assert f"{dev} {s.count('I/O error')} 次读写错误" in e
        ts = re.findall(r"^Dec 14 (\S+) ", s, re.M)
        assert ts == sorted(ts) and ts[-1] < "24"
    for _, s, e in _st("e03_2"):
        old = sorted((int(m), n) for n, m in re.findall(r"(\S+\.old):(\d+)", s))
        need = _ints(r"至少腾出 (\d+)MB", s)[0]
        assert len(old) == 3 and old[0][0] + old[1][0] < need <= old[2][0] and f"只删 {old[2][1]}（{old[2][0]}MB）" in e


def test_ops_setup_commands_run(tmp_path):
    """題面給的準備命令真的能跑：磁盤題生成的文件大小正確；端口題舊服務起得來、新服務報端口被佔用。"""
    env = {**os.environ, "HOME": str(tmp_path)}
    s = _st("e03_2")[0][1]
    subprocess.run(["bash", "-c", next(x for x in s.splitlines() if x.startswith("mkdir"))], env=env, check=True, timeout=60)
    for n, m in re.findall(r"(\S+):(\d+)(?=[ ;])", re.search(r"for f in (.+?;)", s)[1]):
        assert (tmp_path / "lab/logs" / n).stat().st_size == int(m) * 2**20, n
    shutil.rmtree(tmp_path / "lab")
    with socket.socket() as k:          # 題面端口可能被本機服務佔用，換成空閒端口
        k.bind(("127.0.0.1", 0))
        free = str(k.getsockname()[1])
    s, port = _st("e03_3")[0][1], _st("e03_3")[0][1].split("http.server ")[1].split()[0]
    cmd = next(x for x in s.splitlines() if x.startswith("mkdir")).replace(port, free)
    pat = f"http.server {free} --bind 127.0.0.1"
    try:
        subprocess.run(["bash", "-c", cmd], env=env, check=True, timeout=30)
        for _ in range(100):
            try:
                body = urllib.request.urlopen(f"http://127.0.0.1:{free}/", timeout=2).read()
                break
            except OSError:
                time.sleep(.1)
        assert body == b"old\n"
        r = subprocess.run(["python3", *("-m " + pat).split()], cwd=tmp_path / "lab/b", capture_output=True, text=True, timeout=30)
        assert r.returncode and "Address already in use" in r.stderr
    finally:
        subprocess.run(["pkill", "-f", pat])


def test_ops_network():
    """5 個地址用標準庫重判，可分配的恰好 2 個；網關本身不在候選裡。"""
    for _, s, e in _st("e04_1"):
        gw = ipaddress.ip_interface(re.search(r"网关是 ([\d./]+\d)", s)[1])
        rows = [ipaddress.ip_address(x) for x in re.findall(r"^\d\. (\S+)$", s, re.M)]
        ok = [i for i, a in enumerate(rows, 1) if a in gw.network and a not in (gw.ip, gw.network.network_address, gw.network.broadcast_address)]
        assert len(set(rows)) == 5 and len(ok) == 2 and gw.ip not in rows and f"第 {ok[0]}、{ok[1]} 个" in e
    for _, s, e in _st("e04_2"):
        ip = re.search(r"192\.0\.2\.\d+", s)[0]
        assert f"{ip}，" in e


def test_ops_safety_steps_and_alerts():
    """步驟書題四種情況都會出現且結論按規定；告警題的歸併和上聯關係一致，其他服務器不在故障交換機上。"""
    seen = set()
    for _, s, e in _st("e05_3"):
        tag, want = re.search("标签「(.+?)」", s)[1], re.search("更换 (\\S+) 的", s)[1]
        h, m, work, back = _ints(r"现在是 (\d+):(\d+)，剩下的步骤要 (\d+) 分钟，回退要 (\d+)", s)
        same, enough = tag == want, 240 - h * 60 - m >= work + back
        seen.add((same, enough))
        assert ("可以继续做完" in e) == (same and enough) and ("标签一致" in e) == same and ("，够；" in e) == enough
    assert len(seen) == 4
    for _, s, e in _st("e11_3"):
        up, sw, other = re.search(r"。(.+?) 接在 (SW-\d+) 上，其余服务器接在 (SW-\d+) 上", s).groups()
        down = set(re.findall(r"服务器 (N\d+) 失联", s))
        assert set(up.split("、")) == down and len(down) == 4 and sw != other and f"接入交换机 {sw} 失联" in s
        disk, temp = re.search(r"(N\d+) 硬盘", s)[1], re.search(r"(N\d+) 进风", s)[1]
        assert not {disk, temp} & down and f"② {disk} 硬盘" in e and f"{temp} 温度告警" in e


def test_ops_power():
    """負載、UPS 和雙路供電按題面重算；UPS 和超載的兩種結論都會出現，斷電前兩路都不超上限。"""
    start, over = set(), set()
    for _, s, e in _st("e12_1"):
        cap, now = _ints(r"每路上限 (\d+) A.+?一共 ([\d,]+) 瓦", s)
        assert _ints(r"合计不超过 (\d+) 瓦", e)[0] == cap * 220 * .8 - now > 0
    for _, s, e in _st("e12_2"):
        tot, past, need = _ints(r"可以撑 (\d+) 分钟，已过 (\d+) 分钟.+?关机要 (\d+) 分钟", s)
        left = tot - past
        go = left <= need + 5
        start.add(go)
        assert left > 0 and f"剩 {left} 分钟" in e and ("应马上开始" in e) == go and (go or f"还有 {left - need - 5} 分钟" in e)
    for _, s, e in _st("e12_3"):
        cap = _ints(r"每路上限 (\d+) A", s)[0]
        load, rest, bad = {"A": 0.0, "B": 0.0}, 0, []
        for n, w, how in re.findall(r"(S\d)：([\d,]+) 瓦，(.+)", s):
            w = int(w.replace(",", ""))
            if "都接" in how:
                bad.append(n)
                road = how.split("都接 ")[1][0]
                load[road] += w
            else:
                rest += w
                load = {k: v + w / 2 for k, v in load.items()}
        amps = rest / 220
        over.add(amps > cap)
        assert len(bad) == 1 and f"拿掉 {road} 路" in s and f"{bad[0]} 两条线都接在 {road} 路" in e
        assert f"约 {amps:.1f} A" in e and ("没有超过" in e) == (amps <= cap) and max(load.values()) / 220 <= cap
    assert start == over == {True, False}


def test_ops_cooling():
    """溫度表恰好一個進風過熱、一個溫差過大；漏液題剩餘時間為整數分鐘。"""
    for _, s, e in _st("e13_1"):
        rows = [(n, int(a), int(b)) for n, a, b in re.findall(r"(\w+)：进风 (\d+)°C，出风 (\d+)°C", s)]
        hot, wide = [n for n, a, _ in rows if a > 27], [n for n, a, b in rows if b - a > 15]
        assert len(rows) == 4 and len(hot) == len(wide) == 1 and hot != wide and f"{hot[0]} 进风过热" in e and f"{wide[0]} 进风正常" in e
    for _, s, e in _st("e13_2"):
        used = set(re.findall(r"U\d", re.search(r"U8。(.+?) 有设备", s)[1]))
        assert len(used) == 4 and set(re.findall(r"U\d", e)) == {f"U{i}" for i in range(1, 9)} - used
    for _, s, e in _st("e13_3"):
        h1, m1, p1, h2, m2, p2, low = _ints(r"(\d+):(\d+) 是 (\d+) kPa，(\d+):(\d+) 是 (\d+) kPa；低于 (\d+)", s)
        rate = (p1 - p2) / ((h2 - h1) * 60 + m2 - m1)
        assert low > 0 and f"下降 {rate:g} kPa" in e and f"约 {(p2 - low) / rate:g} 分钟" in e


def test_ops_gpu():
    """合格線、CSV 規則和兩兩測速都按題面重算；整台慢和單條連接慢兩種情況都會出現。"""
    kinds = set()
    for _, s, e in _st("e14_1"):
        v = [int(x) for x in re.findall(r"\d 号 (\d+)", s)]
        line = statistics.median(v) * .95
        assert len(v) == 8 and all(abs(x - line) > 1 for x in v)
        assert "不合格的是 " + "、".join(f"{i} 号" for i, x in enumerate(v) if x < line) + "；" in e and f"合格线 {line:.1f}" in e
    for _, s, e in _st("e14_2"):
        rows = [list(map(int, x.split(","))) for x in re.findall(r"^\d(?:,\d+){4}$", s, re.M)]
        lims = (_ints(r"温度达到 (\d+)", s)[0], _ints(r"门槛改为 (\d+)", s)[0])
        a, b = ("、".join(f"{r[0]} 号" for r in rows if r[1] >= x or r[3] < 16 or r[4] > 0) for x in lims)
        assert len(rows) == 8 and a != b and f"第一次标出 {a}；" in e and e.endswith(f"标出 {b}")
    for _, s, e in _st("e14_3"):
        slow = [(a, b) for a, b, v in re.findall(r"(N\d+)—(N\d+)：(\d+)", s) if int(v) < 300]
        kinds.add(len(slow))
        if len(slow) == 1:
            assert all(x in e for x in slow[0]) and "之间慢" in e
        else:
            x, = set.intersection(*map(set, slow))
            assert len(slow) == 3 and f"问题在 {x} 这一端" in e
    assert kinds == {1, 3}


def test_work_brief_forbids_live_electrical():
    """E1-5 作品題寫明不可拆電源、不可帶電操作，也不可拿生產機器製造故障。"""
    b = next(d for d in exam_seed.load() if d["skill"] == "E1-5")["work"]["briefs"][0]["brief"]
    no = "；".join(b["must_not"])
    assert "帶電" in no and "配電箱" in no and "生產機器" in no


def test_market_basis_only_operations_titles(need_jobs):
    """只收做運維的職位；銷售、售前、設計、軟件開發不收。技能頁 10 地都列、有命中。"""
    rx = re.compile(ROUTE_TITLE_RE["E"].replace(r"\y", r"\b"), re.I)
    for t in ("Data Center Technician II", "Critical Facilities Engineer", "机房运维工程师", "智算运维工程师", "Server Hardware Technician"):
        assert rx.search(t), t
    for t in ("Director, AI and Data Centre Sales", "智算解决方案经理（洛阳）", "数据中心销售负责人", "Data Center Design Lead, APAC",
              "Senior Full Stack Software Engineer, Data Center Operations", "SQL Server Developer"):
        assert not rx.search(t), t
    d = client.get("/api/skills/E1-1", params={"region": "hk"}).json()
    ms = d["market"]["markets"]
    assert len(ms) == 10 and sum(m["hit"] for m in ms) >= 50 and all(m["hit"] <= m["total"] for m in ms)


def test_safety_boundary_written():
    """配電技能寫明只識別和上報、檢修交給持證電工；安全技能寫明本路線不教帶電作業。"""
    by = {s["code"]: s for s in E}
    assert any("持證電工" in x for x in by["E1-2"]["rubric"]) and any("持證" in x for x in by["E0-5"]["learn_topics"])


def test_choice_numeric_answers():
    """M17-12c：新卷（s4～s6）的計算題按題面另外重算。"""
    d = {x["skill"]: x for x in exam_seed.load()}
    net = ipaddress.ip_network("10.0.8.0/22")
    for code, start, ans in (
            ("E0-1", "8 塊 2TB", f"{(8 - 2) * 2}TB"), ("E0-1", "4 塊 4TB", f"{4 * 4 // 2}TB"), ("E0-1", "重建一塊 4TB", f"{4_000_000 / 200 / 3600:.1f} 小時"),
            ("E0-2", "機櫃允許用電", f"{(3500 - 2900) // 250} 台"), ("E0-2", "一台服務器佔用 U20", f"{2 * 4.445:.1f} 厘米"),
            ("E0-4", "網段 10.0.8.0/22", str(net[-2])), ("E0-4", "子網掩碼 255.255.255.240", f"/{ipaddress.ip_network('0.0.0.0/255.255.255.240').prefixlen}"),
            ("E1-1", "規定故障期間", f"{120 // 30 + 1} 次"), ("E1-1", "磁盤現在用了", f"{(90 - 78) // 2} 天"), ("E1-1", "一個月按 30 天算，系統", f"{1 - 72 / 43200:.2%}"),
            ("E1-2", "一個機櫃一天", f"{120 // 24} kW"), ("E1-2", "4 台 UPS", f"{3 * 100} kW"), ("E1-2", "發電機油箱", f"{2000 // 250} 小時"),
            ("E1-2", "電表顯示 230", f"{230 * 10 * .9:,.0f} W"), ("E1-2", "機櫃有 10 台", f"{10 * 500 // 1000} kW，沒有超過上限"),
            ("E1-3", "進風 22°C", f"{22 + (34 - 22) * 2}°C"), ("E1-3", "一個液冷機櫃", f"{80 * .25:.0f} kW"), ("E1-3", "一台空調停機，室溫每", f"{(30 - 24) * 5} 分鐘"),
            ("E1-4", "每台 GPU 服務器最大", f"{int(42 / 10.2)} 台"), ("E1-4", "8 張顯卡每張 700", f"{8 * 700 * 10 // 1000} 度（kWh）")):
        it = next(i for s in d[code]["choice"]["sets"] for i in s["items"] if i[0].startswith(start))
        assert [it[2][k] for k in it[3]] == [ans], (code, start)
    for ip, private in (("10.20.30.40", True), ("172.16.5.9", True), ("8.8.8.8", False), ("172.50.1.1", False)):
        assert ipaddress.ip_address(ip).is_private is private
