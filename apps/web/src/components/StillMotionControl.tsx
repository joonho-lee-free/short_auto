import { useState } from "react";
import { stillMotionApi } from "../api";
import type { ProductionState, VideoSceneItem } from "../types";

/** 🖼️ 이미지로 움직이기 (무료) — 시작 이미지를 천천히 움직여 이 씬 영상으로 + 화면 고르기(🖼️ 이미지 무빙 / 🎬 영상) */
export const MOTION_OPTIONS: { key: string; label: string }[] = [
  { key: "zoom_in", label: "🔍 천천히 줌 인" },
  { key: "zoom_out", label: "🔭 천천히 줌 아웃" },
  { key: "pan_lr", label: "➡️ 왼쪽→오른쪽" },
  { key: "pan_rl", label: "⬅️ 오른쪽→왼쪽" },
  { key: "pan_tb", label: "⬇️ 위→아래" },
  { key: "pan_bt", label: "⬆️ 아래→위" },
  { key: "push", label: "🎯 다가가기" },
  { key: "crash_zoom", label: "⚡ 빠른 줌 (강조)" },
  { key: "zoom_pan_lr", label: "🔍➡️ 확대하며 오른쪽으로" },
  { key: "zoom_pan_rl", label: "🔍⬅️ 확대하며 왼쪽으로" },
  { key: "shake", label: "📷 손떨림" },
  { key: "still", label: "⏸️ 정지" },
];

