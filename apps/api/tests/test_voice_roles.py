import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.production.project_settings import (
    normalize_voice_roles,
    read_production_settings,
    resolve_scene_voice,
    voice_signature,
    write_production_settings,
)


def _proj(tmp_path: Path) -> Path:
    p = tmp_path / "p"
    p.mkdir()
    return p


def test_roles_and_scene_resolution(tmp_path: Path):
    p = _proj(tmp_path)
    write_production_settings(
        p,
        tts_voice="onyx",
        tts_speed=1.3,
        voice_roles=[
            {"id": "nar", "name": "나레이터", "voice": "onyx", "speed": 1.2},
            {"id": "her", "name": "여주", "voice": "marin", "speed": 1.4, "instructions": "밝고 다정하게"},
            {"name": "남주", "voice": "cedar", "speed": 9},  # 속도 상한 3.0
        ],
    )
    s = read_production_settings(p)
    assert s["tts_speed"] == 1.3 and [r["name"] for r in s["voice_roles"]] == ["나레이터", "여주", "남주"]
    assert s["voice_roles"][2]["speed"] == 3.0 and s["voice_roles"][2]["id"] == "role3"

    assert resolve_scene_voice(p, {})["speed"] == 1.3  # 프로젝트 기본
    her = resolve_scene_voice(p, {"voice_role": "her"})
    assert (her["voice"], her["speed"], her["instructions"], her["role_name"]) == ("marin", 1.4, "밝고 다정하게", "여주")
    # 씬에서 속도만 따로
    assert resolve_scene_voice(p, {"voice_role": "her", "voice_speed": 2.0})["speed"] == 2.0
    # 역할이 지워지면 프로젝트 기본으로
    assert resolve_scene_voice(p, {"voice_role": "없는역할"})["voice"] == "onyx"


def test_signature_includes_speed_and_legacy_is_12(tmp_path: Path):
    from app.production.project_settings import same_voice_sig

    p = _proj(tmp_path)
    write_production_settings(p, tts_voice="marin")
    cfg = read_production_settings(p)
    assert cfg["tts_speed"] == 1.4  # 기본 1.4배
    now = voice_signature(p, scene={})
    assert now == f"openai|marin|{cfg['tts_instructions']}|x1.4"
    legacy = f"openai|marin|{cfg['tts_instructions']}"  # 속도 표시 전 = 1.2배로 만든 음성
    assert not same_voice_sig(legacy, now)  # 1.4배 기본에서는 다시 만들어야 함
    write_production_settings(p, tts_speed=1.2)
    assert same_voice_sig(legacy, voice_signature(p, scene={}))  # 1.2배로 돌리면 그대로 사용


def test_role_list_normalized():
    assert normalize_voice_roles([{"name": ""}, "x", {"name": "a", "voice": "nope"}])[0]["voice"] == "marin"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 필요")
def test_speed_three_times_shorter(tmp_path: Path):
    from app.production.service import _atempo_chain, _change_audio_speed

    assert _atempo_chain(3.0) == "atempo=2.0,atempo=1.5000"
    src = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=440:d=6", str(src)], capture_output=True, check=True)
    out = tmp_path / "b.wav"
    _change_audio_speed(src, out, rate=3.0)
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(out)],
                             capture_output=True, text=True).stdout)
    assert abs(d - 2.0) < 0.1


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 필요")
def test_scene_voice_uses_role_speed(tmp_path: Path, monkeypatch):
    from app.production import structured_scenes as ss

    p = _proj(tmp_path)
    write_production_settings(p, voice_roles=[{"id": "fast", "name": "빠른 남주", "voice": "cedar", "speed": 2.0}])
    used = {}

    def fake_openai(self, text, raw_out, voice=None, instructions=None):
        used["voice"] = voice
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=300:d=4", str(raw_out)], capture_output=True, check=True)

    monkeypatch.setattr(ss._TtsSession, "_openai", fake_openai)

    class S:
        openai_api_key = "x"

    dur = ss._TtsSession(S(), p).synthesize_scene("안녕", tmp_path / "v.wav", {"voice_role": "fast"})
    assert used["voice"] == "cedar" and abs(dur - 2.0) < 0.15
    dur = ss._TtsSession(S(), p).synthesize_scene("안녕", tmp_path / "v2.wav", {})
    assert abs(dur - 4 / 1.4) < 0.15  # 기본 1.4배


def test_tts_audio_filename_follows_speed(tmp_path: Path):
    from app.production.project_settings import tts_audio_path, tts_audio_write_path

    p = _proj(tmp_path)
    assert tts_audio_path(p).name == "output_1.4x.wav"  # 기본 1.4배
    old = p / "output_1.2x.wav"
    old.write_bytes(b"x")
    write_production_settings(p, tts_speed=1.4)
    # 다시 만들기 전에는 예전 파일을 그대로 읽음
    assert tts_audio_path(p) == old
    # 새로 만들면 output_1.4x.wav, 예전 이름은 지움
    new = tts_audio_write_path(p)
    assert new.name == "output_1.4x.wav" and not old.exists()
    new.write_bytes(b"y")
    assert tts_audio_path(p) == new
    write_production_settings(p, tts_speed=1.0)
    assert tts_audio_write_path(p).name == "output_1.0x.wav"
    write_production_settings(p, tts_speed=1.25)
    assert tts_audio_write_path(p).name == "output_1.25x.wav"
