# 用途：M11-7 實物現場題（qtype=live_task，kind=work）。日期：2026-12-07。
#       依據：AI與硬件技能板塊討論稿 v3「手工操作（焊接、接線、量測、裝配、現場排錯）＝實物現場題：平台當場給隨機任務，
#       用戶開視頻連續拍攝完成；多模態模型初判＋同行評審複核」。需要人手動操作的題不設純 AI 基線。
#       ① 題目：每個任務一個模板 LIVE-<task>-v1（kind=work、qtype=live_task、限時 LIVE_TIME_LIMIT_SEC），
#          content＝{task, stem, live:True, rubric（本題評審表）, deliverables:[連續錄像 1 段], process_required}；
#          seed_questions 冪等建題（status=pending，後台審核通過才下發）。開題受 TEST_LIVE_OPEN 開關控制（默認關）。
#       ② 開題當場給「本次參數」（引腳、電阻、電壓、針數…）和 4 位挑戰碼：均由 HMAC(JWT_SECRET, 作答 id) 派生，不存庫；
#          作答頁、AI 初判、評審員都按同一函數重算。用戶須把挑戰碼手寫在紙上，視頻開頭和結尾對著鏡頭出示。
#       ③ 上傳沿用 M4-3 uploads（成品只收 1 段視頻 ≤ LIVE_VIDEO_MB，過程照片選填）；交卷前機器檢查：恰好 1 段成品視頻、
#          時長在 [MIN_SEC, MAX_SEC]、填了量測讀數／說明。視頻元數據創建時間早於開題 → 只作疑點交評審員，不判不通過
#          （元數據可被改寫或抹去，不可靠）。
#       ④ 交卷後走作品題同一條路：AI 初判（grading，抽 LIVE_FRAMES 幀，含首尾幀看挑戰碼）只給評審員 → 同行評審／管理員
#          決定通過（評審表用本題 rubric，見 review._rubric）。
#       PRD 未寫明的口徑（限時 60 分鐘、視頻 60–600 秒、≤95MB、讀數只作參考）按保守做法，已記 PROJECT_STATUS 待提醒。
#       2026-12-14（M17-3b ④b）：路線 D 的上機題（材料當場給、錄屏）在 live_soft.SOFT，共用本模塊流程；取任務一律用 get_task。
#       2026-12-14（M17-8 ④b）：路線 E 的現場題在 live_ops.OPS，同樣共用；錄法、限時由 LiveTask 的 soft／rules／limit_sec 定。
#       2026-12-19（M17-9 ④）：路線 F 的上機題在 live_data.DATA，同上。
#       2026-12-20（M17-11 ④）：路線 G 的上機題在 live_ui.UI，同上；C0-3 在 live_fw.FW，C0-2、C0-4 在 live_hw.HW，C0-1 在 live_sch.SCH，B1-4 在 live_shot.SHOT（M17-12d／e）。
#       2026-12-28（用戶同意）：上機題（is_soft）取消挑戰碼和強制錄屏，改交成品文件（圖片／PDF／視頻）或鏈接＋簡短說明；
#          實物題（拍實物、焊接、接線）照舊連續拍攝。已入庫題目的評審表和成品清單用 refresh_soft 更新。
from __future__ import annotations

import hashlib
import hmac
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from .config import get_settings
from .models import Question, QuestionTemplate, Skill

QTYPE = "live_task"
LIVE_TIME_LIMIT_SEC = 60 * 60   # 保守口徑：拿到任務後 60 分鐘內拍完並交卷（當場完成，防止找人代做）
MIN_SEC = 60                    # 視頻最短 60 秒（太短不足以看清連續操作）
MAX_SEC = 600                   # 最長 10 分鐘（控制評審負擔和文件大小）
LIVE_VIDEO_MB = 95              # Cloudflare 單請求上限 100MB，留餘量
LIVE_FRAMES = 12                # AI 初判抽幀數（含首尾）
SOFT_NOTE_MIN = 10              # 上機題：結果和說明最少字數
NOTE_MIN = 2                    # 讀數／說明最少字數（只要求填了）
CODE_ALPHABET = "ACDEFHJKMNPRTUVWXY34679"  # 去掉易混字符（0/O、1/I/L、2/Z、5/S、8/B）
EARLY_TOL_SEC = 120             # 視頻創建時間早於開題超過此值才列疑點（手機時鐘誤差）

