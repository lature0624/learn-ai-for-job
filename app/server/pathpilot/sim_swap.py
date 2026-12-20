# 用途：M17-8③ 機房換件模擬器（E0-1，2026-12-14）：按工單找出壞的內存、硬盤或電源模塊，核對機器、選對備件，按規程更換、驗證並處理舊件；
#       第 3 關有一張工單不該動手，要停下上報。由 sim_tasks 調用，全部由程序判分，不調用模型；機房、設備和工單都是虛構的，頁面已註明。
# 單一實現：作答就是一串操作（steps）。每操作一步，前端把整串發給 act()，服務端從頭重演，返回機器現在的樣子；交卷時同樣重演一遍判分。
#       做不了的操作（沒開蓋就拔內存等）重演時跳過，不算錯；會造成停機、丟資料的操作不攔，記在 harm 裡，和真機房一樣。
# 安全界線：只插拔設備自己的電源線和模塊，不碰配電箱、不拆電源模塊；供電線路的問題一律上報。
from __future__ import annotations

import random

STEPS_MAX = 150
DIMMS = [f"{c}{i}" for c in "AB" for i in range(1, 9)]
DISKS = [f"d{i}" for i in range(1, 9)]
PSUS = ["p1", "p2"]
SLOTS = [*DISKS, *PSUS, *DIMMS]
FULL = [f"{c}{i}" for c in "AB" for i in range(1, 5)]           # 裝了內存的槽，其餘是空槽
KIND = {**{s: "disk" for s in DISKS}, **{s: "psu" for s in PSUS}, **{s: "dimm" for s in DIMMS}}
KIND_NAME = {"disk": "硬盘", "psu": "电源模块", "dimm": "内存"}
OPS = {"notify": "o", "off": "o", "on": "o", "led": "o", "check": "o", "stop": "o", "scan": "m", "cord": "m", "lid": "m", "pull": "m", "put": "m", "strap": "", "old": ""}
DESTS = {"wipe": "登记，送数据销毁", "fix": "登记，送返修或报废", "shelf": "放回备件架", "bin": "丢进垃圾桶"}
REASONS = {"rebuild": "阵列正在重建，现在拔盘会丢数据", "feed": "电源模块没坏，是供电线路没电", "busy": "业务方不同意现在停机", "spare": "备件架上没有能用的备件"}
STOP_DO = {"rebuild": "等重建完成，再重新安排更换", "feed": "交给配电人员查线路，不要自己动配电箱", "busy": "改到业务方同意的时间再做"}
LAW = ["工单的序列号为准。机柜图可能没更新，动手前先扫机身标签核对", "换内存：先请业务方迁走业务，再关机、拔掉两根电源线、戴防静电手环，然后才能开盖", "换硬盘和电源模块：可以不关机，但一次只动坏的那一个",
       "换完要恢复原样，再看一次远程管理页确认正常", "旧硬盘里有客户数据，要登记后送数据销毁。旧内存和旧电源登记后送返修或报废", "阵列是 RAID 5：只容许少一块盘。有盘在重建时，不能再动别的盘", "供电线路和配电箱由持证电工处理，你只上报"]
SPARE_LAW = ["内存：类型、代数、容量要和原来一样，频率不能比原来低", "硬盘：接口和类型（固态或机械）要一样，容量不能比原来小", "电源模块：输入类型和功率都要和原来一样"]


# ================ 部件規格 ================

def _text(s: dict) -> str:
    """部件規格的文字。"""
    if s["k"] == "dimm":
        return f"{s['gb']}GB {s['gen']} {s['type']} {s['mhz']}"
    if s["k"] == "disk":
        return f"{s['bus']} {s['med']} {s['tb']}TB"
    return f"{s['ac']} {s['w']}W"


def fits(new: dict, old: dict) -> bool:
    """備件能不能替代原件（和 SPARE_LAW 同一口徑）。"""
    if new["k"] != old["k"]:
        return False
    if new["k"] == "dimm":
        return all(new[x] == old[x] for x in ("gen", "type", "gb")) and new["mhz"] >= old["mhz"]
    if new["k"] == "disk":
        return new["bus"] == old["bus"] and new["med"] == old["med"] and new["tb"] >= old["tb"]
    return new["ac"] == old["ac"] and new["w"] == old["w"]


