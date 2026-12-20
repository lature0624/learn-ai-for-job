# 用途：M3-2 找錯題引擎（2026-12-01）。PRD F-TST-8／F-TST-9：找錯題限時作答、圈點＋分類，按查準率和查全率評分，
#       兩者都 ≥ 80% 為通過。本模塊含：
#       ① 題圖／鏡頭記錄（question_media）：由出題方案建 10 項、掛接生成好的媒體文件、人工標註真實錯誤；
#          全部 10 項標註完成 → questions.media_status = ready（審核通過後才可下發）。
#       ② 評分（純函數，無數據庫）：考生的圈點與標註框做二分圖最大匹配，計 TP／FP／FN、查準率、查全率、分類正確率，
#          並給出每項的漏掉問題和誤報（供 M3-4 結果頁）。
#       坐標一律用相對值 0–1（x 向右、y 向下），與圖片實際像素無關；鏡頭另有時間 t（秒）。
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from .models import Question, QuestionMedia
from .qbank import IMG_ERR, SCH_ERR, SHOT_ERR, audit

N_ITEMS = 10
PASS_PRECISION = 0.8  # F-TST-9
PASS_RECALL = 0.8
BOX_TOL = 0.03  # 圈點落在標註框外 3%（相對寬高）以內也算命中，抵消手機點選誤差
TIME_TOL = 1.0  # 鏡頭：點選時間落在標註時段前後 1 秒內算命中
MAX_MARKS_PER_ITEM = 5  # 每項最多圈 5 處（防亂點）
MAX_ANN_PER_ITEM = 6  # 每項最多標 6 個真實錯誤
REQUIRE_CATEGORY = False  # 保守默認：位置對即算找到，分類單獨計分不影響通過（待用戶確認）


def categories_for(skill_code: str, content: dict | None = None) -> tuple[str, ...]:
    """題目的錯誤類別：原理圖題（content.cat_set="sch" 或 H 開頭技能）、B 路線鏡頭、A 路線圖片。"""
    if (content or {}).get("cat_set") == "sch" or skill_code.startswith("H"):
        return SCH_ERR
    return SHOT_ERR if skill_code.startswith("B") else IMG_ERR


def categories_of(conn: Connection, qid: int) -> tuple[str, ...]:
    """按題目 id 取錯誤類別。"""
    r = conn.execute(select(Question.skill_code, Question.content).where(Question.id == qid)).one()
    return categories_for(r.skill_code, r.content)


def media_type_for(skill_code: str) -> str:
    """技能對應的媒體類型。"""
    return "video" if skill_code.startswith("B") else "image"


# ---------------- 標註校驗 ----------------

def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_annotations(anns, media_type: str, cats: tuple[str, ...], duration: float = 0.0) -> list[str]:
    """校驗一項的標註列表（空列表＝確認該項無錯）；返回問題列表（空＝通過）。"""
    if not isinstance(anns, list):
        return ["annotations 需為列表"]
    if len(anns) > MAX_ANN_PER_ITEM:
        return [f"每項最多 {MAX_ANN_PER_ITEM} 個標註"]
    errs: list[str] = []
    ids = set()
    for i, a in enumerate(anns, 1):
        if not isinstance(a, dict):
            errs.append(f"第 {i} 個標註不是對象")
            continue
        if a.get("category") not in cats:
            errs.append(f"第 {i} 個標註類別不在允許範圍")
        b = a.get("box")
        if not (isinstance(b, list) and len(b) == 4 and all(_num(v) for v in b)
                and 0 <= b[0] <= 1 and 0 <= b[1] <= 1 and 0 < b[2] <= 1 and 0 < b[3] <= 1
                and b[0] + b[2] <= 1.0001 and b[1] + b[3] <= 1.0001):
            errs.append(f"第 {i} 個標註框需為 [x,y,w,h] 相對值且在畫面內")
        t = a.get("t")
        if media_type == "video":
            if not (isinstance(t, list) and len(t) == 2 and all(_num(v) for v in t) and 0 <= t[0] <= t[1]
                    and (duration <= 0 or t[1] <= duration + 0.01)):
                errs.append(f"第 {i} 個標註需時段 t=[開始秒,結束秒] 且不超出鏡頭時長")
        elif t is not None:
            errs.append(f"第 {i} 個標註：圖片不應有時段")
        aid = a.get("id", f"e{i}")
        if not isinstance(aid, str) or not aid or aid in ids:
            errs.append(f"第 {i} 個標註 id 缺失或重複")
        ids.add(aid)
        if not isinstance(a.get("note", ""), str) or len(a.get("note", "")) > 200:
            errs.append(f"第 {i} 個標註說明需 ≤ 200 字")
    return errs


