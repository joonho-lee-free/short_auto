import { useRef, useState, useEffect } from "react";
import { onSceneFileDrop } from "./FileDropZone";

import { deleteSceneOpening, uploadSceneImage } from "../api";
import type { ProductionState } from "../types";

/**
 * 📤 씬 이미지 업로드 버튼
 *  - kind="opening": 영상 첫 프레임(오프닝)을 내 이미지로 지정 → [비디오 생성] 때 오프닝 → 시작 이미지로 이어짐
 *  - kind="start"  : AI가 만든 시작 이미지를 내 이미지로 교체 (기존 영상/미리보기는 지워짐)
 */
interface SceneImageUploadProps {
  readonly projectId: string;
  readonly sceneId: number;
  readonly kind: "start" | "opening";
  readonly hasImage: boolean;
  readonly disabled: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("파일을 읽지 못했어요."));
    reader.readAsDataURL(file);
  });
}

export function SceneImageUpload({ projectId, sceneId, kind, hasImage, disabled, onUpdated }: SceneImageUploadProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 🖱️ 칸에 끌어다 놓은 파일 (FileDropZone) → 같은 올리기 흐름 (확인창 포함)
  useEffect(() => onSceneFileDrop(sceneId, kind === "opening" ? "opening" : "start", (f) => { if (!disabled && !busy) void onFile(f); }));

  async function onFile(file: File | undefined) {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setError("이미지 파일(png / jpg / webp)만 올릴 수 있어요.");
      return;
    }
    if (kind === "start" && hasImage && !window.confirm("시작 이미지를 올린 이미지로 바꿀까요?\n이 씬의 기존 영상과 미리보기는 지워집니다.")) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onUpdated(await uploadSceneImage(projectId, sceneId, kind, await readAsDataUrl(file)));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "업로드 실패";
      setError(/not found|404|405/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  async function removeOpening() {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await deleteSceneOpening(projectId, sceneId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "삭제 실패");
    } finally {
      setBusy(false);
    }
  }

  const btn = {
    fontSize: "11px",
    padding: "3px 8px",
    borderRadius: "5px",
    cursor: disabled || busy ? "not-allowed" : "pointer",
    border: "1px solid rgba(148, 163, 184, 0.6)",
    background: "rgba(15, 23, 42, 0.6)",
    color: "#e2e8f0"
  } as const;

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "4px", marginTop: "6px" }}>
      <div style={{ display: "flex", gap: "5px", flexWrap: "wrap", justifyContent: "center" }}>
        <button type="button" disabled={disabled || busy} onClick={() => inputRef.current?.click()} style={btn}>
          {busy ? "⏳ 올리는 중..." : kind === "opening" ? (hasImage ? "📤 오프닝 바꾸기" : "📤 오프닝 이미지 올리기") : hasImage ? "📤 내 이미지로 교체" : "📤 이미지 업로드"}
        </button>
        {kind === "opening" && hasImage && (
          <button type="button" disabled={disabled || busy} onClick={() => void removeOpening()} style={{ ...btn, color: "#fca5a5" }}>
            🗑️ 오프닝 지우기
          </button>
        )}
      </div>
      <input ref={inputRef} type="file" accept="image/*" style={{ display: "none" }} onChange={(e) => void onFile(e.target.files?.[0])} />
      {error && <span style={{ fontSize: "10.5px", color: "#fca5a5" }}>⚠️ {error}</span>}
    </div>
  );
}
