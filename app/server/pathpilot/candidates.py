# 用途：M3-2f 找錯題「做法②：自然出錯＋人工挑選標註」（2026-12-01）。
#       ① 生成：按出題方案每項的場景提示詞出候選（提示詞不要求、也不排除瑕疵），每個場景 PER_ITEM 個（默認 3，
#          即需要數量的 3 倍）；輪流出（先每個場景第 1 個，再第 2 個…），受 mediagen 單次上限、題庫每日上限和預算保險絲約束；
#          失敗只記賬不建記錄，下次重試。文件存 app/media/qbank/q<題號>/cand/<場景>-<序號>.jpg|mp4。
#       ② 挑選：標註員在後台標註頁把候選判為 flawed（有自然錯誤，需標框）／clean（確認乾淨）／discarded（棄用），可改判。
#       ③ 湊題：按出題方案的比例（方案中有埋錯的項數＝需要的有錯數，其餘＝需要的乾淨數）把已判定的候選放入題目
#          未標註的項（優先同場景），寫入標註；10 項都標完即 media_status=ready，再走原有審核上架。
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection

from . import budget, finderr, mediagen
from .models import QuestionCandidate, QuestionMedia
from .qbank import audit

PER_ITEM = 3  # 每個場景的候選數（需要數量的 3 倍）
VERDICTS = ("flawed", "clean", "discarded")


def natural_prompt(media_type: str, gen_prompt: str) -> str:
    """自然模式提示詞：只用場景描述，不要求也不排除瑕疵；圖片只要求不加水印標誌（避免和考點無關的干擾）。"""
    tail = "畫面不要出現任何水印或標誌。" if media_type == "image" else ""
    return f"{gen_prompt.strip()}\n{tail}".strip()[:1800]


def _scenes(conn: Connection, qid: int) -> tuple[dict, list[dict]]:
    q = finderr._q(conn, qid)
    items = [it for it in (q["content"] or {}).get("items", []) if 1 <= int(it.get("no") or 0) <= finderr.N_ITEMS]
    return q, sorted(items, key=lambda it: int(it["no"]))


def need(conn: Connection, qid: int) -> dict:
    """按出題方案的比例算整題需要的有錯／乾淨項數。"""
    _, items = _scenes(conn, qid)
    flawed = sum(1 for it in items if it.get("planted_errors"))
    return {"flawed": flawed, "clean": len(items) - flawed}


def todo(conn: Connection, qid: int, per_item: int = PER_ITEM) -> list[tuple[int, int]]:
    """尚未出的候選 (場景, 序號)，按序號優先輪流排列。"""
    _, items = _scenes(conn, qid)
    have = set(conn.execute(select(QuestionCandidate.src_item, QuestionCandidate.seq)
                            .where(QuestionCandidate.question_id == qid)).all())
    return [(int(it["no"]), k) for k in range(1, per_item + 1) for it in items if (int(it["no"]), k) not in have]


def generate(conn: Connection, qid: int, limit: int | None = None, per_item: int = PER_ITEM,
             gen: mediagen.Generator | None = None, actor: str = "system", dry_run: bool = False,
             media_root: Path | None = None) -> dict:
    """出一批自然模式候選（默認 MAX_PER_RUN 個）；返回 {done, failed, skipped, remaining, items}。"""
    gen = gen or mediagen.ark_generate
    root = media_root or mediagen.MEDIA_ROOT
    q, items = _scenes(conn, qid)
    kind = finderr.media_type_for(q["skill_code"])
    prompts = {int(it["no"]): str(it.get("gen_prompt", "")) for it in items}
    lst = todo(conn, qid, per_item)
    n = min(mediagen.MAX_PER_RUN, len(lst) if limit is None else max(0, limit))
    out = {"done": 0, "failed": 0, "skipped": 0, "remaining": len(lst), "items": []}
    for src, seq in lst[:n]:
        prompt = natural_prompt(kind, prompts[src])
        if dry_run:
            out["items"].append({"src": src, "seq": seq, "kind": kind, "prompt": prompt})
            continue
        try:
            budget.check(conn, "qbank")
        except budget.BudgetBlocked as e:
            out["skipped"] += 1
            out["items"].append({"src": src, "seq": seq, "error": e.msg})
            break
        if mediagen.used_today(conn, kind) >= mediagen.DAILY_CAP[kind]:
            out["skipped"] += 1
            out["items"].append({"src": src, "seq": seq, "error": f"{kind} 今日題庫生成已達上限 {mediagen.DAILY_CAP[kind]}"})
            break
        ref = f"q{qid}c{src}-{seq}"
        model = mediagen.IMAGE_MODEL if kind == "image" else mediagen.VIDEO_MODEL
        try:
            res = gen(kind, prompt)
        except Exception as e:  # noqa: BLE001 失敗記賬後繼續
            mediagen.record_usage(conn, kind, model, "qbank", ref, 0, 0, False, str(e))
            out["failed"] += 1
            out["items"].append({"src": src, "seq": seq, "error": str(e)[:300]})
            continue
        rel = f"qbank/q{qid}/cand/{src:02d}-{seq}.{res['ext']}"
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(res["data"])
        w, h, dur = mediagen.probe(path)
        tok = int(res.get("tokens", 0))
        mediagen.record_usage(conn, kind, res.get("model", model), "qbank", ref, 1, tok, True, task_id=res.get("task_id", ""))
        conn.execute(insert(QuestionCandidate).values(
            question_id=qid, src_item=src, seq=seq, media_type=kind, gen_prompt=prompt, file_rel=rel, width=w, height=h,
            duration_sec=round(dur, 2) if kind == "video" else 0.0, gen_model=str(res.get("model", model))[:48],
            status="generated", annotations=[]))
        out["done"] += 1
        out["remaining"] -= 1
        out["items"].append({"src": src, "seq": seq, "file": rel, "tokens": tok, "est_cny": mediagen.estimate_cost(kind, 1, tok)})
    if out["done"]:
        audit(conn, actor, "finderr.cand_gen", str(qid), {"done": out["done"], "failed": out["failed"]})
    return out


