# 用途：M11-6（f）H3 原理圖找錯題的題圖生成器（純程序繪製，2026-12-07）。
#       10 個常見小電路場景（LED 指示、I²C、繼電器驅動、ADC 分壓、LDO、按鍵、UART、去耦、MOSFET 電機、ESP32 EN），
#       每個場景可乾淨繪製，或按指定故障「埋錯」繪製；錯誤位置由繪製坐標直接得出（相對 0–1 的標註框），
#       因此標準答案是機器確定的，不需要人工標註。元件值和部分參數按 seed 隨機，避免背答案。
#       圖內文字一律英文（國際通用的原理圖慣例），標註說明用繁體中文（用戶端轉簡體）。
from __future__ import annotations

import io
import random
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1000, 750
LW = 4  # 線寬
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
N_ITEMS = 10

# 原理圖找錯的 6 類錯誤（與 qbank.SCH_ERR 一致）
POLARITY, NO_LIMIT_R, SHORT, NO_PULL, BAD_VALUE, MISWIRE = (
    "極性接反", "缺限流電阻", "短路", "缺上下拉電阻", "參數不當", "漏接或錯接")
CATEGORIES = (POLARITY, NO_LIMIT_R, SHORT, NO_PULL, BAD_VALUE, MISWIRE)


def _font(size: int, bold: bool = False):
    try:
        return ImageFont.truetype(FONT_BOLD if bold else FONT_PATH, size)
    except OSError:  # 字體缺失時退回默認字體（只影響美觀）
        return ImageFont.load_default()


@dataclass
class Fault:
    """一處埋入的錯誤：類別、像素框 (x0,y0,x1,y1)、說明。"""
    category: str
    box: tuple[int, int, int, int]
    note: str


