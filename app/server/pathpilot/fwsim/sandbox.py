"""用途：固件題沙箱——源碼靜態檢查、bwrap 內編譯、bwrap 內按隱藏輸入運行。日期：2026-12-06（M11-5）。

安全：bwrap 斷開全部命名空間（無網絡）、只讀掛 /usr、看不到 /home 與密鑰；setrlimit 限 CPU／內存／文件大小／進程數；
      源碼只許包含白名單頭文件，禁 main／extern／asm 等（縱深防禦，主要靠沙箱）。
"""
from __future__ import annotations

import os
import re
import resource
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

HAL_DIR = Path(__file__).resolve().parent / "hal"
MAX_SRC = 20_000  # 源碼上限（字節）
ALLOWED_INCLUDES = {"Arduino.h", "math.h", "string.h", "stdint.h", "stdlib.h", "stdbool.h"}
BANNED = [
    (r"\bmain\b", "不能定义 main，请只写 setup() 和 loop()"),
    (r"\bextern\b", "不能使用 extern"),
    (r"\b(asm|__asm__|__asm)\b", "不能使用内联汇编"),
    (r"__attribute__", "不能使用 __attribute__"),
    (r"\b(syscall|fork|exec\w*|system|popen|fopen|open|scanf|getchar|read|write|kill|signal)\s*\(", "不能调用系统函数"),
    (r"\b(stdin|stdout|stderr|printf|puts)\b", "请用 Serial 输出"),
    (r"#\s*(pragma|define\s+main)", "不能使用 #pragma"),
]


@dataclass
class RunResult:
    """一次運行的結果：ok＝正常跑到結束時間；writes＝[(微秒, 引腳, 值)]；lines＝[(微秒, 文本)]。"""
    ok: bool
    code: int
    writes: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    error: str = ""


def check_source(src: str) -> str | None:
    """靜態檢查源碼，返回錯誤提示或 None。"""
    if not src or not src.strip():
        return "代码为空"
    if len(src.encode("utf-8")) > MAX_SRC:
        return "代码过长（上限 20KB）"
    # 去掉字符串與註釋再查禁用詞，避免誤殺 Serial.println("read") 之類
    code = re.sub(r'"(\\.|[^"\\])*"', '""', src)
    code = re.sub(r"'(\\.|[^'\\])*'", "''", code)
    code = re.sub(r"//[^\n]*|/\*.*?\*/", " ", code, flags=re.S)
    for m in re.finditer(r'#\s*include\s*[<"]([^>"]+)[>"]', code):
        if m.group(1) not in ALLOWED_INCLUDES:
            return f"不支持的头文件：{m.group(1)}"
    if re.search(r"#\s*include(?!\s*[<\"])", code):
        return "include 写法不支持"
    for pat, msg in BANNED:
        if re.search(pat, code):
            return msg
    return None


def _bwrap(workdir: Path, rw: bool) -> list[str]:
    """bwrap 參數：只讀 /usr，工作目錄掛 /w（編譯時可寫，運行時只讀）。"""
    return [
        "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--setenv", "PATH", "/usr/bin", "--setenv", "LANG", "C",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--symlink", "usr/bin", "/bin", "--dev", "/dev", "--tmpfs", "/tmp", "--proc", "/proc",
        "--bind" if rw else "--ro-bind", str(workdir), "/w", "--chdir", "/w",
    ]


def _limits(cpu_s: int, mem_mb: int, fsize_mb: int, nproc: int):
    def f():
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s))
        resource.setrlimit(resource.RLIMIT_AS, (mem_mb << 20, mem_mb << 20))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_mb << 20, fsize_mb << 20))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.nice(10)
        _ = nproc  # 進程數由 PID 命名空間＋超時約束；RLIMIT_NPROC 按 uid 計，會誤傷同用戶其他進程，不設
    return f


class Build:
    """編譯好的固件；用完調用 close() 刪除臨時目錄。"""

    def __init__(self, workdir: Path):
        self.workdir = workdir

    def run(self, scenario: str, timeout: float = 5.0) -> RunResult:
        """按輸入腳本運行一次（stdin 傳入），解析輸出。"""
        try:
            p = subprocess.run(
                _bwrap(self.workdir, rw=False) + ["/w/fw"], input=scenario.encode(), capture_output=True,
                timeout=timeout, preexec_fn=_limits(3, 128, 4, 1),
            )
        except subprocess.TimeoutExpired:
            return RunResult(False, -9, error="运行超时（可能有死循环且没有调用 delay/millis）")
        writes, lines = [], []
        for raw in p.stdout.decode("utf-8", "replace").splitlines():
            if raw.startswith("W "):
                parts = raw.split()
                if len(parts) == 4 and all(x.lstrip("-").isdigit() for x in parts[1:]):
                    writes.append((int(parts[1]), int(parts[2]), int(parts[3])))
            elif raw.startswith("S "):
                parts = raw.split(" ", 2)
                if len(parts) >= 2 and parts[1].isdigit():
                    lines.append((int(parts[1]), (parts[2] if len(parts) > 2 else "").strip()))
        if p.returncode == 0:
            return RunResult(True, 0, writes, lines)
        msg = {3: "输出过多", 2: "运行环境错误"}.get(p.returncode)
        if p.returncode < 0:
            msg = "程序崩溃或超出资源限制"
        return RunResult(False, p.returncode, writes, lines, msg or f"程序异常退出（{p.returncode}）")

    def close(self):
        shutil.rmtree(self.workdir, ignore_errors=True)


def compile_sketch(src: str) -> tuple[Build | None, str]:
    """檢查並編譯 sketch；返回 (Build, "") 或 (None, 錯誤提示)。錯誤提示只保留用戶源碼相關行。"""
    err = check_source(src)
    if err:
        return None, err
    wd = Path(tempfile.mkdtemp(prefix="fwsim-"))
    os.chmod(wd, 0o755)
    for name in ("Arduino.h", "runtime.cpp"):
        shutil.copy(HAL_DIR / name, wd / name)
    (wd / "sketch.cpp").write_text('#include "Arduino.h"\n#line 1 "sketch.ino"\n' + src, encoding="utf-8")
    cmd = ["g++", "-std=gnu++17", "-O1", "-w", "-fno-asm", "-I/w", "-o", "/w/fw", "/w/sketch.cpp", "/w/runtime.cpp", "-lm"]
    try:
        p = subprocess.run(_bwrap(wd, rw=True) + cmd, capture_output=True, timeout=30,
                           preexec_fn=_limits(20, 1024, 64, 8))
    except subprocess.TimeoutExpired:
        shutil.rmtree(wd, ignore_errors=True)
        return None, "编译超时"
    if p.returncode != 0:
        out = p.stderr.decode("utf-8", "replace")
        keep = [ln.replace("/w/", "") for ln in out.splitlines() if ln.startswith("sketch.ino:") and "error" in ln]
        shutil.rmtree(wd, ignore_errors=True)
        return None, "编译失败：\n" + ("\n".join(keep[:8]) or "（链接或环境错误，请检查是否定义了 setup() 和 loop()）")
    return Build(wd), ""
