# 用途：M3-1 題庫測試（2026-12-01）：變量組合、按題型校驗、生成入庫（假 LLM，不調真實 DeepSeek）、
#       同模板組合不重複、審核狀態轉換、編輯重新校驗、統計、操作日誌、後台接口鑑權（口令＋僅本機）。
#       用真實 PostgreSQL；測試模板代碼以 TEST-m31 開頭，結束時清理。
from __future__ import annotations

import copy
import random

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select

from pathpilot import budget, main, qbank
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, GenUsage, Question, QuestionTemplate

client = TestClient(main.app)
T_FIX = "TEST-m31-fix"
T_IMG = "TEST-m31-img"
ACTOR = "test-m31"


def fix_content(n_issues: int = 4) -> dict:
    """合法的 fix_script 題目內容。"""
    return {"stem": "找出並改正腳本問題", "script": [
        {"shot_no": i, "visual": f"畫面{i}", "voiceover": "台詞", "duration_sec": 3} for i in range(1, 6)],
        "planted_issues": [{"shot_no": i, "category": "開頭無鉤子", "why": "原因", "fix": "改法"}
                           for i in range(1, n_issues + 1)]}


def img_content(clean: int = 3, cat: str = "手指") -> dict:
    """合法的 find_errors（圖片）內容。"""
    items = []
    for i in range(10):
        pe = [] if i < clean else [{"category": cat, "where": "左下", "looks_like": "六根手指"}]
        items.append({"no": i + 1, "gen_prompt": "一杯奶茶放在木桌上", "planted_errors": pe})
    return {"stem": "圈出有問題的圖", "items": items}


def _cleanup() -> None:
    with get_engine().begin() as c:
        c.execute(delete(Question).where(Question.template_code.like("TEST-m31%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m31%")))
        c.execute(delete(GenUsage).where(GenUsage.ref.like("TEST-m31%")))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.like(f"%{ACTOR}%")
                                              | AdminAuditLog.target.like("TEST-m31%")))


@pytest.fixture()
def tpls():
    """建兩個測試模板（變量 2×2＝4 個組合）。"""
    _cleanup()
    base = {"kind": "micro", "time_limit_sec": 300, "gen_instructions": "測試", "active": True,
            "variables": {"行業": ["餐飲", "美妝"], "平台": ["抖音", "小紅書"]}}
    with get_engine().begin() as c:
        c.execute(QuestionTemplate.__table__.insert(), [
            base | {"code": T_FIX, "skill_code": "B1-1", "qtype": "fix_script", "title": "改腳本", "needs_media": False},
            base | {"code": T_IMG, "skill_code": "A1-3", "qtype": "find_errors", "title": "找錯", "needs_media": True}])
    yield
    _cleanup()


def fake_llm(contents):
    """依次返回給定內容的假 LLM；記錄調用次數和提示詞。"""
    calls = []

    def llm(system, user):
        calls.append(user)
        return copy.deepcopy(contents[min(len(calls) - 1, len(contents) - 1)]), 100, "fake-model"
    llm.calls = calls
    return llm


# ---------------- 純函數 ----------------

def test_combos_and_key():
    """組合為笛卡爾積；哈希與鍵順序無關；挑選跳過已用組合。"""
    v = {"a": [1, 2], "b": ["x", "y", "z"]}
    assert len(qbank.all_combos(v)) == 6
    assert qbank.combo_key({"a": 1, "b": "x"}) == qbank.combo_key({"b": "x", "a": 1})
    used = {qbank.combo_key(c) for c in qbank.all_combos(v)[:4]}
    got = qbank.pick_combos(v, 5, used, random.Random(1))
    assert len(got) == 2 and all(qbank.combo_key(c) not in used for c in got)


def test_seed_templates_valid():
    """首批模板：技能存在於種子、題型有 schema、微驗證限時 3–10 分鐘、作品題 48 小時（M4-3）、找錯題需媒體。"""
    from pathpilot.skill_seed import SKILLS
    codes = {s["code"] for s in SKILLS}
    for t in qbank.TEMPLATES:
        assert t["skill_code"] in codes and t["qtype"] in qbank.SCHEMAS
        if t["kind"] == "work":
            assert t["time_limit_sec"] == 48 * 3600 and t["qtype"] == "work_brief"
        else:
            assert 180 <= t["time_limit_sec"] <= 600
        assert t["needs_media"] == (t["qtype"] == "find_errors")
        assert all(isinstance(v, list) and v for v in t["variables"].values())


def test_build_prompt_contains_vars():
    """提示詞含技能名、變量值和 JSON 結構。"""
    t = qbank.TEMPLATES[0]
    combo = qbank.all_combos(t["variables"])[0]
    system, user = qbank.build_prompt(t, "AI 寫腳本和分鏡", combo)
    assert "JSON" in system and "AI 寫腳本和分鏡" in user and all(str(v) in user for v in combo.values())


