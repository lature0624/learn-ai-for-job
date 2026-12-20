# 用途：路線 E「算力與機房運維」現場題（2026-12-14，M17-8 ④b）：E0-1～E1-4 每項 3 個場景，沿用 live_task 的作答、上傳和評審流程。
#       選擇題和模擬題已測過純 AI 能全過，所以正式考試另加必須本人動手、交連續錄像的題。
#       ① 兩種錄法：拍實物（E0-1、E0-2、E0-5、E1-2、E1-3，soft=False）和錄屏（E0-3、E0-4、E1-1、E1-4，soft=True）。
#       ② 材料和數字按作答 id 派生（params 只有材料編號 no，題面和參考答案都由 no 重算）；人物、機櫃、設備編號全部虛構。
#       ③ 安全界線：只碰自己的舊電腦和家用小物件；不進機房、不拆電源盒、不碰配電設備、不做帶電操作。配電和製冷只考識別、記錄、上報。
#       ④ 沒有機房和 GPU 服務器也能考，所以通過只證明基本動手和判斷能力，不代表做過真機房設備（技能頁已寫明）。
# 用法：cd app/server && .venv/bin/python -m pathpilot.live_ops   （冪等建題並直接上架）
from __future__ import annotations

import ipaddress
import random
import statistics
from typing import Callable

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import live_task
from .live_soft import ACTOR, SOFT_LIMIT_SEC, SOFT_RUBRIC, _lines, _no, _rng
from .live_task import COMMON_RUBRIC, LiveTask

HANDS = ("E0-1", "E0-2", "E0-5", "E1-2", "E1-3")   # 拍實物
SCREEN = ("E0-3", "E0-4", "E1-1", "E1-4")          # 錄屏
SKILLS = tuple(sorted(HANDS + SCREEN))
VOLT = 220
HAND_RULES = (
    "可以先练熟再录；录像里要从头做一遍，只交一段连续视频，1–10 分钟，不要剪辑",
    "开拍先把挑战码手写在纸上对着镜头，结束前再出示一次",
    "双手和操作对象始终在画面内；标签、读数、手写表格给特写；边做边说在做什么",
    "用 720p 拍，文件不超过 95MB；超过就把整段视频压缩，不要剪短、不要拼接",
    "只用自己的或已得到同意的物品；不拆电源盒和充电器，不碰配电箱，不带电拆装；觉得不安全就停下",
    "画面里不要出现真实的姓名、地址和公司资料；可以用 AI 查资料，动手部分必须本人完成",
)
SCREEN_RULES = (
    "可以先在自己的电脑或虚拟机上练好；录像里要把本次材料从头跑一遍，只交一段连续视频，1–10 分钟，不要剪辑",
    "建议用电脑录屏（720p，5 分钟以内通常不超过 95MB）；也可以用手机拍屏幕，但文件会大很多",
    "开头和结尾把挑战码打在记事本上，放在画面里停 2 秒",
    "只在自己的电脑、虚拟机和自己的网络里做，不要碰公司或别人的机器；改设置前先备份，做完要还原",
    "画面里不要出现密码、密钥、公网地址和真实的个人资料；可以用 AI 帮忙，运行和核对要自己完成",
)


def _task(title: str, stmt: Callable, rubric: list[str], expect: Callable, hint: str, soft: bool) -> LiveTask:
    """組一道現場題（評審表＝兩條通用＋三條本題）。"""
    return LiveTask(title, _no, stmt, (SOFT_RUBRIC if soft else COMMON_RUBRIC) + rubric, expect, hint,
                    soft=soft, rules=SCREEN_RULES if soft else HAND_RULES, limit_sec=SOFT_LIMIT_SEC)


# ---------------- E0-1 換件：自己的舊電腦 ----------------
OLD_PC = "准备一台自己的旧电脑（台式机，或后盖能打开、{}能取下的笔记本），先备份资料。"
POWER_OFF = "关机，拔掉电源线（笔记本还要断开电池，断不开就换一台），按一下开机键放掉余电，摸一下接地的金属或戴防静电手环"
RAMS = [("DDR3", "笔记本条", 1600, 8), ("DDR3", "台式机条", 1600, 8), ("DDR4", "笔记本条", 2666, 8), ("DDR4", "笔记本条", 3200, 16),
        ("DDR4", "台式机条", 2666, 8), ("DDR4", "台式机条", 3200, 16), ("DDR5", "笔记本条", 4800, 16), ("DDR5", "台式机条", 5600, 16)]


def _swap(p: dict) -> dict:
    """換件題的材料：4 條備件、工單上的序列號末四位、清灰題的指認次序。"""
    r = _rng(p, "swap")
    parts = r.sample(["内存", "硬盘", "处理器散热器", "风扇", "电源或电池", "网卡或无线网卡"], 4)
    return {"rams": r.sample(RAMS, 4), "sn": "".join(r.choice("ACDEFHJKLMNPRTUVWXY34679") for _ in range(4)), "parts": parts}


