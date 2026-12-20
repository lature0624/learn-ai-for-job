# 用途：M13-4 平台初始學習鏈接導入（2026-12-12）。
#   - 18 項技能每項 3–5 條公開免費教程（中文優先 B站，另配 1 條英文 YouTube），掛「平台系統帳號」：
#     learn_links.source='platform'、user_id 為空（不建可登錄帳號、不得積分、不進貢獻榜），前端標「平台初始推荐」；
#   - 欄位校驗與用戶推薦同一套（標題／理由長度、語言、時長、平台白名單、引流文字），同技能同鏈接查重跳過；
#   - 每技能平台鏈接上限 MAX_PER_SKILL 條；入庫即 active，與用戶鏈接同規則排序、可被點踩／舉報（3 人舉報即隱藏）；
#   - 入庫後跑現有 linkcheck 切題檢查（DeepSeek），判不切題自動隱藏；B站存活檢查照舊交深圳端週檢。
#   數據文件：pathpilot/seed_data/learn_links_*.json，格式 {"items":[{skill,url,title,lang,duration_sec,reason,channel}]}。
#   用法：python -m pathpilot.seed_links <json> [--dry-run] [--no-topic]
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from . import links
from .models import LearnLink, Skill

SOURCE = "platform"
MAX_PER_SKILL = 5


def validate(item: dict) -> tuple[dict | None, str]:
    """校驗一條種子鏈接；返回 (規範化後的入庫值, '') 或 (None, 錯誤原因)。"""
    title, reason = str(item.get("title") or "").strip(), str(item.get("reason") or "").strip()
    if not links.TITLE_MIN <= len(title) <= links.TITLE_MAX:
        return None, "bad_title"
    if not links.REASON_MIN <= len(reason) <= links.REASON_MAX:
        return None, "bad_reason"
    lang = item.get("lang")
    if lang not in links.LANGS:
        return None, "bad_lang"
    dur = item.get("duration_sec")
    if not isinstance(dur, int) or not links.DUR_MIN <= dur <= links.DUR_MAX:
        return None, "bad_duration"
    try:
        clean, norm, plat = links.normalize_url(str(item.get("url") or ""))
    except links.LinkError as e:
        return None, e.code
    if links.ad_flags(title, reason):
        return None, "ad_text"
    return {"skill_code": str(item.get("skill") or ""), "url": clean, "url_norm": norm, "platform": plat,
            "title": title, "lang": lang, "duration_sec": dur, "reason": reason}, ""


def import_items(conn: Connection, items: list[dict], dry_run: bool = False) -> dict:
    """導入種子鏈接；返回 {inserted:[id], skipped:[{i,skill,reason}], per_skill:{code:n}}。"""
    skills = set(conn.execute(select(Skill.code)).scalars())
    have = dict(conn.execute(select(LearnLink.skill_code, func.count()).where(LearnLink.source == SOURCE)
                             .group_by(LearnLink.skill_code)).all())
    out: dict = {"inserted": [], "skipped": [], "per_skill": {}}
    for i, it in enumerate(items):
        v, err = validate(it)
        code = str(it.get("skill") or "")
        if not err and code not in skills:
            err = "unknown_skill"
        if not err and conn.execute(select(LearnLink.id).where(
                LearnLink.skill_code == code, LearnLink.url_norm == v["url_norm"])).first():
            err = "duplicate"
        if not err and have.get(code, 0) >= MAX_PER_SKILL:
            err = "skill_full"
        if err:
            out["skipped"].append({"i": i, "skill": code, "reason": err, "url": it.get("url")})
            continue
        have[code] = have.get(code, 0) + 1
        out["per_skill"][code] = out["per_skill"].get(code, 0) + 1
        if dry_run:
            continue
        new_id = conn.execute(pg_insert(LearnLink).values(
            **v, user_id=None, source=SOURCE, is_free=True, status="active")
            .on_conflict_do_nothing(constraint="uq_learn_links_skill_url").returning(LearnLink.id)).scalar()
        if new_id is not None:
            out["inserted"].append(new_id)
    return out


def main(argv: list[str] | None = None) -> int:
    """命令行入口：導入 JSON，默認入庫後跑切題檢查。"""
    from . import linkcheck
    from .db import get_engine

    ap = argparse.ArgumentParser(prog="seed_links")
    ap.add_argument("file")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-topic", action="store_true", help="不跑 DeepSeek 切題檢查（cron 會補）")
    a = ap.parse_args(argv)
    items = json.loads(Path(a.file).read_text(encoding="utf-8"))["items"]
    with get_engine().begin() as c:
        r = import_items(c, items, a.dry_run)
    print(json.dumps({"inserted": len(r["inserted"]), "per_skill": r["per_skill"], "skipped": r["skipped"]},
                     ensure_ascii=False, indent=1))
    if r["inserted"] and not a.no_topic:
        st = linkcheck.run_topic(get_engine(), n=len(r["inserted"]), only=r["inserted"])
        print("切題檢查：", json.dumps(st, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
