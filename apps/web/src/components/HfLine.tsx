import { useEffect, useState } from "react";

// 🎨 제목 옆 한 줄: 힉스필드 구독일 · 남은 크레딧 · 오늘 사용 · 이번 달 사용 (서버 PC가 10분마다 CLI로 읽음)
type HF = { plan?: string; left?: number; since?: string; used?: number; today?: number; checked?: string };
export function HfLine() {
  const [h, setH] = useState<HF>({});
  useEffect(() => { void fetch("/api/schedule/higgsfield").then((r) => r.json()).then(setH).catch(() => undefined); }, []);
  if (h.left === undefined) return null;
  const n = (v?: number) => (v ?? 0).toLocaleString();
  return <span title={`${h.plan ?? ""} · ${h.checked ?? ""} 기준`} style={{ fontSize: 13, fontWeight: 500, color: "#6d28d9", marginLeft: 12, whiteSpace: "nowrap" }}>
    🎨 힉스필드 구독일 {h.since?.slice(5).replace("-", "/")} · 남은 <b>{n(h.left)}</b> · 오늘 <b>{n(h.today)}</b> · 총 사용 <b>{n(h.used)}</b>
  </span>;
}
