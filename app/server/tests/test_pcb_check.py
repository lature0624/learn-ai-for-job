"""用途：M11-6 PCB 規格題判分測試（初始工程 → pcbnew 腳本擺件布線 → 沙箱 DRC＋量測 → 判分）。日期：2026-12-06。"""
import io
import subprocess
import textwrap
import zipfile

import pytest

from pathpilot.hwcheck import pcb

pytestmark = pytest.mark.skipif(not pcb.kicad_available(), reason="本機未裝 KiCad 9")

SEED = 777
# 在初始板上擺件、畫板框、放安裝孔、布線；mode 製造各種錯誤
GEN = textwrap.dedent("""
    import sys, pcbnew
    src, dst, W, H, e, hd, P, mode = sys.argv[1], sys.argv[2], *map(float, sys.argv[3:8]), sys.argv[8]
    b = pcbnew.LoadBoard(src); mm = pcbnew.FromMM; V = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))
    fp = {f.GetReference(): f for f in b.GetFootprints()}
    place = {"J1": (8, 15), "R1": (8, 8), "D1": (14, 8), "C1": (8, 20)}
    if mode == "outside": place["D1"] = (W + 10, 8)
    for r, (x, y) in place.items(): fp[r].SetPosition(V(x, y))
    if mode == "netchange":
        [p for p in fp["D1"].Pads() if p.GetNumber() == "2"][0].SetNet(b.FindNet("+5V"))
    ww, hh = (W - 2, H) if mode == "size" else (W, H)
    for x1, y1, x2, y2 in [(0, 0, ww, 0), (ww, 0, ww, hh), (ww, hh, 0, hh), (0, hh, 0, 0)]:
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetLayer(pcbnew.Edge_Cuts)
        s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2)); s.SetWidth(mm(0.1)); b.Add(s)
    holes = [(e, e), (W - e, e), (e, H - e), (W - e, H - e)]
    if mode == "nohole": holes = holes[:3]
    for i, (x, y) in enumerate(holes):
        f = pcbnew.FOOTPRINT(b); f.SetReference(f"H{i+1}"); b.Add(f)
        p = pcbnew.PAD(f); p.SetAttribute(pcbnew.PAD_ATTRIB_NPTH); p.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        d = hd + (0.4 if mode == "holedia" and i == 0 else 0)
        p.SetSize(V(d, d)); p.SetDrillSize(V(d, d)); p.SetLayerSet(p.UnplatedHoleMask()); f.Add(p)
        f.SetPosition(V(x, y))
    def tr(net, w, pts):
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(b); t.SetStart(V(x1, y1)); t.SetEnd(V(x2, y2)); t.SetWidth(mm(w))
            t.SetLayer(pcbnew.F_Cu); t.SetNet(b.FindNet(net)); b.Add(t)
    pw = 0.3 if mode == "thin" else P
    tr("+5V", pw, [(8, 15), (8, 8)]); tr("+5V", P, [(8, 15), (8, 20)])
    if mode != "unrouted": tr("LED_A", 0.25, [(10, 8), (14, 8)])
    tr("GND", P, [(16, 8), (16, 15), (10.54, 15)]); tr("GND", P, [(10, 20), (10.54, 15)])
    if mode == "short": tr("LED_A", 0.25, [(12, 8), (12, 15)])
    b.Save(dst)
""")


@pytest.fixture(scope="module")
def make(tmp_path_factory):
    d = tmp_path_factory.mktemp("pcb")
    gen = d / "gen.py"
    gen.write_text(GEN)
    z = zipfile.ZipFile(io.BytesIO(pcb.starter_zip(SEED)))
    start = d / "start.kicad_pcb"
    start.write_bytes(z.read("board/board.kicad_pcb"))
    s = pcb.pcb_spec(SEED)

    def _make(mode="ok"):
        out = d / f"{mode}.kicad_pcb"
        subprocess.run(["/usr/bin/python3", "-I", str(gen), str(start), str(out), str(s.W), str(s.H), str(s.e),
                        str(s.hd), str(s.P), mode], check=True, capture_output=True)
        return out.read_bytes()
    return _make


def _failed(res):
    return {c["key"] for c in res["checks"] if not c["ok"]}


def test_spec_deterministic_and_varies():
    assert pcb.pcb_spec(1) == pcb.pcb_spec(1)
    assert len({pcb.pcb_spec(i) for i in range(30)}) > 5


def test_starter_zip_contents():
    z = zipfile.ZipFile(io.BytesIO(pcb.starter_zip(SEED)))
    names = set(z.namelist())
    assert {"board/board.kicad_pcb", "board/board.kicad_pro", "board/board.kicad_dru", "board/README.txt"} <= names
    assert f"{pcb.pcb_spec(SEED).P:g}mm" in z.read("board/board.kicad_dru").decode()


def test_starter_unrouted_fails():
    z = zipfile.ZipFile(io.BytesIO(pcb.starter_zip(SEED)))
    res = pcb.grade(pcb.TASK_KEY, z.read("board/board.kicad_pcb"), SEED)
    assert not res["passed"]
    assert {"outline", "routed"} <= _failed(res)


def test_good_board_passes(make):
    res = pcb.grade(pcb.TASK_KEY, make("ok"), SEED)
    assert res["passed"], res["checks"]
    assert res["measured"]["drc"]["error_count"] == 0


@pytest.mark.parametrize("mode,key", [
    ("size", "outline"), ("nohole", "hole_pos"), ("holedia", "hole_dia"), ("outside", "inside"),
    ("netchange", "parts"), ("thin", "power_width"), ("unrouted", "routed"), ("short", "drc"),
])
def test_faults_detected(make, mode, key):
    res = pcb.grade(pcb.TASK_KEY, make(mode), SEED)
    assert not res["passed"]
    assert key in _failed(res), res["checks"]


def test_thin_also_caught_by_platform_drc(make):
    """電源線寬由平台 .kicad_dru 強制，DRC 也應報錯。"""
    res = pcb.grade(pcb.TASK_KEY, make("thin"), SEED)
    assert "drc" in _failed(res)


def test_reject_bad_upload():
    assert pcb.check_pcb(b"") == "文件为空"
    assert "不是" in pcb.check_pcb(b"ISO-10303-21;")
    assert "过大" in pcb.check_pcb(b"(kicad_pcb" + b" " * (6 << 20))
    res = pcb.grade(pcb.TASK_KEY, b"(kicad_pcb (version 2024) garbage(((", SEED)
    assert not res["passed"] and res["error"]


def test_statement_has_spec():
    s = pcb.pcb_spec(SEED)
    t = pcb.statement(pcb.TASK_KEY, SEED)
    assert f"{s.W:g}" in t and f"{s.P:g}" in t and "AI" in t
