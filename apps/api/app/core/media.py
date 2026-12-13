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


ASS_STYLE_FORMAT = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
                    "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")


def ass_head(width: int, height: int, styles: list[str] = (), wrap_style: int | None = 2) -> list[str]:
    """ASS 파일 머리말 줄들 ([Script Info] + [V4+ Styles] + [Events] Format). wrap_style=None 이면 WrapStyle 줄 없음."""
    info = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "ScaledBorderAndShadow: yes"]
    if wrap_style is not None:
        info.append(f"WrapStyle: {wrap_style}")
    return [*info, "", "[V4+ Styles]", ASS_STYLE_FORMAT, *styles, "", "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]


def run_ffmpeg(args: list[str], cwd: Path | None = None, error: str = "ffmpeg 실패", tail: int = 800) -> subprocess.CompletedProcess:
    """ffmpeg -y <args> 실행. 실패하면 RuntimeError("<error>: <stderr 끝부분>")."""
    res = subprocess.run(["ffmpeg", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                         cwd=str(cwd) if cwd else None)
    if res.returncode != 0:
        raise RuntimeError(f"{error}: {res.stderr[-tail:]}")
    return res
