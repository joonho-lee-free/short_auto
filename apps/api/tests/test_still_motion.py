import json
import subprocess
from pathlib import Path

import pytest

from app.production import still_motion as sm


def _probe(p: Path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", str(p)],
                       capture_output=True, text=True)
    d = json.loads(r.stdout)
    v = [s for s in d["streams"] if s["codec_type"] == "video"][0]
    return v["width"], v["height"], float(d["format"]["duration"]), any(s["codec_type"] == "audio" for s in d["streams"])


def _project(tmp_path: Path) -> Path:
    p = tmp_path / "p"
    d = p / "scenes"
    d.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=384x688:d=0.1", "-frames:v", "1", str(d / "scene_01_start.png")], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=384x688:d=0.1", "-frames:v", "1", str(d / "scene_02_start.png")], check=True)
    (p / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "narration": "a", "target_duration": 2.0},
                                                      {"scene_id": 2, "narration": "b", "target_duration": 1.5}]), encoding="utf-8")
    return p


@pytest.mark.parametrize("motion", list(sm.MOTIONS))
def test_every_motion_renders(tmp_path: Path, motion: str):
    p = _project(tmp_path)
    out = tmp_path / f"{motion}.mp4"
    sm.render(p / "scenes" / "scene_01_start.png", out, motion, "normal", 1.0, "9:16")
    w, h, dur, has_audio = _probe(out)
    assert (w, h) == (1080, 1920) and abs(dur - 1.0) < 0.15 and has_audio


def test_make_choose_and_keep_both(tmp_path: Path):
    p = _project(tmp_path)
    d = p / "scenes"
    (d / "scene_01_video.mp4").write_bytes((d / "scene_01_start.png").read_bytes())  # 가짜 'AI 영상'
    ai_bytes = (d / "scene_01_video.mp4").read_bytes()
    sm.make(p, 1, "zoom_in", "weak")
    sc = json.loads((p / "video_scenes.json").read_text())[0]
    assert sc["video_choice"] == "motion" and sc["motion"]["motion"] == "zoom_in"
    assert (d / "scene_01_video_ai.mp4").read_bytes() == ai_bytes  # 영상은 비켜 둠
    assert (d / "scene_01_video.mp4").read_bytes() == (d / "scene_01_motion.mp4").read_bytes()
    assert abs(_probe(d / "scene_01_video.mp4")[2] - 2.2) < 0.15  # 씬 길이 + 0.2
    info = sm.ui_info(p, sc)
    assert info == {"choice": "motion", "has_motion": True, "has_video": True, "motion": "zoom_in", "strength": "weak", "focus": "center", "stale": False}

    sm.choose(p, 1, "video")
    assert (d / "scene_01_video.mp4").read_bytes() == ai_bytes and not (d / "scene_01_video_ai.mp4").exists()
    assert (d / "scene_01_motion.mp4").exists()
    sm.choose(p, 1, "motion")
    assert (d / "scene_01_video_ai.mp4").read_bytes() == ai_bytes

    # 새 AI 영상이 생기면 화면 = 영상, 비켜 둔 예전 영상은 버림
    (d / "scene_01_video.mp4").write_bytes(b"new ai video")
    sm.after_ai_video(p, 1)
    sc = json.loads((p / "video_scenes.json").read_text())[0]
    assert sc["video_choice"] == "video" and not (d / "scene_01_video_ai.mp4").exists()


def test_make_missing_cycles_and_skips_scenes_with_video(tmp_path: Path):
    p = _project(tmp_path)
    assert sm.make_missing(p) == [1, 2]
    scs = json.loads((p / "video_scenes.json").read_text())
    assert [s["motion"]["motion"] for s in scs] == ["zoom_in", "pan_lr"]
    assert sm.make_missing(p) == []


@pytest.mark.parametrize("focus", list(sm.FOCUS))
def test_zoom_focus_renders(tmp_path: Path, focus: str):
    p = _project(tmp_path)
    out = tmp_path / f"{focus}.mp4"
    sm.render(p / "scenes" / "scene_01_start.png", out, "crash_zoom", "strong", 1.0, "9:16", focus)
    assert _probe(out)[:2] == (1080, 1920)


def test_no_start_image(tmp_path: Path):
    p = _project(tmp_path)
    (p / "scenes" / "scene_02_start.png").unlink()
    with pytest.raises(ValueError, match="시작 이미지"):
        sm.make(p, 2, "zoom_in")
    with pytest.raises(ValueError, match="영상이 아직 없어요"):
        sm.choose(p, 2, "video")


def test_pick_motion():
    assert sm.pick_motion({"camera_action": "얼굴 클로즈업"}) == ("push", "top")
    assert sm.pick_motion({"camera_action": "wide establishing shot"})[0] == "zoom_out"
    assert sm.pick_motion({"title": "반전!"})[0] != "crash_zoom"  # 빠른 줌은 자동에서 뺌
    assert sm.pick_motion({}, prev="zoom_in", i=0)[0] != "zoom_in"  # 말이 없으면 앞 씬과 다르게
    assert sm.pick_motion({"camera_action": "close-up"}, prev="push")[0] != "push"


def test_auto_scene_voice_motion_preview(tmp_path: Path, monkeypatch):
    from app.production import structured_scenes as ss

    p = _project(tmp_path)
    d = p / "scenes"
    (d / "scene_02_video.mp4").write_bytes(b"x")  # 2번은 AI 영상 있음 → 건너뜀
    made: list = []

    def fake_voice(pd, sid, settings):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=d=1.2", str(ss.voice_path(pd, sid))], check=True)
        made.append(sid)
        sc = json.loads((p / "video_scenes.json").read_text())
        sc[0]["voice_text"] = "a"
        (p / "video_scenes.json").write_text(json.dumps(sc), encoding="utf-8")

    monkeypatch.setattr(ss, "generate_scene_voice", fake_voice)
    monkeypatch.setattr(ss, "build_scene_preview", lambda pd, sid: made.append(("preview", sid)))
    r = sm.auto_scene(p, 1, None)
    assert r["motion"] in sm.MOTIONS and made == [1, ("preview", 1)]
    assert json.loads((p / "video_scenes.json").read_text())[0]["video_choice"] == "motion"
    assert sm.auto_scene(p, 2, None) == {"scene_id": 2, "skipped": "AI 영상 있음"}


def test_auto_scene_speed(tmp_path: Path, monkeypatch):
    from app.production import structured_scenes as ss

    p = _project(tmp_path)
    monkeypatch.setattr(ss, "generate_scene_voice", lambda *a: None)
    monkeypatch.setattr(ss, "build_scene_preview", lambda *a: None)
    sc = json.loads((p / "video_scenes.json").read_text())
    sc[0]["narration"] = ""
    (p / "video_scenes.json").write_text(json.dumps(sc), encoding="utf-8")
    sm.auto_scene(p, 1, None, strength="weak")
    assert json.loads((p / "video_scenes.json").read_text())[0]["motion"]["strength"] == "weak"
