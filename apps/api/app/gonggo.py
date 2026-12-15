"""🏛 공공 공고 자동 수집 → 운영/공공/공고.json (달력 '공공·나라장터' 갈래로 표시)

소스: 조달청 입찰공고 API(키 승인되면 자동) / 모모365 / 부산시 수의계약·발주계획 / 구·군 수의계약 16곳 / 기업마당 / 부산관광공사·부산정보산업진흥원 게시판.
기준과 판정 근거: 작업내용/20261208_03_부울경_공공홍보용역_조사.md
"""
import json, re, ssl, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta
from pathlib import Path

KW = re.compile(r"홍보|SNS|영상|콘텐츠|컨텐츠|유튜브|숏폼|마케팅|뉴미디어|온라인|캠페인|인플루언서|브랜딩|릴스")
SKIP = re.compile(r"CCTV|영상감시|프로젝터|스크린|조명|영상회의|장비|임차|임대|설치|송출|부스|홍보관|홍보물품|구독|유지관리|유지보수|의료영상|판독|PACS|감리|공사|급식|기술지도|영상의학|회계검증|X-ray|초음파")
AREA = re.compile(r"부산|울산|경상남도|경남|창원|김해|양산|진주|통영|거제|사천|밀양|함안|거창|합천|남해|하동|산청|함양|의령|창녕")
UA = {"User-Agent": "Mozilla/5.0"}


def get(url: str, tries: int = 3) -> str:
    for i in range(tries):
        try:
            ctx = ssl._create_unverified_context() if "bepa.kr" in url else None  # 경제진흥원은 인증서 체인이 불완전
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40, context=ctx) as r:
                return r.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:  # 공공데이터포털은 키 오류도 403 본문으로 알려 줌
            return e.read().decode("utf-8", "ignore")
        except OSError:
            if i == tries - 1: raise
            time.sleep(3)


def ymd(s: str) -> str:
    d = re.sub(r"\D", "", s or "")
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) >= 8 else ""


def tier(price: float) -> str:  # 추정가격(부가세 제외) 기준
    if not price: return ""
    if price <= 2e7: return "지금 1인 견적 가능 구간"
    if price <= 5e7: return "장애인기업 1인 견적 구간"
    if price <= 1e8: return "1억 이하 견적 경쟁"
    return "경쟁입찰"


def won(n: float) -> str:
    return f"{n / 1e4:,.0f}만" if n else "금액 미상"


def g2b(key: str) -> tuple[list, str]:
    """조달청 입찰공고(용역) 최근 7일. 키가 아직 미승인이면 상태만 돌려줌."""
    end = datetime.now(); beg = end - timedelta(days=6)  # 범위 7일 이내만 허용
    out, page = [], 1
    while page <= 20:
        q = urllib.parse.urlencode({"serviceKey": key, "pageNo": page, "numOfRows": 500, "inqryDiv": 1, "type": "json",
                                    "inqryBgnDt": beg.strftime("%Y%m%d0000"), "inqryEndDt": end.strftime("%Y%m%d%H%M")})  # 끝이 미래면 07 에러
        txt = get(f"https://apis.data.go.kr/1230000/ad/BidPublicInfoService02/getBidPblancListInfoServc02?{q}")  # 승인된 02 버전
        if "SERVICE_KEY" in txt or "OpenAPI_ServiceResponse" in txt:
            return [], "승인 대기 (키 미등록)"
        if "ResponseError" in txt: return [], "오류: " + (re.search(r'"resultMsg":\s*"([^"]+)', txt) or ["", txt[:60]])[1]
        body = json.loads(txt).get("response", {}).get("body", {})
        rows = body.get("items") or []
        rows = rows.get("item", []) if isinstance(rows, dict) else rows
        for b in rows:
            name, inst = b.get("bidNtceNm", ""), f'{b.get("ntceInsttNm", "")} {b.get("dminsttNm", "")}'
            if not (KW.search(name) and AREA.search(inst)) or SKIP.search(name) or b.get("ntceKindNm") == "취소공고": continue
            price = float(b.get("presmptPrce") or b.get("asignBdgtAmt") or 0)
            out.append({"id": f'g2b:{b.get("bidNtceNo")}-{b.get("bidNtceOrd", "")}', "title": name, "date": ymd(b.get("bidClseDt") or b.get("opengDt") or b.get("bidNtceDt")),
                        "link": b.get("bidNtceDtlUrl", ""), "deadline": True, "src": "나라장터",
                        "f": {"org": b.get("dminsttNm") or b.get("ntceInsttNm"), "no": b.get("bidNtceNo"), "method": b.get("cntrctCnclsMthdNm"), "kind": b.get("srvceDivNm"),
                              "base": float(b.get("asignBdgtAmt") or price * 1.1), "rate": b.get("sucsfbidLwltRate"), "close": b.get("bidClseDt"),
                              "person": b.get("ntceInsttOfclNm"), "tel": b.get("ntceInsttOfclTelNo"), "region": "지역제한" if b.get("cmmnSpldmdCorpRgnLmtYn") == "Y" else ""},
                        "memo": f'{b.get("dminsttNm") or b.get("ntceInsttNm")} · 추정 {won(price)} · {b.get("cntrctCnclsMthdNm", "")} · {tier(price)}\n개찰 {b.get("opengDt", "")} · 참가자격(지역·직접생산)은 원문 확인'})
        if page * 500 >= int(body.get("totalCount") or 0): break
        page += 1; time.sleep(0.3)
    return out, f"정상 ({len(out)}건)"


