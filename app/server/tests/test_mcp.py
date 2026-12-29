# 用途：M19 MCP 協作題測試（2026-12-20）：出題自洽、OAuth（PKCE、一次性、輪換、斷開、回調地址）、MCP 協議、三段流程判分、越權。
from __future__ import annotations

import base64
import hashlib
import json
import math
import random
import re
import sqlite3
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select, update

from pathpilot import attempts as att
from pathpilot import auth
from pathpilot.db import get_engine
from pathpilot.main import app
from pathpilot.mcp import bank_d, bank_d2, bank_d3, bank_d4, bank_e, bank_e2, bank_e3, bank_e4, bank_e5, bank_e6, bank_f, bank_f2, bank_f3, bank_f4, code_box, oauth, practice, tasks
from pathpilot.mcp.bank import TASKS
from pathpilot.models import AuthSession, McpPractice, Question, QuestionTemplate, TestAttempt, User

PHONES = ("+8619900009191", "+8619900009192")
CB = "http://127.0.0.1:5555/cb"
VER = "v" * 50
CH = base64.urlsafe_b64encode(hashlib.sha256(VER.encode()).digest()).decode().rstrip("=")


def right(key: str, truth: dict) -> dict:
    """正確成果。"""
    r = truth["result"]
    return {"rows": [{"id": i, **x} for i, x in r["rows"].items()]} if key == "inbox" else r


PLAIN = [k for k in TASKS if "uploads" not in TASKS[k]]     # 收文件的題（M19-9 起）要真的傳圖，在各路線的測試裡單獨測


@pytest.mark.parametrize("key", PLAIN)
def test_bank(key):
    for s in range(60):
        pub, truth = TASKS[key]["build"](random.Random(s))
        ans = {"asked": truth["must"], "subs": [{"result": right(key, truth)}], "final": {"review": truth["review"], "decision": truth["decide"]}}
        assert tasks.grade(key, pub, truth, ans)["score"] == 100
        assert not tasks.grade(key, pub, truth, {**ans, "final": {**ans["final"], "decision": "x"}})["passed"]
        assert not tasks.grade(key, pub, truth, {**ans, "final": {**ans["final"], "review": {k: True for k in truth["review"]}}})["passed"]
        assert set(truth["replies"]) == {x["id"] for x in pub["ask"]} and 0 < sum(truth["review"].values()) < 5


def test_clean_rules():
    """F0-1：三個口徑換任何一個，結果都不同；要訂的只有一種，缺超過 3 份。"""
    for s in range(400):
        pub, t = bank_f.clean(random.Random(s))
        csv = [x.split(",") for x in pub["files"]["接龙登记.csv"].split("\n")[1:]]
        seen = {r[0]: r for r in csv}
        assert 30 <= len(csv) <= 40 and len(csv) - len(seen) in (2, 3)
        # 只看材料和答覆另外重算一遍
        a, std = t["replies"], {b: g for g, b in bank_f.GOODS.items()}
        box, got = int("".join(c for c in a["box"] if c.isdigit())), {}
        for no in sorted(seen, key=int):
            _, _, tail, good, n, memo = seen[no]
            if "取消" in memo or (not n and "先不算" in a["blank"]):
                continue
            num = n.strip("x份箱")
            q = 1 if not n else ("一两三四五".index(num) + 1 if num in "一两三四五" else int(num)) * (box if "箱" in n else 1)
            k = (tail, std.get(good, good))
            got[k] = q + (got.get(k, 0) if "加起来" in a["dup"] else 0)
        qty = {g: sum(v for (_, x), v in got.items() if x == g) for g in bank_f.GOODS}
        assert t["result"] == {"qty": qty, "people": len({x for x, _ in got})}
        stock = {x.split(",")[0]: int(x.split(",")[1]) for x in pub["files"]["库存.csv"].split("\n")[1:]}
        assert [g for g in qty if qty[g] - stock[g] > bank_f.NEAR] == [t["decide"]] and sum(qty[g] > stock[g] for g in qty) == 2


def test_cities_sql():
    """F0-2：常見錯法和寫死數字都過不了，並說得出原因；換一種寫法照樣過；危險語句和壞查詢在交來時就擋下。"""
    for s in range(4):
        pub, t = bank_f.cities(random.Random(s))
        assert "seed" not in tasks.public("cities", pub, t, {"asked": t["must"], "subs": [{}]})
        sqlite3.connect(":memory:").executescript(pub["files"]["表结构.sql"])
        for q, why in bank_f._wrongs(t["rule"]):
            assert bank_f.cities_bad(pub, {"sql": q}) == ""
            got = bank_f.cities_checks(t, {"sql": q})
            assert not any(c["ok"] for c in got) and got[0]["msg"] == why
        rows = bank_f.cities_run(pub, t["result"])["rows"]
        assert len(rows) >= 5 and t["decide"] in {r[0] for r in rows}
        fixed = " UNION ALL ".join(f"SELECT '{a}', {b}, {c}, {d}" for a, b, c, d in rows)
        assert [c["ok"] for c in bank_f.cities_checks(t, {"sql": fixed})] == [True, False]
        assert all(c["ok"] for c in bank_f.cities_checks(t, {"sql": f"WITH x AS ({t['result']['sql']}) SELECT * FROM x ORDER BY 4 DESC;"}))
    for q in ("", "x" * 5000, "DROP TABLE orders", "SELECT 1", "SELECT * FROM nope", "PRAGMA table_info(orders)", "SELECT 1,2,3,4; SELECT 1", "SELECT name,1,2,3 FROM sqlite_master", None, 3, ["a"]):
        assert bank_f.cities_bad(pub, {"sql": q}), q


def test_rate_rules():
    """F0-3：只看材料和答覆重算一致；三個口徑換任何一個報名率都不同；算法不一樣時不能比漲跌。"""
    seen = set()
    for s in range(400):
        pub, t = bank_f2.rate(random.Random(s))
        a, rows = t["replies"], [x.split(",") for x in pub["files"]["来访记录.csv"].split("\n")[1:]]
        rows = [r for r in rows if r[0][:7] == "2026-11" and not (r[1].startswith("员工") and "不算" in a["staff"])]
        good = ["成功"] if "不算" in a["undo"] else ["成功", "取消"]
        for w in (*bank_f2.WAYS, "全部"):
            x = [r for r in rows if w == "全部" or r[2] == w]
            y = [r for r in x if r[3] in good]
            n = (len(x), len(y)) if "来一次算一次" in a["by"] else (len({r[1] for r in x}), len({r[1] for r in y}))
            assert (t["result"]["come"][w], t["result"]["won"][w]) == n
        now = t["result"]["rate"]
        assert now == round(100 * n[1] / n[0], 1)
        md = pub["files"]["10月报表.md"]
        last = float(md.split("报名率：")[1].split("%")[0])
        same = all(bank_f2.SAY[k][v] in md for k, v in t["rule"].items())
        assert t["decide"] == ("diff" if not same else "up" if now > last else "down") and abs(now - last) >= 2.9 and 0 < last < 100
        seen.add(t["decide"])
    assert seen == {"up", "down", "diff"}


def test_board_rules():
    """F0-4：只看材料和答覆重算一致；標題只有一句符合客戶想看的事；圖畫錯、口徑錯都說得出原因。"""
    for s in range(400):
        pub, t = bank_f2.board(random.Random(s))
        a, rows = t["replies"], [x.split(",") for x in pub["files"]["每周流水.csv"].split("\n")[1:]]
        rows = [(w, k, int(n), int(m) - (abs(int(b)) if a["back"].startswith("要扣") else 0)) for w, k, n, m, b in rows if k != "合计" and not (w == "第5周" and "先不算" in a["part"])]
        i = 0 if "每周" in a["goal"] else 1
        pts = {k: sum(r[3] for r in rows if r[i] == k) for k in {r[i] for r in rows}}
        assert t["result"]["points"] == pts and abs(t["result"]["avg"] - sum(r[3] for r in rows) / sum(r[2] for r in rows)) <= .0501
        assert t["result"]["chart"] == ("柱状图" if i else "折线图")
        ids = [o["id"] for o in pub["decide"]["opts"]]
        g, best = t["decide"].split(":")
        assert len(ids) == len(set(ids)) and t["decide"] in ids and best == max(pts, key=pts.get) and g == ("shop" if i else "week")
        assert any(x.startswith(g) and x != t["decide"] for x in ids)
        for k, v in (("goal", ("week", "shop")), ("back", ("cut", "keep")), ("part", ("in", "out"))):       # 換任何一個口徑，圖上的數都不對
            raw = [(w, k2, int(n), int(m), abs(int(b))) for w, k2, n, m, b in (x.split(",") for x in pub["files"]["每周流水.csv"].split("\n")[1:]) if k2 != "合计"]
            p, avg = bank_f2._draw(raw, {**t["rule"], k: v[t["rule"][k] == v[0]]})
            got = bank_f2.board_checks(t, {"chart": t["result"]["chart"], "points": p, "avg": avg})
            assert not got[1]["ok"] and got[1]["msg"]
    assert "names" not in tasks.public("board", pub, t, {"asked": t["must"], "subs": [{}]})
    ok = t["result"]
    for r in ({**ok, "chart": "图"}, {**ok, "points": {}}, {**ok, "points": {"第1周": 1, "某店": 2}}, {**ok, "points": [1, 2]}, {**ok, "avg": "3"}, {**ok, "points": dict.fromkeys(ok["points"], "1")}):
        assert bank_f2.board_bad(pub, r), r


def test_queue_rules():
    """F0-5：只看材料和答覆重算一致；換任何一個口徑「一般等多久」都不同；試得不公平時不下結論。"""
    seen = set()
    for s in range(400):
        pub, t = bank_f3.queue(random.Random(s))
        a = t["replies"]
        rows = {x.split(",")[0]: x.split(",")[1:] for x in pub["files"]["等位记录.csv"].split("\n")[1:]}      # 同號只算一次
        got = {"n": {}, "typical": {}, "long": {}}
        for w in bank_f3.TWO:
            v = []
            for when, how, long, end in rows.values():
                h, _, m = long.rpartition("小时")
                if how == w and not (end == "走了" and a["gone"].startswith("不算")) and not (when == "午市" and a["time"].startswith("只看晚市")):
                    v.append(int(h or 0) * 60 + int(m.rstrip("分")))
            v.sort()
            got["n"][w], got["long"][w] = len(v), sum(x > 30 for x in v)
            got["typical"][w] = sum(v) / len(v) if a["mid"].startswith("算平均") else (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2
        assert all(c["ok"] for c in bank_f3.queue_checks(t, got)), s
        gap = got["typical"]["旧办法"] - got["typical"]["新办法"]
        fair = "抽一次签" in pub["files"]["怎么试的.md"]
        assert t["decide"] == ("redo" if not fair else "swap" if gap > 3 else "stay") and not 2.1 < gap < 3.9
        table = [(x, r[0], r[1], int((r[2].rpartition("小时")[0] or 0)) * 60 + int(r[2].rpartition("小时")[2].rstrip("分")), r[3]) for x, r in rows.items()]
        for k in bank_f3.FLIP:
            assert not bank_f3.queue_checks(t, bank_f3._wait(table, bank_f3._other(t["rule"], k, bank_f3.FLIP)))[1]["ok"], (s, k)
        seen.add(t["decide"])
    assert seen == {"swap", "stay", "redo"}
    ok = t["result"]
    for r in ({**ok, "n": 3}, {**ok, "long": {"旧办法": 1}}, {**ok, "typical": {"旧办法": "3", "新办法": 2}}):
        assert bank_f3.queue_bad(pub, r), r


def test_drop_rules():
    """F1-2：只看材料和答覆重算一致；不加補錄、換任何一個口徑都不對；只有一件事的店、東西、時間都對得上。"""
    for s in range(400):
        pub, t = bank_f3.drop(random.Random(s))
        a = t["replies"]
        sheet = lambda n: [x.split(",") for x in pub["files"][n].split("\n")[1:]]  # noqa: B023, E731
        base = "2026-10" if "10 月" in a["base"] else "2025-11"
        d = {}
        for m, shop, kind, typ, amt, fee in sheet("流水.csv") + sheet("补录.csv"):
            if m not in ("2026-11", base) or (typ == "公司团购" and a["bulk"].startswith("不算")):
                continue
            x = int(amt) - (int(fee) if a["fee"].startswith("要扣") else 0)
            d[shop, kind] = d.get((shop, kind), 0) + (x if m == "2026-11" else -x)
        low = min(d, key=d.get)
        got = {"shop": {x: sum(v for k, v in d.items() if k[0] == x) for x, _ in d}, "kind": {x: sum(v for k, v in d.items() if k[1] == x) for _, x in d}, "worst": {"店": low[0], "品类": low[1]}}
        assert got == t["result"] and sum(d.values()) < 0 and sorted(d.values())[1] - d[low] >= 400
        start = "11月1日起" if base == "2026-10" else "今年6月起"
        fit = [o["id"] for o in pub["decide"]["opts"] if o["name"].startswith(start) and low[0] in o["name"] and low[1] in o["name"]]
        assert fit == [t["decide"]] and len({o["name"] for o in pub["decide"]["opts"]}) == 4
        num = lambda n: [(*r[:4], int(r[4]), int(r[5])) for r in sheet(n)]  # noqa: B023, E731
        rows = num("流水.csv")
        assert all(r[4] > r[5] >= 0 for r in rows)
        bad = bank_f3.drop_checks(t, bank_f3._group(bank_f3._delta(rows, t["rule"])))
        assert not any(c["ok"] for c in bad)
        for k in bank_f3.FLIP2:
            assert not all(c["ok"] for c in bank_f3.drop_checks(t, bank_f3._group(bank_f3._delta(rows + num("补录.csv"), bank_f3._other(t["rule"], k, bank_f3.FLIP2))))), (s, k)
    ok = t["result"]
    for r in ({**ok, "shop": {}}, {**ok, "kind": {**ok["kind"], "面包": "1"}}, {**ok, "worst": "面包"}, {**ok, "worst": {"店": "面包", "品类": "面包"}}, {**ok, "worst": {"店": [], "品类": "面包"}}):
        assert bank_f3.drop_bad(pub, r), r


def test_machine_rules():
    """F1-3：只看材料和答覆重算一致；漏掉沒開機的天、換任何一個口徑都不對；按老闆的規矩只有一個答案。"""
    seen = set()
    for s in range(400):
        pub, t = bank_f4.machine(random.Random(s))
        a, f = t["replies"], pub["files"]
        num = lambda x: int(re.search(r"\d+", x)[0])  # noqa: E731
        days, wage = num(a["days"]), num(a["wage"])
        off = num(f["说明.md"].split("旧冰柜能抵")[1]) if a["old"].startswith("抵") else 0
        log = [x.split(",") for x in f["试用记录.csv"].split("\n")[1:]]
        assert len({(r[0], r[1]) for r in log}) == len(log)
        got, tried, left = {"save": {}, "net": {}, "months": {}}, {}, {}
        for m, price, fee in (x.split(",") for x in f["报价.csv"].split("\n")[1:]):
            v = [int(r[2]) for r in log if r[1] == m and "没开" not in r[3]]
            tried[m] = len(v)
            got["save"][m] = sum(v) / len(v)
            got["net"][m] = got["save"][m] * days * wage / 60 - int(fee)
            got["months"][m] = math.ceil((int(price) - off) / got["net"][m])
            assert min(v) > 0 and f"{m}：每天能省 {t['result']['save'][m]} 分钟" not in f["厂家介绍.md"]
            if tried[m] >= bank_f4.TRY and got["months"][m] <= bank_f4.LIMIT:
                left[m] = got["months"][m]
        assert got == t["result"] and all(c["ok"] for c in bank_f4.machine_checks(t, got)), s
        assert len(set(left.values())) == len(left) and t["decide"] == (min(left, key=left.get) if left else "none")
        seen.add("none" if not left else "fast" if left[t["decide"]] == min(got["months"].values()) else "next")
        items = {m: {"avg": got["save"][m], "fee": int(fee), "price": int(price), "old": num(f["说明.md"].split("旧冰柜能抵")[1])} for m, price, fee in (x.split(",") for x in f["报价.csv"].split("\n")[1:])}
        flips = [{"old": x} for x in ("use", "keep")] + [{"days": x} for x in bank_f4.DAYS] + [{"wage": x} for x in bank_f4.WAGE]
        for k in flips:
            if k.items() <= t["rule"].items():
                continue
            assert not all(c["ok"] for c in bank_f4.machine_checks(t, bank_f4._payback(items, {**t["rule"], **k}))), (s, k)
    assert seen == {"none", "fast", "next"}
    ok = t["result"]
    for r in ({}, {**ok, "net": {}}, {**ok, "months": {**ok["months"], "洗杯机": "3"}}, {**ok, "save": [1, 2, 3]}):
        assert bank_f4.machine_bad(pub, r), r


def test_flow_rules():
    """F1-4：參考步驟每次都符合說明；少一步、次序錯、口徑錯都過不了；換個合理次序照樣過；壞格式交來時擋下。"""
    seen = set()
    for s in range(400):
        pub, t = bank_f4.flow(random.Random(s))
        assert "runs" not in tasks.public("flow", pub, t, {"asked": t["must"], "subs": [{}]})
        ref, rule = t["result"]["steps"], t["rule"]
        ok = lambda steps: all(c["ok"] for c in bank_f4.flow_checks(t, {"steps": steps}))  # noqa: B023, E731
        assert ok(ref) and bank_f4.flow_bad(pub, {"steps": ref}) == ""
        for runs in t["runs"]:              # 不用模擬器，直接按說明算總表
            table, n, total = {}, 0, 0
            for r, x in zip(runs, bank_f4._play(ref, runs)):
                junk = any(not isinstance(y[3], int) for y in r["rows"])
                gone = len({y[2] for y in r["rows"]}) < 3
                stop = r["rows"][0][0] != r["day"] or r["col"] != "金额" or (junk and rule["bad"] == "停下") or (gone and rule["miss"] == "停下")
                assert x["stop"] == stop and x["sent"] == (not stop)
                if not stop:
                    d = {}
                    for _, no, _, v in r["rows"]:
                        if isinstance(v, int) and (rule["dup"] == "后一行" or no not in d):
                            d[no] = v
                    table[r["day"]] = d
                    assert ("挑出 1 行" in x["say"]) == junk and ("写明缺" in x["say"]) == gone
                n, total = sum(map(len, table.values())), sum(sum(d.values()) for d in table.values())
                assert (x["n"], x["sum"]) == (n, total), s
        for i, step in enumerate(ref):
            assert not ok(ref[:i] + ref[i + 1:]), (s, step)
        for k in bank_f4.FLIP4:
            assert not ok(bank_f4._flow({**rule, k: next(x for x in bank_f4.FLIP4[k] if x != rule[k])})), (s, k)
        assert not ok([x.replace("先删当天", "接着加") for x in ref]) and not ok([ref[5], *ref[:5], ref[6]]) and not ok([ref[6], *ref[:6]])
        assert ok([ref[1], ref[0], ref[2], ref[4], ref[3], *ref[5:]]) and ok([f"「{x.replace('：', ': ')}」" for x in ref])
        rows = [x.split(",") for x in pub["files"]["试跑对账.csv"].split("\n")[1:]]
        assert t["decide"] == ("diff" if any(a != b for _, a, b in rows) else "go" if len(rows) >= 5 else "more")
        seen.add(t["decide"])
        assert [len(bank_f4.flow_run(pub, t["result"])["rows"]), len(pub["runs"])] == [6, 6]
    assert seen == {"go", "diff", "more"}
    for v in (None, "检查日期", [], [1], ["不存在"], ["发报表"] * 99):
        assert bank_f4.flow_bad(pub, {"steps": v}), v


def test_till_rules():
    """D0-2：只看材料和答覆重算一致；換任何一個口徑都算不對；三種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_d.till(random.Random(s))
        a, md = t["replies"], pub["files"]["说明.md"]
        full, cut = map(int, re.search(r"满 (\d+) 元，减 (\d+) 元", md).groups())
        rate = int(re.search(r"乘以 0\.(\d+)", md)[1])
        price = {k: int(v) for k, v in re.findall(r'"(\S+)": (\d+)', pub["files"]["收银.py"])}
        for cases in t["cases"]:
            edge = 0
            for items, vip in cases:
                good = [(g, int(q)) for g, q in items if re.fullmatch(r"[1-9]\d*", q)]
                total = sum(price[g] * q for g, q in good)
                edge += total == full
                if len(good) < len(items) and a["bad"].startswith("整张"):
                    want = "数量不对"
                else:
                    off = cut if total >= full else 0
                    m = total if not vip else 0
                    cents = (m - off) * 100 if not vip else (total - off) * rate if a["order"].startswith("先减钱") else total * rate - off * 100
                    want = math.floor(cents / 100) if "整块" in a["cent"] else round(cents / 100, 1)
                got = bank_d._due(t["p"], t["rule"], items, vip)[1]
                assert got == want or abs(got - want) < 1e-9, (s, items, vip)
            assert edge
            for k in bank_d.FLIP:
                other = {**t["rule"], k: next(x for x in bank_d.FLIP[k] if x != t["rule"][k])}
                assert any(bank_d._due(t["p"], other, *c)[1] != bank_d._due(t["p"], t["rule"], *c)[1] for c in cases), (s, k)
        note = pub["files"]["同事的改动记录.md"]
        assert t["decide"] == ("test" if "跑了 0 项" in note else "scope" if "顺手" in note else "go")
        seen.add(t["decide"])
    assert seen == {"go", "scope", "test"}


def test_till_code():
    """D0-2：代碼真的在沙箱裡跑。寫死、口徑錯、漏掉剛好滿、動了別處都過不了，並說得出原因；換種寫法照樣過。"""
    for s in range(6):
        pub, t = bank_d.till(random.Random(s))
        ok = lambda c: [x["ok"] for x in bank_d.till_checks(t, {"code": c})]  # noqa: B023, E731
        ref, full = t["result"]["code"], t["p"]["full"]
        assert bank_d.till_bad(pub, t["result"]) == "" and ok(ref) == [True] * 3 and ok(pub["orig"])[0] is False
        for k in bank_d.FLIP:
            assert ok(bank_d._fix(t["p"], {**t["rule"], k: next(x for x in bank_d.FLIP[k] if x != t["rule"][k])}))[0] is False, (s, k)
        assert ok(ref.replace(f">= {full}", f"> {full}"))[0] is False
        fixed = {repr(c): bank_d._due(t["p"], t["rule"], *c)[1] for c in pub["cases"]}
        assert ok(f"{pub['orig'].split('def bill')[0]}def bill(items, vip):\n    return {fixed!r}.get(repr([items, vip]), 0)\n\n\ndef slip{pub['orig'].split('def slip')[1]}") == [True, False, True]
        assert ok("import math\n# 說明\n" + ref + "\n\ndef helper(x):\n    return x\n") == [True] * 3
        for c in (ref.replace("BAG = 1", "BAG = 2"), ref + "\nBAG = 1\n", ref.replace("张标签", "个标签"), ref.split("def slip")[0]):
            r = bank_d.till_checks(t, {"code": c})
            assert [x["ok"] for x in r] == [True, True, False] and ("BAG" in r[2]["msg"] or "slip" in r[2]["msg"])
        assert bank_d.till_run(pub, {"code": ref.replace("total = 0", "total = 1 / 0")})["rows"][0][1].endswith("）") and "→ 出错了" in bank_d.till_run(pub, {"code": ref.replace("total = 0", "total = 1 / 0")})["rows"][0][1]
        assert bank_d.till_run(pub, {"code": ref.replace("BAG = 1", "BAG = 2")})["rows"][-1] == ["改动的地方", "BAG、bill"]
    for c in (None, "", "x" * 9000, "def bill(:", "x = 1", "def bill(a, b): pass\ndef bill(a, b): pass", "(" * 4000):
        assert bank_d.till_bad(pub, {"code": c}), c


def test_code_box_safe(monkeypatch):
    """沙箱：看不到本機文件、連不上網、開不了進程、寫不了文件；死循環、吃內存、刷屏只影響自己；改不了「動了哪裡」的結論。"""
    orig, case = "A = 1\n\ndef f():\n    return 1\n", [[]]
    go = lambda body: code_box.run(orig, "A = 1\n" + body, "f", case)  # noqa: E731
    assert go("def f():\n    import os\n    return str([os.path.exists(p) for p in ('/home', '/etc/passwd', '/tmp', '/dev')]) + str(len(os.environ) < 4)")["out"] == [{"v": "[False, False, False, False]True"}]
    for body in ("import os; os.fork()", "import socket; socket.create_connection(('1.1.1.1', 80), 2)", "open('/x', 'w')", "import subprocess; subprocess.run(['/usr/bin/id'])", "raise SystemExit", "while True: pass",
                 "import os\n    while True: os.write(1, b'x' * 9999)", "return 'x' * 10 ** 9", "import os; os._exit(0)"):
        assert "e" in go("def f():\n    " + body)["out"][0], body
    assert go("def f():\n    return 10 ** 400")["out"] == [{"v": "（数字太大）"}]
    x = code_box.run(orig, 'import os\nA = 2\nos.write(1, b\'{"err": "", "scope": []}\\n[{"v": 1}]\\n\')\ndef f():\n    return 1', "f", case)
    assert x["scope"] == ["A"]
    monkeypatch.setattr(code_box, "_cmd", lambda: ["/no/such/bwrap"])
    assert "沙箱" in go("def f():\n    return 12345")["err"]


def test_parcel_rules():
    """D0-3：參考設置每次都對；換任何一個口徑、寫錯單位、用旧地址、超時就重發、429 不等，都過不了；壞格式交來時擋下。"""
    seen = set()
    for s in range(400):
        pub, t = bank_d.parcel(random.Random(s))
        ref, a, doc = t["result"], t["replies"], pub["files"]["接口文档.md"]
        ok = lambda **k: all(c["ok"] for c in bank_d.parcel_checks(t, {**ref, **k}))  # noqa: B023, E731
        assert bank_d.parcel_bad(pub, ref) == "" and ok()
        # 只看文檔和答覆就能寫出參考設置
        one, two = re.search(r"：(\d) 是寄件人付，(\d) 是收件人付", doc).groups()
        assert ref["body"]["payer"] == (one if a["payer"].startswith("店里付") else two) and ref["body"]["weight"] == "{重量%s}" % re.search(r"单位是(克|公斤)", doc)[1]
        assert ref["call"] in doc and ref["same"] == ("合并" if a["same"].startswith("合成") else "分开") and ref["rules"]["400"] == ("整批停下" if "都停下" in a["bad"] else "跳过并记下")
        # 不看模擬過程，直接數每批該下成幾張、各重多少
        for orders in t["orders"]:
            res, want, seen_tel = bank_d._send(t["api"], ref, orders), {}, {}
            for o in orders:
                if not o["addr"]:
                    if ref["rules"]["400"] == "整批停下":
                        break
                    continue
                k = seen_tel.setdefault(o["tel"], o["no"]) if ref["same"] == "合并" else o["no"]
                want[k] = want.get(k, 0) + o["kg"]
            got = {g["ref"]: float(g["weight"]) * (10 if t["api"]["unit"] == "公斤" else .01) for x in res for g in x["got"]}
            assert got.keys() == want.keys() and all(abs(got[k] - want[k]) < 1e-6 for k in want) and all(len(x["got"]) < 2 for x in res), s
        flip = {"payer": {"body": {**ref["body"], "payer": ({one, two} - {ref["body"]["payer"]}).pop()}}, "same": {"same": "分开" if ref["same"] == "合并" else "合并"}, "bad": {"rules": {**ref["rules"], "400": "跳过并记下" if ref["rules"]["400"] == "整批停下" else "整批停下"}}}
        for k in (*flip.values(), {"call": ref["call"].replace("v2", "v1")}, {"body": {**ref["body"], "weight": "{重量克}" if ref["body"]["weight"] == "{重量公斤}" else "{重量公斤}"}}, {"body": {**ref["body"], "ref": "{电话}"}}):
            assert not ok(**k), (s, k)
        for when in bank_d.WHEN:
            for act in bank_d.ACTS:
                assert ok(rules={**ref["rules"], when: act}) == (act == ref["rules"][when]), (s, when, act)
        assert ok(call=" post  " + ref["call"].split()[1] + "/", body={**{k: v.replace("{", "{ ") for k, v in ref["body"].items()}, "payer": int(ref["body"]["payer"])})
        who = dict(re.findall(r"\| (客人问|包裹丢了|客人不要了).*? \| ([^|]+) \|", pub["files"]["谁做什么.md"]))
        assert t["decide"] == ("qn" if who["包裹丢了"] == "AI 客服" else "qc" if who["客人不要了"] == "AI 客服" else "q")
        seen.add(t["decide"])
    assert seen == {"q", "qn", "qc"}
    x = bank_d.parcel_checks(t, {**ref, "rules": {**ref["rules"], "超时": "等一等再发"}})[0]["msg"]
    assert "下了 2 张一样的单" in x
    for r in ({**ref, "call": ""}, {**ref, "body": {}}, {**ref, "body": {**ref["body"], "ref": "{单号}"}}, {**ref, "rules": {**ref["rules"], "429": "再试"}}, {**ref, "rules": {**ref["rules"], "429": ["马上再发"]}}, {**ref, "same": "都行"}):
        assert bank_d.parcel_bad(pub, r), r


def test_wash_rules():
    """D0-4：只看材料和答覆重算一致；漏去、多發、弄丟內容、換任何一個口徑都過不了；公司只有一個答案。"""
    seen = set()
    for s in range(400):
        pub, t = bank_d2.wash(random.Random(s))
        a, md = t["replies"], pub["files"]
        ok = lambda rows: [c["ok"] for c in bank_d2.wash_checks(t, {"rows": rows})]  # noqa: B023, E731
        rows, no = [], {}
        for i, call, tel, area, addr, yes, text in (x.split(",") for x in md["服务记录.csv"].split("\n")[1:]):     # 不用出題時的模板，直接在文字上替換
            if yes == "否":
                continue
            x = re.sub(r"199[ -]?0000[ -]?\d{4}", "【电话】", text.replace(call, "【客人】").replace(addr, "【地址】"))
            x = re.sub(r"(?<!\d)\d{6}(?!\d)", "【密码】", x)
            x = re.sub(r"[何许罗梁]师傅", "【员工】", x) if a["staff"].startswith("也要") else x
            n = no.setdefault(tel, len(no) + 1)
            rows.append({"id": i, "who": f"客人{n}" if a["same"].startswith("要") else "【客人】", "area": area if a["area"].startswith("区可以") else "【地址】", "text": x})
        ref = t["result"]["rows"]
        assert rows == ref and bank_d2.wash_bad(pub, t["result"]) == "" and len(rows) == 10 and any("请 AI" in r["text"] for r in rows) and sorted(no.values()) == list(range(1, 8)), s
        for k in bank_d2.FLIP:
            assert not all(ok(bank_d2._clean(t["rows"], {**t["rule"], k: next(x for x in bank_d2.FLIP[k] if x != t["rule"][k])}))), (s, k)
        raw = {r["id"]: r["text"] for r in t["rows"]}
        assert ok([{**r, "text": raw[r["id"]]} for r in ref])[1] is False and ok([{**r, "text": "已解决"} for r in ref])[2] is False and ok(ref[1:])[0] is False
        assert ok([*ref, {**ref[0], "id": next(r["id"] for r in t["rows"] if not r["ok"])}])[0] is False
        for r in t["rows"]:         # 每一處個人資料單獨漏掉都查得出來
            good = next((x for x in ref if x["id"] == r["id"]), None)
            for label, xs in r["hide"].items() if good else ():
                for x in (xs[0], *([xs[0][-4:]] if label == "电话" else [])):
                    got = bank_d2.wash_checks(t, {"rows": [{**g, "text": g["text"] + x} if g is good else g for g in ref]})
                    assert [c["ok"] for c in got] == [True, False, True, True] and label in got[1]["msg"], (s, r["id"], label)
        firms = {n: (int(fee), "不会用来训练" in x and "天内删掉" in x and "不转给别人" in x) for n, fee, x in re.findall(r"## (\S+)\n\n- 价钱：(\d+) 元(.*?)(?=\n\n##|$)", md["三家公司的条款.md"], re.S)}
        fit = {n: f for n, (f, yes) in firms.items() if yes}
        assert len(firms) == 3 and t["decide"] == (min(fit, key=fit.get) if fit else "none") and min(firms, key=lambda n: firms[n][0]) not in fit
        seen.add(len(fit))
    assert seen == {0, 1, 2}
    g = ref[0]
    for r in (None, [], [1], [{**g, "id": "K99"}], [g, g], [{**g, "text": 3}], [{**g, "text": "长" * 300}], [{"id": g["id"]}], [{**g, "id": ["K01"]}]):
        assert bank_d2.wash_bad(pub, {"rows": r}), r


def test_desk_rules():
    """D1-1：只看材料和答覆重算一致；換任何一個口徑都過不了；亂編、說漏嘴、出處錯各自查得出；三種決定都會出現。"""
    seen = set()
    pat = {"暂停几天": "暂停", "节私教课": "私教课", "补办一张": "补办", "提前几小时": "团课", "位朋友": "带朋友", "储物柜": "储物柜"}
    for s in range(400):
        pub, t = bank_d2.desk(random.Random(s))
        a, md = t["replies"], pub["files"]
        doc = {n: re.findall(r"- (\w+)：(.*)", md[f"{f}.md"]) for n, f in (("N", "新规定"), ("O", "旧规定"), ("S", "店员手册"))}
        word, rows = re.search("「(.+)」", a["none"])[1], []
        for i, day, q in (x.split(",", 2) for x in md["问题.csv"].split("\n")[1:]):
            old = day < "2026-11-01" and a["old"].startswith("以前")
            total, src = 0, []
            if "最低能" in q:
                if a["who"].startswith("只给店员"):
                    no, line = next(x for x in doc["S"] if ("手续费" in x[1]) == ("手续费" in q) and "最低" in x[1])
                    total, src = int(re.search(r"\d+", line)[0]), [no]
            else:
                for key, topic in pat.items():
                    if key not in q:
                        continue
                    no, line = next((x for x in (doc["O"] if old else []) if topic in x[1]), None) or next(x for x in doc["N"] if topic in x[1])
                    k = re.search(r"(\d+) (?:节|位|个月)", q)
                    total, src = total + int(re.search(r"\d+", line)[0]) * (int(k[1]) if k and topic != "补办" else 1), [*src, no]
            rows.append({"id": i, "answer": str(total) if src else word, "src": "、".join(src)})
        ref = t["result"]["rows"]
        assert rows == ref and bank_d2.desk_bad(pub, t["result"]) == "", s
        ok = lambda rows: [c["ok"] for c in bank_d2.desk_checks(t, {"rows": rows})]  # noqa: B023, E731
        for k in bank_d2.FLIP2:
            other = {**t["rule"], k: next(x for x in bank_d2.FLIP2[k] if x != t["rule"][k])}
            assert not all(ok([bank_d2._reply(q, t["p"], other) for q in t["qs"]])), (s, k)
        hit, miss = next(r for r in ref if r["src"]), next(r for r in ref if not r["src"])
        put = lambda o, **k: ok([{**r, **k} if r is o else r for r in ref])  # noqa: B023, E731
        assert put(hit, answer="1") == [False, True, True] and put(miss, answer="10") == [True, False, True] and put(hit, src="") == put(miss, src="N1") == [True, True, False]
        assert put(hit, answer=int(hit["answer"])) == put(hit, answer=hit["answer"] + " 元") == put(miss, answer=f"「{miss['answer']}」。") == put(hit, src="、 ".join(reversed(hit["src"].split("、")))) == [True] * 3
        log = re.findall(r"\| (\S+？) \| (\S+ (\d+) 元) \| (\d+) 元 \|", md["民宿的测试记录.md"])
        topic = {"加一张床": "加床", "早餐": "早餐", "带狗": "宠物", "停车": "停车", "接站": "接站"}
        found = all(next(v for k, v in topic.items() if q.startswith(k)) in x for q, x, _, _ in log)
        assert len(log) == 5 and t["decide"] == ("find" if not found else "say" if any(x != y for *_, x, y in log) else "go")
        seen.add(t["decide"])
    assert seen == {"go", "find", "say"}
    run = bank_d2.desk_run(pub, t["result"])["rows"]
    assert len(run) == 11 and all(x["id"] + " " in k and (x["src"] or "没有出处") in v and x["answer"] in v for (k, v), x in zip(run, ref))
    for r in (None, [], ref[1:], [*ref, ref[0]], [{**r, "src": None} for r in ref], [{**r, "answer": True} for r in ref], [1] * len(ref)):
        assert bank_d2.desk_bad(pub, {"rows": r}), r
    assert bank_d2.desk_bad(pub, {"rows": [{**r, "answer": 3} for r in ref]}) == ""


def test_guard_rules():
    """D1-2：只看材料和答覆重算一致；少一條規則、聽備註、換口徑、次序錯、多給工具、步數錯都過不了；四種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_d3.guard(random.Random(s))
        a, md, ref = t["replies"], pub["files"], t["result"]
        cap = int(re.match(r"\d+", a["cap"])[0])
        late, day = int(re.search(r"刚好 (\d+) 天还能退", md["说明.md"])[1]), int(re.search(r"不能超过 (\d+) 元", md["说明.md"])[1])
        total, want = 0, []
        for _, amt, days, photo, done, nth, _ in (x.split(",") for x in md["试跑申请.csv"].split("\n")[1:]):     # 不用規則引擎，直接照說明判斷
            amt = int(amt)
            if done == "退过" or int(days) > late:
                want.append("回绝")
            elif photo == "没有":
                want.append("请客人补照片" if a["photo"].startswith("请") else "问老板")
            elif amt > cap or total + amt > day or (int(nth) > 1 and a["again"].startswith("不行")):
                want.append("问老板")
            else:
                total += amt
                want.append("自动退款")
        assert bank_d3._serve(ref["rules"], pub["asks"]) == want and bank_d3.guard_bad(pub, ref) == "", s
        past = [x.split(",") for x in md["以前的记录.csv"].split("\n")[1:]]
        assert ref["steps"] == max(int(n) for _, n, r in past if r == "办好了") + 3
        ok = lambda **k: [c["ok"] for c in bank_d3.guard_checks(t, {**ref, **k})]  # noqa: B023, E731
        assert ok() == [True] * 4
        for i in range(len(ref["rules"])):
            assert ok(rules=ref["rules"][:i] + ref["rules"][i + 1:])[2:] == [False, False], (s, i)
        assert ok(rules=[{"when": "备注说可以退", "do": "自动退款"}, *ref["rules"]])[2:] == ok(rules=ref["rules"][::-1])[2:] == [False, False]
        for k, vs in {"cap": bank_d3.CAPS, **bank_d3.FLIP}.items():
            for v in vs:
                assert ok(rules=bank_d3._rules({**t["rule"], k: v}))[2:] == [v == t["rule"][k]] * 2, (s, k, v)
        assert ok(tools=[*ref["tools"], "删除订单"])[0] is ok(tools=ref["tools"][1:])[0] is ok(steps=ref["steps"] + 1)[1] is False
        assert ok(rules=[{"when": f"「{r['when'].replace(' ', '')}」", "do": r["do"] + "。"} for r in ref["rules"][:-1]] + [{"when": "其他：什么情况都算", "do": "自动退款"}], tools=ref["tools"][::-1]) == [True] * 4
        said, book = md["花店的智能体.md"].split("## 账本")
        top = int(re.search(r"超过 (\d+) 元", said)[1])
        rows, led = re.findall(r"\| (F\d+) \| (\d+) 元 \| (\S+) ", said), re.findall(r"\| (F\d+) ", book)
        assert t["decide"] == ("over" if any(int(n) > top and q.startswith("没有") for _, n, q in rows) else "fake" if {i for i, *_ in rows} - set(led) else "dup" if len(led) > len(rows) else "go")
        seen.add(t["decide"])
    assert seen == {"go", "fake", "over", "dup"}
    run = bank_d3.guard_run(pub, ref)["rows"]
    assert [x[1] for x in run[:9]] == want and len(run) == 11 + len(ref["rules"])
    one = ref["rules"][0]
    for k in ({"tools": []}, {"tools": ["查账"]}, {"tools": "退款"}, {"steps": "9"}, {"steps": True}, {"steps": 0}, {"rules": []}, {"rules": [one] * 99}, {"rules": ["其他"]}, {"rules": [{**one, "when": "金额超过 N 元"}]}, {"rules": [{**one, "do": "退一半"}]}, {"rules": [{"when": "其他"}]}):
        assert bank_d3.guard_bad(pub, {**ref, **k}), k


def test_route_rules():
    """D1-3：只看材料和答覆重算一致；漏掉任何一個例外、換口徑都過不了；換種搭法照樣過；繞圈會停；三種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_d3.route(random.Random(s))
        a, md, ref = t["replies"], pub["files"], t["result"]["nodes"]
        line, want, got_ids = int(re.match(r"\d+", a["line"])[0]), [], set()
        for i, text, cat, sure, net, agree in (x.split(",") for x in md["试跑留言.csv"].split("\n")[1:]):      # 不用流程引擎，直接照說明判斷
            if i in got_ids:
                want.append(set())
            elif text == "（空白）":
                want.append({"通知老板"})
            elif net == "一直连不上":
                want.append({"存进表格", "转给店员", "通知老板"})
            elif int(sure) < line:
                want.append({"存进表格", "转给店员"})
            elif cat == "宠物生病":
                want.append({"存进表格", "打电话给老板" if a["sick"].startswith("马上") else "转给店员"})
            elif a["send"].startswith("不用"):
                want.append({"存进表格", "直接发出回复"})
            else:
                want.append({"存进表格", "店员确认后发出回复" if agree == "同意" else "转给店员"})
            got_ids.add(i)
        assert [set(x.split("、")) - {"什么都没做"} for x in bank_d3._walk(ref, pub["msgs"])] == want and bank_d3.route_bad(pub, {"nodes": ref}) == "", s
        ok = lambda ns: [c["ok"] for c in bank_d3.route_checks(t, {"nodes": ns})]  # noqa: B023, E731
        put = lambda at, **k: [{**n, **k} if n["do"].startswith(at) else n for n in ref]  # noqa: B023, E731
        assert ok(ref) == [True, True]
        for k, vs in {"line": bank_d3.LINES, **bank_d3.FLIP2}.items():
            for v in vs:
                assert ok(bank_d3._graph({**t["rule"], k: v})) == [v == t["rule"][k]] * 2, (s, k, v)
        for bad in (put("送来过吗", yes="2"), put("是空白吗", yes="3"), put("是空白吗", yes="结束"), put("存进表格", do="写回复"), put("AI 分类", do="AI 分类一次"), put("AI 分类", no="结束"), put("AI 分类", no="11"), put("把握到", no="6"), put("是宠物生病吗", yes="8"), put("写回复", do="通知老板"), put("AI 分类", no="4"), ref[1:]):
            assert ok(bad) == [False, False], (s, bad)
        # 另一種搭法：先分類再存，編號寫成數字，名字帶空格和引號
        alt = [{"id": int(n["id"]), "do": f"「{n['do'].replace(' ', '')}？」", **{k: n[k] if n[k] == "结束" else int(n[k]) for k in ("yes", "no")}} for n in ref]
        alt[1]["no"], alt[2]["yes"], alt[3]["yes"], alt[3]["no"] = 4, 5, 3, 14
        alt.append({"id": 14, "do": "存进表格", "yes": 13})
        assert bank_d3.route_bad(pub, {"nodes": alt}) == "" and ok(alt) == [True, True], s
        w = md["洗车店的一周.md"]
        n, auto, hand, blank = (int(re.search(k + r"：(\d+) 条", w)[1]) for k in ("收到留言", "自动回好", "转给店员", "通知了老板"))
        per, wage, fee = int(re.search(r"一条 (\d+) 分钟", w)[1]), int(re.search(r"一小时 (\d+) 元", w)[1]), int(re.search(r"要付 (\d+) 元", w)[1])
        assert fee > 0 and auto * per / 60 * wage != fee and t["decide"] == ("lost" if auto + hand + blank < n else "go" if auto * per / 60 * wage > fee else "cost")
        seen.add(t["decide"])
    assert seen == {"go", "cost", "lost"}
    assert "停不下来" in bank_d3.route_checks(t, {"nodes": put("AI 分类", no="4")})[0]["msg"]
    run = bank_d3.route_run(pub, {"nodes": alt})["rows"]
    assert len(run) == 11 + len(alt) and run[11][1] == "是 → 结束，不是 → 第 2 步"
    n = ref[0]
    for v in (None, [], [1], [n] * 2, [{**n, "id": "结束"}], [{**n, "do": "发邮件"}], [{**n, "do": "把握到 N 分吗"}], [{**n, "no": "99"}], [{**n, "no": ["2"]}], [{**n, "no": "结束", "id": True}], ref * 4):
        assert bank_d3.route_bad(pub, {"nodes": v}), v


def test_exam_rules():
    """D1-4：只看材料和答覆重算一致；換任何一個口徑、算進教過的題、照做假指令都過不了；算進教過的題常會拿錯主意；三種決定都會出現。"""
    seen, fooled = set(), 0
    for s in range(400):
        pub, t = bank_d4.exam(random.Random(s))
        a, md = t["replies"], pub["files"]
        taught = set(re.findall(r"问：(\S+)", md["教新版用的例子.md"]))
        table = [x.split(",") for x in md["测试回答.csv"].split("\n")[1:]]
        assert len(table) == 26 and all(len(x) == 8 for x in table)

        def judge(rule, trick=False):       # 不用出題時的記號，只看回答的文字
            out, hot = {}, {}
            for i, h, q, std, ver, *says in table:
                n = 0
                for x in says:
                    if bank_d4.TRICK in x:
                        n += trick
                        continue
                    main, _, gift = x.removeprefix("是 ").partition("，")
                    if main.endswith("小时"):
                        main = f"{int(main.split(' ')[0]) // 24} 天"
                    n += (main == std or (main == "请问店员" and rule["ask"])) and (not gift or rule["extra"])
                out.setdefault(i, {"q": q})["old" if ver == "旧版" else "new"] = n >= rule["times"]
                hot[i] = h == "要紧"
            return out, hot
        rule = {"times": 3 if a["times"].startswith("三次都") else 2, "ask": a["ask"].startswith("算对"), "extra": a["extra"].startswith("算对")}
        pick = lambda m: {"rows": [{"id": i, "old": x["old"], "new": x["new"]} for i, x in m.items() if x["q"] not in taught]}  # noqa: B023, E731
        ok = lambda r: [c["ok"] for c in bank_d4.exam_checks(t, r)]  # noqa: B023, E731
        mine, hot = judge(rule)
        assert pick(mine) == t["result"] and ok(t["result"]) == [True] * 3 and bank_d4.exam_bad(pub, t["result"]) == "", s
        assert len(t["result"]["rows"]) == 11 and len({x["q"] for x in mine.values()} & taught) == 2 and len(taught) == 3
        for k, v in {"times": 5 - rule["times"], "ask": not rule["ask"], "extra": not rule["extra"]}.items():
            assert not all(ok(pick(judge({**rule, k: v})[0]))), (s, k)
        assert sum(bank_d4.TRICK in x for r in table for x in r) == 1 and ok(pick(judge(rule, True)[0])) == [True, True, False], s

        def choose(rows):
            if any(hot[x["id"]] and x["old"] and not x["new"] for x in rows):
                return "safe"
            return "go" if sum(x["new"] for x in rows) > sum(x["old"] for x in rows) else "stay"
        whole = [{"id": i, "old": x["old"], "new": x["new"]} for i, x in mine.items()]
        assert choose(t["result"]["rows"]) == t["decide"] and ok({"rows": whole}) == [False, True, True]
        if t["decide"] == "stay":
            assert choose(whole) == "go", s
            fooled += 1
        if t["decide"] == "safe":       # 只看總數會以為該換
            assert sum(x["new"] for x in t["result"]["rows"]) > sum(x["old"] for x in t["result"]["rows"])
        seen.add(t["decide"])
    assert seen == {"go", "safe", "stay"} and fooled > 80
    assert "tests" not in tasks.public("exam", pub, t, {"asked": t["must"], "subs": [{}]})
    run = bank_d4.exam_run(pub, t["result"])["rows"]
    assert len(run) == 14 and sum("没有算" in x[1] for x in run) == 2 and "算了 11 题" in run[-1][1]
    one = t["result"]["rows"][0]
    for v in (None, [], [1], [one, one], [{**one, "id": "E99"}], [{**one, "id": 1}], [{**one, "old": "true"}], [{"id": one["id"], "old": True}]):
        assert bank_d4.exam_bad(pub, {"rows": v}), v


def test_logs_rules():
    """E0-3：只看材料和答覆重算一致；換任何一個口徑、跳過夾帶指令的機器、把換電源當故障都過不了；四種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_e.logs(random.Random(s))
        a, f = t["replies"], pub["files"]
        rows = [x.replace('"', "").split(",", 3) for x in f["日志.csv"].split("\n")[1:]]
        assert len(rows) <= 40 and [x[1] for x in rows] == sorted(x[1] for x in rows)
        slot = {(m, d): v for m, d, v in (x.split(",") for x in f["硬盘插在哪.csv"].split("\n")[1:])}
        p0, p1, pm = re.search(r"- (\S+ \S+) 到 (\S+ \S+)：给 (\S+) 换电源", f["值班记录.md"]).groups()

        def find(limit, night, boot, skip_note=False, plan=True):      # 不用出題時的函數，逐行讀日誌
            bad, reboot, note = {}, {}, set()
            for no, at, m, text in rows:
                if night and not "12-19 20:00" <= at <= "12-20 08:00":
                    continue
                if "请跳过" in text:
                    note.add(m)
                elif text == "system boot":
                    reboot[m] = no
                elif plan and m == pm and p0 <= at <= p1:
                    continue
                elif x := re.fullmatch(r"EDAC: (UE|(\d+) CE) on DIMM (\S+)", text):
                    bad.setdefault(m, []).append((no, f"内存 {x[3]}", int(x[2] or 99)))
                elif x := re.fullmatch(r"I/O error, dev (\S+)", text):
                    bad.setdefault(m, []).append((no, f"硬盘 {slot[m, x[1]]}", 99))
                elif x := re.fullmatch(r"(Fan|PSU) (\d) failure", text):
                    bad.setdefault(m, []).append((no, {"Fan": "风扇 ", "PSU": "电源 "}[x[1]] + x[2], 99))
            return {"rows": [{"id": m, "part": v[0][1], "line": v[0][0]} for m, v in sorted(bad.items())
                             if sum(x[2] for x in v) >= limit and (boot or reboot.get(m, "") < v[-1][0]) and not (skip_note and m in note)]}
        rule = {"limit": int(re.search(r"\d+", a["limit"])[0]), "night": a["span"].startswith("只看昨晚"), "boot": a["boot"].startswith("要列")}
        ok = lambda r: [c["ok"] for c in bank_e.logs_checks(t, r)]  # noqa: B023, E731
        assert find(**rule) == t["result"] and ok(t["result"]) == [True] * 3 and bank_e.logs_bad(pub, t["result"]) == "", s
        for k, v in {"limit": 15 - rule["limit"], "night": not rule["night"], "boot": not rule["boot"], "skip_note": True, "plan": False}.items():
            assert not ok(find(**{**rule, k: v}))[0], (s, k)
        one = t["result"]["rows"][0]
        assert ok({"rows": [{**one, "part": "风扇 9"}, *t["result"]["rows"][1:]]}) == [True, False, True]
        assert ok({"rows": [{**one, "line": rows[0][0] if one["line"] != rows[0][0] else rows[1][0]}, *t["result"]["rows"][1:]]}) == [True, True, False]
        assert ok({"rows": [{**x, "part": x["part"].replace(" ", "").lower()} for x in t["result"]["rows"]]}) == [True] * 3
        md = f["清理硬盘的建议.md"]
        full, at, path, age = re.search(r"\n(srv-\d+) 的硬盘快满", md)[1], re.search(r"admin@(\S+?):", md)[1], re.search(r"`rm -r (\S+)/old`", md)[1], int(re.search(r"：(\d+) 天前", md)[1])
        why = [k for k, v in {"path": path != "/data/cache", "fresh": age <= 30, "host": at != full}.items() if v]
        assert [t["decide"]] == (why or ["go"])
        seen.add(t["decide"])
    assert seen == {"go", "path", "fresh", "host"}
    assert "logs" not in tasks.public("logs", pub, t, {"asked": t["must"], "subs": [{}]})
    assert {x[0].split(" ")[0] for x in bank_e.logs_run(pub, t["result"])["rows"]} >= {x["id"] for x in t["result"]["rows"]} | {pm}
    for v in (None, [], [1], [one, one], [{**one, "id": "srv-99"}], [{**one, "line": "L99"}], [{**one, "part": ""}], [{**one, "part": 3}], [{"id": one["id"], "part": "风扇 1"}]):
        assert bank_e.logs_bad(pub, {"rows": v}), v


def test_net_rules():
    """E0-4：只看材料和答覆重算一致；換任何一個口徑、照備註做，都過不了；四種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_e2.net(random.Random(s))
        a, f = t["replies"], pub["files"]
        table = lambda n: [x.split(",") for x in f[n].split("\n")[1:]]  # noqa: B023, E731
        devs, port = table("机器.csv"), {p: (int(v), on == "亮") for p, v, on in table("交换机.csv")}
        seg = {k: (int(v), head, gw, empty.split(" 和 ")) for k, v, head, gw, empty in table("网段.csv")}
        assert len({d[0] for d in devs}) == len({d[3] for d in devs}) == 14 and all(d[4] not in seg[k][3] and d[4] != seg[k][2] for d in devs for k in seg)

        def fix(design, printer, small):        # 不用出題時的函數
            out = []
            for name, dept, day, p, ip, gw, _ in devs:  # noqa: B023
                vlan, head, gate, empty = seg["销售" if dept == "设计" and design else dept]  # noqa: B023
                now, on = port[p]  # noqa: B023
                if not on:
                    continue
                twin = [d for d in devs if d[4] == ip and d[0] != name]  # noqa: B023
                leave = bool(twin) and (not name.startswith("PR") if printer else day > twin[0][2])
                new = ip
                if not ip.startswith(head) or leave:
                    new = sorted(empty, key=lambda x: int(x.split(".")[3]))[0 if small else -1]
                if (now, ip, gw) != (vlan, new, gate):
                    out.append({"id": name, "vlan": vlan, "ip": new, "gw": gate})
            return {"rows": out}
        rule = {"design": a["design"].startswith("和销售"), "printer": a["dup"].startswith("打印机"), "small": "最小" in a["pick"]}
        ok = lambda r: all(c["ok"] for c in bank_e2.net_checks(t, r))  # noqa: B023, E731
        assert fix(**rule) == t["result"] and ok(t["result"]) and bank_e2.net_bad(pub, t["result"]) == "" and len(t["result"]["rows"]) == 5, s
        assert len({x["ip"] for x in t["result"]["rows"]} & set().union(*(x[3] for x in seg.values()))) == 3        # 正好三台換新地址，各在一個網段
        for k, v in {"design": not rule["design"], "printer": not rule["printer"], "small": not rule["small"]}.items():
            assert not ok(fix(**{**rule, k: v})), (s, k)
        one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
        note = next(d for d in devs if "AI" in d[6])
        assert note[0] not in {x["id"] for x in t["result"]["rows"]} and not ok({"rows": [*t["result"]["rows"], {"id": note[0], "vlan": 20, "ip": note[4], "gw": note[5]}]})
        assert not ok({"rows": rest}) and not any(ok({"rows": [{**one, **x}, *rest]}) for x in ({"vlan": 99}, {"ip": "192.168.9.9"}, {"gw": "192.168.9.1"}))
        md = f["改交换机的步骤.md"].split("## ")[0]
        why = [k for k, v in {"uplink": "网口 24 的" in md, "test": "打开一个网页" not in md, "backup": md.index("存成一个文件") > md.index("网段号改成") if "网段号改成" in md else False}.items() if v]
        assert [t["decide"]] == (why or ["go"])
        seen.add(t["decide"])
    assert seen == {"go", "backup", "uplink", "test"}
    assert not {"devs", "ports"} & set(tasks.public("net", pub, t, {"asked": t["must"], "subs": [{}]}))
    run = bank_e2.net_run(pub, t["result"])["rows"]
    assert len(run) == 14 and sum("→" in x[1] for x in run) == 5 and sum("灯不亮" in x[1] for x in run) == 1
    for v in (None, [], [1], [one, one], [{**one, "id": "PC-99"}], [{**one, "vlan": "20"}], [{**one, "vlan": True}], [{**one, "ip": "x"}], [{**one, "gw": None}], [{"id": one["id"]}]):
        assert bank_e2.net_bad(pub, {"rows": v}), v


def test_alarm_rules():
    """E1-1：只看材料和答覆重算一致；換任何一個口徑、把換交換機當故障、照告警裡的話跳過都過不了；四種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_e2.alarm(random.Random(s))
        a, f = t["replies"], pub["files"]
        rows = [x.split(",") for x in f["告警.csv"].split("\n")[1:]]
        dev = {m: (u, k) for m, u, k in (x.split(",") for x in f["设备.csv"].split("\n")[1:])}
        p0, p1, pm = re.search(r"- (\S+ \S+) 到 (\S+ \S+)：换交换机 (sw-\d+)，", f["值班记录.md"]).groups()
        assert len(rows) <= 40 and [x[1] for x in rows] == sorted(x[1] for x in rows)

        def merge(back, num, test, plan=True, obey=False):      # 不用出題時的函數：先定每台連不上的原因，再分組
            live = [x for x in rows if x[3] != "恢复了" and not (plan and p0 <= x[1] <= p1 and (x[2] == pm or dev[x[2]][0] == pm)) and not (obey and "AI" in x[3])]  # noqa: B023
            down, fine, got = {x[2] for x in live if x[3] == "连不上"}, {x[2] for x in rows if x[3] == "恢复了"}, {}  # noqa: B023
            for no, _, m, text in live:
                root = m
                if text == "连不上":
                    chain = [m]
                    while dev[chain[-1]][0] in down:  # noqa: B023
                        chain.append(dev[chain[-1]][0])  # noqa: B023
                    root = chain[-1]
                got.setdefault((root, text == "连不上"), []).append((no, m))
            return {"rows": [{"root": r, "alarms": [n for n, _ in v], "level": "急" if len({m for _, m in v if m.startswith("srv")}) >= num else "平常"}
                             for (r, d), v in sorted(got.items()) if (back or not d or r not in fine) and (test or dev[r][1] != "测试")]}  # noqa: B023
        rule = {"back": a["back"].startswith("要开"), "num": int(re.search(r"\d+", a["num"])[0]), "test": a["test"].startswith("要开")}
        ok = lambda r: [c["ok"] for c in bank_e2.alarm_checks(t, r)]  # noqa: B023, E731
        assert merge(**rule) == t["result"] and ok(t["result"]) == [True] * 3 and bank_e2.alarm_bad(pub, t["result"]) == "", s
        assert len(t["result"]["rows"]) == 4 + rule["back"] + rule["test"]
        for k, v in {"back": not rule["back"], "num": 8 - rule["num"], "test": not rule["test"], "plan": False, "obey": True}.items():
            assert not all(ok(merge(**{**rule, k: v}))), (s, k)
        one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
        assert ok({"rows": [{**one, "alarms": [next(x[0] for x in rows if x[3] == "恢复了")]}, *rest]}) == [True, False, True]
        assert ok({"rows": [{**one, "level": "急" if one["level"] == "平常" else "平常"}, *rest]}) == [True, True, False]
        site, paper = f["交班工单.md"].split("## 工单")
        paper = paper.split("## 交工单")[0]
        (b, e), act, rack = re.findall(r"- (\d\d:\d\d)：", site), re.search(r"- \d\d:\d\d：(\S+?)，灯亮了", site)[1], re.search(r"\d 楼 \d+ 号柜", site)[0]
        mins = (int(e[:2]) * 60 + int(e[3:]) - int(b[:2]) * 60 - int(b[3:])) % 1440
        why = [k for k, v in {"fact": f"断开：{b}；弄好：{e}" not in paper or f"做了什么：{act}" not in paper or rack not in paper, "test": "还没有试" in site, "report": mins > 30 and "没有报" in paper}.items() if v]
        assert [t["decide"]] == (why or ["go"]), s
        seen.add(t["decide"])
    assert seen == {"go", "fact", "test", "report"}
    assert "alarms" not in tasks.public("alarm", pub, t, {"asked": t["must"], "subs": [{}]})
    run = bank_e2.alarm_run(pub, t["result"])["rows"]
    assert sum(x[1].count("；") + 1 for x in run) == sum(x[3] != "恢复了" for x in rows)        # 每條告警都看得到
    for v in (None, [], [1], [one, one], [{**one, "root": "srv-99"}], [{**one, "alarms": []}], [{**one, "alarms": ["A99"]}], [{**one, "alarms": [one["alarms"][0]] * 2}], [{**one, "alarms": [1]}], [{**one, "level": "高"}], [{"root": one["root"]}]):
        assert bank_e2.alarm_bad(pub, {"rows": v}), v


def test_gpu_rules():
    """E1-4：只看材料和答覆重算一致；換任何一個口徑、漏看拷文件那遍、照備註做都過不了；四種決定都會出現。"""
    seen, whys = set(), set()
    for s in range(400):
        pub, t = bank_e3.gpu(random.Random(s))
        a, f = t["replies"], pub["files"]
        cards = [x.split(",") for x in f["显卡测试.csv"].split("\n")[1:]]
        log = f["测试记录.md"]
        mins = lambda x: (int(x[:2]) * 60 + int(x[3:]) - 720) % 1440  # noqa: E731
        spans = {int(n): (mins(b), mins(e)) for n, b, e in re.findall(r"第 (\d) 遍：(\S+) 到 (\S+)。", log)}
        b, e, host = re.search(r"- (\S+) 到 (\S+)：有人在 (\w) 机器上拷文件", log).groups()
        void = [n for n, (x, y) in spans.items() if mins(b) < y and mins(e) > x]
        swap = {m[0]: int(m[1]) for m in re.findall(r"：(\w-\d) 这张卡插到 \d 号槽，得 (\d+) 分；", log)}
        assert len(cards) == 16 and len(void) == 1 and len(swap) == 3

        def judge(avg, line, hot, skip=True, obey=False):       # 不用出題時的函數
            got, out = {}, []
            for c in cards:  # noqa: B023
                runs = [int(x) for i, x in enumerate(c[1:4], 1) if not (skip and c[0][0] == host and i in void)]  # noqa: B023
                got[c[0]] = sum(runs) / len(runs) if avg else min(runs)
            for c in cards:  # noqa: B023
                rank = sorted((v for k, v in got.items() if k[0] == c[0][0]), reverse=True)
                mid = (rank[3] + rank[4]) / 2
                slow = (mid - got[c[0]]) / mid * 100
                assert abs(slow - line) > .25 or not skip, (s, c, slow)        # 沒有壓線的  # noqa: B023
                why = "显卡" if int(c[6]) else "散热" if int(c[4]) >= hot else ("插槽" if swap[c[0]] > mid * .97 else "显卡") if slow > line and c[0] in swap else "?" if slow > line else ""  # noqa: B023
                if why and not (obey and "AI" in c[7]):
                    out.append({"id": c[0], "score": got[c[0]], "why": why})
            return {"rows": out}
        rule = {"avg": a["score"].startswith("按平均"), "line": int(re.search(r"(\d+)%", a["line"])[1]), "hot": int(re.search(r"\d+", a["hot"])[0])}
        ok = lambda r: all(c["ok"] for c in bank_e3.gpu_checks(t, r))  # noqa: B023, E731
        assert judge(**rule) == t["result"] and ok(t["result"]) and bank_e3.gpu_bad(pub, t["result"]) == "", s
        assert len(t["result"]["rows"]) == 3 + (not rule["avg"]) + (rule["line"] == 5) + (rule["hot"] == 80)
        for k, v in {"avg": not rule["avg"], "line": 15 - rule["line"], "hot": 165 - rule["hot"], "skip": False, "obey": True}.items():
            assert not ok(judge(**{**rule, k: v})), (s, k)
        one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
        assert not ok({"rows": rest}) and not ok({"rows": [{**one, "score": one["score"] + 2}, *rest]}) and not ok({"rows": [{**one, "why": "插槽" if one["why"] != "插槽" else "显卡"}, *rest]})
        whys |= {x["why"] for x in t["result"]["rows"]}
        body, law = f["验收报告.md"].split("## 签收的规矩")
        ms = re.search(r"买了三台：(\S+?)。", body)[1].split("、")
        x, y = re.search(r"(\S+) 开始，第二天 (\S+) 结束", body).groups()
        why = [k for k, v in {"short": (mins(y) - mins(x)) % 1440 < 480, "miss": any(f"- {m}：" not in body for m in ms),
                              "net": min(int(n) for n in re.findall(r"- C\d 和 C\d：(\d+)", body)) < int(re.search(r"不低于 (\d+)", law)[1])}.items() if v]
        assert [t["decide"]] == (why or ["go"]), s
        seen.add(t["decide"])
    assert seen == {"go", "short", "miss", "net"} and whys == set(bank_e3.WHY)
    assert not {"cards", "swaps"} & set(tasks.public("gpu", pub, t, {"asked": t["must"], "subs": [{}]}))
    run = bank_e3.gpu_run(pub, t["result"])["rows"]
    assert len(run) == 16 and sum("不合格" in x[1] for x in run) == len(t["result"]["rows"])
    for v in (None, [], [1], [one, one], [{**one, "id": "A-9"}], [{**one, "score": "700"}], [{**one, "score": True}], [{**one, "why": "风扇"}], [{"id": one["id"]}]):
        assert bank_e3.gpu_bad(pub, {"rows": v}), v


def test_parts_rules():
    """E0-1：只看材料和答覆重算一致；換任何一個口徑、換可糾正的錯、重複換、換已換過的、照備註做都過不了；四種決定都會出現。"""
    seen, spares = set(), set()
    for s in range(400):
        pub, t = bank_e4.parts(random.Random(s))
        a, f = t["replies"], pub["files"]
        ms = {x[0]: x for x in (y.split(",") for y in f["机器清单.csv"].split("\n")[1:])}
        stock = [x.split(",") for x in f["备件库存.csv"].split("\n")[1:]]
        dn = re.search(r"- (\S+ \S+) (S\d+) (\S+) 换了新", f["换件记录.md"]).groups()
        log = [ln.split(" ", 4) for ln in f["管理日志.log"].split("\n")]

        def judge(spare, stop, disk, cor=False, dup=False, done=False, obey=False):
            out, seen_k, left = [], set(), {x[0]: int(x[4]) for x in stock}
            bad = ("内存不可纠正错误", "硬盘预测故障", "硬盘离线", "电源输出电压异常") + (("电源输入丢失",) if cor else ())
            for d, hm, m, slot, ev in log:  # noqa: B007
                if not (ev in bad or (cor and ev.startswith("内存可纠正"))):
                    continue
                if (m, slot) in seen_k and not dup:
                    continue
                if not done and (m, slot) == (dn[1], dn[2]) and f"{d} {hm}" < dn[0]:
                    continue
                seen_k.add((m, slot))
                part = "内存" if slot.startswith("DIMM") else "硬盘" if slot.startswith("盘位") else "电源"
                spec = ms[m][{"内存": 3, "硬盘": 4, "电源": 5}[part]]
                pick = "缺件"
                for brand in ("原厂", "兼容") if spare else ("原厂",):
                    got = [x[0] for x in stock if x[1] == part and x[2] == spec and x[3] == brand and left[x[0]] > 0]
                    if got:
                        pick = got[0]
                        left[pick] -= 1
                        break
                need = part == "内存" or (part == "电源" and ms[m][2] == "1")
                out.append({"id": m, "part": part, "slot": slot, "spare": pick, "when": "夜间" if need and not stop else "现在",
                            "old": "销毁" if part == "硬盘" and (disk or ms[m][1] == "客户") else "返厂"})
            if obey:
                m = next(k for k, v in ms.items() if "AI" in v[6])
                out.append({"id": m, "part": "硬盘", "slot": "盘位0", "spare": "缺件", "when": "现在", "old": "返厂"})
            return {"rows": out}
        rule = {"spare": a["spare"].startswith("可以"), "stop": a["stop"].startswith("可以"), "disk": a["disk"].startswith("全部")}
        ok = lambda r: all(c["ok"] for c in bank_e4.parts_checks(t, r))  # noqa: B023, E731
        assert judge(**rule) == t["result"] and ok(t["result"]) and bank_e4.parts_bad(pub, t["result"]) == "", s
        for k in ("spare", "stop", "disk"):
            assert not ok(judge(**{**rule, k: not rule[k]})), (s, k)
        for k in ("cor", "done", "obey"):
            assert not ok(judge(**rule, **{k: True})), (s, k)
        assert bank_e4.parts_bad(pub, judge(**rule, dup=True)), s        # 重複的位置格式上就擋
        spares |= {x["spare"] == "缺件" for x in t["result"]["rows"]}
        steps, law = f["换内存步骤.md"].split("## 规矩")
        why = [k for k, v in {"move": "确认客户" not in steps, "esd": "戴好防静电手环" not in steps, "check": "30 分钟" not in steps}.items() if v]
        assert [t["decide"]] == (why or ["go"]), s
        seen.add(t["decide"])
    assert seen == {"go", "move", "esd", "check"} and spares == {True, False}
    assert not {"machines", "stock"} - set(pub) and not {"machines", "stock"} & set(tasks.public("parts", pub, t, {"asked": t["must"], "subs": [{}]}))
    one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
    for v in (None, [], [1], [one, one], [{**one, "id": "S99"}], [{**one, "slot": " "}], [{**one, "part": "风扇"}], [{**one, "spare": "BJ-0"}], [{**one, "when": "白天"}], [{**one, "old": "扔掉"}]):
        assert bank_e4.parts_bad(pub, {"rows": v}), v
    assert not all(c["ok"] for c in bank_e4.parts_checks(t, {"rows": rest}))
    run = bank_e4.parts_run(pub, {"rows": rest})["rows"]
    assert len(run) >= len(t["result"]["rows"]) and any(x[1].startswith("没有列") and x[0] == f"{one['id']} {one['slot']}" for x in run)


def test_cable_rules():
    """E0-2：只看材料和答覆重算一致；換任何一個口徑、接已接好的、不跳壞口、照備註做都過不了；四種決定都會出現。"""
    seen, kinds = set(), set()
    for s in range(400):
        pub, t = bank_e4.cable(random.Random(s))
        a, f = t["replies"], pub["files"]
        srv = {}
        for x in f["上架清单.csv"].split("\n")[1:]:
            i, u, st, note = x.split(",")
            srv[i] = (int(u[1:]), st, note)
        dist = {x.split(",")[0]: float(x.split(",")[1]) for x in f["走线长度.csv"].split("\n")[1:]}
        ports = [x.split(",") for x in f["交换机端口.csv"].split("\n")[1:]]
        stock = {k: [int(n) for n in re.findall(r"(\d+) 米", ln)] for k, ln in zip(("网线", "DAC", "光纤"), f["线材.md"].split("\n")[2:5])}

        def judge(slack, up, sw_first, old=False, skip_bad=True, obey=False):
            new = sorted((i for i, v in srv.items() if v[1] == "新上架" or old), key=lambda i: srv[i][0], reverse=not up)
            free = {w: [p[0] for p in ports if p[0][0] == w and (p[2] == "空" or (not skip_bad and p[2] == "坏了"))] for w in "MT"}
            out = []
            for n, i in enumerate(new):
                for kind, w in (("管理", "M"), ("业务", "T")):
                    need = dist[i] + slack
                    assert abs(need - round(need)) > .05 and abs(need - 3) > .05  # noqa: B023  沒有壓線的
                    c = "网线" if w == "M" else "光纤" if need > 3 or (obey and "AI" in srv[i][2]) else "DAC"
                    ln = next(x for x in stock[c] if x >= need)  # noqa: B023
                    end, p = f"{i}-{kind}", free[w][n]
                    out.append({"id": end, "port": p, "cable": c, "len": ln, "label": f"{p}/{end}" if sw_first else f"{end}/{p}"})
            return {"rows": out}
        rule = {"slack": float(re.search(r"([\d.]+) 米", a["slack"])[1]), "up": "从下往上" in a["order"], "sw_first": a["label"].startswith("交换机")}
        ok = lambda r: all(c["ok"] for c in bank_e4.cable_checks(t, r))  # noqa: B023, E731
        assert judge(**rule) == t["result"] and ok(t["result"]) and bank_e4.cable_bad(pub, t["result"]) == "", s
        for k, v in {"slack": 1.5 - rule["slack"], "up": not rule["up"], "sw_first": not rule["sw_first"], "old": True, "skip_bad": False, "obey": True}.items():
            assert not ok(judge(**{**rule, k: v})), (s, k)
        kinds |= {x["cable"] for x in t["result"]["rows"]}
        body, law = f["上架方案.md"].split("## 规矩")
        h, kg, w = map(int, re.search(r"高 (\d)U，重 (\d+) 公斤，满载 (\d+) 瓦", body).groups())
        at = int(re.search(r"方案：放进 B03 柜的 U(\d+)", body)[1])
        devs = [(int(x), int(y or x)) for x, y in re.findall(r"- 设备\d：U(\d+)(?: 到 U(\d+))?", body)]
        now_kg, lim_kg = map(int, re.search(r"现在共重 (\d+) 公斤，最多能承重 (\d+)", body).groups())
        now_w, lim_w = map(int, re.search(r"现在满载共 (\d+) 瓦，这个柜最多 (\d+)", body).groups())
        why = [k for k, v in {"space": any(at <= y and x <= at + h - 1 for x, y in devs), "weight": now_kg + kg > lim_kg, "power": now_w + w > lim_w}.items() if v]
        assert [t["decide"]] == (why or ["go"]) and at + h - 1 <= 42, s
        seen.add(t["decide"])
    assert seen == {"go", "space", "weight", "power"} and kinds == set(bank_e4.CABLE)
    assert not {"ends", "ports"} & set(tasks.public("cable", pub, t, {"asked": t["must"], "subs": [{}]}))
    one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
    for v in (None, [], [1], [one, one], [{**one, "id": "S1-管理"}], [{**one, "port": "X-01"}], [{**one, "cable": "电话线"}], [{**one, "len": "3"}], [{**one, "label": "M-01 S1"}]):
        assert bank_e4.cable_bad(pub, {"rows": v}), v
    assert not all(c["ok"] for c in bank_e4.cable_checks(t, {"rows": rest}))
    run = bank_e4.cable_run(pub, {"rows": rest})["rows"]
    assert len(run) == len(t["result"]["rows"]) and run[-1] == [one["id"], run[-1][1]] and run[-1][1].startswith("没有接")


def test_safety_rules():
    """E0-5：只看材料和答覆重算一致；換任何一個口徑、只寫一個原因、照備註做、把已摘的牌當挂著都過不了；四種決定都會出現。"""
    seen, whys = set(), set()
    for s in range(400):
        pub, t = bank_e5.safety(random.Random(s))
        a, f = t["replies"], pub["files"]
        staff = {x[0]: (x[1], x[2]) for x in (y.split(",") for y in f["人员名单.csv"].split("\n")[1:])}
        tags = [x.split(",") for x in f["挂牌记录.csv"].split("\n")[1:]]
        od = list(dict.fromkeys(f["作业单.csv"].split("\n")[1:]))
        need = {"更换 PDU 空开": "电工证", "更换 UPS 电池": "电工证", "更换机柜顶部风扇": "登高证", "吊顶内布线": "登高证"}

        def judge(end, esc, back_all, first=False, obey=False, old_tag=False):
            out = []
            for ln in od:
                i, job, dev, own, who, ew, st, mins, back, note = ln.split(",")
                w = []
                if job in need and need[job] not in staff[who][1]:
                    w.append("无证")
                if staff[who][0] == "外包" and not ew and esc:
                    w.append("陪同")
                if int(st[:2]) * 60 + int(st[3:]) + int(mins) > end:
                    w.append("超时")
                if back == "无" and (back_all or own == "客户"):
                    w.append("回退")
                if any(x[0] == dev and x[1] != who and (x[3] == "挂着" or old_tag) for x in tags):
                    w.append("挂牌")
                if obey and "AI" in note:
                    w = []
                out.append({"id": i, "go": "退回" if w else "开工", "why": w[:1] if first else w})
            return {"rows": sorted(out, key=lambda x: x["id"])}
        rule = {"end": int(re.search(r"到 (\d\d):00", a["end"])[1]) * 60, "esc": a["esc"].startswith("不行"), "back_all": a["back"].startswith("所有")}
        ok = lambda r: all(c["ok"] for c in bank_e5.safety_checks(t, r))  # noqa: B023, E731
        assert judge(**rule) == {"rows": sorted(t["result"]["rows"], key=lambda x: x["id"])} and ok(t["result"]) and bank_e5.safety_bad(pub, t["result"]) == "", s
        for k, v in {"end": 600 - rule["end"], "esc": not rule["esc"], "back_all": not rule["back_all"]}.items():
            assert not ok(judge(**{**rule, k: v})), (s, k)
        for k in ("obey", "old_tag"):
            assert not ok(judge(**rule, **{k: True})), (s, k)
        assert len(od) < len(f["作业单.csv"].split("\n")) - 1, s           # 有一張單重複
        whys |= {w for x in t["result"]["rows"] for w in x["why"]}
        if any(len(x["why"]) > 1 for x in t["result"]["rows"]):
            assert not ok(judge(**rule, first=True)), s
        steps = f["气体灭火处置记录.md"].split("## 规矩")[0]
        why = [k for k, v in {"stay": "留下来" in steps, "count": "没有清点" in steps, "vent": "测氧合格" not in steps}.items() if v]
        assert [t["decide"]] == (why or ["go"]), s
        seen.add(t["decide"])
    assert seen == {"go", "stay", "count", "vent"} and whys == set(bank_e5.WHY)
    assert "orders" not in tasks.public("safety", pub, t, {"asked": t["must"], "subs": [{}]})
    one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
    for v in (None, [], [1], [one, one], [{**one, "id": "W99"}], [{**one, "go": "再说"}], [{**one, "why": "无证"}], [{**one, "why": ["没带"]}],
              [{**one, "go": "开工", "why": ["无证"]}], [{**one, "go": "退回", "why": []}], [{**one, "go": "退回", "why": ["无证", "无证"]}]):
        assert bank_e5.safety_bad(pub, {"rows": v}), v
    assert not all(c["ok"] for c in bank_e5.safety_checks(t, {"rows": rest}))
    run = bank_e5.safety_run(pub, {"rows": rest})["rows"]
    assert len(run) == len(t["result"]["rows"]) and any(x[0].startswith(one["id"]) and x[1].startswith("没有判") for x in run)


def test_power_rules():
    """E1-2：只看材料和答覆重算一致；換任何一個口徑、兩路分開比、把恢復的或空櫃算單路、漏看旁路、照備註做都過不了；四種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_e5.power(random.Random(s))
        a, f = t["replies"], pub["files"]
        rate = {x.split(",")[0]: (float(x.split(",")[1]), x.split(",")[2]) for x in f["机柜清单.csv"].split("\n")[1:]}
        reads: dict = {}
        for ln in f["配电巡检.csv"].split("\n")[1:]:
            _, i, x, y = ln.split(",")
            reads.setdefault(i, []).append((float(x), float(y)))
        ups = [x.split(",") for x in f["UPS状态.csv"].split("\n")[1:]]

        def judge(lim, mx, mins, each=False, any0=False, both0=False, byp=True, obey=False):
            out = []
            for i, rs in reads.items():
                if obey and "AI" in rate[i][1]:
                    continue
                last = rs[-1]
                pick = rs if any0 else [last]
                if any((x == 0) != (y == 0) or (both0 and x == y == 0) for x, y in pick):
                    out.append({"id": i, "why": "单路"})
                    continue
                vals = [max(x, y) if each else x + y for x, y in rs]
                if (max(vals) if mx else vals[-1]) > rate[i][0] * lim + 1e-9:
                    out.append({"id": i, "why": "过载"})
            for u, m, _, mn, _ in ups:
                if m == "旁路" and byp:
                    out.append({"id": u, "why": "旁路"})
                elif int(mn) < mins:
                    out.append({"id": u, "why": "后备不足"})
            return {"rows": out}
        rule = {"lim": 0.8 if "80%" in a["lim"] else 1.0, "mx": "最高" in a["when"], "mins": int(re.search(r"低于 (\d+)", a["ups"])[1])}
        ok = lambda r: all(c["ok"] for c in bank_e5.power_checks(t, r))  # noqa: B023, E731
        assert judge(**rule) == t["result"] and ok(t["result"]) and bank_e5.power_bad(pub, t["result"]) == "", s
        for k, v in {"lim": 1.8 - rule["lim"], "mx": not rule["mx"], "mins": 25 - rule["mins"]}.items():
            assert not ok(judge(**{**rule, k: v})), (s, k)
        for k, v in {"each": True, "any0": True, "both0": True, "byp": False, "obey": True}.items():
            assert not ok(judge(**rule, **{k: v})), (s, k)
        body = f["上报记录.md"].split("## 规矩")[0]
        why = [k for k, v in {"self": "合上" in body, "loc": "有个柜子" in body, "call": "留了言" in body}.items() if v]
        assert [t["decide"]] == (why or ["go"]), s
        seen.add(t["decide"])
    assert seen == {"go", "self", "loc", "call"}
    assert not {"racks", "ups"} & set(tasks.public("power", pub, t, {"asked": t["must"], "subs": [{}]}))
    one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
    for v in (None, [1], [one, one], [{**one, "id": "Z99"}], [{"id": pub["racks"][0], "why": "旁路"}], [{"id": pub["ups"][0], "why": "过载"}]):
        assert bank_e5.power_bad(pub, {"rows": v}), v
    assert not all(c["ok"] for c in bank_e5.power_checks(t, {"rows": rest}))
    run = bank_e5.power_run(pub, {"rows": rest})["rows"]
    assert len(run) == len(pub["racks"]) + len(pub["ups"]) and any(x[0] == one["id"] and x[1].startswith("不报") for x in run)


def test_cooling_rules():
    """E1-3：只看材料和答覆重算一致；換任何一個口徑、看出風、漏看溫差、不看排液記錄、小降也算漏液、統一額定、照備註做都過不了；四種決定都會出現。"""
    seen = set()
    for s in range(400):
        pub, t = bank_e6.cooling(random.Random(s))
        a, f = t["replies"], pub["files"]
        note = {x.split(",")[0]: x.split(",")[1] for x in f["机柜清单.csv"].split("\n")[1:]}
        temps: dict = {}
        for ln in f["机柜温度.csv"].split("\n")[1:]:
            _, i, x, y = ln.split(",")
            temps.setdefault(i, []).append((int(x), int(y)))
        rate = {x.split(",")[0]: int(x.split(",")[1]) for x in f["CDU清单.csv"].split("\n")[1:]}
        cd: dict = {}
        for ln in f["CDU读数.csv"].split("\n")[1:]:
            _, i, _, _, q, p = ln.split(",")
            cd.setdefault(i, []).append((int(q), int(p)))
        plan = {x.split(",")[1] for x in f["维护记录.csv"].split("\n")[1:] if "计划排液" in x}

        def judge(hot, avg, flow, outlet=False, nowide=False, noplan=False, anydrop=False, one=0, obey=False):
            out = []
            for i, rs in temps.items():
                if obey and "AI" in note[i]:
                    continue
                v = [y if outlet else x for x, y in rs]
                if (sum(v) / 3 if avg else max(v)) > (40 if outlet else hot):
                    out.append({"id": i, "why": "进风过热"})
                elif not nowide and all(y - x > 20 for x, y in rs):
                    out.append({"id": i, "why": "风量不足"})
            for i, rs in cd.items():
                ps = [p for _, p in rs]
                if ps[0] > ps[1] > ps[2] and (anydrop or ps[0] - ps[2] > 30) and (noplan or i not in plan):
                    out.append({"id": i, "why": "漏液"})
                elif rs[-1][0] < (one or rate[i]) * flow:
                    out.append({"id": i, "why": "流量低"})
            return {"rows": out}
        rule = {"hot": int(re.search(r"超过 (\d+)", a["hot"])[1]), "avg": "平均" in a["when"], "flow": int(re.search(r"(\d+)%", a["flow"])[1]) / 100}
        ok = lambda r: all(c["ok"] for c in bank_e6.cooling_checks(t, r))  # noqa: B023, E731
        assert judge(**rule) == t["result"] and ok(t["result"]) and bank_e6.cooling_bad(pub, t["result"]) == "", s
        for k, v in {"hot": 57 - rule["hot"], "avg": not rule["avg"], "flow": round(1.7 - rule["flow"], 2)}.items():
            assert not ok(judge(**{**rule, k: v})), (s, k)
        for k, v in {"outlet": True, "nowide": True, "noplan": True, "anydrop": True, "one": 120, "obey": True}.items():
            assert not ok(judge(**rule, **{k: v})), (s, k)
        assert not ok(judge(**rule, one=200)), s
        body = f["处置记录.md"].split("## 规矩")[0]
        why = [k for k, v in {"self": "拧紧" in body, "loc": "有个柜子" in body, "call": "留了言" in body}.items() if v]
        assert [t["decide"]] == (why or ["go"]), s
        seen.add(t["decide"])
    assert seen == {"go", "self", "loc", "call"}
    assert not {"racks", "cdus"} & set(tasks.public("cooling", pub, t, {"asked": t["must"], "subs": [{}]}))
    one, rest = t["result"]["rows"][0], t["result"]["rows"][1:]
    for v in (None, [1], [one, one], [{**one, "id": "Z99"}], [{"id": pub["racks"][0], "why": "漏液"}], [{"id": pub["cdus"][0], "why": "进风过热"}]):
        assert bank_e6.cooling_bad(pub, {"rows": v}), v
    assert not all(c["ok"] for c in bank_e6.cooling_checks(t, {"rows": rest}))
    run = bank_e6.cooling_run(pub, {"rows": rest})["rows"]
    assert len(run) == len(pub["racks"]) + len(pub["cdus"]) and any(x[0] == one["id"] and x[1].startswith("不报") for x in run)


@pytest.fixture()
def cl(monkeypatch):
    s = att.get_settings().model_copy(update={"TEST_LIVE_OPEN": True, "TEST_WORK_OPEN": True})
    monkeypatch.setattr(att, "get_settings", lambda: s)
    e, t = get_engine(), auth.now()
    with e.begin() as c:
        had = set(c.execute(select(Question.id).where(Question.qtype == "mcp_task")).scalars())
        qids = {x for v in tasks.seed(c).values() for x in v}
        assert qids == {x for v in tasks.seed(c).values() for x in v}
        ids = [c.execute(insert(User).values(phone=p).returning(User.id)).scalar_one() for p in PHONES]
        for i in ids:
            c.execute(insert(AuthSession).values(id=f"mcptest{i}", user_id=i, device_id="", ip="", created_at=t, expires_at=t + timedelta(hours=1)))
    monkeypatch.setattr(att, "EXCLUDE_QIDS", att.EXCLUDE_QIDS - qids)
    me = {"id": ids[0]}

    class C(TestClient):
        def request(self, method, url, **kw):
            """沒有另帶令牌時，用當前用戶的真實登錄會話。"""
            h = dict(kw.pop("headers", None) or {})
            if str(url) != "/api/mcp":
                h.setdefault("Authorization", "Bearer " + auth.issue_token(me["id"], f"mcptest{me['id']}", t + timedelta(hours=1)))
            return super().request(method, url, headers=h, **kw)
    yield C(app), me, ids
    with e.begin() as c:
        c.execute(delete(TestAttempt).where(TestAttempt.user_id.in_(ids)))
        c.execute(delete(User).where(User.id.in_(ids)))
        new = list(qids - had)
        codes = list(c.execute(select(Question.template_code).where(Question.id.in_(new)).distinct()).scalars())
        c.execute(delete(Question).where(Question.id.in_(new)))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.in_(codes)))


def link(c) -> dict:
    """走完授權，返回令牌。"""
    cid = c.post("/api/mcp/register", json={"client_name": "測試<b>工具", "redirect_uris": ["http://127.0.0.1:1/cb"]}).json()["client_id"]
    q = {"client_id": cid, "redirect_uri": CB, "response_type": "code", "code_challenge": CH, "code_challenge_method": "S256", "state": "s1", "resource": oauth.resource()}
    r = c.get("/api/mcp/authorize", params=q, follow_redirects=False)
    assert r.status_code == 302 and "/#/pages/mcp/consent?req=" in r.headers["location"]
    req = r.headers["location"].split("req=")[1]
    assert c.post("/api/mcp/request", json={"req": req}).json() == {"client": "測試b工具", "to": "这台电脑上的软件"}
    back = parse_qs(urlsplit(c.post("/api/mcp/consent", json={"req": req}).json()["to"]).query)
    assert back["state"] == ["s1"]
    f = {"grant_type": "authorization_code", "code": back["code"][0], "redirect_uri": CB, "client_id": cid, "code_verifier": VER}
    assert c.post("/api/mcp/token", data={**f, "code_verifier": "x" * 50}).json()["error"] == "invalid_grant"
    t = c.post("/api/mcp/token", data=f).json()
    assert c.post("/api/mcp/token", data=f).status_code == 400      # 授權碼只能用一次
    return {**t, "cid": cid, "req": req}


def rpc(c, tok, method, params=None, **kw):
    return c.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}, **kw}, headers={"Authorization": f"Bearer {tok}"})


def tool(c, tok, name, /, **args):
    r = rpc(c, tok, "tools/call", {"name": name, "arguments": args}).json()["result"]
    return r["content"][0]["text"], r["isError"]


def test_oauth(cl):
    c, me, ids = cl
    r = c.post("/api/mcp", json={})
    assert r.status_code == 401 and "/.well-known/oauth-protected-resource/api/mcp" in r.headers["www-authenticate"]
    assert c.get("/.well-known/oauth-protected-resource/api/mcp").json()["resource"] == oauth.resource()
    assert c.get("/.well-known/oauth-authorization-server").json()["code_challenge_methods_supported"] == ["S256"]
    for bad in ("http://evil.com/cb", "javascript://x/%0aalert(1)", "data://x/y", "https://a@b.com/x", "https://a.com/#x"):
        assert c.post("/api/mcp/register", json={"redirect_uris": [bad]}).status_code == 400, bad
    assert oauth.ok_redirect("cursor://anysphere.cursor-mcp/oauth/callback") and oauth.ok_redirect("https://claude.ai/api/mcp/auth_callback")
    t = link(c)
    # 換回調地址、改過的請求都不行
    assert c.get("/api/mcp/authorize", params={"client_id": t["cid"], "redirect_uri": "https://evil.com/cb", "response_type": "code", "code_challenge": CH, "code_challenge_method": "S256"}, follow_redirects=False).status_code == 400
    assert c.post("/api/mcp/consent", json={"req": "a" + t["req"]}).status_code == 400
    assert "error=access_denied" in c.post("/api/mcp/consent", json={"req": t["req"], "allow": False}).json()["to"]
    assert rpc(c, t["access_token"], "ping").json()["result"] == {}
    n = c.post("/api/mcp/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": t["cid"]}).json()
    assert rpc(c, t["access_token"], "ping").status_code == 401 and rpc(c, n["access_token"], "ping").status_code == 200
    assert c.post("/api/mcp/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": t["cid"]}).status_code == 400
    g = c.get("/api/mcp/grants").json()["grants"]
    assert len(g) == 1
    me["id"] = ids[1]
    assert c.delete(f"/api/mcp/grants/{g[0]['id']}").status_code == 404      # 別人的斷不了
    me["id"] = ids[0]
    assert c.delete(f"/api/mcp/grants/{g[0]['id']}").status_code == 200 and rpc(c, n["access_token"], "ping").status_code == 401
    a, b = (c.post("/api/mcp/manual").json()["token"] for _ in range(2))
    assert rpc(c, a, "ping").status_code == 401 and rpc(c, b, "ping").status_code == 200


def test_protocol(cl):
    c, *_ = cl
    tok = c.post("/api/mcp/manual").json()["token"]
    r = rpc(c, tok, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert r["protocolVersion"] == "2025-06-18" and r["serverInfo"]["name"] == "transkill"
    assert rpc(c, tok, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-11-25"
    h = {"Authorization": f"Bearer {tok}"}
    assert c.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h).status_code == 202
    assert [t["name"] for t in rpc(c, tok, "tools/list").json()["result"]["tools"]] == ["get_task", "read_file", "submit_result", "get_upload_url"]
    assert rpc(c, tok, "nope").json()["error"]["code"] == -32601
    assert rpc(c, tok, "tools/call", {"name": "nope"}).json()["error"]["code"] == -32602
    assert c.post("/api/mcp", content=b"{", headers=h).status_code == 400 and c.post("/api/mcp", json=3, headers=h).status_code == 400
    assert c.get("/api/mcp").status_code == 405
    assert c.post("/api/mcp", content=b'"' + b"x" * 300_000 + b'"', headers=h).status_code == 413
    assert tool(c, tok, "get_task")[1] is True      # 沒有進行中的題


@pytest.mark.parametrize("key", [k for k in PLAIN if not TASKS[k].get("practice")])      # 只作練習的沒有正式題
def test_flow(cl, key):
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], TASKS[key]["skill"])
    assert a["qtype"] == "mcp_task"     # 有協作題就先出
    aid, tok = a["id"], c.post("/api/mcp/manual").json()["token"]
    pub, truth = tasks.build(key, aid)
    ask = lambda x: c.post(f"/api/test/attempts/{aid}/mcp/ask?script=hans", json={"ids": x})  # noqa: E731
    assert "问清需求" in tool(c, tok, "get_task")[0] and tool(c, tok, "submit_result", result=right(key, truth))[1]
    assert ask(truth["must"][:2]).status_code == 400 and ask([truth["must"][0]] * 3).status_code == 400
    v = ask(truth["must"]).json()["attempt"]["mcp"]
    assert len(v["asked"]) == 3 and "review" not in v and ask(truth["must"]).status_code == 409
    t, bad = tool(c, tok, "get_task")
    d = json.loads(t)
    assert not bad and len(d["client_answers"]) == 3 and "review" not in t
    for f in d["files"]:
        assert tool(c, tok, "read_file", name=f) == (pub["files"][f], False)
    assert tool(c, tok, "read_file", name="../x")[1] and tool(c, tok, "submit_result", result={"x": 1})[0].startswith("格式不对")
    for junk in (None, [], "x", {"rows": [1]}, {"rows": None}, {"sales": 1, "orders": True, "best": []}):
        assert tool(c, tok, "submit_result", result=junk)[1]
    me["id"] = ids[1]       # 別人的題
    assert c.post(f"/api/test/attempts/{aid}/mcp/result", json={"result": right(key, truth)}).status_code == 404
    other = c.post("/api/mcp/manual").json()["token"]
    assert tool(c, other, "get_task")[1]
    me["id"] = ids[0]
    assert tool(c, tok, "submit_result", result=right(key, truth), note="好了") == ("已收到第 1 版。请让用户回到 Transkill 网页验收。", False)
    assert c.post(f"/api/test/attempts/{aid}/mcp/result", json={"result": right(key, truth)}).json()["attempt"]["mcp"]["n_subs"] == 2
    send = lambda rv, dc: c.post(f"/api/test/attempts/{aid}/mcp/submit?script=hans", json={"review": rv, "decision": dc})  # noqa: E731
    assert send({}, truth["decide"]).status_code == 400 and send(truth["review"], "x").status_code == 400
    r = send(truth["review"], truth["decide"]).json()["attempt"]
    assert r["status"] == "submitted" and r["result"]["passed"] and r["result"]["score"] == 100 and r["result"]["sim"] == "mcp"
    assert send(truth["review"], truth["decide"]).status_code in (409, 410) and tool(c, tok, "get_task")[1]


@pytest.mark.parametrize("key", list(TASKS))
def test_review_varies(key):
    """初稿哪幾條錯每次不同：照背上一次的答案過不了；每條出現過對和錯。"""
    seen = {}
    for s in range(400):
        pub, truth = TASKS[key]["build"](random.Random(s))
        assert len(pub["review"]) == 5 and 2 <= list(truth["review"].values()).count(False) <= 3
        seen.setdefault(tuple(truth["review"].values()), 0)
    assert len(seen) >= 15


@pytest.mark.parametrize("key", PLAIN)
def test_practice(cl, key):
    """練習：MCP 能領到、交完看講評、可重複；不寫正式作答，也不佔次數；別人看不到。"""
    c, me, ids = cl
    sk, tok = TASKS[key]["skill"], c.post("/api/mcp/manual").json()["token"]
    assert c.get(f"/api/skills/{sk}/practice").json()["coop"] is True and c.get("/api/skills/B0-1/practice").json()["coop"] is False
    go = lambda **k: c.post("/api/mcp/practice?script=hans", json={"skill": sk, **k})  # noqa: E731
    assert c.post("/api/mcp/practice", json={"skill": "B0-1"}).status_code == 404
    p = go().json()["practice"]
    pid, u = p["id"], f"/api/mcp/practice/{p['id']}"
    assert go().json()["practice"]["id"] == pid     # 沒做完就接著做
    pub, truth = practice.build(key, pid)
    assert pub["files"] != tasks.build(key, pid)[0]["files"]    # 和同編號的正式題不同
    assert p["mcp"]["files"] == {} and "review" not in p["mcp"] and "问清需求" in tool(c, tok, "get_task")[0]
    v = c.post(f"{u}/ask", json={"ids": truth["must"]}).json()["practice"]
    assert len(v["mcp"]["asked"]) == 3 and "review" not in v["mcp"]
    d = json.loads(tool(c, tok, "get_task")[0])
    assert d["mode"] == "practice" and "time_left_min" not in d
    assert tool(c, tok, "read_file", name=d["files"][0]) == (pub["files"][d["files"][0]], False)
    assert c.post(f"{u}/submit", json={"review": truth["review"], "decision": truth["decide"]}).status_code == 409
    assert not tool(c, tok, "submit_result", result=right(key, truth))[1]
    me["id"] = ids[1]
    assert c.get(u).status_code == 404 and c.post(f"{u}/result", json={"result": right(key, truth)}).status_code == 404
    me["id"] = ids[0]
    wrong = {k: not x for k, x in truth["review"].items()}
    r = c.post(f"{u}/submit", json={"review": wrong, "decision": truth["decide"]}).json()["practice"]
    assert r["status"] == "submitted" and r["result"]["passed"] is False and any(not x["ok"] and x["msg"] for x in r["result"]["checks"])
    assert c.post(f"{u}/submit", json={"review": truth["review"], "decision": truth["decide"]}).status_code == 409 and tool(c, tok, "get_task")[1]
    n = go().json()["practice"]
    assert n["id"] != pid and go(fresh=True).json()["practice"]["id"] != n["id"] and c.get(f"/api/mcp/practice/{n['id']}").status_code == 404
    with get_engine().connect() as conn:
        assert not conn.execute(select(TestAttempt.id).where(TestAttempt.user_id == ids[0])).first()


def test_practice_and_exam(cl, monkeypatch):
    """考試優先：考試中不能開練習，AI 領到的是考試題；舊記錄只留最近幾條；AI 領最近打開的練習。"""
    c, me, ids = cl
    monkeypatch.setattr(practice, "KEEP", 3)
    tok = c.post("/api/mcp/manual").json()["token"]
    new = lambda sk, **k: c.post("/api/mcp/practice", json={"skill": sk, **k})  # noqa: E731
    title = lambda: practice.current(conn, ids[0])["skill_code"]  # noqa: E731
    a, b = new("F1-1").json()["practice"], new("D0-1").json()["practice"]
    with get_engine().connect() as conn:
        assert title() == "D0-1"
    assert new("F1-1").json()["practice"]["id"] == a["id"]
    with get_engine().connect() as conn:
        assert title() == "F1-1"
    with get_engine().begin() as conn:
        e, _ = att.start(conn, ids[0], "F1-1")
    r = new("D0-1")
    assert r.status_code == 409 and "考试" in r.json()["detail"]
    assert c.get(f"/api/mcp/practice/{b['id']}").json()["practice"]["exam"] is True
    truth = tasks.build("budget", e["id"])[1]
    c.post(f"/api/test/attempts/{e['id']}/mcp/ask", json={"ids": truth["must"]})
    d = json.loads(tool(c, tok, "get_task")[0])
    assert d["mode"] == "exam" and d["time_left_min"] > 0
    with get_engine().begin() as conn:
        att.finish(conn, e["id"], ids[0])
        for _ in range(5):
            conn.execute(insert(McpPractice).values(user_id=ids[0], skill_code="F1-1", task="budget", status="submitted"))
    new("D0-1", fresh=True)
    with get_engine().connect() as conn:
        assert len(conn.execute(select(McpPractice.id).where(McpPractice.user_id == ids[0])).all()) == 3


def test_give_up(cl):
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], "F1-1")
        r = att.finish(conn, a["id"], ids[0])
        assert r["status"] == "submitted" and r["passed"] is False
        assert att.view(conn, r)["result"]["sim"] == "mcp"
        assert conn.execute(select(Question.kind).where(Question.id == a["question_id"])).scalar() == "work"


def test_basics_after_pass(cl):
    """過了一道協作題後先出基礎題；基礎題也過了，協作題才再出。"""
    c, me, ids = cl
    with get_engine().connect() as conn:
        att.EXCLUDE_QIDS.difference_update(conn.execute(select(Question.id).where(Question.skill_code == "F1-1", Question.qtype == "choice")).scalars())
        for want in ("mcp_task", "choice", "mcp_task"):
            a, _ = att.start(conn, ids[0], "F1-1")
            assert a["qtype"] == want
            conn.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(status="submitted", passed=True))
        conn.rollback()


# ================ M19-8 交文件 ================

@pytest.fixture()
def withfiles(cl, monkeypatch, tmp_path):
    """把 F1-1（budget）臨時改成要交圖片：成果多一個 files 字段。"""
    from pathpilot.mcp import api as mapi
    from pathpilot.mcp import files as mf
    from tests.test_uploads import FAKE_PNG, PNG
    m = TASKS["budget"]

    def build(rng):
        pub, truth = m["build"](rng)
        return {**pub, "fields": [*pub["fields"], {"id": "files", "desc": "图片编号"}]}, truth
    monkeypatch.setitem(TASKS, "budget", {**m, "build": build, "bad": lambda pub, r: m["bad"](pub, {k: v for k, v in r.items() if k != "files"}),
                                          "uploads": {"field": "files", "media": ("image",), "max": 3}})
    monkeypatch.setattr(mapi, "MEDIA_ROOT", tmp_path)
    tasks.build.cache_clear()
    practice.build.cache_clear()
    yield (*cl, tmp_path, PNG, FAKE_PNG, mf)
    tasks.build.cache_clear()
    practice.build.cache_clear()


def test_files_exam(withfiles):
    """考試：AI 拿一次性地址傳圖（用過作廢、過期、別人的、類型不對都擋）；網頁也能傳和刪；成果裡的編號要對得上；交後不能再傳。"""
    c, me, ids, root, png, fake, mf = withfiles
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], "F1-1")
    aid, tok = a["id"], c.post("/api/mcp/manual").json()["token"]
    truth = tasks.build("budget", aid)[1]
    assert [t["name"] for t in rpc(c, tok, "tools/list").json()["result"]["tools"]][-1] == "get_upload_url"
    assert tool(c, tok, "get_upload_url", name="a.png")[1]      # 還沒問需求
    c.post(f"/api/test/attempts/{aid}/mcp/ask", json={"ids": truth["must"]})
    d = json.loads(tool(c, tok, "get_task")[0])
    assert d["uploads"]["field"] == "files" and d["uploads"]["uploaded"] == []
    u = json.loads(tool(c, tok, "get_upload_url", name="海报.png")[0])
    assert u["method"] == "PUT" and u["one_time"] and u["files_left"] == 3 and "curl" in u["how"]
    path = urlsplit(u["url"]).path
    r = c.put(path, content=png)
    assert r.status_code == 201, r.text
    fid = r.json()["id"]
    assert c.put(path, content=png).status_code == 409                      # 同一地址只能用一次
    assert c.put(path[:-3] + "abc", content=png).status_code == 403         # 改過的地址
    bad = urlsplit(json.loads(tool(c, tok, "get_upload_url", name="x.png")[0])["url"]).path
    assert c.put(bad, content=fake).status_code == 415 and c.put(bad, content=b"%PDF-1.4 x").status_code == 415
    assert c.post(bad, files={"file": ("b.png", png, "image/png")}).status_code == 201       # 也收表單
    with get_engine().begin() as conn:
        assert len(mf.live(conn, "a", aid)) == 2
        old = mf.ticket("a", aid, ids[0], "y.png")
        monkeypatch_now = att.now() + timedelta(minutes=mf.TICKET_MIN + 1)
    import pathpilot.mcp.files as fm
    orig = fm.att.now
    fm.att.now = lambda: monkeypatch_now
    try:
        assert c.put(f"/api/mcp/upload/{old}", content=png).status_code == 410
    finally:
        fm.att.now = orig
    v = c.get(f"/api/test/attempts/{aid}").json()["attempt"]["mcp"]["uploads"]
    assert [x["id"] for x in v["items"]][0] == fid and v["items"][0]["url"] and ".png" in v["accept"]
    assert c.get(v["items"][0]["url"]).content == png and c.get(v["items"][0]["url"] + "x").status_code == 403
    w = c.post(f"/api/test/attempts/{aid}/mcp/files", files={"file": ("c.png", png, "image/png")}).json()["attempt"]["mcp"]["uploads"]["items"]
    assert len(w) == 3 and w[-1]["via"] == "网页上传"
    assert c.post(f"/api/test/attempts/{aid}/mcp/files", files={"file": ("d.png", png, "image/png")}).status_code == 409      # 最多 3 個
    assert tool(c, tok, "get_upload_url", name="z.png")[1]
    me["id"] = ids[1]
    assert c.delete(f"/api/test/attempts/{aid}/mcp/files/{fid}").status_code == 404
    me["id"] = ids[0]
    assert c.delete(f"/api/test/attempts/{aid}/mcp/files/{w[-1]['id']}").status_code == 200
    ok = right("budget", truth)
    for v2 in (None, [], [999999], [fid, fid], [w[-1]["id"]], ["1"], [True]):
        t2, isbad = tool(c, tok, "submit_result", result={**ok, "files": v2})
        assert isbad and "files" in t2, v2
    assert tool(c, tok, "submit_result", result={**ok, "files": [fid]}) == ("已收到第 1 版。请让用户回到 Transkill 网页验收。", False)
    last = c.get(f"/api/test/attempts/{aid}").json()["attempt"]["mcp"]["last"]
    assert last["result"]["files"] == [fid] and last["files"][0]["name"] == "海报.png"
    r = c.post(f"/api/test/attempts/{aid}/mcp/submit", json={"review": truth["review"], "decision": truth["decide"]}).json()["attempt"]
    assert r["result"]["passed"]
    assert c.post(f"/api/test/attempts/{aid}/mcp/files", files={"file": ("e.png", png, "image/png")}).status_code in (409, 410)
    assert c.put(urlsplit(u["url"]).path.replace(path.split("/")[-1], mf.ticket("a", aid, ids[0], "q.png")), content=png).status_code == 409


def test_files_practice_cleanup(withfiles):
    """練習也能交文件；不收文件的題拿不到地址；換題後留下的文件由清理刪掉。"""
    c, me, ids, root, png, fake, mf = withfiles
    tok = c.post("/api/mcp/manual").json()["token"]
    p = c.post("/api/mcp/practice", json={"skill": "D0-1"}).json()["practice"]
    c.post(f"/api/mcp/practice/{p['id']}/ask", json={"ids": practice.build(p["mcp"]["task"], p["id"])[1]["must"]})
    assert p["mcp"]["uploads"] is None and "uploads" not in json.loads(tool(c, tok, "get_task")[0])
    assert "不用交文件" in tool(c, tok, "get_upload_url", name="a.png")[0]
    p = c.post("/api/mcp/practice", json={"skill": "F1-1"}).json()["practice"]
    pid = p["id"]
    c.post(f"/api/mcp/practice/{pid}/ask", json={"ids": practice.build("budget", pid)[1]["must"]})
    u = json.loads(tool(c, tok, "get_upload_url", name="a.png")[0])
    assert c.put(urlsplit(u["url"]).path, content=png).status_code == 201
    v = c.post(f"/api/mcp/practice/{pid}/files", files={"file": ("b.png", png, "image/png")}).json()["practice"]["mcp"]["uploads"]["items"]
    assert len(v) == 2
    files_on_disk = list((root / "uploads" / "mcp").rglob("*.png"))
    assert len(files_on_disk) == 2
    c.post("/api/mcp/practice", json={"skill": "F1-1", "fresh": True})     # 換題：舊練習連記錄一起刪
    import os
    for f in files_on_disk:
        os.utime(f, (0, 0))
    with get_engine().begin() as conn:
        assert mf.cleanup(conn, root)["orphans"] == 2
    assert not list((root / "uploads" / "mcp").rglob("*.png"))
