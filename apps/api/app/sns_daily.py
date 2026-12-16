"""📊 어제 SNS 결과: 전날(서울 00~24시)에 올라간 게시물(+최근 7일, 💡 개선 제안)을 플랫폼 API로 직접 읽어 운영/sns_daily.json 에 저장.
쇼츠오토 발행 기록이 아니라 API 목록을 읽으므로 직접 올린 페북 글도 잡힘. push_loop가 07:30 이후 하루 한 번 부르고,
바뀐 파일은 같은 루프가 클라우드(sns_daily/{날짜})로 올림 → 08시 아침 요약이 읽음.
수동 실행: python -m app.sns_daily [YYYY-MM-DD]"""
import json, os, subprocess, sys, urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app import youtube_upload as yt
from app.channels import YOUTUBE, graph, meta_pages

KST = timezone(timedelta(hours=9))
FB_FIELDS = "id,message,created_time,status_type,permalink_url,attachments{media_type,target},shares,reactions.summary(true).limit(0),comments.summary(true).limit(0)"


def _try(f, default=None):
    try: return f()
    except Exception as e: print("SNS 결과 일부 실패:", str(e)[:150]); return default


def _post(kind, title, views, reactions, comments, shares, url, at=""):
    at = datetime.fromisoformat(at.replace("Z", "+00:00").replace("+0000", "+00:00")).astimezone(KST).strftime("%Y-%m-%d %H:%M") if at else ""
    return {"kind": kind, "title": " ".join((title or "").split())[:40], "at": at, "views": int(views or 0), "reactions": int(reactions or 0),
            "comments": int(comments or 0), "shares": int(shares or 0), "url": url}


