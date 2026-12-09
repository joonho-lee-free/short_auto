import json

from app.production.style_convert import (
    convert_style,
    delete_style,
    extract_world_hint,
    fallback_convert,
    list_saved_styles,
    save_style,
    scrub_names,
)

DESC = "90년대 손그림 극장판 애니메이션 느낌에 따뜻한 조명, 생활감 있는 실내 배경"


def test_fallback_has_english_and_no_aspect():
    r = fallback_convert(DESC)
    assert "1990s" in r["style_hint"] and "anime" in r["style_hint"].lower()
    assert "warm" in r["style_hint"]
    assert r["style_hint"].endswith("no text, no subtitles")
    assert "9:16" not in r["style_hint"]
    assert "reference" in r["image_directive"]
    assert "실내 배경" in r["world_hint"]
    assert not any("가" <= ch <= "힣" for ch in r["style_hint"])


def test_ai_result_normalized_and_names_scrubbed():
    def ask(system, user):
        assert "Style description" in user
        return "```json\n" + json.dumps({
            "style_hint": "Ghibli style warm painted anime, vertical 9:16 portrait, soft cel shading",
            "image_directive": "The protagonist and background share the same look. Keep the protagonist identical to the reference",
            "video_directive": "Gentle limited animation; keep the face consistent",
            "world_hint": "생활감 있는 실내",
            "title": "90년대 따뜻한 애니",
        }) + "\n```"

    r = convert_style(DESC, ask)
    assert r["source"] == "ai"
    assert "ghibli" not in r["style_hint"].lower()
    assert "9:16" not in r["style_hint"]
    assert r["style_hint"].endswith("no text, no subtitles")
    assert r["image_directive"].endswith(".")
    assert r["replaced_names"]


def test_ai_failure_falls_back():
    def ask(system, user):
        raise RuntimeError("boom")

    r = convert_style(DESC, ask)
    assert r["source"] == "fallback" and "warning" in r


def test_no_ai_and_empty():
    assert convert_style(DESC, None)["source"] == "fallback"
    try:
        convert_style("  ", None)
        raise AssertionError
    except ValueError:
        pass


def test_scrub_and_world():
    out, names = scrub_names("지브리 느낌의 따뜻한 그림")
    assert "지브리" not in out and names
    assert "조선시대" in extract_world_hint("조선시대 수묵화 느낌")


def test_saved_styles_roundtrip(tmp_path):
    e = save_style(tmp_path, {"name": "따뜻한 애니", "style_hint": "warm anime", "source_text": DESC})
    save_style(tmp_path, {"name": "따뜻한 애니", "style_hint": "warm anime v2"})
    styles = list_saved_styles(tmp_path)
    assert len(styles) == 1 and styles[0]["style_hint"] == "warm anime v2" and styles[0]["id"] == e["id"]
    assert delete_style(tmp_path, e["id"]) and list_saved_styles(tmp_path) == []