def normalize_annotations(anns: list[dict]) -> list[dict]:
    """補 id、去多餘欄位（只存約定欄位）。"""
    out = []
    for i, a in enumerate(anns, 1):
        out.append({"id": a.get("id") or f"e{i}", "category": a["category"],
                    "box": [round(float(v), 4) for v in a["box"]],
                    "t": [round(float(v), 2) for v in a["t"]] if a.get("t") is not None else None,
                    "note": a.get("note", "")})
    return out


# ---------------- 題圖記錄（數據庫） ----------------

def _q(conn: Connection, qid: int) -> dict:
    q = conn.execute(select(Question.__table__).where(Question.id == qid)).mappings().first()
    if q is None:
        raise KeyError(qid)
    if q["qtype"] != "find_errors":
        raise ValueError("不是找錯題")
    return dict(q)


def init_media(conn: Connection, qid: int, actor: str, ip: str = "") -> int:
    """按出題方案為找錯題建 10 項題圖記錄（已存在的項不動）；返回新建條數。"""
    q = _q(conn, qid)
    items = (q["content"] or {}).get("items") or []
    mt = media_type_for(q["skill_code"])
    have = set(conn.execute(select(QuestionMedia.item_no).where(QuestionMedia.question_id == qid)).scalars())
    n = 0
    for it in items[:N_ITEMS]:
        no = int(it.get("no") or 0)
        if not 1 <= no <= N_ITEMS or no in have:
            continue
        conn.execute(QuestionMedia.__table__.insert().values(
            question_id=qid, item_no=no, media_type=mt, gen_prompt=str(it.get("gen_prompt", ""))[:2000], annotations=[]))
        have.add(no)
        n += 1
    if n:
        audit(conn, actor, "finderr.init_media", str(qid), {"created": n}, ip)
    refresh_media_status(conn, qid)
    return n


def list_media(conn: Connection, qid: int) -> list[dict]:
    """題目的全部題圖記錄（後台視圖，含標註和出題方案中的預期埋錯）。"""
    q = _q(conn, qid)
    planned = {int(it.get("no") or 0): it.get("planted_errors", []) for it in (q["content"] or {}).get("items", [])}
    rows = conn.execute(select(QuestionMedia.__table__).where(QuestionMedia.question_id == qid)
                        .order_by(QuestionMedia.item_no)).mappings()
    out = []
    for r in rows:
        d = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in dict(r).items()}
        d["planned_errors"] = planned.get(r["item_no"], [])
        out.append(d)
    return out


def _item(conn: Connection, qid: int, item_no: int) -> dict:
    r = conn.execute(select(QuestionMedia.__table__).where(QuestionMedia.question_id == qid,
                                                           QuestionMedia.item_no == item_no)).mappings().first()
    if r is None:
        raise KeyError((qid, item_no))
    return dict(r)


