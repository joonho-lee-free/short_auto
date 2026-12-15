"""🎯 영업 대상: 전수조사 부서 카드(운영/영업/부서.json) + 진행 상태·메모(운영/영업/상태.json)
+ 공고.json에서 그 부서의 새 소식·담당자를 붙임. 달력에는 '제안 적기' 칩을 냄."""
import json, re
from datetime import date
from pathlib import Path
from fastapi import APIRouter, Body

STEPS = ["미접촉", "연락", "제안", "계약", "보류"]


def read(p: Path, empty):
    return json.loads(p.read_text("utf-8")) if p.exists() else empty


def cards(root: Path) -> list:
    ops = root / "운영"
    base, state = read(ops / "영업" / "부서.json", {}).get("cards", []), read(ops / "영업" / "상태.json", {})
    news = list(read(ops / "공공" / "공고.json", {}).get("items", {}).values())
    for c in base:
        hit = lambda it: any(m in it.get("memo", "") or m in it["title"] for m in c["members"])
        known = {re.sub(r"\s", "", x["name"]) for x in c["contracts"]}  # 전수조사에 이미 있는 계약은 '새 소식'에서 뺌
        mine = sorted((it for it in news if hit(it) and re.sub(r"^\[[^\]]+\]|\s", "", it["title"]) not in known), key=lambda it: it["date"], reverse=True)
        c["news"] = [{"id": it["id"], "date": it["date"], "title": it["title"], "memo": it.get("memo", "").split("\n")[0], "link": it.get("link", "")} for it in mine[:6]]
        c.update({"status": "미접촉", "memo": ""}, **state.get(c["name"], {}))
    return base


def pitch_items(root: Path) -> dict:
    """달력 칩: 진행 중인 부서만, 이번 달부터 12개월. 이번 달 칩은 오늘 날짜에 (바로 할 일)."""
    t, out = date.today(), {}
    for c in cards(root):
        if c["status"] in ("계약", "보류"): continue
        for m in c["pitch_months"]:
            y = t.year + (m < t.month)
            d = t if (y, m) == (t.year, t.month) else date(y, m, 1)
            iid, short = f"sales:{c['name']}:{y}-{m:02d}", re.sub(r"\s*\(.*", "", c["name"])
            out[iid] = {"id": iid, "title": f"📞 제안 적기 · {short}", "card": c["name"], "lane": "영업·상인회", "date": d.isoformat(), "status": "계획", "auto": True,
                        "memo": f"{c['what'][:80]}\n{c['when'] or '지난 발주 ' + ', '.join(f'{x}월' for x in c['order_months'])} · 지금 상태: {c['status']}"}
    return out


GUGUN = re.compile(r"중구|서구|동구|영도구|부산진구|동래구|남구|북구|해운대구|사하구|금정구|강서구|연제구|수영구|사상구|기장군")


def org_type(org: str, src: str) -> str:
    if src == "기업마당": return "지원사업"
    if re.search(r"교육|학교|대학|국립|병원|청$|부$|처$|위원회$", org) and "부산광역시" not in org: return "교육·국가기관"
    if GUGUN.search(org) and not re.search(r"재단|공단|공사", org): return "구·군청"
    if re.search(r"재단|진흥원|공사|테크노파크|공단|센터|클래식부산|관광공사|정보산업|디자인|문화재단|콘텐츠", org + src): return "출연·공공기관"
    return "부산시 본청"


def work_type(title: str) -> str:
    if re.search(r"SNS|숏폼|쇼츠|유튜브|인스타|채널|릴스|블로그|소셜|뉴미디어|온라인 홍보|인플루언서", title, re.I): return "SNS·쇼츠 운영"
    if re.search(r"영상|동영상|영화|다큐", title): return "홍보영상 제작"
    return "기타"


def band(amt: float) -> str:  # 부가세 포함 금액 구간
    return "지금 가능" if 0 < amt <= 2.2e7 else "장애인기업 후" if 0 < amt <= 5.5e7 else ""


def direct(kind: str, memo: str, amt: float, hide: str) -> bool:
    """부서에 직접 제안하는 1인 견적 수의계약 대상. 공고(입찰·전자견적)와 지원사업은 아님.
    부산시 계약은 계약방법(수의1인견적)으로, 나라장터 계약은 '수의계약'만 나와서 5,500만 이하 수의계약을 1인 견적으로 봄(추정), 발주예정은 금액만 봄."""
    if hide or not 0 < amt <= 5.5e7 or kind in ("공고", "지원"): return False
    if kind == "예정": return True
    return "수의1인견적" in memo or (" 수의계약" in memo and "2인" not in memo)


