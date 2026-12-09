import { useEffect, useRef, useState } from "react";

import { clipRoomApi, fetchProductionState, type ClipRoomState, type SceneCutState } from "../api";
import type { ProductionState, VideoSceneItem } from "../types";

/**
 * ✂️ 컷 작업실 — 원본 영상에서 원하는 구간만 잘라 컷으로 저장 → 🤖 글자 지우기 → 📁 폴더 / ➡️ 씬 영상으로.
 * 자동 / 템플릿 / 쇼핑쇼츠 공통 (씬 제작 칸).
 */
export function ClipRoom({ projectId, scenes, onUpdated }: { projectId: string; scenes: readonly VideoSceneItem[]; onUpdated: (next: ProductionState) => void }) {
  const [open, setOpen] = useState(false);
  const [st, setSt] = useState<ClipRoomState | null>(null);
  const [src, setSrc] = useState("");
  const [cuts, setCuts] = useState<number[]>([]);
  const [t0, setT0] = useState<number | null>(null);
  const [t1, setT1] = useState<number | null>(null);
  const [busy, setBusy] = useState("");
  const [target, setTarget] = useState<Record<string, string>>({});
  const vid = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    if (open && !st) void clipRoomApi.get(projectId).then(adopt).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, projectId]);
  useEffect(() => {
    setCuts([]);
    if (src) void clipRoomApi.cuts(projectId, src).then((r) => setCuts(r.cuts ?? [])).catch(() => undefined);
  }, [projectId, src]);

  function adopt(s: ClipRoomState) {
    setSt(s);
    if (!src && s.sources.length) setSrc(s.sources[0].name);
  }
  async function go(key: string, fn: () => Promise<ClipRoomState>, refreshScenes = false) {
    setBusy(key);
    try {
      const s = await fn();
      adopt(s);
      if (s.added && s.sources.some((x) => x.name === s.added)) setSrc(s.added);  // 방금 올린 원본으로
      if (refreshScenes) onUpdated(await fetchProductionState(projectId));
    } catch (e) {
      window.alert((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  const now = () => Math.round((vid.current?.currentTime ?? 0) * 100) / 100;
  const seek = (t: number) => vid.current && (vid.current.currentTime = t);
  const source = st?.sources.find((s) => s.name === src);
  const b = (on = false) => ({ padding: "4px 10px", fontSize: "12.5px", borderRadius: 6, cursor: busy ? "default" : "pointer",
    border: on ? "1px solid #7c3aed" : "1px solid #cbd5e1", background: on ? "#ede9fe" : "#fff", color: "#1e293b", fontWeight: on ? 700 : 500 });

  return (
    <div style={{ flex: "1 1 100%", border: "1px solid #c4b5fd", borderRadius: 10, background: open ? "#faf5ff" : "#f3e8ff" }}>
      <div onClick={() => setOpen(!open)} style={{ padding: "8px 12px", cursor: "pointer", display: "flex", alignItems: "center", gap: 8 }}>
        <strong style={{ color: "#5b21b6" }}>✂️ 컷 작업실</strong>
        <span style={{ fontSize: 12, color: "#64748b" }}>원본 영상 → 원하는 구간만 컷으로 저장 → 🤖 글자 지우기 → 📁 폴더 / ➡️ 씬 영상으로</span>
        <span style={{ marginLeft: "auto", fontSize: 12, color: "#5b21b6", fontWeight: 700 }}>{open ? "▲ 접기" : "▼ 펼치기"}</span>
      </div>
      {open && st && (
        <div style={{ padding: "0 12px 12px", display: "flex", flexDirection: "column", gap: 10 }}>
          {/* 1. 원본 */}
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <b style={{ fontSize: 12.5 }}>① 원본</b>
            {st.sources.map((s) => (
              <button key={s.name} type="button" style={b(s.name === src)} onClick={() => setSrc(s.name)}>{s.name}</button>
            ))}
            <label style={b()}>
              {busy === "up" ? "⏳ 올리는 중…" : "📼 영상 올리기"}
              <input type="file" accept="video/*" hidden disabled={!!busy}
                onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void go("up", () => clipRoomApi.upload(projectId, f)); }} />
            </label>
          </div>
          {/* 2. 구간 잡기 */}
          {source && (
            <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "flex-start" }}>
              <video ref={vid} src={source.url} controls style={{ width: 220, maxHeight: 390, background: "#000", borderRadius: 8 }} />
              <div style={{ display: "flex", flexDirection: "column", gap: 8, minWidth: 240 }}>
                <b style={{ fontSize: 12.5 }}>② 보면서 구간 잡기</b>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <button type="button" style={b(t0 !== null)} onClick={() => setT0(now())}>⏮ 여기서 시작 {t0 !== null ? `(${t0}초)` : ""}</button>
                  <button type="button" style={b(t1 !== null)} onClick={() => setT1(now())}>여기서 끝 ⏭ {t1 !== null ? `(${t1}초)` : ""}</button>
                </div>
                {cuts.length > 0 && (
                  <div style={{ fontSize: 12, color: "#475569", display: "flex", gap: 4, flexWrap: "wrap", alignItems: "center" }}>
                    화면 바뀌는 곳:
                    {cuts.map((c) => (
                      <button key={c} type="button" style={{ ...b(), padding: "2px 7px", fontSize: 11.5 }} onClick={() => seek(c)} title="눌러서 그 위치로">{c}초</button>
                    ))}
                  </div>
                )}
                <button type="button" disabled={!!busy || t0 === null || t1 === null || t1 <= t0}
                  style={{ ...b(true), background: "#7c3aed", color: "#fff", alignSelf: "flex-start" }}
                  onClick={() => void go("cut", () => clipRoomApi.cut(projectId, src, t0!, t1!).then((s) => { setT0(null); setT1(null); return s; }))}>
                  {busy === "cut" ? "⏳ 자르는 중…" : `✂️ 이 구간 컷으로 저장${t0 !== null && t1 !== null && t1 > t0 ? ` (${(t1 - t0).toFixed(1)}초)` : ""}`}
                </button>
              </div>
            </div>
          )}
          {!source && <span style={{ fontSize: 12.5, color: "#64748b" }}>원본 영상이 없어요 — 📼 영상 올리기로 넣어 주세요.</span>}
          {/* 3. 저장된 컷 */}
          {st.clips.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <b style={{ fontSize: 12.5 }}>③ 저장된 컷 {st.clips.length}개</b>
                <button type="button" style={b()} onClick={() => void go("folder", () => clipRoomApi.openFolder(projectId))}>📁 폴더 열기</button>
                <span style={{ fontSize: 11.5, color: "#64748b" }}>{st.folder}</span>
              </div>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                {st.clips.map((c) => (
                  <div key={c.name} style={{ width: 150, display: "flex", flexDirection: "column", gap: 4, fontSize: 12 }}>
                    <video src={c.url} controls style={{ width: 150, height: 266, background: "#000", borderRadius: 6 }} />
                    <b>{c.name} · {c.secs}초{c.erased ? " · 🤖 지움" : ""}</b>
                    <button type="button" style={b()} disabled={!!busy}
                      onClick={() => window.confirm(`${c.name} 화면 글자를 AI로 지울까요? (약 ${Math.min(15, Math.max(1, Math.round(c.secs)))}크레딧 · 원래 영상은 백업)`) &&
                        void go(`e${c.name}`, () => clipRoomApi.erase(projectId, c.name))}>
                      {busy === `e${c.name}` ? "⏳ 지우는 중…" : "🤖 글자 지우기"}
                    </button>
                    {c.erased && <button type="button" style={b()} disabled={!!busy} onClick={() => void go("u", () => clipRoomApi.erase(projectId, c.name, true))}>↩️ 지우기 전으로</button>}
                    <div style={{ display: "flex", gap: 4 }}>
                      <select value={target[c.name] ?? "new"} onChange={(e) => setTarget({ ...target, [c.name]: e.target.value })} style={{ flex: 1, fontSize: 12 }}>
                        <option value="new">➕ 새 씬</option>
                        {scenes.map((s) => <option key={s.scene_id} value={s.scene_id}>씬 {s.scene_id}</option>)}
                      </select>
                      <button type="button" style={b()} disabled={!!busy}
                        onClick={() => void go("s", () => clipRoomApi.toScene(projectId, c.name, (target[c.name] ?? "new") === "new" ? null : Number(target[c.name])), true)}>
                        ➡️ 넣기
                      </button>
                    </div>
                    <div style={{ display: "flex", gap: 4 }}>
                      <a href={c.url} download={c.name} style={{ ...b(), textAlign: "center", flex: 1, textDecoration: "none" }}>⬇️ 받기</a>
                      <button type="button" style={b()} disabled={!!busy} onClick={() => window.confirm(`${c.name}을 지울까요?`) && void go("d", () => clipRoomApi.remove(projectId, c.name))}>🗑️</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** 📼 원본 → 씬 영상: 원본 컷에서 구간마다 조각(씬1-1, 1-2…) → 고른 조각 합치기 → 씬 영상으로. */
export function GuideCutBlock({ projectId, scene, disabled, onUpdated }: { projectId: string; scene: VideoSceneItem; disabled?: boolean; onUpdated: (next: ProductionState) => void }) {
  const vid = useRef<HTMLVideoElement | null>(null);
  const [open, setOpen] = useState(true);
  const [dur, setDur] = useState(0);
  const [t0, setT0] = useState(0);
  const [t1, setT1] = useState<number | null>(null);
  const [erase, setErase] = useState(true);
  const [st, setSt] = useState<SceneCutState | null>(null);
  const [sel, setSel] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const sid = scene.scene_id;
  useEffect(() => {
    void clipRoomApi.scene(projectId, sid).then(adopt).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, sid, scene.guide_clip_url]);
  if (!scene.guide_clip_url) return null;

  function adopt(s: SceneCutState) {
    setSt(s);
    setSel((cur) => [...cur.filter((n) => s.pieces.some((p) => p.name === n)), ...s.pieces.filter((p) => !(st?.pieces ?? []).some((q) => q.name === p.name)).map((p) => p.name)]);
  }
  async function go(key: string, fn: () => Promise<unknown>, after?: () => Promise<void>) {
    setBusy(key);
    try {
      await fn();
      adopt(await clipRoomApi.scene(projectId, sid));
      if (after) await after();
    } catch (e) {
      window.alert((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  const send = (name: string) =>
    void go("send", () => clipRoomApi.toScene(projectId, name, sid), async () => onUpdated(await fetchProductionState(projectId)));
  const end = t1 ?? dur;
  const now = () => Math.round((vid.current?.currentTime ?? 0) * 100) / 100;
  const next = (st?.pieces.length ? Math.max(...st.pieces.map((p) => Number(p.name.split("-")[1].split(".")[0]))) : 0) + 1;
  const b = { padding: "4px 10px", fontSize: "12.5px", borderRadius: 6, border: "1px solid #cbd5e1", background: "#fff", cursor: "pointer" };
  const green = { ...b, background: "#047857", color: "#fff", border: "1px solid #047857", fontWeight: 700 };
  const off = disabled || !!busy;
  const tile = (p: { name: string; url: string; secs: number; erased: boolean }, label: string, check: boolean) => (
    <div key={p.name} style={{ width: 120, display: "flex", flexDirection: "column", gap: 3, fontSize: 11.5 }}>
      <video src={p.url} controls style={{ width: 120, height: 213, background: "#000", borderRadius: 6, outline: check && sel.includes(p.name) ? "3px solid #047857" : "none" }} />
      <label style={{ display: "flex", gap: 4, alignItems: "center", fontWeight: 700 }}>
        {check && <input type="checkbox" checked={sel.includes(p.name)} onChange={() => setSel(sel.includes(p.name) ? sel.filter((n) => n !== p.name) : [...sel, p.name])} />}
        {label} · {p.secs}초{p.erased ? " · 🤖" : ""}
      </label>
      {check && (
        <div style={{ display: "flex", gap: 3 }}>
          {p.erased && <button type="button" style={{ ...b, padding: "2px 5px", fontSize: 11 }} disabled={off} title="글자 지우기 전으로" onClick={() => void go("u", () => clipRoomApi.erase(projectId, p.name, true))}>↩️</button>}
          <button type="button" style={{ ...b, padding: "2px 5px", fontSize: 11 }} disabled={off} title="씬 영상으로 바로 보내기" onClick={() => send(p.name)}>✅ 씬 {sid}로</button>
          <button type="button" style={{ ...b, padding: "2px 5px", fontSize: 11 }} disabled={off} onClick={() => window.confirm(`${label}을 지울까요?`) && void go("d", () => clipRoomApi.remove(projectId, p.name))}>🗑️</button>
        </div>
      )}
    </div>
  );

  return (
    <div style={{ border: "1px solid #a7f3d0", background: "#f0fdf4", borderRadius: 8, padding: "8px 10px", display: "flex", flexDirection: "column", gap: 8 }}>
      <div onClick={() => setOpen(!open)} style={{ display: "flex", alignItems: "center", cursor: "pointer" }}>
        <b style={{ color: "#047857", fontSize: 13 }}>📼 원본 → 씬 영상 {st?.pieces.length ? `· 조각 ${st.pieces.length}개` : ""}</b>
        <span style={{ marginLeft: "auto", fontSize: 12, color: "#047857", fontWeight: 700 }}>{open ? "▲ 접기" : "▼ 펼치기"}</span>
      </div>
      {open && (
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "flex-start" }}>
          {/* 왼쪽: 원본 + 구간 */}
          <div style={{ display: "flex", gap: 10 }}>
            <video ref={vid} src={scene.guide_clip_url} controls onLoadedMetadata={(e) => setDur(Math.round(e.currentTarget.duration * 100) / 100)}
              style={{ width: 150, maxHeight: 266, background: "#000", borderRadius: 6 }} />
            <div style={{ display: "flex", flexDirection: "column", gap: 7, fontSize: 12.5 }}>
              <button type="button" style={b} onClick={() => setT0(now())}>⏮ 여기서 시작 ({t0}초)</button>
              <button type="button" style={b} onClick={() => setT1(now())}>여기서 끝 ⏭ ({end}초)</button>
              {(st?.cuts.length ?? 0) > 0 && (
                <div style={{ display: "flex", gap: 4, flexWrap: "wrap", alignItems: "center", color: "#475569", maxWidth: 200 }}>
                  화면 바뀌는 곳:
                  {st!.cuts.map((c) => (
                    <button key={c} type="button" style={{ ...b, padding: "2px 7px", fontSize: 11.5 }} onClick={() => vid.current && (vid.current.currentTime = c)}>{c}초</button>
                  ))}
                </div>
              )}
              <label style={{ display: "flex", gap: 5, alignItems: "center" }}>
                <input type="checkbox" checked={erase} onChange={(e) => setErase(e.target.checked)} />
                🤖 글자 지우기 (약 {Math.min(15, Math.max(1, Math.round(end - t0)))}크레딧)
              </label>
              <button type="button" style={green} disabled={off || end - t0 < 0.3}
                onClick={() => void go("add", () => clipRoomApi.addPiece(projectId, sid, t0, end, erase), async () => { setT0(0); setT1(null); })}>
                {busy === "add" ? "⏳ 만드는 중…" : `➕ 씬${sid}-${next} 추가`}
              </button>
            </div>
          </div>
          {/* 오른쪽: 조각 미리보기 · 합치기 · 보내기 */}
          {st && st.pieces.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8, borderLeft: "1px dashed #a7f3d0", paddingLeft: 14 }}>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {st.pieces.map((p) => tile(p, p.name.replace(".mp4", "").replace(/^씬0?/, "씬"), true))}
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                <button type="button" style={b} disabled={off || sel.length < 1}
                  onClick={() => void go("merge", () => clipRoomApi.mergePieces(projectId, sid, sel))}>
                  {busy === "merge" ? "⏳ 합치는 중…" : `🔗 선택한 조각 ${sel.length}개 합치기`}
                </button>
                {busy === "send" && <span style={{ fontSize: 12 }}>⏳ 씬에 넣는 중…</span>}
              </div>
              {st.merged && (
                <div style={{ display: "flex", gap: 10, alignItems: "flex-end" }}>
                  {tile(st.merged, "합친 영상", false)}
                  <button type="button" style={green} disabled={off} onClick={() => send(st.merged!.name)}>✅ 이 영상을 씬 {sid} 영상으로</button>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <span style={{ fontSize: 11, color: "#92400e" }}>⚠️ 원본 영상을 그대로 쓰는 방식 — 사용 허락을 받은 영상만 쓰세요.</span>
    </div>
  );
}

/** 🛍️ 쇼츠: 📼 레퍼런스 영상 URL → 씬별 나누기 (화면 바뀌는 곳마다 씬 카드, 각 씬에 원본 컷). */
export function ShopReferenceBlock({ projectId, hasScenes, onUpdated, pickedUrl }: { projectId: string; hasScenes: boolean; onUpdated: (next: ProductionState) => void; pickedUrl?: string }) {
  const [url, setUrl] = useState("");
  useEffect(() => { if (pickedUrl) setUrl(pickedUrl.split("#")[0]); }, [pickedUrl]);  // ① 리서치에서 고른 영상
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const run = (append: boolean) => {
    if (!append && hasScenes && !window.confirm("지금 있는 씬 카드를 모두 지우고 새로 나눌까요?")) return;
    setBusy(true);
    setMsg("⏳ 영상 받고 씬별로 나누는 중… (영상 길이에 따라 1~2분)");
    clipRoomApi.reference(projectId, url.trim(), append)
      .then((r) => { onUpdated(r.state); setMsg(`✅ 씬 ${r.made}개로 나눴어요 — 아래 씬 카드의 📼 원본 → 씬 영상에서 다듬으세요`); })
      .catch((e: Error) => setMsg(`⚠️ ${e.message}`))
      .finally(() => setBusy(false));
  };
  const btn = { padding: "8px 14px", borderRadius: 8, fontWeight: 700, cursor: "pointer", border: "1px solid #c2410c" };
  return (
    <div id="shop-reference" style={{ gridColumn: "1 / -1", padding: "12px 14px", borderRadius: 10, background: "#fff7ed", border: "1px solid #fdba74", display: "flex", flexDirection: "column", gap: 8 }}>
      <b style={{ color: "#9a3412" }}>📼 레퍼런스 영상</b>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="영상 주소 붙여넣기 (유튜브 쇼츠·틱톡·인스타 릴스 등)" disabled={busy}
          style={{ flex: "1 1 320px", padding: "8px 10px", borderRadius: 8, border: "1px solid #fdba74" }} />
        <button type="button" disabled={busy || !url.trim()} onClick={() => run(false)} style={{ ...btn, background: "#c2410c", color: "#fff" }}>
          {busy ? "⏳ 나누는 중…" : hasScenes ? "✂️ 새로 나누기 (기존 씬 지움)" : "✂️ 씬별 나누기"}
        </button>
        {hasScenes && (
          <button type="button" disabled={busy || !url.trim()} onClick={() => run(true)} style={{ ...btn, background: "#fff", color: "#c2410c" }}>➕ 뒤에 이어 붙이기</button>
        )}
      </div>
      {msg && <span style={{ fontSize: 12.5, color: msg.startsWith("⚠️") ? "#b91c1c" : "#9a3412" }}>{msg}</span>}
      <span style={{ fontSize: 11.5, color: "#92400e" }}>⚠️ 원본 영상을 그대로 쓰는 방식 — 사용 허락을 받은 영상만 쓰세요.</span>
    </div>
  );
}

/** ⬇️ 이 씬 받기 — 미리보기(나레이션 + 자막 + 효과)가 있으면 그것, 없으면 씬 영상. */
export function SceneDownloadLink({ scene }: { scene: VideoSceneItem }) {
  const url = scene.preview_url || scene.generated_video_url;
  if (!url) return null;
  return (
    <a href={url} download={`씬${String(scene.scene_id).padStart(2, "0")}.mp4`} className="secondary-button"
      title={scene.preview_url ? "나레이션 + 자막 + 효과가 들어간 이 씬 미리보기" : "이 씬 영상 (아직 미리보기 없음)"}
      style={{ textDecoration: "none", width: "auto", display: "inline-block" }}>
      ⬇️ 이 씬 받기
    </a>
  );
}
