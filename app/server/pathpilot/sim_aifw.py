# 用途：M17-12b AI 固件把關模擬器（C1-1，2026-12-14）：AI 按客戶需求寫了一份固件，說「都測過了」，其實有幾行不對。
#       ① 對照需求和器件資料逐行看代碼，換掉有問題的寫法；② 在測試台上接信號發生器試運行；③ 挑幾條上板必測的用例。純函數，由 sim_tasks 調用。
#       代碼由 mini_c.py 真的跑起來（前端 utils/miniC.js 同一套規則），判分用另一批數值跑全部用例，逐刻和參考程序比輸出。
#       「AI 初稿」由程序造出，不調用模型（題面已註明是模擬的）。
# 作答：{"sel": [每個可改的行選的寫法編號], "tests": [上板用例編號]}；第 1 關不用選用例。
from __future__ import annotations

import json
import random
from functools import lru_cache

from . import mini_c

SLACK = 5         # 和參考輸出相差不超過 5 次 loop（0.5 秒）算一致
N_BUG = {1: 2, 2: 3, 3: 4}
PICK = {2: 3, 3: 4}
WRAP = 2 ** 32
LATE = 180_000


def _case(cid: str, name: str, desc: str, sec: float, sig: dict, t0: int = 0) -> dict:
    return {"id": cid, "name": name, "desc": desc, "sec": sec, "t0": t0, "in": {k: [[round(t, 1), v] for t, v in p] for k, p in sig.items()}}


def _ok(*codes: str) -> list[dict]:
    """正確的寫法（第一個是參考，其餘等價）。"""
    return [{"code": c, "ok": True} for c in codes]


def _no(code: str, why: str, tag: str = "") -> dict:
    """有問題的寫法：why＝講評；tag：easy＝入門關可出，time＝長時間運行才出錯。"""
    return {"code": code, "ok": False, "why": why, "tag": tag}


# ---------------- 三台設備：參數、需求、資料、代碼（str＝固定行，list＝可換寫法的行）、用例 ----------------