@dataclass
class Sheet:
    """一張原理圖畫布，封裝常用元件符號。"""
    img: Image.Image = field(default_factory=lambda: Image.new("RGB", (W, H), "white"))

    def __post_init__(self):
        self.d = ImageDraw.Draw(self.img)
        self.f = _font(26)
        self.fs = _font(22)

    # ---- 基本圖元 ----
    def wire(self, *pts):
        self.d.line(list(pts), fill="black", width=LW, joint="curve")

    def dot(self, x, y):
        self.d.ellipse((x - 8, y - 8, x + 8, y + 8), fill="black")

    def text(self, x, y, s, small=False, anchor="la", bold=False):
        self.d.text((x, y), s, fill="black", font=_font(26, True) if bold else (self.fs if small else self.f), anchor=anchor)

    def caption(self, s: str):
        """題注（電路條件）；render 時裁剪後畫在圖底，過長自動換行。"""
        self.cap = s

    def vcc(self, x, y, label):
        """電源符號：橫線在 (x,y)，引線向下 20。"""
        self.d.line((x - 26, y, x + 26, y), fill="black", width=LW)
        self.wire((x, y), (x, y + 20))
        self.text(x, y - 8, label, small=True, anchor="mb")

    def gnd(self, x, y):
        """地符號：引線從 (x,y) 向下 20 後三條橫線。"""
        self.wire((x, y), (x, y + 20))
        for i, hw in enumerate((26, 17, 8)):
            yy = y + 20 + i * 9
            self.d.line((x - hw, yy, x + hw, yy), fill="black", width=LW)

    # ---- 兩端元件（只支持水平或垂直，a→b） ----
    @staticmethod
    def _axis(a, b):
        (x1, y1), (x2, y2) = a, b
        return (x1 == x2), (x1 + x2) / 2, (y1 + y2) / 2

    def resistor(self, a, b, ref, val):
        vert, cx, cy = self._axis(a, b)
        L, T = 36, 14
        if vert:
            self.wire(a, (cx, cy - L)); self.wire((cx, cy + L), b)
            self.d.rectangle((cx - T, cy - L, cx + T, cy + L), outline="black", width=LW)
            self.text(cx + 24, cy - 14, ref, small=True); self.text(cx + 24, cy + 12, val, small=True)
            return (cx - T, cy - L, cx + T, cy + L)
        self.wire(a, (cx - L, cy)); self.wire((cx + L, cy), b)
        self.d.rectangle((cx - L, cy - T, cx + L, cy + T), outline="black", width=LW)
        self.text(cx, cy - 22, ref, small=True, anchor="mb"); self.text(cx, cy + 22, val, small=True, anchor="mt")
        return (cx - L, cy - T, cx + L, cy + T)

    def capacitor(self, a, b, ref, val, polar=False):
        """電容；polar=True 時 a 端為正極（標 +，負極板實心）。"""
        vert, cx, cy = self._axis(a, b)
        g, P = 8, 26
        if vert:
            sa = -1 if a[1] < b[1] else 1
            self.wire(a, (cx, cy + sa * g)); self.wire((cx, cy - sa * g), b)
            self.d.line((cx - P, cy + sa * g, cx + P, cy + sa * g), fill="black", width=LW)
            if polar:
                yb = cy - sa * g
                self.d.rectangle((cx - P, min(yb, yb - sa * 6), cx + P, max(yb, yb - sa * 6)), fill="black")
                self.text(cx - P - 14, cy + sa * (g + 18), "+", anchor="mm", bold=True)
            else:
                self.d.line((cx - P, cy - sa * g, cx + P, cy - sa * g), fill="black", width=LW)
            self.text(cx + 34, cy - 14, ref, small=True); self.text(cx + 34, cy + 12, val, small=True)
            return (cx - P, cy - 2 * g, cx + P, cy + 2 * g)
        sa = -1 if a[0] < b[0] else 1
        self.wire(a, (cx + sa * g, cy)); self.wire((cx - sa * g, cy), b)
        for s in (sa, -sa):
            self.d.line((cx + s * g, cy - P, cx + s * g, cy + P), fill="black", width=LW)
        self.text(cx, cy - P - 6, ref, small=True, anchor="mb"); self.text(cx, cy + P + 6, val, small=True, anchor="mt")
        return (cx - 2 * g, cy - P, cx + 2 * g, cy + P)

    def diode(self, anode, cathode, ref, led=False):
        """二極管／LED：三角形從陽極指向陰極，陰極端有橫杠。"""
        vert, cx, cy = self._axis(anode, cathode)
        S = 22
        if vert:
            s = 1 if cathode[1] > anode[1] else -1
            self.wire(anode, (cx, cy - s * S)); self.wire((cx, cy + s * S), cathode)
            tri = [(cx - S, cy - s * S), (cx + S, cy - s * S), (cx, cy + s * S)]
            bar = (cx - S, cy + s * S, cx + S, cy + s * S)
        else:
            s = 1 if cathode[0] > anode[0] else -1
            self.wire(anode, (cx - s * S, cy)); self.wire((cx + s * S, cy), cathode)
            tri = [(cx - s * S, cy - S), (cx - s * S, cy + S), (cx + s * S, cy)]
            bar = (cx + s * S, cy - S, cx + s * S, cy + S)
        self.d.polygon(tri, outline="black", width=LW)
        self.d.line(bar, fill="black", width=LW)
        if led:  # 兩支向外箭頭
            for k in (0, 14):
                x0, y0 = cx + 4 + k, cy - S - 4
                self.d.line((x0, y0, x0 + 14, y0 - 16), fill="black", width=3)
                self.d.polygon([(x0 + 16, y0 - 19), (x0 + 6, y0 - 15), (x0 + 13, y0 - 8)], fill="black")
        if vert:
            self.text(cx + 30, cy - 12, ref, small=True)
        else:
            self.text(cx, cy + S + 8, ref, small=True, anchor="mt")
        return (cx - S, cy - S, cx + S, cy + S)

    def ic(self, x, y, w, h, name, pins, name_mid=False):
        """IC 方框：pins=[(邊 L/R/T/B, 比例, 名稱)]；返回 {名稱: 引腳外端坐標}，引腳長 30。"""
        self.d.rectangle((x, y, x + w, y + h), outline="black", width=LW)
        if name_mid:
            self.text(x + w / 2, y + h / 2, name, anchor="mm", bold=True)
        else:
            self.text(x + w / 2, y + 10, name, anchor="mt", bold=True)
        out = {}
        for side, fr, nm in pins:
            if side in "LR":
                py = y + h * fr
                px = x if side == "L" else x + w
                ex = px - 30 if side == "L" else px + 30
                self.wire((px, py), (ex, py))
                self.text(px + (10 if side == "L" else -10), py, nm, small=True, anchor="lm" if side == "L" else "rm")
                out[nm] = (ex, py)
            else:
                px = x + w * fr
                py = y if side == "T" else y + h
                ey = py - 30 if side == "T" else py + 30
                self.wire((px, py), (px, ey))
                self.text(px, py + (10 if side == "T" else -10), nm, small=True, anchor="mt" if side == "T" else "mb")
                out[nm] = (px, ey)
        return out

    def npn(self, cx, cy, ref):
        """NPN 三極管；返回 B／C／E 外端坐標。"""
        self.d.ellipse((cx - 40, cy - 45, cx + 50, cy + 45), outline="black", width=LW)
        self.d.line((cx - 12, cy - 26, cx - 12, cy + 26), fill="black", width=LW + 1)
        self.wire((cx - 70, cy), (cx - 12, cy))
        self.wire((cx - 12, cy - 10), (cx + 20, cy - 32), (cx + 20, cy - 70))
        self.wire((cx - 12, cy + 10), (cx + 20, cy + 32), (cx + 20, cy + 70))
        self.d.polygon([(cx + 20, cy + 32), (cx + 4, cy + 30), (cx + 13, cy + 18)], fill="black")
        self.text(cx + 58, cy, ref, small=True, anchor="lm")
        return {"B": (cx - 70, cy), "C": (cx + 20, cy - 70), "E": (cx + 20, cy + 70)}

    def nmos(self, cx, cy, ref):
        """N 溝道 MOSFET（簡化符號）；返回 G／D／S 外端坐標。"""
        self.d.ellipse((cx - 40, cy - 45, cx + 50, cy + 45), outline="black", width=LW)
        self.wire((cx - 70, cy), (cx - 16, cy)); self.d.line((cx - 16, cy - 24, cx - 16, cy + 24), fill="black", width=LW)
        for yy in (-22, 0, 22):
            self.d.line((cx - 6, cy + yy - 9, cx - 6, cy + yy + 9), fill="black", width=LW)
        self.wire((cx - 6, cy - 22), (cx + 20, cy - 22), (cx + 20, cy - 70))
        self.wire((cx - 6, cy + 22), (cx + 20, cy + 22), (cx + 20, cy + 70))
        self.wire((cx - 6, cy), (cx + 20, cy), (cx + 20, cy + 22))
        self.d.polygon([(cx - 4, cy), (cx + 8, cy - 7), (cx + 8, cy + 7)], fill="black")
        self.text(cx + 58, cy, ref, small=True, anchor="lm")
        return {"G": (cx - 70, cy), "D": (cx + 20, cy - 70), "S": (cx + 20, cy + 70)}

    def coil(self, a, b, ref, label="M"):
        """繼電器線圈（方框）或電機（圓，label=M）。"""
        _, cx, cy = self._axis(a, b)
        if label == "M":
            self.wire(a, (cx, cy - 36)); self.wire((cx, cy + 36), b)
            self.d.ellipse((cx - 36, cy - 36, cx + 36, cy + 36), outline="black", width=LW)
            self.text(cx, cy, "M", anchor="mm", bold=True)
            self.text(cx - 50, cy, ref, small=True, anchor="rm")
            return (cx - 36, cy - 36, cx + 36, cy + 36)
        self.wire(a, (cx, cy - 40)); self.wire((cx, cy + 40), b)
        self.d.rectangle((cx - 22, cy - 40, cx + 22, cy + 40), outline="black", width=LW)
        self.d.line((cx - 22, cy + 40, cx + 22, cy - 40), fill="black", width=2)
        self.text(cx - 34, cy, ref, small=True, anchor="rm")
        return (cx - 22, cy - 40, cx + 22, cy + 40)

    def button(self, a, b, ref):
        """常開按鍵（垂直或水平）。"""
        vert, cx, cy = self._axis(a, b)
        if vert:
            self.wire(a, (cx, cy - 22)); self.wire((cx, cy + 22), b)
            for yy in (cy - 22, cy + 22):
                self.d.ellipse((cx - 5, yy - 5, cx + 5, yy + 5), outline="black", width=3)
            self.d.line((cx - 18, cy - 26, cx - 18, cy + 26), fill="black", width=LW)
            self.d.line((cx - 18, cy, cx - 36, cy), fill="black", width=3)
            self.text(cx + 16, cy, ref, small=True, anchor="lm")
            return (cx - 36, cy - 28, cx + 10, cy + 28)
        raise ValueError("按鍵只支持垂直")


