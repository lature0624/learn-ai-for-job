# 用途：M12-3 榮耀分享卡與公開驗證（2026-12-07，遊戲化討論稿第 6 條「分享卡」＋Open Badges 3.0）。
#       ① 斷言（assertion）：用戶對自己已獲得的榮耀點「分享」時才生成一條公開記錄（不自動公開），三類：
#          skill＝技能勳章（ref＝技能代碼、level＝階段）、stars＝路線星級（ref＝路線、level＝星數）、pioneer＝先驅（ref＝路線）。
#          同一榮耀每人 1 條；撤回後再分享換新令牌。
#       ② 公開驗證：令牌存在、未撤回、帳號有效、且本人「現在仍達到」該榮耀才算有效，否則 410（已失效）。
#       ③ 分享圖：服務端 Pillow 渲染豎版 1080×1920、方版 1080×1080（角色剪影、勳章、稀有度、稱號、二維碼＝驗證頁），
#          按狀態指紋緩存到 media/honorcard/。
#       ④ Open Badges 3.0：輸出 OpenBadgeCredential JSON-LD（未簽名，proof 待定，記待提醒）＋發行方 Profile。
#       隱私（保守，記待提醒）：公開頁不顯示手機號和真名，持有人只顯示「Transkill 用户」＋匿名編號（HMAC 派生）。
from __future__ import annotations

import hashlib
import hmac
import io
import json
import secrets
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from . import honors
from .config import get_settings
from .mediagen import MEDIA_ROOT
from .models import HonorAssertion, User

KINDS = ("skill", "stars", "pioneer")
FORMATS = {"v": (1080, 1920), "s": (1080, 1080)}
VERIFY_PATH = "/pages/badge/verify?t="   # H5 公開驗證頁（hash 路由）
CARD_DIR = MEDIA_ROOT / "honorcard"
FONT_DIR = Path("/usr/share/fonts/opentype/noto")
# 稀有度顏色（與前端 utils/honors.js 同色系）
HEX = {"green": "#2fbf71", "blue": "#3b82f6", "purple": "#a855f7", "orange": "#f59e0b", "gold": "#eab308"}
STAGE_EN = {"platform_initial": "Platform Initial Review", "platform_verified": "Platform Verified",
            "employer_confirmed": "Employer Confirmed"}
OB_CONTEXT = ["https://www.w3.org/ns/credentials/v2", "https://purl.imsglobal.org/spec/ob/v3p0/context-3.0.3.json"]


class ShareError(Exception):
    def __init__(self, status: int, code: str, msg: str):
        super().__init__(msg)
        self.status, self.code, self.msg = status, code, msg


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _base() -> str:
    return get_settings().PUBLIC_BASE_URL.rstrip("/")


def verify_url(token: str) -> str:
    """公開驗證頁完整地址。"""
    return f"{_base()}/#{VERIFY_PATH}{token}"


def holder_ref(user_id: int) -> str:
    """匿名持有人編號（HMAC 派生，不可反推用戶 id）。"""
    key = get_settings().JWT_SECRET.get_secret_value().encode() or b"pathpilot"
    return hmac.new(key, f"honor-holder:{user_id}".encode(), hashlib.sha256).hexdigest()[:10]


# ---- 榮耀定位與現狀 ----
def find_honor(wall: dict, kind: str, ref: str) -> dict | None:
    """從勳章牆（honors.mine 的結果）找出本人當前持有的一項榮耀（純函數）；沒持有返回 None。
    返回 {kind, ref, level, name, color, color_name, stars, route, route_name, rarity}。"""
    for r in wall.get("routes", []):
        if kind == "skill":
            b = next((x for x in r["badges"] if x["code"] == ref and x.get("color")), None)
            if b:
                return {"kind": kind, "ref": ref, "level": b["stage"], "name": b["name"], "color": b["color"],
                        "color_name": b["color_name"], "stars": b["stars"], "route": r["route"],
                        "route_name": r["route_name"], "rarity": (b.get("rarity") or {}).get("text", "")}
        elif r["route"] == ref and kind == "stars" and r["stars"] > 0:
            return {"kind": kind, "ref": ref, "level": str(r["stars"]), "name": honors.star_title(ref, r["stars"]),
                    "color": "gold", "color_name": "路线星级", "stars": r["stars"], "route": ref,
                    "route_name": r["route_name"], "rarity": ""}
        elif r["route"] == ref and kind == "pioneer" and r.get("pioneer"):
            p = r["pioneer"]
            return {"kind": kind, "ref": ref, "level": "1", "name": f"先驱 · {r['route_name']}", "color": "orange",
                    "color_name": "先驱", "stars": 0, "route": ref, "route_name": r["route_name"],
                    "rarity": f"全站前 {p['of']} 名验证者 · 第 {p['rank']} 位"}
    return None


