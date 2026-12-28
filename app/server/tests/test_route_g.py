# 用途：路線 G「AI 協同 UI／UX」測試（M17-11，2026-12-20）：開放可見、練習可做、正式考試＝選擇題＋上機題（④，live_ui）、機會頁可用、
#       24 道上機題的參考答案按題面文字另外重算核對；
#       市場依據只收 UI／UX 和數碼產品設計；對比度按 WCAG 公式計算，計算題按題面重算。
from __future__ import annotations

import random
import re
import statistics

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from pathpilot import attempts, exam_seed, honors, leaderboard, live_data, live_ops, live_soft, live_task, live_ui, main, practice, skill_seed, skills
from pathpilot.db import get_engine
from pathpilot.mcp import tasks as mcp_tasks
from pathpilot.models import Question, QuestionTemplate, User
from pathpilot.route_titles import ROUTE_TITLE_RE

client = TestClient(main.app)
G = skill_seed.SKILLS_G


@pytest.fixture(autouse=True)
def _seed():
    with get_engine().begin() as c:
        skill_seed.seed(c)
        exam_seed.seed(c)
        live_ui.seed(c)
        mcp_tasks.seed(c)       # 協作題上架（冪等）
    skills.clear_cache()


def _item(code: str, start: str) -> tuple[list[str], list[str]]:
    """按題目開頭取（正確選項, 全部選項）。"""
    d = next(x for x in exam_seed.load() if x["skill"] == code)
    it = next(i for s in d["practice"]["sets"] for i in s["items"] if i[0].startswith(start))
    return [it[2][k] for k in it[3]], it[2]


def test_visible_and_practice_ready():
    """樹 4＋5 項全部開放；除作品證據外每項 2 組練習、每組 5 題；勳章牆和排行含 G。"""
    t = client.get("/api/skills/tree", params={"route": "G", "script": "hans"}).json()
    assert [len(x["skills"]) for x in t["tiers"]] == [4, 5, 0, 0] and t["route_name"] == "AI 协同 UI/UX"
    with get_engine().connect() as c:
        for s in G:
            items = practice.list_for_skill(c, s["code"])["items"]
            assert len(items) == (0 if s["code"] == "G1-5" else 2) and all(i["n_items"] == 5 for i in items)
        assert "G" in leaderboard._routes(c) and sum(s["route"] == "G" for s in honors._skills(c)) == 9


def _open(monkeypatch):
    st = attempts.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(attempts, "get_settings", lambda: st)
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())  # 測的就是已上架的正式題


