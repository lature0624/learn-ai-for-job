# 用途：選擇題正式微驗證（2026-12-12，M15-3／M15-4，用戶令「用成熟題庫中可 AI／程序自動判分的題型」）。
#       ① 正式題＝qtype=choice 且 practice_only=False（練習題照舊走 practice.py，兩者不混用：練習會公開答案）；
#       ② 程序判分，答對比例 ≥ PASS_LINE（80%）通過；未答的小題算錯；
#          M17-12（2026-12-13，用戶同意）：不可使用 AI；先確認規則再開始；逐題限時 20–40 秒、答完不能返回，一次只下發一題；
#          中途離開時當前題照常走完時間（記未答），回來後繼續下一題；計時以服務端為準；
#       ③ 單選、多選的選項順序按作答 id 打亂（判斷題不打亂），作答中不下發答案與解析，交卷後才給；
#       M16-3（2026-12-13）：小題可帶題內圖片（看圖作答），圖片走簽名鏈接；選項全為「圖 N」的小題不打亂，免得編號看錯；
#       ④ 通過即重算狀態階梯。不調用任何模型，模型服務欠費或故障時照常可用。
from __future__ import annotations

import hmac
import math
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from . import attempts as att
from . import progress
from .models import Question, TestAttempt

QTYPE = "choice"
PASS_LINE = 0.8
LIMIT_MIN, LIMIT_MAX = 20, 40  # 每小題限時範圍（秒）
ITEM_GRACE_SEC = 4            # 網絡延遲寬限（秒）
LEAVE_SEC = 120               # 整卷總時限在各題限時之和以外多留的時間（中途離開、網絡慢）
IMG_TTL_SEC = 3600            # 交卷後看講評時題內圖片鏈接的有效期
IMG_OPT_RE = re.compile(r"^[圖图] ?\d$")


def option_order(attempt_id: int, n: int, item: dict) -> list[int]:
    """第 n 小題（從 0 起）在本次作答中的選項順序：返回原序號列表；判斷題和「圖 1／圖 2…」選項保持原順序。"""
    order = list(range(len(item.get("options") or [])))
    if item.get("type") != "tf" and not all(IMG_OPT_RE.match(str(o)) for o in item.get("options") or []):
        random.Random(f"choice:{attempt_id}:{n}").shuffle(order)
    return order


def img_no(n: int, k: int) -> int:
    """第 n 小題第 k 張圖的簽名編號（從 1000 起，與找錯題的題圖編號分開）。"""
    return 1000 + n * 10 + k


def view_items(attempt_id: int, content: dict, exp: int = 0) -> list[dict]:
    """下發小題：題目、題型、打亂後的選項、題內圖片的簽名鏈接（有效到 exp）；不含答案、解析和圖片文件名。"""
    out = []
    for n, it in enumerate(content.get("items") or []):
        v = {"q": it.get("q", ""), "type": it.get("type"),
             "options": [it["options"][k] for k in option_order(attempt_id, n, it)]}
        if it.get("images"):
            v["images"] = [{"label": m.get("label", ""),
                            "url": f"/api/test/choice-img/{attempt_id}/{n}/{k}?exp={exp}&sig={att.sign_media(attempt_id, img_no(n, k), exp)}"}
                           for k, m in enumerate(it["images"])]
        out.append(v)
    return out


def img_exp(attempt: dict) -> int:
    """題內圖片鏈接到期時間：作答中＝截止＋寬限；已交卷＝現在起 1 小時（看講評用）。"""
    t = attempt["deadline_at"] + timedelta(seconds=att.GRACE_SEC) if attempt["status"] == "active" \
        else att.now() + timedelta(seconds=IMG_TTL_SEC)
    return int(t.timestamp())


def image_file(conn: Connection, attempt_id: int, n: int, k: int, exp: int, sig: str) -> Path:
    """校驗簽名並返回題內圖片的本地路徑（只限 app/media/cited 內的文件）。"""
    from .cited import image_path

    if not (0 <= n < 10 and 0 <= k < 4) or not hmac.compare_digest(att.sign_media(attempt_id, img_no(n, k), exp), sig or ""):
        raise att.TestError(403, "链接无效")
    if exp < att.now().timestamp():
        raise att.TestError(410, "链接已过期")
    c = conn.execute(select(Question.content).join(TestAttempt, TestAttempt.question_id == Question.id)
                     .where(TestAttempt.id == attempt_id, Question.qtype == QTYPE)).scalar_one_or_none() or {}
    its = c.get("items") or []
    imgs = (its[n].get("images") or []) if n < len(its) else []
    p = image_path(imgs[k].get("file", "")) if k < len(imgs) else None
    if p is None:
        raise att.TestError(404, "题图不存在")
    return p


