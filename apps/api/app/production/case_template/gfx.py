"""🧱 제작사례 템플릿 그래픽 부품: 글꼴·이징·확대/흐림·글자 그림·칩·카드·핀.

모두 1080×1920 PIL RGBA 그림. 색은 spec 의 theme 로 바꿀 수 있음 (gold·accent)."""
from __future__ import annotations

import math
import re

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from app.core.paths import find_repo_root

W, H, FPS = 1080, 1920, 24  # 2026-12-19 대표: 30fps 릴스가 인스타에서 자주 처리 실패 → 기본 24
WHITE = (255, 255, 255); YEL = (255, 225, 77); DARK = (12, 12, 16); CORAL = (255, 77, 90)
THEME = {"gold": (240, 196, 110), "accent": (214, 40, 48), "deep": (150, 22, 30)}

_fonts: dict = {}


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    k = (weight, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(str(find_repo_root() / "fonts" / f"Pretendard-{weight}.otf"), size)
    return _fonts[k]


# ── 이징 ──
def cl(x): return min(1.0, max(0.0, x))
def ease_out(x): x = cl(x); return 1 - (1 - x) ** 3
def ease_in(x): x = cl(x); return x ** 3
def ease_io(x): x = cl(x); return x * x * (3 - 2 * x)
def ease_back(x): x = cl(x); c = 1.9; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


# ── 화면 효과 ──
def zoom(img, s, cx=0.5, cy=0.5):
    if abs(s - 1) < 1e-3:
        return img
    w, h = img.size; nw, nh = w / s, h / s
    x0 = (w - nw) * cx; y0 = (h - nh) * cy
    return img.resize((w, h), Image.BILINEAR, box=(x0, y0, x0 + nw, y0 + nh))


def average(ims):
    """그림 여러 장 평균 (흐림 효과용)."""
    out = ims[0]
    for k, im in enumerate(ims[1:], 2):
        out = Image.blend(out, im, 1 / k)
    return out


def field(w, h, fn, mode="L"):
    """작은 해상도에서 픽셀마다 fn(x, y) 값을 계산한 그림 (그라데이션·마스크 밑판, 한 번만 만듦)."""
    im = Image.new(mode, (w, h)); im.putdata([fn(x, y) for y in range(h) for x in range(w)])
    return im


def zoom_blur(img, amt, cx=0.5, cy=0.5):
    if amt <= 0.01:
        return img
    sm = img.convert("RGB").resize((W // 3, H // 3), Image.BILINEAR); n = 6
    return average([zoom(sm, 1 + amt * 0.3 * k / (n - 1), cx, cy) for k in range(n)]).resize((W, H), Image.BILINEAR)


def dir_blur(img, dx, dy, n=7):
    sm = img.convert("RGB").resize((W // 3, H // 3), Image.BILINEAR)
    ims = [ImageChops.offset(sm, int(dx * (k / (n - 1) - 0.5) / 3), int(dy * (k / (n - 1) - 0.5) / 3)) for k in range(n)]
    return average(ims).resize((W, H), Image.BILINEAR)


def blur_bg(img, r=18, dark=0.55):
    sm = img.convert("RGB").resize((W // 6, H // 6), Image.BILINEAR).filter(ImageFilter.GaussianBlur(r / 6))
    return ImageEnhance.Brightness(sm).enhance(dark).resize((W, H), Image.BILINEAR)


def vgrad(h, top_alpha, bottom_alpha):
    a = field(1, h, lambda x, y: int(top_alpha + (bottom_alpha - top_alpha) * y / max(1, h - 1))).resize((W, h))
    im = Image.new("RGBA", (W, h), (0, 0, 0, 0)); im.putalpha(a); return im


def full(layer, y=0):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); im.alpha_composite(layer, (0, y)); return im


GRAD_TOP = full(vgrad(1000, 190, 0))
GRAD_BOT = full(vgrad(700, 0, 170), H - 700)


# ── 글자 ──
def rich(text: str, base=WHITE, hi=YEL) -> list:
    """'윤기 흐르는 *짜장면!*' → [('윤기 흐르는 ', 흰), ('짜장면!', 노랑)]"""
    out = []
    for i, part in enumerate(re.split(r"\*", text)):
        if part:
            out.append((part, hi if i % 2 else base))
    return out


def text_img(lines, size, weight="ExtraBold", stroke=9, gap=14, shadow=True, stroke_fill=(10, 12, 20)):
    """lines = [[(글자, 색), ...], ...] → 가운데 정렬 글자 그림 (테두리·그림자)."""
    f = font(weight, size)
    rows = [sum(f.getlength(t) for t, _ in ln) for ln in lines]
    asc, desc = f.getmetrics(); lh = asc + desc
    bw = int(max(rows) + stroke * 2 + 40); bh = int(len(lines) * lh + (len(lines) - 1) * gap + stroke * 2 + 40)
    im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    y = stroke + 20
    for ln, rw in zip(lines, rows):
        x = (bw - rw) / 2
        for t, c in ln:
            d.text((x, y), t, font=f, fill=tuple(c), stroke_width=stroke, stroke_fill=stroke_fill)
            x += f.getlength(t)
        y += lh + gap
    if not shadow:
        return im
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(im.split()[3].filter(ImageFilter.GaussianBlur(10)).point(lambda v: v * 0.6))
    base = Image.new("RGBA", (bw, bh + 10), (0, 0, 0, 0)); base.alpha_composite(sh, (0, 10)); base.alpha_composite(im)
    return base


def paste_anim(fr, im, cx, cy, scale=1.0, alpha=1.0, rot=0):
    if alpha <= 0.01 or scale <= 0.01:
        return
    if abs(scale - 1) > 1e-3:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    if rot:
        im = im.rotate(rot, Image.BILINEAR, expand=True)
    if alpha < 0.99:
        im = im.copy(); im.putalpha(im.split()[3].point(lambda v: int(v * alpha)))
    fr.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))


def pop_in(fr, im, t, t0, cx, cy, rot=0):
    """t0 에 뽁 튀어나오는 등장 (카드·칩 공통)."""
    q = t - t0
    if q > 0:
        paste_anim(fr, im, cx, cy, ease_back(q / 0.35), cl(q / 0.15), rot)


# ── 부품 ──
def label_chip(text, gold):
    f = font("Black", 44); tw = f.getlength(text)
    im = Image.new("RGBA", (int(tw + 64), 86), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, 85), 43, fill=(14, 14, 18, 225), outline=gold + (255,), width=4)
    d.text((32, 14), text, font=f, fill=gold)
    return im


def tag(text, deep):
    f = font("ExtraBold", 44); tw = f.getlength(text)
    im = Image.new("RGBA", (int(tw + 56), 80), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, 79), 40, fill=(255, 255, 255, 235))
    d.text((28, 12), text, font=f, fill=deep)
    return im


def reaction(text, color):
    return text_img([[(text, WHITE)]], 150, "Black", 14, stroke_fill=tuple(color))


def pill(left, right, accent):
    """오른쪽 위 '부산맛집 | 가게이름' 띠."""
    f = font("ExtraBold", 36); w1 = f.getlength(left); w2 = f.getlength(right)
    im = Image.new("RGBA", (int(w1 + w2 + 96), 70), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, 69), 14, fill=(255, 255, 255, 235))
    d.rounded_rectangle((6, 6, w1 + 42, 63), 10, fill=accent + (255,))
    d.text((24, 12), left, font=f, fill=WHITE)
    d.text((w1 + 62, 12), right, font=f, fill=(20, 20, 24))
    return im


def price_card(title, rows, hi, gold, deep):
    ft = font("Black", 50); fr_ = font("Bold", 46); fp = font("Black", 50)
    w = 560; h = 110 + 70 * len(rows) + 20
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 28, fill=(255, 250, 240, 245), outline=gold + (255,), width=5)
    d.rounded_rectangle((0, 0, w - 1, 96), 28, fill=deep + (255,)); d.rectangle((0, 60, w - 1, 96), fill=deep + (255,))
    d.text((36, 18), title, font=ft, fill=WHITE)
    y = 116
    for i, (n, p) in enumerate(rows):
        c = deep if i == hi else (30, 30, 36)
        d.text((40, y), n, font=fr_, fill=c)
        d.text((w - 40 - fp.getlength(p), y - 2), p, font=fp, fill=c)
        if i == hi:
            d.rounded_rectangle((24, y - 6, w - 24, y + 60), 14, outline=deep, width=4)
        y += 70
    return im


