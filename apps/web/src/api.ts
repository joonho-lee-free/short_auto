import type {
  AspectRatio,
  ProductionState,
  SceneStructurePatch,
  Project,
  ProjectKind,
  ProjectResponse,
  ProjectsResponse,
  ReferenceCandidate,
  ReferenceSearchPayload,
  ReferenceState,
  ScriptCandidate,
  ScriptsState,
  SettingsStatus,
  SubtitleStyle,
  TtsValidationResult,
  UpdateProjectPayload,
  VoiceRole
} from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const maxRetries = 25;
  let lastError: Error | null = null;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      const response = await fetch(path, {
        ...init,
        headers: {
          "Content-Type": "application/json",
          ...init?.headers
        }
      });

      if (response.status === 502 || response.status === 503 || response.status === 504) {
        if (attempt < maxRetries) {
          await new Promise((resolve) => setTimeout(resolve, 1200));
          continue;
        }
      }

      if (!response.ok) {
        const detail = await response.text();
        // 새로 생긴 기능인데 API 서버가 예전 코드로 돌고 있으면 경로 자체가 없어서 404 "Not Found"
        if (response.status === 404 && /^\s*\{\s*"detail"\s*:\s*"Not Found"\s*\}\s*$/.test(detail)) {
          throw new Error("API 서버에 이 기능이 아직 없어요 — 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)");
        }
        throw new Error(detail || `Request failed with ${response.status}`);
      }

      return (await response.json()) as T;
    } catch (err) {
      lastError = err instanceof Error ? err : new Error(String(err));
      const isNetworkOrGateway =
        lastError.message.includes("502") ||
        lastError.message.includes("503") ||
        lastError.message.includes("504") ||
        lastError.message.includes("Failed to fetch") ||
        lastError.message.includes("NetworkError");
      if (isNetworkOrGateway && attempt < maxRetries) {
        await new Promise((resolve) => setTimeout(resolve, 1200));
        continue;
      }
      throw lastError;
    }
  }

  throw lastError ?? new Error("API 서버에 연결할 수 없습니다.");
}

export function fetchProjects(): Promise<readonly Project[]> {
  return request<ProjectsResponse>("/api/projects").then((data) => data.projects);
}

export function getProject(projectId: string): Promise<Project> {
  return request<ProjectResponse>(`/api/projects/${encodeURIComponent(projectId)}`).then((data) => data.project);
}

export function createProject(projectTitle: string, kind: ProjectKind = "auto", channel = "", caseTemplate = ""): Promise<Project> {
  return request<ProjectResponse>("/api/projects", {
    method: "POST",
    body: JSON.stringify({ project_title: projectTitle, kind, channel, case_template: caseTemplate })
  }).then((data) => data.project);
}

/** 📺 채널 프리셋 목록 (assets/channels/<채널>/preset) */
export function fetchChannelPresets(): Promise<string[]> {
  return request<{ channels: string[] }>("/api/projects/channels").then((data) => data.channels);
}

/** 프로젝트 대분류 바꾸기 (자동 / 쇼츠템플릿 / 쇼츠) */
export function setProjectKind(projectId: string, kind: ProjectKind): Promise<Project> {
  return request<ProjectResponse>(`/api/projects/${encodeURIComponent(projectId)}/kind`, {
    method: "PATCH",
    body: JSON.stringify({ kind })
  }).then((data) => data.project);
}

export function fetchSettingsStatus(): Promise<SettingsStatus> {
  return request<SettingsStatus>("/api/settings/status");
}

export function updateProject(projectId: string, payload: UpdateProjectPayload): Promise<Project> {
  return request<ProjectResponse>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload)
  }).then((data) => data.project);
}

/** 📁 이 프로젝트 폴더 이름을 프로젝트명에 맞춤 (outputs/YYMMDD_HHMM_프로젝트명) */
export function renameProjectFolder(projectId: string): Promise<{ project: Project; old_project_id: string }> {
  return requestOnce<{ project: Project; old_project_id: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/rename-folder`,
    { method: "POST" }
  );
}

export interface RenameAllFoldersResult {
  renamed: { old: string; new: string; title: string }[];
  failed: { old: string; title: string; error: string }[];
  projects: Project[];
}

/** 📁 모든 프로젝트 폴더 이름을 프로젝트명으로 정리 */
export function renameAllProjectFolders(): Promise<RenameAllFoldersResult> {
  return requestOnce<RenameAllFoldersResult>("/api/projects/rename-folders", { method: "POST" });
}

/** 폴더 이름(프로젝트 id)이 바뀌면 이 브라우저에 저장된 화면 설정(접기 상태 등)도 새 이름으로 옮김 */
export function migrateLocalProjectKeys(oldId: string, newId: string): void {
  if (!oldId || !newId || oldId === newId) return;
  try {
    const keys: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.endsWith(`_${oldId}`)) keys.push(k);
    }
    for (const k of keys) {
      const v = localStorage.getItem(k);
      const nk = k.slice(0, k.length - oldId.length) + newId;
      if (v !== null && localStorage.getItem(nk) === null) localStorage.setItem(nk, v);
      localStorage.removeItem(k);
    }
  } catch {
    /* 저장소를 못 쓰면 그냥 넘어감 */
  }
}

export function fetchReferenceState(projectId: string): Promise<ReferenceState> {
  return request<ReferenceState>(`/api/projects/${encodeURIComponent(projectId)}/reference`);
}

export function searchReferences(
  projectId: string,
  payload: ReferenceSearchPayload
): Promise<{ candidates: readonly ReferenceCandidate[] }> {
  return request<{ candidates: readonly ReferenceCandidate[] }>(
    `/api/projects/${encodeURIComponent(projectId)}/reference/search`,
    {
      method: "POST",
      body: JSON.stringify(payload)
    }
  );
}

export function addDirectReference(
  projectId: string,
  url: string
): Promise<{ candidate: ReferenceCandidate; candidates: readonly ReferenceCandidate[] }> {
  return request<{ candidate: ReferenceCandidate; candidates: readonly ReferenceCandidate[] }>(
    `/api/projects/${encodeURIComponent(projectId)}/reference/direct`,
    {
      method: "POST",
      body: JSON.stringify({ url })
    }
  );
}

export function selectReference(
  projectId: string,
  videoId: string
): Promise<{ selected_reference: ReferenceCandidate }> {
  return request<{ selected_reference: ReferenceCandidate }>(
    `/api/projects/${encodeURIComponent(projectId)}/reference/select`,
    {
      method: "POST",
      body: JSON.stringify({ video_id: videoId })
    }
  );
}

export function extractReferenceAudio(projectId: string): Promise<{ audio_path: string }> {
  return request<{ audio_path: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/reference/audio/extract`,
    { method: "POST" }
  );
}

