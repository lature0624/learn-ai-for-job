# 用途：M4-1 題內生成測試（2026-12-01）：額度口徑（題型／作品題／每月）、切題判斷（不切題記錄不計額度、
#       判斷服務失敗 503）、只在作答中可用、同時只能 1 個進行中、後台生成（假生成器）→ 水印落盤 → 記賬、
#       生成失敗不計額度、交卷後排隊的生成取消、簽名鏈接（他人 404、簽名錯 403、no-store）、7 天清理和卡住記失敗、
#       ffmpeg 水印實測（圖片、視頻）。不調用真實模型；用真實 PostgreSQL，測試模板 TEST-m41-*、號碼 +86 199 0000 41xx。
from __future__ import annotations

import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from pathpilot import attempts as att
from pathpilot import auth, budget, main, testgen
from pathpilot.db import get_engine
from pathpilot.models import (GenUsage, Question, QuestionTemplate, SmsCode, TestAttempt, TestGeneration, User)

client = TestClient(main.app)
PHONES = {"u1": ("19900004101", "+8619900004101"), "u2": ("19900004102", "+8619900004102")}
TPL = "TEST-m41-prompt"


def _ffmpeg(args: list[str], out: Path) -> bytes:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args, str(out)], check=True, capture_output=True, timeout=60)
    return out.read_bytes()


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    """真實的小圖片和 1 秒小視頻（給假生成器返回）。"""
    d = tmp_path_factory.mktemp("m41samples")
    img = _ffmpeg(["-f", "lavfi", "-i", "color=c=steelblue:s=320x320", "-frames:v", "1"], d / "s.jpg")
    vid = _ffmpeg(["-f", "lavfi", "-i", "testsrc=s=320x180:d=1:r=10", "-pix_fmt", "yuv420p"], d / "s.mp4")
    return {"image": img, "video": vid}


def _cleanup():
    with Session(get_engine()) as s:
        s.execute(delete(SmsCode).where((SmsCode.phone.in_([e for _, e in PHONES.values()])) | (SmsCode.ip == "test-m41")))
        uids = select(User.id).where(User.phone.in_([e for _, e in PHONES.values()]))
        s.execute(delete(GenUsage).where(GenUsage.user_id.in_(uids)))
        s.execute(delete(User).where(User.phone.in_([e for _, e in PHONES.values()])))  # 答題、生成記錄級聯刪除
        s.commit()
    with get_engine().begin() as c:
        ids = select(Question.id).where(Question.template_code.like("TEST-m41%"))
        c.execute(delete(TestAttempt).where(TestAttempt.question_id.in_(ids)))
        c.execute(delete(Question).where(Question.template_code.like("TEST-m41%")))
        c.execute(delete(QuestionTemplate).where(QuestionTemplate.code.like("TEST-m41%")))


def _uid(phone_e164):
    with get_engine().connect() as c:
        return c.execute(select(User.id).where(User.phone == phone_e164)).scalar_one()


def new_attempt(qid, uid, kind="micro", qtype="prompt_gen", status="active", age_sec=0):
    """直接建一條答題記錄（寫提示詞題尚未開放開題）。"""
    t = att.now() - timedelta(seconds=age_sec)
    with get_engine().begin() as c:
        return c.execute(TestAttempt.__table__.insert().values(
            user_id=uid, question_id=qid, skill_code="A1-1", kind=kind, qtype=qtype, status=status,
            time_limit_sec=600, started_at=t, deadline_at=t + timedelta(seconds=600), n_items=0, current_item=1,
            answers={}).returning(TestAttempt.id)).scalar_one()


