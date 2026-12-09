from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SceneTextBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = ""
    start: float = 0.0
    end: float = 0.0


class SceneItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scene_id: int
    start: float
    end: float
    duration_frames: int
    text_blocks: list[SceneTextBlock] = Field(default_factory=list)


class ContinuityState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    camera: str = ""
    subject_state: str = ""
    lighting: str = ""
    handoff_description: str = ""
    prev_final_frame_url: str | None = None


class VideoSceneItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scene_id: int
    target_duration: float
    start: float
    end: float
    duration_frames: int
    narration: str
    start_image_prompt: str
    start_image_url: str | None = None
    ref_image_url: str | None = None
    video_prompt: str = ""
    generated_video_url: str | None = None
    final_frame_url: str | None = None
    continuity: ContinuityState = Field(default_factory=ContinuityState)
    is_locked: bool = False
    last_feedback: str | None = None
    last_image_feedback: str | None = None
    last_video_feedback: str | None = None

    # 씬 구조 대본 항목 (씬 제목 / 영상 길이 / 주인공 행동 / 카메라 / 스타일)
    title: str = ""
    video_duration: float | None = None
    character_action: str = ""
    camera_action: str = ""
    style_id: str | None = None
    style_hint: str | None = None
    # 씬 단위 성우 음성 (scenes/scene_XX_voice.wav)
    voice_duration: float | None = None
    voice_url: str | None = None
    # 이 씬에 등장하는 조연 id 목록 (None이면 이름으로 자동 판별)
    character_ids: list[str] | None = None
    # 씬 음성을 만든 나레이션 (같으면 음성 재사용)
    voice_text: str | None = None
    # 일괄 적용된 이미지/비디오 생성 모델
    image_model: str | None = None
    video_model: str | None = None
    # 📐 이 씬 이미지 비율 "9:16" / "1:1" (None이면 전체 기본값)
    image_aspect: str | None = None
    # 이 씬 이미지에 주인공을 넣을지 (기본: 넣음)
    use_protagonist: bool = True
    # 나레이션 + 자막을 입힌 씬 완성 미리보기
    preview_url: str | None = None
    # 이 씬만 다른 성우 목소리 (None이면 프로젝트 기본 목소리)
    tts_voice: str | None = None
    # 🎭 이 씬 목소리 역할 id (제작 설정의 voice_roles) / 🎚️ 이 씬만 말하기 속도
    voice_role: str | None = None
    voice_speed: float | None = None
    # 실제로 쓰는 목소리 설정 {voice, speed, role_name} / 설정이 바뀌어 음성을 다시 만들어야 하는지
    voice_effective: dict | None = None
    voice_stale: bool = False
    # 음성을 만들 때의 성우 설정 (엔진|목소리|톤)
    voice_sig: str | None = None
    # 합친 결과(미리보기) 상태: 성우/자막 포함 여부, 영상·음성이 바뀌어 다시 합쳐야 하는지
    preview_has_voice: bool | None = None
    preview_has_subtitles: bool | None = None
    preview_stale: bool = False
    # 업로드한 영상: "finished" = 완성 영상(자체 소리, 나레이션·자막 안 입힘), "video" = 화면만 교체
    clip_mode: str | None = None
    clip_name: str | None = None
    # 사용자가 직접 올린 오프닝 이미지 (영상 첫 프레임으로 우선 사용)
    opening_image_url: str | None = None
    # 합치기 체크박스: 성우 / 자막 넣기 (끄면 길이·타이밍은 그대로 두고 무음 / 자막 없이 합침)
    merge_voice: bool = True
    merge_subtitles: bool = True
    # 🌊 영상 원래 소리(파도·바람 등)를 나레이션 밑에 섞기 (기본 켬)
    merge_ambient: bool = False  # 🌊 영상 원래 소리 섞기 (기본 꺼짐, 씬 카드에서 켠 씬만)
    # 이 씬 영상에 원래 소리가 있는지 / 지금 합친 결과에 원래 소리가 들어갔는지
    video_has_audio: bool | None = None
    preview_has_ambient: bool | None = None
    # 🛍️ 쇼핑 쇼츠(벤치마킹)에서 넘어온 씬
    # 참고 이미지(scene_XX_ref.png)의 역할: composition = 구도 참고(원본 대표 장면·직접 올린 사진), product = 상품 사진, None = 주인공/예제
    ref_role: str | None = None
    ref_source: str | None = None  # guide / product:<파일> / upload
    guide_frame_url: str | None = None  # 원본 대표 장면 (참고용 — 결과물엔 안 들어감)
    guide_clip_url: str | None = None  # ▶ 원본 컷 영상 조각 (참고용)
    guide_clean_url: str | None = None  # 🧽 글자 지운 원본 대표 장면 (참고용)
    guide_sel_url: str | None = None  # 1초 샘플에서 고른 원본 장면 (구도 참고 자리)
    guide_sel: str | None = None  # 고른 1초 샘플 파일 이름
    frame_edit_url: str | None = None  # ✂️ 원본 프레임 편집 결과 (후보 — ✅ 시작 이미지로 쓰기 전)
    frame_edit_default: str | None = None  # ✂️ 편집 지시 기본값 (배경 설명 반영)
    frame_edit: dict | None = None  # {instruction, at} 마지막 편집 지시
    start_source: str | None = None  # 시작 이미지 출처 (frame_edit = 원본 프레임 편집)
    shots: list[dict] | None = None  # 🎞️ 씬 안의 샷 [{k, t0, t1, frame, prompt, motion_ko, secs, frame_url, start_url, edit_url, video_url}]
    motion_ko: str | None = None  # 🪄 원본 동작 (한국어) — 영상 지시문은 video_prompt
    shot_edit_default: str | None = None  # 샷 편집 기본 지시 (글씨 지우고 배경만)
    background: str = ""  # 배경 설명
    guide_text: dict | None = None  # 원본 컷 참고 {screen, camera, action, role, speech, onscreen, position, ours, t0, t1}
    skip: bool = False  # 이 씬은 만들지 않음 (일괄 생성에서 빠짐)
    voice_from_video: bool | None = None  # 🧩 템플릿 영상 목소리를 씬별로 잘라 쓴 나레이션 (여백 없음)
    video_source: str | None = None  # "guide" = 📼 원본 컷으로 만든 씬 영상
    text_fix: dict | None = None  # 📼 글자 처리 {mode, boxes, color, opacity}
    text_fix_default: dict | None = None
    guide_video_secs: float | None = None
    sfx: list[dict] | None = None  # 🔊 효과음 [{id, file, char, text, occ, edge, offset, volume}] — 대사 속 단어에 붙음
    sfx_resolved: list[dict] | None = None  # 🔊 효과음마다 실제 시각 {id, t, method, status}
    # 💬 씬 자막 상태: auto(자동 나누기) · manual(직접 고침) · outdated(고쳤지만 나레이션이 바뀌어 자동으로 돌아감)
    subtitle_state: str | None = None
    # 🖼️ 이미지 무빙: {choice: motion|video, has_motion, has_video, motion, strength, stale}
    still_motion: dict | None = None
    subtitle_fx: dict | None = None  # 🎬 이 씬만 자막 효과 {animation, highlight_color, auto_highlight} — 없는 항목은 전체 따름
    emphasis: dict | None = None  # ✨ 화면 강조 문구 {text, pos: top|middle|bottom, color, size} — 합치기 때 이 씬 동안만 입힘
    card: dict | None = None  # 🏷️ 모션 카드 {type: place|person|slogan, title, sub} — 합치기 때 이 씬 시작에 얹음


