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


from app.core.media import probe_duration as _get_audio_duration  # noqa: E402

from app.production.constants import (  # noqa: E402,F401  예전 import 그대로
    TTS_AUDIO_FILENAME,
    RAW_STT_FILENAME,
    SCENE_DATA_FILENAME,
    CONCEPT_KIT_FILENAME,
    VIDEO_SCENES_FILENAME,
    CHARACTER_REF_FILENAME,
    CHARACTER_META_FILENAME,
    SCENES_DIR_NAME,
    FPS,
    SPEED_RATE,
    SCENE_TRANSITION_KEYWORDS,
    MODEL_ALIAS_MAP,
    PRODUCT_REF_PREFIX,
)


def _subtitle_style_for_state(style: dict) -> dict:
    """화면 미리보기가 실제 영상과 같은 줄 높이로 그리도록 폰트 줄 높이 비율을 함께 보냅니다."""
    try:
        from app.production.subtitle_style import font_line_ratio

        return {**style, "line_ratio": round(font_line_ratio(style.get("font", ""), bool(style.get("bold", True))), 3)}
    except Exception:
        return style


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


import shutil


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


# 1초 단위 길이를 받는 모델 (Kling O3 3~15초, Grok 1~15초 등) — 요금표 모듈과 같은 목록
from app.production.pricing import EXACT_DURATION_MODELS  # noqa: E402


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


# 하는 일별로 나눈 파일들 (예전처럼 service 에서 import 해도 됨)
from app.production.tts import (  # noqa: E402,F401
    _upload_file_to_gradio,
    _call_gradio_api,
    _get_gradio_result,
    _atempo_chain,
    _change_audio_speed,
    _generate_openai_tts_fallback,
    generate_tts_for_project,
)
from app.production.subtitle_align import (  # noqa: E402,F401
    _refine_stt_text_with_llm,
    align_subtitles_and_scenes_for_project,
    split_script_into_meaningful_scenes,
    calibrate_scenes_with_stt,
)
from app.production.scene_gen import (  # noqa: E402,F401
    _generate_fallback_clay_image,
    _product_ref_images,
    generate_scene_image_for_project,
    exact_clip_seconds,
    generate_scene_video_for_project,
    pass_continuity_frame_to_next_scene,
    refine_and_regenerate_scene,
)
from app.production.studio_scenes import (  # noqa: E402,F401
    save_studio_scenes_for_project,
    generate_studio_scene_prompt_from_narration,
    split_raw_script_into_studio_scenes,
    apply_bulk_style_to_studio_scenes,
)
from app.production.character_ref import (  # noqa: E402,F401
    _extract_character_vision_dna,
    save_character_reference_image,
    generate_character_reference_image,
    set_character_reference_from_scene,
    delete_character_reference,
)
