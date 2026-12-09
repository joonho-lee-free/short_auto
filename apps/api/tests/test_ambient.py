import json
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 필요")


def _mean_volume(path: Path, start: float, dur: float) -> float:
    r = subprocess.run(["ffmpeg", "-ss", str(start), "-t", str(dur), "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    line = [l for l in r.stderr.splitlines() if "mean_volume" in l]
    return float(line[0].split(":")[1].strip().split()[0]) if line else -99.0


def _dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(p)],
                                capture_output=True, text=True).stdout)


@pytest.fixture()
def proj(tmp_path: Path) -> Path:
    p = tmp_path / "p"
    sd = p / "scenes"
    sd.mkdir(parents=True)
    # 원래 소리(파도 같은 잡음)가 있는 4초 영상 + 6초 나레이션(무음 구간 없음) → 씬 길이 6.35초로 늘어남
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=540x960:d=4", "-f", "lavfi", "-i", "anoisesrc=d=4:c=pink:a=0.5",
                    "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(sd / "scene_01_video.mp4")], capture_output=True, check=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=6", str(sd / "scene_01_voice.wav")], capture_output=True, check=True)
    (p / "video_scenes.json").write_text(json.dumps([{
        "scene_id": 1, "title": "바다", "target_duration": 4.0, "start": 0, "end": 4, "duration_frames": 96,
        "narration": "", "start_image_prompt": "", "merge_ambient": True, "ambient_choice": True}], ensure_ascii=False), encoding="utf-8")
    return p  # 🌊 원래 소리를 직접 켠 씬 (기본은 꺼짐)


def test_ambient_off_by_default_on_when_chosen(proj: Path):
    from app.production.structured_scenes import build_scene_preview, preview_path, preview_status

    # 기본(직접 고르지 않음) = 원래 소리 뺌 — 예전에 기본값으로 저장된 merge_ambient=True 도 꺼진 것으로 봄
    scenes = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))
    scenes[0].pop("ambient_choice")
    (proj / "video_scenes.json").write_text(json.dumps(scenes), encoding="utf-8")
    build_scene_preview(proj, 1)
    assert preview_status(proj, 1)["has_ambient"] is False
    assert _mean_volume(preview_path(proj, 1), 1.0, 2.0) < -80
    # 씬 카드에서 켜면 '다시 합치기 필요' → 원래 소리 섞임
    scenes[0]["ambient_choice"] = True
    (proj / "video_scenes.json").write_text(json.dumps(scenes), encoding="utf-8")
    assert preview_status(proj, 1)["stale"] is True
    build_scene_preview(proj, 1)
    prev = preview_path(proj, 1)
    assert abs(_dur(prev) - 6.35) < 0.15
    st = preview_status(proj, 1)
    assert st["has_ambient"] is True and st["stale"] is False
    # 영상이 늘어난 뒤(4초 이후)에도 원래 소리가 반복돼서 들림
    assert _mean_volume(prev, 4.5, 1.0) > -60

    # 끄면 '다시 합치기 필요' → 다시 합치면 원래 소리 없음 (나레이션이 무음이라 거의 무음)
    scenes = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))
    scenes[0]["merge_ambient"] = False
    (proj / "video_scenes.json").write_text(json.dumps(scenes), encoding="utf-8")
    assert preview_status(proj, 1)["stale"] is True
    build_scene_preview(proj, 1)
    assert preview_status(proj, 1)["has_ambient"] is False
    assert _mean_volume(prev, 1.0, 2.0) < -80


def test_volume_change_marks_stale(proj: Path):
    from app.production.project_settings import write_production_settings
    from app.production.structured_scenes import build_scene_preview, preview_path, preview_status

    build_scene_preview(proj, 1)
    loud = _mean_volume(preview_path(proj, 1), 1.0, 2.0)
    write_production_settings(proj, ambient_volume=10)
    assert preview_status(proj, 1)["stale"] is True
    build_scene_preview(proj, 1)
    assert _mean_volume(preview_path(proj, 1), 1.0, 2.0) < loud - 5


def test_scene_clip_variants_carry_ambient(proj: Path):
    from app.production.scene_clips import build_scene_clip

    info = build_scene_clip(proj, 1, "clean")
    assert info["has_ambient"] is True
    assert _mean_volume(Path(info["path"]), 1.0, 2.0) > -60


def test_video_without_sound_is_skipped(proj: Path):
    from app.production.structured_scenes import build_scene_preview, preview_status

    v = proj / "scenes" / "scene_01_video.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=red:s=540x960:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v)],
                   capture_output=True, check=True)
    build_scene_preview(proj, 1)
    st = preview_status(proj, 1)
    assert st["has_ambient"] is False and st["stale"] is False
