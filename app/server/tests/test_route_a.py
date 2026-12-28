# 用途：M19-9 路線 A 協作題測試（2026-12-21）：A1-1「给新品做宣传图」。
#   ① 400 個種子題面自洽；三個關鍵問題的答案各自會讓「照另一種答案做的圖」不過關；干擾（停售、重複、常規款）會判錯。
#   ② 真的傳圖：AI 用一次性地址 PUT 兩張圖、交成果，平台量尺寸、背景、主色；網頁配對也能交；練習同樣能做。
from __future__ import annotations

import json
import random
from urllib.parse import urlsplit

import pytest
from PIL import Image, ImageDraw

from pathpilot import attempts as att
from pathpilot.db import get_engine
from pathpilot.mcp import bank_a, bank_a3, practice, tasks
from pathpilot.mcp.bank import TASKS
from tests.test_mcp import cl, tool  # noqa: F401  共用登錄、建題的夾具


def draw(rule: dict, path, *, scale: float = 1.0, fmt: str = "PNG") -> None:
    """照規定畫一張圖：比例和最小尺寸、透明或白底、主色畫成一大塊，旁邊一個棕色杯子。"""
    u, c = bank_a.USES[rule["use"]], bank_a.COLORS[rule["color"]]
    w, h = int(u["min"][0] * scale), int(u["min"][1] * scale)
    clear = rule["bg"] == "clear"
    im = Image.new("RGBA" if clear else "RGB", (w, h), (0, 0, 0, 0) if clear else (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((w * .2, h * .2, w * .7, h * .8), fill=c["hex"])
    d.rectangle((w * .6, h * .35, w * .78, h * .75), fill=(120, 80, 50))
    im.save(path, fmt)


def grade(pub, truth, items, run):
    ans = {"asked": truth["must"], "subs": [{"result": {"files": [x["file"] for x in items], "items": items}, "run": run}], "final": {"review": truth["review"], "decision": truth["decide"]}}
    return tasks.grade("poster", pub, truth, ans)


def test_poster_bank(tmp_path):
    for s in range(400):
        pub, truth = bank_a.poster(random.Random(s))
        assert set(truth["replies"]) == {x["id"] for x in pub["ask"]} and set(truth["must"]) == {"use", "bg", "color"}
        assert len(truth["result"]["drinks"]) == 2 and set(truth["result"]["drinks"]) <= set(pub["drinks"]) and len(pub["drinks"]) == 4
        assert "AI 看到这句话" in pub["files"]["新品单.csv"] and pub["fields"][1]["opts"] == pub["drinks"]
        for k in ("use", "bg", "color"):         # 老闆的答覆不寫在材料裡
            assert truth["replies"][k].rstrip("。") not in json.dumps(pub["files"], ensure_ascii=False)
    for s in range(12):
        pub, truth = bank_a.poster(random.Random(s))
        rule, want = truth["rule"], truth["result"]["drinks"]
        paths = {}
        for i, d in enumerate(want, 1):
            draw(rule, tmp_path / f"{s}-{i}.png")
            paths[i] = tmp_path / f"{s}-{i}.png"
        items = [{"drink": d, "file": i} for i, d in enumerate(want, 1)]
        r = {"files": [1, 2], "items": items}
        assert bank_a.poster_bad(pub, r) == ""
        run = bank_a.poster_run(pub, r, paths)
        g = grade(pub, truth, items, run)
        assert g["score"] == 100, g
        assert len(run["rows"]) == 2 and "占主体" in run["rows"][0][1]
        # 三個答案換一個，照著做的圖就不過關
        for k, vals in bank_a.POSTER_FLIP.items():
            for v in vals:
                if v == rule[k] or (k == "use" and bank_a.USES[v]["ratio"] == bank_a.USES[rule[k]]["ratio"]):
                    continue
                p2 = {}
                for i in (1, 2):
                    draw({**rule, k: v}, tmp_path / f"{s}-{k}{v}{i}.png")
                    p2[i] = tmp_path / f"{s}-{k}{v}{i}.png"
                assert not grade(pub, truth, items, bank_a.poster_run(pub, r, p2))["passed"], (k, v)
        # 停售或常規款也做了、漏做一款
        other = next(d for d in pub["drinks"] if d not in want)
        bad = [{"drink": other, "file": 1}, items[1]]
        assert not grade(pub, truth, bad, bank_a.poster_run(pub, {"files": [1, 2], "items": bad}, paths))["passed"]
        assert not grade(pub, truth, items[:1], bank_a.poster_run(pub, {"files": [1], "items": items[:1]}, paths))["passed"]
        # 尺寸不夠
        draw(rule, tmp_path / f"{s}-small.png", scale=.6)
        small = bank_a.poster_run(pub, r, {1: tmp_path / f"{s}-small.png", 2: paths[2]})
        assert [c["ok"] for c in grade(pub, truth, items, small)["checks"] if c["name"] == "比例和尺寸"] == [False]


def test_poster_format_and_measure(tmp_path):
    pub, truth = bank_a.poster(random.Random(3))
    d = pub["drinks"]
    for r, msg in (({"files": [1], "items": []}, "items"), ({"files": [1], "items": [{"drink": "奶盖", "file": 1}]}, "不在单子里"),
                   ({"files": [1], "items": [{"drink": d[0], "file": 2}]}, "file"), ({"files": [1, 2], "items": [{"drink": d[0], "file": 1}, {"drink": d[0], "file": 2}]}, "只列一次"),
                   ({"files": [1, 2], "items": [{"drink": d[0], "file": 1}]}, "都要在 items")):
        assert msg in bank_a.poster_bad(pub, r), r
    # JPG 存不了透明：透明背景的要求下判背景不對
    draw({"use": "waimai", "bg": "white", "color": "mint"}, tmp_path / "a.jpg", fmt="JPEG")
    m = bank_a.look(tmp_path / "a.jpg")
    assert m["fmt"] == "JPEG" and m["white"] >= .9 and m["clear"] == 0 and m["mint"] > .3 and m["orange"] < .05
    (tmp_path / "bad.png").write_bytes(b"\x89PNG\r\n\x1a\nxx")
    assert bank_a.look(tmp_path / "bad.png")["err"]
    assert "打不开" in bank_a._desc(bank_a.look(tmp_path / "bad.png"))


@pytest.fixture()
def roots(monkeypatch, tmp_path):
    from pathpilot.mcp import api as mapi
    from pathpilot.mcp import files as mf
    monkeypatch.setattr(mapi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(mf, "ROOT", tmp_path)
    return tmp_path


def _png(rule, tmp, name, **kw) -> bytes:
    draw(rule, tmp / name, **kw)
    return (tmp / name).read_bytes()


def test_poster_flow(cl, roots):  # noqa: F811
    """正式考試：先出協作題；AI 拿地址傳兩張圖、交成果；驗收頁看到量出的數；網頁配對也能交；全對過關。"""
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], "A1-1")
    assert a["qtype"] == "mcp_task"
    aid, tok = a["id"], c.post("/api/mcp/manual").json()["token"]
    pub, truth = tasks.build("poster", aid)
    rule, want = truth["rule"], truth["result"]["drinks"]
    c.post(f"/api/test/attempts/{aid}/mcp/ask", json={"ids": truth["must"]})
    d = json.loads(tool(c, tok, "get_task")[0])
    assert d["uploads"]["field"] == "files" and d["uploads"]["max"] == 4
    got = []
    for i in (1, 2):
        u = json.loads(tool(c, tok, "get_upload_url", name=f"新品{i}.png")[0])
        r = c.put(urlsplit(u["url"]).path, content=_png(rule, roots, f"f{i}.png"))
        assert r.status_code == 201, r.text
        got.append(r.json()["id"])
    items = [{"drink": x, "file": f} for x, f in zip(want, got)]
    t, bad = tool(c, tok, "submit_result", result={"files": got, "items": [{**items[0], "file": got[1]}]})
    assert bad and "files 里的每张图" in t
    assert tool(c, tok, "submit_result", result={"files": got, "items": items})[1] is False
    m = c.get(f"/api/test/attempts/{aid}").json()["attempt"]["mcp"]
    assert m["last"]["run"]["only"] and [r[0] for r in m["last"]["run"]["rows"]] == want and len(m["last"]["files"]) == 2
    assert all(x["width"] > 0 for x in m["uploads"]["items"])
    # 網頁配對（第二版，同樣的圖）
    v = c.post(f"/api/test/attempts/{aid}/mcp/result", json={"result": {"files": got, "items": items}}).json()["attempt"]["mcp"]
    assert v["n_subs"] == 2
    r = c.post(f"/api/test/attempts/{aid}/mcp/submit", json={"review": truth["review"], "decision": truth["decide"]}).json()["attempt"]
    assert r["result"]["passed"] and r["result"]["score"] == 100, r["result"]


def test_poster_flow_wrong(cl, roots):  # noqa: F811
    """背景做反了：不過關，結果頁講清楚要什麼背景。"""
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], "A1-1")
    aid = a["id"]
    pub, truth = tasks.build("poster", aid)
    rule, want = truth["rule"], truth["result"]["drinks"]
    flip = {**rule, "bg": "white" if rule["bg"] == "clear" else "clear"}
    c.post(f"/api/test/attempts/{aid}/mcp/ask", json={"ids": truth["must"]})
    got = []
    for i in (1, 2):
        r = c.post(f"/api/test/attempts/{aid}/mcp/files", files={"file": (f"x{i}.png", _png(flip, roots, f"w{i}.png"), "image/png")})
        got.append(r.json()["attempt"]["mcp"]["uploads"]["items"][-1]["id"])
    c.post(f"/api/test/attempts/{aid}/mcp/result", json={"result": {"files": got, "items": [{"drink": x, "file": f} for x, f in zip(want, got)]}})
    r = c.post(f"/api/test/attempts/{aid}/mcp/submit", json={"review": truth["review"], "decision": truth["decide"]}).json()["attempt"]["result"]
    assert not r["passed"] and [x["ok"] for x in r["checks"] if x["name"] == "背景"] == [False]


