# 用途：M17-12b AI 固件把關（C1-1，2026-12-14）用的小型 C 解釋器：只認 sim_aifw 題庫裡用到的寫法（一行一句，if／else if／else、賦值、聲明、digitalWrite）。
#       按 32 位單片機（ESP32）的規則算：int 和 unsigned long 都是 32 位、會迴繞，整數相除去掉小數，存進 uint16_t／int16_t 會截斷。
#       代碼只來自題庫，作答只能選寫法編號，不會執行用戶輸入的文字。前端 utils/miniC.js 是同一套規則，改一邊要同時改另一邊。
from __future__ import annotations

import math
import re
from collections.abc import Callable

TICK = 100            # 每 100 毫秒跑一次 loop()
WARM = 5              # 上電後先跑 5 次，再跳到 t0（模擬已經運行了很久）
M32 = 1 << 32
INT, UINT, FLOAT = 0, 1, 2
TYPES = {"bool": INT, "int": INT, "int16_t": INT, "uint16_t": INT, "unsigned long": UINT, "float": FLOAT}
CONST = {"HIGH": 1, "LOW": 0, "true": 1, "false": 0}
_TOK = re.compile(r"\s*(\d+\.\d+|\d+|[A-Za-z_]\w*|\|\||&&|[=!<>]=|[-+*/<>!?:(),])")
_DECL = re.compile(r"^(unsigned long|uint16_t|int16_t|int|bool|float) (\w+) = (.+);$")
PREC = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4, "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6}


def wrap(kind: int, v):
    """把運算結果收進 32 位。"""
    return v if kind == FLOAT else v % M32 if kind == UINT else (v + (M32 >> 1)) % M32 - (M32 >> 1)


def store(typ: str, v):
    """存進變量：按變量類型轉換。"""
    if typ == "bool":
        return 1 if v else 0
    if typ == "float":
        return v
    v = math.trunc(v)
    if typ == "uint16_t":
        return v & 0xFFFF
    if typ == "int16_t":
        return ((v + 0x8000) & 0xFFFF) - 0x8000
    return wrap(TYPES[typ], v)


class _Expr:
    """表達式 → (類型, 求值函數)；類型在編譯時就定下來，和 C 一樣。"""

    def __init__(self, src: str, types: dict[str, str]):
        self.t, self.types, p = [], types, 0
        src = src.strip()
        while p < len(src):
            m = _TOK.match(src, p)
            if not m:
                raise ValueError(f"看不懂：{src[p:]}")
            self.t.append(m[1])
            p = m.end()
        self.i = 0

    def peek(self) -> str:
        return self.t[self.i] if self.i < len(self.t) else ""

    def take(self, want: str = "") -> str:
        x = self.peek()
        if want and x != want:
            raise ValueError(f"少了 {want}")
        self.i += 1
        return x

    def full(self) -> tuple[int, Callable]:
        c = self.binary(1)
        if self.peek() != "?":
            return c
        self.take()
        a = self.full()
        self.take(":")
        b = self.full()
        return max(a[0], b[0]), lambda s: a[1](s) if c[1](s) else b[1](s)

    def binary(self, lv: int) -> tuple[int, Callable]:
        a = self.unary()
        while PREC.get(self.peek(), 0) >= lv:
            op = self.take()
            a = self.join(op, a, self.binary(PREC[op] + 1))
        return a

    def unary(self) -> tuple[int, Callable]:
        x = self.take()
        if x == "!":
            f = self.unary()[1]
            return INT, lambda s: 0 if f(s) else 1
        if x == "-":
            k, f = self.unary()
            return k, lambda s: wrap(k, -f(s))
        if x == "(":
            e = self.full()
            self.take(")")
            return e
        if x[0].isdigit():
            v = float(x) if "." in x else int(x)
            return (FLOAT if "." in x else INT), lambda s: v
        if self.peek() == "(":
            self.take()
            pin = "" if self.peek() == ")" else self.take()
            self.take(")")
            if x == "millis":
                return UINT, lambda s: s["$now"]
            if x == "readTemp":
                return INT, lambda s: s["$in"]["TEMP"] & 0xFFFF
            if x in ("analogRead", "digitalRead"):
                return INT, lambda s: s["$in"][pin]
            raise ValueError(f"沒有這個函數：{x}")
        if x in CONST:
            v = CONST[x]
            return INT, lambda s: v
        return TYPES[self.types[x]], lambda s: s[x]

    @staticmethod
    def join(op: str, a, b) -> tuple[int, Callable]:
        k, f, g = max(a[0], b[0]), a[1], b[1]
        if op == "||":
            return INT, lambda s: 1 if f(s) or g(s) else 0
        if op == "&&":
            return INT, lambda s: 1 if f(s) and g(s) else 0
        w = lambda v: wrap(k, v)  # noqa: E731
        if op in ("+", "-", "*"):
            return k, {"+": lambda s: w(f(s) + g(s)), "-": lambda s: w(f(s) - g(s)), "*": lambda s: w(f(s) * g(s))}[op]
        if op == "/":
            return k, (lambda s: f(s) / g(s)) if k == FLOAT else (lambda s: _div(w(f(s)), w(g(s))))
        return INT, {"==": lambda s: int(w(f(s)) == w(g(s))), "!=": lambda s: int(w(f(s)) != w(g(s))), "<": lambda s: int(w(f(s)) < w(g(s))),
                     ">": lambda s: int(w(f(s)) > w(g(s))), "<=": lambda s: int(w(f(s)) <= w(g(s))), ">=": lambda s: int(w(f(s)) >= w(g(s)))}[op]


