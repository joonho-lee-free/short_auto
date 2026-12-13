"""🎬 스튜디오(직접 편집) 씬: 저장, 나레이션→프롬프트, 대본 나누기, 스타일 일괄 적용.

service.py 에서 옮겨 옴. service 는 이 이름들을 그대로 다시 내보냄 (예전 import 그대로 동작)."""
from __future__ import annotations

import json
from pathlib import Path

from openai import OpenAI

from app.core.settings import AppSettings
from app.production.project_settings import write_production_settings
from app.production.constants import CHARACTER_META_FILENAME, SCENES_DIR_NAME, VIDEO_SCENES_FILENAME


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
