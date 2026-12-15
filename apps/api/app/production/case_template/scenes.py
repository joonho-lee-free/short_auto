"""🎞️ 제작사례 템플릿 장면 종류. spec 의 scenes[] 한 칸 = 아래 TYPES 중 하나.

각 빌더는 (s: 장면 칸, ctx) → dict(draw=t→RGBA, min=최소 길이, sfx=[(이름, 초, 볼륨)], subs=자막 여부, overlay=워터마크 여부)
공통 칸: clip·at(원본 시작 초)·ramp([[까지 초, 배속], ...])·zoom([시작, 끝])·focus([x, y] 0~1)·nar(나레이션, *강조*)·tr(전환)·amb(현장음 볼륨)
"""
from __future__ import annotations

import subprocess

from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from .gfx import (DARK, field, FPS, GRAD_TOP, H, W, WHITE, YEL, blur_bg, cl, ease_back, ease_io, ease_out, font, info_panel, store_card,
                  label_chip, paste_anim, pin_callout, pop_in, price_card, rays, reaction, rich, tag, text_img, title_bg,
                  year_item, zoom, zoom_blur)

GRADE = "eq=contrast=1.06:saturation=1.18:brightness=0.01"


class Clip:
    """원본 영상을 앞으로만 읽는 프레임 리더 (메모리에 통째로 올리지 않음). 뒤로 가거나 많이 건너뛰면 그 지점부터 다시 엶."""

    def __init__(self, path, grade=True):
        self.path, self.grade = str(path), grade
        self.proc = None; self.pos = -1; self.last = None

    def _open(self, idx):
        self.close()
        vf = f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
        if self.grade:
            vf += "," + GRADE
        self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{idx / FPS:.3f}", "-i", self.path, "-vf", vf,
                                      "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        self.pos = idx - 1

    def get(self, t):
        idx = max(0, int(round(t * FPS)))
        if self.proc is None or idx < self.pos or idx > self.pos + 90:
            self._open(idx)
        while self.pos < idx:
            buf = self.proc.stdout.read(W * H * 3)
            if len(buf) < W * H * 3:  # 원본 끝: 마지막 프레임 유지
                self.pos = idx
                break
            self.last = buf; self.pos += 1
        if self.last is None:
            return Image.new("RGB", (W, H), DARK)
        return Image.frombuffer("RGB", (W, H), self.last, "raw", "RGB", 0, 1)

    def close(self):
        if self.proc:
            self.proc.kill(); self.proc.wait(); self.proc = None


class Still:
    """사진 한 장을 Clip 처럼 (outro 띠·배경용). 세로 화면에 맞춰 가운데 자름."""

    def __init__(self, path):
        img = ImageOps.exif_transpose(Image.open(path)).convert("RGB"); sc = max(W / img.width, H / img.height)
        img = img.resize((int(img.width * sc + 1), int(img.height * sc + 1)), Image.LANCZOS)
        x, y = (img.width - W) // 2, (img.height - H) // 2
        self.img = img.crop((x, y, x + W, y + H))

    def get(self, t):
        return self.img

    def close(self):
        pass


def src_time(s, t):
    """장면 시각 t → 원본 시각 (ramp 로 빠르게/느리게)."""
    ramp = s.get("ramp") or [[1e9, s.get("speed", 1.0)]]
    out, prev = s.get("at", 0.0), 0.0
    for until, rate in ramp:
        seg = min(t, until) - prev
        if seg <= 0:
            break
        out += seg * rate; prev = until
    return out


def shot(s, ctx, key=None, at=None):
    """장면 기본 화면: 원본 프레임 + 천천히 확대(zoom·focus)."""
    clip = ctx.clip(key or s["clip"])
    z0, z1 = s.get("zoom", [1.04, 1.1]); cx, cy = s.get("focus", [0.5, 0.5])

    def f(t, dur):
        img = clip.get(src_time(dict(s, at=s.get("at", 0) if at is None else at), t))
        return zoom(img, z0 + (z1 - z0) * ease_io(t / max(dur, 0.1)), cx, cy)
    return f


# ── 장면 종류 ─────────────────────────────────────────────────────────────

