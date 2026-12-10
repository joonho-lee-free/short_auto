// 📋 표로 보기: 공고·계약·발주예정을 엑셀처럼 한 줄씩. 열 눌러 정렬, 검색·금액·구분 필터, 엑셀(CSV) 받기, 진행상태·메모.
import { useEffect, useMemo, useState } from "react";

type F = Partial<Record<"org" | "no" | "method" | "kind" | "rate" | "close" | "period" | "winner" | "person" | "tel" | "addr" | "region", string>> & { base?: number; win_amt?: number };
type Ev = { id: string; date: string; kind: string; title: string; org: string; dept: string; amount: number; firm?: string; src: string; link?: string; band?: string; fit?: string; hide?: string; f?: F; state?: { status?: string; memo?: string } };
type Row = Record<string, string | number> & { id: string; link: string };
const STEPS = ["", "미접촉", "연락함", "제안함", "계약", "보류"];
const KINDS = ["전체", "공고", "계약", "예정", "지원"];
const today = new Date(Date.now() + 9 * 36e5).toISOString().slice(0, 10);
const won = (n: number) => (n ? Math.round(n).toLocaleString() : "");
const COLS: [string, string][] = [["no", "NO"], ["qual", "자격"], ["org", "기관명"], ["title", "공고제목"], ["bid", "공고번호"], ["method", "계약방법"], ["kind", "구분"], ["base", "기초가격"], ["rate", "하한율"],
  ["close", "입찰마감일"], ["period", "용역제공기간"], ["winner", "낙찰기업"], ["win", "낙찰기업가"], ["ratio", "낙찰률"], ["person", "담당자"], ["tel", "연락처"], ["addr", "주소"], ["status", "진행상태"], ["memo", "메모"]];
const NUM = new Set(["no", "base", "win", "ratio", "rate"]);

function toRow(e: Ev): Row {
  const f = e.f ?? {}, base = f.base || (e.kind === "공고" || e.kind === "예정" ? e.amount : 0), win = f.win_amt || (e.kind === "계약" ? e.amount : 0);
  const close = (f.close || e.date || "").slice(0, 16), dd = e.kind === "공고" && close.slice(0, 10) >= today ? Math.round((+new Date(close.slice(0, 10)) - +new Date(today)) / 864e5) : null;
  return { id: e.id, link: e.link ?? "", no: 0, qual: [e.hide || e.fit || e.band || "", f.region].filter(Boolean).join(" · "), org: f.org || e.org || e.dept, title: e.title, bid: f.no ?? "",
    method: f.method ?? "", kind: [e.kind, f.kind].filter(Boolean).join(" · "), base, rate: f.rate ? +f.rate : "", close: close + (dd !== null ? ` (D-${dd})` : ""), period: f.period ?? "",
    winner: f.winner || e.firm || "", win, ratio: base && win ? +(win / base * 100).toFixed(2) : "", person: f.person ?? "", tel: f.tel ?? "", addr: f.addr ?? "", status: e.state?.status ?? "", memo: e.state?.memo ?? "" };
}

