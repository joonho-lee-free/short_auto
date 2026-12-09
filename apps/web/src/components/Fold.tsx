import { useState, type CSSProperties, type ReactNode } from "react";

/** 접은 상태 기억 (브라우저 저장, 같은 종류 섹션끼리 공유). 기억 못 해도 동작은 그대로. */
export function useFold(key: string, defaultOpen = true): [boolean, () => void, (v: boolean) => void] {
  const k = `shortsAuto.fold.${key}`;
  const [open, setOpen] = useState<boolean>(() => {
    try {
      const v = window.localStorage.getItem(k);
      return v === null ? defaultOpen : v === "1";
    } catch {
      return defaultOpen;
    }
  });
  const toggle = () => {
    setOpen((cur) => {
      const next = !cur;
      try { window.localStorage.setItem(k, next ? "1" : "0"); } catch { /* 무시 */ }
      return next;
    });
  };
  const set = (v: boolean) => {
    setOpen(v);
    try { window.localStorage.setItem(k, v ? "1" : "0"); } catch { /* 무시 */ }
  };
  return [open, toggle, set];
}

/** 섹션 제목 줄 (누르면 접기·펼치기) */
export function FoldHead({ open, onToggle, children, color = "#5b21b6", style }: {
  open: boolean; onToggle: () => void; children: ReactNode; color?: string; style?: CSSProperties;
}) {
  return (
    <button type="button" onClick={onToggle} aria-expanded={open}
      style={{ display: "flex", alignItems: "center", gap: 6, width: "100%", background: "none", border: "none", padding: 0,
        cursor: "pointer", textAlign: "left", color, ...style }}>
      <span style={{ flex: 1, minWidth: 0 }}>{children}</span>
      <span style={{ fontSize: "0.72rem", fontWeight: 800, color, whiteSpace: "nowrap" }}>{open ? "▲ 접기" : "▼ 펼치기"}</span>
    </button>
  );
}
