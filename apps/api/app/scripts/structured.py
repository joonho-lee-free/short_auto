"""씬 구조 대본(Structured Scene Script) 파서/포매터.

최종 대본(final_script.md)을 아래 형식으로 저장합니다.

    씬 1. 전설적인 장인 | 5초
    나레이션: 마을에는 무엇이든 만들어 내는 전설적인 장인이 있었습니다.
    주인공 행동: 마을 사람들이 장인의 작품을 둘러싸고 감탄한다.
    카메라: 작품 클로즈업에서 장인을 우러러보는 군중으로 이동.

- 나레이션만 성우 더빙(TTS)과 자막에 사용됩니다.
- 주인공 행동은 이미지 한 컷 생성용, 카메라는 영상 모션 생성용입니다.
- 사람이 직접 쓴 변형 형식(나레이션 줄 다음 줄에 본문, "카메라 행동:", "(5초)" 등)도 읽습니다.
- 씬 머리말이 없는 예전 줄글 대본은 구조 대본이 아닌 것으로 판단합니다(기존 흐름 유지).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

DEFAULT_SCENE_DURATION = 5.0
MIN_SCENE_DURATION = 2.0
MAX_SCENE_DURATION = 15.0

_SCENE_HEADER_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*(?:씬|scene)\s*(\d{1,3})\s*[.:)\-]?\s*(.*?)\s*(?:\*\*)?\s*$",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*(?:초|s|sec|seconds?)\b", re.IGNORECASE)

_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "narration": ("나레이션", "내레이션", "narration", "대사"),
    # 🖼️ 시작 이미지용 / 🎥 영상용 이름으로 써도 같은 칸
    "character_action": ("주인공 행동", "주인공행동", "시작 이미지", "이미지용", "이미지", "행동", "장면", "action", "image"),
    "camera_action": ("카메라 행동", "카메라행동", "카메라 연출", "카메라연출", "영상 움직임", "영상용", "영상", "카메라", "연출", "camera", "video"),
    "duration": ("영상 길이", "비디오 길이", "길이", "duration"),
    "title": ("제목", "title"),
}


@dataclass
class StructuredScene:
    scene_number: int
    title: str = ""
    duration: float = DEFAULT_SCENE_DURATION
    narration: str = ""
    character_action: str = ""
    camera_action: str = ""
    extra: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _clamp_duration(value: float) -> float:
    return round(max(MIN_SCENE_DURATION, min(MAX_SCENE_DURATION, float(value))), 1)


def parse_duration(text: str) -> float | None:
    match = _DURATION_RE.search(text or "")
    if not match:
        return None
    try:
        return _clamp_duration(float(match.group(1)))
    except ValueError:
        return None


# 라벨 뒤에 붙어도 같은 칸으로 보는 말 ("카메라연출", "주인공행동 묘사" …)
_LABEL_SUFFIXES = ("", "연출", "워크", "무빙", "묘사", "설명", "지시", "컷", "이미지컷", "프롬프트")


def _norm_label(label: str) -> str:
    """라벨 비교용: 괄호 속 말·띄어쓰기·꾸밈 빼기. '주인공행동(이미지컷)' → '주인공행동'"""
    label = re.sub(r"[(（\[].*?[)）\]]", "", label)
    return re.sub(r"[\s*_`#]+", "", label).lower()


def _match_labeled(stripped: str) -> tuple[str, str] | None:
    """'라벨: 값' 에서 라벨(괄호 포함 가능)을 알아봄 — 예: '주인공행동(이미지컷): …', '카메라연출: …'"""
    m = re.match(r"^(.{1,24}?)\s*[:：]\s*(.*)$", stripped)
    if not m:
        return None
    label = _norm_label(m.group(1))
    if not label:
        return None
    for key, aliases in _FIELD_ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            a = _norm_label(alias)
            if label.startswith(a) and label[len(a):] in _LABEL_SUFFIXES:
                return key, m.group(2).strip()
    return None


def _match_field(line: str) -> tuple[str, str] | None:
    """'주인공 행동: ...' 형태면 (필드명, 값)을 반환. 값이 다음 줄에 오는 경우 값은 빈 문자열."""
    stripped = line.strip().lstrip("-*•").strip().replace("**", "")
    stripped = re.sub(r"^[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+\s*", "", stripped)
    labeled = _match_labeled(stripped)
    if labeled:
        return labeled
    alone = _norm_label(stripped)  # 라벨만 한 줄 (값은 다음 줄)
    for key, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            a = _norm_label(alias)
            if alone.startswith(a) and alone[len(a):] in _LABEL_SUFFIXES:
                return key, ""
    for key, aliases in _FIELD_ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            if stripped.lower().startswith(alias.lower()):
                rest = stripped[len(alias):]
                if not rest:
                    return key, ""
                if rest[0] in ":：-—":
                    return key, rest[1:].strip()
                if rest[0] == " " and rest.strip()[:1] in (":", "："):
                    return key, rest.strip()[1:].strip()
    return None


_RANGE_RE = re.compile(r"(\d{1,2}):(\d{2})(?:\.\d+)?\s*[~〜\-–—]\s*(\d{1,2}):(\d{2})(?:\.\d+)?")


def _split_title_and_duration(raw: str) -> tuple[str, float | None]:
    raw = raw.strip()
    duration = parse_duration(raw)
    title = raw
    if duration is not None:
        title = _DURATION_RE.sub("", title)
    rng = _RANGE_RE.search(title)  # "(00:00 ~ 00:03)" → 3초
    if rng:
        a = int(rng.group(1)) * 60 + int(rng.group(2))
        b = int(rng.group(3)) * 60 + int(rng.group(4))
        if duration is None and b > a:
            duration = _clamp_duration(b - a)
        title = title[:rng.start()] + title[rng.end():]
    title = re.sub(r"^[\s()（）\[\]]*[—–\-:|]+\s*", "", title.strip())
    title = re.sub(r"[|｜/\[\]()（）]+", " ", title)
    title = re.sub(r"\s{2,}", " ", title).strip(" .-·:")
    return title, duration


def parse_structured_script(text: str) -> list[StructuredScene]:
    """씬 구조 대본을 파싱합니다. 씬 머리말이 하나도 없으면 빈 리스트를 반환합니다."""
    scenes: list[StructuredScene] = []
    current: StructuredScene | None = None
    current_field: str | None = None

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            # "나레이션" 줄 다음에 본문이 오는 형식을 위해, 값이 아직 비어 있을 때만 필드를 유지
            if current is not None and current_field and getattr(current, current_field):
                current_field = None
            continue

        header = _SCENE_HEADER_RE.match(line)
        if header:
            title, duration = _split_title_and_duration(header.group(2) or "")
            current = StructuredScene(
                scene_number=int(header.group(1)),
                title=title,
                duration=duration if duration is not None else DEFAULT_SCENE_DURATION,
            )
            scenes.append(current)
            current_field = None
            continue

        if current is None:
            continue

        matched = _match_field(line)
        if matched:
            key, value = matched
            if key == "duration":
                parsed = parse_duration(value)
                if parsed is not None:
                    current.duration = parsed
                current_field = None
            elif key == "title":
                current.title = value
                current_field = None
            else:
                setattr(current, key, value)
                current_field = key
            continue

        if current_field in ("narration", "character_action", "camera_action"):
            prev = getattr(current, current_field)
            setattr(current, current_field, f"{prev} {line}".strip())

    for sc in scenes:
        _split_inline_labels(sc)
    return [sc for sc in scenes if sc.narration or sc.character_action or sc.camera_action]


# 나레이션 한 줄 안에 연출 라벨이 섞여 들어온 경우 ("…없었습니다. 주인공행동(이미지컷): … 카메라연출: …")
_INLINE_LABEL_RE = re.compile(
    r"""(?:^|(?<=[\s.!?…。"'”’]))(주인공\s*행동|이미지\s*컷|이미지용|카메라\s*연출|카메라\s*행동|카메라|영상용)\s*(?:[(（][^)）]{0,20}[)）])?\s*[:：]"""
)


def _split_inline_labels(sc: StructuredScene) -> None:
    """나레이션에 붙어 들어온 '주인공행동(이미지컷): …', '카메라연출: …' 을 떼어 각 칸으로 (대본에 적힌 게 우선)."""
    text = sc.narration
    hits = list(_INLINE_LABEL_RE.finditer(text))
    if not hits:
        return
    sc.narration = text[:hits[0].start()].strip()
    for i, m in enumerate(hits):
        value = text[m.end():hits[i + 1].start() if i + 1 < len(hits) else len(text)].strip()
        if not value:
            continue
        key = "camera_action" if m.group(1).replace(" ", "") in ("카메라연출", "카메라행동", "카메라", "영상용") else "character_action"
        setattr(sc, key, value)


def is_structured_script(text: str) -> bool:
    scenes = parse_structured_script(text)
    return bool(scenes) and any(sc.narration for sc in scenes)


def format_duration(value: float) -> str:
    value = float(value)
    return f"{int(value)}초" if value.is_integer() else f"{value:.1f}초"


def format_structured_script(scenes: list[StructuredScene]) -> str:
    blocks: list[str] = []
    for idx, sc in enumerate(scenes, start=1):
        title = sc.title.strip() or f"씬 {idx}"
        lines = [
            f"씬 {idx}. {title} | {format_duration(sc.duration)}",
            f"나레이션: {sc.narration.strip()}",
            f"주인공 행동: {sc.character_action.strip()}",
            f"카메라: {sc.camera_action.strip()}",
        ]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks).strip()


def narration_only(text: str) -> str:
    """구조 대본이면 나레이션만 이어 붙여 반환하고, 아니면 원문을 그대로 반환합니다."""
    scenes = parse_structured_script(text)
    if scenes and any(sc.narration for sc in scenes):
        return " ".join(sc.narration.strip() for sc in scenes if sc.narration.strip())
    return (text or "").strip()


def scenes_from_payload(items: list[dict]) -> list[StructuredScene]:
    """LLM JSON 응답(scenes 배열)을 StructuredScene 목록으로 변환합니다."""
    scenes: list[StructuredScene] = []
    for idx, item in enumerate(items or [], start=1):
        if not isinstance(item, dict):
            continue
        raw_duration = item.get("duration", item.get("video_duration", DEFAULT_SCENE_DURATION))
        try:
            duration = _clamp_duration(float(raw_duration))
        except (TypeError, ValueError):
            duration = parse_duration(str(raw_duration)) or DEFAULT_SCENE_DURATION
        scene = StructuredScene(
            scene_number=idx,
            title=str(item.get("title", "")).strip(),
            duration=duration,
            narration=str(item.get("narration", "")).strip(),
            character_action=str(item.get("character_action", item.get("action", ""))).strip(),
            camera_action=str(item.get("camera_action", item.get("camera", ""))).strip(),
        )
        if scene.narration:
            scenes.append(scene)
    return scenes
