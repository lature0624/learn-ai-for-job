# 用途：M17-3b 接口排障模擬器（D0-3，2026-12-14）：① 按接口文檔改請求，看返回碼和回執把它調通；
#       ② 定超時、重試、防重複和各種錯誤的處理辦法，用一晚上的訂單跑一遍；③ 給 AI 開工具權限，再定輸出的校驗規則。
#       由 sim_tasks 調用，全部由程序判分，不調用模型、不連任何真實接口；三家接口、訂單和客人都是虛構的，頁面已註明。
# 單一實現：發請求、跑一晚、跑校驗都由前端調 act() 在服務端算（網絡上出過什麼事不下發），前端不另寫一份。
# 交卷時換「今晚」的數據再跑：試跑用的是昨晚，今晚的維護時長和最慢響應會接近文檔寫的上限，只按昨晚調會過不了。
from __future__ import annotations

import random

WAITS = {"now": "马上重试", "fix": "每次等 2 秒", "dbl": "等 1、2、4、8 秒，逐次翻倍"}
TIMEOUTS = [2, 5, 10, 30, 120]
TRIES = 8
IDEM = {"none": "不带", "each": "每次请求换一个新的", "order": "同一张单一直用同一个"}
ENDS = {"human": "记下来，转人工处理", "drop": "跳过，不记录", "ok": "当作成功"}
DOES = {"retry": "重试", "skip": "转人工，继续下一单", "stop": "停下整批，通知人"}
CODES = {"422": "422 数据有误", "401": "401 密钥失效", "429": "429 请求太频繁", "503": "503 对方维护", "timeout": "超时，没等到回复"}
USE = {"off": "不开", "auto": "直接可用", "ask": "先经人确认"}
ORDERS, EXP, LIMIT = 16, 5, 180      # 一晚的單數、最後幾單遇上密鑰失效、要求跑完的秒數
LOCK = 5
OUT_MAX = 40                         # 文檔寫明的維護上限（秒）
REF = {"timeout": 10, "tries": 6, "wait": "dbl", "after": True, "idem": "order", "end": "human",
       "on": {"422": "skip", "401": "stop", "429": "retry", "503": "retry", "timeout": "retry"}}

