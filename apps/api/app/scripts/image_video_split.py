"""🔀 이미지용 / 영상용 자동 나누기.

시작 이미지 칸(character_action)에 여러 동작·사건이 이어서 적혀 있으면
나노바나나가 그 장면들을 한 장에 다 그리려다 포스터처럼 어색한 그림이 나옵니다.

- 🖼️ 이미지칸에 남김: 한 순간에 보이는 것 (누가·어디서·자세·표정·구도·조명·분위기, 중심 동작은 하나)
- 🎥 영상칸으로 옮김: 시간이 흐르며 일어나는 것 (이어지는 동작·사건) + 카메라 움직임
- 영상칸에 들어 있던 렌즈·조명·분위기·색감은 이미지칸으로 옮김 (그림이 정하는 것)
- 문장은 새로 쓰지 않고 옮기기만 함. 단, 영상이 특정 대상에서 시작하면 (예: "쓰러진 병사의 손에서 시작해")
  시작 이미지 구도를 그 첫 장면에 맞추는 짧은 구도 문구는 AI가 덧붙일 수 있음.
- AI 연결이 없거나 실패하면 간단한 규칙으로 나눔: 이미지칸 첫 문장만 남기고 나머지 문장은 영상으로.
"""

from __future__ import annotations

import json
import re
from typing import Callable

# 그림이 정하는 칸 (영상칸에 있으면 이미지칸으로 옮김)
_STATIC_LABEL = re.compile(r"^\s*(렌즈·구도|렌즈|구도|조명|분위기|색감|lens|lighting|mood|color)\s*[:：]", re.IGNORECASE)


def _segments(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\s+/\s+", str(text or "").strip()) if p.strip()]


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。…])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _join(parts: list[str], sep: str = " / ") -> str:
    return sep.join(p for p in parts if p.strip()).strip()


def _norm(t: str) -> str:
    return re.sub(r"[\s.。]+$", "", re.sub(r"\s+", " ", t)).strip()


