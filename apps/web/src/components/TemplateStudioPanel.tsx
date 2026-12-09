import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { templateApi, type TemplateGeneratePayload, type TemplatePreview, type TemplateState, type TemplateTake } from "../api";

/** 🧩 ⑦ 템플릿 — AI:ON 쇼핑 쇼츠 팩토리 스킬 방식 그대로
 *  1 템플릿(형식·아바타·사진) → 2 주요 요청사항(손 위주 등 + 템플릿 안내) → 3 크레딧 확인 후 완성 영상 → 4 필요할 때만 씬별 수정 */

export function TemplateStudioPanel({ projectId, hasScenes, sceneCount = 0, onImported }: {
  projectId: string;
  hasScenes: boolean;
  /** 지금 씬 카드 수 (➕ 이어 붙이기 시작 번호) */
  sceneCount?: number;
  onImported: () => void | Promise<void>;
}) {
  const [st, setSt] = useState<TemplateState | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"" | "preview" | "generate" | "import" | "select" | "delete" | "reference">("");
  const [useRef, setUseRef] = useState(false);
  const [refAvatar, setRefAvatar] = useState(false);
  const [refTrim, setRefTrim] = useState(true);
  const [mode, setMode] = useState("UGC");
  const [avatar, setAvatar] = useState("");
  const [photos, setPhotos] = useState<string[]>([]);
  const [requests, setRequests] = useState<string[]>([]);
  const [guide, setGuide] = useState("");
  const [hook, setHook] = useState("");
  const [product, setProduct] = useState("");
  const [script, setScript] = useState("");
  const [preset, setPreset] = useState("720p-12");
  const [audio, setAudio] = useState(true);
  const [check, setCheck] = useState<(TemplatePreview & { balance: number | null }) | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [big, setBig] = useState<TemplateTake | null>(null);
  const [splitTake, setSplitTake] = useState<string | null>(null);
  const [splitErr, setSplitErr] = useState("");

  function adopt(s: TemplateState, first: boolean) {
    setSt(s);
    if (!first) return;
    const set = s.settings || {};
    const d = s.defaults;
    setMode(set.mode || d.mode || "UGC");
    setAvatar(set.avatar_id || d.avatar_id || "");
    const names = new Set(s.photos.map((p) => p.name));
    const want = (set.photos || d.photos || []).filter((n) => names.has(n));
    setPhotos(want.length ? want : d.photos);
    setRequests(set.requests || d.requests || []);
    setProduct(set.product || d.product || "");
    setScript(d.script || "");
    setGuide(d.guide || d.scene || "");
    setHook(d.hook || "");
    setPreset(`${set.resolution || d.resolution || "720p"}-${set.duration || d.duration || 12}`);
  }

  useEffect(() => {
    let alive = true;
    setSt(null);
    templateApi.get(projectId).then((s) => alive && adopt(s, true)).catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [projectId]);

  useEffect(() => {
    if (busy !== "generate") return;
    setElapsed(0);
    const t = window.setInterval(() => setElapsed((v) => v + 1), 1000);
    return () => window.clearInterval(t);
  }, [busy]);

  // 설정을 바꾸면 확인을 다시 받음
  useEffect(() => { setCheck(null); }, [mode, avatar, photos, requests, guide, hook, product, script, preset, audio, useRef, refAvatar]);

  const [resolution, durationText] = preset.split("-");
  const duration = Number(durationText);
  const payload = (): TemplateGeneratePayload => ({
    mode, avatar_id: avatar, photos, script, guide, hook, product, requests, resolution, duration, audio,
    use_reference: useRef, ref_avatar: refAvatar,
  });

  async function run<T>(kind: typeof busy, fn: () => Promise<T>): Promise<T | null> {
    setBusy(kind);
    setError("");
    try {
      return await fn();
    } catch (e) {
      setError((e as Error).message);
      return null;
    } finally {
      setBusy("");
    }
  }

  async function confirmCheck() {
    if (!script.trim() && !requests.includes("asmr")) { setError("대사가 비어 있어요 — ⑥ 씬 대본을 먼저 만들거나 대사를 적어 주세요"); return; }
    if (photos.length === 0) { setError("상품 사진을 1장 이상 골라 주세요 (정면·측면 추천)"); return; }
    const r = await run("preview", async () => {
      const [p, balance] = await Promise.all([templateApi.preview(projectId, payload()), templateApi.balance()]);
      return { ...p, balance };
    });
    if (r) setCheck(r);
  }

  async function generate() {
    const s = await run("generate", () => templateApi.generate(projectId, payload()));
    if (s) { adopt(s, false); setCheck(null); }
  }

  async function makeReference() {
    if (!window.confirm(`원본 영상을 H.264·720p${refTrim ? "·앞 15초" : ""}로 바꿔 Higgsfield에 올리고 장면 구성·속도·훅·나레이션 흐름을 분석해요.\n보통 3~5분 걸려요. 진행할까요?`)) return;
    const s = await run("reference", () => templateApi.makeReference(projectId, refTrim));
    if (s) { adopt(s, false); setUseRef(true); }
  }

  async function importTake(take: TemplateTake, append = false) {
    let replace = false;
    if (hasScenes && !append) {
      if (!window.confirm(`${take.file}로 씬을 새로 나눌까요?\n(지금 있는 씬 카드는 모두 지워지고 씬 1부터 다시 시작해요)`)) return;
      replace = true;
    }
    setSplitErr("");
    setBusy("import");
    try {
      const s = await templateApi.importTake(projectId, take.id, replace, append);
      adopt(s, false);
      await onImported();
    } catch (e) {
      setSplitErr((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  const togglePhoto = (name: string) =>
    setPhotos((cur) => (cur.includes(name) ? cur.filter((n) => n !== name) : cur.length >= 3 ? cur : [...cur, name]));
  const toggleReq = (key: string) =>
    setRequests((cur) => (cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key]));

  if (!st) return <div className="muted" style={{ padding: 8 }}>{error || "불러오는 중…"}</div>;

  const credits = (r: string, d: number) => st.cost_hint.find((c) => c.resolution === r && c.duration === d)?.credits;
  const shortOfCredits = check && check.balance != null && check.credits != null && check.balance < check.credits;

  return (
    <div style={{ display: "grid", gap: 14 }}>
      {st.draft ? (
        <div style={{ padding: "8px 12px", borderRadius: 8, background: "#f5f3ff", border: "1px solid #c4b5fd", fontSize: "0.82rem", color: "#5b21b6" }}>
          📋 ⑤ 기획 <b>{String(st.draft.plan_index ?? "").padStart(3, "0")} · {st.draft.format}</b>{st.draft.title ? ` · ${st.draft.title}` : ""} 에서 대사·훅·형식을 가져왔어요. (다른 편은 ⑤ 기획 카드의 🧩 버튼)
        </div>
      ) : (
        <div style={{ padding: "8px 12px", borderRadius: 8, background: "#fff7ed", border: "1px solid #fed7aa", fontSize: "0.82rem", color: "#9a3412" }}>
          먼저 위 ⑤ 기획에서 편을 고르고 <b>🧩 이 편으로 템플릿 만들기</b>를 눌러 주세요 — 대사·훅·형식이 여기로 채워져요. (직접 적어도 돼요)
        </div>
      )}
      <Step n={1} title="템플릿 — 스킬 방식 그대로 (Marketing Studio · 세로 9:16)">
        <Label>형식</Label>
        <Row>
          {st.modes.map((m) => (
            <button key={m.key} type="button" style={chip(mode === m.key)} onClick={() => setMode(m.key)}>{m.label}</button>
          ))}
        </Row>
        <Label>아바타 (목소리·몸 일관성용 — 화면은 제품 중심){requests.includes("hands") ? " · ✋ 손 위주라 아바타는 안 보내요" : ""}</Label>
        <Row>
          <button type="button" onClick={() => setAvatar("")} style={{ ...chip(avatar === ""), alignSelf: "center" }}>🚫 없음</button>
          {st.avatars.map((a) => (
            <button key={a.id} type="button" onClick={() => setAvatar(a.id)} title={a.name}
              style={{ padding: 2, borderRadius: 10, border: `2px solid ${avatar === a.id ? "#7c3aed" : "transparent"}`, background: "none", cursor: "pointer" }}>
              <img src={a.preview} alt={a.name} style={{ width: 50, height: 66, objectFit: "cover", borderRadius: 8, display: "block" }} />
              <div style={{ fontSize: "0.7rem", fontWeight: 700 }}>{a.name}{a.gender === "male" ? " ♂" : ""}</div>
            </button>
          ))}
        </Row>
        <Label>상품 사진 — 정면·측면 추천, 최대 3장 ({photos.length}장)</Label>
        {st.photos.length === 0 ? (
          <div style={{ fontSize: "0.82rem", color: "#b45309" }}>④ 상품 사진이 없어요 — 위 ④에서 정면·측면 사진을 먼저 넣어 주세요.</div>
        ) : (
          <Row>
            {st.photos.map((p) => {
              const on = photos.includes(p.name);
              return (
                <button key={p.name} type="button" onClick={() => togglePhoto(p.name)}
                  style={{ padding: 0, border: `3px solid ${on ? "#7c3aed" : "#e4e4e7"}`, borderRadius: 8, background: "none", cursor: "pointer", position: "relative" }}>
                  <img src={p.url} alt={p.name} style={{ width: 68, height: 68, objectFit: "cover", borderRadius: 5, display: "block", opacity: on ? 1 : 0.5 }} />
                  {on && <span style={{ position: "absolute", top: 2, right: 4, color: "#7c3aed", fontWeight: 900 }}>✓</span>}
                </button>
              );
            })}
          </Row>
        )}
        <div style={{ marginTop: 12, border: `2px solid ${useRef ? "#7c3aed" : "#e9d5ff"}`, borderRadius: 10, padding: 10, background: useRef ? "#f5f3ff" : "#fcfaff" }}>
          <label style={{ fontWeight: 800, color: "#5b21b6", cursor: "pointer" }}>
            <input type="checkbox" checked={useRef} disabled={st.reference.status !== "ready"} onChange={(e) => setUseRef(e.target.checked)} /> 📼 원본 구성 따라 만들기 (원본 영상 레퍼런스)
          </label>
          <div className="muted" style={{ fontSize: "0.75rem", margin: "2px 0 8px" }}>
            Higgsfield가 원본 영상의 장면 구성·컷 속도·훅·나레이션 흐름을 분석해 그대로 따라가고, 제품만 우리 사진으로 바꿔요. (훅·장소 선택과는 같이 못 써요)
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "flex-start", flexWrap: "wrap" }}>
            {st.reference.source_url ? (
              <video src={st.reference.source_url} controls muted playsInline preload="metadata" style={{ width: 110, aspectRatio: "9 / 16", background: "#000", borderRadius: 8 }} />
            ) : (
              <div style={{ width: 110, aspectRatio: "9 / 16", background: "#f4f4f5", borderRadius: 8, display: "grid", placeItems: "center", fontSize: "0.72rem", textAlign: "center", padding: 6 }}>원본 영상 없음</div>
            )}
            <div style={{ display: "grid", gap: 6, fontSize: "0.8rem", flex: 1, minWidth: 220 }}>
              <div>원본: <b>{st.reference.source_name ? (st.reference.own_source ? `직접 올린 영상` : `② 가이드 원본 (${st.reference.source_name})`) : "없음"}</b></div>
              <div>레퍼런스: {st.reference.status === "ready"
                ? (st.reference.source_codec
                  ? <b style={{ color: "#15803d" }}>✅ 준비됨 ({st.reference.created_at?.slice(5, 16).replace("T", " ")}) · 원본 {st.reference.source_codec?.toUpperCase()} {st.reference.source_size} {st.reference.source_secs}초 → H.264 720p {st.reference.used_secs}초 사용</b>
                  : <b style={{ color: "#b45309" }}>⚠️ 예전 방식으로 분석됨 — 🔁 다시 분석해 주세요 (원본이 AV1·360p라 생성이 실패했을 수 있어요)</b>)
                : <b style={{ color: "#b45309" }}>아직 없음</b>}</div>
              <label style={{ fontSize: "0.78rem" }}>
                <input type="checkbox" checked={refTrim} onChange={(e) => setRefTrim(e.target.checked)} /> 앞 15초만 분석 (권장 — 만드는 영상이 12~15초)
              </label>
              <Row>
                <button type="button" disabled={!!busy || !st.reference.source_url} onClick={makeReference}
                  style={{ fontWeight: 800, borderColor: "#7c3aed", color: "#5b21b6" }}>
                  {busy === "reference" ? "🔎 원본 분석 중… (3~5분)" : st.reference.status === "ready" ? "🔁 다시 분석" : "🔎 원본 영상 분석해서 레퍼런스 만들기"}
                </button>
                <label style={{ border: "1px solid #d4d4d8", borderRadius: 6, padding: "3px 8px", cursor: "pointer", background: "#fff" }}>
                  📂 다른 원본 영상 올리기
                  <input type="file" accept="video/*" style={{ display: "none" }} onChange={async (e) => {
                    const f = e.target.files?.[0];
                    e.target.value = "";
                    if (!f) return;
                    const s = await run("reference", () => templateApi.uploadReference(projectId, f));
                    if (s) { adopt(s, false); setUseRef(false); }
                  }} />
                </label>
                {(st.reference.id || st.reference.own_source) && (
                  <button type="button" disabled={!!busy} onClick={async () => { const s = await run("reference", () => templateApi.clearReference(projectId)); if (s) { adopt(s, false); setUseRef(false); } }}>✕ 레퍼런스 지우기</button>
                )}
              </Row>
              {useRef && (
                <label style={{ fontSize: "0.78rem" }}>
                  <input type="checkbox" checked={refAvatar} onChange={(e) => setRefAvatar(e.target.checked)} /> 아바타도 넣기 (끄면 인물을 억지로 넣지 않고 원본 구성대로)
                </label>
              )}
              <div className="muted" style={{ fontSize: "0.72rem" }}>⚠️ 남의 영상은 구성 참고용 — 결과물은 새로 생성된 영상이에요. 원본 화면·소리는 들어가지 않아요.</div>
            </div>
          </div>
        </div>
      </Step>

      <Step n={2} title="주요 요청사항 전달">
        <Row>
          {st.requests.map((r) => (
            <button key={r.key} type="button" style={chip(requests.includes(r.key))} onClick={() => toggleReq(r.key)}>{r.label}</button>
          ))}
        </Row>
        <Label>템플릿 안내 (선택) — 장면 흐름·연출을 한국어로</Label>
        <textarea value={guide} onChange={(e) => setGuide(e.target.value)} rows={3} style={full}
          placeholder="예: 더러운 창문 → 손으로 기기를 창에 붙임 → 혼자 지그재그로 닦음 → 깨끗해진 창 클로즈업" />
        <Row style={{ marginTop: 6 }}>
          <input value={hook} onChange={(e) => setHook(e.target.value)} placeholder="첫 2초 훅 (선택)" style={{ flex: 2, minWidth: 200 }} />
          <input value={product} onChange={(e) => setProduct(e.target.value)} placeholder="제품 이름 (선택)" style={{ flex: 1, minWidth: 140 }} />
        </Row>
        <Label>대사 — 한국어 그대로 말해요 (⑤ 기획 🧩 버튼으로 자동으로 채움)</Label>
        <textarea value={script} onChange={(e) => setScript(e.target.value)} rows={4} style={full} />
      </Step>

      <Step n={3} title="크레딧 확인 → 완성 영상">
        <Label>화질 (초당 크레딧)</Label>
        <Row>
          {Object.entries(st.per_second ?? { "720p": 5, "1080p": 13 }).map(([r, rate]) => (
            <button key={r} type="button" style={chip(resolution === r)} onClick={() => setPreset(`${r}-${duration}`)}>
              {r} · 초당 {rate}크레딧
            </button>
          ))}
        </Row>
        <Label>길이 (12~15초, 1초 단위)</Label>
        <Row>
          {(st.durations ?? [12, 13, 14, 15]).map((d) => (
            <button key={d} type="button" style={chip(duration === d)} onClick={() => setPreset(`${resolution}-${d}`)}>
              {d}초 · {credits(resolution, d) ?? "?"}크레딧{resolution === "720p" && d === 12 ? " (샘플과 같음)" : ""}
            </button>
          ))}
          <label style={{ fontSize: "0.8rem" }}>
            <input type="checkbox" checked={audio} onChange={(e) => setAudio(e.target.checked)} /> 목소리·소리
          </label>
        </Row>
        {!check ? (
          <button type="button" disabled={!!busy} onClick={confirmCheck} style={{ ...bigBtn, background: "#fff", color: "#5b21b6" }}>
            {busy === "preview" ? "확인 중…" : "🔍 크레딧·설정 확인"}
          </button>
        ) : (
          <div style={{ marginTop: 10, border: "1px solid #c4b5fd", borderRadius: 10, padding: 12, background: "#faf5ff", fontSize: "0.85rem" }}>
            <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "4px 12px" }}>
              <b>형식</b><span>{check.mode_label}</span>
              <b>화면</b><span>세로 {check.aspect_ratio} · {check.resolution} · {check.duration}초 · 소리 {check.audio ? "켬" : "끔"}</span>
              <b>원본 구성</b><span>{check.reference ? "📼 원본 영상 레퍼런스를 따라감" : "안 씀 (프롬프트·요청사항으로)"}</span>
              <b>아바타</b><span>{check.avatar}</span>
              <b>사진</b><span>{check.photos.length}장 ({check.photos.join(", ")})</span>
              <b>크레딧</b>
              <span style={{ fontWeight: 800, color: shortOfCredits ? "#b91c1c" : "#5b21b6" }}>
                약 {check.credits ?? "?"} 크레딧{check.per_second ? ` (초당 ${check.per_second} × ${check.duration}초)` : ""}
                {check.balance != null ? ` · 남은 크레딧 ${check.balance} → 약 ${check.credits != null ? Math.round((check.balance - check.credits) * 100) / 100 : "?"}` : " · 남은 크레딧은 설정(💰 크레딧)에 입력하면 함께 보여요"}
                {shortOfCredits ? " ⚠️ 부족해요" : ""}
              </span>
            </div>
            <details style={{ marginTop: 8 }}>
              <summary style={{ cursor: "pointer", fontWeight: 700 }}>보낼 프롬프트 보기 (스킬 형식)</summary>
              <pre style={{ whiteSpace: "pre-wrap", fontSize: "0.75rem", background: "#fff", padding: 8, borderRadius: 6, maxHeight: 260, overflow: "auto" }}>{check.prompt}</pre>
            </details>
            <Row style={{ marginTop: 10 }}>
              <button type="button" disabled={!!busy} onClick={generate} style={{ ...bigBtn, marginTop: 0, flex: 1 }}>
                {busy === "generate" ? `🎬 만드는 중… ${Math.floor(elapsed / 60)}분 ${elapsed % 60}초 (보통 3~8분)` : `🎬 이대로 만들기 (약 ${check.credits ?? "?"} 크레딧)`}
              </button>
              <button type="button" disabled={!!busy} onClick={() => setCheck(null)}>설정 바꾸기</button>
            </Row>
          </div>
        )}
        {error && <div style={{ marginTop: 8, color: "#b91c1c", fontSize: "0.82rem", whiteSpace: "pre-wrap" }}>{error}</div>}

        <Label>완성 영상 ({st.takes.length}) — 대부분은 ⬇ 받아서 바로 업로드</Label>
        {st.takes.length === 0 && <div className="muted" style={{ fontSize: "0.85rem" }}>아직 없어요.</div>}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(420px, 1fr))", gap: 12 }}>
          {st.takes.map((t) => {
            const sel = st.selected === t.id;
            return (
              <div key={t.id} style={{ border: `2px solid ${sel ? "#7c3aed" : "#e4e4e7"}`, borderRadius: 10, padding: 10, background: sel ? "#f5f3ff" : "#fff", display: "flex", gap: 10 }}>
                {t.url ? (
                  <video src={t.url} controls playsInline preload="metadata" onDoubleClick={() => setBig(t)} style={{ cursor: "zoom-in", width: 200, aspectRatio: "9 / 16", background: "#000", borderRadius: 8 }} />
                ) : (
                  <div style={{ width: 200, aspectRatio: "9 / 16", background: "#f4f4f5", borderRadius: 8, display: "grid", placeItems: "center", fontSize: "0.8rem" }}>파일 없음</div>
                )}
                <div style={{ flex: 1, fontSize: "0.8rem", display: "grid", alignContent: "start", gap: 6 }}>
                  <div style={{ fontWeight: 800 }}>{t.file} {sel && <span style={{ color: "#7c3aed" }}>✅ 선택됨</span>}</div>
                  <div className="muted">{st.modes.find((m) => m.key === t.mode)?.label ?? t.mode} · {t.resolution} · {t.duration}초{t.credits ? ` · ${t.credits}크레딧` : ""}</div>
                  {!!t.requests?.length && <div className="muted">요청: {t.requests.map((k) => st.requests.find((r) => r.key === k)?.label ?? k).join(" · ")}</div>}
                  <div style={{ whiteSpace: "pre-wrap", maxHeight: 80, overflow: "auto", color: "#52525b" }}>{t.script}</div>
                  <Row>
                    {!sel && <button type="button" disabled={!!busy} onClick={async () => { const s = await run("select", () => templateApi.select(projectId, t.id)); if (s) adopt(s, false); }}>✅ 선택</button>}
                    {t.url && <button type="button" onClick={() => setBig(t)}>🔍 크게 보기</button>}
                    {t.url && <a href={t.url} download={t.file}><button type="button">⬇ 받기</button></a>}
                    <button type="button" disabled={!!busy} onClick={async () => {
                      if (!window.confirm(`${t.file}을(를) 지울까요?`)) return;
                      const s = await run("delete", () => templateApi.remove(projectId, t.id)); if (s) adopt(s, false);
                    }}>🗑</button>
                  </Row>
                </div>
              </div>
            );
          })}
        </div>
      </Step>

      <div id="template-split" style={{ border: "2px dashed #c4b5fd", borderRadius: 12, padding: "10px 14px 14px", background: "#fcfaff" }}>
        <div style={{ fontWeight: 900, color: "#5b21b6", marginBottom: 4 }}>⑦ 씬별 나누기 (선택) — 완성 영상을 손볼 때만</div>
        <div className="muted" style={{ fontSize: "0.78rem", marginBottom: 8 }}>
          고른 완성 영상을 장면이 바뀌는 곳마다 잘라 아래 씬 카드로 만들어요 → 자막·✨ 강조·🔊 효과음 → 합치기 = 수정본.
          목소리는 템플릿 그대로, 필요한 씬만 🎙️ 우리 나레이션으로 교체.
        </div>
        {st.takes.length === 0 ? (
          <div className="muted" style={{ fontSize: "0.82rem" }}>완성 영상이 아직 없어요 — ⑥에서 먼저 만들어 주세요.</div>
        ) : (
          <Row>
            <select value={splitTake ?? st.selected ?? st.takes[0].id} onChange={(e) => setSplitTake(e.target.value)} style={{ minWidth: 220 }}>
              {st.takes.map((t) => <option key={t.id} value={t.id}>{t.file} · {t.resolution} · {t.duration}초{st.selected === t.id ? " (✅ 선택됨)" : ""}</option>)}
            </select>
            <button type="button" disabled={!!busy} onClick={() => {
              const t = st.takes.find((x) => x.id === (splitTake ?? st.selected ?? st.takes[0].id));
              if (t) void importTake(t, false);
            }} style={{ fontWeight: 800, borderColor: "#7c3aed", color: "#fff", background: "#7c3aed", padding: "6px 14px", borderRadius: 8 }}
              title="지금 있는 씬을 지우고 씬 1부터 새로 나눠요">
              {busy === "import" ? "🎬 장면 나누는 중… (받아쓰기 포함, 1분 정도)" : "🎬 새로 나누기"}
            </button>
            {hasScenes && (
              <button type="button" disabled={!!busy} onClick={() => {
                const t = st.takes.find((x) => x.id === (splitTake ?? st.selected ?? st.takes[0].id));
                if (t) void importTake(t, true);
              }} style={{ fontWeight: 800, borderColor: "#7c3aed", color: "#5b21b6", background: "#fff", padding: "6px 14px", borderRadius: 8 }}
                title="지금 있는 씬은 그대로 두고 뒤에 이어 붙여요">
                ➕ 뒤에 이어 붙이기 (씬 {sceneCount + 1}~)
              </button>
            )}
          </Row>
        )}
        {splitErr && <div style={{ marginTop: 8, color: "#b91c1c", fontSize: "0.82rem", whiteSpace: "pre-wrap" }}>⚠️ {splitErr}</div>}
        {st.imported && (
          <div style={{ marginTop: 8, fontSize: "0.82rem", color: "#15803d", fontWeight: 700 }}>
            ✅ {st.takes.find((t) => t.id === st.imported?.take_id)?.file ?? "완성 영상"} → {st.imported.first ? `씬 ${st.imported.first}~${st.imported.last} (${st.imported.scenes}개)` : `씬 ${st.imported.scenes}개`}{st.imported.append ? " 뒤에 이어 붙였어요" : "로 나눴어요"}{st.imported.total ? ` · 전체 ${st.imported.total}씬` : ""} ({st.imported.at.slice(5, 16).replace("T", " ")}) — 아래 씬 카드에서 손보세요.
          </div>
        )}
      </div>

      {big?.url && (
        <div onClick={() => setBig(null)} style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.82)", zIndex: 1000, display: "grid", placeItems: "center" }}>
          <div onClick={(e) => e.stopPropagation()} style={{ display: "grid", gap: 10, justifyItems: "center" }}>
            <video src={big.url} controls autoPlay playsInline style={{ height: "82vh", maxWidth: "92vw", aspectRatio: "9 / 16", background: "#000", borderRadius: 12 }} />
            <div style={{ display: "flex", gap: 8, alignItems: "center", color: "#fff", fontSize: "0.85rem" }}>
              <b>{big.file}</b><span>· {big.resolution} · {big.duration}초</span>
              <a href={big.url} download={big.file}><button type="button">⬇ 받기</button></a>
              {st.selected !== big.id && (
                <button type="button" disabled={!!busy} onClick={async () => { const s = await run("select", () => templateApi.select(projectId, big.id)); if (s) adopt(s, false); }}>✅ 이걸로 선택</button>
              )}
              <button type="button" onClick={() => setBig(null)}>✕ 닫기</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const full: CSSProperties = { width: "100%", boxSizing: "border-box" };
const bigBtn: CSSProperties = {
  marginTop: 10, width: "100%", padding: "10px 0", background: "#7c3aed", color: "#fff", border: "1px solid #7c3aed",
  borderRadius: 8, fontWeight: 800, cursor: "pointer",
};
function chip(on: boolean): CSSProperties {
  return {
    padding: "5px 10px", borderRadius: 999, border: `1px solid ${on ? "#7c3aed" : "#d4d4d8"}`,
    background: on ? "#7c3aed" : "#fff", color: on ? "#fff" : "#3f3f46", fontWeight: 700, fontSize: "0.8rem", cursor: "pointer",
  };
}
function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <div style={{ border: "1px solid #e9d5ff", borderRadius: 12, padding: "10px 14px 14px", background: "#fff" }}>
      <div style={{ fontWeight: 900, color: "#5b21b6", marginBottom: 4 }}>
        <span style={{ display: "inline-grid", placeItems: "center", width: 22, height: 22, borderRadius: 999, background: "#7c3aed", color: "#fff", fontSize: "0.8rem", marginRight: 6 }}>{n}</span>
        {title}
      </div>
      {children}
    </div>
  );
}
function Label({ children }: { children: ReactNode }) {
  return <div style={{ fontSize: "0.8rem", fontWeight: 700, color: "#6d28d9", margin: "10px 0 4px" }}>{children}</div>;
}
function Row({ children, style }: { children: ReactNode; style?: CSSProperties }) {
  return <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", ...style }}>{children}</div>;
}
