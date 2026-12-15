"""🏗️ 제작사례 템플릿 조립: spec.json → 나레이션(ash 1.4배) → 장면·전환·자막 렌더 → 소리 믹스(-14 LUFS) → final.mp4

프로젝트 폴더/case/spec.json 이 원료 전부. 경로는 case/ 기준.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from app.core.media import probe_duration, run_ffmpeg
from app.core.paths import find_repo_root

from . import scenes as S
from .gfx import FPS, GRAD_BOT, H, THEME, W, WHITE, cl, ease_back, ease_out, font, paste_anim, pill, rich, text_img
from .transitions import AUTO, SFX as TR_SFX, TR, transition

AMB_VOL = 0.32      # 현장음 기본 볼륨 (나레이션 밑에 깔림)
SUB_Y = 1400        # 자막 가운데 y
MAX_CHARS, LINES = 14, 2


# ── 자막: 한 화면 최대 2줄 × 14자, 어절 경계, *강조* 노랑 ──
def _words(text):
    words, cur = [], []
    for seg, col in rich(text):
        for i, part in enumerate(seg.split(" ")):
            if i and cur:
                words.append(cur); cur = []
            if part:
                cur.append((part, col))
    if cur:
        words.append(cur)
    return words


_BOUND = ("수", "것", "거", "때", "줄", "듯", "원", "원부터", "원~", "원이면")


def _glue(words):
    """'2만 5천 원부터' · '빠질 수' 처럼 끊으면 어색한 어절은 붙여 둠."""
    out = []
    for w in words:
        txt = "".join(t for t, _ in w)
        prev = "".join(t for t, _ in out[-1]) if out else ""
        num = prev[-1:].isdigit() or prev[-1:] in ("만", "천", "억")
        if out and (txt.rstrip(",.!?") in _BOUND or (num and (txt[:1].isdigit() or txt[:1] in "원천만"))):
            out[-1] = out[-1] + [(" ", WHITE)] + w
        else:
            out.append(w)
    return out


def _wlen(w):
    return sum(len(t) for t, _ in w)


def _pack(words):
    """어절 → 줄(14자). 쉼표에서 끊는 걸 먼저, 짧은 줄은 다음 구절과 이어 채움."""
    lines, cur, n = [], [], 0
    clause = []
    for w in words + [None]:
        if w is not None:
            clause.append(w)
            if not "".join(t for t, _ in w).endswith(","):
                continue
        if not clause:
            break
        cl_len = sum(_wlen(x) for x in clause) + len(clause) - 1
        if cur and n + 1 + cl_len > MAX_CHARS and n >= 7:
            lines.append(cur); cur, n = [], 0
        for x in clause:
            if cur and n + 1 + _wlen(x) > MAX_CHARS:
                lines.append(cur); cur, n = [], 0
            n += _wlen(x) + (1 if cur else 0); cur.append(x)
        clause = []
    if cur:
        lines.append(cur)
    if len(lines) > 1 and sum(_wlen(x) for x in lines[-1]) <= 5 and len(lines[-2]) > 1:
        lines[-1].insert(0, lines[-2].pop())  # 마지막 화면에 한 단어만 남지 않게
    return lines


def _line(words):
    out = []
    for i, w in enumerate(words):
        if i:
            out.append((" ", WHITE))
        out += w
    t, c = out[-1]
    out[-1] = (t.rstrip(",."), c)
    return out


def screens(text):
    """나레이션 → 자막 화면들. 문장(. ! ?)마다 새 화면, 한 화면은 두 줄까지."""
    res = []
    for sent in re.split(r"(?<=[.!?]\*)\s+|(?<=[.!?])\s+", text.strip()):
        lines = _pack(_glue(_words(sent)))
        res += [[_line(l) for l in lines[i:i + LINES]] for i in range(0, len(lines), LINES)]
    return res


def manual_screens(items):
    """spec 의 sub: ["첫 줄/둘째 줄", ...] (직접 나눈 자막)."""
    return [[rich(x.strip()) for x in it.split("/")] for it in items]


def plain(text):
    return text.replace("*", "")


class Ctx:
    def __init__(self, project_dir: Path):
        self.project = project_dir
        self.dir = project_dir / "case"
        self.spec = json.loads((self.dir / "spec.json").read_text(encoding="utf-8"))
        self.root = find_repo_root()
        self.brand = self.spec.get("brand", {})
        th = {**THEME, **{k: tuple(v) for k, v in self.spec.get("theme", {}).items()}}
        self.gold, self.accent, self.deep = th["gold"], th["accent"], th["deep"]
        self.channel = self.spec.get("channel", "")
        self.readers: dict[int, list] = {}
        self.cur = 0
        self._logo = None

    def path(self, p) -> Path:
        q = Path(p)
        return q if q.is_absolute() else (self.dir / q)

    def clip(self, key):
        c = S.Clip(self.path(self.spec["clips"][key]), grade=self.spec.get("grade", True))
        self.readers.setdefault(self.cur, []).append(c)
        return c

    def nar_dur(self, s):
        return s.get("_nar_dur", 0.0)

    def logo(self, scale):
        p = self.brand.get("logo")
        if not p:
            return None
        if self._logo is None:
            im = Image.open(self.path(p)).convert("RGBA")
            cut = self.brand.get("logo_alpha_cut")  # 배경이 반투명한 로고 정리 (예: 110)
            if cut:
                im.putalpha(im.split()[3].point(lambda v: 0 if v < cut else min(255, int((v - cut) * 1.8))))
            self._logo = im
        lg = self._logo
        return lg.resize((int(lg.width * scale), int(lg.height * scale)), Image.LANCZOS)

    def chan(self, name) -> Path:
        return self.root / "assets" / "channels" / self.channel / name

    def ending_path(self):
        return self.chan("ending.mp4")

    def ending_dur(self):
        return probe_duration(self.ending_path())

    def preset(self) -> dict:
        p = self.chan("preset") / "production_settings.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def bgm(self) -> Path:
        for p in (self.project / "bgm.mp3", self.chan("bgm.mp3")):
            if p.exists():
                return p
        return self.root / "assets" / "bgm" / "channel_bgm.mp3"

    def sfx(self, name) -> Path:
        return self.root / "assets" / "sfx" / f"{name}.wav"


# ── 나레이션 ──
def make_tts(ctx: Ctx, settings=None) -> None:
    """나레이션이 있는 장면마다 wav (문장·목소리가 같으면 다시 안 만듦 → 크레딧·시간 절약)."""
    pre = ctx.preset(); v = ctx.spec.get("voice", {})
    voice = v.get("voice", pre.get("tts_voice", "ash")); speed = float(v.get("speed", pre.get("tts_speed", 1.4)))
    inst = v.get("instructions", pre.get("tts_instructions", ""))
    session = None
    for i, s in enumerate(ctx.spec["scenes"]):
        if s.get("nar_wav"):  # 이미 있는 목소리 파일 그대로 (성우 녹음 등)
            s["_nar_wav"] = str(ctx.path(s["nar_wav"])); s["_nar_dur"] = probe_duration(ctx.path(s["nar_wav"]))
            continue
        if not s.get("nar"):
            continue
        txt = plain(s["nar"])
        key = hashlib.sha1(f"{txt}|{voice}|{speed}|{inst}".encode()).hexdigest()[:8]
        out = ctx.dir / "tts" / f"{i + 1:02d}_{key}.wav"
        if not out.exists():
            if session is None:
                from app.core.settings import load_settings
                from app.production.structured_scenes import _TtsSession

                session = _TtsSession(settings or load_settings(ctx.root), None)
                session.engine = "openai"
            session.synthesize(txt, out, voice=voice, instructions=inst, speed=speed)
            print("tts", out.name, file=sys.stderr)
        s["_nar_wav"] = str(out); s["_nar_dur"] = probe_duration(out)


# ── 타임라인 ──
def build(ctx: Ctx) -> list[dict]:
    plan, k = [], 0
    for i, s in enumerate(ctx.spec["scenes"]):
        ctx.cur = i
        d = S.TYPES[s["type"]](s, ctx)
        nar = s.get("_nar_dur", 0.0); off = s.get("nar_off", 0.15)
        dur = s.get("dur") or max(d["min"], (nar + off + s.get("pad", 0.45)) if nar else 0)
        if s.get("to") is not None and "speed" not in s and "ramp" not in s:
            s["speed"] = (s["to"] - s.get("at", 0)) / dur  # at~to 구간을 장면 길이에 맞춤 (빨리감기)
        tr = s.get("tr") or d.get("tr") or "auto"
        if i == 0:
            tr = None
        elif tr == "auto":
            tr = AUTO[k % len(AUTO)]; k += 1
        if s.get("sub"):
            scr = manual_screens(s["sub"])
        else:
            scr = screens(s["nar"]) if s.get("nar") and d.get("subs", True) else []
        plan.append(dict(s=s, name=s.get("name", s["type"]), dur=dur, tr=tr, draw=d["draw"], sfx=d["sfx"] + s.get("sfx", []),
                         overlay=d.get("overlay", True) and ctx.spec.get("overlay", True), nar_off=off, nar=nar,
                         subs=[(sc, text_img(sc, 74, "ExtraBold", 9)) for sc in scr], close=d.get("close"),
                         say=[(a, b, say_box(x)) for a, b, x in s.get("say", [])]))
    t = 0.0
    for p in plan:
        p["start"] = t; t += p["dur"]
    return plan


def _overlay_layer(ctx: Ctx):
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if ctx.spec.get("watermark", True) and ctx.chan("watermark.png").exists():
        wm = Image.open(ctx.chan("watermark.png")).convert("RGBA")
        wm = wm.resize((int(wm.width * 1.15), int(wm.height * 1.15)), Image.LANCZOS)
        wm.putalpha(wm.split()[3].point(lambda v: int(v * 0.72))); lay.alpha_composite(wm, (38, 70))
    pl = ctx.spec.get("pill") or ([ctx.brand["tag"], ctx.brand["name"]] if ctx.brand.get("tag") else None)
    if pl:
        im = pill(pl[0], pl[1], ctx.accent); lay.alpha_composite(im, (W - im.width - 38, 72))
    return lay


def say_box(text):
    """원래 목소리 자막: 검은 반투명 상자 + 흰 글씨 (나레이션 자막과 구분)."""
    lines = [rich(x.strip()) for x in text.split("/")]
    t = text_img(lines, 64, "Bold", 0, gap=10, shadow=False)
    box = Image.new("RGBA", (t.width + 40, t.height + 10), (0, 0, 0, 0))
    ImageDraw.Draw(box).rounded_rectangle((0, 0, box.width - 1, box.height - 1), 22, fill=(0, 0, 0, 165))
    box.alpha_composite(t, (20, 0))
    return box


def _draw_subs(fr, p, tl):
    for a, b, im in p["say"]:
        if a <= tl < b:
            paste_anim(fr, im, W / 2, SUB_Y, 1, cl((tl - a) / 0.12))
    if not p["subs"]:
        return
    d = p["nar"] or (p["dur"] - p["nar_off"]); t = tl - p["nar_off"]
    tot = sum(len(x) for sc, _ in p["subs"] for ln in sc for x, _ in ln) or 1; a = 0.0
    for j, (sc, im) in enumerate(p["subs"]):
        b = a + d * sum(len(x) for ln in sc for x, _ in ln) / tot
        if a - 0.05 <= t < (b + 0.35 if j == len(p["subs"]) - 1 else b):
            q = (t - a + 0.05) / 0.22
            paste_anim(fr, im, W / 2, SUB_Y + (1 - ease_out(q)) * 26, 0.88 + 0.12 * ease_back(q), cl(q * 1.8))
        a = b


def scene_frame(plan, i, tl, ov):
    p = plan[i]
    fr = p["draw"](max(0.0, tl), p["dur"])
    fr = fr if fr.mode == "RGBA" else fr.convert("RGBA")
    if p["subs"] or p["say"]:
        fr.alpha_composite(GRAD_BOT); _draw_subs(fr, p, tl)
    if p["overlay"]:
        fr.alpha_composite(ov)
    return fr


def frame_at(plan, T, ov):
    i = max(k for k in range(len(plan)) if plan[k]["start"] <= T + 1e-9)
    tl = T - plan[i]["start"]
    if i + 1 < len(plan) and plan[i + 1]["tr"] and T > plan[i + 1]["start"] - TR / 2:
        n = i + 1; pr = (T - (plan[n]["start"] - TR / 2)) / TR
        return transition(plan[n]["tr"], scene_frame(plan, i, tl, ov), scene_frame(plan, n, T - plan[n]["start"], ov), pr)
    if i > 0 and plan[i]["tr"] and tl < TR / 2:
        pr = (tl + TR / 2) / TR
        return transition(plan[i]["tr"], scene_frame(plan, i - 1, T - plan[i - 1]["start"], ov), scene_frame(plan, i, tl, ov), pr)
    return scene_frame(plan, i, tl, ov).convert("RGB")


def _close(ctx, plan, i):
    for c in ctx.readers.pop(i, []):
        c.close()
    if plan[i].get("close"):
        plan[i]["close"].close()


# ── 미리보기 (렌더 전 확인용 장면 모음) ──
def preview(ctx: Ctx, plan) -> Path:
    ov = _overlay_layer(ctx); tw, th = 270, 480; cols = 6
    rows = (len(plan) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * cols, (th + 56) * rows), (18, 18, 22)); d = ImageDraw.Draw(sheet); f = font("Bold", 24)
    for i, p in enumerate(plan):
        T = p["start"] + p["dur"] * 0.7
        im = frame_at(plan, T, ov).resize((tw, th))
        x, y = (i % cols) * tw, (i // cols) * (th + 56)
        sheet.paste(im, (x, y)); d.text((x + 8, y + th + 10), f"{i + 1}. {p['name']} {p['dur']:.1f}초 {p['tr'] or ''}", font=f, fill=(230, 230, 230))
    for i in range(len(plan)):
        _close(ctx, plan, i)
    out = ctx.dir / "preview.jpg"; sheet.save(out, quality=85)
    return out


def render_video(ctx: Ctx, plan) -> Path:
    total = plan[-1]["start"] + plan[-1]["dur"]; out = ctx.dir / "video.mp4"; ov = _overlay_layer(ctx)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", str(out)],
                         stdin=subprocess.PIPE)
    done = 0
    for k in range(int(total * FPS)):
        T = k / FPS
        p.stdin.write(frame_at(plan, T, ov).tobytes())
        while done < len(plan) - 1 and T > plan[done]["start"] + plan[done]["dur"] + TR:
            _close(ctx, plan, done); done += 1
        if k % 150 == 0:
            print(f"frame {k}/{int(total * FPS)}", file=sys.stderr, flush=True)
    p.stdin.close(); p.wait()
    for i in range(len(plan)):
        _close(ctx, plan, i)
    return out


def _atempo(rate):
    out = []
    while rate > 2.0:
        out.append("atempo=2.0"); rate /= 2
    return out + [f"atempo={rate:.4f}"]


# ── 소리: 나레이션·원래 목소리(BGM 줄임) + 현장음·효과음 + BGM, -14 LUFS ──
def mix(ctx: Ctx, plan) -> Path:
    total = plan[-1]["start"] + plan[-1]["dur"]
    ins, voice, fx = [], [], []
    ms = lambda t: int(max(0, t) * 1000)
    st_fmt = "aresample=48000,aformat=channel_layouts=stereo"

    def add(path, pre=()):
        ins.extend([*pre, "-i", str(path)]); return sum(1 for x in ins if x == "-i") - 1

    end_start = total
    for p in plan:
        s, st = p["s"], p["start"]
        if s["type"] == "ending":
            end_start = st
            k = add(ctx.ending_path()); fx.append(f"[{k}:a]{st_fmt},adelay={ms(st)}:all=1[f{k}]")
        if s.get("_nar_wav"):
            k = add(s["_nar_wav"]); voice.append(f"[{k}:a]{st_fmt},adelay={ms(st + p['nar_off'])}:all=1[v{k}]")
        for key, vol, bus in (("keep_audio", 1.0, voice), ("amb", AMB_VOL, fx)):
            if s.get(key) and s.get("clip"):
                v = vol if s[key] is True else float(s[key]); a0 = s.get("at", 0); d = p["dur"]
                rate = (S.src_time(s, d) - a0) / d
                tempo = ",".join(_atempo(rate)) + "," if 0.5 <= rate and abs(rate - 1) > 0.05 and key == "amb" else ""
                a1 = a0 + d * (rate if tempo else 1)
                k = add(ctx.path(ctx.spec["clips"][s["clip"]])); tag = "v" if bus is voice else "f"
                bus.append(f"[{k}:a]atrim={a0}:{a1},asetpts=PTS-STARTPTS,{tempo}{st_fmt},volume={v},afade=t=in:d=0.2,"
                           f"afade=t=out:st={max(0, d - 0.25)}:d=0.25,adelay={ms(st)}:all=1[{tag}{k}]")
        if p["tr"] and TR_SFX.get(p["tr"]):
            k = add(ctx.sfx(TR_SFX[p["tr"]]))
            fx.append(f"[{k}:a]{st_fmt},volume={0.7 if p['tr'] == 'flash' else 0.5},adelay={ms(st - 0.25)}:all=1[f{k}]")
        for n, t, v in p["sfx"]:
            k = add(ctx.sfx(n)); fx.append(f"[{k}:a]{st_fmt},volume={v * 0.75},adelay={ms(st + t)}:all=1[f{k}]")
    kb = add(ctx.bgm(), ("-stream_loop", "-1"))
    lab = lambda l: l.rsplit("[", 1)[1].rstrip("]")
    g = voice + fx
    g.append("".join(f"[{lab(l)}]" for l in voice) + f"amix=inputs={len(voice)}:normalize=0,asplit=2[voi][sc]")
    g.append(f"[{kb}:a]atrim=0:{end_start + 0.3},asetpts=PTS-STARTPTS,{st_fmt},volume={ctx.spec.get('bgm_volume', 0.30)},"
             f"afade=t=in:d=0.4,afade=t=out:st={max(0, end_start - 1.5)}:d=1.5[bgr]")
    g.append("[bgr][sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[bgm]")
    g.append("".join(f"[{lab(l)}]" for l in fx) + f"amix=inputs={len(fx)}:normalize=0[fxm]" if fx else "anullsrc=r=48000:cl=stereo,atrim=0:0.1[fxm]")
    g.append(f"[voi][bgm][fxm]amix=inputs=3:normalize=0,atrim=0:{total},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[out]")
    out = ctx.dir / "mix.wav"
    run_ffmpeg([*ins, "-filter_complex", ";".join(g), "-map", "[out]", "-c:a", "pcm_s16le", str(out)], error="소리 믹스 실패")
    return out


def finish(ctx: Ctx, video: Path, audio: Path) -> Path:
    out = ctx.project / "final.mp4"
    run_ffmpeg(["-i", str(video), "-i", str(audio), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                "-movflags", "+faststart", str(out)], error="합치기 실패")
    return out


def save_timeline(ctx, plan):
    tl = [dict(n=i + 1, name=p["name"], type=p["s"]["type"], start=round(p["start"], 2), dur=round(p["dur"], 2), tr=p["tr"])
          for i, p in enumerate(plan)]
    (ctx.dir / "timeline.json").write_text(json.dumps(dict(total=round(plan[-1]["start"] + plan[-1]["dur"], 2), scenes=tl),
                                                      ensure_ascii=False, indent=1), encoding="utf-8")
    return tl


def run(project_dir: Path, step: str = "preview", settings=None) -> dict:
    """step: preview = 나레이션 + 장면 모음 사진 (렌더 전 확인) / render = 전체 렌더 + 믹스 + final.mp4"""
    ctx = Ctx(project_dir)
    make_tts(ctx, settings)
    plan = build(ctx)
    res = dict(total=round(plan[-1]["start"] + plan[-1]["dur"], 2), scenes=save_timeline(ctx, plan))
    if step == "preview":
        res["preview"] = str(preview(ctx, plan))
    else:
        res["final"] = str(finish(ctx, render_video(ctx, plan), mix(ctx, plan)))
    return res
