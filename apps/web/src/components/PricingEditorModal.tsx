import { useState } from "react";

import { savePricing, type PricingConfig } from "../pricing";
import { VIDEO_MODELS } from "./ModelSelectorModal";

interface PricingEditorModalProps {
  readonly pricing: PricingConfig | null;
  readonly onSaved: (next: PricingConfig) => void;
  readonly onClose: () => void;
}

type Row = { duration: string; credits: string };

function rowsFromPricing(pricing: PricingConfig | null): Record<string, Row[]> {
  const out: Record<string, Row[]> = {};
  const ids = new Set<string>([...VIDEO_MODELS.map((m) => m.id), ...Object.keys(pricing?.models ?? {})]);
  ids.forEach((id) => {
    const durs = pricing?.models[id]?.durations ?? {};
    const rows = Object.keys(durs)
      .sort((a, b) => Number(a) - Number(b))
      .map((k) => ({ duration: k, credits: durs[k] === null || durs[k] === undefined ? "" : String(durs[k]) }));
    out[id] = rows.length ? rows : [{ duration: "5", credits: "" }];
  });
  return out;
}

function today(): string {
  const d = new Date();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${mm}-${dd}`;
}

const cellInput = {
  width: "62px",
  padding: "3px 5px",
  borderRadius: "5px",
  border: "1px solid rgba(255,255,255,0.18)",
  background: "#0d1117",
  color: "#f1f5f9",
  fontSize: "12px"
} as const;

/** 💳 영상 모델별 크레딧 요금표 편집 (config/model_pricing.json 저장) */
export function PricingEditorModal({ pricing, onSaved, onClose }: PricingEditorModalProps) {
  const [rows, setRows] = useState<Record<string, Row[]>>(() => rowsFromPricing(pricing));
  const [balance, setBalance] = useState<string>(pricing?.balance === null || pricing?.balance === undefined ? "" : String(pricing.balance));
  const [updatedAt, setUpdatedAt] = useState<string>(pricing?.updated_at || today());
  const [unit, setUnit] = useState<string>(pricing?.unit || "크레딧");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const modelName = (id: string) => VIDEO_MODELS.find((m) => m.id === id)?.name ?? id;

  function updateRow(modelId: string, idx: number, patch: Partial<Row>) {
    setRows((prev) => ({
      ...prev,
      [modelId]: prev[modelId].map((r, i) => (i === idx ? { ...r, ...patch } : r))
    }));
  }

  async function handleSave() {
    setError(null);
    const models: Record<string, { durations: Record<string, number | null> }> = {};
    for (const [id, list] of Object.entries(rows)) {
      const durations: Record<string, number | null> = {};
      for (const r of list) {
        const sec = Number(r.duration);
        if (!r.duration.trim() || !Number.isFinite(sec) || sec <= 0) {
          setError(`${modelName(id)}: 길이(초)를 숫자로 입력해 주세요.`);
          return;
        }
        const c = r.credits.trim();
        if (c && (!Number.isFinite(Number(c)) || Number(c) < 0)) {
          setError(`${modelName(id)} ${sec}초: 크레딧은 0 이상 숫자여야 합니다.`);
          return;
        }
        durations[String(Math.round(sec))] = c ? Number(c) : null;
      }
      if (Object.keys(durations).length === 0) {
        setError(`${modelName(id)}: 생성 가능한 길이를 1개 이상 남겨 주세요.`);
        return;
      }
      models[id] = { durations };
    }
    const b = balance.trim();
    if (b && (!Number.isFinite(Number(b)) || Number(b) < 0)) {
      setError("남은 크레딧은 0 이상 숫자여야 합니다.");
      return;
    }
    setSaving(true);
    try {
      const next = await savePricing({
        updated_at: updatedAt.trim() || today(),
        unit: unit.trim() || "크레딧",
        models,
        ...(b ? { balance: Number(b) } : { clear_balance: true })
      });
      onSaved(next);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "요금표 저장 실패");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="크레딧 요금표 편집"
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(0,0,0,0.75)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 10000,
        padding: "1rem"
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        style={{
          width: "100%",
          maxWidth: "640px",
          maxHeight: "88vh",
          background: "#161b22",
          border: "1px solid rgba(255,255,255,0.15)",
          borderRadius: "14px",
          color: "#e2e8f0",
          display: "flex",
          flexDirection: "column",
          overflow: "hidden"
        }}
      >
        <div style={{ padding: "1rem 1.2rem", borderBottom: "1px solid rgba(255,255,255,0.08)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h3 style={{ margin: 0, fontSize: "1.05rem" }}>💳 영상 모델 크레딧 요금표</h3>
            <button type="button" onClick={onClose} style={{ background: "transparent", border: "none", color: "#94a3b8", fontSize: "18px", cursor: "pointer" }}>
              ✕
            </button>
          </div>
          <p style={{ margin: "6px 0 0", fontSize: "12px", color: "#94a3b8", lineHeight: 1.5 }}>
            모델마다 <strong>생성 가능한 길이(초)</strong>와 그 길이의 <strong>크레딧</strong>을 입력하세요. 모르는 값은 비워두면 "미설정"으로 표시되고 합계에서 빠집니다.
            여기 적은 길이 목록대로 영상이 생성됩니다 (예: Grok에 8초를 추가하면 8초로 요청).
          </p>
          <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", marginTop: "10px", fontSize: "12px" }}>
            <label style={{ display: "flex", alignItems: "center", gap: "5px" }}>
              남은 크레딧
              <input aria-label="남은 크레딧" style={{ ...cellInput, width: "80px" }} value={balance} placeholder="미입력" onChange={(e) => setBalance(e.target.value)} />
            </label>
            <label style={{ display: "flex", alignItems: "center", gap: "5px" }}>
              요금표 기준일
              <input aria-label="요금표 기준일" style={{ ...cellInput, width: "100px" }} value={updatedAt} onChange={(e) => setUpdatedAt(e.target.value)} />
            </label>
            <label style={{ display: "flex", alignItems: "center", gap: "5px" }}>
              단위
              <input aria-label="단위" style={cellInput} value={unit} onChange={(e) => setUnit(e.target.value)} />
            </label>
          </div>
        </div>

        <div style={{ flex: 1, overflowY: "auto", padding: "0.6rem 1.2rem" }}>
          {Object.keys(rows).map((id) => (
            <div key={id} style={{ padding: "8px 0", borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
              <div style={{ fontWeight: "bold", fontSize: "13px", marginBottom: "5px" }}>
                {modelName(id)} <span style={{ color: "#64748b", fontWeight: "normal", fontSize: "11px" }}>({id})</span>
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", alignItems: "center" }}>
                {rows[id].map((r, idx) => (
                  <span key={idx} style={{ display: "inline-flex", alignItems: "center", gap: "3px", background: "rgba(255,255,255,0.04)", padding: "3px 6px", borderRadius: "6px", fontSize: "12px" }}>
                    <input aria-label={`${modelName(id)} 길이`} style={{ ...cellInput, width: "40px" }} value={r.duration} onChange={(e) => updateRow(id, idx, { duration: e.target.value })} />
                    초
                    <input aria-label={`${modelName(id)} ${r.duration}초 크레딧`} style={cellInput} value={r.credits} placeholder="미설정" onChange={(e) => updateRow(id, idx, { credits: e.target.value })} />
                    <button
                      type="button"
                      title="이 길이 삭제"
                      disabled={rows[id].length <= 1}
                      onClick={() => setRows((prev) => ({ ...prev, [id]: prev[id].filter((_, i) => i !== idx) }))}
                      style={{ background: "transparent", border: "none", color: "#f87171", cursor: "pointer", fontSize: "13px" }}
                    >
                      ✕
                    </button>
                  </span>
                ))}
                <button
                  type="button"
                  className="secondary-button"
                  style={{ fontSize: "11px", padding: "2px 8px" }}
                  onClick={() => setRows((prev) => ({ ...prev, [id]: [...prev[id], { duration: "", credits: "" }] }))}
                >
                  + 길이 추가
                </button>
              </div>
            </div>
          ))}
        </div>

        <div style={{ padding: "0.8rem 1.2rem", borderTop: "1px solid rgba(255,255,255,0.08)", display: "flex", alignItems: "center", gap: "10px" }}>
          {error && <span style={{ color: "#f87171", fontSize: "12px", flex: 1 }}>{error}</span>}
          <span style={{ flex: error ? 0 : 1 }} />
          <button type="button" className="secondary-button" onClick={onClose} disabled={saving}>
            취소
          </button>
          <button type="button" className="primary-button" onClick={handleSave} disabled={saving}>
            {saving ? "저장 중..." : "💾 요금표 저장"}
          </button>
        </div>
      </div>
    </div>
  );
}
