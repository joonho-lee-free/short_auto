// 🎚️ 말하기 속도 + 🎭 목소리 역할 (나레이터 / 여주 / 남주 …)
// - 프로젝트 기본 속도 1.0~3.0 (음높이는 그대로 빠르기만)
// - 역할마다 목소리·속도·톤을 묶어 저장 → 씬 카드에서 역할만 고르면 그 목소리로 씬 음성을 만듦
// - 바꾸면 해당 씬은 '음성 다시 생성 필요'로 표시되고, 다시 만들면 씬 클립도 새 길이로 다시 만들어짐
import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { generateVoiceSample, updateProductionSettings } from "../api";
import type { ProductionState, VoiceRole } from "../types";
import { DEFAULT_TTS_VOICE, TTS_VOICES } from "../voices";

interface Props {
  readonly projectId: string;
  readonly productionState: ProductionState | null;
  readonly onUpdated: (next: ProductionState) => void;
}

const SPEED_PRESETS = [1.0, 1.2, 1.3, 1.4, 1.5, 2.0];
const ROLE_PRESETS: readonly { name: string; voice: string; speed: number }[] = [
  { name: "나레이터", voice: "onyx", speed: 1.4 },
  { name: "여주", voice: "marin", speed: 1.4 },
  { name: "남주", voice: "cedar", speed: 1.4 }
];

const field: CSSProperties = {
  padding: "4px 7px",
  borderRadius: "6px",
  fontSize: "12px",
  background: "#fffbeb",
  color: "#0f172a",
  border: "1px solid #d6d3d1"
};

function speedHint(v: number): string {
  if (v <= 1.05) return "보통 말하기";
  if (v <= 1.45) return "쇼츠 추천";
  if (v <= 1.6) return "빠름";
  if (v <= 2.0) return "아주 빠름 (알아듣기 어려워짐)";
  return "기계음처럼 들림";
}

function newRoleId(): string {
  return `r${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`;
}

