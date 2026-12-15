export type StepName =
  | "Reference"
  | "STT"
  | "Analysis"
  | "Candidates"
  | "Script"
  | "Production"
  | "Render";

export type StepState = "waiting" | "running" | "succeeded" | "failed";

export type JobState = "pending" | "running" | "succeeded" | "failed";

export interface StepStatus {
  readonly name: StepName;
  readonly state: StepState;
  readonly message: string;
}

export interface JobLog {
  readonly timestamp: string;
  readonly message: string;
}

export interface JobRecord {
  readonly job_id: string;
  readonly job_type: string;
  readonly label: string;
  readonly provider: string | null;
  readonly command: string | null;
  readonly state: JobState;
  readonly created_at: string;
  readonly updated_at: string;
  readonly started_at: string | null;
  readonly ended_at: string | null;
  readonly error_message: string | null;
  readonly input_paths: readonly string[];
  readonly output_paths: readonly string[];
  readonly logs: readonly JobLog[];
}

/** 프로젝트 대분류: auto = ⚡ 자동 워크플로우, manual = 🎬 직접 편집 스튜디오, shop = 🛍️ 쇼핑 쇼츠 */
export type ProjectKind = "auto" | "template" | "shop" | "sample";

export interface Project {
  readonly project_id: string;
  readonly project_title: string;
  readonly display_name: string;
  readonly kind?: ProjectKind;
  /** 🛍️ 쇼츠: 연결된 쇼핑 캠페인 */
  readonly campaign_id?: string | null;
  /** 📺 채널 프리셋 (만들 때 편집 기본틀 복사) */
  readonly channel?: string | null;
  readonly created_at: string;
  readonly updated_at: string;
  readonly current_step: StepName;
  readonly step_statuses: readonly StepStatus[];
  readonly selected_reference_path: string | null;
  readonly selected_candidate_id: string | null;
  readonly settings_snapshot: Readonly<Record<string, unknown>>;
  readonly job_history: readonly JobRecord[];
  readonly generated_files: Readonly<Record<string, string>>;
}

export interface ProjectsResponse {
  readonly projects: readonly Project[];
}

export interface ProjectResponse {
  readonly project: Project;
}

export interface SettingsStatus {
  readonly openai_api_key: boolean;
  readonly youtube_api_key: boolean;
  readonly higgsfield_api_key: boolean;
  readonly qwen3_tts_base_url: string;
  readonly reference_voice_path: string;
  readonly reference_voice_text: boolean;
  readonly bgm_path: string;
  readonly output_dir: string;
  readonly bgm_volume: number;
}

export interface CreateProjectPayload {
  readonly project_title: string;
}

export interface UpdateProjectPayload {
  readonly project_title: string;
}

export interface ReferenceCandidate {
  readonly video_id: string;
  readonly url: string;
  readonly title: string;
  readonly channel_id: string;
  readonly channel_name: string;
  readonly thumbnail_url: string;
  readonly upload_date: string;
  readonly duration_seconds: number;
  readonly view_count: number;
  readonly subscriber_count: number | null;
  readonly source_type: "search" | "direct";
  readonly vs_ratio: number | null;
}

export interface ReferenceState {
  readonly candidates: readonly ReferenceCandidate[];
  readonly selected_reference: ReferenceCandidate | null;
  readonly reference_script: string | null;
  readonly analysis: Readonly<Record<string, unknown>> | null;
  readonly analysis_markdown: string | null;
}

export type DurationFilter =
  | "under_60"
  | "under_120"
  | "under_180"
  | "under_300"
  | "over_300"
  | "all";

export interface ReferenceSearchPayload {
  readonly keyword?: string;
  readonly channel_query?: string;
  readonly published_after?: string;
  readonly published_before?: string;
  readonly duration_filter: DurationFilter;
  readonly max_duration_seconds: number;
  readonly minimum_views: number;
  readonly maximum_subscribers?: number;
  readonly max_results: number;
}