@pytest.fixture()
def env(monkeypatch, tmp_path, samples):
    """1 道寫提示詞題、2 個登錄用戶、u1 一條作答中記錄；假切題判斷（含 OFF 即不切題）和假生成器。"""
    _cleanup()
    monkeypatch.setattr(main, "MEDIA_ROOT", tmp_path)
    judged = []

    def judge(ctx, kind, prompt):
        judged.append((ctx, kind, prompt))
        if "DOWN" in prompt:
            raise RuntimeError("判斷服務不可用")
        return {"relevant": "OFF" not in prompt, "reason": "与题目无关" if "OFF" in prompt else "切题"}

    monkeypatch.setattr(testgen, "deepseek_judge", judge)
    calls = []

    def gen(kind, prompt):
        calls.append((kind, prompt))
        if "BOOM" in prompt:
            raise RuntimeError("模擬失敗")
        return {"data": samples[kind], "ext": "jpg" if kind == "image" else "mp4", "model": "fake",
                "tokens": 0 if kind == "image" else 1000, "task_id": ""}

    ran = []

    def run(engine, gid):
        ran.append(gid)
        return testgen.run_generation(engine, gid, gen=gen, media_root=tmp_path)

    monkeypatch.setattr(main, "TESTGEN_RUN", run)
    with get_engine().begin() as c:
        c.execute(QuestionTemplate.__table__.insert().values(
            code=TPL, skill_code="A1-1", kind="micro", qtype="prompt_gen", title="寫提示詞測試", time_limit_sec=600,
            variables={}, gen_instructions="t", needs_media=False, active=True))
        qid = c.execute(Question.__table__.insert().values(
            template_code=TPL, skill_code="A1-1", kind="micro", qtype="prompt_gen", variables={}, combo_key="m41",
            content={"stem": "為茶飲品牌做社交媒體封面", "brief": {"brand": "清新茶飲", "audience": "大學生",
                                                           "must_have": ["茶杯"], "must_not": ["人物"]},
                     "checklist": ["秘密檢查點A", "b", "c"]},
            status="approved", media_status="none", gen_model="fake").returning(Question.id)).scalar_one()
    sent: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_sms", lambda phone, code: sent.__setitem__(phone, code))
    toks = {}
    for key, (p, e) in PHONES.items():
        h = {"CF-Connecting-IP": "test-m41"}
        assert client.post("/api/auth/sms/send", json={"phone": p}, headers=h).status_code == 200
        r = client.post("/api/auth/login", json={"phone": p, "code": sent[e], "device_id": f"dev-m41-{key}", "agree_terms": True, "agree_xborder": True}, headers=h)
        toks[key] = {"Authorization": f"Bearer {r.json()['token']}"}
    uid = _uid(PHONES["u1"][1])
    aid = new_attempt(qid, uid)
    yield {"qid": qid, "uid": uid, "aid": aid, "h": toks, "root": tmp_path, "calls": calls, "judged": judged, "ran": ran}
    _cleanup()


def req(env, kind="image", prompt="清新茶杯，留白", aid=None, who="u1"):
    return client.post(f"/api/test/attempts/{aid or env['aid']}/generations", json={"kind": kind, "prompt": prompt},
                       headers=env["h"][who])


def gens(env, aid=None, who="u1"):
    return client.get(f"/api/test/attempts/{aid or env['aid']}/generations?script=hans", headers=env["h"][who])


def add_done(aid, uid, n, kind="image", age_days=0):
    with get_engine().begin() as c:
        for _ in range(n):
            c.execute(TestGeneration.__table__.insert().values(
                attempt_id=aid, user_id=uid, kind=kind, prompt="x", status="done",
                created_at=att.now() - timedelta(days=age_days)))


# ---------------- 純函數 ----------------

def test_limits_and_month():
    assert testgen.limits_for({"kind": "micro", "qtype": "find_errors"}) == {"image": 0, "video": 0}
    assert testgen.limits_for({"kind": "micro", "qtype": "prompt_gen"}) == {"image": 4, "video": 0}
    assert testgen.limits_for({"kind": "work", "qtype": "anything"}) == {"image": 8, "video": 4}
    assert testgen.MONTHLY == {"image": 40, "video": 12}
    from datetime import datetime, timezone
    t = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)  # 北京時間 12 月 1 日 01:00
    assert testgen.month_start(t).month == 12 and testgen.next_month_start(t).month == 1
    assert testgen.next_month_start(t).year == 2027


def test_watermark_real(tmp_path, samples):
    for kind, ext in (("image", "jpg"), ("video", "mp4")):
        src = tmp_path / f"in.{ext}"
        src.write_bytes(samples[kind])
        dst = tmp_path / f"out.{ext}"
        testgen.watermark(src, dst, kind)
        assert dst.is_file() and dst.read_bytes() != samples[kind]
        from pathpilot import mediagen
        w, h, dur = mediagen.probe(dst)
        assert (w, h) == ((320, 320) if kind == "image" else (320, 180))
        if kind == "video":
            assert dur > 0.5


