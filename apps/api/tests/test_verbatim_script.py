from app.scripts.structured import format_structured_script, parse_structured_script
from app.scripts.verbatim import build_verbatim_scenes, parse_user_script

USER = """씬 1. 압록강 앞에 선 대군
나레이션

1388년, 압록강. 수만의 군대가 강 앞에 멈춰 섰다. 차가운 강바람이 갑옷을 파고들고, 불어난 강물은 앞길을 가로막았다.

주인공 행동
- 이성계가 말 위에서 거대한 압록강을 바라본다.
- 병사들은 추위에 떨며 젖은 갑옷을 여민다.
카메라 및 조명
- 카메라: 강 건너편에서 군대 전체를 보여주는 초광각 롱숏.
- 렌즈: 24mm 와이드, 50mm 미디엄숏.
- 조명: 흐린 하늘의 차갑고 푸른 자연광.
- 분위기: 압도적인 자연 앞에 선 인간의 무력감.
씬 2. 무너지는 군대
나레이션

굶주림과 추위에 병사들이 쓰러졌다. 그러나 왕의 명령은 여전히 진격을 요구했다.
"""
N1 = "1388년, 압록강. 수만의 군대가 강 앞에 멈춰 섰다. 차가운 강바람이 갑옷을 파고들고, 불어난 강물은 앞길을 가로막았다."
N2 = "굶주림과 추위에 병사들이 쓰러졌다. 그러나 왕의 명령은 여전히 진격을 요구했다."


def test_user_format_kept_exactly_and_fields_routed():
    scenes, info = build_verbatim_scenes(USER, None)
    assert [s.title for s in scenes] == ["압록강 앞에 선 대군", "무너지는 군대"]
    assert [s.narration for s in scenes] == [N1, N2]
    s1 = scenes[0]
    assert "이성계가 말 위에서" in s1.character_action and "조명: 흐린 하늘" in s1.character_action
    # 🖼️ 렌즈(구도)·조명·분위기 → 시작 이미지, 🎥 영상에는 카메라 움직임만
    assert "렌즈·구도: 24mm" in s1.character_action and "분위기:" in s1.character_action
    assert s1.camera_action.endswith("초광각 롱숏.") and "렌즈" not in s1.camera_action and "조명" not in s1.camera_action
    # 🔀 주인공 행동의 두 번째 동작 문장은 영상칸으로 옮겨짐 (이미지에는 한 순간만)
    assert "병사들은 추위에 떨며" in s1.camera_action and "병사들은 추위에 떨며" not in s1.character_action
    assert "카메라 및 조명" not in s1.character_action
    # 씬 2는 행동·카메라가 비어 있음 → AI 없으면 나레이션으로 채움 + 안내
    assert scenes[1].character_action == N2 and info["warning"]
    # 영상 길이: 적혀 있지 않으면 나레이션 길이로 (영상이 늘어나지 않게)
    assert s1.duration >= len(N1) / 7
    # 저장 형식으로 바꿨다 다시 읽어도 나레이션 그대로
    back = parse_structured_script(format_structured_script(scenes))
    assert [b.narration for b in back] == [N1, N2]


def test_ai_fills_only_empty_and_cannot_change_narration():
    def ask(prompt):
        assert "변경 금지" in prompt
        return {"scenes": [
            {"index": 1, "title": "바뀐 제목", "character_action": "바뀐 행동", "camera_action": "바뀐 카메라", "narration": "AI가 바꾼 문장"},
            {"index": 2, "title": "쓰러지는 병사들", "character_action": "병사들이 쓰러진다", "camera_action": "천천히 줌인", "narration": "AI가 바꾼 문장"},
        ]}

    scenes, info = build_verbatim_scenes(USER, ask)
    assert info["ai_filled"] and [s.narration for s in scenes] == [N1, N2]
    assert scenes[0].title == "압록강 앞에 선 대군" and "바뀐" not in scenes[0].character_action + scenes[0].camera_action
    assert (scenes[1].title, scenes[1].character_action, scenes[1].camera_action) == ("무너지는 군대", "병사들이 쓰러진다", "천천히 줌인")  # 제목은 원문 유지


def test_inline_format_and_duration():
    text = "씬 1. 시작 | 6초\n나레이션: 첫 문장이다.\n주인공 행동: 걷는다.\n카메라: 팬"
    scenes, _ = build_verbatim_scenes(text, None)
    assert (scenes[0].duration, scenes[0].narration, scenes[0].character_action, scenes[0].camera_action) == (6.0, "첫 문장이다.", "걷는다.", "팬")


def test_narration_only_paragraphs_and_sentences():
    paras = "첫째 문단 문장이다.\n\n둘째 문단 문장이다.\n\n셋째 문단이다."
    assert [d.narration_text for d in parse_user_script(paras)] == ["첫째 문단 문장이다.", "둘째 문단 문장이다.", "셋째 문단이다."]
    one = " ".join(["이 문장은 스무 글자 정도 되는 문장입니다."] * 6)
    chunks = [d.narration_text for d in parse_user_script(one)]
    assert len(chunks) >= 2 and " ".join(chunks) == one


def test_failing_ai_falls_back():
    def ask(prompt):
        raise RuntimeError("timeout")

    scenes, info = build_verbatim_scenes(USER, ask)
    assert [s.narration for s in scenes] == [N1, N2] and "실패" in info["warning"]


def test_image_and_video_fields_split():
    text = """씬 1. 회군의 결심 | 6초
나레이션: 영상 속 장군은 결국 말머리를 돌렸다.
🖼️ 이미지: 압록강 앞 진영, 갑옷 입은 이성계, 미디엄 샷
🎥 영상: 카메라 천천히 줌인, 깃발이 펄럭임

씬 2. 밤
나레이션
그날 밤의 일이었다.
영상 속 장군은 웃고 있었다
이미지
- 장군의 얼굴 클로즈업
영상
- 천천히 줌아웃
"""
    scenes, _info = build_verbatim_scenes(text, None)
    s1, s2 = scenes
    assert s1.duration == 6.0
    assert s1.narration == "영상 속 장군은 결국 말머리를 돌렸다."
    assert s1.character_action.startswith("압록강 앞 진영") and "줌인" not in s1.character_action
    assert s1.camera_action == "카메라 천천히 줌인, 깃발이 펄럭임"
    # '영상 속 …' 처럼 흔한 낱말로 시작하는 나레이션 줄은 칸 이름으로 착각하지 않음
    assert s2.narration == "그날 밤의 일이었다. 영상 속 장군은 웃고 있었다"
    assert s2.character_action == "장군의 얼굴 클로즈업." and s2.camera_action == "천천히 줌아웃"


def test_structured_parser_accepts_image_video_labels():
    from app.scripts.structured import parse_structured_script

    sc = parse_structured_script("씬 1. a | 5초\n나레이션: 하나\n🖼️ 이미지: 그림\n🎥 영상: 줌인\n영상 길이: 6초")[0]
    assert (sc.character_action, sc.camera_action, sc.duration) == ("그림", "줌인", 6.0)
