# 用途：M13-2 引用題導入（2026-12-11）。用戶 12-11 決定「中低端技能題目優先引用知名平台成熟試題；只用許可允許轉用的，
#       每題記來源、許可、原文鏈接」。本模塊把 cited_data/*.json 中按 M13-1 核查結果改編的題目導入 questions：
#       source="cited"、status=pending（管理員在後台審核通過後才上架；M13-2e 前期免審開時直接 approved）、attribution 記署名；冪等（按「來源條目」去重）。
#       許可白名單按 M14-5：CC0／CC BY／CC BY-SA／Apache-2.0／MIT／公有領域／書面授權；NC、ND 一律拒收。
#       用法：python -m pathpilot.cited import [文件…]（默認導入 cited_data 下全部批次）
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from sqlalchemy import insert, select
from sqlalchemy.engine import Connection

from . import qbank
from .mediagen import MEDIA_ROOT
from .models import Question

DATA_DIR = Path(__file__).with_name("cited_data")
SOURCE = "cited"
# 允許的許可（大小寫不敏感、按前綴匹配版本號）；NC／ND 先行拒收
ALLOWED = ("CC0", "CC BY", "CC BY-SA", "APACHE-2.0", "MIT", "PUBLIC DOMAIN", "公有領域", "書面授權")
REQUIRED = ("source", "author", "license", "url", "item", "modified")


def license_ok(lic: str) -> bool:
    """許可是否允許商業平台改編轉用（拒收 NC、ND）。"""
    u = (lic or "").strip().upper()
    if not u or re.search(r"\b(NC|ND)\b|NONCOMMERCIAL|NODERIVATIVES|非商業|禁止演繹", u):
        return False
    return any(u.startswith(a.upper()) for a in ALLOWED)


def validate_attribution(a: dict) -> list[str]:
    """校驗署名字段；返回問題列表（空＝通過）。"""
    if not isinstance(a, dict):
        return ["attribution 不是對象"]
    errs = [f"attribution 缺 {k}" for k in REQUIRED if not (isinstance(a.get(k), str) and a[k].strip())]
    if a.get("license") and not license_ok(a["license"]):
        errs.append(f"許可不允許轉用：{a['license']}")
    if a.get("url") and not str(a["url"]).startswith("https://"):
        errs.append("url 須為 https 原文鏈接")
    return errs


def credit_line(a: dict | None) -> str:
    """用戶端顯示的一行出處（題面署名，滿足 CC BY／Apache-2.0 的署名與修改說明要求）；非引用題返回空串。"""
    if not a or not a.get("source"):
        return ""
    return f"改編自 {a['source']}（{a.get('author', '')}），{a.get('license', '')}，{a.get('url', '')}，已修改"


def public_attribution(a: dict | None) -> dict | None:
    """下發給用戶端的出處（不含內部備註）；非引用題返回 None。"""
    if not a or not a.get("source"):
        return None
    return {k: a.get(k, "") for k in ("source", "author", "license", "url", "modified")} | {"line": credit_line(a)}


def missing_images(content) -> list[str]:
    """M13-2g（b）：選擇題小題引用的題內圖片須已放在 app/media/cited/ 下；返回缺失文件的錯誤列表。"""
    out = []
    for n, it in enumerate((content or {}).get("items") or [], 1) if isinstance(content, dict) else []:
        for m in (it.get("images") or []) if isinstance(it, dict) else []:
            f = m.get("file") if isinstance(m, dict) else None
            if isinstance(f, str) and not image_path(f):
                out.append(f"第 {n} 小題圖片文件不存在：{f}")
    return out


def image_path(rel: str) -> Path | None:
    """把 cited/ 下的相對路徑解析為本地文件（必須在 app/media/cited 內且存在）；不合法返回 None。"""
    if not isinstance(rel, str) or not qbank.CHOICE_IMG_RE.match(rel):
        return None
    root = (MEDIA_ROOT / "cited").resolve()
    p = (MEDIA_ROOT / rel).resolve()
    return p if p.is_relative_to(root) and p.is_file() else None


