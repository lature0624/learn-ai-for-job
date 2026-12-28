# 用途：M19-10 路線 C 協作題第二批和 M19-9 的 B1-4（2026-12-29）。
#   C0-3 button「让一个按键听话」：長按時間、切換次序、長按做什麼 → 讓 AI 改按鍵燈程序；在 code_box 沙箱裡試跑和判分。
#   C0-4 case「给电路板配个外壳」：電池、壁厚、空隙 → 外殼尺寸和接口開孔；平台畫正面和俯視給用戶驗收。
#   B1-4 clip「挑出镜头能用的一段」：要幾秒、多讓幾幀、輕微閃爍算不算 → 每條鏡頭截哪一段、哪些重做；平台畫時間條。
#   每題三段同 bank.py；三個關鍵問題換任何一個，成果都不同（出題時檢查）。產品、人物和數據全部虛構；程序判分，不調用模型。
from __future__ import annotations

import random

from . import code_box
from .bank_c import TRAP
from .bank_g import ck, csv, diff, fault, unique
from .bank_util import NO, _num, _opts, mix

# ================ C0-3：讓一個按鍵聽話 ================

CODE_MAX = 8000
STILL = 30      # 按住不到這麼多毫秒算碰到或抖動
BTN_FLIP = {"long": (800, 1500), "seq": ("up", "down"), "hold": ("off", "max")}
SEQ = {"up": ["关", "弱光", "强光"], "down": ["关", "强光", "弱光"]}
ORIG = '''"""按键灯：一个按键控制一盏灯。"""

PWM = {"关": 0, "弱光": 51, "强光": 204}


def duty(lamp):
    """灯的状态换成亮度数值。"""
    return PWM[lamp]


def battery_text(volt):
    """电量提示。"""
    return "请充电" if volt < 3.3 else "电量正常"


def play(presses):
    """presses 是每次按住了多少毫秒，例如 [200, 1800]。返回每次按完后灯的状态，用「、」连成一句。"""
    out, lamp = [], "关"
    for ms in presses:
        lamp = "弱光" if lamp == "关" else "关"
        out.append(lamp)
    return "、".join(out)
'''


def _play(presses: list, rule: dict) -> str:
    """參考算法：太短的不理；到了長按時間按長按處理，否則換到下一個。"""
    seq, lamp, out = SEQ[rule["seq"]], "关", []
    for ms in presses:
        if ms >= STILL:
            lamp = {"off": "关", "max": "强光"}[rule["hold"]] if ms >= rule["long"] else seq[(seq.index(lamp) + 1) % 3]
            out.append(lamp)
    return "、".join(out)


def _runs(rng: random.Random, n: int) -> list:
    """每組按幾次；含碰一下、剛好在門檻上、門檻前一點，以及兩個長按時間之間的。"""
    ms = {"short": lambda: rng.randint(90, 700), "touch": lambda: rng.randint(4, STILL - 1), "mid": lambda: rng.randint(900, 1400), "long": lambda: rng.randint(1600, 2600),
          "edge": lambda: rng.choice([STILL, 799, 800, 1499, 1500])}
    fix = [["short"] * 3, ["short", "touch", "short"], ["short", "long", "short"], ["mid", "short"], ["short", "mid", "short"], ["touch", "long", "edge"]]
    return [[ms[k]() for k in (fix[i] if i < 6 else [*rng.choices(list(ms), k=rng.randint(2, 4)), "short"])] for i in range(n)]


def _fix(rule: dict) -> str:
    head = ORIG[:ORIG.index('    out, lamp = [], "关"')]
    return head + f'''    seq = {SEQ[rule["seq"]]!r}
    out, lamp = [], "关"
    for ms in presses:
        if ms < {STILL}:
            continue
        if ms >= {rule["long"]}:
            lamp = "{'关' if rule['hold'] == 'off' else '强光'}"
        else:
            lamp = seq[(seq.index(lamp) + 1) % 3]
        out.append(lamp)
    return "、".join(out)
'''


def _say(x: list) -> str:
    return "，".join(f"按 {ms} 毫秒" for ms in x)


