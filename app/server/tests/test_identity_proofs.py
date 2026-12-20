# 用途：M8-8 工作身份驗證②社保／強積金證明測試（2026-12-02，PRD 4.9 F-IDV）。
#       上傳（類型、張數、重新編碼、權限）、刪圖、提交校驗（打碼確認、類型、無圖）、審核中不可再傳、
#       本人簽名查看、AI 識別（主模型失敗換備用、公司名比對、記賬、3 次失敗標失敗、預算擋）、後台列表／看圖／通過（改公司名）／不通過（須原因）
#       出結論刪原件只留摘要、用戶撤回刪原件、清理（草稿 24h、30 天未審核、殘留）、注銷刪目錄。
#       用真實 PostgreSQL；號碼 +86 199 0000 88xx，結束時清理；不調真實模型；媒體寫到臨時目錄。
from __future__ import annotations

import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import account, auth, budget, identity_proofs as ip, main, mediagen
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import GenUsage, IdentityProof, SmsCode, User, WorkIdentity

client = TestClient(main.app)
PHONES = {f"u{i}": (f"1990000880{i}", f"+861990000880{i}") for i in range(1, 3)}
Q = "?script=hans"
TOKEN = "test-admin-token-m88"
ADM = {"X-Admin-Token": TOKEN, "X-Admin-Name": "pytest-m88"}
SUB = {"company": "示例科技有限公司", "title": "设计师", "kind": "cn_social", "masked": True}


def _cleanup():
    with Session(get_engine()) as s:
        ids = list(s.execute(select(User.id).where(User.phone.in_([e for _, e in PHONES.values()]))).scalars())
        s.execute(delete(GenUsage).where(GenUsage.ref.like("idp%"), GenUsage.user_id.in_(ids)))
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m88")))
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
    monkeypatch.setattr(budget, "check", lambda c, purpose, now=None: {})
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    h, uid = {}, {}
    for key, (p, e) in PHONES.items():
        hh = {"CF-Connecting-IP": "test-m88"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=hh).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m88-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=hh)
        h[key] = {"Authorization": f"Bearer {r.json()['token']}"}
        uid[key] = r.json()["user"]["id"]
    yield {"h": h, "uid": uid, "root": tmp_path}
    _cleanup()


def _up(h, data: bytes, name="a.png"):
    return client.post("/api/identity/proof/files" + Q, files={"file": (name, data)}, headers=h)


def _submit_one(env, png, key="u1", body=None):
    h = env["h"][key]
    assert _up(h, png).status_code == 200
    r = client.post("/api/identity/proof/submit" + Q, json=body or SUB, headers=h)
    assert r.status_code == 200, r.json()
    with get_engine().connect() as c:
        pid = c.execute(select(IdentityProof.id).where(IdentityProof.identity_id == r.json()["identity"]["id"])).scalar()
    return r.json()["identity"], pid


def test_company_match() -> None:
    assert ip.company_match("示例科技有限公司", ["深圳市示例科技有限公司"])
    assert ip.company_match("示例科技", ["示例科技（香港）有限公司"])
    assert ip.company_match("Example Ltd", ["EXAMPLE LIMITED"])
    assert ip.company_match("示例科技", ["示例科技有限公司"]) and not ip.company_match("示例科技", ["别的公司"])
    assert not ip.company_match("有限公司", ["某某有限公司"])  # 規整後太短不算


