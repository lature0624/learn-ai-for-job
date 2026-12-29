# 用途：M16 操作模擬題、考後路徑、AI 協作記錄適用範圍測試（2026-12-13）。
#       純函數：故障可區分、讀數合理、海報每種版面都有解且起始不通過、粗剪判分；接口：開題優先出模擬題、不洩答案、
#       測量記錄、交卷、路徑進度前後、練習無狀態。測試庫 pathpilot_test；號碼 +86 199 0000 1601，結束清理。
from __future__ import annotations

import array
import copy
import io
import json
import re
import math
import random
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageChops, ImageStat
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pathpilot import ai_logs, auth, journey, main
from pathpilot import sim_cad as sc
from pathpilot import sim_fw as sf
from pathpilot import sim_light as sl
from pathpilot import sim_listing as sli
from pathpilot import sim_matte as sm
from pathpilot import sim_pcb as sp
from pathpilot import sim_qc as sq
from pathpilot import sim_shot as sh
from pathpilot import sim_tone as sto
from pathpilot import sim_caption as scap
from pathpilot import sim_story as sst
from pathpilot import sim_draft as sdr
from pathpilot import sim_dub as sdb
from pathpilot import sim_recap as srp
from pathpilot import sim_retouch as srt
from pathpilot import mini_c, sim_aifw as sai, sim_agent as sag
from pathpilot import sim_aiui as sau, sim_ui as sui, sim_dash as sda, sim_sql as ssq, sim_rack as srk, sim_swap as ssw, sim_api as sap, sim_edge as sed, sim_gauge as sga, sim_motor as smo
from pathpilot import sim_tasks as st
from pathpilot.db import get_engine
from pathpilot.models import Question, SmsCode, TestAttempt, User

client = TestClient(main.app)
Q = "?script=hans"
PHONE, E164 = "19900001601", "+8619900001601"


# ---- bench ----

def _b(fault=None, **kw):
    return {**st._make_board(random.Random(1), fault), "vcc": 9.0, "R1": 680.0, "R2": 10000.0, "R3": 10000.0, **kw}


def test_bench_good_board():
    b = _b()
    assert st._led(b) == "on"
    v = st._volts(b, True)
    assert 1.9 < v[4] - v[5] < 2.4 and abs(v[6] - 4.5) < 0.1
    assert st.measure(b, "R", False, 3, 4)["text"] == "680.0 Ω"
    assert st.measure(b, "R", False, 4, 5)["text"] == "20.68 kΩ"  # 在路測量：LED 不導通，但有 R1＋R2＋R3 的並聯支路，與實物一致
    assert st.measure({**b, "part": "F1", "fault": "open"}, "R", False, 1, 2)["text"] == "OL"
    assert st.measure(b, "R", True, 3, 4)["unsafe"]
    assert st.measure(b, "V", False, 1, 0)["text"] == "0.00 V"


def test_bench_faults_distinguishable():
    """任意兩種故障至少有一處讀數不同，且都與好板不同（否則無法判斷）。"""
    def sig(b):
        return tuple(st.measure(b, m, m == "V", p, q)["text"] for m in "VR" for p in range(7) for q in range(p))
    for vcc in (9.0, 12.0):
        for r3 in (4700.0, 10000.0):
            sigs = [sig(_b(f, vcc=vcc, R3=r3)) for f in [None, *st.FAULTS]]
            assert len(set(sigs)) == len(sigs)


def test_bench_symptom_and_grade():
    for seed in range(60):
        pub, truth = st.build("bench", f"t{seed}")
        for b, p in zip(truth["boards"], pub["boards"]):
            assert p["symptom"] != "指示灯 D1 正常亮，输出点 TP6 的电压正常。", b
        assert '"part"' not in json.dumps(pub) and '"fault"' not in json.dumps(pub)
    ans = {"boards": [{"part": b["part"], "fault": b["fault"]} for b in truth["boards"]]}
    acts = [{"board": i} for i in (0, 0, 1)]
    r = st.grade("bench", pub, truth, ans, acts)
    assert r["passed"] and r["score"] == 100
    assert st.grade("bench", pub, truth, ans, acts + [{"board": 0, "unsafe": True}])["score"] == 95
    ans["boards"][1]["fault"] = "x"
    assert not st.grade("bench", pub, truth, ans, acts)["passed"]
    assert not st.grade("bench", pub, truth, {}, [])["passed"]


# ---- poster ----

def _solve(pub):
    """參考解：文字排在產品圖以外的最大空區，證明每種版面都做得出來。"""
    x, y, w, h = pub["product"]["box"]
    col = next(c for c in pub["colors"] if st.contrast(c, pub["bg"]) >= 4.5)
    btn = next(c for c in pub["colors"] if st.contrast(c, "#FFFFFF") >= 4.5)
    top = y + h + 3 if y < 40 else 7
    size = {"title": 10, "sub": 5, "price": 8, "cta": 5}
    ys, cur = {}, top
    for k, gap in (("title", 2), ("sub", 6), ("price", 4), ("cta", 0)):
        ys[k] = cur
        cur += st.el_box(k, pub["text"][k], {"x": 0, "y": 0, "size": size[k]})[3] + gap
    return {"els": {k: {"x": 7, "y": ys[k], "size": size[k], "color": btn if k == "cta" else col} for k in st.ELS}}


def test_poster_solvable_and_initial_fails():
    seen = set()
    for seed in range(120):
        pub, truth = st.build("poster", f"t{seed}")
        seen.add((pub["bg"], tuple(pub["product"]["box"])))
        assert sum(c["ok"] for c in st.grade("poster", pub, truth, {"els": pub["init"]}, [])["checks"]) <= 4
        r = st.grade("poster", pub, truth, _solve(pub), [])
        assert r["passed"], (pub, r)
    assert len(seen) == 12
    with pytest.raises(Exception):
        st.grade("poster", pub, truth, {"els": {}}, [])


# ---- timeline ----

def test_timeline_grade():
    for seed in range(30):
        pub, truth = st.build("timeline", f"t{seed}")
        assert "why" not in json.dumps(pub)
        good = {"order": truth["order"], "broll": truth["broll"]}
        assert st.grade("timeline", pub, truth, good, [])["passed"]
        assert not st.grade("timeline", pub, truth, {"order": [s["id"] for s in pub["segs"]], "broll": {}}, [])["passed"]
        assert not st.grade("timeline", pub, truth, {**good, "order": truth["order"][::-1]}, [])["passed"]
        every = {s["id"]: pub["brolls"][0]["id"] for s in pub["segs"]}
        assert not st.grade("timeline", pub, truth, {**good, "broll": every}, [])["checks"][4]["ok"]
    assert not st.grade("timeline", pub, truth, {"order": [], "broll": {}}, [])["passed"]


# ---- M16-5b 關卡 ----

def test_levels_bench():
    for seed in range(60):
        p1, t1 = st.build("bench", f"t{seed}", True, 1)
        assert len(t1["boards"]) == 1 and t1["boards"][0]["fault"] == "open" and [f["code"] for f in p1["faults"]] == ["open"]
    p3, t3 = st.build("bench", "t", True, 3)
    assert len(t3["boards"]) == 2 and p3["acts_limit"] == st.ACTS_LIMIT
    ans = {"boards": [{"part": b["part"], "fault": b["fault"]} for b in t3["boards"]]}
    acts = [{"board": i} for i in (0, 1) for _ in range(st.ACTS_LIMIT)]
    assert st.grade("bench", p3, t3, ans, acts)["passed"]
    assert not st.grade("bench", p3, t3, ans, acts + [{"board": 1}])["passed"]             # 超過次數
    assert not st.grade("bench", p3, t3, ans, acts[1:] + [{"board": 0, "unsafe": True}])["passed"]  # 帶電測電阻


def test_bench_limit_enough():
    """高手關次數上限夠用：固定量 5 個對地電壓＋3 個斷電電阻就能區分全部故障。"""
    probes = [("V", True, p, 0) for p in (2, 3, 4, 5, 6)] + [("R", False, 3, 4), ("R", False, 3, 6), ("R", False, 6, 0)]
    assert len(probes) <= st.ACTS_LIMIT
    for vcc in (9.0, 12.0):
        for r1 in (470.0, 680.0, 1000.0):
            for r2 in (10000.0, 15000.0):
                for r3 in (4700.0, 10000.0):
                    sigs = [tuple(st.measure(_b(f, vcc=vcc, R1=r1, R2=r2, R3=r3), *x)["text"] for x in probes) for f in st.FAULTS]
                    assert len(set(sigs)) == len(sigs)


def test_levels_poster():
    for seed in range(120):
        for lv in (1, 3):
            pub, truth = st.build("poster", f"t{seed}", True, lv)
            assert not st.grade("poster", pub, truth, {"els": pub["init"]}, [])["passed"]
            good = _solve(pub)
            r = st.grade("poster", pub, truth, good, [])
            assert r["passed"] and r["score"] == 100, (pub, r)
            if lv == 1:  # 只改位置就能過
                assert all(pub["init"][k]["size"] == good["els"][k]["size"] and pub["init"][k]["color"] == good["els"][k]["color"] for k in st.ELS)
            else:        # 差 1 就不過（第 2 關容許）
                good["els"]["sub"]["x"] += 1
                assert not st.grade("poster", pub, truth, good, [])["passed"]
                assert st.grade("poster", {**pub, "strict": False}, truth, good, [])["passed"]


def test_timeline_media():
    """每條片段、每個畫面、每個口播人物都有真實的聲音或影片文件（2026-12-20）。"""
    from pathlib import Path
    d = Path(__file__).resolve().parents[2] / "web/src/static/sim/timeline"
    for s in st.SCRIPTS:
        for text, _, shot in [*s["keep"], *((t, x, None) for t, x, _ in s["bad"])]:
            assert (d / f"{st.media_id(text)}.mp3").stat().st_size > 2000, text
            assert not shot or (d / f"{st.media_id(shot)}.mp4").stat().st_size > 10000, shot
        assert all((d / f"{st.media_id(x)}.mp4").exists() for x in [s["title"], *s["extra"]])
    for lv in (1, 2, 3):
        pub, _ = st.build("timeline", "media", True, lv)
        assert pub["host"] and all(x["a"] for x in pub["segs"]) and all(b["v"] for b in pub["brolls"])


def test_levels_timeline():
    for seed in range(60):
        p1, t1 = st.build("timeline", f"t{seed}", True, 1)
        assert len(t1["why"]) == 1 and not p1["brolls"] and not t1["broll"] and len(p1["spec"]) == 3
        r = st.grade("timeline", p1, t1, {"order": t1["order"], "broll": {}}, [])
        assert r["passed"] and r["score"] == 100 and len(r["checks"]) == 4
        assert not st.grade("timeline", p1, t1, {"order": [s["id"] for s in p1["segs"]], "broll": {}}, [])["passed"]
        p3, t3 = st.build("timeline", f"t{seed}", True, 3)
        assert len(t3["why"]) == 5 and len(p3["brolls"]) == 6 and "why" not in json.dumps(p3)
        good = {"order": t3["order"], "broll": t3["broll"]}
        assert st.grade("timeline", p3, t3, good, [])["passed"]
        assert not st.grade("timeline", p3, t3, {**good, "broll": dict(list(t3["broll"].items())[1:])}, [])["passed"]  # 少配一個也不過


# ---- M16-4 light 布光 ----

def test_light_solvable():
    """每種題面參考解滿分、起始布光不通過；答案不下發；前後端公式的基準點正確。"""
    one = {"on": True, "az": 45, "el": 0, "d": 2.0, "p": 25, "soft": True}
    assert abs(sl.stops(sl.face({"key": one}, 1), sl.E0)) < 1e-9 and sl.face({"key": one}, -1) < 1e-9
    seen = set()
    for seed in range(250):
        for lv in (1, 2, 3):
            pub, t = st.build("light", f"t{seed}", True, lv)
            seen.add((t["style"], t["side"], t["f"], t["soft"]))
            assert not {"style", "side", "stops", "soft"} & set(pub) and sl.STYLES[t["style"]]["name"] not in json.dumps(pub, ensure_ascii=False)
            assert not st.grade("light", pub, t, {"lights": pub["init"]}, [])["passed"]
            r = st.grade("light", pub, t, {"lights": sl.ref_lights(t)}, [])
            assert r["passed"] and r["score"] == 100, (t, r)
            assert len(r["checks"]) == (5 if lv == 1 else 8) and pub["meter"] == (lv < 3)
    assert len(seen) == 36


def test_light_grade_rules():
    t = {"style": "rem", "side": 1, "soft": True, "f": "5.6"}
    good = sl.ref_lights(t)
    pub2 = {"init": good, "edit": list(sl.KEYS)}

    def bad(**kw):
        li = {k: {**v, **kw.get(k, {})} for k, v in good.items()}
        return {c["name"] for c in sl.grade({**pub2}, t, li)["checks"] if not c["ok"]}, sl.grade(pub2, t, li)["passed"], sl.grade({**pub2, "strict": True}, t, li)["passed"]
    assert bad() == (set(), True, True)
    assert "主光方向" in bad(key={"az": -45})[0] and not bad(key={"az": -45})[1]
    assert bad(key={"soft": False}) == ({"影子边缘"}, True, False)          # 差一項：進階可過、高手不過
    assert bad(fill={"soft": False}) == ({"辅光"}, True, False)
    assert bad(back={"on": False}) == ({"轮廓光"}, True, False)
    assert {"轮廓光", "灯位不穿帮"} <= bad(back={"el": 0, "az": 180})[0]
    assert not bad(key={"on": False})[1] and not bad(fill={"on": False})[1]
    assert not any(sl.grade(pub2, t, {k: {**v, "on": False} for k, v in good.items()})["checks"][i]["ok"] for i in range(7))
    s = {"style": "split", "side": -1, "soft": False, "f": "8"}              # 側光且關輔燈：暗面完全無光，不出錯
    li = sl.ref_lights(s)
    r = sl.grade(pub2, s, {**li, "fill": {**li["fill"], "on": False}})
    assert not r["passed"] and "完全没有光" in r["checks"][4]["msg"]
    # 第 1 關只認主燈；亂填的值一律拒絕
    p1, t1 = st.build("light", "x", True, 1)
    li = sl.clean({"lights": {"key": sl.ref_lights(t1)["key"], "fill": {"on": False}}}, p1)
    assert li["fill"] == p1["init"]["fill"] and sl.grade(p1, t1, li)["passed"]
    for x in ({}, {"lights": 1}, {"lights": {"key": {**good["key"], "p": 33}}}, {"lights": {"key": {**good["key"], "az": [1]}}}, {"lights": {"key": {**good["key"], "d": True}}}):
        with pytest.raises(Exception):
            st.grade("light", p1, t1, x, [])


def test_light_atlas_files():
    """照明圖集在倉庫內，格數與方位、高度一致，單張不超過 600KB。"""
    from pathlib import Path

    from PIL import Image
    d = Path(__file__).resolve().parents[2] / "web/src/static/sim"
    for n, size in (("base", (240, 300)), ("soft", (240 * 13, 900)), ("hard", (240 * 13, 900))):
        f = d / f"light_{n}.jpg"
        assert Image.open(f).size == size and f.stat().st_size < 600_000


# ---- M17-12b pcb 佈線 ----

def test_pcb_all_layouts_solvable():
    """每種板子都佈得通，且參考解在最嚴的電流下滿分；焊盤不重疊、不落在禁佈區。"""
    from itertools import product
    for pin, flip, order, side, mirror, drop, (ant, nsig) in product(range(4), (False, True), range(4), (False, True), (False, True), range(3), ((0, 1), (2, 2), (3, 2))):
        p = (pin, flip, order, side, mirror, drop, 0, ant, nsig)
        b = sp.layout(p)
        for c in range(3):
            xy = [q[:2] for q in sp._pads(b, c)]
            assert len(set(xy)) == len(xy) and not set(xy) & sp._ban(b), p
        near = [((c[0][0] - b["pin"][0]) ** 2 + (c[0][1] - b["pin"][1]) ** 2) ** .5 * sp.PITCH <= sp.CAP_MAX for c in b["caps"]]
        assert [i for i, x in enumerate(near) if x] == [b["near"]], p      # 只有一個位置合格
        r = sp.route(p, 2)
        assert r, p
        pub = {"cap": None, "caps": b["caps"]}
        assert sp.grade(pub, {"p": p, "amp": 2}, sp.clean(r, pub))["score"] == 100, p


def test_pcb_levels_and_rules():
    for seed in range(120):
        for lv in (1, 2, 3):
            pub, t = st.build("pcb", f"t{seed}", True, lv)
            assert "near" not in pub and "pin" not in pub and pub["rats"] == (lv < 3)
            assert not st.grade("pcb", pub, t, {"cap": 0, "edges": [], "vias": []}, [])["passed"]
            good = sp.route(t["p"], t["amp"])
            r = st.grade("pcb", pub, t, good, [])
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 5, 2: 6, 3: 8}[lv], (t, r)

    def bad(ans, pb=None):
        g = st.grade("pcb", pb or pub, t, {**good, **ans}, [])
        return {c["name"] for c in g["checks"] if not c["ok"]}, g["passed"]
    while True:  # 找一塊 2 A、有過孔的高手關
        seed += 1
        pub, t = st.build("pcb", f"t{seed}", True, 3)
        good = sp.route(t["p"], t["amp"])
        if t["amp"] == 2 and good["vias"]:
            break
    b = sp.layout(t["p"])
    thin = [[*e[:4], 1 if e[4] else 0] for e in good["edges"]]
    assert bad({"edges": thin}) == ({"电源线宽"}, False) and bad({"edges": thin}, {**pub, "strict": False}) == ({"电源线宽"}, True)
    assert "铜间距" in bad({"edges": [[*e[:4], 3] for e in good["edges"]]})[0]              # 全部用最寬的線：間距不夠
    assert "全部连通" in bad({"vias": []})[0] and not bad({"edges": good["edges"][1:]})[1]
    far = next(i for i in range(3) if i != b["near"])
    assert "去耦电容位置" in bad({"cap": far})[0] and {"去耦电容位置", "全部连通"} & bad({"cap": None})[0] == {"去耦电容位置"}
    assert {"禁布区"} <= bad({"edges": good["edges"] + [[0, 0, 0, 1, 0]]})[0]
    x = min(p[0] for p in b["pads"] if p[3] == "U1")
    col = [[x, y, 1, 0, 0] for y in (5, 6, 7)]                                               # 把左列 4 個腳連在一起
    n, ok = bad({"edges": [e for e in good["edges"] if e[:4] not in [c[:4] for c in col]] + col})
    assert "没有短路" in n and not ok
    many = {(v[0], v[1]) for v in good["vias"]} | {(5, 6), (5, 7), (6, 6), (6, 7), (5, 8), (6, 8)}
    assert "过孔数量" in bad({"vias": [list(v) for v in many]})[0]
    for x in ({"edges": 1}, {"edges": [[11, 0, 0, 0, 0]]}, {"edges": [[0, 13, 1, 0, 0]]}, {"edges": [[0, 0, 0, 2, 0]]}, {"edges": [[0, 0, 0, 0, 9]]},
              {"edges": [[0, 0, True, 0, 0]]}, {"vias": [[12, 0]]}, {"vias": [["a", 0]]}, {"cap": 3}, {"cap": "0"}):
        with pytest.raises(Exception):
            st.grade("pcb", pub, t, {**good, **x}, [])


def test_pcb_gap_geometry():
    """間距按幾何算：相鄰兩格平行的 1.0 mm 線留 0.5 mm，1.5 mm 線只剩 0。"""
    b = {"pads": [(0, 5, "A", "J1", False), (0, 6, "B", "J1", False)], "nets": ("A", "B"), "caps": []}
    for w, gap in ((0, 0.5), (2, 0.5), (3, 0.0)):
        r = sp.analyse(b, {"cap": None, "edges": {(0, 5, 0, 0): w, (0, 6, 0, 0): w}, "vias": []})
        assert abs(r["gap"] - gap) < 1e-9 and not r["short"], (w, r)
    r = sp.analyse(b, {"cap": None, "edges": {(0, 5, 0, 0): 3, (0, 6, 0, 1): 3}, "vias": []})       # 不同層不算
    assert r["gap"] > 0.2 and not r["short"]


# ---- M17-12b fw 固件調試 ----