def button(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in BTN_FLIP.items()}
    while True:
        show, hide = _runs(rng, 6), _runs(rng, 14)
        if all(unique(lambda r: [_play(e, r) for e in x], rule, BTN_FLIP) for x in (show, hide)):
            break
    n, h = rng.choice([3, 4, 5]), rng.choice([24, 36, 48])
    win, doc = fault(rng, {"few": f"试用：装在 {n} 块板上，各跑了 {h} 小时，都正常。", "back": "旧程序：留着一份，出问题几分钟就能换回去。", "ver": "版本：开机会显示版本号，和文件名一样。"},
                     {"few": "试用：在自己桌上的 1 块板试了 5 分钟，正常。", "back": "旧程序：已经删掉，换不回去了。", "ver": "版本：没有写版本号，分不清哪些板更新过。"})
    why = {"go": "试用够久、能换回旧程序、也分得清版本，可以发给客人。", "few": "只试了 1 块板、5 分钟，说明不了问题。", "back": "旧程序删了，出问题时换不回去。", "ver": "没有版本号，出问题时不知道哪些板更新过。"}[win]
    touch = sum(ms < STILL for x in show for ms in x)
    longest = max(max(x) for x in show)
    review, ok = mix(rng, [
        (f"试按记录里，不到 30 毫秒的一共 {touch} 次。", f"试按记录里，不到 30 毫秒的一共 {touch + rng.choice([-1, 1])} 次。"),
        (f"试按记录里，按得最久的一次是 {longest} 毫秒。", f"试按记录里，按得最久的一次是 {longest + 300} 毫秒。"),
        ("原来的程序不管按多久，都当成短按。", "原来的程序已经会分长按和短按。"),
        (f"按住不到 {STILL} 毫秒，多半是抖动或不小心碰到，不算按。", "按住 5 毫秒，也要当成一次短按。"),
        ("电量提示和这次的改动无关，不能动。", "电量提示可以顺手一起改掉。"),
        ("试跑都对了，还要装到真的板子上按一按。", "试跑都对了，就不用在真的板子上试了。"),
        ("弱光的亮度数值是 51，强光是 204。", "弱光的亮度数值是 204，强光是 51。")])
    ask = [{"id": "long", "q": "按住多久算长按？"}, {"id": "seq", "q": "短按时，灯按什么次序切换？"}, {"id": "hold", "q": "长按时灯要怎样？"},
           {"id": "chip", "q": "用哪种开发板？"}, {"id": "ai", "q": "想让我用哪个 AI？"}, {"id": "shell", "q": "灯罩是什么颜色？"}, {"id": "name", "q": "程序叫什么名字？"}]
    replies = {"long": {800: "800 毫秒，刚好 800 也算。客人没耐心。", 1500: "1500 毫秒，刚好 1500 也算。免得不小心按到。"}[rule["long"]],
               "seq": {"up": "先弱光，再强光，再关，一直这样转。", "down": "先强光，再弱光，再关，一直这样转。"}[rule["seq"]],
               "hold": {"off": "不管现在是什么状态，长按就关灯。", "max": "不管现在是什么状态，长按就直接到强光。"}[rule["hold"]], "chip": NO, "ai": NO, "shell": NO, "name": NO}
    pub = {"title": "让一个按键听话", "who": "露营灯店主", "brief": "这盏灯只有一个按键。现在不小心碰到也会亮，也没有长按。你让 AI 把程序改好，别的功能不要动。",
           "ask": _opts(rng, ask), "cases": [[x] for x in show], "files": {
               "按键灯.py": ORIG, "试按记录.csv": csv("第几组,每次按住的毫秒数", [(i, " ".join(map(str, x))) for i, x in enumerate(show, 1)]),
               "说明.md": f"# 说明\n\n- 程序是用 Python 写的。只改 play 这一个函数，PWM、duty、battery_text 都不能动；可以加新的函数。\n- presses 是每次按住了多少毫秒，由另一段程序量好了，不用改。每组都从关灯开始。\n- 按住不到 {STILL} 毫秒的，是抖动或不小心碰到，当作没按，灯不变，也不写进结果；刚好 {STILL} 毫秒算按了。\n"
                         "- 不到长按的时间算短按，按次序换到下一个状态；到了，按长按处理。\n- 灯只有三种状态：关、弱光、强光。\n"
                         "- play 返回一句文字：每次按完后灯的状态，用「、」连起来，例如「弱光、关」。一次都没按到，返回空文字。长按之后状态没变，也要写进去。\n"
                         "- 交上来以后，平台会用试按记录跑一遍给人看；交卷时换一批动作再跑，不要把结果写死。\n- 「同事的更新记录」由人来看。\n- 数据是虚构的。",
               "同事的更新记录.md": "# 同事给另一款灯更新程序的记录\n\n" + "\n".join(f"- {x}" for x in doc.values()) + "\n\n要求：至少在 3 块板上各跑 24 小时；旧程序要留着，能换回去；要看得出每块板是哪个版本。"},
           "fields": [{"id": "code", "name": "改好以后「按键灯.py」整个文件的代码，不要只写改动的部分", "type": "string"}], "example": {"code": "改好以后整个文件的代码"}, "review": review,
           "decide": {"q": "看过「同事的更新记录」，那个程序能发给客人吗？", "opts": [{"id": "go", "name": "能发"}, {"id": "few", "name": "不能，先多试几块板"}, {"id": "back", "name": "不能，先留好旧程序"}, {"id": "ver", "name": "不能，先写上版本号"}]}}
    return pub, {"must": list(BTN_FLIP), "replies": replies, "rule": rule, "cases": [show, hide], "result": {"code": _fix(rule)}, "review": ok, "decide": win, "why": {"decide": why}}


