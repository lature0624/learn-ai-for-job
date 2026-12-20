# 用途：M7-1 技能卡本人視角與可見範圍測試（2026-12-02，PRD F-CARD／F-STA）：純函數（下一步、12 個月重驗提示）、
#       本人卡片（路線範圍、各來源分開計數含失敗／待評、評審要點取最近一次作品評審、作品清單含文件數、匯總分別計數、
#       默認可見範圍）、可見範圍設置（部分更新、校驗、技能不存在 404）、接口鑑權與簡體輸出。
#       用真實 PostgreSQL；測試模板 TEST-m71-*、號碼 +86 199 0000 71xx，結束時清理。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from pathpilot import auth, card, main
from pathpilot.db import get_engine
from pathpilot.models import (Question, QuestionTemplate, SkillCardSetting, SmsCode, TestAttempt, TestUpload, User,
                              UserPref, UserSkillStatus)

client = TestClient(main.app)
PHONE = "19900007101"
E164 = "+86" + PHONE


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone == E164) | (SmsCode.ip == "test-m71")))
        uids = select(User.id).where(User.phone == E164)
        s.execute(delete(UserSkillStatus).where(UserSkillStatus.user_id.in_(uids)))
        s.execute(delete(User).where(User.phone == E164))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m71%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m71%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m71%")))


@pytest.fixture()
def env(monkeypatch):
    """登錄測試用戶；A1-1 建微驗證題 2 道、作品題 1 道。"""
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h = {"CF-Connecting-IP": "test-m71"}
    assert client.post("/api/auth/sms/send", json={"phone": PHONE}, headers=h).status_code == 200
    r = client.post("/api/auth/login", json={"phone": PHONE, "code": sent[E164], "device_id": "dev-m71aaaaa",
                                             "agree_terms": True, "agree_xborder": True}, headers=h)
    tok, uid = r.json()["token"], r.json()["user"]["id"]
    qid = {}
    with get_engine().begin() as c:
        for code, kind, qtype in (("TEST-m71-m1", "micro", "find_error"), ("TEST-m71-m2", "micro", "find_error"),
                                  ("TEST-m71-w", "work", "work_brief")):
            c.execute(insert(QuestionTemplate).values(code=code, skill_code="A1-1", kind=kind, qtype=qtype, title="t",
                                                      time_limit_sec=600, variables={}, gen_instructions=""))
            qid[code[-2:].strip("-")] = c.execute(insert(Question).values(
                template_code=code, skill_code="A1-1", kind=kind, qtype=qtype, variables={}, combo_key=code,
                content={}, status="draft").returning(Question.id)).scalar_one()
    yield {"h": {"Authorization": f"Bearer {tok}"}, "uid": uid, "qid": qid}
    _cleanup()


def _att(env, q: str, passed, status="submitted", result=None, age_min=10) -> int:
    t = datetime.now(timezone.utc) - timedelta(minutes=age_min)
    kind = "work" if q == "w" else "micro"
    with get_engine().begin() as c:
        return c.execute(TestAttempt.__table__.insert().values(
            user_id=env["uid"], question_id=env["qid"][q], skill_code="A1-1", kind=kind,
            qtype="work_brief" if kind == "work" else "find_error", status=status, time_limit_sec=600,
            started_at=t, deadline_at=t + timedelta(seconds=600), finished_at=t + timedelta(seconds=300),
            answers={}, passed=passed, result=result or {}).returning(TestAttempt.id)).scalar_one()


def _crit(level):
    return [{"no": 1, "name": "切题", "level": level, "level_name": "x", "reason": "理由"}]


# ---------------- 純函數 ----------------

def test_next_step_pure():
    combo = [{"kind": "micro", "count": 1}, {"kind": "work", "count": 1}]
    assert "微验证" in card.next_step("not_started", {}, combo)
    assert "作品验证 1 道" in card.next_step("passed_1", {"micro": 1}, combo)
    assert "任意 1 道" in card.next_step("passed_1", {"micro": 1}, [])
    assert card.next_step("platform_initial", {}, combo, {"text": "待同行：X"}) == "待同行：X"
    assert "同行" in card.next_step("platform_initial", {}, combo)
    assert "wylao" in card.next_step("platform_verified", {}, combo)
    assert "最高" in card.next_step("employer_confirmed", {}, combo)


