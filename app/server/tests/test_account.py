# 用途：M10-1 注銷帳號與同意版本記錄測試（2026-12-02）：登錄須兩項同意並記錄版本；注銷需確認詞、
#       刪除帳號及作答／生成／上傳／投票／看過／舉報／偏好／會話／驗證碼記錄和磁盤文件，公開鏈接匿名化保留，
#       他人數據不受影響，有生成進行中時拒絕；配置版本與隱私政策文本版本一致。
#       用真實 PostgreSQL，測試模板 TEST-m101-*、號碼 +86 199 0000 101x；文件寫到臨時目錄。
from __future__ import annotations

import glob
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from pathpilot import auth, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import (AdminAuditLog, AuthSession, LearnLink, LinkReport, LinkView, LinkVote, Question,
                              QuestionTemplate, SmsCode, TestAttempt, TestGeneration, TestUpload, User, UserPref)

client = TestClient(main.app)
PHONES = {"u1": ("19900010101", "+8619900010101"), "u2": ("19900010102", "+8619900010102")}
TPL = "TEST-m101"
URL = "https://www.bilibili.com/video/BVm101test"


def _cleanup():
    with get_engine().begin() as c:
        c.execute(delete(LearnLink).where(LearnLink.url_norm.like("%m101test%")))
        c.execute(delete(SmsCode).where(SmsCode.phone.in_([e for _, e in PHONES.values()]) | (SmsCode.ip == "test-m101")))
        c.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        ids = select(Question.id).where(Question.template_code == TPL)
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code == TPL))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code == TPL))
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.action == "account_delete", AdminAuditLog.actor == "user",
                                              AdminAuditLog.detail["test"].astext == "m101"))