# ---------------- 接口流程 ----------------

def test_need_login(env):
    assert client.get(f"/api/test/attempts/{env['aid']}/generations").status_code == 401


def test_full_image_flow(env):
    r = req(env)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["request"]["status"] == "queued" and env["ran"] == [d["request"]["id"]]
    # 切題判斷只看題幹和簡報，不給評分檢查點
    ctx = env["judged"][0][0]
    assert "茶飲" in ctx and "秘密檢查點" not in ctx
    g = gens(env).json()["generations"]
    assert g["open"] and g["usage"]["attempt"]["image"] == {"used": 1, "limit": 4}
    assert g["usage"]["attempt"]["video"]["limit"] == 0 and g["usage"]["month"]["image"]["used"] == 1
    it = g["items"][0]
    assert it["status"] == "done" and it["width"] == 320 and it["url"].startswith(f"/api/test/gen/{it['id']}/file?")
    # 文件：加過水印（與原樣不同）、no-store
    f = client.get(it["url"])
    assert f.status_code == 200 and f.headers["cache-control"].startswith("no-store")
    assert "attachment" not in f.headers.get("content-disposition", "")
    with get_engine().connect() as c:
        rel = c.execute(select(TestGeneration.file_rel).where(TestGeneration.id == it["id"])).scalar_one()
        u = c.execute(select(GenUsage.__table__).where(GenUsage.ref == f"a{env['aid']}#g{it['id']}")).one()
    assert rel.startswith(f"testgen/u{env['uid']}/") and (env["root"] / rel).is_file()
    assert u.purpose == "test" and u.ok and u.user_id == env["uid"] and u.units == 1
    # 原圖不落盤：目錄裡只有加水印後的一個文件
    assert len([p for p in (env["root"] / "testgen").rglob("*") if p.is_file()]) == 1
    # 簽名錯 403；他人看不到本題記錄 404
    assert client.get(it["url"].replace("sig=", "sig=0")).status_code == 403
    assert gens(env, who="u2").status_code == 404
    assert req(env, who="u2").status_code == 404


def test_reject_offtopic_and_judge_down(env):
    r = req(env, prompt="OFF 給我畫個明星")
    assert r.status_code == 200 and r.json()["request"]["status"] == "rejected"
    assert r.json()["request"]["reason"] == "与题目无关" and env["calls"] == [] and env["ran"] == []
    g = gens(env).json()["generations"]
    assert g["items"][0]["status"] == "rejected" and g["usage"]["attempt"]["image"]["used"] == 0
    # 判斷服務失敗 → 503，不留記錄
    assert req(env, prompt="DOWN").status_code == 503
    assert len(gens(env).json()["generations"]["items"]) == 1


def test_bad_inputs_and_no_video_in_micro(env):
    assert req(env, kind="video").status_code == 403
    assert req(env, kind="audio").status_code == 422
    assert req(env, prompt="   ").status_code == 400
    assert req(env, prompt="x" * 1001).status_code == 422
    assert env["judged"] == []


def test_attempt_cap_monthly_cap_and_busy(env, monkeypatch):
    add_done(env["aid"], env["uid"], 4)
    r = req(env)
    assert r.status_code == 429 and "本题" in r.json()["detail"]
    # 作品題：每題 8／4；本月上限（縮小到 5 張驗證口徑；上月的不計）
    wid = new_attempt(env["qid"], env["uid"], kind="work", qtype="work_design")
    add_done(wid, env["uid"], 3, age_days=40)
    monkeypatch.setattr(testgen, "MONTHLY", {"image": 5, "video": 12})
    assert req(env, aid=wid).status_code == 200  # 本月第 5 張
    r = req(env, aid=wid)
    assert r.status_code == 429 and "本月" in r.json()["detail"]
    # 進行中只能 1 個
    with get_engine().begin() as c:
        c.execute(TestGeneration.__table__.insert().values(attempt_id=wid, user_id=env["uid"], kind="video",
                                                          prompt="x", status="running"))
    r = req(env, kind="video", aid=wid)
    assert r.status_code == 409


def test_closed_after_finish_or_expiry(env):
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == env["aid"]).values(status="submitted", finished_at=att.now()))
    assert req(env).status_code == 409
    assert gens(env).json()["generations"]["open"] is False
    old = new_attempt(env["qid"], env["uid"], age_sec=700)  # 超過限時＋寬限 → 作廢
    assert req(env, aid=old).status_code == 410


