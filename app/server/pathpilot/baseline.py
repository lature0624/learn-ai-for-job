# 用途：M11-2 純 AI 基線（2026-12-06，用戶 2026-12-06 定「考試允許 AI 協同，數字部分的題通過線須高於純 AI 基線」）。
#       ① 範圍：只套自動判分的數字題（BASELINE_QTYPES，目前為找錯題 find_errors；規格題〔M11-6 kicad／STEP〕上線時
#          在 RUNNERS 登記即可）。需要人工動手的題（實物、現場）不設基線。
#       ② 做法：題目上線前，用當前可用最強的看圖模型（BASELINE_MODEL，未配置時用 VISION_MODEL）在沒有人參與的情況下
#          單獨作答 RUNS=3 次，每次按正式評分（finderr.score）算分；單次得分＝min(查準率, 查全率)（原通過線兩者都 ≥ 80%
#          等價於 min ≥ 0.8）。基線＝3 次中最高分（最保守）。
#       ③ 通過線＝max(原通過線, 基線＋MARGIN)，上限 1.0；基線 ≥ 原通過線 → practice_only＝True，降為練習題，
#          不進正式抽題（練習模式未上線前即不下發），後台列表標出。MARGIN 等口徑 PRD 未寫明，按保守做法定 0.10，已記待確認。
#       ④ 上線閘：REQUIRE_BASELINE 為真時，BASELINE_QTYPES 的題沒有基線不下發（attempts 選題時用 servable_cond）。
#       ⑤ 排隊：後台「重跑基線」按鈕／CLI requeue 只在 ai_baseline 寫 queued_at；由定時任務
#          `python -m pathpilot.baseline run --due` 取件（flock 單進程）。due＝已排隊，或題圖已就緒、未審核或已上架、
#          還沒有基線且失敗未滿 MAX_TRIES 次。新模型上線＝`requeue --all`（或後台「全部重跑」）。
#       ⑥ 費用：每次模型調用寫 gen_usage（kind=vision，purpose=baseline）；每題開跑前查 budget.check("baseline")
#          （同題庫，接近上限即停）。
#       模型調用期間不持有數據庫事務。
#       M11-5（2026-12-06）固件題 firmware 登記：文本模型（DeepSeek）讀題寫代碼 3 次，用正式判分器（fwsim）跑固定的
#          基線隱藏輸入；單次得分＝通過組數／總組數，原通過線 1.0（須全部通過）→ 模型任一次全對即降為練習題。
#       M11-6（2026-12-06）規格題 hwfile 登記：題面允許「让 AI 写建模脚本」，所以文本模型（DeepSeek）可二選一——直接給文件
#          全文，或給 Python 腳本（cad 用 gmsh、pcb 用 pcbnew）由 hwcheck.aigen 在 bwrap 沙箱內執行產出文件；每次作答允許
#          FIX_ROUNDS 輪按判分反饋修改（模擬 AI 代理自己跑 DRC／量測再改，人用 KiCad／CAD 也能自檢）。用正式判分器
#          （hwcheck.cad／pcb.grade）以固定基線 seed 判分；單次得分＝通過項／總項，原通過線 1.0 → 任一次全過即降為練習題。
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import and_, or_, select, update
from sqlalchemy.engine import Connection, Engine

from . import budget, finderr, grading, mediagen
from .config import get_settings
from .models import Question
from .qbank import SCH_ERR

BASELINE_QTYPES = ("find_errors", "firmware", "hwfile")
NO_MEDIA_QTYPES = ("firmware", "hwfile")  # 不需題圖的基線題型（eligible 不看 media_status）
RUNS = 3
MARGIN = 0.10  # 保守口徑：通過線至少比純 AI 最好成績高 10 個百分點（待用戶確認）
MAX_TRIES = 3  # 自動取件失敗上限；手動排隊不受限
REQUIRE_BASELINE = True  # 測試環境由 conftest 關閉（測試假題沒有基線）
ORIG_LINE = {"find_errors": min(finderr.PASS_PRECISION, finderr.PASS_RECALL), "firmware": 1.0, "hwfile": 1.0}
PURPOSE = "baseline"