def attach_media(conn: Connection, qid: int, item_no: int, file_rel: str, width: int, height: int,
                 duration_sec: float = 0.0, gen_model: str = "", actor: str = "system", ip: str = "") -> None:
    """掛接已生成的媒體文件；換文件會清空舊標註（需重新標註）。"""
    _q(conn, qid)
    _item(conn, qid, item_no)
    if not file_rel or file_rel.startswith("/") or ".." in file_rel.split("/"):
        raise ValueError("file_rel 需為 app/media 下的相對路徑")
    conn.execute(update(QuestionMedia).where(QuestionMedia.question_id == qid, QuestionMedia.item_no == item_no).values(
        file_rel=file_rel[:200], width=int(width), height=int(height), duration_sec=float(duration_sec),
        gen_model=gen_model[:48], status="generated", annotations=[], annotated_by="", annotated_at=None))
    audit(conn, actor, "finderr.attach", f"{qid}#{item_no}", {"file": file_rel[:200], "model": gen_model[:48]}, ip)
    refresh_media_status(conn, qid)


def annotate(conn: Connection, qid: int, item_no: int, anns: list, actor: str, ip: str = "") -> dict:
    """人工標註一項的真實錯誤（空列表＝確認無錯）；媒體未生成拋 ValueError。返回該項記錄。"""
    q = _q(conn, qid)
    it = _item(conn, qid, item_no)
    if it["status"] == "pending" or not it["file_rel"]:
        raise ValueError("媒體尚未生成，不能標註")
    errs = validate_annotations(anns, it["media_type"], categories_for(q["skill_code"], q["content"]), it["duration_sec"])
    if errs:
        raise ValueError("；".join(errs))
    norm = normalize_annotations(anns)
    conn.execute(update(QuestionMedia).where(QuestionMedia.id == it["id"]).values(
        annotations=norm, status="annotated", annotated_by=actor[:48], annotated_at=datetime.now(timezone.utc)))
    audit(conn, actor, "finderr.annotate", f"{qid}#{item_no}", {"n": len(norm)}, ip)
    refresh_media_status(conn, qid)
    return _item(conn, qid, item_no)


def refresh_media_status(conn: Connection, qid: int) -> str:
    """10 項都已標註 → ready，否則 pending；寫回 questions.media_status 並返回。"""
    sts = list(conn.execute(select(QuestionMedia.status).where(QuestionMedia.question_id == qid)).scalars())
    ms = "ready" if len(sts) == N_ITEMS and all(s == "annotated" for s in sts) else "pending"
    conn.execute(update(Question).where(Question.id == qid).values(media_status=ms))
    return ms


def truth_items(conn: Connection, qid: int) -> dict[int, list[dict]]:
    """評分用的標準答案：{item_no: 標註列表}。"""
    rows = conn.execute(select(QuestionMedia.item_no, QuestionMedia.annotations)
                        .where(QuestionMedia.question_id == qid)).all()
    return {no: list(anns or []) for no, anns in rows}


# ---------------- 評分（純函數） ----------------

def validate_answers(answers, item_nos, media_type: str, cats: tuple[str, ...]) -> list[str]:
    """校驗考生答卷 {item_no: [{"x","y","category","t"?}]}；未作答的項視為「無錯」。"""
    if not isinstance(answers, dict):
        return ["答卷需為對象"]
    errs = []
    for k, marks in answers.items():
        try:
            no = int(k)
        except (TypeError, ValueError):
            errs.append(f"未知項 {k}")
            continue
        if no not in item_nos:
            errs.append(f"未知項 {k}")
            continue
        if not isinstance(marks, list) or len(marks) > MAX_MARKS_PER_ITEM:
            errs.append(f"第 {no} 項最多圈 {MAX_MARKS_PER_ITEM} 處")
            continue
        for m in marks:
            if not (isinstance(m, dict) and _num(m.get("x")) and _num(m.get("y"))
                    and 0 <= m["x"] <= 1 and 0 <= m["y"] <= 1 and m.get("category") in cats):
                errs.append(f"第 {no} 項圈點格式錯誤")
                break
            if media_type == "video" and not (_num(m.get("t")) and m["t"] >= 0):
                errs.append(f"第 {no} 項圈點缺時間")
                break
    return errs