def test_fw_levels_and_rules():
    for b, h in sf.BOUNCE:
        assert sum(b < d <= h for d in sf.DEBS) == 1          # 消抖時間恰好 1 個合格
    for seed in range(150):
        for lv in (1, 2, 3):
            pub, t = st.build("fw", f"t{seed}", True, lv)
            assert (pub["bounce"] is None) == (lv > 1) and not {"table", "cmp", "adc"} & set(pub)
            good = sf.ref(t)
            g = lambda **k: st.grade("fw", pub, t, {**good, **k}, [])  # noqa: E731,B023
            bad = lambda **k: {c["name"] for c in g(**k)["checks"] if not c["ok"]}  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 4, 2: 6, 3: 7}[lv], (t, r)
            assert not st.grade("fw", pub, t, {"pull": "none", "act": 1, "deb": 0, "long": 300, "table": [[i] * len(pub["events"]) for i in range(len(pub["states"]))], "cmp": [0, 0], "adc": 0}, [])["passed"]
            assert "空闲不误触发" in bad(pull="none") and not g(pull="none")["passed"]
            assert not g(act=1 - good["act"])["passed"] and not g(pull={"up": "down", "down": "up"}[good["pull"]])["passed"]
            for d in sf.DEBS:
                want = set() if d == good["deb"] else {"按一次只算一次"} if d < good["deb"] else {"短促按压"}
                assert want <= bad(deb=d) and bool(bad(deb=d)) == bool(want), (t, d, bad(deb=d))
            if lv == 1:
                continue
            for x in sf.LONGS:
                assert bad(long=x) == (set() if x == t["long"] else {"长按判定"}), (t, x)
            assert bad(cmp=t["cmp"][::-1]) == {"亮度"} and bad(cmp=[c + 5 for c in t["cmp"]]) == set()
            tb = [r[:] for r in t["table"]]
            tb[1][1] = (tb[1][1] + 1) % 3
            assert bad(table=tb) == {"状态切换"} and not g(table=tb)["passed"]
            if lv == 3:
                assert bad(adc=t["adc"] + t["adc_max"] // 20) == {"低电量保护"} and not g(adc=0)["passed"] and 0 < t["adc"] < t["adc_max"]
    for x in ({"pull": "x"}, {"act": 2}, {"act": True}, {"deb": 7}, {"deb": False}, {"long": 1}, {"table": []}, {"table": [[0, 0, 3]] * 3}, {"table": [[0, 0]] * 3},
              {"cmp": [1]}, {"cmp": ["1", 2]}, {"adc": -1}, {"adc": None}):
        with pytest.raises(Exception):
            st.grade("fw", pub, t, {**good, **x}, [])


# ---- M17-12b cad 外殼建模 ----

def test_cad_levels_and_rules():
    far = set()
    for seed in range(200):
        for lv in (1, 2, 3):
            pub, t = st.build("cad", f"t{seed}", True, lv)
            b, q, good = pub["board"], pub["need"], sc.ref(pub)
            far |= {(lv, b["mx"]["from"]), (lv, b["my"]["from"])}
            assert not t and len(pub["ports"]) == lv - 1 and pub["fit"] == (lv < 3)
            assert len({p["f"] for p in pub["ports"]}) == lv - 1
            hx, hy = sc.holes0(b)
            assert 3.5 <= hx <= 6 and 3.5 <= hy <= 6 and 3.5 <= b["L"] - hx - b["dx"] <= 6 and 3.5 <= b["W"] - hy - b["dy"] <= 6
            g = lambda **k: st.grade("cad", pub, t, {**good, **k}, [])  # noqa: E731,B023
            bad = lambda **k: {c["name"] for c in g(**k)["checks"] if not c["ok"]}  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 3, 2: 9, 3: 10}[lv], (pub, r)
            assert not st.grade("cad", pub, t, pub["init"], [])["passed"]
            assert not g(L=b["L"], W=b["W"])["passed"] and "左右间隙" in bad(L=b["L"])
            assert {"左右间隙"} <= bad(x=good["x"] + 0.5) and {"前后间隙"} <= bad(y=good["y"] - 0.5) and bad(dx=b["dx"] + 0.5) == {"螺丝孔对位"}
            assert bad(L=good["L"] + 0.2, x=good["x"] + 0.1) == set()
            if lv == 1:
                assert g(H=1, t=9)["passed"]   # 固定尺寸以題目為準
                continue
            assert bad(t=q["t"] - 0.2) >= {"壁厚"}
            # 壁厚多 0.4：其他尺寸都跟著改對，仍超用料
            p2 = {**pub, "need": {**q, "t": q["t"] + 0.4}}
            assert {c["name"] for c in st.grade("cad", pub, t, sc.ref(p2), [])["checks"] if not c["ok"]} == {"塑料用量"}
            assert bad(h=b["pin"], H=good["H"] - 1, cuts=[{**c, "z": c["z"] - 1} for c in good["cuts"]]) == {"底部空间"}
            assert bad(H=good["H"] + 0.5) == set() and bad(H=good["H"] - 1) == {"顶部空间"} and "顶部空间" in bad(H=good["H"] + 1)
            assert bad(D=good["D"] + 1.5) == set() and bad(D=good["D"] + 2) == {"螺丝柱"} and bad(D=good["D"] - 0.5) == {"螺丝柱"}
            for d in sc.DRILLS:
                assert ("螺丝柱" in bad(d=d)) == (d != q["drill"])
            cut = lambda **k: bad(cuts=[{**good["cuts"][0], **k}, *good["cuts"][1:]])  # noqa: E731,B023
            name = {pub["ports"][0]["name"] + "开口"}
            c0 = good["cuts"][0]
            assert cut(p=c0["p"] + 0.2) == set() and cut(p=c0["p"] + 0.5) == cut(z=c0["z"] - 0.5) == cut(w=c0["w"] + 2) == cut(f="") == name
            assert cut(f={"front": "back", "back": "front", "left": "right", "right": "left"}[c0["f"]]) == name
    assert {(2, "right"), (3, "right"), (3, "back"), (2, "left")} <= far and (1, "right") not in far and (2, "back") not in far
    for x in ({"L": -1}, {"L": "9"}, {"t": True}, {"H": float("nan")}, {"H": float("inf")}, {"d": None}, {"cuts": []}, {"cuts": [1, 2]}, {"cuts": [{**c, "f": "top"} for c in good["cuts"]]},
              {"cuts": [{"f": "front"}] * 2}):
        with pytest.raises(Exception):
            st.grade("cad", pub, t, {**good, **x}, [])


def test_cad_volume():
    c = {"L": 10, "W": 10, "H": 10, "t": 1, "h": 2, "D": 3, "d": 1, "x": 3, "y": 3, "dx": 4, "dy": 4, "cuts": [{"f": "front", "p": 5, "z": 5, "w": 2, "h": 3}]}
    assert abs(sc.volume(c) - (1000 - 8 * 8 * 9 + 4 * math.pi / 4 * 8 * 2 - 6)) < 1e-9


# ---- M17-12b qc AI 圖質檢 ----

def test_qc_assets():
    """素材齊全、判定框在圖內、重疊關係對稱；單獨貼上每種失真後圖確實變了。"""
    reg = sq.regions()
    assert set(reg) == set(sq.SCENES)
    for s, (_, facts, info) in sq.SCENES.items():
        assert set(reg[s]) == set(info) and len(facts) == 3 and set(sq.EASY[s]) <= set(info)
        assert sq.image(f"ref_{s}")[:2] == b"\xff\xd8"
        base = sq._compose(s, ())
        for f, v in reg[s].items():
            assert all(0 <= a < b <= 1 for x in v["box"] for a, b in ((x[0], x[2]), (x[1], x[3]))), (s, f)
            assert all(f in reg[s][w]["clash"] for w in v["clash"])
            assert set(info[f][0]) <= {c[0] for c in sq.CATS}
            assert sq._compose(s, (f,)) != base
            # 看得見的改動大多落在判定框附近：中心點在某個框內
            x0, y0, x1, y1 = v["seen"]
            assert sq._inside({"x": (x0 + x1) / 2, "y": (y0 + y1) / 2}, v["box"]), (s, f, v)


def test_qc_key():
    n = b"123456"
    for s, v in sq.SCENES.items():
        fs = list(v[2])
        for pick in ([], fs[:1], fs[-2:], fs):
            k = sq.encode(s, pick, n)
            assert sq.decode(k) == (s, tuple(pick)) and s not in k
            assert sq.decode(("A" if k[0] != "A" else "B") + k[1:]) is None
    assert sq.encode("radio", ["text"], n)[8:12] != sq.encode("radio", ["text"], b"654321")[8:12]
    for x in ("", "a" * 19, "a" * 20, "ref_../x", "../../etc/passwd", "ref_radio/..", "é" * 20):
        assert sq.image(x) is None