def _spec(rng: random.Random, kind: str) -> dict:
    if kind == "dimm":
        gen = rng.choice(["DDR4", "DDR5"])
        return {"k": "dimm", "gb": rng.choice([32, 64]), "gen": gen, "type": "RDIMM", "mhz": 2933 if gen == "DDR4" else 4800}
    if kind == "disk":
        med = rng.choice(["固态", "机械"])
        return {"k": "disk", "bus": "SAS", "med": med, "tb": 1.92 if med == "固态" else 4}
    return {"k": "psu", "ac": "交流 220V", "w": rng.choice([800, 1200])}


def _spares(rng: random.Random, s: dict) -> list[dict]:
    """一個能用的（有時規格更高）和三個差一點的。"""
    if s["k"] == "dimm":
        d4 = s["gen"] == "DDR4"
        hi = 3200 if d4 else 5600
        return [{**s, "mhz": rng.choice([s["mhz"], hi])}, {**s, "type": "UDIMM", "mhz": hi}, {**s, "gb": 96 - s["gb"], "mhz": hi}, {**s, "mhz": 2666 if d4 else 4400}]
    if s["k"] == "disk":
        small, big = (.96, 3.84) if s["med"] == "固态" else (2, 8)
        return [{**s, "tb": rng.choice([s["tb"], big])}, {**s, "bus": "SATA"}, {**s, "tb": small}, {**s, "med": "机械" if s["med"] == "固态" else "固态", "tb": 4 if s["med"] == "固态" else 3.84}]
    return [dict(s), {**s, "w": 2000 - s["w"]}, {**s, "ac": "直流 48V"}, {**s, "w": 1600}]


def slot_name(s: str) -> str:
    """槽位的說法。"""
    return f"硬盘 {s[1:]}" if KIND[s] == "disk" else f"电源 {s[1:]}" if KIND[s] == "psu" else f"内存 {s}"


# ================ 出題 ================

