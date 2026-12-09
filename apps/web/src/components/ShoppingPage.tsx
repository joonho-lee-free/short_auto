// 🛍️ 쇼핑 쇼츠 — 한 페이지에서 위 → 아래로 진행
// ① 해외 리서치 → ② 가이드 분석(컷 나누기) → ③ 상품 정보 → ④ 상품 사진 → ⑤ 기획(🧬 복제형) → ⑥ 생성(컷별) → ⑦ 검토 → ⑧ 완성 → ⑨ 다듬기(씬)
// 상품 1개 = 캠페인 1개 = outputs/_shopping/<날짜_상품명>/ 허브 폴더
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { templateApi } from "../api";
import { useFold } from "./Fold";
import {
  shoppingApi,
  type LookupResult,
  type PlanCut,
  type UploadPost,
  type GuideCut,
  type SearchOptions,
  type ShoppingCampaign,
  type ShoppingCampaignSummary,
  type ShoppingTask,
  type ShoppingVideo,
  type ShoppingVideos,
  type ShortsCandidate
} from "../shoppingApi";

const card: CSSProperties = { border: "1px solid #e2e8f0", borderRadius: 12, background: "#ffffff", padding: 14 };
const label: CSSProperties = { fontSize: 12, fontWeight: 700, color: "#334155", display: "flex", flexDirection: "column", gap: 4 };
const input: CSSProperties = { padding: "7px 9px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 13, boxSizing: "border-box", maxWidth: "100%" };
const small: CSSProperties = { fontSize: 12, color: "#64748b" };
const btn = (kind: "primary" | "plain" | "danger" | "go" = "plain"): CSSProperties => ({
  padding: "7px 12px",
  borderRadius: 8,
  fontSize: 13,
  fontWeight: 700,
  cursor: "pointer",
  border: kind === "primary" || kind === "go" ? "none" : kind === "danger" ? "1px solid #fca5a5" : "1px solid #cbd5e1",
  background: kind === "primary" ? "#0f766e" : kind === "go" ? "#c2410c" : "#ffffff",
  color: kind === "primary" || kind === "go" ? "#ffffff" : kind === "danger" ? "#b91c1c" : "#0f172a"
});
const off = (disabled: boolean): CSSProperties => (disabled ? { opacity: 0.45, cursor: "not-allowed" } : {});

function fmtNum(n: number | null | undefined): string {
  if (n === null || n === undefined) return "-";
  if (n >= 10000) return `${(n / 10000).toFixed(n >= 100000 ? 0 : 1)}만`;
  return new Intl.NumberFormat("ko-KR").format(n);
}

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function useBusy() {
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const run = useCallback(async <T,>(key: string, fn: () => Promise<T>, okText?: string): Promise<T | null> => {
    setBusy(key);
    setMsg(null);
    try {
      const r = await fn();
      if (okText) setMsg({ ok: true, text: okText });
      return r;
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
      return null;
    } finally {
      setBusy(null);
    }
  }, []);
  return { busy, msg, setMsg, run };
}

// 브라우저 확인창(confirm/prompt) 대신 '한 번 더 누르기' — 일부 앱 속 브라우저는 확인창이 안 떠서 버튼이 그냥 무시됐음
function useArm(ms = 4000) {
  const [armed, setArmed] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const arm = useCallback((key: string) => {
    setArmed(key);
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setArmed(null), ms);
  }, [ms]);
  const disarm = useCallback(() => setArmed(null), []);
  return { armed, arm, disarm };
}

function Msg({ msg }: { msg: { ok: boolean; text: string } | null }) {
  if (!msg) return null;
  return <p style={{ margin: "8px 0 0", fontSize: 12.5, color: msg.ok ? "#047857" : "#b91c1c", whiteSpace: "pre-wrap" }}>{msg.ok ? "✅ " : "⚠️ "}{msg.text}</p>;
}

/** 섹션 열기 + 그 자리로 이동 (접혀 있으면 펼침) */
export function openStep(id: string) {
  window.dispatchEvent(new CustomEvent("sh-open", { detail: id }));
  window.setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
}

function Step({ id, no, title, done, children, right, hint }: { id: string; no: string; title: string; done: boolean; children: ReactNode; right?: ReactNode; hint?: string }) {
  const [open, toggle, setOpen] = useFold(`step.${id}`);
  useEffect(() => {
    const h = (e: Event) => { if ((e as CustomEvent).detail === id) setOpen(true); };
    window.addEventListener("sh-open", h);
    return () => window.removeEventListener("sh-open", h);
  }, [id, setOpen]);
  return (
    <section id={id} style={{ ...card, borderLeft: `5px solid ${done ? "#10b981" : "#cbd5e1"}`, scrollMarginTop: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: open ? 8 : 0 }}>
        <h3 style={{ margin: 0, fontSize: 15.5, flex: "1 1 220px", minWidth: 0 }}>
          <button type="button" onClick={toggle} aria-expanded={open}
            style={{ background: "none", border: "none", padding: 0, font: "inherit", cursor: "pointer", textAlign: "left", color: "inherit" }}>
            <span style={{ color: done ? "#059669" : "#64748b" }}>{no}{done ? " ✓" : ""}</span> {title}
          </button>
        </h3>
        {open && right}
        <button type="button" onClick={toggle} aria-expanded={open}
          style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 999, padding: "2px 10px", fontSize: 12, fontWeight: 800, color: "#475569", cursor: "pointer", whiteSpace: "nowrap" }}>
          {open ? "▲ 접기" : "▼ 펼치기"}
        </button>
      </div>
      {open && hint && <p style={{ ...small, margin: "0 0 10px" }}>{hint}</p>}
      {open && children}
    </section>
  );
}

