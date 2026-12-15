import { useEffect, useState } from "react";

import { setShopSceneFields } from "../api";
import type { ProductionState, SceneCard, VideoSceneItem } from "../types";

const TYPES = [
  { id: "place", label: "📍 장소", title: "예) 광복로 트리축제", sub: "예) 부산 중구 광복로 · ~1/31" },
  { id: "person", label: "👤 인물", title: "예) 김부산", sub: "예) 광복로 상인회장" },
  { id: "slogan", label: "✨ 슬로건", title: "예) GOOD for 부산", sub: "작은 글씨 (선택)" },
  { id: "rank", label: "🏆 순위", title: "예) 해운대가야밀면 (순위판 칸에 채울 이름)", sub: "순위 숫자 (예: 5)" },
] as const;

/** 🏷️ 씬별 모션 카드 — [마무리 합치기] 때 이 씬 시작에 움직이는 카드로 얹음 (비우면 없음) */
export function SceneCardEditor({ projectId, scene, disabled, onUpdated }: {
  projectId: string; scene: VideoSceneItem; disabled?: boolean; onUpdated: (next: ProductionState) => void;
}) {
  const cur = scene.card ?? null;
  const [type, setType] = useState<SceneCard["type"]>(cur?.type ?? "place");
  const [title, setTitle] = useState(cur?.title ?? "");
  const [sub, setSub] = useState(cur?.sub ?? "");
  const [msg, setMsg] = useState("");
  useEffect(() => { setType(cur?.type ?? "place"); setTitle(cur?.title ?? ""); setSub(cur?.sub ?? ""); }, [cur?.type, cur?.title, cur?.sub]);

  async function save(next: Partial<SceneCard>) {
    const body = { type, title, sub, ...next };
    if (body.type === (cur?.type ?? "place") && body.title.trim() === (cur?.title ?? "") && body.sub.trim() === (cur?.sub ?? "")) return;
    try {
      onUpdated(await setShopSceneFields(projectId, scene.scene_id, { card: body }));
      setMsg("✅ 저장됨");
    } catch (e) {
      setMsg(`⚠️ ${e instanceof Error ? e.message : "저장하지 못했어요"}`);
    }
    window.setTimeout(() => setMsg(""), 1500);
  }

  const t = TYPES.find((x) => x.id === type) ?? TYPES[0];
  const input = { padding: "5px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.85rem", flex: 1, minWidth: 140 } as const;
  return (
    <div style={{ border: "1.5px solid #fecdd3", background: "#fff1f2", borderRadius: 10, padding: "6px 10px", display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
      <strong style={{ fontSize: "0.85rem", color: "#be123c" }}>🏷️ 모션 카드</strong>
      {TYPES.map((x) => (
        <button key={x.id} type="button" disabled={disabled} onClick={() => { setType(x.id); if (title.trim()) void save({ type: x.id }); }}
          style={{ padding: "2px 9px", borderRadius: 999, fontSize: "0.75rem", fontWeight: 700, cursor: "pointer",
            border: type === x.id ? "1.5px solid #e11d48" : "1px solid #cbd5e1", background: type === x.id ? "#ffe4e6" : "#fff" }}>{x.label}</button>
      ))}
      <span style={{ fontSize: "0.72rem", color: "#64748b" }}>합치기 때 이 씬 시작에 나와요 · 비우면 없음 {msg}</span>
      <div style={{ display: "flex", gap: 6, width: "100%" }}>
        <input value={title} maxLength={24} disabled={disabled} placeholder={t.title} style={input}
          onChange={(e) => setTitle(e.target.value)} onBlur={() => void save({ title })} />
        <input value={sub} maxLength={40} disabled={disabled} placeholder={t.sub} style={input}
          onChange={(e) => setSub(e.target.value)} onBlur={() => void save({ sub })} />
      </div>
    </div>
  );
}
