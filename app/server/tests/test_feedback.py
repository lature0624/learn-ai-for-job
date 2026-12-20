# 用途：M10-8 內測意見反饋測試（2026-12-05）。
#       提交校驗（類型、字數、控制字符）、24 小時 5 條限流、補傳截圖（類型、重新編碼、權限、只限本人、只 1 張、10 分鐘內）、
#       本人列表不含後台備註、後台列表／看截圖／標已處理／重新打開（記日誌）、未登錄 401、待辦計數、
#       清理（已處理 30 天、提交 90 天刪截圖留文字）、注銷刪記錄和目錄。
#       用真實 PostgreSQL；號碼 +86 199 0000 81xx，結束時清理；媒體寫到臨時目錄。
from __future__ import annotations

import subprocess
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import account, admin_home, auth, feedback as fb, main, mediagen
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import AdminAuditLog, Feedback, SmsCode, User

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000810{i}", f"+861990000810{i}") for i in range(1, 3)}
Q = "?script=hans"
TOKEN = "test-admin-token-m108"
ADM = {"X-Admin-Token": TOKEN, "X-Admin-Name": "pytest-m108"}
OK = {"category": "bug", "body": "技能页点开始测试没反应", "page": "/pages/skills/detail"}


def _cleanup():
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_([e for _, e in PHONES.values()]))).scalars())
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m108")))
        s.execute(delete(User).where(User.id.in_(ids)))
        s.commit()


