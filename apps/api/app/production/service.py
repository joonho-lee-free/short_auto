from __future__ import annotations

import base64
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import httpx
from openai import OpenAI

from app.core.paths import find_repo_root
from app.core.settings import AppSettings
from app.production.placement import NO_SQUARE_VIDEO_MODELS, is_square, square_prompt, square_top
from app.production.project_settings import (
    image_extra_prompt,
    video_extra_prompt,
    with_global_prompt,
    aspect_phrase,
    get_aspect_ratio,
    get_frame_size,
    get_image_aspect,
    read_production_settings,
    write_production_settings,
)
from app.production.models import (
    ConceptKit,
    ContinuityState,
    ProductionState,
    SceneItem,
    SceneTextBlock,
    VideoSceneItem,
)

TTS_AUDIO_FILENAME = "output_1.2x.wav"
RAW_STT_FILENAME = "raw_stt.json"
SCENE_DATA_FILENAME = "scene_data.json"
CONCEPT_KIT_FILENAME = "concept_kit.json"
VIDEO_SCENES_FILENAME = "video_scenes.json"
CHARACTER_REF_FILENAME = "character_ref.png"
CHARACTER_META_FILENAME = "character_meta.json"
SCENES_DIR_NAME = "scenes"
FPS = 30
SPEED_RATE = 1.4

SCENE_TRANSITION_KEYWORDS = [
    "하지만", "결론은", "근데", "자 ", "그럼", "여기서부터", 
    "만약", "마지막으로", "첫 번째", "두 번째", "진짜 무서운 건",
    "놀라운 건", "단순히", "그럼 AI", "그럼 에이아이"
]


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


def _get_audio_duration(file_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode == 0:
        try:
            return float(res.stdout.strip())
        except ValueError:
            return 0.0
    return 0.0


def _subtitle_style_for_state(style: dict) -> dict:
    """화면 미리보기가 실제 영상과 같은 줄 높이로 그리도록 폰트 줄 높이 비율을 함께 보냅니다."""
    try:
        from app.production.subtitle_style import font_line_ratio

        return {**style, "line_ratio": round(font_line_ratio(style.get("font", ""), bool(style.get("bold", True))), 3)}
    except Exception:
        return style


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


def _refine_stt_text_with_llm(
    client: OpenAI,
    segments: list[dict],
    script_text: str,
    model: str = "gpt-4o-mini",
) -> list[str]:
    stt_texts = [f"[{i}] {seg['text']}" for i, seg in enumerate(segments)]
    stt_combined = "\n".join(stt_texts)

    prompt = f"""
원본 대본을 참고하여 STT 결과를 유튜브 쇼츠 자막용으로 교정하세요.
1. 숫자/단위 교정 (예: 칠십 퍼센트 -> 70%, 십 미터 -> 10m)
2. 고유명사 및 영문 교정 (예: 에이아이 -> AI)
3. 추임새/문맥 표기는 대본에 있다면 최대한 자연스럽게 유지.
4. JSON 배열 ["텍스트0", "텍스트1", ...] 형식으로만 반환하세요.
5. 중요: 입력된 STT 결과의 개수({len(segments)}개)와 정확히 일치하는 개수의 배열을 반환하세요. 임의로 합치거나 생략하지 마세요.

[원본 대본]
{script_text}

[STT 결과]
{stt_combined}
"""
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
    )
    content = response.choices[0].message.content.strip()
    if content.startswith("```json"):
        content = content[7:-3].strip()
    elif content.startswith("```"):
        content = content[3:-3].strip()
    try:
        parsed = json.loads(content)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except Exception:
        pass
    return [seg["text"] for seg in segments]


