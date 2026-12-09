import { useEffect, useRef, useState } from "react";
import { SceneFxTable } from "./SceneSubtitleFx";
import { fontLabel, useProjectFontFamilies } from "../projectFonts";
import type { CSSProperties, KeyboardEvent as ReactKeyboardEvent, PointerEvent as ReactPointerEvent, ReactNode } from "react";

import { renderSubtitleSample, updateProductionSettings } from "../api";
import type { ProductionState, SubtitleStyle } from "../types";

/**
 * 💬 자막 스타일 (제작 설정 안)
 *  위치 · 높이 · 폰트 · 크기 · 굵기 · 글자색 · 외곽선 · 그림자 · 배경 박스 · 한 줄 글자 수
 *  → 씬 합치기 / 전체 씬 합치기 / 최종 렌더링에 똑같이 적용
 */
export const DEFAULT_SUBTITLE_STYLE: SubtitleStyle = {
  position: "bottom",
  offset_pct: null,
  font: "Malgun Gothic",
  size: 62,
  bold: true,
  color: "#FFFFFF",
  outline: 5,
  outline_color: "#000000",
  shadow: 2,
  box: false,
  box_color: "#0A0F1D",
  box_opacity: 0.8,
  max_chars: 16,
  lines: 2,
  letter_spacing: -50,
  split_mode: "phrase",
  phrase_chars: 12,
  pos_x: null,
  pos_y: null
};

/** 띄어쓰기 기준으로 길이가 비슷한 두 줄로 나누기 (서버와 같은 규칙) */
function balanceTwoLines(text: string, maxChars: number): string {
  const t = text.split(/\s+/).filter(Boolean).join(" ");
  if (t.length <= maxChars) return t;
  const words = t.split(" ");
  if (words.length < 2) return t;
  let best: [number, string, string] | null = null;
  for (let i = 1; i < words.length; i += 1) {
    const a = words.slice(0, i).join(" ");
    const b = words.slice(i).join(" ");
    const score = Math.max(a.length, b.length);
    if (!best || score < best[0]) best = [score, a, b];
  }
  return best ? `${best[1]}\n${best[2]}` : t;
}

/** 첫 자막 덩어리 (두 줄이면 최대 2배 글자) */
function firstChunk(text: string, maxChars: number, lines: number): string {
  const limit = lines === 2 ? maxChars * 2 : maxChars;
  const words = text.split(/\s+/).filter(Boolean);
  let out = "";
  for (const w of words) {
    const cand = out ? `${out} ${w}` : w;
    if (cand.length > limit && out) break;
    out = cand;
  }
  out = out.slice(0, limit + 4);
  return lines === 2 ? balanceTwoLines(out, maxChars) : out;
}

const FONTS: readonly { readonly id: string; readonly label: string }[] = [
  { id: "Malgun Gothic", label: "맑은 고딕 (윈도우 기본)" },
  { id: "NanumGothic", label: "나눔고딕" },
  { id: "NanumSquare", label: "나눔스퀘어" },
  { id: "NanumSquareRound", label: "나눔스퀘어라운드" },
  { id: "Noto Sans KR", label: "Noto Sans KR (본고딕)" },
  { id: "Pretendard", label: "Pretendard" },
  { id: "Black Han Sans", label: "검은고딕 (Black Han Sans)" },
  { id: "Do Hyeon", label: "도현체 (Do Hyeon)" },
  { id: "BM JUA_OTF", label: "배민 주아체" },
  { id: "Gmarket Sans TTF Bold", label: "G마켓 산스 Bold" }
];