def _tank(r: random.Random) -> dict:
    lo, hi, mx, act = r.choice([20, 25, 30]), r.choice([75, 80, 85]), r.choice([40, 45, 50]), r.choice(["LOW", "HIGH"])
    off = "HIGH" if act == "LOW" else "LOW"
    code = [
        "bool pump = false;", "bool alarm = false;",
        [*_ok("unsigned long start = 0;"), _no("uint16_t start = 0;", "uint16_t 最大只能存 65535 毫秒，开机约 65 秒后时间就存不下，补水会被误判成超时", "time"),
         _no("bool start = false;", "bool 只能存 0 和 1，开泵的时刻丢了，补水会被误判成超时", "time")],
        "", "void loop() {", "  unsigned long now = millis();", "  int raw = analogRead(LEVEL);",
        [*_ok("  int level = (raw - 800) * 100 / 3200;", "  int level = 100 * (raw - 800) / 3200;"),
         _no("  int level = (raw - 800) / 3200 * 100;", "两个整数相除会去掉小数，没满之前都得 0，程序一直以为没水。要先乘 100 再除", "easy"),
         _no("  int level = raw * 100 / 4095;", "传感器空的时候读数是 800，不是 0。没减掉这 800，水位会算高", "easy")],
        [*_ok("  if (digitalRead(RESET) == LOW) {", "  if (!digitalRead(RESET)) {"), _no("  if (digitalRead(RESET) == HIGH) {", "复位键按下时读到 LOW。写反了，没人按的时候报警一直被清掉", "easy")],
        "    alarm = false;", "  }",
        [*_ok("  if (raw < 400) {", "  if (raw < 500) {"), _no("  if (raw == 0) {", "断线时读数是几十到一百多，不会正好是 0，这样写认不出断线"), _no("  if (raw > 4095) {", "断线时读数变得很小，不是变大；12 位读数也不可能超过 4095")],
        "    pump = false;", "    alarm = true;",
        [*_ok(f"  }} else if (level < {lo} && !pump && !alarm) {{", f"  }} else if (!alarm && !pump && level < {lo}) {{"),
         _no(f"  }} else if (level < {lo} && !pump) {{", "没有看报警状态：超时停泵后，下一刻又自己开泵，超时保护等于没有"),
         _no(f"  }} else if (level < {hi} && !pump && !alarm) {{", f"开泵用错了水位：低于 {lo}% 才该开，这样写刚降到 {hi}% 以下就开泵", "easy")],
        "    pump = true;", "    start = now;",
        [*_ok(f"  }} else if (level >= {hi}) {{", f"  }} else if (level > {hi - 1}) {{"), _no(f"  }} else if (level >= {lo}) {{", f"停泵用错了水位：要到 {hi}% 才停，这样写刚过 {lo}% 就停，水泵会反复开关", "easy")],
        "    pump = false;", "  }",
        [*_ok(f"  if (pump && now - start >= {mx}000) {{", f"  if (pump && now - start > {mx - 1}999) {{"),
         _no(f"  if (pump && now - start >= {mx}) {{", f"millis() 的单位是毫秒，{mx} 秒要写 {mx}000。这样写一开泵就算超时", "easy"),
         _no(f"  if (pump && now >= start + {mx}000) {{", "millis() 大约 49.7 天会从头数起。加法先溢出成很小的数，一开泵就算超时；要写成 now 减 start", "time")],
        "    pump = false;", "    alarm = true;", "  }",
        [*_ok(f"  digitalWrite(PUMP, pump ? {act} : {off});", f"  digitalWrite(PUMP, !pump ? {off} : {act});"), _no(f"  digitalWrite(PUMP, pump ? {off} : {act});", f"这个继电器是{'低' if act == 'LOW' else '高'}电平吸合，写反了：该停的时候水泵在转", "easy")],
        "  digitalWrite(BUZZER, alarm ? HIGH : LOW);", "}"]

    def tests(q: random.Random) -> list[dict]:
        v = lambda p: [[t, 800 + 32 * x] for t, x in p]  # noqa: E731
        d, b = q.choice([6, 7, 8, 9]), q.choice([60, 90, 120, 150])
        up = mx * q.choice([.5, .55, .6])
        idle = [[0, 1]]
        fill = v([[0, 60], [6, lo - d], [10, lo - d], [10 + up, hi + 6], [16 + up, hi + 6]])
        return [
            _case("a", "正常补水", f"水位从 60% 降到 {lo - d}%，再慢慢升到 {hi + 6}%", 16 + up, {"LEVEL": fill, "RESET": idle}),
            _case("b", "水面晃动", f"水位在 {lo}% 和 {hi}% 之间来回晃，中间有一次低于 {lo}%", 45, {"LEVEL": v([[0, 60], [5, lo + 6], [10, hi - 6], [15, lo + 6], [20, lo - d], [28, lo + 16], [31, lo + 8], [40, hi + 6], [45, hi + 6]]), "RESET": idle}),
            _case("c", "一直补不满", f"水位停在 {lo - d}% 不动，没人管", mx + 22, {"LEVEL": v([[0, 60], [3, lo - d]]), "RESET": idle}),
            _case("d", "补不满后按复位", f"超时之后第 {mx + 12} 秒按一下复位键，水位随后升上去", mx + 36, {"LEVEL": v([[0, 60], [3, lo - d], [mx + 18, lo - d], [mx + 32, hi + 5]]), "RESET": [[0, 1], [mx + 12, 0], [mx + 13, 1]]}),
            _case("e", "传感器断线", f"正在补水时，第 12 秒传感器的线断了，读数掉到 {b}", 24, {"LEVEL": [*v([[0, 60], [4, lo - d], [11.9, lo]]), [12, b], [24, b]], "RESET": idle}),
            _case("f", "水位正常", "水位一直在 55% 左右", 20, {"LEVEL": v([[0, 55], [10, 57], [20, 54]]), "RESET": idle}),
            _case("g", "开机 3 分钟后补水", "和“正常补水”一样，只是程序已经运行了 3 分钟", 16 + up, {"LEVEL": fill, "RESET": idle}, LATE),
            _case("h", "连续运行 49 天后补水", "和“正常补水”一样，补水时 millis() 正好数到头、从 0 重新开始", 16 + up, {"LEVEL": fill, "RESET": idle}, WRAP - 12_000)]
    return {"name": "水箱补水控制器", "code": code, "tests": tests,
            "spec": [f"水位低于 {lo}% 开泵，升到 {hi}% 停泵，中间保持原来的状态", f"每次补水最长 {mx} 秒。超时就停泵并报警，没按复位键不能再开泵", "传感器断线时停泵并报警", "按一下复位键解除报警", "设备常年不断电"],
            "facts": ["水位传感器接 LEVEL：空的时候读数 800，满的时候 4000，中间均匀变化；断线时读数低于 200", f"水泵继电器接 PUMP：{'低' if act == 'LOW' else '高'}电平吸合，水泵转", "复位键接 RESET：按下读到 LOW，松开读到 HIGH", "蜂鸣器接 BUZZER：高电平响"],
            "chans": [{"pin": "LEVEL", "name": "水位", "unit": "%", "k": 1 / 32, "b": -25, "lo": 0, "hi": 100}, {"pin": "RESET", "name": "复位键", "sw": ["按下", "松开"]}],
            "outs": [{"pin": "PUMP", "name": "水泵", "on": 0 if act == "LOW" else 1, "say": ["停", "转"]}, {"pin": "BUZZER", "name": "蜂鸣器", "on": 1, "say": ["不响", "响"]}]}


