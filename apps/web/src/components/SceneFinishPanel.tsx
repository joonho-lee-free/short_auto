import { useEffect, useMemo, useRef, useState } from "react";

import { uploadSceneVideo } from "../api";
import { SceneSubtitleFx } from "./SceneSubtitleFx";
import type { ProductionState, VideoSceneItem } from "../types";

/**
 * 🎬 씬 마무리 (씬 카드 안)
 *  1. 📤 화면만 교체 — 무음 클립 등을 올리면 이 씬 나레이션·자막을 그 위에 입힘
 *  2. ✏️ 씬 자막 고치기 — 빈 줄 = 다음 자막 화면, Enter = 줄바꿈. 실제 글자 폭 게이지로 잘림 확인
 *  3. 🎬 이 씬 최종 클립 — 버전별 저장 (outputs/<프로젝트>/final_clips/)
 *     전체(영상+나레이션+자막) / 영상+나레이션 / 영상+자막 / 영상만
 */

interface LayoutParams {
  readonly font: string;
  readonly bold: boolean;
  readonly css_size_px: number;
  readonly letter_spacing_px: number;
  readonly max_px: number;
  readonly max_chars: number;
  readonly lines: number;
  readonly font_found?: boolean;
  readonly split_mode?: "phrase" | "fill";
  readonly phrase_chars?: number;
}

export type ClipVariant = "full" | "voice" | "subs" | "clean";

interface ClipEntry {
  readonly exists: boolean;
  readonly label: string;
  readonly url?: string;
  readonly saved_path?: string;
  readonly mtime?: number;
  readonly size?: number;
}

type ClipMap = Partial<Record<ClipVariant, ClipEntry>>;

export const CLIP_VARIANTS: readonly { readonly id: ClipVariant; readonly icon: string; readonly label: string; readonly file: string }[] = [
  { id: "full", icon: "🎬", label: "영상 + 나레이션 + 자막", file: "final" },
  { id: "voice", icon: "🗣️", label: "영상 + 나레이션 (자막 없음)", file: "voice" },
  { id: "subs", icon: "💬", label: "영상 + 자막 (나레이션 없음)", file: "subs" },
  { id: "clean", icon: "🎞️", label: "영상만", file: "clean" }
];

interface SceneSubtitlesInfo {
  readonly scene_id: number;
  readonly narration: string;
  readonly source: "manual" | "auto";
  readonly manual_outdated: boolean;
  readonly auto: readonly string[];
  readonly cues: readonly string[];
  readonly params: LayoutParams;
  readonly voice_duration: number | null;
  readonly final_clips: ClipMap;
  readonly warning?: string;
}

interface SceneFinishPanelProps {
  readonly projectId: string;
  readonly scene: VideoSceneItem;
  readonly disabled?: boolean;
  readonly onUpdated: (next: ProductionState) => void;
  /** "subtitles" = 자막 고치기만 (씬 카드 위쪽 ✏️ 자막 — 이미지·영상 만들기 전에도) */
  readonly only?: "subtitles";
  readonly defaultOpen?: boolean;
  readonly onClose?: () => void;
}

const base = (projectId: string, sceneId: number) =>
  `/api/projects/${encodeURIComponent(projectId)}/production/scenes/${sceneId}`;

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

/** 텍스트 영역 ↔ 자막 화면 목록: 빈 줄로 화면 구분 */
function toCues(text: string): string[] {
  return text
    .replace(/\r/g, "")
    .split(/\n\s*\n/)
    .map((c) =>
      c
        .split("\n")
        .map((l) => l.trim())
        .filter(Boolean)
        .join("\n")
    )
    .filter(Boolean);
}

function fromCues(cues: readonly string[]): string {
  return cues.join("\n\n");
}

const norm = (s: string) => s.replace(/\s+/g, "");

let canvasCtx: CanvasRenderingContext2D | null = null;

function useMeasurer(params: LayoutParams | null) {
  return useMemo(() => {
    if (!params) return (_: string) => 0;
    if (!canvasCtx && typeof document !== "undefined") {
      canvasCtx = document.createElement("canvas").getContext("2d");
    }
    const fontCss = `${params.bold ? 800 : 500} ${params.css_size_px}px "${params.font}", "Malgun Gothic", sans-serif`;
    return (line: string) => {
      const t = line.trim();
      if (!t) return 0;
      let w = t.length * params.css_size_px * 0.92; // 측정 불가 환경 대비 근사치
      if (canvasCtx) {
        canvasCtx.font = fontCss;
        const m = canvasCtx.measureText(t).width;
        if (m > 0) w = m;
      }
      return w + params.letter_spacing_px * Math.max(0, t.length - 1);
    };
  }, [params]);
}

