import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.production import merge_compose as mc

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="ffmpeg 필요")


def _scene(sid: int, title: str, narration: str) -> dict:
    return {"scene_id": sid, "title": title, "target_duration": 3.0, "start": 0, "end": 3, "duration_frames": 72,
            "narration": narration, "start_image_prompt": ""}


def _write_scenes(p: Path, scenes: list[dict]) -> None:
    (p / "video_scenes.json").write_text(json.dumps(scenes, ensure_ascii=False), encoding="utf-8")


def test_plan_keeps_choice_when_scenes_are_renumbered(tmp_path: Path):
    p = tmp_path / "p"
    p.mkdir()
    _write_scenes(p, [_scene(1, "A", "에이"), _scene(2, "B", "비"), _scene(3, "C", "씨")])
    keys = mc.scene_keys(json.loads((p / "video_scenes.json").read_text(encoding="utf-8")))
    mc.write_settings(p, {"order": [keys[2], keys[0], keys[1]], "excluded": [keys[1]]})
    assert mc.merge_plan_ids(p) == [3, 1]

    # 맨 앞에 새 씬이 끼어들어 번호가 하나씩 밀려도 고른 상태·순서 유지, 새 씬은 포함
    _write_scenes(p, [_scene(1, "NEW", "새"), _scene(2, "A", "에이"), _scene(3, "B", "비"), _scene(4, "C", "씨")])
    plan = mc.merge_plan(p)
    assert [x["title"] for x in plan] == ["NEW", "C", "A", "B"]
    assert [x["included"] for x in plan] == [True, True, True, False]
    assert mc.merge_plan_ids(p) == [1, 4, 2]


def test_settings_are_clamped(tmp_path: Path):
    s = mc.normalize_settings({"title": {"lines": [{"text": "x" * 100, "color": "red", "size": 999}], "mode": "first", "seconds": -3},
                               "top_band": {"opacity": 300}})
    assert len(s["title"]["lines"][0]["text"]) == 60
    assert s["title"]["lines"][0]["color"] == "#ffffff"
    assert s["title"]["lines"][0]["size"] == 200
    assert s["title"]["seconds"] == 0.5
    assert s["top_band"]["opacity"] == 100


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg 필요")
    p = tmp_path / "proj"
    sd = p / "scenes"
    sd.mkdir(parents=True)
    colors = {1: "red", 2: "green", 3: "blue"}
    for sid, dur in ((1, 2), (2, 3), (3, 4)):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={colors[sid]}:size=540x960:rate=24:duration={dur}",
                        "-pix_fmt", "yuv420p", str(sd / f"scene_{sid:02d}_video.mp4")], capture_output=True, check=True)
    _write_scenes(p, [_scene(1, "하나", "첫 번째 씬입니다."), _scene(2, "둘", "두 번째 씬입니다."), _scene(3, "셋", "세 번째 씬입니다.")])
    return p