def _norm(a, n_opt: int) -> list[int]:
    """校驗一小題作答：序號列表、不越界；返回去重排序結果。"""
    if a is None:
        return []
    if not isinstance(a, list) or len(a) > 6 or any(not isinstance(x, int) or isinstance(x, bool) or not 0 <= x < n_opt
                                                    for x in a):
        raise att.TestError(400, "作答格式不对")
    return sorted(set(a))


def grade(attempt_id: int, content: dict, answers: list) -> dict:
    """判分（純函數）：answers 為每小題所選的「顯示序號」列表；返回逐題對錯（答案也用顯示序號）、得分與是否通過。"""
    its = content.get("items") or []
    if not isinstance(answers, list) or len(answers) != len(its):
        raise att.TestError(400, f"需提交 {len(its)} 小题的作答")
    out, right = [], 0
    for n, (it, a) in enumerate(zip(its, answers)):
        order = option_order(attempt_id, n, it)
        mine = _norm(a, len(order))
        truth = sorted(order.index(k) for k in it.get("answer") or [])
        ok = mine == truth
        right += ok
        out.append({"correct": ok, "mine": mine, "answer": truth, "explain": it.get("explain", "")})
    score = round(right / len(its), 4) if its else 0.0
    passed = bool(its) and right >= PASS_LINE * len(its) - 1e-9
    return {"passed": passed, "total": len(its), "right": right, "score": score, "pass_line": PASS_LINE, "choice_items": out,
            "reason": f"答对 {right} / {len(its)} 题，" + ("达到" if passed else "未达到") + f"通过线 {int(PASS_LINE * 100)}%"}


def limit_sec(item: dict) -> int:
    """一小題的限時（秒，純函數）：按閱讀量給 20–40 秒；多選加 5 秒，有圖加 10 秒。"""
    n = len(item.get("q", "")) + sum(len(str(o)) for o in item.get("options") or [])
    return max(LIMIT_MIN, min(LIMIT_MAX, 10 + round(n / 5) + (5 if item.get("type") == "multi" else 0) + (10 if item.get("images") else 0)))


def _content(conn: Connection, question_id: int) -> dict:
    return conn.execute(select(Question.content).where(Question.id == question_id)).scalar_one() or {}


def _locked(conn: Connection, attempt_id: int, user_id: int) -> dict:
    """鎖住作答記錄後重讀，避免同一題重複提交。"""
    att._check_open(conn, att.get(conn, attempt_id, user_id))
    a = dict(conn.execute(select(TestAttempt.__table__).where(TestAttempt.id == attempt_id).with_for_update()).mappings().one())
    att._check_open(conn, a)
    if a["qtype"] != QTYPE:
        raise att.TestError(400, "本题不是选择题")
    return a


def _save(conn: Connection, attempt_id: int, st: dict, **vals) -> None:
    conn.execute(update(TestAttempt).where(TestAttempt.id == attempt_id, TestAttempt.status == "active").values(answers=st, **vals))


def begin(conn: Connection, attempt_id: int, user_id: int, agree: bool) -> dict:
    """確認「不用 AI、不找人代答」後開始：從此刻起逐題計時。已開始的再調用不重置。"""
    a = _locked(conn, attempt_id, user_id)
    if agree is not True:
        raise att.TestError(400, "请先确认作答规则")
    if not (a["answers"] or {}).get("shown_at"):
        its = _content(conn, a["question_id"]).get("items") or []
        t = att.now()
        total = sum(limit_sec(x) for x in its) + LEAVE_SEC
        _save(conn, attempt_id, {"choice": [], "agree_at": t.isoformat(), "shown_at": t.isoformat()},  # n_items 只給有題圖記錄的逐項題用，保持 0
              started_at=t, time_limit_sec=total, deadline_at=t + timedelta(seconds=total))
    return att.get(conn, attempt_id, user_id)


def _left(st: dict, item: dict) -> float:
    """當前小題剩餘秒數（不含寬限，可為負）。"""
    return limit_sec(item) - (att.now() - datetime.fromisoformat(st["shown_at"])).total_seconds()


