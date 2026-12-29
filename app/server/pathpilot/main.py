# 用途：Transkill FastAPI 入口。日期：2026-11-30（M0-3）。
# 運行：cd app/server && .venv/bin/uvicorn pathpilot.main:app --host 127.0.0.1 --port 8710
from __future__ import annotations

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from . import __version__
from .config import get_settings
from .db import ping_db
from .logsafe import install as _install_log_redaction

_install_log_redaction()  # M10-6：訪問日誌與應用日誌脫敏（uvicorn 先配日誌再導入 app，此時處理器已在）


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """正式環境啟動後，在背景先算好各路線的市場依據，不耽誤開始服務。"""
    if get_settings().APP_ENV == "prod":
        from . import skills
        threading.Thread(target=skills.keep_warm, name="warm", daemon=True).start()
    yield


app = FastAPI(
    lifespan=_lifespan,
    title="Transkill API",
    version=__version__,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)


# 2026-12-20：Android／iOS App 把網頁打包在本機，來源固定為這三個；登錄用 Authorization 頭，不帶 Cookie
APP_ORIGINS = ["https://localhost", "http://localhost", "capacitor://localhost"]
app.add_middleware(CORSMiddleware, allow_origins=APP_ORIGINS, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"], max_age=86400)


@app.get("/api/health")
def health() -> JSONResponse:
    """健康檢查：數據庫可用返回 200，否則 503。"""
    db_ok = ping_db()
    body = {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "version": __version__,
        "env": get_settings().APP_ENV,
    }
    return JSONResponse(body, status_code=200 if db_ok else 503)


# ---- M1-2（2026-11-30）：機會頁接口（不需登錄，F-OPP-7） ----
from collections.abc import Iterator  # noqa: E402

from fastapi import Depends, HTTPException, Query  # noqa: E402
from sqlalchemy.engine import Connection  # noqa: E402

from . import opportunity as opp  # noqa: E402
from .db import get_engine  # noqa: E402

RouteQ = Query(..., pattern="^[ABCDEFG]$", description="路線：A＝AI 視覺設計，B＝AI 視頻內容，C＝AI 硬件與端側，D＝AI 應用與自動化，E＝算力與機房運維，F＝AI 協同數據分析，G＝AI 協同 UI／UX")


def _conn() -> Iterator[Connection]:
    """FastAPI 依賴：只讀數據庫連接。"""
    with get_engine().connect() as c:
        yield c


def _ds(c: Connection = Depends(_conn)) -> opp.Dataset:
    return opp.get_dataset(c)


def _check(ds: opp.Dataset, market: str = opp.ALL, level: str | None = None) -> None:
    """校驗市場和級別；未知值返回 400。"""
    if market != opp.ALL and market not in {r.market for r in ds.rows} | set(opp.MARKETS):
        raise HTTPException(400, f"未知市場：{market}")
    if level is not None and level not in opp.LEVELS:
        raise HTTPException(400, f"未知級別：{level}")


@app.get("/api/opp/meta")
def opp_meta(ds: opp.Dataset = Depends(_ds)) -> dict:
    """路線、市場、級別、數據日期。"""
    return opp.meta(ds)


@app.get("/api/opp/ai-share")
def opp_ai_share(route: str = RouteQ, ds: opp.Dataset = Depends(_ds)) -> dict:
    """F-OPP-1：各市場要求會用 AI 的比例。"""
    return opp.ai_share(ds, route)


@app.get("/api/opp/ladder")
def opp_ladder(route: str = RouteQ, market: str = opp.ALL, ds: opp.Dataset = Depends(_ds)) -> dict:
    """F-OPP-2：晉級階梯。"""
    _check(ds, market)
    return opp.ladder(ds, route, market)


@app.get("/api/opp/compare")
def opp_compare(route: str = RouteQ, level: str | None = None, ds: opp.Dataset = Depends(_ds)) -> dict:
    """F-OPP-3：跨市場月薪對比。"""
    _check(ds, level=level)
    return opp.compare(ds, route, level)


@app.get("/api/opp/ai-premium")
def opp_ai_premium(route: str = RouteQ, market: str = opp.ALL, ds: opp.Dataset = Depends(_ds)) -> dict:
    """F-OPP-4：要求 AI 與不要求 AI 的月薪中位（兩邊 ≥ 10 才展示）。"""
    _check(ds, market)
    return opp.ai_premium(ds, route, market)


@app.get("/api/opp/goals")
def opp_goals(market: str = opp.ALL, ds: opp.Dataset = Depends(_ds)) -> dict:
    """M18-6 目標頁：一次返回全部路線的階梯和 AI 加薪（原本每換一個市場要發 12 個請求，連點幾下就被限流）。"""
    _check(ds, market)
    return {"market": market, "routes": {r: {"ladder": opp.ladder(ds, r, market), "premium": opp.ai_premium(ds, r, market)} for r in opp.ROUTES}}


@app.get("/api/frontier")
def frontier_view(script: str = Query("hant", pattern="^(hans|hant)$"), c: Connection = Depends(_conn)) -> dict:
    """M17-4「前沿」頁：每週雷達快照的公開部分（免登錄）。"""
    from . import frontier, zh

    d = frontier.view(c)
    return zh.to_hans(d) if script == "hans" else d


@app.get("/api/opp/quotes")
def opp_quotes(route: str = RouteQ, market: str = opp.ALL, level: str | None = None,
               skill: str | None = Query(None, max_length=40), ai_level: str | None = Query(None, pattern="^(必需|加分)$"),
               limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0, le=5000),
               ds: opp.Dataset = Depends(_ds)) -> dict:
    """F-OPP-5：招聘原句（可按市場、級別、技能關鍵詞篩選）。"""
    _check(ds, market, level)
    return opp.quotes(ds, route, market, level, skill, ai_level, limit, offset)


# ---- M2-1（2026-12-01）：手機號驗證碼登錄（PRD 4.12 F-ACC） ----
from fastapi import Request  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from . import auth  # noqa: E402
from .db import get_session  # noqa: E402


class SmsSendIn(BaseModel):
    """獲取驗證碼請求。"""

    phone: str = Field(..., max_length=24)
    region: str | None = Field(None, pattern="^(CN|HK)$")


class LoginIn(BaseModel):
    """驗證碼登錄請求。"""

    phone: str = Field(..., max_length=24)
    region: str | None = Field(None, pattern="^(CN|HK)$")
    code: str = Field(..., max_length=8)
    device_id: str | None = Field(None, max_length=64)
    # M10-1（2026-12-02）：須同意協議與政策，並單獨同意個人信息出境
    agree_terms: bool = False
    agree_xborder: bool = False


def _phone(raw: str, region: str | None) -> str:
    p = auth.normalize_phone(raw, region)
    if p is None:
        raise HTTPException(400, "请输入正确的中国内地手机号")
    allowed = {r.strip() for r in get_settings().LOGIN_REGIONS.split(",")}
    if ("HK" if p.startswith("+852") else "CN") not in allowed:
        raise HTTPException(400, "暂只支持中国内地手机号")
    return p


@app.post("/api/auth/sms/send")
def auth_sms_send(body: SmsSendIn, request: Request, db: Session = Depends(get_session)) -> dict:
    """發送登錄驗證碼（開發模式只寫日誌）。"""
    r = auth.request_code(db, _phone(body.phone, body.region), auth.client_ip(request))
    return {"ok": True, "resend_after": r.resend_after, "expires_in": r.expires_in, "dev_mode": r.dev_mode}


@app.post("/api/auth/login")
def auth_login(body: LoginIn, request: Request, db: Session = Depends(get_session)) -> dict:
    """驗證碼登錄；新號碼自動註冊；須兩項同意（記錄版本）；返回同一設備上的其他帳號數。"""
    phone = _phone(body.phone, body.region)
    if not body.agree_terms:
        raise HTTPException(400, "请先阅读并同意《用户协议》和《隐私政策》")
    if not body.agree_xborder:
        raise HTTPException(400, "请单独同意个人信息出境（服务器位于日本东京）")
    r = auth.login(db, phone, body.code.strip(), auth.valid_device_id(body.device_id), auth.client_ip(request),
                   legal_version=get_settings().LEGAL_VERSION)
    return {"token": r.token, "expires_at": r.expires_at.isoformat(), "user": auth.user_view(r.user),
            "is_new": r.is_new, "other_accounts_on_device": r.other_accounts_on_device}


@app.get("/api/auth/me")
def auth_me(user=Depends(auth.current_user)) -> dict:
    """當前登錄用戶。"""
    return {"user": auth.user_view(user)}


@app.post("/api/auth/logout")
def auth_logout(us=Depends(auth.current_session), db: Session = Depends(get_session)) -> dict:
    """登出：撤銷當前會話。"""
    auth.logout(db, us[1])
    return {"ok": True}


# ---- M2-2（2026-12-01）：技能樹接口（不需登錄；用戶狀態在 M2-3 接入） ----
from . import skills as skl  # noqa: E402
from . import zh  # noqa: E402

RegionQ = Query("mainland", pattern="^(mainland|hk)$", description="地區：mainland＝內地，hk＝香港（決定默認工具）")


ScriptQ = Query("hant", pattern="^(hans|hant)$", description="文字：hant＝繁體（存庫原文），hans＝簡體（用戶端）")


def _out(d: dict, script: str) -> dict:
    return zh.to_hans(d) if script == "hans" else d


# M2-3（2026-12-01）：目標路線和地區（F-SKL-4，登錄用戶跨設備同步；未登錄只存前端本地）
class PrefsIn(BaseModel):
    """目標路線（可多選，至少 1 條）和地區。"""

    routes: list[str] = Field(..., min_length=1, max_length=4)
    region: str = Field(..., pattern="^(mainland|hk)$")


@app.get("/api/me/prefs")
def me_prefs(user=Depends(auth.current_user), c: Connection = Depends(_conn)) -> dict:
    """讀取目標路線和地區；未設置時 prefs 為 null。"""
    return {"prefs": skl.get_prefs(c, user.id)}


@app.put("/api/me/prefs")
def me_prefs_set(body: PrefsIn, user=Depends(auth.current_user)) -> dict:
    """保存目標路線和地區。"""
    if not set(body.routes) <= set(skl.ROUTES):
        raise HTTPException(400, "路线只能是 A、B 或 C")
    with get_engine().begin() as c:
        return {"prefs": skl.set_prefs(c, user.id, body.routes, body.region)}


@app.get("/api/skills/tree")
def skills_tree(route: str = RouteQ, region: str = RegionQ, script: str = ScriptQ,
                user=Depends(auth.optional_user), c: Connection = Depends(_conn)) -> dict:
    """技能樹：基本功、第一級（開放）＋第二、三級（即將開放）；登錄時附用戶狀態。"""
    return _out(skl.tree(c, route, region, user.id if user else None), script)


@app.get("/api/skills/{code}")
def skills_detail(code: str, region: str = RegionQ, script: str = ScriptQ,
                  user=Depends(auth.optional_user), c: Connection = Depends(_conn)) -> dict:
    """單項技能詳情（含市場依據、學習鏈接位、測試入口、用戶狀態）；未知代碼 404。"""
    d = skl.detail(c, code[:16], region, user.id if user else None)
    if d is None:
        raise HTTPException(404, f"未知技能：{code}")
    return _out(d, script)


# ---- M13-2f（2026-12-11）：練習入口（practice_only 本地判分題；不需登錄、不寫作答記錄）----
from . import practice as _practice  # noqa: E402


class PracticeCheckIn(BaseModel):
    """練習判分：每小題所選選項序號（未答給空列表）。"""

    answers: list[list[int]] = Field(..., max_length=10)


def _practice_call(fn, script: str) -> dict:
    try:
        return _out(fn(), script)
    except _practice.PracticeError as e:
        raise HTTPException(e.status, e.msg)


@app.get("/api/skills/{code}/practice")
def skill_practice_list(code: str, script: str = ScriptQ, c: Connection = Depends(_conn)) -> dict:
    """技能的練習題組列表（只含已上架、本地判分的練習題）。"""
    return _practice_call(lambda: _practice.list_for_skill(c, code[:16]), script)


@app.get("/api/practice/{qid}")
def practice_get(qid: int, script: str = ScriptQ, c: Connection = Depends(_conn)) -> dict:
    """單組練習題作答視圖（不含答案）。"""
    return _practice_call(lambda: _practice.get(c, qid), script)


