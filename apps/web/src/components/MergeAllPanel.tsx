import { useEffect, useRef, useState } from "react";
import { fontLabel, useProjectFontFamilies } from "../projectFonts";

import { mergeAllScenes, updateProductionSettings } from "../api";
import type { ProductionState, VideoSceneItem } from "../types";
import { SubtitleStyleBlock } from "./SubtitleStyleBlock";

/**
 * 🎬 전체 씬 합치기 → mp4 한 개
 *  1. 씬 칩: 누르면 넣기 ✓ / 빼기 ✗, 끌어서 순서 바꾸기 → 고른 씬만 고른 순서대로 합침
 *  2. 🏷️ 대제목(2줄) + 위 띠(제목 뒤 매트) + 아래 띠(자막 뒤 매트)
 *  3. 💬 자막 설정
 *  - 씬별 합친 결과가 없거나 바뀌었으면 자동으로 그 씬부터 다시 합침
 *  - 영상이 없는 씬은 시작 이미지 정지 화면으로 채움
 */
interface MergeAllPanelProps {
  readonly projectId: string;
  readonly productionState: ProductionState | null;
  readonly cacheBuster: number;
  readonly disabled: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

interface TitleLine {
  text: string;
  color: string;
  size: number;
}

interface TitleBlink {
  enabled: boolean;
  style: "onoff" | "pulse" | "color";
  seconds: number; // 0 = 보이는 동안 내내
  lines: "all" | "1" | "2";
  speed: "slow" | "normal" | "fast";
  color: string;
}
const BLINK_DEFAULT: TitleBlink = { enabled: false, style: "onoff", seconds: 3, lines: "all", speed: "normal", color: "#ffe14d" };

interface MergeSettings {
  order: string[];
  excluded: string[];
  title: {
    enabled: boolean;
    lines: TitleLine[];
    font: string;
    bold: boolean;
    outline: number;
    outline_color: string;
    y_pct: number;
    line_gap: number;
    mode: "all" | "first";
    seconds: number;
    fade: boolean;
    blink?: TitleBlink;
  };
  top_band: { enabled: boolean; auto_height: boolean; pad_pct: number; shift_pct: number; top_pct: number; height_pct: number; color: string; opacity: number };
  bottom_band: { enabled: boolean; auto: boolean; pad_pct: number; shift_pct: number; height_pct: number; from_bottom_pct: number; color: string; opacity: number };
  /** 🎞️ 씬 전환 효과 (씬과 씬 사이) */
  transition?: { type: TransitionType; seconds: number };
}
type TransitionType = "none" | "fade" | "dissolve" | "flash" | "zoom" | "whip" | "slide_up" | "circle" | "auto";
const TRANSITIONS: [TransitionType, string][] = [
  ["none", "없음 (바로 이어짐)"], ["dissolve", "겹치며 서서히"], ["fade", "검은 화면 페이드"], ["flash", "⚪ 화이트 플래시"],
  ["zoom", "🔍 줌 전환"], ["whip", "💨 휙 넘기기"], ["slide_up", "⬆️ 위로 밀기"], ["circle", "⭕ 원형으로 열기"], ["auto", "🎲 번갈아 섞기"],
];

interface PlanItem {
  readonly scene_id: number;
  readonly key: string;
  readonly title: string;
  readonly included: boolean;
}

interface MergeSettingsPayload {
  readonly settings: MergeSettings;
  readonly plan: PlanItem[];
  readonly title_shrunk: string[];
  readonly subtitle_pos?: { readonly position: string; readonly offset_pct: number; readonly auto: boolean; readonly custom_xy: boolean };
  readonly band_boxes?: {
    readonly top?: { readonly top_pct: number; readonly height_pct: number };
    readonly bottom?: { readonly from_bottom_pct: number; readonly height_pct: number };
  };
  readonly preview_url: string | null;
  readonly preview_mtime: number | null;
  readonly state?: ProductionState;
}

const base = (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}/production/merge-settings`;

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  const text = await res.text();
  if (!res.ok) {
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: unknown };
      if (typeof parsed.detail === "string") detail = parsed.detail;
    } catch {
      // 그대로
    }
    if (res.status === 404 && /Not Found/i.test(detail)) detail = "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev).";
    throw new Error(detail || `요청 실패 (${res.status})`);
  }
  return JSON.parse(text) as T;
}

const label = { fontSize: "12px", color: "#cbd5e1", display: "inline-flex", alignItems: "center", gap: "6px" } as const;
const input = { fontSize: "12.5px", padding: "4px 7px", borderRadius: "6px", border: "1px solid #334155", background: "#0f172a", color: "#f8fafc" } as const;
const helpBox = {
  display: "flex",
  flexDirection: "column",
  gap: "3px",
  fontSize: "11.5px",
  lineHeight: 1.5,
  color: "#cbd5e1",
  background: "rgba(148, 163, 184, 0.10)",
  borderLeft: "3px solid #34d399",
  borderRadius: "4px",
  padding: "5px 8px"
} as const;
const section = {
  border: "1px solid rgba(167, 243, 208, 0.25)",
  borderRadius: "10px",
  background: "rgba(15, 23, 42, 0.45)",
  overflow: "hidden"
} as const;
const sectionHead = {
  width: "100%",
  textAlign: "left",
  background: "rgba(16, 185, 129, 0.12)",
  border: "none",
  color: "#ecfdf5",
  padding: "8px 12px",
  fontSize: "13px",
  fontWeight: 700,
  cursor: "pointer",
  display: "flex",
  justifyContent: "space-between"
} as const;

export function MergeAllPanel({ projectId, productionState, cacheBuster, disabled, onUpdated }: MergeAllPanelProps) {
  const projectFonts = useProjectFontFamilies();
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [big, setBig] = useState(false);
  const [payload, setPayload] = useState<MergeSettingsPayload | null>(null);
  const [settings, setSettings] = useState<MergeSettings | null>(null);
  const [plan, setPlan] = useState<PlanItem[]>([]);
  const [dragKey, setDragKey] = useState<string | null>(null);
  const [overKey, setOverKey] = useState<string | null>(null);
  const [openTitle, setOpenTitle] = useState(false);
  const [openSubs, setOpenSubs] = useState(false);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const saveTimer = useRef<number | null>(null);
  const previewTimer = useRef<number | null>(null);
  const subTimer = useRef<number | null>(null);
  const [subOffset, setSubOffset] = useState<number | null>(null);

  useEffect(() => {
    if (!busy) {
      setElapsed(0);
      return;
    }
    const started = Date.now();
    const t = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(t);
  }, [busy]);

  const scenes = productionState?.video_scenes ?? [];
  const sceneSig = scenes.map((s) => `${s.scene_id}:${s.title ?? ""}:${(s.narration ?? "").slice(0, 20)}`).join("|");

  function applyPayload(data: MergeSettingsPayload) {
    setPayload(data);
    setSettings(data.settings);
    setPlan(data.plan);
    if (data.state) onUpdated(data.state);
  }

  // 📥 제작 설정에서 다른 프로젝트 설정을 불러오면 합치기 설정도 다시 읽기
  const [reloadTick, setReloadTick] = useState(0);
  useEffect(() => {
    const h = () => setReloadTick((n) => n + 1);
    window.addEventListener("merge-settings-reload", h);
    return () => window.removeEventListener("merge-settings-reload", h);
  }, []);

  // 씬 목록이 바뀌면(추가·삭제·제목 변경) 합치기 계획 다시 불러오기
  useEffect(() => {
    if (scenes.length === 0) return;
    let cancelled = false;
    call<MergeSettingsPayload>(base(projectId))
      .then((d) => {
        if (!cancelled) {
          setPayload(d);
          setSettings(d.settings);
          setPlan(d.plan);
        }
      })
      .catch((err) => !cancelled && setError(err instanceof Error ? err.message : "합치기 설정을 불러오지 못했어요"));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, sceneSig, reloadTick]);

  // 서버에서 자막 위치가 새로 오면(다른 화면에서 바꿨을 때 포함) 화면 값 맞추기
  const serverSubOffset = payload?.subtitle_pos?.offset_pct;
  useEffect(() => {
    if (!subTimer.current) setSubOffset(null);
  }, [serverSubOffset]);

  if (scenes.length === 0) return null;

  const byId = new Map<number, VideoSceneItem>(scenes.map((s) => [s.scene_id, s]));
  const effectivePlan: PlanItem[] = plan.length
    ? plan.filter((p) => byId.has(p.scene_id))
    : scenes.map((s) => ({ scene_id: s.scene_id, key: String(s.scene_id), title: s.title ?? "", included: true }));
  const included = effectivePlan.filter((p) => p.included);

  const statusOf = (s: VideoSceneItem) => {
    const hasVideo = Boolean(s.generated_video_url);
    const hasImage = Boolean(s.start_image_url);
    const merged = Boolean(s.preview_url) && hasVideo;
    return !hasVideo && !hasImage ? "missing" : !hasVideo ? "still" : !merged || s.preview_stale ? "remerge" : "ok";
  };
  const missing = included.filter((p) => statusOf(byId.get(p.scene_id)!) === "missing");
  const merged = productionState?.merged_video_url ?? null;
  const info = productionState?.merged_info ?? null;
  const src = merged ? `${merged}?t=${cacheBuster}` : null;
  const estSecs = included.reduce((n, p) => {
    const s = byId.get(p.scene_id)!;
    return n + Math.max(Number(s.end - s.start) || 0, Number(s.video_duration ?? 0) || 0);
  }, 0);
  const isDefaultOrder =
    effectivePlan.every((p, i) => i === 0 || effectivePlan[i - 1].scene_id < p.scene_id) && included.length === effectivePlan.length;

  async function savePlan(next: PlanItem[]) {
    setPlan(next);
    setSaving(true);
    try {
      applyPayload(
        await call<MergeSettingsPayload>(base(projectId), {
          method: "PUT",
          body: JSON.stringify({ order: next.map((p) => p.key), excluded: next.filter((p) => !p.included).map((p) => p.key) })
        })
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장 실패");
    } finally {
      setSaving(false);
    }
  }

  function toggle(key: string) {
    void savePlan(effectivePlan.map((p) => (p.key === key ? { ...p, included: !p.included } : p)));
  }

  function moveTo(fromKey: string, toKey: string) {
    if (fromKey === toKey) return;
    const list = [...effectivePlan];
    const from = list.findIndex((p) => p.key === fromKey);
    const to = list.findIndex((p) => p.key === toKey);
    if (from < 0 || to < 0) return;
    const [item] = list.splice(from, 1);
    list.splice(to, 0, item);
    void savePlan(list);
  }

  function nudge(key: string, dir: -1 | 1) {
    const i = effectivePlan.findIndex((p) => p.key === key);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= effectivePlan.length) return;
    moveTo(key, effectivePlan[j].key);
  }

  // 대제목·띠 설정: 바꾸면 0.6초 뒤 저장
  function patchSettings(mutator: (s: MergeSettings) => MergeSettings) {
    if (!settings) return;
    const next = mutator(JSON.parse(JSON.stringify(settings)) as MergeSettings);
    setSettings(next);
    if (saveTimer.current) window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => {
      saveTimer.current = null;
      setSaving(true);
      call<MergeSettingsPayload>(base(projectId), {
        method: "PUT",
        body: JSON.stringify({ title: next.title, top_band: next.top_band, bottom_band: next.bottom_band })
      })
        // 대제목·띠는 씬 화면과 상관없어서 전체 상태는 안 올림 — 올리면 씬 이미지·영상이 모두 다시 로드돼 화면이 위아래로 튐
        .then((d) => setPayload(d))
        .catch((err) => setError(err instanceof Error ? err.message : "저장 실패"))
        .finally(() => setSaving(false));
    }, 600);
    // 🖼️ 실제 모습 미리보기도 자동으로 다시 그림 (바꾼 설정을 같이 보내서 저장 순서가 꼬이지 않음)
    if (previewTimer.current) window.clearTimeout(previewTimer.current);
    previewTimer.current = window.setTimeout(() => {
      previewTimer.current = null;
      void makePreview(next);
    }, 1200);
  }

  async function flushSettings() {
    if (!saveTimer.current || !settings) return;
    window.clearTimeout(saveTimer.current);
    saveTimer.current = null;
    const d = await call<MergeSettingsPayload>(base(projectId), {
      method: "PUT",
      body: JSON.stringify({ title: settings.title, top_band: settings.top_band, bottom_band: settings.bottom_band })
    });
    setPayload(d);
  }

  // 숫자 슬라이더 (+ 직접 입력 칸)
  function numSlider(text: string, value: number, min: number, max: number, step: number, unit: string, onSet: (v: number) => void) {
    const set = (v: number) => onSet(Math.max(min, Math.min(max, Number.isFinite(v) ? v : min)));
    return (
      <label key={text} style={label}>
        {text}
        <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => set(Number(e.target.value))} />
        <input
          type="number"
          min={min}
          max={max}
          step={step}
          value={Number(value.toFixed(2))}
          onChange={(e) => set(Number(e.target.value))}
          style={{ ...input, width: "58px", padding: "2px 5px" }}
          aria-label={text}
        />
        {unit}
      </label>
    );
  }

  // 💬 자막 글자 위치 (자막 설정의 offset_pct) — 0.6초 뒤 저장 후 미리보기 다시 그림
  function setSubtitleOffset(v: number) {
    setSubOffset(v);
    if (subTimer.current) window.clearTimeout(subTimer.current);
    subTimer.current = window.setTimeout(() => {
      subTimer.current = null;
      setSaving(true);
      updateProductionSettings(projectId, { subtitle_style: { offset_pct: v } })
        .then((state) => {
          onUpdated(state);
          void makePreview();
        })
        .catch((err) => setError(err instanceof Error ? err.message : "자막 위치 저장 실패"))
        .finally(() => setSaving(false));
    }, 600);
  }

  async function makePreview(current?: MergeSettings) {
    const cfg = current ?? settings;
    if (!cfg) return;
    setPreviewBusy(true);
    setError(null);
    try {
      const d = await call<MergeSettingsPayload>(`${base(projectId)}/preview`, {
        method: "POST",
        body: JSON.stringify({ title: cfg.title, top_band: cfg.top_band, bottom_band: cfg.bottom_band })
      });
      setPayload(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "미리보기 실패");
    } finally {
      setPreviewBusy(false);
    }
  }

  async function run() {
    setBusy(true);
    setError(null);
    try {
      await flushSettings();
      onUpdated(await mergeAllScenes(projectId));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "전체 합치기 실패";
      setError(/not found|404|405/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    } finally {
      setBusy(false);
    }
  }

  const chipColors = (status: string) =>
    status === "ok"
      ? { bg: "#d1fae5", fg: "#065f46", text: "✓ 합침" }
      : status === "remerge"
      ? { bg: "#fef3c7", fg: "#92400e", text: "↻ 다시 합침" }
      : status === "still"
      ? { bg: "#e0e7ff", fg: "#3730a3", text: "🖼️ 정지 화면" }
      : { bg: "#fee2e2", fg: "#991b1b", text: "✗ 영상·이미지 없음" };

  const t = settings?.title;

  return (
    <div
      id="merge-all-panel"
      style={{
        scrollMarginTop: "12px",
        marginTop: "1.5rem",
        padding: "1.2rem 1.4rem",
        borderRadius: "12px",
        background: "linear-gradient(135deg, #064e3b 0%, #0f172a 100%)",
        border: info?.stale ? "2px solid #f59e0b" : "1.5px solid #10b981",
        color: "#e2e8f0",
        display: "flex",
        flexDirection: "column",
        gap: "0.8rem"
      }}
    >
      <div style={{ display: "flex", alignItems: "baseline", gap: "10px", flexWrap: "wrap" }}>
        <h3 style={{ margin: 0, color: "#f8fafc", fontSize: "17px" }}>🎬 전체 씬 합치기 → mp4</h3>
        <span style={{ fontSize: "12px", color: "#a7f3d0" }}>
          씬을 <b>눌러서 넣기/빼기</b>, <b>끌어서 순서 바꾸기</b> → 고른 씬만 고른 순서대로 [영상 + 성우 + 자막]을 이어 붙여요
        </span>
      </div>

      {/* 1. 씬 선택·순서 */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
        {effectivePlan.map((p, idx) => {
          const s = byId.get(p.scene_id)!;
          const c = chipColors(statusOf(s));
          const order = included.findIndex((q) => q.key === p.key) + 1;
          const isOver = overKey === p.key && dragKey !== null && dragKey !== p.key;
          return (
            <div
              key={p.key}
              draggable={!busy}
              onDragStart={(e) => {
                setDragKey(p.key);
                e.dataTransfer.effectAllowed = "move";
                e.dataTransfer.setData("text/plain", p.key);
              }}
              onDragOver={(e) => {
                e.preventDefault();
                if (overKey !== p.key) setOverKey(p.key);
              }}
              onDragLeave={() => setOverKey((k) => (k === p.key ? null : k))}
              onDrop={(e) => {
                e.preventDefault();
                const from = dragKey ?? e.dataTransfer.getData("text/plain");
                setDragKey(null);
                setOverKey(null);
                if (from) moveTo(from, p.key);
              }}
              onDragEnd={() => {
                setDragKey(null);
                setOverKey(null);
              }}
              style={{
                display: "inline-flex",
                alignItems: "stretch",
                borderRadius: "10px",
                overflow: "hidden",
                border: isOver ? "2px dashed #fbbf24" : p.included ? "1.5px solid #34d399" : "1.5px dashed #64748b",
                opacity: dragKey === p.key ? 0.4 : p.included ? 1 : 0.5,
                background: p.included ? "#022c22" : "#1e293b",
                cursor: busy ? "default" : "grab"
              }}
              title={`${s.title ?? ""}\n끌어서 순서 바꾸기 · 누르면 ${p.included ? "빼기" : "넣기"}`}
            >
              <span style={{ display: "flex", alignItems: "center", padding: "0 4px", color: "#64748b", fontSize: "12px" }}>⋮⋮</span>
              <button
                type="button"
                disabled={busy}
                onClick={() => toggle(p.key)}
                aria-pressed={p.included}
                aria-label={`씬 ${p.scene_id} ${p.included ? "빼기" : "넣기"}`}
                style={{ display: "inline-flex", alignItems: "center", gap: "6px", background: "transparent", border: "none", padding: "4px 8px 4px 2px", cursor: "pointer", color: "#e2e8f0", textAlign: "left" }}
              >
                {(s.start_image_url || s.final_frame_url) ? (
                  /* 시작 이미지가 없으면(🧩 템플릿에서 나눈 씬 등) 씬 영상 첫 장면 */
                  <img src={`${s.start_image_url || s.final_frame_url}?t=${cacheBuster}`} alt="" style={{ width: "26px", height: "40px", objectFit: "cover", borderRadius: "4px", flex: "0 0 auto" }} />
                ) : (
                  <span style={{ width: "26px", height: "40px", borderRadius: "4px", background: "#334155", flex: "0 0 auto" }} />
                )}
                <span style={{ display: "flex", flexDirection: "column", gap: "2px", minWidth: 0 }}>
                  <span style={{ fontSize: "12px", fontWeight: 800, textDecoration: p.included ? "none" : "line-through", whiteSpace: "nowrap" }}>
                    {p.included ? `${order}. ` : "✗ "}씬 {p.scene_id}
                    {s.still_motion?.choice === "motion" ? <span title="🖼️ 이미지 무빙 화면"> 🖼️</span> : s.generated_video_url ? <span title="🎬 영상 화면"> 🎬</span> : null}
                    <span style={{ fontWeight: 500, color: "#a7f3d0" }}> {(s.title ?? "").slice(0, 10)}</span>
                  </span>
                  {p.included && (
                    <span style={{ fontSize: "10.5px", padding: "0 6px", borderRadius: "999px", background: c.bg, color: c.fg, fontWeight: 700, alignSelf: "flex-start" }}>
                      {c.text}
                      {s.voice_url ? "" : " · 🔇"}
                    </span>
                  )}
                </span>
              </button>
              <span style={{ display: "flex", flexDirection: "column" }}>
                <button type="button" disabled={busy || idx === 0} onClick={() => nudge(p.key, -1)} title="앞으로" style={{ flex: 1, background: "transparent", border: "none", color: "#94a3b8", cursor: "pointer", fontSize: "10px", padding: "0 5px" }}>
                  ◀
                </button>
                <button type="button" disabled={busy || idx === effectivePlan.length - 1} onClick={() => nudge(p.key, 1)} title="뒤로" style={{ flex: 1, background: "transparent", border: "none", color: "#94a3b8", cursor: "pointer", fontSize: "10px", padding: "0 5px" }}>
                  ▶
                </button>
              </span>
            </div>
          );
        })}
      </div>
      <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap", fontSize: "12px" }}>
        <span style={{ color: "#a7f3d0" }}>
          선택 <b style={{ color: "#f8fafc" }}>{included.length}</b>/{effectivePlan.length}개 · 예상 길이 약 <b style={{ color: "#f8fafc" }}>{estSecs.toFixed(1)}초</b>
          {saving && " · 저장 중..."}
        </span>
        <button
          type="button"
          className="secondary-button"
          style={{ width: "auto", fontSize: "11.5px", padding: "3px 9px" }}
          disabled={busy || included.length === effectivePlan.length}
          onClick={() => void savePlan(effectivePlan.map((p) => ({ ...p, included: true })))}
        >
          ✓ 전체 선택
        </button>
        <button
          type="button"
          className="secondary-button"
          style={{ width: "auto", fontSize: "11.5px", padding: "3px 9px" }}
          disabled={busy || isDefaultOrder}
          onClick={() => void savePlan([...effectivePlan].sort((a, b) => a.scene_id - b.scene_id).map((p) => ({ ...p, included: true })))}
        >
          ↺ 처음 순서·전체로 되돌리기
        </button>
      </div>

      {/* 2. 대제목 · 위아래 띠 */}
      {settings && t && (
        <div style={section}>
          <button
            type="button"
            style={sectionHead}
            onClick={() => {
              const opening = !openTitle;
              setOpenTitle(opening);
              if (opening) void makePreview();
            }}
            aria-expanded={openTitle}
          >
            <span>
              🏷️ 쇼츠 대제목 · 위/아래 띠 (매트){" "}
              <span style={{ fontWeight: 500, color: "#a7f3d0" }}>
                {t.enabled && t.lines.some((l) => l.text.trim()) ? `· "${t.lines.map((l) => l.text).filter(Boolean).join(" / ").slice(0, 30)}"` : "· 꺼짐"}
                {settings.bottom_band.enabled ? " · 아래 띠 켜짐" : ""}
              </span>
            </span>
            <span>{openTitle ? "▲" : "▼"}</span>
          </button>
          {openTitle && (
            <div style={{ padding: "10px 12px", display: "flex", gap: "14px", flexWrap: "wrap" }}>
              <div style={{ flex: "1 1 340px", display: "flex", flexDirection: "column", gap: "8px" }}>
                <label style={{ ...label, fontWeight: 700, color: "#f8fafc" }}>
                  <input type="checkbox" checked={t.enabled} onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, enabled: e.target.checked } }))} />
                  대제목 넣기 (영상 맨 위)
                </label>
                {t.lines.map((ln, i) => (
                  <div key={i} style={{ display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" }}>
                    <span style={{ fontSize: "12px", color: "#94a3b8", width: "34px" }}>{i + 1}줄</span>
                    <input
                      aria-label={`대제목 ${i + 1}줄`}
                      value={ln.text}
                      placeholder={i === 0 ? "예: 한 발 없이 완주성공?" : "예: 아니면 한발로 완주 성공"}
                      onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, enabled: true, lines: s.title.lines.map((l, k) => (k === i ? { ...l, text: e.target.value } : l)) } }))}
                      style={{ ...input, flex: "1 1 180px" }}
                    />
                    <input
                      type="color"
                      aria-label={`${i + 1}줄 색`}
                      value={ln.color}
                      onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, lines: s.title.lines.map((l, k) => (k === i ? { ...l, color: e.target.value } : l)) } }))}
                      style={{ width: "34px", height: "28px", padding: 0, border: "none", background: "transparent" }}
                    />
                    <label style={label}>
                      크기
                      <input
                        type="number"
                        min={30}
                        max={200}
                        value={Math.round(ln.size)}
                        onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, lines: s.title.lines.map((l, k) => (k === i ? { ...l, size: Number(e.target.value) || l.size } : l)) } }))}
                        style={{ ...input, width: "60px" }}
                      />
                    </label>
                  </div>
                ))}
                <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
                  <label style={label}>
                    글꼴
                    <input
                      value={t.font}
                      list="merge-title-fonts"
                      placeholder="비우면 자막 글꼴 (목록에서 고르거나 입력)"
                      onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, font: e.target.value } }))}
                      style={{ ...input, width: "220px", fontFamily: t.font ? `"${t.font}", sans-serif` : undefined }}
                    />
                    <datalist id="merge-title-fonts">
                      {projectFonts.map((fam) => (
                        <option key={fam} value={fam}>
                          📁 {fontLabel(fam)}
                        </option>
                      ))}
                      <option value="Malgun Gothic">💻 맑은 고딕</option>
                    </datalist>
                  </label>
                  <label style={label}>
                    외곽선
                    <input type="number" min={0} max={20} value={t.outline} onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, outline: Number(e.target.value) } }))} style={{ ...input, width: "52px" }} />
                    <input type="color" aria-label="외곽선 색" value={t.outline_color} onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, outline_color: e.target.value } }))} style={{ width: "30px", height: "26px", padding: 0, border: "none", background: "transparent" }} />
                  </label>
                </div>
                <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center" }}>
                  <label style={label}>
                    <input type="radio" name={`title-mode-${projectId}`} checked={t.mode === "all"} onChange={() => patchSettings((s) => ({ ...s, title: { ...s.title, mode: "all" } }))} />
                    영상 내내
                  </label>
                  <label style={label}>
                    <input type="radio" name={`title-mode-${projectId}`} checked={t.mode === "first"} onChange={() => patchSettings((s) => ({ ...s, title: { ...s.title, mode: "first" } }))} />
                    처음
                    <input type="number" min={0.5} max={60} step={0.5} value={t.seconds} disabled={t.mode !== "first"} onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, seconds: Number(e.target.value) || 3 } }))} style={{ ...input, width: "56px" }} />
                    초만
                  </label>
                  <label style={label}>
                    <input type="checkbox" checked={t.fade} onChange={(e) => patchSettings((s) => ({ ...s, title: { ...s.title, fade: e.target.checked } }))} />
                    서서히 나타나고 사라지기
                  </label>
                </div>
                {(() => {
                  const b: TitleBlink = { ...BLINK_DEFAULT, ...(t.blink ?? {}) };
                  const setB = (patch: Partial<TitleBlink>) => patchSettings((s) => ({ ...s, title: { ...s.title, blink: { ...BLINK_DEFAULT, ...(s.title.blink ?? {}), ...patch } } }));
                  return (
                    <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center", padding: "6px 8px", borderRadius: "8px", background: b.enabled ? "rgba(250, 204, 21, 0.10)" : "transparent", border: "1px dashed rgba(250, 204, 21, 0.35)" }}>
                      <label style={{ ...label, fontWeight: 800, color: "#fde68a" }}>
                        <input type="checkbox" checked={b.enabled} onChange={(e) => setB({ enabled: e.target.checked })} />
                        ✨ 깜빡임
                      </label>
                      {b.enabled && (
                        <>
                          <select value={b.style} onChange={(e) => setB({ style: e.target.value as TitleBlink["style"] })} style={{ ...input, width: "auto" }}>
                            <option value="onoff">켜짐↔꺼짐</option>
                            <option value="pulse">숨쉬듯 흐려졌다 밝아지기</option>
                            <option value="color">색 바뀌기</option>
                          </select>
                          {b.style === "color" && (
                            <input type="color" aria-label="깜빡일 때 색" value={b.color} onChange={(e) => setB({ color: e.target.value })} style={{ width: "30px", height: "26px", padding: 0, border: "none", background: "transparent" }} />
                          )}
                          <select value={b.lines} onChange={(e) => setB({ lines: e.target.value as TitleBlink["lines"] })} style={{ ...input, width: "auto" }}>
                            <option value="all">두 줄 다</option>
                            <option value="1">1줄만</option>
                            <option value="2">2줄만</option>
                          </select>
                          <select value={b.speed} onChange={(e) => setB({ speed: e.target.value as TitleBlink["speed"] })} style={{ ...input, width: "auto" }}>
                            <option value="slow">느리게</option>
                            <option value="normal">보통</option>
                            <option value="fast">빠르게</option>
                          </select>
                          <label style={label}>
                            처음
                            <input type="number" min={0} max={60} step={0.5} value={b.seconds} onChange={(e) => setB({ seconds: Math.max(0, Number(e.target.value) || 0) })} style={{ ...input, width: "56px" }} />
                            초만 (0 = 내내)
                          </label>
                          <span style={{ fontSize: "11px", color: "#94a3b8" }}>미리보기는 한 장면이라 깜빡임은 합친 영상에서 확인돼요</span>
                        </>
                      )}
                    </div>
                  );
                })()}
                {payload?.title_shrunk && payload.title_shrunk.length > 0 && (
                  <span style={{ fontSize: "11.5px", color: "#fcd34d" }}>ⓘ 화면 폭을 넘어서 글자를 자동으로 줄여요: {payload.title_shrunk.join(" / ")}</span>
                )}

                <hr style={{ border: "none", borderTop: "1px solid rgba(255,255,255,0.1)", margin: "4px 0" }} />
                {/* ⬆️ 위: 대제목 글자 · 위 띠 — 각각 따로 위치 */}
                {(["top_band", "bottom_band"] as const).map((key) => {
                  const isTop = key === "top_band";
                  const b = settings[key];
                  const auto = isTop ? settings.top_band.auto_height : settings.bottom_band.auto;
                  const topBox = payload?.band_boxes?.top;
                  const bottomBox = payload?.band_boxes?.bottom;
                  const bandPos = isTop
                    ? auto ? topBox?.top_pct ?? settings.top_band.top_pct : settings.top_band.top_pct
                    : auto ? bottomBox?.from_bottom_pct ?? settings.bottom_band.from_bottom_pct : settings.bottom_band.from_bottom_pct;
                  const bandH = auto ? ((isTop ? topBox?.height_pct : bottomBox?.height_pct) ?? b.height_pct) : b.height_pct;
                  // 띠를 움직이면 글자와 따로 고정 (지금 보이는 값에서 시작)
                  const setBand = (pos: number, h: number) =>
                    patchSettings((s) =>
                      isTop
                        ? { ...s, top_band: { ...s.top_band, auto_height: false, top_pct: pos, height_pct: h } }
                        : { ...s, bottom_band: { ...s.bottom_band, auto: false, from_bottom_pct: pos, height_pct: h } }
                    );
                  const fitToText = () =>
                    patchSettings((s) =>
                      isTop
                        ? { ...s, top_band: { ...s.top_band, auto_height: true, pad_pct: 2.2, shift_pct: 0 } }
                        : { ...s, bottom_band: { ...s.bottom_band, auto: true, pad_pct: 2.5, shift_pct: 0 } }
                    );
                  const sub = payload?.subtitle_pos;
                  return (
                    <div key={key} style={{ border: "1px solid rgba(255,255,255,0.12)", borderRadius: "8px", padding: "8px 10px", display: "flex", flexDirection: "column", gap: "7px" }}>
                      <strong style={{ fontSize: "12.5px", color: "#f8fafc" }}>{isTop ? "⬆️ 위 — 대제목" : "⬇️ 아래 — 자막"}</strong>

                      {/* 글자 위치 */}
                      <div style={{ display: "flex", gap: "12px", flexWrap: "wrap", alignItems: "center" }}>
                        <span style={{ fontSize: "12px", fontWeight: 700, color: "#a7f3d0", width: "64px" }}>{isTop ? "대제목" : "자막"} 글자</span>
                        {isTop ? (
                          <>
                            {numSlider("위치 (위에서)", t.y_pct, 0, 90, 0.5, "%", (v) => patchSettings((s) => ({ ...s, title: { ...s.title, y_pct: v } })))}
                            {numSlider("줄 간격", t.line_gap ?? 1.22, 0.9, 2.5, 0.02, "배", (v) => patchSettings((s) => ({ ...s, title: { ...s.title, line_gap: v } })))}
                          </>
                        ) : sub?.custom_xy ? (
                          <span style={{ fontSize: "11.5px", color: "#fcd34d" }}>자막을 화면에서 직접 끌어 놓은 위치를 쓰고 있어요 — 아래 [💬 자막 설정]에서 바꿔 주세요.</span>
                        ) : (
                          <>
                            {numSlider(
                              sub?.position === "top" ? "위치 (위에서)" : "위치 (아래에서)",
                              subOffset ?? sub?.offset_pct ?? 14.5,
                              0,
                              60,
                              0.5,
                              "%",
                              (v) => setSubtitleOffset(v)
                            )}
                            <span style={{ fontSize: "10.5px", color: "#94a3b8" }}>자막 설정의 위치와 같은 값이에요</span>
                          </>
                        )}
                      </div>
                      <div style={helpBox}>
                        {isTop ? (
                          <>
                            <span>
                              • <b>위치 (위에서)</b>: 화면 맨 위에서 몇 % 아래에 대제목 첫 줄을 놓을지 정해요. <b>0%</b>면 맨 위에 붙고, 숫자를 키우면 아래로 내려가요.
                              레퍼런스처럼 위쪽에 두려면 <b>5~10%</b> 추천 · 지금 <b>{t.y_pct.toFixed(1)}%</b>
                            </span>
                            <span>
                              • <b>줄 간격</b>: 1줄과 2줄 사이 간격 (글자 크기의 몇 배) · 지금 <b>{(t.line_gap ?? 1.22).toFixed(2)}배</b> · 붙이려면 1.0~1.1, 띄우려면 1.4 이상
                            </span>
                          </>
                        ) : (
                          <span>
                            • <b>위치 (아래에서)</b>: 화면 맨 아래에서 몇 % 위에 자막을 놓을지 정해요. 숫자를 키우면 위로 올라가요. 보통 <b>12~25%</b> · 자막 설정의 위치와 같은 값이에요
                          </span>
                        )}
                      </div>

                      {/* 띠 위치 */}
                      <div style={{ display: "flex", gap: "12px", flexWrap: "wrap", alignItems: "center" }}>
                        <label style={{ ...label, width: "64px", color: "#a7f3d0", fontWeight: 700 }}>
                          <input type="checkbox" checked={b.enabled} onChange={(e) => patchSettings((s) => ({ ...s, [key]: { ...s[key], enabled: e.target.checked } }))} />
                          띠
                        </label>
                        {b.enabled ? (
                          <>
                            {numSlider(isTop ? "위치 (위에서)" : "위치 (아래에서)", Number(bandPos ?? 0), 0, isTop ? 95 : 80, 0.5, "%", (v) => setBand(v, Number(bandH)))}
                            {numSlider("두께", Number(bandH ?? 10), 1, 80, 0.5, "%", (v) => setBand(Number(bandPos ?? 0), v))}
                            <label style={label}>
                              색
                              <input type="color" value={b.color} onChange={(e) => patchSettings((s) => ({ ...s, [key]: { ...s[key], color: e.target.value } }))} style={{ width: "28px", height: "24px", padding: 0, border: "none", background: "transparent" }} />
                            </label>
                            {numSlider("진하기", b.opacity, 0, 100, 1, "%", (v) => patchSettings((s) => ({ ...s, [key]: { ...s[key], opacity: v } })))}
                            {auto ? (
                              <span style={{ fontSize: "11px", color: "#a7f3d0" }} title="글자를 옮기면 띠도 따라 움직여요">📎 글자에 맞춰 따라감</span>
                            ) : (
                              <button type="button" className="secondary-button" style={{ width: "auto", fontSize: "11px", padding: "2px 8px" }} onClick={fitToText} title="띠를 글자 위치·크기에 맞추고, 이후 글자를 옮기면 띠도 따라가게">
                                📎 글자에 맞추기
                              </button>
                            )}
                          </>
                        ) : (
                          <span style={{ fontSize: "11px", color: "#94a3b8" }}>꺼짐 (체크하면 {isTop ? "대제목" : "자막"} 뒤에 반투명 띠를 깔아요)</span>
                        )}
                      </div>
                      {b.enabled && (
                        <div style={helpBox}>
                          <span>
                            • <b>띠 위치</b>: {isTop ? "화면 맨 위에서 몇 % 아래부터 띠를 깔지" : "화면 맨 아래에서 몇 % 위부터 띠를 깔지"} · <b>두께</b>: 띠 높이(화면의 %) ·{" "}
                            <b>진하기</b>: 0%는 투명, 100%는 완전히 가림 (은은하게는 50~65%)
                          </span>
                          <span>
                            • 띠를 움직이면 글자와 따로 고정돼요 · <b>📎 글자에 맞추기</b>를 누르면 띠가 글자를 감싸고 글자를 따라 움직여요
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
                <span style={{ fontSize: "11px", color: "#94a3b8" }}>아래 띠는 [전체 씬 합치기] 결과에만 들어가요 (씬 카드 미리보기에는 없음). 띠·자막 위치를 바꾸면 합칠 때 자동으로 다시 만들어요.</span>
              </div>

              <div style={{ flex: "0 0 auto", display: "flex", flexDirection: "column", gap: "6px", alignItems: "flex-start" }}>
                <button type="button" className="secondary-button" style={{ width: "auto", fontSize: "12px", padding: "5px 12px" }} disabled={previewBusy} onClick={() => void makePreview()}>
                  {previewBusy ? "⏳ 그리는 중..." : "🖼️ 미리보기 새로 그리기"}
                </button>
                <span style={{ fontSize: "10.5px", color: "#94a3b8", width: "180px" }}>설정을 바꾸면 1초 뒤 자동으로 다시 그려요. 합친 영상에는 아래 [다시 합치기]를 눌러야 들어가요.</span>
                {payload?.preview_url ? (
                  <img
                    src={`${payload.preview_url}?t=${payload.preview_mtime ?? 0}`}
                    alt="대제목·띠 미리보기"
                    style={{ width: productionState?.aspect_ratio === "16:9" ? "320px" : "180px", borderRadius: "8px", border: "1px solid #10b981", background: "#000" }}
                  />
                ) : (
                  <span style={{ fontSize: "11px", color: "#94a3b8", width: "180px" }}>첫 번째 고른 씬 화면에 대제목·띠·자막을 얹어 보여줘요.</span>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 🎞️ 씬 전환 효과 */}
      {settings && (() => {
        const tr = settings.transition ?? { type: "none" as TransitionType, seconds: 0.35 };
        const setTr = (patch: Partial<{ type: TransitionType; seconds: number }>) =>
          patchSettings((s) => ({ ...s, transition: { ...(s.transition ?? { type: "none", seconds: 0.35 }), ...patch } }));
        return (
          <div style={{ ...section, display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
            <span style={{ fontWeight: 800, color: "#e2e8f0" }}>🎞️ 씬 전환 효과</span>
            <select value={tr.type} onChange={(e) => setTr({ type: e.target.value as TransitionType })}
              style={{ fontSize: "12.5px", padding: "4px 6px", borderRadius: "6px", background: "#0f172a", color: "#e2e8f0", border: "1px solid #334155" }}>
              {TRANSITIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            {tr.type !== "none" && (
              <>
                <span style={{ fontSize: "12px", color: "#cbd5e1" }}>길이</span>
                <input type="range" min={0.15} max={1} step={0.05} value={tr.seconds} onChange={(e) => setTr({ seconds: Number(e.target.value) })} style={{ width: "110px" }} />
                <span style={{ fontSize: "12px", color: "#e2e8f0", width: "42px" }}>{tr.seconds.toFixed(2)}초</span>
                <span style={{ fontSize: "11px", color: "#94a3b8" }}>씬과 씬이 이 길이만큼 겹쳐요 (전체 길이가 조금 줄어요) · 합친 영상에서 보여요</span>
              </>
            )}
          </div>
        );
      })()}

      {/* 3. 자막 설정 */}
      <div style={section}>
        <button type="button" style={sectionHead} onClick={() => setOpenSubs(!openSubs)} aria-expanded={openSubs}>
          <span>
            💬 자막 설정 <span style={{ fontWeight: 500, color: "#a7f3d0" }}>· 글꼴·크기·자간·위치·외곽선 (바꾸면 씬이 자동으로 다시 합쳐져요)</span>
          </span>
          <span>{openSubs ? "▲" : "▼"}</span>
        </button>
        {openSubs && (
          <div style={{ padding: "8px", background: "#ffffff", color: "#0f172a" }}>
            <SubtitleStyleBlock projectId={projectId} productionState={productionState} onUpdated={onUpdated} />
          </div>
        )}
      </div>

      <div style={{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap" }}>
        <button
          type="button"
          className="primary-button"
          disabled={disabled || busy || missing.length > 0 || included.length === 0}
          onClick={() => void run()}
          style={{
            width: "auto",
            padding: "9px 18px",
            fontSize: "14px",
            fontWeight: 700,
            ...(info?.stale ? { background: "#f59e0b", borderColor: "#d97706", color: "#1c1917" } : { background: "#10b981", borderColor: "#059669" })
          }}
        >
          {busy ? (
            <span style={{ display: "inline-flex", gap: "6px", alignItems: "center" }}>
              <span className="spinner-icon">⏳</span> 합치는 중... {elapsed}초
            </span>
          ) : info?.stale ? (
            `⚠️ 바뀐 내용으로 선택한 ${included.length}개 씬 다시 합치기`
          ) : src ? (
            `🔄 선택한 ${included.length}개 씬 다시 합치기`
          ) : (
            `🎬 선택한 ${included.length}개 씬 합치기 (mp4 만들기)`
          )}
        </button>
        <span style={{ fontSize: "11.5px", color: "#a7f3d0" }}>합쳐지지 않았거나 바뀐 씬은 자동으로 먼저 합쳐요</span>
      </div>
      {included.length === 0 && <span style={{ fontSize: "12px", color: "#fca5a5" }}>⚠️ 합칠 씬을 하나 이상 눌러서 넣어 주세요.</span>}
      {missing.length > 0 && (
        <span style={{ fontSize: "12px", color: "#fca5a5" }}>
          ⚠️ 씬 {missing.map((p) => p.scene_id).join(", ")}에 영상도 시작 이미지도 없어요. 먼저 만들거나 빼 주세요.
        </span>
      )}
      {info?.stale && (
        <span style={{ fontSize: "12px", color: "#fcd34d" }}>
          아래 영상은 예전 설정으로 합친 거예요. 고른 씬·순서·대제목·띠나 씬 영상·성우·자막이 바뀌었으니 [다시 합치기]를 눌러야 적용돼요.
        </span>
      )}
      {error && <span style={{ fontSize: "12px", color: "#fca5a5" }}>⚠️ {error}</span>}

      {src ? (
        <div style={{ display: "flex", gap: "16px", flexWrap: "wrap", alignItems: "flex-start" }}>
          <video
            key={src}
            controls
            preload="metadata"
            src={src}
            style={{ width: productionState?.aspect_ratio === "16:9" ? "min(100%, 560px)" : "260px", borderRadius: "8px", background: "#000", border: "1px solid #10b981" }}
          />
          <div style={{ display: "flex", flexDirection: "column", gap: "8px", fontSize: "12.5px" }}>
            <span>
              ⏱️ 길이 <strong>{info?.duration ? `${info.duration.toFixed(1)}초` : "-"}</strong> · 🎞️ {info?.scene_count ?? scenes.length}개 씬
              {info?.has_title ? " · 🏷️ 대제목" : ""}
            </span>
            {info?.order && info.order.length > 0 && <span style={{ color: "#a7f3d0" }}>순서: 씬 {info.order.join(" → ")}</span>}
            {info?.excluded && info.excluded.length > 0 && <span style={{ color: "#94a3b8" }}>뺀 씬: {info.excluded.join(", ")}</span>}
            {info?.still_scenes && info.still_scenes.length > 0 && (
              <span style={{ color: "#c7d2fe" }}>🖼️ 정지 화면으로 채운 씬: {info.still_scenes.join(", ")}</span>
            )}
            <button type="button" className="secondary-button" onClick={() => setBig(true)} style={{ width: "auto", padding: "6px 12px" }}>
              🔍 크게 보기
            </button>
            <a
              href={merged ?? undefined}
              download="all_scenes_merged.mp4"
              className="secondary-button"
              style={{ width: "auto", padding: "6px 12px", textAlign: "center", textDecoration: "none" }}
            >
              ⬇️ mp4 다운로드
            </a>
          </div>
        </div>
      ) : (
        <span style={{ fontSize: "12px", color: "#94a3b8" }}>버튼을 누르면 완성된 영상을 여기서 바로 보고 내려받을 수 있어요.</span>
      )}

      {big && src && (
        <div
          role="dialog"
          aria-label="전체 합친 영상 크게 보기"
          onClick={() => setBig(false)}
          style={{ position: "fixed", inset: 0, zIndex: 1000, background: "rgba(2, 6, 23, 0.9)", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: "10px", padding: "16px" }}
        >
          <div style={{ color: "#f8fafc", fontSize: "14px", fontWeight: 700 }}>🎬 전체 합친 영상</div>
          <video controls autoPlay src={src} onClick={(e) => e.stopPropagation()} style={{ maxWidth: "min(96vw, 1200px)", maxHeight: "82vh", borderRadius: "8px", background: "#000" }} />
          <button type="button" className="secondary-button" onClick={() => setBig(false)} style={{ width: "auto", padding: "6px 14px" }}>
            ✕ 닫기
          </button>
        </div>
      )}
    </div>
  );
}