def momo() -> list:
    """모모365 공고 목록(부산 12·울산 17·경남 23) 중 홍보·콘텐츠 건. 열: 번호|공고명|추정금액|지역|투찰마감일|게시일|개시일|입찰일"""
    out = []
    for area in (12, 17, 23):
        for p in (1, 2, 3):
            h = get(f"https://www.momo365.net/BidInfo?ViewType=list&AreaCode={area}&BidState=0&OrderBy=RegDTime&iPageNum={p}&StartNum={(p - 1) * 10}&lstSearchType=BidName&SearchWord=&keyword=&isLike=")
            rows = h.split('<tr id="tr_')[1:]
            for t in rows:
                code = re.search(r"iBidCode=([^\"&]+)", t)
                td = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<td[^>]*>([\s\S]*?)</td>", t)]
                if not code or len(td) < 6 or not KW.search(td[2]) or SKIP.search(td[2]): continue
                price = float(td[3].replace(",", "") or 0) if td[3].replace(",", "").isdigit() else 0
                out.append({"id": f"momo:{code[1]}", "title": td[2], "date": ymd(td[5]), "deadline": True, "src": "모모365",
                            "link": f"https://www.momo365.net/BidInfo?cd=free&ViewType=detail&iBidCode={code[1]}",
                            "memo": f"{td[4]} · 추정 {won(price)} · {tier(price)}\n게시 {td[6] if len(td) > 6 else ''} · 참가자격은 원문 확인"})
            if len(rows) < 10: break
            time.sleep(0.3)
    return out


def busan_contracts(days: int = 60) -> list:
    """부산시 수의계약 공개(용역) 최근 계약: 마감 공고가 아니라 '누가 어느 부서에서 받았나' 영업 참고용."""
    out, seen = [], set()
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    for k in ("홍보", "SNS", "영상", "콘텐츠", "유튜브", "숏폼", "마케팅"):
        for p in (1, 2, 3):
            h = get(f"https://www.busan.go.kr/depart/abpcontract?schCtrtkindcd=2&curPage={p}&schKeywordB={urllib.parse.quote(k)}")
            rows = [(cells(t), re.search(r'href="(abpcontract/view\?[^"]+)"', t)) for t in h.split("<tr")[2:]]
            rows = [(r, v) for r, v in rows if len(r) >= 8]
            old = False
            for (no, dept, name, dt, amt, firm, _, how), v in ((r[:8], v) for r, v in rows):
                if dt < since: old = True; continue
                if (dt, name, amt) in seen or SKIP.search(name): continue
                seen.add((dt, name, amt))
                out.append({"id": "busan:" + (re.search(r"schCtrtacctbookmngno=(\d+)", v[1])[1] if v else no), "title": f"[계약] {name.replace('&#039;', chr(39))}", "date": dt, "deadline": False, "status": "완료",
                            "src": "부산시 수의계약", "link": "https://www.busan.go.kr/depart/" + v[1].replace("&amp;", "&") if v else "https://www.busan.go.kr/depart/abpcontract?schCtrtkindcd=2",
                            "memo": f"{dept} · {firm} · {amt}원 · {how}\n이 부서·업체가 영업 참고 대상",
                            "f": {"org": dept, "winner": firm, "win_amt": float(amt.replace(",", "") or 0), "method": how, "close": dt}})
            if old or len(rows) < 10: break
            time.sleep(0.3)
    return out


def cells(t: str) -> list:
    return [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip() for x in re.findall(r"<td[^>]*>([\s\S]*?)</td>", t)]


BIZ_KW = re.compile(KW.pattern + r"|판로|브랜드|커머스|크리에이터|수행기관|공급기업|디지털")


def bizinfo() -> list:
    """기업마당 지원사업(부산·울산·경남, 접수 중) 중 홍보·마케팅·콘텐츠 관련. 마감 = 신청기간 끝날."""
    out = []
    for p in range(1, 16):
        h = get(f"https://www.bizinfo.go.kr/sii/siia/selectSIIA200View.do?rows=15&cpage={p}&schAreaDetailCodes=6260000,6310000,6480000")
        rows = h.split("<tr")[2:]
        for t in rows:
            pid, td = re.search(r"pblancId=(PBLN_\d+)", t), cells(t)
            if not pid or len(td) < 7 or not BIZ_KW.search(td[2]): continue
            end = re.findall(r"\d{4}-\d{2}-\d{2}", td[3])
            out.append({"id": f"biz:{pid[1]}", "title": f"[지원] {td[2]}", "date": end[-1] if end else td[6], "deadline": bool(end), "src": "기업마당",
                        "link": f"https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId={pid[1]}",
                        "memo": f"{td[1]} · {td[4]} · {td[5]}\n신청기간 {td[3]}"})
        if len(rows) < 15: break
        time.sleep(0.3)
    return out


