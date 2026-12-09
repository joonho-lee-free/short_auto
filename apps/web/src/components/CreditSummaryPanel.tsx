import {
  estimateScenes,
  formatCredits,
  snapDuration,
  type CreditUsageSummary,
  type PricingConfig
} from "../pricing";
import type { VideoSceneItem } from "../types";
import { VIDEO_MODELS } from "./ModelSelectorModal";
import { sceneVideoDuration } from "./SceneStructureEditor";

interface CreditSummaryPanelProps {
  readonly scenes: readonly VideoSceneItem[];
  /** 씬에 모델이 지정되지 않았을 때 쓰는 프로젝트 기본 영상 모델 */
  readonly defaultModel: string;
  readonly pricing: PricingConfig | null;
  readonly usage: CreditUsageSummary | null;
  readonly onEditPricing: () => void;
}

const modelName = (id: string) => VIDEO_MODELS.find((m) => m.id === id)?.name ?? id;

/** 💳 일괄 생성 버튼 옆: 예상 합계 · 남은 크레딧 경고 · 모델 비교 · 실제 사용 누적 */
export function CreditSummaryPanel({ scenes, defaultModel, pricing, usage, onEditPricing }: CreditSummaryPanelProps) {
  if (scenes.length === 0) return null;
  const unit = pricing?.unit || "크레딧";
  const modelFor = (sc: VideoSceneItem) => sc.video_model || defaultModel;

  const mixed = estimateScenes(scenes, modelFor, sceneVideoDuration, pricing);
  const modelsUsed = Object.keys(mixed.byModel);
  const isSingleModel = modelsUsed.length === 1;
  const billedDurations = new Set(scenes.map((sc) => snapDuration(modelFor(sc), sceneVideoDuration(sc), pricing)));

  let headline: string;
  if (isSingleModel && billedDurations.size === 1) {
    const [d] = Array.from(billedDurations);
    headline = `전체 ${scenes.length}씬 × ${d}초, ${modelName(modelsUsed[0])} 기준 총 ${formatCredits(mixed.total)}${unit}`;
  } else if (isSingleModel) {
    headline = `전체 ${scenes.length}씬, ${modelName(modelsUsed[0])} 기준 총 ${formatCredits(mixed.total)}${unit}`;
  } else {
    headline = `전체 ${scenes.length}씬 · 씬별 모델 혼합 총 ${formatCredits(mixed.total)}${unit}`;
  }

  const balance = pricing?.balance ?? null;
  const overBudget = balance !== null && mixed.total > balance;

  // 같은 씬 구성(씬별 길이 그대로)을 모델 하나로 전부 만들었을 때 비교
  const comparison = VIDEO_MODELS.map((m) => {
    const est = estimateScenes(scenes, () => m.id, sceneVideoDuration, pricing);
    return { id: m.id, name: m.name, total: est.total, unknown: est.unknownCount };
  }).sort((a, b) => {
    const aFull = a.unknown === 0;
    const bFull = b.unknown === 0;
    if (aFull !== bFull) return aFull ? -1 : 1;
    return a.total - b.total;
  });
  const cheapest = comparison.find((c) => c.unknown === 0);

  return (
    <div
      aria-label="크레딧 예상 비용"
      style={{
        display: "flex",
        flexDirection: "column",
        gap: "6px",
        padding: "8px 12px",
        background: overBudget ? "rgba(239, 68, 68, 0.12)" : "rgba(250, 204, 21, 0.08)",
        border: overBudget ? "1.5px solid rgba(248, 113, 113, 0.7)" : "1px dashed rgba(250, 204, 21, 0.45)",
        borderRadius: "8px",
        fontSize: "12px",
        color: "#e2e8f0"
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <strong style={{ color: "#fde047" }}>💳 예상 비용:</strong>
        <strong style={{ color: "#f8fafc", fontSize: "13px" }}>{headline}</strong>
        {mixed.unknownCount > 0 && (
          <span style={{ color: "#fbbf24" }}>(요금 미설정 {mixed.unknownCount}씬은 합계에서 빠짐)</span>
        )}
        <button
          type="button"
          onClick={onEditPricing}
          style={{ marginLeft: "auto", background: "transparent", border: "1px solid rgba(56,189,248,0.5)", color: "#38bdf8", borderRadius: "5px", padding: "2px 8px", fontSize: "11px", cursor: "pointer" }}
        >
          💳 요금표 편집
        </button>
      </div>

      {!isSingleModel && (
        <div style={{ color: "#cbd5e1" }}>
          {modelsUsed
            .map((id) => {
              const r = mixed.byModel[id];
              return `${modelName(id)} ${r.scenes}씬 ${formatCredits(r.credits)}${unit}${r.unknown ? ` (+미설정 ${r.unknown})` : ""}`;
            })
            .join(" · ")}
        </div>
      )}

      <div style={{ color: overBudget ? "#fca5a5" : "#cbd5e1", fontWeight: overBudget ? "bold" : "normal" }}>
        {balance === null ? (
          <>남은 크레딧: 미입력 — [요금표 편집]에서 입력하면 부족할 때 경고해 드려요</>
        ) : overBudget ? (
          <>⚠️ 남은 크레딧 {formatCredits(balance)}{unit}보다 {formatCredits(mixed.total - balance)}{unit} 더 필요합니다. 길이를 줄이거나 저렴한 모델로 바꿔 주세요.</>
        ) : (
          <>남은 크레딧 {formatCredits(balance)}{unit} → 생성 후 약 {formatCredits(balance - mixed.total)}{unit}</>
        )}
        {pricing?.updated_at && <span style={{ color: "#64748b", fontWeight: "normal" }}> · 요금표 기준일 {pricing.updated_at}</span>}
      </div>

      {usage && usage.entries.length > 0 && (
        <div style={{ color: "#a5b4fc" }}>
          📒 이 프로젝트 실제 사용: <strong>{formatCredits(usage.total_credits)}{unit}</strong> · 생성 {usage.generate_count}회 · 재생성 {usage.regenerate_count}회
          {usage.regenerate_count > 0 && ` (${formatCredits(usage.regenerate_credits)}${unit})`}
          {usage.unknown_count > 0 && ` · 요금 미설정 ${usage.unknown_count}건 제외`}
        </div>
      )}

      <details>
        <summary style={{ cursor: "pointer", color: "#93c5fd" }}>📊 모델 비교 — 같은 씬 구성을 한 모델로 전부 만들면?</summary>
        <table style={{ width: "100%", marginTop: "6px", borderCollapse: "collapse", fontSize: "12px" }}>
          <thead>
            <tr style={{ color: "#94a3b8", textAlign: "left" }}>
              <th style={{ padding: "3px 4px" }}>모델</th>
              <th style={{ padding: "3px 4px" }}>전체 {scenes.length}씬 합계</th>
              <th style={{ padding: "3px 4px" }}>비고</th>
            </tr>
          </thead>
          <tbody>
            {comparison.map((c) => (
              <tr key={c.id} style={{ borderTop: "1px solid rgba(255,255,255,0.06)" }}>
                <td style={{ padding: "3px 4px" }}>
                  {c.name}
                  {c.id === defaultModel && <span style={{ color: "#38bdf8" }}> (기본)</span>}
                </td>
                <td style={{ padding: "3px 4px", fontWeight: "bold" }}>
                  {c.unknown === scenes.length ? "미설정" : `${formatCredits(c.total)}${unit}`}
                </td>
                <td style={{ padding: "3px 4px", color: "#94a3b8" }}>
                  {cheapest && c.id === cheapest.id && <span style={{ color: "#4ade80", fontWeight: "bold" }}>최저 </span>}
                  {c.unknown > 0 && c.unknown < scenes.length && `미설정 ${c.unknown}씬 제외`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div style={{ color: "#64748b", marginTop: "4px" }}>
          씬별로 정한 길이를 그대로 쓰고, 모델이 지원하지 않는 길이는 가장 가까운 길이로 계산합니다. 훅 씬만 비싼 모델로 바꾸려면 씬 카드의 [영상 모델]을 바꾸세요.
        </div>
      </details>
    </div>
  );
}
