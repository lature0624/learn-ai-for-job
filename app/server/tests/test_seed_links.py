# 用途：M13-4 平台初始學習鏈接導入測試（2026-12-12）：校驗、查重、每技能上限、平台帳號（user_id 空）、
#       列表下發 official 標記、可被點踩不記積分、切題檢查可跑。用真實 PostgreSQL；鏈接 BV1m134seed*，結束時清理。
from __future__ import annotations

import pytest
from sqlalchemy import delete, select

from pathpilot import linkcheck, links, seed_links
from pathpilot.db import get_engine
from pathpilot.models import LearnLink

SK = "B0-3"
BV = "https://www.bilibili.com/video/BV1m134seed"


def _item(n: int, **o) -> dict:
    base = {"skill": SK, "url": f"{BV}{n:02d}?spm_id_from=x", "title": f"分镜脚本入门教程第{n}集",
            "lang": "zh", "duration_sec": 600, "reason": "讲清镜头景别、运镜和分镜表写法，适合零基础", "channel": "测试"}
    return base | o


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(LearnLink).where(LearnLink.url.like("%BV1m134seed%")))


@pytest.fixture()
def clean(monkeypatch):
    _cleanup()
    with get_engine().connect() as c:  # 正式種子已導入：上限臨時設為「已有數＋3」，保證測試有餘量
        pre = c.execute(select(LearnLink.id).where(LearnLink.skill_code == SK, LearnLink.source == "platform")).all()
    monkeypatch.setattr(seed_links, "MAX_PER_SKILL", len(pre) + 3)
    yield len(pre)
    _cleanup()


def test_validate_rejects_bad_fields():
    assert seed_links.validate(_item(1))[1] == ""
    assert seed_links.validate(_item(1, title="短"))[1] == "bad_title"
    assert seed_links.validate(_item(1, reason="太短"))[1] == "bad_reason"
    assert seed_links.validate(_item(1, lang="fr"))[1] == "bad_lang"
    assert seed_links.validate(_item(1, duration_sec=10))[1] == "bad_duration"
    assert seed_links.validate(_item(1, url="https://example.com/x"))[1] != ""
    assert seed_links.validate(_item(1, reason="加微信 abc12345 领取全套素材资料"))[1] == "ad_text"
    v, _ = seed_links.validate(_item(1))
    assert "spm_id_from" not in v["url"] and v["platform"] == "bilibili"


def test_import_platform_account_dedupe_and_cap(clean):
    room = seed_links.MAX_PER_SKILL - clean
    items = [_item(i) for i in range(1, room + 2)] + [_item(1), _item(9, skill="ZZ-9")]
    with get_engine().begin() as c:
        r = seed_links.import_items(c, items)
    assert len(r["inserted"]) == room
    reasons = sorted(x["reason"] for x in r["skipped"])
    assert reasons == sorted(["skill_full", "duplicate", "unknown_skill"])
    with get_engine().connect() as c:
        rows = c.execute(select(LearnLink.user_id, LearnLink.source, LearnLink.status)
                         .where(LearnLink.id.in_(r["inserted"]))).all()
    assert rows and all(x.user_id is None and x.source == "platform" and x.status == "active" for x in rows)
    # 再導一次：全部查重或滿額跳過
    with get_engine().begin() as c:
        r2 = seed_links.import_items(c, items[:2])
    assert r2["inserted"] == [] and all(x["reason"] == "duplicate" for x in r2["skipped"])


def test_dry_run_writes_nothing(clean):
    with get_engine().begin() as c:
        r = seed_links.import_items(c, [_item(1)], dry_run=True)
    assert r["inserted"] == [] and (r["per_skill"].get(SK) == 1 or r["skipped"])
    with get_engine().connect() as c:
        assert not c.execute(select(LearnLink.id).where(LearnLink.url.like("%BV1m134seed%"))).first()


def test_list_marks_official_and_topic_check(clean):
    with get_engine().begin() as c:
        r = seed_links.import_items(c, [_item(1), _item(2)])
    a, b = r["inserted"]
    with get_engine().connect() as c:
        lst = links.list_for_skill(c, SK, None)
    got = {x["id"]: x for sec in lst["sections"].values() for x in sec}
    assert got[a]["official"] is True and got[a]["mine"] is False and "user_id" not in got[a]
    # 切題檢查：b 判不切題 → 自動隱藏，與用戶鏈接同規則
    judge = lambda text, skill, meta: {"on_topic": "第2集" not in text, "reason": "t", "model": "fake"}  # noqa: E731
    st = linkcheck.run_topic(get_engine(), judge=judge, fetcher=lambda u: {"status": 0}, only=[a, b])
    assert st == {"on_topic": 1, "off_topic": 1}
    with get_engine().connect() as c:
        s = dict(c.execute(select(LearnLink.id, LearnLink.status).where(LearnLink.id.in_([a, b]))).all())
    assert s == {a: "active", b: "hidden"}


@pytest.mark.parametrize("name,routes,count", [("learn_links_20261212.json", "AB", 18), ("learn_links_c_20261213.json", "C", 10),
                                               ("learn_links_d_20261214.json", "D", 9), ("learn_links_e_20261214.json", "E", 10),
                                               ("learn_links_f_20261219.json", "F", 10), ("learn_links_g_20261220.json", "G", 9)])
def test_seed_file_valid(name, routes, count):
    """正式種子文件：全部通過校驗、每技能 3–5 條、每技能至少 1 條英文、無重複鏈接、只含本路線技能。"""
    import json
    from collections import Counter
    from pathlib import Path
    items = json.loads((Path(seed_links.__file__).parent / "seed_data" / name).read_text(encoding="utf-8"))["items"]
    norms = []
    for it in items:
        v, err = seed_links.validate(it)
        assert err == "", (it["url"], err)
        norms.append((it["skill"], v["url_norm"]))
    assert len(norms) == len(set(norms))
    n = Counter(it["skill"] for it in items)
    assert len(n) == count and {c[0] for c in n} == set(routes)
    assert all(3 <= k <= seed_links.MAX_PER_SKILL for k in n.values())
    assert {it["skill"] for it in items if it["lang"] == "en"} == set(n)
