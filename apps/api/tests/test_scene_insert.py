import json
from pathlib import Path

import pytest

from app.core.settings import AppSettings
from app.production import structured_scenes as ss
from app.scripts.files import write_final_script_state
from app.scripts.generation import build_final_script_state

SCRIPT = """씬 1. 시작 | 5초
나레이션: 첫 번째 씬입니다.
주인공 행동: 주인공이 산을 본다.
카메라: 천천히 줌 인.

씬 2. 위기 | 6초
나레이션: 두 번째 씬입니다.
주인공 행동: 눈사태가 일어난다.
카메라: 흔들리는 핸드헬드.

씬 3. 끝 | 5초
나레이션: 세 번째 씬입니다.
주인공 행동: 주인공이 웃는다.
카메라: 와이드샷."""


def _settings() -> AppSettings:
    return AppSettings.model_construct(openai_api_key="", openai_analysis_model="gpt-4o-mini")


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    p = tmp_path / "proj"
    p.mkdir()
    write_final_script_state(p, build_final_script_state("manual", "", SCRIPT, "테스트"))
    ss.build_video_scenes_from_structured_script(p, _settings())
    scenes_dir = p / "scenes"
    # 씬마다 시작 이미지가 있다고 가정 (내용 = 씬 번호)
    for i in (1, 2, 3):
        (scenes_dir / f"scene_{i:02d}_start.png").write_text(f"img{i}", encoding="utf-8")
    (p / "final_clips").mkdir()
    (p / "final_clips" / "scene_03_final.mp4").write_text("clip3", encoding="utf-8")
    return p


def _titles(p: Path) -> list[str]:
    return [sc["title"] for sc in ss._read_video_scenes(p)]


def test_insert_keeps_assets_with_their_scene(project: Path):
    new_id = ss.insert_scene(project, _settings(), after_scene_id=1, title="  씬 3-1. 새 장면 (6초) ", duration=5,
                             narration="새 나레이션", character_action="주인공이 뛴다", camera_action="")
    assert new_id == 2
    assert _titles(project) == ["시작", "새 장면", "위기", "끝"]
    scenes_dir = project / "scenes"
    assert (scenes_dir / "scene_01_start.png").read_text(encoding="utf-8") == "img1"
    assert not (scenes_dir / "scene_02_start.png").exists()  # 새 씬은 이미지 없음
    assert (scenes_dir / "scene_03_start.png").read_text(encoding="utf-8") == "img2"
    assert (scenes_dir / "scene_04_start.png").read_text(encoding="utf-8") == "img3"
    # 최종 클립 파일 이름도 씬 번호를 따라감
    assert (project / "final_clips" / "scene_04_final.mp4").read_text(encoding="utf-8") == "clip3"
    # 제목의 "(6초)" 가 길이로 잘못 읽히지 않음
    script = (project / "final_script.md").read_text(encoding="utf-8")
    assert "씬 2. 새 장면 | 5초" in script


def test_failed_rebuild_rolls_back_script_and_files(project: Path, monkeypatch):
    before_script = (project / "final_script.md").read_text(encoding="utf-8")

    def boom(*_a, **_k):
        raise RuntimeError("프롬프트 생성 실패")

    monkeypatch.setattr(ss, "generate_prompts_for_scenes", boom)
    with pytest.raises(RuntimeError):
        ss.insert_scene(project, _settings(), after_scene_id=1, title="새", narration="새 나레이션")
    assert (project / "final_script.md").read_text(encoding="utf-8") == before_script
    assert _titles(project) == ["시작", "위기", "끝"]
    scenes_dir = project / "scenes"
    for i in (1, 2, 3):
        assert (scenes_dir / f"scene_{i:02d}_start.png").read_text(encoding="utf-8") == f"img{i}"
    assert not (scenes_dir / "_apply_tmp").exists()
    # 다시 시도하면 씬이 한 번만 들어감
    monkeypatch.undo()
    ss.insert_scene(project, _settings(), after_scene_id=1, title="새", narration="새 나레이션")
    assert _titles(project) == ["시작", "새", "위기", "끝"]


def test_leftover_tmp_from_old_crash_is_recovered(project: Path):
    scenes_dir = project / "scenes"
    tmp = scenes_dir / "_apply_tmp"
    tmp.mkdir()
    (scenes_dir / "scene_02_start.png").rename(tmp / "old_02_start.png")
    ss.build_video_scenes_from_structured_script(project, _settings())
    assert (scenes_dir / "scene_02_start.png").read_text(encoding="utf-8") == "img2"


def test_delete_scene(project: Path):
    ss.delete_scene(project, _settings(), 2)
    assert _titles(project) == ["시작", "끝"]
    scenes_dir = project / "scenes"
    assert (scenes_dir / "scene_02_start.png").read_text(encoding="utf-8") == "img3"
    assert (scenes_dir / "_removed_last" / "old_02_start.png").read_text(encoding="utf-8") == "img2"
    with pytest.raises(ValueError):
        ss.delete_scene(project, _settings(), 9)


