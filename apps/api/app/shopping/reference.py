"""📦 가이드 영상 '참고용' 분리 저장 — 결과물에는 절대 안 들어감 (구조·연출을 보고 우리 걸 새로 만들 때 참고만).

campaign/guide/reference/
  original.mp4              원본 (720p 이하)
  video_only.mp4            화면만 (소리 뺌)
  audio.m4a                 소리만 (말 + 배경음)
  cuts/cut_01.mp4 …         컷(씬)별 원본 조각 (화면 + 소리)
  subtitles_original.srt    원본 말 자막 (받아쓰기, 시간 포함)
  subtitles_ko.srt          🇰🇷 한국어 번역 자막 (같은 시간) — 원본이 한국어면 안 만듦
  cc.<언어>.srt             유튜브에 따로 올라간 자막(CC)이 있으면
  onscreen_text.json        컷별 화면 글자 원문 · 🇰🇷 번역 · 위치
  reference.json            위 목록 + 언어
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

REF_DIR = "guide/reference"
KOREAN = {"ko", "kor", "korean", "한국어"}


def is_korean(language: str | None) -> bool:
    return str(language or "").strip().lower() in KOREAN


def _ff(args: list[str]) -> bool:
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", *args], capture_output=True)
    return res.returncode == 0


def _srt_time(t: float) -> str:
    t = max(0.0, float(t))
    ms = int(round((t - int(t)) * 1000))
    s = int(t)
    if ms == 1000:
        s, ms = s + 1, 0
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d},{ms:03d}"


def srt_text(items: list[tuple[float, float, str]]) -> str:
    out = []
    n = 0
    for a, b, text in items:
        text = str(text or "").strip()
        if not text:
            continue
        n += 1
        out.append(f"{n}\n{_srt_time(a)} --> {_srt_time(max(b, a + 0.3))}\n{text}\n")
    return "\n".join(out)


def ref_dir(path: Path) -> Path:
    return path / REF_DIR


def save_media(video: Path, path: Path, segs: list[tuple[float, float]], transcript: dict | None,
               url: str = "", binary: str = "yt-dlp", runner=None) -> dict:
    """받은 가이드 영상 → 원본·화면만·소리만·컷 조각·원본 자막(srt)·유튜브 자막(CC). 실패한 항목은 건너뜀."""
    ref = ref_dir(path)
    shutil.rmtree(ref, ignore_errors=True)
    (ref / "cuts").mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}

    original = ref / "original.mp4"
    if video.suffix.lower() == ".mp4":
        shutil.copy2(video, original)
    elif not _ff(["-i", str(video), "-c", "copy", "-movflags", "+faststart", str(original)]):
        _ff(["-i", str(video), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", str(original)])
    if not original.exists():
        return {"files": files, "cuts": []}
    files["original"] = f"{REF_DIR}/original.mp4"

    vo = ref / "video_only.mp4"
    if _ff(["-i", str(original), "-an", "-c:v", "copy", "-movflags", "+faststart", str(vo)]) or \
            _ff(["-i", str(original), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(vo)]):
        files["video_only"] = f"{REF_DIR}/video_only.mp4"
    au = ref / "audio.m4a"
    if _ff(["-i", str(original), "-vn", "-c:a", "aac", "-b:a", "128k", str(au)]) and au.exists() and au.stat().st_size > 1000:
        files["audio"] = f"{REF_DIR}/audio.m4a"
    else:
        au.unlink(missing_ok=True)

    cut_files: list[str] = []
    for i, (s, e) in enumerate(segs):
        f = ref / "cuts" / f"cut_{i + 1:02d}.mp4"
        ok = _ff(["-ss", f"{s:.3f}", "-i", str(original), "-t", f"{max(0.2, e - s):.3f}", "-c:v", "libx264", "-preset", "veryfast",
                  "-crf", "26", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(f)])
        cut_files.append(f"{REF_DIR}/cuts/{f.name}" if ok and f.exists() else "")

    segments = (transcript or {}).get("segments") or []
    if segments:
        (ref / "subtitles_original.srt").write_text(
            srt_text([(float(x.get("start", 0)), float(x.get("end", 0)), str(x.get("text", ""))) for x in segments]), encoding="utf-8")
        files["subtitles_original"] = f"{REF_DIR}/subtitles_original.srt"

    # 유튜브에 따로 올라간 자막(CC)이 있으면 그대로 받아 둠 (없거나 실패해도 그냥 넘어감)
    if url and runner is not None:
        try:
            runner([binary or "yt-dlp", "--skip-download", "--write-subs", "--sub-langs", "all", "--sub-format", "srt/vtt/best",
                    "--no-playlist", "--no-warnings", "-o", str(ref / "cc"), url])
        except Exception:  # noqa: BLE001
            pass
        for f in list(ref.glob("cc*")):
            if f.suffix.lower() not in (".srt", ".vtt"):
                f.unlink(missing_ok=True)
        cc = sorted(f.name for f in ref.glob("cc*") if f.suffix.lower() in (".srt", ".vtt"))
        if cc:
            files["cc"] = [f"{REF_DIR}/{n}" for n in cc]  # type: ignore[assignment]
    return {"files": files, "cuts": cut_files}


def save_translations(path: Path, media: dict, cuts: list[dict], transcript: dict | None, segments_ko: list[str] | None,
                      language: str | None) -> dict:
    """번역 자막 · 화면 글자 json · reference.json 을 씀. 반환 = reference.json 내용."""
    ref = ref_dir(path)
    ref.mkdir(parents=True, exist_ok=True)
    files = dict(media.get("files") or {})
    korean = is_korean(language)
    segments = (transcript or {}).get("segments") or []
    if segments and segments_ko and not korean:
        items = [(float(x.get("start", 0)), float(x.get("end", 0)), segments_ko[i] if i < len(segments_ko) else "")
                 for i, x in enumerate(segments)]
        (ref / "subtitles_ko.srt").write_text(srt_text(items), encoding="utf-8")
        files["subtitles_ko"] = f"{REF_DIR}/subtitles_ko.srt"
    onscreen = [{"cut": i + 1, "t0": c.get("t0"), "t1": c.get("t1"), "original": c.get("onscreen_original", ""),
                 "ko": c.get("onscreen_ko", ""), "position": c.get("text_position", "")} for i, c in enumerate(cuts)]
    if any(o["original"] for o in onscreen):
        (ref / "onscreen_text.json").write_text(json.dumps(onscreen, ensure_ascii=False, indent=2), encoding="utf-8")
        files["onscreen_text"] = f"{REF_DIR}/onscreen_text.json"
    info = {"language": language or "", "korean": korean, "translated": bool(not korean and (segments_ko or any(o["ko"] for o in onscreen))),
            "files": files, "cuts": media.get("cuts") or [], "created_at": datetime.now().isoformat(timespec="seconds")}
    (ref / "reference.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


def read_reference(path: Path) -> dict | None:
    f = ref_dir(path) / "reference.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except Exception:  # noqa: BLE001
        return None


def delete_reference(path: Path) -> None:
    shutil.rmtree(ref_dir(path), ignore_errors=True)