def align_subtitles_and_scenes_for_project(project_dir: Path, settings: AppSettings) -> list[SceneItem]:
    from app.production.project_settings import tts_audio_path

    wav_path = tts_audio_path(project_dir)
    if not wav_path.exists():
        raise FileNotFoundError(f"{wav_path.name} 파일이 없습니다. 먼저 TTS 음성을 생성해주세요.")

    # 🎬 씬 구조 대본: 씬별 음성 길이로 이미 정확한 타임라인/자막이 있으므로 Whisper 정렬 생략
    from app.production.structured_scenes import rebuild_audio_timeline, uses_scene_voices

    if uses_scene_voices(project_dir):
        scene_data_path = project_dir / SCENE_DATA_FILENAME
        if not scene_data_path.exists():
            rebuild_audio_timeline(project_dir)
        raw = json.loads(scene_data_path.read_text(encoding="utf-8"))
        return [SceneItem.model_validate(item) for item in raw]

    final_script_path = project_dir / "final_script.md"
    script_text = final_script_path.read_text(encoding="utf-8") if final_script_path.exists() else ""

    client = OpenAI(api_key=settings.openai_api_key)

    # 1. Whisper STT 호출
    file_size = os.path.getsize(wav_path)
    temp_mp3 = None
    target_path = wav_path
    if file_size > 25 * 1024 * 1024:
        temp_mp3 = project_dir / "temp_whisper_input.mp3"
        cmd = ["ffmpeg", "-i", str(wav_path), "-b:a", "128k", str(temp_mp3), "-y"]
        subprocess.run(cmd, capture_output=True, check=True)
        target_path = temp_mp3

    try:
        with open(target_path, "rb") as audio_file:
            transcript = client.audio.transcriptions.create(
                file=audio_file,
                model=settings.openai_transcription_model or "whisper-1",
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
        raw_segments = getattr(transcript, "segments", []) or []
    finally:
        if temp_mp3 and temp_mp3.exists():
            temp_mp3.unlink()

    # 무효 세그먼트 필터링
    valid_segments = []
    for s in raw_segments:
        text = s.get("text", "") if isinstance(s, dict) else getattr(s, "text", "")
        start = s.get("start", 0.0) if isinstance(s, dict) else getattr(s, "start", 0.0)
        end = s.get("end", 0.0) if isinstance(s, dict) else getattr(s, "end", 0.0)
        cleaned = re.sub(r"[^\w\d가-힣a-zA-Z0-9]", "", text)
        if cleaned:
            valid_segments.append({"text": text.strip(), "start": float(start), "end": float(end)})

    if not valid_segments:
        raise ValueError("STT에서 인식된 음성 세그먼트가 없습니다.")

    # raw_stt.json 저장
    raw_stt_path = project_dir / RAW_STT_FILENAME
    raw_stt_path.write_text(json.dumps(valid_segments, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. LLM 대본 대조 교정
    llm_model = "gpt-4o-mini" if "mini" in settings.openai_analysis_model else settings.openai_analysis_model
    refined_texts = _refine_stt_text_with_llm(client, valid_segments, script_text, model=llm_model)

    # 3. 씬 분할 및 scene_data.json 생성
    scenes: list[SceneItem] = []
    current_blocks: list[SceneTextBlock] = []
    scene_id = 1

    for i, seg in enumerate(valid_segments):
        text = refined_texts[i] if i < len(refined_texts) else seg["text"]
        start = round(seg["start"], 2)
        end = round(seg["end"], 2)
        split = len(current_blocks) >= 5 or any(text.startswith(kw) for kw in SCENE_TRANSITION_KEYWORDS)

        if split and current_blocks:
            sc_start = current_blocks[0].start
            sc_end = current_blocks[-1].end
            scenes.append(
                SceneItem(
                    scene_id=scene_id,
                    start=sc_start,
                    end=sc_end,
                    duration_frames=int((sc_end - sc_start) * FPS),
                    text_blocks=current_blocks,
                )
            )
            scene_id += 1
            current_blocks = []

        current_blocks.append(SceneTextBlock(text=text, start=start, end=end))

    if current_blocks:
        sc_start = current_blocks[0].start
        sc_end = current_blocks[-1].end
        scenes.append(
            SceneItem(
                scene_id=scene_id,
                start=sc_start,
                end=sc_end,
                duration_frames=int((sc_end - sc_start) * FPS),
                text_blocks=current_blocks,
            )
        )

    # scene_data.json 저장
    scene_data_path = project_dir / SCENE_DATA_FILENAME
    scene_data_path.write_text(
        json.dumps([s.model_dump() for s in scenes], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return scenes


def split_script_into_meaningful_scenes(text: str, max_len: int = 40) -> list[str]:
    """
    쇼츠 대본을 4~6초 씬 분할에 적합한 의미 있는 단위(문장 및 긴 복합문의 절)로 분할합니다.
    - 마침표, 물음표, 느낌표, 줄바꿈으로 1차 분할
    - 길이가 40자 이상이거나 긴 복합문인 경우, 쉼표(,) 및 연결 어미(~는데, ~했고, ~지만, ~으며, ~거나 등)를
      기준으로 시각화 가능한 의미 단위(절)로 안전하게 분할합니다.
    """
    raw_sentences = [s.strip() for s in re.split(r"(?<=[.?!])\s+|\n+", text) if s.strip()]
    refined: list[str] = []

    # 절 분할 패턴 (연결 어미 + 쉼표)
    clause_pattern = re.compile(
        r"((?:[가-힣a-zA-Z0-9]+(?:는데|은데|지만|었지만|았지만|였지만|었고|았고|였고|했고|되고|하고|이고|받고|주며|하며|이며|으며|면서|으면서|했으나|되나|으나|거나|고)),\s*)"
    )

    for s in raw_sentences:
        if len(s) <= max_len:
            refined.append(s)
            continue

        parts = clause_pattern.split(s)
        sub_clauses: list[str] = []
        curr = ""
        for p in parts:
            if not p:
                continue
            curr += p
            if clause_pattern.match(p) and len(curr) >= 15:
                sub_clauses.append(curr.strip())
                curr = ""
        if curr.strip():
            sub_clauses.append(curr.strip())

        if len(sub_clauses) > 1:
            refined.extend(sub_clauses)
        else:
            # 패턴 매칭이 안 된 긴 문장의 경우 단순 쉼표 분할 시도
            comma_parts = [c.strip() + "," for c in s.split(",") if c.strip()]
            if len(comma_parts) > 1 and all(len(c) >= 10 for c in comma_parts):
                comma_parts[-1] = comma_parts[-1].rstrip(",")
                refined.extend(comma_parts)
            else:
                refined.append(s)

    return refined


def calibrate_scenes_with_stt(
    video_scenes: list[VideoSceneItem],
    stt_segments: list[dict],
    total_audio_duration: float,
) -> list[VideoSceneItem]:
    """
    LLM이 추정한 씬 시작/종료 시간을 실제 Whisper STT 오디오 타임코드와 100% 매칭하여
    나레이션 발화 시간과 비디오 씬 전환 시간을 오차 없이 동기화(Calibration)합니다.
    """
    if not video_scenes or not stt_segments or total_audio_duration <= 0.1:
        return video_scenes

    def clean(t: str) -> str:
        return re.sub(r"[^가-힣a-zA-Z0-9]", "", t)

    # 1. STT 문자별 정밀 타임코드 맵 생성
    char_times: list[tuple[str, float, float]] = []
    full_stt_clean = ""
    for seg in stt_segments:
        txt = clean(seg.get("text", ""))
        seg_start = float(seg.get("start", 0.0))
        seg_end = float(seg.get("end", seg_start))
        seg_dur = max(0.01, seg_end - seg_start)
        n_chars = max(1, len(txt))
        for idx, c in enumerate(txt):
            c_start = seg_start + (seg_dur * idx / n_chars)
            c_end = seg_start + (seg_dur * (idx + 1) / n_chars)
            char_times.append((c, c_start, c_end))
            full_stt_clean += c

    if not full_stt_clean:
        return video_scenes

    # 2. 각 씬의 나레이션과 STT 텍스트 매칭
    calibrated: list[VideoSceneItem] = []
    cur_pos = 0
    prev_end = 0.0

    for i, sc in enumerate(video_scenes):
        narr = clean(sc.narration)
        search_snippet = narr[:15] if len(narr) >= 15 else narr
        match_pos = full_stt_clean.find(search_snippet, cur_pos)
        if match_pos == -1:
            match_pos = cur_pos

        end_pos = min(len(char_times), match_pos + len(narr))
        if end_pos <= match_pos:
            end_pos = min(len(char_times), match_pos + 1)

        if i == 0:
            sc_start = 0.0
        else:
            sc_start = char_times[match_pos][1] if match_pos < len(char_times) else prev_end
            sc_start = max(sc_start, prev_end)

        if i == len(video_scenes) - 1:
            sc_end = total_audio_duration
        else:
            idx = min(len(char_times) - 1, max(0, end_pos - 1))
            sc_end = char_times[idx][2]
            sc_end = min(total_audio_duration, max(sc_end, sc_start + 1.0))

        sc_start = round(sc_start, 2)
        sc_end = round(sc_end, 2)
        if sc_end <= sc_start:
            sc_end = round(sc_start + 2.0, 2)

        target_dur = round(sc_end - sc_start, 2)
        prev_end = sc_end
        cur_pos = end_pos

        updated_item = sc.model_copy(
            update={
                "start": sc_start,
                "end": sc_end,
                "target_duration": target_dur,
                "duration_frames": int(target_dur * FPS),
            }
        )
        calibrated.append(updated_item)

    return calibrated


def generate_concept_kit_and_video_scenes(
    project_dir: Path,
    settings: AppSettings,
) -> tuple[ConceptKit, list[VideoSceneItem]]:
    final_script_path = project_dir / "final_script.md"
    script_text = final_script_path.read_text(encoding="utf-8").strip() if final_script_path.exists() else ""
    if not script_text:
        raise ValueError("final_script.md 대본 내용이 없습니다.")

    # 🎬 씬 구조 대본이면 대본의 씬 구성을 그대로 씬 카드로 사용
    from app.production.structured_scenes import (
        build_video_scenes_from_structured_script,
        is_structured_project,
    )

    if is_structured_project(project_dir):
        built = build_video_scenes_from_structured_script(project_dir, settings)
        # 🛍️ 쇼핑 기획에서 온 대본이면 원본 대표 장면·컷 영상·원문/번역·배경·강조 문구를 씬에 붙임
        try:
            from app.shopping.studio_export import attach_shop_meta

            if attach_shop_meta(project_dir):
                built = json.loads((project_dir / VIDEO_SCENES_FILENAME).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 — 붙이기 실패해도 씬 카드는 만들어짐
            print(f"[shop meta] 원본 컷 정보 붙이기 생략: {exc}")
        kit = ConceptKit.model_validate(
            json.loads((project_dir / CONCEPT_KIT_FILENAME).read_text(encoding="utf-8"))
        )
        return kit, [VideoSceneItem.model_validate(sc) for sc in built]

    from app.production.project_settings import tts_audio_path

    wav_path = tts_audio_path(project_dir)
    duration = _get_audio_duration(wav_path) if wav_path.exists() else 30.0
    if duration <= 0:
        duration = 30.0

    raw_stt_path = project_dir / RAW_STT_FILENAME
    stt_segments = []
    if raw_stt_path.exists():
        try:
            stt_segments = json.loads(raw_stt_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    stt_context = json.dumps(stt_segments, ensure_ascii=False) if stt_segments else "[]"

    # 대본 문장 및 의미 있는 절(Clause) 분할 및 번호 매기기 (쇼츠 씬 템포에 맞춰 너무 긴 문장은 의미 단위로 자동 분할)
    sentences = split_script_into_meaningful_scenes(script_text, max_len=40)
    sentence_count = len(sentences)
    numbered_sentences = "\n".join([f"{i+1}. {s}" for i, s in enumerate(sentences)])

    client = OpenAI(api_key=settings.openai_api_key)
    prompt = f"""
당신은 세계 최고의 AI 쇼츠 영상 디렉터이자 일본 빈티지 애니메이션(80~90년대 레트로 셀 애니메이션) 비주얼 마스터입니다.
주어진 쇼츠 대본과 STT 타임스탬프를 바탕으로:
1. 'Japanese vintage retro anime style (80s/90s cel animation), vertical 9:16 portrait' 스타일의 비주얼 컨셉 키트(`concept_kit`)를 설계하세요.
2. 전체 영상 오디오 길이(총 {duration:.1f}초)와 대본에서 분할된 총 {sentence_count}개의 의미 단위 구절 목록에 맞추어,
   **단 하나의 구절도 누락하거나 임의로 묶지 않고 1:1로 정확히 {sentence_count}개의 연속적인 비디오 씬(Scene 1 ~ Scene {sentence_count})을 설계**하세요.
   쇼츠 대본 길이에 따라 씬 개수는 자유롭고 유연하게 확장/축소되며(현재 대본 기준: 총 {sentence_count}개 씬),
   **"이전 씬의 마지막 프레임과 다음 씬의 시작 프레임이 완벽히 이어지는 원테이크 연속성(One-take Continuity)"**을 설계하세요.

======================================================================
[🚨 최우선 절대 규칙: 1구절 = 1씬 1:1 완벽 매칭 (Zero Omission & No Merge)]
======================================================================
- **1. 분할된 의미 단위 1개당 1개의 씬 (정확히 {sentence_count}개 씬 생성 - 엄수!)**:
  * 아래 [대본 완결 문장/의미 단위 목록]의 1번부터 {sentence_count}번까지의 각 구절이 정확히 Scene 1부터 Scene {sentence_count}에 1:1로 대응되어야 합니다.
  * 절대로 2개 이상의 구절을 하나의 씬으로 묶거나 합치지 마세요! (쇼츠 영상 템포와 3~5초 비디오 AI 규격을 위해 1구절당 1씬 원칙 엄수)
  * 각 씬의 `narration`은 반드시 아래 목록의 해당 번호 구절 그대로 100% 동일하게 입력해야 합니다 (절대 영어 번역 금지, 요약 금지).
    - Scene 1의 `narration`: 1번 구절
    - Scene 2의 `narration`: 2번 구절
    ...
    - Scene {sentence_count}의 `narration`: {sentence_count}번 구절
  * 결과 비디오 씬 목록(`video_scenes`)의 원소 개수는 정확히 {sentence_count}개여야 합니다.
- **2. 타임라인 및 시간 연속성 배분**:
  * Scene 1의 `start`는 0.0초이며, 마지막 Scene {sentence_count}의 `end`는 전체 오디오 길이인 {duration:.1f}초여야 합니다.
  * 각 씬의 `end`와 다음 씬의 `start`는 시간 간극 없이 정확히 이어져야 합니다.
  * STT 세그먼트 타임코드를 참고하여 각 씬의 문장이 실제 오디오에서 재생되는 시간에 맞추어 `start`와 `end`를 결정하세요.

======================================================================
[규칙 1: 이미지 프롬프트 (start_image_prompt) 강화 가이드라인]
======================================================================
- **1. 주연 캐릭터 및 피사체 고정 락 (Hero Character Lock - 절대 필수)**:
  - 대본의 내용과 주제에 가장 잘 부합하는 핵심 주인공 캐릭터를 1개 정의하세요.
  - 해당 캐릭터의 고유 외형과 비주얼 특징을 정하고, 모든 씬 프롬프트에 100% 동일하게 일관되게 명시하세요.
  - 절대로 대본 주제와 상관없는 엉뚱한 캐릭터를 임의로 넣지 마세요.
- **2. 나레이션 직결 시각화 원칙 (Narration-Driven Visual Metaphor - 핵심)**:
  - 각 씬의 이미지는 해당 씬의 나레이션 핵심 내용과 사실/지식을 시청자가 1초 만에 직관적으로 이해할 수 있는 **상황 극화 및 시각적 은유**가 화면 중심에 반드시 존재해야 합니다!
- **3. 무대/배경 연속성 락 (Stage & Setting Continuity)**:
  - 대본 주제에 맞는 세계관과 배경 공간을 설정하고, 이어지는 씬들 간에 공간적 일관성을 유지하세요.
- **4. 일본 빈티지 스타일 애니메이션 질감 및 디테일 (Japanese Vintage Anime Style)**:
  - 모든 프롬프트에 일본 빈티지 애니메이션(80s/90s 레트로 셀 애니메이션) 디테일을 반드시 포함하세요:
    `Japanese vintage retro anime style, 1980s-1990s hand-drawn cel animation aesthetic, nostalgic warm film grain, detailed hand-painted watercolor anime background, expressive retro anime linework, soft cel shading`.
- **5. 조명과 색감 (Vintage Anime Lighting & Atmosphere)**:
  - 감성적이고 깊이 있는 레트로 애니메이션 조명과 색감 (`warm nostalgic lighting, dramatic vintage anime shadows, soft halation glow, rich retro color palette`).
- **6. 텍스트 완전 배제 (Strict Negative Constraint)**:
  - 이미지 내에 어떠한 글자, 숫자, 기호, 자막, 워터마크도 절대 나타나선 안 됩니다:
    `Strictly NO text, NO letters, NO numbers, NO labels, NO typography, NO watermark, clean vintage anime visual`.
- **7. 포맷**: 반드시 **9:16 세로형 화면(`vertical 9:16 portrait aspect ratio`)**의 영문 프롬프트로 작성하세요.

======================================================================
[규칙 2: 영상 프롬프트 (video_prompt) 연속성 극대화 가이드라인]
======================================================================
- **반드시 다음 [3단계 시퀀스 공식]을 하나의 매끄러운 영문 문단으로 작성하세요**:
  1) **[Starting Visual Anchor]**: 현재 씬의 시작 이미지 구도와 피사체 초기 상태에서 출발 명시.
  2) **[Dynamic Continuous Motion & Camera Trajectory]**: 단일 샷(Single-take)의 끊김 없는 부드러운 카메라 이동과 일본 빈티지 2D 셀 애니메이션 움직임 명시.
  3) **[Ending Visual Anchor & Handoff Target]**: 영상이 끝나는 지점의 구도와 포커스를 명확히 하여 다음 씬의 시작 이미지와 완벽히 맞아떨어지도록 인계 명시 (Smooth 2D vintage anime animation, no jump cuts).

======================================================================
[규칙 3: continuity 필드]
======================================================================
- `camera`: 시작부터 종료까지의 정밀한 카메라 동선
- `subject_state`: 피사체의 상태 변화
- `lighting`: 일관된 조명 설정
- `handoff_description`: 이전 씬의 마지막 프레임과 다음 씬의 시작 이미지가 어떻게 연결되는지 한 줄 기술

[대본 완결 문장/의미 단위 목록 - 총 {sentence_count}개 (1번부터 {sentence_count}번까지 빠짐없이 씬들에 배분할 것)]
{numbered_sentences}

[STT 세그먼트 타임코드]
{stt_context}

[중요 지침]
- 반드시 아래 JSON 구조 규격에 맞추어, **위 1번부터 {sentence_count}번까지의 대본 문장 전체를 단 한 문장도 누락 없이 100% 커버하는 비디오 씬 목록(`video_scenes`)을 생성**하세요.
- **핵심 언어 규칙**:
  1. `start_image_prompt`, `video_prompt`, `continuity`는 영문(English)으로 작성하세요.
  2. **`narration` 필드는 절대로 영어로 번역하지 마세요! 반드시 위 [대본 완결 문장/의미 단위 목록]에 적힌 해당 문장 그대로를 100% 동일하게 입력해야 합니다.**

반드시 다음 pure JSON 구조로만 반환하세요 (pure JSON, no markdown backticks):
{{
  "concept_kit": {{
    "visual_style": "Japanese vintage retro anime style (1980s-1990s hand-drawn cel animation), vertical 9:16 portrait, nostalgic film grain, hand-painted background, soft cel shading",
    "color_and_lighting": "Warm nostalgic vintage anime lighting, soft halation glow, expressive retro color palette, deep atmospheric shadows",
    "core_objects": ["대본의 핵심 오브젝트 1 (영문)", "대본의 핵심 오브젝트 2 (영문)", "주인공 캐릭터 (영문)", "핵심 배경 요소 (영문)"],
    "camera_composition": "Vertical 9:16 portrait framing, cinematic retro anime camera angles and dynamic framing",
    "continuity_rules": [
      "Camera motions smoothly guide the visual narrative through single-take transitions.",
      "The final frame object and camera angle of the previous scene seamlessly become the starting visual anchor of the next scene."
    ]
  }},
  "video_scenes": [
    {{
      "scene_id": 1,
      "target_duration": 5.5,
      "start": 0.0,
      "end": 5.5,
      "narration": "해당 씬에 해당하는 원본 한국어 대본 문장 그대로 (절대 영어 번역 금지)",
      "start_image_prompt": "Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic. [Scene 1의 대본 내용에 맞춘 정밀한 영문 이미지 프롬프트]. Hand-painted anime background, nostalgic warm film grain, soft cel shading, warm dramatic lighting, strictly NO text, NO letters.",
      "video_prompt": "Starting from the [Scene 1 시작 구도 영문], the camera performs a continuous smooth [카메라 모션 및 캐릭터 움직임 영문], finishing on [Scene 2로 이어지는 엔딩 구도 영문]. Smooth vintage 2D cel anime animation, no jump cuts.",
      "continuity": {{
        "camera": "Eye-level starting shot performing a smooth motion",
        "subject_state": "Initial state of the subject in Scene 1",
        "lighting": "Warm nostalgic vintage anime lighting with soft directional fill",
        "handoff_description": "Seamless transition description to Scene 2"
      }}
    }}
  ]
}}
"""
    model_name = "gpt-4o-mini" if "mini" in settings.openai_analysis_model else settings.openai_analysis_model
    response = client.chat.completions.create(
        model=model_name,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
    )
    content = response.choices[0].message.content.strip()
    if content.startswith("```json"):
        content = content[7:-3].strip()
    elif content.startswith("```"):
        content = content[3:-3].strip()

    data = json.loads(content)
    concept_kit = ConceptKit.model_validate(data["concept_kit"])
    raw_video_scenes: list[VideoSceneItem] = []
    for item in data.get("video_scenes", []):
        sc_start = float(item.get("start", 0.0))
        sc_end = float(item.get("end", sc_start + float(item.get("target_duration", 5.0))))
        dur_frames = int((sc_end - sc_start) * FPS)
        vs = VideoSceneItem(
            scene_id=int(item["scene_id"]),
            target_duration=round(sc_end - sc_start, 2),
            start=round(sc_start, 2),
            end=round(sc_end, 2),
            duration_frames=dur_frames,
            narration=item.get("narration", ""),
            start_image_prompt=item.get("start_image_prompt", ""),
            video_prompt=item.get("video_prompt", ""),
            continuity=ContinuityState.model_validate(item.get("continuity", {})),
            is_locked=bool(item.get("is_locked", False)),
        )
        raw_video_scenes.append(vs)

    # 🎯 핵심: LLM의 부정확한 가짜 타임코드를 실제 Whisper STT 타임코드에 100% 동기화 보정!
    video_scenes = calibrate_scenes_with_stt(raw_video_scenes, stt_segments, duration)

    # 파일 저장
    (project_dir / CONCEPT_KIT_FILENAME).write_text(
        json.dumps(concept_kit.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    (project_dir / VIDEO_SCENES_FILENAME).write_text(
        json.dumps([vs.model_dump() for vs in video_scenes], ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    return concept_kit, video_scenes


def _generate_fallback_clay_image(target_path: Path, scene_id: int, prompt_summary: str, is_final: bool = False) -> None:
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (576, 1024), color=(15, 23, 42))
        draw = ImageDraw.Draw(img)
        colors = [
            (37, 99, 235), (16, 185, 129), (245, 158, 11),
            (14, 165, 233), (139, 92, 246), (236, 72, 153)
        ]
        accent = colors[(scene_id - 1) % len(colors)]
        draw.rounded_rectangle([30, 40, 546, 984], radius=24, fill=(26, 32, 44), outline=accent, width=4)

        # 상단 배지
        badge_text = f"SCENE {scene_id} " + ("FINAL FRAME" if is_final else "START IMAGE")
        draw.rounded_rectangle([60, 70, 516, 130], radius=12, fill=accent)
        draw.text((288, 100), badge_text, anchor="mm", fill=(255, 255, 255))

        # 일러스트 원
        draw.ellipse([148, 180, 428, 460], fill=(30, 41, 59), outline=accent, width=3)
        draw.ellipse([218, 250, 358, 390], fill=accent)
        draw.text((288, 320), "ANIME", anchor="mm", fill=(255, 255, 255))

        # 나레이션 및 프롬프트 요약
        draw.text((288, 520), "VINTAGE ANIME 9:16", anchor="mm", fill=accent)
        draw.rounded_rectangle([60, 570, 516, 880], radius=12, fill=(15, 23, 42), outline=(51, 65, 85), width=2)

        lines = [
            f"Scene {scene_id} Continuity State",
            "----------------------------",
            prompt_summary[:100],
        ]
        y = 610
        for line in lines:
            draw.text((80, y), line[:38], fill=(226, 232, 240))
            y += 35

        target_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(target_path, "PNG")
    except Exception:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


import shutil

MODEL_ALIAS_MAP = {
    "grok_imagine_1_5_lite": "grok_video_v15_lite",
    "grok_imagine1_5_lite": "grok_video_v15_lite",
    "grok_1_5_lite": "grok_video_v15_lite",
    "grok_video_v15": "grok_video_v15_lite",
    "minimax": "minimax_h3",
    "minimax_h3_lite": "minimax_h3",
    "gpt_image_2": "gpt_image_2_6",
}


def _resolve_higgsfield_bin() -> str:
    # 1. Windows npm global 패키지 내부의 네이티브 Go 바이너리(hf.exe) 최우선 탐색 (cmd.exe 이스케이프/FileNotFoundError 완전 방지)
    appdata = os.environ.get("APPDATA", "")
    candidates: list[Path] = []
    if appdata:
        candidates.append(Path(appdata) / "npm" / "node_modules" / "@higgsfield" / "cli" / "vendor" / "hf.exe")
    candidates.append(
        Path.home() / "AppData" / "Roaming" / "npm" / "node_modules" / "@higgsfield" / "cli" / "vendor" / "hf.exe"
    )
    candidates.append(Path.home() / ".local" / "bin" / "higgsfield.exe")
    candidates.append(Path.home() / ".local" / "bin" / "hf.exe")
    for cand in candidates:
        if cand.exists():
            return str(cand)

    # 2. PATH에서 shutil.which로 탐색 (.cmd, .exe 모두 포함)
    which_hf = shutil.which("higgsfield") or shutil.which("hf")
    if which_hf:
        return which_hf

    return "higgsfield"


def _extract_url_from_higgsfield_output(stdout_text: str) -> str:
    text = (stdout_text or "").strip()
    if not text:
        raise RuntimeError("Higgsfield CLI 출력이 비어 있습니다.")

    def _find_url_in_obj(obj: Any) -> str | None:
        if isinstance(obj, str):
            s = obj.strip()
            if s.startswith("http://") or s.startswith("https://"):
                return s
            return None
        if isinstance(obj, dict):
            # 우선순위 키 확인
            for k in ("result_url", "output_url", "url", "media_url", "image_url", "video_url", "download_url"):
                val = obj.get(k)
                if isinstance(val, str) and (val.startswith("http://") or val.startswith("https://")):
                    return val
            for k in ("results", "output", "outputs", "artifacts", "data", "items", "job"):
                if k in obj:
                    found = _find_url_in_obj(obj[k])
                    if found:
                        return found
            for v in obj.values():
                found = _find_url_in_obj(v)
                if found:
                    return found
        elif isinstance(obj, list):
            for elem in obj:
                found = _find_url_in_obj(elem)
                if found:
                    return found
        return None

    try:
        parsed = json.loads(text)
        url = _find_url_in_obj(parsed)
        if url:
            return url
    except Exception:
        pass

    urls = re.findall(r'https?://[^\s"\'<>\]\}]+', text)
    if urls:
        return urls[-1]

    raise RuntimeError(f"Higgsfield 결과 URL을 찾을 수 없습니다: {text[:500]}")


def _run_higgsfield_generate(
    job_type: str,
    prompt: str,
    aspect_ratio: str = "9:16",
    start_image: Path | None = None,
    end_image: Path | None = None,
    reference_images: list[Path] | None = None,
    duration: int | None = None,
    resolution: str = "1k",
    multi_shots: bool = False,
    timeout_minutes: int = 15,
    exact_duration: bool = False,
) -> str:
    """exact_duration=True: 요금표 길이로 맞추지 않고 요청 길이 그대로 (쇼핑 쇼츠 Kling 15초 등)."""
    resolved_job_type = MODEL_ALIAS_MAP.get(job_type, job_type)
    hf_bin = _resolve_higgsfield_bin()

    cmd = [
        hf_bin, "generate", "create", resolved_job_type,
        "--prompt", prompt,
        "--aspect-ratio", aspect_ratio,
        "--wait",
        "--json",
    ]
    # 모델별 해상도 파라미터 적용
    if any(k in resolved_job_type for k in ("nano_banana", "flux", "seedream", "gpt_image")):
        if resolution:
            cmd.extend(["--resolution", resolution])
        # 주인공 캐릭터 / 씬 예제 레퍼런스 이미지(--image) 전달
        if reference_images:
            for ref_img in reference_images:
                if ref_img and ref_img.exists():
                    cmd.extend(["--image", str(ref_img)])
    elif "minimax" in resolved_job_type:
        # MiniMax H3는 resolution '2K' 지원
        cmd.extend(["--resolution", "2K"])
    elif "grok" in resolved_job_type:
        # Grok Imagine 1.5 Lite는 720p/1080p 지원 (기본 720p)
        cmd.extend(["--resolution", "720p"])

    # 시작 이미지 (Start Frame)
    if start_image and start_image.exists():
        cmd.extend(["--start-image", str(start_image)])

    # 종료 이미지 (End Frame) - Seedance 2.0 / Kling 3.0 / Minimax H3 등 원테이크 보간 지원 모델
    if end_image and end_image.exists() and any(k in resolved_job_type for k in ("seedance", "kling", "minimax")):
        cmd.extend(["--end-image", str(end_image)])

    # 멀티샷 제약 방어 (Kling 3.0: multi_shots=true 시 multi_prompt 배열이 필수)
    # 단일 프롬프트 환경에서는 CLI 에러(Code 4) 방지를 위해 항상 false로 안전 처리
    if "kling" in resolved_job_type:
        cmd.extend(["--multi-shots", "false"])

    # 비디오 길이 파라미터: config/model_pricing.json의 모델별 생성 가능 길이 중 가장 가까운 값으로 맞춤
    # (요금표가 없으면 기존 규칙: Kling 5/10, Seedance·Minimax·Grok 5, Veo 4/6/8)
    if duration:
        try:
            from app.production.pricing import load_pricing, snap_duration

            _pricing_cfg = load_pricing(find_repo_root())
        except Exception:
            _pricing_cfg = None
            from app.production.pricing import snap_duration
        _dur = int(duration) if exact_duration else snap_duration(resolved_job_type, duration, _pricing_cfg)
        cmd.extend(["--duration", str(_dur)])

    # 🔒 크레딧 잠금 모델 (Veo 3.1 Lite = 10크레딧): 길이를 잠금 크레딧짜리로 강제, 넘으면 생성하지 않음
    try:
        from app.production.pricing import CREDIT_LOCKS, credits_for, load_pricing, locked_duration

        if resolved_job_type in CREDIT_LOCKS:
            _lock_cfg = load_pricing(find_repo_root())
            _lock_dur = locked_duration(resolved_job_type, _lock_cfg)  # 너무 비싸면 CreditLockError
            if "--duration" in cmd:
                cmd[cmd.index("--duration") + 1] = str(_lock_dur)
            else:
                cmd.extend(["--duration", str(_lock_dur)])
            _, _lock_credits = credits_for(resolved_job_type, _lock_dur, _lock_cfg)
            if _lock_credits is not None and _lock_credits > CREDIT_LOCKS[resolved_job_type]:
                raise RuntimeError(f"크레딧 잠금: {resolved_job_type}은 {CREDIT_LOCKS[resolved_job_type]:g}크레딧까지만 만들 수 있어요.")
    except ImportError:
        pass

    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_minutes * 60,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Higgsfield generate CLI 에러 ({res.returncode}): {res.stderr or res.stdout}")

    return _extract_url_from_higgsfield_output(res.stdout)


PRODUCT_REF_PREFIX = "prodref_"


def _product_ref_images(project_dir: Path, exclude: Path | None = None, limit: int = 3) -> list[Path]:
    """🛍️ 쇼핑 쇼츠에서 넘어온 프로젝트의 상품 사진 (scenes/prodref_*). ⭐ 고른 사진 먼저, 여러 칸 사진은 뺌."""
    d = project_dir / SCENES_DIR_NAME
    files = sorted(p for p in d.glob(f"{PRODUCT_REF_PREFIX}*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    if not files:
        return []
    starred: list[str] = []
    try:
        starred = json.loads((project_dir / "shopping_link.json").read_text(encoding="utf-8")).get("ref_images") or []
    except Exception:
        pass
    order = [p for n in starred for p in files if p.name == PRODUCT_REF_PREFIX + n] + [p for p in files if p.name[len(PRODUCT_REF_PREFIX):] not in starred]
    try:
        from app.shopping.collage import is_collage

        single = [p for p in order if not is_collage(p)]
        order = single or order
    except Exception:
        pass
    out = []
    for p in order:
        if exclude is not None and exclude.exists() and p.read_bytes()[:2048] == exclude.read_bytes()[:2048]:
            continue
        out.append(p)
    return out[:limit]


def generate_scene_image_for_project(
    project_dir: Path,
    scene_id: int,
    settings: AppSettings,
    model_name: str = "nano_banana_pro",
) -> Path:
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다. 먼저 비디오 씬을 생성해주세요.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    target_scene = None
    for sc in raw_scenes:
        if sc.get("scene_id") == scene_id:
            target_scene = sc
            break

    if not target_scene:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    aspect_ratio = get_image_aspect(project_dir, target_scene)
    prompt = target_scene.get("start_image_prompt", "")
    if not prompt:
        prompt = f"Japanese vintage retro anime style, {aspect_phrase(aspect_ratio)} scene {scene_id}, 1980s-1990s hand-drawn cel animation aesthetic"

    scenes_dir = project_dir / SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)
    start_image_path = scenes_dir / f"scene_{scene_id:02d}_start.png"
    final_frame_path = scenes_dir / f"scene_{scene_id:02d}_final.png"
    video_path = scenes_dir / f"scene_{scene_id:02d}_video.mp4"

    # 주인공 캐릭터 일관성 고정 (공통 주인공 character_ref.png 및 씬별 예제 scene_XX_ref.png 확인)
    ref_images: list[Path] = []
    global_char_ref = project_dir / CHARACTER_REF_FILENAME
    scene_char_ref = scenes_dir / f"scene_{scene_id:02d}_ref.png"
    use_protagonist = bool(target_scene.get("use_protagonist", True))
    # 🛍️ 쇼핑(벤치마킹) 씬: 참고 이미지 = 구도(원본 대표 장면) 또는 상품 사진 → 주인공 고정 대신 '구도 + 상품 모양'
    ref_role = target_scene.get("ref_role") if scene_char_ref.exists() else None
    shop_clause = ""
    if ref_role in ("composition", "product"):
        product_refs = _product_ref_images(project_dir, exclude=scene_char_ref)
        ref_images = [scene_char_ref] + product_refs
        bg = str(target_scene.get("background") or "").strip()
        if ref_role == "composition":
            shop_clause = (
                "Reference image 1 is a LAYOUT GUIDE ONLY: copy its camera angle, framing, product position, scale and hand position. "
                "Do NOT copy its room, furniture, props, people, hands, clothing, text, logos or the product shown in it — recreate the scene "
                "in a different Korean home with new lighting. "
                "Ignore any subtitles, captions, stickers or overlaid words in reference image 1 — never reproduce them. "
                + ("The product must look exactly like the product in the other reference images (shape, color, details). " if product_refs else "")
            )
        else:
            shop_clause = "The reference images show the product: keep its exact shape, color and details. "
        if bg:
            shop_clause += f"Background: {bg}. "
        shop_clause += ("ONE single continuous full-frame photo, one camera angle — NOT a collage, NO split screen, NO panels, NO grid. "
                        "No text, no captions, no logos, no watermarks. ")
        use_protagonist = False
    elif scene_char_ref.exists():
        ref_images.append(scene_char_ref)
    if global_char_ref.exists() and use_protagonist:
        ref_images.append(global_char_ref)

    char_meta_path = project_dir / CHARACTER_META_FILENAME
    char_desc = ""
    if char_meta_path.exists():
        try:
            char_meta = json.loads(char_meta_path.read_text(encoding="utf-8"))
            char_desc = str(char_meta.get("description", "")).strip()
        except Exception:
            char_desc = ""

    if not use_protagonist:
        char_desc = ""
    if shop_clause:
        prompt = f"{shop_clause}{prompt}"
    elif ref_images or char_desc:
        lock_clause = "Maintain 100% identical protagonist character identity, face, hairstyle, and outfit from the provided reference image"
        if char_desc:
            lock_clause += f" ({char_desc})"
        if lock_clause not in prompt:
            prompt = f"{lock_clause}. {prompt}"

    # 🎭 조연 캐릭터 일관성 고정: 이 씬에 등장하는 조연의 기준 이미지 + 외모 DNA
    try:
        from app.production.characters import supporting_lock_for_scene

        from app.production.characters import composition_clause

        sup_refs, sup_clause = supporting_lock_for_scene(project_dir, target_scene)
        ref_images.extend(sup_refs)
        if sup_clause and sup_clause not in prompt:
            prompt = f"{prompt.rstrip()} {sup_clause}."
        # 🎬 선택한 등장인물 조합에 맞춘 연출 (주인공 단독 / 함께 / 조연 중심)
        comp = composition_clause(project_dir, target_scene)
        if comp and comp not in prompt:
            prompt = f"{prompt.rstrip()} {comp}"
    except Exception as exc:
        print(f"[Supporting character lock] 생략: {exc}")

    # 📝 이미지 AI 전체 지시문 (제작 설정에서 입력)
    prompt = with_global_prompt(prompt, image_extra_prompt(read_production_settings(project_dir)))
    if aspect_ratio == "1:1":
        prompt = square_prompt(prompt)

    # 이미지를 새로 생성/수정하므로, 과거 생성되었던 구버전 비디오와 마지막 프레임은 깔끔히 초기화
    if final_frame_path.exists():
        try:
            final_frame_path.unlink()
        except Exception:
            pass
    if video_path.exists():
        try:
            video_path.unlink()
        except Exception:
            pass
    stale_preview = scenes_dir / f"scene_{scene_id:02d}_preview.mp4"
    if stale_preview.exists():
        try:
            stale_preview.unlink()
        except Exception:
            pass

    last_err: Exception | None = None

    # 1. 힉스필드 모델 시도 (nano_banana_pro, gpt_image_2, seedream_v5_pro, flux_3_image 등)
    if model_name != "dall-e-3":
        try:
            image_url = _run_higgsfield_generate(
                job_type=model_name or "nano_banana_pro",
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                reference_images=ref_images if ref_images else None,
                resolution="2k" if "gpt" in model_name or "seedream" in model_name else "1k",
            )
            resp = httpx.get(image_url, timeout=90.0, follow_redirects=True)
            if resp.status_code == 200 and len(resp.content) > 1000:
                start_image_path.write_bytes(resp.content)
                if shop_clause:
                    # 여러 칸(콜라주)으로 나오면 한 번 더 (영상도 칸으로 움직이는 걸 막음)
                    try:
                        from app.shopping.collage import is_collage

                        if is_collage(start_image_path):
                            image_url = _run_higgsfield_generate(
                                job_type=model_name or "nano_banana_pro",
                                prompt="IMPORTANT: the previous attempt came out as several stacked panels. Draw exactly ONE scene as ONE photo. " + prompt,
                                aspect_ratio=aspect_ratio, reference_images=ref_images,
                                resolution="2k" if "gpt" in model_name or "seedream" in model_name else "1k",
                            )
                            r2 = httpx.get(image_url, timeout=90.0, follow_redirects=True)
                            if r2.status_code == 200 and len(r2.content) > 1000:
                                start_image_path.write_bytes(r2.content)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[Collage check] 생략: {exc}")
                try:  # 💳 씬 그림도 크레딧 기록 (Nano Banana Pro 1k = 2, 다른 모델은 금액 모름 → +?)
                    from app.production.pricing import record_usage_credits

                    record_usage_credits(project_dir, scene_id, model_name or "nano_banana_pro", 0,
                                         2.0 if (model_name or "nano_banana_pro") == "nano_banana_pro" else None)
                except Exception as exc:  # noqa: BLE001
                    print(f"[Credit usage] 기록 생략: {exc}")
                return start_image_path
            raise RuntimeError(f"이미지 다운로드 실패 (HTTP {resp.status_code})")
        except Exception as exc:
            last_err = exc
            print(f"[Higgsfield Image Error - Scene {scene_id}]: {exc}")

    # 2. OpenAI DALL-E 3 시도
    if settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            image_resp = client.images.generate(
                model="dall-e-3",
                prompt=prompt[:950],
                size={"16:9": "1792x1024", "1:1": "1024x1024"}.get(aspect_ratio, "1024x1792"),
                quality="standard",
                n=1,
            )
            dalle_url = image_resp.data[0].url if image_resp.data else None
            if dalle_url:
                resp = httpx.get(dalle_url, timeout=60.0, follow_redirects=True)
                if resp.status_code == 200 and len(resp.content) > 1000:
                    start_image_path.write_bytes(resp.content)
                    return start_image_path
        except Exception as exc:
            if last_err is None:
                last_err = exc
            print(f"[DALL-E 3 Fallback Error - Scene {scene_id}]: {exc}")

    if last_err is not None:
        raise RuntimeError(f"Scene {scene_id} AI 이미지 생성 실패: {last_err}")

    # 3. Fallback 그래픽 생성
    _generate_fallback_clay_image(start_image_path, scene_id, prompt, is_final=False)
    return start_image_path


# 1초 단위 길이를 받는 모델 (Kling O3 3~15초, Grok 1~15초 등) — 요금표 모듈과 같은 목록
from app.production.pricing import EXACT_DURATION_MODELS  # noqa: E402


def exact_clip_seconds(model_name: str, scene_seconds: float) -> int | None:
    """씬 길이에 맞춘 클립 길이 (올림, 모델 범위 안). 1초 단위가 안 되는 모델은 None (요금표 길이로 맞춤)."""
    rng = EXACT_DURATION_MODELS.get(MODEL_ALIAS_MAP.get(model_name, model_name))
    if not rng or scene_seconds <= 0:
        return None
    import math

    return int(max(rng[0], min(rng[1], math.ceil(scene_seconds - 0.05))))


def generate_scene_video_for_project(
    project_dir: Path,
    scene_id: int,
    settings: AppSettings,
    model_name: str = "grok_video_v15_lite",
    duration: int = 5,
    multi_shots: bool = False,
    match_prev_frame: bool = True,
    include_voiceover: bool = False,
    usage_kind: str = "generate",
) -> Path:
    model_name = MODEL_ALIAS_MAP.get(model_name, model_name)
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다. 먼저 비디오 씬을 생성해주세요.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    target_scene = None
    for sc in raw_scenes:
        if sc.get("scene_id") == scene_id:
            target_scene = sc
            break

    if not target_scene:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    scenes_dir = project_dir / SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)

    current_scene_image = scenes_dir / f"scene_{scene_id:02d}_start.png"
    # 📤 직접 올린 오프닝 이미지 (있으면 영상 첫 프레임으로 우선 사용)
    opening_image = scenes_dir / f"scene_{scene_id:02d}_opening.png"
    if not current_scene_image.exists() and not opening_image.exists():
        raise FileNotFoundError(f"Scene {scene_id}의 시작 이미지가 없습니다. 먼저 이미지를 생성하거나 업로드해주세요.")

    # 🎬 키프레임 연속성 연동 (match_prev_frame):
    # Scene 2 이상이고 match_prev_frame이 True인 경우:
    #   - 시작 프레임: 이전 씬의 마지막 비디오 프레임
    #   - 종료 프레임: 이번 씬의 생성 이미지 (Kling/Seedance 등)
    # match_prev_frame이 False이거나 Scene 1인 경우:
    #   - 시작 프레임: 이번 씬의 생성 이미지 (단독 이미지 모션)
    #   - 종료 프레임: None
    supports_end_frame = any(k in model_name for k in ("kling", "seedance", "minimax"))
    if opening_image.exists():
        # 오프닝(업로드) → 시작 이미지로 이어지는 영상
        start_image_path = opening_image
        end_image = current_scene_image if (supports_end_frame and current_scene_image.exists()) else None
    elif scene_id > 1 and match_prev_frame:
        prev_final_frame = scenes_dir / f"scene_{scene_id - 1:02d}_final.png"
        if prev_final_frame.exists():
            start_image_path = prev_final_frame
            end_image = current_scene_image if any(k in model_name for k in ("kling", "seedance", "minimax")) else None
        else:
            start_image_path = current_scene_image
            end_image = None
    else:
        start_image_path = current_scene_image
        end_image = None

    # 📐 영상 비율은 실제 첫 화면을 따름 (1:1 이미지 → 1:1 영상)
    aspect_ratio = get_aspect_ratio(project_dir)
    if aspect_ratio == "9:16" and is_square(start_image_path):
        if model_name in NO_SQUARE_VIDEO_MODELS:
            raise ValueError(f"{model_name} 모델은 1:1 영상을 지원하지 않아요. Grok · Kling 등 1:1 지원 모델로 바꾸거나 이미지를 9:16으로 다시 만들어 주세요.")
        aspect_ratio = "1:1"

    prompt = target_scene.get("video_prompt", "")
    if not prompt:
        prompt = target_scene.get("start_image_prompt", "") + ", cinematic subtle motion"

    narration_text = str(target_scene.get("narration", "")).strip()
    if include_voiceover and narration_text and narration_text not in prompt:
        prompt = (
            f"{prompt.rstrip('. ')}. "
            f'Professional Korean voiceover narrator speaks clearly in Korean: "{narration_text}". '
            "Strictly NO on-screen text, NO subtitles, NO letters."
        )

    # 📝 영상 AI 전체 지시문 (제작 설정에서 입력)
    prompt = with_global_prompt(prompt, video_extra_prompt(read_production_settings(project_dir)))
    if aspect_ratio == "1:1":
        prompt = square_prompt(prompt)

    video_path = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
    final_frame_path = scenes_dir / f"scene_{scene_id:02d}_final.png"
    had_video_before = video_path.exists()

    # ⏱️ 1초 단위로 길이를 정할 수 있는 모델은 씬 길이(= 나레이션 길이 + 여백)에 딱 맞춰 생성 (5·10초로 반올림하지 않음)
    #    음성 전(나레이션은 있는데 아직 성우 음성이 없음)이면 화면의 '예상 약 N초'로 보낸 길이를 씀
    has_voice = (scenes_dir / f"scene_{scene_id:02d}_voice.wav").exists()
    narrated = bool(str(target_scene.get("narration") or "").strip())
    scene_secs = float(duration) if (narrated and not has_voice and duration) else float(target_scene.get("target_duration") or duration)
    exact = exact_clip_seconds(model_name, scene_secs)
    if exact is not None:
        duration = exact

    # 힉스필드 비디오 생성 CLI 실행 (Kling/Seedance 등은 start_image와 end_image 2개 모두 전달)
    video_url = _run_higgsfield_generate(
        job_type=model_name or "grok_video_v15_lite",
        prompt=prompt,
        start_image=start_image_path,
        end_image=end_image,
        aspect_ratio=aspect_ratio,
        duration=duration,
        multi_shots=multi_shots,
        timeout_minutes=20,
        exact_duration=exact is not None,
    )

    resp = httpx.get(video_url, timeout=120.0)
    if resp.status_code != 200:
        raise RuntimeError(f"비디오 다운로드 실패 ({resp.status_code}): {video_url}")
    video_path.write_bytes(resp.content)
    try:  # 🖼️ 이미지 무빙을 쓰던 씬이면 화면을 새 영상으로 (이미지 무빙 파일은 그대로 보관)
        from app.production.still_motion import after_ai_video

        after_ai_video(project_dir, scene_id)
    except Exception as exc:  # noqa: BLE001
        print(f"[Video] 이미지 무빙 정리 생략: {exc}")

    # 💳 크레딧 사용 기록 (이미 영상이 있던 씬을 다시 만들면 재생성으로 집계). 기록 실패는 생성 결과에 영향 없음
    try:
        from app.production.pricing import record_usage

        record_usage(
            project_dir,
            find_repo_root(),
            scene_id,
            model_name or "grok_video_v15_lite",
            duration,
            kind="regenerate" if (usage_kind == "regenerate" or had_video_before) else "generate",
        )
    except Exception as exc:
        print(f"[Credit usage] 기록 생략: {exc}")

    # ffmpeg으로 생성된 비디오의 실제 마지막 프레임 정밀 추출
    try:
        extract_cmd = [
            "ffmpeg", "-sseof", "-0.1", "-i", str(video_path),
            "-update", "1", "-q:v", "1", str(final_frame_path), "-y"
        ]
        subprocess.run(extract_cmd, capture_output=True, check=True)
    except Exception:
        if not final_frame_path.exists():
            final_frame_path.write_bytes(start_image_path.read_bytes())

    # 🎬 완성 미리보기: 이 씬 나레이션 음성(없으면 생성 시도) + 자막을 입힌 scene_XX_preview.mp4
    try:
        from app.production.structured_scenes import build_scene_preview, generate_scene_voice, voice_path

        if not voice_path(project_dir, scene_id).exists() and narration_text:
            try:
                generate_scene_voice(project_dir, scene_id, settings)  # 내부에서 미리보기까지 생성
            except Exception as exc:
                print(f"[Scene voice] 생략: {exc}")
        build_scene_preview(project_dir, scene_id)
    except Exception as exc:
        print(f"[Scene preview] 생략: {exc}")

    return video_path


def pass_continuity_frame_to_next_scene(project_dir: Path, scene_id: int) -> Path:
    scenes_dir = project_dir / SCENES_DIR_NAME
    current_final = scenes_dir / f"scene_{scene_id:02d}_final.png"
    if not current_final.exists():
        raise FileNotFoundError(f"Scene {scene_id}의 마지막 프레임이 없습니다.")

    next_id = scene_id + 1
    next_start = scenes_dir / f"scene_{next_id:02d}_start.png"
    next_start.write_bytes(current_final.read_bytes())
    return next_start


def refine_and_regenerate_scene(
    project_dir: Path,
    scene_id: int,
    feedback: str,
    target: str,
    settings: AppSettings,
    model_name: str | None = None,
    duration: int = 5,
    multi_shots: bool = False,
    match_prev_frame: bool = True,
) -> None:
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다. 먼저 비디오 씬을 생성해주세요.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    target_idx = None
    target_scene = None
    for idx, sc in enumerate(raw_scenes):
        if sc.get("scene_id") == scene_id:
            target_idx = idx
            target_scene = sc
            break

    if target_scene is None or target_idx is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    concept_kit_path = project_dir / CONCEPT_KIT_FILENAME
    concept_kit_data = {}
    if concept_kit_path.exists():
        try:
            concept_kit_data = json.loads(concept_kit_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    client = OpenAI(api_key=settings.openai_api_key)
    model_llm = "gpt-4o-mini" if "mini" in settings.openai_analysis_model else settings.openai_analysis_model

    # 🎬 씬 매칭(원테이크) 여부에 따른 조건부 프레이밍 분기:
    is_matched_mode = bool(scene_id > 1 and match_prev_frame)

    if target in ("image", "prompt_image"):
        # 🎨 이미지 전용 프롬프트 개선
        if is_matched_mode:
            scene_role_guide = f"""
[★ 핵심 모드: 씬 매칭(원테이크) - 클라이맥스 목적지 프레임 (Climax Destination Frame)]
- 이 씬(Scene {scene_id})은 이전 씬의 마지막 비디오 프레임과 매칭되어 이어지는 연속 시퀀스입니다.
- AI 비디오 생성기(Kling 등)에서 이 이미지는 0초 시작점이 아니라, 비디오가 끝나는 5초 지점에 도달하는 [종료/도착 앵커 프레임]으로 주입됩니다!
- 따라서 이 이미지는 대본 나레이션의 핵심 원리나 결과가 시각적으로 가장 극대화되어 펼쳐진 '씬의 클라이맥스 정점/최종 결과 상태(Climax Destination)'를 담아야 합니다.
- 0초 시작 구도가 아니라, 5초 동안 카메라가 움직여 최종 도착한 완성된 상태의 피사체와 구도를 영문으로 작성하세요.
"""
        else:
            scene_role_guide = f"""
[★ 일반 모드: 단독 씬 시작 이미지 (Start Frame)]
- 이 씬(Scene {scene_id})은 단독으로 재생되는 독립 씬(또는 첫 씬)입니다.
- 이 이미지는 비디오 0초 시작 지점의 초기 상태 앵커 프레임(Start Frame)입니다.
- 대본 나레이션 도입부의 시작 구도와 피사체의 초기 상태를 영문으로 작성하세요.
"""

        prompt = f"""당신은 세계 최고의 AI 이미지 프롬프트 디렉터입니다.
사용자의 피드백을 100% 반영하여, 현재 씬(Scene {scene_id})의 영문 이미지 프롬프트를 새롭게 전면 재작성하세요.

[현재 씬 정보]
- 씬 번호: Scene {scene_id}
- 대본 나레이션: {target_scene.get('narration', '')}
- 기존 이미지 프롬프트: {target_scene.get('start_image_prompt', '')}
- 컨셉 스타일: {concept_kit_data.get('visual_style', 'Japanese vintage retro anime style (1980s-1990s hand-drawn cel animation), vertical 9:16 portrait')}
- 피사체/조명: {concept_kit_data.get('color_and_lighting', 'Warm nostalgic vintage anime lighting')}
- 씬 매칭(클라이맥스 목적지) 적용 여부: {'적용 (도착점 클라이맥스)' if is_matched_mode else '미적용 (0초 시작 프레임)'}
{scene_role_guide}
[사용자의 이미지 수정 피드백 (최우선 절대 원칙)]
"{feedback}"

[★ 프롬프트 재작성 핵심 규칙 - 엄격 준수]
1. [구버전 모순 전면 삭제]: 사용자의 피드백과 모순되거나 상충하는 기존 프롬프트의 구도, 동작, 자세는 반드시 완전히 삭제하세요. 옛날 표현을 어설프게 남겨두면 절대 안 됩니다.
2. [피드백 동작 최우선 배치 (Head Sentence)]: 사용자가 요구한 핵심 동작 및 피사체의 물리적 상호작용을 프롬프트 맨 첫머리에 가장 명확하고 직관적으로 서술하세요.
3. [도구/사물 사용 및 신체 결합의 물리적 정합성 (Affordance & Spatial Geometry)]:
   - 사물이나 도구를 사용하는 동작을 묘사할 때는 기하학적 접촉 부위와 피사체의 공간 배치를 극도로 정밀하게 묘사하세요.
4. [주연 캐릭터 락 (Hero Character Lock)]: 대본 및 컨셉 키트에 정의된 핵심 주인공의 고유 명칭과 비주얼 특징을 일관되게 명시하세요.
5. [나레이션 직결 시각화 원칙 (Narration-Driven Visual Metaphor)]: 해당 씬의 나레이션 핵심 메시지를 시청자가 1초 만에 이해할 수 있는 구체적인 시각적 은유와 상호작용 장치를 화면 중심에 배치하세요.
6. [스타일 및 화면 비율 유지]: 일본 빈티지 애니메이션 스타일 및 9:16 세로형 화면(Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic, nostalgic warm film grain, hand-painted anime background, soft cel shading)은 일관되게 유지하세요.
7. [텍스트 금지]: 끝에 strictly NO text, NO letters를 반드시 포함하세요.

반드시 다음 pure JSON으로만 응답하세요:
{{
  "start_image_prompt": "완벽하게 재작성된 영문 이미지 프롬프트"
}}
"""
        response = client.chat.completions.create(
            model=settings.openai_analysis_model or "gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()

        try:
            parsed = json.loads(content)
            if parsed.get("start_image_prompt"):
                target_scene["start_image_prompt"] = parsed["start_image_prompt"].strip()
        except Exception:
            pass

        target_scene["last_image_feedback"] = feedback
        target_scene["last_feedback"] = feedback

    elif target in ("video", "prompt_video"):
        # 🎬 비디오 전용 프롬프트 개선
        if is_matched_mode:
            motion_role_guide = f"""
[★ 핵심 모드: 씬 매칭(원테이크 도킹) - 이전 씬 끝 ➔ 이번 씬 클라이맥스 목적지 도킹]
- 이 씬(Scene {scene_id})은 이전 씬(Scene {scene_id - 1})의 마지막 프레임에서 출발하여, 이번 씬의 클라이맥스 목적지 이미지({target_scene.get('start_image_prompt', '')})로 5초간 카메라 무빙을 거쳐 부드럽게 도킹(Docking)하는 원테이크 연결 비디오입니다!
- 영상 프롬프트 작성 공식:
  1) Starting from: 이전 씬의 마지막 샷 구도/피사체 상태에서 출발 명시.
  2) Dynamic Motion: 5초간의 끊김 없는 부드러운 카메라 무빙과 일본 빈티지 애니메이션 피사체의 역동적 변화.
  3) Finishing on: 이번 씬의 클라이맥스 목적지 이미지의 구도와 피사체에 완벽히 도킹하여 안착.
"""
        else:
            motion_role_guide = f"""
[★ 일반 모드: 단독 씬 모션]
- 이 씬(Scene {scene_id})은 시작 이미지({target_scene.get('start_image_prompt', '')})에서 단독으로 출발하는 비디오입니다.
- 시작 이미지의 구도에서 출발하여 자연스러운 카메라 무빙과 피사체 움직임을 1개 영문 문단으로 작성하세요.
"""

        prompt = f"""당신은 세계 최고의 AI 영상 모션 디렉터입니다.
사용자의 피드백을 100% 반영하여, 현재 씬(Scene {scene_id})의 영문 비디오 모션 프롬프트를 새롭게 전면 재작성하세요.

[현재 씬 정보]
- 씬 번호: Scene {scene_id}
- 대본 나레이션: {target_scene.get('narration', '')}
- 이미지 프롬프트 (목적지/시작점): {target_scene.get('start_image_prompt', '')}
- 기존 비디오 프롬프트: {target_scene.get('video_prompt', '')}
- 씬 매칭 적용 여부: {'적용 (원테이크 도킹 비디오)' if is_matched_mode else '미적용 (단독 시작 이미지 모션)'}
{motion_role_guide}
[사용자의 영상 모션 수정 피드백 (최우선 절대 원칙)]
"{feedback}"

[★ 비디오 프롬프트 재작성 핵심 규칙 - 엄격 준수]
1. [구버전 모션 전면 삭제]: 사용자 피드백과 모순되거나 상충하는 기존의 카메라 워킹 및 피사체 움직임은 완전히 삭제하세요.
2. [피드백 모션 최우선 연출]: 사용자가 요구한 핵심 모션(예: 특정 카메라 앵글, 피사체 반응, 액션 변화)을 비디오 프롬프트의 중심 축으로 직관적이고 다이내믹하게 서술하세요.
3. [자연스러운 연속성]: 끊김이나 점프컷 없이 1개의 매끄러운 영문 문단으로 작성하세요 (Smooth continuous vintage 2D cel anime animation, no jump cuts).

반드시 다음 pure JSON으로만 응답하세요:
{{
  "video_prompt": "완벽하게 재작성된 영문 비디오 프롬프트"
}}
"""
        response = client.chat.completions.create(
            model=settings.openai_analysis_model or "gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()

        try:
            parsed = json.loads(content)
            if parsed.get("video_prompt"):
                target_scene["video_prompt"] = parsed["video_prompt"].strip()
        except Exception:
            pass

        target_scene["last_video_feedback"] = feedback
        target_scene["last_feedback"] = feedback

    else:
        # both: 전체 프롬프트 수정
        if is_matched_mode:
            both_guide = f"""
[★ 핵심 모드: 씬 매칭(원테이크) - 클라이맥스 목적지 이미지 & 도킹 비디오]
1. start_image_prompt: 비디오의 종료 지점(5초 뒤)에 도달하는 [씬의 클라이맥스 목적지 / 최종 결과 정점 프레임]으로 작성.
2. video_prompt: 이전 씬 끝에서 출발하여 카메라 무빙 후 이번 씬 클라이맥스 목적지에 완벽히 도킹하는 1개 영문 문단으로 작성.
"""
        else:
            both_guide = f"""
[★ 일반 모드: 단독 씬 시작 이미지 & 모션]
1. start_image_prompt: 비디오 0초 시작 지점의 초기 상태 앵커 프레임으로 작성.
2. video_prompt: 시작 이미지에서 출발하는 자연스러운 카메라 모션으로 작성.
"""

        prompt = f"""당신은 세계 최고의 AI 쇼츠 영상 디렉터이자 프롬프트 엔지니어입니다.
사용자의 피드백을 100% 반영하여, 현재 씬(Scene {scene_id})의 이미지 프롬프트와 비디오 모션 프롬프트를 전면 재작성하세요.

[현재 씬 정보]
- 씬 번호: Scene {scene_id}
- 대본 나레이션: {target_scene.get('narration', '')}
- 기존 이미지 프롬프트: {target_scene.get('start_image_prompt', '')}
- 기존 비디오 프롬프트: {target_scene.get('video_prompt', '')}
- 씬 매칭 적용 여부: {'적용 (도착점 클라이맥스)' if is_matched_mode else '미적용 (시작 프레임)'}
{both_guide}
[사용자의 피드백 (최우선 절대 원칙)]
"{feedback}"

[★ 핵심 규칙]
1. 사용자의 피드백과 모순되는 기존 구도/동작/모션을 완전히 삭제하세요.
2. 피드백 핵심 내용을 이미지와 비디오 프롬프트의 가장 앞부분에 명확하게 배치하세요.
3. 사물/도구 상호작용 시, 피사체와 도구의 실제 기능적 접촉 부위(팁, 손잡이 등)와 올바른 신체 부위가 물리적으로 상식에 맞게 정밀 결합되도록 서술하세요.
4. 일본 빈티지 애니메이션 스타일 및 9:16 세로형 비율(Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic)을 유지하세요.
5. 이미지 프롬프트 끝에는 strictly NO text, NO letters를 명시하세요.

반드시 다음 pure JSON으로만 응답하세요:
{{
  "start_image_prompt": "완벽하게 재작성된 영문 이미지 프롬프트",
  "video_prompt": "완벽하게 재작성된 영문 비디오 프롬프트"
}}
"""
        response = client.chat.completions.create(
            model=settings.openai_analysis_model or "gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()

        try:
            parsed = json.loads(content)
            if parsed.get("start_image_prompt"):
                target_scene["start_image_prompt"] = parsed["start_image_prompt"].strip()
            if parsed.get("video_prompt"):
                target_scene["video_prompt"] = parsed["video_prompt"].strip()
        except Exception:
            pass

        target_scene["last_feedback"] = feedback
        target_scene["last_image_feedback"] = feedback
        target_scene["last_video_feedback"] = feedback

    raw_scenes[target_idx] = target_scene
    video_scenes_path.write_text(json.dumps(raw_scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    # target에 따른 실제 재생성 실행
    if target in ("image", "both"):
        img_model = model_name or "nano_banana_pro"
        generate_scene_image_for_project(project_dir, scene_id, settings, model_name=img_model)

    if target in ("video", "both"):
        vid_model = model_name or "grok_video_v15_lite"
        generate_scene_video_for_project(
            project_dir,
            scene_id,
            settings,
            model_name=vid_model,
            duration=duration,
            multi_shots=multi_shots,
            match_prev_frame=match_prev_frame,
            usage_kind="regenerate",
        )


def _refit_scene_lengths_once(project_dir: Path) -> None:
    """🎙️ '씬 길이 = 나레이션 길이' 규칙 전에 만든 프로젝트: 나레이션이 있는데 씬이 더 길게 잡혀 있으면 한 번 다시 계산."""
    f = project_dir / VIDEO_SCENES_FILENAME
    if not f.exists():
        return
    try:
        from app.production.structured_scenes import rebuild_audio_timeline, voice_pad

        scenes = json.loads(f.read_text(encoding="utf-8"))
        need = any(
            (sc.get("voice_duration") or 0) > 0
            and float(sc.get("target_duration") or 0) > float(sc["voice_duration"]) + voice_pad(sc) + 0.05
            and (project_dir / SCENES_DIR_NAME / f"scene_{int(sc.get('scene_id', 0)):02d}_voice.wav").exists()
            for sc in scenes
        )
        if need:
            rebuild_audio_timeline(project_dir)
    except Exception as exc:  # 다시 계산 못 해도 화면은 열려야 함
        print(f"[Scene lengths] 나레이션 길이에 맞추기 건너뜀: {exc}")


def get_production_state(project_dir: Path, project_id: str | None = None) -> ProductionState:
    from app.production.project_settings import tts_audio_path

    _refit_scene_lengths_once(project_dir)
    wav_path = tts_audio_path(project_dir)
    has_audio = wav_path.exists()
    duration = _get_audio_duration(wav_path) if has_audio else None

    scene_data_path = project_dir / SCENE_DATA_FILENAME
    has_scene_data = scene_data_path.exists()
    scenes: list[SceneItem] = []
    if has_scene_data:
        try:
            raw = json.loads(scene_data_path.read_text(encoding="utf-8"))
            scenes = [SceneItem.model_validate(item) for item in raw]
        except Exception:
            pass

    # 컨셉 키트 로드
    concept_kit_path = project_dir / CONCEPT_KIT_FILENAME
    has_concept_kit = concept_kit_path.exists()
    concept_kit: ConceptKit | None = None
    if has_concept_kit:
        try:
            concept_kit = ConceptKit.model_validate(json.loads(concept_kit_path.read_text(encoding="utf-8")))
        except Exception:
            pass

    # 비디오 씬 로드 및 URL 매핑
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    has_video_scenes = video_scenes_path.exists()
    video_scenes: list[VideoSceneItem] = []
    scenes_dir = project_dir / SCENES_DIR_NAME

    if has_video_scenes:
        try:
            raw_v_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
            for item in raw_v_scenes:
                vs = VideoSceneItem.model_validate(item)
                from app.production.ambient import scene_wants_ambient

                vs.merge_ambient = scene_wants_ambient(item)  # 기본 꺼짐 — 직접 켠 씬만 True
                sc_id = vs.scene_id
                start_p = scenes_dir / f"scene_{sc_id:02d}_start.png"
                final_p = scenes_dir / f"scene_{sc_id:02d}_final.png"

                pid = project_id or project_dir.name
                if start_p.exists():
                    vs.start_image_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_start.png"
                ref_p = scenes_dir / f"scene_{sc_id:02d}_ref.png"
                if ref_p.exists():
                    vs.ref_image_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_ref.png"
                guide_p = scenes_dir / f"scene_{sc_id:02d}_guide.jpg"
                if guide_p.exists():
                    vs.guide_frame_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_guide.jpg"
                if (scenes_dir / f"scene_{sc_id:02d}_guide.mp4").exists():
                    vs.guide_clip_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_guide.mp4"
                if (scenes_dir / f"scene_{sc_id:02d}_guide_sel.jpg").exists():
                    vs.guide_sel_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_guide_sel.jpg"
                if (scenes_dir / f"scene_{sc_id:02d}_frame_edit.png").exists():
                    vs.frame_edit_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_frame_edit.png"
                if vs.guide_clip_url:  # 📼 원본 컷 → 씬 영상: 글자 처리 기본값
                    from app.production.guide_video import default_fix

                    vs.text_fix_default = default_fix(item)
                try:
                    from app.production.still_motion import ui_info

                    vs.still_motion = ui_info(project_dir, item)
                except Exception:  # noqa: BLE001
                    pass
                if item.get("subtitle_cues"):
                    from app.production.scene_subtitles import manual_cues

                    vs.subtitle_state = "manual" if manual_cues(item) else "outdated"
                elif str(item.get("narration") or "").strip():
                    vs.subtitle_state = "auto"
                if item.get("sfx"):
                    try:
                        from app.production.sfx import resolve as resolve_sfx

                        vs.sfx_resolved = resolve_sfx(project_dir, item)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[SFX] 시각 계산 실패: {exc}")
                if item.get("shots"):
                    from app.production.shots import allotted_seconds, shot_file

                    secs = allotted_seconds(item)
                    base = f"/api/projects/{pid}/production/scenes/"
                    rows = []
                    for k, sh in enumerate(item["shots"], start=1):
                        row = {**sh, "k": k, "secs": secs[k - 1] if k - 1 < len(secs) else None,
                               "frame_url": base + sh["frame"] if sh.get("frame") and (scenes_dir / sh["frame"]).exists() else None}
                        for kind, key in (("start.png", "start_url"), ("edit.png", "edit_url"), ("video.mp4", "video_url"), ("end.png", "end_url"), ("endsrc.jpg", "end_src_url"), ("endedit.png", "end_edit_url")):
                            f = shot_file(project_dir, sc_id, k, kind)
                            row[key] = base + f.name if f.exists() else None
                        from app.production.shots import link_of

                        row["link"] = link_of(item["shots"], k)  # next(🔗 이어짐) | cut(✂️ 컷) | last
                        rows.append(row)
                    vs.shots = rows
                    from app.production.shots import shot_edit_default

                    vs.shot_edit_default = shot_edit_default(item)
                if vs.guide_frame_url:
                    from app.production.frame_edit import default_instruction

                    vs.frame_edit_default = default_instruction(item)
                if (scenes_dir / f"scene_{sc_id:02d}_guide_clean.png").exists():
                    vs.guide_clean_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_guide_clean.png"
                if final_p.exists():
                    vs.final_frame_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_final.png"
                video_p = scenes_dir / f"scene_{sc_id:02d}_video.mp4"
                if video_p.exists():
                    vs.generated_video_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_video.mp4"
                    try:
                        from app.production.ambient import has_audio as _video_has_audio

                        vs.video_has_audio = _video_has_audio(video_p)
                    except Exception:
                        pass
                preview_p = scenes_dir / f"scene_{sc_id:02d}_preview.mp4"
                if preview_p.exists():
                    vs.preview_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_preview.mp4"
                    try:
                        from app.production.structured_scenes import preview_status

                        pinfo = preview_status(project_dir, sc_id)
                        vs.preview_has_voice = pinfo.get("has_voice")
                        vs.preview_has_subtitles = pinfo.get("has_subtitles")
                        vs.preview_stale = bool(pinfo.get("stale"))
                        vs.preview_has_ambient = pinfo.get("has_ambient")
                    except Exception:
                        pass
                voice_p = scenes_dir / f"scene_{sc_id:02d}_voice.wav"
                if voice_p.exists():
                    vs.voice_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_voice.wav"
                # 🎭 이 씬 목소리 설정 (역할·속도) + 바뀌어서 음성을 다시 만들어야 하는지
                try:
                    from app.production.project_settings import resolve_scene_voice, same_voice_sig, voice_signature

                    _v = resolve_scene_voice(project_dir, item)
                    vs.voice_effective = {"voice": _v["voice"], "speed": _v["speed"], "role_name": _v["role_name"]}
                    if voice_p.exists() and str(item.get("narration") or "").strip():
                        vs.voice_stale = bool(
                            (item.get("voice_sig") and not same_voice_sig(item.get("voice_sig"), voice_signature(project_dir, scene=item)))
                            or (item.get("voice_text") is not None and str(item.get("voice_text")).strip() != str(item.get("narration")).strip())
                        )
                except Exception:
                    pass
                opening_p = scenes_dir / f"scene_{sc_id:02d}_opening.png"
                if opening_p.exists():
                    vs.opening_image_url = f"/api/projects/{pid}/production/scenes/scene_{sc_id:02d}_opening.png"

                video_scenes.append(vs)

            # 이전 씬의 final_frame을 다음 씬의 prev_final_frame_url로 연결
            for i in range(len(video_scenes)):
                if i > 0 and video_scenes[i - 1].final_frame_url:
                    video_scenes[i].continuity.prev_final_frame_url = video_scenes[i - 1].final_frame_url

        except Exception:
            pass

    pid = project_id or project_dir.name
    from app.production.characters import supporting_characters_for_state

    supporting_characters = supporting_characters_for_state(project_dir, pid)
    char_ref_file = project_dir / CHARACTER_REF_FILENAME
    has_character_ref = char_ref_file.exists() and char_ref_file.stat().st_size > 100
    character_ref_url = f"/api/projects/{pid}/production/character-ref" if has_character_ref else None
    character_description: str | None = None
    char_meta_file = project_dir / CHARACTER_META_FILENAME
    if char_meta_file.exists():
        try:
            c_meta = json.loads(char_meta_file.read_text(encoding="utf-8"))
            character_description = c_meta.get("description") or None
        except Exception:
            pass

    final_video_file = project_dir / "final.mp4"
    has_final_video = final_video_file.exists() and final_video_file.stat().st_size > 1000
    final_video_url = f"/api/projects/{pid}/production/final-video" if has_final_video else None

    from app.production.structured_scenes import is_structured_project

    prod_settings = read_production_settings(project_dir)
    frame_w, frame_h = get_frame_size(project_dir)
    top = square_top(project_dir, frame_w, frame_h)
    try:
        from app.production.structured_scenes import uses_scene_voices

        is_structured = uses_scene_voices(project_dir)
    except Exception:
        is_structured = False

    merged_video_url = None
    merged_info = None
    try:
        from app.production.structured_scenes import merged_path, merged_status

        if merged_path(project_dir).exists():
            merged_video_url = f"/api/projects/{project_id or project_dir.name}/production/scenes/{merged_path(project_dir).name}"
            merged_info = merged_status(project_dir)
    except Exception:
        pass

    return ProductionState(
        has_audio=has_audio,
        audio_filename=wav_path.name if has_audio else None,
        duration_seconds=duration,
        has_scene_data=has_scene_data,
        scene_count=len(scenes),
        scenes=scenes,
        has_concept_kit=has_concept_kit,
        concept_kit=concept_kit,
        has_video_scenes=has_video_scenes,
        video_scene_count=len(video_scenes),
        video_scenes=video_scenes,
        has_character_ref=has_character_ref,
        character_ref_url=character_ref_url,
        character_description=character_description,
        has_final_video=has_final_video,
        final_video_url=final_video_url,
        merged_video_url=merged_video_url,
        merged_info=merged_info,
        aspect_ratio=prod_settings["aspect_ratio"],
        image_aspect=prod_settings["image_aspect"],
        square_top_pct=None if top is None else round(top / frame_h * 100, 3),
        default_style_id=prod_settings["default_style_id"],
        default_style_hint=prod_settings["default_style_hint"],
        image_model=prod_settings["image_model"],
        video_model=prod_settings["video_model"],
        image_global_prompt=prod_settings["image_global_prompt"],
        video_global_prompt=prod_settings["video_global_prompt"],
        applied_settings=prod_settings["applied"],
        world_setting=prod_settings["world_setting"],
        image_style_directive=prod_settings["image_style_directive"],
        video_style_directive=prod_settings["video_style_directive"],
        style_directive_enabled=prod_settings["style_directive_enabled"],
        tts_engine=prod_settings["tts_engine"],
        tts_voice=prod_settings["tts_voice"],
        tts_instructions=prod_settings["tts_instructions"],
        tts_speed=prod_settings.get("tts_speed") or 1.4,
        voice_roles=prod_settings.get("voice_roles") or [],
        ambient_volume=prod_settings.get("ambient_volume", 30),
        subtitle_style=_subtitle_style_for_state(prod_settings["subtitle_style"]),
        is_structured_script=is_structured,
        supporting_characters=supporting_characters,
    )


def update_scene_prompts_for_project(
    project_dir: Path,
    scene_id: int,
    start_image_prompt: str | None = None,
    video_prompt: str | None = None,
    narration: str | None = None,
    target_duration: float | None = None,
) -> None:
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    target_idx = None
    target_scene = None
    for idx, sc in enumerate(raw_scenes):
        if sc.get("scene_id") == scene_id:
            target_idx = idx
            target_scene = sc
            break

    if target_scene is None or target_idx is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    if start_image_prompt is not None:
        target_scene["start_image_prompt"] = start_image_prompt.strip()
    if video_prompt is not None:
        target_scene["video_prompt"] = video_prompt.strip()
    if narration is not None:
        target_scene["narration"] = narration.strip()
    if target_duration is not None and target_duration > 0:
        target_scene["target_duration"] = round(float(target_duration), 3)

    raw_scenes[target_idx] = target_scene

    # 씬 시간(start/end/duration_frames) 누적 재계산
    curr_t = 0.0
    for sc in raw_scenes:
        dur = max(1.0, float(sc.get("target_duration", 6.0)))
        sc["target_duration"] = round(dur, 3)
        sc["start"] = round(curr_t, 3)
        sc["end"] = round(curr_t + dur, 3)
        sc["duration_frames"] = max(24, int(round(dur * 24)))
        curr_t += dur

    video_scenes_path.write_text(json.dumps(raw_scenes, ensure_ascii=False, indent=2), encoding="utf-8")


def save_studio_scenes_for_project(
    project_dir: Path,
    scenes_input: list[dict],
) -> None:
    """
    #studio 직접 편집 페이지에서 씬 목록(추가/삭제/나레이션/길이/프롬프트)을 저장합니다.
    기존 씬 에셋 파일(scene_XX_start.png, scene_XX_video.mp4 등)도 씬 ID 변경 시 안전하게 보존합니다.
    """
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    existing_map: dict[int, dict] = {}
    if video_scenes_path.exists():
        try:
            for item in json.loads(video_scenes_path.read_text(encoding="utf-8")):
                existing_map[int(item.get("scene_id", 0))] = item
        except Exception:
            pass

    scenes_dir = project_dir / SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)

    # 임시 디렉토리로 기존 에셋 백업 후 새 순서(1..N)로 재배치
    tmp_asset_dir = scenes_dir / "_reorder_tmp"
    tmp_asset_dir.mkdir(parents=True, exist_ok=True)
    for f in tmp_asset_dir.glob("*"):
        try:
            f.unlink()
        except Exception:
            pass

    old_ids = [int(sc.get("scene_id", idx + 1)) for idx, sc in enumerate(scenes_input)]
    for old_id in set(old_ids):
        if old_id <= 0:
            continue
        for suffix in ("start.png", "final.png", "video.mp4", "ref.png", "voice.wav", "preview.mp4", "opening.png", "preview.json"):
            src = scenes_dir / f"scene_{old_id:02d}_{suffix}"
            if src.exists():
                dst = tmp_asset_dir / f"old_{old_id:02d}_{suffix}"
                dst.write_bytes(src.read_bytes())

    # 기존 scene_XX 파일 정리 후 새 순번에 맞게 복원
    for f in scenes_dir.glob("scene_*"):
        if f.is_file():
            try:
                f.unlink()
            except Exception:
                pass

    new_scenes: list[dict] = []
    curr_t = 0.0
    used_old_ids: set[int] = set()

    for idx, item in enumerate(scenes_input):
        new_id = idx + 1
        old_id = int(item.get("scene_id", 0))
        prev_data = existing_map.get(old_id, {}) if old_id > 0 and old_id not in used_old_ids else {}

        if old_id > 0 and old_id not in used_old_ids:
            used_old_ids.add(old_id)
            for suffix in ("start.png", "final.png", "video.mp4", "ref.png", "voice.wav", "preview.mp4", "opening.png", "preview.json"):
                tmp_src = tmp_asset_dir / f"old_{old_id:02d}_{suffix}"
                if tmp_src.exists():
                    (scenes_dir / f"scene_{new_id:02d}_{suffix}").write_bytes(tmp_src.read_bytes())

        dur = max(1.0, float(item.get("target_duration") or prev_data.get("target_duration") or 6.0))
        narration = str(item.get("narration") if item.get("narration") is not None else prev_data.get("narration", "")).strip()
        img_prompt = str(
            item.get("start_image_prompt")
            if item.get("start_image_prompt") is not None
            else prev_data.get("start_image_prompt", "")
        ).strip()
        vid_prompt = str(
            item.get("video_prompt")
            if item.get("video_prompt") is not None
            else prev_data.get("video_prompt", "")
        ).strip()

        if not img_prompt and narration:
            img_prompt = (
                "Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic. "
                f"Scene illustrating: {narration}. Nostalgic warm film grain, hand-painted anime background, soft cel shading, strictly NO text, NO letters."
            )
        if not vid_prompt and narration:
            vid_prompt = (
                f"{img_prompt} Smooth continuous vintage 2D cel anime animation, subtle cinematic camera motion. "
                f'Professional Korean voiceover narrator speaks clearly in Korean: "{narration}". Strictly NO on-screen text or subtitles.'
            )

        scene_dict = {
            "scene_id": new_id,
            "target_duration": round(dur, 3),
            "start": round(curr_t, 3),
            "end": round(curr_t + dur, 3),
            "duration_frames": max(24, int(round(dur * 24))),
            "narration": narration,
            "start_image_prompt": img_prompt,
            "video_prompt": vid_prompt,
            "continuity": prev_data.get("continuity") or {
                "camera": "9:16 vertical portrait framing",
                "subject_state": "Consistent protagonist",
                "lighting": "Warm nostalgic vintage anime lighting",
                "handoff_description": f"Scene {new_id}",
                "prev_final_frame_url": None,
            },
            "is_locked": bool(prev_data.get("is_locked", False)),
            "last_feedback": prev_data.get("last_feedback"),
            "last_image_feedback": prev_data.get("last_image_feedback"),
            "last_video_feedback": prev_data.get("last_video_feedback"),
        }
        # 씬 구조 항목(제목/영상 길이/행동/카메라/스타일)은 순서가 바뀌어도 보존
        for key in ("title", "video_duration", "character_action", "camera_action", "style_id", "style_hint", "character_ids", "voice_text", "image_model", "image_aspect", "video_model", "use_protagonist", "tts_voice", "voice_role", "voice_speed", "voice_sig", "clip_mode", "clip_name", "merge_voice", "merge_subtitles", "merge_ambient", "ambient_choice",
                    "background", "guide_text", "skip", "ref_role", "ref_source", "emphasis", "card", "frame_edit", "start_source", "guide_sel", "shots", "motion_ko", "video_prompt_prev", "sfx", "video_source", "text_fix", "guide_video_secs", "voice_from_video", "motion", "video_choice", "subtitle_fx", "hold_video", "pause_after"):
            if prev_data.get(key) is not None:
                scene_dict[key] = prev_data.get(key)
        new_scenes.append(scene_dict)
        curr_t += dur

    for f in tmp_asset_dir.glob("*"):
        try:
            f.unlink()
        except Exception:
            pass

    video_scenes_path.write_text(json.dumps(new_scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    # 🎬 씬 구조 대본 프로젝트: 씬 순서/개수가 바뀌면 씬 음성 타임라인과 최종 대본도 맞춰 갱신
    try:
        from app.production.structured_scenes import (
            is_structured_project,
            rebuild_audio_timeline,
            sync_final_script_from_scenes,
            voice_path,
        )

        if is_structured_project(project_dir):
            if any(voice_path(project_dir, int(sc["scene_id"])).exists() for sc in new_scenes):
                rebuild_audio_timeline(project_dir)
            sync_final_script_from_scenes(project_dir)
    except Exception as exc:
        print(f"[Studio save] 씬 구조 동기화 생략: {exc}")


def generate_studio_scene_prompt_from_narration(
    project_dir: Path,
    scene_id: int,
    narration: str,
    target_duration: float,
    include_voiceover: bool,
    style_hint: str | None,
    settings: AppSettings,
) -> None:
    """
    단일 씬의 한국어 나레이션 대사와 사용자가 선택한 비주얼 스타일(style_hint)을 기반으로
    9:16 세로형 이미지 프롬프트와 Veo 3.1 한국어 성우 더빙용 비디오 프롬프트를 자동 생성합니다.
    """
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    raw_scenes: list[dict] = []
    if video_scenes_path.exists():
        try:
            raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
        except Exception:
            raw_scenes = []

    target_idx = None
    for idx, sc in enumerate(raw_scenes):
        if int(sc.get("scene_id", 0)) == scene_id:
            target_idx = idx
            break

    if target_idx is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    narration_clean = narration.strip()
    custom_style = (style_hint or "").strip() or "Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic, nostalgic warm film grain, hand-painted anime background, soft cel shading"

    char_meta_path = project_dir / CHARACTER_META_FILENAME
    char_desc = ""
    if char_meta_path.exists():
        try:
            char_meta = json.loads(char_meta_path.read_text(encoding="utf-8"))
            char_desc = str(char_meta.get("description", "")).strip()
        except Exception:
            char_desc = ""

    char_rule_line = (
        f"- [★ 주인공 캐릭터 외모 고정 (최우선 일관성 원칙)]: 모든 씬에 등장하는 주인공은 반드시 다음 외모/복장 특징을 100% 동일하게 유지해 영문 프롬프트에 명시하세요: {char_desc}"
        if char_desc
        else "- 주인공 캐릭터의 외모와 복장을 일관되게 묘사하세요."
    )

    img_prompt = ""
    vid_prompt = ""

    if settings.openai_api_key and narration_clean:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            if include_voiceover:
                vo_rule_line = (
                    f'- 특히 `video_prompt` 마지막 문장에는 Veo 3.1이 한국어 성우 더빙을 정확히 발화하도록 다음 문장을 반드시 포함하세요: '
                    f'Professional Korean voiceover narrator speaks clearly in Korean: "{narration_clean}". Strictly NO on-screen text or subtitles.'
                )
            else:
                vo_rule_line = "- 끝에 strictly NO on-screen text or subtitles를 포함하세요."

            sys_prompt = f"""당신은 9:16 세로형 쇼츠 전문 AI 비주얼 디렉터입니다.
주어진 한국어 나레이션 대사를 사용자가 선택한 비주얼 스타일에 100% 맞춰:
1) `start_image_prompt` (이미지 생성용 영문 프롬프트)
2) `video_prompt` (비디오 모션 + 한국어 성우 더빙용 영문 프롬프트)
를 JSON으로 작성하세요.

[사용자가 선택한 비주얼 스타일 (최우선 적용)]
{custom_style}

[필수 규칙]
- 화면 비율: 9:16 세로형 화면 (Vertical 9:16 portrait)
{char_rule_line}
- `start_image_prompt`는 반드시 위 비주얼 스타일의 핵심 키워드로 시작하고, 나레이션 상황을 직관적인 인물/배경/소품/조명으로 묘사한 뒤, 끝에 "strictly NO text, NO letters"를 포함하세요.
- `video_prompt`는 선택한 비주얼 스타일에 어울리는 자연스러운 움직임과 카메라 워크를 영문으로 묘사하세요.
{vo_rule_line}

반드시 아래 JSON 형식으로만 응답하세요:
{{
  "start_image_prompt": "...",
  "video_prompt": "..."
}}"""
            resp = client.chat.completions.create(
                model=settings.openai_analysis_model or "gpt-4o-mini",
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": f"씬 {scene_id} 한국어 나레이션: {narration_clean}"},
                ],
                temperature=0.4,
            )
            content = resp.choices[0].message.content.strip()
            if content.startswith("```json"):
                content = content[7:-3].strip()
            elif content.startswith("```"):
                content = content[3:-3].strip()
            parsed = json.loads(content)
            img_prompt = str(parsed.get("start_image_prompt", "")).strip()
            vid_prompt = str(parsed.get("video_prompt", "")).strip()
        except Exception:
            pass

    if not img_prompt:
        img_prompt = (
            f"{custom_style}. Cinematic vertical 9:16 scene depicting: {narration_clean}. "
            "Expressive character acting, detailed background, strictly NO text, NO letters."
        )
    if not vid_prompt:
        vo_part = (
            f' Professional Korean voiceover narrator speaks clearly in Korean: "{narration_clean}".'
            if include_voiceover and narration_clean
            else ""
        )
        vid_prompt = (
            f"{img_prompt} Smooth continuous cinematic motion, expressive character movement and gentle camera pan.{vo_part} "
            "Strictly NO on-screen text or subtitles."
        )
    elif include_voiceover and narration_clean and narration_clean not in vid_prompt:
        vid_prompt = (
            f"{vid_prompt.rstrip('. ')}. "
            f'Professional Korean voiceover narrator speaks clearly in Korean: "{narration_clean}". '
            "Strictly NO on-screen text or subtitles."
        )

    raw_scenes[target_idx]["narration"] = narration_clean
    raw_scenes[target_idx]["target_duration"] = round(max(1.0, float(target_duration or 6.0)), 3)
    raw_scenes[target_idx]["start_image_prompt"] = img_prompt
    raw_scenes[target_idx]["video_prompt"] = vid_prompt

    # 씬 시간 재계산
    curr_t = 0.0
    for sc in raw_scenes:
        dur = max(1.0, float(sc.get("target_duration", 6.0)))
        sc["start"] = round(curr_t, 3)
        sc["end"] = round(curr_t + dur, 3)
        sc["duration_frames"] = max(24, int(round(dur * 24)))
        curr_t += dur

    video_scenes_path.write_text(json.dumps(raw_scenes, ensure_ascii=False, indent=2), encoding="utf-8")


def split_raw_script_into_studio_scenes(
    project_dir: Path,
    raw_script: str,
    default_duration: float,
    include_voiceover: bool,
    generate_ai_prompts: bool,
    settings: AppSettings,
    style_hint: str | None = None,
) -> None:
    """
    사용자가 스튜디오에서 전체 대본(줄바꿈 구분)을 입력하면 씬별로 분할하고
    선택한 비주얼 스타일의 이미지 프롬프트 + Veo 3.1 한국어 더빙 비디오 프롬프트를 일괄 생성합니다.
    """
    lines = [ln.strip() for ln in raw_script.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("대본 내용을 한 줄 이상 입력해주세요.")

    dur = max(2.0, float(default_duration or 6.0))
    scenes_input: list[dict] = []
    for idx, line in enumerate(lines):
        scenes_input.append({
            "scene_id": idx + 1,
            "narration": line,
            "target_duration": dur,
            "start_image_prompt": "",
            "video_prompt": "",
        })

    save_studio_scenes_for_project(project_dir, scenes_input)

    if generate_ai_prompts:
        for idx, line in enumerate(lines):
            generate_studio_scene_prompt_from_narration(
                project_dir=project_dir,
                scene_id=idx + 1,
                narration=line,
                target_duration=dur,
                include_voiceover=include_voiceover,
                style_hint=style_hint,
                settings=settings,
            )


def apply_bulk_style_to_studio_scenes(
    project_dir: Path,
    style_hint: str,
    include_voiceover: bool,
    settings: AppSettings,
    style_id: str | None = None,
) -> None:
    """
    현재 프로젝트의 모든 씬 프롬프트를 사용자가 선택한 새로운 비주얼 스타일(예: 일본 빈티지 애니 -> 클레이 점토 -> AI 실사 합성 등)로 일괄 재작성합니다.
    """
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다. 먼저 씬을 추가해주세요.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))

    # 프로젝트 기본 스타일로도 저장 (새로 만드는 씬에 적용)
    write_production_settings(project_dir, default_style_id=style_id, default_style_hint=style_hint)

    # 🎬 씬 구조 대본 씬(주인공 행동/카메라가 있는 씬)은 행동·카메라를 살려 프롬프트를 다시 만듦
    if any(sc.get("character_action") or sc.get("camera_action") for sc in raw_scenes):
        from app.production.structured_scenes import generate_prompts_for_scenes

        for sc in raw_scenes:
            sc["style_hint"] = style_hint
            sc["style_id"] = style_id or "custom"
        prompts = generate_prompts_for_scenes(project_dir, raw_scenes, settings)
        for sc in raw_scenes:
            img, vid = prompts[int(sc["scene_id"])]
            sc["start_image_prompt"] = img
            sc["video_prompt"] = vid
        video_scenes_path.write_text(json.dumps(raw_scenes, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    for sc in raw_scenes:
        sc_id = int(sc.get("scene_id", 0))
        narration = str(sc.get("narration", "")).strip()
        dur = float(sc.get("target_duration", 6.0))
        if sc_id > 0:
            generate_studio_scene_prompt_from_narration(
                project_dir=project_dir,
                scene_id=sc_id,
                narration=narration,
                target_duration=dur,
                include_voiceover=include_voiceover,
                style_hint=style_hint,
                settings=settings,
            )


def _extract_character_vision_dna(
    image_path: Path,
    settings: AppSettings,
    user_hint: str | None = None,
) -> str:
    """
    OpenAI Vision(gpt-4o-mini)으로 주인공 레퍼런스 이미지를 분석하여
    모든 씬 프롬프트에 일관되게 주입할 영문 주인공 외모/복장 DNA 문장을 추출합니다.
    """
    if user_hint and user_hint.strip() and not settings.openai_api_key:
        return user_hint.strip()

    if not settings.openai_api_key or not image_path.exists():
        return (user_hint or "Consistent main protagonist from the reference image").strip()

    try:
        b64_data = base64.b64encode(image_path.read_bytes()).decode("ascii")
        client = OpenAI(api_key=settings.openai_api_key)
        hint_note = f"\nUser note: {user_hint.strip()}" if user_hint and user_hint.strip() else ""
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Describe this main character's exact visual appearance in one concise English phrase "
                                "(gender/age, exact hairstyle & hair color, eye/facial features, exact clothing/outfit & colors, key accessories) "
                                f"so an image generator can keep 100% character consistency across scenes.{hint_note}\n"
                                "Output ONLY the English character description phrase, nothing else."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64_data}"},
                        },
                    ],
                }
            ],
            temperature=0.2,
            max_tokens=150,
        )
        extracted = resp.choices[0].message.content.strip().strip('"')
        if extracted:
            return extracted
    except Exception:
        pass

    return (user_hint or "Consistent main protagonist from the reference image").strip()


def save_character_reference_image(
    project_dir: Path,
    data_url: str,
    description: str | None,
    settings: AppSettings,
    scene_id: int | None = None,
) -> None:
    """
    사용자가 업로드한 이미지(Base64 data URL)를:
    - scene_id가 없으면 프로젝트 전체 공통 주인공(character_ref.png)으로 저장 + Vision 외모 DNA 추출
    - scene_id가 있으면 해당 씬 전용 예제/참조 이미지(scenes/scene_XX_ref.png)로 저장
    """
    if "," in data_url:
        _, b64_part = data_url.split(",", 1)
    else:
        b64_part = data_url

    img_bytes = base64.b64decode(b64_part)
    if len(img_bytes) < 50:
        raise ValueError("유효하지 않은 이미지 데이터입니다.")

    if scene_id is not None and scene_id > 0:
        scenes_dir = project_dir / SCENES_DIR_NAME
        scenes_dir.mkdir(parents=True, exist_ok=True)
        target_p = scenes_dir / f"scene_{scene_id:02d}_ref.png"
        target_p.write_bytes(img_bytes)
        return

    char_ref_p = project_dir / CHARACTER_REF_FILENAME
    char_ref_p.write_bytes(img_bytes)

    dna = _extract_character_vision_dna(char_ref_p, settings, description)
    meta_p = project_dir / CHARACTER_META_FILENAME
    meta_p.write_text(json.dumps({"description": dna}, ensure_ascii=False, indent=2), encoding="utf-8")


def generate_character_reference_image(
    project_dir: Path,
    prompt: str,
    model_name: str,
    style_hint: str | None,
    settings: AppSettings,
) -> None:
    """
    주인공 외모 설명(한글/영문)을 입력받아 마스터 주인공 캐릭터 이미지(character_ref.png)를 AI로 먼저 생성하고 고정합니다.
    """
    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("생성할 주인공 설명을 입력해주세요.")

    style_str = (style_hint or "").strip() or "Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic"
    en_char_desc = clean_prompt

    if settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Translate and expand the user's character description into a precise English visual character sheet prompt "
                            "(single solo main protagonist portrait, clear face, hairstyle, and signature outfit, centered in 9:16 vertical portrait, strictly NO text, NO letters). "
                            "Output ONLY the English description."
                        ),
                    },
                    {"role": "user", "content": f"Style: {style_str}\nCharacter: {clean_prompt}"},
                ],
                temperature=0.3,
            )
            en_char_desc = resp.choices[0].message.content.strip()
        except Exception:
            pass

    full_img_prompt = f"{style_str}. Solo character portrait reference of main protagonist: {en_char_desc}. Strictly NO text, NO letters."
    char_ref_p = project_dir / CHARACTER_REF_FILENAME

    generated = False
    if model_name != "dall-e-3":
        try:
            img_url = _run_higgsfield_generate(
                job_type=model_name or "nano_banana_pro",
                prompt=full_img_prompt,
                aspect_ratio="9:16",
                resolution="2k" if "gpt" in model_name or "seedream" in model_name else "1k",
            )
            r = httpx.get(img_url, timeout=90.0)
            if r.status_code == 200:
                char_ref_p.write_bytes(r.content)
                generated = True
        except Exception:
            pass

    if not generated and settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            image_resp = client.images.generate(
                model="dall-e-3",
                prompt=full_img_prompt[:950],
                size="1024x1792",
                quality="standard",
                n=1,
            )
            dalle_url = image_resp.data[0].url
            if dalle_url:
                r = httpx.get(dalle_url, timeout=60.0)
                if r.status_code == 200:
                    char_ref_p.write_bytes(r.content)
                    generated = True
        except Exception:
            pass

    if not generated:
        _generate_fallback_clay_image(char_ref_p, 0, full_img_prompt, is_final=False)

    dna = _extract_character_vision_dna(char_ref_p, settings, en_char_desc)
    meta_p = project_dir / CHARACTER_META_FILENAME
    meta_p.write_text(json.dumps({"description": dna}, ensure_ascii=False, indent=2), encoding="utf-8")


def set_character_reference_from_scene(
    project_dir: Path,
    scene_id: int,
    description: str | None,
    settings: AppSettings,
) -> None:
    """
    특정 씬의 생성된 시작 이미지(scene_XX_start.png)가 마음에 들 때,
    그 이미지를 프로젝트 전체 공통 주인공 레퍼런스(character_ref.png)로 즉시 지정합니다.
    """
    scenes_dir = project_dir / SCENES_DIR_NAME
    scene_img = scenes_dir / f"scene_{scene_id:02d}_start.png"
    if not scene_img.exists():
        raise FileNotFoundError(f"Scene {scene_id}의 시작 이미지가 없습니다.")

    char_ref_p = project_dir / CHARACTER_REF_FILENAME
    char_ref_p.write_bytes(scene_img.read_bytes())

    dna = _extract_character_vision_dna(char_ref_p, settings, description)
    meta_p = project_dir / CHARACTER_META_FILENAME
    meta_p.write_text(json.dumps({"description": dna}, ensure_ascii=False, indent=2), encoding="utf-8")


def delete_character_reference(
    project_dir: Path,
    scene_id: int | None = None,
) -> None:
    if scene_id is not None and scene_id > 0:
        ref_p = project_dir / SCENES_DIR_NAME / f"scene_{scene_id:02d}_ref.png"
        if ref_p.exists():
            ref_p.unlink()
        return

    for fname in (CHARACTER_REF_FILENAME, CHARACTER_META_FILENAME):
        p = project_dir / fname
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass


