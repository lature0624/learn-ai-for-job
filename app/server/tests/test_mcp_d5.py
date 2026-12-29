# 用途：D1-6、D1-7 協作題測試（2026-12-29）：只看材料和客戶答覆另外重算一遍要一致；結論都會出現；格式不對收不下；常見錯法過不了。
from __future__ import annotations

import random
import re

from pathpilot.mcp import bank_d5 as d
from pathpilot.mcp import tasks


def table(pub: dict, name: str) -> list[list[str]]:
    return [x.split(",") for x in pub["files"][name].split("\n")[1:]]


def passed(checks: list) -> bool:
    return all(x["ok"] for x in checks)


def common(key: str, pub: dict, t: dict) -> None:
    m = tasks.TASKS[key]
    assert not m["bad"](pub, t["result"]) and passed(m["checks"](t, t["result"])) and m["run"](pub, t["result"])["rows"]
    assert not any(t["replies"][k] in str(pub["files"]) for k in t["must"])
    out = tasks.public(key, pub, t, {"asked": t["must"], "subs": [{"result": t["result"]}]})
    assert not {"rule", "why", "must", "rows"} & set(out) and t["why"]["decide"] not in str(out)
    assert all(len(r) == len(table(pub, n)[0]) for n in pub["files"] if n.endswith(".csv") for r in table(pub, n))


def test_serve():
    seen = set()
    for s in range(400):
        pub, t = d.serve(random.Random(s))
        a, md = t["replies"], pub["files"]["说明.md"]
        n, k, w = int(re.search(r"(\d+) 个人", a["people"])[1]), int(re.search(r"(\d) 千字", a["size"])[1]), float(re.search(r"([\d.]+) 秒", a["wait"])[1])
        low, cap = int(re.search(r"至少答对 (\d+)", md)[1]), int(re.search(r"最多花 (\d+)", pub["brief"])[1])
        ms, bs = {x[0]: x for x in table(pub, "模型.csv")}, {x[0]: x for x in table(pub, "机器.csv")}
        need = {i: float(x[2]) + n * k * float(x[3]) + 2 for i, x in ms.items()}
        t5 = {(x[0], int(x[1]), int(x[2])): (float(x[4]), int(x[5])) for x in table(pub, "压测.csv")}
        ok = [(int(bs[b][4]), p) for p, m, b, _ in table(pub, "方案.csv")
              if bs[b][3] == "公司里" and ms[m][5] == "可以商用" and int(ms[m][4]) >= low and need[m] <= int(bs[b][1]) * int(bs[b][2]) and t5[p, n, k][0] <= w and t5[p, n, k][1] == 0]
        r = t["result"]
        assert {i: round(v, 2) for i, v in need.items()} == r["need"] and sorted(p for _, p in ok) == r["ok"] and r["pick"] == (min(ok)[1] if ok else ""), s
        assert t["decide"] == ("none" if not ok else "go" if min(ok)[0] <= cap else "over"), s
        common("serve", pub, t)
        seen.add(t["decide"])
    assert seen == {"go", "over", "none"}
    assert not passed(d.serve_checks(t, {**r, "need": {**r["need"], "M1": r["need"]["M1"] - 2}}))        # 忘了另外留的
    assert not passed(d.serve_checks(t, {**r, "ok": [p for p, *_ in table(pub, "方案.csv")]}))
    for bad in ({}, {**r, "need": {"M1": 1}}, {**r, "need": {**r["need"], "M1": True}}, {**r, "ok": ["P99"]}, {**r, "ok": ["P1", "P1"]}, {**r, "ok": [["P1"]]}, {**r, "pick": None}, {**r, "pick": "<b>"}):
        assert d.serve_bad(pub, bad)


def test_tune():
    seen = set()
    for s in range(400):
        pub, t = d.tune(random.Random(s))
        a, exam = t["replies"], pub["files"]["考题.md"]
        left = [x for x in table(pub, "对话.csv") if "555-" not in x[2] and "答错" not in x[5] and x[1] not in exam
                and (a["who"].startswith("我和") or x[3] == "店长") and (a["price"].startswith("要") or " 元" not in x[2])]
        if a["twice"].startswith("只留"):
            left = [x for x in left if x[4] == max(y[4] for y in left if y[1] == x[1])]
        log = [(float(x[2]), int(x[0])) for x in table(pub, "练习记录.csv")]
        assert sorted(x[0] for x in left) == t["result"]["use"] and min(log)[1] == t["result"]["step"] and len({v for v, _ in log if v == min(log)[0]}) == 1, s
        assert sum(v == min(log)[0] for v, _ in log) == 1 and min(log)[1] != log[-1][1], s
        common("tune", pub, t)
        seen.add(t["decide"])
    r = t["result"]
    assert seen == {"go", "gain", "leak", "lost"}
    own = next(x[0] for x in table(pub, "对话.csv") if "555-" in x[2])
    assert not passed(d.tune_checks(t, {**r, "use": [*r["use"], own]})) and not passed(d.tune_checks(t, {**r, "use": r["use"][1:]})) and not passed(d.tune_checks(t, {**r, "step": 700}))
    for bad in ({}, {**r, "use": []}, {**r, "use": ["T99"]}, {**r, "use": [r["use"][0]] * 2}, {**r, "step": 5}, {**r, "step": True}, {**r, "step": "300"}):
        assert d.tune_bad(pub, bad)
