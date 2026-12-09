"""📌 가이드(레퍼런스) 영상: 저장 → 받아쓰기 → 구조·상품 분석.

저작권 원칙: 가이드에서 가져오는 건 '구조'(훅·장면 순서·컷 리듬·길이)뿐.
받아쓰기를 위해 잠깐 받은 음성 파일은 끝나면 지우고, 글자(받아쓰기)·분석만 남김.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.shopping.campaigns import read_state, update_state


def guide_from_candidate(c: dict) -> dict:
    keys = ("video_id", "url", "title", "channel_name", "thumbnail_url", "upload_date", "duration_seconds",
            "view_count", "subscriber_count", "vs_ratio", "views_per_day", "region", "source", "description")
    g = {k: c.get(k) for k in keys if k in c}
    g.setdefault("source", "youtube")
    return g


def manual_guide(url: str, title: str = "", note: str = "") -> dict:
    """틱톡·릴스 등 API로 못 읽는 링크는 직접 저장 (제목·메모만)."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("링크(http…)를 넣어 주세요")
    src = "tiktok" if "tiktok.com" in url else "instagram" if "instagram.com" in url else "link"
    return {"url": url, "title": title.strip() or url, "source": src, "note": note.strip()}


def set_guide(path: Path, guide: dict) -> dict:
    def fn(st: dict) -> None:
        st["guide"] = guide

    # 새 가이드면 예전 받아쓰기·분석은 지움
    for name in ("transcript.json", "transcript.txt", "analysis.json", "analysis.md"):
        (path / "guide" / name).unlink(missing_ok=True)
    from app.shopping.reference import delete_reference

    delete_reference(path)  # 예전 가이드의 참고 파일(원본·컷 조각·자막)도 지움
    (path / "guide" / "guide.json").write_text(json.dumps(guide, ensure_ascii=False, indent=2), encoding="utf-8")
    return update_state(path, fn)