def _pad(b, p=14):
    x0, y0, x1, y1 = b
    return (int(x0 - p), int(y0 - p), int(x1 + p), int(y1 + p))


# ---------------- 10 個場景 ----------------
# 每個場景：fn(sheet, rng, fault) → list[Fault]；FAULTS[場景] 列出可埋的故障。

def sc_led(s: Sheet, r: random.Random, fault):
    pins = s.ic(110, 230, 230, 220, "U1 MCU", [("R", .45, "PA5")])
    p = pins["PA5"]
    y = p[1]
    out = []
    if fault == "no_r":
        s.wire(p, (600, y)); out.append(Fault(NO_LIMIT_R, _pad((390, y - 20, 590, y + 20)),
                                              "GPIO 直接驅動 LED，沒有限流電阻，電流過大會損壞 GPIO 和 LED"))
    else:
        val = "10Ω" if fault == "bad_value" else r.choice(["330Ω", "470Ω", "680Ω", "1kΩ"])
        b = s.resistor(p, (600, y), "R1", val)
        if fault == "bad_value":
            out.append(Fault(BAD_VALUE, _pad(b, 22), "限流電阻 10Ω 太小：(3.3−2.0)/10≈130mA，遠超 GPIO 20mA 上限"))
    if fault == "reversed":
        b = s.diode((760, y), (600, y), "D1", led=True)
        out.append(Fault(POLARITY, _pad(b, 18), "LED 方向接反（陰極朝 GPIO、陽極接地），永遠不會亮"))
    else:
        s.diode((600, y), (760, y), "D1", led=True)
    s.wire((760, y), (860, y), (860, 470)); s.gnd(860, 470)
    s.caption("U1: 3.3 V logic, GPIO max 20 mA  ·  D1: red LED, Vf ≈ 2.0 V")
    return out


