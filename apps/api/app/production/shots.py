"""🎞️ 씬 안의 '샷' — 원본 한 컷 안에 상품·동작이 여러 개 빠르게 지나갈 때.

씬 개수는 그대로(씬 1은 씬 1). 씬 안에서만 샷 1·2·3 으로 나눠 샷마다 장면 고르기 → ✂️ 편집 → 시작 이미지 → 클립.
샷 클립이 다 생기면 순서대로 이어 붙여 그 씬의 영상(scene_XX_video.mp4) 하나로 만듦 → 나레이션·자막·합치기는 지금 그대로.
샷 길이 = 원본에서 나눈 시간 비율 × 씬 길이(나레이션 + 여백).

저장: video_scenes.json 의 씬마다 "shots": [{t0, t1, frame, prompt, motion_ko}]  (t = 원본 컷 조각 안의 초)
파일: scenes/scene_XX_shot{k}_start.png · _shot{k}_edit.png · _shot{k}_video.mp4   (k = 1 …)
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

MAX_SHOTS = 6
SHOT_FILES = ("start.png", "edit.png", "video.mp4", "end.png", "endsrc.jpg", "endedit.png")  # endsrc = 원본에서 캡쳐한 끝 장면(편집 전)
SHOT_MODEL = "kling_o3_flf"  # 시작 + 끝 장면을 받는 모델 (샷 클립 기본)
# 흔들림 방지: 제품·그릇·손 모양 그대로, 새 물건·모양 변형 금지
STABLE_SUFFIX = ("Keep the product, containers and hands exactly the same shape and size as in the images; do not add new objects; "
                 "no morphing or melting; smooth, natural, physically plausible motion; no on-screen text.")
MIN_SHOT_SECONDS = 0.4


def shot_asset_suffixes() -> tuple[str, ...]:
    """씬 번호가 바뀔 때 같이 옮길 샷 파일 이름 (structured_scenes._SCENE_ASSET_SUFFIXES 에 더함)."""
    return tuple(f"shot{k}_{f}" for k in range(1, MAX_SHOTS + 1) for f in SHOT_FILES)


def _svc():
    from app.production import service as svc

    return svc


def _scenes_dir(project_dir: Path) -> Path:
    return project_dir / _svc().SCENES_DIR_NAME


def _read(project_dir: Path) -> list[dict]:
    f = project_dir / _svc().VIDEO_SCENES_FILENAME
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def _write(project_dir: Path, scenes: list[dict]) -> None:
    (project_dir / _svc().VIDEO_SCENES_FILENAME).write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")


def _scene(scenes: list[dict], scene_id: int) -> dict:
    sc = next((s for s in scenes if int(s.get("scene_id", 0)) == scene_id), None)
    if sc is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없어요")
    return sc


def shot_file(project_dir: Path, scene_id: int, k: int, kind: str) -> Path:
    return _scenes_dir(project_dir) / f"scene_{scene_id:02d}_shot{k}_{kind}"


def _duration(path: Path) -> float:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def clip_seconds(project_dir: Path, scene_id: int) -> float:
    clip = _scenes_dir(project_dir) / f"scene_{scene_id:02d}_guide.mp4"
    return _duration(clip) if clip.exists() else 0.0


def _nearest_sample(project_dir: Path, scene_id: int, t: float) -> str | None:
    from app.production.frame_edit import sample_frames

    items = sample_frames(project_dir, scene_id)
    if not items:
        return None
    return min(items, key=lambda it: abs(float(it["t"]) - t))["name"]


def _move_shot_files(project_dir: Path, scene_id: int, src_k: int, dst_k: int) -> None:
    for kind in SHOT_FILES:
        a = shot_file(project_dir, scene_id, src_k, kind)
        b = shot_file(project_dir, scene_id, dst_k, kind)
        b.unlink(missing_ok=True)
        if a.exists():
            a.rename(b)


def _delete_shot_files(project_dir: Path, scene_id: int, k: int) -> None:
    for kind in SHOT_FILES:
        shot_file(project_dir, scene_id, k, kind).unlink(missing_ok=True)


def split(project_dir: Path, scene_id: int, t: float) -> list[dict]:
    """원본 컷의 t초에서 샷을 나눔 (처음이면 샷 1개 → 2개)."""
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    dur = clip_seconds(project_dir, scene_id)
    if dur <= 0:
        raise ValueError("원본 컷 영상이 없어서 샷을 나눌 수 없어요")
    shots = list(sc.get("shots") or [{"t0": 0.0, "t1": round(dur, 2), "frame": _nearest_sample(project_dir, scene_id, 0.0), "prompt": ""}])
    if len(shots) >= MAX_SHOTS:
        raise ValueError(f"샷은 씬 하나에 {MAX_SHOTS}개까지예요")
    t = round(float(t), 2)
    i = next((i for i, s in enumerate(shots) if s["t0"] + MIN_SHOT_SECONDS <= t <= s["t1"] - MIN_SHOT_SECONDS), None)
    if i is None:
        raise ValueError("그 위치에서는 나눌 수 없어요 (샷 경계와 너무 가깝거나 이미 나뉨)")
    # 뒤 샷 파일들을 한 칸씩 뒤로 (i+1 번째부터)
    for k in range(len(shots), i + 1, -1):
        _move_shot_files(project_dir, scene_id, k, k + 1)
    left = dict(shots[i], t1=t)
    right = {"t0": t, "t1": shots[i]["t1"], "frame": _nearest_sample(project_dir, scene_id, t), "prompt": ""}
    shots[i:i + 1] = [left, right]
    sc["shots"] = shots
    _write(project_dir, scenes)
    return shots


def merge_next(project_dir: Path, scene_id: int, k: int) -> list[dict]:
    """샷 k 와 k+1 을 합침 (k 의 장면·이미지·클립을 남김). 1개만 남으면 샷 나누기 해제."""
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    shots = list(sc.get("shots") or [])
    if not (1 <= k < len(shots)):
        raise ValueError("합칠 샷이 없어요")
    shots[k - 1] = dict(shots[k - 1], t1=shots[k]["t1"])
    _delete_shot_files(project_dir, scene_id, k + 1)
    for j in range(k + 2, len(shots) + 1):
        _move_shot_files(project_dir, scene_id, j, j - 1)
    del shots[k]
    if len(shots) <= 1:
        _delete_shot_files(project_dir, scene_id, 1)
        sc.pop("shots", None)
        shots = []
    else:
        sc["shots"] = shots
    _write(project_dir, scenes)
    return shots


def clear(project_dir: Path, scene_id: int) -> None:
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    for k in range(1, MAX_SHOTS + 1):
        _delete_shot_files(project_dir, scene_id, k)
    sc.pop("shots", None)
    _write(project_dir, scenes)


def selected_names(scene: dict) -> list[str]:
    """지금 고른 1초 샘플들 (샷이 있으면 샷 시작 장면들, 없으면 구도 참고로 고른 장면 1개)."""
    shots = scene.get("shots") or []
    if shots:
        return [s["frame"] for s in shots if s.get("frame")]
    return [scene["guide_sel"]] if scene.get("guide_sel") else []


def set_from_samples(project_dir: Path, scene_id: int, names: list[str]) -> list[dict]:
    """고른 1초 샘플 = 샷. 시간 순으로 샷 1·2·3 … (샷 k 구간 = 고른 시점 ~ 다음 고른 시점, 마지막은 컷 끝까지).
    이미 만든 샷(같은 장면)의 편집·시작 이미지·클립은 새 번호로 옮겨 그대로 씀. 1장 이하면 샷 없이 '구도 참고'만."""
    from app.production.frame_edit import pick_frame, sample_frames

    items = {it["name"]: float(it["t"]) for it in sample_frames(project_dir, scene_id)}
    picked = sorted({Path(n).name for n in names if Path(n).name in items}, key=lambda n: items[n])[:MAX_SHOTS]
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    old = sc.get("shots") or []
    old_by_frame = {s.get("frame"): (i + 1, s) for i, s in enumerate(old)}
    # 예전 샷 파일을 임시 이름으로 빼 두고 새 번호로 다시 배치
    d = _scenes_dir(project_dir)
    for i in range(1, len(old) + 1):
        for kind in SHOT_FILES:
            f = shot_file(project_dir, scene_id, i, kind)
            if f.exists():
                f.rename(d / f"_tmp_scene_{scene_id:02d}_old{i}_{kind}")
    end = clip_seconds(project_dir, scene_id)
    shots: list[dict] = []
    if len(picked) >= 2:
        for k, name in enumerate(picked, start=1):
            t0 = items[name]
            t1 = items[picked[k]] if k < len(picked) else max(end, t0 + 0.1)
            prev = old_by_frame.get(name)
            row = {"t0": round(t0, 2), "t1": round(t1, 2), "frame": name, "prompt": "", **({k2: v for k2, v in prev[1].items() if k2 not in ("t0", "t1")} if prev else {})}
            shots.append(row)
            if prev:
                for kind in SHOT_FILES:
                    f = d / f"_tmp_scene_{scene_id:02d}_old{prev[0]}_{kind}"
                    if f.exists():
                        f.rename(shot_file(project_dir, scene_id, k, kind))
    clip = d / f"scene_{scene_id:02d}_guide.mp4"
    for k, row in enumerate(shots[:-1], start=1):  # 🔗 이어짐 / ✂️ 컷 — 안 정했으면 원본에서 장면이 바뀌는지 보고 자동
        if row.get("link") not in ("next", "cut"):
            row["link"] = "cut" if _has_cut(clip, float(row["t0"]), float(row["t1"])) else "next"
    for k, row in enumerate(shots, start=1):  # 순서가 바뀌어 끝 지점이 구간 밖이면 끝 지정 해제
        e = row.get("end_t")
        if e is not None and not (float(row["t0"]) + MIN_SHOT - 0.001 <= float(e) <= float(row["t1"]) - (0.01 if k < len(shots) else -0.01)):
            row.pop("end_t", None)
            for kind in ("end.png", "endsrc.jpg", "endedit.png"):
                shot_file(project_dir, scene_id, k, kind).unlink(missing_ok=True)
    for f in d.glob(f"_tmp_scene_{scene_id:02d}_old*"):
        f.unlink(missing_ok=True)
    if shots:
        sc["shots"] = shots
    else:
        sc.pop("shots", None)
    sc["guide_sel"] = picked[0] if picked else None
    _write(project_dir, scenes)
    # 구도 참고 자리 = 첫 번째로 고른 장면 (없으면 원래 대표 장면)
    pick_frame(project_dir, scene_id, picked[0] if picked else None)
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    sc.update({"ref_role": "composition", "ref_source": "guide_sel" if picked else "guide"})
    _write(project_dir, scenes)
    return shots


def _has_cut(clip: Path, a: float, b: float, threshold: float = 0.3) -> bool:
    """원본 컷 a~b초 사이에 화면이 확 바뀌는 순간(장면 전환)이 있는지."""
    if not clip.exists() or b - a < 0.15:
        return False
    res = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{a + 0.04:.3f}", "-t", f"{max(0.05, b - a - 0.04):.3f}", "-i", str(clip),
                          "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    return "pts_time" in res.stderr


def link_of(shots: list[dict], k: int) -> str:
    """샷 k 와 다음 샷의 관계: next(🔗 이어짐 — 끝 = 다음 샷 시작) | cut(✂️ 컷 — 끝은 따로, 없으면 끝 없이) | last"""
    if k >= len(shots):
        return "last"
    row = shots[k - 1]
    if row.get("end_t") is not None:
        return "cut"
    return "cut" if row.get("link") == "cut" else "next"


def set_link(project_dir: Path, scene_id: int, k: int, link: str) -> list[dict]:
    """🔗 이어짐 ↔ ✂️ 컷 바꾸기. 끝 장면이 바뀌므로 이 샷 클립은 지움."""
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    shots = sc.get("shots") or []
    if not (1 <= k < len(shots)):
        raise ValueError("마지막 샷은 다음 샷이 없어요")
    row = shots[k - 1]
    if link == "next":
        row["link"] = "next"
        row.pop("end_t", None)
        for kind in ("end.png", "endsrc.jpg", "endedit.png"):
            shot_file(project_dir, scene_id, k, kind).unlink(missing_ok=True)
    elif link == "cut":
        row["link"] = "cut"
    else:
        raise ValueError("link 는 next 또는 cut")
    row.pop("has_end", None)
    shot_file(project_dir, scene_id, k, "video.mp4").unlink(missing_ok=True)
    _write(project_dir, scenes)
    return shots


def shot_end(row: dict) -> float:
    """샷이 실제로 끝나는 원본 시점 (📸 끝을 따로 정했으면 그 시점, 아니면 다음 샷 시작 = t1)."""
    e = row.get("end_t")
    return float(e) if e is not None else float(row["t1"])


def _grab(clip: Path, t: float, out: Path) -> bool:
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(clip), "-frames:v", "1", "-q:v", "2",
                          "-vf", "scale='min(720,iw)':-2", str(out)], capture_output=True)
    return res.returncode == 0 and out.exists() and out.stat().st_size > 0


def capture_frame(project_dir: Path, scene_id: int, t: float) -> dict:
    """📸 원본 컷 영상의 t초(0.01초 단위) 장면을 캡쳐해 1초 샘플 줄에 끼워 넣음 → 샷 시작으로 쓸 수 있음."""
    from app.production.frame_edit import SAMPLE_PREFIX, sample_frames

    d = _scenes_dir(project_dir)
    clip = d / f"scene_{scene_id:02d}_guide.mp4"
    if not clip.exists():
        raise ValueError("원본 컷 영상이 없어요")
    items = sample_frames(project_dir, scene_id)
    dur = clip_seconds(project_dir, scene_id)
    t = round(min(max(0.0, float(t)), max(0.0, dur - 0.04)), 2)
    same = next((it for it in items if abs(float(it["t"]) - t) < 0.01), None)
    if same:
        return same
    name = f"scene_{scene_id:02d}_{SAMPLE_PREFIX}_c{int(round(t * 100)):05d}.jpg"
    if not _grab(clip, t, d / name):
        raise ValueError(f"{t:.2f}초 장면을 뽑지 못했어요")
    meta_f = d / f"scene_{scene_id:02d}_{SAMPLE_PREFIX}.json"
    meta = json.loads(meta_f.read_text(encoding="utf-8"))
    meta["items"] = sorted([*(meta.get("items") or []), {"name": name, "t": t, "custom": True}], key=lambda it: float(it["t"]))
    meta_f.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return {"name": name, "t": t, "custom": True}


MIN_SHOT = 0.1  # 샷 최소 길이 (화면에서도 같은 기준) — 0.5초보다 짧으면 화면에서 경고
MOTION_FRAMES = 5


def motion_frames(project_dir: Path, scene_id: int, k: int) -> list[dict]:
    """🎞 동작 줄: 샷 k 의 시작~끝 사이를 고르게 캡쳐 (보기용, 캐시). [{t, name}]"""
    sc = _scene(_read(project_dir), scene_id)
    shots = sc.get("shots") or []
    if not (1 <= k <= len(shots)):
        raise ValueError("샷을 찾을 수 없어요")
    d = _scenes_dir(project_dir)
    clip = d / f"scene_{scene_id:02d}_guide.mp4"
    if not clip.exists():
        return []
    row = shots[k - 1]
    a, b = float(row["t0"]), min(shot_end(row), max(float(row["t0"]), clip_seconds(project_dir, scene_id) - 0.04))
    key = f"{a:.2f}-{b:.2f}-{clip.stat().st_size}-{int(clip.stat().st_mtime)}"
    meta_f = d / f"scene_{scene_id:02d}_shot{k}_motion.json"
    try:
        meta = json.loads(meta_f.read_text(encoding="utf-8")) if meta_f.exists() else {}
    except ValueError:
        meta = {}
    items = meta.get("items") or []
    if meta.get("key") == key and items and all((d / it["name"]).exists() for it in items):
        return items
    n = MOTION_FRAMES if b - a >= 0.4 else 3
    times = [round(a + (b - a) * i / (n - 1), 2) for i in range(n)] if b > a else [a]
    items = []
    for i, t in enumerate(times):
        name = f"scene_{scene_id:02d}_shot{k}_m{i}.jpg"
        if _grab(clip, t, d / name):
            items.append({"t": t, "name": name})
    meta_f.write_text(json.dumps({"key": key, "items": items}, ensure_ascii=False), encoding="utf-8")
    return items


def densify(project_dir: Path, scene_id: int, step: float) -> list[dict]:
    """🔍 더 촘촘히: 원본 컷을 step 초(0.5 · 0.25) 간격으로 더 캡쳐해 샘플 줄에 끼워 넣음 (이미 있는 시각은 건너뜀, 최대 60장)."""
    step = 0.25 if step <= 0.25 else 0.5
    dur = clip_seconds(project_dir, scene_id)
    if dur <= 0:
        raise ValueError("원본 컷 영상이 없어요")
    n, t = 0, 0.0
    while t < dur - 0.05 and n < 60:
        capture_frame(project_dir, scene_id, round(t, 2))
        t += step
        n += 1
    from app.production.frame_edit import sample_frames

    return sample_frames(project_dir, scene_id)


def capture_start(project_dir: Path, scene_id: int, t: float, k: int | None = None) -> list[dict]:
    """📸 t초 장면을 샷 k 의 시작으로 (k 없으면 새 샷으로 추가). 시작이 바뀐 샷의 편집·클립은 새로 만들어야 함."""
    it = capture_frame(project_dir, scene_id, t)
    sc = _scene(_read(project_dir), scene_id)
    names = selected_names(sc)
    shots = sc.get("shots") or []
    if k and shots:
        if not (1 <= k <= len(shots)):
            raise ValueError("샷을 찾을 수 없어요")
        names[k - 1] = it["name"]
    elif it["name"] not in names:
        if len(names) >= MAX_SHOTS:
            raise ValueError(f"샷은 씬 하나에 {MAX_SHOTS}개까지예요")
        names.append(it["name"])
    return set_from_samples(project_dir, scene_id, names)


def delete_sample(project_dir: Path, scene_id: int, name: str) -> None:
    """🗑 1초 샘플 · 📸 캡쳐 장면 지우기. 샷·구도 참고로 쓰고 있으면 먼저 빼고 지움 (원본 컷이 바뀌기 전엔 다시 안 생김)."""
    from app.production.frame_edit import SAMPLE_PREFIX, sample_frames

    name = Path(name).name
    if not name.startswith(f"scene_{scene_id:02d}_{SAMPLE_PREFIX}_"):
        raise ValueError("지울 장면을 찾을 수 없어요")
    sample_frames(project_dir, scene_id)
    sc = _scene(_read(project_dir), scene_id)
    cur = selected_names(sc)
    if name in cur:
        set_from_samples(project_dir, scene_id, [n for n in cur if n != name])
    d = _scenes_dir(project_dir)
    meta_f = d / f"scene_{scene_id:02d}_{SAMPLE_PREFIX}.json"
    meta = json.loads(meta_f.read_text(encoding="utf-8"))
    meta["items"] = [it for it in meta.get("items") or [] if it.get("name") != name]
    meta_f.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (d / name).unlink(missing_ok=True)


def set_shot_end(project_dir: Path, scene_id: int, k: int, t: float | None) -> list[dict]:
    """📸 t초 장면을 샷 k 의 '끝'으로 (다음 샷 시작과 다르게). t=None 이면 끝 지정 해제(다음 샷 시작 이미지로 이어짐).
    끝 장면은 원본 그대로 캡쳐해 두고, ✂️ 끝 장면 만들기로 시작 이미지와 같은 지시(글씨 지우고 배경만)로 편집해 씀."""
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    shots = sc.get("shots") or []
    if not (1 <= k <= len(shots)):
        raise ValueError("샷을 찾을 수 없어요")
    row = shots[k - 1]
    for kind in ("end.png", "endsrc.jpg", "endedit.png", "video.mp4"):
        shot_file(project_dir, scene_id, k, kind).unlink(missing_ok=True)
    row.pop("has_end", None)
    if t is None:  # 끝 지정 해제 — ✂️ 컷이면 '끝 없이', 🔗 이어짐이면 다음 샷 시작
        row.pop("end_t", None)
        _write(project_dir, scenes)
        return shots
    t = round(float(t), 2)
    t0, limit = float(row["t0"]), float(row["t1"])
    if t < t0 + MIN_SHOT - 0.001:
        raise ValueError(f"끝은 샷 {k} 시작({t0:.2f}초)보다 {MIN_SHOT}초 이상 뒤여야 해요")
    if k < len(shots) and t > limit + 0.01:
        raise ValueError(f"끝이 샷 {k + 1} 시작({limit:.2f}초)보다 뒤예요 — 샷 {k + 1} 시작을 먼저 뒤로 옮겨 주세요")
    if k < len(shots) and abs(t - limit) <= 0.01:  # 다음 샷 시작과 '같은 장면'일 때만 이어짐 (1.38 vs 1.41 처럼 다른 장면은 끝으로)
        row.pop("end_t", None)  # 다음 샷 시작과 같은 순간 → 그 시작 이미지를 끝으로 (자연스럽게 이어짐)
        row["link"] = "next"
        _write(project_dir, scenes)
        return shots
    clip = _scenes_dir(project_dir) / f"scene_{scene_id:02d}_guide.mp4"
    t = min(t, max(t0, clip_seconds(project_dir, scene_id) - 0.04))
    if not _grab(clip, t, shot_file(project_dir, scene_id, k, "endsrc.jpg")):
        raise ValueError(f"{t:.2f}초 장면을 뽑지 못했어요")
    row["end_t"] = t
    if k < len(shots):
        row["link"] = "cut"
    _write(project_dir, scenes)
    return shots


def toggle_sample(project_dir: Path, scene_id: int, name: str) -> list[dict]:
    """1초 샘플을 누르면 샷으로 넣거나 뺌."""
    sc = _scene(_read(project_dir), scene_id)
    cur = selected_names(sc)
    name = Path(name).name
    nxt = [n for n in cur if n != name] if name in cur else cur + [name]
    return set_from_samples(project_dir, scene_id, nxt)


def shot_edit_default(scene: dict) -> str:
    """샷 편집 기본 지시 — 글씨만 지우고 배경·환경만 바꿈 (동작·제품·구도는 그대로)."""
    bg = str(scene.get("background") or "").strip() or "밝고 깔끔한 한국 가정집"
    return ("화면 위 글씨·자막·스티커·워터마크는 모두 지우세요. 구도·카메라 각도, 제품, 손 모양과 위치, 동작 순간은 원본 그대로 두세요. "
            f"배경과 주변 환경(벽·조리대·소품·조명)만 '{bg}'(으)로 바꾸세요. 새로운 물건이나 동작은 추가하지 마세요.")


TRANSLATE_PROMPT = """아래 한국어 '영상 움직임 설명'을 영상 생성 AI 지시문용 자연스러운 영어로 옮겨 주세요.
뜻을 바꾸거나 덧붙이지 말고, 현재형 문장으로. JSON 하나만: {{"en": "..."}}

