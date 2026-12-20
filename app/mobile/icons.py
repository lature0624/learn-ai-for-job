# 用途：由品牌標誌生成 Android／iOS 圖標和啟動圖（2026-12-20）。用法：python3 icons.py（需 pillow）
from pathlib import Path
from PIL import Image, ImageDraw

R = Path(__file__).parent
BG, O, B, G = "#0b1226", "#ff9628", "#4696ff", "#3cdc78"


def mark(size: int, k: float, bg=BG) -> Image.Image:
    """size 邊長；k 標誌寬度佔比；4 倍繪製再縮小。"""
    s = size * 4
    im = Image.new("RGBA", (s, s), bg or (0, 0, 0, 0))
    d, w, c = ImageDraw.Draw(im), s * k, s / 2
    u = w / 520
    X = lambda v: c + v * u  # noqa: E731
    t = int(26 * u)
    for a, b, y in ((O, G, -1), (B, B, 0), (G, O, 1)):
        for col, sx in ((a, -1), (b, 1)):
            pts = [(X(sx * 260), X(y * 92)), (X(sx * 78), X(y * 92)), (X(0), X(0))]
            d.line(pts, fill=col, width=t, joint="curve")
    r = 62 * u
    d.ellipse([c - r, c - r, c + r, c + r], fill="#111418")
    r = 47 * u
    d.ellipse([c - r, c - r, c + r, c + r], fill="white")
    return im.resize((size, size), Image.LANCZOS)


res = R / "android/app/src/main/res"
for n, px in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
    p = res / f"mipmap-{n}"
    mark(px, .74).save(p / "ic_launcher.png")
    m = Image.new("L", (px * 4,) * 2)
    ImageDraw.Draw(m).ellipse([0, 0, px * 4 - 1, px * 4 - 1], fill=255)
    rd = mark(px, .7)
    rd.putalpha(m.resize((px, px), Image.LANCZOS))
    rd.save(p / "ic_launcher_round.png")
    mark(px * 108 // 48, .5, None).save(p / "ic_launcher_foreground.png")
for f in res.glob("drawable*/splash.png"):
    w, h = Image.open(f).size
    im = Image.new("RGB", (w, h), BG)
    q = min(w, h) // 2
    a = mark(q, .8)
    im.paste(a, ((w - q) // 2, (h - q) // 2), a)
    im.save(f)
for f in (R / "ios").rglob("AppIcon.appiconset/*.png"):
    mark(1024, .72).convert("RGB").save(f)
for f in (R / "ios").rglob("Splash.imageset/*.png"):
    w, h = Image.open(f).size
    im = Image.new("RGB", (w, h), BG)
    a = mark(w // 4, .8)
    im.paste(a, ((w - w // 4) // 2, (h - h // 4) // 2), a)
    im.save(f)
