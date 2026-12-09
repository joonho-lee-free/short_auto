// 🎬 전체 렌더링 진행 (= 아래 [전체 씬 합치기]와 같은 기능)
// 아래 합치기 화면에서 정한 씬 선택·순서·대제목·띠 설정 그대로 최종 mp4 를 만듦
import { useEffect, useState } from "react";
import { mergeAllScenes } from "../api";
import type { ProductionState } from "../types";

interface Props {
  readonly projectId: string;
  readonly productionState: ProductionState | null;
  readonly disabled?: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

interface Summary {
  included: number;
  total: number;
  title: boolean;
  topBand: boolean;
  bottomBand: boolean;
}

export const MERGE_PANEL_ID = "merge-all-panel";

export function RenderAllButton({ projectId, productionState, disabled, onUpdated }: Props) {
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const info = productionState?.merged_info;
  const mergedUrl = productionState?.merged_video_url ?? null;

  // 아래 합치기 설정 요약 (씬을 빼거나 대제목을 켜면 여기도 바뀜)
  useEffect(() => {
    let alive = true;
    const t = window.setTimeout(() => {
      fetch(`/api/projects/${encodeURIComponent(projectId)}/production/merge-settings`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d: { plan?: { included: boolean }[]; settings?: { title?: { enabled?: boolean; lines?: { text: string }[] }; top_band?: { enabled?: boolean }; bottom_band?: { enabled?: boolean } } } | null) => {
          if (!alive || !d) return;
          const plan = d.plan ?? [];
          const s = d.settings;
          setSummary({
            included: plan.filter((p) => p.included).length,
            total: plan.length,
            title: Boolean(s?.title?.enabled && s.title.lines?.some((l) => l.text.trim())),
            topBand: Boolean(s?.top_band?.enabled),
            bottomBand: Boolean(s?.bottom_band?.enabled)
          });
        })
        .catch(() => undefined);
    }, 400);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [projectId, productionState]);

  useEffect(() => {
    if (!busy) {
      setElapsed(0);
      return;
    }
    const started = Date.now();
    const t = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(t);
  }, [busy]);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await mergeAllScenes(projectId));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "전체 렌더링 실패";
      setError(/not found|404|405/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    } finally {
      setBusy(false);
    }
  }

  function goToMergePanel() {
    document.getElementById(MERGE_PANEL_ID)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  const parts: string[] = [];
  if (summary) {
    parts.push(`선택 ${summary.included}/${summary.total}씬`);
    parts.push(`대제목 ${summary.title ? "ON" : "OFF"}`);
    if (summary.topBand) parts.push("위 띠 ON");
    parts.push(`아래 띠 ${summary.bottomBand ? "ON" : "OFF"}`);
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "6px", width: "100%" }}>
      <div style={{ display: "flex", gap: "8px", alignItems: "stretch", flexWrap: "wrap" }}>
        <button
          type="button"
          className="primary-button"
          disabled={disabled || busy || (summary !== null && summary.included === 0)}
          onClick={() => void run()}
          title="아래 [전체 씬 합치기]에서 정한 씬 선택·순서·대제목·띠 그대로 최종 mp4 를 만들어요"
          style={{
            flex: "1 1 360px",
            background: "linear-gradient(90deg, #059669 0%, #0d9488 100%)",
            border: "none",
            boxShadow: "0 4px 14px rgba(5, 150, 105, 0.35)",
            fontWeight: "bold",
            color: "#ffffff"
          }}
        >
          {busy ? (
            <span style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
              <span className="spinner-icon">⏳</span> 전체 렌더링 중... {elapsed}초 (씬이 많으면 1~2분)
            </span>
          ) : (
            `🎬 전체 렌더링 진행 ${parts.length ? `(${parts.join(" · ")})` : ""}`
          )}
        </button>
        <button
          type="button"
          className="secondary-button"
          onClick={goToMergePanel}
          style={{ width: "auto", fontSize: "12.5px", padding: "6px 12px" }}
          title="아래 [전체 씬 합치기] 화면으로 이동해서 씬 선택·순서·대제목·띠를 바꿔요"
        >
          ⚙️ 순서·선택 바꾸기
        </button>
      </div>
      {(mergedUrl || info?.stale || error) && (
        <div style={{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap", fontSize: "12px" }}>
          {error && <span style={{ color: "#dc2626" }}>⚠️ {error}</span>}
          {!error && info?.stale && <span style={{ color: "#b45309", fontWeight: 700 }}>↻ 설정·씬이 바뀌었어요 → 다시 렌더링하세요</span>}
          {!error && mergedUrl && !info?.stale && <span style={{ color: "#047857", fontWeight: 700 }}>✅ 최종 영상이 준비됐어요 (outputs/…/scenes/all_scenes_merged.mp4)</span>}
          {mergedUrl && (
            <a href={mergedUrl} download="all_scenes_merged.mp4" style={{ color: "#0369a1", fontWeight: 700 }}>
              ⬇️ 다운로드
            </a>
          )}
          {mergedUrl && (
            <button type="button" onClick={goToMergePanel} style={{ background: "transparent", border: "none", color: "#0369a1", cursor: "pointer", fontWeight: 700, padding: 0 }}>
              ▶️ 아래에서 보기
            </button>
          )}
        </div>
      )}
    </div>
  );
}