class UpdateSceneStructureRequest(BaseModel):
    """씬 카드의 구조 항목 수정. None인 항목은 그대로 둡니다."""

    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    video_duration: float | None = None
    narration: str | None = None
    character_action: str | None = None
    camera_action: str | None = None
    style_id: str | None = None
    style_hint: str | None = None
    # 등장 조연 직접 지정 (빈 목록 = 조연 없음). auto_characters=True 이면 이름 자동 판별로 되돌림
    character_ids: list[str] | None = None
    auto_characters: bool = False
    use_protagonist: bool | None = None
    # 이 씬 성우 목소리 ("" = 프로젝트 기본 목소리로 되돌림)
    tts_voice: str | None = None
    # 🎭 목소리 역할 ("" = 역할 없음) / 🎚️ 이 씬만 속도 (0 = 역할·프로젝트 속도)
    voice_role: str | None = None
    voice_speed: float | None = None
    # 행동/카메라/스타일을 바탕으로 이미지·영상 프롬프트를 다시 만들지
    rebuild_prompts: bool = False
    # 나레이션이 바뀌었을 때 이 씬의 성우 음성을 다시 만들지
    rebuild_voice: bool = False
    # 나레이션이 바뀌어도 ✏️ 직접 고친 자막을 그대로 쓸지 (False = 새 나레이션으로 자동 다시 나누기)
    keep_subtitles: bool = False


