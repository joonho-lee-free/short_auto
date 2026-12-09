import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.production.subtitle_export import SRT_FILENAME, TXT_FILENAME, build_cues, export_subtitles

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="ffmpeg 필요")


def _scene(sid: int, narration: str, **extra) -> dict:
    return {
        "scene_id": sid,
        "target_duration": 5.0,
        "start": 0.0,
        "end": 5.0,
        "duration_frames": 120,
        "narration": narration,
        "start_image_prompt": "",
        **extra,
    }


def _tone(path: Path, seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", str(path)],
        capture_output=True,
        check=True,
    )


@needs_ffmpeg
def test_merged_timeline_follows_scene_clip_lengths(tmp_path: Path):
    project = tmp_path / "p1"
    scenes_dir = project / "scenes"
    (project).mkdir(parents=True)
    (project / "video_scenes.json").write_text(
        json.dumps([_scene(1, "한 산골 마을"), _scene(2, "두 등반가가 있었다"), _scene(3, "업로드 영상", clip_mode="finished")], ensure_ascii=False),
        encoding="utf-8",
    )
    _tone(scenes_dir / "scene_01_voice.wav", 2.0)
    _tone(scenes_dir / "scene_02_voice.wav", 1.5)
    # 씬 1 합친 클립 길이 5초 (영상이 성우보다 김)
    (scenes_dir / "scene_01_preview.json").write_text(json.dumps({"duration": 5.0}), encoding="utf-8")

    cues, used = build_cues(project, timeline="merged")
    assert used == "merged"
    assert [c["text"] for c in cues] == ["한 산골 마을", "두 등반가가 있었다"]
    assert cues[0]["start"] == 0.0 and abs(cues[0]["end"] - 2.0) < 0.1
    # 씬 2는 씬 1 클립(5초) 뒤에 시작
    assert abs(cues[1]["start"] - 5.0) < 0.01 and abs(cues[1]["end"] - 6.5) < 0.1

    info = export_subtitles(project, timeline="merged")
    assert info["cue_count"] == 2
    raw = (project / SRT_FILENAME).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM (윈도우 편집기 한글 깨짐 방지)
    srt = raw.decode("utf-8-sig")
    assert "1\r\n00:00:00,000 --> 00:00:02," in srt
    assert "00:00:05,000 --> 00:00:06," in srt
    txt = (project / TXT_FILENAME).read_text(encoding="utf-8-sig")
    assert txt.splitlines() == ["한 산골 마을", "두 등반가가 있었다"]


def test_final_timeline_uses_scene_data_blocks(tmp_path: Path):
    project = tmp_path / "p2"
    project.mkdir()
    (project / "video_scenes.json").write_text(json.dumps([_scene(1, "무시됨")], ensure_ascii=False), encoding="utf-8")
    (project / "scene_data.json").write_text(
        json.dumps(
            [{"scene_id": 1, "start": 0, "end": 4, "duration_frames": 96, "text_blocks": [
                {"text": "첫 문장", "start": 0.2, "end": 1.8},
                {"text": "둘째 문장", "start": 1.6, "end": 3.9},
            ]}],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    cues, used = build_cues(project, timeline="final")
    assert used == "final"
    assert [c["text"] for c in cues] == ["첫 문장", "둘째 문장"]
    # 겹침 제거: 앞 자막은 다음 자막 시작에서 끝남
    assert cues[0]["end"] <= cues[1]["start"]


def test_no_narration_raises(tmp_path: Path):
    project = tmp_path / "p3"
    project.mkdir()
    (project / "video_scenes.json").write_text(json.dumps([_scene(1, "")]), encoding="utf-8")
    with pytest.raises(ValueError):
        build_cues(project)
