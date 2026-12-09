// 🛍️ 쇼핑 쇼츠 API
export interface ShoppingCampaignSummary {
  readonly campaign_id: string;
  readonly name: string;
  readonly updated_at: string;
  readonly has_guide: boolean;
  readonly plan_count: number;
  readonly clip_count: number;
  readonly ok_count: number;
  readonly done_count: number;
}

export interface ShoppingGuide {
  readonly url: string;
  readonly title?: string;
  readonly channel_name?: string;
  readonly thumbnail_url?: string;
  readonly view_count?: number;
  readonly views_per_day?: number;
  readonly vs_ratio?: number | null;
  readonly duration_seconds?: number;
  readonly upload_date?: string;
  readonly source?: string;
  readonly note?: string;
  readonly has_transcript?: boolean;
  readonly has_analysis?: boolean;
  readonly language?: string;
}

export interface ShoppingProduct {
  readonly name: string;
  readonly keyword: string;
  readonly keyword_en: string;
  readonly coupang_url: string;
  readonly partners_url: string;
  readonly price: string;
  readonly notes: string;
  readonly category?: string;
  /** 🔎 고른 특징 (⑤ 기획이 대사에 쓸 사실) */
  readonly features?: readonly string[];
}

export interface ShoppingTemplate {
  readonly subtitles: boolean;
  readonly title: boolean;
  readonly title_mode: "all" | "first";
  readonly title_seconds: number;
  readonly top_band: boolean;
  readonly bottom_band: boolean;
  readonly cta: boolean;
  readonly cta_text: string;
  readonly cta_seconds: number;
  readonly stt_timing: boolean;
  readonly loop?: boolean;
  readonly callouts?: boolean;
}

export interface PlanShot {
  readonly image: string;
  readonly motion: string;
  readonly sound: string;
}

export interface PlanCut {
  readonly seconds: number;
  readonly role: string;
  readonly image: string;
  readonly motion: string;
  readonly sound: string;
  readonly line: string;
  readonly guide?: string;
}

export interface GuideCut {
  readonly t0: number;
  readonly t1: number;
  readonly seconds: number;
  readonly screen: string;
  readonly camera: string;
  readonly action: string;
  readonly role: string;
  readonly speech: string;
  /** 참고용 원문 · 🇰🇷 번역 */
  readonly speech_original?: string;
  readonly speech_ko?: string;
  readonly onscreen_text?: string;
  readonly onscreen_original?: string;
  readonly onscreen_ko?: string;
  readonly text_position?: string;
  readonly clip?: string;
  readonly frame?: string;
}

export interface GuideReference {
  readonly language: string;
  readonly korean: boolean;
  readonly translated: boolean;
  readonly files: {
    readonly original?: string;
    readonly video_only?: string;
    readonly audio?: string;
    readonly subtitles_original?: string;
    readonly subtitles_ko?: string;
    readonly onscreen_text?: string;
    readonly cc?: readonly string[];
  };
  readonly cuts: readonly string[];
  readonly created_at?: string;
}

export interface TaskStep {
  readonly label: string;
  readonly status: "pending" | "running" | "done" | "error";
}

export interface ShoppingTask {
  readonly status: "running" | "done" | "error";
  readonly steps: readonly TaskStep[];
  readonly message: string;
  readonly error: string;
  readonly started_at?: string;
  readonly finished_at?: string;
}

export interface GenStatus {
  readonly status?: "queued" | "running" | "done" | "error";
  readonly step?: string;
  readonly step_no?: number;
  readonly step_total?: number;
  readonly model?: string;
  readonly error?: string;
  readonly credits?: number;
  readonly segments?: number[];
  readonly finished_at?: string;
}

export interface GenSettings {
  readonly model: string;
  readonly ref_images: readonly string[];
  readonly count: number;
  readonly model_chosen?: boolean;
  readonly plan_mode?: "replicate" | "diverse";
}

export interface GenModel {
  readonly id: string;
  readonly label: string;
  readonly note: string;
  readonly native_speech?: boolean;
  readonly segments: number[];
  readonly per_video: number | null;
  readonly total: number | null;
  readonly unknown: boolean;
  readonly image_credits?: number;
  readonly unsupported?: boolean;
  readonly images_per_video?: number;
  readonly length?: number;
}

