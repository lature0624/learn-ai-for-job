"""用途：H3 PCB 規格題——按 seed 生成規格、下發初始工程、沙箱內跑 KiCad 9 DRC 並逐項判分。日期：2026-12-06（M11-6）。

題目：pcb_led_power「电源指示灯小板」——給定 4 個帶網絡的封裝（J1 電源座、C1 去耦、R1 限流、D1 指示燈），
  用戶畫板框、放 4 個安裝孔、擺件布線，交 .kicad_pcb。板尺寸、孔邊距、電源線寬按 seed 變化（防抄答案）。
判分：DRC 規則由平台的 .kicad_pro／.kicad_dru 決定（覆蓋用戶工程裡的設置，改規則或加排除項無效）：
  DRC 錯誤 0、未連接 0；板框為 W×H 矩形；4 個安裝孔位置／孔徑；封裝位號與焊盤網絡不變且在板內；+5V／GND 走線寬 ≥ P。
安全：.kicad_pcb 由 KiCad（pcbnew／kicad-cli）在 bwrap 沙箱內解析——無網絡、看不到 /home，限 CPU／內存／超時。
"""
from __future__ import annotations

import io
import json
import os
import random
import resource
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
MEASURE = HERE / "pcb_measure.py"
STARTER = HERE / "pcb_starter.py"
SYS_PY = "/usr/bin/python3"
MAX_BYTES = 5 << 20       # 上傳上限 5MB
TOL_LEN = 0.05            # 板框公差 ±0.05 mm
TOL_POS = 0.1             # 孔位公差 ±0.1 mm
TOL_DIA = 0.05            # 孔徑公差 ±0.05 mm
CLEARANCE = 0.2           # 最小間距（固定）
MIN_TRACK = 0.2           # 最小線寬（固定）
EDGE_CLEAR = 0.5          # 銅到板邊（固定）
POWER_NETS = ("+5V", "GND")

# 必須保留的封裝：位號、值、是否插件、焊盤 [編號, 相對 x (mm), 網絡]
PARTS = [
    {"ref": "J1", "value": "PWR_5V", "tht": True, "pads": [["1", 0, "+5V"], ["2", 2.54, "GND"]]},
    {"ref": "C1", "value": "10uF", "tht": False, "pads": [["1", 0, "+5V"], ["2", 2.0, "GND"]]},
    {"ref": "R1", "value": "1k", "tht": False, "pads": [["1", 0, "+5V"], ["2", 2.0, "LED_A"]]},
    {"ref": "D1", "value": "LED", "tht": False, "pads": [["1", 0, "LED_A"], ["2", 2.0, "GND"]]},
]


def kicad_available() -> bool:
    """本機是否裝有 KiCad 9（kicad-cli＋pcbnew）。"""
    return shutil.which("kicad-cli") is not None and Path("/usr/lib/python3/dist-packages/pcbnew.py").exists()


@dataclass(frozen=True)
class PcbSpec:
    """板寬 W、板高 H、安裝孔心距邊 e、孔徑 hd、電源線寬下限 P（mm）。"""
    W: float
    H: float
    e: float
    hd: float
    P: float

    def holes(self) -> list[tuple[float, float]]:
        """期望安裝孔位置（原點在板框左上角）。"""
        e, W, H = self.e, self.W, self.H
        return [(e, e), (W - e, e), (e, H - e), (W - e, H - e)]


def pcb_spec(seed: int | str) -> PcbSpec:
    """按 seed 確定性生成規格。"""
    r = random.Random(f"pcb_led_power:{seed}")
    return PcbSpec(W=r.choice([40, 45, 50, 55]), H=r.choice([25, 30, 35]), e=r.choice([3.5, 4, 5]),
                   hd=r.choice([2.7, 3.2]), P=r.choice([0.4, 0.5, 0.6]))


