# 用途：路線 C 程序判分題正式上架（2026-12-12，M15-4 口徑④）。
#       原理圖找錯（答案由程序生成）、固件題、PCB／CAD 規格題、實物現場題按技能建題並直接上架（用戶定：前期免審直接發佈）。
#       固件、規格、現場題的參數按作答 id 派生，同一題每次作答內容不同。冪等：可重複執行，不重複建題、不改已下架的題。
# 用法：cd app/server && .venv/bin/python -m pathpilot.route_c_seed
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import fw_attempts, hw_attempts, live_task, qbank, sch_findfault
from .models import Question

ACTOR = "auto-prelaunch"
NOTE = "前期免审"
SCH_SEEDS = (2026121201, 2026121202, 2026121203)


def seed(conn: Connection, media_root=None) -> dict[str, list[int]]:
    """建題並把待審核的改為已上架；返回 {技能代碼: 題目 id}。"""
    out = {
        "C0-1": [sch_findfault.seed_question(conn, "C0-1", s % (1 << 30), ACTOR, "C01SCH", media_root) for s in SCH_SEEDS],
        "C0-2": hw_attempts.seed_questions(conn, "C0-2", ACTOR, "C02HW", ["pcb_led_power"]),
        "C0-3": fw_attempts.seed_questions(conn, "C0-3", ACTOR, "C03FW"),
        "C0-4": hw_attempts.seed_questions(conn, "C0-4", ACTOR, "C04HW", ["cad_mount_plate"]),
        "C0-5": live_task.seed_questions(conn, "C0-5", ACTOR, None, "C05LIVE"),
        "C1-1": fw_attempts.seed_questions(conn, "C1-1", ACTOR, "C11FW"),
        "C1-4": fw_attempts.seed_questions(conn, "C1-4", ACTOR, "C14FW"),
    }
    for qids in out.values():
        for qid in qids:
            if conn.execute(select(Question.status).where(Question.id == qid)).scalar_one() == "pending":
                qbank.review(conn, qid, "approve", ACTOR, NOTE)
    return out


if __name__ == "__main__":
    from .db import get_engine

    with get_engine().begin() as c:
        print(seed(c))
