# 用途：路線 C 程序判分題上架測試（2026-12-12 M15-4）：冪等、直接上架、各技能題型正確；在事務內執行後回滾，不留數據。
from __future__ import annotations

from sqlalchemy import select

from pathpilot import route_c_seed
from pathpilot.db import get_engine
from pathpilot.models import Question


def test_seed_idempotent_and_approved(tmp_path):
    with get_engine().connect() as c:
        a = route_c_seed.seed(c, tmp_path)
        assert route_c_seed.seed(c, tmp_path) == a
        rows = {r.id: r for r in c.execute(select(Question.id, Question.skill_code, Question.qtype, Question.status)
                                           .where(Question.id.in_([i for v in a.values() for i in v])))}
        want = {"C0-1": "find_errors", "C0-2": "hwfile", "C0-3": "firmware", "C0-4": "hwfile", "C0-5": "live_task",
                "C1-1": "firmware", "C1-4": "firmware"}
        assert set(a) == set(want) and len(a["C0-1"]) == 3 and len(a["C0-3"]) == 2
        for code, ids in a.items():
            for i in ids:
                assert rows[i].skill_code == code and rows[i].qtype == want[code]
                assert rows[i].status in ("approved", "rejected")  # 後台下架過的不重新上架
        c.rollback()
