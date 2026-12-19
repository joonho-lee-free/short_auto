"""🚀 승인된 영상을 유튜브·페이스북·인스타에 올리고 첫 댓글까지 단다.
대상 키: yt:<핸들> / fb:<페이지ID> / ig:<페이지ID>  (토큰은 서버 PC 파일에만 있음)
"""
import json, time, urllib.parse, urllib.request, uuid
from pathlib import Path

from app.channels import G, MAIN_PAGE, YOUTUBE, graph, meta_pages
from app import youtube_upload as yt


HIDDEN = {"부산맛집", "송송숯불두마리치킨", "songsongchicken_official", "이가에프앤비", "leegafnb"}  # 2026-12-15 대표: 안 쓰는 계정은 발행 칸에서 숨김 (토큰은 그대로)


def targets(root: Path) -> list:
    """대시보드에 보여 줄 발행 대상 (토큰 없이 이름만)."""
    out = [{"key": f"yt:{h}", "name": f"유튜브 · {n}"} for n, h in YOUTUBE if (root / f"youtube_token_{h}.json").exists()]
    try: pages = meta_pages(root)
    except Exception: pages = []
    for p in pages:
        out.append({"key": f"fb:{p['id']}", "name": f"페이스북 · {p['name']}" + (" (마음서재 테스트)" if p["id"] == "209553109235274" else "")})  # 2026-12-11 대표: 부산웨딩&파티를 마음서재 발행 채널로 2주 시험
        if p.get("ig"): out.append({"key": f"ig:{p['id']}", "name": f"인스타 · {p['ig_name']}"})
    out = [t for t in out if t["name"].split(" · ", 1)[-1] not in HIDDEN]
    first = ["yt:liveinbusan", "fb:615331588487172", "ig:615331588487172", "yt:bethesuccess", "fb:209553109235274"]  # 대표가 정한 순서, 나머지는 뒤에
    return sorted(out, key=lambda t: first.index(t["key"]) if t["key"] in first else len(first))


