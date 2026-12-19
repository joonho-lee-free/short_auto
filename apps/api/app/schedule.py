"""📅 일정 달력: 운영/일정.json 하나에 저장 + 운영/YYYY-MM/N주차 콘텐츠 폴더를 읽어 상태 자동 반영."""
import json, os, re, shutil, subprocess, threading, time, urllib.parse, urllib.request, uuid
from datetime import date
from pathlib import Path
from fastapi import APIRouter, Body, HTTPException
from fastapi import Request
from fastapi.responses import FileResponse, Response

RANK = {"계획": 0, "제작 중": 1, "승인 대기": 2, "수정 요청": 2, "승인": 3, "완료": 4}
VIDEO = {".mp4", ".mov"}


def create_schedule_router(root: Path, outputs: Path | None = None) -> APIRouter:
    ops = root / "운영"
    outputs = outputs or root / "outputs"
    store = ops / "일정.json"
    r = APIRouter(prefix="/api/schedule")

    def load() -> dict:
        return json.loads(store.read_text("utf-8")) if store.exists() else {}

    def save(d: dict):
        ops.mkdir(exist_ok=True)
        store.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")

    def channel_of(folder: str, default: str = "부산아입니꺼") -> str:
        """📺 콘텐츠 채널: 쇼츠오토 프로젝트 finish.json/project.json 의 channel (없으면 부산아입니꺼). 폴더 이름과 상관없음."""
        key = Path(folder).name.split("_", 1)[-1]
        cands = [d for d in outputs.glob(f"*_{key}") if (d / "project.json").is_file()]
        if cands:
            d = max(cands, key=lambda x: x.stat().st_mtime)
            for fn in ("finish.json", "project.json"):
                try:
                    ch = json.loads((d / fn).read_text("utf-8")).get("channel")
                    if ch: return str(ch)
                except Exception: pass
        return default

    def scan() -> dict:
        """기획.md 일정표(| 12/9 (수) | 제목 | 형식 | 폴더 |) + 폴더 안 파일로 콘텐츠 일정을 만든다."""
        out = {}
        for plan in ops.glob("*-*/*주차/*기획.md"):
            year = int(plan.parent.parent.name[:4])
            for m, d, title, kind, folder in re.findall(r"^\|\s*(\d+)/(\d+)[^|]*\|([^|]+)\|([^|]+)\|\s*([^|\s]+)\s*\|", plan.read_text("utf-8"), re.M):
                f = plan.parent / folder
                files = [p for p in f.rglob("*") if p.is_file()] if f.is_dir() else []
                videos = sorted((p for p in files if p.suffix.lower() in VIDEO), key=lambda p: p.name != "final.mp4")  # final.mp4 먼저
                auto = "승인 대기" if videos else "제작 중" if any(p.name == "대본.md" for p in files) else "계획"
                iid = "content:" + f.relative_to(root).as_posix()
                out[iid] = {"id": iid, "title": title.strip(), "lane": "콘텐츠", "date": date(year, int(m), int(d)).isoformat(),
                            "status": auto, "memo": kind.strip(), "folder": f.relative_to(root).as_posix(), "auto": True,
                            "video": videos[0].relative_to(root).as_posix() if videos else ""}
                out[iid]["credits"] = content_credits(out[iid]["folder"])
                out[iid]["channel"] = "제작템플릿" if "샘플" in plan.name else channel_of(out[iid]["folder"], "마음서재" if "마음서재" in plan.name else "부산아입니꺼")  # 프로젝트 없으면 기획 파일 이름으로
                pub = f / "발행.json"  # 🚀 플랫폼별 제목·설명·첫 댓글 초안 (대시보드 발행 칸에 미리 채움)
                if pub.is_file():
                    try: out[iid]["pub"] = json.loads(pub.read_text("utf-8"))
                    except Exception as e: print("발행.json 읽기 실패:", e)
                    fb = out[iid].get("pub", {}).get("fb") or {}  # 📝 페북 사진 글: photo 1장 또는 photos [{url, caption}] 여러 장(🧩 09 모음zip 앨범) → 영상 없이 승인 대기
                    photos = [x for x in (fb.get("photos") or []) if str(x.get("url", "")).startswith("https://") or x.get("fbid")]
                    photo = photos[0]["url"] if photos else str(fb.get("photo") or "")
                    if photo.startswith("https://") and not videos: out[iid].update(photo=photo, photos=photos, status="승인 대기")
                    elif fb.get("text") and not videos: out[iid].update(text=True, status="승인 대기")  # 📝 T 텍스트 글 (사진 없음, 페북만)
        try:  # 🧩 제작템플릿 제작사례: 그 항목에 템플릿 정보(tpl)를 붙임 → 대시보드(서버 PC·클라우드) 템플릿 칸
            from app.production.case_template import catalog
            for t in catalog():
                if "content:" + t["folder"] in out: out["content:" + t["folder"]]["tpl"] = t
        except Exception as e: print("제작템플릿 목록 읽기 실패:", e)
        return out

    gonggo_file = ops / "공공" / "공고.json"
    cache: dict = {}

    def gonggo() -> dict:  # app/gonggo.py 가 모은 공고·계약 → 공공·나라장터 갈래 (매일 아침 자동 수집)
        d = json.loads(gonggo_file.read_text("utf-8")) if gonggo_file.exists() else {}
        return {k: {"status": "계획", **v, "lane": "공공·나라장터", "auto": True} for k, v in d.get("items", {}).items() if not v.get("hide")}

    def refresh():
        from app.gonggo import collect
        try: collect(root)
        except Exception as e: print("공고 수집 실패:", e)
        try:  # 🥊 경쟁사 직원 수 (국민연금 가입자 수, 새 업체만)
            from app.firms import collect as firms; from app.sales import board
            firms(root, sorted({(e.get("f") or {}).get("winner") or e.get("firm") or "" for e in board(root)["events"] if e["kind"] == "계약"} - {""}))
        except Exception as e: print("경쟁사 직원 수 실패:", e)
        from app.markets import collect as markets  # 🏪 상인회: 부산 전통시장 명단 + 지원사업 선정 뉴스
        try: markets(root)
        except Exception as e: print("시장 수집 실패:", e)

    def gg_done() -> str:  # '지금 받기' 결과 한 줄: 건수 + 문제 있는 출처
        st = (json.loads(gonggo_file.read_text("utf-8")) if gonggo_file.exists() else {}).get("status", {})
        n = sum(int(m) for k, v in st.items() if k != "숨김" for m in re.findall(r"(\d+)건", str(v))[:1])
        bad = [k for k, v in st.items() if "정상" not in str(v) and k != "숨김"]
        return f"{n}건 받았어요" + (f" · 문제: {', '.join(bad)}" if bad else " · 모든 출처 정상")

    # 공고 수집: 매일 아침 07시 이후 하루 한 번 자동 + 필요하면 '공고 지금 받기' 버튼 (2026-12-15 대표 지시). 공공 사이트가 클라우드 접속을 막아서 수집은 서버 PC가 맡음
    def morning():  # 오늘 아직 안 받았으면 받음 → 서버를 늦게 켜도 그날 한 번은 받고, 버튼으로 이미 받았으면 건너뜀
        while True:
            if time.localtime().tm_hour >= 7 and (not gonggo_file.exists() or date.fromtimestamp(gonggo_file.stat().st_mtime) < date.today()):
                refresh()
            time.sleep(600)
    if "PYTEST_CURRENT_TEST" not in os.environ: threading.Thread(target=morning, daemon=True).start()

    @r.get("/gonggo")
    def gonggo_status():
        d = json.loads(gonggo_file.read_text("utf-8")) if gonggo_file.exists() else {}
        return {"updated": d.get("updated", ""), "status": d.get("status", {})}

    @r.get("/gonggo/summary")
    def gonggo_summary(id: str):  # 요약 칸: 원문을 읽어 핵심·참가자격·첨부·지난 낙찰 (한 번 읽으면 기억)
        from app.gonggo import summary
        if id not in cache:
            it = gonggo().get(id)
            if not it: raise HTTPException(404, "공고를 찾을 수 없어요")
            try: cache[id] = summary(it, root)
            except Exception as e: raise HTTPException(502, f"원문을 못 읽었어요: {e}")
        return cache[id]

    @r.post("/gonggo/refresh")
    def gonggo_refresh():
        refresh(); return gonggo_status()

    @r.get("")
    def items():
        saved, auto = load(), scan()
        res = []
        for iid, a in auto.items():  # 자동 상태와 직접 바꾼 상태 중 더 나아간 쪽 (같으면 직접 바꾼 쪽)
            s = saved.get(iid, {})
            st = s.get("status") if RANK.get(s.get("status"), -1) >= RANK[a["status"]] else a["status"]
            res.append({**a, **s, "status": st})
        g = gonggo()
        from app.sales import pitch_items  # 영업 대상 부서의 '제안 적기' 칩
        g.update(pitch_items(root))
        res += [{**a, **saved.get(k, {})} for k, a in g.items()]
        res += [v for k, v in saved.items() if k not in auto and k not in g and not k.startswith(("content:", "g2b:", "g2bc:", "ag:", "momo:", "busan:", "plan:", "biz:", "bto:", "bipa:", "sales:", "gu:"))]
        return res

    @r.put("/{iid:path}")
    def upsert(iid: str, patch: dict = Body(...)):
        d = load()
        if iid == "new": iid = uuid.uuid4().hex[:8]
        d[iid] = {**d.get(iid, {}), **patch, "id": iid}
        save(d); return d[iid]

    @r.delete("/{iid:path}")
    def remove(iid: str):
        d = load(); d.pop(iid, None); save(d); return {"ok": True}

    @r.get("/video")
    def video(path: str, request: Request):  # 브라우저 안에서 재생 (구간 요청 지원이라 폰에서도 넘겨 보기 가능)
        p = (root / path).resolve()
        if root.resolve() not in p.parents or p.suffix.lower() not in VIDEO or not p.is_file(): raise HTTPException(404, "영상이 없어요")
        m = re.match(r"bytes=(\d*)-(\d*)", request.headers.get("range", ""))
        if not m: return FileResponse(p, headers={"Accept-Ranges": "bytes"})
        size = p.stat().st_size  # 아이폰 사파리는 구간(206) 응답이 있어야 재생됨
        a = int(m[1] or 0); b = min(int(m[2]) if m[2] else size - 1, a + 4_000_000, size - 1)
        with p.open("rb") as fh: fh.seek(a); data = fh.read(b - a + 1)
        return Response(data, 206, media_type="video/mp4", headers={"Content-Range": f"bytes {a}-{b}/{size}", "Accept-Ranges": "bytes"})

    @r.post("/open")
    def open_folder(folder: str = Body(..., embed=True)):
        p = (root / folder).resolve()
        if root.resolve() not in p.parents or not p.is_dir(): raise HTTPException(400, "폴더가 없어요")
        os.startfile(p)  # 서버 PC 화면에서 탐색기가 열림
        return {"ok": True}

    def content_credits(folder: str) -> str:  # 달력 제목 앞 빨간 숫자: 이 콘텐츠에 쓴 힉스필드 크레딧 (모르는 생성이 있으면 +?)
        from app.production.pricing import summarize_usage
        key = Path(folder).name.split("_", 1)[-1]
        cands = [d for d in outputs.glob(f"*_{key}") if (d / "project.json").is_file()]
        if not cands: return "0"
        s = summarize_usage(max(cands, key=lambda x: x.stat().st_mtime))
        return f"{s.total_credits:g}" + ("+?" if s.unknown_count else "")

    @r.get("/progress")
    def progress(folder: str):
        """📊 제작 과정: 운영 폴더 이름(1_빛축제3곳 → 빛축제3곳)으로 쇼츠오토 프로젝트를 찾아 단계·씬별 결과를 보여 줌."""
        key = Path(folder).name.split("_", 1)[-1]
        cands = [d for d in outputs.glob(f"*_{key}") if (d / "project.json").is_file()]
        if not cands: return {"project": "", "steps": [], "pct": 0, "scenes": []}
        d = max(cands, key=lambda x: x.stat().st_mtime)
        sc = d / "scenes"
        try: n = len(json.loads((d / "video_scenes.json").read_text("utf-8")))
        except Exception: n = len(list(sc.glob("scene_*_voice.wav")))
        has = lambda i, suf: (sc / f"scene_{i:02d}_{suf}").is_file()
        # 사진: AI 시작 그림이 없어도 지도 장면처럼 영상에서 뽑은 대표 그림(final.png)이 있으면 완료로 셈
        pic = lambda i: next((sc / f"scene_{i:02d}_{s}" for s in ("start.png", "final.png") if has(i, s)), None)
        ids = range(1, n + 1)
        merged = sc / "all_scenes_merged.mp4"
        prog = json.loads((sc / "_progress.json").read_text("utf-8")) if (sc / "_progress.json").is_file() else {}
        running = prog.get("pct", 100) < 100 and time.time() - prog.get("at", 0) < 900
        final = [p for p in (root / folder).glob("*.mp4")]
        steps = [["대본", int((d / "final_script.md").is_file()), 1],
                 ["사진", sum(pic(i) is not None for i in ids), n],
                 ["나레이션", sum(has(i, "voice.wav") for i in ids), n],
                 ["움직임", sum(has(i, "video.mp4") for i in ids), n],
                 ["합치기", prog["pct"] if running else 100 * merged.is_file(), 100],
                 ["완성 영상", int(bool(final) and merged.is_file() and max(p.stat().st_mtime for p in final) >= merged.stat().st_mtime), 1]]
        steps = [{"name": a, "done": b, "total": c} for a, b, c in steps]
        url = lambda i: f"/api/projects/{d.name}/production/scenes/{pic(i).name}?t={int(pic(i).stat().st_mtime)}"
        return {"project": d.name, "steps": steps, "now": prog.get("label") if running else "",
                "pct": round(sum(s["done"] / max(s["total"], 1) for s in steps) / len(steps) * 100),
                "scenes": [{"n": i, "img": url(i) if pic(i) else "", "voice": has(i, "voice.wav"), "video": has(i, "video.mp4")} for i in ids]}

    def add_ending(src: Path, dst: Path):
        """🎬 완성 영상 = 합친 본편 + 채널 엔딩(assets/channels/부산아입니꺼/ending.mp4, 제보 문구 포함). iPad에서도 재생되게 H.264/yuv420p/AAC로 만듦.
        엔딩 파일이 없거나 ffmpeg가 실패하면 예전처럼 본편만 복사."""
        end = root / "assets" / "channels" / "부산아입니꺼" / "ending.mp4"
        if not end.is_file(): shutil.copy2(src, dst); return
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                                   capture_output=True, text=True).stdout.strip() or 0)
        tmp = dst.with_name("_final_tmp.mp4")
        # 📐 본편 크기 그대로 (세로 1080x1920 · 가로 1920x1080). 세로 엔딩은 가로 본편에선 흐린 배경 위 가운데로
        from app.production.guide_video import _probe
        from app.production.placement import blur_fill_filter
        w, h, _ = _probe(src)
        w, h = (w, h) if w and h else (1080, 1920)
        fc = (f"[0:v]scale={w}:{h},fps=24,format=yuv420p,setsar=1[a];[1:v]{blur_fill_filter(w, h)},fps=24[b];"
              f"[a][b]xfade=transition=fade:duration=0.25:offset={max(dur - 0.25, 0):.3f}[v];"
              f"[0:a]aresample=48000[x];[1:a]aresample=48000[y];[x][y]acrossfade=d=0.25[au]")
        p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-i", str(end), "-filter_complex", fc,
                            "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
                            "-crf", "24", "-maxrate", "2500k", "-bufsize", "5000k", "-c:a", "aac", "-b:a", "128k",
                            "-movflags", "+faststart", str(tmp)], capture_output=True, text=True)
        if p.returncode or not tmp.is_file(): print("엔딩 붙이기 실패, 본편만 복사:", p.stderr[-300:]); shutil.copy2(src, dst); return
        os.replace(tmp, dst)

    def pub_targets() -> list:
        from app.publish import targets
        try: return targets(root)
        except Exception: return []

    def publish_item(iid: str, memo: str) -> tuple:
        """🚀 승인·발행: memo = {"to", "title", "desc", "comment", "privacy"} → (결과 글, 첫 성공 링크)"""
        from app.publish import publish
        v, o = scan()[iid], json.loads(memo or "{}")
        if not (v.get("video") or v.get("photo") or v.get("text")): raise RuntimeError("완성 영상이 없어요")
        notes: dict = {}
        res = publish(root, v.get("video") or v.get("photos") or v.get("photo") or [], o.get("to") or [], o.get("title", ""), o.get("desc", ""), o.get("comment", ""), o.get("privacy") or "public", o.get("per"), notes)
        names = {t["key"]: t["name"] for t in pub_targets()}
        ok = [u for u in res.values() if not u.startswith("실패")]
        msg = "\n".join(f"{names.get(k, k)}: {u}" + (f"\n  ↳ {notes[k]}" if notes.get(k) else "") for k, u in res.items())
        posted = {k.split(":")[0]: u for k, u in res.items() if not u.startswith("실패")}  # 달력 로고용: {"yt": url, "fb": url, "ig": url}
        return (msg if ok else "실패 · " + msg), (ok[0] if ok else ""), posted

    jobs: list = []  # 서버 PC 화면에서 누른 발행 (클라우드 commands와 같은 모양)

    from app.hf_usage import cached as hf_cached

    @r.get("/higgsfield")
    def higgsfield(): return hf_cached(root) or {}

    @r.get("/publish/targets")
    def publish_targets(): return pub_targets()

    @r.post("/command")
    def command(body: dict):
        iid, pb = body.get("id", ""), body.get("publish") or {}
        if body.get("action") != "publish" or iid not in scan(): raise HTTPException(400, "서버 PC 화면에서는 발행만 돼요")
        if not pb.get("to") or not str(pb.get("title", "")).strip(): raise HTTPException(400, "올릴 곳과 제목을 정해 주세요")
        job = {"item": iid, "action": "publish", "memo": "", "status": "받음", "message": "올리는 중", "at": time.strftime("%m-%d %H:%M")}
        jobs.insert(0, job)
        def run():
            try:
                job["message"], link, posted = publish_item(iid, json.dumps(pb, ensure_ascii=False)); job["status"] = "실패" if job["message"].startswith("실패") else "완료"
                if link: d = load(); cur = d.get(iid, {}); d[iid] = {**cur, "status": "완료", "link": cur.get("link") or link, "posted": {**cur.get("posted", {}), **posted}, "id": iid}; save(d)
            except Exception as e: job["status"], job["message"] = "실패", str(e)
        threading.Thread(target=run, daemon=True).start()
        return job

    @r.get("/commands")
    def commands(id: str = ""): return [j for j in jobs if j["item"] == id][:5]

    def push_loop():
        """☁ 클라우드 대시보드(busan6576)와 주고받기. 15초마다 지시(다시 합치기)를 받아 실행하고,
        1분마다 콘텐츠 일정·제작 진행·부서 카드와 완성 영상 미리보기를 바뀐 것만 올림."""
        cfg_file, last, tick, g_mtime = root / "config" / "cloud_sync.json", "", 0, 0.0
        def call(cfg, sub, body):
            req = urllib.request.Request(cfg["url"] + sub, json.dumps(body, ensure_ascii=False).encode(), {"Content-Type": "application/json", "X-Sync-Token": cfg["token"]})
            return json.loads(urllib.request.urlopen(req, timeout=60).read() or b"{}")
        def merge(iid: str) -> str:  # 쇼츠오토 '전체 합치기' → 운영 폴더 final.mp4로 복사
            folder = scan()[iid]["folder"]; pid = progress(folder)["project"]
            if not pid: raise RuntimeError("이 콘텐츠의 쇼츠오토 프로젝트를 못 찾았어요")
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:8010/api/projects/{urllib.parse.quote(pid)}/production/merge-all", b"", method="POST"), timeout=1800).read()
            merged = outputs / pid / "scenes" / "all_scenes_merged.mp4"
            fin = outputs / pid / "finish.json"  # 채널 프리셋 프로젝트는 합치기가 이미 엔딩을 붙임 → 두 번 안 붙이기
            has_end = fin.is_file() and json.loads(fin.read_text(encoding="utf-8")).get("ending")
            if channel_of(folder) == "부산아입니꺼" and not has_end: add_ending(merged, root / folder / "final.mp4")
            else: shutil.copy2(merged, root / folder / "final.mp4")  # 마음서재 등: 채널 마무리(finish.json BGM 등)는 합치기에서 이미 들어감, 부산아입니꺼 엔딩 안 붙임
            return f"완성 영상을 새로 만들었어요 ({pid})"
        def edit(iid: str, memo: str) -> str:  # 수정 요청: 서버 PC의 Claude(명령줄)가 메모대로 고친 뒤 다시 합침
            exes = sorted(Path(os.environ.get("APPDATA", "")).glob("Claude/claude-code/*/*/claude.exe"), key=lambda p: p.stat().st_mtime)
            if not exes: raise RuntimeError("서버 PC에 명령줄 Claude가 없어요")
            v = scan()[iid]; pid = progress(v["folder"])["project"]
            prompt = (f"부산아입니꺼 쇼츠 '{v['title']}' 수정 요청이 대시보드에서 왔어: {memo}\n"
                      f"- 운영 폴더: {v['folder']} / 쇼츠오토 프로젝트: outputs/{pid}\n"
                      "- 프로젝트 파일(video_scenes.json, scene_data.json 등)이나 쇼츠오토 로컬 API(http://127.0.0.1:8010, 코드는 apps/api/app 참고)로 고쳐.\n"
                      "- apps/ 코드는 고치지 말고, 마지막 '전체 합치기'는 하지 마 (끝나면 자동으로 함). 생성 영상 안 화면 글자·타 브랜드 금지는 지켜.\n"
                      "- 끝나면 무엇을 바꿨는지 한두 문장 한국어로만 답해. 못 하면 이유를 한 문장으로.")
            p = subprocess.run([str(exes[-1]), "-p", prompt, "--permission-mode", "acceptEdits", "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash(curl:*)"],
                               cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=1500)
            if p.returncode: raise RuntimeError((p.stderr or p.stdout).strip()[-300:] or "Claude 실행 실패")
            return p.stdout.strip()[-400:] + " → " + merge(iid)
        def draft(c: dict) -> str:  # 💬 답글 초안: 서버 PC Claude(구독, 추가 비용 없음)
            exes = sorted(Path(os.environ.get("APPDATA", "")).glob("Claude/claude-code/*/*/claude.exe"), key=lambda p: p.stat().st_mtime)
            if not exes: return ""
            prompt = ("너는 부산 여행·맛집 채널 '부산아입니꺼' 운영자야. 아래 시청자 댓글에 달 답글 한 개만 써.\n"
                      "- 표준어, 친근하고 짧게 (1~2문장, 이모지 0~1개). 사투리 쓰지 마.\n"
                      "- 모르는 사실·가격·영업시간은 지어내지 말고, 협업·광고 문의면 프로필 메일로 연락 달라고 안내해.\n"
                      "- 욕설·광고·스팸이면 답글 대신 정확히 '(답글 안 함)'이라고만 써.\n"
                      "- 답글 문장만 출력해. 따옴표·설명 붙이지 마.\n\n"
                      f"[{c.get('platform')}] {c.get('author')}: {c.get('text')}\n게시물: {c.get('post')}")
            p = subprocess.run([str(exes[-1]), "-p", prompt, "--model", "haiku", "--allowedTools", ""], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=180)
            return p.stdout.strip()[:500] if not p.returncode else ""
        link = ""
        while True:
            time.sleep(15); tick += 1
            if not cfg_file.exists(): continue
            try:
                cfg, did_cmd = json.loads(cfg_file.read_text("utf-8")), False
                for c in call(cfg, "/commands", {}):
                    try:
                        if c["action"] == "collect": refresh(); msg = gg_done()
                        elif c["action"] == "stats": from app.sns_daily import post_stats; msg = f"오늘 올린 글 {post_stats(root, today=True)}개 숫자 갱신"  # 📊 '조회 지금 확인' = 오늘 글만
                        elif c["action"] == "edit": msg = edit(c["item"], c.get("memo", ""))
                        elif c["action"] == "publish": msg, link, posted = publish_item(c["item"], c.get("memo", ""))
                        else: msg = merge(c["item"])
                        st = "완료" if not msg.startswith("실패") else "실패"
                    except Exception as e: msg, st = str(e) or e.__class__.__name__, "실패"
                    call(cfg, "/command", {"cid": c["cid"], "status": st, "message": msg, **({"link": link, "posted": posted} if c["action"] == "publish" and link else {})}); did_cmd = True; link = ""
                for c in call(cfg, "/drafts", {}):  # 초안 없는 새 댓글
                    d = draft(c)
                    if d: call(cfg, "/draft", {"id": c["id"], "draft": d})
                if gonggo_file.exists() and gonggo_file.stat().st_mtime != g_mtime:  # 새로 모은 공고를 클라우드로
                    m = gonggo_file.stat().st_mtime; call(cfg, "/gonggo", json.loads(gonggo_file.read_text("utf-8"))); g_mtime = m
                if tick % 4 and not did_cmd: continue
                from app.channels import maybe_collect  # 📊 채널 현황 (10분마다)
                try: maybe_collect(root)
                except Exception as e: print("채널 현황 실패:", e)
                from app.sns_daily import maybe_collect as sns_collect  # 📊 어제 SNS 결과 (07:30 이후 하루 한 번 → 08시 아침 요약)
                try: sns_collect(root)
                except Exception as e: print("어제 SNS 결과 실패:", e)
                from app.sns_report import deliver  # 📊 차트 보고서 → 클라우드(대시보드·카톡 링크), 08시 넘으면 텔레그램 사진
                try: deliver(root, lambda b: call(cfg, "/report", b))
                except Exception as e: print("성과 보고서 보내기 실패:", e)
                content, cards, mk, chf, sns = scan(), ops / "영업" / "부서.json", ops / "영업" / "시장.json", ops / "채널.json", ops / "sns_daily.json"
                raw = json.dumps({"content": content, "progress": {v["folder"]: progress(v["folder"]) for v in content.values()},
                                  "cards": json.loads(cards.read_text("utf-8")) if cards.exists() else None,
                                  "markets": json.loads(mk.read_text("utf-8")) if mk.exists() else None,
                                  "channels": json.loads(chf.read_text("utf-8")) if chf.exists() else None,
                                  "targets": pub_targets(), "higgsfield": hf_cached(root), "sns_daily": json.loads(sns.read_text("utf-8")) if sns.exists() else None,
                                  "sns_posts": json.loads((ops / "sns_posts.json").read_text("utf-8")) if (ops / "sns_posts.json").exists() else None,  # 📊 달력 칸 밑 숫자
                                  "staff": json.loads((ops / "영업" / "직원.json").read_text("utf-8")) if (ops / "영업" / "직원.json").exists() else None}, ensure_ascii=False, sort_keys=True)
                if raw != last: call(cfg, "", json.loads(raw)); last = raw
                for iid, v in content.items():  # 완성 영상 미리보기: 바뀐 것만 클라우드 저장소로 바로 올림
                    if not v.get("video"): continue
                    f = root / v["video"]; sig = {"id": iid, "size": f.stat().st_size, "mtime": int(f.stat().st_mtime)}
                    up = call(cfg, "/upload", sig)
                    if up.get("url"):
                        urllib.request.urlopen(urllib.request.Request(up["url"], f.read_bytes(), {"Content-Type": "video/mp4"}, method="PUT"), timeout=600).read()
                        try: dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip() or 0)
                        except Exception: dur = 0
                        call(cfg, "/uploaded", {**sig, "dur": round(dur, 1)})  # 길이는 카톡 알림용 (클라우드가 새 영상마다 한 번 알림)
            except Exception as e: print("클라우드 동기화 실패:", e)
    if "PYTEST_CURRENT_TEST" not in os.environ: threading.Thread(target=push_loop, daemon=True).start()

    return r