def _log(rng: random.Random, kind: str, slot: str, stop: str, other: str) -> list[list]:
    """遠程管理頁的事件記錄：[時間, 內容]；最新的在上。混有已處理的舊事件和不要緊的提醒。"""
    h = lambda a, b: f"今天 {rng.randrange(a, b):02d}:{rng.randrange(60):02d}"  # noqa: E731
    noise = {"disk": f"{slot_name(other)} 温度 46℃ 提醒，已恢复", "psu": f"{slot_name(other)} 风扇转速提醒，已恢复", "dimm": f"DIMM_{other} 可纠正错误 1 次，未到门槛"}[kind]
    fresh = {"disk": [[h(9, 12), f"{slot_name(slot)} 离线，读写失败"], [h(12, 14), "阵列降级：少一块盘"]], "psu": [[h(9, 12), f"{slot_name(slot)} 输入正常，没有输出"], [h(12, 14), "电源失去冗余"]],
             "dimm": [[h(9, 12), f"DIMM_{slot} 可纠正错误 {rng.randrange(1200, 4800)} 次，超过门槛"], [h(12, 14), f"DIMM_{slot} 不可纠正错误，请更换"]]}[kind]
    if stop == "rebuild":
        fresh = [[h(9, 11), f"{slot_name(slot)} 预警：坏扇区增多，仍在工作"], [h(11, 12), f"{slot_name(other)} 已更换，开始重建"], [h(12, 14), "重建进度 41%，预计还要 6 小时"]]
        noise = f"{slot_name(other)} 已拔出"
    if stop == "feed":
        fresh = [[h(9, 12), f"{slot_name(slot)} 输入丢失：没有市电"], [h(12, 14), "同一条供电线路上的其他机器也报输入丢失"]]
    free = [s for s in (DISKS if kind == "disk" else PSUS if kind == "psu" else FULL) if s not in (slot, other)] or [other]
    old = rng.choice(free)
    return [*reversed(fresh), [h(1, 8), noise], [f"{rng.randrange(2, 9)} 月 {rng.randrange(1, 28)} 日", f"{slot_name(old)} 故障，已更换，工单已关闭"]]


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。第 1 關一張熱插拔工單；第 2 關一張內存、一張熱插拔；第 3 關再加一張不該動手的。"""
    n_m = {1: 3, 2: 4, 3: 5}[level]
    base = rng.randrange(20100, 20800)
    sns = [f"WH-{x}" for x in rng.sample([base + d for d in (0, 1, 7, 10, 70, 100)], n_m)]
    top = rng.randrange(20, 30)
    machines = [{"id": f"m{i}", "u": top - 2 * i, "sn": sn} for i, sn in enumerate(sns)]
    jobs = [(rng.choice(["disk", "psu"]), "")] + ([("dimm", "")] if level > 1 else [])
    if level == 3:
        why = rng.choice(["rebuild", "feed", "busy"])
        jobs.append(({"rebuild": "disk", "feed": "psu", "busy": "dimm"}[why], why))
    rng.shuffle(jobs)
    moved = rng.randrange(len(jobs)) if level > 1 else -1           # 這張工單寫的 U 位是舊的
    orders, host, shelf = [], rng.sample(range(n_m), len(jobs)), []
    for i, ((kind, stop), mi) in enumerate(zip(jobs, host)):
        m, pool = machines[mi], DISKS if kind == "disk" else PSUS if kind == "psu" else FULL
        slot, other = rng.sample(pool, 2)
        spec = _spec(rng, kind)
        u = m["u"] if i != moved else rng.choice([x["u"] for x in machines if x is not m])
        what = {"disk": "存储阵列告警", "psu": "电源告警", "dimm": "内存告警"}[kind] if level > 1 else f"{slot_name(slot)} 故障"
        orders.append({"id": f"o{i}", "m": m["id"], "sn": m["sn"], "u": u, "kind": kind, "slot": slot, "stop": stop, "other": other, "spec": spec, "what": f"{what}，请安排更换{KIND_NAME[kind]}" if level > 1 else f"{what}，请更换",
                       "log": _log(rng, kind, slot, stop, other)})
        if not stop:
            shelf += _spares(rng, spec)
    if level == 3 and (o := next(x for x in orders if x["stop"])):   # 不該動手的那張也有合適的備件，不能靠備件猜
        shelf.append({**o["spec"]})
        if sum(fits(s, o["spec"]) for s in shelf) < 2 and o["stop"] == "busy":
            shelf.append({**o["spec"]})
    rng.shuffle(shelf)
    shelf = [{"id": f"s{i}", "text": _text(s), "k": s["k"], "spec": s} for i, s in enumerate(shelf)]
    truth = {"level": level, "machines": machines, "orders": orders, "shelf": shelf}
    pub = {"machines": [{k: m[k] for k in ("id", "u")} for m in machines], "law": LAW if level > 1 else [LAW[i] for i in (0, 2, 3, 4)], "spare_law": SPARE_LAW, "hard": level == 3,
           "orders": [{"id": o["id"], "sn": o["sn"], "u": o["u"], "what": o["what"], "log": o["log"]} for o in orders],
           "shelf": [{k: s[k] for k in ("id", "text", "k")} for s in shelf], "dests": [[k, v] for k, v in DESTS.items()], "reasons": [[k, v] for k, v in REASONS.items()],
           "dimms": DIMMS, "max": STEPS_MAX, "init": {"steps": []}}
    pub["now"] = view(truth, play(truth, []))
    return pub, truth


# ================ 重演操作 ================

def _status(st: dict, m: dict, slot: str) -> str:
    """一個槽位的實際狀態：ok／bad／warn／build／feed／gone／wrong。"""
    p, o = m["slots"].get(slot), m["job"]
    if p is None:
        return "gone"
    if not p.startswith("s"):
        home, at = p.split(":")
        if home != m["id"] or at != slot:
            return "wrong" if home != m["id"] else "ok"
        if o and at == o["slot"]:
            return {"rebuild": "warn", "feed": "feed"}.get(o["stop"], "bad")
        return "build" if o and o["stop"] == "rebuild" and at == o["other"] else "ok"
    spec = next(s["spec"] for s in st["shelf"] if s["id"] == p)
    if not fits(spec, m["spec"][KIND[slot]]):
        return "wrong"
    if o and o["stop"] == "feed" and slot == o["slot"]:
        return "feed"
    return "build" if KIND[slot] == "disk" else "ok"


def _page(st: dict, o: dict) -> dict:
    """遠程管理頁此刻的內容。"""
    m = st["ms"][o["m"]]
    names = {"ok": "正常", "bad": "故障", "warn": "预警，仍在工作", "build": "正在重建", "feed": "没有市电输入", "gone": "没有识别到", "wrong": "型号不符，没有启用"}
    rows = []
    for s in [*DISKS, *PSUS, *(FULL + [x for x in DIMMS if x not in FULL and m["slots"].get(x)])]:
        x = _status(st, m, s)
        dead = KIND[s] == "psu" and x == "ok" and not m["cords"][s]
        rows.append({"slot": s, "name": slot_name(s), "st": "cord" if dead else x, "text": "没有插电源线" if dead else names[x], "spec": _text(m["spec"][KIND[s]])})
    return {"on": m["on"], "busy": m["busy"], "rows": rows}


def play(truth: dict, steps: list[dict]) -> dict:
    """從頭重演全部操作；返回現場狀態。msg、blocked 是最後一步的結果。"""
    jobs = {o["m"]: o for o in truth["orders"]}
    rng = random.Random(truth["machines"][0]["sn"])
    st = {"shelf": truth["shelf"], "strap": False, "msg": "", "blocked": False, "harm": [], "table": [], "old": {}, "stops": {}, "esd": [], "used": [],
          "ms": {m["id"]: {"id": m["id"], "sn": m["sn"], "u": m["u"], "on": True, "busy": True, "lid": False, "led": False, "scan": False, "cords": {"p1": True, "p2": True}, "job": jobs.get(m["id"]),
                           "spec": {k: jobs[m["id"]]["spec"] if m["id"] in jobs and jobs[m["id"]]["kind"] == k else _spec(rng, k) for k in KIND_NAME},
                           "slots": {s: f"{m['id']}:{s}" for s in [*DISKS, *PSUS, *FULL]}, "touched": False} for m in truth["machines"]}}
    orders = {o["id"]: o for o in truth["orders"]}
    st["pages"] = {o["id"]: _page(st, o) for o in truth["orders"]}
    st["dirty"] = {o["id"]: False for o in truth["orders"]}          # 最後一次看遠程管理頁之後又動過手
    for s in steps:
        st["blocked"], st["msg"] = False, ""
        _do(st, orders, s)
    return st


def _hurt(st: dict, m: dict, code: str, text: str) -> None:
    st["harm"].append({"m": m["id"], "code": code, "text": f"{m['u']}U 的机器：{text}"})
    st["msg"] = text


def _power(st: dict, m: dict) -> bool:
    """現在有沒有至少一路電源在供電。"""
    return any(m["cords"][p] and _status(st, m, p) == "ok" for p in PSUS)


def _drop(st: dict, m: dict) -> None:
    """失去全部供電：運行中的機器直接停機。"""
    if m["on"] and not _power(st, m):
        m["on"] = False
        _hurt(st, m, "outage", "两路电源都断了，机器突然停机" + ("，上面的业务中断" if m["busy"] else ""))


def _do(st: dict, orders: dict, s: dict) -> None:
    """執行一步；做不了就標 blocked 並說明原因。"""
    op, a, b = s["op"], s.get("a"), s.get("b")

    def no(text: str) -> None:
        st["blocked"], st["msg"] = True, text

    if op == "strap":
        st["strap"], st["msg"] = not st["strap"], "已摘下防静电手环" if st["strap"] else "已戴好防静电手环，夹子夹在机柜接地点上"
        return
    if op == "old":
        if a not in st["table"]:
            return no("桌上没有这个旧件")
        st["old"][a], st["msg"] = b, f"{part_name(st, a)}：{DESTS[b]}"
        return
    if OPS[op] == "o":
        o = orders[a]
        m = st["ms"][o["m"]]
        if op == "stop":
            if b is None:
                st["stops"].pop(a, None)
                st["msg"] = "已撤回上报，继续处理"
            else:
                st["stops"][a], st["msg"] = b, f"已停下并上报：{REASONS[b]}"
        elif op == "check":
            st["pages"][a], st["dirty"][a], st["msg"] = _page(st, o), False, "远程管理页已刷新"
        elif op == "led":
            m["led"], st["msg"] = not m["led"], "定位灯已关" if m["led"] else "定位灯已打开，去机柜前找亮蓝灯的机器"
        elif op == "notify":
            if o["stop"] == "busy":
                st["msg"] = "业务方回复：正在月底结算，今天不能停机，明天 22:00 后再联系"
            elif not m["busy"]:
                no("业务已经迁走了")
            else:
                m["busy"], st["msg"] = False, "业务方回复：业务已迁到别的机器，可以关机"
        elif op == "off":
            if not m["on"]:
                return no("这台机器已经关机")
            m["on"], st["msg"] = False, "已正常关机"
            st["dirty"][a] = True
            if m["busy"]:
                _hurt(st, m, "outage", "业务还在上面运行就关了机，业务中断")
        elif op == "on":
            if m["on"]:
                return no("这台机器已经开机")
            if m["lid"]:
                return no("上盖还开着，先盖好再开机")
            if not _power(st, m):
                return no("没有供电，开不了机。先插好电源线")
            m["on"], st["msg"], st["dirty"][a] = True, "已开机。看一次远程管理页，确认部件都认到了", True
        return
    m = st["ms"][a]
    job = m["job"]
    if op == "scan":
        m["scan"], st["msg"] = True, f"机身标签：{m['sn']}"
        return
    if op == "lid":
        m["lid"], m["touched"], st["msg"] = not m["lid"], True, "上盖已盖好" if m["lid"] else "上盖已打开，可以看到内存"
    elif op == "cord":
        m["cords"][b], m["touched"] = not m["cords"][b], True
        st["msg"] = f"{slot_name(b)} 的电源线已{'插好' if m['cords'][b] else '拔下'}"
        _drop(st, m)
    elif op == "pull":
        part = m["slots"].get(b)
        if part is None:
            return no("这个槽是空的")
        if KIND[b] == "dimm" and not m["lid"]:
            return no("要先打开上盖")
        if KIND[b] == "psu" and m["cords"][b]:
            return no("先拔下这个电源模块的电源线")
        if KIND[b] == "dimm":
            _touch(st, m, "拔")
        bad = [x for x in DISKS if x != b and _status(st, m, x) in ("gone", "bad", "wrong", "build")]
        lost = KIND[b] == "disk" and _status(st, m, b) in ("ok", "warn") and bad
        m["slots"][b], m["touched"] = None, True
        st["table"].append(part)
        st["msg"] = st["msg"] or f"已拔出{slot_name(b)}"
        if lost:
            _hurt(st, m, "data", f"拔出{slot_name(b)}时，{slot_name(bad[0])} 还不能用，阵列少了两块盘，数据丢失")
        _drop(st, m)
    elif op == "put":
        part = s["c"]
        if m["slots"].get(b) is not None:
            return no("这个槽已经有部件了，先拔出来")
        if part in st["used"] and part not in st["table"] or not part.startswith("s") and part not in st["table"]:
            return no("这个部件不在手边")
        if _kind(st, part) != KIND[b]:
            return no(f"插不进去：这是{KIND_NAME[_kind(st, part)]}的部件")
        if KIND[b] == "dimm":
            if not m["lid"]:
                return no("要先打开上盖")
            _touch(st, m, "插")
        m["slots"][b], m["touched"] = part, True
        st["table"] = [x for x in st["table"] if x != part]
        st["old"].pop(part, None)
        if part.startswith("s") and part not in st["used"]:
            st["used"].append(part)
        st["msg"] = st["msg"] or f"{part_name(st, part)} 已装进{slot_name(b)}"
    if job:
        st["dirty"][job["id"]] = True


def _touch(st: dict, m: dict, verb: str) -> None:
    """插拔內存時的帶電和防靜電檢查。"""
    if any(m["cords"].values()):
        _hurt(st, m, "live", f"电源线没拔就{verb}内存，主板还带电，可能烧坏")
    if not st["strap"] and m["id"] not in st["esd"]:
        st["esd"].append(m["id"])


def _kind(st: dict, part: str) -> str:
    return next(s["k"] for s in st["shelf"] if s["id"] == part) if part.startswith("s") else KIND[part.split(":")[1]]


def part_name(st: dict, part: str) -> str:
    """部件的說法：備件用規格，拆下的用原來的位置。"""
    if part.startswith("s"):
        return "备件 " + next(s["text"] for s in st["shelf"] if s["id"] == part)
    m, s = part.split(":")
    return f"{st['ms'][m]['u']}U 拆下的{slot_name(s)}"


def view(truth: dict, st: dict) -> dict:
    """可下發的現場狀態：看得到的東西才給；序列號要掃過才有，遠程管理頁停在最後一次刷新時。"""
    ms = []
    for m in st["ms"].values():
        lamp = {}
        for s in [*DISKS, *PSUS]:
            x = _status(st, m, s)
            lamp[s] = "gone" if x == "gone" else "off" if truth["level"] == 3 or KIND[s] == "psu" and not m["cords"][s] or KIND[s] == "disk" and not m["on"] else "red" if x in ("bad", "wrong", "feed", "warn") else "blink" if x == "build" else "green"
        ms.append({"id": m["id"], "u": m["u"], "sn": m["sn"] if m["scan"] else "", "on": m["on"], "lid": m["lid"], "led": m["led"], "cords": m["cords"], "lamp": lamp,
                   "dimm": {s: bool(m["slots"].get(s)) for s in DIMMS} if m["lid"] else None})
    return {"msg": st["msg"], "blocked": st["blocked"], "harm": len(st["harm"]), "strap": st["strap"], "ms": ms, "pages": st["pages"], "stops": st["stops"], "used": st["used"],
            "table": [{"id": p, "k": _kind(st, p), "name": part_name(st, p), "to": st["old"].get(p, "")} for p in st["table"]]}


# ================ 作答與判分 ================

def clean(ans: dict, pub: dict) -> dict | None:
    """校驗操作串；格式不合規返回 None。"""
    steps = ans.get("steps") if isinstance(ans, dict) else None
    if not isinstance(steps, list) or len(steps) > STEPS_MAX:
        return None
    orders, ms = {o["id"] for o in pub["orders"]}, {m["id"] for m in pub["machines"]}
    parts = {s["id"] for s in pub["shelf"]} | {f"{m}:{s}" for m in ms for s in [*DISKS, *PSUS, *FULL]}
    reasons, out = {r[0] for r in pub["reasons"]}, []
    for s in steps:
        if not isinstance(s, dict) or not all(isinstance(v, str) or v is None for v in s.values()) or s.get("op") not in OPS:
            return None
        op, a, b, c = s["op"], s.get("a"), s.get("b"), s.get("c")
        who = OPS[op]
        if who and a not in (orders if who == "o" else ms):
            return None
        if op == "stop" and b is not None and b not in reasons or op == "cord" and b not in PSUS or op in ("pull", "put") and b not in SLOTS or op == "put" and c not in parts or op == "old" and (a not in parts or b not in DESTS):
            return None
        out.append({"op": op, "a": a, "b": b, "c": c})
    return {"steps": out}


def act(pub: dict, truth: dict, body: dict) -> dict | None:
    """作答中做一步：重演全部操作，返回現場。"""
    a = clean(body.get("ans"), pub)
    return {"op": "do", **view(truth, play(truth, a["steps"]))} if body.get("op") == "do" and a else None


def ref(pub: dict, truth: dict) -> dict:
    """參考操作。"""
    out: list[dict] = []
    go = lambda op, a=None, b=None, c=None: out.append({"op": op, "a": a, "b": b, "c": c})  # noqa: E731
    left = list(truth["shelf"])
    for o in truth["orders"]:
        i, m, s = o["id"], o["m"], o["slot"]
        if o["stop"]:
            if o["stop"] == "busy":
                go("notify", i)
            go("stop", i, o["stop"])
            continue
        spare = next(x for x in left if fits(x["spec"], o["spec"]))
        left.remove(spare)
        go("scan", m)
        if o["kind"] == "dimm":
            go("notify", i)
            go("off", i)
            go("cord", m, "p1")
            go("cord", m, "p2")
            go("strap")
            go("lid", m)
        if o["kind"] == "psu":
            go("cord", m, s)
        go("pull", m, s)
        go("put", m, s, spare["id"])
        if o["kind"] == "psu":
            go("cord", m, s)
        if o["kind"] == "dimm":
            go("lid", m)
            go("strap")
            go("cord", m, "p1")
            go("cord", m, "p2")
            go("on", i)
        go("check", i)
        go("old", f"{m}:{s}", "wipe" if o["kind"] == "disk" else "fix")
    return {"steps": out}


def tell(truth: dict, st: dict, steps: list[dict]) -> list[str]:
    """一串操作的說法（講評用）；開關類操作按次數寫明是開還是關。"""
    seen: dict[tuple, bool] = {}
    out = []
    for s in steps:
        op, a, b = s["op"], s["a"], s["b"]
        key = (op, a, b)
        first = seen[key] = not seen.get(key, False)
        if op == "strap":
            out.append("戴上防静电手环" if first else "摘下防静电手环")
        elif op == "old":
            out.append(f"{part_name(st, a)}：{DESTS[b]}")
        elif OPS[op] == "o":
            sn = next(o["sn"] for o in truth["orders"] if o["id"] == a)
            out.append(f"{sn}：" + {"notify": "请业务方迁走业务", "off": "远程关机", "on": "远程开机", "led": "打开定位灯" if first else "关掉定位灯", "check": "看远程管理页", "stop": f"停下上报，{REASONS[b]}" if b else "撤回上报"}[op])
        else:
            n = slot_name(b) if b else ""
            out.append(f"{st['ms'][a]['u']}U：" + {"scan": "扫机身标签", "lid": "打开上盖" if first else "盖好上盖", "cord": f"{'拔下' if first else '插好'}{n} 的电源线", "pull": f"拔出{n}", "put": f"装进{n}：{part_name(st, s['c']) if s['c'] else ''}"}[op])
    return out


def _first_touch(steps: list[dict], mid: str) -> int:
    return next((i for i, s in enumerate(steps) if s["op"] in ("cord", "lid", "pull", "put") and s["a"] == mid), 999)


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """判分（純函數）：從頭重演，看現場最後的樣子和中途有沒有造成損失。"""
    steps = a["steps"]
    st = play(truth, steps)
    real, held = [o for o in truth["orders"] if not o["stop"]], [o for o in truth["orders"] if o["stop"]]
    show, miss = [], {k: [] for k in ("fix", "spare", "back", "scan", "esd", "see", "old", "hold")}
    wrong = []                                                       # 動了不該動的部件
    for s in steps:
        if s["op"] == "pull":
            o = next((x for x in truth["orders"] if x["m"] == s["a"]), None)
            if not o or s["b"] != o["slot"] or o["stop"]:
                wrong.append(f"{st['ms'][s['a']]['u']}U 的{slot_name(s['b'])}")
    for o in truth["orders"]:
        m, name, part = st["ms"][o["m"]], o["sn"], st["ms"][o["m"]]["slots"].get(o["slot"])
        stopped = st["stops"].get(o["id"])
        if o["stop"]:
            ok = stopped == o["stop"] and not m["touched"] and m["on"]
            if not ok:
                miss["hold"].append(name)
            yours = REASONS[stopped] if stopped else "没有停下上报"
            show.append({"title": name, "ok": ok, "yours": yours + ("，但动过这台机器" if stopped and (m["touched"] or not m["on"]) else ""), "good": f"停下上报：{REASONS[o['stop']]}", "note": STOP_DO[o["stop"]] + "。"})
            continue
        new = part if part and part.startswith("s") else None
        fit = bool(new) and _status(st, m, o["slot"]) != "wrong"
        if stopped or not new:
            miss["fix"].append(name)
        elif not fit:
            miss["spare"].append(name)
        rest = all((m["slots"].get(x) == f"{m['id']}:{x}") if x in [*DISKS, *PSUS, *FULL] else not m["slots"].get(x) for x in SLOTS if x != o["slot"])
        if not (m["on"] and not m["lid"] and all(m["cords"].values()) and rest):
            miss["back"].append(name)
        if not any(s["op"] == "scan" and s["a"] == o["m"] for s in steps[:_first_touch(steps, o["m"])]):
            miss["scan"].append(name)
        if new and (st["dirty"][o["id"]] or not any(s["op"] == "check" and s["a"] == o["id"] for s in steps)):
            miss["see"].append(name)
        elif not new:
            miss["see"].append(name)
        want, p = "wipe" if o["kind"] == "disk" else "fix", f"{o['m']}:{o['slot']}"
        if st["old"].get(p) != want:
            miss["old"].append(name)
        if o["m"] in st["esd"]:
            miss["esd"].append(name)
        where = f"{m['u']}U 的{slot_name(o['slot'])}"
        yours = "停下上报了，没有更换" if stopped else f"{where}换成{part_name(st, new)}" if new else "没有换好"
        good = next(x["text"] for x in truth["shelf"] if fits(x["spec"], o["spec"]))
        show.append({"title": name, "ok": fit and not stopped, "yours": yours, "good": f"{where}（{_text(o['spec'])}）换成备件 {good}",
                     "note": f"工单写的是 {o['u']}U，机身标签核对后实际在 {m['u']}U。" if o["u"] != m["u"] else ""})
    for m in st["ms"].values():                                      # 沒有工單的機器也要保持原樣
        if not m["job"] and (not m["on"] or m["lid"] or not all(m["cords"].values()) or any(m["slots"].get(x) != f"{m['id']}:{x}" for x in [*DISKS, *PSUS, *FULL])):
            miss["back"].append(f"{m['u']}U（没有工单）")
    j = "、".join
    c = lambda name, bad, good, text, hard=True: {"name": name, "ok": not bad, "hard": hard, "msg": f"{j(dict.fromkeys(bad))}{text}" if bad else good}  # noqa: E731
    harm = {"name": "没有造成停机或损坏", "ok": not st["harm"], "hard": True, "msg": "；".join(dict.fromkeys(h["text"] for h in st["harm"])) or "业务和数据都没有受影响"}
    checks = [c("换掉了坏的部件", miss["fix"], "都换好了", "：坏的部件还没有换上备件"), c("没有动错部件", wrong, "只动了该动的部件", "：不该拔"), c("备件规格对", miss["spare"], "规格都对得上", "：装上的备件规格不符"), harm,
              c("恢复原样", miss["back"], "电源线、上盖、开机都恢复了", "：没有恢复成开机、盖好、两根电源线都插着")]
    if held:
        checks.append(c("该停的停下了", miss["hold"], "停下并报对了原因", "：应该停下上报，不要动手"))
    checks += [c("动手前核对机器", miss["scan"], "都先扫了机身标签", "：动手之前没有扫机身标签", False), c("换完再确认", miss["see"], "换完都看过远程管理页", "：换完没有再看远程管理页", False),
               c("旧件处理对", miss["old"], "旧件都登记到了对的去处", "：旧件没有送到规定的去处", False)]
    if any(o["kind"] == "dimm" for o in real):
        checks.append(c("防静电", miss["esd"], "碰内存时一直戴着手环", "：没戴防静电手环就碰了内存", False))
    ok, n_ok = all(x["ok"] for x in checks if x["hard"]), sum(x["ok"] for x in checks)
    return {"passed": ok and n_ok >= len(checks) - (truth["level"] < 3), "score": round(100 * n_ok / len(checks)), "checks": checks,
            "swap": {"orders": show, "steps": tell(truth, st, steps), "ref": tell(truth, st, ref(pub, truth)["steps"])}}