def test_queued_cancelled_after_close_and_gen_failure(env, samples, tmp_path):
    aid2 = new_attempt(env["qid"], env["uid"], kind="work", qtype="work_design")
    calls = []

    def gen(kind, prompt):
        calls.append(prompt)
        raise RuntimeError("模擬失敗")

    with get_engine().begin() as c:
        gid = testgen.request(c, aid2, env["uid"], "image", "BOOM 茶杯", judge=lambda *a: {"relevant": True})["id"]
    assert testgen.run_generation(get_engine(), gid, gen=gen, media_root=tmp_path) == "failed"
    with get_engine().connect() as c:
        u = c.execute(select(GenUsage.__table__).where(GenUsage.ref == f"a{aid2}#g{gid}")).one()
        assert not u.ok and u.units == 0
        att_row = {"id": aid2, "user_id": env["uid"], "kind": "work", "qtype": "work_design"}
        assert testgen.usage(c, att_row)["attempt"]["image"]["used"] == 0  # 失敗不計額度
    # 排隊後交卷 → 不調用模型、記失敗
    with get_engine().begin() as c:
        gid2 = testgen.request(c, aid2, env["uid"], "image", "茶杯", judge=lambda *a: {"relevant": True})["id"]
        c.execute(update(TestAttempt).where(TestAttempt.id == aid2).values(status="submitted", finished_at=att.now()))
    assert testgen.run_generation(get_engine(), gid2, gen=gen, media_root=tmp_path) == "failed"
    assert calls == ["BOOM 茶杯"]


def test_budget_fuse_blocks_generation(env, tmp_path, samples, monkeypatch):
    """M4-2：保險絲 near（今日達上限）時新請求 503、不調切題判斷；排隊中的也不再調模型；列表帶 paused；評分照常允許。"""
    # 切題判斷的 DeepSeek 用量記賬
    with get_engine().begin() as c:
        gid = testgen.request(c, env["aid"], env["uid"], "image", "茶杯",
                              judge=lambda *a: {"relevant": True, "tokens": 500, "model": "ds"})["id"]
        u = c.execute(select(GenUsage.__table__).where(GenUsage.ref == f"a{env['aid']}#judge")).one()
        assert u.kind == "llm" and u.tokens == 500 and u.user_id == env["uid"]
    monkeypatch.setattr(budget, "caps", lambda: {"day": 0.0, "month": 1e9})
    calls = []
    assert testgen.run_generation(get_engine(), gid, gen=lambda k, p: calls.append(p), media_root=tmp_path) == "failed"
    assert not calls
    with get_engine().connect() as c:
        row = c.execute(select(TestGeneration.__table__).where(TestGeneration.id == gid)).mappings().one()
        assert row["status"] == "failed" and "不计额度" in row["error"]
        st = budget.status(c)
        assert st["level"] == "near" and st["allow"]["score"] and not st["allow"]["test"]
    n = len(env["judged"])
    r = req(env)
    assert r.status_code == 503 and "暂停" in r.json()["detail"] and len(env["judged"]) == n
    assert gens(env).json()["generations"]["paused"] is True
    monkeypatch.setattr(budget, "caps", lambda: {"day": 1e9, "month": 1e9})
    assert gens(env).json()["generations"]["paused"] is False


def test_cleanup(env):
    req(env)  # 一張已完成（作答中的答題）
    with get_engine().begin() as c:
        gid, rel = c.execute(select(TestGeneration.id, TestGeneration.file_rel)
                             .where(TestGeneration.attempt_id == env["aid"])).one()
        c.execute(update(TestGeneration).where(TestGeneration.id == gid)
                  .values(created_at=att.now() - timedelta(days=8)))
        sub = new_attempt(env["qid"], env["uid"], kind="work", qtype="work_design", status="submitted")
        add_done(sub, env["uid"], 1, age_days=8)
        c.execute(TestGeneration.__table__.insert().values(
            attempt_id=sub, user_id=env["uid"], kind="video", prompt="x", status="queued",
            created_at=att.now() - timedelta(hours=2)))
    with get_engine().begin() as c:
        out = testgen.cleanup(c, media_root=env["root"])
    assert out == {"deleted": 1, "stuck_failed": 1, "deleted_after_result": 0, "keep_best": 0, "evicted": 0}
    assert not (env["root"] / rel).exists()
    with get_engine().connect() as c:
        st = dict(c.execute(select(TestGeneration.id, TestGeneration.status)
                            .where(TestGeneration.user_id == env["uid"])).all())
    assert st[gid] == "deleted" and sorted(st.values()) == ["deleted", "done", "failed"]
    # 已清理的計額度（本月仍算已生成），鏈接 410
    g = gens(env).json()["generations"]
    assert g["usage"]["attempt"]["image"]["used"] == 1 and g["items"][0]["url"] is None