def _div(a: int, b: int) -> int:
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def compile_c(lines: list[str]) -> tuple[Callable, Callable]:
    """編譯整段程序：返回 (初始化全局變量, 跑一次 loop)。"""
    types: dict[str, str] = {}
    src = [x for x in (ln.split("//")[0].strip() for ln in lines) if x]
    top = src.index("void loop() {")
    expr = lambda t: _Expr(t, types).full()[1]  # noqa: E731

    def one(x: str) -> Callable:
        m = _DECL.match(x)
        if m:
            f = expr(m[3])
            types[m[2]] = m[1]
            return _set(m[2], m[1], f)
        m = re.match(r"^digitalWrite\((\w+), (.+)\);$", x)
        if m:
            f, pin = expr(m[2]), m[1]

            def out(s):
                s["$out"][pin] = 1 if f(s) else 0
            return out
        m = re.match(r"^(\w+) = (.+);$", x)
        return _set(m[1], types[m[1]], expr(m[2]))

    def block(i: int) -> tuple[list[Callable], int]:
        out = []
        while not src[i].startswith("}"):
            if not src[i].startswith("if ("):
                out.append(one(src[i]))
                i += 1
                continue
            arms, head = [], src[i]
            while True:
                m = re.match(r"^(?:\} else )?if \((.+)\) \{$", head)
                cond = expr(m[1]) if m else lambda s: 1
                body, i = block(i + 1)
                arms.append((cond, body))
                head = src[i]
                if head == "}":
                    break
            out.append(_branch(arms))
            i += 1
        return out, i

    init = [one(x) for x in src[:top]]
    body, _ = block(top + 1)

    def start(s):
        for f in init:
            f(s)

    def loop(s):
        for f in body:
            f(s)
    return start, loop


def _set(name: str, typ: str, f: Callable) -> Callable:
    def go(s):
        s[name] = store(typ, f(s))
    return go


def _branch(arms: list) -> Callable:
    def go(s):
        for cond, body in arms:
            if cond(s):
                for f in body:
                    f(s)
                return
    return go


def at(points: list, sec: float, step: bool) -> int:
    """輸入信號在某一刻的讀數：模擬量按折線，開關量保持到下一個點。"""
    last = points[0]
    for p in points:
        if p[0] > sec:
            if step:
                return last[1]
            return math.floor(last[1] + (p[1] - last[1]) * (sec - last[0]) / (p[0] - last[0]) + .5)
        last = p
    return last[1]


def run(lines: list[str], case: dict, chans: list[dict], outs: list[str]) -> dict[str, list[int]]:
    """把程序在一個用例上跑完：返回每個輸出引腳每次 loop 後的電平。"""
    start, loop = compile_c(lines)
    s: dict = {"$out": dict.fromkeys(outs, 0), "$now": 0, "$in": {}}
    start(s)
    n, got = round(case["sec"] * 1000 / TICK), {p: [] for p in outs}
    for k in range(-WARM, n):
        # 上電後先用開頭的讀數跑幾次，再跳到 t0；t0 為 0 的用例直接從上電開始
        if k < 0 and not case["t0"]:
            continue
        sec = max(k, 0) * TICK / 1000
        s["$now"] = ((k + WARM) * TICK if k < 0 else case["t0"] + k * TICK) % M32
        s["$in"] = {c["pin"]: at(case["in"][c["pin"]], sec, bool(c.get("sw"))) for c in chans}
        loop(s)
        if k >= 0:
            for p in outs:
                got[p].append(s["$out"][p])
    return got