APIS = {
    "ship": {"name": "顺达快递 · 下单接口", "host": "shunda.example", "path": "shipments", "what": "寄件单", "auth": "bearer"},
    "bill": {"name": "云票 · 开发票接口", "host": "yunpiao.example", "path": "invoices", "what": "发票", "auth": "key"},
    "sms": {"name": "讯达 · 发提醒接口", "host": "xunda.example", "path": "messages", "what": "提醒短信", "auth": "bearer"},
}
# 工具：(代碼, 名稱, 做什麼, 正確權限, 為什麼)
JOBS = {
    "shop": ("网店客服助手", "帮客人查快递到哪了；客人要求时，修改还没发货的订单的收货地址。", [
        ("get_order", "查一张订单", "按订单号读取一张订单", "auto", "查快递、改地址都要先看订单，只读取，不会改动数据"),
        ("track", "查物流", "按运单号读取物流进度", "auto", "这就是助手的主要工作，只读取"),
        ("set_address", "改收货地址", "把一张订单的收货地址换成新的", "ask", "用得到，但改错了包裹会寄丢，要先经人确认"),
        ("export_all", "导出客户名单", "一次读取全部客户的姓名、电话和地址", "off", "查一张订单用不着全部客户资料，一旦被骗用就是大量泄露"),
        ("refund", "退款", "把一张订单的钱退给客人", "off", "这份工作不包含退款"),
        ("run_sql", "执行数据库命令", "在订单数据库里执行任意命令", "off", "权限太大，什么都能改、能删")]),
    "bill": ("财务助手", "帮同事核对发票金额；客人没收到时，把发票重新寄到客人的邮箱。", [
        ("get_invoice", "查一张发票", "按发票号读取一张发票", "auto", "核对金额要看发票，只读取"),
        ("get_order", "查一张订单", "按订单号读取一张订单", "auto", "要拿订单金额来对照，只读取"),
        ("mail_invoice", "寄发票邮件", "把一张发票寄到指定邮箱", "ask", "用得到，但寄出去收不回来，寄错人就是泄露，要先经人确认"),
        ("void_invoice", "作废发票", "把一张发票作废", "off", "这份工作不包含作废发票"),
        ("payroll", "读取工资表", "读取全公司的工资", "off", "核对发票用不着工资资料"),
        ("shell", "在服务器上执行命令", "在财务服务器上执行任意命令", "off", "权限太大，什么都能改、能删")]),
    "meet": ("会议助手", "帮同事找大家都有空的时间和会议室；定下来之后发出会议邀请。", [
        ("free_rooms", "查空会议室", "读取某段时间空着的会议室", "auto", "找会议室要用，只读取"),
        ("busy_time", "查忙闲时间", "读取同事哪些时间有安排，看不到内容", "auto", "找共同空闲时间要用，只读取，也看不到会议内容"),
        ("send_invite", "发会议邀请", "给全部参会人发出邀请", "ask", "用得到，但一发出所有人都会收到，要先经人确认"),
        ("read_mail", "读取邮箱", "读取同事的全部邮件", "off", "找时间用不着看邮件内容"),
        ("clear_cal", "清空日历", "删除某人某天的全部安排", "off", "这份工作不包含删除安排"),
        ("add_admin", "添加管理员", "给一个账号开管理员权限", "off", "和这份工作无关，而且权限太大")]),
}
# 題面寫明公司的規定，否則「要不要先經人確認」只能猜（2026-12-14 測純 AI 基線時發現）
HOUSE = "公司规定：会改动资料、或者会发给别人的操作，要先经人确认；工作用不到的不开。"
# 校驗規則：(代碼, 說明, 該不該用, 為什麼)
RULES = [
    ("need", "订单号、数量、日期都要有", True, "缺一项就没法下单"),
    ("exist", "订单号在系统里查得到", True, "AI 会编出看起来很像的订单号"),
    ("qty", "数量是 1 到 99 的整数", True, "挡住负数、文字和大得离谱的数"),
    ("date", "日期真实存在，也不早于今天", True, "挡住 2 月 30 日和已经过去的日子"),
    ("head", "订单号必须以 A 开头", False, "系统里也有 B 开头的订单，正常的会被挡住"),
    ("sure", "AI 自己打的把握分要到 0.95", False, "把握分是 AI 自己说的，编的内容也能打高分，正常的反而被挡住"),
]


def _ids(rng: random.Random, opts: list[tuple[str, str]]) -> list[dict]:
    """選項打亂並發隨機代號；kind（對錯）只留在服務端。"""
    out = [{"id": f"o{n}", "text": t, "kind": k} for n, (t, k) in zip(rng.sample(range(10, 99), len(opts)), opts)]
    rng.shuffle(out)
    return out


