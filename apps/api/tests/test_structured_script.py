from app.scripts.generation import extract_final_script, validate_final_script
from app.scripts.structured import (
    format_structured_script,
    is_structured_script,
    narration_only,
    parse_structured_script,
)

HAND_WRITTEN = """《천재는 마법사가 아니다》
8씬 · 약 60초
씬 1. 전설적인 장인
나레이션
마을에는 무엇이든 만들어 내는 전설적인 장인이 있었습니다.
주인공 행동: 마을 사람들이 장인의 작품을 둘러싸고 감탄한다.
카메라: 작품 클로즈업 → 장인을 우러러보는 군중.
씬 2. 처음부터 특별한 사람 (8초)
나레이션: 모두가 그를 처음부터 특별한 사람이라 믿었습니다.
주인공 행동: 젊은 목수가 자신의 서툰 작품을 내려다본다.
카메라 행동: 두 작품을 교차해서 보여준다.
"""


def test_parses_hand_written_scene_script():
    scenes = parse_structured_script(HAND_WRITTEN)
    assert len(scenes) == 2
    assert scenes[0].title == "전설적인 장인"
    assert scenes[0].narration.startswith("마을에는")
    assert scenes[0].camera_action.startswith("작품 클로즈업")
    assert scenes[1].duration == 8.0
    assert scenes[1].camera_action == "두 작품을 교차해서 보여준다."


def test_format_roundtrip_and_narration_only():
    text = format_structured_script(parse_structured_script(HAND_WRITTEN))
    again = parse_structured_script(text)
    assert [s.narration for s in again] == [s.narration for s in parse_structured_script(HAND_WRITTEN)]
    assert "주인공 행동" not in narration_only(text)
    assert narration_only(text).startswith("마을에는")


def test_plain_script_is_not_structured():
    plain = "사람이 긴장해서 진짜 멍해지는 순간, 똑똑한 사람도 완전 똑같아요!"
    assert not is_structured_script(plain)
    assert narration_only(plain) == plain


def test_extract_final_script_from_scene_payload_and_validate_narration_only():
    text = extract_final_script(
        {
            "scenes": [
                {"title": "장인", "duration": 5, "narration": "장인이 있었어요.",
                 "character_action": "Old craftsman carving wood", "camera_action": "slow push-in"},
            ]
        }
    )
    assert text.startswith("씬 1. 장인 | 5초")
    # 행동/카메라의 영문은 낭독하지 않으므로 TTS 검사 대상이 아님
    assert validate_final_script(text).is_valid
