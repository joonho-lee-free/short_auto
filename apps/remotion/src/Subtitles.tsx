import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { SubtitleItem, SubtitleStyle } from "./types";

interface SubtitlesProps {
  subtitles: SubtitleItem[];
  subtitleStyle?: SubtitleStyle;
}

function hexToRgba(hex: string, alpha: number): string {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 6 ? h : "000000", 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

export const Subtitles: React.FC<SubtitlesProps> = ({ subtitles, subtitleStyle }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isLandscape = width > height;
  const currentTime = frame / fps;

  // 현재 재생 시간에 해당하는 자막 블록 탐색
  const currentSub = subtitles.find(
    (s) => currentTime >= s.start && currentTime <= s.end
  );

  if (!currentSub || !currentSub.text.trim()) {
    return null;
  }

  // 자막 시작 시점에서의 프레임 오프셋 (스프링 팝업 효과)
  const startFrame = Math.round(currentSub.start * fps);
  const relativeFrame = Math.max(0, frame - startFrame);

  const scale = spring({
    frame: relativeFrame,
    fps,
    config: {
      damping: 14,
      stiffness: 220,
      mass: 0.8,
    },
  });

  const opacity = interpolate(relativeFrame, [0, 4], [0, 1], {
    extrapolateRight: "clamp",
  });

  // 제작 설정의 자막 스타일 (없으면 예전 기본 박스 스타일)
  if (subtitleStyle) {
    const st = subtitleStyle;
    const o = st.outline;
    const strokeShadow = o > 0 && !st.box
      ? [
          `${-o}px ${-o}px 0 ${st.outlineColor}`, `${o}px ${-o}px 0 ${st.outlineColor}`,
          `${-o}px ${o}px 0 ${st.outlineColor}`, `${o}px ${o}px 0 ${st.outlineColor}`,
          `0 ${-o}px 0 ${st.outlineColor}`, `0 ${o}px 0 ${st.outlineColor}`,
          `${-o}px 0 0 ${st.outlineColor}`, `${o}px 0 0 ${st.outlineColor}`,
        ]
      : [];
    if (st.shadow > 0 && !st.box) strokeShadow.push(`${st.shadow}px ${st.shadow}px ${st.shadow}px rgba(0,0,0,0.6)`);
    const custom = typeof st.posX === "number" && typeof st.posY === "number";
    const place: React.CSSProperties = custom
      ? { top: `${st.posY}%`, bottom: "auto", height: 0 }
      : st.position === "top"
        ? { top: st.offsetPx }
        : st.position === "middle"
        ? { top: 0, bottom: 0 }
        : { bottom: st.offsetPx };
    return (
      <div
        style={{
          position: "absolute",
          left: custom ? `${st.posX}%` : 0,
          right: custom ? "auto" : 0,
          width: custom ? 0 : undefined,
          ...place,
          display: "flex",
          justifyContent: "center",
          alignItems: "center",
          padding: custom ? 0 : "0 60px",
          overflow: "visible",
          pointerEvents: "none",
          zIndex: 50,
        }}
      >
        <span
          style={{
            transform: `scale(${scale})`,
            opacity,
            display: "inline-block",
            fontFamily: `"${st.font}", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif`,
            fontSize: `${st.size}px`,
            fontWeight: st.bold ? 800 : 500,
            lineHeight: st.lineHeight ?? 1.33,
            color: st.color,
            textAlign: "center",
            whiteSpace: "pre",
            letterSpacing: `${st.letterSpacingEm ?? 0}em`,
            textShadow: strokeShadow.join(", ") || undefined,
            background: st.box ? hexToRgba(st.boxColor, st.boxOpacity) : undefined,
            padding: st.box ? `${Math.round(st.size * 0.22)}px ${Math.round(st.size * 0.45)}px` : undefined,
            borderRadius: st.box ? `${Math.round(st.size * 0.25)}px` : undefined,
          }}
        >
          {currentSub.text}
        </span>
      </div>
    );
  }

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: isLandscape ? 90 : 390, // 세로(9:16)는 하단 안전지대, 가로(16:9)는 화면 아래쪽
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        padding: "0 40px",
        pointerEvents: "none",
        zIndex: 50,
      }}
    >
      <div
        style={{
          transform: `scale(${scale})`,
          opacity,
          background: "rgba(10, 15, 29, 0.85)",
          backdropFilter: "blur(12px)",
          border: "2px solid rgba(56, 189, 248, 0.45)",
          borderRadius: "24px",
          padding: "16px 36px",
          boxShadow: "0 12px 36px rgba(0, 0, 0, 0.8), 0 0 24px rgba(56, 189, 248, 0.3)",
          maxWidth: isLandscape ? "1600px" : "1000px",
          textAlign: "center",
          whiteSpace: "nowrap",
        }}
      >
        <span
          style={{
            fontFamily:
              'Pretendard, -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Segoe UI", Roboto, sans-serif',
            fontSize: currentSub.text.length > 14 ? "60px" : "65px", // 기존 46~50px에서 1.3배 확대
            fontWeight: 800,
            lineHeight: 1.2,
            color: "#ffffff",
            letterSpacing: "-0.5px",
            textShadow:
              "0 3px 6px rgba(0,0,0,0.95), -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000",
            whiteSpace: "nowrap",
            display: "inline-block",
          }}
        >
          {currentSub.text}
        </span>
      </div>
    </div>
  );
};