def test_reverify_pure():
    now = datetime(2027, 6, 1, tzinfo=timezone.utc)
    assert card.reverify("not_started", now) is None
    assert card.reverify("passed_1", None) is None
    r = card.reverify("platform_initial", now - timedelta(days=100), now)
    assert r["due"] is False and r["text"] is None
    r = card.reverify("platform_verified", now - timedelta(days=366), now)
    assert r["due"] is True and "不会撤销" in r["text"]


# ---------------- 本人卡片 ----------------

def test_card_sources_and_summary(env):
    """各來源分開計數（同題重過只算 1）、失敗／作廢／待評分本人可見、評審要點取最近一次、作品清單含文件數。"""
    _att(env, "m1", True, age_min=50)
    _att(env, "m1", True, age_min=40)  # 同一題重過，不重複計
    _att(env, "m2", False, age_min=35)
    _att(env, "m2", None, status="expired", age_min=30)
    old = _att(env, "w", True, result={"review": {"reviewer_type": "admin", "criteria": _crit(2)}}, age_min=20)
    new = _att(env, "w", True, result={"review": {"reviewer_type": "peer", "criteria": _crit(4)}}, age_min=5)
    _att(env, "w", None, result={"pending_review": True}, age_min=1)
    with get_engine().begin() as c:
        c.execute(insert(TestUpload).values(attempt_id=new, user_id=env["uid"], role="final", ftype="jpg", media="image",
                                            file_rel="", size_bytes=1))
        c.execute(insert(UserSkillStatus).values(user_id=env["uid"], skill_code="A1-1", stage="platform_initial",
                                                 passed_count=2, stage_at=datetime.now(timezone.utc)))
        c.execute(insert(UserPref).values(user_id=env["uid"], routes=["A"], region="hk"))
    with get_engine().connect() as c:
        d = card.mine(c, env["uid"])
    assert d["routes"] == ["A"] and d["region"] == "hk"
    assert all(s["route"] == "A" for s in d["skills"])
    s = next(x for x in d["skills"] if x["code"] == "A1-1")
    assert s["stage"] == "platform_initial"
    assert s["sources"]["platform"] == {"micro": 1, "work": 1, "failed": 2, "pending": 1}  # 作品同題兩次通過算 1
    assert s["sources"]["review"] == {"admin": 1, "peer": 1}
    assert s["sources"]["employer"] == {"confirmed": 0, "interview": 0, "onboard": 0}
    assert s["review_points"]["last"]["attempt_id"] == new and s["review_points"]["last"]["criteria"][0]["level"] == 4
    assert len(s["review_points"]["rubric"]) == 4
    assert [w["attempt_id"] for w in s["works"]][:3][1] == new
    assert next(w for w in s["works"] if w["attempt_id"] == new)["n_files"] == 1
    assert next(w for w in s["works"] if w["attempt_id"] == old)["n_files"] == 0
    assert s["visibility"] == {"employer_visible": True, "works_peer_visible": False}
    assert s["reverify"]["due"] is False and s["next"]
    assert s["market"]["region"] == "hk" and s["market"]["jd_total"] >= s["market"]["jd_count"] >= 0
    assert d["summary"]["platform_initial"] == 1
    other = next(x for x in d["skills"] if x["code"] == "A0-1")
    assert other["stage"] == "not_started" and other["reverify"] is None and other["works"] == []


def test_card_routes_default_and_touched(env):
    """沒有目標路線也沒有記錄：全部開放路線都列；只有 B 路線記錄時含 B。"""
    with get_engine().connect() as c:
        assert card.mine(c, env["uid"])["routes"] == ["A", "B", "C", "D", "E", "F", "G"]
    with get_engine().begin() as c:
        c.execute(insert(UserPref).values(user_id=env["uid"], routes=["B"], region="mainland"))
        c.execute(insert(UserSkillStatus).values(user_id=env["uid"], skill_code="A1-3", stage="passed_1", passed_count=1))
    with get_engine().connect() as c:
        d = card.mine(c, env["uid"])
    assert d["routes"] == ["A", "B"] and d["summary"]["practicing"] == 1


