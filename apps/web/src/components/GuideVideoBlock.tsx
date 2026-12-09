import { useEffect, useRef, useState, type CSSProperties, type MouseEvent } from "react";

import { clearGuideVideo, makeGuideVideo } from "../api";
import { FoldHead, useFold } from "./Fold";
import type { ProductionState, TextFix, VideoSceneItem } from "../types";

const MODES: { key: TextFix["mode"]; label: string; tip: string }[] = [
  { key: "cover", label: "🟥 가리기", tip: "네모를 색으로 덮어요. 그 자리에 ✨ 강조 문구(한글)를 올리면 원래 글자 자리에 우리 문구가 나와요" },
  { key: "blur", label: "🌫️ 흐리게", tip: "네모 안을 흐리게 — 배경이 단순할 때 자연스러워요" },
  { key: "erase", label: "🧽 번지게 지우기", tip: "주변 색으로 메워요 — 제품·손 위 글자는 뭉개질 수 있어요" },
  { key: "none", label: "그대로", tip: "글자 처리 없이 원본 컷 그대로" },
];
const COLORS = ["#000000", "#ffffff", "#ffe14d", "#1e293b", "#f43f5e"];
type Box = number[];

/**
 * 📼 원본 컷을 그대로 씬 영상으로 (원본 영상 편집 방식)
 * 원본 컷 → 글자 처리(가리기·흐리게·지우기) → 씬 영상 → 원래 소리 끄고 우리말 나레이션 + 자막 + ✨ 강조 + 🔊 효과음 → 합치기
 */