def sc_i2c(s: Sheet, r: random.Random, fault):
    m = s.ic(80, 220, 230, 300, "U1 MCU", [("R", .45, "SCL"), ("R", .65, "SDA"), ("R", .88, "GND")])
    u = s.ic(690, 220, 230, 300, "U2 SENSOR", [("L", .22, "VDD"), ("L", .45, "SCL"), ("L", .65, "SDA"), ("L", .88, "GND")])
    out = []
    if fault == "swap":
        s.wire(m["SCL"], (480, m["SCL"][1]), (540, u["SDA"][1]), u["SDA"])
        s.wire(m["SDA"], (480, m["SDA"][1]), (540, u["SCL"][1]), u["SCL"])
        out.append(Fault(MISWIRE, _pad((470, m["SCL"][1] - 10, 550, m["SDA"][1] + 10), 16),
                         "SCL 與 SDA 交叉接錯（MCU 的 SCL 接到傳感器 SDA）"))
    else:
        s.wire(m["SCL"], u["SCL"]); s.wire(m["SDA"], u["SDA"])
    s.wire(m["GND"], u["GND"]); s.wire((600, u["GND"][1]), (600, 570)); s.gnd(600, 570); s.dot(600, u["GND"][1])
    vx, vy = u["VDD"]
    if fault == "vdd_5v":
        s.wire((vx, vy), (630, vy), (630, 150)); s.vcc(630, 130, "+5V")
        out.append(Fault(BAD_VALUE, _pad((590, 95, 680, vy + 10)), "傳感器 VDD 只允許 1.8–3.6V，卻接到 +5V"))
    else:
        s.wire((vx, vy), (630, vy), (630, 150)); s.vcc(630, 130, "3V3")
    if fault == "no_pullup":
        out.append(Fault(NO_PULL, (300, 110, 690, m["SDA"][1] + 25),
                         "I²C 是開漏總線，SCL／SDA 都沒有上拉電阻（題注寫明兩端都沒有內部上拉）"))
    else:
        rv = r.choice(["4.7kΩ", "2.2kΩ", "10kΩ"])
        for x, net in ((400, "SCL"), (510, "SDA")):
            s.vcc(x, 130, "3V3")
            s.resistor((x, 150), (x, 260), "R" + ("2" if net == "SCL" else "3"), rv)
            s.text(x, 268, net, small=True, anchor="mt")
        s.text(400, m["SCL"][1] - 10, "SCL", small=True, anchor="mb")
        s.text(400, m["SDA"][1] - 10, "SDA", small=True, anchor="mb")
    s.caption("U2: VDD 1.8–3.6 V  ·  I²C open-drain, no internal pull-ups on either side")
    return out


