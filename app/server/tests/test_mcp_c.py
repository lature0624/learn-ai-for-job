# 用途：M19-10 路線 C 和 B1-4 協作題測試（2026-12-29）：只看材料和客戶答覆另外重算一遍要一致；電氣上一樣的接法都收；口徑錯、常見錯法過不了；平台畫的圖不夾帶用戶文字。
from __future__ import annotations

import math
import random
import re

import pytest

from pathpilot.mcp import bank_c as c
from pathpilot.mcp import bank_c2 as c2
from pathpilot.mcp import tasks

N = 400


def table(pub: dict, name: str) -> list[list[str]]:
    return [x.split(",") for x in pub["files"][name].split("\n")[1:]]


def num(s: str) -> float:
    return float(re.search(r"[\d.]+", s).group().rstrip("."))


def passed(checks: list) -> bool:
    return all(x["ok"] for x in checks)


def test_wiring():
    for s in range(N):
        pub, t = c.wiring(random.Random(s))
        a = t["replies"]
        vf = float(re.search(r"两脚之间是 ([\d.]+) V", pub["files"]["说明.md"])[1])
        v, top = num(a["volt"]) - vf, num(a["amp"].split("最多")[1])
        good = [(int(o), k) for k, o, w, st, _ in table(pub, "电阻库存.csv") if st == "有货" and 1000 * v / int(o) <= top and float(w) * int(o) >= 2 * v * v]
        w = t["result"]["wires"]
        assert t["result"]["resistor"] == min(good)[1], s
        assert w["定位电阻-2"] == ("3.3V" if a["boot"].startswith("要开着") else "地线")
        # 按電路檢查：開關管導通時電流從電源正經閥門、燈各自流到地；二極管平時反接
        assert {w["阀门-1"], w["阀门-2"]} == {"电源正", w["开关管-D"]} and w["开关管-S"] == "地线" and (w["二极管-负"], w["二极管-正"]) == ("电源正", w["开关管-D"])
        draft = {k: x for k, x in table(pub, "AI接线表.csv")}
        assert draft["定位电阻-2"] == "没填" and not passed(c.wiring_checks(t, {**t["result"], "wires": {**draft, "定位电阻-2": w["定位电阻-2"]}}))       # 只補空位過不了
    ok = t["result"]
    swap = {**w, "阀门-1": w["阀门-2"], "阀门-2": w["阀门-1"], "限流电阻-1": "阀门线", "限流电阻-2": "灯线", "指示灯-正": "电源正", "指示灯-负": "灯线", "定位电阻-1": w["定位电阻-2"], "定位电阻-2": w["定位电阻-1"]}
    assert passed(c.wiring_checks(t, {**ok, "wires": swap}))        # 換方向、燈在前都一樣
    assert not passed(c.wiring_checks(t, {**ok, "wires": {**w, "二极管-正": "电源正", "二极管-负": "阀门线"}}))
    assert c.wiring_bad(pub, {**ok, "wires": {**w, "阀门-1": "<script>"}}) and c.wiring_bad(pub, {**ok, "wires": {**w, "阀门-1": ["电源正"]}}) and c.wiring_bad(pub, {**ok, "resistor": "R99"})


def test_trace():
    for s in range(N):
        pub, t = c.trace(random.Random(s))
        a = t["replies"]
        line, gap = next((float(x), float(y)) for k, x, y in re.findall(r"\| (.厂) \| ([\d.]+) \| ([\d.]+) \|", pub["files"]["工厂.md"]) if k in a["fab"])
        need = {float(i): float(y if num(a["rise"]) == 10 else z) for i, y, z in table(pub, "走线宽度表.csv")}
        fix = {}
        for k, n, w, st, _ in table(pub, "走线.csv"):
            x = max(line, need[int(n) * num(a["amp"])] if int(n) else 0)
            if st == "在用":
                fix[k] = max(x, float(w))
        assert t["result"] == {"width": fix, "gap": [g for g, _, x, st in table(pub, "间距.csv") if st == "在用" and float(x) < gap]}, s
    for amp, rise, mm in ((1, 10, .30), (2, 20, .51), (3, 10, 1.37)):       # 對照公開的線寬計算結果
        assert mm <= c._wide(amp, rise) + 1e-9 < mm + .05 + .01
    ok = t["result"]
    assert not passed(c.trace_checks(t, {**ok, "gap": []})) and not passed(c.trace_checks(t, {**ok, "width": {k: v + .5 for k, v in ok["width"].items()}}))
    assert c.trace_bad(pub, {**ok, "width": {**ok["width"], "<b>": 1}}) and c.trace_bad(pub, {**ok, "gap": [["G1"]]}) and c.trace_bad(pub, {**ok, "width": {**ok["width"], "主电源": True}})


def _lamps(presses: list, a: dict) -> str:
    """按答覆另寫一遍：用「下一個狀態」對照表。"""
    order = "关弱强关" if a["seq"].startswith("先弱光") else "关强弱关"
    full, now, out = {"关": "关", "弱": "弱光", "强": "强光"}, "关", []
    for ms in presses:
        if ms < 30:
            continue
        now = ("关" if "就关灯" in a["hold"] else "强") if ms >= num(a["long"]) else order[order.index(now) + 1]
        out.append(full[now])
    return "、".join(out)