export function GuideVideoBlock({ projectId, scene, disabled, onUpdated }: {
  projectId: string; scene: VideoSceneItem; disabled?: boolean; onUpdated: (next: ProductionState) => void;
}) {
  const sid = scene.scene_id;
  const init: TextFix = scene.text_fix ?? scene.text_fix_default ?? { mode: "cover", boxes: [], color: "#000000", opacity: 0.85 };
  const [open, toggle] = useFold("guideVideo", true);
  const [mode, setMode] = useState<TextFix["mode"]>(init.mode);
  const [boxes, setBoxes] = useState<Box[]>(init.boxes.map((b) => [...b]));
  const [color, setColor] = useState(init.color);
  const [opacity, setOpacity] = useState(init.opacity);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [drag, setDrag] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const [stamp, setStamp] = useState(Date.now());
  const boxRef = useRef<HTMLDivElement | null>(null);
  const vidRef = useRef<HTMLVideoElement | null>(null);
  const used = scene.video_source === "guide";
  useEffect(() => {  // 다른 씬 상태가 들어오면 맞춤
    const f = scene.text_fix ?? scene.text_fix_default;
    if (f) { setMode(f.mode); setBoxes(f.boxes.map((b) => [...b])); setColor(f.color); setOpacity(f.opacity); }
  }, [sid, JSON.stringify(scene.text_fix ?? scene.text_fix_default)]);

  if (!scene.guide_clip_url) return null;
  const pt = (e: MouseEvent<HTMLDivElement>) => {
    const r = boxRef.current!.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  const fix = (): TextFix => ({ mode: boxes.length ? mode : "none", boxes, color, opacity });
  async function go(key: string, fn: () => Promise<ProductionState>) {
    setBusy(key); setErr(null);
    try { onUpdated(await fn()); setStamp(Date.now()); } catch (e) { setErr(e instanceof Error ? e.message : "실패했어요"); } finally { setBusy(null); }
  }
  const btn = (on = false): CSSProperties => ({
    padding: "3px 9px", borderRadius: 7, fontSize: "0.74rem", fontWeight: 800, cursor: "pointer",
    border: on ? "1.5px solid #0f766e" : "1px solid #cbd5e1", background: on ? "#ccfbf1" : "#fff", color: on ? "#0f766e" : "#334155",
  });
  const boxStyle = (b: Box, preview = false): CSSProperties => ({
    position: "absolute", left: `${b[0] * 100}%`, top: `${b[1] * 100}%`, width: `${b[2] * 100}%`, height: `${b[3] * 100}%`,
    border: "2px dashed #f59e0b", boxSizing: "border-box", pointerEvents: preview ? "none" : "auto",
    background: mode === "cover" ? `${color}${Math.round(opacity * 255).toString(16).padStart(2, "0")}` : mode === "blur" ? "rgba(255,255,255,.35)" : mode === "erase" ? "rgba(148,163,184,.45)" : "transparent",
    backdropFilter: mode === "blur" ? "blur(6px)" : undefined,
  });
  const g = scene.guide_text ?? null;

  return (
    <div style={{ border: "1.5px solid #99f6e4", background: "#f0fdfa", borderRadius: 10, padding: "7px 10px", display: "flex", flexDirection: "column", gap: 6 }}>
      <FoldHead open={open} onToggle={toggle} color="#0f766e">
        <strong style={{ fontSize: "0.85rem" }}>📼 원본 컷을 씬 영상으로 · 글자 가리기/지우기</strong>
        <span style={{ fontSize: "0.72rem", color: "#334155", marginLeft: 6 }}>{used ? "✅ 씬 영상으로 쓰는 중" : "AI 생성 대신 원본 편집"}</span>
      </FoldHead>
      {open && (
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-start" }}>
          {/* 왼쪽: 원본 장면 위에 네모 그리기 */}
          <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "center" }}>
            <div ref={boxRef}
              onMouseDown={(e) => { if (disabled) return; e.preventDefault(); const p = pt(e); setDrag({ x0: p.x, y0: p.y, x1: p.x, y1: p.y }); }}
              onMouseMove={(e) => { if (drag) { const p = pt(e); setDrag({ ...drag, x1: p.x, y1: p.y }); } }}
              onMouseUp={() => {
                if (drag) {
                  const b = [Math.min(drag.x0, drag.x1), Math.min(drag.y0, drag.y1), Math.abs(drag.x1 - drag.x0), Math.abs(drag.y1 - drag.y0)];
                  if (b[2] > 0.02 && b[3] > 0.01) setBoxes((bs) => [...bs, b].slice(-4));
                  setDrag(null);
                }
              }}
              onMouseLeave={() => setDrag(null)}
              style={{ position: "relative", width: 170, aspectRatio: "9/16", background: "#000", borderRadius: 8, overflow: "hidden", cursor: "crosshair", userSelect: "none" }}>
              <video ref={vidRef} src={scene.guide_clip_url} muted playsInline loop autoPlay preload="metadata"
                style={{ width: "100%", height: "100%", objectFit: "cover", display: "block", pointerEvents: "none" }} />
              {boxes.map((b, i) => (
                <div key={i} style={boxStyle(b)} onMouseDown={(e) => e.stopPropagation()}>
                  <button type="button" onClick={() => setBoxes((bs) => bs.filter((_, j) => j !== i))} title="이 네모 지우기"
                    style={{ position: "absolute", top: -9, right: -9, width: 18, height: 18, borderRadius: 999, border: "1px solid #fecaca", background: "#fff", color: "#b91c1c", fontSize: 10, fontWeight: 900, padding: 0, cursor: "pointer" }}>✕</button>
                </div>
              ))}
              {drag && <div style={boxStyle([Math.min(drag.x0, drag.x1), Math.min(drag.y0, drag.y1), Math.abs(drag.x1 - drag.x0), Math.abs(drag.y1 - drag.y0)], true)} />}
            </div>
            <span style={{ fontSize: "0.68rem", color: "#475569", textAlign: "center", maxWidth: 170 }}>
              글자 위를 <strong>드래그해서 네모</strong>를 그리세요 (최대 4개) · ✕로 지우기
            </span>
          </div>

          {/* 오른쪽: 처리 방식 · 만들기 */}
          <div style={{ flex: "1 1 260px", minWidth: 0, display: "flex", flexDirection: "column", gap: 6 }}>
            {g?.onscreen && <span style={{ fontSize: "0.72rem", color: "#475569" }}>원본 화면 글자: “{g.onscreen}”{g.position ? ` (${g.position})` : ""} — 기본 네모를 그 위치에 놓았어요</span>}
            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
              {MODES.map((m) => <button key={m.key} type="button" title={m.tip} style={btn(mode === m.key)} onClick={() => setMode(m.key)}>{m.label}</button>)}
            </div>
            <span style={{ fontSize: "0.7rem", color: "#64748b" }}>{MODES.find((m) => m.key === mode)?.tip}</span>
            {mode === "cover" && (
              <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", fontSize: "0.72rem", color: "#334155" }}>
                색 {COLORS.map((c) => (
                  <button key={c} type="button" onClick={() => setColor(c)} aria-label={c}
                    style={{ width: 20, height: 20, borderRadius: 999, background: c, border: color === c ? "2.5px solid #0f766e" : "1px solid #cbd5e1", cursor: "pointer", padding: 0 }} />
                ))}
                <label style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>진하기
                  <input type="range" min={0.3} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(Number(e.target.value))} style={{ width: 80, accentColor: "#0f766e" }} />
                </label>
              </div>
            )}
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <button type="button" disabled={disabled || busy !== null}
                onClick={() => void go("make", () => makeGuideVideo(projectId, sid, fix()))}
                style={{ padding: "6px 12px", borderRadius: 8, border: "none", background: "#0f766e", color: "#fff", fontWeight: 900, fontSize: "0.8rem", cursor: "pointer" }}>
                {busy === "make" ? "⏳ 처리 중…" : used ? "🔄 다시 만들기 (이 설정으로)" : "📼 원본 컷을 씬 영상으로"}
              </button>
              {used && (
                <button type="button" style={{ ...btn(), color: "#b91c1c", borderColor: "#fecaca" }} disabled={disabled || busy !== null}
                  onClick={() => void go("clear", () => clearGuideVideo(projectId, sid))}>✕ 원본 컷 영상 빼기</button>
              )}
            </div>
            {used && scene.generated_video_url && (
              <video key={stamp} src={`${scene.generated_video_url}${scene.generated_video_url.includes("?") ? "&" : "?"}t=${stamp}`} controls playsInline muted
                style={{ width: 140, aspectRatio: "9/16", background: "#000", borderRadius: 6 }} />
            )}
            <span style={{ fontSize: "0.7rem", color: "#0f766e", lineHeight: 1.5 }}>
              다음: 🎞️ 합치기에서 <strong>원래 소리는 꺼진 채</strong>(기본) 우리말 나레이션 · 자막 · ✨ 강조 문구 · 🔊 효과음을 얹어 합쳐요.
              원본 컷이 나레이션보다 짧으면 천천히 늘이고, 길면 앞부분만 써요.
            </span>
            <span style={{ fontSize: "0.68rem", color: "#b45309" }}>⚠️ 원본 영상 화면을 그대로 쓰는 방식이에요 — 판매자 허락 등 사용 권한을 확인하고 쓰세요.</span>
            {err && <span style={{ fontSize: "0.74rem", color: "#b91c1c" }}>⚠️ {err}</span>}
          </div>
        </div>
      )}
    </div>
  );
}
