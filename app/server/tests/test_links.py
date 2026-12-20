# 用途：M5-1 學習視頻鏈接測試（2026-12-01）：PRD F-LNK-1/4/5。
#       純函數：鏈接規範化與平台白名單、引流文字攔截、威爾遜下限（含加權票）、通過率係數、分區（新推薦 7 天、
#       12 個月無票／失效下沉）、排序；數據庫：collect 統計（加權票、看過後交卷的通過人數只算看過之後的交卷）。
#       用真實 PostgreSQL；號碼 +86 199 0000 51xx、鏈接 BV1m51test*，結束時清理。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select

from pathpilot import links
from pathpilot.db import get_engine
from pathpilot.models import LearnLink, LinkView, LinkVote, Question, QuestionTemplate, TestAttempt, User

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
PHONES = [f"+861990000510{i}" for i in range(5)]
TPL = "TEST-m51-tpl"


# ---------- 鏈接規範化 ----------
def test_normalize_bilibili_strips_tracking():
    clean, norm, plat = links.normalize_url(
        "【教程】Midjourney 入门 https://www.bilibili.com/video/BV1xx411c7mD/?spm_id_from=333.1007&vd_source=abc&p=2 分享")
    assert plat == "bilibili"
    assert clean == "https://www.bilibili.com/video/BV1xx411c7mD?p=2"
    assert norm == "https://bilibili.com/video/bv1xx411c7md?p=2"
    # 手機版與桌面版查重相同
    assert links.normalize_url("https://m.bilibili.com/video/BV1xx411c7mD?p=2")[1] == norm


def test_normalize_youtube_keeps_video_id_case():
    _, norm, plat = links.normalize_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=xyz&utm_source=a")
    assert plat == "youtube" and norm == "https://youtube.com/watch?v=dQw4w9WgXcQ"
    assert links.normalize_url("https://youtu.be/dQw4w9WgXcQ?si=1")[2] == "youtube"


@pytest.mark.parametrize("url,plat", [
    ("https://v.douyin.com/iRNBho6/", "douyin"),
    ("https://www.xiaohongshu.com/explore/65a1b2c3", "xiaohongshu"),
    ("http://xhslink.com/a/AbCd", "xiaohongshu"),
    ("https://b23.tv/AbC123", "bilibili"),
    ("https://www.ixigua.com/7212345678", "ixigua"),
    ("https://channels.weixin.qq.com/web/pages/feed?eid=x", "weixin_channels"),
])
def test_platform_whitelist(url, plat):
    assert links.normalize_url(url)[2] == plat


@pytest.mark.parametrize("url,code", [
    ("", "bad_url"),
    ("bilibili.com/video/BV1", "bad_url"),
    ("ftp://bilibili.com/x", "bad_url"),
    ("https://evil-bilibili.com/video/x", "not_video_platform"),
    ("https://bilibili.com.evil.cn/video/x", "not_video_platform"),
    ("https://t.cn/abc", "not_video_platform"),
    ("https://mp.weixin.qq.com/s/abc", "not_video_platform"),  # 公眾號文章不是視頻
    ("https://user:pw@www.bilibili.com/video/x", "bad_url"),
    ("https://www.bilibili.com:8443/video/x", "bad_url"),
])
def test_reject_bad_urls(url, code):
    with pytest.raises(links.LinkError) as e:
        links.normalize_url(url)
    assert e.value.code == code


# ---------- 引流攔截 ----------
def test_ad_flags():
    assert links.ad_flags("Midjourney 光影控制 10 分钟讲透", "讲得清楚，有对比图") == []
    assert "加微信／QQ" in links.ad_flags("教程 +V 领资料")
    assert "聯繫方式" in links.ad_flags("", "微信号：abc_12345")
    assert "手機號" in links.ad_flags("咨询 13812345678")
    assert "引流話術" in links.ad_flags("私信领取全套课程")
    assert "夾帶鏈接" in links.ad_flags("", "更多看 www.example.com")
    assert links.ad_flags("2024 年 12345 次播放") == []  # 普通數字不誤判