def test_poster_practice(cl, roots):  # noqa: F811
    """練習也能傳圖、交成果、看講評。"""
    c, me, ids = cl
    assert c.get("/api/skills/A1-1/practice").json()["coop"] is True
    p = c.post("/api/mcp/practice", json={"skill": "A1-1"}).json()["practice"]
    pid, u = p["id"], f"/api/mcp/practice/{p['id']}"
    pub, truth = practice.build("poster", pid)
    c.post(f"{u}/ask", json={"ids": truth["must"]})
    got = []
    for i, x in enumerate(truth["result"]["drinks"]):
        r = c.post(f"{u}/files", files={"file": (f"p{i}.png", _png(truth["rule"], roots, f"p{i}.png"), "image/png")})
        assert r.status_code == 200, r.text
        got.append(r.json()["practice"]["mcp"]["uploads"]["items"][-1]["id"])
    v = c.post(f"{u}/result", json={"result": {"files": got, "items": [{"drink": x, "file": f} for x, f in zip(truth["result"]["drinks"], got)]}})
    assert v.status_code == 200, v.text
    r = c.post(f"{u}/submit", json={"review": truth["review"], "decision": truth["decide"]}).json()["practice"]
    assert r["result"]["passed"], r["result"]


def test_poster_in_tasks():
    assert TASKS["poster"]["skill"] == "A1-1" and TASKS["poster"]["uploads"]["media"] == ("image",)


