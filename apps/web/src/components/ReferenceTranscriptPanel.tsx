interface ReferenceTranscriptPanelProps {
  readonly referenceScript: string | null;
  readonly hasSelectedReference: boolean;
  readonly hasAudio: boolean;
  readonly isAudioBusy: boolean;
  readonly isSttBusy: boolean;
  readonly onExtractAudio: () => void;
  readonly onRunStt: () => void;
}

export function ReferenceTranscriptPanel({
  referenceScript,
  hasSelectedReference,
  hasAudio,
  isAudioBusy,
  isSttBusy,
  onExtractAudio,
  onRunStt
}: ReferenceTranscriptPanelProps) {
  return (
    <section className="panel" aria-labelledby="transcript-title">
      <div className="section-header">
        <div>
          <p className="eyebrow">음성 · 받아쓰기</p>
          <h2 id="transcript-title">레퍼런스 대본</h2>
        </div>
        {hasAudio ? (
          <span className="state-pill state-pill--succeeded">✓ 음성 준비됨</span>
        ) : (
          <span className="state-pill state-pill--waiting">음성 필요</span>
        )}
      </div>

      <div className="transcript-actions">
        <button
          className={hasAudio ? "secondary-button" : "primary-button"}
          disabled={isAudioBusy || isSttBusy || !hasSelectedReference}
          onClick={onExtractAudio}
          type="button"
        >
          {isAudioBusy ? (
            <span style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
              <span className="spinner-icon">⏳</span> 2. 음성 추출 진행 중...
            </span>
          ) : (
            "2. 음성 추출"
          )}
        </button>
        <button
          className={hasAudio ? "primary-button" : "secondary-button"}
          disabled={isAudioBusy || isSttBusy || !hasAudio}
          onClick={onRunStt}
          title={!hasAudio ? "2. 음성 추출을 먼저 해 주세요" : undefined}
          type="button"
        >
          {isSttBusy ? (
            <span style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
              <span className="spinner-icon">⏳</span> 3. STT 변환 진행 중...
            </span>
          ) : (
            "3. 받아쓰기 (STT)"
          )}
        </button>
      </div>
      <pre className="script-preview">{referenceScript ?? "받아쓰기(STT)를 하면 레퍼런스 대본이 여기에 나와요."}</pre>
    </section>
  );
}