export interface PlanVideo {
  readonly shots?: readonly PlanShot[];
  readonly cuts?: readonly PlanCut[];
  readonly callouts?: readonly string[];
  readonly index: number;
  readonly format: string;
  readonly title: string;
  readonly thumbnail_text: string;
  readonly script: string;
  readonly spoken_lines: readonly string[];
  readonly cta: string;
  readonly youtube_description: string;
  readonly seo_tags: readonly string[];
  readonly tiktok: string;
  readonly instagram: string;
}

export interface ShoppingCampaign {
  readonly campaign_id: string;
  readonly name: string;
  readonly folder: string;
  readonly inbox_folder: string;
  readonly guide: ShoppingGuide | null;
  readonly product: ShoppingProduct;
  readonly template: ShoppingTemplate;
  readonly images: readonly string[];
  readonly transcript: { text: string; language?: string; segments: { start: number; end: number; text: string }[] } | null;
  readonly analysis: Record<string, unknown> | null;
  readonly analysis_markdown: string | null;
  readonly plan: { videos: PlanVideo[]; source?: string; mode?: string } | null;
  /** 📦 가이드 참고용 분리 저장 (원본·화면만·소리만·컷 조각·자막 원문/번역) */
  readonly reference?: GuideReference | null;
  readonly tasks: Record<string, ShoppingTask>;
  readonly gen: Record<string, GenStatus>;
  readonly gen_settings: GenSettings;
  readonly product_auto?: readonly string[];
  readonly product_edited?: readonly string[];
  readonly product_check?: { old_name: string; new_name: string } | null;
  /** 🔎 특징 뽑기 후보 (근거 포함) */
  readonly feature_candidates?: readonly { text: string; source: string }[];
  readonly feature_name?: string;
}

export interface VideoPart {
  readonly name: string;
  readonly path: string;
  readonly duration: number;
  readonly has_audio: boolean;
}

export interface VideoResult {
  readonly status?: "queued" | "running" | "done" | "error";
  readonly file?: string;
  readonly kit?: string;
  readonly error?: string;
  readonly finished_at?: string;
  readonly stale?: boolean;
  readonly title?: boolean;
  readonly title_choice?: boolean;
  readonly checks?: readonly string[];
  readonly check?: { stt_text?: string; language?: string; speech_start?: number; speech_end?: number };
  readonly subtitles?: number;
}

export interface UploadPost {
  readonly id: "youtube" | "instagram" | "facebook" | "tiktok" | string;
  readonly name: string;
  readonly color: string;
  readonly fields: readonly { label: string; value: string; hint?: string }[];
  readonly checks: readonly string[];
}

export interface ShoppingVideo extends PlanVideo {
  readonly has_plan: boolean;
  readonly parts: readonly VideoPart[];
  readonly duration: number;
  readonly review: { status: "pending" | "ok" | "fix" | "reject"; note: string };
  readonly result: VideoResult;
  readonly gen: GenStatus;
  readonly preview?: string;
  readonly posts?: readonly UploadPost[];
  readonly studio?: { project_id: string; at: string; scenes: number; mode?: string; voices?: number } | null;
}

export interface ShoppingVideos {
  readonly videos: readonly ShoppingVideo[];
  readonly unmatched: readonly string[];
  readonly template: ShoppingTemplate;
  readonly gen_settings?: GenSettings;
}

export interface ShortsCandidate {
  readonly video_id: string;
  readonly url: string;
  readonly title: string;
  readonly channel_name: string;
  readonly thumbnail_url: string;
  readonly upload_date: string;
  readonly duration_seconds: number;
  readonly view_count: number;
  readonly subscriber_count: number | null;
  readonly vs_ratio: number | null;
  readonly views_per_day: number;
  readonly days_since: number;
  readonly region?: string;
}

export interface LookupProduct {
  readonly name_ko: string;
  readonly keyword_ko: string;
  readonly keyword_en: string;
  readonly confidence: number;
}

export interface LookupResult {
  readonly candidate: ShortsCandidate & { readonly source?: string; readonly description?: string; readonly tags?: string[] };
  readonly products: LookupProduct[];
  readonly note: string;
  readonly warnings: string[];
}

export interface SearchOptions {
  readonly regions: { code: string; name: string; language: string }[];
  readonly keywords: Record<string, string[]>;
}