{text}"""


def to_english(text: str, settings, vision_factory=None) -> str:
    """한국어 움직임 설명 → 영어 영상 지시 (실패하면 한국어 그대로)."""
    text = (text or "").strip()
    if not text:
        return ""
    try:
        if vision_factory is None:
            from app.shopping.cuts import VisionClient as vision_factory  # noqa: N813
        vc = vision_factory(settings.openai_api_key, settings.openai_analysis_model)
        en = str((vc.analyze_images(TRANSLATE_PROMPT.format(text=text[:800]), []) or {}).get("en") or "").strip()
        return en[:1000] or text
    except Exception as exc:  # noqa: BLE001
        print(f"[shots] 영어 번역 생략 (한국어 그대로 씀): {exc}")
        return text


def set_motion_text(project_dir: Path, scene_id: int, k: int | None, ko: str, settings, vision_factory=None) -> str:
    """✏️ 한국어 움직임 설명을 직접 고침 → 영어 영상 지시로 번역해 넣음 (↺ 원위치 가능)."""
    ko = (ko or "").strip()[:600]
    en = to_english(ko, settings, vision_factory) if ko else ""
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    if k:
        shots = sc.get("shots") or []
        if not (1 <= k <= len(shots)):
            raise ValueError("샷을 찾을 수 없어요")
        row = shots[k - 1]
        row.setdefault("prompt_prev", row.get("prompt", ""))
        row["prompt"] = en
        row["motion_ko"] = ko
    else:
        sc.setdefault("video_prompt_prev", sc.get("video_prompt", ""))
        sc["video_prompt"] = en
        sc["motion_ko"] = ko
    _write(project_dir, scenes)
    return en


def restore_prompt(project_dir: Path, scene_id: int, k: int | None) -> None:
    """↺ 원위치: 🪄 원본 동작으로 채우기 전의 영상 지시로 되돌림."""
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    if k:
        shots = sc.get("shots") or []
        if not (1 <= k <= len(shots)):
            raise ValueError("샷을 찾을 수 없어요")
        row = shots[k - 1]
        row["prompt"] = row.pop("prompt_prev", "") or ""
        row.pop("motion_ko", None)
    else:
        if "video_prompt_prev" in sc:
            sc["video_prompt"] = sc.pop("video_prompt_prev") or ""
        sc.pop("motion_ko", None)
    _write(project_dir, scenes)


def update_shot(project_dir: Path, scene_id: int, k: int, frame: str | None = None, prompt: str | None = None) -> None:
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    shots = sc.get("shots") or []
    if not (1 <= k <= len(shots)):
        raise ValueError("샷을 찾을 수 없어요")
    if frame is not None:
        name = Path(frame).name
        if not (_scenes_dir(project_dir) / name).exists():
            raise ValueError("고른 장면을 찾을 수 없어요")
        shots[k - 1]["frame"] = name
    if prompt is not None:
        shots[k - 1]["prompt"] = prompt.strip()[:1500]
        shots[k - 1].pop("motion_ko", None) if not prompt.strip() else None
    _write(project_dir, scenes)


def shot_source(project_dir: Path, scene_id: int, k: int) -> Path:
    sc = _scene(_read(project_dir), scene_id)
    shots = sc.get("shots") or []
    if not (1 <= k <= len(shots)):
        raise ValueError("샷을 찾을 수 없어요")
    d = _scenes_dir(project_dir)
    name = shots[k - 1].get("frame")
    if name and (d / name).exists():
        return d / name
    name = _nearest_sample(project_dir, scene_id, float(shots[k - 1]["t0"]))
    if name and (d / name).exists():
        return d / name
    g = d / f"scene_{scene_id:02d}_guide.jpg"
    if g.exists():
        return g
    raise ValueError("이 샷에 쓸 원본 장면이 없어요")


def edit_shot(project_dir: Path, scene_id: int, k: int, instruction: str) -> Path:
    from app.production.frame_edit import edit_image

    return edit_image(project_dir, shot_source(project_dir, scene_id, k), shot_file(project_dir, scene_id, k, "edit.png"), instruction)


def use_edit(project_dir: Path, scene_id: int, k: int) -> Path:
    cand = shot_file(project_dir, scene_id, k, "edit.png")
    if not cand.exists():
        raise ValueError("편집 결과가 없어요 — 먼저 ✂️ 편집을 눌러 주세요")
    out = shot_file(project_dir, scene_id, k, "start.png")
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(cand), "-frames:v", "1", str(out)], capture_output=True)
    if res.returncode != 0:
        raise ValueError("이미지를 읽지 못했어요")
    shot_file(project_dir, scene_id, k, "video.mp4").unlink(missing_ok=True)  # 예전 시작 이미지로 만든 클립
    if k > 1:  # 🔗 앞 샷의 끝 = 이 샷 시작 → 앞 샷 클립도 새로
        shots = (_scene(_read(project_dir), scene_id).get("shots") or [])
        if link_of(shots, k - 1) == "next" and shots[k - 2].get("has_end"):  # 끝 프레임으로 이 이미지를 썼던 클립만
            shot_file(project_dir, scene_id, k - 1, "video.mp4").unlink(missing_ok=True)
    return out


def allotted_seconds(scene: dict) -> list[float]:
    """샷 길이 = 원본에서 나눈 시간 비율 × 씬 길이 (나레이션 + 여백)."""
    shots = scene.get("shots") or []
    if not shots:
        return []
    total = float(scene.get("target_duration") or 0) or sum(shot_end(s) - float(s["t0"]) for s in shots)
    weights = [max(0.1, shot_end(s) - float(s["t0"])) for s in shots]
    w = sum(weights)
    return [round(total * x / w, 3) for x in weights]


def end_frame_for(project_dir: Path, scene_id: int, k: int, n: int, row: dict | None = None) -> Path | None:
    """샷 k 의 끝 장면: 📸 끝을 따로 정했으면 그 장면을 편집한 이미지, 아니면 다음 샷의 시작 이미지,
    마지막 샷이면 원본 끝 장면을 편집한 이미지 (없으면 None)."""
    own = k >= n or (row is not None and (row.get("end_t") is not None or row.get("link") == "cut"))
    f = shot_file(project_dir, scene_id, k, "end.png") if own else shot_file(project_dir, scene_id, k + 1, "start.png")
    return f if f.exists() else None


def make_end_frame(project_dir: Path, scene_id: int, k: int, instruction: str) -> Path:
    """샷 끝 장면 편집 (✂️ 컷 · 마지막 샷): 원본 끝 장면을 '이 샷 시작 이미지에 맞춰' 편집 → shot{k}_endedit.png (후보).
    시작 이미지가 있으면 같이 보여줘서 배경·소품·조명·손을 똑같이 맞춤 (클립 중간에 배경이 바뀌지 않게).
    ▶ 끝 이미지로 보내기(use_end_edit)를 눌러야 클립의 끝 프레임이 됨."""
    from app.production.frame_edit import edit_image

    sc = _scene(_read(project_dir), scene_id)
    shots = sc.get("shots") or []
    if not (1 <= k <= len(shots)):
        raise ValueError("샷을 찾을 수 없어요")
    clip = _scenes_dir(project_dir) / f"scene_{scene_id:02d}_guide.mp4"
    if not clip.exists():
        raise ValueError("원본 컷 영상이 없어요")
    row = shots[k - 1]
    if k < len(shots) and row.get("end_t") is None:
        if link_of(shots, k) == "next":
            raise ValueError(f"🔗 이어짐이라 샷 {k}의 끝 장면은 샷 {k + 1}의 시작 이미지예요 — 따로 하려면 ✂️ 컷으로 바꾸고 끝 장면을 골라 주세요")
        raise ValueError("끝 장면을 먼저 골라 주세요 (샘플을 누르거나 📸 정확히 찍기)")
    src = shot_file(project_dir, scene_id, k, "endsrc.jpg")
    if row.get("end_t") is None or not src.exists():
        t = float(row["end_t"]) if row.get("end_t") is not None else max(float(row["t0"]), float(row["t1"]) - 0.08)
        if not _grab(clip, t, src):
            raise ValueError("원본 끝 장면을 뽑지 못했어요")
    start = shot_file(project_dir, scene_id, k, "start.png")
    return edit_image(project_dir, src, shot_file(project_dir, scene_id, k, "endedit.png"), instruction,
                      match=start if start.exists() else None)


def use_end_edit(project_dir: Path, scene_id: int, k: int) -> Path:
    """끝 장면 편집 결과 → 이 샷 클립의 끝 프레임 (shot{k}_end.png). 예전 클립은 지움."""
    cand = shot_file(project_dir, scene_id, k, "endedit.png")
    if not cand.exists():
        raise ValueError("끝 장면 편집 결과가 없어요 — 먼저 ✂️ 끝 장면 편집을 눌러 주세요")
    out = shot_file(project_dir, scene_id, k, "end.png")
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(cand), "-frames:v", "1", str(out)], capture_output=True)
    if res.returncode != 0:
        raise ValueError("이미지를 읽지 못했어요")
    shot_file(project_dir, scene_id, k, "video.mp4").unlink(missing_ok=True)
    return out


def generate_shot_video(project_dir: Path, scene_id: int, k: int, model_name: str = SHOT_MODEL) -> Path:
    """샷 클립: 시작 이미지 → 끝 장면(다음 샷 시작 / 마지막은 원본 끝 장면 편집)을 Kling 이 이어 줌.
    Kling 최소 3초로 만들고, 이어 붙일 때 샷 길이에 맞게 빠르게 재생 (끝 장면까지 다 보이게)."""
    import httpx

    from app.core.paths import find_repo_root
    from app.production.project_settings import get_aspect_ratio, read_production_settings, video_extra_prompt, with_global_prompt

    svc = _svc()
    model_name = svc.MODEL_ALIAS_MAP.get(model_name, model_name) or "grok_video_v15_lite"
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    shots = sc.get("shots") or []
    if not (1 <= k <= len(shots)):
        raise ValueError("샷을 찾을 수 없어요")
    start = shot_file(project_dir, scene_id, k, "start.png")
    if not start.exists():
        raise ValueError(f"샷 {k}의 시작 이미지가 없어요 — ✂️ 편집 후 ✅ 시작 이미지로 쓰기를 먼저 해 주세요")
    secs = allotted_seconds(sc)[k - 1]
    prompt = (shots[k - 1].get("prompt") or sc.get("video_prompt") or "subtle natural hand motion, steady camera").strip()
    end = end_frame_for(project_dir, scene_id, k, len(shots), shots[k - 1])
    supports_end = any(x in model_name for x in ("kling", "seedance", "minimax"))
    if end is not None and supports_end:
        prompt = f"{prompt.rstrip('. ')}. Move naturally from the first frame to the last frame."
    else:
        end = None
    prompt = with_global_prompt(f"{prompt.rstrip('. ')}. {STABLE_SUFFIX}", video_extra_prompt(read_production_settings(project_dir)))
    exact = svc.exact_clip_seconds(model_name, secs)
    duration = exact if exact is not None else max(1, math.ceil(secs - 0.05))
    out = shot_file(project_dir, scene_id, k, "video.mp4")
    had = out.exists()
    url = svc._run_higgsfield_generate(job_type=model_name, prompt=prompt, start_image=start, end_image=end,
                                       aspect_ratio=get_aspect_ratio(project_dir), duration=duration, timeout_minutes=20,
                                       exact_duration=exact is not None)
    resp = httpx.get(url, timeout=120.0)
    if resp.status_code != 200:
        raise RuntimeError(f"샷 클립 다운로드 실패 ({resp.status_code})")
    out.write_bytes(resp.content)
    scenes = _read(project_dir)
    row = (_scene(scenes, scene_id).get("shots") or [])[k - 1]
    row["has_end"] = end is not None  # 끝 장면이 있으면 이어 붙일 때 빠르게 재생해서 끝까지 보여 줌
    row["model"] = model_name
    _write(project_dir, scenes)
    try:
        from app.production.pricing import record_usage

        record_usage(project_dir, find_repo_root(), scene_id, model_name, duration, kind="regenerate" if had else "generate")
    except Exception as exc:  # noqa: BLE001
        print(f"[Credit usage] 기록 생략: {exc}")
    return out  # 🔗 샷 합치기는 사용자가 다 확인한 뒤 버튼으로


def stitch(project_dir: Path, scene_id: int) -> Path:
    """샷 클립들을 순서대로 이어 그 씬의 영상(scene_XX_video.mp4)으로. 샷마다 배정 길이에 맞춰 자르거나 천천히 늘림."""
    from app.production.project_settings import get_frame_size

    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    shots = sc.get("shots") or []
    if not shots:
        raise ValueError("샷이 없어요")
    clips = [shot_file(project_dir, scene_id, k, "video.mp4") for k in range(1, len(shots) + 1)]
    missing = [k for k, c in enumerate(clips, start=1) if not c.exists()]
    if missing:
        raise ValueError(f"샷 {', '.join(map(str, missing))}의 클립이 아직 없어요")
    secs = allotted_seconds(sc)
    w, h = get_frame_size(project_dir)
    args: list[str] = ["ffmpeg", "-y", "-v", "error"]
    parts = []
    for i, (c, s) in enumerate(zip(clips, secs)):
        args += ["-i", str(c)]
        cd = _duration(c) or s
        if shots[i].get("has_end"):
            pts = s / cd if cd > 0.1 else 1.0  # 시작→끝 장면 클립: 샷 길이에 맞게 빠르게/느리게 (끝 장면까지 다 보이게)
        else:
            pts = max(1.0, s / cd) if cd > 0.1 else 1.0  # 짧으면 천천히, 길면 뒤를 자름 (빠르게 돌리지 않음)
        parts.append(f"[{i}:v]setpts={pts:.4f}*(PTS-STARTPTS),scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
                     f"fps=24,format=yuv420p,trim=duration={s:.3f},setpts=PTS-STARTPTS[v{i}]")
    filt = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(clips))) + f"concat=n={len(clips)}:v=1:a=0[out]"
    d = _scenes_dir(project_dir)
    video = d / f"scene_{scene_id:02d}_video.mp4"
    tmp = d / f"scene_{scene_id:02d}_video_stitch.tmp.mp4"
    res = subprocess.run(args + ["-filter_complex", filt, "-map", "[out]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                                 "-movflags", "+faststart", str(tmp)], capture_output=True, text=True)
    if res.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"샷 이어 붙이기 실패: {res.stderr[-300:]}")
    tmp.replace(video)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.1", "-i", str(video), "-update", "1", "-q:v", "1",
                    str(d / f"scene_{scene_id:02d}_final.png")], capture_output=True)
    for suffix in ("preview.mp4", "preview.json"):
        (d / f"scene_{scene_id:02d}_{suffix}").unlink(missing_ok=True)
    try:
        from app.production.structured_scenes import build_scene_preview

        build_scene_preview(project_dir, scene_id)
    except Exception as exc:  # noqa: BLE001 — 미리보기는 씬 카드에서 다시 합칠 수 있음
        print(f"[shots] 씬 미리보기 생략: {exc}")
    return video


MOTION_PROMPT = """아래 사진들은 쇼핑 쇼츠 영상의 한 구간({t0:.1f}~{t1:.1f}초)을 시간 순서대로 찍은 것입니다.
이 구간에서 '손·사람·제품·카메라가 어떻게 움직이는지'를 시간 순서대로 적어 주세요. 브랜드·글자·자막 내용은 적지 마세요.
- motion_ko: 한국어 1~3문장 (예: "손이 생수병을 들어 거꾸로 기계에 꽂는다. 손가락으로 버튼을 누르자 컵에 물이 나온다. 카메라는 정면 고정.")
- motion_en: 같은 내용을 영상 AI 지시문용 영어 1~3문장 (present tense, 'camera ...' 포함)
JSON 하나만: {{"motion_ko": "...", "motion_en": "..."}}"""


def _frames_between(project_dir: Path, scene_id: int, t0: float, t1: float, n: int = 3) -> list[bytes]:
    clip = _scenes_dir(project_dir) / f"scene_{scene_id:02d}_guide.mp4"
    if not clip.exists():
        return []
    out = []
    for i in range(n):
        t = t0 + (t1 - t0) * (i / max(1, n - 1)) if n > 1 else t0
        t = min(max(0.0, t), max(0.0, t1 - 0.05))
        res = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(clip), "-frames:v", "1", "-vf", "scale=480:-2",
                              "-f", "image2", "-c:v", "mjpeg", "-"], capture_output=True)
        if res.returncode == 0 and res.stdout:
            out.append(res.stdout)
    return out


def describe_motion(project_dir: Path, scene_id: int, k: int | None, settings, vision_factory=None) -> dict:
    """🪄 원본 동작을 시간 순서로 받아 적어 영상 지시문 기본값으로. k 가 없으면 씬 전체(샷 안 나눈 씬)."""
    scenes = _read(project_dir)
    sc = _scene(scenes, scene_id)
    shots = sc.get("shots") or []
    if k:
        if not (1 <= k <= len(shots)):
            raise ValueError("샷을 찾을 수 없어요")
        t0, t1 = float(shots[k - 1]["t0"]), shot_end(shots[k - 1])
    else:
        t0, t1 = 0.0, clip_seconds(project_dir, scene_id)
    if t1 <= t0:
        raise ValueError("원본 컷 영상이 없어요")
    frames = _frames_between(project_dir, scene_id, t0, t1, n=4 if t1 - t0 > 2 else 3)
    if not frames:
        raise ValueError("원본 장면을 뽑지 못했어요")
    if vision_factory is None:
        from app.shopping.cuts import VisionClient as vision_factory  # noqa: N813
    vc = vision_factory(settings.openai_api_key, settings.openai_analysis_model)
    prompt = MOTION_PROMPT.format(t0=t0, t1=t1)
    if k:  # 샷은 1~2초로 짧음 — 동작이 많으면 영상이 망가짐
        prompt += ("\n\n⚠️ 이 구간은 샷 하나(아주 짧음)입니다. 이 구간 안에서 실제로 일어나는 '핵심 동작 1개'만, "
                   "motion_ko 는 한 문장(카메라 포함 2문장 이내), motion_en 도 같은 길이로. 다음 구간의 동작은 적지 마세요.")
    data = vc.analyze_images(prompt, frames)
    ko = str((data or {}).get("motion_ko") or "").strip()[:600]
    en = str((data or {}).get("motion_en") or "").strip()[:800]
    if not en and not ko:
        raise ValueError("동작을 받아 적지 못했어요")
    if k:
        if "prompt_prev" not in shots[k - 1]:
            shots[k - 1]["prompt_prev"] = shots[k - 1].get("prompt", "")  # ↺ 원위치용
        shots[k - 1]["prompt"] = en or ko
        shots[k - 1]["motion_ko"] = ko
    else:
        if "video_prompt_prev" not in sc:
            sc["video_prompt_prev"] = sc.get("video_prompt", "")
        sc["video_prompt"] = en or ko
        sc["motion_ko"] = ko
    _write(project_dir, scenes)
    return {"motion_ko": ko, "motion_en": en}