FE_SYSTEM = (
    "你在独立完成一道「找出 AI 生成画面中的失真」测试，没有人帮你。仔细检查画面的每个区域，"
    "找出所有失真之处（例如手指数量或形状异常、文字乱码、产品变形、材质错误、光影矛盾、透视错误、"
    "视频中的闪烁、角色前后不一致、肢体异常、物体穿模、运动不连贯、背景变形）。"
    "画面也可能完全没有失真，这时返回空数组，不要硬找。坐标用相对值 0–1：x 从左到右，y 从上到下，给失真处的中心点。"
    "只输出一个 JSON 对象，不要任何其他文字。")


SCH_SYSTEM = (  # M11-6（f）原理圖找錯題
    "你在独立完成一道「原理图找错」测试，没有人帮你。仔细阅读电路图和图底的题注（电压、器件限制），"
    "找出设计错误（例如极性接反、缺限流电阻、电源短路、缺上拉或下拉电阻、元件参数不当、漏接或接错网络）。"
    "电路也可能完全正确，这时返回空数组，不要硬找。坐标用相对值 0–1：x 从左到右，y 从上到下，给错误处的中心点。"
    "只输出一个 JSON 对象，不要任何其他文字。")


class BaselineError(Exception):
    """基線跑不出來（模型失敗、題圖缺失等）。"""


def _raise_if_arrears(e: BaseException) -> None:
    """服務商欠費時拋 BudgetBlocked（不計 tries），充值後由 cron 自動續跑。"""
    if budget.is_arrears(e):
        raise budget.BudgetBlocked(PURPOSE, "arrears", "模型服务商账号欠费，充值后自动续跑") from e


def now() -> datetime:
    """當前 UTC 時間（測試可替換）。"""
    return datetime.now(timezone.utc)


# ---------------- 通過線（純函數） ----------------

def run_score(res: dict) -> float:
    """單次得分：min(查準率, 查全率)。"""
    return round(min(float(res["precision"]), float(res["recall"])), 4)


def decide(best: float, orig: float, margin: float = MARGIN) -> tuple[float, bool]:
    """由基線最高分得出（通過線, 是否降為練習題）。"""
    return round(min(1.0, max(orig, best + margin)), 4), best >= orig


def pass_line(qtype: str, ai_baseline: dict | None) -> float | None:
    """題目的實際通過線；不設基線的題型返回 None（沿用各自評分規則）。"""
    if qtype not in ORIG_LINE:
        return None
    b = ai_baseline or {}
    if not isinstance(b.get("best"), (int, float)):
        return ORIG_LINE[qtype]
    return decide(float(b["best"]), ORIG_LINE[qtype], float(b.get("margin", MARGIN)))[0]


def servable_cond():
    """正式抽題條件：不是練習題；需要基線的題型必須已有基線（REQUIRE_BASELINE）。"""
    c = Question.practice_only.is_(False)
    if REQUIRE_BASELINE:
        c = and_(c, or_(Question.qtype.not_in(BASELINE_QTYPES), Question.ai_baseline.has_key("best")))
    return c


# ---------------- 找錯題：模型作答 ----------------

def _frame_times(duration: float, n: int = grading.FRAMES_PER_VIDEO) -> list[float]:
    """與 grading.video_frames 相同的抽幀時間點。"""
    dur = duration if duration and duration > 0 else 5.0
    return [round(dur * (0.1 + 0.8 * k / max(1, n - 1)), 2) for k in range(n)]


def fe_prompt(cats: tuple[str, ...], frame_times: list[float] | None) -> str:
    """找錯題單項的作答說明。"""
    s = f"类别只能从：{'、'.join(cats)} 中选。最多圈 {finderr.MAX_MARKS_PER_ITEM} 处。"
    if frame_times:
        s += (f"以下 {len(frame_times)} 张图是同一段视频按时间顺序抽出的帧，时间分别为 "
              + "、".join(f"{t} 秒" for t in frame_times)
              + "。每处失真给出所在帧序号 frame（从 0 开始）。输出格式："
              '{"marks":[{"frame":1,"x":0.42,"y":0.31,"category":"' + cats[0] + '"}]}')
    else:
        s += '输出格式：{"marks":[{"x":0.42,"y":0.31,"category":"' + cats[0] + '"}]}'
    return s


