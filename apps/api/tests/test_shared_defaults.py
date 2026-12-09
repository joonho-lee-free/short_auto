import json
from pathlib import Path

from app.production.merge_compose import read_settings, write_settings
from app.production.project_settings import read_production_settings, write_production_settings
from app.production.shared_defaults import SHARED_DEFAULTS_FILENAME


def _project(outputs: Path, name: str) -> Path:
    d = outputs / name
    d.mkdir(parents=True)
    (d / "project.json").write_text("{}", encoding="utf-8")
    return d


def test_new_project_inherits_last_saved_subtitle_style(tmp_path: Path):
    a = _project(tmp_path, "261112_0835_니체")
    default = read_production_settings(a)["subtitle_style"]
    saved = write_production_settings(a, subtitle_style={"size": default["size"] + 10, "offset_pct": 22})["subtitle_style"]
    assert (tmp_path / SHARED_DEFAULTS_FILENAME).exists()

    b = _project(tmp_path, "261112_1403_심리")
    assert read_production_settings(b)["subtitle_style"] == saved
    # 다른 설정을 저장해도 이어받은 자막 스타일이 유지됨
    write_production_settings(b, world_setting="현대 서울")
    assert read_production_settings(b)["subtitle_style"] == saved
    # b에서 바꾸면 a는 그대로, 다음 새 프로젝트는 b 설정
    saved_b = write_production_settings(b, subtitle_style={"offset_pct": 30})["subtitle_style"]
    assert read_production_settings(a)["subtitle_style"] == saved
    c = _project(tmp_path, "261112_1600_새")
    assert read_production_settings(c)["subtitle_style"] == saved_b


def test_shared_file_missing_uses_latest_project(tmp_path: Path):
    a = _project(tmp_path, "261112_0835")
    write_production_settings(a, subtitle_style={"offset_pct": 25})
    (tmp_path / SHARED_DEFAULTS_FILENAME).unlink()
    b = _project(tmp_path, "261112_1403")
    assert read_production_settings(b)["subtitle_style"]["offset_pct"] == read_production_settings(a)["subtitle_style"]["offset_pct"]


def test_new_project_inherits_title_and_bands_not_order(tmp_path: Path):
    a = _project(tmp_path, "261112_0835")
    s = read_settings(a)
    s["title"]["enabled"] = True
    s["title"]["lines"][0]["text"] = "니체의 말"
    s["title"]["y_pct"] = 9
    s["top_band"]["color"] = "#112233"
    s["bottom_band"]["enabled"] = True
    s["order"] = ["a|b"]
    s["excluded"] = ["x|y"]
    write_settings(a, s)

    b = _project(tmp_path, "261112_1403")
    sb = read_settings(b)
    assert sb["title"]["enabled"] and sb["title"]["y_pct"] == 9 and sb["title"]["lines"][0]["text"] == "니체의 말"
    assert sb["top_band"]["color"] == "#112233" and sb["bottom_band"]["enabled"]
    assert sb["order"] == [] and sb["excluded"] == []
    # 순서만 바꿔 저장해도 이어받은 대제목·띠 유지
    sb["order"] = ["k|1"]
    write_settings(b, sb)
    assert read_settings(b)["top_band"]["color"] == "#112233"


def test_non_project_dir_never_touches_parent(tmp_path: Path):
    d = tmp_path / "loose"
    d.mkdir()
    write_production_settings(d, subtitle_style={"offset_pct": 25})
    assert not (tmp_path / SHARED_DEFAULTS_FILENAME).exists()


def test_new_project_inherits_whole_production_settings(tmp_path: Path):
    a = _project(tmp_path, "261112_1645_뇌의_심리학")
    write_production_settings(
        a,
        default_style_id="custom",
        default_style_hint="warm hand-drawn 1990s anime look",
        video_model="veo3_1_lite",
        world_setting="생활감 있는 따뜻한 실내",
        image_style_directive="IMG DIRECTIVE",
        video_style_directive="VID DIRECTIVE",
        tts_voice="onyx",
        mark_applied=True,
    )
    b = _project(tmp_path, "261113_0922_무너진벽돌")
    sb = read_production_settings(b)
    assert sb["default_style_id"] == "custom" and sb["default_style_hint"].startswith("warm hand-drawn")
    assert sb["video_model"] == "veo3_1_lite" and sb["world_setting"] == "생활감 있는 따뜻한 실내"
    assert sb["image_style_directive"] == "IMG DIRECTIVE" and sb["video_style_directive"] == "VID DIRECTIVE"
    assert sb["tts_voice"] == read_production_settings(a)["tts_voice"]
    assert sb["applied"] is None  # 씬 적용 기록은 이어받지 않음
    # 하나만 바꿔 저장해도 나머지는 이어받은 값 유지
    write_production_settings(b, image_model="nano_banana_pro")
    assert read_production_settings(b)["video_model"] == "veo3_1_lite"


def test_load_last_overwrites_existing_project(tmp_path: Path):
    from app.production.project_settings import load_last_production_settings

    old = _project(tmp_path, "261113_0922_무너진벽돌")
    write_production_settings(old, default_style_id="anime_vintage")  # 기본값으로 이미 만들어진 프로젝트
    a = _project(tmp_path, "261112_1645_뇌의_심리학")
    write_production_settings(a, default_style_id="custom", default_style_hint="warm look", video_model="veo3_1_lite")
    assert read_production_settings(old)["default_style_id"] == "anime_vintage"
    assert load_last_production_settings(old) is True
    s = read_production_settings(old)
    assert s["default_style_id"] == "custom" and s["video_model"] == "veo3_1_lite"


