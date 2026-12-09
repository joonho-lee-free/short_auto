import { useEffect, useRef, useState } from "react";
import { hasSceneFx } from "./SceneSubtitleFx";

import { buildScenePreview, generateSceneVoice, updateSceneStructure } from "../api";
import { SceneFinishPanel } from "./SceneFinishPanel";
import type { ProductionState, SupportingCharacter, VideoSceneItem } from "../types";
import { charactersInScene } from "./SceneStructureEditor";
import { DEFAULT_TTS_VOICE, TTS_VOICES } from "../voices";

/**
 * 씬 카드 상단 바
 *  ① 등장인물 사진 (주인공 · 조연) - 눌러서 이 씬 시작 이미지에 넣기/빼기
 *  ② 🎙️ 나레이션 생성 + 바로 듣기
 *  ③ 🎬 완성 미리보기 (영상 + 나레이션 + 자막)
 */
interface SceneCastStripProps {
  readonly projectId: string;
  readonly scene: VideoSceneItem;
  readonly productionState: ProductionState | null;
  readonly cacheBuster: number;
  readonly disabled: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

function Avatar({
  src,
  label,
  on,
  accent,
  disabled,
  onClick,
  sub
}: {
  readonly src: string | null;
  readonly label: string;
  readonly on: boolean;
  readonly accent: string;
  readonly disabled: boolean;
  readonly onClick: () => void;
  readonly sub: string;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      title={on ? `${label}: 이 씬 시작 이미지에 포함 (누르면 빼기)` : `${label}: 이 씬에서 제외됨 (누르면 넣기)`}
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: "3px",
        padding: "4px",
        borderRadius: "8px",
        border: on ? `3px solid ${accent}` : "1px dashed #94a3b8",
        background: on ? `${accent}26` : "#f1f5f9",
        boxShadow: on ? `0 0 0 2px ${accent}40` : "none",
        cursor: disabled ? "not-allowed" : "pointer",
        opacity: on ? 1 : 0.45,
        filter: on ? "none" : "grayscale(0.8)",
        position: "relative",
        width: "76px",
        flexShrink: 0
      }}
    >
      {src ? (
        <img src={src} alt={label} style={{ width: "64px", height: "86px", objectFit: "cover", borderRadius: "6px", display: "block" }} />
      ) : (
        <span style={{ width: "64px", height: "86px", borderRadius: "6px", background: "#e2e8f0", display: "flex", alignItems: "center", justifyContent: "center", fontSize: "10px", color: "#64748b" }}>
          이미지 없음
        </span>
      )}
      <span
        style={{
          position: "absolute",
          top: "6px",
          left: "6px",
          fontSize: "10px",
          fontWeight: 700,
          padding: "1px 5px",
          borderRadius: "4px",
          background: on ? accent : "#64748b",
          color: "#ffffff"
        }}
      >
        {on ? "✓ 포함" : "제외"}
      </span>
      <span style={{ fontSize: "11px", fontWeight: 700, color: on ? "#0f172a" : "#64748b", maxWidth: "70px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
        {label}
      </span>
      <span style={{ fontSize: "9.5px", color: "#64748b" }}>{sub}</span>
    </button>
  );
}

export function SceneCastStrip({ projectId, scene, productionState, cacheBuster, disabled, onUpdated }: SceneCastStripProps) {
  const [busy, setBusy] = useState<"cast" | "voice" | "preview" | "merge_opt" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [bigPreview, setBigPreview] = useState(false);
  const [subsOpen, setSubsOpen] = useState(false);  // ✏️ 자막 고치기 (이미지·영상 만들기 전에도)
  useEffect(() => {
    if (!busy) {
      setElapsed(0);
      return;
    }
    const started = Date.now();
    const t = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(t);
  }, [busy]);

  const cast: readonly SupportingCharacter[] = productionState?.supporting_characters ?? [];
  const hasMain = Boolean(productionState?.has_character_ref && productionState.character_ref_url);
  const useMain = scene.use_protagonist !== false;
  const present = charactersInScene(scene, cast);
  const presentIds = new Set(present.map((c) => c.id));
  const manual = Array.isArray(scene.character_ids);
  const off = disabled || busy !== null;

  async function run(kind: "cast" | "voice" | "preview" | "merge_opt", task: () => Promise<ProductionState>, fail: string) {
    setBusy(kind);
    setError(null);
    try {
      onUpdated(await task());
    } catch (err) {
      const msg = err instanceof Error ? err.message : fail;
      setError(
        /not found|404/i.test(msg)
          ? "API 서버가 예전 코드로 실행 중이에요. 터미널에서 Ctrl + C 로 끄고 pnpm dev 를 다시 실행해 주세요."
          : `${fail}: ${msg}`
      );
    } finally {
      setBusy(null);
    }
  }

  function toggleMain() {
    void run("cast", () => updateSceneStructure(projectId, scene.scene_id, { use_protagonist: !useMain, rebuild_prompts: true }), "주인공 설정 실패");
  }

  function toggleSupporting(id: string) {
    const next = presentIds.has(id) ? present.filter((c) => c.id !== id).map((c) => c.id) : [...present.map((c) => c.id), id];
    void run("cast", () => updateSceneStructure(projectId, scene.scene_id, { character_ids: next, rebuild_prompts: true }), "조연 설정 실패");
  }

  const voiceSrc = scene.voice_url ? `${scene.voice_url}?t=${cacheBuster}` : null;
  const projectVoice = productionState?.tts_voice || DEFAULT_TTS_VOICE;
  const projectVoiceLabel = TTS_VOICES.find((v) => v.id === projectVoice)?.label ?? projectVoice;

  function toggleListen() {
    const el = audioRef.current;
    if (!el) return;
    if (el.paused) {
      el.currentTime = 0;
      void el.play().catch(() => undefined);
    } else {
      el.pause();
    }
  }

  function changeVoice(value: string) {
    // 목소리를 바꾸면 (나레이션이 있으면) 바로 그 목소리로 다시 만들어 들려줌
    void run(
      "voice",
      async () => {
        const next = await updateSceneStructure(projectId, scene.scene_id, { tts_voice: value });
        return scene.narration?.trim() ? generateSceneVoice(projectId, scene.scene_id) : next;
      },
      "목소리 변경 실패"
    );
  }
  // 🎭 목소리 역할 / 🎚️ 이 씬 속도: 바꾸면 (나레이션이 있으면) 바로 그 설정으로 다시 만듦 → 씬 클립도 새 길이로
  const roles = productionState?.voice_roles ?? [];
  const effective = scene.voice_effective;
  const [speedDraft, setSpeedDraft] = useState<string>(scene.voice_speed ? String(scene.voice_speed) : "");
  useEffect(() => setSpeedDraft(scene.voice_speed ? String(scene.voice_speed) : ""), [scene.voice_speed]);
  function changeVoiceSetting(patch: { voice_role?: string; voice_speed?: number }, label: string) {
    void run(
      "voice",
      async () => {
        const next = await updateSceneStructure(projectId, scene.scene_id, patch);
        return scene.narration?.trim() ? generateSceneVoice(projectId, scene.scene_id) : next;
      },
      label
    );
  }
  const previewSrc = scene.preview_url ? `${scene.preview_url}?t=${cacheBuster}` : null;
  const hasVideo = Boolean(scene.generated_video_url);

  // 🎞️ 합치기 체크박스 (비디오는 필수, 성우·자막은 켜고 끄기)
  const isFinishedClip = scene.clip_mode === "finished";
  const hasVoiceFile = Boolean(voiceSrc);
  const hasNarration = Boolean(scene.narration?.trim());
  const wantVoice = !isFinishedClip && scene.merge_voice !== false;
  const wantSubs = !isFinishedClip && scene.merge_subtitles !== false;
  // 🌊 영상 원래 소리 (파도·바람 등): 기본 꺼짐 — 필요할 때만 켜면 나레이션 밑에 작게 깔림
  const videoHasAudio = scene.video_has_audio === true;
  const wantAmbient = !isFinishedClip && scene.merge_ambient === true;
  const mergeParts = [
    "비디오",
    ...(wantAmbient && videoHasAudio ? ["원래 소리"] : []),
    ...(wantVoice && hasVoiceFile ? ["성우"] : []),
    ...(wantSubs && hasNarration ? ["자막"] : [])
  ];

  async function setMergeOption(patch: { voice?: boolean; subtitles?: boolean; ambient?: boolean }) {
    const turningOn = Boolean(patch.voice) || Boolean(patch.subtitles);
    if (isFinishedClip && turningOn && !window.confirm("이 씬은 '완성 영상'(영상 소리 그대로)이에요.\n성우/자막을 입히려면 '화면만 교체'로 바뀌어요. 계속할까요?")) return;
    await run(
      "merge_opt",
      async () => {
        const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/production/scenes/${scene.scene_id}/merge-options`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...patch, rebuild: false })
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
          throw new Error(detail || `요청 실패 (${res.status})`);
        }
        return JSON.parse(text) as ProductionState;
      },
      "합치기 설정 저장 실패"
    );
  }

  function mergeChip(label: string, ok: boolean, opts?: { checked: boolean; available: boolean; onToggle: () => void; missing: string }) {
    if (!opts) {
      return (
        <span
          key={label}
          title={ok ? "필수" : "아직 없음"}
          style={{
            fontSize: "10.5px",
            fontWeight: 700,
            padding: "2px 6px",
            borderRadius: "999px",
            background: ok ? "#d1fae5" : "#f1f5f9",
            color: ok ? "#065f46" : "#94a3b8",
            border: ok ? "1px solid #6ee7b7" : "1px dashed #cbd5e1"
          }}
        >
          {ok ? "✓" : "·"} {label}
        </span>
      );
    }
    const on = opts.checked && opts.available;
    return (
      <label
        key={label}
        title={!opts.available ? opts.missing : on ? "끄면 이 씬을 합칠 때 빼요" : "켜면 이 씬을 합칠 때 넣어요"}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: "3px",
          fontSize: "10.5px",
          fontWeight: 700,
          padding: "2px 7px",
          borderRadius: "999px",
          cursor: off || !opts.available ? "not-allowed" : "pointer",
          background: on ? "#d1fae5" : "#f1f5f9",
          color: on ? "#065f46" : "#64748b",
          border: on ? "1px solid #6ee7b7" : "1px dashed #94a3b8",
          opacity: opts.available ? 1 : 0.6
        }}
      >
        <input
          type="checkbox"
          aria-label={`합치기에 ${label} 넣기`}
          checked={on}
          disabled={off || !opts.available}
          onChange={opts.onToggle}
          style={{ margin: 0, width: "12px", height: "12px" }}
        />
        {label}
        {!opts.available && <span style={{ fontWeight: 400 }}> (없음)</span>}
      </label>
    );
  }

  return (
    <div
      className="scene-cast-strip"
      style={{
        gap: "12px",
        alignItems: "stretch",
        background: "#f8fafc",
        border: "1px solid #cbd5e1",
        borderRadius: "8px",
        padding: "10px 12px",
        color: "#0f172a"
      }}
    >
      {/* ① 등장인물 */}
      <div style={{ display: "flex", flexDirection: "column", gap: "6px", flex: "1 1 170px", minWidth: 0 }}>
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#334155" }}>
          👥 이 씬 등장인물 <span style={{ fontWeight: 400, color: "#64748b" }}>(눌러서 넣기/빼기 · 여러 명 선택 가능 → 다음 [시작 이미지 생성]에 반영{present.length > 3 ? " · 얼굴 기준 이미지는 앞 3명까지, 나머지는 외모 설명으로 들어가요" : ""})</span>
        </span>
        <div style={{ display: "flex", gap: "8px", overflowX: "auto", paddingBottom: "2px" }}>
          <Avatar
            src={hasMain ? `${productionState?.character_ref_url}?t=${cacheBuster}` : null}
            label="주인공"
            on={useMain}
            accent="#f59e0b"
            disabled={off}
            onClick={toggleMain}
            sub={hasMain ? "기준 이미지" : "미등록"}
          />
          {cast.map((c) => (
            <Avatar
              key={c.id}
              src={c.image_url ? `${c.image_url}?t=${cacheBuster}` : null}
              label={c.name}
              on={presentIds.has(c.id)}
              accent="#14b8a6"
              disabled={off}
              onClick={() => toggleSupporting(c.id)}
              sub={manual ? "직접 지정" : "이름 자동"}
            />
          ))}
          {cast.length === 0 && (
            <span style={{ fontSize: "11px", color: "#94a3b8", alignSelf: "center" }}>조연은 위 [제작 설정]에서 추가할 수 있어요.</span>
          )}
        </div>
        <span
          style={{
            alignSelf: "flex-start",
            fontSize: "11.5px",
            fontWeight: 700,
            padding: "3px 9px",
            borderRadius: "999px",
            background: useMain && present.length ? "#ede9fe" : useMain ? "#fef3c7" : present.length ? "#ccfbf1" : "#f1f5f9",
            color: useMain && present.length ? "#5b21b6" : useMain ? "#92400e" : present.length ? "#115e59" : "#475569"
          }}
        >
          🎬 연출:{" "}
          {useMain && present.length
            ? `주인공 + ${present.map((c) => c.name).join(", ")} 함께 있는 장면`
            : useMain
            ? "주인공 중심 장면"
            : present.length
            ? `${present.map((c) => c.name).join(", ")} 중심 (주인공 없음)`
            : "배경·소품 중심 (인물 없음)"}
          {busy === "cast" ? ` · ⏳ 프롬프트 갱신 중 ${elapsed}초` : ""}
        </span>
      </div>

      {/* ② 나레이션 */}
      <div style={{ display: "flex", flexDirection: "column", gap: "6px", flex: "0 1 260px", minWidth: "210px" }}>
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#334155" }}>
          🎙️ 나레이션 음성 {scene.voice_duration ? <span style={{ fontWeight: 400, color: "#64748b" }}>({scene.voice_duration.toFixed(1)}초)</span> : null}
          {effective ? (
            <span style={{ fontWeight: 400, color: "#64748b" }}>
              {" "}
              · {effective.role_name ? `${effective.role_name} · ` : ""}
              {TTS_VOICES.find((v) => v.id === effective.voice)?.label ?? effective.voice} {effective.speed.toFixed(2).replace(/0$/, "")}배
            </span>
          ) : null}
        </span>
        {scene.voice_stale && (
          <span style={{ fontSize: "11px", fontWeight: 700, color: "#b45309", background: "#fef3c7", border: "1px solid #f59e0b", borderRadius: "6px", padding: "2px 6px" }}>
            ⚠️ 목소리 설정·나레이션이 바뀌었어요 → [나레이션 다시 생성]
          </span>
        )}
        {roles.length > 0 && (
          <div style={{ display: "flex", gap: "4px", flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: "11px", color: "#64748b" }}>🎭 역할:</span>
            {[{ id: "", name: "기본" }, ...roles].map((r) => {
              const on = (scene.voice_role ?? "") === r.id;
              return (
                <button
                  key={r.id || "none"}
                  type="button"
                  disabled={off || on}
                  onClick={() => changeVoiceSetting({ voice_role: r.id }, "목소리 역할 변경 실패")}
                  title={r.id ? `이 씬을 '${r.name}' 목소리로 (바로 다시 생성)` : "프로젝트 기본 목소리로"}
                  style={{
                    fontSize: "11px",
                    padding: "2px 8px",
                    borderRadius: "999px",
                    cursor: on ? "default" : "pointer",
                    border: on ? "1.5px solid #f59e0b" : "1px solid #cbd5e1",
                    background: on ? "#f59e0b" : "#ffffff",
                    color: on ? "#1c1917" : "#334155",
                    fontWeight: on ? 700 : 500
                  }}
                >
                  {r.name}
                </button>
              );
            })}
          </div>
        )}
        <div style={{ display: "flex", gap: "4px", alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontSize: "11px", color: "#64748b" }}>🎚️ 이 씬 속도</span>
          <input
            type="number"
            min={1}
            max={3}
            step={0.05}
            value={speedDraft}
            disabled={off}
            placeholder={effective ? `${effective.speed}` : "1.2"}
            onChange={(e) => setSpeedDraft(e.target.value)}
            onBlur={() => {
              const v = speedDraft.trim() === "" ? 0 : Number(speedDraft);
              if ((scene.voice_speed ?? 0) !== v && !Number.isNaN(v)) changeVoiceSetting({ voice_speed: v }, "속도 변경 실패");
            }}
            title="비우면 역할·프로젝트 속도를 따라요 (1.0~3.0배)"
            style={{ width: "60px", fontSize: "11.5px", padding: "2px 5px", borderRadius: "5px", border: scene.voice_speed ? "1.5px solid #f59e0b" : "1px solid #cbd5e1" }}
          />
          <span style={{ fontSize: "11px", color: "#64748b" }}>배 {scene.voice_speed ? "(이 씬만)" : "(비우면 기본)"}</span>
        </div>
        <select
          value={scene.tts_voice ?? ""}
          disabled={off}
          onChange={(e) => changeVoice(e.target.value)}
          title="이 씬만 다른 목소리로 읽게 할 수 있어요 (바꾼 뒤 [나레이션 다시 생성])"
          style={{ fontSize: "12px", padding: "4px 6px", borderRadius: "6px", border: scene.tts_voice ? "1.5px solid #f59e0b" : "1px solid #cbd5e1", background: "#ffffff", color: "#0f172a" }}
        >
          <option value="">🎙️ 기본 목소리 ({projectVoiceLabel})</option>
          {TTS_VOICES.map((v) => (
            <option key={v.id} value={v.id}>
              {v.label} — {v.desc}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="secondary-button"
          disabled={off || !scene.narration?.trim()}
          onClick={() => void run("voice", () => generateSceneVoice(projectId, scene.scene_id), "나레이션 생성 실패")}
          style={{ width: "auto", fontSize: "12px", padding: "5px 10px", borderColor: "#f59e0b", color: "#b45309" }}
        >
          {busy === "voice" ? (
            <span style={{ display: "inline-flex", gap: "6px", alignItems: "center" }}>
              <span className="spinner-icon">⏳</span> 나레이션 생성 중... {elapsed}초
            </span>
          ) : voiceSrc ? (
            "🔄 나레이션 다시 생성"
          ) : (
            "🎙️ 나레이션 생성"
          )}
        </button>
        {voiceSrc ? (
          <>
            <button
              type="button"
              className="secondary-button"
              disabled={busy === "voice"}
              onClick={toggleListen}
              style={{ width: "auto", fontSize: "12px", padding: "5px 10px", background: playing ? "#f59e0b" : "#fffbeb", borderColor: "#f59e0b", color: playing ? "#1c1917" : "#92400e", fontWeight: 700 }}
            >
              {playing ? "⏸️ 나레이션 멈추기" : "▶️ 나레이션 듣기"}
            </button>
            <audio
              ref={audioRef}
              controls
              preload="none"
              src={voiceSrc}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onEnded={() => setPlaying(false)}
              style={{ width: "100%", height: "32px" }}
            />
          </>
        ) : (
          <span style={{ fontSize: "11px", color: "#94a3b8" }}>생성하면 [▶️ 나레이션 듣기]로 바로 들을 수 있어요.</span>
        )}
        {(scene.narration ?? "").trim() && (
          <button
            type="button"
            className="secondary-button"
            onClick={() => setSubsOpen((v) => !v)}
            title="자막 화면 나누기·줄바꿈·글자를 고쳐요. 이미지·영상을 만들기 전에도, 만든 뒤에도 저장돼요"
            style={{ width: "auto", fontSize: "12px", padding: "5px 10px", background: subsOpen ? "#e0e7ff" : "#f8fafc", borderColor: "#6366f1", color: "#3730a3", fontWeight: 700 }}
          >
            ✏️ 자막 고치기 · {scene.subtitle_state === "manual" ? "💬 직접 수정됨" : scene.subtitle_state === "outdated" ? "⚠️ 나레이션 바뀜 → 자동" : "💬 자동 나누기"}{hasSceneFx(scene) ? " · 💥 효과 따로" : ""}
            {subsOpen ? " ▲" : " ▼"}
          </button>
        )}
      </div>

      {/* ③ 합치기: 성우 + 비디오 + 자막 → 완성 미리보기 */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: "6px",
          flex: "1 1 230px",
          minWidth: "210px",
          maxWidth: "320px",
          padding: "8px",
          borderRadius: "8px",
          border: scene.preview_stale ? "2px solid #f59e0b" : previewSrc ? "1.5px solid #10b981" : "1px dashed #94a3b8",
          background: scene.preview_stale ? "#fffbeb" : previewSrc ? "#ecfdf5" : "#ffffff"
        }}
      >
        <span style={{ fontSize: "12px", fontWeight: 700, color: "#334155" }}>
          🎞️ 합치기 <span style={{ fontWeight: 400, color: "#64748b" }}>({mergeParts.join(" + ")})</span>
        </span>
        <div style={{ display: "flex", gap: "4px", flexWrap: "wrap", alignItems: "center" }}>
          {mergeChip("🎬 비디오", hasVideo)}
          {!isFinishedClip &&
            mergeChip("🌊 원래 소리", videoHasAudio, {
              checked: wantAmbient,
              available: videoHasAudio,
              missing: hasVideo ? "이 영상에는 원래 소리가 없어요" : "먼저 비디오를 만들어 주세요",
              onToggle: () => void setMergeOption({ ambient: !wantAmbient })
            })}
          {mergeChip("🎙️ 성우", hasVoiceFile, {
            checked: wantVoice,
            available: hasVoiceFile,
            missing: "먼저 [나레이션 생성]을 해 주세요",
            onToggle: () => void setMergeOption({ voice: !wantVoice })
          })}
          {mergeChip("💬 자막", hasNarration, {
            checked: wantSubs,
            available: hasNarration,
            missing: "나레이션이 없어 자막이 없어요",
            onToggle: () => void setMergeOption({ subtitles: !wantSubs })
          })}
          {busy === "merge_opt" && <span style={{ fontSize: "10.5px", color: "#64748b" }}>저장 중...</span>}
        </div>
        {isFinishedClip && (
          <span style={{ fontSize: "10.5px", color: "#b45309" }}>📦 완성 영상: 영상 소리 그대로 합쳐요 (성우·자막을 켜면 화면만 교체로 바뀜)</span>
        )}
        <button
          type="button"
          className="primary-button"
          disabled={off || !hasVideo}
          onClick={() => void run("preview", () => buildScenePreview(projectId, scene.scene_id), "합치기 실패")}
          title={!hasVideo ? "먼저 아래에서 [비디오 생성]을 해 주세요" : !voiceSrc ? "성우 음성이 없으면 무음으로 합쳐져요 (먼저 [나레이션 생성] 추천)" : "이 씬 영상에 성우 음성과 자막을 입힙니다"}
          style={{
            width: "100%",
            fontSize: "12.5px",
            padding: "7px 10px",
            fontWeight: 700,
            ...(scene.preview_stale ? { background: "#f59e0b", borderColor: "#d97706", color: "#1c1917" } : {})
          }}
        >
          {busy === "preview" ? (
            <span style={{ display: "inline-flex", gap: "6px", alignItems: "center" }}>
              <span className="spinner-icon">⏳</span> 합치는 중... {elapsed}초
            </span>
          ) : !hasVideo ? (
            "🎞️ 합치기 (⚠️ 비디오 필요)"
          ) : scene.preview_stale ? (
            "⚠️ 바뀐 내용으로 다시 합치기"
          ) : previewSrc ? (
            "🔄 다시 합치기"
          ) : (
            `🎞️ ${mergeParts.join(" + ")} 합치기`
          )}
        </button>
        {scene.preview_stale && (
          <span style={{ fontSize: "11px", color: "#b45309" }}>영상·성우 음성·합치기 체크가 합친 뒤에 바뀌었어요. 다시 합쳐 주세요.</span>
        )}
        {previewSrc ? (
          <>
            <video key={previewSrc} controls preload="metadata" src={previewSrc} style={{ width: "100%", maxHeight: "300px", borderRadius: "6px", background: "#000" }} />
            <div style={{ display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" }}>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setBigPreview(true)}
                style={{ width: "auto", fontSize: "11.5px", padding: "4px 8px" }}
              >
                🔍 크게 보기
              </button>
              <span style={{ fontSize: "10.5px", color: "#475569" }}>
                {isFinishedClip ? (
                  "📦 완성 영상 (영상 소리 그대로)"
                ) : (
                  <>
                    {scene.preview_has_ambient ? "🌊 원래 소리 · " : ""}
                    {scene.preview_has_voice === false ? "🔇 성우 없음" : "🎙️ 성우 포함"} ·{" "}
                    {scene.preview_has_subtitles === false ? (
                      wantSubs && hasNarration ? (
                        <span style={{ color: "#b91c1c" }}>⚠️ 자막 없이 합쳐짐 (글꼴 확인)</span>
                      ) : (
                        "자막 뺌"
                      )
                    ) : (
                      "💬 자막 포함"
                    )}
                  </>
                )}
              </span>
            </div>
          </>
        ) : (
          <span style={{ fontSize: "11px", color: "#94a3b8" }}>
            {hasVideo ? "버튼을 누르면 결과 영상을 여기서 바로 확인할 수 있어요." : "비디오를 만들면 합칠 수 있어요."}
          </span>
        )}
      </div>

      {bigPreview && previewSrc && (
        <div
          role="dialog"
          aria-label="합친 결과 크게 보기"
          onClick={() => setBigPreview(false)}
          style={{ position: "fixed", inset: 0, zIndex: 1000, background: "rgba(2, 6, 23, 0.88)", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: "10px", padding: "16px" }}
        >
          <div style={{ color: "#f8fafc", fontSize: "14px", fontWeight: 700 }}>
            🎞️ Scene {scene.scene_id} 합친 결과 {scene.title ? `· ${scene.title}` : ""}
          </div>
          <video
            controls
            autoPlay
            src={previewSrc}
            onClick={(e) => e.stopPropagation()}
            style={{ maxWidth: "min(96vw, 1200px)", maxHeight: "82vh", borderRadius: "8px", background: "#000" }}
          />
          <button type="button" className="secondary-button" onClick={() => setBigPreview(false)} style={{ width: "auto", padding: "6px 14px" }}>
            ✕ 닫기
          </button>
        </div>
      )}

      {subsOpen && (
        <div style={{ flexBasis: "100%", gridColumn: "1 / -1" }}>
          <SceneFinishPanel projectId={projectId} scene={scene} disabled={disabled} onUpdated={onUpdated} only="subtitles" defaultOpen onClose={() => setSubsOpen(false)} />
        </div>
      )}

      {error && <div style={{ flexBasis: "100%", fontSize: "12px", color: "#b91c1c" }}>⚠️ {error}</div>}
    </div>
  );
}
