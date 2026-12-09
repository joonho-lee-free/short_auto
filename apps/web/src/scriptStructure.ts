// 씬 구조 대본 파서 (백엔드 app/scripts/structured.py 와 같은 규칙, 화면 표시용)
//
//   씬 1. 전설적인 장인 | 5초
//   나레이션: ...
//   주인공 행동: ...
//   카메라: ...

export interface ParsedScene {
  readonly sceneNumber: number;
  title: string;
  duration: number;
  narration: string;
  characterAction: string;
  cameraAction: string;
}

type FieldKey = "narration" | "characterAction" | "cameraAction" | "duration" | "title";

const DEFAULT_DURATION = 5;
const HEADER_RE = /^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*(?:씬|scene)\s*(\d{1,3})\s*[.:)\-]?\s*(.*?)\s*(?:\*\*)?\s*$/i;
const DURATION_RE = /(\d{1,2}(?:\.\d)?)\s*(?:초|seconds?|sec|s)(?![A-Za-z])/i;

const FIELD_ALIASES: ReadonlyArray<[FieldKey, string]> = (
  [
    ["narration", "나레이션"],
    ["narration", "내레이션"],
    ["narration", "narration"],
    ["narration", "대사"],
    ["characterAction", "주인공 행동"],
    ["characterAction", "주인공행동"],
    ["characterAction", "행동"],
    ["characterAction", "장면"],
    ["characterAction", "action"],
    ["cameraAction", "카메라 행동"],
    ["cameraAction", "카메라 연출"],
    ["cameraAction", "카메라연출"],
    ["cameraAction", "연출"],
    ["cameraAction", "영상용"],
    ["characterAction", "이미지용"],
    ["characterAction", "시작 이미지"],
    ["cameraAction", "카메라행동"],
    ["cameraAction", "카메라"],
    ["cameraAction", "camera"],
    ["duration", "영상 길이"],
    ["duration", "비디오 길이"],
    ["duration", "길이"],
    ["duration", "duration"],
    ["title", "제목"],
    ["title", "title"]
  ] as Array<[FieldKey, string]>
).sort((a, b) => b[1].length - a[1].length);

function clampDuration(value: number): number {
  return Math.round(Math.max(2, Math.min(15, value)) * 10) / 10;
}

function parseDuration(text: string): number | null {
  const m = DURATION_RE.exec(text || "");
  return m ? clampDuration(parseFloat(m[1])) : null;
}

