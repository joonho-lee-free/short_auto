"""⏱️ 자막·씬 시간 맞추기: 받아쓰기(STT)로 자막 타이밍을 잡고 씬 길이를 보정.

service.py 에서 옮겨 옴. service 는 이 이름들을 그대로 다시 내보냄 (예전 import 그대로 동작)."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from openai import OpenAI

from app.core.settings import AppSettings
from app.production.models import SceneItem, SceneTextBlock, VideoSceneItem
from app.production.constants import FPS, RAW_STT_FILENAME, SCENE_DATA_FILENAME, SCENE_TRANSITION_KEYWORDS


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
