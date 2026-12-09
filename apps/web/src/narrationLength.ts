/**
 * 🎙️ 나레이션 길이 추정 (공백 포함 글자 수 기준).
 * - 기본 속도: 초당 7자 (공백 포함)
 * - 이 프로젝트에 이미 만든 성우 음성이 있으면 그 실측 속도로 보정 (성우·톤 지시문마다 속도가 달라서)
 */
import type { VideoSceneItem } from "./types";

export const DEFAULT_CHARS_PER_SEC = 7.0;

/** 공백 포함 글자 수 (앞뒤 공백 제외, 연속 공백·줄바꿈은 한 칸으로) */
export function narrationChars(text: string | null | undefined): number {
  return (text ?? "").replace(/\s+/g, " ").trim().length;
}

export interface SpeechRate {
  readonly cps: number;
  /** 보정에 쓴 실측 씬 수 (0 = 기본값) */
  readonly samples: number;
}

/** 성우 음성이 있는 씬들의 실측 속도 (없으면 기본값) */
export function speechRate(scenes: readonly VideoSceneItem[]): SpeechRate {
  let chars = 0;
  let secs = 0;
  let samples = 0;
  for (const sc of scenes) {
    const dur = Number(sc.voice_duration ?? 0);
    const n = narrationChars(sc.narration);
    if (dur > 0.5 && n > 0) {
      chars += n;
      secs += dur;
      samples += 1;
    }
  }
  if (samples === 0 || secs <= 0) return { cps: DEFAULT_CHARS_PER_SEC, samples: 0 };
  return { cps: Math.min(15, Math.max(3, chars / secs)), samples };
}

/** 추정 나레이션 길이(초) */
export function estimateNarrationSecs(text: string | null | undefined, rate: SpeechRate): number {
  const n = narrationChars(text);
  return n > 0 ? n / rate.cps : 0;
}

// ---------------------------------------------------------------------------
// 🎙️ 씬 길이 한 군데에서 계산 (머리글 · 수정 칸 · 비용 칸이 모두 이 값을 씀)
//   - 음성 전: 예상 약 N초 (이 씬 속도 반영) = 글자 수 ÷ (1배속 초당 글자 × 이 씬 속도) + 여백
//   - 음성 후: 씬 길이 N초 (나레이션 실측) = 실제 음성 길이 + 여백 (백엔드 target_duration)
//   - 말 없는 씬: 씬 길이 N초 (말 없음) = 영상 길이 칸
// ---------------------------------------------------------------------------

/** 나레이션 끝난 뒤 여백 (백엔드 VOICE_PAD_SECONDS 와 같게) */
export const VOICE_PAD_SECONDS = 0.35;
/** 1배속 기본 초당 글자 수 (1.4배속이면 초당 7자) */
export const BASE_CPS_AT_1X = 5.0;

let projectBaseCps = BASE_CPS_AT_1X;
let projectBaseSamples = 0;
let projectSpeed = 1.4;

function sceneSpeed(scene: VideoSceneItem): number {
  const s = Number(scene.voice_effective?.speed ?? scene.voice_speed ?? 0);
  return s > 0 ? s : projectSpeed;
}

function hasFreshVoice(scene: VideoSceneItem): boolean {
  return Number(scene.voice_duration ?? 0) > 0 && !scene.voice_stale;
}

/** 이 프로젝트 성우 음성 실측으로 1배속 초당 글자 수를 보정 (ProductionPanel 이 씬 목록을 받을 때마다 부름) */
export function calibrateSceneLengths(scenes: readonly VideoSceneItem[], ttsSpeed?: number | null): void {
  if (ttsSpeed && ttsSpeed > 0) projectSpeed = ttsSpeed;
  let chars = 0;
  let weighted = 0;
  let samples = 0;
  for (const sc of scenes) {
    const dur = Number(sc.voice_duration ?? 0);
    const n = narrationChars(sc.narration);
    if (hasFreshVoice(sc) && dur > 0.5 && n > 0) {
      chars += n;
      weighted += dur * sceneSpeed(sc);
      samples += 1;
    }
  }
  projectBaseCps = samples > 0 && weighted > 0 ? Math.min(12, Math.max(2, chars / weighted)) : BASE_CPS_AT_1X;
  projectBaseSamples = samples;
}