export interface ScriptCandidate {
  readonly candidate_id: string;
  readonly candidate_type: "draft_a" | "draft_b" | "same_topic" | "different_topic";
  readonly title: string;
  readonly title_options?: readonly string[];
  readonly description?: string;
  readonly tags?: string;
  readonly keywords?: string;
  readonly hook: string;
  readonly target_viewer: string;
  readonly why_it_can_work: string;
  readonly main_curiosity_question: string;
  readonly structure_summary: string;
  readonly draft_script: string;
  readonly borrowed_reference_structure: string;
}

export interface TtsValidationResult {
  readonly is_valid: boolean;
  readonly issues: readonly string[];
}

export interface ScriptsState {
  readonly candidates: readonly ScriptCandidate[];
  readonly selected_candidate: ScriptCandidate | null;
  readonly final_script: string | null;
  readonly feedback: string;
  readonly tts_validation: TtsValidationResult | null;
  readonly final_title?: string;
  readonly final_source?: string;
  readonly history_count?: number;
}

export interface SceneTextBlock {
  readonly text: string;
  readonly start: number;
  readonly end: number;
}

export interface SceneItem {
  readonly scene_id: number;
  readonly start: number;
  readonly end: number;
  readonly duration_frames: number;
  readonly text_blocks: readonly SceneTextBlock[];
}

export interface ContinuityState {
  readonly camera: string;
  readonly subject_state: string;
  readonly lighting: string;
  readonly handoff_description: string;
  readonly prev_final_frame_url: string | null;
}

