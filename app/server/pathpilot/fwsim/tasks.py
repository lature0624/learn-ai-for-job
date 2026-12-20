"""用途：H1 一級固件題（模擬器判分）——題面、隱藏輸入生成、參考模型、判分。日期：2026-12-06（M11-5）。

兩道題：
  fw_sensor_alarm  讀傳感器＋按規則輸出（連續 3 次超閾值報警、遲滯解除、每秒平均值）
  fw_button_modes  按鍵狀態機（去抖、短按切模式、長按回 OFF、LED 按模式閃爍）
隱藏輸入由 seed 確定性生成（seed 存服務端，不下發）；判分只看輸出，與實現方式無關。
時間刻意留餘量：輸入只在兩次採樣之間變化、檢查點避開跳變，允許實現上的微小時延差異。
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

from .sandbox import RunResult, compile_sketch

LED = 13


def _led_at(res: RunResult, t_ms: float, pin: int = LED) -> int:
    """按 digitalWrite 記錄求某時刻 LED 電平（未寫過視為 LOW）。"""
    v = 0
    for t_us, p, val in res.writes:
        if p != pin:
            continue
        if t_us / 1000 > t_ms:
            break
        v = val
    return v


def _toggles(res: RunResult, a_ms: float, b_ms: float, pin: int = LED) -> int:
    return sum(1 for t, p, _ in res.writes if p == pin and a_ms < t / 1000 <= b_ms)


def _script(end_ms: int, events: list[tuple[str, int, int, int]]) -> str:
    rows = [f"END {end_ms}"] + [f"{k} {t} {p} {v}" for k, t, p, v in sorted(events, key=lambda e: e[1])]
    return "\n".join(rows) + "\n"


def _cmp_lines(res: RunResult, expected: list[str]) -> str | None:
    got = [s for _, s in res.lines]
    for i, exp in enumerate(expected):
        if i >= len(got):
            return f"串口输出少了：第 {i + 1} 行应为「{exp}」"
        if got[i] != exp:
            return f"串口输出第 {i + 1} 行不符：应为「{exp}」，实际「{got[i][:60]}」"
    if len(got) > len(expected):
        return f"串口输出多了：第 {len(expected) + 1} 行「{got[len(expected)][:60]}」"
    return None


# ───────────────────────── 題 1：傳感器報警 ─────────────────────────

SAMPLE_MS = 100
N_SAMPLES = 60


def alarm_model(samples: list[int]) -> tuple[list[str], list[int]]:
    """參考模型：返回 (期望串口行, 每次採樣後的 LED 狀態)。"""
    lines, states = ["READY"], []
    on, hi, lo = False, 0, 0
    for i, v in enumerate(samples):
        hi = hi + 1 if v > 700 else 0
        lo = lo + 1 if v < 650 else 0
        if not on and hi >= 3:
            on, lo = True, 0
            lines.append("ALARM ON")
        elif on and lo >= 3:
            on, hi = False, 0
            lines.append("ALARM OFF")
        states.append(1 if on else 0)
        if (i + 1) % 10 == 0:
            lines.append(f"AVG {sum(samples[i - 9:i + 1]) // 10}")
    return lines, states


def alarm_samples(rng: random.Random) -> list[int]:
    """生成 60 個採樣值：平穩段、尖峰（1–2 次超閾值不應觸發）、邊界值 700／650、遲滯區間 650–700。"""
    out: list[int] = []
    while len(out) < N_SAMPLES:
        kind = rng.choice(["low", "high", "spike", "edge", "hyst", "low", "high"])
        n = rng.randint(3, 8)
        if kind == "low":
            out += [rng.randint(100, 640) for _ in range(n)]
        elif kind == "high":
            out += [rng.randint(710, 1023) for _ in range(n)]
        elif kind == "spike":
            out += [rng.randint(710, 1023) for _ in range(rng.randint(1, 2))] + [rng.randint(300, 640)]
        elif kind == "edge":
            out += [rng.choice([700, 650, 701, 649]) for _ in range(n)]
        else:
            out += [rng.randint(651, 699) for _ in range(n)]
    return out[:N_SAMPLES]


def alarm_case(samples: list[int]) -> tuple[str, Callable[[RunResult], str | None]]:
    """把採樣值變成輸入腳本（值在兩次採樣之間的 +50ms 切換）與判分函數。"""
    ev = [("A", 0, 14, samples[0])] + [("A", i * SAMPLE_MS - 50, 14, v) for i, v in enumerate(samples) if i > 0]
    end = N_SAMPLES * SAMPLE_MS - 30
    lines, states = alarm_model(samples)

    def judge(res: RunResult) -> str | None:
        err = _cmp_lines(res, lines)
        if err:
            return err
        for i, s in enumerate(states):
            t = i * SAMPLE_MS + 30  # 採樣後 30ms，下一次輸入變化前
            if _led_at(res, t) != s:
                return f"LED 状态在约 {t / 1000:.2f} 秒时不符：应为{'亮' if s else '灭'}"
        return None
    return _script(end, ev), judge


# ───────────────────────── 題 2：按鍵狀態機 ─────────────────────────

BTN = 2
DEBOUNCE_MS = 30
LONG_MS = 800
PERIOD = {"SLOW": 500, "FAST": 100}
NEXT = {"OFF": "SLOW", "SLOW": "FAST", "FAST": "OFF"}


def _edge(t: int, settle: int, rng: random.Random) -> tuple[list[tuple[str, int, int, int]], int]:
    """一個按鍵邊沿：t 起 0/2/4 次抖動（12ms 內），電平交替，最後穩定在 settle；返回 (事件, 穩定時刻)。"""
    offs = [0] + sorted(rng.sample(range(1, 12), rng.choice([0, 2, 4])))
    n = len(offs)
    ev = [("D", t + d, BTN, settle if (n - 1 - k) % 2 == 0 else 1 - settle) for k, d in enumerate(offs)]
    return ev, t + offs[-1]


def button_plan(rng: random.Random) -> tuple[int, list[tuple[str, int, int, int]], list[tuple[int, str]]]:
    """生成按鍵輸入（含抖動和短毛刺）及參考模型的模式變化 [(變化時刻 ms, 新模式)]。"""
    ev = [("D", 0, BTN, 1)]
    t = rng.randint(400, 700)
    mode, changes = "OFF", []
    for _ in range(rng.randint(7, 9)):
        if rng.random() < 0.25:  # 毛刺：短於去抖時間的低電平，應忽略
            ev += [("D", t, BTN, 0), ("D", t + rng.randint(5, 15), BTN, 1)]
            t += rng.randint(300, 500)
        long_press = rng.random() < 0.3
        hold = rng.randint(1100, 1700) if long_press else rng.randint(150, 500)
        e1, stable_press = _edge(t, 0, rng)
        e2, stable_rel = _edge(stable_press + hold, 1, rng)
        ev += e1 + e2
        new = "OFF" if long_press else NEXT[mode]
        if new != mode:
            changes.append((stable_rel + DEBOUNCE_MS, new))
            mode = new
        t = stable_rel + rng.randint(900, 1500)
    return t + 300, ev, changes


def button_model_lines(changes: list[tuple[int, str]]) -> list[str]:
    return ["MODE OFF"] + [f"MODE {m}" for _, m in changes]


def button_case(rng: random.Random) -> tuple[str, Callable[[RunResult], str | None]]:
    end, ev, changes = button_plan(rng)
    lines = button_model_lines(changes)
    spans = [(0, "OFF")] + changes

    def judge(res: RunResult) -> str | None:
        err = _cmp_lines(res, lines)
        if err:
            return err
        for i, (c, m) in enumerate(spans):
            nxt = spans[i + 1][0] if i + 1 < len(spans) else end
            a, b = c + 60, nxt - 20
            if b - a < 60:
                continue
            if m == "OFF":
                for t in range(int(a), int(b), 50):
                    if _led_at(res, t):
                        return f"约 {t / 1000:.2f} 秒（模式 OFF）LED 应熄灭"
            else:
                if c > 0 and not _led_at(res, c + 50):
                    return f"约 {(c + 50) / 1000:.2f} 秒进入 {m} 后 LED 应立即点亮"
                exp = (b - a) / PERIOD[m]
                got = _toggles(res, a, b)
                if abs(got - exp) > 1 + 0.1 * exp:
                    return f"{m} 模式闪烁节奏不符（约 {a / 1000:.2f}–{b / 1000:.2f} 秒）：应翻转约 {exp:.0f} 次，实际 {got} 次"
        return None
    return _script(end, ev), judge


# ───────────────────────── 題目登記與判分入口 ─────────────────────────

@dataclass(frozen=True)
class FwTask:
    key: str
    title: str
    statement: str
    make_case: Callable[[random.Random], tuple[str, Callable[[RunResult], str | None]]]


ALARM_STATEMENT = """\
**场景**：A0 接一个模拟传感器（读数 0–1023），13 号脚接报警 LED。请写 Arduino 程序（只写 setup() 和 loop()，可用 Serial、analogRead、digitalWrite、delay、millis）：

