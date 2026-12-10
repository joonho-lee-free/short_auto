// 📋 표로 보기: 공고·계약·발주예정을 엑셀처럼 한 줄씩. 열 눌러 정렬, 검색·금액·구분 필터, 엑셀(CSV) 받기, 진행상태·메모.
import { createContext, useContext, useEffect, useMemo, useState } from "react";
// 위쪽 영업·공공의 기간·기관 카드·일 종류·검색을 표에도 그대로 적용 (SalesPanel 이 채워 줌)
export type Scope = { from: string; to: string; otype: string; work: string; q: string; firm: string; setFirm: (f: string) => void; events: Ev[] };
export const SalesScope = createContext<Scope | null>(null);

type F = Partial<Record<"org" | "no" | "method" | "kind" | "rate" | "close" | "period" | "winner" | "person" | "tel" | "addr" | "region", string>> & { base?: number; win_amt?: number };
export type Ev = { otype?: string; one?: boolean; direct?: boolean; work?: string; id: string; date: string; kind: string; title: string; org: string; dept: string; amount: number; firm?: string; src: string; link?: string; band?: string; fit?: string; hide?: string; f?: F; state?: { status?: string; memo?: string; result?: string; person?: string; tel?: string } };
type Row = Record<string, string | number> & { id: string; link: string };
const STEPS = ["", "미접촉", "연락함", "제안함", "계약", "보류"];
const KINDS = ["전체", "공고", "계약", "예정", "지원"];
const today = new Date(Date.now() + 9 * 36e5).toISOString().slice(0, 10);
const won = (n: number) => (n ? Math.round(n).toLocaleString() : "");
const COLS: [string, string][] = [["no", "NO"], ["close", "입찰마감일"], ["qual", "자격"], ["org", "기관명"], ["scope", "용역범위"], ["title", "공고제목"], ["bid", "공고번호"], ["method", "계약방법"], ["kind", "구분"], ["base", "기초가격"], ["rate", "하한율"],
  ["period", "용역제공기간"], ["winner", "낙찰기업"], ["win", "낙찰기업가"], ["result", "결과물"], ["ratio", "낙찰률"], ["person", "담당자"], ["tel", "연락처"], ["addr", "주소"], ["status", "진행상태"], ["memo", "메모"]];
const W0: Record<string, number> = { no: 46, close: 150, qual: 70, org: 190, scope: 105, title: 330, bid: 120, method: 90, kind: 110, base: 100, rate: 60, period: 140, winner: 150, win: 100, ratio: 70, person: 160, tel: 120, addr: 150, result: 110, status: 90, memo: 180 };
const NUM = new Set(["no", "base", "win", "ratio", "rate"]);