def transcribe_guide(path: Path, settings, audio_extractor, transcription_client_factory) -> dict:
    st = read_state(path)
    guide = st.get("guide") or {}
    url = guide.get("url")
    if not url:
        raise ValueError("가이드 영상을 먼저 저장해 주세요")
    gdir = path / "guide"
    gdir.mkdir(parents=True, exist_ok=True)
    audio = None
    try:
        audio = audio_extractor(gdir, url, settings.yt_dlp_binary)
        client = transcription_client_factory(settings.openai_api_key, settings.openai_transcription_model)
        raw = client.transcribe(audio)
    finally:
        # 음성 파일은 남기지 않음 (받아쓰기 글자만 보관)
        for p in gdir.glob("reference_audio.*"):
            p.unlink(missing_ok=True)
    text = str(raw.get("text", "")).strip()
    segments = [
        {"start": round(float(s.get("start", 0)), 2), "end": round(float(s.get("end", 0)), 2), "text": str(s.get("text", "")).strip()}
        for s in (raw.get("segments") or []) if isinstance(s, dict)
    ]
    data = {"text": text, "language": raw.get("language"), "segments": segments}
    (gdir / "transcript.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"[{s['start']:.1f}s] {s['text']}" for s in segments] or [text]
    (gdir / "transcript.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def fn(s: dict) -> None:
        if s.get("guide"):
            s["guide"]["has_transcript"] = True
            s["guide"]["language"] = data.get("language")

    update_state(path, fn)
    return data


def read_transcript(path: Path) -> dict | None:
    try:
        return json.loads((path / "guide" / "transcript.json").read_text(encoding="utf-8"))
    except Exception:
        return None


ANALYSIS_PROMPT = """당신은 대한민국 상위 0.1% 쇼핑 숏폼 기획자입니다.
아래는 해외(또는 국내)에서 조회수가 높게 나온 쇼핑 쇼츠의 정보와 받아쓰기입니다.
이 영상을 '구조만' 참고해 한국에서 우리 상품 쇼츠를 새로 만들 수 있도록 분석해 주세요.
원문 문장을 그대로 옮기거나 번역해서 쓰라고 제안하지 마세요 (구조·리듬·설득 흐름만).

[영상 정보]
제목: {title}
채널: {channel}
길이: {duration}초 / 조회수: {views} / 하루 평균 조회수: {vpd}
메모: {note}

[받아쓰기 (시간순)]
{transcript}

다음 JSON 한 개만 출력하세요 (모든 값은 한국어, 상품명 키워드만 영어 병기):
{{
  "product": {{
    "name_ko": "영상 속 상품을 일반 명사로 (브랜드명 금지). 예: 무선 자동 창문 청소기",
    "name_en": "같은 상품의 영어 일반 명사 (해외 검색용)",
    "category": "카테고리 (예: 생활·주방, 스마트홈, 뷰티)",
    "coupang_query": "쿠팡에서 검색할 짧은 검색어",
    "selling_points": ["핵심 장점 3개 이내"]
  }},
  "length_seconds": 0,
  "hook": {{"type": "훅 방식 (예: 문제 제시, 결과 먼저, 놀람 리액션)", "first_3s": "처음 3초에 화면·말로 무엇을 하는지"}},
  "timeline": [{{"t": "0-3초", "screen": "화면", "speech": "말(요약, 원문 아님)"}}],
  "persuasion": "문제 → 해결 → 혜택 → CTA 가 몇 초쯤 어떻게 배치되는지",
  "cut_rhythm": "컷 길이·전환 속도·카메라(손 클로즈업, 탑다운 등)",
  "why_viral": "왜 잘 됐는지 2~3문장",
  "korea_adapt": ["한국형으로 바꿀 때 팁 3개 (한국인·한국 집·한국어 대사, 제품이 화면 70% 이상)"],
  "recommended_formats": ["리뷰|언박싱|시연|추천|ASMR 중 이 상품에 잘 맞는 순서대로"]
}}
"""


def build_analysis_prompt(guide: dict, transcript: dict | None) -> str:
    segs = (transcript or {}).get("segments") or []
    tr = "\n".join(f"[{s['start']:.1f}~{s['end']:.1f}s] {s['text']}" for s in segs) or (transcript or {}).get("text") or "(받아쓰기 없음 — 제목·메모로 추정)"
    return ANALYSIS_PROMPT.format(
        title=guide.get("title", ""),
        channel=guide.get("channel_name", ""),
        duration=guide.get("duration_seconds", "?"),
        views=guide.get("view_count", "?"),
        vpd=guide.get("views_per_day", "?"),
        note=" / ".join(x for x in (guide.get("note", ""), (guide.get("description") or "")[:800]) if x),
        transcript=tr[:6000],
    )


def analysis_markdown(a: dict) -> str:
    p = a.get("product") or {}
    hook = a.get("hook") or {}
    lines = [
        f"## 상품 추정: {p.get('name_ko', '')} ({p.get('name_en', '')})",
        f"- 카테고리: {p.get('category', '')}",
        f"- 쿠팡 검색어: {p.get('coupang_query', '')}",
        "- 장점: " + ", ".join(p.get("selling_points") or []),
        "",
        f"## 훅 ({hook.get('type', '')})",
        str(hook.get("first_3s", "")),
        "",
        f"## 장면 순서 (약 {a.get('length_seconds', '?')}초)",
    ]
    for t in a.get("timeline") or []:
        if isinstance(t, dict):
            lines.append(f"- {t.get('t', '')}: {t.get('screen', '')} / {t.get('speech', '')}")
    lines += ["", "## 설득 흐름", str(a.get("persuasion", "")), "", "## 컷 리듬", str(a.get("cut_rhythm", "")),
              "", "## 왜 터졌나", str(a.get("why_viral", "")), "", "## 한국형으로 바꿀 때"]
    lines += [f"- {x}" for x in a.get("korea_adapt") or []]
    if a.get("recommended_formats"):
        lines += ["", "## 추천 형식: " + " > ".join(a["recommended_formats"])]
    return "\n".join(lines) + "\n"


def analyze_guide(path: Path, settings, analysis_client_factory) -> dict:
    st = read_state(path)
    guide = st.get("guide") or {}
    if not guide:
        raise ValueError("가이드 영상을 먼저 저장해 주세요")
    client = analysis_client_factory(settings.openai_api_key, settings.openai_analysis_model)
    analysis = client.analyze(build_analysis_prompt(guide, read_transcript(path)))
    if not isinstance(analysis, dict):
        raise ValueError("분석 결과를 읽지 못했어요")
    gdir = path / "guide"
    (gdir / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
    (gdir / "analysis.md").write_text(analysis_markdown(analysis), encoding="utf-8")
    p = analysis.get("product") or {}

    def fn(s: dict) -> None:
        if s.get("guide"):
            s["guide"]["has_analysis"] = True
        prod = s["product"]
        # 분석 결과로 상품명·검색어를 채움 — 사용자가 직접 고친 칸만 그대로 둠
        # (새 상품 이름·링크 추정값은 '임시'라서 분석 결과가 덮어씀)
        edited = set(s.get("product_edited") or [])
        old_name = str(prod.get("name") or "").strip()
        found = {
            "name": str(p.get("name_ko") or "").strip(),
            "keyword": str(p.get("coupang_query") or p.get("name_ko") or "").strip(),
            "keyword_en": str(p.get("name_en") or "").strip(),
        }
        filled = []
        for k, v in found.items():
            if v and k not in edited:
                prod[k] = v[:120]
                filled.append(k)
        if p.get("category"):
            prod["category"] = str(p["category"])[:60]
        from app.shopping.campaigns import mark_product_fields

        mark_product_fields(s, filled, auto=True)
        # 다른 상품으로 바뀌었는데 쿠팡 링크·가격이 예전 상품 것으로 남아 있으면 확인 요청
        new_name = prod.get("name", "")
        if ("name" in filled and old_name and old_name not in ("새 상품", str(s.get("name") or "")) and old_name != new_name
                and (prod.get("coupang_url") or prod.get("price") or prod.get("partners_url"))):
            s["product_check"] = {"old_name": old_name, "new_name": new_name}
        else:
            s["product_check"] = None
        # 목록 이름: '새 상품'이거나 예전에 분석이 지은 이름이면 새 분석 결과로 (직접 지은 이름은 그대로, 폴더 이름도 그대로)
        if found["name"] and (str(s.get("name") or "").strip() in ("", "새 상품") or s.get("name_auto")):
            s["name"] = found["name"][:60]
            s["name_auto"] = True

    update_state(path, fn)
    return analysis


def save_cuts(path: Path, cuts: list[dict], length: float) -> dict:
    """컷 분석 결과를 analysis.json / analysis.md 에 덧붙임."""
    from app.shopping.cuts import cuts_markdown

    a = read_analysis(path) or {}
    a["cuts"] = cuts
    if length:
        a["length_seconds"] = round(float(length), 1)
    gdir = path / "guide"
    (gdir / "analysis.json").write_text(json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8")
    (gdir / "analysis.md").write_text(analysis_markdown(a) + cuts_markdown(cuts, float(a.get("length_seconds") or length or 0)), encoding="utf-8")
    return a


def read_analysis(path: Path) -> dict | None:
    try:
        return json.loads((path / "guide" / "analysis.json").read_text(encoding="utf-8"))
    except Exception:
        return None
