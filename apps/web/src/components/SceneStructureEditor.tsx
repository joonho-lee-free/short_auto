import { useEffect, useState } from "react";

import { updateSceneStructure } from "../api";
import type { ProductionState, SupportingCharacter, VideoSceneItem } from "../types";
import { STUDIO_VISUAL_STYLES } from "../visualStyles";
import { IMAGE_MODELS, VIDEO_MODELS } from "./ModelSelectorModal";
import { allowedDurations, snapDuration } from "../pricing";
import { sceneLength } from "../narrationLength";

/** 영상 모델별로 실제 생성 가능한 길이(초) — 💳 요금표(config/model_pricing.json) 기준, 없으면 기존 규칙 */
export function allowedDurationsForModel(modelId: string): number[] {
  return allowedDurations(modelId);
}

/** 영상 생성에 쓸 길이 = 씬 길이 (머리글·수정 칸·비용 칸과 같은 값, narrationLength.sceneLength)
 *  나레이션이 있으면 실측(음성 후) 또는 예상(음성 전), 말 없는 씬은 영상 길이 칸 */
export function sceneVideoDuration(scene: VideoSceneItem): number {
  const L = sceneLength(scene);
  if (L.kind === "silent") return requestedVideoDuration(scene);
  return Math.max(1, Math.ceil(L.secs - 0.05));
}

/** 영상 길이 칸에 적은 값 (말 없는 씬일 때 씀) */
export function requestedVideoDuration(scene: VideoSceneItem): number {
  if (scene.video_duration && scene.video_duration > 0) return Math.round(scene.video_duration);
  return Math.max(4, Math.round(scene.target_duration));
}

const DURATION_CHOICES = [4, 5, 6, 8, 10];

/** 백엔드(characters.py)와 같은 규칙: 직접 지정이 있으면 그대로, 없으면 이름이 씬 글에 나오는 조연 */
export function charactersInScene(
  scene: Pick<VideoSceneItem, "title" | "narration" | "character_action" | "camera_action" | "character_ids">,
  cast: readonly SupportingCharacter[]
): SupportingCharacter[] {
  if (Array.isArray(scene.character_ids)) {
    const wanted = new Set(scene.character_ids);
    return cast.filter((c) => wanted.has(c.id));
  }
  const text = [scene.title, scene.narration, scene.character_action, scene.camera_action].join(" ");
  return cast.filter((c) => c.name && text.includes(c.name));
}

interface Draft {
  title: string;
  videoDuration: number;
  narration: string;
  characterAction: string;
  cameraAction: string;
  styleId: string;
  customStyle: string;
  charMode: "auto" | "manual";
  charIds: string[];
}

function draftFromScene(scene: VideoSceneItem, defaultStyleId: string): Draft {
  const styleId = scene.style_id || defaultStyleId || "vintage_anime";
  const preset = STUDIO_VISUAL_STYLES.find((s) => s.id === styleId);
  return {
    title: scene.title ?? "",
    videoDuration: requestedVideoDuration(scene),
    narration: scene.narration ?? "",
    characterAction: scene.character_action ?? "",
    cameraAction: scene.camera_action ?? "",
    styleId: preset ? styleId : "custom",
    customStyle: preset && preset.id !== "custom" ? "" : scene.style_hint ?? "",
    charMode: Array.isArray(scene.character_ids) ? "manual" : "auto",
    charIds: Array.isArray(scene.character_ids) ? [...scene.character_ids] : []
  };
}

function styleLabel(scene: VideoSceneItem, defaultStyleId: string): string {
  const id = scene.style_id || defaultStyleId;
  const preset = STUDIO_VISUAL_STYLES.find((s) => s.id === id);
  if (preset && preset.id !== "custom") return preset.label;
  return scene.style_hint ? `✍️ ${scene.style_hint.slice(0, 40)}` : "기본 스타일";
}

