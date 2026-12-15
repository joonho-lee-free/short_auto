import { useEffect, useRef, useState } from "react";

import { createProject, fetchChannelPresets } from "../api";

import type { Project, ProjectKind } from "../types";

/** 프로젝트 대분류: 만들 때 고르고, 목록에서 배지·필터로 구분, 열면 그 분류 화면만 보여줌 */
export const KIND_META: Record<ProjectKind, { icon: string; label: string; desc: string; color: string; bg: string }> = {
  auto: { icon: "⚡", label: "자동", desc: "레퍼런스 → 대본 → 씬 → 렌더까지 자동 워크플로우", color: "#0e7490", bg: "#ecfeff" },
  template: { icon: "🧩", label: "쇼츠템플릿", desc: "리서치 → 기획 → 씬 대본 → Higgsfield 템플릿으로 한 편 완성 (필요한 편만 씬별 후작업)", color: "#7c3aed", bg: "#f5f3ff" },
  shop: { icon: "🛍️", label: "쇼츠", desc: "쇼핑 쇼츠: 해외 리서치 → 가이드 분석 → 기획 → 씬으로", color: "#c2410c", bg: "#fff7ed" },
  sample: { icon: "🏆", label: "제작사례", desc: "미팅·영업에서 보여줄 완성 제작사례 (보기 전용, 발행 일정에 안 들어감)", color: "#be185d", bg: "#fdf2f8" },
};
const KINDS: ProjectKind[] = ["auto", "template", "shop", "sample"];
const CREATE_KINDS: ProjectKind[] = ["auto", "template", "shop"];  // 제작사례는 완성 영상을 등록하는 분류라 새로 만들기에서는 빼요
type Filter = "all" | ProjectKind;
const FILTER_KEY = "shortsAuto.projectFilter";

export function kindOf(project: Pick<Project, "kind"> | null | undefined): ProjectKind {
  const k = project?.kind;
  return k === "template" || k === "shop" || k === "sample" ? k : "auto";
}

export function KindBadge({ kind, small }: { kind: ProjectKind; small?: boolean }) {
  const m = KIND_META[kind];
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", gap: 3, padding: small ? "1px 7px" : "3px 10px", borderRadius: 999,
      fontSize: small ? "0.72rem" : "0.8rem", fontWeight: 800, color: m.color, background: m.bg, border: `1px solid ${m.color}33`,
      whiteSpace: "nowrap",
    }}>{m.icon} {m.label}</span>
  );
}

interface ProjectDashboardProps {
  readonly projects: readonly Project[];
  readonly selectedProjectId: string | null;
  readonly onCreateProject: (kind: ProjectKind, title: string, channel?: string) => Promise<void>;
  readonly onSelectProject: (project: Project) => void;
  readonly onOpenShopping: () => void;
  readonly isShoppingMode: boolean;
}

