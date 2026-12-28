# 用途：M4-3 作品驗證上傳測試（2026-12-01）：文件頭識別、作品題開關與開題（48 小時窗口、與微驗證並行規則）、
#       上傳（類型白名單、成品只收圖片視頻、按類型限大小、每題數量上限、他人 404、交卷後不可傳）、刪除、自動保存草稿
#       （校驗、刪文件後移除對應）、機器檢查與交卷（不過＝未通過；過＝待 AI 評分）、超時作廢、簽名查看、7 天清理、
#       qbank 作品題模板與校驗。用真實 PostgreSQL，測試模板 TEST-m43-*、號碼 +86 199 0000 43xx；文件寫到臨時目錄。
from __future__ import annotations

import io
import json
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import attempts as att
from pathpilot import auth, main, qbank, uploads
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.models import Question, QuestionTemplate, SmsCode, TestAttempt, TestGeneration, TestUpload, User

client = TestClient(main.app)
PHONES = {"u1": ("19900004301", "+8619900004301"), "u2": ("19900004302", "+8619900004302")}
TPL = "TEST-m43-work"
TPL_MICRO = "TEST-m43-micro"


def _png(w: int, h: int, pad: int = 0) -> bytes:
    """M10-6：用 zlib 直接拼 1 位灰度 PNG（可被 ffprobe 識別）；pad＝tEXt 填充字節數（湊大小用）。"""
    import struct
    import zlib

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    co = zlib.compressobj(9)
    row = b"\x00" + b"\x00" * ((w + 7) // 8)
    data = b"".join(co.compress(row) for _ in range(h)) + co.flush()
    text = chunk(b"tEXt", b"c\x00" + b"x" * pad) if pad else b""
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 1, 0, 0, 0, 0)) + text
            + chunk(b"IDAT", data) + chunk(b"IEND", b""))


PNG = _png(2, 2, pad=140)  # 真實小 PNG，約 208 字節（合計上限測試依賴此大小）
FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200  # 只有文件頭的假圖
BOMB_PNG = _png(12000, 12000)  # 約 17KB、解碼後 1.44 億像素（解壓炸彈）
PDF = b"%PDF-1.4\n" + b"x" * 100
EXE = b"MZ\x90\x00" + b"\x00" * 100


@pytest.fixture(scope="module")
def jpg(tmp_path_factory):
    """真實小 JPG（ffprobe 可量寬高）。"""
    p = tmp_path_factory.mktemp("m43") / "s.jpg"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=64x48", "-frames:v", "1", str(p)],
                   check=True, capture_output=True, timeout=60)
    return p.read_bytes()


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m43")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))  # 答題、上傳級聯刪除
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m43%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m43%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m43%")))


CONTENT = {"stem": "為茶飲品牌做 2 張小紅書封面", "brief": {"brand": "清新茶飲", "audience": "大學生", "goal": "新品種草",
                                                   "must_have": ["茶杯"], "must_not": ["人物"]},
           "deliverables": [{"name": "封面一", "media": "image", "spec": "3:4"},
                            {"name": "封面二", "media": "image", "spec": "3:4"}],
           "process_required": ["最終提示詞和參數", "迭代截圖"]}


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """作品題開關打開；1 道 A1-1 作品題、2 道 A1-3 微驗證（不需題圖的假題）、2 個登錄用戶。"""
    _cleanup()
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    from pathpilot.mcp import api as mapi
    monkeypatch.setattr(mapi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(main, "TEST_QUOTA", None)
    st = get_settings().model_copy(update={"TEST_WORK_OPEN": True})
    monkeypatch.setattr(att, "get_settings", lambda: st)
    with get_engine().begin() as c:
        coop = set(c.execute(select(Question.id).where(Question.qtype == "mcp_task", Question.skill_code == "A1-1")).scalars())
        monkeypatch.setattr(att, "EXCLUDE_QIDS", att.EXCLUDE_QIDS | coop)      # M19-9 起 A1-1 有協作題，會先出；這裡只測作品題
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code="A1-1", kind="work", qtype="work_brief", title="作品測試", time_limit_sec=48 * 3600,
            variables={}, gen_instructions="t", needs_media=False, active=True))
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL_MICRO, skill_code="B1-1", kind="micro", qtype="find_errors", title="微驗證測試", time_limit_sec=300,
            variables={}, gen_instructions="t", needs_media=False, active=True))
        qid = c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code="A1-1", kind="work", qtype="work_brief", variables={}, combo_key="m43",
            content=CONTENT, status="approved", media_status="none", gen_model="fake").returning(Question.id)).scalar_one()
        mqid = c.execute(Question.__table__.insert().values(
            template_code=TPL_MICRO, skill_code="B1-1", kind="micro", qtype="find_errors", variables={}, combo_key="m43m",
            content={"stem": "x"}, status="approved", media_status="none", gen_model="fake").returning(Question.id)).scalar_one()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    toks = {}
    for key, (p, e) in PHONES.items():
        h = {"CF-Connecting-IP": "test-m43"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=h).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m43-{key}", "agree_terms": True, "agree_xborder": True}, headers=h)
        toks[key] = {"Authorization": f"Bearer {r.json()['token']}"}
    yield {"qid": qid, "mqid": mqid, "h": toks, "root": tmp_path}
    _cleanup()