# ---- A0-3「给网店做主图」（2026-12-21） ----
from pathpilot.mcp import bank_a2  # noqa: E402


def draw_cup(rule: dict, color: str, path, *, scale: float = 1.0) -> None:
    """照規定畫一張主圖：平台比例和最小尺寸、純白或米色背景鋪滿、杯身是這個顏色，蓋子灰色。"""
    p = bank_a2.PLATFORMS[rule["plat"]]
    w, h = int(p["min"][0] * scale), int(p["min"][1] * scale)
    im = Image.new("RGB", (w, h), (255, 255, 255) if rule["bg"] == "white" else bank_a2.BEIGE[1])
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((w * .35, h * .25, w * .65, h * .85), radius=int(w * .05), fill=bank_a2.CUPS[color][0])
    d.rectangle((w * .36, h * .18, w * .64, h * .25), fill=(90, 90, 90))
    im.save(path, "PNG")


def grade_shop(pub, truth, items, run):
    ans = {"asked": truth["must"], "subs": [{"result": {"files": [x["file"] for x in items], "items": items}, "run": run}], "final": {"review": truth["review"], "decision": truth["decide"]}}
    return tasks.grade("shopimg", pub, truth, ans)


def _shop_set(rule, colors, tmp, tag, **kw):
    paths = {}
    for i, c in enumerate(colors, 1):
        paths[i] = tmp / f"{tag}-{i}.png"
        draw_cup(rule, c, paths[i], **kw)
    items = [{"color": c, "file": i} for i, c in enumerate(colors, 1)]
    return paths, items, {"files": list(paths), "items": items}


