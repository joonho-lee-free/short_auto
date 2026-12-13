"""📊 채널 현황: 우리 채널 숫자를 10분마다 모아 운영/채널.json 에 저장 (날짜별 마지막 값 → 어제 대비 증감).
- 유튜브: 채널 정보 페이지에서 바로 읽음(키 필요 없음)
- 페이스북·인스타: meta_token.txt(사용자 토큰)로 관리 페이지 목록을 받아 페이지별로 팔로워·도달·최근 게시물 반응.
  meta_app_secret.txt 가 있으면 60일 토큰으로 바꾸고 만료 없는 페이지 토큰을 meta_page_tokens.json 에 저장(셋 다 git 제외).
  토큰 값은 어디에도 출력하지 않음."""
import json, re, time, urllib.parse, urllib.request
from datetime import date, datetime
from pathlib import Path

YOUTUBE = [("부산아입니꺼", "liveinbusan"), ("마음서재", "bethesuccess")]
MAIN_PAGE = "615331588487172"  # 부산 아입니꺼? (페북) + busan.jopd__official (인스타)
G = "https://graph.facebook.com/v21.0/"


def youtube(handle: str) -> dict:
    t = urllib.request.urlopen(urllib.request.Request(f"https://www.youtube.com/@{handle}/about?hl=ko&gl=KR", headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "ko-KR"}), timeout=30).read().decode("utf-8")
    num = lambda k: int(re.sub(r"\D", "", (re.search(r'"%s":\s*"([^"]*)"' % k, t) or [None, "0"])[1]) or 0)
    return {"구독": num("subscriberCountText"), "조회": num("viewCountText"), "영상": num("videoCountText")}


def graph(path: str, tok: str, **q) -> dict:
    try: return json.loads(urllib.request.urlopen(G + path + "?" + urllib.parse.urlencode({**q, "access_token": tok}), timeout=30).read())
    except urllib.error.HTTPError as e: raise RuntimeError(json.loads(e.read()).get("error", {}).get("message", "메타 API 오류")) from None


def meta_pages(root: Path) -> list:
    """[{id, name, token, ig}] — 장기 토큰이 있으면 그걸, 없으면 지금 사용자 토큰으로."""
    tf, sf, cf = root / "meta_token.txt", root / "meta_app_secret.txt", root / "meta_page_tokens.json"
    if not tf.exists(): return []
    cache = json.loads(cf.read_text("utf-8")) if cf.exists() else {}
    if cache.get("long"): return cache["pages"]
    ut = tf.read_text("utf-8").strip(); long = False
    if sf.exists():  # 60일 사용자 토큰으로 교환 → 그 토큰으로 받은 페이지 토큰은 만료 없음
        app = graph("debug_token", ut, input_token=ut)["data"]["app_id"]
        ut = graph("oauth/access_token", ut, grant_type="fb_exchange_token", client_id=app, client_secret=sf.read_text("utf-8").strip(), fb_exchange_token=ut)["access_token"]
        tf.write_text(ut, "utf-8"); long = True
    pages = [{"id": p["id"], "name": p["name"], "token": p["access_token"], "ig": (p.get("instagram_business_account") or {}).get("id"),
              "ig_name": (p.get("instagram_business_account") or {}).get("username")}
             for p in graph("me/accounts", ut, fields="id,name,access_token,instagram_business_account{id,username}", limit=50)["data"]]
    pages.sort(key=lambda p: p["id"] != MAIN_PAGE)
    cf.write_text(json.dumps({"long": long, "pages": pages}, ensure_ascii=False), "utf-8")
    return pages


def facebook(p: dict) -> dict:
    t = p["token"]; i = graph(p["id"], t, fields="followers_count")
    posts = graph(p["id"] + "/posts", t, fields="reactions.summary(true).limit(0),comments.summary(true).limit(0)", limit=5).get("data", [])
    views = graph(p["id"] + "/insights", t, metric="page_views_total", period="day").get("data", [{}])
    return {"팔로워": i.get("followers_count", 0), "조회(하루)": (views[0].get("values") or [{}])[-1].get("value", 0) if views else 0,
            "최근5개 반응": sum((x.get("reactions") or {}).get("summary", {}).get("total_count", 0) + (x.get("comments") or {}).get("summary", {}).get("total_count", 0) for x in posts)}


