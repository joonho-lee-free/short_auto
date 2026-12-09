"""📼 원본 컷을 그대로 씬 영상으로 (원본 영상 편집 방식).

원본 컷 조각(scene_XX_guide.mp4) → 글자 처리(가리기 / 흐리게 / 번지게 지우기) → scene_XX_video.mp4
그 뒤는 평소 흐름 그대로: 원래 소리는 합치기 기본값이 '끔' → 우리말 나레이션(TTS) + 자막 + ✨ 강조 문구 + 🔊 효과음 → 합치기.
⚠️ 남의 영상 화면을 그대로 쓰는 방식 — 판매자 허락 등 사용 권한을 확인하고 쓰기.

scene["text_fix"] = {"mode": "cover"|"blur"|"erase"|"none", "boxes": [[x, y, w, h], …] (0~1 비율), "color": "#000000", "opacity": 0.9}
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

MODES = ("cover", "blur", "erase", "none")
MAX_BOXES = 4
# 원본 화면 글자 위치(위·가운데·아래) → 기본으로 가릴 네모
DEFAULT_BOX = {"top": [0.05, 0.08, 0.90, 0.16], "middle": [0.05, 0.40, 0.90, 0.16], "bottom": [0.05, 0.70, 0.90, 0.16]}


def _scenes_dir(project_dir: Path) -> Path:
    from app.production.service import SCENES_DIR_NAME

    return project_dir / SCENES_DIR_NAME


def _probe(path: Path) -> tuple[int, int, float]:
    res = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True)
    try:
        d = json.loads(res.stdout or "{}")
        st = (d.get("streams") or [{}])[0]
        return int(st.get("width") or 0), int(st.get("height") or 0), float((d.get("format") or {}).get("duration") or 0)
    except (ValueError, TypeError):
        return 0, 0, 0.0


def _pos_key(where: str) -> str:
    w = str(where or "").lower()
    if any(k in w for k in ("top", "upper", "위", "상단")):
        return "top"
    if any(k in w for k in ("bottom", "lower", "아래", "하단")):
        return "bottom"
    return "middle"


def default_fix(scene: dict) -> dict:
    """원본 컷에 화면 글자가 있었으면 그 위치를 기본으로 가림 (없으면 가운데)."""
    g = scene.get("guide_text") or {}
    has_text = bool(str(g.get("onscreen") or g.get("onscreen_original") or "").strip())
    return {"mode": "cover" if has_text else "none", "boxes": [list(DEFAULT_BOX[_pos_key(g.get("position", ""))])] if has_text else [],
            "color": "#000000", "opacity": 0.85}


def normalize_fix(raw: dict | None) -> dict:
    raw = raw or {}
    mode = raw.get("mode") if raw.get("mode") in MODES else "cover"
    boxes = []
    for b in (raw.get("boxes") or [])[:MAX_BOXES]:
        try:
            x, y, w, h = (max(0.0, min(1.0, float(v))) for v in list(b)[:4])
        except (TypeError, ValueError):
            continue
        w, h = min(w, 1.0 - x), min(h, 1.0 - y)
        if w >= 0.01 and h >= 0.01:
            boxes.append([round(x, 4), round(y, 4), round(w, 4), round(h, 4)])
    color = str(raw.get("color") or "#000000")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = "#000000"
    try:
        opacity = max(0.2, min(1.0, float(raw.get("opacity", 0.85))))
    except (TypeError, ValueError):
        opacity = 0.85
    if not boxes:
        mode = "none"
    return {"mode": mode, "boxes": boxes, "color": color, "opacity": round(opacity, 2)}


def build_filter(fix: dict, width: int, height: int) -> str | None:
    """글자 처리 ffmpeg 필터 (-filter_complex, 입력 [0:v] → 출력 [v]). 처리할 게 없으면 None."""
    if fix["mode"] == "none" or not fix["boxes"]:
        return None
    px = []
    for x, y, w, h in fix["boxes"]:
        bx, by = int(round(x * width)), int(round(y * height))
        bw, bh = max(2, int(round(w * width))), max(2, int(round(h * height)))
        bw, bh = min(bw, width - bx), min(bh, height - by)
        if bw >= 2 and bh >= 2:
            px.append((bx, by, bw, bh))
    if not px:
        return None
    if fix["mode"] == "cover":
        col = "0x" + fix["color"][1:]
        chain = ",".join(f"drawbox=x={x}:y={y}:w={w}:h={h}:color={col}@{fix['opacity']}:t=fill" for x, y, w, h in px)
        return f"[0:v]{chain}[v]"
    if fix["mode"] == "erase":  # 주변 픽셀로 메우기 (가장자리에 닿으면 안 돼서 1px 안쪽으로)
        parts = []
        for x, y, w, h in px:
            x2, y2 = max(1, x), max(1, y)
            w2, h2 = min(w, width - 1 - x2), min(h, height - 1 - y2)
            if w2 >= 2 and h2 >= 2:
                parts.append(f"delogo=x={x2}:y={y2}:w={w2}:h={h2}")
        return f"[0:v]{','.join(parts)}[v]" if parts else None
    # blur: 네모마다 잘라서 흐리게 한 뒤 다시 덮기
    n = len(px)
    split = f"[0:v]split={n + 1}[base]" + "".join(f"[c{i}]" for i in range(n))
    chains = [split]
    for i, (x, y, w, h) in enumerate(px):
        r = max(4, min(w, h) // 4)
        chains.append(f"[c{i}]crop={w}:{h}:{x}:{y},boxblur={r}:3[b{i}]")
    last = "base"
    for i, (x, y, _w, _h) in enumerate(px):
        out = "v" if i == n - 1 else f"o{i}"
        chains.append(f"[{last}][b{i}]overlay={x}:{y}[{out}]")
        last = out
    return ";".join(chains)


def apply(project_dir: Path, scene_id: int, raw_fix: dict | None) -> Path:
    """원본 컷 조각 → 글자 처리 → 이 씬의 영상(scene_XX_video.mp4). 예전 영상·미리보기는 지움."""
    from app.production.shots import _read, _scene, _write

    d = _scenes_dir(project_dir)
    src = d / f"scene_{scene_id:02d}_guide.mp4"
    if not src.exists():
        raise ValueError("이 씬에는 원본 컷 영상이 없어요 — ② 가이드 분석으로 원본 컷을 먼저 받아 주세요")
    fix = normalize_fix(raw_fix)
    width, height, dur = _probe(src)
    if width <= 0 or height <= 0:
        raise ValueError("원본 컷 영상을 읽지 못했어요")
    out = d / f"scene_{scene_id:02d}_video.mp4"
    tmp = d / f"scene_{scene_id:02d}_video_guide_tmp.mp4"
    fc = build_filter(fix, width, height)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]
    if fc:
        cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", str(tmp)]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"원본 컷 처리 실패: {res.stderr[-400:]}")
    shutil.move(str(tmp), str(out))
    # 미리보기용 첫 장면 · 예전 합친 결과 정리
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-frames:v", "1", str(d / f"scene_{scene_id:02d}_final.png")], capture_output=True)
    for suffix in ("preview.mp4", "preview.json"):
        (d / f"scene_{scene_id:02d}_{suffix}").unlink(missing_ok=True)
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    sc["video_source"] = "guide"
    sc["text_fix"] = fix
    sc["guide_video_secs"] = round(dur, 2)
    _write(project_dir, scenes)
    return out


def clear(project_dir: Path, scene_id: int) -> None:
    """원본 컷으로 만든 씬 영상 지우기 (다른 방식으로 만든 영상은 건드리지 않음)."""
    from app.production.shots import _read, _scene, _write

    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    if sc.get("video_source") != "guide":
        return
    d = _scenes_dir(project_dir)
    for suffix in ("video.mp4", "final.png", "preview.mp4", "preview.json"):
        (d / f"scene_{scene_id:02d}_{suffix}").unlink(missing_ok=True)
    sc.pop("video_source", None)
    sc.pop("guide_video_secs", None)
    _write(project_dir, scenes)