def _dedupe(parts: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for p in parts:
        k = _norm(p)
        if k and k not in seen:
            seen.add(k)
            out.append(p)
    return out


def heuristic_split(image: str, video: str) -> tuple[str, str]:
    """AI 없이 나누기: 이미지칸 첫 문장 + 렌즈·조명·분위기 → 이미지, 나머지 문장 + 카메라 → 영상."""
    sentences, static, vid_keep = _prepare(image, video)
    return _assemble(sentences, static, vid_keep, [0])


def _prepare(image: str, video: str) -> tuple[list[str], list[str], list[str]]:
    """(이미지칸 동작·장면 문장들, 그림이 정하는 칸들 [렌즈·조명·분위기·색감], 영상칸 나머지)."""
    img_static: list[str] = []
    img_text: list[str] = []
    for seg in _segments(image):
        (img_static if _STATIC_LABEL.match(seg) else img_text).append(seg)
    vid_keep: list[str] = []
    for seg in _segments(video):
        (img_static if _STATIC_LABEL.match(seg) else vid_keep).append(seg)
    sentences: list[str] = []
    for t in img_text:
        for s in _sentences(t):
            (img_static if _STATIC_LABEL.match(s) else sentences).append(s)
    return sentences, _dedupe(img_static), vid_keep


def _assemble(sentences: list[str], static: list[str], vid_keep: list[str], keep_idx: list[int], composition: str = "") -> tuple[str, str]:
    keep = [s for i, s in enumerate(sentences) if i in keep_idx]
    moved = [s for i, s in enumerate(sentences) if i not in keep_idx]
    img_parts = [" ".join(keep)] + static + ([f"구도: {composition}"] if composition else [])
    return _join(img_parts), _join(([" ".join(moved)] if moved else []) + vid_keep)


SPLIT_PROMPT = """당신은 AI 영상 제작 연출가입니다.
각 씬의 '이미지 문장들'은 시작 이미지(한 장) 지시문인데, 여러 동작·사건이 이어서 적혀 있어
이미지 AI가 그것을 한 장에 다 그리려다 어색해집니다.

각 씬에서 시작 이미지에 남길 문장 번호(keep)만 고르세요. 고르지 않은 문장은 영상 지시문으로 옮겨집니다.
- keep: 한 순간에 보이는 장면 = 중심 인물·장소·자세·표정을 담은 문장. 보통 1개, 많아야 2개.
- 이어지는 동작·사건("~하고 ~한다", "다가온다", "무릎을 꿇는다", "쓰러진다")을 담은 문장은 고르지 마세요.
- composition: 영상 지시문이 특정 대상에서 시작하면 (예: "쓰러진 병사의 손에서 시작해")
  시작 이미지 구도가 그 첫 장면과 맞도록 짧은 구도 문구(한국어, 40자 이내)를 쓰세요. 필요 없으면 "".
- 문장을 고쳐 쓰지 말고 번호만 고르세요.

Return JSON only: {"scenes": [{"index": 1, "keep": [1], "composition": ""}]}

[씬 목록]
"""


def _prompt(prepared: list[tuple[list[str], list[str], list[str]]], narrations: list[str]) -> str:
    rows = []
    for i, ((sentences, _static, vid_keep), narr) in enumerate(zip(prepared, narrations), start=1):
        lines = "\n".join(f"  {k}. {t}" for k, t in enumerate(sentences, start=1))
        rows.append(f"씬 {i}\n- 나레이션 (참고): {narr}\n- 이미지 문장들:\n{lines}\n- 영상 지시문: {_join(vid_keep) or '(비어 있음)'}")
    return SPLIT_PROMPT + "\n\n".join(rows)


def needs_split(image: str, video: str) -> bool:
    """나눌 게 있는지 (이미지칸 문장이 2개 이상이거나, 영상칸에 렌즈·조명·분위기가 있음)."""
    sentences, _static, _vid = _prepare(image, video)
    return len(sentences) >= 2 or any(_STATIC_LABEL.match(s) for s in _segments(video))


def split_scenes(items: list[dict], ask_ai: Callable[[str], dict] | None) -> tuple[list[tuple[str, str]], dict]:
    """items: [{narration, image, video}] → ([(image, video)], 정보 {ai, changed, warning}).

    렌즈·조명·분위기 옮기기와 문장 옮기기는 코드가 직접 함 (원래 문장 그대로, 내용이 사라지지 않음).
    AI는 '이미지에 남길 문장 번호'와 짧은 구도 문구만 고름. AI가 없거나 실패하면 첫 문장만 남김.
    """
    originals = [(str(it.get("image") or "").strip(), str(it.get("video") or "").strip()) for it in items]
    result = list(originals)
    todo = [i for i, (img, vid) in enumerate(originals) if img and needs_split(img, vid)]
    info = {"ai": False, "changed": 0, "warning": ""}
    if not todo:
        return result, info
    prepared = {i: _prepare(*originals[i]) for i in todo}
    choice: dict[int, tuple[list[int], str]] = {}
    ai_todo = [i for i in todo if len(prepared[i][0]) >= 2]
    if ask_ai is not None and ai_todo:
        try:
            data = ask_ai(_prompt([prepared[i] for i in ai_todo], [str(items[i].get("narration") or "") for i in ai_todo]))
            if isinstance(data, str):
                data = json.loads(data)
            for row in (data or {}).get("scenes") or []:
                if not isinstance(row, dict):
                    continue
                try:
                    k = int(row.get("index")) - 1
                except (TypeError, ValueError):
                    continue
                if not 0 <= k < len(ai_todo):
                    continue
                i = ai_todo[k]
                n = len(prepared[i][0])
                keep: list[int] = []
                for v in row.get("keep") or []:
                    try:
                        j = int(v) - 1
                    except (TypeError, ValueError):
                        continue
                    if 0 <= j < n and j not in keep:
                        keep.append(j)
                # 아무것도 안 고르거나 전부 고르면 (= 안 나눔) 기본 규칙으로
                if not keep or len(keep) >= n:
                    continue
                comp = re.sub(r"\s+", " ", str(row.get("composition") or "")).strip()[:60]
                choice[i] = (sorted(keep), comp)
            info["ai"] = bool(choice)
        except Exception as exc:  # noqa: BLE001
            info["warning"] = f"AI 나누기 실패 → 간단 규칙으로 나눴어요 ({str(exc)[:80]})"
    for i in todo:
        sentences, static, vid_keep = prepared[i]
        keep, comp = choice.get(i, ([0], ""))
        result[i] = _assemble(sentences, static, vid_keep, keep, comp)
    info["changed"] = sum(1 for i in todo if _norm(" ".join(result[i])) != _norm(" ".join(originals[i])))
    return result, info