# ---------- 威爾遜下限與係數 ----------
def test_wilson_lower_basic():
    assert links.wilson_lower(0, 0) == 0
    # 經典例：10 票全讚 vs 100 票 90 讚 → 後者更可信
    assert links.wilson_lower(100 * 0.9, 100) > links.wilson_lower(10, 10)
    assert abs(links.wilson_lower(90, 100) - 0.8256) < 1e-3
    # 單調：讚多分高
    assert links.wilson_lower(8, 10) > links.wilson_lower(7, 10)
    assert 0 <= links.wilson_lower(0, 5) < 0.01


def test_weighted_votes_count_double():
    # 1 個已驗證用戶點讚（權重 2）＝兩個普通讚
    assert links.wilson_lower(2, 3) > links.wilson_lower(1, 2)


def test_pass_factor_bounds_and_smoothing():
    assert links.pass_factor(0, 0, 0.5) == 1.0  # 無數據不加不減
    assert links.pass_factor(0, 0, None) == 1.0
    assert links.pass_factor(100, 100, 0.5) == links.FACTOR_MAX  # 封頂
    assert links.pass_factor(0, 100, 0.5) == links.FACTOR_MIN  # 保底
    # 少量樣本被平滑：1 人通過不會直接封頂
    assert 1.0 < links.pass_factor(1, 1, 0.5) < links.FACTOR_MAX
    # 與整體持平 → 1
    assert abs(links.pass_factor(5, 10, 0.5) - 1.0) < 1e-9


# ---------- 分區與排序 ----------
def _it(i, days_ago, up=0, down=0, vp=0, vt=0, last_vote_days=None, dead=False):
    return {"id": i, "created_at": NOW - timedelta(days=days_ago), "dead": dead, "up_w": up, "down_w": down,
            "viewers_passed": vp, "viewers_tested": vt,
            "last_vote_at": None if last_vote_days is None else NOW - timedelta(days=last_vote_days)}


def test_section_rules():
    assert links.section_of(NOW - timedelta(days=6, hours=23), None, False, NOW) == "new"
    assert links.section_of(NOW - timedelta(days=8), None, False, NOW) == "main"
    assert links.section_of(NOW - timedelta(days=2), None, True, NOW) == "sunk"  # 失效即使是新的也下沉
    # 上架滿 12 個月且 12 個月無票 → 下沉；近期有票 → 不下沉
    assert links.section_of(NOW - timedelta(days=400), NOW - timedelta(days=380), False, NOW) == "sunk"
    assert links.section_of(NOW - timedelta(days=400), None, False, NOW) == "sunk"
    assert links.section_of(NOW - timedelta(days=400), NOW - timedelta(days=30), False, NOW) == "main"
    # 上架不足 12 個月、從未有票 → 不下沉
    assert links.section_of(NOW - timedelta(days=300), None, False, NOW) == "main"


def test_rank_order():
    items = [
        _it(1, 30, up=9, down=1),            # 高口碑
        _it(2, 30, up=1, down=0),            # 樣本少
        _it(3, 30, up=9, down=1, vp=0, vt=20),  # 同口碑但看過的人都沒通過 → 低於 1
        _it(4, 3, up=0),                     # 新推薦
        _it(5, 1),                           # 更新的新推薦
        _it(6, 30, up=20, down=0, dead=True),  # 失效 → 下沉
        _it(7, 30, up=9, down=1, vp=20, vt=20),  # 看過的人都通過 → 高於 1
    ]
    r = links.rank(items, prior=0.5, now=NOW)
    assert [x["id"] for x in r["new"]] == [5, 4]
    assert [x["id"] for x in r["main"]] == [7, 1, 3, 2]
    assert [x["id"] for x in r["sunk"]] == [6]
    top = r["main"][0]
    assert top["section"] == "main" and top["score"] == pytest.approx(top["wilson"] * top["factor"], abs=1e-5)


def test_rank_tie_breaks_by_votes_then_age():
    items = [_it(1, 20), _it(2, 40), _it(3, 30)]  # 全 0 票 → 上架早者先
    assert [x["id"] for x in links.rank(items, 0.5, NOW)["main"]] == [2, 3, 1]