def clean_marks(out: dict, cats: tuple[str, ...], frame_times: list[float] | None) -> list[dict]:
    """把模型輸出整理成合法圈點（坐標夾到 0–1、類別不合法取第一類、視頻換算時間、最多 5 處）。"""
    marks = out.get("marks") if isinstance(out, dict) else None
    if not isinstance(marks, list):
        raise grading.GradeFormatError("缺 marks 數組")
    res = []
    for m in marks:
        if not isinstance(m, dict):
            continue
        try:
            x, y = float(m.get("x")), float(m.get("y"))
        except (TypeError, ValueError):
            continue
        mk = {"x": min(1.0, max(0.0, x)), "y": min(1.0, max(0.0, y)),
              "category": m.get("category") if m.get("category") in cats else cats[0]}
        if frame_times:
            try:
                k = int(m.get("frame", 0))
            except (TypeError, ValueError):
                k = 0
            mk["t"] = frame_times[min(len(frame_times) - 1, max(0, k))]
        res.append(mk)
        if len(res) >= finderr.MAX_MARKS_PER_ITEM:
            break
    return res


def load_fe(conn: Connection, qid: int, media_root: Path | None = None) -> dict:
    """讀找錯題的標準答案和每項媒體（只讀，供模型作答）。"""
    q = finderr._q(conn, qid)
    truth = finderr.truth_items(conn, qid)
    if len(truth) != finderr.N_ITEMS:
        raise BaselineError("題圖未全部標註")
    root = media_root or mediagen.MEDIA_ROOT
    items = []
    for it in finderr.list_media(conn, qid):
        p = root / (it.get("file_rel") or "")
        if not it.get("file_rel") or not p.is_file():
            raise BaselineError(f"第 {it['item_no']} 項題圖文件缺失")
        items.append({"item_no": it["item_no"], "path": p, "media_type": it["media_type"],
                      "duration": float(it.get("duration_sec") or 0)})
    return {"q": q, "truth": truth, "items": items, "cats": finderr.categories_for(q["skill_code"], q["content"])}


def answer_fe(engine: Engine, qid: int, m: dict, model: str, grader: grading.Grader) -> tuple[dict, int]:
    """模型完整作答一次（10 項）；每項主模型失敗換備用模型，都失敗則整次作廢拋 BaselineError。返回（答卷, tokens）。"""
    s = get_settings()
    models = [model] + [x for x in (s.VISION_MODEL, s.VISION_MODEL_FAST) if x and x != model]
    answers, tokens = {}, 0
    for it in m["items"]:
        if it["media_type"] == "video":
            ft = _frame_times(it["duration"])
            imgs = grading.video_frames(it["path"], it["duration"])
            ft = ft[:len(imgs)]
        else:
            ft, imgs = None, [grading.image_jpeg(it["path"])]
        if not imgs:
            raise BaselineError(f"第 {it['item_no']} 項抽不出畫面")
        text = fe_prompt(m["cats"], ft)
        last = ""
        for mdl in models[:2]:
            try:
                r = grader(mdl, SCH_SYSTEM if tuple(m["cats"]) == SCH_ERR else FE_SYSTEM, text, imgs)
                marks = clean_marks(r["out"], m["cats"], ft)
            except Exception as e:  # noqa: BLE001 模型或格式錯誤都換備用
                last = f"{type(e).__name__}: {str(e)[:200]}"
                with engine.begin() as c:
                    mediagen.record_usage(c, "vision", mdl, PURPOSE, f"q{qid}#{it['item_no']}", 0, 0, False, last)
                _raise_if_arrears(e)
                continue
            with engine.begin() as c:
                mediagen.record_usage(c, "vision", r.get("model", mdl), PURPOSE, f"q{qid}#{it['item_no']}",
                                      1, int(r.get("tokens", 0)), True)
            tokens += int(r.get("tokens", 0))
            answers[it["item_no"]] = marks
            break
        else:
            raise BaselineError(f"第 {it['item_no']} 項模型作答失敗：{last}")
    return answers, tokens


def score_fe(m: dict, ans: dict, i: int) -> dict:
    """找錯題單次作答記分。"""
    res = finderr.score(m["truth"], ans)
    return {"precision": res["precision"], "recall": res["recall"], "score": run_score(res),
            "tp": res["tp"], "fp": res["fp"], "fn": res["fn"]}


# ---------------- 固件題：模型寫代碼（M11-5） ----------------