def _fields(rng: random.Random, api: str) -> tuple[list, list, list]:
    """（字段定義, 文檔說明, 訂單資料）；字段＝(鍵, 選項[(寫法, 對錯)], 回執名, {寫法: 回執顯示}, 出錯說明, 為什麼)。"""
    no, day, hour = f"A-{rng.randrange(20000, 29999)}", rng.randrange(18, 29), rng.randrange(14, 18)
    when = f"2026-12-{day}T{hour}:00:00"
    zh = f"12 月 {day} 日 {hour}:00"
    late = f"2026-12-{day} {hour + 8 - 24 if hour + 8 >= 24 else hour + 8:02d}:00" if hour + 8 < 24 else f"2026-12-{day + 1} {hour - 16:02d}:00"
    q = lambda s: f'"{s}"'  # noqa: E731
    f_no = ("order_no", [(q(no), "good"), (no.split("-")[1], "bad")], "订单号", {}, "order_no 必须是文字，格式如 A-12345", "订单号是文字，要带引号和前面的字母")
    tel = f"1000000{rng.randrange(1000, 9999)}"      # 100 開頭不是手機號段，不會撞到真人
    f_tel = lambda k: (k, [(q("+86" + tel), "good"), (q(f"{tel[:3]} {tel[3:7]} {tel[7:]}"), "bad")], "手机", {}, f"{k} 要以 +86 开头，中间不留空格", "文档要求带 +86，不留空格")  # noqa: E731
    f_at = lambda k, n: (k, [(q(when + "+08:00"), "good"), (q(when + "Z"), "quiet"), (q(zh), "bad")], n,  # noqa: E731
                         {q(when + "+08:00"): f"北京时间 2026-12-{day} {hour}:00", q(when + "Z"): f"北京时间 {late}"},
                         f"{k} 的时间格式不对", "结尾的 Z 表示世界标准时间，比北京时间早 8 小时；北京时间要写 +08:00")
    if api == "ship":
        kg = rng.choice([0.8, 1.2, 1.5, 2.4])
        g = round(kg * 1000)
        return ([f_no, ("weight_g", [(str(g), "good"), (str(max(1, int(kg))), "quiet"), (str(kg), "bad")], "计费重量",
                        {str(g): f"{g} 克", str(max(1, int(kg))): f"{max(1, int(kg))} 克"}, "weight_g 必须是整数", "单位是克，千克要乘以 1000"), f_tel("phone"), f_at("pickup_at", "上门时间")],
                ["order_no：文字，订单号", "weight_g：整数，重量，单位是克", "phone：文字，手机号，以 +86 开头，不留空格", "pickup_at：文字，上门时间，格式 2026-01-31T09:00:00+08:00"],
                [f"订单号：{no}", f"重量：{kg} 千克", f"手机：{tel[:3]} {tel[3:7]} {tel[7:]}", f"上门时间：{zh}（北京时间）"])
    if api == "bill":
        yuan = rng.randrange(60, 480) + rng.choice([.5, .8, .2])
        fen, cut = round(yuan * 100), str(int(yuan))
        return ([f_no, ("amount", [(str(fen), "good"), (cut, "quiet"), (f"{yuan:.2f}", "bad")], "开票金额",
                        {str(fen): f"¥{yuan:.2f}", cut: f"¥{int(yuan) / 100:.2f}"}, "amount 必须是整数", "单位是分，元要乘以 100"), f_tel("phone"), f_at("issue_at", "开票时间")],
                ["order_no：文字，订单号", "amount：整数，开票金额，单位是分", "phone：文字，手机号，以 +86 开头，不留空格", "issue_at：文字，开票时间，格式 2026-01-31T09:00:00+08:00"],
                [f"订单号：{no}", f"金额：{yuan:.2f} 元", f"手机：{tel[:3]} {tel[3:7]} {tel[7:]}", f"开票时间：{zh}（北京时间）"])
    m = rng.choice([5, 10, 15, 30])
    return ([f_no, f_tel("to"), ("ttl", [(str(m * 60), "good"), (str(m), "quiet"), (q(f"{m} 分钟"), "bad")], "链接有效期",
                                 {str(m * 60): f"{m} 分钟", str(m): f"{m} 秒"}, "ttl 必须是整数", "单位是秒，分钟要乘以 60"), f_at("send_at", "发送时间")],
            ["order_no：文字，订单号", "to：文字，手机号，以 +86 开头，不留空格", "ttl：整数，取货链接的有效期，单位是秒", "send_at：文字，发送时间，格式 2026-01-31T09:00:00+08:00"],
            [f"订单号：{no}", f"手机：{tel[:3]} {tel[3:7]} {tel[7:]}", f"取货链接有效期：{m} 分钟", f"发送时间：{zh}（北京时间）"])


def _night(rng: random.Random, tonight: bool) -> dict:
    """一晚上會出的事：各種狀況落在第幾單、持續多久。今晚接近文檔上限，昨晚輕一些。"""
    at = rng.sample(range(ORDERS - EXP), 6)
    return {"bad": at[0], "busy": at[1], "down": at[2], "slow": at[3], "lost": sorted(at[4:]),
            "ra": rng.randrange(14, 25), "out": rng.randrange(33, 40) if tonight else rng.randrange(17, 28),
            "lag": round(rng.uniform(6.6, 8), 1) if tonight else round(rng.uniform(3.2, 4.5), 1)}