# ---------------- M4-7 生成結果保留期（2026-12-01） ----------------

def _decide(aid, passed, hours_ago, levels=(3, 3), how="ai", chosen=None):
    """把答卷改為已交卷並寫入結果（出結果於 hours_ago 小時前；levels 為各條級別）。"""
    ts = (att.now() - timedelta(hours=hours_ago)).isoformat()
    crit = [{"no": i, "level": lv} for i, lv in enumerate(levels, 1)]
    res = {"passed": passed, "chosen_gen_id": chosen,
           ("review" if how == "review" else "ai"): {"criteria": crit,
                                                     ("reviewed_at" if how == "review" else "graded_at"): ts}}
    with get_engine().begin() as c:
        c.execute(update(TestAttempt).where(TestAttempt.id == aid).values(
            status="submitted", passed=passed, result=res, finished_at=att.now() - timedelta(hours=hours_ago + 1)))


def _gen_ids(aid):
    with get_engine().connect() as c:
        return [r[0] for r in c.execute(select(TestGeneration.id).where(TestGeneration.attempt_id == aid)
                                        .order_by(TestGeneration.id))]


def _states():
    with get_engine().connect() as c:
        return {r.id: (r.status, r.keep_best) for r in c.execute(
            select(TestGeneration.id, TestGeneration.status, TestGeneration.keep_best))}


def test_retention_pure():
    """出結果時刻與總分：評審 → AI → 交卷時間；刪除時刻取出結果與被擠出較晚者。"""
    fin = att.now() - timedelta(days=3)
    rv = (att.now() - timedelta(hours=5)).isoformat()
    assert testgen.result_at({"review": {"reviewed_at": rv}, "ai": {"graded_at": "x"}}, fin).isoformat() == rv
    assert testgen.result_at({}, fin) == fin
    assert testgen.score_total({"review": {"criteria": [{"level": 4}, {"level": 3}]}}) == 7
    assert testgen.score_total({"ai": {"criteria": [{"level": 2}]}}) == 2 and testgen.score_total(None) == 0
    r = {"keep_best": False, "result": {}, "finished_at": fin, "evicted_at": None, "passed": True}
    assert testgen.delete_due(r) == fin + timedelta(hours=96)
    assert testgen.delete_due({**r, "passed": False}) == fin + timedelta(hours=48)
    ev = att.now()
    assert testgen.delete_due({**r, "evicted_at": ev}) == ev + timedelta(hours=96)
    assert testgen.delete_due({**r, "keep_best": True}) is None


