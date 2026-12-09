"""📋 원문 그대로 씬 대본 만들기 (새 대본 만들기 기본 모드).

흥행 공식으로 다시 쓰지 않습니다. 붙여 넣은 글을 씬 구조 대본으로 '옮기기'만 합니다.

- 나레이션은 한 글자도 바꾸지 않음 (줄바꿈만 띄어쓰기로 이어 붙임). AI가 바꿔도 원문으로 되돌림.
- 이런 형식을 그대로 읽음:
      씬 1. 압록강 앞에 선 대군
      나레이션
      1388년, 압록강. 수만의 군대가 ...
      주인공 행동
      - 이성계가 말 위에서 ...
      카메라 및 조명
      - 카메라: 강 건너편에서 ...
      - 렌즈: 24mm 와이드 ...
      - 조명: 흐린 하늘의 ...
      - 분위기: 압도적인 자연 앞에 ...
  ('나레이션: ...', '주인공 행동: ...', '카메라: ...' 처럼 한 줄 형식도 됨)
- 🖼️ 이미지용 / 🎥 영상용을 직접 나눠 써도 됨:
      🖼️ 이미지: 압록강 앞 진영, 갑옷 입은 이성계가 강을 바라봄, 미디엄 샷, 흐린 새벽빛
      🎥 영상: 카메라 천천히 줌인, 깃발이 강풍에 펄럭임, 이성계가 고개를 돌림
- 칸이 들어가는 곳
      시작 이미지(character_action) ← 이미지 / 주인공 행동 + 렌즈(구도) + 조명 + 분위기 + 색감
      영상(camera_action)           ← 영상 / 카메라 (움직임만 — 그림에 이미 있는 조명·분위기는 다시 넣지 않음)
- 씬 표시가 없으면 빈 줄로 나뉜 문단 = 씬 하나, 문단이 하나뿐이면 문장 단위로 적당히 나눔.
- 비어 있는 칸(씬 제목·주인공 행동·카메라)만 AI가 채움. AI 연결이 없으면 간단히 채움.
- 영상 길이: 적혀 있으면 그대로, 없으면 나레이션 길이로 추정 (나레이션이 영상보다 길어 영상이 늘어나지 않게).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Callable

from app.scripts.structured import MAX_SCENE_DURATION, StructuredScene, parse_duration

_SCENE_HEADER_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*(?:씬|scene|장면)\s*(\d{1,3})\s*[.:)\-]?\s*(.*?)\s*(?:\*\*)?\s*$",
    re.IGNORECASE,
)

# 칸 이름 (긴 이름부터 비교)
_SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "narration": ("나레이션", "내레이션", "narration", "대사"),
    "image": ("시작 이미지", "이미지용", "이미지 프롬프트", "이미지", "image"),
    "video": ("영상용", "영상 움직임", "영상 프롬프트", "영상 모션", "영상", "움직임", "모션", "video", "motion"),
    "action": ("주인공 행동", "주인공행동", "인물 행동", "행동", "장면 묘사", "action"),
    "camera_section": ("카메라 및 조명", "카메라와 조명", "카메라·조명", "카메라/조명", "촬영 및 조명", "연출"),
    "camera": ("카메라 행동", "카메라 움직임", "카메라", "camera"),
    "lens": ("렌즈", "lens"),
    "lighting": ("조명", "lighting"),
    "mood": ("분위기", "mood"),
    "color": ("색감", "color"),
    "duration": ("영상 길이", "비디오 길이", "길이", "duration"),
    "title": ("제목", "title"),
}
# 흔한 낱말이라 '이미지: …' 처럼 콜론이 있거나 그 줄에 칸 이름만 있을 때만 칸으로 봄
_STRICT_ALIASES = {"이미지", "영상", "움직임", "모션", "image", "video", "motion"}
_ALIAS_LIST = sorted(((a, k) for k, al in _SECTION_ALIASES.items() for a in al), key=lambda x: len(x[0]), reverse=True)

# 씬 하나에 넣을 나레이션 최대 글자 수 (씬 표시도 문단도 없을 때만 씀)
AUTO_SPLIT_CHARS = 70
# 나레이션 길이 → 영상 길이 추정 (1.4배속 기준 공백 포함 초당 약 7자)
CHARS_PER_SEC = 7.0


@dataclass
class _Draft:
    number: int
    title: str = ""
    duration: float | None = None
    narration: list[str] = field(default_factory=list)
    image: list[str] = field(default_factory=list)
    video: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    camera: list[str] = field(default_factory=list)
    lens: list[str] = field(default_factory=list)
    lighting: list[str] = field(default_factory=list)
    mood: list[str] = field(default_factory=list)
    color: list[str] = field(default_factory=list)

    @property
    def narration_text(self) -> str:
        return " ".join(s.strip() for s in self.narration if s.strip()).strip()


def _clean_line(line: str) -> str:
    s = line.strip().replace("**", "")
    s = re.sub(r"^[-*•·▶▷]\s*", "", s)
    # 칸 이름 앞 이모지 (🖼️ 이미지, 🎥 영상, 📷 카메라 …)
    s = re.sub(r"^[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+\s*", "", s)
    return s.strip()


def _match_label(line: str) -> tuple[str, str] | None:
    """'카메라: ...' / '카메라 및 조명' / '나레이션' → (칸, 값). 칸 이름만 있으면 값은 ''."""
    s = _clean_line(line)
    low = s.lower()
    for alias, key in _ALIAS_LIST:
        if not low.startswith(alias.lower()):
            continue
        rest = s[len(alias):]
        if not rest.strip():
            return key, ""
        r = rest.lstrip()
        if r[:1] in (":", "：", "-", "—", "|"):
            return key, r[1:].strip()
        if alias.lower() in _STRICT_ALIASES:
            continue
        # '카메라 및 조명' 같은 머리말 뒤에 괄호 설명 등
        if rest[:1] in (" ", "(") and len(r) <= 12 and not re.search(r"[.。!?]", r):
            return key, ""
    return None


def _append(d: _Draft, key: str, value: str) -> None:
    if not value:
        return
    target = {"narration": d.narration, "image": d.image, "video": d.video, "action": d.actions, "camera": d.camera, "lens": d.lens,
              "lighting": d.lighting, "mood": d.mood, "color": d.color}.get(key)
    if target is not None:
        target.append(value)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。…])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _auto_split(text: str) -> list[str]:
    """씬 표시가 없을 때: 빈 줄 문단 → 씬. 문단이 하나면 문장을 모아 적당한 길이로."""
    paragraphs = [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if len(paragraphs) > 1:
        return paragraphs
    chunks: list[str] = []
    cur = ""
    for sent in _split_sentences(paragraphs[0] if paragraphs else ""):
        if cur and len(cur) + 1 + len(sent) > AUTO_SPLIT_CHARS:
            chunks.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def parse_user_script(text: str) -> list[_Draft]:
    """사용자가 붙여 넣은 글을 씬 초안 목록으로. 씬 표시가 없으면 나레이션만 있는 씬들."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    has_headers = any(_SCENE_HEADER_RE.match(l.strip()) for l in lines if l.strip())
    if not has_headers:
        return [_Draft(number=i, narration=[chunk]) for i, chunk in enumerate(_auto_split(text or ""), start=1)]

    drafts: list[_Draft] = []
    cur: _Draft | None = None
    section: str | None = None
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        head = _SCENE_HEADER_RE.match(line)
        if head:
            title = (head.group(2) or "").strip()
            dur = parse_duration(title)
            if dur is not None:
                title = re.sub(r"[|｜]?\s*\d{1,2}(?:\.\d)?\s*(?:초|s|sec|seconds?)\b", "", title, flags=re.IGNORECASE)
            title = re.sub(r"[|｜]+", " ", title).strip(" .-·:")
            cur = _Draft(number=int(head.group(1)), title=title, duration=dur)
            drafts.append(cur)
            section = None
            continue
        if cur is None:
            continue  # 첫 씬 앞의 글(제목 등)은 무시
        label = _match_label(line)
        if label:
            key, value = label
            if key == "title":
                cur.title = value or cur.title
                section = None
            elif key == "duration":
                cur.duration = parse_duration(value) or cur.duration
                section = None
            elif key == "camera_section":
                section = "camera"
                _append(cur, "camera", value)
            else:
                section = key
                _append(cur, key, value)
            continue
        # 칸 이름이 없는 줄 → 지금 칸에 이어 붙임 (칸이 없으면 나레이션)
        _append(cur, section or "narration", _clean_line(line) if section != "narration" else line)
    return [d for d in drafts if d.narration_text or d.actions or d.camera or d.image or d.video]