def hook(s, ctx):
    """첫 장면: 스피드 램프 + 큰 숫자 카운터 + 두 줄 문구 (자막 대신 화면 글자)."""
    base = shot(dict(s, zoom=s.get("zoom", [1.18, 1.1]), focus=s.get("focus", [0.5, 0.45])), ctx)
    g = ctx.gold; nar = ctx.nar_dur(s)
    cnt = s.get("counter"); lines = s.get("lines", [])
    l1 = text_img([rich(lines[0])], 92, "Black", 10) if lines else None
    l2 = text_img([rich(lines[1], YEL)], 84, "ExtraBold", 9) if len(lines) > 1 else None
    y1 = 700 if cnt else 560

    def draw(t, dur):
        img = base(t, dur)
        if t < 0.35:
            img = zoom_blur(img, (0.35 - t) * 1.6)
        fr = img.convert("RGBA"); fr.alpha_composite(GRAD_TOP)
        if cnt:
            p = ease_out((t - 0.15) / 0.9); a, b = cnt.get("from", 0), cnt["to"]
            num = text_img([[(f"{int(a + (b - a) * p)}{cnt.get('suffix', '')}", g)]], 300, "Black", 12)
            q = (t - 0.15) / 0.5
            paste_anim(fr, num, W / 2, 470 - 40 * (1 - ease_back(q)), 0.6 + 0.4 * ease_back(q), cl((t - 0.15) / 0.2))
        if l1 and t > 0.9:
            q = t - 0.9
            paste_anim(fr, l1, W / 2 - (1 - ease_out(q / 0.35)) * 900, y1, 1, cl(q / 0.15))
        t2 = nar * 0.62
        if l2 and t > t2:
            q = t - t2
            paste_anim(fr, l2, W / 2, y1 + 120, 0.6 + 0.4 * ease_back(q / 0.35), cl(q / 0.15), rot=-3 * (1 - ease_out(q / 0.4)))
        return fr
    return dict(draw=draw, min=2.5, subs=False, sfx=[("riser", 0, 0.5), ("pop", 0.95, 0.6), ("pop", nar * 0.62, 0.6)])


