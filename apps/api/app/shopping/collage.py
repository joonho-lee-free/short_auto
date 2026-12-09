"""🧩 '여러 칸으로 나뉜 사진(콜라주·분할 화면)' 감지.

시작 장면이 3칸짜리로 나오면 영상도 3칸으로 움직여서 9:16 한 화면에 사진 3장이 쌓인 영상이 됨.
화면 전체 폭(또는 높이)을 가로지르는 '칸 경계선'이 1/3·1/2·2/3 쯤에 있는지 봄.
- 경계선 = 위·아래 줄의 밝기가 거의 모든 칸(가로 위치)에서 크게 다름 (자연스러운 사진의 책상 모서리 등은 일부 구간만 다름)
- 흰 배경 제품 사진(빈 여백이 많음)은 칸으로 보지 않음 — 칸끼리 맞붙은 경계선만 봄
"""

from __future__ import annotations

import subprocess
from pathlib import Path

W, H = 90, 160  # 비교용 축소 크기 (9:16)
SEAM_SPAN = 0.78  # 경계선으로 보려면 이 비율 이상의 칸에서 밝기 차이가 커야 함
SEAM_DIFF = 22  # 0~255 밝기 차이
CANDIDATES = (1 / 3, 1 / 2, 2 / 3, 1 / 4, 3 / 4)
TOLERANCE = 0.06


def _gray(path: Path, w: int, h: int) -> list[list[int]] | None:
    res = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h},format=gray", "-frames:v", "1",
                          "-f", "rawvideo", "-"], capture_output=True)
    data = res.stdout
    if res.returncode != 0 or len(data) < w * h:
        return None
    return [list(data[y * w:(y + 1) * w]) for y in range(h)]


def _seams(rows: list[list[int]], span_need: float = SEAM_SPAN) -> list[float]:
    """화면을 가로지르는 경계선 위치 (0~1)."""
    h, w = len(rows), len(rows[0])
    out = []
    for y in range(2, h - 2):
        a, b = rows[y - 1], rows[y + 1]  # 한 줄 건너 비교 (축소 때 경계가 흐려져도 잡히게)
        span = sum(1 for x in range(w) if abs(a[x] - b[x]) >= SEAM_DIFF) / w
        if span >= span_need:
            out.append(y / h)
    return out


def _near_candidate(pos: float) -> bool:
    return any(abs(pos - c) <= TOLERANCE for c in CANDIDATES)


def is_collage(path: Path) -> bool:
    """세로(위아래로 쌓인 칸) 또는 가로(좌우로 나뉜 칸) 분할이면 True."""
    rows = _gray(path, W, H)
    if not rows:
        return False
    if any(_near_candidate(p) for p in _seams(rows)):
        return True
    # 좌우 분할: 열 단위로 봄. 흰 배경 위 제품의 세로 모서리와 헷갈리지 않게 '위부터 아래까지 거의 전부' 끊겨야 경계로 봄
    cols = [[rows[y][x] for y in range(H)] for x in range(W)]
    return any(abs(p - 0.5) <= TOLERANCE or abs(p - 1 / 3) <= TOLERANCE or abs(p - 2 / 3) <= TOLERANCE
               for p in _seams(cols, span_need=0.93))