COMMON_RUBRIC = [
    "开头和结尾都对着镜头清楚出示了本次挑战码（手写纸条），且与题面一致",
    "全程一段连续拍摄，没有剪辑或跳切；双手操作过程清楚可见，能确认是本人现场完成",
]
SAFETY_RUBRIC = "操作安全规范（断电后再改接线、没有短路或烫伤风险的操作、工具使用正确）"


@dataclass(frozen=True)
class LiveTask:
    """一道現場題：標題、題面函數（參數→文字）、參數生成、本題評審表、讀數參考值函數。"""

    title: str
    make_params: Callable[[int], dict]
    statement: Callable[[dict], str]
    rubric: list[str]
    expect: Callable[[dict], str]
    note_hint: str
    soft: bool = False            # True＝錄屏的上機題（路線 D 一律按錄屏處理，見 is_soft）
    rules: tuple[str, ...] = ()   # 本題專用的錄像要求；空＝用 recording_rules
    limit_sec: int = 0            # 限時；0＝按題型默認


def _pick(seed: int, salt: int, seq: list):
    return seq[(seed >> (salt * 5)) % len(seq)]


# ---- 任務 1：LED 改接引腳並量電流 ----
_GPIOS = [2, 4, 5, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33]
_R_LED = [220, 330, 470, 680, 1000]


def _led_params(seed: int) -> dict:
    a = _pick(seed, 0, _GPIOS)
    rest = [g for g in _GPIOS if g != a]
    return {"from_gpio": a, "to_gpio": _pick(seed, 1, rest), "r": _pick(seed, 2, _R_LED), "hz": _pick(seed, 3, [1, 2, 4])}


def _led_stmt(p: dict) -> str:
    return (f"开发板（ESP32 或同类 3.3V 板）上，先让 LED 接在 GPIO {p['from_gpio']} 上闪烁；镜头前断电，把 LED 改接到 "
            f"GPIO {p['to_gpio']}，串联 {p['r']}Ω 限流电阻；修改并烧录程序，让它以 {p['hz']} Hz 闪烁"
            f"（可改成常亮再量）。然后把万用表电流档串入回路，量出 LED 点亮时的电流，镜头对准读数，并把读数填在下方。")


def _led_expect(p: dict) -> str:
    lo, hi = (3.3 - 2.2) / p["r"] * 1000, (3.3 - 1.7) / p["r"] * 1000
    return f"参考：3.3V 供电、LED 压降约 1.7–2.2V 时，电流约 {lo:.1f}–{hi:.1f} mA（仅供评审参考，不单独判分）"


# ---- 任務 2：分壓電路量電壓 ----
_E12 = [1000, 1500, 2200, 3300, 4700, 6800, 10000, 15000, 22000, 33000, 47000]


def _div_params(seed: int) -> dict:
    r1 = _pick(seed, 0, _E12)
    r2 = _pick(seed, 1, [r for r in _E12 if r != r1])
    return {"vin": _pick(seed, 2, [3.3, 5.0]), "r1": r1, "r2": r2}


def _ohm(r: int) -> str:
    return f"{r // 1000}.{r % 1000 // 100}kΩ".replace(".0kΩ", "kΩ") if r >= 1000 else f"{r}Ω"


def _div_stmt(p: dict) -> str:
    return (f"在面包板上用 {_ohm(p['r1'])}（上）和 {_ohm(p['r2'])}（下）两只电阻搭分压电路，输入接 {p['vin']:g}V"
            f"（开发板 {p['vin']:g}V 引脚或 USB 电源）。先用万用表电阻档量出两只电阻的实际阻值，再量输入电压和分压点对地电压，"
            f"每个读数都对准镜头；把四个读数填在下方。")


