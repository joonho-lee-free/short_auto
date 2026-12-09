// 🏪 영업·상인회: 부산 전통시장 명단 + 지원사업 선정(예산 있는 곳) 표시. 서버 PC가 매일 7시에 모음.
import { useEffect, useState } from "react";

type News = { program: string; title: string; link: string; date: string };
type Market = { name: string; gu: string; addr: string; stores: number; type: string; cycle: string; items: string; phone: string; home: string; budget: News[]; status: string; memo: string };
const STEPS = ["미접촉", "연락", "제안", "계약", "보류"];
const STEP_C: Record<string, string> = { 미접촉: "#94a3b8", 연락: "#2563eb", 제안: "#ea580c", 계약: "#16a34a", 보류: "#64748b" };
const q = (s: string) => encodeURIComponent(s);

export function MarketsPanel() {
  const [d, setD] = useState<{ updated?: string; markets: Market[] }>({ markets: [] });
  const [gu, setGu] = useState("전체"), [rich, setRich] = useState(false), [s, setS] = useState(""), [open, setOpen] = useState("");
  const load = () => fetch("/api/sales/markets").then((r) => r.json()).then(setD).catch(() => undefined);
  useEffect(() => { void load(); }, []);
  const put = async (name: string, patch: Partial<Market>) => {
    setD((x) => ({ ...x, markets: x.markets.map((m) => (m.name === name ? { ...m, ...patch } : m)) }));
    await fetch(`/api/sales/${q("시장:" + name)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
  };
  const gus = ["전체", ...[...new Set(d.markets.map((m) => m.gu))].sort()];
  const list = d.markets
    .filter((m) => (gu === "전체" || m.gu === gu) && (!rich || m.budget.length) && (!s || (m.name + m.addr).includes(s)))
    .sort((a, b) => +!!b.budget.length - +!!a.budget.length || b.stores - a.stores);
  const box = { border: "1px solid #dbe3ea", borderRadius: 8, background: "#fff", padding: 10 };

  return (
    <div style={{ ...box, borderColor: "#16a34a", marginTop: 10 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
        <b style={{ color: "#16a34a", fontSize: 15 }}>🏪 영업·상인회 · 부산 전통시장 <small style={{ color: "#64748b", fontWeight: 400 }}>{d.markets.length}곳 · 💰 예산 있는 곳 {d.markets.filter((m) => m.budget.length).length}곳{d.updated ? ` · ${d.updated} 수집` : ""}</small></b>
        <select value={gu} onChange={(e) => setGu(e.target.value)}>{gus.map((g) => <option key={g}>{g}</option>)}</select>
        <label><input type="checkbox" checked={rich} onChange={(e) => setRich(e.target.checked)} /> 💰 예산 있는 곳만</label>
        <input value={s} onChange={(e) => setS(e.target.value)} placeholder="🔍 시장 이름·주소" style={{ width: 160, padding: "3px 8px" }} />
      </div>
      {!d.markets.length ? <p className="muted">아직 모은 명단이 없어요. 서버 PC가 매일 아침 7시에 받아요.</p> : null}
      <div style={{ maxHeight: 520, overflowY: "auto" }}>
        {list.map((m) => (
          <div key={m.name} style={{ borderBottom: "1px solid #f1f5f9", padding: "6px 2px" }}>
            <div onClick={() => setOpen(open === m.name ? "" : m.name)} style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", cursor: "pointer" }}>
              <span style={{ width: 8, height: 8, borderRadius: 4, background: STEP_C[m.status] }} title={m.status} />
              <b>{m.name}</b>
              <small style={{ color: "#64748b" }}>{m.gu} · 점포 {m.stores}</small>
              {[...new Set(m.budget.map((b) => b.program))].map((p) => <span key={p} style={{ fontSize: 11, background: "#fef3c7", color: "#92400e", borderRadius: 4, padding: "0 6px" }}>💰 {p}</span>)}
            </div>
            {open === m.name ? (
              <div style={{ fontSize: 12, padding: "6px 0 2px 14px", display: "grid", gap: 5 }}>
                <div>{m.addr} · {m.type} · {m.cycle}{m.items ? ` · ${m.items}` : ""}</div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <a href={`https://map.naver.com/p/search/${q(m.name + " " + m.gu)}`} target="_blank" rel="noreferrer">🗺 지도</a>
                  <a href={`https://search.naver.com/search.naver?query=${q(m.name + " 상인회 전화번호")}`} target="_blank" rel="noreferrer">📞 상인회 연락처 찾기</a>
                  {m.phone ? <a href={`tel:${m.phone}`}>{m.phone}</a> : null}
                  {m.home ? <a href={m.home} target="_blank" rel="noreferrer">홈페이지</a> : null}
                </div>
                {m.budget.map((b) => <a key={b.link} href={b.link} target="_blank" rel="noreferrer" style={{ color: "#92400e" }}>💰 {b.date} {b.title}</a>)}
                <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                  {STEPS.map((x) => <button key={x} type="button" onClick={() => void put(m.name, { status: x })} style={{ fontSize: 12, padding: "2px 8px", borderRadius: 5, border: `1px solid ${STEP_C[x]}`, background: m.status === x ? STEP_C[x] : "#fff", color: m.status === x ? "#fff" : STEP_C[x] }}>{x}</button>)}
                </div>
                <textarea defaultValue={m.memo} placeholder="메모 (상인회장 이름, 통화 내용 등)" rows={2} onBlur={(e) => e.target.value !== m.memo && void put(m.name, { memo: e.target.value })} />
              </div>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}