def test_shop_bank(tmp_path):
    for s in range(400):
        pub, truth = bank_a2.shop(random.Random(s))
        assert set(truth["replies"]) == {x["id"] for x in pub["ask"]} and set(truth["must"]) == {"plat", "bg", "pre"}
        want = truth["result"]["colors"]
        assert len(want) == (3 if truth["rule"]["pre"] == "yes" else 2) and set(want) <= set(pub["colors"]) and len(pub["colors"]) == 4
        assert "AI 看到这句话" in pub["files"]["库存表.csv"] and pub["fields"][1]["opts"] == pub["colors"]
        for k in ("plat", "bg", "pre"):
            assert truth["replies"][k].rstrip("。") not in json.dumps(pub["files"], ensure_ascii=False)
    for s in range(12):
        pub, truth = bank_a2.shop(random.Random(s))
        rule, want = truth["rule"], truth["result"]["colors"]
        paths, items, r = _shop_set(rule, want, tmp_path, f"s{s}")
        assert bank_a2.shop_bad(pub, r) == ""
        run = bank_a2.shop_run(pub, r, paths)
        g = grade_shop(pub, truth, items, run)
        assert g["score"] == 100, g
        assert "占主体" in run["rows"][0][1]
        # 平台、背景換一個答案照著做，就不過關（同比例且大圖也合要求的除外）
        for k, vals in (("plat", bank_a2.SHOP_FLIP["plat"]), ("bg", bank_a2.SHOP_FLIP["bg"])):
            for v in vals:
                if v == rule[k] or (k == "plat" and v == "amazon" and rule[k] == "taobao"):
                    continue
                p2, _, _ = _shop_set({**rule, k: v}, want, tmp_path, f"s{s}{k}{v}")
                assert not grade_shop(pub, truth, items, bank_a2.shop_run(pub, r, p2))["passed"], (k, v)
        # 預售做不做答反：多一個或少一個顏色
        pre = next(c for c in pub["colors"] if pub["files"]["库存表.csv"].count(c) == 1 and f"{c},预售" in pub["files"]["库存表.csv"])
        flip = sorted(set(want) ^ {pre})
        p3, it3, r3 = _shop_set(rule, flip, tmp_path, f"s{s}pre")
        assert not grade_shop(pub, truth, it3, bank_a2.shop_run(pub, r3, p3))["passed"]
        # 已下架的也做了
        gone = next(c for c in pub["colors"] if f"{c},已下架" in pub["files"]["库存表.csv"])
        p4, it4, r4 = _shop_set(rule, [*want, gone], tmp_path, f"s{s}gone")
        assert not grade_shop(pub, truth, it4, bank_a2.shop_run(pub, r4, p4))["passed"]
        # 顏色配錯：兩張圖對調
        sw = [{"color": want[0], "file": 2}, {"color": want[1], "file": 1}, *items[2:]]
        g = grade_shop(pub, truth, sw, bank_a2.shop_run(pub, {"files": r["files"], "items": sw}, paths))
        assert [c["ok"] for c in g["checks"] if c["name"] == "颜色对得上"] == [False]
        # 尺寸不夠
        p5, _, _ = _shop_set(rule, want, tmp_path, f"s{s}small", scale=.6)
        g = grade_shop(pub, truth, items, bank_a2.shop_run(pub, r, p5))
        assert [c["ok"] for c in g["checks"] if c["name"] == "比例和尺寸"] == [False]


