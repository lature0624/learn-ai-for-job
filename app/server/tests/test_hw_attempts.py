# 用途：M11-6（c）H3 規格題接入作答流程測試（2026-12-06）：種子建題（pending、冪等）、開關關不下發、作答視圖（本次規格題面、
#       不含 seed）、上傳校驗與覆蓋、交卷入隊 → worker 真實判 STEP（gmsh）、只能交 1 次、沒上傳直接未通過、PCB 初始工程下載、
#       worker 中斷恢復、過期文件清理、注銷刪目錄。
#       用真實 PostgreSQL；模板 TEST-m116-*、號碼 +86 199 0000 36xx，結束時清理。需要 bwrap 與 gmsh。
from __future__ import annotations

import io
import shutil
import subprocess
import sys
import textwrap
import zipfile
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import attempts as att
from pathpilot import auth, hw_attempts, main
from pathpilot.config import get_settings
from pathpilot.db import get_engine
from pathpilot.hwcheck import cad
from pathpilot.models import Question, QuestionTemplate, SmsCode, TestAttempt, User

pytestmark = pytest.mark.skipif(not shutil.which("bwrap"), reason="需要 bwrap")

client = TestClient(main.app)
PHONES = {"u1": ("19900003601", "+8619900003601"), "u2": ("19900003602", "+8619900003602")}
PREFIX = "TEST-m116-HW"
SKILL = "A1-3"  # 測試借用現有技能（路線 C 技能未建）
GEN = textwrap.dedent("""
    import sys, gmsh
    L, W, T, d, e, D = map(float, sys.argv[2:8])
    gmsh.initialize(["-noenv"], readConfigFiles=False); gmsh.option.setNumber("General.Terminal", 0)
    o = gmsh.model.occ
    plate = o.addBox(0, 0, 0, L, W, T)
    tools = [o.addCylinder(x, y, -1, 0, 0, T+2, dd/2)
             for x, y, dd in [(e, e, d), (L-e, e, d), (e, W-e, d), (L-e, W-e, d), (L/2, W/2, D)]]
    o.cut([(3, plate)], [(3, t) for t in tools])
    o.synchronize(); gmsh.write(sys.argv[1]); gmsh.finalize()
""")


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m116")))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m116%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m116%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m116%")))


def _seed(tasks):
    with get_engine().begin() as c:
        qids = hw_attempts.seed_questions(c, SKILL, actor="test", prefix=PREFIX, tasks=tasks)
        c.execute(update(Question).where(Question.id.in_(qids)).values(status="approved"))
    return qids


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """開關打開、媒體目錄指向臨時目錄、2 個登錄用戶；題目由各測試按需建。"""
    _cleanup()
    monkeypatch.setattr(main, "TEST_QUOTA", None)
    st = get_settings().model_copy(update={"TEST_HWFILE_OPEN": True})
    monkeypatch.setattr(att, "get_settings", lambda: st)
    monkeypatch.setattr(hw_attempts, "media_root", lambda: tmp_path / "media")
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    toks, uids = {}, {}
    for key, (p, e) in PHONES.items():
        h = {"CF-Connecting-IP": "test-m116"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=h).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m116-{key}",
                                                 "agree_terms": True, "agree_xborder": True}, headers=h)
        toks[key] = {"Authorization": f"Bearer {r.json()['token']}"}
    with get_engine().connect() as c:
        for key, (_, e) in PHONES.items():
            uids[key] = c.execute(select(User.id).where(User.phone == e)).scalar_one()
    yield {"h": toks, "uid": uids, "tmp": tmp_path}
    _cleanup()


