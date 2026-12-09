"""✨ 직접 스타일 입력 → 이미지/영상 프롬프트 변환 + 내 스타일 저장.

사용 흐름
1. 제작 설정에서 [✍️ 직접 스타일 입력]을 고르고 한국어로 느낌을 적음
   (예: "90년대 손그림 극장판 애니메이션 느낌에 따뜻한 조명, 생활감 있는 실내 배경")
2. [✨ 프롬프트로 변환] → AI(OpenAI)가 영어로
   - style_hint        : 그림체·색감·조명만 담은 짧은 스타일 문장 (씬 프롬프트 앞에 들어감)
   - image_directive   : 스타일 기본 이미지 지시문 (주인공·배경이 같은 질감으로 자연스럽게 + 레퍼런스 얼굴 유지)
   - video_directive   : 스타일 기본 영상 지시문 (그림체에 맞는 움직임 + 얼굴 유지)
   - world_hint        : 장소·시대 표현은 세계관 칸으로 옮기도록 따로 뽑음 (한국어)
   를 만들어 돌려줌. 저장은 화면에서 확인 후 [적용]을 눌러야 됨.
3. AI 연결(OPENAI_API_KEY)이 없거나 실패하면 키워드 사전으로 간단히 변환

화면비(9:16 / 16:9)는 프로젝트 설정에서 따로 붙이므로 변환 결과에는 넣지 않습니다.
특정 스튜디오·작가 이름은 특징 묘사로 바꿉니다.

내 스타일 목록은 config/custom_styles.json 에 저장되어 모든 프로젝트에서 같이 씁니다.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Callable

from app.production.project_settings import strip_aspect_phrases

CUSTOM_STYLES_FILENAME = "custom_styles.json"
MAX_SAVED_STYLES = 60

# 특정 스튜디오·작가 이름 → 특징 묘사 (AI 실패 시 대체 변환 + AI 결과 안전 처리에 공통 사용)
NAME_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    (r"지브리|ghibli|미야자키|miyazaki", "warm hand-painted 1990s theatrical anime look"),
    (r"신카이|shinkai", "luminous highly detailed anime backgrounds with dramatic sky light"),
    (r"픽사|pixar|디즈니|disney|드림웍스|dreamworks", "stylized 3D animated feature look"),
    (r"웨스\s*앤더슨|wes\s*anderson", "symmetrical pastel storybook composition"),
    (r"팀\s*버튼|tim\s*burton", "whimsical gothic storybook look"),
    (r"아라키|araki|죠죠|jojo", "bold dramatic manga inking"),
    (r"토리야마|toriyama", "clean rounded 1980s manga style"),
)

# 키워드 사전 (한국어/영어 → 영어 묘사). (패턴, 스타일 문구, 움직임 문구)
_KEYWORDS: tuple[tuple[str, str, str], ...] = (
    (r"90년대|90's|90s|1990", "1990s hand-drawn look", ""),
    (r"80년대|80's|80s|1980", "1980s retro look", ""),
    (r"70년대|70s|1970", "1970s vintage look", ""),
    (r"손그림|hand[- ]?drawn|수작업", "hand-drawn linework", "hand-drawn limited animation"),
    (r"극장판|theatrical|영화\s*같|시네마틱|cinematic", "theatrical animated film quality", "cinematic camera moves"),
    (r"애니|anime|아니메", "Japanese anime style, soft cel shading", "2D anime motion with subtle held frames"),
    (r"웹툰|webtoon|만화|manga|코믹", "clean digital comic linework, flat cel coloring", "motion comic parallax"),
    (r"수채|watercolor", "soft watercolor textures", "gentle painterly motion"),
    (r"유화|oil\s*paint", "rich oil painting brushwork", "slow painterly motion"),
    (r"수묵|먹|ink\s*wash", "East Asian ink-wash painting", "drifting ink and mist"),
    (r"파스텔|pastel", "soft pastel color palette", ""),
    (r"클레이|점토|clay", "handcrafted claymation miniature look", "stop-motion movement"),
    (r"3d|쓰리디|입체", "stylized 3D render, soft global illumination", "smooth 3D character animation"),
    (r"실사|photoreal|사실적|live[- ]?action", "photorealistic cinematic photography", "natural live-action motion"),
    (r"픽셀|pixel", "pixel art", "sprite-like stepped motion"),
    (r"네온|neon|사이버", "neon cyberpunk lighting", "flickering neon light"),
    (r"따뜻|warm|포근|아늑", "cozy warm lighting, warm color temperature", "soft warm light flicker"),
    (r"차가|cold|쿨톤", "cool blue color grading", ""),
    (r"어두|dark|느와르|noir", "moody low-key lighting, deep shadows", "slow tense camera moves"),
    (r"밝|bright|화사", "bright airy lighting", ""),
    (r"빈티지|레트로|vintage|retro|복고", "nostalgic vintage film grain", "subtle film grain flicker"),
    (r"필름|film\s*grain|vhs", "analog film grain", "analog film flicker"),
    (r"흑백|black\s*and\s*white|모노", "black and white monochrome", ""),
    (r"생활감|lived[- ]?in|일상", "lived-in everyday details", ""),
    (r"디테일|detailed|섬세", "richly detailed painted backgrounds", ""),
    (r"귀여|cute|kawaii", "cute rounded character design", "bouncy playful motion"),
    (r"동화|storybook|그림책", "storybook illustration", "gentle page-like camera pans"),
)

# 장소·시대 표현 → 세계관 칸으로 옮기도록 안내
_WORLD_PATTERNS = (
    r"[가-힣A-Za-z0-9 ]{0,12}(?:실내|실외|거실|주방|부엌|교실|학교|사무실|회사|카페|거리|골목|도시|시골|마을|숲|바다|해변|집|아파트|병원|연구실|실험실|궁궐|시장|공원|지하철|우주|배경)",
    r"(?:조선|고려|삼국|근대|현대|미래|중세)\s*시대?",
)

_SYSTEM_PROMPT = """You turn a short Korean (or English) description of a desired visual style into prompt text for AI image and video generators used to make YouTube Shorts.
Return ONLY a JSON object with these keys:
- "style_hint": English, 25-50 words, comma-separated phrases describing ONLY the look: medium/art style, era feel, linework, shading, color palette, lighting, texture/grain, mood. End with "no text, no subtitles". Do NOT mention specific places, rooms, people, actions or story content. Do NOT include an aspect ratio.
- "image_directive": English, 1-3 sentences in the same pattern as this example: "Hand-drawn 1980s-90s cel animation look: the protagonist and the hand-painted watercolor background share the same warm film grain, line weight and color palette so the character blends naturally into the scene. Keep the protagonist's face, hairstyle and outfit identical to the reference." Describe how the protagonist and background share the SAME style, lighting and texture, and always end by keeping the protagonist identical to the reference.
- "video_directive": English, 1-2 sentences describing motion that fits this style (frame feel, camera movement speed, light/particle effects) and ending with keeping the protagonist's face and outfit consistent, no morphing.
- "world_hint": Korean. If the description contains places, settings or eras (e.g. "생활감 있는 실내 배경", "1960년대 시골"), rewrite them as one short Korean sentence suitable for a story-world field; otherwise "".
- "title": Korean, 2-6 words naming this style (e.g. "90년대 따뜻한 애니").
Rules: never use names of real studios, companies, directors or artists (e.g. Ghibli, Pixar, Disney, Miyazaki, Shinkai); describe their visual traits instead. Keep the user's intent; you may add closely related visual details that make the result consistent. Output valid JSON only."""


