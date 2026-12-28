# 用途：路線 F「AI 協同數據分析」測試（M17-9，2026-12-19）：開放可見、練習可做、正式考試＝選擇題＋上機題（④，live_data）、機會頁暫不收、
#       27 道上機題的參考答案按題面文字另外重算核對，SQL 題在 SQLite 實際執行；
#       市場依據只收數據分析類職位；SQL 練習題的答案在 SQLite 上實際執行核對，計算題重算。
from __future__ import annotations

import random
import re
import sqlite3
import statistics
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from pathpilot import attempts, exam_seed, honors, leaderboard, live_data, live_ops, live_soft, live_task, main, practice, skill_seed, skills
from pathpilot.db import get_engine
from pathpilot.mcp.bank import TASKS
from pathpilot.models import Question, QuestionTemplate, User
from pathpilot.route_titles import ROUTE_TITLE_RE

client = TestClient(main.app)
F = skill_seed.SKILLS_F
COOP = {m["skill"] for m in TASKS.values()}        # 已有協作題的技能（M19-5）


@pytest.fixture(autouse=True)
def _seed():
    with get_engine().begin() as c:
        skill_seed.seed(c)
        exam_seed.seed(c)
        live_data.seed(c)
    skills.clear_cache()


def _right(code: str, start: str) -> list[str]:
    """按題目開頭取正確選項的文字。"""
    d = next(x for x in exam_seed.load() if x["skill"] == code)
    it = next(i for s in d["practice"]["sets"] for i in s["items"] if i[0].startswith(start))
    return [it[2][k] for k in it[3]]


def test_visible_and_practice_ready():
    """樹 5＋5 項全部開放；除作品證據外每項 2 組練習、每組 5 題；勳章牆和排行含 F。"""
    t = client.get("/api/skills/tree", params={"route": "F", "script": "hans"}).json()
    assert [len(x["skills"]) for x in t["tiers"]] == [5, 5, 0, 0] and t["route_name"] == "AI 协同数据分析"
    with get_engine().connect() as c:
        for s in F:
            items = practice.list_for_skill(c, s["code"])["items"]
            assert len(items) == (0 if s["code"] == "F1-5" else 2) and all(i["n_items"] == 5 for i in items)
        assert "F" in leaderboard._routes(c) and sum(s["route"] == "F" for s in honors._skills(c)) == 10


def _open(monkeypatch):
    st = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: st)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題


