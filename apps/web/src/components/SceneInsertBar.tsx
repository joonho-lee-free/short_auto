import { DEFAULT_CHARS_PER_SEC, estimateNarrationSecs, VOICE_PAD_SECONDS } from "../narrationLength";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

import { addLibraryClip, deleteLibraryClip, deleteScene, insertLibraryScene, insertScene, libraryFileUrl, listLibrary } from "../api";
import type { LibraryClip } from "../api";
import type { ProductionState } from "../types";

/**
 * ➕ 씬 추가 바 (씬 카드 사이 / 맨 끝)
 *  - ✏️ 새 씬 직접 쓰기 : 제목·길이·나레이션·🖼️ 이미지용·🎥 영상용 → 최종 대본에도 반영
 *  - 📚 자주 쓰는 씬 넣기 : 구독·좋아요 엔딩처럼 매일 쓰는 완성 영상을 한 번에 추가
 */
interface SceneInsertBarProps {
  readonly projectId: string;
  /** 이 씬 다음에 추가 (0 = 맨 앞, null = 맨 끝) */
  readonly afterSceneId: number | null;
  readonly label: string;
  readonly disabled: boolean;
  readonly onUpdated: (next: ProductionState) => void;
  /** 이 바 바로 위 씬을 지우는 버튼 (씬 카드 아래 바에만) */
  readonly deleteSceneId?: number;
  /** 바 가운데 버튼 줄 끝에 붙일 추가 버튼 (예: 전체 씬 접기/펼치기) */
  readonly extra?: ReactNode;
}

const DURATIONS = [3, 4, 5, 6, 8, 10];