def test_retention_cleanup(env):
    """通過 96 小時、未通過 48 小時、待評分不刪；作品題每張都參評、寫提示詞題只取選定圖；每技能保留最好 5 個。"""
    root = env["root"]
    # 6 份作品題答卷，各 1 張生成：5 份通過（總分 6..10）、1 份未通過
    work = [new_attempt(env["qid"], env["uid"], kind="work", qtype="work_design") for _ in range(6)]
    for a in work:
        add_done(a, env["uid"], 1)
    # 作品題 7 張生成時：先 5 張通過的佔 keep_best
    for i, a in enumerate(work[:5]):
        _decide(a, True, hours_ago=100, levels=(3, 3 + (i % 2), 0 + i), how="review")
    _decide(work[5], False, hours_ago=50, how="review")
    # 寫提示詞題：2 張圖，選第 2 張；通過、出結果 10 小時前、總分最高
    pa = new_attempt(env["qid"], env["uid"])
    add_done(pa, env["uid"], 2)
    g1, g2 = _gen_ids(pa)
    _decide(pa, True, hours_ago=10, levels=(4, 4, 4, 4), chosen=g2)
    # 待評分答卷：出結果時間不存在，不刪
    pend = new_attempt(env["qid"], env["uid"], kind="work", qtype="work_design", status="submitted")
    add_done(pend, env["uid"], 1, age_days=30)
    for gid in [*(_gen_ids(a)[0] for a in work), g1, g2, _gen_ids(pend)[0]]:
        f = root / testgen.SUB / f"r{gid}.jpg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
        with get_engine().begin() as c:
            c.execute(update(TestGeneration).where(TestGeneration.id == gid).values(file_rel=f"{testgen.SUB}/r{gid}.jpg"))
    with get_engine().begin() as c:
        out = testgen.cleanup(c, media_root=root)
    st = _states()
    w = [_gen_ids(a)[0] for a in work]
    # 最好 5 個：選定圖 g2 ＋ 通過的作品中總分最高 4 個；總分最低的通過作品 work[0] 從未入選、100 小時前通過 → 刪
    assert st[g2] == ("done", True)
    assert [st[x] for x in w[1:5]] == [("done", True)] * 4
    assert st[w[0]] == ("deleted", False)
    assert st[w[5]] == ("deleted", False)  # 未通過、50 小時前出結果 → 刪
    assert st[g1] == ("done", False)  # 未選定，10 小時前通過 → 未到 96 小時
    assert st[_gen_ids(pend)[0]] == ("done", False)  # 待評分不刪
    assert out["deleted_after_result"] == 2 and out["keep_best"] == 5 and out["evicted"] == 0
    assert not (root / testgen.SUB / f"r{w[5]}.jpg").exists() and (root / testgen.SUB / f"r{w[1]}.jpg").exists()
    # 再來一份更好的通過作品 → 擠出現有 keep_best 中最差的（work[1]，總分 7），從擠出時起計 96 小時
    better = new_attempt(env["qid"], env["uid"], kind="work", qtype="work_design")
    add_done(better, env["uid"], 1)
    _decide(better, True, hours_ago=1, levels=(4, 4, 4, 4, 4), how="review")
    with get_engine().begin() as c:
        out = testgen.cleanup(c, media_root=root)
    st = _states()
    assert st[_gen_ids(better)[0]] == ("done", True)
    assert st[w[1]] == ("done", False) and out["evicted"] == 1
    with get_engine().connect() as c:
        ev = c.execute(select(TestGeneration.evicted_at).where(TestGeneration.id == w[1])).scalar_one()
    assert ev is not None
    assert (root / testgen.SUB / f"r{w[1]}.jpg").exists()  # 被擠出後從擠出時起計時，100 小時前通過也暫不刪
    # 寫提示詞題未選定的 g1：模擬 97 小時後
    _decide(pa, True, hours_ago=97, levels=(4, 4, 4, 4), chosen=g2)
    with get_engine().begin() as c:
        testgen.cleanup(c, media_root=root)
    st = _states()
    assert st[g1] == ("deleted", False) and st[g2] == ("done", True)


# ---------------- M4-1b 寫提示詞題：開題開關、下發簡報、選圖交卷（2026-12-01） ----------------

def _submit(env, prompt="清新茶杯，留白", gen_id=None, aid=None, who="u1"):
    return client.post(f"/api/test/attempts/{aid or env['aid']}/submit-prompt?script=hans",
                       json={"prompt": prompt, "gen_id": gen_id}, headers=env["h"][who])


def test_prompt_gen_open_switch(env, monkeypatch):
    """開關關閉時寫提示詞題不可開題、不計入技能可用題數；打開後可開題。"""
    with get_engine().begin() as c:
        c.execute(delete(TestAttempt).where(TestAttempt.id == env["aid"]))
        assert "prompt_gen" not in att.supported_qtypes()
        assert env["qid"] not in att.candidate_questions(c, env["uid"], "A1-1")
    monkeypatch.setattr(att, "supported_qtypes", lambda: ("find_errors", "prompt_gen"))
    with get_engine().begin() as c:
        assert env["qid"] in att.candidate_questions(c, env["uid"], "A1-1")
        a, new = att.start(c, env["uid"], "A1-1")
    assert new and a["qtype"] == "prompt_gen" and a["n_items"] == 0 and a["question_id"] == env["qid"]


