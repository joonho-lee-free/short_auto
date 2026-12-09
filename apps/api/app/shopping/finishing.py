"""✂️ 1차 검토(✓/🔧/✗) + ⚡ 일괄 마감.

클립 짝 맞추기: inbox 파일 이름 앞 번호 = 플랜의 영상 번호
  001_리뷰.mp4            → 1번 영상
  001_가이드형_p1.mp4 / _p2 → 1번 영상을 이어 붙임 (15초가 넘는 가이드형)

마감 (영상 1편):
  1080×1920 규격 맞추기 → (여러 클립이면 이어 붙이기)
  → 아래 띠 + 짧게 끊기 자막(대사 원문, 시간은 영상 속 말소리 구간에 맞춤)
  → 위 띠 + 대제목(썸네일 문구) → 마지막 N초 CTA 문구
  → final/001_제목.mp4 + 001_업로드킷.txt, 전체 업로드목록.csv
원래 소리(영상 모델이 말한 대사·효과음)는 그대로 둠.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from app.shopping.campaigns import folder_slug, now_iso, read_state, update_state
from app.shopping.plan import read_plan

VIDEO_EXTS = (".mp4", ".mov", ".webm", ".m4v")
WIDTH, HEIGHT = 1080, 1920
PARTNERS_NOTICE = "이 게시물은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
_PART_RE = re.compile(r"(?:[_\-\s]|^)(?:p|part)(\d{1,2})$", re.I)
_OF_RE = re.compile(r"\(?(\d{1,2})\s*(?:of|/)\s*\d{1,2}\)?$", re.I)
_EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿️‍]")

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shopping-finish")
_ACTIVE: set[tuple[str, int]] = set()
_ACTIVE_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# 클립 짝 맞추기
# ---------------------------------------------------------------------------

def clip_index(name: str) -> int | None:
    m = re.match(r"^\s*(\d{1,4})", Path(name).stem)
    return int(m.group(1)) if m else None


def part_number(name: str) -> int:
    stem = Path(name).stem.strip()
    m = _PART_RE.search(stem) or _OF_RE.search(stem)
    return int(m.group(1)) if m else 1


def inbox_files(path: Path) -> list[Path]:
    d = path / "inbox"
    if not d.exists():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS and not p.name.startswith("."))


def group_clips(path: Path) -> tuple[dict[int, list[Path]], list[str]]:
    groups: dict[int, list[Path]] = {}
    unmatched: list[str] = []
    for f in inbox_files(path):
        idx = clip_index(f.name)
        if idx is None:
            unmatched.append(f.name)
            continue
        groups.setdefault(idx, []).append(f)
    for idx in groups:
        groups[idx].sort(key=lambda p: (part_number(p.name), p.name))
    return groups, unmatched


@lru_cache(maxsize=512)
def _probe_cached(path: str, mtime: float, size: int) -> tuple[float, bool]:
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", path],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        data = json.loads(res.stdout or "{}")
        dur = float((data.get("format") or {}).get("duration") or 0.0)
        has_a = any(s.get("codec_type") == "audio" for s in data.get("streams") or [])
        return dur, has_a
    except Exception:
        return 0.0, False


def probe(p: Path) -> tuple[float, bool]:
    st = p.stat()
    return _probe_cached(str(p.resolve()), st.st_mtime, st.st_size)


def parts_sig(parts: list[Path]) -> str:
    return "|".join(f"{p.name}:{int(p.stat().st_mtime)}:{p.stat().st_size}" for p in parts)


def is_active(campaign_id: str, index: int) -> bool:
    with _ACTIVE_LOCK:
        return (campaign_id, index) in _ACTIVE


def list_videos(path: Path) -> dict:
    """화면용: 영상 번호별 [플랜 카피 + 클립 + 검토 + 마감 결과]."""
    state = read_state(path)
    plan = read_plan(path) or {"videos": []}
    groups, unmatched = group_clips(path)
    by_idx = {int(v["index"]): v for v in plan.get("videos", [])}
    cid = path.name
    out: list[dict] = []
    for idx in sorted(set(by_idx) | set(groups)):
        v = by_idx.get(idx, {})
        parts = groups.get(idx, [])
        part_info = []
        total = 0.0
        for p in parts:
            dur, has_a = probe(p)
            total += dur
            part_info.append({"name": p.name, "path": f"inbox/{p.name}", "duration": round(dur, 2), "has_audio": has_a})
        result = dict(state["results"].get(str(idx)) or {})
        if result.get("status") in ("queued", "running") and not is_active(cid, idx):
            result["status"] = "error"
            result["error"] = "서버가 다시 시작돼서 중단됐어요. 다시 마감해 주세요."
        if result.get("status") == "done" and result.get("parts_sig") and parts and result["parts_sig"] != parts_sig(parts):
            result["stale"] = True
        review = state["reviews"].get(str(idx)) or {"status": "pending", "note": ""}
        from app.shopping.generator import visible_gen

        g = visible_gen(state, cid).get(str(idx)) or {}
        out.append({
            "index": idx,
            "has_plan": bool(v),
            "format": v.get("format", ""),
            "title": v.get("title", ""),
            "thumbnail_text": v.get("thumbnail_text", ""),
            "cta": v.get("cta", ""),
            "spoken_lines": v.get("spoken_lines", []),
            "script": v.get("script", ""),
            "youtube_description": v.get("youtube_description", ""),
            "seo_tags": v.get("seo_tags", []),
            "tiktok": v.get("tiktok", ""),
            "instagram": v.get("instagram", ""),
            "parts": part_info,
            "duration": round(total, 2),
            "review": review,
            "result": result,
            "gen": g,
            "shots": v.get("shots", []),
            "cuts": v.get("cuts", []),
            "callouts": v.get("callouts", []),
            # 컷 여러 개(복제형)면 이어 붙인 미리보기
            "preview": f"gen/{idx:03d}/preview.mp4" if len(part_info) > 1 and (path / "gen" / f"{idx:03d}" / "preview.mp4").exists() else "",
            "studio": (state["results"].get(str(idx)) or {}).get("studio") or None,
            "posts": upload_posts(state, v) if v else [],
        })
    return {"videos": out, "unmatched": unmatched, "template": state["template"], "gen_settings": state["gen_settings"]}


def set_review(path: Path, index: int, status: str, note: str = "") -> dict:
    if status not in ("pending", "ok", "fix", "reject"):
        raise ValueError("status 는 ok / fix / reject / pending 중 하나예요")

    def fn(st: dict) -> None:
        st["reviews"][str(index)] = {"status": status, "note": (note or "").strip()[:500], "at": now_iso()}

    update_state(path, fn)
    return {"index": index, "status": status}


def regen_request_text(path: Path) -> str:
    """✗ / 🔧 클립을 스킬에 다시 요청할 때 붙여 넣을 글."""
    state = read_state(path)
    plan = read_plan(path) or {"videos": []}
    by_idx = {int(v["index"]): v for v in plan.get("videos", [])}
    rows = []
    for key, r in sorted(state["reviews"].items(), key=lambda kv: int(kv[0])):
        if r.get("status") not in ("reject", "fix"):
            continue
        idx = int(key)
        v = by_idx.get(idx, {})
        checks = (state["results"].get(key) or {}).get("checks") or []
        reason = r.get("note") or ", ".join(checks) or "품질 불량"
        lines = "; ".join(v.get("spoken_lines") or [])
        rows.append(f"- {idx:03d}번 ({v.get('format', '')}) {'다시 생성' if r['status'] == 'reject' else '수정 필요'}: {reason}"
                    + (f" / 한국어 대사 원문: \"{lines}\"" if lines else ""))
    if not rows:
        return ""
    inbox = (path / "inbox").resolve()
    return (
        "아래 클립을 같은 번호로 다시 만들어줘. 한국어 대사는 원문 그대로 큰따옴표로 프롬프트에 넣고, "
        "영상 안에 글자는 넣지 말아줘.\n"
        + "\n".join(rows)
        + f"\n\n파일 이름은 기존과 같은 번호_포맷.mp4 로, 저장 위치: {inbox}\n"
    )


# ---------------------------------------------------------------------------
# 자동 점검 (말소리 구간·언어·길이)
# ---------------------------------------------------------------------------

def _concat_audio(parts: list[Path], out_wav: Path) -> bool:
    args = ["ffmpeg", "-y"]
    filt = []
    n = 0
    for p in parts:
        dur, has_a = probe(p)
        if has_a:
            args += ["-i", str(p.resolve())]
        else:
            args += ["-f", "lavfi", "-t", f"{max(dur, 0.1):.3f}", "-i", "anullsrc=r=16000:cl=mono"]
        filt.append(f"[{n}:a]aresample=16000,aformat=channel_layouts=mono[a{n}]")
        n += 1
    filt.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[out]")
    args += ["-filter_complex", ";".join(filt), "-map", "[out]", str(out_wav.resolve())]
    res = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return res.returncode == 0 and out_wav.exists()


def check_video(path: Path, index: int, parts: list[Path], settings, transcription_client_factory=None) -> dict:
    """길이·소리·말소리 구간·언어 점검. (OpenAI 키 없으면 받아쓰기 없이 길이·소리만)"""
    total = 0.0
    any_audio = False
    for p in parts:
        d, a = probe(p)
        total += d
        any_audio = any_audio or a
    checks: list[str] = []
    if total < 4:
        checks.append(f"너무 짧음 ({total:.1f}초)")
    if total > 61:
        checks.append(f"너무 김 ({total:.1f}초)")
    if not any_audio:
        checks.append("소리 없음")
    info: dict = {"duration": round(total, 2), "checks": checks, "parts_sig": parts_sig(parts)}
    if any_audio and transcription_client_factory and getattr(settings, "openai_api_key", ""):
        tmp = path / "final" / f"_check_{index:03d}"
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            wav = tmp / "audio.wav"
            if _concat_audio(parts, wav):
                client = transcription_client_factory(settings.openai_api_key, settings.openai_transcription_model)
                raw = client.transcribe(wav)
                segs = [s for s in (raw.get("segments") or []) if isinstance(s, dict) and str(s.get("text", "")).strip()]
                text = str(raw.get("text", "")).strip()
                lang = str(raw.get("language") or "").lower()
                info["stt_text"] = text
                info["language"] = lang
                if segs:
                    info["speech_start"] = round(float(segs[0].get("start", 0.0)), 2)
                    info["speech_end"] = round(float(segs[-1].get("end", total)), 2)
                if text and lang and lang not in ("korean", "ko"):
                    checks.append(f"한국어가 아닌 말소리 ({lang})")
        except Exception as exc:  # noqa: BLE001
            info["stt_error"] = str(exc)[:200]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return info


def check_all(path: Path, settings, transcription_client_factory=None, indexes: list[int] | None = None) -> dict:
    groups, _ = group_clips(path)
    done: dict[int, dict] = {}
    for idx, parts in sorted(groups.items()):
        if indexes and idx not in indexes:
            continue
        info = check_video(path, idx, parts, settings, transcription_client_factory)
        done[idx] = info

        def fn(st: dict, idx=idx, info=info) -> None:
            r = st["results"].setdefault(str(idx), {})
            r["checks"] = info["checks"]
            r["check"] = info

        update_state(path, fn)
    return {"checked": len(done), "results": {str(k): v for k, v in done.items()}}


# ---------------------------------------------------------------------------
# 마감
# ---------------------------------------------------------------------------

def _ass_time(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int((t % 3600) // 60):02d}:{t % 60:05.2f}"


def _title_lines(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\s*(?:/|\n|\\n)\s*", text or "") if p.strip()]
    return parts[:2]


LOOP_BLEND = 0.35


def cta_window(total: float, seconds: float, loop: bool) -> tuple[float, float]:
    """CTA 표시 구간. 보통 = 마지막 N초, 무한 루프 = 중간(45%쯤)에 N초 — 끝에 '끝났다' 신호를 안 주려고."""
    sec = max(0.5, seconds)
    if loop:
        start = max(0.0, min(total * 0.45, total - sec - 1.5))
        return start, min(total, start + sec)
    return max(0.0, total - sec), total


def callout_times(n: int, total: float, dur: float = 1.8) -> list[tuple[float, float]]:
    """포인트 자막 n개를 장면 바뀌는 쯤(0.8초, 1/3, 2/3 지점)에 하나씩."""
    if n <= 0 or total <= 1.0:
        return []
    out = []
    for i in range(n):
        st = 0.8 + i * max(0.0, total - 2.6) / n
        out.append((round(st, 2), round(min(total - 0.2, st + dur), 2)))
    return out


def _callouts_ass(items: list[str], font: str, total: float) -> str:
    from app.production.subtitle_style import font_line_ratio

    k = min(WIDTH, HEIGHT) / 1080.0
    size = round(104 * k * font_line_ratio(font, True))
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {WIDTH}", f"PlayResY: {HEIGHT}", "ScaledBorderAndShadow: yes", "WrapStyle: 2", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        # 노란 굵은 글자 + 두꺼운 검정 테두리 (화면 중앙)
        f"Style: Pt,{font},{size},&H004DE1FF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{round(9 * k)},{round(3 * k)},5,60,60,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for text, (st, en) in zip(items, callout_times(len(items), total)):
        t = text.replace("{", "(").replace("}", ")")
        # 툭 튀어나오는 느낌: 120% → 100%
        head.append(f"Dialogue: 3,{_ass_time(st)},{_ass_time(en)},Pt,,0,0,0,,"
                    f"{{\\an5\\pos({WIDTH // 2},{int(HEIGHT * 0.45)})\\fad(60,160)\\fscx125\\fscy125\\t(0,160,\\fscx100\\fscy100)}}{t}")
    return "\n".join(head)


def _cta_ass(text: str, font: str, total: float, seconds: float, loop: bool = False) -> str:
    from app.production.subtitle_style import font_line_ratio

    k = min(WIDTH, HEIGHT) / 1080.0
    size = round(52 * k * font_line_ratio(font, True))
    start, end = cta_window(total, seconds, loop)
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {WIDTH}", f"PlayResY: {HEIGHT}", "ScaledBorderAndShadow: yes", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        # BorderStyle 3 = 글자 뒤 상자 (빨간 상자 + 흰 글자)
        f"Style: Cta,{font},{size},&H00FFFFFF,&H000000FF,&H002D2DE5,&H002D2DE5,-1,0,0,0,100,100,0,0,3,{round(14 * k)},0,5,90,90,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 2,{_ass_time(start)},{_ass_time(end)},Cta,,0,0,0,,{{\\fad(250,{200 if loop else 0})\\an5\\pos({WIDTH // 2},{int(HEIGHT * 0.66)})}}{text}",
    ]
    return "\n".join(head)


def subtitle_span(info: dict | None, total: float) -> tuple[float, float]:
    if info and info.get("speech_end"):
        s = max(0.0, float(info.get("speech_start", 0.0)))
        e = min(total, float(info["speech_end"]) + 0.15)
        if e - s >= 0.8:
            return s, e
    return min(0.3, total / 4), max(0.6, total - 0.4)


def build_filter(path: Path, video: dict, template: dict, total: float, info: dict | None, tmp: Path) -> tuple[str, dict]:
    """[vc] 에 띠·자막·대제목·CTA 를 얹는 필터 문자열과 사용 내역."""
    from app.production import merge_compose as mc
    from app.production.scene_subtitles import project_measurer, smart_split, timed
    from app.production.subtitle_style import ass_filter, ass_header, ass_text

    used = {"subtitles": 0, "title": False, "cta": False, "callouts": 0, "loop": bool(template.get("loop"))}
    chain: list[str] = []
    settings = mc.read_settings(path)
    measure, params, style = project_measurer(path)

    text = " ".join(str(x).strip() for x in video.get("spoken_lines") or [] if str(x).strip())
    cues: list[dict] = []
    if template.get("subtitles") and (info or {}).get("cues"):
        # 복제형: 컷마다 그 컷 음성이 나오는 구간에 그 컷 대사
        for cue in info["cues"]:
            cues += timed(smart_split(str(cue.get("text", "")), measure, params), float(cue["start"]), min(total, float(cue["end"])))
    elif template.get("subtitles") and text:
        start, end = subtitle_span(info, total)
        cues = timed(smart_split(text, measure, params), start, end)
    if cues:
        if template.get("bottom_band"):
            s2 = json.loads(json.dumps(settings))
            s2["bottom_band"]["enabled"] = True
            box = mc.bottom_band_box(s2, path, WIDTH, HEIGHT)
            if box:
                y, h = box
                b = s2["bottom_band"]
                chain.append(f"drawbox=x=0:y={int(y)}:w=iw:h={int(h)}:color={mc._ff_color(b['color'], b['opacity'])}:t=fill")
        ass = ass_header(style, WIDTH, HEIGHT, name="Sub")
        for c in cues:
            ass.append(f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(c['end'])},Sub,,0,0,0,,{ass_text(style, c['text'], WIDTH, HEIGHT, c['end'] - c['start'])}")
        (tmp / "sub.ass").write_text("\n".join(ass), encoding="utf-8")
        chain.append(ass_filter("sub.ass", tmp))
        used["subtitles"] = len(cues)

    lines = _title_lines(video.get("thumbnail_text") or video.get("title") or "")
    if template.get("title") and lines:
        s3 = json.loads(json.dumps(settings))
        t = s3["title"]
        t["enabled"] = True
        t["mode"] = "first" if template.get("title_mode") == "first" else "all"
        t["seconds"] = float(template.get("title_seconds") or 3.0)
        if template.get("loop") and t["mode"] == "all":
            t["fade"] = False  # 루프 이음새에서 대제목이 깜빡이지 않게
        base = t["lines"] + [{"text": "", "color": "#ffffff", "size": 92}] * 2
        t["lines"] = [dict(base[i], text=(lines[i] if i < len(lines) else "")) for i in range(2)]
        s3["top_band"]["enabled"] = bool(template.get("top_band"))
        title = mc.title_ass(s3, path, WIDTH, HEIGHT, total)
        if title:
            (tmp / "title.ass").write_text(title, encoding="utf-8")
            chain.append(mc.top_overlay_filter(s3, path, WIDTH, HEIGHT, total, "title.ass", tmp))
            used["title"] = True

    font = style.get("font") or "Malgun Gothic"
    points = [_EMOJI_RE.sub("", str(x)).strip() for x in video.get("callouts") or []]
    points = [x for x in points if x][:3]
    if template.get("callouts") and points:
        (tmp / "points.ass").write_text(_callouts_ass(points, font, total), encoding="utf-8")
        chain.append(ass_filter("points.ass", tmp))
        used["callouts"] = len(points)

    cta = _EMOJI_RE.sub("", (video.get("cta") or template.get("cta_text") or "")).strip()
    if template.get("cta") and cta:
        (tmp / "cta.ass").write_text(_cta_ass(cta.replace("{", "(").replace("}", ")"), font, total, float(template.get("cta_seconds") or 3.0),
                                              bool(template.get("loop"))), encoding="utf-8")
        chain.append(ass_filter("cta.ass", tmp))
        used["cta"] = True
    return ",".join(p for p in chain if p), used


def final_name(video: dict) -> str:
    slug = folder_slug(video.get("thumbnail_text") or video.get("title") or "") or "short"
    return f"{int(video['index']):03d}_{slug}.mp4"


def render_video(path: Path, video: dict, parts: list[Path], template: dict, info: dict | None) -> dict:
    final_dir = path / "final"
    final_dir.mkdir(parents=True, exist_ok=True)
    idx = int(video["index"])
    tmp = final_dir / f"_tmp_{idx:03d}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        args = ["ffmpeg", "-y"]
        filt: list[str] = []
        total = 0.0
        n_in = 0
        labels = []
        for i, p in enumerate(parts):
            dur, has_a = probe(p)
            total += dur
            args += ["-i", str(p.resolve())]
            v_in = n_in
            n_in += 1
            if has_a:
                a_in = v_in
            else:
                args += ["-f", "lavfi", "-t", f"{max(dur, 0.1):.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
                a_in = n_in
                n_in += 1
            filt.append(
                f"[{v_in}:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
                f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,fps=30,setsar=1,format=yuv420p[v{i}]"
            )
            filt.append(f"[{a_in}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
            labels.append(f"[v{i}][a{i}]")
        filt.append("".join(labels) + f"concat=n={len(parts)}:v=1:a=1[vc0][ac0]")
        if template.get("loop") and total > 2.0:
            # 무한 루프: 마지막 0.35초 동안 첫 화면이 서서히 겹쳐져 처음으로 이어지는 느낌. 소리는 페이드 없이 딱 끊되 '틱' 소리만 막음
            frames = int(total * 30) + 2
            fade_st = max(0.0, total - LOOP_BLEND)
            filt.append("[vc0]split=2[vm][vf]")
            filt.append(f"[vf]trim=end_frame=1,setpts=PTS-STARTPTS,loop=loop={frames}:size=1:start=0,setpts=N/30/TB,"
                        f"format=yuva420p,fade=t=in:st={fade_st:.3f}:d={LOOP_BLEND}:alpha=1[vfirst]")
            filt.append("[vm][vfirst]overlay=eof_action=pass:shortest=1,format=yuv420p[vc]")
            filt.append(f"[ac0]afade=t=in:d=0.02,afade=t=out:st={max(0.0, total - 0.04):.3f}:d=0.04[ac]")
        else:
            filt.append("[vc0]null[vc]")
            filt.append("[ac0]anull[ac]")
        overlay, used = build_filter(path, video, template, total, info, tmp)
        filt.append(f"[vc]{overlay}[vout]" if overlay else "[vc]null[vout]")
        out_name = final_name(video)
        out_tmp = tmp / "out.mp4"
        args += ["-filter_complex", ";".join(filt), "-map", "[vout]", "-map", "[ac]",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out_tmp.resolve())]
        res = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp))
        if res.returncode != 0 or not out_tmp.exists():
            raise RuntimeError(f"ffmpeg 마감 실패: {res.stderr[-700:]}")
        for old in final_dir.glob(f"{idx:03d}_*.mp4"):
            old.unlink(missing_ok=True)
        dest = final_dir / out_name
        shutil.move(str(out_tmp), str(dest))
        return {"file": f"final/{out_name}", "duration": round(total, 2), **used}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


_PLACEHOLDER_RE = re.compile(r"\[(?:틱톡|인스타|인스타그램|페이스북)?_?링크안내\]|\[CTA_문구\]")


def _tags(video: dict) -> list[str]:
    out = []
    for t in video.get("seo_tags") or []:
        t = "#" + str(t).strip().lstrip("#").replace(" ", "")
        if len(t) > 1 and t not in out:
            out.append(t)
    return out


def upload_posts(state: dict, video: dict) -> list[dict]:
    """SNS별 업로드 문구 — 칸마다 따로 복사할 수 있게 (유튜브 쇼츠 · 인스타 릴스 · 페이스북 릴스 · 틱톡).

    링크: 유튜브·페이스북은 글 안 링크가 눌림 → 파트너스 링크를 넣음. 인스타·틱톡은 글 속 링크가 안 눌림 → '프로필 링크' 안내."""
    prod = state.get("product") or {}
    link = prod.get("partners_url") or prod.get("coupang_url") or "[쿠팡 파트너스 링크]"
    tags = _tags(video)
    title = (video.get("title") or video.get("thumbnail_text") or "").replace(" / ", " ").replace("/", " ").strip()
    cta = (video.get("cta") or "궁금하면 아래에서 확인해보세요").strip()
    desc = (video.get("youtube_description") or "").strip()
    profile_cta = "👉 제품 링크는 프로필 링크에 있어요"

    def clean(text: str, repl: str) -> str:
        return _PLACEHOLDER_RE.sub(repl, (text or "").strip()).strip()

    ig = clean(video.get("instagram") or desc, profile_cta)
    tt = clean(video.get("tiktok") or video.get("instagram") or desc, profile_cta)
    fb_body = clean(video.get("instagram") or desc, "").replace(profile_cta, "").strip()
    # 글 안에 이미 해시태그가 있으면 따로 붙이지 않음
    tag_line = " ".join(tags)
    with_tags = lambda text, n: text if "#" in text else (text + "\n\n" + " ".join(tags[:n])).strip()  # noqa: E731
    return [
        {"id": "youtube", "name": "유튜브 쇼츠", "color": "#ff0000", "fields": [
            {"label": "제목", "value": (title + " #shorts")[:100], "hint": "100자 이내 · #shorts 포함"},
            {"label": "설명", "value": f"{desc}\n\n👉 제품 보러가기: {link}\n{PARTNERS_NOTICE}\n\n{tag_line}".strip()},
            {"label": "태그 (태그 칸에 붙여넣기)", "value": ", ".join(t.lstrip("#") for t in tags)},
            {"label": "고정 댓글", "value": f"{cta} 👉 {link}\n{PARTNERS_NOTICE}"},
        ], "checks": ["'변경되거나 합성된 콘텐츠' → 예 (AI로 만든 사실적인 영상)", "'유료 프로모션 포함' 체크", "설명란·고정 댓글에 파트너스 문구 + 링크"]},
        {"id": "instagram", "name": "인스타그램 릴스", "color": "#d62976", "fields": [
            {"label": "캡션", "value": with_tags(f"{ig}\n\n{PARTNERS_NOTICE}" if PARTNERS_NOTICE not in ig else ig, 10),
             "hint": "캡션 속 링크는 안 눌려요 → 프로필 링크(링크트리 등)에 파트너스 링크"},
            {"label": "프로필 링크", "value": link},
        ], "checks": ["'AI 정보' 라벨 켜기", "'유료 파트너십' 표시 (또는 캡션 첫 줄에 광고 표기)", "같은 상품은 하루 1편"]},
        {"id": "facebook", "name": "페이스북 릴스", "color": "#1877f2", "fields": [
            {"label": "설명", "value": with_tags(f"{fb_body}\n\n👉 {cta}: {link}\n{PARTNERS_NOTICE}", 5), "hint": "페이스북은 글 속 링크가 눌려요"},
        ], "checks": ["'AI 정보' 라벨 켜기", "광고·협찬 표시 (파트너스 문구 포함)"]},
        {"id": "tiktok", "name": "틱톡", "color": "#111111", "fields": [
            {"label": "캡션", "value": with_tags(f"{tt}\n\n{PARTNERS_NOTICE}" if PARTNERS_NOTICE not in tt else tt, 5),
             "hint": "캡션 속 링크는 안 눌려요 → 프로필 링크에 파트너스 링크"},
            {"label": "프로필 링크", "value": link},
        ], "checks": ["'AI 생성 콘텐츠' 라벨 켜기", "'콘텐츠 공개 → 브랜드 콘텐츠(유료 파트너십)' 켜기"]},
    ]


def upload_kit_text(state: dict, video: dict, file_name: str = "") -> str:
    prod = state.get("product") or {}
    link = prod.get("partners_url") or prod.get("coupang_url") or "[쿠팡 파트너스 링크]"
    tags = " ".join(video.get("seo_tags") or [])
    desc = (video.get("youtube_description") or "").strip()
    lines = [
        f"[{int(video['index']):03d}] {video.get('title', '')}  ({video.get('format', '')})",
        f"파일: {file_name}" if file_name else "",
        "",
        f"■ 썸네일 문구: {video.get('thumbnail_text', '')}",
        f"■ 제목: {video.get('title', '')}",
        "",
        "■ 유튜브 설명",
        desc,
        "",
        f"👉 제품 보러가기: {link}",
        PARTNERS_NOTICE,
        "",
        "■ 고정 댓글 (영상 속 CTA 대신 여기서 구매 안내)",
        f"{(video.get('cta') or '궁금하면 아래에서 확인해보세요').strip()} 👉 {link}",
        PARTNERS_NOTICE,
        "",
        f"■ SEO 태그: {tags}",
        "",
        "■ 틱톡",
        (video.get("tiktok") or "").strip(),
        PARTNERS_NOTICE,
        "",
        "■ 인스타그램",
        (video.get("instagram") or "").strip(),
        PARTNERS_NOTICE,
        "",
        "■ 업로드 체크리스트",
        "□ 유튜브: '변경되거나 합성된 콘텐츠' → 예 (AI로 만든 사실적인 영상)",
        "□ 유튜브: '유료 프로모션 포함' 체크",
        "□ 설명란·고정 댓글에 파트너스 문구 + 링크",
        "□ 인스타·틱톡: AI 생성 라벨 (AI 정보 표시) 켜기",
        "□ 같은 상품 영상은 하루 1편씩, 제목·썸네일 문구는 편마다 다르게",
    ]
    return "\n".join(x for x in lines if x is not None) + "\n"


def write_upload_csv(path: Path) -> Path:
    state = read_state(path)
    plan = read_plan(path) or {"videos": []}
    out = path / "final" / "업로드목록.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["번호", "포맷", "파일", "썸네일문구", "제목", "유튜브설명", "태그", "틱톡", "인스타", "링크", "파트너스문구", "상태"])
        prod = state.get("product") or {}
        link = prod.get("partners_url") or prod.get("coupang_url") or ""
        for v in plan.get("videos", []):
            r = state["results"].get(str(v["index"])) or {}
            if r.get("status") != "done":
                continue
            w.writerow([
                f"{int(v['index']):03d}", v.get("format", ""), Path(r.get("file", "")).name, v.get("thumbnail_text", ""),
                v.get("title", ""), v.get("youtube_description", ""), " ".join(v.get("seo_tags") or []),
                v.get("tiktok", ""), v.get("instagram", ""), link, PARTNERS_NOTICE, "마감 완료",
            ])
    return out


def _finish_one(path: Path, index: int, settings, transcription_client_factory) -> None:
    cid = path.name
    try:
        def running(st: dict) -> None:
            st["results"].setdefault(str(index), {})["status"] = "running"

        update_state(path, running)
        state = read_state(path)
        plan = read_plan(path) or {"videos": []}
        video = next((v for v in plan.get("videos", []) if int(v["index"]) == index), None)
        if video is None:
            video = {"index": index, "format": "", "title": "", "thumbnail_text": "", "spoken_lines": [], "cta": ""}
        groups, _ = group_clips(path)
        parts = groups.get(index) or []
        if not parts:
            raise RuntimeError("inbox 에 이 번호의 클립이 없어요")
        prev = (state["results"].get(str(index)) or {}).get("check")
        # 대제목은 마무리 때 편마다 고름 (✓ 완성 누를 때 '대제목 합치기' 체크) — 기본은 안 넣음
        title_on = bool((state["results"].get(str(index)) or {}).get("title_choice", False))
        template = {**state["template"], "title": title_on}
        info = prev if prev and prev.get("parts_sig") == parts_sig(parts) else None
        if info is None and template.get("stt_timing") and template.get("subtitles") and video.get("spoken_lines"):
            info = check_video(path, index, parts, settings, transcription_client_factory)
        result = render_video(path, video, parts, template, info)
        kit_name = f"{index:03d}_업로드킷.txt"
        (path / "final" / kit_name).write_text(upload_kit_text(state, video, Path(result["file"]).name), encoding="utf-8")

        def done(st: dict) -> None:
            r = st["results"].setdefault(str(index), {})
            r.update(result)
            r.update({"status": "done", "kit": f"final/{kit_name}", "finished_at": now_iso(), "parts_sig": parts_sig(parts), "error": ""})
            r.pop("stale", None)
            if info:
                r["check"] = info
                r["checks"] = info.get("checks", [])

        update_state(path, done)
        write_upload_csv(path)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)[-800:]

        def failed(st: dict) -> None:
            r = st["results"].setdefault(str(index), {})
            r.update({"status": "error", "error": msg})

        update_state(path, failed)
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE.discard((cid, index))


def queue_finish(path: Path, indexes: list[int], settings, transcription_client_factory=None) -> list[int]:
    cid = path.name
    queued: list[int] = []
    for idx in indexes:
        with _ACTIVE_LOCK:
            if (cid, idx) in _ACTIVE:
                continue
            _ACTIVE.add((cid, idx))

        def fn(st: dict, idx=idx) -> None:
            r = st["results"].setdefault(str(idx), {})
            r.update({"status": "queued", "error": ""})

        update_state(path, fn)
        _EXECUTOR.submit(_finish_one, path, idx, settings, transcription_client_factory)
        queued.append(idx)
    return queued


def default_finish_targets(path: Path) -> list[int]:
    """✓ 고른 영상 중 클립이 있는 것 (이미 마감됐고 클립이 그대로면 건너뜀)."""
    data = list_videos(path)
    out = []
    for v in data["videos"]:
        if v["review"].get("status") != "ok" or not v["parts"]:
            continue
        r = v["result"]
        if r.get("status") == "done" and not r.get("stale"):
            continue
        out.append(v["index"])
    return out