def still_holds(cur: dict | None, kind: str, level: str) -> bool:
    """本人現在是否仍達到斷言時的榮耀（純函數）：技能階段不低於、星級不低於、先驅仍在。"""
    if cur is None:
        return False
    if kind == "skill":
        return honors.at_least(cur["level"], level)
    if kind == "stars":
        return int(cur["level"]) >= int(level)
    return True


def _out(r, cur: dict | None = None) -> dict:
    d = {"token": r.token, "kind": r.kind, "ref": r.ref, "level": r.level, "issued_at": r.issued_at.isoformat(),
         "verify_path": VERIFY_PATH + r.token, "verify_url": verify_url(r.token),
         "image": {f: f"/api/badge/{r.token}/image?fmt={f}" for f in FORMATS},
         "ob3": f"/api/badge/{r.token}/ob3"}
    if cur:
        d["honor"] = cur
    return d


# ---- 本人操作 ----
def share(conn: Connection, user_id: int, kind: str, ref: str) -> dict:
    """為本人已獲得的一項榮耀生成（或取回）公開驗證記錄；level 取當前值（升級後再分享會更新到新級別）。"""
    if kind not in KINDS or not ref or len(ref) > 16:
        raise ShareError(400, "bad_kind", "分享对象不正确")
    cur = find_honor(honors.mine(conn, user_id), kind, ref)
    if cur is None:
        raise ShareError(400, "not_earned", "还没有获得这项荣誉，暂不能分享")
    old = conn.execute(select(HonorAssertion).where(HonorAssertion.user_id == user_id, HonorAssertion.kind == kind,
                                                    HonorAssertion.ref == ref)).first()
    if old and old.revoked_at is None and old.level == cur["level"]:
        return _out(old, cur)
    vals = {"token": secrets.token_urlsafe(12), "level": cur["level"], "issued_at": _now(), "revoked_at": None}
    r = conn.execute(insert(HonorAssertion).values(user_id=user_id, kind=kind, ref=ref, **vals)
                     .on_conflict_do_update(index_elements=["user_id", "kind", "ref"], set_=vals)
                     .returning(HonorAssertion)).first()
    return _out(r, cur)


def mine(conn: Connection, user_id: int) -> dict:
    """本人已分享（未撤回）的榮耀清單。"""
    rows = conn.execute(select(HonorAssertion).where(HonorAssertion.user_id == user_id,
                                                     HonorAssertion.revoked_at.is_(None))
                        .order_by(HonorAssertion.issued_at.desc())).all()
    return {"items": [_out(r) for r in rows]}


def revoke(conn: Connection, user_id: int, token: str) -> dict:
    """撤回本人的一條公開驗證（之後驗證頁和分享圖都失效）。"""
    n = conn.execute(update(HonorAssertion).where(HonorAssertion.user_id == user_id, HonorAssertion.token == token,
                                                  HonorAssertion.revoked_at.is_(None))
                     .values(revoked_at=_now())).rowcount
    if not n:
        raise ShareError(404, "not_found", "没有这条分享")
    purge_user(user_id, [token])
    return {"revoked": n}


# ---- 公開 ----
def _load(conn: Connection, token: str) -> tuple:
    """按令牌取斷言與現狀；不存在 404，撤回／帳號停用／已不達到 410。"""
    if not token or len(token) > 32:
        raise ShareError(404, "not_found", "验证记录不存在")
    t = HonorAssertion.__table__
    a = conn.execute(select(t, User.status.label("user_status")).join(User, User.id == t.c.user_id)
                     .where(t.c.token == token)).first()
    if a is None:
        raise ShareError(404, "not_found", "验证记录不存在")
    status = a.user_status
    if a.revoked_at is not None or status != "active":
        raise ShareError(410, "revoked", "这条荣誉已被持有人撤回或账号已停用")
    wall = honors.mine(conn, a.user_id)
    cur = find_honor(wall, a.kind, a.ref)
    if not still_holds(cur, a.kind, a.level):
        raise ShareError(410, "lapsed", "持有人目前已不满足这项荣誉的条件")
    return a, cur, wall


def public_view(conn: Connection, token: str) -> dict:
    """公開驗證頁數據（不需登錄）：榮耀名稱、顏色、★、稀有度、路線、頒發時間、持有人匿名編號、佩戴稱號、英文對照。"""
    a, cur, wall = _load(conn, token)
    worn = wall.get("worn")
    return {"valid": True, "token": a.token, "kind": a.kind, "issued_at": a.issued_at.isoformat(),
            "holder": {"name": "Transkill 用户", "ref": holder_ref(a.user_id), "title": worn["name"] if worn else None},
            "honor": cur, "criteria": criteria(cur), "en": english(cur),
            "verify_url": verify_url(a.token), "ob3": f"/api/badge/{a.token}/ob3",
            "image": {f: f"/api/badge/{a.token}/image?fmt={f}" for f in FORMATS},
            "issuer": {"name": "Transkill", "url": _base()}}


