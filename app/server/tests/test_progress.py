# 用途：M3-4 狀態階梯與結果頁測試（2026-12-01）：platform_stage 純函數（組合口徑）、位置描述、弱項；
#       端到端：通過 1 題 → 已過 1 題、通過第 2 道不同題 → 平台初評（A1-3 組合為微驗證 2）、未通過不變、
#       更高階段不降級、保留 in_goal；結果頁含漏掉的問題和原因（不外露座標）、下一題可做時間、學習方向、上次結果入口。
#       夾具沿用 test_attempts（真實 PostgreSQL，測試帳號和題目結束時清理）。
from __future__ import annotations

from sqlalchemy import select, update

from pathpilot import progress
from pathpilot.db import get_engine
from pathpilot.models import UserSkillStatus
from test_attempts import SECRET_NOTE, client, env, start  # noqa: F401  夾具


def test_platform_stage_rules():
    micro2 = [{"kind": "micro", "count": 2}]
    mix = [{"kind": "micro", "count": 1}, {"kind": "work", "count": 1}]
    assert progress.platform_stage({}, micro2) == "not_started"
    assert progress.platform_stage({"micro": 1}, micro2) == "passed_1"
    assert progress.platform_stage({"micro": 2}, micro2) == "platform_initial"
    # 組合含作品題：兩道微驗證仍只到「已過 1 題」
    assert progress.platform_stage({"micro": 2}, mix) == "passed_1"
    assert progress.platform_stage({"micro": 1, "work": 1}, mix) == "platform_initial"
    assert progress.platform_stage({"micro": 2}, []) == "platform_initial"


def test_where_text_and_weak():
    assert progress.where_text([0.0, 0.0, 0.1, 0.1]) == "画面左上"
    assert progress.where_text([0.4, 0.4, 0.2, 0.2]) == "画面中间"
    assert progress.where_text([0.8, 0.4, 0.1, 0.2]) == "画面右侧"
    assert progress.where_text([0.4, 0.8, 0.2, 0.1], [2, 3.5]) == "画面下部（约第 2–3.5 秒）"
    res = {"by_category": {"手指": {"total": 2, "found": 2}, "文字亂碼": {"total": 2, "found": 1}, "光影": {"total": 1, "found": 1}},
           "items": [{"wrong_category": [{"mark": {}, "truth": "光影"}]}]}
    assert [w["category"] for w in progress.weak_categories(res)] == ["文字亂碼", "光影"]


def _answer_all(h, aid, hit: bool):
    marks = [{"x": 0.5, "y": 0.5, "category": "文字亂碼"}] if hit else []
    client.post(f"/api/test/attempts/{aid}/items/1", json={"marks": marks}, headers=h)
    client.post(f"/api/test/attempts/{aid}/items/2", json={"marks": []}, headers=h)
    return client.post(f"/api/test/attempts/{aid}/items/3", json={"marks": []}, headers=h).json()["attempt"]


def _stage(uid_h):
    me = client.get("/api/skills/A1-3", headers=uid_h).json()
    return me["my"]["stage"], me["my"]["passed_count"]


def test_ladder_and_report(env):
    h = env["h"]["u1"]
    # 第 1 題未通過（漏掉第 1 項的錯）→ 階梯不變，結果頁有漏掉的原因和位置、無座標
    a = _answer_all(h, start(h).json()["attempt"]["id"], hit=False)
    assert a["status"] == "submitted" and not a["result"]["passed"]
    rp = a["report"]
    assert rp["missed"] == [{"item_no": 1, "category": "文字亂碼", "where": "画面中间", "reason": SECRET_NOTE}]
    assert rp["weak"][0]["category"] == "文字亂碼"
    assert rp["learn"]["topics"] and rp["learn"]["links"] == []
    assert "box" not in str(a["result"]) and rp["stage"]["code"] == "not_started" and rp["stage"]["change"] is None
    # 測試替換掉了次數規則；結果頁仍給下一題可做信息
    assert set(rp["next"]) == {"allowed", "next_at", "reason"}
    assert _stage(h) == ("not_started", 0)

    # 第 2 題通過 → 已過 1 題（A1-3 組合為微驗證 2）
    a = _answer_all(h, start(h).json()["attempt"]["id"], hit=True)
    assert a["result"]["passed"]
    chg = a["report"]["stage"]["change"]
    assert chg["before"] == "not_started" and chg["after"] == "passed_1" and chg["upgraded"]
    assert _stage(h) == ("passed_1", 1)
    # 上次結果入口
    det = client.get("/api/skills/A1-3", headers=h).json()
    assert det["test"]["last_attempt"]["id"] == a["id"] and det["test"]["last_attempt"]["passed"]
    # 可以重新打開結果
    again = client.get(f"/api/test/attempts/{a['id']}?script=hans", headers=h).json()["attempt"]
    assert again["report"]["stage"]["name"] == "已过 1 题"


def test_second_pass_platform_initial_and_no_downgrade(env):
    h = env["h"]["u1"]
    for _ in range(2):
        a = _answer_all(h, start(h).json()["attempt"]["id"], hit=True)
        assert a["result"]["passed"]
    assert a["report"]["stage"]["change"]["after"] == "platform_initial"
    assert _stage(h) == ("platform_initial", 2)
    # 更高階段不降級、in_goal 保留
    with get_engine().begin() as c:
        uid = c.execute(select(UserSkillStatus.user_id).where(UserSkillStatus.skill_code == "A1-3",
                                                              UserSkillStatus.stage == "platform_initial")).scalars().all()
        assert len(uid) == 1
        c.execute(update(UserSkillStatus).where(UserSkillStatus.user_id == uid[0], UserSkillStatus.skill_code == "A1-3")
                  .values(stage="platform_verified", in_goal=True))
        r = progress.recompute(c, uid[0], "A1-3")
        assert r["after"] == "platform_verified" and not r["upgraded"]
        row = c.execute(select(UserSkillStatus.stage, UserSkillStatus.in_goal).where(
            UserSkillStatus.user_id == uid[0], UserSkillStatus.skill_code == "A1-3")).one()
        assert row.stage == "platform_verified" and row.in_goal


def test_expired_report(env, monkeypatch):
    from test_attempts import shift
    h = env["h"]["u1"]
    aid = start(h).json()["attempt"]["id"]
    shift(monkeypatch, 400)
    a = client.get(f"/api/test/attempts/{aid}", headers=h).json()["attempt"]
    assert a["status"] == "expired" and a["report"]["missed"] == [] and a["report"]["weak"] == []
    assert a["report"]["stage"]["code"] == "not_started"
