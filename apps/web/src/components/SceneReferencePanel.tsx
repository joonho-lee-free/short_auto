import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

import {
  applyFrameEdit, clearShopReference, deleteGuideSample, deleteScene, densifyGuideSamples, discardFrameEdit, editGuideFrame, eraseSceneText, listGuideSamples, pickGuideFrame,
  setShopReference, setShopSceneFields, shotApi,
} from "../api";
import type { ProductionState, SceneShot, VideoSceneItem } from "../types";
import { estimateCost, getPricingCache } from "../pricing";
import { FoldHead, useFold } from "./Fold";
import { GuideVideoBlock } from "./GuideVideoBlock";
import { GuideCutBlock } from "./CutTools";

/**
 * 🛍️ 쇼핑 쇼츠(벤치마킹)에서 넘어온 씬의 참고 이미지 · 배경 · 만들기/건너뛰기 (씬 카드 안)
 *  - 참고 이미지: 원본 대표 장면(구도 참고) / 상품 사진 / 직접 올리기 — 크게 보기 · 다운로드
 *    → [이미지 생성] 때 '구도는 참고 이미지, 제품 모양은 상품 사진, 공간·손은 새로' 로 시작 이미지를 만듦
 *    (참고 이미지가 결과물에 그대로 들어가지는 않음)
 *  - 원본 컷 참고: 그 컷의 역할 · 화면 · 카메라 · 말 · 화면 자막(역할·위치) + 우리 강조 문구
 *  - ⏭️ 건너뛰기: 일괄 생성에서 빠짐 (최종에서 빼려면 씬 삭제)
 */
// 원본 장면 글자 지우기 · 원본 컷을 씬 영상으로 · 1초 샘플/샷 · 프레임 편집 — 화면에서 숨김 (✂️ 컷 작업실로 대체, 2026-11-18). true 면 다시 보임.
const SHOW_IMAGE_CUT_TOOLS = false;

export function SceneReferencePanel({
  projectId,
  scene,
  productRefs,
  disabled,
  cacheBuster,
  onUpdated,
  onPreview,
}: {
  projectId: string;
  scene: VideoSceneItem;
  productRefs: readonly { name: string; url: string }[];
  disabled?: boolean;
  cacheBuster: number;
  onUpdated: (next: ProductionState) => void;
  onPreview: (src: string, title: string, detail: string) => void;
}) {
  const [open, setOpen] = useState(true);
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [bg, setBg] = useState(scene.background ?? "");
  useEffect(() => setBg(scene.background ?? ""), [scene.background]);

  const sid = scene.scene_id;
  const ref = scene.ref_image_url ? `${scene.ref_image_url}?t=${cacheBuster}` : "";
  const guide = scene.guide_frame_url ? `${scene.guide_frame_url}?t=${cacheBuster}` : "";
  const clean = scene.guide_clean_url ? `${scene.guide_clean_url}?t=${cacheBuster}` : "";
  const clip = scene.guide_clip_url ?? "";
  const [clipPop, setClipPop] = useState<number | null>(null);  // 원본 컷 팝업 (시작 초)
  const [refOpen, toggleRef] = useFold("guideRef");
  const hasText = Boolean(scene.guide_text?.has_text || scene.guide_text?.onscreen_original || scene.guide_text?.onscreen);
  const g = scene.guide_text ?? null;
  const skip = Boolean(scene.skip);
  const srcLabel =
    scene.ref_source === "guide" ? "원본 대표 장면 (구도 참고)"
      : scene.ref_source === "guide_sel" ? "원본 컷에서 고른 장면 (구도 참고)"
      : scene.ref_source === "guide_clean" ? "🧽 글자 지운 원본 장면 (구도 참고)"
      : scene.ref_source?.startsWith("product:") ? `상품 사진 · ${scene.ref_source.slice(8)}`
        : scene.ref_source === "upload" ? "직접 올린 사진 (구도 참고)"
          : scene.ref_role ? "참고 이미지" : "";

  async function run(key: string, fn: () => Promise<ProductionState>) {
    setBusy(key);
    setError(null);
    try {
      onUpdated(await fn());
      setPicking(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "실패했어요");
    } finally {
      setBusy(null);
    }
  }

  function upload(file: File | null) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => void run("upload", () => setShopReference(projectId, sid, { source: "upload", data_url: String(reader.result) }));
    reader.readAsDataURL(file);
  }

  const btn = (tone: "plain" | "primary" | "danger" = "plain") => ({
    padding: "5px 10px",
    borderRadius: "7px",
    fontSize: "0.78rem",
    fontWeight: 700,
    cursor: "pointer",
    border: tone === "primary" ? "none" : tone === "danger" ? "1px solid #f87171" : "1px solid #cbd5e1",
    background: tone === "primary" ? "#0f766e" : tone === "danger" ? "#fee2e2" : "#ffffff",
    color: tone === "primary" ? "#ffffff" : tone === "danger" ? "#991b1b" : "#0f172a",
  });

  return (
    <div style={{ border: `1.5px solid ${skip ? "#94a3b8" : "#f97316"}`, borderRadius: "8px", overflow: "hidden", opacity: skip ? 0.75 : 1 }}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        style={{ width: "100%", textAlign: "left", background: skip ? "#f1f5f9" : "#fff7ed", border: "none", padding: "8px 12px", cursor: "pointer",
          display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, fontWeight: 800, fontSize: "0.86rem", color: "#7c2d12" }}>
        <span>🛍️ 참고 이미지 · 원본 컷 {skip ? "· ⏭️ 건너뛰는 씬" : ""}{g?.role ? ` · ${g.role}` : ""}</span>
        <span style={{ fontSize: "0.78rem", color: "#9a3412" }}>{open ? "▲ 접기" : "▼ 펼치기"}</span>
      </button>
      {open && (
        <div style={{ padding: "10px 12px", display: "flex", flexDirection: "column", gap: 10, background: "#ffffff" }}>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "flex-start" }}>
            {/* 참고 이미지 */}
            <div style={{ display: "flex", flexDirection: "column", gap: 5, width: 150 }}>
              <div style={{ width: 150, height: 210, borderRadius: 8, border: "1px solid #fdba74", background: "#fff7ed", display: "flex",
                alignItems: "center", justifyContent: "center", overflow: "hidden" }}>
                {ref ? (
                  <img src={ref} alt={`Scene ${sid} 참고 이미지`} title="클릭하면 크게 봅니다"
                    onClick={() => onPreview(ref, `Scene ${sid} 참고 이미지 · ${srcLabel}`, scene.character_action ?? "")}
                    style={{ width: "100%", height: "100%", objectFit: "contain", cursor: "zoom-in" }} />
                ) : <span style={{ fontSize: "0.75rem", color: "#9a3412", textAlign: "center", padding: 6 }}>참고 이미지 없음</span>}
              </div>
              <span style={{ fontSize: "0.72rem", color: "#9a3412" }}>{srcLabel || "—"}</span>
              <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                {ref && <button type="button" style={btn()} onClick={() => onPreview(ref, `Scene ${sid} 참고 이미지 · ${srcLabel}`, scene.character_action ?? "")}>🔍 크게</button>}
                {ref && <a style={{ ...btn(), textDecoration: "none" }} href={ref} download={`scene_${String(sid).padStart(2, "0")}_참고.png`}>⬇️ 받기</a>}
              </div>
            </div>

            {/* ▶ 원본 컷 영상 (같은 크기, 누르면 팝업으로 크게) */}
            {clip && (
              <div style={{ display: "flex", flexDirection: "column", gap: 5, width: 150 }}>
                <div style={{ width: 150, height: 210, borderRadius: 8, border: "1px solid #c4b5fd", background: "#000", overflow: "hidden", position: "relative", cursor: "pointer" }}
                  title="클릭하면 크게 재생" onClick={() => setClipPop(0)}>
                  <video src={clip} muted autoPlay loop playsInline preload="metadata" style={{ width: "100%", height: "100%", objectFit: "contain" }} />
                  <span style={{ position: "absolute", right: 5, bottom: 5, background: "rgba(0,0,0,.6)", color: "#fff", fontSize: 11, borderRadius: 5, padding: "1px 6px" }}>▶ 크게</span>
                </div>
                <span style={{ fontSize: "0.72rem", color: "#6d28d9" }}>원본 컷 영상 (참고)</span>
              </div>
            )}

            {/* 바꾸기 */}
            <div style={{ flex: "1 1 260px", display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
              <div style={{ fontSize: "0.8rem", color: "#334155", lineHeight: 1.5 }}>
                [이미지 생성] 때 <strong>구도는 참고 이미지</strong>, <strong>제품 모양은 상품 사진</strong>을 따르고 <strong>공간·손·조명은 새로</strong> 만들어요.
                참고 이미지가 결과물에 그대로 들어가지는 않아요.
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {guide && (
                  <button type="button" style={btn(scene.ref_source === "guide" ? "primary" : "plain")} disabled={disabled || busy !== null}
                    onClick={() => void run("guide", () => setShopReference(projectId, sid, { source: "guide" }))}>🎞️ 원본 대표 장면</button>
                )}
                {SHOW_IMAGE_CUT_TOOLS && clean && (
                  <button type="button" style={btn(scene.ref_source === "guide_clean" ? "primary" : "plain")} disabled={disabled || busy !== null}
                    onClick={() => void run("clean", () => setShopReference(projectId, sid, { source: "guide_clean" }))}>🧽 글자 지운 장면</button>
                )}
                {SHOW_IMAGE_CUT_TOOLS && guide && hasText && (
                  <button type="button" style={btn()} disabled={disabled || busy !== null}
                    title="원본 대표 장면의 자막·글자만 AI로 지워요 (선택 · 이미지 1장 크레딧 약 2). 원본 캡처는 그대로 남아요."
                    onClick={() => void run("erase", () => eraseSceneText(projectId, sid))}>
                    {busy === "erase" ? "⏳ 글자 지우는 중…" : clean ? "🧽 글자 다시 지우기" : "🧽 글자 지우기 (선택)"}
                  </button>
                )}
                {productRefs.length > 0 && (
                  <button type="button" style={btn(scene.ref_source?.startsWith("product:") ? "primary" : "plain")} disabled={disabled || busy !== null}
                    onClick={() => setPicking(!picking)}>🛍️ 상품 사진으로 {picking ? "▲" : "▼"}</button>
                )}
                <label style={{ ...btn(scene.ref_source === "upload" ? "primary" : "plain"), display: "inline-block" }}>
                  {busy === "upload" ? "⏳ 올리는 중…" : "📤 직접 올리기"}
                  <input type="file" accept="image/*" style={{ display: "none" }} disabled={disabled || busy !== null}
                    onChange={(e) => { upload(e.target.files?.[0] ?? null); e.target.value = ""; }} />
                </label>
                {ref && (
                  <button type="button" style={btn("danger")} disabled={disabled || busy !== null}
                    onClick={() => void run("clear", () => clearShopReference(projectId, sid))}>✕ 빼기</button>
                )}
              </div>
              {picking && (
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {productRefs.map((p) => (
                    <button key={p.name} type="button" title={p.name} disabled={disabled || busy !== null}
                      onClick={() => void run("product", () => setShopReference(projectId, sid, { source: "product", name: p.name }))}
                      style={{ padding: 0, border: scene.ref_source === `product:${p.name}` ? "3px solid #0f766e" : "1px solid #cbd5e1", borderRadius: 6,
                        background: "#fff", cursor: "pointer", width: 64, height: 64, overflow: "hidden" }}>
                      <img src={p.url} alt={p.name} style={{ width: "100%", height: "100%", objectFit: "contain" }} />
                    </button>
                  ))}
                </div>
              )}
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {guide && scene.ref_source !== "guide" && (
                  <button type="button" style={btn()} onClick={() => onPreview(guide, `Scene ${sid} 원본 대표 장면 (참고용)`, "")}>
                    🎞️ 원본 대표 장면 보기
                  </button>
                )}
              </div>
              <label style={{ fontSize: "0.8rem", fontWeight: 700, color: "#334155", display: "flex", flexDirection: "column", gap: 3 }}>
                🏠 배경 설명
                <input value={bg} onChange={(e) => setBg(e.target.value)} placeholder="예) 원룸 책상, 오후 햇빛" disabled={disabled}
                  onBlur={() => { if (bg !== (scene.background ?? "")) void run("bg", () => setShopSceneFields(projectId, sid, { background: bg })); }}
                  style={{ padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.85rem" }} />
              </label>
            </div>
          </div>

          {/* 📼 원본 컷을 그대로 씬 영상으로 (글자 가리기·지우기) */}
          {SHOW_IMAGE_CUT_TOOLS && <GuideVideoBlock projectId={projectId} scene={scene} disabled={disabled} onUpdated={onUpdated} />}
          <GuideCutBlock projectId={projectId} scene={scene} disabled={disabled} onUpdated={onUpdated} />

          {/* ✂️ 원본 컷 1초 샘플 + 원본 프레임 편집 → 시작 이미지 */}
          {SHOW_IMAGE_CUT_TOOLS && (scene.guide_frame_url || scene.guide_clip_url) && (
            <FrameEditBlock projectId={projectId} scene={scene} disabled={disabled} onUpdated={onUpdated} onPreview={onPreview}
              onClip={(t) => setClipPop(t)} />
          )}

          {clipPop !== null && clip && (
            <ClipModal src={clip} start={clipPop} title={`Scene ${sid} 원본 컷`} onClose={() => setClipPop(null)}
              shots={scene.shots ?? []} composition={!(scene.shots ?? []).length && scene.ref_source === "guide_sel"}
              onCapture={disabled ? undefined : async (mode, t, k) => { onUpdated(await shotApi.capture(projectId, sid, t, mode, k)); }}
              onDelete={disabled ? undefined : async (frame) => { onUpdated(await shotApi.toggle(projectId, sid, frame)); }} />
          )}

          {/* 원본 컷 참고 */}
          {g && (
            <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 8, padding: "8px 10px", fontSize: "0.8rem", color: "#334155", lineHeight: 1.6 }}>
              <FoldHead open={refOpen} onToggle={toggleRef} color="#334155">
                <strong>📋 원본 컷 참고{typeof g.t0 === "number" && typeof g.t1 === "number" ? ` (${g.t0.toFixed(1)}~${g.t1.toFixed(1)}초)` : ""}</strong>
              </FoldHead>
              {refOpen && (<>
              {g.screen && <div>화면: {g.screen}</div>}
              {(g.camera || g.action) && <div>카메라·동작: {[g.camera, g.action].filter(Boolean).join(" · ")}</div>}
              <div>말: {g.speech || "없음"}</div>
              {g.speech_original && (
                <div style={{ paddingLeft: 10, borderLeft: "3px solid #cbd5e1", margin: "2px 0" }}>
                  <div style={{ color: "#64748b" }}>원문: {g.speech_original}</div>
                  {g.speech_ko && g.speech_ko !== g.speech_original && <div>🇰🇷 번역: <strong>{g.speech_ko}</strong></div>}
                </div>
              )}
              <div>화면 자막: {g.onscreen || "없음"}{g.position ? ` (${g.position})` : ""}
                {g.ours ? <> → 우리 강조 문구: <strong style={{ color: "#c2410c" }}>{g.ours}</strong></> : null}
              </div>
              {g.onscreen_original && (
                <div style={{ paddingLeft: 10, borderLeft: "3px solid #fdba74", margin: "2px 0" }}>
                  <div style={{ color: "#64748b" }}>원문: {g.onscreen_original}</div>
                  {g.onscreen_ko && g.onscreen_ko !== g.onscreen_original && <div>🇰🇷 번역: <strong>{g.onscreen_ko}</strong></div>}
                </div>
              )}
              <div style={{ fontSize: "0.72rem", color: "#94a3b8" }}>원문·번역은 참고용이에요 — 나레이션·자막은 우리 문장으로 새로 써요.</div>
              </>)}
            </div>
          )}

          {/* 만들기 / 건너뛰기 */}
          <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
            <button type="button" style={btn(!skip ? "primary" : "plain")} disabled={disabled || busy !== null}
              onClick={() => { if (skip) void run("skip", () => setShopSceneFields(projectId, sid, { skip: false })); }}>🟢 이 씬 만들기</button>
            <button type="button" style={btn(skip ? "danger" : "plain")} disabled={disabled || busy !== null}
              onClick={() => { if (!skip) void run("skip", () => setShopSceneFields(projectId, sid, { skip: true })); }}>⏭️ 건너뛰기</button>
            {skip && (
              <button type="button" style={btn("danger")} disabled={disabled || busy !== null}
                onClick={() => void run("del", () => deleteScene(projectId, sid))}>🗑️ 최종에서도 빼기 (씬 삭제)</button>
            )}
            <span style={{ fontSize: "0.74rem", color: "#64748b" }}>
              {skip ? "일괄 생성에서 빠져요. 최종 영상에서도 빼려면 씬 삭제." : "건너뛰면 일괄 생성에서 빠져요 (크레딧 절약)."}
            </span>
          </div>
          {error && <div style={{ color: "#b91c1c", fontSize: "0.8rem" }}>⚠️ {error}</div>}
        </div>
      )}
    </div>
  );
}

