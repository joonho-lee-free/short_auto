// OpenAI gpt-4o-mini-tts 성우 목소리 13종 (한국어로도 자연스럽게 읽음)
export interface VoiceOption {
  readonly id: string;
  readonly label: string;
  readonly desc: string;
}

export const TTS_VOICES: readonly VoiceOption[] = [
  { id: "marin", label: "Marin", desc: "여성 · 자연스럽고 또렷함 (추천)" },
  { id: "cedar", label: "Cedar", desc: "남성 · 차분하고 깊은 톤 (추천)" },
  { id: "coral", label: "Coral", desc: "여성 · 밝고 친근함" },
  { id: "nova", label: "Nova", desc: "여성 · 경쾌하고 젊은 느낌" },
  { id: "shimmer", label: "Shimmer", desc: "여성 · 부드럽고 따뜻함" },
  { id: "sage", label: "Sage", desc: "여성 · 지적이고 안정적" },
  { id: "alloy", label: "Alloy", desc: "중성 · 담백한 내레이션" },
  { id: "fable", label: "Fable", desc: "중성 · 이야기꾼 느낌" },
  { id: "ballad", label: "Ballad", desc: "남성 · 감성적, 서정적" },
  { id: "verse", label: "Verse", desc: "남성 · 표현력 풍부" },
  { id: "ash", label: "Ash", desc: "남성 · 또렷하고 힘 있음" },
  { id: "echo", label: "Echo", desc: "남성 · 맑고 담담함" },
  { id: "onyx", label: "Onyx", desc: "남성 · 낮고 묵직한 다큐 톤" }
];

export const DEFAULT_TTS_VOICE = "marin";

export function voiceLabel(id: string | null | undefined): string {
  const v = TTS_VOICES.find((x) => x.id === id);
  return v ? `${v.label} (${v.desc})` : id ?? "";
}

// 톤 지시문 빠른 예시
export const TONE_PRESETS: readonly { readonly label: string; readonly text: string }[] = [
  { label: "쇼츠 기본", text: "한국어 유튜브 쇼츠 나레이션. 또렷하고 자신감 있는 전문 성우 톤으로, 문장 끝을 흐리지 말고 핵심 단어에 힘을 주며 경쾌한 속도로 읽어 주세요." },
  { label: "다큐", text: "차분하고 묵직한 다큐멘터리 성우 톤. 낮은 목소리로 천천히, 문장 사이에 여운을 두고 신뢰감 있게 읽어 주세요." },
  { label: "미스터리", text: "속삭이듯 긴장감 있는 톤. 궁금증을 자아내도록 중요한 대목 앞에서 잠깐 멈추고, 낮고 은밀하게 읽어 주세요." },
  { label: "밝고 신나게", text: "밝고 에너지 넘치는 톤. 웃음기 있는 목소리로 빠르고 리듬감 있게, 놀라운 부분에서는 감탄하듯 읽어 주세요." },
  { label: "감성", text: "따뜻하고 감성적인 톤. 부드럽게 천천히, 마음을 어루만지듯 진심을 담아 읽어 주세요." }
];
