# 用途：M17-7 早期信號測試（2026-12-29）：取版本和日期、教程看正文路徑、失敗保留上次結果、只列近 30 天、來源代碼有效。
from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import select, text

from pathpilot import signals as s
from pathpilot.db import get_engine
from pathpilot.models import Skill


@pytest.fixture(autouse=True)
def keep():
    with get_engine().begin() as c:
        old = c.execute(text("SELECT key, value FROM app_meta WHERE key LIKE 'signal:%'")).all()
        c.execute(text("DELETE FROM app_meta WHERE key LIKE 'signal:%'"))
    yield
    with get_engine().begin() as c:
        c.execute(text("DELETE FROM app_meta WHERE key LIKE 'signal:%'"))
        for k, v in old:
            c.execute(text("INSERT INTO app_meta (key, value) VALUES (:k, :v)"), {"k": k, "v": v})


def _client(day, down=()):
    def h(req):
        if any(d in req.url.path for d in down):
            return httpx.Response(500)
        if req.url.path.endswith("/commits"):
            assert req.url.params["path"]
            return httpx.Response(200, text=json.dumps([{"commit": {"committer": {"date": f"{day}T00:00:00Z"}}}]))
        return httpx.Response(200, text=json.dumps({"tag_name": "rust-v0.180.0", "published_at": f"{day}T00:00:00Z"}))
    return httpx.Client(transport=httpx.MockTransport(h))


def test_update_and_recent():
    n = len(s.items())
    assert s.update(get_engine(), _client("2026-12-20")) == (n, [])
    assert s.update(get_engine(), _client("2026-12-24", down=("openai/codex",))) == (n - 1, ["Codex"])
    with get_engine().connect() as c:
        got = {x["name"]: x for x in s.recent(c, datetime(2026, 12, 29, tzinfo=timezone.utc))}
        assert len(got) == n and got["Codex"]["on"] == "2026-12-20" and got["Codex"]["version"] == "0.180.0" and got["Claude Code"]["on"] == "2026-12-24" and got["Codex"]["url"] == "https://github.com/openai/codex/releases"
        assert s.recent(c, datetime(2027, 3, 1, tzinfo=timezone.utc)) == []
        codes = set(c.execute(select(Skill.code)).scalars())
    assert {k for it in s.items() for k in it["codes"]} <= codes


def test_ver():
    assert [s.ver(x) for x in ("n8n@3.7.6", "rust-v0.180.0", "v2.1.358", "2026-07-28", "1.0.0-rc.1", "latest")] == ["3.7.6", "0.180.0", "2.1.358", "2026-07-28", "1.0.0-rc.1", ""]
