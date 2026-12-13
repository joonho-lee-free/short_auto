"""프로젝트 단위 제작 설정 (화면비, 기본 비주얼 스타일).

project_dir/production_settings.json 에 저장됩니다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PRODUCTION_SETTINGS_FILENAME = "production_settings.json"

ASPECT_RATIOS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
}
DEFAULT_ASPECT_RATIO = "9:16"

IMAGE_ASPECTS = ("9:16", "1:1")  # 세로 프로젝트에서 씬 이미지를 만드는 비율
DEFAULT_IMAGE_MODEL = "nano_banana_pro"
DEFAULT_VIDEO_MODEL = "grok_video_v15_lite"

APPLIED_KEYS = ("aspect_ratio", "default_style_id", "default_style_hint", "image_model", "video_model", "world_setting")

# 🎙️ 나레이션 성우 (OpenAI gpt-4o-mini-tts)
TTS_ENGINES = ("openai", "qwen3")
DEFAULT_TTS_ENGINE = "openai"
OPENAI_TTS_MODEL = "gpt-4o-mini-tts"
OPENAI_TTS_VOICES = (
    "alloy", "ash", "ballad", "coral", "echo", "fable", "nova",
    "onyx", "sage", "shimmer", "verse", "marin", "cedar",
)
DEFAULT_TTS_VOICE = "marin"
DEFAULT_TTS_INSTRUCTIONS = (
    "한국어 유튜브 쇼츠 나레이션. 또렷하고 자신감 있는 전문 성우 톤으로, "
    "문장 끝을 흐리지 말고 핵심 단어에 힘을 주며 경쾌한 속도로 읽어 주세요."
)
# 🎙️ 말하기 속도 (음성을 만든 뒤 음높이는 그대로 빠르기만 바꿈)
DEFAULT_TTS_SPEED = 1.4
TTS_SPEED_MIN = 1.0
TTS_SPEED_MAX = 3.0
MAX_VOICE_ROLES = 12


def normalize_tts_speed(value, default: float | None = DEFAULT_TTS_SPEED) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v <= 0:
        return default
    return round(min(TTS_SPEED_MAX, max(TTS_SPEED_MIN, v)), 2)


def _ambient_volume(value) -> int:
    from app.production.ambient import DEFAULT_AMBIENT_VOLUME, normalize_ambient_volume

    return DEFAULT_AMBIENT_VOLUME if value is None else normalize_ambient_volume(value)


def normalize_voice_roles(raw) -> list[dict]:
    """🎭 목소리 역할 목록: [{id, name, voice, speed, instructions}] (예: 나레이터, 여주, 남주)."""
    out: list[dict] = []
    seen: set[str] = set()
    if not isinstance(raw, list):
        return out
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            continue
        name = re.sub(r"\s+", " ", str(r.get("name") or "")).strip()[:20]
        if not name:
            continue
        rid = re.sub(r"[^A-Za-z0-9_-]", "", str(r.get("id") or ""))[:24] or f"role{i + 1}"
        while rid in seen:
            rid = f"{rid}_{len(seen)}"
        seen.add(rid)
        out.append(
            {
                "id": rid,
                "name": name,
                "voice": normalize_tts_voice(r.get("voice")),
                "speed": normalize_tts_speed(r.get("speed")),
                # 비우면 프로젝트 톤 지시문을 씀
                "instructions": str(r.get("instructions") or "").strip()[:500],
            }
        )
        if len(out) >= MAX_VOICE_ROLES:
            break
    return out


def _subtitle_style(raw) -> dict:
    from app.production.subtitle_style import normalize_subtitle_style

    return normalize_subtitle_style(raw)


def _project_subtitle_style(project_dir: Path, raw) -> dict:
    """이 프로젝트 자막 스타일. 기본값 그대로면(직접 저장한 적 없으면) 다른 프로젝트에서 마지막으로 저장한 스타일을 씀."""
    style = _subtitle_style(raw)
    default = _subtitle_style(None)
    if style != default:
        return style
    from app.production.shared_defaults import inherited

    def extract(d: dict):
        st = _subtitle_style(d.get("subtitle_style"))
        return st if st != default else None

    shared = inherited(project_dir, "subtitle_style", PRODUCTION_SETTINGS_FILENAME, extract)
    return _subtitle_style(shared) if isinstance(shared, dict) else style


def normalize_tts_voice(value: str | None) -> str:
    v = (value or "").strip().lower()
    return v if v in OPENAI_TTS_VOICES else DEFAULT_TTS_VOICE


DEFAULT_STYLE_ID = "vintage_anime"
DEFAULT_STYLE_HINT = (
    "Japanese vintage retro anime style, 1980s-1990s hand-drawn cel animation aesthetic, "
    "nostalgic warm film grain, hand-painted anime background, soft cel shading"
)


def normalize_aspect_ratio(value: str | None) -> str:
    value = (value or "").strip()
    return value if value in ASPECT_RATIOS else DEFAULT_ASPECT_RATIO


# 프로젝트마다 따로인 값 (이어받지 않음): 씬에 일괄 적용한 기록 · 이미지 비율(새 프로젝트는 늘 9:16)
_NOT_SHARED_KEYS = ("applied", "_from", "image_aspect", "portrait_subtitle_offset")


def _shareable(settings: dict) -> dict:
    return {k: v for k, v in settings.items() if k not in _NOT_SHARED_KEYS}


def is_customized_settings(d: dict) -> bool:
    """사용자가 직접 바꾼 제작 설정인지 (기본값 그대로인 새 프로젝트 설정은 이어받기 대상에서 뺌).

    스타일 기본 지시문은 화면이 스타일 기본값으로 자동으로 채우므로 판단에 쓰지 않음."""
    if not isinstance(d, dict) or not d:
        return False
    return any(
        (
            str(d.get("default_style_id") or DEFAULT_STYLE_ID) != DEFAULT_STYLE_ID,
            str(d.get("image_model") or DEFAULT_IMAGE_MODEL) != DEFAULT_IMAGE_MODEL,
            str(d.get("video_model") or DEFAULT_VIDEO_MODEL) != DEFAULT_VIDEO_MODEL,
            bool(str(d.get("world_setting") or "").strip()),
            bool(str(d.get("image_global_prompt") or "").strip()),
            bool(str(d.get("video_global_prompt") or "").strip()),
            normalize_tts_voice(d.get("tts_voice")) != DEFAULT_TTS_VOICE,
            d.get("tts_instructions") is not None and str(d.get("tts_instructions")) != DEFAULT_TTS_INSTRUCTIONS,
            normalize_aspect_ratio(d.get("aspect_ratio")) != DEFAULT_ASPECT_RATIO,
            normalize_tts_speed(d.get("tts_speed")) != DEFAULT_TTS_SPEED,
            bool(normalize_voice_roles(d.get("voice_roles"))),
        )
    )


def _customized_or_none(d: dict):
    return _shareable(d) if is_customized_settings(d) else None


def _last_customized_from_others(project_dir: Path) -> dict | None:
    """다른 프로젝트에서 마지막으로 직접 저장한 제작 설정 (공유값 → 없으면 직접 바꾼 프로젝트 중 가장 최근)."""
    from app.production.shared_defaults import find_latest_from_projects, get_shared

    last = get_shared(project_dir, "production_settings")
    if isinstance(last, dict) and last.get("_from") != project_dir.name and is_customized_settings(last):
        return _shareable(last)
    found = find_latest_from_projects(project_dir, PRODUCTION_SETTINGS_FILENAME, _customized_or_none)
    return found if isinstance(found, dict) else None


def _inherited_production_settings(project_dir: Path) -> dict:
    from app.production.shared_defaults import is_project

    if not is_project(project_dir):
        return {}
    return dict(_last_customized_from_others(project_dir) or {})


def list_settings_sources(project_dir: Path) -> list[dict]:
    """📥 설정을 불러올 수 있는 다른 프로젝트 목록 (최근 수정 순). 직접 바꾼 설정인지 함께 표시."""
    out: list[dict] = []
    parent = project_dir.parent
    if not parent.exists():
        return out
    for child in parent.iterdir():
        f = child / PRODUCTION_SETTINGS_FILENAME
        if not child.is_dir() or child.name == project_dir.name or not (child / "project.json").is_file() or not f.is_file():
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            meta = json.loads((child / "project.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        out.append(
            {
                "project_id": child.name,
                "project_title": str(meta.get("project_title") or child.name) if isinstance(meta, dict) else child.name,
                "default_style_id": str(d.get("default_style_id") or DEFAULT_STYLE_ID),
                "default_style_hint": str(d.get("default_style_hint") or "")[:160],
                "image_model": str(d.get("image_model") or DEFAULT_IMAGE_MODEL),
                "video_model": str(d.get("video_model") or DEFAULT_VIDEO_MODEL),
                "tts_voice": normalize_tts_voice(d.get("tts_voice")),
                "world_setting": str(d.get("world_setting") or "")[:80],
                "customized": is_customized_settings(d),
                "mtime": f.stat().st_mtime,
            }
        )
    out.sort(key=lambda x: (x["customized"], x["mtime"]), reverse=True)
    return out


def load_last_production_settings(project_dir: Path, source_project_id: str | None = None) -> bool:
    """📥 제작 설정을 이 프로젝트에 덮어씀 (씬 적용 기록은 유지). 없으면 False.

    source_project_id 를 주면 그 프로젝트 설정을, 없으면 다른 프로젝트에서 마지막으로 직접 저장한 설정을 씀."""
    if source_project_id:
        src = project_dir.parent / source_project_id
        if src.name != source_project_id or src.name == project_dir.name or not (src / "project.json").is_file():
            raise ValueError("불러올 프로젝트를 찾지 못했어요.")
        try:
            last = _shareable(json.loads((src / PRODUCTION_SETTINGS_FILENAME).read_text(encoding="utf-8")))
        except Exception as exc:
            raise ValueError("그 프로젝트에는 저장된 제작 설정이 없어요.") from exc
    else:
        last = _last_customized_from_others(project_dir)
    if not isinstance(last, dict) or not last:
        return False
    current = read_production_settings(project_dir)
    merged = {**current, **_shareable(last), "applied": current.get("applied")}
    (project_dir / PRODUCTION_SETTINGS_FILENAME).write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def read_production_settings(project_dir: Path) -> dict:
    path = project_dir / PRODUCTION_SETTINGS_FILENAME
    data: dict = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    else:
        # 🔁 새 프로젝트(아직 설정 파일 없음): 지난 프로젝트에서 마지막으로 저장한 제작 설정으로 시작
        data = _inherited_production_settings(project_dir)
    return {
        "aspect_ratio": normalize_aspect_ratio(data.get("aspect_ratio")),
        "default_style_id": str(data.get("default_style_id") or DEFAULT_STYLE_ID),
        "default_style_hint": str(data.get("default_style_hint") or DEFAULT_STYLE_HINT),
        "image_model": str(data.get("image_model") or DEFAULT_IMAGE_MODEL),
        "video_model": str(data.get("video_model") or DEFAULT_VIDEO_MODEL),
        "image_aspect": data.get("image_aspect") if data.get("image_aspect") in IMAGE_ASPECTS else "9:16",
        # 가로(16:9)로 바꿀 때 맡아 둔 세로용 자막 높이 → 세로로 돌아오면 되돌림
        "portrait_subtitle_offset": data.get("portrait_subtitle_offset") if isinstance(data.get("portrait_subtitle_offset"), (int, float)) else None,
        # 모든 씬 이미지/영상 프롬프트 뒤에 붙는 전체 지시문
        "image_global_prompt": str(data.get("image_global_prompt") or ""),
        "video_global_prompt": str(data.get("video_global_prompt") or ""),
        # 스토리 전체 배경/세계관 (예: 현대 도시, 과학 실험실) - 씬 프롬프트를 만들 때 배경으로 사용
        "world_setting": str(data.get("world_setting") or ""),
        # 비주얼 스타일 기본 지시문 (스타일 형태 + 주인공·배경 자연스럽게) - 전체 지시문 앞에 붙음
        "image_style_directive": str(data.get("image_style_directive") or ""),
        "video_style_directive": str(data.get("video_style_directive") or ""),
        "style_directive_enabled": bool(data.get("style_directive_enabled", True)),
        # 나레이션 성우 (기본: OpenAI gpt-4o-mini-tts / marin)
        "tts_engine": data.get("tts_engine") if data.get("tts_engine") in TTS_ENGINES else DEFAULT_TTS_ENGINE,
        "tts_voice": normalize_tts_voice(data.get("tts_voice")),
        "tts_instructions": str(data.get("tts_instructions") if data.get("tts_instructions") is not None else DEFAULT_TTS_INSTRUCTIONS),
        "tts_speed": normalize_tts_speed(data.get("tts_speed")),
        "voice_roles": normalize_voice_roles(data.get("voice_roles")),
        "ambient_volume": _ambient_volume(data.get("ambient_volume")),
        # 💬 자막 스타일 (위치/폰트/크기/색/외곽선/박스). 직접 바꾼 적 없으면 마지막으로 저장한 설정을 이어받음
        "subtitle_style": _project_subtitle_style(project_dir, data.get("subtitle_style")),
        # 마지막으로 [전체 씬 일괄 적용]을 눌렀을 때의 설정 (선택값과 다르면 '미반영')
        "applied": data.get("applied") if isinstance(data.get("applied"), dict) else None,
    }


def _swap_subtitle_offset(current: dict, new_aspect: str) -> None:
    """세로용 자막 높이(예: 아래 40%)는 가로 화면에선 한가운데라: 가로로 바꾸면 자동(아래 6.5%), 세로로 돌아오면 원래 값."""
    sub = dict(current["subtitle_style"])
    if new_aspect == "16:9":
        current["portrait_subtitle_offset"] = sub.get("offset_pct")
        sub["offset_pct"] = None
    else:
        sub["offset_pct"] = current.get("portrait_subtitle_offset")
        current["portrait_subtitle_offset"] = None
    current["subtitle_style"] = _subtitle_style(sub)


def write_production_settings(
    project_dir: Path,
    aspect_ratio: str | None = None,
    default_style_id: str | None = None,
    default_style_hint: str | None = None,
    image_model: str | None = None,
    video_model: str | None = None,
    image_global_prompt: str | None = None,
    video_global_prompt: str | None = None,
    world_setting: str | None = None,
    image_style_directive: str | None = None,
    video_style_directive: str | None = None,
    style_directive_enabled: bool | None = None,
    tts_engine: str | None = None,
    tts_voice: str | None = None,
    tts_instructions: str | None = None,
    subtitle_style: dict | None = None,
    mark_applied: bool = False,
    tts_speed: float | None = None,
    voice_roles: list | None = None,
    ambient_volume: int | None = None,
    image_aspect: str | None = None,
) -> dict:
    current = read_production_settings(project_dir)
    if image_aspect in IMAGE_ASPECTS:
        current["image_aspect"] = image_aspect
    if aspect_ratio is not None:
        new_aspect = normalize_aspect_ratio(aspect_ratio)
        if new_aspect != current["aspect_ratio"]:
            _swap_subtitle_offset(current, new_aspect)
        current["aspect_ratio"] = new_aspect
    if default_style_id is not None and default_style_id.strip():
        current["default_style_id"] = default_style_id.strip()
    if default_style_hint is not None and default_style_hint.strip():
        current["default_style_hint"] = default_style_hint.strip()
    if image_model is not None and image_model.strip():
        current["image_model"] = image_model.strip()
    if video_model is not None and video_model.strip():
        current["video_model"] = video_model.strip()
    # 전체 지시문은 빈 값으로 지울 수 있음
    if image_global_prompt is not None:
        current["image_global_prompt"] = image_global_prompt.strip()
    if video_global_prompt is not None:
        current["video_global_prompt"] = video_global_prompt.strip()
    if world_setting is not None:
        current["world_setting"] = world_setting.strip()
    if image_style_directive is not None:
        current["image_style_directive"] = image_style_directive.strip()
    if video_style_directive is not None:
        current["video_style_directive"] = video_style_directive.strip()
    if style_directive_enabled is not None:
        current["style_directive_enabled"] = bool(style_directive_enabled)
    if tts_engine is not None and tts_engine in TTS_ENGINES:
        current["tts_engine"] = tts_engine
    if tts_voice is not None:
        current["tts_voice"] = normalize_tts_voice(tts_voice)
    if tts_instructions is not None:
        current["tts_instructions"] = tts_instructions.strip()
    if tts_speed is not None:
        current["tts_speed"] = normalize_tts_speed(tts_speed)
    if voice_roles is not None:
        current["voice_roles"] = normalize_voice_roles(voice_roles)
    if ambient_volume is not None:
        current["ambient_volume"] = _ambient_volume(ambient_volume)
    if subtitle_style is not None:
        current["subtitle_style"] = _subtitle_style({**current["subtitle_style"], **subtitle_style})
    if mark_applied:
        current["applied"] = {k: current[k] for k in APPLIED_KEYS}
    (project_dir / PRODUCTION_SETTINGS_FILENAME).write_text(
        json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if subtitle_style is not None:
        # 🔁 다음 새 프로젝트도 이 자막 스타일로 시작
        from app.production.shared_defaults import set_shared

        set_shared(project_dir, "subtitle_style", current["subtitle_style"])
    # 🔁 다음 새 프로젝트도 이 제작 설정(스타일·세계관·모델·지시문·성우·화면비 등)으로 시작
    from app.production.shared_defaults import set_shared as _set_shared

    #    (기본값 그대로인 설정은 저장하지 않음 → 새 프로젝트의 자동 저장이 지난 설정을 덮어쓰지 않게)
    if is_customized_settings(current):
        _set_shared(project_dir, "production_settings", {**_shareable(current), "_from": project_dir.name})
    return current


def get_aspect_ratio(project_dir: Path) -> str:
    return read_production_settings(project_dir)["aspect_ratio"]


def get_image_aspect(project_dir: Path, scene: dict | None = None) -> str:
    """씬 이미지 비율: 씬 지정 > 전체 기본값. 세로(9:16) 프로젝트가 아니면 화면비 그대로."""
    cfg = read_production_settings(project_dir)
    if cfg["aspect_ratio"] != "9:16":
        return cfg["aspect_ratio"]
    own = (scene or {}).get("image_aspect")
    return own if own in IMAGE_ASPECTS else cfg["image_aspect"]


def get_frame_size(project_dir: Path) -> tuple[int, int]:
    return ASPECT_RATIOS[get_aspect_ratio(project_dir)]


def aspect_phrase(aspect_ratio: str) -> str:
    return "horizontal 16:9 landscape" if aspect_ratio == "16:9" else "vertical 9:16 portrait"


def strip_aspect_phrases(text: str) -> str:
    """스타일 문구 안에 박혀 있는 화면비 표현을 제거합니다 (프로젝트 화면비를 따로 붙이기 위해)."""
    import re

    cleaned = re.sub(
        r"(?i)\b(?:cinematic\s+)?(?:vertical|horizontal)?\s*(?:9:16|16:9)\s*(?:portrait|landscape)?(?:\s+aspect\s+ratio)?\b,?",
        ",",
        text or "",
    )
    cleaned = re.sub(r"\s*,(?:\s*,)*\s*", ", ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(" ,.")


def with_global_prompt(prompt: str, global_prompt: str) -> str:
    """씬 프롬프트 끝에 전체 지시문을 붙입니다 (이미 들어 있으면 그대로)."""
    extra = (global_prompt or "").strip()
    if not extra or extra in prompt:
        return prompt
    return f"{prompt.rstrip()} {extra}"


def image_extra_prompt(settings: dict) -> str:
    """이미지 생성 때 씬 프롬프트 끝에 붙일 문구: 스타일 기본 지시문 + 사용자 전체 지시문."""
    parts = []
    if settings.get("style_directive_enabled", True) and settings.get("image_style_directive"):
        parts.append(settings["image_style_directive"])
    if settings.get("image_global_prompt"):
        parts.append(settings["image_global_prompt"])
    return " ".join(parts)


def video_extra_prompt(settings: dict) -> str:
    parts = []
    if settings.get("style_directive_enabled", True) and settings.get("video_style_directive"):
        parts.append(settings["video_style_directive"])
    if settings.get("video_global_prompt"):
        parts.append(settings["video_global_prompt"])
    return " ".join(parts)


def resolve_scene_voice(project_dir: Path, scene: dict | None = None, cfg: dict | None = None) -> dict:
    """이 씬 음성을 만들 설정: 씬 직접 지정 > 씬 목소리 역할 > 프로젝트 기본.

    돌려주는 값: {voice, speed, instructions, role_id, role_name}"""
    cfg = cfg or read_production_settings(project_dir)
    sc = scene or {}
    role = next((r for r in cfg.get("voice_roles") or [] if r["id"] == sc.get("voice_role")), None)
    voice = normalize_tts_voice(sc.get("tts_voice")) if sc.get("tts_voice") else (role["voice"] if role else cfg["tts_voice"])
    speed = normalize_tts_speed(sc.get("voice_speed"), None) or (role["speed"] if role else None) or cfg.get("tts_speed") or DEFAULT_TTS_SPEED
    instructions = (role["instructions"] if role and role.get("instructions") else "") or cfg["tts_instructions"]
    return {
        "voice": voice,
        "speed": float(speed),
        "instructions": instructions,
        "role_id": role["id"] if role else None,
        "role_name": role["name"] if role else None,
    }


def voice_signature(project_dir: Path, scene_voice: str | None = None, scene: dict | None = None) -> str:
    """이 씬 음성을 만든 성우 설정 (바뀌면 다시 만들어야 함). 속도까지 포함 (예: ...|x1.4)."""
    cfg = read_production_settings(project_dir)
    if cfg["tts_engine"] != "openai":
        return cfg["tts_engine"]
    if scene is None and scene_voice:
        scene = {"tts_voice": scene_voice}
    v = resolve_scene_voice(project_dir, scene, cfg)
    return f"openai|{v['voice']}|{v['instructions']}|x{v['speed']:g}"


# 속도 표시가 생기기 전에 만든 음성은 모두 1.2배로 만들어졌음
_LEGACY_VOICE_SPEED = 1.2


def same_voice_sig(stored: str | None, current: str) -> bool:
    """저장된 음성 설정과 지금 설정이 같은지 (예전 형식은 1.2배로 간주)."""
    if not stored:
        return False
    if stored.startswith("openai|") and not re.search(r"\|x[0-9.]+$", stored):
        stored = f"{stored}|x{_LEGACY_VOICE_SPEED:g}"
    return stored == current


# 🔊 전체 나레이션 파일 이름 = 기본 말하기 속도 (예: output_1.4x.wav)
_TTS_AUDIO_RE = re.compile(r"^output_[0-9.]+x\.wav$")


def tts_audio_filename(project_dir: Path) -> str:
    try:
        speed = float(read_production_settings(project_dir).get("tts_speed") or DEFAULT_TTS_SPEED)
    except Exception:
        speed = DEFAULT_TTS_SPEED
    text = f"{speed:.2f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    return f"output_{text}x.wav"  # 1.0 → output_1.0x.wav, 1.4 → output_1.4x.wav, 1.25 → output_1.25x.wav


def _existing_tts_audio(project_dir: Path) -> list[Path]:
    if not project_dir.exists():
        return []
    return sorted(
        (p for p in project_dir.iterdir() if p.is_file() and _TTS_AUDIO_RE.match(p.name)),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def tts_audio_path(project_dir: Path) -> Path:
    """읽을 때: 지금 속도 이름의 파일, 없으면 이미 있는 output_*x.wav (예전 output_1.2x.wav 포함), 그것도 없으면 지금 속도 이름."""
    preferred = project_dir / tts_audio_filename(project_dir)
    if preferred.exists():
        return preferred
    found = _existing_tts_audio(project_dir)
    return found[0] if found else preferred


def tts_audio_write_path(project_dir: Path) -> Path:
    """새로 만들 때: 지금 속도 이름. 다른 속도 이름의 예전 파일은 지워서 하나만 남김."""
    target = project_dir / tts_audio_filename(project_dir)
    for old in _existing_tts_audio(project_dir):
        if old.name != target.name:
            try:
                old.unlink()
            except OSError:
                pass
    return target


def remove_tts_audio(project_dir: Path) -> None:
    for old in _existing_tts_audio(project_dir):
        try:
            old.unlink()
        except OSError:
            pass