def _start(h):
    r = client.post("/api/test/start", json={"skill_code": SKILL}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["attempt"]


def _step_for(aid, tmp_path) -> bytes:
    s = cad.plate_spec(hw_attempts.attempt_seed(aid))
    gen, out = tmp_path / "gen.py", tmp_path / f"a{aid}.step"
    gen.write_text(GEN)
    subprocess.run([sys.executable, str(gen), str(out), *map(str, (s.L, s.W, s.T, s.d, s.e, s.D))],
                   check=True, capture_output=True)
    return out.read_bytes()


def _upload(aid, h, data, name="part.step"):
    return client.put(f"/api/test/attempts/{aid}/hw-file", files={"file": (name, data, "application/octet-stream")},
                      headers=h)


def test_seed_idempotent_pending():
    _cleanup()
    try:
        with get_engine().begin() as c:
            a = hw_attempts.seed_questions(c, SKILL, prefix=PREFIX)
            b = hw_attempts.seed_questions(c, SKILL, prefix=PREFIX)
            assert a == b and len(a) == 2
            assert set(c.execute(select(Question.status).where(Question.id.in_(a))).scalars()) == {"pending"}
            with pytest.raises(ValueError):
                hw_attempts.seed_questions(c, "ZZ-404", prefix=PREFIX)
    finally:
        _cleanup()


def test_closed_flag_not_served(env, monkeypatch):
    qids = _seed(None)
    monkeypatch.setattr(att, "get_settings", lambda: get_settings())  # 開關關
    with get_engine().connect() as c:
        assert not set(qids) & set(att.candidate_questions(c, 0, SKILL))


@pytest.mark.skipif(not cad.MEASURE.exists(), reason="缺量測腳本")
def test_cad_upload_submit_worker_pass(env):
    _seed(["cad_mount_plate"])
    h, tmp = env["h"]["u1"], env["tmp"]
    a = _start(h)
    hw = a["hwfile"]
    assert a["qtype"] == "hwfile" and hw["family"] == "cad" and hw["file"] is None and hw["starter"] is False
    s = cad.plate_spec(hw_attempts.attempt_seed(a["id"]))
    assert f"**{s.L:g}**" in hw["statement"] and "seed" not in str(hw).lower()
    aid = a["id"]
    # 校驗：不是 STEP 拒收；他人不可上傳
    assert _upload(aid, h, b"hello").status_code == 400
    good = _step_for(aid, tmp)
    assert _upload(aid, env["h"]["u2"], good).status_code == 404
    # 先傳一個錯的再覆蓋成對的
    assert _upload(aid, h, b"ISO-10303-21;\nEND-ISO-10303-21;\n").status_code == 200
    r = _upload(aid, h, good, "../../我的底板.step")
    assert r.status_code == 200, r.text
    f = r.json()["attempt"]["hwfile"]["file"]
    assert f["size"] == len(good) and "/" not in f["name"]
    p = hw_attempts._file_path(env["uid"]["u1"], aid, "cad")
    assert p.read_bytes() == good and (p.stat().st_mode & 0o777) == 0o600
    # 交卷入隊
    r = client.post(f"/api/test/attempts/{aid}/hw-submit", headers=h)
    assert r.status_code == 200 and r.json()["attempt"]["status"] == "grading"
    assert client.post(f"/api/test/attempts/{aid}/hw-submit", headers=h).status_code == 409
    assert _upload(aid, h, good).status_code == 409
    # worker 判分（真實 gmsh 沙箱）
    assert hw_attempts.worker(get_engine(), once=True) >= 1
    res = client.get(f"/api/test/attempts/{aid}", headers=h).json()["attempt"]["result"]
    assert res["passed"] is True and res["passed_checks"] == res["n_checks"] > 0, res


def test_cad_wrong_file_fails(env, monkeypatch):
    _seed(["cad_mount_plate"])
    h = env["h"]["u1"]
    a = _start(h)
    # 判分器替換：只驗證流程與結果結構
    monkeypatch.setattr(hw_attempts, "_grade_file", lambda t, f, d, s: {
        "passed": False, "error": "", "measured": {}, "checks": [{"key": "size", "ok": False, "msg": "外形尺寸不符"},
                                                                 {"key": "solids", "ok": True, "msg": ""}]})
    # 前端 uni.uploadFile 只能 POST：同一接口的 POST 別名也要能上傳
    r = client.post(f"/api/test/attempts/{a['id']}/hw-file", headers=h,
                    files={"file": ("p.step", b"ISO-10303-21;\nEND-ISO-10303-21;\n", "application/octet-stream")})
    assert r.status_code == 200 and r.json()["attempt"]["hwfile"]["file"]["name"] == "p.step"
    r = client.post(f"/api/test/attempts/{a['id']}/finish", headers=h)  # finish 等同交卷
    assert r.json()["attempt"]["status"] == "grading"
    hw_attempts.worker(get_engine(), once=True)
    res = client.get(f"/api/test/attempts/{a['id']}", headers=h).json()["attempt"]["result"]
    assert res["passed"] is False and res["passed_checks"] == 1 and res["checks"][0]["msg"] == "外形尺寸不符"


def test_submit_without_file_fails(env):
    _seed(["cad_mount_plate"])
    h = env["h"]["u1"]
    a = _start(h)
    r = client.post(f"/api/test/attempts/{a['id']}/hw-submit", headers=h)
    at = r.json()["attempt"]
    assert at["status"] == "submitted" and at["result"]["passed"] is False and "没有上传" in at["result"]["reason"]


def test_pcb_starter_download(env, monkeypatch, tmp_path):
    _seed(["pcb_led_power"])
    h = env["h"]["u1"]
    a = _start(h)
    assert a["hwfile"]["family"] == "pcb" and a["hwfile"]["starter"] is True
    board = tmp_path / "starter" / "board.kicad_pcb"
    monkeypatch.setattr(hw_attempts, "STARTER_BOARD", board)
    assert client.get(f"/api/test/attempts/{a['id']}/hw-starter", headers=h).status_code == 503  # 未生成
    board.parent.mkdir(parents=True)
    board.write_text("(kicad_pcb (version 20240108))\n")
    r = client.get(f"/api/test/attempts/{a['id']}/hw-starter", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    from pathpilot.hwcheck import pcb
    s = pcb.pcb_spec(hw_attempts.attempt_seed(a["id"]))
    assert f"{s.P:g}mm" in z.read("board/board.kicad_dru").decode()
    assert client.get(f"/api/test/attempts/{a['id']}/hw-starter", headers=env["h"]["u2"]).status_code == 404
    assert _upload(a["id"], h, b"ISO-10303-21;", "x.step").status_code == 400  # PCB 題不收 STEP


def test_recover_and_cleanup_and_account(env):
    _seed(["cad_mount_plate"])
    h, uid = env["h"]["u1"], env["uid"]["u1"]
    a = _start(h)
    _upload(a["id"], h, b"ISO-10303-21;\nEND-ISO-10303-21;\n")
    client.post(f"/api/test/attempts/{a['id']}/hw-submit", headers=h)
    old = (att.now() - timedelta(seconds=hw_attempts.RECOVER_SEC + 60)).isoformat()
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == a["id"])
                  .values(answers=hw_attempts._merge({"grading_at": old})))
    assert client.get(f"/api/test/attempts/{a['id']}", headers=h).json()["attempt"]["status"] == "active"
    # 已結束超過保存期 → 清理
    p = hw_attempts._file_path(uid, a["id"], "cad")
    assert p.exists()
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == a["id"]).values(
            status="submitted", finished_at=att.now() - timedelta(days=hw_attempts.FILE_KEEP_DAYS + 1)))
        assert hw_attempts.cleanup_files(c) == 1
    assert not p.exists()
    assert hw_attempts.remove_user_dir(uid) is True and not hw_attempts.user_dir(uid).exists()


