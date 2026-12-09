"""📼 원본 컷 → 글자 처리(가리기·흐리게·지우기) → 씬 영상."""

import json
import subprocess
from pathlib import Path

import pytest

from app.production import guide_video as gv


def _clip(p: Path, secs: float = 2.0) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=360x640:d={secs}:r=24", "-f", "lavfi", "-i",
                    f"sine=frequency=500:duration={secs}", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True)
    return p


def _pixel(video: Path, x: int, y: int) -> tuple[int, int, int]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.5", "-i", str(video), "-frames:v", "1", "-vf", f"crop=2:2:{x}:{y},format=rgb24", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return raw[0], raw[1], raw[2]


def _proj(tmp_path: Path) -> Path:
    proj = tmp_path / "p"
    (proj / "scenes").mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "title": "a", "narration": "x", "target_duration": 3.0,
                                                         "guide_text": {"onscreen": "この3つは", "position": "가운데"}}], ensure_ascii=False), encoding="utf-8")
    _clip(proj / "scenes" / "scene_01_guide.mp4")
    return proj


def test_default_fix_follows_original_text_position(tmp_path: Path):
    proj = _proj(tmp_path)
    sc = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]
    f = gv.default_fix(sc)
    assert f["mode"] == "cover" and f["boxes"] == [gv.DEFAULT_BOX["middle"]]
    assert gv.default_fix({"guide_text": {}})["mode"] == "none"
    n = gv.normalize_fix({"mode": "blur", "boxes": [[0.9, 0.9, 0.5, 0.5], ["x"], [0, 0, 0.001, 0.5]], "color": "red"})
    assert n["boxes"] == [[0.9, 0.9, 0.1, 0.1]] and n["color"] == "#000000"


@pytest.mark.parametrize("mode", ["cover", "blur", "erase", "none"])
def test_apply_modes_make_scene_video(tmp_path: Path, mode: str):
    proj = _proj(tmp_path)
    out = gv.apply(proj, 1, {"mode": mode, "boxes": [[0.1, 0.4, 0.8, 0.2]], "color": "#ff0000", "opacity": 1.0})
    assert out.exists() and (proj / "scenes" / "scene_01_final.png").exists()
    sc = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]
    assert sc["video_source"] == "guide" and sc["text_fix"]["mode"] == mode
    r, g, b = _pixel(out, 180, 320)
    if mode == "cover":
        assert r > 200 and g < 60 and b < 60  # 빨간 박스로 가림
    # 소리 트랙 유지 (합칠 때 '원래 소리'를 켜면 쓸 수 있게)
    a = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],
                       capture_output=True, text=True).stdout
    assert "audio" in a


def test_clear_only_guide_video(tmp_path: Path):
    proj = _proj(tmp_path)
    gv.apply(proj, 1, {"mode": "cover", "boxes": [[0.1, 0.4, 0.8, 0.2]]})
    gv.clear(proj, 1)
    assert not (proj / "scenes" / "scene_01_video.mp4").exists()
    assert "video_source" not in json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]
