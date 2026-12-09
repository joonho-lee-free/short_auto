import { useState, type DragEvent, type ReactNode } from "react";

/** 🖱️ 파일 끌어다 놓기 — 씬 카드의 이미지·영상 칸에 파일을 놓으면 그 칸의 업로드/교체로 넘김.
 *  (실제 올리기는 아래 업로드 버튼 컴포넌트가 'scene-file-drop' 이벤트를 받아서 처리 → 확인창·옵션 그대로) */
export type DropKind = "start" | "opening" | "video";

export function emitSceneFileDrop(sceneId: number, kind: DropKind, file: File) {
  window.dispatchEvent(new CustomEvent("scene-file-drop", { detail: { sceneId, kind, file } }));
}

export function onSceneFileDrop(sceneId: number, kind: DropKind, fn: (file: File) => void): () => void {
  const h = (e: Event) => {
    const d = (e as CustomEvent).detail as { sceneId: number; kind: DropKind; file: File };
    if (d && d.sceneId === sceneId && d.kind === kind) fn(d.file);
  };
  window.addEventListener("scene-file-drop", h);
  return () => window.removeEventListener("scene-file-drop", h);
}

export function FileDropZone({ sceneId, kind, accept, disabled, label, children }: {
  sceneId: number;
  kind: DropKind;
  accept: "image" | "video";
  disabled?: boolean;
  label: string;
  children: ReactNode;
}) {
  const [over, setOver] = useState<"ok" | "bad" | null>(null);
  const isFileDrag = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");
  return (
    <div
      onDragOver={(e) => {
        if (!isFileDrag(e)) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = disabled ? "none" : "copy";
        setOver(disabled ? "bad" : "ok");
      }}
      onDragLeave={() => setOver(null)}
      onDrop={(e) => {
        if (!isFileDrag(e)) return;
        e.preventDefault();
        setOver(null);
        if (disabled) return;
        const file = (Array.from(e.dataTransfer.files) as File[]).find((f) => f.type.startsWith(`${accept}/`));
        if (!file) {
          window.alert(accept === "image" ? "이미지 파일(png / jpg / webp)을 놓아 주세요" : "영상 파일(mp4 / mov / webm)을 놓아 주세요");
          return;
        }
        emitSceneFileDrop(sceneId, kind, file);
      }}
      style={{ position: "relative", flex: 1, display: "flex", alignItems: "center", justifyContent: "center", minWidth: 0 }}
      title={`${label} — 파일을 여기에 끌어다 놓아도 돼요`}
    >
      {children}
      {over && (
        <div style={{ position: "absolute", inset: 0, borderRadius: "8px", pointerEvents: "none", display: "flex", alignItems: "center", justifyContent: "center",
          background: over === "ok" ? "rgba(13, 148, 136, 0.78)" : "rgba(100, 116, 139, 0.7)", border: `3px dashed ${over === "ok" ? "#5eead4" : "#cbd5e1"}`,
          color: "#fff", fontWeight: 800, fontSize: "13px", textAlign: "center", padding: "6px" }}>
          {over === "ok" ? `⬇️ 놓으면 ${label}` : "지금은 바꿀 수 없어요 (생성 중)"}
        </div>
      )}
    </div>
  );
}