# ---------- 數據庫統計 ----------
def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(LearnLink).where(LearnLink.url.like("%BV1m51test%")))
        ids = select(Question.id).where(Question.template_code == TPL)
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code == TPL))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code == TPL))
        c.execute(delete(User).where(User.phone.in_(PHONES)))


@pytest.fixture()
def db():
    _cleanup()
    with get_engine().begin() as c:
        uids = [c.execute(User.__table__.insert().values(phone=p).returning(User.id)).scalar_one() for p in PHONES]
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code="A1-3", kind="micro", qtype="find_errors", title="鏈接測試", time_limit_sec=300,
            variables={}, gen_instructions="t", needs_media=True, active=True))
        qid = c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code="A1-3", kind="micro", qtype="find_errors", variables={}, combo_key="c0",
            content={"stem": "x"}, status="pending", media_status="pending", gen_model="fake").returning(Question.id)).scalar_one()
    yield {"uids": uids, "qid": qid}
    _cleanup()


def _link(c, n, status="active"):
    url = f"https://www.bilibili.com/video/BV1m51test{n}"
    return c.execute(LearnLink.__table__.insert().values(
        skill_code="A1-3", user_id=None, url=url, url_norm=url.lower(), platform="bilibili", title=f"测试{n}",
        lang="zh", duration_sec=600, is_free=True, reason="测试", status=status).returning(LearnLink.id)).scalar_one()


def _attempt(c, db, uid, passed, finished):
    c.execute(TestAttempt.__table__.insert().values(
        user_id=uid, question_id=db["qid"], skill_code="A1-3", kind="micro", qtype="find_errors", status="submitted",
        time_limit_sec=300, started_at=finished - timedelta(minutes=5), deadline_at=finished,
        finished_at=finished, n_items=1, current_item=1, answers={}, passed=passed))


def test_collect_stats(db):
    u = db["uids"]
    t0 = datetime.now(timezone.utc) - timedelta(days=3)
    with get_engine().begin() as c:
        a, b = _link(c, 1), _link(c, 2)
        _link(c, 3, status="hidden")
        # 投票：u0 讚（權重 2）、u1 讚、u2 踩
        for uid, v, w in ((u[0], 1, 2), (u[1], 1, 1), (u[2], -1, 1)):
            c.execute(LinkVote.__table__.insert().values(link_id=a, user_id=uid, value=v, weight=w))
        # 看過：u0、u1、u2、u3 看過 a；u0 在看之前就交過卷（不算），看之後又未通過；u1 看後通過；u2 看後未通過後又通過；u3 看後沒交卷
        for uid in u[:4]:
            c.execute(LinkView.__table__.insert().values(link_id=a, user_id=uid, first_at=t0))
        _attempt(c, db, u[0], True, t0 - timedelta(days=1))
        _attempt(c, db, u[0], False, t0 + timedelta(hours=1))
        _attempt(c, db, u[1], True, t0 + timedelta(hours=1))
        _attempt(c, db, u[2], False, t0 + timedelta(hours=1))
        _attempt(c, db, u[2], True, t0 + timedelta(hours=2))
    with get_engine().begin() as c:
        rows = {r["id"]: r for r in links.collect(c, "A1-3") if "BV1m51test" in r["url"]}
        assert set(rows) == {a, b}  # hidden 不出現
        ra = rows[a]
        assert (ra["up_w"], ra["down_w"], ra["up_n"], ra["down_n"]) == (3, 1, 2, 1)
        assert ra["views"] == 4 and ra["viewers_tested"] == 3 and ra["viewers_passed"] == 2
        assert ra["last_vote_at"] is not None and ra["platform_name"] == "B站"
        assert rows[b]["up_w"] == 0 and rows[b]["viewers_tested"] == 0
        r = links.ranked_for_skill(c, "A1-3")
        new_ids = [x["id"] for x in r["new"]]
        assert a in new_ids and b in new_ids  # 剛上架 → 新推薦
        assert links.skill_pass_rate(c, "A1-3") is not None