def test_subtitle_edits_follow_their_scene(project: Path):
    scenes = ss._read_video_scenes(project)
    scenes[2]["subtitle_cues"] = ["세 번째\n씬입니다."]
    scenes[2]["subtitle_cues_narration"] = scenes[2]["narration"]
    ss._write_video_scenes(project, scenes)
    ss.insert_scene(project, _settings(), after_scene_id=0, title="맨 앞", narration="맨 앞 씬")
    moved = ss._read_video_scenes(project)[3]
    assert moved["title"] == "끝" and moved["subtitle_cues"] == ["세 번째\n씬입니다."]


def test_insert_silent_cut_with_only_picture(project: Path):
    """말 없는 컷: 나레이션 없이 이미지용 칸만 / 영상용 칸만 적어도 들어감"""
    new_id = ss.insert_scene(project, _settings(), after_scene_id=1, title="", duration=5,
                             narration="", character_action="창밖 풍경", camera_action="")
    assert new_id == 2 and _titles(project)[1] in ("새 씬", "창밖 풍경")
    new_id = ss.insert_scene(project, _settings(), after_scene_id=2, title="", duration=4,
                             narration="", character_action="", camera_action="천천히 줌 인")
    assert new_id == 3 and len(_titles(project)) == 5


def test_template_cards_insert_and_delete_without_script(tmp_path: Path):
    """🧩 템플릿에서 나눈 씬: 대본(⑥ 씬 대본)이 있어도 그걸로 다시 구성하지 않고 씬 카드만 바꿈"""
    p = tmp_path / "tpl"
    p.mkdir()
    write_final_script_state(p, build_final_script_state("manual", "", SCRIPT, "예전 대본"))  # 예전에 만든 대본이 남아 있어도
    d = p / "scenes"
    d.mkdir()
    cards = []
    for i in (1, 2, 3):
        (d / f"scene_{i:02d}_video.mp4").write_text(f"vid{i}", encoding="utf-8")
        cards.append({"scene_id": i, "title": f"take_01 · 컷 {i}", "narration": "", "video_source": "template",
                      "voice_from_video": True, "target_duration": 2.0, "video_duration": 2.0})
    (p / "video_scenes.json").write_text(json.dumps(cards, ensure_ascii=False), encoding="utf-8")

    new_id = ss.insert_scene(p, _settings(), after_scene_id=1, title="", duration=5, narration="", character_action="창밖", camera_action="")
    assert new_id == 2
    assert _titles(p) == ["take_01 · 컷 1", "새 씬", "take_01 · 컷 2", "take_01 · 컷 3"]
    assert (d / "scene_03_video.mp4").read_text(encoding="utf-8") == "vid2" and (d / "scene_04_video.mp4").read_text(encoding="utf-8") == "vid3"
    assert not (d / "scene_02_video.mp4").exists()
    sc = ss._read_video_scenes(p)
    assert sc[1]["target_duration"] == 5 and sc[3]["start"] == 9.0

    ss.delete_scene(p, _settings(), 3)  # 컷 2 지우기
    assert _titles(p) == ["take_01 · 컷 1", "새 씬", "take_01 · 컷 3"]
    assert (d / "scene_03_video.mp4").read_text(encoding="utf-8") == "vid3"
    assert (d / "_removed_last" / "scene_03_video.mp4").read_text(encoding="utf-8") == "vid2"


def test_silent_cut_gets_narration_length_after_voice(tmp_path: Path, monkeypatch):
    """말 없는 컷(5초)으로 넣고 나중에 나레이션을 적어 음성을 만들면 씬 길이 = 음성 길이 (템플릿 씬에서도)"""
    import subprocess

    p = tmp_path / "tpl"
    p.mkdir()
    d = p / "scenes"
    d.mkdir()
    cards = [{"scene_id": 1, "title": "컷 1", "narration": "", "video_source": "template", "target_duration": 2.0, "video_duration": 2.0}]
    (p / "video_scenes.json").write_text(json.dumps(cards, ensure_ascii=False), encoding="utf-8")
    sid = ss.insert_scene(p, _settings(), after_scene_id=1, title="말 없는 컷", duration=5, narration="", character_action="창밖", camera_action="")
    assert ss._read_video_scenes(p)[1]["target_duration"] == 5

    def fake_synth(self, text, out, scene=None):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2.5", "-ar", "44100", str(out)], check=True)

    monkeypatch.setattr(ss._TtsSession, "synthesize_scene", fake_synth)
    ss.update_scene_structure(p, sid, _settings(), narration="이제 나레이션을 적었어요")
    ss.generate_scene_voice(p, sid, _settings())
    sc = ss._read_video_scenes(p)[1]
    assert abs(sc["target_duration"] - (2.5 + ss.voice_pad(sc))) < 0.1


def test_keep_manual_subtitles_when_narration_changes(project: Path):
    from app.production.scene_subtitles import manual_cues

    scenes = ss._read_video_scenes(project)
    scenes[0]["subtitle_cues"] = ["직접 고친\n자막"]
    scenes[0]["subtitle_cues_narration"] = scenes[0]["narration"]
    ss._write_video_scenes(project, scenes)
    ss.update_scene_structure(project, 1, _settings(), narration="완전히 새 나레이션", keep_subtitles=True)
    assert manual_cues(ss._read_video_scenes(project)[0]) == ["직접 고친\n자막"]
    ss.update_scene_structure(project, 1, _settings(), narration="또 바꾼 나레이션")  # 유지 안 함 → 자동
    assert manual_cues(ss._read_video_scenes(project)[0]) is None