def start(env, who="u1", skill="A1-1"):
    return client.post("/api/test/start?script=hans", json={"skill_code": skill}, headers=env["h"][who])


def up(env, aid, data, name="a.png", role="final", who="u1"):
    return client.post(f"/api/test/attempts/{aid}/uploads", files={"file": (name, io.BytesIO(data))},
                       data={"role": role}, headers=env["h"][who])


def draft(env, aid, who="u1", **kw):
    body = {"note": "", "record": "", "links": [], "deliverables": {}} | kw
    return client.put(f"/api/test/attempts/{aid}/draft", json=body, headers=env["h"][who])


# ---------------- 純函數 ----------------

def test_sniff():
    assert uploads.sniff(b"\xff\xd8\xff\xe0") == "jpg"
    assert uploads.sniff(PNG) == "png"
    assert uploads.sniff(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp"
    assert uploads.sniff(b"\x00\x00\x00\x18ftypisom") == "mp4"
    assert uploads.sniff(b"\x00\x00\x00\x14ftypqt  ") == "mov"
    # M10-6：HEIC／AVIF／音頻的 ftyp 不當視頻
    for brand in (b"heic", b"mif1", b"avif", b"M4A "):
        assert uploads.sniff(b"\x00\x00\x00\x18ftyp" + brand) is None
    assert uploads.sniff(PDF) == "pdf" and uploads.sniff(b"8BPS\x00\x01") == "psd"
    assert uploads.sniff(b"PK\x03\x04") == "zip"
    assert uploads.sniff("說明".encode(), "a.md") == "txt"
    assert uploads.sniff("說明".encode(), "a.png") is None  # 文本只認 .txt／.md
    assert uploads.sniff(EXE, "a.exe") is None and uploads.sniff(b"\x00\x01text", "a.txt") is None


def test_clean_draft_validation():
    d = uploads.clean_draft({"note": "n", "links": ["https://a.cn/x", " "], "deliverables": {"1": [5, 9, "x"]}}, 2, {5})
    assert d == {"note": "n", "record": "", "links": ["https://a.cn/x"], "deliverables": {"1": [5]}}
    for bad in ({"links": ["ftp://x"]}, {"links": ["https://a"] * 6}, {"deliverables": {"3": [5]}},
                {"note": "x" * (uploads.NOTE_MAX + 1)}):
        with pytest.raises(uploads.UploadError):
            uploads.clean_draft(bad, 2, {5})


def test_qbank_work_templates_valid():
    work = [t for t in qbank.TEMPLATES if t["kind"] == "work"]
    assert {t["skill_code"] for t in work} == {"A1-1", "B1-3"}
    assert all(t["qtype"] == "work_brief" and t["time_limit_sec"] == 48 * 3600 for t in work)
    assert qbank.validate("work_brief", CONTENT) == []
    bad = {**CONTENT, "deliverables": [{"name": "x", "media": "audio", "spec": "y"}], "process_required": []}
    errs = qbank.validate("work_brief", bad)
    assert any("deliverables" in e for e in errs) and any("process_required" in e for e in errs)
    _, user = qbank.build_prompt(work[0], "用提示詞生成設計素材", {"行業": "茶飲"})
    assert "48 小時內完成" in user and "手機作答" not in user


# ---------------- 開題 ----------------

def test_work_closed_by_default(env, monkeypatch):
    monkeypatch.setattr(att, "get_settings", get_settings)
    if get_settings().TEST_WORK_OPEN:
        pytest.skip("本機已打開作品題開關")
    assert start(env).status_code == 409


def test_start_work_view_and_parallel_micro(env):
    r = start(env)
    assert r.status_code == 200
    a = r.json()["attempt"]
    assert a["qtype"] == "work_brief" and a["time_limit_sec"] == 48 * 3600 and a["remaining_sec"] > 47 * 3600
    assert a["brief"]["goal"] == "新品种草" and a["process_required"] == ["最终提示词和参数", "迭代截图"]
    assert a["rubric"] and a["work"]["deliverables"][1]["name"] == "封面二" and a["work"]["items"] == []
    assert "checklist" not in str(a)
    # 同技能再開＝續做
    assert start(env).json()["attempt"]["id"] == a["id"]
    # 作品題進行中，可開其他技能的微驗證
    r2 = start(env, skill="B1-1")
    # B1-1 有選擇題、模擬題和夾具的假題，抽到哪種都行（2026-12-14 起有模擬題），只要不是續做上面的作品題
    assert r2.status_code == 200 and r2.json()["attempt"]["qtype"] != "work_brief" and r2.json()["attempt"]["id"] != a["id"]
    # 微驗證作答中 → 其他技能不可開
    assert start(env, skill="A1-3").status_code == 409
    # 作品題不能逐項作答
    assert client.post(f"/api/test/attempts/{a['id']}/items/1", json={"marks": []},
                       headers=env["h"]["u1"]).status_code == 400


# ---------------- 上傳、刪除、草稿 ----------------

def test_upload_rules(env, jpg, monkeypatch):
    aid = start(env).json()["attempt"]["id"]
    r = up(env, aid, jpg, "成品.jpg")
    assert r.status_code == 200
    item = r.json()["upload"]
    assert item["ftype"] == "jpg" and item["media"] == "image" and (item["width"], item["height"]) == (64, 48)
    assert item["url"].startswith("/api/test/upload/") and item["name"] == "成品.jpg"
    f = list((env["root"] / "uploads" / f"a{aid}").iterdir())
    assert len(f) == 1 and f[0].suffix == ".jpg" and "成品" not in f[0].name  # 不用原文件名落盤
    # 類型：可執行文件拒絕；PDF 不能當成品、可作過程文件；改擴展名騙不過
    assert up(env, aid, EXE, "a.exe", "process").status_code == 415
    assert up(env, aid, PDF, "a.pdf", "final").status_code == 415
    assert up(env, aid, PDF, "a.pdf", "process").status_code == 200
    assert up(env, aid, EXE, "a.png", "final").status_code == 415
    assert up(env, aid, b"", "a.txt", "process").status_code == 400  # 空文件
    # M10-6：只有文件頭的假圖不能當成品；超大像素（解壓炸彈）拒絕；被拒的不留文件
    assert up(env, aid, FAKE_PNG, "a.png", "final").status_code == 415
    assert up(env, aid, b"\xff\xd8\xff\xe0" + b"<html><script>alert(1)</script>", "a.jpg", "final").status_code == 415
    r = up(env, aid, BOMB_PNG, "big.png", "final")
    assert r.status_code == 413 and "12000" in r.json()["detail"]
    # 大小：txt 上限 1MB
    assert up(env, aid, b"a" * 1_000_001, "a.txt", "process").status_code == 413
    # 他人 404
    assert up(env, aid, PNG, who="u2").status_code == 404
    # 數量上限
    monkeypatch.setattr(uploads, "MAX_FILES", 3)
    assert up(env, aid, PNG).status_code == 200
    assert up(env, aid, PNG).status_code == 409
    lst = client.get(f"/api/test/attempts/{aid}/uploads", headers=env["h"]["u1"]).json()["work"]
    assert len(lst["items"]) == 3 and lst["limits"]["used_bytes"] == sum(i["size_bytes"] for i in lst["items"])
    assert len(list((env["root"] / "uploads" / f"a{aid}").iterdir())) == 3  # 被拒的不留文件


def test_total_cap_and_dir_cap(env, monkeypatch):
    aid = start(env).json()["attempt"]["id"]
    monkeypatch.setattr(uploads, "MAX_TOTAL_MB", 0.0005)  # 500 字節
    assert up(env, aid, PNG).status_code == 200  # 208 字節
    assert up(env, aid, PNG).status_code == 200
    r = up(env, aid, PNG)
    assert r.status_code == 413 and "合计" in r.json()["detail"]
    monkeypatch.setattr(uploads, "DIR_CAP_MB", 0)
    assert up(env, aid, PNG).status_code == 503


def test_draft_delete_and_view(env, jpg):
    aid = start(env).json()["attempt"]["id"]
    u1 = up(env, aid, jpg).json()["upload"]["id"]
    u2 = up(env, aid, PDF, "記錄.pdf", "process").json()["upload"]["id"]
    r = draft(env, aid, note="說明" * 5, links=["https://jimeng.example/x"], deliverables={"1": [u1, 99999]})
    assert r.status_code == 200 and r.json()["draft"]["deliverables"] == {"1": [u1]} and r.json()["draft"]["saved_at"]
    assert draft(env, aid, links=["javascript:alert(1)"]).status_code == 400
    assert draft(env, aid, who="u2").status_code == 404
    # M10-6（2026-12-04）越權補測：他人看不到上傳列表、不能代交卷
    assert client.get(f"/api/test/attempts/{aid}/uploads", headers=env["h"]["u2"]).status_code == 404
    assert client.post(f"/api/test/attempts/{aid}/submit-work", headers=env["h"]["u2"]).status_code == 404
    a = client.get(f"/api/test/attempts/{aid}", headers=env["h"]["u1"]).json()["attempt"]
    assert a["work"]["draft"]["note"] == "說明" * 5
    # 查看：簽名鏈接、正確 MIME、no-store；簽名錯 403
    url = a["work"]["items"][0]["url"]
    v = client.get(url)
    assert v.status_code == 200 and v.headers["content-type"] == "image/jpeg" and "no-store" in v.headers["cache-control"]
    assert client.get(url.replace("sig=", "sig=0")).status_code == 403
    # 刪除：文件消失、草稿對應移除、查看 410；他人不能刪
    assert client.delete(f"/api/test/attempts/{aid}/uploads/{u1}", headers=env["h"]["u2"]).status_code == 404
    r = client.delete(f"/api/test/attempts/{aid}/uploads/{u1}", headers=env["h"]["u1"])
    assert r.status_code == 200 and [i["id"] for i in r.json()["work"]["items"]] == [u2]
    assert r.json()["work"]["draft"]["deliverables"] == {"1": []}
    assert client.get(url).status_code == 410
    assert len(list((env["root"] / "uploads" / f"a{aid}").iterdir())) == 1


# ---------------- 交卷 ----------------

def test_submit_machine_check_fail(env, jpg):
    aid = start(env).json()["attempt"]["id"]
    u1 = up(env, aid, jpg).json()["upload"]["id"]
    r = client.post(f"/api/test/attempts/{aid}/submit-work", json={"note": "短", "deliverables": {"1": [u1]}},
                    headers=env["h"]["u1"])
    assert r.status_code == 200
    a = r.json()["attempt"]
    assert a["status"] == "submitted" and a["result"]["passed"] is False
    ok = {c["name"][:4]: c["ok"] for c in a["result"]["machine_check"]}
    assert ok["成品 1"] is True and ok["成品 2"] is False
    # 交卷後不可再傳、再改、再刪
    assert up(env, aid, PNG).status_code == 409
    assert draft(env, aid).status_code == 409
    assert client.delete(f"/api/test/attempts/{aid}/uploads/{u1}", headers=env["h"]["u1"]).status_code == 409


def test_submit_pending_ai(env, jpg):
    aid = start(env).json()["attempt"]["id"]
    u1 = up(env, aid, jpg).json()["upload"]["id"]
    u2 = up(env, aid, PNG, "b.png").json()["upload"]["id"]
    body = {"note": "先用題內生成試了 3 版，再按簡報調整構圖和主色，最後選了留白更多的兩張。",
            "record": "提示詞：清新茶杯，淺綠主色，上方留白三分之一，無人物；種子 1234", "deliverables": {"1": [u1], "2": [u2]}}
    r = client.post(f"/api/test/attempts/{aid}/submit-work", json=body, headers=env["h"]["u1"])
    a = r.json()["attempt"]
    # M4-6：作品題交卷＝等待評審（考生端不顯示 AI 評分狀態）
    assert a["result"]["passed"] is None and a["result"]["pending_review"] is True and a["result"]["pending_ai"] is False
    assert a["result"]["review_due_at"] and "72 小时" in a["result"]["reason"]
    assert all(c["ok"] for c in a["result"]["machine_check"]) and set(a["result"]["files"]) == {u1, u2}
    # 上次結果＝待評分
    d = client.get("/api/skills/A1-1?script=hans", headers=env["h"]["u1"]).json()
    assert d["test"]["last_attempt"]["passed"] is None


def _gen(env, aid, jpg, status="done", who="u1"):
    """插入一條本題的題內生成記錄（已完成時寫入加水印後文件），返回 id。"""
    with get_engine().begin() as c:
        uid = c.execute(select(TestAttempt.user_id).where(TestAttempt.id == aid)).scalar_one()
        gid = c.execute(TestGeneration.__table__.insert().values(
            attempt_id=aid, user_id=uid, kind="image", status=status, prompt="清新茶杯，淺綠主色")
            .returning(TestGeneration.id)).scalar_one()
        if status == "done":
            rel = f"testgen/u{uid}/a{aid}/g{gid}.jpg"
            (env["root"] / rel).parent.mkdir(parents=True, exist_ok=True)
            (env["root"] / rel).write_bytes(jpg)
            c.execute(update(TestGeneration).where(TestGeneration.id == gid).values(file_rel=rel, width=64, height=48))
    return gid


def test_from_generation_and_gen_as_process(env, jpg):
    """M4-3c：題內生成存為成品（只限本人本題已完成的、不可重複）；有已完成的題內生成即算過程證據。"""
    aid = start(env).json()["attempt"]["id"]
    g1 = _gen(env, aid, jpg)
    g2 = _gen(env, aid, jpg, status="queued")
    fg = lambda gid, who="u1": client.post(f"/api/test/attempts/{aid}/uploads/from-gen", json={"gen_id": gid},  # noqa: E731
                                           headers=env["h"][who])
    r = fg(g1)
    assert r.status_code == 200, r.text
    it = r.json()["upload"]
    assert it["role"] == "final" and it["media"] == "image" and it["name"] == f"题内生成-{g1}.jpg" and it["width"] == 64
    assert fg(g1).status_code == 409  # 重複
    assert fg(g2).status_code == 409  # 未完成
    assert fg(g1, "u2").status_code == 404  # 他人
    assert fg(999999999).status_code == 404
    u2 = up(env, aid, PNG, "b.png").json()["upload"]["id"]
    # 沒有過程文件、生成記錄文字為空，但有已完成的題內生成 → 過程證據 ✓
    body = {"note": "用題內生成試了幾版，選了留白更多、主色更清新的一張作為封面一。", "record": "",
            "deliverables": {"1": [it["id"]], "2": [u2]}}
    a = client.post(f"/api/test/attempts/{aid}/submit-work", json=body, headers=env["h"]["u1"]).json()["attempt"]
    assert a["result"]["pending_review"] is True, a["result"]
    assert fg(g1).status_code == 409  # 交卷後不可再存


def test_expire_and_cleanup(env, jpg):
    aid = start(env).json()["attempt"]["id"]
    up(env, aid, jpg)
    with get_engine().begin() as c:  # 模擬 48 小時已過
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(
            deadline_at=att.now() - timedelta(seconds=att.GRACE_SEC + 1)))
    assert up(env, aid, PNG).status_code == 410
    with get_engine().begin() as c:
        assert uploads.cleanup(c, env["root"]) == {"deleted": 0}  # 剛作廢，未滿 7 天
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(finished_at=att.now() - timedelta(days=8)))
        assert uploads.cleanup(c, env["root"]) == {"deleted": 1}
        assert c.execute(select(TestUpload.deleted_at).where(TestUpload.attempt_id == aid)).scalar_one() is not None
    assert not (env["root"] / "uploads" / f"a{aid}").exists()


