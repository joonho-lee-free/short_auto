# -*- coding: utf-8 -*-
r"""
부산 사진 분류별 집계 (TourAPI)
- 국문 관광정보(KorService2): 분류별 항목 수, 대표사진 공공누리 유형(Type1/Type3) 집계
- 관광사진 정보(PhotoGalleryService1): '부산' 검색 결과 수 + 목록 저장
- 관광공모전(사진) 수상작: 부산 결과 수 + 목록 저장 (주소가 맞지 않으면 안내)
사진은 받지 않고 숫자와 목록만 만든다. 결과: short_auto\outputs\tourapi\
"""
import csv, datetime, json, os, sys, time, urllib.error, urllib.parse, urllib.request

APP = "busanaipnikka"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
KEY_FILE = os.path.join(ROOT, "tour_api_key.txt")
OUT_DIR = os.path.join(ROOT, "outputs", "tourapi")
TODAY = datetime.date.today().strftime("%Y%m%d")

TYPES = [(12, "관광지"), (14, "문화시설"), (15, "축제공연행사"), (25, "여행코스"),
         (28, "레포츠"), (32, "숙박"), (38, "쇼핑"), (39, "음식점")]


class Tee:
    def __init__(self, stream, path):
        self.stream, self.file = stream, open(path, "a", encoding="utf-8")
    def write(self, s):
        try: self.stream.write(s)
        except Exception: pass
        self.file.write(s); self.file.flush()
    def flush(self):
        try: self.stream.flush()
        except Exception: pass


def load_key():
    with open(KEY_FILE, encoding="utf-8-sig") as f:
        return f.read().strip()


def call(service, op, key, **params):
    q = {"serviceKey": key, "MobileOS": "ETC", "MobileApp": APP, "_type": "json"}
    q.update({k: v for k, v in params.items() if v is not None})
    url = f"https://apis.data.go.kr/B551011/{service}/{op}?{urllib.parse.urlencode(q)}"
    text, err = None, None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                text = r.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}"
            if e.code in (404, 403):
                break
            time.sleep(2)
        except Exception as e:
            err = str(e)
            time.sleep(2)
    if text is None:
        raise RuntimeError(err or "응답 없음")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise RuntimeError(f"JSON 아님: {text[:200]}")
    resp = data.get("response", data)
    h = resp.get("header", {})
    if str(h.get("resultCode", "0000")) not in ("0000", "00"):
        raise RuntimeError(f"{h.get('resultCode')} {h.get('resultMsg')}")
    body = resp.get("body", {}) or {}
    items = body.get("items") or {}
    if isinstance(items, dict):
        items = items.get("item", [])
    if isinstance(items, dict):
        items = [items]
    return items or [], int(body.get("totalCount") or 0)


def fetch_all(service, op, key, **params):
    rows, page = [], 1
    while True:
        items, total = call(service, op, key, numOfRows=500, pageNo=page, **params)
        rows.extend(items)
        if not items or len(rows) >= total or page >= 20:
            return rows
        page += 1


def write_csv(name, rows, cols):
    path = os.path.join(OUT_DIR, name)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])
    return path


def main():
    key = load_key()
    summary = []

    # 1) 국문 관광정보 분류별
    all_items = []
    for ct, name in TYPES:
        found = {}
        for params in ({"lDongRegnCd": 26}, {"areaCode": 6}):
            try:
                for i in fetch_all("KorService2", "areaBasedList2", key, contentTypeId=ct, arrange="A", **params):
                    found.setdefault(str(i.get("contentid")), i)
            except Exception as e:
                print(f"  {name} {params}: 조회 실패 ({e})")
        items = list(found.values())
        img = [i for i in items if i.get("firstimage")]
        t1 = [i for i in img if str(i.get("cpyrhtDivCd", "")).lower() == "type1"]
        t3 = [i for i in img if str(i.get("cpyrhtDivCd", "")).lower() == "type3"]
        summary.append([f"관광정보-{name}", len(items), len(img), len(t1), len(t3)])
        for i in items:
            i["분류"] = name
        all_items.extend(items)
        print(f"  {name}: {len(items)}곳 / 대표사진 {len(img)} / 1유형 {len(t1)} / 3유형 {len(t3)}")
    if all_items:
        write_csv(f"부산_관광정보_전체_{TODAY}.csv", all_items,
                  ["분류", "title", "addr1", "contentid", "firstimage", "cpyrhtDivCd"])

    # 2) 관광사진 갤러리
    try:
        g = fetch_all("PhotoGalleryService1", "gallerySearchList1", key, keyword="부산", arrange="A")
        summary.append(["관광사진 갤러리(부산 검색)", len(g), len(g), "설명상 1유형", ""])
        write_csv(f"부산_관광사진갤러리_{TODAY}.csv", g,
                  ["galTitle", "galPhotographyLocation", "galPhotographer", "galPhotographyMonth",
                   "galSearchKeyword", "galWebImageUrl", "galContentId"])
        print(f"  관광사진 갤러리: {len(g)}장")
    except Exception as e:
        print(f"  관광사진 갤러리: 조회 실패 ({e}) - 승인 직후면 1~2시간 뒤 다시")

    # 3) 관광공모전 수상작 (주소 후보를 차례로 시도)
    tried = []
    for svc, op, params in [
        ("PhokoAwrdService", "phokoAwrdList", {"lDongRegnCd": 26}),
        ("PhokoAwrdService", "phokoAwrdList", {"keyword": "부산"}),
        ("PhokoAwrdService1", "phokoAwrdList1", {"lDongRegnCd": 26}),
    ]:
        try:
            a = fetch_all(svc, op, key, **params)
            summary.append(["관광공모전 수상작(부산)", len(a), len(a), "설명상 1유형", ""])
            cols = sorted({k for r in a for k in r.keys()})
            write_csv(f"부산_공모전수상작_{TODAY}.csv", a, cols)
            print(f"  공모전 수상작: {len(a)}장 ({svc}/{op})")
            break
        except Exception as e:
            tried.append(f"{svc}/{op} {params}: {e}")
    else:
        print("  공모전 수상작: 주소를 찾지 못했습니다. 공공데이터포털 활용신청 상세의 End Point를 알려 주세요.")
        for t in tried:
            print("    -", t)

    path = os.path.join(OUT_DIR, f"부산사진_분류별_집계_{TODAY}.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["분류", "항목 수", "사진 있는 수", "1유형(자유 활용)", "3유형(원형만)"])
        w.writerows(summary)
    print(f"\n집계 표: {path}")


if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    log = os.path.join(OUT_DIR, "실행기록.txt")
    sys.stdout = Tee(sys.stdout, log); sys.stderr = Tee(sys.stderr, log)
    print(f"\n===== 분류별 집계 {datetime.datetime.now():%Y-%m-%d %H:%M:%S} =====")
    try:
        main()
    except Exception:
        import traceback; traceback.print_exc()