def criteria(h: dict) -> str:
    """獲得條件說明（中文，純函數）。"""
    if h["kind"] == "skill":
        return {"platform_initial": "通过 2 道平台题目（机器判分＋AI 初评）",
                "platform_verified": "平台初评通过后，作品经平台评审员或 3 位同行匿名评审通过",
                "employer_confirmed": "平台验证通过后，经雇主面试核实或入职回访确认"}.get(h["level"], "")
    if h["kind"] == "stars":
        return f"该路线从基本功起连续 {h['level']} 层开放技能全部达到「验证通过」"
    return "该路线全站前 100 名达到「验证通过」的用户"


def english(h: dict) -> dict:
    """英文對照（驗證頁和 Open Badges 用；技能名暫無英文，保留中文）。"""
    if h["kind"] == "skill":
        return {"name": f"{h['name']} · {STAGE_EN.get(h['level'], h['level'])}",
                "level": f"{'★' * h['stars']} Level {h['stars']}"}
    if h["kind"] == "stars":
        return {"name": f"{h['route_name']} · {h['level']}-Star Path", "level": f"{h['level']} star(s)"}
    return {"name": f"Pioneer · {h['route_name']}", "level": "Top 100 verified on Transkill"}


def issuer_profile() -> dict:
    """Open Badges 3.0 發行方 Profile。"""
    return {"@context": OB_CONTEXT, "id": f"{_base()}/api/badge/issuer", "type": ["Profile"],
            "name": "Transkill", "url": _base(), "description": "Transkill skill verification platform"}


def ob3(conn: Connection, token: str) -> dict:
    """Open Badges 3.0 OpenBadgeCredential（JSON-LD，暫不簽名：proof 方式待定）。"""
    a, cur, _ = _load(conn, token)
    en = english(cur)
    ach_id = f"urn:pathpilot:achievement:{a.kind}:{a.ref}:{a.level}"
    return {
        "@context": OB_CONTEXT,
        "id": f"{_base()}/api/badge/{a.token}/ob3",
        "type": ["VerifiableCredential", "OpenBadgeCredential"],
        "issuer": {"id": f"{_base()}/api/badge/issuer", "type": ["Profile"], "name": "Transkill", "url": _base()},
        "validFrom": a.issued_at.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "name": cur["name"],
        "credentialSubject": {
            "id": f"urn:pathpilot:holder:{holder_ref(a.user_id)}",
            "type": ["AchievementSubject"],
            "achievement": {
                "id": ach_id, "type": ["Achievement"], "name": cur["name"],
                "description": f"{cur['route_name']} · {cur['color_name']} / {en['name']}",
                "criteria": {"narrative": criteria(cur)},
                "image": {"id": f"{_base()}/api/badge/{a.token}/image?fmt=s", "type": "Image"},
                "achievementType": "Badge",
            },
        },
        "evidence": [{"id": verify_url(a.token), "type": ["Evidence"], "name": "Transkill verification page"}],
    }


# ---- 分享圖 ----
@lru_cache(maxsize=8)
def _font(size: int, bold: bool = False):
    from PIL import ImageFont
    f = FONT_DIR / f"NotoSansCJK-{'Bold' if bold else 'Regular'}.ttc"
    return ImageFont.truetype(str(f), size, index=2)  # index 2＝SC


def _star(draw, cx: float, cy: float, r: float, fill: str) -> None:
    import math
    pts = []
    for i in range(10):
        rr = r if i % 2 == 0 else r * 0.42
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    draw.polygon(pts, fill=fill)


def _center(draw, y: int, text: str, font, fill: str, w: int) -> int:
    """水平居中寫一行，返回行高。"""
    box = draw.textbbox((0, 0), text, font=font)
    draw.text(((w - (box[2] - box[0])) / 2, y), text, font=font, fill=fill)
    return box[3] - box[1]


