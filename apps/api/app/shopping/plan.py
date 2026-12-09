"""🧠 Claude 스킬 연결: 스킬용 브리프 만들기 + 스킬이 만든 campaign.json 가져오기.

campaign.json (스킬이 내보내는 형식, 느슨하게 받음)
{
  "version": 1,
  "product": {"name": "...", "url": "..."},
  "videos": [
    {"index": 1, "format": "리뷰", "title": "...", "thumbnail_text": "...",
     "script": "12~15초 스크립트 전체", "spoken_lines": ["실제로 말하는 한국어 대사"], "cta": "...",
     "youtube_description": "...", "seo_tags": ["#..."], "tiktok": "...", "instagram": "..."}
  ]
}
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PLAN_FILE = "plan/campaign.json"

FORMATS = {
    "review": "리뷰", "product_review": "리뷰", "리뷰": "리뷰", "내돈내산": "리뷰", "내돈내산 리뷰": "리뷰",
    "unboxing": "언박싱", "언박싱": "언박싱", "하울": "언박싱", "언박싱/하울": "언박싱",
    "value": "시연", "demo": "시연", "가성비": "시연", "시연": "시연", "가성비 비교": "시연", "가성비 비교/시연": "시연",
    "recommend": "추천", "grwm": "추천", "꿀템": "추천", "추천": "추천", "꿀템 추천": "추천",
    "asmr": "ASMR", "ASMR": "ASMR",
    "benchmark": "가이드형", "가이드형": "가이드형", "벤치마킹": "가이드형",
}

_ALIASES = {
    "index": ("index", "no", "번호", "id"),
    "format": ("format", "포맷", "type"),
    "title": ("title", "제목"),
    "thumbnail_text": ("thumbnail_text", "thumbnail", "썸네일", "썸네일 문구", "썸네일문구"),
    "script": ("script", "스크립트", "쇼츠 스크립트", "shorts_script"),
    "spoken_lines": ("spoken_lines", "dialogue", "대사", "발화", "spoken"),
    "cta": ("cta", "CTA"),
    "youtube_description": ("youtube_description", "description", "유튜브 설명", "유튜브설명"),
    "seo_tags": ("seo_tags", "tags", "태그", "SEO 태그"),
    "tiktok": ("tiktok", "틱톡"),
    "instagram": ("instagram", "인스타", "인스타그램"),
}


def _pick(d: dict, key: str):
    for a in _ALIASES[key]:
        if a in d and d[a] not in (None, ""):
            return d[a]
    return None


def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        parts = re.split(r"[\n,]+", v)
    elif isinstance(v, list):
        parts = [str(x) for x in v]
    else:
        parts = [str(v)]
    return [p.strip() for p in parts if p.strip()]


def _spoken_from_script(script: str) -> list[str]:
    """스크립트에서 [발화] 줄이나 따옴표 안 대사를 뽑음. 없으면 행동 묘사((…))를 뺀 문장."""
    m = re.findall(r"\[발화\]\s*[:：]?\s*(.+)", script)
    if m:
        return [x.strip().strip('"“”') for x in m if x.strip()]
    quoted = re.findall(r"[\"“]([^\"”]{2,})[\"”]", script)
    if quoted:
        return [q.strip() for q in quoted]
    cleaned = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", script)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    return [" ".join(" ".join(lines).split())] if lines else []


def clean_line(text, keep_newlines: bool = False) -> str:
    """대사 정리: 글자 그대로 들어온 \\n·따옴표·여러 칸 공백 정리."""
    s = str(text or "").replace("\\n", "\n").replace("\r", "")
    s = s.strip().strip('"').strip("“”").strip()
    if not keep_newlines:
        s = " ".join(s.split())
    return s


def normalize_video(raw: dict, fallback_index: int) -> dict:
    idx = _pick(raw, "index")
    try:
        idx = int(idx)
    except (TypeError, ValueError):
        idx = fallback_index
    fmt_raw = str(_pick(raw, "format") or "").strip()
    fmt = FORMATS.get(fmt_raw, FORMATS.get(fmt_raw.lower(), fmt_raw or "기타"))
    script = str(_pick(raw, "script") or "").strip()
    raw_spoken = _pick(raw, "spoken_lines")
    spoken = _as_list(raw_spoken) if not isinstance(raw_spoken, str) else [x.strip() for x in raw_spoken.splitlines() if x.strip()]
    # AI 가 줄바꿈을 글자 그대로("\\n") 넣는 경우가 있어서 실제 줄로 나눔 (자막에 \n 이 찍히던 오류)
    spoken = [y.strip() for x in spoken for y in clean_line(x, keep_newlines=True).split("\n") if y.strip()]
    # 대사 칸이 아예 없을 때만 스크립트에서 뽑음 (ASMR 처럼 "spoken_lines": [] 이면 대사 없음 그대로)
    has_spoken_key = any(a in raw for a in _ALIASES["spoken_lines"])
    if not spoken and script and not has_spoken_key:
        spoken = _spoken_from_script(script)
    tags = _as_list(_pick(raw, "seo_tags"))
    tags = [t if t.startswith("#") else f"#{t.lstrip('#')}" for t in tags]
    cuts = []
    for c in raw.get("cuts") or []:
        if not isinstance(c, dict):
            continue
        try:
            secs = round(max(0.5, float(c.get("seconds") or 0)), 2)
        except (TypeError, ValueError):
            secs = 0.0
        cuts.append({
            "seconds": secs,
            "role": str(c.get("role") or "").strip(),
            "image": str(c.get("image") or "").strip(),
            "motion": str(c.get("motion") or "").strip(),
            "sound": str(c.get("sound") or "").strip(),
            "line": clean_line(c.get("line")),
            "guide": str(c.get("guide") or "").strip(),
            "action_ko": str(c.get("action_ko") or "").strip(),
            "camera_ko": str(c.get("camera_ko") or "").strip(),
            "background_ko": str(c.get("background_ko") or "").strip(),
            "screen_text": str(c.get("screen_text") or "").strip(),
        })
    if cuts:
        # 복제형: 대사 = 컷별 대사, 장면 = 컷별 장면
        spoken = [c["line"] for c in cuts if c["line"]]
    callouts = [c.strip().strip("#") for c in _as_list(raw.get("callouts") or raw.get("points") or []) if c.strip()][:3]
    shots = []
    for sh in raw.get("shots") or []:
        if isinstance(sh, dict):
            shots.append({k: str(sh.get(k) or "").strip() for k in ("image", "motion", "sound")})
    return {
        "shots": shots or [{"image": c["image"], "motion": c["motion"], "sound": c["sound"]} for c in cuts],
        "cuts": cuts,
        "callouts": callouts,
        "index": idx,
        "format": fmt,
        "title": str(_pick(raw, "title") or "").strip(),
        "thumbnail_text": str(_pick(raw, "thumbnail_text") or "").strip(),
        "script": script,
        "spoken_lines": spoken,
        "cta": str(_pick(raw, "cta") or "").strip(),
        "youtube_description": str(_pick(raw, "youtube_description") or "").strip(),
        "seo_tags": tags,
        "tiktok": str(_pick(raw, "tiktok") or "").strip(),
        "instagram": str(_pick(raw, "instagram") or "").strip(),
    }


def parse_plan_text(text: str) -> dict:
    """붙여 넣은 글에서 JSON 을 찾아 읽음 (```json 블록, 앞뒤 설명 글 허용)."""
    s = (text or "").strip()
    if not s:
        raise ValueError("campaign.json 내용을 붙여 넣어 주세요")
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    else:
        a, b = s.find("{"), s.rfind("}")
        if a < 0 or b <= a:
            raise ValueError("JSON 형식을 찾지 못했어요 ({ … } 로 된 내용이 필요해요)")
        s = s[a: b + 1]
    try:
        data = json.loads(s)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 을 읽지 못했어요: {exc.msg} (줄 {exc.lineno})") from exc
    return normalize_plan(data)


def normalize_plan(data) -> dict:
    if isinstance(data, list):
        data = {"videos": data}
    if not isinstance(data, dict):
        raise ValueError("campaign.json 형식이 아니에요")
    raw_videos = data.get("videos") or data.get("items") or data.get("영상") or []
    if not isinstance(raw_videos, list) or not raw_videos:
        raise ValueError("videos 목록이 비어 있어요")
    videos: list[dict] = []
    seen: set[int] = set()
    for i, raw in enumerate(raw_videos, start=1):
        if not isinstance(raw, dict):
            continue
        v = normalize_video(raw, i)
        while v["index"] in seen:
            v["index"] += 1
        seen.add(v["index"])
        videos.append(v)
    videos.sort(key=lambda v: v["index"])
    product = data.get("product") if isinstance(data.get("product"), dict) else {}
    return {"version": 1, "product": product, "videos": videos}


def read_plan(path: Path) -> dict | None:
    try:
        data = json.loads((path / PLAN_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def write_plan(path: Path, plan: dict) -> dict:
    (path / "plan").mkdir(parents=True, exist_ok=True)
    (path / PLAN_FILE).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def update_video(path: Path, index: int, patch: dict) -> dict:
    plan = read_plan(path)
    if not plan:
        raise ValueError("플랜이 아직 없어요")
    for v in plan["videos"]:
        if int(v.get("index", 0)) == index:
            for k in ("title", "thumbnail_text", "cta", "youtube_description", "tiktok", "instagram", "format"):
                if k in patch and patch[k] is not None:
                    v[k] = str(patch[k]).strip()
            if "spoken_lines" in patch and patch["spoken_lines"] is not None:
                v["spoken_lines"] = _as_list(patch["spoken_lines"]) if not isinstance(patch["spoken_lines"], str) else [
                    x.strip() for x in str(patch["spoken_lines"]).splitlines() if x.strip()
                ]
            if patch.get("cut_lines") is not None and v.get("cuts"):
                lines = list(patch["cut_lines"])
                for i, c in enumerate(v["cuts"]):
                    if i < len(lines) and lines[i] is not None:
                        c["line"] = clean_line(lines[i])
                v["spoken_lines"] = [c["line"] for c in v["cuts"] if c["line"]]
            if "callouts" in patch and patch["callouts"] is not None:
                c = patch["callouts"]
                items = re.split(r"[,\n]", c) if isinstance(c, str) else _as_list(c)
                v["callouts"] = [x.strip() for x in items if x.strip()][:3]
            if "seo_tags" in patch and patch["seo_tags"] is not None:
                v["seo_tags"] = [t if t.startswith("#") else f"#{t}" for t in _as_list(patch["seo_tags"])]
            write_plan(path, plan)
            return v
    raise ValueError(f"{index}번 영상이 플랜에 없어요")


# 음악만 나오는 영상은 음성 인식이 엉뚱한 언어로 문장을 지어내는 경우가 있어서, 믿을 만한 언어일 때만 브리프에 넣음
TRUSTED_STT_LANGS = {"english", "en", "korean", "ko", "japanese", "ja", "chinese", "zh", "spanish", "es", "german", "de", "french", "fr"}


def clean_coupang_url(url: str) -> str:
    """쿠팡 상품 링크에서 광고·추적 꼬리를 떼고 상품 번호만 남김."""
    from urllib.parse import parse_qs, urlparse

    u = (url or "").strip()
    if not u:
        return ""
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    pr = urlparse(u)
    host = pr.netloc.lower()
    m = re.search(r"/vp/products/(\d+)", pr.path)
    if "coupang.com" not in host or not m or host.startswith("link."):
        return u
    q = parse_qs(pr.query)
    keep = [f"{k}={q[k][0]}" for k in ("itemId", "vendorItemId") if q.get(k)]
    return f"https://www.coupang.com/vp/products/{m.group(1)}" + (("?" + "&".join(keep)) if keep else "")


# ---------------------------------------------------------------------------
# 스킬용 브리프
# ---------------------------------------------------------------------------

def build_brief(path: Path, state: dict, analysis: dict | None, transcript: dict | None, count: int = 5) -> str:
    prod = state.get("product") or {}
    guide = state.get("guide") or {}
    images = sorted(p.name for p in (path / "product" / "images").glob("*") if p.is_file())
    inbox = (path / "inbox").resolve()
    plan_path = (path / PLAN_FILE).resolve()
    lines = [
        "쇼핑 쇼츠 만들어줘 (aion-shopping-shorts-factory). 아래 정보로 진행해 줘.",
        "",
        "## 상품",
        f"- 상품명: {prod.get('name') or state.get('name')}",
    ]
    if prod.get("coupang_url"):
        lines.append(f"- 상품 링크: {clean_coupang_url(prod['coupang_url'])}")
    if prod.get("price"):
        lines.append(f"- 가격: {prod['price']}")
    if prod.get("notes"):
        lines.append(f"- 메모: {prod['notes']}")
    if images:
        lines.append(f"- 상품 이미지: {len(images)}장 (이 대화에 첨부할게) — 폴더: {(path / 'product' / 'images').resolve()}")
    lines += ["", f"## 만들 개수: {count}개 (포맷 5종 균등)"]
    if guide:
        lines += [
            "",
            "## 가이드 영상 (구조만 참고 — 원문 대사·영상·브랜드는 쓰지 말 것)",
            f"- 링크: {guide.get('url', '')}",
            f"- 제목: {guide.get('title', '')} / 길이 {guide.get('duration_seconds', '?')}초 / 조회수 {guide.get('view_count', '?')}",
        ]
        if analysis:
            hook = analysis.get("hook") or {}
            lines.append(f"- 훅: {hook.get('type', '')} — {hook.get('first_3s', '')}")
            for t in (analysis.get("timeline") or [])[:8]:
                if isinstance(t, dict):
                    lines.append(f"  · {t.get('t', '')}: {t.get('screen', '')}")
            if analysis.get("persuasion"):
                lines.append(f"- 설득 흐름: {analysis['persuasion']}")
            if analysis.get("cut_rhythm"):
                lines.append(f"- 컷 리듬: {analysis['cut_rhythm']}")
        lines.append("- 1번 영상은 이 가이드 구조를 따른 '가이드형', 나머지는 포맷별로. 다른 포맷도 가이드의 훅 방식·컷 리듬은 참고.")
    lines += [
        "",
        "## short_auto 연동 (꼭 지켜줘)",
        "1. 영상 생성 전에 아래 형식의 campaign.json 을 먼저 보여줘 (카피 7종 + 실제 말하는 한국어 대사).",
        f"   저장 위치: {plan_path}",
        "2. 클립 파일 이름은 번호_포맷.mp4 (예: 001_리뷰.mp4, 002_언박싱.mp4). 15초가 넘어 여러 클립이면 001_가이드형_p1.mp4, 001_가이드형_p2.mp4.",
        f"3. 클립 저장 위치: {inbox}",
        "4. 영상 안에 글자(자막·제목) 넣지 말 것 — 자막·대제목·CTA는 short_auto 가 입힘.",
        "",
        "```json",
        json.dumps({
            "version": 1,
            "product": {"name": prod.get("name") or state.get("name"), "url": clean_coupang_url(prod.get("coupang_url", ""))},
            "videos": [{
                "index": 1, "format": "가이드형|리뷰|언박싱|시연|추천|ASMR", "title": "10~12자 제목",
                "thumbnail_text": "10~12자 썸네일 문구", "script": "12~15초 스크립트 전체",
                "spoken_lines": ["실제로 말하는 한국어 대사 1~2문장"], "cta": "구매 유도 한 줄",
                "youtube_description": "설명 + 태그 5개", "seo_tags": ["#태그1", "… 10개"],
                "tiktok": "틱톡 문구", "instagram": "인스타 문구",
            }],
        }, ensure_ascii=False, indent=2),
        "```",
    ]
    lang = str((transcript or {}).get("language") or "").lower()
    if transcript and transcript.get("text") and lang in TRUSTED_STT_LANGS:
        lines += ["", "(참고) 가이드 받아쓰기 요약용 원문 — 번역·인용 금지, 흐름 파악용:", str(transcript["text"])[:800]]
    return "\n".join(lines) + "\n"