def _row(r) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in dict(r).items()}


def list_candidates(conn: Connection, qid: int) -> list[dict]:
    """題目的全部候選（後台視圖）。"""
    finderr._q(conn, qid)
    rows = conn.execute(select(QuestionCandidate.__table__).where(QuestionCandidate.question_id == qid)
                        .order_by(QuestionCandidate.src_item, QuestionCandidate.seq)).mappings()
    return [_row(r) for r in rows]


def summary(conn: Connection, qid: int, per_item: int = PER_ITEM) -> dict:
    """候選進度：需要的有錯／乾淨數、各狀態數、尚未出的候選數、題目已標註項數。"""
    cnt: dict[str, int] = {}
    for st in conn.execute(select(QuestionCandidate.status).where(QuestionCandidate.question_id == qid)).scalars():
        cnt[st] = cnt.get(st, 0) + 1
    done_items = conn.execute(select(QuestionMedia.item_no).where(
        QuestionMedia.question_id == qid, QuestionMedia.status == "annotated")).scalars().all()
    return {"need": need(conn, qid), "counts": cnt, "to_generate": len(todo(conn, qid, per_item)),
            "annotated_items": len(done_items)}


def get(conn: Connection, cid: int) -> dict:
    """單個候選；不存在拋 KeyError。"""
    r = conn.execute(select(QuestionCandidate.__table__).where(QuestionCandidate.id == cid)).mappings().first()
    if r is None:
        raise KeyError(cid)
    return dict(r)


def decide(conn: Connection, cid: int, verdict: str, anns: list | None, actor: str, ip: str = "") -> dict:
    """判定候選：flawed 需至少 1 個合格標註；clean／discarded 清空標註。已放入題目的不能改判（拋 ValueError）。"""
    c = get(conn, cid)
    if verdict not in VERDICTS:
        raise ValueError("verdict 只能是 flawed／clean／discarded")
    if c["status"] == "used":
        raise ValueError("該候選已放入題目，不能改判")
    q = finderr._q(conn, c["question_id"])
    norm: list[dict] = []
    if verdict == "flawed":
        anns = anns or []
        if not anns:
            raise ValueError("判為有錯需至少標 1 處")
        errs = finderr.validate_annotations(anns, c["media_type"], finderr.categories_for(q["skill_code"], q["content"]), c["duration_sec"])
        if errs:
            raise ValueError("；".join(errs))
        norm = finderr.normalize_annotations(anns)
    conn.execute(update(QuestionCandidate).where(QuestionCandidate.id == cid).values(
        status=verdict, annotations=norm, decided_by=actor[:48], decided_at=datetime.now(timezone.utc)))
    audit(conn, actor, "finderr.cand_decide", f"c{cid}", {"verdict": verdict, "n": len(norm)}, ip)
    return _row(get(conn, cid))


def fill(conn: Connection, qid: int, actor: str, ip: str = "") -> dict:
    """把已判定的候選放入題目尚未標註的項：方案有埋錯的項放 flawed、無埋錯的項放 clean，優先同場景。
    數量不夠拋 ValueError（說明還差多少），不做部分放入。返回 {filled, media_status}。"""
    _, items = _scenes(conn, qid)
    media = {r["item_no"]: r for r in finderr.list_media(conn, qid)}
    if len(media) < finderr.N_ITEMS:
        finderr.init_media(conn, qid, actor, ip)
        media = {r["item_no"]: r for r in finderr.list_media(conn, qid)}
    slots = [(int(it["no"]), "flawed" if it.get("planted_errors") else "clean") for it in items
             if media.get(int(it["no"]), {}).get("status") != "annotated"]
    pool = {v: [dict(r) for r in conn.execute(select(QuestionCandidate.__table__).where(
        QuestionCandidate.question_id == qid, QuestionCandidate.status == v).order_by(QuestionCandidate.id)).mappings()]
        for v in ("flawed", "clean")}
    short = {v: sum(1 for _, t in slots if t == v) - len(pool[v]) for v in ("flawed", "clean")}
    if any(n > 0 for n in short.values()):
        raise ValueError("候選不夠：" + "，".join(f"{'有錯' if v == 'flawed' else '乾淨'}還差 {n} 個"
                                                for v, n in short.items() if n > 0))
    filled = []
    for no, v in slots:
        cand = next((c for c in pool[v] if c["src_item"] == no), pool[v][0])
        pool[v].remove(cand)
        finderr.attach_media(conn, qid, no, cand["file_rel"], cand["width"], cand["height"], cand["duration_sec"],
                             cand["gen_model"], actor, ip)
        conn.execute(update(QuestionMedia).where(QuestionMedia.question_id == qid, QuestionMedia.item_no == no)
                     .values(gen_prompt=cand["gen_prompt"]))
        finderr.annotate(conn, qid, no, cand["annotations"], actor, ip)
        conn.execute(update(QuestionCandidate).where(QuestionCandidate.id == cand["id"]).values(status="used", used_item=no))
        filled.append({"item": no, "candidate": cand["id"], "verdict": v})
    audit(conn, actor, "finderr.cand_fill", str(qid), {"filled": len(filled)}, ip)
    return {"filled": filled, "media_status": finderr.refresh_media_status(conn, qid)}