# ---------------- M11-6 純 AI 基線（hwfile） ----------------

GOOD_SCRIPT = textwrap.dedent("""
    import gmsh
    L, W, T, d, e, D = {L}, {W}, {T}, {d}, {e}, {D}
    gmsh.initialize(["-noenv"], readConfigFiles=False); gmsh.option.setNumber("General.Terminal", 0)
    o = gmsh.model.occ
    plate = o.addBox(0, 0, 0, L, W, T)
    tools = [o.addCylinder(x, y, -1, 0, 0, T+2, dd/2)
             for x, y, dd in [(e, e, d), (L-e, e, d), (e, W-e, d), (L-e, W-e, d), (L/2, W/2, D)]]
    o.cut([(3, plate)], [(3, t) for t in tools])
    o.synchronize(); gmsh.write("/w/out.step"); gmsh.finalize()
""")


def test_aigen_sandbox_isolated():
    from pathpilot.hwcheck import aigen
    # 腳本看不到項目密鑰和數據（只綁了 venv），也不能聯網
    probe = ("import os\nps=['./.secrets','./app/server/.env','./data']\n"
             "open('/w/out.step','w').write(str(any(os.path.exists(p) for p in ps)))\n")
    data, err = aigen.run_script("cad", probe)
    assert err == "" and data == b"False"
    data, err = aigen.run_script("cad", "import socket\nsocket.create_connection(('1.1.1.1', 80), timeout=3)\n")
    assert data == b"" and "out.step" in err
    data, err = aigen.run_script("cad", "raise SystemExit(3)")
    assert data == b"" and "退出码 3" in err


