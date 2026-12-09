/**
 * 💳 영상 AI 모델별 크레딧 요금표 / 씬별 예상 비용 / 프로젝트 사용 기록.
 * 요금표 원본: config/model_pricing.json (백엔드 /api/pricing)
 */
import type { ImageAspect, ProductionState, VideoSceneItem } from "./types";

export interface ModelPricing {
  /** 길이(초, 문자열) -> 크레딧 (null = 미설정) */
  readonly durations: Readonly<Record<string, number | null>>;
  readonly note?: string;
}

export interface PricingConfig {
  readonly updated_at: string;
  readonly unit: string;
  readonly balance: number | null;
  readonly models: Readonly<Record<string, ModelPricing>>;
  readonly is_default?: boolean;
}

export interface PricingUpdatePayload {
  readonly updated_at?: string;
  readonly unit?: string;
  readonly balance?: number;
  readonly clear_balance?: boolean;
  readonly models?: Record<string, { durations: Record<string, number | null>; note?: string }>;
}

export interface CreditUsageEntry {
  readonly at: string;
  readonly scene_id: number;
  readonly model: string;
  readonly requested_duration: number;
  readonly billed_duration: number;
  readonly credits: number | null;
  readonly kind: "generate" | "regenerate";
}

export interface CreditUsageSummary {
  readonly entries: readonly CreditUsageEntry[];
  readonly total_credits: number;
  readonly unknown_count: number;
  readonly generate_count: number;
  readonly regenerate_count: number;
  readonly regenerate_credits: number;
  readonly per_scene: Readonly<Record<string, number>>;
  readonly per_scene_count: Readonly<Record<string, number>>;
}

async function jsonRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers }
  });
  if (!response.ok) {
    const text = await response.text();
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: unknown };
      if (typeof parsed.detail === "string") detail = parsed.detail;
    } catch {
      // 본문이 JSON이 아니면 그대로 사용
    }
    throw new Error(detail || `Request failed with ${response.status}`);
  }
  return (await response.json()) as T;
}

export function fetchPricing(): Promise<PricingConfig> {
  return jsonRequest<PricingConfig>("/api/pricing");
}

export function savePricing(payload: PricingUpdatePayload): Promise<PricingConfig> {
  return jsonRequest<PricingConfig>("/api/pricing", { method: "PUT", body: JSON.stringify(payload) });
}

export function fetchProjectCredits(projectId: string): Promise<CreditUsageSummary> {
  return jsonRequest<CreditUsageSummary>(`/api/projects/${encodeURIComponent(projectId)}/production/credits`);
}

/** 이 씬의 영상 모델("" = 프로젝트 기본) / 영상 길이 / 이미지 비율("" = 전체 기본)만 저장 */
export function updateSceneVideoSettings(
  projectId: string,
  sceneId: number,
  patch: { video_model?: string; video_duration?: number; image_aspect?: ImageAspect | "" }
): Promise<ProductionState> {
  return jsonRequest<ProductionState>(
    `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}/video-settings`,
    { method: "PUT", body: JSON.stringify(patch) }
  );
}

// ---------------- 계산 ----------------

/** 요금표가 없을 때의 기존 길이 규칙 (백엔드와 동일) */
function fallbackDurations(modelId: string): number[] {
  const id = modelId.toLowerCase();
  if (id.includes("kling")) return [5, 10];
  if (id.includes("veo")) return [4, 6, 8];
  if (id.includes("seedance") || id.includes("grok") || id.includes("minimax")) return [5];
  return [4, 5, 6, 8, 10];
}

/** 🔒 크레딧 잠금: 이 모델은 항상 이 크레딧 이하로만 만듦 (백엔드 CREDIT_LOCKS와 동일) */
export const CREDIT_LOCKS: Readonly<Record<string, number>> = { veo3_1_lite: 10 };
const LOCK_DEFAULT_DURATION: Readonly<Record<string, number>> = { veo3_1_lite: 8 };

/** 잠금 모델이면 잠금 크레딧 이하에서 가장 긴 길이, 아니면 null */
export function lockedDuration(modelId: string, cfg: PricingConfig | null = pricingCache): number | null {
  const cap = CREDIT_LOCKS[modelId];
  if (cap === undefined) return null;
  const prices = cfg?.models[modelId]?.durations ?? {};
  const ok = Object.entries(prices)
    .filter(([, v]) => typeof v === "number" && v <= cap)
    .map(([k]) => Number(k))
    .filter((n) => Number.isFinite(n) && n > 0);
  return ok.length > 0 ? Math.max(...ok) : LOCK_DEFAULT_DURATION[modelId] ?? 8;
}

let pricingCache: PricingConfig | null = null;

/** 다른 컴포넌트(씬 수정 창 등)도 같은 요금표 길이 목록을 쓰도록 캐시 */
export function setPricingCache(cfg: PricingConfig | null): void {
  pricingCache = cfg;
}

export function getPricingCache(): PricingConfig | null {
  return pricingCache;
}

