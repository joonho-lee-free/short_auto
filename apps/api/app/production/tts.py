"""🎙️ 나레이션 음성(TTS): Qwen3-TTS(gradio) → 실패하면 OpenAI TTS, 배속 조절.

service.py 에서 옮겨 옴. service 는 이 이름들을 그대로 다시 내보냄 (예전 import 그대로 동작)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
from openai import OpenAI

from app.core.paths import find_repo_root
from app.core.settings import AppSettings
from app.production.project_settings import read_production_settings
from app.production.constants import SPEED_RATE


def _upload_file_to_gradio(base_url: str, file_path: Path) -> dict:
    url = f"{base_url.rstrip('/')}/gradio_api/upload"
    try:
        with open(file_path, "rb") as f:
            files = {"files": (file_path.name, f, "audio/mpeg")}
            response = httpx.post(url, files=files, timeout=60.0)
    except (httpx.ConnectError, httpx.NetworkError) as err:
        raise RuntimeError(
            f"로컬 TTS 서버({base_url})에 연결할 수 없습니다. Qwen3-TTS 로컬 서버가 켜져 있는지 확인해주세요."
        ) from err
    except httpx.TimeoutException as err:
        raise RuntimeError(
            f"로컬 TTS 서버({base_url}) 응답 시간이 초과되었습니다 (60초)."
        ) from err

    if response.status_code == 200:
        result = response.json()
        path = result[0]
        return {"path": path, "meta": {"_type": "gradio.FileData"}}
    raise RuntimeError(f"Gradio 파일 업로드 실패 ({response.status_code}): {response.text}")


def _call_gradio_api(base_url: str, api_name: str, data: list) -> str:
    url = f"{base_url.rstrip('/')}/gradio_api/call{api_name}"
    try:
        response = httpx.post(url, json={"data": data}, timeout=30.0)
    except (httpx.ConnectError, httpx.NetworkError) as err:
        raise RuntimeError(
            f"로컬 TTS 서버({base_url})에 연결할 수 없습니다. Qwen3-TTS 로컬 서버가 켜져 있는지 확인해주세요."
        ) from err
    except httpx.TimeoutException as err:
        raise RuntimeError(
            f"로컬 TTS 서버({base_url}) 응답 시간이 초과되었습니다 (30초)."
        ) from err

    if response.status_code == 200:
        return response.json()["event_id"]
    raise RuntimeError(f"Gradio API 호출 실패 ({api_name}): {response.text}")


def _get_gradio_result(base_url: str, api_name: str, event_id: str, timeout: float = 600.0) -> Any:
    url = f"{base_url.rstrip('/')}/gradio_api/call{api_name}/{event_id}"
    try:
        with httpx.stream("GET", url, timeout=httpx.Timeout(timeout, connect=30.0)) as response:
            current_event = None
            for line in response.iter_lines():
                if line:
                    line_str = line.strip()
                    if line_str.startswith("event:"):
                        current_event = line_str[6:].strip()
                    elif line_str.startswith("data:"):
                        data_str = line_str[5:].strip()
                        if current_event == "complete":
                            return json.loads(data_str)
                        if current_event == "error":
                            raise RuntimeError(f"Gradio API 에러: {data_str}")
    except (httpx.ConnectError, httpx.NetworkError) as err:
        raise RuntimeError(
            f"로컬 TTS 서버({base_url})와 통신 중 연결이 끊어졌습니다."
        ) from err
    except httpx.TimeoutException as err:
        raise RuntimeError(
            f"로컬 TTS 음성 생성 시간이 초과되었습니다 ({timeout}초)."
        ) from err
    raise RuntimeError("Gradio 결과를 찾지 못했습니다.")


def _atempo_chain(rate: float) -> str:
    """atempo 는 한 번에 0.5~2.0배만 되는 FFmpeg 도 있어서 2배 넘으면 나눠서 이어 붙임 (예: 3.0 = 2.0 × 1.5)."""
    rate = max(0.5, min(4.0, float(rate)))
    parts: list[str] = []
    while rate > 2.0 + 1e-9:
        parts.append("atempo=2.0")
        rate /= 2.0
    parts.append(f"atempo={rate:.4f}")
    return ",".join(parts)


def _change_audio_speed(input_file: Path, output_file: Path, rate: float = SPEED_RATE) -> None:
    cmd = [
        "ffmpeg", "-i", str(input_file),
        "-filter:a", _atempo_chain(rate),
        "-ar", "44100",
        str(output_file),
        "-y",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg 배속 변환 실패: {res.stderr}")


def _generate_openai_tts_fallback(script_text: str, output_raw_path: Path, settings: AppSettings) -> None:
    if not settings.openai_api_key:
        raise RuntimeError("OpenAI API Key가 설정되어 있지 않아 TTS 폴백을 사용할 수 없습니다.")
    client = OpenAI(api_key=settings.openai_api_key)
    response = client.audio.speech.create(
        model="tts-1-hd",
        voice="onyx",
        input=script_text,
        response_format="wav",
    )
    output_raw_path.write_bytes(response.content)


def generate_tts_for_project(project_dir: Path, settings: AppSettings) -> Path:
    final_script_path = project_dir / "final_script.md"
    if not final_script_path.exists():
        raise FileNotFoundError("final_script.md가 존재하지 않습니다. 먼저 대본을 확정해주세요.")

    script_text = final_script_path.read_text(encoding="utf-8").strip()
    if not script_text:
        raise ValueError("final_script.md 대본 내용이 비어 있습니다.")

    # 🎬 씬 구조 대본이면 씬 단위로 음성을 만들고 타임라인을 구성 (나레이션만 낭독)
    from app.production.structured_scenes import generate_structured_tts, uses_scene_voices

    if uses_scene_voices(project_dir):
        return generate_structured_tts(project_dir, settings)

    temp_wav = project_dir / "temp_tts_raw.wav"
    used_fallback = False

    try:
        repo_root = find_repo_root()
        ref_voice_path = Path(settings.reference_voice_path)
        if not ref_voice_path.is_absolute():
            ref_voice_path = repo_root / ref_voice_path
        if not ref_voice_path.exists():
            raise FileNotFoundError(f"레퍼런스 음성 파일을 찾을 수 없습니다: {ref_voice_path}")

        base_url = settings.qwen3_tts_base_url
        ref_file_info = _upload_file_to_gradio(base_url, ref_voice_path)

        # settings.reference_voice_text가 비어 있을 때만 transcribe_audio 호출 (불필요한 큐 지연/먹통 방지)
        ref_text = (settings.reference_voice_text or "").strip()
        if not ref_text:
            try:
                transcribe_event_id = _call_gradio_api(base_url, "/transcribe_audio", [ref_file_info])
                transcribe_res = _get_gradio_result(base_url, "/transcribe_audio", transcribe_event_id, timeout=20.0)
                if transcribe_res and isinstance(transcribe_res, list) and transcribe_res[0]:
                    ref_text = str(transcribe_res[0]).strip()
            except Exception:
                pass

        clone_data = [
            ref_file_info,
            ref_text,
            script_text,
            "Korean",
            False,
            "1.7B",
            200,
            0.0,
            -1,
        ]

        event_id = _call_gradio_api(base_url, "/generate_voice_clone", clone_data)
        result_data = _get_gradio_result(base_url, "/generate_voice_clone", event_id, timeout=90.0)

        audio_file_info = result_data[0]
        if not audio_file_info:
            raise RuntimeError("TTS 음성 생성 응답에 파일 정보가 없습니다.")

        remote_path = audio_file_info.get("path")
        audio_download_url = f"{base_url.rstrip('/')}/gradio_api/file={remote_path}"

        r = httpx.get(audio_download_url, timeout=60.0)
        if r.status_code != 200:
            raise RuntimeError(f"생성된 음성 다운로드 실패 ({r.status_code})")
        temp_wav.write_bytes(r.content)
    except Exception:
        # 로컬 Qwen3-TTS 서버가 꺼져 있거나 응답 지연/오류 발생 시 OpenAI 고품질 TTS(tts-1-hd)로 즉시 자동 폴백
        _generate_openai_tts_fallback(script_text, temp_wav, settings)
        used_fallback = True

    from app.production.project_settings import tts_audio_write_path

    final_wav = tts_audio_write_path(project_dir)
    try:
        from app.production.project_settings import read_production_settings

        _speed = float(read_production_settings(project_dir).get("tts_speed") or SPEED_RATE)
        _change_audio_speed(temp_wav, final_wav, rate=_speed)
    finally:
        if temp_wav.exists():
            temp_wav.unlink()

    return final_wav