def _div_expect(p: dict) -> str:
    v = p["vin"] * p["r2"] / (p["r1"] + p["r2"])
    return f"参考：分压点理论值约 {v:.2f}V（电阻误差 ±5% 时约 {v * 0.9:.2f}–{v * 1.1:.2f}V；仅供评审参考，不单独判分）"


# ---- 任務 3：焊排針並測通斷 ----
def _sol_params(seed: int) -> dict:
    n = _pick(seed, 0, [4, 5, 6, 8])
    return {"n": n, "pin": 1 + (seed >> 7) % n}


def _sol_stmt(p: dict) -> str:
    return (f"把一排 {p['n']} 针排针焊到洞洞板或模块焊盘上（电烙铁现场焊接全过程入镜）。焊完后镜头特写全部焊点；"
            f"用万用表通断档测第 {p['pin']} 针与它的焊盘导通、与相邻针不导通，镜头对准表头。下方写明测试结果。")


def _sol_expect(p: dict) -> str:
    return f"参考：第 {p['pin']} 针与焊盘应导通（蜂鸣），与相邻针应不导通"


TASKS: dict[str, LiveTask] = {
    "led_gpio_current": LiveTask(
        "现场题：LED 改接引脚并量电流", _led_params, _led_stmt,
        COMMON_RUBRIC + ["按本次参数完成改接：LED 接到指定 GPIO、串联指定阻值的电阻，并按指定频率闪烁",
                         "电流测量方法正确（电流档串入回路、量程合适），读数清楚入镜且与填写一致、数量级合理",
                         SAFETY_RUBRIC],
        _led_expect, "电流读数（例：4.2 mA）"),
    "divider_measure": LiveTask(
        "现场题：分压电路搭建与测量", _div_params, _div_stmt,
        COMMON_RUBRIC + ["按本次参数搭好分压电路（阻值、上下位置、输入电压都对）",
                         "电阻和电压测量方法正确（量电阻时不带电、档位合适），四个读数清楚入镜且与填写一致、数值合理",
                         SAFETY_RUBRIC],
        _div_expect, "R上、R下实测阻值，输入电压，分压点电压"),
    "solder_header": LiveTask(
        "现场题：焊接排针并测通断", _sol_params, _sol_stmt,
        COMMON_RUBRIC + ["焊接全过程入镜，针数正确；焊点光亮饱满、无桥连、无虚焊、无明显多锡少锡",
                         "通断测试方法正确：指定针与焊盘导通、与相邻针不导通，表头结果清楚入镜",
                         SAFETY_RUBRIC],
        _sol_expect, "通断测试结果"),
}


def get_task(key: str | None) -> LiveTask | None:
    """按鍵取任務（實物題、C0-1～C0-4、B1-4 和路線 D／F／G 上機題、路線 E 現場題）；不存在返回 None。"""
    from . import live_data, live_fw, live_hw, live_ops, live_sch, live_shot, live_soft, live_ui  # 延遲導入，避免循環

    return TASKS.get(key) or live_soft.SOFT.get(key) or live_ops.OPS.get(key) or live_data.DATA.get(key) or live_ui.UI.get(key) or live_fw.FW.get(key) or live_hw.HW.get(key) or live_sch.SCH.get(key) or live_shot.SHOT.get(key)


def is_soft(key: str | None) -> bool:
    """是否為上機題（錄屏，不是實物操作）：C0-1～C0-4、B1-4、路線 D、F、G 全部，路線 E 按題目標記。"""
    from . import live_data, live_fw, live_hw, live_ops, live_sch, live_shot, live_soft, live_ui

    return key in live_soft.SOFT or key in live_data.DATA or key in live_ui.UI or key in live_fw.FW or key in live_hw.HW or key in live_sch.SCH or key in live_shot.SHOT or (key in live_ops.OPS and live_ops.OPS[key].soft)


# ---------------- 題目種子 ----------------