# ---------------- M19-11 AI 工具經 MCP 交作品 ----------------

def _mcp(env, who="u1"):
    tok = client.post("/api/mcp/manual", headers=env["h"][who]).json()["token"]

    def tool(fn, /, **args):
        r = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": fn, "arguments": args}},
                        headers={"Authorization": f"Bearer {tok}"}).json()["result"]
        t = r["content"][0]["text"]
        return (json.loads(t) if t.startswith("{") else t), r["isError"]
    return tool


def _put(url, data):
    return client.put(url[url.index("/api/"):], content=data)


def test_mcp_work_flow(env):
    """讀簡報 → 逐項上傳 → 交一版（不動用戶草稿）→ 用戶採用 → 交卷。"""
    aid, tool = start(env).json()["attempt"]["id"], _mcp(env)
    t, bad = tool("get_task")
    assert not bad and t["type"] == "48 小时作品" and [d["no"] for d in t["deliverables"]] == [1, 2] and t["brief"]["must_not"] == ["人物"]
    assert "为茶饮品牌" in t["request"] and t["time_left_min"] > 2800
    for no in (None, 3, -1, True, "1"):
        assert tool("get_upload_url", name="a.png", deliverable=no)[1]
    draft(env, aid, note="我自己寫的說明")
    ids = []
    for no in (1, 2):
        u, bad = tool("get_upload_url", name=f"封面{no}.png", deliverable=no)
        assert not bad
        assert _put(u["url"], PDF).status_code == 415               # 類型不對不佔用地址
        r = _put(u["url"], PNG)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
        assert _put(u["url"], PNG).status_code == 409               # 只能用一次
    u, _ = tool("get_upload_url", name="过程.txt", deliverable=0)
    assert _put(u["url"], "第一版太暗".encode()).status_code == 201
    msg, bad = tool("submit_result", result={"note": "短", "record": ""}, note="先看看")
    assert not bad and "第 1 版" in msg and "制作说明不到" in msg and "还没有文件" not in msg and "过程" not in msg
    msg, bad = tool("submit_result", result={"note": "用提示詞出了四張，挑兩張改好，文字自己排。" * 2, "record": "改了三版", "links": ["https://a.cn/x"]})
    assert not bad and "第 2 版" in msg and "还缺" not in msg
    w = client.get(f"/api/test/attempts/{aid}/uploads?script=hans", headers=env["h"]["u1"]).json()["work"]
    assert w["draft"]["note"] == "我自己寫的說明" and w["draft"]["deliverables"] == {}      # 沒採用前不動草稿
    ai = w["draft_ai"]
    assert ai["n"] == 2 and ai["deliverables"] == {"1": [ids[0]], "2": [ids[1]]} and "提示詞" in ai["note"]     # 原文不轉換
    assert tool("get_task")[0]["versions_submitted"] == 2
    assert len(list(env["root"].rglob("*.png"))) == 2 and client.get(w["items"][0]["url"]).content == PNG
    assert draft(env, aid, note=ai["note"], record=ai["record"], deliverables=ai["deliverables"], ai_n=2).json()["draft"]["ai_n"] == 2
    w = client.get(f"/api/test/attempts/{aid}/uploads", headers=env["h"]["u1"]).json()["work"]
    assert w["draft_ai"]["n"] == 2                                 # 存草稿不會沖掉 AI 交的內容
    r = client.post(f"/api/test/attempts/{aid}/submit-work", headers=env["h"]["u1"]).json()["attempt"]
    assert r["status"] == "submitted" and r["result"]["passed"] is None
    assert tool("get_task")[1] and tool("submit_result", result={"note": "x"})[1]       # 交卷後領不到


