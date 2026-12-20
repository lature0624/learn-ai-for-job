# 用途：M13-2f 運營版「練習」入口（2026-12-11，用戶定：開）。
#       技能詳情頁「练习」只出 practice_only 且已上架的題；目前只開本地判分的題型（choice 選擇題），
#       即時判分並給正確答案、解析與出處。不寫任何作答記錄：不計勳章、階段、總榜、努力線，不佔每週正式題次數。
#       要調模型判分的練習題（基線降級的 practice_only）暫不在此出——上線前須先定每日練習上限（見 DAILY_MODEL_PRACTICE）。
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.engine import Connection

from .cited import image_path, public_attribution
from .models import Question, QuestionTemplate

LOCAL_QTYPES = ("choice",)  # 本地判分、不調模型 → 不限次數
DAILY_MODEL_PRACTICE = 0  # 調模型判分的練習每日上限；0＝暫不開放（保守做法，待用戶確認數字）
NOTE = "练习题不计入验证、勋章和总榜，也不占每周测试次数。"


class PracticeError(Exception):
    """練習接口錯誤（status＋中文說明）。"""

    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def _base():
    return (select(Question.id, Question.skill_code, Question.qtype, Question.content, Question.attribution,
                   Question.variables, QuestionTemplate.title)
            .join(QuestionTemplate, QuestionTemplate.code == Question.template_code)
            .where(Question.status == "approved", Question.practice_only.is_(True),
                   Question.qtype.in_(LOCAL_QTYPES)))


def _title(r) -> str:
    """題組顯示名：模板名＋主題（同一技能多組練習時便於區分；2026-12-13）。"""
    topic = (r.variables or {}).get("主題")
    return f"{r.title} · {topic}" if isinstance(topic, str) and topic else r.title


def list_for_skill(conn: Connection, skill_code: str) -> dict:
    """技能的練習題組列表（只含題組名、小題數、出處一行）；沒有則 items 為空。"""
    rows = conn.execute(_base().where(Question.skill_code == skill_code).order_by(Question.id)).all()
    items = []
    for r in rows:
        a = public_attribution(r.attribution)
        items.append({"id": r.id, "title": _title(r), "n_items": len((r.content or {}).get("items") or []),
                      "source": a["line"] if a else ""})
    from .mcp.practice import keys_of  # M19-4：該技能有沒有協作題練習

    return {"skill_code": skill_code, "items": items, "note": NOTE, "coop": bool(keys_of(skill_code))}


def _row(conn: Connection, qid: int):
    r = conn.execute(_base().where(Question.id == qid)).first()
    if r is None:
        raise PracticeError(404, "练习题不存在或已下架")
    return r


def get(conn: Connection, qid: int) -> dict:
    """單組練習題的作答視圖：題幹、小題（題目、題型、選項），不下發答案和解析。"""
    r = _row(conn, qid)
    c = r.content or {}
    return {"id": r.id, "skill_code": r.skill_code, "qtype": r.qtype, "title": _title(r), "stem": c.get("stem", ""),
            "items": [{"q": it.get("q", ""), "type": it.get("type"), "options": list(it.get("options") or []),
                       "images": [{"label": m.get("label", ""), "url": f"/api/practice/{r.id}/img/{n}/{k}"}
                                  for k, m in enumerate(it.get("images") or [])]}
                      for n, it in enumerate(c.get("items") or [])],
            "attribution": public_attribution(r.attribution), "note": NOTE}


def _norm(a) -> list[int] | None:
    """把一小題的作答規範為去重排序的序號列表；格式不對返回 None。"""
    if a is None:
        return []
    if not isinstance(a, list) or len(a) > 6 or not all(isinstance(x, int) and not isinstance(x, bool) for x in a):
        return None
    return sorted(set(a))


def check(conn: Connection, qid: int, answers) -> dict:
    """本地判分：answers 為每小題所選序號列表（未答給空列表）；返回逐題對錯、正確答案、解析和總分。不寫庫。"""
    r = _row(conn, qid)
    its = (r.content or {}).get("items") or []
    if not isinstance(answers, list) or len(answers) != len(its):
        raise PracticeError(400, f"需提交 {len(its)} 小题的作答")
    res, right = [], 0
    for it, a in zip(its, answers):
        mine = _norm(a)
        if mine is None or any(x >= len(it.get("options") or []) for x in mine):
            raise PracticeError(400, "作答格式不对")
        ok = mine == sorted(it.get("answer") or [])
        right += ok
        res.append({"correct": ok, "mine": mine, "answer": sorted(it.get("answer") or []),
                    "explain": it.get("explain", "")})
    return {"id": r.id, "total": len(its), "right": right, "items": res,
            "attribution": public_attribution(r.attribution), "note": NOTE}


def image_file(conn: Connection, qid: int, item: int, k: int):
    """M13-2g（b）練習題小題的第 k 張題內圖片的本地路徑（只限已上架練習題、app/media/cited 內的文件）。"""
    its = (_row(conn, qid).content or {}).get("items") or []
    imgs = (its[item].get("images") or []) if 0 <= item < len(its) and isinstance(its[item], dict) else []
    p = image_path(imgs[k].get("file", "")) if 0 <= k < len(imgs) and isinstance(imgs[k], dict) else None
    if p is None:
        raise PracticeError(404, "图片不存在")
    return p
