"""✂️ 컷 작업실 — 원본 영상에서 원하는 구간만 잘라 컷으로 저장 → 🤖 글자 지우기 → 📁 폴더 / ➡️ 씬 영상으로.

폴더: outputs/<프로젝트>/clips/  (컷01.mp4, 컷02.mp4 … · 올린 원본은 clips/_src/)
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path


def cdir(project_dir: Path) -> Path:
    d = project_dir / "clips"
    d.mkdir(parents=True, exist_ok=True)
    return d


def sources(project_dir: Path) -> list[Path]:
    """고를 수 있는 원본: ② 가이드 원본 + 직접 올린 영상."""
    from app.production.template_video import reference_source

    out = sorted((cdir(project_dir) / "_src").glob("*.mp4")) if (cdir(project_dir) / "_src").exists() else []
    g = reference_source(project_dir)
    return ([g] if g else []) + out


def source(project_dir: Path, name: str) -> Path:
    f = next((s for s in sources(project_dir) if s.name == name), None)
    if f is None:
        raise ValueError("원본 영상을 찾지 못했어요")
    return f


def add_source(project_dir: Path, data: bytes) -> str:
    d = cdir(project_dir) / "_src"
    d.mkdir(exist_ok=True)
    name = f"원본{len(list(d.glob('*.mp4'))) + 1:02d}.mp4"
    (d / name).write_bytes(data)
    return name


def clips(project_dir: Path) -> list[Path]:
    return sorted(f for f in cdir(project_dir).glob("컷*.mp4") if not f.stem.endswith("_orig"))


def save_cut(project_dir: Path, src_name: str, t0: float, t1: float) -> Path:
    src = source(project_dir, src_name)
    n = 1 + max([int(m.group(1)) for f in clips(project_dir) if (m := re.match(r"컷(\d+)", f.stem))] or [0])
    return _trim(src, t0, t1, cdir(project_dir) / f"컷{n:02d}.mp4")


def _trim(src: Path, t0: float, t1: float, out: Path) -> Path:
    if t1 - t0 < 0.3:
        raise ValueError("구간이 너무 짧아요 (0.3초 이상)")
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-i", str(src), "-t", f"{t1 - t0:.3f}", "-c:v", "libx264",
                          "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(out)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"자르기 실패: {res.stderr[-300:]}")
    return out


def clip(project_dir: Path, name: str) -> Path:
    f = cdir(project_dir) / Path(name).name
    if not f.is_file():
        raise ValueError("컷을 찾지 못했어요")
    return f


def delete(project_dir: Path, name: str) -> None:
    f = clip(project_dir, name)
    f.unlink()
    f.with_name(f"{f.stem}_orig.mp4").unlink(missing_ok=True)


def to_scene(project_dir: Path, name: str, scene_id: int | None) -> int:
    """컷 → 씬 영상. scene_id 없으면 맨 뒤에 새 씬(말 없는 컷)으로."""
    from app.production import service as svc
    from app.production.structured_scenes import _read_video_scenes, _retime, _write_video_scenes, rebuild_audio_timeline

    f = clip(project_dir, name)
    scenes = sorted(_read_video_scenes(project_dir), key=lambda x: int(x.get("scene_id", 0)))
    secs = round(svc._get_audio_duration(f), 3)
    if scene_id is None:
        scene_id = max((int(s.get("scene_id") or 0) for s in scenes), default=0) + 1
        scenes.append({"scene_id": scene_id, "title": f.stem, "narration": "", "voice_text": "", "video_duration": secs, "target_duration": secs,
                       "duration_frames": int(round(secs * svc.FPS)), "start_image_prompt": "", "character_action": "", "camera_action": "",
                       "video_source": "template", "merge_ambient": False})
    sc = next((s for s in scenes if int(s.get("scene_id") or 0) == scene_id), None)
    if sc is None:
        raise ValueError(f"씬 {scene_id}이 없어요")
    sc.pop("video_choice", None)
    d = project_dir / svc.SCENES_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(f, d / f"scene_{scene_id:02d}_video.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(f), "-frames:v", "1", str(d / f"scene_{scene_id:02d}_final.png")], capture_output=True)
    for suffix in ("preview.mp4", "preview.json"):
        (d / f"scene_{scene_id:02d}_{suffix}").unlink(missing_ok=True)
    _retime(scenes)
    _write_video_scenes(project_dir, scenes)
    try:
        rebuild_audio_timeline(project_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"[Clip room] 나레이션 타임라인 생략: {exc}")
    return scene_id


def state(project_dir: Path, project_id: str) -> dict:
    from app.production.service import _get_audio_duration

    base = f"/api/projects/{project_id}/clip-room/file"
    srcs = sources(project_dir)
    return {
        "folder": str(cdir(project_dir).resolve()),
        "sources": [{"name": s.name, "url": f"{base}/src/{s.name}"} for s in srcs],
        "clips": [{"name": f.name, "url": f"{base}/clip/{f.name}?v={int(f.stat().st_mtime)}", "secs": round(_get_audio_duration(f), 2),
                   "erased": f.with_name(f"{f.stem}_orig.mp4").exists()} for f in clips(project_dir)],
    }


def cuts_of(project_dir: Path, src_name: str) -> list[float]:
    """화면이 바뀌는 곳 (시작·끝 잡기 도우미)."""
    from app.production.template_video import cut_points

    return cut_points(source(project_dir, src_name))


def pieces(project_dir: Path, scene_id: int) -> list[Path]:
    """📼 씬 N의 원본 조각들 (씬01-1.mp4, 씬01-2.mp4 …) — 번호 순."""
    fs = [f for f in cdir(project_dir).glob(f"씬{scene_id:02d}-*.mp4") if re.fullmatch(rf"씬{scene_id:02d}-\d+", f.stem)]
    return sorted(fs, key=lambda f: int(f.stem.split("-")[1]))


def add_piece(project_dir: Path, scene_id: int, t0: float, t1: float, erase: bool) -> str:
    """원본 컷(scene_XX_guide.mp4) 구간 → (🤖 글자 지우기) → 다음 번호 조각."""
    from app.production.text_erase import erase_text_video

    src = project_dir / "scenes" / f"scene_{scene_id:02d}_guide.mp4"
    if not src.exists():
        raise ValueError("이 씬에는 원본 컷이 없어요")
    k = 1 + max([int(f.stem.split("-")[1]) for f in pieces(project_dir, scene_id)] or [0])
    out = _trim(src, t0, t1, cdir(project_dir) / f"씬{scene_id:02d}-{k}.mp4")
    if erase:
        erase_text_video(project_dir, out)
    return out.name


def merge_pieces(project_dir: Path, scene_id: int, names: list[str]) -> str:
    """고른 조각을 번호 순으로 이어 붙임 → 씬XX_합본.mp4 (미리보기용, 씬에 넣기는 to_scene)."""
    from app.production.guide_video import _probe

    fs = [f for f in pieces(project_dir, scene_id) if f.name in names]
    if not fs:
        raise ValueError("합칠 조각을 골라 주세요")
    out = cdir(project_dir) / f"씬{scene_id:02d}_합본.mp4"
    w, h, _ = _probe(fs[0])
    audio = all(_has_audio(f) for f in fs)
    chains = "".join(f"[{i}:v]scale={w}:{h},setsar=1,fps=30[v{i}];" for i in range(len(fs)))
    ins = "".join(f"[v{i}]" + (f"[{i}:a]" if audio else "") for i in range(len(fs)))
    fc = f"{chains}{ins}concat=n={len(fs)}:v=1:a={1 if audio else 0}[v]" + ("[a]" if audio else "")
    cmd = ["ffmpeg", "-y", "-v", "error"] + sum((["-i", str(f)] for f in fs), []) + ["-filter_complex", fc, "-map", "[v]"]
    cmd += (["-map", "[a]", "-c:a", "aac"] if audio else []) + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                                                                "-movflags", "+faststart", str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"합치기 실패: {res.stderr[-300:]}")
    return out.name


def _has_audio(f: Path) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    return bool(r.stdout.strip())


def scene_state(project_dir: Path, project_id: str, scene_id: int) -> dict:
    from app.production.service import _get_audio_duration
    from app.production.template_video import cut_points

    base = f"/api/projects/{project_id}/clip-room/file/clip"
    item = lambda f: {"name": f.name, "url": f"{base}/{f.name}?v={int(f.stat().st_mtime)}", "secs": round(_get_audio_duration(f), 2),  # noqa: E731
                      "erased": f.with_name(f"{f.stem}_orig.mp4").exists()}
    guide = project_dir / "scenes" / f"scene_{scene_id:02d}_guide.mp4"
    merged = cdir(project_dir) / f"씬{scene_id:02d}_합본.mp4"
    return {"pieces": [item(f) for f in pieces(project_dir, scene_id)], "merged": item(merged) if merged.exists() else None,
            "cuts": cut_points(guide) if guide.exists() else []}


def import_reference(project_dir: Path, url: str, settings, append: bool = False, downloader=None) -> int:
    """🛍️ 쇼츠: 레퍼런스 영상 URL → 받기 → 화면 바뀌는 곳마다 씬 카드 (각 씬에 원본 컷 = 📼 원본 → 씬 영상). 반환 = 만든 씬 수."""
    from app.production import service as svc
    from app.production.structured_scenes import _read_video_scenes, _write_video_scenes, rebuild_audio_timeline
    from app.production.template_video import cut_points
    from app.shopping.cuts import download_video

    if not url.strip().startswith(("http://", "https://")):
        raise ValueError("영상 주소(https://…)를 넣어 주세요")
    tmp = cdir(project_dir) / "_dl"
    shutil.rmtree(tmp, ignore_errors=True)
    got = (downloader or download_video)(tmp, url.strip(), getattr(settings, "yt_dlp_binary", "yt-dlp"))
    src_dir = cdir(project_dir) / "_src"
    src_dir.mkdir(exist_ok=True)
    video = src_dir / f"레퍼런스{len(list(src_dir.glob('레퍼런스*.mp4'))) + 1:02d}.mp4"  # ✂️ 컷 작업실 원본으로도 씀
    _trim(got, 0, svc._get_audio_duration(got), video)
    shutil.rmtree(tmp, ignore_errors=True)

    d = project_dir / svc.SCENES_DIR_NAME
    existing = _read_video_scenes(project_dir) if append else []
    if not append and d.exists():
        for f in d.glob("scene_*"):
            f.unlink(missing_ok=True)
    d.mkdir(parents=True, exist_ok=True)
    first = max((int(s.get("scene_id") or 0) for s in existing), default=0) + 1
    bounds = [0.0, *cut_points(video), round(svc._get_audio_duration(video), 3)]
    scenes = []
    for i, (a, b) in enumerate(zip(bounds, bounds[1:])):
        sid, seg = first + i, round(b - a, 3)
        _trim(video, a, b, d / f"scene_{sid:02d}_guide.mp4")
        shutil.copy2(d / f"scene_{sid:02d}_guide.mp4", d / f"scene_{sid:02d}_video.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(d / f"scene_{sid:02d}_video.mp4"), "-frames:v", "1",
                        str(d / f"scene_{sid:02d}_final.png")], capture_output=True)
        scenes.append({"scene_id": sid, "title": f"{video.stem} · 컷 {i + 1}", "narration": "", "voice_text": "", "start": round(a, 3), "end": round(b, 3),
                       "video_duration": seg, "target_duration": seg, "duration_frames": int(round(seg * svc.FPS)), "start_image_prompt": "",
                       "character_action": "", "camera_action": "", "video_source": "template", "merge_ambient": False})
    _write_video_scenes(project_dir, existing + scenes)
    try:
        rebuild_audio_timeline(project_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"[Reference] 나레이션 타임라인 생략: {exc}")
    return len(scenes)