export function ProjectDashboard({
  projects,
  selectedProjectId,
  onCreateProject,
  onSelectProject,
  onOpenShopping,
  isShoppingMode,
}: ProjectDashboardProps) {
  const [filter, setFilterState] = useState<Filter>(() => {
    try {
      const v = window.localStorage.getItem(FILTER_KEY);
      return v === "auto" || v === "template" || v === "shop" || v === "sample" ? v : "all";
    } catch {
      return "all";
    }
  });
  const setFilter = (f: Filter) => {
    setFilterState(f);
    try { window.localStorage.setItem(FILTER_KEY, f); } catch { /* 기억 못 해도 동작 */ }
  };
  const [creating, setCreating] = useState(false);
  // 분류는 직접 골라야 함 (기본값으로 '자동'이 골라져 있어 쇼츠를 만들려다 자동으로 만들어지는 실수 방지)
  const [kind, setKind] = useState<ProjectKind | null>(null);
  const [title, setTitle] = useState("");
  const [channels, setChannels] = useState<string[]>([]);
  const [channel, setChannel] = useState("");
  useEffect(() => { fetchChannelPresets().then(setChannels).catch(() => setChannels([])); }, []);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const counts = KINDS.reduce((acc, k) => ({ ...acc, [k]: projects.filter((p) => kindOf(p) === k).length }), {} as Record<ProjectKind, number>);
  const shown = filter === "all" ? projects : projects.filter((p) => kindOf(p) === filter);

  async function submit() {
    if (!kind) {
      setErr("자동 / 쇼츠템플릿 / 쇼츠 중 하나를 먼저 골라 주세요");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await onCreateProject(kind, title.trim() || "untitled", kind === "auto" ? channel : "");
      setCreating(false);
      setTitle("");
      setChannel("");
      setKind(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "만들지 못했어요");
    } finally {
      setBusy(false);
    }
  }

  const tab = (on: boolean) => ({
    padding: "4px 9px", borderRadius: 999, fontSize: "0.76rem", fontWeight: 800, cursor: "pointer",
    border: on ? "1.5px solid #0f172a" : "1px solid #cbd5e1", background: on ? "#0f172a" : "#fff", color: on ? "#fff" : "#475569",
  });

  return (
    <section className="dashboard" aria-labelledby="projects-title" style={{ gridTemplateColumns: "minmax(0, 1fr)", minWidth: 0 }}>
      <header className="project-hero project-hero--compact">
        <div>
          <p className="eyebrow">Local shorts production</p>
          <h1 id="projects-title">Projects</h1>
          <p className="muted">자동 · 쇼츠템플릿 · 쇼츠 · 제작사례로 나눠서 관리해요.</p>
        </div>
        {!creating ? (
          <button className="primary-button" onClick={() => { setCreating(true); setErr(null); setKind(null); }} type="button">
            ＋ 새 프로젝트
          </button>
        ) : (
          <div style={{ boxSizing: "border-box", minWidth: 0, border: "1.5px solid #0e7490", borderRadius: 10, background: "#fff", padding: 10, display: "grid", gap: 8 }}>
            <strong style={{ fontSize: "0.85rem" }}>1️⃣ 분류를 고르세요 (필수)</strong>
            <div role="radiogroup" aria-label="프로젝트 대분류" style={{ display: "grid", gap: 6 }}>
              {CREATE_KINDS.map((k) => {
                const m = KIND_META[k];
                const on = kind === k;
                return (
                  <button key={k} type="button" role="radio" aria-checked={on} onClick={() => setKind(k)}
                    style={{
                      boxSizing: "border-box", width: "100%", textAlign: "left", padding: "8px 10px", borderRadius: 8, cursor: "pointer",
                      border: on ? `2px solid ${m.color}` : "1px solid #dce7ee", background: on ? m.bg : "#fff",
                    }}>
                    <div style={{ fontWeight: 900, color: m.color, fontSize: "0.9rem" }}>{m.icon} {m.label}</div>
                    <div style={{ fontSize: "0.74rem", color: "#475569", marginTop: 2 }}>{m.desc}</div>
                  </button>
                );
              })}
            </div>
            <input
              value={title}
              autoFocus
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !busy) void submit(); if (e.key === "Escape") setCreating(false); }}
              placeholder={kind === "shop" ? "상품·캠페인 이름 (예: 휴대용 온수기)" : "프로젝트 이름"}
              style={{ boxSizing: "border-box", width: "100%", padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: "0.9rem" }}
            />
            {kind === "auto" && channels.length > 0 && (
              <div style={{ display: "grid", gap: 4 }}>
                <strong style={{ fontSize: "0.8rem" }}>📺 채널 편집 기본틀</strong>
                <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                  {["", ...channels].map((c) => (
                    <button key={c || "none"} type="button" onClick={() => setChannel(c)} style={tab(channel === c)}>{c || "없음"}</button>
                  ))}
                </div>
                {channel && (
                  <div style={{ fontSize: "0.72rem", color: "#0e7490", lineHeight: 1.5 }}>
                    표준어 1.4배 나레이션 · 자막 스타일 · 자동 전환 + 휙 효과음 · BGM · 왼쪽 위 워터마크 · 맨 끝 채널 엔딩이 자동으로 들어가요. 누가 만들어도 같은 틀이에요.
                  </div>
                )}
              </div>
            )}
            {kind === "template" && (
              <div style={{ fontSize: "0.72rem", color: "#5b21b6", lineHeight: 1.5 }}>
                이 이름으로 🧩 쇼츠템플릿 프로젝트가 만들어져요. ① 리서치 ~ ⑤ 기획 → ⑥ 씬 대본 → ⑦ 템플릿 세팅으로 한 편을 바로 만들고, 필요한 편만 아래 씬별 후작업(자막·강조 문구·효과음)으로 다듬어요.
              </div>
            )}
            {kind === "shop" && (
              <div style={{ fontSize: "0.72rem", color: "#9a3412", lineHeight: 1.5 }}>
                이 이름으로 🛍️ 쇼츠 프로젝트가 만들어지고 프로젝트 화면이 열려요. 화면 안에서 ① 리서치 ~ ⑩ 씬으로를 진행하면 같은 화면 아래 씬 카드에 씬이 채워져요 (2편째부터는 편마다 새 쇼츠 프로젝트).
              </div>
            )}
            {err && <div style={{ fontSize: "0.76rem", color: "#b91c1c" }}>⚠️ {err}</div>}
            <div style={{ display: "flex", gap: 6 }}>
              <button className="primary-button" type="button" disabled={busy || !kind} onClick={() => void submit()}
                style={{ flex: 1, minWidth: 0, opacity: kind ? 1 : 0.55, background: kind ? KIND_META[kind].color : undefined }}>
                {busy ? "만드는 중…" : kind ? `${KIND_META[kind].icon} ${KIND_META[kind].label} 프로젝트 만들기` : "↑ 분류를 먼저 고르세요"}
              </button>
              <button className="secondary-button" type="button" disabled={busy} onClick={() => setCreating(false)} style={{ width: "auto", flexShrink: 0 }}>취소</button>
            </div>
          </div>
        )}
      </header>

      <button type="button" onClick={onOpenShopping}
        style={{
          width: "100%", boxSizing: "border-box", textAlign: "left", padding: "9px 12px", borderRadius: 8, cursor: "pointer", fontWeight: 800, fontSize: "0.85rem",
          border: isShoppingMode ? "2px solid #15803d" : "1px solid #86efac", background: isShoppingMode ? "#dcfce7" : "#f0fdf4", color: "#15803d",
        }}>
        📝 블로그 자동화 열기
      </button>

      <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }} role="tablist" aria-label="분류 필터">
        <button type="button" role="tab" aria-selected={filter === "all"} style={tab(filter === "all")} onClick={() => setFilter("all")}>전체 {projects.length}</button>
        {KINDS.map((k) => (
          <button key={k} type="button" role="tab" aria-selected={filter === k} style={tab(filter === k)} onClick={() => setFilter(k)}>
            {KIND_META[k].icon} {KIND_META[k].label} {counts[k]}
          </button>
        ))}
      </div>

      <div className="project-list" role="list" style={{ gridTemplateColumns: "minmax(0, 1fr)" }}>
        {shown.length === 0 ? (
          <p className="empty-state">{projects.length === 0 ? "아직 프로젝트가 없어요." : "이 분류의 프로젝트가 없어요."}</p>
        ) : (
          shown.map((project) => (
            <button
              className="project-list-item"
              key={project.project_id}
              aria-current={!isShoppingMode && project.project_id === selectedProjectId ? "page" : undefined}
              onClick={() => onSelectProject(project)}
              type="button"
              style={{
                borderLeft: `5px solid ${KIND_META[kindOf(project)].color}`,
                minWidth: 0,
                // 🛍️ 쇼츠는 주황 바탕으로 한눈에 구분 (선택하면 더 진하게)
                ...(kindOf(project) === "shop"
                  ? { background: !isShoppingMode && project.project_id === selectedProjectId ? "#fed7aa" : "#fff7ed", borderColor: "#fdba74", borderLeftColor: KIND_META.shop.color }
                  : kindOf(project) === "sample"
                    ? { background: !isShoppingMode && project.project_id === selectedProjectId ? "#fce7f3" : "#fdf2f8", borderColor: "#f9a8d4", borderLeftColor: KIND_META.sample.color }
                  : kindOf(project) === "template"
                    ? { background: !isShoppingMode && project.project_id === selectedProjectId ? "#ede9fe" : "#faf8ff", borderColor: "#c4b5fd", borderLeftColor: KIND_META.template.color }
                    : {}),
              }}
            >
              <span style={{ display: "flex", alignItems: "center", gap: 6, color: "inherit", fontSize: "inherit", minWidth: 0 }}>
                <KindBadge kind={kindOf(project)} small />
                {project.channel && <span style={{ fontSize: "0.68rem", fontWeight: 800, color: "#0369a1", background: "#e0f2fe", borderRadius: 999, padding: "1px 6px", whiteSpace: "nowrap" }}>📺 {project.channel}</span>}
                <strong title={project.display_name} style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 }}>{project.project_title || project.display_name}</strong>
              </span>
              <span>{project.project_id.slice(0, 11)} · {project.current_step}</span>
            </button>
          ))
        )}
      </div>
    </section>
  );
}