def boards() -> list:
    """기관 게시판: 부산관광공사 입찰공고(작성일), 부산정보산업진흥원 입찰공고(개찰일)."""
    out = []
    for p in (1, 2):
        for t in re.sub(r"<!--[\s\S]*?-->", "", get(f"https://bto.or.kr/kor/CMS/Board/Board.do?mCode=MN051&page={p}")).split("<tr")[2:]:
            a, d = re.search(r"href='(\?[^']+board_seq=\d+)'[^>]*>([\s\S]*?)</a>", t), re.search(r"\d{4}-\d{2}-\d{2}", t)
            title = re.sub(r"\s+", " ", a[2]).strip() if a else ""
            if a and d and KW.search(title) and not SKIP.search(title):
                out.append({"id": "bto:" + re.search(r"board_seq=(\d+)", a[1])[1], "title": f"[공고] {title}", "date": d[0], "deadline": False, "src": "부산관광공사",
                            "link": "https://bto.or.kr/kor/CMS/Board/Board.do" + a[1].replace("&amp;", "&"), "memo": "부산관광공사 입찰공고 (게시일 기준, 마감은 원문 확인)"})
        for t in get(f"https://bipa.kr/board/bidding?page={p}").split("<tr")[2:]:
            a, td = re.search(r"href=\"([^\"]+)\"", t), cells(t)  # 번호|공고번호|공고일|개찰일|공고명|추정금액|계약형태|계약방법
            if len(td) < 8 or not KW.search(td[4]) or SKIP.search(td[4]): continue
            price = float(td[5].replace(",", "") or 0) if td[5].replace(",", "").isdigit() else 0
            out.append({"id": f"bipa:{td[1]}", "title": td[4], "date": td[3], "deadline": True, "src": "부산정보산업진흥원",
                        "link": a[1].replace("&amp;", "&") if a else "https://bipa.kr/board/bidding",
                        "memo": f"부산정보산업진흥원 · 추정 {won(price)} · {td[7]} · {tier(price)}\n공고 {td[2]} · 개찰 {td[3]}"})
        time.sleep(0.3)
    return out


def orderplans() -> list:
    """부산시·산하기관 발주계획(용역): 공고 전 '예정' 사업. 발주 예정월 1일에 표시."""
    out, now = {}, datetime.now()
    for y in {now.year, (now + timedelta(days=45)).year}:
        for k in ("홍보", "SNS", "영상", "콘텐츠", "마케팅", "유튜브"):
            for p in range(1, 6):
                h = get(f"https://www.busan.go.kr/depart/orderplans?srchKey=ORDERPLANS_TY_2&srchYear={y}&curPage={p}&srchText={urllib.parse.quote(k)}")
                rows = [(cells(t), re.search(r'href="(?:/depart/)?(orderplans/view\?orderNo=\d+)', t)) for t in h.split("<tr")[2:]]
                rows = [(r, v) for r, v in rows if len(r) >= 8]
                for (no, _, name, when, budget, org, size, tel), v in ((r[:8], v) for r, v in rows):
                    m = re.match(r"(\d{4})\D+(\d{1,2})", when)
                    if not m or SKIP.search(name): continue
                    won_ = float(budget.replace(",", "") or 0) * 1000
                    out[no] = {"id": f"plan:{no}", "title": f"[예정] {name}", "date": f"{m[1]}-{int(m[2]):02d}-01", "deadline": False, "src": "부산시 발주계획",
                               "link": "https://www.busan.go.kr/depart/" + v[1] if v else "https://www.busan.go.kr/depart/orderplans", "memo": f"{org} · 예산 {won(won_)} · {tier(won_ / 1.1)}\n{size} · ☎ {tel} (발주 전 미리 제안)",
                               "f": {"org": org, "base": won_, "tel": tel, "kind": "발주 예정"}}
                if len(rows) < 10: break
                time.sleep(0.3)
    return list(out.values())