def project_files(s: PcbSpec, stem: str = "board") -> dict[str, str]:
    """平台規則：.kicad_pro（固定間距／線寬／板邊）＋.kicad_dru（電源線寬）。判分時覆蓋用戶的同名文件。"""
    pro = {"board": {"design_settings": {"rules": {
        "min_clearance": CLEARANCE, "min_track_width": MIN_TRACK, "min_copper_edge_clearance": EDGE_CLEAR,
        "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25, "min_through_hole_diameter": 0.3,
        "min_via_annular_width": 0.1, "min_via_diameter": 0.5}, "drc_exclusions": []}},
        "meta": {"filename": f"{stem}.kicad_pro", "version": 3}}
    dru = ("(version 1)\n"
           "(rule \"power_width\"\n"
           f"  (condition \"A.NetName == '+5V' || A.NetName == 'GND'\")\n"
           f"  (constraint track_width (min {s.P:g}mm)))\n")
    return {f"{stem}.kicad_pro": json.dumps(pro, ensure_ascii=False, indent=2), f"{stem}.kicad_dru": dru}


def make_starter_board(out: Path) -> None:
    """用系統 Python（pcbnew）生成初始板 board.kicad_pcb（與 seed 無關，可緩存）。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    wd = Path(tempfile.mkdtemp(prefix="pcbstart-", dir=out.parent))  # pcbnew 會順帶寫 .kicad_pro／.kicad_prl，放臨時目錄
    try:
        subprocess.run([SYS_PY, "-I", str(STARTER), str(wd / "board.kicad_pcb"), json.dumps(PARTS)],
                       check=True, capture_output=True, timeout=60, cwd=wd)
        os.replace(wd / "board.kicad_pcb", out)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def starter_zip(seed: int | str, board: Path | None = None) -> bytes:
    """初始工程 zip：board.kicad_pcb（4 個帶網絡封裝）＋平台規則文件＋說明。board 給緩存的初始板時不再調 pcbnew。"""
    s = pcb_spec(seed)
    wd = None
    try:
        if board is None:
            wd = Path(tempfile.mkdtemp(prefix="pcbstart-"))
            board = wd / "board.kicad_pcb"
            make_starter_board(board)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(board, "board/board.kicad_pcb")
            for name, text in project_files(s).items():
                z.writestr(f"board/{name}", text)
            z.writestr("board/README.txt", statement(TASK_KEY, seed) + "\n")
        return buf.getvalue()
    finally:
        if wd:
            shutil.rmtree(wd, ignore_errors=True)


def check_pcb(data: bytes) -> str | None:
    """上傳前檢查：大小與 .kicad_pcb 文件頭。返回錯誤提示或 None。"""
    if not data:
        return "文件为空"
    if len(data) > MAX_BYTES:
        return "文件过大（上限 5MB）"
    if not data.lstrip()[:32].startswith(b"(kicad_pcb"):
        return "不是 KiCad PCB 文件（请上传 .kicad_pcb，KiCad 6–9 保存）"
    return None


def _limits():
    resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))  # wx／OCC 映射多，虛擬內存給 3GB，實際 RSS 約 200MB
    resource.setrlimit(resource.RLIMIT_FSIZE, (16 << 20, 16 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.nice(10)


def _bwrap(workdir: Path) -> list[str]:
    return [
        "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--setenv", "PATH", "/usr/bin", "--setenv", "LANG", "C.UTF-8", "--setenv", "HOME", "/tmp",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--symlink", "usr/bin", "/bin", "--ro-bind-try", "/etc/fonts", "/etc/fonts",
        "--dev", "/dev", "--tmpfs", "/tmp", "--proc", "/proc",
        "--ro-bind", str(MEASURE), "/m/pcb_measure.py", "--ro-bind", str(workdir), "/w", "--chdir", "/tmp",
    ]


def measure_pcb(data: bytes, s: PcbSpec, timeout: float = 90.0) -> dict:
    """沙箱內 DRC＋量測；返回 pcb_measure 的 JSON，失敗時含 error。"""
    err = check_pcb(data)
    if err:
        return {"error": err}
    if not kicad_available():
        return {"error": "判分环境未就绪（KiCad 未安装）"}
    wd = Path(tempfile.mkdtemp(prefix="pcbchk-"))
    try:
        os.chmod(wd, 0o755)
        (wd / "board.kicad_pcb").write_bytes(data)
        for name, text in project_files(s).items():
            (wd / name).write_text(text, encoding="utf-8")
        for p in wd.iterdir():
            os.chmod(p, 0o644)
        # 沙箱內 /w 只讀；量測腳本把工程複製到 /tmp 再跑（kicad-cli 會寫 .kicad_prl 等）
        script = "cp /w/* /tmp/ && exec python3 -I /m/pcb_measure.py /tmp/board.kicad_pcb"
        cmd = _bwrap(wd) + ["/bin/sh", "-c", script]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, preexec_fn=_limits)
        except subprocess.TimeoutExpired:
            return {"error": "检查超时（板子过于复杂）"}
        lines = [ln for ln in p.stdout.decode("utf-8", "replace").splitlines() if ln.startswith("{")]
        if not lines:
            return {"error": "文件无法解析" if p.returncode >= 0 else "检查超出资源限制"}
        try:
            res = json.loads(lines[-1])
        except ValueError:
            return {"error": "文件无法解析"}
        if res.get("error") == "parse_failed":
            res["error"] = "文件无法解析（请用 KiCad 9 或更早版本保存）"
        elif str(res.get("error", "")).startswith("drc_failed"):
            res["error"] = "DRC 运行失败，请确认文件能在 KiCad 9 中正常打开"
        return res
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def statement(task_key: str, seed: int | str) -> str:
    """按題目與 seed 生成本次作答的題面（Markdown）。"""
    assert task_key == TASK_KEY
    s = pcb_spec(seed)
    f = lambda x: f"{x:g}"  # noqa: E731
    return f"""\