def template_code(task_key: str, prefix: str = "LIVE") -> str:
    """現場題模板代碼。"""
    return f"{prefix}-{task_key}-v1"[:48]


def content_for(key: str) -> dict:
    """題目 content（不含本次參數；參數按作答 id 現場派生）。"""
    t, soft = get_task(key), is_soft(key)
    if soft:
        return {"task": key, "live": True, "stem": t.title, "rubric": list(t.rubric),
                "deliverables": [{"name": "成品文件或链接", "media": "file", "spec": "图片、PDF、视频或能直接打开的链接，至少一样"}],
                "process_required": ["选填：工程文件（ZIP、PSD）"]}
    return {"task": key, "live": True, "stem": t.title, "rubric": list(t.rubric),
            "deliverables": [{"name": "现场连续录像", "media": "video",
                              "spec": f"一段连续视频 {MIN_SEC}–{MAX_SEC} 秒，开头和结尾出示挑战码"}],
            "process_required": ["选填：读数特写照片"]}


def seed_questions(conn: Connection, skill_code: str, actor: str = "system", tasks: list[str] | None = None,
                   prefix: str = "LIVE") -> list[int]:
    """冪等為每個現場任務建模板和 1 道題（pending，待後台審核）；返回題目 id。技能不存在拋 ValueError。"""
    if not conn.execute(select(Skill.code).where(Skill.code == skill_code)).first():
        raise ValueError(f"技能 {skill_code} 不存在")
    from .live_soft import SOFT_LIMIT_SEC

    ids = []
    for key in tasks or list(TASKS):
        code = template_code(key, prefix)
        conn.execute(pg_insert(QuestionTemplate).values(
            code=code, skill_code=skill_code, kind="work", qtype=QTYPE, title=get_task(key).title[:64],
            time_limit_sec=get_task(key).limit_sec or (SOFT_LIMIT_SEC if is_soft(key) else LIVE_TIME_LIMIT_SEC), variables={}, gen_instructions="（現場題由 live_task 定義，不用模型出題）",
            needs_media=False, active=True).on_conflict_do_nothing(index_elements=["code"]))
        qid = conn.execute(select(Question.id).where(Question.template_code == code, Question.combo_key == key)).scalar()
        if qid is None:
            qid = conn.execute(Question.__table__.insert().values(
                template_code=code, skill_code=skill_code, kind="work", qtype=QTYPE, variables={"task": key},
                combo_key=key, content=content_for(key), status="pending", media_status="none", source="live",
                gen_model="").returning(Question.id)).scalar_one()
            from .qbank import audit
            audit(conn, actor, "live.seed", f"q{qid}", {"task": key, "skill": skill_code})
        ids.append(qid)
    return ids


def refresh_soft(conn: Connection, actor: str = "system") -> int:
    """把已入庫上機題的評審表、成品清單更新為現在的定義（冪等）；返回更新的題數。"""
    from .qbank import audit

    n = 0
    for r in conn.execute(select(Question.id, Question.content).where(Question.qtype == QTYPE).order_by(Question.id)).all():
        key = (r.content or {}).get("task")
        if get_task(key) is None or not is_soft(key):
            continue
        new = {**r.content, **content_for(key)}
        if new != r.content:
            conn.execute(Question.__table__.update().where(Question.id == r.id).values(content=new))
            audit(conn, actor, "live.refresh", f"q{r.id}", {"task": key})
            n += 1
    return n


# ---------------- 本次參數與挑戰碼 ----------------

def attempt_seed(attempt_id: int) -> int:
    """該作答的參數 seed（由密鑰派生，不存庫）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    return int(hmac.new(key, f"live:{attempt_id}".encode(), hashlib.sha256).hexdigest()[:15], 16)


def challenge_code(attempt_id: int) -> str:
    """本次 4 位挑戰碼（易辨認字符）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"dev"
    d = hmac.new(key, f"livecode:{attempt_id}".encode(), hashlib.sha256).digest()
    return "".join(CODE_ALPHABET[b % len(CODE_ALPHABET)] for b in d[:4])