def test_visibility_set(env):
    """部分更新、保留另一項；非布爾 400；空 400；技能不存在 404。"""
    with get_engine().begin() as c:
        assert card.set_visibility(c, env["uid"], "A1-1", {"works_peer_visible": True})["visibility"] == \
            {"employer_visible": True, "works_peer_visible": True}
        assert card.set_visibility(c, env["uid"], "A1-1", {"employer_visible": False, "works_peer_visible": None})[
            "visibility"] == {"employer_visible": False, "works_peer_visible": True}
        for body, st in (({"employer_visible": "yes"}, 400), ({}, 400)):
            with pytest.raises(card.CardError) as e:
                card.set_visibility(c, env["uid"], "A1-1", body)
            assert e.value.status == st
        with pytest.raises(card.CardError) as e:
            card.set_visibility(c, env["uid"], "Z9-9", {"employer_visible": True})
        assert e.value.status == 404
    with get_engine().connect() as c:
        n = c.execute(select(SkillCardSetting).where(SkillCardSetting.user_id == env["uid"])).all()
        assert len(n) == 1
        s = next(x for x in card.mine(c, env["uid"])["skills"] if x["code"] == "A1-1")
    assert s["visibility"] == {"employer_visible": False, "works_peer_visible": True}


def test_card_api(env):
    """接口：未登錄 401；簡體輸出；可見範圍 PUT；類型錯 422；技能不存在 404。"""
    assert client.get("/api/me/card").status_code == 401
    assert client.put("/api/me/card/A1-1/visibility", json={"employer_visible": False}).status_code == 401
    r = client.get("/api/me/card", params={"script": "hans"}, headers=env["h"])
    assert r.status_code == 200
    d = r.json()
    assert d["stages"][0]["name"] == "未开始" and "总分" in d["note"]
    r = client.put("/api/me/card/A1-1/visibility", json={"employer_visible": False}, headers=env["h"])
    assert r.status_code == 200 and r.json()["visibility"]["employer_visible"] is False
    assert client.put("/api/me/card/A1-1/visibility", json={"employer_visible": [1]}, headers=env["h"]).status_code == 422
    assert client.put("/api/me/card/Z9-9/visibility", json={"employer_visible": True}, headers=env["h"]).status_code == 404


# ---------------- M7-2 僱主視角與同行視角 ----------------

def _item(stage="platform_initial", emp=True, peer=False, works=None, last=None, confirmed=0):
    return {"code": "A1-1", "name": "n", "route": "A", "route_name": "r", "tier_name": "t", "stage": stage,
            "stage_name": "s", "stage_at": None,
            "sources": {"platform": {"micro": 1, "work": 1, "failed": 3, "pending": 1},
                        "review": {"admin": 0, "peer": 1}, "employer": {"confirmed": confirmed}},
            "review_points": {"rubric": [{"no": 1}], "last": last}, "works": works or [],
            "visibility": {"employer_visible": emp, "works_peer_visible": peer}}


def test_to_employer_pure():
    """未開始／設為不顯示不給；不含失敗與待評；只給已通過作品；評審要點不含理由、未通過的評審不給；僱主確認突出。"""
    assert card.to_employer(_item(stage="not_started")) is None
    assert card.to_employer(_item(emp=False)) is None
    works = [{"attempt_id": 1, "finished_at": "x", "passed": True}, {"attempt_id": 2, "finished_at": "y", "passed": False},
             {"attempt_id": 3, "finished_at": "z", "passed": None}]
    last = {"passed": True, "criteria": [{"no": 1, "name": "切题", "level": 4, "level_name": "x", "reason": "评语"}]}
    e = card.to_employer(_item(works=works, last=last), {1: [{"id": 9}], 2: [{"id": 8}]})
    assert e["sources"]["platform"] == {"micro": 1, "work": 1}
    assert [w["attempt_id"] for w in e["works"]] == [1] and e["works"][0]["files"] == [{"id": 9}]
    assert e["review_points"]["last"][0] == {"no": 1, "name": "切题", "level": 4, "level_name": "x"}
    assert e["highlight"] is False and any("同行" in t for t in e["how_verified"])
    assert "failed" not in str(e) and "reason" not in str(e) and "visibility" not in e
    assert card.to_employer(_item(last={**last, "passed": False}))["review_points"]["last"] is None
    assert card.to_employer(_item(confirmed=1))["highlight"] is True
    assert card.to_employer(_item(stage="employer_confirmed"))["highlight"] is True


