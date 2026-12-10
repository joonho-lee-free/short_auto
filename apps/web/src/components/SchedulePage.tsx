// 📅 일정 달력 (저장·폴더 연동은 apps/api/app/schedule.py)
import { useEffect, useState } from "react";
import { SalesPanel } from "./SalesPanel";
import { BidTable } from "./BidTable";

type Item = {
  id: string; title: string; lane: string; date: string; status: string; memo?: string; folder?: string;
  link?: string; views?: string; video?: string; deadline?: boolean; repeat?: boolean; done?: string[]; auto?: boolean; src?: string; fit?: string; card?: string;
};
export type Sum = { facts: string[][]; tasks: string[]; verdict: { level: string; why: string[]; need?: string[] }; files: { name: string; url: string }[]; past: string[]; link: string; note: string };
const LEVEL: Record<string, string> = { "지금 가능": "#16a34a", "장애인기업 후": "#2563eb", "견적 경쟁": "#ca8a04", "경쟁입찰": "#dc2626", "막힘": "#dc2626", "참고": "#64748b", "확인": "#64748b" };
const LANES: Record<string, string> = { "콘텐츠": "#2563eb", "영업·상인회": "#16a34a", "공공·나라장터": "#7c3aed", "하청": "#64748b", "행정": "#ca8a04" };
const STATUS: Record<string, string> = { "계획": "○", "제작 중": "◐", "승인 대기": "⏳", "수정 요청": "⚠", "승인": "✓", "완료": "●" };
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
  const toSales = () => setTimeout(() => document.getElementById("sales")?.scrollIntoView({ behavior: "smooth" }), 50);
  const pick = (it: Item, day: string) => {
    if (it.id.startsWith("sales:")) { setSales(it.card ?? ""); return toSales(); }
    if (!isGg(it)) return setSel({ item: it, day });
    setInfo(it); setTimeout(() => document.getElementById("sch-info")?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 0);
  };
  // 왼쪽 패널 접기: 달력을 넓게 (기기마다 기억)
  const [wide, setWideRaw] = useState(() => localStorage.getItem("sch_wide") === "1");
  const setWide = (v: boolean) => { setWideRaw(v); localStorage.setItem("sch_wide", v ? "1" : "0"); };
  const load = () => api("").then(setItems).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, []);
  // 공공 공고 자동 수집 상태 (6시간마다 서버가 수집, 버튼으로 즉시)
  const [gg, setGg] = useState<{ updated?: string; status?: Record<string, string>; busy?: boolean }>({});
  useEffect(() => { api("/gonggo").then(setGg).catch(() => undefined); }, []);
  const refreshGg = async () => { setGg((v) => ({ ...v, busy: true })); try { setGg(await api("/gonggo/refresh", "POST")); await load(); } catch (e) { setError((e as Error).message); setGg((v) => ({ ...v, busy: false })); } };

  // 반복 일정은 시작일 이후 같은 요일마다, 그날 완료했으면 '완료'
  const on = (day: string) => items.filter((it) => lanes.includes(it.lane) &&
    (it.repeat ? days(it.date, day) >= 0 && days(it.date, day) % 7 === 0 : it.date === day))
    .map((it) => (it.repeat ? { ...it, status: it.done?.includes(day) ? "완료" : "계획" } : it));
  const urgent = (it: Item, day: string) => it.deadline && it.status !== "완료" && days(today, day) >= 0 && days(today, day) <= 3;
  const week = Array.from({ length: 7 }, (_, i) => { const d = new Date(); d.setDate(d.getDate() - d.getDay() + i); return iso(d); });
  const todo = on(today).filter((it) => it.status !== "완료");
  const due = week.flatMap((d) => on(d).filter((it) => it.deadline && it.status !== "완료"));
  const fixes = items.filter((it) => it.status === "수정 요청");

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
        <button type="button" className="secondary-button" onClick={toSales}>🎯 영업·공공 ↓</button>
        <div className="sch-stats">
          <div><b>{todo.length}</b>오늘 할 일</div><div><b>{due.length}</b>이번 주 마감</div><div className="warn"><b>{fixes.length}</b>수정 요청</div>
        </div>
        {[...todo, ...fixes].map((it) => <button key={"s" + it.id} type="button" className="sch-chip" style={chipStyle(it)} onClick={() => pick(it, it.date)}><ChipText it={it} /></button>)}
        <p className="muted" style={{ margin: "8px 0 0" }}>갈래 필터</p>
        {Object.entries(LANES).map(([l, c]) => (
          <label key={l} style={{ display: "flex", gap: 6, alignItems: "center", color: c, fontWeight: 700 }}>
            <input type="checkbox" checked={lanes.includes(l)} onChange={() => setLanes((v) => (v.includes(l) ? v.filter((x) => x !== l) : [...v, l]))} />{l}
          </label>
        ))}
        <p className="muted">{Object.entries(STATUS).map(([s, m]) => `${m} ${s}`).join("  ")}</p>
        <p className="muted" style={{ margin: "8px 0 0", color: LANES["공공·나라장터"] }}>🏛 공공 공고 수집 {gg.updated ? `(${gg.updated})` : ""}</p>
        {Object.entries(gg.status ?? {}).map(([k, v]) => <small key={k} className="muted">{k}: {v}</small>)}
        <small className="muted">♿ = 장애인기업 등록 후 1인 견적 가능 (2,200만~5,500만). 5,500만 초과·지역제한은 숨김</small>
        <button type="button" className="secondary-button" disabled={gg.busy} onClick={() => void refreshGg()}>{gg.busy ? "받는 중…" : "공고 지금 받기"}</button>
      </aside>

      <section className="content sch">
        {error ? <p className="status-banner status-banner--warning" onClick={() => setError("")}>{error}</p> : null}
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
              <div key={day} className={`sch-cell${d.getMonth() !== month.getMonth() ? " out" : ""}${list.some((it) => urgent(it, day)) ? " urgent" : ""}`}
                onClick={() => setSel({ item: { id: "", title: "", lane: "영업·상인회", date: day, status: "계획" }, day })}>
                <span className={`sch-num d${d.getDay()}${day === today ? " today" : ""}`}>{d.getDate()}</span>
                {list.map((it) => (
                  <button key={it.id} type="button" className="sch-chip" style={chipStyle(it)} title={`${it.lane} · ${it.status}`}
                    onClick={(e) => { e.stopPropagation(); pick(it, day); }}><ChipText it={it} /></button>
                ))}
              </div>
            );
          })}
        </div>
        {info ? <GgInfo it={items.find((x) => x.id === info.id) ?? info} onEdit={(it) => setSel({ item: it, day: it.date })} onClose={() => setInfo(null)} /> : null}
        <Fold title="📋 공고·계약 표" sub="열 눌러 정렬 · 검색 · 금액 필터 · 엑셀 받기 · 진행상태·메모"><BidTable /></Fold>
        <div id="sales" style={{ marginTop: 14 }}><SalesPanel key={sales ?? ""} focus={sales || undefined} /></div>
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
  return { background: done ? c : `${c}1a`, color: done ? "#fff" : c, borderColor: it.status === "수정 요청" ? "#f97316" : `${c}55`, borderWidth: it.status === "수정 요청" ? 2 : 1 };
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
      <input value={f.title} placeholder="제목" disabled={f.auto} onChange={(e) => set({ title: e.target.value })} />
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
        <div className="sch-status">{Object.entries(STATUS).map(([s, m]) => (
          <button key={s} type="button" className={f.status === s ? "on" : ""} onClick={() => set({ status: s })}>{m} {s}</button>))}</div>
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

// 칩 글자: 휴대폰에서는 상태 기호·[계약]·"제안 적기 ·" 같은 머리말을 숨기고 제목만 (CSS .sch-ico)
function ChipText({ it }: { it: Item }) {
  const pitch = it.title.startsWith("📞 제안 적기 · "), m = it.title.match(/^(\[[^\]]+\]\s*)(.*)$/);
  return <><span className="sch-ico">{STATUS[it.status]} {it.fit === "장애인기업 후 가능" ? "♿ " : ""}</span>
    {pitch ? <>📞<span className="sch-ico"> 제안 적기 · </span>{it.title.slice("📞 제안 적기 · ".length)}</> : m ? <><span className="sch-ico">{m[1]}</span>{m[2]}</> : it.title}</>;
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