/** 🏆 제작사례 프로젝트 화면: 완성 영상 + 씬별 나누기 (generated_files 의 .mp4 = short_auto 기준 경로,
 *  설명은 settings_snapshot.note, 씬은 settings_snapshot.scenes = [{start, end, thumb, desc}] · thumb 는 프로젝트 scenes_preview/ 안 jpg) */
type SceneNote = { start: number; end: number; thumb: string; desc: string };
const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

export function SampleView({ project }: { project: Project }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const videos = Object.entries(project.generated_files ?? {}).filter(([, path]) => path.toLowerCase().endsWith(".mp4"));
  const note = typeof project.settings_snapshot?.note === "string" ? project.settings_snapshot.note : "";
  const scenes = Array.isArray(project.settings_snapshot?.scenes) ? (project.settings_snapshot.scenes as SceneNote[]) : [];
  const seek = (t: number) => { const v = videoRef.current; if (v) { v.currentTime = t; void v.play(); v.scrollIntoView({ behavior: "smooth", block: "center" }); } };
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div style={{ padding: "10px 14px", borderRadius: 8, background: KIND_META.sample.bg, border: "1px solid #f9a8d4", color: "#9d174d", fontSize: "0.85rem", fontWeight: 600, lineHeight: 1.6 }}>
        🏆 제작사례{note ? ` — ${note}` : ""}
      </div>
      {videos.length === 0 ? <p className="empty-state">등록된 영상이 없어요.</p> : videos.map(([name, path], i) => (
        <video key={name} ref={i === 0 ? videoRef : undefined} controls preload="metadata" src={`/api/schedule/video?path=${encodeURIComponent(path)}`}
          style={{ width: "100%", maxHeight: "70vh", background: "#000", borderRadius: 8 }} />
      ))}
      {scenes.length > 0 && (
        <section style={{ display: "grid", gap: 8 }}>
          <strong style={{ fontSize: "0.95rem" }}>✂️ 씬별 나누기 · {scenes.length}개 장면 <span style={{ fontWeight: 500, color: "#64748b", fontSize: "0.8rem" }}>(누르면 그 장면부터 재생)</span></strong>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))", gap: 10 }}>
            {scenes.map((s, i) => (
              <button key={i} type="button" onClick={() => seek(s.start)}
                style={{ textAlign: "left", padding: 0, border: "1px solid #e2e8f0", borderRadius: 8, background: "#fff", cursor: "pointer", overflow: "hidden" }}>
                <img src={`/api/projects/${encodeURIComponent(project.project_id)}/preview/${encodeURIComponent(s.thumb)}`} alt="" loading="lazy"
                  style={{ width: "100%", aspectRatio: "16 / 9", objectFit: "contain", background: "#0f172a", display: "block" }} />
                <div style={{ padding: "6px 8px", display: "grid", gap: 2 }}>
                  <span style={{ fontSize: "0.72rem", fontWeight: 800, color: KIND_META.sample.color }}>씬 {i + 1} · {mmss(s.start)}–{mmss(s.end)}</span>
                  <span style={{ fontSize: "0.78rem", color: "#334155", lineHeight: 1.45 }}>{s.desc}</span>
                </div>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

/** 🧩 제작사례 템플릿 (apps/api/app/production/case_template/templates/<id>.json). 미리보기 = 그 템플릿의 기준이 된 🏆 제작사례 영상 */
const CASE_TEMPLATES = [
  { id: "shop_intro", icon: "🏪", name: "가게 소개형", from: "호호정",
    desc: "가게에서 찍은 영상으로 훅 → 외관·지도 핀 → 연혁 → 메뉴·가격 → 정보판까지, 50초 안팎 소개 쇼츠",
    needs: "가게 영상 6~10개 (외관·내부·메뉴) · 로고 · 연혁·가격 정보",
    video: "outputs/261214_1703_제작사례_호호정_가게소개/final.mp4" },
  { id: "remix", icon: "✂️", name: "원본 재구성형", from: "계단 브이로그",
    desc: "긴 원본 하나를 구간별로 잘라 원래 목소리와 빨리감기를 번갈아 다시 짠 쇼츠 (단순 이어붙이기 아님)",
    needs: "긴 원본 영상 1개 · 말한 내용 받아쓰기",
    video: "outputs/261214_1705_제작사례_계단브이로그_재구성/final.mp4" },
  { id: "photo_motion", icon: "📸", name: "사진 AI 움직임형", from: "미용실",
    desc: "사진 몇 장으로 만드는 쇼츠. 핵심 1~2장은 AI로 움직이고 나머지는 확대·이동 무빙 + 숫자 카드",
    needs: "사진 5~10장 · 가게 정보 (AI 움직임은 1장당 약 35크레딧, 대표 확인 후)",
    video: "outputs/261214_1706_제작사례_미용실_사진AI움직임/final.mp4" },
  { id: "rank_top5", icon: "🏆", name: "순위형 TOP 5", from: "부산 밀면대장",
    desc: "위 고정 제목 + 왼쪽 1~5 순위판, 5위부터 하나씩 채우고 1위는 마지막에 공개하는 틱톡식 랭킹 쇼츠",
    needs: "순위 5곳 이름·동네·근거(예: 리뷰 수) · 장면별 사진 6장 (허락받은 사진만)",
    video: "outputs/261215_1153_제작사례_밀면대장TOP5_순위형/final.mp4" },
];
export const caseTemplateName = (id: unknown) => CASE_TEMPLATES.find((t) => t.id === id)?.name;

/** 템플릿 고르기 카드: 누르면 이름을 묻고 그 템플릿으로 새 프로젝트(case/spec.json 준비)를 만들어 엶 */
export function CaseTemplatePicker() {
  const [busy, setBusy] = useState("");
  const start = async (t: (typeof CASE_TEMPLATES)[number]) => {
    const title = prompt(`${t.icon} ${t.name} 템플릿으로 새 프로젝트를 만들어요.\n프로젝트 이름 (예: 가게 이름)`, ""); if (!title?.trim()) return;
    setBusy(t.id);
    try {
      const p = await createProject(title.trim(), "auto", "", t.id);
      window.location.hash = `#/?project=${encodeURIComponent(p.project_id)}`;
    } catch (e) { alert(e instanceof Error ? e.message : "만들지 못했어요"); } finally { setBusy(""); }
  };
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
      {CASE_TEMPLATES.map((t) => (
        <button key={t.id} type="button" disabled={!!busy} onClick={() => void start(t)} title="누르면 이 템플릿으로 새 프로젝트 시작"
          style={{ width: 250, padding: 0, textAlign: "left", border: "1px solid #c4b5fd", borderRadius: 8, background: "#fff", cursor: "pointer", overflow: "hidden", display: "grid" }}>
          <video src={`/api/schedule/video?path=${encodeURIComponent(t.video)}`} autoPlay muted loop playsInline preload="metadata"
            style={{ width: "100%", height: 300, objectFit: "cover", background: "#0f172a", display: "block" }} />
          <div style={{ padding: "8px 10px", display: "grid", gap: 4, fontSize: 12, lineHeight: 1.45 }}>
            <b style={{ fontSize: 14, color: KIND_META.template.color }}>{t.icon} {t.name} <small style={{ color: "#94a3b8", fontWeight: 500 }}>제작사례: {t.from}</small></b>
            <span style={{ color: "#334155" }}>{t.desc}</span>
            <span style={{ color: "#64748b" }}>📦 필요한 소스: {t.needs}</span>
            <span style={{ marginTop: 2, fontWeight: 800, color: KIND_META.template.color }}>{busy === t.id ? "만드는 중…" : "＋ 이 템플릿으로 시작"}</span>
          </div>
        </button>
      ))}
    </div>
  );
}
