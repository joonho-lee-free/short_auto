"""📊 채널 현황: 우리 채널의 구독자·누적 조회·영상 수를 1시간마다 모아 운영/채널.json 에 저장.
유튜브는 채널 정보 페이지에서 바로 읽음(키 필요 없음). 인스타·페이스북은 메타 토큰 연결 전이라 자리만 둠.
날짜별 마지막 값을 남겨서 어제 대비 증감을 보여 줌."""
import json, re, time, urllib.request
from datetime import date, datetime
from pathlib import Path

CHANNELS = [
    {"name": "부산아입니꺼", "platform": "유튜브", "handle": "liveinbusan", "url": "https://www.youtube.com/@liveinbusan"},
    {"name": "마음서재", "platform": "유튜브", "handle": "bethesuccess", "url": "https://www.youtube.com/@bethesuccess"},
    {"name": "busan.jopd__official", "platform": "인스타그램", "url": "https://www.instagram.com/busan.jopd__official/"},
    {"name": "welovebusan", "platform": "페이스북", "url": "https://www.facebook.com/welovebusan"},
]


def youtube(handle: str) -> dict:
    t = urllib.request.urlopen(urllib.request.Request(f"https://www.youtube.com/@{handle}/about?hl=ko&gl=KR", headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "ko-KR"}), timeout=30).read().decode("utf-8")
    num = lambda k: int(re.sub(r"\D", "", (re.search(r'"%s":\s*"([^"]*)"' % k, t) or [None, "0"])[1]) or 0)  # "구독자 174명" → 174 (만 단위 표기는 큰 채널만)
    return {"subs": num("subscriberCountText"), "views": num("viewCountText"), "videos": num("videoCountText")}


def collect(root: Path) -> dict:
    f = root / "운영" / "채널.json"
    d = json.loads(f.read_text("utf-8")) if f.exists() else {"history": {}}
    today = date.today().isoformat(); snap = d["history"].setdefault(today, {})
    for c in CHANNELS:
        if c["platform"] == "유튜브":
            try: snap[c["handle"]] = youtube(c["handle"])
            except Exception as e: print("채널 현황 실패:", c["handle"], e)
    d["history"] = dict(sorted(d["history"].items())[-60:])  # 두 달치만
    d["updated"] = datetime.now().isoformat(timespec="minutes")
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    return d


def maybe_collect(root: Path) -> None:
    f = root / "운영" / "채널.json"
    if not f.exists() or time.time() - f.stat().st_mtime > 3600: collect(root)


def view(d: dict) -> dict:
    """화면용: 채널마다 지금 값과 어제(이전 날) 대비 증감."""
    days = sorted(d.get("history", {}))
    now, prev = (d["history"][days[-1]] if days else {}), (d["history"][days[-2]] if len(days) > 1 else {})
    out = []
    for c in CHANNELS:
        cur, old = now.get(c.get("handle", ""), {}), prev.get(c.get("handle", ""), {})
        out.append({**{k: v for k, v in c.items() if k != "handle"}, "connected": bool(cur),
                    **{k: cur.get(k) for k in ("subs", "views", "videos")}, "diff": {k: cur[k] - old[k] for k in cur if k in old}})
    return {"updated": d.get("updated", ""), "channels": out}


def create_channels_router(root: Path):
    from fastapi import APIRouter
    r = APIRouter(prefix="/api/channels")

    @r.get("")
    def get():
        f = root / "운영" / "채널.json"
        return view(json.loads(f.read_text("utf-8")) if f.exists() else {})
    return r