def test_validate_fix_script():
    """fix_script：合法通過；埋錯數不足、鏡頭號不存在、缺題幹均不通過。"""
    assert qbank.validate("fix_script", fix_content()) == []
    assert qbank.validate("fix_script", fix_content(3))
    bad = fix_content(); bad["planted_issues"][0]["shot_no"] = 99
    assert qbank.validate("fix_script", bad)
    bad = fix_content(); bad["stem"] = ""
    assert qbank.validate("fix_script", bad)
    assert qbank.validate("fix_script", "not a dict")


def test_validate_fix_script_duration():
    """M3-1b：時長一致性——沒埋時長問題時合計不得超出目標；埋了則必須超出；無「時長」變量不檢查。"""
    c = fix_content()  # 5 鏡頭 × 3 秒 = 15 秒
    assert qbank.validate("fix_script", c, "B", {"時長": "15 秒"}) == []
    assert qbank.validate("fix_script", c, "B", {"時長": "30 秒"}) == []
    assert any("超出目標" in e for e in qbank.validate("fix_script", c, "B", {"時長": "10 秒"}))
    c["planted_issues"][0]["category"] = "時長超出平台"
    assert any("未超出" in e for e in qbank.validate("fix_script", c, "B", {"時長": "15 秒"}))
    assert qbank.validate("fix_script", c, "B", {"時長": "10 秒"}) == []
    assert qbank.validate("fix_script", c) == []


def test_validate_prompt_gen():
    """prompt_gen：需完整簡報和 3–8 條檢查點。"""
    ok = {"stem": "寫提示詞", "brief": {"brand": "清新茶飲", "audience": "大學生", "must_have": ["茶杯"], "must_not": []},
          "checklist": ["1:1", "上方留白", "主色≤3", "無文字"]}
    assert qbank.validate("prompt_gen", ok) == []
    assert qbank.validate("prompt_gen", ok | {"checklist": ["a", "b"]})
    assert qbank.validate("prompt_gen", ok | {"brief": {"brand": "x"}})


def test_validate_find_errors():
    """find_errors：10 項、乾淨項 2–4、類別按路線（A 圖片／B 鏡頭）。"""
    assert qbank.validate("find_errors", img_content(), "A") == []
    assert qbank.validate("find_errors", img_content(clean=1), "A")
    assert qbank.validate("find_errors", img_content(clean=5), "A")
    assert qbank.validate("find_errors", img_content(cat="角色不一致"), "A")
    assert qbank.validate("find_errors", img_content(cat="角色不一致"), "B") == []
    c = img_content(); c["items"] = c["items"][:9]
    assert qbank.validate("find_errors", c, "A")
    assert qbank.validate("unknown", {"stem": "x"})


# ---------------- 生成與審核（數據庫） ----------------

def test_generate_inserts_pending_and_dedups(tpls):
    """生成的題目為 pending、記錄組合和 tokens；組合用完後不再生成；寫操作日誌。"""
    llm = fake_llm([fix_content()])
    with get_engine().begin() as c:
        r = qbank.generate(c, T_FIX, 3, llm=llm, actor=ACTOR)
        assert r["created"] == 3 and r["failed"] == 0 and r["tokens"] == 300
        r2 = qbank.generate(c, T_FIX, 5, llm=llm, actor=ACTOR)
        assert r2["created"] == 1  # 4 個組合，只剩 1 個
        assert qbank.generate(c, T_FIX, 2, llm=llm, actor=ACTOR)["created"] == 0
        rows = c.execute(select(Question.__table__).where(Question.template_code == T_FIX)).mappings().all()
        assert len(rows) == 4 and len({q["combo_key"] for q in rows}) == 4
        assert all(q["status"] == "pending" and q["media_status"] == "none" and q["gen_model"] == "fake-model" for q in rows)
        assert c.execute(select(AdminAuditLog).where(AdminAuditLog.action == "qbank.generate",
                                                     AdminAuditLog.target == T_FIX)).first()
        # M4-2：每次 DeepSeek 調用記入用量賬（kind=llm、按 tokens 估價）
        led = c.execute(select(GenUsage.__table__).where(GenUsage.ref == T_FIX)).mappings().all()
        assert len(led) == 4 and all(u["kind"] == "llm" and u["purpose"] == "qbank" and u["tokens"] == 100 for u in led)
        assert float(led[0]["est_cost_cny"]) == budget.llm_cost(100)


