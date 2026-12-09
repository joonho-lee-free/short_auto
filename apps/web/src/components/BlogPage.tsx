// 📝 블로그 탭 (로직은 short_auto/blog_auto, 여기는 화면만)
import { useEffect, useState, type KeyboardEvent, type ReactNode } from "react";

const CLIENT = "default";
const BASE = `/api/blog/${CLIENT}`;
type Any = any; // eslint-disable-line @typescript-eslint/no-explicit-any

async function api(path: string, method = "GET", body?: unknown): Promise<Any> {
  const res = await fetch(BASE + path, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (res.status === 404 && (!data.detail || data.detail === "Not Found"))
    throw new Error("API 서버가 예전 코드로 실행 중이에요. 터미널에서 Ctrl + C 로 끄고 pnpm dev 를 다시 실행해 주세요.");
  if (!res.ok) throw new Error(data.detail || `요청 실패 (${res.status})`);
  return data;
}

const STEPS = [
  ["keywords", "① 키워드 조회", "Keyword tool"], ["benchmark", "② 상위글 분석", "Top posts"],
  ["plan", "③ 기획", "Plan"], ["draft", "④ 본문 초안", "Draft"], ["check", "⑤ SEO·품질 검수", "Quality check"],
  ["images", "⑥ 이미지", "Images"], ["save", "⑦ 네이버 임시저장", "Naver draft"], ["rank", "⑧ 블로그 지수·순위", "Blog index"],
] as const;
// 쇼츠오토 styles.css 기준 (reference-table, reference-form 입력칸, 주황 쇼핑 박스)
const th = { textAlign: "center" as const, borderRight: "1px solid #edf2f5" };
const td = {};
const tdNum = { textAlign: "right" as const };
const inputStyle = { minHeight: 32, border: "1px solid #cbd8e1", borderRadius: 6, background: "#fff", color: "#12202f", padding: "5px 8px", fontSize: 13, boxSizing: "border-box" as const, minWidth: 0 };
// 블로그 화면 전체를 쇼츠오토보다 작게 (박스·폰트 축소). .blog-ui 안에서만 적용
const COMPACT_CSS = `
.blog-ui { font-size: 13px; }
.blog-ui h2 { font-size: 15px; }
.blog-ui .panel { padding: 12px 14px; }
.blog-ui .primary-button, .blog-ui .secondary-button { min-height: 32px; padding: 5px 12px; font-size: 13px; }
.blog-ui .reference-table th, .blog-ui .reference-table td { padding: 5px 8px; font-size: 12px; }
.blog-ui .empty-state, .blog-ui .status-banner { padding: 8px 12px; font-size: 13px; }
.blog-ui .muted, .blog-ui small { font-size: 12px; }
.blog-ui .project-list-item { padding: 8px 10px; font-size: 12.5px; }
.blog-ui label, .blog-ui select, .blog-ui textarea { min-width: 0; }
`;
const shopBox = { border: "1px solid #fdba74", background: "#fff7ed", borderRadius: 8, padding: 14, margin: "8px 0" };
const fmt = (v: unknown) => (typeof v === "number" ? v.toLocaleString() : v === undefined || v === null ? "-" : String(v)); // "< 10"은 그대로
const small = { width: "auto", padding: "4px 12px", fontSize: "12px" } as const;
const auto = { width: "auto" } as const;
const pill = (on: boolean) => ({ padding: "4px 10px", borderRadius: 999, fontSize: "0.78rem", fontWeight: 700, cursor: "pointer",
  border: on ? "1px solid #0f172a" : "1px solid #cbd5e1", background: on ? "#0f172a" : "#fff", color: on ? "#fff" : "#334155" }) as const;
// 'https://blog.naver.com/abc', 'abc.naver.com', '@abc' → 'abc'
const blogIdOf = (v: string) => { v = v.trim().replace(/^@/, ""); const m = v.match(/blog\.naver\.com\/([\w-]+)/);
  return m ? m[1] : v.replace(/^https?:\/\//, "").replace(/(\.blog)?\.naver\.com.*$/, "").replace(/\/+$/, ""); };
// ⑦ 복사 모드: 마크다운 본문 → 스마트에디터에 붙여 넣을 서식 HTML
const esc = (t: string) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const photos = (md: string) => [...md.matchAll(/\[이미지:\s*([^\]]+)\]/g)].map((m) => m[1].trim());
function mdToHtml(md: string) {
  let n = 0;
  return md.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
    const img = l.match(/^\[이미지:\s*([^\]]+)\]$/);
    if (img) return `<p style="color:#888">📷 사진 ${++n}: ${esc(img[1])}</p>`;
    const h = l.match(/^(#{2,4})\s+(.*)$/);
    const inner = esc(h ? h[2] : l).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1">$1</a>');
    return h ? `<h3><b>${inner}</b></h3>` : `<p>${inner}</p>`;
  }).join("");
}
async function copyRich(md: string) {
  const plain = md.replace(/\*\*/g, "").replace(/^#{2,4}\s+/gm, "");
  if (typeof ClipboardItem === "undefined") return navigator.clipboard.writeText(plain);
  await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([mdToHtml(md)], { type: "text/html" }), "text/plain": new Blob([plain], { type: "text/plain" }) })]);
}
// 쇼츠오토 프로젝트명처럼 날짜_시각: 20261128-112805 → 261128_1128
const code = (slug: string) => `${slug.slice(2, 8)}_${slug.slice(9, 13)}`;
const blogUrl = (id: string) => `https://blog.naver.com/${id}`;
const IdBadge = ({ id, link }: { id?: string; link?: boolean }) => {
  const style = { padding: "1px 7px", borderRadius: 999, fontWeight: 800, background: "#ecfdf5", color: "#047857", border: "1px solid #a7f3d0", whiteSpace: "nowrap" as const, textDecoration: "none" };
  return id && link ? <a href={blogUrl(id)} target="_blank" rel="noreferrer" title={blogUrl(id)} style={style}>@{id} ↗</a> : <small style={style}>@{id || "아이디 없음"}</small>;
};

// 결과표 높이를 머리줄 + 10줄에 맞춤 (나머지는 표 안에서 스크롤). 인라인 ref라 렌더마다 다시 맞춤
function fitTenRows(box: HTMLDivElement | null) {
  const rows = box?.querySelectorAll<HTMLTableRowElement>("tbody tr");
  const last = rows?.[Math.min(9, rows.length - 1)];
  if (box && last) box.style.maxHeight = `${last.offsetTop + last.offsetHeight + 2}px`;
}

function Panel({ eyebrow, title, children }: { eyebrow: string; title: string; children: ReactNode }) {
  return <div><p className="eyebrow" style={{ margin: 0 }}>{eyebrow}</p><h3 style={{ margin: "2px 0 10px" }}>{title}</h3>{children}</div>;
}

