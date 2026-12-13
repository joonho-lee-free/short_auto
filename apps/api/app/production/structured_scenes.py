"""씬 구조 대본 기반 제작 흐름.

최종 대본(씬 N. 제목 | 길이 / 나레이션 / 주인공 행동 / 카메라)을 그대로 씬 카드로 만들고,
- 나레이션  -> 씬별 성우 음성(TTS) + 자막
- 주인공 행동 -> 이미지 한 컷 프롬프트
- 카메라    -> 영상 모션 프롬프트
- 스타일    -> 씬별 비주얼 스타일 (기본값은 프로젝트 기본 스타일)
- 화면비    -> 프로젝트 단위 (production_settings.json)
로 연결합니다. 씬 하나를 고치면 그 씬만 다시 만듭니다.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from openai import OpenAI

from app.core.settings import AppSettings
from app.production.models import ConceptKit, SceneItem, SceneTextBlock, VideoSceneItem
from app.production.placement import fit_filter, is_square, square_top
from app.production.project_settings import (
    aspect_phrase,
    read_production_settings,
    strip_aspect_phrases,
)
from app.scripts.structured import (
    DEFAULT_SCENE_DURATION,
    StructuredScene,
    format_structured_script,
    parse_structured_script,
)

FINAL_SCRIPT_FILENAME = "final_script.md"
VOICE_PAD_SECONDS = 0.35  # 나레이션 끝난 뒤 다음 씬까지 숨 고르는 여백


def voice_pad(scene: dict | None) -> float:
    """나레이션 뒤 여백. 🧩 템플릿 영상에서 가져온 목소리(영상 소리를 씬마다 잘라 쓴 것)는 여백 없이 딱 붙여야 말이 안 끊김."""
    if scene and scene.get("voice_from_video"):
        return 0.0
    try:  # 📖 핵심 문장 뒤 여운 (마음서재: 문장 카드가 뜨는 씬에서 1~2초 쉬기)
        extra = min(max(float((scene or {}).get("pause_after") or 0), 0.0), 3.0)
    except (TypeError, ValueError):
        extra = 0.0
    return VOICE_PAD_SECONDS + extra


def scene_pad(project_dir: Path, scene_id: int) -> float:
    try:
        sc = next((s for s in _read_video_scenes(project_dir) if int(s.get("scene_id", 0)) == scene_id), None)
    except Exception:  # noqa: BLE001
        sc = None
    return voice_pad(sc)
AUDIO_TMP_DIR = "_audio_tmp"


# ---------------------------------------------------------------------------
# 공통 유틸
# ---------------------------------------------------------------------------

def _svc():
    # service.py 와의 순환 import 방지를 위해 지연 import
    from app.production import service

    return service


def read_final_script_text(project_dir: Path) -> str:
    path = project_dir / FINAL_SCRIPT_FILENAME
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def load_structured_scenes(project_dir: Path) -> list[StructuredScene]:
    # 나레이션이 없는 씬(예: 구독·좋아요 엔딩 같은 완성 영상 씬)도 행동/카메라가 있으면 씬으로 유지
    return parse_structured_script(read_final_script_text(project_dir))


def is_structured_project(project_dir: Path) -> bool:
    return any(sc.narration for sc in load_structured_scenes(project_dir))


def uses_scene_voices(project_dir: Path) -> bool:
    """씬마다 음성을 따로 두고 씬 길이를 음성 길이에 맞추는 프로젝트 (씬 구조 대본 · 🧩 템플릿에서 나눈 씬)."""
    try:
        return is_structured_project(project_dir) or _cards_only(project_dir)
    except Exception:  # noqa: BLE001
        return False


def _read_video_scenes(project_dir: Path) -> list[dict]:
    path = project_dir / _svc().VIDEO_SCENES_FILENAME
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_video_scenes(project_dir: Path, scenes: list[dict]) -> None:
    (project_dir / _svc().VIDEO_SCENES_FILENAME).write_text(
        json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _character_description(project_dir: Path) -> str:
    meta_path = project_dir / _svc().CHARACTER_META_FILENAME
    if not meta_path.exists():
        return ""
    try:
        return str(json.loads(meta_path.read_text(encoding="utf-8")).get("description", "")).strip()
    except Exception:
        return ""


def _llm_model(settings: AppSettings) -> str:
    model = settings.openai_analysis_model or "gpt-4o-mini"
    return "gpt-4o-mini" if "mini" in model else model


def _parse_json_content(content: str) -> dict:
    content = (content or "").strip()
    if content.startswith("```json"):
        content = content[7:]
    elif content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]
    return json.loads(content.strip())


def scene_style_hint(scene: dict, project_settings: dict) -> str:
    hint = str(scene.get("style_hint") or "").strip() or project_settings["default_style_hint"]
    return strip_aspect_phrases(hint)


# ---------------------------------------------------------------------------
# 프롬프트 생성 (주인공 행동 -> 이미지, 카메라 -> 영상)
# ---------------------------------------------------------------------------

def _fallback_prompts(scene: dict, style: str, aspect: str, char_desc: str, world: str = "") -> tuple[str, str]:
    action = str(scene.get("character_action") or scene.get("narration") or "").strip().rstrip(".。 ")
    camera = str(scene.get("camera_action") or "slow cinematic push-in").strip().rstrip(".。 ")
    char_part = f" Protagonist: {char_desc}." if char_desc and scene.get("use_protagonist", True) else ""
    world_part = f" Setting: {world}." if world else ""
    img = f"{style}, {aspect_phrase(aspect)}. {action}.{world_part}{char_part} Strictly NO text, NO letters."
    vid = (
        f"Starting from the opening composition of the image, {camera}. "
        f"Natural subject motion matching the {style.split(',')[0]} look, single continuous shot, no jump cuts. "
        "Strictly NO on-screen text or subtitles."
    )
    return img, vid


def generate_prompts_for_scenes(
    project_dir: Path,
    scenes: list[dict],
    settings: AppSettings,
) -> dict[int, tuple[str, str]]:
    """씬 목록(dict)의 주인공 행동/카메라/스타일로 영문 이미지·영상 프롬프트를 만듭니다.

    반환: {scene_id: (start_image_prompt, video_prompt)}
    """
    project_settings = read_production_settings(project_dir)
    aspect = project_settings["aspect_ratio"]
    char_desc = _character_description(project_dir)
    world = project_settings.get("world_setting", "").strip()

    result: dict[int, tuple[str, str]] = {}
    for sc in scenes:
        result[int(sc["scene_id"])] = _fallback_prompts(
            sc, scene_style_hint(sc, project_settings), aspect, char_desc, world
        )

    if not settings.openai_api_key or not scenes:
        return result

    from app.production.characters import (
        cast_sheet_for_prompts,
        characters_in_scene,
        read_supporting_characters,
    )

    supporting = read_supporting_characters(project_dir)
    items = [
        {
            "scene_id": int(sc["scene_id"]),
            "title": sc.get("title", ""),
            "narration": sc.get("narration", ""),
            "character_action": sc.get("character_action", ""),
            "camera_action": sc.get("camera_action", ""),
            "visual_style": scene_style_hint(sc, project_settings),
            "supporting_characters_in_scene": [c["name"] for c in characters_in_scene(project_dir, sc, supporting)],
            "protagonist_in_scene": bool(sc.get("use_protagonist", True)),
        }
        for sc in scenes
    ]
    cast_sheet = cast_sheet_for_prompts(project_dir)
    cast_rule = (
        "- 조연 등장인물 외모 (supporting_characters_in_scene 에 있는 인물은 반드시 아래 외모 그대로 영문으로 명시, "
        "목록에 없는 씬에는 넣지 마세요):\n" + cast_sheet
        if cast_sheet
        else ""
    )
    char_rule = (
        f"- 주인공 외모/복장은 모든 씬에서 반드시 동일하게 영문으로 명시: {char_desc}"
        if char_desc
        else "- 주인공의 외모/복장(나이, 머리, 옷 색)을 첫 씬에서 정하고 모든 씬에 동일하게 영문으로 명시하세요."
    )
    world_rule = (
        f"""
[스토리 전체 배경/세계관 - 모든 씬 공통 (최우선)]
{world}
- 모든 씬의 배경·장소·소품·시대감은 위 세계관 안에서 자연스럽게 이어지게 묘사하세요 (씬마다 엉뚱한 장소로 튀지 않게).
- character_action에 장소가 따로 적혀 있으면 그 장소를 위 세계관에 맞춰 구체화하세요.
- 주인공과 배경이 같은 visual_style 질감·조명으로 한 화면에 자연스럽게 녹아들게 하세요.
"""
        if world
        else "\n- 주인공과 배경이 같은 visual_style 질감·조명으로 한 화면에 자연스럽게 녹아들게 하세요.\n"
    )
    sys_prompt = f"""당신은 AI 영상 제작용 프롬프트 디렉터입니다.
각 씬의 한국어 character_action(🖼️ 시작 이미지용)은 이미지 한 컷용 영문 프롬프트로, camera_action(🎥 영상용)은 그 이미지에 입힐 영상 모션용 영문 프롬프트로 바꾸세요.
두 칸의 역할을 섞지 마세요: 이미지는 '멈춰 있는 한 장면', 영상은 '그 장면에서 무엇이 움직이는지'입니다.

[화면비] {aspect_phrase(aspect)} ({aspect})
{world_rule}
[start_image_prompt 규칙]
- 반드시 해당 씬의 visual_style 문구로 시작하고, 이어서 "{aspect_phrase(aspect)}"를 넣으세요.
- character_action을 빠짐없이 구체적인 인물/자세/표정/배경/소품/구도/조명으로 묘사하세요. 나레이션은 분위기 참고용입니다.
- 이미지는 정지된 한 순간입니다. character_action에 움직임("~하다가 돌아본다", "걸어간다")이 있으면 그 동작이 시작되는 순간의 자세로 바꿔 쓰세요.
- camera_action의 카메라 움직임(줌인·패닝 등)은 이미지 프롬프트에 넣지 마세요. 단 camera_action에 샷 크기·앵글·렌즈(롱숏, 클로즈업, 부감, 24mm 와이드 등)가 적혀 있으면 그것은 시작 이미지의 구도로 반영하세요.
{char_rule}
- 등장인물 연출 (사용자가 씬마다 고른 인물 조합을 따르세요):
  · protagonist_in_scene=true, 조연 없음 → 주인공 중심 구도 (주인공이 화면의 주인공)
  · protagonist_in_scene=true, 조연 있음 → 주인공과 조연이 한 화면에서 함께 상호작용하는 장면 (투샷/그룹샷)
  · protagonist_in_scene=false → 주인공은 넣지 말고 조연·배경·소품 위주로 묘사
{cast_rule}
- 마지막은 "Strictly NO text, NO letters."로 끝내세요.

[video_prompt 규칙]
- "Starting from ..." 으로 시작 이미지 구도에서 출발해 camera_action의 카메라 움직임과 인물 동작을 하나의 연속 샷으로 묘사하세요.
- character_action에 적힌 움직임(동작)이 있으면 그 동작은 영상에서 실행하세요.
- 장면(장소·인물 외모·조명·분위기)은 이미 시작 이미지에 있으니 길게 다시 설명하지 말고, 움직임 위주로 짧고 분명하게 쓰세요.
- visual_style에 어울리는 움직임 질감(예: 점토면 stop-motion, 애니면 cel animation, 실사면 cinematic live-action)을 한 구절 넣으세요.
- 마지막은 "No jump cuts. Strictly NO on-screen text or subtitles."로 끝내세요.

