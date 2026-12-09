# -*- coding: utf-8 -*-
r"""
고른 사진만 받기 (한국관광공사 관광사진 갤러리)

사용법: 운영\2026-12\1주차\ 폴더의 '사진받기.bat'을 더블클릭.
- 같은 폴더의 사진선택.csv (콘텐츠, 폴더, 씬, 사진ID)를 읽는다.
- 사진 주소와 촬영자는 outputs\tourapi\부산_관광사진갤러리_*.csv (가장 최근 것)에서 찾는다.
- 받은 사진: <주차 폴더>\<콘텐츠 폴더>\사진\씬01_사진ID.jpg
- 콘텐츠 폴더마다 출처.txt (영상 설명·캡션에 붙여 넣을 출처 문구)를 만든다.
"""
import csv, glob, os, sys, urllib.request

WEEK = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
ROOT = os.path.abspath(os.path.join(WEEK, "..", "..", ".."))          # short_auto
GALLERY = sorted(glob.glob(os.path.join(ROOT, "outputs", "tourapi", "부산_관광사진갤러리_*.csv")))


def main():
    if not GALLERY:
        sys.exit("갤러리 목록이 없습니다. tools\\tourapi\\run_survey.bat 을 먼저 실행해 주세요.")
    gal = {r["galContentId"]: r for r in csv.DictReader(open(GALLERY[-1], encoding="utf-8-sig"))}
    sel = list(csv.DictReader(open(os.path.join(WEEK, "사진선택.csv"), encoding="utf-8-sig")))
    credits, got, miss = {}, 0, []
    for s in sel:
        g = gal.get(s["사진ID"])
        if not g or not g.get("galWebImageUrl"):
            miss.append(s["사진ID"]); continue
        folder = os.path.join(WEEK, s["폴더"], "사진")
        os.makedirs(folder, exist_ok=True)
        ext = os.path.splitext(g["galWebImageUrl"])[1] or ".jpg"
        path = os.path.join(folder, f"씬{int(s['씬']):02d}_{s['사진ID']}{ext}")
        if not os.path.exists(path):
            try:
                with urllib.request.urlopen(g["galWebImageUrl"], timeout=60) as r, open(path, "wb") as f:
                    f.write(r.read())
                got += 1
            except Exception as e:
                print(f"  실패: {s['폴더']} 씬{s['씬']} ({e})"); continue
        who = g.get("galPhotographer", "").strip()
        credits.setdefault(s["폴더"], set()).add(who)
    for folder, whos in credits.items():
        names = ", ".join(sorted(w for w in whos if w))
        with open(os.path.join(WEEK, folder, "출처.txt"), "w", encoding="utf-8") as f:
            f.write(f"사진: 한국관광공사 관광사진갤러리 (촬영 {names}) · 공공누리 제1유형\n")
    print(f"사진 {got}장 받음. 출처.txt {len(credits)}개 작성.")
    if miss:
        print("목록에서 못 찾은 사진ID:", ", ".join(miss))


if __name__ == "__main__":
    main()