def sc_relay(s: Sheet, r: random.Random, fault, motor=False):
    out = []
    vlab = "+12V" if motor else "+5V"
    s.vcc(650, 80, vlab)
    s.wire((650, 100), (650, 120))
    top, bot = 120, 300
    s.wire((650, top), (650, 140))
    cb = s.coil((650, 140), (650, 280), "M1" if motor else "K1", "M" if motor else "K")
    s.wire((650, 280), (650, bot))
    if fault == "no_diode":
        out.append(Fault(MISWIRE, _pad((cb[0], top, 800, bot), 10),
                         ("電機" if motor else "繼電器線圈") + "兩端缺續流二極管，關斷時反電動勢會擊穿驅動管"))
    else:
        s.wire((650, top), (790, top)); s.wire((650, bot), (790, bot)); s.dot(650, top); s.dot(650, bot)
        if fault == "diode_rev":
            b = s.diode((790, top), (790, bot), "D1")
            out.append(Fault(POLARITY, _pad(b, 18), "續流二極管方向接反：導通時把電源經二極管直接短到地"))
        else:
            s.diode((790, bot), (790, top), "D1")
    q = s.nmos(630, 390, "Q1") if motor else s.npn(630, 390, "Q1")
    up, dn, ctl = (q["D"], q["S"], q["G"]) if motor else (q["C"], q["E"], q["B"])
    s.wire((650, bot), up)
    s.wire(dn, (650, 490)); s.gnd(650, 490)
    pins = s.ic(90, 300, 220, 180, "U1 MCU", [("R", .5, "GPIO")])
    p = pins["GPIO"]
    if not motor and fault == "no_rb":
        s.wire(p, ctl); out.append(Fault(NO_LIMIT_R, _pad((360, ctl[1] - 20, ctl[0], ctl[1] + 20)),
                                         "三極管基極沒有限流電阻，GPIO 直接灌入基極電流過大"))
    else:
        s.resistor(p, (500, ctl[1]), "R1", ("100Ω" if motor else r.choice(["1kΩ", "2.2kΩ", "4.7kΩ"])))
        s.wire((500, ctl[1]), ctl)
    if motor:
        if fault == "no_pulldown":
            out.append(Fault(NO_PULL, _pad((480, ctl[1] - 10, 560, 560)),
                             "柵極沒有下拉電阻，MCU 上電／復位時 GPIO 為高阻，MOSFET 柵極懸空可能誤導通"))
        else:
            s.dot(520, ctl[1]); s.resistor((520, ctl[1]), (520, 530), "R2", "100kΩ"); s.gnd(520, 530)
        s.caption("Q1: logic-level N-MOSFET  ·  M1: 12 V DC motor, 1 A  ·  GPIO is high-Z during reset")
    else:
        s.caption("U1: 3.3 V GPIO, max 20 mA  ·  K1: 5 V relay coil, 70 mA  ·  Q1: NPN, hFE ≥ 100")
    return out


def sc_motor(s, r, fault):
    return sc_relay(s, r, fault, motor=True)


def sc_divider(s: Sheet, r: random.Random, fault):
    out = []
    s.vcc(560, 90, "VBAT")
    if fault == "ratio":
        r1, r2 = r.choice([("10kΩ", "10kΩ"), ("22kΩ", "47kΩ"), ("10kΩ", "22kΩ")])
    else:
        r1, r2 = r.choice([("100kΩ", "22kΩ"), ("47kΩ", "10kΩ"), ("68kΩ", "15kΩ")])
    b1 = s.resistor((560, 110), (560, 300), "R1", r1)
    s.dot(560, 300)
    if fault == "no_gnd":
        b2 = s.resistor((560, 300), (560, 470), "R2", r2)
        out.append(Fault(MISWIRE, _pad((520, 430, 620, 520)), "R2 下端懸空沒有接地，分壓不成立，ADC 直接看到電池電壓"))
    else:
        b2 = s.resistor((560, 300), (560, 490), "R2", r2); s.gnd(560, 490)
    if fault == "ratio":
        out.append(Fault(BAD_VALUE, _pad((b1[0], b1[1], b1[2] + 110, b2[3]), 12),
                         f"分壓比錯：{r1}/{r2} 時 12.6V 分出遠高於 3.3V，超出 ADC 量程"))
    pins = s.ic(110, 220, 230, 160, "U1 MCU", [("R", .5, "ADC0")])
    s.wire(pins["ADC0"], (560, 300))
    s.caption("VBAT: 3S Li-ion, up to 12.6 V  ·  U1 ADC input range 0–3.3 V")
    return out