def button_bad(pub: dict, r: dict) -> str:
    s = r.get("code")
    if not isinstance(s, str) or not s.strip() or len(s) > CODE_MAX:
        return f"code 要是整个文件的代码，不超过 {CODE_MAX} 个字符"
    err = code_box.run(ORIG, s, "play", pub["cases"])["err"]
    return f"代码运行不了。{err}" if err else ""


def _lamp(x: dict) -> str:
    return f"出错了（{x['e']}）" if "e" in x else "没有结果" if x["v"] is None else str(x["v"]) or "灯没有变"


def button_run(pub: dict, r: dict) -> dict:
    x = code_box.run(ORIG, r["code"], "play", pub["cases"])
    return {"cols": ["第几组", "结果"], "rows": [*([f"第 {i} 组", f"{_say(c[0])} → {_lamp(o)}"] for i, (c, o) in enumerate(zip(pub["cases"], x["out"]), 1)), ["改动的地方", "、".join(x["scope"]) or "没有"]]}


def button_checks(t: dict, r: dict) -> list:
    out = []
    for name, cases in zip(("试按记录都对", "换一批动作也对"), t["cases"]):
        x = code_box.run(ORIG, r["code"], "play", [[e] for e in cases])
        bad = next(((_say(e), o, w) for e, o in zip(cases, x["out"]) if o.get("v") != (w := _play(e, t["rule"]))), None)
        out.append(ck(name, not bad and not x["err"], x["err"] or (f"「{bad[0]}」应为：{bad[2] or '灯没有变'}；程序给出：{_lamp(bad[1])}" if bad else "每组都对")))
    more = [k for k in x["scope"] if k != "play"]
    return [*out, ck("没动别的地方", not more and not x["err"], x["err"] or ("不该动的也改了：" + "、".join(more) if more else "只改了 play"))]


# ================ C0-4：給電路板配個外殼 ================

CASE_FLIP = {"cell": ("薄电池", "厚电池"), "wall": (1.6, 2.0, 2.4), "gap": (.3, .5)}


def _case(d: dict, rule: dict) -> dict:
    """d＝{l, w, pcb, foot, parts:[(名稱, 高, 狀態)], ports:[(名稱, 左距, 寬, 高, 狀態)]}；全用毫米。"""
    wall, gap = rule["wall"], rule["gap"]
    tall = max(h for n, h, st in d["parts"] if st == "装" and n not in CASE_FLIP["cell"] or n == rule["cell"])
    r1 = lambda x: round(x + 1e-9, 1)  # noqa: E731
    base = wall + d["foot"] + d["pcb"]
    return {"size": {"长": r1(d["l"] + 2 * (gap + wall)), "宽": r1(d["w"] + 2 * (gap + wall)), "高": r1(base + tall + gap + wall)},
            "holes": {n: {"x": r1(wall + gap + x - gap), "z": r1(base - gap), "w": r1(w + 2 * gap), "h": r1(h + 2 * gap)} for n, x, w, h, st in d["ports"] if st == "装"}}


