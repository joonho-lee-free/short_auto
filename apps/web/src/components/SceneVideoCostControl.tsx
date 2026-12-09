import { useState } from "react";

import {
  allowedDurations,
  CREDIT_LOCKS,
  estimateCost,
  formatCredits,
  updateSceneVideoSettings,
  type CreditUsageSummary,
  type PricingConfig
} from "../pricing";
import type { ProductionState, VideoSceneItem } from "../types";
import { VIDEO_MODELS } from "./ModelSelectorModal";
import { sceneVideoDuration } from "./SceneStructureEditor";
import { sceneLength } from "../narrationLength";

interface SceneVideoCostControlProps {
  readonly projectId: string;
  readonly scene: VideoSceneItem;
  /** 프로젝트 기본 영상 모델 (씬에 지정이 없을 때) */
  readonly defaultModel: string;
  readonly pricing: PricingConfig | null;
  readonly usage: CreditUsageSummary | null;
  readonly disabled?: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

const selectStyle = {
  padding: "3px 6px",
  borderRadius: "5px",
  border: "1px solid #cbd5e1",
  background: "#ffffff",
  color: "#0f172a",
  fontSize: "12px"
} as const;

/** 💳 씬 카드: 이 씬의 영상 모델 · 길이 선택 + 예상 비용 + 이 씬 실제 사용 */
export function SceneVideoCostControl({
  projectId,
  scene,
  defaultModel,
  pricing,
  usage,
  disabled,
  onUpdated
}: SceneVideoCostControlProps) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const unit = pricing?.unit || "크레딧";
  const model = scene.video_model || defaultModel;
  const duration = sceneVideoDuration(scene);
  const len = sceneLength(scene);
  const { billedDuration, credits } = estimateCost(model, duration, pricing);
  const allowed = allowedDurations(model, pricing);
  const durationOptions = allowed.includes(duration) ? allowed : [...allowed, duration].sort((a, b) => a - b);
  const usedCount = usage?.per_scene_count[String(scene.scene_id)] ?? 0;
  const usedCredits = usage?.per_scene[String(scene.scene_id)] ?? 0;

  async function save(patch: { video_model?: string; video_duration?: number }) {
    setSaving(true);
    setError(null);
    try {
      onUpdated(await updateSceneVideoSettings(projectId, scene.scene_id, patch));
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장 실패");
    } finally {
      setSaving(false);
    }
  }

  const busy = Boolean(disabled) || saving;
  const defaultName = VIDEO_MODELS.find((m) => m.id === defaultModel)?.name ?? defaultModel;

  return (
    <div
      aria-label={`Scene ${scene.scene_id} 영상 모델과 예상 비용`}
      style={{
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        gap: "8px",
        background: "#fefce8",
        border: "1px solid #fde68a",
        borderRadius: "6px",
        padding: "6px 10px",
        fontSize: "12px",
        color: "#0f172a"
      }}
    >
      <label style={{ display: "inline-flex", alignItems: "center", gap: "4px" }}>
        🎬 영상 모델
        <select
          aria-label="이 씬 영상 모델"
          style={selectStyle}
          disabled={busy}
          value={scene.video_model ?? ""}
          onChange={(e) => save({ video_model: e.target.value })}
        >
          <option value="">기본 ({defaultName})</option>
          {VIDEO_MODELS.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      </label>

      {len.kind !== "silent" ? (
        <span title="나레이션이 있는 씬은 씬 길이(나레이션 + 여백)에 맞춰 만들어요. 말 없는 씬만 길이를 고를 수 있어요." style={{ display: "inline-flex", alignItems: "center", gap: "4px" }}>
          ⏱️ 길이 {duration}초 <span style={{ color: "#64748b" }}>← {len.label}</span>
        </span>
      ) : (
      <label style={{ display: "inline-flex", alignItems: "center", gap: "4px" }}>
        ⏱️ 길이
        <select
          aria-label="이 씬 영상 길이"
          style={selectStyle}
          disabled={busy}
          value={duration}
          onChange={(e) => save({ video_duration: Number(e.target.value) })}
        >
          {durationOptions.map((d) => (
            <option key={d} value={d}>
              {d}초{allowed.includes(d) ? "" : " (이 모델 미지원)"}
            </option>
          ))}
        </select>
      </label>
      )}

      <span style={{ fontWeight: "bold", color: credits === null ? "#92400e" : "#854d0e" }}>
        💳 이 씬 예상 비용: {credits === null ? "요금 미설정" : `${formatCredits(credits)}${unit}`}
        {billedDuration !== duration && <span style={{ fontWeight: "normal" }}> ({billedDuration}초로 생성)</span>}
      </span>
      {CREDIT_LOCKS[model] !== undefined && (
        <span
          title="이 모델은 크레딧 잠금이 걸려 있어 길이를 바꿔도 이 길이로만 만들고, 잠금 크레딧을 넘으면 생성하지 않아요."
          style={{ background: "#dcfce7", color: "#166534", border: "1px solid #86efac", borderRadius: "999px", padding: "1px 8px", fontWeight: "bold" }}
        >
          🔒 {formatCredits(CREDIT_LOCKS[model])}
          {unit} 고정 ({billedDuration}초)
        </span>
      )}

      {usedCount > 0 && (
        <span style={{ color: "#4338ca" }}>
          · 지금까지 {usedCount}회 생성 {formatCredits(usedCredits)}
          {unit}
        </span>
      )}
      {saving && <span style={{ color: "#64748b" }}>저장 중...</span>}
      {error && <span style={{ color: "#b91c1c" }}>{error}</span>}
    </div>
  );
}
