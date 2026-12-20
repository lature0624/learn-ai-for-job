# 用途：M3-1 題庫命令行（2026-12-01）。M9 後台界面上線前，管理員在本機用它看模板、生成、審核題目；
#       每個寫操作都記入 admin_audit_log。
# 用法（在 app/server 下）：
#   .venv/bin/python -m pathpilot.qbank_cli seed                       # 重寫首批模板
#   .venv/bin/python -m pathpilot.qbank_cli templates                  # 模板與題數
#   .venv/bin/python -m pathpilot.qbank_cli generate B1-1-fix-script-v1 -n 2
#   .venv/bin/python -m pathpilot.qbank_cli list --status pending
#   .venv/bin/python -m pathpilot.qbank_cli show 12
#   .venv/bin/python -m pathpilot.qbank_cli review 12 approve --note "可用"
#   .venv/bin/python -m pathpilot.qbank_cli mediagen 41 --items 1 [--dry-run]   # M3-2b 找錯題出圖／出視頻（付費，默認 1 項）
#   .venv/bin/python -m pathpilot.qbank_cli mediagen 41 --natural -n 10 [--dry-run] # M3-2f 自然出錯候選（每場景 3 個，輪流出）
#   .venv/bin/python -m pathpilot.qbank_cli candidates 41               # M3-2f 候選進度
#   .venv/bin/python -m pathpilot.qbank_cli preannot 41 [-n 10] [--redo]  # M13-3 百煉預標註未判定候選（付費，逐個提交）
#   .venv/bin/python -m pathpilot.qbank_cli fill 41                     # M3-2f 按比例把已判定候選放入題目
#   .venv/bin/python -m pathpilot.qbank_cli usage                      # 近 30 天生成用量與估算費用
from __future__ import annotations

import argparse
import getpass
import json

from . import budget, candidates, mediagen, preannot, qbank
from .db import get_engine


def main(argv: list[str] | None = None) -> int:
    """命令行入口；返回退出碼。"""
    ap = argparse.ArgumentParser(prog="qbank_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed")
    sub.add_parser("templates")
    g = sub.add_parser("generate"); g.add_argument("template"); g.add_argument("-n", type=int, default=2)
    ls = sub.add_parser("list"); ls.add_argument("--status"); ls.add_argument("--template"); ls.add_argument("--limit", type=int, default=20)
    sh = sub.add_parser("show"); sh.add_argument("qid", type=int)
    rv = sub.add_parser("review"); rv.add_argument("qid", type=int)
    rv.add_argument("action", choices=["approve", "reject", "retire"]); rv.add_argument("--note", default="")
    mg = sub.add_parser("mediagen"); mg.add_argument("qid", type=int); mg.add_argument("--items", default="")
    mg.add_argument("-n", type=int, default=None); mg.add_argument("--dry-run", action="store_true")
    mg.add_argument("--natural", action="store_true", help="M3-2f 自然出錯候選模式")
    cd = sub.add_parser("candidates"); cd.add_argument("qid", type=int)
    pa = sub.add_parser("preannot"); pa.add_argument("qid", type=int); pa.add_argument("-n", type=int, default=preannot.MAX_PER_RUN)
    pa.add_argument("--redo", action="store_true", help="已有預標註的也重做")
    fl = sub.add_parser("fill"); fl.add_argument("qid", type=int)
    us = sub.add_parser("usage"); us.add_argument("--days", type=int, default=30)
    a = ap.parse_args(argv)
    actor = "cli:" + getpass.getuser()
    if a.cmd == "preannot":  # 付費調用：每個候選單獨提交，中途失敗不丟已完成的
        with get_engine().begin() as c:
            ids = preannot.pending(c, a.qid, min(a.n, preannot.MAX_PER_RUN), a.redo)
        for cid in ids:
            try:
                with get_engine().begin() as c:
                    r = preannot.annotate_one(c, cid, actor=actor)
            except budget.BudgetBlocked as e:
                print(f"c{cid} 停止：{e.msg}")
                break
            print(f"c{cid} {r.get('verdict') or '失敗'} 框 {len(r.get('annotations', []))} {r.get('error', '') or r.get('reason', '')[:60]}")
        print(f"共 {len(ids)} 個")
        return 0
    with get_engine().begin() as c:
        if a.cmd == "seed":
            print(f"模板 {qbank.seed_templates(c)} 個")
        elif a.cmd == "templates":
            for t in qbank.template_stats(c):
                print(f"{t['code']:28} {t['skill_code']:5} {t['qtype']:12} 組合 {t['combos_total']:4}  {t['counts']}")
        elif a.cmd == "generate":
            r = qbank.generate(c, a.template, a.n, actor=actor)
            print(json.dumps(r, ensure_ascii=False))
        elif a.cmd == "list":
            r = qbank.list_questions(c, a.status, a.template, None, a.limit, 0)
            print(f"共 {r['total']} 題")
            for q in r["items"]:
                print(f"#{q['id']:<5} {q['status']:9} {q['template_code']:28} {q['variables']}  {q['content'].get('stem', '')[:40]}")
        elif a.cmd == "show":
            q = qbank.get_question(c, a.qid)
            print(json.dumps(q, ensure_ascii=False, indent=1) if q else "不存在")
        elif a.cmd == "review":
            q = qbank.review(c, a.qid, a.action, actor, a.note)
            print(f"#{q['id']} → {q['status']}")
        elif a.cmd == "mediagen":
            items = [int(x) for x in a.items.split(",") if x.strip()] or None
            if a.natural:
                r = candidates.generate(c, a.qid, a.n, actor=actor, dry_run=a.dry_run)
                print(json.dumps(r, ensure_ascii=False, indent=1))
                return 0
            r = mediagen.generate_for_question(c, a.qid, items, a.n, actor=actor, dry_run=a.dry_run)
            print(json.dumps(r, ensure_ascii=False, indent=1))
        elif a.cmd == "candidates":
            print(json.dumps(candidates.summary(c, a.qid), ensure_ascii=False))
            for x in candidates.list_candidates(c, a.qid):
                print(f"c{x['id']:<5} 場景{x['src_item']:>2}-{x['seq']} {x['status']:9} 標註 {len(x['annotations'] or [])} AI {(x.get('ai_preannot') or {}).get('verdict', '-')} {x['file_rel']}")
        elif a.cmd == "fill":
            print(json.dumps(candidates.fill(c, a.qid, actor), ensure_ascii=False))
        elif a.cmd == "usage":
            for u in mediagen.usage_summary(c, a.days):
                print(f"{u['kind']:6} {u['purpose']:8} 調用 {u['calls']:4}  成功 {u['ok_units']:4}  tokens {u['tokens']:>9}  估算 ¥{u['est_cny']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