def test_formal_exam_open(monkeypatch):
    """每項 6 卷選擇題＋3 道上機題＋3 道協作題（M19-9）、G1-5 一道作品題都已上架，各過一道才到平台初評；機會頁接口可用。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        for s in G:
            rows = c.execute(select(Question.qtype, Question.status, QuestionTemplate.time_limit_sec)
                             .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
                             .where(Question.skill_code == s["code"], Question.practice_only.is_(False))).all()
            got = sorted((r.qtype, r.status) for r in rows)
            if s["code"] == "G1-5":
                assert got == [("work_brief", "approved")]
                continue
            assert got == [("choice", "approved")] * 6 + [("live_task", "approved")] * 3 + [("mcp_task", "approved")] * 3, s["code"]
            assert {r.time_limit_sec for r in rows if r.qtype == "live_task"} == {7200}
            assert attempts.skill_question_count(c, s["code"], hands_on=True) == 6
            assert {x["kind"]: x["count"] for x in s["verify_combo"]} == {"micro": 1, "work": 1}
    for s in G:
        d = client.get(f"/api/skills/{s['code']}", params={"script": "hans"}).json()
        assert d["test"]["available"] is True and "需自备" in d["verify"]["kit"] and s["needs_desktop"], s["code"]
        assert s["code"] == "G1-5" or "协作题" in d["test"]["notice"]
    assert client.get("/api/opp/ladder", params={"route": "G"}).status_code == 200


def test_choice_before_live(monkeypatch):
    """還沒過選擇題時只抽選擇題。"""
    _open(monkeypatch)
    with get_engine().connect() as c:
        uid = c.execute(User.__table__.insert().values(phone="+8619900003793").returning(User.id)).scalar_one()
        c.execute(update(Question).where(Question.skill_code == "G0-2", Question.qtype == "mcp_task").values(status="rejected"))      # 有協作題時先出協作題；這裡驗沒有的情況，最後回滾
        for i in range(8):
            sp = c.begin_nested()
            a, _ = attempts.start(c, uid, "G0-2", rng=random.Random(i))
            assert a["qtype"] == "choice"
            sp.rollback()
        c.rollback()


def test_choice_longest_option_balanced():
    """正式單選：最長的選項既不總是答案，也不總是可以排除。"""
    hit = n = 0
    for d in exam_seed.load():
        if d["skill"][0] == "G":
            for it in (i for s in d.get("choice", {}).get("sets", []) for i in s["items"] if i[1] == "single"):
                size = [len(o) for o in it[2]]
                n, hit = n + 1, hit + (size[it[3][0]] == max(size) and size.count(max(size)) == 1)
    assert n == 144 and .15 <= hit / n <= .35, (hit, n)


def test_market_basis_only_digital_design_titles(need_jobs):
    """只收 UI／UX、交互和數碼產品設計；前端開發、實物產品設計、網頁美工、文案不收。"""
    rx = re.compile(ROUTE_TITLE_RE["G"].replace(r"\y", r"\b"), re.I)
    for t in ("Senior UX Designer", "UI/UX Designer (m/w/d)", "Product Designer", "UI设计师", "UI/UXデザイナー", "交互设计工程师", "用户体验岗(J13930)",
              "Experience & Interface Designer - A26459", "Senior UI/UX Designer für Softwareprojekte", "Head of Product Design", "IoT Watch 视觉设计师（UI)"):
        assert rx.search(t), t
    for t in ("UI Developer", "React.js UI/UX Developer", "WEBデザイナー", "Graphic Designer", "TOY PRODUCT DESIGNER", "Product Design Engineer II", "Product Manager",
              "UX Copywriter", "工业设计/产品设计师", "Linux Engineer", "CAD Product Designer", "Software Engineer, UI", "Agricultural Equipment Operator"):
        assert not rx.search(t), t
    ms = client.get("/api/skills/G0-3", params={"region": "hk"}).json()["market"]["markets"]
    assert len(ms) == 10 and sum(m["hit"] for m in ms) >= 100 and all(m["hit"] <= m["total"] for m in ms)


def _lum(h: str) -> float:
    """WCAG 相對亮度。"""
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v)
    return .2126 * r + .7152 * g + .0722 * b


def _ratio(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + .05) / (y + .05)


def test_contrast_question():
    """#999999 在白底約 2.85:1；改成 #666666 達標；背景改淺灰更低。"""
    assert round(_ratio("#999999", "#ffffff"), 2) == 2.85 and round(_ratio("#666666", "#ffffff"), 1) == 5.7
    assert _ratio("#999999", "#eeeeee") < 2.85
    assert _item("G0-4", "#999999 的文字")[0] == ["把文字改深，例如 #666666"]


def test_numeric_answers_recomputed():
    """計算題按題面重算。"""
    rank = {"甲": 200 * 3, "乙": 500 * 1, "丙": 150 * 5}
    for code, start, ans in (
            ("G0-1", "下單流程有 5 步", f"約 {.9 ** 5:.0%}"), ("G0-1", "30 名用戶找", "我的訂單"),
            ("G0-2", "頁面寬 375", f"{(375 - 16 * 2 - 11) // 2}"), ("G0-3", "8 個頁面各有", f"{8 * 5 * 3 - (40 + 5)} 分鐘"),
            ("G1-1", "按「影響人數", max(rank, key=rank.get)), ("G1-1", "改版前 8 人", f"{(6 - 4) * 100 // 8} 個百分點"),
            ("G1-2", "手工做一版原型", f"{(6 - 1 - 2) * 4} 小時"), ("G1-4", "設計稿按 1 倍", f"{120 * 3} 像素")):
        ok, opts = _item(code, start)
        assert ok == [ans] and len(set(opts)) == 4, (code, start)


