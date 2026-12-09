import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import { applyAllScenes, listSettingsSources, loadLastProductionSettings, updateProductionSettings, type SettingsSource } from "../api";
import { VoiceSettingsBlock } from "./VoiceSettingsBlock";
import { SubtitleStyleBlock } from "./SubtitleStyleBlock";
import type { AspectRatio, ProductionState } from "../types";
import { CharacterCastPanel } from "./CharacterCastPanel";
import { CustomStyleConverter } from "./CustomStyleConverter";
import { IMAGE_MODELS, ModelSelectorModal, VIDEO_MODELS, type ModelOption } from "./ModelSelectorModal";
import { STUDIO_VISUAL_STYLES } from "../visualStyles";
import { styleDirective } from "../styleDirectives";

/**
 * 제작 설정 (씬 일괄 적용 다음 단계)
 *   ① 비주얼 스타일 · 주인공/조연 · 화면비
 *   ② 이미지 / 비디오 모델
 *   ③ 모델별 전체 지시문 (모든 씬 프롬프트 뒤에 붙음)
 *   ④ [🚀 전체 씬에 일괄 적용]
 */
interface ProductionSetupPanelProps {
  readonly projectId: string;
  readonly productionState: ProductionState | null;
  readonly isBusy: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

const DEFAULT_IMAGE_MODEL = "nano_banana_pro";
const DEFAULT_VIDEO_MODEL = "grok_video_v15_lite";

function StepTitle({ n, children }: { readonly n: string; readonly children: ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
      <span
        style={{
          background: "#6366f1",
          color: "#fff",
          borderRadius: "999px",
          width: "22px",
          height: "22px",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: "12px",
          fontWeight: "bold",
          flexShrink: 0
        }}
      >
        {n}
      </span>
      <strong style={{ color: "#e0e7ff", fontSize: "14px" }}>{children}</strong>
    </div>
  );
}

function DirectiveBox({
  kind,
  styleLabel,
  value,
  enabled,
  onChange,
  onSave,
  onReset,
  onToggle
}: {
  readonly kind: string;
  readonly styleLabel: string;
  readonly value: string;
  readonly enabled: boolean;
  readonly onChange: (v: string) => void;
  readonly onSave: (v: string) => void;
  readonly onReset: () => void;
  readonly onToggle: (on: boolean) => void;
}) {
  return (
    <div
      style={{
        border: "1px dashed rgba(244, 114, 182, 0.6)",
        borderRadius: "8px",
        padding: "8px 10px",
        background: "rgba(244, 114, 182, 0.06)",
        opacity: enabled ? 1 : 0.55
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "6px", flexWrap: "wrap", marginBottom: "4px" }}>
        <span style={{ fontSize: "11.5px", color: "#f9a8d4", fontWeight: "bold" }}>
          🎨 {styleLabel} 기본 {kind} 지시문 (스타일 형태 + 주인공·배경 자연스럽게)
        </span>
        <span style={{ display: "inline-flex", gap: "6px", alignItems: "center" }}>
          <label style={{ fontSize: "11px", color: "#fbcfe8", display: "inline-flex", alignItems: "center", gap: "4px", cursor: "pointer" }}>
            <input type="checkbox" checked={enabled} onChange={(e) => onToggle(e.target.checked)} />
            사용
          </label>
          <button
            type="button"
            onClick={onReset}
            style={{ fontSize: "11px", background: "transparent", color: "#fbcfe8", border: "1px solid rgba(244,114,182,0.5)", borderRadius: "5px", padding: "1px 6px", cursor: "pointer" }}
            title="현재 선택한 스타일의 기본 지시문으로 되돌립니다"
          >
            ↺ 기본값
          </button>
        </span>
      </div>
      <textarea
        value={value}
        disabled={!enabled}
        onChange={(e) => onChange(e.target.value)}
        onBlur={() => onSave(value)}
        placeholder="이 스타일은 기본 지시문이 없습니다. 직접 입력할 수 있어요."
        style={{
          width: "100%",
          boxSizing: "border-box",
          minHeight: "70px",
          padding: "6px 8px",
          borderRadius: "6px",
          border: "1px solid rgba(244,114,182,0.35)",
          background: "rgba(15,23,42,0.85)",
          color: "#fce7f3",
          fontSize: "11.5px",
          fontFamily: "inherit",
          resize: "vertical"
        }}
      />
    </div>
  );
}

function ModelCard({
  label,
  accent,
  icon,
  model,
  onOpen
}: {
  readonly label: string;
  readonly accent: string;
  readonly icon: string;
  readonly model: ModelOption;
  readonly onOpen: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      title="클릭하여 모델 변경"
      style={{
        background: "rgba(15, 23, 42, 0.75)",
        border: `1px solid ${accent}`,
        borderRadius: "10px",
        padding: "0.8rem 1rem",
        cursor: "pointer",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        width: "100%",
        textAlign: "left",
        color: "inherit"
      }}
    >
      <span style={{ display: "flex", alignItems: "center", gap: "0.75rem", minWidth: 0 }}>
        <span style={{ fontSize: "22px" }}>{icon}</span>
        <span style={{ minWidth: 0 }}>
          <span style={{ display: "block", fontSize: "11px", color: accent, fontWeight: 600 }}>{label} (클릭하여 변경)</span>
          <strong style={{ display: "block", fontSize: "0.95rem", color: "#f8fafc" }}>
            {model.name}
            {model.badge && (
              <span style={{ marginLeft: "6px", fontSize: "10px", background: accent, color: "#0f172a", padding: "1px 5px", borderRadius: "3px" }}>
                {model.badge}
              </span>
            )}
          </strong>
          <span style={{ display: "block", color: "#94a3b8", fontSize: "11px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
            {model.description}
          </span>
        </span>
      </span>
      <span style={{ color: accent, fontSize: "18px", fontWeight: "bold", paddingLeft: "0.5rem" }}>›</span>
    </button>
  );
}

export function ProductionSetupPanel({ projectId, productionState, isBusy, onUpdated }: ProductionSetupPanelProps) {
  const savedStyleId = productionState?.default_style_id ?? "vintage_anime";
  const savedAspect: AspectRatio = productionState?.aspect_ratio ?? "9:16";
  const savedImageModel = productionState?.image_model ?? DEFAULT_IMAGE_MODEL;
  const savedVideoModel = productionState?.video_model ?? DEFAULT_VIDEO_MODEL;
  const savedImagePrompt = productionState?.image_global_prompt ?? "";
  const savedVideoPrompt = productionState?.video_global_prompt ?? "";

  const [styleId, setStyleId] = useState(savedStyleId);
  const [customStyle, setCustomStyle] = useState(
    savedStyleId === "custom" ? productionState?.default_style_hint ?? "" : ""
  );
  const [aspect, setAspect] = useState<AspectRatio>(savedAspect);
  const [imageModel, setImageModel] = useState(savedImageModel);
  const [videoModel, setVideoModel] = useState(savedVideoModel);
  const [imagePrompt, setImagePrompt] = useState(savedImagePrompt);
  const [videoPrompt, setVideoPrompt] = useState(savedVideoPrompt);
  const savedWorld = productionState?.world_setting ?? "";
  const savedImageDirective = productionState?.image_style_directive ?? "";
  const savedVideoDirective = productionState?.video_style_directive ?? "";
  const directiveEnabled = productionState?.style_directive_enabled ?? true;
  const [world, setWorld] = useState(savedWorld);
  const [imageDirective, setImageDirective] = useState(savedImageDirective);
  const [videoDirective, setVideoDirective] = useState(savedVideoDirective);
  const [modalMode, setModalMode] = useState<"image" | "video" | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingLast, setLoadingLast] = useState(false);
  const [lastNotice, setLastNotice] = useState<string | null>(null);
  const [sources, setSources] = useState<SettingsSource[] | null>(null);
  const [cacheBuster, setCacheBuster] = useState(() => Date.now());

  // 저장된 프로젝트 설정이 바뀌면(다른 프로젝트 선택, 적용 완료 등) 선택값을 맞춤
  useEffect(() => {
    setStyleId(savedStyleId);
    if (savedStyleId === "custom") setCustomStyle(productionState?.default_style_hint ?? "");
  }, [savedStyleId, productionState?.default_style_hint]);
  useEffect(() => setAspect(savedAspect), [savedAspect]);
  useEffect(() => setImageModel(savedImageModel), [savedImageModel]);
  useEffect(() => setVideoModel(savedVideoModel), [savedVideoModel]);
  useEffect(() => setImagePrompt(savedImagePrompt), [savedImagePrompt]);
  useEffect(() => setVideoPrompt(savedVideoPrompt), [savedVideoPrompt]);
  useEffect(() => setWorld(savedWorld), [savedWorld]);
  useEffect(() => setImageDirective(savedImageDirective), [savedImageDirective]);
  useEffect(() => setVideoDirective(savedVideoDirective), [savedVideoDirective]);
  useEffect(() => setCacheBuster(Date.now()), [productionState]);

  const scenes = productionState?.video_scenes ?? [];
  const stylePreset = STUDIO_VISUAL_STYLES.find((s) => s.id === styleId) ?? STUDIO_VISUAL_STYLES[0];
  const styleHint = styleId === "custom" ? customStyle.trim() || STUDIO_VISUAL_STYLES[0].promptHint : stylePreset.promptHint;
  const imageOpt = IMAGE_MODELS.find((m) => m.id === imageModel) ?? IMAGE_MODELS[0];
  const videoOpt = VIDEO_MODELS.find((m) => m.id === videoModel) ?? VIDEO_MODELS[0];

  // 선택은 바로 프로젝트에 저장(새로고침해도 유지)하고, 씬에 반영됐는지는 마지막 [일괄 적용] 기준으로 비교
  async function persist(payload: Parameters<typeof updateProductionSettings>[1]) {
    try {
      onUpdated(await updateProductionSettings(projectId, payload));
    } catch (err) {
      setError(err instanceof Error ? err.message : "설정 저장 실패");
    }
  }

  // 📥 다른 프로젝트 목록 열기/닫기
  async function toggleSources() {
    if (sources) {
      setSources(null);
      return;
    }
    setError(null);
    try {
      setSources((await listSettingsSources(projectId)).sources);
    } catch (err) {
      setError(err instanceof Error ? err.message : "프로젝트 목록을 불러오지 못했어요.");
    }
  }

  // 📥 고른 프로젝트의 제작 설정을 이 프로젝트에 불러옴
  async function loadFrom(src: SettingsSource) {
    if (!window.confirm(`'${src.project_title}' 프로젝트의 제작 설정(스타일·세계관·모델·지시문·성우·자막·화면비)과 🎬 전체 씬 합치기 설정(대제목·띠·전환 효과)을 이 프로젝트에 불러올까요?\n지금 이 프로젝트의 제작 설정은 바뀌어요. (대본·씬·이미지는 그대로)`)) return;
    setLoadingLast(true);
    setError(null);
    try {
      onUpdated(await loadLastProductionSettings(projectId, src.project_id));
      window.dispatchEvent(new CustomEvent("merge-settings-reload"));  // 🎬 전체 씬 합치기 설정도 함께 불러옴
      setSources(null);
      setLastNotice(`📥 '${src.project_title}' 제작 설정과 🎬 전체 씬 합치기 설정(대제목·띠·전환)을 불러왔어요. 이미 만든 씬에 반영하려면 [③ 전체 씬 일괄 적용]을 누르세요.`);
    } catch (err) {
      const raw = err instanceof Error ? err.message : String(err);
      let msg = raw;
      try {
        const d = (JSON.parse(raw) as { detail?: unknown }).detail;
        if (typeof d === "string") msg = d;
      } catch {
        /* 그대로 */
      }
      setError(msg);
    } finally {
      setLoadingLast(false);
    }
  }

  // 스타일 기본 지시문이 비어 있으면 현재 스타일 기본값으로 한 번 채움
  useEffect(() => {
    if (!productionState || !directiveEnabled) return;
    const d = styleDirective(savedStyleId);
    if (d && !savedImageDirective && !savedVideoDirective) {
      void persist({ image_style_directive: d.image, video_style_directive: d.video });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [savedStyleId, savedImageDirective, savedVideoDirective, directiveEnabled, Boolean(productionState)]);

  const first = scenes[0];
  const applied = productionState?.applied_settings ?? {
    aspect_ratio: savedAspect,
    default_style_id: first?.style_id ?? undefined,
    default_style_hint: first?.style_hint ?? undefined,
    image_model: first?.image_model ?? undefined,
    video_model: first?.video_model ?? undefined,
    world_setting: ""
  };
  const changed = {
    style: styleId !== applied.default_style_id || (styleId === "custom" && styleHint !== applied.default_style_hint),
    aspect: aspect !== (applied.aspect_ratio ?? savedAspect),
    image: imageModel !== applied.image_model,
    video: videoModel !== applied.video_model,
    imagePrompt: false,
    videoPrompt: false,
    world: world.trim() !== (applied.world_setting ?? "").trim()
  };
  const pending = changed.style || changed.aspect || changed.image || changed.video || changed.world;
  const appliedVideoName = VIDEO_MODELS.find((m) => m.id === applied.video_model)?.name ?? applied.video_model ?? "없음";
  const appliedImageName = IMAGE_MODELS.find((m) => m.id === applied.image_model)?.name ?? applied.image_model ?? "없음";

  async function handleApply() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const next = await applyAllScenes(projectId, {
        style_id: styleId,
        style_hint: styleHint,
        aspect_ratio: aspect,
        image_model: imageModel,
        video_model: videoModel,
        image_global_prompt: imagePrompt.trim(),
        video_global_prompt: videoPrompt.trim(),
        world_setting: world.trim(),
        image_style_directive: imageDirective.trim(),
        video_style_directive: videoDirective.trim()
      });
      onUpdated(next);
      setMessage(
        `✅ ${(next.video_scenes ?? []).length}개 씬 전체에 적용했습니다. 아래 씬 카드에서 씬별로 확인·수정한 뒤 이미지/영상을 만드세요.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "전체 씬 일괄 적용 실패");
    } finally {
      setBusy(false);
    }
  }

  const chip = (label: string, value: string, isChanged: boolean) => (
    <span
      key={label}
      style={{
        fontSize: "12px",
        padding: "4px 9px",
        borderRadius: "999px",
        background: isChanged ? "rgba(251,191,36,0.2)" : "rgba(255,255,255,0.08)",
        border: isChanged ? "1px solid #fbbf24" : "1px solid rgba(255,255,255,0.15)",
        color: isChanged ? "#fde68a" : "#e2e8f0"
      }}
    >
      {label} <strong>{value}</strong>
      {isChanged ? " · 변경됨" : ""}
    </span>
  );

  const textareaStyle = {
    width: "100%",
    boxSizing: "border-box",
    minHeight: "64px",
    padding: "8px 10px",
    borderRadius: "8px",
    border: "1px solid #475569",
    background: "#0f172a",
    color: "#f8fafc",
    fontSize: "12.5px",
    fontFamily: "inherit",
    resize: "vertical"
  } as const;

  if (scenes.length === 0) {
    return (
      <section className="panel" aria-labelledby="setup-title" style={{ gridColumn: "1 / -1" }}>
        <p className="eyebrow">Setup</p>
        <h2 id="setup-title">제작 설정 (스타일 · 캐릭터 · 모델)</h2>
        <p className="empty-state">위 대본 패널에서 [🎬 씬 일괄 적용하기]를 먼저 눌러 씬 카드를 만들면 여기서 전체 설정을 할 수 있습니다.</p>
      </section>
    );
  }

  return (
    <section
      className="panel"
      aria-labelledby="setup-title"
      style={{ gridColumn: "1 / -1", background: "linear-gradient(135deg, #1e1b4b 0%, #0f172a 100%)", border: "1.5px solid #6366f1", color: "#e2e8f0" }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", flexWrap: "wrap", gap: "8px", marginBottom: "0.9rem" }}>
        <div>
          <p className="eyebrow" style={{ color: "#a5b4fc" }}>Setup</p>
          <h2 id="setup-title" style={{ color: "#f8fafc", margin: 0 }}>제작 설정 → 전체 씬 일괄 적용</h2>
        </div>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "6px" }}>
          <button
            type="button"
            onClick={() => void toggleSources()}
            disabled={loadingLast || isBusy || busy}
            title="다른 프로젝트를 골라 그 제작 설정을 이 프로젝트에 가져와요. (새 프로젝트는 마지막으로 직접 바꾼 설정으로 자동 시작)"
            style={{ background: "#312e81", color: "#e0e7ff", border: "1px solid #818cf8", borderRadius: "8px", padding: "5px 12px", fontSize: "12px", fontWeight: 700, cursor: "pointer" }}
          >
            {loadingLast ? "⏳ 불러오는 중…" : sources ? "닫기" : "📥 다른 프로젝트 설정 불러오기"}
          </button>
          <span style={{ fontSize: "12px", color: "#a5b4fc" }}>
            ① 스타일·배경·캐릭터·화면비 → ② 모델·지시문 → ③ 일괄 적용 → 아래 씬 카드에서 디테일 수정
          </span>
        </div>
      </div>
      {sources && (
        <div style={{ border: "1px solid #818cf8", borderRadius: "10px", background: "rgba(49,46,129,0.35)", padding: "10px 12px", margin: "-0.3rem 0 0.9rem", display: "flex", flexDirection: "column", gap: "6px" }}>
          <div style={{ fontSize: "12.5px", fontWeight: 700, color: "#e0e7ff" }}>📥 어느 프로젝트 설정을 가져올까요?</div>
          {sources.length === 0 && <div style={{ fontSize: "12px", color: "#94a3b8" }}>다른 프로젝트에 저장된 제작 설정이 없어요.</div>}
          {sources.map((src) => {
            const styleLabel =
              src.default_style_id === "custom"
                ? `✍️ 직접 입력: ${src.default_style_hint.slice(0, 50)}${src.default_style_hint.length > 50 ? "…" : ""}`
                : STUDIO_VISUAL_STYLES.find((st) => st.id === src.default_style_id)?.label ?? src.default_style_id;
            const vLabel = VIDEO_MODELS.find((m) => m.id === src.video_model)?.name ?? src.video_model;
            return (
              <div key={src.project_id} style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap", padding: "6px 8px", borderRadius: "8px", background: "rgba(15,23,42,0.6)" }}>
                <strong style={{ fontSize: "12.5px", color: "#f8fafc", minWidth: "140px" }}>{src.project_title}</strong>
                <span
                  style={{
                    fontSize: "10.5px",
                    padding: "1px 7px",
                    borderRadius: "999px",
                    background: src.customized ? "rgba(34,197,94,0.18)" : "rgba(148,163,184,0.18)",
                    color: src.customized ? "#86efac" : "#94a3b8"
                  }}
                >
                  {src.customized ? "직접 설정" : "기본값"}
                </span>
                <span style={{ fontSize: "11.5px", color: "#cbd5e1", flex: "1 1 260px" }}>
                  🎨 {styleLabel} · 🎬 {vLabel} · 🎙️ {src.tts_voice}
                  {src.world_setting ? ` · 🌍 ${src.world_setting}` : ""}
                </span>
                <button
                  type="button"
                  disabled={loadingLast}
                  onClick={() => void loadFrom(src)}
                  style={{ background: "#6366f1", color: "#fff", border: "none", borderRadius: "7px", padding: "4px 12px", fontSize: "12px", fontWeight: 700, cursor: "pointer" }}
                >
                  불러오기
                </button>
              </div>
            );
          })}
        </div>
      )}
      {lastNotice && (
        <div style={{ fontSize: "12px", color: "#86efac", margin: "-0.4rem 0 0.8rem" }}>
          {lastNotice}{" "}
          <button type="button" onClick={() => setLastNotice(null)} style={{ background: "transparent", border: "none", color: "#94a3b8", cursor: "pointer" }}>✕</button>
        </div>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
        {/* ① 비주얼 스타일 / 화면비 / 캐릭터 */}
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "8px" }}>
            <StepTitle n="1">비주얼 스타일 (현재 선택: {stylePreset.label})</StepTitle>
            <div style={{ display: "inline-flex", alignItems: "center", gap: "6px" }} role="group" aria-label="화면비">
              <span style={{ color: "#c7d2fe", fontSize: "12px", fontWeight: "bold" }}>📐 화면비</span>
              {(["9:16", "16:9"] as AspectRatio[]).map((ar) => (
                <button
                  key={ar}
                  type="button"
                  onClick={() => {
                    setAspect(ar);
                    void persist({ aspect_ratio: ar });
                  }}
                  title={ar === "9:16" ? "세로 쇼츠 (1080x1920)" : "가로 영상 (1920x1080)"}
                  style={{
                    background: aspect === ar ? "#22d3ee" : "rgba(255,255,255,0.08)",
                    color: aspect === ar ? "#0f172a" : "#cbd5e1",
                    border: aspect === ar ? "2px solid #67e8f9" : "1px solid rgba(255,255,255,0.18)",
                    borderRadius: "6px",
                    padding: "4px 10px",
                    fontWeight: "bold",
                    fontSize: "12px",
                    cursor: "pointer"
                  }}
                >
                  {ar === "9:16" ? "📱 9:16" : "🖥️ 16:9"}
                </button>
              ))}
            </div>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
            {STUDIO_VISUAL_STYLES.map((st) => {
              const selected = st.id === styleId;
              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => {
                    setStyleId(st.id);
                    if (st.id !== "custom") {
                      const d = styleDirective(st.id);
                      void persist({
                        default_style_id: st.id,
                        default_style_hint: st.promptHint,
                        ...(d ? { image_style_directive: d.image, video_style_directive: d.video } : {})
                      });
                    }
                  }}
                  style={{
                    background: selected ? "#6366f1" : "rgba(255,255,255,0.08)",
                    color: selected ? "#ffffff" : "#cbd5e1",
                    border: selected ? "2px solid #a5b4fc" : "1px solid rgba(255,255,255,0.18)",
                    borderRadius: "8px",
                    padding: "6px 11px",
                    fontWeight: selected ? "bold" : 600,
                    fontSize: "12px",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: "6px"
                  }}
                >
                  <span>{st.label}</span>
                  <small style={{ fontSize: "11px", opacity: 0.85, background: "rgba(0,0,0,0.25)", padding: "2px 6px", borderRadius: "999px" }}>
                    {st.badge}
                  </small>
                </button>
              );
            })}
          </div>
          {styleId === "custom" && (
            <CustomStyleConverter
              projectId={projectId}
              appliedStyle={customStyle}
              imageDirective={imageDirective}
              videoDirective={videoDirective}
              world={world}
              disabled={isBusy || busy}
              onApply={async (p) => {
                setCustomStyle(p.style_hint);
                await persist({
                  default_style_id: "custom",
                  default_style_hint: p.style_hint,
                  image_style_directive: p.image_directive,
                  video_style_directive: p.video_directive,
                  style_directive_enabled: true,
                  ...(p.world_setting !== undefined ? { world_setting: p.world_setting } : {})
                });
              }}
              onStyleEdit={async (text) => {
                setCustomStyle(text);
                await persist({ default_style_id: "custom", default_style_hint: text });
              }}
            />
          )}
          <label style={{ display: "block" }}>
            <span style={{ fontSize: "12px", color: "#fcd34d", fontWeight: "bold", display: "block", marginBottom: "4px" }}>
              🌍 스토리 전체 배경 / 세계관 지시문 (모든 씬 배경이 이 안에서 자연스럽게 이어짐){changed.world ? " · 변경됨" : ""}
            </span>
            <textarea
              value={world}
              onChange={(e) => setWorld(e.target.value)}
              onBlur={() => world.trim() !== savedWorld.trim() && void persist({ world_setting: world.trim() })}
              placeholder="예: 현대 서울 도심 직장인 사회 / 낡은 과학 실험실에서 실험을 반복하는 연구원의 이야기 / 조선시대 목공방이 있는 작은 시골 마을"
              style={{ ...textareaStyle, minHeight: "56px", border: "1px solid #a16207" }}
            />
          </label>
          <CharacterCastPanel
            projectId={projectId}
            productionState={productionState}
            imageModel={imageModel}
            styleHint={styleHint}
            cacheBuster={cacheBuster}
            disabled={isBusy || busy}
            onUpdated={onUpdated}
          />
        </div>

        {/* ② 모델 + ③ 모델별 전체 지시문 */}
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          <StepTitle n="2">이미지 / 비디오 모델 · 전체 지시문</StepTitle>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "0.75rem" }}>
            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
              <ModelCard label="이미지 모델" accent="#38bdf8" icon="🖼️" model={imageOpt} onOpen={() => setModalMode("image")} />
              <label>
                <span style={{ fontSize: "11.5px", color: "#7dd3fc", fontWeight: "bold", display: "block", marginBottom: "3px" }}>
                  🖼️ 이미지 AI 전체 지시문 (모든 씬 이미지 프롬프트 뒤에 붙음){changed.imagePrompt ? " · 변경됨" : ""}
                </span>
                <textarea
                  value={imagePrompt}
                  onChange={(e) => setImagePrompt(e.target.value)}
                  onBlur={() => imagePrompt.trim() !== savedImagePrompt.trim() && void persist({ image_global_prompt: imagePrompt.trim() })}
                  placeholder="예: soft pastel color palette, warm rim light, character always centered, no background crowd"
                  style={textareaStyle}
                />
              </label>
              <DirectiveBox
                kind="이미지"
                styleLabel={stylePreset.label}
                value={imageDirective}
                enabled={directiveEnabled}
                onChange={setImageDirective}
                onSave={(v) => v.trim() !== savedImageDirective.trim() && void persist({ image_style_directive: v.trim() })}
                onReset={() => {
                  const d = styleDirective(styleId);
                  if (d) void persist({ image_style_directive: d.image });
                }}
                onToggle={(on) => void persist({ style_directive_enabled: on })}
              />
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
              <ModelCard label="비디오 모델" accent="#a78bfa" icon="🎬" model={videoOpt} onOpen={() => setModalMode("video")} />
              <label>
                <span style={{ fontSize: "11.5px", color: "#c4b5fd", fontWeight: "bold", display: "block", marginBottom: "3px" }}>
                  🎬 영상 AI 전체 지시문 (모든 씬 영상 프롬프트 뒤에 붙음){changed.videoPrompt ? " · 변경됨" : ""}
                </span>
                <textarea
                  value={videoPrompt}
                  onChange={(e) => setVideoPrompt(e.target.value)}
                  onBlur={() => videoPrompt.trim() !== savedVideoPrompt.trim() && void persist({ video_global_prompt: videoPrompt.trim() })}
                  placeholder="예: slow and gentle camera moves, keep the character's face stable, 24fps cinematic motion"
                  style={textareaStyle}
                />
              </label>
              <DirectiveBox
                kind="영상"
                styleLabel={stylePreset.label}
                value={videoDirective}
                enabled={directiveEnabled}
                onChange={setVideoDirective}
                onSave={(v) => v.trim() !== savedVideoDirective.trim() && void persist({ video_style_directive: v.trim() })}
                onReset={() => {
                  const d = styleDirective(styleId);
                  if (d) void persist({ video_style_directive: d.video });
                }}
                onToggle={(on) => void persist({ style_directive_enabled: on })}
              />
            </div>
          </div>
          <span style={{ fontSize: "11px", color: "#94a3b8" }}>
            생성할 때 각 씬 프롬프트 끝에 [스타일 기본 지시문] → [전체 지시문] 순서로 덧붙여 AI에게 전달됩니다. 어떤 모델로 만들지는 위 모델 카드에서 고르세요.
          </span>
        </div>

        {/* 🎙️ 나레이션 성우 (OpenAI 13종 + 톤 지시문) */}
        <VoiceSettingsBlock projectId={projectId} productionState={productionState} onUpdated={onUpdated} />

        {/* 💬 자막 스타일 */}
        <SubtitleStyleBlock projectId={projectId} productionState={productionState} onUpdated={onUpdated} />

        {/* ④ 일괄 적용 */}
        <div
          style={{
            padding: "0.9rem 1rem",
            borderRadius: "10px",
            border: pending ? "2px solid #fbbf24" : "1.5px solid rgba(34, 211, 238, 0.5)",
            background: "rgba(8, 47, 73, 0.6)",
            display: "flex",
            flexDirection: "column",
            gap: "0.6rem"
          }}
        >
          <StepTitle n="3">전체 씬 일괄 적용</StepTitle>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
            {chip("🎨", stylePreset.label, changed.style)}
            {chip("🦸", productionState?.has_character_ref ? "주인공 고정" : "주인공 없음", false)}
            {chip("🎭", `조연 ${(productionState?.supporting_characters ?? []).length}명`, false)}
            {chip("📐", aspect, changed.aspect)}
            {chip("🌍", world.trim() ? (world.trim().length > 18 ? `${world.trim().slice(0, 18)}…` : world.trim()) : "배경 지시 없음", changed.world)}
            {chip("🖼️", imageOpt.name, changed.image)}
            {chip("🎬", videoOpt.name, changed.video)}
            {chip("📝", imagePrompt.trim() || videoPrompt.trim() ? "전체 지시문 있음 (생성 시 자동 적용)" : "전체 지시문 없음", false)}
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
            <span style={{ fontSize: "12px", color: "#cbd5e1" }}>
              {pending
                ? `노란색 항목이 아직 씬에 반영되지 않았습니다 (지금 씬들은 🖼️ ${appliedImageName} · 🎬 ${appliedVideoName}). 누르면 모든 씬에 똑같이 들어가고 프롬프트가 다시 만들어집니다.`
                : `현재 설정이 ${scenes.length}개 씬 전체에 반영되어 있습니다.`}
            </span>
            <button
              type="button"
              onClick={handleApply}
              disabled={isBusy || busy}
              style={{
                background: "linear-gradient(135deg, #06b6d4 0%, #8b5cf6 100%)",
                color: "#ffffff",
                border: "none",
                borderRadius: "8px",
                padding: "10px 20px",
                fontWeight: "bold",
                fontSize: "14px",
                cursor: isBusy || busy ? "not-allowed" : "pointer",
                boxShadow: pending ? "0 0 14px rgba(251,191,36,0.45)" : "none"
              }}
            >
              {busy ? "⏳ 전체 씬에 적용 중..." : `🚀 전체 씬(${scenes.length}개)에 일괄 적용`}
            </button>
          </div>
          {message && <div style={{ fontSize: "12px", color: "#86efac" }}>{message}</div>}
          {error && <div style={{ fontSize: "12px", color: "#fca5a5" }}>⚠️ {error}</div>}
        </div>
      </div>

      {modalMode && (
        <ModelSelectorModal
          mode={modalMode}
          title={modalMode === "image" ? "🖼️ 이미지 생성 모델 선택" : "🎬 비디오 생성 모델 선택"}
          selectedModelId={modalMode === "image" ? imageModel : videoModel}
          onSelect={(id) => {
            if (modalMode === "image") {
              setImageModel(id);
              void persist({ image_model: id });
            } else {
              setVideoModel(id);
              void persist({ video_model: id });
            }
          }}
          onClose={() => setModalMode(null)}
        />
      )}
    </section>
  );
}