def youtube(root: Path, handle: str, s: str, u: str, n: int = 20) -> list:
    up = yt.api(root, handle, "channels?part=contentDetails&mine=true")["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids = ",".join(i["contentDetails"]["videoId"] for i in yt.api(root, handle, f"playlistItems?part=contentDetails&maxResults={n}&playlistId={up}")["items"])
    out, avg = [], _try(lambda: _yt_avg(root, handle, ids), {})
    for x in yt.api(root, handle, f"videos?part=snippet,statistics&id={ids}")["items"]:
        if s <= x["snippet"]["publishedAt"] < u:
            st = x["statistics"]
            out.append(_post("쇼츠", x["snippet"]["title"], st.get("viewCount"), st.get("likeCount"), st.get("commentCount"), 0, "https://youtu.be/" + x["id"], x["snippet"]["publishedAt"]) | avg.get(x["id"], {}))
    return out


def _yt_avg(root: Path, handle: str, ids: str) -> dict:
    """🎬 유튜브 영상별 평균 시청 초 (YouTube Analytics API — 구글 클라우드에서 켜야 함, 꺼져 있으면 실패 → 빈 값). 3초 유지는 API에 없음."""
    q = urllib.parse.urlencode({"ids": "channel==MINE", "startDate": "2025-01-01", "endDate": date.today().isoformat(), "metrics": "averageViewDuration", "dimensions": "video", "filters": "video==" + ids})
    r = json.load(urllib.request.urlopen(urllib.request.Request("https://youtubeanalytics.googleapis.com/v2/reports?" + q, headers={"Authorization": "Bearer " + yt.access(root, handle)}), timeout=30))
    return {v: {"avgs": round(sec)} for v, sec in r.get("rows", [])}


def facebook(p: dict, s: int, u: int) -> list:
    t, out = p["token"], []
    for x in graph(p["id"] + "/published_posts", t, fields=FB_FIELDS, since=s, until=u, limit=100).get("data", []):
        a = ((x.get("attachments") or {}).get("data") or [{}])[0]
        views = _try(lambda: graph(x["id"] + "/insights", t, metric="post_media_view")["data"][0]["values"][0]["value"], 0)
        kind, ret = {"photo": "사진", "album": "사진", "link": "링크"}.get(a.get("media_type"), "글" if not a else "사진"), {}
        if a.get("media_type") == "video":
            vi = _try(lambda: {m["name"]: m["values"][0]["value"] for m in graph(a["target"]["id"] + "/video_insights", t)["data"]}, {})
            kind = "릴스" if "fb_reels_total_plays" in vi else "영상"
            views = max(views, vi.get("fb_reels_total_plays") or vi.get("total_video_views") or 0)
            g = vi.get("post_video_retention_graph") or {}  # 🎬 초별 남은 비율 → 3초 지점 (2026-12-16 대표: 시청 유지율)
            if g: ret = {"keep": round(g.get("3", 0) * 100), "avgs": round((vi.get("post_video_avg_time_watched") or 0) / 1000)}
        out.append(_post(kind, x.get("message"), views, x["reactions"]["summary"]["total_count"], x["comments"]["summary"]["total_count"],
                         (x.get("shares") or {}).get("count"), x.get("permalink_url"), x["created_time"]) | {"ids": [x["id"], (a.get("target") or {}).get("id", "")]} | ret)  # 발행 링크(/{글id}·/reel/{영상id})와 짝짓기용
    return out


def instagram(p: dict, s: str, u: str, n: int = 25) -> list:
    t, out = p["token"], []
    for x in graph(p["ig"] + "/media", t, fields="id,caption,timestamp,media_type,media_product_type,like_count,comments_count,permalink", limit=n).get("data", []):
        if not s <= x["timestamp"] < u: continue
        m = _try(lambda: {d["name"]: d["values"][0]["value"] for d in graph(x["id"] + "/insights", t, metric="views,reach,shares,saved")["data"]}, {})
        kind = "릴스" if x.get("media_product_type") == "REELS" else {"CAROUSEL_ALBUM": "슬라이드", "VIDEO": "영상"}.get(x["media_type"], "사진")
        q = _try(lambda: {d["name"]: d["values"][0]["value"] for d in graph(x["id"] + "/insights", t, metric="reels_skip_rate,ig_reels_avg_watch_time")["data"]}, {}) if kind == "릴스" else {}
        ret = {"keep": round(100 - q["reels_skip_rate"]), "avgs": round((q.get("ig_reels_avg_watch_time") or 0) / 1000)} if "reels_skip_rate" in q else {}  # 🎬 3초 유지 = 100 − 처음 3초에 넘긴 비율
        out.append({**_post(kind, x.get("caption"), m.get("views") or m.get("reach"), x.get("like_count"), x.get("comments_count"), m.get("shares"), x.get("permalink"), x["timestamp"]),
                    "reach": m.get("reach", 0), "saved": m.get("saved", 0), **ret})
    return out


def growth(root: Path, day: str, names: dict) -> list:
    """운영/채널.json history: 그날 마지막 값 − 전날 마지막 값 (구독/팔로워만, 0은 생략)."""
    h = _try(lambda: json.loads((root / "운영" / "채널.json").read_text("utf-8"))["history"], {})
    prev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    out = []
    for k, n in names.items():
        a, b = (h.get(prev) or {}).get(k, {}), (h.get(day) or {}).get(k, {})
        for f in ("구독", "팔로워"):
            if f in a and f in b and b[f] != a[f]: out.append(f"{n} {f} {b[f] - a[f]:+,}")
    return out


def collect(root: Path, day: str | None = None) -> dict:
    """day(기본 어제) 상세 + 그 전 6일까지 7일 게시물(week) + 💡 tips."""
    day = day or (datetime.now(KST).date() - timedelta(days=1)).isoformat()
    u = datetime.fromisoformat(day).replace(tzinfo=KST) + timedelta(days=1); s = u - timedelta(days=7)
    iso = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")  # 유튜브 Z / 인스타 +0000 둘 다 문자열 비교 가능
    chans, names = [], {}
    for n, h in YOUTUBE:
        names["yt:" + h] = f"{n} 유튜브"
        chans.append({"name": f"{n} 유튜브", "posts": _try(lambda: youtube(root, h, iso(s), iso(u)), [])})
    for p in _try(lambda: meta_pages(root), []):
        names["fb:" + p["id"]] = f"{p['name']} 페북"
        chans.append({"name": f"{p['name']} 페북", "platform": "fb", "posts": _try(lambda: facebook(p, int(s.timestamp()), int(u.timestamp())), [])})
        if p.get("ig"):
            names["ig:" + p["ig"]] = f"{p['ig_name']} 인스타"
            chans.append({"name": f"{p['ig_name']} 인스타", "posts": _try(lambda: instagram(p, iso(s), iso(u)), [])})
    week = [{"ch": c["name"], **{k: x[k] for k in ("kind", "title", "at", "views", "reactions", "comments", "shares")}} for c in chans for x in c["posts"]]
    chans = [{**c, "posts": [x for x in c["posts"] if x["at"].startswith(day)]} for c in chans]
    d = {"date": day, "updated": datetime.now(KST).isoformat(timespec="minutes"), "channels": [c for c in chans if c["posts"]],
         "growth": growth(root, day, names), "week": sorted(week, key=lambda x: x["at"])}
    d["tips"], d["tips_by"] = tips(root, d)
    f = root / "운영" / "sns_daily.json"; f.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    return d


def tips(root: Path, d: dict) -> tuple:
    """💡 오늘 해볼 것 1~3줄: 서버 PC 명령줄 Claude(구독, push_loop 초안과 같은 방식) → 실패하면 규칙 기반."""
    exes = sorted(Path(os.environ.get("APPDATA", "")).glob("Claude/claude-code/*/*/claude.exe"), key=lambda p: p.stat().st_mtime)
    prompt = ("너는 부산 지역 SNS 채널(부산아입니꺼: 부산 여행·맛집 / 마음서재: 책 인용) 운영자야. 아래는 최근 7일 게시물과 어제 결과(JSON)야.\n"
              "잘 나온 것과 부진한 것을 비교해서, 오늘 바로 실행할 수 있는 개선만 최대 3줄로 써. 범위: 훅·제목, 형식(글/사진/릴스/쇼츠), 발행 시각, 채널 배분.\n"
              "- 각 줄 60자 이내, '· '로 시작, 숫자 근거를 괄호로 (예: '(글 평균 2,350 vs 릴스 0)').\n"
              "- 조회는 올린 지 오래될수록 쌓이니 at과 now를 보고 경과 시간을 감안해. 차이가 10% 안쪽이면 근거로 쓰지 마.\n"
              "- 시각·숫자는 데이터 그대로만 인용하고, 데이터에 없는 사실은 지어내지 마. 줄만 출력하고 다른 말은 쓰지 마.\n\n"
              + json.dumps({"now": d["updated"], **{k: d[k] for k in ("date", "channels", "growth", "week")}}, ensure_ascii=False))
    if exes:
        p = _try(lambda: subprocess.run([str(exes[-1]), "-p", prompt, "--model", "sonnet", "--allowedTools", ""], cwd=root, capture_output=True,
                                        text=True, encoding="utf-8", timeout=300))
        lines = [l.strip() for l in (p.stdout if p and not p.returncode else "").splitlines() if l.strip().startswith("·")][:3]
        if lines: return lines, "claude"
    return rule_tips(d["week"]), "rule"


def rule_tips(week: list) -> list:
    avg = lambda xs: sum(x["views"] for x in xs) // len(xs) if xs else 0
    out, fb = [], [x for x in week if x["ch"].endswith("페북")]
    kinds = {k: avg([x for x in fb if x["kind"] == k]) for k in {x["kind"] for x in fb}}
    if len(kinds) > 1:
        hi, lo = max(kinds, key=kinds.get), min(kinds, key=kinds.get)
        out.append(f"· 페북은 {hi} 비중 늘리기 ({hi} 평균 {kinds[hi]:,} vs {lo} {kinds[lo]:,})")
    if len(week) > 1:
        hi, lo = max(week, key=lambda x: x["views"]), min(week, key=lambda x: x["views"])
        out.append(f"· '{hi['title'][:14]}' 같은 훅 쓰기 ({hi['views']:,} vs {lo['views']:,})")
    slot = lambda x: "오전" if x["at"][11:13] < "12" else "오후" if x["at"][11:13] < "18" else "저녁"
    by = {t: avg([x for x in week if slot(x) == t]) for t in {slot(x) for x in week}}
    if len(by) > 1: t = max(by, key=by.get); out.append(f"· {t}에 올리기 (최근 7일 {t} 평균 조회 {by[t]:,})")
    return out[:3]


def _chans(root: Path, s: datetime, u: datetime) -> list:
    """[(채널 이름, 채널 키, 게시물 읽기)] — 기간 s~u, 한 달 치를 다 읽도록 개수 넉넉히."""
    iso = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    out = [(f"{n} 유튜브", "yt:" + h, lambda h=h: youtube(root, h, iso(s), iso(u), 50)) for n, h in YOUTUBE]
    for p in _try(lambda: meta_pages(root), []):
        out.append((f"{p['name']} 페북", "fb:" + p["id"], lambda p=p: facebook(p, int(s.timestamp()), int(u.timestamp()))))
        if p.get("ig"): out.append((f"{p['ig_name']} 인스타", "ig:" + p["ig"], lambda p=p: instagram(p, iso(s), iso(u), 100)))
    return out


def post_stats(root: Path, days: int = 35, today: bool = False) -> int:
    """📊 대시보드 달력 칸 밑 숫자: 최근 days일 게시물 → {링크 끝 id: {v 조회, r 좋아요, c 댓글}} → 운영/sns_posts.json (push_loop가 클라우드로). 글 수를 돌려줌.
    today=True ('조회 지금 확인' 버튼): 오늘 올린 글만 가져와 기존 숫자에 합침 → 빠름. 그 전 글은 아침 35일 수집 값 그대로 (2026-12-15 대표)."""
    u, f, n = datetime.now(KST), root / "운영" / "sns_posts.json", 0
    out = _try(lambda: json.loads(f.read_text("utf-8"))["map"], {}) if today else {}
    for _, _, get in _chans(root, u.replace(hour=0, minute=0, second=0, microsecond=0) if today else u - timedelta(days=days), u):
        for x in _try(get, []):
            n += 1
            for k in [x["url"].rstrip("/").rsplit("/", 1)[-1], *x.get("ids", [])]:
                if k: out[k] = {"v": x["views"], "r": x["reactions"], "c": x["comments"]}
    f.write_text(json.dumps({"updated": u.isoformat(timespec="minutes"), "map": out}, ensure_ascii=False), "utf-8")
    return n


def monthly(root: Path, month: str) -> Path:
    """📊 월간 성과 보고서 (유튜브·페북·인스타, 영업 제안서 사례용) → 운영/성과리포트/YYYY-MM.md. 2026-12-15 대표 지시."""
    from app.publish import HIDDEN
    y, m = map(int, month.split("-")); s = datetime(y, m, 1, tzinfo=KST); u = datetime(y + m // 12, m % 12 + 1, 1, tzinfo=KST)
    chans = _chans(root, s, u)
    h =_try(lambda: json.loads((root / "운영" / "채널.json").read_text("utf-8"))["history"], {})
    days = sorted(d for d in h if d.startswith(month))
    fan = lambda k: next((h[d][k].get(f) for d in days[::-1] for f in ("구독", "팔로워") if f in h[d].get(k, {})), None)
    fan0 = lambda k: next((h[d][k].get(f) for d in days for f in ("구독", "팔로워") if f in h[d].get(k, {})), None)
    n, sec, summary, allp = lambda v: f"{int(v or 0):,}", [], [], []
    for name, key, get in chans:
        if any(x in name for x in HIDDEN): continue
        ps = _try(get, [])
        if not ps: continue
        allp += [{**x, "ch": name} for x in ps]
        tot = lambda f: sum(x[f] for x in ps)
        a, b = fan0(key), fan(key)
        summary.append(f"| {name} | {len(ps)} | {n(tot('views'))} | {n(tot('views') // len(ps))} | {n(tot('reactions'))} | {n(tot('comments'))} | {n(tot('shares'))} | "
                       + (f"{n(b)} ({b - a:+,})" if a is not None and b is not None else "-") + " |")
        kinds = sorted({x["kind"] for x in ps})
        sec.append(f"### {name}\n\n| 형식 | 개수 | 평균 조회 | 평균 댓글 |\n| --- | --- | --- | --- |\n" + "\n".join(
            f"| {k} | {len(v)} | {n(sum(x['views'] for x in v) // len(v))} | {sum(x['comments'] for x in v) / len(v):.1f} |" for k in kinds for v in [[x for x in ps if x["kind"] == k]]))
    top = sorted(allp, key=lambda x: -x["views"])[:10]
    md = (f"# 채널 성과 보고서 {month}\n\n만든 날: {datetime.now(KST):%Y-%m-%d %H:%M} · 플랫폼 API에서 직접 읽음 (유튜브 조회수, 페북 게시물 조회, 인스타 조회·도달)\n"
          "조회는 보고서를 만든 시점까지 쌓인 값. 구독·팔로워 변화는 운영/채널.json 기록이 있는 날만.\n\n## 한눈에\n\n"
          "| 채널 | 게시물 | 조회 합계 | 게시물당 평균 | 반응 | 댓글 | 공유 | 구독·팔로워 (월 변화) |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n" + "\n".join(summary)
          + "\n\n## 가장 많이 본 게시물 TOP 10 (제안서 사례)\n\n| 채널 | 날짜 | 형식 | 조회 | 반응 | 댓글 | 제목·첫 줄 |\n| --- | --- | --- | --- | --- | --- | --- |\n"
          + "\n".join(f"| {x['ch']} | {x['at'][5:16]} | {x['kind']} | {n(x['views'])} | {x['reactions']} | {x['comments']} | [{x['title'].replace('|', '/')}]({x['url']}) |" for x in top)
          + "\n\n## 채널별 형식 비교\n\n" + "\n\n".join(sec) + "\n")
    f = root / "운영" / "성과리포트" / f"{month}.md"; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(md, "utf-8")
    return f


def maybe_collect(root: Path) -> None:
    """push_loop용: 서울 07:30 이후, 어제 것이 아직 없으면 한 번."""
    now, f = datetime.now(KST), root / "운영" / "sns_daily.json"
    if now.strftime("%H:%M") < "07:30": return
    if _try(lambda: json.loads(f.read_text("utf-8"))["date"], "") != (now.date() - timedelta(days=1)).isoformat(): collect(root); _try(lambda: post_stats(root))  # 📊 달력 칸 숫자도 하루 한 번
    last = (now.date().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")  # 📊 지난달 보고서가 없으면 한 번 (매달 1일)
    if not (root / "운영" / "성과리포트" / f"{last}.md").exists(): _try(lambda: monthly(root, last))
    from app.sns_report import make  # 📊 차트 보고서: 어제 일간 · 월요일 주간 · 1일 월간 (없는 것만)
    _try(lambda: make(root))


if __name__ == "__main__":
    root, a = Path(__file__).resolve().parents[3], sys.argv[1:]
    if a[:1] == ["month"]: print(monthly(root, a[1] if a[1:] else datetime.now(KST).strftime("%Y-%m")))  # 수동: python -m app.sns_daily month 2026-11
    else: print(json.dumps(collect(root, (a or [None])[0]), ensure_ascii=False, indent=1))
