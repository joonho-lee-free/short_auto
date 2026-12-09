// ✨ 직접 스타일 입력: 한국어로 느낌을 적고 → 영어 스타일 문장 + 이미지/영상 기본 지시문으로 변환 → 확인 후 적용
// - 적용 전에 결과를 고칠 수 있음, 적용 후 [↶ 되돌리기] 가능
// - 장소·시대 표현은 세계관 칸으로 옮기도록 제안
// - [💾 내 스타일로 저장] → 모든 프로젝트에서 칩으로 바로 선택
import { useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";
import { convertStyle, deleteSavedStyle, listSavedStyles, saveStyle, type SavedStyle, type StyleConvertResult } from "../api";
import { STYLE_DIRECTIVES } from "../styleDirectives";
import { STUDIO_VISUAL_STYLES } from "../visualStyles";

export interface StyleApplyPayload {
  style_hint: string;
  image_directive: string;
  video_directive: string;
  /** 세계관 칸에 넣을 최종 문장 (undefined = 세계관은 그대로) */
  world_setting?: string;
}

interface Snapshot {
  style_hint: string;
  image_directive: string;
  video_directive: string;
  world_setting: string;
}

interface Props {
  readonly projectId: string;
  /** 지금 프로젝트에 저장된 영어 스타일 문장 */
  readonly appliedStyle: string;
  readonly imageDirective: string;
  readonly videoDirective: string;
  readonly world: string;
  readonly disabled?: boolean;
  readonly onApply: (payload: StyleApplyPayload) => Promise<void>;
  /** 적용된 영어 스타일 문장만 직접 고쳐 저장 */
  readonly onStyleEdit: (text: string) => Promise<void>;
}

const box: CSSProperties = {
  border: "1px solid rgba(250, 204, 21, 0.45)",
  borderRadius: "10px",
  padding: "10px 12px",
  background: "rgba(250, 204, 21, 0.05)",
  display: "flex",
  flexDirection: "column",
  gap: "8px"
};

const field: CSSProperties = {
  width: "100%",
  boxSizing: "border-box",
  padding: "7px 9px",
  borderRadius: "6px",
  border: "1px solid rgba(255,255,255,0.18)",
  background: "rgba(15,23,42,0.85)",
  color: "#e2e8f0",
  fontSize: "12px",
  fontFamily: "inherit",
  resize: "vertical"
};

const smallBtn = (bg: string, color = "#0f172a"): CSSProperties => ({
  background: bg,
  color,
  border: "none",
  borderRadius: "7px",
  padding: "6px 12px",
  fontWeight: "bold",
  fontSize: "12px",
  cursor: "pointer"
});

const ghostBtn: CSSProperties = {
  background: "transparent",
  color: "#cbd5e1",
  border: "1px solid rgba(255,255,255,0.25)",
  borderRadius: "7px",
  padding: "5px 10px",
  fontSize: "11.5px",
  cursor: "pointer"
};

function errText(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    if (typeof parsed.detail === "string") return parsed.detail;
  } catch {
    /* 그대로 */
  }
  return raw;
}

function sourceKey(projectId: string) {
  return `shorts_auto_style_src_${projectId}`;
}

/** 아래 기본 지시문이 아직 다른 프리셋 스타일 문장이면 그 스타일 이름 */
function presetOwner(imageDirective: string, videoDirective: string): string | null {
  for (const [id, d] of Object.entries(STYLE_DIRECTIVES)) {
    if ((imageDirective && imageDirective.trim() === d.image) || (videoDirective && videoDirective.trim() === d.video)) {
      return STUDIO_VISUAL_STYLES.find((s) => s.id === id)?.label ?? id;
    }
  }
  return null;
}