const box = {
  background: "#f8fafc",
  border: "1px solid #c7d2fe",
  borderRadius: "8px",
  padding: "8px 10px",
  color: "#0f172a",
  display: "flex",
  flexDirection: "column",
  gap: "6px"
} as const;

const smallBtn = { fontSize: "12px", padding: "4px 10px" } as const;

export function SceneFinishPanel({ projectId, scene, disabled, onUpdated, only, defaultOpen, onClose }: SceneFinishPanelProps) {
  const [open, setOpen] = useState(Boolean(defaultOpen));
  const [info, setInfo] = useState<SceneSubtitlesInfo | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [clips, setClips] = useState<ClipMap>({});
  const [shown, setShown] = useState<ClipVariant>("full");
  const [lastResult, setLastResult] = useState<{ variant: ClipVariant; subtitle_error?: string } | null>(null);
  const [autoClip, setAutoClip] = useState(true);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const sid = scene.scene_id;
  const measure = useMeasurer(info?.params ?? null);

  async function load() {
    setError(null);
    try {
      const data = await call<SceneSubtitlesInfo>(`${base(projectId, sid)}/subtitles`);
      setInfo(data);
      setDraft(fromCues(data.cues));
      setClips(data.final_clips ?? {});
    } catch (err) {
      setError(err instanceof Error ? err.message : "자막 정보를 불러오지 못했어요");
    }
  }

  // 펼칠 때 / 나레이션이 바뀌었을 때 다시 불러오기
  useEffect(() => {
    if (open) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, projectId, sid, scene.narration, scene.subtitle_state]);

  const cues = toCues(draft);
  const params = info?.params ?? null;
  const voiceDur = info?.voice_duration ?? scene.voice_duration ?? null;
  const totalChars = cues.reduce((n, c) => n + Math.max(1, norm(c).length), 0);
  const changedText = info ? norm(cues.join("").replace(/\*/g, "")) !== norm(info.narration) : false;
  const dirty = info ? fromCues(info.cues) !== fromCues(cues) : false;
  const anyOverflow =
    params !== null && cues.some((c) => c.split("\n").length > params.lines || c.split("\n").some((l) => measure(l) > params.max_px));

  async function saveCues(next: string[] | null) {
    setBusy(next ? "save" : "reset");
    setError(null);
    setMessage(null);
    try {
      const data = await call<SceneSubtitlesInfo>(`${base(projectId, sid)}/subtitles`, {
        method: "PUT",
        body: JSON.stringify({ cues: next, rebuild_preview: true })
      });
      setInfo(data);
      setDraft(fromCues(data.cues));
      setClips(data.final_clips ?? {});
      setMessage(
        data.warning ||
          (next ? "✅ 자막 저장 · 미리보기·합치기·최종 렌더링·캡컷 SRT에 모두 적용돼요" : "↩️ 자동 나누기로 되돌렸어요")
      );
      await refreshState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장 실패");
    } finally {
      setBusy(null);
    }
  }

  async function refreshState() {
    try {
      onUpdated(await call<ProductionState>(`/api/projects/${encodeURIComponent(projectId)}/production`));
    } catch {
      // 상태 새로고침 실패는 무시
    }
  }

  async function makeClip(variant: ClipVariant) {
    setBusy(`clip_${variant}`);
    setError(null);
    setMessage(null);
    try {
      const data = await call<{ result: { variant: ClipVariant; path: string; subtitle_error?: string }; final_clips: ClipMap }>(
        `${base(projectId, sid)}/final-clip?variant=${variant}`,
        { method: "POST" }
      );
      setClips(data.final_clips ?? {});
      setShown(variant);
      setLastResult({ variant, subtitle_error: data.result.subtitle_error });
      setMessage(`✅ 저장: ${data.result.path}`);
      if (variant === "full") await refreshState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "클립 만들기 실패");
    } finally {
      setBusy(null);
    }
  }

  async function replaceScreen(file: File) {
    if (scene.generated_video_url && !window.confirm("이 씬 영상을 올린 영상으로 바꿀까요? (기존 영상은 지워져요)")) return;
    setBusy("upload");
    setError(null);
    setMessage(null);
    try {
      const next = await uploadSceneVideo(projectId, sid, file, { finished: false, saveToLibrary: false, libraryName: "" });
      onUpdated(next);
      setMessage("📤 화면을 교체했어요 (이 씬 나레이션·자막을 입혀요)");
      if (autoClip) {
        setBusy(null);
        await makeClip("full");
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "업로드 실패";
      setError(/not found|404|405/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    } finally {
      setBusy(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  const isBusy = Boolean(disabled) || busy !== null;
  // ✏️ 자막은 글만 저장하는 거라 다른 씬 이미지·영상을 만드는 중에도 고칠 수 있게 (이 패널 자체 작업만 기다림)
  const subBusy = busy !== null;

  return (
    <div style={{ border: "1.5px solid #6366f1", borderRadius: "8px", overflow: "hidden" }}>
      <button
        type="button"
        onClick={() => {
          if (only && open && onClose) onClose();
          else setOpen(!open);
        }}
        aria-expanded={open}
        style={{
          width: "100%",
          textAlign: "left",
          background: "#eef2ff",
          border: "none",
          padding: "7px 10px",
          fontSize: "13px",
          fontWeight: "bold",
          color: "#3730a3",
          cursor: "pointer",
          display: "flex",
          justifyContent: "space-between",
          gap: "8px"
        }}
      >
        <span>{only ? `✏️ 씬 ${sid} 자막 고치기 — 이미지·영상 만들기 전에도, 만든 뒤에도 저장돼요` : `🎬 씬 ${sid} 마무리 — 화면만 교체 · 자막 고치기 · 최종 클립`}</span>
        <span style={{ fontWeight: "normal", color: "#6366f1" }}>
          {scene.clip_mode === "video" ? "📤 올린 화면 사용 중 · " : ""}
          {open ? "▲ 접기" : "▼ 열기"}
        </span>
      </button>

      {open && (
        <div style={{ padding: "8px", display: "flex", flexDirection: "column", gap: "8px", background: "#ffffff" }}>
          {/* 1. 화면만 교체 */}
          {!only && <div style={box}>
            <strong style={{ fontSize: "13px" }}>1. 📤 화면만 교체 (무음 클립 OK)</strong>
            <span style={{ fontSize: "12px", color: "#475569" }}>
              올린 영상의 소리는 쓰지 않고, 이 씬 <b>성우 음성 + 자막</b>을 그 위에 입혀요. 영상이 나레이션보다 짧거나 길면 속도를 맞춰요. (영상 생성 크레딧 안 듦)
            </span>
            <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
              <button type="button" className="secondary-button" style={smallBtn} disabled={isBusy} onClick={() => fileRef.current?.click()}>
                {busy === "upload" ? "⏳ 올리는 중..." : "🎞️ 영상 파일 선택해서 교체"}
              </button>
              <label style={{ fontSize: "12px", display: "inline-flex", alignItems: "center", gap: "4px" }}>
                <input type="checkbox" checked={autoClip} onChange={(e) => setAutoClip(e.target.checked)} /> 올린 뒤 바로 최종 클립 만들기
              </label>
              <input
                ref={fileRef}
                type="file"
                accept="video/*"
                style={{ display: "none" }}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void replaceScreen(f);
                }}
              />
            </div>
          </div>

          }
          {/* 2. 자막 고치기 */}
          <div style={box}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
              <strong style={{ fontSize: "13px" }}>
                {only ? "✏️ 자막" : "2. ✏️ 씬 자막 고치기"}{" "}
                <span style={{ fontSize: "11px", padding: "1px 6px", borderRadius: "4px", background: info?.source === "manual" ? "#dcfce7" : "#e0e7ff", color: info?.source === "manual" ? "#166534" : "#3730a3" }}>
                  {info?.source === "manual" ? "직접 수정됨" : "자동 나누기"}
                </span>
              </strong>
              {params && (
                <span style={{ fontSize: "11px", color: "#64748b" }}>
                  {params.font} {Math.round(params.css_size_px)}px ·{" "}
                  {params.split_mode === "fill" ? `한 화면 최대 ${params.lines}줄 · 줄당 ${params.max_chars}자` : `✂️ 짧게 끊기 · 한 화면 최대 ${params.phrase_chars ?? 12}자`}
                </span>
              )}
            </div>
            <span style={{ fontSize: "12px", color: "#475569" }}>
              <b>빈 줄</b> = 다음 자막 화면, <b>Enter</b> = 같은 화면 안 줄바꿈, <b style={{ color: "#b45309" }}>*단어*</b> = ✨ 강조 (색·크기는 자막 설정). 음성은 그대로 두고 자막만 바뀌어요.
            </span>
            <SceneSubtitleFx projectId={projectId} scene={scene} disabled={disabled || subBusy} onUpdated={onUpdated} />
            {info?.manual_outdated && (
              <span style={{ fontSize: "12px", color: "#b45309" }}>⚠️ 나레이션이 바뀌어서 예전에 고친 자막 대신 자동 나누기를 쓰고 있어요.</span>
            )}

            <textarea
              aria-label={`Scene ${sid} 자막`}
              rows={Math.min(14, Math.max(4, draft.split("\n").length + 1))}
              value={draft}
              disabled={subBusy || !info}
              onChange={(e) => setDraft(e.target.value)}
              style={{ width: "100%", fontSize: "14px", lineHeight: 1.5, padding: "6px 8px", borderRadius: "6px", border: "1px solid #cbd5e1", fontFamily: "inherit", boxSizing: "border-box" }}
            />

            {/* 화면별 실제 폭 게이지 */}
            {params && cues.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                {cues.map((c, idx) => {
                  const lines = c.split("\n");
                  const secs = voiceDur ? (voiceDur * Math.max(1, norm(c).length)) / Math.max(1, totalChars) : null;
                  const tooMany = lines.length > params.lines;
                  return (
                    <div key={idx} style={{ border: "1px solid #e2e8f0", borderRadius: "6px", padding: "4px 6px", background: tooMany ? "#fef2f2" : "#ffffff" }}>
                      <div style={{ fontSize: "11px", color: "#64748b", marginBottom: "2px" }}>
                        화면 {idx + 1}
                        {secs !== null && ` · 약 ${secs.toFixed(1)}초`}
                        {tooMany && <span style={{ color: "#b91c1c", fontWeight: "bold" }}> · {params.lines}줄 초과</span>}
                      </div>
                      {lines.map((ln, li) => {
                        const plain = ln.replace(/\*([^*]+)\*/g, "$1");
                        const ratio = measure(plain) / params.max_px;
                        const over = ratio > 1 || plain.length > params.max_chars;
                        return (
                          <div key={li} style={{ display: "flex", alignItems: "center", gap: "6px", fontSize: "12.5px" }}>
                            <span style={{ flex: "1 1 auto", minWidth: 0, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", color: over ? "#b91c1c" : "#0f172a" }}>
                              {ln.split(/(\*[^*]+\*)/g).map((part, pi) =>
                                /^\*[^*]+\*$/.test(part) ? <b key={pi} style={{ color: "#b45309", background: "#fef3c7", borderRadius: "3px", padding: "0 2px" }}>{part.slice(1, -1)}</b> : part)}
                            </span>
                            <span style={{ flex: "0 0 90px", height: "6px", background: "#e2e8f0", borderRadius: "3px", overflow: "hidden" }} title={`화면 폭의 ${Math.round(ratio * 100)}%`}>
                              <span style={{ display: "block", height: "100%", width: `${Math.min(100, ratio * 100)}%`, background: over ? "#ef4444" : ratio > 0.9 ? "#f59e0b" : "#22c55e" }} />
                            </span>
                            <span style={{ flex: "0 0 auto", fontSize: "11px", color: over ? "#b91c1c" : "#64748b" }}>
                              {over ? "잘림" : `${Math.round(ratio * 100)}%`}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}

            {changedText && (
              <span style={{ fontSize: "11.5px", color: "#92400e" }}>ⓘ 나레이션과 글자가 달라요 — 자막만 이렇게 나오고 음성은 그대로예요.</span>
            )}

            <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
              <button
                type="button"
                className="primary-button"
                style={{ ...smallBtn, width: "auto" }}
                // 고친 게 없어도 자동 나누기 결과를 '이대로 고정' 저장할 수 있게 (이미 직접 저장된 그대로면 잠금)
                disabled={subBusy || !info || cues.length === 0 || (!dirty && info?.source === "manual")}
                title={!dirty && info?.source !== "manual" ? "지금 보이는 자동 나누기를 그대로 고정해서 저장해요 (나중에 자동 규칙이 바뀌어도 이대로 유지)" : undefined}
                onClick={() => {
                  if (anyOverflow && !window.confirm("화면 밖으로 잘리는 줄이 있어요. 그래도 저장할까요?")) return;
                  void saveCues(cues);
                }}
              >
                {busy === "save" ? "⏳ 저장 중..." : !dirty && info?.source !== "manual" ? "💾 이대로 저장 (고정)" : "💾 자막 저장"}
              </button>
              <button
                type="button"
                className="secondary-button"
                style={smallBtn}
                disabled={subBusy || !info}
                onClick={() => info && setDraft(fromCues(info.auto))}
                title="실제 글자 폭과 문장·쉼표·연결어미 기준으로 다시 나눈 결과를 편집창에 불러와요 (저장 전까지 적용 안 됨)"
              >
                ✨ 자동 나누기 불러오기
              </button>
              {info?.source === "manual" && (
                <button type="button" className="secondary-button" style={smallBtn} disabled={subBusy} onClick={() => void saveCues(null)}>
                  {busy === "reset" ? "⏳..." : "↩️ 자동으로 되돌리기"}
                </button>
              )}
              {dirty && (
                <button type="button" className="secondary-button" style={smallBtn} disabled={subBusy} onClick={() => info && setDraft(fromCues(info.cues))}>
                  취소
                </button>
              )}
              {!dirty && info?.source === "manual" && (
                <span style={{ fontSize: "11.5px", color: "#15803d", alignSelf: "center" }}>✅ 이 자막으로 저장돼 있어요 — 편집창에서 글자·줄바꿈·빈 줄을 바꾸면 다시 저장할 수 있어요</span>
              )}
            </div>
          </div>

          {/* 3. 최종 클립 (버전별) */}
          {!only && <div style={box}>
            <strong style={{ fontSize: "13px" }}>3. 🎬 이 씬 최종 클립 — 버전별로 따로 저장</strong>
            <span style={{ fontSize: "12px", color: "#475569" }}>
              저장 위치: <code>outputs/{projectId}/final_clips/</code> · 모든 버전 길이가 같고 자막 시간은 나레이션 타이밍 그대로라 캡컷에서 바꿔 끼워도 싱크가 맞아요.
            </span>
            {scene.clip_mode === "finished" && (
              <span style={{ fontSize: "11.5px", color: "#b45309" }}>ⓘ "완성 영상" 씬이라 나레이션·자막 없이 영상 소리 그대로 저장돼요 (모든 버전 같음).</span>
            )}
            <div style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
              {CLIP_VARIANTS.map((v) => {
                const entry = clips[v.id];
                const working = busy === `clip_${v.id}`;
                return (
                  <div key={v.id} style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap", fontSize: "12.5px" }}>
                    <button
                      type="button"
                      className={v.id === "full" ? "primary-button" : "secondary-button"}
                      style={{ ...smallBtn, width: "auto", minWidth: "220px", textAlign: "left" }}
                      disabled={isBusy}
                      onClick={() => void makeClip(v.id)}
                      title={`scene_${String(sid).padStart(2, "0")}_${v.file}.mp4 로 저장`}
                    >
                      {working ? "⏳ 만드는 중..." : `${v.icon} ${v.label}${entry?.exists ? " 다시 만들기" : ""}`}
                    </button>
                    {entry?.exists && entry.url ? (
                      <>
                        <a href={`${entry.url}&t=${entry.mtime ?? 0}`} download style={{ color: "#2563eb" }}>
                          ⬇️ 받기
                        </a>
                        <button
                          type="button"
                          onClick={() => setShown(v.id)}
                          style={{ background: "transparent", border: "none", color: shown === v.id ? "#4338ca" : "#64748b", cursor: "pointer", fontSize: "12px", textDecoration: "underline", padding: 0 }}
                        >
                          {shown === v.id ? "▶ 미리보는 중" : "▶ 미리보기"}
                        </button>
                        <span style={{ color: "#94a3b8", fontSize: "11px" }}>
                          scene_{String(sid).padStart(2, "0")}_{v.file}.mp4{entry.size ? ` · ${(entry.size / 1024 / 1024).toFixed(1)}MB` : ""}
                        </span>
                      </>
                    ) : (
                      <span style={{ color: "#94a3b8", fontSize: "11px" }}>아직 없음</span>
                    )}
                  </div>
                );
              })}
            </div>
            {lastResult?.subtitle_error && (
              <span style={{ fontSize: "11.5px", color: "#b91c1c" }}>자막 입히기 실패 (글꼴 확인) — 자막 없이 저장됨: {lastResult.subtitle_error.slice(-160)}</span>
            )}
            {(() => {
              const entry = clips[shown];
              if (!entry?.exists || !entry.url) return null;
              return (
                <video
                  key={`${shown}_${entry.mtime ?? 0}`}
                  controls
                  preload="metadata"
                  src={`${entry.url}&t=${entry.mtime ?? 0}`}
                  style={{ width: "180px", maxWidth: "100%", borderRadius: "6px", background: "#000" }}
                />
              );
            })()}
          </div>}

          {message && <span style={{ fontSize: "12px", color: "#15803d" }}>{message}</span>}
          {error && <span style={{ fontSize: "12px", color: "#b91c1c" }}>⚠️ {error}</span>}
        </div>
      )}
    </div>
  );
}