/** ▶ 원본 컷 영상 팝업 (크게 · 소리 · start 초부터) */
type CaptureMode = "add" | "start" | "end" | "end_clear";
const FRAME = 1 / 24;

function ClipModal({ src, start, title, onClose, shots = [], composition = false, onCapture, onDelete }: {
  src: string; start: number; title: string; onClose: () => void;
  /** 📸 캡쳐: 지금 샷들 + 멈춘 순간을 샷 시작·끝으로 */
  shots?: readonly SceneShot[]; composition?: boolean;
  onCapture?: (mode: CaptureMode, t: number, k?: number) => Promise<void>;
  onDelete?: (frame: string) => Promise<void>;
}) {
  const ref = useRef<HTMLVideoElement | null>(null);
  const [now, setNow] = useState(start);
  const [dur, setDur] = useState(0);
  // 서버가 영상 '구간 요청'을 지원하지 않아 진행 바를 옮겨도 화면이 안 바뀜 → 통째로 받아 브라우저 안에서 재생 (컷 조각은 몇 초라 작음)
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    let made: string | null = null;
    fetch(src, { cache: "no-store" }).then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
      .then((b) => { if (alive) { made = URL.createObjectURL(b); setBlobUrl(made); } })
      .catch(() => { /* 실패하면 원래 주소로 재생 */ });
    return () => { alive = false; if (made) URL.revokeObjectURL(made); };
  }, [src]);
  const seek = (t: number) => {
    const v = ref.current;
    if (!v) return;
    v.pause();
    v.currentTime = Math.min(Math.max(0, t), Math.max(0, (v.duration || dur || 0) - 0.04));
    setNow(v.currentTime);
  };
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const step = (d: number) => seek((ref.current?.currentTime ?? now) + d);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (onCapture && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        e.preventDefault();
        step((e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 0.1 : FRAME));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, onCapture]);
  async function cap(mode: CaptureMode, k: number | undefined, label: string) {
    if (!onCapture) return;
    const t = Math.round((ref.current?.currentTime ?? now) * 100) / 100;
    ref.current?.pause();
    setBusy(`${mode}${k ?? ""}`);
    setMsg(null);
    try {
      await onCapture(mode, t, k);
      setMsg({ ok: true, text: mode === "end_clear" ? label : `${t.toFixed(2)}초 → ${label}` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "실패했어요" });
    } finally {
      setBusy(null);
    }
  }
  const multi = shots.length > 1;
  const cb = (on = false): CSSProperties => ({
    padding: "5px 9px", borderRadius: 7, fontSize: 12, fontWeight: 800, cursor: "pointer", border: on ? "none" : "1px solid #cbd5e1",
    background: on ? "#7c3aed" : "#fff", color: on ? "#fff" : "#0f172a", whiteSpace: "nowrap",
  });
  if (onCapture) {
    return (
      <div role="dialog" aria-label={title} onClick={onClose}
        style={{ position: "fixed", inset: 0, zIndex: 1000, background: "rgba(15,23,42,.85)", display: "flex", alignItems: "center", justifyContent: "center", padding: 12, overflow: "auto" }}>
        <div onClick={(e) => e.stopPropagation()} style={{ display: "flex", gap: 12, alignItems: "flex-start", flexWrap: "wrap", justifyContent: "center", maxWidth: "100%" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "stretch" }}>
            {blobUrl ? (
              <video key={blobUrl} ref={ref} src={blobUrl} controls autoPlay playsInline
                onLoadedMetadata={() => { if (ref.current) { setDur(ref.current.duration || 0); if (start > 0) ref.current.currentTime = start; } }}
                onTimeUpdate={() => ref.current && setNow(ref.current.currentTime)} onSeeked={() => ref.current && setNow(ref.current.currentTime)}
                style={{ height: "min(72vh, 680px)", maxWidth: "92vw", aspectRatio: "9/16", background: "#000", borderRadius: 10 }} />
            ) : (
              <div style={{ height: "min(72vh, 680px)", aspectRatio: "9/16", maxWidth: "92vw", background: "#000", borderRadius: 10, color: "#cbd5e1",
                display: "flex", alignItems: "center", justifyContent: "center", fontSize: 13 }}>영상 불러오는 중…</div>
            )}
            {/* 🎚️ 장면 찾기 바 — 끌면 화면이 바로 그 장면으로 */}
            <div style={{ background: "#fff", borderRadius: 8, padding: "6px 10px", display: "flex", alignItems: "center", gap: 8 }}>
              <button type="button" onClick={() => { const v = ref.current; if (v) { if (v.paused) void v.play(); else v.pause(); } }}
                style={{ border: "none", background: "#ede9fe", borderRadius: 6, padding: "3px 8px", cursor: "pointer", fontWeight: 900 }}>⏯</button>
              <input type="range" min={0} max={Math.max(0.01, dur)} step={0.01} value={Math.min(now, dur || now)} aria-label="장면 위치"
                onChange={(e) => seek(Number(e.target.value))} style={{ flex: 1, accentColor: "#7c3aed", cursor: "pointer" }} />
              <span style={{ fontSize: 12, fontWeight: 800, fontVariantNumeric: "tabular-nums", color: "#5b21b6", minWidth: 78, textAlign: "right" }}>
                {now.toFixed(2)} / {dur.toFixed(2)}초</span>
            </div>
          </div>
          <div style={{ width: 300, maxWidth: "92vw", background: "#fff", borderRadius: 10, padding: 12, display: "flex", flexDirection: "column", gap: 8, fontSize: 12.5 }}>
            <strong style={{ fontSize: 14 }}>{title} · 📸 장면 찍기</strong>
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <span style={{ fontSize: 22, fontWeight: 900, fontVariantNumeric: "tabular-nums", color: "#5b21b6" }}>{now.toFixed(2)}초</span>
              <span style={{ fontSize: 11, color: "#64748b" }}>원하는 순간에 멈추고 미세 조정</span>
            </div>
            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
              <button type="button" style={cb()} onClick={() => step(-0.1)}>−0.1초</button>
              <button type="button" style={cb()} onClick={() => step(-FRAME)}>◀ 1프레임</button>
              <button type="button" style={cb()} onClick={() => step(FRAME)}>1프레임 ▶</button>
              <button type="button" style={cb()} onClick={() => step(0.1)}>+0.1초</button>
            </div>
            <span style={{ fontSize: 11, color: "#64748b" }}>키보드 ← → 1프레임 · Shift+← → 0.1초 · Esc 닫기</span>

            <div style={{ borderTop: "1px dashed #ddd6fe", paddingTop: 8, display: "flex", flexDirection: "column", gap: 6 }}>
              <button type="button" style={cb(true)} disabled={busy !== null} onClick={() => void cap("add", undefined, multi ? `샷 ${shots.length + 1}개로` : composition ? "샷 2개로 나눔" : "구도 참고 장면")}>
                {busy === "add" ? "⏳" : multi ? "📸 이 순간에서 새 샷 시작" : composition ? "📸 이 순간에서 샷 나누기 (샷 2개로)" : "📸 이 장면을 고르기 (구도 참고)"}
              </button>
              {multi && shots.map((sh, i) => {
                const nx = shots[i + 1];
                const end = sh.end_t ?? sh.t1;
                return (
                  <div key={sh.k} style={{ border: "1px solid #ede9fe", borderRadius: 8, padding: "5px 7px", background: now >= sh.t0 && now <= end ? "#f5f3ff" : "#fff" }}>
                    <div style={{ fontWeight: 800, fontSize: 12 }}>샷 {sh.k} <span style={{ fontWeight: 500, color: "#64748b" }}>
                      {sh.t0.toFixed(2)} ~ {end.toFixed(2)}초{sh.end_t != null ? " (📸 끝 따로)" : nx ? ` (= 샷 ${nx.k} 시작)` : ""}</span></div>
                    <div style={{ display: "flex", gap: 4, marginTop: 4, flexWrap: "wrap" }}>
                      <button type="button" style={cb()} disabled={busy !== null} onClick={() => void cap("start", sh.k, `샷 ${sh.k} 시작`)}>
                        {busy === `start${sh.k}` ? "⏳" : "📸 시작으로"}</button>
                      <button type="button" style={cb()} disabled={busy !== null} onClick={() => void cap("end", sh.k, `샷 ${sh.k} 끝`)}>
                        {busy === `end${sh.k}` ? "⏳" : "📸 끝으로"}</button>
                      <button type="button" style={{ ...cb(), color: "#475569" }} onClick={() => { if (ref.current) { ref.current.pause(); ref.current.currentTime = sh.t0; setNow(sh.t0); } }}>↦ 시작</button>
                      <button type="button" style={{ ...cb(), color: "#475569" }} onClick={() => { if (ref.current) { const t = Math.max(sh.t0, end - 0.04); ref.current.pause(); ref.current.currentTime = t; setNow(t); } }}>↦ 끝</button>
                      {sh.end_t != null && (
                        <button type="button" style={{ ...cb(), color: "#b91c1c" }} disabled={busy !== null} onClick={() => void cap("end_clear", sh.k, `샷 ${sh.k} 끝 지정 해제 (다음 샷 시작으로 이어짐)`)}>✕ 끝 해제</button>
                      )}
                      {onDelete && sh.frame && (
                        <button type="button" style={{ ...cb(), color: "#b91c1c", borderColor: "#fecaca" }} disabled={busy !== null}
                          onClick={() => {
                            if ((sh.edit_url || sh.start_url || sh.video_url) && !window.confirm(`샷 ${sh.k}을 삭제할까요? 이 샷의 편집 이미지·클립도 지워져요.`)) return;
                            setBusy(`del${sh.k}`); setMsg(null);
                            onDelete(sh.frame as string).then(() => setMsg({ ok: true, text: `샷 ${sh.k} 삭제` }))
                              .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : "실패했어요" })).finally(() => setBusy(null));
                          }}>{busy === `del${sh.k}` ? "⏳" : "🗑 샷 삭제"}</button>
                      )}
                    </div>
                  </div>
                );
              })}
              <span style={{ fontSize: 11, color: "#64748b", lineHeight: 1.5 }}>
                시작을 옮기면 그 샷의 편집·클립은 새로 만들어야 해요. 끝을 따로 찍으면 그 장면을 샷 카드에서 ✂️ 끝 장면 만들기로 편집해 Kling 끝 프레임으로 써요 (이미지 1장 약 2크레딧).
                끝을 다음 샷 시작과 같은 순간으로 찍으면 다음 샷 시작 이미지로 자연스럽게 이어져요.
              </span>
              {msg && <span style={{ fontSize: 12, color: msg.ok ? "#047857" : "#b91c1c", fontWeight: 700 }}>{msg.ok ? "✅ " : "⚠️ "}{msg.text}</span>}
            </div>
            <button type="button" onClick={onClose} style={{ ...cb(), alignSelf: "flex-end" }}>닫기 (Esc)</button>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div role="dialog" aria-label={title} onClick={onClose}
      style={{ position: "fixed", inset: 0, zIndex: 1000, background: "rgba(15,23,42,.8)", display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div onClick={(e) => e.stopPropagation()} style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "center", maxHeight: "100%" }}>
        <div style={{ color: "#fff", fontWeight: 800, fontSize: 14 }}>{title}{start > 0 ? ` · ${start.toFixed(1)}초부터` : ""}</div>
        <video ref={ref} src={src} controls autoPlay playsInline
          onLoadedMetadata={() => { if (ref.current && start > 0) ref.current.currentTime = start; }}
          style={{ maxHeight: "80vh", maxWidth: "92vw", aspectRatio: "9/16", background: "#000", borderRadius: 10 }} />
        <button type="button" onClick={onClose}
          style={{ padding: "6px 16px", borderRadius: 8, border: "none", background: "#fff", fontWeight: 800, cursor: "pointer" }}>닫기 (Esc)</button>
      </div>
    </div>
  );
}