def g2b_contracts(key: str, weeks: int = 4) -> tuple[list, str]:
    """나라장터 계약정보(용역): 부산 수요기관(구·군·공공기관)의 홍보·영상 계약. 이름 검색만 되고 기관 검색은 안 돼서 받은 뒤 거름."""
    out, end = {}, datetime.now()
    for w in range(weeks):  # 조회 범위 7일 이내만 허용
        e = end - timedelta(days=7 * w); b = e - timedelta(days=6)
        for k in ("홍보", "SNS", "영상", "콘텐츠", "유튜브", "마케팅", "숏폼", "뉴미디어"):
            for page in range(1, 6):
                q = urllib.parse.urlencode({"serviceKey": key, "pageNo": page, "numOfRows": 500, "inqryDiv": 1, "type": "json",
                                            "inqryBgnDate": b.strftime("%Y%m%d"), "inqryEndDate": e.strftime("%Y%m%d"), "cntrctNm": k})
                txt = get(f"https://apis.data.go.kr/1230000/ao/CntrctInfoService/getCntrctInfoListServcPPSSrch?{q}")
                if "SERVICE_KEY" in txt or "OpenAPI_ServiceResponse" in txt: return [], "승인 대기 (키 미등록)"
                if "ResponseError" in txt: return list(out.values()), "오류: " + (re.search(r'"resultMsg":\s*"([^"]+)', txt) or ["", txt[:60]])[1]
                body = json.loads(txt).get("response", {}).get("body", {})
                rows = body.get("items") or []
                for c in rows:
                    dm = [x.split("^") for x in re.findall(r"\[([^\]]+)\]", c.get("dminsttList", ""))]
                    org = next((x[2] for x in dm if len(x) > 2 and "부산" in x[2]), "")
                    name = c.get("cntrctNm", "")
                    if not org or SKIP.search(name): continue
                    amt = int(float(c.get("thtmCntrctAmt") or c.get("totCntrctAmt") or 0))
                    firm = (re.findall(r"\[([^\]]+)\]", c.get("corpList", "")) or ["^^^?"])[0].split("^")
                    out[c["untyCntrctNo"]] = {"id": f'g2bc:{c["untyCntrctNo"]}', "title": f"[계약] {name}", "date": c.get("cntrctDate") or ymd(c.get("rgstDt")),
                        "deadline": False, "status": "완료", "src": "나라장터 계약", "link": c.get("cntrctDtlInfoUrl", ""),
                        "memo": f'{org} · {firm[3] if len(firm) > 3 else "?"} · {amt:,}원 · {c.get("cntrctCnclsMthdNm", "")}\n'
                                f'계약 {c.get("cntrctInsttNm", "")} {c.get("cntrctInsttChrgDeptNm", "")} {c.get("cntrctInsttOfclNm", "")} (계약 담당)',
                        "f": {"org": org, "no": c.get("ntceNo") or c["untyCntrctNo"], "method": c.get("cntrctCnclsMthdNm"), "kind": c.get("bsnsDivNm"),
                              "period": f'{c.get("cntrctCnclsDate", "")} ~ {c.get("cntrctPrd", "")}', "winner": firm[3] if len(firm) > 3 else "", "win_amt": amt,
                              "person": f'{c.get("cntrctInsttNm", "")} {c.get("cntrctInsttOfclNm", "")}'.strip(), "tel": c.get("cntrctInsttOfclTelNo"), "close": c.get("cntrctDate")}}
                if page * 500 >= int(body.get("totalCount") or 0): break
                time.sleep(0.2)
    return list(out.values()), f"정상 ({len(out)}건)"


PROC = re.compile(r"용역|입찰|견적|대행|수행기관|위탁|공모|제작사|운영사")
AGENCIES = (("부산테크노파크", "https://www.btp.or.kr/kor/CMS/Board/Board.do?mCode=MN013"),
            ("부산경제진흥원", "https://www.bepa.kr/kor/view.do?no=1508"),
            ("부산디자인진흥원", "https://www.dcb.or.kr/01_news/?mcode=0401010000"),
            ("부산문화재단", "https://www.bscf.or.kr/view.do?no=1011"),
            ("부산콘텐츠코리아랩", "https://www.cklbusan.com/WWW/board/47"))