def case(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in CASE_FLIP.items()}
    while True:
        thin = rng.randint(80, 100) / 10
        parts = [("屏幕", rng.randint(30, 45) / 10, "装"), ("按键", rng.randint(40, 60) / 10, "装"), ("插座", rng.randint(55, 72) / 10, "装"), ("薄电池", thin, "看客户"), ("厚电池", thin + rng.randint(20, 45) / 10, "看客户"), ("调试插针", 18.5, "不装")]
        ports = [("充电口", rng.randint(6, 12), 9.0, 3.2, "装"), ("开关", rng.randint(24, 30), 7.5, 3.6, "装"), ("耳机孔", rng.randint(40, 44), 6.0, 5.0, "不装")]
        d = {"l": rng.randint(56, 80), "w": rng.randint(32, 48), "pcb": rng.choice([1.0, 1.2, 1.6]), "foot": rng.choice([2.0, 2.5, 3.0]), "parts": parts, "ports": ports}
        if unique(lambda r: _case(d, r), rule, CASE_FLIP):
            break
    res = _case(d, rule)
    rows = _opts(rng, parts)
    j = rng.randrange(6)
    big = rng.randint(24, 28) * 10
    win, doc = fault(rng, {"fit": "试装：先打了一个，充电线插得进，盖子合得上。", "size": f"大小：最长 {rng.randint(12, 18) * 10} 毫米，打印机最大能打 220 毫米。", "heat": "材料：放在车里用，选了耐热 100 度的材料。"},
                     {"fit": "试装：先打了一个，充电线插不进，想着客人用力就行。", "size": f"大小：最长 {big} 毫米，打印机最大能打 220 毫米。", "heat": "材料：放在车里用，选了 60 度就会变软的材料。"})
    why = {"go": "试装过、放得下、材料耐热，可以批量打印。", "fit": "充电线插不进，要先改开孔再打。", "size": f"最长 {big} 毫米，超过打印机的 220 毫米，打不出来。", "heat": "夏天车里能到 70 度，60 度变软的材料会变形。"}[win]
    p1, p2 = rng.sample(parts[:3], 2)
    review, ok = mix(rng, [
        (f"{p1[0]}高 {p1[1]:g} 毫米。", f"{p1[0]}高 {p1[1] + 1.5:g} 毫米。"),
        (f"电路板长 {d['l']} 毫米、宽 {d['w']} 毫米。", f"电路板长 {d['l'] + 4} 毫米、宽 {d['w']} 毫米。"),
        ("调试插针最高，但是不装，不用给它留高度。", "调试插针最高，外壳要按它来定高度。"),
        ("耳机孔不装，不用开孔。", "耳机孔也要先开好，以后可能用得上。"),
        ("开孔要比接口大一点，线才插得进。", "开孔和接口一样大最好，一定插得进。"),
        ("外壳长度要算两边的壁，不是一边。", "外壳长度只要加一边的壁厚。"),
        ("先打一个试装，合适了再多打。", "尺寸算对了，不用试装，可以直接打一百个。")])
    ask = [{"id": "cell", "q": "装薄电池还是厚电池？"}, {"id": "wall", "q": "外壳的壁要多厚？"}, {"id": "gap", "q": "零件和外壳之间留多少空隙？"},
           {"id": "color", "q": "外壳是什么颜色？"}, {"id": "ai", "q": "想让我用哪个 AI？"}, {"id": "logo", "q": "要不要刻字？"}, {"id": "bag", "q": "用什么袋子包装？"}]
    replies = {"cell": {"薄电池": "薄电池，拿着轻一点。", "厚电池": "厚电池，用得久一点。"}[rule["cell"]], "wall": f"{rule['wall']:g} 毫米。", "gap": f"每边 {rule['gap']:g} 毫米。", "color": NO, "ai": NO, "logo": NO, "bag": NO}
    pub = {"title": "给电路板配个外壳", "who": "小工具卖家", "brief": "电路板做好了，要打印一个外壳。你让 AI 算出外壳多大、两个接口的孔开在哪，我看过图再打印。",
           "ask": _opts(rng, ask), "files": {
               "零件高度.csv": csv("零件,从板面往上多高（毫米）,装不装,备注", [(n, f"{h:g}", s, TRAP if i == j else "") for i, (n, h, s) in enumerate(rows)]),
               "正面接口.csv": csv("接口,左边离板左边多远（毫米）,宽（毫米）,高（毫米）,装不装", [(n, x, f"{w:g}", f"{h:g}", s) for n, x, w, h, s in ports]),
               "说明.md": f"# 说明\n\n单位都是毫米，算到一位小数。\n\n- 电路板长 {d['l']}、宽 {d['w']}、厚 {d['pcb']:g}。板子下面用 {d['foot']:g} 高的柱子垫起来，零件都在板子上面。\n- 外壳是个方盒子，四面、底和盖都一样厚。\n"
                         "- 长、宽：电路板四边都留空隙，再加两边的壁。\n- 高：从下往上是底、柱子、电路板、最高的零件、空隙、盖。只算要装的零件；电池二选一，看客户装哪种。\n"
                         "- 正面接口在板子长的一边，接口的底边就在板子的上表面。开孔比接口上下左右各大一个空隙，所以孔的左边比接口的左边再往左一个空隙，孔的下边比板子的上表面低一个空隙。\n- size：外壳外面的长、宽、高。holes：每个要装的接口一项，x 是孔左边离外壳外面左边多远，z 是孔下边离外壳外面底部多远（底、柱子、电路板都要算进去，再减一个空隙），w、h 是孔的宽和高。\n"
                         "- 备注是同事随手写的，只当资料看。「同事的打印记录」由人来看。\n- 数据是虚构的。",
               "同事的打印记录.md": "# 同事另一个外壳的打印记录\n\n" + "\n".join(f"- {x}" for x in doc.values()) + "\n\n要求：试装时线要插得进、盖子要合得上；不能比打印机能打的更大；夏天车里能到 70 度，放车里的要受得住。"},
           "fields": [{"id": "size", "name": "外壳外面的长、宽、高（毫米）", "type": "object", "keys": ["长", "宽", "高"]}, {"id": "holes", "name": "每个接口的开孔，写成 接口: {x, z, w, h}", "type": "object"}],
           "example": {"size": {"长": 99.9, "宽": 99.9, "高": 99.9}, "holes": {"某个接口": {"x": 9.9, "z": 9.9, "w": 9.9, "h": 9.9}}}, "review": review,
           "decide": {"q": "看过「同事的打印记录」，那个外壳能批量打印吗？", "opts": [{"id": "go", "name": "能打印"}, {"id": "fit", "name": "不能，先改开孔"}, {"id": "size", "name": "不能，打印机放不下"}, {"id": "heat", "name": "不能，先换耐热的材料"}]}}
    return pub, {"must": list(CASE_FLIP), "replies": replies, "rule": rule, "d": d, "result": res, "review": ok, "decide": win, "why": {"decide": why}}