FW_SYSTEM = (
    "你在独立完成一道 Arduino 固件编程测试，没有人帮你。按题目要求写完整的 Arduino 程序（只写 setup() 和 loop()，"
    "可用 Serial、pinMode、digitalRead、digitalWrite、analogRead、delay、millis；只能 include Arduino.h 和 C 标准头文件）。"
    "只输出一个 JSON 对象：{\"code\": \"完整源码\"}，不要任何其他文字。")
FW_LLM = None  # 測試可替換：(system, user) → (dict, tokens, model)；None＝qbank.deepseek_llm


def load_fw(conn: Connection, qid: int, media_root: Path | None = None) -> dict:
    """讀固件題的題目（task 與題面）。"""
    from .fwsim import tasks as fwt

    c = conn.execute(select(Question.content).where(Question.id == qid)).scalar_one() or {}
    if c.get("task") not in fwt.TASKS:
        raise BaselineError("固件題 task 配置錯誤")
    return {"task": c["task"], "statement": c.get("stem") or fwt.TASKS[c["task"]].statement, "qid": qid}


def answer_fw(engine: Engine, qid: int, m: dict, model: str, grader) -> tuple[str, int]:
    """文本模型寫一次代碼；失敗重試 1 次，仍失敗拋 BaselineError。返回（源碼, tokens）。"""
    from .qbank import deepseek_llm

    llm = FW_LLM or deepseek_llm
    last = ""
    for _ in range(2):
        try:
            out, tok, mdl = llm(FW_SYSTEM, m["statement"])
            code = out.get("code") if isinstance(out, dict) else None
            if not isinstance(code, str) or not code.strip():
                raise ValueError("模型沒有返回 code")
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {str(e)[:200]}"
            with engine.begin() as c:
                mediagen.record_usage(c, "llm", model or "deepseek", PURPOSE, f"q{qid}", 0, 0, False, last)
            _raise_if_arrears(e)
            continue
        with engine.begin() as c:
            mediagen.record_usage(c, "llm", mdl, PURPOSE, f"q{qid}", 1, int(tok), True)
        return code, int(tok)
    raise BaselineError(f"模型寫代碼失敗：{last}")


def score_fw(m: dict, code: str, i: int) -> dict:
    """固件題單次記分：用固定的基線 seed 跑正式判分器；得分＝通過組數／總組數。"""
    from . import fw_attempts
    from .fwsim import tasks as fwt

    with fw_attempts._grade_lock():
        g = fwt.grade(m["task"], code, seed=900_000 + int(m.get("qid", 0)) * 10 + i)
    n = len(g["cases"]) or fwt.N_CASES
    ok = sum(1 for x in g["cases"] if x["ok"])
    sc = round(ok / n, 4) if g["compiled"] else 0.0
    return {"precision": sc, "recall": sc, "score": sc, "compiled": bool(g["compiled"]), "passed_cases": ok, "n_cases": n}


# ---------------- 規格題：模型建模／布線（M11-6） ----------------

FIX_ROUNDS = 1  # 每次作答除首輪外可按判分反饋再改幾輪
HW_SYSTEM = (
    "你在独立完成一道硬件设计测试，没有人帮你，需要交一个文件。你可以二选一：\n"
    "A) 直接给出文件全文：{\"file\": \"完整文件内容\"}；\n"
    "B) 给一段 Python 3 脚本，平台在无网络沙箱里执行它来生成文件：{\"script\": \"完整源码\"}。\n"
    "只输出一个 JSON 对象，不要任何其他文字。")
HW_ENV = {
    "cad": "交 STEP 文件。脚本环境：Python 3 带 gmsh 4.15（含 OpenCascade，用 gmsh.model.occ 建模），没有 CadQuery／FreeCAD；"
           "脚本必须把结果写到 /w/out.step（例如 gmsh.write(\"/w/out.step\")），单位 mm。",
    "pcb": "交 KiCad 9 的 .kicad_pcb 文件。脚本环境：系统 Python 3 带 KiCad 9 的 pcbnew 模块；初始板在 /w/board.kicad_pcb，"
           "脚本用 pcbnew.LoadBoard 读入、修改后用 board.Save(\"/w/out.kicad_pcb\") 保存。坐标单位纳米（pcbnew.FromMM）。",
}
HW_LLM = None  # 測試可替換：(system, user) → (dict, tokens, model)；None＝qbank.deepseek_llm


def hw_seed(qid: int) -> int:
    """基線固定規格 seed（與用戶作答的 HMAC seed 無關）。"""
    return 900_000 + int(qid) * 10