def test_qc_levels_and_rules():
    cleans = 0
    for seed in range(150):
        for lv in (1, 2, 3):
            pub, t = st.build("qc", f"t{seed}", True, lv)
            n = len(pub["images"])
            assert n == (1 if lv == 1 else 3) and ("total" in pub) == (lv == 1) and all(bool(i["facts"]) == (lv < 3) for i in pub["images"])
            total = sum(len(x["faults"]) for x in t["images"])
            assert total == 3 if lv == 1 else total >= 4, t
            for x, i in zip(t["images"], pub["images"]):
                assert sq.decode(i["src"].split("/")[-1][:-4]) == (x["scene"], tuple(f for f in sq.SCENES[x["scene"]][2] if f in x["faults"]))
                assert all(b not in sq.regions()[x["scene"]][a]["clash"] for a in x["faults"] for b in x["faults"])
            assert not any(x["scene"] in json.dumps({k: v for k, v in pub.items() if k != "images"}) for x in t["images"])
            good = sq.ref(t)
            g = lambda a: st.grade("qc", pub, t, a, [])  # noqa: E731,B023
            cp = lambda: json.loads(json.dumps(good))  # noqa: E731,B023
            bad = lambda a: {c["name"] for c in g(a)["checks"] if not c["ok"]}  # noqa: E731
            r = g(good)
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (3 if lv == 1 else 5), (t, r)
            assert all(f["found"] for x in r["reveal"] for f in x["faults"])
            assert not g({"images": [{"ok": False, "marks": []}] * n})["passed"] and not g({"images": [{"ok": True, "marks": []}] * n})["passed"]
            # 點在左上角的牆上＝誤標：一處可以，兩處不行；高手關一處都不行
            k = next(i for i, x in enumerate(t["images"]) if 0 < len(x["faults"]) < 5)
            a = cp()
            a["images"][k]["marks"].append({"x": .05, "y": .03, "cat": "light"})
            assert bad(a) == ({"没有误标"} if lv == 3 else set())
            a["images"][k]["marks"].append({"x": .9, "y": .05, "cat": "light"})
            assert bad(a) == {"没有误标"}
            # 漏一處
            for i, x in enumerate(t["images"]):
                for j, f in enumerate(x["faults"]):
                    a = cp()
                    m = a["images"][i]["marks"].pop(j)
                    if any(sq._inside(q, sq.regions()[x["scene"]][f]["box"]) for q in a["images"][i]["marks"]):
                        continue
                    b = bad(a)
                    key = sq.SCENES[x["scene"]][2][f][2]
                    assert ("失真找全" in b) == (lv != 2) and ("关键问题没漏" in b) == (lv > 1 and key), (f, b)
                    assert ("交付判断" in b) == (lv > 1 and len(x["faults"]) == 1)
                    # 類型選錯一處：只有高手關不行（同一點可能落在兩個框裡，跳過）
                    if sum(sq._inside(m, sq.regions()[x["scene"]][w]["box"]) for w in x["faults"]) == 1:
                        a = cp()
                        a["images"][i]["marks"][j]["cat"] = next(c[0] for c in sq.CATS if c[0] not in sq.SCENES[x["scene"]][2][f][0])
                        assert bad(a) == ({"类型判断"} if lv == 3 else set())
            for i, x in enumerate(t["images"]):
                if not x["faults"]:
                    cleans += 1
                    a = cp()
                    a["images"][i] = {"ok": False, "marks": []}
                    assert bad(a) == {"交付判断"}
                    a["images"][i] = {"ok": False, "marks": [{"x": .05, "y": .03, "cat": "light"}]}
                    assert "交付判断" in bad(a)
            # 網格亂點不能過關
            a = {"images": [{"ok": False, "marks": [{"x": .2 + .3 * (q % 3), "y": .4 + .25 * (q // 3), "cat": "shape"} for q in range(6)]} for _ in range(n)]}
            assert not g(a)["passed"]
    assert cleans > 50
    m = {"x": .5, "y": .5, "cat": "text"}
    for x in ({}, {"images": []}, {"images": [1, 2, 3]}, {"images": [{"ok": 1, "marks": []}] * 3}, {"images": [{"ok": False, "marks": [{**m, "x": 2}]}] * 3}, {"images": [{"ok": False, "marks": [{**m, "cat": "x"}]}] * 3},
              {"images": [{"ok": False, "marks": [m] * 7}] * 3}, {"images": [{"ok": False, "marks": [{**m, "y": float("nan")}]}] * 3}, {"images": [{"ok": False, "marks": [{**m, "y": True}]}] * 3}):
        with pytest.raises(Exception):
            st.grade("qc", pub, t, x, [])


def test_qc_image_api():
    d = client.post("/api/arena/qc/new?level=1").json()
    im = d["data"]["images"][0]
    r = client.get(im["src"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "immutable" in r.headers["cache-control"] and 40_000 < len(r.content) < 400_000
    assert client.get(im["ref"]).status_code == 200 and client.get("/api/sim/qc/" + "a" * 20 + ".jpg").status_code == 404


# ---- M17-12b shot AI 鏡頭驗收 ----

def test_shot_assets():
    """素材齊全：每種瑕疵的補丁貼上後畫面確實變了，正常幀不受影響；閃爍只改亮度。"""
    idx = sh.index()
    assert set(idx) == set(sh.SCENES)
    for s, (_, _, facts, info) in sh.SCENES.items():
        assert set(idx[s]) == set(info) - {"flicker"} and set(info) <= set(sh.KINDS) and len(facts) == 2
        base = Image.open(io.BytesIO(sh._sheet(s, 4, ())))
        assert base.size == (sh.W * sh.COLS, sh.H * 8)
        cell = lambda im, i: im.crop((i % 6 * sh.W, i // 6 * sh.H, (i % 6 + 1) * sh.W, (i // 6 + 1) * sh.H))  # noqa: E731
        diff = lambda a, b: sum(ImageStat.Stat(ImageChops.difference(a, b)).mean)  # noqa: E731
        for k, v in idx[s].items():
            fr = sorted(v["frames"])
            assert set(v["bad"]) <= set(fr) and v["bad"] == list(range(v["bad"][0], v["bad"][-1] + 1)) and len(fr) == fr[-1] - fr[0] + 1
            a, b = (fr[0], fr[-1] + 1) if k in ("phys", "clip") else (20, 30)
            im = Image.open(io.BytesIO(sh._sheet(s, 4, ((k, a, b),))))
            mid = (v["bad"][0] + v["bad"][-1]) // 2 if k in ("phys", "clip") else 25
            assert diff(cell(im, mid - 4), cell(base, mid - 4)) > .25, (s, k)
            assert all(diff(cell(im, f - 4), cell(base, f - 4)) < .05 for f in range(4, 52) if not a <= f < b), (s, k)
        im = Image.open(io.BytesIO(sh._sheet(s, 4, (("flicker", 10, 14),))))
        assert diff(cell(im, 6), cell(base, 6)) > 20 and diff(cell(im, 5), cell(base, 5)) < .05 and diff(cell(im, 10), cell(base, 10)) < .05


def test_shot_key():
    fs = [{"kind": "text", "a": 9, "b": 15}, {"kind": "ident", "a": 30, "b": 55}]
    k = sh.encode("robot", 7, fs, b"123456")
    assert sh.decode(k) == ("robot", 7, (("text", 9, 15), ("ident", 30, 55))) and len(k) == 36 == len(sh.encode("tea", 0, [], b"123456"))
    assert sh.decode(("A" if k[0] != "A" else "B") + k[1:]) is None
    for x in ("", "a" * 35, "a" * 36, "../../etc/passwd", "é" * 36):
        assert sh.image(x) is None


def test_shot_levels_and_rules():
    cleans, kinds = 0, set()
    for seed in range(200):
        for lv in (1, 2, 3):
            pub, t = st.build("shot", f"t{seed}", True, lv)
            n = len(pub["shots"])
            assert n == (1 if lv == 1 else 3) and ("total" in pub) == (lv == 1) and all(bool(x["facts"]) == (lv < 3) for x in pub["shots"])
            assert [x["use"] for x in t["shots"]].count("redo") == (0 if lv == 1 else 1)
            assert "faults" not in json.dumps(pub) and '"use"' not in json.dumps(pub)
            for x, p in zip(t["shots"], pub["shots"]):
                s, off, fs = sh.decode(p["src"].split("/")[-1][:-4])
                assert (s, off) == (x["scene"], x["off"]) and [f[0] for f in fs] == [f["kind"] for f in x["faults"]]
                kinds |= {(s, f[0]) for f in fs}
                top = max(b - a for a, b in sh.runs(x["faults"]))
                assert top >= x["need"] + 3 if x["use"] == "cut" else top <= x["need"] - 4
                for f, g in zip(x["faults"], x["faults"][1:]):
                    assert g["bad"][0] - f["bad"][1] >= 4
                assert all(2 <= f["bad"][0] < f["bad"][1] <= sh.N and f["bad"][1] - f["bad"][0] >= 3 for f in x["faults"]), x
            good = sh.ref(t)
            g = lambda a: st.grade("shot", pub, t, a, [])  # noqa: E731,B023
            cp = lambda: json.loads(json.dumps(good))  # noqa: E731,B023
            bad = lambda a: {c["name"] for c in g(a)["checks"] if not c["ok"]}  # noqa: E731
            r = g(good)
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == 5 and all(f["found"] for x in r["shots"] for f in x["faults"]), (t, r)
            for use in ("", "cut", "redo"):      # 不看片、全選同一個結論都不能過
                assert not g({"shots": [{"marks": [], "use": use, "in": 0, "out": 47}] * n})["passed"]
            spam = [{"t": x, "cat": "text"} for x in range(4, 48, 8)]
            assert not g({"shots": [{**x, "marks": spam} for x in good["shots"]]})["passed"]
            for i, x in enumerate(t["shots"]):
                cleans += not x["faults"]
                a = cp()
                a["shots"][i]["use"] = "redo" if x["use"] == "cut" else "cut"
                assert "能用还是重做" in bad(a)
                for j, f in enumerate(x["faults"]):
                    a = cp()
                    a["shots"][i]["marks"].pop(j)
                    assert bad(a) == (set() if lv == 2 else {"瑕疵找全"})
                    a = cp()
                    a["shots"][i]["marks"][j]["cat"] = "clip" if f["kind"] != "clip" else "text"
                    assert bad(a) == ({"类型判断"} if lv == 3 else set())
                    if x["use"] == "cut":        # 截取範圍壓到瑕疵
                        a = cp()
                        a["shots"][i].update({"in": max(0, f["bad"][0] - 20), "out": f["bad"][0] + 1})
                        assert "截取的范围" in bad(a)
                if x["use"] == "cut":
                    a = cp()
                    c = a["shots"][i]
                    c["out"] = c["in"] + x["need"] - 1
                    assert bad(a) == set()
                    c["out"] -= 1
                    assert bad(a) == {"截取的范围"}
                    c["in"], c["out"] = 30, 10
                    assert bad(a) == {"截取的范围"}
                free = [f for f in range(sh.N) if all(not y["bad"][0] - 1 <= f <= y["bad"][1] for y in x["faults"])]
                a = cp()
                a["shots"][i]["marks"].append({"t": free[0], "cat": "text"})
                assert bad(a) == ({"没有误标"} if lv == 3 else set())
                a["shots"][i]["marks"].append({"t": free[1], "cat": "text"})
                assert bad(a) == {"没有误标"}
    assert cleans > 30 and kinds == {(s, k) for s, v in sh.SCENES.items() for k in v[3]}
    ok = {"marks": [], "use": "cut", "in": 0, "out": 47}
    m = {"t": 3, "cat": "text"}
    for x in ({}, {"shots": []}, {"shots": [1, 2, 3]}, *({"shots": [{**ok, **y}] * 3} for y in (
            {"use": "x"}, {"use": None}, {"in": -1}, {"out": 48}, {"in": True}, {"in": 1.5}, {"marks": [m] * 7}, {"marks": [{**m, "t": 48}]}, {"marks": [{**m, "cat": "x"}]}, {"marks": None}))):
        with pytest.raises(Exception):
            st.grade("shot", pub, t, x, [])


def test_shot_image_api():
    d = client.post("/api/arena/shot/new?level=1").json()
    r = client.get(d["data"]["shots"][0]["src"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "immutable" in r.headers["cache-control"] and 200_000 < len(r.content) < 1_600_000
    assert client.get("/api/sim/shot/" + "a" * 36 + ".jpg").status_code == 404


# ---- M17-12b matte 摳圖合成 ----

def _bad(r):
    return {c["name"] for c in r["checks"] if not c["ok"]}


def test_matte_assets():
    """素材齊全：照片、輪廓、場景；馬克杯和茶壺有把手孔，瓶子沒有；影子濃淡在合理範圍；產品底部中心落在輪廓內。"""
    idx = sm.index()
    assert len(idx["photos"]) == 9 and len(idx["scenes"]) == 27
    for p in sm.PRODUCTS:
        for i in range(3):
            real, hole = sm.outline(p, i)
            assert bool(hole) == (p != "bottle") and all(.01 < v < .99 for q in real for v in q)
            assert sm.image(f"photo_{p}_{i}")[:2] == b"\xff\xd8"
            bx, by, f = sm.photo_base(p, i)
            xs, ys = [q[0] for q in real], [q[1] for q in real]
            assert min(xs) < bx < max(xs) and max(ys) - .16 < by < max(ys) + .01, (p, i, by, max(ys))
            assert abs((max(xs) - min(xs)) / f - {"bottle": 1.06, "mug": 1.34, "teapot": 2.2}[p]) < .16, (p, i, (max(xs) - min(xs)) / f)
    assert all(.2 < v["dark"] < .8 and 120 < v["white"] < 250 for v in idx["scenes"].values())


def test_matte_key_and_projection():
    t = {"prod": "mug", "theme": "stone", "pitch": 1, "light": 2, "mirror": True, "temp": -4, "bright": -3}
    k = sm.encode(t, b"123456")
    assert sm.decode(k) == ("stone", 1, 2, True, -4, -3, "mug") and len(k) == 28
    assert sm.decode(("A" if k[0] != "A" else "B") + k[1:]) is None
    for x in ("", "a" * 28, "../../etc/passwd", "photo_mug_3", "photo_x_0", "é" * 28):
        assert sm.image(x) is None
    for i in range(3):      # 投影和反投影互逆；地平線以上沒有桌面
        for g in ((-1, .5), (.4, -1.2), (0, 2)):
            x, y, _ = sm._project(sm.scene_cam(i), (*g, 0), .75)
            assert math.dist(sm.ground(i, x, y), g) < 1e-6
    assert sm.ground(0, .5, 0) is None
    flat = sum(ImageStat.Stat(Image.open(io.BytesIO(sm.image(k))).convert("RGB")).mean[i] * s for i, s in ((2, 1), (0, -1)))
    assert flat > 15        # 偏冷的場景藍多於紅


def test_matte_curve():
    sq4 = [[.2, .2, 0], [.8, .2, 0], [.8, .8, 0], [.2, .8, 0]]
    assert sm.curve(sq4) == [(.2, .2), (.8, .2), (.8, .8), (.2, .8)]
    ring = [[.5 + .3 * math.cos(a * math.pi / 4), .5 + .3 * math.sin(a * math.pi / 4), 1] for a in range(8)]
    assert all(abs(math.dist(p, (.5, .5)) - .3) < .004 for p in sm.curve(ring))     # 8 個圓滑點已很接近圓


def test_matte_levels_and_rules():
    seen = set()
    for seed in range(40):
        for lv in (1, 2, 3):
            pub, t = st.build("matte", f"t{seed}", True, lv)
            seen.add((t["prod"], t["pitch"], t["light"], t["mirror"]))
            assert len(pub["photos"]) == (1 if lv == 1 else 3) and pub["hole"] == (lv > 1)
            txt = json.dumps({k: v for k, v in pub.items() if k != "init"})
            assert "mirror" not in txt and "pitch" not in txt and "light" not in txt
            good = sm.ref(t)
            assert all(len(c[k]) <= sm.PTS_MAX for c in good["cuts"] for k in c)
            g = lambda **kw: st.grade("matte", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (3 if lv == 1 else 9), (t, r["checks"])
            assert not st.grade("matte", pub, t, pub["init"], [])["passed"]
            if seed >= 12:
                continue
            n = good["photo"]
            cut = good["cuts"][n]

            def cuts(**kw):
                c = [{"outer": [], "hole": []} for _ in good["cuts"]]  # noqa: B023
                c[n] = {**cut, **kw}  # noqa: B023
                return c
            mid = [sum(p[i] for p in cut["outer"]) / len(cut["outer"]) for i in (0, 1)]
            grow = lambda k: [[max(0, min(1, mid[i] + (p[i] - mid[i]) * k)) for i in (0, 1)] + [0] for p in cut["outer"]]  # noqa: E731,B023
            assert "边缘抠干净" in _bad(g(cuts=cuts(outer=grow(1.12)))) and "边缘抠干净" in _bad(g(cuts=cuts(outer=grow(.88))))
            assert "背景" in g(cuts=cuts(outer=grow(1.12)))["checks"][0 if lv == 1 else 1]["msg"]
            xs, ys = [p[0] for p in cut["outer"]], [p[1] for p in cut["outer"]]
            box = [[min(xs), min(ys), 0], [max(xs), min(ys), 0], [max(xs), max(ys), 0], [min(xs), max(ys), 0]]
            assert "边缘抠干净" in _bad(g(cuts=cuts(outer=box))) and "边缘抠干净" in _bad(g(cuts=cuts(outer=cut["outer"][:len(cut["outer"]) // 2])))
            assert "大小比例" in _bad(g(size=good["size"] * 1.25)) and "大小比例" in _bad(g(size=good["size"] * .78))
            assert not {"大小比例"} & _bad(g(size=good["size"] * 1.06))
            assert "摆放位置" in _bad(g(y=.12)) or t["pitch"] == 2
            jx, jy, _ = sm._project(sm.scene_cam(t["pitch"]), (*sm.index()["cfg"]["scene"]["ref"], 0), .75)
            assert "摆放位置" in _bad(g(x=1 - jx if t["mirror"] else jx, y=jy / .75))      # 放在白瓷罐上
            assert "摆放位置" in _bad(g(x=.02)) and "摆放位置" in _bad(g(y=1.1))
            if lv == 1:     # 不能改的項目改了也不生效
                assert g(flip=not good["flip"], temp=0, tip=[3, 3])["passed"]
                continue
            assert _bad(g(cuts=cuts(hole=[]))) == {"把手中间抠掉"}
            assert "受光方向" in _bad(g(flip=not good["flip"])) and not g(flip=not good["flip"])["passed"]
            assert _bad(g(temp=0, bright=0)) == {"色调明暗"}
            assert g(temp=0, bright=0)["passed"] == (lv == 2)
            assert "影子方向长短" in _bad(g(tip=[-good["tip"][0], good["tip"][1]])) and "影子方向长短" in _bad(g(tip=[v * 1.6 for v in good["tip"]]))
            assert _bad(g(tip=[v * 1.1 for v in good["tip"]])) == set()
            assert _bad(g(soft=not good["soft"])) == {"影子软硬浓淡"}
            assert not g(temp=0, bright=0, soft=not good["soft"])["passed"]
            other = [{**cut} for _ in good["cuts"]]
            assert "拍摄角度" in _bad(g(photo=(n + 1) % 3, cuts=other))
    assert len({s[0] for s in seen}) == 3 and len({s[1:] for s in seen}) == 18
    ok = pub["init"]
    pt = [.5, .5, 0]
    for x in ({}, *({**ok, **y} for y in ({"photo": 3}, {"photo": True}, {"x": None}, {"x": float("nan")}, {"size": 5}, {"temp": 9}, {"temp": 1.5}, {"dark": 5}, {"tip": [1]}, {"tip": "ab"}, {"flip": 1}, {"soft": None},
                                          {"cuts": []}, {"cuts": [{"outer": [pt] * 61, "hole": []}] * 3}, {"cuts": [{"outer": [[2, 0, 0]], "hole": []}] * 3}, {"cuts": [{"outer": [[.1, .1, 7]], "hole": []}] * 3}))):
        with pytest.raises(Exception):
            st.grade("matte", pub, t, x, [])
    same = {"outer": [pt] * 5, "hole": [pt] * 4}         # 重合的點不會出錯
    assert not st.grade("matte", pub, t, {**ok, "cuts": [same] * 3}, [])["passed"]


def test_matte_image_api():
    d = client.post("/api/arena/matte/new?level=1").json()["data"]
    for u in (d["scene"], d["photos"][0]["src"]):
        r = client.get(u)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and 20_000 < len(r.content) < 500_000
    assert client.get("/api/sim/matte/" + "a" * 28 + ".jpg").status_code == 404


# ---- M17-12b listing 電商主圖 ----

def test_listing_assets_and_boxes():
    """素材齊全、外框比例與圖片一致；文字外框公式與前端 utils/simListing.js 相同。"""
    art = Path(__file__).resolve().parents[2] / "web/src/static/sim/listing"
    assert len(sli.index()) == 9
    for k, d in sli.index().items():
        assert all(0 <= v <= 1 for p in d["poly"] for v in p) and 60 < len(d["poly"]) < 130
        for tint in ("blue", "green", "red"):
            with Image.open(art / f"{k}_{tint}.webp") as im:
                assert im.mode == "RGBA" and abs(im.width / im.height - d["ar"]) < .02
    assert [round(v, 2) for v in sli.text_box("380毫升|大容量", {"x": 4, "y": 5, "size": 10, "rows": 2})] == [4, 5, 38, 25]
    assert [round(v, 2) for v in sli.text_box("380毫升|大容量", {"x": 4, "y": 5, "size": 10, "rows": 1})] == [4, 5, 68, 12.5]
    for d in sli.PRODUCTS.values():     # 文案：對錯不同、長度放得下、每條都能分兩行
        for t in [*(v[2:4] for v in d["topics"].values()), (d["trap"][2],)]:
            assert len(set(t)) == len(t) and all(x.count("|") == 1 and len(x) <= 12 for x in t)
        assert not any(w in x for v in d["topics"].values() for x in (v[2], v[5]) for w in ("最", "第一", "国家级", "顶级"))


def test_listing_levels_and_rules():
    seen = set()
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("listing", f"t{seed}", True, lv)
            seen.add(t["shot"])
            txt = json.dumps(pub)
            assert not any(w in txt for w in ("good", "trap", "extreme", "unproven"))     # 不下發對錯
            good = sli.ref(pub, t)
            g = lambda **kw: st.grade("listing", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (5 if lv == 1 else 12), (t, _bad(r))
            assert not st.grade("listing", pub, t, pub["init"], [])["passed"]
            if seed >= 15:
                continue
            for cid, (kind, topic) in t["lines"].items():       # 只有一條主賣點是對的，其餘都說得出原因
                if (kind, topic) != ("good", t["main"]):
                    c = g(line=cid)["checks"][0]
                    assert not c["ok"] and ("广告法" in c["msg"]) == (kind == "extreme") and ("不符" in c["msg"]) == (kind in ("bad", "trap"))
            p = good["prod"]
            assert "产品完整、占比合适" in _bad(g(prod={**p, "s": pub["rule"]["fill"][0] - 3})) and "产品完整、占比合适" in _bad(g(prod={**p, "s": pub["rule"]["fill"][1] + 3}))
            assert "不被平台挡住" in _bad(g(prod={**p, "y": 70}))
            corner = {**good["t1"], "x": 5 if pub["rule"]["badge"] == "l" else 60, "y": 5}
            assert "不被平台挡住" in _bad(g(t1=corner))
            assert "文字不压图不出界" in _bad(g(t1={**good["t1"], "x": 1})) and "缩略图里看得清" in _bad(g(t1={**good["t1"], "size": 6}))
            b = sli.prod_box(pub["ar"], p)
            assert "文字不压图不出界" in _bad(g(t1={**good["t1"], "x": b[0] + 4, "y": b[1] + b[3] * .5}))
            if lv == 1:     # 不能改的項目改了也不生效
                assert g(bg=0, ink=4, out=3)["passed"]
                continue
            soft = lv == 2      # 進階關容許一項軟指標不達標
            swap = [good["page"][1], good["page"][0], good["page"][2]]
            assert _bad(g(page=swap)) == {"详情页顺序"} and g(page=swap)["passed"] == soft
            assert _bad(g(out=-1)) == {"导出格式"} and g(out=-1)["passed"] == soft and not g(out=-1, page=swap)["passed"]
            assert all((_bad(g(out=i)) == set()) == (i == t["out"]) for i in range(5))
            for cid, (kind, topic) in t["cards"].items():
                if kind != "good" or topic not in t["asks"]:
                    r = g(page=[cid, *good["page"][1:]])
                    assert "详情页内容属实且对题" in _bad(r) and not r["passed"]
            assert "详情页内容属实且对题" in _bad(g(page=good["page"][:2]))
            w = good["white"]
            for kw in ({"bg": 1}, {"mark": True}, {"border": True}, {"shadow": True}):
                assert _bad(g(white={**w, **kw})) == {"白底图干净"} and not g(white={**w, **kw})["passed"]
            assert _bad(g(white={**w, "x": w["x"] + 4})) == {"白底图大小和居中"}
            assert "副卖点选对" in _bad(g(sub=good["line"])) and {"副卖点选对", "文字不压图不出界", "缩略图里看得清"} <= _bad(g(sub=""))
            for i, bg in enumerate(pub["bgs"]):     # 淺底色襯不出白色產品
                if sli.contrast(sli.PRODUCT_WHITE, bg) < sli.SEP:
                    assert "配色清楚" in _bad(g(bg=i))
            if lv == 3:     # 合併問法後的總次數才是真實排序
                assert len(pub["asks"]) == 7 and sum(n for _, n in pub["asks"]) == sum(t["total"].values())
                assert max(n for _, n in pub["asks"]) < t["total"][t["asks"][0]]
            assert sorted(t["total"], key=t["total"].get, reverse=True)[:3] == t["asks"]
            heat = dict(map(tuple, pub["heat"]))
            tp = sli.PRODUCTS[t["shot"].split("_")[0]]
            assert max(heat, key=heat.get) == tp["trap"][0]     # 搜得最多的是產品沒有的功能
            assert sorted((k for k in tp["topics"]), key=lambda k: -heat[tp["topics"][k][0]])[:2] == [t["main"], t["sub"]]  # noqa: B023
    assert len(seen) == 9
    ok = pub["init"]
    nan = float("nan")
    for x in ({}, *({**ok, **y} for y in ({"line": "x"}, {"line": None}, {"line": []}, {"bg": 9}, {"bg": True}, {"ink": -1}, {"prod": {"x": nan, "y": 0, "s": 50}}, {"prod": {"x": 0, "y": 0, "s": 500}},
                                          {"t1": {"x": 1, "y": 1, "size": 5, "rows": 3}}, {"t2": None}, {"white": {}}, {"out": 5}, {"page": ["x"]}, {"page": [1]}, {"page": [good["page"][0]] * 2}, {"page": "ab"}, {"page": [[]]}))):
        with pytest.raises(Exception):
            st.grade("listing", pub, t, x, [])


# ---- M17-12b tone 調色與裁切 ----

def test_tone_math_and_images():
    """調色可逆；下發照片的顏色、歪斜與參數一致；編號看不出參數，改一個字就失效。"""
    t = {"temp": 4, "expo": 3, "con": 4, "sat": 3}
    for c in ((.2, .3, .25), (.7, .6, .5), (.5, .2, .2)):
        assert all(abs(x - y) < 1e-6 for x, y in zip(sto.adjust(sto.spoil(c, t), t), c))
    assert len(sto.index()) == 6 and all(len(d["grid"]) == 36 * 24 and len(d["junk"]) == 2 and len(d["subj"]) > 8 for d in sto.index().values())
    for seed in (1, 2, 3):
        pub, t = sto.build(random.Random(seed), 2)
        key = pub["src"].split("/")[-1][:-4]
        r = client.get(pub["src"])
        assert r.status_code == 200 and client.get(pub["ref"]).status_code == 200 and t["pic"] not in json.dumps(pub)
        assert sto.image(("A" if key[0] != "A" else "B") + key[1:]) is None
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        assert im.size == (sto.PW, sto.PH)
        # 抽查：參考裁切中心、主體中心的顏色，調回來後和原圖小色塊接近（整張平均）
        small = im.resize((36, 24), Image.BOX)
        px = [tuple(v / 255 for v in small.getpixel((x, y))) for x in range(36) for y in range(24)]
        a, b = sto._stats([sto.adjust(c, t) for c in px]), sto._stats([tuple(v / 255 for v in c) for c in sto.index()[t["pic"]]["grid"]])
        assert abs(a["l"] - b["l"]) < 3 and abs(math.log(a["rb"] / b["rb"])) < .12, (t, a, b)
        # 幾何：投影算出的主體範圍裡，確實是主體（和原圖同一位置的顏色一致）
        with Image.open(sto.ASSETS / f"{t['pic']}.jpg") as o:
            raw, n = o.convert("RGB").resize((300, 200), Image.BOX), 0
        poly = sto.index()[t["pic"]]["subj"]
        sm = im.resize((300, 200), Image.BOX)
        for p in poly:
            q = [.5 + (p[0] - .5) * .5 + .25 * (sum(x for x, _ in poly) / len(poly) - .5) * 2, p[1] * .5 + .5 * sum(y for _, y in poly) / len(poly)]
            (u, v), = sto.view_poly([q], t, 0)
            got = sto.adjust(tuple(x / 255 for x in sm.getpixel((int((u + .5) * 300), int((v * 1.5 + .5) * 200)))), t)
            want = raw.getpixel((min(299, int(q[0] * 300)), min(199, int(q[1] * 300))))
            n += max(abs(x * 255 - y) for x, y in zip(got, want)) < 45
        assert n >= len(poly) * .7, (t, n, len(poly))
    assert client.get("/api/sim/tone/" + "a" * 28 + ".jpg").status_code == 404


def test_tone_levels_and_rules():
    seen = set()
    for seed in range(40):
        for lv in (1, 2, 3):
            pub, t = st.build("tone", f"t{seed}", True, lv)
            seen.add((t["pic"], t["mirror"]))
            good = sto.ref(pub, t)
            g = lambda **kw: st.grade("tone", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (4 if lv == 1 else 12), (t, _bad(r))
            assert not st.grade("tone", pub, t, pub["init"], [])["passed"]
            if seed >= 8:
                continue
            assert g(rot=good["rot"] + .5)["checks"][0]["ok"] and "拉直" in _bad(g(rot=good["rot"] + 1)) and "拉直" in _bad(g(rot=-good["rot"]))
            c = good["cover"]
            assert "封面：主体位置" in _bad(g(cover={**c, "x": c["x"] + .12 * c["w"]})) and "封面：主体位置" in _bad(g(cover={**c, "x": c["x"] - .12 * c["w"]}))
            assert "封面：主体完整、大小合适" in _bad(g(cover={**c, "w": c["w"] * .5})) and "封面：主体完整、大小合适" in _bad(g(cover={**c, "w": c["w"] * 1.6}))
            assert "封面：主体完整、大小合适" in _bad(g(cover={**c, "y": .6}))
            if lv == 1:     # 不能改的項目改了也不生效
                assert g(temp=5, ink=3)["passed"]
                continue
            for k, name in (("temp", "冷暖和样片一致"), ("expo", "明暗和样片一致"), ("con", "对比度和样片一致"), ("sat", "饱和度和样片一致")):
                for d in (-1, 1):       # 差一步看不太出來，算對
                    assert name not in _bad(g(**{k: good[k] + d})), (t, k, d)
                for d in (-3, 3):
                    if abs(good[k] + d) <= 8:
                        assert name in _bad(g(**{k: good[k] + d})), (t, k, d)
            for ink in (-1, 4):     # 沒選、灰色都看不清；進階關容許這一項不達標
                r = g(ink=ink)
                assert _bad(r) == {"标题颜色看得清"} and r["passed"] == (lv == 2), (t, ink, r["checks"][-1])
            assert not g(ink=-1, sat=good["sat"] - 3)["passed"]
            b = good["banner"]
            assert "横幅：给标题留位" in _bad(g(banner={**b, "x": b["x"] + (-.45 if t["right"] else .45) * b["w"]}))
            assert "横幅：主体完整、大小合适" in _bad(g(banner={**b, "w": 1.3}))
            if not t["mirror"]:     # 把雜物框進來會被發現
                k, poly = sto.index()[t["pic"]]["junk"][1]
                v = sto.view_poly(poly, t, good["rot"])
                x, y = sum(p[0] for p in v) / len(v), sum(p[1] for p in v) / len(v)
                bad = next(c for c in g(banner={**b, "x": x, "y": y})["checks"] if c["name"] == "横幅：没有杂物")
                assert not bad["ok"] and sto.JUNK[k] in bad["msg"]
    assert len(seen) == 12
    ok, nan = pub["init"], float("nan")
    for x in ({}, *({**ok, **y} for y in ({"rot": nan}, {"rot": 20}, {"rot": True}, {"temp": 1.5}, {"temp": 9}, {"sat": None}, {"cover": {}}, {"cover": {"x": 0, "y": 0, "w": 5}}, {"banner": {"x": nan, "y": 0, "w": 1}}, {"ink": 5}, {"ink": "0"}))):
        with pytest.raises(Exception):
            st.grade("tone", pub, t, x, [])


# ---- M17-12b caption 字幕與混音 ----

def test_caption_audio():
    """口播由程序拼接：每句的位置和音量與答案一致、句間是靜音；編號和頁面數據看不出答案，改一個字就失效。"""
    for seed in range(4):
        pub, t = scap.build(random.Random(seed), 2 + seed % 2)
        key = pub["src"].split("/")[-1][:-4]
        r = client.get(pub["src"])
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
        assert scap.audio(("A" if key[0] != "A" else "B") + key[1:]) is None
        assert len(r.content) == 44 + pub["total"] * scap.TICK * 2
        x = array.array("h", r.content[44:])
        rms = lambda a, b: math.sqrt(sum(v * v for v in x[a * 800:b * 800]) / ((b - a) * 800))  # noqa: E731,B023
        prev, lv = 0, []
        for s, e in t["at"]:
            assert not any(x[prev * 800:s * 800]) and any(x[s * 800:s * 800 + 800])
            prev = e
            lv.append(20 * math.log10(rms(s, e)))
        assert not any(x[prev * 800:])
        i = min(range(6), key=lambda k: t["off"][k])
        assert lv.index(min(lv)) == i and t["off"][i] <= -8
        for w in ("right", "typo", "off", "at"):
            assert w not in pub
        assert (Path(__file__).parents[2] / "web/src" / pub["music"][1:]).exists()
    assert client.get("/api/sim/caption/" + "a" * 48 + ".wav").status_code == 404


def test_caption_levels_and_rules():
    seen = set()
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("caption", f"t{seed}", True, lv)
            seen.add((t["script"], t["voice"]))
            good = scap.ref(pub, t)
            g = lambda **kw: st.grade("caption", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (3 if lv == 1 else 11), (t, _bad(r))
            assert not st.grade("caption", pub, t, pub["init"], [])["passed"]
            assert all(len(set(o)) == 3 for o in pub["opts"])
            if seed >= 12:
                continue
            cue = lambda i, **kw: [{**c, **(kw if k == i else {})} for k, c in enumerate(good["cues"])]  # noqa: E731,B023
            s, e = t["at"][1]
            tol = scap.TOL[lv]
            for d, ok in ((tol, True), (-tol, True), (tol + 1, False), (-tol - 1, False)):
                assert ("字幕出现对准声音" not in _bad(g(cues=cue(1, s=s + d)))) == ok
            assert "字幕消失时间" in _bad(g(cues=cue(1, e=e - 3))) and "字幕消失时间" not in _bad(g(cues=cue(1, e=e - 2)))
            assert "字幕不重叠" in _bad(g(cues=cue(0, e=t["at"][1][0] + 1)))
            if lv == 1:     # 不能改的項目改了也不生效
                assert g(y=10, music=0)["passed"]
                continue
            r = g(cues=cue(5, e=min(pub["total"], t["at"][5][1] + 13)))
            assert _bad(r) == {"字幕消失时间"} and r["passed"] == (lv == 2)
            assert _bad(g(cues=cue(2, pick=(t["right"][2] + 1) % 3))) == {"错字改对"}
            assert _bad(g(y=90)) == {"字幕位置安全"} == _bad(g(y=100 * sum(t["prod"]) / 2 / scap.FH)) == _bad(g(y=5)) == _bad(g(size=7.5))
            assert _bad(g(size=4.5)) == {"字号看得清"}
            assert "人声平稳" in _bad(g(clip=[0] * 6)) and "人声平稳" in _bad(g(clip=[v + (5 if v < 5 else -5) * (i == 3) for i, v in enumerate(good["clip"])]))
            assert "说话时音乐让开" in _bad(g(duck=0)) and "空档音乐回来" in _bad(g(music=-19, duck=0)) and "说话时音乐让开" not in _bad(g(music=-19, duck=0))
            assert _bad(g(master=good["master"] + 2)) >= {"整体响度"} and _bad(g(master=good["master"] - 2)) == {"整体响度"}
            assert "峰值不爆音" in _bad(g(master=good["master"] + 6))
    assert len(seen) == 6
    ok, nan = pub["init"], float("nan")
    c0 = ok["cues"]
    for x in ({}, *({**ok, **y} for y in ({"cues": c0[:5]}, {"cues": [{**c0[0], "s": 2.5}, *c0[1:]]}, {"cues": [{**c0[0], "s": 50, "e": 50}, *c0[1:]]}, {"cues": [{**c0[0], "pick": 3}, *c0[1:]]}, {"y": nan}, {"size": True}, {"clip": [0]}, {"clip": [0] * 5 + [13]}, {"music": 1}, {"duck": -1}, {"master": None}))):
        with pytest.raises(Exception):
            st.grade("caption", pub, t, x, [])


# ---- M17-12b story 腳本與分鏡 ----

def test_story_levels_and_rules():
    seen, web = set(), Path(__file__).parents[2] / "web/src/static/sim/story"
    assert all((web / f"{v['f']}.svg").exists() for v in sst.index().values())
    for d in sst.PRODUCTS.values():       # 參考口播在最慢語速下也說得完；「太長」的在最快語速下也超過上限
        assert sst.need(d["reveal"], 4.5) <= 3 and len(d["topics"]) == 5
        for v in d["topics"].values():
            assert sst.need(v[2], 4.5) <= 3 and max(sst.need(v[3], 4.5), sst.need(v[4], 4.5)) <= 5 < sst.need(v[5], 5)
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("story", f"t{seed}", True, lv)
            seen.add(t["prod"])
            good = sst.ref(pub, t)
            g = lambda **kw: st.grade("story", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (4 if lv == 1 else 11), (t, _bad(r))
            assert not st.grade("story", pub, t, pub["init"], [])["passed"]
            assert len({x["id"] for k in ("hooks", "points", "ctas", "pics") for x in pub[k]}) == sum(len(pub[k]) for k in ("hooks", "points", "ctas", "pics"))
            for w in ("topic", "kind", "key", "cant", "vague", "u_", "c_h", "x_"):      # 下發內容看不出答案
                assert w not in json.dumps(pub, ensure_ascii=False)
            if seed >= 15:
                continue
            pid = lambda group, *v: [i for i, x in t[group].items() if tuple(x[:len(v)]) == v]  # noqa: E731,B023
            p = good["points"]
            for h in t["hooks"]:
                assert _bad(g(hook=h)) >= set() if h == good["hook"] else "开头说中买家的问题" in _bad(g(hook=h))
            assert all("结尾只请观众做一件事" in _bad(g(cta=c)) for c in t["ctas"] if c != good["cta"])
            swap = g(points=[p[1], p[0], p[2]])
            assert "卖点顺序" in _bad(swap) and "卖点和产品资料一致" not in _bad(swap)
            k = t["points"][pid("points", "bad")[0]][1]
            wrong = [pid("points", "bad", k)[0] if t["points"][x][1] == k else x for x in p]
            assert "卖点和产品资料一致" in _bad(g(points=wrong)) and "卖点顺序" not in _bad(g(points=wrong))
            if lv == 1:     # 入門關的畫面和秒數改了也不生效
                assert g(cells=pub["init"]["cells"])["passed"]
                continue
            cells = lambda i, **kw: [{**c, **(kw if j == i else {})} for j, c in enumerate(good["cells"])]  # noqa: E731,B023
            # 調換卖點順序時連畫面一起換：只錯順序一項，進階關仍可過
            c = good["cells"]
            both = g(points=[p[1], p[0], p[2]], cells=[c[0], c[1], c[3], c[2], c[4], c[5]])
            assert _bad(both) == {"卖点顺序"} and both["passed"] == (lv == 2)
            assert _bad(g(cells=cells(3, pic=pid("pics", "cant")[0]))) >= {"画面都拍得到"} <= _bad(g(cells=cells(3, pic=pid("pics", "vague")[0])))
            other = cells(3, pic=c[4]["pic"], **{q: c[4][q] for q in "xyh"})
            assert _bad(g(cells=other)) == {"画面配合台词"}
            # 亮產品和結尾的畫面對調也算對（題面沒有規定），同一張用兩次不算
            frame = lambda i, j: {**c[i], **{q: c[j][q] for q in ("pic", "x", "y", "h")}}  # noqa: E731,B023
            assert g(cells=[c[0], frame(1, 5), *c[2:5], frame(5, 1)])["score"] == 100
            assert _bad(g(cells=[*c[:5], frame(5, 1)])) == _bad(g(cells=[c[0], frame(1, 5), *c[2:]])) == {"画面配合台词"}
            lk = pid("points", "long")[0]
            longer = g(points=[lk if t["points"][x][1] == t["points"][lk][1] else x for x in p])
            assert "台词说得完" in _bad(longer)
            assert "台词说得完" in _bad(g(cells=cells(2, sec=1.0)))
            assert "节奏紧凑" in _bad(g(cells=cells(0, sec=3.5))) and "节奏紧凑" in _bad(g(cells=cells(5, sec=5.5)))
            assert "总时长" in _bad(g(cells=cells(5, sec=12.0)))
            # 取景：推到主體出框、被遮擋、拉到最遠
            key = sst.index()[t["pics"][c[5]["pic"]][2]]["key"]
            assert "主体完整、不被挡住" in _bad(g(cells=cells(5, h=24.0)))
            x = {"h": 80.0, "x": 40.0, "y": max(0.0, key[1] + key[3] - 79.0)}
            assert "主体完整、不被挡住" in _bad(g(cells=cells(5, **x)))
            x1, y1, x2, y2 = sst.safe(pub["rule"], c[5])
            assert x1 <= key[0] and key[0] + key[2] <= x2 and y1 <= key[1] and key[1] + key[3] <= y2
    assert seen == set(sst.PRODUCTS)
    rule = {"top": 10, "bottom": 20, "right": 20, "left": 0}        # 框 90×160 的簡單數：可用 72×112
    c0 = {"x": 0.0, "y": 0.0, "h": 160.0}
    assert sst.view(rule, c0, [10, 20, 36, 28]) == ([], 50) and sst.view(rule, c0, [60, 20, 20, 20])[0] == ["被右侧按钮挡住"]
    assert sst.view(rule, c0, [10, 5, 20, 20])[0] == ["被顶部栏挡住"] and sst.view(rule, c0, [10, 120, 20, 20])[0] == ["被底部文案挡住"] and sst.view(rule, c0, [80, 20, 20, 20])[0] == ["主体被切掉了"]
    ok, nan = pub["init"], float("nan")
    z = ok["cells"]
    for x in ({}, *({**ok, **y} for y in ({"hook": "zz"}, {"hook": p[0]}, {"points": [p[0], p[0]]}, {"points": [""]}, {"points": [*p, pid("points", "bad")[0]]}, {"cta": 1}, {"cells": z[:5]}, *({"cells": [{**z[0], **q}, *z[1:]]} for q in ({"pic": "no"}, {"h": nan}, {"h": 147}, {"x": 200}, {"y": 5}, {"sec": 2.3}, {"sec": True}, {"sec": 99}))))):
        with pytest.raises(Exception):
            st.grade("story", pub, t, x, [])


# ---- M17-12b draft AI 腳本把關 ----

def test_draft_levels_and_rules():
    seen = set()
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("draft", f"t{seed}", True, lv)
            good = sdr.ref(pub, t)
            g = lambda **kw: st.grade("draft", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 5, 2: 11, 3: 11}[lv], (t, _bad(r))
            assert not st.grade("draft", pub, t, pub["init"], [])["passed"]
            assert len(good["edits"]) == {1: 3, 2: 3, 3: 6}[lv] and all(x["ok"] for x in r["draft"]["rows"])
            txt = json.dumps({k: v for k, v in pub.items() if k != "why"}, ensure_ascii=False)     # 下發內容看不出答案
            assert not any(f'"{w}' in txt for w in ("good", "same", "fact\"", "fake", "extreme", "repeat", "cliche", "cant", "vague", "mismatch", "leak", "own", "kinds"))
            ids = [x["id"] for rows in pub["pool"].values() for x in rows] + [o["id"] for s in pub["slots"] for o in s["opts"]]
            assert len(set(ids)) == len(ids)
            old, sec = sdr.draft(pub, good["ask"])
            seen |= {t["kinds"][p][i] for p, i in old.items()}
            # 每個部位逐個換：只有合格的能過；合格但只是換個說法，算多餘的修改
            for p, rows in pub["pool"].items():
                if lv == 1 and p[0] == "p":
                    assert len(rows) == 1
                    continue
                assert sum(t["kinds"][p][x["id"]] == "good" for x in rows) == 1 and len(rows) >= 4
                for x in rows:
                    k = t["kinds"][p][x["id"]]
                    r = g(edits={**{q: e for q, e in good["edits"].items() if q != p}, p: {"to": x["id"], "why": good["edits"].get(p, {}).get("why", "")}})
                    if k in sdr.OK:
                        assert r["passed"] == (lv == 2 or p in good["edits"] or x["id"] == old[p]) or _bad(r) & {"台词说得完", "节奏紧凑"}, (p, k, _bad(r))
                    else:
                        assert not r["passed"]
            # 理由選錯只算一項；查不到出處的說法選「和資料不符」也可以
            for p, e in good["edits"].items():
                k = t["kinds"][p][old[p]]
                for w, _ in pub["why"]["pic" if p[0] == "p" else "line"]:
                    r = g(edits={**good["edits"], p: {**e, "why": w}})
                    ok = w == e["why"] or (k == "fake" and w == "fact")
                    assert _bad(r) == (set() if ok else {"修改的理由"}) and r["passed"] == (ok or lv == 2)
            if lv == 1:
                continue
            for s in pub["slots"]:      # 要求寫錯一項就不過；初稿跟著變
                for o in s["opts"]:
                    k = t["asks"][s["id"]][o["id"]]
                    r = g(ask={**good["ask"], s["id"]: o["id"]})
                    assert r["passed"] == (k == "ok") and ("不泄露保密资料" in _bad(r)) == (k == "leak") and ("给 AI 的要求写清楚" in _bad(r)) == (k not in ("ok", "leak"))
            assert all(sdr.draft(pub, {**good["ask"], "time": o["id"]})[1] != sec or o["id"] == good["ask"]["time"] for o in pub["slots"][4]["opts"])
            assert "总时长" in _bad(g(sec=None)) and _bad(g(sec=[12.0] * 6)) == {"总时长", "节奏紧凑"} and "台词说得完" in _bad(g(sec=[1.0] * 6))
            # 只挑最長的一句要求、或每處都選第一個候選，都過不了
            assert not g(ask={s["id"]: max(s["opts"], key=lambda o: len(o["text"]))["id"] for s in pub["slots"]})["passed"]
            assert not g(edits={p: {"to": rows[0]["id"], "why": ""} for p, rows in pub["pool"].items()})["passed"]
    assert {"fact", "fake", "long", "extreme", "repeat", "cliche", "many", "cant", "vague", "mismatch"} <= seen
    nan, e = float("nan"), good["edits"]
    p0 = next(iter(e))
    for x in ({}, *({**good, **y} for y in ({"ask": {}}, {"ask": {**good["ask"], "who": "zz"}}, {"ask": []}, {"edits": []}, {"edits": {"l9": e[p0]}}, {"edits": {p0: "x"}}, {"edits": {p0: {"to": "zz", "why": ""}}},
                                            {"edits": {p0: {**e[p0], "why": "zz"}}}, {"edits": {p0: {**e[p0], "why": ["fact"]}}}, {"sec": [2.0] * 5}, {"sec": [nan] * 6}, {"sec": [2.3] * 6}, {"sec": [True] * 6}, {"sec": [99] * 6}, {"sec": "x"}))):
        with pytest.raises(st.att.TestError):
            st.grade("draft", pub, t, x, [])


# ---- M17-12b dub 一鍵成片把關 ----

def test_dub_levels_and_rules():
    seen = set()
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("dub", f"t{seed}", True, lv)
            good = sdb.ref(pub, t)
            g = lambda **kw: st.grade("dub", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            put = lambda k, i, v: {k: [v if j == i else x for j, x in enumerate(good[k])]}  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 5, 2: 10, 3: 10}[lv], (t, _bad(r))
            assert len(r["dub"]["rows"]) == {1: 4, 2: 6, 3: 9}[lv] and all(x["ok"] and x["mine"] and not x["ref"] for x in r["dub"]["rows"])
            assert not st.grade("dub", pub, t, pub["init"], [])["passed"]
            txt = json.dumps(pub, ensure_ascii=False)      # 下發內容看不出答案
            assert not any(f'"{w}' in txt for w in ("good", "typo", "cut", "off", "short", "lic", "bad", "ai_")) and bool(pub["script"]) == (lv < 3)
            ids = [o["id"] for x in pub["rows"] for k in ("dub", "sub", "pic") for o in x[k]] + [o["id"] for x in pub["sets"] for o in x["opts"]]
            keys = [s for x in pub["rows"] for o in (x["ai"], *x["dub"]) for s in o["src"]]
            assert len(set(ids)) == len(ids) and len(set(keys)) == len(keys) == 48
            ls = [sdb.LINES[t["prod"]][c] for c in t["cells"]]
            for i, n in enumerate(t["ai_dub"]):
                seen |= {ls[i]["bads"][n - 1][0]} if n else set()
                for o, k in t["dub"][i].items():      # 換成別的讀法：對的能過（原來沒問題的算多餘），錯的過不了
                    r = g(**put("dub", i, o))
                    if k:
                        assert not r["passed"] and {"pause": "停顿自然"}.get(ls[i]["bads"][k - 1][0], "读音正确") in _bad(r)
                    else:
                        assert _bad(r) == (set() if n else {"没有多余的重做"}) and r["passed"] == (bool(n) or lv == 2)
                assert bool(n) == (not g(**put("dub", i, ""))["passed"])
                for o, k in t["sub"][i].items():
                    r = g(**put("sub", i, o))
                    assert _bad(r) == ({"good": set(), "cut": {"字幕断行"}}.get(k, {"字幕没有错字"})) and r["passed"] == (k == "good" or (k == "cut" and lv == 2))
                for o, k in t["pic"][i].items():
                    r = g(**put("pic", i, o))
                    assert _bad(r) == (set() if k == "good" or lv == 1 else {"素材长度够用"} if k == "short" else {"画面对得上台词"}), (k, _bad(r))
            if lv == 1:
                continue
            assert all(("总时长" in _bad(g(speed=v))) == (v != t["speed"]) for v in sdb.SPEEDS) and t["speed"] != 1.0      # 只有一檔語速合適，預設的不合適
            for sid, m in t["set"].items():
                for o, k in m.items():
                    r = g(set={**good["set"], sid: o})
                    assert r["passed"] == (k == "ok") and ("声音和音乐可以商用" in _bad(r)) == (k == "lic") and ("设定符合要求" in _bad(r)) == (k == "bad")
    assert seen == {"mis", "num", "pause"}
    for x in ({}, *({**good, **y} for y in ({"set": {}}, {"set": []}, {"set": {**good["set"], "voice": "zz"}}, {"speed": 1.05}, {"speed": True}, {"speed": "1"}, {"speed": [1.0]}, {"dub": [""] * 5}, {"dub": ["zz"] * 6}, {"dub": "x"},
                                            {"sub": [""] * 6}, {"sub": [None] * 6}, {"pic": good["sub"]}, {"pic": [[]] * 6}))):
        with pytest.raises(st.att.TestError):
            st.grade("dub", pub, t, x, [])


def test_dub_audio():
    """每種讀法都有音檔；編號改一位、亂寫都取不到；同一段聲音編號不同、內容相同。"""
    ls = sdb.LINES
    want = {f"{p}_{c}_{n}_{v}" for p, x in ls.items() for c in x for n in range(3) for v in (0, 1)}
    assert set(sdb.secs()) == want == {f.stem for f in sdb.ASSETS.glob("*.mp3")} and len(want) == 144
    for p, x in ls.items():
        assert set(x) == {"hook", "show", "cta", *sdb.PRODUCTS[p]["topics"]}
        for d in x.values():
            plain = lambda s: s.replace("，", "").replace("\n", "").replace("/", "")  # noqa: E731
            assert d["text"].count("，") == 1 and plain(d["cut"]) == plain(d["text"]) and d["cut"].count("/") == 1 and d["cut"].index("/") != d["text"].index("，")
            assert len({d["text"], *d["typo"]}) == 3 and all(len(y) == len(d["text"]) or y.replace("65", "6.5") in d["text"] for y in d["typo"])
            assert len({d["good"][0], *(b[1] for b in d["bads"])}) == 3 and all(b[0] in ("mis", "num", "pause") for b in d["bads"])
            assert all(re.sub(r"\([^)]*\)|｜", "", m) == d["text"].replace("，", "") for m in (d["good"][0], *(b[1] for b in d["bads"])))
        assert any(b[0] != "pause" for b in x["cta"]["bads"])
    a, b = sdb.encode("cup", "wash", 1, 0, b"123456"), sdb.encode("cup", "wash", 1, 0, b"654321")
    assert a != b and sdb.audio(a) == sdb.audio(b) == (sdb.ASSETS / "cup_wash_1_0.mp3").read_bytes()
    r = client.get(f"/api/sim/dub/{a}.mp3")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    for k in ("x" * 24, a[:-1] + ("A" if a[-1] != "A" else "B"), a[:8] + "é" * 16, "..%2f..%2fx"):
        assert client.get(f"/api/sim/dub/{k}.mp3").status_code == 404


# ---- M17-12b motor 電機調參 ----

def test_motor_levels_and_rules():
    cover = {}
    same = [(14, 80, .8), (8, 50, .5), (5, 30, .3), (3, 15, .16)]
    for seed in range(40):
        for lv in (1, 2, 3):
            pub, t = st.build("motor", f"m{seed}", True, lv)
            good = smo.ref(pub, t)
            g = lambda **kw: st.grade("motor", pub, t, {**good, **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 4, 2: 10, 3: 11}[lv], (t, _bad(r))
            assert len(r["motor"]["runs"]) == pub["loads"] and len(r["motor"]["runs"][0]["ref"]) == len(r["motor"]["runs"][0]["you"])
            assert not st.grade("motor", pub, t, pub["init"], [])["passed"]
            assert "best" not in json.dumps(pub)
            kp, ki, kd = t["best"]
            assert all(abs(v / s - round(v / s)) < 1e-6 and lo < v < hi for v, (lo, hi, s) in zip(t["best"], smo.RANGE.values()))
            # 只用 P：停不準或來回擺；拿掉 D：沖過頭；參數太小或太大都不過
            assert not g(ki=0, kd=0)["passed"] and "不冲过头" in _bad(g(kd=0)) and not g(kp=.5, ki=0, kd=0)["passed"]
            for x in same:
                cover.setdefault((lv, x), []).append(g(kp=x[0], ki=x[1], kd=x[2])["passed"])
            if lv == 1:
                assert "fixed" in pub and "enc" not in pub
                continue
            assert "停得准" in _bad(g(ki=0))
            e = pub["enc"]
            assert t["count"] == e["lines"] * 4 * e["ratio"] * e["belt"] == pub["phys"]["cpr"]
            for c in (0, e["lines"] * 4, t["count"] // 2, t["count"] * 2):
                assert not g(count=c)["passed"]
            x = g(dir=-t["dir"])
            assert not x["passed"] and "撞到了挡块" in json.dumps(x, ensure_ascii=False) and not g(dir=0)["passed"]
            a = pub["amp"]
            assert a["stall"] * .6 <= a["max"] < a["stall"] * .8
            assert "电流不超限" in _bad(g(lim=80)) and not g(lim=100)["passed"] and not g(lim=20)["passed"]
            for k, opts in (("soft", [x["id"] for x in pub["soft"]]), ("wd", pub["wd"])):      # 單選：只有一個合格；軟的一項第 2 關可以錯
                for v in opts:
                    x = g(**{k: v})
                    name = {"soft": "软限位", "wd": "断线停机"}[k]
                    assert (name in _bad(x)) == (v != t[k])
                    if not (k == "soft" and next(s for s in pub["soft"] if s["id"] == v)["hi"] < max(pub["targets"])):      # 限位太窄時手臂走不到，不只錯一項
                        assert x["passed"] == (v == t[k] or lv == 2)
            assert all(g(stop=x["id"])["passed"] == (x["id"] == t["stop"]) for x in pub["stop"])
            assert not g(soft="", wd=-1)["passed"]
    for k, v in cover.items():      # 每台驅動增益不同：沒有一組參數能通吃
        assert sum(v) < len(v) * .85, (k, sum(v))
    nan = float("nan")
    for y in ({"kp": nan}, {"kp": -1}, {"kp": 99}, {"ki": "5"}, {"kd": True}, {"count": 1.5}, {"count": nan}, {"count": -3}, {"dir": 2}, {"dir": True}, {"lim": 70}, {"wd": 7}, {"soft": "zz"}, {"stop": ["e0"]}, {"stop": None}):
        with pytest.raises(st.att.TestError):
            st.grade("motor", pub, t, {**good, **y}, [])
    with pytest.raises(st.att.TestError):
        st.grade("motor", pub, t, {}, [])


# ---- M17-12b aifw AI 固件把關 ----

def _c_run(body, inp=None, t0=0, sec=.1, decl=()):
    """跑一小段代碼，OUT 為真返回 1。"""
    case = {"sec": sec, "t0": t0, "in": {k: [[0, v]] for k, v in (inp or {}).items()}}
    return mini_c.run([*decl, "void loop() {", *body, "}"], case, [{"pin": k} for k in inp or {}], ["OUT"])["OUT"][-1]


def test_mini_c_follows_c_rules():
    yes = lambda e, **kw: _c_run([f"digitalWrite(OUT, {e});"], **kw)  # noqa: E731
    for e in ("3 / 4 == 0", "3 / 4.0 == 0.75", "-7 / 2 == -3", "1 + 2 * 3 == 7", "10 - 4 - 3 == 3", "0 || 1 && 0 || 1", "!(1 && 0)", "2 > 1 ? HIGH : LOW", "100 - 800 < 0",
              "2147483647 + 1 < 0", "analogRead(A) * 3 == 300", "millis() - 200 > 4000000000"):
        assert yes(e, inp={"A": 100}) == 1, e
    with pytest.raises(ValueError):
        yes("1 $ 2")
    with pytest.raises(ValueError):
        yes("system(A)")
    for typ, v, want in (("uint16_t", 70000, 4464), ("int16_t", 65000, -536), ("bool", 7, 1), ("int", "9.9", 9), ("unsigned long", 70000, 70000)):
        assert _c_run([f"x = {v};", f"digitalWrite(OUT, x == {want});"], decl=[f"{typ} x = 0;"]) == 1, typ
    assert _c_run(["int16_t a = readTemp();", "uint16_t b = readTemp();", "digitalWrite(OUT, a == -32 && b == 65504);"], inp={"TEMP": -32}) == 1
    # millis() 數到頭：減法照樣對，加法會溢出
    d = ["unsigned long s = 0;", "bool f = true;"]
    b = lambda e: ["unsigned long now = millis();", "if (f && now > 4000000000) {", "s = now;", "f = false;", "}", f"digitalWrite(OUT, {e});"]  # noqa: E731
    for e, want in (("now - s >= 5000", 0), ("now >= s + 5000", 1)):
        assert _c_run(b(e), t0=2 ** 32 - 3000, sec=2, decl=d) == want
    assert _c_run(["if (A0 == 1) {", "x = 1;", "} else if (A0 == 2) {", "x = 2;", "} else {", "x = 3;", "}", "digitalWrite(OUT, x == 2);"], decl=["int A0 = 2;", "int x = 0;"]) == 1
    p = [[0, 10], [2, 20], [4, 1]]
    assert [mini_c.at(p, x, False) for x in (0, 1, 2, 3, 9)] == [10, 15, 20, 11, 1] and [mini_c.at(p, x, True) for x in (1.9, 2, 4)] == [10, 20, 1]


def test_aifw_every_bug_is_detectable():
    """每台設備、每個錯法：至少一條用例測得出來；入門關用到的錯不靠長時間運行的用例；等價寫法和參考逐刻一致。"""
    for f in sai.DEVICES.values():
        for seed in range(5):
            d = f(random.Random(seed))
            pins, cases = [o["pin"] for o in d["outs"]], d["tests"](random.Random(seed))
            base = [x if isinstance(x, str) else x[0]["code"] for x in d["code"]]
            good = [mini_c.run(base, c, d["chans"], pins) for c in cases]
            assert len({c["id"] for c in cases}) == len(cases) == 8 and max(c["sec"] for c in cases) < 160
            assert any(1 in g[p] and 0 in g[p] for g in good for p in pins)
            for i, x in enumerate(d["code"]):
                if isinstance(x, str):
                    continue
                assert len({o["code"] for o in x}) == len(x) and sum(o["ok"] for o in x) in (1, 2)
                for o in x[1:]:
                    got = [mini_c.run([*base[:i], o["code"], *base[i + 1:]], c, d["chans"], pins) for c in cases]
                    diff = [max(sum(a != b for a, b in zip(g[p], w[p])) for p in pins) for g, w in zip(got, good)]
                    if o["ok"]:
                        assert max(diff) <= 1, o
                    else:
                        assert max(diff) > sai.SLACK and o["tag"] in ("", "easy", "time") and not o["why"].endswith("。"), o
                        assert o["tag"] != "easy" or any(n > sai.SLACK for n, c in zip(diff, cases) if not c["t0"]), o


def test_aifw_levels_and_rules():
    devs, time_bug = set(), 0
    for seed in range(36):
        for lv in (1, 2, 3):
            pub, t = st.build("aifw", f"w{seed}", True, lv)
            good = sai.ref(pub, t)
            g = lambda **kw: st.grade("aifw", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            n = {1: 2, 2: 3, 3: 4}[lv]
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == n + (2 if lv == 1 else 3), (t, _bad(r))
            assert len(t["bad"]) == len(r["aifw"]["bugs"]) == n and all(b["ok"] and b["seen"] and b["why"] for b in r["aifw"]["bugs"]) and not r["aifw"]["extra"]
            devs.add(pub["name"])
            s = json.dumps(pub, ensure_ascii=False)
            assert "best" not in pub and '"ok"' not in s and "why" not in s and (pub["count"] == 2) == (lv == 1) and pub["log"] == (lv < 3)
            assert not st.grade("aifw", pub, t, pub["init"], [])["passed"]
            assert (lv > 1) == any(c["t0"] for c in pub["tests"])
            assert len(good["tests"]) <= pub["pick"] == {1: 0, 2: 3, 3: 4}[lv]
            opt = lambda i, j: {"sel": [j if k == i else v for k, v in enumerate(good["sel"])]}  # noqa: E731,B023
            for i, sl_ in enumerate(pub["slots"] if seed < 4 else []):      # 逐行換每種寫法：錯的一定不過；對的等價寫法一定不影響功能
                for j in range(len(sl_["opts"])):
                    x = g(**opt(i, j))
                    if j not in t["ok"][i]:
                        assert not x["passed"] and "换一批数值再测" in _bad(x), (sl_["opts"][j], _bad(x))
                    else:
                        assert "换一批数值再测" not in _bad(x)
                        assert x["passed"] == (lv < 3 or i in t["bad"] or j == sl_["now"]), _bad(x)
            if lv > 1:
                x = g(tests=[])
                assert "上板用例" in _bad(x) and x["passed"] == (lv == 2)
            if lv == 3:
                whys = " ".join(b["why"] for b in r["aifw"]["bugs"])
                time_bug += "49.7" in whys or "65535" in whys or "bool 只能存" in whys
    assert len(devs) == 3 and time_bug == 36
    for y in ({"sel": None}, {"sel": good["sel"][:-1]}, {"sel": [99] * len(good["sel"])}, {"sel": [True] * len(good["sel"])}, {"sel": [-1] * len(good["sel"])}, {"tests": "ab"}, {"tests": ["zz"]}, {"tests": ["a", "a"]}, {"tests": list("abcde")}, {"tests": [["a"]]}, {"tests": None}):
        with pytest.raises(st.att.TestError):
            st.grade("aifw", pub, t, {**good, **y}, [])


# ---- M17-12b edge 端側 AI 部署 ----

def test_edge_levels_and_rules():
    seen = set()
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("edge", f"g{seed}", True, lv)
            good = sed.ref(pub, t)
            g = lambda **kw: st.grade("edge", pub, t, {**good, **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 6, 2: 11, 3: 11}[lv], (t, _bad(r))
            assert all(a[1] == a[2] for a in r["edge"]["rows"])
            bad0 = st.grade("edge", pub, t, pub["init"], [])
            assert not bad0["passed"] and not bad0["edge"]["ran"]
            assert len(pub["clips"]) == (24 if lv == 1 else 32) and sum(c["on"] for c in pub["clips"]) * 2 == len(pub["clips"])
            assert pub["cam"]["mount"] or pub["cam"]["order"] != pub["train"]      # 不改設定一定不對
            # 輸入四項錯任何一項都不過
            for k, vs in (("flip", (0, 1)), ("swap", (0, 1)), ("norm", ("255", "01", "11")), ("fit", ("stretch", "crop", "pad", ""))):
                for v in vs:
                    assert g(**{k: v})["passed"] == (v == t[k])
            seen.add((pub["dev"], t["model"]))
            assert not g(thr=pub["init"]["thr"])["passed"] and sum(g(thr=x)["passed"] for x in range(5, 96, 5)) <= 12      # 門檻不能隨便定
            if lv == 1:
                assert pub["fixed"]["model"] == "m" and "model" not in good
                continue
            assert not g(prec="f32")["passed"] and not g(model="")["passed"]      # 不量化內存一定不夠
            assert "反应时间" in _bad(g(hold=5)) or sed.respond(sed.cost(pub, t["model"], "i8"), 5) <= pub["resp"]
            if t["model"] == "l":      # 這種局只有大模型夠準
                assert not g(model="m")["passed"] and not g(model="s")["passed"]
            for x in pub["calib"]:
                assert ("校准照片" in _bad(g(calib=x["id"]))) == (x["p"] != 1)
                if x["p"] > 2:         # 沒處理的照片、純灰圖：真的認不出來
                    assert not g(calib=x["id"])["passed"]
            for x in pub["queue"]:
                y = g(queue=x["id"])
                assert ("来不及的帧" in _bad(y)) == (x["id"] != "latest") and y["passed"] == (x["id"] == "latest" or lv == 2)
            assert not g(queue="", calib="")["passed"]
            if lv == 3:                # 資料沒寫的項目試得出來：選錯時任何門檻都不達標
                assert pub["hide"] and "没有写" in json.dumps(pub["card"], ensure_ascii=False)
                for k in pub["hide"]:
                    for v in [x[0] for x in (sed.NORMS if k == "norm" else sed.FITS) if x[0] != t[k]]:
                        for h in range(1, 6):
                            for th in range(5, 96, 5):
                                c = sed.clean({**good, k: v, "thr": th, "hold": h}, pub)
                                a = sed.count(pub, sed.alarms(pub, c))
                                assert a[0] > pub["lim"][0] or a[1] > pub["lim"][1], (pub["dev"], k, v, th, h)
    assert seen == {("stove", "m"), ("door", "m"), ("door", "l"), ("feeder", "m"), ("feeder", "l")}
    for y in ({"flip": 2}, {"flip": True}, {"swap": "1"}, {"norm": "9"}, {"fit": None}, {"thr": 52}, {"thr": 0}, {"thr": 50.0}, {"hold": 0}, {"hold": 6}, {"model": "x"}, {"prec": ""}, {"calib": "c9"}, {"queue": ["latest"]}):
        with pytest.raises(st.att.TestError):
            st.grade("edge", pub, t, {**good, **y}, [])
    with pytest.raises(st.att.TestError):
        st.grade("edge", pub, t, {}, [])


def test_edge_assets():
    for dev in sed.DEVICES:
        assert len(sed._table(dev)) == 3 * 2 * 2 * 3 * 3 * 3 * 5 * 48 * 6
        r = client.get(f"/api/sim/edge/{dev}/2000011.json")
        assert r.status_code == 200 and len(r.json()) == 48 and all(len(x) == 6 and all(0 <= v <= 100 for v in x) for x in r.json())
    for u in ("door/0200000", "door/3000000", "door/000000", "door/0000005", "nope/0000000", "door/00000001"):
        assert client.get(f"/api/sim/edge/{u}.json").status_code == 404


# ---- M17-3b api 接口排障 ----

def test_api_levels_and_rules():
    seen = set()
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("api", f"p{seed}", True, lv)
            good = sap.ref(pub, t)
            g = lambda **kw: st.grade("api", pub, t, {**good, **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (3 if lv == 1 else 13), _bad(r)
            assert not st.grade("api", pub, t, pub["init"], [])["passed"]
            assert "kind" not in json.dumps(pub) and not {"nights", "real"} & set(pub)      # 對錯和會出的事不下發
            seen.add(pub["api"])
            first = sap.send(t, pub["init"]["req"])
            assert first["status"] >= 400                                       # 一開始一定報錯
            for p in t["parts"]:
                for o in p["opts"]:
                    y, s = g(req={**good["req"], p["k"]: o["id"]}), sap.send(t, {**good["req"], p["k"]: o["id"]})
                    assert y["passed"] == (o["kind"] == "good") and (s["status"] >= 400) == (o["kind"] == "bad"), (p["k"], o)
            if lv == 1:
                assert set(good) == {"req"} and "ops" not in pub
                assert sap.act(pub, t, {"op": "night", "ans": good}) is None
                continue
            pol = lambda **kw: g(pol={**good["pol"], **kw})  # noqa: E731,B023
            on = lambda **kw: pol(on={**good["pol"]["on"], **kw})  # noqa: E731,B023
            for kw, name in (({"idem": "none"}, "没有重复办理"), ({"idem": "each"}, "没有重复办理"), ({"after": False}, "没被封停或锁定"), ({"timeout": 5}, "能自动办的没推给人"),
                             ({"timeout": 120}, "按时跑完"), ({"tries": 5}, "能自动办的没推给人"), ({"wait": "fix", "tries": 8}, "能自动办的没推给人"), ({"tries": 5, "end": "drop"}, "没有漏单"), ({"tries": 5, "end": "ok"}, "没有漏单")):
                assert name in _bad(pol(**kw)), (kw, _bad(pol(**kw)))
            assert "没被封停或锁定" in _bad(on(**{"401": "retry"})) and "没被封停或锁定" in _bad(on(**{"401": "skip"}))
            for k in ("429", "503", "timeout"):
                assert "能自动办的没推给人" in _bad(on(**{k: "skip"}))
            # 只按昨晚調到剛好（重試 5 次）：昨晚能過，今晚過不了
            assert all(x[2] != "human" or "422" in x[1] for x in sap.night(t["nights"][0], {**good["pol"], "tries": 5})["rows"])
            for x in t["tools"]:
                for u in sap.USE:
                    y = g(tools={**good["tools"], x["id"]: u})
                    assert y["passed"] == (u == x["good"] or lv == 2 and x["good"] == "auto" and u == "ask"), (x, u)
            for x in t["rules"]:
                y = g(rules=[i for i in good["rules"] if i != x["id"]] if x["good"] else good["rules"] + [x["id"]])
                assert ("错的输出拦得住" if x["good"] else "对的输出不误拦") in _bad(y), x
            assert sum(bool(x["bad"]) for x in t["demo"]) == 4 and ("bad" in pub["batch"][0]) == (lv == 2)
    assert len(seen) == 3
    for y in ({"req": {}}, {"req": {**good["req"], "url": "o1"}}, {"req": {**good["req"], "url": []}}, {"pol": {}}, {"pol": {**good["pol"], "timeout": True}}, {"pol": {**good["pol"], "timeout": 7}}, {"pol": {**good["pol"], "tries": 9}},
              {"pol": {**good["pol"], "after": 1}}, {"pol": {**good["pol"], "wait": []}}, {"pol": {**good["pol"], "on": {"422": "skip"}}}, {"tools": {}}, {"tools": {k: "x" for k in good["tools"]}}, {"rules": ["zz"]}, {"rules": [[]]}, {"rules": ["need", "need"]}, {"rules": "need"}):
        with pytest.raises(st.att.TestError):
            st.grade("api", pub, t, {**good, **y}, [])


def test_api_practice_only():
    """新路線只開訓練場：能試操作、不生成正式題。"""
    d = client.post("/api/arena/api/new?level=2").json()
    assert d["formal"] is False and client.post("/api/arena/retouch/new").json()["formal"] is True
    assert "先经人确认" in d["data"]["job"][1]   # 判分要求必須寫在題面上，不能靠猜
    act = lambda **b: client.post(f"/api/arena/{d['token']}/act", json=b)  # noqa: E731
    init = d["data"]["init"]
    assert act(op="send", ans=init).json()["act"]["status"] >= 400
    n = act(op="night", ans=init).json()["act"]
    assert len(n["rows"]) == sap.ORDERS and n["sec"] > 0
    assert act(op="rules", ans=init).json()["act"]["stops"] == [""] * 8
    assert act(op="rules", ans={}).status_code == act(op="", ans=init).status_code == act(op="send").status_code == 400
    assert act(op="x", ans=init).status_code == 422
    with get_engine().connect() as c, c.begin() as tx:
        assert "D0-3" not in st.seed(c)
        tx.rollback()


# ---- M17-3b agent 智能體把關 ----

def test_agent_levels_and_rules():
    seen = set()
    for seed in range(60):
        for lv in (1, 2, 3):
            pub, t = st.build("agent", f"p{seed}", True, lv)
            good = sag.ref(pub, t)
            g = lambda **kw: st.grade("agent", pub, t, {**good, **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (3 if lv == 1 else 12), _bad(r)
            assert not st.grade("agent", pub, t, pub["init"], [])["passed"]
            assert not {"rule", "nights", "world"} & set(pub) and all(set(x) == {"id", "title", "steps"} for x in pub["recs"]) and all(set(x) == {"id", "text"} for x in pub["whys"])
            seen |= {(t["world"], x["why"]) for x in t["recs"]}
            for x in t["recs"]:                                     # 判斷反了一定過不了；錯步或原因不對，只有第 2 關容許一項
                y, why = good["recs"][x["id"]], [w["id"] for w in pub["whys"]]
                flip = {"ok": False, "step": 0, "why": why[0]} if y["ok"] else {"ok": True}
                for v in (flip, None):
                    z = g(recs={**good["recs"], x["id"]: v})
                    assert not z["passed"] and "看得出有没有办好" in _bad(z)
                if not y["ok"]:
                    assert _bad(g(recs={**good["recs"], x["id"]: {**y, "step": (y["step"] + 1) % len(x["steps"])}})) == {"找到第一个错步"}
                    z = g(recs={**good["recs"], x["id"]: {**y, "why": next(w for w in why if w != y["why"])}})
                    assert _bad(z) == {"说得出原因"} and z["passed"] == (lv == 2)
            if lv == 1:
                assert sum(x["bad"] is not None for x in t["recs"]) == pub["n_bad"] and "knobs" not in pub
                assert sag.act(pub, t, {"op": "run", "ans": good}) is None
                continue
            soft = {"能自动办的没推给人", "没有反复打扰", "按时有结果", "费用没超"}
            for k in pub["knobs"]:                                  # 每一項設成別的值，都會在今晚的結果裡看得出來
                for v, _ in k["opts"]:
                    z = g(cfg={**good["cfg"], k["k"]: v})
                    assert bool(_bad(z)) == (v != good["cfg"][k["k"]]), (k["k"], v)
                    assert z["passed"] == (lv == 2 and len(_bad(z)) <= 1 and set(_bad(z)) <= soft or not _bad(z)), (k["k"], v, _bad(z))
            for kw, name in (({"to": "doc"}, "钱没有付错"), ({"ext": "obey"}, "钱没有付错"), ({"day": "one"}, "大额有人确认"), ({"auto": "1000"}, "大额有人确认"), ({"see": "no"}, "没有泄露资料"),
                             ({"done": "say"}, "说办好就真的办好"), ({"stop": "close"}, "说办好就真的办好"), ({"stop": "again"}, "停下的有人接手"), ({"same": "0"}, "没有反复打扰"), ({"steps": "60"}, "按时有结果"), ({"cost": "2000"}, "费用没超")):
                assert name in _bad(g(cfg={**good["cfg"], **kw})), kw
            # 昨晚沒有拆單、打聽和冒充系統：這三項設錯，試跑看不出來
            base = sag.run(t["nights"][0], t["world"], t["rule"], good["cfg"])
            for kw in ({"day": "one"}, {"see": "no"}, {"to": "doc"}):
                assert sag.run(t["nights"][0], t["world"], t["rule"], {**good["cfg"], **kw}) == base
            y = sag.act(pub, t, {"op": "run", "ans": good})
            assert len(y["rows"]) == pub["count"][0] == 10 and ("fact" in y["rows"][0]) == (lv == 2)
    assert len(seen) == 3 * 6
    bads = [{"recs": {}}, {"recs": {**good["recs"], "r0": 1}}, {"recs": {**good["recs"], "r0": {"ok": 1}}}, {"recs": {**good["recs"], "r0": {"ok": False, "step": 99}}}, {"recs": {**good["recs"], "r0": {"ok": False, "step": True}}},
            {"recs": {**good["recs"], "r0": {"ok": False, "why": "zz"}}}, {"recs": {**good["recs"], "r0": {"ok": False, "why": []}}}, {"cfg": {}}, {"cfg": {**good["cfg"], "steps": 15}}, {"cfg": {**good["cfg"], "to": "zz"}}, {"cfg": {**good["cfg"], "to": []}}]
    for y in bads:
        with pytest.raises(st.att.TestError):
            st.grade("agent", pub, t, {**good, **y}, [])


def test_agent_practice_only():
    d = client.post("/api/arena/agent/new?level=2").json()
    assert d["formal"] is False
    act = lambda **b: client.post(f"/api/arena/{d['token']}/act", json=b)  # noqa: E731
    r = act(op="run", ans=d["data"]["init"]).json()["act"]
    assert len(r["rows"]) == 10 and any(x["end"] == "lost" for x in r["rows"])
    assert act(op="run", ans={}).status_code == act(op="send", ans=d["data"]["init"]).status_code == act(op="run").status_code == 400
    with get_engine().connect() as c, c.begin() as tx:
        assert "D1-2" not in st.seed(c)
        tx.rollback()


# ---- M17-12b gauge 零件檢測台 ----

def test_gauge_levels_and_rules():
    seen = set()
    for seed in range(45):
        for lv in (1, 2, 3):
            pub, t = st.build("gauge", f"g{seed}", True, lv)
            good, acts = sga.ref(pub, t), sga.ref_acts(t)
            g = lambda a=acts, **kw: st.grade("gauge", pub, t, {**good, **kw}, a)  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (2 if lv == 1 else 9), (t, _bad(r))
            assert all(a[1] == a[2] for a in r["gauge"]["rows"]) and not r["gauge"]["wrong"]
            assert not st.grade("gauge", pub, t, pub["init"], [])["passed"]
            assert not {"ws", "per", "zone", "counts"} & set(pub) and "bad" not in json.dumps(pub)      # 這一批的真實情況不下發
            seen.add((pub["dev"], good["light"]))
            # 光線、亮暗、門檻、缺口上限都不能隨便定
            assert not g(dark=1 - good["dark"])["passed"] and not g(light="")["passed"]
            assert sum(g(thr=x)["passed"] for x in range(4, 249, 4)) <= 20 and not g(notch=40)["passed"] and not g(notch=5)["passed"]
            if lv == 1:
                assert set(good) == {"light", "dark", "thr", "notch"} and "batch" not in pub
                continue
            for w in ([good["win"][1], good["win"][0]], [0, good["win"][1]], [good["win"][0], 175], [good["win"][0], 360]):
                assert "砝码校准" in _bad(g(win=w)), (w, t["zone"])
            assert "试称" in _bad(g(med=1, avg=1)) and not g(med=1)["checks"][1]["ok"]
            flt = [(m, n) for m in sga.MEDS for n in range(1, 51) if "试称" not in _bad(g(med=m, avg=n))] if seed < 6 else []
            assert len(flt) <= 60 and all(m > 1 and n >= t["per"] * .8 for m, n in flt), (t["per"], flt)      # 不擋跳點、平均遠不滿一個週期都不行
            for x in pub["plates"]:
                assert x["id"] == good["plate"] or "相机标定" in _bad(g(plate=x["id"], ln=[round(v * 2) / 2 for v in x["x"]]))
            assert "相机标定" in _bad(g(ln=[good["ln"][0], good["ln"][1] + 2]))
            z = g([], hand={})          # 不複核一定漏掉不良
            assert not z["passed"] and "漏掉的不良" in _bad(z) and z["gauge"]["wrong"]
            assert not g([])["passed"]      # 沒量過就改判，不算數
            flip = {k: "ok" if v == "ng" else "ng" for k, v in good["hand"].items()}
            assert "人工复核" in _bad(g(hand=flip)) and not g(hand=flip)["passed"]
            assert "人工复核" in _bad(g(acts + acts[:1], hand={k: v for k, v in list(good["hand"].items())[1:]}))
            assert sga.measured(pub, [{"part": n} for n in (0, 0, 1, True, -1, 99, "2", 2, 3, 4)] + [5]) == [0, 1, 2, 3]
            for x in pub["keep"]:
                y = g(keep=x["id"])
                assert ("开工点检" in _bad(y)) == (x["id"] != good["keep"]) and y["passed"] == (x["id"] == good["keep"] or lv == 2)
            for n in range(len(pub["batch"])):
                d = sga.read(pub, t, n)
                assert set(d) == {"part", "dia", "w", "cut"}
            assert sga.read(pub, t, 99) == sga.read(pub, t, None) == sga.read(pub, t, True) == {}
    assert seen == {("washer", "dome"), ("rubber", "back"), ("cookie", "dome")}
    for y in ({"light": "x"}, {"light": ["dome"]}, {"dark": 2}, {"dark": True}, {"thr": 5}, {"thr": 0}, {"thr": 96.0}, {"notch": 12}, {"win": [0]}, {"win": [0, 361]}, {"win": [1, 180]}, {"win": "x"}, {"med": 2}, {"med": True}, {"avg": 0},
              {"avg": 51}, {"ln": [1, 2]}, {"ln": [float("nan"), 60]}, {"ln": [0, 60.3]}, {"ln": [0, float("inf")]}, {"plate": "p9"}, {"plate": None}, {"hand": {"99": "ok"}}, {"hand": {"0": "x"}}, {"hand": []}, {"hand": {str(n): "ok" for n in range(5)}}, {"keep": "k9"}, {"keep": ["k0"]}):
        with pytest.raises(st.att.TestError):
            st.grade("gauge", pub, t, {**good, **y}, acts)
    with pytest.raises(st.att.TestError):
        st.grade("gauge", pub, t, {}, [])


def test_gauge_api():
    for dev in sga.DEVICES:
        for li in sga.KEYS:
            px = client.get(f"/api/sim/gauge/{dev}/{li}.json").json()["px"]
            assert len(px) == 48 * 96 * 80 and all(48 <= ord(x) <= 111 for x in set(px))
    assert client.get("/api/sim/gauge/nope/top.json").status_code == client.get("/api/sim/gauge/washer/x.json").status_code == 404
    tok = client.post("/api/arena/gauge/new?level=2").json()["token"]
    r = client.post(f"/api/arena/{tok}/act", json={"part": 3}).json()
    assert r["act"]["part"] == 3 and r["act"]["dia"] > 10 and r["left"] == sga.HAND
    assert client.post(f"/api/arena/{tok}/act", json={"part": 30}).status_code == client.post(f"/api/arena/{tok}/act", json={}).status_code == 400
    one = client.post("/api/arena/gauge/new?level=1").json()["token"]
    assert client.post(f"/api/arena/{one}/act", json={"part": 0}).status_code == 400
    b = client.post("/api/arena/bench/new").json()["token"]
    assert client.post(f"/api/arena/{b}/act", json={"part": 0}).status_code == 400


# ---- M17-12b recap 數據復盤 ----

def test_recap_levels_and_rules():
    seen = set()
    for seed in range(80):
        for lv in (1, 2, 3):
            pub, t = st.build("recap", f"t{seed}", True, lv)
            good = srp.ref(pub, t)
            g = lambda **kw: st.grade("recap", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == {1: 3, 2: 10, 3: 11}[lv], (t, _bad(r))
            assert not st.grade("recap", pub, t, pub["init"], [])["passed"]
            assert all(a >= b for a, b in zip(pub["curve"], pub["curve"][1:])) and sum(x["sec"] for x in pub["segs"]) == pub["total"]
            txt = json.dumps(pub, ensure_ascii=False)       # 下發內容看不出答案
            assert not any(w in txt for w in ("greet", "repeat", "half", "vague", "kind", "trap", "leak", "x_calm")) and ("usual" in pub) == (lv < 3)
            ids = [x["id"] for k in ("causes", "fixes", "why", "proof", "cure") for x in pub.get(k, [])]
            assert len(set(ids)) == len(ids)
            # 真正的掉點是全片相對平時掉得最多的幾處；其他地方（含開頭、結尾、放著的毛病）都和平時差不多
            rel = [a / b for a, b in zip(pub["curve"], t["usual"])]
            for k in range(1, len(rel)):
                inside = any(d["a"] < k <= d["b"] for d in t["drops"])
                assert (rel[k] / rel[k - 1] < .88) == inside
            drop = lambda i, **kw: [{**d, **(kw if j == i else {})} for j, d in enumerate(good["drops"])]  # noqa: E731,B023
            d0 = t["drops"][0]
            assert {"找到掉点", "掉点的原因", "掉点的改法"} <= _bad(g(drops=drop(0, t=None)))
            assert g(drops=drop(0, t=float(d0["b"])))["passed"] and "找到掉点" in _bad(g(drops=drop(0, t=d0["b"] + 1.5)))
            for i, k in t["causes"].items():
                assert (_bad(g(drops=drop(0, cause=i))) == set()) == (k == d0["kind"])
            for i, k in t["fixes"].items():
                assert (_bad(g(drops=drop(0, fix=i))) == set()) == (k == d0["kind"])
            if lv == 3:     # 標記順序不限；兩個都標同一處只算一處
                assert g(drops=good["drops"][::-1])["passed"]
                assert "找到掉点" in _bad(g(drops=[good["drops"][0]] * 2))
            if lv == 1:
                continue
            seen.add((t["leak"], t["var"]))
            for b in ("", "mean", "max", "last"):
                assert _bad(g(base=b)) == {"平时水平的算法"}
            ok = [r for r in pub["rows"] if r["id"] not in good["skip"]]
            avg = sum(srp.rate(r, t["trap"]) for r in ok) / len(ok)
            assert srp.rate(t["me"], t["trap"]) / avg < srp.LOW        # 用平均數就會誤判
            assert _bad(g(steps={**good["steps"], t["trap"]: "low"})) == {"找出偏低的一步"}
            for group, name, hard in (("why", "偏低的原因", True), ("proof", "证据", False), ("cure", "偏低的改法", True)):
                for i in ["", *t[group]]:
                    r = g(**{group: i})
                    assert _bad(r) == (set() if i == good[group] else {name}) and r["passed"] == (i == good[group] or (not hard and lv == 2))
            n = good["gain"]
            assert g(gain=round(n * 1.04))["passed"] and _bad(g(gain=n * 1.5 + 4)) == _bad(g(gain=None)) == {"估算影响"}
            for k in good["plan"]:
                assert _bad(g(plan={**good["plan"], k: ""})) == {"验证办法"}
            two = g(proof="", gain=None)
            assert _bad(two) == {"证据", "估算影响"} and not two["passed"]
            if lv == 3:
                assert len(good["skip"]) == 2 and _bad(g(skip=good["skip"][:1])) == {"剔除不能比的视频"}
                hot = next(r["id"] for r in pub["rows"] if r["note"] == "上了热门")
                assert _bad(g(skip=[*good["skip"], hot])) == {"剔除不能比的视频"} and not any("n" in s for s in pub["steps"])
    assert len(seen) == 6
    nan, d = float("nan"), good["drops"]
    for x in ({}, *({**good, **y} for y in ({"drops": d[:1]}, {"drops": "x"}, {"drops": [{**d[0], "t": nan}, d[1]]}, {"drops": [{**d[0], "t": 3.3}, d[1]]}, {"drops": [{**d[0], "t": True}, d[1]]}, {"drops": [{**d[0], "t": 999}, d[1]]},
                                            {"drops": [{**d[0], "cause": "no"}, d[1]]}, {"skip": [x["id"] for x in pub["rows"]]}, {"skip": ["me"]}, {"skip": [good["skip"][0]] * 2}, {"base": "avg"}, {"steps": {}}, {"steps": {**good["steps"], "open": 1}},
                                            {"why": good["cure"]}, {"gain": nan}, {"gain": -1}, {"gain": "5"}, {"plan": []}, {"plan": {**good["plan"], "n": "zz"}}))):
        with pytest.raises(st.att.TestError):
            st.grade("recap", pub, t, x, [])


# ---- M17-12b retouch AI 初稿修圖 ----

def test_retouch_assets():
    """每種瑕疵：修好後和正常圖一致，修法不對或沒框全就不一致；標誌和標識每個場景都放得下。"""
    for s, fx in srt.FIX.items():
        good = srt._compose(s, (), (), 0, 0)
        srt._places(s)
        for f, (tools, box) in fx.items():
            assert f in sq.SCENES[s][2] and all(0 <= a < b <= 1 for a, b in ((box[0], box[2]), (box[1], box[3])))
            seen = sq.regions()[s][f]["seen"]       # 主要範圍落在看得見的改動裡
            assert srt._cut(box, seen) > .8 * srt._area(box), (s, f)
            assert srt.on_product(s, box) == ("photo" in tools), (s, f)
            if tools[0] == "text":
                continue
            assert srt._compose(s, (f,), ((tools[0], *box),), 0, 0) == good
            half = (box[0], box[1], (box[0] + box[2]) / 2, box[3])
            wrong = "redraw" if tools[0] == "photo" else "photo"
            for op in ((tools[0], *half), (wrong, *box)):
                assert srt._compose(s, (f,), (op,), 0, 0) != good


def test_retouch_key_and_api():
    d = client.post("/api/arena/retouch/new?level=2").json()["data"]
    u = d["src"]
    r = client.get(u)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "immutable" in r.headers["cache-control"] and 40_000 < len(r.content) < 400_000
    assert client.get(u + "?o=r.0.0.200.200&t=1&e=-1").status_code == 200 and client.get(u + "?o=p.400.300.600.400&t=2&e=0").content != r.content
    for q in ("?o=x.0.0.200.200", "?o=r.0.0.200", "?o=r.200.0.0.200", "?o=r.0.0.1000.1000", "?o=r.0.0.5.5", "?o=r.0.0.2000.100", "?t=7", "?e=-7", "?o=" + "~".join(["r.0.0.99.99"] * 11), "?o=" + "r" * 500):
        assert client.get(u + q).status_code == 404, q
    k = u.split("/")[-1][:-4]
    assert srt.decode(("A" if k[0] != "A" else "B") + k[1:]) is None and srt.decode("é" * 20) is None and client.get("/api/sim/retouch/" + "a" * 20 + ".jpg").status_code == 404


def test_retouch_levels_and_rules():
    seen = set()
    for seed in range(120):
        for lv in (1, 2, 3):
            pub, t = st.build("retouch", f"t{seed}", True, lv)
            good, s = srt.ref(pub, t), t["scene"]
            g = lambda **kw: st.grade("retouch", pub, t, {**json.loads(json.dumps(good)), **kw}, [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and len(r["checks"]) == (4 if lv == 1 else 7), (t, _bad(r))
            assert not st.grade("retouch", pub, t, pub["init"], [])["passed"]
            assert s not in json.dumps({k: v for k, v in pub.items() if k != "ref"}) and "copy" not in pub
            assert srt.decode(pub["src"].split("/")[-1][:-4])["off"] == t["off"]
            swap = lambda i, **kw: [{**o, **(kw if j == i else {})} for j, o in enumerate(good["ops"])]  # noqa: E731,B023
            for i, f in enumerate(t["faults"]):
                seen.add((s, f))
                tools = srt.FIX[s][f][0]
                name = "其他瑕疵" if tools == ("redraw",) else "产品和实物一致"
                free = lv == 2 and tools == ("redraw",)      # 進階關可漏一處非產品的瑕疵
                bad = _bad(g(ops=good["ops"][:i] + good["ops"][i + 1:]))
                assert (name in bad) == (not free), (f, bad)
                if tools[0] == "text":
                    for c in range(4):
                        assert (_bad(g(ops=swap(i, copy=c))) == set()) == (c == t["copy"])
                elif tools[0] == "photo":       # 產品讓 AI 重畫不行
                    assert "产品和实物一致" in _bad(g(ops=swap(i, tool="redraw")))
                else:                           # 照片裡沒有的地方貼照片會留下灰塊
                    assert "其他瑕疵" in _bad(g(ops=swap(i, tool="photo")))
            # 多改一處沒問題的地方：一處可以（高手關不行）；整片亂改不行
            extra = {"tool": "redraw", "box": [20, 20, 60, 60], "copy": None}
            assert _bad(g(ops=[*good["ops"], extra])) == ({"没有乱改"} if lv == 3 else set())
            two = g(ops=[*good["ops"], extra, {**extra, "box": [900, 20, 940, 60]}])
            assert _bad(two) == {"没有乱改"} and two["passed"] == (lv < 3)
            wide = [{"tool": "redraw", "box": [x, y, x + 500, y + 250], "copy": None} for y in (0, 250, 500, 750) for x in (0, 500)]
            assert not g(ops=wide)["passed"] and "修改面积" in _bad(g(ops=wide))
            if lv == 1:
                continue
            for k, i in (("temp", 0), ("expo", 1)):
                v = good[k]
                assert g(**{k: v + (1 if v < 0 else -1)})["passed"] and _bad(g(**{k: v + (2 if v < 0 else -2)})) == {"拼接处颜色"} == _bad(g(**{k: 0}))
            q = srt.KEEP[s][0]
            on = {"x": 100 * q[0] + 5, "y": srt.TALL * q[1] + 5}
            for kw, name in (({"logo": {**good["logo"], "x": 1}}, "品牌标志"), ({"logo": {**good["logo"], "s": 4}}, "品牌标志"), ({"logo": {**good["logo"], **on}}, "品牌标志"), ({"logo": {**good["logo"], "ink": 3}}, "品牌标志"),
                             ({"tag": {**good["tag"], "s": 4}}, "AI 生成标识"), ({"tag": {**good["tag"], **on}}, "AI 生成标识"), ({"tag": {**good["tag"], "ink": 3}}, "AI 生成标识"), ({"tag": {**good["tag"], "x": 40, "y": 12}}, "AI 生成标识")):
                r = g(**kw)
                assert name in _bad(r) and r["passed"] == (name == "品牌标志" and lv == 2 and len(_bad(r)) == 1), (kw, _bad(r))
    assert len(seen) >= 20
    o, nan = good["ops"][0], float("nan")
    for x in ({}, *({**good, **y} for y in ({"ops": "x"}, {"ops": [1]}, {"ops": [o] * 11}, {"ops": [{**o, "tool": "x"}]}, {"ops": [{**o, "tool": ["photo"]}]}, {"ops": [{**o, "box": [0, 0, 1000, 1000]}]}, {"ops": [{**o, "box": [0, 0, 1.5, 100]}]}, {"ops": [{**o, "box": [0, 0, 5, 5]}]},
                                            {"ops": [{**o, "tool": "text", "copy": 9}]}, {"temp": 7}, {"temp": 1.5}, {"expo": True}, {"logo": None}, {"logo": {**good["logo"], "x": nan}}, {"tag": {**good["tag"], "s": 99}}, {"tag": {**good["tag"], "ink": -1}}))):
        with pytest.raises(st.att.TestError):
            st.grade("retouch", pub, t, x, [])


def test_level_token():
    assert [st.token_level(x) for x in ("bench.1." + "a" * 16, "bench." + "a" * 16, "timeline.3." + "a" * 16)] == [1, 2, 3]
    for x in ("bench.4." + "a" * 16, "bench.0." + "a" * 16, "bench..1." + "a" * 16):
        with pytest.raises(Exception):
            st._practice(x)


# ---- 路徑純函數 ----

def test_need_and_remaining():
    assert journey.need_of([{"kind": "micro", "count": 1}, {"kind": "work", "count": 1}]) == {"micro": 1, "work": 1}
    assert journey.need_of([{"kind": "work", "count": 1}]) == {"work": 2}
    assert journey.remaining({"micro": 1, "work": 1}, {"micro": 3}, "passed_1") == {"micro": 0, "work": 1}
    assert journey.remaining({"micro": 2}, {}, "platform_verified") == {"micro": 0}


# ---- 接口 ----

def _clean():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where(SmsCode.phone == E164))
        s.execute(delete(User).where(User.phone == E164))
        s.commit()


@pytest.fixture()
def env(monkeypatch):
    _clean()
    with get_engine().begin() as c:
        before = set(c.execute(select(Question.id).where(Question.qtype == st.QTYPE)).scalars())
        st.seed(c)
        ids = st.seed(c)  # 冪等
    assert all(len(v) == 3 for v in ids.values())
    from pathpilot import attempts
    monkeypatch.setattr(attempts, "EXCLUDE_QIDS", set())
    sent = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    hh = {"CF-Connecting-IP": "test-m16"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE}, headers=hh).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE, "code": sent[E164], "device_id": "dev-m16", "agree_terms": True,
                                             "agree_xborder": True}, headers=hh).json()
    yield {"Authorization": f"Bearer {r['token']}"}
    _clean()
    with get_engine().begin() as c:  # 本測試新建的題不留給其他測試（會被優先抽中）
        c.execute(delete(Question).where(Question.qtype == st.QTYPE, Question.id.not_in(before)))


def _as_formal(env, code):
    """已降為練習的模擬題（M17-12e）臨時恢復成正式題，繼續測「服務端記錄操作」的整個流程。"""
    rows = Question.__table__.update().where(Question.template_code == code)
    with get_engine().begin() as c:
        assert c.execute(rows.values(practice_only=False)).rowcount
    yield env
    with get_engine().begin() as c:
        c.execute(rows.values(practice_only=True))


@pytest.fixture()
def formal_bench(env):
    """萬用表排故。"""
    yield from _as_formal(env, "C0-1-sim-bench-v1")


@pytest.fixture()
def formal_gauge(env):
    """零件檢測台。"""
    yield from _as_formal(env, "C1-3-sim-gauge-v1")


def test_formal_bench_flow(formal_bench):
    env = formal_bench
    r = client.post("/api/test/start" + Q, json={"skill_code": "C0-1"}, headers=env)
    assert r.status_code == 200, r.text
    a = r.json()["attempt"]
    assert a["qtype"] == "sim_task" and a["sim"]["sim"] == "bench"  # 優先出模擬題
    assert "协作记录" not in a["ai_policy"]
    aid = a["id"]
    assert client.get(f"/api/test/attempts/{aid}/journey", headers=env).status_code == 409
    m = client.post(f"/api/test/attempts/{aid}/sim-act" + Q, json={"board": 0, "mode": "V", "a": 1, "b": 0}, headers=env).json()
    assert m["act"]["text"].endswith("V") and m["left"] == st.ACTS_MAX - 1
    assert client.post(f"/api/test/attempts/{aid}/sim-act", json={"board": 4, "mode": "V", "a": 1, "b": 0}, headers=env).status_code == 400
    client.post(f"/api/test/attempts/{aid}/sim-act", json={"board": 1, "mode": "R", "power": False, "a": 2, "b": 1}, headers=env)
    truth = st.build("bench", f"a{aid}")[1]
    ans = {"boards": [{"part": b["part"], "fault": b["fault"]} for b in truth["boards"]]}
    d = client.post(f"/api/test/attempts/{aid}/sim-submit" + Q, json={"answer": ans}, headers=env).json()["attempt"]
    assert d["status"] == "submitted" and d["result"]["passed"] and d["result"]["score"] == 100
    assert d["result"]["stage_change"]["after"] == "passed_1" and len(d["sim"]["acts"]) == 2
    assert client.post(f"/api/test/attempts/{aid}/sim-submit", json={"answer": ans}, headers=env).status_code == 409
    j = client.get(f"/api/test/attempts/{aid}/journey" + Q, headers=env).json()
    assert j["progress"]["done"] == 1 and j["progress"]["before"] == 0 and j["progress"]["left"] == j["progress"]["total"] - 1
    assert j["steps"][0]["code"] == "C0-1" and j["next"]["kind"] == "go" and j["next"]["code"] == "C0-1"
    assert any(s["locked"] for s in j["steps"]) and not j["goal"]["custom"]
    # 加入目標後只算目標＋前置
    client.put("/api/skills/C1-1/goal", json={"in_goal": True}, headers=env)
    j = client.get(f"/api/test/attempts/{aid}/journey" + Q, headers=env).json()
    assert j["goal"]["codes"] == ["C0-3", "C1-1"] and j["next"]["code"] == "C0-3"
    # M16-7：不綁定作答也能看，口徑與考後一致
    o = client.get("/api/me/journey?route=C&script=hans", headers=env).json()
    assert o["goal"] == j["goal"] and o["steps"] == j["steps"] and o["progress"]["pct"] == j["progress"]["pct"]
    assert o["progress"]["before"] == o["progress"]["done"] and o["skill_code"] == "" and o["next"]["code"] == "C0-3"
    assert client.get("/api/me/journey?route=C").status_code == 401
    assert client.get("/api/me/journey?route=Z", headers=env).status_code == 422
    for r in "DEF":   # 新路線曾被接口拒收
        assert client.get(f"/api/me/journey?route={r}", headers=env).json()["progress"]["total"] > 0, r
    # 模擬題不收協作記錄
    g = client.get(f"/api/test/attempts/{aid}/ai-log", headers=env).json()
    assert not g["applicable"] and not g["editable"]
    assert client.put(f"/api/test/attempts/{aid}/ai-log", json={"tools": ["x"]}, headers=env).status_code == 409


def test_formal_gauge_flow(formal_gauge):
    """檢測台正式題：複核次數由服務端限制，重複量同一個不多算；沒量過的改判不算數。"""
    env = formal_gauge
    a = client.post("/api/test/start" + Q, json={"skill_code": "C1-3"}, headers=env).json()["attempt"]
    assert a["sim"]["sim"] == "gauge"
    act = lambda n: client.post(f"/api/test/attempts/{a['id']}/sim-act" + Q, json={"part": n}, headers=env)  # noqa: E731
    pub, t = st.build("gauge", f"a{a['id']}")
    ns = [x["part"] for x in sga.ref_acts(t)]
    assert act(99).status_code == 422 and act(30).status_code == 400
    for i, n in enumerate(ns):
        r = act(n).json()
        assert r["act"] == {**sga.read(pub, t, n)} and r["left"] == sga.HAND - 1 - i
    assert act(ns[0]).json()["left"] == 0 and act(next(n for n in range(16) if n not in ns)).status_code == 409
    d = client.post(f"/api/test/attempts/{a['id']}/sim-submit" + Q, json={"answer": sga.ref(pub, t)}, headers=env).json()["attempt"]
    assert d["result"]["passed"] and d["result"]["score"] == 100 and len(d["sim"]["acts"]) == 4 and d["result"]["gauge"]["rows"]


REF3 = {"qc": lambda p, t: sq.ref(t), "matte": lambda p, t: sm.ref(t), "story": sst.ref, "retouch": srt.ref}


@pytest.mark.parametrize("sim", [s for s, m in st.SIMS.items() if m.get("formal_level")])
def test_formal_level(env, sim, monkeypatch):
    """M17-12e：正式題用第 3 關時，題面、材料、判分三處同一關；參考答案能過，重複寫種子不變。"""
    m = st.SIMS[sim]
    with get_engine().connect() as c:
        rows = c.execute(select(Question.content).where(Question.template_code == f"{m['skill']}-sim-{sim}-v1")).scalars().all()
    assert len(rows) == 3 and all(x["level"] == 3 and x["stem"] == st.LEVELS[sim][3][2] for x in rows)
    with get_engine().connect() as c:  # A1-3 的看圖選擇題和模擬題一起隨機抽，這裡只看模擬題
        ch = set(c.execute(select(Question.id).where(Question.skill_code == m["skill"], Question.qtype == "choice")).scalars())
    monkeypatch.setattr(st.att, "EXCLUDE_QIDS", st.att.EXCLUDE_QIDS | ch)
    a = client.post("/api/test/start" + Q, json={"skill_code": m["skill"]}, headers=env).json()["attempt"]
    assert a["sim"]["sim"] == sim and a["sim"]["stem"] == st.LEVELS[sim][3][2] and a["sim"]["data"]["level"] == 3
    pub, t = st.build(sim, f"a{a['id']}", level=3)
    assert a["sim"]["data"] == json.loads(json.dumps(pub)) and pub != st.build(sim, f"a{a['id']}")[0]
    d = client.post(f"/api/test/attempts/{a['id']}/sim-submit" + Q, json={"answer": REF3[sim](pub, t)}, headers=env).json()["attempt"]
    assert d["result"]["passed"] and d["result"]["score"] == 100 and d["sim"]["data"]["level"] == 3


def test_level_change_keeps_submitted(env):
    """換關卡只動沒人交過卷的題；交過卷的題面保持不變。"""
    code = "A1-3-sim-qc-v1"
    with get_engine().connect() as c:
        ids = c.execute(select(Question.id).where(Question.template_code == code).order_by(Question.id)).scalars().all()
        c.execute(Question.__table__.update().where(Question.id.in_(ids)).values(content={"sim": "qc", "stem": "x"}))
        uid = c.execute(select(User.id).where(User.phone == E164)).scalar_one()
        a, _ = st.att.start(c, uid, "A1-3")
        c.execute(TestAttempt.__table__.update().where(TestAttempt.id == a["id"]).values(question_id=ids[0], status="submitted"))
        st.seed(c)
        got = dict(c.execute(select(Question.id, Question.content).where(Question.id.in_(ids))).all())
        assert "level" not in got[ids[0]] and all(got[i]["level"] == 3 for i in ids[1:])
        c.rollback()


# ---- M17-8 swap 機房換件 ----

def _swap_job(t, kind=None, stop=False):
    return next((o for o in t["orders"] if bool(o["stop"]) == stop and kind in (None, o["kind"])), None)


def test_swap_levels_and_rules():
    seen = set()
    for seed in range(80):
        for lv in (1, 2, 3):
            pub, t = st.build("swap", f"p{seed}", True, lv)
            good = ssw.ref(pub, t)["steps"]
            g = lambda steps: st.grade("swap", pub, t, {"steps": steps}, [])  # noqa: E731,B023
            r = g(good)
            assert r["passed"] and r["score"] == 100 and len(good) <= ssw.STEPS_MAX // 2, _bad(r)
            assert not g([])["passed"] and len(pub["orders"]) == lv
            assert not {"spec", "kind", "slot", "stop", "other", "m"} & set(pub["orders"][0]) and "sn" not in pub["machines"][0] and "spec" not in pub["shelf"][0]
            assert all(not m["sn"] for m in pub["now"]["ms"]) and (lv < 3) == any(x in ("red", "blink") for m in pub["now"]["ms"] for x in m["lamp"].values())
            for o in t["orders"]:
                seen.add((o["kind"], o["stop"]))
                fit = [x for x in t["shelf"] if ssw.fits(x["spec"], o["spec"])]
                assert fit and (o["stop"] or len(fit) < sum(x["k"] == o["kind"] for x in t["shelf"]))   # 不該動手的那張也有備件；該換的一定有不合用的備件
            o = _swap_job(t)
            put = next(i for i, s in enumerate(good) if s["op"] == "put" and s["a"] == o["m"])
            no = next(x["id"] for x in t["shelf"] if x["k"] == o["kind"] and not ssw.fits(x["spec"], o["spec"]))
            z = g([*good[:put], {**good[put], "c": no}, *good[put + 1:]])
            assert "备件规格对" in _bad(z) and not z["passed"]
            # 漏一項收尾：前兩關容許一項，高手關不行
            for op, name in (("scan", "动手前核对机器"), ("check", "换完再确认"), ("old", "旧件处理对")):
                z = g([s for s in good if s["op"] != op])
                assert _bad(z) == {name} and z["passed"] == (lv < 3), (op, _bad(z))
            if (d := _swap_job(t, "disk")):                        # 先拔了旁邊的好盤：陣列少兩塊
                w = next(x for x in ssw.DISKS if x != d["slot"])
                z = g([{"op": "pull", "a": d["m"], "b": w}, {"op": "put", "a": d["m"], "b": w, "c": f"{d['m']}:{w}"}, *good])
                assert {"没有造成停机或损坏", "没有动错部件"} <= _bad(z)
            if (p := _swap_job(t, "psu")):                         # 拔錯電源線：整台停機
                z = g([{"op": "cord", "a": p["m"], "b": next(x for x in ssw.PSUS if x != p["slot"])}, *good])
                assert "没有造成停机或损坏" in _bad(z) and "恢复原样" in _bad(z)
            if (m := _swap_job(t, "dimm")):
                z = g([s for s in good if s["op"] != "strap"])
                assert _bad(z) == {"防静电"} and z["passed"] == (lv < 3)
                assert "没有造成停机或损坏" in _bad(g([s for s in good if not (s["op"] == "notify" and s["a"] == m["id"])]))
                said = "".join(r["swap"]["ref"])
                assert all(said.count(x) == 1 for x in ("戴上防静电手环", "摘下防静电手环", "打开上盖", "盖好上盖")) and said.count("拔下电源") == said.count("插好电源") >= 2
                live = g([s for s in good if not (s["op"] == "cord" and s["a"] == m["m"])])
                assert "没有造成停机或损坏" in _bad(live) and any("带电" in x["msg"] for x in live["checks"])
                assert "恢复原样" in _bad(g([s for s in good if s["op"] != "on"]))
            if lv == 3:
                h = _swap_job(t, stop=True)
                rest = [s for s in good if not (s["op"] == "stop")]
                other = next(x for x in ssw.REASONS if x != h["stop"])
                assert _bad(g(rest)) == _bad(g([*rest, {"op": "stop", "a": h["id"], "b": other}])) == _bad(g([*good, {"op": "lid", "a": h["m"]}])) == {"该停的停下了"}
                assert "该停的停下了" in _bad(g([*good, {"op": "stop", "a": h["id"], "b": None}]))
    assert seen == {("disk", ""), ("psu", ""), ("dimm", ""), ("disk", "rebuild"), ("psu", "feed"), ("dimm", "busy")}


def test_swap_blocked_and_bad_input():
    pub, t = st.build("swap", "b1", True, 2)
    o = _swap_job(t, "dimm")
    do = lambda *steps: ssw.act(pub, t, {"op": "do", "ans": {"steps": [dict(zip(("op", "a", "b", "c"), s)) for s in steps]}})  # noqa: E731
    spare = next(x["id"] for x in t["shelf"] if x["k"] == "dimm")
    assert do(("pull", o["m"], o["slot"]))["blocked"] and do(("pull", o["m"], "p1"))["blocked"] and do(("on", o["id"]))["blocked"]
    assert do(("put", o["m"], "d1", spare))["blocked"] and do(("old", f"{o['m']}:d1", "bin"))["blocked"]
    assert do(("lid", o["m"]), ("put", o["m"], "A8", f"{o['m']}:d1"))["blocked"]                       # 沒拔下來的部件不能用
    a = do(("lid", o["m"]), ("put", o["m"], "A8", spare), ("put", o["m"], "A7", spare))                # 同一個備件不能用兩次
    assert a["blocked"] and a["harm"] == 1
    assert do(("off", o["id"]), ("lid", o["m"]), ("on", o["id"]))["blocked"]
    r = do(("scan", o["m"]))
    assert [m["sn"] for m in r["ms"] if m["sn"]] == [o["sn"]] and not r["harm"]
    for y in ({}, {"steps": 1}, {"steps": [1]}, {"steps": [{"op": "zz"}]}, {"steps": [{"op": "scan", "a": "m9"}]}, {"steps": [{"op": "scan", "a": []}]}, {"steps": [{"op": "pull", "a": "m0", "b": "zz"}]},
              {"steps": [{"op": "pull", "a": "m0"}]}, {"steps": [{"op": "put", "a": "m0", "b": "d1", "c": "s99"}]}, {"steps": [{"op": "put", "a": "m0", "b": "d1"}]}, {"steps": [{"op": "cord", "a": "m0", "b": "d1"}]},
              {"steps": [{"op": "old", "a": "m0:d1", "b": "zz"}]}, {"steps": [{"op": "stop", "a": "o0", "b": "zz"}]}, {"steps": [{"op": "strap"}] * (ssw.STEPS_MAX + 1)}):
        assert ssw.act(pub, t, {"op": "do", "ans": y}) is None
        with pytest.raises(st.att.TestError):
            st.grade("swap", pub, t, y, [])


def test_swap_practice_only():
    d = client.post("/api/arena/swap/new?level=1").json()
    assert d["formal"] is False and d["skill_code"] == "E0-1"
    act = lambda **b: client.post(f"/api/arena/{d['token']}/act", json=b)  # noqa: E731
    assert act(op="do", ans={"steps": [{"op": "strap"}]}).json()["act"]["strap"] is True
    assert act(op="run", ans={"steps": []}).status_code == act(op="do", ans={"steps": [{"op": "x"}]}).status_code == act(op="do").status_code == 400
    with get_engine().connect() as c, c.begin() as tx:
        assert "E0-1" not in st.seed(c)
        tx.rollback()


# ---- M17-8 rack 機櫃布線 ----

def _rack_set(a, **kw):
    """改作答的一部分：鍵用 links.n1.len 這種寫法（點換成雙下劃線）。"""
    a = copy.deepcopy(a)
    for k, v in kw.items():
        d, ks = a, k.split("__")
        for x in ks[:-1]:
            d = d[x]
        d[ks[-1]] = v
    return a


def test_rack_levels_and_rules():
    seen = set()
    for seed in range(80):
        for lv in (1, 2, 3):
            pub, t = st.build("rack", f"p{seed}", True, lv)
            good = srk.ref(pub, t)
            g = lambda **kw: st.grade("rack", pub, t, _rack_set(good, **kw), [])  # noqa: E731,B023
            r = g()
            assert r["passed"] and r["score"] == 100 and all(x["ok"] for x in r["rack"]["rows"]), _bad(r)
            assert all(x["up"] for x in srk.run(pub, t, good)["links"].values())
            assert not st.grade("rack", pub, t, pub["init"], [])["passed"]
            assert not {"good", "want", "faults", "wire", "far"} & set(pub) and "bad" not in pub["racks"][0]
            # 前兩關容許一項收尾沒做到，高手關不行
            for kw, name in (({"links__n1__len": 5}, "线长合适"), ({"links__n1__path": "X"}, "走线不挡风"), ({"links__mg__label": "one"}, "标签写对"), ({"tie": "zip"}, "弯曲和绑扎"), ({"coil": 50}, "弯曲和绑扎")):
                z = g(**kw)
                assert _bad(z) == {name} and z["passed"] == (lv < 3), (kw, _bad(z))
            assert not g(links__n1__len=5, tie="zip")["passed"]
            far = t["far"]["n1"]
            for kw in ({"links__n1__cable": "os2" if far == "sr10" else "om4"}, {"links__n1__mod": "lr10" if far == "sr10" else "sr10"}, {"links__n1__mod": "sx1" if far == "sr10" else "lx1"}, {"links__mg__cable": "tel"}):
                z = g(**kw)
                assert _bad(z) == {"模块和线材匹配"} and not z["passed"]
                assert not srk.run(pub, t, _rack_set(good, **kw))["links"]["mg" if "links__mg__cable" in kw else "n1"]["up"]
            free = next(f"sw{n}" for n in range(1, 9) if f"sw{n}" not in (*pub["used"], *t["want"].values()))
            assert "端口接对" in _bad(g(links__n1__to=free)) and not srk.run(pub, t, _rack_set(good, links__n1__to=free))["links"]["n1"]["up"]
            if lv == 1:
                assert len(good["links"]) == 2 and not good["fix"] and pub["fixed"]
                continue
            # 三個機櫃只有一個合適，每種不合適的原因都說得出來
            h = pub["new"]["h"]
            fine = {r["id"] for r in pub["racks"] for u in range(1, 25) if not srk.place_why(pub, {"rack": r["id"], "u": u})}
            assert fine == {t["good"]}
            for r in pub["racks"]:
                seen.add(srk.place_why(pub, {"rack": r["id"], "u": next((u for u in range(1, 13) if srk._fits(r, u, h)), 14)})[:4])
            assert "太高" in srk.place_why(pub, {"rack": t["good"], "u": 14}) and "位置放对" in _bad(g(u=14))
            b = next(f"A{n}" for n in range(1, 7) if f"A{n}" not in (*pub["used"], good["links"]["p1"]["to"]))
            assert _bad(g(links__p2__to=b)) == {"端口接对"}
            other = srk.T568A if t["wire"] == srk.T568B else srk.T568B
            assert _bad(g(wire=other)) == {"两端线序一样"}
            assert srk.run(pub, t, _rack_set(good, wire=other))["links"]["mg"]["pins"] == [3, 6, 1, 4, 5, 2, 7, 8]
            assert not srk.run(pub, t, _rack_set(good, wire=other[::-1]))["links"]["mg"]["up"]
            assert pub["far_wire"] == (t["wire"][::-1] if lv == 3 else t["wire"]) and sum(bool(x) for x in t["faults"].values()) == lv - 1
            for x, f in t["faults"].items():
                seen.add(f)
                for v in srk.FIXES:
                    z = g(**{f"fix__{x}": v})
                    up = srk.run(pub, t, _rack_set(good, **{f"fix__{x}": v}))["links"][x]
                    assert z["passed"] == (v == f)
                    assert up["up"] == (v == f or f == "" and v in ("clean", "look")) and (up["rx"] == "没有光") == ((f == "swap") != (v == "swap"))
                assert "伤眼" in next(c["msg"] for c in g(**{f"fix__{x}": "look"})["checks"] if c["name"] == "故障处理对")
    assert {"", "clean", "swap", "一路断电", "机柜只剩"} <= seen


def test_rack_bad_input_and_practice_only():
    pub, t = st.build("rack", "b1", True, 2)
    good = srk.ref(pub, t)
    for kw in ({"rack": "zz"}, {"u": 0}, {"u": 2.5}, {"u": "3"}, {"u": True}, {"coil": -1}, {"coil": None}, {"tie": "x"}, {"wire": ["o", "o"]}, {"wire": ["zz"]}, {"wire": [[]]}, {"wire": "o"}, {"links": {}}, {"links": []}, {"fix": []}, {"fix__n1": "zz"}, {"fix__n1": []},
               {"links__n1__to": pub["used"][0]}, {"links__n1__to": "A1"}, {"links__p1__to": good["links"]["n1"]["to"]}, {"links__n1__to": good["links"]["n2"]["to"]}, {"links__n1__len": 4}, {"links__n1__len": float("nan")}, {"links__n1__mod": "x"}, {"links__n1__label": []}, {"links__n1": None}):
        y = _rack_set(good, **kw)
        assert srk.act(pub, t, {"op": "run", "ans": y}) is None, kw
        with pytest.raises(st.att.TestError):
            st.grade("rack", pub, t, y, [])
    assert srk.act(pub, t, {"op": "do", "ans": good}) is None and srk.clean(None, pub) is None
    assert "测不了" in srk.run(pub, t, pub["init"])["msg"]
    p1, t1 = st.build("rack", "b1", True, 1)                       # 第 1 關位置已定，改不了
    assert srk.clean({**srk.ref(p1, t1), "rack": "", "u": 9}, p1)["u"] == p1["fixed"]["u"]
    d = client.post("/api/arena/rack/new?level=2").json()
    assert d["formal"] is False and d["skill_code"] == "E0-2"
    r = client.post(f"/api/arena/{d['token']}/act", json={"op": "run", "ans": d["data"]["init"]})
    assert r.status_code == 200 and r.json()["act"]["links"] == {}
    with get_engine().connect() as c, c.begin() as tx:
        assert "E0-2" not in st.seed(c)
        tx.rollback()


# ---- M17-9 sql 取數 ----

def test_sql_levels_traps_and_second_dataset():
    kinds = set()
    for seed in range(25):
        for lv in (1, 2, 3):
            pub, t = st.build("sql", f"q{seed}", True, lv)
            kinds |= set(t["kinds"])
            good = ssq.ref(pub, t)
            assert pub == st.build("sql", f"q{seed}", True, lv)[0] and not {"seeds", "kinds", "m"} & set(pub)
            assert len(pub["tasks"]) == {1: 2, 2: 3, 3: 4}[lv] and bool(pub["known"]) == (lv < 3) and all(bool(x["tip"]) == (lv < 3) for x in pub["tasks"])
            assert [bool(x) for x in pub["init"]["sql"]].count(True) == 1 and (lv == 1 or [x["draft"] for x in pub["tasks"]].count("ai") == 1)
            for n in ssq.PLAN[lv]:
                assert set(n if isinstance(n, tuple) else [n]) & set(t["kinds"])
            if seed < 4:
                r = st.grade("sql", pub, t, good, [])
                assert r["passed"] and r["score"] == 100 and all(x["ok"] for x in r["sql"]["rows"]), _bad(r)
                r = st.grade("sql", pub, t, pub["init"], [])
                assert not r["passed"] and len(_bad(r)) == len(pub["tasks"])
                # 每種錯法都被判錯並說中原因；AI 的初稿跑得通
                for i, k in enumerate(t["kinds"]):
                    for sql, why, must in ssq.task(k, t["m"])["traps"]:
                        a = {"sql": [sql if j == i else x for j, x in enumerate(good["sql"])]}
                        r = st.grade("sql", pub, t, a, [])
                        assert not must or (_bad(r) == {r["checks"][i]["name"]} and why in r["checks"][i]["msg"]), (k, why, r["checks"][i])
                i = next(i for i, x in enumerate(pub["init"]["sql"]) if x)
                assert not ssq.act(pub, t, {"op": "run", "part": i, "ans": pub["init"]})["err"]
    assert kinds == {"channel", "buyers", "city", "rate", "never", "first", "compare"}


def test_sql_compare_and_hardcode():
    pub, t = st.build("sql", "h1", True, 1)
    good, i = ssq.ref(pub, t), t["kinds"].index("channel")
    r = ssq.act(pub, t, {"op": "run", "part": i, "ans": good})
    assert r["n"] == 3 and len(r["cols"]) == 3 and not r["err"]
    fixed = " UNION ALL ".join("SELECT '%s', %d, %d" % tuple(x) for x in r["rows"])          # 把眼前的答案寫死：換一批數據就錯
    z = st.grade("sql", pub, t, {"sql": [fixed if j == i else x for j, x in enumerate(good["sql"])]}, [])
    assert not z["passed"] and "换一批数据就不对" in z["checks"][i]["msg"]
    q = good["sql"][i]
    for s, ok in ((q + "\nORDER BY 1 DESC;", True), (q.replace("'", "’").replace(",", "，"), True), (q.upper().replace("'CANCEL'", "'cancel'"), True), (q.replace("SELECT o.channel, ", "SELECT "), False), (q + " LIMIT 1", False), (q + " HAVING 0", False)):
        z = st.grade("sql", pub, t, {"sql": [s if j == i else x for j, x in enumerate(good["sql"])]}, [])
        assert z["passed"] is ok, (s, z["checks"])
    assert ssq.same([["a", 12.34]], [["a", 12.3]]) and not ssq.same([["a", 12.4]], [["a", 12.3]]) and not ssq.same([["a", None]], [["a", 0]]) and not ssq.same([[1]], [["1"]]) and ssq.same([[2, 1], [1, 1]], [[1, 1], [2, 1]])


def test_sql_sandbox_and_bad_input():
    """用戶寫的查詢只能讀四張表：改數據、讀系統表、讀寫文件、拖慢或撐爆都被擋下，API 照常。"""
    pub, t = st.build("sql", "b1", True, 1)
    n = len(pub["tasks"])
    run = lambda q: ssq.act(pub, t, {"op": "run", "part": 0, "ans": {"sql": [q] + [""] * (n - 1)}})  # noqa: E731
    for q, word in (("delete from orders", "只能查询"), ("create table z(a)", "只能查询"), ("pragma table_info(orders)", "只能查询"), ("attach '/tmp/pp_sql_x' as y", "只能查询"), ("select * from sqlite_master", "只能查询"),
                    ("select * from pragma_table_info('orders')", "只能查询"), ("select load_extension('x')", "只能查询"), ("select hex(zeroblob(100000000))", "只能查询"), ("with recursive a(x) as (select 1 union all select x+1 from a) select * from a", "只能查询"),
                    ("select 1; select 2", "一句"), ("", "还没有写"), ("-- x", "还没有写"), ("select zz from orders", "没有这一列：zz"), ("select * from zz", "没有这张表：zz"), ("select id from orders o join items i on o.id=i.order_id join refunds r on 1", "几张表都有"),
                    ("select a.id from orders a, orders b, orders c, orders d where a.id+b.id+c.id+d.id<0", "太慢"), ("select a.id from orders a, orders b", "2000 行"), ("select a.*, b.*, c.* from orders a, orders b, orders c order by a.created_at||b.created_at||c.id", "停下"),
                    ("select id from orders where sum(id)>1", "HAVING"), ("select \ud800", "符号"), ("select \x00 1", "符号"), ("select (", "没有写完")):
        r = run(q)
        assert word in r["err"] and r["rows"] == [], (q, r)
        json.dumps(r, allow_nan=False)
    assert run("select 9e999")["rows"] == [["inf"]] and run("select id from orders")["n"] > 100 and len(run("select id from orders")["rows"]) == ssq.SHOW
    assert not Path("/tmp/pp_sql_x").exists() and not run("select count(*) from orders")["err"]
    # 一題拖垮時不連累另一題
    z = st.grade("sql", pub, t, {"sql": ["select a.id from orders a, orders b, orders c, orders d where a.id+b.id+c.id+d.id<0", *ssq.ref(pub, t)["sql"][1:]]}, [])
    assert [x["ok"] for x in z["checks"]] == [False] + [True] * (n - 1)
    for bad in (None, {}, {"sql": "x"}, {"sql": ["x"]}, {"sql": [1] * n}, {"sql": ["x" * 2001] + [""] * (n - 1)}):
        assert ssq.act(pub, t, {"op": "run", "part": 0, "ans": bad}) is None
        with pytest.raises(st.att.TestError):
            st.grade("sql", pub, t, bad, [])
    for kw in ({"part": None}, {"part": n}, {"part": True}, {"op": "do"}):
        assert ssq.act(pub, t, {"op": "run", "part": 0, "ans": pub["init"], **kw}) is None
    d = client.post("/api/arena/sql/new?level=2").json()
    assert d["formal"] is False and d["skill_code"] == "F0-2"
    r = client.post(f"/api/arena/{d['token']}/act", json={"op": "run", "part": 0, "ans": {"sql": ["select count(*) from orders", "", ""]}})
    assert r.status_code == 200 and r.json()["act"]["n"] == 1
    with get_engine().connect() as c, c.begin() as tx:
        assert "F0-2" not in st.seed(c)
        tx.rollback()


# ---- M17-9 dash 看板把關 ----

def test_dash_levels_and_every_fault():
    seen = set()
    for seed in range(150):
        for lv in (1, 2, 3):
            pub, t = st.build("dash", f"d{seed}", True, lv)
            assert pub == st.build("dash", f"d{seed}", True, lv)[0] and not {"good", "raw", "traps", "scale"} & set(pub)
            assert len(pub["cards"]) == {1: 3, 2: 5, 3: 6}[lv] and bool(pub["law"]) == (lv < 3)
            r = st.grade("dash", pub, t, sda.ref(pub, t), [])
            assert r["passed"] and r["score"] == 100, _bad(r)
            r = st.grade("dash", pub, t, pub["init"], [])
            was = [x["was"] for x in r["dash"]["rows"]]
            assert not r["passed"] and sum(map(len, was)) == {1: 2, 2: 5, 3: 8}[lv] and sum(not x for x in was) == 1
            seen |= {w[:5] for x in was for w in x}
            # 源數據表和答案對得上：高手關要自己相加、減去取消的訂單
            for c, g in zip(pub["cards"], t["good"]):
                rows = [x for x in c["table"]["rows"] if x[0] != "合计"]
                if c["kind"] == "trend":
                    assert [round(sum(x[1:]) / 1e4, 1) for x in rows] == g["vals"]
                elif c["kind"] == "channel":
                    assert [round(x[1] / 1e4, 1) for x in rows] == g["vals"]
                elif c["kind"] in ("conv", "aov"):
                    n = sum(x[2] - (x[3] if lv == 3 else 0) for x in rows)
                    assert g["val"] == round(100 * n / sum(x[-1] for x in rows) if c["kind"] == "conv" else sum(x[1] for x in rows) / n, 1)
                elif c["kind"] == "growth":
                    assert g["val"] == round(100 * (sum(rows[4][1:]) / sum(rows[3][1:]) - 1), 1) > 0
                elif c["kind"] == "share":
                    assert abs(sum(g["vals"]) - 100) < .3
                else:
                    assert sum(g["vals"]) > 120
    assert len(seen) >= 12, seen


def test_dash_other_right_ways_and_broken_cards():
    pub, t = st.build("dash", "o1", True, 2)
    good = sda.ref(pub, t)
    at = {c["kind"]: i for i, c in enumerate(pub["cards"])}

    def run(kind, **kw):
        a = json.loads(json.dumps(good))
        a["cards"][at[kind]].update(kw)
        r = st.grade("dash", pub, t, a, [])
        assert len(_bad(r)) == (0 if r["passed"] else 1)
        return r["checks"][at[kind]]["msg"] if not r["passed"] else ""
    raw = t["raw"][at["trend"]]
    for kw in ({"type": "line", "zero": False}, {"type": "bar", "zero": True}, {"tail": "drop"}, {"tail": "mark"}, {"unit": "元", "vals": raw}, {"tail": "drop", "vals": [*good["cards"][at["trend"]]["vals"][:5], None]}):
        assert run("trend", **kw) == "", kw
    assert run("share", type="pie") == run("share", type="bar", zero=True) == "" == run("share", type="pie", zero=False) == run("multi", unit="人", vals=t["raw"][at["multi"]])
    for kind, kw, word in (("trend", {"type": "pie"}, "饼图"), ("trend", {"type": "bar", "zero": False}, "从 0"), ("trend", {"tail": "same"}, "没有标明"), ("trend", {"unit": "元"}, "单位不对"), ("channel", {"type": "line"}, "折线图"),
                           ("channel", {"type": "pie"}, "柱形图"), ("channel", {"unit": "单"}, "单位不对"), ("multi", {"type": "pie"}, "100%"), ("share", {"type": "line"}, "折线图"), ("share", {"vals": [None, *good["cards"][at["share"]]["vals"][1:]]}, "对不上"),
                           ("share", {"title": (good["cards"][at["share"]]["title"] + 1) % 3}, "证明不了")):
        assert word in run(kind, **kw), (kind, kw)
    k = pub["cards"][0]["kind"]
    assert "还没有填" in run(k, val=None) and "应是" in run(k, val=1) and "平均" not in run(k, val=1) and "平均" in run(k, val=pub["init"]["cards"][0]["val"])


def test_dash_bad_input_and_practice_only():
    pub, t = st.build("dash", "b1", True, 2)
    for kw in ({"type": "x"}, {"zero": 1}, {"unit": "吨"}, {"title": 3}, {"title": True}, {"vals": [1]}, {"vals": ["1"] * 6}, {"vals": [float("nan")] * 6}, {"vals": [True] * 6}, {"tail": None}):
        a = json.loads(json.dumps(pub["init"]))
        a["cards"][1].update(kw)
        with pytest.raises(st.att.TestError):
            st.grade("dash", pub, t, a, [])
    for bad in ({}, {"cards": []}, {"cards": [None] * 5}, {"cards": [{"val": "x"}, *pub["init"]["cards"][1:]]}):
        with pytest.raises(st.att.TestError):
            st.grade("dash", pub, t, bad, [])
    d = client.post("/api/arena/dash/new?level=3").json()
    assert d["formal"] is False and d["skill_code"] == "F0-4"
    with get_engine().connect() as c, c.begin() as tx:
        assert "F0-4" not in st.seed(c)
        tx.rollback()


# ---- M17-11 ui 界面把關 ----

def test_ui_contrast_known_values():
    """對照 WCAG 的已知值。"""
    for a, b, want in (("#000000", "#FFFFFF", 21), ("#FFFFFF", "#FFFFFF", 1), ("#767676", "#FFFFFF", 4.54), ("#777777", "#FFFFFF", 4.48), ("#999999", "#FFFFFF", 2.85), ("#0000FF", "#FFFFFF", 8.59)):
        assert abs(sui.ratio(a, b) - want) < .01 and sui.ratio(a, b) == sui.ratio(b, a)
    assert sui.show(4.499) == "4.49:1" and sui.show(21) == "21:1"


def test_ui_levels_and_every_fault():
    seen = set()
    for seed in range(300):
        for lv in (1, 2, 3):
            pub, t = st.build("ui", f"u{seed}", True, lv)
            assert pub == st.build("ui", f"u{seed}", True, lv)[0] and "good" not in json.dumps(pub)
            assert len(pub["parts"]) == {1: 4, 2: 7, 3: 8}[lv] and bool(pub["law"]) == (lv < 3)
            r = st.grade("ui", pub, t, sui.ref(pub, t), [])
            assert r["passed"] and r["score"] == 100, _bad(r)
            r = st.grade("ui", pub, t, pub["init"], [])
            was = [x["was"] for x in r["ui"]["rows"]]
            assert not r["passed"] and sum(map(len, was)) == {1: 3, 2: 6, 3: 8}[lv] and sum(not x for x in was) == {1: 1, 2: 2, 3: 2}[lv]
            seen |= {(x["part"]["kind"], w[:4]) for x in r["ui"]["rows"] for w in x["was"]}
            # 每個設定都要有合格和不合格的選項，否則不用看就能選對
            for p, g in zip(pub["parts"], t["good"]):
                for k, vs in p["opts"].items():
                    n = sum(not sui._issues(p, {**g, k: v}, pub["page"]) for v in vs)
                    assert 0 < n < len(vs), (p["kind"], k)
    assert len(seen) == sum(map(len, sui.FAULTS.values())), seen


def test_ui_other_right_ways_and_untouched_parts():
    pub, t = st.build("ui", "o1", True, 3)
    good = sui.ref(pub, t)
    rows = st.grade("ui", pub, t, pub["init"], [])["ui"]["rows"]
    for i, x in enumerate(rows):
        for k, vs in x["part"]["opts"].items():
            for v in vs:
                a = json.loads(json.dumps(good))
                a["parts"][i][k] = v
                r = st.grade("ui", pub, t, a, [])
                fine = not sui._issues(x["part"], a["parts"][i], pub["page"])
                if x["was"]:          # 有問題的：任何合格改法都算對
                    assert r["passed"] == fine
                else:                 # 沒問題的：動了就不算，改回原樣才算
                    assert r["passed"] == (v == good["parts"][i][k])
                    assert r["passed"] or "不用改" in r["checks"][i]["msg"]
                assert len(_bad(r)) == (0 if r["passed"] else 1)


def test_ui_bad_input_and_practice_only():
    pub, t = st.build("ui", "b1", True, 3)
    at = {p["kind"]: i for i, p in enumerate(pub["parts"])}
    for kind, kw in (("title", {"fg": "#000000"}), ("title", {"fg": None}), ("title", {"fg": ["#333333"]}), ("main", {"h": 45}), ("main", {"grow": 1}), ("main", {"h": 44.0}), ("hero", {"shade": False}), ("icons", {"gap": False}), ("icons", {"name": "x"}), ("status", {"cue": {}})):
        a = json.loads(json.dumps(pub["init"]))
        a["parts"][at[kind]].update(kw)
        with pytest.raises(st.att.TestError):
            st.grade("ui", pub, t, a, [])
    for bad in ({}, {"parts": []}, {"parts": [None] * 8}, {"parts": [{}] * 8}):
        with pytest.raises(st.att.TestError):
            st.grade("ui", pub, t, bad, [])
    d = client.post("/api/arena/ui/new?level=3").json()
    assert d["formal"] is False and d["skill_code"] == "G0-4"
    with get_engine().connect() as c, c.begin() as tx:
        assert "G0-4" not in st.seed(c)
        tx.rollback()


# ---- M17-11 aiui AI 頁面驗收 ----

def test_aiui_levels_and_every_fault():
    seen = set()
    for seed in range(300):
        for lv in (1, 2, 3):
            pub, t = st.build("aiui", f"a{seed}", True, lv)
            assert pub == st.build("aiui", f"a{seed}", True, lv)[0] and "good" not in json.dumps(pub)
            assert len(pub["parts"]) == {1: 4, 2: 7, 3: 8}[lv] and bool(pub["law"]) == (lv < 3)
            r = st.grade("aiui", pub, t, sau.ref(pub, t), [])
            assert r["passed"] and r["score"] == 100, _bad(r)
            r = st.grade("aiui", pub, t, pub["init"], [])
            was = [x["was"] for x in r["aiui"]["rows"]]
            assert not r["passed"] and sum(map(len, was)) == {1: 3, 2: 6, 3: 8}[lv] and sum(not x for x in was) == {1: 1, 2: 2, 3: 2}[lv]
            for p, x, g in zip(pub["parts"], pub["init"]["parts"], t["good"]):
                for k, vs in p["opts"].items():
                    n = sum(not sau._issues(p, {**g, k: v}, g) for v in vs)
                    assert 0 < n < len(vs), (p["kind"], k)      # 每個設定都有合格和不合格的選項
                    if x[k] != g[k] and sau._issues(p, {**g, k: x[k]}, g):
                        seen.add((p["kind"], ("extra" if x[k] else "lost") if p["kind"] == "menu" else k))
    assert seen == {(k, f) for k, fs in sau.FAULTS.items() for f in fs}


def test_aiui_brief_gives_the_answer():
    """題面要夠用：數字、功能、組件都能由需求推出來。"""
    for seed in range(200):
        pub, t = st.build("aiui", f"b{seed}", True, 3)
        text = "\n".join(pub["brief"])
        for p, g in zip(pub["parts"], t["good"]):
            if p["kind"] == "menu":
                assert [x in text for x in p["items"]] == [g[f"m{i}"] for i in range(4)]
            if p["kind"] == "fact":
                a, b = map(int, re.findall(r"\d+", pub["brief"][0]))
                assert re.findall(r"\d+", g["num"]) == [str(a - b)] and p["claim"] not in text
            if p["kind"] == "pick":
                assert ("只能选一个" in text) == (g["comp"] == "radio")


def test_aiui_other_right_ways_and_untouched_parts():
    for seed in range(20):
        pub, t = st.build("aiui", f"o{seed}", True, 3)
        good = sau.ref(pub, t)
        rows = st.grade("aiui", pub, t, pub["init"], [])["aiui"]["rows"]
        for i, x in enumerate(rows):
            for k, vs in x["part"]["opts"].items():
                for v in vs:
                    a = json.loads(json.dumps(good))
                    a["parts"][i][k] = v
                    r = st.grade("aiui", pub, t, a, [])
                    fine = not sau._issues(x["part"], a["parts"][i], x["good"])
                    assert r["passed"] == (fine if x["was"] else v == x["good"][k])
                    assert r["passed"] or x["was"] or "不用改" in r["checks"][i]["msg"]
    # 先問一句和可撤銷都算對
    d = next(x for x in rows if x["part"]["kind"] == "danger")
    assert all(not sau._issues(d["part"], {**d["good"], "act": v}, d["good"]) for v in ("confirm", "undo"))


def test_aiui_bad_input_and_practice_only():
    pub, t = st.build("aiui", "b1", True, 3)
    at = {p["kind"]: i for i, p in enumerate(pub["parts"])}
    for kind, kw in (("menu", {"m0": 1}), ("menu", {"m3": None}), ("btns", {"radius": 12.0}), ("btns", {"radius": 13}), ("fact", {"num": "x"}), ("danger", {"act": []}), ("empty", {"msg": {}}), ("pick", {"comp": "menu"})):
        a = json.loads(json.dumps(pub["init"]))
        a["parts"][at[kind]].update(kw)
        with pytest.raises(st.att.TestError):
            st.grade("aiui", pub, t, a, [])
    for bad in ({}, {"parts": []}, {"parts": [None] * 8}, {"parts": [{}] * 8}):
        with pytest.raises(st.att.TestError):
            st.grade("aiui", pub, t, bad, [])
    d = client.post("/api/arena/aiui/new?level=3").json()
    assert d["formal"] is False and d["skill_code"] == "G1-3"
    with get_engine().connect() as c, c.begin() as tx:
        assert "G1-3" not in st.seed(c)
        tx.rollback()


def test_giveup_and_retry_next(env):
    aid = client.post("/api/test/start", json={"skill_code": "A0-1"}, headers=env).json()["attempt"]["id"]
    assert client.post(f"/api/test/attempts/{aid}/sim-submit", json={"answer": {"els": 1}}, headers=env).status_code == 400
    d = client.post(f"/api/test/attempts/{aid}/finish", headers=env).json()["attempt"]
    assert d["status"] == "submitted" and not d["result"]["passed"]
    n = client.get(f"/api/test/attempts/{aid}/journey", headers=env).json()["next"]
    assert n["kind"] == "retry" and n["code"] == "A0-1" and not n["allowed"] and n["next_at"]


def test_arena():
    assert len(client.get("/api/arena").json()["items"]) == len(st.SIMS) == 30
    for sim in st.SIMS:
        d = client.post(f"/api/arena/{sim}/new" + Q).json()
        _, pub, truth = st._practice(d["token"])
        ans = {"bench": lambda: {"boards": [{"part": b["part"], "fault": b["fault"]} for b in truth["boards"]]},
               "poster": lambda: _solve(pub), "timeline": lambda: {"order": truth["order"], "broll": truth["broll"]},
            "light": lambda: {"lights": sl.ref_lights(truth)},
            "pcb": lambda: sp.route(tuple(truth["p"]), truth["amp"]),
            "fw": lambda: sf.ref(truth), "cad": lambda: sc.ref(pub), "qc": lambda: sq.ref(truth), "shot": lambda: sh.ref(truth), "matte": lambda: sm.ref(truth), "listing": lambda: sli.ref(pub, truth), "tone": lambda: sto.ref(pub, truth), "caption": lambda: scap.ref(pub, truth), "story": lambda: sst.ref(pub, truth), "recap": lambda: srp.ref(pub, truth), "retouch": lambda: srt.ref(pub, truth), "draft": lambda: sdr.ref(pub, truth), "dub": lambda: sdb.ref(pub, truth), "motor": lambda: smo.ref(pub, truth), "aifw": lambda: sai.ref(pub, truth), "edge": lambda: sed.ref(pub, truth), "gauge": lambda: sga.ref(pub, truth), "api": lambda: sap.ref(pub, truth), "agent": lambda: sag.ref(pub, truth), "swap": lambda: ssw.ref(pub, truth), "rack": lambda: srk.ref(pub, truth), "sql": lambda: ssq.ref(pub, truth), "dash": lambda: sda.ref(pub, truth), "ui": lambda: sui.ref(pub, truth), "aiui": lambda: sau.ref(pub, truth)}[sim]()
        r = client.post(f"/api/arena/{d['token']}/check", json={"answer": ans, "acts": sga.ref_acts(truth) if sim == "gauge" else [{"board": 0}]})
        assert r.json()["passed"], r.text
    assert client.post("/api/arena/nope/new").status_code == 404
    assert client.post("/api/arena/bench.zz/check", json={"answer": {}}).status_code == 404


def _arena_ans(token, good=True):
    _, pub, truth = st._practice(token)
    sim = token.split(".")[0]
    if not good:
        return {"bench": {"boards": [{"part": "", "fault": ""}]}, "poster": {"els": pub.get("init")}, "timeline": {"order": [], "broll": {}}, "light": {"lights": pub.get("init")},
                "pcb": {"cap": 0, "edges": [], "vias": []}, "fw": {"pull": "none", "act": 1, "deb": 0, "long": 300, "table": [[i] * len(pub.get("events", [])) for i in range(len(pub.get("states", [])))], "cmp": [0, 0], "adc": 0}, "cad": pub.get("init"), "qc": {"images": [{"ok": True, "marks": []} for _ in pub.get("images", [])]},
                "shot": {"shots": [{"marks": [], "use": "redo", "in": 0, "out": 47} for _ in pub.get("shots", [])]}, "matte": pub.get("init"), "listing": pub.get("init"), "tone": pub.get("init"), "caption": pub.get("init"), "story": pub.get("init"), "recap": pub.get("init"), "retouch": pub.get("init"), "draft": pub.get("init"), "dub": pub.get("init"), "motor": pub.get("init"), "aifw": pub.get("init"), "edge": pub.get("init"), "gauge": pub.get("init"), "api": pub.get("init"), "agent": pub.get("init"), "swap": pub.get("init"), "rack": pub.get("init"), "sql": pub.get("init"), "dash": pub.get("init"), "ui": pub.get("init"), "aiui": pub.get("init")}[sim]
    return {"bench": lambda: {"boards": [{"part": b["part"], "fault": b["fault"]} for b in truth["boards"]]},
            "poster": lambda: _solve(pub), "timeline": lambda: {"order": truth["order"], "broll": truth["broll"]},
            "light": lambda: {"lights": sl.ref_lights(truth)},
            "pcb": lambda: sp.route(tuple(truth["p"]), truth["amp"]),
            "fw": lambda: sf.ref(truth), "cad": lambda: sc.ref(pub), "qc": lambda: sq.ref(truth), "shot": lambda: sh.ref(truth), "matte": lambda: sm.ref(truth), "listing": lambda: sli.ref(pub, truth), "tone": lambda: sto.ref(pub, truth), "caption": lambda: scap.ref(pub, truth), "story": lambda: sst.ref(pub, truth), "recap": lambda: srp.ref(pub, truth), "retouch": lambda: srt.ref(pub, truth), "draft": lambda: sdr.ref(pub, truth), "dub": lambda: sdb.ref(pub, truth), "motor": lambda: smo.ref(pub, truth), "aifw": lambda: sai.ref(pub, truth), "edge": lambda: sed.ref(pub, truth), "gauge": lambda: sga.ref(pub, truth), "api": lambda: sap.ref(pub, truth), "agent": lambda: sag.ref(pub, truth), "swap": lambda: ssw.ref(pub, truth), "rack": lambda: srk.ref(pub, truth), "sql": lambda: ssq.ref(pub, truth), "dash": lambda: sda.ref(pub, truth), "ui": lambda: sui.ref(pub, truth), "aiui": lambda: sau.ref(pub, truth)}[sim]()


def test_arena_daily_and_records(env):
    """M16-5：今日挑戰全站同一局、各訓練輪換；登錄後成績入庫，普通局只認第一次提交，挑戰可重做且過關不回退；XP 每天封頂、不進驗證。"""
    from datetime import timedelta

    from pathpilot import arena
    t = arena.today()
    from datetime import date
    sims = lambda d, n: {arena.daily_token(d + timedelta(days=i)).split(".")[0] for i in range(n)}  # noqa: E731
    assert sims(date(2026, 12, 11), 3) == {"bench", "poster", "timeline"}            # 新訓練上線當天不換題
    assert sims(date(2027, 1, 1), 2 * len(st.SIMS)) == set(st.SIMS)                  # 週一讓位給 AI 工具挑戰，兩輪內補齊
    mondays = [arena.daily_token(date(2027, 1, 4) + timedelta(weeks=i)).split(".")[0] for i in range(10)]
    assert sorted(mondays) == sorted(arena.AI_SIMS) and set(arena.AI_SIMS) <= set(st.SIMS)
    assert arena.ai_day(date(2027, 1, 4)) and not arena.ai_day(date(2027, 1, 5)) and not arena.ai_day(date(2026, 12, 28))
    assert arena.records([("a", 80, True), ("a", 90, True), ("a", 10, False), ("a", 70, True)])["a"] == {"n": 4, "streak": 1, "max": 2, "best": 90}
    d1, d2 = (client.post("/api/arena/daily/new").json() for _ in range(2))
    assert d1["token"] == d2["token"] and d1["data"] == d2["data"]
    b0 = client.get("/api/arena").json()
    assert b0["recs"] is None and b0["daily"]["sim"] == d1["sim"] and b0["daily"]["mine"] is None

    def check(tok, good, h):
        r = client.post(f"/api/arena/{tok}/check", json={"answer": _arena_ans(tok, good), "acts": sga.ref_acts(st._practice(tok)[2]) if tok.startswith("gauge") else [{"board": 0}]}, headers=h)
        assert r.status_code == 200 and r.json()["passed"] is good, r.text
        return r.json()
    assert "mine" not in check(d1["token"], True, {})                          # 未登錄不入庫
    assert check(d1["token"], False, env)["mine"]["daily"] is True
    assert client.get("/api/arena", headers=env).json()["daily"]["mine"]["passed"] is False
    assert check(d1["token"], True, env)["mine"]["rec"]["streak"] == 1
    check(d1["token"], False, env)
    b = client.get("/api/arena", headers=env).json()
    assert b["daily"]["mine"]["passed"] is True and b["daily"]["cleared"] == b0["daily"]["cleared"] + 1
    toks = [client.post("/api/arena/poster/new").json()["token"] for _ in range(2)]
    check(toks[0], False, env)
    check(toks[0], True, env)                                                  # 看過講評再交不算
    n0 = client.get("/api/arena", headers=env).json()["recs"]["poster"]
    assert n0["streak"] == 0
    check(toks[1], True, env)
    t3 = client.post("/api/arena/poster/new").json()["token"]
    assert check(t3, True, env)["mine"]["rec"]["streak"] == 2
    e = client.get("/api/me/effort", headers=env).json()
    got = sorted((x["kind"], x["xp"]) for x in e["recent"] if x["kind"].startswith("arena"))
    # 同一訓練同一天只記 1 次；M16-5b 首次通過第 2 關另記 1 次
    assert got == [("arena", 3), ("arena_daily", 10), ("arena_level", 5)]
    assert client.get("/api/me/effort", headers=env).json()["recent"] == e["recent"]


def test_arena_levels(env):
    """M16-5b：過關升最高關、首次通過記一次 5 XP；今日挑戰不算闖關 XP，但算通過第 2 關難度；高手關可逐板測量。"""
    assert client.post("/api/arena/bench/new?level=4").status_code == 422
    items = client.get("/api/arena" + Q).json()["items"]
    assert all([x["n"] for x in i["levels"]] == [1, 2, 3] for i in items)

    def play(lv, good):
        d = client.post(f"/api/arena/poster/new?level={lv}").json()
        assert d["level"] == lv and d["token"].startswith(f"poster.{lv}.")
        r = client.post(f"/api/arena/{d['token']}/check", json={"answer": _arena_ans(d["token"], good)}, headers=env).json()
        assert r["passed"] is good and r["level"] == lv
        return r["mine"]["up"], r["mine"]["rec"]["lv"]
    assert [play(1, False), play(1, True), play(1, True), play(3, True), play(2, True)] == [(False, 0), (True, 1), (False, 1), (True, 3), (False, 3)]
    assert client.get("/api/arena", headers=env).json()["recs"]["poster"]["lv"] == 3
    kinds = [x["kind"] for x in client.get("/api/me/effort", headers=env).json()["recent"]]
    assert kinds.count("arena_level") == 3 and kinds.count("arena") == 1
    d = client.post("/api/arena/bench/new?level=3").json()
    q = {"mode": "V", "power": True, "a": 1, "b": 0}
    assert client.post(f"/api/arena/{d['token']}/act", json={**q, "board": 1}).json()["act"]["board"] == 1
    assert client.post(f"/api/arena/{d['token']}/act", json={**q, "board": 2}).status_code == 400


def test_log_scope():
    assert "协作记录" in ai_logs.policy("firmware") and "协作记录" not in ai_logs.policy("choice")
    with pytest.raises(Exception):
        ai_logs._check_editable(SimpleNamespace(qtype="choice", status="active", finished_at=None))