export interface VideoSceneItem {
  readonly scene_id: number;
  readonly target_duration: number;
  readonly start: number;
  readonly end: number;
  readonly duration_frames: number;
  readonly narration: string;
  readonly start_image_prompt: string;
  readonly start_image_url: string | null;
  readonly ref_image_url?: string | null;
  readonly video_prompt: string;
  readonly generated_video_url: string | null;
  readonly final_frame_url: string | null;
  readonly continuity: ContinuityState;
  readonly is_locked: boolean;
  readonly last_feedback?: string | null;
  readonly last_image_feedback?: string | null;
  readonly last_video_feedback?: string | null;
  // 씬 구조 대본 항목
  readonly title?: string;
  readonly video_duration?: number | null;
  readonly character_action?: string;
  readonly camera_action?: string;
  readonly style_id?: string | null;
  readonly style_hint?: string | null;
  readonly voice_duration?: number | null;
  readonly voice_url?: string | null;
  /** 이 씬에 등장하는 조연 id (null/undefined = 이름으로 자동 판별) */
  readonly character_ids?: readonly string[] | null;
  readonly image_model?: string | null;
  readonly video_model?: string | null;
  /** 📐 이 씬 이미지 비율 (null = 전체 기본값) */
  readonly image_aspect?: ImageAspect | null;
  readonly use_protagonist?: boolean;
  readonly preview_url?: string | null;
  /** 이 씬만 다른 성우 목소리 (null = 프로젝트 기본) */
  readonly tts_voice?: string | null;
  readonly voice_role?: string | null;
  readonly voice_speed?: number | null;
  /** 실제로 쓰는 목소리 {voice, speed, role_name} */
  readonly voice_effective?: { readonly voice: string; readonly speed: number; readonly role_name?: string | null } | null;
  /** 목소리 설정·나레이션이 바뀌어 음성을 다시 만들어야 함 */
  readonly voice_stale?: boolean;
  /** 합친 결과(미리보기) 상태 */
  readonly preview_has_voice?: boolean | null;
  readonly preview_has_subtitles?: boolean | null;
  readonly preview_stale?: boolean;
  /** 업로드한 영상: finished = 완성 영상(자체 소리, 나레이션·자막 안 입힘) / video = 화면만 교체 */
  readonly clip_mode?: "finished" | "video" | null;
  readonly clip_name?: string | null;
  /** 직접 올린 오프닝 이미지 (영상 첫 프레임) */
  readonly opening_image_url?: string | null;
  /** 합치기 체크박스: 성우 / 자막 넣기 (기본 true) */
  readonly merge_voice?: boolean;
  /** 🌊 영상 원래 소리를 나레이션 밑에 섞기 (기본 켬) */
  readonly merge_ambient?: boolean;
  /** 이 씬 영상에 원래 소리가 있는지 */
  readonly video_has_audio?: boolean | null;
  readonly preview_has_ambient?: boolean | null;
  // 🛍️ 쇼핑 쇼츠(벤치마킹)에서 넘어온 씬
  /** 참고 이미지 역할: composition = 구도 참고(원본 대표 장면·직접 올린 사진), product = 상품 사진 */
  readonly ref_role?: "composition" | "product" | string | null;
  readonly ref_source?: string | null;
  /** 원본 대표 장면 (참고용 — 결과물엔 안 들어감) */
  readonly guide_frame_url?: string | null;
  /** ▶ 원본 컷 영상 조각 (참고용) */
  readonly guide_clip_url?: string | null;
  /** 🧽 글자 지운 원본 대표 장면 (참고용) */
  readonly guide_clean_url?: string | null;
  /** ✂️ 원본 프레임 편집 모드 */
  readonly guide_sel_url?: string | null;
  readonly guide_sel?: string | null;
  readonly frame_edit_url?: string | null;
  readonly frame_edit_default?: string | null;
  readonly frame_edit?: { instruction?: string; at?: string } | null;
  readonly start_source?: string | null;
  /** 🎞️ 씬 안의 샷 (씬 개수는 그대로, 샷 클립을 이어 붙여 씬 영상으로) */
  readonly shots?: readonly SceneShot[] | null;
  /** 🪄 원본 동작 (한국어) — 영상 지시문은 video_prompt */
  readonly motion_ko?: string | null;
  readonly shot_edit_default?: string | null;
  readonly background?: string;
  readonly guide_text?: {
    screen?: string; camera?: string; action?: string; role?: string; speech?: string;
    onscreen?: string; position?: string; ours?: string; t0?: number | null; t1?: number | null;
    /** 참고용 원문 · 🇰🇷 번역 */
    speech_original?: string; speech_ko?: string; onscreen_original?: string; onscreen_ko?: string; has_text?: boolean;
  } | null;
  readonly skip?: boolean;
  /** ✨ 화면 강조 문구 — 합치기 때 이 씬이 나오는 동안만 화면에 입힘 */
  readonly emphasis?: SceneEmphasis | null;
  /** 🏷️ 모션 카드 — 합치기 때 이 씬 시작에 얹음 */
  readonly card?: SceneCard | null;
  /** 🔊 효과음 — 대사 속 단어에 붙음 */
  readonly sfx?: readonly SceneSfx[] | null;
  readonly sfx_resolved?: readonly SceneSfxResolved[] | null;
  /** 💬 auto = 자동 나누기 · manual = 직접 고침 · outdated = 고쳤지만 나레이션이 바뀌어 자동으로 돌아감 */
  readonly subtitle_state?: "auto" | "manual" | "outdated" | null;
  /** 🎬 이 씬만 자막 효과 (없는 항목 = 전체 자막 설정 따름) */
  readonly subtitle_fx?: { readonly animation?: "none" | "pop" | "word"; readonly highlight_color?: string; readonly auto_highlight?: boolean } | null;
  /** 🖼️ 이미지 무빙 */
  readonly still_motion?: {
    readonly choice: "motion" | "video" | null;
    readonly has_motion: boolean;
    readonly has_video: boolean;
    readonly motion?: string | null;
    readonly strength?: string | null;
    readonly focus?: string | null;
    readonly stale?: boolean;
  } | null;
  /** 📼 "guide" = 원본 컷으로 만든 씬 영상 */
  readonly video_source?: string | null;
  /** 🧩 템플릿 영상 목소리를 씬별로 잘라 쓴 나레이션 (🎙️ 나레이션 다시 생성하면 우리 성우로 바뀜) */
  readonly voice_from_video?: boolean | null;
  readonly text_fix?: TextFix | null;
  readonly text_fix_default?: TextFix | null;
  readonly guide_video_secs?: number | null;
  readonly merge_subtitles?: boolean;
}

export interface SupportingCharacter {
  readonly id: string;
  readonly name: string;
  readonly description: string;
  readonly dna: string;
  readonly image_url: string | null;
}

export type ImageAspect = "9:16" | "1:1";
export type AspectRatio = "9:16" | "16:9";

