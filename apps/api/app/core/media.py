"""영상·오디오·자막에서 여러 모듈이 같이 쓰는 작은 도구."""
from __future__ import annotations

import subprocess
from pathlib import Path


def probe_duration(path: Path) -> float:
    """ffprobe 로 재생 길이(초). 길이를 못 읽으면 0.0."""
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def ass_time(t: float) -> str:
    """초 → ASS 자막 시각 (H:MM:SS.cc). 음수는 0 으로."""
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int((t % 3600) // 60):02d}:{t % 60:05.2f}"