def _hit(mark: dict, ann: dict, tol: float, t_tol: float) -> bool:
    x, y, w, h = ann["box"]
    if not (x - tol <= mark["x"] <= x + w + tol and y - tol <= mark["y"] <= y + h + tol):
        return False
    t = ann.get("t")
    if t is not None:
        mt = mark.get("t")
        if mt is None or not (t[0] - t_tol <= mt <= t[1] + t_tol):
            return False
    return True


def _match(marks: list[dict], anns: list[dict], tol: float, t_tol: float, require_category: bool) -> dict[int, int]:
    """圈點與標註的二分圖最大匹配（增廣路）；同類別候選優先，使分類正確數盡量大。返回 {mark_idx: ann_idx}。"""
    cand = []
    for m in marks:
        c = [j for j, a in enumerate(anns) if _hit(m, a, tol, t_tol)
             and (not require_category or a["category"] == m.get("category"))]
        c.sort(key=lambda j: anns[j]["category"] != m.get("category"))
        cand.append(c)
    owner: dict[int, int] = {}  # ann_idx → mark_idx

    def aug(i: int, seen: set[int]) -> bool:
        for j in cand[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in owner or aug(owner[j], seen):
                owner[j] = i
                return True
        return False

    for i in range(len(marks)):
        aug(i, set())
    return {i: j for j, i in owner.items()}


def _ratio(a: int, b: int) -> float:
    return round(a / b, 4) if b else 1.0


def score(truth: dict[int, list[dict]], answers: dict, tol: float = BOX_TOL, t_tol: float = TIME_TOL,
          require_category: bool = REQUIRE_CATEGORY, line: float | None = None) -> dict:
    """按標準答案給答卷評分。查準率＝命中圈點／全部圈點（未圈任何點記 1）；查全率＝找到的錯誤／全部錯誤（無錯記 1）；
    兩者都 ≥ 80% 為通過；line 為按純 AI 基線抬高後的通過線（M11-2，兩者都須 ≥ line）。
    返回總分和每項明細（漏掉的錯誤、誤報圈點、分類是否正確）。"""
    tp = fp = fn = cat_ok = 0
    by_cat: dict[str, dict] = {}
    items = []
    for no in sorted(truth):
        anns = truth[no]
        marks = list(answers.get(no, answers.get(str(no), [])) or [])
        m = _match(marks, anns, tol, t_tol, require_category)
        hit_anns = set(m.values())
        item_cat_ok = sum(1 for i, j in m.items() if marks[i].get("category") == anns[j]["category"])
        tp += len(m)
        fp += len(marks) - len(m)
        fn += len(anns) - len(hit_anns)
        cat_ok += item_cat_ok
        for j, a in enumerate(anns):
            c = by_cat.setdefault(a["category"], {"total": 0, "found": 0})
            c["total"] += 1
            c["found"] += j in hit_anns
        items.append({
            "item_no": no, "n_errors": len(anns), "n_marks": len(marks), "found": len(m),
            "missed": [{"id": a["id"], "category": a["category"], "box": a["box"], "t": a.get("t"), "note": a.get("note", "")}
                       for j, a in enumerate(anns) if j not in hit_anns],
            "false_marks": [marks[i] for i in range(len(marks)) if i not in m],
            "wrong_category": [{"mark": marks[i], "truth": anns[j]["category"]} for i, j in m.items()
                               if marks[i].get("category") != anns[j]["category"]],
        })
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    th_p, th_r = (PASS_PRECISION, PASS_RECALL) if line is None else (max(PASS_PRECISION, line), max(PASS_RECALL, line))
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall,
            "category_accuracy": _ratio(cat_ok, tp),
            "passed": precision >= th_p and recall >= th_r,
            "thresholds": {"precision": th_p, "recall": th_r},
            "by_category": by_cat, "items": items}