export interface SceneLength {
  readonly secs: number;
  /** measured = 음성 실측, estimate = 음성 전 예상, silent = 말 없는 씬 */
  readonly kind: "measured" | "estimate" | "silent";
  /** 화면에 그대로 쓰는 문구 */
  readonly label: string;
  /** 짧은 문구 (머리글 칩) */
  readonly short: string;
  readonly speed: number;
  readonly samples: number;
}

function fmt(secs: number): string {
  return (Math.round(secs * 10) / 10).toFixed(1);
}

/** 이 씬 길이. narrationOverride: 수정 칸에서 고치는 중인 나레이션 (있으면 그 글로 예상) */
export function sceneLength(scene: VideoSceneItem, narrationOverride?: string): SceneLength {
  const speed = sceneSpeed(scene);
  const text = narrationOverride ?? scene.narration ?? "";
  const edited = narrationOverride !== undefined && narrationOverride.trim() !== (scene.narration ?? "").trim();
  if (!edited && hasFreshVoice(scene) && narrationChars(text) > 0) {
    const pad = scene.voice_from_video ? 0 : VOICE_PAD_SECONDS;  // 템플릿 목소리 조각은 여백 없이 이어 붙음
    const secs = Number(scene.target_duration) > 0 ? Number(scene.target_duration) : Number(scene.voice_duration) + pad;
    return { secs, kind: "measured", label: `씬 길이 ${fmt(secs)}초 (나레이션 실측)`, short: `🎙️ ${fmt(secs)}초 실측`, speed, samples: projectBaseSamples };
  }
  const n = narrationChars(text);
  if (n > 0) {
    const secs = n / (projectBaseCps * speed) + VOICE_PAD_SECONDS;
    return { secs, kind: "estimate", label: `예상 약 ${fmt(secs)}초 (이 씬 속도 ${speed}배 반영)`, short: `🎙️ 예상 약 ${fmt(secs)}초`, speed, samples: projectBaseSamples };
  }
  const v = Number(scene.video_duration ?? 0) > 0 ? Number(scene.video_duration) : Math.max(4, Math.round(Number(scene.target_duration) || 4));
  return { secs: v, kind: "silent", label: `씬 길이 ${fmt(v)}초 (말 없음 · 영상 길이 칸)`, short: `🎬 ${fmt(v)}초 (말 없음)`, speed, samples: projectBaseSamples };
}

/** 사람이 읽는 계산 근거 (머리글 칩 마우스 올리면) */
export function sceneLengthDetail(scene: VideoSceneItem): string {
  const L = sceneLength(scene);
  if (L.kind === "measured" && scene.voice_from_video) return `🧩 템플릿 목소리 ${fmt(Number(scene.voice_duration))}초 (🎙️ 음성 다시 만들면 우리 성우로 교체)`;
  if (L.kind === "measured") return `실제 성우 음성 ${fmt(Number(scene.voice_duration))}초 + 여백 ${VOICE_PAD_SECONDS}초`;
  if (L.kind === "estimate") {
    return `공백 포함 ${narrationChars(scene.narration)}자 ÷ 초당 ${fmt(projectBaseCps * L.speed)}자(1배속 ${fmt(projectBaseCps)}자 × ${L.speed}배) + 여백 ${VOICE_PAD_SECONDS}초` +
      (projectBaseSamples > 0 ? ` · 이 프로젝트 성우 음성 ${projectBaseSamples}개 실측 속도로 보정` : " · 기본 속도 (성우 음성을 만들면 실측으로 보정돼요)") +
      (scene.voice_stale ? " · 나레이션·목소리가 바뀌어 음성을 다시 만들어야 해요" : "");
  }
  return "나레이션이 없어서 영상 길이 칸 값으로 만들어요";
}