def test_choice_numeric_answers():
    """正式選擇題裡的計算題按題面重算。"""
    d = {x["skill"]: x for x in exam_seed.load()}
    for code, start, ans in (
            ("G0-1", "400 人進入", f"{(300 - 240) / 300:.0%}"), ("G0-2", "手機頁面寬 390", f"{(390 - 40 - 20) // 3}"), ("G0-2", "電腦頁面寬 1440", f"{(1440 - 1200) // 2}"),
            ("G0-3", "按鈕有 3 種類型", f"{3 * 2 * 4}"), ("G0-4", "圖標本身 20×20", f"{(44 - 20) // 2}"), ("G1-4", "截圖是 3 倍圖", f"{138 // 3}"),
            ("G1-1", "五個任務的用時", f"中位數 {statistics.median([20, 25, 30, 35, 190])} 秒"),
            # M17-12c 新卷（s4～s6）
            ("G0-1", "800 人打開", f"{120 / 200:.0%}"), ("G0-1", "菜單測試：20 人", f"{(12 + 5) / 20:.0%}"), ("G0-2", "頁面寬 375，左右邊距各 16，中間平均", f"{(375 - 32 - 3 * 8) / 4}"),
            ("G0-2", "12 欄的網格", f"{12 - 8} 欄"), ("G0-2", "屏幕高 800", f"{(800 - 56 - 84) // 66} 行"), ("G0-3", "輸入框有 5 種", f"{5 * 3 * 2} 個"),
            ("G0-4", "圖標 24×24", f"{24 + 20}×{24 + 20}"), ("G1-1", "改版前平均用時", f"{(80 - 60) / 80:.0%}"), ("G1-2", "手工做一版要 5", f"{(5 - 2) * 3} 小時"),
            ("G1-3", "購物車列出", f"¥{39 * 2 + 58}"), ("G1-4", "同一個圖標", f"{24 * 3}"), ("G1-4", "設計稿寬 375", f"{(375 - 343) // 2}")):
        it = next(i for s in d[code]["choice"]["sets"] for i in s["items"] if i[0].startswith(start))
        assert [it[2][k] for k in it[3]] == [ans], (code, start)
    assert statistics.mean([20, 25, 30, 35, 190]) == 60


# ---------------- 上機題（live_ui）：參考答案按題面文字重算 ----------------

P = [live_ui._no(live_task.attempt_seed(i)) for i in range(1, 300)]


def _st(key):
    """逐份材料給出（題面, 參考答案）。"""
    t = live_ui.UI[key]
    return [(t.statement(p), t.expect(p).removeprefix("参考：")) for p in P]


def _table(s: str, head: str) -> list[list[str]]:
    """題面裡以 head 開頭的逗號表（不含表頭）。"""
    ls = s.split("\n")
    i = next(n for n, x in enumerate(ls) if x.startswith(head + ","))
    out = []
    for x in ls[i + 1:]:
        v = x.split(",")
        if len(v) != len(ls[i].split(",")):
            break
        out.append(v)
    return out


def _f(rx: str, s: str) -> list[float]:
    """按正則取數字。"""
    m = re.search(rx, s)
    assert m, (rx, s)
    return [float(x) for x in m.groups()]


def _near(a, b, tol):
    assert abs(a - b) <= tol + 1e-9, (a, b)