export function runReferenceStt(projectId: string): Promise<{ reference_script: string }> {
  return request<{ reference_script: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/reference/stt`,
    { method: "POST" }
  );
}

export function runReferenceAnalysis(
  projectId: string
): Promise<Pick<ReferenceState, "analysis" | "analysis_markdown">> {
  return request<Pick<ReferenceState, "analysis" | "analysis_markdown">>(
    `/api/projects/${encodeURIComponent(projectId)}/reference/analyze`,
    { method: "POST" }
  );
}

export function fetchScriptsState(projectId: string): Promise<ScriptsState> {
  return request<ScriptsState>(`/api/projects/${encodeURIComponent(projectId)}/scripts`);
}

export function generateScriptCandidates(
  projectId: string,
  feedback?: string
): Promise<{ candidates: readonly ScriptCandidate[] }> {
  return request<{ candidates: readonly ScriptCandidate[] }>(
    `/api/projects/${encodeURIComponent(projectId)}/scripts/candidates`,
    {
      method: "POST",
      body: JSON.stringify({ feedback: feedback ?? "" })
    }
  );
}

export function selectScriptCandidate(
  projectId: string,
  candidateId: string
): Promise<{ selected_candidate: ScriptCandidate }> {
  return request<{ selected_candidate: ScriptCandidate }>(
    `/api/projects/${encodeURIComponent(projectId)}/scripts/select`,
    {
      method: "POST",
      body: JSON.stringify({ candidate_id: candidateId })
    }
  );
}

export function finalizeScript(
  projectId: string,
  feedback: string
): Promise<{
  selected_candidate_id: string;
  feedback: string;
  final_script: string;
  tts_validation: TtsValidationResult;
}> {
  return request<{
    selected_candidate_id: string;
    feedback: string;
    final_script: string;
    tts_validation: TtsValidationResult;
  }>(`/api/projects/${encodeURIComponent(projectId)}/scripts/finalize`, {
    method: "POST",
    body: JSON.stringify({ feedback })
  });
}

export function fetchProductionState(projectId: string): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production`);
}

export function generateTtsAudio(projectId: string): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/tts`, {
    method: "POST"
  });
}

export function alignSubtitlesAndScenes(projectId: string): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/align`, {
    method: "POST"
  });
}

export function generateConcepts(projectId: string): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/concepts`, {
    method: "POST"
  });
}

export function generateSceneImage(
  projectId: string,
  sceneId: number,
  model: string = "nano_banana_pro"
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/image?model=${encodeURIComponent(model)}`,
    { method: "POST" }
  );
}

export function generateAllSceneImages(
  projectId: string,
  model: string = "nano_banana_pro"
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/images?model=${encodeURIComponent(model)}`,
    { method: "POST" }
  );
}

export function generateSceneVideo(
  projectId: string,
  sceneId: number,
  model: string = "grok_video_v15_lite",
  duration: number = 5,
  multiShots: boolean = false,
  matchPrevFrame: boolean = true,
  includeVoiceover: boolean = false
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/video?model=${encodeURIComponent(model)}&duration=${duration}&multi_shots=${multiShots}&match_prev_frame=${matchPrevFrame}&include_voiceover=${includeVoiceover}`,
    { method: "POST" }
  );
}

export function passContinuityToNext(
  projectId: string,
  sceneId: number
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/pass-next`,
    { method: "POST" }
  );
}

export function renderShorts(projectId: string, title?: string): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/render`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(title !== undefined ? { title } : {})
    }
  );
}

export function renderStudioShorts(projectId: string, title?: string): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/studio/render`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(title !== undefined ? { title } : {})
    }
  );
}

export function saveStudioScenes(
  projectId: string,
  scenes: readonly {
    scene_id: number;
    narration: string;
    target_duration: number;
    start_image_prompt: string;
    video_prompt: string;
  }[]
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/studio/scenes`,
    {
      method: "POST",
      body: JSON.stringify({ scenes })
    }
  );
}

export function generateStudioSceneAutoPrompt(
  projectId: string,
  sceneId: number,
  narration: string,
  targetDuration: number = 6,
  includeVoiceover: boolean = true,
  styleHint?: string
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/studio/scenes/${sceneId}/auto-prompt`,
    {
      method: "POST",
      body: JSON.stringify({
        narration,
        target_duration: targetDuration,
        include_voiceover: includeVoiceover,
        style_hint: styleHint
      })
    }
  );
}

export function splitScriptToStudioScenes(
  projectId: string,
  rawScript: string,
  defaultDuration: number = 6,
  includeVoiceover: boolean = true,
  generateAiPrompts: boolean = true,
  styleHint?: string
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/studio/split-script`,
    {
      method: "POST",
      body: JSON.stringify({
        raw_script: rawScript,
        default_duration: defaultDuration,
        include_voiceover: includeVoiceover,
        generate_ai_prompts: generateAiPrompts,
        style_hint: styleHint
      })
    }
  );
}