const thumb: CSSProperties = { width: 58, aspectRatio: "9/16", objectFit: "cover", borderRadius: 6, display: "block" };
const sbtn = (kind: "plain" | "primary" | "go" = "plain"): CSSProperties => ({
  padding: "5px 10px", borderRadius: 7, fontSize: "0.76rem", fontWeight: 800, cursor: "pointer",
  border: kind === "plain" ? "1px solid #cbd5e1" : "none",
  background: kind === "primary" ? "#0f766e" : kind === "go" ? "#7c3aed" : "#fff",
  color: kind === "plain" ? "#0f172a" : "#fff",
});

/**
 * 🎞️ 원본 컷 1초 샘플 → 누르면 샷 (0초 → 샷 1, 1초 → 샷 2 … 시간 순, 다시 누르면 빠짐)
 *  1장만 고르면 샷 없이 '구도 참고'만 (통짜 씬 — 오른쪽 ✂️ 원본 프레임 편집 → 시작 이미지)
 *  2장 이상이면 샷 카드: ① 이미지 [원본 → 편집] ✂️ 글씨 지우고 배경만 → ▶ 시작 이미지로
 *                        ② 영상 원본 구간 · 🪄 원본 동작 · 지시문 · 🎬 클립 · 확인 · 다시
 *  샷 클립이 다 생기면 🔗 샷 합치기 → 씬 영상 자리로 → 씬 카드 [합치기](음성+영상+자막)
 */
type Sample = { name: string; t: number; url: string; custom?: boolean };

/** ■ 끝 장면 찍기: 바를 끌면 원본 컷 그 순간이 바로 보이고 → 📸 이 장면을 끝으로 */
function EndScrubber({ clip, from, to, value, disabled, busy, onPick }: {
  clip: string; from: number; to: number | null; value: number | null; disabled?: boolean; busy?: boolean; onPick: (t: number) => void;
}) {
  const ref = useRef<HTMLVideoElement | null>(null);
  const [dur, setDur] = useState(0);
  const max = Math.max(from, (to ?? dur) - 0.04);
  const [t, setT] = useState(value ?? Math.min(from + 0.5, max));
  useEffect(() => { if (value != null) setT(value); }, [value]);
  useEffect(() => { const v = ref.current; if (v && v.readyState >= 1) v.currentTime = t; }, [t]);
  const ready = dur > 0 && max > from;
  return (
    <div style={{ display: "flex", gap: 6, alignItems: "center", background: "#fff", border: "1px solid #ede9fe", borderRadius: 7, padding: 4 }}>
      <video ref={ref} src={clip} muted playsInline preload="auto"
        onLoadedMetadata={() => { const v = ref.current; if (v) { setDur(v.duration || 0); v.currentTime = t; } }}
        style={{ width: 54, aspectRatio: "9/16", objectFit: "cover", borderRadius: 5, background: "#000", flexShrink: 0 }} />
      <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 3 }}>
        <input type="range" min={from} max={ready ? max : from + 1} step={0.01} value={Math.min(Math.max(t, from), ready ? max : from + 1)} disabled={!ready || disabled}
          aria-label="끝 장면 위치" onChange={(e) => setT(Number(e.target.value))} style={{ width: "100%", accentColor: "#7c3aed" }} />
        <div style={{ display: "flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
          <span style={{ fontSize: "0.72rem", fontWeight: 900, color: "#5b21b6", fontVariantNumeric: "tabular-nums" }}>{t.toFixed(2)}초</span>
          <button type="button" style={{ ...sbtn(), padding: "2px 5px", fontSize: "0.66rem" }} disabled={!ready} onClick={() => setT((x) => Math.max(from, x - 1 / 24))}>◀</button>
          <button type="button" style={{ ...sbtn(), padding: "2px 5px", fontSize: "0.66rem" }} disabled={!ready} onClick={() => setT((x) => Math.min(max, x + 1 / 24))}>▶</button>
          <button type="button" style={{ ...sbtn("primary"), padding: "3px 8px", fontSize: "0.7rem" }} disabled={!ready || disabled || (value != null && Math.abs(value - t) < 0.01)}
            onClick={() => onPick(Math.round(t * 100) / 100)}>{busy ? "⏳" : "📸 이 장면을 끝으로"}</button>
        </div>
      </div>
    </div>
  );
}