def year_item(yr, name, hot, gold, deep):
    fy = font("Black", 50); fn = font("Bold", 37)
    wy = fy.getlength(yr); wn = fn.getlength(name)
    im = Image.new("RGBA", (int(wy + wn + 60), 90), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, 89), 18, fill=(deep + (235,)) if hot else (16, 16, 22, 225))
    d.text((20, 14), yr, font=fy, fill=WHITE if hot else gold)
    d.text((wy + 40, 24), name, font=fn, fill=WHITE)
    return im


def info_panel(logo, title, line1, line2, gold):
    w = 860; top = 20 + (logo.height + 20 if logo is not None else 60)
    h = top + 320
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 40, fill=(14, 12, 14, 230), outline=gold + (255,), width=5)
    if logo is not None:
        im.alpha_composite(logo, ((w - logo.width) // 2, 20))
    for txt, f, col, y in ((title, font("Black", 96), WHITE, top), (line1, font("Bold", 44), gold, top + 142),
                           (line2, font("Medium", 38), (225, 225, 230), top + 220)):
        if txt:
            d.text(((w - f.getlength(txt)) / 2, y), txt, font=f, fill=col)
    return im


def store_card(head, rows, gold):
    """🏪 가게 정보 카드: 금색 머리줄 + (주소·시간·문의, 값) 줄. 왼쪽 금색 막대."""
    w, fh, fl, fv = 1000, font("Bold", 40), font("Black", 44), font("Bold", 44)
    h = 30 + (56 if head else 0) + 62 * len(rows) + 16
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 28, fill=(12, 14, 26, 228))
    d.rounded_rectangle((0, 0, 12, h - 1), 6, fill=gold + (255,))
    y = 26
    if head: d.text((52, y), head, font=fh, fill=gold); y += 56
    for k, v in rows:
        d.text((52, y), k, font=fl, fill=gold); d.text((200, y), v, font=fv, fill=WHITE); y += 62
    return im


def pin_callout(fr, t, t0, x, y, label, sub=None):
    """핀이 떨어지고 → 선이 뻗고 → 가게 이름 상자가 펼쳐짐."""
    p = t - t0
    if p < 0:
        return
    d = ImageDraw.Draw(fr)
    py = y - 300 * (1 - ease_out(p / 0.3))
    r = 22 + 8 * math.sin(p * 8)
    if p > 0.3:
        d.ellipse((x - r * 1.8, y - r * 0.6, x + r * 1.8, y + r * 0.6), outline=CORAL + (200,), width=5)
    d.ellipse((x - 30, py - 90, x + 30, py - 30), fill=CORAL + (255,))
    d.polygon([(x - 26, py - 52), (x + 26, py - 52), (x, py)], fill=CORAL + (255,))
    d.ellipse((x - 11, py - 71, x + 11, py - 49), fill=WHITE + (255,))
    if p <= 0.3:
        return
    lp = ease_out((p - 0.3) / 0.3); lx, ly = x + 150 * lp, y + 260 * lp
    d.line((x, y, lx, ly), fill=WHITE + (255,), width=5)
    if p <= 0.45:
        return
    f = font("Black", 64); f2 = font("Bold", 36)
    tw = max(f.getlength(label), f2.getlength(sub or "")) + 70
    box = Image.new("RGBA", (int(tw), 160), (0, 0, 0, 0)); bd = ImageDraw.Draw(box)
    bd.rounded_rectangle((0, 0, box.width - 1, 159), 24, fill=CORAL + (245,))
    bd.text((34, 14), label, font=f, fill=WHITE)
    if sub:
        bd.text((36, 98), sub, font=f2, fill=(255, 232, 236))
    bw = int(box.width * cl(ease_back((p - 0.45) / 0.35)))
    if bw > 20:
        fr.alpha_composite(box.crop((0, 0, bw, 160)), (int(lx - 40), int(ly)))


def title_bg():
    def px(x, y):
        v = cl(1 - math.hypot((x - W / 16) / (W / 16), (y - 780 / 8) / (H / 12)) * 0.75)
        return (int(18 + 110 * v), int(8 + 14 * v), int(10 + 12 * v))
    return field(W // 8, H // 8, px, "RGB").resize((W, H), Image.BILINEAR).convert("RGBA")


def rays():
    s = 1800; im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for k in range(18):
        d.pieslice((0, 0, s, s), k * 20, k * 20 + 8, fill=(255, 200, 120, 22))
    return im.filter(ImageFilter.GaussianBlur(6))
