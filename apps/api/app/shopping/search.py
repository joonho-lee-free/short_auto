"""🔥 해외에서 터진 쇼핑 쇼츠 찾기 (유튜브 공식 API).

- keyword  : 키워드 + 국가·언어 + 최근 N일 + 짧은 영상 + 조회수 순
- trending : 국가별 인기 급상승 목록 중 N초 이하만 (키워드 없이 지금 뜨는 것)
결과마다 하루 평균 조회수(views_per_day)와 구독자 대비 배율(vs_ratio)을 붙여서 정렬.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.references.models import ReferenceSearchRequest

REGIONS = {
    "US": ("미국", "en"),
    "GB": ("영국", "en"),
    "JP": ("일본", "ja"),
    "CA": ("캐나다", "en"),
    "AU": ("호주", "en"),
    "DE": ("독일", "de"),
    "FR": ("프랑스", "fr"),
    "TW": ("대만", "zh-Hant"),
    "KR": ("한국", "ko"),
}

# 키워드 추천 (해외 쇼핑 쇼츠에서 많이 쓰는 말)
SUGGESTED_KEYWORDS = {
    "en": ["amazon finds", "tiktok made me buy it", "kitchen gadgets", "home gadgets", "cleaning hacks", "must have products", "temu finds", "useful gadgets"],
    "ja": ["便利グッズ", "買ってよかった", "100均 購入品", "キッチングッズ"],
    "ko": ["쿠팡 추천템", "자취템", "살림템", "꿀템"],
}


def _days_since(upload_date: str, today: date | None = None) -> int:
    try:
        d = datetime.fromisoformat(upload_date.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            d = date.fromisoformat(upload_date[:10])
        except ValueError:
            return 1
    return max(1, ((today or datetime.now(timezone.utc).date()) - d).days or 1)


def enrich(cands: list[dict], today: date | None = None) -> list[dict]:
    for c in cands:
        days = _days_since(str(c.get("upload_date", "")), today)
        c["days_since"] = days
        c["views_per_day"] = int(round(int(c.get("view_count", 0)) / days))
    return cands


def sort_candidates(cands: list[dict], order: str) -> list[dict]:
    if order == "views":
        key = lambda c: c.get("view_count", 0)
    elif order == "ratio":
        key = lambda c: (c.get("vs_ratio") is not None, c.get("vs_ratio") or 0)
    else:
        key = lambda c: c.get("views_per_day", 0)
    return sorted(cands, key=key, reverse=True)


def _hydrate(client, ids: list[str], days: int, max_duration: int, min_views: int, keyword: str) -> list[dict]:
    if not ids:
        return []
    after = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat() if days else None
    req = ReferenceSearchRequest(
        keyword=keyword or "shopping",
        published_after=after,
        duration_filter="all",
        max_duration_seconds=max(1, min(600, max_duration)),
        minimum_views=min_views,
        max_results=50,
    )
    found = client._hydrate(ids, "search", req)
    return [c.model_dump() for c in found if c.duration_seconds <= max_duration]


def search_shorts(client, *, mode: str, keyword: str, region: str, language: str, days: int, max_duration: int,
                  min_views: int, max_results: int, order: str) -> list[dict]:
    region = region if region in REGIONS else "US"
    language = language or REGIONS[region][1]
    days = max(1, min(90, int(days or 7)))
    max_duration = max(5, min(180, int(max_duration or 60)))
    http = client.http_client
    ids: list[str] = []
    if mode == "trending":
        resp = http.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "id", "chart": "mostPopular", "regionCode": region, "maxResults": 50, "key": client.api_key},
        )
        resp.raise_for_status()
        ids = [it["id"] for it in resp.json().get("items", []) if it.get("id")]
        days = 30  # 인기 급상승은 기간 필터를 느슨하게
    else:
        if not keyword.strip():
            raise ValueError("키워드를 입력해 주세요 (예: amazon finds)")
        after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        resp = http.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "type": "video",
                "q": keyword.strip(),
                "videoDuration": "short",  # 4분 미만 → 아래에서 초 단위로 다시 거름
                "order": "viewCount",
                "publishedAfter": after,
                "regionCode": region,
                "relevanceLanguage": language,
                "maxResults": 50,
                "key": client.api_key,
            },
        )
        resp.raise_for_status()
        for it in resp.json().get("items", []):
            raw_id = it.get("id")
            vid = raw_id.get("videoId") if isinstance(raw_id, dict) else raw_id
            if vid and vid not in ids:
                ids.append(vid)
    cands = enrich(_hydrate(client, ids, days, max_duration, min_views, keyword))
    for c in cands:
        c["region"] = region
    return sort_candidates(cands, order)[: max(1, min(50, int(max_results or 25)))]