def sc_ldo(s: Sheet, r: random.Random, fault):
    out = []
    u = s.ic(430, 230, 200, 170, "U1 LDO", [("L", .28, "VIN"), ("L", .75, "EN"), ("R", .28, "VOUT"), ("B", .5, "GND")])
    y = u["VIN"][1]
    s.vcc(170, 160, "+12V"); s.wire((170, 180), (170, y), u["VIN"])
    c1v = "6.3V" if fault == "cap_voltage" else r.choice(["25V", "35V"])
    s.dot(260, y)
    b = s.capacitor((260, y), (260, 470), "C1", "10µF " + c1v); s.gnd(260, 470)
    if fault == "cap_voltage":
        out.append(Fault(BAD_VALUE, _pad((b[0], b[1], b[2] + 120, b[3]), 14), "輸入電容耐壓 6.3V 低於 12V 輸入，會擊穿"))
    if fault == "en_float":
        out.append(Fault(MISWIRE, _pad((u["EN"][0] - 30, u["EN"][1] - 22, u["EN"][0] + 80, u["EN"][1] + 22)),
                         "EN 腳懸空（題注：高有效、無內部上拉），LDO 可能不啟動"))
    else:
        s.wire(u["EN"], (350, u["EN"][1]), (350, y)); s.dot(350, y)
    s.gnd(u["GND"][0], u["GND"][1])
    vo = u["VOUT"]
    s.wire(vo, (880, y)); s.text(890, y, "3V3", anchor="lm", bold=True); s.dot(780, y)
    if fault == "cap_rev":
        b = s.capacitor((780, 470), (780, y), "C2", "22µF 10V", polar=True)
        out.append(Fault(POLARITY, _pad(b, 22), "電解電容 C2 正極接地、負極接 3V3，極性接反"))
    else:
        s.capacitor((780, y), (780, 470), "C2", "22µF 10V", polar=True)
    s.gnd(780, 470)
    s.caption("U1: 3.3 V LDO, VIN max 16 V, EN active-high, no internal pull  ·  C2: aluminium electrolytic")
    return out


def sc_button(s: Sheet, r: random.Random, fault):
    out = []
    pins = s.ic(110, 240, 230, 200, "U1 MCU", [("R", .45, "PB0")])
    p = pins["PB0"]
    y = p[1]
    s.wire(p, (720, y)); s.dot(520, y)
    if fault == "short":
        s.vcc(520, 120, "3V3"); s.wire((520, 140), (520, y))
        out.append(Fault(SHORT, _pad((480, 120, 560, y + 10)),
                         "上拉電阻被導線代替：PB0 直接接 3V3，按下按鍵即把 3V3 對地短路"))
    elif fault == "no_pull":
        out.append(Fault(NO_PULL, _pad((p[0] - 10, 120, 570, y + 20)), "沒有上拉電阻（內部上拉已關），按鍵鬆開時 PB0 懸空"))
    else:
        s.vcc(520, 120, "3V3"); s.resistor((520, 140), (520, y), "R1", r.choice(["10kΩ", "4.7kΩ", "47kΩ"]))
    s.button((720, y), (720, 500), "SW1"); s.gnd(720, 500)
    s.caption("PB0: digital input, internal pull-up disabled  ·  3V3 rail")
    return out


