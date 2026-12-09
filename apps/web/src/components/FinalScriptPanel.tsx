import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  estimateSeconds,
  formatStructuredScript,
  narrationOnly,
  parseStructuredScript,
  type ParsedScene
} from "../scriptStructure";
import type { ScriptCandidate, TtsValidationResult, VideoSceneItem } from "../types";
import { sceneLength } from "../narrationLength";

interface FinalScriptPanelProps {
  readonly finalScript: string | null;
  readonly isBusy: boolean;
  readonly onFinalize: (feedback: string) => void;
  readonly selectedCandidate: ScriptCandidate | null;
  readonly ttsValidation: TtsValidationResult | null;
  /** 최종 대본 저장 (씬별 수정/삭제, 직접 수정/붙여넣기). 씬 카드는 [씬 일괄 적용하기]로 반영 */
  readonly onSaveScript?: (script: string) => void;
  /** 대본의 씬 구성을 아래 제작 섹션의 씬 카드로 일괄 적용 */
  readonly onApplyScenes?: () => void;
  /** 현재 제작 섹션의 씬 카드 (대본과 다른지 비교용) */
  readonly productionScenes?: readonly VideoSceneItem[];
  /** 현재 최종 대본을 피드백대로 수정 */
  readonly onRevise?: (feedback: string) => void;
  /** 새 대본 만들기: verbatim = 원문 그대로 옮기기(기본), ai = 흥행 공식으로 새로 쓰기 */
  readonly onCreateNew?: (instruction: string, mode: "verbatim" | "ai" | "reference") => void;
  /** 새 대본 만들기로 만든 대본이면 그 제목 */
  readonly finalTitle?: string;
  readonly finalSource?: string;
  /** 보관된 이전 대본 수 / 되돌리기 */
  readonly historyCount?: number;
  readonly onUndo?: () => void;
}

const DURATION_CHOICES = [4, 5, 6, 8, 10];

// 📋 원문 그대로 옮기기 형식 예시
const VERBATIM_EXAMPLE = `씬 1. 압록강 앞에 선 대군
나레이션
1388년, 압록강. 수만의 군대가 강 앞에 멈춰 섰다.
주인공 행동
- 이성계가 말 위에서 거대한 압록강을 바라본다.
카메라 및 조명
- 카메라: 강 건너편에서 군대 전체를 보여주는 초광각 롱숏.
- 렌즈: 24mm 와이드
- 조명: 흐린 하늘의 차갑고 푸른 자연광
- 분위기: 압도적인 자연 앞에 선 인간의 무력감

씬 2. 무너지는 군대
나레이션
굶주림과 추위에 병사들이 쓰러졌다. 그러나 왕의 명령은 여전히 진격을 요구했다.
🖼️ 이미지: 눈 덮인 진영, 지쳐 쓰러진 병사들, 미디엄 롱숏, 잿빛 새벽빛
🎥 영상: 카메라가 천천히 옆으로 이동, 눈발이 날리고 병사 하나가 힘겹게 고개를 든다`;

const NEW_SCRIPT_EXAMPLE = `가짜는 말이 많다. 그것을 말로 대신하기 때문이다. 그러나 진짜는 말이 없다. 매일 그것을 실천하기 때문이다.
이 메시지로 1분 드라마를 구성하고 싶어. 괜찮은 에피소드를 엮어서 흥행 공식을 넣은 대본으로 줘.`;

function sceneSignature(sc: { title: string; duration: number; narration: string; characterAction: string; cameraAction: string }) {
  return [sc.title.trim(), Math.round(sc.duration), sc.narration.trim(), sc.characterAction.trim(), sc.cameraAction.trim()].join("|");
}

const fieldLabel = { fontSize: "11px", fontWeight: "bold", color: "#334155", display: "block", marginBottom: "3px" } as const;
const fieldInput = {
  width: "100%",
  boxSizing: "border-box",
  padding: "6px 8px",
  borderRadius: "5px",
  border: "1px solid #cbd5e1",
  fontSize: "13px",
  fontFamily: "inherit"
} as const;