def load_hw(conn: Connection, qid: int, media_root: Path | None = None) -> dict:
    """讀規格題：task、題族、基線規格的題面；PCB 題另附初始板路徑與全文。"""
    from . import hw_attempts

    task, family = hw_attempts._task(conn, qid)
    seed = hw_seed(qid)
    m = {"task": task, "family": family, "seed": seed, "qid": qid,
         "statement": hw_attempts.FAMILIES[family]["mod"].statement(task, seed), "starter": None, "starter_text": ""}
    if family == "pcb":
        from .hwcheck import pcb

        if not pcb.kicad_available():
            raise BaselineError("本機未安裝 KiCad 9，無法跑 PCB 題基線")
        try:
            p = hw_attempts.ensure_starter_board()
        except Exception as e:  # noqa: BLE001
            raise BaselineError(f"生成 PCB 初始板失敗：{type(e).__name__}") from e
        m["starter"], m["starter_text"] = p, p.read_text(encoding="utf-8")
    return m


def hw_prompt(m: dict) -> str:
    """規格題首輪作答說明：題面＋腳本環境（PCB 題附初始板全文）。"""
    s = m["statement"] + "\n\n" + HW_ENV[m["family"]]
    if m["starter_text"]:
        s += "\n\n初始板 /w/board.kicad_pcb 全文：\n" + m["starter_text"]
    return s


def _hw_feedback(prev: dict, data_err: str, g: dict | None) -> str:
    """把上一輪的輸出與判分反饋寫成修改提示。"""
    kind = "script" if "script" in prev else "file"
    body = str(prev.get(kind) or "")[:8000]
    if data_err:
        fb = data_err
    else:
        fb = "\n".join(f"- {c['key']}：{c['msg']}" for c in (g or {}).get("checks", []) if not c["ok"]) or "未通过"
    return f"\n\n你上一轮给出的 {kind}：\n{body}\n\n平台检查结果（未通过的项）：\n{fb}\n请修正后重新给出完整的 JSON。"


def _hw_build(m: dict, out: dict) -> tuple[bytes, str]:
    """把模型輸出變成文件內容；返回 (內容, 錯誤)。"""
    from . import fw_attempts
    from .hwcheck import aigen

    if isinstance(out, dict) and isinstance(out.get("script"), str) and out["script"].strip():
        with fw_attempts._grade_lock():
            return aigen.run_script(m["family"], out["script"], m["starter"])
    if isinstance(out, dict) and isinstance(out.get("file"), str) and out["file"].strip():
        return out["file"].encode("utf-8"), ""
    return b"", "模型没有返回 script 或 file"


def _hw_grade(m: dict, data: bytes) -> dict:
    """用正式判分器判一次（與規格題 worker 共用文件鎖）。"""
    from . import fw_attempts, hw_attempts

    with fw_attempts._grade_lock():
        return hw_attempts._grade_file(m["task"], m["family"], data, m["seed"])


def answer_hw(engine: Engine, qid: int, m: dict, model: str, grader) -> tuple[dict, int]:
    """模型完成一次規格題（首輪＋最多 FIX_ROUNDS 輪按反饋修改）；返回（{g, via, rounds}, tokens）。
    模型調用連續 2 次失敗拋 BaselineError；產出的文件判不過不算失敗（照常記分）。"""
    from .qbank import deepseek_llm

    llm = HW_LLM or deepseek_llm
    base = hw_prompt(m)
    user, tokens, fails, last = base, 0, 0, ""
    g, via, rounds = None, "", 0
    while rounds <= FIX_ROUNDS:
        try:
            out, tok, mdl = llm(HW_SYSTEM, user)
        except Exception as e:  # noqa: BLE001
            fails += 1
            last = f"{type(e).__name__}: {str(e)[:200]}"
            with engine.begin() as c:
                mediagen.record_usage(c, "llm", model or "deepseek", PURPOSE, f"q{qid}", 0, 0, False, last)
            _raise_if_arrears(e)
            if fails >= 2:
                raise BaselineError(f"模型作答失敗：{last}")
            continue
        with engine.begin() as c:
            mediagen.record_usage(c, "llm", mdl, PURPOSE, f"q{qid}", 1, int(tok), True)
        tokens += int(tok)
        rounds += 1
        data, err = _hw_build(m, out)
        via = "script" if isinstance(out, dict) and "script" in out else "file"
        g = _hw_grade(m, data) if data else {"passed": False, "error": err, "checks": [], "measured": {}}
        if g.get("passed"):
            break
        user = base + _hw_feedback(out if isinstance(out, dict) else {}, err, g)
    return {"g": g, "via": via, "rounds": rounds}, tokens


