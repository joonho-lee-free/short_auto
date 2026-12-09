import { useEffect, useState, type CSSProperties } from "react";

import { setShopSceneFields } from "../api";
import { FoldHead, useFold } from "./Fold";
import type { ProductionState, VideoSceneItem } from "../types";

const POS = [
  { id: "top", label: "위" },
  { id: "middle", label: "가운데" },
  { id: "bottom", label: "아래" },
] as const;
const COLORS = ["#ffe14d", "#ffffff", "#ff3b3b", "#4ade80", "#38bdf8"];
const SIZES = [
  { v: 68, label: "작게" },
  { v: 84, label: "보통" },
  { v: 110, label: "크게" },
];

/**
 * ✨ 씬별 화면 강조 문구 (씬 카드 안)
 *  - 씬마다 문구·위치·색·크기를 정함 → [마무리 합치기] 때 이 씬이 나오는 동안만 화면에 입힘
 *  - 클립(영상 생성)에는 글자를 넣지 않음 → 크레딧 없이 몇 번이든 고칠 수 있음
 *  - 쇼핑 쇼츠에서 넘어온 씬은 원본 화면 자막 자리에 '우리 강조 문구'가 미리 들어가 있음
 */
export function SceneEmphasisEditor({
  projectId,
  scene,
  disabled,
  onUpdated,
}: {
  projectId: string;
  scene: VideoSceneItem;
  disabled?: boolean;
  onUpdated: (next: ProductionState) => void;
}) {
  const cur = scene.emphasis ?? null;
  const [text, setText] = useState(cur?.text ?? "");
  const [pos, setPos] = useState<string>(cur?.pos ?? "middle");
  const [color, setColor] = useState(cur?.color ?? COLORS[0]);
  const [size, setSize] = useState(cur?.size ?? 84);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [open, toggleOpen] = useFold("emphasis");
  useEffect(() => {
    setText(cur?.text ?? "");
    setPos(cur?.pos ?? "middle");
    setColor(cur?.color ?? COLORS[0]);
    setSize(cur?.size ?? 84);
  }, [cur?.text, cur?.pos, cur?.color, cur?.size]);

  async function save(next: { text?: string; pos?: string; color?: string; size?: number }) {
    const body = { text: next.text ?? text, pos: next.pos ?? pos, color: next.color ?? color, size: next.size ?? size };
    if (body.text.trim() === (cur?.text ?? "") && body.pos === (cur?.pos ?? "middle") && body.color === (cur?.color ?? COLORS[0]) && body.size === (cur?.size ?? 84)) return;
    setBusy(true);
    setError(null);
    try {
      onUpdated(await setShopSceneFields(projectId, scene.scene_id, { emphasis: body }));
      setSaved(true);
      window.setTimeout(() => setSaved(false), 1200);
    } catch (e) {
      setError(e instanceof Error ? e.message : "저장하지 못했어요");
    } finally {
      setBusy(false);
    }
  }

  const has = text.trim().length > 0;
  const chip = (on: boolean): CSSProperties => ({
    padding: "3px 9px", borderRadius: 999, fontSize: "0.75rem", fontWeight: 700, cursor: disabled || busy || !has ? "default" : "pointer",
    border: on ? "1.5px solid #7c3aed" : "1px solid #cbd5e1", background: on ? "#f5f3ff" : "#fff", color: on ? "#6d28d9" : "#475569",
    opacity: has ? 1 : 0.5,
  });
  const ours = scene.guide_text?.onscreen || scene.guide_text?.onscreen_original ? scene.guide_text : null;
  const koText = (ours?.onscreen_ko || "").trim();

  if (!open) {
    return (
      <div style={{ border: "1.5px solid #ddd6fe", background: "#faf5ff", borderRadius: 10, padding: "6px 10px" }}>
        <FoldHead open={open} onToggle={toggleOpen}>
          <strong style={{ fontSize: "0.85rem" }}>✨ 화면 강조 문구</strong>
          <span style={{ fontSize: "0.75rem", color: "#334155", marginLeft: 6 }}>{text.trim() ? `“${text.trim().replace(/\n/g, " / ")}”` : "없음"}</span>
        </FoldHead>
      </div>
    );
  }
  return (
    <div style={{ border: "1.5px solid #ddd6fe", background: "#faf5ff", borderRadius: 10, padding: "8px 10px", display: "flex", gap: 10, alignItems: "flex-start", flexWrap: "wrap" }}>
      {/* 미니 화면 미리보기 (위치·색·크기 감 잡기용) */}
      <div aria-hidden style={{ width: 54, height: 96, borderRadius: 6, background: "linear-gradient(#475569,#1e293b)", position: "relative", flexShrink: 0, overflow: "hidden" }}>
        {has && (
          <div style={{
            position: "absolute", left: 2, right: 2, top: pos === "top" ? "22%" : pos === "bottom" ? "58%" : "40%",
            textAlign: "center", color, fontWeight: 900, fontSize: Math.max(6, Math.round(size / 12)), lineHeight: 1.1,
            textShadow: "0 0 2px #000, 0 0 2px #000", whiteSpace: "pre-line", wordBreak: "keep-all",
          }}>{text.trim()}</div>
        )}
        <div style={{ position: "absolute", left: 6, right: 6, bottom: 12, height: 4, borderRadius: 2, background: "rgba(255,255,255,0.45)" }} title="자막 자리" />
      </div>

      <div style={{ flex: 1, minWidth: 220, display: "flex", flexDirection: "column", gap: 6 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <strong style={{ fontSize: "0.85rem", color: "#5b21b6" }}>✨ 화면 강조 문구</strong>
          <span style={{ fontSize: "0.72rem", color: "#64748b" }}>합치기 때 이 씬 동안만 화면에 나와요 · 비우면 없음</span>
          {busy && <span style={{ fontSize: "0.72rem", color: "#7c3aed" }}>저장 중…</span>}
          {saved && <span style={{ fontSize: "0.72rem", color: "#16a34a" }}>✅ 저장됨</span>}
          <button type="button" onClick={toggleOpen} style={{ marginLeft: "auto", border: "none", background: "none", color: "#5b21b6", fontSize: "0.72rem", fontWeight: 800, cursor: "pointer" }}>▲ 접기</button>
        </div>
        <textarea
          value={text}
          rows={text.includes("\n") ? 2 : 1}
          maxLength={60}
          disabled={disabled}
          placeholder="예) 3초 만에 끝  /  이 가격 실화?  (줄바꿈 가능)"
          onChange={(e) => setText(e.target.value)}
          onBlur={() => void save({ text })}
          style={{ padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.9rem", fontWeight: 700, resize: "vertical", fontFamily: "inherit" }}
        />
        {ours && (
          <div style={{ fontSize: "0.72rem", color: "#64748b", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
            <span>
              원본 화면 자막{ours.position ? ` (${ours.position})` : ""}:{" "}
              {ours.onscreen_original ? <>“{ours.onscreen_original}”</> : <>“{ours.onscreen}”</>}
              {koText && koText !== (ours.onscreen_original || "").trim() ? <> → 🇰🇷 <strong style={{ color: "#334155" }}>{koText}</strong></> : null}
            </span>
            {koText && (
              <button type="button" disabled={disabled || busy}
                title="원본 화면 자막의 한국어 번역을 이 칸에 넣어요 (넣은 뒤 우리 말투로 고쳐 쓰세요)"
                onClick={() => { const t = koText.slice(0, 60); setText(t); void save({ text: t }); }}
                style={{ padding: "2px 8px", borderRadius: 999, fontSize: "0.72rem", fontWeight: 800, border: "1px solid #a78bfa", background: "#f5f3ff", color: "#6d28d9", cursor: "pointer" }}>
                ⤵ 번역 넣기
              </button>
            )}
          </div>
        )}
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ display: "flex", gap: 4, alignItems: "center" }}>
            <span style={{ fontSize: "0.72rem", color: "#64748b" }}>위치</span>
            {POS.map((p) => (
              <button key={p.id} type="button" style={chip(pos === p.id)} disabled={disabled || busy || !has}
                onClick={() => { setPos(p.id); void save({ pos: p.id }); }}>{p.label}</button>
            ))}
          </span>
          <span style={{ display: "flex", gap: 4, alignItems: "center" }}>
            <span style={{ fontSize: "0.72rem", color: "#64748b" }}>색</span>
            {COLORS.map((c) => (
              <button key={c} type="button" aria-label={`색 ${c}`} disabled={disabled || busy || !has}
                onClick={() => { setColor(c); void save({ color: c }); }}
                style={{ width: 20, height: 20, borderRadius: "50%", background: c, cursor: has ? "pointer" : "default", opacity: has ? 1 : 0.5,
                  border: color === c ? "2.5px solid #6d28d9" : "1px solid #94a3b8" }} />
            ))}
          </span>
          <span style={{ display: "flex", gap: 4, alignItems: "center" }}>
            <span style={{ fontSize: "0.72rem", color: "#64748b" }}>크기</span>
            {SIZES.map((s) => (
              <button key={s.v} type="button" style={chip(size === s.v)} disabled={disabled || busy || !has}
                onClick={() => { setSize(s.v); void save({ size: s.v }); }}>{s.label}</button>
            ))}
          </span>
          {has && (
            <button type="button" disabled={disabled || busy} onClick={() => { setText(""); void save({ text: "" }); }}
              style={{ ...chip(false), opacity: 1, cursor: "pointer" }}>✕ 지우기</button>
          )}
        </div>
        {error && <div style={{ fontSize: "0.75rem", color: "#dc2626" }}>⚠️ {error}</div>}
      </div>
    </div>
  );
}
