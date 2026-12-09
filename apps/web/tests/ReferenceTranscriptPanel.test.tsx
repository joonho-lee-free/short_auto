import "@testing-library/jest-dom/vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ReferenceTranscriptPanel } from "../src/components/ReferenceTranscriptPanel";

describe("ReferenceTranscriptPanel", () => {
  it("renders audio status and triggers extract audio and STT", async () => {
    const user = userEvent.setup();
    const onExtractAudio = vi.fn();
    const onRunStt = vi.fn();

    const { rerender } = render(
      <ReferenceTranscriptPanel
        hasAudio={false}
        hasSelectedReference={true}
        isAudioBusy={false}
        isSttBusy={false}
        onExtractAudio={onExtractAudio}
        onRunStt={onRunStt}
        referenceScript={null}
      />
    );

    expect(screen.getByText("음성 필요")).toBeInTheDocument();
    const sttButton = screen.getByRole("button", { name: /받아쓰기/ });
    expect(sttButton).toBeDisabled();

    const extractButton = screen.getByRole("button", { name: /음성 추출/ });
    await user.click(extractButton);
    expect(onExtractAudio).toHaveBeenCalled();

    // Rerender after audio is ready
    rerender(
      <ReferenceTranscriptPanel
        hasAudio={true}
        hasSelectedReference={true}
        isAudioBusy={false}
        isSttBusy={false}
        onExtractAudio={onExtractAudio}
        onRunStt={onRunStt}
        referenceScript="첫 문장입니다."
      />
    );

    expect(screen.getByText("✓ 음성 준비됨")).toBeInTheDocument();
    expect(screen.getByText("첫 문장입니다.")).toBeInTheDocument();
    expect(sttButton).not.toBeDisabled();

    await user.click(sttButton);
    expect(onRunStt).toHaveBeenCalled();
  });
});