def agencies() -> list:
    """기관 게시판 5곳: 표(tr)나 목록(li) 한 줄에 링크+날짜가 있는 구조를 공통으로 읽음. 용역·입찰 성격 + 홍보·영상 키워드만."""
    out = []
    for src, url in AGENCIES:
        for t in re.split(r"<tr|<li", re.sub(r"<!--[\s\S]*?-->", "", get(url))):
            a, d = re.search(r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>([\s\S]*?)</a>", t), re.search(r"20\d\d[-.]\d\d[-.]\d\d", t)
            if not (a and d): continue
            span = re.search(r'class="txt">([^<]+)', t)  # 문화재단은 제목이 span.txt, 링크는 show('번호')
            title = (span[1] if span else re.sub(r"\s+", " ", re.sub(r"<[^>]+>|&nbsp;", " ", a[2]))).strip()
            plain = re.sub(r"콘텐츠\s*코리아\s*랩", "", title)
            if not (KW.search(plain) and PROC.search(plain)) or SKIP.search(plain) or re.search(r"결과|선정|채용", plain): continue
            sn = re.search(r"show\('(\d+)'\)", t)
            link = f"{url}&pgMode=show&pbancSn={sn[1]}" if sn else urllib.parse.urljoin(url, a[1].replace("&amp;", "&"))
            num = re.sub(r"\D", "", link)[-12:]
            out.append({"id": f"ag:{src}:{num}", "title": f"[공고] {title[:80]}", "date": d[0].replace(".", "-"), "deadline": False,
                        "src": src, "link": link, "memo": f"{src} 게시판 (게시일 기준, 마감·금액은 원문 확인)"})
    return out


GU_SITES = {"중구": "http://contract.bsjunggu.go.kr", "서구": "https://www.bsseogu.go.kr/contract", "동구": "http://contract.bsdonggu.go.kr",
            "부산진구": "https://www.busanjin.go.kr/contract", "동래구": "http://contract.dongnae.go.kr", "남구": "http://contract.bsnamgu.go.kr",
            "북구": "https://contract.bsbukgu.go.kr", "해운대구": "https://www.haeundae.go.kr/contract", "사하구": "http://contract.saha.go.kr",
            "금정구": "http://contract.geumjeong.go.kr/cmios", "강서구": "http://contract.bsgangseo.go.kr", "연제구": "https://contract.yeonje.go.kr",
            "수영구": "http://contract.suyeong.go.kr", "사상구": "http://contract.sasang.go.kr", "기장군": "http://contract.gijang.go.kr"}
GU_KEYS = ("홍보", "SNS", "영상", "콘텐츠", "유튜브", "숏폼", "마케팅")


def gu_item(gu: str, no: str, gov: str, name: str, amt: int, dt: str, firm: str, how: str, link: str) -> dict:
    org = f"부산광역시 {gu}" + ("" if gov in ("", "본청") else f" {gov}")
    return {"id": f"gu:{gu}:{no}", "title": f"[계약] {name.strip()}", "date": dt, "deadline": False, "status": "완료", "src": "구·군 수의계약", "link": link,
            "memo": f"{org} · {firm} · {amt:,}원 · {how}\n이 부서·업체가 영업 참고 대상",
            "f": {"org": org, "winner": firm, "win_amt": amt, "method": how, "close": dt}}


def gu_contracts(days: int = 60) -> tuple[list, str]:
    """구·군 수의계약 공개(용역) 최근 계약. 15곳은 같은 '계약정보공개시스템'(JSON 조회), 영도구만 자체 페이지라 엑셀(표) 전체를 받아 거름."""
    out, bad, end = {}, [], datetime.now()
    beg = end - timedelta(days=days)
    ctx, hdr = ssl._create_unverified_context(), {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36",  # 부산진구는 브라우저 UA가 아니면 403
                                                  "Content-Type": "application/json; charset=UTF-8", "X-Requested-With": "XMLHttpRequest"}
    for gu, host in GU_SITES.items():
        try:
            for k in GU_KEYS:
                for page in range(1, 6):
                    q = {"page": page, "rowNum": 100, "ctrtNm": k, "ctrtYmdFr": beg.strftime("%Y%m%d"), "ctrtYmdTo": end.strftime("%Y%m%d")}
                    req = urllib.request.Request(f"{host}/basis/ajaxOptionalList.do", data=json.dumps(q).encode(), headers=hdr)
                    with urllib.request.urlopen(req, timeout=40, context=ctx) as r: d = json.loads(r.read().decode("utf-8", "ignore"))
                    for c in d.get("dataList") or []:
                        name = c.get("ctrtNm") or ""
                        if c.get("ctrtKind") != "용역" or SKIP.search(name): continue
                        out[f"{gu}{c['ctrtAcctBookMngNo']}"] = gu_item(gu, c["ctrtAcctBookMngNo"], c.get("ctrtGovNm") or "", name, int(c.get("ctrtAmt") or 0),
                                                                     ymd(c.get("ctrtYmd")), c.get("custNm") or "", c.get("ctrtMeth") or "", f"{host}/basis/optionalList.do")
                    if page >= int(d.get("totalPages") or 0): break
                time.sleep(0.2)
        except (OSError, ValueError, KeyError):
            bad.append(gu)
    try:  # 영도구: 열 = 번호|관서명|계약명|계약금액|계약일|계약방법|계약대상자, ckind=2 용역
        since = beg.strftime("%Y-%m-%d")
        for t in get("https://www.yeongdo.go.kr/excel/contractrelay/gyeyakInfo.do?ckind=2&ctype=su").split("<tr")[2:]:
            td = cells(t)
            if len(td) < 7 or td[4] < since or not KW.search(td[2]) or SKIP.search(td[2]): continue
            no = td[4] + "-" + re.sub(r"\W", "", td[2])[:30]  # 번호는 새 계약이 들어오면 밀려서 날짜+이름으로
            out[no] = gu_item("영도구", no, td[1], td[2], int(td[3].replace(",", "") or 0), td[4], td[6], td[5],
                                                 "https://www.yeongdo.go.kr/01180.web")
    except OSError:
        bad.append("영도구")
    return list(out.values()), f"정상 ({len(out)}건)" + (f" · 실패: {', '.join(bad)}" if bad else "")


NOT_BUSAN = re.compile(r"울산|경상남도|경남|창원|김해|양산|진주|통영|거제|사천|밀양|함안|거창|합천|남해|하동|산청|함양|의령|창녕")


def vat_of(it: dict) -> float:
    """메모에서 부가세 포함 금액: 추정가격은 ×1.1, 예산·계약금액은 그대로. 관광공사는 원문에서 찾음."""
    memo = it.get("memo", "")
    if m := re.search(r"(추정|예산) ([\d,]+)만", memo): return float(m[2].replace(",", "")) * 1e4 * (1.1 if m[1] == "추정" else 1)
    if m := re.search(r" · ([\d,]{5,})원 · ", memo): return float(m[1].replace(",", ""))
    if (it["src"] == "부산관광공사" or it["id"].startswith("ag:")) and (m := re.search(r"(기초금액|사업금액|추정가격|추정금액|예산액)\s*[:：]?\s*금?\s*([\d,]{5,})\s*원", re.sub(r"<[^>]+>|&nbsp;", " ", get(it["link"])))):
        return float(m[2].replace(",", "")) * (1.1 if m[1].startswith("추정") else 1)
    return 0


def blocked(it: dict) -> str:
    """우리(부산 사업장, 1인 장애인기업)가 못 따는 공고면 이유를 돌려줌 → 달력에서 숨김."""
    head = it.get("memo", "").split(" · ")[0]  # 지역을 먼저 보고(아예 뺌), 금액은 그다음(1인 범위 밖 표시)
    if it["src"] == "모모365" and "부산" not in head and "전국" not in head: return f"지역제한({head})"
    if it["src"] == "기업마당" and re.match(r"\[지원\] \[(울산|경남)\]", it["title"]): return "울산·경남 기업 대상"
    if it["src"] == "나라장터" and "부산" not in head: return f"부산 외 기관({head})"
    if it["vat"] > 5.5e7: return f"1인 수의 범위 초과({won(it['vat'])})"
    return ""


def collect(root: Path) -> dict:
    """소스를 모아 운영/공공/공고.json 에 저장. 한 소스가 실패해도 나머지는 저장."""
    dest = root / "운영" / "공공" / "공고.json"
    prev = json.loads(dest.read_text("utf-8")) if dest.exists() else {"items": {}}
    items, status, fresh = dict(prev.get("items", {})), {}, set()
    key_file = root / "tour_api_key.txt"
    jobs = {"나라장터 API": lambda: g2b(key_file.read_text().strip()) if key_file.exists() else ([], "키 파일 없음"),
            "모모365": lambda: (momo(), None), "부산시 수의계약": lambda: (busan_contracts(), None),
            "부산시 발주계획": lambda: (orderplans(), None), "기업마당 지원사업": lambda: (bizinfo(), None),
            "관광공사·정보산업진흥원": lambda: (boards(), None),
            "나라장터 계약(부산 기관)": lambda: g2b_contracts(key_file.read_text().strip()) if key_file.exists() else ([], "키 파일 없음"),
            "기관 게시판 5곳": lambda: (agencies(), None), "구·군 수의계약 16곳": gu_contracts}
    for name, job in jobs.items():
        try:
            got, st = job()
            for it in got:
                if it["date"]: items[it["id"]] = it; fresh.add(it["id"])
            status[name] = st or f"정상 ({len(got)}건)"
        except Exception as e:  # 사이트 구조가 바뀌면 여기서 알 수 있음
            status[name] = f"실패: {e}"[:120]
    cut = (datetime.now() - timedelta(days=120)).strftime("%Y-%m-%d")  # 이번에 안 보인 오래된 건만 정리 (상시 모집은 유지)
    items = {k: v for k, v in items.items() if k in fresh or (v["date"] >= cut and not re.fullmatch(r"busan:\d{1,6}", k))}
    sig = lambda v: (re.sub(r"\s", "", v["title"]), v["memo"].split(" · ")[2] if v["memo"].count(" · ") > 2 else "")
    city = {sig(v): k for k, v in items.items() if k.startswith(("busan:", "gu:"))}  # 본청·구군 계약은 나라장터에도 나옴 → 나라장터 쪽을 뺌
    for k, v in list(items.items()):
        if k.startswith("g2bc:") and sig(v) in city:
            del items[k]
    for it in items.values():
        if "vat" not in it:  # 새로 받은 건(과 예전 형식)만 금액·판정 계산
            it["vat"] = vat_of(it)
        it["fit"] = "지금 가능" if 0 < it["vat"] <= 2.2e7 else "장애인기업 후 가능" if 0 < it["vat"] <= 5.5e7 else ""
        it["hide"] = blocked(it)  # 규칙이 바뀌어도 예전 건까지 다시 판정
    area = sum(1 for v in items.values() if v.get("hide") and "범위 초과" not in v["hide"])
    big = sum(1 for v in items.values() if "범위 초과" in v.get("hide", ""))
    status["숨김"] = f"지역제한 {area}건 · 5,500만 초과 {big}건"
    data = {"updated": datetime.now().strftime("%Y-%m-%d %H:%M"), "status": status, "items": items}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    return data


if __name__ == "__main__":  # 직접 실행: python -m app.gonggo (apps/api 폴더에서)
    print(json.dumps(collect(Path(__file__).resolve().parents[3])["status"], ensure_ascii=False))


# ───────── 요약 칸: 원문을 읽어 핵심·참가자격 판정·첨부·지난 낙찰을 뽑는다 ─────────
STOP = re.compile(r"^(목록|이전글|다음글|# 해시태그|본 공고와 유사한 공고)")
OTHER_AREA = re.compile(r"울산|경상남도|경남|창원|김해|양산|진주|통영|거제|사천|밀양|서울|경기|대구|인천|광주|대전|전라|충청|강원|제주|경상북도|경북")


def lines(html: str) -> list:
    h = re.sub(r"<(script|style|noscript)[\s\S]*?</\1>|<!--[\s\S]*?-->", "", html, flags=re.I)
    h = re.sub(r"<br\s*/?>|</(p|div|tr|li|h\d|dt|dd|table|ul)>", "\n", h, flags=re.I)
    h = re.sub(r"</t[dh]>", " ", h)
    h = re.sub(r"<[^>]+>", " ", h)
    for a, b in (("&nbsp;", " "), ("&#160;", " "), ("&lt;", "<"), ("&gt;", ">"), ("&#039;", "'"), ("&quot;", '"'), ("&amp;", "&")): h = h.replace(a, b)
    return [l for l in (re.sub(r"\s+", " ", x).strip() for x in h.split("\n")) if len(l) > 1]


def body(ls: list, title: str) -> list:
    """제목이 나오는 줄부터 '목록' 같은 끝 표시 전까지 = 본문."""
    core = re.sub(r"^\[[^\]]+\]\s*", "", title)[:12]
    i = next((n for n, l in enumerate(ls) if core and core in l), None)
    if i is None: return []
    out = []
    for l in ls[max(i - 1, 0):]:
        if out and STOP.match(l): break
        out.append(l)
    return out[:400]


def facts(txt: str) -> list:
    pick = lambda pat: (m := re.search(pat, txt)) and re.sub(r"\s+", " ", m.group("v")).strip(" :|")
    out = []
    for label, pat in (("금액", r"(기초금액|사업금액|추정가격|추정금액|용역금액|예산액|계약금액|지원규모|지원금액)(\(천원\))?\s*[:：]?\s*(?P<v>금?\s*[\d,]{4,}\s*(천원|원|만원)?)"),
                       ("마감", r"(투찰마감일|입찰서\s*제출\s*마감|제출\s*마감|견적서\s*제출\s*마감|신청기간|접수기간|모집기간|발주시기)\s*[:：]?\s*(?P<v>[^\n,]{4,40})"),
                       ("개찰", r"(입찰\(개찰\)일|개찰일시?|개찰일자)\s*[:：]?\s*(?P<v>\d{4}[-./]\s?\d{1,2}[-./]\s?\d{1,2}[^\n]{0,10})"),
                       ("계약방법", r"(계약방법|입찰방법|계약입찰방법)\s*[:：]?\s*(?P<v>[^\n,(\s][^\n(]{1,50})"),
                       ("기간", r"(용역기간|사업기간|계약기간|수행기간)\s*[:：]?\s*(?P<v>[^\n]{4,40})")):
        v = pick(pat)
        if v: out.append([label, v[:80]])
    return out


def tasks(ls: list) -> list:
    """과업 내용: '용역내용·과업내용·사업개요·지원내용' 다음 몇 줄."""
    for n, l in enumerate(ls):
        if re.search(r"용역\s*내용|과업\s*내용|사업\s*개요|지원\s*내용|사업\s*내용|주요\s*과업", l):
            rest = [x for x in ls[n:n + 10] if len(x) < 160 and not re.search(r"\.(hwpx?|pdf|zip)|KB\)|MB\)|저작권|하위메뉴|생활정보|이전기관", x)]
            return rest[:5]
    return []


def verdict(it: dict, txt: str) -> dict:
    """참가자격 판정: 막힘 이유가 있으면 막힘, 아니면 금액 구간으로."""
    t, why, need = it["title"], [], []
    if t.startswith("[계약]"): return {"level": "참고", "why": ["이미 계약된 건이에요. 같은 부서에 다음 사업을 제안할 때 참고하세요."]}
    if t.startswith("[지원]"): return {"level": "확인", "why": ["지원사업이에요. 우리 고객(소상공인)이 신청해 마케팅비를 받는 용도인지, 수행기관 모집인지 원문을 확인하세요."]}
    area = re.search(r"(본점\s*소재지|사업장\s*소재지|소재한|소재지가|지역제한)[^\n]{0,80}", txt)
    if area and OTHER_AREA.search(area.group()) and "부산" not in area.group(): why.append("지역제한: " + area.group()[:60])
    if re.search(r"직접생산\s*확인", txt): why.append("직접생산확인증명서 필요")
    if re.search(r"소프트웨어\s*사업자", txt): why.append("소프트웨어사업자 등록 필요")
    if re.search(r"소기업|소상공인\s*확인서", txt): need.append("소기업·소상공인 확인서")
    if re.search(r"나라장터|국가종합전자조달|G2B", txt, re.I): need.append("나라장터 등록")
    if re.search(r"실적", txt) and re.search(r"협상", txt): need.append("수행실적 평가 있음")
    m = re.search(r"(기초금액|사업금액|추정가격|추정금액|예산액)(\(천원\))?\s*[:：]?\s*금?\s*([\d,]{4,})\s*(천원)?", txt)
    won_ = float(m[3].replace(",", "")) * (1000 if (m[2] or m[4]) else 1) if m else 0
    vat = (won_ if m[1] in ("기초금액", "사업금액", "예산액") else won_ * 1.1) if won_ else it.get("vat", 0)
    if why: level = "막힘"
    elif not vat: level = "확인"; why.append("금액을 못 찾았어요. 원문 확인")
    elif vat <= 2.2e7: level = "지금 가능"; why.append(f"{won(vat)}(부가세 포함) · 일반 업체도 1인 견적 가능 구간")
    elif vat <= 5.5e7: level = "장애인기업 후"; why.append(f"{won(vat)} · 장애인기업이면 1인 견적 가능 구간")
    elif vat <= 1.1e8: level = "견적 경쟁"; why.append(f"{won(vat)} · 2인 이상 견적(추첨형), 소기업이면 참여 가능")
    else: level = "경쟁입찰"; why.append(f"{won(vat)} · 제한경쟁·협상, 실적 필요")
    if t.startswith("[예정]"): why.append("아직 공고 전이에요. 담당 부서에 미리 제안하기 좋은 때예요.")
    return {"level": level, "why": why, "need": need}


def files(html: str, base: str) -> list:
    out = []
    for m in re.finditer(r'<a[^>]+href="([^"]*(?:[Dd]own|[Ff]ile|atch|\.hwpx?|\.pdf|\.zip|\.docx?)[^"]*)"[^>]*>([\s\S]{0,800}?)</a>', html):
        href, name = m[1], re.sub(r"\s+", " ", re.sub(r"<[^>]+>|&nbsp;", " ", m[2])).strip()
        if not re.search(r"\.(hwpx?|pdf|zip|docx?|xlsx?)", name):  # 기업마당처럼 파일명이 앞에 따로 있는 경우
            near = re.findall(r">\s*([^<>]{2,120}\.(?:hwpx?|pdf|zip|docx?|xlsx?))\s*<", html[max(0, m.start() - 1500):m.start()])
            name = near[-1].strip() if near else name
        if not name or "javascript" in href or len(out) >= 8: continue
        if not re.search(r"\.(hwpx?|pdf|zip|docx?|xlsx?)|공고|과업|제안|지시서|붙임|첨부", name): continue
        out.append({"name": name[:80], "url": urllib.parse.urljoin(base, href.replace("&amp;", "&"))})
    return out


def past(it: dict, key: str) -> list:
    """같은 공고의 나라장터 낙찰(공고번호가 있으면) + 부산시 수의계약에서 비슷한 사업."""
    out = []
    no = re.search(r"R\d{2}BK\d{8}", it.get("id", "") + it.get("link", "") + it.get("memo", ""))
    if no and key:
        q = urllib.parse.urlencode({"serviceKey": key, "inqryDiv": 4, "bidNtceNo": no[0], "type": "json", "numOfRows": 3, "pageNo": 1})
        try:
            for b in (json.loads(get(f"https://apis.data.go.kr/1230000/as/ScsbidInfoService/getScsbidListSttusServc?{q}")).get("response", {}).get("body", {}).get("items") or [])[:1]:
                out.append(f'이 공고 낙찰: {b.get("bidwinnrNm")} {won(float(b.get("sucsfbidAmt") or 0))} (낙찰률 {b.get("sucsfbidRate")}%, 참가 {b.get("prtcptCnum")}개사)')
        except Exception: pass
    words = [w for w in re.sub(r"\[[^\]]+\]|\d{4}년?|용역|사업|제작|운영|및|입찰|공고|\(.*?\)", " ", it["title"]).split() if len(w) > 1]
    for q in ([" ".join(words[:2])] if len(words) >= 2 else []) + [m.group() for m in [KW.search(it["title"])] if m]:
        h = get(f"https://www.busan.go.kr/depart/abpcontract?schCtrtkindcd=2&schKeywordB={urllib.parse.quote(q)}")
        rows = [r for r in (cells(t) for t in h.split("<tr")[2:]) if len(r) >= 8 and not SKIP.search(r[2])]
        for r in rows[:5]:
            s = f"{r[3]} {r[1]} · {r[2]} · {r[5]} {r[4]}원 ({r[7]})"
            if s not in out and not r[2] in it["title"]: out.append(s)
        if len(out) >= 4: break
    return out[:6]


def summary(it: dict, root: Path) -> dict:
    link, key_file = it.get("link", ""), root / "tour_api_key.txt"
    key = key_file.read_text().strip() if key_file.exists() else ""
    if it["title"].startswith("[예정]"):  # 발주계획 상세는 목록과 같은 표뿐이라 메모로 충분
        return {"facts": [["예산", won(it.get("vat", 0))], ["발주 예정", it["date"][:7]]], "tasks": [], "verdict": verdict(it, it.get("memo", "")),
                "files": [], "past": past(it, key), "link": link, "note": ""}
    html = get(link) if link.startswith("http") and "g2b.go.kr" not in link else ""
    b = body(lines(html), it["title"]) if html else []
    txt = "\n".join(b) + "\n" + it.get("memo", "")
    return {"facts": facts(txt), "tasks": [] if it["title"].startswith("[계약]") else tasks(b), "verdict": verdict(it, txt), "files": files(html, link) if html else [],
            "past": past(it, key), "link": link, "note": "" if html else "원문은 나라장터 페이지라 직접 읽지 못했어요. 아래 링크로 확인하세요."}