const BASE = "/api/shopping";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: isForm ? init?.headers : { "Content-Type": "application/json", ...init?.headers }
  });
  const text = await res.text();
  if (!res.ok) {
    let msg = text;
    try {
      const parsed = JSON.parse(text) as { detail?: unknown };
      if (typeof parsed.detail === "string") msg = parsed.detail;
      else if (parsed.detail) msg = JSON.stringify(parsed.detail);
    } catch {
      // 그대로
    }
    if (res.status === 404 && /Not Found/i.test(msg)) msg = "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev).";
    throw new Error(msg || `요청 실패 (${res.status})`);
  }
  const type = res.headers.get("content-type") || "";
  return (type.includes("application/json") ? JSON.parse(text) : text) as T;
}

const enc = encodeURIComponent;
const c = (id: string) => `/campaigns/${enc(id)}`;

export const shoppingApi = {
  list: () => call<{ campaigns: ShoppingCampaignSummary[] }>("/campaigns"),
  create: (name: string, withProject = false, kind: "shop" | "template" = "shop") =>
    call<ShoppingCampaign & { project_id?: string | null }>("/campaigns", { method: "POST", body: JSON.stringify({ name, with_project: withProject, kind }) }),
  get: (id: string) => call<ShoppingCampaign>(c(id)),
  rename: (id: string, name: string) => call<ShoppingCampaign>(`${c(id)}/name`, { method: "PUT", body: JSON.stringify({ name }) }),
  remove: (id: string) => call<{ trash: string }>(c(id), { method: "DELETE" }),
  openFolder: (id: string, sub = "") => call<{ opened: string }>(`${c(id)}/open-folder?sub=${enc(sub)}`, { method: "POST" }),
  fileUrl: (id: string, path: string, v?: string) => `${BASE}${c(id)}/file?path=${enc(path)}${v ? `&v=${enc(v)}` : ""}`,

  searchOptions: () => call<SearchOptions>("/search/options"),
  lookup: (url: string) => call<LookupResult>("/lookup", { method: "POST", body: JSON.stringify({ url }) }),
  search: (body: Record<string, unknown>) => call<{ candidates: ShortsCandidate[] }>("/search", { method: "POST", body: JSON.stringify(body) }),
  saveGuide: (id: string, body: { candidate?: ShortsCandidate; url?: string; title?: string; note?: string }) =>
    call<ShoppingCampaign>(`${c(id)}/guide`, { method: "POST", body: JSON.stringify(body) }),
  transcribe: (id: string) => call<ShoppingCampaign>(`${c(id)}/guide/transcribe`, { method: "POST" }),
  analyze: (id: string) => call<ShoppingCampaign>(`${c(id)}/guide/analyze`, { method: "POST" }),

  // auto=true: 앱이 추정해서 넣은 값 (가이드 분석이 끝나면 더 정확한 값으로 바뀜)
  saveProduct: (id: string, patch: Partial<ShoppingProduct>, auto = false) =>
    call<ShoppingCampaign>(`${c(id)}/product`, { method: "PUT", body: JSON.stringify({ ...patch, auto }) }),
  extractFeatures: (id: string) => call<ShoppingCampaign>(`${c(id)}/product/features/extract`, { method: "POST" }),
  saveFeatures: (id: string, features: string[]) =>
    call<ShoppingCampaign>(`${c(id)}/product/features`, { method: "PUT", body: JSON.stringify({ features }) }),
  uploadImages: (id: string, files: FileList | File[]) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    return call<ShoppingCampaign>(`${c(id)}/product/images`, { method: "POST", body: fd });
  },
  deleteImage: (id: string, name: string) => call<ShoppingCampaign>(`${c(id)}/product/images/${enc(name)}`, { method: "DELETE" }),

  brief: (id: string, count: number) => call<string>(`${c(id)}/brief?count=${count}`),
  importPlan: (id: string, text: string) => call<ShoppingCampaign>(`${c(id)}/plan`, { method: "POST", body: JSON.stringify({ text }) }),
  reloadPlan: (id: string) => call<ShoppingCampaign>(`${c(id)}/plan/reload`, { method: "POST" }),
  patchVideo: (id: string, index: number, patch: Record<string, unknown>) =>
    call<ShoppingVideos>(`${c(id)}/plan/videos/${index}`, { method: "PUT", body: JSON.stringify(patch) }),

  videos: (id: string) => call<ShoppingVideos>(`${c(id)}/videos`),
  uploadClips: (id: string, files: FileList | File[]) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    return call<ShoppingVideos>(`${c(id)}/inbox`, { method: "POST", body: fd });
  },
  review: (id: string, index: number, status: string, note = "") =>
    call<ShoppingVideos>(`${c(id)}/videos/${index}/review`, { method: "PUT", body: JSON.stringify({ status, note }) }),
  regenRequest: (id: string) => call<string>(`${c(id)}/regen-request`),
  saveTemplate: (id: string, patch: Partial<ShoppingTemplate>) =>
    call<ShoppingVideos>(`${c(id)}/template`, { method: "PUT", body: JSON.stringify(patch) }),
  check: (id: string, indexes?: number[]) =>
    call<ShoppingVideos>(`${c(id)}/check`, { method: "POST", body: JSON.stringify({ indexes: indexes ?? null }) }),
  finish: (id: string, indexes?: number[]) =>
    call<ShoppingVideos & { queued: number[] }>(`${c(id)}/finish`, { method: "POST", body: JSON.stringify({ indexes: indexes ?? null }) }),
  guideAuto: (id: string) => call<ShoppingCampaign>(`${c(id)}/guide/auto`, { method: "POST" }),
  /** 📝 기획 1편 → SHORTS_AUTO 씬 대본 (프로젝트 최종 대본 섹션) */
  planToScript: (id: string, index: number, body: { project_id?: string | null; new_project?: boolean }) =>
    call<ShoppingVideos & { script: { project_id: string; scenes: number; mode: string } }>(`${c(id)}/plan/videos/${index}/script`, { method: "POST", body: JSON.stringify(body) }),
  makeProject: (id: string) => call<ShoppingCampaign & { project_id?: string | null }>(`${c(id)}/project`, { method: "POST" }),
  deleteReference: (id: string) => call<ShoppingCampaign>(`${c(id)}/guide/reference`, { method: "DELETE" }),
  planGenerate: (id: string, count: number) =>
    call<ShoppingCampaign>(`${c(id)}/plan/generate`, { method: "POST", body: JSON.stringify({ count }) }),
  genModels: (id: string, count: number) =>
    call<{ models: GenModel[]; default: string; settings: GenSettings; image_model: string; cuts?: number; length?: number | null }>(`${c(id)}/gen/models?count=${count}`),
  // 🧬 기획 → SHORTS_AUTO 프로젝트 (영상 만들기 전): 씬마다 참고 이미지 · 카메라 · 제품 행동 · 배경 · 나레이션 · 원본 자막 참고
  planToProject: (id: string, index: number) =>
    call<ShoppingVideos & { studio: { project_id: string; at: string; scenes: number; mode: string; voices?: number } }>(
      `${c(id)}/plan/videos/${index}/project`, { method: "POST" }),
  toStudio: (id: string, index: number) =>
    call<ShoppingVideos & { studio: { project_id: string; at: string; scenes: number } }>(`${c(id)}/videos/${index}/studio`, { method: "POST" }),
  saveGenSettings: (id: string, patch: Partial<GenSettings>) =>
    call<ShoppingCampaign>(`${c(id)}/gen/settings`, { method: "PUT", body: JSON.stringify(patch) }),
  generate: (id: string, indexes: number[], model: string) =>
    call<ShoppingVideos & { queued: number[]; campaign: ShoppingCampaign }>(`${c(id)}/generate`, { method: "POST", body: JSON.stringify({ indexes, model }) }),
  // title: 대제목(썸네일 문구 2줄)을 영상 위에 합칠지 — 마무리 때 편마다 고름 (기본 안 넣음)
  approve: (id: string, index: number, title = false) =>
    call<ShoppingVideos>(`${c(id)}/videos/${index}/approve`, { method: "POST", body: JSON.stringify({ title }) }),
  fix: (id: string, index: number, reasons: string[], note: string, model?: string) =>
    call<ShoppingVideos>(`${c(id)}/videos/${index}/fix`, { method: "POST", body: JSON.stringify({ reasons, note, model: model ?? null }) }),
  kitText: async (id: string, path: string) => {
    const res = await fetch(`${BASE}${c(id)}/file?path=${enc(path)}&t=${Date.now()}`);
    if (!res.ok) throw new Error("업로드 킷을 읽지 못했어요");
    return res.text();
  }
};
