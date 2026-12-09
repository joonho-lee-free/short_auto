"""🧽 원본 대표 장면에서 자막·글자만 AI로 지우기 (선택 기능, 참고용 이미지 — 결과물에 그대로 쓰지 않음)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


ERASE_TEXT_PROMPT = (
    "Edit this exact image: remove ALL overlaid text — subtitles, captions, titles, stickers, emoji, watermarks, logos and "
    "any graphic text boxes or banners — and naturally rebuild what was behind them. Keep EVERYTHING else identical: same "
    "framing, people, hands, product, objects, colors and lighting. Do not add anything new. One single photo, same aspect ratio."
)


def _image_aspect(src: Path) -> str:
    res = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(src)],
                         capture_output=True, text=True)
    try:
        w, h = (int(x) for x in res.stdout.strip().split(",")[:2])
    except ValueError:
        return "9:16"
    r = w / h if h else 0.5625
    choices = {"9:16": 9 / 16, "3:4": 3 / 4, "1:1": 1.0, "4:3": 4 / 3, "16:9": 16 / 9}
    return min(choices, key=lambda k: abs(choices[k] - r))


def erase_text_image(src: Path, dest: Path) -> Path:
    """Higgsfield 이미지 편집(nano_banana_pro, 원본을 참고 이미지로)으로 글자만 지움."""
    import httpx

    from app.production.service import _run_higgsfield_generate

    url = _run_higgsfield_generate(job_type="nano_banana_pro", prompt=ERASE_TEXT_PROMPT, aspect_ratio=_image_aspect(src),
                                   reference_images=[src], resolution="1k")
    resp = httpx.get(url, timeout=90.0, follow_redirects=True)
    if resp.status_code != 200 or len(resp.content) < 1000:
        raise RuntimeError(f"이미지 다운로드 실패 (HTTP {resp.status_code})")
    dest.write_bytes(resp.content)
    return dest


# ── 🤖 씬 영상에서 글자 지우기 (FLUX 3 Video Edit · 1초 1크레딧 · 앞 15초) ──────────────
VIDEO_ERASE_MODEL = "flux_3_video_edit"
VIDEO_ERASE_PROMPT = ("Remove ALL overlaid text — subtitles, captions, titles, stickers, watermarks and graphic text boxes — and naturally "
                      "rebuild what was behind them. Keep everything else exactly the same: framing, people, hands, food, objects, motion, colors.")


def erase_text_video(project_dir: Path, video: Path) -> Path:
    """영상 → AI 글자 지우기 → 같은 파일로 교체. 처음 영상은 <이름>_orig.mp4 로 백업, 원래 소리 유지."""
    import httpx

    from app.production.pricing import record_usage_credits
    from app.production.service import _extract_url_from_higgsfield_output, _get_audio_duration, _resolve_higgsfield_bin

    orig = video.with_name(f"{video.stem}_orig.mp4")
    if not orig.exists():
        shutil.copy2(video, orig)
    res = subprocess.run([_resolve_higgsfield_bin(), "generate", "create", VIDEO_ERASE_MODEL, "--prompt", VIDEO_ERASE_PROMPT,
                          "--video", str(orig), "--wait", "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20 * 60)
    if res.returncode != 0:
        raise RuntimeError(f"AI 글자 지우기 실패: {(res.stderr or res.stdout or '').strip()[-400:]}")
    r = httpx.get(_extract_url_from_higgsfield_output(res.stdout), timeout=180.0, follow_redirects=True)
    if r.status_code != 200 or len(r.content) < 10000:
        raise RuntimeError(f"영상 다운로드 실패 (HTTP {r.status_code})")
    ai = video.with_name(f"{video.stem}_erase_tmp.mp4")
    ai.write_bytes(r.content)
    out = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(ai), "-i", str(orig), "-map", "0:v", "-map", "1:a?", "-c:v", "copy", "-c:a", "aac",
                          "-shortest", str(video)], capture_output=True, text=True)
    ai.unlink(missing_ok=True)
    if out.returncode != 0:
        raise RuntimeError(f"소리 합치기 실패: {out.stderr[-300:]}")
    secs = min(15.0, _get_audio_duration(orig))
    record_usage_credits(project_dir, 0, VIDEO_ERASE_MODEL, secs, float(round(secs)), kind="regenerate")
    return video


def restore_text_video(video: Path) -> None:
    """🤖 지우기 전 영상으로 되돌리기."""
    orig = video.with_name(f"{video.stem}_orig.mp4")
    if not orig.exists():
        raise ValueError("되돌릴 원래 영상이 없어요")
    shutil.move(str(orig), str(video))
