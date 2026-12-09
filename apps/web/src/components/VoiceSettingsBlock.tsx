import { useEffect, useRef, useState } from "react";

import { generateVoiceSample, updateProductionSettings } from "../api";
import type { ProductionState } from "../types";
import { DEFAULT_TTS_VOICE, TONE_PRESETS, TTS_VOICES } from "../voices";
import { VoiceRolesEditor } from "./VoiceRolesEditor";

/**
 * 🎙️ 나레이션 성우 설정 (제작 설정 안)
 *  - OpenAI gpt-4o-mini-tts 13개 목소리 드롭다운
 *  - 톤 지시문 (어떤 느낌으로 읽을지 문장으로 지시)
 *  - ▶️ 샘플 듣기
 * 선택은 바로 저장되고, 다음에 만드는 씬 나레이션부터 적용됩니다.
 */
interface VoiceSettingsBlockProps {
  readonly projectId: string;
  readonly productionState: ProductionState | null;
  readonly onUpdated: (next: ProductionState) => void;
}

export function VoiceSettingsBlock({ projectId, productionState, onUpdated }: VoiceSettingsBlockProps) {
  const savedVoice = productionState?.tts_voice || DEFAULT_TTS_VOICE;
  const savedTone = productionState?.tts_instructions ?? "";
  const [voice, setVoice] = useState(savedVoice);
  const [tone, setTone] = useState(savedTone);
  const [sampleUrl, setSampleUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => setVoice(savedVoice), [savedVoice]);
  useEffect(() => setTone(savedTone), [savedTone]);
  useEffect(() => {
    if (!busy) {
      setElapsed(0);
      return;
    }
    const started = Date.now();
    const t = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(t);
  }, [busy]);
  useEffect(() => {
    if (sampleUrl && audioRef.current) void audioRef.current.play().catch(() => undefined);
  }, [sampleUrl]);

  async function persist(payload: { tts_voice?: string; tts_instructions?: string }) {
    try {
      setError(null);
      onUpdated(await updateProductionSettings(projectId, { tts_engine: "openai", ...payload }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "성우 설정 저장 실패");
    }
  }

  async function playSample() {
    setBusy(true);
    setError(null);
    try {
      if (tone !== savedTone) await persist({ tts_instructions: tone });
      const res = await generateVoiceSample(projectId, { voice, instructions: tone, speed: productionState?.tts_speed ?? 1.4 });
      setSampleUrl(`${res.url}?t=${Date.now()}`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "샘플 생성 실패";
      setError(/not found|404/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    } finally {
      setBusy(false);
    }
  }

  const toneDirty = tone !== savedTone;
  const current = TTS_VOICES.find((v) => v.id === voice);

  return (
    <div
      style={{
        padding: "0.8rem 1rem",
        borderRadius: "10px",
        border: "1.5px solid rgba(251, 191, 36, 0.55)",
        background: "rgba(66, 32, 6, 0.45)",
        display: "flex",
        flexDirection: "column",
        gap: "0.55rem"
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <strong style={{ color: "#fde68a", fontSize: "14px" }}>🎙️ 나레이션 성우</strong>
        <span style={{ fontSize: "11.5px", color: "#fcd34d" }}>OpenAI gpt-4o-mini-tts · 씬당 보통 2~5초</span>
        <span style={{ fontSize: "11px", color: "#cbd5e1", marginLeft: "auto" }}>바꾸면 다음 [나레이션 생성]부터 적용 · 씬 카드에서 씬별로 다른 목소리도 가능</span>
      </div>

      <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "flex-start" }}>
        <label style={{ display: "flex", flexDirection: "column", gap: "4px", flex: "0 1 280px", minWidth: "220px" }}>
          <span style={{ fontSize: "12px", fontWeight: 700, color: "#fde68a" }}>기본 목소리 (13종)</span>
          <select
            value={voice}
            onChange={(e) => {
              setVoice(e.target.value);
              setSampleUrl(null);
              void persist({ tts_voice: e.target.value });
            }}
            style={{ padding: "6px 8px", borderRadius: "6px", fontSize: "13px", background: "#fffbeb", color: "#0f172a", border: "1px solid #f59e0b" }}
          >
            {TTS_VOICES.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label} — {v.desc}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="secondary-button"
            disabled={busy}
            onClick={() => void playSample()}
            style={{ width: "auto", fontSize: "12px", padding: "5px 10px", background: "#fef3c7", borderColor: "#f59e0b", color: "#92400e" }}
          >
            {busy ? (
              <span style={{ display: "inline-flex", gap: "6px", alignItems: "center" }}>
                <span className="spinner-icon">⏳</span> 샘플 만드는 중... {elapsed}초
              </span>
            ) : (
              `▶️ ${current?.label ?? voice} 샘플 듣기`
            )}
          </button>
          {sampleUrl && <audio ref={audioRef} controls src={sampleUrl} style={{ width: "100%", height: "32px" }} />}
        </label>

        <label style={{ display: "flex", flexDirection: "column", gap: "4px", flex: "1 1 360px", minWidth: 0 }}>
          <span style={{ fontSize: "12px", fontWeight: 700, color: "#fde68a" }}>
            톤 지시문 <span style={{ fontWeight: 400, color: "#cbd5e1" }}>(어떤 느낌으로 읽을지 문장으로 지시)</span>
          </span>
          <textarea
            value={tone}
            onChange={(e) => setTone(e.target.value)}
            onBlur={() => {
              if (toneDirty) void persist({ tts_instructions: tone });
            }}
            rows={3}
            placeholder="예: 차분하고 묵직한 다큐멘터리 성우 톤으로, 문장 사이에 여운을 두고 읽어 주세요."
            style={{ width: "100%", padding: "6px 8px", borderRadius: "6px", fontSize: "12.5px", resize: "vertical", background: "#fffbeb", color: "#0f172a", border: toneDirty ? "2px solid #f59e0b" : "1px solid #d6d3d1" }}
          />
          <div style={{ display: "flex", gap: "5px", flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: "11px", color: "#cbd5e1" }}>빠른 예시:</span>
            {TONE_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setTone(p.text);
                  void persist({ tts_instructions: p.text });
                }}
                style={{
                  fontSize: "11px",
                  padding: "2px 8px",
                  borderRadius: "999px",
                  cursor: "pointer",
                  border: tone === p.text ? "1.5px solid #f59e0b" : "1px solid #78716c",
                  background: tone === p.text ? "#f59e0b" : "transparent",
                  color: tone === p.text ? "#1c1917" : "#fde68a"
                }}
              >
                {p.label}
              </button>
            ))}
            {toneDirty && (
              <button
                type="button"
                onClick={() => void persist({ tts_instructions: tone })}
                style={{ fontSize: "11px", padding: "2px 8px", borderRadius: "6px", cursor: "pointer", border: "1px solid #f59e0b", background: "#f59e0b", color: "#1c1917", fontWeight: 700 }}
              >
                💾 톤 저장
              </button>
            )}
          </div>
        </label>
      </div>
      {error && <span style={{ fontSize: "12px", color: "#fca5a5" }}>⚠️ {error}</span>}
      <VoiceRolesEditor projectId={projectId} productionState={productionState} onUpdated={onUpdated} />
    </div>
  );
}