// 자격: 나라장터(경쟁입찰 공고) / 1인수의(2,200만 이하) / 장애인(2,200만~5,500만, 장애인기업 확인서로 1인 견적) / 범위초과(5,500만 초과)
const QUAL_C: Record<string, string> = { 나라장터: "#2563eb", "1인수의": "#16a34a", 장애인: "#7c3aed", 범위초과: "#94a3b8" };
function qual(e: Ev, amt: number) {
  if (e.kind === "공고" && !/수의/.test(e.f?.method ?? "")) return "나라장터";
  if (amt > 5.5e7 || (e.hide ?? "").includes("범위 초과")) return "범위초과";
  return amt > 2.2e7 ? "장애인" : amt > 0 ? "1인수의" : "";
}
// 용역범위: 공고명으로 자동 분류
function scope(title: string) {
  if (/SNS|숏폼|쇼츠|유튜브|인스타|채널|릴스|블로그|소셜|뉴미디어|온라인 홍보|인플루언서/i.test(title)) return "SNS 관리";
  if (/영상|동영상|영화|다큐/.test(title)) return "홍보영상 제작";
  if (/디자인|BI|CI|홍보물|브로슈어|리플릿|포스터/.test(title)) return "디자인·홍보물";
  if (/콘텐츠|컨텐츠|홈페이지|웹툰/.test(title)) return "콘텐츠 제작";
  if (/행사|축제|팝업|박람회|이벤트/.test(title)) return "행사·이벤트";
  return "기타";
}
// 용역제공기간: "2026-12-07 ~ 금차 5일, 총차 5일" → "20261207(5)", 장기계약은 "20261207(20/60)"
function period(s = "") {
  const d = s.match(/(\d{4})-(\d{2})-(\d{2})/), a = s.match(/금차\s*(\d+)/)?.[1], b = s.match(/총차\s*(\d+)/)?.[1];
  if (!d) return s;
  return `${d[1]}-${d[2]}-${d[3]}` + (a ? "_" + `(${a}${b && b !== a ? "/" + b : ""})` : "");
}
function toRow(e: Ev): Row {
  const f = e.f ?? {}, base = f.base || (e.kind === "공고" || e.kind === "예정" ? e.amount : 0), win = f.win_amt || (e.kind === "계약" ? e.amount : 0);
  const close = (f.close || e.date || "").slice(0, 16), dd = e.kind === "공고" && close.slice(0, 10) >= today ? Math.round((+new Date(close.slice(0, 10)) - +new Date(today)) / 864e5) : null;
  return { id: e.id, link: e.link ?? "", no: 0, qual: qual(e, base || win || e.amount), org: f.org || e.org || e.dept, scope: scope(e.title), title: e.title, bid: f.no ?? "",
    method: f.method ?? "", kind: [e.kind, f.kind].filter(Boolean).join(" · "), base, rate: f.rate ? +f.rate : "", close: close + (dd !== null ? ` (D-${dd})` : ""), period: period(f.period),
    winner: f.winner || e.firm || "", win, ratio: base && win ? +(win / base * 100).toFixed(2) : "", dept: e.dept, person: e.state?.person || f.person || "", tel: e.state?.tel || f.tel || "", csrc: e.state?.tel || e.state?.person ? "직접" : f.tel ? "공고" : "", addr: f.addr ?? "", result: e.state?.result ?? "", status: e.state?.status ?? "", memo: e.state?.memo ?? "" };
}