export function applyStudioBulkStyle(
  projectId: string,
  styleHint: string,
  includeVoiceover: boolean = true,
  styleId?: string
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/studio/apply-style`,
    {
      method: "POST",
      body: JSON.stringify({
        style_hint: styleHint,
        include_voiceover: includeVoiceover,
        style_id: styleId
      })
    }
  );
}

/** 씬 카드 구조 항목(제목/영상 길이/나레이션/주인공 행동/카메라/스타일) 수정 */
export function updateSceneStructure(
  projectId: string,
  sceneId: number,
  patch: SceneStructurePatch
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/structure`,
    { method: "PUT", body: JSON.stringify(patch) }
  );
}

/** 프로젝트 화면비 / 기본 스타일 저장 */
export function updateProductionSettings(
  projectId: string,
  payload: {
    aspect_ratio?: AspectRatio;
    image_aspect?: "9:16" | "1:1";
    default_style_id?: string;
    default_style_hint?: string;
    image_model?: string;
    video_model?: string;
    image_global_prompt?: string;
    video_global_prompt?: string;
    world_setting?: string;
    image_style_directive?: string;
    video_style_directive?: string;
    style_directive_enabled?: boolean;
    tts_speed?: number;
    voice_roles?: readonly VoiceRole[];
    ambient_volume?: number;
    tts_engine?: string;
    tts_voice?: string;
    tts_instructions?: string;
    subtitle_style?: Partial<SubtitleStyle>;
  }
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/settings`,
    { method: "PUT", body: JSON.stringify(payload) }
  );
}

export interface SettingsSource {
  project_id: string;
  project_title: string;
  default_style_id: string;
  default_style_hint: string;
  image_model: string;
  video_model: string;
  tts_voice: string;
  world_setting: string;
  customized: boolean;
  mtime: number;
}

/** 📥 제작 설정을 불러올 수 있는 다른 프로젝트 목록 */
export function listSettingsSources(projectId: string): Promise<{ sources: SettingsSource[] }> {
  return requestOnce<{ sources: SettingsSource[] }>(
    `/api/projects/${encodeURIComponent(projectId)}/production/settings/sources`
  );
}

/** 📥 다른 프로젝트의 제작 설정 불러오기 (sourceProjectId 없으면 마지막으로 직접 저장한 설정) */
export function loadLastProductionSettings(projectId: string, sourceProjectId?: string): Promise<ProductionState> {
  const q = sourceProjectId ? `?source_project_id=${encodeURIComponent(sourceProjectId)}` : "";
  return requestOnce<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/settings/load-last${q}`,
    { method: "POST" }
  );
}

/** 🗑️ 프로젝트 삭제 (폴더는 outputs/_휴지통 으로 이동) */
export function deleteProject(projectId: string): Promise<{ deleted: string; moved_to: string; projects: Project[] }> {
  return requestOnce<{ deleted: string; moved_to: string; projects: Project[] }>(
    `/api/projects/${encodeURIComponent(projectId)}`,
    { method: "DELETE" }
  );
}

/** 최종 대본 직접 수정/붙여넣기 저장 (씬 구조 대본이면 씬 카드도 다시 만듦) */
export function saveFinalScript(
  projectId: string,
  finalScript: string,
  rebuildScenes: boolean = true
): Promise<{ final_script: string; tts_validation: TtsValidationResult }> {
  return request<{ final_script: string; tts_validation: TtsValidationResult }>(
    `/api/projects/${encodeURIComponent(projectId)}/scripts/final`,
    {
      method: "PUT",
      body: JSON.stringify({ final_script: finalScript, rebuild_scenes: rebuildScenes })
    }
  );
}

export function regenerateSceneWithFeedback(
  projectId: string,
  sceneId: number,
  feedback: string,
  target: "image" | "video" | "both" | "prompt_only",
  model?: string,
  duration: number = 5,
  multiShots: boolean = false,
  matchPrevFrame: boolean = true
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/feedback-regenerate`,
    {
      method: "POST",
      body: JSON.stringify({
        feedback,
        target,
        model,
        duration,
        multi_shots: multiShots,
        match_prev_frame: matchPrevFrame,
      }),
    }
  );
}

export function updateScenePrompts(
  projectId: string,
  sceneId: number,
  startImagePrompt?: string,
  videoPrompt?: string,
  narration?: string,
  targetDuration?: number
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/prompts`,
    {
      method: "PUT",
      body: JSON.stringify({
        start_image_prompt: startImagePrompt,
        video_prompt: videoPrompt,
        narration,
        target_duration: targetDuration,
      }),
    }
  );
}

export function uploadCharacterReference(
  projectId: string,
  dataUrl: string,
  description?: string,
  sceneId?: number
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/character-ref/upload`,
    {
      method: "POST",
      body: JSON.stringify({
        data_url: dataUrl,
        description,
        scene_id: sceneId,
      }),
    }
  );
}

export function generateCharacterReference(
  projectId: string,
  prompt: string,
  model: string = "nano_banana_pro",
  styleHint?: string
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/character-ref/generate`,
    {
      method: "POST",
      body: JSON.stringify({
        prompt,
        model,
        style_hint: styleHint,
      }),
    }
  );
}

export function setCharacterReferenceFromScene(
  projectId: string,
  sceneId: number,
  description?: string
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/character-ref/from-scene`,
    {
      method: "POST",
      body: JSON.stringify({
        scene_id: sceneId,
        description,
      }),
    }
  );
}

// 🛍️ 쇼핑 쇼츠에서 넘어온 씬: 참고 이미지(원본 대표 장면 / 상품 사진 / 직접 올리기) · 배경 · 만들기/건너뛰기
export function listProductRefs(projectId: string): Promise<{ items: { name: string; url: string }[] }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/production/product-refs`);
}

