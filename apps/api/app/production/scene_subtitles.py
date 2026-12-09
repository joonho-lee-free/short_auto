"""🎬 씬 자막: 실제 글자 폭 기준 자연스러운 끊어쓰기 + 씬별 직접 수정 자막.

- 자동 나누기(smart_split): 설치된 글꼴로 실제 픽셀 폭을 재서 화면 안전 영역을 넘지 않게,
  문장 끝 → 쉼표 → 연결어미(~고, ~며, ~는데, ~지만 …) 순으로 자연스러운 위치에서 자막을 넘깁니다.
- 씬별 수정(scene["subtitle_cues"]): 씬 카드에서 직접 고친 자막 화면 목록. 각 항목 = 한 화면(줄바꿈 \\n 포함).
  수정할 때의 나레이션(scene["subtitle_cues_narration"])과 지금 나레이션이 다르면 자동 나누기로 돌아갑니다.
- 시간은 각 자막 화면의 글자 수 비율로 나레이션 구간 안에서 배분합니다.
- 자막 스타일 split_mode="phrase"(기본): 한 화면 = 한 줄, phrase_chars(기본 12자) 안에서
  말 끊기는 곳(문장 끝 → 쉼표 → ~고/~며 연결어미 → ~가/~는/~을 조사) 기준으로 짧게 나눔.
  "fill": 예전처럼 화면(1~2줄)을 가득 채워 나눔.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Callable

SAFE_WIDTH_RATIO = 0.9  # 좌우 여백을 뺀 폭 중 실제로 쓸 비율

_SENTENCE_END = re.compile(r"[.?!…]+[\"'”’)\]]*$|다$|요$")
_COMMA_END = re.compile(r"[,，、;:]+[\"'”’)\]]*$")
# 연결어미 (뒤에서 끊어도 자연스러운 말)
_CONNECTIVE_END = re.compile(
    r"(는데|은데|인데|던데|지만|으며|면서|으면서|하며|이며|하고|이고|라고|다고|니까|으니|아서|어서|해서|여서|도록|려고|으려고|거나|든지|자마자|듯이|면|며|고|서)$"
)


# 짧게 끊기에서 끊어도 자연스러운 조사
# - 주어·주제 (~이/가/은/는/도): 가장 자연스러움 → "수만의 군대가 / 강 앞에 멈춰 섰다."
# - 목적어·장소 (~을/를/에/로 …): 뒤 동사와 붙어 있는 편이 자연스러워 덜 선호
_SUBJECT_END = re.compile(r"(이|가|은|는|도|께서)$")
_OTHER_PARTICLE_END = re.compile(r"(을|를|에|에서|에게|께|로|으로|와|과|만|까지|부터|처럼|보다)$")


# 뒤 단어를 꾸며서 떨어지면 어색한 말 (관형사)
_DETERMINERS = {
    "다른", "모든", "어떤", "이런", "그런", "저런", "여러", "온갖", "무슨", "아무", "어느", "몇몇", "각각", "갖은", "웬",
    "이", "그", "저", "새", "옛", "각", "몇", "온", "한", "두", "세", "네", "첫",
}


# ---------------------------------------------------------------------------
# 글자 폭 측정
# ---------------------------------------------------------------------------

@lru_cache(maxsize=32)
def _load_font(font: str, bold: bool, px: int):
    try:
        from PIL import ImageFont

        from app.production.subtitle_style import _font_index
    except Exception:
        return None
    faces = _font_index().get((font or "").strip().lower()) or _font_index().get("malgun gothic")
    if not faces:
        return None
    want = "bold" if bold else "regular"
    faces = sorted(faces, key=lambda f: 0 if want in f[2] else 1)
    for path, idx, _sty in faces:
        try:
            return ImageFont.truetype(path, px, index=idx)
        except Exception:
            continue
    return None


def _estimate_width(text: str, px: float) -> float:
    w = 0.0
    for ch in text:
        if ch == " ":
            w += 0.28
        elif "가" <= ch <= "힣" or "ㄱ" <= ch <= "ㆎ" or "一" <= ch <= "鿿":
            w += 0.95
        elif ch.isdigit() or ch.isascii():
            w += 0.58
        else:
            w += 0.9
    return w * px


def layout_params(style: dict, width: int, height: int) -> dict:
    """화면 크기·자막 스타일로 계산한 측정 값 (프론트 편집기도 같은 값 사용)."""
    k = min(width, height) / 1080.0
    css_size = max(10.0, float(style.get("size", 62)) * k)
    spacing_px = float(style.get("letter_spacing", 0) or 0) / 1000.0 * css_size
    margin_lr = round(60 * k)
    if style.get("box"):
        pad = css_size * 0.45 * 2
    else:
        pad = float(style.get("outline", 0) or 0) * k * 2
    usable = width - 2 * margin_lr - pad
    if style.get("pos_x") is not None:
        # 직접 위치 지정이면 가운데 기준으로 가장 가까운 화면 가장자리까지
        cx = float(style["pos_x"]) / 100.0 * width
        usable = min(usable, 2 * min(cx, width - cx) - pad)
    return {
        "font": style.get("font", "Malgun Gothic"),
        "bold": bool(style.get("bold", True)),
        "css_size_px": round(css_size, 2),
        "letter_spacing_px": round(spacing_px, 3),
        "max_px": round(max(120.0, usable * SAFE_WIDTH_RATIO), 1),
        "max_chars": int(style.get("max_chars", 16) or 16),
        "lines": 1 if style.get("lines", 2) == 1 else 2,
        "frame_width": width,
        "split_mode": "fill" if style.get("split_mode") == "fill" else "phrase",
        "phrase_chars": int(style.get("phrase_chars", 12) or 12),
    }


def make_measurer(style: dict, width: int, height: int) -> tuple[Callable[[str], float], dict]:
    params = layout_params(style, width, height)
    px = int(round(params["css_size_px"]))
    font = _load_font(params["font"], params["bold"], px)
    spacing = params["letter_spacing_px"]

    def measure(text: str) -> float:
        from app.production.subtitle_style import strip_marks

        t = strip_marks(text).strip()
        if not t:
            return 0.0
        if font is not None:
            try:
                base = float(font.getlength(t))
            except Exception:
                base = _estimate_width(t, px)
        else:
            base = _estimate_width(t, px)
        return base + spacing * max(0, len(t) - 1)

    params["font_found"] = font is not None
    return measure, params


# ---------------------------------------------------------------------------
# 자연스러운 끊어쓰기
# ---------------------------------------------------------------------------

def _break_cost(word: str, phrase: bool = False) -> float:
    """이 단어 뒤에서 자막 화면을 넘길 때의 부자연스러움 (낮을수록 자연스러움)."""
    w = word.strip()
    if _SENTENCE_END.search(w) and re.search(r"[.?!…]", w):
        return 0.0
    if _COMMA_END.search(w):
        return 1.0
    core = re.sub(r"[\"'”’)\]]+$", "", w)
    if re.search(r"(다|요|죠|까)$", core) and not core.endswith("보다"):
        return 0.5  # 마침표 없는 문장 끝 ("~보다"는 비교 조사라 제외)
    if _CONNECTIVE_END.search(core):
        return 1.5 if phrase else 2.5
    if phrase and len(core) >= 2:
        if _SUBJECT_END.search(core):
            return 1.5
        if _OTHER_PARTICLE_END.search(core):
            return 3.5
    return 6.0


def _glue_penalty(word: str) -> float:
    """뒤 단어와 붙어 있어야 자연스러운 단어(한·두·그·이 같은 한 글자 관형사, ~의) 뒤에서 끊을 때 감점."""
    core = re.sub(r"[\"'”’)\],.]+$", "", word.strip())
    if len(core) == 1 or core in _DETERMINERS:
        return 3.0
    if core.endswith("의"):
        return 2.0
    return 0.0


_BOUND_NOUNS = ("게", "것", "거", "수", "때", "줄", "데", "적", "뿐", "리", "바", "만큼", "대로", "듯", "척", "채", "지")


def _bound_next_penalty(next_word: str | None) -> float:
    """다음 단어가 의존명사(가진 '게', 할 '수', 그럴 '때'…)면 앞 단어와 떨어지면 어색함."""
    if not next_word:
        return 0.0
    core = re.sub(r"[\"'“”‘’(),.?!…]+", "", next_word.strip())
    for n in _BOUND_NOUNS:
        if core == n or (core.startswith(n) and len(core) <= len(n) + 2):
            return 3.0
    return 0.0


def _line_break_cost(word: str) -> float:
    """두 줄로 나눌 때 이 단어 뒤에서 줄을 바꾸는 부자연스러움."""
    w = word.strip()
    if re.search(r"[.?!…,，]", w[-2:] if len(w) >= 2 else w):
        return 0.0
    core = re.sub(r"[\"'”’)\]]+$", "", w)
    if _CONNECTIVE_END.search(core):
        return 0.6
    return 1.2 + _glue_penalty(w)


def _fit_lines(words: list[str], measure: Callable[[str], float], max_px: float, max_chars: int, lines: int) -> tuple[str, float] | None:
    """단어들을 한 화면(1~2줄)에 배치. 못 넣으면 None. (텍스트, 비용)"""
    one = " ".join(words)
    if measure(one) <= max_px and len(one) <= max_chars:
        return one, 0.0
    if lines < 2 or len(words) < 2:
        return None
    best: tuple[str, float] | None = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        wa, wb = measure(a), measure(b)
        if wa > max_px or wb > max_px or len(a) > max_chars or len(b) > max_chars:
            continue
        cost = abs(wa - wb) / max_px + _line_break_cost(words[i - 1]) + _bound_next_penalty(words[i])
        # 두 줄인데 줄 중간에 쉼표가 끼어 있으면 (쉼표에서 줄을 바꾸는 편이 자연스러움) 감점
        cost += 1.5 * sum(1 for w in words[:i - 1] + words[i:-1] if re.search(r"[,，]$", w))
        if best is None or cost < best[1]:
            best = (f"{a}\n{b}", cost)
    return best


def smart_split(text: str, measure: Callable[[str], float], params: dict) -> list[str]:
    """나레이션 → 자막 화면 목록 (각 항목은 1~2줄, \\n 줄바꿈)."""
    words = " ".join(str(text or "").split()).split(" ")
    words = [w for w in words if w]
    if not words:
        return []
    max_px = float(params["max_px"])
    max_chars = int(params["max_chars"])
    lines = int(params["lines"])
    phrase = params.get("split_mode", "phrase") != "fill"
    if phrase:
        # 짧게 끊기: 한 화면 = 한 줄, 글자 수는 phrase_chars 까지 (화면 폭도 넘지 않게)
        lines = 1
        max_chars = int(params.get("phrase_chars", 12) or 12)
    base_cost = 1.0 if phrase else 3.0
    short_ratio = 0.12 if phrase else 0.28
    n = len(words)
    inf = float("inf")
    best = [inf] * (n + 1)
    prev = [-1] * (n + 1)
    layout: list[str | None] = [None] * (n + 1)
    best[0] = 0.0
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            if best[i] == inf:
                continue
            chunk = words[i:j]
            fitted = _fit_lines(chunk, measure, max_px, max_chars, lines)
            forced = False
            if fitted is None:
                if j - i == 1:
                    # 단어 하나가 너무 긴 경우: 그대로 한 화면 (어쩔 수 없음)
                    fitted = (chunk[0], 50.0)
                    forced = True
                else:
                    # 더 앞에서 시작하면 더 길어지므로 중단
                    break
            text_c, line_cost = fitted
            cost = base_cost + line_cost  # 화면 하나당 기본 비용 → 너무 잘게 쪼개지 않음
            if j < n:
                cost += _break_cost(words[j - 1], phrase) + _glue_penalty(words[j - 1]) + _bound_next_penalty(words[j])
            # 화면 중간에 문장이 끝나고 다음 문장이 이어지면 감점 ("…갔다. 정상까지")
            for w in chunk[:-1]:
                if re.search(r"[.?!…][\"'”’)\]]*$", w):
                    cost += 4.0
            # 너무 짧은 화면 감점 (한두 단어만 덩그러니)
            if not forced and measure(text_c.replace("\n", " ")) < max_px * short_ratio and n > 1:
                cost += 2.0
            total = best[i] + cost
            if total < best[j]:
                best[j] = total
                prev[j] = i
                layout[j] = text_c
    out: list[str] = []
    j = n
    while j > 0:
        out.append(layout[j] or "")
        j = prev[j]
    return list(reversed(out))


# ---------------------------------------------------------------------------
# 씬별 자막
# ---------------------------------------------------------------------------

def _visible_len(text: str) -> int:
    return max(1, len(re.sub(r"\s", "", text)))


def timed(texts: list[str], start: float, end: float) -> list[dict]:
    """자막 화면들을 [start, end] 구간에 글자 수 비율로 배치."""
    texts = [t for t in texts if t.strip()]
    if not texts:
        return []
    end = max(end, start + 0.3 * len(texts))
    total = sum(_visible_len(t) for t in texts)
    out: list[dict] = []
    cur = start
    for idx, t in enumerate(texts):
        dur = (end - start) * _visible_len(t) / total
        nxt = end if idx == len(texts) - 1 else cur + dur
        out.append({"start": round(cur, 3), "end": round(nxt, 3), "text": t})
        cur = nxt
    return out


def manual_cues(scene: dict) -> list[str] | None:
    """씬에 저장된 직접 수정 자막 (나레이션이 그 뒤로 바뀌었으면 None)."""
    cues = scene.get("subtitle_cues")
    if not isinstance(cues, list) or not cues:
        return None
    made_for = scene.get("subtitle_cues_narration")
    if made_for is not None and " ".join(str(made_for).split()) != " ".join(str(scene.get("narration", "")).split()):
        return None
    texts = [str(c).replace("\r", "").strip() for c in cues if str(c).strip()]
    return texts or None


def scene_cue_texts(scene: dict, measure: Callable[[str], float], params: dict) -> tuple[list[str], str]:
    """(자막 화면 목록, "manual" | "auto")."""
    m = manual_cues(scene)
    if m:
        return m, "manual"
    return smart_split(str(scene.get("narration", "")), measure, params), "auto"


def project_measurer(project_dir: Path):
    from app.production.project_settings import get_frame_size
    from app.production.subtitle_style import read_subtitle_style

    width, height = get_frame_size(project_dir)
    style = read_subtitle_style(project_dir)
    measure, params = make_measurer(style, width, height)
    return measure, params, style


def smart_split_items(items: list[dict], measure, params) -> list[dict]:
    """[{start,end,text}] 목록을 각각 자연스럽게 나눠 시간 배분."""
    out: list[dict] = []
    for it in items:
        texts = smart_split(str(it.get("text", "")), measure, params)
        out.extend(timed(texts, float(it.get("start", 0.0)), float(it.get("end", 0.0))))
    return out


def final_timeline_subtitles(project_dir: Path, raw_items: list[dict]) -> list[dict]:
    """전체 나레이션(output_1.2x.wav / final.mp4) 기준 자막.

    - 씬 구조 프로젝트: scene_data 의 씬별 음성 구간 안에 그 씬 자막(직접 수정 우선)을 배치
    - 그 외: 나레이션 블록마다 자연스럽게 나누고, 직접 수정한 씬은 그 씬 시간 구간을 덮어씀
    """
    import json

    from app.production.service import SCENE_DATA_FILENAME, VIDEO_SCENES_FILENAME
    from app.production.structured_scenes import is_structured_project

    measure, params, _style = project_measurer(project_dir)
    try:
        scenes = json.loads((project_dir / VIDEO_SCENES_FILENAME).read_text(encoding="utf-8"))
    except Exception:
        scenes = []
    by_id = {int(sc.get("scene_id", 0)): sc for sc in scenes if isinstance(sc, dict)}

    from app.production.structured_scenes import uses_scene_voices

    if uses_scene_voices(project_dir):
        try:
            sc_data = json.loads((project_dir / SCENE_DATA_FILENAME).read_text(encoding="utf-8"))
        except Exception:
            sc_data = []
        out: list[dict] = []
        ok = bool(sc_data)
        for item in sc_data:
            sc = by_id.get(int(item.get("scene_id", 0)))
            blocks = item.get("text_blocks") or []
            if sc is None or not blocks:
                ok = False
                break
            if sc.get("clip_mode") == "finished":
                continue
            start = float(blocks[0].get("start", item.get("start", 0.0)))
            end = float(blocks[-1].get("end", item.get("end", start)))
            texts, _src = scene_cue_texts(sc, measure, params)
            out.extend(timed(texts, start, end))
        if ok:
            return out

    out = smart_split_items(raw_items, measure, params)
    for sid, sc in by_id.items():
        m = manual_cues(sc)
        if not m:
            continue
        start = float(sc.get("start", 0.0))
        voice = float(sc.get("voice_duration") or 0.0)
        end = start + voice if voice > 0 else float(sc.get("end", start))
        out = [c for c in out if not (start <= (c["start"] + c["end"]) / 2 <= end)]
        out.extend(timed(m, start, end))
    out.sort(key=lambda c: c["start"])
    return out


def scene_preview_subtitles(project_dir: Path, scene: dict, sub_end: float) -> list[dict]:
    """씬 미리보기/최종 클립용 (씬 안의 0초 ~ 나레이션 끝)."""
    if scene.get("clip_mode") == "finished":
        return []
    measure, params, _style = project_measurer(project_dir)
    texts, _src = scene_cue_texts(scene, measure, params)
    return timed(texts, 0.0, sub_end)


def describe_scene_subtitles(project_dir: Path, scene: dict) -> dict:
    """씬 자막 편집기용 정보."""
    measure, params, _style = project_measurer(project_dir)
    auto = smart_split(str(scene.get("narration", "")), measure, params)
    manual = manual_cues(scene)
    current = manual or auto

    def report(texts: list[str]) -> list[dict]:
        rows = []
        for t in texts:
            lines = t.split("\n")
            rows.append({
                "text": t,
                "lines": [{"text": ln, "px": round(measure(ln), 1), "chars": len(ln)} for ln in lines],
                "too_many_lines": len(lines) > params["lines"],
                "overflow": any(measure(ln) > params["max_px"] for ln in lines),
            })
        return rows

    stale = bool(scene.get("subtitle_cues")) and manual is None
    return {
        "scene_id": int(scene.get("scene_id", 0)),
        "narration": str(scene.get("narration", "")),
        "source": "manual" if manual else "auto",
        "manual_outdated": stale,
        "auto": auto,
        "cues": current,
        "report": report(current),
        "params": params,
        "voice_duration": scene.get("voice_duration"),
    }