/** 🎞 동작 줄: 샷 시작~끝 사이를 고르게 캡쳐해 움직임을 한눈에 (고르는 칸 아님) */
function MotionStrip({ projectId, sid, k, keyStr, onPreview }: {
  projectId: string; sid: number; k: number; keyStr: string; onPreview: (url: string, title: string, desc: string) => void;
}) {
  const [items, setItems] = useState<{ t: number; url: string }[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    setItems(null);
    setErr(null);
    shotApi.motionFrames(projectId, sid, k).then((r) => { if (alive) setItems(r.items); })
      .catch((e) => { if (alive) { setItems([]); setErr(e instanceof Error ? e.message : "실패"); } });
    return () => { alive = false; };
  }, [projectId, sid, k, keyStr]);
  const stamp = encodeURIComponent(keyStr);
  return (
    <div style={{ border: "1px solid #ede9fe", borderRadius: 7, padding: 5, background: "#fcfbff", display: "flex", flexDirection: "column", gap: 3 }}>
      <div style={{ fontSize: "0.72rem", fontWeight: 800, color: "#334155" }}>🎞 동작 <span style={{ fontWeight: 500, color: "#64748b" }}>· 시작 → 끝 사이 (움직임 참고)</span></div>
      {items === null ? <span style={{ fontSize: "0.68rem", color: "#94a3b8" }}>캡쳐 중…</span>
        : items.length === 0 ? <span style={{ fontSize: "0.68rem", color: err ? "#b91c1c" : "#94a3b8" }}>{err ? `⚠️ ${err}` : "원본 컷이 없어요"}</span> : (
          <div style={{ display: "flex", gap: 2, alignItems: "center" }}>
            {items.map((x, i) => (
              <span key={x.url} style={{ display: "contents" }}>
                {i > 0 && <span style={{ color: "#c4b5fd", fontSize: 9 }}>›</span>}
                <button type="button" onClick={() => onPreview(`${x.url}?k=${stamp}`, `샷 ${k} 동작 ${x.t}초`, "")}
                  style={{ padding: 0, border: "none", background: "none", cursor: "zoom-in", flex: "1 1 0", minWidth: 0 }}>
                  <img src={`${x.url}?k=${stamp}`} alt={`${x.t}초`} style={{ width: "100%", aspectRatio: "9/16", objectFit: "cover", borderRadius: 4, display: "block" }} />
                  <div style={{ fontSize: 8.5, color: "#64748b", textAlign: "center" }}>{x.t}</div>
                </button>
              </span>
            ))}
          </div>
        )}
    </div>
  );
}
type DropTarget = { kind: "start" | "end" | "new"; k?: number };
const DND_TYPE = "application/x-sa-sample";
/** 끌어다 놓기 상황: 끌고 있는지 · 눌러서 고른(누르기→칸 누르기) 장면 · 놓으면 할 일 */
interface Dnd { dragging: boolean; armed: Sample | null; drop: (target: DropTarget, smp: Sample) => void; busy: boolean }

/** 🎯 사진을 끌어다 놓는 칸 (또는 사진을 누른 뒤 이 칸을 누름) */
function DropZone({ dnd, target, children, style, label }: { dnd: Dnd; target: DropTarget; children?: ReactNode; style?: CSSProperties; label?: string }) {
  const [over, setOver] = useState(false);
  const live = (dnd.dragging || dnd.armed !== null) && !dnd.busy;
  return (
    <div
      onDragOver={(e) => { if (e.dataTransfer.types.includes(DND_TYPE)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; if (!over) setOver(true); } }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        try { dnd.drop(target, JSON.parse(e.dataTransfer.getData(DND_TYPE)) as Sample); } catch { /* 다른 데서 끌어온 것 */ }
      }}
      onClickCapture={(e) => { if (dnd.armed && !dnd.busy) { e.preventDefault(); e.stopPropagation(); dnd.drop(target, dnd.armed); } }}
      style={{
        position: "relative", borderRadius: 8, transition: "background .12s",
        outline: live ? `2px dashed ${over ? "#f59e0b" : "#a78bfa"}` : "none", outlineOffset: 2,
        background: over ? "#fef3c7" : live ? "#f5f3ff" : undefined, cursor: dnd.armed ? "copy" : undefined, ...style,
      }}>
      {children}
      {live && label && (
        <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "flex-end", justifyContent: "center", pointerEvents: "none", paddingBottom: 4 }}>
          <span style={{ background: over ? "#f59e0b" : "#7c3aed", color: "#fff", fontSize: 10.5, fontWeight: 800, borderRadius: 999, padding: "2px 8px", boxShadow: "0 1px 3px rgba(0,0,0,.2)" }}>{label}</span>
        </div>
      )}
    </div>
  );
}