1. 开机：`Serial.begin(115200)`，打印一行 `READY`，LED 熄灭。
2. 开机后立即采样 A0 一次，之后每 100 ms 采样一次。
3. 未报警时，**连续 3 次**采样都 **> 700** → 进入报警：LED 点亮，打印 `ALARM ON`。
4. 报警中，**连续 3 次**采样都 **< 650** → 解除报警：LED 熄灭，打印 `ALARM OFF`。（650–700 之间保持原状态）
5. 每采满 10 次（第 10、20、30… 次采样后），打印 `AVG <最近 10 次读数的平均值，向下取整>`，例如 `AVG 512`。

判分：平台用多组**隐藏的**传感器读数重跑你的程序，检查串口输出和 LED 状态。可以使用 AI 工具。同一份代码在真实 Arduino／ESP32 板上也能运行。"""

BUTTON_STATEMENT = """\
**场景**：2 号脚接按键（`INPUT_PULLUP`，按下为 LOW），13 号脚接 LED。请写 Arduino 程序（只写 setup() 和 loop()）：

1. 开机：`Serial.begin(115200)`，打印 `MODE OFF`，模式为 OFF。
2. **去抖**：按键电平稳定 ≥ 30 ms 才算一次有效的按下或松开；更短的抖动和毛刺都要忽略。
3. 在**松开时**判断：按住时间 < 800 ms 为短按，模式按 OFF → SLOW → FAST → OFF 循环；按住 ≥ 800 ms 为长按，模式回到 OFF。
4. 模式改变时打印一行 `MODE OFF`／`MODE SLOW`／`MODE FAST`；模式没变（如 OFF 时长按）不打印。
5. LED：OFF 常灭；SLOW 每 500 ms 翻转一次；FAST 每 100 ms 翻转一次；进入 SLOW／FAST 时立即点亮。