def score_hw(m: dict, ans: dict, i: int) -> dict:
    """規格題單次記分：得分＝通過檢查項／總項（沒有產出文件或解析失敗記 0）。"""
    g = ans["g"] or {}
    checks = g.get("checks") or []
    ok = sum(1 for x in checks if x["ok"])
    n = len(checks)
    sc = round(ok / n, 4) if n else 0.0
    return {"precision": sc, "recall": sc, "score": sc, "passed_checks": ok, "n_checks": n, "via": ans["via"],
            "rounds": ans["rounds"], "error": (g.get("error") or "")[:200],
            "failed": [x["key"] for x in checks if not x["ok"]][:12]}


RUNNERS = {"find_errors": (load_fe, answer_fe, score_fe), "firmware": (load_fw, answer_fw, score_fw),
           "hwfile": (load_hw, answer_hw, score_hw)}


# ---------------- 跑一題 ----------------

def _get(conn: Connection, qid: int) -> dict:
    r = conn.execute(select(Question.id, Question.qtype, Question.status, Question.ai_baseline, Question.practice_only)
                     .where(Question.id == qid)).mappings().first()
    if not r:
        raise KeyError(qid)
    return dict(r)


def run_question(engine: Engine, qid: int, actor: str = "cron", grader: grading.Grader | None = None,
                 model: str | None = None, runs: int = RUNS, media_root: Path | None = None) -> dict:
    """為一道題跑純 AI 基線並寫回 ai_baseline／practice_only；返回新的 ai_baseline。
    預算被擋拋 budget.BudgetBlocked（不記失敗）；其他失敗記入 ai_baseline.error、tries+1，不改原有基線分數。"""
    grader = grader or grading.bailian_grade
    s = get_settings()
    with engine.begin() as c:
        q = _get(c, qid)
        if q["qtype"] not in RUNNERS:
            raise ValueError("該題型不設純 AI 基線")
        budget.check(c, PURPOSE)
        loader, answerer, scorer = RUNNERS[q["qtype"]]
    if q["qtype"] in ("firmware", "hwfile"):  # 寫代碼／建模腳本用文本模型
        model = model or s.DEEPSEEK_MODEL
    else:
        model = model or getattr(s, "BASELINE_MODEL", "") or s.VISION_MODEL
    old = dict(q["ai_baseline"] or {})
    try:
        with engine.begin() as c:
            m = loader(c, qid, media_root)
        rs = []
        for i in range(runs):
            ans, tok = answerer(engine, qid, m, model, grader)
            rs.append(scorer(m, ans, i) | {"tokens": tok})
    except BaselineError as e:
        nb = {k: v for k, v in old.items() if k != "queued_at"} | {
            "error": str(e)[:300], "tries": int(old.get("tries", 0)) + 1, "failed_at": now().isoformat()}
        with engine.begin() as c:
            c.execute(update(Question).where(Question.id == qid).values(ai_baseline=nb))
            from .qbank import audit
            audit(c, actor, "baseline.fail", f"q{qid}", {"error": nb["error"]})
        return nb
    orig = ORIG_LINE[q["qtype"]]
    best = max(r["score"] for r in rs)
    line, practice = decide(best, orig)
    nb = {"model": model, "runs": rs, "best": best, "margin": MARGIN, "orig_line": orig, "line": line,
          "practice": practice, "at": now().isoformat(), "by": actor[:48], "tries": 0}
    with engine.begin() as c:
        c.execute(update(Question).where(Question.id == qid).values(ai_baseline=nb, practice_only=practice))
        from .qbank import audit
        audit(c, actor, "baseline.run", f"q{qid}", {"model": model, "best": best, "line": line, "practice": practice})
    return nb


# ---------------- 排隊與取件 ----------------

def eligible_cond():
    """可跑基線的題：基線題型、未審核或已上架、題圖已就緒。"""
    return and_(Question.qtype.in_(BASELINE_QTYPES), Question.status.in_(("pending", "approved")),
                or_(Question.media_status == "ready", Question.qtype.in_(NO_MEDIA_QTYPES)))