export function CustomStyleConverter({
  projectId,
  appliedStyle,
  imageDirective,
  videoDirective,
  world,
  disabled,
  onApply,
  onStyleEdit
}: Props) {
  const [source, setSource] = useState("");
  const [result, setResult] = useState<StyleConvertResult | null>(null);
  const [draft, setDraft] = useState<{ style: string; image: string; video: string; world: string }>({ style: "", image: "", video: "", world: "" });
  const [useWorld, setUseWorld] = useState(true);
  const [busy, setBusy] = useState<"convert" | "apply" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [undo, setUndo] = useState<Snapshot | null>(null);
  const [saved, setSaved] = useState<SavedStyle[]>([]);
  const [saveName, setSaveName] = useState("");
  const [styleText, setStyleText] = useState(appliedStyle);

  useEffect(() => setStyleText(appliedStyle), [appliedStyle]);

  // 프로젝트별 한국어 설명은 이 브라우저에 기억 (영어 문장은 프로젝트에 저장됨)
  useEffect(() => {
    try {
      setSource(localStorage.getItem(sourceKey(projectId)) ?? "");
    } catch {
      setSource("");
    }
    setResult(null);
    setUndo(null);
    setNotice(null);
    setError(null);
  }, [projectId]);

  useEffect(() => {
    listSavedStyles()
      .then((r) => setSaved(r.styles))
      .catch(() => setSaved([]));
  }, []);

  const staleOwner = useMemo(() => presetOwner(imageDirective, videoDirective), [imageDirective, videoDirective]);

  function rememberSource(text: string) {
    try {
      localStorage.setItem(sourceKey(projectId), text);
    } catch {
      /* 저장 안 돼도 동작에는 문제 없음 */
    }
  }

  async function runConvert() {
    const text = source.trim();
    if (!text) {
      setError("원하는 느낌을 먼저 적어 주세요. (예: 90년대 손그림 극장판 애니메이션 느낌에 따뜻한 조명)");
      return;
    }
    setBusy("convert");
    setError(null);
    setNotice(null);
    rememberSource(text);
    try {
      const r = await convertStyle(text);
      setResult(r);
      setDraft({ style: r.style_hint, image: r.image_directive, video: r.video_directive, world: r.world_hint });
      setUseWorld(Boolean(r.world_hint) && !world.trim().includes(r.world_hint));
      setSaveName(r.title || "");
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  function worldAfter(): string | undefined {
    const hint = draft.world.trim();
    if (!useWorld || !hint) return undefined;
    const cur = world.trim();
    if (!cur) return hint;
    if (cur.includes(hint)) return undefined;
    return `${cur} / ${hint}`;
  }

  async function apply(payload: StyleApplyPayload, label: string) {
    setBusy("apply");
    setError(null);
    const before: Snapshot = { style_hint: appliedStyle, image_directive: imageDirective, video_directive: videoDirective, world_setting: world };
    try {
      await onApply(payload);
      setUndo(before);
      setResult(null);
      setNotice(`✅ ${label} 적용했어요. 이미 만든 씬에 반영하려면 아래 [③ 전체 씬 일괄 적용] 후 시작 이미지를 다시 생성하세요.`);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function revert() {
    if (!undo) return;
    setBusy("apply");
    setError(null);
    try {
      await onApply({
        style_hint: undo.style_hint,
        image_directive: undo.image_directive,
        video_directive: undo.video_directive,
        world_setting: undo.world_setting
      });
      setUndo(null);
      setNotice("↶ 변환 전 상태로 되돌렸어요.");
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function saveMine() {
    const name = saveName.trim();
    if (!name) {
      setError("저장할 이름을 적어 주세요.");
      return;
    }
    setBusy("save");
    setError(null);
    try {
      const r = await saveStyle({
        name,
        source_text: source.trim(),
        style_hint: draft.style.trim(),
        image_directive: draft.image.trim(),
        video_directive: draft.video.trim(),
        world_hint: draft.world.trim()
      });
      setSaved(r.styles);
      setNotice(`💾 '${name}'(으)로 저장했어요. 다른 프로젝트에서도 아래 칩으로 바로 쓸 수 있어요.`);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function removeSaved(s: SavedStyle) {
    if (!window.confirm(`'${s.name}' 저장 스타일을 지울까요?`)) return;
    try {
      setSaved((await deleteSavedStyle(s.id)).styles);
    } catch (err) {
      setError(errText(err));
    }
  }

  const locked = Boolean(disabled) || busy !== null;

  return (
    <div style={box}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: "6px" }}>
        <strong style={{ color: "#fde68a", fontSize: "13px" }}>✨ 원하는 느낌을 한국어로 적고 → 프롬프트로 변환</strong>
        <span style={{ fontSize: "11px", color: "#94a3b8" }}>그림체·색감·조명 위주로 적어 주세요. 장소·시대는 세계관 칸으로 옮겨 드려요.</span>
      </div>

      {staleOwner && !result && (
        <div style={{ fontSize: "11.5px", color: "#fecaca", background: "rgba(239,68,68,0.12)", border: "1px solid rgba(239,68,68,0.4)", borderRadius: "6px", padding: "6px 8px" }}>
          ⚠️ 아래 이미지·영상 기본 지시문이 아직 <b>{staleOwner}</b> 스타일 문장이에요. 이대로 만들면 두 스타일이 섞여요. 아래에서 [✨ 프롬프트로 변환]을 눌러 바꿔 주세요.
        </div>
      )}

      <div style={{ display: "flex", gap: "8px", alignItems: "stretch", flexWrap: "wrap" }}>
        <textarea
          value={source}
          onChange={(e) => setSource(e.target.value)}
          onBlur={() => rememberSource(source.trim())}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void runConvert();
          }}
          placeholder="예: 90년대 손그림 극장판 애니메이션 느낌에 따뜻한 조명, 생활감 있는 실내 배경"
          disabled={locked}
          style={{ ...field, flex: "1 1 360px", minHeight: "54px" }}
        />
        <button type="button" onClick={() => void runConvert()} disabled={locked} style={{ ...smallBtn("#facc15"), minWidth: "150px", opacity: locked ? 0.6 : 1 }}>
          {busy === "convert" ? "⏳ 변환 중…" : "✨ 프롬프트로 변환"}
        </button>
      </div>

      {result && (
        <div style={{ display: "flex", flexDirection: "column", gap: "7px", border: "1px dashed rgba(250,204,21,0.6)", borderRadius: "8px", padding: "9px 10px", background: "rgba(15,23,42,0.5)" }}>
          <div style={{ fontSize: "12px", color: "#fde68a", fontWeight: "bold" }}>
            변환 결과 확인 {result.source === "ai" ? "(AI 변환)" : "(키워드 변환)"} — 고칠 곳이 있으면 고친 뒤 [적용]을 누르세요
          </div>
          {result.warning && <div style={{ fontSize: "11.5px", color: "#fdba74" }}>⚠️ {result.warning}</div>}
          {result.replaced_names.length > 0 && (
            <div style={{ fontSize: "11.5px", color: "#93c5fd" }}>
              ℹ️ 스튜디오·작가 이름({result.replaced_names.join(", ")})은 결과가 들쭉날쭉해서 특징 묘사로 바꿨어요.
            </div>
          )}
          <label>
            <span style={{ fontSize: "11.5px", color: "#e9d5ff", fontWeight: "bold" }}>🎨 스타일 문장 (모든 씬 이미지 프롬프트에 들어감)</span>
            <textarea value={draft.style} onChange={(e) => setDraft({ ...draft, style: e.target.value })} style={{ ...field, minHeight: "52px" }} />
          </label>
          <label>
            <span style={{ fontSize: "11.5px", color: "#f9a8d4", fontWeight: "bold" }}>🖼️ 기본 이미지 지시문 (아래 분홍 칸을 이걸로 바꿈)</span>
            <textarea value={draft.image} onChange={(e) => setDraft({ ...draft, image: e.target.value })} style={{ ...field, minHeight: "58px" }} />
          </label>
          <label>
            <span style={{ fontSize: "11.5px", color: "#f9a8d4", fontWeight: "bold" }}>🎬 기본 영상 지시문 (아래 분홍 칸을 이걸로 바꿈)</span>
            <textarea value={draft.video} onChange={(e) => setDraft({ ...draft, video: e.target.value })} style={{ ...field, minHeight: "48px" }} />
          </label>
          {draft.world.trim() !== "" && (
            <label style={{ fontSize: "11.5px", color: "#fcd34d", display: "flex", gap: "6px", alignItems: "flex-start", cursor: "pointer" }}>
              <input type="checkbox" checked={useWorld} onChange={(e) => setUseWorld(e.target.checked)} style={{ marginTop: "2px" }} />
              <span style={{ flex: 1 }}>
                🌍 장소·시대 표현은 세계관 칸에 {world.trim() ? "덧붙이기" : "넣기"}:{" "}
                <input
                  value={draft.world}
                  onChange={(e) => setDraft({ ...draft, world: e.target.value })}
                  onClick={(e) => e.preventDefault()}
                  style={{ ...field, display: "inline-block", width: "auto", minWidth: "240px", padding: "3px 6px", resize: "none" }}
                />
              </span>
            </label>
          )}
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              disabled={locked || !draft.style.trim()}
              onClick={() =>
                void apply(
                  { style_hint: draft.style.trim(), image_directive: draft.image.trim(), video_directive: draft.video.trim(), world_setting: worldAfter() },
                  "변환한 스타일을"
                )
              }
              style={{ ...smallBtn("#22c55e", "#052e16"), opacity: locked ? 0.6 : 1 }}
            >
              {busy === "apply" ? "⏳ 적용 중…" : "✅ 적용 (아래 지시문 교체)"}
            </button>
            <button type="button" onClick={() => setResult(null)} disabled={locked} style={ghostBtn}>
              취소
            </button>
            <span style={{ flex: 1 }} />
            <input value={saveName} onChange={(e) => setSaveName(e.target.value)} placeholder="저장 이름 (예: 90년대 따뜻한 애니)" style={{ ...field, width: "200px", padding: "5px 8px", resize: "none" }} />
            <button type="button" onClick={() => void saveMine()} disabled={locked || !draft.style.trim()} style={ghostBtn}>
              {busy === "save" ? "⏳ 저장 중…" : "💾 내 스타일로 저장"}
            </button>
          </div>
        </div>
      )}

      {saved.length > 0 && (
        <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center" }}>
          <span style={{ fontSize: "11.5px", color: "#94a3b8" }}>💾 내 스타일:</span>
          {saved.map((s) => {
            const active = s.style_hint.trim() === appliedStyle.trim();
            return (
              <span
                key={s.id}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  borderRadius: "999px",
                  border: active ? "1px solid #facc15" : "1px solid rgba(255,255,255,0.22)",
                  background: active ? "rgba(250,204,21,0.18)" : "rgba(255,255,255,0.06)",
                  overflow: "hidden"
                }}
              >
                <button
                  type="button"
                  disabled={locked}
                  title={`${s.source_text || s.style_hint}\n\n누르면 이 스타일과 지시문을 바로 적용해요.`}
                  onClick={() => {
                    if (s.source_text) {
                      setSource(s.source_text);
                      rememberSource(s.source_text);
                    }
                    const worldText = s.world_hint && !world.includes(s.world_hint) ? (world.trim() ? `${world.trim()} / ${s.world_hint}` : s.world_hint) : undefined;
                    void apply(
                      {
                        style_hint: s.style_hint,
                        image_directive: s.image_directive || imageDirective,
                        video_directive: s.video_directive || videoDirective,
                        world_setting: worldText
                      },
                      `'${s.name}' 스타일을`
                    );
                  }}
                  style={{ background: "transparent", border: "none", color: active ? "#fde68a" : "#e2e8f0", fontSize: "11.5px", padding: "3px 4px 3px 10px", cursor: "pointer", fontWeight: active ? "bold" : 500 }}
                >
                  {active ? "✓ " : ""}
                  {s.name}
                </button>
                <button
                  type="button"
                  onClick={() => void removeSaved(s)}
                  title="저장 스타일 지우기"
                  style={{ background: "transparent", border: "none", color: "#94a3b8", fontSize: "11px", padding: "3px 8px 3px 4px", cursor: "pointer" }}
                >
                  ✕
                </button>
              </span>
            );
          })}
        </div>
      )}

      <label>
        <span style={{ fontSize: "11.5px", color: "#cbd5e1", fontWeight: "bold" }}>
          현재 적용된 스타일 문장 (영어 · 직접 고쳐도 됨, 칸 밖을 누르면 저장)
        </span>
        <input
          type="text"
          value={styleText}
          onChange={(e) => setStyleText(e.target.value)}
          onBlur={() => styleText.trim() && styleText.trim() !== appliedStyle.trim() && void onStyleEdit(styleText.trim())}
          placeholder="변환하면 여기에 채워져요 (예: Warm hand-painted 1990s anime film look, soft cel shading, ...)"
          disabled={Boolean(disabled)}
          style={{ ...field, resize: "none" }}
        />
      </label>

      {(notice || error || undo) && (
        <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
          {notice && <span style={{ fontSize: "11.5px", color: "#86efac", flex: 1 }}>{notice}</span>}
          {error && <span style={{ fontSize: "11.5px", color: "#fca5a5", flex: 1 }}>❌ {error}</span>}
          {undo && (
            <button type="button" onClick={() => void revert()} disabled={locked} style={ghostBtn}>
              ↶ 되돌리기
            </button>
          )}
        </div>
      )}
    </div>
  );
}