@pytest.fixture(scope="module")
def png(tmp_path_factory) -> bytes:
    p = tmp_path_factory.mktemp("img") / "a.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=320x200", "-frames:v", "1", str(p)],
                   check=True)
    return p.read_bytes()


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """2 個登錄用戶；媒體目錄指向臨時目錄；後台口令。"""
    _cleanup()
    monkeypatch.setattr(mediagen, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", SecretStr(TOKEN))
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m108"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m108-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    yield {"h": h, "uid": uid, "root": tmp_path}
    with Session(get_engine()) as s:
        s.execute(delete(AdminAuditLog).where(AdminAuditLog.actor.like("%pytest-m108%")))
        s.commit()
    _cleanup()


def _post(h, body=None):
    return client.post("/api/feedback" + Q, json=body or OK, headers=h)


def _shot(h, fid, data, name="a.png"):
    return client.post(f"/api/feedback/{fid}/shot" + Q, files={"file": (name, data)}, headers=h)


def test_submit_validation_and_limit(env) -> None:
    h = env["h"]["u1"]
    assert client.post("/api/feedback" + Q, json=OK).status_code == 401
    assert _post(h, {**OK, "category": "x"}).json()["detail"]["code"] == "bad_category"
    assert _post(h, {**OK, "body": " 太短 "}).json()["detail"]["code"] == "too_short"
    assert _post(h, {**OK, "body": "字" * 1001}).json()["detail"]["code"] == "too_long"
    r = _post(h, {**OK, "body": "有\x00控制\x07字符的反馈"})
    assert r.status_code == 200 and r.json()["shot_minutes"] == fb.SHOT_WINDOW_MIN
    with get_engine().connect() as c:
        assert c.execute(select(Feedback.body).where(Feedback.id == r.json()["id"])).scalar() == "有控制字符的反馈"
    for _ in range(fb.DAILY_MAX - 1):
        assert _post(h).status_code == 200
    r = _post(h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "daily_limit"
    assert _post(env["h"]["u2"]).status_code == 200  # 限流按人


def test_shot_upload(env, png) -> None:
    h, h2 = env["h"]["u1"], env["h"]["u2"]
    fid = _post(h).json()["id"]
    assert _shot(h2, fid, png).status_code == 404  # 他人不可傳
    assert _shot(h, fid, b"%PDF-1.4 xxx", "a.pdf").json()["detail"]["code"] == "bad_type"
    from tests.test_uploads import BOMB_PNG
    assert _shot(h, fid, BOMB_PNG).json()["detail"]["code"] == "bad_image"
    big = png[:16] + b"\x00" * (fb.SHOT_MB * 1_000_000 + 10)
    assert _shot(h, fid, big).status_code == 413
    r = _shot(h, fid, png)
    assert r.status_code == 200, r.json()
    assert _shot(h, fid, png).json()["detail"]["code"] == "has_shot"
    with get_engine().connect() as c:
        rel = c.execute(select(Feedback.shot_rel).where(Feedback.id == fid)).scalar()
    p = env["root"] / "feedback" / rel
    assert rel.endswith(".jpg") and p.is_file() and (p.stat().st_mode & 0o777) == 0o600
    assert p.read_bytes()[:2] == b"\xff\xd8"  # 已重新編碼為 JPEG
    assert len(list((env["root"] / "feedback" / f"u{env['uid']['u1']}").iterdir())) == 1  # 失敗的不留文件
    # 超過 10 分鐘不能補傳
    fid2 = _post(h).json()["id"]
    with get_engine().begin() as c:
        c.execute(update(Feedback).where(Feedback.id == fid2).values(created_at=fb.now() - timedelta(minutes=11)))
    assert _shot(h, fid2, png).json()["detail"]["code"] == "too_late"


def test_mine_and_admin(env, png) -> None:
    h = env["h"]["u1"]
    fid = _post(h).json()["id"]
    _shot(h, fid, png)
    fid2 = _post(h, {**OK, "category": "suggest", "body": "希望增加深色模式"}).json()["id"]
    # 後台需口令
    assert client.get("/api/admin/feedback").status_code in (401, 403)
    d = client.get("/api/admin/feedback", headers=ADM).json()
    mine = [x for x in d["items"] if x["id"] in (fid, fid2)]
    assert len(mine) == 2 and d["open"] >= 2 and mine[0]["id"] == fid and mine[0]["has_shot"]
    assert mine[0]["phone_tail"] == PHONES["u1"][0][-4:] and mine[0]["page"] == OK["page"]
    r = client.get(f"/api/admin/feedback/{fid}/shot", headers=ADM)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "no-store" in r.headers["cache-control"]
    assert client.get(f"/api/admin/feedback/{fid2}/shot", headers=ADM).status_code == 404
    with get_engine().connect() as c:
        n0 = fb.open_count(c)
        assert {x["key"]: x["count"] for x in admin_home.todo(c)["items"]}["feedback_open"] == n0
    r = client.post(f"/api/admin/feedback/{fid}", json={"action": "done", "note": "已修复，下版上线"}, headers=ADM)
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert client.post(f"/api/admin/feedback/{fid}", json={"action": "done"}, headers=ADM).status_code == 409
    assert client.post("/api/admin/feedback/999999999", json={"action": "done"}, headers=ADM).status_code == 404
    done = client.get("/api/admin/feedback?status=done", headers=ADM).json()["items"]
    x = next(x for x in done if x["id"] == fid)
    assert x["admin_note"] == "已修复，下版上线" and x["handled_by"] and x["handled_at"]
    with get_engine().connect() as c:
        assert c.execute(select(AdminAuditLog.id).where(AdminAuditLog.action == "feedback.done",
                                                     AdminAuditLog.target == f"feedback:{fid}")).first()
    # 本人列表：狀態可見，後台備註不可見；他人看不到
    m = client.get("/api/feedback/mine" + Q, headers=h).json()
    it = {x["id"]: x for x in m["items"]}
    assert it[fid]["status_name"] == "已处理" and it[fid2]["status_name"] == "待处理" and it[fid]["has_shot"]
    assert "admin_note" not in it[fid] and "备注" not in str(m)
    assert m["limits"]["daily"] == fb.DAILY_MAX and [c["code"] for c in m["categories"]] == list(fb.CATEGORIES)
    assert client.get("/api/feedback/mine" + Q, headers=env["h"]["u2"]).json()["items"] == []
    # 重新打開
    r = client.post(f"/api/admin/feedback/{fid}", json={"action": "reopen"}, headers=ADM)
    assert r.json()["status"] == "open"
    with get_engine().connect() as c:
        row = c.execute(select(Feedback.handled_at, Feedback.status).where(Feedback.id == fid)).one()
    assert row.status == "open" and row.handled_at is None


def test_cleanup_and_delete(env, png) -> None:
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    ids = [_post(h).json()["id"] for _ in range(3)]
    for i in ids:
        assert _shot(h, i, png).status_code == 200
    t = fb.now()
    with get_engine().begin() as c:
        # ids[0] 已處理 31 天；ids[1] 提交 91 天未處理；ids[2] 已處理 1 天（保留）
        c.execute(update(Feedback).where(Feedback.id == ids[0]).values(status="done", handled_at=t - timedelta(days=31)))
        c.execute(update(Feedback).where(Feedback.id == ids[1]).values(created_at=t - timedelta(days=91)))
        c.execute(update(Feedback).where(Feedback.id == ids[2]).values(status="done", handled_at=t - timedelta(days=1)))
        rels = dict(c.execute(select(Feedback.id, Feedback.shot_rel).where(Feedback.id.in_(ids))).all())
        assert fb.cleanup(c, env["root"])["shots_deleted"] >= 2
        rows = {r.id: r for r in c.execute(select(Feedback.__table__).where(Feedback.id.in_(ids))).all()}
    for i in ids[:2]:
        assert rows[i].shot_rel == "" and rows[i].shot_deleted_at and rows[i].body  # 文字保留
        assert not (env["root"] / "feedback" / rels[i]).exists()
    assert rows[ids[2]].shot_rel and (env["root"] / "feedback" / rels[ids[2]]).is_file()
    d = client.get("/api/admin/feedback?status=done", headers=ADM).json()["items"]
    assert next(x for x in d if x["id"] == ids[0])["shot_deleted"]
    # 注銷：記錄與目錄全刪
    with get_engine().begin() as c:
        st = account.delete_account(c, uid, env["root"])
    assert st["feedbacks"] == 3 and not (env["root"] / "feedback" / f"u{uid}").exists()
    with get_engine().connect() as c:
        assert c.execute(select(Feedback.id).where(Feedback.user_id == uid)).first() is None