export interface SceneStructurePatch {
  readonly title?: string;
  readonly video_duration?: number;
  readonly narration?: string;
  readonly character_action?: string;
  readonly camera_action?: string;
  readonly style_id?: string;
  readonly style_hint?: string;
  readonly character_ids?: readonly string[];
  readonly auto_characters?: boolean;
  readonly use_protagonist?: boolean;
  /** "" = 프로젝트 기본 목소리로 */
  readonly tts_voice?: string;
  /** 🎭 목소리 역할 id ("" = 역할 없음) */
  readonly voice_role?: string;
  /** 🎚️ 이 씬만 말하기 속도 (0 = 역할·프로젝트 속도) */
  readonly voice_speed?: number;
  readonly rebuild_prompts?: boolean;
  readonly rebuild_voice?: boolean;
  /** 나레이션이 바뀌어도 ✏️ 직접 고친 자막 유지 */
  readonly keep_subtitles?: boolean;
}

export interface ConceptKit {
  readonly visual_style: string;
  readonly color_and_lighting: string;
  readonly core_objects: readonly string[];
  readonly camera_composition: string;
  readonly continuity_rules: readonly string[];
}

export interface ProductionState {
  readonly has_audio: boolean;
  readonly audio_filename: string | null;
  readonly duration_seconds: number | null;
  readonly has_scene_data: boolean;
  readonly scene_count: number;
  readonly scenes: readonly SceneItem[];
  readonly has_concept_kit?: boolean;
  readonly concept_kit?: ConceptKit | null;
  readonly has_video_scenes?: boolean;
  readonly video_scene_count?: number;
  readonly video_scenes?: readonly VideoSceneItem[];
  readonly has_final_video?: boolean;
  readonly final_video_url?: string | null;
  /** 🎬 전체 씬 합치기 결과 (씬 1~끝 → mp4 1개) */
  readonly merged_video_url?: string | null;
  readonly merged_info?: MergedInfo | null;
  readonly subtitle_style?: SubtitleStyle | null;
  readonly has_character_ref?: boolean;
  readonly character_ref_url?: string | null;
  readonly character_description?: string | null;
  readonly aspect_ratio?: AspectRatio;
  /** 📐 씬 이미지 기본 비율 */
  readonly image_aspect?: ImageAspect;
  /** 1:1 소재의 윗선 (화면 높이 %) */
  readonly square_top_pct?: number | null;
  readonly default_style_id?: string;
  readonly default_style_hint?: string;
  readonly is_structured_script?: boolean;
  readonly supporting_characters?: readonly SupportingCharacter[];
  readonly image_model?: string;
  readonly video_model?: string;
  readonly image_global_prompt?: string;
  readonly video_global_prompt?: string;
  readonly world_setting?: string;
  readonly image_style_directive?: string;
  readonly video_style_directive?: string;
  readonly style_directive_enabled?: boolean;
  readonly tts_engine?: string;
  readonly tts_voice?: string;
  readonly tts_instructions?: string;
  /** 🎚️ 프로젝트 기본 말하기 속도 (1.0~3.0) */
  readonly tts_speed?: number;
  /** 🎭 목소리 역할 (나레이터 / 여주 / 남주 …) */
  readonly voice_roles?: readonly VoiceRole[];
  /** 🌊 영상 원래 소리 볼륨 (0~100 %) */
  readonly ambient_volume?: number;
  readonly applied_settings?: {
    readonly world_setting?: string;
    readonly aspect_ratio?: AspectRatio;
    readonly default_style_id?: string;
    readonly default_style_hint?: string;
    readonly image_model?: string;
    readonly video_model?: string;
  } | null;
}



export interface MergedInfo {
  readonly scene_count?: number;
  readonly still_scenes?: readonly number[];
  readonly duration?: number;
  readonly stale?: boolean;
  /** 합친 씬 번호 (합친 순서) */
  readonly order?: readonly number[];
  readonly excluded?: readonly number[];
  readonly has_title?: boolean;
}

