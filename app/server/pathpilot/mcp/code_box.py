# 用途：M19-6 啟動 Python 沙箱（2026-12-20）：交來的代碼只在這裡運行，不進 API 進程。
# 安全：bwrap 斷網、看不到 /home 和密鑰、只讀；py_box.py 再限 CPU 3 秒、內存 192MB、不能開新進程；輸出寫臨時文件並限 64KB，刷屏也不佔 API 內存；同時最多兩個。
from __future__ import annotations

import json
import subprocess
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

BOX = Path(__file__).with_name("py_box.py")
_GATE = threading.BoundedSemaphore(2)
SLOW = "运行太久或占用太多，已经停下"


def _cmd() -> list[str]:
    return ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--setenv", "LANG", "C.UTF-8", "--ro-bind", "/usr", "/usr",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin",
            "--ro-bind", str(BOX), "/box.py", "--remount-ro", "/", "--chdir", "/", "/usr/bin/python3", "-I", "-S", "-B", "/box.py"]


@lru_cache(maxsize=64)
def _run(payload: str) -> str:
    """返回 JSON 文字（不可變，可以緩存：同一份代碼交來時查格式、給用戶看、判分會跑幾次）。"""
    with _GATE, tempfile.TemporaryFile() as f:
        try:
            subprocess.run(_cmd(), input=payload.encode(), stdout=f, stderr=subprocess.DEVNULL, timeout=8)
        except subprocess.TimeoutExpired:
            pass
        except OSError:             # 公開版的 Docker 鏡像沒有裝 bwrap：說清楚，不要報 500，也絕不改在沙箱外運行
            return json.dumps({"err": "这台服务器没有装代码沙箱（bubblewrap）", "scope": [], "out": []}, ensure_ascii=False)
        f.seek(0)
        lines = f.read(64 << 10).decode("utf-8", "replace").split("\n")
    n = len(json.loads(payload)["cases"])
    try:
        head = json.loads(lines[0])
    except ValueError:
        return json.dumps({"err": SLOW, "scope": [], "out": []})
    try:
        out = json.loads(lines[1]) if not head["err"] else []
        assert head["err"] or isinstance(out, list) and len(out) == n and all(isinstance(x, dict) and len(x) == 1 and set(x) <= {"v", "e"} for x in out)
    except (ValueError, IndexError, AssertionError):
        out = [{"e": SLOW}] * n
    return json.dumps({**head, "out": out}, ensure_ascii=False)


def run(orig: str, code: str, func: str, cases: list) -> dict:
    """在沙箱裡用每組參數調用 func。返回 {err: 代碼用不了的原因, scope: 原文件裡哪些名字的定義變了, out: [{v} 或 {e}]}。"""
    return json.loads(_run(json.dumps({"orig": orig, "code": code, "func": func, "cases": cases}, ensure_ascii=False)))