# ---------------------------------------------------------------- helpers


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def scrub_names(text: str) -> tuple[str, list[str]]:
    """스튜디오·작가 이름을 특징 묘사로 바꿉니다. (바꾼 문장, 바꾼 이름 목록)"""
    replaced: list[str] = []
    out = text or ""
    for pattern, desc in NAME_REPLACEMENTS:
        rx = re.compile(r"(?i)(?:in the style of\s+|스타일의?\s*)?(?:" + pattern + r")(?:\s*(?:style|스타일|풍|느낌))?")
        if rx.search(out):
            replaced.extend(m.group(0).strip() for m in rx.finditer(out))
            out = rx.sub(desc, out)
    return _clean(out), replaced


def _finish(style_hint: str) -> str:
    s = strip_aspect_phrases(style_hint)
    s = re.sub(r"(?i),?\s*no\s+text(?:,?\s*no\s+subtitles)?\.?$", "", s).strip(" ,.")
    return f"{s}, no text, no subtitles" if s else "no text, no subtitles"


def extract_world_hint(description: str) -> str:
    found: list[str] = []
    for pattern in _WORLD_PATTERNS:
        for m in re.finditer(pattern, description or ""):
            frag = m.group(0).strip(" ,.")
            frag = re.sub(r"^(?:에|과|와|및|그리고|,)\s*", "", frag)
            if frag and frag not in found:
                found.append(frag)
    return ", ".join(found)


