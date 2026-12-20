# 用途：M13-3 找錯題自出題兜底——百煉視覺模型給候選題圖／鏡頭做「AI 預標註」（2026-12-12）。
#       對 question_candidates 中尚未判定（status=generated）、尚無預標註的候選：圖片送 1 張、視頻均勻抽 4 幀，
#       請模型判斷有無生成瑕疵、給出類別（只能用該題錯誤類別）、相對坐標框和（視頻）所在幀；
#       輸出經 finderr.validate_annotations 同一套規則校驗，不合格的框丟棄，結果寫入 ai_preannot，僅供後台標註參考，
#       不改候選 status、不放入題目、不上架（判定仍由後台「一鍵採用」或人工修改完成）。
#       主模型 VISION_MODEL，失敗換 VISION_MODEL_FAST；每次調用記 gen_usage（kind=vision，用途 qbank），受預算保險絲約束。
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from . import budget, finderr, grading, mediagen
from .config import get_settings
from .models import QuestionCandidate
from .qbank import audit

MAX_PER_RUN = 10  # 單次最多預標註的候選數
VERDICTS = ("flawed", "clean")
Grader = Callable[[str, str, str, list], dict]

SYSTEM = ("你是 AI 生成图片／视频的瑕疵检查员，只指出能从画面客观看到的生成错误，不评审美。"
          "看不清或不确定的不要报。全部输出用简体中文。只输出一个 JSON 对象，不要任何其他文字。")


# 2026-12-12 M13-3（c）：類別是繁體（qbank.IMG_ERR 等），模型按提示用簡體回答（如「材质」「透视」），
# 原樣比對會把整框丟掉。這裡把類別名中出現的簡體字轉回繁體再比對（只覆蓋三組類別用到的字）。
_S2T = str.maketrans("乱码产变质视画闪烁体异运动贯极电参数当错连", "亂碼產變質視畫閃爍體異運動貫極電參數當錯連")


def match_category(cat, cats: tuple[str, ...]) -> str | None:
    """把模型給的類別名對到允許類別（容忍簡繁差異和首尾空白）；對不上返回 None。"""
    if not isinstance(cat, str):
        return None
    key = cat.strip().translate(_S2T)
    for c in cats:
        if key == c or key == c.translate(_S2T):
            return c
    return None


def fix_box(b):
    """容錯修正模型給的框（2026-12-12）：0–1000 刻度→0–1；x+w 或 y+h 超出畫面但像左上右下角座標時按角座標換算；
    輕微越界裁回畫面內。無法修正返回原值（交給 finderr 校驗丟棄）。"""
    if not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in b)):
        return b
    x, y, w, h = (float(v) for v in b)
    if max(x, y, w, h) > 1 and max(x, y, w, h) <= 1000 and min(x, y, w, h) >= 0:
        x, y, w, h = x / 1000, y / 1000, w / 1000, h / 1000
    if (x + w > 1.0001 or y + h > 1.0001) and w > x and h > y and w <= 1 and h <= 1:
        w, h = w - x, h - y  # 角座標 [x1,y1,x2,y2]
    x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
    w, h = min(w, 1.0 - x), min(h, 1.0 - y)
    return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)] if w > 0 and h > 0 else b


def frame_times(duration: float, n: int = grading.FRAMES_PER_VIDEO) -> list[float]:
    """與 grading.video_frames 相同的抽幀時間點（秒）。"""
    dur = duration if duration and duration > 0 else 5.0
    return [dur * (0.1 + 0.8 * k / max(1, n - 1)) for k in range(n)]


def build_prompt(kind: str, cats: tuple[str, ...], scene: str, n_frames: int = 1) -> str:
    """預標註提示詞：說明場景、允許的類別和輸出格式。"""
    media = (f"下面是同一个 AI 生成视频镜头按时间顺序均匀抽取的 {n_frames} 帧（第 1 帧到第 {n_frames} 帧）。"
             if kind == "video" else "下面是一张 AI 生成的图片。")
    frame = '，"frame": 出现该问题的帧序号（1 起）' if kind == "video" else ""
    return (f"{media}\n生成时的场景描述：<<<{(scene or '').strip()[:600]}>>>\n"
            f"请检查画面中有没有生成瑕疵，类别只能从：{'、'.join(cats)} 中选（category 原样照抄这些词）。\n"
            "输出 JSON：{\"verdict\": \"flawed\" 或 \"clean\", \"reason\": 一句话总体说明, "
            "\"errors\": [{\"category\": 类别, \"box\": [x, y, w, h]（相对画面宽高 0–1，x、y 为左上角）"
            f"{frame}, \"note\": 不超过 40 字描述}}]}}。"
            "没有瑕疵时 verdict 为 clean、errors 为空列表；最多报 6 处。")