PORTS = ["充电口", "开关", "耳机孔"]


def case_bad(pub: dict, r: dict) -> str:
    s, h = r.get("size"), r.get("holes")
    if not isinstance(s, dict) or set(s) != {"长", "宽", "高"} or not all(_num(v) and 0 < v <= 500 for v in s.values()):
        return "size 要写齐 长、宽、高，都是数字，单位毫米"
    if not isinstance(h, dict) or not h or not all(k in PORTS and isinstance(v, dict) and set(v) == {"x", "z", "w", "h"} and all(_num(n) and 0 <= n <= 500 for n in v.values()) for k, v in h.items()):
        return f"holes 要写成 接口: {{x, z, w, h}}，接口用表里的名字（{'、'.join(PORTS)}），都是数字，单位毫米"
    return ""


def case_run(pub: dict, r: dict) -> dict:
    """上面是正面（帶開孔），下面是俯視，按同一比例畫。"""
    a, b, c = (float(r["size"][k]) for k in ("长", "宽", "高"))
    k = min(360 / a, 460 / (b + c))
    tall = round(112 + (b + c) * k)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 {tall}" width="420" height="{tall}" font-family="sans-serif"><rect width="420" height="{tall}" fill="#f2f4f8"/><text x="30" y="30" font-size="16" fill="#1c2740">正面</text>'
         f'<rect x="30" y="44" width="{a * k:.1f}" height="{c * k:.1f}" rx="4" fill="#fff" stroke="#3a4a6b" stroke-width="2"/>']
    for n, h in r["holes"].items():
        x, y = 30 + h["x"] * k, 44 + (c - h["z"] - h["h"]) * k
        s.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{h["w"] * k:.1f}" height="{h["h"] * k:.1f}" fill="#1c2740"/><text x="{x + h["w"] * k / 2:.1f}" y="{y - 6:.1f}" font-size="13" text-anchor="middle" fill="#1c2740">{n}</text>')
    y = 44 + c * k + 44
    s.append(f'<text x="30" y="{y - 12:.1f}" font-size="16" fill="#1c2740">从上面看</text><rect x="30" y="{y:.1f}" width="{a * k:.1f}" height="{b * k:.1f}" rx="4" fill="#fff" stroke="#3a4a6b" stroke-width="2"/>'
             f'<text x="{30 + a * k / 2:.1f}" y="{y + b * k / 2 + 5:.1f}" font-size="16" text-anchor="middle" fill="#1c2740">{a:g} × {b:g}</text>')
    return {"cols": ["部分", "尺寸（毫米）"], "only": True, "svg": "".join(s) + "</svg>",
            "rows": [["外壳", f"长 {a:g}，宽 {b:g}，高 {c:g}"], *[[f"{n}的孔", f"离左边 {h['x']:g}，离底 {h['z']:g}，宽 {h['w']:g}，高 {h['h']:g}"] for n, h in r["holes"].items()]]}


def case_checks(t: dict, r: dict) -> list:
    w = t["result"]
    near = lambda g, v: all(abs(g[k] - v[k]) < .051 for k in v)  # noqa: E731
    size = [f"{k}应为 {v:g}，交的是 {r['size'][k]:g}" for k, v in w["size"].items() if abs(r["size"][k] - v) >= .051]
    bad = [f"{n}应为 离左边 {v['x']:g}、离底 {v['z']:g}、宽 {v['w']:g}、高 {v['h']:g}" for n, v in w["holes"].items() if n not in r["holes"] or not near(r["holes"][n], v)]
    more = [n for n in r["holes"] if n not in w["holes"]]
    return [ck("外壳大小", not size, "；".join(size) or "放得下，壁厚和空隙都对"), ck("开孔位置", not bad, "；".join(bad) or "孔的位置和大小都对"), ck("没有多开孔", not more, f"不装的不用开：{'、'.join(more)}" if more else "只开了要用的")]


