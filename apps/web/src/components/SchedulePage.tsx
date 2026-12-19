// 📅 일정 달력 (저장·폴더 연동은 apps/api/app/schedule.py)
import { useEffect, useState } from "react";
import { SalesPanel } from "./SalesPanel";
import { BidTable, Rivals } from "./BidTable";
import { CaseTemplates, type CaseTemplate } from "./ProjectDashboard";

type Item = {
  id: string; title: string; lane: string; date: string; status: string; memo?: string; folder?: string;
  tpl?: CaseTemplate;  // 🧩 제작템플릿 제작사례면 그 템플릿 (catalog.json)
  posted?: Record<string, string>; credits?: string; link?: string; views?: string; video?: string; deadline?: boolean; repeat?: boolean; done?: string[]; auto?: boolean; src?: string; fit?: string; card?: string;
};
export type Sum = { facts: string[][]; tasks: string[]; verdict: { level: string; why: string[]; need?: string[] }; files: { name: string; url: string }[]; past: string[]; link: string; note: string };
const LEVEL: Record<string, string> = { "지금 가능": "#16a34a", "장애인기업 후": "#2563eb", "견적 경쟁": "#ca8a04", "경쟁입찰": "#dc2626", "막힘": "#dc2626", "참고": "#64748b", "확인": "#64748b" };
const LANES: Record<string, string> = { "콘텐츠": "#2563eb", "영업·상인회": "#16a34a", "공공·나라장터": "#111827", "하청": "#64748b", "행정": "#ca8a04" };
const STATUS: Record<string, string> = { "계획": "○", "제작 중": "◐", "승인 대기": "⏳", "수정 요청": "⚠", "승인": "✓", "완료": "●" };
// 🎬 콘텐츠(부산아입니꺼·마음서재 공통) 상태는 4단계로만 보여 줌 (2026-12-11 대표). 저장 값은 그대로(계획·제작 중·승인 대기·완료 등).
const STAGE: Record<string, string> = { "계획": "📝 제작 전", "제작 중": "🎨 제작 중", "수정 요청": "🎨 제작 중", "승인 대기": "🎬 완성 · 승인 대기", "승인": "⏰ 예약됨", "완료": "✅ 발행됨" };
const STAGE_SET: [string, string][] = [["계획", "📝 제작 전"], ["제작 중", "🎨 제작 중"], ["승인 대기", "🎬 완성 · 승인 대기"], ["승인", "⏰ 예약됨"], ["완료", "✅ 발행됨"]];
// 📱 폰 달력: 콘텐츠 상태별 왼쪽 띠 색 (제작 전 회색 · 제작 중 주황 · 승인 대기 빨강 · 예약됨 파랑 · 발행 초록)
const ST_KEY: Record<string, string> = { "계획": "plan", "제작 중": "make", "수정 요청": "make", "승인 대기": "wait", "승인": "book", "완료": "done" };
const stKey = (it: Item) => (it.lane === "콘텐츠" ? ST_KEY[it.status] ?? "plan" : undefined);
const mark = (it: { lane: string; status: string }) => (it.lane === "콘텐츠" ? (STAGE[it.status] ?? "📝 제작 전").split(" ")[0] : STATUS[it.status]);
const pad = (n: number) => String(n).padStart(2, "0");
const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const days = (a: string, b: string) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);