export function BidTable() {
  const [ev, setEv] = useState<Ev[]>([]);
  const [q, setQ] = useState(""), [kind, setKind] = useState("전체"), [min, setMin] = useState(""), [max, setMax] = useState("");
  const [sort, setSort] = useState<[string, number]>(["close", -1]);
  // 기본은 이번 달 건만, 검색어를 넣으면 기간과 상관없이 전체에서 찾음
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7));
  const sc = useContext(SalesScope);
  const inScope = (e: Ev) => !sc || (sc.firm ? (e.f?.winner || e.firm) === sc.firm : (sc.otype === "전체" || e.otype === sc.otype)
    && (sc.work === "전체" || (sc.work === "1인 수주 가능" ? e.one : sc.work === "직접 제안(1인 견적)" ? e.direct : e.work === sc.work))
    && (!sc.q || `${e.title} ${e.dept} ${e.org}`.includes(sc.q.trim()))
    && (!!q || !!sc.q || (e.date.slice(0, 7) >= sc.from && e.date.slice(0, 7) <= sc.to)));
  const months = useMemo(() => [...new Set(ev.map((e) => e.date.slice(0, 7)))].filter(Boolean).sort().reverse(), [ev]);
  const [order, setOrderRaw] = useState<string[]>(() => { const s = JSON.parse(localStorage.getItem("bid_cols2") || "null") as string[] | null; return s && s.length === COLS.length && COLS.every(([k]) => s.includes(k)) ? s : COLS.map(([k]) => k); });
  const [hidden, setHiddenRaw] = useState<string[]>(() => JSON.parse(localStorage.getItem("bid_hidden") || "[]"));
  const setOrder = (v: string[]) => { setOrderRaw(v); localStorage.setItem("bid_cols2", JSON.stringify(v)); };
  const setHidden = (v: string[]) => { setHiddenRaw(v); localStorage.setItem("bid_hidden", JSON.stringify(v)); };
  const [drag, setDrag] = useState("");
  // 열 폭: 열 제목 오른쪽 경계를 끌어서 넓히고 줄임 (엑셀처럼, 기기마다 기억)
  const [w, setW] = useState<Record<string, number>>(() => ({ ...W0, ...JSON.parse(localStorage.getItem("bid_w") || "{}") }));
  const resize = (k: string, e: React.MouseEvent) => {
    e.preventDefault(); e.stopPropagation();
    const x0 = e.clientX, w0 = w[k]; let last = w0;
    const mv = (ev: MouseEvent) => { last = Math.max(36, w0 + ev.clientX - x0); setW((v) => ({ ...v, [k]: last })); };
    const up = () => { window.removeEventListener("mousemove", mv); window.removeEventListener("mouseup", up); setW((v) => { const n = { ...v, [k]: last }; localStorage.setItem("bid_w", JSON.stringify(n)); return n; }); };
    window.addEventListener("mousemove", mv); window.addEventListener("mouseup", up);
  };
  const label = Object.fromEntries(COLS), cols = order.filter((k) => !hidden.includes(k));
  const move = (k: string, d: number) => { const o = [...order], i = o.indexOf(k), j = i + d; if (j < 0 || j >= o.length) return; [o[i], o[j]] = [o[j], o[i]]; setOrder(o); };
  useEffect(() => { void fetch("/api/sales/board").then((r) => r.json()).then((d) => setEv(d.events ?? [])); }, []);
  const put = (id: string, patch: { status?: string; memo?: string; result?: string; person?: string; tel?: string }) => {
    setEv((x) => x.map((e) => (e.id === id ? { ...e, state: { ...e.state, ...patch } } : e)));
    void fetch(`/api/sales/${encodeURIComponent("공고:" + id)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
    const e = ev.find((x) => x.id === id);  // '계약'으로 바꾸면 대시보드 왼쪽 '수주·할 일'에 카드가 생김
    if (patch.status === "계약" && e) void fetch(`/api/schedule/${encodeURIComponent("win:" + id)}`, { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: e.title.replace(/^\[[^\]]+\]\s*/, ""), org: e.f?.org || e.org || e.dept, amount: e.f?.win_amt || e.amount || 0, period: e.f?.period ?? "", lane: "수주", date: e.date, status: "계획" }) });
  };
  const book = useMemo(() => {
    const m: Record<string, { person: string; tel: string; csrc: string }> = {};
    for (const x of ev.map(toRow)) if (x.tel && (!m[`${x.org}|${x.dept}`] || x.csrc === "직접")) m[`${x.org}|${x.dept}`] = { person: String(x.person), tel: String(x.tel), csrc: String(x.csrc) };
    return m;
  }, [ev]);
  const fill = (x: Row): Row => { const b = !x.tel && book[`${x.org}|${x.dept}`]; return b ? { ...x, person: x.person || b.person, tel: b.tel, csrc: b.csrc === "직접" ? "직접" : "같은 부서" } : x; };
  const rows = useMemo(() => {
    const lo = +min * 1e4 || 0, hi = +max * 1e4 || Infinity, [k, dir] = sort;
    const r = ev.filter((e) => e.kind !== "적기" && (kind === "전체" || e.kind === kind) && (sc ? inScope(e) : !!q || month === "전체" || e.date.startsWith(month))).map(toRow).map(fill)
      .filter((x) => { const a = +x.base || +x.win; return (!q || Object.values(x).join(" ").includes(q)) && (!a || (a >= lo && a <= hi)) && (!(min || max) || a); })
      .sort((a, b) => (NUM.has(k) ? (+a[k] || 0) - (+b[k] || 0) : String(a[k]).localeCompare(String(b[k]))) * dir);
    return r.map((x, i): Row => ({ ...x, no: i + 1 }));
  }, [book, sc, month, ev, q, kind, min, max, sort]);
  const csv = () => {
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const body = [cols.map((k) => label[k]), ...rows.map((r) => cols.map((k) => r[k]))].map((l) => l.map(esc).join(",")).join("\r\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(["\ufeff" + body], { type: "text/csv" })); a.download = `영업_공고표_${today}.csv`; a.click();
  };
  const th = { position: "sticky" as const, top: 0, background: "#f1f5f9", border: "1px solid #dbe3ea", padding: "4px 6px", whiteSpace: "nowrap" as const, cursor: "pointer" };
  const td = { border: "1px solid #e5e7eb", padding: "3px 6px", whiteSpace: "nowrap" as const };
  const cell = (r: Row, k: string) => {
    if (k === "title") return r.link ? <a href={r.link} target="_blank" rel="noreferrer">{r.title}</a> : r.title;
    if (k === "bid") return r.bid && r.link ? <a href={r.link} target="_blank" rel="noreferrer">{r.bid}</a> : r.bid;
    // 기초가격이 없으면 낙찰기업가를 회색으로 대신 보여 줌
    if (k === "base" && !+r.base && +r.win) return <span style={{ color: "#94a3b8" }} title="기초가격 없음: 낙찰기업가">{won(+r.win)}</span>;
    if (k === "base" || k === "win") return won(+r[k]);
    if (k === "period") { const [d, n] = String(r.period).split("_"); return n ? <>{d}_<b>{n}</b></> : d; }
    if (k === "status") return <select value={String(r.status)} onChange={(e) => put(r.id, { status: e.target.value })}>{STEPS.map((s) => <option key={s} value={s}>{s || "-"}</option>)}</select>;
    // 결과물: 찾은 영상 링크가 있으면 ▶, 없으면 🔍 유튜브에서 계약명+기관으로 바로 찾기, ✎ 로 링크 붙여 넣기
    if (k === "result") {
      const q = "https://www.youtube.com/results?search_query=" + encodeURIComponent(String(r.title).replace(/^\[[^\]]+\]\s*/, "") + " " + String(r.org).replace(/^부산광역시\s*/, ""));
      const edit = () => { const v = prompt("결과물 영상 링크를 붙여 넣으세요 (지우려면 비우기)", String(r.result)); if (v !== null && v !== r.result) put(r.id, { result: v.trim() }); };
      return <span>{r.result ? <a href={String(r.result)} target="_blank" rel="noreferrer" style={{ color: "#dc2626", fontWeight: 700 }}>▶ 보기</a> : <a href={q} target="_blank" rel="noreferrer" title="유튜브에서 찾아보기">🔍 찾기</a>}
        <span onClick={edit} title="링크 붙여 넣기" style={{ cursor: "pointer", marginLeft: 6, color: "#94a3b8" }}>✎</span></span>;
    }
    // 담당자·연락처: 공고(나라장터) → 같은 기관·부서 다른 건 → ✎ 직접 입력, 없으면 🔍 검색
    if (k === "person" || k === "tel") {
      const editC = () => { const v = prompt(`${r.org} ${r.dept}\n담당자 / 연락처 (예: 홍길동 / 051-888-0000)`, `${r.person} / ${r.tel}`); if (v === null) return; const [p, t] = v.split("/").map((s) => s.trim()); put(r.id, { person: p ?? "", tel: t ?? "" }); };
      const tag = k === "tel" && r.csrc ? <small style={{ color: r.csrc === "직접" ? "#16a34a" : "#94a3b8", marginLeft: 4 }}>{r.csrc}</small> : null;
      return <span>{r[k] || (k === "tel" ? <a href={"https://search.naver.com/search.naver?query=" + encodeURIComponent(`${String(r.org)} ${r.dept} 전화번호`)} target="_blank" rel="noreferrer">🔍 찾기</a> : "")}{tag}
        {k === "tel" ? <span onClick={editC} title="담당자·연락처 직접 입력" style={{ cursor: "pointer", marginLeft: 4, color: "#94a3b8" }}>✎</span> : null}</span>;
    }
    if (k === "memo") return <input defaultValue={String(r.memo)} onBlur={(e) => e.target.value !== r.memo && put(r.id, { memo: e.target.value })} style={{ width: 160 }} />;
    if (k === "qual") return <b style={{ color: QUAL_C[String(r.qual)] }}>{r.qual}</b>;
    return r[k];
  };

  return (
    <div style={{ fontSize: 12 }}>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="🔍 기관·공고명·공고번호·낙찰기업" style={{ width: 260, border: "2px solid #2563eb", borderRadius: 6, padding: "4px 8px" }} />
        {sc ? <span className="muted">{sc.otype !== "전체" ? sc.otype + " · " : ""}{sc.from === sc.to ? sc.from.replace("-", "년 ") + "월" : `${sc.from} ~ ${sc.to}`}</span> : <select value={month} onChange={(e) => setMonth(e.target.value)} title="기간 (검색할 땐 전체에서 찾아요)">
          <option value="전체">전체 기간</option>{months.map((m) => <option key={m} value={m}>{m.replace("-", "년 ")}월</option>)}
        </select>}
        {KINDS.map((k) => <button key={k} type="button" onClick={() => setKind(k)} style={{ padding: "3px 10px", borderRadius: 6, border: "1px solid #0f172a", background: kind === k ? "#0f172a" : "#fff", color: kind === k ? "#fff" : "#0f172a" }}>{k}</button>)}
        <b>금액</b><input value={min} onChange={(e) => setMin(e.target.value)} placeholder="최소" style={{ width: 60 }} />만원 ~ <input value={max} onChange={(e) => setMax(e.target.value)} placeholder="최대" style={{ width: 60 }} />만원
        <button type="button" onClick={csv}>📥 엑셀(CSV) 받기</button>
        <span className="muted">{sc?.firm ? <button type="button" onClick={() => sc.setFirm("")} style={{ fontSize: 12, marginRight: 6 }}>🥊 {sc.firm} 계약만 ✕</button> : null}{q && month !== "전체" ? "검색은 전체 기간에서 · " : ""}총 {rows.length}건 · 연락처 {rows.filter((x) => x.tel).length}건 · 열 제목을 누르면 정렬</span>
      </div>
      {hidden.length ? <div style={{ marginBottom: 6 }}>숨긴 열: {hidden.map((k) => <button key={k} type="button" onClick={() => setHidden(hidden.filter((x) => x !== k))} style={{ fontSize: 11, marginRight: 4 }}>{label[k]} 다시 보기</button>)}
        <button type="button" style={{ fontSize: 11 }} onClick={() => { setHidden([]); setOrder(COLS.map(([k]) => k)); }}>열 처음대로</button></div> : null}
      <div style={{ overflow: "auto", maxHeight: 31 * 27, border: "1px solid #dbe3ea" }}>
        <table style={{ borderCollapse: "collapse", background: "#fff", tableLayout: "fixed", width: cols.reduce((a, k) => a + w[k], 0) }}>
          <colgroup>{cols.map((k) => <col key={k} style={{ width: w[k] }} />)}</colgroup>
          <thead><tr>{cols.map((k) => (
            <th key={k} draggable onDragStart={() => setDrag(k)} onDragOver={(e) => e.preventDefault()} title="끌어서 옮기기 · ◂▸ 한 칸씩 · ✕ 숨기기"
              onDrop={() => { if (!drag || drag === k) return; const o = order.filter((x) => x !== drag); o.splice(o.indexOf(k), 0, drag); setOrder(o); setDrag(""); }}
              style={{ ...th, position: "sticky", overflow: "hidden", textOverflow: "ellipsis", opacity: drag === k ? 0.4 : 1 }}>
              <span className="col-ctl" onClick={() => move(k, -1)}>◂</span>
              <span onClick={() => setSort(([a, d]) => [k, a === k ? -d : 1])}>{label[k]}{sort[0] === k ? (sort[1] > 0 ? " ▲" : " ▼") : " ↕"}</span>
              <span className="col-ctl" onClick={() => move(k, 1)}>▸</span><span className="col-ctl" onClick={() => setHidden([...hidden, k])}>✕</span>
              <span className="col-rs" draggable={false} onDragStart={(e) => e.preventDefault()} onMouseDown={(e) => resize(k, e)} onDoubleClick={() => setW((v) => { const n = { ...v, [k]: W0[k] }; localStorage.setItem("bid_w", JSON.stringify(n)); return n; })} />
            </th>))}</tr></thead>
          <tbody>{rows.map((r) => <tr key={r.id}>{cols.map((k) => <td key={k} style={{ ...td, textAlign: NUM.has(k) ? "right" : "left", overflow: "hidden", textOverflow: "ellipsis" }} title={k === "title" ? String(r.title) : undefined}>{cell(r, k)}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <p className="muted" style={{ margin: "6px 0 0" }}>자격: <b style={{ color: QUAL_C.나라장터 }}>나라장터</b> 경쟁입찰 공고 · <b style={{ color: QUAL_C["1인수의"] }}>1인수의</b> 2,200만 이하(지금 바로 1인 견적) · <b style={{ color: QUAL_C.장애인 }}>장애인</b> 2,200만~5,500만(장애인기업 확인서 후 1인 견적) · <b style={{ color: QUAL_C.범위초과 }}>범위초과</b> 5,500만 초과. 결과물: 🔍로 유튜브에서 찾고, 맞는 영상이면 ✎에 링크를 붙여 넣으면 ▶ 보기로 바뀌어요. 열 경계(제목 오른쪽 끝)를 끌면 폭 조절, 두 번 누르면 원래 폭 · 제목을 끌거나 ◂▸로 순서 이동 · ✕로 숨기기 (이 기기에 기억).</p>
    </div>
  );
}

// 🥊 경쟁사 카드: 최근 2년 계약을 낙찰기업별로 모음 (한 달만 보면 너무 적어서 기간 선택과 별개, 기관 분류만 따름)
// 체급: 상 = 직원 10명↑ 또는 건당 평균 5,000만↑ · 중 = 직원 4~9명 또는 평균 2,200만~5,000만 · 하 = 그 아래 (직원 수 모르면 금액만)
// 🔒 같은 부서 2년 연속 수주 · 신규 = 2년간 1건. 누르면 위 표가 그 업체 계약만 보여 줌
type Firm = { staff_auto?: number; staff?: number | string; gear?: string };
const GRADE_C: Record<string, string> = { 상: "#dc2626", 중: "#ea580c", 하: "#16a34a" };
export function Rivals() {
  const sc = useContext(SalesScope), [all, setAll] = useState(false), [grade, setGrade] = useState("하"), [find, setFind] = useState("");
  const [firms, setFirms] = useState<Record<string, Firm>>({});
  useEffect(() => { void fetch("/api/sales/firms").then((r) => r.json()).then(setFirms).catch(() => {}); }, []);
  if (!sc) return null;
  const since = new Date(Date.now() - 730 * 864e5).toISOString().slice(0, 10);
  const m: Record<string, { n: number; sum: number; scope: Record<string, number>; org: Record<string, number>; yr: Record<string, Set<string>> }> = {};
  for (const e of sc.events) {
    const firm = (e.f?.winner || e.firm || "").trim();
    if (e.kind !== "계약" || !firm || e.date < since || (sc.otype !== "전체" && e.otype !== sc.otype)) continue;
    const g = (m[firm] ??= { n: 0, sum: 0, scope: {}, org: {}, yr: {} }), org = (e.f?.org || e.org || e.dept).replace(/^부산광역시\s*/, "") || "부산시";
    g.n += 1; g.sum += e.f?.win_amt || e.amount || 0;
    g.scope[scope(e.title)] = (g.scope[scope(e.title)] ?? 0) + 1; g.org[org] = (g.org[org] ?? 0) + 1;
    (g.yr[e.dept] ??= new Set()).add(e.date.slice(0, 4));
  }
  const top = (o: Record<string, number>, n: number) => Object.entries(o).sort((a, b) => b[1] - a[1]).slice(0, n).map(([k]) => k);
  const info = Object.entries(m).map(([firm, g]) => {
    const f = firms[firm] ?? {}, staff = +(f.staff ?? 0) || f.staff_auto || 0, avg = g.sum / g.n;
    const gr = staff >= 10 || avg >= 5e7 ? "상" : staff >= 4 || avg > 2.2e7 ? "중" : "하";
    return { firm, g, f, staff, avg, gr, lock: Object.values(g.yr).some((s) => [...s].some((y) => s.has(String(+y + 1)))), scopes: top(g.scope, 1), orgs: top(g.org, 2) };
  }).sort((a, b) => b.g.sum - a.g.sum);
  const cnt = (x: string) => info.filter((i) => i.gr === x).length;
  const list = info.filter((i) => (grade === "전체" || i.gr === grade) && (!find || `${i.firm} ${i.gr} ${Object.keys(i.g.scope).join(" ")} ${Object.keys(i.g.org).join(" ")} ${i.f.gear ?? ""}`.includes(find.trim())));
  const edit = (firm: string, f: Firm) => {
    const v = prompt(`${firm}
직원 수 / 장비·메모 (예: 5 / 시네마 카메라, 드론)`, `${f.staff ?? f.staff_auto ?? ""} / ${f.gear ?? ""}`); if (v === null) return;
    const [s, ...g] = v.split("/"), patch = { staff: s.trim(), gear: g.join("/").trim() };
    setFirms((x) => ({ ...x, [firm]: { ...x[firm], ...patch } }));
    void fetch(`/api/sales/${encodeURIComponent("업체:" + firm)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
  };
  const pill = (on: boolean, c: string) => ({ fontSize: 12, padding: "2px 10px", borderRadius: 6, border: `1px solid ${c}`, background: on ? c : "#fff", color: on ? "#fff" : c, fontWeight: 700 });
  const card = { width: 170, borderRadius: 6, background: "#fff", padding: "5px 8px", lineHeight: 1.35, fontSize: 12 } as const;
  const ell = { whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" } as const;
  return (
    <div style={{ display: "grid", gap: 6 }}>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
        <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="🔍 업체명·용역범위·발주처·장비" style={{ width: 220, border: "1px solid #94a3b8", borderRadius: 6, padding: "3px 8px" }} />
        {["하", "중", "상", "전체"].map((x) => <button key={x} type="button" style={pill(grade === x, GRADE_C[x] ?? "#0f172a")} onClick={() => setGrade(x)}>{x}{x !== "전체" ? ` ${cnt(x)}` : ` ${info.length}`}</button>)}
        <span className="muted">상 = 직원 10명↑ 또는 평균 5,000만↑ · 중 = 직원 4~9명 또는 2,200만~5,000만 · 하 = 그 아래</span>
      </div>
      <div className="org-cards" style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
        <div style={{ ...card, border: "2px solid #16a34a", background: "#f0fdf4" }}>
          <div style={{ fontWeight: 700 }}>⭐ 우리 회사 <b style={{ color: GRADE_C.하 }}>하</b></div>
          <div>1인 · 영상·SNS</div>
          <div className="muted">장애인기업 확인서 진행 중</div>
          <div className="muted">같은 체급(하) {cnt("하")}곳과 경쟁</div>
        </div>
        {list.slice(0, all ? undefined : 24).map(({ firm, g, f, staff, avg, gr, lock, scopes, orgs }) => (
          <div key={firm} onClick={() => sc.setFirm(sc.firm === firm ? "" : firm)} title="누르면 위 표가 이 업체 계약만 보여요"
            style={{ ...card, border: sc.firm === firm ? "2px solid #0f172a" : "1px solid #d1d5db", cursor: "pointer" }}>
            <div style={{ fontWeight: 700, ...ell }}><b style={{ color: GRADE_C[gr] }}>{gr}</b> {lock ? "🔒" : ""}{firm.replace(/주식회사|\(주\)/g, "").trim() || firm}{g.n === 1 ? <small style={{ color: "#16a34a", marginLeft: 4 }}>신규</small> : null}</div>
            <div><b style={{ fontSize: 14 }}>{won(g.sum)}원</b> <span className="muted">{g.n}건</span></div>
            <div className="muted" style={ell}>평균 {won(avg)} · {scopes[0]}</div>
            <div className="muted" style={ell}>{orgs.join(", ")}</div>
            <div style={{ ...ell, color: "#475569" }}>👥 {staff ? `${staff}명${f.staff ? "" : "(국민연금)"}` : "직원 ?"}{f.gear ? ` · ${f.gear}` : ""}
              <span onClick={(e) => { e.stopPropagation(); edit(firm, f); }} title="직원 수·장비 적기" style={{ marginLeft: 4, color: "#94a3b8" }}>✎</span></div>
          </div>
        ))}
        {list.length > 24 ? <button type="button" onClick={() => setAll(!all)} style={{ width: 170 }}>{all ? "▲ 상위 24곳만" : `▼ 나머지 ${list.length - 24}곳 더 보기`}</button> : null}
      </div>
    </div>
  );
}