export function StillMotionControl({ projectId, scene, disabled, onUpdated }: {
  projectId: string;
  scene: VideoSceneItem;
  disabled?: boolean;
  onUpdated: (next: ProductionState) => void;
}) {
  const info = scene.still_motion ?? null;
  const [motion, setMotion] = useState(info?.motion ?? "zoom_in");
  const [strength, setStrength] = useState(info?.strength ?? "normal");
  const [focus, setFocus] = useState(info?.focus ?? "center");
  const focusable = ["zoom_in", "zoom_out", "crash_zoom"].includes(motion);
  const [busy, setBusy] = useState<"" | "make" | "choose">("");
  const [error, setError] = useState<string | null>(null);
  const hasStart = Boolean(scene.start_image_url);
  const choice = info?.choice ?? null;

  async function make() {
    setBusy("make");
    setError(null);
    try {
      onUpdated(await stillMotionApi.make(projectId, scene.scene_id, motion, strength, focusable ? focus : "center"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "이미지 무빙을 만들지 못했어요");
    } finally {
      setBusy("");
    }
  }
  async function choose(next: "motion" | "video") {
    if (next === choice) return;
    setBusy("choose");
    setError(null);
    try {
      onUpdated(await stillMotionApi.choose(projectId, scene.scene_id, next));
    } catch (e) {
      setError(e instanceof Error ? e.message : "화면을 바꾸지 못했어요");
    } finally {
      setBusy("");
    }
  }

  const sel = { fontSize: "12px", padding: "4px 6px", borderRadius: "6px", border: "1px solid #cbd5e1", background: "#fff" } as const;
  const chip = (on: boolean) => ({
    fontSize: "12px", padding: "4px 10px", borderRadius: "999px", fontWeight: 700, cursor: "pointer",
    border: `1.5px solid ${on ? "#0d9488" : "#cbd5e1"}`, background: on ? "#0d9488" : "#fff", color: on ? "#fff" : "#334155",
  }) as const;

  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", alignItems: "center", padding: "6px 8px", borderRadius: "8px",
      background: "#f0fdfa", border: "1px dashed #5eead4", width: "100%", boxSizing: "border-box" }}>
      <span style={{ fontSize: "12px", fontWeight: 800, color: "#0f766e" }}>🖼️ 이미지로 움직이기 (무료)</span>
      <select style={sel} value={motion} disabled={!hasStart || busy !== ""} onChange={(e) => setMotion(e.target.value)}>
        {MOTION_OPTIONS.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
      </select>
      <select style={sel} value={strength} disabled={!hasStart || busy !== "" || motion === "still"} onChange={(e) => setStrength(e.target.value)}>
        <option value="weak">약하게</option>
        <option value="normal">보통</option>
        <option value="strong">강하게</option>
      </select>
      {focusable && (
        <select style={sel} value={focus} disabled={!hasStart || busy !== ""} onChange={(e) => setFocus(e.target.value)} title="어디를 향해 확대·축소할지">
          <option value="center">가운데로</option>
          <option value="top">위(얼굴)로</option>
          <option value="bottom">아래로</option>
          <option value="left">왼쪽으로</option>
          <option value="right">오른쪽으로</option>
        </select>
      )}
      <button type="button" className="secondary-button" disabled={!hasStart || busy !== "" || disabled}
        onClick={() => void make()}
        title={hasStart ? "시작 이미지를 천천히 움직여 씬 길이만큼 영상으로 만들어요 (크레딧 0 · 몇 초)" : "시작 이미지가 있어야 만들 수 있어요"}
        style={{ width: "auto", fontSize: "12px", padding: "4px 10px", borderColor: "#0d9488", color: "#0f766e", fontWeight: 700 }}>
        {busy === "make" ? "⏳ 만드는 중…" : info?.has_motion ? "🔄 다시 만들기" : "▶ 만들기"}
      </button>
      {!hasStart && <span style={{ fontSize: "11px", color: "#94a3b8" }}>시작 이미지를 먼저 만들어 주세요</span>}
      {info?.stale && <span style={{ fontSize: "11px", color: "#b45309", fontWeight: 700 }}>⚠️ 시작 이미지가 바뀌었어요 → 다시 만들기</span>}
      {(info?.has_motion || info?.has_video) && (
        <span style={{ display: "inline-flex", gap: "4px", alignItems: "center", marginLeft: "auto" }}>
          <span style={{ fontSize: "12px", color: "#475569", fontWeight: 700 }}>합칠 화면:</span>
          <button type="button" style={{ ...chip(choice === "motion"), opacity: info?.has_motion ? 1 : 0.4 }} disabled={!info?.has_motion || busy !== "" || disabled}
            onClick={() => void choose("motion")} title="시작 이미지 무빙 영상으로 합쳐요">🖼️ 이미지 무빙</button>
          <button type="button" style={{ ...chip(choice === "video"), opacity: info?.has_video ? 1 : 0.4 }} disabled={!info?.has_video || busy !== "" || disabled}
            onClick={() => void choose("video")} title="🎬 비디오 생성(AI)·원본·템플릿 영상으로 합쳐요">🎬 영상</button>
        </span>
      )}
      {error && <div style={{ flexBasis: "100%", fontSize: "12px", color: "#b91c1c" }}>⚠️ {error}</div>}
    </div>
  );
}