def task_of(content: dict | None) -> str | None:
    """題目 content 對應的任務鍵；不是現場題返回 None。"""
    c = content or {}
    return c.get("task") if c.get("live") and get_task(c.get("task")) else None


def instance(attempt: dict, content: dict) -> dict:
    """本次作答的完整題面：任務、參數、題面文字、挑戰碼、錄像要求、讀數提示、參考值（參考值只給評審員和 AI）。"""
    key = task_of(content)
    if key is None:
        raise ValueError("题目配置错误")
    t = get_task(key)
    p = t.make_params(attempt_seed(attempt["id"]))
    return {"task": key, "params": p, "statement": t.statement(p), "code": "" if is_soft(key) else challenge_code(attempt["id"]), "soft": is_soft(key),
            "rules": list(t.rules) or recording_rules(is_soft(key)), "note_hint": t.note_hint, "expect": t.expect(p),
            "min_sec": MIN_SEC, "max_sec": MAX_SEC, "max_mb": LIVE_VIDEO_MB}


def recording_rules(soft: bool = False) -> list[str]:
    """交卷要求（作答頁顯示）；soft＝上機題。"""
    if soft:
        from .live_soft import RULES

        return list(RULES)
    return [f"拿到任务后在限时内完成；只交一段连续视频，{MIN_SEC // 60}–{MAX_SEC // 60} 分钟，不要剪辑",
            "开拍先把挑战码手写在纸上对着镜头，结束前再出示一次",
            "双手和操作对象始终在画面内；读数、焊点等关键处给特写",
            f"建议用 720p 录制，文件不超过 {LIVE_VIDEO_MB}MB；可以使用 AI 工具查资料，但动手部分必须本人完成"]


def view_extra(conn: Connection, attempt: dict) -> dict:
    """作答頁附加字段（下發給本人）：不含參考值。"""
    c = conn.execute(select(Question.content).where(Question.id == attempt["question_id"])).scalar_one() or {}
    ins = instance(attempt, c)
    ins.pop("expect", None)
    ins["rubric"] = list(c.get("rubric") or [])  # 評審表公開
    return ins


def reviewer_extra(conn: Connection, attempt: dict) -> dict | None:
    """評審員看到的現場題信息（含挑戰碼和讀數參考值）；不是現場題返回 None。"""
    c = conn.execute(select(Question.content).where(Question.id == attempt["question_id"])).scalar_one() or {}
    if task_of(c) is None:
        return None
    ins = instance(attempt, c)
    return {k: ins[k] for k in ("task", "params", "statement", "code", "expect", "note_hint", "soft")}


# ---------------- 機器檢查 ----------------

def creation_time(path: Path) -> datetime | None:
    """視頻元數據創建時間（format 或首個流的 creation_time）；沒有或讀不出返回 None。"""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=creation_time:stream_tags=creation_time",
                              "-of", "json", str(path)], capture_output=True, timeout=30, check=True).stdout
        j = json.loads(out or b"{}")
        vals = [(j.get("format") or {}).get("tags", {}).get("creation_time")]
        vals += [(s.get("tags") or {}).get("creation_time") for s in j.get("streams") or []]
        for v in vals:
            if v:
                return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001 —— 讀不出不影響交卷
        return None
    return None


def _soft_check(a: dict, files: list[dict]) -> dict:
    """上機題：至少一個成品文件或鏈接，並寫了結果說明。"""
    draft = (a["answers"] or {}).get("draft") or {}
    checks = [{"name": "交了成品文件或链接", "ok": any(f["role"] == "final" for f in files) or bool(draft.get("links"))},
              {"name": f"写了结果和说明（不少于 {SOFT_NOTE_MIN} 字）", "ok": len((draft.get("note") or "").strip()) >= SOFT_NOTE_MIN}]
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "flags": []}