def test_prompt_view_brief_no_checklist(env):
    d = client.get(f"/api/test/attempts/{env['aid']}?script=hans", headers=env["h"]["u1"]).json()["attempt"]
    assert d["qtype"] == "prompt_gen" and d["brief"]["must_have"] == ["茶杯"] and d["current"] is None
    assert "检查点" not in str(d) and "檢查點" not in str(d) and d["final"] is None


def test_prompt_submit_pending_ai(env):
    gid = req(env).json()["request"]["id"]
    r = _submit(env, "最终：清新茶杯", gid)
    assert r.status_code == 200, r.text
    a = r.json()["attempt"]
    assert a["status"] == "submitted" and a["result"]["pending_ai"] and a["result"]["passed"] is None
    assert all(c["ok"] for c in a["result"]["machine_check"]) and a["final"] == {"prompt": "最终：清新茶杯", "gen_id": gid}
    with get_engine().connect() as c:
        assert c.execute(select(TestAttempt.passed).where(TestAttempt.id == env["aid"])).scalar_one() is None
    # 交卷後生成關閉、不可重交
    assert req(env, prompt="再來").status_code == 409
    assert _submit(env, "x", gid).status_code == 409


def test_prompt_submit_checks(env):
    # 選了不存在／不屬於本題的圖 → 400
    assert _submit(env, "x", 999999999).status_code == 400
    # 失敗的生成不能選
    gid = req(env, prompt="BOOM").json()["request"]["id"]
    assert _submit(env, "x", gid).status_code == 400
    # 他人不能交我的卷
    assert _submit(env, "x", None, who="u2").status_code == 404
    # 不選圖可交，但機器檢查不過 → 未通過
    a = _submit(env, "只有提示词", None).json()["attempt"]
    assert a["status"] == "submitted" and a["result"]["passed"] is False and not a["result"]["pending_ai"]
    assert "图片" in a["result"]["reason"]


def test_prompt_finish_early_fails(env):
    """提前交卷（沒提交最終提示詞）→ 機器檢查不過、未通過。"""
    a = client.post(f"/api/test/attempts/{env['aid']}/finish", headers=env["h"]["u1"]).json()["attempt"]
    assert a["status"] == "submitted" and a["result"]["passed"] is False


def test_user_pause_blocks_generation(env, tmp_path):
    """M9-4：後台暫停該用戶 → 新請求 403 不調切題判斷、排隊中的取消不計額度、列表 paused；他人不受影響；恢復後可生成。"""
    from pathpilot import usage_admin
    with get_engine().begin() as c:
        gid = testgen.request(c, env["aid"], env["uid"], "image", "茶杯", judge=lambda *a: {"relevant": True})["id"]
        assert usage_admin.pause(c, env["uid"], "異常刷量", "t_m94")["queued_cancelled"] == 1
        row = c.execute(select(TestGeneration.__table__).where(TestGeneration.id == gid)).mappings().one()
        assert row["status"] == "failed" and "不计额度" in row["error"]
        assert testgen.usage(c, {"id": env["aid"], "user_id": env["uid"], "kind": "micro", "qtype": "prompt_gen"}
                             )["month"]["image"]["used"] == 0
    n = len(env["judged"])
    r = req(env)
    assert r.status_code == 403 and "暂停" in r.json()["detail"] and len(env["judged"]) == n
    assert gens(env).json()["generations"]["paused"] is True
    with get_engine().begin() as c:  # 排隊後才被暫停：執行前取消、不調模型
        c.execute(update(User).where(User.id == env["uid"]).values(gen_paused_at=None))
        gid = testgen.request(c, env["aid"], env["uid"], "image", "茶杯", judge=lambda *a: {"relevant": True})["id"]
        c.execute(update(User).where(User.id == env["uid"]).values(gen_paused_at=att.now(), gen_pause_reason="x"))
    calls = []
    assert testgen.run_generation(get_engine(), gid, gen=lambda k, p: calls.append(p), media_root=tmp_path) == "failed"
    assert not calls
    with get_engine().begin() as c:
        assert usage_admin.resume(c, env["uid"], "已核實", "t_m94")["ok"]
    assert gens(env).json()["generations"]["paused"] is False
    assert req(env).status_code == 200
    from pathpilot.models import AdminAuditLog
    with get_engine().begin() as c:
        c.execute(delete(AdminAuditLog).where(AdminAuditLog.actor == "t_m94"))