async function api(path: string, method = "GET", body?: unknown) {
  const res = await fetch(`/api/schedule${path}`, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (res.status === 404 && !path) throw new Error("API 서버가 예전 코드로 실행 중이에요. 쇼츠오토를 다시 켜 주세요.");
  if (!res.ok) throw new Error(data.detail || `요청 실패 (${res.status})`);
  return data;
}

export function SchedulePage() {
  const today = iso(new Date());
  const [items, setItems] = useState<Item[]>([]);
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [lanes, setLanes] = useState<string[]>(Object.keys(LANES));
  const [sel, setSel] = useState<{ item: Item; day: string } | null>(null);
  const [error, setError] = useState("");
  // 공공 공고·계약 칩은 달력 아래 카드로 세부정보 표시
  const [info, setInfo] = useState<Item | null>(null);
  const isGg = (it: Item) => it.lane === "공공·나라장터" && !!it.auto;
  // 🎯 영업 대상 화면: null = 달력, "" = 목록, 부서명 = 그 카드로
  const [sales, setSales] = useState<string | null>(null);
  const toSales = () => setTimeout(() => document.querySelector(".sales-grid")?.scrollIntoView({ behavior: "smooth" }), 50);
  const pick = (it: Item, day: string) => {
    if (it.id.startsWith("sales:")) { setSales(it.card ?? ""); return toSales(); }
    if (!isGg(it)) return setSel({ item: it, day });
    setInfo(it); setTimeout(() => document.getElementById("sch-info")?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 0);
  };
  // 왼쪽 패널 접기: 달력을 넓게 (기기마다 기억)
  const [wide, setWideRaw] = useState(() => localStorage.getItem("sch_wide") === "1");
  const setWide = (v: boolean) => { setWideRaw(v); localStorage.setItem("sch_wide", v ? "1" : "0"); };
  const [extra, setExtra] = useState<Item[]>([]);  // 영업 달력에만 있던 전수조사 계약을 이 달력에 합침
  const load = () => {
    void fetch("/api/sales/board").then((r) => r.json()).then((d: { events: { id: string; src: string; date: string; title: string; dept: string; firm?: string; amount: number }[] }) =>
      setExtra(d.events.filter((e) => e.src === "전수조사").map((e) => ({ id: e.id, title: `[계약] ${e.title}`, lane: "공공·나라장터", date: e.date, status: "완료", auto: true, memo: `${e.dept} · ${e.firm ?? ""} · ${e.amount.toLocaleString()}원 (전수조사)` })))).catch(() => undefined);
    return api("").then(setItems).catch((e) => setError(e.message));
  };
  const [memoDay, setMemoDay] = useState(today);
  const [dayList, setDayList] = useState<string | null>(null);  // 📱 폰: 날짜 누르면 그날 목록
  useEffect(() => { void load(); }, []);
  // 공공 공고 자동 수집 상태 (6시간마다 서버가 수집, 버튼으로 즉시)
  const [gg, setGg] = useState<{ updated?: string; status?: Record<string, string>; busy?: boolean }>({});
  useEffect(() => { api("/gonggo").then(setGg).catch(() => undefined); }, []);
  const refreshGg = async () => { setGg((v) => ({ ...v, busy: true })); try { setGg(await api("/gonggo/refresh", "POST")); await load(); } catch (e) { setError((e as Error).message); setGg((v) => ({ ...v, busy: false })); } };

  // 반복 일정은 시작일 이후 같은 요일마다, 그날 완료했으면 '완료'
  const on = (day: string) => [...items, ...extra].filter((it) => lanes.includes(it.lane) &&
    (it.repeat ? days(it.date, day) >= 0 && days(it.date, day) % 7 === 0 : it.date === day))
    .map((it) => (it.repeat ? { ...it, status: it.done?.includes(day) ? "완료" : "계획" } : it));
  const urgent = (it: Item, day: string) => it.deadline && it.status !== "완료" && days(today, day) >= 0 && days(today, day) <= 3;

  const start = new Date(month); start.setDate(1 - month.getDay());
  const cells = Array.from({ length: 42 }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d; });
  const save = async (it: Item) => {
    // 폴더에서 읽은 콘텐츠는 직접 입력한 칸만 저장 (제목·날짜는 기획.md를 따름)
    const body = it.auto ? { status: it.status, memo: it.memo, link: it.link, views: it.views, deadline: it.deadline } : it;
    try { await api(`/${encodeURIComponent(it.id || "new")}`, "PUT", body); setSel(null); await load(); } catch (e) { setError((e as Error).message); }
  };

  return (
    <main className={`app-shell${wide ? " sch-wide" : ""}`}>
      <aside className="sidebar">
        <div className="brand-block"><span className="brand-mark" aria-hidden="true" /><span><strong>Shorts Auto</strong><small>일정 달력</small></span>
          <button type="button" className="sch-toggle" title="왼쪽 패널 접기" onClick={() => setWide(true)}>«</button></div>
        <button type="button" className="secondary-button" onClick={() => { window.location.hash = "#/"; }}>🎬 쇼츠 프로젝트</button>
        <button type="button" className="secondary-button" onClick={() => { window.location.hash = "#blog"; }}>📝 블로그 자동화</button>
        <DayMemo day={memoDay} items={items} onSaved={load} />
        <Channels />
        <p className="muted" style={{ margin: "8px 0 0" }}>갈래 필터</p>
        {Object.entries(LANES).map(([l, c]) => (
          <label key={l} style={{ display: "flex", gap: 6, alignItems: "center", color: c, fontWeight: 700 }}>
            <input type="checkbox" checked={lanes.includes(l)} onChange={() => setLanes((v) => (v.includes(l) ? v.filter((x) => x !== l) : [...v, l]))} />{l}
          </label>
        ))}
        <p className="muted">콘텐츠: {STAGE_SET.map(([, m]) => m).join(" → ")}</p>
        <p className="muted">기타: {Object.entries(STATUS).map(([s, m]) => `${m} ${s}`).join("  ")}</p>
        <p className="muted" style={{ margin: "8px 0 0", color: LANES["공공·나라장터"] }}>🏛 공공 공고 수집 {gg.updated ? `(${gg.updated})` : ""}</p>
        {Object.entries(gg.status ?? {}).map(([k, v]) => <small key={k} className="muted">{k}: {v}</small>)}
        <small className="muted">♿ = 장애인기업 등록 후 1인 견적 가능 (2,200만~5,500만). 5,500만 초과·지역제한은 숨김</small>
        <button type="button" className="secondary-button" disabled={gg.busy} onClick={() => void refreshGg()}>{gg.busy ? "받는 중…" : "공고 지금 받기"}</button>
        <Wins items={items} onSaved={load} />  {/* 오른쪽 오늘 할 일 칸을 빼고(2026-12-11 대표) 수주·할 일만 왼쪽 메뉴로 */}
      </aside>

      <section className="content sch">
        {error ? <p className="status-banner status-banner--warning" onClick={() => setError("")}>{error}</p> : null}
        <SalesPanel key={sales ?? ""} focus={sales || undefined} ym={`${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}`} onYm={(v) => setMonth(new Date(+v.slice(0, 4), +v.slice(5) - 1, 1))}>
        <Fold title="🧩 템플릿" sub="숏·롱_분류_번호 · 요약·규격 · 이름 누르면 오른쪽에 제작사례 영상 · 자동 틀은 바로 새 프로젝트">
          <CaseTemplates list={items.flatMap((x) => (x.tpl ? [x.tpl] : []))} onShow={(t) => { const it = items.find((x) => x.id === "content:" + t.folder); if (it) setSel({ item: it, day: it.date }); else setError(`${t.code} 제작사례 영상을 달력에서 못 찾았어요 (${t.folder})`); }} /></Fold>
        <div style={{ marginTop: 6 }}><Fold title="📋 공고·계약 표" sub="열 눌러 정렬 · 검색 · 금액 필터 · 엑셀 받기 · 진행상태·메모"><BidTable /></Fold></div>
        <div style={{ marginTop: 6 }}><Fold title="🥊 경쟁사" sub="최근 2년 낙찰기업 · 수주액 순 · 🔒 같은 부서 2년 연속 · 누르면 표가 그 업체 계약만"><Rivals /></Fold></div>
        <div className="sch-row"><div className="sch-main" id="sales">
        <header className="sch-head">
          {wide ? <button type="button" className="sch-toggle" title="왼쪽 패널 펼치기" onClick={() => setWide(false)}>☰</button> : null}
          <button type="button" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}>‹</button>
          <h1>{month.getFullYear()}년 {month.getMonth() + 1}월</h1>
          <button type="button" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}>›</button>
          <button type="button" className="primary-button" style={{ width: "auto", marginLeft: "auto" }}
            onClick={() => setSel({ item: { id: "", title: "", lane: "영업·상인회", date: today, status: "계획" }, day: today })}>＋ 일정 추가</button>
        </header>
        <div className="sch-grid">
          {["일", "월", "화", "수", "목", "금", "토"].map((w, i) => <div key={w} className={`sch-dow d${i}`}>{w}</div>)}
          {cells.map((d) => {
            const day = iso(d), list = on(day);
            return (
              <div key={day} onDoubleClick={() => setSel({ item: { id: "", title: "", lane: "영업·상인회", date: day, status: "계획" }, day })} className={`sch-cell${d.getMonth() !== month.getMonth() ? " out" : ""}${list.some((it) => urgent(it, day)) ? " urgent" : ""}`}
                onClick={() => { setMemoDay(day); if (matchMedia("(max-width: 760px)").matches) setDayList(day); }} style={day === memoDay ? { outline: "2px solid #0e7490", outlineOffset: -2 } : undefined}>
                <span className={`sch-num d${d.getDay()}${day === today ? " today" : ""}`}>{d.getDate()}{items.some((x) => x.id === "memo:" + day && x.memo) ? " 📝" : ""}</span>
                {list.map((it) => (
                  <button key={it.id} type="button" className={`sch-chip${Object.keys(it.posted ?? {}).length ? " posted" : ""}${it.auto ? "" : " mine"}`} style={chipStyle(it)} data-st={stKey(it)} title={`${it.lane} · ${it.status}`}
                    onClick={(e) => { e.stopPropagation(); pick(it, day); }}><ChipText it={it} /><PlatLogos it={it} /></button>
                ))}
              </div>
            );
          })}
        </div>
        {dayList ? <div className="sch-sheet-bg" onClick={() => setDayList(null)}>
          <div className="sch-sheet" onClick={(e) => e.stopPropagation()}>
            <header><b>{+dayList.slice(5, 7)}월 {+dayList.slice(8)}일</b><button type="button" onClick={() => setDayList(null)}>✕</button></header>
            {on(dayList).map((it) => (
              <button key={it.id} type="button" className="sch-chip" style={chipStyle(it)} data-st={stKey(it)} onClick={() => { setDayList(null); pick(it, dayList); }}>
                {it.lane === "콘텐츠" ? <span className="sch-stage">{STAGE[it.status] ?? "📝 제작 전"}</span> : <small>{it.lane} · {it.status}</small>}
                <div><ChannelTag it={it} size={11} />{bareTitle(it)}{it.credits !== undefined ? <b style={{ color: "#dc2626", marginLeft: 4 }}>{it.credits}크레딧</b> : null}<PlatLogos it={it} /></div>
              </button>))}
            {on(dayList).length ? null : <small className="muted">이날 일정은 없어요</small>}
            <button type="button" className="primary-button" onClick={() => { setSel({ item: { id: "", title: "", lane: "영업·상인회", date: dayList, status: "계획" }, day: dayList }); setDayList(null); }}>＋ 이날 일정 추가</button>
          </div>
        </div> : null}
        {info ? <GgInfo it={items.find((x) => x.id === info.id) ?? info} onEdit={(it) => setSel({ item: it, day: it.date })} onClose={() => setInfo(null)} /> : null}
        </div>
        </div>
        </SalesPanel>
      </section>
      {sel ? <Detail key={sel.item.id + sel.day} {...sel} onSave={save} onClose={() => setSel(null)}
        onDelete={async (id) => { await api(`/${encodeURIComponent(id)}`, "DELETE"); setSel(null); await load(); }}
        onOpen={(folder) => void api("/open", "POST", { folder }).catch((e) => setError(e.message))}
        original={items.find((x) => x.id === sel.item.id)} /> : null}
    </main>
  );
}

