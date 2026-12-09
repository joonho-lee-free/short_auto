"""🎬 앱 안 영상 생성 (Higgsfield 프로그램 = 기존 씬 제작과 같은 경로).

편 1개 (목표 15초):
  1) 시작 장면 1장: 상품 사진(레퍼런스) + 장면 1 묘사 → 이미지 모델 (나노바나나)
  2) 조각 영상 N개: 모델이 한 번에 만들 수 있는 길이로 나눔 (Grok 5초×3, Veo 8초×2, Kling 10초+5초 …)
     2번째 조각부터는 앞 조각의 마지막 장면에서 이어서 생성 (앞씬 매칭)
  3) 이어 붙이고 15초로 맞춤
  4) 소리: 대사가 있으면 앱 TTS 음성(한국어) + 모델이 만든 소리를 배경으로 낮게 / 대사 없음(ASMR)이면 모델 소리 그대로
     (네이티브 대사 모델 = 모델이 직접 한국어로 말함 → 소리 그대로)
  5) inbox/001_가이드형.mp4 로 저장 → ⑦ 검토에 바로 나타남
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.shopping.campaigns import now_iso, read_state, update_state
from app.shopping.plan import read_plan

TARGET_SECONDS = 15
IMAGE_MODEL = "nano_banana_pro"
IMAGE_CREDITS = 2.0  # 시작 장면 1장 (Nano Banana Pro 1k)
DEFAULT_MODEL = "kling_o3_flf"
# Higgsfield 계정에서 get_cost 로 확인한 값 (2026-11-15, 세로 9:16 · 720p · Standard). 값이 바뀌면 여기만 고치면 됨.
# segments = 15초를 만드는 조각 길이. prices = 조각 길이별 크레딧.
GEN_MODELS: list[dict] = [
    # cut = 복제형(컷마다 한 클립)에서 쓸 수 있는 길이 범위와 1초당 크레딧. None 이면 복제형 불가
    {"id": "kling_o3_flf", "label": "Kling O3 Standard (기본)", "note": "컷 길이 그대로(3~15초) · 끝 장면 = 첫 장면(루프) · 대사는 앱 음성",
     "segments": [15], "prices": {15: 18.75}, "cut": {"min": 3, "max": 15, "per_second": 1.25}},
    {"id": "grok_video_v15_lite", "label": "Grok 1.5 Lite (가장 저렴)", "note": "컷 길이 그대로(1~15초) · 대사는 앱 음성",
     "segments": [5, 5, 5], "prices": {5: 5}, "cut": {"min": 1, "max": 15, "per_second": 1.0}},
    {"id": "veo3_1_lite", "label": "Veo 3.1 Lite", "note": "8초 고정이라 복제형(컷 길이 맞추기)엔 못 써요 · 다양화형 전용",
     "segments": [8, 8], "prices": {8: 12}, "cut": None},
    {"id": "seedance_2_0", "label": "Seedance 2.0", "note": "컷 길이 그대로(4~15초) · 끝 장면 지정 · 대사는 앱 음성",
     "segments": [15], "prices": {15: 67.5}, "cut": {"min": 4, "max": 15, "per_second": 4.5}},
    {"id": "seedance_2_5", "label": "Seedance 2.5 (실험)", "note": "AI가 직접 한국어로 말함 (4~15초)", "native_speech": True,
     "segments": [15], "prices": {15: 105}, "cut": {"min": 4, "max": 15, "per_second": 7.0}},
]
FIX_REASONS = {
    "product": "Keep the product EXACTLY as in the reference images: same shape, color, materials, knobs, buttons and proportions. No extra parts, no deformation.",
    "english": "No English or foreign-language speech at all.",
    "scene": "Keep the motion simple and physically natural. No warping, no morphing hands, no extra fingers, no sudden scene changes.",
    "text": "Absolutely no text, letters, captions, logos or watermarks anywhere in the frame.",
}

_EXEC = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shopping-gen")
_ACTIVE: set[tuple[str, int]] = set()
_LOCK = threading.Lock()


def model_info(model_id: str) -> dict:
    return next((m for m in GEN_MODELS if m["id"] == model_id), {"id": model_id, "label": model_id, "note": ""})


def supports_end_frame(model: str) -> bool:
    """끝 장면(end image)을 지정할 수 있는 모델 — 무한 루프에서 끝 화면을 첫 화면과 맞춤."""
    return any(k in model for k in ("kling", "seedance", "minimax"))


def segment_plan(model: str, cfg, target: int = TARGET_SECONDS) -> list[int]:
    """모델이 한 번에 만들 수 있는 길이로 target 초를 나눔. 예) Kling [15], Grok [5,5,5], Veo [8,8]."""
    from app.production.pricing import allowed_durations

    fixed = model_info(model).get("segments")
    if fixed and target == TARGET_SECONDS:
        return list(fixed)

    allowed = [d for d in allowed_durations(model, cfg) if d > 0] or [5]
    usable = sorted(d for d in allowed if d <= target) or [min(allowed)]
    longest = usable[-1]
    segs: list[int] = []
    remain = target
    while remain > 0:
        if remain >= longest:
            segs.append(longest)
            remain -= longest
        else:
            # 남은 길이를 덮는 가장 짧은 길이 (없으면 가장 긴 것)
            fit = [d for d in allowed if d >= remain]
            segs.append(min(fit) if fit else longest)
            remain = 0
    return segs


def segment_credits(model: str, seconds: int, cfg) -> float | None:
    """조각 하나의 크레딧: 확인된 쇼핑 가격 → 없으면 요금표."""
    from app.production.pricing import credits_for

    known = (model_info(model).get("prices") or {}).get(int(seconds))
    if known is not None:
        return float(known)
    _, c = credits_for(model, seconds, cfg)
    return c


def estimate(model: str, count: int, cfg) -> dict:
    segs = segment_plan(model, cfg)
    per = IMAGE_CREDITS
    unknown = False
    for d in segs:
        c = segment_credits(model, d, cfg)
        if c is None:
            unknown = True
        else:
            per += c
    return {
        "model": model,
        "segments": segs,
        "per_video": None if unknown else round(per, 2),
        "total": None if unknown else round(per * max(0, count), 2),
        "images_per_video": 1,
        "image_credits": IMAGE_CREDITS,
        "unknown": unknown,
    }


def cut_gen_seconds(model: str, seconds: float) -> int | None:
    """컷 하나를 만들 길이 (모델 최소~15초, 올림). 복제형이 안 되는 모델은 None."""
    rule = model_info(model).get("cut")
    if not rule:
        return None
    return int(max(rule["min"], min(rule["max"], math.ceil(float(seconds) - 0.05))))


def estimate_cuts(model: str, cuts: list[dict], count: int) -> dict:
    rule = model_info(model).get("cut")
    if not rule or not cuts:
        return {"model": model, "segments": [], "per_video": None, "total": None, "images_per_video": len(cuts),
                "image_credits": IMAGE_CREDITS, "unknown": True, "unsupported": not rule}
    secs = [cut_gen_seconds(model, c["seconds"]) or 0 for c in cuts]
    per = round(sum(secs) * rule["per_second"] + IMAGE_CREDITS * len(cuts), 2)
    return {"model": model, "segments": secs, "per_video": per, "total": round(per * max(0, count), 2),
            "images_per_video": len(cuts), "image_credits": IMAGE_CREDITS, "unknown": False, "unsupported": False,
            "length": round(sum(float(c["seconds"]) for c in cuts), 1)}


def models_with_estimates(count: int, cfg, cuts: list[dict] | None = None) -> list[dict]:
    if cuts:
        return [{**m, **estimate_cuts(m["id"], cuts, count)} for m in GEN_MODELS]
    return [{**m, **estimate(m["id"], count, cfg)} for m in GEN_MODELS]


# ---------------------------------------------------------------------------
# 프롬프트
# ---------------------------------------------------------------------------

STYLE = (
    "Vertical 9:16 Korean shopping short, photorealistic handheld smartphone look, natural light. "
    "PRODUCT-FOCUSED: the product fills most of the frame; people appear only as hands / partial body, face off-frame. "
    "Korean home interior (Korean apartment living room, one-room studio, desk, kitchen). "
    "No text, no captions, no subtitles, no logos, no watermarks, no brand names on screen."
)
# 한 화면 = 한 장면 (시작 장면이 3칸 콜라주로 나와서 영상도 3칸으로 움직이던 문제)
SINGLE_FRAME = (
    "ONE single continuous full-frame photograph filling the whole 9:16 frame, one camera angle, one moment. "
    "NOT a collage, NOT a storyboard, NO split screen, NO multiple panels, NO grid, NO stacked images, NO borders or frames. "
    "Use the reference photos only to match the product's exact look; ignore their layout and backgrounds."
)
MAX_START_TRIES = 3


def _shots_for_segments(shots: list[dict], n: int) -> list[dict]:
    """장면 3개를 조각 N개에 나눠 담음 (조각이 적으면 장면을 합침)."""
    if not shots:
        return [{"image": "", "motion": "", "sound": ""} for _ in range(n)]
    out = []
    for i in range(n):
        group = [s for j, s in enumerate(shots) if min(n - 1, j * n // len(shots)) == i] or [shots[min(i, len(shots) - 1)]]
        out.append({k: " Then ".join(s.get(k, "") for s in group if s.get(k)) for k in ("image", "motion", "sound")})
    return out


def image_prompt(product_name: str, shot: dict, extra: str = "") -> str:
    # 시작 장면은 '첫 장면 하나'만 — 여러 장면을 이어 쓴 글("A Then B Then C")을 주면 칸을 나눠 다 그려 버림
    first = str(shot.get("image") or "").split(" Then ")[0].strip()
    return (
        f"{first or 'The product on a wooden desk in a cozy Korean room, warm lamp light'}. "
        f"The product is exactly the one in the reference images ({product_name}); keep its exact shape, color and details. "
        f"{SINGLE_FRAME} {STYLE} {extra}".strip()
    )


def make_start_image(deps: "Deps", product_name: str, shot: dict, extra: str, refs: list[Path], out: Path,
                     on_retry=None) -> float:
    """시작 장면 만들기 + 여러 칸(콜라주)으로 나오면 다시 (최대 3번). 쓴 크레딧을 돌려줌."""
    from app.shopping.collage import is_collage

    credits = 0.0
    for attempt in range(1, MAX_START_TRIES + 1):
        more = "" if attempt == 1 else (" IMPORTANT: the previous attempt came out as several stacked panels. "
                                         "Draw exactly ONE scene as ONE uninterrupted photo.")
        url = deps.generate(IMAGE_MODEL, image_prompt(product_name, shot, (extra + more).strip()), aspect_ratio="9:16",
                            reference_images=refs, resolution="1k")
        deps.download(url, out)
        credits += IMAGE_CREDITS
        if not is_collage(out):
            return credits
        if on_retry and attempt < MAX_START_TRIES:
            on_retry(attempt)
    raise RuntimeError(f"시작 장면이 {MAX_START_TRIES}번 모두 여러 칸으로 나뉘어 나왔어요 (크레딧 {credits:g} 사용). "
                       "④ 상품 사진에서 ⭐ 를 '한 장에 한 컷' 사진으로 골라 주세요.")


def video_prompt(product_name: str, shot: dict, spoken: str | None, native_speech: bool, extra: str = "") -> str:
    parts = [
        f"{shot.get('motion') or 'Slow push-in on the product, a hand gently interacts with it'}.",
        "Full-screen single shot continuing from the start frame; no split screen, no collage, no panels.",
        f"Product: {product_name}, identical to the start frame.",
        f"Sound: {shot.get('sound') or 'natural product sounds and quiet room tone'}, no music.",
        STYLE,
    ]
    if native_speech and spoken:
        parts.append(
            "The character speaks KOREAN ONLY, natural native Korean accent. "
            f'Spoken line (Korean, verbatim): "{spoken}". Do NOT speak English. Do NOT translate the line.'
        )
    else:
        parts.append("No speech, no voiceover, no talking.")
    if extra:
        parts.append(extra)
    return " ".join(parts)


# ---------------------------------------------------------------------------
# 실행 (외부 호출은 deps 로 바꿔 끼울 수 있게 → 테스트)
# ---------------------------------------------------------------------------

class Deps:
    def generate(self, job_type: str, prompt: str, **kw) -> str:
        from app.production.service import _run_higgsfield_generate

        return _run_higgsfield_generate(job_type=job_type, prompt=prompt, **kw)

    def download(self, url: str, dest: Path) -> None:
        import httpx

        r = httpx.get(url, timeout=180.0, follow_redirects=True)
        if r.status_code != 200 or len(r.content) < 1000:
            raise RuntimeError(f"결과 다운로드 실패 (HTTP {r.status_code})")
        dest.write_bytes(r.content)

    def tts(self, settings, project_dir: Path, text: str, out_wav: Path) -> float:
        from app.production.structured_scenes import _TtsSession

        return _TtsSession(settings, project_dir).synthesize(text, out_wav)


def _ff(args: list[str], cwd: Path | None = None) -> None:
    res = subprocess.run(["ffmpeg", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(cwd) if cwd else None)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg 실패: {res.stderr[-500:]}")


def _last_frame(video: Path, out_png: Path) -> None:
    _ff(["-sseof", "-0.12", "-i", str(video), "-update", "1", "-q:v", "1", str(out_png)])


def _has_audio(p: Path) -> bool:
    from app.shopping.finishing import probe

    return probe(p)[1]


def _join_segments(segs: list[Path], out: Path, target: float) -> None:
    """조각들을 1080×1920 30fps 로 맞춰 이어 붙이고 target 초로 자름 (소리 없는 조각은 무음으로)."""
    from app.shopping.finishing import probe

    args: list[str] = []
    filt: list[str] = []
    labels = ""
    n_in = 0
    for i, s in enumerate(segs):
        dur, has_a = probe(s)
        args += ["-i", str(s)]
        v = n_in
        n_in += 1
        if has_a:
            a = v
        else:
            args += ["-f", "lavfi", "-t", f"{max(dur, 0.1):.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
            a = n_in
            n_in += 1
        filt.append(f"[{v}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p[v{i}]")
        filt.append(f"[{a}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
        labels += f"[v{i}][a{i}]"
    filt.append(f"{labels}concat=n={len(segs)}:v=1:a=1[vc][ac]")
    _ff([*args, "-filter_complex", ";".join(filt), "-map", "[vc]", "-map", "[ac]", "-t", f"{target:.3f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-c:a", "aac", "-b:a", "160k", str(out)])


def _mix_voice(video: Path, voice: Path, out: Path, delay: float, ambient_pct: int = 30) -> None:
    """앱 음성을 delay 초 뒤에 얹고, 원래 소리는 낮게 + 말하는 동안 더 낮게(덕킹)."""
    from app.production.ambient import audio_filter
    from app.shopping.finishing import probe

    total = probe(video)[0]
    ms = int(delay * 1000)
    amb = audio_filter(0, 1, total, ambient_pct)
    # 음성 입력에 지연을 넣기 위해 [1:a] 앞단을 바꿈
    amb = amb.replace("[1:a]aresample=44100", f"[1:a]adelay={ms}|{ms},aresample=44100", 1)
    _ff(["-i", str(video), "-i", str(voice), "-filter_complex", amb, "-map", "0:v", "-map", "[aout]",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", str(out)])


def is_active(campaign_id: str, index: int) -> bool:
    with _LOCK:
        return (campaign_id, index) in _ACTIVE


def _set_gen(path: Path, index: int, **kw) -> None:
    def fn(st: dict) -> None:
        st.setdefault("gen", {}).setdefault(str(index), {}).update(kw)

    update_state(path, fn)


def ref_images(path: Path, state: dict) -> list[Path]:
    d = path / "product" / "images"
    chosen = [d / n for n in (state.get("gen_settings") or {}).get("ref_images") or [] if (d / n).is_file()]
    if chosen:
        return chosen[:4]
    allimgs = sorted(p for p in d.glob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
    # ⭐ 안 골랐으면 여러 칸으로 나뉜 사진(상세 페이지 콜라주)은 빼고 앞 3장
    from app.shopping.collage import is_collage

    single = [p for p in allimgs if not is_collage(p)]
    return (single or allimgs)[:3]


def _fit_clip(raw: Path, out: Path, length: float) -> None:
    """클립을 1080×1920·30fps 로 맞추고 length 초로 자름 (모자라면 마지막 화면을 멈춰서 늘림). 소리는 원래 소리(없으면 무음)."""
    from app.shopping.finishing import probe

    dur, has_a = probe(raw)
    pad = max(0.0, length - dur + 0.05)
    vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p"
    if pad > 0.05:
        vf += f",tpad=stop_mode=clone:stop_duration={pad:.2f}"
    args = ["-i", str(raw)]
    if not has_a:
        args += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
    a_in = "0:a" if has_a else "1:a"
    _ff([*args, "-filter_complex", f"[0:v]{vf}[v];[{a_in}]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad[a]",
         "-map", "[v]", "-map", "[a]", "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-c:a", "aac", "-b:a", "160k", str(out)])


VOICE_DELAY = 0.15  # 컷 시작 후 말이 나오기까지
VOICE_TAIL = 0.3  # 말이 끝나고 다음 컷까지 여유


def generate_cuts(path: Path, index: int, model: str, settings, deps: Deps, video: dict, state: dict, refs: list[Path], fix: dict | None) -> dict:
    """🧬 복제형: 컷마다 시작 장면 → 그 컷 길이의 클립 → 그 컷 대사 음성. inbox/NNN_복제형_p1..pK.mp4 로 저장.

    gen/NNN/cut_K.mp4 (음성 없는 클립)·cut_K_voice.wav·cut_K_start.png 는 ⑨ 다듬기(씬)에서 그대로 씀."""
    cuts = video.get("cuts") or []
    info = model_info(model)
    if not info.get("cut"):
        raise RuntimeError(f"{info.get('label', model)} 은(는) 컷 길이를 맞출 수 없어서 복제형에 못 써요. Kling 이나 Grok 으로 골라 주세요.")
    native = bool(info.get("native_speech"))
    product_name = (state.get("product") or {}).get("name") or state.get("name") or "the product"
    extra = " ".join(FIX_REASONS[r] for r in (fix or {}).get("reasons", []) if r in FIX_REASONS)
    if (fix or {}).get("note"):
        extra += f" Fix this from the previous attempt: {fix['note']}"
    loop = bool((state.get("template") or {}).get("loop", True))

    work = path / "gen" / f"{index:03d}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    k_total = len(cuts)
    total_steps = 2 * k_total + 1
    credits = 0.0
    secs_used: list[int] = []

    def step(i: int, label: str) -> None:
        _set_gen(path, index, step=label, step_no=i, step_total=total_steps)

    first_start: Path | None = None
    parts: list[tuple[Path, Path, float, float]] = []  # (클립, 음성 or 빈 경로, 클립 길이, 음성 길이)
    for k, c in enumerate(cuts, start=1):
        shot = {"image": c.get("image", ""), "motion": c.get("motion", ""), "sound": c.get("sound", "")}
        step(2 * k - 1, f"컷 {k}/{k_total} 시작 장면 ({c.get('role') or '장면'})")
        start = work / f"cut_{k}_start.png"
        credits += make_start_image(deps, product_name, shot, extra, refs, start,
                                    on_retry=lambda a, k=k: step(2 * k - 1, f"컷 {k}/{k_total} 시작 장면이 여러 칸으로 나와서 다시 ({a + 1}/{MAX_START_TRIES})"))
        first_start = first_start or start

        g = cut_gen_seconds(model, c["seconds"]) or 5
        step(2 * k, f"컷 {k}/{k_total} 영상 {g}초 만드는 중")
        kw: dict = {"aspect_ratio": "9:16", "start_image": start, "duration": g, "timeout_minutes": 20, "exact_duration": True}
        cut_extra = extra
        if loop and k == k_total and k_total > 1:
            if supports_end_frame(model):
                kw["end_image"] = first_start  # 무한 루프: 마지막 컷 끝 = 첫 컷 첫 화면
            cut_extra = (extra + " End the shot returning to the same framing and product position as the opening frame.").strip()
        line = c.get("line") or ""
        url = deps.generate(model, video_prompt(product_name, shot, line if native else None, native, cut_extra), **kw)
        raw = work / f"cut_{k}_raw.mp4"
        deps.download(url, raw)
        credits += g * info["cut"]["per_second"]
        secs_used.append(g)

        vdur = 0.0
        voice = work / f"cut_{k}_voice.wav"
        if line and not native:
            vdur = float(deps.tts(settings, path, line, voice) or 0.0)
        length = max(float(c["seconds"]), vdur + VOICE_DELAY + VOICE_TAIL if vdur else 0.0)
        clip = work / f"cut_{k}.mp4"
        _fit_clip(raw, clip, length)
        raw.unlink(missing_ok=True)
        parts.append((clip, voice if vdur else Path(""), length, vdur))

    # inbox 저장 (같은 번호 예전 클립은 gen/<번호>/replaced 로)
    step(total_steps, "음성 넣고 inbox 에 저장")
    inbox = path / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    from app.shopping.finishing import clip_index, parts_sig, probe

    replaced = work / "replaced"
    for f in inbox.iterdir():
        if f.is_file() and clip_index(f.name) == index:
            replaced.mkdir(exist_ok=True)
            shutil.move(str(f), str(replaced / f.name))
    fmt = video.get("format") or "복제형"
    dests: list[Path] = []
    cues: list[dict] = []
    t = 0.0
    for k, (clip, voice, length, vdur) in enumerate(parts, start=1):
        dest = inbox / f"{index:03d}_{fmt}_p{k}.mp4"
        if vdur:
            _mix_voice(clip, voice, dest, VOICE_DELAY)
            line = (cuts[k - 1].get("line") or "").strip()
            cues.append({"start": round(t + VOICE_DELAY, 3), "end": round(t + VOICE_DELAY + vdur, 3), "text": line})
        else:
            shutil.copy2(clip, dest)
        dests.append(dest)
        t += probe(dest)[0]
    # 검토용 미리보기 (컷을 이은 한 편)
    try:
        _join_segments(dests, work / "preview.mp4", t)
    except Exception:  # noqa: BLE001 — 미리보기는 없어도 됨
        pass

    def after(st: dict) -> None:
        r = st["results"].setdefault(str(index), {})
        check = {"duration": round(t, 2), "checks": [], "parts_sig": parts_sig(dests), "source": "app", "model": model, "cues": cues}
        if cues:
            check.update({"speech_start": cues[0]["start"], "speech_end": cues[-1]["end"]})
        r.update({"check": check, "checks": []})
        if r.get("status") == "done":
            r["stale"] = True
        st["reviews"][str(index)] = {"status": "pending", "note": "", "at": now_iso()}

    update_state(path, after)
    return {"file": f"inbox/{dests[0].name}" if dests else "", "credits": round(credits, 2), "segments": secs_used, "cuts": len(dests)}


def generate_one(path: Path, index: int, model: str, settings, deps: Deps | None = None, fix: dict | None = None) -> dict:
    deps = deps or Deps()
    state = read_state(path)
    plan = read_plan(path) or {"videos": []}
    video = next((v for v in plan.get("videos", []) if int(v["index"]) == index), None)
    if video is None:
        raise RuntimeError(f"{index}번 영상이 기획에 없어요")
    refs = ref_images(path, state)
    if not refs:
        raise RuntimeError("상품 사진이 없어요 (④ 상품 사진에 올려 주세요)")
    if video.get("cuts"):
        return generate_cuts(path, index, model, settings, deps, video, state, refs, fix)
    from app.production.pricing import load_pricing
    from app.core.paths import find_repo_root

    try:
        cfg = load_pricing(find_repo_root())
    except Exception:
        cfg = None
    info = model_info(model)
    native = bool(info.get("native_speech"))
    segs = segment_plan(model, cfg)
    shots = _shots_for_segments(video.get("shots") or [], len(segs))
    product_name = (state.get("product") or {}).get("name") or state.get("name") or "the product"
    spoken = " ".join(x for x in video.get("spoken_lines") or [] if x.strip())
    extra = " ".join(FIX_REASONS[r] for r in (fix or {}).get("reasons", []) if r in FIX_REASONS)
    if (fix or {}).get("note"):
        extra += f" Fix this from the previous attempt: {fix['note']}"

    work = path / "gen" / f"{index:03d}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    total_steps = 1 + len(segs) + 2
    credits = 0.0

    def step(i: int, label: str) -> None:
        _set_gen(path, index, step=label, step_no=i, step_total=total_steps)

    # 1) 시작 장면
    step(1, "시작 장면 만드는 중 (상품 사진 참고)")
    start = work / "start.png"
    first_shot = (video.get("shots") or [{}])[0]  # 합친 장면 글이 아니라 '첫 장면'만
    credits += make_start_image(deps, product_name, first_shot, extra, refs, start,
                                on_retry=lambda a: step(1, f"시작 장면이 여러 칸으로 나와서 다시 ({a + 1}/{MAX_START_TRIES})"))

    # 2) 조각 영상
    seg_files: list[Path] = []
    cur_start = start
    loop = bool((state.get("template") or {}).get("loop", True))
    for i, d in enumerate(segs):
        step(2 + i, f"영상 {i + 1}/{len(segs)} 만드는 중 ({d}초)")
        line = spoken if (native and i == 0) else None
        # exact_duration: 요금표 길이로 맞추지 않고 그대로 (Kling 15초 한 번에)
        kw: dict = {"aspect_ratio": "9:16", "start_image": cur_start, "duration": d, "timeout_minutes": 20, "exact_duration": True}
        last = i == len(segs) - 1
        if loop and last and supports_end_frame(model):
            kw["end_image"] = start  # 무한 루프: 끝 화면 = 첫 화면
        seg_extra = extra
        if loop and last:
            seg_extra = (extra + " End the shot returning to the same framing and product position as the opening frame.").strip()
        url = deps.generate(model, video_prompt(product_name, shots[i], line, native, seg_extra), **kw)
        seg = work / f"seg_{i + 1}.mp4"
        deps.download(url, seg)
        seg_files.append(seg)
        credits += segment_credits(model, d, cfg) or 0
        if i < len(segs) - 1:
            nxt = work / f"seg_{i + 1}_last.png"
            _last_frame(seg, nxt)
            cur_start = nxt

    # 3) 이어 붙이기 + 4) 소리
    step(2 + len(segs), "이어 붙이고 음성 넣는 중")
    joined = work / "joined.mp4"
    _join_segments(seg_files, joined, TARGET_SECONDS)
    final = work / "final.mp4"
    speech: tuple[float, float] | None = None
    if spoken and not native:
        voice = work / "voice.wav"
        vdur = deps.tts(settings, path, spoken, voice)
        delay = 0.4
        _mix_voice(joined, voice, final, delay)
        speech = (delay, min(TARGET_SECONDS, delay + float(vdur or 0)))
    else:
        shutil.copy2(joined, final)

    # 5) inbox 저장 (같은 번호 예전 클립은 gen/<번호>/replaced 로 옮김)
    step(total_steps, "inbox 에 저장")
    inbox = path / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    from app.shopping.finishing import clip_index, parts_sig, probe

    replaced = work / "replaced"
    for f in inbox.iterdir():
        if f.is_file() and clip_index(f.name) == index:
            replaced.mkdir(exist_ok=True)
            shutil.move(str(f), str(replaced / f.name))
    dest = inbox / f"{index:03d}_{video.get('format') or '영상'}.mp4"
    shutil.copy2(final, dest)
    dur = probe(dest)[0]

    def after(st: dict) -> None:
        r = st["results"].setdefault(str(index), {})
        check = {"duration": round(dur, 2), "checks": [], "parts_sig": parts_sig([dest]), "source": "app", "model": model}
        if speech:
            check.update({"speech_start": round(speech[0], 2), "speech_end": round(speech[1], 2)})
        r.update({"check": check, "checks": []})
        if r.get("status") == "done":
            r["stale"] = True
        st["reviews"][str(index)] = {"status": "pending", "note": "", "at": now_iso()}

    update_state(path, after)
    return {"file": f"inbox/{dest.name}", "credits": credits, "segments": segs}


def _run(path: Path, index: int, model: str, settings, fix: dict | None, deps: Deps | None) -> None:
    cid = path.name
    try:
        _set_gen(path, index, status="running", model=model, error="", started_at=now_iso(), finished_at="", fix=fix or {})
        out = generate_one(path, index, model, settings, deps, fix)
        _set_gen(path, index, status="done", step="완료", finished_at=now_iso(), credits=out["credits"], segments=out["segments"], file=out["file"])
    except Exception as exc:  # noqa: BLE001
        _set_gen(path, index, status="error", error=(str(exc) or exc.__class__.__name__)[-700:], finished_at=now_iso())
    finally:
        with _LOCK:
            _ACTIVE.discard((cid, index))


def queue_generate(path: Path, indexes: list[int], model: str, settings, fix: dict | None = None, deps: Deps | None = None) -> list[int]:
    cid = path.name
    queued: list[int] = []
    for idx in indexes:
        with _LOCK:
            if (cid, idx) in _ACTIVE:
                continue
            _ACTIVE.add((cid, idx))
        _set_gen(path, idx, status="queued", model=model, step="대기 중", error="")
        _EXEC.submit(_run, path, idx, model, settings, fix, deps)
        queued.append(idx)
    return queued


def visible_gen(state: dict, campaign_id: str) -> dict:
    out = {}
    for k, g in (state.get("gen") or {}).items():
        g = dict(g)
        if g.get("status") in ("queued", "running") and not is_active(campaign_id, int(k)):
            g["status"] = "error"
            g["error"] = "서버가 다시 시작돼서 중단됐어요. 다시 생성해 주세요."
        out[k] = g
    return out


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False)


def ceil_div(a: int, b: int) -> int:
    return math.ceil(a / b)
