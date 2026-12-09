import json
from pathlib import Path

from app.production.scene_subtitles import (
    describe_scene_subtitles,
    final_timeline_subtitles,
    make_measurer,
    manual_cues,
    smart_split,
    timed,
)

STYLE = {"font": "__no_such_font__", "size": 70, "bold": True, "outline": 5, "max_chars": 16, "lines": 2, "letter_spacing": -50}


def _measurer(style=STYLE):
    return make_measurer(style, 1080, 1920)


def test_every_line_fits_the_screen_and_text_is_preserved():
    measure, params = _measurer()
    text = "한 산골 마을, 두 등반가가 있었다. 한 명은 별처럼 빛났고, 다른 한 명은 묵묵히 그 별을 따라갔다."
    cues = smart_split(text, measure, params)
    assert len(cues) >= 2
    for c in cues:
        lines = c.split("\n")
        assert len(lines) <= 2
        for ln in lines:
            assert measure(ln) <= params["max_px"]
            assert len(ln) <= params["max_chars"]
    # 글자는 하나도 빠지거나 바뀌지 않음
    assert " ".join(" ".join(cues).split()) == " ".join(text.split())


def test_prefers_sentence_and_comma_breaks():
    measure, params = _measurer()
    cues = smart_split("정상까지 얼마 남지 않은 순간, 하얀 눈사태가 일어났다. 별이 추락했다.", measure, params)
    flat = [" ".join(c.split()) for c in cues]
    # 문장 중간("일어났다. 별이")에서 한 화면으로 이어 붙이지 않음
    assert not any("일어났다. 별이" in f for f in flat)
    # 관형사 "한"/"다른" 뒤에서 화면이 끊기지 않음
    cues2 = smart_split("한 명은 별처럼 빛났고, 다른 한 명은 묵묵히 그 별을 따라갔다.", measure, params)
    assert not any(c.rstrip().endswith(("다른", " 한")) for c in cues2)


def test_one_line_style():
    measure, params = _measurer({**STYLE, "lines": 1})
    for c in smart_split("성과가 좋을 땐 환호하지만, 흔적 없는 헌신은 잊힌다.", measure, params):
        assert "\n" not in c


def test_timed_is_proportional_and_covers_window():
    out = timed(["가나다라", "마바"], 2.0, 8.0)
    assert out[0]["start"] == 2.0 and out[-1]["end"] == 8.0
    assert abs((out[0]["end"] - out[0]["start"]) - 4.0) < 0.01


def test_manual_cues_ignored_when_narration_changes():
    sc = {"narration": "새 문장", "subtitle_cues": ["옛 자막"], "subtitle_cues_narration": "옛 문장"}
    assert manual_cues(sc) is None
    sc["subtitle_cues_narration"] = "새 문장"
    assert manual_cues(sc) == ["옛 자막"]


def _project(tmp_path: Path, scenes: list[dict]) -> Path:
    project = tmp_path / "p"
    project.mkdir()
    (project / "video_scenes.json").write_text(json.dumps(scenes, ensure_ascii=False), encoding="utf-8")
    (project / "production_settings.json").write_text(json.dumps({"subtitle_style": STYLE}), encoding="utf-8")
    return project


def _scene(sid, narration, start, end, **extra):
    return {"scene_id": sid, "target_duration": end - start, "start": start, "end": end, "duration_frames": 1,
            "narration": narration, "start_image_prompt": "", **extra}


def test_final_timeline_uses_manual_cues_for_that_scene(tmp_path: Path):
    project = _project(
        tmp_path,
        [
            _scene(1, "첫 씬 나레이션입니다.", 0.0, 4.0),
            _scene(2, "둘째 씬 나레이션입니다.", 4.0, 8.0, voice_duration=3.0,
                   subtitle_cues=["둘째 씬\n직접 고친 자막"], subtitle_cues_narration="둘째 씬 나레이션입니다."),
        ],
    )
    raw = [{"start": 0.0, "end": 3.5, "text": "첫 씬 나레이션입니다."}, {"start": 4.0, "end": 7.0, "text": "둘째 씬 나레이션입니다."}]
    subs = final_timeline_subtitles(project, raw)
    texts = [s["text"] for s in subs]
    assert "둘째 씬\n직접 고친 자막" in texts
    assert "둘째 씬 나레이션입니다." not in " ".join(t.replace("\n", " ") for t in texts)
    manual = next(s for s in subs if s["text"].startswith("둘째"))
    assert manual["start"] == 4.0 and manual["end"] == 7.0


def test_describe_reports_overflow(tmp_path: Path):
    project = _project(tmp_path, [_scene(1, "짧은 문장", 0, 3, subtitle_cues=["아주아주아주아주아주아주아주아주아주아주 긴 한 줄"], subtitle_cues_narration="짧은 문장")])
    info = describe_scene_subtitles(project, json.loads((project / "video_scenes.json").read_text(encoding="utf-8"))[0])
    assert info["source"] == "manual"
    assert info["report"][0]["overflow"] is True
    assert info["auto"] == ["짧은 문장"]