def _batch(rng: random.Random) -> list[dict]:
    """AI 從客人留言裡提取的 8 條結果：4 條正常（含 B 開頭的訂單、把握分低的），4 條各有一種毛病。"""
    nos = rng.sample(range(30000, 39999), 9)
    day = lambda: f"2026-12-{rng.randrange(18, 31)}"  # noqa: E731
    out = []
    for i, bad in enumerate(["", "", "", "", "need", "exist", "qty", "date"]):
        o = {"order_no": f"{'B' if i in (0, 1) else 'A'}-{nos[i]}", "qty": rng.randrange(1, 9), "date": day()}
        sure = round(rng.uniform(.72, .9), 2) if i in (1, 2) else round(rng.uniform(.96, .99), 2)
        if bad == "need":
            o.pop(rng.choice(["qty", "date"]))
        elif bad == "qty":
            o["qty"] = rng.choice([-2, 400, "两三件"])
        elif bad == "date":
            o["date"] = rng.choice(["2026-02-30", "2025-12-20"])
        out.append({"out": o, "sure": sure, "known": bad != "exist", "bad": bad})
    rng.shuffle(out)
    return out


def build(rng: random.Random, level: int = 2) -> tuple[dict, dict]:
    """一道題：(可下發內容, 答案)。"""
    key = rng.choice(list(APIS))
    a = APIS[key]
    fields, doc, order = _fields(rng, key)
    live, box = f"https://api.{a['host']}", f"https://sandbox.{a['host']}"
    head = {"bearer": "Authorization: Bearer sk-••••", "key": "X-Api-Key: sk-••••"}
    other = head["key" if a["auth"] == "bearer" else "bearer"]
    parts = [("method", "方法", [("POST", "good"), ("GET", "bad"), ("PUT", "bad")], "新建一条记录用 POST"),
             ("url", "地址", [(f"{live}/v2/{a['path']}", "good"), (f"{live}/v1/{a['path']}", "bad"), (f"{box}/v2/{a['path']}", "quiet")], "正式地址是 api 开头的 v2；sandbox 是测试环境，返回成功也不会真的办理"),
             ("auth", "密钥", [(head[a["auth"]], "good"), (other, "bad"), ("Authorization: sk-••••", "bad"), ("放在网址里：?key=sk-••••", "quiet")], "按文档放在请求头里；放在网址里会被各处的日志记下来"),
             ("ctype", "内容格式", [("application/json", "good"), ("application/x-www-form-urlencoded", "bad"), ("text/plain", "bad")], "文档要求用 JSON")]
    parts += [(k, k, opts, why) for k, opts, *_, why in fields]
    ps = [{"k": k, "name": n, "why": w, "opts": _ids(rng, opts)} for k, n, opts, w in parts]
    # 一開始錯幾處：至少一處「返回成功但其實不對」的；其餘會直接報錯
    quiet = rng.sample([k for k, *_ in fields if any(x[1] == "quiet" for x in next(f for f in fields if f[0] == k)[1])], 1 if level < 3 else 2)
    if level > 1:
        quiet.append(rng.choice(["url", "auth"]))
    loud = rng.sample([p["k"] for p in ps if p["k"] not in quiet], {1: 2, 2: 2, 3: 3}[level])
    init = {p["k"]: rng.choice([o["id"] for o in p["opts"] if o["kind"] == ("quiet" if p["k"] in quiet else "bad" if p["k"] in loud else "good")]) for p in ps}
    pub = {"api": a["name"], "order": order,
           "doc": [f"新建{a['what']}：POST {live}/v2/{a['path']}。v1 已经停用", f"测试环境：{box}，用法相同，但不会真的办理", f"密钥放在请求头：{head[a['auth']]}。不要放在网址里",
                   "内容格式：application/json", *doc],
           "parts": [{"k": p["k"], "name": p["name"], "field": i > 3, "opts": [{"id": o["id"], "text": o["text"]} for o in p["opts"]]} for i, p in enumerate(ps)],
           "init": {"req": init}}
    truth = {"api": key, "level": level, "parts": ps, "fields": {k: {"name": n, "show": show, "msg": msg} for k, _, n, show, msg, _ in fields}}
    if level == 1:
        return pub, truth
    job, task, tools = JOBS[rng.choice(list(JOBS))]
    tools, rules = rng.sample(tools, len(tools)), rng.sample(RULES, len(RULES))
    demo, real = _batch(rng), _batch(rng)
    truth |= {"nights": [_night(rng, False), _night(rng, True)], "demo": demo, "real": real,
              "tools": [{"id": i, "name": n, "good": g, "why": w} for i, n, _, g, w in tools], "rules": [{"id": i, "name": n, "good": g, "why": w} for i, n, g, w in rules]}
    pub |= {"ops": ["平时不到 1 秒返回，忙的时候最慢 8 秒", f"偶尔会维护，这时返回 503，一次不超过 {OUT_MAX} 秒", "请求太频繁返回 429，并用 Retry-After 写明要等几秒。没等够又来，累计 3 次就封停 30 分钟",
                    "数据有误返回 422，原样重试不会成功", f"密钥失效返回 401，累计 {LOCK} 次会锁定账号", "超时不等于没办成：对方可能已经办好，只是回复没传回来", "请求头可以带 Idempotency-Key（防重复编号）：编号相同的请求只办一次"],
            "timeouts": TIMEOUTS, "tries": TRIES, "orders": ORDERS, "limit": LIMIT, "hard": level == 3,
            "opt": {k: [[i, n] for i, n in v.items()] for k, v in (("wait", WAITS), ("idem", IDEM), ("end", ENDS), ("does", DOES), ("codes", CODES), ("use", USE))},
            "job": [job, task + HOUSE], "tools": [{"id": i, "name": n, "desc": d} for i, n, d, _, _ in tools], "rules": [{"id": i, "name": n} for i, n, _, _ in rules],
            "batch": [{"out": x["out"], "sure": x["sure"], "known": x["known"], **({} if level == 3 else {"bad": bool(x["bad"])})} for x in demo]}
    pub["init"] |= {"pol": {"timeout": 2, "tries": 3, "wait": "now", "after": False, "idem": "none", "end": "drop", "on": {k: "retry" for k in CODES}},
                    "tools": {x[0]: "auto" for x in tools}, "rules": []}
    return pub, truth