def test_formal_exam_open(monkeypatch):
    """每項 6 卷選擇題＋3 道上機題、F1-5 一道作品題都已上架，各過一道才到平台初評；機會頁接口可用（⑥）。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        for s in F:
            rows = c.execute(select(Question.qtype, Question.status, QuestionTemplate.time_limit_sec)
                             .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                             .where(Question.skill_code == s["code"], Question.practice_only.is_(False))).all()
            got = sorted((r.qtype, r.status) for r in rows)
            if s["code"] == "F1-5":
                assert got == [("work_brief", "approved")]
                continue
            assert got == [("choice", "approved")] * 6 + [("live_task", "approved")] * 3 + [("mcp_task", "approved")] * (3 if s["code"] in COOP else 0), s["code"]
            assert {r.time_limit_sec for r in rows if r.qtype == "live_task"} == {7200}
            assert attempts.skill_question_count(c, s["code"], hands_on=True) == (6 if s["code"] in COOP else 3)
            assert {x["kind"]: x["count"] for x in s["verify_combo"]} == {"micro": 1, "work": 1}
    for s in F:
        d = client.get(f"/api/skills/{s['code']}", params={"script": "hans"}).json()
        assert d["test"]["available"] is True and "需自备" in d["verify"]["kit"] and s["needs_desktop"], s["code"]
        assert s["code"] == "F1-5" or ("协作题" if s["code"] in COOP else "再做上机题") in d["test"]["notice"]
    assert client.get("/api/opp/ladder", params={"route": "F"}).status_code == 200


def test_choice_before_live(monkeypatch):
    """還沒過選擇題時只抽選擇題。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        uid = c.execute(User.__table__.insert().values(phone="+8619900003792").returning(User.id)).scalar_one()
        c.execute(update(Question).where(Question.skill_code == "G0-1", Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        for i in range(8):
            sp = c.begin_nested()
            a, _ = attempts.start(c, uid, "G0-1", rng=random.Random(i))
            assert a["qtype"] == "choice"
            sp.rollback()
        c.rollback()


def test_market_basis_only_analysis_titles(need_jobs):
    """只收數據分析、BI、報表崗；純需求分析、數據科學、銷售、標註不收。技能頁 10 地都列、有命中。"""
    rx = re.compile(ROUTE_TITLE_RE["F"].replace(r"\y", r"\b"), re.I)
    for t in ("Data Analyst (F/H)", "Senior Power BI Developer", "数据分析师（官方ETC）", "Business Intelligence Analyst III", "データアナリスト", "Datenanalyst (m/w/d)"):
        assert rx.search(t), t
    for t in ("Business Analyst", "IT Business Analyst - #1855", "Data Scientist", "Data Entry Clerk", "Data Analytics Sales Manager", "数据标注员", "Data Center Technician"):
        assert not rx.search(t), t
    ms = client.get("/api/skills/F0-2", params={"region": "hk"}).json()["market"]["markets"]
    assert len(ms) == 10 and sum(m["hit"] for m in ms) >= 500 and all(m["hit"] <= m["total"] for m in ms)


def test_sql_answers_by_running():
    """SQL 題在 SQLite 實際跑一遍，結果和標準答案一致。"""
    db = sqlite3.connect(":memory:")
    q = lambda s: db.execute(s).fetchall()  # noqa: E731
    db.execute("create table a(amount)")
    db.executemany("insert into a values(?)", [(1,)] * 7 + [(None,)] * 3)
    n = q("select count(*), count(amount) from a")[0]
    assert _right("F0-2", "orders 表有 10 行") == [f"{n[0]} 和 {n[1]}"]
    db.executescript("""create table c(id, city, phone); insert into c values(1,'深圳','1'),(2,'香港',null),(3,null,'3'),(4,'上海','4'),(5,'廣州','5');
        create table o(id, customer_id, status, amount, created_at);
        insert into o values(11,1,'paid',10,'2026-04-30 18:00:00'),(12,2,'new',20,'2026-04-01 00:00:00'),(13,3,'paid',30,'2026-05-01 00:00:00');
        create table i(order_id); insert into i values(11),(11),(11),(12),(13);""")
    assert q("select count(*) from c where phone is null") == [(1,)] and q("select count(*) from c where phone = null") == [(0,)]
    assert _right("F0-2", "沒有電話") == ["WHERE phone IS NULL"]
    assert q("select id from c where city <> '深圳' order by id") == [(2,), (4,), (5,)] and _right("F0-2", "條件 WHERE city") == ["錯誤"]
    rows = len(q("select * from c left join o on o.customer_id = c.id"))
    assert _right("F0-2", "customers 表有 5 人") == [f"{rows} 行"]
    assert q("select sum(o.amount) from o join i on i.order_id = o.id") == [(80,)] and q("select sum(amount) from o") == [(60,)]
    assert q("select count(*) from o where created_at >= '2026-04-01' and created_at < '2026-05-01'") == [(2,)]
    assert q("select count(*) from o where created_at between '2026-04-01' and '2026-04-30'") == [(1,)]
    none = [(4,), (5,)]
    assert q("select c.id from c left join o on o.customer_id=c.id where o.id is null order by 1") == none
    assert q("select id from c where not exists (select 1 from o where o.customer_id=c.id) order by 1") == none
    assert q("select id from c where id not in (select customer_id from o) order by 1") == none
    assert q("select c.id from c join o on o.customer_id=c.id where o.id is null") == []
    assert len(_right("F0-2", "orders.customer_id 沒有空值")) == 3
    assert len(q("select c.id from c left join o on o.customer_id=c.id where o.status='paid'")) == 2 and _right("F0-2", "LEFT JOIN 之後") == ["錯誤"]
    db.execute("insert into o values(14,1,'paid',5,'2026-06-01 00:00:00')")
    rn = _right("F0-2", "要取每位客戶最新")[0]
    assert q(f"select id from (select id, {rn} r from o) where r = 1 order by id") == [(12,), (13,), (14,)]


def test_numeric_answers_recomputed():
    """計算題按題面重算。"""
    for code, start, ans in (
            ("F0-1", "A 倉有 120", f"{(120 * .05 + 80 * .1) / 200:.0%}"), ("F0-3", "一個頁面有", f"{40 / 800:.0%}"),
            ("F0-3", "銷售額由上月", f"約 {50 / 150:.1%}"), ("F0-3", "甲店 100", f"{(100 * 50 + 300 * 90) // 400} 元"),
            ("F0-5", "10,000 筆", f"約 {90 / 387:.0%}"), ("F1-1", "AI 匯總", f"總計應是 {320 + 210 + 180} 萬"),
            ("F1-2", "銷售額＝", f"下降 {1 - 1.1 * .8:.0%}"), ("F1-3", "一次促銷", f"虧 {12000 - 500 * 20:,} 元"),
            ("F1-3", "一個工具", f"{50 * 80 - 3000:,} 元"), ("F1-4", "手工做報表", f"第 {12 / 1.5:.0f} 週")):
        assert _right(code, start) == [ans], (code, start)
    flow = [1 - 300 / 1000, 1 - 240 / 300, 1 - 60 / 240]
    assert max(flow) == flow[2] and _right("F1-2", "商品頁 1,000") == ["付款頁到完成付款"]


# ---------------- 上機題（live_data）：參考答案按題面文字重算 ----------------

P = [live_data._no(live_task.attempt_seed(i)) for i in range(1, 300)]


def _st(key):
    """逐份材料給出（題面, 參考答案）。"""
    t = live_data.DATA[key]
    return [(t.statement(p), t.expect(p)) for p in P]


def _tables(s: str) -> list[list[list[str]]]:
    """題面裡的逗號分隔表（不含表頭），按出現次序；連續、列數相同且含數字或空格的行算一張表。"""
    out, cur = [], []
    for ln in s.split("\n") + [""]:
        x = ln.split(",")
        if len(x) > 1 and "；" not in ln and "交的内容" not in ln and (not cur or len(cur[0]) == len(x)):
            cur.append(x)
        else:
            if cur:
                out.append(cur[1:])
            cur = []
    return out


def _f(rx, s):
    """按正則取數字（去千分位）。"""
    m = re.search(rx, s)
    assert m, (rx, s)
    return [float(x) for x in m.groups()]


def _near(a, b, tol):
    assert abs(a - b) <= tol + 1e-9, (a, b)


def test_live_render():
    """27 道題：同一作答重算一致、題面簡體、不含參考答案；鍵和其他路線不撞；錄法按錄屏。"""
    from pathpilot.zh import t2s

    assert len(live_data.DATA) == 27 and not set(live_data.DATA) & (set(live_task.TASKS) | set(live_soft.SOFT) | set(live_ops.OPS))
    for key, t in live_data.DATA.items():
        assert len(t.rubric) == 5 and len(t.title) <= 64
        for p, (s, e) in zip(P[:40], _st(key)):
            assert s == t.statement(dict(p)) and e.startswith("参考：") and "参考：" not in s and len(s) < 1800, key
            assert "{" not in s + e and "下方填写" in s, key
        assert t2s(s) == s and t2s(e) == e and all(t2s(x) == x for x in (*t.rubric, t.note_hint, t.title)), key
        assert len({s for s, _ in _st(key)}) > 290, key   # 每次材料不同
        ins = live_task.instance({"id": 5}, live_task.content_for(key))
        assert ins["soft"] and "不用录屏" in "".join(ins["rules"])
    assert all(t2s(x) == x for x in (*live_data.DATA_RULES, live_data.NOTICE))


def test_live_cleaning():
    """三張髒表按題面規則重新清洗。"""
    for s, e in _st("f01_1"):
        rows = [(i, tuple(map(int, re.findall(r"\d+", d)[-2:])), a.removesuffix("区"), re.sub(r"\D", "", m)) for i, d, a, m in _tables(s)[0]]
        uniq = set(rows)
        bad = {i for i in {r[0] for r in uniq} if len({r for r in uniq if r[0] == i}) > 1 or any(r[0] == i and not r[3] for r in uniq)}
        good = [r for r in uniq if r[0] not in bad]
        assert len(rows) == 13 and len(bad) == 2 and len(rows) - len(uniq) == 2 and sum(r[0] in bad for r in rows) == 3
        assert f"待核对 {'、'.join(sorted(bad))}（" in e and f"有效 {len(good)} 单" in e and f"总合计 {sum(int(r[3]) for r in good)} 元" in e
        for a in {r[2] for r in good}:
            assert f"{a} {sum(int(r[3]) for r in good if r[2] == a)} 元" in e
    for s, e in _st("f01_2"):
        shops, hours = _tables(s)
        names, by = dict(shops), Counter()
        for i, h in hours:
            by[i.strip().zfill(3)] += float(h)
        lost, = set(by) - set(names)
        assert all(f"{n} {by[i]:g} 小时" in e for i, n in names.items()) and f"匹配不到的是 {lost}，{by[lost]:g} 小时" in e
        assert f"总工时 {sum(by.values()):g} 小时" in e and any(i != i.strip() for i, _ in hours) and any(len(i) < 3 for i, _ in hours)
    for s, e in _st("f01_3"):
        box = {n: int(b) for n, b in re.findall(r"([^：，]+?)每箱 (\d+) 件", s)}
        alias = dict(re.findall(r"「(.+?)」就是「(.+?)」", s))
        by = Counter()
        for w, g, n, u in _tables(s)[0]:
            g = alias.get(g.strip(), g.strip())
            if int(n) < 0:
                assert f"{w}{g} {n} 件这一行" in e
            else:
                by[g] += int(n) * (box[g] if u == "箱" else 1)
        assert set(by) == set(box) and all(f"{g} {n} 件" in e for g, n in by.items())


def _db(s: str) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.executescript("\n".join(re.findall(r"^(?:CREATE|INSERT)[\s\S]+?;$", s, re.M)))
    return db


def test_live_sql_runs():
    """題面的建表語句能在 SQLite 執行，另寫的查詢和參考答案一致；AI 的錯查詢確實得出寫明的錯結果。"""
    for s, e in _st("f02_1"):
        db = _db(s)
        sql = ("select coalesce(city,'未填写'), count(*), sum(amount) from orders where status='paid' and created_at >= '2026-04-01' "
               "and created_at < '2026-05-01' group by 1 order by 3 desc")
        got = sorted(db.execute(sql).fetchall(), key=lambda x: (-x[2], x[0]))   # 金額相同時名次不定，按城市名排
        assert "参考：" + "；".join(f"{c} {n} 单、{a} 元" for c, n, a in got) + "。" in e and len(got) == 3
        edge = db.execute("select count(*) from orders where status='paid' and created_at > '2026-04-30' and created_at < '2026-05-01'").fetchone()[0]
        db.execute("insert into orders values(1,'上海','paid',5,'2026-05-01 00:00:00')")
        assert edge == 1 and sorted(db.execute(sql).fetchall(), key=lambda x: (-x[2], x[0])) == got
    for s, e in _st("f02_2"):
        db = _db(s)
        for n, o, g, f in db.execute("""select c.name, (select count(*) from orders where customer_id=c.id),
                (select coalesce(sum(qty*price),0) from items join orders on orders.id=order_id where customer_id=c.id),
                (select coalesce(sum(freight),0) from orders where customer_id=c.id) from customers c"""):
            assert f"{n}：{o} 单，商品 {g} 元，运费 {f} 元" in e
        assert "：0 单" in e
        naive = db.execute("select sum(freight) from orders join items on order_id=id").fetchone()[0]
        assert naive > db.execute("select sum(freight) from orders").fetchone()[0]
    for s, e in _st("f02_3"):
        got = _db(s).execute("""select customer, id, amount, amount - prev from (select *, lag(amount) over (partition by customer order by created_at) prev,
            row_number() over (partition by customer order by created_at desc) rn from orders where status='paid') where rn=1""").fetchall()
        assert len(got) == 3 and all(f"{c}：最近一单 {i}，{a} 元，比上一单{'多' if d > 0 else '少'} {abs(d)} 元" in e for c, i, a, d in got)
    for s, e in _st("f11_3"):
        db = _db(s)
        bad = db.execute(live_data.AI_SQL).fetchall()
        good = db.execute("select city, count(*), sum(freight) from orders group by city").fetchall()
        wrong, right = e.split("。正确结果：")
        assert sorted(bad) != sorted(good) and len(bad) == 2
        assert all(f"{c} {n} 单、运费 {f} 元" in wrong for c, n, f in bad) and all(f"{c} {n} 单、运费 {f} 元" in right for c, n, f in good)


def test_live_metrics():
    """轉化率、復購率、環比同比按題面重算。"""
    for s, e in _st("f03_1"):
        ok = [(v, int(o)) for v, o in _tables(s)[0] if v != "TEST"]
        a, b, c, d = sum(o for _, o in ok), len(ok), len({v for v, o in ok if o}), len({v for v, _ in ok})
        assert f"按访问算 {a}÷{b}＝{a / b:.1%}，按访客算 {c}÷{d}＝{c / d:.1%}" in e and a / b != c / d
    for s, e in _st("f03_2"):
        rows = _tables(s)[0]
        apr, mar = Counter(c for c, d in rows if d[5:7] == "04"), {c for c, d in rows if d[5:7] == "03"}
        a, b, n = sum(x > 1 for x in apr.values()), len(set(apr) & mar), len(apr)
        assert f"4 月客户 {n} 人；口径甲 {a}÷{n}＝{a / n:.1%}，口径乙 {b}÷{n}＝{b / n:.1%}；" in e and 0 < a < b < n and mar - set(apr)
    for s, e in _st("f03_3"):
        d, now = _f(r"本月 1–(\d+) 日销售额 (\d+) 万", s)
        last, full = _f(r"日 (\d+) 万元，上月全月 (\d+) 万", s)
        yoy, c0, c1, goal = *_f(r"去年.+日 (\d+) 万", s), *_f(r"上月同期 ([\d.]+)%，本月 ([\d.]+)%", s), *_f(r"目标 (\d+) 万", s)
        sg = lambda x: f"{'上升' if x >= 0 else '下降'} {abs(x):.1%}"  # noqa: E731
        assert f"环比 {sg(now / last - 1)}，同比 {sg(now / yoy - 1)}" in e and f" {abs(c1 - c0):.1f} 个百分点，相对{sg(c1 / c0 - 1)}" in e
        _near(_f(r"平均每天要 ([\d.]+) 万", e)[0], (goal - now) / (30 - d), .05)
        assert full > last and goal > now and c1 != c0


def test_live_charts():
    """走勢圖的高低點、截斷坐標軸的倍數、看板的 4 個數按題面重算。"""
    for s, e in _st("f04_1"):
        v = [int(x[1]) for x in _tables(s)[0]]
        d = _f(r"12 月只有 1–(\d+) 日", s)[0]
        assert len(v) == 12 and f"最高是 {v.index(max(v[:11])) + 1} 月 {max(v[:11])} 万元，最低是 {v[:11].index(min(v[:11])) + 1} 月 {min(v[:11])} 万元" in e
        assert f"平均每天 {v[11] / d:g} 万元" in e and v[11] < min(v[:11])
    miss = set()
    for s, e in _st("f04_2"):
        rows = [(n, int(a), int(t)) for n, a, t in _tables(s)[0]]
        x0, v = _f(r"坐标轴从 (\d\d+) 开始", s)[0], [a for _, a, _ in rows]
        assert f"实际是 {max(v) / min(v):.2f} 倍，图乙看起来是 {(max(v) - x0) / (min(v) - x0):.2f} 倍" in e and len(set(v)) == 7
        assert "次序 " + "、".join(n for n, *_ in sorted(rows, key=lambda r: -r[1])) + "；" in e
        low = [n for n, a, t in rows if a < t]
        miss.add(bool(low))
        assert f"没有达标：{'、'.join(low) or '没有，全部达标'}；" in e
    assert True in miss
    for s, e in _st("f04_3"):
        rows = [(c, *map(int, x)) for _, c, *x in _tables(s)[0]]
        pick = re.search(r"再筛选「(.+?)」", s)[1]
        for name, rs in (("全部渠道", rows), (pick, [r for r in rows if r[0] == pick])):
            n, a, b = (sum(r[i] for r in rs) for i in (1, 2, 3))
            assert f"{name}：单数 {n}，净销售额 {a - b} 元，客单价 {a / n:.1f} 元，退款率 {b / a:.1%}" in e


def _diff(na, xa, nb, xb):
    a, b = xa / na, xb / nb
    m = (xa + xb) / (na + nb)
    return b - a, (b - a) / (m * (1 - m) * (1 / na + 1 / nb)) ** .5, 1.96 * (a * (1 - a) / na + b * (1 - b) / nb) ** .5


def test_live_stats():
    """平均數、中位數、區間按題面重算；「看得出」和「看不出」兩種結論都會出現，且離臨界值有距離。"""
    for s, e in _st("f05_1"):
        v = [int(x) for x in re.search(r"（分钟）：([\d、]+)", s)[1].split("、")]
        late = sum(x > 45 for x in v)
        assert len(v) == 15 and f"平均数 {statistics.mean(v):.1f} 分钟，中位数 {statistics.median(v):g} 分钟，超过 45 分钟的有 {late} 单（{late / 15:.1%}）" in e
        assert f"去掉两个最大值后平均数是 {sum(sorted(v)[:13]) / 13:.1f} 分钟" in e
    seen = set()
    for s, e in _st("f05_2"):
        na, xa, nb, xb = _f(r"旧版：(\d+) 人，(\d+) 人下单。新版：(\d+) 人，(\d+) 人", s)
        d, z, m = _diff(na, xa, nb, xb)
        seen.add(d > m)
        assert not 1.5 < abs(z) < 2.4 and (d > m) == ("可以说新版转化率更高" in e) == (z > 1.96)
        assert f"旧版 {xa / na:.2%}，新版 {xb / nb:.2%}，相差 {d * 100:.2f} 个百分点，95% 区间约 {(d - m) * 100:.2f} 到 {(d + m) * 100:.2f} 个百分点" in e
    assert seen == {True, False}
    seen = set()
    for s, e in _st("f05_3"):
        (a, n1, x1, _), (b, n2, x2, _), (c, n3, x3, how) = _tables(s)[0]
        n1, x1, n2, x2, n3, x3 = map(int, (n1, x1, n2, x2, n3, x3))
        d, z, m = _diff(n1, x1, n2, x2)
        one = lambda n, x: 1.96 * (x / n * (1 - x / n) / n) ** .5  # noqa: E731
        seen.add(d > m)
        assert f"{a} {x1 / n1:.1%}±{one(n1, x1):.1%}，{b} {x2 / n2:.1%}±{one(n2, x2):.1%}，{c} {x3 / n3:.1%}；" in e and "老会员" in how
        assert not 1.5 < z < 2.4 and (d > m) == (f"可以说{b}较高" in e) and x3 / n3 > x2 / n2 > x1 / n1
    assert seen == {True, False}


def test_live_ai_check():
    """會員分組按題面重算；AI 報告逐句重算，恰好 2 句錯、改正的數字正確。"""
    for s, e in _st("f11_1"):
        rows = _tables(s)[0]
        assert len({r[0] for r in rows}) == 10
        for k in ("金卡", "银卡", "普通"):
            v = [r for r in rows if r[2] == k]
            tot = sum(int(r[3]) for r in v)
            assert f"{k} {len(v)} 人，合计 {tot} 元，平均每单 {tot / sum(int(r[4]) for r in v):.1f} 元" in e
    pairs = set()
    for s, e in _st("f11_2"):
        rows = [(n, int(a), int(b)) for n, a, b in _tables(s)[0]]
        sa, sb = sum(r[1] for r in rows), sum(r[2] for r in rows)
        g, t = max(rows, key=lambda r: r[2] - r[1]), max(rows, key=lambda r: r[2])
        x = sb / sa - 1
        true = [f"本月合计 {sb} 万元", f"本月合计比上月{'上升' if x >= 0 else '下降'} {abs(x):.1%}", f"增加金额最多的是{g[0]}，增加 {g[2] - g[1]} 万元",
                f"本月最高的是{t[0]}，占合计的 {t[2] / sb:.1%}", f"有 {sum(r[2] < r[1] for r in rows)} 个区比上月下降"]
        says = re.findall(r"^\d\. (.+)$", s, re.M)
        bad = [i for i in range(5) if says[i] != true[i]]
        pairs.add(tuple(bad))
        assert len(says) == 6 and len(bad) == 2 and says[5].startswith("下降的区是因为")
        assert "参考：" + "；".join(f"第 {i + 1} 句错，应为「{true[i]}」" for i in bad) + "；第 6 句" in e
    assert len(pairs) == 10


def test_live_attribution():
    """拆解、結構變化、漏數三題按題面重算，主要渠道和因素唯一且明顯。"""
    facs = set()
    for s, e in _st("f12_1"):
        rows = [(r[0], *map(int, r[1:])) for r in _tables(s)[0]]
        diff = {r[0]: r[6] - r[3] for r in rows}
        w = min(rows, key=lambda r: r[6] - r[3])
        c = {"访客数": w[4] / w[1] - 1, "转化率": (w[5] / w[4]) / (w[2] / w[1]) - 1, "客单价": (w[6] / w[5]) / (w[3] / w[2]) - 1}
        k = min(c, key=c.get)
        facs.add(k)
        assert sum(diff.values()) < 0 and f"总变化 {sum(diff.values()):+d} 元" in e and f"主要来自{w[0]}的{k}" in e
        assert all(f"{n} {x:+d} 元" in e for n, x in diff.items()) and c[k] < -.25 and all(abs(x) < .05 for n, x in c.items() if n != k)
        assert all(f"{n}{'上升' if x >= 0 else '下降'} {abs(x):.1%}" in e for n, x in c.items())
    assert len(facs) == 3
    for s, e in _st("f12_2"):
        (a, b) = [list(map(int, r[1:])) for r in _tables(s)[0]]
        t0, t1 = (a[1] + b[1]) / (a[0] + b[0]), (a[3] + b[3]) / (a[2] + b[2])
        keep = (a[0] * a[3] / a[2] + b[0] * b[3] / b[2]) / (a[0] + b[0])
        assert a[3] / a[2] > a[1] / a[0] and b[3] / b[2] > b[1] / b[0] and t1 < t0 < keep
        assert f"整体 {t0:.2%}→{t1:.2%}；按上月占比重算是 {keep:.2%}" in e
    for s, e in _st("f12_3"):
        ps = re.search(r"日期,(.+?),(.+?),(.+?),支付", s).groups()
        v = [list(map(int, r[1:])) for r in _tables(s)[0]]
        miss = [(d, x[3] - sum(x[:3])) for d, x in enumerate(v, 1) if x[3] != sum(x[:3])]
        assert len(v) == 10 and len(miss) == 2 and f"{ps[0]}：{'、'.join(f'{d} 日漏 {n} 单' for d, n in miss)}，" in e
        f = [x[2] for x in v]
        day = next(d for d in range(1, 11) if f[d - 1] < 70)
        a, b = statistics.mean(f[:day - 1]), statistics.mean(f[day - 1:])
        assert max(f[day - 1:]) < 70 < min(f[:day - 1]) and f"{ps[2]}从 {day} 日起" in e and f"平均每天 {a:.1f} 单，之后 {b:.1f} 单（下降 {1 - b / a:.1%}）" in e


def test_live_decisions():
    """促銷、工具、選址三題的金額按題面重算；賺和虧都會出現。"""
    seen = set()
    for s, e in _st("f13_1"):
        days, price, sale, cost = _f(r"促销 (\d+) 天；平时售价 (\d+) 元，促销价 (\d+) 元，每件成本 (\d+)", s)
        base, sold, fee = _f(r"每天卖 (\d+) 件，促销期间每天卖 (\d+) 件；另付广告费 (\d+)", s)
        net = lambda q: days * (q * (sale - cost) - base * (price - cost)) - fee  # noqa: E731
        need = _f(r"至少卖 (\d+) 件", e)[0]
        seen.add(net(sold) > 0)
        assert f"{'多赚' if net(sold) > 0 else '少赚'} {abs(net(sold)):.0f} 元" in e and net(need) >= 0 > net(need - 1)
    assert seen == {True, False}
    for s, e in _st("f13_2"):
        n, fee, once, save = _f(r"给 (\d+) 个人[\s\S]+?收费 (\d+) 元；一次性培训和设置费 (\d+) 元；供应商说每人每月能省 (\d+) 小时", s)
        pay, use = _f(r"人工成本 (\d+) 元；.+?供应商说的 (\d+)%", s)
        got = [x for rx in (r"供应商的说法每月净省 (\d+) 元，(\d+) 个月", r"试用结果每月净省 (\d+) 元，(\d+) 个月") for x in _f(rx, e)]
        for (m, k), u in zip((got[:2], got[2:]), (1, use / 100)):
            _near(m, n * (save * u * pay - fee), .5)
            assert (k - 1) * m < once <= k * m
    for s, e in _st("f13_3"):
        rows = [(n, *map(int, x)) for n, *x in _tables(s)[0]]
        best = []
        for k, part in ((1, e.split("；客人少两成")[0]), (.8, e.split("；客人少两成")[1])):
            p = {n: v * k * u * .6 - r for n, r, v, u in rows}
            best.append(max(p, key=p.get))
            assert f"最好是{best[-1]}" in part
            for n, x in p.items():
                _near(_f(rf"{n} (-?\d+) 元", part)[0], x, 1)
        assert best[0] != best[1]


def test_live_automation():
    """合併、檢查列名、去重入庫按題面重算；題面寫的規則在 SQLite 主鍵更新下得出同樣結果。"""
    for s, e in _st("f14_1"):
        ts, gone = _tables(s), re.search(r"把 (\S+\.csv) 移走", s)[1]
        n, m = Counter(), Counter()
        for t in ts:
            for shop, a, b in t:
                n[shop] += int(a)
                m[shop] += int(b)
        assert len(ts) == 3 and f"【{gone}】" in s and f"缺 {gone} 时" in e and f"总销售额 {sum(m.values())} 元" in e
        assert all(f"{k} {n[k]} 单、{m[k]} 元" in e for k in n)
    for s, e in _st("f14_2"):
        a, b, c = _tables(s)
        bad = [r[0] for r in c if not r[2].isdigit()]
        new = re.search(r"改了列名）\n单号,地区,(.+)", s)[1]
        assert len(a) == len(b) == len(c) == 4 and len(bad) == 1 and f"有问题的是 {bad[0]}" in e and f"多了「{new}」" in e
        assert f"a.csv 合计 {sum(int(r[2]) for r in a)} 元" in e and f"c.csv 合计 {sum(int(r[2]) for r in c if r[2].isdigit())} 元" in e
    for s, e in _st("f14_3"):
        a, b = _tables(s)
        db = sqlite3.connect(":memory:")
        db.execute("create table o(id text primary key, amount int)")
        got = []
        for t in (a, b, b):
            db.executemany("insert into o values(?,?) on conflict(id) do update set amount=excluded.amount", t)
            got.append(db.execute("select count(*), sum(amount) from o").fetchone())
        chg = [i for i, x in b if i in dict(a) and dict(a)[i] != x]
        assert got[1] == got[2] and len(chg) == 1 and f"被更新的是 {chg[0]}；" in e
        assert f"batch1 后 {got[0][0]} 行、{got[0][1]} 元；batch2 后 {got[1][0]} 行、{got[1][1]} 元" in e
        assert f"会变成 {sum(int(x) for _, x in a + b + b)} 元" in e


def test_choice_numeric_answers():
    """正式選擇題裡的計算題重算。"""
    d = {x["skill"]: x for x in exam_seed.load()}

    def right(code, start):
        it = next(i for s in d[code]["choice"]["sets"] for i in s["items"] if i[0].startswith(start))
        return [it[2][k] for k in it[3]]
    for code, start, ans in (
            ("F0-3", "四月銷售額 120", f"{120 / 100 - 1:.0%}"), ("F0-5", "一種病每", f"{1 / (1 + 999 * .05):.0%}"), ("F1-2", "甲產品", f"約 {20 / 30:.0%}"),
            ("F1-3", "投入 4 萬", f"{40000 // 5000} 個月"), ("F1-3", "一台機器", f"每月虧 {350 - 300} 元"),
            # M17-12c 新卷（s4～s6）
            ("F0-1", "A 店寫 250", f"{250 * 1000 + 80000:,} 元"), ("F0-1", "A 表有 500", f"{500 + 480 - 450} 位"),
            ("F0-3", "500 位訪客", f"{20 / 500:.0%}"), ("F0-3", "週一新增", f"{50 / 200:.0%}"), ("F0-3", "銷售額上月", f"低了 {1 - 1.1 * .9:.0%}"),
            ("F0-3", "平均庫存", f"{300 // 20} 天"), ("F0-3", "廣告費 6,000", f"{(6000 + 4000) // 50} 元"), ("F0-3", "本月銷售目標", f"{92 / 80:.0%}"),
            ("F0-3", "100 位購買過", f"{(100 - 70) / 100:.0%}"), ("F0-4", "柱形圖顯示 A 店", f"{50 / 40 - 1:.0%}"), ("F0-4", "縱軸用對數", f"{100 * 10 ** 2:,}"),
            ("F0-5", "甲班 30 人", f"{(30 * 80 + 20 * 70) // 50} 分"), ("F0-5", "擲一顆公平的骰子", f"1/{6 * 6}"), ("F0-5", "舊版轉化率", f"{4.4 / 4 - 1:.0%}"),
            ("F0-5", "做 20 個", f"{20 * .05:.0f} 個"), ("F0-5", "10 位客戶的評分", f"{(10 * 4 - 1) / 9:.1f}"),
            ("F1-1", "AI 算出平均每單", f"不對，應約為 {1200000 // 10000} 元"), ("F1-1", "AI 把 500 條", f"{6 / 50:.0%}"), ("F1-1", "銷量由 60 件", f"下降約 {1 - 40 / 60:.0%}"),
            ("F1-2", "客戶數由 1,000", f"下降 {1 - 1100 * 180 / 200000:.0%}"), ("F1-2", "促銷期間", f"{500 - 400} 件"), ("F1-2", "投放廣告", f"{12 - 5} 個百分點"),
            ("F1-2", "甲渠道", f"{(1000 * .05 + 3000 * .01) / 4000:.0%}"), ("F1-3", "活動花費", f"{10 * 3 // 10 - 2} 萬元"), ("F1-3", "甲方案投入", f"甲，{36 - 20} 萬對 {12 - 5} 萬"),
            ("F1-3", "每位客戶一年", f"{300 - 180 - 90} 元"), ("F1-4", "API 每頁", f"{-(-1250 // 100)} 頁"), ("F1-4", "手工報表每天", f"{(20 - 5) * 22 / 60} 小時")):
        assert right(code, start) == [ans], (code, start)
    db = sqlite3.connect(":memory:")
    db.executescript("create table t(n, a); insert into t values('a',9),('b',9),('c',5);")
    assert db.execute("select dense_rank() over (order by a desc), rank() over (order by a desc) from t order by n").fetchall()[2] == (2, 3)
    assert right("F0-2", "兩位銷售") == ["DENSE_RANK()"]
    assert abs(1.10 * 28 / 31 - 1) < .01 and right("F1-2", "3 月（31 天）") == ["大致持平"]
    db.executescript("""create table c(city); insert into c values('深圳'),('深圳'),('廣州'),(null);
        create table u(id); insert into u values(1),(2),(3),(4); create table o(uid); insert into o values(1),(1),(1),(2),(2),(3);
        create table s(name); insert into s values('深藍'),('水深'),('深%'); create table x(id); insert into x values(1),(null);
        create table m(mon, amount); insert into m values(1,10),(2,20);""")
    one = lambda q: db.execute(q).fetchone()[0]  # noqa: E731
    assert right("F0-2", "city 列") == [str(one("select count(distinct city) from c"))]
    assert right("F0-2", "客戶表有 4 人") == [f"{one('select count(*) from u left join o on u.id = o.uid')} 行"]
    assert one("select count(*) from u where id not in (select id from x)") == 0 and right("F0-2", "判斷：NOT IN") == ["錯誤"]
    want = db.execute("select name from s where name like '深%'").fetchall()
    for cond in next(i for s in d["F0-2"]["choice"]["sets"] for i in s["items"] if i[0].startswith("要找出名稱以"))[2]:
        assert (db.execute(f"select name from s where {cond}").fetchall() == want) == (cond in right("F0-2", "要找出名稱以")), cond
    assert db.execute("select lag(amount) over (order by mon) from m").fetchall() == [(None,), (10,)]
