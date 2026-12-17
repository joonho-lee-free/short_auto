import React from "react";
import { Composition } from "remotion";
import { ShortsComposition } from "./ShortsComposition";
import { CardsOverlay } from "./MotionCards";
import { PptMotion, pptFrames } from "./PptMotion";
import type { ShortsProps } from "./types";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ShortsVideo"
        component={ShortsComposition as any}
        durationInFrames={24 * 30} // 기본 30초 (24 FPS 기준)
        fps={24}
        width={1080}
        height={1920}
        defaultProps={{
          videoSrc: "",
          audioSrc: "",
          bgmSrc: undefined,
          bgmVolume: 0.15,
          subtitles: [],
          durationInFrames: 24 * 30,
          title: undefined,
          width: 1080,
          height: 1920,
        }}
        calculateMetadata={async ({ props }) => {
          const frames = typeof props.durationInFrames === "number" ? props.durationInFrames : 24 * 30;
          // 프로젝트 화면비 (9:16 -> 1080x1920, 16:9 -> 1920x1080)
          const width = typeof props.width === "number" && props.width > 0 ? props.width : 1080;
          const height = typeof props.height === "number" && props.height > 0 ? props.height : 1920;
          return {
            durationInFrames: Math.max(24, frames),
            width,
            height,
            props,
          };
        }}
      />
      {/* 🏷️ 합친 영상 위에 모션 카드(장소·인물·슬로건)만 얹기 */}
      <Composition
        id="CardsOverlay"
        component={CardsOverlay as any}
        durationInFrames={24 * 30}
        fps={24}
        width={1080}
        height={1920}
        defaultProps={{ videoSrc: "", cards: [], durationInFrames: 24 * 30 }}
        calculateMetadata={async ({ props }: any) => ({
          durationInFrames: Math.max(24, props.durationInFrames || 24 * 30),
          width: props.width || 1080,
          height: props.height || 1920,
          props,
        })}
      />
      {/* 🎞️ PPT 모션그래픽 (가로, 공공 입찰 샘플과 같은 모양). 내용은 slides 만 바꿈 */}
      <Composition
        id="PptMotion"
        component={PptMotion as any}
        durationInFrames={30 * 10}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{ slides: [], label: "" }}
        calculateMetadata={async ({ props }: any) => ({ durationInFrames: Math.max(30, pptFrames(props.slides || [], 30)), props })}
      />
    </>
  );
};
