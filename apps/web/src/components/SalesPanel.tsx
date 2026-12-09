// 🎯 영업·공공 한 화면 (정산 화면 모양): 기간·일 종류·검색 → 기관 분류 카드 → 부서 목록 | 달력 | 상세
// 데이터: /api/sales/board (전수조사 계약 + 공고·계약·발주예정·지원사업 + 제안 적기), 저장은 apps/api/app/sales.py
import { useEffect, useMemo, useState } from "react";
import { GgSum, type Sum } from "./SchedulePage";

type Contract = { date: string; name: string; amount: number; firm: string; entry: string };
type Card = { name: string; rank: number; pitch_months: number[]; firms: [string, number][]; what: string; why: string; when: string; firm_note: string; contracts: Contract[]; status: string; memo: string };
type Ev = { id: string; date: string; kind: string; title: string; org: string; dept: string; card: string; amount: number; src: string; otype: string; work: string; one: boolean; deadline?: boolean; gg?: boolean; link?: string; memo?: string; firm?: string };
type Pick = { t: "dept"; name: string } | { t: "ev"; ev: Ev } | { t: "day"; day: string } | null;

const WORKS = ["전체", "1인 수주 가능", "SNS·쇼츠 운영", "홍보영상 제작", "기타"];
const OTYPES: [string, string][] = [["부산시 본청", "#2563eb"], ["구·군청", "#0f766e"], ["출연·공공기관", "#7c3aed"], ["교육·국가기관", "#ca8a04"], ["지원사업", "#db2777"]];
const KIND: Record<string, string> = { "계약": "#2563eb", "공고": "#dc2626", "예정": "#7c3aed", "적기": "#ea580c", "지원": "#db2777" };
const STATUS_C: Record<string, string> = { "미접촉": "#94a3b8", "연락": "#2563eb", "제안": "#ea580c", "계약": "#16a34a", "보류": "#cbd5e1" };
const short = (d: string) => d.replace(/\s*\(.*/, "").replace(/^(부산광역시|재단법인|\(재\))\s*/, "").replace(/^재단법인/, "") || d;
const pad = (n: number) => String(n).padStart(2, "0");
const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const won = (n: number) => (n ? `${Math.round(n).toLocaleString()}원` : "");
const man = (n: number) => (n ? `${Math.round(n / 1e4).toLocaleString()}만` : "-");
const box = { border: "1px solid #d1d5db", borderRadius: 6, background: "#fff", padding: "8px 10px" };
const sel = { border: "2px solid #0f766e", borderRadius: 6, padding: "2px 6px", fontWeight: 600, color: "#0f766e", background: "#fff" };

export function SalesPanel({ focus }: { focus?: string }) {
  const now = new Date(), today = iso(now), thisYm = today.slice(0, 7);
  const [data, setData] = useState<{ steps: string[]; cards: Card[]; events: Ev[] }>({ steps: [], cards: [], events: [] });
  const [error, setError] = useState("");
  const [from, setFrom] = useState(thisYm), [to, setTo] = useState(thisYm);
  const [work, setWork] = useState("전체"), [otype, setOtype] = useState("전체"), [q, setQ] = useState("");
  const [cal, setCal] = useState(() => new Date(now.getFullYear(), now.getMonth(), 1));
  const [pick, setPick] = useState<Pick>(focus ? { t: "dept", name: focus } : null);
  const load = () => fetch("/api/sales/board").then((r) => (r.ok ? r.json() : Promise.reject(new Error("API 서버가 예전 코드로 실행 중이에요. 쇼츠오토를 다시 켜 주세요.")))).then(setData).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, []);
  useEffect(() => { if (focus) setPick({ t: "dept", name: focus }); }, [focus]);
  const put = async (name: string, patch: Partial<Card>) => {
    setData((d) => ({ ...d, cards: d.cards.map((c) => (c.name === name ? { ...c, ...patch } : c)) }));
    await fetch(`/api/sales/${encodeURIComponent(name)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) }).catch((e) => setError(e.message));
  };

  // 필터: 일 종류·검색은 어디서나, 기간은 검색할 때 풀림(기간 밖 기관도 찾게)
  const base = useMemo(() => data.events.filter((e) =>
    (work === "전체" || e.kind === "적기" || (work === "1인 수주 가능" ? e.one : e.work === work))
    && (!q || `${e.title} ${e.dept} ${e.org}`.includes(q.trim()))), [data.events, work, q]);
  const period = base.filter((e) => q || (e.date.slice(0, 7) >= from && e.date.slice(0, 7) <= to));
  const shown = period.filter((e) => otype === "전체" || e.otype === otype);
  const orgCards = OTYPES.map(([o, c]) => {
    const es = period.filter((e) => e.otype === o && e.kind !== "적기");
    return { o, c, n: es.length, tot: es.reduce((a, e) => a + e.amount, 0), one: es.filter((e) => e.one).reduce((a, e) => a + e.amount, 0), open: es.filter((e) => e.kind === "공고" && e.date >= today).length };
  });
  const depts = Object.values(shown.reduce<Record<string, { dept: string; card: string; otype: string; sum: number; n: number; soon: boolean; open: number }>>((m, e) => {
    const d = (m[e.dept] ??= { dept: e.dept, card: e.card, otype: e.otype, sum: 0, n: 0, soon: false, open: 0 });
    if (e.kind === "적기") d.soon = true; else { d.sum += e.amount; d.n += 1; }
    if (e.kind === "공고" && e.date >= today) d.open += 1;
    return m;
  }, {})).sort((a, b) => b.open - a.open || b.sum - a.sum || Number(b.soon) - Number(a.soon));
  const calEv = base.filter((e) => otype === "전체" || e.otype === otype);
  const cardOf = (name: string) => data.cards.find((c) => c.name === name);

  const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1), lastYm = `${prev.getFullYear()}-${pad(prev.getMonth() + 1)}`;
  const quick: [string, string, string][] = [["이번 달", thisYm, thisYm], ["지난 달", lastYm, lastYm], ["올해", `${now.getFullYear()}-01`, `${now.getFullYear()}-12`], ["전체", "2025-01", `${now.getFullYear() + 1}-12`]];
  const setPeriod = (a: string, b: string) => { setFrom(a); setTo(b); setCal(new Date(+a.slice(0, 4), +a.slice(5) - 1, 1)); };
  const Ym = ({ v, set }: { v: string; set: (s: string) => void }) => (
    <><select style={sel} value={v.slice(0, 4)} onChange={(e) => set(`${e.target.value}-${v.slice(5)}`)}>{[2025, 2026, 2027].map((y) => <option key={y} value={y}>{y}년</option>)}</select>
      <select style={sel} value={v.slice(5)} onChange={(e) => set(`${v.slice(0, 4)}-${e.target.value}`)}>{Array.from({ length: 12 }, (_, i) => pad(i + 1)).map((m) => <option key={m} value={m}>{+m}월</option>)}</select></>
  );
  const pill = (on: boolean, c = "#0f172a") => ({ fontSize: 13, padding: "4px 12px", borderRadius: 6, border: `1px solid ${on ? "#0f172a" : c}`, background: on ? "#0f172a" : "#fff", color: on ? "#fff" : c, fontWeight: on ? 700 : 500, cursor: "pointer" });

  return (
    <div style={{ fontSize: 13 }}>
      <h1 style={{ margin: "0 0 10px", fontSize: 24 }}>🎯 영업·공공</h1>
      {error ? <p className="status-banner status-banner--warning">{error}</p> : null}
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="🔍 기관·부서·사업명 검색 (기간과 상관없이 찾아요)" style={{ width: 300, border: "2px solid #2563eb", borderRadius: 6, padding: "5px 10px" }} />
        {WORKS.map((w) => <button key={w} type="button" style={pill(work === w, w === "1인 수주 가능" ? "#16a34a" : "#334155")} onClick={() => setWork(w)}>{w}</button>)}
      </div>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", marginBottom: 10 }}>
        <b>기간 선택</b><Ym v={from} set={(v) => setPeriod(v, v > to ? v : to)} /> ~ <Ym v={to} set={(v) => setTo(v < from ? from : v)} /> 까지
        {quick.map(([l, a, b]) => <button key={l} type="button" style={{ ...pill(from === a && to === b), fontSize: 12 }} onClick={() => setPeriod(a, b)}>{l}</button>)}
        {q ? <span style={{ color: "#dc2626" }}>검색 중이라 기간 제한 없이 보여요</span> : null}
      </div>

      {/* 기관 분류 카드: 정산의 매출·매입 카드처럼 */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(165px, 1fr))", gap: 6, marginBottom: 10 }}>
        {[{ o: "전체", c: "#0f172a", n: period.filter((e) => e.kind !== "적기").length, tot: period.reduce((a, e) => a + e.amount, 0), one: period.filter((e) => e.one).reduce((a, e) => a + e.amount, 0), open: period.filter((e) => e.kind === "공고" && e.date >= today).length }, ...orgCards].map((g) => (
          <div key={g.o} onClick={() => setOtype(g.o)} style={{ ...box, cursor: "pointer", border: otype === g.o ? `2px solid ${g.c}` : box.border, background: otype === g.o ? "#f8fafc" : "#fff", opacity: g.n || g.o === "전체" ? 1 : 0.5 }}>
            <div style={{ color: g.c, fontWeight: 700 }}>{g.o} <small style={{ color: "#64748b", fontWeight: 400 }}>{g.n}건</small></div>
            <div style={{ fontSize: 18, fontWeight: 700, color: g.c }}>{won(g.tot) || "0원"}</div>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}><span style={{ color: "#64748b" }}>1인 수주 가능</span><b style={{ color: "#16a34a" }}>{won(g.one) || "0"}</b></div>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}><span style={{ color: "#64748b" }}>진행 중 공고</span><b style={{ color: g.open ? "#dc2626" : "#64748b" }}>{g.open}건</b></div>
          </div>
        ))}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "200px minmax(0, 1fr) 300px", gap: 8, alignItems: "start" }}>
        {/* 왼쪽: 부서 목록 */}
        <div style={{ ...box, borderColor: "#0f766e", maxHeight: 760, overflowY: "auto" }}>
          <b style={{ color: "#0f766e" }}>🏢 기관·부서 <small style={{ color: "#64748b", fontWeight: 400 }}>{depts.length}곳</small></b>
          {depts.length ? null : <p className="muted">이 기간에는 없어요. [전체] 기간이나 검색을 써 보세요.</p>}
          {depts.map((d) => {
            const c = cardOf(d.card), on = pick?.t === "dept" && pick.name === d.dept;
            return (
              <div key={d.dept} onClick={() => setPick({ t: "dept", name: d.dept })} style={{ padding: "5px 4px", borderBottom: "1px solid #f1f5f9", cursor: "pointer", background: on ? "#f0fdfa" : undefined }}>
                <div style={{ display: "flex", gap: 4, alignItems: "center" }}>
                  {c ? <span title={c.status} style={{ width: 8, height: 8, borderRadius: 4, background: STATUS_C[c.status] }} /> : null}
                  <span style={{ flex: 1, overflow: "hidden", whiteSpace: "nowrap", textOverflow: "ellipsis", fontWeight: 600 }} title={d.dept}>{d.dept.replace(/\s*\(.*/, "")}</span>
                  {d.open ? <span style={{ fontSize: 11, color: "#dc2626" }}>공고{d.open}</span> : null}
                  {d.soon ? <span style={{ fontSize: 11, color: "#ea580c" }}>적기</span> : null}
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "#64748b" }}><span>{d.otype} · {d.n}건</span><span>{man(d.sum)}</span></div>
              </div>
            );
          })}
        </div>

        {/* 가운데: 달력 */}
        <Calendar cal={cal} setCal={setCal} events={calEv} today={today} from={from} to={to} q={q} onDay={(day) => setPick({ t: "day", day })} onEv={(ev) => setPick({ t: "ev", ev })} />

        {/* 오른쪽: 이번 주 할 일 + 상세 */}
        <div style={{ display: "grid", gap: 8 }}>
          <Todo events={data.events} cards={data.cards} today={today} onEv={(ev) => setPick({ t: "ev", ev })} onDept={(name) => setPick({ t: "dept", name })} />
          <div style={{ ...box, borderColor: "#7c3aed" }}>
            {!pick ? <p className="muted" style={{ margin: 0 }}>부서, 달력의 날짜나 건을 누르면 여기에 자세히 나와요.</p>
              : pick.t === "dept" ? <DeptDetail name={pick.name} card={cardOf(pick.name)} events={data.events.filter((e) => e.dept === pick.name && e.kind !== "적기")} steps={data.steps} put={put} onEv={(ev) => setPick({ t: "ev", ev })} />
                : pick.t === "day" ? <DayList day={pick.day} events={calEv.filter((e) => e.date === pick.day)} onEv={(ev) => setPick({ t: "ev", ev })} />
                  : <EvDetail ev={pick.ev} onDept={(name) => setPick({ t: "dept", name })} />}
          </div>
        </div>
      </div>
    </div>
  );
}

function Line({ e, onClick }: { e: Ev; onClick: () => void }) {
  return (
    <div onClick={(x) => { x.stopPropagation(); onClick(); }} title={`${e.dept} · ${e.title}`}
      style={{ display: "flex", gap: 4, fontSize: 11, lineHeight: "16px", cursor: "pointer", color: KIND[e.kind] }}>
      <span style={{ flex: 1, overflow: "hidden", whiteSpace: "nowrap", textOverflow: "ellipsis" }}>{e.kind === "적기" ? "📞" : e.kind === "공고" ? "🔴" : e.kind === "예정" ? "🟣" : ""}{short(e.dept)}</span>
      {e.amount ? <b style={{ color: "#334155" }}>{man(e.amount)}</b> : null}
    </div>
  );
}

function Calendar({ cal, setCal, events, today, from, to, q, onDay, onEv }: { cal: Date; setCal: (d: Date) => void; events: Ev[]; today: string; from: string; to: string; q: string; onDay: (d: string) => void; onEv: (e: Ev) => void }) {
  const start = new Date(cal); start.setDate(1 - cal.getDay());
  const cells = Array.from({ length: 42 }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d; });
  const ym = `${cal.getFullYear()}-${pad(cal.getMonth() + 1)}`, monthEv = events.filter((e) => e.date.startsWith(ym) && e.kind !== "적기");
  return (
    <div style={{ ...box, borderColor: "#cbd5e1" }}>
      <div style={{ display: "flex", justifyContent: "center", alignItems: "center", gap: 12, marginBottom: 6 }}>
        <button type="button" onClick={() => setCal(new Date(cal.getFullYear(), cal.getMonth() - 1, 1))}>‹</button>
        <b style={{ fontSize: 18 }}>{cal.getFullYear()}년 {cal.getMonth() + 1}월</b>
        <button type="button" onClick={() => setCal(new Date(cal.getFullYear(), cal.getMonth() + 1, 1))}>›</button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", border: "1px solid #e5e7eb" }}>
        {["일", "월", "화", "수", "목", "금", "토"].map((w, i) => <div key={w} style={{ textAlign: "center", padding: 3, fontWeight: 600, color: i === 0 ? "#dc2626" : i === 6 ? "#2563eb" : "#334155", borderBottom: "1px solid #e5e7eb" }}>{w}</div>)}
        {cells.map((d) => {
          const day = iso(d), list = events.filter((e) => e.date === day), inP = q || (day.slice(0, 7) >= from && day.slice(0, 7) <= to);
          const sum = list.filter((e) => e.kind === "계약").reduce((a, e) => a + e.amount, 0);
          return (
            <div key={day} onClick={() => onDay(day)} style={{ minHeight: 92, padding: 3, borderRight: "1px solid #f1f5f9", borderBottom: "1px solid #f1f5f9", cursor: "pointer", opacity: d.getMonth() === cal.getMonth() ? 1 : 0.35, background: day === today ? "#fefce8" : inP ? "#fff" : "#fafafa" }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}><b style={{ color: d.getDay() === 0 ? "#dc2626" : d.getDay() === 6 ? "#2563eb" : "#334155" }}>{d.getDate()}</b>{sum ? <span style={{ color: "#2563eb" }}>계약 {man(sum)}</span> : null}</div>
              {list.slice(0, 4).map((e) => <Line key={e.id} e={e} onClick={() => onEv(e)} />)}
              {list.length > 4 ? <div style={{ fontSize: 11, color: "#64748b" }}>+{list.length - 4}건 더</div> : null}
            </div>
          );
        })}
      </div>
      <p style={{ margin: "6px 0 0", fontSize: 12, color: "#64748b" }}>
        <b style={{ color: KIND["계약"] }}>계약</b> · <b style={{ color: KIND["공고"] }}>🔴마감 공고</b> · <b style={{ color: KIND["예정"] }}>🟣발주 예정</b> · <b style={{ color: KIND["적기"] }}>📞제안 적기</b> · 날짜를 누르면 그날 건 목록 · 이달 {monthEv.length}건 {man(monthEv.reduce((a, e) => a + e.amount, 0))}
      </p>
    </div>
  );
}

function Todo({ events, cards, today, onEv, onDept }: { events: Ev[]; cards: Card[]; today: string; onEv: (e: Ev) => void; onDept: (n: string) => void }) {
  const in3 = iso(new Date(Date.now() + 3 * 864e5)), ym = today.slice(0, 7);
  const due = events.filter((e) => e.kind === "공고" && e.deadline && e.date >= today && e.date <= in3);
  const soon = events.filter((e) => e.kind === "적기" && e.date.startsWith(ym));
  const going = cards.filter((c) => c.status === "연락" || c.status === "제안");
  return (
    <div style={{ ...box, background: "#fefce8", borderColor: "#eab308" }}>
      <b style={{ color: "#a16207" }}>📌 이번 주 할 일</b>
      {due.map((e) => <div key={e.id} onClick={() => onEv(e)} style={{ cursor: "pointer", color: "#dc2626" }}>🔴 {e.date.slice(5)} 마감 · {e.title} {e.one ? "" : "(1인 범위 밖)"}</div>)}
      {soon.map((e) => <div key={e.id} onClick={() => onDept(e.dept)} style={{ cursor: "pointer", color: "#ea580c" }}>📞 {e.title}</div>)}
      {going.map((c) => <div key={c.name} onClick={() => onDept(c.name)} style={{ cursor: "pointer", color: STATUS_C[c.status] }}>● {c.status} 중 · {c.name.replace(/\s*\(.*/, "")} {c.memo ? `— ${c.memo.slice(0, 30)}` : ""}</div>)}
      {!due.length && !soon.length && !going.length ? <div className="muted">급한 건 없어요.</div> : null}
    </div>
  );
}

function DayList({ day, events, onEv }: { day: string; events: Ev[]; onEv: (e: Ev) => void }) {
  return (
    <div>
      <b style={{ fontSize: 15 }}>{day} <small className="muted">{events.length}건</small></b>
      {events.length ? events.map((e) => <div key={e.id} onClick={() => onEv(e)} style={{ cursor: "pointer", padding: "4px 0", borderBottom: "1px solid #f1f5f9" }}>
        <span style={{ color: KIND[e.kind], fontWeight: 600 }}>[{e.kind}]</span> {e.dept.replace(/\s*\(.*/, "")} · {e.title} <b>{man(e.amount)}</b></div>) : <p className="muted">이날은 없어요.</p>}
    </div>
  );
}

function EvDetail({ ev, onDept }: { ev: Ev; onDept: (n: string) => void }) {
  const [sum, setSum] = useState<Sum | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  useEffect(() => { setSum(null); setErr(""); }, [ev.id]);
  const open = async () => {
    setBusy(true); setErr("");
    try { const r = await fetch(`/api/schedule/gonggo/summary?id=${encodeURIComponent(ev.id)}`); const d = await r.json(); if (!r.ok) throw new Error(d.detail); setSum(d); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return (
    <div>
      <small style={{ color: KIND[ev.kind], fontWeight: 700 }}>{ev.kind} · {ev.src} · {ev.date}{ev.one ? " · 1인 수주 가능" : ""}</small>
      <h3 style={{ margin: "2px 0 6px", fontSize: 15 }}>{ev.title}</h3>
      <p style={{ margin: "2px 0" }}><a href="#" onClick={(e) => { e.preventDefault(); onDept(ev.dept); }}>{ev.dept}</a> · {ev.otype} · {ev.work}{ev.amount ? ` · ${won(ev.amount)}` : ""}{ev.firm ? ` · ${ev.firm}` : ""}</p>
      {(ev.memo ?? "").split("\n").map((l, i) => <p key={i} style={{ margin: "2px 0", color: "#475569" }}>{l}</p>)}
      {ev.gg ? <button type="button" className="primary-button" style={{ width: "auto", marginTop: 6 }} disabled={busy} onClick={() => void open()}>{busy ? "원문 읽는 중…" : sum ? "요약 다시 읽기" : "원문 요약 보기"}</button> : null}
      {err ? <p style={{ color: "#dc2626" }}>{err}</p> : null}
      {sum ? <GgSum s={sum} /> : ev.link ? <p><a href={ev.link} target="_blank" rel="noreferrer">원문 새 창으로 보기 ↗</a></p> : null}
    </div>
  );
}

function DeptDetail({ name, card: c, events, steps, put, onEv }: { name: string; card?: Card; events: Ev[]; steps: string[]; put: (n: string, p: Partial<Card>) => void; onEv: (e: Ev) => void }) {
  const [cell, setCell] = useState("");
  useEffect(() => setCell(""), [name]);
  const thisM = new Date().getMonth() + 1, count = (k: string) => events.filter((e) => e.date.startsWith(k)).length;
  const list = (cell ? events.filter((e) => e.date.startsWith(cell)) : events).slice().sort((a, b) => b.date.localeCompare(a.date));
  return (
    <div>
      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
        <b style={{ fontSize: 15, flex: 1 }}>{c && c.rank < 99 ? `${c.rank}. ` : ""}{name}</b>
        {c ? <select value={c.status} onChange={(e) => void put(c.name, { status: e.target.value })}>{steps.map((s) => <option key={s}>{s}</option>)}</select> : null}
      </div>
      {c ? <>
        <p style={{ margin: "4px 0" }}><b>무엇을</b> {c.what}</p>
        <p style={{ margin: "4px 0" }}><b>언제 제안</b> {c.when || (c.pitch_months.length ? c.pitch_months.map((x) => `${x}월`).join("·") : "반복이 적어 정하지 않음")}</p>
        {c.why ? <p style={{ margin: "4px 0", color: "#475569" }}>{c.why}</p> : null}
        <p style={{ margin: "4px 0" }}><b>업체</b> {c.firm_note || c.firms.map(([f, n]) => `${f}(${n})`).join(", ")}</p>
      </> : <p className="muted" style={{ margin: "4px 0" }}>전수조사 밖 기관이에요. 들어온 공고·계약만 보여요.</p>}
      <div style={{ display: "grid", gridTemplateColumns: "34px repeat(12, 1fr)", gap: 2, fontSize: 10, margin: "8px 0" }}>
        <div />
        {Array.from({ length: 12 }, (_, k) => <div key={k} style={{ textAlign: "center", color: c?.pitch_months.includes(k + 1) ? "#ea580c" : "#64748b", fontWeight: c?.pitch_months.includes(k + 1) ? 700 : 400 }}>{k + 1}{k + 1 === thisM ? "▼" : ""}</div>)}
        {[2025, 2026].map((y) => [<div key={y} style={{ color: "#64748b" }}>{y}</div>, ...Array.from({ length: 12 }, (_, k) => {
          const key = `${y}-${pad(k + 1)}`, n = count(key);
          return <div key={key} onClick={() => n && setCell(cell === key ? "" : key)} style={{ height: 18, borderRadius: 3, display: "flex", alignItems: "center", justifyContent: "center", cursor: n ? "pointer" : "default", background: n ? `rgba(37,99,235,${Math.min(1, 0.35 + n * 0.25)})` : "#f1f5f9", color: "#fff", outline: cell === key ? "2px solid #0f766e" : "none" }}>{n || ""}</div>;
        })])}
      </div>
      <b>{cell ? `${cell.replace("-", "년 ")}월` : "전체"} {list.length}건</b>{cell ? <button type="button" style={{ marginLeft: 6, fontSize: 11 }} onClick={() => setCell("")}>전체 보기</button> : null}
      <div style={{ maxHeight: 260, overflowY: "auto" }}>
        {list.map((e) => <div key={e.id} onClick={() => onEv(e)} style={{ cursor: "pointer", padding: "3px 0", borderBottom: "1px solid #f1f5f9", fontSize: 12 }}>
          <span style={{ color: KIND[e.kind] }}>{e.date}</span> {e.title} <b>{man(e.amount)}</b> {e.firm ? <small className="muted">{e.firm}</small> : null}</div>)}
      </div>
      {c ? <textarea key={c.name} defaultValue={c.memo} placeholder="담당자·연락처·통화 내용 메모" rows={2} style={{ width: "100%", marginTop: 6 }} onBlur={(e) => { if (e.target.value !== c.memo) void put(c.name, { memo: e.target.value }); }} /> : null}
    </div>
  );
}
