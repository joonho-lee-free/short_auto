import { useState } from "react";

interface SubtitleExportButtonProps {
  readonly projectId: string;
  readonly disabled?: boolean;
}

interface ExportResult {
  readonly timeline: "merged" | "final";
  readonly cue_count: number;
  readonly duration: number;
  readonly files: readonly string[];
  readonly urls: Readonly<Record<string, string>>;
}

type Timeline = "auto" | "merged" | "final";

const TIMELINE_LABEL: Record<"merged" | "final", string> = {
  merged: "전체 씬 합친 영상 기준",
  final: "전체 나레이션(output_속도x.wav)·최종 쇼츠 기준"
};

/** 📝 캡컷에 붙일 로컬 자막(SRT/TXT)을 프로젝트 outputs 폴더에 저장 */
export function SubtitleExportButton({ projectId, disabled }: SubtitleExportButtonProps) {
  const [busy, setBusy] = useState(false);
  const [timeline, setTimeline] = useState<Timeline>("auto");
  const [result, setResult] = useState<ExportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleExport() {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/production/subtitles/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ timeline, keep_line_breaks: true })
      });
      const text = await res.text();
      if (!res.ok) {
        let detail = text;
        try {
          const parsed = JSON.parse(text) as { detail?: unknown };
          if (typeof parsed.detail === "string") detail = parsed.detail;
        } catch {
          // 그대로 사용
        }
        throw new Error(res.status === 404 && !detail.includes("자막") ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : detail);
      }
      setResult(JSON.parse(text) as ExportResult);
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "자막 추출 실패");
    } finally {
      setBusy(false);
    }
  }

  return (
    <span style={{ display: "inline-flex", flexDirection: "column", gap: "4px" }}>
      <span style={{ display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
        <button
          type="button"
          className="secondary-button"
          disabled={disabled || busy}
          onClick={handleExport}
          aria-label="Export subtitles for CapCut"
          title="캡컷 [텍스트 → 로컬 자막 → 가져오기]에 바로 넣을 수 있는 SRT와, 문장만 모은 TXT를 프로젝트 outputs 폴더에 저장합니다"
          style={{ padding: "6px 14px", fontSize: "13px", fontWeight: "bold", display: "inline-flex", alignItems: "center", gap: "6px" }}
        >
          {busy ? "⏳ 자막 추출 중..." : "📝 캡컷용 자막 추출 (SRT·TXT)"}
        </button>
        <select
          aria-label="자막 시간 기준"
          value={timeline}
          disabled={disabled || busy}
          onChange={(e) => setTimeline(e.target.value as Timeline)}
          style={{ fontSize: "12px", padding: "4px 6px", borderRadius: "6px" }}
          title="캡컷에 넣을 영상과 같은 시간 기준을 고르세요"
        >
          <option value="auto">기준: 자동 (최근 만든 영상/음성)</option>
          <option value="merged">기준: 전체 씬 합친 영상</option>
          <option value="final">기준: 전체 나레이션 (output_속도x.wav) · final.mp4</option>
        </select>
      </span>
      {result && (
        <span style={{ fontSize: "12px", color: "#4ade80" }}>
          ✅ outputs/{projectId}/ 에 저장 완료 · 자막 {result.cue_count}개 · {result.duration.toFixed(1)}초 · {TIMELINE_LABEL[result.timeline]}{" "}
          {result.files.map((name) => (
            <a
              key={name}
              href={`${result.urls[name]}?t=${Date.now()}`}
              download={name}
              style={{ color: "#38bdf8", marginLeft: "6px" }}
            >
              ⬇️ {name.endsWith(".srt") ? "SRT" : "TXT"} 받기
            </a>
          ))}
        </span>
      )}
      {error && <span style={{ fontSize: "12px", color: "#f87171" }}>⚠️ {error}</span>}
    </span>
  );
}