def test_live_render():
    """24 道題：同一作答重算一致、題面簡體、不含參考答案；鍵和其他路線不撞；錄法按錄屏。"""
    from pathpilot.zh import t2s

    others = set(live_task.TASKS) | set(live_soft.SOFT) | set(live_ops.OPS) | set(live_data.DATA)
    assert len(live_ui.UI) == 24 and not set(live_ui.UI) & others
    for key, t in live_ui.UI.items():
        assert len(t.rubric) == 5 and len(t.title) <= 64
        for p, (s, e) in zip(P[:40], _st(key)):
            assert s == t.statement(dict(p)) and "参考：" not in s and len(s) < 1800 and "{" not in s + e and "下方填写" in s, key
            assert e[:60] not in s, key
        for s, e in _st(key)[:80]:
            assert t2s(s) == s and t2s(e) == e, key
        assert all(t2s(x) == x for x in (*t.rubric, t.note_hint, t.title)), key
        assert len({s for s, _ in _st(key)}) > 290, key   # 每次材料不同
        ins = live_task.instance({"id": 5}, live_task.content_for(key))
        assert ins["soft"] and "不用录屏" in "".join(ins["rules"])
    assert all(t2s(x) == x for x in (*live_ui.UI_RULES, live_ui.NOTICE))


def test_live_flow():
    """G0-1：預約規則、卡片分類、漏斗。"""
    for s, e in _st("g01_1"):
        cap, = _f(r"每人最多有 (\d+) 个", s)
        near, = _f(r"不足 (\d+) 小时的时段不能预约", s)
        fee, free = _f(r"付款 (\d+) 元；离开始 (\d+) 小时或以上", s)
        for w in "甲乙丙":
            h, t = _f(w + r"：手上有 (\d+) 个未完成的预约，想约 (\d+) 小时后", s)
            want = "名额用完" if h >= cap else "离开始太近" if t < near else "可以预约"
            assert f"{w}：{want}" in e
        back, = _f(r"在开始前 (\d+) 小时取消", s)
        assert f"丁退 {fee if back >= free else fee / 2:g} 元" in e
    for s, e in _st("g01_2"):
        n, = _f(r"^(\d+) 名用户", s)
        head = re.search(r"内容,(.+)", s)[1].split(",")
        rows = _table(s, "内容")
        assert len(rows) == 7
        for name, *v in rows:
            v = list(map(int, v))
            o = sorted(range(3), key=lambda k: -v[k])
            assert sum(v) == n and v[o[0]] > v[o[1]] > v[o[2]]
            two = v[o[0]] * 10 < n * 6
            assert f"{name}：{head[o[0]]}（{v[o[0]] / n:.0%}）" + (f"，另在{head[o[1]]}放入口" if two else "") in e.split("；")
    for s, e in _st("g01_3"):
        rows = [(a, int(b), int(c), k) for a, b, c, k in _table(s, "步骤")]
        assert all(x[2] == y[1] for x, y in zip(rows, rows[1:]))
        loss = sorted(((b - c) / b, a) for a, b, c, _ in rows)
        assert loss[-1][0] - loss[-2][0] > .02 and f"「{loss[-1][1]}」，{loss[-1][0]:.1%}" in e and f"完成率 {rows[-1][2] / rows[0][1]:.1%}" in e
        x = rows[0][1]
        for _, b, c, k in rows:
            x *= c / b if k == "必须" else 1
        _near(_f(r"估算完成约 (\d+) 人", e)[0], x, 1)
        assert [a for a, _, _, k in rows if k == "必须"] == re.search(r"保留 (.+?)；", e)[1].split("、")


