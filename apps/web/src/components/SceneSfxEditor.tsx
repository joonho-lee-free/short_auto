import { useEffect, useRef, useState, type CSSProperties } from "react";

import { sfxApi, type SfxLibrary } from "../api";
import { FoldHead, useFold } from "./Fold";
import type { ProductionState, SceneSfx, SceneSfxResolved, VideoSceneItem } from "../types";

const MAX = 5;

// 효과음 폴더 목록은 씬 카드끼리 같이 씀 (한 번만 받음, 🔄 누르면 다시)
let libCache: Promise<SfxLibrary> | null = null;
const libListeners = new Set<(l: SfxLibrary) => void>();
function loadLibrary(force = false): Promise<SfxLibrary> {
  if (!libCache || force) {
    libCache = sfxApi.list();
    libCache.then((l) => libListeners.forEach((fn) => fn(l))).catch(() => { libCache = null; });
  }
  return libCache;
}

const newId = () => Math.random().toString(36).slice(2, 10);

/**
 * 🔊 씬별 효과음 (씬 카드 안)
 *  - 대사에서 단어를 드래그·클릭 → 🔊 넣기 → 내 효과음 폴더(outputs/_sfx)에서 소리 고르기
 *  - 효과음은 '초'가 아니라 '단어'에 붙음 → 목소리·속도를 바꿔도 따라감
 *  - 시각은 성우 음성 받아쓰기(단어별 시각)로 재고, 못 재면 글자 수 비율로 추정
 *  - 바꾸면 🎞️ 합치기에서 다시 합쳐야 들어감
 */