def test_upload_submit_flow(env, png) -> None:
    h, h2 = env["h"]["u1"], env["h"]["u2"]
    m = client.get("/api/identity" + Q, headers=h).json()
    assert m["methods"]["social"] is True and m["proof"]["draft"] is None
    # 類型不對、空提交
    assert _up(h, b"%PDF-1.4 xxx", "a.pdf").json()["detail"]["code"] == "bad_type"
    # M10-6：HEIC 拒絕；超大像素 PNG（約 17KB、1.44 億像素）解碼前即失敗，不留文件
    assert _up(h, b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40, "a.heic").json()["detail"]["code"] == "bad_type"
    from tests.test_uploads import BOMB_PNG
    assert _up(h, BOMB_PNG, "big.png").json()["detail"]["code"] == "bad_image"
    assert client.post("/api/identity/proof/submit" + Q, json=SUB, headers=h).json()["detail"]["code"] == "no_files"
    for i in range(3):
        r = _up(h, png)
        assert r.status_code == 200, r.json()
    assert len(r.json()["draft"]["files"]) == 3
    assert _up(h, png).json()["detail"]["code"] == "too_many_files"
    # 文件已重新編碼為 JPEG、權限 0600
    with get_engine().connect() as c:
        d = c.execute(select(IdentityProof.__table__).where(IdentityProof.user_id == env["uid"]["u1"])).one()
    f0 = env["root"] / "identity" / d.files[0]["rel"]
    assert f0.read_bytes()[:3] == b"\xff\xd8\xff" and oct(f0.stat().st_mode & 0o777) == "0o600"
    # 本人簽名查看；簽名錯誤 403
    url = r.json()["draft"]["files"][0]["url"]
    assert client.get(url).status_code == 200
    assert client.get(url.replace("sig=", "sig=0")).status_code == 403
    # 刪 1 張
    r = client.delete("/api/identity/proof/files/2" + Q, headers=h)
    assert len(r.json()["draft"]["files"]) == 2
    assert client.delete("/api/identity/proof/files/0" + Q, headers=h2).status_code == 404
    # 提交校驗
    for body, code in ((SUB | {"masked": False}, "not_masked"), (SUB | {"kind": "x"}, "bad_kind"),
                       (SUB | {"company": "A"}, "bad_company")):
        assert client.post("/api/identity/proof/submit" + Q, json=body, headers=h).json()["detail"]["code"] == code
    r = client.post("/api/identity/proof/submit" + Q, json=SUB, headers=h)
    w = r.json()["identity"]
    assert w["status"] == "pending" and w["label"] == "" and w["method"] == "social"
    # 審核中不能再傳
    assert _up(h, png).json()["detail"]["code"] == "pending"
    m = client.get("/api/identity" + Q, headers=h).json()
    assert m["proof"]["draft"] is None and m["items"][0]["status_name"] == "审核中"


def _fake(outs):
    calls = []

    def rec(model, system, text, imgs):
        calls.append(model)
        o = outs.pop(0)
        if isinstance(o, Exception):
            raise o
        return {"out": o, "tokens": 100, "model": model}
    return rec, calls


def test_ai_and_admin_approve(env, png) -> None:
    w, pid = _submit_one(env, png)
    rec, calls = _fake([RuntimeError("down"), {"doc_type": "cn_social", "employers": ["深圳市示例科技有限公司"],
                                               "months": {"start": "2024-03", "end": "2026-10"}, "unmasked": ["身份证号"],
                                               "notes": "完整"}])
    assert ip.run(get_engine(), rec=rec, media_root=env["root"]) == {"done": 1}
    assert calls == [get_settings().VISION_MODEL, get_settings().VISION_MODEL_FAST]
    with get_engine().connect() as c:
        p = c.execute(select(IdentityProof.__table__).where(IdentityProof.id == pid)).one()
        assert p.ai_status == "done" and p.ai_result["company_match"] is True
        assert p.ai_result["months"] == {"start": "2024-03", "end": "2026-10"}
        assert c.execute(select(GenUsage.ok).where(GenUsage.ref == f"idp{pid}").order_by(GenUsage.id)).scalars().all() == [False, True]
    # 後台
    assert client.get("/api/admin/identity-proofs", headers={"X-Admin-Token": "bad"}).status_code == 403
    items = client.get("/api/admin/identity-proofs", headers=ADM).json()["items"]
    assert [x["id"] for x in items if x["id"] == pid] and next(x for x in items if x["id"] == pid)["company_match"] is True
    d = client.get(f"/api/admin/identity-proofs/{pid}", headers=ADM).json()
    assert d["files"] == 1 and d["ai_result"]["unmasked"] == ["身份证号"]
    assert client.get(f"/api/admin/identity-proofs/{pid}/file/0", headers=ADM).status_code == 200
    assert client.get("/api/admin/idproof").status_code == 200
    r = client.post(f"/api/admin/identity-proofs/{pid}", json={"action": "approve", "company": "深圳市示例科技有限公司"},
                    headers=ADM)
    assert r.status_code == 200, r.json()
    with get_engine().connect() as c:
        p = c.execute(select(IdentityProof.__table__).where(IdentityProof.id == pid)).one()
        assert p.stage == "approved" and p.files == [] and p.files_deleted_at is not None
        assert set(p.ai_result) == {"doc_type", "employers", "months", "company_match"}  # 只留摘要
    assert not list((env["root"] / "identity").rglob("*.jpg"))
    m = client.get("/api/identity" + Q, headers=env["h"]["u1"]).json()["items"][0]
    assert m["label"].startswith("已验证：深圳市示例科技有限公司 · 设计师 · 社保/强积金 · 20")
    assert client.post(f"/api/admin/identity-proofs/{pid}", json={"action": "approve"}, headers=ADM).status_code == 409
    assert client.get(f"/api/admin/identity-proofs/{pid}/file/0", headers=ADM).status_code == 404


