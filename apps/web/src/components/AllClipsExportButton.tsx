import { useState } from "react";

import { CLIP_VARIANTS, type ClipVariant } from "./SceneFinishPanel";

interface AllClipsExportButtonProps {
  readonly projectId: string;
  readonly disabled?: boolean;
}

interface AllClipsResult {
  readonly saved_dir: string;
  readonly done: readonly { scene_id: number; variant: ClipVariant; path: string; subtitle_error?: string }[];
  readonly failed: readonly { scene_id: number; variant: ClipVariant; error: string }[];
}

/** 📦 전체 씬 클립을 고른 버전들로 한 번에 저장 (outputs/<프로젝트>/final_clips/) */
export function AllClipsExportButton({ projectId, disabled }: AllClipsExportButtonProps) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<Record<ClipVariant, boolean>>({ full: true, voice: true, subs: true, clean: false });
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AllClipsResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const variants = CLIP_VARIANTS.filter((v) => picked[v.id]).map((v) => v.id);

  async function run() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/production/final-clips`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ variants })
      });
      const text = await res.text();
      if (!res.ok) {
        let detail = text;
        try {
          const parsed = JSON.parse(text) as { detail?: unknown };
          if (typeof parsed.detail === "string") detail = parsed.detail;
        } catch {
          // 그대로
        }
        throw new Error(res.status === 404 && /Not Found/i.test(detail) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : detail);
      }
      setResult(JSON.parse(text) as AllClipsResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : "클립 저장 실패");
    } finally {
      setBusy(false);
    }
  }

  return (
    <span style={{ display: "inline-flex", flexDirection: "column", gap: "4px" }}>
      <button
        type="button"
        className="secondary-button"
        disabled={disabled || busy}
        onClick={() => setOpen(!open)}
        style={{ padding: "6px 14px", fontSize: "13px", fontWeight: "bold" }}
        title="전체 씬을 버전별 클립(영상+나레이션+자막 / 영상+나레이션 / 영상+자막 / 영상만)으로 outputs/final_clips 에 저장"
      >
        {busy ? "⏳ 전체 씬 클립 저장 중..." : "📦 전체 씬 클립 버전별 저장"}
      </button>
      {open && (
        <span
          style={{
            display: "flex",
            flexDirection: "column",
            gap: "4px",
            padding: "8px 10px",
            borderRadius: "8px",
            border: "1px solid rgba(165,180,252,0.6)",
            background: "rgba(30, 27, 75, 0.85)",
            fontSize: "12px",
            color: "#e2e8f0"
          }}
        >
          {CLIP_VARIANTS.map((v) => (
            <label key={v.id} style={{ display: "flex", gap: "6px", alignItems: "center" }}>
              <input
                type="checkbox"
                checked={picked[v.id]}
                disabled={busy}
                onChange={(e) => setPicked({ ...picked, [v.id]: e.target.checked })}
              />
              {v.icon} {v.label} <span style={{ color: "#94a3b8" }}>(scene_XX_{v.file}.mp4)</span>
            </label>
          ))}
          <span style={{ color: "#94a3b8" }}>씬 수 × 버전 수만큼 만들어서 시간이 조금 걸려요 (영상 생성 크레딧은 안 들어요).</span>
          <button
            type="button"
            className="primary-button"
            disabled={disabled || busy || variants.length === 0}
            onClick={() => void run()}
            style={{ width: "auto", alignSelf: "flex-start", padding: "4px 12px", fontSize: "12px" }}
          >
            {busy ? "⏳ 저장 중..." : `💾 ${variants.length}개 버전 저장 시작`}
          </button>
          {result && (
            <span style={{ color: "#4ade80" }}>
              ✅ {result.done.length}개 저장 → {result.saved_dir}
              {result.done.some((d) => d.subtitle_error) && <span style={{ color: "#fbbf24" }}> · 일부 자막 입히기 실패(글꼴 확인)</span>}
            </span>
          )}
          {result && result.failed.length > 0 && (
            <span style={{ color: "#fca5a5" }}>
              ⚠️ 건너뛴 클립 {result.failed.length}개:{" "}
              {result.failed.map((f) => `Scene ${f.scene_id}(${f.variant}) ${f.error}`).join(" / ")}
            </span>
          )}
          {error && <span style={{ color: "#fca5a5" }}>⚠️ {error}</span>}
        </span>
      )}
    </span>
  );
}
