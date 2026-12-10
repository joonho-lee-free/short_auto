"""🥊 경쟁사 체급: 업체별 직원 수(국민연금 가입자 수, 자동)와 직접 적은 직원 수·장비 메모.
자동: 공공데이터포털 '국민연금공단_국민연금 가입 사업장 내역' API (B552015/NpsBplcInfoInqireServiceV2). 서비스키는 tour_api_key.txt 를 같이 씀.
같은 이름이 여러 곳이면 부산(법정동 26) 사업장만, 그래도 여러 곳이면 비워 둠. 결과는 운영/영업/직원.json"""
import json, re, urllib.parse, urllib.request
from pathlib import Path

API = "https://apis.data.go.kr/B552015/NpsBplcInfoInqireServiceV2"


def call(key: str, op: str, **q) -> list:
    u = f"{API}/{op}?" + urllib.parse.urlencode({"serviceKey": key, "dataType": "json", "numOfRows": 20, "pageNo": 1, **q})
    d = json.loads(urllib.request.urlopen(u, timeout=30).read().decode("utf-8"))
    if "OpenAPI_ServiceResponse" in d: raise RuntimeError(d["OpenAPI_ServiceResponse"]["cmmMsgHeader"]["returnAuthMsg"])
    it = (d.get("response", {}).get("body", {}).get("items") or {}).get("item") or []
    return it if isinstance(it, list) else [it]


def staff(key: str, firm: str) -> int | None:
    name = re.sub(r"\(주\)|주식회사|\(유\)|유한회사|\s", "", firm)
    if len(name) < 2: return None
    hits = [x for x in call(key, "getBassInfoSearchV2", wkpl_nm=name) if str(x.get("ldongAddrMgplDgCd", "")).startswith("26") and str(x.get("wkplJnngStcd", "1")) == "1"]
    if len(hits) != 1: return None
    det = call(key, "getDetailInfoSearchV2", seq=hits[0]["seq"])
    return int(det[0].get("jnngpCnt", 0)) if det else None


def collect(root: Path, firms: list[str]) -> dict:
    f = root / "운영" / "영업" / "직원.json"
    d = json.loads(f.read_text("utf-8")) if f.exists() else {}
    key = (root / "tour_api_key.txt").read_text("utf-8").strip()
    for firm in firms:
        if firm in d: continue
        try: d[firm] = staff(key, firm)
        except RuntimeError as e: print("직원 수 조회 불가:", e); break  # 키 미등록이면 다음에 다시
        except Exception: d[firm] = None
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    return d


def firms_view(root: Path) -> dict:
    """업체명 → {staff_auto, staff, gear} (staff·gear 는 화면에서 ✎ 로 적은 값, 상태.json 의 '업체:이름')."""
    auto = root / "운영" / "영업" / "직원.json"; st = root / "운영" / "영업" / "상태.json"
    a = json.loads(auto.read_text("utf-8")) if auto.exists() else {}
    s = json.loads(st.read_text("utf-8")) if st.exists() else {}
    out = {k: {"staff_auto": v} for k, v in a.items() if v}
    for k, v in s.items():
        if k.startswith("업체:"): out.setdefault(k[3:], {}).update({x: v[x] for x in ("staff", "gear") if v.get(x) not in (None, "")})
    return out


def create_firms_router(root: Path):
    from fastapi import APIRouter
    r = APIRouter(prefix="/api/sales/firms")
    r.get("")(lambda: firms_view(root))
    return r