def estimate_duration(narration: str) -> float:
    secs = len(re.sub(r"\s+", " ", narration).strip()) / CHARS_PER_SEC + 0.4
    return float(max(3, min(int(MAX_SCENE_DURATION), math.ceil(secs))))


def _join(parts: list[str], sep: str = " ") -> str:
    return sep.join(p.strip().rstrip(".。 ") + "." if not p.strip().endswith((".", "!", "?", "…")) else p.strip() for p in parts if p.strip()).strip()


def _scene_from_draft(d: _Draft, idx: int) -> StructuredScene:
    narration = d.narration_text
    # 🖼️ 시작 이미지 = 한 장의 정지 장면: 이미지 칸(또는 주인공 행동) + 렌즈(구도) + 조명 + 분위기 + 색감
    extras = []
    if d.lens:
        extras.append("렌즈·구도: " + " ".join(d.lens))
    if d.lighting:
        extras.append("조명: " + " ".join(d.lighting))
    if d.mood:
        extras.append("분위기: " + " ".join(d.mood))
    if d.color:
        extras.append("색감: " + " ".join(d.color))
    action = _join(d.image + d.actions)
    if extras:
        action = (f"{action} " if action else "") + " / ".join(extras)
    # 🎥 영상 = 그 이미지에서 무엇이 움직이는지만: 영상 칸 + 카메라 (조명·분위기는 이미지에 이미 있음)
    camera = " / ".join(" ".join(part).strip() for part in (d.video, d.camera) if part and " ".join(part).strip())
    return StructuredScene(
        scene_number=idx,
        title=d.title.strip(),
        duration=d.duration if d.duration is not None else estimate_duration(narration),
        narration=narration,
        character_action=action,
        camera_action=camera,
        extra={"lens": " ".join(d.lens), "lighting": " ".join(d.lighting), "mood": " ".join(d.mood),
               # 🖼️ 이미지: / 🎥 영상: 으로 직접 나눠 쓴 씬은 자동 나누기를 하지 않음
               "explicit_split": "1" if (d.image or d.video) else ""},
    )