def normalize(out: dict, kind: str, cats: tuple[str, ...], duration: float, n_frames: int) -> dict:
    """把模型輸出轉成標註格式並校驗；不合格的框丟棄（記 dropped 數）。verdict 與保留的框數不一致時以框為準（模型判有錯但無合格框→unsure）。"""
    raw = out.get("errors") if isinstance(out.get("errors"), list) else []
    ts = frame_times(duration, max(1, n_frames))
    dur = duration if duration and duration > 0 else 5.0
    keep: list[dict] = []
    drops: list[dict] = []  # 丟棄的框和原因（供排查與後台查看）
    dropped = 0
    for e in raw[:finderr.MAX_ANN_PER_ITEM]:
        if not isinstance(e, dict):
            dropped += 1
            continue
        a = {"id": f"e{len(keep) + 1}", "category": match_category(e.get("category"), cats), "box": fix_box(e.get("box")),
             "note": str(e.get("note", ""))[:200], "t": None}
        if kind == "video":
            try:
                k = min(max(int(e.get("frame", 1)), 1), len(ts)) - 1
            except (TypeError, ValueError):
                k = 0
            a["t"] = [round(max(0.0, ts[k] - 0.5), 2), round(min(dur, ts[k] + 0.5), 2)]
        errs = finderr.validate_annotations([a], kind, cats, duration)
        if errs:
            dropped += 1
            drops.append({"raw": {k: e.get(k) for k in ("category", "box", "frame")}, "why": errs[:2]})
            continue
        keep.append(a)
    dropped += max(0, len(raw) - finderr.MAX_ANN_PER_ITEM)
    keep = finderr.normalize_annotations(keep)
    # 模型說有錯但框全不合格：標 unsure（需人工標框，不可一鍵採用），不能當成乾淨
    verdict = "flawed" if keep else ("unsure" if str(out.get("verdict", "")).strip() == "flawed" else "clean")
    return {"verdict": verdict, "annotations": keep,
            "reason": str(out.get("reason", ""))[:300], "model_verdict": str(out.get("verdict", ""))[:12],
            "dropped": dropped, "drops": drops[:finderr.MAX_ANN_PER_ITEM]}


def pending(conn: Connection, qid: int | None = None, limit: int = MAX_PER_RUN, redo: bool = False) -> list[int]:
    """待預標註的候選 id（未判定；redo=False 時跳過已有預標註的）。"""
    st = select(QuestionCandidate.id).where(QuestionCandidate.status == "generated")
    if qid is not None:
        st = st.where(QuestionCandidate.question_id == qid)
    if not redo:
        st = st.where(QuestionCandidate.ai_preannot == {})
    return list(conn.execute(st.order_by(QuestionCandidate.id).limit(limit)).scalars())


def annotate_one(conn: Connection, cid: int, grader: Grader | None = None, media_root: Path | None = None,
                 actor: str = "system") -> dict:
    """給一個候選做預標註並寫入 ai_preannot；返回寫入的內容。預算不足拋 budget.BudgetBlocked。"""
    grader = grader or grading.bailian_grade
    root = media_root or mediagen.MEDIA_ROOT
    c = conn.execute(select(QuestionCandidate.__table__).where(QuestionCandidate.id == cid)).mappings().one()
    q = finderr._q(conn, c["question_id"])
    cats = finderr.categories_for(q["skill_code"], q["content"])
    kind = c["media_type"]
    src = root / c["file_rel"]
    budget.check(conn, "qbank")
    imgs = (grading.video_frames(src, c["duration_sec"]) if kind == "video" else [grading.image_jpeg(src)]) \
        if src.is_file() else []
    now = datetime.now(timezone.utc).isoformat()
    if not imgs:
        res: dict = {"error": "媒體文件缺失或無法抽幀", "at": now}
    else:
        prompt = build_prompt(kind, cats, c["gen_prompt"], len(imgs))
        s = get_settings()
        res = {}
        for model in dict.fromkeys((s.VISION_MODEL, s.VISION_MODEL_FAST)):  # 主模型→備用模型
            try:
                g = grader(model, SYSTEM, prompt, imgs)
                out = normalize(g["out"], kind, cats, c["duration_sec"], len(imgs))
            except Exception as e:  # noqa: BLE001 記賬後換備用模型
                mediagen.record_usage(conn, "vision", model, "qbank", f"c{cid}pre", 0, 0, False, str(e)[:300])
                res = {"error": f"{model}: {str(e)[:200]}", "at": now}
                continue
            mediagen.record_usage(conn, "vision", g.get("model", model), "qbank", f"c{cid}pre", 1,
                                  int(g.get("tokens", 0)), True)
            res = {**out, "model": str(g.get("model", model))[:48], "tokens": int(g.get("tokens", 0)), "at": now}
            break
    conn.execute(update(QuestionCandidate).where(QuestionCandidate.id == cid).values(ai_preannot=res))
    audit(conn, actor, "finderr.cand_preannot", f"c{cid}",
          {"verdict": res.get("verdict"), "n": len(res.get("annotations", [])), "error": res.get("error", "")[:80]})
    return res


def run(conn: Connection, qid: int | None = None, limit: int = MAX_PER_RUN, grader: Grader | None = None,
        media_root: Path | None = None, actor: str = "system", redo: bool = False) -> dict:
    """批量預標註；返回 {done, failed, blocked, items}。預算保險絲生效即停。"""
    out = {"done": 0, "failed": 0, "blocked": "", "items": []}
    for cid in pending(conn, qid, min(limit, MAX_PER_RUN), redo):
        try:
            r = annotate_one(conn, cid, grader, media_root, actor)
        except budget.BudgetBlocked as e:
            out["blocked"] = e.msg
            break
        if r.get("error"):
            out["failed"] += 1
        else:
            out["done"] += 1
        out["items"].append({"id": cid, "verdict": r.get("verdict"), "n": len(r.get("annotations", [])),
                             "error": r.get("error", "")})
    return out


def adopt(conn: Connection, cid: int, actor: str, ip: str = "") -> dict:
    """後台「一鍵採用」：按 AI 預標註判定候選（flawed 帶框／clean）；無預標註或預標註失敗拋 ValueError。"""
    from . import candidates
    c = candidates.get(conn, cid)
    pre = c.get("ai_preannot") or {}
    if pre.get("verdict") not in VERDICTS:
        raise ValueError("該候選沒有可用的 AI 預標註")
    return candidates.decide(conn, cid, pre["verdict"], pre.get("annotations") or [], actor, ip)