function GgInfo({ it, onEdit, onClose }: { it: Item; onEdit: (it: Item) => void; onClose: () => void }) {
  const kind = it.title.startsWith("[계약]") ? "계약일" : it.title.startsWith("[예정]") ? "발주 예정월" : it.deadline ? "마감·개찰일" : "게시일";
  const c = LANES["공공·나라장터"];
  const [sum, setSum] = useState<Sum | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  useEffect(() => { setSum(null); setErr(""); }, [it.id]);
  const open = async () => {
    setBusy(true); setErr("");
    try { setSum(await api(`/gonggo/summary?id=${encodeURIComponent(it.id)}`)); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return (
    <div id="sch-info" style={{ marginTop: 12, padding: 16, border: `1px solid ${c}55`, borderLeft: `4px solid ${c}`, borderRadius: 8, background: "#fff" }}>
      <div style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
        <div style={{ flex: 1 }}>
          <small style={{ color: c, fontWeight: 700 }}>{it.src ?? "공공"} · {kind} {it.date} · {it.status}{it.fit ? ` · ${it.fit}` : ""}</small>
          <h2 style={{ margin: "4px 0 8px", fontSize: 18 }}>{it.title}</h2>
        </div>
        <button type="button" onClick={onClose}>✕</button>
      </div>
      {(it.memo ?? "").split("\n").map((l, i) => <p key={i} style={{ margin: "2px 0" }}>{l}</p>)}
      <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
        {it.link ? <button type="button" className="primary-button" style={{ width: "auto" }} disabled={busy} onClick={() => void open()}>{busy ? "원문 읽는 중…" : sum ? "요약 다시 읽기" : "원문 요약 보기"}</button> : null}
        <button type="button" className="secondary-button" style={{ width: "auto" }} onClick={() => onEdit(it)}>상태·메모 바꾸기</button>
      </div>
      {err ? <p style={{ color: "#dc2626" }}>{err}</p> : null}
      {sum ? <GgSum s={sum} /> : null}
    </div>
  );
}

export function GgSum({ s }: { s: Sum }) {
  const v = s.verdict, lc = LEVEL[v.level] ?? "#64748b", h = { margin: "12px 0 4px", fontSize: 14 };
  return (
    <div style={{ marginTop: 12, paddingTop: 12, borderTop: "1px dashed #cbd5e1" }}>
      {s.note ? <p className="muted">{s.note}</p> : null}
      {v.level === "참고" && !s.tasks.length ? <p className="muted" style={{ margin: "0 0 6px" }}>계약 공개 자료에는 계약명·부서·업체·금액·계약방법만 나와요. 무슨 일을 했는지는 아래 "지난 낙찰·비슷한 계약"(같은 부서·업체의 이전 건)을 참고하거나 담당 부서에 물어봐야 해요.</p> : null}
      <p style={{ margin: 0 }}><b style={{ background: lc, color: "#fff", borderRadius: 4, padding: "2px 8px" }}>{v.level}</b> {v.why.join(" · ")}</p>
      {v.need?.length ? <p style={{ margin: "4px 0" }}>준비할 것: {v.need.join(", ")}</p> : null}
      {s.facts.length ? <table style={{ marginTop: 8, borderCollapse: "collapse" }}><tbody>
        {s.facts.map(([k, x]) => <tr key={k}><th style={{ textAlign: "left", paddingRight: 12, color: "#64748b", fontWeight: 600 }}>{k}</th><td>{x}</td></tr>)}
      </tbody></table> : null}
      {s.tasks.length ? <><h3 style={h}>과업</h3><ul style={{ margin: 0 }}>{s.tasks.map((t, i) => <li key={i}>{t}</li>)}</ul></> : null}
      {s.files.length ? <><h3 style={h}>첨부</h3>{s.files.map((f) => <div key={f.url}><a href={f.url} target="_blank" rel="noreferrer">{f.name}</a></div>)}</> : null}
      {s.past.length ? <><h3 style={h}>지난 낙찰·비슷한 계약</h3><ul style={{ margin: 0 }}>{s.past.map((p, i) => <li key={i}>{p}</li>)}</ul></> : null}
      {s.link ? <p style={{ marginTop: 12 }}><a href={s.link} target="_blank" rel="noreferrer">원문 전체 새 창으로 보기 ↗</a></p> : null}
    </div>
  );
}

function chipStyle(it: Item) {
  const c = LANES[it.lane] ?? "#64748b", done = it.status === "완료";
  const d = new Date(), today = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const past = it.lane === "공공·나라장터" && it.date < today && (!!it.deadline || it.title.includes("[계약]"));  // 마감 지난 공고·지난 계약은 흐리게 → 살아있는 공고만 눈에 띄게
  return { opacity: past ? 0.4 : 1, background: done ? `${c}33` : `${c}1a`, color: c, borderColor: it.status === "수정 요청" ? "#f97316" : `${c}55`, borderWidth: it.status === "수정 요청" ? 2 : 1 };
}

function Detail({ item, day, original, onSave, onClose, onDelete, onOpen }: {
  item: Item; day: string; original?: Item; onSave: (it: Item) => void; onClose: () => void; onDelete: (id: string) => void; onOpen: (folder: string) => void;
}) {
  const [f, setF] = useState<Item>(original ?? item);
  const set = (p: Partial<Item>) => setF((v) => ({ ...v, ...p }));
  const doneToday = f.done?.includes(day);
  const [big, setBig] = useState<number | null>(null); // 크게 보기: 보던 위치(초)에서 이어서
  const src = f.video ? `/api/schedule/video?path=${encodeURIComponent(f.video)}` : "";
  return (
    <aside className="sch-detail">
      <header><strong>{f.id ? "일정 상세" : "새 일정"}</strong><button type="button" onClick={onClose}>✕</button></header>
      {f.video && big === null ? <>
        <video src={src} controls playsInline style={{ width: "100%", maxHeight: "50vh", background: "#000", borderRadius: 8 }} />
        <button type="button" className="secondary-button" onClick={(e) => setBig((e.currentTarget.previousElementSibling as HTMLVideoElement).currentTime)}>⛶ 크게 보기</button>
      </> : null}
      {big !== null ? (
        <div className="sch-big" onClick={() => setBig(null)}>
          <video src={src} controls playsInline onClick={(e) => e.stopPropagation()} onLoadedMetadata={(e) => { const v = e.currentTarget; v.currentTime = big; v.muted = false; v.volume = 1; void v.play().catch(() => undefined); }} />
          <button type="button" onClick={() => setBig(null)}>✕ 닫기</button>
        </div>
      ) : null}
      {f.auto && f.folder ? <Progress folder={f.folder} /> : null}
      {f.auto && f.video ? <Publish id={f.id} title={f.title} /> : null}
      {channelOf(f) ? <div style={{ display: "flex", alignItems: "center", gap: 4 }}><ChannelTag it={f} size={13} /><input style={{ flex: 1 }} value={f.title} placeholder="제목" disabled={f.auto} onChange={(e) => set({ title: e.target.value })} /></div>
        : <input value={f.title} placeholder="제목" disabled={f.auto} onChange={(e) => set({ title: e.target.value })} />}
      <div style={{ display: "flex", gap: 6 }}>
        <select value={f.lane} disabled={f.auto} onChange={(e) => set({ lane: e.target.value })}>{Object.keys(LANES).map((l) => <option key={l}>{l}</option>)}</select>
        <input type="date" value={f.date} disabled={f.auto} onChange={(e) => set({ date: e.target.value })} />
      </div>
      <div style={{ display: "flex", gap: 12 }}>
        <label><input type="checkbox" checked={!!f.deadline} onChange={(e) => set({ deadline: e.target.checked })} /> 마감 일정</label>
        <label><input type="checkbox" checked={!!f.repeat} disabled={f.auto} onChange={(e) => set({ repeat: e.target.checked })} /> 매주 반복</label>
      </div>
      {f.repeat ? (
        <button type="button" className="secondary-button" onClick={() => set({ done: doneToday ? f.done!.filter((d) => d !== day) : [...(f.done ?? []), day] })}>
          {doneToday ? `● ${day} 완료됨 (취소)` : `○ ${day} 완료로 표시`}</button>
      ) : (
        <div className="sch-status">{(f.lane === "콘텐츠" ? STAGE_SET : Object.entries(STATUS).map(([s, m]) => [s, `${m} ${s}`] as [string, string])).map(([s, label]) => (
          <button key={s} type="button" className={(f.lane === "콘텐츠" ? STAGE[f.status] === label : f.status === s) ? "on" : ""} onClick={() => set({ status: s })}>{label}</button>))}</div>
      )}
      <textarea rows={5} value={f.memo ?? ""} placeholder="메모 · 수정 사항" onChange={(e) => set({ memo: e.target.value })} />
      <input value={f.folder ?? ""} placeholder="결과물 폴더 (예: 운영\2026-12\1주차)" disabled={f.auto} onChange={(e) => set({ folder: e.target.value })} />
      {f.folder ? <button type="button" className="secondary-button" onClick={() => onOpen(f.folder!)}>📂 결과물 폴더 열기 (서버 PC)</button> : null}
      <input value={f.link ?? ""} placeholder="게시 링크" onChange={(e) => set({ link: e.target.value })} />
      {f.link ? <a href={f.link} target="_blank" rel="noreferrer">게시물 열기 ↗</a> : null}
      <input value={f.views ?? ""} placeholder="조회수 · 반응 (직접 입력)" onChange={(e) => set({ views: e.target.value })} />
      <button type="button" className="primary-button" disabled={!f.title.trim()} onClick={() => onSave(f)}>저장</button>
      {f.id && !f.auto ? <button type="button" className="secondary-button" onClick={() => confirm("이 일정을 지울까요?") && onDelete(f.id)}>삭제</button> : null}
    </aside>
  );
}

// 📊 제작 과정: 3초마다 서버 PC의 쇼츠오토 프로젝트를 읽어 단계·%·씬별 사진을 보여 줌
type Prog = { project: string; steps: { name: string; done: number; total: number }[]; pct: number; now?: string; scenes: { n: number; img: string; voice: boolean; video: boolean }[] };
function Progress({ folder }: { folder: string }) {
  const [p, setP] = useState<Prog | null>(null);
  useEffect(() => {
    const get = () => api(`/progress?folder=${encodeURIComponent(folder)}`).then(setP).catch(() => undefined);
    void get(); const t = setInterval(get, 3000); return () => clearInterval(t);
  }, [folder]);
  if (!p?.project) return null;
  return (
    <div style={{ border: "1px solid #e2e8f0", borderRadius: 8, padding: 10 }}>
      <div style={{ display: "flex", justifyContent: "space-between" }}><b>🎬 제작 과정</b><b>{p.pct}%</b></div>
      <div style={{ height: 6, background: "#e2e8f0", borderRadius: 3, margin: "6px 0" }}><div style={{ width: `${p.pct}%`, height: "100%", background: "#2563eb", borderRadius: 3, transition: "width .5s" }} /></div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "2px 10px", fontSize: 13 }}>
        {p.steps.map((s) => <span key={s.name} style={{ color: s.done >= s.total ? "#16a34a" : s.done ? "#2563eb" : "#94a3b8" }}>
          {s.done >= s.total ? "✓" : s.done ? "◐" : "○"} {s.name}{s.total > 1 && s.done < s.total ? ` ${s.name === "합치기" ? s.done + "%" : s.done + "/" + s.total}` : ""}</span>)}
      </div>
      {p.now ? <small style={{ color: "#2563eb" }}>지금: {p.now}</small> : null}
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.min(p.scenes.length, 5) || 1}, 1fr)`, gap: 4, marginTop: 6 }}>
        {p.scenes.map((c) => <div key={c.n} style={{ position: "relative", aspectRatio: "9/16", background: "#f1f5f9", borderRadius: 4, overflow: "hidden" }}>
          {c.img ? <img src={c.img} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : null}
          <small style={{ position: "absolute", left: 2, top: 0, color: "#fff", textShadow: "0 0 3px #000" }}>{c.n}{c.voice ? " 🔊" : ""}{c.video ? " 🎞" : ""}</small>
        </div>)}
      </div>
    </div>
  );
}

// 🚀 승인하고 발행: 고른 채널(유튜브·페북·인스타)에 완성 영상 + 제목·설명 + 첫 댓글을 올림 (서버 PC가 실행, 결과 링크는 여기와 '게시 링크'에)
type Cmd = { action: string; memo?: string; status: string; message: string; at: string };
type Target = { key: string; name: string };
const MAIN = ["yt:liveinbusan", "fb:615331588487172", "ig:615331588487172"];
const MAUM = ["yt:bethesuccess", "fb:209553109235274"];  // 마음서재 콘텐츠: 유튜브 마음서재 + 페북 부산웨딩&파티(팔로워 3천, 2026-12-11부터 2주 반응 테스트)
function Publish({ id, title }: { id: string; title: string }) {
  const [ts, setTs] = useState<Target[]>([]), [to, setTo] = useState<string[]>(() => (/마음서재/.test(id + title) ? MAUM : MAIN)), [t, setT] = useState(title), [desc, setDesc] = useState(""),
    [comment, setComment] = useState(""), [privacy, setPrivacy] = useState("public"), [rows, setRows] = useState<Cmd[]>([]), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  const get = () => api(`/commands?id=${encodeURIComponent(id)}`).then((r: Cmd[]) => setRows(r.filter((x) => x.action === "publish"))).catch(() => undefined);
  useEffect(() => { void api("/publish/targets").then(setTs).catch(() => undefined); void get(); const i = setInterval(get, 5000); return () => clearInterval(i); }, [id]);
  const running = rows.some((r) => r.status === "대기" || r.status === "받음");
  const go = async () => {
    const names = ts.filter((x) => to.includes(x.key)).map((x) => x.name);
    if (!confirm(`이 영상을 올릴까요? (되돌리려면 각 채널에서 직접 지워야 해요)\n\n${names.join("\n")}${to.some((k) => k.startsWith("yt:")) ? `\n\n유튜브 공개 범위: ${PRIV[privacy]}` : ""}`)) return;
    setBusy(true); setErr("");
    try { await api("/command", "POST", { id, action: "publish", publish: { to, title: t, desc, comment, privacy } }); await get(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const last = rows[0];
  return (
    <div style={{ border: "2px solid #16a34a", borderRadius: 8, padding: 10, display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 6, minWidth: 0 }}>
      <b>🚀 승인하고 발행</b>
      <div style={{ display: "grid", gap: 3, fontSize: 13 }}>
        {ts.map((x) => <label key={x.key} style={{ display: "flex", alignItems: "flex-start", gap: 4, overflowWrap: "anywhere" }}><input type="checkbox" checked={to.includes(x.key)} onChange={(e) => setTo(e.target.checked ? [...to, x.key] : to.filter((k) => k !== x.key))} /> {x.name}</label>)}
        {!ts.length ? <small style={{ color: "#94a3b8" }}>연결된 채널을 불러오는 중…</small> : null}
      </div>
      <input value={t} placeholder="제목" onChange={(e) => setT(e.target.value)} />
      <textarea rows={3} value={desc} placeholder="설명 (유튜브 설명 · 페북/인스타 본문)" onChange={(e) => setDesc(e.target.value)} />
      <input value={comment} placeholder="첫 댓글 (비우면 안 달아요)" onChange={(e) => setComment(e.target.value)} />
      {to.some((k) => k.startsWith("yt:")) ? <select value={privacy} onChange={(e) => setPrivacy(e.target.value)}>{Object.entries(PRIV).map(([k, v]) => <option key={k} value={k}>유튜브 {v}</option>)}</select> : null}
      <button type="button" className="primary-button" disabled={busy || running || !to.length || !t.trim()} onClick={() => void go()}>{running ? "⏳ 올리는 중… (몇 분 걸려요)" : "🚀 승인하고 발행"}</button>
      {err ? <small style={{ color: "#dc2626" }}>{err}</small> : null}
      {last && !running ? <div style={{ fontSize: 12, color: last.status === "완료" ? "#16a34a" : "#dc2626", whiteSpace: "pre-wrap", wordBreak: "break-all" }}>
        {last.at} {last.status}{"\n"}{last.message.split("\n").map((l, i) => { const m = l.match(/^(.*?): (https?:\/\/\S+)$/); return <span key={i}>{m ? <>{m[1]}: <a href={m[2]} target="_blank" rel="noreferrer">{m[2]}</a></> : l}{"\n"}</span>; })}
      </div> : null}
    </div>
  );
}
const PRIV: Record<string, string> = { public: "공개", unlisted: "일부공개(링크만)", private: "비공개" };

// 칩 글자: 휴대폰에서는 상태 기호·[계약]·"제안 적기 ·" 같은 머리말을 숨기고 제목만 (CSS .sch-ico)
// 콘텐츠 칩 뒤 유튜브·페북·인스타 로고: 올리기 전 회색 → 그 플랫폼에 올리면 원색 (it.posted = {yt, fb, ig: 링크})
const PLATS: [string, string, string][] = [["yt", "#ff0000", "M10 15l5.2-3L10 9v6zm11.6-7.8c.3 1 .4 2.4.4 4.8s-.1 3.8-.4 4.8c-.2.8-.9 1.4-1.7 1.6-1.5.4-7.9.4-7.9.4s-6.4 0-7.9-.4c-.8-.2-1.5-.8-1.7-1.6C2.1 15.8 2 14.4 2 12s.1-3.8.4-4.8c.2-.8.9-1.4 1.7-1.6C5.6 5.2 12 5.2 12 5.2s6.4 0 7.9.4c.8.2 1.5.8 1.7 1.6z"],
  ["fb", "#1877f2", "M22 12a10 10 0 1 0-11.6 9.9v-7H7.9V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.5h-1.3c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12z"],
  ["ig", "#e1306c", "M12 7.4a4.6 4.6 0 1 0 0 9.2 4.6 4.6 0 0 0 0-9.2zm0 7.6a3 3 0 1 1 0-6 3 3 0 0 1 0 6zm5.9-7.8a1.1 1.1 0 1 1-2.2 0 1.1 1.1 0 0 1 2.2 0zM21.9 8c-.1-1.6-.4-3-1.6-4.2S17.6 2.2 16 2.1C14.3 2 9.7 2 8 2.1 6.4 2.2 5 2.5 3.8 3.7S2.2 6.4 2.1 8C2 9.7 2 14.3 2.1 16c.1 1.6.4 3 1.6 4.2s2.6 1.5 4.2 1.6c1.7.1 6.3.1 8 0 1.6-.1 3-.4 4.2-1.6s1.5-2.6 1.6-4.2c.1-1.7.1-6.3 0-8zM19.7 18a3 3 0 0 1-1.7 1.7c-1.2.5-4 .4-6 .4s-4.8.1-6-.4A3 3 0 0 1 4.3 18c-.5-1.2-.4-4-.4-6s-.1-4.8.4-6A3 3 0 0 1 6 4.3c1.2-.5 4-.4 6-.4s4.8-.1 6 .4A3 3 0 0 1 19.7 6c.5 1.2.4 4 .4 6s.1 4.8-.4 6z"]];
function PlatLogos({ it }: { it: Item }) {
  if (!it.id.startsWith("content:")) return null;
  return <span style={{ display: "inline-flex", gap: 2, marginLeft: 3, verticalAlign: "middle" }}>
    {PLATS.map(([k, c, d]) => <svg key={k} viewBox="0 0 24 24" width="11" height="11" fill={it.posted?.[k] ? c : "#cbd5e1"} aria-label={k}><path d={d} /></svg>)}
  </span>;
}

// 📺 콘텐츠 채널 배지 (제목 앞, 색 바탕): 마음서재 = 보라, 그 밖 = 부산아입니꺼 파랑 (2026-12-11 대표)
const channelOf = (it: Item) => it.id.startsWith("content:") ? (/마음서재/.test(it.id + it.title + (it.folder || "")) ? "마음서재" : "부산아입니꺼") : "";
const CH_COLOR: Record<string, string> = { "마음서재": "#7c3aed", "부산아입니꺼": "#0369a1" };
const ChannelTag = ({ it, size = 10 }: { it: Item; size?: number }) => { const ch = channelOf(it); return ch ? <span className="sch-chtag" style={{ display: "inline-block", background: CH_COLOR[ch], color: "#fff", fontSize: size, fontWeight: 700, lineHeight: 1.45, padding: "0 5px", borderRadius: 4, marginRight: 3, verticalAlign: "middle", whiteSpace: "nowrap" }}>{ch}{postKind(it)}</span> : null; };
// T = 궁금증 텍스트 글 · P = 사진 모음 앨범 · 표시 없음 = 영상·릴스 (2026-12-15 대표)
const postKind = (it: Item) => { const x = it as Item & { text?: boolean; photos?: unknown[] }; return x.text ? " T" : (x.photos?.length ?? 0) > 1 ? " P" : /\/글/.test(it.folder || "") ? " T" : ""; };
const bareTitle = (it: Item) => channelOf(it) ? it.title.replace(/^\[(마음서재|부산아입니꺼)\]\s*/, "") : it.title;  // 배지와 겹치는 [채널] 머리말은 뺌

function ChipText({ it }: { it: Item }) {
  const title = bareTitle(it), pitch = title.startsWith("📞 제안 적기 · "), m = title.match(/^(\[[^\]]+\]\s*)(.*)$/);
  return <>{it.lane === "콘텐츠" ? <span className="sch-st">{mark(it)}</span> : null}{it.credits !== undefined ? <b className="sch-cr" style={{ color: "#dc2626", marginRight: 2 }}>{it.credits}</b> : null}<span className="sch-ico">{mark(it)} {it.fit === "장애인기업 후 가능" ? "♿ " : ""}</span>
    <ChannelTag it={it} />{pitch ? <>📞<span className="sch-ico"> 제안 적기 · </span>{title.slice("📞 제안 적기 · ".length)}</> : m ? <><span className="sch-ico">{m[1]}</span>{m[2]}</> : title}</>;
}

// tkbid '조건·성적'처럼 펼치기/접기 바 (기본은 접힘)
function Fold({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ marginTop: 12 }}>
      <div onClick={() => setOpen(!open)} style={{ display: "flex", gap: 10, alignItems: "center", background: "#1e3a8a", color: "#fff", borderRadius: 8, padding: "6px 12px", cursor: "pointer" }}>
        <button type="button" style={{ background: "transparent", color: "#fff", border: "1px solid #93c5fd", borderRadius: 5, padding: "2px 10px", fontSize: 12, whiteSpace: "nowrap" }}>{open ? "▲ 접기" : "▼ 펼치기"}</button>
        <b style={{ whiteSpace: "nowrap" }}>{title}</b>{sub ? <small className="fold-sub" style={{ color: "#bfdbfe" }}>{sub}</small> : null}
      </div>
      {open ? <div style={{ marginTop: 8 }}>{children}</div> : null}
    </div>
  );
}

// 📝 일별 메모 (tkbid 재고 현황 자리): 달력 날짜를 누르면 그날 메모. 저장은 일정 저장소에 'memo:날짜'
function DayMemo({ day, items, onSaved }: { day: string; items: Item[]; onSaved: () => void }) {
  const cur = items.find((x) => x.id === "memo:" + day)?.memo ?? "";
  const [v, setV] = useState(cur), [busy, setBusy] = useState(false);
  useEffect(() => setV(cur), [day, cur]);
  const save = async () => { setBusy(true); await api(`/${encodeURIComponent("memo:" + day)}`, "PUT", { id: "memo:" + day, title: "메모", lane: "메모", date: day, status: "계획", memo: v }).catch(() => undefined); setBusy(false); onSaved(); };
  return (
    <div style={{ border: "1px solid #99f6e4", background: "#f0fdfa", borderRadius: 8, padding: 8, display: "grid", gap: 6 }}>
      <b style={{ color: "#0f766e" }}>📝 {day.slice(5).replace("-", "/")} 메모 <small className="muted" style={{ fontWeight: 400 }}>(달력 날짜를 누르면 그날)</small></b>
      <textarea rows={4} value={v} onChange={(e) => setV(e.target.value)} placeholder="예: 10시 구청 미팅 · 촬영 장소 답사" />
      <button type="button" className="secondary-button" disabled={busy || v === cur} onClick={() => void save()}>{busy ? "저장 중…" : "저장"}</button>
    </div>
  );
}

// 🏆 수주 정보·할 일 (tkbid 급여 자리): 계약을 따면 여기 카드가 생기고, 할 일을 체크. 저장은 일정 저장소에 'win:…'
const WIN_TODO = ["계약서 작성·날인", "착수계 제출", "기획안·콘티 보고", "촬영", "편집·자막", "검수·수정", "납품", "준공계·대금 청구"];
type Win = Item & { org?: string; amount?: number; period?: string; todos?: { t: string; done: boolean }[] };
function Wins({ items, onSaved }: { items: Item[]; onSaved: () => void }) {
  const wins = items.filter((x) => x.id.startsWith("win:")) as Win[];
  const [form, setForm] = useState<{ title: string; org: string; amount: string; period: string } | null>(null);
  const put = (w: Partial<Win> & { id: string }) => api(`/${encodeURIComponent(w.id)}`, "PUT", w).then(onSaved).catch(() => undefined);
  const add = () => form?.title && void put({ id: "win:" + Date.now().toString(36), title: form.title, org: form.org, amount: +form.amount * 1e4 || 0, period: form.period, lane: "수주", date: iso(new Date()), status: "계획",
    todos: WIN_TODO.map((t) => ({ t, done: false })) }).then(() => setForm(null));
  return (
    <div style={{ border: "1px solid #c4b5fd", background: "#faf5ff", borderRadius: 8, padding: 8, display: "grid", gap: 6 }}>
      <div style={{ display: "flex", alignItems: "center" }}><b style={{ color: "#6d28d9", flex: 1 }}>🏆 수주 · 할 일</b>
        <button type="button" onClick={() => setForm(form ? null : { title: "", org: "", amount: "", period: "" })}>{form ? "닫기" : "＋ 수주 추가"}</button></div>
      {form ? <div style={{ display: "grid", gap: 4 }}>
        {(["title", "org", "amount", "period"] as const).map((k) => <input key={k} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} placeholder={{ title: "사업명", org: "발주 기관·부서", amount: "계약금액 (만원)", period: "용역 기간 (예: 12/15~2/28)" }[k]} />)}
        <button type="button" className="secondary-button" onClick={add}>저장 (기본 할 일 8개가 붙어요)</button></div> : null}
      {!wins.length && !form ? <small className="muted">계약을 따면 ＋ 수주 추가로 넣어요. 표에서 진행상태를 '계약'으로 바꿔도 자동으로 생겨요.</small> : null}
      {wins.map((w) => {
        const td = w.todos ?? WIN_TODO.map((t) => ({ t, done: false })), n = td.filter((x) => x.done).length;
        return (
          <details key={w.id} open={n < td.length} style={{ background: "#fff", border: "1px solid #e9d5ff", borderRadius: 6, padding: "4px 6px" }}>
            <summary style={{ cursor: "pointer", fontWeight: 700 }}>{w.title} <small style={{ color: "#6d28d9" }}>{n}/{td.length}</small></summary>
            <small className="muted">{[w.org, w.amount ? `${Math.round(w.amount / 1e4).toLocaleString()}만원` : "", w.period].filter(Boolean).join(" · ")}</small>
            {td.map((x, i) => <label key={i} style={{ display: "flex", gap: 6, fontSize: 13, textDecoration: x.done ? "line-through" : undefined, color: x.done ? "#94a3b8" : undefined }}>
              <input type="checkbox" checked={x.done} onChange={() => void put({ id: w.id, todos: td.map((y, j) => (j === i ? { ...y, done: !y.done } : y)) })} />{x.t}</label>)}
          </details>
        );
      })}
    </div>
  );
}

// 📊 채널 현황: 서버 PC가 1시간마다 모은 숫자 (어제 대비 증감). 우리 대표 채널은 펼치고, 관리 중인 다른 페이지는 접어 둠
type Ch = { key: string; name: string; platform: string; url: string; main: boolean; connected: boolean; stats: Record<string, number>; diff: Record<string, number> };
function Channels() {
  const [d, setD] = useState<{ updated: string; meta_error: string; channels: Ch[] } | null>(null), [more, setMore] = useState(false);
  useEffect(() => { const f = () => void fetch("/api/channels").then((r) => r.json()).then(setD).catch(() => {}); f(); const t = setInterval(f, 600000); return () => clearInterval(t); }, []);
  const icon: Record<string, [string, string]> = { 유튜브: ["▶", "#dc2626"], 인스타그램: ["◎", "#db2777"], 페이스북: ["f", "#2563eb"] };
  const row = (c: Ch) => (
    <a key={c.key} href={c.url} target="_blank" rel="noreferrer" style={{ display: "block", background: "#fff", borderRadius: 6, padding: "4px 6px", color: "#0f172a", textDecoration: "none" }}>
      <div style={{ fontWeight: 700, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}><span style={{ color: icon[c.platform]?.[1] }}>{icon[c.platform]?.[0]}</span> {c.name}</div>
      {c.connected && c.stats ? <div style={{ display: "flex", flexWrap: "wrap", columnGap: 8, color: "#475569" }}>{Object.entries(c.stats).map(([k, v]) => { const x = c.diff?.[k]; return (
        <span key={k}>{k} <b>{v.toLocaleString()}</b>{x ? <small style={{ color: x > 0 ? "#16a34a" : "#dc2626" }}>{x > 0 ? "▲" : "▼"}{Math.abs(x).toLocaleString()}</small> : null}</span>); })}</div>
        : <div className="muted">연결 필요</div>}
    </a>
  );
  const ch = d?.channels ?? [], others = ch.filter((c) => !c.main);
  return (
    <div style={{ border: "1px solid #c7d2fe", background: "#eef2ff", borderRadius: 8, padding: 8, display: "grid", gap: 5, fontSize: 12 }}>
      <b style={{ fontSize: 13 }}>📊 채널 현황 <small className="muted" style={{ fontWeight: 400 }}>{d?.updated ? d.updated.slice(5).replace("T", " ") + " 기준" : ""}</small></b>
      {d?.meta_error ? <small style={{ color: "#dc2626" }}>페북·인스타 연결 끊김: 토큰을 다시 받아 주세요</small> : null}
      {ch.filter((c) => c.main).map(row)}
      {others.length ? <button type="button" onClick={() => setMore(!more)} style={{ fontSize: 11 }}>{more ? "▲ 접기" : `▼ 관리 중인 다른 페이지 ${others.length}개`}</button> : null}
      {more ? others.map(row) : null}
      {!d ? <span className="muted">불러오는 중…</span> : null}
    </div>
  );
}