判分：平台用多组**隐藏的**按键序列（含抖动和毛刺）重跑你的程序，检查串口输出和 LED。可以使用 AI 工具。同一份代码在真实板上也能运行。"""


def _alarm_case(rng: random.Random):
    return alarm_case(alarm_samples(rng))


TASKS: dict[str, FwTask] = {
    "fw_sensor_alarm": FwTask("fw_sensor_alarm", "传感器报警：连续超阈值报警与每秒平均", ALARM_STATEMENT, _alarm_case),
    "fw_button_modes": FwTask("fw_button_modes", "按键状态机：去抖、短按切模式、长按复位", BUTTON_STATEMENT, button_case),
}
N_CASES = 5


def grade(task_key: str, src: str, seed: int, n_cases: int = N_CASES) -> dict:
    """編譯並用 seed 生成的 n 組隱藏輸入判分。返回 {passed, compiled, error, cases:[{ok, msg}]}；全部組通過才算通過。"""
    task = TASKS[task_key]
    build, err = compile_sketch(src)
    if not build:
        return {"passed": False, "compiled": False, "error": err, "cases": []}
    cases = []
    try:
        for i in range(n_cases):
            script, judge = task.make_case(random.Random(f"{task_key}:{seed}:{i}"))
            res = build.run(script)
            msg = res.error if not res.ok else judge(res)
            cases.append({"ok": msg is None, "msg": msg or ""})
    finally:
        build.close()
    return {"passed": all(c["ok"] for c in cases), "compiled": True, "error": "", "cases": cases}


SAMPLE_LINES = 40  # 試運行最多回顯的串口行數


def sample(task_key: str, src: str) -> dict:
    """M11-5（b）試運行：用固定公開樣例（1 組，與隱藏輸入無關）編譯運行並判對錯，回顯前 40 行串口輸出。
    返回 {compiled, error, ok, msg, lines:[(毫秒, 文本)]}。"""
    task = TASKS[task_key]
    build, err = compile_sketch(src)
    if not build:
        return {"compiled": False, "error": err, "ok": False, "msg": "", "lines": []}
    try:
        script, judge = task.make_case(random.Random(f"{task_key}:public-sample"))
        res = build.run(script)
    finally:
        build.close()
    msg = res.error if not res.ok else judge(res)
    return {"compiled": True, "error": "", "ok": msg is None, "msg": msg or "",
            "lines": [[round(t / 1000), s[:120]] for t, s in res.lines[:SAMPLE_LINES]]}