// 모든 단계를 같은 보라색 헤더 카드로 (펼치면 아래에 내용)
function StepCard({ title, sub, open, onToggle, children }: { title: string; sub: string; open: boolean; onToggle: () => void; children: ReactNode }) {
  return (
    <div style={{ gridColumn: "1 / -1", minWidth: 0, border: "1.5px solid #a5b4fc", borderLeft: "6px solid #4f46e5", borderRadius: 10,
      background: "#fff", boxShadow: "0 2px 6px rgba(79, 70, 229, 0.12)", overflow: "hidden" }}>
      <button type="button" onClick={onToggle} aria-expanded={open}
        style={{ width: "100%", display: "flex", alignItems: "center", gap: 8, padding: "8px 14px", border: "none", cursor: "pointer", textAlign: "left",
          font: "inherit", background: "linear-gradient(90deg, #eef2ff 0%, #f5f3ff 100%)", borderBottom: open ? "1px solid #c7d2fe" : "none" }}>
        <span style={{ color: "#4f46e5", fontSize: 15, width: 14, fontWeight: 900 }}>{open ? "▾" : "▸"}</span>
        <strong style={{ fontSize: 14, color: "#312e81" }}>{title}</strong>
        <span style={{ fontSize: 12, color: "#6366f1", fontWeight: 600 }}>{sub}</span>
        <span style={{ marginLeft: "auto", fontSize: 12.5, color: "#fff", background: "#4f46e5", fontWeight: 800, padding: "4px 12px", borderRadius: 999, whiteSpace: "nowrap" }}>
          {open ? "▲ 접기" : "▼ 펼치기"}</span>
      </button>
      {open && <div style={{ padding: 12 }}>{children}</div>}
    </div>
  );
}

