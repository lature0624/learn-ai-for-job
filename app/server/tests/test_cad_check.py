"""用途：M11-6 H3 3D 建模規格題判分測試（gmsh 生成 STEP 樣本 → 沙箱量測 → 判分）。日期：2026-12-06。"""
import subprocess
import sys
import textwrap

import pytest

from pathpilot.hwcheck import cad

SEED = 12345
GEN = textwrap.dedent("""
    import sys, gmsh
    L, W, T, d, e, D = map(float, sys.argv[2:8]); mode = sys.argv[8]
    gmsh.initialize(["-noenv"], readConfigFiles=False); gmsh.option.setNumber("General.Terminal", 0)
    o = gmsh.model.occ
    plate = o.addBox(0, 0, 0, L, W, T)
    holes = [(e, e, d), (L-e, e, d), (e, W-e, d), (L-e, W-e, d), (L/2, W/2, D)]
    if mode == "missing": holes = holes[:4]
    if mode == "bigdia": holes[4] = (L/2, W/2, D + 0.5)
    if mode == "moved": holes[0] = (e + 1, e, d)
    tools = []
    for x, y, dd in holes:
        if mode == "blind" and dd == D:
            tools.append(o.addCylinder(x, y, T/2, 0, 0, T, dd/2))
        else:
            tools.append(o.addCylinder(x, y, -1, 0, 0, T+2, dd/2))
    r, _ = o.cut([(3, plate)], [(3, t) for t in tools])
    if mode == "rotated":
        o.rotate(r, 0, 0, 0, 1, 0, 0, 1.5707963267948966); o.rotate(r, 0, 0, 0, 0, 0, 1, 1.5707963267948966)
    if mode == "two":
        o.addBox(L + 5, 0, 0, 5, 5, 5)
    o.synchronize(); gmsh.write(sys.argv[1]); gmsh.finalize()
""")


@pytest.fixture(scope="module")
def make(tmp_path_factory):
    d = tmp_path_factory.mktemp("cad")
    gen = d / "gen.py"
    gen.write_text(GEN)
    s = cad.plate_spec(SEED)

    def _make(mode="ok"):
        out = d / f"{mode}.step"
        subprocess.run([sys.executable, str(gen), str(out), *map(str, (s.L, s.W, s.T, s.d, s.e, s.D)), mode],
                       check=True, capture_output=True)
        return out.read_bytes()
    return _make


def _bad(res):
    return {c["key"] for c in res["checks"] if not c["ok"]}


def test_spec_deterministic_and_statement():
    assert cad.plate_spec(1) == cad.plate_spec(1)
    assert len({cad.plate_spec(i) for i in range(30)}) > 10
    s = cad.plate_spec(SEED)
    st = cad.statement("cad_mount_plate", SEED)
    assert f"{s.L:g}" in st and "STEP" in st and "可以使用 AI" in st


def test_correct_model_passes(make):
    res = cad.grade("cad_mount_plate", make("ok"), SEED)
    assert res["passed"], res
    assert res["measured"]["solids"] == 1 and res["measured"]["holes"] == 5


def test_rotated_model_passes(make):
    res = cad.grade("cad_mount_plate", make("rotated"), SEED)
    assert res["passed"], res


def test_other_seed_fails(make):
    other = next(i for i in range(100) if cad.plate_spec(i).L != cad.plate_spec(SEED).L)
    assert not cad.grade("cad_mount_plate", make("ok"), other)["passed"]


@pytest.mark.parametrize("mode,keys", [
    ("missing", {"hole_count", "hole_pos", "volume"}),
    ("bigdia", {"hole_dia"}),
    ("moved", {"hole_pos"}),
    ("blind", {"hole_thru", "volume"}),
    ("two", {"solids", "size"}),
])
def test_wrong_models_fail(make, mode, keys):
    res = cad.grade("cad_mount_plate", make(mode), SEED)
    assert not res["passed"]
    assert keys <= _bad(res), res


def test_reject_non_step_and_garbage():
    assert "不是 STEP" in cad.check_step(b"solid x\nendsolid")
    assert cad.check_step(b"") == "文件为空"
    assert "过大" in cad.check_step(b"ISO-10303-21;" + b" " * cad.MAX_BYTES)
    res = cad.grade("cad_mount_plate", b"ISO-10303-21;\nHEADER;\ngarbage", SEED)
    assert not res["passed"] and res["error"]


def test_sandbox_hides_home(make, tmp_path, monkeypatch):
    """沙箱內看不到 /home 下的其他文件（只掛 venv 與量測腳本）。"""
    probe = tmp_path / "probe.py"
    probe.write_text("import os,json; print(json.dumps({'error': str(os.path.exists('./.secrets'))}))")
    monkeypatch.setattr(cad, "MEASURE", probe)
    m = cad.measure_step(make("ok"))
    assert m["error"] == "False"