def test_arrears_pauses_generation_and_marks_grading(env, monkeypatch):
    """2026-12-13：切題判斷遇欠費 → 503 說明並記錄；之後列表顯示暫停；已交卷待評分的標 grading_paused，恢復後去掉。"""
    import httpx

    from pathpilot import budget
    from pathpilot.config import get_settings

    url = get_settings().DEEPSEEK_BASE_URL
    gid = req(env).json()["request"]["id"]
    assert gens(env).json()["generations"]["paused"] is False

    def broke(*a, **k):
        r = httpx.Response(402, text="x", request=httpx.Request("POST", url))
        raise httpx.HTTPStatusError("402", request=r.request, response=r)

    monkeypatch.setattr(testgen, "deepseek_judge", broke)
    r = req(env)
    assert r.status_code == 503 and "AI" in r.text and budget.llm_down()
    assert gens(env).json()["generations"]["paused"] is True
    assert _submit(env, "最终", gid).json()["attempt"]["result"]["grading_paused"] is True
    budget.note_ok(url)
    d = client.get(f"/api/test/attempts/{env['aid']}?script=hans", headers=env["h"]["u1"]).json()["attempt"]
    assert d["result"]["pending_ai"] and "grading_paused" not in d["result"]


# ---------------- M15-10 欠費期間作廢不計次（2026-12-13） ----------------

@pytest.fixture()
def down(monkeypatch):
    """模擬文字模型欠費；返回開關字典。"""
    sw = {"on": True}
    monkeypatch.setattr(budget, "llm_down", lambda: sw["on"])
    return sw


def _quota(env):
    from pathpilot import quota
    with get_engine().connect() as c:
        return quota.status(c, env["uid"], "A1-1")


def _view(env, aid):
    return client.get(f"/api/test/attempts/{aid}?script=hans", headers=env["h"]["u1"]).json()["attempt"]


def test_outage_give_up_is_void(env, down):
    """欠費且沒有圖：提示、放棄即作廢，不計次、不冷卻、不算未通過。"""
    assert gens(env).json()["generations"]["llm_down"] is True
    assert _quota(env)["free_used"] == 1
    r = client.post(f"/api/test/attempts/{env['aid']}/finish?script=hans", headers=env["h"]["u1"])
    assert r.status_code == 200, r.text
    a = r.json()["attempt"]
    assert a["status"] == "void" and a["result"]["void"] is True and "不计次数" in a["result"]["reason"]
    assert a["report"]["next"]["reason"] is None
    q = _quota(env)
    assert (q["free_used"], q["week_used"], q["day_used"], q["cooldown_until"], q["allowed"]) == (0, 0, 0, None, True)
    with get_engine().connect() as c:
        assert att.last_attempt(c, env["uid"], "A1-1") is None
    assert req(env).status_code == 409  # 已結束，不能再生成
    assert client.post(f"/api/test/attempts/{env['aid']}/finish", headers=env["h"]["u1"]).status_code == 410


def test_outage_timeout_void_only_without_image(env, down):
    """欠費時超時：沒有圖的作廢不計次；已有圖可交的仍按超時；沒欠費的照舊。"""
    old = att.GRACE_SEC + 700
    with get_engine().begin() as c:
        c.execute(delete(TestAttempt).where(TestAttempt.id == env["aid"]))
    no_img = new_attempt(env["qid"], env["uid"], age_sec=old)
    assert _view(env, no_img)["status"] == "void"
    with_img = new_attempt(env["qid"], env["uid"], age_sec=old)
    add_done(with_img, env["uid"], 1)
    assert _view(env, with_img)["status"] == "expired"
    other = new_attempt(env["qid"], env["uid"], qtype="find_errors", age_sec=old)
    with get_engine().begin() as c:
        att.expire_stale(c, env["uid"])
        assert c.execute(select(TestAttempt.status).where(TestAttempt.id == other)).scalar_one() == "expired"
    down["on"] = False
    normal = new_attempt(env["qid"], env["uid"], age_sec=old)
    assert _view(env, normal)["status"] == "expired"
    assert _quota(env)["free_used"] == 3


def test_outage_still_running_not_voided(env, down):
    """欠費但未到時限：作答中的記錄不動，等服務恢復還能繼續做。"""
    with get_engine().begin() as c:
        att.expire_stale(c, env["uid"])
    assert _view(env, env["aid"])["status"] == "active"