def fallback_convert(description: str) -> dict:
    """AI 없이 키워드 사전으로 변환 (결과는 단순하지만 바로 쓸 수 있음)."""
    desc = _clean(description)
    scrubbed, replaced = scrub_names(desc)
    low = scrubbed.lower()
    looks: list[str] = []
    moves: list[str] = []
    for pattern, look, move in _KEYWORDS:
        if re.search(pattern, low, re.I):
            if look and look not in looks:
                looks.append(look)
            if move and move not in moves:
                moves.append(move)
    # 사전에 없는 영어 문구는 그대로 살림
    english = [p.strip() for p in re.split(r"[,/]", scrubbed) if re.fullmatch(r"[A-Za-z0-9 \-'&.]+", p.strip() or "x") and p.strip()]
    for p in english:
        if p.lower() not in (x.lower() for x in looks):
            looks.append(p)
    if not looks:
        looks = ["distinctive illustrated look", "consistent color palette", "soft cinematic lighting"]
    style_hint = _finish(", ".join(looks))
    look_short = ", ".join(looks[:3])
    image_directive = (
        f"{look_short[0].upper() + look_short[1:]}: the protagonist and the background are rendered in the same style, "
        "with the same linework, texture, color palette and lighting so the character blends naturally into the scene. "
        "Keep the protagonist's face, hairstyle and outfit identical to the reference."
    )
    motion = ", ".join(moves[:3]) or "gentle natural motion with slow camera moves"
    video_directive = (
        f"{motion[0].upper() + motion[1:]} that matches the {looks[0]}; "
        "keep the protagonist's face and outfit consistent in every frame, no morphing."
    )
    title = desc[:18] + ("…" if len(desc) > 18 else "")
    return {
        "style_hint": style_hint,
        "image_directive": image_directive,
        "video_directive": video_directive,
        "world_hint": extract_world_hint(desc),
        "title": title or "내 스타일",
        "replaced_names": replaced,
        "source": "fallback",
    }