class SupportingCharacter(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    description: str = ""
    dna: str = ""
    image_url: str | None = None


class SupportingCharacterCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    description: str = ""
    model: str = "nano_banana_pro"
    style_hint: str | None = None
    data_url: str | None = None


class SupportingCharacterUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    description: str | None = None
    dna: str | None = None


class SupportingCharacterRegenerateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description: str | None = None
    model: str = "nano_banana_pro"
    style_hint: str | None = None
    data_url: str | None = None


class ProductionSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    aspect_ratio: str | None = None
    image_aspect: str | None = None
    default_style_id: str | None = None
    default_style_hint: str | None = None
    image_model: str | None = None
    video_model: str | None = None
    image_global_prompt: str | None = None
    video_global_prompt: str | None = None
    world_setting: str | None = None
    image_style_directive: str | None = None
    video_style_directive: str | None = None
    style_directive_enabled: bool | None = None
    tts_engine: str | None = None
    tts_voice: str | None = None
    tts_instructions: str | None = None
    subtitle_style: dict | None = None
    tts_speed: float | None = None
    voice_roles: list[dict] | None = None
    ambient_volume: int | None = None


class InsertSceneRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    after_scene_id: int | None = None
    title: str = ""
    duration: float = 5.0
    narration: str = ""
    character_action: str = ""
    camera_action: str = ""


class InsertLibrarySceneRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    after_scene_id: int | None = None


class SubtitleSampleRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str | None = None
    scene_id: int | None = None


class VoiceSampleRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    voice: str | None = None
    instructions: str | None = None
    text: str | None = None
    speed: float | None = None


class UploadSceneImageRequest(BaseModel):
    """씬 이미지 직접 업로드. kind: start(시작 이미지) | opening(오프닝 첫 프레임)."""

    model_config = ConfigDict(extra="ignore")

    kind: str = "start"
    data_url: str


class ApplyAllScenesRequest(BaseModel):
    """제작 설정을 전체 씬에 일괄 적용."""

    model_config = ConfigDict(extra="ignore")

    style_id: str | None = None
    style_hint: str | None = None
    aspect_ratio: str | None = None
    image_model: str | None = None
    video_model: str | None = None
    image_global_prompt: str | None = None
    video_global_prompt: str | None = None
    world_setting: str | None = None
    image_style_directive: str | None = None
    video_style_directive: str | None = None
    style_directive_enabled: bool | None = None


class FeedbackRegenerateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    feedback: str = ""
    target: str = "image"  # "image" | "video" | "both" | "prompt_only"
    model: str | None = None
    duration: int = 5
    multi_shots: bool = False
    match_prev_frame: bool = True


class UpdateScenePromptsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    start_image_prompt: str | None = None
    video_prompt: str | None = None
    narration: str | None = None
    target_duration: float | None = None


class StudioSceneInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scene_id: int
    narration: str = ""
    target_duration: float = 6.0
    start_image_prompt: str = ""
    video_prompt: str = ""


class SaveStudioScenesRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scenes: list[StudioSceneInput] = Field(default_factory=list)


class StudioAutoPromptRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    narration: str
    target_duration: float = 6.0
    include_voiceover: bool = True
    style_hint: str | None = None


class StudioSplitScriptRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    raw_script: str
    default_duration: float = 6.0
    include_voiceover: bool = True
    generate_ai_prompts: bool = True
    style_hint: str | None = None


class StudioBulkStyleRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    style_hint: str
    style_id: str | None = None
    include_voiceover: bool = True


class CharacterUploadRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    data_url: str
    description: str | None = None
    scene_id: int | None = None


class CharacterGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prompt: str
    model: str = "nano_banana_pro"
    style_hint: str | None = None


class CharacterFromSceneRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scene_id: int
    description: str | None = None


class RenderShortsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str | None = None



class ConceptKit(BaseModel):
    model_config = ConfigDict(extra="ignore")

    visual_style: str = "Japanese vintage retro anime style (80s/90s cel animation), vertical 9:16 portrait"
    color_and_lighting: str = ""
    core_objects: list[str] = Field(default_factory=list)
    camera_composition: str = "9:16 vertical portrait composition, cinematic vintage anime framing"
    continuity_rules: list[str] = Field(default_factory=list)


class ProductionState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    has_audio: bool = False
    audio_filename: str | None = None
    duration_seconds: float | None = None
    has_scene_data: bool = False
    scene_count: int = 0
    scenes: list[SceneItem] = Field(default_factory=list)

    # 비디오 씬 및 연속성 관리
    has_concept_kit: bool = False
    concept_kit: ConceptKit | None = None
    has_video_scenes: bool = False
    video_scene_count: int = 0
    video_scenes: list[VideoSceneItem] = Field(default_factory=list)

    # 주인공 캐릭터 레퍼런스 고정 (Character Consistency Lock)
    has_character_ref: bool = False
    character_ref_url: str | None = None
    character_description: str | None = None

    # 최종 쇼츠 렌더링 결과
    has_final_video: bool = False
    final_video_url: str | None = None
    # 🎬 전체 씬 합치기 결과 (씬 1~끝 영상+성우+자막 → 1개 mp4)
    merged_video_url: str | None = None
    merged_info: dict | None = None

    # 프로젝트 제작 설정 & 씬 구조 대본 여부
    aspect_ratio: str = "9:16"
    # 📐 씬 이미지 기본 비율 / 1:1 소재의 윗선 (화면 높이 %, 세로 화면이 아니면 None)
    image_aspect: str = "9:16"
    square_top_pct: float | None = None
    default_style_id: str = "vintage_anime"
    default_style_hint: str = ""
    is_structured_script: bool = False
    image_model: str = "nano_banana_pro"
    video_model: str = "grok_video_v15_lite"
    image_global_prompt: str = ""
    video_global_prompt: str = ""
    world_setting: str = ""
    image_style_directive: str = ""
    video_style_directive: str = ""
    style_directive_enabled: bool = True
    tts_engine: str = "openai"
    tts_voice: str = "marin"
    tts_instructions: str = ""
    # 🎚️ 말하기 속도 (1.0~3.0) / 🎭 목소리 역할 목록
    tts_speed: float = 1.4
    voice_roles: list[dict] = Field(default_factory=list)
    # 🌊 영상 원래 소리 볼륨 (0~100 %)
    ambient_volume: int = 30
    subtitle_style: dict | None = None
    # 마지막 [전체 씬 일괄 적용] 시점의 설정 (없으면 아직 적용 전)
    applied_settings: dict | None = None

    # 조연 캐릭터 목록 (스토리 일관성 고정)
    supporting_characters: list[SupportingCharacter] = Field(default_factory=list)