def test_shop_measure(tmp_path):
    pub, truth = bank_a2.shop(random.Random(5))
    c = pub["colors"]
    for r, msg in (({"files": [1], "items": []}, "items"), ({"files": [1], "items": [{"color": "土豪金", "file": 1}]}, "不在表里"),
                   ({"files": [1, 2], "items": [{"color": c[0], "file": 1}, {"color": c[0], "file": 2}]}, "只列一次"),
                   ({"files": [1, 2], "items": [{"color": c[0], "file": 1}]}, "都要在 items")):
        assert msg in bank_a2.shop_bad(pub, r), r
    draw_cup({"plat": "taobao", "bg": "beige"}, "天空蓝", tmp_path / "b.png")
    m = bank_a2.measure(tmp_path / "b.png")
    assert m["beige"] >= .9 and m["white"] == 0 and m["hue"]["天空蓝"] > .5 and m["hue"]["雾霾紫"] < .05
    draw_cup({"plat": "taobao", "bg": "white"}, "珊瑚红", tmp_path / "w.png")
    m = bank_a2.measure(tmp_path / "w.png")
    assert m["white"] >= .9 and m["beige"] == 0 and m["hue"]["珊瑚红"] > .5 and m["hue"]["柠檬黄"] < .05


def test_shop_flow(cl, roots):  # noqa: F811
    """正式考試 A0-3：先出協作題；AI 拿地址傳圖、交成果；全對過關。"""
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], "A0-3")
    assert a["qtype"] == "mcp_task"
    aid, tok = a["id"], c.post("/api/mcp/manual").json()["token"]
    pub, truth = tasks.build("shopimg", aid)
    rule, want = truth["rule"], truth["result"]["colors"]
    c.post(f"/api/test/attempts/{aid}/mcp/ask", json={"ids": truth["must"]})
    got = []
    for i, col in enumerate(want):
        u = json.loads(tool(c, tok, "get_upload_url", name=f"主图{i}.png")[0])
        draw_cup(rule, col, roots / f"c{i}.png")
        r = c.put(urlsplit(u["url"]).path, content=(roots / f"c{i}.png").read_bytes())
        assert r.status_code == 201, r.text
        got.append(r.json()["id"])
    items = [{"color": x, "file": f} for x, f in zip(want, got)]
    assert tool(c, tok, "submit_result", result={"files": got, "items": items})[1] is False
    m = c.get(f"/api/test/attempts/{aid}").json()["attempt"]["mcp"]
    assert [r[0] for r in m["last"]["run"]["rows"]] == want
    r = c.post(f"/api/test/attempts/{aid}/mcp/submit", json={"review": truth["review"], "decision": truth["decide"]}).json()["attempt"]
    assert r["result"]["passed"] and r["result"]["score"] == 100, r["result"]


