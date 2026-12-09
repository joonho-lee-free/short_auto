import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.production.scene_clips import VARIANTS, build_scene_clip, clip_path, clips_status, normalize_variant

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="ffmpeg 필요")


def _probe(path: Path) -> dict:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(res.stdout)
    return {"duration": float(data["format"]["duration"]), "streams": [s["codec_type"] for s in data["streams"]]}


def _mean_volume(path: Path) -> float:
    res = subprocess.run(["ffmpeg", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    line = next(ln for ln in res.stderr.splitlines() if "mean_volume" in ln)
    return float(line.split("mean_volume:")[1].split("dB")[0])


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg 필요")
    p = tmp_path / "proj"
    scenes = p / "scenes"
    scenes.mkdir(parents=True)
    # 3초 무음 영상 + 2초 성우 음성
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=540x960:rate=24:duration=3", "-pix_fmt", "yuv420p", str(scenes / "scene_01_video.mp4")], capture_output=True, check=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=4", str(scenes / "scene_01_voice.wav")], capture_output=True, check=True)
    (p / "video_scenes.json").write_text(json.dumps([{
        "scene_id": 1, "target_duration": 4.35, "start": 0, "end": 4.35, "duration_frames": 104,
        "narration": "한 산골 마을, 두 등반가가 있었다.", "start_image_prompt": "",
    }], ensure_ascii=False), encoding="utf-8")
    return p


def test_variants_and_paths(tmp_path: Path):
    assert set(VARIANTS) == {"full", "voice", "subs", "clean"}
    assert clip_path(tmp_path, 3, "voice").name == "scene_03_voice.mp4"
    assert clip_path(tmp_path, 3).name == "scene_03_final.mp4"
    with pytest.raises(ValueError):
        normalize_variant("nope")


@needs_ffmpeg
def test_voice_and_silent_variants_have_same_length(project: Path):
    voice = build_scene_clip(project, 1, "voice")
    clean = build_scene_clip(project, 1, "clean")
    a, b = _probe(Path(voice["path"])), _probe(Path(clean["path"]))
    # 길이 = 음성 4초 + 여백 0.35초 (나레이션에 맞춤)
    assert abs(a["duration"] - 4.35) < 0.15 and abs(b["duration"] - 4.35) < 0.15
    assert "audio" in a["streams"] and "audio" in b["streams"]
    assert voice["has_voice"] is True and clean["has_voice"] is False
    # 영상만 버전은 무음, 나레이션 버전은 소리 있음
    assert _mean_volume(Path(clean["path"])) < -80
    assert _mean_volume(Path(voice["path"])) > -40

    status = clips_status(project, 1, "/x")
    assert status["voice"]["exists"] and status["clean"]["exists"]
    assert not status["subs"]["exists"]


@needs_ffmpeg
def test_subs_variant_is_silent(project: Path):
    res = build_scene_clip(project, 1, "subs")
    assert Path(res["path"]).name == "scene_01_subs.mp4"
    assert res["has_voice"] is False
    assert _mean_volume(Path(res["path"])) < -80


@needs_ffmpeg
def test_merge_checkboxes_control_scene_preview(project: Path):
    from app.production.structured_scenes import _read_video_scenes, _write_video_scenes, build_scene_preview, preview_status

    out = build_scene_preview(project, 1)
    assert _mean_volume(out) > -40
    info = preview_status(project, 1)
    assert info["has_voice"] is True and info["stale"] is False

    # 성우 체크 해제 → 바뀐 설정으로 다시 합쳐야 함 표시
    scenes = _read_video_scenes(project)
    scenes[0]["merge_voice"] = False
    scenes[0]["merge_subtitles"] = False
    _write_video_scenes(project, scenes)
    assert preview_status(project, 1)["stale"] is True

    out = build_scene_preview(project, 1)
    info = preview_status(project, 1)
    assert info["stale"] is False
    assert info["has_voice"] is False and info["has_subtitles"] is False
    assert _mean_volume(out) < -80
    # 길이는 성우 기준 그대로 (다른 씬과 싱크 유지)
    assert abs(_probe(out)["duration"] - 4.35) < 0.15

    # 체크박스와 상관없이 full 버전은 영상 + 나레이션 + 자막
    full = build_scene_clip(project, 1, "full")
    assert full["has_voice"] is True
    assert _mean_volume(Path(full["path"])) > -40


@needs_ffmpeg
def test_long_video_is_trimmed_to_narration_not_sped_up(project: Path):
    """🎙️ 나레이션 2초인데 영상 6초면 씬 길이 = 2.35초 (영상은 빨라지지 않고 뒤가 잘림)."""
    from app.production.structured_scenes import build_scene_preview, preview_status, rebuild_audio_timeline

    scenes = project / "scenes"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=540x960:rate=24:duration=6", "-pix_fmt", "yuv420p",
                    str(scenes / "scene_01_video.mp4")], capture_output=True, check=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(scenes / "scene_01_voice.wav")],
                   capture_output=True, check=True)
    data = json.loads((project / "video_scenes.json").read_text(encoding="utf-8"))
    data[0]["video_duration"] = 12
    (project / "video_scenes.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    out = rebuild_audio_timeline(project)
    assert abs(out[0]["target_duration"] - 2.35) < 0.05
    prev = build_scene_preview(project, 1)
    assert abs(_probe(prev)["duration"] - 2.35) < 0.15
    assert not preview_status(project, 1).get("stale")
    voice = build_scene_clip(project, 1, "voice")
    assert abs(_probe(Path(voice["path"]))["duration"] - 2.35) < 0.15