/** ✂️ 원본 프레임 편집 모드: 1초 샘플 · 고르기 · 편집 · 시작 이미지로 */
/** 🔍 더 촘촘히 캡쳐 (0.5 · 0.25초 간격) */
export function densifyGuideSamples(projectId: string, sceneId: number, step: number): Promise<{ items: { name: string; t: number; url: string; custom?: boolean }[] }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/guide-samples/dense`, { method: "POST", body: JSON.stringify({ step }) });
}
export function listGuideSamples(projectId: string, sceneId: number): Promise<{ items: { name: string; t: number; url: string; custom?: boolean }[] }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/guide-samples`);
}
/** 🗑 1초 샘플 · 📸 캡쳐 장면 지우기 (샷·구도 참고로 쓰는 중이면 먼저 빠짐) */
export function deleteGuideSample(projectId: string, sceneId: number, name: string): Promise<ProductionState> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/guide-samples/delete`, { method: "POST", body: JSON.stringify({ name }) });
}
export function pickGuideFrame(projectId: string, sceneId: number, name: string | null): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/guide-pick`, {
    method: "POST", body: JSON.stringify({ name })
  });
}
export function editGuideFrame(projectId: string, sceneId: number, instruction: string): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/frame-edit`, {
    method: "POST", body: JSON.stringify({ instruction })
  });
}
export function applyFrameEdit(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/frame-edit/use`, { method: "POST" });
}
export function discardFrameEdit(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/frame-edit`, { method: "DELETE" });
}

/** 🎞️ 씬 안의 샷 */
const shotBase = (projectId: string, sceneId: number) => `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}`;
export const shotApi = {
  toggle: (p: string, s: number, name: string) => request<ProductionState>(`${shotBase(p, s)}/shots/toggle`, { method: "POST", body: JSON.stringify({ name }) }),
  /** ✏️ 한국어 움직임 설명 직접 고치기 → 영어 영상 지시로 자동 번역 */
  motionText: (p: string, s: number, shot: number | null, text: string) =>
    request<ProductionState>(`${shotBase(p, s)}/motion-text`, { method: "PUT", body: JSON.stringify({ shot, text }) }),
  restorePrompt: (p: string, s: number, shot: number | null) =>
    request<ProductionState>(`${shotBase(p, s)}/prompt-restore`, { method: "POST", body: JSON.stringify({ shot }) }),
  split: (p: string, s: number, t: number) => request<ProductionState>(`${shotBase(p, s)}/shots/split`, { method: "POST", body: JSON.stringify({ t }) }),
  mergeNext: (p: string, s: number, k: number) => request<ProductionState>(`${shotBase(p, s)}/shots/${k}/merge-next`, { method: "POST" }),
  clear: (p: string, s: number) => request<ProductionState>(`${shotBase(p, s)}/shots`, { method: "DELETE" }),
  update: (p: string, s: number, k: number, body: { frame?: string; prompt?: string }) =>
    request<ProductionState>(`${shotBase(p, s)}/shots/${k}`, { method: "PUT", body: JSON.stringify(body) }),
  edit: (p: string, s: number, k: number, instruction: string) =>
    request<ProductionState>(`${shotBase(p, s)}/shots/${k}/edit`, { method: "POST", body: JSON.stringify({ instruction }) }),
  useEdit: (p: string, s: number, k: number) => request<ProductionState>(`${shotBase(p, s)}/shots/${k}/use-edit`, { method: "POST" }),
  video: (p: string, s: number, k: number, model: string) =>
    request<ProductionState>(`${shotBase(p, s)}/shots/${k}/video`, { method: "POST", body: JSON.stringify({ model }) }),
  endFrame: (p: string, s: number, k: number, instruction: string) =>
    request<ProductionState>(`${shotBase(p, s)}/shots/${k}/end-frame`, { method: "POST", body: JSON.stringify({ instruction }) }),
  stitch: (p: string, s: number) => request<ProductionState>(`${shotBase(p, s)}/shots/stitch`, { method: "POST" }),
  /** 🎞 동작 줄: 샷 시작~끝 사이 캡쳐 */
  motionFrames: (p: string, s: number, k: number) =>
    request<{ items: { t: number; name: string; url: string }[] }>(`${shotBase(p, s)}/shots/${k}/motion-frames`),
  /** ▶ 끝 장면 편집 결과 → 이 샷 클립의 끝 프레임 */
  endUse: (p: string, s: number, k: number) => request<ProductionState>(`${shotBase(p, s)}/shots/${k}/end-use`, { method: "POST" }),
  /** 🔗 다음 샷과 이어짐(next) ↔ ✂️ 컷(cut) */
  link: (p: string, s: number, k: number, link: "next" | "cut") =>
    request<ProductionState>(`${shotBase(p, s)}/shots/${k}/link`, { method: "PUT", body: JSON.stringify({ link }) }),
  /** 📸 원본 컷 영상에서 멈춘 순간 → add(새 샷) · start(샷 k 시작) · end(샷 k 끝) · end_clear(끝 지정 해제) */
  capture: (p: string, s: number, t: number, mode: "add" | "start" | "end" | "end_clear", shot?: number) =>
    request<ProductionState>(`${shotBase(p, s)}/shots/capture`, { method: "POST", body: JSON.stringify({ t, mode, shot: shot ?? null }) }),
  motion: (p: string, s: number, shot: number | null) =>
    request<ProductionState>(`${shotBase(p, s)}/motion`, { method: "POST", body: JSON.stringify({ shot }) }),
};

/** 🧽 원본 대표 장면의 자막·글자만 AI로 지움 (선택, 이미지 1장 크레딧) → 글자 지운 장면이 참고 이미지가 됨 */
/** 📼 원본 컷 → 글자 처리 → 씬 영상 */
export function makeGuideVideo(projectId: string, sceneId: number, fix: import("./types").TextFix): Promise<ProductionState> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/guide-video`, { method: "POST", body: JSON.stringify(fix) });
}
export function clearGuideVideo(projectId: string, sceneId: number): Promise<ProductionState> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/guide-video`, { method: "DELETE" });
}
export function eraseSceneText(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/erase-text`, { method: "POST" });
}