// 라벨 뒤에 붙어도 같은 칸 ("카메라연출", "주인공행동 묘사" …)
const LABEL_SUFFIXES = ["", "연출", "워크", "무빙", "묘사", "설명", "지시", "컷", "이미지컷", "프롬프트"];
/** 라벨 비교용: 괄호 속 말·띄어쓰기 빼기. '주인공행동(이미지컷)' → '주인공행동' */
const normLabel = (label: string) => label.replace(/[(（[].*?[)）\]]/g, "").replace(/[\s*_`#]+/g, "").toLowerCase();
function labelKey(label: string): FieldKey | null {
  const n = normLabel(label);
  if (!n) return null;
  for (const [key, alias] of FIELD_ALIASES) {
    const a = normLabel(alias);
    if (n.startsWith(a) && LABEL_SUFFIXES.includes(n.slice(a.length))) return key;
  }
  return null;
}

function matchField(line: string): [FieldKey, string] | null {
  const stripped = line.trim().replace(/^[-*•]+/, "").trim().replace(/\*\*/g, "").replace(/^[\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F\u200D]+\s*/u, "");
  const labeled = /^(.{1,24}?)\s*[:：]\s*(.*)$/.exec(stripped);  // '주인공행동(이미지컷): …', '카메라연출: …'
  if (labeled) {
    const key = labelKey(labeled[1]);
    if (key) return [key, labeled[2].trim()];
  }
  const alone = labelKey(stripped);  // 라벨만 한 줄 (값은 다음 줄)
  if (alone) return [alone, ""];
  const lower = stripped.toLowerCase();
  for (const [key, alias] of FIELD_ALIASES) {
    if (!lower.startsWith(alias.toLowerCase())) continue;
    const rest = stripped.slice(alias.length);
    if (!rest) return [key, ""];
    if (/^[:：\-—]/.test(rest)) return [key, rest.slice(1).trim()];
    if (rest.startsWith(" ") && /^[:：]/.test(rest.trim())) return [key, rest.trim().slice(1).trim()];
  }
  return null;
}

export function parseStructuredScript(text: string | null | undefined): ParsedScene[] {
  const scenes: ParsedScene[] = [];
  let current: ParsedScene | null = null;
  let currentField: FieldKey | null = null;

  for (const rawLine of (text ?? "").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) {
      if (current && currentField && current[currentField as "narration"]) currentField = null;
      continue;
    }
    const header = HEADER_RE.exec(line);
    if (header) {
      let rawTitle = header[2] ?? "";
      let duration = parseDuration(rawTitle);
      const rng = /(\d{1,2}):(\d{2})(?:\.\d+)?\s*[~〜\-–—]\s*(\d{1,2}):(\d{2})(?:\.\d+)?/.exec(rawTitle);  // "(00:00 ~ 00:03)" → 3초
      if (rng) {
        const a = parseInt(rng[1], 10) * 60 + parseInt(rng[2], 10);
        const b = parseInt(rng[3], 10) * 60 + parseInt(rng[4], 10);
        if (duration === null && b > a) duration = clampDuration(b - a);
        rawTitle = (rawTitle.slice(0, rng.index) + rawTitle.slice(rng.index + rng[0].length)).trim().replace(/^[\s()（）[\]]*[—–\-:|]+\s*/, "");
      }
      const title = rawTitle
        .replace(DURATION_RE, "")
        .replace(/[|｜/\[\]()（）]+/g, " ")
        .replace(/\s{2,}/g, " ")
        .replace(/^[\s.\-·:]+|[\s.\-·:]+$/g, "");
      current = {
        sceneNumber: parseInt(header[1], 10),
        title,
        duration: duration ?? DEFAULT_DURATION,
        narration: "",
        characterAction: "",
        cameraAction: ""
      };
      scenes.push(current);
      currentField = null;
      continue;
    }
    if (!current) continue;

    const matched = matchField(line);
    if (matched) {
      const [key, value] = matched;
      if (key === "duration") {
        const d = parseDuration(value);
        if (d !== null) current.duration = d;
        currentField = null;
      } else if (key === "title") {
        current.title = value;
        currentField = null;
      } else {
        current[key] = value;
        currentField = key;
      }
      continue;
    }
    if (currentField === "narration" || currentField === "characterAction" || currentField === "cameraAction") {
      current[currentField] = `${current[currentField]} ${line}`.trim();
    }
  }
  scenes.forEach(splitInlineLabels);
  return scenes.filter((s) => s.narration || s.characterAction || s.cameraAction);
}

// 나레이션 한 줄 안에 연출 라벨이 섞여 들어온 경우 ("…없었습니다. 주인공행동(이미지컷): … 카메라연출: …")
const INLINE_LABEL_RE = /(?:^|(?<=[\s.!?…。"'”’]))(주인공\s*행동|이미지\s*컷|이미지용|카메라\s*연출|카메라\s*행동|카메라|영상용)\s*(?:[(（][^)）]{0,20}[)）])?\s*[:：]/g;
function splitInlineLabels(sc: ParsedScene) {
  const text = sc.narration;
  const hits = [...text.matchAll(INLINE_LABEL_RE)];
  if (!hits.length) return;
  sc.narration = text.slice(0, hits[0].index).trim();
  hits.forEach((m, i) => {
    const from = (m.index ?? 0) + m[0].length;
    const value = text.slice(from, i + 1 < hits.length ? hits[i + 1].index : text.length).trim();
    if (!value) return;
    const cam = ["카메라연출", "카메라행동", "카메라", "영상용"].includes(m[1].replace(/\s/g, ""));
    if (cam) sc.cameraAction = value; else sc.characterAction = value;
  });
}

export function isStructuredScript(text: string | null | undefined): boolean {
  return parseStructuredScript(text).some((s) => s.narration);
}

/** 구조 대본이면 나레이션만 이어 붙인 텍스트, 아니면 원문 */
export function narrationOnly(text: string | null | undefined): string {
  const scenes = parseStructuredScript(text);
  if (scenes.some((s) => s.narration)) {
    return scenes.map((s) => s.narration.trim()).filter(Boolean).join(" ");
  }
  return (text ?? "").trim();
}

/** 1.2배속 낭독 기준 대략 1초에 9.5자 */
export function estimateSeconds(narration: string): number {
  return Math.round((narration.length / 9.5) * 10) / 10;
}

function formatDuration(value: number): string {
  return Number.isInteger(value) ? `${value}초` : `${value.toFixed(1)}초`;
}

/** 백엔드 format_structured_script 와 같은 형식으로 대본 텍스트를 만듭니다 */
export function formatStructuredScript(scenes: readonly ParsedScene[]): string {
  return scenes
    .map((sc, i) => {
      const title = sc.title.trim() || `씬 ${i + 1}`;
      return [
        `씬 ${i + 1}. ${title} | ${formatDuration(sc.duration)}`,
        `나레이션: ${sc.narration.trim()}`,
        `주인공 행동: ${sc.characterAction.trim()}`,
        `카메라: ${sc.cameraAction.trim()}`
      ].join("\n");
    })
    .join("\n\n")
    .trim();
}