def sc_uart(s: Sheet, r: random.Random, fault):
    out = []
    m = s.ic(90, 220, 230, 260, "U1 MCU", [("R", .3, "TX"), ("R", .55, "RX"), ("R", .85, "GND")])
    order = [("L", .3, "TXD"), ("L", .55, "RXD")] if fault == "straight" else [("L", .3, "RXD"), ("L", .55, "TXD")]
    u = s.ic(680, 220, 240, 260, "U2 USB-UART", order + [("L", .85, "GND")])
    s.wire(m["TX"], (650, m["TX"][1])); s.wire(m["RX"], (650, m["RX"][1]))
    if fault == "straight":
        out.append(Fault(MISWIRE, _pad((360, m["TX"][1] - 20, 760, m["RX"][1] + 20), 6),
                         "TX 接 TXD、RX 接 RXD：串口需要交叉連接（TX→RXD、RX→TXD）"))
    if fault == "no_gnd":
        out.append(Fault(MISWIRE, _pad((350, m["GND"][1] - 25, 660, m["GND"][1] + 25), 6),
                         "兩塊板之間沒有共地（U2 由 USB 單獨供電），串口電平沒有參考"))
    else:
        s.wire(m["GND"], (650, m["GND"][1])); s.dot(500, m["GND"][1]); s.wire((500, m["GND"][1]), (500, 600)); s.gnd(500, 600)
    s.caption("U2: USB-UART bridge, 3.3 V I/O, powered separately from USB")
    return out


def sc_decouple(s: Sheet, r: random.Random, fault):
    out = []
    u = s.ic(330, 230, 320, 220, "U1 MCU", [("T", .3, "VDD"), ("T", .7, "VDDA"), ("B", .5, "VSS")],
             name_mid=True)
    ry = 130
    s.vcc(250, 90, "3V3"); s.wire((250, 110), (250, ry), (850, ry))
    for k in ("VDD", "VDDA"):
        s.wire(u[k], (u[k][0], ry)); s.dot(u[k][0], ry)
    s.dot(720, ry)
    s.capacitor((720, ry), (720, 330), "C1", "100nF"); s.gnd(720, 330)
    if fault == "short":
        s.wire((850, ry), (850, 330)); s.gnd(850, 330)
        out.append(Fault(SHORT, _pad((800, ry - 10, 900, 360)), "C2 位置被畫成導線，3V3 直接對地短路"))
    else:
        s.capacitor((850, ry), (850, 330), "C2", r.choice(["100nF", "1µF"])); s.gnd(850, 330)
    vs = u["VSS"]
    if fault == "vss_float":
        out.append(Fault(MISWIRE, _pad((vs[0] - 40, vs[1] - 40, vs[0] + 40, vs[1] + 30)), "MCU 的 VSS（地）腳沒有接地"))
    else:
        s.gnd(vs[0], vs[1])
    s.caption("U1: 3.3 V MCU  ·  3V3 rail from on-board regulator")
    return out


def sc_esp_en(s: Sheet, r: random.Random, fault):
    out = []
    u = s.ic(110, 240, 250, 220, "U1 ESP32", [("R", .3, "EN"), ("R", .8, "GND")])
    e = u["EN"]
    s.wire(e, (600, e[1])); s.dot(600, e[1])
    if fault == "no_pullup":
        out.append(Fault(NO_PULL, _pad((e[0] - 10, 110, 640, e[1] + 20)), "EN（CHIP_PU）沒有上拉電阻，芯片始終處於復位不啟動"))
    else:
        s.vcc(600, 110, "3V3"); s.resistor((600, 130), (600, e[1]), "R1", r.choice(["10kΩ", "12kΩ"]))
    s.capacitor((600, e[1]), (600, 470), "C1", "1µF"); s.gnd(600, 470)
    g = u["GND"]; s.wire(g, (420, g[1]), (420, 520)); s.gnd(420, 520)
    s.caption("EN (CHIP_PU) must be driven high to run; no internal pull-up  ·  RC reset delay")
    return out


SCENES = {
    "led": (sc_led, ("no_r", "reversed", "bad_value"), "GPIO 驅動 LED 指示燈"),
    "i2c": (sc_i2c, ("no_pullup", "swap", "vdd_5v"), "I²C 傳感器連接"),
    "relay": (sc_relay, ("diode_rev", "no_rb", "no_diode"), "三極管驅動繼電器"),
    "motor": (sc_motor, ("diode_rev", "no_pulldown", "no_diode"), "MOSFET 驅動直流電機"),
    "divider": (sc_divider, ("ratio", "no_gnd"), "電池電壓分壓到 ADC"),
    "ldo": (sc_ldo, ("cap_rev", "en_float", "cap_voltage"), "LDO 穩壓 12V→3.3V"),
    "button": (sc_button, ("short", "no_pull"), "按鍵輸入"),
    "uart": (sc_uart, ("straight", "no_gnd"), "MCU 與 USB 串口模塊"),
    "decouple": (sc_decouple, ("short", "vss_float"), "MCU 電源去耦"),
    "esp_en": (sc_esp_en, ("no_pullup",), "ESP32 EN 復位電路"),
}