def machine_check(conn: Connection, a: dict, files: list[dict], media_root: Path) -> dict:
    """現場題機器檢查：恰好 1 段成品視頻、時長合規、填了讀數／說明；元數據疑點只記錄。返回 {ok, checks, flags}。"""
    if is_soft(((conn.execute(select(Question.content).where(Question.id == a["question_id"])).scalar()) or {}).get("task")):
        return _soft_check(a, files)
    vids = [f for f in files if f["role"] == "final" and f["media"] == "video"]
    finals = [f for f in files if f["role"] == "final"]
    draft = (a["answers"] or {}).get("draft") or {}
    one = len(vids) == 1 and len(finals) == 1
    dur = float(vids[0]["duration_sec"] or 0) if one else 0.0
    checks = [{"name": "只上传了 1 段现场视频作为成品", "ok": one},
              {"name": f"视频时长在 {MIN_SEC}–{MAX_SEC} 秒之间", "ok": one and MIN_SEC <= dur <= MAX_SEC},
              {"name": "填写了读数或测试结果", "ok": len((draft.get("note") or "").strip()) >= NOTE_MIN}]
    flags = []
    if one and vids[0].get("file_rel"):
        ct = creation_time(media_root / vids[0]["file_rel"])
        if ct is not None and ct.tzinfo is not None and ct < a["started_at"] - timedelta(seconds=EARLY_TOL_SEC):
            flags.append(f"视频元数据创建时间（{ct.isoformat()[:19]}）早于发题时间，需核实是否为现场拍摄")
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "flags": flags}


# ---------------- AI 初判材料 ----------------

PRECHECK_HINT = ("这是一道实物现场题：考生拿到随机任务后，现场连续录像完成手工操作。图片是从这段视频均匀抽取的帧（第 1 帧接近开头，"
                 "最后一帧接近结尾）。请特别核实：开头和结尾的帧里是否能看到手写挑战码 {code}；画面是否连续一致"
                 "（同一桌面、同一器材、光线连贯）；是否是双手现场操作；是否按本次参数完成；读数是否入镜且与考生填写一致。"
                 "看不清或帧里没出现的，如实写看不清，并列入疑点，不要猜测。")


PRECHECK_HINT_SOFT = ("这是一道上机题：考生拿到随机材料后，在自己的工具里做完，交成品文件或链接。图片是成品图、PDF 页面或视频抽取的帧。"
                      "请核实：用的是不是本次任务的材料；关键步骤有没有截图、算式或文件可以核对；结果是否与参考答案和考生填写一致；"
                      "有没有露出密钥或密码。你打不开链接：只交了链接时，写明需要评审员打开核对，不要猜测里面的内容。"
                      "看不清或没出现的，如实写看不清，并列入疑点。")


def precheck_text(attempt: dict, content: dict, note: str) -> str:
    """給 AI 初判的題面文字（考生填寫包在 <<< >>> 中）。"""
    ins = instance(attempt, content)
    code = [] if ins["soft"] else [f"本次挑战码：{ins['code']}"]
    return "\n".join([f"题目：{content.get('stem', '')}", f"本次任务：{ins['statement']}", *code,
                      ins["expect"], "考生填写的读数／测试结果：<<<" + (note or "").strip()[:1500 if ins["soft"] else 500] + ">>>",
                      PRECHECK_HINT_SOFT if ins["soft"] else PRECHECK_HINT.format(code=ins["code"])])


if __name__ == "__main__":  # 命令行：python -m pathpilot.live_task seed --skill <代碼> [--task 鍵 ...]
    import argparse

    from .db import get_engine

    ap = argparse.ArgumentParser(description="實物現場題建題（pending，待後台審核）")
    ap.add_argument("cmd", choices=["seed", "refresh"])
    ap.add_argument("--skill")
    ap.add_argument("--task", action="append", choices=list(TASKS))
    args = ap.parse_args()
    with get_engine().begin() as c:
        if args.cmd == "refresh":
            print(refresh_soft(c, actor="cli"))
        else:
            print(seed_questions(c, args.skill or ap.error("需要 --skill"), actor="cli", tasks=args.task))
