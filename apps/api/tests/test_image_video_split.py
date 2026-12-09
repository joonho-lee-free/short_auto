"""🔀 이미지용 / 영상용 자동 나누기."""

import json
from pathlib import Path

from app.core.settings import AppSettings
from app.production import structured_scenes as ss
from app.scripts.files import write_final_script_state
from app.scripts.generation import build_final_script_state
from app.scripts.image_video_split import heuristic_split, needs_split, split_scenes
from app.scripts.verbatim import build_verbatim_scenes

IMG = (
    "이성계가 쓰러진 병사를 바라본다. 병사들은 젖은 군량을 나누어 먹고, 지친 말은 무릎을 꿇는다. "
    "한 장수가 젖은 군령을 들고 이성계에게 다가온다. 조명: 어둡고 흐린 회색빛, 얼굴에는 약한 측면광. / "
    "분위기: 한계에 몰린 군대, 점점 커지는 불안."
)
VID = (
    "쓰러진 병사의 손에서 시작해 이성계의 굳은 표정으로 연결한다. / 렌즈: 85mm 클로즈업, 35mm 핸드헬드. / "
    "조명: 어둡고 흐린 회색빛, 얼굴에는 약한 측면광. / 분위기: 한계에 몰린 군대, 점점 커지는 불안."
)


def test_heuristic_moves_actions_to_video_and_static_to_image():
    assert needs_split(IMG, VID)
    img, vid = heuristic_split(IMG, VID)
    assert img.startswith("이성계가 쓰러진 병사를 바라본다.")
    assert "다가온다" not in img and "무릎을 꿇는다" not in img
    assert img.count("조명:") == 1 and "렌즈: 85mm" in img and "분위기:" in img
    assert "다가온다" in vid and "무릎을 꿇는다" in vid and vid.endswith("굳은 표정으로 연결한다.")
    assert "조명" not in vid and "렌즈" not in vid
    assert not needs_split(img, vid)


def test_already_split_is_untouched():
    pairs, info = split_scenes([{"image": "장군의 얼굴 클로즈업", "video": "천천히 줌아웃"}], lambda p: 1 / 0)
    assert pairs == [("장군의 얼굴 클로즈업", "천천히 줌아웃")] and info["changed"] == 0


def test_ai_only_picks_sentences_text_kept_verbatim():
    def ai(prompt):
        assert "1. 이성계가 쓰러진 병사를 바라본다." in prompt and "3. 한 장수가" in prompt
        return {"scenes": [{"index": 1, "keep": [1], "composition": "쓰러진 병사의 손 클로즈업, 뒤로 이성계"}]}

    pairs, info = split_scenes([{"image": IMG, "video": VID}], ai)
    img, vid = pairs[0]
    assert info["ai"] and info["changed"] == 1
    assert img.startswith("이성계가 쓰러진 병사를 바라본다. / ") and img.endswith("구도: 쓰러진 병사의 손 클로즈업, 뒤로 이성계")
    # 렌즈가 사라지지 않음 (예전에는 AI가 지워버린 적 있음)
    assert "렌즈: 85mm 클로즈업, 35mm 핸드헬드." in img and img.count("조명:") == 1
    assert vid.startswith("병사들은 젖은 군량을 나누어 먹고") and "다가온다" in vid and "조명" not in vid


def test_ai_bad_answers_fall_back():
    for bad in ({"scenes": [{"index": 1, "keep": [1, 2, 3]}]}, {"scenes": [{"index": 1, "keep": []}]}, {"scenes": [{"index": 9, "keep": [1]}]}):
        pairs, info = split_scenes([{"image": IMG, "video": VID}], lambda p, b=bad: b)
        assert pairs[0] == heuristic_split(IMG, VID)

    def broken(prompt):
        raise RuntimeError("down")

    pairs, info = split_scenes([{"image": IMG, "video": VID}], broken)
    assert pairs[0] == heuristic_split(IMG, VID) and "실패" in info["warning"] and info["changed"] == 1


def test_only_static_in_video_moves_without_ai():
    pairs, info = split_scenes([{"image": "장군이 서 있다.", "video": "줌인 / 조명: 붉은 노을"}], lambda p: 1 / 0)
    assert pairs[0] == ("장군이 서 있다. / 조명: 붉은 노을", "줌인") and not info["warning"]


def test_verbatim_splits_mixed_but_keeps_explicit():
    text = f"""씬 1. 무너지는 군대
나레이션: 굶주림과 추위에 병사들이 쓰러졌다.
주인공 행동: {IMG.split(' 조명:')[0]}
카메라: 쓰러진 병사의 손에서 시작해 이성계의 굳은 표정으로 연결한다.

씬 2. 직접 나눔
나레이션: 그날 밤.
이미지: 장군이 서 있다. 병사들이 달려온다.
영상: 줌인
"""
    scenes, info = build_verbatim_scenes(text, None)
    s1, s2 = scenes
    assert s1.character_action == "이성계가 쓰러진 병사를 바라본다."
    assert "다가온다" in s1.camera_action and s1.camera_action.endswith("연결한다.")
    assert s2.character_action == "장군이 서 있다. 병사들이 달려온다." and s2.camera_action == "줌인"
    assert info["split_count"] == 1


def test_existing_scenes_split_updates_cards_prompts_and_script(tmp_path: Path):
    p = tmp_path / "proj"
    p.mkdir()
    script = f"씬 1. 무너지는 군대 | 6초\n나레이션: 굶주림과 추위.\n주인공 행동: {IMG}\n카메라: {VID}\n\n씬 2. 끝 | 5초\n나레이션: 끝.\n주인공 행동: 장군이 웃는다.\n카메라: 와이드샷."
    write_final_script_state(p, build_final_script_state("manual", "", script, "t"))
    settings = AppSettings.model_construct(openai_api_key="", openai_analysis_model="gpt-4o-mini")
    ss.build_video_scenes_from_structured_script(p, settings)
    (p / "scenes" / "scene_01_start.png").write_text("img", encoding="utf-8")

    info = ss.split_image_video_for_scenes(p, settings)
    assert info["changed_scene_ids"] == [1]
    scenes = json.loads((p / "video_scenes.json").read_text(encoding="utf-8"))
    assert scenes[0]["character_action"].startswith("이성계가 쓰러진 병사를 바라본다.")
    assert "다가온다" in scenes[0]["camera_action"] and "다가온다" not in scenes[0]["start_image_prompt"]
    assert "다가온다" in scenes[0]["video_prompt"] or "다가온다" in scenes[0]["camera_action"]
    assert scenes[1]["character_action"] == "장군이 웃는다."
    # 이미 만든 시작 이미지는 지우지 않음, 최종 대본에도 반영
    assert (p / "scenes" / "scene_01_start.png").exists()
    final = (p / "final_script.md").read_text(encoding="utf-8")
    assert "주인공 행동: 이성계가 쓰러진 병사를 바라본다." in final