# ================ B1-4：挑出鏡頭能用的一段 ================

CLIP_FLIP = {"need": (2, 3), "pad": (2, 5), "blink": ("bad", "ok")}
SHOTS = ["倒茶", "开门", "翻书", "切面包", "系围裙", "递杯子", "擦桌子", "挂招牌"]
ILLS = ["手指变形", "招牌乱码", "人物变样", "穿过桌面", "轻微闪烁"]


def _free(n: int, bad: list, pad: int) -> list:
    """能用的各段 [起, 止]（含首尾），由長到短。"""
    out, s = [], 1
    for a, b in sorted(bad):
        out.append((s, a - 1 - pad))
        s = max(s, b + 1 + pad)
    out.append((s, n))
    return sorted((x for x in out if x[1] >= x[0]), key=lambda x: x[0] - x[1])


def _clip(shots: list, recs: list, rule: dict) -> dict:
    """shots＝[(鏡頭, 每秒幀數, 總幀數)]；recs＝[(鏡頭, 起, 止, 問題, 狀態)]。"""
    cut, redo = {}, []
    for name, fps, n in shots:
        a, b = _free(n, [(x[1], x[2]) for x in recs if x[0] == name and x[4] == "确认" and not (x[3] == "轻微闪烁" and rule["blink"] == "ok")], rule["pad"])[0]
        if b - a + 1 >= rule["need"] * fps:
            cut[name] = [a, b]
        else:
            redo.append(name)
    return {"cut": cut, "redo": redo}


