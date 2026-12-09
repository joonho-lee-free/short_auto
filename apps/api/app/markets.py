"""🏪 상인회 영업 대상: 부산 전통시장 명단(전국전통시장표준데이터, 로그인·키 없이 받는 공개 파일)
+ 지원사업 선정 뉴스(구글 뉴스 검색)로 '예산 있는 시장' 표시. 매일 7시 공고 수집 때 같이 돌고 운영/영업/시장.json 에 저장."""
import json, re, urllib.parse, urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path


PROGRAMS = ["문화관광형시장", "특성화시장", "백년시장", "첫걸음시장", "디지털전통시장", "상권르네상스", "시장경영패키지", "로컬테마상권", "관광마켓", "글로벌명품시장"]
UA = {"User-Agent": "Mozilla/5.0"}


def get(url: str, timeout: int = 60):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def market_list() -> list:
    h = json.loads(get("https://www.data.go.kr/download/columList.json?pk=15012894&ext=json"))
    t = h["tableVO"]
    q = urllib.parse.urlencode({"publicDataPk": 15012894, "colNmList": t["colNmList"], "totalCount": h["totalCount"],
                                "svcTableNm": t["svcTableNm"], "perPage": 10000, "page": 1}, doseq=True)
    rows = json.loads(get("https://www.data.go.kr/download/standard.json?" + q))
    out = []
    for r in rows:
        addr = r.get("RDNMADR") or r.get("LNMADR") or ""
        if not addr.startswith("부산"): continue
        out.append({"name": r["MRKT_NM"].strip(), "gu": (addr.split() + ["", ""])[1], "addr": addr, "stores": int(r.get("STOR_NUMBER") or 0),
                    "type": r.get("MRKT_TYPE", ""), "cycle": r.get("MRKT_ESTBL_CYCLE", ""), "items": r.get("TRTMNT_PRDLST", "").replace("+", ", "),
                    "phone": r.get("PHONE_NUMBER", ""), "home": r.get("HOMEPAGE_URL", ""), "budget": []})
    return out


def news(program: str) -> list:
    q = urllib.parse.quote(f"부산 {program} 선정 when:1y")
    x = get(f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko", 30).decode("utf-8")
    res = []
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        f = lambda tag: unescape((re.search(rf"<{tag}>(.*?)</{tag}>", it, re.S) or [None, ""])[1]).strip()
        try: d = parsedate_to_datetime(f("pubDate")).date().isoformat()
        except Exception: d = ""
        res.append({"program": next((x for x in PROGRAMS if x in f("title")), program), "title": f("title"), "link": f("link"), "date": d})
    return res


def match(m: dict, title: str) -> bool:
    """제목에 그 시장 이름이 있는지. '골목시장'·'전통시장'처럼 흔한 말만 겹치는 건 빼고, '구포시장' ↔ '정이있는구포시장'은 같은 곳으로 봄."""
    if "부산" not in title and m["gu"] not in title: return False
    t, name = re.sub(r"\s", "", title), re.sub(r"\s|\(.*?\)", "", m["name"])
    spec = lambda k: re.sub(r"(전통|골목)?시장$", "", k)
    return name in t or (len(spec(name)) >= 2 and name.removesuffix("전통시장").removesuffix("시장") + "시장" in t)         or any(len(spec(k)) >= 2 and name.endswith(k) for k in re.findall(r"[가-힣]{2,10}시장", t))


def collect(root: Path) -> dict:
    ms, status = [], {}
    try: ms = market_list(); status["전통시장 명단"] = f"OK {len(ms)}곳"
    except Exception as e: status["전통시장 명단"] = f"실패: {e}"
    out = root / "운영" / "영업" / "시장.json"
    if not ms and out.exists(): ms = [{**m, "budget": []} for m in json.loads(out.read_text("utf-8"))["markets"]]  # 명단 실패 땐 지난 명단으로
    hits = 0
    for p in PROGRAMS:
        try:
            for n in news(p):
                for m in ms:
                    if match(m, n["title"]) and n["link"] not in {b["link"] for b in m["budget"]}: m["budget"].append(n); hits += 1
        except Exception as e: status[p] = f"실패: {e}"
    for m in ms: m["budget"].sort(key=lambda b: b["date"], reverse=True)
    status["선정 뉴스"] = f"OK {sum(1 for m in ms if m['budget'])}곳 ({hits}건)"
    d = {"updated": datetime.now().strftime("%Y-%m-%d %H:%M"), "status": status, "markets": ms}
    if ms: out.parent.mkdir(parents=True, exist_ok=True); out.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    return d


def with_state(d: dict, state: dict) -> dict:
    """영업 진행(미접촉→연락→제안→계약)은 영업 카드와 같은 저장소에 '시장:이름' 키로."""
    return {**d, "markets": [{**m, "status": "미접촉", "memo": "", **state.get("시장:" + m["name"], {})} for m in d.get("markets", [])]}


def create_markets_router(root: Path):
    from fastapi import APIRouter  # 클라우드 함수에는 fastapi가 없어서 여기서만
    r = APIRouter(prefix="/api/sales")
    ops = root / "운영" / "영업"

    @r.get("/markets")
    def markets():
        rd = lambda p, e: json.loads(p.read_text("utf-8")) if p.exists() else e
        return with_state(rd(ops / "시장.json", {"markets": []}), rd(ops / "상태.json", {}))

    return r
