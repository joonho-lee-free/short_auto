"""🔀 장면 전환 11종 (카메라 계열만 쓰지 않도록 섞어서 돌림) + 전환마다 붙는 효과음."""
from __future__ import annotations

import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .gfx import CORAL, H, W, cl, dir_blur, ease_in, ease_io, ease_out, field, zoom, zoom_blur

TR = 0.42  # 전환 길이(초), 컷 지점 앞뒤로 반씩
# tr: "auto" 면 이 순서로 돌아가며 씀 (같은 계열이 이어지지 않게 섞어 둠)
AUTO = ["iris", "ink", "diag", "zoomblur", "glitch", "pushup", "whip", "blinds", "leak", "flash"]
SFX = {"flash": "impact", "iris": "whoosh", "ink": "whoosh", "diag": "swish", "zoomblur": "whoosh", "glitch": "glitch",
       "pushup": "swish", "whip": "whoosh", "blinds": "swish", "leak": "whoosh", "fadeblack": None, "cut": None}
NAMES = tuple(SFX)

_leak = None
_ink = None
MW, MH = W // 8, H // 8  # 마스크 밑판 해상도


def _ink_base():
    """잉크 번짐 밑판: 가운데(0.5, 0.55)에서의 거리 + 번진 가장자리 노이즈 (한 번만 계산)."""
    global _ink
    if _ink is None:
        rnd = random.Random(3)
        nz = Image.new("L", (14, 24)); nz.putdata([rnd.randrange(256) for _ in range(14 * 24)])
        nz = list(nz.resize((MW, MH), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.5)).getdata())
        _ink = field(MW, MH, lambda x, y: math.hypot(x - MW * 0.5, y - MH * 0.55) / MH + (nz[y * MW + x] / 255 - 0.5) * 0.25, "F")
    return _ink


def _ink_mask(p, cx=None, cy=None):
    r = ease_io(p) * 1.25  # 마스크 = (r - 밑판) × 16 을 0~1 로
    return _ink_base().point(lambda v: v * (-16 * 255) + r * 16 * 255).convert("L").resize((W, H), Image.BILINEAR)


def _leak_layer():
    global _leak
    if _leak is None:
        def a(x, y):
            d1 = math.hypot(x - MW * 0.85, y - MH * 0.2) / MH; d2 = math.hypot(x - MW * 0.1, y - MH * 0.8) / MH
            return int(cl(cl(1.1 - d1 * 1.6) + cl(0.9 - d2 * 1.8)) * 235)
        im = Image.new("RGBA", (MW, MH), (255, 150, 60, 0)); im.putalpha(field(MW, MH, a))
        _leak = im.resize((W, H), Image.BILINEAR)
    return _leak


def transition(kind, A, B, p, gold=(240, 196, 110)):
    A = A.convert("RGB"); B = B.convert("RGB")
    if kind == "flash" or kind == "fadeblack":
        mid = Image.new("RGB", (W, H), (255, 246, 230) if kind == "flash" else (0, 0, 0))
        return Image.blend(A, mid, ease_in(p * 2)) if p < 0.5 else Image.blend(mid, B, ease_out((p - 0.5) * 2))
    if kind == "iris":
        r = ease_in(p) * 1150
        m = Image.new("L", (W // 2, H // 2), 0)
        ImageDraw.Draw(m).ellipse((W / 4 - r / 2, H / 4 - r / 2, W / 4 + r / 2, H / 4 + r / 2), fill=255)
        out = Image.composite(B, A, m.resize((W, H), Image.BILINEAR))
        if 10 < r < 1300:
            ImageDraw.Draw(out).ellipse((W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r), outline=gold, width=10)
        return out
    if kind == "ink":
        return Image.composite(B, A, _ink_mask(p, W * 0.5, H * 0.55))
    if kind == "diag":
        off = -700 + ease_io(p) * (W + 1400)
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).polygon([(-800, 0), (off, 0), (off - 700, H), (-800, H)], fill=255)
        out = Image.composite(B, A, m); d = ImageDraw.Draw(out)
        d.polygon([(off, 0), (off + 40, 0), (off - 660, H), (off - 700, H)], fill=CORAL)
        d.polygon([(off + 60, 0), (off + 72, 0), (off - 628, H), (off - 640, H)], fill=gold)
        return out
    if kind == "zoomblur":
        if p < 0.5:
            return zoom_blur(zoom(A, 1 + ease_in(p * 2) * 0.6), ease_in(p * 2) * 1.2)
        q = 1 - ease_out((p - 0.5) * 2)
        return zoom_blur(zoom(B, 1 + q * 0.5), q * 1.2)
    if kind == "glitch":
        src = A if p < 0.5 else B
        k = 1 - abs(p - 0.5) * 2; sh = int(40 * k)
        r, g, b = src.split()
        out = Image.merge("RGB", (ImageChops.offset(r, sh, 0), g, ImageChops.offset(b, -sh, 0)))
        rr = random.Random(int(p * 1000))
        for _ in range(int(14 * k)):  # 가로 띠를 무작위로 밀기
            y0 = rr.randrange(0, H - 80); hh = rr.randrange(10, 90)
            band = out.crop((0, y0, W, y0 + hh)); out.paste(ImageChops.offset(band, int(rr.randrange(-160, 160) * k), 0), (0, y0))
        return out
    if kind in ("pushup", "whip"):
        e = ease_io(p); bl = (160 if kind == "pushup" else 420) * math.sin(math.pi * p)
        blur = (lambda im: dir_blur(im, 0, bl)) if kind == "pushup" else (lambda im: dir_blur(im, bl, 0))
        out = Image.new("RGB", (W, H))
        if kind == "pushup":
            y = int(-H * e); out.paste(blur(A), (0, y)); out.paste(blur(B), (0, y + H))
        else:
            x = int(-W * e); out.paste(blur(A), (x, 0)); out.paste(blur(B), (x + W, 0))
        return out
    if kind == "blinds":
        n = 10; bh = H / n; out = A.copy()
        for i in range(n):
            q = ease_io(p * 1.6 - i * 0.06); h2 = int(bh * q)
            if h2 > 0:
                y0 = int(i * bh + (bh - h2) / 2); out.paste(B.crop((0, y0, W, y0 + h2)), (0, y0))
        return out
    if kind == "leak":
        lk = _leak_layer().copy(); k = math.sin(math.pi * p)
        lk.putalpha(lk.split()[3].point(lambda v: int(v * k)))
        o = Image.blend(A, B, ease_io(p)).convert("RGBA"); o.alpha_composite(lk)
        return o.convert("RGB")
    if kind == "cut":
        return A if p < 0.5 else B
    return Image.blend(A, B, p)