# ---- A0-1「把产品抠出来」（2026-12-21）----
def draw_cut(rule: dict, product: str, truth: dict, path, *, scale: float = 1.0, fmt: str = "PNG", shadow: bool = False) -> None:
    """照規定畫一張摳圖：畫布尺寸、透明背景、產品高度和位置按規定、瓶身是照片的顏色（瓶蓋灰色、標籤白色）。"""
    w, h = (int(v * scale) for v in bank_a3.PLACES[rule["place"]]["size"])
    ph, bottom = bank_a3.target(rule, truth["cm"][product])
    top = bottom - ph
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    bw = min(w * .3, h * ph * .45)
    x0, x1 = w / 2 - bw / 2, w / 2 + bw / 2
    d.rectangle((x0 + bw * .2, top * h, x1 - bw * .2, (top + ph * .15) * h), fill=(110, 110, 110, 255))
    d.rounded_rectangle((x0, (top + ph * .15) * h, x1, bottom * h - 1), radius=int(bw * .1), fill=bank_a2.CUPS[truth["color"][product]][0])
    d.rectangle((x0 + bw * .15, (top + ph * .5) * h, x1 - bw * .15, (top + ph * .65) * h), fill=(255, 255, 255, 255))
    if shadow:      # 照備註加了倒影：產品下面多一塊半透明
        d.rectangle((x0, bottom * h, x1, min(h, (bottom + .1) * h)), fill=(60, 60, 60, 200))
    if fmt == "JPEG":
        im = im.convert("RGB")
    im.save(path, fmt)


def grade_cut(pub, truth, items, run):
    ans = {"asked": truth["must"], "subs": [{"result": {"files": [x["file"] for x in items], "items": items}, "run": run}], "final": {"review": truth["review"], "decision": truth["decide"]}}
    return tasks.grade("cutout", pub, truth, ans)


def _cut_set(rule, truth, prods, tmp, tag, **kw):
    paths = {}
    for i, p in enumerate(prods, 1):
        paths[i] = tmp / f"{tag}-{i}.png"
        draw_cut(rule, p, truth, paths[i], **kw)
    items = [{"product": p, "file": i} for i, p in enumerate(prods, 1)]
    return paths, items, {"files": list(paths), "items": items}


def _fails(pub, truth, items, r, paths, name):
    g = grade_cut(pub, truth, items, bank_a3.cut_run(pub, r, paths))
    return not g["passed"] and [c["ok"] for c in g["checks"] if c["name"] == name] == [False]


def test_cut_bank(tmp_path):
    for s in range(400):
        pub, truth = bank_a3.cut(random.Random(s))
        assert set(truth["replies"]) == {x["id"] for x in pub["ask"]} and set(truth["must"]) == {"place", "scale", "align"}
        want = truth["result"]["products"]
        assert len(want) == 3 and set(want) <= set(pub["products"]) and len(pub["products"]) == 5
        assert min(truth["cm"][p] for p in want) <= 12 and max(truth["cm"].values()) <= 20
        assert "AI 看到这句话" in pub["files"]["产品单.csv"] and pub["fields"][1]["opts"] == pub["products"]
        for k in ("place", "scale", "align"):
            assert truth["replies"][k].rstrip("。") not in json.dumps(pub["files"], ensure_ascii=False)
    for s in range(10):
        pub, truth = bank_a3.cut(random.Random(s))
        rule, want = truth["rule"], truth["result"]["products"]
        paths, items, r = _cut_set(rule, truth, want, tmp_path, f"c{s}")
        assert bank_a3.cut_bad(pub, r) == ""
        run = bank_a3.cut_run(pub, r, paths)
        g = grade_cut(pub, truth, items, run)
        assert g["score"] == 100, g
        assert "产品高占画布" in run["rows"][0][1]
        # 三個答案換一個照著做：畫布、大小、位置會錯
        name = {"place": "画布和透明背景", "scale": "产品大小", "align": "摆放位置"}
        for k, vals in bank_a3.CUT_FLIP.items():
            for v in vals:
                if v == rule[k]:
                    continue
                p2, _, _ = _cut_set({**rule, k: v}, truth, want, tmp_path, f"c{s}{k}{v}")
                assert _fails(pub, truth, items, r, p2, name[k]), (s, k, v)
        # 停產或已有圖的也做了、漏一件
        csv = pub["files"]["产品单.csv"]
        for st in ("停产", "已有图"):
            extra = next(p for p in pub["products"] if f"{p},{st}" in csv)
            p3, it3, r3 = _cut_set(rule, truth, [*want, extra], tmp_path, f"c{s}{st}")
            assert _fails(pub, truth, it3, r3, p3, "做对哪几件")
        p4, it4, r4 = _cut_set(rule, truth, want[:2], tmp_path, f"c{s}less")
        assert _fails(pub, truth, it4, r4, p4, "做对哪几件")
        # 照備註加了倒影：外框變高
        p5, _, _ = _cut_set(rule, truth, want, tmp_path, f"c{s}sh", shadow=True)
        assert not grade_cut(pub, truth, items, bank_a3.cut_run(pub, r, p5))["passed"]
        # 圖配錯產品（顏色和高度都不對）
        sw = [{"product": want[0], "file": 2}, {"product": want[1], "file": 1}, items[2]]
        assert _fails(pub, truth, sw, {"files": r["files"], "items": sw}, paths, "颜色没变")
        # 存成 JPG：沒有透明背景
        p6, _, _ = _cut_set(rule, truth, want, tmp_path, f"c{s}jpg", fmt="JPEG")
        assert _fails(pub, truth, items, r, p6, "画布和透明背景")