export function setShopReference(
  projectId: string,
  sceneId: number,
  body: { source: "guide" | "guide_clean" | "product" | "upload"; name?: string; data_url?: string }
): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/shop-reference`, {
    method: "POST",
    body: JSON.stringify(body)
  });
}

export function clearShopReference(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/shop-reference`, {
    method: "DELETE"
  });
}

export function setShopSceneFields(projectId: string, sceneId: number, body: { background?: string; skip?: boolean; emphasis?: { text: string; pos?: string; color?: string; size?: number }; card?: { type: string; title: string; sub: string } }): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/shop-fields`, {
    method: "PUT",
    body: JSON.stringify(body)
  });
}

export function deleteCharacterReference(
  projectId: string,
  sceneId?: number
): Promise<ProductionState> {
  const query = sceneId !== undefined ? `?scene_id=${sceneId}` : "";
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/character-ref${query}`,
    {
      method: "DELETE",
    }
  );
}

// ---------------------------------------------------------------------------
// 🎭 조연 캐릭터
// ---------------------------------------------------------------------------

export function createSupportingCharacter(
  projectId: string,
  payload: { name: string; description?: string; model?: string; style_hint?: string; data_url?: string }
): Promise<ProductionState> {
  // AI 생성은 오래 걸려서 자동 재시도하면 같은 조연을 두 번 만들려다 실패함 → 한 번만 보냄
  return requestOnce<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/characters`, {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function regenerateSupportingCharacter(
  projectId: string,
  charId: string,
  payload: { description?: string; model?: string; style_hint?: string; data_url?: string }
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/characters/${encodeURIComponent(charId)}/regenerate`,
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export function updateSupportingCharacter(
  projectId: string,
  charId: string,
  payload: { name?: string; description?: string; dna?: string }
): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/characters/${encodeURIComponent(charId)}`,
    { method: "PUT", body: JSON.stringify(payload) }
  );
}

export function deleteSupportingCharacter(projectId: string, charId: string): Promise<ProductionState> {
  return request<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/characters/${encodeURIComponent(charId)}`,
    { method: "DELETE" }
  );
}

/** 스타일 · 주인공 · 화면비 · 이미지/비디오 모델을 전체 씬에 일괄 적용 (프롬프트 재생성) */
export function applyAllScenes(
  projectId: string,
  payload: {
    style_id?: string;
    style_hint?: string;
    aspect_ratio?: AspectRatio;
    image_model?: string;
    video_model?: string;
    image_global_prompt?: string;
    video_global_prompt?: string;
    world_setting?: string;
    image_style_directive?: string;
    video_style_directive?: string;
    style_directive_enabled?: boolean;
  }
): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/apply-all`, {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

/** 현재 최종 대본을 피드백대로 수정 */
export function reviseFinalScript(projectId: string, feedback: string): Promise<{ final_script: string }> {
  return request<{ final_script: string }>(`/api/projects/${encodeURIComponent(projectId)}/scripts/revise`, {
    method: "POST",
    body: JSON.stringify({ feedback })
  });
}

/** 새 대본 만들기: "verbatim" = 📋 원문 그대로 씬 대본으로 옮기기 (기본), "ai" = ✍️ 흥행 공식으로 AI가 새로 쓰기 */
export type NewScriptMode = "verbatim" | "ai" | "reference";
export function createNewScript(
  projectId: string,
  instruction: string,
  mode: NewScriptMode = "verbatim"
): Promise<{ final_script: string; title: string }> {
  // 오래 걸려도 같은 요청을 두 번 보내지 않게 한 번만
  return requestOnce<{ final_script: string; title: string }>(`/api/projects/${encodeURIComponent(projectId)}/scripts/new`, {
    method: "POST",
    body: JSON.stringify({ instruction, mode })
  });
}

/** 최종 대본을 바로 이전 버전으로 되돌리기 */
export function undoFinalScript(projectId: string): Promise<{ final_script: string }> {
  return request<{ final_script: string }>(`/api/projects/${encodeURIComponent(projectId)}/scripts/undo`, {
    method: "POST"
  });
}

/** 이 씬 나레이션만 성우 음성으로 생성 */
export function generateSceneVoice(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/voice`, {
    method: "POST"
  });
}

/** 씬 영상 + 나레이션 + 자막 완성 미리보기 다시 만들기 */
export function buildScenePreview(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/preview`, {
    method: "POST"
  });
}

/** 선택한 성우 목소리 + 톤 지시문으로 샘플 음성 만들기 → 재생 URL */
export function generateVoiceSample(
  projectId: string,
  payload: { voice?: string; instructions?: string; text?: string; speed?: number }
): Promise<{ url: string }> {
  return request<{ url: string }>(`/api/projects/${encodeURIComponent(projectId)}/production/voice-sample`, {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

/** 씬 이미지 직접 업로드 (start = 시작 이미지 교체, opening = 오프닝 첫 프레임) */
export function uploadSceneImage(
  projectId: string,
  sceneId: number,
  kind: "start" | "opening",
  dataUrl: string
): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/upload-image`, {
    method: "POST",
    body: JSON.stringify({ kind, data_url: dataUrl })
  });
}