export function BidTable() {
  const [ev, setEv] = useState<Ev[]>([]);
  const [q, setQ] = useState(""), [kind, setKind] = useState("전체"), [min, setMin] = useState(""), [max, setMax] = useState("");
  const [sort, setSort] = useState<[string, number]>(["close", -1]);
  useEffect(() => { void fetch("/api/sales/board").then((r) => r.json()).then((d) => setEv(d.events ?? [])); }, []);
  const put = (id: string, patch: { status?: string; memo?: string }) => {
    setEv((x) => x.map((e) => (e.id === id ? { ...e, state: { ...e.state, ...patch } } : e)));
    void fetch(`/api/sales/${encodeURIComponent("공고:" + id)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
    const e = ev.find((x) => x.id === id);  // '계약'으로 바꾸면 대시보드 왼쪽 '수주·할 일'에 카드가 생김
    if (patch.status === "계약" && e) void fetch(`/api/schedule/${encodeURIComponent("win:" + id)}`, { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: e.title.replace(/^\[[^\]]+\]\s*/, ""), org: e.f?.org || e.org || e.dept, amount: e.f?.win_amt || e.amount || 0, period: e.f?.period ?? "", lane: "수주", date: e.date, status: "계획" }) });
  };
  const rows = useMemo(() => {
    const lo = +min * 1e4 || 0, hi = +max * 1e4 || Infinity, [k, dir] = sort;
    const r = ev.filter((e) => e.kind !== "적기" && (kind === "전체" || e.kind === kind)).map(toRow)
      .filter((x) => { const a = +x.base || +x.win; return (!q || Object.values(x).join(" ").includes(q)) && (!a || (a >= lo && a <= hi)) && (!(min || max) || a); })
      .sort((a, b) => (NUM.has(k) ? (+a[k] || 0) - (+b[k] || 0) : String(a[k]).localeCompare(String(b[k]))) * dir);
    return r.map((x, i): Row => ({ ...x, no: i + 1 }));
  }, [ev, q, kind, min, max, sort]);
  const csv = () => {
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const body = [COLS.map((c) => c[1]), ...rows.map((r) => COLS.map(([k]) => r[k]))].map((l) => l.map(esc).join(",")).join("\r\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(["\ufeff" + body], { type: "text/csv" })); a.download = `영업_공고표_${today}.csv`; a.click();
  };
  const th = { position: "sticky" as const, top: 0, background: "#f1f5f9", border: "1px solid #dbe3ea", padding: "4px 6px", whiteSpace: "nowrap" as const, cursor: "pointer" };
  const td = { border: "1px solid #e5e7eb", padding: "3px 6px", whiteSpace: "nowrap" as const };
  const cell = (r: Row, k: string) => {
    if (k === "title") return r.link ? <a href={r.link} target="_blank" rel="noreferrer">{r.title}</a> : r.title;
    if (k === "bid") return r.bid && r.link ? <a href={r.link} target="_blank" rel="noreferrer">{r.bid}</a> : r.bid;
    if (k === "base" || k === "win") return won(+r[k]);
    if (k === "status") return <select value={String(r.status)} onChange={(e) => put(r.id, { status: e.target.value })}>{STEPS.map((s) => <option key={s} value={s}>{s || "-"}</option>)}</select>;
    if (k === "memo") return <input defaultValue={String(r.memo)} onBlur={(e) => e.target.value !== r.memo && put(r.id, { memo: e.target.value })} style={{ width: 160 }} />;
    if (k === "qual") return <span style={{ color: String(r.qual).includes("가능") ? "#16a34a" : "#64748b" }}>{r.qual}</span>;
    return r[k];
  };

  return (
    <div style={{ fontSize: 12 }}>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="🔍 기관·공고명·공고번호·낙찰기업" style={{ width: 260, border: "2px solid #2563eb", borderRadius: 6, padding: "4px 8px" }} />
        {KINDS.map((k) => <button key={k} type="button" onClick={() => setKind(k)} style={{ padding: "3px 10px", borderRadius: 6, border: "1px solid #0f172a", background: kind === k ? "#0f172a" : "#fff", color: kind === k ? "#fff" : "#0f172a" }}>{k}</button>)}
        <b>금액</b><input value={min} onChange={(e) => setMin(e.target.value)} placeholder="최소" style={{ width: 60 }} />만원 ~ <input value={max} onChange={(e) => setMax(e.target.value)} placeholder="최대" style={{ width: 60 }} />만원
        <button type="button" onClick={csv}>📥 엑셀(CSV) 받기</button>
        <span className="muted">총 {rows.length}건 · 열 제목을 누르면 정렬</span>
      </div>
      <div style={{ overflow: "auto", maxHeight: "75vh", border: "1px solid #dbe3ea" }}>
        <table style={{ borderCollapse: "collapse", background: "#fff" }}>
          <thead><tr>{COLS.map(([k, l]) => <th key={k} style={th} onClick={() => setSort(([a, d]) => [k, a === k ? -d : 1])}>{l}{sort[0] === k ? (sort[1] > 0 ? " ▲" : " ▼") : " ↕"}</th>)}</tr></thead>
          <tbody>{rows.map((r) => <tr key={r.id}>{COLS.map(([k]) => <td key={k} style={{ ...td, textAlign: NUM.has(k) ? "right" : "left", maxWidth: k === "title" ? 340 : undefined, overflow: "hidden", textOverflow: "ellipsis" }} title={k === "title" ? String(r.title) : undefined}>{cell(r, k)}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </div>
  );
}