def _plant(r: random.Random) -> dict:
    dry, w, rest, act = r.choice([2500, 2600, 2700]), r.choice([8, 10, 12]), r.choice([75, 80, 90]), r.choice(["LOW", "HIGH"])
    off = "HIGH" if act == "LOW" else "LOW"
    code = [
        "bool pump = false;", "bool first = true;", "unsigned long wetAt = 0;", "unsigned long start = 0;",
        [*_ok("unsigned long stopAt = 0;"), _no("uint16_t stopAt = 0;", "uint16_t 最大只能存 65535 毫秒，开机约 65 秒后时间就存不下，刚浇完又马上开始浇", "time"),
         _no("bool stopAt = false;", "bool 只能存 0 和 1，停泵的时刻丢了，刚浇完又马上开始浇", "time")],
        "", "void loop() {", "  unsigned long now = millis();", "  int soil = analogRead(SOIL);",
        [*_ok(f"  if (soil <= {dry}) {{", f"  if (soil < {dry + 1}) {{"), _no(f"  if (soil > {dry}) {{", "方向反了：这个传感器是土越干读数越大。这样写会在土湿的时候浇水", "easy"),
         _no(f"  if (soil <= {dry - 1500}) {{", f"数值抄错了：分界是 {dry}，写成 {dry - 1500} 的话，土还湿着也会浇水", "easy")],
        "    wetAt = now;", "  }",
        [*_ok("  bool dry = now - wetAt >= 2000;", "  bool dry = now - wetAt > 1999;"), _no("  bool dry = now - wetAt >= 2;", "millis() 的单位是毫秒，2 秒要写 2000。这样写读数跳一下就会浇水", "easy"),
         _no(f"  bool dry = soil > {dry};", "只看了当下这一次读数，没有等满 2 秒，读数跳一下就会浇水")],
        [*_ok("  bool empty = digitalRead(FLOAT) == HIGH;", "  bool empty = digitalRead(FLOAT);"), _no("  bool empty = digitalRead(FLOAT) == LOW;", "浮球开关没水时读到 HIGH。写反了：有水时不浇，没水时水泵空转", "easy")],
        [*_ok(f"  bool rested = first || now - stopAt >= {rest}000;", f"  bool rested = now - stopAt >= {rest}000 || first;"),
         _no(f"  bool rested = now - stopAt >= {rest}000;", f"少了“第一次”的判断：刚开机时 stopAt 是 0，土再干也要等满 {rest} 秒才浇"),
         _no(f"  bool rested = first || now - start >= {rest}000;", f"间隔要从停泵算起，这里从开泵算起，少等了 {w} 秒"),
         _no(f"  bool rested = first || now >= stopAt + {rest}000;", "millis() 大约 49.7 天会从头数起。加法先溢出成很小的数，刚浇完又马上开始浇；要写成 now 减 stopAt", "time")],
        [*_ok("  if (!pump && dry && rested && !empty) {", "  if (dry && rested && !empty && !pump) {"), _no("  if (dry && rested && !empty) {", "没有排除“正在浇”：浇水时 start 一直被改成现在，第一次浇水停不下来", "easy"),
         _no("  if (!pump && dry && !empty) {", "没有看间隔时间，刚浇完又马上开始浇", "easy")],
        "    pump = true;", "    start = now;", "  }",
        [*_ok(f"  if (pump && (now - start >= {w}000 || empty)) {{", f"  if (pump && (empty || now - start >= {w}000)) {{"), _no(f"  if (pump && now - start >= {w}000) {{", "浇到一半没水时不会停，水泵空转会烧坏"),
         _no(f"  if (pump && (now - start >= {w}00 || empty)) {{", f"少写了一个 0：{w} 秒是 {w}000 毫秒，这样写每次只浇 {w / 10:g} 秒", "easy")],
        "    pump = false;", "    first = false;", "    stopAt = now;", "  }",
        [*_ok(f"  digitalWrite(PUMP, pump ? {act} : {off});", f"  digitalWrite(PUMP, !pump ? {off} : {act});"), _no(f"  digitalWrite(PUMP, pump ? {off} : {act});", f"这个继电器是{'低' if act == 'LOW' else '高'}电平吸合，写反了：该停的时候水泵在转", "easy")],
        "}"]

    def tests(q: random.Random) -> list[dict]:
        wet, top = q.choice([1700, 1800, 1900]), dry + q.choice([350, 400, 450])
        full = [[0, 0]]
        once = [[0, wet], [4, wet], [7, top], [9 + w, top], [12 + w, wet], [20 + w, wet]]
        long = [[0, wet], [4, wet], [5, top]]
        sp = q.choice([11, 12, 13])
        return [
            _case("a", "土干了浇到湿", f"读数从 {wet} 升到 {top}，浇完又降回来", 20 + w, {"SOIL": once, "FLOAT": full}),
            _case("b", "读数偶尔跳一下", f"土是湿的，但读数两次跳到 {top}，每次半秒", 20, {"SOIL": [[0, wet], [5, wet], [5.1, top], [5.6, top], [5.7, wet], [sp, wet], [sp + .1, top], [sp + .6, top], [sp + .7, wet]], "FLOAT": full}),
            _case("c", "浇完还是干", f"从开机起土一直是干的，读数 {top}", rest + 2 * w + 8, {"SOIL": [[0, top]], "FLOAT": full}),
            _case("d", "水箱没水", "土是干的，但水箱从开始就是空的", 20, {"SOIL": [[0, top]], "FLOAT": [[0, 1]]}),
            _case("e", "浇到一半没水了", f"开始浇水后大约 {w // 2} 秒，水箱空了", 24 + w, {"SOIL": long, "FLOAT": [[0, 0], [7 + w // 2, 1]]}),
            _case("f", "土一直是湿的", f"读数一直在 {wet} 左右", 20, {"SOIL": [[0, wet], [10, wet + 60], [20, wet]], "FLOAT": full}),
            _case("g", "开机 3 分钟后土才干", "程序已经运行了 3 分钟，土才变干，浇完还是干", 40 + w, {"SOIL": long, "FLOAT": full}, LATE),
            _case("h", "连续运行 49 天后浇水", "土变干、浇完还是干；浇完之后 millis() 正好数到头、从 0 重新开始", 40 + w, {"SOIL": long, "FLOAT": full}, WRAP - (w + 20) * 1000)]
    return {"name": "自动浇花器", "code": code, "tests": tests,
            "spec": [f"土壤读数高于 {dry}，并且持续满 2 秒，才算干", f"土干了就浇水 {w} 秒", f"停泵之后至少等 {rest} 秒才能再浇，让水渗下去；开机后的第一次不用等", "水箱没水不能开泵；浇到一半没水，要马上停", "设备常年不断电"],
            "facts": ["土壤传感器接 SOIL：土越干，读数越大（湿土约 1700，干土约 3200），偶尔会跳一下", "水箱浮球开关接 FLOAT：有水读到 LOW，没水读到 HIGH", f"水泵继电器接 PUMP：{'低' if act == 'LOW' else '高'}电平吸合，水泵转"],
            "chans": [{"pin": "SOIL", "name": "土壤读数", "unit": "", "k": 1, "b": 0, "lo": 1500, "hi": 3500}, {"pin": "FLOAT", "name": "水箱", "sw": ["有水", "没水"]}],
            "outs": [{"pin": "PUMP", "name": "水泵", "on": 0 if act == "LOW" else 1, "say": ["停", "转"]}]}


def _cold(r: random.Random) -> dict:
    on, low, rest, door = r.choice([-14, -15, -16]), r.choice([-20, -21, -22]), r.choice([75, 80, 90]), r.choice([15, 20, 25])
    code = [
        "bool cool = false;", "bool first = true;",
        [*_ok("unsigned long offAt = 0;"), _no("uint16_t offAt = 0;", "uint16_t 最大只能存 65535 毫秒，开机约 65 秒后时间就存不下，压缩机刚停又马上启动", "time"),
         _no("bool offAt = false;", "bool 只能存 0 和 1，停机的时刻丢了，压缩机刚停又马上启动", "time")],
        "unsigned long shutAt = 0;", "", "void loop() {", "  unsigned long now = millis();",
        [*_ok("  int16_t raw = readTemp();"), _no("  uint16_t raw = readTemp();", "零下的温度是负数，uint16_t 存不了负数，-18° 会变成四千多度", "easy"), _no("  bool raw = readTemp();", "bool 只能存 0 和 1，温度全丢了", "easy")],
        [*_ok("  float t = raw / 16.0;", "  float t = raw * 0.0625;"), _no("  float t = raw / 16;", f"两个整数相除会去掉小数，{low}.9° 变成 {low}°，到了该停的温度停不下来"),
         _no("  float t = raw / 10.0;", "换算错了：资料写明 1 度是 16 格，不是 10 格", "easy")],
        [*_ok("  bool lost = t < -100;", "  bool lost = t <= -120;"), _no("  bool lost = t == 0;", "断线时读到的是 -127°，不是 0°，这样写认不出断线"), _no("  bool lost = t > 100;", "断线时读到 -127°，不会大于 100，这样写认不出断线")],
        [*_ok(f"  bool rested = first || now - offAt >= {rest}000;", f"  bool rested = now - offAt >= {rest}000 || first;"),
         _no(f"  bool rested = first || now - offAt >= {rest};", f"millis() 的单位是毫秒，{rest} 秒要写 {rest}000。这样写压缩机刚停又马上启动", "easy"),
         _no(f"  bool rested = first || now >= offAt + {rest}000;", "millis() 大约 49.7 天会从头数起。加法先溢出成很小的数，压缩机刚停又马上启动；要写成 now 减 offAt", "time")],
        [*_ok(f"  if (!cool && t > {on} && rested && !lost) {{", f"  if (!cool && rested && !lost && t > {on}) {{"), _no(f"  if (!cool && t > {on} && !lost) {{", "没有看停机时间，压缩机刚停又马上启动，容易烧坏"),
         _no(f"  if (!cool && t < {on} && rested && !lost) {{", "方向反了：温度高了才该制冷，这样写是越冷越制冷", "easy")],
        "    cool = true;",
        [*_ok(f"  }} else if (cool && (t < {low} || lost)) {{", f"  }} else if (cool && (lost || t < {low})) {{"), _no(f"  }} else if (cool && (t < {on} || lost)) {{", f"停机用错了温度：要低于 {low}° 才停，这样写刚到 {on}° 就停，压缩机会反复启停", "easy"),
         _no(f"  }} else if (cool && t < {low} && lost) {{", "“并且”和“或者”写错了：要低于停机温度，同时又断线才会停，压缩机会一直转", "easy")],
        "    cool = false;", "    first = false;", "    offAt = now;", "  }",
        [*_ok("  if (digitalRead(DOOR) == LOW) {", "  if (!digitalRead(DOOR)) {"), _no("  if (digitalRead(DOOR) == HIGH) {", "门关着时读到 LOW。写反了：门关着会报警，开着反而不报", "easy")],
        "    shutAt = now;", "  }",
        [*_ok(f"  bool open = now - shutAt >= {door}000;", f"  bool open = now - shutAt > {door - 1}999;"), _no(f"  bool open = now - shutAt >= {door};", f"millis() 的单位是毫秒，{door} 秒要写 {door}000。这样写一开门就报警", "easy"),
         _no(f"  bool open = now >= shutAt + {door}000;", "millis() 大约 49.7 天会从头数起。加法先溢出成很小的数，门关着也会报警；要写成 now 减 shutAt", "time")],
        "  digitalWrite(COMP, cool ? HIGH : LOW);",
        [*_ok("  digitalWrite(BUZZER, open || lost ? HIGH : LOW);", "  digitalWrite(BUZZER, lost || open ? HIGH : LOW);"), _no("  digitalWrite(BUZZER, open ? HIGH : LOW);", "传感器断线时没有报警，货坏了也没人知道"),
         _no("  digitalWrite(BUZZER, open && lost ? HIGH : LOW);", "“或者”写成了“并且”：门开太久、同时又断线才会响")],
        "}"]

    def tests(q: random.Random) -> list[dict]:
        v = lambda p: [[t, round(16 * x)] for t, x in p]  # noqa: E731
        hot, mid = on + q.choice([1.5, 2, 2.5]), (on + low) / 2
        shut, o = [[0, 0]], q.choice([5, 6, 7])
        again = v([[0, mid], [6, hot], [8, hot], [15, low - 1.5], [17, low - 1.5], [24, hot]])
        return [
            _case("a", "正常制冷", f"温度升到 {hot:g}°，再降到 {low - 2}°", 36, {"TEMP": v([[0, mid], [7, hot], [11, hot], [26, low - 2], [36, low - 2]]), "DOOR": shut}),
            _case("b", "停在停机温度附近", f"温度升上去再降到 {low - .6:g}°，之后停在那里", 40, {"TEMP": v([[0, mid], [7, hot], [10, hot], [22, low - .6], [40, low - .6]]), "DOOR": shut}),
            _case("c", "刚停机又热了", f"降到 {low - 1.5:g}° 停机，几秒后又升到 {hot:g}° 不再降", 26 + rest, {"TEMP": again, "DOOR": shut}),
            _case("d", "传感器断线", "正在制冷时，第 12 秒传感器的线断了，读到 -127°", 24, {"TEMP": [*v([[0, mid], [6, hot], [11.9, hot - 1]]), [12, -2032], [24, -2032]], "DOOR": shut}),
            _case("e", "门没关好", f"第 {o} 秒开门，开了 {door + 8} 秒才关；后来又开了 5 秒", door + o + 24, {"TEMP": v([[0, mid]]), "DOOR": [[0, 0], [o, 1], [o + door + 8, 0], [o + door + 13, 1], [o + door + 18, 0]]}),
            _case("f", "温度正常", f"温度一直在 {mid:g}° 左右，门关着", 20, {"TEMP": v([[0, mid], [10, mid + .5], [20, mid]]), "DOOR": shut}),
            _case("g", "开机 3 分钟后又停又热", "和“刚停机又热了”一样，只是程序已经运行了 3 分钟", 40, {"TEMP": again, "DOOR": shut}, LATE),
            _case("h", "连续运行 49 天后", "和“刚停机又热了”一样，停机后不久 millis() 正好数到头、从 0 重新开始", 40, {"TEMP": again, "DOOR": shut}, WRAP - 24_000)]
    return {"name": "冷冻箱温控器", "code": code, "tests": tests,
            "spec": [f"温度高于 {on}° 开始制冷，低于 {low}° 停，中间保持原来的状态", f"压缩机停机后至少等 {rest} 秒才能再启动；开机后的第一次不用等", f"门连续开着满 {door} 秒就报警，关上门就停", "温度传感器断线时，停止制冷并报警", "设备常年不断电"],
            "facts": ["温度传感器：readTemp() 返回 16 位有符号数，1 度是 16 格，零下是负数；断线时读到 -127°", "门磁开关接 DOOR：门关着读到 LOW，开着读到 HIGH", "压缩机接 COMP：高电平启动", "蜂鸣器接 BUZZER：高电平响"],
            "chans": [{"pin": "TEMP", "name": "温度", "unit": "°", "k": 1 / 16, "b": 0, "lo": -26, "hi": -8}, {"pin": "DOOR", "name": "门", "sw": ["关着", "开着"]}],
            "outs": [{"pin": "COMP", "name": "压缩机", "on": 1, "say": ["停", "转"]}, {"pin": "BUZZER", "name": "蜂鸣器", "on": 1, "say": ["不响", "响"]}]}


DEVICES = {"tank": _tank, "plant": _plant, "cold": _cold}


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關 2 處錯、告訴數量、沒有長時間運行的錯；第 3 關 4 處錯，至少 1 處是長時間運行才出現的。"""
    dev = rng.choice(sorted(DEVICES))
    d = DEVICES[dev](rng)
    slots = [(i, x) for i, x in enumerate(d["code"]) if isinstance(x, list)]
    bad = {}                                  # 槽 → 錯的寫法（原始編號）
    for _ in range(N_BUG[level]):
        timed = sum(d["code"][slots[s][0]][o].get("tag") == "time" for s, o in bad.items())
        want = "time" if level == 3 and not bad else "easy" if level == 1 else "any"
        pool = {}
        for s, (_i, opts) in enumerate(slots):
            hit = [] if s in bad else [j for j, o in enumerate(opts) if not o["ok"] and (want == "any" and (o["tag"] != "time" or timed == 0) or o["tag"] == want)]
            if hit:
                pool[s] = hit
        s = rng.choice(sorted(pool))
        bad[s] = rng.choice(pool[s])
    out, best, oks = [], [], []
    for s, (i, opts) in enumerate(slots):
        order = list(range(len(opts)))
        rng.shuffle(order)
        good = [j for j, o in enumerate(opts) if o["ok"]]
        now = bad.get(s, rng.choice(good))
        out.append({"line": i, "opts": [opts[j]["code"] for j in order], "now": order.index(now)})
        best.append(out[-1]["now"] if s not in bad else order.index(0))
        oks.append([order.index(j) for j in good])
    tests = [x for x in d["tests"](rng) if level > 1 or not x["t0"]]
    pub = {"level": level, "name": d["name"], "spec": d["spec"], "facts": d["facts"], "lines": [x if isinstance(x, str) else "" for x in d["code"]], "slots": out,
           "tests": tests, "chans": d["chans"], "outs": d["outs"], "pick": PICK.get(level, 0), "count": N_BUG[level] if level == 1 else None, "log": level < 3, "init": {"sel": [x["now"] for x in out], "tests": []}}
    hidden = d["tests"](random.Random(rng.random()))
    why = [{out[s]["opts"].index(o["code"]): o["why"] for o in opts if not o["ok"]} for s, (_i, opts) in enumerate(slots)]
    return pub, {"bad": sorted(bad), "best": best, "ok": oks, "why": why, "hidden": hidden if level > 1 else [x for x in hidden if not x["t0"]]}


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答；格式不對返回 None。"""
    num = lambda v, n: isinstance(v, int) and not isinstance(v, bool) and 0 <= v < n  # noqa: E731
    sel, ts = ans.get("sel"), ans.get("tests", [])
    if not isinstance(sel, list) or len(sel) != len(pub["slots"]) or not all(num(x, len(s["opts"])) for x, s in zip(sel, pub["slots"])):
        return None
    ids = [x["id"] for x in pub["tests"]]
    if not isinstance(ts, list) or len(ts) > pub["pick"] or any(not isinstance(x, str) or x not in ids for x in ts) or len(set(ts)) != len(ts):
        return None
    return {"sel": sel, "tests": ts}


def draft(pub: dict) -> list[int]:
    """AI 初稿每行的寫法編號。"""
    return [s["now"] for s in pub["slots"]]


def program(pub: dict, sel: list[int]) -> list[str]:
    """按選的寫法拼出整段程序。"""
    out = list(pub["lines"])
    for s, j in zip(pub["slots"], sel):
        out[s["line"]] = s["opts"][j]
    return out


@lru_cache(maxsize=256)
def _out(src: tuple, case: str, chans: str, pins: tuple) -> dict:
    return mini_c.run(list(src), json.loads(case), json.loads(chans), list(pins))


def output(pub: dict, sel: list[int], case: dict) -> dict:
    """某個選法在一個用例上的輸出；判分要反覆和參考程序比，所以留緩存。"""
    return _out(tuple(program(pub, sel)), json.dumps(case), json.dumps(pub["chans"]), tuple(o["pin"] for o in pub["outs"]))


def same(pub: dict, sel: list[int], best: list[int], case: dict) -> bool:
    """兩份程序在一個用例上的輸出是否一致（允許差 0.5 秒）。"""
    a, b = output(pub, sel, case), output(pub, best, case)
    return all(sum(x != y for x, y in zip(a[p], b[p])) <= SLACK for p in a)


def catches(pub: dict, t: dict, s: int, case: dict) -> bool:
    """只留這一處錯時，這個用例能不能測出來。"""
    sel = list(t["best"])
    sel[s] = pub["slots"][s]["now"]
    return not same(pub, sel, t["best"], case)


def ref(pub: dict, t: dict) -> dict:
    """參考解（測試和走查用）：上板用例逐個錯誤挑第一條測得出來的，能共用就共用。"""
    if not pub["pick"]:
        return {"sel": t["best"], "tests": []}
    hit = {s: [c["id"] for c in pub["tests"] if catches(pub, t, s, c)] for s in t["bad"]}
    got: list[str] = []
    for s in sorted(hit, key=lambda x: len(hit[x])):
        if not set(hit[s]) & set(got):
            got.append(hit[s][0])
    return {"sel": t["best"], "tests": got}


def grade(pub: dict, t: dict, a: dict) -> dict:
    """逐項判分；a 為 clean() 的結果。每處錯都要改好、隱藏用例全過；前兩關多餘改動和上板用例最多一項不達標（第 2 關＝正式題）。"""
    sel, now = a["sel"], draft(pub)
    txt = lambda s, j: pub["slots"][s]["opts"][j].strip()  # noqa: E731
    checks = []

    def add(name, ok, msg, hard=False):
        checks.append({"name": name, "ok": bool(ok), "msg": msg, **({"hard": True} if hard else {})})

    for s in t["bad"]:
        n, why = pub["slots"][s]["line"] + 1, t["why"][s]
        ok = sel[s] in t["ok"][s]
        add(f"第 {n} 行", ok, "改好了" if ok else "这一行有问题，没有改" if sel[s] == now[s] else "看出来了，但换的写法也不对：" + why[sel[s]], True)
    broke = [s for s in range(len(sel)) if s not in t["bad"] and sel[s] not in t["ok"][s]]
    extra = [s for s in range(len(sel)) if s not in t["bad"] and sel[s] != now[s]]
    fail = [] if all(x in o for x, o in zip(sel, t["ok"])) else [c["name"] for c in t["hidden"] if not same(pub, sel, t["best"], c)]
    allok = not fail and not broke and all(sel[s] in t["ok"][s] for s in t["bad"])
    add("换一批数值再测", allok, f"{len(t['hidden'])} 个用例全部通过" if allok else f"{len(t['hidden'])} 个用例里有 {len(fail)} 个不通过：" + "、".join(fail) if fail else "还有写法不对的行", True)
    add("没问题的行没有乱动", not extra, "只改了该改的行" if not extra else "；".join(f"第 {pub['slots'][s]['line'] + 1} 行原来没问题" + ("，改完反而错了：" + t["why"][s][sel[s]] if s in broke else "，换的写法也对，但没必要改") for s in extra))
    case = {c["id"]: c for c in pub["tests"]}
    hits = {s: [i for i in a["tests"] if catches(pub, t, s, case[i])] for s in t["bad"]} if pub["pick"] else {}
    if pub["pick"]:
        lack = [s for s in t["bad"] if not hits[s]]
        add("上板用例", not lack, f"选的 {len(a['tests'])} 条能把原来的错都测出来" if not lack else "还没有选" if not a["tests"] else "、".join(f"第 {pub['slots'][s]['line'] + 1} 行" for s in lack) + "的错，选的用例测不出来")
    good = ref(pub, t) if pub["pick"] else {"tests": []}
    fw = {"name": pub["name"], "bugs": [{"line": pub["slots"][s]["line"] + 1, "ai": txt(s, now[s]), "you": txt(s, sel[s]), "best": txt(s, t["best"][s]), "ok": sel[s] in t["ok"][s], "why": t["why"][s][now[s]],
                                        "seen": [c["name"] for c in pub["tests"] if catches(pub, t, s, c)]} for s in t["bad"]],
          "extra": [{"line": pub["slots"][s]["line"] + 1, "ai": txt(s, now[s]), "you": txt(s, sel[s]), "bad": s in broke} for s in extra],
          "tests": [case[i]["name"] for i in a["tests"]], "best": [case[i]["name"] for i in good["tests"]]}
    n = sum(x["ok"] for x in checks)
    return {"passed": n >= len(checks) - (pub["level"] < 3) and all(x["ok"] for x in checks if x.get("hard")), "score": round(100 * n / len(checks)), "checks": checks, "aifw": fw}