export function SceneInsertBar({ projectId, afterSceneId, label, disabled, onUpdated, deleteSceneId, extra }: SceneInsertBarProps) {
  const [mode, setMode] = useState<"closed" | "write" | "library">("closed");
  const [title, setTitle] = useState("");
  const [duration, setDuration] = useState(5);
  const [narration, setNarration] = useState("");
  const [action, setAction] = useState("");
  const [camera, setCamera] = useState("");
  const [items, setItems] = useState<LibraryClip[] | null>(null);
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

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
    if (mode !== "library" || items !== null) return;
    listLibrary(projectId)
      .then((r) => setItems(r.items))
      .catch((err) => setError(err instanceof Error ? err.message : "목록을 불러오지 못했어요"));
  }, [mode, items, projectId]);

  function fail(err: unknown, fallback: string) {
    const msg = err instanceof Error ? err.message : fallback;
    setError(/not found|404|405/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
  }

  const estSecs = Math.max(1, Math.min(15, Math.ceil(estimateNarrationSecs(narration, { cps: DEFAULT_CHARS_PER_SEC, samples: 0 }) + VOICE_PAD_SECONDS)));

  async function addWritten() {
    setBusy("write");
    setError(null);
    try {
      onUpdated(
        await insertScene(projectId, {
          after_scene_id: afterSceneId,
          title,
          // 나레이션이 있으면 예상 길이로 시작 (음성을 만들면 실측 길이로 다시 맞춰짐)
          duration: narration.trim() ? estSecs : duration,
          narration,
          character_action: action,
          camera_action: camera
        })
      );
      setTitle("");
      setNarration("");
      setAction("");
      setCamera("");
      setMode("closed");
    } catch (err) {
      fail(err, "씬 추가 실패");
    } finally {
      setBusy(null);
    }
  }

  async function removeScene() {
    if (deleteSceneId == null) return;
    if (!window.confirm(`씬 ${deleteSceneId}을(를) 지울까요?\n대본에서도 빠지고 뒤 씬 번호가 하나씩 당겨져요. (지운 씬의 이미지·영상은 scenes/_removed_last 에 한 번 보관)`)) return;
    setBusy("delete");
    setError(null);
    try {
      onUpdated(await deleteScene(projectId, deleteSceneId));
    } catch (err) {
      fail(err, "씬 삭제 실패");
    } finally {
      setBusy(null);
    }
  }

  async function addFromLibrary(id: string) {
    setBusy(id);
    setError(null);
    try {
      onUpdated(await insertLibraryScene(projectId, id, afterSceneId));
      setMode("closed");
    } catch (err) {
      fail(err, "씬 추가 실패");
    } finally {
      setBusy(null);
    }
  }

  async function uploadToLibrary(file: File | undefined) {
    if (!file) return;
    setBusy("upload");
    setError(null);
    try {
      const r = await addLibraryClip(projectId, file, newName.trim() || file.name.replace(/\.[^.]+$/, ""));
      setItems(r.items);
      setNewName("");
    } catch (err) {
      fail(err, "등록 실패");
    } finally {
      setBusy(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function remove(id: string, name: string) {
    if (!window.confirm(`"${name}"을(를) 자주 쓰는 씬에서 지울까요? (이미 넣은 씬은 그대로 남아요)`)) return;
    try {
      setItems((await deleteLibraryClip(projectId, id)).items);
    } catch (err) {
      fail(err, "삭제 실패");
    }
  }

  const pill = (on: boolean) => ({
    fontSize: "12px",
    padding: "4px 12px",
    borderRadius: "999px",
    cursor: disabled ? "not-allowed" : "pointer",
    opacity: disabled ? 0.45 : 1,
    border: on ? "1.5px solid #22d3ee" : "1px dashed #64748b",
    background: on ? "rgba(34, 211, 238, 0.15)" : "transparent",
    color: on ? "#a5f3fc" : "#94a3b8",
    fontWeight: 600
  });
  const input = { fontSize: "12.5px", padding: "6px 8px", borderRadius: "6px", border: "1px solid #475569", background: "#0f172a", color: "#e2e8f0", width: "100%" } as const;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "8px", alignItems: "stretch" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
        <div style={{ flex: 1, borderTop: "1px dashed #334155" }} />
        <button type="button" disabled={disabled} style={pill(mode === "write")} onClick={() => setMode(mode === "write" ? "closed" : "write")}>
          ➕ {label}
        </button>
        <button type="button" disabled={disabled} style={pill(mode === "library")} onClick={() => setMode(mode === "library" ? "closed" : "library")}>
          📚 자주 쓰는 씬 넣기
        </button>
        {deleteSceneId != null && (
          <button
            type="button"
            disabled={disabled || busy !== null}
            style={{ ...pill(false), border: "1px dashed #f87171", color: "#fca5a5" }}
            onClick={() => void removeScene()}
            title={`씬 ${deleteSceneId} 삭제`}
          >
            {busy === "delete" ? `⏳ 지우는 중... ${elapsed}초` : `🗑️ 씬 ${deleteSceneId} 삭제`}
          </button>
        )}
        {extra}
        <div style={{ flex: 1, borderTop: "1px dashed #334155" }} />
      </div>

      {mode === "write" && (
        <div style={{ border: "1.5px solid #22d3ee", borderRadius: "10px", padding: "12px", background: "rgba(8, 47, 73, 0.55)", display: "flex", flexDirection: "column", gap: "8px" }}>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
            <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="씬 제목 (예: 반전의 순간)" style={{ ...input, flex: "1 1 220px", width: "auto" }} />
            {narration.trim() ? (
              /* 나레이션이 있으면 씬 길이 = 나레이션 음성 길이 (음성 만들 때 자동으로 맞춰짐) */
              <span style={{ ...input, width: "auto", display: "inline-flex", alignItems: "center", color: "#67e8f9", fontSize: "12px" }}
                title="나레이션 음성을 만들면 씬 길이가 그 길이(+여백)로 자동으로 맞춰져요">
                ⏱️ 길이: 나레이션에 맞춤 (자동 · 예상 약 {estSecs}초)
              </span>
            ) : (
              <select value={duration} onChange={(e) => setDuration(Number(e.target.value))} style={{ ...input, width: "auto" }}
                title="말 없는 컷은 잴 음성이 없어서 길이를 직접 골라요">
                {DURATIONS.map((d) => (
                  <option key={d} value={d}>
                    말 없는 컷 {d}초
                  </option>
                ))}
              </select>
            )}
          </div>
          <textarea value={narration} onChange={(e) => setNarration(e.target.value)} rows={2} placeholder="🎙️ 나레이션 (성우가 읽을 문장)" style={{ ...input, resize: "vertical" }} />
          <textarea value={action} onChange={(e) => setAction(e.target.value)} rows={2} placeholder="🖼️ 이미지용 — 멈춰 있는 한 장면 (인물·자세·장소·구도·조명)" style={{ ...input, resize: "vertical" }} />
          <input value={camera} onChange={(e) => setCamera(e.target.value)} placeholder="🎥 영상용 — 움직이는 것 (예: 천천히 줌 인, 깃발이 펄럭임)" style={input} />
          <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
            <button
              type="button"
              className="primary-button"
              disabled={disabled || busy !== null || !(narration.trim() || action.trim() || camera.trim())}
              onClick={() => void addWritten()}
              style={{ width: "auto", padding: "6px 14px", fontSize: "13px" }}
            >
              {busy === "write" ? `⏳ 씬 추가 중... ${elapsed}초 (프롬프트 만드는 중)` : "➕ 이 자리에 씬 추가"}
            </button>
            <button type="button" className="secondary-button" onClick={() => setMode("closed")} style={{ width: "auto", padding: "6px 12px", fontSize: "12px" }}>
              취소
            </button>
            {!(narration.trim() || action.trim() || camera.trim()) && (
              <span style={{ fontSize: "11.5px", color: "#fbbf24" }}>
                ⚠️ 나레이션 · 🖼️ 이미지용 · 🎥 영상용 중 한 칸은 적어 주세요 (말 없는 컷이면 이미지용에 어떤 장면인지 적으면 돼요)
              </span>
            )}
            <span style={{ fontSize: "11px", color: "#94a3b8" }}>추가하면 최종 대본에도 들어가고, 뒤 씬 번호가 하나씩 밀려요 (만든 이미지·영상은 그대로).</span>
          </div>
        </div>
      )}

      {mode === "library" && (
        <div style={{ border: "1.5px solid #22d3ee", borderRadius: "10px", padding: "12px", background: "rgba(8, 47, 73, 0.55)", display: "flex", flexDirection: "column", gap: "10px" }}>
          <span style={{ fontSize: "12px", color: "#a5f3fc" }}>
            구독·좋아요·댓글 엔딩처럼 <b>매일 쓰는 완성 영상</b>을 등록해 두고 한 번에 넣어요. 영상 소리 그대로 쓰고, 나레이션·자막은 입히지 않아요.
          </span>
          {items === null ? (
            <span style={{ fontSize: "12px", color: "#94a3b8" }}>⏳ 불러오는 중...</span>
          ) : items.length === 0 ? (
            <span style={{ fontSize: "12px", color: "#94a3b8" }}>아직 등록된 영상이 없어요. 아래에서 올려 주세요.</span>
          ) : (
            <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
              {items.map((it) => (
                <div key={it.id} style={{ width: "128px", display: "flex", flexDirection: "column", gap: "4px", padding: "6px", borderRadius: "8px", border: "1px solid #334155", background: "#0f172a" }}>
                  <video
                    src={libraryFileUrl(projectId, it.id, "mp4")}
                    poster={libraryFileUrl(projectId, it.id, "jpg")}
                    muted
                    playsInline
                    preload="none"
                    onMouseEnter={(e) => void e.currentTarget.play().catch(() => undefined)}
                    onMouseLeave={(e) => e.currentTarget.pause()}
                    style={{ width: "100%", height: "150px", objectFit: "cover", borderRadius: "5px", background: "#000" }}
                  />
                  <span style={{ fontSize: "11.5px", fontWeight: 700, color: "#e2e8f0", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={it.name}>
                    {it.name}
                  </span>
                  <span style={{ fontSize: "10.5px", color: "#94a3b8" }}>
                    {it.duration.toFixed(1)}초 · {it.has_audio ? "🔊 소리 있음" : "🔇 소리 없음"}
                  </span>
                  <button
                    type="button"
                    className="primary-button"
                    disabled={disabled || busy !== null}
                    onClick={() => void addFromLibrary(it.id)}
                    style={{ width: "100%", padding: "4px", fontSize: "11.5px" }}
                  >
                    {busy === it.id ? `⏳ ${elapsed}초` : "➕ 여기에 넣기"}
                  </button>
                  <button type="button" onClick={() => void remove(it.id, it.name)} style={{ fontSize: "10.5px", background: "none", border: "none", color: "#f87171", cursor: "pointer" }}>
                    🗑️ 목록에서 삭제
                  </button>
                </div>
              ))}
            </div>
          )}
          <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap", borderTop: "1px dashed #334155", paddingTop: "8px" }}>
            <span style={{ fontSize: "12px", color: "#e2e8f0", fontWeight: 700 }}>새로 등록</span>
            <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="이름 (예: 구독·좋아요 엔딩)" style={{ ...input, width: "200px" }} />
            <button type="button" className="secondary-button" disabled={busy !== null} onClick={() => fileRef.current?.click()} style={{ width: "auto", padding: "5px 12px", fontSize: "12px" }}>
              {busy === "upload" ? `⏳ 올리는 중... ${elapsed}초` : "📤 영상 파일 선택"}
            </button>
            <input ref={fileRef} type="file" accept="video/*" style={{ display: "none" }} onChange={(e) => void uploadToLibrary(e.target.files?.[0])} />
          </div>
        </div>
      )}

      {disabled && mode === "closed" && (
        <span style={{ fontSize: "11px", color: "#64748b", textAlign: "center" }}>다른 작업(음성·이미지·영상 생성 등)이 끝나면 씬을 추가할 수 있어요</span>
      )}
      {error && <span style={{ fontSize: "12px", color: "#fca5a5", textAlign: "center" }}>⚠️ {error}</span>}
    </div>
  );
}
