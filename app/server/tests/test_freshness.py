# 用途：M17-5 保鮮報告測試（2026-12-29）：核實比例、滿 7 天才算缺、缺項內容。
from __future__ import annotations

from datetime import date, timedelta

from pathpilot import freshness, radar
from pathpilot.db import get_engine


def test_gaps(monkeypatch):
    d = date(2099, 1, 5)
    it = lambda name, state, days, codes: {"kind": "term", "route": radar.ALL, "name": name, "state": state, "state_since": d - timedelta(days=days), "codes": codes}  # noqa: E731
    items = [it("老的沒課", "ready", 7, []), it("新的沒課", "ready", 6, []), it("觀察", "watch", 90, []), it("沒這技能", "formal", 30, ["Z9-9"]),
             it("分路線", "ready", 30, []) | {"route": "A"}]
    monkeypatch.setattr(radar, "latest", lambda c: ({"as_of": d}, items))
    with get_engine().connect() as c:
        assert freshness.gaps(c) == [("老的沒課", "對應技能"), ("沒這技能", "學習鏈接、動手練習、客戶任務")]
        ok, n = freshness.links(c)
        assert 0 <= ok <= n and "保鮮" in freshness.report(c)
        monkeypatch.setattr(radar, "latest", lambda c: None)
        assert freshness.gaps(c) == []
