import { useEffect, useState } from "react";

import { fetchChannelPresets } from "../api";

import type { Project, ProjectKind } from "../types";

/** 프로젝트 대분류: 만들 때 고르고, 목록에서 배지·필터로 구분, 열면 그 분류 화면만 보여줌 */
export const KIND_META: Record<ProjectKind, { icon: string; label: string; desc: string; color: string; bg: string }> = {
  auto: { icon: "⚡", label: "자동", desc: "레퍼런스 → 대본 → 씬 → 렌더까지 자동 워크플로우", color: "#0e7490", bg: "#ecfeff" },
  template: { icon: "🧩", label: "쇼츠템플릿", desc: "리서치 → 기획 → 씬 대본 → Higgsfield 템플릿으로 한 편 완성 (필요한 편만 씬별 후작업)", color: "#7c3aed", bg: "#f5f3ff" },
  shop: { icon: "🛍️", label: "쇼츠", desc: "쇼핑 쇼츠: 해외 리서치 → 가이드 분석 → 기획 → 씬으로", color: "#c2410c", bg: "#fff7ed" },
};
const KINDS: ProjectKind[] = ["auto", "template", "shop"];
type Filter = "all" | ProjectKind;
const FILTER_KEY = "shortsAuto.projectFilter";

export function kindOf(project: Pick<Project, "kind"> | null | undefined): ProjectKind {
  const k = project?.kind;
  return k === "template" || k === "shop" ? k : "auto";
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
      return v === "auto" || v === "template" || v === "shop" ? v : "all";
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
          <p className="muted">자동 · 쇼츠템플릿 · 쇼츠로 나눠서 관리해요.</p>
        </div>
        {!creating ? (
          <button className="primary-button" onClick={() => { setCreating(true); setErr(null); setKind(null); }} type="button">
            ＋ 새 프로젝트
          </button>
        ) : (
          <div style={{ boxSizing: "border-box", minWidth: 0, border: "1.5px solid #0e7490", borderRadius: 10, background: "#fff", padding: 10, display: "grid", gap: 8 }}>
            <strong style={{ fontSize: "0.85rem" }}>1️⃣ 분류를 고르세요 (필수)</strong>
            <div role="radiogroup" aria-label="프로젝트 대분류" style={{ display: "grid", gap: 6 }}>
              {KINDS.map((k) => {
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
