# 用途：M17-5 B1-3 協作練習測試（2026-12-29）：只看材料和客戶答覆另外重算一遍要一致；四種結論都出現；格式不對收不下；常見錯法過不了。
from __future__ import annotations

import random
import re

from pathpilot.mcp import bank_b as b
from pathpilot.mcp import tasks


def table(pub: dict, name: str) -> list[list[str]]:
    return [x.split(",") for x in pub["files"][name].split("\n")[1:]]


def passed(checks: list) -> bool:
    return all(x["ok"] for x in checks)


def test_plan():
    seen = set()
    for s in range(400):
        pub, t = b.plan(random.Random(s))
        a, md, got, pts = t["replies"], pub["files"]["工具说明.md"], {}, 0
        cost = {k: int(re.search(k + r"：5 秒 (\d+) 点", md)[1]) for k in ("文字生成", "照片生成")}
        for no, _, goods, far, sec, st, _ in table(pub, "镜头.csv"):
            if st == "取消":
                continue
            exact = goods == "有" and (far == "近景" or a["same"].startswith("只要拍到"))
            n = 1 if int(sec) <= 5 else 2
            fit = sorted((int(px), i) for i, x, side, px, mark, _ in table(pub, "照片.csv") if x == no and side == a["side"][0] and int(px) >= 1024 and mark == "没有")
            way = "文字生成" if not exact else "照片生成" if fit else "补拍"
            got[no] = {"way": way, "photo": fit[-1][1] if way == "照片生成" else "", "sec": 0 if way == "补拍" else 5 * n}
            pts += cost.get(way, 0) * n * int(re.search(r"\d", a["tries"])[0])
        assert t["result"] == {"shots": got, "points": pts}, s
        assert len(got) == 6 and not b.plan_bad(pub, t["result"]) and passed(b.plan_checks(t, t["result"])) and len(b.plan_run(pub, t["result"])["rows"]) == 7
        assert not any(a[m] in str(pub["files"]) for m in t["must"])
        out = tasks.public("plan", pub, t, {"asked": t["must"], "subs": [{"result": t["result"]}]})
        assert not {"rule", "why", "must"} & set(out) and t["why"]["decide"] not in str(out)
        seen.add(t["decide"])
    assert seen == {o["id"] for o in pub["decide"]["opts"]} and len(seen) == 4
    k = next(k for k, v in got.items() if v["photo"])
    for bad in ({**got[k], "photo": ""}, {**got[k], "sec": 15 - got[k]["sec"]}, {**got[k], "way": "文字生成"}):
        assert not passed(b.plan_checks(t, {"shots": {**got, k: bad}, "points": pts}))
    assert not passed(b.plan_checks(t, {"shots": got, "points": pts + 1}))
    for bad in ({}, {"shots": got}, {"shots": {**got, "镜头9": got[k]}, "points": 1}, {"shots": {**got, k: {**got[k], "way": "<b>"}}, "points": 1},
                {"shots": {**got, k: {**got[k], "photo": "P99"}}, "points": 1}, {"shots": {**got, k: {**got[k], "sec": True}}, "points": 1}, {"shots": {**got, k: {**got[k], "sec": [5]}}, "points": 1}):
        assert b.plan_bad(pub, bad)