def _login(sent, key, **agree):
    p, e = PHONES[key]
    h = {"CF-Connecting-IP": "test-m101"}
    assert client.post("/api/auth/sms/send", json={"phone": p}, headers=h).status_code == 200
    body = {"phone": p, "code": sent[e], "device_id": f"dev-m101-{key}"} | agree
    return client.post("/api/auth/login", json=body, headers=h)


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """2 個登錄用戶，各有答題、生成、上傳（含磁盤文件）、偏好；u1 提交了 1 條公開鏈接，兩人都投票看過舉報。"""
    _cleanup()
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key in PHONES:
        r = _login(sent, key, agree_terms=True, agree_xborder=True)
        assert r.status_code == 200, r.text
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
        assert client.put("/api/me/prefs", json={"routes": ["A"], "region": "mainland"}, headers=h[key]).status_code == 200
    t = auth.now()
    aid = {}
    with get_engine().begin() as c:
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code="A1-1", kind="work", qtype="work_brief", title="注銷測試", time_limit_sec=3600,
            variables={}, gen_instructions="t", needs_media=False, active=True))
        qid = c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code="A1-1", kind="work", qtype="work_brief", variables={}, combo_key="m101",
            content={"stem": "x"}, status="retired", media_status="none", gen_model="fake").returning(Question.id)).scalar_one()
        link = c.execute(LearnLink.__table__.insert().values(
            skill_code="A1-1", user_id=uid["u1"], url=URL, url_norm=URL, platform="bilibili", title="注銷測試鏈接",
            lang="zh", duration_sec=60, reason="測試").returning(LearnLink.id)).scalar_one()
        for key in PHONES:
            a = c.execute(TestAttempt.__table__.insert().values(
                user_id=uid[key], question_id=qid, skill_code="A1-1", kind="work", qtype="work_brief", status="submitted",
                time_limit_sec=3600, started_at=t, deadline_at=t + timedelta(hours=1), finished_at=t, answers={},
                passed=False).returning(TestAttempt.id)).scalar_one()
            aid[key] = a
            g_rel = f"testgen/u{uid[key]}/a{a}/g1.jpg"
            u_rel = f"uploads/a{a}/x.png"
            for rel in (g_rel, u_rel):
                (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
                (tmp_path / rel).write_bytes(b"x")
            c.execute(TestGeneration.__table__.insert().values(
                attempt_id=a, user_id=uid[key], kind="image", prompt="p", status="done", file_rel=g_rel))
            c.execute(TestUpload.__table__.insert().values(
                attempt_id=a, user_id=uid[key], role="final", ftype="png", media="image", file_rel=u_rel))
            c.execute(LinkVote.__table__.insert().values(link_id=link, user_id=uid[key], value=1))
            c.execute(LinkView.__table__.insert().values(link_id=link, user_id=uid[key]))
            c.execute(LinkReport.__table__.insert().values(link_id=link, user_id=uid[key], reason="other"))
    yield {"h": h, "uid": uid, "aid": aid, "link": link, "root": tmp_path, "sent": sent}
    _cleanup()


def _n(c, model, user_id):
    return c.execute(select(func.count()).select_from(model).where(model.user_id == user_id)).scalar()


def test_legal_version_matches_policy_text():
    """配置的協議版本須與最新隱私政策、用戶協議文本的「版本」一致（改文本時同步改 LEGAL_VERSION）。"""
    for name in ("隐私政策", "用户协议"):
        fs = sorted(glob.glob(f"./08-数据与隐私合规/{name}-v*.md"))
        if not fs:
            pytest.skip("公開版不含協議原稿")
        f = fs[-1]
        m = re.search(r"^版本:\s*(\S+)", open(f, encoding="utf-8").read(), re.M)
        assert m and m.group(1) == get_settings().LEGAL_VERSION, f


def test_login_requires_consent_and_records_version(monkeypatch):
    _cleanup()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    r = _login(sent, "u1")
    assert r.status_code == 400 and "用户协议" in r.json()["detail"]
    # 未同意不消耗驗證碼：同一碼勾選後仍可登錄
    p, e = PHONES["u1"]
    body = {"phone": p, "code": sent[e], "agree_terms": True}
    r = client.post("/api/auth/login", json=body, headers={"CF-Connecting-IP": "test-m101"})
    assert r.status_code == 400 and "出境" in r.json()["detail"]
    r = client.post("/api/auth/login", json=body | {"agree_xborder": True}, headers={"CF-Connecting-IP": "test-m101"})
    assert r.status_code == 200, r.text
    with Session(get_engine()) as s:
        u = s.scalar(select(User).where(User.phone == e))
        assert u.legal_version == get_settings().LEGAL_VERSION
        assert u.legal_agreed_at is not None and u.xborder_agreed_at is not None
    _cleanup()


def test_delete_requires_login_and_confirm(env):
    assert client.post("/api/me/delete", json={"confirm": "注销"}).status_code == 401
    assert client.post("/api/me/delete", json={"confirm": "删除"}, headers=env["h"]["u1"]).status_code == 400
    with Session(get_engine()) as s:
        assert s.get(User, env["uid"]["u1"]) is not None


def test_delete_account_removes_everything(env):
    u1, u2 = env["uid"]["u1"], env["uid"]["u2"]
    root = env["root"]
    r = client.post("/api/me/delete", json={"confirm": "注销"}, headers=env["h"]["u1"])
    assert r.status_code == 200, r.text
    # 舊 token 立即失效
    assert client.get("/api/auth/me", headers=env["h"]["u1"]).status_code == 401
    with get_engine().connect() as c:
        assert c.execute(select(func.count()).select_from(User).where(User.id == u1)).scalar() == 0
        assert c.execute(select(func.count()).select_from(SmsCode).where(SmsCode.phone == PHONES["u1"][1])).scalar() == 0
        for m in (AuthSession, UserPref, TestAttempt, TestGeneration, TestUpload, LinkVote, LinkView, LinkReport):
            assert _n(c, m, u1) == 0, m.__name__
            assert _n(c, m, u2) >= 1, m.__name__  # 他人不受影響
        link = c.execute(select(LearnLink.user_id, LearnLink.status).where(LearnLink.id == env["link"])).first()
        assert link is not None and link.user_id is None  # 公開鏈接匿名化保留
        log = c.execute(select(AdminAuditLog.detail).where(AdminAuditLog.action == "account_delete",
                                                            AdminAuditLog.target == f"user:{u1}")
                        .order_by(AdminAuditLog.id.desc())).scalar()
        assert log["attempts"] == 1 and log["links_anonymized"] == 1 and "phone" not in log
        assert PHONES["u1"][1] not in str(log)
    with get_engine().begin() as c:  # 標記本測試日誌，便於清理
        c.execute(update(AdminAuditLog).where(AdminAuditLog.target == f"user:{u1}", AdminAuditLog.action == "account_delete")
                  .values(detail=AdminAuditLog.detail.op("||")(func.jsonb_build_object("test", "m101"))))
    assert not (root / "testgen" / f"u{u1}").exists()
    assert not (root / "uploads" / f"a{env['aid']['u1']}").exists()
    assert (root / "testgen" / f"u{u2}").is_dir() and (root / "uploads" / f"a{env['aid']['u2']}").is_dir()
    # 同號碼可重新註冊為全新帳號
    r = _login(env["sent"], "u1", agree_terms=True, agree_xborder=True)
    assert r.status_code == 200 and r.json()["is_new"] is True and r.json()["user"]["id"] != u1


def test_delete_blocked_while_generating(env):
    u1 = env["uid"]["u1"]
    with get_engine().begin() as c:
        c.execute(update(TestGeneration).where(TestGeneration.user_id == u1).values(status="running"))
    r = client.post("/api/me/delete", json={"confirm": "注销"}, headers=env["h"]["u1"])
    assert r.status_code == 409 and "生成" in r.json()["detail"]
    with Session(get_engine()) as s:
        assert s.get(User, u1) is not None
    assert (env["root"] / "testgen" / f"u{u1}").is_dir()
