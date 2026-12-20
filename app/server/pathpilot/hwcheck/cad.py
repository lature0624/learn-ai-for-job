"""用途：H3 3D 建模規格題——按 seed 生成尺寸、沙箱內量測用戶上傳的 STEP、逐項判分。日期：2026-12-06（M11-6）。

題目：cad_mount_plate「安装底板」——矩形板＋4 個角孔＋1 個中心孔，尺寸按每次作答的 seed 變化（防抄答案）。
判分：只看量測結果（實體數、包圍盒、體積、孔數／直徑／位置／是否通孔），與用什麼軟件、是否用 AI 寫腳本建模無關。
  允許任意擺放朝向：包圍盒按尺寸排序比對，孔位換算到「長邊×短邊」的板面坐標並允許鏡像。
安全：STEP 由 OpenCascade（gmsh）在 bwrap 沙箱內解析——無網絡、看不到 /home 其他目錄與密鑰，限 CPU／內存／超時。
"""
from __future__ import annotations

import json
import math
import os
import random
import resource
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 5 << 20  # 上傳上限 5MB
MEASURE = Path(__file__).resolve().parent / "step_measure.py"
VENV = Path(sys.prefix)
TOL_LEN = 0.05   # 外形與孔位公差 ±0.05 mm
TOL_DIA = 0.02   # 孔徑公差 ±0.02 mm
TOL_VOL = 0.005  # 體積相對公差 0.5%


