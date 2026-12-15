"""서버 PC의 Claude Code(구독, 추가 비용 없음)를 명령줄로 부름."""
import os, subprocess
from pathlib import Path


def claude_exe() -> Path | None:
    """데스크톱 앱이 깔아 둔 claude.exe 중 가장 최근 것."""
    exes = sorted(Path(os.environ.get("APPDATA", "")).glob("Claude/claude-code/*/*/claude.exe"), key=lambda p: p.stat().st_mtime)
    return exes[-1] if exes else None


def ask(root: Path, prompt: str, model: str = "sonnet", tools: str = "", timeout: int = 300) -> str:
    """한 번 묻고 답 글만 돌려줌. 실패하면 ""."""
    exe = claude_exe()
    if not exe: return ""
    p = subprocess.run([str(exe), "-p", prompt, "--model", model, "--allowedTools", tools], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    return p.stdout.strip() if not p.returncode else ""