def test_baseline_hwfile_cad(env, monkeypatch):
    from pathpilot import baseline

    qid = _seed(["cad_mount_plate"])[0]
    s = cad.plate_spec(baseline.hw_seed(qid))
    good = GOOD_SCRIPT.format(L=s.L, W=s.W, T=s.T, d=s.d, e=s.e, D=s.D)
    prompts = []

    def fake_llm(system, user):
        prompts.append(user)
        n = len(prompts)
        if n == 1:
            return {"script": "raise RuntimeError('boom')"}, 50, "fake-ds"   # 第 1 次：首輪腳本出錯
        if n == 2:
            return {"file": "ISO-10303-21;\nEND-ISO-10303-21;\n"}, 50, "fake-ds"  # 修改輪：空 STEP
        if n in (3, 4):
            raise RuntimeError("timeout")  # 第 2 次作答：連續 2 次調用失敗 → 整次作廢
        return {"script": good}, 50, "fake-ds"

    monkeypatch.setattr(baseline, "HW_LLM", fake_llm)
    monkeypatch.setattr(baseline.budget, "check", lambda c, p: {})
    # 不設基線前不下發（conftest 關了上線閘，這裡臨時打開）
    monkeypatch.setattr(baseline, "REQUIRE_BASELINE", True)
    with get_engine().connect() as c:
        assert not set([qid]) & set(att.candidate_questions(c, 0, SKILL))
    monkeypatch.setattr(baseline, "REQUIRE_BASELINE", False)
    nb = baseline.run_question(get_engine(), qid, actor="test")
    assert "error" in nb and nb["tries"] == 1 and "best" not in nb
    assert "boom" in prompts[1] and f"{s.L:g}" in prompts[0] and "/w/out.step" in prompts[0]
    prompts.clear()
    prompts.extend(["x"] * 4)  # 之後每次調用都給正確腳本
    nb = baseline.run_question(get_engine(), qid, actor="test")
    assert len(nb["runs"]) == 3 and nb["best"] == 1.0 and nb["practice"] is True and nb["line"] == 1.0
    assert nb["runs"][0]["via"] == "script" and nb["runs"][0]["rounds"] == 1
    with get_engine().connect() as c:
        assert c.execute(select(Question.practice_only).where(Question.id == qid)).scalar_one() is True
        assert qid in list(c.execute(select(Question.id).where(baseline.eligible_cond(), Question.id == qid)).scalars())


def test_baseline_hwfile_weak_ai_keeps_question(env, monkeypatch):
    from pathpilot import baseline

    qid = _seed(["cad_mount_plate"])[0]
    s = cad.plate_spec(baseline.hw_seed(qid))
    wrong = GOOD_SCRIPT.format(L=s.L, W=s.W, T=s.T, d=s.d, e=s.e, D=s.D + 2)  # 中心孔做錯
    calls = []
    monkeypatch.setattr(baseline, "HW_LLM", lambda system, user: calls.append(user) or ({"script": wrong}, 10, "fake"))
    monkeypatch.setattr(baseline.budget, "check", lambda c, p: {})
    nb = baseline.run_question(get_engine(), qid, actor="test", runs=1)
    r = nb["runs"][0]
    assert r["rounds"] == 2 and len(calls) == 2 and "hole_dia" in calls[1]  # 有 1 輪按反饋修改
    assert 0 < nb["best"] < 1 and nb["practice"] is False and nb["line"] == 1.0
    assert set(r["failed"]) >= {"volume", "hole_dia"}
    with get_engine().connect() as c:
        assert c.execute(select(Question.practice_only).where(Question.id == qid)).scalar_one() is False


def test_baseline_hwfile_pcb_script(env, monkeypatch, tmp_path):
    from pathpilot import baseline
    from pathpilot.hwcheck import pcb

    if not pcb.kicad_available():
        pytest.skip("需要 KiCad 9")
    monkeypatch.setattr(hw_attempts, "STARTER_BOARD", tmp_path / "starter" / "board.kicad_pcb")
    qid = _seed(["pcb_led_power"])[0]
    users = []
    keep = "import pcbnew\nb = pcbnew.LoadBoard('/w/board.kicad_pcb')\nb.Save('/w/out.kicad_pcb')\n"
    monkeypatch.setattr(baseline, "HW_LLM", lambda system, user: users.append(user) or ({"script": keep}, 10, "fake"))
    monkeypatch.setattr(baseline.budget, "check", lambda c, p: {})
    nb = baseline.run_question(get_engine(), qid, actor="test", runs=1)
    r = nb["runs"][0]
    assert "(kicad_pcb" in users[0] and "J1" in users[0]  # 首輪附初始板全文
    assert r["n_checks"] > 0 and "outline" in r["failed"] and nb["practice"] is False
