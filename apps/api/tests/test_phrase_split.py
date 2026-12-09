"""✂️ 자막 짧게 끊기 (split_mode=phrase, 기본)."""

from app.production.scene_subtitles import _estimate_width, layout_params, smart_split
from app.production.subtitle_style import normalize_subtitle_style, split_for_style


def _setup(**over):
    st = normalize_subtitle_style(over)
    params = layout_params(st, 1080, 1920)
    return st, params, (lambda t: _estimate_width(t.strip(), params["css_size_px"]))


def test_default_is_phrase():
    st, params, _ = _setup()
    assert st["split_mode"] == "phrase" and st["phrase_chars"] == 12
    assert params["split_mode"] == "phrase"
    assert normalize_subtitle_style({"split_mode": "fill"})["split_mode"] == "fill"
    assert normalize_subtitle_style({"phrase_chars": 99})["phrase_chars"] == 24


def test_user_example():
    _, params, m = _setup()
    text = "1388년, 압록강. 수만의 군대가 강 앞에 멈춰 섰다. 차가운 강바람이 갑옷을 파고들고, 불어난 강물은 앞길을 가로막았다."
    assert smart_split(text, m, params) == [
        "1388년, 압록강.",
        "수만의 군대가",
        "강 앞에 멈춰 섰다.",
        "차가운 강바람이",
        "갑옷을 파고들고,",
        "불어난 강물은",
        "앞길을 가로막았다.",
    ]


def test_phrase_is_single_line_and_short():
    _, params, m = _setup()
    out = smart_split("그는 결국 말머리를 돌려 개경으로 향했고, 역사는 완전히 다른 방향으로 흘러가기 시작했다.", m, params)
    assert all("\n" not in c and len(c) <= 12 for c in out)


def test_fill_mode_keeps_old_behaviour():
    _, params, m = _setup(split_mode="fill")
    assert smart_split("수만의 군대가 강 앞에 멈춰 섰다.", m, params) == ["수만의 군대가\n강 앞에 멈춰 섰다."]


def test_fallback_split_for_style_phrase():
    st, _, _ = _setup()
    out = split_for_style([{"text": "수만의 군대가 강 앞에 멈춰 섰다.", "start": 0.0, "end": 3.0}], st)
    assert len(out) >= 2 and all("\n" not in c["text"] for c in out)