export function BlogPage() {
  const [s, setS] = useState<Any>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ blog_id: "", topic: "", kind: "info" });
  const [links, setLinks] = useState<Record<string, string>>({});
  const [hint, setHint] = useState("");             // ① 조회 입력
  const [rows, setRows] = useState<Any[]>([]);      // ① 조회 결과 (네이버 키워드 도구와 같음)
  const [kwFilter, setKwFilter] = useState("");
  const [sortKey, setSortKey] = useState("mobile");
  const [sortAsc, setSortAsc] = useState(false);
  const [picked, setPicked] = useState<Any[]>([]);  // ① + 추가한 키워드
  const [rev, setRev] = useState({ clicks: 0, orders: 0, amount: 0 });
  const [banned, setBanned] = useState("");
  const [memo, setMemo] = useState("");             // ② 내 경험 메모
  const [note, setNote] = useState("");             // ⑦ 복사 알림
  const [lib, setLib] = useState<Any[]>([]);        // ⑥ 내 사진 (지문 기준, 사용 기록 포함)
  const [picks, setPicks] = useState<(string | null)[]>([]);
  const [aiCond, setAiCond] = useState({ biz: "", month: "", theme: "" }); // ① AI 추천 조건
  const [aiPicks, setAiPicks] = useState<Any[]>([]);                         // ① AI 성공 키워드
  const [lastTopic, setLastTopic] = useState("");                            // ① 마지막 조회의 주제 (AI 분석 기준)
  const [col, setCol] = useState<Record<string, boolean>>(() => JSON.parse(localStorage.getItem("blog-collapsed") || "{}"));
  const saveCol = (v: Record<string, boolean>) => { setCol(v); localStorage.setItem("blog-collapsed", JSON.stringify(v)); };

  const reload = () => api("").then((d) => {
    setS(d); setBanned(d.config.banned.join(", "));
    setSel((cur) => cur ?? d.posts[0]?.slug ?? null);
  }).catch((e) => setErr(e.message));
  useEffect(() => { void reload(); }, []);

  const act = async (label: string, fn: () => Promise<Any>) => {
    setBusy(label); setErr("");
    try { const r = await fn(); if (r?.slug) setSel(r.slug); await reload(); return r; } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  useEffect(() => { // 글을 바꾸거나 새로고침하면 링크·수익 입력칸을 그 글 값으로
    const c = s?.posts.find((x: Any) => x.slug === sel);
    setLinks(c?.links ?? {}); setRev(c?.revenue ?? { clicks: 0, orders: 0, amount: 0 });
    setPicked(c?.keywords ?? []); setMemo(c?.memo ?? ""); setPicks(c?.photos ?? []);
  }, [s, sel]);
  useEffect(() => { setHint(s?.posts.find((x: Any) => x.slug === sel)?.topic ?? ""); setRows([]); setKwFilter(""); setNote(""); setAiPicks([]);
    api("/photos").then((r) => setLib(Array.isArray(r) ? r : []), () => setLib([])); }, [sel]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!s) return <section className="content"><p className="status-banner">{err || "블로그 정보를 불러오는 중..."}</p></section>;

  if (!s.config?.blogs || !s.index) return <section className="content"><p className="status-banner status-banner--warning">
    ⚠️ API 서버가 예전 블로그 코드로 실행 중이에요. 터미널에서 Ctrl + C 로 끄고 pnpm dev 를 다시 실행해 주세요.</p></section>;
  const blogs: string[] = s.config.blogs;
  const cur = s.posts.find((x: Any) => x.slug === sel);
  const p = cur?.check ? cur : null; // ②~⑤는 글쓰기를 마친 글만
  const idx = cur ? s.index[cur.blog_id] : null;
  const shown = s.posts.filter((x: Any) => filter === "all" || x.blog_id === filter);
  const isShop = cur?.kind === "shop";
  const blogRevenue = s.posts.filter((x: Any) => x.blog_id === cur?.blog_id).reduce((t: number, x: Any) => t + (x.revenue?.amount ?? 0), 0);
  const none = <p className="empty-state">① 주제에서 ✍️ 글쓰기를 누르면 여기에 결과가 나와요.</p>;

  const saveBlogs = (list: string[]) => act("아이디 저장", () => api("/config", "PUT", { blogs: list }));
  const addBlog = async () => {
    const raw = window.prompt("추가할 네이버 블로그 아이디 또는 주소 (예: ijh65432 또는 https://blog.naver.com/ijh65432)");
    const id = raw ? blogIdOf(raw) : "";
    if (id && !blogs.includes(id)) { await saveBlogs([...blogs, id]); setForm((f) => ({ ...f, blog_id: id })); }
  };
  const removeBlog = async () => {
    if (form.blog_id && window.confirm(`'${form.blog_id}' 아이디를 목록에서 뺄까요? (이미 쓴 글은 그대로 남아요)`)) {
      await saveBlogs(blogs.filter((b) => b !== form.blog_id)); setForm((f) => ({ ...f, blog_id: "" }));
    }
  };
  const register = async () => {
    const post = await act("새 글 등록", () => api("/posts", "POST", form));
    if (!post) return;
    setCreating(false); setForm({ ...form, topic: "" });
  };
  const copied = (what: string, job: Promise<void>) => job.then(() => { setErr(""); setNote(`✅ ${what} 복사됨`); }, () => setErr(`${what} 복사에 실패했어요. 브라우저의 클립보드 권한을 확인해 주세요.`));
  const changeId = (id: string) => cur && act("아이디 변경", () => api(`/posts/${cur.slug}`, "PUT", { blog_id: id }));
  const editTitle = () => {
    const t = cur && window.prompt("글 제목", cur.title);
    if (t && t.trim()) void act("제목 변경", () => api(`/posts/${cur.slug}`, "PUT", { title: t.trim() }));
  };
  const remove = () => {
    if (cur && window.confirm(`'${cur.title}' 글을 삭제할까요? (clients/${CLIENT}/_휴지통 으로 옮겨져요)`))
      void act("글 삭제", async () => { await api(`/posts/${cur.slug}`, "DELETE"); setSel(null); });
  };

  const body: Record<string, ReactNode> = {
    keywords: cur ? (() => {
      const n = (v: Any) => (typeof v === "number" ? v : typeof v === "string" && v.startsWith("<") ? 5 : v); // "< 10" 정렬용
      const shown = rows.filter((r) => r.keyword.includes(kwFilter.replace(/\s/g, "")))
        .sort((a, b) => { const x = n(a[sortKey]), y = n(b[sortKey]); const c = typeof x === "string" ? String(x).localeCompare(String(y)) : x - y; return sortAsc ? c : -c; });
      const has = (k: string) => picked.some((x) => x.keyword === k);
      const add = (r: Any) => setPicked((l) => (l.some((x) => x.keyword === r.keyword) ? l : [...l, r]));
      const sortBtn = (key: string) => (
        <span style={{ cursor: "pointer", marginLeft: 4, color: sortKey === key ? "#2563eb" : "#94a3b8" }}
          onClick={() => { setSortAsc(sortKey === key ? !sortAsc : false); setSortKey(key); }}>{sortKey === key ? (sortAsc ? "▲" : "▼") : "⇅"}</span>);
      const download = () => {
        const head = ["연관키워드", "월간검색수(PC)", "월간검색수(모바일)", "월평균클릭수(PC)", "월평균클릭수(모바일)", "월평균클릭률(PC)", "월평균클릭률(모바일)", "경쟁정도", "월평균노출 광고수"];
        const csv = [head, ...shown.map((r) => [r.keyword, r.pc, r.mobile, r.pc_clk, r.mo_clk, r.pc_ctr, r.mo_ctr, r.comp, r.ads])].map((l) => l.join(",")).join("\n");
        const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" })); a.download = `연관키워드_${hint.split(/[,\n]/)[0]}.csv`; a.click();
      };
      const runLookup = () => { if (hint.trim() && !busy) void act("키워드 조회", async () => { setAiPicks([]); setLastTopic(hint.split(/[,\n]/)[0].trim()); setRows(await api("/keywords/lookup", "POST", { hints: hint })); }); };
      const main = hint.split(/[,\n]/)[0].trim(), aiTopic = aiCond.biz.trim() || aiCond.theme.trim() || (aiCond.month ? `${aiCond.month}월` : ""), topicOf = aiTopic || main; // AI 조건이 있으면 조건만 기준
      const aiEnter = (e: KeyboardEvent) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); runAi(); } };
      const runAi = () => { if (topicOf && !busy) void act("AI 추천 조회", async () => { setAiPicks([]); setLastTopic(topicOf); setRows(await api("/keywords/ai", "POST", { keyword: main, ...aiCond })); }); };
      const runPick = () => void act("AI 성공 키워드 분석", async () => setAiPicks(await api("/keywords/pick", "POST", { keyword: lastTopic || topicOf, rows })));
      return (
        <div style={{ display: "grid", gap: 10 }}>
          {/* 왼쪽: 키워드 조회 (키워드 + AI 조건) / 오른쪽: 조회 결과. 좁은 화면에서는 위아래 */}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "flex-start" }}>
          <section className="panel" style={{ flex: "1 1 260px", maxWidth: 340, minWidth: 0, margin: 0, display: "grid", gap: 8 }}>
            <h2 style={{ margin: 0 }}>키워드 조회</h2>
            <input value={hint} onChange={(e) => setHint(e.target.value)} placeholder="키워드 (쉼표로 최대 5개, Enter = 조회)"
              onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); runLookup(); } }} style={inputStyle} />
            <div style={{ display: "flex", gap: 6 }}>
              <button className="primary-button" style={{ flex: 1 }} disabled={!!busy || !hint.trim()} onClick={runLookup}>조회하기</button>
              <button className="secondary-button" style={auto} onClick={() => { setHint(""); setRows([]); setAiPicks([]); }} title="입력값 지우기">↻</button>
            </div>
            {/* AI 추천 조건: 네이버 업종·시즌 자리를 AI 입력으로 */}
            <div style={{ display: "grid", gap: 6, padding: "8px 10px", background: "#f5f3ff", border: "1px solid #ddd6fe", borderRadius: 8 }}>
              <strong style={{ color: "#5b21b6" }}>🤖 AI 조건 <small className="muted">(조건이 있으면 키워드 칸은 안 써요 · Enter = 실행)</small></strong>
              <input value={aiCond.biz} onChange={(e) => setAiCond({ ...aiCond, biz: e.target.value })} onKeyDown={aiEnter} placeholder="업종 (예: 마케팅, 인테리어)" style={inputStyle} />
              <div style={{ display: "flex", gap: 6 }}>
                <select value={aiCond.month} onKeyDown={aiEnter} onChange={(e) => setAiCond({ ...aiCond, month: e.target.value })} style={{ ...inputStyle, flex: "0 0 96px" }}>
                  <option value="">시즌 월</option>{Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{i + 1}월</option>)}
                </select>
                <input value={aiCond.theme} onChange={(e) => setAiCond({ ...aiCond, theme: e.target.value })} onKeyDown={aiEnter} placeholder="시즌 테마 (예: 연말)" style={{ ...inputStyle, flex: 1 }} />
              </div>
              <button className="primary-button" style={{ background: "#6d28d9" }} disabled={!!busy || !topicOf} onClick={runAi} title="조건에 맞는 키워드 후보 20개를 AI가 뽑고 네이버 검색량을 조회해요">🤖 AI 추천 조회</button>
            </div>
          </section>
          <section className="panel" style={{ flex: "3 1 520px", minWidth: 0, margin: 0 }}>
            <h2 style={{ margin: 0 }}>연관키워드 조회 결과 ({rows.length.toLocaleString()}개)</h2>
            {rows.length === 0 ? <p className="muted" style={{ margin: "4px 0 0" }}>왼쪽에서 조회하면 여기에 결과가 나와요.</p> : <>
            <p className="muted" style={{ margin: "2px 0 8px" }}>연관키워드는 과거 데이터를 바탕으로 통계 시스템에서 추출한 결과예요.{isShop ? " 🛒 = 구매 의도 키워드" : ""}</p>
            {aiPicks.length > 0 && <div style={{ border: "1px solid #ddd6fe", background: "#faf5ff", borderRadius: 8, padding: "8px 10px", marginBottom: 8 }}>
              <strong style={{ color: "#5b21b6" }}>⭐ AI 성공 키워드 {aiPicks.length}개</strong> <small className="muted">검색량·경쟁·검색 의도로 골랐어요</small>
              <table className="reference-table" style={{ marginTop: 6 }}><tbody>{aiPicks.map((k) => (
                <tr key={k.keyword}><td style={{ whiteSpace: "nowrap" }}>{has(k.keyword) ? <span style={{ color: "#047857", fontWeight: 800 }}>✓</span>
                  : <span style={{ color: "#2563eb", cursor: "pointer", fontWeight: 700 }} onClick={() => add(k)}>＋ 추가</span>}</td>
                  <td style={{ whiteSpace: "nowrap" }}><strong>{k.keyword}</strong> <small className="muted">{k.type}</small></td>
                  <td style={{ ...tdNum, whiteSpace: "nowrap" }}>{fmt(k.volume)}</td><td style={{ whiteSpace: "nowrap" }}>{k.comp}</td><td>{k.reason}</td></tr>))}</tbody></table>
            </div>}
            <div style={{ display: "flex", gap: 6, marginBottom: 8, flexWrap: "wrap" }}>
              <button className="primary-button" style={{ ...auto, background: "#6d28d9" }} disabled={!!busy} onClick={runPick} title="조회 결과 중 블로그 상위노출 가능성이 높은 키워드를 AI가 이유와 함께 골라요">⭐ AI 성공 키워드 분석</button>
              <button className="secondary-button" style={auto} onClick={download}>⤓ 전체 다운로드</button>
              <input value={kwFilter} onChange={(e) => setKwFilter(e.target.value)} placeholder="⛛ 필터를 입력해 주세요" style={{ ...inputStyle, flex: 1 }} />
            </div>
            <div ref={(b) => fitTenRows(b)} style={{ overflowX: "auto", maxHeight: 560, overflowY: "auto", border: "1px solid #dce7ee", borderRadius: 8 }}>
              <table className="reference-table" style={{ whiteSpace: "nowrap" }}>
                <thead style={{ position: "sticky", top: 0, background: "#f6f9fb", zIndex: 1 }}>
                  <tr>
                    <th rowSpan={2} style={th}><span style={{ color: "#2563eb", cursor: "pointer" }} onClick={() => shown.forEach(add)}>＋전체추가</span></th>
                    <th rowSpan={2} style={th}>연관키워드{sortBtn("keyword")}</th>
                    <th colSpan={2} style={th}>월간검색수</th><th colSpan={2} style={th}>월평균클릭수</th><th colSpan={2} style={th}>월평균클릭률</th>
                    <th rowSpan={2} style={th}>경쟁정도{sortBtn("comp")}</th><th rowSpan={2} style={th}>월평균노출<br />광고수{sortBtn("ads")}</th>
                  </tr>
                  <tr>{([["pc", "PC"], ["mobile", "모바일"], ["pc_clk", "PC"], ["mo_clk", "모바일"], ["pc_ctr", "PC"], ["mo_ctr", "모바일"]] as const).map(([k, l]) =>
                    <th key={k} style={{ ...th, background: sortKey === k ? "#eef2f7" : undefined }}>{l}{sortBtn(k)}</th>)}</tr>
                </thead>
                <tbody>{shown.map((k) => (
                  <tr key={k.keyword} style={{ background: has(k.keyword) ? "#e8f7f3" : undefined }}>
                    <td style={th}>{has(k.keyword) ? <span style={{ color: "#047857", fontWeight: 800 }}>✓ 추가됨</span>
                      : <span style={{ color: "#2563eb", cursor: "pointer", fontWeight: 700 }} onClick={() => add(k)}>＋ 추가</span>}</td>
                    <td><span style={{ color: "#2563eb" }}>{k.keyword}</span>{k.ai ? " 🤖" : ""}{aiPicks.some((x) => x.keyword === k.keyword) ? " ⭐" : ""}{isShop && k.buy ? " 🛒" : ""}</td>
                    {[k.pc, k.mobile, k.pc_clk, k.mo_clk].map((v, i) => <td key={i} style={{ ...tdNum, background: sortKey === ["pc", "mobile", "pc_clk", "mo_clk"][i] ? "#f6f9fb" : undefined }}>{fmt(v)}</td>)}
                    {[k.pc_ctr, k.mo_ctr].map((v, i) => <td key={i} style={tdNum}>{Number(v).toFixed(2)} %</td>)}
                    <td>{k.comp}</td><td style={tdNum}>{fmt(Math.round(k.ads))}</td>
                  </tr>))}</tbody>
              </table>
            </div></>}
          </section>
          </div>

          {/* ＋ 추가한 키워드 = 주제 1, 주제 2 … */}
          <section className="panel">
            <div className="section-header"><div><p className="eyebrow">Topics</p><h2>주제 ({picked.length})</h2>
              <small className="muted">조회 결과에서 ＋ 추가한 키워드가 주제가 돼요. 저장한 뒤 주제마다 ✍️ 글쓰기를 누르면 ② 벤치마킹부터 ⑤ 검수까지 진행돼요.</small></div></div>
            {picked.length === 0 ? <p className="empty-state">아직 주제가 없어요. 조회 결과에서 ＋ 추가를 누르세요.</p> : (
              <table className="reference-table"><thead><tr><th>주제</th><th>키워드</th><th style={tdNum}>월간검색수 (PC + 모바일)</th><th>경쟁정도</th><th /></tr></thead>
                <tbody>{picked.map((k, i) => (
                  <tr key={k.keyword} style={{ background: cur.keyword === k.keyword ? "#e8f7f3" : undefined }}>
                    <td><strong>주제 {i + 1}</strong></td><td><strong style={{ color: "#0f5f73" }}>{k.keyword}</strong></td>
                    <td style={tdNum}>{fmt(k.volume)} <small className="muted">({fmt(k.pc)} + {fmt(k.mobile)})</small></td><td>{k.comp}</td>
                    <td style={{ display: "flex", gap: 6 }}>
                      <button className="table-action" disabled={!!busy} onClick={() => act(`주제 ${i + 1} '${k.keyword}' 글쓰기 (②~⑤, 1~2분)`, async () => {
                        await api(`/posts/${cur.slug}/topic`, "PUT", { topic: picked[0].keyword, topic_volume: picked[0].volume, keywords: picked });
                        return api(`/posts/${cur.slug}/write`, "POST", { keyword: k.keyword });
                      })}>✍️ {cur.keyword === k.keyword ? "다시 쓰기" : "글쓰기"}</button>
                      <button className="table-action" onClick={() => setPicked((l) => l.filter((x) => x.keyword !== k.keyword))}>✕</button>
                    </td></tr>))}</tbody>
              </table>)}
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 12, flexWrap: "wrap" }}>
              <button className="primary-button" style={auto} disabled={!!busy || picked.length === 0}
                onClick={() => act("주제 저장", () => api(`/posts/${cur.slug}/topic`, "PUT", { topic: picked[0].keyword, topic_volume: picked[0].volume, keywords: picked }))}>💾 주제 저장</button>
              <label style={{ display: "flex", gap: 6, alignItems: "center", flex: 1 }}>금지어
                <input value={banned} onChange={(e) => setBanned(e.target.value)} placeholder="쉼표로 구분 (모든 글 공통)" style={{ ...inputStyle, flex: 1 }} /></label>
              <button className="secondary-button" style={small} disabled={!!busy}
                onClick={() => act("금지어 저장", () => api("/config", "PUT", { banned: banned.split(",").map((x) => x.trim()).filter(Boolean) }))}>금지어 저장</button>
            </div>
          </section>
        </div>);
    })() : <p className="empty-state">왼쪽에서 ＋ 새 글쓰기를 눌러 블로그 아이디와 주제를 등록하세요.</p>,
    benchmark: cur ? (() => {
      const bm = cur.benchmark, kw = cur.keyword || picked[0]?.keyword || cur.topic, ok = (v: boolean) => (v ? "✓" : "–");
      const write = () => act("글쓰기", async () => {
        if (picked.length) await api(`/posts/${cur.slug}/topic`, "PUT", { topic: picked[0].keyword, topic_volume: picked[0].volume, keywords: picked });
        return api(`/posts/${cur.slug}/write`, "POST", { keyword: kw });
      });
      return (
        <div style={{ display: "grid", gap: 14 }}>
          <section className="panel">
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <h2 style={{ margin: 0, flex: 1 }}>상위글 분석 {bm?.keyword ? `· ${bm.keyword}` : ""} <small className="muted">{bm?.at?.replace("T", " ")}</small></h2>
              <button className="primary-button" style={auto} disabled={!!busy || !kw} onClick={() => act("상위글 분석", () => api(`/posts/${cur.slug}/analyze`, "POST", { keyword: kw }))}>🔍 '{kw}' 상위글 분석</button>
            </div>
            <p className="muted" style={{ margin: "4px 0 10px" }}>검색 상위 10개 글의 숫자만 세요. 본문은 저장하거나 AI에 넣지 않아요 (네이버 약관). C-Rank와 공감·댓글은 측정하지 않아요.</p>
            {bm?.top?.length ? <div style={{ overflowX: "auto", border: "1px solid #dce7ee", borderRadius: 8 }}>
              <table className="reference-table" style={{ whiteSpace: "nowrap" }}>
                <thead><tr>{["순위", "블로그", "제목", "발행일", "글자수", "사진", "동영상", "소제목", "표", "지도", "키워드", "제목에", "제목 앞", "첫 문단", "경험 표현", "가격", "영업시간", "협찬"].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
                <tbody>{bm.top.map((t: Any) => (
                  <tr key={t.link}>
                    <td style={th}>{t.rank}</td><td><IdBadge id={t.blog_id} /></td>
                    <td style={{ maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis" }}><a href={t.link} target="_blank" rel="noreferrer">{t.title}</a></td>
                    <td>{t.date} <small className="muted">({t.days ?? "-"}일)</small></td>
                    {[t.chars, t.images, t.videos, t.headings, t.tables, t.maps, t.keyword].map((v, i) => <td key={i} style={tdNum}>{fmt(v)}</td>)}
                    {[t.kw_title, t.kw_front, t.kw_intro].map((v, i) => <td key={i} style={th}>{ok(v)}</td>)}
                    <td style={tdNum}>{t.exp}</td>{[t.price, t.hours, t.sponsor].map((v, i) => <td key={i} style={th}>{ok(v)}</td>)}
                  </tr>))}
                  <tr style={{ background: "#f6f9fb", fontWeight: 700 }}><td colSpan={4} style={th}>중앙값 (범위)</td>
                    {["chars", "images", "videos", "headings", "tables", "maps", "keyword"].map((k) => <td key={k} style={tdNum}>{fmt(bm.median[k])}<br /><small className="muted">{bm.range[k]?.join("~")}</small></td>)}
                    <td colSpan={7} /></tr>
                </tbody>
              </table></div>
              : <p className="empty-state">{bm ? bm.strategy?.gaps?.[0] : "주제를 정한 뒤 🔍 상위글 분석을 누르세요."}</p>}
          </section>
          {bm && <section className="panel">
            <h2 style={{ margin: "0 0 8px" }}>🎯 전략 카드</h2>
            {!bm.v && bm.top?.length > 0 && <p className="status-banner status-banner--warning" style={{ margin: "0 0 8px" }}>⚠️ 예전 방식(페이지 전체 글자)으로 잰 분석이에요. 위의 🔍 상위글 분석을 다시 눌러 본문 글자만 센 값으로 바꿔 주세요.</p>}
            <p style={{ margin: "0 0 8px" }}><strong>목표</strong> 공백 제외 {fmt(bm.median?.chars || bm.avg.chars)}자 (상위글 중앙값) · 사진 {bm.avg.images}장 (직접 찍은 사진) · 키워드 {bm.avg.keyword}회 · 소제목 {bm.avg.headings}개</p>
            <p style={{ margin: "0 0 8px" }}><strong>제목</strong> {bm.strategy.title}{bm.strategy.intro ? ` · ${bm.strategy.intro}` : ""}</p>
            {bm.strategy.must?.length > 0 && <><strong>꼭 포함</strong><ul style={{ margin: "4px 0 8px" }}>{bm.strategy.must.map((g: string) => <li key={g}>{g}</li>)}</ul></>}
            <strong>차별화 포인트</strong><ul style={{ margin: "4px 0 0" }}>{bm.strategy.gaps.map((g: string) => <li key={g}>{g}</li>)}</ul>
          </section>}
          <section className="panel">
            <h2 style={{ margin: "0 0 4px" }}>✍️ 내 경험 메모 <small className="muted">(선택)</small></h2>
            <p className="muted" style={{ margin: "0 0 8px" }}>적어 둔 경험만 글에 들어가요. 없으면 AI가 경험을 지어내지 않고 [직접 경험 추가] 자리만 남겨요.</p>
            <textarea value={memo} onChange={(e) => setMemo(e.target.value)} rows={5} style={{ ...inputStyle, width: "100%", resize: "vertical" }}
              placeholder={"방문일: 2026-11-20\n가격: 2인 38,000원\n느낀 점: 주차가 편하고 대기 20분\n사진: 외관, 메뉴판, 대표 메뉴 3장, 주차장"} />
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <button className="secondary-button" style={auto} disabled={!!busy} onClick={() => act("메모 저장", () => api(`/posts/${cur.slug}`, "PUT", { memo }))}>💾 메모 저장</button>
              <button className="primary-button" style={auto} disabled={!!busy || !kw} onClick={async () => { await api(`/posts/${cur.slug}`, "PUT", { memo }); await write(); }}>✍️ 이 전략으로 글쓰기</button>
            </div>
          </section>
        </div>);
    })() : none,
    plan: p ? (
      <Panel eyebrow="Step 3" title="기획">
        <p><strong>검색 의도</strong> {p.intent}</p>
        <p><strong>제목 후보</strong></p><ol>{p.titles?.map((t: string) => <li key={t}>{t}</li>)}</ol>
      </Panel>) : none,
    draft: (
      <Panel eyebrow="Step 4" title="본문 초안">
        {cur && <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 8 }}>
          <span className="muted" style={{ flex: 1 }}>🗣️ @{cur.blog_id} 말투: {s.styles[cur.blog_id]?.tone ?? "아직 학습 전 (그 블로그의 최근 글로 학습해요)"}</span>
          <button className="secondary-button" style={small} disabled={!!busy} onClick={() => act("말투 학습", () => api(`/style/${cur.blog_id}`, "POST"))}>말투 학습</button>
        </div>}
        {p ? <>
          <p>태그: {p.tags.map((t: string) => `#${t}`).join(" ")}</p>
          {isShop && <div style={shopBox}>
            <strong>💰 쇼핑커넥트 링크</strong> <small className="muted">대시보드에서 발급한 링크를 붙여 넣으면 본문의 [상품링크] 자리에 들어가요</small>
            {(p.products ?? []).map((name: string) => (
              <label key={name} style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6 }}><span style={{ minWidth: 140 }}>{name}</span>
                <input value={links[name] ?? ""} onChange={(e) => setLinks({ ...links, [name]: e.target.value })} placeholder="https://..." style={{ ...inputStyle, flex: 1 }} /></label>))}
            <button className="secondary-button" style={{ ...small, marginTop: 6 }} disabled={!!busy} onClick={() => act("링크 적용", () => api(`/posts/${p.slug}/links`, "PUT", { links }))}>링크 적용</button>
          </div>}
          <button className="secondary-button" style={small} onClick={() => navigator.clipboard.writeText(`${p.title}\n\n${p.final ?? p.body}`)}>📋 본문 복사</button>
          <pre style={{ whiteSpace: "pre-wrap", background: "#f6f9fb", border: "1px solid #dce7ee", padding: 14, borderRadius: 8, fontFamily: "inherit", lineHeight: 1.7 }}>{p.final ?? p.body}</pre>
        </> : none}
      </Panel>),
    check: p ? (
      <Panel eyebrow="Step 5" title={p.check.issues.length ? `⚠️ 고칠 점 ${p.check.issues.length}건` : "✅ 검수 통과"}>
        <p className="muted">{p.check.chars}자 · 키워드 {p.check.keyword}회 · 볼드 {p.check.bold}회 · 이모지 {p.check.emoji}개</p>
        {p.check.issues.map((i: string) => <div key={i} style={{ color: "#c2410c" }}>• {i}</div>)}
      </Panel>) : none,
    images: p ? (() => {
      const slots = photos(p.body);
      const uniq: Any[] = Object.values(lib.reduce((m: Any, x: Any) => { // 같은 사진 복사본은 하나로 (이름은 모두 추천에 사용)
        if (m[x.hash]) m[x.hash].alias += ` ${x.file}`; else m[x.hash] = { ...x, alias: x.file }; return m; }, {}));
      const usedElsewhere = (x: Any) => x.used.filter((u: Any) => u.slug !== cur.slug);
      const rankFor = (desc: string, i: number) => {
        const words = desc.split(/[\s,·/]+/).filter((w) => w.length >= 2);
        return [...uniq].map((x) => ({ x, score: (usedElsewhere(x).length ? -100 : 0) + (picks.includes(x.hash) && picks[i] !== x.hash ? -50 : 0) + words.filter((w) => x.alias.includes(w)).length }))
          .sort((a, b) => b.score - a.score).map((r) => r.x);
      };
      const warn = (x: Any) => { const u = usedElsewhere(x); if (!u.length) return null;
        const other = u.some((v: Any) => v.blog_id !== cur.blog_id);
        return <small style={{ color: other ? "#b91c1c" : "#b45309", fontWeight: 700 }}>⚠️ {other ? "다른 아이디에서 사용 " : "사용함 "}{u.map((v: Any) => `@${v.blog_id || "-"} ${code(v.slug)}`).join(", ")}</small>; };
      const thumb = (x: Any, on: boolean, onClick: () => void) => (
        <button key={x.hash} type="button" onClick={onClick} title={x.file}
          style={{ flex: "0 0 auto", width: 110, padding: 4, borderRadius: 8, cursor: "pointer", background: on ? "#eef2ff" : "#fff",
            border: on ? "2px solid #4f46e5" : usedElsewhere(x).length ? "2px solid #fca5a5" : "1px solid #dce7ee" }}>
          <img src={`${BASE}/photos/${x.hash}`} alt={x.file} style={{ width: "100%", height: 72, objectFit: "cover", borderRadius: 4, display: "block" }} />
          <small style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{x.file}</small>
          {warn(x)}
        </button>);
      return (
        <Panel eyebrow="Step 6" title={`📷 내 사진 고르기 (${picks.filter(Boolean).length}/${slots.length})`}>
          <p className="muted" style={{ marginTop: 0 }}>short_auto\blog_auto\clients\{CLIENT}\사진\ 에 직접 찍은 사진을 넣고 다시 읽으세요. 같은 사진은 이름을 바꿔도 알아보고, 이미 쓴 사진은 ⚠️로 알려 줘요 (빨간색 = 다른 아이디에서 사용).</p>
          <div style={{ display: "flex", gap: 8, marginBottom: 10 }}>
            <button className="secondary-button" style={auto} disabled={!!busy} onClick={() => act("사진 폴더 읽기", async () => setLib(await api("/photos")))}>📂 사진 폴더 다시 읽기 ({uniq.length}장)</button>
          </div>
          {slots.length === 0 ? <p className="empty-state">④ 본문에 사진 자리가 없어요.</p> : uniq.length === 0 ? <p className="empty-state">사진 폴더가 비어 있어요.</p> :
            slots.map((desc, i) => (
              <div key={i} style={{ borderTop: "1px solid #edf2f5", padding: "8px 0" }}>
                <strong>사진 {i + 1}</strong> <span className="muted">{desc}</span>
                {picks[i] && <button className="table-action" style={{ marginLeft: 8 }} onClick={() => setPicks((l) => l.map((v, j) => (j === i ? null : v)))}>✕ 빼기</button>}
                <div style={{ display: "flex", gap: 6, overflowX: "auto", paddingTop: 6 }}>
                  {rankFor(desc, i).slice(0, 12).map((x) => thumb(x, picks[i] === x.hash, () => setPicks((l) => { const n = [...l]; while (n.length < slots.length) n.push(null); n[i] = x.hash; return n; })))}
                </div>
              </div>))}
          <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap", alignItems: "center" }}>
            <button className="primary-button" style={auto} disabled={!!busy || !picks.some(Boolean)} onClick={() => act("사진 저장", () => api(`/posts/${cur.slug}/photos`, "PUT", { picks: slots.map((_, i) => picks[i] ?? null) }))}>💾 순서대로 저장</button>
            {cur.images?.length > 0 && <><button className="secondary-button" style={auto} onClick={() => act("폴더 열기", () => api(`/posts/${cur.slug}/images/open`, "POST"))}>📁 폴더 열기</button>
              <small className="muted">{cur.images.join(", ")}</small></>}
          </div>
          <p className="muted" style={{ marginBottom: 0 }}>AI 이미지(섬네일·설명 그림)는 나중에 붙여요.</p>
        </Panel>);
    })() : none,
    save: (
      <Panel eyebrow="Step 7" title="📋 복사 모드">
        {p ? <>
          <p className="muted" style={{ marginTop: 0 }}>@{cur.blog_id || "아이디"} 블로그 글쓰기 화면을 열고 순서대로 복사해 붙여 넣으세요. 본문은 소제목·굵게가 살아 있는 서식으로 복사돼요.</p>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
            {cur.blog_id && <a className="secondary-button" style={{ ...auto, textDecoration: "none" }} href={`https://blog.naver.com/${cur.blog_id}/postwrite`} target="_blank" rel="noreferrer">✏️ 네이버 글쓰기 열기</a>}
            <button className="secondary-button" style={auto} onClick={() => copied("제목", navigator.clipboard.writeText(cur.title))}>① 제목 복사</button>
            <button className="primary-button" style={auto} onClick={() => copied("본문", copyRich(p.final ?? p.body))}>② 본문 복사 (서식)</button>
            <button className="secondary-button" style={auto} onClick={() => copied("태그", navigator.clipboard.writeText((p.tags ?? []).map((t: string) => `#${t}`).join(" ")))}>③ 태그 복사</button>
            {cur.images?.length > 0 && <button className="secondary-button" style={auto} onClick={() => act("폴더 열기", () => api(`/posts/${cur.slug}/images/open`, "POST"))}>④ 사진 폴더 열기 ({cur.images.length}장)</button>}
            <button className="secondary-button" style={auto} disabled title="나중에 붙일 기능">🤖 자동 임시저장 (준비 중)</button>
          </div>
          {photos(p.body).length > 0 && <><strong>📷 사진 넣을 순서</strong> <small className="muted">{cur.images?.length ? "폴더의 01, 02… 파일 순서와 같아요" : "⑥에서 내 사진을 골라 저장하면 폴더로 정리돼요"}</small>
            <ol style={{ margin: "4px 0 10px" }}>{photos(p.body).map((x, i) => <li key={i}>{x}</li>)}</ol></>}
        </> : none}
        {cur && <label style={{ display: "flex", gap: 6 }}><input type="checkbox" checked={cur.published}
          onChange={(e) => act("발행 표시", () => api(`/posts/${cur.slug}`, "PUT", { published: e.target.checked }))} />이 글을 발행했어요 (⑧ 순위 추적에 포함)</label>}
      </Panel>),
    rank: cur ? (
      <Panel eyebrow={`Step 8 · @${cur.blog_id}`} title={idx ? `${idx.score}점 · ${idx.grade}` : "측정 전"}>
        <small className="muted">{idx ? `${idx.checked} 기준 · API 검색 순위로 계산한 추정치` : "⑦에서 발행 표시한 뒤 순위를 갱신하세요"}</small><br />
        <button className="secondary-button" style={auto} disabled={!!busy} onClick={() => act("순위 갱신", () => api(`/rank/${cur.blog_id}`, "POST"))}>📊 @{cur.blog_id} 순위 갱신</button>
        {idx?.rows?.map((r: Any) => <div key={r.keyword}>{r.keyword}: {r.rank ? `${r.rank}위` : "1000위 밖"} (난이도 {r.difficulty})</div>)}
        {isShop && <div style={shopBox}>
          <strong>💰 이 글 수익</strong> <small className="muted">쇼핑커넥트 대시보드 숫자를 옮겨 적어요 · @{cur.blog_id} 누적 {blogRevenue.toLocaleString()}원</small>
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 6 }}>
            {([["clicks", "클릭"], ["orders", "구매"], ["amount", "수익(원)"]] as const).map(([k, label]) => (
              <label key={k} style={{ display: "flex", gap: 4, alignItems: "center" }}>{label}
                <input type="number" value={rev[k]} onChange={(e) => setRev({ ...rev, [k]: Number(e.target.value) })} style={{ ...inputStyle, width: 100 }} /></label>))}
            <button className="secondary-button" style={small} disabled={!!busy} onClick={() => act("수익 저장", () => api(`/posts/${cur.slug}`, "PUT", { revenue: rev }))}>저장</button>
          </div>
        </div>}
      </Panel>) : none,
  };

  return (<>
    <style>{COMPACT_CSS}</style>
    <aside className="sidebar blog-ui" aria-label="Blog posts">
      <div className="brand-block">
        <span className="brand-mark" aria-hidden="true" />
        <span><strong>Shorts Auto</strong><small>Blog</small></span>
      </div>
      <section className="dashboard" style={{ gridTemplateColumns: "minmax(0, 1fr)", minWidth: 0 }}>
        <header className="project-hero project-hero--compact">
          <div>
            <p className="eyebrow">Naver blog automation</p>
            <h1>Posts</h1>
            <p className="muted">블로그 아이디별로 글을 관리해요.</p>
          </div>
          {!creating && (
            <button className="primary-button" type="button" disabled={!!busy} onClick={() => { setCreating(true); setForm((f) => ({ ...f, blog_id: f.blog_id || blogs[0] || "", topic: "" })); }}>＋ 새 글쓰기</button>
          )}
        </header>
        {creating && (
          <div style={{ display: "grid", gap: 8, padding: 10, border: "1px solid #0e7490", borderRadius: 10, boxSizing: "border-box", width: "100%", minWidth: 0, background: "#fff" }}>
            <strong style={{ fontSize: "0.85rem" }}>1️⃣ 블로그 아이디를 고르세요 (필수)</strong>
            <div style={{ display: "flex", gap: 4, minWidth: 0 }}>
              <select value={form.blog_id} onChange={(e) => setForm({ ...form, blog_id: e.target.value })} style={{ ...inputStyle, flex: 1 }}>
                <option value="">{blogs.length ? "아이디 선택" : "＋로 아이디 추가"}</option>
                {blogs.map((b) => <option key={b} value={b}>@{b}</option>)}
              </select>
              <button type="button" className="secondary-button" style={{ width: 34, padding: 0, flexShrink: 0 }} title="아이디 추가" onClick={() => void addBlog()}>＋</button>
              <button type="button" className="secondary-button" style={{ width: 34, padding: 0, flexShrink: 0 }} title="선택한 아이디 삭제" disabled={!form.blog_id} onClick={() => void removeBlog()}>－</button>
            </div>
            <strong style={{ fontSize: "0.85rem" }}>2️⃣ 블로그 키워드 주제 <small className="muted">(선택)</small></strong>
            <input value={form.topic} onChange={(e) => setForm({ ...form, topic: e.target.value })} placeholder="선택 · 예: 제주 맛집 (나중에 ①에서 정해도 돼요)" style={{ ...inputStyle, width: "100%" }} />
            <strong style={{ fontSize: "0.85rem" }}>3️⃣ 글 유형</strong>
            {([["info", "📘 정보형"], ["shop", "💰 수익형 (쇼핑커넥트)"]] as const).map(([k, label]) => (
              <button key={k} type="button" style={{ ...pill(form.kind === k), width: "100%", textAlign: "left" }} onClick={() => setForm({ ...form, kind: k })}>{label}</button>))}
            <div style={{ display: "flex", gap: 6, minWidth: 0 }}>
              <button type="button" className="primary-button" style={{ flex: 1, minWidth: 0 }} disabled={!!busy || !form.blog_id} onClick={() => void register()}>
                {!form.blog_id ? "아이디를 고르세요" : "＋ 등록"}</button>
              <button type="button" className="secondary-button" style={{ width: "auto", flexShrink: 0 }} onClick={() => setCreating(false)}>취소</button>
            </div>
          </div>
        )}
        <button type="button" onClick={() => { window.location.hash = "#/"; }}
          style={{ width: "100%", textAlign: "left", padding: "9px 12px", borderRadius: 8, cursor: "pointer", fontWeight: 800, fontSize: "0.85rem",
            border: "1px solid #a5f3fc", background: "#ecfeff", color: "#0e7490" }}>🎬 쇼츠 프로젝트로 돌아가기</button>
        <button type="button" className="secondary-button" onClick={() => { window.location.hash = ""; }}>📅 일정 달력</button>
        <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
          <button type="button" style={pill(filter === "all")} onClick={() => setFilter("all")}>전체 {s.posts.length}</button>
          {blogs.map((b) => <button key={b} type="button" style={pill(filter === b)} onClick={() => setFilter(b)}>@{b} {s.posts.filter((x: Any) => x.blog_id === b).length}</button>)}
        </div>
        <div className="project-list" role="list" style={{ gridTemplateColumns: "minmax(0, 1fr)" }}>
          {shown.length === 0 && <p className="empty-state">아직 글이 없어요.</p>}
          {shown.map((x: Any) => (
            <button key={x.slug} type="button" className="project-list-item" aria-current={x.slug === sel ? "page" : undefined} onClick={() => setSel(x.slug)}
              style={{ minWidth: 0, borderLeft: `5px solid ${x.published ? "#15803d" : x.check ? "#4f46e5" : "#94a3b8"}` }}>
              <span style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                <IdBadge id={x.blog_id} />
                <strong style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 }}>{code(x.slug)} {x.title}</strong>
              </span>
              <span>{x.kind === "shop" ? "💰 " : ""}{x.created.slice(2, 10).replace(/-/g, "")} · {x.published ? "✅ 발행" : x.check ? "초안" : "새 글"} · {x.keyword || x.topic || "-"}</span>
            </button>))}
        </div>
      </section>
    </aside>
    <section className="content blog-ui">
      <article className="dashboard">
        {/* 헤더 카드는 세로 140px 안에 (제목 최대 2줄) */}
        <header className="project-hero" style={{ maxHeight: 140, boxSizing: "border-box", padding: "12px 20px", overflow: "hidden", alignItems: "flex-start", gap: 16 }}>
          <div style={{ minWidth: 0 }}>
            <p className="eyebrow" style={{ margin: 0 }}>{cur ? `Blog · @${cur.blog_id ?? "-"}` : "Current post"}</p>
            <h1 style={{ fontSize: "1.3rem", lineHeight: 1.25, margin: "4px 0", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }} title={cur?.title}>{cur ? <>{code(cur.slug)} <span style={{ color: "#475569" }}>{cur.title}</span></> : "블로그 자동화"}</h1>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>{cur ? `주제 ${cur.topic ?? "-"}${cur.keyword ? ` · 키워드 ${cur.keyword}` : ""} · ${cur.created}` : "왼쪽에서 ＋ 새 글쓰기를 누르세요"}</p>
          </div>
          <div style={{ display: "grid", gap: 8, justifyItems: "end", flexShrink: 0 }}>
            {cur && <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              {cur.blog_id && <IdBadge id={cur.blog_id} link />}
              <select value={cur.blog_id || ""} onChange={(e) => changeId(e.target.value)} title="이 글의 블로그 아이디 변경"
                style={{ ...inputStyle, minHeight: 28, padding: "2px 6px", fontSize: 12, borderColor: cur.blog_id ? "#cbd8e1" : "#f59e0b" }}>
                <option value="" disabled>아이디 선택</option>
                {blogs.map((b) => <option key={b} value={b}>@{b}</option>)}
              </select>
              <button className="secondary-button" type="button" style={small} onClick={editTitle}>Edit title</button>
              <button className="secondary-button" type="button" onClick={remove} style={{ ...small, color: "#b91c1c", borderColor: "#fca5a5" }}>🗑️ 글 삭제</button>
            </div>}
            <small className="muted">Blog index <strong>{idx ? `${idx.score}점 · ${idx.grade}` : "측정 전"}</strong> · Post ID <strong>{cur?.slug ?? "-"}</strong></small>
          </div>
        </header>
        {busy && <p className="status-banner">⏳ {busy} 중...</p>}
        {err && <p className="status-banner status-banner--warning">{err}</p>}
        {note && !err && <p className="status-banner" onClick={() => setNote("")}>{note}</p>}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, margin: "0 0 10px" }}>
          <button type="button" className="secondary-button" style={small} onClick={() => saveCol(Object.fromEntries(STEPS.map(([id]) => [id, true])))}>▸ 모두 접기</button>
          <button type="button" className="secondary-button" style={small} onClick={() => saveCol({})}>▾ 모두 펼치기</button>
        </div>
        <div className="dashboard-grid">
          {STEPS.map(([id, title, sub]) => (
            <StepCard key={id} title={title} sub={sub} open={!col[id]} onToggle={() => saveCol({ ...col, [id]: !col[id] })}>{body[id]}</StepCard>))}
        </div>
      </article>
    </section>
  </>);
}