/** 직접 올린 오프닝 이미지 삭제 */
export function deleteSceneOpening(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/opening`, {
    method: "DELETE"
  });
}

/** 🎬 씬 1 ~ 마지막 씬 (영상+성우+자막)을 mp4 한 개로 합치기 */
export function mergeAllScenes(projectId: string): Promise<ProductionState> {
  return request<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production/merge-all`, {
    method: "POST"
  });
}

/** 💬 현재 자막 스타일로 실제 FFmpeg 샘플 화면 만들기 → 이미지 URL */
export function renderSubtitleSample(projectId: string, text?: string): Promise<{ url: string }> {
  return request<{ url: string }>(`/api/projects/${encodeURIComponent(projectId)}/production/subtitle-sample`, {
    method: "POST",
    body: JSON.stringify({ text })
  });
}

// ── ➕ 씬 추가 · 📤 완성 영상 교체 · 📚 자주 쓰는 씬 ─────────────────────────

export interface LibraryClip {
  readonly id: string;
  readonly name: string;
  readonly duration: number;
  readonly has_audio: boolean;
  readonly created_at: string;
}

async function postForm<T>(path: string, form: FormData): Promise<T> {
  const response = await fetch(path, { method: "POST", body: form });
  if (!response.ok) {
    const detail = await response.text();
    let msg = detail;
    try {
      msg = (JSON.parse(detail) as { detail?: string }).detail ?? detail;
    } catch {
      // 그대로
    }
    throw new Error(msg || `Request failed with ${response.status}`);
  }
  return (await response.json()) as T;
}

const prodBase = (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}/production`;

/** ➕ 새 씬 추가 (afterSceneId 다음, null이면 맨 끝 / 0이면 맨 앞) */
/** 한 번만 보내는 요청 (씬 추가처럼 두 번 보내면 안 되는 작업 — 연결이 끊겨도 자동 재전송하지 않음) */
async function requestOnce<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  const text = await response.text();
  if (!response.ok) {
    let msg = text;
    try {
      const parsed = JSON.parse(text) as { detail?: unknown };
      if (typeof parsed.detail === "string") msg = parsed.detail;
    } catch {
      // 그대로
    }
    throw new Error(msg || `Request failed with ${response.status}`);
  }
  return JSON.parse(text) as T;
}

/** 🗑️ 씬 삭제 */
export function deleteScene(projectId: string, sceneId: number): Promise<ProductionState> {
  return requestOnce<ProductionState>(`${prodBase(projectId)}/scenes/${sceneId}`, { method: "DELETE" });
}

export function insertScene(
  projectId: string,
  payload: {
    after_scene_id: number | null;
    title?: string;
    duration?: number;
    narration?: string;
    character_action?: string;
    camera_action?: string;
  }
): Promise<ProductionState> {
  return requestOnce<ProductionState>(`${prodBase(projectId)}/scenes/insert`, { method: "POST", body: JSON.stringify(payload) });
}

/** 📤 이 씬 영상을 내 영상으로 교체 */
export function uploadSceneVideo(
  projectId: string,
  sceneId: number,
  file: File,
  opts: { finished: boolean; saveToLibrary: boolean; libraryName: string }
): Promise<ProductionState> {
  const form = new FormData();
  form.append("file", file);
  form.append("finished", String(opts.finished));
  form.append("save_to_library", String(opts.saveToLibrary));
  form.append("library_name", opts.libraryName);
  return postForm<ProductionState>(`${prodBase(projectId)}/scenes/${sceneId}/upload-video`, form);
}

/** 완성 영상 표시 해제 (합칠 때 다시 나레이션·자막을 입힘) */
export function clearSceneClipMode(projectId: string, sceneId: number): Promise<ProductionState> {
  return request<ProductionState>(`${prodBase(projectId)}/scenes/${sceneId}/clip-mode`, { method: "DELETE" });
}

export function listLibrary(projectId: string): Promise<{ items: LibraryClip[] }> {
  return request<{ items: LibraryClip[] }>(`${prodBase(projectId)}/library`);
}

export function libraryFileUrl(projectId: string, id: string, ext: "mp4" | "jpg"): string {
  return `${prodBase(projectId)}/library/${id}.${ext}`;
}

export function addLibraryClip(projectId: string, file: File, name: string): Promise<{ items: LibraryClip[] }> {
  const form = new FormData();
  form.append("file", file);
  form.append("name", name);
  return postForm<{ items: LibraryClip[] }>(`${prodBase(projectId)}/library`, form);
}

export function deleteLibraryClip(projectId: string, id: string): Promise<{ items: LibraryClip[] }> {
  return request<{ items: LibraryClip[] }>(`${prodBase(projectId)}/library/${id}`, { method: "DELETE" });
}

export function insertLibraryScene(projectId: string, id: string, afterSceneId: number | null): Promise<ProductionState> {
  return requestOnce<ProductionState>(`${prodBase(projectId)}/library/${id}/insert`, {
    method: "POST",
    body: JSON.stringify({ after_scene_id: afterSceneId })
  });
}

// ✨ 직접 스타일 입력 → 이미지/영상 프롬프트 변환 · 내 스타일 저장
export interface StyleConvertResult {
  style_hint: string;
  image_directive: string;
  video_directive: string;
  world_hint: string;
  title: string;
  replaced_names: string[];
  source: "ai" | "fallback";
  warning?: string;
}

export interface SavedStyle {
  id: string;
  name: string;
  source_text: string;
  style_hint: string;
  image_directive: string;
  video_directive: string;
  world_hint: string;
  saved_at: number;
}

export function convertStyle(description: string, useAi = true): Promise<StyleConvertResult> {
  return requestOnce<StyleConvertResult>("/api/style/convert", {
    method: "POST",
    body: JSON.stringify({ description, use_ai: useAi })
  });
}

export function listSavedStyles(): Promise<{ styles: SavedStyle[] }> {
  return request<{ styles: SavedStyle[] }>("/api/style/saved");
}

export function saveStyle(item: Omit<SavedStyle, "id" | "saved_at">): Promise<{ saved: SavedStyle; styles: SavedStyle[] }> {
  return requestOnce<{ saved: SavedStyle; styles: SavedStyle[] }>("/api/style/saved", {
    method: "POST",
    body: JSON.stringify(item)
  });
}

export function deleteSavedStyle(id: string): Promise<{ styles: SavedStyle[] }> {
  return requestOnce<{ styles: SavedStyle[] }>(`/api/style/saved/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export interface SplitImageVideoResult {
  readonly state: ProductionState;
  readonly split: { checked: number; changed_scene_ids: number[]; ai: boolean; warning: string };
}