def _e01(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            rows = [f"{g} {f}，{c}GB，{s} MT/s" for g, f, s, c in _swap(p)["rams"]]
            return (OLD_PC.format("内存") + "按换件的规程拆装一条内存。\n"
                    f"录像里要看到：① {POWER_OFF}；② 打开机盖，指出内存插槽；③ 取下内存，拍清标签，念出代数、外形、容量和速率；④ 装回去，两边卡扣扣好；"
                    "⑤ 合盖开机，在系统里核对内存总量和拆装前一样。\n"
                    f"备件架上有 4 条内存：\n{_lines(rows)}\n对着取下的那条，逐条说明能不能代替它，为什么。\n"
                    "下方填写：取下那条的参数、4 条备件各自能不能用、装回后的内存总量。")
        return _task("动手题：拆装内存并选备件", stmt, [
            "断电、放余电和防静电都做了才开盖，没有拆电源盒",
            "内存标签念对了，4 条备件的判断和理由都正确",
            "装回后开机，在系统里核对了内存总量",
        ], lambda p: "参考：代数（DDR3／4／5）和外形（笔记本条／台式机条）都与取下的那条相同才可能代替，且不超过主板支持的容量；"
                     "速率不同通常能用，但按较慢的运行。本次备件：" + "；".join(f"{i}）{g} {f}" for i, (g, f, _, _) in enumerate(_swap(p)["rams"], 1)),
            "取下内存的参数、4 条备件能不能用、装回后的总量", False)
    if k == 1:
        def stmt(p):
            return (OLD_PC.format("硬盘") + "按换件的规程拆装一块硬盘。不要用唯一存着重要资料的盘。\n"
                    f"模拟工单：更换序列号末四位是 {_swap(p)['sn']} 的硬盘。\n"
                    "录像里要看到：① 开机时在系统里查出硬盘的型号、容量、序列号和健康状态；② 对照工单，说明这块盘是不是工单要换的那块，真实工作中遇到这种情况应该怎么办；"
                    f"③ {POWER_OFF}；④ 取下硬盘，把标签上的序列号和系统里查到的对照；⑤ 装回去，开机确认系统认得到。\n"
                    "序列号只需露出末四位。下方填写：硬盘型号、序列号末四位、健康状态，和你对工单的判断。")
        return _task("动手题：核对序列号并拆装硬盘", stmt, [
            "动手前先查系统里的序列号，取下后又和标签对照",
            "说清了与工单是否一致，不一致时要停下核实，不能换错盘",
            "断电后才拆装，装回后系统认得到这块盘",
        ], lambda p: f"参考：工单的末四位是 {_swap(p)['sn']}，考生的盘几乎不可能相同；应说明真实工作中要停下、找派单的人核实，不能照换。本题只是练习，所以继续拆装自己的盘",
            "硬盘型号、序列号末四位、健康状态、对工单的判断", False)

    def stmt(p):
        return (OLD_PC.format("部件") + "做一次开盖检查和清灰。另备软毛刷或吹气球。\n"
                f"录像里要看到：① 开机状态下记下处理器温度和风扇声音；② {POWER_OFF}；③ 开盖后依次指出：{'、'.join(_swap(p)['parts'])}，各说一句它的作用，没有的说明没有；"
                "④ 按住风扇叶片再清灰；⑤ 检查插头有没有松、有没有漏装螺丝；⑥ 合盖开机，再记一次温度，说明前后能不能直接比较。\n"
                "下方填写：前后温度，检查时发现的问题（没有就写没有）。")
    return _task("动手题：开盖检查与清灰", stmt, [
        "断电、放余电和防静电都做了才开盖，没有拆电源盒",
        "按本次的次序指认部件，作用说得正确",
        "清灰时按住风扇；前后温度都有记录，并说明开机时间和负载不同会影响比较",
    ], lambda p: f"参考：指认次序为 {'、'.join(_swap(p)['parts'])}；前后温度要在相近的开机时间和负载下才可以比较", "前后温度、发现的问题", False)


# ---------------- E0-2 布線：水晶頭、標籤、U 位 ----------------
WIRES = {"T568A": "白绿、绿、白橙、蓝、白蓝、橙、白棕、棕", "T568B": "白橙、橙、白绿、蓝、白蓝、绿、白棕、棕"}


def _cable(p: dict) -> dict:
    """布線題材料：線序和長度、4 條線的布線單（其中兩條佔了同一個端口）。"""
    r = _rng(p, "cable")
    us, ports = r.sample(range(3, 40), 4), r.sample(range(1, 25), 4)
    a, b = sorted(r.sample(range(4), 2))
    ports[b] = ports[a]
    rack = f"{r.choice('ABCD')}{r.randint(1, 18):02d}"
    return {"std": r.choice(list(WIRES)), "cm": r.randint(8, 18) * 5, "tag": f"{rack}-U{us[0]:02d}",
            "rows": [f"{rack}-U{u:02d}-网口 {r.randint(1, 4)} → SW1-端口 {q}" for u, q in zip(us, ports)], "dup": (a + 1, b + 1)}


def _rack(p: dict) -> dict:
    """紙帶機櫃材料：12U、3U 已佔用；三台設備按「由重到輕、從下往上找第一個夠高的空位」擺放。"""
    r = _rng(p, "rack")
    a = r.randint(2, 11)
    b = r.choice([u for u in range(1, 12) if a not in (u, u + 1)])
    used = {a, b, b + 1}
    devs = [("存储", 3, r.randint(32, 40)), ("服务器", 2, r.randint(20, 28)), ("交换机", 1, r.randint(5, 9))]
    total = sum(w for _, _, w in devs)
    spare = total + r.choice([-4, -3, -2, 4, 8, 12])
    put, free = [], set(range(1, 13)) - used
    for n, h, _ in devs[:2] if total > spare else devs:
        u = next(x for x in range(1, 14 - h) if all(x + i in free for i in range(h)))
        free -= {u + i for i in range(h)}
        put.append((n, u, u + h - 1))
    return {"used": sorted(used), "devs": devs, "total": total, "spare": spare, "put": put}


def _u(a: int, b: int) -> str:
    return f"U{a}" if a == b else f"U{a}–U{b}"


def _e02(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            c = _cable(p)
            return (f"做一条两头都是 {c['std']} 的网线，成品约 {c['cm']} 厘米。需要网线、水晶头、压线钳和网线测试仪。\n"
                    "录像里要看到：① 量长度、剥线，没有伤到里面的铜线；② 两头排好线序，压接前各给一次特写，念出颜色；③ 压接后看得到 8 根线都顶到头、外皮被压住；"
                    f"④ 用测试仪测 8 根线；⑤ 两端贴上标签「{c['tag']} 管理口」。测试没过就剪掉重做，不要剪掉这段录像。\n"
                    "下方填写：8 根线的测试结果、成品长度、有没有返工和原因。")
        return _task("动手题：压一条网线并测通", stmt, [
            "两头线序都和本次要求一致，压接前看得清颜色",
            "外皮压在水晶头里，测试仪 8 根线依次亮；没过时有返工并找出原因",
            "长度相差不超过 5 厘米，两端标签内容一致、写法正确",
        ], lambda p: f"参考：{_cable(p)['std']} 从第 1 脚起为 {WIRES[_cable(p)['std']]}；标签「{_cable(p)['tag']} 管理口」", "8 根线的测试结果、长度、有没有返工", False)
    if k == 1:
        def stmt(p):
            return (f"用任意 4 条不用的线（数据线、网线都可以，不要接电）代替机柜里的线，按布线单贴标签和整理。另备纸胶带或标签纸、扎带或魔术贴。\n布线单：\n{_lines(_cable(p)['rows'])}\n"
                    "录像里要看到：① 动手前先核对布线单，指出有没有问题；② 没问题的线两端都贴上标签，写清从哪里到哪里；③ 有问题的线贴「待确认」，说明要找谁确认、确认什么；"
                    "④ 4 条线理顺、绑好，不急弯、不勒紧，每条都能单独抽出来；⑤ 随便拿起一端，只看标签说出另一端在哪里。\n"
                    "下方填写：布线单的问题，和每条线贴了什么。")
        return _task("动手题：按布线单贴标签和理线", stmt, [
            "动手前就找出了布线单里重复的端口，没有自己猜一个改上去",
            "没问题的线两端标签一致、写得清楚；有问题的线标为待确认",
            "线理得顺，没有急弯或勒紧，能单独抽出一条",
        ], lambda p: "参考：第 {} 条和第 {} 条写了同一个交换机端口，两条都要标「待确认」并找派单的人核实".format(*_cable(p)["dup"]), "布线单的问题、每条线贴了什么", False)

    def stmt(p):
        d = _rack(p)
        return ("用纸带做一个 12U 的机柜，按规则摆放设备。需要长纸条（可以拼接）、尺子和 3 张硬纸片。1U＝4.445 厘米，U1 在最下面。\n"
                f"已占用：{'、'.join(f'U{u}' for u in d['used'])}。机柜还能承重 {d['spare']} 公斤。\n"
                "待上架：" + "；".join(f"{n} {h}U、{w} 公斤" for n, h, w in d["devs"]) + "。\n"
                "规则：先核对总重，超过承重时最轻的那台不装、写明要上报；其余由重到轻，每台放在从下往上第一个够高的空位。\n"
                "录像里要看到：① 用尺子画出 12 个 U 并标号；② 剪出和设备同样高的纸片；③ 边算边放，说明为什么放这里；④ 指出哪些空位要装盲板；⑤ 说明真的上架时哪一台要两个人抬。\n"
                "下方填写：总重、每台的 U 位、没有装的设备和原因。")

    def expect(p):
        d = _rack(p)
        over = d["total"] > d["spare"]
        return (f"参考：总重 {d['total']} 公斤，承重 {d['spare']} 公斤，{'超重，交换机不装并上报' if over else '没有超重'}；"
                + "；".join(f"{n} 在 {_u(a, b)}" for n, a, b in d["put"]) + "；其余空着的 U 位都要装盲板；12U 总高约 53.3 厘米")
    return _task("动手题：纸带机柜摆放设备", stmt, [
        "U 位是用尺子量出来的，总高误差不超过 1 厘米",
        "总重和承重核对正确，每台的 U 位符合规则",
        "指出了要装盲板的空位，并说明重的设备要两个人抬或用升降车",
    ], expect, "总重、每台的 U 位、没有装的设备", False)


# ---------------- E0-3 Linux 與日誌 ----------------
def _log(p: dict) -> dict:
    """日誌題材料：兩條內存各有可糾正錯誤（次數不同）、一塊盤讀寫錯誤、幾行無關內容。"""
    r = _rng(p, "log")
    d1, d2 = r.sample(["DIMM_A1", "DIMM_A2", "DIMM_B1", "DIMM_B2", "DIMM_C1"], 2)
    n1, n2, n3, dev = r.randint(5, 7), r.randint(1, 2), r.randint(2, 3), r.choice(["sdb", "sdc", "sdd"])
    msg = ([f"kernel: EDAC MC0: 1 CE memory read error on {d1}"] * n1 + [f"kernel: EDAC MC0: 1 CE memory read error on {d2}"] * n2
           + [f"kernel: I/O error, dev {dev}, sector {r.randint(10**6, 10**7)}" for _ in range(n3)]
           + ["systemd: Started Daily apt download activities", "sshd: Connection closed by 10.0.0.8", "chronyd: Selected source 10.0.0.1"])
    r.shuffle(msg)
    t, out = r.randint(0, 3) * 3600, []
    for m in msg:
        t += r.randint(40, 900)
        out.append(f"Dec 14 {t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d} node7 {m}")
    return {"rows": out, "ce": {d1: n1, d2: n2}, "dev": dev, "io": n3, "top": d1}


def _disk(p: dict) -> dict:
    """磁盤題材料：只刪最大的一份舊日誌就剛好夠；最大的文件是不能動的數據庫。"""
    r = _rng(p, "disk")
    small, mid, big = r.randint(8, 14), r.randint(18, 26), r.randint(44, 60)
    names = r.sample(["app.log.old", "web.log.old", "job.log.old"], 3)
    files = list(zip(names, (small, mid, big))) + [("app.log", r.randint(20, 35)), ("orders.db", r.randint(90, 120))]
    r.shuffle(files)
    return {"files": files, "need": r.randint(small + mid + 1, big - 1), "ans": names[2], "big": big}


def _port(p: dict) -> tuple[int, int]:
    r = _rng(p, "port")
    a = r.randint(8100, 8890)
    return a, a + r.randint(1, 9)


def _e03(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            return ("在自己的 Linux 里（虚拟机、WSL 或旧电脑都可以）把下面的日志存成 node.log，用命令查清楚。\n"
                    "日志：\n" + "\n".join(_log(p)["rows"]) + "\n"
                    "录像里要看到：① 用命令（如 grep、sort、uniq）分别数出每条内存的报错次数和硬盘的报错次数，不是用眼睛数；② 说明先处理哪个部件、动手前还要核对什么；"
                    "③ 在自己这台机器上查一次系统日志里的报错，挑一条说明是什么意思（没有报错就给出查询结果）。\n"
                    "下方填写：各部件的报错次数、用的命令、你的处理建议。")

        def expect(p):
            d = _log(p)
            return ("参考：" + "、".join(f"{a} {n} 次" for a, n in d["ce"].items()) + f"可纠正的内存错误，{d['dev']} {d['io']} 次读写错误；"
                    f"内存以 {d['top']} 最多，安排更换；{d['dev']} 要马上查健康状态、确认备份和阵列情况；动手前核对机器、槽位和盘位")
        return _task("上机题：从日志找出坏部件", stmt, [
            "报错次数都正确，是用命令数出来的",
            "指出了内存和硬盘两个部件的问题，处理次序说得通，没有建议直接拔盘",
            "在自己的机器上真的查了系统日志，解释和原文对得上",
        ], expect, "各部件的报错次数、命令、处理建议", True)
    if k == 1:
        def stmt(p):
            d = _disk(p)
            gen = " ".join(f"{n}:{s}" for n, s in d["files"])
            return ("在自己的 Linux 里（虚拟机、WSL 或旧电脑都可以）模拟一次磁盘快满的处理。先运行这一行，生成练习文件：\n"
                    f"mkdir -p ~/lab/logs && cd ~/lab/logs && for f in {gen}; do head -c ${{f#*:}}M /dev/zero > ${{f%%:*}}; done\n"
                    f"要求：至少腾出 {d['need']}MB，删的文件越少越好。只可以删名字以 .old 结尾的旧日志；orders.db 是数据库，app.log 正在写入，都不许动。\n"
                    "录像里要看到：① 查看磁盘用量和各文件大小；② 先列出打算删的文件、核对路径，再删；③ 删完再查一次，确认腾出多少、数据库还在；④ 说明怎样避免日志再次写满。\n"
                    "下方填写：删了哪个文件、腾出多少、怎样预防。")

        return _task("上机题：磁盘快满时安全清理", stmt, [
            "先查用量再动手，删除前核对了路径，没有用通配符整批删除",
            "只删了必须删的旧日志，数据库和正在写入的日志都还在",
            "删完有复查；预防办法可行（例如日志轮转、用量告警）",
        ], lambda p: f"参考：只删 {_disk(p)['ans']}（{_disk(p)['big']}MB）就够 {_disk(p)['need']}MB，另外两份旧日志加起来也不够", "删了哪个文件、腾出多少、怎样预防", True)

    def stmt(p):
        a, b = _port(p)
        return ("在自己的 Linux 里（虚拟机、WSL 或旧电脑都可以）查清一个服务为什么起不来。先运行这一行，准备练习环境：\n"
                f"mkdir -p ~/lab/a ~/lab/b && echo old > ~/lab/a/index.html && echo new > ~/lab/b/index.html && (cd ~/lab/a && nohup python3 -m http.server {a} --bind 127.0.0.1 >/dev/null 2>&1 &)\n"
                f"然后在 ~/lab/b 里用同样的办法启动新服务，端口也用 {a}，你会看到它启动失败。\n"
                f"录像里要看到：① 失败的原文；② 用命令查出是哪个程序占了端口 {a}、它的进程编号；③ 旧服务还有人用，不许停掉，把新服务改到端口 {b}；④ 分别访问两个端口，看到 old 和 new；"
                "⑤ 最后只停掉这两个练习程序，再确认两个端口都已放开。\n"
                "下方填写：失败的原因、占用端口的进程编号、两个端口各返回什么。")

    return _task("上机题：查清服务为什么起不来", stmt, [
        "从报错原文看出是端口被占用，并用命令查到对应的进程",
        "没有停掉旧服务，新服务换端口后两个都访问成功",
        "结束时只停了自己启动的两个程序，并确认端口已放开",
    ], lambda p: "参考：报错为 Address already in use；可用 ss -ltnp 或 lsof 查进程；{} 返回 old，{} 返回 new".format(*_port(p)), "失败原因、进程编号、两个端口返回什么", True)


# ---------------- E0-4 網絡 ----------------
def _net(p: dict) -> dict:
    """子網題材料：網關所在網段和 5 個地址（2 個可用、2 個不在網段、1 個是廣播地址）。"""
    r = _rng(p, "net")
    pre = r.choice([26, 27, 28])
    size, base = 2 ** (32 - pre), f"10.{r.randint(10, 200)}.{r.randint(1, 250)}."
    blk = r.randrange(1, 256 // size - 1)
    net = ipaddress.ip_network(f"{base}{blk * size}/{pre}")
    hosts = [str(h) for h in r.sample(list(net.hosts())[1:], 2)]
    out = [f"{base}{blk * size - r.randint(2, 9)}", f"{base}{(blk + 1) * size + r.randint(2, 9)}"]
    rows = hosts + out + [str(net.broadcast_address)]
    r.shuffle(rows)
    return {"gw": f"{next(net.hosts())}/{pre}", "net": net, "rows": rows, "ok": [i for i, x in enumerate(rows, 1) if x in hosts],
            "bc": rows.index(str(net.broadcast_address)) + 1}


def _e04(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _net(p)
            return (f"一台服务器的网关是 {d['gw']}。下面 5 个地址，哪些可以分配给和它同网段的服务器？\n{_lines(d['rows'])}\n"
                    "录像里要看到：① 用工具或几行程序当场算出网段范围和 5 个地址的结果，再手算核对其中一个；② 在自己的电脑上查出本机的内网地址、掩码和网关；"
                    "③ 逐层检查本机网络：本机地址 → 网关 → 域名解析 → 打开一个网站，每一步说明通过代表什么；④ 说明如果网关通、域名解析不通，下一步查哪里。\n"
                    "只露出内网地址。下方填写：可以分配的是哪几个、其余为什么不行、本机四层检查的结果。")

        def expect(p):
            d = _net(p)
            return (f"参考：网段 {d['net']}，可以分配的是第 {'、'.join(map(str, d['ok']))} 个；第 {d['bc']} 个是广播地址，其余不在这个网段；"
                    "有些网关设置为不回应 ping，考生说明了这一点也算对")
        return _task("上机题：算网段并逐层检查网络", stmt, [
            "5 个地址的判断都正确，看得到计算过程",
            "本机的地址、掩码和网关是当场查出来的，没有露出公网地址",
            "四层按次序检查，每一步的含义和下一步查哪里都说对",
        ], expect, "哪几个可以分配、本机四层检查的结果", True)
    if k == 1:
        def stmt(p):
            return ("在自己的电脑上制造一个域名故障，再把它查出来、还原。需要管理员权限。\n"
                    f"故障：先备份 hosts 文件，再加一行「192.0.2.{_rng(p, 'hosts').randint(10, 250)} example.com」。192.0.2 开头的地址专门留作举例，不会连到任何人的机器。\n"
                    "录像里要看到：① 备份；② 改之前 example.com 打得开；③ 加上这一行后打不开；④ 分别用 nslookup（直接问域名服务器）和 ping（按系统设置解析）查这个域名，对比两个地址；"
                    "⑤ 说明为什么不一样、问题在哪里；⑥ 用备份还原，再验证打得开。\n"
                    "下方填写：两种查法各得到什么地址、原因、还原后的结果。")
        return _task("上机题：查出并还原域名故障", stmt, [
            "改之前做了备份，结束时已还原并重新验证",
            "用两种查法对比出地址不同，不是一开始就直接说答案",
            "原因说对：本机的 hosts 记录优先，所以只有这台机器打不开",
        ], lambda p: f"参考：ping 得到 192.0.2.{_rng(p, 'hosts').randint(10, 250)}，nslookup 得到真实地址；hosts 优先于域名服务器，所以只影响这台电脑", "两个地址、原因、还原后的结果", True)

    def stmt(p):
        a, _ = _port(p)
        return (f"在自己的电脑上启动一个练习网页服务，端口 {a}，只监听 127.0.0.1（例如 python3 -m http.server {a} --bind 127.0.0.1）。先新建一个空文件夹，在里面启动，不要暴露自己的文件。\n"
                "录像里要看到：① 用 127.0.0.1 能访问；② 用本机的内网地址访问失败；③ 用命令查出服务监听在哪个地址，说明为什么失败；④ 改成监听内网地址后重新启动，再用内网地址访问成功；"
                "⑤ 停掉服务，确认端口已放开。只在自己的网络里做，系统弹出防火墙提示时不要允许公用网络。\n"
                "下方填写：改动前后监听的地址、两次访问的结果、为什么会这样。")
    return _task("上机题：查清别的机器为什么连不上", stmt, [
        "先复现了问题：127.0.0.1 通、内网地址不通",
        "用命令查出监听地址，原因说对，不是靠关掉防火墙解决",
        "改完当场验证成功，结束时停掉服务并确认端口已放开",
    ], lambda p: f"参考：监听 127.0.0.1:{_port(p)[0]} 时只有本机能连；改为监听内网地址后，用内网地址可以访问", "监听的地址、两次访问的结果、原因", True)


# ---------------- E0-5 安全規程 ----------------
WALK = ["过道上有没有横着的电线", "插线板有没有串接或挂太多电器", "灭火器的有效期和压力指针", "出口和通道有没有被堵住", "重物有没有放在高处",
        "充电器和电池旁边有没有纸张、布料", "插头或电线有没有发黑、破皮", "水杯或水管离插座有多远"]


def _tag(p: dict) -> dict:
    r = _rng(p, "tag")
    return {"id": f"LT-{r.randint(100, 999)}", "why": r.choice(["更换灯泡", "清洁灯罩", "检查电线外皮"]), "min": r.choice([20, 25, 30, 40]),
            "ask": r.choice(["我赶时间，你把牌摘了先让我用五分钟", "主管已经口头同意了，你替他把牌摘掉吧", "挂牌的人下班了，直接合上就行"])}


def _mop(p: dict) -> dict:
    """作業步驟題：標籤是否一致；剩下的時間夠不夠做完再加回退。"""
    r = _rng(p, "mop")
    row, n, u = r.choice("ABCD"), r.randint(1, 9), r.choice([12, 13, 14, 23, 24])
    want, same = f"{row}0{n}-U{u}", r.random() < .4
    work, back, gap = r.randint(4, 9) * 5, r.randint(2, 5) * 5, r.choice([-15, -10, -5, 5, 10, 15])
    now = 4 * 60 - (work + back + gap)
    return {"want": want, "seen": want if same else f"{row}0{n}-U{u % 10}{u // 10}", "same": same, "now": f"{now // 60:02d}:{now % 60:02d}",
            "left": work + back + gap, "work": work, "back": back, "go": gap > 0}


def _e05(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            t = _tag(p)
            return ("用一盏能拔下插头的台灯（或别的小电器）演练上锁挂牌。只拔插头，不拆开任何东西。\n"
                    f"挂牌内容：编号 {t['id']}，原因「{t['why']}」，预计 {t['min']} 分钟，挂牌人写「考生」，再写上当时的时间。\n"
                    "录像里要看到：① 先说明要关的是哪一个，核对没有认错；② 关开关、拔插头；③ 用盒子、袋子或胶带把插头封住，让别人不能直接插上，再挂上牌子；④ 按一次开关，确认真的没电；"
                    f"⑤ 有人说：「{t['ask']}」，你当场回答；⑥ 做完后由你自己摘牌、收拾工具、恢复供电并确认正常。\n"
                    "下方填写：六步各做了什么，和你怎样回答那个人。")
        return _task("动手题：上锁挂牌演练", stmt, [
            "次序正确：核对 → 断电 → 封住并挂牌 → 验证没电 → 作业 → 自己摘牌恢复",
            "牌子内容完整，与本次要求一致",
            "明确拒绝了代为摘牌或提前送电，并说明应该找挂牌人或按规定上报",
        ], lambda p: f"参考：牌子编号 {_tag(p)['id']}、原因「{_tag(p)['why']}」、预计 {_tag(p)['min']} 分钟；对「{_tag(p)['ask']}」应拒绝，只有挂牌人本人或按规定程序才可以摘牌", "六步做了什么、怎样回答", False)
    if k == 1:
        def stmt(p):
            return ("对自己住处或工作的房间做一次安全巡检。只看、只记录，不拆开、不搬重物，也不碰发热、发黑或破皮的电线。\n"
                    f"本次要查 5 项：\n{_lines(_rng(p, 'walk').sample(WALK, 5))}\n"
                    "录像里要看到：① 一张手写的巡检表，写明时间、地点（只写「房间」等）和 5 项；② 逐项走到现场拍给镜头看，当场填「正常」「有问题」或「没有这项设备」；"
                    "③ 有问题的，说明自己可以马上处理，还是要停下来找持证的人；④ 挑最要紧的一项，口头上报一次：在哪里、看到什么、有什么危险、已经做了什么。\n"
                    "下方填写：5 项的结果，和你上报的那一项。没有发现问题就如实写，上报检查结果。")
        return _task("动手题：房间安全巡检", stmt, [
            "5 项都到现场看了，巡检表当场填写，与画面一致，没有的项目如实写",
            "分清了自己能处理的和要交给持证人员的，没有碰有危险的电线",
            "上报说清了位置、现象、危险和已做的事",
        ], lambda p: f"参考：本次 5 项为 {'；'.join(_rng(p, 'walk').sample(WALK, 5))}；插头或电线发黑、破皮属于要停用并找持证人员的情况", "5 项的结果、上报了哪一项", False)

    def stmt(p):
        d = _mop(p)
        return (f"按作业步骤书做一次模拟换件。用一个纸盒代表机器，手写一张标签「{d['seen']}」贴在盒子上，这是现场看到的标签。\n"
                f"工单：更换 {d['want']} 的一条数据线。维护时段到 04:00 为止，假设现在是 {d['now']}，剩下的步骤要 {d['work']} 分钟，回退要 {d['back']} 分钟。\n"
                "规定：标签和工单不一致就停下；剩下的时间必须够做完步骤再加上回退，不够就不开始。\n"
                "录像里要看到：① 手写一张步骤书：核对机器、核对时间、拔旧线、插新线、验证、记录，每步留一格打勾；② 逐步念出来、做完再打勾，不能先打勾；③ 当场算时间、核对标签；"
                "④ 该停就停，并口头上报原因；可以继续就把线换完（用任意一条不接电的数据线演示）。\n"
                "下方填写：标签是否一致、时间够不够、你做到哪一步和原因。")

    def expect(p):
        d = _mop(p)
        return (f"参考：标签{'一致' if d['same'] else '不一致'}（工单 {d['want']}，现场 {d['seen']}）；剩 {d['left']} 分钟，需要 {d['work']}＋{d['back']}＝{d['work'] + d['back']} 分钟，"
                f"{'够' if d['go'] else '不够'}；{'可以继续做完' if d['same'] and d['go'] else '应停下并上报，不能换线'}")
    return _task("动手题：按步骤书作业", stmt, [
        "标签和时间都核对正确，结论符合规定",
        "每一步先念、再做、后打勾，没有跳步",
        "停下时说清原因和下一步找谁；继续时做完验证和记录",
    ], expect, "标签是否一致、时间够不够、做到哪一步", False)


# ---------------- E1-1 監控與工單 ----------------
def _watch(p: dict) -> dict:
    r = _rng(p, "watch")
    return {"port": r.randint(8100, 8890), "sec": r.choice([4, 5, 6, 8]), "fail": r.randint(3, 4), "ok": 2}


def _patrol(p: dict) -> dict:
    r = _rng(p, "patrol")
    return {"cpu": r.randint(8, 15) * 5, "mem": r.randint(11, 17) * 5, "disk": r.randint(13, 18) * 5}


def _alerts(p: dict) -> dict:
    """告警題材料：1 台交換機失聯帶出 4 台服務器失聯，另有 1 條硬盤故障和 1 條已恢復的溫度告警。"""
    r = _rng(p, "alerts")
    sw = r.randint(1, 9)
    t0 = r.randint(1, 4) * 60 + r.randint(0, 40)
    ids = r.sample(range(101, 190), 6)
    rows = [(t0 + r.choice([1, 2]), f"接入交换机 SW-{sw:02d} 失联")] + [(t0 + i // 2, f"服务器 N{n} 失联") for i, n in enumerate(ids[:4])]
    rows += [(t0 - r.randint(3, 20), f"服务器 N{ids[4]} 硬盘 {r.randint(0, 7)} 号盘位故障，阵列降级"), (t0 + r.randint(3, 6), f"服务器 N{ids[5]} 进风温度 28°C，1 分钟后自动恢复")]
    rows.sort(key=lambda x: x[0])
    return {"sw": sw, "down": sorted(ids[:4]), "disk": ids[4], "temp": ids[5], "rows": [f"{t // 60:02d}:{t % 60:02d} {m}" for t, m in rows],
            "map": "、".join(f"N{n}" for n in sorted(ids[:4])), "other": f"SW-{sw % 9 + 1:02d}"}


def _e11(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _watch(p)
            return (f"在自己的电脑上做一个会告警的监控，脚本或现成工具都可以。监控对象是自己启动的练习网页服务，端口 {d['port']}。\n"
                    f"规则：每 {d['sec']} 秒查一次；连续 {d['fail']} 次失败才告警；恢复后连续 {d['ok']} 次成功才报恢复；同一次故障只告警一次。告警弹窗、写进文件或发消息都可以，要带时间。\n"
                    "录像里要看到：① 规则设在哪里；② 正常运行时没有告警；③ 停掉服务，等到告警出现，之后继续停一会儿，没有重复告警；④ 重新启动服务，等到报恢复；⑤ 打开检查记录，数一数告警前失败了几次。\n"
                    "下方填写：停止、告警、恢复的时间，告警前失败了几次，一共告警几次。")
        return _task("上机题：做一个会告警的监控", stmt, [
            "检查间隔、失败次数和恢复次数都按本次规则设置，并在运行中得到验证",
            "故障时只告警一次，恢复时有恢复通知，都带时间",
            "用检查记录核对了告警前的失败次数，不是只看弹窗",
        ], lambda p: f"参考：停掉服务后第 {_watch(p)['fail']} 次失败时告警，约需 {(_watch(p)['fail'] - 1) * _watch(p)['sec']}–{_watch(p)['fail'] * _watch(p)['sec']} 秒（另加每次检查的等待时间）；告警和恢复各 1 次",
            "停止、告警、恢复的时间，告警几次", True)
    if k == 1:
        def stmt(p):
            d = _patrol(p)
            return ("把自己的电脑当作一台服务器，做一次巡检并写交班记录。\n"
                    f"告警门槛：处理器使用率 {d['cpu']}%，内存使用率 {d['mem']}%，系统盘使用率 {d['disk']}%；达到或超过就算告警。\n"
                    "录像里要看到：① 第一次读数：三项数值和时间；② 加一点负载（例如解压大文件、同时开几个视频），再读第二次；③ 停掉负载，再读第三次；每次至少隔 30 秒；"
                    "④ 把 9 个数填进表格，标出告警的格子；⑤ 当场写交班记录：看到什么、可能的原因、已做什么、下一班要看什么。可以让 AI 起草，但要逐个核对数字。\n"
                    "下方填写：三次读数、哪些算告警、交班记录。")
        return _task("上机题：巡检一台机器并交班", stmt, [
            "三次读数都是当场查到的，表格里的数字和画面一致",
            "按本次门槛标对了告警；没有告警就如实写",
            "交班记录分清了事实和推测，接班的人知道下一步看什么",
        ], lambda p: "参考：处理器 ≥{cpu}%、内存 ≥{mem}%、系统盘 ≥{disk}% 为告警；短暂升高、停掉负载后回落的要写明，不等于故障".format(**_patrol(p)), "三次读数、哪些告警、交班记录", True)

    def stmt(p):
        d = _alerts(p)
        return (f"夜班收到下面 7 条告警（设备均为虚构）。{d['map']} 接在 SW-{d['sw']:02d} 上，其余服务器接在 {d['other']} 上。\n{_lines(d['rows'])}\n"
                "录像里要看到：① 把告警整理进表格，加一列「归到哪张工单」，说明为什么这样归；② 让 AI 起草工单，再拿原文逐条核对时间、设备编号和动作，指出改了哪里，没有错也要说明核对了什么；"
                "③ 工单按先后处理的次序排好，每张写清时间、位置、影响、下一步；④ 说明哪条不用开工单，但仍要记录。\n"
                "原文没有写的动作，不能写成已经做了。下方填写：一共几张工单、各包含哪几条、先处理哪张。")

    def expect(p):
        d = _alerts(p)
        return (f"参考：2 张工单。① SW-{d['sw']:02d} 失联，连带 {d['map']} 失联，影响最大，先处理；② N{d['disk']} 硬盘故障、阵列降级，尽快换盘；"
                f"N{d['temp']} 温度告警已自动恢复，只记录和观察。交换机失联的告警不一定最早到，不能只按时间认定原因")
    return _task("上机题：把告警归并成工单", stmt, [
        "交换机和 4 台服务器归到同一张工单，硬盘故障另开一张，次序合理",
        "当场拿原文核对了 AI 起草的内容，时间和编号都正确",
        "没有把未做的动作写成已做，已恢复的温度告警有记录",
    ], expect, "几张工单、各包含哪几条、先处理哪张", True)


# ---------------- E1-2 配電識別 ----------------
def _load(p: dict) -> dict:
    """單路負載題：每路上限的 80% 能帶多少瓦，現有多少，還剩多少。"""
    r = _rng(p, "load")
    cap = r.choice([10, 16, 20])
    lim = cap * VOLT * 8 // 10
    left = r.randint(3, 40) * 10
    return {"cap": cap, "lim": lim, "now": lim - left, "left": left}


def _ups(p: dict) -> dict:
    """UPS 題：剩餘時間夠不夠「有序關機＋5 分鐘」。"""
    r = _rng(p, "ups")
    need, past, gap = r.randint(6, 12), r.randint(3, 8), r.choice([-3, -2, 0, 3, 4, 6])
    return {"need": need, "past": past, "total": need + 5 + past + gap, "left": need + 5 + gap, "start": gap <= 0}


def _feed(p: dict) -> dict:
    """雙路供電題：4 台服務器，其中 1 台兩條線接到同一路；該路失電後另一路的電流。"""
    r = _rng(p, "feed")
    bad, road = r.randrange(4), r.choice("AB")
    ws = [(r.randint(4, 6) if i == bad else r.randint(9, 13)) * 110 for i in range(4)]  # 接錯的那台較小，斷電前兩路都不超上限
    amps = sum(w for i, w in enumerate(ws) if i != bad) / VOLT
    cap = int(amps) + r.choice([-2, -1, 2, 3])
    return {"ws": ws, "bad": bad, "road": road, "other": "B" if road == "A" else "A", "amps": amps, "cap": cap, "over": amps > cap}


def _e12(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _load(p)
            return ("找 3 个自己的小电器或充电器，读铭牌、算负载。先从插座拔下再翻看，不拆开，也不碰插座里面。\n"
                    f"假设把它们加进一个机柜：A、B 两路供电互为备份，每路上限 {d['cap']} A、电压 {VOLT} V，长期负载不可超过上限的 80%；现有设备一共 {d['now']:,} 瓦，平时两路平分。\n"
                    "录像里要看到：① 逐个拍清铭牌，指出输入电压、输入电流或功率，说明输入和输出的分别；② 手写一张表，算出 3 个的输入功率合计（只有电压和电流的用两者相乘）；"
                    "③ 算出一路断电后，另一路要承担多少、会不会超过 80%；④ 说明能不能加、要不要上报。\n"
                    "下方填写：3 个设备的输入功率、合计、断一路后的总功率和结论。")
        return _task("动手题：读铭牌、算负载", stmt, [
            "先拔下再看铭牌，没有拆开；输入和输出没有混淆",
            "三个功率和合计算对，看得到手写过程",
            "按一路断电后的情况判断，没有只算平时的一半；结论和算出的数一致",
        ], lambda p: "参考：一路的长期上限为 {cap} A × 220 V × 80%＝{lim:,} 瓦，现有 {now:,} 瓦，所以 3 个设备合计不超过 {left} 瓦才可以加。按铭牌算是最大值，实际用电通常较低".format(**_load(p)),
            "3 个设备的输入功率、合计、断一路后的总功率、结论", False)
    if k == 1:
        def stmt(p):
            d = _ups(p)
            return ("用带电池的笔记本或手机演练一次市电中断。只拔插充电器，不拆电池。\n"
                    "录像里要看到：① 充电时的状态和电量；② 拔掉充电器，设备没有中断，指出画面上哪里显示已改用电池；③ 至少 2 分钟后再读一次电量，说明为什么不能只凭这两个读数准确推算还能用多久；④ 接回充电器，确认恢复充电。\n"
                    f"再按这份记录判断：机房市电中断后，UPS 电池一共可以撑 {d['total']} 分钟，已过 {d['past']} 分钟，发电机仍未启动；服务器有序关机要 {d['need']} 分钟，另外必须留 5 分钟余量。\n"
                    "⑤ 当场算出剩余时间，说明现在要不要开始关机，并口头上报一次：时间、现象、剩余时间、需要谁来。不可以自己去修发电机或打开 UPS。\n"
                    "下方填写：两次电量、剩余时间、要不要马上关机。")
        return _task("动手题：市电中断演练", stmt, [
            "看得到从充电改用电池、再恢复充电，两次电量都有读数",
            "剩余时间算对，要不要马上关机的结论符合规定",
            "上报内容完整，说明发电机和 UPS 要由持证或专业人员处理",
        ], lambda p: "参考：剩 {left} 分钟，关机加余量要 {n} 分钟，{c}".format(left=_ups(p)["left"], n=_ups(p)["need"] + 5,
                                                            c="应马上开始有序关机并上报" if _ups(p)["start"] else f"还有 {_ups(p)['left'] - _ups(p)['need'] - 5} 分钟可以等，但要先上报并准备关机"),
            "两次电量、剩余时间、要不要马上关机", False)

    def stmt(p):
        d = _feed(p)
        rows = [f"S{i + 1}：{w:,} 瓦，" + (f"两条线都接 {d['road']} 路" if i == d["bad"] else "两条线分别接 A 路和 B 路") for i, w in enumerate(d["ws"])]
        return (f"用纸片和绳子（不接电）摆出一个机柜的双路供电，演示一路断电。电压 {VOLT} V，每路上限 {d['cap']} A。\n{_lines(rows)}\n"
                f"录像里要看到：① 写好 A、B 两路和 4 台服务器的纸片，按材料用绳子连好；② 动手前先指出哪里接得不对；③ 拿掉 {d['road']} 路，逐台说明还有没有电；"
                f"④ 手写算出 {d['other']} 路这时的电流，和上限比较；⑤ 说明发现这种接法应该怎样上报、由谁来改。\n"
                "下方填写：哪台接错、断电后哪台没电、另一路的电流和是否超过上限。")

    def expect(p):
        d = _feed(p)
        return (f"参考：S{d['bad'] + 1} 两条线都接在 {d['road']} 路，{d['road']} 路断电后只有它没电；其余 3 台全部由 {d['other']} 路供电，"
                f"约 {d['amps']:.1f} A，{'超过' if d['over'] else '没有超过'}上限 {d['cap']} A")
    return _task("动手题：双路供电断一路", stmt, [
        "连线和材料一致，并指出了接错的那一台",
        "断一路后哪台没电、另一路的电流都算对，和上限比较的结论正确",
        "说明先上报、按变更流程由有资格的人改接，没有建议自己直接改",
    ], expect, "哪台接错、哪台没电、另一路的电流", False)


# ---------------- E1-3 製冷識別 ----------------
def _cool(p: dict) -> dict:
    """機櫃溫度表：一個進風過熱（熱風回流或送風不足），一個進出風溫差過大（風量不足或負載高），其餘正常。"""
    r = _rng(p, "cool")
    names = r.sample([f"{x}{i:02d}" for x in "ABC" for i in range(1, 9)], 4)
    ins = [r.randint(21, 24) for _ in range(4)]
    dts = [r.randint(11, 13) for _ in range(4)]
    hot, wide = r.sample(range(4), 2)
    ins[hot], dts[wide] = r.randint(30, 33), r.randint(21, 24)
    return {"rows": [f"{n}：进风 {a}°C，出风 {a + d}°C" for n, a, d in zip(names, ins, dts)], "hot": names[hot], "wide": names[wide], "dt": dts[wide]}


def _leak(p: dict) -> dict:
    """漏液題：壓力按固定速度下降，算還有多久到下限。"""
    r = _rng(p, "leak")
    rate, mins, more = r.randint(3, 8), r.choice([5, 8, 10]), r.randint(4, 12)
    p1 = r.randint(28, 34) * 10
    t = r.randint(1, 4) * 60 + r.randint(5, 40)
    return {"rate": rate, "mins": mins, "more": more, "p1": p1, "p2": p1 - rate * mins, "low": p1 - rate * (mins + more),
            "t1": f"{t // 60:02d}:{t % 60:02d}", "t2": f"{(t + mins) // 60:02d}:{(t + mins) % 60:02d}", "cdu": f"CDU-{r.randint(1, 6)}"}


def _e13(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            return ("给自己的电脑测一次进风和出风温度，再判断一张机柜温度表。需要一支温度计（十几元的电子温度计就可以）。不要堵住电脑的风口，也不要把温度计伸进机器里。\n"
                    "录像里要看到：① 指出电脑从哪里进风、从哪里出风；② 分别在室内、进风口、出风口外面测，等读数稳定再念，手写记录；③ 算出进出风的温差，说明它代表什么。\n"
                    f"机柜温度表（负载相近，要求进风不超过 27°C）：\n{_lines(_cool(p)['rows'])}\n④ 指出哪两个机柜有问题，各自可能的原因和下一步查什么。\n"
                    "下方填写：三个温度、温差，和两个有问题的机柜。")
        return _task("动手题：测进出风温度", stmt, [
            "三个位置都测了，读数稳定后才记录，没有堵住风口",
            "温差算对，说明是机器散出的热被风带走",
            "两个有问题的机柜都找对，原因和下一步说得通",
        ], lambda p: "参考：{hot} 进风过热，先查热风回流、盲板和冷风送风；{wide} 进风正常但温差有 {dt}°C，先查风扇、滤网和风道，看风量够不够".format(**_cool(p)), "三个温度、温差、两个有问题的机柜", False)
    if k == 1:
        def stmt(p):
            r = _rng(p, "box")
            used = sorted(r.sample(range(1, 9), 4))
            return ("用纸箱做一个小机柜，看热风怎样回流。需要纸箱、小风扇（USB 风扇就可以）、薄纸条和硬纸片。不要用加热的东西。\n"
                    f"在纸箱正面画 8 个等高的格子，从下往上是 U1–U8。{'、'.join(f'U{u}' for u in used)} 有设备，用硬纸片封上代表设备；其余先开口。风扇放在箱子里，从正面往背面吹。\n"
                    "录像里要看到：① 格子和开口与要求一致；② 在正面每个开口和背面各放纸条，指出风往哪里走；③ 用硬纸片当盲板，把空格封上，只留风扇前面的进风口，再看一次；④ 比较前后，看不出变化也要如实说；"
                    "⑤ 说明真机柜为什么要装盲板，冷通道和热通道各在哪一面。\n"
                    "下方填写：哪几格要装盲板、前后看到的分别。")

        def expect(p):
            used = sorted(_rng(p, "box").sample(range(1, 9), 4))
            return f"参考：要装盲板的是 {'、'.join(f'U{u}' for u in range(1, 9) if u not in used)}；冷通道在设备正面（进风），热通道在背面（出风）；模型简单，看不出明显分别但如实说明也可以"
        return _task("动手题：纸箱机柜看气流", stmt, [
            "格子位置和本次要求一致，盲板装对了位置",
            "用纸条看了封上前后的气流，如实说明看到的结果",
            "说对了盲板的作用，以及冷、热通道的位置",
        ], expect, "哪几格要装盲板、前后的分别", False)

    def stmt(p):
        d = _leak(p)
        return ("演练一次液冷漏液的发现和上报。在没有插座和电器的地方，用托盘放一小滩清水代表漏液，另备毛巾、胶带或绳子、一张纸。\n"
                f"同一时间的记录（虚构）：{d['cdu']} 的压力 {d['t1']} 是 {d['p1']} kPa，{d['t2']} 是 {d['p2']} kPa；低于 {d['low']} kPa 会自动停机。\n"
                "录像里要看到：① 发现后先停在外面看，说明不能踩、不能伸手去摸的原因；② 围出隔离区，写一张警示牌；③ 在不跨进去的情况下拍照记录；④ 手写算出每分钟下降多少，按这个速度还有几分钟到停机线；"
                "⑤ 口头上报：时间、位置、现象、读数、已经做了什么、需要谁来；⑥ 说明哪些事不能自己做。\n"
                "下方填写：下降速度、还有几分钟、上报的内容。")
    return _task("动手题：漏液发现与上报演练", stmt, [
        "先保证人安全再记录：没有踩进或伸手去摸，隔离区和警示牌都做了",
        "下降速度和剩余时间算对",
        "上报内容完整，说明关阀、断电和维修要由有资格的人做",
    ], lambda p: "参考：每分钟下降 {rate} kPa，从 {t2} 算起约 {more} 分钟到 {low} kPa；漏液旁可能有带电设备，不能触碰".format(**_leak(p)), "下降速度、还有几分钟、上报的内容", False)


# ---------------- E1-4 GPU 健康檢查（不需要 GPU 服務器） ----------------
BENCH = "python3 -c \"import time;t=time.time();sum(i*i for i in range(20000000));print(round(time.time()-t,2))\""


def _bench(p: dict) -> dict:
    """8 張卡成績：中位數 95% 為合格線，1–2 張不合格；沒有剛好壓線的。"""
    r = _rng(p, "bench")
    base = r.randint(18, 40) * 10
    s = [base + r.randint(-3, 3) for _ in range(8)]
    for i in r.sample(range(8), r.randint(1, 2)):
        s[i] = round(base * r.uniform(.78, .9))
    line = statistics.median(s) * .95
    return {"s": s, "med": statistics.median(s), "line": line, "bad": [i for i, x in enumerate(s) if x < line]}


def _cards(p: dict) -> dict:
    """8 張卡的 CSV（滿載時導出）；ans1／ans2＝改規則前後應標出的卡。"""
    r = _rng(p, "cards")
    lim, lim2 = r.randint(82, 85), r.randint(74, 77)
    temp = [r.randint(60, lim2 - 2) for _ in range(8)]
    width, ecc = [16] * 8, [0] * 8
    a, b, c, d, e = r.sample(range(8), 5)
    temp[a], temp[b], temp[c] = lim + r.randint(1, 5), lim2 + r.randint(0, 3), lim2 + r.randint(0, 3)
    width[d], ecc[e] = r.choice([4, 8]), r.randint(1, 4)
    rows = [f"{i},{temp[i]},{r.randint(640, 700)},{width[i]},{ecc[i]}" for i in range(8)]
    return {"csv": ["index,temp_c,power_w,pcie_width,ecc_uncorrected"] + rows, "lim": lim, "lim2": lim2,
            "ans1": sorted([a, d, e]), "ans2": sorted([a, b, c, d, e])}


def _mesh(p: dict) -> dict:
    """4 台機器兩兩測速（Gb/s）：整台慢（三條都低）或只有一條連線慢。"""
    r = _rng(p, "mesh")
    n = r.sample(range(11, 60), 4)
    whole, x, y = r.random() < .5, *r.sample(range(4), 2)
    rows = []
    for i in range(4):
        for j in range(i + 1, 4):
            slow = x in (i, j) if whole else {i, j} == {x, y}
            rows.append(f"N{n[i]}—N{n[j]}：{r.randint(182, 196) if slow else r.randint(372, 390)}")
    return {"rows": rows, "solo": "、".join(f"N{m} {r.randint(97, 101)} 分" for m in n), "whole": whole, "x": f"N{n[x]}", "y": f"N{n[y]}"}


def _e14(k: int) -> LiveTask:
    if k == 0:
        def stmt(p):
            d = _bench(p)
            return ("不需要 GPU 服务器：用自己的电脑学做压力测试，再判断一组显卡成绩。\n"
                    f"① 在自己的电脑上连续跑 5 次同一个测试，记下每次用时。可以用现成的测试软件，也可以用这一行：\n{BENCH}\n"
                    "② 另外开几个程序占用电脑，再跑 2 次；③ 算出前 5 次的中位数，说明后 2 次慢了多少、为什么测试时要保持环境一样；\n"
                    f"④ 一台 8 卡服务器的测试得分如下（越高越好），合格线是中位数的 95%：\n{'、'.join(f'{i} 号 {x}' for i, x in enumerate(d['s']))}\n用表格或几行程序当场算出中位数、合格线和不合格的卡；"
                    "⑤ 说明对不合格的卡接下来查什么，才能分清是散热、插槽还是卡本身的问题。\n"
                    "录像里要看到以上各步。下方填写：自己的 7 次用时、显卡的中位数和合格线、不合格的是哪几张。")

        def expect(p):
            d = _bench(p)
            return f"参考：中位数 {d['med']:g}，合格线 {d['line']:.1f}，不合格的是 {'、'.join(f'{i} 号' for i in d['bad'])}；下一步看温度、功耗和降频，再和正常的卡对调插槽复测"
        return _task("上机题：压力测试与合格线", stmt, [
            "在自己的电脑上真的跑了 7 次，用时有记录，看得出负载的影响",
            "中位数、合格线和不合格的卡都算对，是当场算出来的",
            "下一步的检查能分清散热、插槽和卡本身，没有直接说换卡",
        ], expect, "自己的 7 次用时、中位数、合格线、不合格的卡", True)
    if k == 1:
        def stmt(p):
            d = _cards(p)
            return ("不需要 GPU 服务器：做一个检查显卡状态的小工具，语言不限。把下面的内容存成 gpu.csv（满载时导出的 8 张卡状态，虚构）：\n" + "\n".join(d["csv"]) + "\n"
                    f"规则：温度达到 {d['lim']}°C、PCIe 宽度小于 16、不可纠正的 ECC 错误大于 0，符合任何一条就标出来，并写明原因。再改一次规则：温度门槛改为 {d['lim2']}°C，其余不变。\n"
                    "录像里要看到：① 工具当场运行，列出有问题的卡和原因；② 改门槛时改了哪里，再跑一次；③ 故意把一行的温度删空，工具要提示数据缺失，不能当成正常；④ 打开 gpu.csv 手工核对一张；"
                    "⑤ 说明宽度变小和 ECC 错误各要先查什么。\n"
                    "下方填写：两次各标出哪几张、原因、手工核对的是哪一张。")
        return _task("上机题：检查显卡状态的小工具", stmt, [
            "两次标出的卡和原因都正确，是工具当场运行出来的",
            "数据缺失时有提示，没有当成正常",
            "手工核对了一张；宽度变小先查插槽和接触，ECC 错误先导出记录再安排检修",
        ], lambda p: "参考：第一次标出 {}；改为 {}°C 后标出 {}".format("、".join(f"{i} 号" for i in _cards(p)["ans1"]), _cards(p)["lim2"], "、".join(f"{i} 号" for i in _cards(p)["ans2"])),
            "两次各标出哪几张、原因、核对的是哪一张", True)

    def stmt(p):
        d = _mesh(p)
        return ("不需要 GPU 服务器：判断多机训练为什么慢，再在自己的电脑上测一次速度。\n"
                f"4 台机器单独测试都正常（合格线 95 分）：{d['solo']}。两两之间的网络速度如下，应有约 400 Gb/s：\n{_lines(d['rows'])}\n"
                "录像里要看到：① 把 6 个结果整理成 4×4 的表，标出慢的格子；② 根据表说明是某一台机器的问题，还是某一条连接的问题，依据是什么；③ 说明接下来先查什么、怎样用对调来确认；"
                "④ 在自己的电脑上连续测 3 次速度（复制同一个大文件，或用 iperf3 测本机），记录 3 次结果，说明为什么不能只测一次。\n"
                "下方填写：问题在哪里、依据、下一步，和自己测的 3 次结果。")

    def expect(p):
        d = _mesh(p)
        return ("参考：" + (f"和 {d['x']} 相连的 3 个结果都只有一半，其他正常，问题在 {d['x']} 这一端（网卡、线缆、交换机端口或设置）" if d["whole"] else
                          f"只有 {d['x']} 和 {d['y']} 之间慢，它们和别的机器都正常，所以不是整台机器的问题，应查这两台之间经过的路径") + "；单机成绩正常，先不用查显卡")
    return _task("上机题：多机训练变慢查哪里", stmt, [
        "表格整理正确，慢的格子都标对",
        "分清了是一台机器还是一条连接的问题，依据来自数据",
        "下一步先查网络再查显卡，并在自己的电脑上真的测了 3 次",
    ], expect, "问题在哪里、依据、下一步、自己的 3 次结果", True)


_MAKE: dict[str, Callable[[int], LiveTask]] = {"E0-1": _e01, "E0-2": _e02, "E0-3": _e03, "E0-4": _e04, "E0-5": _e05,
                                               "E1-1": _e11, "E1-2": _e12, "E1-3": _e13, "E1-4": _e14}
OPS: dict[str, LiveTask] = {f"{s.lower().replace('-', '')}_{k + 1}": f(k) for s, f in _MAKE.items() for k in range(3)}


def keys_of(skill: str) -> list[str]:
    """該技能的 3 個現場題鍵。"""
    return [k for k in OPS if k.startswith(skill.lower().replace("-", "") + "_")]


def notice(skill: str) -> str:
    """技能頁的考試說明。"""
    if skill in HANDS:
        return "先过一道选择题，再做动手题：当场拿到任务，用自己的旧电脑或家里的小物件操作并连续录像，限时 2 小时。没有进过机房也能考，通过只证明基本动手和判断能力"
    return "先过一道选择题，再做上机题：当场拿到材料，在自己的电脑或虚拟机上做完并录屏，限时 2 小时。没有机房设备也能考，通过只证明基本操作和判断能力"


def seed(conn: Connection) -> dict[str, list[int]]:
    """冪等建題並把待審的直接上架（後台下架過的不動）；返回 {技能: 題目 id}。"""
    from . import qbank
    from .models import Question

    out = {s: live_task.seed_questions(conn, s, ACTOR, keys_of(s), "ELIVE") for s in SKILLS}
    for qid in (i for v in out.values() for i in v):
        if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
            qbank.review(conn, qid, "approve", ACTOR, "前期免审")
    return out


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
