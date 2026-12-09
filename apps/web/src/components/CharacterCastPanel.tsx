import { useEffect, useState } from "react";

import {
  createSupportingCharacter,
  deleteCharacterReference,
  deleteSupportingCharacter,
  fetchProductionState,
  generateCharacterReference,
  regenerateSupportingCharacter,
  updateSupportingCharacter,
  uploadCharacterReference
} from "../api";
import type { ProductionState, SupportingCharacter } from "../types";

interface CharacterCastPanelProps {
  readonly projectId: string;
  readonly productionState: ProductionState | null;
  readonly imageModel: string;
  readonly styleHint: string;
  readonly cacheBuster: number;
  readonly disabled: boolean;
  readonly onUpdated: (next: ProductionState) => void;
  readonly onError?: (message: string) => void;
}

interface Preview {
  readonly src: string;
  readonly title: string;
  readonly detail: string;
  readonly detailLabel?: string;
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("파일 읽기 실패"));
    reader.readAsDataURL(file);
  });
}

const btn = (bg: string, color: string, border = "none") =>
  ({
    background: bg,
    color,
    border,
    borderRadius: "8px",
    padding: "6px 11px",
    fontWeight: "bold",
    fontSize: "12px",
    cursor: "pointer"
  }) as const;

const textInput = {
  padding: "7px 10px",
  borderRadius: "8px",
  border: "1px solid #64748b",
  background: "#0f172a",
  color: "#f8fafc",
  fontSize: "12px",
  boxSizing: "border-box"
} as const;