export function SceneEditForm({
  scene,
  index,
  disabled,
  onSave,
  onCancel,
  liveScene
}: {
  readonly scene: ParsedScene;
  readonly index: number;
  /** 같은 순서의 씬 카드 (있으면 이 씬 속도·실측 길이로 계산) */
  readonly liveScene?: VideoSceneItem;
  readonly disabled: boolean;
  readonly onSave: (next: ParsedScene) => void;
  readonly onCancel: () => void;
}) {
  const [draft, setDraft] = useState<ParsedScene>({ ...scene });
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
      <strong style={{ color: "#1d4ed8", fontSize: "13px" }}>✏️ 씬 {index + 1} 대본 수정</strong>
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 3fr) minmax(0, 1fr)", gap: "8px" }}>
        <label>
          <span style={fieldLabel}>제목</span>
          <input style={fieldInput} value={draft.title} disabled={disabled} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
        </label>
        <label>
          <span style={fieldLabel} title="나레이션이 있으면 씬 길이는 나레이션에 맞춰요. 이 칸은 말 없는 씬일 때 쓰여요.">영상 길이 (말 없을 때)</span>
          <select style={fieldInput} value={Math.round(draft.duration)} disabled={disabled} onChange={(e) => setDraft({ ...draft, duration: Number(e.target.value) })}>
            {Array.from(new Set([...DURATION_CHOICES, Math.round(draft.duration)])).sort((a, b) => a - b).map((d) => (
              <option key={d} value={d}>
                {d}초
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        <span style={fieldLabel}>
          나레이션 (성우 더빙 + 자막) · 🎙️ {sceneLength(liveScene ?? ({ scene_id: index + 1, narration: draft.narration, video_duration: draft.duration, target_duration: draft.duration } as unknown as VideoSceneItem), draft.narration).label}
        </span>
        <textarea rows={2} style={fieldInput} value={draft.narration} disabled={disabled} onChange={(e) => setDraft({ ...draft, narration: e.target.value })} />
      </label>
      <label>
        <span style={fieldLabel}>🖼️ 이미지용 (멈춰 있는 한 장면)</span>
        <textarea rows={2} style={fieldInput} value={draft.characterAction} disabled={disabled} onChange={(e) => setDraft({ ...draft, characterAction: e.target.value })} />
      </label>
      <label>
        <span style={fieldLabel}>🎥 영상용 (움직이는 것)</span>
        <textarea rows={2} style={fieldInput} value={draft.cameraAction} disabled={disabled} onChange={(e) => setDraft({ ...draft, cameraAction: e.target.value })} />
      </label>
      <div style={{ display: "flex", gap: "8px", justifyContent: "flex-end" }}>
        <button type="button" className="secondary-button" disabled={disabled} onClick={onCancel} style={{ fontSize: "12px", padding: "5px 10px" , width: "auto", flex: "0 0 auto" }}>
          취소
        </button>
        <button
          type="button"
          className="primary-button"
          disabled={disabled || !draft.narration.trim()}
          onClick={() => onSave(draft)}
          style={{ fontSize: "12px", padding: "5px 12px" , width: "auto", flex: "0 0 auto" }}
        >
          💾 이 씬 저장
        </button>
      </div>
    </div>
  );
}

const SCRIPT_FORMAT_EXAMPLE = `씬 1. 전설적인 장인 | 5초
나레이션: 마을에는 무엇이든 만들어 내는 전설적인 장인이 있었습니다.
주인공 행동: 마을 사람들이 장인의 정교한 목공 작품을 둘러싸고 감탄한다.
카메라: 작품 클로즈업에서 장인을 우러러보는 군중으로 천천히 이동.

씬 2. 처음부터 특별한 사람 | 5초
나레이션: ...
주인공 행동: ...
카메라: ...`;

export function FinalScriptPanel({
  finalScript,
  isBusy,
  onFinalize,
  selectedCandidate,
  ttsValidation,
  onSaveScript,
  onApplyScenes,
  productionScenes,
  onRevise,
  onCreateNew,
  finalTitle,
  finalSource,
  historyCount = 0,
  onUndo
}: FinalScriptPanelProps) {
  const [feedback, setFeedback] = useState("");
  const [newInstruction, setNewInstruction] = useState("");
  const [newHint, setNewHint] = useState<string | null>(null);
  // 📋 원문 그대로 옮기기(기본) / ✍️ AI가 흥행 공식으로 새로 쓰기
  const [newMode, setNewMode] = useState<"verbatim" | "ai" | "reference">("verbatim");
  // 어떤 버튼이 작업 중인지 (모래시계 표시용)
  type RunningAction = "finalize" | "revise" | "new" | "apply" | "undo";
  const [running, setRunning] = useState<RunningAction | null>(null);
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!isBusy) {
      setRunning(null);
      setElapsed(0);
      return;
    }
    const started = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [isBusy]);
  const busyLabel = (action: RunningAction, text: string) => (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "8px" }}>
      <span className="spinner-icon" aria-hidden="true">⏳</span>
      {text} {running === action ? `(${elapsed}초)` : ""}
    </span>
  );
  const [isEditing, setIsEditing] = useState(false);
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [draft, setDraft] = useState(finalScript ?? "");

  useEffect(() => {
    if (!isEditing) setDraft(finalScript ?? "");
  }, [finalScript, isEditing]);

  const scenes = parseStructuredScript(finalScript);
  const isStructured = scenes.some((s) => s.narration);
  const narration = narrationOnly(finalScript);
  const sceneTotal = scenes.reduce((sum, s) => sum + s.duration, 0);
  // ⚠️ 나레이션에 연출 설명이 섞인 것 같은 씬 (라벨 같은 말 / 씬 길이의 2.5배 넘게 김)
  const suspect = scenes
    .map((s, i) => ({ i: i + 1, s }))
    .filter(({ s }) => /(주인공\s*행동|카메라\s*연출|이미지\s*컷|카메라)\s*[(（:：]/.test(s.narration) || (estimateSeconds(s.narration) > s.duration * 2.5 && estimateSeconds(s.narration) > 8))
    .map(({ i }) => i);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isBusy && selectedCandidate) {
      if (
        finalScript &&
        isStructured &&
        onApplyScenes &&
        !window.confirm(
          `지금 대본을 버리고 선택한 후보 초안("${selectedCandidate.title}")으로 대본을 새로 씁니다.\n(지금 대본은 보관되어 [↶ 이전 대본으로 되돌리기]로 복구할 수 있어요)\n\n계속할까요?`
        )
      ) {
        return;
      }
      setRunning("finalize");
      onFinalize(feedback.trim());
    }
  }

  // 대본의 씬 구성과 제작 섹션 씬 카드가 같은지 비교
  const productionSigs = (productionScenes ?? []).map((sc) =>
    sceneSignature({
      title: sc.title ?? "",
      duration: sc.video_duration ?? sc.target_duration,
      narration: sc.narration ?? "",
      characterAction: sc.character_action ?? "",
      cameraAction: sc.camera_action ?? ""
    })
  );
  const scriptSigs = scenes.map(sceneSignature);
  const outOfSync =
    isStructured &&
    (productionSigs.length !== scriptSigs.length || productionSigs.some((sig, i) => sig !== scriptSigs[i]));
  const changedCount = isStructured
    ? scriptSigs.filter((sig, i) => productionSigs[i] !== sig).length + Math.max(0, productionSigs.length - scriptSigs.length)
    : 0;

  function saveScenes(next: ParsedScene[]) {
    if (!onSaveScript || next.length === 0) return;
    onSaveScript(formatStructuredScript(next));
  }

  function handleSceneSave(index: number, updated: ParsedScene) {
    const next = scenes.map((sc, i) => (i === index ? updated : sc));
    saveScenes(next);
    setEditingIndex(null);
  }

  function handleSceneDelete(index: number) {
    if (scenes.length <= 1) {
      window.alert("마지막 남은 씬은 삭제할 수 없습니다.");
      return;
    }
    const target = scenes[index];
    if (!window.confirm(`씬 ${index + 1} "${target.title || target.narration.slice(0, 20)}"을(를) 삭제할까요?`)) return;
    saveScenes(scenes.filter((_, i) => i !== index));
    setEditingIndex(null);
  }

  function handleSaveDraft() {
    if (!onSaveScript || !draft.trim()) return;
    onSaveScript(draft.trim());
    setIsEditing(false);
  }

  return (
    <section className="panel final-script-panel" aria-labelledby="final-script-title">
      <div className="section-header">
        <div>
          <p className="eyebrow">Script</p>
          <h2 id="final-script-title">Final TTS script</h2>
        </div>
      </div>

      {finalSource === "new" && finalScript ? (
        <div className="selected-script-summary">
          <p className="eyebrow">New script (새 대본)</p>
          <h3>🆕 {finalTitle || "새로 만든 대본"}</h3>
          <p>지시문으로 새로 구성한 대본입니다. 아래 피드백으로 계속 다듬을 수 있어요.</p>
        </div>
      ) : selectedCandidate ? (
        <div className="selected-script-summary">
          <p className="eyebrow">Selected candidate</p>
          <h3>{selectedCandidate.title}</h3>
          <p>{selectedCandidate.hook}</p>
        </div>
      ) : (
        <p className="empty-state">Select one candidate before finalizing a script.</p>
      )}

      <form className="final-script-form" onSubmit={handleSubmit}>
        <label>
          <span>Feedback · ✏️ 현재 대본 수정</span>
          <textarea
            name="feedback"
            onChange={(event) => setFeedback(event.target.value)}
            placeholder="아래 대본을 어떻게 고칠지 적어주세요. 예: 씬 3 나레이션을 더 짧게 / 결말 펀치라인을 더 강하게 / 씬 5와 6을 하나로 합쳐줘 / 씬 하나 추가"
            value={feedback}
          />
        </label>
        {onRevise && finalScript && (
          <button
            type="button"
            className="primary-button"
            disabled={isBusy || !feedback.trim()}
            onClick={() => {
              setRunning("revise");
              onRevise(feedback.trim());
            }}
            style={{ background: "#7c3aed", marginBottom: "8px" }}
            title="위 피드백대로 아래 대본을 고칩니다 (요청과 관계없는 씬은 최대한 그대로)"
          >
            {isBusy && running === "revise" ? busyLabel("revise", "대본 수정 중...") : "✏️ 피드백으로 현재 대본 수정"}
          </button>
        )}
        {finalScript && isStructured && onApplyScenes ? (
          <>
            {/* 지금 보이는 대본을 그대로 확정 → 씬 카드에 반영 */}
            <button
              type="button"
              className="primary-button"
              disabled={isBusy || editingIndex !== null}
              onClick={() => {
                setRunning("apply");
                onApplyScenes();
              }}
              title="아래에 보이는 지금 대본을 그대로 최종 확정하고 씬 카드에 반영합니다"
              style={{ background: "linear-gradient(135deg, #059669 0%, #0d9488 100%)", color: "#ffffff", border: "none", marginBottom: "8px" }}
            >
              {isBusy && running === "apply"
                ? busyLabel("apply", "최종 확정 · 씬 카드에 반영 중...")
                : `✅ 6. 지금 대본으로 최종 확정 → 씬 카드에 반영 (${scenes.length}개 씬)`}
            </button>
            <button
              className="secondary-button"
              disabled={isBusy || !selectedCandidate}
              type="submit"
              title="지금 대본을 버리고, 선택한 후보 초안을 바탕으로 처음부터 다시 씁니다"
              style={{ fontSize: "12.5px" }}
            >
              {isBusy && running === "finalize"
                ? busyLabel("finalize", "후보 초안으로 다시 쓰는 중...")
                : "↻ 후보 초안으로 처음부터 다시 쓰기 (Finalize Script)"}
            </button>
          </>
        ) : (
          <button
            className="primary-button"
            disabled={isBusy || !selectedCandidate}
            type="submit"
            title="선택한 후보 초안을 바탕으로 대본을 새로 확정합니다 (위 피드백 함께 반영)"
            style={{ background: "linear-gradient(135deg, #059669 0%, #0d9488 100%)", color: "#ffffff", border: "none" }}
          >
            {isBusy && running === "finalize"
              ? busyLabel("finalize", "6. 최종 대본 확정 진행 중...")
              : "✅ 6. 최종 대본 확정 (Finalize Script)"}
          </button>
        )}
      </form>

      {onCreateNew && (
        <div
          style={{
            margin: "0.9rem 0",
            padding: "0.85rem 1rem",
            borderRadius: "8px",
            border: "1.5px solid #0ea5e9",
            background: "#f0f9ff",
            display: "flex",
            flexDirection: "column",
            gap: "8px"
          }}
        >
          <div>
            <strong style={{ color: "#0369a1" }}>🆕 새 대본 만들기</strong>
            <div style={{ display: "flex", gap: "6px", margin: "6px 0 4px", flexWrap: "wrap" }}>
              {(
                [
                  ["verbatim", "📋 원문 그대로 옮기기 (기본)"],
                  ["ai", "✍️ AI가 흥행 공식으로 새로 쓰기"],
                  ["reference", "🎬 레퍼런스로 새로 쓰기"]
                ] as const
              ).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  disabled={isBusy}
                  onClick={() => setNewMode(m)}
                  style={{
                    fontSize: "12.5px",
                    padding: "4px 12px",
                    borderRadius: "999px",
                    cursor: "pointer",
                    fontWeight: 700,
                    border: newMode === m ? "1.5px solid #0284c7" : "1px solid #94a3b8",
                    background: newMode === m ? "#0284c7" : "#ffffff",
                    color: newMode === m ? "#ffffff" : "#334155"
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            <p style={{ margin: "2px 0 0", fontSize: "12px", color: "#475569" }}>
              {newMode === "verbatim" ? (
                <>
                  붙여 넣은 대본을 <b>글자 하나 바꾸지 않고</b> 씬 대본으로 옮겨요. <b>씬 N. 제목 / 나레이션 / 주인공 행동 / 카메라 및 조명(카메라·렌즈·조명·분위기)</b> 형식이나{" "}
                  <b>🖼️ 이미지: / 🎥 영상:</b> 으로 나눠 쓴 형식을 그대로 읽어요.
                  주인공 행동·렌즈·조명·분위기는 <b>시작 이미지</b>로, 카메라·영상 칸은 <b>영상 움직임</b>으로 들어가요.
                  주인공 행동에 동작이 여러 개 이어지면 <b>🔀 한 순간만 이미지에 남기고 나머지는 자동으로 영상으로</b> 옮겨요. 비어 있는 칸(제목·이미지·영상)만 AI가 채워요. 나레이션만 붙여 넣으면 문단마다 씬 하나로 나눠요. 영상 길이는 적혀 있으면 그대로, 없으면 나레이션 길이에 맞춰요.
                </>
              ) : newMode === "reference" ? (
                <>
                  위 <b>레퍼런스 대본(받아쓰기)</b>의 구조와 후킹 공식만 배워서, <b>콜드오픈</b>으로 시작하는 <b>약 50~60초 · 7~8씬</b> 새 대본을 써요 (1.4배속 기준 나레이션 약 540자).
                  문장·예시·숫자는 모두 새로 쓰고, "OOO 책 속 내용입니다" 같은 출처 소개는 넣지 않아요. 나레이션 · 🖼️ 이미지용 · 🎥 영상용을 씬마다 함께 만들어요.
                  아래 칸은 <b>추가 지시(선택)</b> — 비워도 돼요.
                </>
              ) : (
                <>
                  주제·명언·장르를 지시하면 레퍼런스 분석의 흥행 공식(후킹 → 몰입 → 반전 → 결말 보상)을 참조해 완전히 새로운 씬 구조 대본을 씁니다. (나레이션도 새로 써요)
                </>
              )}{" "}
              지금 대본은 새 대본으로 바뀌어요 (↶ 이전 대본으로 되돌리기 가능).
            </p>
          </div>
          <textarea
            aria-label="새 대본 지시문"
            value={newInstruction}
            onChange={(e) => {
              setNewInstruction(e.target.value);
              setNewHint(null);
            }}
            rows={newMode === "verbatim" ? 8 : 4}
            placeholder={
              newMode === "verbatim"
                ? "여기에 대본을 붙여 넣으세요.\n씬 1. 압록강 앞에 선 대군\n나레이션\n1388년, 압록강. ...\n주인공 행동\n- 이성계가 ...\n카메라 및 조명\n- 카메라: ...  - 렌즈: ...  - 조명: ...  - 분위기: ...\n(또는) 🖼️ 이미지: ...  🎥 영상: ..."
                : newMode === "reference"
                ? "(선택) 추가 지시 — 예: 직장인 대상으로, 따뜻한 말투로. 비워 두면 레퍼런스만으로 써요."
                : "여기에 주제·명언·장르 지시문을 입력하세요 (예시는 [📋 예시 채우기])"
            }
            style={{ width: "100%", boxSizing: "border-box", padding: "8px 10px", borderRadius: "6px", border: "1px solid #7dd3fc", fontFamily: "inherit", fontSize: "13px", lineHeight: 1.5 }}
          />
          {newHint && <div style={{ fontSize: "12px", color: "#b45309" }}>⚠️ {newHint}</div>}
          {isBusy && running === "new" && (
            <div
              role="status"
              style={{
                display: "flex",
                alignItems: "center",
                gap: "10px",
                padding: "10px 12px",
                borderRadius: "8px",
                background: "#e0f2fe",
                border: "1px solid #38bdf8",
                color: "#075985",
                fontSize: "13px",
                fontWeight: 600
              }}
            >
              <span className="spinner-icon" style={{ fontSize: "20px" }} aria-hidden="true">⏳</span>
              {newMode === "verbatim"
                ? "원문 그대로 씬 대본으로 옮기는 중입니다 (빈 칸만 AI가 채워요)..."
                : newMode === "reference"
                ? "레퍼런스 구조·후킹을 배워 새 대본을 쓰는 중입니다..."
                : "흥행 공식을 참조해 새 대본을 쓰는 중입니다..."}{" "}
              {elapsed}초 경과 (완료되면 아래 씬 목록이 새 대본으로 바뀝니다)
            </div>
          )}
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
            {newMode !== "reference" && (
            <button
              type="button"
              className="secondary-button"
              disabled={isBusy}
              onClick={() => {
                setNewInstruction(newMode === "verbatim" ? VERBATIM_EXAMPLE : NEW_SCRIPT_EXAMPLE);
                setNewHint(null);
              }}
              style={{ width: "auto", flex: "0 0 auto" }}
              title="예시 지시문을 입력칸에 채웁니다 (고쳐서 쓰세요)"
            >
              📋 예시 채우기
            </button>
            )}
            <button
              type="button"
              className="primary-button"
              disabled={isBusy}
              onClick={() => {
                if (!newInstruction.trim() && newMode !== "reference") {
                  setNewHint(
                    newMode === "verbatim"
                      ? "입력칸에 대본을 먼저 붙여 넣어 주세요. 회색 글씨는 형식 예시일 뿐이에요."
                      : "입력칸에 지시문을 먼저 써 주세요. 회색 글씨는 예시일 뿐이에요. [📋 예시 채우기]를 누르면 예시가 실제로 입력됩니다."
                  );
                  return;
                }
                setNewHint(null);
                if (finalScript && !window.confirm("지금 대본을 새 대본으로 바꿉니다. 계속할까요?")) return;
                setRunning("new");
                onCreateNew(newInstruction.trim() || "-", newMode);
              }}
              style={{ background: "#0284c7", flex: "1 1 auto", width: "auto" }}
            >
              {isBusy && running === "new"
                ? busyLabel("new", newMode === "verbatim" ? "옮기는 중... 보통 5~30초" : "새 대본 작성 중... 보통 20~60초 걸려요")
                : isBusy
                ? busyLabel("new", "다른 작업 진행 중...")
                : newMode === "verbatim"
                ? "📋 원문 그대로 씬 대본 만들기"
                : newMode === "reference"
                ? "🎬 레퍼런스로 새 대본 만들기 (50~60초 · 7~8씬)"
                : "✍️ AI 새 대본 만들기"}
            </button>
          </div>
        </div>
      )}

      {(finalScript || onSaveScript) && (
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap", marginBottom: "0.5rem" }}>
          <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
            {finalScript && (
              <span style={{ fontSize: "12px", fontWeight: "bold", background: "#dbeafe", color: "#1e40af", padding: "3px 10px", borderRadius: "4px" }}>
                ⏱️ 나레이션 {narration.length}자 (예상 낭독 약 {Math.round(estimateSeconds(narration))}초)
              </span>
            )}
            {isStructured && (
              <span style={{ fontSize: "12px", fontWeight: "bold", background: "#ede9fe", color: "#5b21b6", padding: "3px 10px", borderRadius: "4px" }}>
                🎬 {scenes.length}씬 · 영상 길이 합계 {Math.round(sceneTotal)}초
              </span>
            )}
            {isStructured && suspect.length > 0 && (
              <span title="성우가 연출 설명까지 읽을 수 있어요 — ✏️ 수정으로 나레이션 칸에서 빼 주세요"
                style={{ fontSize: "12px", fontWeight: "bold", background: "#fef3c7", color: "#92400e", padding: "3px 10px", borderRadius: "4px" }}>
                ⚠️ 씬 {suspect.join(", ")}: 나레이션에 연출 설명이 섞였거나 씬 길이보다 훨씬 길어요
              </span>
            )}
          </div>
          <span style={{ display: "inline-flex", gap: "6px" }}>
          {onUndo && historyCount > 0 && (
            <button
              type="button"
              className="secondary-button"
              disabled={isBusy}
              onClick={() => {
                if (!window.confirm("바로 이전 대본으로 되돌릴까요? (지금 대본은 사라집니다)")) return;
                setRunning("undo");
                onUndo();
              }}
              style={{ fontSize: "12px", padding: "4px 10px", width: "auto" }}
              title={`보관된 이전 대본 ${historyCount}개`}
            >
              {isBusy && running === "undo" ? busyLabel("undo", "되돌리는 중...") : `↶ 이전 대본으로 되돌리기 (${historyCount})`}
            </button>
          )}
          {onSaveScript && (
            <button
              type="button"
              className="secondary-button"
              disabled={isBusy}
              onClick={() => {
                setDraft(finalScript ?? "");
                setIsEditing((v) => !v);
              }}
              style={{ fontSize: "12px", padding: "4px 10px", width: "auto" }}
            >
              {isEditing ? "편집 닫기" : "✏️ 대본 직접 수정 / 붙여넣기"}
            </button>
          )}
          </span>
        </div>
      )}

      {isEditing ? (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          <textarea
            aria-label="최종 대본 편집"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={18}
            placeholder={SCRIPT_FORMAT_EXAMPLE}
            style={{ width: "100%", fontFamily: "inherit", fontSize: "14px", lineHeight: 1.6, padding: "10px", boxSizing: "border-box" }}
          />
          <p className="muted" style={{ fontSize: "12px", margin: 0 }}>
            형식: <code>씬 N. 제목 | 길이</code> 다음 줄에 <code>나레이션:</code> <code>주인공 행동:</code>(= 🖼️ 이미지용) <code>카메라:</code>(= 🎥 영상용). <code>이미지:</code> <code>영상:</code> 으로 써도 돼요.
            저장한 뒤 아래 [🎬 씬 일괄 적용하기]를 누르면 씬 카드에 반영됩니다.
          </p>
          <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end" }}>
            <button type="button" className="secondary-button" onClick={() => setIsEditing(false)} disabled={isBusy} style={{ width: "auto" }}>
              취소
            </button>
            <button type="button" className="primary-button" onClick={handleSaveDraft} disabled={isBusy || !draft.trim()} style={{ width: "auto" }}>
              💾 대본 저장
            </button>
          </div>
        </div>
      ) : isStructured ? (
        <ol style={{ listStyle: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          {scenes.map((sc, idx) => {
            const len = sceneLength(productionScenes?.[idx] ?? ({ scene_id: idx + 1, narration: sc.narration, video_duration: sc.duration, target_duration: sc.duration } as unknown as VideoSceneItem), sc.narration);
            const changed = Boolean(productionScenes) && productionSigs[idx] !== scriptSigs[idx];
            return (
              <li
                key={`${sc.sceneNumber}-${idx}`}
                style={{
                  border: editingIndex === idx ? "1.5px solid #2563eb" : changed ? "1.5px solid #f59e0b" : "1px solid #cbd5e1",
                  borderRadius: "8px",
                  padding: "0.7rem 0.9rem",
                  background: editingIndex === idx ? "#ffffff" : "#f8fafc"
                }}
              >
                {editingIndex === idx ? (
                  <SceneEditForm
                    scene={sc}
                    index={idx}
                    liveScene={productionScenes?.[idx]}
                    disabled={isBusy}
                    onSave={(next) => handleSceneSave(idx, next)}
                    onCancel={() => setEditingIndex(null)}
                  />
                ) : (
                  <>
                    <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap", marginBottom: "6px" }}>
                      <span style={{ background: "#2563eb", color: "#fff", padding: "2px 8px", borderRadius: "4px", fontWeight: "bold", fontSize: "12px" }}>
                        씬 {idx + 1}
                      </span>
                      <strong>{sc.title || `씬 ${idx + 1}`}</strong>
                      <span style={{ fontSize: "12px", color: "#475569" }}>{len.short}</span>
                      {changed && (
                        <span style={{ fontSize: "11px", color: "#92400e", background: "#fde68a", padding: "1px 6px", borderRadius: "4px" }}>
                          씬 카드에 아직 미반영
                        </span>
                      )}
                      {onSaveScript && (
                        <span style={{ marginLeft: "auto", display: "inline-flex", gap: "6px" }}>
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={isBusy || editingIndex !== null}
                            onClick={() => setEditingIndex(idx)}
                            style={{ fontSize: "11.5px", padding: "3px 9px" }}
                          >
                            ✏️ 수정
                          </button>
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={isBusy || editingIndex !== null}
                            onClick={() => handleSceneDelete(idx)}
                            style={{ fontSize: "11.5px", padding: "3px 9px", color: "#b91c1c", borderColor: "#fca5a5" }}
                          >
                            🗑️ 삭제
                          </button>
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: "14px", color: "#0f172a", marginBottom: "4px" }}>🎙️ {sc.narration}</div>
                    {sc.characterAction && (
                      <div style={{ fontSize: "12.5px", color: "#334155" }}>🖼️ <strong>이미지용:</strong> {sc.characterAction}</div>
                    )}
                    {sc.cameraAction && (
                      <div style={{ fontSize: "12.5px", color: "#334155" }}>🎥 <strong>영상용:</strong> {sc.cameraAction}</div>
                    )}
                  </>
                )}
              </li>
            );
          })}
        </ol>
      ) : (
        <pre className="script-preview">{finalScript ?? "Final TTS-ready script will appear here."}</pre>
      )}

      {ttsValidation ? (
        <div className={ttsValidation.is_valid ? "validation validation--ok" : "validation validation--warning"}>
          <strong>{ttsValidation.is_valid ? "TTS rules passed" : "TTS rules need review"}</strong>
          {ttsValidation.issues.length > 0 ? (
            <ul>
              {ttsValidation.issues.map((issue) => (
                <li key={issue}>{issue}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {isStructured && onApplyScenes && (
        <div
          style={{
            marginTop: "0.75rem",
            padding: "0.8rem 1rem",
            borderRadius: "8px",
            border: outOfSync ? "2px solid #f59e0b" : "1px solid #86efac",
            background: outOfSync ? "#fffbeb" : "#f0fdf4",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "10px",
            flexWrap: "wrap"
          }}
        >
          <span style={{ fontSize: "13px", color: outOfSync ? "#92400e" : "#166534" }}>
            {outOfSync
              ? `대본이 아래 씬 카드와 다릅니다 (${changedCount}곳). 버튼을 누르면 씬별로 나눠서 씬 카드에 모두 들어갑니다. 바뀌지 않은 씬의 이미지·영상·음성은 그대로 유지돼요.`
              : `대본 ${scenes.length}개 씬이 씬 카드에 모두 반영되어 있습니다.`}
          </span>
          <button
            type="button"
            className="primary-button"
            disabled={isBusy || editingIndex !== null}
            onClick={() => {
              setRunning("apply");
              onApplyScenes();
            }}
          >
            {isBusy && running === "apply" ? busyLabel("apply", "씬 카드에 적용 중...") : `🎬 씬 일괄 적용하기 (${scenes.length}개 씬)`}
          </button>
        </div>
      )}
    </section>
  );
}
