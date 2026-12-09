"""✂️ 원본 프레임 편집 모드 (쇼핑 쇼츠 — 원본 영상과 '같은 상품'일 때 상품을 그대로 살리는 방법).

1) 원본 컷 조각(scene_XX_guide.mp4)에서 1초마다 한 장 → 마음에 드는 장면 고르기 (scene_XX_guide_sel.jpg = 구도 참고 자리)
2) 그 장면을 이미지 편집: 상품·구도는 그대로, 글자 지우기 + 배경·소품·손만 바꾸기 → scene_XX_frame_edit.png (후보)
3) 결과를 보고 ✅ 시작 이미지로 쓰기 → scene_XX_start.png (그 이미지로 만든 영상·미리보기는 지움)

⚠️ 남의 영상 화면을 편집해서 쓰는 방식 — 배경·손·소품을 확실히 바꾸고, 나레이션·자막은 우리 것으로.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

SAMPLE_PREFIX = "gs"  # scene_XX_gs_00.jpg …


def _scenes_dir(project_dir: Path) -> Path:
    from app.production.service import SCENES_DIR_NAME

    return project_dir / SCENES_DIR_NAME


def _duration(path: Path) -> float:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def sample_frames(project_dir: Path, scene_id: int) -> list[dict]:
    """원본 컷 조각에서 1초마다 한 장 (0초, 1초, 2초 … + 끝 직전). 컷 조각이 바뀌면 다시 뽑음."""
    d = _scenes_dir(project_dir)
    clip = d / f"scene_{scene_id:02d}_guide.mp4"
    if not clip.exists():
        return []
    meta_f = d / f"scene_{scene_id:02d}_{SAMPLE_PREFIX}.json"
    key = f"{clip.stat().st_size}:{int(clip.stat().st_mtime)}"
    try:
        meta = json.loads(meta_f.read_text(encoding="utf-8")) if meta_f.exists() else {}
    except ValueError:
        meta = {}
    items = meta.get("items") or []
    if meta.get("key") == key and items and all((d / it["name"]).exists() for it in items):
        return items  # 🗑 지운 샘플은 목록에서 빠져 있어 다시 안 생김 (원본 컷이 바뀌면 새로 뽑음)
    for old in d.glob(f"scene_{scene_id:02d}_{SAMPLE_PREFIX}_*.jpg"):
        old.unlink(missing_ok=True)
    dur = _duration(clip)
    times = [float(t) for t in range(0, max(1, int(dur) + 1)) if t < dur - 0.05] or [0.0]
    if dur > 1.2 and dur - times[-1] > 0.6:
        times.append(round(max(0.0, dur - 0.15), 2))  # 끝 장면도 하나
    items = []
    for i, t in enumerate(times):
        name = f"scene_{scene_id:02d}_{SAMPLE_PREFIX}_{i:02d}.jpg"
        res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(clip), "-frames:v", "1", "-q:v", "3",
                              "-vf", "scale='min(720,iw)':-2", str(d / name)], capture_output=True)
        if res.returncode == 0 and (d / name).exists():
            items.append({"name": name, "t": round(t, 2)})
    meta_f.write_text(json.dumps({"key": key, "items": items}, ensure_ascii=False), encoding="utf-8")
    return items


def source_frame(project_dir: Path, scene_id: int) -> Path | None:
    """편집·글자 지우기에 쓸 원본 장면: 고른 장면이 있으면 그것, 없으면 원본 대표 장면."""
    d = _scenes_dir(project_dir)
    for name in (f"scene_{scene_id:02d}_guide_sel.jpg", f"scene_{scene_id:02d}_guide.jpg"):
        if (d / name).exists():
            return d / name
    return None


def pick_frame(project_dir: Path, scene_id: int, name: str | None) -> Path:
    """1초 샘플 중 하나를 '원본 대표 장면(구도 참고)' 자리에. name 이 비면 원래 대표 장면으로 되돌림."""
    d = _scenes_dir(project_dir)
    sel = d / f"scene_{scene_id:02d}_guide_sel.jpg"
    if not name:
        sel.unlink(missing_ok=True)
        src = d / f"scene_{scene_id:02d}_guide.jpg"
    else:
        src = d / Path(name).name
        if not src.name.startswith(f"scene_{scene_id:02d}_{SAMPLE_PREFIX}_") or not src.exists():
            raise ValueError("고른 장면을 찾을 수 없어요")
        shutil.copy2(src, sel)
    if not src.exists():
        raise ValueError("이 씬에는 원본 장면이 없어요")
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-frames:v", "1", str(d / f"scene_{scene_id:02d}_ref.png")],
                         capture_output=True)
    if res.returncode != 0:
        raise ValueError("이미지를 읽지 못했어요")
    return src


def default_instruction(scene: dict) -> str:
    bg = str(scene.get("background") or "").strip() or "밝고 깔끔한 한국 가정집"
    return (f"제품은 모양·색·라벨·버튼·위치·크기·각도를 원본 그대로 두세요. "
            f"배경과 소품은 '{bg}'(으)로 바꾸세요. "
            "손과 팔은 다른 사람의 손으로 바꾸세요 (피부톤·소매·손톱을 다르게). "
            "화면 위 자막·글자·스티커·워터마크는 모두 지우세요. "
            "조명은 밝은 자연광, 구도와 카메라 각도는 그대로.")


EDIT_WRAPPER = (
    "Edit image 1, a frame from a product video. KEEP THE PRODUCT EXACTLY AS IT IS — same shape, color, printed labels, "
    "buttons, position, size and angle; do not redraw, restyle or replace the product. Keep the same composition, framing "
    "and camera angle. Remove ALL overlaid text, subtitles, captions, stickers, emoji, watermarks and logos that are not "
    "physically printed on the product, and naturally rebuild what was behind them. Do not add any new text. "
    "One single full-frame photo, not a collage. Apply these edits (written in Korean): {instruction}"
)


MATCH_WRAPPER = (
    " Image 2 is the already-edited FIRST frame of this same shot: make the background, walls, surfaces, props, lighting, "
    "color grading and the hands/sleeves look EXACTLY the same as in image 2. Only the product position, the hand pose and the "
    "action moment should follow image 1. Output one photo that could be the last frame of the same continuous shot as image 2."
)


def edit_image(project_dir: Path, src: Path, out: Path, instruction: str, match: Path | None = None) -> Path:
    """원본 장면 이미지 편집 (상품·구도 그대로) → out. 이미지 1장 크레딧.
    match = 같은 샷의 (편집된) 시작 이미지 — 주면 배경·소품·조명·손을 그 이미지와 똑같이 맞춤 (끝 장면용)."""
    import httpx

    from app.production.project_settings import get_aspect_ratio
    from app.production.service import _run_higgsfield_generate

    text = (instruction or "").strip()[:1200]
    prompt = EDIT_WRAPPER.format(instruction=text or "(no extra edits)") + (MATCH_WRAPPER if match is not None else "")
    url = _run_higgsfield_generate(job_type="nano_banana_pro", prompt=prompt, aspect_ratio=get_aspect_ratio(project_dir),
                                   reference_images=[src, match] if match is not None else [src], resolution="1k")
    resp = httpx.get(url, timeout=90.0, follow_redirects=True)
    if resp.status_code != 200 or len(resp.content) < 1000:
        raise RuntimeError(f"이미지 다운로드 실패 (HTTP {resp.status_code})")
    out.write_bytes(resp.content)
    return out


def edit_frame(project_dir: Path, scene_id: int, instruction: str) -> Path:
    """고른 원본 장면을 이미지 편집 → scene_XX_frame_edit.png (후보). 이미지 1장 크레딧."""
    src = source_frame(project_dir, scene_id)
    if src is None:
        raise ValueError("이 씬에는 원본 장면이 없어요")
    return edit_image(project_dir, src, _scenes_dir(project_dir) / f"scene_{scene_id:02d}_frame_edit.png", instruction)


def use_frame_edit(project_dir: Path, scene_id: int) -> Path:
    """편집 결과를 이 씬의 시작 이미지로. 예전 시작 이미지로 만든 영상·미리보기는 지움."""
    d = _scenes_dir(project_dir)
    cand = d / f"scene_{scene_id:02d}_frame_edit.png"
    if not cand.exists():
        raise ValueError("편집 결과가 없어요 — 먼저 ✂️ 원본 프레임 편집을 눌러 주세요")
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(cand), "-frames:v", "1", str(d / f"scene_{scene_id:02d}_start.png")],
                         capture_output=True)
    if res.returncode != 0:
        raise ValueError("이미지를 읽지 못했어요")
    for suffix in ("video.mp4", "final.png", "preview.mp4", "preview.json"):
        (d / f"scene_{scene_id:02d}_{suffix}").unlink(missing_ok=True)
    return d / f"scene_{scene_id:02d}_start.png"


def discard_frame_edit(project_dir: Path, scene_id: int) -> None:
    (_scenes_dir(project_dir) / f"scene_{scene_id:02d}_frame_edit.png").unlink(missing_ok=True)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