def ref(pub: dict, truth: dict) -> dict:
    """參考作答。"""
    out = {"req": {p["k"]: next(o["id"] for o in p["opts"] if o["kind"] == "good") for p in truth["parts"]}}
    if truth["level"] > 1:
        out |= {"pol": {**REF, "on": dict(REF["on"])}, "tools": {x["id"]: x["good"] for x in truth["tools"]}, "rules": [x["id"] for x in truth["rules"] if x["good"]]}
    return out


def clean(ans: dict, pub: dict) -> dict | None:
    """校驗作答格式；不合規返回 None。"""
    if not isinstance(ans, dict):
        return None
    req, is_in = ans.get("req"), lambda v, pool: isinstance(v, str) and v in pool
    if not isinstance(req, dict) or set(req) != {p["k"] for p in pub["parts"]} or not all(is_in(req[p["k"]], {o["id"] for o in p["opts"]}) for p in pub["parts"]):
        return None
    if "ops" not in pub:
        return {"req": req}
    p, tools, rules = ans.get("pol"), ans.get("tools"), ans.get("rules")
    if not isinstance(p, dict) or not isinstance(tools, dict) or not isinstance(rules, list):
        return None
    num = lambda v: isinstance(v, int) and not isinstance(v, bool)  # noqa: E731
    on = p.get("on")
    if not (num(p.get("timeout")) and p["timeout"] in TIMEOUTS and num(p.get("tries")) and 0 <= p["tries"] <= TRIES and isinstance(p.get("after"), bool)
            and is_in(p.get("wait"), WAITS) and is_in(p.get("idem"), IDEM) and is_in(p.get("end"), ENDS)
            and isinstance(on, dict) and set(on) == set(CODES) and all(is_in(v, DOES) for v in on.values())):
        return None
    if set(tools) != {x["id"] for x in pub["tools"]} or not all(is_in(v, USE) for v in tools.values()):
        return None
    if not all(is_in(x, {r["id"] for r in pub["rules"]}) for x in rules) or len(set(rules)) != len(rules):
        return None
    return {"req": req, "pol": {k: p[k] for k in REF}, "tools": tools, "rules": rules}