FILL_PROMPT = """당신은 유튜브 쇼츠 영상 연출가입니다. 아래 씬들의 나레이션은 이미 확정되었습니다.
나레이션은 절대 바꾸거나 다시 쓰지 말고, 비어 있는(EMPTY) 칸만 채워 주세요.

채울 칸:
- title: 씬 제목 (짧게, 15자 이내, 한국어)
- character_action: 🖼️ 시작 이미지용 — 그 씬 나레이션을 1초 만에 이해할 수 있는 '멈춰 있는 한 장면'
  (인물·자세·표정·장소·소품·구도(클로즈업/풀샷 등)·조명·분위기, 한국어, 구체적으로. "~하다가 돌아본다" 같은 움직임은 쓰지 말 것)
- camera_action: 🎥 영상용 — 그 이미지에서 '무엇이 움직이는지'만 (카메라 움직임 + 인물·자연의 동작, 한국어.
  이미지에 이미 있는 장소·조명·분위기 묘사는 반복하지 말 것)
이미 값이 있는 칸은 그대로 두세요 (돌려줄 필요 없음). 화면에 글자·자막이 나오는 연출은 피하세요.
앞뒤 씬의 장면이 자연스럽게 이어지게 하고, 주인공의 외모·복장은 모든 씬에서 같게 유지하세요.

Return JSON only: {"scenes": [{"index": 1, "title": "...", "character_action": "...", "camera_action": "..."}]}

[씬 목록]
"""