def sync_media() -> int:
    """M13-2g（b）把倉庫內 cited_data/assets/** 的引用素材補到 app/media/cited/**（內容相同不覆蓋；倉庫內是母本，重畫後以母本為準）；返回新複製文件數。"""
    import shutil

    src = DATA_DIR / "assets"
    n = 0
    for f in src.rglob("*") if src.is_dir() else []:
        dst = MEDIA_ROOT / "cited" / f.relative_to(src)
        if f.is_file() and not (dst.exists() and dst.read_bytes() == f.read_bytes()):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            n += 1
    return n


def import_items(conn: Connection, items: list[dict], actor: str = "system") -> dict:
    """導入一批引用題（pending）；已導入的來源條目跳過；校驗失敗的記錯不入庫。返回 {created, skipped, failed, ids, errors}。"""
    out = {"created": 0, "skipped": 0, "failed": 0, "ids": [], "errors": []}
    for it in items:
        ref = str(it.get("ref", "")).strip()
        tpl = qbank._tpl_dict(conn, it.get("template_code", ""))
        if not ref or tpl is None:
            out["failed"] += 1
            out["errors"].append(f"{ref or '?'}：缺 ref 或模板不存在")
            continue
        variables = dict(it.get("variables") or {}) | {"來源條目": ref}
        ck = qbank.combo_key(variables)
        if conn.execute(select(Question.id).where(Question.template_code == tpl["code"],
                                                  Question.combo_key == ck)).first():
            out["skipped"] += 1
            continue
        attr = it.get("attribution") or {}
        errs = validate_attribution(attr) + qbank.validate(tpl["qtype"], it.get("content"), tpl["skill_code"][:1], variables)
        errs += missing_images(it.get("content"))
        if errs:
            out["failed"] += 1
            out["errors"].append(f"{ref}：" + "；".join(errs))
            continue
        qid = conn.execute(insert(Question).values(
            template_code=tpl["code"], skill_code=tpl["skill_code"], kind=tpl["kind"], qtype=tpl["qtype"],
            variables=variables, combo_key=ck, content=it["content"], **qbank.initial_review(),
            media_status="pending" if tpl["needs_media"] else "none", source=SOURCE, gen_model="",
            gen_tokens=0, attribution=attr,
            practice_only=tpl["qtype"] in qbank.PRACTICE_QTYPES).returning(Question.id)).scalar_one()  # M13-2（c）
        out["created"] += 1
        out["ids"].append(qid)
    qbank.audit(conn, actor, "qbank.cited_import", "",
                {k: out[k] for k in ("created", "skipped", "failed")} | {"errors": out["errors"][:10],
                                                                  "auto_approved": qbank.auto_approve_on()})
    return out


def import_file(conn: Connection, path: Path, actor: str = "system") -> dict:
    """導入一個批次文件。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return import_items(conn, data.get("items") or [], actor)


def main(argv: list[str] | None = None) -> int:
    """命令行：導入 cited_data 下的批次（或指定文件），打印結果。"""
    from .db import get_engine

    ap = argparse.ArgumentParser(description="M13-2 引用題導入（pending，待後台審核）")
    ap.add_argument("cmd", choices=["import"])
    ap.add_argument("files", nargs="*")
    a = ap.parse_args(argv)
    files = [Path(f) for f in a.files] or sorted(DATA_DIR.glob("*.json"))
    rc = 0
    print(f"引用素材補齊 {sync_media()} 個文件")
    with get_engine().begin() as conn:
        for f in files:
            r = import_file(conn, f, actor="cli")
            print(f"{f.name}：新增 {r['created']}，跳過 {r['skipped']}，失敗 {r['failed']}")
            for e in r["errors"]:
                print("  ", e)
            rc |= 1 if r["failed"] else 0
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
