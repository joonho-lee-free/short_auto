"""📐 씬 소재를 출력 화면에 놓기.

- 1:1 소재(세로 화면일 때): 가로 꽉 채우고 윗선 = 위 띠 아랫선 (위 띠가 없으면 맨 위). 아래 띠와 살짝 겹치는 건 의도한 것.
- 그 밖: 비율 유지 + 가운데. 남는 곳은 검정.
"""

from __future__ import annotations

import re
from pathlib import Path

# Higgsfield 모델 정보로 확인 (2026-11-22): aspect_ratio 에 1:1 이 없는 영상 모델
NO_SQUARE_VIDEO_MODELS = ("veo3_1", "veo3_1_lite", "gemini_omni", "hf_mult_motion_control")

_PORTRAIT_PHRASE = re.compile(r"(?i)(?:vertical\s+)?(?<!\d)9:16(?!\d)(?:\s+(?:vertical|portrait)\b)*")


def is_square(media: Path) -> bool:
    from app.production.guide_video import _probe

    try:
        w, h, _ = _probe(media)
    except OSError:
        return False
    return h > 0 and abs(w / h - 1) <= 0.02


def square_prompt(prompt: str) -> str:
    """씬 프롬프트에 박혀 있는 '9:16 세로' 표현이 1:1 요청과 부딪히지 않게."""
    return _PORTRAIT_PHRASE.sub("square 1:1", prompt)


def square_top(project_dir: Path, width: int, height: int) -> int | None:
    """1:1 소재의 윗선(px). 세로 화면이 아니면 None."""
    if height <= width:
        return None
    from app.production.merge_compose import overlay_needed, read_settings, top_band_box

    settings = read_settings(project_dir)
    if not (settings["top_band"].get("enabled") and overlay_needed(settings)):  # 위 띠는 대제목이 있을 때만 그려짐
        return 0
    y, h = top_band_box(settings, project_dir, width, height)
    top = (int(y) + int(h)) // 2 * 2  # yuv420 은 짝수 줄에만 놓임
    return min(top, height - width)


def fit_filter(project_dir: Path, media: Path | None, width: int, height: int) -> str:
    top = square_top(project_dir, width, height) if media and height > width and is_square(media) else None
    y = "(oh-ih)/2" if top is None else top
    return f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:{y}:color=black,setsar=1"


def blur_fill_filter(width: int, height: int) -> str:
    """비율이 다른 영상을 화면에 꽉: 흐린 확대본을 배경에 깔고 원본은 가운데 (가로 화면 + 세로 엔딩 등)."""
    return (f"split[bg][fg];[bg]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
            f"boxblur=30:2,eq=brightness=-0.12[bgb];[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[fgs];"
            f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p")


def clip_for_frame(clip: Path, width: int, height: int, out: Path) -> Path:
    """채널 엔딩처럼 화면비가 다른 공통 클립 → 이 화면 크기로 맞춘 사본 (크기가 같으면 원본 그대로)."""
    import subprocess

    from app.production.guide_video import _probe

    w, h, _ = _probe(clip)
    if (w, h) == (width, height):
        return clip
    if not out.exists() or out.stat().st_mtime < clip.stat().st_mtime:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clip), "-vf", blur_fill_filter(width, height),
                        "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-c:a", "copy", str(out)], check=True)
    return out