/** 💬 자막 스타일 (크기·외곽선은 화면 짧은 변 1080px 기준) */
export interface SubtitleStyle {
  readonly position: "bottom" | "middle" | "top";
  readonly offset_pct: number | null;
  readonly font: string;
  readonly size: number;
  readonly bold: boolean;
  readonly color: string;
  readonly outline: number;
  readonly outline_color: string;
  readonly shadow: number;
  readonly box: boolean;
  readonly box_color: string;
  readonly box_opacity: number;
  readonly max_chars: number;
  /** 한 화면 자막 줄 수 */
  readonly lines?: 1 | 2;
  /** 자간 (1/1000 em, -50 = 5% 좁게) */
  readonly letter_spacing?: number;
  /** 자막 나누기: phrase = 말 끊기는 곳에서 짧게 한 줄씩 (기본) / fill = 화면 가득 1~2줄 */
  readonly split_mode?: "phrase" | "fill";
  /** 짧게 끊기일 때 한 화면 최대 글자 수 */
  readonly phrase_chars?: number;
  /** 직접 지정한 자막 중심 위치 (화면 %) — null이면 위/가운데/아래 사용 */
  readonly pos_x?: number | null;
  readonly pos_y?: number | null;
  /** ✨ 강조 단어 (*단어* · 숫자 자동) 색·크기(%) */
  readonly highlight_color?: string;
  readonly highlight_scale?: number;
  readonly auto_highlight?: boolean;
  /** 💥 자막 등장: none · pop(화면마다 톡) · word(단어가 하나씩) */
  readonly animation?: "none" | "pop" | "word";
  /** (서버 계산) 폰트 줄 높이 비율 — 미리보기 줄 간격을 실제 영상과 맞춤 */
  readonly line_ratio?: number;
}

/** 🎭 목소리 역할 (제작 설정) */
export interface VoiceRole {
  readonly id: string;
  readonly name: string;
  readonly voice: string;
  readonly speed: number;
  readonly instructions: string;
}

export interface SceneCard {
  readonly type: "place" | "person" | "slogan" | "rank";
  readonly title: string;
  readonly sub: string;
}

export interface SceneEmphasis {
  readonly text: string;
  readonly pos: "top" | "middle" | "bottom";
  readonly color: string;
  readonly size: number;
}

export interface SceneShot {
  readonly k: number;
  readonly t0: number;
  readonly t1: number;
  readonly frame?: string | null;
  readonly prompt?: string;
  readonly motion_ko?: string;
  readonly secs?: number | null;
  readonly frame_url?: string | null;
  readonly start_url?: string | null;
  readonly edit_url?: string | null;
  readonly video_url?: string | null;
  /** 마지막 샷의 끝 장면 (원본 끝 장면 편집) */
  readonly end_url?: string | null;
  readonly has_end?: boolean;
  readonly model?: string;
  /** 📸 끝 지점을 따로 찍었으면 그 시각 (없으면 다음 샷 시작 = t1) */
  readonly end_t?: number | null;
  /** 📸 원본에서 캡쳐한 끝 장면 (편집 전) */
  readonly end_src_url?: string | null;
  /** ✂️ 끝 장면 편집 결과 (▶ 끝 이미지로 보내기 전 후보) */
  readonly end_edit_url?: string | null;
  /** 다음 샷과의 관계: next(🔗 이어짐 — 끝 = 다음 샷 시작) | cut(✂️ 컷 — 끝은 따로) | last */
  readonly link?: "next" | "cut" | "last";
}

/** 🔊 씬 효과음 하나: 내 효과음 폴더의 파일을 대사의 글자(단어)에 붙임 */
export interface SceneSfx {
  readonly id: string;
  readonly file: string;
  readonly char: number;
  readonly text: string;
  readonly occ?: number;
  readonly edge: "start" | "end";
  readonly offset: number;
  readonly volume: number;
}
export interface SceneSfxResolved {
  readonly id: string;
  readonly file: string;
  readonly t: number | null;
  readonly at: number | null;
  readonly method: "measured" | "estimated" | null;
  readonly status: "ok" | "missing" | "no_voice";
  readonly volume: number;
}

/** 📼 원본 컷 글자 처리: cover(가리기) · blur(흐리게) · erase(번지게 지우기) · none(그대로). 네모는 0~1 비율 [x, y, w, h] */
export interface TextFix {
  readonly mode: "cover" | "blur" | "erase" | "none";
  readonly boxes: readonly (readonly number[])[];
  readonly color: string;
  readonly opacity: number;
}
