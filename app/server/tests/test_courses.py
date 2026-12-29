# 用途：M17-5b 外部課程測試（2026-12-29）：鏈接合規、技能頁返回、每月看新課（首次記錄、只報新課、失敗保留、本月跳過）、改編題合規。
from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import select, text

from pathpilot import cited, courses as co, skills
from pathpilot.db import get_engine
from pathpilot.models import Skill

CLEAR = "DELETE FROM app_meta WHERE key LIKE 'course\\_%'"


@pytest.fixture()
def keep():
    with get_engine().begin() as c:
        old = c.execute(text("SELECT key, value FROM app_meta WHERE key LIKE 'course\\_%'")).all()
        c.execute(text(CLEAR))
    yield
    with get_engine().begin() as c:
        c.execute(text(CLEAR))
        for k, v in old:
            c.execute(text("INSERT INTO app_meta (key, value) VALUES (:k, :v)"), {"k": k, "v": v})


def test_items_valid_and_in_detail():
    its = co.items()
    assert len({x["url"] for x in its}) == len(its) and all(x["url"].startswith("https://") for x in its)
    with get_engine().connect() as c:
        have = set(c.execute(select(Skill.code)).scalars())
        assert {k for x in its for k in x["codes"]} <= have
        assert all(len(co.for_skill(k)) <= 3 for k in have)
        assert [x["by"] for x in skills.detail(c, "D1-7")["courses"]] == ["Datawhale", "Datawhale"]
        assert skills.detail(c, "A0-1")["courses"] == []


def _client(hf, dead="", down=""):
    def h(req):
        u = str(req.url)
        if (dead and dead in u) or (down and down in u):
            return httpx.Response(404 if dead and dead in u else 500)
        if u.endswith("huggingface.co/learn"):
            return httpx.Response(200, text="".join(f'<a href="/learn/{x}">' for x in hf))
        return httpx.Response(200, text='<a href="/courses/abc"> /public/videos/abc')
    return httpx.Client(transport=httpx.MockTransport(h))


def test_look(keep):
    e, t1, t2 = get_engine(), datetime(2027, 1, 4, tzinfo=timezone.utc), datetime(2027, 2, 1, tzinfo=timezone.utc)
    assert "Hugging Face Learn：首次記錄 2 門" in co.look(e, _client(["a-course", "b-course"]), now=t1)
    assert co.look(e, _client(["c-course"]), now=t1) == ""  # 本月看過
    r = co.look(e, _client(["a-course", "c-course"], dead="happy-llm", down="academy.claude.com"), now=t2)
    assert "Hugging Face Learn：新課 1：c-course" in r and "DeepLearning.AI：新課 0" in r
    assert "Claude 官方課程：讀不到" in r and "從零" not in r and "从零理解和训练大模型" in r
    with e.connect() as c:
        assert len(co._get(c, "course_seen:hf:0").split()) == 3 and co._get(c, "course_seen:claude:0")


def test_seen_fits_one_row():
    assert co.ROW * 7 <= 1024


def test_look_many(keep):
    many = [f"c-{i}" for i in range(300)]
    co.look(get_engine(), _client(many), force=True)
    assert "Hugging Face Learn：新課 0" in co.look(get_engine(), _client(many), force=True)


def test_batch9():
    items = json.loads((cited.DATA_DIR / "batch9_20261229.json").read_text(encoding="utf-8"))["items"]
    assert len(items) == 6
    for it in items:
        assert it["template_code"].endswith("-practice-choice-v1") and cited.validate_attribution(it["attribution"]) == []
        assert len(it["content"]["items"]) == 5