def test_supporting_character_retry_is_idempotent_and_many_allowed(tmp_path: Path, monkeypatch):
    from app.production import characters as ch

    p = _project(tmp_path, "261113_0922_무너진벽돌")

    def fake_set_image(project_dir, char, settings, **kw):
        img = ch._image_path(project_dir, char["id"])
        img.parent.mkdir(parents=True, exist_ok=True)
        img.write_bytes(b"x" * 2000)

    monkeypatch.setattr(ch, "_set_image", fake_set_image)
    a = ch.create_supporting_character(p, "장인", "60대 백발", None)
    again = ch.create_supporting_character(p, "장인", "60대 백발", None)  # 화면 재시도
    assert again["id"] == a["id"]
    for n in ("어머니", "친구", "선생님", "동생"):
        ch.create_supporting_character(p, n, f"{n} 외모", None)
    assert len(ch.read_supporting_characters(p)) == 5
    import pytest

    with pytest.raises(ValueError):
        ch.create_supporting_character(p, "장인", "다른 외모", None)


def test_load_last_skips_newer_default_projects_and_self(tmp_path: Path):
    """실제 상황: 심리(직접 설정) → 뇌의 심리학·무너진벽돌(기본값, 더 최근) → 불러오기는 심리 설정을 가져와야 함."""
    import os
    import time

    from app.production.project_settings import load_last_production_settings
    from app.production.shared_defaults import shared_path

    custom = _project(tmp_path, "261112_1403")
    write_production_settings(custom, default_style_id="custom", default_style_hint="warm 90s look", video_model="veo3_1_lite", tts_voice="onyx")
    shared_path(custom).unlink()  # 공유값이 없던 예전 상황
    time.sleep(0.01)
    brain = _project(tmp_path, "261112_1645_뇌의_심리학")
    (brain / "production_settings.json").write_text(json.dumps({"default_style_id": "vintage_anime"}), encoding="utf-8")
    brick = _project(tmp_path, "261113_0922_무너진벽돌")
    (brick / "production_settings.json").write_text(json.dumps({"default_style_id": "vintage_anime"}), encoding="utf-8")
    later = time.time() + 100
    os.utime(brain / "production_settings.json", (later, later))
    os.utime(brick / "production_settings.json", (later, later))

    assert load_last_production_settings(brick) is True
    s = read_production_settings(brick)
    assert s["default_style_id"] == "custom" and s["video_model"] == "veo3_1_lite" and s["tts_voice"] == "onyx"

    # 기본값 프로젝트의 자동 저장은 공유값을 덮어쓰지 않음
    write_production_settings(brain, image_model="nano_banana_pro")
    assert load_last_production_settings(brain) is True
    assert read_production_settings(brain)["default_style_id"] == "custom"

    # 새 프로젝트도 직접 설정한 값으로 시작
    new = _project(tmp_path, "261113_1000_새")
    assert read_production_settings(new)["video_model"] == "veo3_1_lite"


def test_choose_source_project(tmp_path: Path):
    from app.production.project_settings import list_settings_sources, load_last_production_settings

    psy = _project(tmp_path, "261112_1403")
    (psy / "project.json").write_text(json.dumps({"project_title": "심리"}), encoding="utf-8")
    write_production_settings(psy, default_style_id="custom", default_style_hint="warm 90s look", video_model="veo3_1_lite")
    pix = _project(tmp_path, "261112_1645_뇌의_심리학")
    write_production_settings(pix, default_style_id="pixar_3d")  # 나중에 다른 스타일을 눌러 본 프로젝트
    brick = _project(tmp_path, "261113_0922_무너진벽돌")
    srcs = list_settings_sources(brick)
    assert {s["project_id"] for s in srcs} == {"261112_1403", "261112_1645_뇌의_심리학"}
    assert next(s for s in srcs if s["project_id"] == "261112_1403")["project_title"] == "심리"
    # 마지막 저장은 픽사지만, 심리를 골라 불러오면 심리 설정
    assert load_last_production_settings(brick, "261112_1403") is True
    s = read_production_settings(brick)
    assert s["default_style_id"] == "custom" and s["video_model"] == "veo3_1_lite"
    import pytest

    with pytest.raises(ValueError):
        load_last_production_settings(brick, "../밖")


def test_supporting_name_only_then_many(tmp_path: Path, monkeypatch):
    from app.production import characters as ch

    p = _project(tmp_path, "261113_0922_무너진벽돌")
    calls = []
    monkeypatch.setattr(ch, "_set_image", lambda *a, **k: calls.append(1))
    for n in ("장인", "어머니", "친구"):
        ch.create_supporting_character(p, n, "", None)  # 이름만 등록
    assert [c["name"] for c in ch.read_supporting_characters(p)] == ["장인", "어머니", "친구"]
    assert calls == []
    # 같은 이름 재요청(재시도)은 그대로 통과
    ch.create_supporting_character(p, "장인", "", None)
    assert len(ch.read_supporting_characters(p)) == 3
    import pytest

    cid = ch.read_supporting_characters(p)[0]["id"]
    with pytest.raises(ValueError, match="외모 설명"):
        ch.regenerate_supporting_character(p, cid, None)
    ch.regenerate_supporting_character(p, cid, None, description="60대 백발")
    assert calls == [1]