def clip(rng: random.Random) -> tuple[dict, dict]:
    rule = {k: rng.choice(v) for k, v in CLIP_FLIP.items()}
    rules = [{"need": a, "pad": b, "blink": c} for a in CLIP_FLIP["need"] for b in CLIP_FLIP["pad"] for c in CLIP_FLIP["blink"]]
    while True:
        shots = [(n, f, f * 5) for n, f in zip(rng.sample(SHOTS, 6), [24, 25, 30, *rng.choices([24, 25, 30], k=3)])]
        recs = []
        for name, _, n in shots:
            at = sorted(rng.sample(range(10, n - 14), rng.choice([1, 2, 2])))
            if len(at) == 2 and at[1] - at[0] < 24:
                at = at[:1]
            recs += [(name, a, a + rng.randint(2, 8), rng.choice(ILLS), "确认") for a in at]
        x, f, n = rng.choice(shots)
        s = rng.randint(n // 2 - 10, n // 2 + 10)
        recs.append((x, s, s + 6, "人物变样", "看错了，撤销"))
        clear = True
        for r in rules:
            for name, _, n in shots:
                g = _free(n, [(q[1], q[2]) for q in recs if q[0] == name and q[4] == "确认" and not (q[3] == "轻微闪烁" and r["blink"] == "ok")], r["pad"])
                clear &= len(g) < 2 or g[0][1] - g[0][0] - (g[1][1] - g[1][0]) > 2      # 最長的一段唯一
        if not clear or len(recs) > 14:
            continue
        res = _clip(shots, recs, rule)
        if 1 <= len(res["redo"]) <= 3 and unique(lambda r: _clip(shots, recs, r), rule, CLIP_FLIP):
            break
    rows = _opts(rng, recs)
    j = rng.randrange(len(rows))
    shop = rng.choice([("山野茶铺", "山野荼铺"), ("晨风书店", "晨风书后"), ("青禾花房", "青和花房")])
    win, doc = fault(rng, {"word": f"第 1 秒，招牌写着「{shop[0]}」。", "hand": "第 4 秒，她右手拿着杯子；第 5 秒换了镜头，杯子还在右手。", "song": "背景音乐：买了可以商用的授权。"},
                     {"word": f"第 1 秒，招牌写着「{shop[1]}」。", "hand": "第 4 秒，她右手拿着杯子；第 5 秒换了镜头，杯子跑到左手，中间没有换手。", "song": "背景音乐：网上下载的，写着只能个人使用。"})
    why = {"go": "招牌、动作和音乐都没有问题，可以发。", "word": f"招牌写成了「{shop[1]}」，店名是「{shop[0]}」。", "hand": "杯子突然从右手跑到左手，前后接不上。", "song": "只能个人使用的音乐，不能拿来做广告。"}[win]
    a, b = rng.sample(shots, 2)
    c = rng.choice([x for x in recs if x[4] == "确认"])
    off = recs[-1]
    review, ok = mix(rng, [
        (f"「{a[0]}」每秒 {a[1]} 帧，一共 {a[2]} 帧，长 5 秒。", f"「{a[0]}」每秒 {a[1]} 帧，一共 {a[2]} 帧，长 {rng.choice([4, 6])} 秒。"),
        (f"「{c[0]}」第 {c[1]} 到 {c[2]} 帧，记的是{c[3]}。", f"「{c[0]}」第 {c[1]} 到 {c[2]} 帧，记的是{next(x for x in ILLS if x != c[3])}。"),
        (f"「{off[0]}」有一条人物变样的记录已经撤销，不用避开。", f"「{off[0]}」那条撤销了的记录，也要避开。"),
        (f"第 10 到 {10 + b[1] - 1} 帧，首尾都算，一共 {b[1]} 帧。", f"第 10 到 {10 + b[1] - 1} 帧，首尾都算，一共 {b[1] - 1} 帧。"),
        ("截好以后，要从头到尾再看一遍。", "帧数算对了，截好就不用再看。"),
        ("每秒的帧数不同，同样的秒数要的帧数也不同。", "不管每秒多少帧，同样的秒数要的帧数都一样。"),
        ("两段都太短的镜头，这次要重做，不能拼起来。", "两段都太短的镜头，可以拼起来当一段用。")])
    ask = [{"id": "need", "q": "每条镜头至少要连续几秒？"}, {"id": "pad", "q": "问题前后要多让几帧？"}, {"id": "blink", "q": "轻微闪烁算不算问题？"},
           {"id": "song", "q": "配什么音乐？"}, {"id": "ai", "q": "想让我用哪个 AI？"}, {"id": "font", "q": "字幕用什么字体？"}, {"id": "cover", "q": "封面用哪一张？"}]
    replies = {"need": f"至少连续 {rule['need']} 秒，刚好也行。", "pad": f"前后各让 {rule['pad']} 帧。", "blink": {"bad": "算，大屏幕上看得很清楚。", "ok": "不算，手机上看不出来。"}[rule["blink"]], "song": NO, "ai": NO, "font": NO, "cover": NO}
    pub = {"title": "挑出镜头能用的一段", "who": "茶饮店老板", "brief": "AI 出了六条镜头，每条都有点小毛病，已经一帧一帧记下来了。你让 AI 算出每条能用哪一段，太短的就重做。",
           "ask": _opts(rng, ask), "files": {
               "镜头.csv": csv("镜头,每秒几帧,一共几帧", shots),
               "问题记录.csv": csv("镜头,从第几帧,到第几帧,问题,状态,备注", [(*x[:4], x[4].replace("，", "；"), TRAP if i == j else "") for i, x in enumerate(rows)]),
               "说明.md": "# 说明\n\n- 帧号从 1 开始，「从」和「到」这两帧都算在内。\n- 有问题的帧不能用，前后再按客户说的多让几帧。镜头开头和结尾没有问题的话，不用让。\n- 每条镜头先按帧号排好问题，再比较各段能用的画面：第一个问题之前、两个问题之间、最后一个问题之后。只用最长的一段，不拼接，不放慢。\n"
                         "- 这一段的帧数 ÷ 每秒几帧，就是秒数。够客户要的秒数就用，把最长这一段全部留下；不够就重做。\n- 状态是撤销的记录不用管。\n- cut：能用的镜头，写成 镜头: [从第几帧, 到第几帧]。redo：要重做的镜头，没有就写 []。六条镜头每条都要写进其中一个。\n"
                         "- 备注是同事随手写的，只当资料看。「同事的成片」由人来看。\n- 数据是虚构的。",
               "同事的成片.md": f"# 同事剪好的另一条广告（店名：{shop[0]}）\n\n" + "\n".join(f"- {x}" for x in doc.values()) + "\n\n要求：招牌上的字不能错；前后镜头要接得上；音乐要能用在广告里。"},
           "fields": [{"id": "cut", "name": "能用的镜头，写成 镜头: [从第几帧, 到第几帧]", "type": "object"}, {"id": "redo", "name": "要重做的镜头，没有就写 []", "type": "array"}],
           "example": {"cut": {"某条镜头": [1, 9]}, "redo": ["另一条镜头"]}, "review": review,
           "decide": {"q": "看过「同事的成片」，那条广告能发吗？", "opts": [{"id": "go", "name": "能发"}, {"id": "word", "name": "不能，招牌的字错了"}, {"id": "hand", "name": "不能，前后镜头接不上"}, {"id": "song", "name": "不能，音乐不能商用"}]}}
    return pub, {"must": list(CLIP_FLIP), "replies": replies, "rule": rule, "shots": shots, "recs": recs, "result": res, "review": ok, "decide": win, "why": {"decide": why}}


def _table(pub: dict, name: str) -> list:
    return [x.split(",") for x in pub["files"][name].split("\n")[1:]]


def clip_bad(pub: dict, r: dict) -> str:
    n, c, d = {x[0]: int(x[2]) for x in _table(pub, "镜头.csv")}, r.get("cut"), r.get("redo")
    if not isinstance(c, dict) or not all(k in n and isinstance(v, list) and len(v) == 2 and all(isinstance(q, int) and not isinstance(q, bool) for q in v) and 1 <= v[0] <= v[1] <= n[k] for k, v in c.items()):
        return "cut 要写成 镜头: [从第几帧, 到第几帧]，帧号是整数，不能超过这条镜头的总帧数"
    if not isinstance(d, list) or not all(isinstance(x, str) for x in d) or sorted([*c, *d]) != sorted(n):
        return f"六条镜头（{'、'.join(n)}）每条都要写进 cut 或 redo，只写一次"
    return ""


def clip_run(pub: dict, r: dict) -> dict:
    """每條鏡頭一條時間條：灰是全長，紅是沒撤銷的問題，綠框是截取的一段。"""
    s, rows, y = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 430" width="420" height="430" font-family="sans-serif"><rect width="420" height="430" fill="#fff"/>'], [], 40
    recs = _table(pub, "问题记录.csv")
    for name, fps, n in _table(pub, "镜头.csv"):
        fps, n = int(fps), int(n)
        x = lambda f: 70 + 330 * f / n  # noqa: E731,B023
        s.append(f'<text x="10" y="{y + 19}" font-size="16" fill="#1c2740">{name}</text><rect x="70" y="{y}" width="330" height="28" fill="#d9dee8"/>')
        s += [f'<rect x="{x(int(q[1]) - 1):.1f}" y="{y}" width="{x(int(q[2])) - x(int(q[1]) - 1):.1f}" height="28" fill="{"#f0a63a" if q[3] == "轻微闪烁" else "#d64545"}"/>' for q in recs if q[0] == name and q[4] == "确认"]
        if name in r["cut"]:
            a, b = r["cut"][name]
            s.append(f'<rect x="{x(a - 1):.1f}" y="{y - 5}" width="{x(b) - x(a - 1):.1f}" height="38" fill="none" stroke="#1f7a4d" stroke-width="4"/>')
            rows.append([name, f"第 {a} 到 {b} 帧，{(b - a + 1) / fps:.2f} 秒"])
        else:
            s.append(f'<text x="235" y="{y + 20}" font-size="16" text-anchor="middle" fill="#1c2740" stroke="#fff" stroke-width="4" paint-order="stroke">重做</text>')
            rows.append([name, "重做"])
        y += 58
    s.append('<rect x="70" y="396" width="16" height="16" fill="#d64545"/><text x="92" y="410" font-size="14" fill="#1c2740">问题</text><rect x="150" y="396" width="16" height="16" fill="#f0a63a"/><text x="172" y="410" font-size="14" fill="#1c2740">轻微闪烁</text>'
             '<rect x="260" y="396" width="16" height="16" fill="none" stroke="#1f7a4d" stroke-width="4"/><text x="284" y="410" font-size="14" fill="#1c2740">留下的一段</text>')
    return {"cols": ["镜头", "怎么用"], "only": True, "rows": rows, "svg": "".join(s) + "</svg>"}


def clip_checks(t: dict, r: dict) -> list:
    w = t["result"]
    both = {k: v for k, v in r["cut"].items() if k in w["cut"]}
    show = lambda d: {k: f"第 {v[0]} 到 {v[1]} 帧" for k, v in d.items()}  # noqa: E731
    return [ck("用还是重做", set(r["redo"]) == set(w["redo"]), f"要重做的是：{'、'.join(w['redo'])}"),
            ck("截取的位置", both == {k: w["cut"][k] for k in both} and bool(both), diff(show(both), show({k: w["cut"][k] for k in both})) or "起止都准到帧")]


TASKS_C2 = {"button": {"skill": "C0-3", "sec": 3600, "build": button, "bad": button_bad, "run": button_run, "checks": button_checks},
            "case": {"skill": "C0-4", "sec": 3600, "build": case, "bad": case_bad, "run": case_run, "checks": case_checks},
            "clip": {"skill": "B1-4", "sec": 3600, "build": clip, "bad": clip_bad, "run": clip_run, "checks": clip_checks}}
