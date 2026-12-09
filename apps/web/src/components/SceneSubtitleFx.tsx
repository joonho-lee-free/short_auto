import { useState } from "react";

import { sceneSubtitleFxApi, type SceneSubtitleFx as Fx } from "../api";
import type { ProductionState, VideoSceneItem } from "../types";

/**
 * 🎬 이 씬만 자막 효과 다르게 — 등장 효과 · 강조 색 · 숫자 자동 강조.
 * "전체 따름" = 💬 자막 설정 값 그대로. 자동 / 템플릿 / 쇼핑쇼츠 씬 카드 공통.
 */
interface Props {
  readonly projectId: string;
  readonly scene: VideoSceneItem;
  readonly disabled?: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

const ANIMS: readonly { id: "" | "none" | "pop" | "word"; label: string }[] = [
  { id: "", label: "전체 따름" },
  { id: "none", label: "그대로" },
  { id: "pop", label: "💥 톡 튀어나오기" },
  { id: "word", label: "🔤 단어씩 나타나기" },
];

export function hasSceneFx(scene: VideoSceneItem): boolean {
  const fx = scene.subtitle_fx;
  return !!fx && Object.keys(fx).length > 0;
}

export function SceneSubtitleFx({ projectId, scene, disabled, onUpdated }: Props) {
  const fx: Fx = scene.subtitle_fx ?? {};
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (next: Fx) => {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await sceneSubtitleFxApi.set(projectId, scene.scene_id, next));
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장 실패");
    } finally {
      setBusy(false);
    }
  };
  const patch = (p: Partial<Record<keyof Fx, Fx[keyof Fx] | undefined>>) => {
    const next: Record<string, unknown> = { ...fx, ...p };
    Object.keys(next).forEach((k) => (next[k] === undefined || next[k] === "") && delete next[k]);
    void save(next as Fx);
  };
  const off = disabled || busy;
  const chip = (on: boolean) => ({
    padding: "3px 9px",
    fontSize: "12px",
    borderRadius: "999px",
    border: on ? "1px solid #7c3aed" : "1px solid #cbd5e1",
    background: on ? "#ede9fe" : "#fff",
    color: on ? "#5b21b6" : "#334155",
    fontWeight: on ? 700 : 500,
    cursor: off ? "default" : "pointer",
  });
  const custom = hasSceneFx(scene);

  return (
    <div style={{ border: `1px dashed ${custom ? "#7c3aed" : "#cbd5e1"}`, borderRadius: "8px", padding: "8px 10px", background: custom ? "#faf5ff" : "#f8fafc", display: "flex", flexDirection: "column", gap: "6px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <b style={{ fontSize: "12px", color: "#5b21b6" }}>💥 이 씬만 자막 효과 {custom ? "· 따로 설정됨" : ""}</b>
        <span style={{ fontSize: "11px", color: "#64748b" }}>"전체 따름"은 💬 자막 설정 그대로 · 바꾸면 이 씬만 다시 합쳐져요</span>
        {busy && <span style={{ fontSize: "11px", color: "#7c3aed" }}>⏳ 적용 중…</span>}
        {custom && (
          <button type="button" disabled={off} onClick={() => void save({})} style={{ ...chip(false), marginLeft: "auto" }} title="이 씬도 전체 자막 설정을 따르게">
            ↩️ 전체 따름으로
          </button>
        )}
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
        <span style={{ fontSize: "12px", color: "#475569", width: "62px" }}>등장 효과</span>
        {ANIMS.map((a) => (
          <button key={a.id || "inherit"} type="button" disabled={off} style={chip((fx.animation ?? "") === a.id)} onClick={() => patch({ animation: a.id || undefined })}>
            {a.label}
          </button>
        ))}
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
        <span style={{ fontSize: "12px", color: "#475569", width: "62px" }}>강조 색</span>
        <button type="button" disabled={off} style={chip(!fx.highlight_color)} onClick={() => patch({ highlight_color: undefined })}>
          전체 따름
        </button>
        <label style={{ ...chip(!!fx.highlight_color), display: "inline-flex", alignItems: "center", gap: "4px" }} title="이 씬 강조 단어 색">
          <input
            type="color"
            disabled={off}
            value={fx.highlight_color ?? "#FFE14D"}
            onChange={(e) => patch({ highlight_color: e.target.value.toUpperCase() })}
            style={{ width: "22px", height: "18px", border: "none", padding: 0, background: "none" }}
          />
          이 씬 색
        </label>
        <span style={{ fontSize: "12px", color: "#475569", marginLeft: "8px" }}>숫자 자동 강조</span>
        {([["전체 따름", undefined], ["켬", true], ["끔", false]] as const).map(([label, v]) => (
          <button key={label} type="button" disabled={off} style={chip(fx.auto_highlight === v)} onClick={() => patch({ auto_highlight: v })}>
            {label}
          </button>
        ))}
      </div>
      {error && <span style={{ fontSize: "12px", color: "#b91c1c" }}>⚠️ {error}</span>}
    </div>
  );
}

/**
 * 💬 자막 설정(전체) 안에서 씬별로 등장 효과 고르기 — 씬 카드 ✏️ 자막 고치기의 💥 칸과 같은 값.
 */
export function SceneFxTable({ projectId, scenes, onUpdated }: { readonly projectId: string; readonly scenes: readonly VideoSceneItem[]; readonly onUpdated: (next: ProductionState) => void }) {
  const [open, setOpen] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const custom = scenes.filter(hasSceneFx);

  const setAnim = async (sc: VideoSceneItem, anim: string) => {
    const next: Record<string, unknown> = { ...(sc.subtitle_fx ?? {}) };
    if (anim) next.animation = anim;
    else delete next.animation;
    setBusyId(sc.scene_id);
    setError(null);
    try {
      onUpdated(await sceneSubtitleFxApi.set(projectId, sc.scene_id, next as Fx));
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장 실패");
    } finally {
      setBusyId(null);
    }
  };
  const resetAll = async () => {
    for (const sc of custom) {
      setBusyId(sc.scene_id);
      try {
        onUpdated(await sceneSubtitleFxApi.set(projectId, sc.scene_id, {}));
      } catch (err) {
        setError(err instanceof Error ? err.message : "저장 실패");
        break;
      }
    }
    setBusyId(null);
  };
  if (scenes.length === 0) return null;
  const label = (sc: VideoSceneItem) => {
    const a = sc.subtitle_fx?.animation;
    return a ? ANIMS.find((x) => x.id === a)?.label ?? a : "전체 따름";
  };

  return (
    <div style={{ marginLeft: "72px", display: "flex", flexDirection: "column", gap: "6px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          style={{ fontSize: "12px", padding: "3px 10px", borderRadius: "999px", border: "1px solid #a78bfa", background: open ? "#4c1d95" : "#2e1065", color: "#ede9fe", fontWeight: 700, cursor: "pointer" }}
        >
          🎬 씬별로 다르게 {custom.length > 0 ? `· ${custom.length}개 씬 따로` : "· 지금은 전부 위 설정"} {open ? "▲" : "▼"}
        </button>
        <span style={{ fontSize: "11px", color: "#94a3b8" }}>위 버튼 = 전체 씬 기본값 · 여기서 고른 씬만 다르게 (씬 카드 ✏️ 자막 고치기에서도 바꿀 수 있어요)</span>
      </div>
      {open && (
        <div style={{ display: "flex", flexDirection: "column", gap: "4px", background: "rgba(76,29,149,0.25)", border: "1px solid #6d28d9", borderRadius: "8px", padding: "8px" }}>
          {scenes.map((sc) => {
            const cur = sc.subtitle_fx?.animation ?? "";
            return (
              <div key={sc.scene_id} style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
                <span style={{ fontSize: "12px", color: "#e2e8f0", width: "150px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={sc.narration}>
                  씬 {sc.scene_id} · {(sc.title || sc.narration || "").slice(0, 12)}
                </span>
                {ANIMS.map((a) => (
                  <button
                    key={a.id || "inherit"}
                    type="button"
                    disabled={busyId !== null}
                    onClick={() => void setAnim(sc, a.id)}
                    style={{
                      fontSize: "11.5px",
                      padding: "2px 8px",
                      borderRadius: "999px",
                      border: cur === a.id ? "1px solid #c4b5fd" : "1px solid #475569",
                      background: cur === a.id ? "#7c3aed" : "transparent",
                      color: cur === a.id ? "#fff" : "#cbd5e1",
                      fontWeight: cur === a.id ? 700 : 500,
                      cursor: busyId !== null ? "default" : "pointer",
                    }}
                  >
                    {a.label}
                  </button>
                ))}
                {busyId === sc.scene_id && <span style={{ fontSize: "11px", color: "#c4b5fd" }}>⏳</span>}
                {sc.subtitle_fx?.highlight_color && <span style={{ fontSize: "11px", color: sc.subtitle_fx.highlight_color }} title="이 씬 강조 색 (씬 카드에서 바꿈)">● 강조색 따로</span>}
              </div>
            );
          })}
          {custom.length > 0 && (
            <button type="button" disabled={busyId !== null} onClick={() => void resetAll()} style={{ alignSelf: "flex-start", fontSize: "11.5px", padding: "3px 10px", borderRadius: "999px", border: "1px solid #94a3b8", background: "transparent", color: "#e2e8f0", cursor: "pointer" }}>
              ↩️ 전부 위 설정 따르기
            </button>
          )}
          {error && <span style={{ fontSize: "12px", color: "#fca5a5" }}>⚠️ {error}</span>}
          <span style={{ fontSize: "11px", color: "#94a3b8" }}>지금 보이는 효과: {scenes.map((s) => `${s.scene_id}:${label(s).replace(/^[^가-힣]+/, "")}`).join(" · ")}</span>
        </div>
      )}
    </div>
  );
}