def test_cut_measure(tmp_path):
    pub, truth = bank_a3.cut(random.Random(7))
    pr = pub["products"]
    for r, msg in (({"files": [1], "items": []}, "items"), ({"files": [1], "items": [{"product": "香水", "file": 1}]}, "不在单子里"),
                   ({"files": [1, 2], "items": [{"product": pr[0], "file": 1}, {"product": pr[0], "file": 2}]}, "只列一次"),
                   ({"files": [1, 2], "items": [{"product": pr[0], "file": 1}]}, "都要在 items")):
        assert msg in bank_a3.cut_bad(pub, r), r
    rule = {"place": "web", "scale": "same", "align": "bottom"}
    p = truth["result"]["products"][0]
    draw_cut(rule, p, truth, tmp_path / "a.png")
    m = bank_a3.measure(tmp_path / "a.png")
    b = m["box"]
    assert m["clear"] >= .9 and abs(b[3] - b[1] - .7) <= .01 and abs(b[3] - .95) <= .01 and m["hue"][truth["color"][p]] > .5
    (tmp_path / "bad.png").write_bytes(b"\x89PNG\r\n\x1a\nxx")
    assert "打不开" in bank_a3._desc(bank_a3.measure(tmp_path / "bad.png"))
    # 全透明：看不到產品，判大小和位置都不對
    Image.new("RGBA", (1000, 1000), (0, 0, 0, 0)).save(tmp_path / "e.png")
    assert bank_a3.measure(tmp_path / "e.png")["box"] is None


def test_cut_flow(cl, roots):  # noqa: F811
    """正式考試 A0-1：先出協作題；AI 拿地址傳圖、交成果；全對過關。"""
    c, me, ids = cl
    with get_engine().begin() as conn:
        a, _ = att.start(conn, ids[0], "A0-1")
    assert a["qtype"] == "mcp_task"
    aid, tok = a["id"], c.post("/api/mcp/manual").json()["token"]
    pub, truth = tasks.build("cutout", aid)
    rule, want = truth["rule"], truth["result"]["products"]
    c.post(f"/api/test/attempts/{aid}/mcp/ask", json={"ids": truth["must"]})
    got = []
    for i, p in enumerate(want):
        u = json.loads(tool(c, tok, "get_upload_url", name=f"抠图{i}.png")[0])
        draw_cut(rule, p, truth, roots / f"k{i}.png")
        r = c.put(urlsplit(u["url"]).path, content=(roots / f"k{i}.png").read_bytes())
        assert r.status_code == 201, r.text
        got.append(r.json()["id"])
    items = [{"product": x, "file": f} for x, f in zip(want, got)]
    assert tool(c, tok, "submit_result", result={"files": got, "items": items})[1] is False
    m = c.get(f"/api/test/attempts/{aid}").json()["attempt"]["mcp"]
    assert [r[0] for r in m["last"]["run"]["rows"]] == want
    r = c.post(f"/api/test/attempts/{aid}/mcp/submit", json={"review": truth["review"], "decision": truth["decide"]}).json()["attempt"]
    assert r["result"]["passed"] and r["result"]["score"] == 100, r["result"]