/** 🔀 전체 씬 이미지/영상 나누기 (이미지칸의 이어지는 동작·사건 → 영상칸, 바뀐 씬만 프롬프트 다시 만듦) */
export function splitImageVideoAllScenes(projectId: string): Promise<SplitImageVideoResult> {
  return requestOnce<SplitImageVideoResult>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/split-image-video`,
    { method: "POST" }
  );
}

// 🔊 효과음 -----------------------------------------------------------------
export interface SfxLibrary { dir: string; items: { name: string; duration: number }[] }
export const sfxApi = {
  list: () => request<SfxLibrary>("/api/sfx"),
  fileUrl: (name: string) => `/api/sfx/file?name=${encodeURIComponent(name)}`,
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return postForm<{ name: string; items: SfxLibrary["items"] }>("/api/sfx/upload", form);
  },
  save: (projectId: string, sceneId: number, items: readonly import("./types").SceneSfx[]) =>
    request<ProductionState>(`${prodBase(projectId)}/scenes/${sceneId}/sfx`, { method: "PUT", body: JSON.stringify({ items }) }),
  measure: (projectId: string, sceneId: number) =>
    request<ProductionState>(`${prodBase(projectId)}/scenes/${sceneId}/sfx/measure`, { method: "POST" }),
};

// ── 🧩 쇼츠템플릿 ⑦ ──────────────────────────────────────────────────────────
export type TemplateTake = {
  id: string; file: string; url: string | null; mode: string; avatar_id: string; resolution: string; duration: number;
  photos: string[]; script: string; scene: string; hook: string; credits?: number | null; created_at?: string;
  guide?: string; product?: string; requests?: string[]; prompt?: string;
};
export type TemplateState = {
  modes: { key: string; label: string }[];
  avatars: { id: string; name: string; gender: string; preview: string }[];
  photos: { name: string; url: string }[];
  requests: { key: string; label: string }[];
  draft: { plan_index: number | null; title: string; format: string; at: string } | null;
  imported: { take_id: string; scenes: number; at: string; first?: number; last?: number; append?: boolean; total?: number } | null;
  defaults: { mode: string; script: string; scene: string; guide: string; hook?: string; product: string; requests: string[];
    resolution: string; duration: number; avatar_id: string; photos: string[] };
  settings: Partial<{ mode: string; avatar_id: string; resolution: string; duration: number; photos: string[]; requests: string[]; product: string }>;
  cost_hint: { resolution: string; duration: number; credits: number }[];
  per_second?: Record<string, number>;
  durations?: number[];
  takes: TemplateTake[];
  selected: string | null;
  reference: { id?: string; status?: string; source?: string; created_at?: string;
    source_codec?: string; source_size?: string; source_secs?: number; used_secs?: number; trimmed?: boolean;
    source_url: string | null; source_name: string | null; own_source: boolean };
};
export type TemplateGeneratePayload = {
  mode: string; avatar_id: string; photos: string[]; script: string; guide: string; hook: string;
  product: string; requests: string[]; resolution: string; duration: number; audio: boolean;
  use_reference: boolean; ref_avatar: boolean;
};
export type TemplatePreview = {
  model: string; aspect_ratio: string; mode: string; mode_label: string; resolution: string; duration: number; audio: boolean;
  credits: number | null; per_second?: number | null; photos: string[]; avatar: string; prompt: string; reference: boolean;
};
const tplBase = (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}/template`;
export const templateApi = {
  get: (projectId: string) => request<TemplateState>(tplBase(projectId)),
  preview: (projectId: string, body: TemplateGeneratePayload) =>
    requestOnce<TemplatePreview>(`${tplBase(projectId)}/preview`, { method: "POST", body: JSON.stringify(body) }),
  balance: () => requestOnce<{ balance?: number | null }>("/api/pricing").then((r) => (typeof r.balance === "number" ? r.balance : null)).catch(() => null),
  // 생성·가져오기는 크레딧·시간이 드니 자동 재시도 없이 한 번만
  generate: (projectId: string, body: TemplateGeneratePayload) =>
    requestOnce<TemplateState>(`${tplBase(projectId)}/generate`, { method: "POST", body: JSON.stringify(body) }),
  select: (projectId: string, takeId: string) =>
    requestOnce<TemplateState>(`${tplBase(projectId)}/select`, { method: "POST", body: JSON.stringify({ take_id: takeId }) }),
  remove: (projectId: string, takeId: string) =>
    requestOnce<TemplateState>(`${tplBase(projectId)}/takes/${encodeURIComponent(takeId)}`, { method: "DELETE" }),
  draft: (projectId: string, plan: { index: number; title: string; format: string; lines: string[]; cta: string; hook: string; guide: string }) =>
    requestOnce<TemplateState>(`${tplBase(projectId)}/draft`, { method: "POST", body: JSON.stringify(plan) }),
  makeReference: (projectId: string, trim = true) =>
    requestOnce<TemplateState>(`${tplBase(projectId)}/reference`, { method: "POST", body: JSON.stringify({ trim }) }),
  uploadReference: (projectId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return postForm<TemplateState>(`${tplBase(projectId)}/reference/upload`, form);
  },
  clearReference: (projectId: string) => requestOnce<TemplateState>(`${tplBase(projectId)}/reference`, { method: "DELETE" }),
  importTake: (projectId: string, takeId: string | null, replace: boolean, append = false) =>
    requestOnce<TemplateState>(`${tplBase(projectId)}/import`, { method: "POST", body: JSON.stringify({ take_id: takeId, replace, append }) }),
};

// ── 🖼️ 이미지로 움직이기 (무료) ──────────────────────────────────────────
const prodBaseSM = (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}/production`;
export const stillMotionApi = {
  make: (projectId: string, sceneId: number, motion: string, strength: string, focus = "center") =>
    requestOnce<ProductionState>(`${prodBaseSM(projectId)}/scenes/${sceneId}/still-motion`, { method: "POST", body: JSON.stringify({ motion, strength, focus, use: true }) }),
  choose: (projectId: string, sceneId: number, choice: "motion" | "video") =>
    requestOnce<ProductionState>(`${prodBaseSM(projectId)}/scenes/${sceneId}/video-choice`, { method: "PUT", body: JSON.stringify({ choice }) }),
  auto: (projectId: string, sceneId: number, prev: string, index: number, strength = "normal") =>
    requestOnce<{ result: { scene_id: number; motion?: string; skipped?: string }; state: ProductionState }>(
      `${prodBaseSM(projectId)}/scenes/${sceneId}/still-motion-auto`, { method: "POST", body: JSON.stringify({ prev, index, strength }) }),
  missing: (projectId: string, strength = "normal") =>
    requestOnce<ProductionState & { still_motion_done: number[] }>(`${prodBaseSM(projectId)}/still-motion-missing`, { method: "POST", body: JSON.stringify({ strength }) }),
};

// ── 🎬 씬별 자막 효과 (이 씬만 다르게) ─────────────────────────────────────
export interface SceneSubtitleFx {
  readonly animation?: "none" | "pop" | "word";
  readonly highlight_color?: string;
  readonly auto_highlight?: boolean;
}
export const sceneSubtitleFxApi = {
  set: (projectId: string, sceneId: number, fx: SceneSubtitleFx) =>
    requestOnce<ProductionState>(`${prodBaseSM(projectId)}/scenes/${sceneId}/subtitle-fx`, { method: "PUT", body: JSON.stringify({ ...fx, rebuild: true }) }),
};

// ── ✂️ 컷 작업실 ─────────────────────────────────────────────────────────────
export interface ClipRoomState {
  readonly folder: string;
  readonly sources: readonly { name: string; url: string }[];
  readonly clips: readonly { name: string; url: string; secs: number; erased: boolean }[];
  readonly added?: string;
  readonly cuts?: number[];
}
type CutFile = { name: string; url: string; secs: number; erased: boolean };
export interface SceneCutState {
  readonly pieces: readonly CutFile[];
  readonly merged: CutFile | null;
  readonly cuts: readonly number[];
}
const crBase = (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}/clip-room`;
const crClip = (projectId: string, name: string) => `${crBase(projectId)}/clips/${encodeURIComponent(name)}`;
export const clipRoomApi = {
  get: (projectId: string) => request<ClipRoomState>(crBase(projectId)),
  cuts: (projectId: string, source: string) => request<ClipRoomState>(`${crBase(projectId)}/cuts?source=${encodeURIComponent(source)}`),
  upload: (projectId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return postForm<ClipRoomState>(`${crBase(projectId)}/source`, form);
  },
  cut: (projectId: string, source: string, t0: number, t1: number) =>
    requestOnce<ClipRoomState>(`${crBase(projectId)}/cut`, { method: "POST", body: JSON.stringify({ source, t0, t1 }) }),
  erase: (projectId: string, name: string, undo = false) => requestOnce<ClipRoomState>(`${crClip(projectId, name)}/erase?undo=${undo}`, { method: "POST" }),
  remove: (projectId: string, name: string) => requestOnce<ClipRoomState>(crClip(projectId, name), { method: "DELETE" }),
  toScene: (projectId: string, name: string, sceneId: number | null) =>
    requestOnce<ClipRoomState>(`${crClip(projectId, name)}/to-scene`, { method: "POST", body: JSON.stringify({ scene_id: sceneId }) }),
  scene: (projectId: string, sceneId: number) => request<SceneCutState>(`${crBase(projectId)}/scene/${sceneId}`),
  addPiece: (projectId: string, sceneId: number, t0: number, t1: number, erase: boolean) =>
    requestOnce<SceneCutState>(`${crBase(projectId)}/scene/${sceneId}/pieces`, { method: "POST", body: JSON.stringify({ t0, t1, erase }) }),
  mergePieces: (projectId: string, sceneId: number, names: string[]) =>
    requestOnce<SceneCutState>(`${crBase(projectId)}/scene/${sceneId}/merge`, { method: "POST", body: JSON.stringify({ names }) }),
  reference: (projectId: string, url: string, append: boolean) =>
    requestOnce<{ made: number; state: ProductionState }>(`${crBase(projectId)}/reference`, { method: "POST", body: JSON.stringify({ url, append }) }),
  openFolder: (projectId: string) => requestOnce<ClipRoomState>(`${crBase(projectId)}/open-folder`, { method: "POST" }),
};