def _parse_json(content: str) -> dict:
    c = (content or "").strip()
    c = re.sub(r"^```(?:json)?\s*|\s*```$", "", c)
    start, end = c.find("{"), c.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("AI 응답에서 JSON을 찾지 못했어요.")
    data = json.loads(c[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("AI 응답 형식이 올바르지 않아요.")
    return data


def normalize_result(data: dict, description: str, source: str) -> dict:
    replaced: list[str] = []
    out: dict = {}
    for key in ("style_hint", "image_directive", "video_directive"):
        txt, names = scrub_names(_clean(data.get(key, "")))
        replaced.extend(names)
        out[key] = txt
    if not out["style_hint"]:
        raise ValueError("스타일 문장이 비어 있어요.")
    out["style_hint"] = _finish(out["style_hint"])
    out["image_directive"] = strip_aspect_phrases(out["image_directive"]) or fallback_convert(description)["image_directive"]
    out["video_directive"] = strip_aspect_phrases(out["video_directive"]) or fallback_convert(description)["video_directive"]
    if out["image_directive"] and not out["image_directive"].endswith("."):
        out["image_directive"] += "."
    if out["video_directive"] and not out["video_directive"].endswith("."):
        out["video_directive"] += "."
    out["world_hint"] = _clean(data.get("world_hint", ""))
    out["title"] = _clean(data.get("title", ""))[:30] or fallback_convert(description)["title"]
    _, user_names = scrub_names(description)
    out["replaced_names"] = sorted(set(replaced + user_names))
    out["source"] = source
    return out


def convert_style(description: str, ask_ai: Callable[[str, str], str] | None) -> dict:
    """한국어 스타일 설명 → 프롬프트. ask_ai(system, user) -> 응답 문자열. 없거나 실패하면 키워드 변환."""
    desc = _clean(description)
    if not desc:
        raise ValueError("원하는 스타일 느낌을 먼저 적어 주세요.")
    if len(desc) > 600:
        desc = desc[:600]
    if ask_ai is None:
        res = fallback_convert(desc)
        res["warning"] = "AI 연결(OPENAI_API_KEY)이 없어 키워드 변환으로 만들었어요. 문장을 직접 다듬어 주세요."
        return res
    try:
        raw = ask_ai(_SYSTEM_PROMPT, f"Style description:\n{desc}")
        return normalize_result(_parse_json(raw), desc, "ai")
    except Exception as exc:  # noqa: BLE001 - 어떤 실패든 대체 변환으로
        res = fallback_convert(desc)
        res["warning"] = f"AI 변환에 실패해 키워드 변환으로 만들었어요 ({str(exc)[:120]}). 문장을 직접 다듬어 주세요."
        return res


def openai_asker(api_key: str, model: str) -> Callable[[str, str], str]:
    def ask(system: str, user: str) -> str:
        from openai import OpenAI

        client = OpenAI(api_key=api_key, timeout=40)
        resp = client.chat.completions.create(
            model=model or "gpt-4.1-mini",
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.4,
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or ""

    return ask


# ---------------------------------------------------------------- 내 스타일 저장


def _styles_path(config_dir: Path) -> Path:
    return config_dir / CUSTOM_STYLES_FILENAME


def list_saved_styles(config_dir: Path) -> list[dict]:
    try:
        data = json.loads(_styles_path(config_dir).read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [s for s in data if isinstance(s, dict) and s.get("id") and s.get("style_hint")]


def _write_styles(config_dir: Path, styles: list[dict]) -> None:
    config_dir.mkdir(parents=True, exist_ok=True)
    path = _styles_path(config_dir)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(styles, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def save_style(config_dir: Path, item: dict) -> dict:
    name = _clean(item.get("name", ""))[:30]
    style_hint = _clean(item.get("style_hint", ""))
    if not name:
        raise ValueError("저장할 스타일 이름을 적어 주세요.")
    if not style_hint:
        raise ValueError("스타일 문장이 비어 있어요.")
    styles = list_saved_styles(config_dir)
    entry = {
        "id": "",
        "name": name,
        "source_text": _clean(item.get("source_text", ""))[:600],
        "style_hint": style_hint,
        "image_directive": _clean(item.get("image_directive", "")),
        "video_directive": _clean(item.get("video_directive", "")),
        "world_hint": _clean(item.get("world_hint", "")),
        "saved_at": time.time(),
    }
    # 같은 이름이면 덮어쓰기
    existing = next((s for s in styles if s.get("name") == name), None)
    entry["id"] = existing["id"] if existing else uuid.uuid4().hex[:10]
    styles = [s for s in styles if s.get("id") != entry["id"]]
    styles.insert(0, entry)
    _write_styles(config_dir, styles[:MAX_SAVED_STYLES])
    return entry


def delete_style(config_dir: Path, style_id: str) -> bool:
    styles = list_saved_styles(config_dir)
    left = [s for s in styles if s.get("id") != style_id]
    if len(left) == len(styles):
        return False
    _write_styles(config_dir, left)
    return True
