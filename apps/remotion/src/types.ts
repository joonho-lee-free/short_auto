export interface SubtitleItem {
  start: number;
  end: number;
  text: string;
}

/** 💬 자막 스타일 (API production_settings.subtitle_style → px 환산값) */
export interface SubtitleStyle {
  position: "bottom" | "middle" | "top";
  offsetPx: number;
  font: string;
  size: number;
  bold: boolean;
  color: string;
  outline: number;
  outlineColor: string;
  shadow: number;
  box: boolean;
  boxColor: string;
  boxOpacity: number;
  /** 자간 (em) */
  letterSpacingEm?: number;
  /** 줄 높이 (em) — FFmpeg 자막과 같은 줄 간격 */
  lineHeight?: number;
  /** 직접 지정한 자막 중심 위치 (화면 %) */
  posX?: number | null;
  posY?: number | null;
  /** 🔤 프로젝트 폰트 폴더(short_auto/fonts)의 글꼴 파일 (public/fonts 로 복사됨) */
  fontFaces?: { family: string; weight: number; file: string }[];
  fontsDir?: string | null;
}

export interface ShortsProps {
  videoSrc: string;
  audioSrc: string;
  bgmSrc?: string;
  bgmVolume?: number;
  subtitles: SubtitleItem[];
  durationInFrames: number;
  title?: string;
  width?: number;
  height?: number;
  subtitleStyle?: SubtitleStyle;
}