def test_live_layout():
    """G0-2：柵格、第一屏、列表狀態。"""
    for s, e in _st("g02_1"):
        n, = _f(r"有 (\d+) 件商品", s)
        w, m, g = _f(r"手机：屏幕宽 (\d+)，左右边距各 (\d+)，每行 2 张卡片，间距 (\d+)", s)
        dw, box, c, dg = _f(r"电脑：屏幕宽 (\d+)，内容区最宽 (\d+) 并居中，每行 (\d) 张卡片，间距 (\d+)", s)
        a, ra, b, rb, side = _f(r"手机卡片宽 ([\d.]+)，共 (\d+) 行；电脑卡片宽 ([\d.]+)，共 (\d+) 行；电脑两侧各留 ([\d.]+)。", e)
        _near(2 * a + g + 2 * m, w, .11)
        _near(c * b + (c - 1) * dg, box, .21)
        _near(2 * side + box, dw, .01)
        assert 2 * (ra - 1) < n <= 2 * ra and c * (rb - 1) < n <= c * rb
    for s, e in _st("g02_2"):
        h, top, bot, gap = _f(r"屏幕高 (\d+)，顶部栏占 (\d+)，底部导航占 (\d+)，两块内容之间的间距是 (\d+)", s)
        rows = sorted(_table(s, "内容"), key=lambda r: -int(r[2]))
        assert len({r[2] for r in rows}) == 7
        k = max(i for i in range(8) if sum(int(r[1]) for r in rows[:i]) + gap * max(0, i - 1) <= h - top - bot)
        left = h - top - bot - sum(int(r[1]) for r in rows[:k]) - gap * (k - 1)
        assert 1 <= k < 7 and e == f"可用高度 {h - top - bot:g}；从多到少是 {'、'.join(r[0] for r in rows)}；第一屏放得下 {'、'.join(r[0] for r in rows[:k])}，剩 {left:g}"
    for s, e in _st("g02_3"):
        w, m, pic, gap, size = _f(r"屏幕宽 (\d+)，左右边距各 (\d+)，图片宽 (\d+)，图片和文字间距 (\d+)，商品名字号 (\d+)", s)
        room = w - 2 * m - pic - gap
        ln = []
        for i in (1, 2, 3):
            x, k = len(re.search(rf"^{i}\. (.+)$", s, re.M)[1]), 0
            while x > 0:
                x, k = x - room // size, k + 1
            ln.append(k)
        cut = [str(i) for i, x in enumerate(ln, 1) if x > 2]
        assert cut and e == f"文字区宽 {room:g}，每行 {room // size:g} 个字；三个名称各需 {'、'.join(map(str, ln))} 行；会被截断的是第 {'、'.join(cut)} 个"


def test_live_components():
    """G0-3：顏色變量、按鈕變體、改組件的影響。"""
    for s, e in _st("g03_1"):
        use: dict = {}
        for u, c, n in _table(s, "用途"):
            use.setdefault(u, []).append((int(n), c))
        assert len(use) == 5 and all(len({c for _, c in v}) == 3 for v in use.values())
        assert all(f"{u} {max(v)[1]}" in e for u, v in use.items()) and max(use["主要按钮"])[1] == max(use["链接文字"])[1]
        total = sum(n for v in use.values() for n, _ in v)
        assert f"共 {total} 处，要改 {total - sum(max(v)[0] for v in use.values())} 处" in e
    for s, e in _st("g03_2"):
        types, states = (re.search(rf"^{x}：(.+)$", s, re.M)[1].split("、") for x in ("类型", "状态"))
        every = [(t, z, st) for t in types for z in "大中小" for st in states if (t, z) != ("文字", "大")]
        assert f"变体 {len(every)} 个" in e
        icon, gap = _f(r"图标宽 (\d+)，图标和文字间距 (\d+)", s)
        got = re.findall(r"^\d\. 「(.+)」，(.)号(，前面带图标)?$", s, re.M)
        assert len(got) == 3 and sum(bool(i) for *_, i in got) == 1
        for t, z, ic in got:
            f, q = _f(z + r"号：高 \d+，字号 (\d+)，左右内边距各 (\d+)", s)
            assert f"「{t}」宽 {len(t) * f + q * 2 + (icon + gap if ic else 0):g}" in e.split("；")
    for s, e in _st("g03_3"):
        a, b = _f(r"从 (\d+) 改成 (\d+)", s)
        over, off, auto = [], [], 0
        for pg, n, g, box, st in _table(s, "页面"):
            old, need = (int(n) * h + (int(n) - 1) * int(g) for h in (a, b))
            assert old <= int(box)   # 改之前都放得下
            if need > int(box):
                over.append(f"{pg}（需要 {need:g}，差 {need - int(box):g}）")
            off += [pg] if st == "已脱离组件" else []
            auto += int(n) if st == "使用组件" else 0
        assert over and len(off) == 2 and e == f"放不下的是 {'、'.join(over)}；要手动改的是 {'、'.join(off)}；自动更新 {auto} 个按钮"


