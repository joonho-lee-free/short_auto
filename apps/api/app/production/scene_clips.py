"""🎬 씬 최종 클립 버전별 저장 (outputs/<프로젝트>/final_clips/).

버전 (variant)
- full  : 영상 + 나레이션 + 자막   → scene_XX_final.mp4
- voice : 영상 + 나레이션 (자막 X) → scene_XX_voice.mp4
- subs  : 영상 + 자막 (나레이션 X) → scene_XX_subs.mp4
- clean : 영상만                   → scene_XX_clean.mp4

🌊 씬 카드 [합치기]의 '원래 소리'가 켜져 있으면 모든 버전에 영상 원래 소리(파도 소리 등)가 깔립니다.
   (꺼져 있거나 원래 소리가 없는 영상이면 나레이션이 없는 버전은 무음 트랙)

모든 버전은 길이가 같습니다 = 나레이션 길이 + 여백 (나레이션이 없으면 영상 길이). 자막 시간은 나레이션 타이밍 그대로라
캡컷에서 버전을 바꿔 끼우거나 음성을 따로 얹어도 싱크가 맞습니다.
"완성 영상"(clip_mode=finished) 씬은 영상 소리를 그대로 쓰고 나레이션·자막을 입히지 않으므로 모든 버전이 같습니다.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

FINAL_CLIPS_DIR = "final_clips"

VARIANTS: dict[str, dict] = {
    "full": {"suffix": "final", "voice": True, "subs": True, "label": "영상 + 나레이션 + 자막"},
    "voice": {"suffix": "voice", "voice": True, "subs": False, "label": "영상 + 나레이션 (자막 없음)"},
    "subs": {"suffix": "subs", "voice": False, "subs": True, "label": "영상 + 자막 (나레이션 없음)"},
    "clean": {"suffix": "clean", "voice": False, "subs": False, "label": "영상만"},
}


def normalize_variant(variant: str | None) -> str:
    v = (variant or "full").strip().lower()
    if v not in VARIANTS:
        raise ValueError(f"알 수 없는 클립 종류입니다: {variant} (full / voice / subs / clean)")
    return v


def clip_path(project_dir: Path, scene_id: int, variant: str = "full") -> Path:
    return project_dir / FINAL_CLIPS_DIR / f"scene_{scene_id:02d}_{VARIANTS[normalize_variant(variant)]['suffix']}.mp4"


def _run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(cwd) if cwd else None)


def build_scene_clip(project_dir: Path, scene_id: int, variant: str = "full") -> dict:
    """씬 클립 한 개를 만들어 final_clips/ 에 저장하고 정보를 돌려줍니다."""
    from app.production.placement import fit_filter
    from app.production.project_settings import get_frame_size
    from app.production.structured_scenes import (
        VOICE_PAD_SECONDS,
        scene_pad,
        _ass_time,
        _read_video_scenes,
        _still_clip,
        _svc,
        build_scene_preview,
        preview_path,
        voice_path,
    )

    variant = normalize_variant(variant)
    spec = VARIANTS[variant]
    svc = _svc()
    scenes = _read_video_scenes(project_dir)
    target = next((sc for sc in scenes if int(sc.get("scene_id", 0)) == scene_id), None)
    if target is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    scenes_dir = project_dir / svc.SCENES_DIR_NAME
    video = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
    start_img = scenes_dir / f"scene_{scene_id:02d}_start.png"
    has_video = video.exists() and video.stat().st_size > 1000
    out = clip_path(project_dir, scene_id, variant)
    out.parent.mkdir(parents=True, exist_ok=True)

    # 완성 영상 씬: 영상 소리 그대로 (나레이션·자막 안 입힘) → 씬 미리보기를 그대로 저장
    # (그 외 씬은 합치기 체크박스와 상관없이 버전 이름 그대로 만듦: full = 영상+나레이션+자막)
    if target.get("clip_mode") == "finished":
        if has_video:
            build_scene_preview(project_dir, scene_id)
        elif start_img.exists():
            _still_clip(project_dir, scene_id, start_img, preview_path(project_dir, scene_id))
        else:
            raise ValueError("이 씬에 영상도 시작 이미지도 없어요. 먼저 영상을 만들거나 [화면만 교체]로 올려 주세요.")
        prev = preview_path(project_dir, scene_id)
        if not prev.exists():
            raise RuntimeError("클립을 만들지 못했어요.")
        shutil.copyfile(prev, out)
        return {"variant": variant, "path": str(out), "has_voice": spec["voice"], "has_subtitles": spec["subs"], "subtitle_error": ""}

    if not has_video and not start_img.exists():
        raise ValueError("이 씬에 영상도 시작 이미지도 없어요. 먼저 영상을 만들거나 [화면만 교체]로 올려 주세요.")

    vp = voice_path(project_dir, scene_id)
    voice_dur = svc._get_audio_duration(vp) if vp.exists() else 0.0
    if has_video:
        video_dur = svc._get_audio_duration(video) or 5.0
        total = voice_dur + scene_pad(project_dir, scene_id) if voice_dur > 0 else video_dur  # 🎙️ 나레이션에 맞춤
    else:
        video_dur = 0.0
        total = (voice_dur + scene_pad(project_dir, scene_id)) if voice_dur > 0 else 3.0
    width, height = get_frame_size(project_dir)

    tmp = scenes_dir / f"_clip_tmp_{scene_id:02d}_{variant}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    sub_error = ""
    has_subs = False
    try:
        fit = fit_filter(project_dir, video if has_video else start_img, width, height) + ",fps=24"
        if has_video:
            pts = max(1.0, total / video_dur) if video_dur > 0.1 else 1.0  # 긴 영상은 빠르게 돌리지 않고 자름
            src = ["-i", str(video.resolve())]
            vf = f"setpts={pts:.6f}*PTS," + fit
        else:
            src = ["-loop", "1", "-i", str(start_img.resolve())]
            vf = fit

        # 🌊 영상 원래 소리 (씬 합치기의 체크박스와 같음): 모든 버전에 나레이션 밑으로 깔림
        from app.production.ambient import ambient_volume, ffmpeg_audio_parts, has_audio, scene_wants_ambient

        use_ambient = has_video and scene_wants_ambient(target) and has_audio(video)
        voice_in = vp if (spec["voice"] and vp.exists()) else None
        if use_ambient:
            audio, audio_out = ffmpeg_audio_parts(video, voice_in, total, ambient_volume(project_dir))
        elif voice_in is not None:
            audio, audio_out = ["-i", str(voice_in.resolve())], ["-map", "1:a:0", "-af", "apad"]
        else:
            audio, audio_out = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"], ["-map", "1:a:0", "-af", "apad"]

        subs: list[dict] = []
        narration = str(target.get("narration", "")).strip()
        if spec["subs"] and narration:
            from app.production.scene_subtitles import scene_preview_subtitles
            from app.production.subtitle_style import ass_header, ass_text, scene_subtitle_style

            sub_style = scene_subtitle_style(project_dir, target)
            sub_end = voice_dur if voice_dur > 0 else total
            subs = scene_preview_subtitles(project_dir, target, sub_end)
            ass = ass_header(sub_style, width, height, name="Sub")
            for s in subs:
                ass.append(
                    f"Dialogue: 0,{_ass_time(s['start'])},{_ass_time(s['end'])},Sub,,0,0,0,,{ass_text(sub_style, s['text'], width, height, s['end'] - s['start'])}"
                )
            (tmp / "sub.ass").write_text("\n".join(ass), encoding="utf-8")

        tail = [
            "-map", "0:v:0", *audio_out, "-t", f"{total:.3f}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            str(out.resolve()),
        ]
        base = ["ffmpeg", "-y", *src, *audio]
        if subs:
            from app.production.subtitle_style import ass_filter

            res = _run(base + ["-vf", vf + "," + ass_filter("sub.ass", tmp)] + tail, cwd=tmp)
            if res.returncode == 0:
                has_subs = True
            else:
                sub_error = res.stderr[-300:]
                res = _run(base + ["-vf", vf] + tail, cwd=tmp)
        else:
            res = _run(base + ["-vf", vf] + tail, cwd=tmp)
        if res.returncode != 0:
            raise RuntimeError(f"클립 생성 실패: {res.stderr[-500:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {
        "variant": variant,
        "path": str(out),
        "has_ambient": use_ambient,
        "has_voice": bool(spec["voice"] and vp.exists()),
        "has_subtitles": has_subs,
        "subtitle_error": sub_error,
    }


def clips_status(project_dir: Path, scene_id: int, url_base: str) -> dict:
    """이 씬에 저장된 버전별 클립 정보."""
    out: dict[str, dict] = {}
    for v, spec in VARIANTS.items():
        p = clip_path(project_dir, scene_id, v)
        if p.exists():
            out[v] = {
                "exists": True,
                "label": spec["label"],
                "url": f"{url_base}?variant={v}",
                "saved_path": str(p),
                "mtime": p.stat().st_mtime,
                "size": p.stat().st_size,
            }
        else:
            out[v] = {"exists": False, "label": spec["label"]}
    return out
