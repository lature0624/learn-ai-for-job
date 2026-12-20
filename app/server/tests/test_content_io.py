"""開源版示例職缺（2026-12-20）：空庫時七條路線四個級別都有薪資，並標明是示例；有職缺時不動。"""
from sqlalchemy import text

from pathpilot import content_io
from pathpilot import opportunity as opp
from pathpilot.db import get_engine


def test_sample_jobs():
    with get_engine().connect() as c:
        for t in ("src_ai_llm", "src_job_level", "src_jobs"):
            c.execute(text(f"delete from {t}"))
        n = content_io.sample_jobs(c)
        assert n == 2 * 7 * 4 * 6 and content_io.sample_jobs(c) == 0
        assert opp.meta(opp.load(c))["sample"] is True
        for market in ("中國內地", "香港"):
            for route in opp.ROUTES:
                steps = opp.ladder(opp.load(c), route, market)["levels"]
                pays = [s["salary"]["median"] for s in steps]
                assert len(pays) == 4 and all(pays) and pays == sorted(pays), (market, route, steps)
        c.execute(text("update src_jobs set source = 'x' where key = (select min(key) from src_jobs)"))
        assert opp.meta(opp.load(c))["sample"] is False
        c.rollback()