def test_to_peer_pure():
    """未開放給同行不給；開放但無已通過作品也不給；只含已通過作品。"""
    works = [{"attempt_id": 1, "finished_at": "x", "passed": True}, {"attempt_id": 2, "finished_at": "y", "passed": False}]
    assert card.to_peer(_item(works=works)) is None
    assert card.to_peer(_item(peer=True, works=works[1:])) is None
    p = card.to_peer(_item(peer=True, works=works), {1: [{"id": 5}]})
    assert [w["attempt_id"] for w in p["works"]] == [1] and p["works"][0]["files"] == [{"id": 5}]
    assert "sources" not in p


def test_employer_and_peer_view(env):
    """真實庫：只含已過 1 題且顯示的技能、只有已通過作品的成品可看文件（簽名鏈接、無原文件名）、過程文件不給。"""
    _att(env, "m1", True, age_min=50)
    _att(env, "m2", False, age_min=40)
    ok = _att(env, "w", True, result={"review": {"reviewer_type": "peer", "criteria": _crit(3)}}, age_min=20)
    bad = _att(env, "w", False, result={"review": {"reviewer_type": "admin", "criteria": _crit(1)}}, age_min=5)
    with get_engine().begin() as c:
        for aid, role, ft, rel in ((ok, "final", "jpg", "x/a.jpg"), (ok, "process", "png", "x/b.png"),
                                   (ok, "final", "psd", "x/c.psd"), (bad, "final", "jpg", "x/d.jpg")):
            c.execute(insert(TestUpload).values(attempt_id=aid, user_id=env["uid"], role=role, ftype=ft, media="image",
                                                file_rel=rel, orig_name="私人名.jpg", size_bytes=1))
        c.execute(insert(UserSkillStatus).values(user_id=env["uid"], skill_code="A1-1", stage="platform_initial",
                                                 passed_count=2, stage_at=datetime.now(timezone.utc)))
        c.execute(insert(UserSkillStatus).values(user_id=env["uid"], skill_code="A1-3", stage="passed_1", passed_count=1))
        c.execute(insert(UserPref).values(user_id=env["uid"], routes=["A"], region="mainland"))
    with get_engine().connect() as c:
        d = card.employer_view(c, env["uid"])
        assert [s["code"] for s in d["skills"]] == ["A1-1", "A1-3"]  # 階段高的在前；未開始的不出現
        s = d["skills"][0]
        assert [w["attempt_id"] for w in s["works"]] == [ok]
        f = s["works"][0]["files"]
        assert len(f) == 1 and f[0]["ftype"] == "jpg" and "sig=" in f[0]["url"]
        assert "私人名" not in str(d) and E164 not in str(d) and "failed" not in str(d)
        assert s["review_points"]["last"][0]["level"] == 3  # 最近一次已通過的評審，不受之後未通過的影響
        assert d["summary"]["platform_initial"] == 1 and d["summary"]["passed_1"] == 1
        assert card.peer_view(c, env["uid"])["skills"] == []
    with get_engine().begin() as c:
        card.set_visibility(c, env["uid"], "A1-1", {"employer_visible": False, "works_peer_visible": True})
    with get_engine().connect() as c:
        assert [s["code"] for s in card.employer_view(c, env["uid"])["skills"]] == ["A1-3"]
        p = card.peer_view(c, env["uid"])["skills"]
        assert [x["code"] for x in p] == ["A1-1"] and [w["attempt_id"] for w in p[0]["works"]] == [ok]