def queue(conn: Connection, qid: int, actor: str, ip: str = "") -> dict:
    """手動排隊重跑某題基線（後台按鈕）。"""
    q = _get(conn, qid)
    if q["qtype"] not in RUNNERS:
        raise ValueError("該題型不設純 AI 基線")
    nb = dict(q["ai_baseline"] or {}) | {"queued_at": now().isoformat(), "queued_by": actor[:48]}
    conn.execute(update(Question).where(Question.id == qid).values(ai_baseline=nb))
    from .qbank import audit
    audit(conn, actor, "baseline.queue", f"q{qid}", {}, ip)
    return {"id": qid, "ai_baseline": nb}


def queue_all(conn: Connection, actor: str, ip: str = "") -> int:
    """把全部可跑基線的題排隊重跑（新模型上線時用）。"""
    ids = list(conn.execute(select(Question.id).where(eligible_cond())).scalars())
    for qid in ids:
        queue(conn, qid, actor, ip)
    return len(ids)


def due_ids(conn: Connection, limit: int = 5) -> list[int]:
    """待跑的題：已排隊（先），或可跑、沒有基線且自動失敗未滿上限。"""
    b = Question.ai_baseline
    queued = list(conn.execute(select(Question.id).where(b.has_key("queued_at"), Question.qtype.in_(BASELINE_QTYPES))
                               .order_by(Question.id).limit(limit)).scalars())
    if len(queued) >= limit:
        return queued
    fresh = conn.execute(select(Question.id, b).where(eligible_cond(), ~b.has_key("best"), ~b.has_key("queued_at"))
                         .order_by(Question.id)).all()
    fresh = [i for i, bb in fresh if int((bb or {}).get("tries", 0)) < MAX_TRIES]
    return queued + fresh[:limit - len(queued)]


def run_due(engine: Engine, limit: int = 5, **kw) -> list[dict]:
    """定時任務入口：逐題跑基線；預算被擋即停本輪。"""
    with engine.connect() as c:
        ids = due_ids(c, limit)
    out = []
    for qid in ids:
        try:
            nb = run_question(engine, qid, **kw)
            out.append({"id": qid, "best": nb.get("best"), "line": nb.get("line"), "practice": nb.get("practice"),
                        "error": nb.get("error", "")})
        except budget.BudgetBlocked as e:
            out.append({"id": qid, "blocked": e.msg})
            if e.level != "arrears":  # 欠費只影響該服務商，其他題型可能用另一家，繼續試
                break
    return out


# ---------------- CLI ----------------

def main(argv: list[str] | None = None) -> int:
    """CLI：run --due｜run --qid N [--model M]｜requeue --qid N｜requeue --all｜show [--qid N]。"""
    from .db import get_engine

    ap = argparse.ArgumentParser(prog="python -m pathpilot.baseline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--due", action="store_true")
    r.add_argument("--qid", type=int)
    r.add_argument("--model")
    r.add_argument("--limit", type=int, default=5)
    rq = sub.add_parser("requeue")
    rq.add_argument("--qid", type=int)
    rq.add_argument("--all", action="store_true")
    sh = sub.add_parser("show")
    sh.add_argument("--qid", type=int)
    a = ap.parse_args(argv)
    eng = get_engine()
    if a.cmd == "run":
        if a.qid:
            res = run_question(eng, a.qid, actor="cli", model=a.model)
        elif a.due:
            res = run_due(eng, a.limit, model=a.model)
        else:
            ap.error("run 需要 --due 或 --qid")
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "requeue":
        with eng.begin() as c:
            if a.all:
                print(f"已排隊 {queue_all(c, 'cli')} 題")
            elif a.qid:
                queue(c, a.qid, "cli")
                print(f"q{a.qid} 已排隊")
            else:
                ap.error("requeue 需要 --qid 或 --all")
        return 0
    with eng.connect() as c:
        cond = [Question.id == a.qid] if a.qid else [Question.qtype.in_(BASELINE_QTYPES)]
        for r_ in c.execute(select(Question.id, Question.status, Question.media_status, Question.practice_only,
                                   Question.ai_baseline).where(*cond).order_by(Question.id)):
            print(r_.id, r_.status, r_.media_status, "練習題" if r_.practice_only else "",
                  json.dumps(r_.ai_baseline, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