export function SceneSfxEditor({ projectId, scene, disabled, onUpdated }: {
  projectId: string;
  scene: VideoSceneItem;
  disabled?: boolean;
  onUpdated: (next: ProductionState) => void;
}) {
  const narration = String(scene.narration ?? "");
  const items: readonly SceneSfx[] = scene.sfx ?? [];
  const resolved = new Map<string, SceneSfxResolved>((scene.sfx_resolved ?? []).map((r) => [r.id, r]));
  const [open, toggleOpen] = useFold("sfx", true);
  const [lib, setLib] = useState<SfxLibrary | null>(null);
  const [libErr, setLibErr] = useState<string | null>(null);
  const [pick, setPick] = useState<{ char: number; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const playing = useRef<HTMLAudioElement[]>([]);

  useEffect(() => {
    const fn = (l: SfxLibrary) => setLib(l);
    libListeners.add(fn);
    loadLibrary().then(setLib).catch((e) => setLibErr(e instanceof Error ? e.message : "효과음 폴더를 못 읽었어요"));
    return () => { libListeners.delete(fn); };
  }, []);
  useEffect(() => () => stopAll(), []);

  function stopAll() {
    playing.current.forEach((a) => { try { a.pause(); } catch { /* 무시 */ } });
    playing.current = [];
  }

  async function save(next: SceneSfx[], key = "save") {
    setBusy(key);
    setError(null);
    try {
      onUpdated(await sfxApi.save(projectId, scene.scene_id, next));
    } catch (e) {
      setError(e instanceof Error ? e.message : "저장하지 못했어요");
    } finally {
      setBusy(null);
    }
  }
  const patch = (id: string, p: Partial<SceneSfx>) => save(items.map((it) => (it.id === id ? { ...it, ...p } : it)), id);

  /** 대사 상자에서 드래그(또는 클릭한 단어) → 고른 글자 위치 */
  function readSelection() {
    const box = boxRef.current;
    const sel = window.getSelection();
    if (!box || !sel || sel.rangeCount === 0 || !box.contains(sel.anchorNode)) return;
    const r = sel.getRangeAt(0);
    const pre = document.createRange();
    pre.setStart(box, 0);
    pre.setEnd(r.startContainer, r.startOffset);
    let start = pre.toString().length;
    let text = r.toString();
    if (!text.trim()) {  // 클릭만 했으면 그 단어 전체
      let a = start;
      let b = start;
      while (a > 0 && !/\s/.test(narration[a - 1])) a--;
      while (b < narration.length && !/\s/.test(narration[b])) b++;
      text = narration.slice(a, b).replace(/[.,!?~…"'“”]+$/u, "");
      start = a;
    } else {
      const lead = text.length - text.trimStart().length;
      start += lead;
      text = text.trim();
    }
    if (!text || narration.slice(start, start + text.length) !== text) return;
    setPick({ char: start, text: text.slice(0, 40) });
  }

  async function addFromPick() {
    if (!pick) return;
    const file = lib?.items[0]?.name;
    if (!file) {
      setError("효과음 폴더가 비어 있어요 — ＋ 효과음 올리기로 먼저 넣어 주세요");
      return;
    }
    await save([...items, { id: newId(), file, char: pick.char, text: pick.text, edge: "start", offset: 0, volume: 70 }], "add");
    setPick(null);
    window.getSelection()?.removeAllRanges();
  }

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setBusy("upload");
    setError(null);
    try {
      let last = "";
      for (const f of Array.from(files)) last = (await sfxApi.upload(f)).name;
      const l = await loadLibrary(true);
      setLib(l);
      setNote(`✅ ${files.length}개 추가됨${last ? ` (${last})` : ""}`);
      window.setTimeout(() => setNote(null), 2500);
    } catch (e) {
      setError(e instanceof Error ? e.message : "올리지 못했어요");
    } finally {
      setBusy(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  function playSound(file: string, volume = 70) {
    stopAll();
    const a = new Audio(sfxApi.fileUrl(file));
    a.volume = Math.min(1, volume / 100);
    playing.current = [a];
    void a.play().catch(() => undefined);
  }

  /** ▶ 이 위치 들어보기: 나레이션을 효과음 1.2초 앞부터 + 효과음을 그 순간에 */
  function playAt(it: SceneSfx, t: number) {
    stopAll();
    if (!scene.voice_url) return playSound(it.file, it.volume);
    const from = Math.max(0, t - 1.2);
    const v = new Audio(`${scene.voice_url}${scene.voice_url.includes("?") ? "&" : "?"}t=${Date.now()}`);
    const s = new Audio(sfxApi.fileUrl(it.file));
    s.volume = Math.min(1, it.volume / 100);
    s.preload = "auto";
    playing.current = [v, s];
    v.addEventListener("loadedmetadata", () => {
      v.currentTime = from;
      void v.play().then(() => {
        window.setTimeout(() => { if (playing.current.includes(s)) void s.play().catch(() => undefined); }, (t - from) * 1000);
        window.setTimeout(() => { if (playing.current.includes(v)) stopAll(); }, (t - from + 2.2) * 1000);
      }).catch(() => undefined);
    }, { once: true });
  }

  const anyEstimated = items.some((it) => resolved.get(it.id)?.method === "estimated");
  const pill = (on: boolean): CSSProperties => ({
    padding: "2px 8px", borderRadius: 999, fontSize: "0.72rem", fontWeight: 800, cursor: "pointer",
    border: on ? "1.5px solid #0e7490" : "1px solid #cbd5e1", background: on ? "#ecfeff" : "#fff", color: on ? "#0e7490" : "#475569",
  });
  const small: CSSProperties = { padding: "2px 7px", borderRadius: 6, border: "1px solid #cbd5e1", background: "#fff", fontSize: "0.72rem", fontWeight: 700, cursor: "pointer" };

  // 대사에 효과음 자리 표시
  const marks = items
    .map((it) => ({ it, at: resolved.get(it.id)?.at ?? (narration.slice(it.char, it.char + it.text.length) === it.text ? it.char : null) }))
    .filter((m): m is { it: SceneSfx; at: number } => m.at !== null && m.at !== undefined)
    .sort((a, b) => a.at - b.at);
  const parts: { text: string; mark?: number }[] = [];
  let cur = 0;
  marks.forEach((m, i) => {
    if (m.at < cur) return;
    if (m.at > cur) parts.push({ text: narration.slice(cur, m.at) });
    parts.push({ text: narration.slice(m.at, m.at + m.it.text.length), mark: items.indexOf(m.it) + 1 });
    cur = m.at + m.it.text.length;
    void i;
  });
  if (cur < narration.length) parts.push({ text: narration.slice(cur) });

  const head = (
    <FoldHead open={open} onToggle={toggleOpen} color="#0e7490">
      <strong style={{ fontSize: "0.85rem" }}>🔊 효과음</strong>
      <span style={{ fontSize: "0.75rem", color: "#334155", marginLeft: 6 }}>
        {items.length ? items.map((it) => `“${it.text}” ${it.file.replace(/\.[^.]+$/, "")}`).join(" · ") : "없음"}
      </span>
    </FoldHead>
  );
  if (!open) {
    return <div style={{ border: "1.5px solid #a5f3fc", background: "#f0fdff", borderRadius: 10, padding: "6px 10px" }}>{head}</div>;
  }
  return (
    <div style={{ border: "1.5px solid #a5f3fc", background: "#f0fdff", borderRadius: 10, padding: "8px 10px", display: "flex", flexDirection: "column", gap: 7 }}>
      {head}
      {!narration.trim() ? (
        <span style={{ fontSize: "0.76rem", color: "#64748b" }}>이 씬에는 나레이션이 없어요 — 효과음은 대사 속 단어에 붙여요.</span>
      ) : (
        <>
          <span style={{ fontSize: "0.72rem", color: "#475569" }}>
            ① 아래 대사에서 효과음을 넣을 단어를 <strong>드래그하거나 클릭</strong> → ② 🔊 여기에 넣기 → ③ 소리·크기 고르기. 효과음은 그 단어에 붙어서 목소리·속도를 바꿔도 따라가요.
          </span>
          <div ref={boxRef} onMouseUp={readSelection} onKeyUp={readSelection}
            style={{ background: "#fff", border: "1px solid #bae6fd", borderRadius: 8, padding: "7px 9px", fontSize: "0.92rem", lineHeight: 1.75, cursor: "text", userSelect: "text", whiteSpace: "pre-wrap" }}>
            {parts.map((p, i) => p.mark ? (
              <mark key={i} title={`효과음 ${p.mark}`} style={{ background: "#cffafe", color: "#0e7490", borderBottom: "2px solid #06b6d4", padding: 0, borderRadius: 2 }}>{p.text}</mark>
            ) : <span key={i}>{p.text}</span>)}
          </div>
          {pick && (
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <span style={{ fontSize: "0.8rem" }}>고른 단어: <strong style={{ color: "#0e7490" }}>“{pick.text}”</strong></span>
              <button type="button" disabled={disabled || busy !== null || items.length >= MAX} onClick={() => void addFromPick()}
                style={{ ...small, background: "#0e7490", color: "#fff", border: "none", padding: "4px 10px" }}>
                {busy === "add" ? "⏳" : items.length >= MAX ? `최대 ${MAX}개` : "🔊 여기에 효과음 넣기"}
              </button>
              <button type="button" style={small} onClick={() => setPick(null)}>취소</button>
            </div>
          )}
        </>
      )}

      {items.map((it, i) => {
        const r = resolved.get(it.id);
        const t = r?.t ?? null;
        const inLib = !lib || lib.items.some((x) => x.name === it.file);
        return (
          <div key={it.id} style={{ background: "#fff", border: `1px solid ${r?.status === "missing" || !inLib ? "#fecaca" : "#e2e8f0"}`, borderRadius: 8, padding: "6px 8px", display: "flex", flexDirection: "column", gap: 5 }}>
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <strong style={{ fontSize: "0.8rem", color: "#0e7490" }}>{i + 1}. “{it.text}”</strong>
              <button type="button" style={pill(it.edge === "start")} disabled={disabled || busy !== null} onClick={() => void patch(it.id, { edge: "start" })}>단어 시작</button>
              <button type="button" style={pill(it.edge === "end")} disabled={disabled || busy !== null} onClick={() => void patch(it.id, { edge: "end" })}>단어 끝</button>
              <span style={{ fontSize: "0.78rem", fontWeight: 800, fontVariantNumeric: "tabular-nums" }}>
                {r?.status === "missing" ? <span style={{ color: "#b91c1c" }}>⚠️ 대사에서 “{it.text}”를 못 찾음 — 다시 골라 주세요</span>
                  : r?.status === "no_voice" || t === null ? <span style={{ color: "#64748b" }}>⏱ 나레이션 음성을 만들면 시각이 정해져요</span>
                    : <>⏱ {t.toFixed(2)}초 <span style={{ fontWeight: 500, color: r?.method === "measured" ? "#047857" : "#b45309" }}>({r?.method === "measured" ? "음성에서 잼" : "글자 수로 추정"})</span></>}
              </span>
              <span style={{ display: "inline-flex", gap: 3, alignItems: "center" }}>
                <button type="button" style={small} disabled={disabled || busy !== null} onClick={() => void patch(it.id, { offset: Math.round((it.offset - 0.05) * 100) / 100 })}>◀ 0.05</button>
                <span style={{ fontSize: "0.72rem", color: "#475569", minWidth: 42, textAlign: "center" }}>{it.offset > 0 ? "+" : ""}{it.offset.toFixed(2)}초</span>
                <button type="button" style={small} disabled={disabled || busy !== null} onClick={() => void patch(it.id, { offset: Math.round((it.offset + 0.05) * 100) / 100 })}>0.05 ▶</button>
              </span>
            </div>
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <select value={it.file} disabled={disabled || busy !== null} onChange={(e) => void patch(it.id, { file: e.target.value })}
                style={{ maxWidth: 220, fontSize: "0.78rem", padding: "2px 4px", borderRadius: 6, border: inLib ? "1px solid #cbd5e1" : "1.5px solid #ef4444" }}>
                {!inLib && <option value={it.file}>⚠️ {it.file} (폴더에 없음)</option>}
                {(lib?.items ?? []).map((x) => <option key={x.name} value={x.name}>{x.name} ({x.duration.toFixed(1)}초)</option>)}
              </select>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: "0.72rem", color: "#475569" }}>
                크기
                <input type="range" min={0} max={200} step={5} defaultValue={it.volume} key={`${it.id}-${it.volume}`} disabled={disabled || busy !== null}
                  onMouseUp={(e) => void patch(it.id, { volume: Number((e.target as HTMLInputElement).value) })}
                  onKeyUp={(e) => void patch(it.id, { volume: Number((e.target as HTMLInputElement).value) })}
                  onTouchEnd={(e) => void patch(it.id, { volume: Number((e.target as HTMLInputElement).value) })}
                  style={{ width: 90, accentColor: "#0e7490" }} />
                <span style={{ minWidth: 34 }}>{it.volume}%</span>
              </label>
              <button type="button" style={small} onClick={() => playSound(it.file, it.volume)}>▶ 소리만</button>
              <button type="button" style={{ ...small, borderColor: "#67e8f9", color: "#0e7490" }} disabled={t === null}
                onClick={() => t !== null && playAt(it, t)}>▶ 이 위치 들어보기</button>
              <button type="button" style={{ ...small, color: "#b91c1c", borderColor: "#fecaca", marginLeft: "auto" }} disabled={disabled || busy !== null}
                onClick={() => void save(items.filter((x) => x.id !== it.id), `del${it.id}`)}>{busy === `del${it.id}` ? "⏳" : "🗑"}</button>
            </div>
          </div>
        );
      })}

      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", fontSize: "0.72rem", color: "#475569" }}>
        <button type="button" style={small} disabled={busy !== null} onClick={() => fileRef.current?.click()}>{busy === "upload" ? "⏳ 올리는 중…" : "＋ 효과음 올리기"}</button>
        <input ref={fileRef} type="file" accept=".mp3,.wav,.m4a,.aac,.ogg,.flac,audio/*" multiple hidden onChange={(e) => void upload(e.target.files)} />
        <button type="button" style={small} disabled={busy !== null} onClick={() => { setLibErr(null); loadLibrary(true).then(setLib).catch((e) => setLibErr(e instanceof Error ? e.message : "실패")); }}>🔄 폴더 다시 읽기</button>
        {anyEstimated && scene.voice_url && (
          <button type="button" style={{ ...small, borderColor: "#fcd34d", color: "#b45309" }} disabled={disabled || busy !== null}
            onClick={async () => { setBusy("measure"); setError(null); try { onUpdated(await sfxApi.measure(projectId, scene.scene_id)); } catch (e) { setError(e instanceof Error ? e.message : "실패"); } finally { setBusy(null); } }}>
            {busy === "measure" ? "⏳ 재는 중…" : "🎯 음성에서 단어 시각 재기"}
          </button>
        )}
        <span>내 효과음 폴더: <code style={{ fontSize: "0.7rem" }}>{lib?.dir ?? "outputs/_sfx"}</code> · {lib ? `${lib.items.length}개` : "…"}</span>
        {note && <span style={{ color: "#047857", fontWeight: 700 }}>{note}</span>}
      </div>
      {items.length > 0 && <span style={{ fontSize: "0.7rem", color: "#0e7490" }}>바꾼 효과음은 🎞️ 합치기에서 <strong>다시 합치기</strong>를 누르면 들어가요. 합칠 때 음성에서 단어 시각을 자동으로 재요.</span>}
      {(error || libErr) && <span style={{ fontSize: "0.74rem", color: "#b91c1c" }}>⚠️ {error || libErr}</span>}
    </div>
  );
}
