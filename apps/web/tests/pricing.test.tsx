import "@testing-library/jest-dom/vitest";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CreditSummaryPanel } from "../src/components/CreditSummaryPanel";
import { SceneStructureEditor } from "../src/components/SceneStructureEditor";
import { estimateCost, estimateScenes, snapDuration, type PricingConfig } from "../src/pricing";
import type { VideoSceneItem } from "../src/types";

const pricing: PricingConfig = {
  updated_at: "2026-11-12",
  unit: "크레딧",
  balance: 60,
  models: {
    grok_video_v15_lite: { durations: { "5": 5, "8": 5 } },
    veo3_1: { durations: { "4": 20, "6": 30, "8": 40 } },
    kling_o3_flf: { durations: { "5": null, "10": null } },
    seedance_2_0: { durations: { "5": null } }
  }
};

function scene(id: number, duration: number, model?: string): VideoSceneItem {
  return {
    scene_id: id,
    target_duration: duration,
    start: 0,
    end: duration,
    duration_frames: duration * 30,
    narration: `씬 ${id}`,
    start_image_prompt: "",
    start_image_url: null,
    video_prompt: "",
    generated_video_url: null,
    final_frame_url: null,
    continuity: { camera: "", subject_state: "", lighting: "", handoff_description: "" },
    is_locked: false,
    video_duration: duration,
    video_model: model ?? null
  } as VideoSceneItem;
}

describe("pricing helpers", () => {
  it("snaps to the nearest supported duration", () => {
    expect(snapDuration("veo3_1", 5, pricing)).toBe(6);
    expect(snapDuration("veo3_1", 10, pricing)).toBe(8);
    expect(snapDuration("grok_video_v15_lite", 8, pricing)).toBe(8);
    // Kling O3 는 1초 단위 (3~15초)
    expect(snapDuration("kling_o3_flf", 8, null)).toBe(8);
    expect(snapDuration("kling_o3_flf", 2, null)).toBe(3);
    // 요금표에 없는 다른 Kling 모델은 기존 규칙 (5/10)
    expect(snapDuration("kling_other", 8, null)).toBe(10);
  });

  it("estimates cost per scene and mixed totals", () => {
    expect(estimateCost("veo3_1", 8, pricing)).toEqual({ billedDuration: 8, credits: 40 });
    // 1초 단위 모델은 요금표가 비어 있으면 초당 조회값(1.25), 그 밖의 모델은 미설정
    expect(estimateCost("kling_o3_flf", 5, pricing)).toEqual({ billedDuration: 5, credits: 6.25 });
    expect(estimateCost("seedance_2_0", 5, pricing)).toEqual({ billedDuration: 5, credits: null });

    const scenes = [scene(1, 8, "veo3_1"), scene(2, 8), scene(3, 8), scene(4, 5, "seedance_2_0")];
    const est = estimateScenes(scenes, (s) => s.video_model || "grok_video_v15_lite", (s) => s.video_duration ?? 5, pricing);
    expect(est.total).toBe(50);
    expect(est.unknownCount).toBe(1);
    expect(est.byModel.grok_video_v15_lite).toEqual({ scenes: 2, credits: 10, unknown: 0 });
  });
});

describe("CreditSummaryPanel", () => {
  it("shows the single-model headline and a balance warning", () => {
    // 나레이션이 있는 씬은 영상 길이 칸이 아니라 나레이션 실측 길이(target_duration)를 따름
    const scenes = [scene(1, 8), scene(2, 8)].map((s) => ({ ...s, voice_duration: 7.65 }));
    render(
      <CreditSummaryPanel
        scenes={scenes}
        defaultModel="veo3_1"
        pricing={pricing}
        usage={null}
        onEditPricing={() => undefined}
      />
    );
    expect(screen.getByText("전체 2씬 × 8초, Google Veo 3.1 기준 총 80크레딧")).toBeInTheDocument();
    expect(screen.getByText(/20크레딧 더 필요합니다/)).toBeInTheDocument();
  });
});

describe("SceneStructureEditor", () => {
  it("shows the longer duration on a tie, like generation and cost", () => {
    render(
      <SceneStructureEditor
        projectId="261112_0900"
        scene={{ ...scene(1, 5), narration: "" }}
        videoModelId="veo3_1"
        isStructured={true}
        defaultStyleId="vintage_anime"
        disabled={false}
        onUpdated={() => undefined}
      />
    );
    expect(screen.getByText(/영상 5초 → 이 모델은 6초로 생성/)).toBeInTheDocument();
  });
});