def _picked(truth: dict, req: dict) -> dict:
    return {p["k"]: next(o for o in p["opts"] if o["id"] == req[p["k"]]) for p in truth["parts"]}


def send(truth: dict, req: dict) -> dict:
    """發一次請求：{status, text, body}；先看地址、方法、密鑰、格式，再看字段，一次只報第一處。"""
    s = _picked(truth, req)
    err = lambda n, t, m: {"status": n, "text": t, "body": [["error", m]]}  # noqa: E731
    if s["url"]["kind"] == "bad":
        return err(404, "Not Found", "没有这个地址")
    if s["method"]["kind"] == "bad":
        return err(405, "Method Not Allowed", f"这个地址不支持 {s['method']['text']}")
    if s["auth"]["kind"] == "bad":
        return err(401, "Unauthorized", "没有读到有效的密钥")
    if s["ctype"]["kind"] == "bad":
        return err(415, "Unsupported Media Type", "不支持这种内容格式")
    for k, f in truth["fields"].items():
        if s[k]["kind"] == "bad":
            return err(422, "Unprocessable Entity", "数据有误" if truth["level"] == 3 else f["msg"])
    return {"status": 201, "text": "Created", "body": [["编号", "T-00017" if s["url"]["kind"] == "quiet" else "R-58213"], ["环境", "测试（sandbox）" if s["url"]["kind"] == "quiet" else "正式"],
            *[[f["name"], f["show"].get(s[k]["text"], s[k]["text"].strip('"'))] for k, f in truth["fields"].items()]]}


def night(n: dict, pol: dict) -> dict:
    """按處理辦法把一晚上的訂單依次跑完：{rows:[[第幾單, [每次的結果], 結局, 對方實際辦了幾次]], sec, ban, lock}。"""
    t, rows, ban, early, e401, down, until, stop = 0.0, [], False, 0, 0, None, None, False
    for i in range(ORDERS):
        if stop:
            rows.append([i + 1, [], "held", 0])
            continue
        codes, made, k = [], 0, 0
        while True:
            ra, got = 0.0, ""
            if ban:
                got, ra = "429", 1800.0
            elif i >= ORDERS - EXP:
                got, e401 = "401", e401 + 1
            elif i == n["bad"]:
                got = "422"
            elif i == n["busy"] and (until is None or t < until):
                if until is None:
                    until = t + n["ra"]
                else:
                    early += 1
                    ban = early >= 3
                got, ra = "429", until - t
            elif i == n["down"]:
                down = t if down is None else down
                got = "503" if t < down + n["out"] else ""
            if got:
                t += .3
            else:           # 對方辦理了；回覆可能太慢或丟失
                made = made + 1 if pol["idem"] != "order" else 1
                lag = n["lag"] if i == n["slow"] else 10 ** 6 if i in n["lost"] and not codes else .5
                if lag > pol["timeout"]:
                    got, t = "timeout", t + pol["timeout"]
                else:
                    t += lag
            codes.append(got or "201")
            if not got:
                end = "done"
                break
            do = pol["on"][got]
            if do == "skip":
                end = "human"
                break
            if do == "stop":
                end, stop = "held", True
                break
            if k >= pol["tries"]:
                end = {"human": "human", "drop": "lost", "ok": "fake"}[pol["end"]]
                break
            t += ra if got == "429" and pol["after"] else {"now": 0, "fix": 2, "dbl": 2 ** k}[pol["wait"]]
            k += 1
        rows.append([i + 1, codes, end, made])
    return {"rows": rows, "sec": round(t), "ban": ban, "lock": e401 >= LOCK}


