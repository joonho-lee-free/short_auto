# -*- coding: utf-8 -*-
r"""
부산 식당 사진 사용 가능 여부 조회 (한국관광공사 TourAPI, KorService2)

하는 일
1) TourAPI에서 부산 '음식점' 목록 전체를 불러온다.
2) 식당마다 사진 목록과 사진별 공공누리 유형(cpyrhtDivCd)을 확인한다.
3) 결과 표를 outputs\tourapi\부산식당_사진가능여부_날짜.csv 로 저장한다. (엑셀에서 바로 열림)
4) 원하면 '제1유형(Type1)' 사진만 사진\식당명\ 폴더에 받는다. 출처 표기 문구도 함께 저장.

인증키: short_auto 폴더의 tour_api_key.txt 에서 읽는다. (없으면 입력받아 저장)
하루 호출 한도에 걸리면 중간 결과를 기억해 두었다가, 다음 날 다시 실행하면 이어서 한다.
외부 패키지 없이 파이썬 기본 기능만 사용한다.
"""
import csv
import datetime
import getpass
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://apis.data.go.kr/B551011/KorService2"
APP = "busanaipnikka"

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))          # short_auto
KEY_FILE = os.path.join(ROOT, "tour_api_key.txt")
OUT_DIR = os.path.join(ROOT, "outputs", "tourapi")
PHOTO_DIR = os.path.join(ROOT, "사진")
CACHE_FILE = os.path.join(OUT_DIR, "detail_cache.json")

CREDIT = "출처: 한국관광공사 (공공누리 제1유형, 출처표시 조건으로 상업적 이용 가능)"


class QuotaError(Exception):
    pass


class Tee:
    """화면에 찍히는 내용을 실행기록.txt 에도 남긴다 (오류 확인용)."""
    def __init__(self, stream, path):
        self.stream = stream
        self.file = open(path, "a", encoding="utf-8")
    def write(self, s):
        try:
            self.stream.write(s)
        except Exception:
            pass
        self.file.write(s)
        self.file.flush()
    def flush(self):
        try:
            self.stream.flush()
        except Exception:
            pass


def load_key():
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, encoding="utf-8-sig") as f:
            key = f.read().strip()
        if key:
            return key
    key = getpass.getpass("TourAPI 일반 인증키를 붙여 넣고 Enter (화면에 안 보임): ").strip()
    if not key:
        sys.exit("인증키가 없어 종료합니다.")
    with open(KEY_FILE, "w", encoding="utf-8") as f:
        f.write(key)
    print(f"인증키를 {KEY_FILE} 에 저장했습니다.")
    return key


def call(op, key, **params):
    q = {"serviceKey": key, "MobileOS": "ETC", "MobileApp": APP, "_type": "json"}
    q.update({k: v for k, v in params.items() if v is not None})
    url = f"{BASE}/{op}?{urllib.parse.urlencode(q)}"
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                text = r.read().decode("utf-8", errors="replace")
            break
        except Exception as e:  # 네트워크 일시 오류
            last = e
            time.sleep(2 + attempt * 2)
    else:
        raise RuntimeError(f"{op} 호출 실패: {last}")

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # 키 오류나 한도 초과는 XML로 오는 경우가 많다
        if "LIMITED" in text or "EXCEEDS" in text:
            raise QuotaError(text[:300])
        raise RuntimeError(f"{op} 응답이 JSON이 아님:\n{text[:400]}")

    resp = data.get("response", data)
    header = resp.get("header", {})
    code = str(header.get("resultCode", "0000"))
    if code not in ("0000", "00"):
        msg = header.get("resultMsg", "")
        if "LIMIT" in msg.upper():
            raise QuotaError(msg)
        raise RuntimeError(f"{op} 오류 {code}: {msg}")
    body = resp.get("body", {}) or {}
    items = body.get("items") or {}
    if isinstance(items, dict):
        items = items.get("item", [])
    if isinstance(items, dict):
        items = [items]
    return items or [], int(body.get("totalCount") or 0)


def fetch_restaurants(key):
    """부산 음식점 전체. areaCode=6 으로 먼저, 안 되면 법정동 코드 26 으로."""
    for label, extra in (("areaCode=6", {"areaCode": 6}), ("lDongRegnCd=26", {"lDongRegnCd": 26})):
        try:
            rows, total = [], None
            page = 1
            while True:
                items, total = call("areaBasedList2", key, contentTypeId=39,
                                    numOfRows=500, pageNo=page, arrange="A", **extra)
                rows.extend(items)
                if not items or len(rows) >= total:
                    break
                page += 1
            if rows:
                print(f"부산 음식점 {len(rows)}곳을 불러왔습니다. ({label})")
                return rows
        except QuotaError:
            raise
        except Exception as e:
            print(f"  {label} 방식 실패: {e}")
    sys.exit("부산 음식점 목록을 불러오지 못했습니다. 인증키가 막 발급됐다면 1~2시간 뒤 다시 실행해 주세요.")


def load_cache():
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cache(cache):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)


def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|]', " ", s or "").strip()
    return re.sub(r"\s+", " ", s)[:60] or "이름없음"


def is_type1(code):
    return str(code or "").strip().lower() in ("type1", "1")