def test_mcp_work_guard(env):
    """格式、別人的文件、交卷後的舊地址、刪掉的文件。"""
    aid, tool = start(env).json()["attempt"]["id"], _mcp(env)
    assert _mcp(env, "u2")("get_task")[1]                          # 別人看不到
    for res in ("x", {"note": 1}, {"links": "https://a"}, {"links": ["ftp://a"]}, {"files": [1]}, {"files": {"1": [999999]}}, {"files": {"9": []}}, {"note": "x" * (uploads.NOTE_MAX + 1)}):
        assert tool("submit_result", result=res)[1], res
    assert tool("read_file", name="a")[1]
    u, _ = tool("get_upload_url", name="a.png", deliverable=1)
    late, _ = tool("get_upload_url", name="b.png", deliverable=1)
    fid = _put(u["url"], PNG).json()["id"]
    t = u["url"].rsplit("/", 1)[1]
    assert client.put("/api/mcp/upload/" + t.replace(f"w{aid}x1", f"w{aid}x2"), content=PNG).status_code == 403     # 改憑證無效
    assert client.delete(f"/api/test/attempts/{aid}/uploads/{fid}", headers=env["h"]["u1"]).status_code == 200
    assert "第 1 项" in tool("submit_result", result={"note": "y" * 30, "record": "z" * 30})[0]
    client.post(f"/api/test/attempts/{aid}/submit-work", headers=env["h"]["u1"])
    assert _put(late["url"], PNG).status_code == 409


def test_no_video_for_software():
    """純軟件的作品題不要錄像；其他題不變。"""
    c = {"stem": "交操作錄像、流程圖", "deliverables": [{"name": "操作錄像", "media": "video", "spec": "x"}, {"name": "流程圖", "media": "image", "spec": "y"}]}
    for s in uploads.NO_VIDEO:
        n = uploads.brief_content(s, c)
        assert [d["media"] for d in n["deliverables"]] == ["image", "image"] and "錄像" not in json.dumps(n, ensure_ascii=False)
    assert c["deliverables"][0]["media"] == "video" and uploads.brief_content("C1-5", c) is c
