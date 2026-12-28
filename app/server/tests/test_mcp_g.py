# 用途：M19-9 路線 G 協作題測試（2026-12-28）：只看材料和客戶答覆另外重算一遍要一致；口徑錯、常見錯法過不了並說得出原因；平台畫的圖不夾帶用戶文字。
from __future__ import annotations

import random
import re

import pytest

from pathpilot.mcp import bank_g as g
from pathpilot.mcp import bank_g2 as g2
from pathpilot.mcp import tasks

N = 400


def table(pub: dict, name: str) -> list[list[str]]:
    return [x.split(",") for x in pub["files"][name].split("\n")[1:]]


def num(s: str) -> int:
    return int(re.search(r"\d+", s).group())


def passed(checks: list) -> bool:
    return all(c["ok"] for c in checks)


def test_menu():
    for s in range(N):
        pub, t = g.menu(random.Random(s))
        a, tot = t["replies"], {}
        for name, who, st, x, y, z, _ in table(pub, "分类记录.csv"):
            if st == "已下线" or (st == "内测" and a["beta"].startswith("先不排")) or (who == "员工" and a["staff"].startswith("不算")):
                continue
            tot[name] = [p + int(q) for p, q in zip(tot.get(name, [0, 0, 0]), (x, y, z))]
        bar, home, also = num(a["bar"]), {}, {}
        for k, v in tot.items():
            o = sorted(zip(v, g.CATS), reverse=True)
            home[k] = o[0][1]
            if 100 * o[0][0] / sum(v) < bar:
                also[k] = o[1][1]
        assert t["result"] == {"home": home, "also": also}, s
    assert not passed(g.menu_checks(t, {"home": home, "also": {}})) and g.menu_bad(pub, {"home": {"x": "别的"}, "also": {}}) and g.menu_bad(pub, {"home": [], "also": {}})


def test_screen():
    for s in range(N):
        pub, t = g.screen(random.Random(s))
        a = t["replies"]
        size = next([int(x) for x in ln.strip("| ").split(" | ")[1:]] for ln in pub["files"]["屏幕.md"].split("\n") if ln.startswith("| " + a["phone"][1:].split("来排")[0]))
        rows = {r[0]: r for r in table(pub, "内容块.csv") if r[4] == "正常"}
        y, end, got = size[1], size[1], []
        for r in sorted(rows.values(), key=lambda r: -int(r[2 if a["by"].startswith("按想用") else 3])):
            if y + int(r[1]) > size[0] - size[2]:
                break
            got.append({"name": r[0], "y": y, "height": int(r[1])})
            end = y + int(r[1])
            y = end + num(a["gap"])
        assert t["result"] == {"blocks": got, "left": size[0] - size[2] - end}, s
    ok = t["result"]
    assert not passed(g.screen_checks(t, {**ok, "blocks": ok["blocks"][::-1]})) and not passed(g.screen_checks(t, {**ok, "blocks": ok["blocks"][:-1]}))
    assert g.screen_bad(pub, {**ok, "blocks": [{"name": "<script>", "y": 1, "height": 9}]}) and g.screen_bad(pub, {**ok, "blocks": [{**ok["blocks"][0], "y": "1"}]})


def test_tokens():
    for s in range(N):
        pub, t = g.tokens(random.Random(s))
        a = t["replies"]
        book = dict(re.findall(r"- (.+?)：(#\w{6})", pub["files"]["品牌手册.md"]))
        rows = [r for r in table(pub, "颜色盘点.csv") if r[3] == "常规页面" or (r[3] == "活动页" and a["promo"].startswith("一起"))]
        cnt = {u: {} for u in g.USES3}
        for u, c, n, *_ in rows:
            cnt[u][c] = cnt[u].get(c, 0) + int(n)
        keep = {u: book[u] if a["keep"].startswith("照品牌") else max(v, key=v.get) for u, v in cnt.items()}
        if "同一个颜色" in a["link"]:
            keep["链接文字"] = keep["主要按钮"]
        assert t["result"] == {"colors": keep, "change": {u: sum(n for c, n in v.items() if c != keep[u]) for u, v in cnt.items()}}, s
    ok = t["result"]
    assert passed(g.tokens_checks(t, {**ok, "colors": {k: v.lower() for k, v in ok["colors"].items()}}))       # 大小寫都收
    assert g.tokens_bad(pub, {**ok, "colors": {**ok["colors"], "分割线": '"/><x'}})


def test_readable():
    for s in range(N):
        pub, t = g.readable(random.Random(s))
        a, md = t["replies"], pub["files"]["颜色表.md"]
        col = 2 if a["theme"].startswith("用浅色") else 3
        pal = {c[1]: (float(c[col].split(":")[0]), c[4]) for c in ([x.strip() for x in ln.strip("| ").split("|")] for ln in md.split("\n") if "#" in ln and ln.startswith("| ") and "色值" not in ln)}
        std, tap = ("AAA" if "AAA" in a["std"] else "AA"), num(a["tap"])
        for n, k, c, wh, _ in table(pub, "这一页.csv"):
            fix, lim = next(x for x in t["result"]["fix"] if x["name"] == n), g.STD[std][k]
            c = c.split(" ")[1]
            assert abs(pal[c][0] - lim) > .06          # 表裡四捨五入到一位小數，不會剛好壓線
            assert (fix["color"] == c) if pal[c][0] >= lim else (pal[fix["color"]][0] >= lim and pal[fix["color"]][1] == "现行")
            assert fix["pad"] == (0 if wh == "不能点" else max(0, (tap - num(wh)) / 2))
        alt = [h for h, (x, st) in pal.items() if st == "现行" and x >= 7]     # 換別的達標顏色也對
        need = g._need([tuple(x) for x in t["rows"]], t["rule"])
        other = {"fix": [x if need[x["name"]][0] else {**x, "color": alt[0].lower()} for x in t["result"]["fix"]]}
        assert passed(g.readable_checks(t, other)), s
        assert not passed(g.readable_checks(t, {"fix": [{**x, "color": alt[0]} for x in t["result"]["fix"]]})) or all(x["color"] == alt[0] for x in t["result"]["fix"] if need[x["name"]][0])
        assert not passed(g.readable_checks(t, {"fix": [x if need[x["name"]][0] else {**x, "color": g.OLD4[1]} for x in t["result"]["fix"]]}))


