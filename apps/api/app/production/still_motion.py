"""🖼️ 이미지로 움직이기 (무료) — 시작 이미지 한 장을 ffmpeg 로 천천히 움직여 씬 영상으로 (켄 번즈 효과).

AI 생성이 아니라 크레딧 0 · 몇 초면 끝. 사람·물체가 움직이지는 않고 카메라만 움직이는 느낌.

파일
  scene_XX_motion.mp4    이미지 무빙으로 만든 영상 (항상 따로 보관)
  scene_XX_video_ai.mp4  이미지 무빙을 고른 동안 잠깐 비켜 둔 '영상'(AI·원본·템플릿 등)
  scene_XX_video.mp4     지금 합치기에 쓰는 화면 (고른 쪽이 여기 놓임 → 나머지 흐름은 그대로)

scene["video_choice"] = "motion" | "video"   (화면: 🖼️ 이미지 무빙 / 🎬 영상)
scene["motion"] = {"motion": "zoom_in", "strength": "normal", "seconds": 5.2, "image_mtime": …}
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

MOTIONS = {
    "zoom_in": "🔍 천천히 줌 인",
    "zoom_out": "🔭 천천히 줌 아웃",
    "pan_lr": "➡️ 왼쪽→오른쪽",
    "pan_rl": "⬅️ 오른쪽→왼쪽",
    "pan_tb": "⬇️ 위→아래",
    "pan_bt": "⬆️ 아래→위",
    "push": "🎯 다가가기 (줌 인 + 살짝 위로)",
    "crash_zoom": "⚡ 빠른 줌 (처음에 확 다가감)",
    "zoom_pan_lr": "🔍➡️ 확대하며 왼쪽→오른쪽",
    "zoom_pan_rl": "🔍⬅️ 확대하며 오른쪽→왼쪽",
    "shake": "📷 손떨림",
    "still": "⏸️ 정지",
}
STRENGTH = {"weak": 1.10, "normal": 1.25, "strong": 1.55}  # 최대 확대 배율 — 좌우·상하 이동 거리 약 10% / 20% / 35% (2026-12-01 차이 벌림)
AUTO_CYCLE = ("zoom_in", "pan_lr", "zoom_out", "push", "zoom_pan_rl", "pan_tb")
# 확대·축소가 향하는 곳 (가로, 세로 비율)
FOCUS = {"center": (0.5, 0.5), "top": (0.5, 0.15), "bottom": (0.5, 0.85), "left": (0.15, 0.5), "right": (0.85, 0.5)}
FOCUS_MOTIONS = ("zoom_in", "zoom_out", "crash_zoom")  # 일괄: 번갈아 골라 단조롭지 않게
FPS = 30


def _svc():
    from app.production import service

    return service


def _scenes_dir(project_dir: Path) -> Path:
    return project_dir / _svc().SCENES_DIR_NAME


def _files(project_dir: Path, sid: int) -> dict[str, Path]:
    d = _scenes_dir(project_dir)
    return {k: d / f"scene_{sid:02d}_{suffix}" for k, suffix in
            (("start", "start.png"), ("motion", "motion.mp4"), ("video", "video.mp4"), ("video_ai", "video_ai.mp4"),
             ("final", "final.png"), ("preview", "preview.mp4"), ("preview_json", "preview.json"))}


def output_size(aspect: str) -> tuple[int, int]:
    a = str(aspect or "9:16")
    if a in ("16:9", "21:9"):
        return 1920, 1080
    if a in ("1:1",):
        return 1080, 1080
    if a in ("4:3",):
        return 1440, 1080
    if a in ("3:4", "4:5"):
        return 1080, 1440
    return 1080, 1920


def build_filter(motion: str, strength: str, w: int, h: int, frames: int, focus: str = "center") -> str:
    """이미지 → (출력 비율로 채워 자르기, 2배 크게) → zoompan. 부드럽게 시작·끝나도록 코사인 가속."""
    zmax = STRENGTH.get(strength, STRENGTH["normal"])
    n = max(1, frames - 1)
    p = f"(1-cos(PI*on/{n}))/2"  # 0 → 1 (부드럽게)
    fx, fy = FOCUS.get(focus, FOCUS["center"])
    cx, cy = f"(iw-iw/zoom)*{fx}", f"(ih-ih/zoom)*{fy}"
    if motion == "crash_zoom":  # 처음 0.45초에 확 다가가고 그대로 (강조 컷)
        fast = f"(1-pow(1-min(1,on/{max(1, int(FPS * 0.45))}),3))"
        z, x, y = f"1+{zmax - 1 + 0.05:.4f}*{fast}", cx, cy
    elif motion in ("zoom_pan_lr", "zoom_pan_rl"):
        z = f"1+{zmax - 1:.4f}*{p}"
        x = f"(iw-iw/zoom)*{p}" if motion == "zoom_pan_lr" else f"(iw-iw/zoom)*(1-{p})"
        y = "(ih-ih/zoom)/2"
    elif motion == "zoom_in":
        z, x, y = f"1+{zmax - 1:.4f}*{p}", cx, cy
    elif motion == "zoom_out":
        z, x, y = f"{zmax:.4f}-{zmax - 1:.4f}*{p}", cx, cy
    elif motion in ("pan_lr", "pan_rl"):
        z = f"{zmax:.4f}"
        x = f"(iw-iw/zoom)*{p}" if motion == "pan_lr" else f"(iw-iw/zoom)*(1-{p})"
        y = cy
    elif motion in ("pan_tb", "pan_bt"):
        z = f"{zmax:.4f}"
        x = cx
        y = f"(ih-ih/zoom)*{p}" if motion == "pan_tb" else f"(ih-ih/zoom)*(1-{p})"
    elif motion == "push":
        z = f"1+{zmax - 1:.4f}*{p}"
        x = cx
        y = f"(ih/2-ih/zoom/2)*(1-0.45*{p})"  # 다가가며 살짝 위(얼굴·제품 쪽)로
    elif motion == "shake":
        amp = {"weak": 0.004, "normal": 0.008, "strong": 0.014}.get(strength, 0.008)
        z = "1.06"
        x = f"iw/2-(iw/zoom/2)+iw*{amp}*sin(on*0.23)"
        y = f"ih/2-(ih/zoom/2)+ih*{amp}*cos(on*0.17)"
    else:  # still
        z, x, y = "1", "0", "0"
    W, H = w * 2, h * 2
    return (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={FPS},format=yuv420p")


def render(image: Path, out: Path, motion: str, strength: str, seconds: float, aspect: str, focus: str = "center") -> Path:
    if motion not in MOTIONS:
        raise ValueError("움직임을 다시 골라 주세요")
    w, h = output_size(aspect)
    secs = max(1.0, min(30.0, float(seconds or 5.0)))
    frames = int(round(secs * FPS))
    tmp = out.with_name(out.stem + "_tmp.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "1", "-t", "1", "-i", str(image),
           "-f", "lavfi", "-t", f"{secs:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-filter_complex", f"[0:v]{build_filter(motion, strength, w, h, frames, focus)}[v]",
           "-map", "[v]", "-map", "1:a", "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-shortest", "-movflags", "+faststart", str(tmp)]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"이미지 무빙 만들기 실패: {res.stderr[-400:]}")
    shutil.move(str(tmp), str(out))
    return out


def _scene_secs(sc: dict) -> float:
    for k in ("target_duration", "video_duration"):
        try:
            v = float(sc.get(k) or 0)
        except (TypeError, ValueError):
            v = 0
        if v > 0:
            return v
    return 5.0


def _invalidate(f: dict[str, Path]) -> None:
    f["preview"].unlink(missing_ok=True)
    f["preview_json"].unlink(missing_ok=True)


def _place(src: Path, dst: Path) -> None:
    tmp = dst.with_name(dst.stem + "_placing.mp4")
    shutil.copy2(src, tmp)
    shutil.move(str(tmp), str(dst))


def _frame(video: Path, png: Path) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.1", "-i", str(video), "-frames:v", "1", str(png)], capture_output=True)


def choose(project_dir: Path, sid: int, choice: str, scenes: list[dict] | None = None) -> dict:
    """화면 고르기: motion(🖼️ 이미지 무빙) / video(🎬 영상). 다른 쪽 파일은 지우지 않음."""
    from app.production.shots import _read, _scene, _write

    own = scenes is None
    scenes = _read(project_dir) if own else scenes
    sc = _scene(scenes, sid)
    f = _files(project_dir, sid)
    cur = sc.get("video_choice") or ("video" if f["video"].exists() else None)
    if choice == "motion":
        if not f["motion"].exists():
            raise ValueError("이미지 무빙 영상이 아직 없어요 — 🖼️ 이미지로 움직이기를 먼저 눌러 주세요")
        if cur != "motion" and f["video"].exists():
            shutil.move(str(f["video"]), str(f["video_ai"]))  # 지금 영상은 비켜 둠 (지우지 않음)
        _place(f["motion"], f["video"])
    elif choice == "video":
        if cur == "motion" or not f["video"].exists():
            if not f["video_ai"].exists():
                raise ValueError("🎬 영상이 아직 없어요 — 🎬 비디오 생성으로 먼저 만들어 주세요")
            shutil.move(str(f["video_ai"]), str(f["video"]))
    else:
        raise ValueError("화면 선택이 올바르지 않아요")
    sc["video_choice"] = choice
    _frame(f["video"], f["final"])
    _invalidate(f)
    if own:
        _write(project_dir, scenes)
    return sc


def make(project_dir: Path, sid: int, motion: str, strength: str = "normal", use: bool = True, focus: str = "center") -> dict:
    """시작 이미지 → scene_XX_motion.mp4 (씬 길이만큼). use=True 면 바로 이 씬 화면으로."""
    from app.production.placement import is_square
    from app.production.project_settings import get_aspect_ratio
    from app.production.shots import _read, _scene, _write

    scenes = _read(project_dir)
    sc = _scene(scenes, sid)
    f = _files(project_dir, sid)
    if not f["start"].exists():
        raise ValueError("시작 이미지가 없어요 — 🖼️ 시작 이미지 생성을 먼저 해 주세요")
    strength = strength if strength in STRENGTH else "normal"
    focus = focus if focus in FOCUS else "center"
    secs = _scene_secs(sc) + 0.2  # 끝에서 모자라지 않게 살짝 여유
    aspect = get_aspect_ratio(project_dir)
    if aspect == "9:16" and is_square(f["start"]):
        aspect = "1:1"  # 정사각으로 움직이고, 세로 화면 배치는 합칠 때
    render(f["start"], f["motion"], motion, strength, secs, aspect, focus)
    sc["motion"] = {"motion": motion, "strength": strength, "focus": focus, "seconds": round(secs, 2),
                    "image_mtime": round(f["start"].stat().st_mtime, 3)}
    if use:
        choose(project_dir, sid, "motion", scenes)
    _write(project_dir, scenes)
    return sc


def make_missing(project_dir: Path, strength: str = "normal") -> list[int]:
    """🎬 영상이 없는 씬(시작 이미지는 있음)을 전부 이미지 무빙으로 — 움직임은 번갈아 자동."""
    from app.production.shots import _read

    done: list[int] = []
    for i, sc in enumerate(sorted(_read(project_dir), key=lambda s: int(s.get("scene_id", 0)))):
        sid = int(sc["scene_id"])
        f = _files(project_dir, sid)
        if f["video"].exists() or f["video_ai"].exists() or not f["start"].exists():
            continue
        make(project_dir, sid, AUTO_CYCLE[len(done) % len(AUTO_CYCLE)], strength)
        done.append(sid)
    return done


def after_ai_video(project_dir: Path, sid: int) -> None:
    """🎬 비디오 생성이 scene_XX_video.mp4 를 새로 쓴 뒤: 화면 = 영상, 비켜 둔 예전 영상은 버림 (이미지 무빙 파일은 그대로)."""
    from app.production.shots import _read, _scene, _write

    _files(project_dir, sid)["video_ai"].unlink(missing_ok=True)
    scenes = _read(project_dir)
    try:
        sc = _scene(scenes, sid)
    except ValueError:
        return
    if sc.get("video_choice") == "motion" or "motion" in sc:
        sc["video_choice"] = "video"
        _write(project_dir, scenes)


def ui_info(project_dir: Path, sc: dict) -> dict:
    """씬 카드용: 어떤 화면이 있고 지금 무엇을 쓰는지."""
    sid = int(sc.get("scene_id") or 0)
    f = _files(project_dir, sid)
    has_motion = f["motion"].exists()
    choice = sc.get("video_choice")
    has_video = f["video_ai"].exists() if choice == "motion" else f["video"].exists()
    m = sc.get("motion") or {}
    stale = bool(has_motion and f["start"].exists() and m.get("image_mtime") and abs(f["start"].stat().st_mtime - float(m["image_mtime"])) > 1)
    return {"choice": choice if choice in ("motion", "video") else ("video" if has_video else None),
            "has_motion": has_motion, "has_video": has_video, "motion": m.get("motion"), "strength": m.get("strength"),
            "focus": m.get("focus") or "center",
            "stale": stale}


# ── 🖼️ 전체 씬 이미지로 움직이기: 상황에 맞는 움직임 자동 → 나레이션 + 자막 미리보기까지 ──────────
_PICK = (  # (키워드, 움직임) — 위에서부터 먼저 맞는 것
    (("클로즈업", "다가", "가까이", "close-up", "closeup", "close up", "push in", "dolly in"), "push"),
    (("줌인", "줌 인", "확대", "zoom in"), "zoom_in"),
    (("와이드", "전경", "풍경", "멀어", "줌아웃", "줌 아웃", "wide", "zoom out", "pull back", "establishing"), "zoom_out"),
    (("오른쪽으로", "왼쪽에서", "pan right", "left to right"), "pan_lr"),
    (("왼쪽으로", "오른쪽에서", "pan left", "right to left"), "pan_rl"),
    (("아래로", "내려", "tilt down"), "pan_tb"),
    (("위로", "올려", "tilt up"), "pan_bt"),
)
_FACE = ("얼굴", "인물", "표정", "남자", "여자", "사람", "face", "portrait", "man", "woman", "person")


def pick_motion(sc: dict, prev: str = "", i: int = 0) -> tuple[str, str]:
    """씬 문구(카메라·동작·이미지 지시·제목)를 보고 (움직임, 방향). 맞는 말이 없으면 앞 씬과 다르게 돌아가며."""
    text = " ".join(str(sc.get(k) or "") for k in ("camera_action", "character_action", "start_image_prompt", "title")).lower()
    motion = next((m for words, m in _PICK if any(w in text for w in words)), "")
    if not motion or motion == prev:
        motion = next(m for m in AUTO_CYCLE[i % len(AUTO_CYCLE):] + AUTO_CYCLE if m != prev)
    focus = "top" if motion in ("zoom_in", "zoom_out", "push", "crash_zoom") and any(w in text for w in _FACE) else "center"
    return motion, focus


def auto_scene(project_dir: Path, sid: int, settings, prev: str = "", i: int = 0, strength: str = "normal") -> dict:
    """씬 하나: (음성 없으면 만들기) → 움직임 자동 → 이미지 무빙 → 나레이션 + 자막 미리보기. AI 영상 있는 씬은 그대로."""
    from app.production.shots import _read, _scene
    from app.production.structured_scenes import build_scene_preview, generate_scene_voice, voice_path

    sc = _scene(_read(project_dir), sid)
    f = _files(project_dir, sid)
    if f["video_ai"].exists() or (f["video"].exists() and sc.get("video_choice") != "motion"):
        return {"scene_id": sid, "skipped": "AI 영상 있음"}
    if not f["start"].exists():
        return {"scene_id": sid, "skipped": "이미지 없음"}
    narration = str(sc.get("narration") or "").strip()
    if narration and (not voice_path(project_dir, sid).exists() or str(sc.get("voice_text") or "").strip() != narration):
        generate_scene_voice(project_dir, sid, settings)
        sc = _scene(_read(project_dir), sid)
    motion, focus = pick_motion(sc, prev, i)
    make(project_dir, sid, motion, strength if strength in STRENGTH else "normal", True, focus)
    build_scene_preview(project_dir, sid)
    return {"scene_id": sid, "motion": motion}