@app.get("/api/practice/{qid}/img/{item}/{k}")
def practice_img(qid: int, item: int, k: int, c: Connection = Depends(_conn)):
    """M13-2g（b）練習題題內圖片（引用素材，只讀本地 app/media/cited）。"""
    from fastapi.responses import FileResponse as _FR

    try:
        p = _practice.image_file(c, qid, item, k)
    except _practice.PracticeError as e:
        raise HTTPException(e.status, e.msg)
    return _FR(p, headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/practice/{qid}/check")
def practice_check(qid: int, body: PracticeCheckIn, script: str = ScriptQ, c: Connection = Depends(_conn)) -> dict:
    """練習即時判分：逐題對錯、正確答案、解析與出處；不計入驗證、勳章、總榜和每週次數。"""
    return _practice_call(lambda: _practice.check(c, qid, body.answers), script)


# ---- M3-1（2026-12-01）：題庫後台接口（F-TST-1、F-ADM 題庫）----
# M9 做正式後台登錄前：只接受本機直連（請求帶 X-Forwarded-For 即經 nginx，默認拒絕）＋臨時口令 X-Admin-Token。
import hmac  # noqa: E402

from fastapi import Header  # noqa: E402

from . import qbank  # noqa: E402


class AdminCtx(BaseModel):
    """後台操作者（記入操作日誌）。"""

    actor: str
    ip: str
    admin_id: int | None = None  # 用帳號會話登錄時為後台帳號 id；共用口令為 None


def admin_required(request: Request, x_admin_token: str | None = Header(None),
                   x_admin_name: str | None = Header(None),
                   x_admin_session: str | None = Header(None)) -> AdminCtx:
    """後台鑑權（不經反向代理，默認只許本機）：優先後台帳號會話 X-Admin-Session（M9-1，日誌記 admin:<帳號>），
    否則共用口令 X-Admin-Token（本機腳本用）；都不對 403。"""
    s = get_settings()
    want = s.ADMIN_TOKEN.get_secret_value()
    if request.headers.get("x-forwarded-for") and not s.ADMIN_ALLOW_PROXY:
        raise HTTPException(403, "後台接口暫只允許本機訪問")
    if x_admin_session:
        from . import admin_auth
        with get_engine().connect() as c:
            who = admin_auth.resolve(c, x_admin_session)
        if not who:
            raise HTTPException(401, {"code": "admin_session", "msg": "後台登錄已失效，請重新登錄"})
        return AdminCtx(actor=("admin:" + who["username"])[:48], ip=auth.client_ip(request), admin_id=who["id"])
    if not want or not x_admin_token or not hmac.compare_digest(want.encode(), x_admin_token.encode()):
        raise HTTPException(403, "後台口令錯誤")
    return AdminCtx(actor=("admin:" + (x_admin_name or "token"))[:48], ip=auth.client_ip(request))


class GenIn(BaseModel):
    """按模板生成題目。"""

    template_code: str = Field(..., max_length=48)
    n: int = Field(3, ge=1, le=qbank.MAX_GEN_PER_CALL)


class ReviewIn(BaseModel):
    """審核動作：approve／reject／retire。"""

    action: str = Field(..., pattern="^(approve|reject|retire)$")
    note: str = Field("", max_length=500)


class EditIn(BaseModel):
    """修改待審核題目的內容。"""

    content: dict


@app.get("/api/admin/qbank/templates")
def admin_templates(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """模板列表與各狀態題數。"""
    return {"templates": qbank.template_stats(c)}


@app.post("/api/admin/qbank/generate")
def admin_generate(body: GenIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """調用 DeepSeek 按模板生成題目（待審核）。"""
    with get_engine().begin() as c:
        try:
            return qbank.generate(c, body.template_code, body.n, actor=a.actor)
        except KeyError:
            raise HTTPException(404, "未知模板")
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e))


@app.get("/api/admin/qbank/questions")
def admin_questions(status: str | None = Query(None, pattern="^(pending|approved|rejected|retired)$"),
                    template_code: str | None = Query(None, max_length=48), skill_code: str | None = Query(None, max_length=16),
                    limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                    a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """題目列表（含答案要點）。"""
    return qbank.list_questions(c, status, template_code, skill_code, limit, offset)


@app.post("/api/admin/qbank/questions/{qid}/review")
def admin_review(qid: int, body: ReviewIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """審核題目。"""
    with get_engine().begin() as c:
        try:
            return qbank.review(c, qid, body.action, a.actor, body.note, a.ip)
        except KeyError:
            raise HTTPException(404, "題目不存在")
        except ValueError as e:
            raise HTTPException(409, str(e))


@app.post("/api/admin/qbank/questions/{qid}/baseline")
def admin_baseline_queue(qid: int, a: AdminCtx = Depends(admin_required)) -> dict:
    """M11-2：把某題排隊重跑純 AI 基線（由定時任務取件，約 10 分鐘內出結果）。"""
    from . import baseline

    with get_engine().begin() as c:
        try:
            return baseline.queue(c, qid, a.actor, a.ip)
        except KeyError:
            raise HTTPException(404, "題目不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.post("/api/admin/qbank/baseline/requeue-all")
def admin_baseline_requeue_all(a: AdminCtx = Depends(admin_required)) -> dict:
    """M11-2：新模型上線時把全部可跑基線的題排隊重跑。"""
    from . import baseline

    with get_engine().begin() as c:
        return {"queued": baseline.queue_all(c, a.actor, a.ip)}


@app.put("/api/admin/qbank/questions/{qid}")
def admin_edit(qid: int, body: EditIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """修改待審核題目（重新校驗）。"""
    with get_engine().begin() as c:
        try:
            return qbank.edit(c, qid, body.content, a.actor, a.ip)
        except KeyError:
            raise HTTPException(404, "題目不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))


# ---------------- M3-2 找錯題：題圖記錄與人工標註（後台，2026-12-01） ----------------

from sqlalchemy import select  # noqa: E402

from . import finderr  # noqa: E402
from .models import Question, TestAttempt  # noqa: E402


class AnnotateIn(BaseModel):
    """一項的標註（空列表＝確認無錯）。"""

    annotations: list = Field(default_factory=list, max_length=finderr.MAX_ANN_PER_ITEM)


class ScoreIn(BaseModel):
    """試評分：用某題的標準答案給一份答卷打分（標註員自查用，不落庫）。"""

    answers: dict


@app.post("/api/admin/qbank/questions/{qid}/media/init")
def admin_media_init(qid: int, a: AdminCtx = Depends(admin_required)) -> dict:
    """按出題方案建 10 項題圖記錄。"""
    with get_engine().begin() as c:
        try:
            n = finderr.init_media(c, qid, a.actor, a.ip)
            return {"created": n, "items": finderr.list_media(c, qid)}
        except KeyError:
            raise HTTPException(404, "題目不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.get("/api/admin/qbank/questions/{qid}/media")
def admin_media_list(qid: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """題圖記錄、標註和預期埋錯。"""
    try:
        return {"items": finderr.list_media(c, qid)}
    except KeyError:
        raise HTTPException(404, "題目不存在")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/admin/qbank/questions/{qid}/media/{item_no}/annotations")
def admin_media_annotate(qid: int, item_no: int, body: AnnotateIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """保存一項的人工標註。"""
    with get_engine().begin() as c:
        try:
            it = finderr.annotate(c, qid, item_no, body.annotations, a.actor, a.ip)
            ms = c.execute(select(Question.media_status).where(Question.id == qid)).scalar_one()
            return {"item": {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in it.items()},
                    "media_status": ms}
        except KeyError:
            raise HTTPException(404, "題目或項不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.post("/api/admin/qbank/questions/{qid}/score")
def admin_try_score(qid: int, body: ScoreIn, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """試評分（不落庫）。"""
    try:
        q = finderr._q(c, qid)
    except KeyError:
        raise HTTPException(404, "題目不存在")
    except ValueError as e:
        raise HTTPException(400, str(e))
    truth = finderr.truth_items(c, qid)
    errs = finderr.validate_answers(body.answers, set(truth), finderr.media_type_for(q["skill_code"]),
                                    finderr.categories_for(q["skill_code"], q["content"]))
    if errs:
        raise HTTPException(400, "；".join(errs))
    return finderr.score(truth, body.answers)


# ---------------- M3-2c 答題流程（用戶端，需登錄；2026-12-01） ----------------
from fastapi.responses import FileResponse  # noqa: E402

from . import attempts as att  # noqa: E402
from . import quota  # noqa: E402
from .mediagen import MEDIA_ROOT  # noqa: E402


class StartIn(BaseModel):
    """開題：技能代碼。"""

    skill_code: str = Field(..., max_length=16)
    recheck: bool = False  # M17-12：做複核（模擬操作題，不佔測試次數）


class MarksIn(BaseModel):
    """一項的圈點（空列表＝判斷這項沒有問題）。"""

    marks: list = Field(default_factory=list, max_length=finderr.MAX_MARKS_PER_ITEM)


def _att_out(c: Connection, a: dict, script: str) -> dict:
    return _out({"attempt": att.view(c, a)}, script)


def _att_call(fn, script: str):
    """在事務內執行答題操作，把 TestError 轉成 HTTP 錯誤。"""
    with get_engine().begin() as c:
        try:
            return _att_out(c, fn(c), script)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)


TEST_QUOTA = quota.check  # M3-3 開題次數檢查（測試可替換為 None）


@app.post("/api/test/start")
def test_start(body: StartIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """開一道微驗證題（同技能作答中＝續做）。"""
    return _att_call(lambda c: att.start(c, user.id, body.skill_code, quota_check=TEST_QUOTA, recheck=body.recheck)[0], script)


@app.get("/api/test/quota")
def test_quota(skill_code: str = Query(..., max_length=16), script: str = ScriptQ,
               user=Depends(auth.current_user)) -> dict:
    """M3-3：該技能的測試次數狀態（本週／今天／免費已用、是否可開、原因和解除時間）。"""
    with get_engine().begin() as c:
        att.expire_stale(c, user.id)
        return _out({"quota": quota.status(c, user.id, skill_code)}, script)


# ---------------- M8-1 積分餘額與兌換額外測試次數（2026-12-02，PRD F-PTS） ----------------
from . import points  # noqa: E402


class ExchangeIn(BaseModel):
    """兌換：技能代碼（每次換 1 次額外測試）。"""

    skill_code: str = Field(..., max_length=16)


@app.get("/api/me/points")
def my_points(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人積分餘額、兌換單價、最近 50 條流水。"""
    with get_engine().begin() as c:
        return _out({"points": points.summary(c, user.id)}, script)


@app.post("/api/me/points/exchange")
def my_points_exchange(body: ExchangeIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """用積分換某技能 1 次額外測試（該技能次數用完才可換）。"""
    with get_engine().begin() as c:
        att.expire_stale(c, user.id)
        try:
            return _out(points.exchange(c, user.id, body.skill_code), script)
        except points.ExchangeError as e:
            raise HTTPException(e.code, e.msg)


@app.get("/api/test/attempts/{aid}")
def test_get(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """答題記錄（作答中給當前項；結束後給評分）。"""
    return _att_call(lambda c: att.get(c, aid, user.id), script)


@app.post("/api/test/attempts/{aid}/items/{item_no}")
def test_answer(aid: int, item_no: int, body: MarksIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """提交當前項圈點；答完鎖定，最後一項自動交卷。"""
    return _att_call(lambda c: att.answer_item(c, aid, user.id, item_no, body.marks), script)


@app.post("/api/test/attempts/{aid}/finish")
def test_finish(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """提前交卷（未答項按沒圈點計；固件題用最後保存的草稿判分）。"""
    with get_engine().connect() as c:
        r = c.execute(select(TestAttempt.qtype).where(TestAttempt.id == aid, TestAttempt.user_id == user.id)).first()
    if r and r.qtype == "firmware":
        return _fw_call(lambda: fw_attempts.submit(get_engine(), aid, user.id, None), script)
    return _att_call(lambda c: att.finish(c, aid, user.id), script)


# ---------------- M15-4 選擇題正式微驗證（2026-12-12）：整卷一次提交 ----------------
from . import choice_attempts  # noqa: E402


class ChoiceBeginIn(BaseModel):
    """選擇題開始前的確認：不用 AI、不找人代答。"""

    agree: bool


class ChoiceIn(BaseModel):
    """選擇題一小題的作答：題號（從 0 起）和所選選項的顯示序號列表（空＝不答）。"""

    n: int = Field(..., ge=0, le=20)
    picked: list = Field(default_factory=list, max_length=6)


@app.post("/api/test/attempts/{aid}/choice-begin")
def test_choice_begin(aid: int, body: ChoiceBeginIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """確認規則並開始逐題計時。"""
    return _att_call(lambda c: choice_attempts.begin(c, aid, user.id, body.agree), script)


@app.post("/api/test/attempts/{aid}/choice-answer")
def test_choice_answer(aid: int, body: ChoiceIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """提交當前小題並進入下一題；最後一題提交後自動交卷判分。"""
    return _att_call(lambda c: choice_attempts.answer(c, aid, user.id, body.n, body.picked), script)


# ---------------- M17-12 技能複核（2026-12-13） ----------------
from . import rechecks  # noqa: E402


class RecheckNoteIn(BaseModel):
    """複核的情況說明。"""

    text: str = Field(..., max_length=rechecks.NOTE_MAX)


def _rc_call(fn) -> dict:
    with get_engine().begin() as c:
        try:
            return fn(c)
        except rechecks.RecheckError as e:
            raise HTTPException(e.status, e.msg)


@app.post("/api/me/rechecks/{rid}/note")
def recheck_note(rid: int, body: RecheckNoteIn, user=Depends(auth.current_user)) -> dict:
    """本人對一項複核說明情況。"""
    return _rc_call(lambda c: rechecks.set_note(c, user.id, rid, body.text))


@app.get("/api/admin/rechecks")
def admin_rechecks(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """未結束的技能複核（有用戶說明的在前）。"""
    return {"items": rechecks.admin_list(c)}


@app.post("/api/admin/rechecks/{rid}/waive")
def admin_recheck_waive(rid: int, a: AdminCtx = Depends(admin_required)) -> dict:
    """用戶說明成立：免複核並恢復原狀態（記操作日誌）。"""
    return _rc_call(lambda c: rechecks.admin_waive(c, rid, a.actor, a.ip))


# ---------------- M17-3b 路線 D 上機題的練習接口（2026-12-14） ----------------
@app.get("/api/lab/{no}/orders/{oid}")
async def lab_order(no: int, oid: str, x_lab_key: str = Header("", max_length=64)) -> JSONResponse:
    """D0-3 上機題用：按材料編號算出的虛構訂單，含 404、429 和慢響應；不讀寫數據庫。"""
    import asyncio

    from . import live_soft

    code, body, headers, wait = live_soft.lab_order(no, oid[:16], x_lab_key)
    if wait:
        await asyncio.sleep(wait)
    return JSONResponse(body, status_code=code, headers={**headers, "Cache-Control": "no-store"})


# ---------------- M16 操作模擬題、訓練場、考後路徑（2026-12-13） ----------------
from . import arena, journey, sim_tasks  # noqa: E402


class SimActIn(BaseModel):
    """模擬測量一次：第幾塊板、檔位、是否通電、紅黑表筆位置；檢測台複核只用 part（第幾個零件）；接口排障、智能體把關、機房換件和機櫃布線用 op（做什麼）和 ans（當前作答）。"""

    board: int = Field(0, ge=0, le=5)
    mode: str = Field("", pattern="^[VR]?$")
    power: bool = True
    a: int | None = Field(None, ge=0, le=6)
    b: int | None = Field(None, ge=0, le=6)
    part: int | None = Field(None, ge=0, le=30)
    op: str = Field("", pattern="^(send|night|rules|run|do)?$")
    ans: dict | None = Field(None, max_length=8)


class SimAnswerIn(BaseModel):
    """模擬題作答；acts 只供練習用（正式題以服務端記錄為準）。"""

    answer: dict = Field(..., max_length=16)
    acts: list = Field(default_factory=list, max_length=sim_tasks.ACTS_MAX)


def _sim_call(fn, script: str) -> dict:
    try:
        return _out(fn(), script)
    except att.TestError as e:
        raise HTTPException(e.code, e.msg)


@app.post("/api/test/attempts/{aid}/sim-act")
def test_sim_act(aid: int, body: SimActIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """正式模擬題測量一次（記入作答）。"""
    with get_engine().begin() as c:
        return _sim_call(lambda: sim_tasks.act(c, aid, user.id, body.model_dump()), script)


@app.post("/api/test/attempts/{aid}/sim-submit")
def test_sim_submit(aid: int, body: SimAnswerIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """正式模擬題交卷：程序判分，只能交 1 次。"""
    return _att_call(lambda c: sim_tasks.submit(c, aid, user.id, body.answer), script)


@app.get("/api/test/attempts/{aid}/journey")
def test_journey(aid: int, region: str = RegionQ, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """考後：技能樹成就、目標進度、剩餘路徑和下一步。"""
    with get_engine().begin() as c:
        return _sim_call(lambda: journey.build(c, aid, user.id, region), script)


@app.get("/api/me/journey")
def me_journey(route: str = RouteQ, region: str = RegionQ, script: str = ScriptQ,
               user=Depends(auth.current_user)) -> dict:
    """M16-7：某條路線當前的目標進度、剩餘路徑和下一步（技能頁、「我的」頁）。"""
    with get_engine().begin() as c:
        return _sim_call(lambda: journey.overview(c, user.id, route, region), script)


@app.get("/api/arena")
def arena_list(script: str = ScriptQ, user=Depends(auth.optional_user), c: Connection = Depends(_conn)) -> dict:
    """訓練場首頁：訓練列表、今日挑戰、本人成績（不登錄可玩，不計驗證）。"""
    return _out(arena.board(c, user.id if user else None), script)


@app.post("/api/arena/{sim}/new")
def arena_new(sim: str, level: int = Query(2, ge=1, le=3), script: str = ScriptQ) -> dict:
    """開一局訓練，level＝關卡（1 入門、2 進階、3 高手）；sim=daily 為今日挑戰（全站同一局，固定第 2 關）。"""
    if sim == "daily":
        t = arena.daily_token(arena.today())
        return _sim_call(lambda: sim_tasks.practice_new(t.split(".")[0], t), script)
    return _sim_call(lambda: sim_tasks.practice_new(sim, level=level), script)


@app.get("/api/sim/qc/{key}.jpg")
def sim_qc_image(key: str) -> Response:
    """AI 圖質檢的題圖（編號加密，看不出失真位置）和實物參考圖；內容由編號決定，可長期緩存。"""
    data = sim_tasks.sim_qc.image(key)
    if data is None:
        raise HTTPException(404, "图片不存在")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/api/sim/shot/{key}.jpg")
def sim_shot_image(key: str) -> Response:
    """AI 鏡頭驗收的鏡頭大圖（一張裝 48 幀，編號加密，看不出瑕疵位置）；內容由編號決定，可長期緩存。"""
    data = sim_tasks.sim_shot.image(key)
    if data is None:
        raise HTTPException(404, "镜头不存在")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/api/sim/matte/{key}.jpg")
def sim_matte_image(key: str) -> Response:
    """摳圖合成的產品照和場景照（場景編號加密，看不出機位和光位）；內容由編號決定，可長期緩存。"""
    data = sim_tasks.sim_matte.image(key)
    if data is None:
        raise HTTPException(404, "图片不存在")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/api/sim/tone/{key}.jpg")
def sim_tone_image(key: str) -> Response:
    """調色與裁切的照片和樣片（編號加密，看不出歪斜和偏色參數）；內容由編號決定，可長期緩存。"""
    data = sim_tasks.sim_tone.image(key)
    if data is None:
        raise HTTPException(404, "图片不存在")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/api/sim/retouch/{key}.jpg")
def sim_retouch_image(key: str, o: str = "", t: int = 0, e: int = 0) -> Response:
    """AI 初稿修圖：按加密編號和修改步驟（o 框選和修法、t 冷暖、e 明暗）合成；內容由地址決定，可長期緩存。"""
    data = sim_tasks.sim_retouch.image(key, o, t, e)
    if data is None:
        raise HTTPException(404, "图片不存在")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/api/sim/caption/{key}.wav")
def sim_caption_audio(key: str) -> Response:
    """字幕與混音的口播（編號加密，看不出每句的時間和音量偏差）；內容由編號決定，可長期緩存。"""
    data = sim_tasks.sim_caption.audio(key)
    if data is None:
        raise HTTPException(404, "音频不存在")
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/api/sim/dub/{key}.mp3")
def sim_dub_audio(key: str) -> Response:
    """一鍵成片把關的配音（編號加密，看不出哪段讀錯）；內容由編號決定，可長期緩存。"""
    data = sim_tasks.sim_dub.audio(key)
    if data is None:
        raise HTTPException(404, "音频不存在")
    return Response(data, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@app.get("/api/sim/edge/{dev}/{key}.json")
def sim_edge_scores(dev: str, key: str) -> Response:
    """端側 AI 部署：某種設定下每段片子每一幀的識別分數（預先真的跑出來的）；內容由地址決定，可長期緩存。"""
    data = sim_tasks.sim_edge.scores(dev, key)
    if data is None:
        raise HTTPException(404, "没有这种设定")
    return Response(json.dumps(data, separators=(",", ":")), media_type="application/json", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/sim/gauge/{dev}/{light}.json")
def sim_gauge_photos(dev: str, light: str) -> Response:
    """零件檢測台：一種零件在一種光線下的全部照片（灰度，每像素一個字符）；內容由地址決定，可長期緩存。"""
    data = sim_tasks.sim_gauge.photos(dev, light)
    if data is None:
        raise HTTPException(404, "没有这组照片")
    return Response(json.dumps({"px": data}), media_type="application/json", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/arena/{token}/act")
def arena_act(token: str, body: SimActIn, script: str = ScriptQ) -> dict:
    """訓練中測量一次。"""
    return _sim_call(lambda: sim_tasks.practice_act(token, body.model_dump()), script)


@app.post("/api/arena/{token}/check")
def arena_check(token: str, body: SimAnswerIn, script: str = ScriptQ, user=Depends(auth.optional_user)) -> dict:
    """訓練判分；已登錄則存成績並計入努力線（M16-5）。"""
    def run():
        res = sim_tasks.practice_check(token, body.answer, body.acts)
        if user:
            with get_engine().begin() as c:
                res = {**res, "mine": arena.settle(c, user.id, token, res)}
        return res
    return _sim_call(run, script)


# ---------------- M11-5 固件題（2026-12-06）：草稿、試運行、交卷 ----------------
from . import fw_attempts  # noqa: E402


class FwCodeIn(BaseModel):
    """固件題代碼（Arduino sketch）。"""

    code: str = Field(..., max_length=fw_attempts.CODE_MAX)


def _fw_call(fn, script: str):
    """執行固件題操作（判分在事務外）；返回最新作答視圖。"""
    try:
        a = fn()
    except att.TestError as e:
        raise HTTPException(e.code, e.msg)
    with get_engine().begin() as c:
        return _att_out(c, a, script)


@app.put("/api/test/attempts/{aid}/fw-draft")
def test_fw_draft(aid: int, body: FwCodeIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """保存固件題代碼草稿。"""
    return _att_call(lambda c: fw_attempts.save_draft(c, aid, user.id, body.code), script)


@app.post("/api/test/attempts/{aid}/fw-run")
def test_fw_run(aid: int, body: FwCodeIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """固件題試運行（公開樣例 1 組，每題限次）。"""
    try:
        return _out(fw_attempts.run_sample(get_engine(), aid, user.id, body.code), script)
    except att.TestError as e:
        raise HTTPException(e.code, e.msg)


@app.post("/api/test/attempts/{aid}/fw-submit")
def test_fw_submit(aid: int, body: FwCodeIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """固件題交卷：編譯＋隱藏輸入判分（只能交 1 次）。"""
    return _fw_call(lambda: fw_attempts.submit(get_engine(), aid, user.id, body.code), script)


# ---------------- M11-6 H3 規格題（2026-12-06）：初始工程、上傳文件、交卷入隊 ----------------
from fastapi import File, UploadFile  # noqa: E402
from fastapi.responses import Response  # noqa: E402

from . import hw_attempts  # noqa: E402


@app.get("/api/test/attempts/{aid}/hw-starter")
def test_hw_starter(aid: int, user=Depends(auth.current_user)):
    """下載 PCB 題初始工程 zip（含本次規格的平台規則文件）。"""
    with get_engine().connect() as c:
        try:
            name, data = hw_attempts.starter(c, aid, user.id)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store, private",
        "X-Robots-Tag": "noindex"})


@app.put("/api/test/attempts/{aid}/hw-file")
@app.post("/api/test/attempts/{aid}/hw-file")  # uni.uploadFile 只能發 POST（M11-6d 前端用）
def test_hw_file(aid: int, file: UploadFile = File(...), script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """上傳（覆蓋）規格題文件：STEP 或 .kicad_pcb，≤5MB。"""
    return _att_call(lambda c: hw_attempts.save_file(c, aid, user.id, file.filename or "", file.file), script)


@app.post("/api/test/attempts/{aid}/hw-submit")
def test_hw_submit(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """規格題交卷：入隊由判分 worker 處理（前端輪詢 grading 狀態）；只能交 1 次。"""
    return _att_call(lambda c: hw_attempts.submit(c, aid, user.id), script)


class PromptSubmitIn(BaseModel):
    """寫提示詞題交卷：最終提示詞＋選定的題內生成圖片 id。"""

    prompt: str = Field(..., min_length=1, max_length=att.FINAL_PROMPT_MAX)
    gen_id: int | None = None


@app.post("/api/test/attempts/{aid}/submit-prompt")
def test_submit_prompt(aid: int, body: PromptSubmitIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """M4-1b：寫提示詞題交卷（機器檢查；通過則待 AI 評分）。"""
    return _att_call(lambda c: att.submit_prompt(c, aid, user.id, body.prompt, body.gen_id), script)


@app.get("/api/test/choice-img/{aid}/{n}/{k}")
def test_choice_img(aid: int, n: int, k: int, exp: int = Query(...), sig: str = Query(..., max_length=64)) -> FileResponse:
    """M16-3 選擇題題內圖片（簽名鏈接；允許瀏覽器私有緩存，弱網切題不重複下載）。"""
    with get_engine().connect() as c:
        try:
            p = choice_attempts.image_file(c, aid, n, k, exp, sig)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)
    return FileResponse(p, headers={"Cache-Control": "private, max-age=600", "X-Robots-Tag": "noindex"})


@app.get("/api/test/media/{aid}/{item_no}")
def test_media(aid: int, item_no: int, exp: int = Query(...), sig: str = Query(..., max_length=64)) -> FileResponse:
    """題圖文件（簽名鏈接，只在作答中且為當前項或下一項〔M10-5 預載〕時可取；不緩存）。"""
    with get_engine().begin() as c:
        try:
            p = att.media_file(c, aid, item_no, exp, sig, MEDIA_ROOT)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)
    return FileResponse(p, headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex"},
                        content_disposition_type="inline")


# ---------------- M4-1 題內出圖／生視頻（用戶端，需登錄；2026-12-01） ----------------
from fastapi import BackgroundTasks  # noqa: E402

from . import testgen  # noqa: E402


class GenReqIn(BaseModel):
    """題內生成請求：類型（image／video）和提示詞。"""

    kind: str = Field(..., pattern="^(image|video)$")
    prompt: str = Field(..., min_length=1, max_length=testgen.PROMPT_MAX)


TESTGEN_RUN = testgen.run_generation  # 後台生成函數（測試可替換）


@app.get("/api/test/attempts/{aid}/generations")
def test_gen_list(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本題的生成記錄和額度（本題／本月）；已完成的附短時簽名鏈接。"""
    with get_engine().begin() as c:
        try:
            return _out({"generations": testgen.listing(c, aid, user.id)}, script)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)


@app.post("/api/test/attempts/{aid}/generations")
def test_gen_request(aid: int, body: GenReqIn, bg: BackgroundTasks, script: str = ScriptQ,
                     user=Depends(auth.current_user)) -> dict:
    """請求一次題內生成：切題判斷通過即排隊並在後台生成（前端輪詢列表）；不切題返回 rejected 和理由。"""
    with get_engine().begin() as c:
        try:
            r = testgen.request(c, aid, user.id, body.kind, body.prompt)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)
    if r["status"] == "queued":
        bg.add_task(TESTGEN_RUN, get_engine(), r["id"])
    with get_engine().begin() as c:
        return _out({"request": r, "generations": testgen.listing(c, aid, user.id)}, script)


@app.get("/api/test/gen/{gid}/file")
def test_gen_file(gid: int, exp: int = Query(...), sig: str = Query(..., max_length=64)) -> FileResponse:
    """加水印後的生成結果（簽名鏈接、頁面內查看、不緩存、不提供下載）。"""
    with get_engine().begin() as c:
        try:
            p = testgen.file_path(c, gid, exp, sig, MEDIA_ROOT)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)
    return FileResponse(p, headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex"},
                        content_disposition_type="inline")


# ---------------- M4-3 作品驗證上傳（用戶端，需登錄；2026-12-01） ----------------
from fastapi import File, Form, UploadFile  # noqa: E402

from . import uploads  # noqa: E402


class DraftIn(BaseModel):
    """作品題草稿（自動保存）：說明、生成記錄、外部鏈接、每項成品對應的上傳文件 id。"""

    note: str = Field("", max_length=uploads.NOTE_MAX)
    record: str = Field("", max_length=uploads.RECORD_MAX)
    links: list[str] = Field(default_factory=list, max_length=uploads.LINKS_MAX)
    deliverables: dict[str, list[int]] = Field(default_factory=dict)
    ai_n: int = Field(0, ge=0, le=100)  # M19-11：用了 AI 交的第幾版


def _up_call(fn, script: str):
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)


@app.post("/api/test/attempts/{aid}/uploads")
def test_upload(aid: int, file: UploadFile = File(...), role: str = Form(..., pattern="^(final|process)$"),
                script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """上傳一個成品或過程文件（按文件頭識別類型、按類型限大小）；返回該文件和最新列表。"""
    def run(c):
        item = uploads.save(c, aid, user.id, role, file.filename or "", file.file, MEDIA_ROOT)
        return {"upload": item, "work": uploads.listing(c, att.get(c, aid, user.id))}
    return _up_call(run, script)


class FromGenIn(BaseModel):
    """把題內生成存為成品。"""

    gen_id: int


@app.post("/api/test/attempts/{aid}/uploads/from-gen")
def test_upload_from_gen(aid: int, body: FromGenIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """M4-3c：把本題一個已完成的題內生成存為成品（複製加水印後文件）；返回該文件和最新列表。"""
    def run(c):
        item = uploads.from_generation(c, aid, user.id, body.gen_id, MEDIA_ROOT)
        return {"upload": item, "work": uploads.listing(c, att.get(c, aid, user.id))}
    return _up_call(run, script)


@app.get("/api/test/attempts/{aid}/uploads")
def test_upload_list(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """作品題的上傳列表、草稿、成品清單和限制。"""
    def run(c):
        a = att.get(c, aid, user.id)
        if a["kind"] != "work":
            raise uploads.UploadError(400, "本题不是作品验证题")
        return {"work": uploads.listing(c, a)}
    return _up_call(run, script)


@app.delete("/api/test/attempts/{aid}/uploads/{upload_id}")
def test_upload_delete(aid: int, upload_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除一個上傳文件（只在作答中）。"""
    def run(c):
        uploads.delete(c, aid, user.id, upload_id, MEDIA_ROOT)
        return {"work": uploads.listing(c, att.get(c, aid, user.id))}
    return _up_call(run, script)


@app.put("/api/test/attempts/{aid}/draft")
def test_draft(aid: int, body: DraftIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """自動保存作品題草稿。"""
    return _up_call(lambda c: {"draft": uploads.save_draft(c, aid, user.id, body.model_dump())}, script)


@app.post("/api/test/attempts/{aid}/submit-work")
def test_submit_work(aid: int, body: DraftIn | None = None, script: str = ScriptQ,
                     user=Depends(auth.current_user)) -> dict:
    """作品題交卷：可順帶保存最後一次草稿；機器檢查不過＝未通過，通過＝待 AI 評分。"""
    def run(c):
        if body is not None:
            uploads.save_draft(c, aid, user.id, body.model_dump())
        return uploads.submit(c, aid, user.id)
    return _att_call(run, script)


@app.get("/api/test/upload/{upload_id}/file")
def test_upload_file(upload_id: int, exp: int = Query(...), sig: str = Query(..., max_length=64)) -> FileResponse:
    """查看上傳的圖片／視頻／PDF（簽名鏈接、不緩存、頁面內查看）。"""
    with get_engine().begin() as c:
        try:
            p, mime = uploads.file_path(c, upload_id, exp, sig, MEDIA_ROOT)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)
    return FileResponse(p, media_type=mime, content_disposition_type="inline",
                        headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex",
                                 "X-Content-Type-Options": "nosniff"})


# ---------------- M3-2e 後台標註頁（本機，2026-12-01） ----------------
# 用途：給標註員在瀏覽器裡為找錯題題圖拉框標註真實錯誤（鏡頭另標時段），保存後走 finderr.annotate 校驗與落庫。
# 訪問：只允許本機直連（經 nginx 帶 X-Forwarded-For 一律 403），例如 ssh -L 8710:127.0.0.1:8710 後開
#       http://127.0.0.1:8710/api/admin/annotate ；頁面本身不含數據，數據接口仍需後台口令。
from pathlib import Path  # noqa: E402

from fastapi.responses import HTMLResponse  # noqa: E402

_ANNOTATE_HTML = Path(__file__).parent / "static" / "annotate.html"


@app.get("/api/admin/annotate", response_class=HTMLResponse, include_in_schema=False)
def admin_annotate_page(request: Request) -> HTMLResponse:
    """後台標註頁（靜態 HTML，只許本機）。"""
    if request.headers.get("x-forwarded-for") and not get_settings().ADMIN_ALLOW_PROXY:
        raise HTTPException(403, "後台頁面暫只允許本機訪問")
    return HTMLResponse(_ANNOTATE_HTML.read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                                 "X-Frame-Options": "DENY"})


@app.get("/api/admin/qbank/questions/{qid}/meta")
def admin_question_meta(qid: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """找錯題的標註所需信息：技能、媒體類型、允許類別、狀態、題幹。"""
    try:
        q = finderr._q(c, qid)
    except KeyError:
        raise HTTPException(404, "題目不存在")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": q["id"], "skill_code": q["skill_code"], "template_code": q["template_code"], "status": q["status"],
            "media_status": q["media_status"], "media_type": finderr.media_type_for(q["skill_code"]),
            "categories": list(finderr.categories_for(q["skill_code"], q["content"])),
            "stem": (q["content"] or {}).get("stem", ""), "max_ann": finderr.MAX_ANN_PER_ITEM}


@app.get("/api/admin/qbank/questions/{qid}/media/{item_no}/file")
def admin_media_file(qid: int, item_no: int, a: AdminCtx = Depends(admin_required),
                     c: Connection = Depends(_conn)) -> FileResponse:
    """題圖文件（後台預覽、標註用；不緩存）。"""
    try:
        finderr._q(c, qid)
        it = finderr._item(c, qid, item_no)
    except KeyError:
        raise HTTPException(404, "題目或項不存在")
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not it["file_rel"]:
        raise HTTPException(404, "媒體尚未生成")
    root = MEDIA_ROOT.resolve()
    p = (MEDIA_ROOT / it["file_rel"]).resolve()
    if root not in p.parents or not p.is_file():
        raise HTTPException(404, "媒體文件不存在")
    return FileResponse(p, headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex"},
                        content_disposition_type="inline")


# ---------------- M3-2f 找錯題自然出錯候選（後台，2026-12-01） ----------------
from . import candidates as cand_mod  # noqa: E402


class DecisionIn(BaseModel):
    """候選判定：flawed（需標註）／clean／discarded。"""

    verdict: str = Field(pattern="^(flawed|clean|discarded)$")
    annotations: list = Field(default_factory=list, max_length=finderr.MAX_ANN_PER_ITEM)


@app.get("/api/admin/qbank/questions/{qid}/candidates")
def admin_candidates(qid: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """候選列表和湊題進度（需要的有錯／乾淨數、各狀態數）。"""
    try:
        return {"items": cand_mod.list_candidates(c, qid), "summary": cand_mod.summary(c, qid)}
    except KeyError:
        raise HTTPException(404, "題目不存在")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/admin/qbank/candidates/{cid}/file")
def admin_candidate_file(cid: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> FileResponse:
    """候選媒體文件（後台預覽、標註用；不緩存）。"""
    try:
        it = cand_mod.get(c, cid)
    except KeyError:
        raise HTTPException(404, "候選不存在")
    root = MEDIA_ROOT.resolve()
    p = (MEDIA_ROOT / it["file_rel"]).resolve()
    if not it["file_rel"] or root not in p.parents or not p.is_file():
        raise HTTPException(404, "媒體文件不存在")
    return FileResponse(p, headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex"},
                        content_disposition_type="inline")


@app.put("/api/admin/qbank/candidates/{cid}/decision")
def admin_candidate_decide(cid: int, body: DecisionIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """判定一個候選（有錯需帶標註）。"""
    with get_engine().begin() as c:
        try:
            item = cand_mod.decide(c, cid, body.verdict, body.annotations, a.actor, a.ip)
            return {"item": item, "summary": cand_mod.summary(c, item["question_id"])}
        except KeyError:
            raise HTTPException(404, "候選不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.post("/api/admin/qbank/candidates/{cid}/adopt")
def admin_candidate_adopt(cid: int, a: AdminCtx = Depends(admin_required)) -> dict:
    """M13-3（2026-12-12）：一鍵採用 AI 預標註判定候選（不上架；無預標註／已放入題目 400）。"""
    from . import preannot
    with get_engine().begin() as c:
        try:
            item = preannot.adopt(c, cid, a.actor, a.ip)
            return {"item": item, "summary": cand_mod.summary(c, item["question_id"])}
        except KeyError:
            raise HTTPException(404, "候選不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.post("/api/admin/qbank/questions/{qid}/candidates/fill")
def admin_candidates_fill(qid: int, a: AdminCtx = Depends(admin_required)) -> dict:
    """按方案比例把已判定的候選放入題目未標註的項；不夠時 400 說明還差多少（不做部分放入）。"""
    with get_engine().begin() as c:
        try:
            r = cand_mod.fill(c, qid, a.actor, a.ip)
            return r | {"summary": cand_mod.summary(c, qid)}
        except KeyError:
            raise HTTPException(404, "題目不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))


# ---------------- M4-2 預算保險絲（後台，2026-12-01） ----------------
from . import budget  # noqa: E402


class PauseIn(BaseModel):
    paused: bool


@app.get("/api/admin/budget")
def admin_budget(days: int = Query(30, ge=1, le=92), a: AdminCtx = Depends(admin_required),
                 c: Connection = Depends(_conn)) -> dict:
    """預算狀態（今日／本月花費、分級、各用途是否允許）和近 N 天用量明細（按用途×模型、用戶、日）。"""
    return {"status": budget.status(c), "breakdown": budget.breakdown(c, days)}


@app.post("/api/admin/budget/pause")
def admin_budget_pause(body: PauseIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """手動暫停／恢復新的模型生成（題內生成和題庫出題；評分不受影響）；記操作日誌。"""
    with get_engine().begin() as c:
        budget.set_paused(c, body.paused)
        qbank.audit(c, a.actor, "budget.pause" if body.paused else "budget.resume", "budget", {}, a.ip)
        return {"status": budget.status(c)}


# ---------------- M4-4 AI 評分（2026-12-01） ----------------

from . import grading  # noqa: E402


@app.get("/api/admin/grading")
def admin_grading(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """AI 評分隊列：待評分數量、需人工處理（多次評分失敗）的答卷。"""
    return {"pending": len(grading.pending_ids(c, 10_000)), "stuck": grading.stuck(c)}


@app.post("/api/admin/grading/{attempt_id}/retry")
def admin_grading_retry(attempt_id: int, a: AdminCtx = Depends(admin_required)) -> dict:
    """把需人工處理的答卷放回 AI 評分隊列；記操作日誌。"""
    with get_engine().begin() as c:
        ok = grading.unstick(c, attempt_id)
        if not ok:
            raise HTTPException(409, "该答卷不在需人工处理状态")
        qbank.audit(c, a.actor, "grading.retry", f"a{attempt_id}", {}, a.ip)
        return {"ok": True}


# ---------------- M4-6 作品題人工評審（2026-12-01） ----------------

from . import review  # noqa: E402


class ReviewSubmitIn(BaseModel):
    """評審結果：評分表每條 {no, level 1–4, reason}、成品逐項 {no, ok, reason}、總評。"""

    criteria: list[dict] = Field(..., max_length=30)
    deliverables: list[dict] = Field(default_factory=list, max_length=20)
    summary: str = Field(..., max_length=2000)


_REVIEW_HTML = Path(__file__).parent / "static" / "review.html"


@app.get("/api/admin/review", response_class=HTMLResponse, include_in_schema=False)
def admin_review_page(request: Request) -> HTMLResponse:
    """後台作品題評審頁（靜態 HTML，只許本機；數據接口仍需後台口令）。"""
    if request.headers.get("x-forwarded-for") and not get_settings().ADMIN_ALLOW_PROXY:
        raise HTTPException(403, "後台頁面暫只允許本機訪問")
    return HTMLResponse(_REVIEW_HTML.read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                                 "X-Frame-Options": "DENY"})


@app.get("/api/admin/reviews")
def admin_reviews(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """待評審的作品題答卷（超時未評 overdue=true，後台標紅）。"""
    items = review.pending(c)
    return {"items": items, "overdue": sum(1 for x in items if x["overdue"]), "hours": uploads.REVIEW_HOURS}


@app.get("/api/admin/reviews/{attempt_id}")
def admin_review_detail(attempt_id: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """評審詳情：簡報、成品與過程文件（簽名查看鏈接）、說明、公開評分表、AI 預檢參考。"""
    try:
        return review.detail(c, attempt_id)
    except att.TestError as e:
        raise HTTPException(e.code, e.msg)


@app.post("/api/admin/reviews/{attempt_id}")
def admin_review_submit(attempt_id: int, body: ReviewSubmitIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """寫評審結果（管理員評審）；通過則重算狀態階梯；記操作日誌。"""
    with get_engine().begin() as c:
        try:
            return review.submit(c, attempt_id, body.model_dump(), a.actor, "admin", a.ip)
        except att.TestError as e:
            raise HTTPException(e.code, e.msg)


# ---------------- M5-2 學習鏈接接口（2026-12-01，PRD F-LNK-1/2/3/5） ----------------

from . import linkcheck, links  # noqa: E402


class LinkAddIn(BaseModel):
    """新增學習鏈接：鏈接、標題、語言、時長（秒）、是否免費、推薦理由。"""

    url: str = Field(..., min_length=8, max_length=1000)
    title: str = Field(..., max_length=200)
    lang: str = Field(..., max_length=8)
    duration_sec: int
    is_free: bool = True
    reason: str = Field(..., max_length=600)


class LinkVoteIn(BaseModel):
    """投票：1 讚、-1 踩、0 撤回。"""

    value: int


class LinkReportIn(BaseModel):
    """舉報：原因 ad／dead／off_topic／other，可附說明。"""

    reason: str = Field(..., max_length=12)
    note: str = Field("", max_length=200)


class GoalIn(BaseModel):
    """加入或移出目標。"""

    in_goal: bool


def _link_call(fn, script: str):
    """在事務內執行鏈接操作，把 LinkApiError 轉成 HTTP 錯誤（detail 帶 code 和中文提示）。"""
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except links.LinkApiError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@app.get("/api/skills/{code}/links")
def skill_links(code: str, script: str = ScriptQ, user=Depends(auth.optional_user)) -> dict:
    """技能的學習鏈接：新推薦／推薦／已下沉三區、我的票、我的待審鏈接、權限（不需登錄）。"""
    return _link_call(lambda c: links.list_for_skill(c, code[:16], user.id if user else None), script)


@app.post("/api/skills/{code}/links")
def skill_link_add(code: str, body: LinkAddIn, bg: BackgroundTasks, script: str = ScriptQ,
                   user=Depends(auth.current_user)) -> dict:
    """新增學習鏈接（該技能達平台初評或以上；欄位校驗、引流攔截、查重、每日上限）；返回後後台做 AI 切題判斷。"""
    out = _link_call(lambda c: {"link": links.add(c, user.id, code[:16], body.url, body.title, body.lang,
                                                  body.duration_sec, body.is_free, body.reason)}, script)
    bg.add_task(linkcheck.check_topic_bg, out["link"]["id"])
    return out


@app.put("/api/skills/{code}/goal")
def skill_goal(code: str, body: GoalIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """把技能加入或移出目標（投票資格之一）。"""
    return _link_call(lambda c: links.set_goal(c, user.id, code[:16], body.in_goal), script)


@app.post("/api/links/{link_id}/vote")
def link_vote(link_id: int, body: LinkVoteIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """投票（已登錄且加入目標；可改可撤；已驗證一票算 2）。"""
    return _link_call(lambda c: links.vote(c, user.id, link_id, body.value), script)


@app.post("/api/links/{link_id}/view")
def link_view(link_id: int, user=Depends(auth.optional_user)) -> dict:
    """點開鏈接：登錄用戶記看過；返回跳轉地址。"""
    return _link_call(lambda c: links.view(c, user.id if user else None, link_id), "hant")


@app.post("/api/links/{link_id}/report")
def link_report(link_id: int, body: LinkReportIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """舉報（每人每鏈接一次；達閾值自動隱藏待後台處理）。"""
    return _link_call(lambda c: links.report(c, user.id, link_id, body.reason, body.note), script)


class LinkFavIn(BaseModel):
    """收藏或取消收藏。"""

    on: bool


@app.post("/api/links/{link_id}/favorite")
def link_favorite(link_id: int, body: LinkFavIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """收藏／取消收藏學習鏈接（M5-5；貢獻者被收藏記積分流水，不展示）。"""
    return _link_call(lambda c: links.favorite(c, user.id, link_id, body.on), script)


@app.get("/api/me/favorites")
def my_link_favorites(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我收藏的學習鏈接（只列仍在展示的）。"""
    return _link_call(lambda c: links.my_favorites(c, user.id), script)


# ---------------- M5-3 學習鏈接後台處理（2026-12-01，PRD F-LNK-5） ----------------

class LinkReviewIn(BaseModel):
    """後台處理隱藏鏈接：restore 恢復展示／remove 移除。"""

    action: str = Field(..., pattern="^(restore|remove)$")


@app.get("/api/admin/links")
def admin_links(status: str = Query("hidden", pattern="^(active|hidden|removed)$"),
                a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """後台列鏈接（默認待處理的隱藏鏈接：舉報達閾值或 AI 判不切題）。"""
    return {"items": linkcheck.admin_list(c, status)}


@app.post("/api/admin/links/{link_id}/review")
def admin_link_review(link_id: int, body: LinkReviewIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """後台恢復或移除鏈接（記操作日誌）。"""
    with get_engine().begin() as c:
        try:
            r = linkcheck.admin_review(c, link_id, body.action)
        except LookupError:
            raise HTTPException(404, "链接不存在")
        qbank.audit(c, a.actor, "links." + body.action, f"l{link_id}", {}, a.ip)
        return r


# ---- M10-1（2026-12-02）：應用內注銷帳號（隱私政策第八部分）；二次確認後立即刪除／匿名化 ----
from . import account  # noqa: E402


class DeleteAccountIn(BaseModel):
    """注銷確認：confirm 須為「注销」。"""

    confirm: str = Field(..., max_length=8)


@app.post("/api/me/delete")
def me_delete(body: DeleteAccountIn, user=Depends(auth.current_user)) -> dict:
    """注銷當前帳號：刪除帳號、作答、上傳、生成等全部個人信息，公開學習鏈接匿名化；不可恢復。"""
    if body.confirm.strip() != account.CONFIRM_TEXT:
        raise HTTPException(400, "请确认注销")
    with get_engine().begin() as c:
        account.delete_account(c, user.id, MEDIA_ROOT)
    return {"ok": True}


# ---- M6-1（2026-12-02）：同行評審員資格（F-REV-1／2／7）；校準、派單在 M6-2 起 ----
from . import reviewers  # noqa: E402


def _rv_call(fn, script: str = "hant"):
    """在事務內執行評審員資格操作，把 ReviewerError 轉成 HTTP 錯誤（detail 帶 code 和中文提示）。"""
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except reviewers.ReviewerError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@app.get("/api/me/reviewer")
def me_reviewer(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我的評審資格：已達平台初評或以上、或已有授權的技能，逐項給可否申請、授權狀態、技能切換門檻進度。"""
    return _rv_call(lambda c: reviewers.overview(c, user.id), script)


@app.post("/api/me/reviewer/{code}/apply")
def me_reviewer_apply(code: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """申請成為某技能評審員（之後須通過校準考核才可接單）。"""
    return _rv_call(lambda c: reviewers.apply(c, user.id, code[:16]), script)


class SeedGrantIn(BaseModel):
    """後台授權種子評審：用戶 id、技能、核實依據（必填）。"""

    user_id: int
    skill_code: str = Field(..., max_length=16)
    note: str = Field(..., max_length=200)


class ReviewerActionIn(BaseModel):
    """後台評審員操作：suspend／revoke／restore／senior_on／senior_off，可附備註。"""

    action: str = Field(..., pattern="^(suspend|revoke|restore|senior_on|senior_off)$")
    note: str = Field("", max_length=200)


@app.get("/api/admin/reviewers")
def admin_reviewers(skill: str | None = Query(None, max_length=16),
                    status: str | None = Query(None, pattern="^(calibrating|active|suspended|revoked)$"),
                    a: AdminCtx = Depends(admin_required)) -> dict:
    """後台評審員名單及各技能同行評審切換門檻進度。"""
    return _rv_call(lambda c: reviewers.admin_list(c, skill, status))


@app.post("/api/admin/reviewers/seed")
def admin_reviewer_seed(body: SeedGrantIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """授權種子評審（待校準；記操作日誌）。"""
    return _rv_call(lambda c: reviewers.seed_grant(c, body.user_id, body.skill_code, a.actor, body.note, a.ip))


@app.post("/api/admin/reviewers/{user_id}/{code}")
def admin_reviewer_action(user_id: int, code: str, body: ReviewerActionIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """暫停、撤銷、恢復評審員或設／取消資深（記操作日誌）。"""
    return _rv_call(lambda c: reviewers.admin_action(c, user_id, code[:16], body.action, a.actor, body.note, a.ip))


# ---- M6-2（2026-12-02）：評審員校準考核（F-REV-1／2） ----
from . import calibration  # noqa: E402


class CalibAnswerIn(BaseModel):
    """校準考核一份作品的評審答卷：與正式評審同格式（評分表逐條級別＋理由、成品逐項符合＋理由、總評）。"""

    criteria: list = Field(default_factory=list, max_length=20)
    deliverables: list = Field(default_factory=list, max_length=20)
    summary: str = Field("", max_length=2000)


class CalibWorkIn(BaseModel):
    """後台標定校準作品：答卷 id；criteria／deliverables 不填則取原評審結果為標準答案。"""

    attempt_id: int
    criteria: list[int] | None = Field(None, max_length=20)
    deliverables: list[bool] | None = Field(None, max_length=20)
    note: str = Field("", max_length=200)


class CalibWorkActiveIn(BaseModel):
    """後台停用／啟用校準作品。"""

    active: bool


@app.get("/api/me/reviewer/{code}/calibration")
def me_calib_status(code: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """校準狀態：能否開考、進行中考核、上次結果、重考時間、規則。"""
    return _rv_call(lambda c: calibration.status(c, user.id, code[:16]), script)


@app.post("/api/me/reviewer/{code}/calibration")
def me_calib_start(code: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """開始校準考核（已有進行中的則續做）。"""
    return _rv_call(lambda c: calibration.start(c, user.id, code[:16]), script)


@app.post("/api/me/calibration/{exam_id}/finish")
def me_calib_finish(exam_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """交卷並判定；通過則轉為可接單。"""
    return _rv_call(lambda c: calibration.finish(c, user.id, exam_id), script)


@app.get("/api/me/calibration/{exam_id}/{no}")
def me_calib_work(exam_id: int, no: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """校準考核第 no 份作品的匿名評審材料和本人已填答卷。"""
    return _rv_call(lambda c: calibration.work(c, user.id, exam_id, no), script)


@app.post("/api/me/calibration/{exam_id}/{no}")
def me_calib_answer(exam_id: int, no: int, body: CalibAnswerIn, script: str = ScriptQ,
                    user=Depends(auth.current_user)) -> dict:
    """保存第 no 份的評審答卷（交卷前可回改）。"""
    return _rv_call(lambda c: calibration.answer(c, user.id, exam_id, no, body.model_dump()), script)


@app.get("/api/admin/calibration/works")
def admin_calib_works(skill: str | None = Query(None, max_length=16), a: AdminCtx = Depends(admin_required)) -> dict:
    """後台校準作品列表（含標準答案）及各技能可用數。"""
    return _rv_call(lambda c: calibration.admin_works(c, skill))


@app.post("/api/admin/calibration/works")
def admin_calib_add(body: CalibWorkIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """標定校準作品（記操作日誌）。"""
    std = {"criteria": body.criteria, "deliverables": body.deliverables} if body.criteria is not None else None
    return _rv_call(lambda c: calibration.add_work(c, body.attempt_id, a.actor, std, body.note, a.ip))


@app.post("/api/admin/calibration/works/{work_id}")
def admin_calib_active(work_id: int, body: CalibWorkActiveIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """停用／啟用校準作品（記操作日誌）。"""
    return _rv_call(lambda c: calibration.set_work_active(c, work_id, body.active, a.actor, a.ip))


@app.get("/api/admin/calibration/exams")
def admin_calib_exams(skill: str | None = Query(None, max_length=16), a: AdminCtx = Depends(admin_required)) -> dict:
    """後台校準考核記錄（最近 200 條）。"""
    return _rv_call(lambda c: {"items": calibration.admin_exams(c, skill)})


# ---- M6-3（2026-12-02）：同行評審派單（F-REV-3／4／6） ----
from . import dispatch  # noqa: E402


@app.get("/api/me/review-tasks")
def me_review_tasks(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我的評審任務（匿名：不含考生信息、不區分標準作品）。"""
    return _rv_call(lambda c: dispatch.my_tasks(c, user.id), script)


@app.get("/api/admin/review-assignments")
def admin_review_assignments(attempt: int | None = Query(None, ge=1),
                             status: str | None = Query(None, pattern="^(assigned|submitted|expired|recalled|cancelled)$"),
                             a: AdminCtx = Depends(admin_required)) -> dict:
    """後台派單列表（最近 500 條）。"""
    return _rv_call(lambda c: dispatch.admin_list(c, attempt, status))


@app.post("/api/admin/review-assignments/sweep")
def admin_review_sweep(a: AdminCtx = Depends(admin_required)) -> dict:
    """立即巡檢一次（取消、回收超時、補派、派新單）；記操作日誌。"""
    def run(c):
        r = dispatch.sweep(c)
        qbank.audit(c, a.actor, "dispatch.sweep", "", r, a.ip)
        return r
    return _rv_call(run)


# ---- M6-4（2026-12-02）：同行評審提交與結論（F-REV-4／5） ----
from . import peer_review  # noqa: E402


class PeerReviewIn(BaseModel):
    """同行評審答卷：評分表逐條級別＋理由、成品逐項符合＋理由、總評；可選圈點和「嚴重不合格」（須寫原因）。"""

    criteria: list = Field(default_factory=list, max_length=20)
    deliverables: list = Field(default_factory=list, max_length=20)
    summary: str = Field("", max_length=2000)
    marks: list = Field(default_factory=list, max_length=peer_review.MARKS_MAX)
    severe: bool = False
    severe_reason: str = Field("", max_length=1000)


@app.get("/api/me/review-tasks/{task_id}")
def me_review_task(task_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """評審頁材料（匿名）；已提交的附本人答卷和 AI 預檢。"""
    return _rv_call(lambda c: peer_review.task(c, user.id, task_id), script)


@app.post("/api/me/review-tasks/{task_id}")
def me_review_submit(task_id: int, body: PeerReviewIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """提交評審（只能一次）；提交後返回 AI 預檢供參考。"""
    return _rv_call(lambda c: peer_review.submit(c, user.id, task_id, body.model_dump()), script)


# ---- M6-5（2026-12-02）：同行評審申訴與質量控制（F-REV-5／6） ----
from . import review_qc  # noqa: E402


class AppealIn(BaseModel):
    """考生申訴：理由 10–1000 字。"""

    reason: str = Field(..., max_length=1000)


class AppealResolveIn(BaseModel):
    """管理員仲裁：uphold（申訴成立改判通過）／reject（維持原結論），回覆必填（下發給考生）。"""

    action: str = Field(..., pattern="^(uphold|reject)$")
    reply: str = Field(..., max_length=1000)


class SpotCheckIn(BaseModel):
    """管理員抽查結論：ok／bad（bad 須寫備註）。"""

    verdict: str = Field(..., pattern="^(ok|bad)$")
    note: str = Field("", max_length=1000)


@app.post("/api/test/attempts/{aid}/appeal")
def attempt_appeal(aid: int, body: AppealIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """對同行評審判未通過的作品申訴（每份一次、出結果後 7 天內）。"""
    return _rv_call(lambda c: review_qc.appeal(c, user.id, aid, body.reason), script)


@app.get("/api/admin/appeals")
def admin_appeals(status: str | None = Query(None, pattern="^(open|upheld|rejected)$"),
                  a: AdminCtx = Depends(admin_required)) -> dict:
    """後台申訴列表（待仲裁在前）。"""
    return _rv_call(lambda c: review_qc.admin_appeals(c, status))


@app.post("/api/admin/appeals/{appeal_id}")
def admin_appeal_resolve(appeal_id: int, body: AppealResolveIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """仲裁申訴（記操作日誌）。"""
    return _rv_call(lambda c: review_qc.resolve(c, appeal_id, body.action, body.reply, a.actor, a.ip))


@app.get("/api/admin/review-quality")
def admin_review_quality(skill: str | None = Query(None, max_length=16), a: AdminCtx = Depends(admin_required)) -> dict:
    """評審質量分與串通疑點。"""
    return _rv_call(lambda c: review_qc.quality_report(c, skill))


@app.get("/api/admin/spotchecks")
def admin_spotchecks(week: str | None = Query(None, pattern=r"^\d{4}-W\d{2}$"), a: AdminCtx = Depends(admin_required)) -> dict:
    """每週抽查列表（默認上週；首次查看時抽樣）。"""
    return _rv_call(lambda c: review_qc.spot_sample(c, week))


@app.post("/api/admin/spotchecks/{spot_id}")
def admin_spotcheck(spot_id: int, body: SpotCheckIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """記錄抽查結論（記操作日誌）。"""
    return _rv_call(lambda c: review_qc.spot_check(c, spot_id, body.verdict, body.note, a.actor, a.ip))


# ---------------- M7-1 技能卡（本人視角、可見範圍；2026-12-02，F-CARD） ----------------
from . import card  # noqa: E402


def _card_call(fn, script: str = "hant"):
    """在事務內執行技能卡操作，把 CardError 轉成 HTTP 錯誤。"""
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except card.CardError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


class CardVisIn(BaseModel):
    employer_visible: bool | None = None
    works_peer_visible: bool | None = None


@app.get("/api/me/card")
def me_card(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人技能卡：全部狀態、各來源明細、評審要點、市場依據、下一步、重新驗證提示、作品、可見範圍。"""
    return _card_call(lambda c: card.mine(c, user.id), script)


@app.put("/api/me/card/{code}/visibility")
def me_card_visibility(code: str, body: CardVisIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """設置某項技能的可見範圍（對授權僱主顯示、作品開放給同行）。"""
    return _card_call(lambda c: card.set_visibility(c, user.id, code[:16], body.model_dump()), script)



# ---------------- M8-10 身份展示（2026-12-02，F-PTS） ----------------
class BadgesVisIn(BaseModel):
    employer_visible: bool


@app.get("/api/me/badges")
def me_badges(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人身份：評審員／資深評審／種子評審、幫扶成功數、已驗證工作身份，及「對雇主顯示身份」開關。"""
    from . import badges
    return _card_call(lambda c: badges.mine(c, user.id), script)


@app.put("/api/me/badges")
def me_badges_set(body: BadgesVisIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """設置身份是否出現在僱主視角（分享鏈接、wylao），默認關。"""
    from . import badges
    return _card_call(lambda c: badges.set_employer_visible(c, user.id, body.employer_visible), script)


# ---------------- M12-2 實力勳章與稱號（2026-12-07） ----------------
class TitleIn(BaseModel):
    key: str | None = None


def _honor_call(fn, script: str = "hant"):
    """在事務內執行勳章操作，把 HonorError 轉成 HTTP 錯誤。"""
    from . import honors
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except honors.HonorError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@app.get("/api/me/honors")
def me_honors(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人實力勳章牆：路線星級、技能勳章顏色與 ★、全站獲得率、先驅、可佩戴稱號。"""
    from . import honors
    return _honor_call(lambda c: honors.mine(c, user.id), script)


def _renew_call(fn, script: str):
    from . import renewals
    try:
        with get_engine().begin() as c:
            return _out(fn(renewals, c), script)
    except renewals.RenewError as e:
        raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


class RenewIn(BaseModel):
    answers: list[int] = Field(max_length=5)


@app.get("/api/me/renewals/{code}")
def me_renewal(code: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """M17-6：某技能的補新題（不含答案）。"""
    return _renew_call(lambda r, c: r.paper(c, user.id, code), script)


@app.post("/api/me/renewals/{code}")
def me_renewal_submit(code: str, body: RenewIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """M17-6：交補新答案，全對後勳章標新版本。"""
    return _renew_call(lambda r, c: r.submit(c, user.id, code, body.answers), script)


@app.put("/api/me/title")
def me_title_set(body: TitleIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """佩戴稱號（key 為空＝取下）；只能佩戴已獲得的稱號。"""
    from . import honors
    return _honor_call(lambda c: honors.set_title(c, user.id, (body.key or "")[:32] or None), script)


# ---------------- M12-4 全站總榜（2026-12-07） ----------------
class RankHiddenIn(BaseModel):
    hidden: bool


def _board_call(fn, script: str = "hant"):
    """在事務內執行總榜操作，把 BoardError 轉成 HTTP 錯誤。"""
    from . import leaderboard
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except leaderboard.BoardError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@app.get("/api/leaderboard/{route}")
def leaderboard_get(route: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """某技能路線全站總榜（不分國家）：總人數、本人名次、前 50 名（人數 ≥ 20 才列）。"""
    from . import leaderboard
    return _board_call(lambda c: leaderboard.board(c, route[:16], user.id), script)


@app.get("/api/me/ranks")
def me_ranks(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人各路線名次摘要與隱藏狀態。"""
    from . import leaderboard
    return _board_call(lambda c: leaderboard.my_ranks(c, user.id), script)


@app.put("/api/me/rank-hidden")
def me_rank_hidden(body: RankHiddenIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """隱藏／公開本人總榜名次（隱藏後仍計入總人數）。"""
    from . import leaderboard
    return _board_call(lambda c: leaderboard.set_hidden(c, user.id, body.hidden), script)


# ---------------- M12-5 努力線（2026-12-07） ----------------
class DailyGoalIn(BaseModel):
    goal: int = Field(..., ge=1, le=1000)


def _effort_call(fn, script: str = "hant"):
    """在事務內執行努力線操作，把 EffortError 轉成 HTTP 錯誤。"""
    from . import effort
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except effort.EffortError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@app.get("/api/me/effort")
def me_effort(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """努力線總覽：XP、角色等級、今日目標、連續天數、近 7 天、日常成就（先補記本人新事件）。"""
    from . import effort
    return _effort_call(lambda c: effort.summary(c, user.id), script)


@app.put("/api/me/daily-goal")
def me_daily_goal(body: DailyGoalIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """設置每日目標 XP（10／20／30／50）。"""
    from . import effort
    return _effort_call(lambda c: effort.set_goal(c, user.id, body.goal), script)


@app.get("/api/weekly/{route}")
def weekly_board(route: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """M12-5（c）某技能路線本週挑戰週榜（努力線 XP，不分國家）。"""
    from . import weekly
    return _board_call(lambda c: weekly.board(c, route[:16], user.id), script)


@app.get("/api/me/weekly")
def me_weekly(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """M12-5（c）本人本週各路線挑戰進度。"""
    from . import weekly
    return _board_call(lambda c: weekly.my_weekly(c, user.id), script)


# ---------------- M12-3 榮耀分享卡與公開驗證（2026-12-07） ----------------
import json  # noqa: E402

from fastapi import Response  # noqa: E402


class HonorShareIn(BaseModel):
    kind: str = Field(..., pattern="^(skill|stars|pioneer)$")
    ref: str = Field(..., min_length=1, max_length=16)


def _hs_call(fn, script: str = "hans"):
    """在事務內執行分享操作，把 ShareError 轉成 HTTP 錯誤。"""
    from . import honor_share
    with get_engine().begin() as c:
        try:
            out = fn(c)
            return _out(out, script) if isinstance(out, dict) else out
        except honor_share.ShareError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


def _public_headers(response) -> None:
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Referrer-Policy"] = "no-referrer"


@app.post("/api/me/honors/share")
def me_honor_share(body: HonorShareIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """為本人已獲得的榮耀生成公開驗證鏈接與分享圖地址（同一榮耀重複點返回同一條）。"""
    from . import honor_share
    return _hs_call(lambda c: honor_share.share(c, user.id, body.kind, body.ref), script)


@app.get("/api/me/honors/shares")
def me_honor_shares(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人已分享（未撤回）的榮耀。"""
    from . import honor_share
    return _hs_call(lambda c: honor_share.mine(c, user.id), script)


@app.delete("/api/me/honors/share/{token}")
def me_honor_share_revoke(token: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """撤回一條公開驗證（驗證頁和分享圖隨即失效）。"""
    from . import honor_share
    return _hs_call(lambda c: honor_share.revoke(c, user.id, token[:32]), script)


@app.get("/api/badge/issuer")
def badge_issuer(response: Response) -> dict:
    """Open Badges 3.0 發行方 Profile。"""
    from . import honor_share
    response.headers["Cache-Control"] = "public, max-age=3600"
    return honor_share.issuer_profile()


@app.get("/api/badge/{token}")
def badge_public(token: str, response: Response, script: str = ScriptQ) -> dict:
    """公開勳章驗證頁數據（不需登錄；noindex、不緩存）；撤回或已不達到返回 410。"""
    from . import honor_share
    _public_headers(response)
    response.headers["Cache-Control"] = "no-store"
    return _hs_call(lambda c: honor_share.public_view(c, token), script)


@app.get("/api/badge/{token}/ob3")
def badge_ob3(token: str, script: str = ScriptQ):
    """Open Badges 3.0 OpenBadgeCredential（JSON-LD，暫未簽名）。"""
    from . import honor_share
    d = _hs_call(lambda c: honor_share.ob3(c, token), script)
    return Response(json.dumps(d, ensure_ascii=False), media_type="application/ld+json",
                    headers={"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "no-store"})


@app.get("/api/badge/{token}/image")
def badge_image(token: str, fmt: str = Query("v", pattern="^(v|s)$")):
    """公開分享圖 PNG（豎版 v 1080×1920／方版 s 1080×1080），失效返回 410；短緩存 5 分鐘。"""
    from . import honor_share
    png = _hs_call(lambda c: honor_share.card_png(c, token, fmt))
    return Response(png, media_type="image/png",
                    headers={"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "public, max-age=300"})


# ---------------- M7-3 技能卡分享鏈接（2026-12-02，F-CARD） ----------------
from fastapi import Response  # noqa: E402


class CardShareIn(BaseModel):
    days: int | None = None


@app.get("/api/me/card/share")
def me_card_share(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人當前有效的分享鏈接（含訪問次數、有效期）。"""
    return _card_call(lambda c: card.share_get(c, user.id), script)


@app.post("/api/me/card/share")
def me_card_share_create(body: CardShareIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """生成分享鏈接（默認 30 天；新建即撤回舊鏈接，每人同時 1 條）。"""
    return _card_call(lambda c: card.share_create(c, user.id, body.days), script)


@app.delete("/api/me/card/share")
def me_card_share_revoke(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """撤回分享鏈接。"""
    return _card_call(lambda c: card.share_revoke(c, user.id), script)


@app.get("/api/card/share/{token}")
def card_share_public(token: str, response: Response, script: str = ScriptQ) -> dict:
    """公開只讀技能卡（僱主視角，不需登錄；noindex、不緩存；每次打開計 1 次訪問）。"""
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return _card_call(lambda c: card.share_view(c, token), script)


# ---------------- M7-4 wylao 對接（2026-12-02，F-WYL） ----------------
import json  # noqa: E402

from fastapi import Request  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402

from . import wylao  # noqa: E402


def _wy_call(fn, script: str = "hans"):
    """在事務內執行 wylao 對接操作，把 WylaoError 轉成 HTTP 錯誤。"""
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except wylao.WylaoError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


class WylaoGrantIn(BaseModel):
    agree: bool = False


@app.get("/api/me/wylao")
def me_wylao(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人的 wylao 授權狀態（授權碼、讀取次數）和同意文本。"""
    return _wy_call(lambda c: wylao.grant_get(c, user.id), script)


@app.post("/api/me/wylao")
def me_wylao_grant(body: WylaoGrantIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """授權 wylao 讀取技能卡（須勾選同意；重新授權會更換授權碼）。"""
    return _wy_call(lambda c: wylao.grant_create(c, user.id, body.agree), script)


@app.delete("/api/me/wylao")
def me_wylao_revoke(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """撤回 wylao 授權。"""
    return _wy_call(lambda c: wylao.grant_revoke(c, user.id), script)


async def _wy_auth(request: Request) -> tuple[bytes, dict | None]:
    """校驗 wylao HMAC 簽名；返回 (原始請求體, 解析後 JSON 或 None)。"""
    body = await request.body()
    try:
        wylao.verify(request.headers.get("X-Wylao-Timestamp"), request.headers.get("X-Wylao-Signature"),
                     request.method, request.url.path, body)
    except wylao.WylaoError as e:
        raise HTTPException(e.status, {"code": e.code, "msg": e.msg})
    if not body:
        return body, None
    try:
        return body, json.loads(body)
    except ValueError:
        raise HTTPException(400, {"code": "bad_json", "msg": "请求体不是 JSON"})


@app.get("/api/wylao/v1/card")
async def wylao_card(request: Request, response: Response, candidate_ref: str = "") -> dict:
    """W1：wylao 按授權碼讀取候選人技能卡（僱主視角）；簽名路徑不含查詢串。"""
    await _wy_auth(request)
    response.headers["Cache-Control"] = "no-store"
    return await run_in_threadpool(_wy_call, lambda c: wylao.card_for(c, candidate_ref))


@app.post("/api/wylao/v1/interview-checks")
async def wylao_interview(request: Request) -> dict:
    """W2：回寫面試技能核實（確認／未達到／沒有考察；一場一評，每場最多 5 項）。"""
    _, d = await _wy_auth(request)
    return await run_in_threadpool(_wy_call, lambda c: wylao.write_checks(c, "interview", d))


@app.post("/api/wylao/v1/onboard-checks")
async def wylao_onboard(request: Request) -> dict:
    """W4：回寫入職回訪（勝任／不勝任；每個個案每項一次）。"""
    _, d = await _wy_auth(request)
    return await run_in_threadpool(_wy_call, lambda c: wylao.write_checks(c, "onboard", d))


# ---- M8-2（2026-12-02）：社群內容（PRD 4.7 F-COM）：帖子、回覆、舉報、常見問題、後台處理 ----
from . import community  # noqa: E402


class PostIn(BaseModel):
    """發帖：技能、類型 qa／share／critique、標題、正文。"""

    skill_code: str = Field(..., max_length=16)
    kind: str = Field(..., max_length=12)
    title: str = Field(..., max_length=200)
    body: str = Field(..., max_length=6000)
    group_id: int | None = None  # M8-4：發到學習小組（須是組員；技能取小組的）


class ReplyIn(BaseModel):
    """回覆正文。"""

    body: str = Field(..., max_length=3000)


class ComReportIn(BaseModel):
    """舉報：原因 ad／abuse／leak／off_topic／other，可附說明。"""

    reason: str = Field(..., max_length=12)
    note: str = Field("", max_length=200)


def _com_call(fn, script: str):
    """在事務內執行社群操作，把 CommunityError 轉成 HTTP 錯誤（detail 帶 code 和中文提示）。"""
    with get_engine().begin() as c:
        try:
            return _out(fn(c), script)
        except community.CommunityError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@app.get("/api/community/posts")
def com_posts(skill: str | None = Query(None, max_length=16), kind: str | None = Query(None, max_length=12),
              mine: bool = False, page: int = Query(1, ge=1, le=500), group: int | None = None,
              script: str = ScriptQ, user=Depends(auth.optional_user)) -> dict:
    """社群帖子列表（按技能、類型篩選；mine 看自己的含審核中；不需登錄）；group 看學習小組內帖子（須是組員）。"""
    return _com_call(lambda c: community.list_posts(c, user.id if user else None, skill, kind, mine, page, group),
                     script)


@app.post("/api/community/posts")
def com_post_add(body: PostIn, bg: BackgroundTasks, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """發帖（需登錄；引流攔截、每日上限）；先審後發，返回後後台做 AI 預審。"""
    out = _com_call(lambda c: {"post": community.create_post(c, user.id, body.skill_code, body.kind,
                                                             body.title, body.body, group_id=body.group_id)}, script)
    bg.add_task(community.moderate_bg, "post", out["post"]["id"])
    return out


@app.get("/api/community/posts/{post_id}")
def com_post_get(post_id: int, script: str = ScriptQ, user=Depends(auth.optional_user)) -> dict:
    """帖子詳情與回覆（未發佈的只作者可見）。"""
    return _com_call(lambda c: community.get_post(c, user.id if user else None, post_id), script)


@app.delete("/api/community/posts/{post_id}")
def com_post_del(post_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除自己的帖子（連同其下回覆）。"""
    return _com_call(lambda c: community.delete_own(c, user.id, "post", post_id), script)


@app.post("/api/community/posts/{post_id}/replies")
def com_reply_add(post_id: int, body: ReplyIn, bg: BackgroundTasks, script: str = ScriptQ,
                  user=Depends(auth.current_user)) -> dict:
    """回覆已發佈的帖子（需登錄）；先審後發。"""
    out = _com_call(lambda c: {"reply": community.create_reply(c, user.id, post_id, body.body)}, script)
    bg.add_task(community.moderate_bg, "reply", out["reply"]["id"])
    return out


@app.delete("/api/community/replies/{reply_id}")
def com_reply_del(reply_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除自己的回覆。"""
    return _com_call(lambda c: community.delete_own(c, user.id, "reply", reply_id), script)


@app.post("/api/community/{target}/{target_id}/report")
def com_report(target: str, target_id: int, body: ComReportIn, script: str = ScriptQ,
               user=Depends(auth.current_user)) -> dict:
    """舉報帖子（target=post）或回覆（target=reply）：每人每條一次，達 3 人自動隱藏待後台。"""
    return _com_call(lambda c: community.report(c, user.id, target, target_id, body.reason, body.note), script)


@app.get("/api/skills/{code}/faq")
def skill_faq(code: str, script: str = ScriptQ) -> dict:
    """技能的常見問題（管理員從技能問答中標記；不需登錄）。"""
    return _com_call(lambda c: community.faq(c, code[:16]), script)


class ComReviewIn(BaseModel):
    """後台處理社群內容：approve 發佈／remove 移除。"""

    action: str = Field(..., pattern="^(approve|remove)$")


class FaqIn(BaseModel):
    """標為或取消常見問題。"""

    on: bool


@app.get("/api/admin/community")
def admin_community(status: str = Query("pending", pattern="^(pending|hidden|active|removed)$"),
                    a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """後台列社群內容（默認 pending：AI 未出結論或不可用，待人工）。"""
    return community.admin_list(c, status)


@app.post("/api/admin/community/{target}/{target_id}/review")
def admin_community_review(target: str, target_id: int, body: ComReviewIn,
                           a: AdminCtx = Depends(admin_required)) -> dict:
    """後台發佈或移除帖子／回覆（記操作日誌）。"""
    if target not in ("post", "reply"):
        raise HTTPException(404, "对象不存在")
    with get_engine().begin() as c:
        try:
            r = community.admin_review(c, target, target_id, body.action)
        except LookupError:
            raise HTTPException(404, "内容不存在")
        qbank.audit(c, a.actor, "community." + body.action, f"{target}:{target_id}", {}, a.ip)
        return r


@app.post("/api/admin/community/posts/{post_id}/faq")
def admin_community_faq(post_id: int, body: FaqIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """後台把已發佈的技能問答標為／取消常見問題。"""
    with get_engine().begin() as c:
        try:
            r = community.admin_set_faq(c, post_id, body.on)
        except LookupError:
            raise HTTPException(404, "帖子不存在")
        except ValueError as e:
            raise HTTPException(400, str(e))
        qbank.audit(c, a.actor, "community.faq", f"post:{post_id}", {"on": body.on}, a.ip)
        return r


# ---- M8-4（2026-12-02）：學習小組（PRD 4.7 F-COM，3–5 人；組內帖子走社群接口的 group 參數）----
from . import groups  # noqa: E402


class GroupIn(BaseModel):
    """建組：技能、組名（2–20 字）、簡介（≤200 字）。"""

    skill_code: str = Field(..., max_length=16)
    name: str = Field(..., max_length=60)
    intro: str = Field("", max_length=600)


class GroupJoinIn(BaseModel):
    """憑邀請碼加入。"""

    code: str = Field(..., max_length=20)


@app.get("/api/groups/mine")
def group_mine(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我當前所在的學習小組。"""
    return _com_call(lambda c: groups.mine(c, user.id), script)


@app.post("/api/groups")
def group_create(body: GroupIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """建學習小組（自己為組長）；每人最多同時 3 個小組。"""
    return _com_call(lambda c: {"group": groups.create(c, user.id, body.skill_code, body.name, body.intro)}, script)


@app.get("/api/groups/preview")
def group_preview(code: str = Query(..., max_length=20), script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """憑邀請碼預覽小組（加入前確認）。"""
    return _com_call(lambda c: {"group": groups.preview(c, user.id, code)}, script)


@app.post("/api/groups/join")
def group_join(body: GroupJoinIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """憑邀請碼加入小組（最多 5 人）。"""
    return _com_call(lambda c: {"group": groups.join(c, user.id, body.code)}, script)


@app.get("/api/groups/{group_id}")
def group_get(group_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """小組詳情（只組員）。"""
    return _com_call(lambda c: {"group": groups.get(c, user.id, group_id)}, script)


@app.post("/api/groups/{group_id}/leave")
def group_leave(group_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """退出小組（組長退出轉給最早加入的組員，最後一人退出即解散）。"""
    return _com_call(lambda c: groups.leave(c, user.id, group_id), script)


@app.post("/api/groups/{group_id}/invite/reset")
def group_reset_code(group_id: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """組長重置邀請碼。"""
    return _com_call(lambda c: groups.reset_code(c, user.id, group_id), script)


# ---- M8-5（2026-12-02）：一對一幫扶（PRD 4.7 F-COM；憑帮扶码申請，幫扶者接受／拒絕，任一方結束，雙方留言）----
from . import mentoring  # noqa: E402


class MentorApplyIn(BaseModel):
    """申請幫扶：對方帮扶码、技能、說明（≤200 字）。"""

    code: str = Field(..., max_length=20)
    skill_code: str = Field(..., max_length=16)
    note: str = Field("", max_length=600)


class MentorMsgIn(BaseModel):
    """幫扶留言（1–500 字）。"""

    body: str = Field(..., max_length=1500)


@app.get("/api/mentor/mine")
def mentor_mine(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我的幫扶：帮扶码、我幫扶的、幫扶我的、成功數。"""
    return _com_call(lambda c: mentoring.mine(c, user.id), script)


@app.post("/api/mentor/code/reset")
def mentor_code_reset(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """重置我的帮扶码（舊碼即失效）。"""
    return _com_call(lambda c: {"code": mentoring.my_code(c, user.id, reset=True)}, script)


@app.get("/api/mentor/preview")
def mentor_preview(code: str = Query(..., max_length=20), script: str = ScriptQ,
                   user=Depends(auth.current_user)) -> dict:
    """憑帮扶码預覽可申請的技能。"""
    return _com_call(lambda c: mentoring.preview(c, user.id, code), script)


@app.post("/api/mentorships")
def mentorship_apply(body: MentorApplyIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """申請幫扶。"""
    return _com_call(lambda c: {"mentorship": mentoring.apply(c, user.id, body.code, body.skill_code, body.note)},
                     script)


@app.get("/api/mentorships/{mid}")
def mentorship_get(mid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """幫扶詳情與留言（只當事人）。"""
    return _com_call(lambda c: {"mentorship": mentoring.get(c, user.id, mid)}, script)


@app.post("/api/mentorships/{mid}/messages")
def mentorship_send(mid: int, body: MentorMsgIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """幫扶中留言。"""
    return _com_call(lambda c: mentoring.send(c, user.id, mid, body.body), script)


@app.post("/api/mentorships/{mid}/{action}")
def mentorship_action(mid: int, action: str, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """處理幫扶：accept／decline（幫扶者）、cancel（申請人）、end（任一方）。"""
    fn = {"accept": mentoring.accept, "decline": mentoring.decline, "cancel": mentoring.cancel,
          "end": mentoring.end}.get(action)
    if fn is None:
        raise HTTPException(404, {"code": "bad_action", "msg": "未知操作"})
    return _com_call(lambda c: {"mentorship": fn(c, user.id, mid)}, script)


# ---- M8-6（2026-12-02）：每月挑戰（PRD 4.7 F-COM；參加＝開一次正式作品驗證，之後走作品題頁面）----
from . import challenges  # noqa: E402


class ChallengeIn(BaseModel):
    """後台新建挑戰：標題、說明、作品題 id、開始和截止時間（ISO 8601 帶時區）。"""

    title: str = Field(..., max_length=120)
    intro: str = Field("", max_length=1200)
    question_id: int
    starts_at: str = Field(..., max_length=40)
    ends_at: str = Field(..., max_length=40)


@app.get("/api/challenges")
def challenge_list(script: str = ScriptQ, user=Depends(auth.optional_user)) -> dict:
    """已發佈的每月挑戰（不需登錄；登錄時附自己的參加狀態）。"""
    return _com_call(lambda c: challenges.list_public(c, user.id if user else None), script)


@app.get("/api/challenges/{cid}")
def challenge_get(cid: int, script: str = ScriptQ, user=Depends(auth.optional_user)) -> dict:
    """挑戰詳情（開始後含真實簡報）。"""
    return _com_call(lambda c: challenges.get(c, user.id if user else None, cid), script)


@app.post("/api/challenges/{cid}/join")
def challenge_join(cid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """參加挑戰＝開一次該題的作品驗證（受測試次數規則限制）；已參加則原樣返回。"""
    return _com_call(lambda c: challenges.join(c, user.id, cid), script)


@app.get("/api/admin/challenges")
def admin_challenges(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """後台列全部挑戰（含草稿、已取消和人數）。"""
    return challenges.admin_list(c)


@app.post("/api/admin/challenges")
def admin_challenge_create(body: ChallengeIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """後台新建挑戰（草稿）。"""
    with get_engine().begin() as c:
        try:
            r = challenges.admin_create(c, body.model_dump(), a.actor)
        except community.CommunityError as e:
            raise HTTPException(e.status, e.msg)
        qbank.audit(c, a.actor, "challenge.create", f"challenge:{r['id']}", {"question_id": body.question_id}, a.ip)
        return r


@app.post("/api/admin/challenges/{cid}/{action}")
def admin_challenge_set(cid: int, action: str, a: AdminCtx = Depends(admin_required)) -> dict:
    """後台發佈（publish）或取消（cancel）挑戰。"""
    with get_engine().begin() as c:
        try:
            r = challenges.admin_set(c, cid, action)
        except community.CommunityError as e:
            raise HTTPException(e.status, e.msg)
        qbank.audit(c, a.actor, "challenge." + action, f"challenge:{cid}", {}, a.ip)
        return r


# ---- M8-7（2026-12-02）：工作身份驗證①公司郵箱驗證碼（PRD 4.9 F-IDV；發信通道未開通時 503）----
from . import identity  # noqa: E402


class IdvEmailSendIn(BaseModel):
    """發公司郵箱驗證碼：郵箱、公司名（2–60 字）、崗位（1–30 字）。"""

    email: str = Field(..., max_length=200)
    company: str = Field(..., max_length=200)
    title: str = Field(..., max_length=100)


class IdvEmailVerifyIn(BaseModel):
    """核對公司郵箱驗證碼。"""

    email: str = Field(..., max_length=200)
    code: str = Field(..., max_length=12)


@app.get("/api/identity")
def idv_mine(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我的工作身份、各驗證方式是否開放、限制。"""
    return _com_call(lambda c: identity.mine(c, user.id), script)


@app.post("/api/identity/email/send")
def idv_email_send(body: IdvEmailSendIn, request: Request, script: str = ScriptQ,
                   user=Depends(auth.current_user)) -> dict:
    """發公司郵箱驗證碼（免費郵箱／學校郵箱拒絕；有頻率限制）。"""
    ip = auth.client_ip(request)
    return _com_call(lambda c: identity.send_email_code(c, user.id, body.email, body.company, body.title, ip), script)


@app.post("/api/identity/email/verify")
def idv_email_verify(body: IdvEmailVerifyIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """核對驗證碼，通過即新增已驗證工作身份。驗證碼錯誤時主事務回滾，錯誤次數另開事務記錄。"""
    try:
        return _com_call(lambda c: identity.verify_email(c, user.id, body.email, body.code), script)
    except HTTPException as e:
        if isinstance(e.detail, dict) and e.detail.get("code") == "bad_code":
            with get_engine().begin() as c:
                identity.record_bad_attempt(c, user.id, body.email)
        raise


# ---- M8-8（2026-12-02）：工作身份驗證②社保／強積金（上傳打碼截圖 → AI 識別參考 → 管理員確認；出結論即刪原件）----
from . import identity_proofs  # noqa: E402


class IdvProofSubmitIn(BaseModel):
    """提交社保／強積金證明：公司、崗位、類型、確認已打碼。"""

    company: str = Field(..., max_length=200)
    title: str = Field(..., max_length=100)
    kind: str = Field(..., max_length=12)
    masked: bool = False


@app.post("/api/identity/proof/files")
def idv_proof_add(file: UploadFile = File(...), script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """往證明草稿加一張截圖（只收圖片，重新編碼去掉定位等元數據）。"""
    return _com_call(lambda c: identity_proofs.add_file(c, user.id, file.filename or "", file.file, MEDIA_ROOT), script)


@app.delete("/api/identity/proof/files/{n}")
def idv_proof_remove_file(n: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪證明草稿裡的第 n 張截圖。"""
    return _com_call(lambda c: identity_proofs.remove_file(c, user.id, n, MEDIA_ROOT), script)


@app.post("/api/identity/proof/submit")
def idv_proof_submit(body: IdvProofSubmitIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """提交證明：新增「审核中」的工作身份，等管理員確認。"""
    return _com_call(lambda c: identity_proofs.submit(c, user.id, body.company, body.title, body.kind, body.masked),
                     script)


@app.get("/api/identity/proof/{pid}/file/{n}")
def idv_proof_file(pid: int, n: int, exp: int = Query(...), sig: str = Query(..., max_length=64)) -> FileResponse:
    """本人查看草稿截圖（短時簽名鏈接、不緩存）。"""
    with get_engine().begin() as c:
        try:
            p = identity_proofs.file_path(c, pid, n, exp, sig, MEDIA_ROOT)
        except community.CommunityError as e:
            raise HTTPException(e.status, e.msg)
    return FileResponse(p, media_type="image/jpeg", content_disposition_type="inline",
                        headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex",
                                 "X-Content-Type-Options": "nosniff"})


_IDPROOF_HTML = Path(__file__).parent / "static" / "idproof.html"


@app.get("/api/admin/idproof", response_class=HTMLResponse, include_in_schema=False)
def admin_idproof_page(request: Request) -> HTMLResponse:
    """後台社保／強積金證明確認頁（靜態 HTML，只許本機；數據接口仍需後台口令）。"""
    if request.headers.get("x-forwarded-for") and not get_settings().ADMIN_ALLOW_PROXY:
        raise HTTPException(403, "後台頁面暫只允許本機訪問")
    return HTMLResponse(_IDPROOF_HTML.read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                                 "X-Frame-Options": "DENY"})


class IdvProofDecideIn(BaseModel):
    """管理員確認：approve／reject；不通過原因給用戶看；通過時可把公司名改為證明上的單位名。"""

    action: str = Field(..., pattern="^(approve|reject)$")
    note: str = Field("", max_length=200)
    company: str = Field("", max_length=200)
    title: str = Field("", max_length=100)  # M19-12：學歷證明通過時可按證明改專業


@app.get("/api/admin/identity-proofs")
def admin_idproofs(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """待確認的社保／強積金證明。"""
    return {"items": identity_proofs.admin_list(c), "review_days": identity_proofs.REVIEW_DAYS}


@app.get("/api/admin/identity-proofs/{pid}")
def admin_idproof_detail(pid: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """證明詳情與 AI 識別結果（僅參考）。"""
    try:
        return identity_proofs.admin_detail(c, pid)
    except community.CommunityError as e:
        raise HTTPException(e.status, e.msg)


@app.get("/api/admin/identity-proofs/{pid}/file/{n}")
def admin_idproof_file(pid: int, n: int, a: AdminCtx = Depends(admin_required),
                       c: Connection = Depends(_conn)) -> FileResponse:
    """後台查看證明截圖（只限待確認的；不緩存）。"""
    try:
        p = identity_proofs.admin_file(c, pid, n, MEDIA_ROOT)
    except community.CommunityError as e:
        raise HTTPException(e.status, e.msg)
    return FileResponse(p, media_type="image/jpeg", content_disposition_type="inline",
                        headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex"})


@app.post("/api/admin/identity-proofs/{pid}")
def admin_idproof_decide(pid: int, body: IdvProofDecideIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """確認通過／不通過（立即刪原件）；記操作日誌。"""
    with get_engine().begin() as c:
        try:
            r = identity_proofs.decide(c, pid, body.action, body.note, a.actor, body.company, MEDIA_ROOT, body.title)
        except community.CommunityError as e:
            raise HTTPException(e.status, e.msg)
        qbank.audit(c, a.actor, "idproof." + body.action, f"idproof:{pid}", {"note": body.note[:100]}, a.ip)
        return r


# ---- M8-9（2026-12-02）：工作身份驗證③作品主頁驗證碼（站酷／Behance／B 站／抖音／小紅書；抓不到可人工核對）----
from . import identity_portfolio  # noqa: E402


class IdvPortfolioStartIn(BaseModel):
    """發起作品主頁驗證：平台、主頁地址、公司（可填工作室或自由职业）、崗位。"""

    platform: str = Field(..., max_length=16)
    url: str = Field(..., max_length=300)
    company: str = Field(..., max_length=200)
    title: str = Field(..., max_length=100)


@app.post("/api/identity/portfolio")
def idv_portfolio_start(body: IdvPortfolioStartIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """發起作品主頁驗證，返回驗證碼（放到主頁簡介後再核對）。"""
    return _com_call(lambda c: identity_portfolio.start(c, user.id, body.platform, body.url, body.company, body.title),
                     script)


@app.post("/api/identity/portfolio/{cid}/check")
def idv_portfolio_check(cid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """核對一次：抓主頁找驗證碼，找到即通過（抓取在事務外，最長約 8 秒）。"""
    try:
        return _out(identity_portfolio.check(get_engine(), user.id, cid), script)
    except community.CommunityError as e:
        raise HTTPException(e.status, {"code": e.code, "msg": e.msg})


@app.post("/api/identity/portfolio/{cid}/manual")
def idv_portfolio_manual(cid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """自動核對不成功時申請人工核對。"""
    return _com_call(lambda c: identity_portfolio.request_manual(c, user.id, cid), script)


class IdvPortfolioDecideIn(BaseModel):
    """管理員人工核對作品主頁：approve／reject；不通過原因給用戶看。"""

    action: str = Field(..., pattern="^(approve|reject)$")
    note: str = Field("", max_length=200)


@app.get("/api/admin/identity-portfolio")
def admin_idportfolio(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """待人工核對的作品主頁（主頁地址、驗證碼）。"""
    return {"items": identity_portfolio.admin_list(c), "manual_days": identity_portfolio.MANUAL_DAYS}


@app.post("/api/admin/identity-portfolio/{cid}")
def admin_idportfolio_decide(cid: int, body: IdvPortfolioDecideIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """人工核對通過／不通過；記操作日誌。"""
    with get_engine().begin() as c:
        try:
            r = identity_portfolio.decide(c, cid, body.action, body.note, a.actor)
        except community.CommunityError as e:
            raise HTTPException(e.status, e.msg)
        qbank.audit(c, a.actor, "idportfolio." + body.action, f"idportfolio:{cid}", {"note": body.note[:100]}, a.ip)
        return r


@app.delete("/api/identity/{wid}")
def idv_remove(wid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除自己的一個工作身份（不再顯示）。"""
    return _com_call(lambda c: identity.remove(c, user.id, wid), script)


# ---- M19-12（2026-12-20）：教育背景（自己填；學校郵箱驗證碼，或學信網報告／學生證由管理員確認）----
from . import education  # noqa: E402


class EduIn(BaseModel):
    """一條教育背景。"""

    school: str = Field(..., max_length=200)
    major: str = Field(..., max_length=200)
    degree: str = Field(..., max_length=12)
    studying: bool
    start_year: int = Field(..., ge=0, le=9999)
    end_year: int = Field(..., ge=0, le=9999)


class EduCodeIn(BaseModel):
    """學校郵箱；核對時帶驗證碼。"""

    email: str = Field(..., max_length=200)
    code: str = Field("", max_length=12)


class EduSubmitIn(BaseModel):
    """提交學歷證明。"""

    kind: str = Field(..., max_length=12)
    masked: bool = False


@app.get("/api/education")
def edu_mine(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我的教育背景。"""
    return _com_call(lambda c: education.mine(c, user.id), script)


@app.post("/api/education")
def edu_add(body: EduIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """新增一條。"""
    return _com_call(lambda c: education.save(c, user.id, body.model_dump()), script)


@app.put("/api/education/{eid}")
def edu_edit(eid: int, body: EduIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """修改；改了學校、專業或學歷須重新驗證。"""
    return _com_call(lambda c: education.save(c, user.id, body.model_dump(), eid), script)


@app.delete("/api/education/{eid}")
def edu_remove(eid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除一條（連同未出結論的證明截圖）。"""
    return _com_call(lambda c: education.remove(c, user.id, eid, MEDIA_ROOT), script)


@app.post("/api/education/{eid}/email/send")
def edu_email_send(eid: int, body: EduCodeIn, request: Request, script: str = ScriptQ,
                   user=Depends(auth.current_user)) -> dict:
    """向學校郵箱發驗證碼。"""
    ip = auth.client_ip(request)
    return _com_call(lambda c: education.send_code(c, user.id, eid, body.email, ip), script)


@app.post("/api/education/{eid}/email/verify")
def edu_email_verify(eid: int, body: EduCodeIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """核對驗證碼；錯誤次數另開事務記錄。"""
    try:
        return _com_call(lambda c: education.verify_code(c, user.id, eid, body.email, body.code), script)
    except HTTPException as e:
        if isinstance(e.detail, dict) and e.detail.get("code") == "bad_code":
            with get_engine().begin() as c:
                identity.record_bad_attempt(c, user.id, body.email, eid)
        raise


@app.post("/api/education/{eid}/proof/files")
def edu_proof_add(eid: int, file: UploadFile = File(...), script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """上傳一張學歷證明截圖。"""
    return _com_call(lambda c: education.add_file(c, user.id, eid, file.filename or "", file.file, MEDIA_ROOT), script)


@app.delete("/api/education/{eid}/proof/files/{n}")
def edu_proof_remove_file(eid: int, n: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪草稿裡的第 n 張截圖。"""
    return _com_call(lambda c: education.remove_file(c, user.id, eid, n, MEDIA_ROOT), script)


@app.post("/api/education/{eid}/proof/submit")
def edu_proof_submit(eid: int, body: EduSubmitIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """提交學歷證明，等管理員確認。"""
    return _com_call(lambda c: education.submit(c, user.id, eid, body.kind, body.masked), script)


@app.delete("/api/education/{eid}/proof")
def edu_proof_withdraw(eid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """撤回審核中的證明並刪圖。"""
    return _com_call(lambda c: education.withdraw(c, user.id, eid, MEDIA_ROOT), script)


# ---- M19-13（2026-12-20）：個人資料（工作經歷、項目；教育見上）----
from . import profile  # noqa: E402


class ProfileIn(BaseModel):
    """一條工作經歷或項目；end_ym 空＝至今。"""

    kind: str = Field(..., max_length=12)
    name: str = Field(..., max_length=200)
    role: str = Field("", max_length=200)
    start_ym: str = Field("", max_length=7)
    end_ym: str = Field("", max_length=7)
    summary: str = Field("", max_length=1000)
    url: str = Field("", max_length=600)
    skill_code: str = Field("", max_length=16)  # M20 作品對應的技能


@app.get("/api/profile")
def profile_mine(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """我的個人資料：工作經歷、項目、教育和對雇主顯示開關。"""
    return _com_call(lambda c: profile.mine(c, user.id), script)


@app.put("/api/profile/visibility")
def profile_vis(body: BadgesVisIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """個人資料是否出現在僱主視角，默認關。"""
    return _com_call(lambda c: profile.set_employer_visible(c, user.id, body.employer_visible), script)


@app.post("/api/profile/entries")
def profile_add(body: ProfileIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """新增一條。"""
    return _com_call(lambda c: profile.save(c, user.id, body.model_dump()), script)


@app.put("/api/profile/entries/{pid}")
def profile_edit(pid: int, body: ProfileIn, bg: BackgroundTasks, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """修改一條；已發佈的作品改了內容要重新審核。"""
    out = _com_call(lambda c: profile.save(c, user.id, body.model_dump(), pid), script)
    if out.get("recheck"):
        bg.add_task(community.moderate_bg, "post", out["recheck"])
    return out


class BasicIn(BaseModel):
    """基本信息，全部選填。"""

    nickname: str = Field("", max_length=100)
    city: str = Field("", max_length=100)
    seeking: str = Field("", max_length=12)
    intro: str = Field("", max_length=1000)


@app.put("/api/profile/basic")
def profile_basic(body: BasicIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """保存基本信息。"""
    return _com_call(lambda c: profile.save_basic(c, user.id, body.model_dump()), script)


class PublishIn(BaseModel):
    """發佈作品；sign 為真時署暱稱，默認不署名。"""

    sign: bool = False


@app.post("/api/profile/entries/{pid}/publish")
def profile_publish(pid: int, body: PublishIn, bg: BackgroundTasks, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """把作品發佈到伙伴頁供人點評；先審後公開。"""
    out = _com_call(lambda c: profile.publish(c, user.id, pid, body.sign), script)
    bg.add_task(community.moderate_bg, "post", out["post"]["id"])
    return out


@app.delete("/api/profile/entries/{pid}/publish")
def profile_unpublish(pid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """取消發佈，點評一併刪除。"""
    return _com_call(lambda c: profile.unpublish(c, user.id, pid), script)


@app.delete("/api/profile/entries/{pid}")
def profile_remove(pid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除一條。"""
    return _com_call(lambda c: profile.remove(c, user.id, pid), script)


# ---------------- M9-1 後台獨立登錄與操作日誌（2026-12-02） ----------------
from . import admin_auth  # noqa: E402


class AdminLoginIn(BaseModel):
    username: str = Field(..., max_length=32)
    password: str = Field(..., max_length=128)


class AdminPwIn(BaseModel):
    old: str = Field(..., max_length=128)
    new: str = Field(..., max_length=128)


def _admin_local_only(request: Request) -> None:
    if request.headers.get("x-forwarded-for") and not get_settings().ADMIN_ALLOW_PROXY:
        raise HTTPException(403, "後台接口暫只允許本機訪問")


@app.post("/api/admin/login")
def admin_login(body: AdminLoginIn, request: Request) -> dict:
    """後台帳號登錄（只許本機）；成功返回會話令牌，之後請求帶 X-Admin-Session。"""
    _admin_local_only(request)
    with get_engine().begin() as c:
        out = admin_auth.login(c, body.username, body.password, auth.client_ip(request))
    if "error" in out:
        e = out["error"]
        raise HTTPException(429 if e.code in ("locked", "ip_limited") else 401, {"code": e.code, "msg": e.msg})
    return out


@app.post("/api/admin/logout")
def admin_logout(request: Request, x_admin_session: str | None = Header(None)) -> dict:
    """後台登出（刪除當前會話）。"""
    _admin_local_only(request)
    with get_engine().begin() as c:
        who = admin_auth.resolve(c, x_admin_session or "")
        admin_auth.logout(c, x_admin_session or "")
        if who:
            qbank.audit(c, "admin:" + who["username"], "admin.logout", who["username"], {}, auth.client_ip(request))
    return {"ok": True}


@app.get("/api/admin/me")
def admin_me(a: AdminCtx = Depends(admin_required)) -> dict:
    """當前後台身份。"""
    return {"actor": a.actor, "account": a.admin_id is not None}


@app.post("/api/admin/me/password")
def admin_change_pw(body: AdminPwIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """後台帳號本人改密碼（共用口令不適用）；成功後須重新登錄。"""
    if a.admin_id is None:
        raise HTTPException(400, {"code": "no_account", "msg": "請用後台帳號登錄後再改密碼"})
    try:
        with get_engine().begin() as c:
            admin_auth.change_password(c, a.admin_id, body.old, body.new, a.ip)
    except admin_auth.AdminAuthError as e:
        raise HTTPException(400, {"code": e.code, "msg": e.msg}) from e
    return {"ok": True}


@app.get("/api/admin/audit")
def admin_audit(action: str = Query("", max_length=32), actor: str = Query("", max_length=48),
                target: str = Query("", max_length=64), limit: int = Query(50, ge=1, le=200),
                offset: int = Query(0, ge=0), a: AdminCtx = Depends(admin_required),
                c: Connection = Depends(_conn)) -> dict:
    """操作日誌查詢（倒序；action 按前綴過濾）。"""
    return admin_auth.audit_list(c, action, actor, target, limit, offset)


# ---------------- M9-2 後台總入口頁（本機，2026-12-02） ----------------
# 用途：登錄表單、各模塊入口與待辦計數、操作日誌查看；只許本機直連（同其他後台頁）。
from . import admin_home  # noqa: E402

_ADMIN_HOME_HTML = Path(__file__).parent / "static" / "admin.html"


@app.get("/api/admin/home", response_class=HTMLResponse, include_in_schema=False)
def admin_home_page(request: Request) -> HTMLResponse:
    """後台總入口頁（靜態 HTML，只許本機）。"""
    _admin_local_only(request)
    return HTMLResponse(_ADMIN_HOME_HTML.read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                                 "X-Frame-Options": "DENY"})


_ADMIN_OPS_HTML = Path(__file__).parent / "static" / "ops.html"


@app.get("/api/admin/ops", response_class=HTMLResponse, include_in_schema=False)
def admin_ops_page(request: Request) -> HTMLResponse:
    """後台運營頁（M9-8：鏈接、社群、申訴、評審員、抽查、挑戰；靜態 HTML，只許本機，沿用帳號會話）。"""
    _admin_local_only(request)
    return HTMLResponse(_ADMIN_OPS_HTML.read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                                 "X-Frame-Options": "DENY"})


@app.get("/api/admin/todo")
def admin_todo(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """後台待辦計數（各模塊待處理數量與本機頁面入口）。"""
    return admin_home.todo(c) | {"actor": a.actor, "account": a.admin_id is not None}


# ---------------- M9-3 後台用戶管理（2026-12-02） ----------------
# 用途：按 ID／手機後 4 位查帳號概況（只給掩碼手機號）、封禁／解封（須寫原因，封禁即踢下線）、代為注銷（二次確認）。
from . import user_admin  # noqa: E402


class UserReasonIn(BaseModel):
    """封禁／解封原因。"""

    reason: str = Field(..., max_length=400)


class UserDeleteIn(BaseModel):
    """後台代為注銷：confirm 須為「注销<用戶ID>」。"""

    confirm: str = Field(..., max_length=40)
    reason: str = Field(..., max_length=400)


def _ua_call(fn):
    try:
        return fn()
    except user_admin.UserAdminError as e:
        raise HTTPException(e.status, {"code": e.code, "msg": e.msg}) from e


@app.get("/api/admin/users")
def admin_users_search(q: str = Query(..., max_length=24), a: AdminCtx = Depends(admin_required),
                       c: Connection = Depends(_conn)) -> dict:
    """查找帳號（用戶 ID 或手機號後 4 位；「id:1234」強制按 ID）。"""
    return _ua_call(lambda: user_admin.search(c, q))


@app.get("/api/admin/users/{user_id}")
def admin_user_detail(user_id: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """帳號概況。"""
    return _ua_call(lambda: user_admin.overview(c, user_id)) | {"delete_confirm": user_admin.confirm_text(user_id)}


@app.post("/api/admin/users/{user_id}/ban")
def admin_user_ban(user_id: int, body: UserReasonIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """封禁帳號（踢下線、不能登錄）。"""
    with get_engine().begin() as c:
        return _ua_call(lambda: user_admin.ban(c, user_id, body.reason, a.actor, a.ip))


@app.post("/api/admin/users/{user_id}/unban")
def admin_user_unban(user_id: int, body: UserReasonIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """解封帳號。"""
    with get_engine().begin() as c:
        return _ua_call(lambda: user_admin.unban(c, user_id, body.reason, a.actor, a.ip))


@app.post("/api/admin/users/{user_id}/delete")
def admin_user_delete(user_id: int, body: UserDeleteIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """後台代為注銷（不可恢復）。"""
    with get_engine().begin() as c:
        return _ua_call(lambda: user_admin.delete(c, user_id, body.confirm, body.reason, a.actor, a.ip, MEDIA_ROOT))


# ---- M9-4（2026-12-02）：後台用量與費用（按技能／模型／用戶；用戶級暫停題內生成） ----
from . import usage_admin  # noqa: E402


def _usa_call(fn):
    try:
        return fn()
    except usage_admin.UsageAdminError as e:
        raise HTTPException(e.status, {"code": e.code, "msg": e.msg}) from e


@app.get("/api/admin/usage")
def admin_usage(days: int = Query(30, ge=1, le=92), a: AdminCtx = Depends(admin_required),
                c: Connection = Depends(_conn)) -> dict:
    """近 N 天用量與費用：預算狀態、按技能、按模型、按用途、按日、按用戶（前 50＋暫停中）。"""
    return usage_admin.summary(c, days)


@app.get("/api/admin/usage/users/{user_id}")
def admin_usage_user(user_id: int, days: int = Query(30, ge=1, le=92), a: AdminCtx = Depends(admin_required),
                     c: Connection = Depends(_conn)) -> dict:
    """單用戶近 N 天用量明細。"""
    return _usa_call(lambda: usage_admin.user_detail(c, user_id, days))


@app.post("/api/admin/usage/users/{user_id}/pause")
def admin_usage_user_pause(user_id: int, body: UserReasonIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """暫停該用戶的題內生成（排隊中的取消、不計額度）。"""
    with get_engine().begin() as c:
        return _usa_call(lambda: usage_admin.pause(c, user_id, body.reason, a.actor, a.ip))


@app.post("/api/admin/usage/users/{user_id}/resume")
def admin_usage_user_resume(user_id: int, body: UserReasonIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """恢復該用戶的題內生成。"""
    with get_engine().begin() as c:
        return _usa_call(lambda: usage_admin.resume(c, user_id, body.reason, a.actor, a.ip))


# ---- M9-5（2026-12-02）：後台市場數據（採集與判讀統計、更正錯判、招聘原句是否展示） ----
from . import market_admin  # noqa: E402


def _mka_call(fn):
    try:
        return fn()
    except market_admin.MarketAdminError as e:
        raise HTTPException(e.status, {"code": e.code, "msg": e.msg}) from e


class MarketOverrideIn(BaseModel):
    """判讀更正；空字符串／null＝沿用判讀；全部空且不剔除＝清除更正。"""

    key: str = Field(..., min_length=1, max_length=2000)
    ai_level: str | None = Field(None, max_length=16)
    family: str | None = Field(None, max_length=16)
    level: str | None = Field(None, max_length=16)
    exclude: bool = False
    reason: str = Field(..., max_length=400)


class MarketQuoteIn(BaseModel):
    """隱藏／恢復原句；qhash 為原句指紋，「*」＝該職缺全部原句。"""

    key: str = Field(..., min_length=1, max_length=2000)
    qhash: str = Field(..., max_length=32)
    hidden: bool
    reason: str = Field(..., max_length=400)


@app.get("/api/admin/market/stats")
def admin_market_stats(days: int = Query(14, ge=1, le=92), a: AdminCtx = Depends(admin_required),
                       c: Connection = Depends(_conn)) -> dict:
    """近 N 天採集與判讀統計、分佈、同步狀態。"""
    return market_admin.stats(c, days)


@app.get("/api/admin/market/jobs")
def admin_market_jobs(market: str = "", family: str = "", ai_level: str = "", q: str = Query("", max_length=200),
                      corrected: bool = False, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                      a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """職缺列表（更正後口徑過濾）。"""
    return market_admin.list_jobs(c, market, family, ai_level, q, corrected, limit, offset)


@app.get("/api/admin/market/job")
def admin_market_job(key: str = Query(..., min_length=1, max_length=2000), a: AdminCtx = Depends(admin_required),
                     c: Connection = Depends(_conn)) -> dict:
    """單條職缺詳情（key 為職缺鍵，通常是原站網址，故用查詢參數）。"""
    return _mka_call(lambda: market_admin.job_detail(c, key))


@app.get("/api/admin/market/corrections")
def admin_market_corrections(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """最近 100 條更正和隱藏原句。"""
    return market_admin.list_corrections(c)


@app.post("/api/admin/market/override")
def admin_market_override(body: MarketOverrideIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """寫入／修改／清除判讀更正（須原因）。"""
    with get_engine().begin() as c:
        return _mka_call(lambda: market_admin.set_override(c, body.key, body.ai_level, body.family, body.level,
                                                           body.exclude, body.reason, a.actor, a.ip))


@app.post("/api/admin/market/quote")
def admin_market_quote(body: MarketQuoteIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """隱藏／恢復招聘原句（須原因）。"""
    with get_engine().begin() as c:
        return _mka_call(lambda: market_admin.set_quote(c, body.key, body.qhash, body.hidden, body.reason,
                                                        a.actor, a.ip))


# ---- M9-6（2026-12-02）：後台技能樹與題庫（技能、評分表、題目模板維護並留版本；各題通過率；審核題目沿用 /api/admin/questions） ----
from . import catalog_admin  # noqa: E402


def _cat_call(fn):
    try:
        return fn()
    except catalog_admin.CatalogError as e:
        raise HTTPException(e.status, {"code": e.code, "msg": e.msg}) from e


class CatalogPatchIn(BaseModel):
    """修改技能／模板：fields 只放要改的欄位；須原因。"""

    fields: dict
    reason: str = Field(..., max_length=400)


class CatalogRestoreIn(BaseModel):
    """恢復到某個版本；須原因。"""

    reason: str = Field(..., max_length=400)


@app.get("/api/admin/catalog/skills")
def admin_catalog_skills(a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """全部技能概覽（含作答與通過率、版本號）。"""
    return catalog_admin.list_skills(c)


@app.get("/api/admin/catalog/skills/{code}")
def admin_catalog_skill(code: str, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """單項技能詳情（可編輯欄位、只讀欄位、模板、版本）。"""
    return _cat_call(lambda: catalog_admin.skill_detail(c, code))


@app.put("/api/admin/catalog/skills/{code}")
def admin_catalog_skill_put(code: str, body: CatalogPatchIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """修改技能（名稱、狀態、市場依據、關鍵詞、評分表、證據、學習方向），留版本。"""
    with get_engine().begin() as c:
        return _cat_call(lambda: catalog_admin.update_skill(c, code, body.fields, body.reason, a.actor, a.ip))


@app.get("/api/admin/catalog/templates/{code}")
def admin_catalog_template(code: str, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """單個題目模板詳情（模板列表沿用 /api/admin/qbank/templates）。"""
    return _cat_call(lambda: catalog_admin.template_detail(c, code))


@app.put("/api/admin/catalog/templates/{code}")
def admin_catalog_template_put(code: str, body: CatalogPatchIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """修改題目模板（標題、限時、變量、出題要求、啟用），留版本。"""
    with get_engine().begin() as c:
        return _cat_call(lambda: catalog_admin.update_template(c, code, body.fields, body.reason, a.actor, a.ip))


@app.post("/api/admin/catalog/versions/{version_id}/restore")
def admin_catalog_restore(version_id: int, body: CatalogRestoreIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """把技能／模板恢復到某個版本（存為新版本）。"""
    with get_engine().begin() as c:
        return _cat_call(lambda: catalog_admin.restore(c, version_id, body.reason, a.actor, a.ip))


@app.get("/api/admin/catalog/passrates")
def admin_catalog_passrates(skill: str = Query("", max_length=16), template: str = Query("", max_length=48),
                            limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                            a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> dict:
    """各題通過率（有作答或已上架的題）。"""
    return catalog_admin.pass_rates(c, skill, template, limit, offset)


# ---- M9-7（2026-12-02）：後台種子評審（專業崗位已驗證用戶列表、查看證明、按技能授權） ----
from . import seed_admin  # noqa: E402


class SeedAdminGrantIn(BaseModel):
    """按技能授權種子評審：技能、作依據的已驗證工作身份、核實依據（必填）。"""

    skill_code: str = Field(..., max_length=16)
    identity_id: int
    note: str = Field(..., max_length=150)


@app.get("/api/admin/seed-reviewers")
def admin_seed_list(q: str = Query("", max_length=40), skill: str = Query("", max_length=16),
                    a: AdminCtx = Depends(admin_required)) -> dict:
    """專業崗位已驗證用戶列表（可按公司／崗位關鍵詞過濾；給技能時帶該技能階段和授權）。"""
    return _rv_call(lambda c: seed_admin.candidates(c, q, skill or None))


@app.get("/api/admin/seed-reviewers/{user_id}")
def admin_seed_detail(user_id: int, a: AdminCtx = Depends(admin_required)) -> dict:
    """單個用戶的已驗證工作身份與佐證摘要、技能階段、評審授權。"""
    return _rv_call(lambda c: seed_admin.detail(c, user_id))


@app.post("/api/admin/seed-reviewers/{user_id}/grant")
def admin_seed_grant(user_id: int, body: SeedAdminGrantIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """按技能授權種子評審（待校準；記操作日誌）。"""
    return _rv_call(lambda c: seed_admin.grant(c, user_id, body.skill_code, body.identity_id, body.note, a.actor, a.ip))


# ---- M10-8（2026-12-05）：內測意見反饋（「我的」提交文字＋可選 1 張截圖；後台運營頁查看、標處理） ----
from . import feedback  # noqa: E402


class FeedbackIn(BaseModel):
    """提交反饋：類型、文字、所在頁面（可選）。"""

    category: str = Field(..., max_length=12)
    body: str = Field(..., max_length=2000)
    page: str = Field("", max_length=200)


class FeedbackHandleIn(BaseModel):
    """後台處理：done＝標已處理；reopen＝重新打開；備註只後台可見。"""

    action: str = Field(..., pattern="^(done|reopen)$")
    note: str = Field("", max_length=200)


@app.post("/api/feedback")
def fb_submit(body: FeedbackIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """提交一條意見反饋（每人 24 小時最多 5 條）；截圖另經 /api/feedback/{id}/shot 補傳。"""
    return _com_call(lambda c: feedback.submit(c, user.id, body.category, body.body, body.page), script)


@app.post("/api/feedback/{fid}/shot")
def fb_shot(fid: int, file: UploadFile = File(...), script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """給自己剛提交的反饋補 1 張截圖（10 分鐘內；重新編碼去掉定位等元數據）。"""
    return _com_call(lambda c: feedback.add_shot(c, user.id, fid, file.filename or "", file.file, MEDIA_ROOT), script)


@app.get("/api/feedback/mine")
def fb_mine(script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人最近 20 條反饋及處理狀態。"""
    return _com_call(lambda c: feedback.mine(c, user.id), script)


@app.get("/api/admin/feedback")
def admin_feedback(status: str = Query("open", pattern="^(open|done)$"), a: AdminCtx = Depends(admin_required),
                   c: Connection = Depends(_conn)) -> dict:
    """反饋列表（待處理／已處理）。"""
    return feedback.admin_list(c, status)


@app.get("/api/admin/feedback/{fid}/shot")
def admin_feedback_shot(fid: int, a: AdminCtx = Depends(admin_required), c: Connection = Depends(_conn)) -> FileResponse:
    """後台查看反饋截圖（不緩存）。"""
    try:
        p = feedback.admin_shot(c, fid, MEDIA_ROOT)
    except community.CommunityError as e:
        raise HTTPException(e.status, e.msg)
    return FileResponse(p, media_type="image/jpeg", content_disposition_type="inline",
                        headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex",
                                 "X-Content-Type-Options": "nosniff"})


@app.post("/api/admin/feedback/{fid}")
def admin_feedback_handle(fid: int, body: FeedbackHandleIn, a: AdminCtx = Depends(admin_required)) -> dict:
    """標已處理／重新打開（記操作日誌）。"""
    with get_engine().begin() as c:
        try:
            r = feedback.handle(c, fid, body.action, body.note, a.actor)
        except community.CommunityError as e:
            raise HTTPException(e.status, {"code": e.code, "msg": e.msg})
        qbank.audit(c, a.actor, "feedback." + body.action, f"feedback:{fid}", {"note": body.note[:100]}, a.ip)
        return r


# ---- M11-3（2026-12-06）：作答允許 AI；可選 AI 協作記錄（工具、輪數、人工修正、原文、≤3 張截圖），不影響分數 ----
from . import ai_logs  # noqa: E402


class AiLogIn(BaseModel):
    """AI 協作記錄：工具名列表、對話輪數（可空）、人工修正說明、對話原文。"""

    tools: list[str] = Field(default_factory=list, max_length=20)
    rounds: int | None = Field(None, ge=0, le=ai_logs.ROUNDS_MAX)
    human_fix: str = Field("", max_length=1000)
    log_text: str = Field("", max_length=40000)


@app.get("/api/test/attempts/{aid}/ai-log")
def ailog_get(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """本人查看某次作答的 AI 協作記錄、能否填寫和規則說明。"""
    return _com_call(lambda c: ai_logs.get(c, user.id, aid), script)


@app.put("/api/test/attempts/{aid}/ai-log")
def ailog_save(aid: int, body: AiLogIn, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """保存 AI 協作記錄（作答中或交卷後 24 小時內；不改分數）。"""
    return _com_call(lambda c: ai_logs.save(c, user.id, aid, body.tools, body.rounds, body.human_fix, body.log_text),
                     script)


@app.delete("/api/test/attempts/{aid}/ai-log")
def ailog_delete(aid: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除整份 AI 協作記錄和截圖（隨時可以）。"""
    return _com_call(lambda c: ai_logs.delete(c, user.id, aid, MEDIA_ROOT), script)


@app.post("/api/test/attempts/{aid}/ai-log/shots")
def ailog_shot_add(aid: int, file: UploadFile = File(...), script: str = ScriptQ,
                   user=Depends(auth.current_user)) -> dict:
    """加 1 張對話截圖（≤3 張，重新編碼去掉定位等元數據）。"""
    return _com_call(lambda c: ai_logs.add_shot(c, user.id, aid, file.filename or "", file.file, MEDIA_ROOT), script)


@app.delete("/api/test/attempts/{aid}/ai-log/shots/{n}")
def ailog_shot_del(aid: int, n: int, script: str = ScriptQ, user=Depends(auth.current_user)) -> dict:
    """刪除第 n 張截圖（從 0 起）。"""
    return _com_call(lambda c: ai_logs.del_shot(c, user.id, aid, n, MEDIA_ROOT), script)


@app.get("/api/test/ai-log/{aid}/shots/{n}")
def ailog_shot_file(aid: int, n: int, exp: int = Query(...), sig: str = Query(..., max_length=64)) -> FileResponse:
    """本人查看對話截圖（短時簽名鏈接、不緩存）。"""
    with get_engine().begin() as c:
        try:
            p = ai_logs.shot_file(c, aid, n, exp, sig, MEDIA_ROOT)
        except community.CommunityError as e:
            raise HTTPException(e.status, e.msg)
    return FileResponse(p, media_type="image/jpeg", content_disposition_type="inline",
                        headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex",
                                 "X-Content-Type-Options": "nosniff"})


# ---- M11-4（2026-12-06）：考試網關 v0（OpenAI 兼容、只在作答中的考試會話內可用；GATEWAY_OPEN 默認關） ----
from .gateway import api as _gw_api  # noqa: E402

from .mcp import api as _mcp_api  # noqa: E402  M19（2026-12-20）MCP 協作題

app.router.routes.extend(_mcp_api.router.routes)
app.router.routes.extend(_gw_api.router.routes)  # 平鋪加入（保持 app.routes 均為帶 path 的路由）
