"""📐 1:1 소재 배치 · 이미지 비율 선택."""

import json
import shutil
import subprocess

import pytest

from app.production import placement, service
from app.production.merge_compose import write_settings
from app.production.project_settings import get_image_aspect, read_production_settings, write_production_settings

W, H = 1080, 1920


@pytest.fixture
def project(tmp_path):
    path = tmp_path / "261122_1400"
    (path / "scenes").mkdir(parents=True)
    return path


def bands(project, top=True, top_pct=0, height_pct=24, title=True):
    write_settings(project, {
        "title": {"enabled": title, "lines": [{"text": "대제목"}, {"text": "둘째 줄"}], "y_pct": 10},
        "top_band": {"enabled": top, "auto_height": False, "top_pct": top_pct, "height_pct": height_pct},
        "bottom_band": {"enabled": True, "auto": False, "from_bottom_pct": 0, "height_pct": 23},
    })


@pytest.mark.parametrize("kw, expected", [
    ({}, 460),                                # 24% = 460.8 → 짝수 줄
    ({"height_pct": 23}, 440),                # 23% = 441.6
    ({"top_pct": 5, "height_pct": 20}, 480),  # 띠의 아랫선 = 시작 + 두께
    ({"top": False}, 0),                      # 위 띠 없음 → 맨 위
    ({"title": False}, 0),                    # 대제목이 없으면 위 띠도 안 그려짐
    ({"height_pct": 60}, H - W),              # 화면 밖으로 나가지 않게
])
def test_square_top(project, kw, expected):
    bands(project, **kw)
    assert placement.square_top(project, W, H) == expected


def test_square_top_is_only_for_portrait(project):
    bands(project)
    assert placement.square_top(project, H, W) is None


def test_square_top_follows_auto_band(project):
    from app.production.merge_compose import read_settings, top_band_box

    write_settings(project, {"title": {"enabled": True, "lines": [{"text": "대제목"}], "y_pct": 10}, "top_band": {"auto_height": True}})
    y, h = top_band_box(read_settings(project), project, W, H)
    assert 0 <= int(y) + int(h) - placement.square_top(project, W, H) <= 1


def test_square_prompt():
    assert placement.square_prompt("Anime, vertical 9:16 portrait, rain") == "Anime, square 1:1, rain"
    assert placement.square_prompt("9:16 vertical portrait composition") == "square 1:1 composition"
    assert placement.square_prompt("in the vertical 9:16 frame") == "in the square 1:1 frame"
    assert placement.square_prompt("세로 19:16, no change") == "세로 19:16, no change"


def test_scene_overrides_default_and_landscape_ignores(project):
    assert get_image_aspect(project) == "9:16"
    write_production_settings(project, image_aspect="1:1")
    assert get_image_aspect(project) == "1:1"
    assert get_image_aspect(project, {"image_aspect": "9:16"}) == "9:16"
    write_production_settings(project, aspect_ratio="16:9")
    assert get_image_aspect(project, {"image_aspect": "1:1"}) == "16:9"


def test_new_project_does_not_inherit_square(tmp_path):
    a, b = tmp_path / "261122_1400", tmp_path / "261122_1401"
    for p in (a, b):
        p.mkdir()
        (p / "project.json").write_text("{}", encoding="utf-8")
    write_production_settings(a, image_aspect="1:1", world_setting="현대 도시")
    inherited = read_production_settings(b)
    assert inherited["world_setting"] == "현대 도시"
    assert inherited["image_aspect"] == "9:16"