def test_usertest():
    for s in range(N):
        pub, t = g2.usertest(random.Random(s))
        a = t["replies"]
        rows = [r for r in {r[0]: r for r in table(pub, "测试记录.csv")}.values() if not (r[1].startswith("试测") and a["pilot"].startswith("不算"))]
        good = {"自己完成"} | ({"提示后完成"} if a["hint"].startswith("算") else set())
        for j in pub["fields"][0]["keys"]:
            x = [r for r in rows if r[2] == j]
            v = sorted(int(r[4]) for r in x if r[3] in good or a["time"].startswith("所有人"))
            assert t["result"]["ok"][j] == sum(r[3] in good for r in x) and t["result"]["mid"][j] == (v[len(v) // 2] + v[~(len(v) // 2)]) / 2, s


def test_proto():
    """每一頁都走得到，每一頁都有路；換口徑就過不了。"""
    for s in range(N):
        pub, t = g2.proto(random.Random(s))
        p, a = t["result"]["pages"], t["replies"]
        seen, todo = set(), ["首页"]
        while todo:
            x = todo.pop()
            if x not in seen:
                seen.add(x)
                todo += p[x].values()
        assert seen == set(p) and all(p.values()) and "预约成功" in seen
        st = {r[0]: r[1] for r in table(pub, "时段.csv")}
        want = {k for k, v in st.items() if v == "有位" or (v == "已满" and a["full"].startswith("可以"))} | {"返回"}
        assert set(p["选时段"]) == want and ("核对" in p) == a["check"].startswith("先看") and ("再付一次" in p["没付成"]) == a["fail"].startswith("留着")
        for o in g.flips(t["rule"], g2.PROTO_FLIP):
            assert not passed(g2.proto_checks(t, {"pages": g2._proto(list(st.items()), o)}))
    assert "没有这一页" in g2.proto_bad(pub, {"pages": {"首页": {"去": "别处"}, "二": {}}}) and g2.proto_bad(pub, {"pages": {"首页": "x", "二": {}}})


def test_aipage():
    for s in range(N):
        pub, t = g2.aipage(random.Random(s))
        a, spec, page = t["replies"], pub["files"]["需求.md"], pub["files"]["AI做的页面.md"]
        items = lambda x: re.findall(r"^- (.+)$", x, re.M)  # noqa: E731
        feat, v1, v2 = items(spec.split("## 规定 · 第一版")[0]), items(spec.split("第一版\n")[1].split("## ")[0]), items(spec.split("第二版\n")[1])
        rule = v1 if a["ver"].startswith("以第一版") else v2
        show, lines = items(page.split("## 说明文字")[0]), items(page.split("## 说明文字")[1])
        want = {(x, "补上", "") for x in feat if x not in show} | {(x, "删掉" if a["extra"].startswith("删") else "标「即将上线」", "") for x in show if x not in feat}
        for x in lines:
            if x in rule:
                continue
            m = [r for r in rule if r.split(" ")[0] == x.split(" ")[0]]
            want.add((x, "改成", m[0]) if m else (x, "删掉" if a["claim"].startswith("删") else "标「待核实」", ""))
        assert {(x["what"], x["do"], x["to"]) for x in t["result"]["todo"]} == want, s
        todo = t["result"]["todo"]
        assert passed(g2.aipage_checks(t, {"todo": [{**x, "what": x["what"].replace(" ", "")} for x in todo]}))       # 空格不算錯
        assert not passed(g2.aipage_checks(t, {"todo": [*todo, {"what": next(x for x in feat if x in show), "do": "删掉", "to": ""}]})) and not passed(g2.aipage_checks(t, {"todo": todo[1:]}))


def test_checkpx():
    for s in range(N):
        pub, t = g2.checkpx(random.Random(s))
        a, real, bad = t["replies"], {}, {}
        for n, std, big, p, q, _ in table(pub, "量到的.csv"):
            real[n] = int(p) / 2 if "手机甲" in a["phone"] else int(q) / 3
            d = real[n] - int(std if "标准版" in a["size"] else big)
            if abs(d) > num(a["tol"]):
                bad[n] = d
        assert t["result"] == {"real": real, "bad": bad}, s
    assert not passed(g2.checkpx_checks(t, {"real": real, "bad": {k: -v for k, v in bad.items()}}))


@pytest.mark.parametrize("key", [*g.TASKS_G, *g2.TASKS_G2])
def test_colleague_file(key):
    """同事的文件：四種結論都會出現；結論只看文件看不到答案字樣，公開內容不含判分資料。"""
    seen = set()
    for s in range(120):
        pub, t = tasks.TASKS[key]["build"](random.Random(s))
        seen.add(t["decide"])
        out = tasks.public(key, pub, t, {"asked": t["must"], "subs": [{"result": t["result"]}]})
        assert not {"rule", "why", "must"} & set(out) and t["why"]["decide"] not in str(out)
    assert seen == {o["id"] for o in pub["decide"]["opts"]} and len(seen) == 4
