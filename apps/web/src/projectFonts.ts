/**
 * 🔤 프로젝트 폰트 폴더(short_auto/fonts) 글꼴을 화면에서도 쓰게 (@font-face 등록)
 * → 자막 미리보기·글자 폭 게이지가 실제 영상과 같은 글꼴로 보임
 */
import { useEffect, useState } from "react";

export interface ProjectFontFace {
  family: string;
  style: string;
  weight: number;
  file: string;
  korean: boolean;
  url: string;
}

let loading: Promise<ProjectFontFace[]> | null = null;

/** 한글 표시 이름 (목록용) */
export function fontLabel(family: string): string {
  return family
    .replace(/^MaruBuri/i, "마루부리 MaruBuri")
    .replace(/^Hi Melody/i, "하이멜로디 Hi Melody")
    .replace(/^Pretendard$/i, "Pretendard (프리텐다드)");
}

export function loadProjectFonts(): Promise<ProjectFontFace[]> {
  if (loading) return loading;
  loading = fetch("/api/fonts")
    .then((r) => (r.ok ? r.json() : { faces: [] }))
    .then((data: { faces?: ProjectFontFace[] }) => {
      const faces = data.faces ?? [];
      // 같은 이름 글꼴이 하나뿐이면 모든 굵기에서 그 파일을 씀 (가짜 굵게 방지)
      const count = new Map<string, number>();
      for (const f of faces) count.set(f.family, (count.get(f.family) ?? 0) + 1);
      const css = faces
        .map((f) => {
          const fmt = f.file.toLowerCase().endsWith(".otf") ? "opentype" : "truetype";
          const weight = (count.get(f.family) ?? 0) > 1 ? String(f.weight) : "100 900";
          return `@font-face{font-family:"${f.family.replace(/"/g, "")}";src:url("${f.url}") format("${fmt}");font-weight:${weight};font-display:swap;}`;
        })
        .join("\n");
      if (css && typeof document !== "undefined" && !document.getElementById("project-fonts")) {
        const el = document.createElement("style");
        el.id = "project-fonts";
        el.textContent = css;
        document.head.appendChild(el);
      }
      return faces;
    })
    .catch(() => {
      loading = null;
      return [];
    });
  return loading;
}

/** 프로젝트 폰트 패밀리 이름 목록 (한글 지원 글꼴만, 중복 제거) */
export function useProjectFontFamilies(): string[] {
  const [families, setFamilies] = useState<string[]>([]);
  useEffect(() => {
    let alive = true;
    void loadProjectFonts().then((faces) => {
      if (!alive) return;
      const seen = new Set<string>();
      const out: string[] = [];
      for (const f of faces) {
        if (f.korean && !seen.has(f.family)) {
          seen.add(f.family);
          out.push(f.family);
        }
      }
      setFamilies(out);
    });
    return () => {
      alive = false;
    };
  }, []);
  return families;
}
