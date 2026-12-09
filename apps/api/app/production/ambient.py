"""🌊 영상 원래 소리(파도·바람 같은 배경음)를 나레이션 밑에 섞기.

- 씬마다 `merge_ambient` (기본 꺼짐) → 씬 카드 [합치기]의 🌊 원래 소리 체크박스를 직접 켠 씬만 섞음
  (`ambient_choice`: 사용자가 체크박스를 직접 누른 표시 — 예전에 기본값으로 저장된 True 는 꺼진 것으로 봄)
- 볼륨: 제작 설정 `ambient_volume` (0~100 %, 기본 30)
- 나레이션이 나오는 동안은 배경 소리를 자동으로 줄임 (덕킹), 끝은 부드럽게 줄어듦
- 영상이 나레이션 길이에 맞춰 느리게 늘어나도 소리는 원래 속도 그대로 반복해서 씀 (늘어진 소리 방지)
- 원래 소리가 없는 영상은 건너뜀
"""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

DEFAULT_AMBIENT_VOLUME = 30


@lru_cache(maxsize=256)
def _has_audio_cached(path: str, mtime: float, size: int) -> bool:
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return bool(res.stdout.strip())
    except Exception:
        return False


def has_audio(path: Path) -> bool:
    """영상 파일에 소리 트랙이 있는지."""
    try:
        st = path.stat()
    except OSError:
        return False
    return _has_audio_cached(str(path.resolve()), st.st_mtime, st.st_size)


def scene_wants_ambient(scene: dict) -> bool:
    """기본 = 영상 원래 소리 빼고 합침. 씬 카드에서 🌊 원래 소리를 직접 켠 씬만 섞음."""
    return scene.get("ambient_choice") is True and scene.get("merge_ambient") is True


def normalize_ambient_volume(value) -> int:
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        return DEFAULT_AMBIENT_VOLUME
    return max(0, min(100, v))


def ambient_volume(project_dir: Path) -> int:
    try:
        from app.production.project_settings import read_production_settings

        return normalize_ambient_volume(read_production_settings(project_dir).get("ambient_volume", DEFAULT_AMBIENT_VOLUME))
    except Exception:
        return DEFAULT_AMBIENT_VOLUME


def ambient_sig(project_dir: Path, scene: dict) -> str:
    """미리보기를 다시 합쳐야 하는지 판단용 (체크·볼륨이 바뀌면 달라짐)."""
    if not scene_wants_ambient(scene):
        return "off"
    return f"on|{ambient_volume(project_dir)}"


def audio_filter(ambient_idx: int, voice_idx: int | None, total: float, volume_pct: int) -> str:
    """filter_complex 문자열 → 출력 라벨 [aout].

    ambient_idx: 원래 소리를 가진 영상 입력 번호 (-stream_loop -1 로 넣은 것)
    voice_idx  : 나레이션 입력 번호 (없으면 None → 원래 소리만)
    """
    vol = max(0.0, min(1.0, volume_pct / 100.0))
    fade_st = max(0.0, total - 0.6)
    amb = (
        f"[{ambient_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume={vol:.3f},"
        f"afade=t=out:st={fade_st:.3f}:d=0.6[amb]"
    )
    if voice_idx is None:
        return amb + ";[amb]anull[aout]"
    return (
        amb
        + f";[{voice_idx}:a]aresample=44100,aformat=channel_layouts=stereo,apad[vo]"
        + ";[vo]asplit=2[vo1][vo2]"
        # 나레이션이 나오는 동안 배경 소리를 줄임
        + ";[amb][vo1]sidechaincompress=threshold=0.05:ratio=6:attack=20:release=400[duck]"
        + ";[duck][vo2]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
    )


def ffmpeg_audio_parts(video: Path, voice: Path | None, total: float, volume_pct: int, video_input_count: int = 1) -> tuple[list[str], list[str]]:
    """원래 소리 섞기용 (추가 입력, 출력 오디오 옵션).

    호출하는 쪽 입력 순서: [0..video_input_count-1] 기존 입력들 (0 = 영상) 다음에 이 함수가 붙이는 입력들.
    voice 가 있으면 그것도 여기서 입력으로 붙임.
    """
    extra: list[str] = []
    idx = video_input_count
    voice_idx = None
    if voice is not None:
        extra += ["-i", str(voice.resolve())]
        voice_idx = idx
        idx += 1
    extra += ["-stream_loop", "-1", "-i", str(video.resolve())]
    amb_idx = idx
    out = ["-filter_complex", audio_filter(amb_idx, voice_idx, total, volume_pct), "-map", "[aout]"]
    return extra, out