def _limits():
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_AS, (1536 << 20, 1536 << 20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (8 << 20, 8 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.nice(10)


def _bwrap(workdir: Path) -> list[str]:
    return [
        "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--setenv", "PATH", "/usr/bin", "--setenv", "LANG", "C", "--setenv", "HOME", "/tmp",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--symlink", "usr/bin", "/bin", "--dev", "/dev", "--tmpfs", "/tmp", "--proc", "/proc",
        "--ro-bind", str(VENV), str(VENV), "--ro-bind", str(MEASURE), "/m/step_measure.py",
        "--ro-bind", str(workdir), "/w", "--chdir", "/w",
    ]


def check_step(data: bytes) -> str | None:
    """上傳前檢查：大小與 STEP 文件頭。返回錯誤提示或 None。"""
    if not data:
        return "文件为空"
    if len(data) > MAX_BYTES:
        return "文件过大（上限 5MB）"
    if not data.lstrip()[:64].upper().startswith(b"ISO-10303-21"):
        return "不是 STEP 文件（请导出 .step／.stp，AP203／AP214／AP242 均可）"
    return None


def measure_step(data: bytes, timeout: float = 40.0) -> dict:
    """沙箱內量測 STEP；返回 step_measure 的 JSON，失敗時含 error。"""
    err = check_step(data)
    if err:
        return {"error": err}
    wd = Path(tempfile.mkdtemp(prefix="cadchk-"))
    try:
        os.chmod(wd, 0o755)
        (wd / "in.step").write_bytes(data)
        cmd = _bwrap(wd) + [str(VENV / "bin" / "python"), "-I", "/m/step_measure.py", "/w/in.step"]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, preexec_fn=_limits)
        except subprocess.TimeoutExpired:
            return {"error": "解析超时（模型过于复杂）"}
        lines = [ln for ln in p.stdout.decode("utf-8", "replace").splitlines() if ln.startswith("{")]
        if not lines:
            return {"error": "文件无法解析" if p.returncode >= 0 else "解析超出资源限制"}
        try:
            return json.loads(lines[-1])
        except ValueError:
            return {"error": "文件无法解析"}
    finally:
        shutil.rmtree(wd, ignore_errors=True)


# ───────────────────────── 題目：安裝底板 ─────────────────────────

@dataclass(frozen=True)
class PlateSpec:
    """底板尺寸（mm）：長 L、寬 W、厚 T；角孔直徑 d、孔心距邊 e；中心孔直徑 D。"""
    L: float
    W: float
    T: float
    d: float
    e: float
    D: float

    def holes(self) -> list[tuple[float, float, float]]:
        """期望孔：(板面 x, 板面 y, 直徑)，原點在板角。"""
        e, L, W = self.e, self.L, self.W
        return [(e, e, self.d), (L - e, e, self.d), (e, W - e, self.d), (L - e, W - e, self.d),
                (L / 2, W / 2, self.D)]

    def volume(self) -> float:
        return self.L * self.W * self.T - sum(math.pi * (h[2] / 2) ** 2 * self.T for h in self.holes())


def plate_spec(seed: int | str) -> PlateSpec:
    """按 seed 確定性生成尺寸。"""
    r = random.Random(f"cad_mount_plate:{seed}")
    return PlateSpec(L=r.choice([60, 64, 70, 75, 80]), W=r.choice([36, 40, 45, 50]), T=r.choice([3, 4, 5, 6]),
                     d=r.choice([3.2, 3.4, 4.5]), e=r.choice([5, 6, 7]), D=r.choice([8, 10, 12]))


def plate_statement(s: PlateSpec) -> str:
    """題面（Markdown）。"""
    f = lambda x: f"{x:g}"  # noqa: E731
    return f"""\
**场景**：给一块传感器模组做安装底板，交给加工厂前需要 3D 模型。请用任意 CAD 软件（SolidWorks、Fusion、FreeCAD、Onshape、CadQuery…）建模并导出 **STEP** 文件上传。

1. 矩形板：长 **{f(s.L)}**、宽 **{f(s.W)}**、厚 **{f(s.T)}**（mm），直角不倒角。
2. 四个角各一个**通孔**，直径 **{f(s.d)}**，孔心距相邻两边各 **{f(s.e)}**。
3. 板中心一个**通孔**，直径 **{f(s.D)}**。
4. 只交这一个零件（一个实体），单位 mm，摆放方向不限。

判分：平台读取 STEP 自动量测——外形 ±{f(TOL_LEN)}、孔位 ±{f(TOL_LEN)}、孔径 ±{f(TOL_DIA)}、体积 ±{TOL_VOL * 100:g}%，孔必须贯通。可以使用 AI 工具（例如让 AI 写建模脚本），但文件要你自己生成并检查。"""


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol + 1e-9


def grade_plate(m: dict, s: PlateSpec) -> list[dict]:
    """按量測結果逐項判分，返回 [{key, ok, msg}]。"""
    if "error" in m:
        return [{"key": "parse", "ok": False, "msg": m["error"]}]
    out = []
    add = lambda k, ok, msg: out.append({"key": k, "ok": bool(ok), "msg": "" if ok else msg})  # noqa: E731
    add("solids", m["solids"] == 1, f"应只有 1 个实体，实际 {m['solids']} 个")
    bb = m["bbox"]
    ext = [bb[i + 3] - bb[i] for i in range(3)]
    order = sorted(range(3), key=lambda i: -ext[i])  # 長、寬、厚對應的坐標軸（題目尺寸保證 L > W > T）
    want = [s.L, s.W, s.T]
    got = [ext[i] for i in order]
    add("size", all(_close(g, w, TOL_LEN) for g, w in zip(got, want)),
        "外形尺寸不符：应为 {}，实际 {}".format("×".join(f"{x:g}" for x in want), "×".join(f"{x:.2f}" for x in got)))
    vol = s.volume()
    add("volume", abs(m["volume"] - vol) <= vol * TOL_VOL,
        f"体积不符：应约 {vol:.0f} mm³，实际 {m['volume']:.0f} mm³（检查孔数、孔径和是否多出/缺少材料）")
    ax_l, ax_w, ax_t = order
    holes = []
    for h in m["holes"]:
        if abs(abs(h["axis"][ax_t]) - 1) > 1e-3:
            continue  # 不垂直板面的孔不算
        holes.append((h["c"][ax_l] - bb[ax_l], h["c"][ax_w] - bb[ax_w], h["d"], h["depth"]))
    want_h = s.holes()
    add("hole_count", len(holes) == len(want_h), f"垂直板面的圆孔应有 {len(want_h)} 个，实际 {len(holes)} 个")
    # 允許鏡像：四種翻轉中取匹配最多的一種
    best = None
    for fx in (False, True):
        for fy in (False, True):
            mapped = [((s.L - x) if fx else x, (s.W - y) if fy else y, d, dep) for x, y, d, dep in holes]
            res = []
            for wx, wy, wd in want_h:
                hit = min(mapped, key=lambda h: (h[0] - wx) ** 2 + (h[1] - wy) ** 2, default=None)
                res.append((wx, wy, wd, hit))
            score = sum(1 for wx, wy, wd, h in res if h and _close(h[0], wx, TOL_LEN) and _close(h[1], wy, TOL_LEN))
            if best is None or score > best[0]:
                best = (score, res)
    pos_bad, dia_bad, thru_bad = [], [], []
    for wx, wy, wd, h in best[1]:
        tag = f"({wx:g}, {wy:g})"
        if not h or not (_close(h[0], wx, TOL_LEN) and _close(h[1], wy, TOL_LEN)):
            pos_bad.append(tag)
            continue
        if not _close(h[2], wd, TOL_DIA):
            dia_bad.append(f"{tag} 应 Ø{wd:g} 实际 Ø{h[2]:.2f}")
        if h[3] < s.T - TOL_LEN:
            thru_bad.append(tag)
    add("hole_pos", not pos_bad, "以下位置找不到孔（坐标从板角量起）：" + "、".join(pos_bad))
    add("hole_dia", not dia_bad, "孔径不符：" + "；".join(dia_bad))
    add("hole_thru", not thru_bad, "以下孔没有贯通：" + "、".join(thru_bad))
    return out


@dataclass(frozen=True)
class CadTask:
    key: str
    title: str


TASKS: dict[str, CadTask] = {"cad_mount_plate": CadTask("cad_mount_plate", "安装底板：按尺寸建模并导出 STEP")}


def statement(task_key: str, seed: int | str) -> str:
    """按題目與 seed 生成本次作答的題面。"""
    TASKS[task_key]
    return plate_statement(plate_spec(seed))


def grade(task_key: str, data: bytes, seed: int | str) -> dict:
    """量測並判分。返回 {passed, error, checks:[{key, ok, msg}], measured}；全部項通過才算通過。"""
    TASKS[task_key]
    m = measure_step(data)
    checks = grade_plate(m, plate_spec(seed))
    measured = {k: m[k] for k in ("solids", "volume", "bbox") if k in m}
    if "holes" in m:
        measured["holes"] = len(m["holes"])
    return {"passed": all(c["ok"] for c in checks), "error": m.get("error", ""), "checks": checks, "measured": measured}