def test_live_accessibility():
    """G0-4：對比度、可點範圍、鍵盤次序。"""
    need = {"标题 28px": 3, "表示状态的图标": 3}
    for s, e in _st("g04_1"):
        bad = 0
        for name, fg, bg in _table(s, "内容"):
            x, n = _ratio(fg, bg), need.get(name, 4.5)
            bad += x < n
            assert abs(x - n) > .14 and f"{name} {x:.2f}:1，{'达标' if x >= n else '不达标'}" in e
        assert 2 <= bad <= 3
    some = set()
    for s, e in _st("g04_2"):
        w, m, size = _f(r"屏幕宽 (\d+)，左右边距各 (\d+)，图标大小都是 (\d+)×", s)
        rows = sorted(_table(s, "图标"), key=lambda r: -int(r[1]))
        wide = lambda k: 44 * k + 8 * (k - 1)  # noqa: E731
        room, n = w - 2 * m, len(rows)
        assert e.startswith(f"可用宽度 {room:g}，需要 {wide(n)}；图标四周各加 {(44 - size) / 2:g}；")
        some.add(wide(n) <= room)
        if wide(n) <= room:
            assert "不需要" in e
        else:
            k = max(i for i in range(1, n) if wide(i) <= room)
            assert f"最多 {k} 个位置，留下 {'、'.join(r[0] for r in rows[:k - 1])}，加上「更多」；收进去的是 {'、'.join(r[0] for r in rows[k - 1:])}" in e
    assert some == {True, False}
    for s, e in _st("g04_3"):
        rows = sorted(_table(s, "元素"), key=lambda r: (int(r[2]), int(r[1])))
        assert f"次序：{'→'.join(r[0] for r in rows)}；" in e and [r[4] for r in rows] != [str(i) for i in range(1, len(rows) + 1)]
        assert re.findall(r"([^、：]+?)（例如", e) == [r[0] for r in rows if r[3] == "无"]


def test_live_usability():
    """G1-1：問題排先後、測試記錄。走查題沒有固定答案，只核對四項檢查都有說明。"""
    for s, e in _st("g11_1"):
        days, = _f(r"本周只有 (\d+) 天", s)
        rows = [(a, int(n), int(v), float(d)) for a, n, v, d in _table(s, "问题")]
        top = sorted((r for r in rows if r[2] == 4), key=lambda r: -r[1])
        rest = sorted((r for r in rows if r[2] < 4), key=lambda r: -r[1] * r[2])
        order = top + rest
        assert len(rows) == 6 and top and re.findall(r"\d）(.+?)（(?:严重程度 4|\d+ 分)）", e) == [r[0] for r in order]
        assert len({r[1] * r[2] for r in rest}) == len(rest) and len({r[1] for r in top}) == len(top)
        k = max(i for i in range(7) if sum(r[3] for r in order[:i]) <= days)
        assert f"本周修前 {k} 个，共 {sum(r[3] for r in order[:k]):g} 天" in e and k >= 1
    for s, e in _st("g11_2"):
        rows = _table(s, "用户")
        for t in {r[1] for r in rows}:
            mine = [r for r in rows if r[1] == t]
            ok = [int(r[3]) for r in mine if r[2] == "自己完成"]
            h, g = (sum(r[2] == x for r in mine) for x in ("提示后完成", "放弃"))
            assert f"「{t}」{len(mine)} 人中 {len(ok)} 人自己完成，用时中位数 {statistics.median(ok):g} 秒，提示后完成 {h} 人，放弃 {g} 人" in e
    for s, e in _st("g11_3"):
        cs = re.findall(r"^\d\. (.+)$", s, re.M)
        assert len(cs) == 4 and all(c + "：" in e for c in cs) and "不要登录" in s