def title(s, ctx):
    """시리즈 타이틀 카드: 붉은 배경·도는 빛줄기·로고 와이프·빛 스윕·가게 이름·시리즈 이름."""
    bg = title_bg(); ry = rays(); g = ctx.gold
    logo = ctx.logo(0.8)
    name = text_img([[(s.get("name", ctx.brand.get("name", "")), WHITE)]], 140, "Black", 0)
    sub = text_img([[(s.get("series", ctx.brand.get("series", "")), g)]], 46, "Bold", 0, shadow=False)
    ny = 1010 if logo is not None else 800

    def draw(t, dur):
        fr = bg.copy(); r = ry.rotate(t * 12, Image.BILINEAR)
        fr.alpha_composite(r, ((W - r.width) // 2, 780 - r.height // 2))
        if logo is not None:
            rw = int(logo.width * ease_out(t / 0.6))
            if rw > 2:
                tmp = Image.new("RGBA", logo.size, (0, 0, 0, 0)); tmp.alpha_composite(logo.crop((0, 0, rw, logo.height)))
                paste_anim(fr, tmp, W / 2, 720, 0.85 + 0.15 * ease_back(t / 0.5), cl(t / 0.2))
            if 0.5 < t < 1.4:
                sx = -300 + (t - 0.5) * 1800
                sw = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ImageDraw.Draw(sw).polygon([(sx, 560), (sx + 90, 560), (sx - 60, 960), (sx - 150, 960)], fill=(255, 240, 200, 70))
                fr.alpha_composite(sw.resize((W // 4, H // 4)).resize((W, H), Image.BILINEAR))
        q = t - (0.45 if logo is not None else 0.1)
        if q > 0:
            paste_anim(fr, name, W / 2, ny + 30 * (1 - ease_out(q / 0.4)), 1, cl(q / 0.25))
        if q > 0.3:
            paste_anim(fr, sub, W / 2, ny + 130, 1, cl((q - 0.3) / 0.25))
            lw = 300 * ease_out((q - 0.3) / 0.4)
            ImageDraw.Draw(fr).line((W / 2 - lw, ny + 200, W / 2 + lw, ny + 200), fill=g + (255,), width=4)
        return fr
    return dict(draw=draw, min=1.7, subs=False, overlay=False, tr="flash", sfx=[("impact", 0, 0.9), ("chime", 0.5, 0.55)])


def pin(s, ctx):
    """가게 외관 + 지도 핀이 꽂히고 가게 이름 상자."""
    base = shot(s, ctx); x, y = s.get("pin", [560, 420])

    def draw(t, dur):
        fr = base(t, dur).convert("RGBA")
        pin_callout(fr, t, 0.55, x, y, s.get("label", ctx.brand.get("name", "")), s.get("label_sub"))
        return fr
    return dict(draw=draw, min=3.2, sfx=[("ding", 0.6, 0.7)])


def timeline(s, ctx):
    """연혁: 흐린 배경 + 기울어진 사진 카드 + 세로선 위로 연도 칸이 하나씩."""
    clip = ctx.clip(s["clip"]); g, deep, acc = ctx.gold, ctx.deep, ctx.accent
    items = s["items"]; hot = s.get("hot_from", len(items))
    ims = [year_item(a, b, i >= hot, g, deep) for i, (a, b) in enumerate(items)]
    head = text_img([rich(s.get("head", "역사"), WHITE, g)], 72, "Black", 8)
    nar = ctx.nar_dur(s)
    times = s.get("times") or [0.35 + i * (nar * 0.85 - 0.35) / max(1, len(items) - 1) for i in range(len(items))]
    gap = min(135, 700 // max(1, len(items)))
    m = Image.new("L", (380, 676), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, 379, 675), 26, fill=255)

    def draw(t, dur):
        img = clip.get(src_time(s, t))
        bg = blur_bg(img, 10, 0.42).convert("RGBA")
        card = img.resize((380, 676), Image.BILINEAR).convert("RGBA"); card.putalpha(m)
        paste_anim(bg, card, 250, 760, 0.9 + 0.1 * ease_back(t / 0.5), cl(t / 0.25), rot=4 - 2 * t / dur)
        paste_anim(bg, head, W / 2, 300, 1, cl((t - 0.1) / 0.3))
        d = ImageDraw.Draw(bg); x0 = 500; ys = [500 + i * gap for i in range(len(items))]
        d.line((x0, ys[0], x0, ys[0] + (ys[-1] - ys[0]) * ease_io(t / (times[-1] + 0.3))), fill=g + (255,), width=6)
        for i, (t0, im) in enumerate(zip(times, ims)):
            q = t - t0
            if q < 0:
                continue
            r = 16 + 10 * max(0, 1 - q / 0.3)
            d.ellipse((x0 - r, ys[i] - r, x0 + r, ys[i] + r), fill=(acc if i >= hot else g) + (255,), outline=WHITE + (255,), width=4)
            paste_anim(bg, im, x0 + 36 + im.width / 2 + 60 * (1 - ease_out(q / 0.35)), ys[i], 1, cl(q / 0.2))
        return bg
    return dict(draw=draw, min=4, sfx=[("ding", t0, 0.45) for t0 in times])


def split(s, ctx):
    """한 화면 → 위아래 두 화면으로 갈라지며 두 번째 원본이 밀고 올라옴 + 해시태그 두 개."""
    a = shot(s, ctx); b_clip = ctx.clip(s["clip2"]); t_split = s.get("split_at", 1.3)
    tags = [tag(x, ctx.deep) for x in s.get("tags", [])]; g = ctx.gold

    def draw(t, dur):
        p = ease_io((t - t_split) / 0.6)
        A = a(t, dur)
        if p <= 0:
            return A.convert("RGBA")
        B = b_clip.get(s.get("at2", 0) + t * s.get("speed2", 0.9))
        fr = Image.new("RGBA", (W, H), DARK + (255,)); hh = H // 2; y = int(H - hh * p)
        fr.paste(A.crop((0, int(H * 0.25 * p), W, int(H - H * 0.25 * p))).resize((W, max(1, y)), Image.BILINEAR), (0, 0))
        fr.paste(B.crop((0, H // 4, W, H // 4 + hh)), (0, y))
        ImageDraw.Draw(fr).rectangle((0, y - 5, W, y + 5), fill=g + (255,))
        if p >= 1:
            for im, (cx, cy), t0 in zip(tags, [(300, 330), (W - 230, y + 90)], (t_split + 0.6, t_split + 0.8)):
                paste_anim(fr, im, cx, cy, 1, cl((t - t0) / 0.25))
        return fr
    return dict(draw=draw, min=3, sfx=[("swish", t_split, 0.6), ("pop", t_split + 0.6, 0.5), ("pop", t_split + 0.8, 0.5)])


def price(s, ctx):
    """메뉴판으로 확대해 들어가다 → 흐린 배경 + 메뉴판 조각 + 가격 카드가 뽁뽁."""
    clip = ctx.clip(s["clip"]); fx, fy = s.get("focus", [0.68, 0.45]); zin = s.get("zoom_in", 0.75)
    cards = [price_card(c["title"], c["rows"], c.get("hi", -1), ctx.gold, ctx.deep) for c in s["cards"]]
    box = s.get("board")  # 메뉴판 자리 [x0, y0, x1, y1] (확대한 화면 기준) 없으면 메뉴판 조각 안 씀
    nar = ctx.nar_dur(s); t1 = zin + 0.15; t2 = zin + nar * 0.45
    pos = [(700, 420), (640, 860), (700, 1250)]

    def draw(t, dur):
        img = clip.get(src_time(s, t))
        if t < zin:
            return zoom(img, 1 + 0.25 * ease_io(t / zin), fx, fy).convert("RGBA")
        q = t - zin; zi = zoom(img, 1.25, fx, fy)
        bg = blur_bg(zi, 14, 0.38).convert("RGBA")
        if box:
            mb = zi.crop(tuple(box)).resize((372, 540), Image.BILINEAR).convert("RGBA")
            paste_anim(bg, mb, 250, 560, 0.85 + 0.15 * ease_back(q / 0.4), cl(q / 0.2), rot=-5)
        for i, c in enumerate(cards):
            x, y = pos[i] if box else (W / 2, 520 + i * 430)
            pop_in(bg, c, t, t1 if i == 0 else t2 + (i - 1) * 0.6, x, y)
        return bg
    return dict(draw=draw, min=3.5, sfx=[("pop", t1 + 0.05, 0.7)] + [("pop", t2 + (i - 1) * 0.6, 0.7) for i in range(1, len(cards))])


def feature(s, ctx):
    """메뉴·포인트 하나: 위에 금색 칩 + (선택) 큰 리액션 글자 + 슬로모션은 ramp 로."""
    base = shot(s, ctx); chip = label_chip(s["chip"], ctx.gold) if s.get("chip") else None
    rx = s.get("reaction"); nar = ctx.nar_dur(s)
    rim = reaction(rx["text"], rx.get("color", ctx.accent)) if rx else None
    tr = nar * (rx or {}).get("at", 0.55); rot = (rx or {}).get("rot", -6)

    def draw(t, dur):
        fr = base(t, dur).convert("RGBA")
        if chip:
            pop_in(fr, chip, t, 0.2, W / 2, 330)
        if rim and t > tr:
            q = t - tr
            paste_anim(fr, rim, W / 2, 730, 1.5 - 0.5 * ease_back(q / 0.3), cl(q / 0.1), rot=rot)
        return fr
    sfx = [("pop", 0.2, 0.5)] if chip else []
    return dict(draw=draw, min=2.5, sfx=sfx + ([("impact", tr, 0.35)] if rim else []))


def clip(s, ctx):
    """원본 한 구간 (원본 재구성형): at~to 구간을 이 장면 길이에 맞춰 빠르게/그대로. 확대 무빙 + (선택) 칩·큰 문구·리액션.
    원래 목소리는 keep_audio (자막은 say: [[시작, 끝, "말한 내용"], ...]), 빨리감기 현장음은 amb."""
    s.setdefault("zoom", [1.0, 1.06])
    d = feature(s, ctx)
    if s.get("to") is not None and s.get("keep_audio"):
        d["min"] = s["to"] - s.get("at", 0)
    words = s.get("text")
    if words:
        big = text_img([rich(x) for x in words], 96, "Black", 10); inner = d["draw"]; t0 = s.get("text_at", 0.3)

        def draw(t, dur):
            fr = inner(t, dur); q = t - t0
            if q > 0:
                paste_anim(fr, big, W / 2 - (1 - ease_out(q / 0.35)) * 900, s.get("text_y", 560), 1, cl(q / 0.15))
            return fr
        d = dict(d, draw=draw, sfx=d["sfx"] + [("swish", t0, 0.5)])
    return d


def photo(s, ctx):
    """사진 한 장 → 확대·이동 무빙 (AI 움직임 영상이 없을 때 쓰는 0크레딧 무빙)."""
    img = Still(ctx.path(s["image"])).img
    s2 = dict(s, zoom=s.get("zoom", [1.0, 1.15]))
    z0, z1 = s2["zoom"]; (ax, ay), (bx, by) = s.get("pan", [[0.5, 0.5], [0.5, 0.5]])
    chip = label_chip(s["chip"], ctx.gold) if s.get("chip") else None

    def draw(t, dur):
        e = ease_io(t / dur)
        fr = zoom(img, z0 + (z1 - z0) * e, ax + (bx - ax) * e, ay + (by - ay) * e).convert("RGBA")
        if chip:
            pop_in(fr, chip, t, 0.2, W / 2, 330)
        return fr
    return dict(draw=draw, min=2.5, sfx=[("pop", 0.2, 0.5)] if chip else [])


def card(s, ctx):
    """PPT형 정보 카드 (자료가 부족한 곳 채우기): 흐린 원본 배경 또는 어두운 그라데이션 + 제목 + 숫자 타일들이 차례로 뽁."""
    bgc = ctx.clip(s["clip"]) if s.get("clip") else None; g = ctx.gold
    head = text_img([rich(s.get("title", ""), WHITE, g)], 84, "Black", 9) if s.get("title") else None
    tiles = []
    for big, small in s.get("items", []):
        im = Image.new("RGBA", (820, 190), (0, 0, 0, 0)); dd = ImageDraw.Draw(im)
        dd.rounded_rectangle((0, 0, 819, 189), 34, fill=(16, 16, 22, 230), outline=g + (255,), width=4)
        fb = font("Black", 92); dd.text((44, 34), big, font=fb, fill=g)
        dd.text((70 + fb.getlength(big), 74), small, font=font("Bold", 50), fill=WHITE)
        tiles.append(im)
    nar = ctx.nar_dur(s) or 3
    times = [0.5 + i * max(0.35, nar * 0.7 / max(1, len(tiles))) for i in range(len(tiles))]
    dark = field(1, 64, lambda x, y: (30 - 22 * y // 63, 20 - 12 * y // 63, 40 - 28 * y // 63), "RGB").resize((W, H)).convert("RGBA")

    def draw(t, dur):
        fr = blur_bg(bgc.get(src_time(s, t)), 16, 0.35).convert("RGBA") if bgc else dark.copy()
        if head:
            paste_anim(fr, head, W / 2, 420 + 40 * (1 - ease_out(t / 0.4)), 1, cl(t / 0.25))
        for i, (t0, im) in enumerate(zip(times, tiles)):
            q = t - t0
            if q > 0:
                paste_anim(fr, im, W / 2 + (1 - ease_out(q / 0.35)) * (W if i % 2 else -W), 650 + i * 230, 1, cl(q / 0.15))
        return fr
    return dict(draw=draw, min=3, sfx=[("pop", t0, 0.6) for t0 in times])


RANK_COLOR = [(255, 213, 74), (230, 230, 230), (224, 160, 96)]


def rank(s, ctx):
    """🏆 순위형: 위 고정 제목(spec.rank.title 2줄 + sub) + 왼쪽 1~N 순위판. 이 장면까지 나온 rank 장면의 name 이 채워지고,
    이 장면의 name 은 노란색으로 뽁. place 가 없으면 빈 판(훅). 배경 = image 사진 무빙 또는 clip.
    store = {"addr", "hours", "tel"} 이 있으면 제목 아래 가게 정보 카드 (머리줄 = info), 아래 칩은 안 씀."""
    cfg = ctx.spec.get("rank", {})
    done = [x for x in ctx.spec["scenes"][: ctx.cur + 1] if x.get("type") == "rank" and x.get("place") and x.get("name")]
    n = max([5] + [int(x["place"]) for x in done])
    head = text_img([rich(x, WHITE, YEL) for x in cfg.get("title", [])], 96, "Black", 10) if cfg.get("title") else None
    sub = text_img([rich(cfg["sub"], (255, 214, 102))], 52, "ExtraBold", 7) if cfg.get("sub") else None
    basis = text_img([[(cfg["basis"], (220, 220, 220))]], 34, "Bold", 5, shadow=False) if cfg.get("basis") else None
    rows = [(text_img([[(f"{i + 1}.", RANK_COLOR[i] if i < 3 else WHITE)]], 84, "Black", 8), i) for i in range(n)]
    names = {int(x["place"]): text_img([[(x["name"], YEL if x is s else WHITE)]], 70, "Black", 8) for x in done}
    st = s.get("store") or {}
    card = store_card(s.get("info", ""), [(k, st[f]) for k, f in (("주소", "addr"), ("시간", "hours"), ("문의", "tel")) if st.get(f)], ctx.gold) if st else None
    info = label_chip(s["info"], ctx.gold) if s.get("info") and not card else None
    card_y = 200 + (head.height if head else 0) - 10  # 카드가 있으면 부제 자리에 (부제는 안 그림)
    img = Still(ctx.path(s["image"])).img if s.get("image") else None
    bgc = ctx.clip(s["clip"]) if s.get("clip") else None
    z0, z1 = s.get("zoom", [1.0, 1.12])

    def draw(t, dur):
        fr = (zoom(img, z0 + (z1 - z0) * ease_io(t / dur)) if img else bgc.get(src_time(s, t)) if bgc else Image.new("RGB", (W, H), DARK)).convert("RGBA")
        fr.alpha_composite(GRAD_TOP)
        if head:
            fr.alpha_composite(head, ((W - head.width) // 2, 200))
        if sub and not card:
            fr.alpha_composite(sub, ((W - sub.width) // 2, 200 + (head.height if head else 0) - 10))
        for num, i in rows:
            y = 880 + i * 88
            fr.alpha_composite(num, (30, y - num.height // 2))
            nm = names.get(i + 1)
            if nm is not None:
                if int(s.get("place") or 0) == i + 1:
                    q = t - 0.25
                    if q > 0:
                        paste_anim(fr, nm, 130 + nm.width / 2 * ease_back(q / 0.35), y, ease_back(q / 0.35), cl(q / 0.15))
                else:
                    fr.alpha_composite(nm, (130, y - nm.height // 2))
        if card:
            q = cl((t - 0.4) / 0.35)
            if q > 0: paste_anim(fr, card, W / 2 - (1 - ease_out(q)) * 60, card_y + card.height / 2, 1, q)
        if info:
            pop_in(fr, info, t, 0.5, W / 2, 1640)
        if basis:
            fr.alpha_composite(basis, ((W - basis.width) // 2, 1760))
        return fr
    return dict(draw=draw, min=3, sfx=[("pop", 0.25, 0.6)] if s.get("place") else [])


def outro(s, ctx):
    """마무리: 세 원본이 가로 띠로 엇갈려 들어오고 → 가운데 정보 판 (로고·이름·두 줄)."""
    panels = [(ctx.clip(k) if k in ctx.spec.get("clips", {}) else Still(ctx.path(k)), at) for k, at in s.get("clips", [])]
    ph = H // max(1, len(panels)); g = ctx.gold
    panel = info_panel(ctx.logo(0.6), s.get("title", ctx.brand.get("name", "")), s.get("line1", ""), s.get("line2", ""), g)

    def draw(t, dur):
        fr = Image.new("RGBA", (W, H), DARK + (255,))
        for i, (c, at) in enumerate(panels):
            p = ease_out((t - i * 0.12) / 0.45); img = c.get(at + t * 0.7)
            off = (i - (len(panels) - 1) / 2) * 120
            crop = ImageEnhance.Brightness(img.crop((0, int(H / 2 - ph / 2 + off), W, int(H / 2 + ph / 2 + off)))).enhance(0.62)
            fr.paste(crop, (int((1 - p) * (W if i % 2 == 0 else -W)), i * ph))
        d = ImageDraw.Draw(fr)
        for i in range(1, len(panels)):
            d.rectangle((0, i * ph - 4, W, i * ph + 4), fill=g + (255,))
        q = t - 0.45
        if q > 0:
            paste_anim(fr, panel, W / 2, 900, 0.7 + 0.3 * ease_back(q / 0.45), cl(q / 0.2))
        return fr
    return dict(draw=draw, min=3.5, sfx=[("swish", 0, 0.5), ("ding", 0.5, 0.6)])


def ending(s, ctx):
    """채널 엔딩 영상 (assets/channels/<채널>/ending.mp4) 그대로, 소리도 그대로."""
    c = Clip(ctx.ending_path(), grade=False)

    def draw(t, dur):
        return c.get(t).convert("RGBA")
    return dict(draw=draw, min=ctx.ending_dur(), subs=False, overlay=False, tr="fadeblack", sfx=[], close=c)


TYPES = {f.__name__: f for f in (hook, title, pin, timeline, split, price, feature, clip, photo, card, rank, outro, ending)}