def board(root: Path) -> dict:
    """한 화면용 사건 목록: 전수조사 계약 + 공고.json(공고·계약·발주예정·지원) + 제안 적기. 기관 분류·일 종류·1인 가능 여부를 붙임."""
    cs, ev, seen = cards(root), [], set()
    st = read(root / "운영" / "영업" / "상태.json", {})  # 표로 보기의 진행상태·메모는 '공고:id' 키
    member = {m: c["name"] for c in cs for m in c["members"]}
    for c in cs:
        for i, x in enumerate(c["contracts"]):
            seen.add((re.sub(r"\s", "", x["name"]), int(x["amount"] or 0)))
            ev.append({"id": f"sv:{c['name']}:{i}", "date": x["date"], "kind": "계약", "title": x["name"], "org": "부산광역시", "dept": c["name"], "card": c["name"],
                       "amount": x["amount"] or 0, "firm": x["firm"], "src": "전수조사", "otype": "부산시 본청", "work": work_type(x["name"]),
                       "one": (x["amount"] or 0) <= 5.5e7, "direct": x["entry"] in ("지금 가능", "확인서 후"), "band": band(x["amount"] or 0)})
    for it in read(root / "운영" / "공공" / "공고.json", {}).get("items", {}).values():
        hide = it.get("hide", "")
        if hide and "범위 초과" not in hide: continue  # 지역제한은 아예 뺌, 금액 초과는 '1인 수주 가능'에서만 빠짐
        t = it["title"]; kind = "계약" if t.startswith("[계약]") else "예정" if t.startswith("[예정]") else "지원" if t.startswith("[지원]") else "공고"
        name = re.sub(r"^\[[^\]]+\]\s*", "", t); amt = int(it.get("vat") or 0)
        if kind == "계약" and (re.sub(r"\s", "", name), amt) in seen: continue
        head = it.get("memo", "").split(" · ")[0].split("\n")[0]
        dept = head if it["src"] in ("부산시 수의계약", "부산시 발주계획", "나라장터 계약", "나라장터", "구·군 수의계약") else it["src"]
        card = next((v for m, v in member.items() if m in head or (it["src"].startswith("부산시") and m in dept)), "")
        ev.append({"id": it["id"], "date": it["date"], "kind": kind, "title": name, "org": head, "dept": card or dept, "card": card, "amount": amt,
                   "src": it["src"], "otype": "부산시 본청" if it["src"].startswith("부산시") or head == "부산광역시" else org_type(head, it["src"]),
                   "work": work_type(name), "one": 0 < amt <= 5.5e7 and not hide, "direct": direct(kind, it.get("memo", ""), amt, hide), "band": band(amt), "deadline": bool(it.get("deadline")), "gg": True, "link": it.get("link", ""),
                   "f": it.get("f") or {}, "fit": it.get("fit", ""), "hide": hide, "state": st.get("공고:" + it["id"], {}),
                   "memo": it.get("memo", "")})
    for p in pitch_items(root).values():
        ev.append({"id": p["id"], "date": p["date"], "kind": "적기", "title": p["title"].replace("📞 ", ""), "org": "부산광역시", "dept": p["card"], "card": p["card"],
                   "amount": 0, "src": "제안 적기", "otype": "부산시 본청", "work": "기타", "one": True, "direct": True, "band": "", "memo": p["memo"]})
    return {"steps": STEPS, "cards": cs, "events": ev}


def create_sales_router(root: Path) -> APIRouter:
    r = APIRouter(prefix="/api/sales")
    store = root / "운영" / "영업" / "상태.json"

    @r.get("")
    def list_cards():
        return {"steps": STEPS, "cards": cards(root)}

    @r.get("/board")
    def get_board():  # 영업·공공 한 화면
        return board(root)

    @r.put("/{name:path}")
    def update(name: str, patch: dict = Body(...)):  # {status, memo}
        d = read(store, {})
        d[name] = {**d.get(name, {}), **{k: v for k, v in patch.items() if k in ("status", "memo", "result", "person", "tel", "staff", "gear")}}
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
        return d[name]

    return r