def test_generate_blocked_by_budget(tpls, monkeypatch):
    """M4-2：預算保險絲生效時不調 LLM，直接報錯。"""
    monkeypatch.setattr(budget, "caps", lambda: {"day": 0.0, "month": 1e9})
    called = []

    def llm(s, u):
        called.append(1)
        return fix_content(), 1, "m"
    with get_engine().begin() as c:
        with pytest.raises(ValueError, match="保险丝"):
            qbank.generate(c, T_FIX, 1, llm=llm, actor=ACTOR)
    assert not called


def test_generate_retry_then_drop(tpls):
    """校驗失敗重試 1 次：第二次合法則入庫；兩次都不合法則丟棄並計 failed。"""
    with get_engine().begin() as c:
        r = qbank.generate(c, T_FIX, 1, llm=fake_llm([fix_content(1), fix_content()]), actor=ACTOR)
        assert r["created"] == 1 and r["errors"]
        r = qbank.generate(c, T_FIX, 1, llm=fake_llm([fix_content(1)]), actor=ACTOR)
        assert r["created"] == 0 and r["failed"] == 1

        def boom(s, u):
            raise TimeoutError()
        assert qbank.generate(c, T_FIX, 1, llm=boom, actor=ACTOR)["failed"] == 1


def test_generate_media_pending_and_bad_template(tpls):
    """需媒體的模板生成後 media_status=pending；未知模板 KeyError；停用模板 ValueError；單次上限 10。"""
    with get_engine().begin() as c:
        r = qbank.generate(c, T_IMG, 1, llm=fake_llm([img_content()]), actor=ACTOR)
        assert qbank.get_question(c, r["ids"][0])["media_status"] == "pending"
        with pytest.raises(KeyError):
            qbank.generate(c, "TEST-m31-none", 1, llm=fake_llm([fix_content()]))
        c.execute(QuestionTemplate.__table__.update().where(QuestionTemplate.code == T_FIX).values(active=False))
        with pytest.raises(ValueError):
            qbank.generate(c, T_FIX, 1, llm=fake_llm([fix_content()]))


def test_review_transitions_and_stats(tpls):
    """pending→approved→retired；pending→rejected；非法轉換 ValueError；統計只把媒體就緒的 approved 算可下發。"""
    with get_engine().begin() as c:
        ids = qbank.generate(c, T_FIX, 3, llm=fake_llm([fix_content()]), actor=ACTOR)["ids"]
        img = qbank.generate(c, T_IMG, 1, llm=fake_llm([img_content()]), actor=ACTOR)["ids"][0]
        assert qbank.review(c, ids[0], "approve", ACTOR, "好")["status"] == "approved"
        assert qbank.review(c, ids[1], "reject", ACTOR, "題幹不清")["status"] == "rejected"
        with pytest.raises(ValueError):
            qbank.review(c, ids[1], "approve", ACTOR)
        with pytest.raises(ValueError):
            qbank.review(c, ids[2], "retire", ACTOR)
        with pytest.raises(KeyError):
            qbank.review(c, 10**12, "approve", ACTOR)
        qbank.review(c, img, "approve", ACTOR)
        st = {t["code"]: t for t in qbank.template_stats(c)}
        assert st[T_FIX]["counts"] == {"pending": 1, "approved": 1, "rejected": 1, "retired": 0, "servable": 1}
        assert st[T_IMG]["counts"]["approved"] == 1 and st[T_IMG]["counts"]["servable"] == 0
        assert st[T_FIX]["combos_total"] == 4
        assert qbank.review(c, ids[0], "retire", ACTOR)["status"] == "retired"
        q = qbank.get_question(c, ids[1])
        assert q["reviewed_by"] == ACTOR and q["review_note"] == "題幹不清" and q["reviewed_at"]
        n = c.execute(select(AdminAuditLog).where(AdminAuditLog.actor == ACTOR,
                                                  AdminAuditLog.action.like("qbank.%"))).all()
        assert len(n) >= 6


def test_edit_only_pending_and_revalidates(tpls):
    """只能改 pending；內容重新校驗。"""
    with get_engine().begin() as c:
        qid = qbank.generate(c, T_FIX, 1, llm=fake_llm([fix_content()]), actor=ACTOR)["ids"][0]
        with pytest.raises(ValueError):
            qbank.edit(c, qid, fix_content(2), ACTOR)
        new = fix_content(); new["stem"] = "改過的題幹"
        assert qbank.edit(c, qid, new, ACTOR)["content"]["stem"] == "改過的題幹"
        qbank.review(c, qid, "approve", ACTOR)
        with pytest.raises(ValueError):
            qbank.edit(c, qid, new, ACTOR)


# ---------------- 後台接口 ----------------