def test_reject_withdraw_fail_budget(env, png) -> None:
    w, pid = _submit_one(env, png)
    # 3 次識別失敗 → failed
    for i in range(ip.MAX_TRIES):
        rec, _ = _fake([ValueError("x"), ValueError("y")])
        ip.recognize_one(get_engine(), pid, rec, env["root"])
    with get_engine().connect() as c:
        assert c.execute(select(IdentityProof.ai_status).where(IdentityProof.id == pid)).scalar() == "failed"
    # 不通過須原因
    assert client.post(f"/api/admin/identity-proofs/{pid}", json={"action": "reject"}, headers=ADM).status_code == 400
    r = client.post(f"/api/admin/identity-proofs/{pid}", json={"action": "reject", "note": "截图看不到单位名称"}, headers=ADM)
    assert r.status_code == 200
    it = client.get("/api/identity" + Q, headers=env["h"]["u1"]).json()["items"][0]
    assert it["status"] == "rejected" and it["note"] == "截图看不到单位名称" and it["label"] == ""
    assert not list((env["root"] / "identity").rglob("*.jpg"))
    # 撤回：審核中刪除工作身份 → 證明 withdrawn、刪原件
    w2, pid2 = _submit_one(env, png)
    assert client.delete(f"/api/identity/{w2['id']}" + Q, headers=env["h"]["u1"]).status_code == 200
    with get_engine().connect() as c:
        p = c.execute(select(IdentityProof.__table__).where(IdentityProof.id == pid2)).one()
        assert p.stage == "withdrawn" and p.files == []
    # 預算擋：不識別、保持 pending
    w3, pid3 = _submit_one(env, png, key="u2")

    def block(c, purpose, now=None):
        raise budget.BudgetBlocked(purpose, "over", "x")
    budget_check = budget.check
    try:
        budget.check = block
        assert ip.run(get_engine(), rec=_fake([])[0], media_root=env["root"]) == {"budget": 1}
    finally:
        budget.check = budget_check
    with get_engine().connect() as c:
        assert c.execute(select(IdentityProof.ai_status).where(IdentityProof.id == pid3)).scalar() == "pending"


def test_cleanup_and_account_delete(env, png) -> None:
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    w, pid = _submit_one(env, png)
    assert _up(env["h"]["u2"], png).status_code == 200  # u2 草稿
    with get_engine().begin() as c:
        c.execute(update(IdentityProof).where(IdentityProof.id == pid).values(
            submitted_at=IdentityProof.submitted_at - timedelta(days=ip.REVIEW_DAYS + 1)))
        c.execute(update(IdentityProof).where(IdentityProof.user_id == env["uid"]["u2"]).values(
            updated_at=IdentityProof.updated_at - timedelta(hours=ip.DRAFT_HOURS + 1)))
        out = ip.cleanup(c, env["root"])
    assert out["expired"] >= 1 and out["drafts"] >= 1
    with get_engine().connect() as c:
        assert c.execute(select(WorkIdentity.status).where(WorkIdentity.id == w["id"])).scalar() == "rejected"
        assert c.execute(select(IdentityProof.id).where(IdentityProof.user_id == env["uid"]["u2"])).first() is None
    assert not list((env["root"] / "identity").rglob("*.jpg"))
    # 注銷：刪目錄、記錄級聯
    assert _up(h, png).status_code == 200
    assert (env["root"] / "identity" / f"u{uid}").is_dir()
    with get_engine().begin() as c:
        st = account.delete_account(c, uid, env["root"])
    assert st["identity_proofs"] >= 2 and not (env["root"] / "identity" / f"u{uid}").exists()
    with get_engine().connect() as c:
        assert c.execute(select(IdentityProof.id).where(IdentityProof.user_id == uid)).first() is None
