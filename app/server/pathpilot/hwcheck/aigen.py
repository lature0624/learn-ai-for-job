"""用途：M11-6 純 AI 基線用——在 bwrap 沙箱內執行模型寫的建模／布線腳本，產出 STEP 或 .kicad_pcb。日期：2026-12-06。

題面寫明「可以让 AI 写建模脚本」，所以純 AI 基線不能只讓模型直接手寫文件文本（那會低估 AI），
而是讓模型二選一：直接給文件全文，或給一段 Python 腳本由平台在沙箱內執行：
  - cad：項目 venv 的 Python（含 gmsh／OpenCascade），腳本把結果寫到 /w/out.step；
  - pcb：系統 Python（含 KiCad 9 pcbnew），初始板在 /w/board.kicad_pcb，腳本把結果寫到 /w/out.kicad_pcb。
安全：模型代碼視同不可信——無網絡、看不到 /home 與密鑰、只讀系統目錄，限 CPU／內存／文件大小／超時；只回收輸出文件。
"""
from __future__ import annotations

import os
import resource
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VENV = Path(sys.prefix)
SYS_PY = "/usr/bin/python3"
MAX_OUT = 5 << 20
OUT_NAME = {"cad": "out.step", "pcb": "out.kicad_pcb"}


def _limits():
    resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))  # pcbnew／OCC 虛擬內存映射多，實際 RSS 約 200MB
    resource.setrlimit(resource.RLIMIT_FSIZE, (8 << 20, 8 << 20))
    # 2026-12-07：不設 RLIMIT_NPROC——它按 uid 計全機線程數（ubuntu 用戶常駐 >256 線程），會讓 bwrap 建命名空間 EAGAIN；
    # 進程數由 PID 命名空間＋--die-with-parent＋超時約束（同 fwsim/sandbox.py）
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.nice(10)


def _bwrap(workdir: Path) -> list[str]:
    """沙箱：只讀 /usr 與 venv，可寫的只有 /w（臨時工作目錄）和 /tmp（tmpfs）。"""
    return [
        "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--setenv", "PATH", "/usr/bin", "--setenv", "LANG", "C.UTF-8", "--setenv", "HOME", "/tmp",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--symlink", "usr/bin", "/bin", "--ro-bind-try", "/etc/fonts", "/etc/fonts",
        "--dev", "/dev", "--tmpfs", "/tmp", "--proc", "/proc",
        "--ro-bind", str(VENV), str(VENV), "--bind", str(workdir), "/w", "--chdir", "/w",
    ]


def run_script(family: str, script: str, starter: Path | None = None, timeout: float = 90.0) -> tuple[bytes, str]:
    """沙箱內執行模型腳本；返回 (輸出文件內容, 錯誤摘要)。成功時錯誤摘要為空。"""
    if family not in OUT_NAME:
        raise ValueError(family)
    wd = Path(tempfile.mkdtemp(prefix="aigen-"))
    try:
        os.chmod(wd, 0o777)
        (wd / "gen.py").write_text(script, encoding="utf-8")
        if family == "pcb" and starter is not None:
            shutil.copyfile(starter, wd / "board.kicad_pcb")
        py = str(VENV / "bin" / "python") if family == "cad" else SYS_PY
        try:
            p = subprocess.run(_bwrap(wd) + [py, "-I", "/w/gen.py"], capture_output=True, timeout=timeout,
                               preexec_fn=_limits)
        except subprocess.TimeoutExpired:
            return b"", "脚本运行超时"
        out = wd / OUT_NAME[family]
        if p.returncode != 0 or not out.is_file():
            tail = p.stderr.decode("utf-8", "replace")[-800:].strip()
            return b"", f"脚本退出码 {p.returncode}，没有生成 /w/{OUT_NAME[family]}" + (f"：\n{tail}" if tail else "")
        if out.stat().st_size > MAX_OUT:
            return b"", "输出文件超过 5MB"
        return out.read_bytes(), ""
    finally:
        shutil.rmtree(wd, ignore_errors=True)