def instagram(p: dict) -> dict:
    t, ig = p["token"], p["ig"]; i = graph(ig, t, fields="followers_count,media_count")
    reach = graph(ig + "/insights", t, metric="reach", period="day", metric_type="total_value").get("data", [{}])
    media = graph(ig + "/media", t, fields="like_count,comments_count", limit=5).get("data", [])
    return {"팔로워": i.get("followers_count", 0), "도달(하루)": (reach[0].get("total_value") or {}).get("value", 0) if reach else 0,
            "게시물": i.get("media_count", 0), "최근5개 반응": sum(x.get("like_count", 0) + x.get("comments_count", 0) for x in media)}


def collect(root: Path) -> dict:
    f = root / "운영" / "채널.json"
    d = json.loads(f.read_text("utf-8")) if f.exists() else {}
    hist = d.get("history", {}); snap = hist.setdefault(date.today().isoformat(), {})
    chans = [{"key": "yt:" + h, "name": n, "platform": "유튜브", "url": f"https://www.youtube.com/@{h}"} for n, h in YOUTUBE]
    for n, h in YOUTUBE:
        try: snap["yt:" + h] = youtube(h)
        except Exception as e: print("채널 현황 실패:", h, e)
    try:
        for p in meta_pages(root):
            chans.append({"key": "fb:" + p["id"], "name": p["name"], "platform": "페이스북", "url": f"https://www.facebook.com/{p['id']}", "main": p["id"] == MAIN_PAGE})
            if p.get("ig"): chans.append({"key": "ig:" + p["ig"], "name": p["ig_name"], "platform": "인스타그램", "url": f"https://www.instagram.com/{p['ig_name']}/", "main": p["id"] == MAIN_PAGE})
            for k, fn in (("fb:" + p["id"], facebook), ("ig:" + str(p.get("ig")), instagram)):
                if k.endswith("None"): continue
                try: snap[k] = fn(p)
                except Exception as e: print("채널 현황 실패:", k, e)
        d["meta_error"] = ""
    except Exception as e: d["meta_error"] = str(e)[:200]; print("메타 연결 실패:", e)
    if not any(c["platform"] != "유튜브" for c in chans):  # 메타 미연결: 예전 목록 유지
        chans += [c for c in d.get("channels", []) if c["platform"] != "유튜브"]
    d.update(history=dict(sorted(hist.items())[-60:]), channels=chans, updated=datetime.now().isoformat(timespec="minutes"))
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    return d


def maybe_collect(root: Path) -> None:
    f = root / "운영" / "채널.json"
    if not f.exists() or time.time() - f.stat().st_mtime > 600: collect(root)  # 10분마다 (2026-12-11 대표)


def view(d: dict) -> dict:
    """화면용: 채널마다 지금 값과 어제(이전 날) 대비 증감. main = 우리 대표 채널, 나머지 페이지는 접어서."""
    days = sorted(d.get("history", {}))
    now, prev = (d["history"][days[-1]] if days else {}), (d["history"][days[-2]] if len(days) > 1 else {})
    out = []
    for c in d.get("channels", []):
        cur, old = now.get(c["key"], {}), prev.get(c["key"], {})
        out.append({**c, "main": c.get("main", c["platform"] == "유튜브"), "connected": bool(cur), "stats": cur, "diff": {k: cur[k] - old[k] for k in cur if k in old}})
    return {"updated": d.get("updated", ""), "meta_error": d.get("meta_error", ""), "channels": out}


def create_channels_router(root: Path):
    from fastapi import APIRouter
    r = APIRouter(prefix="/api/channels")

    @r.get("")
    def get():
        f = root / "운영" / "채널.json"
        return view(json.loads(f.read_text("utf-8")) if f.exists() else {})
    return r