def _fit(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def render_card(h: dict, fmt: str, url: str, title: str | None, issued: str) -> bytes:
    """渲染分享圖 PNG（純函數，除字體外不讀外部狀態）。h 為 find_honor 的結果。"""
    import segno
    from PIL import Image, ImageDraw

    w, hgt = FORMATS[fmt]
    col = HEX.get(h["color"], "#94a3b8")
    img = Image.new("RGB", (w, hgt), "#0f172a")
    d = ImageDraw.Draw(img)
    for y in range(hgt):  # 縱向漸變背景
        t = y / hgt
        d.line([(0, y), (w, y)], fill=(int(15 + 15 * t), int(23 + 10 * t), int(42 + 30 * t)))
    tall = fmt == "v"
    y = 90 if tall else 50
    _center(d, y, "Transkill", _font(44, True), "#e2e8f0", w)
    y += 110 if tall else 80
    # 角色剪影（通用人像，非任何遊戲美術）＋外圈稀有度光環
    cx, r = w // 2, (190 if tall else 120)
    cy = y + r + 36  # 光環外擴 36px，避免壓到頂部標誌
    for k in range(6, 0, -1):
        d.ellipse([cx - r - k * 6, cy - r - k * 6, cx + r + k * 6, cy + r + k * 6], outline=col, width=2)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#1e293b", outline=col, width=8)
    d.ellipse([cx - r * 0.32, cy - r * 0.62, cx + r * 0.32, cy + 0.02 * r], fill="#cbd5e1")
    d.chord([cx - r * 0.62, cy + r * 0.12, cx + r * 0.62, cy + r * 1.3], 180, 360, fill="#cbd5e1")
    # 勳章（右下角六邊形）
    import math
    br, bx, by = r * 0.42, cx + r * 0.72, cy + r * 0.72
    d.polygon([(bx + br * math.cos(math.pi / 6 + i * math.pi / 3), by + br * math.sin(math.pi / 6 + i * math.pi / 3))
               for i in range(6)], fill=col, outline="#f8fafc")
    _star(d, bx, by, br * 0.55, "#f8fafc")
    y = cy + r + (90 if tall else 40)
    y += _center(d, y, _fit(h["name"], 14), _font(72 if tall else 58, True), "#f8fafc", w) + (40 if tall else 24)
    y += _center(d, y, f"{h['route_name']} · {h['color_name']}", _font(40 if tall else 34), col, w) + 30
    n = min(int(h.get("stars") or 0), 10)
    if n:
        sr = 26 if tall else 20
        x0 = w / 2 - (n - 1) * sr * 1.25
        for i in range(n):
            _star(d, x0 + i * sr * 2.5, y + sr, sr, HEX["gold"])
        y += sr * 2 + 30
    if h.get("rarity"):
        y += _center(d, y, h["rarity"], _font(34 if tall else 28), "#cbd5e1", w) + 24
    if title and tall:
        y += _center(d, y, f"称号：{_fit(title, 16)}", _font(34), "#fde68a", w) + 24
    # 二維碼（驗證頁）＋說明
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=8 if tall else 6, border=2, dark="#0f172a", light="#ffffff")
    q = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    qs = 300 if tall else 220
    q = q.resize((qs, qs), Image.NEAREST)
    qy = hgt - qs - (230 if tall else 70)
    if tall:
        img.paste(q, ((w - qs) // 2, qy))
        _center(d, qy + qs + 30, "扫码验证 · Scan to verify", _font(32), "#e2e8f0", w)
        _center(d, qy + qs + 80, f"颁发于 {issued} · Transkill 技能验证", _font(28), "#94a3b8", w)
    else:
        img.paste(q, (w - qs - 60, qy))
        d.text((60, qy + 40), "扫码验证", font=_font(36, True), fill="#e2e8f0")
        d.text((60, qy + 95), "Scan to verify", font=_font(28), fill="#94a3b8")
        d.text((60, qy + 145), f"颁发于 {issued}", font=_font(28), fill="#94a3b8")
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def card_png(conn: Connection, token: str, fmt: str, cache_dir: Path | None = None) -> bytes:
    """公開分享圖：有效才渲染；按（令牌、版式、榮耀現狀、稱號）指紋緩存到磁盤。"""
    if fmt not in FORMATS:
        raise ShareError(400, "bad_fmt", "版式只能是 v（竖版）或 s（方版）")
    a, cur, wall = _load(conn, token)
    title = (wall.get("worn") or {}).get("name")
    issued = a.issued_at.astimezone(timezone.utc).date().isoformat()
    sig = hashlib.sha256(json.dumps([cur, title, issued, fmt, verify_url(a.token)], ensure_ascii=False,
                                    sort_keys=True).encode()).hexdigest()[:16]
    root = cache_dir or CARD_DIR
    p = root / f"{a.token}_{fmt}_{sig}.png"
    if p.exists():
        return p.read_bytes()
    data = render_card(cur, fmt, verify_url(a.token), title, issued)
    try:
        root.mkdir(parents=True, exist_ok=True)
        for old in root.glob(f"{a.token}_{fmt}_*.png"):
            old.unlink(missing_ok=True)
        p.write_bytes(data)
    except OSError:
        pass  # 緩存失敗不影響返回
    return data


def purge_user(user_id: int, tokens: list[str], cache_dir: Path | None = None) -> None:
    """注銷時刪除該用戶的分享圖緩存（記錄本身隨帳號級聯刪除）。"""
    root = cache_dir or CARD_DIR
    for t in tokens:
        for f in root.glob(f"{t}_*.png"):
            f.unlink(missing_ok=True)
