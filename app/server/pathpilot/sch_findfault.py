# 用途：M11-6（f）H3 原理圖找錯題建題（2026-12-07）。
#       題型沿用找錯題 find_errors（10 項、逐項圈點＋選類別、查準率／查全率評分、純 AI 基線閘）；
#       題圖由 hwcheck.schematic 按 seed 程序繪製並埋錯，標準答案（錯誤框）由繪製坐標直接得出，
#       因此建題時即完成「出圖＋標註」，題目 media_status=ready、status=pending，後台審核通過且跑完基線才下發。
#       content.cat_set="sch" 讓找錯題引擎使用原理圖的 6 類錯誤（qbank.SCH_ERR）。
#       CLI：python -m pathpilot.sch_findfault seed --skill <技能代碼> [--n 1] [--seed N]
from __future__ import annotations

import argparse
import random

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from . import finderr, mediagen
from .hwcheck import schematic
from .models import Question, QuestionTemplate, Skill
from .qbank import SCH_ERR, audit

TIME_LIMIT_SEC = 8 * 60  # 保守口徑：10 張原理圖 8 分鐘（圖片找錯題 5 分鐘；讀電路比看圖慢，記待提醒）
GEN_MODEL = "schematic-gen-v1"
STEM = ("下面 10 張是小電路的原理圖，圖底灰條寫了電路條件（電壓、器件限制）。每張可能有 1 處設計錯誤，也可能完全正確。"
        "在錯誤位置圈點並選擇錯誤類型；認為沒有錯就直接下一張。可以使用 AI 工具。")
assert tuple(schematic.CATEGORIES) == SCH_ERR  # 兩處類別定義必須一致


def template_code(prefix: str = "SCH") -> str:
    """原理圖找錯模板代碼。"""
    return f"{prefix}-findfault-v1"[:48]


def build_content(items: list[dict]) -> dict:
    """由 schematic.write_set 的結果組題目 content（格式與 LLM 出題方案一致，可過 qbank.validate）。"""
    return {"cat_set": "sch", "stem": STEM, "items": [
        {"no": it["no"], "gen_prompt": f"{it['title']}（場景 {it['scene']}，故障 {it['fault'] or '無'}）",
         "planted_errors": [{"category": a["category"], "where": it["title"], "looks_like": a["note"][:200]}
                            for a in it["anns"]]} for it in items]}


def seed_question(conn: Connection, skill_code: str, seed: int | None = None, actor: str = "system",
                  prefix: str = "SCH", media_root=None) -> int:
    """建 1 道原理圖找錯題（冪等：同模板同 seed 已有則直接返回 id）；出圖、掛接、自動標註；返回題目 id。"""
    if not conn.execute(select(Skill.code).where(Skill.code == skill_code)).first():
        raise ValueError(f"技能 {skill_code} 不存在")
    seed = random.SystemRandom().randrange(1 << 30) if seed is None else int(seed)
    code = template_code(prefix)
    conn.execute(pg_insert(QuestionTemplate).values(
        code=code, skill_code=skill_code, kind="micro", qtype="find_errors", title="原理圖找錯（10 張，8 分鐘）",
        time_limit_sec=TIME_LIMIT_SEC, variables={}, gen_instructions="（題圖由 hwcheck.schematic 程序繪製並埋錯，不用模型出題）",
        needs_media=True, active=True).on_conflict_do_nothing(index_elements=["code"]))
    key = f"seed{seed}"
    qid = conn.execute(select(Question.id).where(Question.template_code == code, Question.combo_key == key)).scalar()
    if qid is not None:
        return qid
    root = media_root or mediagen.MEDIA_ROOT
    qid = conn.execute(Question.__table__.insert().values(
        template_code=code, skill_code=skill_code, kind="micro", qtype="find_errors", variables={"seed": seed},
        combo_key=key, content={"cat_set": "sch", "stem": STEM, "items": []}, status="pending", media_status="pending",
        source="schematic", gen_model=GEN_MODEL).returning(Question.id)).scalar_one()
    rel_dir = f"qbank/q{qid}"
    items = schematic.write_set(seed, root / rel_dir)
    conn.execute(Question.__table__.update().where(Question.id == qid).values(content=build_content(items)))
    finderr.init_media(conn, qid, actor)
    from PIL import Image

    for it in items:
        with Image.open(root / rel_dir / it["file"]) as im:
            w, h = im.size
        finderr.attach_media(conn, qid, it["no"], f"{rel_dir}/{it['file']}", w, h, gen_model=GEN_MODEL, actor=actor)
        finderr.annotate(conn, qid, it["no"], it["anns"], actor=GEN_MODEL)
    audit(conn, actor, "sch.seed", f"q{qid}", {"skill": skill_code, "seed": seed,
                                              "faults": sum(1 for i in items if i["fault"])})
    return qid


def main(argv: list[str] | None = None) -> int:
    from .db import get_engine

    ap = argparse.ArgumentParser(prog="python -m pathpilot.sch_findfault")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="建原理圖找錯題（pending，待後台審核；基線由 cron 自動跑）")
    s.add_argument("--skill", required=True)
    s.add_argument("--n", type=int, default=1)
    s.add_argument("--seed", type=int)
    a = ap.parse_args(argv)
    for i in range(max(1, min(a.n, 10))):
        with get_engine().begin() as c:
            qid = seed_question(c, a.skill, None if a.seed is None else a.seed + i, actor="cli")
        print("question:", qid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