function TaskProgress({ task }: { task?: ShoppingTask }) {
  if (!task) return null;
  const color = task.status === "error" ? "#b91c1c" : task.status === "done" ? "#047857" : "#0369a1";
  return (
    <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 10, padding: "8px 10px", margin: "8px 0", fontSize: 12.5 }}>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        {task.steps.map((s, i) => (
          <span key={i} style={{ color: s.status === "done" ? "#047857" : s.status === "running" ? "#0369a1" : s.status === "error" ? "#b91c1c" : "#94a3b8", fontWeight: s.status === "running" ? 800 : 600 }}>
            {s.status === "done" ? "✓" : s.status === "running" ? "⏳" : s.status === "error" ? "✗" : "○"} {s.label}
          </span>
        ))}
      </div>
      {(task.message || task.error) && <div style={{ marginTop: 5, color }}>{task.status === "error" ? `⚠️ ${task.error}` : task.message}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// ① 해외 리서치 — 지금 해외에서 터지는 쇼핑 쇼츠 찾기 (가장 중요한 단계)
// 결과는 이 컴퓨터 브라우저에 남겨 둬서 새로고침해도 그대로 (상품 고르기 전 단계라 캠페인과 별개)
// ---------------------------------------------------------------------------
const RESEARCH_KEY = "shorts_auto_shopping_research_v1";

interface ResearchMemo {
  readonly at: string;
  readonly label: string;
  readonly candidates: ShortsCandidate[];
}

function loadResearch(): ResearchMemo | null {
  try {
    const raw = window.localStorage.getItem(RESEARCH_KEY);
    return raw ? (JSON.parse(raw) as ResearchMemo) : null;
  } catch {
    return null;
  }
}

function saveResearch(m: ResearchMemo): void {
  try { window.localStorage.setItem(RESEARCH_KEY, JSON.stringify(m)); } catch { /* 저장 못 해도 화면엔 보임 */ }
}

function LookupCard({ found, campaign, busy, armed, onNew, onCurrent, onClose, refMode }: {
  refMode?: boolean;
  found: LookupResult;
  campaign: ShoppingCampaign | null;
  busy: boolean;
  armed: boolean;
  onNew: (body: { candidate?: ShortsCandidate }, product?: { name: string; keyword: string; keyword_en: string }) => void;
  onCurrent: (body: { candidate?: ShortsCandidate }) => void;
  onClose: () => void;
}) {
  const c = found.candidate;
  const srcLabel = c.source === "tiktok" ? "틱톡" : c.source === "instagram" ? "릴스" : c.source === "youtube" ? "유튜브" : "링크";
  return (
    <div style={{ ...card, borderColor: "#fb923c", borderWidth: 2, marginBottom: 12, display: "flex", gap: 12, flexWrap: "wrap" }}>
      {c.thumbnail_url && <a href={c.url} target="_blank" rel="noreferrer"><img src={c.thumbnail_url} alt="" style={{ width: 170, borderRadius: 8, objectFit: "cover" }} /></a>}
      <div style={{ flex: "1 1 300px", display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
          <strong style={{ fontSize: 13.5 }}>[{srcLabel}] {c.title}</strong>
          <button type="button" style={{ ...btn(), padding: "1px 8px", fontSize: 12 }} onClick={onClose}>✕</button>
        </div>
        <div style={{ fontSize: 12, display: "flex", gap: 10, flexWrap: "wrap", color: "#475569" }}>
          {c.channel_name && <span>{c.channel_name}</span>}
          {c.duration_seconds > 0 && <span>{c.duration_seconds}초</span>}
          {c.view_count > 0 && <span>👁 {fmtNum(c.view_count)}</span>}
          {c.views_per_day > 0 && <span style={{ color: "#c2410c", fontWeight: 800 }}>📈 하루 {fmtNum(c.views_per_day)}</span>}
          {c.vs_ratio !== null && c.vs_ratio !== undefined && <span>🎯 ×{c.vs_ratio.toFixed(1)}</span>}
          {c.days_since ? <span>{c.days_since}일 전</span> : null}
          <a href={c.url} target="_blank" rel="noreferrer">원본 열기</a>
        </div>
        {found.warnings.map((w, i) => <div key={i} style={{ fontSize: 12, color: "#b45309" }}>⚠️ {w}</div>)}
        <div style={{ fontSize: 12.5, fontWeight: 800, marginTop: 4 }}>🛍️ 이 영상의 상품 (제목·설명으로 추정 — 쿠팡에서 실제 모양을 꼭 확인하세요)</div>
        {found.products.length === 0 && <div style={small}>{found.note || "상품을 찾지 못했어요. 영상을 보고 상품 이름을 직접 적어 주세요."}</div>}
        {found.products.map((p, i) => (
          <div key={i} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", background: "#f8fafc", borderRadius: 8, padding: "6px 8px" }}>
            <span style={{ fontSize: 13, fontWeight: 700, flex: "1 1 160px" }}>
              {p.name_ko} <span style={{ ...small, fontWeight: 400 }}>· 검색어 "{p.keyword_ko}"{p.confidence ? ` · 확신 ${Math.round(p.confidence * 100)}%` : ""}</span>
            </span>
            <a style={{ ...btn(), textDecoration: "none", padding: "4px 9px", fontSize: 12 }} href={`https://www.coupang.com/np/search?q=${encodeURIComponent(p.keyword_ko)}`} target="_blank" rel="noreferrer">🛒 쿠팡에서 검색</a>
            {!refMode && <button type="button" style={{ ...btn("go"), padding: "4px 9px", fontSize: 12 }} disabled={busy}
              onClick={() => onNew({ candidate: c }, { name: p.name_ko, keyword: p.keyword_ko, keyword_en: p.keyword_en })}>＋ 이 상품으로 시작</button>}
          </div>
        ))}
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 2 }}>
          <button type="button" style={{ ...btn(), fontSize: 12 }} disabled={busy} onClick={() => onNew({ candidate: c })}>{refMode ? "📼 레퍼런스로" : "＋ 새 상품으로 (이름 직접)"}</button>
          {campaign && (
            <button type="button" style={{ ...btn(armed ? "danger" : "plain"), fontSize: 12 }} disabled={busy} onClick={() => onCurrent({ candidate: c })}>
              {armed ? "한 번 더 누르면 가이드를 바꿔요" : `📌 '${campaign.name}' 의 가이드로`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function ResearchStep({ campaign, startNew, onChange, onPickUrl }: {
  campaign: ShoppingCampaign | null;
  startNew: (name: string) => Promise<string | null>;
  onChange: (c: ShoppingCampaign) => void;
  /** 🛍️ 쇼츠: 영상을 고르면 주소만 📼 레퍼런스 영상으로 넘김 (가이드 분석·상품 없음) */
  onPickUrl?: (url: string) => void;
}) {
  const newLabel = onPickUrl ? "📼 레퍼런스로" : "＋ 새 상품으로";
  const [opts, setOpts] = useState<SearchOptions | null>(null);
  const [mode, setMode] = useState<"keyword" | "trending">("keyword");
  const [keyword, setKeyword] = useState("amazon finds");
  const [region, setRegion] = useState("US");
  const [days, setDays] = useState(7);
  const [maxDuration, setMaxDuration] = useState(60);
  const [minViews, setMinViews] = useState(100000);
  const [order, setOrder] = useState("views_per_day");
  const [memo, setMemo] = useState<ResearchMemo | null>(() => loadResearch());
  const [sweep, setSweep] = useState<string | null>(null);
  const [linkUrl, setLinkUrl] = useState("");
  const [found, setFound] = useState<LookupResult | null>(null);
  const { busy, msg, setMsg, run } = useBusy();
  const { armed, arm, disarm } = useArm();
  const usedUrl = campaign?.guide?.url ?? "";

  async function lookupLink() {
    if (!linkUrl.trim()) return;
    setFound(null);
    const r = await run("lookup", () => shoppingApi.lookup(linkUrl.trim()));
    if (r) setFound(r);
  }

  useEffect(() => {
    shoppingApi.searchOptions().then(setOpts).catch(() => undefined);
  }, []);
  const lang = opts?.regions.find((r) => r.code === region)?.language ?? "en";
  const chips = opts?.keywords[lang.startsWith("ja") ? "ja" : lang.startsWith("ko") ? "ko" : "en"] ?? [];
  const regionName = opts?.regions.find((r) => r.code === region)?.name ?? region;

  function keep(label: string, cands: ShortsCandidate[]) {
    const m = { at: new Date().toISOString(), label, candidates: cands };
    setMemo(m);
    saveResearch(m);
  }
  const params = (kw: string) => ({ mode, keyword: kw, region, days, max_duration: maxDuration, min_views: minViews, max_results: 30, order });

  async function search() {
    const r = await run("search", () => shoppingApi.search(params(keyword)));
    if (r && order === "views_per_day") r.candidates.sort((x, y) => y.views_per_day - x.views_per_day);
    if (r) keep(mode === "keyword" ? `${regionName} · "${keyword}" · 최근 ${days}일` : `${regionName} · 인기 급상승`, r.candidates);
  }

  // 추천 키워드를 한 번에 훑어서 합치고 하루 조회수 순으로 정렬 (같은 영상은 하나만)
  async function sweepAll() {
    const kws = chips.slice(0, 6);
    if (!kws.length) return;
    setMsg(null);
    const seen = new Map<string, ShortsCandidate>();
    try {
      for (let i = 0; i < kws.length; i++) {
        setSweep(`${i + 1}/${kws.length} "${kws[i]}" 찾는 중…`);
        try {
          const r = await shoppingApi.search({ ...params(kws[i]), mode: "keyword" });
          r.candidates.forEach((c) => { if (!seen.has(c.video_id)) seen.set(c.video_id, c); });
        } catch {
          /* 키워드 하나 실패해도 계속 */
        }
      }
      const all = Array.from(seen.values()).sort((a, b) => b.views_per_day - a.views_per_day);
      keep(`${regionName} · 추천 키워드 ${kws.length}개 전체 · 최근 ${days}일`, all);
      setMsg({ ok: true, text: `${all.length}개를 찾았어요 (하루 조회수 순)` });
    } finally {
      setSweep(null);
    }
  }

  async function pickNew(body: { candidate?: ShortsCandidate; url?: string; title?: string },
                         product?: { name: string; keyword: string; keyword_en: string }) {
    if (onPickUrl) {
      onPickUrl(body.candidate?.url ?? body.url ?? "");
      setFound(null);
      return;
    }
    // 이름은 묻지 않음 — 가이드 분석이 끝나면 분석한 상품명으로 바뀜 (✏️ 로 언제든 변경)
    const name = product?.name || "새 상품";
    const id = await startNew(name);
    if (!id) return;
    let r = await run("guide", () => shoppingApi.saveGuide(id, body), "새 상품으로 시작했어요 — ② 가이드 분석이 자동으로 이어져요");
    if (r && product) {
      // 링크에서 추정한 상품 이름·쿠팡 검색어를 ③ 상품 정보에 미리 넣어 둠
      r = (await run("prod", () => shoppingApi.saveProduct(id, { name: product.name, keyword: product.keyword, keyword_en: product.keyword_en }, true),
        "새 상품으로 시작했어요 — 상품명·쿠팡 검색어를 임시로 채웠고, 가이드 분석이 끝나면 더 정확하게 바뀌어요")) ?? r;
    }
    if (r) {
      onChange(r);
      setFound(null);
      window.setTimeout(() => openStep("sh-guide"), 200);
    }
  }
  async function pickCurrent(body: { candidate?: ShortsCandidate; url?: string; title?: string }, key = "cur") {
    if (!campaign) return;
    if (campaign.guide && armed !== key) {
      arm(key);  // 한 번 더 누르면 바꿈
      return;
    }
    disarm();
    const r = await run("guide", () => shoppingApi.saveGuide(campaign.campaign_id, body),
      `'${campaign.name}' 의 가이드를 바꿨어요 — ② 가이드 분석이 자동으로 다시 돌아요`);
    if (r) {
      onChange(r);
      window.setTimeout(() => openStep("sh-guide"), 200);
    }
  }

  const results = memo?.candidates ?? [];
  const searching = busy === "search" || sweep !== null;
  return (
    <Step id="sh-research" no="①" title="해외 리서치 — 지금 해외에서 터지는 쇼핑 쇼츠" done={results.length > 0 || Boolean(campaign?.guide)}
      hint="하루 조회수가 높은 = 지금 뜨는 상품이에요. 마음에 드는 영상을 '＋ 새 상품으로'를 누르면 그 상품의 작업이 시작돼요. 가져오는 건 구조(훅·장면 순서·길이)뿐, 영상은 쓰지 않아요.">
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", background: "#fff7ed", border: "1px solid #fed7aa", borderRadius: 10, padding: 10, marginBottom: 10 }}>
        <strong style={{ fontSize: 13 }}>🔗 링크로 찾기</strong>
        <input style={{ ...input, flex: "1 1 320px" }} placeholder="유튜브·틱톡·릴스 영상 주소를 붙여 넣으세요 → 무슨 상품인지 찾아 드려요"
          value={linkUrl} onChange={(e) => setLinkUrl(e.target.value)} onKeyDown={(e) => e.key === "Enter" && void lookupLink()}
          onPaste={(e) => { const t = e.clipboardData.getData("text"); if (/^\s*(https?:\/\/|www\.)/.test(t)) { e.preventDefault(); setLinkUrl(t.trim()); window.setTimeout(() => void (async () => { setFound(null); const r = await run("lookup", () => shoppingApi.lookup(t.trim())); if (r) setFound(r); })(), 0); } }} />
        <button type="button" style={{ ...btn("go"), ...off(!linkUrl.trim() || busy === "lookup") }} disabled={!linkUrl.trim() || busy === "lookup"} onClick={() => void lookupLink()}>
          {busy === "lookup" ? "⏳ 영상·상품 찾는 중…" : "🔍 상품 찾기"}
        </button>
      </div>
      {found && <LookupCard found={found} campaign={campaign} busy={!!busy} armed={armed === "lookup"} onNew={pickNew} refMode={Boolean(onPickUrl)}
        onCurrent={(b) => void pickCurrent(b, "lookup")} onClose={() => setFound(null)} />}
      <div style={{ display: "flex", gap: 6, marginBottom: 8, flexWrap: "wrap" }}>
        <button type="button" style={btn(mode === "keyword" ? "primary" : "plain")} onClick={() => setMode("keyword")}>🔎 키워드로</button>
        <button type="button" style={btn(mode === "trending" ? "primary" : "plain")} onClick={() => setMode("trending")}>📈 나라별 인기 급상승</button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))", gap: 8, alignItems: "end" }}>
        {mode === "keyword" && (
          <label style={{ ...label, gridColumn: "span 2" }}>키워드
            <input style={input} value={keyword} onChange={(e) => setKeyword(e.target.value)} onKeyDown={(e) => e.key === "Enter" && void search()} />
          </label>
        )}
        <label style={label}>나라
          <select style={input} value={region} onChange={(e) => setRegion(e.target.value)}>
            {(opts?.regions ?? [{ code: "US", name: "미국", language: "en" }]).map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
          </select>
        </label>
        {mode === "keyword" && (
          <label style={label}>기간
            <select style={input} value={days} onChange={(e) => setDays(Number(e.target.value))}>
              <option value={7}>최근 7일</option><option value={14}>최근 14일</option><option value={30}>최근 30일</option>
            </select>
          </label>
        )}
        <label style={label}>길이
          <select style={input} value={maxDuration} onChange={(e) => setMaxDuration(Number(e.target.value))}>
            <option value={15}>15초 이하</option><option value={30}>30초 이하</option><option value={60}>60초 이하</option>
          </select>
        </label>
        <label style={label}>최소 조회수
          <select style={input} value={minViews} onChange={(e) => setMinViews(Number(e.target.value))}>
            <option value={0}>제한 없음</option><option value={100000}>10만+</option><option value={500000}>50만+</option><option value={1000000}>100만+</option>
          </select>
        </label>
        <label style={label}>정렬
          <select style={input} value={order} onChange={(e) => setOrder(e.target.value)}>
            <option value="views_per_day">하루 평균 조회수</option><option value="views">총 조회수</option><option value="ratio">구독자 대비</option>
          </select>
        </label>
        <button type="button" style={{ ...btn("go"), ...off(searching) }} disabled={searching} onClick={() => void search()}>
          {busy === "search" ? "⏳ 찾는 중…" : mode === "keyword" ? "🔥 주간 베스트 찾기" : "📈 인기 급상승"}
        </button>
      </div>
      {mode === "keyword" && chips.length > 0 && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8, alignItems: "center" }}>
          {chips.map((k) => <button key={k} type="button" onClick={() => setKeyword(k)} style={{ ...btn(), padding: "3px 9px", fontSize: 12, fontWeight: 600, background: k === keyword ? "#ecfeff" : "#fff" }}>{k}</button>)}
          <button type="button" style={{ ...btn("primary"), padding: "4px 10px", fontSize: 12, ...off(searching) }} disabled={searching} onClick={() => void sweepAll()}>
            {sweep ?? `⚡ 추천 키워드 ${Math.min(6, chips.length)}개 한 번에 훑기`}
          </button>
        </div>
      )}
      <Msg msg={busy ? null : msg} />

      {results.length > 0 && (
        <>
          <div style={{ ...small, margin: "12px 0 6px", display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
            <span>📋 {memo?.label} — {results.length}개 · {memo ? new Date(memo.at).toLocaleString("ko-KR") : ""} (새로고침해도 남아 있어요)</span>
            <button type="button" style={{ ...btn(), padding: "2px 8px", fontSize: 11.5 }} onClick={() => { setMemo(null); try { window.localStorage.removeItem(RESEARCH_KEY); } catch { /* 무시 */ } }}>지우기</button>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: 10 }}>
            {results.map((c, i) => {
              const used = usedUrl && (usedUrl.includes(c.video_id));
              return (
                <div key={c.video_id} style={{ ...card, padding: 8, display: "flex", flexDirection: "column", gap: 6, borderColor: used ? "#10b981" : "#e2e8f0", borderWidth: used ? 2 : 1 }}>
                  <a href={c.url} target="_blank" rel="noreferrer" style={{ position: "relative" }}>
                    <img src={c.thumbnail_url || undefined} alt="" style={{ width: "100%", borderRadius: 8, aspectRatio: "16/9", objectFit: "cover", background: "#e2e8f0" }} />
                    {i < 3 && order === "views_per_day" && <span style={{ position: "absolute", top: 4, left: 4, background: "#c2410c", color: "#fff", fontSize: 11, fontWeight: 800, borderRadius: 6, padding: "1px 6px" }}>TOP {i + 1}</span>}
                  </a>
                  <div style={{ fontSize: 12.5, fontWeight: 700, lineHeight: 1.35, maxHeight: 52, overflow: "hidden" }}>{c.title}</div>
                  <div style={small}>{c.channel_name} · {c.duration_seconds}초 · {c.days_since}일 전</div>
                  <div style={{ fontSize: 12, display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <span>👁 {fmtNum(c.view_count)}</span>
                    <span style={{ color: "#c2410c", fontWeight: 800 }}>📈 하루 {fmtNum(c.views_per_day)}</span>
                    {c.vs_ratio !== null && <span title="구독자 대비 조회수">🎯 ×{c.vs_ratio.toFixed(1)}</span>}
                  </div>
                  {used ? <span style={{ fontSize: 12, color: "#047857", fontWeight: 800 }}>✓ 지금 상품의 가이드</span> : (
                    <div style={{ display: "flex", gap: 5 }}>
                      <button type="button" style={{ ...btn("go"), flex: 1, padding: "6px 8px", fontSize: 12.5 }} disabled={!!busy} onClick={() => void pickNew({ candidate: c })}>{newLabel}</button>
                      {campaign && (
                        <button type="button" title={`'${campaign.name}' 의 가이드로`} disabled={!!busy} onClick={() => void pickCurrent({ candidate: c }, c.video_id)}
                          style={{ ...btn(armed === c.video_id ? "danger" : "plain"), padding: "6px 8px", fontSize: 12, background: armed === c.video_id ? "#fef2f2" : "#fff" }}>
                          {armed === c.video_id ? "한 번 더 → 가이드 교체" : "📌 지금 상품"}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}

    </Step>
  );
}

// ---------------------------------------------------------------------------
// ② 가이드 분석 — 고른 영상의 구조·상품을 자동 분석
// ---------------------------------------------------------------------------
function GuideStep({ campaign, onChange }: { campaign: ShoppingCampaign; onChange: (c: ShoppingCampaign) => void }) {
  const { busy, msg, run } = useBusy();
  const g = campaign.guide;
  const task = campaign.tasks?.guide;
  return (
    <Step id="sh-guide" no="②" title="가이드 분석" done={Boolean(g && campaign.analysis)}
      hint="고른 영상을 받아쓰고 훅·장면 순서·설득 흐름·상품을 자동으로 분석해요. 결과는 ⑤ 기획에 쓰여요.">
      {!g ? <p style={small}>① 해외 리서치에서 영상을 고르면 여기서 자동으로 분석돼요.</p> : (
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
          {g.thumbnail_url && <img src={g.thumbnail_url} alt="" style={{ width: 150, borderRadius: 8, objectFit: "cover" }} />}
          <div style={{ flex: "1 1 260px", fontSize: 13 }}>
            <strong>{g.title}</strong>
            <div style={small}>
              {g.channel_name ?? g.source} {g.duration_seconds ? `· ${g.duration_seconds}초` : ""} {g.view_count ? `· 👁 ${fmtNum(g.view_count)}` : ""}{" "}
              {g.views_per_day ? `· 하루 ${fmtNum(g.views_per_day)}` : ""} · <a href={g.url} target="_blank" rel="noreferrer">원본 열기</a>
            </div>
            <TaskProgress task={task} />
            {task?.status !== "running" && (
              <button type="button" style={{ ...btn(), padding: "4px 9px", fontSize: 12 }} disabled={!!busy}
                onClick={async () => { const r = await run("auto", () => shoppingApi.guideAuto(campaign.campaign_id)); if (r) onChange(r); }}>
                ↻ 분석 다시
              </button>
            )}
          </div>
        </div>
      )}
      {campaign.analysis && campaign.product.name && (
        <div style={{ marginTop: 10, fontSize: 13, background: "#ecfdf5", border: "1px solid #a7f3d0", borderRadius: 8, padding: "7px 10px" }}>
          🤖 분석한 상품: <strong>{campaign.product.name}</strong>
          {campaign.product.category ? <span style={small}> · {campaign.product.category}</span> : null}
          {campaign.product.keyword ? <span style={small}> · 쿠팡 검색어 "{campaign.product.keyword}"</span> : null}
          <span style={small}> → ③ 상품 정보에 채웠어요</span>
          {campaign.product_check && <span style={{ fontSize: 12, color: "#b91c1c", fontWeight: 700 }}> · ⚠️ 예전 상품의 쿠팡 링크·가격이 남아 있어요 (③ 확인)</span>}
          {campaign.product.keyword && (
            <a style={{ ...btn(), textDecoration: "none", padding: "2px 8px", fontSize: 12, marginLeft: 8 }} href={`https://www.coupang.com/np/search?q=${encodeURIComponent(campaign.product.keyword)}`} target="_blank" rel="noreferrer">🛒 쿠팡에서 검색</a>
          )}
        </div>
      )}
      {(() => {
        const gc = ((campaign.analysis?.cuts as GuideCut[] | undefined) ?? []).filter((c) => c.seconds > 0);
        if (!gc.length) return null;
        const total = gc.reduce((x, c) => x + c.seconds, 0);
        return (
          <div style={{ marginTop: 10 }}>
            <div style={{ fontSize: 12.5, fontWeight: 800, marginBottom: 4 }}>🎞️ 가이드 컷 구성 — {gc.length}컷 · {total.toFixed(1)}초 (⑤ 복제형 기획의 뼈대)</div>
            <div style={{ display: "flex", gap: 2, borderRadius: 8, overflow: "hidden" }}>
              {gc.map((c, k) => (
                <div key={k} title={`${c.screen} / ${c.camera} ${c.action} / 말: ${c.speech || "없음"}`}
                  style={{ flex: `${c.seconds} 0 0`, minWidth: 54, background: ["#0f766e", "#0369a1", "#7c3aed", "#c2410c", "#be185d", "#4d7c0f", "#a16207", "#334155"][k % 8], color: "#fff", padding: "5px 6px", fontSize: 11 }}>
                  <div style={{ fontWeight: 800 }}>컷{k + 1} · {c.seconds.toFixed(1)}초</div>
                  <div style={{ opacity: 0.9, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{c.role || "-"} · {c.screen || c.camera || ""}</div>
                </div>
              ))}
            </div>
          </div>
        );
      })()}
      <ReferenceBlock campaign={campaign} onChange={onChange} />
      {campaign.analysis_markdown && (
        <details style={{ marginTop: 10 }}>
          <summary style={{ cursor: "pointer", fontSize: 13, fontWeight: 700 }}>📊 분석 결과 보기</summary>
          <pre style={{ whiteSpace: "pre-wrap", fontSize: 12.5, background: "#f8fafc", borderRadius: 8, padding: 10, maxHeight: 320, overflow: "auto" }}>{campaign.analysis_markdown}</pre>
        </details>
      )}
      <Msg msg={busy ? null : msg} />
    </Step>
  );
}

// ---------------------------------------------------------------------------
// ② 📦 가이드 참고 파일 (원본·화면만·소리만·컷 조각·자막 원문/번역) — 참고용, 결과물에 안 들어감
// ---------------------------------------------------------------------------
function ReferenceBlock({ campaign, onChange }: { campaign: ShoppingCampaign; onChange: (c: ShoppingCampaign) => void }) {
  const ref = campaign.reference;
  const { armed, arm, disarm } = useArm();
  const [cut, setCut] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const id = campaign.campaign_id;
  const gc = ((campaign.analysis?.cuts as GuideCut[] | undefined) ?? []).filter((c) => c.seconds > 0);
  const hasText = gc.some((c) => c.speech_original || c.onscreen_original);
  if (!ref && !hasText) {
    return campaign.analysis && gc.length ? (
      <div style={{ ...small, marginTop: 8 }}>📦 참고 파일(원본·화면만·소리만·컷 조각·자막 원문/번역)은 아직 없어요 — ↻ 분석 다시를 누르면 만들어져요.</div>
    ) : null;
  }
  const f = ref?.files ?? {};
  const url = (p: string) => shoppingApi.fileUrl(id, p, ref?.created_at);
  const name = (p: string) => p.split("/").pop() ?? p;
  const link = (p: string | undefined, label: string) =>
    p ? <a key={p} href={url(p)} download={name(p)} style={{ ...btn(), textDecoration: "none", padding: "3px 9px", fontSize: 12 }}>{label}</a> : null;
  const lang = ref ? (ref.korean ? "한국어 원본 (번역 없음)" : ref.language ? `${ref.language} 원본 → 🇰🇷 번역 ${ref.translated ? "함께 저장" : "못 함"}` : "") : "";
  return (
    <details style={{ marginTop: 10 }} open>
      <summary style={{ cursor: "pointer", fontSize: 13, fontWeight: 700 }}>
        📦 참고 파일 — 원본 · 화면만 · 소리만 · 컷 조각 · 자막 원문/번역 {lang ? <span style={small}>· {lang}</span> : null}
      </summary>
      <div style={{ ...small, margin: "4px 0 6px" }}>참고용이에요. 원본 화면·소리·자막은 결과물에 들어가지 않고, 우리 영상은 구조만 따라 새로 만들어요.</div>
      {ref && (
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "flex-start" }}>
          {f.original && (
            <video src={url(cut !== null && ref.cuts[cut] ? ref.cuts[cut] : f.original)} controls preload="metadata"
              style={{ width: 170, aspectRatio: "9/16", background: "#000", borderRadius: 8 }} />
          )}
          <div style={{ flex: "1 1 260px", display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
            <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
              {link(f.original, "🎬 원본")}
              {link(f.video_only, "🖼️ 화면만")}
              {link(f.audio, "🔊 소리만")}
              {link(f.subtitles_original, "💬 원문 자막 .srt")}
              {link(f.subtitles_ko, "🇰🇷 번역 자막 .srt")}
              {link(f.onscreen_text, "🔤 화면 글자 .json")}
              {(f.cc ?? []).map((p) => link(p, `📝 유튜브 자막 ${name(p).replace(/^cc\./, "")}`))}
            </div>
            {f.audio && <audio src={url(f.audio)} controls preload="none" style={{ height: 30, width: "100%", maxWidth: 360 }} />}
            {ref.cuts.some(Boolean) && (
              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", alignItems: "center" }}>
                <span style={small}>▶ 컷 조각:</span>
                <button type="button" style={{ ...btn(cut === null ? "primary" : undefined), padding: "2px 8px", fontSize: 11.5 }} onClick={() => setCut(null)}>전체</button>
                {ref.cuts.map((p, k) => p ? (
                  <span key={p} style={{ display: "inline-flex" }}>
                    <button type="button" style={{ ...btn(cut === k ? "primary" : undefined), padding: "2px 8px", fontSize: 11.5 }} onClick={() => setCut(k)}>컷{k + 1}</button>
                  </span>
                ) : null)}
              </div>
            )}
            <div>
              <button type="button" style={{ ...btn(), padding: "3px 9px", fontSize: 12, color: "#b91c1c", borderColor: "#fca5a5" }} disabled={busy}
                onClick={async () => {
                  if (armed !== "delref") { arm("delref"); return; }
                  disarm();
                  setBusy(true);
                  try { onChange(await shoppingApi.deleteReference(id)); } finally { setBusy(false); }
                }}>
                {armed === "delref" ? "한 번 더 누르면 지워요 (컷 분석·번역 글자는 남음)" : "🗑️ 참고 파일 지우기"}
              </button>
            </div>
          </div>
        </div>
      )}
      {hasText && (
        <div style={{ overflowX: "auto", marginTop: 8 }}>
          <table style={{ borderCollapse: "collapse", fontSize: 12, width: "100%", minWidth: 560 }}>
            <thead>
              <tr style={{ background: "#f1f5f9" }}>
                {["컷", "말 원문", "🇰🇷 말 번역", "화면 글자 원문", "🇰🇷 화면 글자 번역"].map((h) => (
                  <th key={h} style={{ textAlign: "left", padding: "4px 6px", borderBottom: "1px solid #e2e8f0", whiteSpace: "nowrap" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {gc.map((c, k) => (
                <tr key={k} style={{ borderBottom: "1px solid #f1f5f9", verticalAlign: "top" }}>
                  <td style={{ padding: "4px 6px", whiteSpace: "nowrap" }}>
                    {ref?.cuts[k] ? <button type="button" style={{ ...btn(), padding: "1px 6px", fontSize: 11 }} onClick={() => setCut(k)}>▶ {k + 1}</button> : k + 1}
                    <div style={small}>{c.t0.toFixed(1)}~{c.t1.toFixed(1)}초</div>
                  </td>
                  <td style={{ padding: "4px 6px", color: "#64748b" }}>{c.speech_original || "—"}</td>
                  <td style={{ padding: "4px 6px", fontWeight: 600 }}>{c.speech_ko && c.speech_ko !== c.speech_original ? c.speech_ko : c.speech_original ? "(같음)" : "—"}</td>
                  <td style={{ padding: "4px 6px", color: "#64748b" }}>{c.onscreen_original || "—"}{c.onscreen_original && c.text_position ? <span style={small}> ({c.text_position})</span> : null}</td>
                  <td style={{ padding: "4px 6px", fontWeight: 600 }}>{c.onscreen_ko && c.onscreen_ko !== c.onscreen_original ? c.onscreen_ko : c.onscreen_original ? "(같음)" : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}

// ---------------------------------------------------------------------------
// 🔎 특징 정보 — 뽑은 후보에서 3~5개 골라 저장 (⑤ 기획이 대사에 쓸 사실)
// ---------------------------------------------------------------------------
function FeaturesBlock({ campaign, onChange, busy, error, onExtract }: {
  campaign: ShoppingCampaign; onChange: (c: ShoppingCampaign) => void; busy: boolean; error: string | null; onExtract: () => void;
}) {
  const saved = [...(campaign.product.features ?? [])];
  const cands = campaign.feature_candidates ?? [];
  const [picked, setPicked] = useState<string[]>(saved);
  const [extra, setExtra] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const savedKey = saved.join("\n");
  useEffect(() => { setPicked(saved); /* 서버 값이 바뀌면 다시 맞춤 */ // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [campaign.campaign_id, savedKey]);
  const all = [...cands.map((c) => c.text), ...saved.filter((t) => !cands.some((c) => c.text === t))];
  const toggle = (t: string) => setPicked((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]));
  const dirty = picked.join("\n") !== savedKey;
  async function saveNow(list: string[]) {
    try {
      onChange(await shoppingApi.saveFeatures(campaign.campaign_id, list));
      setMsg("저장됨 ✓ — ⑤ 기획이 이 특징 안의 사실로 대사를 써요");
      window.setTimeout(() => setMsg(null), 2500);
    } catch (e) {
      setMsg(`⚠️ ${e instanceof Error ? e.message : "저장 실패"}`);
    }
  }
  const n = picked.length;
  return (
    <div style={{ marginTop: 12, border: "1px solid #99f6e4", background: "#f0fdfa", borderRadius: 10, padding: "10px 12px" }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <strong style={{ fontSize: 13.5, color: "#0f766e" }}>특징 정보</strong>
        <span style={{ ...small }}>⑤ 기획이 대사·카피에 쓸 사실 — 3~5개 고르기 추천</span>
        <span style={{ marginLeft: "auto", fontSize: 12, fontWeight: 700, color: n >= 3 && n <= 5 ? "#047857" : "#b45309" }}>{n}개 선택{n > 0 && (n < 3 || n > 5) ? " (3~5개 추천)" : ""}</span>
      </div>
      {all.length === 0 ? (
        <div style={{ ...small, margin: "8px 0" }}>
          아직 없어요 — 위 <b>🔎 특징 뽑기</b>를 누르면 ② 가이드 받아쓰기·화면 글자·분석·메모에 실제로 나온 사실만 후보로 뽑아요.
          <button type="button" style={{ ...btn(), marginLeft: 8 }} disabled={busy} onClick={onExtract}>{busy ? "⏳ 뽑는 중…" : "🔎 지금 뽑기"}</button>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 4, margin: "8px 0" }}>
          {all.map((t) => {
            const src = cands.find((c) => c.text === t)?.source;
            return (
              <label key={t} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, cursor: "pointer", padding: "3px 6px", borderRadius: 6, background: picked.includes(t) ? "#ccfbf1" : "transparent" }}>
                <input type="checkbox" checked={picked.includes(t)} onChange={() => toggle(t)} />
                <span style={{ fontWeight: picked.includes(t) ? 700 : 400 }}>{t}</span>
                {src && <span style={{ fontSize: 11, color: "#64748b", background: "#fff", border: "1px solid #e2e8f0", borderRadius: 6, padding: "0 5px" }}>근거: {src}</span>}
              </label>
            );
          })}
        </div>
      )}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <input style={{ ...input, flex: 1, minWidth: 220 }} value={extra} placeholder="직접 추가 (사실만) — 예) 대표 메뉴: 밀면·냉면"
          onChange={(e) => setExtra(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && extra.trim()) { setPicked((cur) => [...cur, extra.trim()]); setExtra(""); } }} />
        <button type="button" style={btn()} disabled={!extra.trim()} onClick={() => { setPicked((cur) => [...cur, extra.trim()]); setExtra(""); }}>＋ 추가</button>
        <button type="button" style={btn("primary")} disabled={!dirty} onClick={() => void saveNow(picked)}>💾 고른 특징 저장</button>
        {all.length > 0 && <button type="button" style={btn()} disabled={busy} onClick={onExtract}>{busy ? "⏳…" : "🔄 다시 뽑기"}</button>}
      </div>
      {(error || msg) && <div style={{ marginTop: 6, fontSize: 12.5, color: error || msg?.startsWith("⚠️") ? "#b91c1c" : "#047857" }}>{error ? `⚠️ ${error}` : msg}</div>}
      {saved.length > 0 && !dirty && <div style={{ ...small, marginTop: 4 }}>저장된 특징: {saved.join(" / ")}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// ③ 상품 정보 (칸에서 벗어나면 자동 저장)
// ---------------------------------------------------------------------------
function ProductStep({ campaign, onChange }: { campaign: ShoppingCampaign; onChange: (c: ShoppingCampaign) => void }) {
  const [p, setP] = useState(campaign.product);
  const [saved, setSaved] = useState<string | null>(null);
  const [hint, setHint] = useState<string | null>(null);
  const focused = useRef<string | null>(null);
  const serverKey = JSON.stringify(campaign.product);
  // 서버 값(가이드 분석 결과 등)이 바뀌면 칸에 바로 반영 — 지금 입력 중인 칸만 그대로 둠
  useEffect(() => {
    setP((prev) => (focused.current ? { ...campaign.product, [focused.current]: prev[focused.current as keyof typeof prev] } : campaign.product));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [campaign.campaign_id, serverKey]);
  const autoKeys = new Set(campaign.product_auto ?? []);
  const fromAnalysis = Boolean(campaign.analysis);
  const withScheme = (u: string) => (u.trim() && !/^https?:\/\//i.test(u.trim()) ? `https://${u.trim()}` : u.trim());
  const partnersWrong = p.partners_url.trim() !== "" && !/^https?:\/\/(link\.coupang\.com|coupa\.ng)\//i.test(withScheme(p.partners_url));
  const q = (p.keyword || p.name).trim();
  const [featBusy, setFeatBusy] = useState(false);
  const [featErr, setFeatErr] = useState<string | null>(null);
  async function extractFeatures() {
    setFeatBusy(true);
    setFeatErr(null);
    try {
      if (p.name !== campaign.product.name || p.notes !== campaign.product.notes) {
        onChange(await shoppingApi.saveProduct(campaign.campaign_id, { name: p.name, notes: p.notes }));
      }
      onChange(await shoppingApi.extractFeatures(campaign.campaign_id));
    } catch (e) {
      setFeatErr(e instanceof Error ? e.message : "특징을 뽑지 못했어요");
    } finally {
      setFeatBusy(false);
    }
  }
  async function save(k: keyof typeof p) {
    if (k === "features") return;
    if (p[k] === campaign.product[k]) return;
    const value = k === "coupang_url" || k === "partners_url" ? withScheme(p[k]) : p[k];
    try {
      onChange(await shoppingApi.saveProduct(campaign.campaign_id, { [k]: value }));
      setSaved(`저장됨 ✓`);
      window.setTimeout(() => setSaved(null), 1500);
    } catch (e) {
      setSaved(`⚠️ ${e instanceof Error ? e.message : "저장 실패"}`);
    }
  }
  const field = (k: keyof typeof p, title: string, ph = "", wide = false) => (
    <label style={{ ...label, gridColumn: wide ? "span 2" : undefined }}>
      <span>{title}{autoKeys.has(k) && (
        <span title={fromAnalysis ? "② 가이드 분석 결과로 채웠어요 — 고치면 그 값이 유지돼요" : "링크에서 추정한 임시 값 — 가이드 분석이 끝나면 바뀌어요"}
          style={{ marginLeft: 6, fontSize: 11, fontWeight: 700, color: fromAnalysis ? "#0369a1" : "#b45309", background: fromAnalysis ? "#e0f2fe" : "#fef3c7", borderRadius: 6, padding: "1px 6px" }}>
          {fromAnalysis ? "🤖 분석" : "⏳ 임시"}
        </span>
      )}</span>
      <input style={{ ...input, background: autoKeys.has(k) ? "#f0f9ff" : "#fff" }} value={p[k] ?? ""} placeholder={ph}
        onFocus={() => { focused.current = k; }}
        onChange={(e) => setP({ ...p, [k]: e.target.value })} onBlur={() => { focused.current = null; void save(k); }} />
    </label>
  );
  const done = Boolean(p.coupang_url && p.price);
  return (
    <Step id="sh-product" no="③" title="상품 정보 (쿠팡)" done={done} right={saved ? <span style={{ fontSize: 12, color: "#047857" }}>{saved}</span> : undefined}
      hint="칸에서 벗어나면 자동으로 저장돼요. 쿠팡 화면은 직접 보고 판단해 주세요 (API 를 받으면 자동으로 바꿀게요).">
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 10 }}>
        {field("name", "상품명 (영상·카피에 쓸 일반 명사)")}
        <div style={{ display: "flex", alignItems: "flex-end" }}>
          <button type="button" style={{ ...btn("primary"), background: "#0f766e" }} disabled={featBusy} onClick={() => void extractFeatures()}
            title="② 가이드 받아쓰기·컷별 말·화면 글자·가이드 분석·메모에 실제로 나온 사실만 특징 후보로 뽑아요">
            {featBusy ? "⏳ 특징 뽑는 중…" : "🔎 특징 뽑기 (팩트만)"}
          </button>
        </div>
        {field("keyword", "쿠팡 검색어", "가이드 분석이 끝나면 자동으로 채워져요")}
        {field("keyword_en", "영어 검색어 (해외 리서치용)", "가이드 분석이 끝나면 자동으로 채워져요")}
        {field("price", "가격", "직접 입력 — 예) 23,640원")}
      </div>
      {campaign.product_check && (
        <div style={{ margin: "10px 0", background: "#fef2f2", border: "1px solid #fca5a5", borderRadius: 10, padding: "9px 11px", fontSize: 13 }}>
          ⚠️ 가이드 분석 결과 상품이 바뀌었어요: <s style={{ color: "#64748b" }}>{campaign.product_check.old_name}</s> → <strong>{campaign.product_check.new_name}</strong>
          <div style={{ ...small, margin: "3px 0 7px" }}>아래 쿠팡 링크·파트너스 링크·가격은 예전 상품 것일 수 있어요. 새 상품으로 다시 찾아 넣어 주세요. ④ 상품 사진·⑤ 기획도 예전 상품 것이면 사진을 바꾸고 기획을 다시 만들어야 해요 (안 그러면 생성 영상에 예전 상품이 나와요).</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button type="button" style={btn("danger")} onClick={async () => {
              try { onChange(await shoppingApi.saveProduct(campaign.campaign_id, { coupang_url: "", partners_url: "", price: "" })); setHint("예전 링크·가격을 비웠어요. 🔍 쿠팡에서 검색으로 새 상품을 찾아 넣어 주세요."); } catch { /* 다음에 다시 */ }
            }}>🧹 예전 링크·가격 비우기</button>
            <button type="button" style={btn()} onClick={async () => { try { onChange(await shoppingApi.saveProduct(campaign.campaign_id, {})); } catch { /* 무시 */ } }}>같은 상품이에요, 그대로 둘게요</button>
          </div>
        </div>
      )}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "10px 0" }}>
        <a style={{ ...btn("primary"), textDecoration: "none" }} href={`https://www.coupang.com/np/search?q=${encodeURIComponent(q)}`} target="_blank" rel="noreferrer">🔍 쿠팡에서 검색</a>
        <button type="button" style={btn()} disabled={!p.coupang_url.trim()}
          onClick={async () => {
            const ok = await copyText(withScheme(p.coupang_url));
            window.open("https://partners.coupang.com/", "_blank", "noopener");
            setHint(`${ok ? "✅ 상품 링크를 복사했어요. " : ""}파트너스 [링크 생성 → 간편 링크 만들기]에 붙여 넣고, 나온 짧은 링크를 아래 칸에 붙여 넣으세요.`);
          }}>🔗 파트너스 링크 만들기</button>
      </div>
      {hint && <p style={{ margin: "0 0 8px", fontSize: 12.5, color: "#0f766e" }}>{hint}</p>}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 10 }}>
        {field("coupang_url", "쿠팡 상품 링크", "https://www.coupang.com/vp/products/…")}
        {field("partners_url", "쿠팡 파트너스 링크 (업로드 킷에 들어감)", "직접 붙여 넣기 — https://link.coupang.com/a/…")}
        <label style={{ ...label, gridColumn: "1 / -1" }}>메모 (사실만 — 기능·크기·구성. 기획 때 이 내용만 사실로 써요)
          <textarea style={{ ...input, minHeight: 50 }} value={p.notes} onFocus={() => { focused.current = "notes"; }} onChange={(e) => setP({ ...p, notes: e.target.value })} onBlur={() => { focused.current = null; void save("notes"); }}
            placeholder="예) FM/AM/SW 라디오, 블루투스, USB·TF 카드, 옆면 LED 손전등, 163×95×106mm" />
        </label>
      </div>
      <FeaturesBlock campaign={campaign} onChange={onChange} busy={featBusy} error={featErr} onExtract={() => void extractFeatures()} />
      {partnersWrong && <p style={{ margin: "6px 0 0", fontSize: 12, color: "#b45309", fontWeight: 600 }}>⚠️ 파트너스 링크는 보통 https://link.coupang.com/a/… 형태예요 (일반 상품 링크로는 수수료가 안 붙어요)</p>}
    </Step>
  );
}

// ---------------------------------------------------------------------------
// ④ 상품 사진 (⭐ = 생성 때 참고할 사진)
// ---------------------------------------------------------------------------
function PhotoStep({ campaign, onChange }: { campaign: ShoppingCampaign; onChange: (c: ShoppingCampaign) => void }) {
  const { busy, msg, run } = useBusy();
  const fileRef = useRef<HTMLInputElement | null>(null);
  const stars = campaign.gen_settings?.ref_images ?? [];
  const effective = stars.length ? stars : campaign.images.slice(0, 3);
  async function upload(files: FileList) {
    const r = await run("img", () => shoppingApi.uploadImages(campaign.campaign_id, files), `${files.length}장 저장했어요`);
    if (r) onChange(r);
  }
  async function toggleStar(name: string) {
    const next = stars.includes(name) ? stars.filter((x) => x !== name) : [...stars, name].slice(-4);
    const r = await run("star", () => shoppingApi.saveGenSettings(campaign.campaign_id, { ref_images: next }));
    if (r) onChange(r);
  }
  return (
    <Step id="sh-photos" no="④" title={`상품 사진 (${campaign.images.length}장)`} done={campaign.images.length > 0}
      right={<button type="button" style={btn()} onClick={() => void shoppingApi.openFolder(campaign.campaign_id, "product/images").catch(() => undefined)}>📁 폴더</button>}
      hint="⭐ 를 누른 사진(최대 4장)을 참고해서 시작 장면을 만들어요. 안 고르면 앞 3장을 써요.">
      <div onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); if (e.dataTransfer.files.length) void upload(e.dataTransfer.files); }}
        style={{ border: "2px dashed #94a3b8", borderRadius: 10, padding: 12, textAlign: "center", fontSize: 13, color: "#475569" }}>
        사진을 여기로 끌어다 놓거나 <button type="button" style={btn()} onClick={() => fileRef.current?.click()}>파일 고르기</button>
        <input ref={fileRef} type="file" accept="image/*" multiple style={{ display: "none" }} onChange={(e) => { if (e.target.files?.length) void upload(e.target.files); e.target.value = ""; }} />
      </div>
      {campaign.images.length > 0 && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
          {campaign.images.map((name) => {
            const on = effective.includes(name);
            return (
              <div key={name} style={{ position: "relative" }}>
                <img src={shoppingApi.fileUrl(campaign.campaign_id, `product/images/${name}`)} alt={name}
                  style={{ width: 96, height: 96, objectFit: "cover", borderRadius: 8, border: on ? "3px solid #f59e0b" : "1px solid #e2e8f0" }} />
                <button type="button" title={on ? "참고 사진에서 빼기" : "참고 사진으로 쓰기"} onClick={() => void toggleStar(name)}
                  style={{ position: "absolute", top: 3, left: 3, ...btn(), padding: "0 5px", fontSize: 13, background: on ? "#fef3c7" : "#fff" }}>{stars.includes(name) ? "⭐" : on ? "★" : "☆"}</button>
                <button type="button" title="삭제" style={{ position: "absolute", top: 3, right: 3, ...btn("danger"), padding: "0 6px" }}
                  onClick={async () => { const r = await run("del", () => shoppingApi.deleteImage(campaign.campaign_id, name)); if (r) onChange(r); }}>✕</button>
              </div>
            );
          })}
        </div>
      )}
      <Msg msg={busy ? null : msg} />
    </Step>
  );
}

// ---------------------------------------------------------------------------
// ⑤ 기획 (앱 안 GPT · 스킬 규칙)
// ---------------------------------------------------------------------------
function CutLine({ k, c, onSave }: { k: number; c: PlanCut; onSave: (k: number, line: string) => void }) {
  const [line, setLine] = useState(c.line);
  useEffect(() => setLine(c.line), [c.line]);
  const max = Math.max(0, Math.floor((c.seconds - 0.4) * 6));
  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr", gap: 3, background: "#f8fafc", borderRadius: 8, padding: "6px 8px" }}>
      <div style={{ fontSize: 11.5, color: "#475569" }}>
        <strong style={{ color: "#0f172a" }}>컷 {k + 1}</strong> · {c.seconds.toFixed(1)}초{c.role ? ` · ${c.role}` : ""}
        {c.guide ? <span title="가이드의 이 컷"> · 가이드: {c.guide}</span> : null}
      </div>
      <input style={{ ...input, fontSize: 12.5 }} value={line} placeholder={max ? `대사 (약 ${max}자 이내)` : "말 없는 컷"}
        onChange={(e) => setLine(e.target.value)} onBlur={() => line !== c.line && onSave(k, line)} />
      {line.length > max + 4 && max > 0 && <span style={{ fontSize: 11, color: "#b45309" }}>⚠️ 컷 길이({c.seconds.toFixed(1)}초)보다 대사가 길어요 → 컷이 늘어나요</span>}
    </div>
  );
}

function PlanCard({ campaignId, v, onData, projectId, projectHasScript, onScript, onTemplate, templateIndex }: {
  campaignId: string; v: ShoppingVideo; onData: (d: ShoppingVideos) => void;
  /** 🧩 쇼츠템플릿 프로젝트: 씬 대본 대신 '이 편으로 템플릿 만들기' */
  onTemplate?: (v: ShoppingVideo) => Promise<void>;
  /** 지금 템플릿에 들어가 있는 편 번호 */
  templateIndex?: number | null;
  /** 쇼츠 프로젝트 화면 안이면 그 프로젝트 */
  projectId?: string | null;
  /** 이 프로젝트에 이미 다른 편 대본이 들어가 있음 → 바꿀 때 한 번 더 확인 */
  projectHasScript?: boolean;
  onScript?: (projectId: string) => void;
}) {
  const { armed, arm, disarm } = useArm();
  const [sBusy, setSBusy] = useState<string | null>(null);
  const [sErr, setSErr] = useState<string | null>(null);
  async function toScript(newProject: boolean) {
    const mine = v.studio?.project_id && v.studio.project_id === projectId;
    if (!newProject && projectId && projectHasScript && !mine && armed !== "script") { arm("script"); return; }
    disarm();
    setSBusy(newProject ? "new" : "here");
    setSErr(null);
    try {
      const r = await shoppingApi.planToScript(campaignId, v.index, { project_id: newProject ? null : projectId ?? null, new_project: newProject });
      onData(r);
      onScript?.(r.script.project_id);
    } catch (e) {
      setSErr(e instanceof Error ? e.message : "씬 대본을 만들지 못했어요");
    } finally {
      setSBusy(null);
    }
  }
  const [thumb, setThumb] = useState(v.thumbnail_text);
  const [lines, setLines] = useState(v.spoken_lines.join("\n"));
  const [cta, setCta] = useState(v.cta);
  const pts = (v.callouts ?? []).join(", ");
  const [points, setPoints] = useState(pts);
  useEffect(() => { setThumb(v.thumbnail_text); setLines(v.spoken_lines.join("\n")); setCta(v.cta); setPoints(pts); }, [v.thumbnail_text, v.spoken_lines, v.cta, pts]);
  async function patch(p: Record<string, unknown>) {
    try { onData(await shoppingApi.patchVideo(campaignId, v.index, p)); } catch { /* 다음에 다시 */ }
  }
  const cuts = v.cuts ?? [];
  const length = cuts.reduce((a, c) => a + c.seconds, 0);
  async function toTemplate() {
    if (!onTemplate) return;
    setSBusy("tpl");
    setSErr(null);
    try { await onTemplate(v); } catch (e) { setSErr(e instanceof Error ? e.message : "템플릿으로 보내지 못했어요"); } finally { setSBusy(null); }
  }
  return (
    <div style={{ ...card, padding: 10, fontSize: 12.5, display: "flex", flexDirection: "column", gap: 6 }}>
      <strong style={{ fontSize: 13.5 }}>
        {String(v.index).padStart(3, "0")} · {v.format}{cuts.length ? <span style={small}> · {cuts.length}컷 · {length.toFixed(1)}초</span> : null}
      </strong>
      <label style={label}>대제목 (/ 로 2줄)<input style={input} value={thumb} onChange={(e) => setThumb(e.target.value)} onBlur={() => thumb !== v.thumbnail_text && void patch({ thumbnail_text: thumb })} /></label>
      {cuts.length > 0 ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span style={{ ...label }}>컷별 대사 (가이드 컷 그대로)</span>
          {cuts.map((c, k) => (
            <CutLine key={k} k={k} c={c} onSave={(i, line) => void patch({ cut_lines: cuts.map((_, j) => (j === i ? line : null)) })} />
          ))}
        </div>
      ) : (
        <label style={label}>대사 {v.format === "ASMR" ? "(없음)" : ""}
          <textarea style={{ ...input, minHeight: 44 }} value={lines} onChange={(e) => setLines(e.target.value)} onBlur={() => lines !== v.spoken_lines.join("\n") && void patch({ spoken_lines: lines })} />
        </label>
      )}
      <label style={label}>🎯 포인트 자막 (화면 중앙, 쉼표로 2~3개)
        <input style={input} value={points} placeholder="예) 3초 가열, 생수병 호환" onChange={(e) => setPoints(e.target.value)} onBlur={() => points !== pts && void patch({ callouts: points })} />
      </label>
      <label style={label}>CTA<input style={input} value={cta} onChange={(e) => setCta(e.target.value)} onBlur={() => cta !== v.cta && void patch({ cta })} /></label>
      {cuts.length === 0 && v.shots && v.shots.length > 0 && (
        <details>
          <summary style={{ cursor: "pointer", color: "#475569" }}>🎞️ 장면 {v.shots.length}개 보기</summary>
          <ol style={{ margin: "6px 0 0", paddingLeft: 18, color: "#475569" }}>
            {v.shots.map((sh, i) => <li key={i}>{sh.image} → {sh.motion}</li>)}
          </ol>
        </details>
      )}
      {cuts.length > 0 && (
        <details>
          <summary style={{ cursor: "pointer", color: "#475569" }}>🎞️ 컷별 화면·움직임 (생성용)</summary>
          <ol style={{ margin: "6px 0 0", paddingLeft: 18, color: "#475569" }}>
            {cuts.map((c, i) => <li key={i}>🖼️ {c.image} <br />🎥 {c.motion}</li>)}
          </ol>
        </details>
      )}
      {onTemplate && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5, borderTop: "1px dashed #cbd5e1", paddingTop: 8 }}>
          <button type="button" style={{ ...btn("primary"), background: "#7c3aed" }} disabled={sBusy !== null} onClick={() => void toTemplate()}>
            {sBusy === "tpl" ? "⏳ 보내는 중…" : "🧩 이 편으로 템플릿 만들기 → ⑥"}
          </button>
          {templateIndex === v.index && <span style={{ ...small, color: "#6d28d9", fontWeight: 700 }}>🧩 지금 ⑥ 템플릿에 들어가 있는 편</span>}
          {sErr && <span style={{ ...small, color: "#b91c1c" }}>⚠️ {sErr}</span>}
        </div>
      )}
      {!onTemplate && cuts.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5, borderTop: "1px dashed #cbd5e1", paddingTop: 8 }}>
          <button type="button" style={{ ...btn("primary"), ...(armed === "script" ? { background: "#b45309" } : {}) }} disabled={sBusy !== null}
            onClick={() => void toScript(false)}>
            {sBusy === "here" ? "⏳ 씬 대본 만드는 중…"
              : armed === "script" ? "한 번 더 누르면 이 프로젝트 대본을 이 편으로 바꿔요"
                : `📝 이 편으로 씬 대본 만들기${projectId ? "" : " (쇼츠 프로젝트로)"}`}
          </button>
          {projectId && (
            <button type="button" style={{ ...btn(), fontSize: 12 }} disabled={sBusy !== null} onClick={() => void toScript(true)}>
              {sBusy === "new" ? "⏳ 만드는 중…" : "➕ 새 쇼츠 프로젝트로 씬 대본 만들기"}
            </button>
          )}
          {v.studio?.project_id && (
            <span style={small}>📝 씬 대본 → {v.studio.project_id === projectId ? "이 프로젝트" : v.studio.project_id}</span>
          )}
          {sErr && <span style={{ ...small, color: "#b91c1c" }}>⚠️ {sErr}</span>}
        </div>
      )}
    </div>
  );
}

function PlanStep({ campaign, videos, onChange, onData, projectId, onScript, onTemplate, templateIndex }: {
  campaign: ShoppingCampaign; videos: ShoppingVideos | null; onChange: (c: ShoppingCampaign) => void; onData: (d: ShoppingVideos) => void;
  projectId?: string | null; onScript?: (projectId: string) => void;
  onTemplate?: (v: ShoppingVideo) => Promise<void>; templateIndex?: number | null;
}) {
  const [count, setCount] = useState(3);
  const { busy, msg, run } = useBusy();
  const { armed, arm, disarm } = useArm();
  const [brief, setBrief] = useState("");
  const [planText, setPlanText] = useState("");
  const task = campaign.tasks?.plan;
  const planned = (videos?.videos ?? []).filter((v) => v.has_plan);
  const mode = campaign.gen_settings?.plan_mode ?? "replicate";
  const gcuts = ((campaign.analysis?.cuts as GuideCut[] | undefined) ?? []).filter((c) => c.seconds > 0);
  const glen = gcuts.reduce((a, c) => a + c.seconds, 0);
  return (
    <Step id="sh-plan" no="⑤" title={`기획${planned.length ? ` — ${planned.length}편` : ""}`} done={planned.length > 0}
      hint="🧬 복제형 = 가이드 영상의 컷 수·순서·길이·카메라·말 역할을 그대로 따르고 상품·사람·공간·대사만 우리 것으로. 편마다 상황·첫 훅만 달라요.">
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8, alignItems: "center" }}>
        <button type="button" style={btn(mode === "replicate" ? "primary" : "plain")}
          onClick={async () => { const r = await run("mode", () => shoppingApi.saveGenSettings(campaign.campaign_id, { plan_mode: "replicate" })); if (r) onChange(r); }}>
          🧬 복제형 (기본){gcuts.length ? ` · 가이드 ${gcuts.length}컷 ${glen.toFixed(0)}초` : ""}
        </button>
        <button type="button" style={btn(mode === "diverse" ? "primary" : "plain")}
          onClick={async () => { const r = await run("mode", () => shoppingApi.saveGenSettings(campaign.campaign_id, { plan_mode: "diverse" })); if (r) onChange(r); }}>
          🎲 다양화형 (리뷰·시연·ASMR 섞기, 15초)
        </button>
        {mode === "replicate" && !gcuts.length && (
          <span style={{ fontSize: 12, color: "#b45309" }}>⚠️ 가이드 컷 정보가 없어요 → ② 에서 ↻ 분석 다시 (컷 나누기까지) 를 먼저 눌러 주세요. 지금 누르면 다양화형으로 만들어져요.</span>
        )}
      </div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span style={{ fontSize: 13 }}>만들 개수</span>
        {[1, 3, 5, 10].map((n) => <button key={n} type="button" style={btn(count === n ? "primary" : "plain")} onClick={() => setCount(n)}>{n}편</button>)}
        <button type="button" style={btn("go")} disabled={task?.status === "running" || busy === "plan"}
          onClick={async () => {
            if (planned.length && armed !== "plan") { arm("plan"); return; }
            disarm();
            const r = await run("plan", () => shoppingApi.planGenerate(campaign.campaign_id, count));
            if (r) onChange(r);
          }}>
          {task?.status === "running" ? "⏳ 기획 중…" : armed === "plan" ? `한 번 더 → 지금 기획을 ${count}편 새 기획으로 덮어써요` : planned.length ? `📝 ${count}편 기획 다시 만들기` : `📝 ${count}편 기획 만들기`}
        </button>
      </div>
      <TaskProgress task={task} />
      <Msg msg={busy ? null : msg} />
      {planned.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: 8, marginTop: 8 }}>
          {planned.map((v) => (
            <PlanCard key={v.index} campaignId={campaign.campaign_id} v={v} onData={onData} projectId={projectId} onScript={onScript}
              onTemplate={onTemplate} templateIndex={templateIndex}
              projectHasScript={Boolean(projectId && planned.some((x) => x.studio?.project_id === projectId))} />
          ))}
        </div>
      )}
      <details style={{ marginTop: 10 }}>
        <summary style={{ cursor: "pointer", fontSize: 12.5, color: "#475569" }}>🧠 Claude 스킬로 기획하기 (선택 · 더 깊은 리서치)</summary>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
          <button type="button" style={btn()} onClick={async () => { const t = await run("brief", () => shoppingApi.brief(campaign.campaign_id, count)); if (t !== null) { setBrief(t); await copyText(t); } }}>📋 브리프 복사</button>
          <button type="button" style={btn()} onClick={async () => { const r = await run("reload", () => shoppingApi.reloadPlan(campaign.campaign_id), "plan 폴더의 campaign.json 을 읽었어요"); if (r) onChange(r); }}>🔄 plan 폴더에서 읽기</button>
        </div>
        {brief && <textarea readOnly value={brief} style={{ ...input, width: "100%", minHeight: 120, marginTop: 6, fontFamily: "monospace", fontSize: 11.5 }} />}
        <textarea value={planText} onChange={(e) => setPlanText(e.target.value)} placeholder="스킬이 만든 campaign.json 붙여 넣기"
          style={{ ...input, width: "100%", minHeight: 70, marginTop: 6, fontFamily: "monospace", fontSize: 11.5 }} />
        <button type="button" style={{ ...btn(), marginTop: 6 }} disabled={!planText.trim()}
          onClick={async () => { const r = await run("imp", () => shoppingApi.importPlan(campaign.campaign_id, planText), "플랜을 가져왔어요"); if (r) { onChange(r); setPlanText(""); } }}>📥 가져오기</button>
      </details>
    </Step>
  );
}

function Lightbox({ src, onClose }: { src: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.85)", zIndex: 50, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div onClick={(e) => e.stopPropagation()} style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "flex-end" }}>
        <button type="button" style={{ ...btn(), padding: "3px 10px" }} onClick={onClose}>✕ 닫기</button>
        <video src={src} controls autoPlay playsInline style={{ height: "min(86vh, 900px)", aspectRatio: "9/16", maxWidth: "92vw", background: "#000", borderRadius: 12 }} />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// ⑨ 업로드 — SNS별(유튜브 쇼츠 · 인스타 릴스 · 페이스북 릴스 · 틱톡) 제목·설명·태그를 칸마다 복사
// ---------------------------------------------------------------------------
function CopyField({ label: lab, value, hint }: { label: string; value: string; hint?: string }) {
  const [ok, setOk] = useState(false);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
        <span style={{ fontSize: 12, fontWeight: 800, color: "#334155" }}>{lab} <span style={{ ...small, fontWeight: 400 }}>· {value.length}자</span></span>
        <button type="button" style={{ ...btn(ok ? "primary" : "plain"), padding: "2px 9px", fontSize: 11.5 }}
          onClick={async () => { if (await copyText(value)) { setOk(true); window.setTimeout(() => setOk(false), 1400); } }}>{ok ? "✅ 복사됨" : "📋 복사"}</button>
      </div>
      <div style={{ whiteSpace: "pre-wrap", fontSize: 12.5, lineHeight: 1.5, background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 8, padding: "7px 9px", maxHeight: 220, overflow: "auto", userSelect: "text" }}>{value || "—"}</div>
      {hint && <span style={{ fontSize: 11, color: "#64748b" }}>💡 {hint}</span>}
    </div>
  );
}

function PostCard({ post, collapsed, onToggle }: { post: UploadPost; collapsed: boolean; onToggle: () => void }) {
  const [all, setAll] = useState(false);
  const allText = post.fields.map((f) => `■ ${f.label}\n${f.value}`).join("\n\n");
  return (
    <div style={{ ...card, padding: 0, overflow: "hidden", display: "flex", flexDirection: "column", alignSelf: "start" }}>
      <div style={{ background: post.color, color: "#fff", padding: "8px 12px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <strong style={{ fontSize: 14 }}>{post.name}</strong>
        <span style={{ display: "flex", gap: 5 }}>
          <button type="button" style={{ ...btn(), padding: "2px 9px", fontSize: 11.5 }}
            onClick={async () => { if (await copyText(allText)) { setAll(true); window.setTimeout(() => setAll(false), 1400); } }}>{all ? "✅ 복사됨" : "📋 전체 복사"}</button>
          <button type="button" style={{ ...btn(), padding: "2px 9px", fontSize: 11.5 }} onClick={onToggle} aria-expanded={!collapsed}>
            {collapsed ? "▼ 펼치기" : "▲ 접기"}
          </button>
        </span>
      </div>
      {!collapsed && <div style={{ padding: 12, display: "flex", flexDirection: "column", gap: 10 }}>
        {post.fields.map((f) => <CopyField key={f.label} label={f.label} value={f.value} hint={f.hint} />)}
        {post.checks.length > 0 && (
          <div style={{ borderTop: "1px dashed #e2e8f0", paddingTop: 8, display: "flex", flexDirection: "column", gap: 3 }}>
            <span style={{ fontSize: 12, fontWeight: 800, color: "#334155" }}>올리기 전 체크</span>
            {post.checks.map((c) => (
              <label key={c} style={{ fontSize: 12, display: "flex", gap: 6, alignItems: "flex-start", cursor: "pointer" }}>
                <input type="checkbox" style={{ marginTop: 2 }} /> <span>{c}</span>
              </label>
            ))}
          </div>
        )}
      </div>}
    </div>
  );
}

const SNS_FOLD_KEY = "shorts_auto_shopping_sns_folded";

function useSnsFold() {
  const [folded, setFolded] = useState<Record<string, boolean>>(() => {
    try { return JSON.parse(window.localStorage.getItem(SNS_FOLD_KEY) || "{}") as Record<string, boolean>; } catch { return {}; }
  });
  const save = (next: Record<string, boolean>) => {
    setFolded(next);
    try { window.localStorage.setItem(SNS_FOLD_KEY, JSON.stringify(next)); } catch { /* 기억 못 해도 화면은 동작 */ }
  };
  return { folded, toggle: (id: string) => save({ ...folded, [id]: !folded[id] }), setAll: (ids: string[], v: boolean) => save(Object.fromEntries(ids.map((i) => [i, v]))) };
}

function UploadStep({ campaign, videos }: { campaign: ShoppingCampaign; videos: ShoppingVideos | null }) {
  const id = campaign.campaign_id;
  const all = (videos?.videos ?? []).filter((v) => (v.posts ?? []).length > 0);
  const done = all.filter((v) => v.result.status === "done" && v.result.file);
  const list = done.length ? done : all;
  const [pick, setPick] = useState<number | null>(null);
  const [big, setBig] = useState<string | null>(null);
  const fold = useSnsFold();
  useEffect(() => {
    const onPick = () => { const n = (window as unknown as { __shUpload?: number }).__shUpload; if (n) setPick(n); };
    window.addEventListener("sh-upload-pick", onPick);
    return () => window.removeEventListener("sh-upload-pick", onPick);
  }, []);
  const cur = list.find((v) => v.index === pick) ?? list[0];
  const file = cur?.result.status === "done" && cur.result.file ? shoppingApi.fileUrl(id, cur.result.file, cur.result.finished_at) : "";
  const linkMissing = !campaign.product.partners_url;
  return (
    <Step id="sh-upload" no="📤" title="업로드 카피 — SNS별 제목·설명·태그" done={done.length > 0}
      hint="편을 고르면 유튜브 쇼츠 · 인스타 릴스 · 페이스북 릴스 · 틱톡 별로 칸마다 복사할 수 있어요. 링크가 눌리는 곳(유튜브·페이스북)은 파트너스 링크를, 안 눌리는 곳(인스타·틱톡)은 '프로필 링크' 안내를 넣었어요.">
      {list.length === 0 ? <p style={small}>⑤ 기획이 있으면 여기서 SNS별 문구가 나와요. 최종 합치기로 영상을 만든 뒤 올릴 때 쓰세요.</p> : (
        <>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
            {list.map((v) => (
              <button key={v.index} type="button" style={btn(cur?.index === v.index ? "primary" : "plain")} onClick={() => setPick(v.index)}>
                {String(v.index).padStart(3, "0")} · {(v.thumbnail_text || v.title).replace(/\s*\/\s*/g, " ")}{v.result.status === "done" ? " ✓" : ""}
              </button>
            ))}
          </div>
          {linkMissing && <p style={{ margin: "0 0 10px", fontSize: 12.5, color: "#b45309", fontWeight: 700 }}>⚠️ 쿠팡 파트너스 링크가 비어 있어요 → ③ 상품 정보에 넣으면 아래 문구에 자동으로 들어가요.</p>}
          {cur && (
            <div style={{ display: "flex", gap: 14, alignItems: "flex-start", flexWrap: "wrap" }}>
              {file && (
                <div style={{ display: "flex", flexDirection: "column", gap: 5, flexShrink: 0 }}>
                  <video src={file} controls preload="metadata" playsInline style={{ width: 180, aspectRatio: "9/16", background: "#000", borderRadius: 10 }} />
                  <div style={{ display: "flex", gap: 5 }}>
                    <button type="button" style={{ ...btn(), padding: "3px 8px", fontSize: 12, flex: 1 }} onClick={() => setBig(file)}>▶ 크게</button>
                    <a style={{ ...btn(), textDecoration: "none", padding: "3px 8px", fontSize: 12, flex: 1, textAlign: "center" }} href={file} download={cur.result.file!.split("/").pop()}>⬇️ mp4</a>
                  </div>
                </div>
              )}
              <div style={{ flex: "1 1 600px", display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: 10, minWidth: 0 }}>
                <div style={{ gridColumn: "1 / -1", display: "flex", gap: 6, justifyContent: "flex-end" }}>
                  <button type="button" style={{ ...btn(), padding: "3px 10px", fontSize: 12 }} onClick={() => fold.setAll((cur.posts ?? []).map((p) => p.id), true)}>▲ 모두 접기</button>
                  <button type="button" style={{ ...btn(), padding: "3px 10px", fontSize: 12 }} onClick={() => fold.setAll((cur.posts ?? []).map((p) => p.id), false)}>▼ 모두 펼치기</button>
                </div>
                {(cur.posts ?? []).map((p) => <PostCard key={p.id} post={p} collapsed={Boolean(fold.folded[p.id])} onToggle={() => fold.toggle(p.id)} />)}
              </div>
            </div>
          )}
        </>
      )}
      {big && <Lightbox src={big} onClose={() => setBig(null)} />}
    </Step>
  );
}

// ---------------------------------------------------------------------------
// 페이지
// ---------------------------------------------------------------------------
/** 🛍️ 쇼츠 탭: ① 해외 리서치만 — 영상을 고르면 주소를 📼 레퍼런스 영상으로 넘김. */
export function ShopResearch({ onPickUrl }: { onPickUrl: (url: string) => void }) {
  return <ResearchStep campaign={null} startNew={async () => null} onChange={() => undefined} onPickUrl={onPickUrl} />;
}

export function ShoppingPage({ lockedCampaignId, lockedProjectId, onScriptReady, hideUpload, templateMode, onTemplateReady }: {
  /** 🧩 쇼츠템플릿 프로젝트: ⑤ 기획 → ⑥ 템플릿 (씬 대본 없음) */
  templateMode?: boolean;
  /** 기획 1편을 템플릿으로 보낸 뒤 (프로젝트 화면이 ⑥ 템플릿을 새로 불러오고 그쪽으로 이동) */
  onTemplateReady?: () => void;
  lockedCampaignId?: string | null;
  /** 쇼츠 프로젝트 화면 안이면 그 프로젝트 — ⑤ 기획의 '씬 대본 만들기'가 이 프로젝트 대본으로 들어감 */
  lockedProjectId?: string | null;
  /** 씬 대본을 만든 뒤 (프로젝트 화면이 대본 섹션을 새로 불러오고 그쪽으로 이동) */
  onScriptReady?: (projectId: string) => void;
  /** 업로드 카피는 프로젝트 화면 맨 아래에 따로 보여 줌 */
  hideUpload?: boolean;
} = {}) {
  // lockedCampaignId: 🛍️ 쇼츠 프로젝트 화면 안에 넣을 때 — 그 프로젝트의 캠페인만 보여 줌 (캠페인 고르기·새로 만들기 숨김)
  const locked = Boolean(lockedCampaignId);
  const [list, setList] = useState<ShoppingCampaignSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(() => {
    if (lockedCampaignId) return lockedCampaignId;
    try { return window.localStorage.getItem("shorts_auto_shopping_campaign"); } catch { return null; }
  });
  useEffect(() => { if (lockedCampaignId) setSelected(lockedCampaignId); }, [lockedCampaignId]);
  const [campaign, setCampaign] = useState<ShoppingCampaign | null>(null);
  const [videos, setVideos] = useState<ShoppingVideos | null>(null);
  const [newName, setNewName] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const { busy, msg, run } = useBusy();
  const { armed, arm, disarm } = useArm();

  const refreshList = useCallback(async () => {
    try { const r = await shoppingApi.list(); setList(r.campaigns); return r.campaigns; } catch { return []; }
  }, []);
  const reload = useCallback(async (id: string) => {
    const [c, v] = await Promise.all([shoppingApi.get(id).catch(() => null), shoppingApi.videos(id).catch(() => null)]);
    setCampaign(c);
    setVideos(v);
  }, []);

  useEffect(() => {
    void refreshList().then((cs) => {
      if (!cs.length || locked) return;
      setSelected((cur) => (cur && cs.some((c) => c.campaign_id === cur) ? cur : cs[0].campaign_id));
    });
  }, [refreshList]);

  useEffect(() => {
    try { if (selected && !locked) window.localStorage.setItem("shorts_auto_shopping_campaign", selected); } catch { /* 무시 */ }
    if (!selected) { setCampaign(null); setVideos(null); return; }
    void reload(selected);
  }, [selected, reload]);

  // 진행 중인 작업(분석·기획·생성·마감)이 있으면 2.5초마다 새로고침
  const working = useMemo(() => {
    const t = Object.values(campaign?.tasks ?? {}).some((x) => x.status === "running");
    const v = (videos?.videos ?? []).some((x) => ["queued", "running"].includes(x.gen.status ?? "") || ["queued", "running"].includes(x.result.status ?? ""));
    return t || v;
  }, [campaign, videos]);
  useEffect(() => {
    if (!working || !selected) return;
    const t = window.setInterval(() => void reload(selected), 2500);
    return () => window.clearInterval(t);
  }, [working, selected, reload]);

  function onCampaign(c: ShoppingCampaign) {
    setCampaign(c);
    void refreshList();
    void shoppingApi.videos(c.campaign_id).then(setVideos).catch(() => undefined);
  }

  async function create(name: string): Promise<string | null> {
    const c = await run("create", () => shoppingApi.create(name));
    if (!c) return null;
    setCampaign(c);
    setSelected(c.campaign_id);
    setNewName("");
    await refreshList();
    return c.campaign_id;
  }

  const vids = videos?.videos ?? [];
  const [templateIndex, setTemplateIndex] = useState<number | null>(null);
  useEffect(() => {
    if (!templateMode || !lockedProjectId) return;
    templateApi.get(lockedProjectId).then((t) => setTemplateIndex(t.draft?.plan_index ?? null)).catch(() => undefined);
  }, [templateMode, lockedProjectId]);
  async function sendToTemplate(v: ShoppingVideo) {
    if (!lockedProjectId) throw new Error("템플릿 프로젝트 화면에서 눌러 주세요");
    const cs = v.cuts ?? [];
    const lines = cs.length ? cs.map((c) => c.line).filter((x) => x && x.trim()) : [...v.spoken_lines];
    const guide = cs.length ? cs.map((c) => c.image).filter(Boolean).slice(0, 8).join(" → ")
      : (v.shots ?? []).map((sh) => `${sh.image} — ${sh.motion}`).slice(0, 6).join(" → ");
    const hook = cs.length ? cs[0].image : v.shots?.[0]?.image ?? "";
    const t = await templateApi.draft(lockedProjectId, {
      index: v.index, title: v.thumbnail_text || v.title, format: v.format, lines, cta: v.cta, hook: hook ?? "", guide,
    });
    setTemplateIndex(t.draft?.plan_index ?? v.index);
    onTemplateReady?.();
  }
  const nav = [
    { id: "sh-research", label: "① 리서치", done: Boolean(campaign?.guide) },
    { id: "sh-guide", label: "② 가이드 분석", done: Boolean(campaign?.analysis) },
    { id: "sh-product", label: "③ 상품", done: Boolean(campaign?.product.coupang_url && campaign?.product.price) },
    { id: "sh-photos", label: "④ 사진", done: Boolean(campaign?.images.length) },
    { id: "sh-plan", label: "⑤ 기획", done: vids.some((v) => v.has_plan) },
    ...(templateMode
      ? [{ id: "sec-template", label: "⑥ 템플릿 ↓", done: templateIndex != null }, { id: "template-split", label: "⑦ 씬별 나누기 ↓", done: false }]
      : [{ id: lockedProjectId ? "final-script" : "sh-plan", label: "⑥ 씬 대본 ↓", done: vids.some((v) => Boolean(v.studio)) }]),
    ...(hideUpload ? [] : [{ id: "sh-upload", label: "📤 업로드 카피", done: false }]),
  ];

  return (
    <article className="dashboard" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <header style={{ ...card, display: "flex", flexDirection: "column", gap: 10, position: "sticky", top: 0, zIndex: 5 }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          {locked ? (
            <span style={{ fontWeight: 800, fontSize: 14 }}>🛍️ {campaign?.name ?? "쇼핑 쇼츠"} <span style={small}>· 이 프로젝트의 쇼핑 캠페인</span></span>
          ) : (
          <>
          <span style={{ ...btn("go") }}>🛍️ 쇼핑 쇼츠 캠페인</span>
          <select style={{ ...input, minWidth: 220 }} value={selected ?? ""} onChange={(e) => setSelected(e.target.value || null)}>
            {!list.length && <option value="">(상품 없음 — 새로 만들기)</option>}
            {list.map((c) => <option key={c.campaign_id} value={c.campaign_id}>{c.name} · 기획 {c.plan_count} · 클립 {c.clip_count} · 완성 {c.done_count}</option>)}
          </select>
          <input style={{ ...input, width: 150 }} placeholder="새 상품 이름" value={newName} onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && void create(newName)} />
          <button type="button" style={btn("primary")} disabled={busy === "create"} onClick={() => void create(newName)}>＋ 새 상품</button>
          </>
          )}
          {campaign && (
            <>
              {renaming !== null ? (
                <>
                  <input autoFocus style={{ ...input, width: 180 }} value={renaming} onChange={(e) => setRenaming(e.target.value)}
                    onKeyDown={async (e) => {
                      if (e.key === "Escape") setRenaming(null);
                      if (e.key === "Enter" && renaming.trim()) { const r = await run("rn", () => shoppingApi.rename(campaign.campaign_id, renaming)); if (r) { onCampaign(r); setRenaming(null); } }
                    }} />
                  <button type="button" style={btn("primary")} disabled={!renaming.trim()} onClick={async () => { const r = await run("rn", () => shoppingApi.rename(campaign.campaign_id, renaming)); if (r) { onCampaign(r); setRenaming(null); } }}>저장</button>
                  <button type="button" style={btn()} onClick={() => setRenaming(null)}>취소</button>
                </>
              ) : (
                <button type="button" title="상품 이름 바꾸기" style={btn()} onClick={() => setRenaming(campaign.name)}>✏️</button>
              )}
              <button type="button" style={btn()} onClick={() => void shoppingApi.openFolder(campaign.campaign_id).catch(() => undefined)}>📁</button>
              {!locked && (
                <button type="button" style={btn("go")} disabled={busy === "proj"}
                  title="이 캠페인을 왼쪽 프로젝트 목록의 🛍️ 쇼츠 프로젝트로 열어요 (없으면 같은 이름으로 만들어요)"
                  onClick={async () => {
                    const r = await run("proj", () => shoppingApi.makeProject(campaign.campaign_id));
                    const pid = (r as { project_id?: string | null } | null)?.project_id;
                    if (pid) window.location.hash = `#/?project=${encodeURIComponent(pid)}`;
                  }}>📂 쇼츠 프로젝트로 열기</button>
              )}
              {!locked && (
              <button type="button" title="휴지통(outputs/_휴지통)으로 옮기기" style={{ ...btn("danger"), background: armed === "rm" ? "#fef2f2" : "#fff" }} onClick={async () => {
                if (armed !== "rm") { arm("rm"); return; }
                disarm();
                const r = await run("rm", () => shoppingApi.remove(campaign.campaign_id));
                if (r) { const cs = await refreshList(); setSelected(cs[0]?.campaign_id ?? null); }
              }}>{armed === "rm" ? "한 번 더 → 휴지통으로" : "🗑️"}</button>
              )}
            </>
          )}
        </div>
        <nav style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
          {nav.map((s) => (
            <button key={s.id} type="button" onClick={() => openStep(s.id)}
              style={{ ...btn(), padding: "4px 10px", fontSize: 12.5, background: s.done ? "#ecfdf5" : "#fff", color: s.done ? "#047857" : "#334155" }}>
              {s.done ? "✓ " : ""}{s.label}
            </button>
          ))}
          {working && <span style={{ fontSize: 12.5, color: "#0369a1", alignSelf: "center" }}>⏳ 작업 중… (자동 새로고침)</span>}
        </nav>
        <Msg msg={busy ? null : msg} />
      </header>

      <ResearchStep campaign={campaign} startNew={locked ? async () => lockedCampaignId ?? null : create} onChange={onCampaign} />
      {!campaign ? <p style={small}>① 리서치에서 영상을 골라 ＋ 새 상품으로 시작하거나, 위에서 기존 상품을 고르세요.</p> : (
        <>
          <GuideStep campaign={campaign} onChange={onCampaign} />
          <ProductStep campaign={campaign} onChange={onCampaign} />
          <PhotoStep campaign={campaign} onChange={onCampaign} />
          <PlanStep campaign={campaign} videos={videos} onChange={onCampaign} onData={setVideos} projectId={lockedProjectId ?? null}
            onTemplate={templateMode ? sendToTemplate : undefined} templateIndex={templateIndex}
            onScript={(pid) => {
              if (onScriptReady) onScriptReady(pid);
              else window.location.hash = `#/?project=${encodeURIComponent(pid)}`;  // 캠페인 화면에서 누르면 그 쇼츠 프로젝트로
            }} />
          {!hideUpload && <UploadStep campaign={campaign} videos={videos} />}
        </>
      )}
    </article>
  );
}


/** 📤 업로드 카피만 (쇼츠 프로젝트 화면 맨 아래 — 최종 합치기 뒤 올릴 때) */
export function ShoppingUploadSection({ campaignId }: { campaignId: string }) {
  const [campaign, setCampaign] = useState<ShoppingCampaign | null>(null);
  const [videos, setVideos] = useState<ShoppingVideos | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () => {
      void shoppingApi.get(campaignId).then((c) => { if (alive) setCampaign(c); }).catch(() => undefined);
      void shoppingApi.videos(campaignId).then((v) => { if (alive) setVideos(v); }).catch(() => undefined);
    };
    load();
    const t = window.setInterval(load, 15000);  // 기획 문구를 고치면 따라오도록 가끔 새로고침
    return () => { alive = false; window.clearInterval(t); };
  }, [campaignId]);
  if (!campaign) return <p style={small}>업로드 카피 불러오는 중…</p>;
  return <UploadStep campaign={campaign} videos={videos} />;
}