**场景**：一块 5V 电源指示灯小板（J1 电源座 → C1 去耦电容、R1 限流电阻 → D1 指示灯）。下载初始工程（KiCad 9），里面已有带网络的 4 个封装，请完成布局布线后上传 **board.kicad_pcb**。

1. 在 Edge.Cuts 层画**直角矩形**板框：宽 **{f(s.W)}**、高 **{f(s.H)}**（mm）。
2. 四个角各放一个安装孔，孔径 **{f(s.hd)}**，孔心距相邻两边各 **{f(s.e)}**（镀铜或不镀铜均可）。
3. J1、C1、R1、D1 全部放在板内；位号和焊盘网络不能改（可以换成你自己库里的封装，焊盘编号要对应）。
4. 布通全部网络；**+5V 和 GND 走线宽度 ≥ {f(s.P)}**，其他走线 ≥ {f(MIN_TRACK)}；最小间距 {f(CLEARANCE)}，铜到板边 ≥ {f(EDGE_CLEAR)}。GND 可以用铺铜，保存前请重新铺铜。
5. 初始工程里的 .kicad_pro／.kicad_dru 就是判分用的规则；平台用同一套规则跑 DRC，你改了规则或加了排除项也不算数。

判分：平台用 KiCad 9 自动检查——DRC 错误 0 条、未连接 0 处，板框 ±{f(TOL_LEN)}，孔位 ±{f(TOL_POS)}，孔径 ±{f(TOL_DIA)}。可以使用 AI 工具（例如让 AI 写布线脚本），但文件要你自己生成并检查。"""


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol + 1e-9


def grade_pcb(m: dict, s: PcbSpec) -> list[dict]:
    """按量測結果逐項判分，返回 [{key, ok, msg}]。"""
    if "error" in m:
        return [{"key": "parse", "ok": False, "msg": m["error"]}]
    out = []
    add = lambda k, ok, msg: out.append({"key": k, "ok": bool(ok), "msg": "" if ok else msg})  # noqa: E731
    o = m["outline"]
    bw, bh = o["x1"] - o["x0"], o["y1"] - o["y0"]
    swapped = not (_close(bw, s.W, TOL_LEN) and _close(bh, s.H, TOL_LEN)) and _close(bw, s.H, TOL_LEN) \
        and _close(bh, s.W, TOL_LEN)
    W, H = (s.H, s.W) if swapped else (s.W, s.H)  # 允許整板旋轉 90°
    size_ok = o["edges"] > 0 and o["polys"] == 1 and _close(bw, W, TOL_LEN) and _close(bh, H, TOL_LEN)
    add("outline", size_ok, f"板框应为 1 个 {s.W:g}×{s.H:g} 的闭合矩形，实际 "
        + (f"{bw:.2f}×{bh:.2f}，闭合轮廓 {o['polys']} 个" if o["edges"] else "没有 Edge.Cuts 板框"))
    area = o.get("area") or 0
    add("rect", size_ok and area >= s.W * s.H * 0.995, "板框不是直角矩形（有倒角、缺口或开槽）")
    refs = {p["ref"] for p in PARTS}
    want = [(x, y) if not swapped else (y, x) for x, y in s.holes()]
    cand = [h for h in m["holes"] if h["ref"] not in refs]
    miss, bad_d = [], []
    for wx, wy in want:
        hit = min(cand, key=lambda h: (h["x"] - o["x0"] - wx) ** 2 + (h["y"] - o["y0"] - wy) ** 2, default=None)
        if not hit or not (_close(hit["x"] - o["x0"], wx, TOL_POS) and _close(hit["y"] - o["y0"], wy, TOL_POS)):
            miss.append(f"({wx:g}, {wy:g})")
        elif not (_close(hit["d"], s.hd, TOL_DIA) and _close(hit["d2"], s.hd, TOL_DIA)):
            bad_d.append(f"({wx:g}, {wy:g}) 应 Ø{s.hd:g} 实际 Ø{hit['d']:.2f}")
    add("hole_pos", size_ok and not miss, "以下位置找不到安装孔（坐标从板框左上角量起）：" + "、".join(miss)
        if size_ok else "板框不对，无法定位安装孔")
    add("hole_dia", size_ok and not miss and not bad_d, "安装孔孔径不符：" + "；".join(bad_d) if bad_d
        else "安装孔未全部找到")
    fps = {}
    for f in m["footprints"]:
        fps.setdefault(f["ref"], []).append(f)
    net_bad, outside = [], []
    for part in PARTS:
        got = fps.get(part["ref"], [])
        if len(got) != 1:
            net_bad.append(f"{part['ref']} {'缺失' if not got else '重复'}")
            continue
        pads = {p["num"]: p for p in got[0]["pads"]}
        for num, _, net in part["pads"]:
            p = pads.get(num)
            if not p or p["net"] != net:
                net_bad.append(f"{part['ref']}.{num} 应接 {net}")
            elif not (o["x0"] < p["x"] < o["x1"] and o["y0"] < p["y"] < o["y1"]):
                outside.append(f"{part['ref']}.{num}")
    add("parts", not net_bad, "封装或焊盘网络不对：" + "、".join(net_bad))
    add("inside", not net_bad and not outside and o["edges"] > 0, "以下焊盘不在板框内：" + "、".join(outside)
        if outside else "封装不完整或没有板框")
    thin = [t for t in m["tracks"] if t["net"] in POWER_NETS and t["w"] < s.P - 1e-4]
    add("power_width", not thin, f"有 {len(thin)} 段 +5V／GND 走线窄于 {s.P:g}（最窄 "
        f"{min((t['w'] for t in thin), default=0):g}）")
    d = m["drc"]
    types = sorted({e["type"] for e in d["errors"]})
    add("drc", d["error_count"] == 0, f"DRC 错误 {d['error_count']} 条：" + "、".join(types[:6]))
    add("routed", d["unconnected"] == 0, f"还有 {d['unconnected']} 处未连接")
    return out


@dataclass(frozen=True)
class PcbTask:
    key: str
    title: str


TASK_KEY = "pcb_led_power"
TASKS: dict[str, PcbTask] = {TASK_KEY: PcbTask(TASK_KEY, "电源指示灯小板：按规格布局布线并通过 DRC")}


def grade(task_key: str, data: bytes, seed: int | str) -> dict:
    """DRC＋量測並判分。返回 {passed, error, checks:[{key, ok, msg}], measured}；全部項通過才算通過。"""
    TASKS[task_key]
    s = pcb_spec(seed)
    m = measure_pcb(data, s)
    checks = grade_pcb(m, s)
    measured = {}
    if "outline" in m:
        measured = {"outline": m["outline"], "holes": len(m["holes"]), "tracks": len(m["tracks"]),
                    "zones": m["zones"], "drc": {k: m["drc"][k] for k in ("error_count", "unconnected", "warnings")}}
    return {"passed": all(c["ok"] for c in checks), "error": m.get("error", ""), "checks": checks, "measured": measured}