def post(url: str, data: bytes | None = None, headers: dict | None = None) -> dict:
    try: return json.loads(urllib.request.urlopen(urllib.request.Request(url, data if data is not None else b"", headers or {}, method="POST"), timeout=900).read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try: msg = json.loads(body).get("error", {}).get("message") or body
        except Exception: msg = body
        raise RuntimeError(msg[:300]) from None


def facebook(p: dict, video: Path, title: str, desc: str, comment: str, state: str = "PUBLISHED") -> str:
    """페북 릴스로 올림 (2026-12-11: 일반 동영상(/videos)은 팔로워 피드에만 떠서 재생 1~3회 → 릴스 탭·추천에 뜨는 /video_reels 로 바꿈).
    state="DRAFT" 면 공개 안 하고 초안으로만 (시험용)."""
    t = p["token"]; ep = G + f"{p['id']}/video_reels?"
    vid = post(ep + urllib.parse.urlencode({"upload_phase": "start", "access_token": t}))["video_id"]
    post(f"https://rupload.facebook.com/video-upload/v21.0/{vid}", video.read_bytes(), {"Authorization": f"OAuth {t}", "offset": "0", "file_size": str(video.stat().st_size)})
    text = desc if not title or (desc or "").startswith(title) else f"{title}\n\n{desc}".strip()  # 릴스는 제목 칸이 없어 설명 맨 위에
    post(ep + urllib.parse.urlencode({"upload_phase": "finish", "video_id": vid, "video_state": state, "description": text[:2200], "access_token": t}))
    for _ in range(60):  # 처리·게시 끝날 때까지 (최대 5분) — 끝나야 첫 댓글이 달림
        st = graph(vid, t, fields="status").get("status", {})
        if st.get("video_status") == "error": raise RuntimeError("페북 릴스 처리 실패: " + json.dumps(st, ensure_ascii=False)[:200])
        if (st.get("publishing_phase") or {}).get("status") == "complete" or (state != "PUBLISHED" and st.get("video_status") == "ready"): break
        time.sleep(5)
    if state != "PUBLISHED": return f"https://www.facebook.com/reel/{vid}", "초안(시험)"
    note = ""
    if comment:
        try:
            cid = post(G + f"{vid}/comments?" + urllib.parse.urlencode({"message": comment, "access_token": p["token"]}))["id"]
            note = "첫 댓글 ✓"
            try: post(G + f"{cid}/likes?" + urllib.parse.urlencode({"access_token": p["token"]})); note += " · 좋아요 ✓"
            except Exception as e: note += f" · 좋아요 실패({str(e)[:60]})"
        except Exception as e: note = f"첫 댓글 실패({str(e)[:80]})"
        note += " · 📌 고정은 페이스북 앱에서 (API 미지원)"
    return f"https://www.facebook.com/reel/{vid}", note


def facebook_photo(p: dict, photos: list, title: str, desc: str, comment: str) -> tuple[str, str]:
    """📝 페북 사진 글: photos = [{"url", "caption"}]. 0장이면 텍스트 글(T), 1장이면 사진 글, 여러 장이면 앨범 글(P, 🧩 09 모음zip). 첫 댓글이 있으면 달아 줌."""
    t = p["token"]; text = "\n\n".join(x for x in (title, desc) if x.strip())
    if len(photos) == 1:
        r = post(G + f"{p['id']}/photos?" + urllib.parse.urlencode({"url": photos[0]["url"], "message": text, "access_token": t}))
        pid = r.get("post_id") or r["id"]
    else:  # 사진마다 비공개로 올린 뒤 글 하나에 묶음
        ids = [post(G + f"{p['id']}/photos?" + urllib.parse.urlencode({"url": x["url"], "caption": x.get("caption", ""), "published": "false", "access_token": t}))["id"] for x in photos]
        pid = post(G + f"{p['id']}/feed?" + urllib.parse.urlencode({"message": text, "access_token": t, **{f"attached_media[{i}]": json.dumps({"media_fbid": m}) for i, m in enumerate(ids)}}))["id"]
    note = ""
    if comment:
        try: post(G + f"{pid}/comments?" + urllib.parse.urlencode({"message": comment, "access_token": t})); note = "첫 댓글 ✓"
        except Exception as e: note = f"첫 댓글 실패({str(e)[:80]})"
    return f"https://www.facebook.com/{pid}", note


def ig_wait(cid: str, t: str) -> None:
    for _ in range(60):  # 인스타가 처리할 때까지 (최대 10분)
        st = graph(cid, t, fields="status_code").get("status_code")
        if st == "FINISHED": return
        if st == "ERROR": raise RuntimeError("인스타가 영상·사진을 처리하지 못했어요")
        time.sleep(10)
    raise RuntimeError("인스타 영상 처리가 너무 오래 걸려요")


def instagram(p: dict, video: Path | None, caption: str, comment: str, user_token: str, photos: list | None = None) -> str:
    t, ig = p["token"], p["ig"]
    if photos:  # 사진 1장 = 사진 글, 여러 장 = 캐러셀(🧩 09 모음zip, 최대 10장)
        mk = lambda **q: post(G + f"{ig}/media?" + urllib.parse.urlencode({**q, "access_token": t}))["id"]
        cid = mk(image_url=photos[0]["url"], caption=caption) if len(photos) == 1 else \
            mk(media_type="CAROUSEL", caption=caption, children=",".join(mk(image_url=x["url"], is_carousel_item="true") for x in photos[:10]))
        c = {"id": cid}; ig_wait(c["id"], t)
    else:  # 2026-12-19 대표: 인스타가 가끔 'ProcessingFailedError'로 거절(12/13·16·17·18) → 새 그릇으로 최대 3번 (1분·2분 쉬고)
        data = video.read_bytes()
        for n in range(3):
            try:
                c = post(G + f"{ig}/media?" + urllib.parse.urlencode({"media_type": "REELS", "upload_type": "resumable", "caption": caption, "share_to_feed": "true", "access_token": t}))
                post(f"https://rupload.facebook.com/ig-api-upload/v21.0/{c['id']}", data, {"Authorization": f"OAuth {user_token}", "offset": "0", "file_size": str(len(data)), "Content-Type": "application/octet-stream"})  # 올리기는 사용자 토큰만 받아 줌
                ig_wait(c["id"], t); break
            except RuntimeError:
                if n == 2: raise
                time.sleep(60 * (n + 1))
    mid = post(G + f"{p['ig']}/media_publish?" + urllib.parse.urlencode({"creation_id": c["id"], "access_token": t}))["id"]
    note = ""
    if comment:
        try: post(G + f"{mid}/comments?" + urllib.parse.urlencode({"message": comment, "access_token": t})); note = "첫 댓글 ✓"
        except Exception as e: note = f"첫 댓글 실패({str(e)[:80]})"
        note += " · 📌 고정·좋아요는 인스타 앱에서 (API 미지원)"
    return graph(mid, t, fields="permalink").get("permalink", ""), note


def publish(root: Path, video: str | list, to: list, title: str, desc: str = "", comment: str = "", privacy: str = "public",
            per: dict | None = None, notes: dict | None = None) -> dict:
    """{대상키: 링크 또는 '실패: 이유'} — 한 곳이 실패해도 나머지는 계속.
    per = {"yt"|"fb"|"ig": {"title", "desc", "comment"}} 이 있으면 플랫폼마다 따로 씀 (빈 칸은 공통값).
    notes 를 주면 {대상키: '첫 댓글 ✓ · 좋아요 ✓ …'} 를 채워 줌."""
    photos = video if isinstance(video, list) else [{"url": video}] if video.startswith("https://") else []  # 사진 글: 주소 1개 또는 [{"url","caption"}]
    if any(x.get("fbid") for x in photos):  # 예전 페북 사진 재활용: 주소가 만료되므로 올릴 때 사진 번호로 새 주소를 받음
        tok = next(p["token"] for p in meta_pages(root) if p["id"] == MAIN_PAGE)
        photos = [{**x, "url": max(graph(x["fbid"], tok, fields="images")["images"], key=lambda i: i["width"])["source"]} if x.get("fbid") else x for x in photos]
    f = None if photos or video == [] else root / video; pages = {p["id"]: p for p in meta_pages(root)} if any(k[:3] in ("fb:", "ig:") for k in to) else {}
    out, notes = {}, notes if notes is not None else {}
    for k in to:
        kind, ref = k.split(":", 1)
        o = {"title": title, "desc": desc, "comment": comment, **{a: b for a, b in ((per or {}).get(kind) or {}).items() if str(b or "").strip()}}
        try:
            if kind == "yt":
                url = yt.upload(root, ref, str(f), o["title"], o["desc"], privacy=privacy)
                if o["comment"]:
                    vid = url.rsplit("/", 1)[1]
                    try: cid = yt.comment(root, ref, vid, o["comment"]); notes[k] = f"첫 댓글 ✓ · 📌 고정은 유튜브 앱에서 (API 미지원) https://www.youtube.com/watch?v={vid}&lc={cid}"
                    except Exception as e: notes[k] = f"첫 댓글 실패({str(e)[:80]})"
            elif kind == "fb" and f is None: url, notes[k] = facebook_photo(pages[ref], photos, o["title"], o["desc"], o["comment"])
            elif kind == "fb": url, notes[k] = facebook(pages[ref], f, o["title"], o["desc"], o["comment"])
            elif kind == "ig": url, notes[k] = instagram(pages[ref], f, "\n\n".join(x for x in (o["title"], o["desc"]) if x), o["comment"], (root / "meta_token.txt").read_text("utf-8").strip(), photos)
            else: raise RuntimeError("알 수 없는 대상")
            out[k] = url
        except Exception as e: out[k] = f"실패: {e}"
    return out