export function FrameEditBlock({ projectId, scene, disabled, onUpdated, onPreview, onClip }: {
  projectId: string;
  scene: VideoSceneItem;
  disabled?: boolean;
  onUpdated: (next: ProductionState) => void;
  onPreview: (url: string, title: string, desc: string) => void;
  onClip: (start: number) => void;
}) {
  const sid = scene.scene_id;
  const [samples, setSamples] = useState<Sample[] | null>(null);
  const [dragging, setDragging] = useState(false);
  const [armed, setArmed] = useState<Sample | null>(null);
  const [hover, setHover] = useState<{ url: string; x: number; y: number; t: number } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [sampleRev, setSampleRev] = useState(0);  // 🗑 지운 뒤 다시 받기
  const [inst, setInst] = useState(scene.frame_edit?.instruction || scene.frame_edit_default || "");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stamp, setStamp] = useState(() => Date.now());
  const [motionKo, setMotionKo] = useState(scene.motion_ko ?? "");
  const [shotsOpen, setShotsOpen] = useState(() => (scene.shots ?? []).length > 1);  // 샷이 있을 때만 처음부터 펼침
  const [editOpen, toggleEdit] = useFold("frameEdit");
  useEffect(() => { setMotionKo(scene.motion_ko ?? ""); }, [scene.motion_ko]);
  useEffect(() => {
    if (!scene.guide_clip_url) { setSamples([]); return; }
    let alive = true;
    listGuideSamples(projectId, sid).then((r) => { if (alive) setSamples(r.items); }).catch(() => { if (alive) setSamples([]); });
    return () => { alive = false; };
  }, [projectId, sid, scene.guide_clip_url, JSON.stringify((scene.shots ?? []).map((x) => x.frame)), scene.guide_sel, sampleRev]);  // 📸 캡쳐하면 다시 받음
  const lastDefault = useRef(scene.frame_edit_default || "");
  useEffect(() => {
    const d = scene.frame_edit_default || "";
    if (d && d !== lastDefault.current) {
      setInst((cur) => (cur === lastDefault.current || !cur ? d : cur));
      lastDefault.current = d;
    }
  }, [scene.frame_edit_default]);

  async function go(key: string, fn: () => Promise<ProductionState>): Promise<boolean> {
    setBusy(key);
    setErr(null);
    try { onUpdated(await fn()); setStamp(Date.now()); return true; } catch (e) { setErr(e instanceof Error ? e.message : "실패했어요"); return false; } finally { setBusy(null); }
  }
  const shots = scene.shots ?? [];
  const multi = shots.length > 1;
  const selected = multi ? shots.map((x) => x.frame) : scene.guide_sel && scene.ref_source === "guide_sel" ? [scene.guide_sel] : [];
  function drop(target: DropTarget, smp: Sample) {
    setArmed(null);
    setDragging(false);
    setNote(null);
    const k = target.k ?? 0;
    const sh = shots[k - 1];
    const next = shots[k];
    if (target.kind === "end" && sh) {
      if (smp.t < sh.t0 + 0.099) { setErr(`끝은 샷 ${k} 시작(${sh.t0.toFixed(2)}초)보다 0.1초 이상 뒤 장면이어야 해요`); return; }
      if (next && smp.t > next.t0 + 0.01) { setErr(`끝이 샷 ${next.k} 시작(${next.t0.toFixed(2)}초)보다 뒤예요 — 샷 ${next.k} 시작을 먼저 뒤로 옮겨 주세요`); return; }
      void go("drop", () => shotApi.capture(projectId, sid, smp.t, "end", k)).then((ok) => {
        if (ok) setNote(next && Math.abs(smp.t - next.t0) <= 0.01 ? `샷 ${k} 끝 = 샷 ${next.k} 시작 → 🔗 이어짐` : `샷 ${k} 끝 = ${smp.t}초 (✂️ 컷)`);
      });
      return;
    }
    if (target.kind === "start" && sh) {
      if (Math.abs(sh.t0 - smp.t) < 0.01) return;
      if ((sh.edit_url || sh.start_url || sh.video_url) && !window.confirm(`샷 ${k} 시작을 ${smp.t}초 장면으로 바꿀까요? 이 샷의 편집 이미지·클립은 다시 만들어야 해요.`)) return;
      const prev = shots[k - 2];
      const reordered = (prev && smp.t < prev.t0) || (next && smp.t > next.t0);
      void go("drop", () => shotApi.capture(projectId, sid, smp.t, "start", k)).then((ok) => {
        if (ok) setNote(reordered ? "샷 순서가 바뀌었어요 — 샷은 원본 시간 순으로 정렬돼요" : `샷 ${k} 시작 = ${smp.t}초`);
      });
      return;
    }
    if (shots.some((x) => Math.abs(x.t0 - smp.t) < 0.01)) { setErr("이미 다른 샷의 시작이에요"); return; }
    if (shots.length >= 6) { setErr("샷은 씬 하나에 6개까지예요"); return; }
    const was = selected.length;
    void go("drop", () => shotApi.capture(projectId, sid, smp.t, "add")).then((ok) => {
      if (ok) setNote(multi ? `새 샷 = ${smp.t}초부터` : was ? "샷 2개로 나눴어요" : `${smp.t}초 = 구도 참고 (한 장 더 놓으면 샷으로 나뉘어요)`);
    });
  }
  const dnd: Dnd = { dragging, armed, drop, busy: busy !== null };
  const src = (scene.guide_sel_url || scene.guide_frame_url || "") && `${scene.guide_sel_url || scene.guide_frame_url}?t=${stamp}`;
  const result = scene.frame_edit_url ? `${scene.frame_edit_url}?t=${stamp}` : "";

  return (
    <div style={{ border: "1.5px solid #ddd6fe", background: "#faf5ff", borderRadius: 10, padding: "8px 10px", display: "flex", gap: 12, flexWrap: "wrap" }}>
      {/* 1초 샘플 = 샷 고르기 (필요할 때만 펼침) */}
      <div style={{ flex: shotsOpen ? "1 1 260px" : "1 1 100%", minWidth: 0, display: "flex", flexDirection: "column", gap: 6 }}>
        <button type="button" onClick={() => setShotsOpen(!shotsOpen)} aria-expanded={shotsOpen}
          style={{ display: "flex", alignItems: "center", gap: 6, background: "none", border: "none", padding: 0, cursor: "pointer", textAlign: "left" }}>
          <strong style={{ fontSize: "0.82rem", color: "#5b21b6" }}>🎞️ 원본 컷 1초 샘플 · 샷 나누기</strong>
          <span style={{ fontSize: "0.72rem", color: "#64748b" }}>{multi ? `샷 ${shots.length}개` : "상품·동작이 여러 개인 컷만"}</span>
          <span style={{ marginLeft: "auto", fontSize: "0.75rem", color: "#6d28d9", fontWeight: 800 }}>{shotsOpen ? "▲ 접기" : "▼ 펼치기"}</span>
        </button>
        {shotsOpen && (<>
        {samples === null ? <span style={{ fontSize: "0.75rem", color: "#64748b" }}>사진 뽑는 중…</span>
          : samples.length === 0 ? <span style={{ fontSize: "0.75rem", color: "#64748b" }}>원본 컷 영상이 없어요 (② 분석 다시 → ⑥ 씬 대본 → 씬 일괄 적용하면 생겨요)</span> : (
            <div style={{ display: "flex", gap: 6, overflowX: "auto", paddingBottom: 4 }}>
              {samples.map((smp) => {
                const idx = selected.indexOf(smp.name);
                const on = idx >= 0;
                const endOf = multi ? shots.findIndex((x) => x.end_t != null && Math.abs(x.end_t - smp.t) < 0.02) : -1;
                return (
                  <div key={smp.name} style={{ position: "relative", flexShrink: 0 }}>
                  <div role="button" tabIndex={0} aria-disabled={disabled || busy !== null} title={`${smp.t}초 — 샷 카드의 시작·끝 칸으로 끌어다 놓으세요 (또는 누른 뒤 칸을 누르기)`}
                    draggable={!disabled && busy === null}
                    onDragStart={(e) => {
                      e.dataTransfer.setData(DND_TYPE, JSON.stringify(smp));
                      e.dataTransfer.effectAllowed = "copy";
                      window.setTimeout(() => { setDragging(true); setHover(null); }, 0);  // 끌기 시작 순간에 화면을 바꾸면 Chrome 이 끌기를 취소함
                    }}
                    onDragEnd={() => setDragging(false)}
                    onClick={() => { if (!disabled && busy === null) setArmed((a) => (a?.name === smp.name ? null : smp)); }}
                    onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && !disabled) { e.preventDefault(); setArmed((a) => (a?.name === smp.name ? null : smp)); } }}
                    onMouseEnter={(e) => { const r = (e.currentTarget as HTMLElement).getBoundingClientRect(); setHover({ url: `${smp.url}?t=${stamp}`, x: r.left + r.width / 2, y: r.bottom + 6, t: smp.t }); }}
                    onMouseLeave={() => setHover(null)}
                    style={{ padding: 2, borderRadius: 8, cursor: disabled ? "default" : "grab", userSelect: "none", flexShrink: 0, background: armed?.name === smp.name ? "#fef3c7" : on ? "#ede9fe" : "#fff",
                      border: armed?.name === smp.name ? "2.5px solid #f59e0b" : on ? "2.5px solid #7c3aed" : endOf >= 0 ? "2px dashed #a78bfa" : "1px solid #cbd5e1", position: "relative" }}>
                    <img src={`${smp.url}?t=${stamp}`} alt={`${smp.t}초`} style={thumb} draggable={false} />
                    <div style={{ fontSize: 10, color: on ? "#6d28d9" : "#475569", fontWeight: on ? 800 : 500 }}>
                      {on ? (multi ? `샷 ${idx + 1} 시작` : "구도 참고") : endOf >= 0 ? `샷 ${endOf + 1} 끝` : `${smp.custom ? "📸 " : ""}${smp.t}초`}
                    </div>
                  </div>
                  <button type="button" aria-label={`${smp.t}초 장면 삭제`} title={on ? `삭제 (${multi ? `샷 ${idx + 1}에서도` : "구도 참고에서도"} 빠져요)` : "이 장면 삭제"}
                    disabled={disabled || busy !== null}
                    onClick={() => {
                      const shot = multi && on ? shots[idx] : null;
                      if (shot && (shot.edit_url || shot.start_url || shot.video_url) && !window.confirm(`샷 ${idx + 1} 장면이에요. 삭제하면 이 샷의 편집 이미지·클립도 지워져요. 삭제할까요?`)) return;
                      void go(`ds${smp.name}`, () => deleteGuideSample(projectId, sid, smp.name)).then(() => setSampleRev((r) => r + 1));
                    }}
                    style={{ position: "absolute", top: 4, right: 4, width: 18, height: 18, borderRadius: 999, border: "1px solid #fecaca", background: "#fff",
                      color: "#b91c1c", fontSize: 10, fontWeight: 900, lineHeight: "15px", padding: 0, cursor: "pointer", boxShadow: "0 1px 2px rgba(0,0,0,.15)" }}>
                    {busy === `ds${smp.name}` ? "…" : "✕"}
                  </button>
                  </div>
                );
              })}
            </div>
          )}
        <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          {scene.guide_clip_url && (
            <button type="button" style={sbtn("go")} disabled={disabled} onClick={() => onClip(0)}>📸 원본에서 정확한 순간 찍기</button>
          )}
          {scene.guide_clip_url && [0.5, 0.25].map((st) => (
            <button key={st} type="button" style={sbtn()} disabled={disabled || busy !== null}
              onClick={() => void (async () => {
                setBusy(`dense${st}`); setErr(null);
                try { setSamples((await densifyGuideSamples(projectId, sid, st)).items); } catch (e) { setErr(e instanceof Error ? e.message : "실패했어요"); } finally { setBusy(null); }
              })()}>
              {busy === `dense${st}` ? "⏳ 캡쳐 중…" : `🔍 ${st}초 간격으로 더 뽑기`}
            </button>
          ))}
          {multi && shots.length < 6 && (
            <DropZone dnd={dnd} target={{ kind: "new" }} style={{ border: "1.5px dashed #c4b5fd", background: "#fff", padding: "4px 10px", minWidth: 110 }}>
              <span style={{ fontSize: "0.74rem", color: "#6d28d9", fontWeight: 800 }}>＋ 새 샷 (여기 놓기)</span>
            </DropZone>
          )}
          {armed && (
            <span style={{ fontSize: "0.72rem", color: "#b45309", fontWeight: 800 }}>
              👆 {armed.t}초 장면 고름 — 놓을 칸을 누르세요 <button type="button" style={{ ...sbtn(), padding: "1px 6px" }} onClick={() => setArmed(null)}>취소</button>
            </span>
          )}
        </div>
        <span style={{ fontSize: "0.72rem", color: "#64748b" }}>
          사진을 아래 샷 카드의 <strong>▶ 시작</strong> · <strong>■ 끝</strong> 칸이나 <strong>＋ 새 샷</strong> 칸으로 <strong>끌어다 놓으세요</strong> (사진을 누른 뒤 칸을 눌러도 돼요).
          첫 장은 <strong>구도 참고</strong>, 두 장째부터 시간 순으로 샷 1·2·3…이 되고 씬 개수는 그대로예요.
        </span>
        {!multi && (
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            {selected.length > 0 && scene.guide_sel_url && (
              <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                <img src={`${scene.guide_sel_url}?t=${stamp}`} alt="구도 참고" style={{ ...thumb, width: 44, border: "2px solid #7c3aed" }} />
                <span style={{ fontSize: "0.7rem", color: "#5b21b6", fontWeight: 800 }}>구도 참고</span>
                <button type="button" style={{ ...sbtn(), padding: "1px 6px", color: "#b91c1c" }} disabled={disabled || busy !== null}
                  onClick={() => void go("toggle", () => shotApi.toggle(projectId, sid, selected[0] as string))}>✕</button>
              </div>
            )}
            <DropZone dnd={dnd} target={{ kind: "new" }} label="여기 놓기"
              style={{ flex: "1 1 200px", minHeight: 52, display: "flex", alignItems: "center", justifyContent: "center", border: "1.5px dashed #c4b5fd", background: "#fff" }}>
              <span style={{ fontSize: "0.74rem", color: "#6d28d9", fontWeight: 800, padding: "6px 8px", textAlign: "center" }}>
                ＋ {selected.length ? "한 장 더 놓으면 샷 2개로 나뉘어요" : "사진을 놓으면 구도 참고 (두 장째부터 샷)"}
              </span>
            </DropZone>
          </div>
        )}
        {(busy === "toggle" || busy === "drop") && <span style={{ fontSize: "0.72rem", color: "#7c3aed" }}>⏳ 샷 정리 중…</span>}
        {note && <span style={{ fontSize: "0.72rem", color: "#047857", fontWeight: 700 }}>✅ {note}</span>}
        {hover && !dragging && (
          <div style={{ position: "fixed", left: Math.max(8, Math.min(hover.x - 84, window.innerWidth - 180)), top: Math.max(8, Math.min(hover.y, window.innerHeight - 320)), zIndex: 900, pointerEvents: "none",
            background: "#fff", borderRadius: 10, padding: 4, boxShadow: "0 8px 24px rgba(15,23,42,.3)" }}>
            <img src={hover.url} alt="" style={{ width: 160, aspectRatio: "9/16", objectFit: "cover", borderRadius: 8, display: "block" }} />
            <div style={{ fontSize: 11, textAlign: "center", fontWeight: 800, color: "#5b21b6" }}>{hover.t}초</div>
          </div>
        )}
        </>)}
      </div>

      {/* 통짜 씬 (샷 없음): 원본 프레임 편집 → 시작 이미지 */}
      {!multi && (
        <div style={{ flex: "1 1 320px", minWidth: 0, display: "flex", flexDirection: "column", gap: 6 }}>
          <FoldHead open={editOpen} onToggle={toggleEdit}>
            <strong style={{ fontSize: "0.82rem" }}>✂️ 원본 프레임 편집 → 시작 이미지 <span style={{ fontWeight: 500, color: "#64748b" }}>· 같은 상품일 때</span></strong>
          </FoldHead>
          {editOpen && (<>
          <textarea value={inst} onChange={(e) => setInst(e.target.value)} rows={3} disabled={disabled || busy !== null}
            style={{ padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.8rem", lineHeight: 1.5, resize: "vertical", fontFamily: "inherit" }} />
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <button type="button" style={sbtn("go")} disabled={disabled || busy !== null || !src}
              onClick={() => void go("edit", () => editGuideFrame(projectId, sid, inst))}>
              {busy === "edit" ? "⏳ 편집 중… (30초~1분)" : result ? "✂️ 다시 편집" : "✂️ 원본 프레임 편집"}
            </button>
            {scene.frame_edit_default && inst !== scene.frame_edit_default && (
              <button type="button" style={sbtn()} disabled={busy !== null} onClick={() => setInst(scene.frame_edit_default || "")}>↺ 기본값</button>
            )}
            <span style={{ fontSize: "0.72rem", color: "#64748b" }}>이미지 1장 크레딧 (약 2)</span>
          </div>
          {result && (
            <div style={{ display: "flex", gap: 8, alignItems: "flex-start", flexWrap: "wrap" }}>
              {[{ u: src, l: "원본 장면" }, { u: result, l: "편집 결과" }].map((x) => (
                <button key={x.l} type="button" onClick={() => onPreview(x.u, `Scene ${sid} ${x.l}`, "")}
                  style={{ padding: 2, border: "1px solid #cbd5e1", borderRadius: 8, background: "#fff", cursor: "zoom-in" }}>
                  <img src={x.u} alt={x.l} style={{ width: 96, aspectRatio: "9/16", objectFit: "cover", borderRadius: 6, display: "block" }} />
                  <div style={{ fontSize: 10.5, color: "#475569" }}>{x.l}</div>
                </button>
              ))}
              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                <button type="button" style={sbtn("primary")} disabled={busy !== null}
                  onClick={() => void go("use", () => applyFrameEdit(projectId, sid))}>{busy === "use" ? "⏳" : "▶ 시작 이미지로 보내기"}</button>
                <button type="button" style={sbtn()} disabled={busy !== null} onClick={() => void go("discard", () => discardFrameEdit(projectId, sid))}>✕ 버리기</button>
                {scene.start_source === "frame_edit" && scene.start_image_url && <span style={{ fontSize: "0.72rem", color: "#16a34a" }}>✅ 지금 시작 이미지 = 편집 결과</span>}
              </div>
            </div>
          )}
          <div style={{ fontSize: "0.75rem", background: "#fff", border: "1px solid #e9d5ff", borderRadius: 6, padding: "5px 8px", display: "flex", gap: 6, alignItems: "flex-start", flexWrap: "wrap" }}>
            <label style={{ flex: "1 1 100%", display: "flex", flexDirection: "column", gap: 3, color: "#334155", fontWeight: 700 }}>
              🎬 영상 움직임 <span style={{ fontWeight: 500, color: "#64748b" }}>(한국어로 고치면 영어 지시로 자동 번역 · 씬 카드 [비디오 생성]에 쓰임)</span>
              <textarea value={motionKo} rows={3} disabled={disabled}
                placeholder={scene.video_prompt ? `지금 영어 지시: ${scene.video_prompt.slice(0, 120)}` : "예) 손이 생수병을 들어 거꾸로 꽂는다. 카메라는 정면 고정."}
                onChange={(e) => setMotionKo(e.target.value)}
                onBlur={() => { if (motionKo !== (scene.motion_ko ?? "")) void go("mtext", () => shotApi.motionText(projectId, sid, null, motionKo)); }}
                style={{ fontWeight: 500, fontSize: "0.76rem", padding: "4px 6px", borderRadius: 5, border: "1px solid #cbd5e1", resize: "vertical", fontFamily: "inherit", lineHeight: 1.5 }} />
              {busy === "mtext" && <span style={{ fontWeight: 500, color: "#7c3aed" }}>⏳ 영어 지시로 옮기는 중…</span>}
            </label>
            <button type="button" style={sbtn()} disabled={disabled || busy !== null || !scene.guide_clip_url}
              title="원본 컷을 시간 순서로 보고 손·제품·카메라 움직임을 받아 적어 영상 지시문(영어)으로 넣어요"
              onClick={() => void go("motion", () => shotApi.motion(projectId, sid, null))}>
              {busy === "motion" ? "⏳ 받아 적는 중…" : "🪄 원본 동작으로 채우기"}
            </button>
            {scene.motion_ko && (
              <button type="button" style={sbtn()} disabled={busy !== null} onClick={() => void go("restore", () => shotApi.restorePrompt(projectId, sid, null))}>↺ 원위치</button>
            )}
          </div>
          <span style={{ fontSize: "0.7rem", color: "#9a3412", lineHeight: 1.5 }}>
            ⚠️ 원본 영상 화면을 편집해서 쓰는 방식이에요. 배경·손·소품을 확실히 바꾸고 나레이션·자막은 우리 것으로 — 위험은 줄지만 0은 아니에요.
          </span>
          </>)}
        </div>
      )}
      {err && <span style={{ flexBasis: "100%", fontSize: "0.75rem", color: "#b91c1c" }}>⚠️ {err}</span>}

      {multi && shotsOpen && (
        <ShotsBlock projectId={projectId} scene={scene} disabled={disabled} onPreview={onPreview} onClip={onClip} samples={samples} dnd={dnd}
          onUpdated={(n) => { onUpdated(n); setStamp(Date.now()); }} />
      )}
    </div>
  );
}

