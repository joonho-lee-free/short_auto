// 🔀 전체 씬 이미지/영상 나누기
// 시작 이미지칸에 여러 동작·사건이 이어서 적혀 있으면 이미지가 포스터처럼 어색해지므로,
// 이어지는 동작·사건은 영상칸으로 옮기고 이미지칸에는 한 순간만 남김 (바뀐 씬만 프롬프트 다시 만듦)
import { useState } from "react";
import { splitImageVideoAllScenes } from "../api";
import type { ProductionState } from "../types";

interface Props {
  readonly projectId: string;
  readonly disabled?: boolean;
  readonly onUpdated: (next: ProductionState) => void;
}

export function SplitImageVideoButton({ projectId, disabled, onUpdated }: Props) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function run() {
    setBusy(true);
    setMsg(null);
    try {
      const res = await splitImageVideoAllScenes(projectId);
      onUpdated(res.state);
      const ids = res.split.changed_scene_ids;
      setMsg({
        ok: true,
        text: ids.length
          ? `✅ ${ids.length}개 씬을 나눴어요 (씬 ${ids.join(", ")}) · 프롬프트 갱신됨 → 해당 씬 시작 이미지를 다시 생성해 주세요${res.split.warning ? ` · ${res.split.warning}` : ""}`
          : `✅ 나눌 씬이 없어요 (이미 잘 나뉘어 있음 · ${res.split.checked}씬 확인)`
      });
    } catch (err) {
      const m = err instanceof Error ? err.message : "나누기 실패";
      setMsg({ ok: false, text: /not found|404|405/i.test(m) ? "API 서버를 재시작해 주세요 (Ctrl + C → pnpm dev)." : m });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "4px", width: "100%" }}>
      <button
        type="button"
        className="secondary-button"
        disabled={disabled || busy}
        onClick={() => void run()}
        title="시작 이미지칸에 이어서 적힌 동작·사건(다가온다, 무릎을 꿇는다 …)은 영상칸으로 옮기고, 이미지칸에는 한 순간만 남겨요. 영상칸의 렌즈·조명·분위기는 이미지칸으로. 잠긴 씬은 건너뜀."
      >
        {busy ? "⏳ 이미지/영상 나누는 중..." : "🔀 전체 씬 이미지/영상 나누기 (이미지칸에 섞인 동작 → 영상칸)"}
      </button>
      {msg && <span style={{ fontSize: "12px", color: msg.ok ? "#047857" : "#dc2626" }}>{msg.text}</span>}
    </div>
  );
}