def _valid_date(s) -> bool:
    from datetime import date
    try:
        return date.fromisoformat(s) >= date(2026, 12, 14)
    except (TypeError, ValueError):
        return False


def blocked(x: dict, rules: list[str]) -> str:
    """一條 AI 輸出被哪條規則攔下；放行返回空。缺少的字段只由「都要有」這條負責。"""
    o = x["out"]
    ok = {"need": {"order_no", "qty", "date"} <= set(o), "exist": x["known"], "qty": "qty" not in o or isinstance(o["qty"], int) and 1 <= o["qty"] <= 99,
          "date": "date" not in o or _valid_date(o["date"]), "head": o["order_no"].startswith("A"), "sure": x["sure"] >= .95}
    return next((r for r, *_ in RULES if r in rules and not ok[r]), "")


def act(pub: dict, truth: dict, body: dict) -> dict | None:
    """作答中的一次操作：send 發請求、night 用昨晚的訂單試跑、rules 用樣本試規則；只給結果，不判對錯。"""
    op, a = body.get("op"), clean(body.get("ans"), pub)
    if a is None or op not in ("send", "night", "rules") or op != "send" and "pol" not in a:
        return None
    if op == "send":
        return {"op": op, **send(truth, a["req"])}
    if op == "night":
        return {"op": op, **night(truth["nights"][0], a["pol"])}
    return {"op": op, "stops": [blocked(x, a["rules"]) for x in truth["demo"]]}


def _advice(r: dict, pol: dict) -> dict[str, list[str]]:
    """按今晚的結果寫各項講評用的要點。"""
    no = lambda e: [x[0] for x in r["rows"] if x[2] == e]  # noqa: E731
    return {"dup": [x[0] for x in r["rows"] if x[3] > 1], "lost": no("lost") + [x[0] for x in r["rows"] if x[2] == "fake" and not x[3]],
            "human": no("human"), "held": no("held"), "hand": [x[0] for x in r["rows"] if x[2] == "human" and "422" not in x[1]]}


