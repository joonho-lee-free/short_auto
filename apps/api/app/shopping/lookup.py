"""🔗 링크로 찾기: 유튜브·틱톡·릴스 URL 하나 → 영상 정보 + 무슨 상품인지 추정.

- 유튜브: YouTube API(조회수·구독자) + yt-dlp(설명·태그)
- 틱톡·릴스·기타: yt-dlp 정보만 읽음 (영상은 받지 않음, --skip-download)
- 상품 추정: 제목·설명·태그를 GPT 로 읽어 '한국 쿠팡에서 검색할 말' 로 바꿈 (영상 여러 상품이면 최대 5개)
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from typing import Callable

from app.shopping.search import enrich


def default_runner(cmd: list[str]) -> tuple[int, str, str]:
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    return res.returncode, res.stdout, res.stderr


def source_of(url: str) -> str:
    u = url.lower()
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    if "tiktok.com" in u:
        return "tiktok"
    if "instagram.com" in u:
        return "instagram"
    return "link"


def ytdlp_info(url: str, binary: str, runner: Callable[[list[str]], tuple[int, str, str]] = default_runner) -> dict:
    code, out, err = runner([binary or "yt-dlp", "-J", "--skip-download", "--no-warnings", "--no-playlist", url])
    if code != 0 or not out.strip():
        raise RuntimeError((err or out or "yt-dlp 실패").strip()[-300:])
    data = json.loads(out)
    if not isinstance(data, dict):
        raise RuntimeError("영상 정보를 읽지 못했어요")
    return data


def _date(info: dict) -> str:
    d = str(info.get("upload_date") or "")
    if re.fullmatch(r"\d{8}", d):
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    ts = info.get("timestamp")
    if ts:
        from datetime import datetime, timezone

        return datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()
    return ""


def candidate_from_info(info: dict, url: str) -> dict:
    views = int(info.get("view_count") or 0)
    subs = info.get("channel_follower_count")
    subs = int(subs) if subs else None
    vid = str(info.get("id") or "") or hashlib.md5(url.encode()).hexdigest()[:12]
    c = {
        "video_id": vid[:32],
        "url": info.get("webpage_url") or url,
        "title": (info.get("title") or info.get("description") or url)[:300],
        "channel_name": info.get("uploader") or info.get("channel") or info.get("creator") or "",
        "thumbnail_url": info.get("thumbnail") or "",
        "upload_date": _date(info),
        "duration_seconds": int(round(float(info.get("duration") or 0))),
        "view_count": views,
        "subscriber_count": subs,
        "vs_ratio": round(views / subs, 2) if subs else None,
        "source": source_of(url),
        "description": (info.get("description") or "")[:1500],
        "tags": [str(t) for t in (info.get("tags") or [])][:20],
    }
    return enrich([c])[0] if c["upload_date"] else {**c, "days_since": None, "views_per_day": 0}


PRODUCT_PROMPT = """아래는 해외 쇼핑 쇼츠 영상의 정보야. 이 영상이 소개하는 '상품'을 찾아서, 한국 쿠팡에서 검색할 말로 바꿔줘.
- 영상에 상품이 여러 개면 나오는 순서대로 최대 5개.
- 브랜드명·모델명은 빼고 일반 명사로 (예: "무선 미니 진공 실러", "자동 창문 청소 로봇").
- 정보가 부족하면 추측하지 말고 products 를 [] 로, note 에 이유.
JSON 하나만: {{"products": [{{"name_ko": "...", "keyword_ko": "쿠팡 검색어", "keyword_en": "english keyword", "confidence": 0.0~1.0}}], "note": "..."}}

[제목] {title}
[채널] {channel}
[설명] {description}
[태그] {tags}"""


def guess_products(client, cand: dict) -> tuple[list[dict], str]:
    data = client.analyze(PRODUCT_PROMPT.format(
        title=cand.get("title", ""), channel=cand.get("channel_name", ""),
        description=(cand.get("description") or "")[:1200] or "-", tags=", ".join(cand.get("tags") or []) or "-",
    ))
    out = []
    for p in (data.get("products") if isinstance(data, dict) else None) or []:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name_ko") or p.get("keyword_ko") or "").strip()
        if not name:
            continue
        try:
            conf = max(0.0, min(1.0, float(p.get("confidence") or 0)))
        except (TypeError, ValueError):
            conf = 0.0
        out.append({"name_ko": name[:60], "keyword_ko": str(p.get("keyword_ko") or name).strip()[:60],
                    "keyword_en": str(p.get("keyword_en") or "").strip()[:80], "confidence": conf})
    return out[:5], str((data or {}).get("note") or "") if isinstance(data, dict) else ""


def lookup(url: str, settings, youtube_client_factory, analysis_client_factory,
           runner: Callable[[list[str]], tuple[int, str, str]] = default_runner) -> dict:
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        if re.match(r"^(www\.|m\.|vm\.)?(youtube\.com|youtu\.be|tiktok\.com|instagram\.com)/", url):
            url = "https://" + url
        else:
            raise ValueError("영상 링크(https://…)를 넣어 주세요")
    src = source_of(url)
    warnings: list[str] = []
    cand: dict | None = None
    info: dict | None = None
    binary = getattr(settings, "yt_dlp_binary", "yt-dlp") or "yt-dlp"

    if src == "youtube" and getattr(settings, "youtube_api_key", ""):
        try:
            yt = youtube_client_factory(settings.youtube_api_key).get_direct(url).model_dump()
            yt["source"] = "youtube"
            cand = enrich([yt])[0]
            subs = cand.get("subscriber_count")
            cand["vs_ratio"] = round(cand["view_count"] / subs, 2) if subs else None
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"유튜브 API로 못 읽었어요: {str(exc)[:120]}")
    try:
        info = ytdlp_info(url, binary, runner)
    except Exception as exc:  # noqa: BLE001
        if cand is None:
            warnings.append("영상 정보를 못 읽었어요 (로그인이 필요한 릴스·비공개 영상일 수 있어요). 상품 이름을 직접 적어 주세요. "
                            f"({str(exc)[:120]})")
    if info is not None:
        extra = candidate_from_info(info, url)
        if cand is None:
            cand = extra
        else:  # 유튜브: API 숫자 + yt-dlp 설명·태그
            cand["description"] = extra.get("description", "")
            cand["tags"] = extra.get("tags", [])
    if cand is None:
        cand = {"video_id": hashlib.md5(url.encode()).hexdigest()[:12], "url": url, "title": url, "channel_name": "",
                "thumbnail_url": "", "upload_date": "", "duration_seconds": 0, "view_count": 0, "subscriber_count": None,
                "vs_ratio": None, "views_per_day": 0, "days_since": None, "source": src, "description": "", "tags": []}

    products: list[dict] = []
    note = ""
    if getattr(settings, "openai_api_key", ""):
        if cand.get("title") != url or cand.get("description"):
            try:
                products, note = guess_products(analysis_client_factory(settings.openai_api_key, settings.openai_analysis_model), cand)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"상품 추정 실패: {str(exc)[:120]}")
    else:
        warnings.append("OpenAI 키가 없어서 상품 추정은 건너뛰었어요")
    if not products and not note and not warnings:
        note = "제목·설명만으로는 상품을 알기 어려워요. 영상을 보고 상품 이름을 직접 적어 주세요."
    return {"candidate": cand, "products": products, "note": note, "warnings": warnings}