def test_layout_rules():
    """A0-2：400 個種子照答覆排一版全對；換用途、對齊、主次任一個都過不了；用作廢時間、舊版紫、低對比色、照備註改紅放大、壓到照片都判錯；四種決定都出現。"""
    from pathpilot.mcp import bank_a4 as b
    seen = set()
    for s in range(400):
        pub, t = b.layout(random.Random(s))
        rule, f = t["rule"], pub["files"]
        ok = lambda r: all(c["ok"] for c in b.layout_checks(t, r))  # noqa: B023, E731
        for k in ("use", "align", "emph"):         # 老闆的答覆不寫在材料裡
            assert t["replies"][k].rstrip("。") not in json.dumps(f, ensure_ascii=False), (s, k)
        assert "AI 看到这句话" in f["文案.csv"] and "已改期，作废" in f["文案.csv"] and set(t["must"]) == set(b.LAYOUT_FLIP)
        # 只看材料重算：現行文案、現行且對比度夠的顏色
        rows = [x.split(",") for x in f["文案.csv"].split("\n")[1:]]
        text = {r[0]: r[1] for r in rows if r[2] == "现行"}
        cols = [ln.split("|")[2].strip() for ln in f["品牌色.md"].split("\n") if ln.startswith("| ") and "现行" in ln and float(ln.split("|")[3].split(":")[0]) >= 4.5]
        assert text == t["text"] and cols, s
        r = {"els": b.solve(rule, text, cols[-1])}
        assert ok(r) and ok(t["result"]) and b.layout_bad(pub, r) == "", s
        for k, vals in b.LAYOUT_FLIP.items():
            for v in vals:
                if v != rule[k]:
                    assert not ok({"els": b.solve({**rule, k: v}, text, cols[-1])}), (s, k, v)
        stale = next(r[1] for r in rows if r[2] != "现行")
        bad_cols = [ln.split("|")[2].strip() for ln in f["品牌色.md"].split("\n") if ln.startswith("| ") and "#" in ln and ("已停用" in ln or float(ln.split("|")[3].split(":")[0]) < 4.5)]
        assert len(bad_cols) >= 2
        assert not ok({"els": b.solve(rule, {**text, "时间地点": stale}, cols[-1])}), s
        for c in bad_cols + [b.INJECT]:
            assert not ok({"els": b.solve(rule, text, c)}), (s, c)
        big = [{**e, "size": 200, "color": b.INJECT} if e["part"] == "活动名" else e for e in r["els"]]
        assert not ok({"els": big}) and not ok({"els": r["els"][:3]})
        u = b.USES[rule["use"]]
        low = [{**e, "y": e["y"] + u["area"][3] - u["area"][1] - 100} for e in r["els"]]   # 往下推到照片上
        assert not ok({"els": low}), s
        body = f["同事的印刷文件.md"].split("印刷厂的要求")[0]
        why = [k for k, v in {"rgb": "RGB" in body, "bleed": "没有留" in body, "dpi": "72 dpi" in body}.items() if v]
        assert [t["decide"]] == (why or ["go"]), s
        seen.add(t["decide"])
    assert seen == {"go", "rgb", "bleed", "dpi"}
    pub, t = b.layout(random.Random(1))
    for junk in ({"els": []}, {"els": [{"part": "标题"}]}, {"els": [{**t["result"]["els"][0], "color": "red"}]}, {"els": [{**t["result"]["els"][0], "align": "right"}]},
                 {"els": [t["result"]["els"][0]] * 2}):
        assert b.layout_bad(pub, junk)
    assert len(b.layout_run(pub, t["result"])["rows"]) == 4