def _fill_prompt(scenes: list[StructuredScene]) -> str:
    rows = []
    for i, sc in enumerate(scenes, start=1):
        rows.append(
            f"씬 {i}\n- narration (변경 금지): {sc.narration}\n- title: {sc.title or 'EMPTY'}\n"
            f"- character_action: {sc.character_action or 'EMPTY'}\n- camera_action: {sc.camera_action or 'EMPTY'}"
        )
    return FILL_PROMPT + "\n\n".join(rows)


def _fallback_title(narration: str) -> str:
    first = _split_sentences(narration)[:1]
    t = (first[0] if first else narration).strip(" .,!?…")
    return t[:15] + ("…" if len(t) > 15 else "")


def build_verbatim_scenes(text: str, ask_ai: Callable[[str], dict] | None) -> tuple[list[StructuredScene], dict]:
    """원문 → 씬 목록. (씬들, 정보 {ai_filled, warning, scene_count})."""
    drafts = parse_user_script(text)
    scenes = [_scene_from_draft(d, i) for i, d in enumerate(drafts, start=1)]
    scenes = [sc for sc in scenes if sc.narration]
    if not scenes:
        raise ValueError("나레이션을 찾지 못했어요. '씬 1. 제목' 다음 줄에 '나레이션'과 문장을 넣거나, 나레이션 문단만 붙여 넣어 주세요.")
    originals = [sc.narration for sc in scenes]
    info: dict = {"ai_filled": False, "warning": "", "scene_count": len(scenes)}
    missing = any(not (sc.title and sc.character_action and sc.camera_action) for sc in scenes)
    if missing and ask_ai is not None:
        try:
            data = ask_ai(_fill_prompt(scenes))
            items = data.get("scenes") if isinstance(data, dict) else None
            for item in items or []:
                if not isinstance(item, dict):
                    continue
                try:
                    i = int(item.get("index")) - 1
                except (TypeError, ValueError):
                    continue
                if not 0 <= i < len(scenes):
                    continue
                sc = scenes[i]
                # 비어 있는 칸만 채움
                if not sc.title and str(item.get("title") or "").strip():
                    sc.title = str(item["title"]).strip()[:30]
                if not sc.character_action and str(item.get("character_action") or "").strip():
                    sc.character_action = str(item["character_action"]).strip()
                if not sc.camera_action and str(item.get("camera_action") or "").strip():
                    sc.camera_action = str(item["camera_action"]).strip()
            info["ai_filled"] = True
        except Exception as exc:  # noqa: BLE001
            info["warning"] = f"빈 칸 AI 채우기 실패 → 간단히 채웠어요 ({str(exc)[:100]})"
    elif missing:
        info["warning"] = "AI 연결이 없어 빈 칸(제목·행동·카메라)을 간단히 채웠어요. 필요하면 씬 카드에서 고쳐 주세요."
    # 🔀 이미지칸에 이어지는 동작·사건이 섞여 있으면 영상칸으로 나눠 옮김 (직접 나눠 쓴 씬은 그대로)
    from app.scripts.image_video_split import split_scenes

    idx = [i for i, sc in enumerate(scenes) if sc.character_action and not sc.extra.get("explicit_split")]
    if idx:
        pairs, split_info = split_scenes(
            [{"narration": scenes[i].narration, "image": scenes[i].character_action, "video": scenes[i].camera_action} for i in idx],
            ask_ai,
        )
        for i, (img, vid) in zip(idx, pairs):
            scenes[i].character_action, scenes[i].camera_action = img, vid
        info["split_count"] = split_info["changed"]
        if split_info["warning"] and not info["warning"]:
            info["warning"] = split_info["warning"]
    for sc, original in zip(scenes, originals):
        sc.narration = original  # 🔒 나레이션은 항상 원문
        if not sc.title:
            sc.title = _fallback_title(original)
        if not sc.character_action:
            sc.character_action = original
    return scenes, info