반드시 아래 JSON만 반환하세요:
{{"scenes": [{{"scene_id": 1, "start_image_prompt": "...", "video_prompt": "..."}}]}}"""

    try:
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=_llm_model(settings),
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": json.dumps({"scenes": items}, ensure_ascii=False)},
            ],
            temperature=0.4,
        )
        parsed = _parse_json_content(resp.choices[0].message.content or "")
        for item in parsed.get("scenes", []):
            sid = int(item.get("scene_id", 0))
            img = str(item.get("start_image_prompt", "")).strip()
            vid = str(item.get("video_prompt", "")).strip()
            if sid in result and img and vid:
                result[sid] = (img, vid)
    except Exception as exc:  # LLM 실패 시 조립형 프롬프트 유지
        print(f"[Structured prompts] LLM 실패, 기본 조립 프롬프트 사용: {exc}")
    return result


# ---------------------------------------------------------------------------
# 대본 -> 씬 카드
# ---------------------------------------------------------------------------

def _retime(scenes: list[dict]) -> None:
    fps = _svc().FPS
    curr = 0.0
    for sc in scenes:
        dur = float(sc.get("target_duration") or sc.get("video_duration") or DEFAULT_SCENE_DURATION)
        dur = max(1.0, dur)
        sc["target_duration"] = round(dur, 3)
        sc["start"] = round(curr, 3)
        sc["end"] = round(curr + dur, 3)
        sc["duration_frames"] = int(round(dur * fps))
        curr += dur


_SCENE_ASSET_SUFFIXES = ("start.png", "final.png", "video.mp4", "ref.png", "preview.mp4", "opening.png", "preview.json", "merge_band.mp4", "merge_band.json",
                         "guide.jpg", "guide.mp4", "guide_clean.png", "guide_sel.jpg", "frame_edit.png", "voice_words.json",
                         "motion.mp4", "video_ai.mp4",  # 🖼️ 이미지 무빙 · 비켜 둔 영상 (still_motion.py)
                         # 🎞️ 씬 안의 샷 (shots.py)
                         *(f"shot{_k}_{_f}" for _k in range(1, 7) for _f in ("start.png", "edit.png", "video.mp4", "end.png", "endsrc.jpg", "endedit.png")))
_CARRY_KEYS = ("style_id", "style_hint", "character_ids", "image_model", "image_aspect", "video_model", "is_locked", "use_protagonist",
               "last_feedback", "last_image_feedback", "last_video_feedback", "tts_voice", "voice_role", "voice_speed", "clip_mode", "clip_name",
               "subtitle_cues", "subtitle_cues_narration", "merge_voice", "merge_subtitles", "merge_ambient", "ambient_choice",
               # 🛍️ 쇼핑 쇼츠에서 넘어온 씬: 배경 · 원본 자막 참고 · 건너뛰기 · 참고 이미지 역할
               "background", "guide_text", "skip", "ref_role", "ref_source", "emphasis", "card", "frame_edit", "start_source", "guide_sel", "shots", "motion_ko", "video_prompt_prev", "sfx", "video_source", "text_fix", "guide_video_secs", "voice_from_video", "motion", "video_choice", "subtitle_fx", "hold_video", "pause_after")


def _visual_key(sc: dict) -> tuple[str, str]:
    return (str(sc.get("character_action") or "").strip(), str(sc.get("camera_action") or "").strip())


def _move_with_retry(src: Path, dst: Path, journal: list[tuple[Path, Path]] | None = None) -> None:
    """파일 이동 (윈도우에서 미리보기 재생·ffmpeg 등이 잠깐 잡고 있으면 몇 번 다시 시도). journal 에 (원래, 새) 기록."""
    import time

    last: Exception | None = None
    for attempt in range(6):
        try:
            shutil.move(str(src), str(dst))
            if journal is not None:
                journal.append((src, dst))
            return
        except PermissionError as exc:  # [WinError 32] 다른 프로세스가 파일을 사용 중
            last = exc
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(
        f"파일이 다른 작업에서 사용 중이라 옮기지 못했어요: {src.name} — 영상 재생/생성 중인 작업이 끝난 뒤 다시 시도해 주세요."
    ) from last


def _rollback_moves(journal: list[tuple[Path, Path]]) -> None:
    """옮긴 순서의 반대로 되돌려 씬 에셋을 원래 이름으로 복구."""
    for src, dst in reversed(journal):
        try:
            if dst.exists() and not src.exists():
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
        except Exception as exc:  # 복구 실패는 남기고 계속
            print(f"[Scene rebuild] 되돌리기 실패 {dst} -> {src}: {exc}")


def _recover_leftover_apply_tmp(scenes_dir: Path, tmp: Path) -> None:
    """지난번 씬 재구성이 중간에 멈춰 남은 에셋을 지우지 않고 복구 (원래 자리가 비어 있으면 되돌리고, 아니면 보관)."""
    import time

    keep = scenes_dir / f"_recovered_{time.strftime('%Y%m%d_%H%M%S')}"
    for f in sorted(tmp.glob("old_*")):
        m = re.match(r"old_(\d+)_(.+)$", f.name)
        dst = scenes_dir / f"scene_{int(m.group(1)):02d}_{m.group(2)}" if m else None
        try:
            if dst is not None and not dst.exists():
                shutil.move(str(f), str(dst))
            else:
                keep.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(keep / f.name))
        except Exception as exc:
            print(f"[Scene rebuild] 남은 파일 복구 실패 {f}: {exc}")
    shutil.rmtree(tmp, ignore_errors=True)


def build_video_scenes_from_structured_script(project_dir: Path, settings: AppSettings) -> list[dict]:
    """final_script.md 의 씬 구조를 video_scenes.json 으로 반영합니다 (씬 일괄 적용).

    - 주인공 행동/카메라가 그대로인 씬: 프롬프트·이미지·영상·스타일을 그대로 유지 (순서가 바뀌거나 앞 씬이 삭제돼도 따라감)
    - 나레이션이 그대로인 씬: 씬 음성 유지
    - 새로 생기거나 행동/카메라가 바뀐 씬만 프롬프트를 새로 만들고 이미지·영상은 비움
    """
    svc = _svc()
    structured = load_structured_scenes(project_dir)
    if not structured:
        raise ValueError("씬 구조 대본(씬 N. / 나레이션: / 주인공 행동: / 카메라:)을 찾지 못했습니다.")

    project_settings = read_production_settings(project_dir)
    previous = _read_video_scenes(project_dir)
    scenes_dir = project_dir / svc.SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)

    # 1) 예전 씬 에셋을 임시 폴더로 옮겨 두고, 새 순서에 맞춰 다시 배치
    tmp = scenes_dir / "_apply_tmp"
    if tmp.exists():
        # 예전에는 지웠지만, 지난번 중간 실패로 남은 이미지·영상일 수 있으므로 복구
        _recover_leftover_apply_tmp(scenes_dir, tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    journal: list[tuple[Path, Path]] = []
    try:
        return _rebuild_scenes_with_journal(project_dir, settings, structured, project_settings, previous, scenes_dir, tmp, journal)
    except Exception:
        # 🛟 중간에 실패하면 옮기던 이미지·영상·음성을 원래 씬 번호로 되돌림 (예전에는 다음 시도 때 지워졌음)
        _rollback_moves(journal)
        if tmp.exists() and not any(tmp.iterdir()):
            tmp.rmdir()  # 다 되돌렸으면 정리 (남은 게 있으면 다음 번에 복구되도록 그대로 둠)
        raise


def _rebuild_scenes_with_journal(
    project_dir: Path,
    settings: AppSettings,
    structured: list,
    project_settings: dict,
    previous: list[dict],
    scenes_dir: Path,
    tmp: Path,
    journal: list[tuple[Path, Path]],
) -> list[dict]:
    svc = _svc()
    for prev in previous:
        pid = int(prev.get("scene_id", 0))
        for suffix in (*_SCENE_ASSET_SUFFIXES, "voice.wav"):
            src = scenes_dir / f"scene_{pid:02d}_{suffix}"
            if src.exists():
                _move_with_retry(src, tmp / f"old_{pid:02d}_{suffix}", journal)

    used: set[int] = set()

    def take(match) -> dict | None:
        for prev in previous:
            pid = int(prev.get("scene_id", 0))
            if pid not in used and match(prev):
                used.add(pid)
                return prev
        return None

    scenes: list[dict] = []
    needs_prompts: list[dict] = []
    renumber: dict[int, int] = {}  # 예전 씬 번호 -> 새 씬 번호 (최종 클립 파일 이름 맞추기용)
    for idx, st in enumerate(structured, start=1):
        new_key = (st.character_action.strip(), st.camera_action.strip())
        prev = take(lambda p: _visual_key(p) == new_key and any(new_key))
        scene = {
            "scene_id": idx,
            "title": st.title,
            "video_duration": st.duration,
            "target_duration": st.duration,
            "start": 0.0,
            "end": 0.0,
            "duration_frames": 0,
            "narration": st.narration,
            "character_action": st.character_action,
            "camera_action": st.camera_action,
            "style_id": project_settings["default_style_id"],
            "style_hint": project_settings["default_style_hint"],
            "start_image_prompt": "",
            "video_prompt": "",
            "continuity": {
                "camera": st.camera_action,
                "subject_state": st.character_action,
                "lighting": "",
                "handoff_description": f"Scene {idx} -> Scene {idx + 1}",
                "prev_final_frame_url": None,
            },
            "is_locked": False,
        }
        if prev is not None:
            pid = int(prev["scene_id"])
            renumber[pid] = idx
            for key in _CARRY_KEYS:
                if prev.get(key) is not None:
                    scene[key] = prev[key]
            scene["start_image_prompt"] = prev.get("start_image_prompt", "")
            scene["video_prompt"] = prev.get("video_prompt", "")
            for suffix in _SCENE_ASSET_SUFFIXES:
                src = tmp / f"old_{pid:02d}_{suffix}"
                if src.exists():
                    _move_with_retry(src, scenes_dir / f"scene_{idx:02d}_{suffix}", journal)
            # 나레이션이 같으면 그 음성도 그대로
            voice_src = tmp / f"old_{pid:02d}_voice.wav"
            if voice_src.exists() and str(prev.get("narration", "")).strip() == st.narration.strip():
                _move_with_retry(voice_src, voice_path(project_dir, idx), journal)
                scene["voice_text"] = st.narration.strip()
        # 업로드한 완성 영상 씬: 길이는 영상 길이 그대로 (대본의 15초 제한과 무관)
        if scene.get("clip_mode") == "finished" or st.character_action.strip().startswith("📚 "):
            clip = scenes_dir / f"scene_{idx:02d}_video.mp4"
            if clip.exists():
                clip_dur = round(svc._get_audio_duration(clip) or st.duration, 2)
                scene["video_duration"] = clip_dur
                scene["target_duration"] = clip_dur
            scene["start_image_prompt"] = scene["start_image_prompt"] or "(uploaded finished clip)"
            scene["video_prompt"] = scene["video_prompt"] or "(uploaded finished clip)"
        if not scene["start_image_prompt"] or not scene["video_prompt"]:
            needs_prompts.append(scene)
        scenes.append(scene)

    # 행동/카메라는 바뀌었지만 나레이션이 같은 씬의 음성도 살림
    for scene in scenes:
        idx = int(scene["scene_id"])
        if voice_path(project_dir, idx).exists():
            continue
        for prev in previous:
            pid = int(prev.get("scene_id", 0))
            src = tmp / f"old_{pid:02d}_voice.wav"
            if src.exists() and str(prev.get("narration", "")).strip() == scene["narration"].strip():
                _move_with_retry(src, voice_path(project_dir, idx), journal)
                scene["voice_text"] = scene["narration"].strip()
                break
    # 새 대본에서 빠진 씬의 에셋은 바로 지우지 않고 마지막 1회분만 보관 (실수로 지웠을 때 복구용)
    leftovers = list(tmp.glob("old_*"))
    if leftovers:
        removed = scenes_dir / "_removed_last"
        shutil.rmtree(removed, ignore_errors=True)
        removed.mkdir(parents=True, exist_ok=True)
        for f in leftovers:
            try:
                shutil.move(str(f), str(removed / f.name))
            except Exception:
                pass
    shutil.rmtree(tmp, ignore_errors=True)

    if needs_prompts:
        prompts = generate_prompts_for_scenes(project_dir, needs_prompts, settings)
        for sc in needs_prompts:
            img, vid = prompts[int(sc["scene_id"])]
            sc["start_image_prompt"] = img
            sc["video_prompt"] = vid

    _retime(scenes)
    _write_video_scenes(project_dir, scenes)
    _renumber_final_clips(project_dir, renumber)

    concept = ConceptKit(
        visual_style=f"{strip_aspect_phrases(project_settings['default_style_hint'])}, {aspect_phrase(project_settings['aspect_ratio'])}",
        color_and_lighting="",
        core_objects=[],
        camera_composition=f"{aspect_phrase(project_settings['aspect_ratio'])} framing",
        continuity_rules=["씬 구조 대본의 주인공 행동/카메라 지시를 씬별로 그대로 따름"],
    )
    (project_dir / svc.CONCEPT_KIT_FILENAME).write_text(
        json.dumps(concept.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 씬 구성이 바뀌었으므로 전체 나레이션 타임라인은 다시 만들어야 함 (씬 음성은 보존)
    _invalidate_audio(project_dir, remove_scene_voices=False)
    # 모든 씬 음성이 그대로 살아 있으면 타임라인만 다시 구성 (일부라도 없으면 7단계 음성 생성에서 빈 씬만 새로 만듦)
    if all(voice_path(project_dir, int(sc["scene_id"])).exists() for sc in scenes if str(sc["narration"]).strip()):
        # 씬 카드는 이미 저장됐으므로, 전체 나레이션 다시 잇기가 실패해도 씬 구성은 되돌리지 않음 (7단계에서 다시 만들 수 있음)
        try:
            rebuild_audio_timeline(project_dir)
            scenes = _read_video_scenes(project_dir)
        except Exception as exc:
            print(f"[Scene rebuild] 전체 나레이션 다시 잇기 생략: {exc}")
    return scenes


def _renumber_final_clips(project_dir: Path, renumber: dict[int, int]) -> None:
    """씬 번호가 바뀌면 final_clips/scene_XX_*.mp4 이름도 따라 바꿈. 짝이 없어진 클립은 final_clips/_old/ 로 보관."""
    clips_dir = project_dir / "final_clips"
    if not clips_dir.exists():
        return
    files = [f for f in clips_dir.glob("scene_*_*.mp4")]
    if not files:
        return
    stage = clips_dir / "_renumber_tmp"
    stage.mkdir(parents=True, exist_ok=True)
    staged: list[tuple[Path, int, str]] = []
    for f in files:
        m = re.match(r"scene_(\d+)_(.+)$", f.name)
        if not m:
            continue
        try:
            dst = stage / f.name
            shutil.move(str(f), str(dst))
            staged.append((dst, int(m.group(1)), m.group(2)))
        except Exception as exc:
            print(f"[Final clips] 이름 바꾸기 생략 {f.name}: {exc}")
    for path, old_id, rest in staged:
        new_id = renumber.get(old_id)
        if new_id is not None:
            target = clips_dir / f"scene_{new_id:02d}_{rest}"
        else:
            (clips_dir / "_old").mkdir(exist_ok=True)
            target = clips_dir / "_old" / path.name
        try:
            shutil.move(str(path), str(target))
        except Exception as exc:
            print(f"[Final clips] 이동 실패 {path.name}: {exc}")
    if not any(stage.iterdir()):
        stage.rmdir()


def _invalidate_audio(project_dir: Path, remove_scene_voices: bool = False) -> None:
    svc = _svc()
    from app.production.project_settings import remove_tts_audio

    remove_tts_audio(project_dir)
    for name in (svc.RAW_STT_FILENAME, svc.SCENE_DATA_FILENAME):
        p = project_dir / name
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass
    if remove_scene_voices:
        scenes_dir = project_dir / svc.SCENES_DIR_NAME
        if scenes_dir.exists():
            for f in scenes_dir.glob("scene_*_voice.wav"):
                try:
                    f.unlink()
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# 씬 단위 TTS
# ---------------------------------------------------------------------------

def voice_path(project_dir: Path, scene_id: int) -> Path:
    return project_dir / _svc().SCENES_DIR_NAME / f"scene_{scene_id:02d}_voice.wav"


class _TtsSession:
    """한 번의 작업 안에서 레퍼런스 음성 업로드/전사를 한 번만 하도록 캐시합니다."""

    def __init__(self, settings: AppSettings, project_dir: Path | None = None):
        self.settings = settings
        self._ref: tuple[dict, str] | None = None
        self._qwen_failed = False
        from app.production.project_settings import read_production_settings

        cfg = read_production_settings(project_dir) if project_dir is not None else {}
        self.engine = cfg.get("tts_engine", "openai")
        self.voice = cfg.get("tts_voice", "marin")
        self.instructions = cfg.get("tts_instructions", "")
        self.speed = float(cfg.get("tts_speed") or 1.4)
        self.project_dir = project_dir

    def synthesize_scene(self, text: str, out_wav: Path, scene: dict) -> float:
        """씬 설정(목소리 역할·씬 목소리·속도)을 반영해 씬 음성을 만듦."""
        from app.production.project_settings import resolve_scene_voice

        v = resolve_scene_voice(self.project_dir, scene) if self.project_dir is not None else {}
        return self.synthesize(
            text,
            out_wav,
            voice=v.get("voice") or scene.get("tts_voice"),
            instructions=v.get("instructions"),
            speed=v.get("speed"),
        )

    def _reference(self) -> tuple[dict, str]:
        if self._ref is not None:
            return self._ref
        svc = _svc()
        repo_root = svc.find_repo_root()
        ref_voice = Path(self.settings.reference_voice_path)
        if not ref_voice.is_absolute():
            ref_voice = repo_root / ref_voice
        if not ref_voice.exists():
            raise FileNotFoundError(f"레퍼런스 음성 파일을 찾을 수 없습니다: {ref_voice}")
        base_url = self.settings.qwen3_tts_base_url
        ref_info = svc._upload_file_to_gradio(base_url, ref_voice)
        ref_text = (self.settings.reference_voice_text or "").strip()
        if not ref_text:
            try:
                ev = svc._call_gradio_api(base_url, "/transcribe_audio", [ref_info])
                res = svc._get_gradio_result(base_url, "/transcribe_audio", ev, timeout=20.0)
                if res and isinstance(res, list) and res[0]:
                    ref_text = str(res[0]).strip()
            except Exception:
                pass
        self._ref = (ref_info, ref_text)
        return self._ref

    def _qwen(self, text: str, raw_out: Path) -> None:
        svc = _svc()
        base_url = self.settings.qwen3_tts_base_url
        ref_info, ref_text = self._reference()
        data = [ref_info, ref_text, text, "Korean", False, "1.7B", 200, 0.0, -1]
        ev = svc._call_gradio_api(base_url, "/generate_voice_clone", data)
        result = svc._get_gradio_result(base_url, "/generate_voice_clone", ev, timeout=90.0)
        info = result[0] if result else None
        if not info:
            raise RuntimeError("TTS 음성 생성 응답에 파일 정보가 없습니다.")
        url = f"{base_url.rstrip('/')}/gradio_api/file={info.get('path')}"
        r = svc.httpx.get(url, timeout=60.0)
        if r.status_code != 200:
            raise RuntimeError(f"생성된 음성 다운로드 실패 ({r.status_code})")
        raw_out.write_bytes(r.content)

    def _openai(self, text: str, raw_out: Path, voice: str | None = None, instructions: str | None = None) -> None:
        """OpenAI gpt-4o-mini-tts: 13가지 목소리 + 톤 지시문 (빠름, 보통 2~5초)."""
        from app.production.project_settings import OPENAI_TTS_MODEL, normalize_tts_voice

        svc = _svc()
        if not self.settings.openai_api_key:
            raise RuntimeError("OpenAI API Key가 설정되어 있지 않아 나레이션을 만들 수 없습니다. (설정 → OpenAI API Key)")
        client = OpenAI(api_key=self.settings.openai_api_key)
        kwargs: dict = {
            "model": OPENAI_TTS_MODEL,
            "voice": normalize_tts_voice(voice or self.voice),
            "input": text,
            "response_format": "wav",
        }
        inst = (instructions if instructions is not None else self.instructions or "").strip()
        if inst:
            kwargs["instructions"] = inst
        response = client.audio.speech.create(**kwargs)
        raw_out.write_bytes(response.content)

    def synthesize(
        self,
        text: str,
        out_wav: Path,
        voice: str | None = None,
        instructions: str | None = None,
        speed: float | None = None,
    ) -> float:
        """text 를 음성으로 만들어 speed 배속(기본: 프로젝트 말하기 속도)으로 out_wav 에 저장하고 길이(초)를 반환합니다."""
        svc = _svc()
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        raw = out_wav.with_name(out_wav.stem + "_raw.wav")
        if self.engine == "openai":
            self._openai(text, raw, voice=voice, instructions=instructions)
        else:
            try:
                if self._qwen_failed:
                    raise RuntimeError("Qwen3-TTS 사용 불가 (이전 씬에서 실패)")
                self._qwen(text, raw)
            except Exception as exc:
                if not self._qwen_failed:
                    print(f"[Scene TTS] Qwen3-TTS 실패 -> OpenAI TTS: {exc}")
                self._qwen_failed = True
                self._openai(text, raw, voice=voice, instructions=instructions)
        try:
            svc._change_audio_speed(raw, out_wav, rate=float(speed or self.speed or svc.SPEED_RATE))
        finally:
            if raw.exists():
                raw.unlink()
        return round(svc._get_audio_duration(out_wav), 3)


def _tts_write_path(project_dir: Path) -> Path:
    from app.production.project_settings import tts_audio_write_path

    return tts_audio_write_path(project_dir)


def _ffmpeg(args: list[str]) -> None:
    res = subprocess.run(["ffmpeg", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg 실패: {res.stderr[-800:]}")


def rebuild_audio_timeline(project_dir: Path) -> list[dict]:
    """씬별 음성 길이로 씬 시간을 다시 계산하고, 전체 나레이션 오디오와 자막 데이터를 다시 만듭니다.

    씬 길이: 나레이션 음성이 있으면 = 나레이션 길이 + 여백 (영상 길이 칸보다 짧아도 나레이션에 맞춤)
            말 없는 씬이면 = 씬에 정한 영상 길이
    """
    svc = _svc()
    scenes = _read_video_scenes(project_dir)
    if not scenes:
        raise FileNotFoundError("video_scenes.json이 없습니다.")

    for sc in scenes:
        sid = int(sc["scene_id"])
        vp = voice_path(project_dir, sid)
        voice_dur = svc._get_audio_duration(vp) if vp.exists() else 0.0
        sc["voice_duration"] = round(voice_dur, 3) if voice_dur > 0 else None
        requested = float(sc.get("video_duration") or sc.get("target_duration") or DEFAULT_SCENE_DURATION)
        # 🎙️ 나레이션이 있으면 나레이션에 맞춤 (6초 나레이션에 12초 영상 → 6.35초 씬, 남는 무음 없음)
        sc["target_duration"] = round(voice_dur + voice_pad(sc) if voice_dur > 0 else requested, 3)
    _retime(scenes)

    # 1) 전체 나레이션 오디오: 씬마다 [음성 + 무음]을 씬 길이에 맞춰 이어 붙임
    tmp_dir = project_dir / svc.SCENES_DIR_NAME / AUDIO_TMP_DIR
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    pieces: list[Path] = []
    try:
        for sc in scenes:
            sid = int(sc["scene_id"])
            dur = float(sc["target_duration"])
            piece = tmp_dir / f"piece_{sid:02d}.wav"
            vp = voice_path(project_dir, sid)
            if vp.exists() and (sc.get("voice_duration") or 0) > 0:
                _ffmpeg(["-i", str(vp), "-af", "apad", "-t", f"{dur:.3f}",
                         "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(piece)])
            else:
                _ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{dur:.3f}",
                         "-c:a", "pcm_s16le", str(piece)])
            pieces.append(piece)

        list_file = tmp_dir / "concat.txt"
        list_file.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in pieces), encoding="utf-8")
        _ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file),
                 "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(_tts_write_path(project_dir))])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # 2) 자막 데이터: 씬 나레이션을 음성이 나오는 구간에 맞춤
    scene_items: list[SceneItem] = []
    for sc in scenes:
        start = float(sc["start"])
        voice_dur = float(sc.get("voice_duration") or 0.0) or float(sc["target_duration"])
        end = round(min(float(sc["end"]), start + voice_dur), 3)
        scene_items.append(
            SceneItem(
                scene_id=int(sc["scene_id"]),
                start=start,
                end=end,
                duration_frames=int(round((end - start) * svc.FPS)),
                text_blocks=[SceneTextBlock(text=str(sc.get("narration", "")).strip(), start=start, end=end)],
            )
        )
    (project_dir / svc.SCENE_DATA_FILENAME).write_text(
        json.dumps([s.model_dump() for s in scene_items], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # Whisper 기반 타임코드는 씬 단위 음성과 맞지 않으므로 제거 (렌더러 재보정 방지)
    raw_stt = project_dir / svc.RAW_STT_FILENAME
    if raw_stt.exists():
        raw_stt.unlink()

    _write_video_scenes(project_dir, scenes)
    return scenes


def generate_structured_tts(project_dir: Path, settings: AppSettings) -> Path:
    """구조 대본 프로젝트의 전체 씬 음성을 씬 단위로 만들고 타임라인을 구성합니다."""
    svc = _svc()
    scenes = _read_video_scenes(project_dir)
    if not scenes or not any(sc.get("character_action") or sc.get("camera_action") or sc.get("title") for sc in scenes):
        build_video_scenes_from_structured_script(project_dir, settings)
        scenes = _read_video_scenes(project_dir)

    from app.production.project_settings import same_voice_sig, voice_signature

    session = _TtsSession(settings, project_dir)
    for sc in scenes:
        text = str(sc.get("narration", "")).strip()
        vp = voice_path(project_dir, int(sc["scene_id"]))
        if text and sc.get("voice_from_video") and vp.exists():  # 🧩 템플릿 목소리는 그대로 (씬의 🎙️ 나레이션 다시 생성으로만 교체)
            sc["voice_text"] = text
            continue
        if text:
            sig = voice_signature(project_dir, scene=sc)
            # 같은 나레이션 + 같은 성우 설정으로 이미 만든 음성이 있으면 재사용
            if vp.exists() and str(sc.get("voice_text") or "").strip() == text and same_voice_sig(sc.get("voice_sig"), sig):
                continue
            session.synthesize_scene(text, vp, sc)
            sc["voice_text"] = text
            sc["voice_sig"] = sig
        elif vp.exists():
            vp.unlink()
    _write_video_scenes(project_dir, scenes)

    rebuild_audio_timeline(project_dir)
    from app.production.project_settings import tts_audio_path

    return tts_audio_path(project_dir)


# ---------------------------------------------------------------------------
# 씬 카드 수정
# ---------------------------------------------------------------------------

def sync_final_script_from_scenes(project_dir: Path) -> None:
    """씬 카드에서 고친 내용을 최종 대본(final_script.md / final_script_state.json)에 반영합니다."""
    from app.scripts.files import read_final_script_state, write_final_script_state
    from app.scripts.generation import build_final_script_state

    scenes = _read_video_scenes(project_dir)
    if not scenes:
        return
    structured = [
        StructuredScene(
            scene_number=int(sc["scene_id"]),
            title=str(sc.get("title", "")),
            duration=float(sc.get("video_duration") or sc.get("target_duration") or DEFAULT_SCENE_DURATION),
            narration=str(sc.get("narration", "")),
            character_action=str(sc.get("character_action", "")),
            camera_action=str(sc.get("camera_action", "")),
        )
        for sc in scenes
        if str(sc.get("narration", "")).strip()
    ]
    if not structured:
        return
    text = format_structured_script(structured)
    try:
        state = read_final_script_state(project_dir)
    except Exception:
        state = None
    if state is not None:
        write_final_script_state(
            project_dir, build_final_script_state(state.selected_candidate_id, state.feedback, text, state.title)
        )
    else:
        (project_dir / FINAL_SCRIPT_FILENAME).write_text(text + "\n", encoding="utf-8")


def split_image_video_for_scenes(project_dir: Path, settings: AppSettings, scene_ids: list[int] | None = None) -> dict:
    """🔀 이미 만든 씬들의 이미지칸에 섞인 동작·사건을 영상칸으로 나눠 옮기고, 바뀐 씬만 프롬프트를 다시 만듦.

    잠긴 씬·업로드한 완성 영상 씬은 건너뜀. 이미 만든 시작 이미지·영상 파일은 지우지 않음 (다시 생성은 직접).
    """
    from app.scripts.image_video_split import split_scenes

    scenes = _read_video_scenes(project_dir)
    targets = [
        sc for sc in scenes
        if (scene_ids is None or int(sc.get("scene_id", 0)) in scene_ids)
        and not sc.get("is_locked")
        and sc.get("clip_mode") != "finished"
        and not str(sc.get("character_action") or "").startswith("📚 ")
        and str(sc.get("character_action") or "").strip()
    ]
    ask_ai = None
    if settings.openai_api_key:
        def ask_ai(prompt: str) -> dict:
            client = OpenAI(api_key=settings.openai_api_key)
            resp = client.chat.completions.create(
                model=_llm_model(settings),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
            )
            return _parse_json_content(resp.choices[0].message.content or "")

    pairs, info = split_scenes(
        [{"narration": sc.get("narration", ""), "image": sc.get("character_action", ""), "video": sc.get("camera_action", "")} for sc in targets],
        ask_ai,
    )
    changed: list[dict] = []
    for sc, (img, vid) in zip(targets, pairs):
        if (img, vid) != (str(sc.get("character_action") or "").strip(), str(sc.get("camera_action") or "").strip()):
            sc["character_action"], sc["camera_action"] = img, vid
            if isinstance(sc.get("continuity"), dict):
                sc["continuity"]["camera"] = vid
                sc["continuity"]["subject_state"] = img
            changed.append(sc)
    if changed:
        _write_video_scenes(project_dir, scenes)
        prompts = generate_prompts_for_scenes(project_dir, changed, settings)
        scenes = _read_video_scenes(project_dir)
        for sc in scenes:
            sid = int(sc.get("scene_id", 0))
            if sid in prompts and any(int(c["scene_id"]) == sid for c in changed):
                sc["start_image_prompt"], sc["video_prompt"] = prompts[sid]
        _write_video_scenes(project_dir, scenes)
        if is_structured_project(project_dir):
            sync_final_script_from_scenes(project_dir)
    return {
        "checked": len(targets),
        "changed_scene_ids": [int(c["scene_id"]) for c in changed],
        "ai": info["ai"],
        "warning": info["warning"],
    }


def update_scene_structure(
    project_dir: Path,
    scene_id: int,
    settings: AppSettings,
    *,
    title: str | None = None,
    video_duration: float | None = None,
    narration: str | None = None,
    character_action: str | None = None,
    camera_action: str | None = None,
    style_id: str | None = None,
    style_hint: str | None = None,
    character_ids: list[str] | None = None,
    auto_characters: bool = False,
    use_protagonist: bool | None = None,
    tts_voice: str | None = None,
    rebuild_prompts: bool = False,
    rebuild_voice: bool = False,
    voice_role: str | None = None,
    voice_speed: float | None = None,
    keep_subtitles: bool = False,
) -> dict:
    svc = _svc()
    scenes = _read_video_scenes(project_dir)
    target = next((sc for sc in scenes if int(sc.get("scene_id", 0)) == scene_id), None)
    if target is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    narration_changed = narration is not None and narration.strip() != str(target.get("narration", "")).strip()
    timing_changed = False

    if tts_voice is not None:
        from app.production.project_settings import normalize_tts_voice

        target["tts_voice"] = normalize_tts_voice(tts_voice) if tts_voice.strip() else None
    # 🎭 목소리 역할 ("" = 역할 없음 → 프로젝트 기본), 🎚️ 이 씬만 말하기 속도 (0 = 역할/프로젝트 속도 따름)
    if voice_role is not None:
        target["voice_role"] = voice_role.strip() or None
    if voice_speed is not None:
        from app.production.project_settings import normalize_tts_speed

        target["voice_speed"] = normalize_tts_speed(voice_speed, None) if voice_speed > 0 else None

    if title is not None:
        target["title"] = title.strip()
    if video_duration is not None and video_duration > 0:
        new_dur = round(max(1.0, min(15.0, float(video_duration))), 1)
        timing_changed = new_dur != target.get("video_duration")
        target["video_duration"] = new_dur
        if not target.get("voice_duration"):
            target["target_duration"] = new_dur
    if narration is not None:
        if narration_changed and keep_subtitles:
            # ✏️ 직접 고친 자막 유지: 새 나레이션에도 그대로 쓰도록 표시 (안 그러면 자동 나누기로 돌아감)
            from app.production.scene_subtitles import manual_cues

            if manual_cues(target):
                target["subtitle_cues_narration"] = narration.strip()
        target["narration"] = narration.strip()
    if character_action is not None:
        target["character_action"] = character_action.strip()
    if camera_action is not None:
        target["camera_action"] = camera_action.strip()
    if style_id is not None:
        target["style_id"] = style_id.strip() or None
    if style_hint is not None:
        target["style_hint"] = style_hint.strip() or None
    if use_protagonist is not None and bool(use_protagonist) != bool(target.get("use_protagonist", True)):
        target["use_protagonist"] = bool(use_protagonist)
        rebuild_prompts = True
    if auto_characters:
        if target.get("character_ids") is not None:
            target["character_ids"] = None
            rebuild_prompts = True
    elif character_ids is not None:
        cleaned_ids = [str(i) for i in character_ids if str(i).strip()]
        if cleaned_ids != target.get("character_ids"):
            target["character_ids"] = cleaned_ids
            rebuild_prompts = True

    _retime(scenes)
    _write_video_scenes(project_dir, scenes)

    if rebuild_prompts:
        prompts = generate_prompts_for_scenes(project_dir, [target], settings)
        img, vid = prompts[scene_id]
        scenes = _read_video_scenes(project_dir)
        for sc in scenes:
            if int(sc["scene_id"]) == scene_id:
                sc["start_image_prompt"] = img
                sc["video_prompt"] = vid
        _write_video_scenes(project_dir, scenes)

    # 씬 단위 음성은 구조 대본 프로젝트에서만 사용 (예전 줄글 프로젝트는 전체 TTS 흐름 유지)
    structured = uses_scene_voices(project_dir)
    has_timeline = any(voice_path(project_dir, int(sc["scene_id"])).exists() for sc in scenes)
    if target.get("voice_from_video"):  # 🧩 템플릿 목소리: 자막 글자만 고쳐도 목소리는 그대로
        rebuild_voice = False
        scenes = _read_video_scenes(project_dir)
        for sc in scenes:
            if int(sc["scene_id"]) == scene_id:
                sc["voice_text"] = str(sc.get("narration", "")).strip()
        _write_video_scenes(project_dir, scenes)
    if structured and rebuild_voice and narration_changed and has_timeline:
        text = str(target.get("narration", "")).strip()
        vp = voice_path(project_dir, scene_id)
        if text:
            from app.production.project_settings import voice_signature

            _TtsSession(settings, project_dir).synthesize_scene(text, vp, target)
            scenes = _read_video_scenes(project_dir)
            for sc in scenes:
                if int(sc["scene_id"]) == scene_id:
                    sc["voice_text"] = text
                    sc["voice_sig"] = voice_signature(project_dir, scene=target)
            _write_video_scenes(project_dir, scenes)
        elif vp.exists():
            vp.unlink()
        rebuild_audio_timeline(project_dir)
    elif structured and timing_changed and has_timeline:
        rebuild_audio_timeline(project_dir)

    if structured:
        sync_final_script_from_scenes(project_dir)
    return target


# ---------------------------------------------------------------------------
# 제작 설정 일괄 적용 (스타일 · 주인공 · 화면비 · 이미지/비디오 모델 -> 전체 씬)
# ---------------------------------------------------------------------------

def apply_production_settings_to_all_scenes(
    project_dir: Path,
    settings: AppSettings,
    *,
    style_id: str | None,
    style_hint: str | None,
    aspect_ratio: str | None,
    image_model: str | None,
    video_model: str | None,
    image_global_prompt: str | None = None,
    video_global_prompt: str | None = None,
    world_setting: str | None = None,
    image_style_directive: str | None = None,
    video_style_directive: str | None = None,
    style_directive_enabled: bool | None = None,
) -> list[dict]:
    """현재 선택한 제작 설정을 프로젝트 기본값으로 저장하고 모든 씬에 똑같이 넣은 뒤,
    주인공/조연 외모 고정 · 화면비 · 스타일을 반영해 전체 씬 프롬프트를 다시 만듭니다."""
    from app.production.project_settings import write_production_settings

    scenes = _read_video_scenes(project_dir)
    if not scenes:
        raise FileNotFoundError("씬이 없습니다. 먼저 대본의 [씬 일괄 적용하기]로 씬 카드를 만들어주세요.")

    current = write_production_settings(
        project_dir,
        aspect_ratio=aspect_ratio,
        default_style_id=style_id,
        default_style_hint=style_hint,
        image_model=image_model,
        video_model=video_model,
        image_global_prompt=image_global_prompt,
        video_global_prompt=video_global_prompt,
        world_setting=world_setting,
        image_style_directive=image_style_directive,
        video_style_directive=video_style_directive,
        style_directive_enabled=style_directive_enabled,
        mark_applied=True,
    )
    for sc in scenes:
        sc["style_id"] = current["default_style_id"]
        sc["style_hint"] = current["default_style_hint"]
        sc["image_model"] = current["image_model"]
        sc["video_model"] = current["video_model"]

    prompts = generate_prompts_for_scenes(project_dir, scenes, settings)
    for sc in scenes:
        img, vid = prompts[int(sc["scene_id"])]
        sc["start_image_prompt"] = img
        sc["video_prompt"] = vid
    _write_video_scenes(project_dir, scenes)

    concept_path = project_dir / _svc().CONCEPT_KIT_FILENAME
    concept = ConceptKit(
        visual_style=f"{strip_aspect_phrases(current['default_style_hint'])}, {aspect_phrase(current['aspect_ratio'])}",
        camera_composition=f"{aspect_phrase(current['aspect_ratio'])} framing",
        continuity_rules=["씬 구조 대본의 주인공 행동/카메라 지시를 씬별로 그대로 따름"],
    )
    concept_path.write_text(json.dumps(concept.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    return scenes


# ---------------------------------------------------------------------------
# 씬 단위 나레이션 생성 & 완성 미리보기 (영상 + 나레이션 + 자막)
# ---------------------------------------------------------------------------

def preview_path(project_dir: Path, scene_id: int) -> Path:
    return project_dir / _svc().SCENES_DIR_NAME / f"scene_{scene_id:02d}_preview.mp4"


def generate_scene_voice(project_dir: Path, scene_id: int, settings: AppSettings) -> Path:
    """이 씬 나레이션만 성우 음성으로 만듭니다 (scenes/scene_XX_voice.wav)."""
    scenes = _read_video_scenes(project_dir)
    target = next((sc for sc in scenes if int(sc.get("scene_id", 0)) == scene_id), None)
    if target is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")
    text = str(target.get("narration", "")).strip()
    if not text:
        raise ValueError("이 씬에 나레이션이 없습니다.")
    from app.production.project_settings import voice_signature

    vp = voice_path(project_dir, scene_id)
    _TtsSession(settings, project_dir).synthesize_scene(text, vp, target)
    scenes = _read_video_scenes(project_dir)
    for sc in scenes:
        if int(sc["scene_id"]) == scene_id:
            sc["voice_text"] = text
            sc["voice_sig"] = voice_signature(project_dir, scene=target)
            sc.pop("voice_from_video", None)  # 🧩 템플릿 목소리 → 우리 나레이션으로 교체됨
    _write_video_scenes(project_dir, scenes)

    # 구조 대본 프로젝트면 전체 나레이션 타임라인도 갱신 (아직 음성이 없는 씬은 무음)
    if uses_scene_voices(project_dir):
        rebuild_audio_timeline(project_dir)
    # 영상이 이미 있으면 미리보기도 새 음성으로 다시 만듦
    try:
        build_scene_preview(project_dir, scene_id)
    except Exception as exc:
        print(f"[Scene preview] 생략: {exc}")
    return vp


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def band_clip_path(project_dir: Path, scene_id: int) -> Path:
    """[전체 씬 합치기]용: 씬 미리보기 + 아래 띠(자막 뒤 매트)."""
    return project_dir / _svc().SCENES_DIR_NAME / f"scene_{scene_id:02d}_merge_band.mp4"


def build_scene_preview(project_dir: Path, scene_id: int, with_band: bool = False) -> Path:
    """생성된 씬 영상에 이 씬 나레이션 음성과 자막을 입혀 미리보기 mp4를 만듭니다.

    - 최종 렌더링에는 원본 영상(scene_XX_video.mp4)을 쓰므로 자막이 두 번 들어가지 않습니다.
    - 씬 카드 미리보기에는 합치기 화면의 아래 띠를 넣지 않습니다 (아래 띠는 [전체 씬 합치기] 결과에만).
    - with_band=True: [전체 씬 합치기]용으로 아래 띠를 자막 밑에 깐 버전(scene_XX_merge_band.mp4)을 만듭니다.
    """
    svc = _svc()
    from app.production.project_settings import get_frame_size
    from app.production.renderer import split_subtitles_for_shorts

    scenes = _read_video_scenes(project_dir)
    target = next((sc for sc in scenes if int(sc.get("scene_id", 0)) == scene_id), None)
    if target is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")
    scenes_dir = project_dir / svc.SCENES_DIR_NAME
    video = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
    if not video.exists() or video.stat().st_size < 1000:
        raise FileNotFoundError("이 씬의 영상이 아직 없습니다.")

    if target.get("clip_mode") == "finished":
        if with_band:
            # 완성 영상 씬은 자막을 입히지 않으므로 띠도 없음 → 일반 미리보기를 그대로 씀
            prev = preview_path(project_dir, scene_id)
            return prev if prev.exists() else _build_finished_clip_preview(project_dir, scene_id, video)
        return _build_finished_clip_preview(project_dir, scene_id, video)

    vp = voice_path(project_dir, scene_id)
    voice_dur = svc._get_audio_duration(vp) if vp.exists() else 0.0
    # 합치기 체크박스: 성우 / 자막을 넣을지 (길이·자막 시간은 성우 기준 그대로 → 다른 씬과 싱크 유지)
    use_voice = target.get("merge_voice", True) is not False
    use_subs = target.get("merge_subtitles", True) is not False
    video_dur = svc._get_audio_duration(video) or 5.0
    # 🎙️ 나레이션이 있으면 씬 길이 = 나레이션 + 여백 (영상이 더 길면 뒤를 자름, 짧으면 천천히 늘림)
    total = voice_dur + voice_pad(target) if voice_dur > 0 else video_dur
    if target.get("hold_video"):  # 🗺️ 지도·정보 카드처럼 영상 끝까지 보여 줘야 하는 씬 (나레이션이 짧아도 안 자름)
        total = max(total, video_dur)
    width, height = get_frame_size(project_dir)
    landscape = width > height

    tmp = scenes_dir / (f"_preview_band_tmp_{scene_id:02d}" if with_band else f"_preview_tmp_{scene_id:02d}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    out = band_clip_path(project_dir, scene_id) if with_band else preview_path(project_dir, scene_id)
    try:
        narration = str(target.get("narration", "")).strip()
        sub_end = voice_dur if voice_dur > 0 else total
        from app.production.subtitle_style import ass_header, ass_text, scene_subtitle_style, split_for_style

        sub_style = scene_subtitle_style(project_dir, target)  # 전체 자막 스타일 + 🎬 이 씬 효과
        # 🎬 씬별 직접 수정 자막 우선, 없으면 실제 글자 폭 기준 자연스러운 끊어쓰기
        try:
            from app.production.scene_subtitles import scene_preview_subtitles

            subs = scene_preview_subtitles(project_dir, target, sub_end) if (narration and use_subs) else []
        except Exception as exc:
            print(f"[Scene subtitles] 자동 나누기로 대체: {exc}")
            subs = split_for_style([{"text": narration, "start": 0.0, "end": sub_end}], sub_style) if (narration and use_subs) else []
        ass = ass_header(sub_style, width, height, name="Sub")
        for s in subs:
            ass.append(f"Dialogue: 0,{_ass_time(s['start'])},{_ass_time(s['end'])},Sub,,0,0,0,,{ass_text(sub_style, s['text'], width, height, s['end'] - s['start'])}")
        (tmp / "sub.ass").write_text("\n".join(ass), encoding="utf-8")

        pts = max(1.0, total / video_dur) if video_dur > 0.1 else 1.0  # 빠르게 돌리지 않음 (긴 영상은 -t 로 자름)
        vf = f"setpts={pts:.6f}*PTS," + fit_filter(project_dir, video, width, height) + ",fps=24"
        place = _place_info(project_dir, video, width, height)
        # 🎬 합치기 설정의 아래 띠(자막 뒤 반투명 매트) — 자막보다 아래 층이 되도록 자막 입히기 전에 그림
        band_sig = ""
        if subs and with_band:
            try:
                from app.production.merge_compose import bottom_band_filter, bottom_band_sig

                band = bottom_band_filter(project_dir, width, height)
                if band:
                    vf += "," + band
                    band_sig = bottom_band_sig(project_dir)
            except Exception as exc:
                print(f"[Scene preview] 아래 띠 생략: {exc}")
        # 🌊 영상 원래 소리: 체크돼 있고 영상에 소리가 있으면 나레이션 밑에 섞음
        from app.production.ambient import ambient_sig, ambient_volume, ffmpeg_audio_parts, has_audio, scene_wants_ambient

        use_ambient = scene_wants_ambient(target) and has_audio(video)
        voice_in = vp if (vp.exists() and use_voice) else None
        enc = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out.resolve())]

        def _cmd(with_ambient: bool) -> tuple[list[str], list[str]]:
            if with_ambient:
                extra, audio_out = ffmpeg_audio_parts(video, voice_in, total, ambient_volume(project_dir))
                return (["ffmpeg", "-y", "-i", str(video.resolve()), *extra],
                        ["-map", "0:v:0", *audio_out, "-t", f"{total:.3f}", *enc])
            b = ["ffmpeg", "-y", "-i", str(video.resolve())]
            if voice_in is not None:
                b += ["-i", str(voice_in.resolve())]
            else:
                b += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"]
            return b, ["-map", "0:v:0", "-map", "1:a:0", "-af", "apad", "-t", f"{total:.3f}", *enc]

        base, tail = _cmd(use_ambient)

        # 1차: 자막 포함 (상대 경로로 ass 지정 → Windows 경로 이스케이프 문제 회피)
        has_subs = bool(subs)
        sub_error = ""
        from app.production.subtitle_style import ass_filter

        res = subprocess.run(base + ["-vf", vf + "," + ass_filter("sub.ass", tmp)] + tail, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp))
        if res.returncode != 0 and use_ambient:
            # 원래 소리 섞기 실패(오래된 FFmpeg 등) → 원래 소리 없이 다시
            print(f"[Scene preview] 원래 소리 섞기 실패 -> 나레이션만: {res.stderr[-300:]}")
            use_ambient = False
            base, tail = _cmd(False)
            res = subprocess.run(base + ["-vf", vf + "," + ass_filter("sub.ass", tmp)] + tail, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp))
        if res.returncode != 0:
            # 자막 필터 실패(폰트/라이브러리) 시 자막 없이라도 미리보기 생성
            print(f"[Scene preview] 자막 입히기 실패 -> 자막 없이 생성: {res.stderr[-400:]}")
            sub_error = res.stderr[-300:]
            has_subs = False
            res2 = subprocess.run(base + ["-vf", vf] + tail, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp))
            if res2.returncode != 0:
                raise RuntimeError(f"미리보기 생성 실패: {res2.stderr[-600:]}")
        # 🔊 효과음: 대사 속 단어 시각에 맞춰 섞음 (실패해도 미리보기는 그대로)
        sfx_n, sfx_sig_v = 0, ""
        if target.get("sfx"):
            try:
                from app.core.settings import load_settings
                from app.production.sfx import apply_to_clip

                try:
                    app_settings = load_settings()
                except Exception:  # noqa: BLE001
                    app_settings = None
                sfx_n, sfx_sig_v = apply_to_clip(project_dir, project_dir.parent, target, out, total, app_settings)
            except Exception as exc:  # noqa: BLE001
                print(f"[Scene preview] 효과음 섞기 생략: {exc}")
        if with_band:
            # 합치기용 띠 버전: 어떤 띠 설정으로 만들었는지만 기록
            band_clip_path(project_dir, scene_id).with_suffix(".json").write_text(
                json.dumps({**place, "band_sig": band_sig, "has_subtitles": has_subs, "sfx_sig": sfx_sig_v}, ensure_ascii=False), encoding="utf-8"
            )
            return out
        preview_info_path(project_dir, scene_id).write_text(
            json.dumps(
                {
                    **place,
                    "has_voice": vp.exists() and use_voice,
                    "merge_voice": use_voice,
                    "merge_subtitles": use_subs,
                    "has_ambient": use_ambient,
                    "ambient_sig": ambient_sig(project_dir, target),
                    "has_subtitles": has_subs,
                    "subtitle_error": sub_error,
                    "duration": round(total, 2),
                    "fit": "voice",  # 씬 길이 = 나레이션 길이 규칙으로 만든 미리보기
                    "style_sig": json.dumps(sub_style, sort_keys=True),
                    "band_sig": band_sig,
                    "sfx_sig": sfx_sig_v,
                    "sfx_count": sfx_n,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def svc_voice_len(project_dir: Path, scene_id: int) -> float:
    vp = voice_path(project_dir, scene_id)
    return _svc()._get_audio_duration(vp) if vp.exists() else 0.0


def _place_info(project_dir: Path, media: Path, width: int, height: int) -> dict:
    """1:1 소재만: 어느 윗선에 놓았는지 기록 (위 띠가 바뀌면 다시 합치게)."""
    return {"place_y": square_top(project_dir, width, height)} if height > width and is_square(media) else {}


def preview_info_path(project_dir: Path, scene_id: int) -> Path:
    return project_dir / _svc().SCENES_DIR_NAME / f"scene_{scene_id:02d}_preview.json"


def preview_status(project_dir: Path, scene_id: int) -> dict:
    """합친 결과(미리보기)의 상태: 성우/자막 포함 여부, 영상·음성이 더 최신인지(stale)."""
    scenes_dir = project_dir / _svc().SCENES_DIR_NAME
    prev = preview_path(project_dir, scene_id)
    if not prev.exists():
        return {}
    info: dict = {}
    ip = preview_info_path(project_dir, scene_id)
    if ip.exists():
        try:
            info = json.loads(ip.read_text(encoding="utf-8"))
        except Exception:
            info = {}
    built = prev.stat().st_mtime
    stale = False
    for name in (f"scene_{scene_id:02d}_video.mp4", f"scene_{scene_id:02d}_voice.wav"):
        f = scenes_dir / name
        if f.exists() and f.stat().st_mtime > built + 1:
            stale = True
    vp = voice_path(project_dir, scene_id)
    if not vp.exists() and info.get("has_voice"):
        stale = True
    if "place_y" in info:
        from app.production.project_settings import get_frame_size

        if info["place_y"] != square_top(project_dir, *get_frame_size(project_dir)):
            stale = True  # 1:1 소재의 윗선(위 띠)이 바뀜
    # 예전 규칙(영상이 나레이션보다 길면 영상 길이 그대로)으로 만든 미리보기 → 나레이션 길이에 맞춰 다시 합침
    if not info.get("finished_clip") and info.get("has_voice") and info.get("fit") != "voice":
        try:
            if float(info.get("duration") or 0) > svc_voice_len(project_dir, scene_id) + scene_pad(project_dir, scene_id) + 0.3:
                stale = True
        except Exception:
            pass
    # 예전 방식으로 아래 띠가 구워진 미리보기 → 띠 없이 다시 합침 (아래 띠는 이제 전체 합치기에만)
    if not info.get("finished_clip") and info.get("band_sig"):
        stale = True
    # 합치기 체크박스(성우/자막)가 합친 뒤에 바뀌었으면 다시 합쳐야 함
    if not info.get("finished_clip"):
        sc = next((x for x in _read_video_scenes(project_dir) if int(x.get("scene_id", 0)) == scene_id), {})
        want_voice = sc.get("merge_voice", True) is not False
        want_subs = sc.get("merge_subtitles", True) is not False
        if info.get("merge_voice", True) != want_voice or info.get("merge_subtitles", True) != want_subs:
            stale = True
            info["merge_options_changed"] = True
        # 🌊 원래 소리 체크·볼륨이 바뀌었으면 다시 합쳐야 함 (예전 미리보기 = 원래 소리 없이 만든 것)
        try:
            from app.production.ambient import ambient_sig, has_audio

            video_f = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
            if video_f.exists() and has_audio(video_f) and info.get("ambient_sig", "off") != ambient_sig(project_dir, sc):
                stale = True
                info["merge_options_changed"] = True
        except Exception:
            pass
    # 🔊 효과음이 바뀌었으면 다시 합쳐야 함 (효과음·단어 시각·크기·파일)
    if not info.get("finished_clip"):
        try:
            from app.production.sfx import resolve, sfx_sig

            sc_now = next((x for x in _read_video_scenes(project_dir) if int(x.get("scene_id", 0)) == scene_id), {})
            if info.get("sfx_sig", "") != sfx_sig(project_dir.parent, resolve(project_dir, sc_now)):
                stale = True
                info["merge_options_changed"] = True
        except Exception:
            pass
    # 자막 스타일이 바뀌었으면 다시 합쳐야 함
    try:
        from app.production.subtitle_style import scene_subtitle_style

        sc_style = next((x for x in _read_video_scenes(project_dir) if int(x.get("scene_id", 0)) == scene_id), {})
        if info.get("style_sig") and info["style_sig"] != json.dumps(scene_subtitle_style(project_dir, sc_style), sort_keys=True):
            stale = True
            info["style_changed"] = True
    except Exception:
        pass
    info.pop("style_sig", None)
    info["stale"] = stale
    return info


# ---------------------------------------------------------------------------
# 성우 목소리 미리 듣기 & 씬 이미지 직접 업로드
# ---------------------------------------------------------------------------

VOICE_SAMPLE_TEXT = "안녕하세요. 오늘은 여러분이 몰랐던 놀라운 이야기를 들려드릴게요. 끝까지 보시면 생각이 완전히 바뀔 거예요."


def generate_voice_sample(
    project_dir: Path,
    settings: AppSettings,
    voice: str | None = None,
    instructions: str | None = None,
    text: str | None = None,
    speed: float | None = None,
) -> str:
    """선택한 목소리/톤으로 짧은 샘플을 만들어 scenes/voice_sample_<voice>.wav 로 저장하고 파일명을 돌려줍니다."""
    from app.production.project_settings import normalize_tts_voice

    session = _TtsSession(settings, project_dir)
    session.engine = "openai"
    v = normalize_tts_voice(voice or session.voice)
    name = f"voice_sample_{v}.wav"
    out = project_dir / _svc().SCENES_DIR_NAME / name
    session.synthesize((text or "").strip() or VOICE_SAMPLE_TEXT, out, voice=v, instructions=instructions, speed=speed)
    return name


def save_uploaded_scene_image(project_dir: Path, scene_id: int, kind: str, data_url: str) -> Path:
    """data URL 이미지를 씬 시작 이미지(start) 또는 오프닝 이미지(opening)로 저장합니다.

    시작 이미지를 바꾸면 그 이미지로 만든 영상/마지막 프레임/미리보기는 지웁니다.
    """
    import base64
    import io

    from PIL import Image

    if kind not in ("start", "opening"):
        raise ValueError("kind 는 start 또는 opening 이어야 합니다.")
    if not any(int(sc.get("scene_id", 0)) == scene_id for sc in _read_video_scenes(project_dir)):
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")
    raw = data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url
    try:
        img = Image.open(io.BytesIO(base64.b64decode(raw)))
        img.load()
    except Exception as exc:
        raise ValueError("이미지 파일을 읽을 수 없습니다. (png / jpg / webp)") from exc
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    scenes_dir = project_dir / _svc().SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)
    out = scenes_dir / f"scene_{scene_id:02d}_{kind}.png"
    img.save(out, format="PNG")
    if kind == "start":
        for suffix in ("video.mp4", "final.png", "preview.mp4", "preview.json"):
            stale = scenes_dir / f"scene_{scene_id:02d}_{suffix}"
            if stale.exists():
                stale.unlink()
    # 오프닝은 다음 [비디오 생성] 때 첫 프레임으로 쓰임 (기존 영상은 그대로 둠)
    return out


def delete_uploaded_opening(project_dir: Path, scene_id: int) -> None:
    p = project_dir / _svc().SCENES_DIR_NAME / f"scene_{scene_id:02d}_opening.png"
    if p.exists():
        p.unlink()


# ---------------------------------------------------------------------------
# 🎬 전체 씬 합치기: 씬 1 ~ 마지막 씬의 완성 미리보기(영상+성우+자막)를 한 개의 mp4로
# ---------------------------------------------------------------------------

MERGED_FILENAME = "all_scenes_merged.mp4"


def merged_path(project_dir: Path) -> Path:
    return project_dir / _svc().SCENES_DIR_NAME / MERGED_FILENAME


def _still_clip(project_dir: Path, scene_id: int, image: Path, out: Path) -> None:
    """영상이 없는 씬: 시작 이미지 + 성우 + 자막으로 정지 화면 클립을 만듭니다 (preview 경로에 저장)."""
    svc = _svc()
    from app.production.project_settings import get_frame_size

    vp = voice_path(project_dir, scene_id)
    dur = (svc._get_audio_duration(vp) + scene_pad(project_dir, scene_id)) if vp.exists() else 3.0
    width, height = get_frame_size(project_dir)
    tmp_video = out.with_name(f"_still_{scene_id:02d}.mp4")
    _ffmpeg([
        "-loop", "1", "-i", str(image.resolve()), "-t", f"{dur:.3f}",
        "-vf", fit_filter(project_dir, image, width, height) + ",fps=24",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_video.resolve()),
    ])
    video = project_dir / svc.SCENES_DIR_NAME / f"scene_{scene_id:02d}_video.mp4"
    shutil.move(str(tmp_video), str(video))
    try:
        build_scene_preview(project_dir, scene_id)
    finally:
        # 정지 화면은 임시: 진짜 비디오로 착각하지 않게 지움
        if video.exists():
            video.unlink()


def _band_clip_for_merge(project_dir: Path, scene_id: int, band_sig: str) -> Path:
    """합치기용 띠 버전을 (필요할 때만 새로) 만들어 경로를 돌려줌. 자막 없는 씬은 띠 없이 미리보기 그대로."""
    prev = preview_path(project_dir, scene_id)
    bp = band_clip_path(project_dir, scene_id)
    info: dict = {}
    try:
        info = json.loads(bp.with_suffix(".json").read_text(encoding="utf-8"))
    except Exception:
        info = {}
    fresh = bp.exists() and prev.exists() and bp.stat().st_mtime + 1 >= prev.stat().st_mtime
    try:  # 🔊 씬 미리보기와 효과음·배치가 다르면 새로
        prev_info = json.loads(preview_info_path(project_dir, scene_id).read_text(encoding="utf-8"))
    except Exception:
        prev_info = {}
    same_as_prev = info.get("sfx_sig", "") == prev_info.get("sfx_sig", "") and info.get("place_y") == prev_info.get("place_y")
    if not (fresh and info.get("band_sig") == band_sig and same_as_prev):
        build_scene_preview(project_dir, scene_id, with_band=True)
        try:
            info = json.loads(bp.with_suffix(".json").read_text(encoding="utf-8"))
        except Exception:
            info = {}
    if bp.exists() and info.get("has_subtitles"):
        return bp
    return prev


def _join_clips(clips: list[Path], secs: list[float], out: Path, settings: dict) -> float:
    """씬 클립 이어 붙이기. 🎞️ 전환 효과가 있으면 xfade/acrossfade 로 겹쳐서 (반환 = 경계마다 겹친 초, 없으면 0)."""
    from app.production.merge_compose import transition_names

    inputs: list[str] = []
    chains: list[str] = []
    for i, clip in enumerate(clips):
        inputs += ["-i", str(clip.resolve())]
        chains.append(f"[{i}:v:0]setsar=1,fps=24,format=yuv420p[v{i}];[{i}:a:0]aresample=44100,aformat=channel_layouts=stereo[a{i}]")
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out.resolve())]

    def plain() -> float:
        joined = "".join(f"[v{i}][a{i}]" for i in range(len(clips)))
        fc = ";".join(chains) + f";{joined}concat=n={len(clips)}:v=1:a=1[v][a]"
        _ffmpeg(inputs + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]"] + enc)
        return 0.0

    names = transition_names(settings, len(clips) - 1)
    if not names:
        return plain()
    d = float((settings.get("transition") or {}).get("seconds", 0.35))
    d = round(max(0.1, min(d, min(secs) / 3.0)), 3)  # 아주 짧은 씬은 전환도 짧게
    parts = list(chains)
    vprev, aprev, offset = "v0", "a0", 0.0
    for i in range(1, len(clips)):
        offset += secs[i - 1] - d
        vo, ao = f"vx{i}", f"ax{i}"
        parts.append(f"[{vprev}][v{i}]xfade=transition={names[i - 1]}:duration={d}:offset={offset:.3f}[{vo}]")
        parts.append(f"[{aprev}][a{i}]acrossfade=d={d}:c1=tri:c2=tri[{ao}]")
        vprev, aprev = vo, ao
    try:
        _ffmpeg(inputs + ["-filter_complex", ";".join(parts), "-map", f"[{vprev}]", "-map", f"[{aprev}]"] + enc)
        return d
    except Exception as exc:  # 오래된 ffmpeg 에 없는 전환 → 효과 없이
        print(f"[Merge] 전환 효과 생략 ({exc})")
        return plain()


def _progress(project_dir: Path, label: str, ratio: float) -> None:
    """📊 합치기 진행 상황을 scenes/_progress.json 에 남김 (일정 달력에서 실시간으로 봄)."""
    import json, time
    f = project_dir / "scenes" / "_progress.json"
    f.write_text(json.dumps({"label": label, "pct": round(ratio * 100), "at": time.time()}, ensure_ascii=False), "utf-8")


def merge_all_scenes(project_dir: Path, use_still_for_missing: bool = True) -> dict:
    """씬 1 ~ 마지막 씬을 순서대로 이어 붙여 scenes/all_scenes_merged.mp4 를 만듭니다.

    - 씬별 합친 결과(미리보기)가 없거나 영상/성우가 바뀌었으면 먼저 그 씬을 다시 합칩니다.
    - 영상이 없는 씬은 시작 이미지 정지 화면으로 채웁니다 (둘 다 없으면 오류).
    """
    svc = _svc()
    from app.production.merge_compose import (apply_title_overlay, emphasis_events, emphasis_sig, merge_plan_ids, overlay_needed, read_settings,
                                              settings_sig, transition_sig)

    all_scenes = {int(sc.get("scene_id", 0)): sc for sc in _read_video_scenes(project_dir)}
    if not all_scenes:
        raise ValueError("씬이 없습니다.")
    from app.production.merge_compose import bottom_band_sig

    want_band = bottom_band_sig(project_dir)
    # 🎬 합치기 화면에서 고른 씬만, 고른 순서대로 (설정이 없으면 전체 씬 대본 순서)
    order_ids = [i for i in merge_plan_ids(project_dir) if i in all_scenes]
    if not order_ids:
        raise ValueError("합칠 씬을 하나 이상 선택해 주세요.")
    scenes = [all_scenes[i] for i in order_ids]
    scenes_dir = project_dir / svc.SCENES_DIR_NAME
    clips: list[Path] = []
    report: list[dict] = []
    missing: list[int] = []
    steps = len(scenes) + 3  # 📊 진행률: 씬마다 + 이어 붙이기·제목·모션 카드
    for i, sc in enumerate(scenes):
        sid = int(sc["scene_id"])
        _progress(project_dir, f"씬 {sid} 준비 ({i + 1}/{len(scenes)})", i / steps)
        video = scenes_dir / f"scene_{sid:02d}_video.mp4"
        start = scenes_dir / f"scene_{sid:02d}_start.png"
        prev = preview_path(project_dir, sid)
        if video.exists() and video.stat().st_size > 1000:
            if not prev.exists() or preview_status(project_dir, sid).get("stale"):
                build_scene_preview(project_dir, sid)
            report.append({"scene_id": sid, "source": "video"})
            # 🎬 아래 띠(자막 뒤 매트)는 전체 합치기 결과에만: 띠를 깐 합치기용 버전을 씀
            if want_band and sc.get("clip_mode") != "finished":
                clips.append(_band_clip_for_merge(project_dir, sid, want_band))
                continue
        elif use_still_for_missing and start.exists():
            # 정지 화면 클립은 매번 새로 (시작 이미지/성우가 바뀌었을 수 있음)
            _still_clip(project_dir, sid, start, prev)
            report.append({"scene_id": sid, "source": "still"})
        else:
            missing.append(sid)
            continue
        clips.append(prev)
    if missing:
        raise ValueError(
            "영상도 시작 이미지도 없는 씬이 있어 합칠 수 없습니다: "
            + ", ".join(f"Scene {m}" for m in missing)
        )

    root = svc.find_repo_root()
    try:
        fin = json.loads((project_dir / "finish.json").read_text(encoding="utf-8"))
    except Exception:
        fin = {}
    # 📺 채널 엔딩(finish.json "ending")을 맨 끝에 자동으로 (엔딩을 이미 씬으로 넣었으면 그대로)
    ending = root / fin["ending"] if fin.get("ending") else None
    if ending and ending.exists():
        last = scenes_dir / f"scene_{int(scenes[-1]['scene_id']):02d}_video.mp4"
        if not (last.exists() and last.stat().st_size == ending.stat().st_size):
            # 📐 세로 엔딩을 가로(16:9) 영상에 붙일 땐 흐린 배경 위 가운데로 맞춘 사본
            from app.production.placement import clip_for_frame
            from app.production.project_settings import get_frame_size

            fw, fh = get_frame_size(project_dir)
            clips.append(clip_for_frame(ending, fw, fh, scenes_dir / f"_ending_{fw}x{fh}.mp4"))
            report.append({"scene_id": 0, "source": "channel_ending"})

    out = merged_path(project_dir)
    tmp_out = out.with_name("_merging.mp4")
    merge_settings0 = read_settings(project_dir)
    clip_secs = [svc._get_audio_duration(c) for c in clips]
    _progress(project_dir, "씬 이어 붙이기 (전환 효과)", len(scenes) / steps)
    overlap = _join_clips(clips, clip_secs, tmp_out, merge_settings0)
    # ✨ 씬별 화면 강조 문구: 씬마다 그 씬이 나오는 동안만 (전환 효과로 겹친 만큼 앞당김)
    emph_secs = [c - overlap for c in clip_secs[:-1]] + clip_secs[-1:] if overlap else clip_secs
    emph = emphasis_events(scenes, emph_secs)
    # 🏷️ 대제목 + 위 띠 + 강조 문구 (설정했을 때만)
    duration = svc._get_audio_duration(tmp_out)
    titled = tmp_out.with_name("_merging_title.mp4")
    _progress(project_dir, "대제목·자막 얹기", (len(scenes) + 1) / steps)
    has_title = apply_title_overlay(project_dir, tmp_out, titled, duration, emphasis=emph)
    if has_title:
        tmp_out.unlink(missing_ok=True)
        tmp_out = titled
    # 🏷️ 씬별 모션 카드 (장소·인물·슬로건) — 맨 위 층
    from app.production.motion_cards import apply_cards, card_events, cards_sig

    carded = tmp_out.with_name("_merging_cards.mp4")
    _progress(project_dir, "모션 카드 얹기", (len(scenes) + 2) / steps)
    if apply_cards(project_dir, tmp_out, carded, duration, card_events(scenes, emph_secs)):
        tmp_out.unlink(missing_ok=True)
        tmp_out = carded
    # 🎵 마무리 (기본 규칙): BGM(나레이션 때 자동으로 줄임) + 채널 마무리(finish.json: 워터마크·전환 효과음) + 아이폰·아이패드 재생 형식
    # BGM: 프로젝트 bgm.mp3 > 채널 곡(finish.json "bgm") > 기본 곡
    bgm_paths = [project_dir / "bgm.mp3", root / fin["bgm"] if fin.get("bgm") else None, root / "assets/bgm/channel_bgm.mp3"]
    bgm = next((p for p in bgm_paths if p and p.exists()), None)
    wm = root / fin["watermark"] if fin.get("watermark") and (root / fin["watermark"]).exists() else None
    cuts, t = [], 0.0
    for c in emph_secs[:-1]:
        t += c
        cuts.append(t)
    _progress(project_dir, "BGM·효과음·워터마크", (len(scenes) + 2.5) / steps)
    args, fc, mix, n = ["-i", str(tmp_out)], [], ["[v0]"], 1
    fc.append("[0:a]asplit[v0][sc]")
    if bgm:
        args += ["-stream_loop", "-1", "-i", str(bgm)]
        fc.append(f"[{n}:a]volume=0.22,afade=t=out:st={max(duration - 1.5, 0):.2f}:d=1.5[b];[b][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[bd]")
        mix.append("[bd]"); n += 1
    else:
        fc.append("[sc]anullsink")
    if fin.get("whoosh") and (root / "assets/sfx/whoosh.wav").exists():
        for j, c in enumerate(cuts):
            args += ["-i", str(root / "assets/sfx/whoosh.wav")]
            fc.append(f"[{n}:a]volume=0.8,adelay={int(max(c - 0.35, 0) * 1000)}:all=1[w{j}]")
            mix.append(f"[w{j}]"); n += 1
    fc.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    if wm:
        args += ["-i", str(wm)]
        from app.production.project_settings import get_frame_size

        fw, fh = get_frame_size(project_dir)
        wm_xy = "40:140" if fh > fw else "W-w-50:40"  # 세로: 왼쪽 위(기존 그대로) · 가로: 방송 로고처럼 오른쪽 위
        fc.append(f"[0:v][{n}:v]overlay={wm_xy}[wv];[wv]scale=out_range=tv,format=yuv420p[v]")
    else:
        fc.append("[0:v]scale=out_range=tv,format=yuv420p[v]")
    done = tmp_out.with_name("_merging_final.mp4")
    _ffmpeg([*args, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
             "-color_range", "tv", "-movflags", "+faststart", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{duration:.3f}", str(done)])
    tmp_out.unlink(missing_ok=True)
    tmp_out = done
    shutil.move(str(tmp_out), str(out))
    _progress(project_dir, "합치기 완료", 1.0)
    merge_settings = read_settings(project_dir)
    info = {
        "scenes": report,
        "scene_count": len(clips),
        "order": order_ids,
        "excluded": sorted(set(all_scenes) - set(order_ids)),
        "has_title": has_title,
        "settings_sig": settings_sig(merge_settings) if overlay_needed(merge_settings) else "",
        "band_sig": want_band,
        "emphasis_sig": emphasis_sig(scenes),
        "has_emphasis": bool(emph),
        "cards_sig": cards_sig(scenes),
        "transition_sig": transition_sig(merge_settings),
        "still_scenes": [r["scene_id"] for r in report if r["source"] == "still"],
        "duration": round(svc._get_audio_duration(out), 2),
    }
    (scenes_dir / "all_scenes_merged.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def merged_status(project_dir: Path) -> dict:
    out = merged_path(project_dir)
    if not out.exists():
        return {}
    info: dict = {}
    ip = out.with_name("all_scenes_merged.json")
    if ip.exists():
        try:
            info = json.loads(ip.read_text(encoding="utf-8"))
        except Exception:
            info = {}
    built = out.stat().st_mtime
    scenes_dir = out.parent
    stale = False
    try:
        from app.production.merge_compose import merge_plan_ids, overlay_needed, read_settings, settings_sig

        ids = merge_plan_ids(project_dir)
        ms = read_settings(project_dir)
        want_sig = settings_sig(ms) if overlay_needed(ms) else ""
        if info.get("order") is not None and info.get("order") != ids:
            stale = True  # 고른 씬이나 순서가 바뀜
        if info.get("settings_sig", "") != want_sig:
            stale = True  # 대제목·위 띠 설정이 바뀜
        from app.production.merge_compose import emphasis_sig

        all_sc = {int(sc.get("scene_id", 0)): sc for sc in _read_video_scenes(project_dir)}
        if info.get("emphasis_sig", "") != emphasis_sig([all_sc[i] for i in ids if i in all_sc]):
            stale = True  # 씬별 강조 문구가 바뀜
        from app.production.motion_cards import cards_sig

        if info.get("cards_sig", "") != cards_sig([all_sc[i] for i in ids if i in all_sc]):
            stale = True  # 씬별 모션 카드가 바뀜
        from app.production.merge_compose import bottom_band_sig

        if info.get("band_sig", "") != bottom_band_sig(project_dir):
            stale = True  # 아래 띠 설정이 바뀜
        from app.production.merge_compose import transition_sig

        if info.get("transition_sig", "") != transition_sig(ms):
            stale = True  # 씬 전환 효과가 바뀜
    except Exception:
        ids = [int(sc.get("scene_id", 0)) for sc in _read_video_scenes(project_dir)]
    if info.get("order") is None and info.get("scene_count") is not None and info.get("scene_count") != len(ids):
        stale = True
    for sid in ids:
        for name in (f"scene_{sid:02d}_video.mp4", f"scene_{sid:02d}_voice.wav", f"scene_{sid:02d}_preview.mp4"):
            f = scenes_dir / name
            if f.exists() and f.stat().st_mtime > built + 1:
                stale = True
        if preview_path(project_dir, sid).exists() and preview_status(project_dir, sid).get("stale"):
            stale = True
    info["stale"] = stale
    return info


def render_subtitle_sample(project_dir: Path, text: str | None = None, scene_id: int | None = None) -> str:
    """현재 자막 스타일을 실제 FFmpeg(libass)로 씬 이미지 위에 입혀 scenes/subtitle_sample.png 로 저장합니다."""
    svc = _svc()
    from app.production.project_settings import get_frame_size
    from app.production.subtitle_style import ass_header, read_subtitle_style

    width, height = get_frame_size(project_dir)
    style = read_subtitle_style(project_dir)
    scenes_dir = project_dir / svc.SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)
    bg: Path | None = None
    ids = [scene_id] if scene_id else [int(sc.get("scene_id", 0)) for sc in _read_video_scenes(project_dir)]
    for sid in ids:
        for name in (f"scene_{sid:02d}_start.png", f"scene_{sid:02d}_final.png"):
            if (scenes_dir / name).exists():
                bg = scenes_dir / name
                break
        if bg:
            break
    sample = (text or "").strip()
    if not sample:
        first = next((str(sc.get("narration", "")).strip() for sc in _read_video_scenes(project_dir) if str(sc.get("narration", "")).strip()), "")
        sample = first or "자막은 이렇게 보여요"
    from app.production.subtitle_style import ass_text, split_for_style

    sample = split_for_style([{"text": sample, "start": 0.0, "end": 5.0}], style)[0]["text"]
    tmp = scenes_dir / "_subtitle_sample_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    out = scenes_dir / "subtitle_sample.png"
    try:
        ass = ass_header(style, width, height, name="Sub")
        ass.append(f"Dialogue: 0,0:00:00.00,0:00:05.00,Sub,,0,0,0,,{ass_text(style, sample, width, height)}")
        (tmp / "sub.ass").write_text("\n".join(ass), encoding="utf-8")
        fit = fit_filter(project_dir, bg, width, height)
        if bg is not None:
            src = ["-i", str(bg.resolve())]
        else:
            src = ["-f", "lavfi", "-i", f"color=c=0x334155:s={width}x{height}"]
        from app.production.subtitle_style import ass_filter

        res = subprocess.run(
            ["ffmpeg", "-y", *src, "-vf", fit + "," + ass_filter("sub.ass", tmp), "-frames:v", "1", str(out.resolve())],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp),
        )
        if res.returncode != 0:
            raise RuntimeError(f"자막 샘플 생성 실패 (폰트 확인): {res.stderr[-400:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out.name


# ---------------------------------------------------------------------------
# ➕ 씬 추가 · 📤 완성 영상 업로드 · 📚 자주 쓰는 씬(라이브러리)
# ---------------------------------------------------------------------------

def _has_audio_stream(path: Path) -> bool:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return bool(res.stdout.strip())


def _build_finished_clip_preview(project_dir: Path, scene_id: int, video: Path) -> Path:
    """완성 영상 씬: 나레이션·자막 없이 영상 자체 소리를 그대로 쓰고 화면 크기만 맞춥니다."""
    svc = _svc()
    from app.production.project_settings import get_frame_size

    width, height = get_frame_size(project_dir)
    out = preview_path(project_dir, scene_id)
    dur = svc._get_audio_duration(video) or 3.0
    vf = fit_filter(project_dir, video, width, height) + ",fps=24"
    args = ["-i", str(video.resolve())]
    if _has_audio_stream(video):
        maps = ["-map", "0:v:0", "-map", "0:a:0"]
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        maps = ["-map", "0:v:0", "-map", "1:a:0"]
    tmp_out = out.with_name(f"_preview_tmp_{scene_id:02d}.mp4")
    _ffmpeg(args + ["-vf", vf, *maps, "-t", f"{dur:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", str(tmp_out.resolve())])
    shutil.move(str(tmp_out), str(out))
    preview_info_path(project_dir, scene_id).write_text(
        json.dumps({**_place_info(project_dir, video, width, height), "has_voice": False, "has_subtitles": False, "finished_clip": True, "duration": round(dur, 2)}, ensure_ascii=False),
        encoding="utf-8",
    )
    return out


def _save_structured(project_dir: Path, scenes: list) -> None:
    """씬 목록을 최종 대본(final_script.md)으로 저장합니다 (되돌리기 기록 유지)."""
    from app.scripts.files import read_script_state, write_final_script_state
    from app.scripts.generation import build_final_script_state
    from app.scripts.structured import format_structured_script

    text = format_structured_script(scenes)
    current = read_script_state(project_dir)
    candidate_id = current.final_source or (current.selected_candidate.candidate_id if current.selected_candidate else "manual")
    state = build_final_script_state(candidate_id, current.feedback, text, current.final_title)
    write_final_script_state(project_dir, state)


_SCRIPT_FILES = ("final_script.md", "final_script_state.json")


def _snapshot_script(project_dir: Path) -> dict[str, bytes | None]:
    return {name: ((project_dir / name).read_bytes() if (project_dir / name).exists() else None) for name in _SCRIPT_FILES}


def _restore_script(project_dir: Path, snap: dict[str, bytes | None]) -> None:
    for name, data in snap.items():
        path = project_dir / name
        try:
            if data is None:
                if path.exists():
                    path.unlink()
            else:
                path.write_bytes(data)
        except Exception as exc:
            print(f"[Script restore] {name} 복구 실패: {exc}")


def _clean_scene_title(title: str) -> str:
    """제목에 섞인 길이 표기("(6초)", "| 6초")·씬 머리말("씬 3.")을 떼어 대본 형식이 꼬이지 않게."""
    t = " ".join(str(title or "").split())
    t = re.sub(r"^(?:씬|scene)\s*\d+(?:\s*[-–]\s*\d+)?\s*[.:)]?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"[\(\[]?\s*\d{1,2}(?:\.\d)?\s*(?:초|s|sec|seconds?)\s*[\)\]]?", "", t, flags=re.IGNORECASE)
    t = t.replace("|", " ").strip(" -:·")
    return " ".join(t.split())[:60]


def _apply_structured_change(project_dir: Path, settings: AppSettings, scenes: list) -> None:
    """대본 저장 + 씬 카드 재구성을 한 묶음으로: 재구성이 실패하면 대본도 원래대로 되돌림."""
    snap = _snapshot_script(project_dir)
    _save_structured(project_dir, scenes)
    try:
        build_video_scenes_from_structured_script(project_dir, settings)
    except Exception as exc:
        _restore_script(project_dir, snap)
        raise RuntimeError(f"씬 구성을 바꾸지 못해 원래대로 되돌렸어요: {exc}") from exc


def _cards_only(project_dir: Path) -> bool:
    """씬 카드가 대본이 아니라 영상에서 온 프로젝트(🧩 템플릿에서 나눈 씬 등) → 대본을 거치지 않고 씬 카드만 바꿈.
    (대본으로 다시 구성하면 나눠 둔 템플릿 씬이 지워지므로)"""
    return any(sc.get("video_source") == "template" for sc in _read_video_scenes(project_dir))


def _shift_card_files(project_dir: Path, renumber: dict[int, int]) -> None:
    """scenes/scene_XX_* 파일을 새 씬 번호로 (임시 폴더를 거쳐 겹치지 않게)."""
    d = project_dir / _svc().SCENES_DIR_NAME
    if not d.exists():
        return
    stage = d / "_renumber_tmp"
    stage.mkdir(parents=True, exist_ok=True)
    moved: list[tuple[Path, int, str]] = []
    for f in list(d.glob("scene_*")):
        m = re.match(r"scene_(\d+)_(.+)$", f.name)
        if not m or int(m.group(1)) not in renumber or renumber[int(m.group(1))] == int(m.group(1)):
            continue
        dst = stage / f.name
        shutil.move(str(f), str(dst))
        moved.append((dst, int(m.group(1)), m.group(2)))
    for path, old, rest in moved:
        new = renumber[old]
        if new is None:
            removed = d / "_removed_last"
            removed.mkdir(exist_ok=True)
            shutil.move(str(path), str(removed / path.name))
        else:
            shutil.move(str(path), str(d / f"scene_{new:02d}_{rest}"))
    shutil.rmtree(stage, ignore_errors=True)
    _renumber_final_clips(project_dir, {k: v for k, v in renumber.items() if v is not None})


def _cards_insert(project_dir: Path, settings: AppSettings, pos: int, title: str, duration: float, narration: str,
                  character_action: str, camera_action: str) -> int:
    from app.scripts.structured import _clamp_duration

    cards = sorted(_read_video_scenes(project_dir), key=lambda x: int(x.get("scene_id", 0)))
    pos = max(0, min(len(cards), pos))
    renumber = {int(sc["scene_id"]): (i + 2 if i >= pos else i + 1) for i, sc in enumerate(cards)}
    _shift_card_files(project_dir, renumber)
    for sc in cards:
        sc["scene_id"] = renumber[int(sc["scene_id"])]
    dur = _clamp_duration(duration or 5.0)
    new = {"scene_id": pos + 1, "title": _clean_scene_title(title) or "새 씬", "narration": " ".join(narration.split()),
           "character_action": " ".join(character_action.split()), "camera_action": " ".join(camera_action.split()),
           "start_image_prompt": "", "video_prompt": "", "video_duration": dur, "target_duration": dur}
    try:
        img, vid = generate_prompts_for_scenes(project_dir, [new], settings)[pos + 1]
        new["start_image_prompt"], new["video_prompt"] = img, vid
    except Exception as exc:  # 프롬프트는 씬 카드에서 다시 만들 수 있음
        print(f"[Scene insert] 프롬프트 생략: {exc}")
    cards.insert(pos, new)
    _retime(cards)
    _write_video_scenes(project_dir, cards)
    try:
        rebuild_audio_timeline(project_dir)
    except Exception as exc:
        print(f"[Scene insert] 나레이션 타임라인 생략: {exc}")
    return pos + 1


def _cards_delete(project_dir: Path, scene_id: int) -> None:
    cards = sorted(_read_video_scenes(project_dir), key=lambda x: int(x.get("scene_id", 0)))
    if len(cards) <= 1:
        raise ValueError("마지막 남은 씬은 지울 수 없어요.")
    if not any(int(sc["scene_id"]) == int(scene_id) for sc in cards):
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")
    keep = [sc for sc in cards if int(sc["scene_id"]) != int(scene_id)]
    renumber: dict[int, int | None] = {int(scene_id): None}
    for i, sc in enumerate(keep):
        renumber[int(sc["scene_id"])] = i + 1
    shutil.rmtree(project_dir / _svc().SCENES_DIR_NAME / "_removed_last", ignore_errors=True)
    _shift_card_files(project_dir, renumber)
    for sc in keep:
        sc["scene_id"] = renumber[int(sc["scene_id"])]
    _retime(keep)
    _write_video_scenes(project_dir, keep)
    try:
        rebuild_audio_timeline(project_dir)
    except Exception as exc:
        print(f"[Scene delete] 나레이션 타임라인 생략: {exc}")


def insert_scene(
    project_dir: Path,
    settings: AppSettings,
    *,
    after_scene_id: int | None,
    title: str = "",
    duration: float = 5.0,
    narration: str = "",
    character_action: str = "",
    camera_action: str = "",
) -> int:
    """after_scene_id 다음(없으면 맨 끝)에 새 씬을 넣고 씬 카드를 다시 구성합니다. 새 씬 번호를 돌려줍니다.

    대본 저장과 씬 재구성 중 하나라도 실패하면 둘 다 원래대로 되돌립니다 (예전에는 대본에만 씬이 들어가
    화면에는 안 보이고, 다시 누르면 같은 씬이 두 번 들어갔음).
    """
    from app.scripts.structured import StructuredScene, _clamp_duration

    if not (narration.strip() or character_action.strip() or camera_action.strip()):
        raise ValueError("나레이션 · 이미지용 · 영상용 중 하나는 입력해 주세요.")
    if _cards_only(project_dir):
        cards = _read_video_scenes(project_dir)
        pos = len(cards) if after_scene_id is None else int(after_scene_id)
        return _cards_insert(project_dir, settings, pos, title, duration, narration, character_action, camera_action)
    scenes = load_structured_scenes(project_dir)
    if not scenes:
        raise ValueError("씬 구조 대본이 있어야 씬을 추가할 수 있어요.")
    pos = len(scenes) if after_scene_id is None else max(0, min(len(scenes), int(after_scene_id)))
    new = StructuredScene(
        scene_number=pos + 1,
        title=_clean_scene_title(title) or "새 씬",
        duration=_clamp_duration(duration or 5.0),
        narration=" ".join(narration.split()),
        character_action=" ".join(character_action.split()),
        camera_action=" ".join(camera_action.split()),
    )
    scenes.insert(pos, new)
    _apply_structured_change(project_dir, settings, scenes)
    return pos + 1


def delete_scene(project_dir: Path, settings: AppSettings, scene_id: int) -> None:
    """씬 하나를 대본과 씬 카드에서 지웁니다. 지운 씬의 이미지·영상은 scenes/_removed_last/ 에 한 번 보관됩니다."""
    if _cards_only(project_dir):
        _cards_delete(project_dir, scene_id)
        return
    scenes = load_structured_scenes(project_dir)
    if not scenes:
        raise ValueError("씬 구조 대본이 있어야 씬을 지울 수 있어요.")
    if len(scenes) <= 1:
        raise ValueError("마지막 남은 씬은 지울 수 없어요.")
    idx = int(scene_id) - 1
    if idx < 0 or idx >= len(scenes):
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")
    del scenes[idx]
    _apply_structured_change(project_dir, settings, scenes)


def save_scene_clip(project_dir: Path, scene_id: int, src: Path, finished: bool, clip_name: str = "") -> None:
    """업로드한 영상을 이 씬의 영상으로 교체합니다.

    finished=True  : 완성 영상 (자체 소리 유지, 나레이션·자막 안 입힘) — 구독·좋아요 엔딩 같은 고정 씬
    finished=False : 화면만 교체 (합칠 때 이 씬 나레이션·자막을 입힘)
    """
    svc = _svc()
    scenes = _read_video_scenes(project_dir)
    target = next((sc for sc in scenes if int(sc.get("scene_id", 0)) == scene_id), None)
    if target is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")
    dur = svc._get_audio_duration(src)
    if not dur or dur <= 0.2:
        raise ValueError("영상 파일을 읽을 수 없어요. (mp4 / mov / webm)")
    scenes_dir = project_dir / svc.SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)
    video = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
    tmp = scenes_dir / f"_upload_{scene_id:02d}.mp4"
    # 어떤 형식이 와도 mp4(H.264 + AAC)로 맞춰 저장
    args = ["-i", str(src.resolve()), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    args += (["-c:a", "aac", "-b:a", "192k"] if _has_audio_stream(src) else ["-an"])
    _ffmpeg(args + [str(tmp.resolve())])
    shutil.move(str(tmp), str(video))
    # 마지막 프레임 (다음 씬 앞 씬 매칭용)
    try:
        _ffmpeg(["-sseof", "-0.15", "-i", str(video.resolve()), "-frames:v", "1", str((scenes_dir / f"scene_{scene_id:02d}_final.png").resolve())])
    except Exception:
        pass
    for suffix in ("preview.mp4", "preview.json"):
        stale = scenes_dir / f"scene_{scene_id:02d}_{suffix}"
        if stale.exists():
            stale.unlink()

    scenes = _read_video_scenes(project_dir)
    for sc in scenes:
        if int(sc["scene_id"]) == scene_id:
            sc["clip_mode"] = "finished" if finished else "video"
            if clip_name:
                sc["clip_name"] = clip_name
            if finished:
                sc["video_duration"] = round(dur, 2)
                sc["target_duration"] = round(dur, 2)
    _retime(scenes)
    _write_video_scenes(project_dir, scenes)
    if uses_scene_voices(project_dir):
        rebuild_audio_timeline(project_dir)
    try:
        build_scene_preview(project_dir, scene_id)
    except Exception as exc:
        print(f"[Scene clip] 미리보기 생략: {exc}")


def clear_scene_clip_mode(project_dir: Path, scene_id: int) -> None:
    """완성 영상 표시를 해제합니다 (영상 파일은 그대로, 합칠 때 다시 나레이션·자막을 입힘)."""
    scenes = _read_video_scenes(project_dir)
    for sc in scenes:
        if int(sc["scene_id"]) == scene_id:
            sc.pop("clip_mode", None)
            sc.pop("clip_name", None)
    _write_video_scenes(project_dir, scenes)
    p = preview_path(project_dir, scene_id)
    if p.exists():
        p.unlink()


# 📚 자주 쓰는 씬 라이브러리 (모든 프로젝트 공용: outputs/_scene_library)

LIBRARY_DIR_NAME = "_scene_library"


def library_dir(outputs_dir: Path) -> Path:
    d = outputs_dir / LIBRARY_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_library(outputs_dir: Path) -> list[dict]:
    d = library_dir(outputs_dir)
    items: list[dict] = []
    for meta in sorted(d.glob("*.json")):
        try:
            info = json.loads(meta.read_text(encoding="utf-8"))
        except Exception:
            continue
        if (d / f"{meta.stem}.mp4").exists():
            items.append(info)
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return items


def add_to_library(outputs_dir: Path, src: Path, name: str) -> dict:
    import time
    import uuid

    svc = _svc()
    d = library_dir(outputs_dir)
    lid = uuid.uuid4().hex[:10]
    out = d / f"{lid}.mp4"
    args = ["-i", str(src.resolve()), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    args += (["-c:a", "aac", "-b:a", "192k"] if _has_audio_stream(src) else ["-an"])
    _ffmpeg(args + [str(out.resolve())])
    try:
        _ffmpeg(["-ss", "0.5", "-i", str(out.resolve()), "-frames:v", "1", "-vf", "scale=240:-2", str((d / f"{lid}.jpg").resolve())])
    except Exception:
        pass
    info = {
        "id": lid,
        "name": (name or "").strip() or "자주 쓰는 씬",
        "duration": round(svc._get_audio_duration(out) or 0.0, 2),
        "has_audio": _has_audio_stream(out),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (d / f"{lid}.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


def delete_from_library(outputs_dir: Path, lid: str) -> None:
    d = library_dir(outputs_dir)
    if not re.fullmatch(r"[0-9a-f]{6,32}", lid or ""):
        raise ValueError("잘못된 라이브러리 id")
    for ext in ("mp4", "json", "jpg"):
        p = d / f"{lid}.{ext}"
        if p.exists():
            p.unlink()


def insert_library_scene(project_dir: Path, outputs_dir: Path, settings: AppSettings, lid: str, after_scene_id: int | None) -> int:
    """라이브러리 영상을 새 씬으로 넣습니다 (완성 영상 모드)."""
    d = library_dir(outputs_dir)
    if not re.fullmatch(r"[0-9a-f]{6,32}", lid or ""):
        raise ValueError("잘못된 라이브러리 id")
    clip = d / f"{lid}.mp4"
    meta = d / f"{lid}.json"
    if not clip.exists():
        raise FileNotFoundError("라이브러리 영상을 찾을 수 없어요.")
    info = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {"name": "자주 쓰는 씬"}
    name = str(info.get("name") or "자주 쓰는 씬")
    import uuid

    new_id = insert_scene(
        project_dir,
        settings,
        after_scene_id=after_scene_id,
        title=name,
        duration=float(info.get("duration") or 5.0),
        narration="",
        character_action=f"📚 {name} (업로드한 완성 영상 · {uuid.uuid4().hex[:4]})",
        camera_action="완성 영상 그대로 사용",
    )
    save_scene_clip(project_dir, new_id, clip, finished=True, clip_name=name)
    return new_id
