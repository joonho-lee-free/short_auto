import { useEffect, useRef, useState } from "react";
import { onSceneFileDrop } from "./FileDropZone";

import { clearSceneClipMode, uploadSceneVideo } from "../api";
import type { ProductionState, VideoSceneItem } from "../types";

/**
 * 📤 씬 영상 교체 (비디오 칸 아래)
 *  - 완성 영상 : 영상 소리 그대로, 나레이션·자막 안 입힘 (구독·좋아요 엔딩 등)
 *  - 화면만 교체 : 합칠 때 이 씬 나레이션·자막을 입힘
 *  - 📚 자주 쓰는 씬에도 저장 가능
 */
interface SceneClipUploadProps {
  readonly projectId: string;
  readonly scene: VideoSceneItem;
  readonly disabled: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

export function SceneClipUpload({ projectId, scene, disabled, onUpdated }: SceneClipUploadProps) {
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [finished, setFinished] = useState(true);
  const [save, setSave] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  // 🖱️ 비디오 칸에 끌어다 놓은 영상 → 교체 창을 열고 파일을 채워 둠 (완성 영상 / 화면만 교체는 고르고 [교체하기])
  useEffect(() => onSceneFileDrop(scene.scene_id, "video", (f) => { if (!disabled && !busy) { setFile(f); setOpen(true); setError(null); } }));

  async function submit() {
    if (!file) return;
    if (scene.generated_video_url && !window.confirm("이 씬 영상을 올린 영상으로 바꿀까요? (기존 영상은 지워져요)")) return;
    setBusy(true);
    setError(null);
    try {
      onUpdated(await uploadSceneVideo(projectId, scene.scene_id, file, { finished, saveToLibrary: save, libraryName: name.trim() || file.name.replace(/\.[^.]+$/, "") }));
      setOpen(false);
      setFile(null);
      setSave(false);
      setName("");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "업로드 실패";
      setError(/not found|404|405/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  async function unset() {
    setBusy(true);
    try {
      onUpdated(await clearSceneClipMode(projectId, scene.scene_id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "해제 실패");
    } finally {
      setBusy(false);
    }
  }

  const small = { fontSize: "11px", padding: "3px 8px", borderRadius: "5px", cursor: "pointer", border: "1px solid rgba(148,163,184,0.6)", background: "rgba(15,23,42,0.6)", color: "#e2e8f0" } as const;

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "5px", marginTop: "6px" }}>
      {scene.clip_mode === "finished" && (
        <span style={{ fontSize: "10.5px", fontWeight: 700, padding: "2px 7px", borderRadius: "4px", background: "#f59e0b", color: "#1c1917" }} title="영상 소리 그대로 쓰고 나레이션·자막은 입히지 않아요">
          📦 완성 영상{scene.clip_name ? ` · ${scene.clip_name}` : ""}
        </span>
      )}
      {scene.clip_mode === "video" && (
        <span style={{ fontSize: "10.5px", fontWeight: 700, padding: "2px 7px", borderRadius: "4px", background: "#a78bfa", color: "#1e1b4b" }}>📤 업로드한 화면 (나레이션·자막 입힘)</span>
      )}
      <div style={{ display: "flex", gap: "5px", flexWrap: "wrap", justifyContent: "center" }}>
        <button type="button" disabled={disabled || busy} onClick={() => setOpen(!open)} style={small}>
          📤 영상 교체
        </button>
        {scene.clip_mode === "finished" && (
          <button type="button" disabled={disabled || busy} onClick={() => void unset()} style={small} title="영상은 그대로 두고, 합칠 때 다시 나레이션·자막을 입혀요">
            완성 표시 해제
          </button>
        )}
      </div>

      {open && (
        <div style={{ width: "100%", textAlign: "left", display: "flex", flexDirection: "column", gap: "6px", padding: "8px", borderRadius: "8px", border: "1px solid #a78bfa", background: "rgba(30, 27, 75, 0.85)" }}>
          <button type="button" onClick={() => inputRef.current?.click()} style={{ ...small, alignSelf: "flex-start" }}>
            {file ? `🎞️ ${file.name}` : "🎞️ 영상 파일 선택 (mp4 / mov / webm)"}
          </button>
          <input ref={inputRef} type="file" accept="video/*" style={{ display: "none" }} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <label style={{ fontSize: "11.5px", color: "#e2e8f0", display: "flex", gap: "5px", alignItems: "flex-start" }}>
            <input type="radio" checked={finished} onChange={() => setFinished(true)} />
            <span>
              <b>완성 영상</b> — 영상 소리 그대로, 나레이션·자막 안 입힘
              <br />
              <span style={{ color: "#94a3b8" }}>(구독·좋아요·댓글 엔딩 등)</span>
            </span>
          </label>
          <label style={{ fontSize: "11.5px", color: "#e2e8f0", display: "flex", gap: "5px", alignItems: "flex-start" }}>
            <input type="radio" checked={!finished} onChange={() => setFinished(false)} />
            <span>
              <b>화면만 교체</b> — 합칠 때 이 씬 나레이션·자막을 입힘
            </span>
          </label>
          <label style={{ fontSize: "11.5px", color: "#fde68a", display: "flex", gap: "5px", alignItems: "center" }}>
            <input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} /> 📚 자주 쓰는 씬에도 저장
          </label>
          {save && (
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="이름 (예: 구독·좋아요 엔딩)"
              style={{ fontSize: "12px", padding: "4px 6px", borderRadius: "5px", border: "1px solid #475569", background: "#0f172a", color: "#e2e8f0" }}
            />
          )}
          <div style={{ display: "flex", gap: "6px" }}>
            <button type="button" className="primary-button" disabled={!file || busy || disabled} onClick={() => void submit()} style={{ width: "auto", padding: "4px 10px", fontSize: "12px" }}>
              {busy ? "⏳ 올리는 중..." : "📤 교체하기"}
            </button>
            <button type="button" onClick={() => setOpen(false)} style={small}>
              취소
            </button>
          </div>
        </div>
      )}
      {error && <span style={{ fontSize: "10.5px", color: "#fca5a5" }}>⚠️ {error}</span>}
    </div>
  );
}
