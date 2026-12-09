"""씬 구조 대본: 라벨 변형('주인공행동(이미지컷):', '카메라연출:') · 시간 범위 머리말 · 나레이션에 섞인 라벨 분리."""

from app.scripts.structured import parse_structured_script

SCRIPT = """Scene 1 (00:00 ~ 00:03) — 콜드 오픈
나레이션: 미친 듯이 열심히 살았는데, 눈 떠보니 곁에 아무도 없었습니다.

주인공행동(이미지컷): 어두운 거실 바닥에 유리컵이 떨어져 산산조각 나고.

카메라연출: 유리 파편 극단적 클로즈업에서 빠르게 줌인.

Scene 2 (00:03 ~ 00:11) — 시야 협착
나레이션: 열정이 과도해지면 시야는 좁아집니다.
주인공행동(이미지컷): 한밤중 어두운 방.
카메라연출: 서서히 줌아웃.
"""


def test_label_variants_and_time_range():
    s = parse_structured_script(SCRIPT)
    assert [(x.title, x.duration) for x in s] == [("콜드 오픈", 3.0), ("시야 협착", 8.0)]
    assert s[0].narration == "미친 듯이 열심히 살았는데, 눈 떠보니 곁에 아무도 없었습니다."
    assert s[0].character_action.startswith("어두운 거실") and s[0].camera_action.startswith("유리 파편")
    assert s[1].narration == "열정이 과도해지면 시야는 좁아집니다." and s[1].camera_action == "서서히 줌아웃."


def test_inline_labels_split_out_of_narration():
    t = ("씬 1. 콜드 오픈 | 3초\n나레이션: 곁에 아무도 없었습니다. 주인공행동(이미지컷): 유리컵이 깨진다. 카메라연출: 줌인.\n"
         "주인공 행동: AI가 지은 문장\n카메라: AI 카메라\n")
    s = parse_structured_script(t)[0]
    assert (s.narration, s.character_action, s.camera_action) == ("곁에 아무도 없었습니다.", "유리컵이 깨진다.", "줌인.")


def test_narration_with_colon_word_is_not_a_label():
    s = parse_structured_script("씬 1. 테스트 | 5초\n나레이션: 행동하는 사람만이: 살아남는다.\n주인공 행동: 걷는다\n카메라: 따라간다\n")[0]
    assert s.narration == "행동하는 사람만이: 살아남는다." and s.character_action == "걷는다"