/** ⏱️ 1초 단위로 길이를 받는 모델 (백엔드 pricing.EXACT_DURATION_MODELS 와 같게, Higgsfield 조회 2026-11-15) */
export const EXACT_DURATION_MODELS: Readonly<Record<string, readonly [number, number]>> = {
  kling_o3_flf: [3, 15],
  grok_video_v15_lite: [1, 15],
  grok_video_v15: [2, 15],
  grok_video: [1, 15],
};
/** 1초당 크레딧 (Higgsfield 조회값) — 요금표에 그 길이 값이 없을 때 */
export const PER_SECOND_CREDITS: Readonly<Record<string, number>> = { kling_o3_flf: 1.25, grok_video_v15_lite: 1.0 };

export function allowedDurations(modelId: string, cfg: PricingConfig | null = pricingCache): number[] {
  const rng = EXACT_DURATION_MODELS[modelId];
  if (rng) return Array.from({ length: rng[1] - rng[0] + 1 }, (_, i) => rng[0] + i);
  const locked = lockedDuration(modelId, cfg);
  if (locked !== null) return [locked];
  const mp = cfg?.models[modelId];
  if (mp && Object.keys(mp.durations).length > 0) {
    return Object.keys(mp.durations)
      .map((k) => Number(k))
      .filter((n) => Number.isFinite(n) && n > 0)
      .sort((a, b) => a - b);
  }
  return fallbackDurations(modelId);
}

/** 요청 길이 → 모델이 실제로 만드는 길이 (가장 가까운 값, 동률이면 긴 쪽) */
export function snapDuration(modelId: string, duration: number, cfg: PricingConfig | null = pricingCache): number {
  const req = Math.max(1, Math.round(duration || 5));
  const rng = EXACT_DURATION_MODELS[modelId];
  if (rng) return Math.max(rng[0], Math.min(rng[1], req));
  const allowed = allowedDurations(modelId, cfg);
  if (allowed.length === 0) return req;
  return allowed.reduce((best, d) => {
    const db = Math.abs(best - req);
    const dd = Math.abs(d - req);
    return dd < db || (dd === db && d > best) ? d : best;
  }, allowed[0]);
}

export interface CostEstimate {
  readonly billedDuration: number;
  readonly credits: number | null;
}

export function estimateCost(modelId: string, duration: number, cfg: PricingConfig | null): CostEstimate {
  const billed = snapDuration(modelId, duration, cfg);
  const table = cfg?.models[modelId]?.durations ?? {};
  const v = table[String(billed)];
  if (typeof v === "number") return { billedDuration: billed, credits: v };
  if (EXACT_DURATION_MODELS[modelId]) {
    // 1초 단위 모델: 요금표에 적힌 길이들로 1초당 값 계산, 없으면 조회값
    const known = Object.entries(table).filter(([k, x]) => typeof x === "number" && Number(k) > 0) as [string, number][];
    const rate = known.length > 0 ? known.reduce((a, [, x]) => a + x, 0) / known.reduce((a, [k]) => a + Number(k), 0) : PER_SECOND_CREDITS[modelId];
    return { billedDuration: billed, credits: rate ? Math.round(rate * billed * 100) / 100 : null };
  }
  return { billedDuration: billed, credits: null };
}

export interface ScenesEstimate {
  readonly total: number;
  /** 요금 미설정이라 합계에 빠진 씬 수 */
  readonly unknownCount: number;
  readonly sceneCount: number;
  /** 모델별 {씬 수, 크레딧 합계} */
  readonly byModel: Readonly<Record<string, { scenes: number; credits: number; unknown: number }>>;
}

/** 씬 목록 예상 비용. modelFor로 씬별 모델을 정함 (섞인 구성 / 전부 한 모델 비교 둘 다 사용) */
export function estimateScenes(
  scenes: readonly VideoSceneItem[],
  modelFor: (scene: VideoSceneItem) => string,
  durationFor: (scene: VideoSceneItem) => number,
  cfg: PricingConfig | null
): ScenesEstimate {
  let total = 0;
  let unknownCount = 0;
  const byModel: Record<string, { scenes: number; credits: number; unknown: number }> = {};
  for (const sc of scenes) {
    const model = modelFor(sc);
    const { credits } = estimateCost(model, durationFor(sc), cfg);
    const row = byModel[model] ?? { scenes: 0, credits: 0, unknown: 0 };
    row.scenes += 1;
    if (credits === null) {
      unknownCount += 1;
      row.unknown += 1;
    } else {
      total += credits;
      row.credits += credits;
    }
    byModel[model] = row;
  }
  return { total, unknownCount, sceneCount: scenes.length, byModel };
}

export function formatCredits(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

/** "4초 ○ · 8초 40" 형태의 짧은 요금 문구 */
export function pricingSummaryText(modelId: string, cfg: PricingConfig | null): string {
  const unit = cfg?.unit || "크레딧";
  const mp = cfg?.models[modelId];
  const durs = allowedDurations(modelId, cfg);
  return durs
    .map((d) => {
      const v = mp?.durations[String(d)];
      return `${d}초 ${typeof v === "number" ? `${formatCredits(v)}${unit}` : "미설정"}`;
    })
    .join(" · ");
}