export function VoiceRolesEditor({ projectId, productionState, onUpdated }: Props) {
  const savedSpeed = productionState?.tts_speed ?? 1.4;
  const savedRoles = productionState?.voice_roles ?? [];
  const [speed, setSpeed] = useState(savedSpeed);
  const savedAmbient = productionState?.ambient_volume ?? 30;
  const [ambient, setAmbient] = useState(savedAmbient);
  const [roles, setRoles] = useState<VoiceRole[]>([...savedRoles]);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [sampleFor, setSampleFor] = useState<string | null>(null);
  const [sampleUrl, setSampleUrl] = useState<{ id: string; url: string } | null>(null);
  const timer = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => setSpeed(savedSpeed), [savedSpeed]);
  useEffect(() => setAmbient(savedAmbient), [savedAmbient]);
  useEffect(() => setRoles([...savedRoles]), [JSON.stringify(savedRoles)]);
  useEffect(() => {
    if (sampleUrl && audioRef.current) void audioRef.current.play().catch(() => undefined);
  }, [sampleUrl]);

  async function persist(payload: { tts_speed?: number; voice_roles?: VoiceRole[]; ambient_volume?: number }, label: string) {
    try {
      setError(null);
      onUpdated(await updateProductionSettings(projectId, payload));
      setSaved(label);
      window.setTimeout(() => setSaved(null), 1800);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "저장 실패";
      setError(/not found|404|422/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    }
  }

  // 슬라이더를 움직이는 동안 매번 저장하지 않게 잠깐 기다렸다 저장
  function saveLater(payload: { tts_speed?: number; voice_roles?: VoiceRole[]; ambient_volume?: number }, label: string) {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void persist(payload, label), 600);
  }

  function changeSpeed(v: number) {
    const clamped = Math.round(Math.min(3, Math.max(1, v)) * 100) / 100;
    setSpeed(clamped);
    saveLater({ tts_speed: clamped }, "말하기 속도 저장됨");
  }

  function updateRole(id: string, patch: Partial<VoiceRole>, immediate = false) {
    const next = roles.map((r) => (r.id === id ? { ...r, ...patch } : r));
    setRoles(next);
    if (immediate) void persist({ voice_roles: next }, "역할 저장됨");
    else saveLater({ voice_roles: next }, "역할 저장됨");
  }

  function addRole(preset?: { name: string; voice: string; speed: number }) {
    const used = new Set(roles.map((r) => r.name));
    let name = preset?.name ?? "새 역할";
    let n = 2;
    while (used.has(name)) name = `${preset?.name ?? "새 역할"} ${n++}`;
    const next = [
      ...roles,
      { id: newRoleId(), name, voice: preset?.voice ?? (productionState?.tts_voice || DEFAULT_TTS_VOICE), speed: preset?.speed ?? speed, instructions: "" }
    ];
    setRoles(next);
    void persist({ voice_roles: next }, `'${name}' 역할 추가됨`);
  }

  function removeRole(r: VoiceRole) {
    if (!window.confirm(`'${r.name}' 역할을 지울까요? 이 역할을 고른 씬은 프로젝트 기본 목소리로 돌아가요.`)) return;
    const next = roles.filter((x) => x.id !== r.id);
    setRoles(next);
    void persist({ voice_roles: next }, `'${r.name}' 역할 삭제됨`);
  }

  async function playSample(r: VoiceRole) {
    setSampleFor(r.id);
    setError(null);
    try {
      const res = await generateVoiceSample(projectId, {
        voice: r.voice,
        instructions: r.instructions || productionState?.tts_instructions || undefined,
        speed: r.speed
      });
      setSampleUrl({ id: r.id, url: `${res.url}?t=${Date.now()}` });
    } catch (err) {
      setError(err instanceof Error ? err.message : "샘플 생성 실패");
    } finally {
      setSampleFor(null);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "8px", borderTop: "1px dashed rgba(251,191,36,0.4)", paddingTop: "8px" }}>
      {/* 🎚️ 기본 말하기 속도 */}
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#fde68a", minWidth: "110px" }}>🎚️ 기본 말하기 속도</span>
        <input type="range" min={1} max={3} step={0.05} value={speed} onChange={(e) => changeSpeed(Number(e.target.value))} style={{ flex: "1 1 180px", maxWidth: "320px" }} />
        <input
          type="number"
          min={1}
          max={3}
          step={0.05}
          value={speed}
          onChange={(e) => changeSpeed(Number(e.target.value))}
          style={{ ...field, width: "64px" }}
        />
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#fde68a" }}>배</span>
        <span style={{ fontSize: "11px", color: speed > 1.6 ? "#fca5a5" : "#cbd5e1" }}>{speedHint(speed)}</span>
        <span style={{ display: "inline-flex", gap: "4px" }}>
          {SPEED_PRESETS.map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => changeSpeed(v)}
              style={{
                fontSize: "11px",
                padding: "1px 7px",
                borderRadius: "999px",
                cursor: "pointer",
                border: Math.abs(speed - v) < 0.001 ? "1.5px solid #f59e0b" : "1px solid #78716c",
                background: Math.abs(speed - v) < 0.001 ? "#f59e0b" : "transparent",
                color: Math.abs(speed - v) < 0.001 ? "#1c1917" : "#fde68a"
              }}
            >
              {v.toFixed(1)}
            </button>
          ))}
        </span>
      </div>

      {/* 🌊 영상 원래 소리 볼륨 */}
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#fde68a", minWidth: "110px" }}>🌊 영상 원래 소리</span>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          value={ambient}
          onChange={(e) => {
            const v = Number(e.target.value);
            setAmbient(v);
            saveLater({ ambient_volume: v }, "원래 소리 볼륨 저장됨");
          }}
          style={{ flex: "1 1 180px", maxWidth: "320px" }}
        />
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#fde68a", minWidth: "40px" }}>{ambient}%</span>
        <span style={{ fontSize: "11px", color: "#cbd5e1" }}>
          파도·바람 같은 영상 소리를 나레이션 밑에 깔아요 (말할 때는 자동으로 더 작게). 씬마다 끄려면 씬 카드 [합치기]의 🌊 원래 소리 체크 해제
        </span>
      </div>

      {/* 🎭 목소리 역할 */}
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#fde68a" }}>🎭 목소리 역할 ({roles.length})</span>
        <span style={{ fontSize: "11px", color: "#cbd5e1" }}>
          역할별로 목소리·속도·톤을 정해 두고, 아래 씬 카드에서 씬마다 역할을 고르세요. (한 씬 = 목소리 하나)
        </span>
        <span style={{ flex: 1 }} />
        {ROLE_PRESETS.filter((p) => !roles.some((r) => r.name === p.name)).map((p) => (
          <button
            key={p.name}
            type="button"
            onClick={() => addRole(p)}
            style={{ fontSize: "11px", padding: "2px 9px", borderRadius: "999px", cursor: "pointer", border: "1px dashed #f59e0b", background: "transparent", color: "#fde68a" }}
          >
            ＋ {p.name}
          </button>
        ))}
        <button
          type="button"
          onClick={() => addRole()}
          style={{ fontSize: "11px", padding: "2px 9px", borderRadius: "999px", cursor: "pointer", border: "1px solid #f59e0b", background: "#f59e0b", color: "#1c1917", fontWeight: 700 }}
        >
          ＋ 역할 추가
        </button>
      </div>

      {roles.map((r) => (
        <div
          key={r.id}
          style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap", padding: "6px 8px", borderRadius: "8px", background: "rgba(28,25,23,0.45)", border: "1px solid rgba(251,191,36,0.3)" }}
        >
          <input value={r.name} onChange={(e) => updateRole(r.id, { name: e.target.value })} placeholder="역할 이름" style={{ ...field, width: "90px", fontWeight: 700 }} />
          <select value={r.voice} onChange={(e) => updateRole(r.id, { voice: e.target.value }, true)} style={{ ...field, width: "200px" }}>
            {TTS_VOICES.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label} — {v.desc}
              </option>
            ))}
          </select>
          <input
            type="number"
            min={1}
            max={3}
            step={0.05}
            value={r.speed}
            onChange={(e) => updateRole(r.id, { speed: Math.min(3, Math.max(1, Number(e.target.value) || 1)) })}
            title="말하기 속도 (1.0~3.0배)"
            style={{ ...field, width: "58px" }}
          />
          <span style={{ fontSize: "11px", color: "#fde68a" }}>배</span>
          <input
            value={r.instructions}
            onChange={(e) => updateRole(r.id, { instructions: e.target.value })}
            placeholder="톤 (비우면 기본 톤 지시문) 예: 밝고 다정하게"
            style={{ ...field, flex: "1 1 220px" }}
          />
          <button
            type="button"
            disabled={sampleFor !== null}
            onClick={() => void playSample(r)}
            style={{ fontSize: "11px", padding: "3px 8px", borderRadius: "6px", cursor: "pointer", border: "1px solid #f59e0b", background: "#fef3c7", color: "#92400e" }}
          >
            {sampleFor === r.id ? "⏳" : "▶️ 듣기"}
          </button>
          <button
            type="button"
            onClick={() => removeRole(r)}
            title="역할 삭제"
            style={{ fontSize: "11px", padding: "3px 7px", borderRadius: "6px", cursor: "pointer", border: "1px solid #f87171", background: "transparent", color: "#fca5a5" }}
          >
            🗑️
          </button>
          {sampleUrl?.id === r.id && <audio ref={audioRef} controls src={sampleUrl.url} style={{ flexBasis: "100%", height: "30px" }} />}
        </div>
      ))}
      {(saved || error) && (
        <span style={{ fontSize: "11.5px", color: error ? "#fca5a5" : "#86efac" }}>{error ? `⚠️ ${error}` : `✅ ${saved}`}</span>
      )}
    </div>
  );
}