const PRESETS: readonly { readonly label: string; readonly style: Partial<SubtitleStyle> }[] = [
  { label: "기본 (흰 글자 + 검은 외곽선)", style: { color: "#FFFFFF", outline: 5, outline_color: "#000000", shadow: 2, box: false, bold: true } },
  { label: "노란 예능", style: { color: "#FFE600", outline: 7, outline_color: "#000000", shadow: 3, box: false, bold: true } },
  { label: "검은 박스", style: { color: "#FFFFFF", box: true, box_color: "#000000", box_opacity: 0.75, bold: true } },
  { label: "흰 박스", style: { color: "#111111", box: true, box_color: "#FFFFFF", box_opacity: 0.92, bold: true } },
  { label: "시네마 (얇게)", style: { color: "#FFFFFF", outline: 2, outline_color: "#000000", shadow: 2, box: false, bold: false, size: 52 } }
];

interface SubtitleStyleBlockProps {
  readonly projectId: string;
  readonly productionState: ProductionState | null;
  readonly onUpdated: (next: ProductionState) => void;
}

function hexToRgba(hex: string, alpha: number): string {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 6 ? h : "000000", 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function Row({ label, children }: { readonly label: string; readonly children: ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
      <span style={{ fontSize: "12px", fontWeight: 700, color: "#bae6fd", width: "64px", flexShrink: 0 }}>{label}</span>
      {children}
    </div>
  );
}

export function SubtitleStyleBlock({ projectId, productionState, onUpdated }: SubtitleStyleBlockProps) {
  const saved: SubtitleStyle = { ...DEFAULT_SUBTITLE_STYLE, ...(productionState?.subtitle_style ?? {}) };
  const savedKey = JSON.stringify(saved);
  const [style, setStyle] = useState<SubtitleStyle>(saved);
  const [customFont, setCustomFont] = useState("");
  const [saving, setSaving] = useState(false);
  const [sampleUrl, setSampleUrl] = useState<string | null>(null);
  const [sampleBusy, setSampleBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    setStyle(saved);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [savedKey]);

  const isLandscape = productionState?.aspect_ratio === "16:9";
  const autoOffset = isLandscape ? 6.5 : 14.5;
  const offset = style.offset_pct ?? autoOffset;
  const firstImage = productionState?.video_scenes?.find((s) => s.start_image_url)?.start_image_url ?? null;
  // 📐 1:1 이미지는 합치기처럼 위 띠 아랫선에 맞춰 보여 줌
  const [squareImage, setSquareImage] = useState(false);
  useEffect(() => {
    setSquareImage(false);
    if (!firstImage) return;
    const img = new Image();
    img.onload = () => setSquareImage(Math.abs(img.naturalWidth / img.naturalHeight - 1) <= 0.02);
    img.src = firstImage;
    return () => {
      img.onload = null;
    };
  }, [firstImage]);
  const lines = style.lines === 1 ? 1 : 2;
  const letterSpacing = style.letter_spacing ?? -50;
  const phraseMode = style.split_mode !== "fill";
  const phraseChars = style.phrase_chars ?? 12;
  const sampleText = firstChunk(
    (productionState?.video_scenes?.find((s) => s.narration?.trim())?.narration ?? "자막은 이렇게 보여요. 두 줄로 나오면 이렇게 보여요").trim(),
    phraseMode ? phraseChars : style.max_chars,
    phraseMode ? 1 : lines
  );
  const custom = typeof style.pos_x === "number" && typeof style.pos_y === "number";
  const frameRef = useRef<HTMLDivElement | null>(null);
  const dragging = useRef(false);
  const [showSafe, setShowSafe] = useState(true);
  const [snapped, setSnapped] = useState(false);

  function posFromEvent(e: ReactPointerEvent<HTMLElement>): { x: number; y: number } | null {
    const box = frameRef.current?.getBoundingClientRect();
    if (!box) return null;
    let x = ((e.clientX - box.left) / box.width) * 100;
    const y = ((e.clientY - box.top) / box.height) * 100;
    const snap = Math.abs(x - 50) < 2.5;
    setSnapped(snap);
    if (snap) x = 50;
    const clamp = (v: number) => Math.round(Math.max(2, Math.min(98, v)) * 2) / 2;
    return { x: clamp(x), y: clamp(y) };
  }

  function onDragStart(e: ReactPointerEvent<HTMLElement>) {
    e.preventDefault();
    dragging.current = true;
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    const p = posFromEvent(e);
    if (p) setStyle((st) => ({ ...st, pos_x: p.x, pos_y: p.y }));
    setSampleUrl(null);
  }

  function onDragMove(e: ReactPointerEvent<HTMLElement>) {
    if (!dragging.current) return;
    const p = posFromEvent(e);
    if (p) setStyle((st) => ({ ...st, pos_x: p.x, pos_y: p.y }));
  }

  function onDragEnd(e: ReactPointerEvent<HTMLElement>) {
    if (!dragging.current) return;
    dragging.current = false;
    setSnapped(false);
    const p = posFromEvent(e);
    if (p) change({ pos_x: p.x, pos_y: p.y });
  }

  function onKeyNudge(e: ReactKeyboardEvent<HTMLElement>) {
    const step = e.shiftKey ? 2 : 0.5;
    const d: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    const mv = d[e.key];
    if (!mv) return;
    e.preventDefault();
    const bx = custom ? (style.pos_x as number) : 50;
    const by = custom ? (style.pos_y as number) : style.position === "top" ? offset + 4 : style.position === "middle" ? 50 : 100 - offset - 4;
    change({ pos_x: Math.max(2, Math.min(98, bx + mv[0])), pos_y: Math.max(2, Math.min(98, by + mv[1])) });
  }

  async function save(next: SubtitleStyle) {
    setSaving(true);
    setError(null);
    try {
      onUpdated(await updateProductionSettings(projectId, { subtitle_style: next }));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "자막 스타일 저장 실패";
      setError(/not found|404/i.test(msg) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : msg);
    } finally {
      setSaving(false);
    }
  }

  // 바꾸면 화면 미리보기는 즉시, 저장은 0.6초 뒤 한 번에
  function change(patch: Partial<SubtitleStyle>) {
    const next = { ...style, ...patch };
    setStyle(next);
    setSampleUrl(null);
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void save(next), 600);
  }

  async function makeSample() {
    setSampleBusy(true);
    setError(null);
    try {
      if (timer.current) {
        window.clearTimeout(timer.current);
        timer.current = null;
        await save(style);
      }
      const res = await renderSubtitleSample(projectId);
      setSampleUrl(`${res.url}?t=${Date.now()}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "샘플 생성 실패");
    } finally {
      setSampleBusy(false);
    }
  }

  // ── 미리보기 (CSS) : 실제 합치기와 같은 비율로 축소해서 보여줌
  const frameW = isLandscape ? 400 : 225;
  const frameH = isLandscape ? 225 : 400;
  const realH = isLandscape ? 1080 : 1920;
  const k = frameH / realH; // 실제 px → 미리보기 px
  const squareTop = productionState?.square_top_pct;
  const imageY = squareImage && squareTop != null ? `${(squareTop / 100) * frameH}px` : "center";
  const sizePx = style.size * k; // 크기는 짧은 변 1080px 기준 (세로/가로 모두 짧은 변이 1080)
  const o = style.outline * k;
  const shadows: string[] = [];
  if (!style.box && o > 0) {
    for (const [x, y] of [[-1, -1], [1, -1], [-1, 1], [1, 1], [0, -1], [0, 1], [-1, 0], [1, 0]]) {
      shadows.push(`${x * o}px ${y * o}px 0 ${style.outline_color}`);
    }
  }
  if (!style.box && style.shadow > 0) shadows.push(`${style.shadow * k}px ${style.shadow * k}px ${style.shadow * k}px rgba(0,0,0,0.6)`);
  const place: CSSProperties = custom
    ? { left: `${style.pos_x}%`, top: `${style.pos_y}%`, right: "auto", transform: "translate(-50%, -50%)", padding: 0 }
    : style.position === "top" ? { top: `${offset}%` } : style.position === "middle" ? { top: "50%", transform: "translateY(-50%)" } : { bottom: `${offset}%` };

  const btn = (on: boolean): CSSProperties => ({
    fontSize: "11.5px",
    padding: "3px 10px",
    borderRadius: "6px",
    cursor: "pointer",
    border: on ? "1.5px solid #38bdf8" : "1px solid #475569",
    background: on ? "#0284c7" : "transparent",
    color: on ? "#ffffff" : "#cbd5e1",
    fontWeight: on ? 700 : 400
  });
  const projectFonts = useProjectFontFamilies();
  const knownFont = FONTS.some((f) => f.id === style.font) || projectFonts.includes(style.font);

  return (
    <div
      style={{
        padding: "0.8rem 1rem",
        borderRadius: "10px",
        border: "1.5px solid rgba(56, 189, 248, 0.5)",
        background: "rgba(8, 47, 73, 0.45)",
        display: "flex",
        flexDirection: "column",
        gap: "0.55rem"
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
        <strong style={{ color: "#bae6fd", fontSize: "14px" }}>💬 자막 스타일</strong>
        <span style={{ fontSize: "11.5px", color: "#7dd3fc" }}>씬 합치기 · 전체 합치기 · 최종 렌더링에 똑같이 적용</span>
        <span style={{ fontSize: "11px", color: saving ? "#fbbf24" : "#94a3b8", marginLeft: "auto" }}>
          {saving ? "⏳ 저장 중..." : "바꾸면 자동 저장 · 이미 합친 씬은 [다시 합치기] 표시"}
        </span>
      </div>

      <div style={{ display: "flex", gap: "16px", flexWrap: "wrap", alignItems: "flex-start" }}>
        {/* 설정 */}
        <div style={{ display: "flex", flexDirection: "column", gap: "8px", flex: "1 1 380px", minWidth: 0 }}>
          <Row label="빠른 선택">
            {PRESETS.map((p) => (
              <button key={p.label} type="button" style={btn(false)} onClick={() => change(p.style)}>
                {p.label}
              </button>
            ))}
          </Row>
          <Row label="위치">
            {(
              [
                ["top", "⬆️ 위"],
                ["middle", "⏺️ 가운데"],
                ["bottom", "⬇️ 아래"]
              ] as const
            ).map(([id, label]) => (
              <button key={id} type="button" style={btn(!custom && style.position === id)} onClick={() => change({ position: id, pos_x: null, pos_y: null })}>
                {label}
              </button>
            ))}
          </Row>
          <Row label="✋ 직접">
            {custom ? (
              <>
                <span style={{ fontSize: "11.5px", color: "#fde68a", fontWeight: 700 }}>직접 지정 위치 사용 중</span>
                <span style={{ fontSize: "11.5px", color: "#e2e8f0" }}>가로</span>
                <input
                  type="number"
                  min={2}
                  max={98}
                  step={0.5}
                  value={style.pos_x ?? 50}
                  onChange={(e) => change({ pos_x: Number(e.target.value) })}
                  style={{ width: "62px", fontSize: "12px", padding: "2px 4px", borderRadius: "5px" }}
                />
                <span style={{ fontSize: "11.5px", color: "#e2e8f0" }}>% · 세로</span>
                <input
                  type="number"
                  min={2}
                  max={98}
                  step={0.5}
                  value={style.pos_y ?? 80}
                  onChange={(e) => change({ pos_y: Number(e.target.value) })}
                  style={{ width: "62px", fontSize: "12px", padding: "2px 4px", borderRadius: "5px" }}
                />
                <span style={{ fontSize: "11.5px", color: "#e2e8f0" }}>%</span>
                <button type="button" style={btn(false)} onClick={() => change({ pos_x: 50 })}>
                  가로 중앙
                </button>
                <button type="button" style={btn(false)} onClick={() => change({ pos_x: null, pos_y: null })}>
                  해제
                </button>
              </>
            ) : (
              <span style={{ fontSize: "11.5px", color: "#cbd5e1" }}>오른쪽 미리보기에서 자막을 <b style={{ color: "#fde68a" }}>마우스로 끌어 원하는 자리에 놓으세요</b> (방향키로 미세 조정)</span>
            )}
          </Row>
          {!custom && style.position !== "middle" && (
            <Row label="높이">
              <input
                type="range"
                min={0}
                max={45}
                step={0.5}
                value={offset}
                onChange={(e) => change({ offset_pct: Number(e.target.value) })}
                style={{ flex: "1 1 160px" }}
              />
              <span style={{ fontSize: "11.5px", color: "#e2e8f0", width: "120px" }}>
                {style.position === "top" ? "위에서" : "아래에서"} {offset}% {style.offset_pct === null ? "(자동)" : ""}
              </span>
              {style.offset_pct !== null && (
                <button type="button" style={btn(false)} onClick={() => change({ offset_pct: null })}>
                  자동
                </button>
              )}
            </Row>
          )}
          <Row label="폰트">
            <select
              value={knownFont ? style.font : "__custom"}
              onChange={(e) => {
                if (e.target.value !== "__custom") change({ font: e.target.value });
              }}
              style={{ fontSize: "12px", padding: "4px 6px", borderRadius: "6px", flex: "1 1 180px", fontFamily: `"${style.font}", sans-serif` }}
            >
              {projectFonts.length > 0 && (
                <optgroup label="📁 프로젝트 폰트 (설치 없이 바로 사용)">
                  {projectFonts.map((fam) => (
                    <option key={`p-${fam}`} value={fam} style={{ fontFamily: `"${fam}", sans-serif` }}>
                      {fontLabel(fam)}
                    </option>
                  ))}
                </optgroup>
              )}
              <optgroup label="💻 PC에 설치된 폰트">
                {FONTS.filter((f) => !projectFonts.includes(f.id)).map((f) => (
                  <option key={f.id} value={f.id} style={{ fontFamily: `"${f.id}", sans-serif` }}>
                    {f.label}
                  </option>
                ))}
              </optgroup>
              <option value="__custom">✏️ 직접 입력 ({knownFont ? "PC에 설치된 폰트 이름" : style.font})</option>
            </select>
            <input
              value={customFont}
              onChange={(e) => setCustomFont(e.target.value)}
              placeholder="설치된 폰트 이름 직접 입력"
              style={{ fontSize: "12px", padding: "4px 6px", borderRadius: "6px", flex: "1 1 140px" }}
            />
            <button type="button" style={btn(false)} disabled={!customFont.trim()} onClick={() => change({ font: customFont.trim() })}>
              적용
            </button>
          </Row>
          <Row label="크기">
            <input type="range" min={30} max={120} value={style.size} onChange={(e) => change({ size: Number(e.target.value) })} style={{ flex: "1 1 160px" }} />
            <span style={{ fontSize: "11.5px", color: "#e2e8f0", width: "50px" }}>{style.size}px</span>
            <label style={{ fontSize: "12px", color: "#e2e8f0", display: "inline-flex", gap: "4px", alignItems: "center" }}>
              <input type="checkbox" checked={style.bold} onChange={(e) => change({ bold: e.target.checked })} /> 굵게
            </label>
          </Row>
          <Row label="글자색">
            <input type="color" value={style.color} onChange={(e) => change({ color: e.target.value.toUpperCase() })} />
            <label style={{ fontSize: "12px", color: "#e2e8f0", display: "inline-flex", gap: "4px", alignItems: "center", marginLeft: "8px" }}>
              <input type="checkbox" checked={style.box} onChange={(e) => change({ box: e.target.checked })} /> 배경 박스
            </label>
            {style.box && (
              <>
                <input type="color" value={style.box_color} onChange={(e) => change({ box_color: e.target.value.toUpperCase() })} />
                <span style={{ fontSize: "11px", color: "#cbd5e1" }}>투명도</span>
                <input
                  type="range"
                  min={0.2}
                  max={1}
                  step={0.05}
                  value={style.box_opacity}
                  onChange={(e) => change({ box_opacity: Number(e.target.value) })}
                  style={{ width: "90px" }}
                />
              </>
            )}
          </Row>
          {!style.box && (
            <Row label="외곽선">
              <input type="color" value={style.outline_color} onChange={(e) => change({ outline_color: e.target.value.toUpperCase() })} />
              <input type="range" min={0} max={12} step={0.5} value={style.outline} onChange={(e) => change({ outline: Number(e.target.value) })} style={{ flex: "1 1 100px" }} />
              <span style={{ fontSize: "11.5px", color: "#e2e8f0", width: "34px" }}>{style.outline}</span>
              <span style={{ fontSize: "11px", color: "#cbd5e1" }}>그림자</span>
              <input type="range" min={0} max={8} step={0.5} value={style.shadow} onChange={(e) => change({ shadow: Number(e.target.value) })} style={{ width: "80px" }} />
            </Row>
          )}
          <Row label="자막 나누기">
            <button type="button" style={btn(phraseMode)} onClick={() => change({ split_mode: "phrase" })} title="말 끊기는 곳(~가, ~는, ~고, 쉼표)에서 한 줄씩 짧게 넘김">
              ✂️ 짧게 끊기
            </button>
            <button type="button" style={btn(!phraseMode)} onClick={() => change({ split_mode: "fill" })} title="한 화면을 가득 채워서 (아래 줄 수·줄당 글자 수 기준)">
              화면 가득
            </button>
            {phraseMode && (
              <>
                <span style={{ fontSize: "11px", color: "#cbd5e1", marginLeft: "6px" }}>한 화면 최대</span>
                <input type="range" min={6} max={20} value={phraseChars} onChange={(e) => change({ phrase_chars: Number(e.target.value) })} style={{ flex: "1 1 110px" }} />
                <span style={{ fontSize: "11.5px", color: "#e2e8f0" }}>{phraseChars}자 · 한 줄</span>
              </>
            )}
          </Row>
          {phraseMode && (
            <div style={{ fontSize: "11px", color: "#94a3b8", margin: "-2px 0 4px 0" }}>
              예) 수만의 군대가 → 강 앞에 멈춰 섰다. (말 끊기는 곳에서 한 줄씩 넘어가요)
            </div>
          )}
          {!phraseMode && (
          <Row label="줄 수">
            <button type="button" style={btn(lines === 1)} onClick={() => change({ lines: 1 })}>
              한 줄
            </button>
            <button type="button" style={btn(lines === 2)} onClick={() => change({ lines: 2 })}>
              두 줄
            </button>
            <span style={{ fontSize: "11px", color: "#cbd5e1", marginLeft: "6px" }}>줄당 최대</span>
            <input type="range" min={8} max={26} value={style.max_chars} onChange={(e) => change({ max_chars: Number(e.target.value) })} style={{ flex: "1 1 110px" }} />
            <span style={{ fontSize: "11.5px", color: "#e2e8f0" }}>
              {style.max_chars}자{lines === 2 ? ` × 2줄 (한 화면 최대 ${style.max_chars * 2}자)` : ""}
            </span>
          </Row>
          )}
          <Row label="✨ 단어 강조">
            <input type="color" value={style.highlight_color ?? "#FFE14D"} onChange={(e) => change({ highlight_color: e.target.value.toUpperCase() })} title="강조 단어 색" />
            <span style={{ fontSize: "11px", color: "#cbd5e1" }}>크기</span>
            <input type="range" min={100} max={140} step={5} value={style.highlight_scale ?? 115} onChange={(e) => change({ highlight_scale: Number(e.target.value) })} style={{ width: "90px" }} />
            <span style={{ fontSize: "11.5px", color: "#e2e8f0", width: "40px" }}>{style.highlight_scale ?? 115}%</span>
            <label style={{ fontSize: "11.5px", color: "#e2e8f0", display: "inline-flex", gap: "4px", alignItems: "center" }}>
              <input type="checkbox" checked={style.auto_highlight ?? true} onChange={(e) => change({ auto_highlight: e.target.checked })} />
              숫자·금액·% 자동 강조
            </label>
          </Row>
          <div style={{ fontSize: "11px", color: "#94a3b8", margin: "-2px 0 4px 0" }}>
            자막 고치기에서 <b style={{ color: "#fde68a" }}>*단어*</b> 처럼 별표로 감싸면 그 단어가 강조돼요 (영상에는 별표가 안 나와요).
          </div>
          <Row label="💥 자막 등장">
            <span style={{ fontSize: "11px", color: "#c4b5fd" }}>전체 기본</span>
            <button type="button" style={btn((style.animation ?? "none") === "none")} onClick={() => change({ animation: "none" })}>그대로</button>
            <button type="button" style={btn(style.animation === "pop")} onClick={() => change({ animation: "pop" })} title="자막 화면이 바뀔 때마다 톡 튀어나오듯">톡 튀어나오기</button>
            <button type="button" style={btn(style.animation === "word")} onClick={() => change({ animation: "word" })} title="말하는 순서대로 단어가 하나씩 나타나요 (요즘 쇼츠 스타일)">단어씩 나타나기</button>
            <span style={{ fontSize: "11px", color: "#94a3b8" }}>움직임은 씬 미리보기·합친 영상에서 보여요</span>
          </Row>
          <SceneFxTable projectId={projectId} scenes={productionState?.video_scenes ?? []} onUpdated={onUpdated} />
          <Row label="자간">
            <input
              type="range"
              min={-300}
              max={200}
              step={5}
              value={letterSpacing}
              onChange={(e) => change({ letter_spacing: Number(e.target.value) })}
              style={{ flex: "1 1 160px" }}
            />
            <input
              type="number"
              min={-500}
              max={400}
              step={5}
              value={letterSpacing}
              onChange={(e) => change({ letter_spacing: Number(e.target.value) })}
              style={{ width: "64px", fontSize: "12px", padding: "2px 4px", borderRadius: "5px" }}
            />
            <span style={{ fontSize: "11px", color: "#cbd5e1" }}>(1/1000 em · 음수 = 촘촘 · 슬라이더 -300까지, 숫자 칸은 -500까지)</span>
            {letterSpacing !== -50 && (
              <button type="button" style={btn(false)} onClick={() => change({ letter_spacing: -50 })}>
                -50
              </button>
            )}
          </Row>
          <span style={{ fontSize: "11px", color: "#94a3b8" }}>
            ⓘ 📁 프로젝트 폰트(short_auto/fonts 폴더)는 설치 없이 바로 영상에 적용돼요. 그 외 폰트는 PC(윈도우)에 설치되어 있어야 해요. 없으면 기본 폰트로 나오니 [실제 샘플 만들기]로 확인하세요.
          </span>
        </div>

        {/* 미리보기 */}
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "6px" }}>
          <div
            ref={frameRef}
            onPointerMove={onDragMove}
            onPointerUp={onDragEnd}
            onPointerCancel={onDragEnd}
            style={{
              touchAction: "none",
              position: "relative",
              width: `${frameW}px`,
              height: `${frameH}px`,
              borderRadius: "8px",
              overflow: "hidden",
              background: firstImage ? `#000 url(${firstImage}) center ${imageY} / contain no-repeat` : "linear-gradient(160deg, #334155, #0f172a)",
              border: "1px solid #475569"
            }}
          >
            {showSafe && !sampleUrl && !isLandscape && (
              <>
                <div title="쇼츠 상단 (검색·메뉴)" style={{ position: "absolute", left: 0, right: 0, top: 0, height: "9%", background: "rgba(239,68,68,0.28)", pointerEvents: "none" }} />
                <div title="쇼츠 하단 (제목·채널·설명)" style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: "21%", background: "rgba(239,68,68,0.28)", pointerEvents: "none" }} />
                <div title="쇼츠 오른쪽 버튼 (좋아요·댓글·공유)" style={{ position: "absolute", right: 0, bottom: "21%", width: "15%", height: "42%", background: "rgba(239,68,68,0.28)", pointerEvents: "none" }} />
              </>
            )}
            {snapped && <div style={{ position: "absolute", top: 0, bottom: 0, left: "50%", borderLeft: "1px dashed #fde047", pointerEvents: "none" }} />}
            {sampleUrl ? (
              <img
                src={sampleUrl}
                alt="자막 실제 샘플"
                onPointerDown={() => setSampleUrl(null)}
                title="누르면 다시 위치를 조정할 수 있어요"
                style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", background: "#000", cursor: "pointer" }}
              />
            ) : (
              <div style={{ position: "absolute", left: 0, right: 0, display: "flex", justifyContent: "center", padding: "0 6px", ...place }}>
                <span
                  role="slider"
                  tabIndex={0}
                  aria-label="자막 위치 (끌어서 이동, 방향키로 미세 조정)"
                  aria-valuenow={style.pos_y ?? undefined}
                  title="끌어서 원하는 위치에 놓으세요 · 방향키 0.5% (Shift 2%)"
                  onPointerDown={onDragStart}
                  onKeyDown={onKeyNudge}
                  style={{
                    cursor: dragging.current ? "grabbing" : "grab",
                    outline: custom ? "1px dashed rgba(253, 224, 71, 0.9)" : "1px dashed rgba(255,255,255,0.35)",
                    outlineOffset: "2px",
                    letterSpacing: `${letterSpacing / 1000}em`,
                    fontFamily: `"${style.font}", "Malgun Gothic", sans-serif`,
                    fontSize: `${sizePx}px`,
                    fontWeight: style.bold ? 800 : 500,
                    color: style.color,
                    whiteSpace: "pre",
                    textAlign: "center",
                    lineHeight: style.line_ratio ?? 1.33,
                    textShadow: shadows.join(", ") || undefined,
                    background: style.box ? hexToRgba(style.box_color, style.box_opacity) : undefined,
                    padding: style.box ? `${sizePx * 0.2}px ${sizePx * 0.4}px` : undefined,
                    borderRadius: style.box ? `${sizePx * 0.2}px` : undefined
                  }}
                >
                  {sampleText}
                </span>
              </div>
            )}
          </div>
          <span style={{ fontSize: "10.5px", color: "#94a3b8", maxWidth: `${frameW}px`, textAlign: "center" }}>
            {sampleUrl ? "실제 영상과 같은 방식(FFmpeg)으로 만든 샘플 · 누르면 다시 조정" : "✋ 자막을 끌어서 위치 지정"}
            {custom ? ` · 가로 ${style.pos_x}% 세로 ${style.pos_y}%` : ""}
          </span>
          {!isLandscape && (
            <label style={{ fontSize: "11px", color: "#cbd5e1", display: "inline-flex", gap: "4px", alignItems: "center" }}>
              <input type="checkbox" checked={showSafe} onChange={(e) => setShowSafe(e.target.checked)} /> 쇼츠 가림 영역 표시 (빨간 부분)
            </label>
          )}
          <button type="button" style={{ ...btn(false), border: "1px solid #38bdf8", color: "#bae6fd" }} disabled={sampleBusy} onClick={() => void makeSample()}>
            {sampleBusy ? "⏳ 만드는 중..." : sampleUrl ? "🔄 샘플 다시 만들기" : "🖼️ 실제 샘플 만들기"}
          </button>
        </div>
      </div>
      {error && <span style={{ fontSize: "12px", color: "#fca5a5" }}>⚠️ {error}</span>}
    </div>
  );
}