def test_api_saves_default_and_scene_aspect(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.projects.service import create_project

    client = TestClient(create_app(repo_root=tmp_path))
    p = create_project(tmp_path / "outputs", project_title="비율", now="261122_1400")
    (tmp_path / "outputs" / p.project_id / "video_scenes.json").write_text(json.dumps([{
        "scene_id": 1, "target_duration": 5.0, "start": 0.0, "end": 5.0, "duration_frames": 150,
        "narration": "", "start_image_prompt": "p", "video_model": "veo3_1",
    }]), encoding="utf-8")
    base = f"/api/projects/{p.project_id}/production"

    res = client.put(f"{base}/settings", json={"image_aspect": "1:1"})
    assert res.status_code == 200 and res.json()["image_aspect"] == "1:1"

    url = f"{base}/scenes/1/video-settings"
    scene = client.put(url, json={"image_aspect": "9:16"}).json()["video_scenes"][0]
    assert (scene["image_aspect"], scene["video_model"]) == ("9:16", "veo3_1")
    assert client.put(url, json={"image_aspect": ""}).json()["video_scenes"][0]["image_aspect"] is None
    assert client.put(url, json={"image_aspect": "4:3"}).status_code == 422


class _Stop(Exception):
    pass


def one_scene(project, **extra):
    (project / service.VIDEO_SCENES_FILENAME).write_text(json.dumps([{
        "scene_id": 1, "narration": "", "start_image_prompt": "Anime, vertical 9:16 portrait",
        "video_prompt": "Walk in the vertical 9:16 frame", **extra,
    }]), encoding="utf-8")


def test_image_request_gets_the_chosen_aspect(project, monkeypatch):
    sent = {}

    def fake(**kw):
        sent.update(kw)
        raise _Stop

    monkeypatch.setattr(service, "_run_higgsfield_generate", fake)
    one_scene(project, image_aspect="1:1")
    with pytest.raises(RuntimeError):
        service.generate_scene_image_for_project(project, 1, type("S", (), {"openai_api_key": ""})())
    assert sent["aspect_ratio"] == "1:1"
    assert "square 1:1" in sent["prompt"] and "9:16" not in sent["prompt"]


def test_video_follows_square_image_and_blocks_unsupported_models(project, monkeypatch):
    sent = []

    def fake(**kw):
        sent.append(kw)
        raise _Stop

    monkeypatch.setattr(service, "_run_higgsfield_generate", fake)
    monkeypatch.setattr(service, "is_square", lambda _: True)
    one_scene(project)
    (project / "scenes" / "scene_01_start.png").write_bytes(b"x")
    with pytest.raises(ValueError, match="1:1"):
        service.generate_scene_video_for_project(project, 1, None, model_name="veo3_1")
    assert sent == []  # 크레딧을 쓰기 전에 멈춤
    with pytest.raises(_Stop):
        service.generate_scene_video_for_project(project, 1, None, model_name="grok_video_v15_lite")
    assert sent[0]["aspect_ratio"] == "1:1"


# ---------- 실제 FFmpeg: 만든 화면에서 위치 재기 ----------

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")


def make_media(path, size):
    still = ["-frames:v", "1"] if path.suffix == ".png" else ["-t", "0.6", "-pix_fmt", "yuv420p"]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=red:s={size}:r=24", *still, str(path)], check=True)


def red_rows(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-vf", f"crop=2:{H}:540:0,format=rgb24", "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    ).stdout
    ys = [y for y in range(H) if raw[y * 6] > 100 and raw[y * 6 + 1] < 90]
    return ys[0], ys[-1] + 1


def assert_rows(actual, expected):
    assert all(abs(a - e) <= 3 for a, e in zip(actual, expected)), (actual, expected)


@needs_ffmpeg
def test_preview_clip_and_merge_place_square_the_same(project):
    from app.production.scene_clips import build_scene_clip
    from app.production.structured_scenes import build_scene_preview, merge_all_scenes, preview_status

    # 투명 띠로 겹친 부분까지 잰다
    write_settings(project, {
        "title": {"enabled": True, "lines": [{"text": "제목"}], "y_pct": 2},
        "top_band": {"enabled": True, "auto_height": False, "height_pct": 24, "opacity": 0},
        "bottom_band": {"enabled": True, "auto": False, "from_bottom_pct": 0, "height_pct": 23, "opacity": 0},
    })
    one_scene(project, target_duration=0.6)
    make_media(project / "scenes" / "scene_01_video.mp4", "640x640")
    expected = (460, 460 + W)

    assert_rows(red_rows(build_scene_preview(project, 1)), expected)
    assert_rows(red_rows(build_scene_clip(project, 1, "clean")["path"]), expected)
    merge_all_scenes(project)
    assert_rows(red_rows(project / "scenes" / "all_scenes_merged.mp4"), expected)

    assert not preview_status(project, 1).get("stale")
    bands(project, height_pct=30)  # 위 띠를 바꾸면 다시 합쳐야 함
    assert preview_status(project, 1)["stale"]


@needs_ffmpeg
def test_still_merge_places_square_image(project):
    from app.production.structured_scenes import merge_all_scenes

    bands(project, top=False)
    one_scene(project)
    make_media(project / "scenes" / "scene_01_start.png", "640x640")
    merge_all_scenes(project)
    start, _ = red_rows(project / "scenes" / "all_scenes_merged.mp4")
    assert start <= 3


@needs_ffmpeg
def test_other_ratios_stay_centered(project):
    bands(project)
    for size in ("360x640", "640x360"):
        media = project / f"m{size}.png"
        make_media(media, size)
        assert "(oh-ih)/2" in placement.fit_filter(project, media, W, H)