def test_button():
    for s in range(N):
        pub, t = c2.button(random.Random(s))
        assert [[int(x) for x in r[1].split(" ")] for r in table(pub, "试按记录.csv")] == t["cases"][0]
        assert all(_lamps(e, t["replies"]) == (w := c2._play(e, t["rule"])) and len(w) <= 60 for x in t["cases"] for e in x), s


def test_button_box():
    """在沙箱裡跑：參考改法全過；原樣交、口徑錯、動了別處都過不了。"""
    pub, t = c2.button(random.Random(5))
    good = t["result"]["code"]
    assert passed(c2.button_checks(t, {"code": good})) and not passed(c2.button_checks(t, {"code": c2.ORIG}))
    for k, v in c2.BTN_FLIP.items():
        assert not passed(c2.button_checks(t, {"code": c2._fix({**t["rule"], k: next(x for x in v if x != t["rule"][k])})}))
    more = c2.button_checks(t, {"code": good.replace("volt < 3.3", "volt < 3.5")})
    assert [x["ok"] for x in more] == [True, True, False] and "battery_text" in more[2]["msg"]
    assert c2.button_bad(pub, {"code": "def play(:"}) and c2.button_bad(pub, {"code": "x = 1"}) and c2.button_bad(pub, {"code": 1})


def test_case():
    for s in range(N):
        pub, t = c2.case(random.Random(s))
        a, md = t["replies"], pub["files"]["说明.md"]
        ln, wd, th, foot = (float(x) for x in re.search(r"电路板长 (\d+)、宽 (\d+)、厚 ([\d.]+)。板子下面用 ([\d.]+) 高", md).groups())
        wall, gap = num(a["wall"]), num(a["gap"])
        tall = max(float(h) for n, h, st, _ in table(pub, "零件高度.csv") if st == "装" or n == a["cell"][:3])
        got = t["result"]
        for k, v in (("长", ln + 2 * wall + 2 * gap), ("宽", wd + 2 * wall + 2 * gap), ("高", 2 * wall + foot + th + tall + gap)):
            assert abs(got["size"][k] - v) < .051, (s, k)
        want = {n: {"x": wall + float(x), "z": wall + foot + th - gap, "w": float(w) + 2 * gap, "h": float(h) + 2 * gap} for n, x, w, h, st in table(pub, "正面接口.csv") if st == "装"}
        assert set(want) == set(got["holes"]) and all(abs(got["holes"][n][k] - v) < .051 for n, o in want.items() for k, v in o.items()), s
        assert all(o["x"] + o["w"] < got["size"]["长"] - wall and o["z"] > 0 for o in got["holes"].values())        # 孔都在面板裡
    assert not passed(c2.case_checks(t, {**got, "holes": {**got["holes"], "耳机孔": {"x": 1, "z": 1, "w": 1, "h": 1}}}))
    assert c2.case_bad(pub, {**got, "size": {**got["size"], "长": 0}}) and c2.case_bad(pub, {**got, "holes": {"<b>": got["holes"]["开关"]}}) and c2.case_bad(pub, {**got, "holes": {"开关": 1}})


def test_clip():
    for s in range(N):
        pub, t = c2.clip(random.Random(s))
        a, cut, redo = t["replies"], {}, []
        for name, fps, n in table(pub, "镜头.csv"):
            ok = [True] * (int(n) + 1)
            for x, p, q, ill, st, _ in table(pub, "问题记录.csv"):
                if x == name and st == "确认" and not (ill == "轻微闪烁" and a["blink"].startswith("不算")):
                    for i in range(max(1, int(p) - int(num(a["pad"]))), min(int(n), int(q) + int(num(a["pad"]))) + 1):
                        ok[i] = False
            best, i = (0, 0), 1
            while i <= int(n):
                j = i
                while j <= int(n) and ok[j]:
                    j += 1
                if j - i > best[1] - best[0]:
                    best = (i, j)
                i = j + 1
            if best[1] - best[0] >= num(a["need"]) * int(fps):
                cut[name] = [best[0], best[1] - 1]
            else:
                redo.append(name)
        assert t["result"] == {"cut": cut, "redo": redo}, s
    k = next(iter(cut))
    assert not passed(c2.clip_checks(t, {"cut": {**cut, k: [cut[k][0], cut[k][1] - 1]}, "redo": redo}))
    assert c2.clip_bad(pub, {"cut": cut, "redo": []}) and c2.clip_bad(pub, {"cut": {**cut, k: [1, 999]}, "redo": redo}) and c2.clip_bad(pub, {"cut": {**cut, k: ["1", 9]}, "redo": redo})


@pytest.mark.parametrize("key", [*c.TASKS_C, *c2.TASKS_C2])
def test_colleague_file(key):
    """四種結論都會出現；公開內容不含判分資料；三個關鍵問題的答覆不在材料裡。"""
    seen = set()
    for s in range(120):
        pub, t = tasks.TASKS[key]["build"](random.Random(s))
        seen.add(t["decide"])
        out = tasks.public(key, pub, t, {"asked": t["must"], "subs": [{"result": t["result"]}]})
        assert not {"rule", "why", "must", "cases"} & set(out) and t["why"]["decide"] not in str(out)
        assert not any(t["replies"][m] in str(pub["files"]) for m in t["must"]) and all(len(x.split("\n")) <= 40 for x in pub["files"].values())
    assert seen == {o["id"] for o in pub["decide"]["opts"]} and len(seen) == 4 and math.isclose(len(pub["review"]), 5)