function Thumb({
  src,
  alt,
  accent,
  onOpen
}: {
  readonly src: string | null;
  readonly alt: string;
  readonly accent: string;
  readonly onOpen: () => void;
}) {
  if (!src) {
    return (
      <div
        style={{
          width: "120px",
          height: "180px",
          borderRadius: "8px",
          border: `1.5px dashed ${accent}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "#94a3b8",
          fontSize: "11px",
          flexShrink: 0,
          textAlign: "center"
        }}
      >
        이미지 없음
      </div>
    );
  }
  return (
    <button
      type="button"
      onClick={onOpen}
      title="클릭하면 크게 봅니다"
      style={{ padding: 0, border: "none", background: "none", cursor: "zoom-in", position: "relative", flexShrink: 0 }}
    >
      <img
        src={src}
        alt={alt}
        style={{ width: "120px", height: "180px", objectFit: "cover", borderRadius: "8px", border: `2px solid ${accent}`, display: "block" }}
      />
      <span
        style={{
          position: "absolute",
          right: "6px",
          bottom: "6px",
          background: "rgba(15,23,42,0.8)",
          color: "#f8fafc",
          fontSize: "11px",
          padding: "2px 6px",
          borderRadius: "4px"
        }}
      >
        🔍 크게
      </span>
    </button>
  );
}

export function Lightbox({ preview, onClose }: { readonly preview: Preview; readonly onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${preview.title} 미리보기`}
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(2, 6, 23, 0.88)",
        zIndex: 9999,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "24px",
        boxSizing: "border-box"
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{ display: "flex", gap: "20px", alignItems: "flex-start", maxWidth: "1100px", width: "100%", flexWrap: "wrap", justifyContent: "center" }}
      >
        <img
          src={preview.src}
          alt={preview.title}
          style={{ maxHeight: "85vh", maxWidth: "min(100%, 640px)", objectFit: "contain", borderRadius: "10px", border: "2px solid #fbbf24", background: "#0f172a" }}
        />
        <div style={{ color: "#e2e8f0", maxWidth: "380px", display: "flex", flexDirection: "column", gap: "10px" }}>
          <strong style={{ fontSize: "18px", color: "#fde68a" }}>{preview.title}</strong>
          {preview.detail && (
            <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.6, color: "#cbd5e1" }}>
              <strong>{preview.detailLabel ?? "외형 DNA"}:</strong> {preview.detail}
            </p>
          )}
          <div style={{ display: "flex", gap: "8px" }}>
            <a href={preview.src} target="_blank" rel="noreferrer" style={{ ...btn("#334155", "#f8fafc"), textDecoration: "none" }}>
              ↗ 새 탭에서 원본 보기
            </a>
            <button type="button" onClick={onClose} style={btn("#fbbf24", "#0f172a")}>
              닫기 (Esc)
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function SupportingCard({
  character,
  src,
  busy,
  disabled,
  onOpen,
  onRegenerate,
  onReplaceImage,
  onSave,
  onDelete
}: {
  readonly character: SupportingCharacter;
  readonly src: string | null;
  readonly busy: boolean;
  readonly disabled: boolean;
  readonly onOpen: () => void;
  readonly onRegenerate: (description: string) => void;
  readonly onReplaceImage: (file: File) => void;
  readonly onSave: (name: string, description: string) => void;
  readonly onDelete: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(character.name);
  const [description, setDescription] = useState(character.description);

  useEffect(() => {
    if (!editing) {
      setName(character.name);
      setDescription(character.description);
    }
  }, [character, editing]);

  const off = disabled || busy;
  return (
    <div
      style={{
        display: "flex",
        gap: "10px",
        padding: "10px",
        background: "rgba(15, 23, 42, 0.7)",
        borderRadius: "10px",
        border: "1.5px solid rgba(45, 212, 191, 0.6)",
        flex: "1 1 330px",
        minWidth: 0
      }}
    >
      <Thumb src={src} alt={character.name} accent="#2dd4bf" onOpen={onOpen} />
      <div style={{ display: "flex", flexDirection: "column", gap: "6px", minWidth: 0, flex: 1 }}>
        {editing ? (
          <>
            <input aria-label="조연 이름" style={textInput} value={name} onChange={(e) => setName(e.target.value)} />
            <textarea
              aria-label="조연 외모 설명"
              rows={3}
              style={{ ...textInput, resize: "vertical", fontFamily: "inherit" }}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
              <button type="button" disabled={off} style={btn("#14b8a6", "#0f172a")} onClick={() => { onSave(name, description); setEditing(false); }}>
                💾 저장
              </button>
              <button type="button" disabled={off} style={btn("#8b5cf6", "#ffffff")} onClick={() => { onRegenerate(description); setEditing(false); }}>
                ✨ 이 설명으로 다시 생성
              </button>
              <button type="button" disabled={off} style={btn("transparent", "#cbd5e1", "1px solid #475569")} onClick={() => setEditing(false)}>
                취소
              </button>
            </div>
          </>
        ) : (
          <>
            <div style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
              <strong style={{ color: "#5eead4", fontSize: "14px" }}>🎭 {character.name}</strong>
              {busy && <span style={{ fontSize: "11px", color: "#fde68a" }}>⏳ 처리 중...</span>}
            </div>
            {character.description && <div style={{ fontSize: "12px", color: "#e2e8f0" }}>{character.description}</div>}
            {character.dna && (
              <div style={{ fontSize: "11px", color: "#94a3b8", lineHeight: 1.45 }}>외형 DNA: {character.dna}</div>
            )}
            <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "auto" }}>
              <button type="button" disabled={off} style={btn("rgba(45,212,191,0.18)", "#5eead4", "1px solid #2dd4bf")} onClick={() => setEditing(true)}>
                ✏️ 수정
              </button>
              <button type="button" disabled={off} style={btn("rgba(139,92,246,0.25)", "#c4b5fd", "1px solid #8b5cf6")} onClick={() => (character.description.trim() ? onRegenerate(character.description) : setEditing(true))} title={character.description.trim() ? "" : "외모 설명을 먼저 적어 주세요"}>
                {src ? "🔄 다시 생성" : "✨ AI 생성"}
              </button>
              <label style={{ ...btn("rgba(251,191,36,0.2)", "#fde68a", "1px solid #fbbf24"), cursor: off ? "not-allowed" : "pointer" }}>
                📤 이미지 교체
                <input
                  type="file"
                  accept="image/*"
                  disabled={off}
                  style={{ display: "none" }}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onReplaceImage(f);
                    e.target.value = "";
                  }}
                />
              </label>
              <button
                type="button"
                disabled={off}
                style={btn("rgba(239,68,68,0.2)", "#fca5a5", "1px solid #ef4444")}
                onClick={() => {
                  if (window.confirm(`조연 '${character.name}'을(를) 삭제할까요?`)) onDelete();
                }}
              >
                ✕ 삭제
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export function CharacterCastPanel({
  projectId,
  productionState,
  imageModel,
  styleHint,
  cacheBuster,
  disabled,
  onUpdated,
  onError
}: CharacterCastPanelProps) {
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mainPrompt, setMainPrompt] = useState<string>(
    "20대 한국인 남자 주인공, 검은색 짧은 단정한 머리, 네이비색 후드티와 청바지 착용, 뚜렷한 이목구비"
  );
  const [mainBusy, setMainBusy] = useState(false);
  const [busyIds, setBusyIds] = useState<Record<string, boolean>>({});
  // 조연 추가 입력창은 기본으로 열어 둠 (여러 명을 이어서 추가)
  const [showAdd, setShowAdd] = useState(true);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [adding, setAdding] = useState<string | null>(null);
  const [addedNotice, setAddedNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function reportError(message: string) {
    setError(message);
    onError?.(message);
  }

  const hasMain = Boolean(productionState?.has_character_ref && productionState.character_ref_url);
  const mainSrc = hasMain ? `${productionState?.character_ref_url}?t=${cacheBuster}` : null;
  const supporting = productionState?.supporting_characters ?? [];

  async function run<T>(task: () => Promise<ProductionState>, fallbackMsg: string, after?: () => T) {
    setError(null);
    try {
      const next = await task();
      onUpdated(next);
      after?.();
    } catch (err) {
      reportError(err instanceof Error ? err.message : fallbackMsg);
    }
  }

  async function withBusy(id: string, task: () => Promise<ProductionState>, msg: string) {
    setBusyIds((p) => ({ ...p, [id]: true }));
    await run(task, msg);
    setBusyIds((p) => {
      const n = { ...p };
      delete n[id];
      return n;
    });
  }

  async function handleMainUpload(file: File | null) {
    if (!file) return;
    setMainBusy(true);
    await run(async () => uploadCharacterReference(projectId, await readFileAsDataUrl(file)), "주인공 이미지 업로드 실패");
    setMainBusy(false);
  }

  async function handleMainGenerate() {
    if (!mainPrompt.trim()) return;
    setMainBusy(true);
    await run(() => generateCharacterReference(projectId, mainPrompt.trim(), imageModel, styleHint), "주인공 기준 이미지 생성 실패");
    setMainBusy(false);
  }

  async function handleMainClear() {
    setMainBusy(true);
    await run(() => deleteCharacterReference(projectId), "주인공 해제 실패");
    setMainBusy(false);
  }

  async function handleAdd(file?: File, nameOnly = false) {
    if (!newName.trim()) {
      reportError("조연 이름(역할)을 입력해주세요. 대본에 나오는 호칭 그대로 쓰면 씬에 자동으로 연결됩니다.");
      return;
    }
    if (!file && !nameOnly && !newDesc.trim()) {
      reportError("AI로 만들려면 외모 설명을 적어 주세요. 이름만 먼저 등록하려면 [📝 이름만 등록]을 누르세요.");
      return;
    }
    const name = newName.trim();
    setAdding(file ? "⏳ 업로드 중..." : "⏳ 조연 생성 중... (30초~1분)");
    setError(null);
    setAddedNotice(null);
    const done = (next: ProductionState) => {
      onUpdated(next);
      setNewName("");
      setNewDesc("");
      // 폼은 열어 둠 → 바로 다음 조연을 이어서 추가
      const total = next.supporting_characters?.length ?? 0;
      setAddedNotice(`✅ '${name}' 추가됨 (조연 ${total}명). 다음 조연도 이어서 입력하세요.`);
    };
    try {
      done(
        await createSupportingCharacter(projectId, {
          name,
          description: nameOnly ? "" : newDesc.trim(),
          model: imageModel,
          style_hint: styleHint,
          data_url: file ? await readFileAsDataUrl(file) : undefined
        })
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "조연 추가 실패";
      // 생성이 오래 걸려 개발 서버 연결만 끊긴 경우(502/504 등): 서버는 계속 만들고 있으니 완료될 때까지 기다림
      if (/502|503|504|timeout|Failed to fetch|NetworkError|Gateway/i.test(msg)) {
        setAdding("⏳ 생성이 오래 걸려요… 완료를 기다리는 중");
        for (let i = 0; i < 40; i++) {
          await new Promise((r) => setTimeout(r, 3000));
          try {
            const st = await fetchProductionState(projectId);
            if ((st.supporting_characters ?? []).some((c) => c.name === name && c.image_url)) {
              done(st);
              setAdding(null);
              return;
            }
          } catch {
            /* 다시 시도 */
          }
        }
        reportError("조연 생성 확인 시간이 지났어요. 잠시 뒤 새로고침해서 목록을 확인해 주세요.");
      } else {
        reportError(`조연 추가 실패: ${msg}`);
      }
    } finally {
      setAdding(null);
    }
  }

  const mainOff = disabled || mainBusy;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "10px", marginTop: "6px" }}>
      {error && (
        <div role="alert" style={{ fontSize: "12px", color: "#fecaca", background: "rgba(239,68,68,0.15)", border: "1px solid #ef4444", borderRadius: "8px", padding: "6px 10px", display: "flex", justifyContent: "space-between", gap: "8px" }}>
          <span>⚠️ {error}</span>
          <button type="button" onClick={() => setError(null)} style={{ background: "none", border: "none", color: "#fecaca", cursor: "pointer" }} aria-label="오류 닫기">✕</button>
        </div>
      )}
      {/* 🦸 주인공 */}
      <div
        style={{
          padding: "12px",
          background: "rgba(15, 23, 42, 0.7)",
          borderRadius: "10px",
          border: hasMain ? "2px solid #fbbf24" : "1px dashed rgba(251, 191, 36, 0.5)",
          display: "flex",
          flexWrap: "wrap",
          gap: "14px",
          alignItems: "flex-start"
        }}
      >
        <Thumb
          src={mainSrc}
          alt="주인공 기준 이미지"
          accent="#fbbf24"
          onOpen={() =>
            mainSrc && setPreview({ src: mainSrc, title: "🦸 주인공", detail: productionState?.character_description ?? "" })
          }
        />
        <div style={{ flex: "1 1 320px", display: "flex", flexDirection: "column", gap: "8px", minWidth: 0 }}>
          <div style={{ fontWeight: "bold", fontSize: "13px", color: "#fde68a" }}>
            🦸 주인공 캐릭터 일관성 고정 {hasMain ? "(고정됨 🔒)" : "(미등록)"} {mainBusy && <span style={{ color: "#fef3c7" }}>⏳ 처리 중...</span>}
          </div>
          <div style={{ fontSize: "11.5px", color: "#cbd5e1", lineHeight: 1.5 }}>
            {productionState?.character_description
              ? `외형 DNA: ${productionState.character_description}`
              : "주인공 기준 이미지를 업로드하거나 생성하면 모든 씬 이미지 생성 시 동일 인물로 유지됩니다."}
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", alignItems: "center" }}>
            <label style={{ ...btn("#fbbf24", "#0f172a"), cursor: mainOff ? "not-allowed" : "pointer" }}>
              📤 주인공 이미지 업로드
              <input
                type="file"
                accept="image/*"
                disabled={mainOff}
                onChange={(e) => {
                  void handleMainUpload(e.target.files?.[0] ?? null);
                  e.target.value = "";
                }}
                style={{ display: "none" }}
              />
            </label>
            <input
              type="text"
              value={mainPrompt}
              onChange={(e) => setMainPrompt(e.target.value)}
              placeholder="주인공 외형 설명 입력"
              aria-label="주인공 외형 설명"
              style={{ ...textInput, flex: "1 1 220px", minWidth: "180px" }}
            />
            <button type="button" onClick={handleMainGenerate} disabled={mainOff} style={btn("#8b5cf6", "#ffffff")}>
              {mainBusy ? "⏳ 처리 중..." : "✨ 주인공 AI 생성"}
            </button>
            {hasMain && (
              <button type="button" onClick={handleMainClear} disabled={mainOff} style={btn("rgba(239, 68, 68, 0.25)", "#fca5a5", "1px solid #ef4444")}>
                ✕ 해제
              </button>
            )}
          </div>
        </div>
      </div>

      {/* 🎭 조연 */}
      <div
        style={{
          padding: "12px",
          background: "rgba(15, 23, 42, 0.55)",
          borderRadius: "10px",
          border: "1px solid rgba(45, 212, 191, 0.45)",
          display: "flex",
          flexDirection: "column",
          gap: "10px"
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
          <div>
            <div style={{ fontWeight: "bold", fontSize: "13px", color: "#5eead4" }}>🎭 조연 캐릭터 ({supporting.length}명)</div>
            <div style={{ fontSize: "11.5px", color: "#94a3b8", marginTop: "2px" }}>
              이름은 대본에 나오는 호칭 그대로 (예: 장인, 젊은 목수). 씬에 그 이름이 나오면 기준 이미지로 같은 얼굴·옷이 유지됩니다.
            </div>
          </div>
          <button type="button" disabled={disabled} onClick={() => setShowAdd((v) => !v)} style={btn("#14b8a6", "#0f172a")}>
            {showAdd ? "입력창 닫기" : "＋ 조연 추가"}
          </button>
        </div>

        {showAdd && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", alignItems: "center", padding: "10px", borderRadius: "8px", background: "rgba(20, 184, 166, 0.08)", border: "1px dashed #2dd4bf" }}>
            <input aria-label="새 조연 이름" placeholder="이름/호칭 (예: 장인)" value={newName} onChange={(e) => setNewName(e.target.value)} style={{ ...textInput, width: "160px" }} />
            <input
              aria-label="새 조연 외모 설명"
              placeholder="외모 설명 (예: 60대 백발, 굵은 손마디, 갈색 가죽 앞치마)"
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              style={{ ...textInput, flex: "1 1 260px" }}
            />
            <button type="button" disabled={disabled || Boolean(adding)} onClick={() => void handleAdd()} style={btn("#8b5cf6", "#ffffff")}>
              {adding ?? "✨ 조연 AI 생성"}
            </button>
            <button
              type="button"
              disabled={disabled || Boolean(adding)}
              onClick={() => void handleAdd(undefined, true)}
              title="이미지 없이 이름만 먼저 등록해요. 나중에 카드에서 설명을 적고 [AI 생성]이나 [이미지 교체]로 얼굴을 만들 수 있어요."
              style={btn("rgba(148,163,184,0.2)", "#e2e8f0", "1px solid #64748b")}
            >
              📝 이름만 등록
            </button>
            <label style={{ ...btn("#fbbf24", "#0f172a"), cursor: disabled || adding ? "not-allowed" : "pointer" }}>
              📤 이미지로 추가
              <input
                type="file"
                accept="image/*"
                disabled={disabled || Boolean(adding)}
                style={{ display: "none" }}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleAdd(f);
                  e.target.value = "";
                }}
              />
            </label>
            <div style={{ flexBasis: "100%", fontSize: "11.5px", color: addedNotice ? "#86efac" : "#94a3b8" }}>
              {addedNotice ?? "조연은 몇 명이든 추가할 수 있어요. 대본 호칭과 같은 이름이면 그 씬에 자동으로 들어가고, 아래 씬 카드 👥 등장인물에서 씬마다 골라 넣거나 뺄 수 있어요."}
            </div>
          </div>
        )}

        {supporting.length > 0 ? (
          <div style={{ display: "flex", flexWrap: "wrap", gap: "10px" }}>
            {supporting.map((c) => {
              const src = c.image_url ? `${c.image_url}?t=${cacheBuster}` : null;
              return (
                <SupportingCard
                  key={c.id}
                  character={c}
                  src={src}
                  busy={Boolean(busyIds[c.id])}
                  disabled={disabled}
                  onOpen={() => src && setPreview({ src, title: `🎭 ${c.name}`, detail: c.dna })}
                  onRegenerate={(description) =>
                    void withBusy(
                      c.id,
                      () => regenerateSupportingCharacter(projectId, c.id, { description, model: imageModel, style_hint: styleHint }),
                      "조연 이미지 다시 생성 실패"
                    )
                  }
                  onReplaceImage={(file) =>
                    void withBusy(
                      c.id,
                      async () => regenerateSupportingCharacter(projectId, c.id, { data_url: await readFileAsDataUrl(file) }),
                      "조연 이미지 교체 실패"
                    )
                  }
                  onSave={(name, description) =>
                    void withBusy(c.id, () => updateSupportingCharacter(projectId, c.id, { name, description }), "조연 수정 실패")
                  }
                  onDelete={() => void withBusy(c.id, () => deleteSupportingCharacter(projectId, c.id), "조연 삭제 실패")}
                />
              );
            })}
          </div>
        ) : (
          !showAdd && <div style={{ fontSize: "12px", color: "#64748b" }}>아직 조연이 없습니다. [＋ 조연 추가]로 등록하세요.</div>
        )}
      </div>

      {preview && <Lightbox preview={preview} onClose={() => setPreview(null)} />}
    </div>
  );
}