def _dur(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def _pixel(path: Path, t: float, x: int, y: int) -> tuple[int, int, int]:
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                        "-vf", f"format=rgb24,crop=2:2:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return tuple(r.stdout[:3])


@needs_ffmpeg
def test_merge_only_selected_scenes_in_chosen_order_with_title(project: Path):
    from app.production.structured_scenes import merge_all_scenes, merged_path, merged_status

    keys = mc.scene_keys(json.loads((project / "video_scenes.json").read_text(encoding="utf-8")))
    mc.write_settings(project, {
        "order": [keys[2], keys[0], keys[1]],
        "excluded": [keys[1]],
        "title": {"enabled": True, "lines": [{"text": "한 발 없이 완주성공?", "color": "#ffffff", "size": 90},
                                             {"text": "아니면 한발로 완주 성공", "color": "#ff2d2d", "size": 90}],
                  "mode": "first", "seconds": 1.5},
        "top_band": {"enabled": True, "opacity": 100, "color": "#000000"},
    })
    info = merge_all_scenes(project)
    assert info["order"] == [3, 1]
    assert info["excluded"] == [2]
    assert info["has_title"] is True
    out = merged_path(project)
    # 씬 3(4초) + 씬 1(2초) — 씬 2(3초)는 빠짐 (성우가 없어 각 씬 길이 = 영상 길이)
    assert abs(_dur(out) - 6.0) < 0.3
    # 처음엔 파란 씬 3, 끝엔 빨간 씬 1
    r, g, b = _pixel(out, 2.0, 270, 700)
    assert b > 150 and r < 80
    r, g, b = _pixel(out, 5.5, 270, 700)
    assert r > 150 and b < 80
    # 위 띠: 제목이 떠 있는 동안(처음 1.5초) 맨 위 가장자리가 검정, 그 뒤에는 원래 색
    assert max(_pixel(out, 0.5, 5, 5)) < 40
    assert _pixel(out, 3.0, 5, 5)[2] > 150

    assert merged_status(project)["stale"] is False
    # 설정을 바꾸면 다시 합쳐야 함
    mc.write_settings(project, {**mc.read_settings(project), "excluded": []})
    assert merged_status(project)["stale"] is True


@needs_ffmpeg
def test_overlay_preview_image(project: Path):
    mc.write_settings(project, {
        "title": {"enabled": True, "lines": [{"text": "대제목 첫 줄", "color": "#ffffff", "size": 90},
                                             {"text": "둘째 줄", "color": "#ff2d2d", "size": 90}]},
        "bottom_band": {"enabled": True},
    })
    out = mc.render_overlay_preview(project)
    assert out.exists() and out.stat().st_size > 1000


@needs_ffmpeg
def test_bottom_band_only_in_full_merge_not_scene_preview(project: Path):
    from app.production.structured_scenes import (
        band_clip_path,
        build_scene_preview,
        merge_all_scenes,
        merged_path,
        merged_status,
        preview_path,
    )

    keys = mc.scene_keys(json.loads((project / "video_scenes.json").read_text(encoding="utf-8")))
    mc.write_settings(project, {
        "order": keys[:1], "excluded": keys[1:],
        "bottom_band": {"enabled": True, "auto": False, "from_bottom_pct": 0, "height_pct": 20, "color": "#000000", "opacity": 100},
    })
    # 씬 카드 미리보기: 아래 띠 없음 (맨 아래도 원래 빨간색)
    build_scene_preview(project, 1)
    assert _pixel(preview_path(project, 1), 1.0, 5, 1900)[0] > 150
    # 전체 합치기: 아래 띠가 자막 밑에 깔림 (맨 아래 검정)
    info = merge_all_scenes(project)
    assert info["band_sig"]
    assert band_clip_path(project, 1).exists()
    assert max(_pixel(merged_path(project), 1.0, 5, 1900)) < 40
    assert merged_status(project)["stale"] is False
    # 띠를 끄면 다시 합쳐야 함, 다시 합치면 띠 없음
    s = mc.read_settings(project)
    s["bottom_band"]["enabled"] = False
    mc.write_settings(project, s)
    assert merged_status(project)["stale"] is True
    merge_all_scenes(project)
    assert _pixel(merged_path(project), 1.0, 5, 1900)[0] > 150


@needs_ffmpeg
def test_old_preview_with_baked_band_becomes_stale(project: Path):
    from app.production.structured_scenes import build_scene_preview, preview_info_path, preview_status

    build_scene_preview(project, 1)
    assert preview_status(project, 1)["stale"] is False
    ip = preview_info_path(project, 1)
    info = json.loads(ip.read_text(encoding="utf-8"))
    info["band_sig"] = '{"enabled": true}'  # 예전 방식(띠가 구워진 미리보기)
    ip.write_text(json.dumps(info), encoding="utf-8")
    assert preview_status(project, 1)["stale"] is True