interface SceneStructureEditorProps {
  readonly projectId: string;
  readonly scene: VideoSceneItem;
  readonly videoModelId: string;
  readonly isStructured: boolean;
  readonly defaultStyleId: string;
  readonly supportingCharacters?: readonly SupportingCharacter[];
  readonly disabled: boolean;
  readonly onUpdated: (next: ProductionState) => void;
  readonly onScriptChanged?: () => void;
}

const labelStyle = { fontSize: "11px", fontWeight: "bold", color: "#334155", display: "block", marginBottom: "3px" } as const;
const inputStyle = {
  width: "100%",
  boxSizing: "border-box",
  padding: "6px 8px",
  borderRadius: "5px",
  border: "1px solid #cbd5e1",
  fontSize: "13px",
  fontFamily: "inherit",
  background: "#ffffff",
  color: "#0f172a"
} as const;

export function SceneStructureEditor({
  projectId,
  scene,
  videoModelId,
  isStructured,
  defaultStyleId,
  supportingCharacters = [],
  disabled,
  onUpdated,
  onScriptChanged
}: SceneStructureEditorProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState<Draft>(() => draftFromScene(scene, defaultStyleId));
  const [saving, setSaving] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isEditing) setDraft(draftFromScene(scene, defaultStyleId));
  }, [scene, defaultStyleId, isEditing]);

  const allowed = allowedDurationsForModel(videoModelId);
  const currentDur = sceneVideoDuration(scene);
  const modelWillUse = snapDuration(videoModelId, currentDur);
  const voiceSecs = scene.voice_duration ?? null;
  const narrationTooLong = voiceSecs !== null && voiceSecs > currentDur + 0.3;
  const sceneCast = charactersInScene(scene, supportingCharacters);
  const draftAutoCast = charactersInScene(
    {
      title: draft.title,
      narration: draft.narration,
      character_action: draft.characterAction,
      camera_action: draft.cameraAction,
      character_ids: null
    },
    supportingCharacters
  );

  async function save(opts: { forcePrompts?: boolean } = {}) {
    setError(null);
    setMessage(null);
    const preset = STUDIO_VISUAL_STYLES.find((s) => s.id === draft.styleId);
    const styleHint = draft.styleId === "custom" ? draft.customStyle.trim() : preset?.promptHint ?? "";
    const prevStyleId = scene.style_id || defaultStyleId;

    const narrationChanged = draft.narration.trim() !== (scene.narration ?? "").trim();
    const actionChanged = draft.characterAction.trim() !== (scene.character_action ?? "").trim();
    const cameraChanged = draft.cameraAction.trim() !== (scene.camera_action ?? "").trim();
    const styleChanged =
      draft.styleId !== prevStyleId || (draft.styleId === "custom" && styleHint !== (scene.style_hint ?? ""));
    const wasManual = Array.isArray(scene.character_ids);
    const prevIds = wasManual ? [...(scene.character_ids ?? [])].sort().join(",") : "";
    const charsChanged =
      draft.charMode === "manual" ? !wasManual || [...draft.charIds].sort().join(",") !== prevIds : wasManual;
    const rebuildPrompts = Boolean(opts.forcePrompts) || actionChanged || cameraChanged || styleChanged || charsChanged;
    const rebuildVoice = narrationChanged && isStructured;
    // ✏️ 직접 고친 자막이 있는데 나레이션을 바꾸면: 고친 자막 유지 / 새 나레이션으로 자동 다시 나누기
    const keepSubtitles =
      narrationChanged && scene.subtitle_state === "manual"
        ? window.confirm(
            "이 씬은 자막을 직접 고쳐 뒀어요.\n\n[확인] 고친 자막 그대로 유지 (새 나레이션과 글자가 다를 수 있어요)\n[취소] 새 나레이션으로 자동 다시 나누기"
          )
        : false;

    const steps: string[] = [];
    if (rebuildVoice) steps.push("이 씬 음성 다시 만드는 중");
    if (rebuildPrompts) steps.push("이미지·영상 프롬프트 다시 만드는 중");
    setSaving(steps.length ? `⏳ ${steps.join(" · ")}...` : "⏳ 저장 중...");

    try {
      const updated = await updateSceneStructure(projectId, scene.scene_id, {
        title: draft.title,
        video_duration: draft.videoDuration,
        narration: draft.narration,
        character_action: draft.characterAction,
        camera_action: draft.cameraAction,
        style_id: draft.styleId,
        style_hint: styleHint || undefined,
        ...(draft.charMode === "manual" ? { character_ids: draft.charIds } : { auto_characters: wasManual }),
        rebuild_prompts: rebuildPrompts,
        rebuild_voice: rebuildVoice,
        keep_subtitles: keepSubtitles
      });
      onUpdated(updated);
      onScriptChanged?.();
      setIsEditing(false);
      const done: string[] = ["저장 완료"];
      if (rebuildVoice) done.push("음성 갱신");
      if (rebuildPrompts) done.push("프롬프트 갱신 (이미지/영상은 다시 생성해 주세요)");
      if (narrationChanged && !isStructured) done.push("※ 줄글 대본 프로젝트라 음성은 전체 음성 생성 때 반영");
      setMessage(`✅ ${done.join(" · ")}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "씬 저장 실패");
    } finally {
      setSaving(null);
    }
  }

  if (!isEditing) {
    return (
      <div style={{ background: "#f8fafc", border: "1px solid #cbd5e1", padding: "0.7rem 0.9rem", borderRadius: "6px", color: "#0f172a", display: "flex", flexDirection: "column", gap: "6px" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
            <strong style={{ fontSize: "14px" }}>{scene.title || `씬 ${scene.scene_id}`}</strong>
            <span style={{ fontSize: "12px", background: "#e0e7ff", color: "#3730a3", padding: "1px 7px", borderRadius: "4px" }}>
              🎞️ 영상 {currentDur}초{modelWillUse !== currentDur ? ` → 이 모델은 ${modelWillUse}초로 생성` : ""}
            </span>
            <span style={{ fontSize: "12px", background: "#fae8ff", color: "#86198f", padding: "1px 7px", borderRadius: "4px" }}>
              🎨 {styleLabel(scene, defaultStyleId)}
            </span>
            {(scene.image_model || scene.video_model) && (
              <span style={{ fontSize: "12px", background: "#e0f2fe", color: "#075985", padding: "1px 7px", borderRadius: "4px" }}>
                🖼️ {IMAGE_MODELS.find((m) => m.id === scene.image_model)?.name ?? scene.image_model ?? "-"} · 🎬{" "}
                {VIDEO_MODELS.find((m) => m.id === scene.video_model)?.name ?? scene.video_model ?? "-"}
              </span>
            )}
            {narrationTooLong && (
              <span style={{ fontSize: "11px", background: "#fef3c7", color: "#b45309", padding: "1px 7px", borderRadius: "4px" }}>
                나레이션 {voiceSecs?.toFixed(1)}초 &gt; 영상 {currentDur}초 (영상이 느려짐)
              </span>
            )}
          </div>
          <button
            type="button"
            className="secondary-button"
            disabled={disabled}
            onClick={() => {
              setDraft(draftFromScene(scene, defaultStyleId));
              setMessage(null);
              setIsEditing(true);
            }}
            style={{ fontSize: "12px", padding: "3px 10px" }}
          >
            ✏️ 씬 수정
          </button>
        </div>

        <div style={{ fontSize: "0.92rem" }}>
          🎙️ <strong>나레이션:</strong> <em>"{scene.narration}"</em>
          {voiceSecs !== null && <span className="muted" style={{ fontSize: "12px" }}> ({voiceSecs.toFixed(1)}초)</span>}
        </div>
        {scene.voice_url && (
          <audio controls preload="none" src={`${scene.voice_url}?t=${voiceSecs ?? 0}`} style={{ height: "30px", width: "100%", maxWidth: "420px" }} />
        )}
        {scene.character_action ? (
          <div style={{ fontSize: "13px", color: "#334155" }}>🖼️ <strong>이미지용 (시작 이미지):</strong> {scene.character_action}</div>
        ) : null}
        {scene.camera_action ? (
          <div style={{ fontSize: "13px", color: "#334155" }}>🎥 <strong>영상용 (움직임):</strong> {scene.camera_action}</div>
        ) : null}
        {supportingCharacters.length > 0 && (
          <div style={{ fontSize: "12.5px", color: "#0f766e" }}>
            🎭 <strong>등장 조연{Array.isArray(scene.character_ids) ? " (직접 지정)" : " (이름 자동)"}:</strong>{" "}
            {sceneCast.length ? sceneCast.map((c) => c.name).join(", ") : "없음"}
          </div>
        )}
        {message && <div style={{ fontSize: "12px", color: "#15803d" }}>{message}</div>}
      </div>
    );
  }

  const isBusy = Boolean(saving) || disabled;
  return (
    <div style={{ background: "#ffffff", border: "1.5px solid #2563eb", padding: "0.85rem 1rem", borderRadius: "8px", color: "#0f172a", display: "flex", flexDirection: "column", gap: "0.6rem" }}>
      <strong style={{ color: "#1d4ed8", fontSize: "13px" }}>✏️ Scene {scene.scene_id} 수정</strong>

      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)", gap: "0.6rem" }}>
        <label>
          <span style={labelStyle}>1. 제목</span>
          <input style={inputStyle} value={draft.title} disabled={isBusy} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
        </label>
        <label>
          <span style={labelStyle} title="나레이션이 있으면 씬 길이는 나레이션에 맞춰요. 이 칸은 말 없는 씬일 때 쓰여요.">영상 길이 (말 없을 때)</span>
          <select
            style={inputStyle}
            value={draft.videoDuration}
            disabled={isBusy}
            onChange={(e) => setDraft({ ...draft, videoDuration: Number(e.target.value) })}
          >
            {Array.from(new Set([...DURATION_CHOICES, ...allowed, draft.videoDuration])).sort((a, b) => a - b).map((d) => (
              <option key={d} value={d}>
                {d}초{allowed.includes(d) ? "" : " (현재 영상 모델 미지원)"}
              </option>
            ))}
          </select>
        </label>
      </div>

      <label>
        <span style={labelStyle}>
          2. 나레이션 (성우 더빙 + 자막) · 🎙️ {sceneLength(scene, draft.narration).label}
        </span>
        <textarea rows={2} style={inputStyle} value={draft.narration} disabled={isBusy} onChange={(e) => setDraft({ ...draft, narration: e.target.value })} />
      </label>

      <label>
        <span style={labelStyle}>3. 🖼️ 이미지용 — 멈춰 있는 한 장면 (인물·자세·표정·장소·구도·조명·분위기)</span>
        <textarea rows={2} style={inputStyle} value={draft.characterAction} disabled={isBusy} onChange={(e) => setDraft({ ...draft, characterAction: e.target.value })} />
      </label>

      <label>
        <span style={labelStyle}>4. 🎥 영상용 — 그 이미지에서 움직이는 것 (카메라 움직임·인물/자연 동작)</span>
        <textarea rows={2} style={inputStyle} value={draft.cameraAction} disabled={isBusy} onChange={(e) => setDraft({ ...draft, cameraAction: e.target.value })} />
      </label>

      <div>
        <span style={labelStyle}>5. 스타일</span>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
          {STUDIO_VISUAL_STYLES.map((st) => {
            const selected = st.id === draft.styleId;
            return (
              <button
                key={st.id}
                type="button"
                disabled={isBusy}
                onClick={() => setDraft({ ...draft, styleId: st.id })}
                style={{
                  fontSize: "12px",
                  padding: "4px 9px",
                  borderRadius: "6px",
                  cursor: "pointer",
                  background: selected ? "#6366f1" : "#f1f5f9",
                  color: selected ? "#ffffff" : "#334155",
                  border: selected ? "1.5px solid #4338ca" : "1px solid #cbd5e1",
                  fontWeight: selected ? "bold" : "normal"
                }}
              >
                {st.label}
              </button>
            );
          })}
        </div>
        {draft.styleId === "custom" && (
          <input
            style={{ ...inputStyle, marginTop: "6px" }}
            value={draft.customStyle}
            disabled={isBusy}
            placeholder="원하는 스타일 (예: 90s VHS camcorder style, warm film grain)"
            onChange={(e) => setDraft({ ...draft, customStyle: e.target.value })}
          />
        )}
      </div>

      {supportingCharacters.length > 0 && (
        <div>
          <span style={labelStyle}>등장 조연 (같은 얼굴·옷으로 고정)</span>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", alignItems: "center" }}>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => setDraft({ ...draft, charMode: "auto" })}
              style={{
                fontSize: "12px",
                padding: "4px 9px",
                borderRadius: "6px",
                cursor: "pointer",
                background: draft.charMode === "auto" ? "#0d9488" : "#f1f5f9",
                color: draft.charMode === "auto" ? "#ffffff" : "#334155",
                border: draft.charMode === "auto" ? "1.5px solid #0f766e" : "1px solid #cbd5e1"
              }}
              title="씬 글에 조연 이름이 나오면 자동으로 등장"
            >
              🔤 이름으로 자동 {draft.charMode === "auto" ? `(${draftAutoCast.map((c) => c.name).join(", ") || "없음"})` : ""}
            </button>
            {supportingCharacters.map((c) => {
              const on = draft.charMode === "manual" && draft.charIds.includes(c.id);
              return (
                <button
                  key={c.id}
                  type="button"
                  disabled={isBusy}
                  onClick={() => {
                    const base = draft.charMode === "manual" ? draft.charIds : draftAutoCast.map((x) => x.id);
                    const next = base.includes(c.id) ? base.filter((i) => i !== c.id) : [...base, c.id];
                    setDraft({ ...draft, charMode: "manual", charIds: next });
                  }}
                  style={{
                    fontSize: "12px",
                    padding: "4px 9px",
                    borderRadius: "6px",
                    cursor: "pointer",
                    background: on ? "#14b8a6" : "#f1f5f9",
                    color: on ? "#ffffff" : "#334155",
                    border: on ? "1.5px solid #0f766e" : "1px solid #cbd5e1",
                    fontWeight: on ? "bold" : "normal"
                  }}
                >
                  {on ? "✓ " : ""}🎭 {c.name}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <p className="muted" style={{ fontSize: "11.5px", margin: 0 }}>
        6. 화면비는 프로젝트 단위로 위쪽 스타일 바에서 정합니다. 나레이션을 바꾸면 이 씬 음성만, 행동·카메라·스타일을 바꾸면 이 씬 프롬프트만 다시 만듭니다.
      </p>

      {error && <div style={{ fontSize: "12px", color: "#b91c1c" }}>⚠️ {error}</div>}

      <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end", flexWrap: "wrap" }}>
        <button type="button" className="secondary-button" disabled={isBusy} onClick={() => setIsEditing(false)} style={{ fontSize: "12px", padding: "5px 10px" , width: "auto", flex: "0 0 auto" }}>
          취소
        </button>
        <button type="button" className="secondary-button" disabled={isBusy} onClick={() => save({ forcePrompts: true })} style={{ fontSize: "12px", padding: "5px 10px" , width: "auto", flex: "0 0 auto" }}>
          ✨ 저장 + 프롬프트 새로 만들기
        </button>
        <button type="button" className="primary-button" disabled={isBusy} onClick={() => save()} style={{ fontSize: "12px", padding: "5px 12px" , width: "auto", flex: "0 0 auto" }}>
          {saving ?? "💾 저장"}
        </button>
      </div>
    </div>
  );
}