/** 영상 없는 씬 전부 이미지 무빙으로 (움직임은 번갈아 자동) */
export function StillMotionBulkButton({ projectId, scenes, disabled, onUpdated }: {
  projectId: string;
  scenes: readonly VideoSceneItem[];
  disabled?: boolean;
  onUpdated: (next: ProductionState) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const targets = scenes.filter((s) => s.start_image_url && !s.generated_video_url && !s.still_motion?.has_video);
  return (
    <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
      <button type="button" className="secondary-button" disabled={disabled || busy || targets.length === 0}
        onClick={async () => {
          setBusy(true);
          setMsg(null);
          try {
            const res = await stillMotionApi.missing(projectId);
            onUpdated(res);
            setMsg(`✅ 씬 ${res.still_motion_done.length}개를 이미지 무빙으로 만들었어요 (크레딧 0)`);
          } catch (e) {
            setMsg(`⚠️ ${e instanceof Error ? e.message : "만들지 못했어요"}`);
          } finally {
            setBusy(false);
          }
        }}
        title="시작 이미지는 있는데 영상이 없는 씬을 전부 이미지 무빙(줌 인·좌우 이동 등 번갈아)으로 만들어요. 크레딧 0"
        style={{ width: "auto", borderColor: "#0d9488", color: "#0f766e", fontWeight: 700 }}>
        {busy ? "⏳ 이미지 무빙 만드는 중…" : `🖼️ 영상 없는 씬 전부 이미지 무빙으로 (${targets.length}개 · 무료)`}
      </button>
      {msg && <span style={{ fontSize: "12px", color: msg.startsWith("⚠️") ? "#b91c1c" : "#047857" }}>{msg}</span>}
    </div>
  );
}

/** 🖼️ 전체 씬 이미지로 움직이기 (무료): 씬마다 움직임 자동 → 이미지 무빙 → 나레이션 + 자막 미리보기. AI 영상 있는 씬은 그대로. */
export function StillMotionAllButton({ projectId, scenes, disabled, onUpdated }: {
  projectId: string;
  scenes: readonly VideoSceneItem[];
  disabled?: boolean;
  onUpdated: (next: ProductionState) => void;
}) {
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [speed, setSpeed] = useState(() => { try { return localStorage.getItem("stillMotionAllSpeed") || "normal"; } catch { return "normal"; } });
  const pickSpeed = (v: string) => { setSpeed(v); try { localStorage.setItem("stillMotionAllSpeed", v); } catch { /* 무시 */ } };
  const run = async () => {
    setBusy(true);
    let prev = "";
    let done = 0;
    const skipped: string[] = [];
    try {
      for (const [i, sc] of scenes.entries()) {
        setMsg(`⏳ 씬 ${i + 1}/${scenes.length} 처리 중… (음성 → 움직임 → 자막 미리보기)`);
        const r = await stillMotionApi.auto(projectId, sc.scene_id, prev, i, speed);
        onUpdated(r.state);
        if (r.result.motion) { prev = r.result.motion; done += 1; } else skipped.push(`씬 ${sc.scene_id}(${r.result.skipped})`);
      }
      setMsg(`✅ ${done}개 씬 완료 (크레딧 0) — 아래 [전체 씬 합치기]에서 확인하고 마무리하세요${skipped.length ? ` · 건너뜀: ${skipped.join(", ")}` : ""}`);
    } catch (e) {
      setMsg(`⚠️ ${e instanceof Error ? e.message : "만들지 못했어요"}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "4px", width: "100%" }}>
      <div style={{ display: "flex", gap: "6px", alignItems: "stretch" }}>
      <select value={speed} onChange={(e) => pickSpeed(e.target.value)} disabled={busy} title="전체 씬 움직임 속도 (씬 카드에서 씬마다 따로 바꿀 수 있어요)"
        style={{ borderRadius: "8px", border: "1px solid #0d9488", padding: "0 8px", fontWeight: 700, color: "#0f766e" }}>
        <option value="weak">🐢 느리게</option>
        <option value="normal">보통</option>
        <option value="strong">🐇 빠르게</option>
      </select>
      <button type="button" className="primary-button" disabled={disabled || busy || scenes.length === 0} onClick={() => void run()}
        title="씬마다 상황에 맞는 움직임(줌·이동·빠른 줌 등)을 자동으로 골라 무료로 만들고, 나레이션 + 자막까지 입혀요. AI 영상이 있는 씬은 그대로 둬요."
        style={{ flex: 1, background: "#0d9488", border: "none", fontWeight: "bold", color: "#fff" }}>
        {busy ? "⏳ 이미지로 움직이는 중…" : "🖼️ 전체 씬 이미지로 움직이기 (무료) → 나레이션 + 자막까지"}
      </button>
      </div>
      {msg && <span style={{ fontSize: "12px", color: msg.startsWith("⚠️") ? "#b91c1c" : "#047857" }}>{msg}</span>}
    </div>
  );
}