/** 🎞️ 샷 카드: ① 이미지 [원본 → 편집] → ▶ 시작 이미지로  ② 영상 (원본 구간 · 🪄 · 지시문 · 🎬 클립 · 확인 · 다시) → 🔗 샷 합치기 */
function ShotsBlock({ projectId, scene, disabled, onUpdated, onPreview, onClip, samples, dnd }: {
  projectId: string; scene: VideoSceneItem; disabled?: boolean; samples: Sample[] | null; dnd: Dnd;
  onUpdated: (next: ProductionState) => void; onPreview: (url: string, title: string, desc: string) => void; onClip: (start: number) => void;
}) {
  const sid = scene.scene_id;
  const shots = scene.shots ?? [];
  const model = "kling_o3_flf";  // 샷 클립 = Kling 시작 + 끝 장면 (다음 샷 시작 이미지까지 이어 줌)
  const def = scene.shot_edit_default || "";
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stamp, setStamp] = useState(() => Date.now());
  const [prompts, setPrompts] = useState<Record<number, string>>({});
  const [kos, setKos] = useState<Record<number, string>>({});
  const clearDrafts = (k: number) => {
    setPrompts((c) => { const n = { ...c }; delete n[k]; return n; });
    setKos((c) => { const n = { ...c }; delete n[k]; return n; });
  };
  const costText = (secs: number) => {
    const { billedDuration, credits } = estimateCost(model, Math.max(1, Math.ceil(secs - 0.05)), getPricingCache());
    return `Kling O3 · ${billedDuration}초로 만들어 ${secs.toFixed(1)}초에 맞춰 재생 · ${credits !== null ? `약 ${credits}크레딧` : "요금표에 금액 없음"}`;
  };
  const [insts, setInsts] = useState<Record<number, string>>({});
  const [openInst, setOpenInst] = useState<Record<number, boolean>>({});
  const [imgOpen, toggleImg] = useFold("shotImg");
  const [vidOpen, toggleVid] = useFold("shotVid");
  async function go(key: string, fn: () => Promise<ProductionState>): Promise<boolean> {
    setBusy(key);
    setErr(null);
    try { onUpdated(await fn()); setStamp(Date.now()); return true; } catch (e) { setErr(e instanceof Error ? e.message : "실패했어요"); return false; } finally { setBusy(null); }
  }
  const u = (x?: string | null) => (x ? `${x}?t=${stamp}` : "");
  const img: CSSProperties = { width: 92, aspectRatio: "9/16", objectFit: "cover", borderRadius: 6, display: "block", background: "#e2e8f0" };
  const allVideos = shots.length > 1 && shots.every((x) => x.video_url);
  const total = shots.reduce((a, x) => a + (x.secs ?? 0), 0);
  const sec = (label: string): CSSProperties => ({ borderTop: "1px dashed #ddd6fe", paddingTop: 5, marginTop: 2, fontSize: "0.72rem", fontWeight: 800, color: "#5b21b6" });
  const rowBox: CSSProperties = { border: "1px solid #ede9fe", borderRadius: 7, padding: 5, display: "flex", flexDirection: "column", gap: 4, background: "#fcfbff" };
  const rowHead: CSSProperties = { fontSize: "0.72rem", fontWeight: 800, color: "#334155" };
  const pair = (a: string | null | undefined, al: string, b: string | null | undefined, bl: string, title: string) =>
    [{ x: a, l: al }, { x: b, l: bl }].map((c, i) => (
      <span key={c.l} style={{ display: "contents" }}>
        {i === 1 && <span style={{ color: "#a78bfa", fontWeight: 900 }}>→</span>}
        <button type="button" disabled={!c.x} onClick={() => c.x && onPreview(u(c.x), `Scene ${sid} ${title} ${c.l}`, "")}
          style={{ padding: 1, border: "1px solid #e2e8f0", borderRadius: 6, background: "#fff", cursor: c.x ? "zoom-in" : "default" }}>
          {c.x ? <img src={u(c.x)} alt={c.l} style={img} /> : <div style={{ ...img, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 10.5, color: "#94a3b8" }}>아직 없음</div>}
          <div style={{ fontSize: 10, color: "#475569" }}>{c.l}</div>
        </button>
      </span>
    ));
  return (
    <div style={{ flexBasis: "100%", borderTop: "1px dashed #c4b5fd", paddingTop: 8, display: "flex", flexDirection: "column", gap: 6 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <strong style={{ fontSize: "0.82rem", color: "#5b21b6" }}>🎞️ 샷 {shots.length}개 · 씬 길이 {total.toFixed(1)}초 (나레이션 기준)</strong>
        <span style={{ fontSize: "0.72rem", color: "#64748b" }}>샷 길이 = 원본 구간 비율 × 씬 길이 · 모델 {model}</span>
      </div>
      <div style={{ display: "flex", gap: 8, overflowX: "auto", paddingBottom: 4, alignItems: "stretch" }}>
        {shots.map((sh: SceneShot, idx) => {
          const next = shots[idx + 1];
          const link = next ? (sh.link === "cut" || sh.end_t != null ? "cut" : "next") : "last";
          const ownEnd = link !== "next";  // ✂️ 컷 · 마지막 샷 → 이 샷 전용 끝 장면 (없으면 끝 없이)
          const endUrl = ownEnd ? sh.end_url : next.start_url;
          const endRaw = null as string | null;
          const endState = link === "next" ? `🔗 샷 ${next?.k}` : sh.end_url ? "✅" : sh.end_t != null ? "편집 전" : "없음";
          const limit = next ? next.t0 : Number.POSITIVE_INFINITY;
          void limit;
          const p = prompts[sh.k] ?? sh.prompt ?? "";
          const ko = kos[sh.k] ?? sh.motion_ko ?? "";
          const ins = insts[sh.k] ?? def;
          return (
            <div key={sh.k} style={{ width: 262, flexShrink: 0, border: "1px solid #ddd6fe", borderRadius: 8, background: "#fff", padding: 7, display: "flex", flexDirection: "column", gap: 5 }}>
              <div style={{ display: "flex", alignItems: "flex-start", gap: 4 }}>
                <div style={{ fontSize: "0.78rem", fontWeight: 800, flex: 1, minWidth: 0 }}>샷 {sh.k} <span style={{ fontWeight: 500, color: "#64748b" }}>원본 {sh.t0.toFixed(2)}~{link === "cut" && sh.end_t == null ? "끝 미정" : `${(sh.end_t ?? sh.t1).toFixed(2)}초`} → {(sh.secs ?? 0).toFixed(1)}초</span>
                  {(sh.end_t ?? sh.t1) - sh.t0 < 0.5 && <div style={{ fontSize: "0.66rem", color: "#b45309", fontWeight: 700 }}>⚠️ {((sh.end_t ?? sh.t1) - sh.t0).toFixed(2)}초 — 0.5초보다 짧으면 동작이 거의 없어요</div>}</div>
                <button type="button" title={`샷 ${sh.k} 삭제 (이 샷의 편집·클립도 지워져요)`} disabled={disabled || busy !== null || !sh.frame}
                  onClick={() => {
                    const made = sh.edit_url || sh.start_url || sh.video_url;
                    if (made && !window.confirm(`샷 ${sh.k}을 삭제할까요? 이 샷의 편집 이미지·클립도 지워져요.`)) return;
                    void go(`del${sh.k}`, () => shotApi.toggle(projectId, sid, sh.frame as string));
                  }}
                  style={{ flexShrink: 0, padding: "2px 7px", borderRadius: 6, border: "1px solid #fecaca", background: "#fff1f2", color: "#b91c1c", fontSize: "0.7rem", fontWeight: 800, cursor: "pointer" }}>
                  {busy === `del${sh.k}` ? "⏳" : "🗑 삭제"}
                </button>
              </div>

              {/* ① 이미지 — 시작 줄 · 끝 줄 */}
              <div style={sec("img")}><FoldHead open={imgOpen} onToggle={toggleImg}>① 이미지 <span style={{ fontWeight: 500, color: "#64748b" }}>{!imgOpen ? `· 시작 ${sh.start_url ? "✅" : "…"} · 끝 ${endState}` : "· 시작 / 끝"}</span></FoldHead></div>
              {imgOpen && (<>
              <div style={rowBox}>
                <div style={rowHead}>▶ 시작 {sh.start_url && <span style={{ color: "#16a34a" }}>· ✅ 확정</span>}</div>
                <DropZone dnd={dnd} target={{ kind: "start", k: sh.k }} label={`샷 ${sh.k} 시작으로`} style={{ display: "flex", gap: 5, alignItems: "center" }}>
                  {pair(sh.frame_url, "원본", sh.edit_url, "편집 결과", `샷 ${sh.k} 시작`)}
                </DropZone>
                <button type="button" style={sbtn("go")} disabled={disabled || busy !== null}
                  onClick={() => void go(`e${sh.k}`, () => shotApi.edit(projectId, sid, sh.k, ins))}>
                  {busy === `e${sh.k}` ? "⏳ 편집 중…" : sh.edit_url ? "✂️ 다시 (글씨 지우고 배경만)" : "✂️ 글씨 지우고 배경만 바꾸기"}
                </button>
                <button type="button" onClick={() => setOpenInst({ ...openInst, [sh.k]: !openInst[sh.k] })}
                  style={{ alignSelf: "flex-start", border: "none", background: "none", color: "#6d28d9", fontSize: "0.7rem", cursor: "pointer", padding: 0 }}>
                  {openInst[sh.k] ? "▲ 지시 접기" : "▼ 지시 수정"} <span style={{ color: "#64748b" }}>· 💳 편집 1장 약 2크레딧</span>
                </button>
                {openInst[sh.k] && (
                  <>
                    <textarea value={ins} rows={3} onChange={(e) => setInsts({ ...insts, [sh.k]: e.target.value })}
                      style={{ fontSize: "0.72rem", padding: "4px 6px", borderRadius: 5, border: "1px solid #cbd5e1", resize: "vertical", fontFamily: "inherit" }} />
                    {ins !== def && <button type="button" style={sbtn()} onClick={() => setInsts((c) => { const n = { ...c }; delete n[sh.k]; return n; })}>↺ 기본값</button>}
                  </>
                )}
                {sh.edit_url && (
                  <button type="button" style={sbtn("primary")} disabled={disabled || busy !== null}
                    onClick={() => void go(`s${sh.k}`, () => shotApi.useEdit(projectId, sid, sh.k))}>
                    {busy === `s${sh.k}` ? "⏳" : sh.start_url ? "▶ 시작 이미지로 다시 보내기" : "▶ 시작 이미지로 보내기"}
                  </button>
                )}
              </div>

              <MotionStrip projectId={projectId} sid={sid} k={sh.k} keyStr={`${sh.t0}-${sh.end_t ?? ""}-${link === "next" ? sh.t1 : ""}`} onPreview={onPreview} />
              <DropZone dnd={dnd} target={{ kind: "end", k: sh.k }} label={`샷 ${sh.k} 끝으로`} style={rowBox}>
                <div style={{ ...rowHead, display: "flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
                  <span>■ 끝 {sh.end_url && ownEnd && <span style={{ color: "#16a34a" }}>· ✅ 확정</span>}</span>
                  {next && (
                    <span style={{ marginLeft: "auto", display: "inline-flex", gap: 3 }}>
                      {(["next", "cut"] as const).map((l) => (
                        <button key={l} type="button" disabled={disabled || busy !== null || link === l}
                          title={l === "next" ? `끝 = 샷 ${next.k} 시작 이미지 (편집 안 늘고 화면이 끊김 없이 이어짐)` : "다른 장면·제품·동작으로 바뀜 — 끝은 따로 고르거나 끝 없이"}
                          onClick={() => void go(`l${sh.k}`, () => shotApi.link(projectId, sid, sh.k, l))}
                          style={{ padding: "1px 7px", borderRadius: 999, fontSize: "0.68rem", fontWeight: 800, cursor: link === l ? "default" : "pointer",
                            border: link === l ? "1.5px solid #7c3aed" : "1px solid #cbd5e1", background: link === l ? "#ede9fe" : "#fff", color: link === l ? "#5b21b6" : "#64748b" }}>
                          {l === "next" ? "🔗 이어짐" : "✂️ 컷"}
                        </button>
                      ))}
                    </span>
                  )}
                </div>
                {link === "next" && next ? (
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    {(() => { const x = next.start_url || next.edit_url || next.frame_url; return x ? (
                      <button type="button" onClick={() => onPreview(u(x), `샷 ${next.k} 시작 (= 샷 ${sh.k} 끝)`, "")} style={{ padding: 1, border: "1px dashed #c4b5fd", borderRadius: 6, background: "#fff", cursor: "zoom-in" }}>
                        <img src={u(x)} alt="끝" style={{ ...img, width: 56 }} />
                      </button>) : null; })()}
                    <span style={{ fontSize: "0.7rem", color: "#475569", lineHeight: 1.5 }}>
                      끝 = <strong>샷 {next.k} 시작 이미지</strong>{next.start_url ? "" : " (샷 " + next.k + "의 시작을 보내면 채워져요)"}<br />따로 편집하지 않아요 · 화면이 끊김 없이 이어져요
                    </span>
                  </div>
                ) : (
                  <>
                    {scene.guide_clip_url && (
                      <EndScrubber clip={scene.guide_clip_url} from={sh.t0 + 0.1} to={next ? next.t0 : null} value={sh.end_t ?? null}
                        disabled={disabled || busy !== null} busy={busy === `ep${sh.k}`}
                        onPick={(t) => void go(`ep${sh.k}`, () => shotApi.capture(projectId, sid, t, "end", sh.k))} />
                    )}
                    <span style={{ fontSize: "0.68rem", color: "#64748b" }}>
                      {sh.end_t != null ? `끝 장면 ${sh.end_t.toFixed(2)}초 · ` : next ? "끝 미정 — 바를 끌어 끝 장면을 찍거나 사진을 끌어다 놓으세요 (안 정하면 끝 없이) · " : "안 정하면 원본 컷 끝 장면 · "}
                      {scene.guide_clip_url && <button type="button" onClick={() => onClip(sh.t0)} style={{ border: "none", background: "none", padding: 0, color: "#6d28d9", fontWeight: 800, cursor: "pointer", fontSize: "inherit" }}>📸 정확히 찍기</button>}
                    </span>
                    {(sh.end_src_url || sh.end_edit_url || sh.end_url) && (
                      <div style={{ display: "flex", gap: 5, alignItems: "center" }}>
                        {pair(sh.end_src_url, "원본 끝", sh.end_edit_url || sh.end_url, "편집 결과", `샷 ${sh.k} 끝`)}
                      </div>
                    )}
                    {(sh.end_t != null || !next) && (
                      <button type="button" style={sbtn("go")} disabled={disabled || busy !== null}
                        title="원본 끝 장면을 이 샷 시작 이미지에 맞춰(배경·소품·조명·손 똑같이) 편집해요 · 이미지 1장 약 2크레딧"
                        onClick={() => void go(`end${sh.k}`, () => shotApi.endFrame(projectId, sid, sh.k, ins))}>
                        {busy === `end${sh.k}` ? "⏳ 끝 장면 편집 중…" : sh.end_edit_url ? "✂️ 끝 다시 (시작에 맞춰)" : "✂️ 시작에 맞춰 끝 장면 편집"}
                      </button>
                    )}
                    {(sh.end_t != null || !next) && !sh.start_url && <span style={{ fontSize: "0.66rem", color: "#b45309" }}>시작 이미지를 먼저 보내면 끝 장면 배경을 시작과 똑같이 맞춰요</span>}
                    {sh.end_edit_url && (
                      <button type="button" style={sbtn("primary")} disabled={disabled || busy !== null}
                        onClick={() => void go(`eu${sh.k}`, () => shotApi.endUse(projectId, sid, sh.k))}>
                        {busy === `eu${sh.k}` ? "⏳" : sh.end_url ? "▶ 끝 이미지로 다시 보내기" : "▶ 끝 이미지로 보내기"}
                      </button>
                    )}
                    {sh.end_t != null && (
                      <button type="button" style={{ ...sbtn(), color: "#b91c1c", alignSelf: "flex-start" }} disabled={disabled || busy !== null}
                        onClick={() => void go(`ec${sh.k}`, () => shotApi.capture(projectId, sid, 0, "end_clear", sh.k))}>
                        ✕ 끝 없이{!next ? " (원본 컷 끝 장면으로)" : ""}
                      </button>
                    )}
                  </>
                )}
              </DropZone>
              </>)}

              {/* ② 영상 */}
              {sh.start_url ? (
                <>
                  <div style={sec("vid")}><FoldHead open={vidOpen} onToggle={toggleVid}>② 영상 <span style={{ fontWeight: 500, color: "#16a34a" }}>· ✅ 시작 이미지 준비됨{!vidOpen && sh.video_url ? " · 클립 있음" : ""}</span></FoldHead></div>
                  {vidOpen && (<>
                  <div style={{ display: "flex", gap: 5, alignItems: "flex-start" }}>
                    <button type="button" onClick={() => onPreview(u(sh.start_url), `Scene ${sid} 샷 ${sh.k} 시작 이미지`, "")}
                      style={{ padding: 1, border: "1px solid #e2e8f0", borderRadius: 6, background: "#fff", cursor: "zoom-in" }}>
                      <img src={u(sh.start_url)} alt="시작" style={{ ...img, width: 60 }} />
                      <div style={{ fontSize: 10, color: "#475569" }}>시작</div>
                    </button>
                    <span style={{ alignSelf: "center", color: "#a78bfa", fontWeight: 900 }}>→</span>
                    <button type="button" disabled={!(endUrl || endRaw)} onClick={() => { const x = endUrl || endRaw; if (x) onPreview(u(x), `Scene ${sid} 샷 ${sh.k} 끝 장면${endRaw ? " (원본·편집 전)" : ""}`, ""); }}
                      style={{ padding: 1, border: endRaw ? "1.5px dashed #f59e0b" : "1px solid #e2e8f0", borderRadius: 6, background: "#fff", cursor: endUrl || endRaw ? "zoom-in" : "default" }}>
                      {endUrl || endRaw ? <img src={u(endUrl || endRaw)} alt="끝" style={{ ...img, width: 60, opacity: endRaw ? 0.75 : 1 }} />
                        : <div style={{ ...img, width: 60, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 9.5, color: "#94a3b8", textAlign: "center" }}>끝 장면<br />없음</div>}
                      <div style={{ fontSize: 10, color: "#475569" }}>{`끝${!ownEnd && next ? ` (샷 ${next.k})` : sh.end_t != null ? ` ${sh.end_t.toFixed(2)}초` : ""}`}</div>
                    </button>
                    {scene.guide_clip_url && (
                      <button type="button" style={{ ...sbtn(), fontSize: "0.68rem", padding: "4px 6px" }} title="원본 구간 보기 · 📸 시작·끝 찍기" onClick={() => onClip(sh.t0)}>▶ 원본<br />구간<br />📸</button>
                    )}
                  </div>
                  {!ownEnd && next && !next.start_url && <span style={{ fontSize: "0.68rem", color: "#b45309" }}>끝 = 샷 {next.k} 시작 이미지 — 샷 {next.k}도 시작을 보내면 더 정확해요 (없으면 시작 이미지만으로)</span>}
                  {ownEnd && !sh.end_url && <span style={{ fontSize: "0.68rem", color: sh.end_t != null ? "#b45309" : "#64748b" }}>{sh.end_t != null ? "고른 끝 장면을 ① ■ 끝에서 편집 → ▶ 끝 이미지로 보내야 들어가요 (지금 만들면 끝 없이)" : "끝 없이 만들어요 (시작 이미지 + 움직임) — 끝을 주려면 ① 이미지의 ■ 끝에서"}</span>}
                  <label style={{ fontSize: "0.7rem", color: "#334155", fontWeight: 700 }}>🎬 영상 움직임 <span style={{ fontWeight: 500, color: "#64748b" }}>(한국어로 고치면 영어 지시로 자동 번역)</span></label>
                  <textarea value={ko} rows={4} placeholder="예) 손이 그릇 안에 음식물을 털어 넣는다. 카메라는 위에서 고정." disabled={disabled}
                    onChange={(e) => setKos({ ...kos, [sh.k]: e.target.value })}
                    onBlur={() => { if (ko !== (sh.motion_ko ?? "")) void go(`t${sh.k}`, () => shotApi.motionText(projectId, sid, sh.k, ko)); }}
                    style={{ fontSize: "0.74rem", padding: "4px 6px", borderRadius: 5, border: "1px solid #cbd5e1", resize: "vertical", fontFamily: "inherit", lineHeight: 1.5 }} />
                  {busy === `t${sh.k}` && <span style={{ fontSize: "0.7rem", color: "#7c3aed" }}>⏳ 영어 지시로 옮기는 중…</span>}
                  <details>
                    <summary style={{ cursor: "pointer", fontSize: "0.68rem", color: "#64748b" }}>영어 지시 (실제로 AI에 보내는 글){p ? "" : " — 비어 있으면 씬 영상 지시"}</summary>
                    <textarea value={p} rows={3} disabled={disabled}
                      onChange={(e) => setPrompts({ ...prompts, [sh.k]: e.target.value })}
                      onBlur={() => { if (p !== (sh.prompt ?? "")) void go(`p${sh.k}`, () => shotApi.update(projectId, sid, sh.k, { prompt: p })); }}
                      style={{ width: "100%", boxSizing: "border-box", fontSize: "0.7rem", padding: "4px 6px", borderRadius: 5, border: "1px solid #e2e8f0", resize: "vertical", fontFamily: "inherit", color: "#475569" }} />
                  </details>
                  <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                    <button type="button" style={sbtn()} disabled={disabled || busy !== null}
                      onClick={() => { clearDrafts(sh.k); void go(`m${sh.k}`, () => shotApi.motion(projectId, sid, sh.k)); }}>
                      {busy === `m${sh.k}` ? "⏳ 받아 적는 중…" : "🪄 원본 동작으로 채우기"}
                    </button>
                    {sh.motion_ko && (
                      <button type="button" style={sbtn()} disabled={busy !== null}
                        onClick={() => { clearDrafts(sh.k); void go(`r${sh.k}`, () => shotApi.restorePrompt(projectId, sid, sh.k)); }}>↺ 원위치</button>
                    )}
                  </div>
                  <button type="button" style={sbtn("primary")} disabled={disabled || busy !== null}
                    title={`${model} · ${(sh.secs ?? 0).toFixed(1)}초`}
                    onClick={() => void go(`v${sh.k}`, async () => {
                      if (ko !== (sh.motion_ko ?? "")) await shotApi.motionText(projectId, sid, sh.k, ko);
                      else if (p !== (sh.prompt ?? "")) await shotApi.update(projectId, sid, sh.k, { prompt: p });
                      return shotApi.video(projectId, sid, sh.k, model);
                    })}>
                    {busy === `v${sh.k}` ? "⏳ 클립 만드는 중…" : sh.video_url ? "🔄 다시 제작 (지시문 고친 뒤)" : "🎬 클립 제작"}
                  </button>
                  <span style={{ fontSize: "0.7rem", color: "#64748b" }}>💳 {costText(sh.secs ?? 0)}{sh.video_url ? " · 다시 제작해도 같은 금액" : ""}</span>
                  {sh.video_url && <video src={u(sh.video_url)} controls playsInline preload="metadata" style={{ width: "100%", maxHeight: 220, background: "#000", borderRadius: 6 }} />}
                  </>)}
                </>
              ) : (
                <span style={{ fontSize: "0.7rem", color: "#94a3b8" }}>② 영상은 시작 이미지를 보내면 열려요</span>
              )}
            </div>
          );
        })}
        {shots.length < 6 && (
          <DropZone dnd={dnd} target={{ kind: "new" }} label="새 샷으로"
            style={{ width: 120, flexShrink: 0, border: "1.5px dashed #c4b5fd", background: "#fff", display: "flex", alignItems: "center", justifyContent: "center", textAlign: "center" }}>
            <span style={{ fontSize: "0.74rem", color: "#6d28d9", fontWeight: 800, padding: 8 }}>＋ 새 샷<br /><span style={{ fontWeight: 500, color: "#64748b" }}>사진을 여기에 놓기</span></span>
          </DropZone>
        )}
      </div>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <button type="button" style={sbtn(allVideos ? "go" : "plain")} disabled={disabled || busy !== null || !allVideos}
          onClick={() => void go("stitch", () => shotApi.stitch(projectId, sid))}>
          {busy === "stitch" ? "⏳ 합치는 중…" : `🔗 샷 합치기 → 씬 영상 자리로`}
        </button>
        <span style={{ fontSize: "0.72rem", color: "#64748b" }}>
          {allVideos ? "합친 뒤 씬 카드의 [합치기]로 음성 + 영상 + 자막을 입혀 씬을 완성해요." : `샷 클립 ${shots.filter((x) => x.video_url).length}/${shots.length}개 — 다 만들면 합칠 수 있어요.`}
        </span>
        <button type="button" style={{ ...sbtn(), color: "#b91c1c", borderColor: "#fca5a5", marginLeft: "auto" }} disabled={disabled || busy !== null}
          onClick={() => void go("clear", () => shotApi.clear(projectId, sid))}>✕ 샷 해제</button>
      </div>
      <span style={{ fontSize: "0.7rem", color: "#64748b" }}>샷마다 시작 편집 1장(약 2) + 클립. 🔗 이어짐은 끝 = 다음 샷 시작이라 편집이 안 늘고, ✂️ 컷에서 끝을 고르면 끝 편집 1장이 더 들어요. 씬 카드의 [비디오 생성]을 누르면 샷 대신 통짜 클립 1개로 바뀌어요.</span>
      {err && <span style={{ fontSize: "0.75rem", color: "#b91c1c" }}>⚠️ {err}</span>}
    </div>
  );
}