def download(url, path):
    if os.path.exists(path):
        return False
    with urllib.request.urlopen(url, timeout=60) as r, open(path, "wb") as f:
        f.write(r.read())
    return True


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    key = load_key()
    restaurants = fetch_restaurants(key)

    cache = load_cache()
    stopped = False
    todo = [r for r in restaurants if str(r.get("contentid")) not in cache]
    print(f"사진 정보 확인: 새로 {len(todo)}곳 (이미 확인 {len(restaurants) - len(todo)}곳)")
    for i, r in enumerate(todo, 1):
        cid = str(r.get("contentid"))
        try:
            imgs, _ = call("detailImage2", key, contentId=cid, imageYN="Y", numOfRows=100, pageNo=1)
        except QuotaError:
            print("\n오늘 호출 한도에 걸렸습니다. 지금까지 결과로 표를 만들고, 내일 다시 실행하면 이어서 합니다.")
            stopped = True
            break
        except Exception as e:
            print(f"  [{r.get('title')}] 사진 조회 실패: {e}")
            continue
        cache[cid] = [{"url": im.get("originimgurl"), "type": im.get("cpyrhtDivCd")} for im in imgs]
        if i % 25 == 0:
            save_cache(cache)
            print(f"  {i}/{len(todo)} 확인")
        time.sleep(0.1)
    save_cache(cache)

    today = datetime.date.today().strftime("%Y%m%d")
    out_csv = os.path.join(OUT_DIR, f"부산식당_사진가능여부_{today}.csv")
    rows = []
    for r in restaurants:
        cid = str(r.get("contentid"))
        imgs = cache.get(cid)
        first_t1 = bool(r.get("firstimage")) and is_type1(r.get("cpyrhtDivCd"))
        n_all = None if imgs is None else len(imgs)
        n_t1 = None if imgs is None else sum(is_type1(x["type"]) for x in imgs)
        usable = "확인 전" if imgs is None else ("가능" if (n_t1 or first_t1) else "불가")
        rows.append({
            "식당명": r.get("title", ""),
            "주소": (r.get("addr1", "") + " " + r.get("addr2", "")).strip(),
            "전화": r.get("tel", ""),
            "콘텐츠ID": cid,
            "대표사진": "있음" if r.get("firstimage") else "없음",
            "대표사진_유형": r.get("cpyrhtDivCd", ""),
            "추가사진_수": "" if n_all is None else n_all,
            "추가사진_제1유형_수": "" if n_t1 is None else n_t1,
            "바로사용": usable,
        })
    rows.sort(key=lambda x: (x["바로사용"] != "가능", x["식당명"]))
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    n_ok = sum(1 for x in rows if x["바로사용"] == "가능")
    n_wait = sum(1 for x in rows if x["바로사용"] == "확인 전")
    print("\n================ 결과 ================")
    print(f"부산 음식점: {len(rows)}곳")
    print(f"제1유형 사진이 있어 바로 쓸 수 있는 곳: {n_ok}곳")
    if n_wait:
        print(f"아직 확인 못 한 곳: {n_wait}곳 (내일 다시 실행)")
    print(f"표 저장: {out_csv}")

    if n_ok == 0:
        return
    ans = input(f"\n바로 쓸 수 있는 {n_ok}곳의 제1유형 사진을 사진 폴더에 받을까요? (y/n): ").strip().lower()
    if ans != "y":
        print("다운로드는 건너뜁니다.")
        return

    got = 0
    for r in restaurants:
        cid = str(r.get("contentid"))
        urls = []
        if r.get("firstimage") and is_type1(r.get("cpyrhtDivCd")):
            urls.append(("00_대표", r["firstimage"]))
        for n, im in enumerate(cache.get(cid) or [], 1):
            if is_type1(im["type"]) and im["url"]:
                urls.append((f"{n:02d}", im["url"]))
        if not urls:
            continue
        folder = os.path.join(PHOTO_DIR, safe_name(r.get("title")))
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "출처.txt"), "w", encoding="utf-8") as f:
            f.write(f"{r.get('title', '')}\n{CREDIT}\nTourAPI 콘텐츠ID: {cid}\n받은 날짜: {today}\n")
        for name, url in urls:
            ext = os.path.splitext(urllib.parse.urlparse(url).path)[1] or ".jpg"
            try:
                if download(url, os.path.join(folder, name + ext)):
                    got += 1
            except Exception as e:
                print(f"  [{r.get('title')}] {name} 다운로드 실패: {e}")
    print(f"사진 {got}장을 받았습니다: {PHOTO_DIR}")


if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    log_path = os.path.join(OUT_DIR, "실행기록.txt")
    sys.stdout = Tee(sys.stdout, log_path)
    sys.stderr = Tee(sys.stderr, log_path)
    print(f"\n===== 실행 {datetime.datetime.now():%Y-%m-%d %H:%M:%S} / 파이썬 {sys.version.split()[0]} =====")
    try:
        main()
    except QuotaError as e:
        print(f"오늘 호출 한도에 걸렸습니다. 내일 다시 실행해 주세요. ({e})")
    except KeyboardInterrupt:
        print("\n중단했습니다. 다시 실행하면 이어서 합니다.")
    except SystemExit as e:
        if e.code not in (None, 0):
            print(e.code)
    except Exception:
        import traceback
        print("\n오류가 났습니다. 아래 내용이 실행기록.txt 에도 저장됐습니다.")
        traceback.print_exc()
