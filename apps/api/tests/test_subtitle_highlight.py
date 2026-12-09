import subprocess
from pathlib import Path

from app.production.subtitle_style import ass_header, ass_text, normalize_subtitle_style, strip_marks


def test_marks_and_auto_highlight():
    s = normalize_subtitle_style({})
    assert s["animation"] == "none" and s["auto_highlight"] and s["highlight_color"] == "#FFE14D"
    t = ass_text(s, "이거 *진짜* 3만원", 1080, 1920, 2.0)
    assert t.count("\\1c&H004DE1FF&") == 2 and "*" not in t and "\\fscx115" in t
    assert strip_marks("이거 *진짜* 좋아") == "이거 진짜 좋아"
    off = normalize_subtitle_style({"auto_highlight": False})
    assert "\\1c" not in ass_text(off, "3만원 그냥", 1080, 1920)
    assert ass_text(s, "그냥 글자", 1080, 1920) == "그냥 글자"


def test_pop_and_word_animation_tags():
    pop = normalize_subtitle_style({"animation": "pop"})
    t = ass_text(pop, "*진짜* 좋아", 1080, 1920, 1.5)
    assert t.startswith("{\\fscx70\\fscy70\\t(0,110,") and "\\fscx115" not in t  # 통째로 튀는 효과와 안 겹치게
    word = normalize_subtitle_style({"animation": "word"})
    t = ass_text(word, "하나 둘 셋", 1080, 1920, 1.0)
    assert t.count("\\1a&HFF&") == 3 and "\\t(0,90," in t
    assert ass_text(word, "하나 둘", 1080, 1920) == "하나 둘"  # 시간 모르면 효과 없음


def test_libass_renders(tmp_path: Path):
    for anim in ("none", "pop", "word"):
        s = normalize_subtitle_style({"animation": anim})
        lines = ass_header(s, 360, 640) + [f"Dialogue: 0,0:00:00.00,0:00:01.50,Sub,,0,0,0,,{ass_text(s, '이거 *진짜* 3만원이면\n끝', 360, 640, 1.5)}"]
        (tmp_path / "t.ass").write_text("\n".join(lines), encoding="utf-8")
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=360x640:d=1.5:r=24", "-vf", "ass=t.ass",
                            "-frames:v", "36", "o.mp4"], cwd=tmp_path, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_scene_fx_override():
    from app.production.subtitle_style import apply_scene_fx, normalize_scene_fx

    assert normalize_scene_fx({"animation": "", "highlight_color": "zz", "auto_highlight": None}) == {}
    fx = normalize_scene_fx({"animation": "word", "highlight_color": "ff0000", "auto_highlight": False, "size": 99})
    assert fx == {"animation": "word", "highlight_color": "#FF0000", "auto_highlight": False}
    base = normalize_subtitle_style({"animation": "pop"})
    st = apply_scene_fx(base, {"subtitle_fx": fx})
    assert st["animation"] == "word" and st["size"] == base["size"] and base["animation"] == "pop"
    assert apply_scene_fx(base, {}) is base