def test_live_prototype():
    """G1-2：分帳、驗證碼、滿減。"""
    for s, e in _st("g12_1"):
        rate, = _f(r"餐费的 (\d+)%", s)
        cap, = _f(r"2 到 (\d+) 的整数", s)
        rows = _table(s, "测试")
        assert len(rows) == 3 and int(rows[2][2]) > cap
        for (_, fee, n), (t, each, left) in zip(rows, re.findall(r"总额 ([\d.]+) 元，每人 ([\d.]+) 元，剩 (\d+) 分", e)):
            assert 2 <= int(n) <= cap
            _near(float(t), float(fee) * (1 + rate / 100), .0051)
            _near(round(float(each) * 100) * int(n) + int(left), round(float(t) * 100), 0)
            assert int(left) < int(n)
    for s, e in _st("g12_2"):
        gap, = _f(r"要等 (\d+) 秒", s)
        cap, lock = _f(r"输错 (\d+) 次就锁定 (\d+) 分钟", s)
        sent, bad, until, got = 0, 0, 0, re.split(r"；(?=\d+）)", e)
        rows = _table(s, "次序")
        assert len(rows) == len(got) and [int(r[1]) for r in rows] == sorted({int(r[1]) for r in rows})
        seen = []
        for (_, t, act), g in zip(rows, got):
            t = int(t)
            if t < until:
                want = "仍在锁定"
            elif act == "点重新发送":
                want = "发送成功" if t - sent >= gap else f"还要等 {gap - t + sent:g} 秒"
                sent = t if t - sent >= gap else sent
            elif act == "输错":
                bad += 1
                want = f"锁定 {lock:g} 分钟" if bad == cap else f"还可以试 {cap - bad:g} 次"
                if bad == cap:
                    until, bad = t + lock * 60, 0
            else:
                want = "登录成功"
            assert want in g, (want, g)
            seen.append(want[:4])
        assert "仍在锁定" in seen and seen[-1] == "登录成功" and "发送成功" in seen
    for s, e in _st("g12_3"):
        a, off = _f(r"满 (\d+) 元减 (\d+) 元", s)
        free, fr = _f(r"不足 (\d+) 元，加运费 (\d+) 元", s)
        a0, b = _f(r"由 (\d+) 元改为 (\d+) 元", s)
        carts = list(map(int, re.findall(r"\d+", re.search(r"测试用的商品金额：(.+)", s)[1])))

        def pay(x, t):
            x -= off if x >= t else 0
            return x + (fr if x < free else 0)
        one, two = [pay(x, a) for x in carts], [pay(x, b) for x in carts]
        assert a == a0 and sum(x != y for x, y in zip(one, two)) == 1
        assert f"改前应付 {'、'.join(f'{x:g}' for x in one)} 元，改后应付 {'、'.join(f'{x:g}' for x in two)} 元" in e