def render(scene: str, fault: str | None, seed: int) -> tuple[bytes, list[dict]]:
    """畫一張原理圖：返回（JPEG 字節, 標註列表 [{id, category, box 相對 [x,y,w,h], note}]）。"""
    fn, faults, _ = SCENES[scene]
    if fault is not None and fault not in faults:
        raise ValueError(f"場景 {scene} 沒有故障 {fault}")
    s = Sheet()
    fl = fn(s, random.Random(seed), fault)
    if (fault is None) != (not fl):
        raise AssertionError("故障與標註不一致")
    img, dy = _finish(s, [f.box for f in fl])
    w, h = img.size
    anns = []
    for i, f in enumerate(fl, 1):
        x0, y0 = max(0, f.box[0]), max(0, f.box[1] - dy)
        x1, y1 = min(w, f.box[2]), min(h, f.box[3] - dy)
        anns.append({"id": f"e{i}", "category": f.category, "note": f.note,
                     "box": [round(x0 / w, 4), round(y0 / h, 4), round((x1 - x0) / w, 4), round((y1 - y0) / h, 4)]})
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue(), anns


def _wrap(d: ImageDraw.ImageDraw, text: str, font, maxw: int) -> list[str]:
    """按「 · 」分段貪心換行。"""
    lines, cur = [], ""
    for part in text.split("  ·  "):
        t = part if not cur else cur + "  ·  " + part
        if cur and d.textlength(t, font=font) > maxw:
            lines.append(cur)
            cur = part
        else:
            cur = t
    return lines + ([cur] if cur else [])


def _finish(s: Sheet, boxes) -> tuple[Image.Image, int]:
    """上下裁掉空白（寬度不變，錯誤框一併保留），底部加題注；返回（圖, 上方裁掉的像素）。"""
    from PIL import ImageOps

    bb = ImageOps.invert(s.img.convert("L")).getbbox() or (0, 0, W, H)
    top = min([bb[1]] + [b[1] for b in boxes]) - 36
    bot = max([bb[3]] + [b[3] for b in boxes]) + 36
    top, bot = max(0, top), min(H, bot)
    body = s.img.crop((0, top, W, bot))
    lines = _wrap(s.d, getattr(s, "cap", ""), s.fs, W - 48)
    ch = 24 + 32 * len(lines) if lines else 0
    out = Image.new("RGB", (W, body.height + ch), "white")
    out.paste(body, (0, 0))
    if lines:
        d = ImageDraw.Draw(out)
        d.rectangle((0, body.height, W, body.height + ch), fill="#f2f2f2")
        for i, ln in enumerate(lines):
            d.text((24, body.height + 12 + 32 * i), ln, fill="#222", font=s.fs)
    return out, top


def plan(seed: int) -> list[dict]:
    """按 seed 安排 10 項：10 個場景打亂，2–3 項乾淨，其餘各埋 1 處錯誤。返回 [{no, scene, fault, seed}]。"""
    r = random.Random(seed)
    scenes = list(SCENES)
    r.shuffle(scenes)
    clean = set(r.sample(range(N_ITEMS), r.choice([2, 3])))
    out = []
    for i, sc in enumerate(scenes[:N_ITEMS]):
        out.append({"no": i + 1, "scene": sc, "fault": None if i in clean else r.choice(SCENES[sc][1]),
                    "seed": r.randrange(1 << 30)})
    return out


def write_set(seed: int, out_dir: Path) -> list[dict]:
    """生成一整套 10 張題圖到 out_dir/NN.jpg；返回 [{no, scene, fault, file, anns, title}]。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    res = []
    for it in plan(seed):
        data, anns = render(it["scene"], it["fault"], it["seed"])
        p = out_dir / f"{it['no']:02d}.jpg"
        p.write_bytes(data)
        res.append(it | {"file": p.name, "anns": anns, "title": SCENES[it["scene"]][2]})
    return res