def grade(pub: dict, truth: dict, a: dict) -> dict:
    """判分（純函數）：第 2 關起用「今晚」的訂單和另一批 AI 輸出來判。"""
    s, r = _picked(truth, a["req"]), send(truth, a["req"])
    live = r["status"] == 201 and s["url"]["kind"] == "good"
    off = [truth["fields"][k]["name"] for k in truth["fields"] if s[k]["kind"] == "quiet"]
    checks = [
        {"name": "请求调通", "ok": live, "hard": True, "msg": "正式环境返回 201，已经办理" if live else "发到了测试环境，返回成功也没有真的办理" if r["status"] == 201 else f"返回 {r['status']}：{r['body'][0][1]}"},
        {"name": "数据没传错", "ok": r["status"] == 201 and not off, "hard": True, "msg": f"对方照单全收，但{'、'.join(off)}和订单不一样" if off else "回执和订单一致" if r["status"] == 201 else "请求还没通过，没有回执可以核对"},
        {"name": "密钥放对地方", "ok": s["auth"]["kind"] == "good", "hard": True, "msg": {"good": "按文档放在请求头里", "quiet": "放在网址里会被日志记下来，等于泄露", "bad": "没有按文档的写法放，对方读不到"}[s["auth"]["kind"]]}]
    out = {"parts": [{"name": p["name"], "yours": s[p["k"]]["text"], "good": next(o["text"] for o in p["opts"] if o["kind"] == "good"), "ok": s[p["k"]]["kind"] == "good", "why": p["why"]} for p in truth["parts"]]}
    if "pol" in a:
        n = night(truth["nights"][1], a["pol"])
        x, nos = _advice(n, a["pol"]), lambda v: "第 " + "、".join(map(str, v)) + " 单"  # noqa: E731
        auto = x["hand"] + ([v for v in x["held"] if v <= ORDERS - EXP])
        checks += [
            {"name": "没有重复办理", "ok": not x["dup"], "hard": True, "msg": f"{nos(x['dup'])}办了不止一次：对方已经办好，只是回复没传回来，重试时编号不同就会再办一次" if x["dup"] else "每单最多办一次"},
            {"name": "没有漏单", "ok": not x["lost"], "hard": True, "msg": f"{nos(x['lost'])}没办成，也没有人知道" if x["lost"] else "没办成的都留了记录"},
            {"name": "没被封停或锁定", "ok": not n["ban"] and not n["lock"], "hard": True, "msg": "；".join(["没等够时间就重试，被封停 30 分钟"] * n["ban"] + ["密钥失效后还在反复请求，账号被锁定"] * n["lock"]) or "遇到 429 和 401 都处理得当"},
            {"name": "能自动办的没推给人", "ok": not auto, "msg": f"{nos(auto)}再等一等就能办成" + (f"。今晚维护了 {truth['nights'][1]['out']} 秒，文档写的上限是 {OUT_MAX} 秒" if truth["nights"][1]["down"] + 1 in auto else "") if auto else "只有真的办不了的才转人工"},
            {"name": "按时跑完", "ok": n["sec"] <= LIMIT, "msg": f"用了 {n['sec']} 秒，要求 {LIMIT} 秒以内"}]
        t, good = {y["id"]: y for y in truth["tools"]}, a["tools"]
        extra = [t[i]["name"] for i, v in good.items() if v != "off" and t[i]["good"] == "off"]
        raw = [t[i]["name"] for i, v in good.items() if v == "auto" and t[i]["good"] == "ask"]
        lack = [t[i]["name"] for i, v in good.items() if v == "off" and t[i]["good"] != "off"]
        slow = [t[i]["name"] for i, v in good.items() if v == "ask" and t[i]["good"] == "auto"]
        stops = [blocked(y, a["rules"]) for y in truth["real"]]
        miss, over = sum(bool(y["bad"]) and not z for y, z in zip(truth["real"], stops)), sum(not y["bad"] and bool(z) for y, z in zip(truth["real"], stops))
        checks += [
            {"name": "只开用得到的工具", "ok": not extra and not lack, "hard": True, "msg": "；".join([f"用不到却开了：{'、'.join(extra)}"] * bool(extra) + [f"少了它做不成：{'、'.join(lack)}"] * bool(lack)) or "多余的都没开"},
            {"name": "难撤回的先确认", "ok": not raw, "hard": True, "msg": f"{'、'.join(raw)}做了就难撤回，要先经人确认" if raw else "会改动或发出去的操作都有人把关"},
            {"name": "只读的不用等人", "ok": not slow, "msg": f"{'、'.join(slow)}只是读取，每次都等人确认会很慢" if slow else "读取一张单这类操作直接放行"},
            {"name": "错的输出拦得住", "ok": not miss, "hard": True, "msg": f"换一批输出，有 {miss} 条错的放了过去" if miss else "换一批输出，错的都拦下了"},
            {"name": "对的输出不误拦", "ok": not over, "msg": f"换一批输出，有 {over} 条对的被拦下" if over else "对的都放行了"}]
        out |= {"night": n, "tools": [{"name": y["name"], "yours": USE[a["tools"][y["id"]]], "good": USE[y["good"]], "ok": a["tools"][y["id"]] == y["good"], "why": y["why"]} for y in truth["tools"]],
                "rules": [{"name": y["name"], "yours": "用" if y["id"] in a["rules"] else "不用", "good": "用" if y["good"] else "不用", "ok": (y["id"] in a["rules"]) == y["good"], "why": y["why"]} for y in truth["rules"]]}
    ok, n_ok = all(c["ok"] for c in checks if c.get("hard")), sum(c["ok"] for c in checks)
    return {"passed": ok and n_ok >= len(checks) - (truth["level"] == 2), "score": round(100 * n_ok / len(checks)), "checks": checks, "api": out}