def test_live_ai_check():
    """G1-3：對照需求、統一按鈕、AI 自查結論。"""
    for s, e in _st("g13_1"):
        feat, spec, ai, txt = (re.search(rx, s)[1].split(sep) for rx, sep in (
            (r"需求里的功能：(.+)。", "、"), (r"需求里的规则：(.+)。", "；"), (r"AI 页面上的功能：(.+)。", "、"), (r"AI 页面上的文字：(.+)。", "；")))
        more, miss = set(ai) - set(feat), set(feat) - set(ai)
        shape = lambda x: re.sub(r"\d+", "#", x)  # noqa: E731
        wrong = [x for x in txt if x not in spec and shape(x) in map(shape, spec)]
        claim = [x for x in txt if shape(x) not in map(shape, spec)]
        assert len(more) == 2 and 1 <= len(miss) <= 2 and len(wrong) == len(claim) == 1
        a, b = re.match(r"多出 (.+?)；漏掉 (.+?)；", e).groups()
        right = next(x for x in spec if shape(x) == shape(wrong[0]))
        assert set(a.split("、")) == more and set(b.split("、")) == miss and f"「{wrong[0]}」，应为「{right}」；没有来源的是「{claim[0]}」" in e
    for s, e in _st("g13_2"):
        rule = dict(zip(("圆角", "高度", "字号"), _f(r"圆角 (\d+)，高度 (\d+)，字号 (\d+)；", s)))
        rows, bad = _table(s, "页面"), []
        for pg, t, _, *v in rows:
            bad += [f"{pg}「{t}」{f} {x}，应为 {rule[f]:g}" for f, x in zip(rule, v) if float(x) != rule[f]]
        main_ = [r[0] for r in rows if r[2] == "主要"]
        two = {x for x in main_ if main_.count(x) == 2}
        assert len(rows) == 8 and len(bad) == 4 and len(two) == 1 and len(main_) == 4 and all(int(r[3]) >= 0 for r in rows)
        assert sorted(e.split("；")[:-1]) == sorted(bad) and e.endswith(f"{two.pop()}有两个主要按钮")
    for s, e in _st("g13_3"):
        fg = re.search(r"正文颜色 (#\w+)", s)[1]
        w, h = _f(r"按钮宽 (\d+)、高 (\d+)", s)
        total = sum(map(int, re.findall(r"\d+", re.search(r"四件商品的价格：(.+) 元", s)[1])))
        n, = _f(r"实际有 (\d+) 条", s)
        room, size, chars = _f(r"文字区宽 (\d+)，字号 (\d+)，文字有 (\d+) 个", s)
        x = _ratio(fg, "#FFFFFF")
        ok = [x >= 4.5, min(w, h) >= 44, total == _f(r"合计 (\d+) 元，", s)[0], n == _f(r"共 (\d+) 条」", s)[0], size * chars <= room]
        assert re.findall(r"\d）(.)，", e) == ["对" if v else "错" for v in ok] and 2 <= ok.count(False) <= 3 and abs(x - 4.5) > .19
        assert f"对比度是 {x:.2f}:1" in e and f"合计是 {total} 元" in e and f"文字宽 {size * chars:g}，区域宽 {room:g}" in e


def test_live_handoff():
    """G1-4：規格換算、驗收、顯示規則。"""
    for s, e in _st("g14_1"):
        card, *els = [(r[0], *map(int, r[1:])) for r in _table(s, "元素")]
        _, cx, cy, cw, ch = card
        pad = els[0][1] - cx
        assert len(els) == 4 and all(x - cx == pad and cx + cw - x - w == pad for _, x, _, w, _ in els)
        assert els[0][2] - cy == pad and cy + ch - els[-1][2] - els[-1][4] == pad
        gaps = [b[2] - a[2] - a[4] for a, b in zip(els, els[1:])]
        w, h = els[0][3:]
        assert e == f"内边距四边都是 {pad}；间距依次 {'、'.join(map(str, gaps))}；卡片高 {ch}；图片 2 倍 {2 * w}×{2 * h}，3 倍 {3 * w}×{3 * h}"
    for s, e in _st("g14_2"):
        k, = _f(r"是 (\d) 倍图", s)
        bad = [f"{n}：实际 {int(px) / k:g}，应为 {v}" for n, v, px in _table(s, "项目") if abs(int(px) / k - int(v)) > 1]
        assert len(bad) == 3 and e == f"不合格的是 {'；'.join(bad)}；其余合格"
    for s, e in _st("g14_3"):
        cap, = _f(r"超过 (\d+) 显示", s)
        lim, = _f(r"最多 (\d+) 个字", s)
        row = lambda h: re.search(rf"^{h}：(\d.*)$", s, re.M)[1].split("、")  # noqa: E731
        o1 = ["不显示" if n == "0" else n if int(n) <= cap else f"{cap:g}+" for n in row("未读数")]
        o2 = []
        for m in map(int, row("距离现在的分钟数")):
            h, d = divmod(m, 60)[0], divmod(m, 1440)[0]
            o2.append(f"{d} 天前" if d else f"{h} 小时前" if h else f"{m} 分钟前" if m else "刚刚")
        o3 = [x if len(x) < 5 else f"{x[:-4]}.{x[-4]} 万" for x in row("阅读数")]
        t = re.findall(r"^标题：(.+)$", s, re.M)[-1]
        assert len(t) > lim and e.startswith(f"未读数：{'、'.join(o1)}；时间：{'、'.join(o2)}；阅读数：{'、'.join(o3)}；标题：{t[:int(lim) - 1]}…。")