@pytest.fixture()
def admin_token(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_TOKEN", SecretStr("test-admin-token-m31"))
    monkeypatch.setattr(s, "ADMIN_ALLOW_PROXY", False)
    return {"X-Admin-Token": "test-admin-token-m31", "X-Admin-Name": ACTOR}


def test_admin_api_auth(admin_token, monkeypatch):
    """無口令或口令錯 403；經反向代理（帶 X-Forwarded-For）403；口令為空時一律 403。"""
    assert client.get("/api/admin/qbank/templates").status_code == 403
    assert client.get("/api/admin/qbank/templates", headers={"X-Admin-Token": "wrong"}).status_code == 403
    assert client.get("/api/admin/qbank/templates",
                      headers=admin_token | {"X-Forwarded-For": "1.2.3.4"}).status_code == 403
    r = client.get("/api/admin/qbank/templates", headers=admin_token)
    assert r.status_code == 200 and {t["code"] for t in r.json()["templates"]} >= {t["code"] for t in qbank.TEMPLATES}
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(""))
    assert client.get("/api/admin/qbank/templates", headers={"X-Admin-Token": ""}).status_code == 403


def test_admin_api_flow(admin_token, tpls, monkeypatch):
    """接口走通：生成（假 LLM）→列表→修改→審核；未知模板 404、非法轉換 409、非法內容 400。"""
    monkeypatch.setattr(qbank, "deepseek_llm", fake_llm([fix_content()]))
    r = client.post("/api/admin/qbank/generate", json={"template_code": T_FIX, "n": 2}, headers=admin_token)
    assert r.status_code == 200 and r.json()["created"] == 2
    assert client.post("/api/admin/qbank/generate", json={"template_code": "TEST-m31-none", "n": 1},
                       headers=admin_token).status_code == 404
    lst = client.get(f"/api/admin/qbank/questions?status=pending&template_code={T_FIX}", headers=admin_token).json()
    assert lst["total"] == 2
    qid = lst["items"][0]["id"]
    assert client.put(f"/api/admin/qbank/questions/{qid}", json={"content": fix_content(1)},
                      headers=admin_token).status_code == 400
    assert client.post(f"/api/admin/qbank/questions/{qid}/review", json={"action": "approve"},
                       headers=admin_token).json()["status"] == "approved"
    assert client.post(f"/api/admin/qbank/questions/{qid}/review", json={"action": "reject"},
                       headers=admin_token).status_code == 409
    with get_engine().connect() as c:
        actor = c.execute(select(AdminAuditLog.actor).where(AdminAuditLog.target == str(qid))).scalars().first()
        assert actor == "admin:" + ACTOR


def test_auto_approve_prelaunch(tpls, monkeypatch):
    """M13-2e 前期免審：開關開時生成即 approved（記免審人、說明、時間）、媒體題仍不可下發、後台可下架；關時回到 pending。"""
    monkeypatch.setenv("QBANK_AUTO_APPROVE", "1")
    with get_engine().begin() as c:
        ids = qbank.generate(c, T_FIX, 2, llm=fake_llm([fix_content()]), actor=ACTOR)["ids"]
        img = qbank.generate(c, T_IMG, 1, llm=fake_llm([img_content()]), actor=ACTOR)["ids"][0]
        q = qbank.get_question(c, ids[0])
        assert q["status"] == "approved" and q["reviewed_by"] == qbank.AUTO_REVIEWER
        assert "前期免審" in q["review_note"] and q["reviewed_at"]
        st = {t["code"]: t for t in qbank.template_stats(c)}
        assert st[T_FIX]["counts"]["servable"] == 2
        assert st[T_IMG]["counts"]["approved"] == 1 and st[T_IMG]["counts"]["servable"] == 0  # 媒體未就緒不下發
        assert qbank.get_question(c, img)["media_status"] == "pending"
        assert qbank.review(c, ids[1], "retire", ACTOR, "下架")["status"] == "retired"
        log = c.execute(select(AdminAuditLog.detail).where(AdminAuditLog.action == "qbank.generate",
                                                           AdminAuditLog.target == T_FIX)).scalars().first()
        assert log["auto_approved"] is True
        monkeypatch.setenv("QBANK_AUTO_APPROVE", "0")
        r = qbank.generate(c, T_FIX, 1, llm=fake_llm([fix_content()]), actor=ACTOR)
        assert qbank.get_question(c, r["ids"][0])["status"] == "pending"
    for v, on in (("1", True), ("true", True), ("0", False), ("off", False), ("false", False)):
        monkeypatch.setenv("QBANK_AUTO_APPROVE", v)
        assert qbank.auto_approve_on() is on
    monkeypatch.delenv("QBANK_AUTO_APPROVE")
    assert qbank.auto_approve_on() is True  # 默認開