def _push(conn: Connection, a: dict, content: dict, mine: list[int], late: bool) -> dict:
    """鎖定當前小題並進入下一題；最後一題答完即交卷判分。"""
    st = dict(a["answers"])
    st["choice"] = [*st["choice"], mine]
    if late:
        st["late"] = [*st.get("late", []), len(st["choice"])]
    if len(st["choice"]) >= len(content["items"]):
        return _finish(conn, a, content, st)
    st["shown_at"] = att.now().isoformat()
    _save(conn, a["id"], st)
    return att.get(conn, a["id"], a["user_id"])


def tick(conn: Connection, attempt: dict) -> dict:
    """讀題時調用：當前小題已超時（含寬限）→ 記未答、進入下一題（下一題從現在起計時）。"""
    if not (attempt["answers"] or {}).get("shown_at"):
        return attempt
    a = dict(conn.execute(select(TestAttempt.__table__).where(TestAttempt.id == attempt["id"]).with_for_update()).mappings().one())
    if a["status"] != "active":
        return a
    content = _content(conn, a["question_id"])
    if _left(a["answers"], content["items"][len(a["answers"]["choice"])]) >= -ITEM_GRACE_SEC:
        return a
    return _push(conn, a, content, [], True)


def answer(conn: Connection, attempt_id: int, user_id: int, n: int, picked: list) -> dict:
    """提交第 n 小題（從 0 起）：只能答當前題，答完不能返回；超時的按未答計。"""
    a = _locked(conn, attempt_id, user_id)
    st = a["answers"] or {}
    if not st.get("shown_at"):
        raise att.TestError(409, "请先确认作答规则再开始")
    if n != len(st["choice"]):
        raise att.TestError(409, "这一题已经提交，不能返回修改")
    content = _content(conn, a["question_id"])
    it = content["items"][n]
    mine = _norm(picked, len(it.get("options") or []))
    late = _left(st, it) < -ITEM_GRACE_SEC
    return _push(conn, a, content, [] if late else mine, late)


def run_view(attempt: dict, content: dict) -> dict:
    """作答中視圖：未確認規則時只給題數和每題限時範圍；開始後只給當前一題和它的剩餘時間。"""
    its, st = content.get("items") or [], attempt["answers"] or {}
    secs = [limit_sec(x) for x in its]
    out = {"begun": bool(st.get("shown_at")), "total": len(its), "limit_min": min(secs, default=0), "limit_max": max(secs, default=0),
           "pass_need": math.ceil(PASS_LINE * len(its) - 1e-9), "item": None}
    if out["begun"]:
        n = len(st["choice"])
        out.update(n=n, limit_sec=secs[n], left_ms=max(0, round(_left(st, its[n]) * 1000)),
                   item=view_items(attempt["id"], content, img_exp(attempt))[n])
    return out


def submit(conn: Connection, attempt_id: int, user_id: int) -> dict:
    """放棄作答提前交卷：已答的照常判分，沒答的算錯。"""
    a = _locked(conn, attempt_id, user_id)
    return _finish(conn, a, _content(conn, a["question_id"]), dict(a["answers"] or {}))


def _finish(conn: Connection, a: dict, content: dict, st: dict) -> dict:
    """判分落庫（只能一次）：通過則重算階梯；進階技能答錯基礎內容時檢查是否觸發複核。"""
    attempt_id, user_id = a["id"], a["user_id"]
    done = list(st.get("choice") or [])
    res = grade(attempt_id, content, done + [[] for _ in range(len(content.get("items") or []) - len(done))])
    for k in st.get("late") or []:
        res["choice_items"][k - 1]["late"] = True
    r = conn.execute(update(TestAttempt).where(TestAttempt.id == attempt_id, TestAttempt.status == "active").values(
        status="submitted", finished_at=att.now(), answers={**st, "choice": [x["mine"] for x in res["choice_items"]]},
        result=res, passed=res["passed"]))
    if not r.rowcount:
        raise att.TestError(409, "本题已交卷")
    if res["passed"]:
        chg = progress.recompute(conn, user_id, a["skill_code"])
        res = {**res, "stage_change": {k: chg[k] for k in ("before", "before_name", "after", "after_name", "upgraded")}}
        conn.execute(update(TestAttempt).where(TestAttempt.id == attempt_id).values(result=res))
    from . import rechecks  # M17-12：進階考試在兩道不同題上答錯同一項基礎能力 → 請用戶複核

    rechecks.on_advanced(conn, user_id, a["skill_code"])
    return att.get(conn, attempt_id, user_id)
