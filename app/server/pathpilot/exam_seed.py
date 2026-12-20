# 用途：正式題庫種子導入（2026-12-12，M15-4）。
#       讀 seed_data/exam/*.json（每技能一檔：choice＝選擇題正式微驗證卷、work＝作品題簡報、
#       practice＝自擬練習選擇題組〔2026-12-13，入庫即 practice_only，只進練習入口，不進正式抽題〕），建模板和題目並直接上架（前期免審）。
#       冪等：以（模板代碼, 題目 key）去重，已存在的不重建、不改狀態（後台下架過的不會重新上架）；內容先過 qbank.validate。
#       來源：本項目開發者按技能的 JD 依據和評分表自擬（source=inhouse）；引用題仍走 cited.py 並記出處。
#       改題：在 JSON 改好後加 --sync，把內容更新到已入庫、且還沒有人作答過的題（有作答記錄的題不動，避免改變已判分的依據）。
#       hold（2026-12-14，M17-3b）：choice 或 work 帶 "hold": "原因" 時只入庫為待審、不下發；測過純 AI 基線後刪掉 hold 再跑一次就會開放。
#       出題要求：單選的正確項不可總是最長的選項（2026-12-13 發現並修正；tests/test_choice_exam.py 有上限檢查）。
# 用法：cd app/server && .venv/bin/python -m pathpilot.exam_seed [--check｜--sync]
from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from . import qbank
from .models import Question, QuestionTemplate, TestAttempt

DATA_DIR = Path(__file__).parent / "seed_data" / "exam"
SOURCE = "inhouse"
ACTOR = "auto-prelaunch"
CHOICE_SEC_PER_ITEM = 60       # 選擇題每小題限時
WORK_SEC = 48 * 3600           # 作品題窗口（與 M4-3 一致）


def load(data_dir: Path = DATA_DIR) -> list[dict]:
    """讀全部技能檔；返回 [{skill, choice:{title, sets}, work:{title, briefs}, practice:{title, sets}}]。"""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(data_dir.glob("*.json"))]


def _item(x: list) -> dict:
    """[題目, 題型, 選項, 答案, 解析[, 圖片]]；圖片＝[[標籤, 文件名]…]，文件在 cited_data/assets/exam/（M16-3，tools/exam_art/render.py 生成）。"""
    q, t, o, a, e = x[:5]
    it = {"q": q, "type": t, "options": o, "answer": a, "explain": e}
    if len(x) > 5:
        it["images"] = [{"label": lab, "file": f"cited/exam/{f}.jpg"} for lab, f in x[5]]
    return it


def questions(d: dict) -> list[dict]:
    """把一個技能檔展開成題目列表：{template, title, kind, qtype, sec, key, content[, practice, topic]}。"""
    code, out = d["skill"], []
    for part, tpl in (("choice", "exam-choice"), ("practice", "practice-choice")):
        ch = d.get(part) or {}
        for s in ch.get("sets") or []:
            items = [_item(x) for x in s["items"]]
            out.append({"template": f"{code}-{tpl}-v1", "title": ch["title"], "kind": "micro", "qtype": "choice",
                        "sec": max(300, CHOICE_SEC_PER_ITEM * len(items)), "key": s["key"],
                        "practice": part == "practice", "hold": bool(ch.get("hold")), "topic": s.get("topic", ""),
                        "content": {"stem": s.get("stem") or "按題目選出正確答案；多選須全部選對才得分。", "items": items}})
    wk = d.get("work") or {}
    for b in wk.get("briefs") or []:
        out.append({"template": f"{code}-exam-work-v1", "title": wk["title"], "kind": "work", "qtype": "work_brief",
                    "sec": WORK_SEC, "key": b["key"], "hold": bool(wk.get("hold")), "content": {k: v for k, v in b.items() if k != "key"}})
    return out


def check(docs: list[dict]) -> list[str]:
    """離線校驗全部題目；返回錯誤列表。"""
    errs = []
    for d in docs:
        for q in questions(d):
            errs += [f"{d['skill']} {q['key']}：{e}" for e in qbank.validate(q["qtype"], q["content"], d["skill"][:1], {})]
    return errs


def seed(conn: Connection, docs: list[dict] | None = None, sync: bool = False) -> dict:
    """冪等導入；返回 {created, skipped[, updated]}。校驗不過拋 ValueError、整批不入庫。sync＝把改過的內容寫回未被作答的題。"""
    docs = load() if docs is None else docs
    errs = check(docs)
    if errs:
        raise ValueError("；".join(errs[:20]))
    from . import cited

    cited.sync_media()
    lost = [f"{q['key']}：{e}" for d in docs for q in questions(d) if q["qtype"] == "choice" for e in cited.missing_images(q["content"])]
    if lost:
        raise ValueError("；".join(lost[:20]))
    out = {"created": 0, "skipped": 0} | ({"updated": 0} if sync else {})
    for d in docs:
        for q in questions(d):
            conn.execute(pg_insert(QuestionTemplate).values(
                code=q["template"], skill_code=d["skill"], kind=q["kind"], qtype=q["qtype"], title=q["title"],
                time_limit_sec=q["sec"], variables={}, gen_instructions="（正式題，由 exam_seed 導入，不用模型生成）",
                needs_media=False, active=True).on_conflict_do_nothing(index_elements=["code"]))
            old = conn.execute(select(Question.id, Question.content, Question.status).where(
                Question.template_code == q["template"], Question.combo_key == q["key"])).first()
            if old:
                if old.status == "pending" and not q["hold"]:      # 取消 hold 後開放
                    qbank.review(conn, old.id, "approve", ACTOR, "取消 hold，開放正式題")
                if sync and old.content != q["content"] and not conn.execute(
                        select(TestAttempt.id).where(TestAttempt.question_id == old.id).limit(1)).first():
                    conn.execute(update(Question).where(Question.id == old.id).values(content=q["content"]))
                    out["updated"] += 1
                else:
                    out["skipped"] += 1
                continue
            qid = conn.execute(Question.__table__.insert().values(
                template_code=q["template"], skill_code=d["skill"], kind=q["kind"], qtype=q["qtype"],
                variables={"set": q["key"]} | ({"主題": q["topic"]} if q.get("topic") else {}),
                combo_key=q["key"], content=q["content"], status="pending", media_status="none", source=SOURCE,
                gen_model="", practice_only=q.get("practice", False)).returning(Question.id)).scalar_one()
            if not q["hold"]:
                qbank.review(conn, qid, "approve", ACTOR, "前期免審（用戶 2026-12-12：直接發佈）")
            out["created"] += 1
    return out


if __name__ == "__main__":
    if "--check" in sys.argv:
        e = check(load())
        print("\n".join(e) or "OK")
        raise SystemExit(1 if e else 0)
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c, sync="--sync" in sys.argv))
