"""🔊 씬별 효과음: 내 폴더 · 단어에 붙이기 · 시각 계산 · 합치기 때 섞기."""

import json
import subprocess
from pathlib import Path

import pytest

from app.production import sfx


def _tone(p: Path, secs: float, freq: int = 440) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={secs}", str(p)], check=True)
    return p


def _peak_at(p: Path, t0: float, t1: float) -> float:
    """t0~t1 구간 최대 음량(dB)."""
    res = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{t0}", "-t", f"{t1 - t0}", "-i", str(p), "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True)
    line = next((l for l in res.stderr.splitlines() if "max_volume" in l), "max_volume: -91 dB")
    return float(line.split("max_volume:")[1].split("dB")[0])


def test_library_upload_and_list(tmp_path: Path):
    out = tmp_path / "outputs"
    _tone(tmp_path / "ding.wav", 0.4)
    name = sfx.save_upload(out, "띵 소리.wav", (tmp_path / "ding.wav").read_bytes())
    assert name == "띵 소리.wav"
    assert sfx.save_upload(out, "띵 소리.wav", (tmp_path / "ding.wav").read_bytes()) == "띵 소리_2.wav"
    (out / "_sfx" / "효과").mkdir()
    _tone(out / "_sfx" / "효과" / "pop.mp3", 0.3)
    items = sfx.list_library(out)
    assert [i["name"] for i in items] == ["띵 소리.wav", "띵 소리_2.wav", "효과/pop.mp3"]
    assert 0.3 <= items[0]["duration"] <= 0.5
    with pytest.raises(ValueError):
        sfx.library_file(out, "../x.wav")
    with pytest.raises(ValueError):
        sfx.save_upload(out, "a.txt", b"x" * 500)


def test_locate_and_times():
    text = "이거 딱 붙어요. 진짜 딱 맞아요"
    first = text.index("딱")
    second = text.index("딱", first + 1)
    items = sfx.normalize_items([{"file": "a.wav", "char": second, "text": "딱"}], text)
    assert items[0]["occ"] == 1 and items[0]["volume"] == sfx.DEFAULT_VOLUME
    # 대사 앞부분을 고쳐도 같은 순번의 '딱'을 다시 찾음
    edited = "와 이거 정말 딱 붙어요. 진짜 딱 맞아요"
    assert sfx.locate(edited, items[0]) == edited.index("딱", edited.index("딱") + 1)
    assert sfx.locate("다른 문장", items[0]) is None
    # 단어 시각(받아쓰기) 기준
    words = [{"word": "이거", "start": 0.1, "end": 0.4}, {"word": "딱", "start": 0.5, "end": 0.7}, {"word": "붙어요.", "start": 0.7, "end": 1.2},
             {"word": "진짜", "start": 1.5, "end": 1.8}, {"word": "딱", "start": 1.9, "end": 2.1}, {"word": "맞아요", "start": 2.1, "end": 2.6}]
    assert sfx.char_time(text, second, 3.0, words) == (1.9, "measured")
    assert sfx.char_time(text, second, 3.0, words, "end") == (2.1, "measured")
    # 받아쓰기가 살짝 다르게 들어도(맞어요) 가까운 글자로
    words2 = [*words[:5], {"word": "맞어요", "start": 2.1, "end": 2.6}]
    t, m = sfx.char_time(text, text.index("요", second), 3.0, words2)
    assert m == "measured" and 2.1 < t < 2.6
    # 받아쓰기 없으면 글자 수 비율 추정
    t, m = sfx.char_time(text, second, 3.0, None)
    assert m == "estimated" and 1.5 < t < 2.3


def test_scene_preview_mixes_sfx_at_word(tmp_path: Path, monkeypatch):
    """씬 합치기: 성우 '딱' 순간(받아쓰기 1.9초)에 효과음이 들어감 + 바꾸면 다시 합치기 필요."""
    from app.production import structured_scenes as ss

    out = tmp_path / "outputs"
    proj = out / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    text = "이거 딱 붙어요. 진짜 딱 맞아요"
    (proj / "video_scenes.json").write_text(json.dumps([
        {"scene_id": 1, "title": "a", "narration": text, "target_duration": 3.35, "start": 0, "end": 3.35, "duration_frames": 80, "start_image_prompt": ""}], ensure_ascii=False), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=3:r=24", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(sd / "scene_01_video.mp4")], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "3", str(sd / "scene_01_voice.wav")], check=True)
    _tone(tmp_path / "ding.wav", 0.3, 1000)
    sfx.save_upload(out, "ding.wav", (tmp_path / "ding.wav").read_bytes())
    words = [{"word": "이거", "start": 0.1, "end": 0.4}, {"word": "딱", "start": 0.5, "end": 0.7}, {"word": "붙어요.", "start": 0.7, "end": 1.2},
             {"word": "진짜", "start": 1.5, "end": 1.8}, {"word": "딱", "start": 1.9, "end": 2.1}, {"word": "맞아요", "start": 2.1, "end": 2.6}]
    vp = sd / "scene_01_voice.wav"
    sfx.words_path(proj, 1).write_text(json.dumps({"key": sfx.voice_key(vp), "words": words}), encoding="utf-8")

    scenes = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))
    scenes[0]["sfx"] = sfx.normalize_items([{"file": "ding.wav", "char": text.index("딱", 4), "text": "딱", "volume": 100}], text)
    (proj / "video_scenes.json").write_text(json.dumps(scenes, ensure_ascii=False), encoding="utf-8")
    res = sfx.resolve(proj, scenes[0])
    assert res[0]["t"] == 1.9 and res[0]["method"] == "measured" and res[0]["status"] == "ok"

    prev = ss.build_scene_preview(proj, 1)
    assert _peak_at(prev, 0.2, 1.7) < -60  # 효과음 전엔 조용
    assert _peak_at(prev, 1.92, 2.15) > -30  # '딱' 순간 효과음
    info = ss.preview_status(proj, 1)
    assert info["sfx_count"] == 1 and info["stale"] is False

    # 미세 조정하면 다시 합치기 필요
    scenes[0]["sfx"][0]["offset"] = -0.3
    (proj / "video_scenes.json").write_text(json.dumps(scenes, ensure_ascii=False), encoding="utf-8")
    assert ss.preview_status(proj, 1)["stale"] is True
    # 상태 화면에 실제 시각
    from app.production.service import get_production_state

    st = get_production_state(proj, "p")
    assert st.video_scenes[0].sfx_resolved[0]["t"] == 1.6
