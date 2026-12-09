"""🎞️ 가이드 영상 컷 단위 분석 — '구조 고정, 표현만 바꾸기'(복제형)의 뼈대.

1) 가이드 영상을 낮은 화질로 잠깐 받음 (yt-dlp)
2) 화면이 바뀌는 지점(컷)을 찾음 (ffmpeg scene 감지)
3) 컷마다 가운데 프레임 1장 + 그 시간의 받아쓰기 → 그림을 읽는 AI 가 컷별 화면·카메라·동작·말 역할·화면 자막(역할·위치)을 정리, 소리 크기도 기록
4) 원본·화면만·소리만·컷 조각·원본/번역 자막·화면 글자는 guide/reference 에 '참고용'으로 분리 저장 (reference.py)
   컷별 대표 장면은 guide/frames 에 (결과물에는 안 들어감 — 구도 참고 전용)

결과 analysis["cuts"] = [{"t0","t1","seconds","screen","camera","action","role","speech"}]
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable

MAX_CUTS = 8  # 컷이 많으면 크레딧이 많이 들어서 비슷한(짧은) 컷끼리 합침
MIN_CUT = 1.0  # 이보다 짧은 컷은 옆 컷과 합침
MAX_LENGTH = 60.0  # 가이드가 길면 앞 60초까지만
SCENE_THRESHOLD = 0.32
ROLES = ("훅", "문제", "해결", "시연", "혜택", "비교", "CTA", "기타")

Runner = Callable[[list[str]], tuple[int, str, str]]


def default_runner(cmd: list[str]) -> tuple[int, str, str]:
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    return res.returncode, res.stdout, res.stderr


def download_video(work: Path, url: str, binary: str, runner: Runner = default_runner) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    out_tpl = str(work / "guide_video.%(ext)s")
    code, out, err = runner([binary or "yt-dlp", "-f", "b[height<=720]/bv*[height<=720]+ba/b", "--merge-output-format", "mp4",
                             "--no-playlist", "--no-warnings", "-o", out_tpl, url])
    files = sorted(p for p in work.glob("guide_video.*") if p.suffix.lower() in (".mp4", ".webm", ".mkv", ".mov"))
    if code != 0 or not files:
        raise RuntimeError((err or out or "영상 받기 실패").strip()[-300:])
    return files[0]


def probe_duration(video: Path) -> float:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def detect_cut_times(video: Path, threshold: float = SCENE_THRESHOLD) -> list[float]:
    """화면이 확 바뀌는 시각 목록 (초)."""
    res = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    return [float(m) for m in re.findall(r"pts_time:([0-9.]+)", res.stderr)]


def make_segments(cut_times: list[float], duration: float, max_cuts: int = MAX_CUTS, min_cut: float = MIN_CUT) -> list[tuple[float, float]]:
    """컷 시각 → [(시작, 끝)] 구간. 너무 짧은 컷은 합치고, 많으면 가장 짧은 이웃끼리 합쳐서 max_cuts 개로."""
    duration = min(duration, MAX_LENGTH)
    if duration <= 0:
        return []
    pts = [0.0] + sorted(t for t in cut_times if 0.0 < t < duration - 0.3) + [duration]
    segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1) if pts[i + 1] - pts[i] > 0.05]
    if len(segs) == 1 and duration > 10:
        # 컷 전환 없이 한 번에 찍은 영상: 4~5초 단위로 나눠 '구간'으로 따라감
        n = max(2, min(max_cuts, round(duration / 4.5)))
        step = duration / n
        segs = [(round(i * step, 2), round((i + 1) * step, 2)) for i in range(n)]

    def merge_at(i: int) -> None:
        # i 번째 구간을 더 짧은 이웃과 합침
        if len(segs) <= 1:
            return
        if i == 0:
            j = 1
        elif i == len(segs) - 1:
            j = i - 1
        else:
            j = i - 1 if (segs[i - 1][1] - segs[i - 1][0]) <= (segs[i + 1][1] - segs[i + 1][0]) else i + 1
        a, b = min(i, j), max(i, j)
        segs[a: b + 1] = [(segs[a][0], segs[b][1])]

    changed = True
    while changed and len(segs) > 1:
        changed = False
        for i, (s, e) in enumerate(segs):
            if e - s < min_cut:
                merge_at(i)
                changed = True
                break
    while len(segs) > max_cuts:
        i = min(range(len(segs)), key=lambda k: segs[k][1] - segs[k][0])
        merge_at(i)
    return [(round(s, 2), round(e, 2)) for s, e in segs]


def extract_frames(video: Path, segs: list[tuple[float, float]], out_dir: Path, width: int = 384) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for i, (s, e) in enumerate(segs):
        t = s + (e - s) * 0.5
        f = out_dir / f"cut_{i + 1:02d}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={width}:-2", "-q:v", "4", str(f)], capture_output=True)
        if f.exists():
            frames.append(f)
        else:
            frames.append(Path(""))
    return frames


def mean_volume(video: Path, s: float, e: float) -> float | None:
    """그 구간 소리 평균 크기 (dB). 소리가 없으면 None."""
    res = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{s:.2f}", "-t", f"{max(0.1, e - s):.2f}", "-i", str(video),
                          "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"mean_volume:\s*(-?[0-9.]+) dB", res.stderr)
    return round(float(m.group(1)), 1) if m else None


def speech_in(transcript: dict | None, s: float, e: float) -> str:
    out = []
    for seg in (transcript or {}).get("segments") or []:
        try:
            a, b = float(seg["start"]), float(seg["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if b > s and a < e:
            out.append(str(seg.get("text", "")).strip())
    return " ".join(x for x in out if x)[:200]


CUT_PROMPT = """아래는 해외에서 크게 터진 쇼핑 쇼츠의 컷별 대표 화면(이미지 {n}장, 순서대로)과 그 시간의 말소리입니다.
우리는 이 영상의 '구조'를 그대로 따라 우리 상품({product}) 영상을 새로 찍을 겁니다. 컷마다 정리해 주세요.
- screen: 화면에 무엇이 어떻게 보이는지 (구도·제품 위치·손/사람이 보이는 정도·배경) — 한국어 한 문장
- camera: 카메라 (예: 탑다운, 손 클로즈업, 정면 와이드, 천천히 밀고 들어감, 고정) — 짧게
- action: 그 컷 동안 일어나는 동작 (예: 손으로 버튼 누름, 물을 부음, 비포→애프터) — 짧게
- role: 이 컷의 역할 하나 ({roles})
- speech: 그 컷에서 말하는 내용의 '역할 요약' (원문 문장 옮기지 말 것). 말이 없으면 "".
- onscreen_text: 화면에 크게 뜬 자막·강조 글자의 '역할 요약' (예: "핵심 기능 강조", "가격 강조"). 없으면 "".
- text_position: 그 글자 위치 (상단 / 중앙 / 하단 / 없음)
위 칸(screen~onscreen_text)에는 원문 문장을 옮기지 말고 역할만 적으세요. 브랜드·로고는 적지 마세요.

아래 칸은 '참고용 원문·번역'입니다 (사람이 원본 의도를 확인하는 용도, 결과물에 그대로 쓰지 않음):
- onscreen_original: 화면에 보이는 자막·강조 글자를 보이는 그대로 (여러 줄이면 " / "로). 없으면 "".
- onscreen_ko: onscreen_original 의 자연스러운 한국어 번역 (이미 한국어면 그대로). 없으면 "".
- speech_ko: 그 컷 말소리(컷 목록의 말소리 원문)의 자연스러운 한국어 번역 (이미 한국어면 그대로). 말이 없으면 "".
그리고 맨 위에:
- language: 원본 영상의 말·글자 언어 (예: "영어", "일본어", "한국어")
- segments_ko: [받아쓰기 줄] 각 줄의 한국어 번역 — 정확히 {m}개, 순서대로 (줄이 없으면 [])

[컷 목록]
{cuts}

[받아쓰기 줄]
{segments}

JSON 하나만: {{"language": "...", "segments_ko": ["..."], "cuts": [{{"screen": "...", "camera": "...", "action": "...", "role": "...", "speech": "...", "onscreen_text": "...", "text_position": "...", "onscreen_original": "...", "onscreen_ko": "...", "speech_ko": "..."}}] (정확히 {n}개, 순서대로)}}"""


class VisionClient:
    """OpenAI 이미지+글 분석 (Responses API). analyze_images(prompt, images[bytes]) -> dict"""

    def __init__(self, api_key: str, model: str):
        from openai import OpenAI

        if not api_key:
            raise ValueError("OpenAI API key is missing")
        self.client = OpenAI(api_key=api_key)
        self.model = model

    def analyze_images(self, prompt: str, images: list[bytes]) -> dict:
        content = [{"type": "input_text", "text": prompt}]
        for img in images:
            content.append({"type": "input_image", "image_url": "data:image/jpeg;base64," + base64.b64encode(img).decode()})
        res = self.client.responses.create(model=self.model, input=[{"role": "user", "content": content}],
                                           text={"format": {"type": "json_object"}})
        return json.loads(res.output_text)


def _clean_role(r: str) -> str:
    r = str(r or "").strip()
    for k in ROLES:
        if k.lower() in r.lower():
            return k
    return "기타" if r else ""


def cuts_from_timeline(analysis: dict, duration: float) -> list[dict]:
    """영상을 못 받았을 때: 글 분석의 timeline("0-3초") 으로 대략적인 컷을 만듦."""
    out = []
    for t in analysis.get("timeline") or []:
        if not isinstance(t, dict):
            continue
        m = re.search(r"(\d+(?:\.\d+)?)\s*[-~]\s*(\d+(?:\.\d+)?)", str(t.get("t", "")))
        if not m:
            continue
        s, e = float(m.group(1)), float(m.group(2))
        if e <= s:
            continue
        out.append({"t0": s, "t1": e, "seconds": round(e - s, 2), "screen": str(t.get("screen", "")), "camera": "", "action": "",
                    "role": "", "speech": str(t.get("speech", ""))})
    if len(out) > MAX_CUTS:
        segs = make_segments([c["t0"] for c in out[1:]], out[-1]["t1"])
        out = [{"t0": s, "t1": e, "seconds": round(e - s, 2), "screen": "", "camera": "", "action": "", "role": "", "speech": ""} for s, e in segs]
    return out


def analyze_cuts(path: Path, settings, transcript: dict | None, analysis: dict, vision_factory=None,
                 runner: Runner = default_runner) -> tuple[list[dict], float, str]:
    """(cuts, 길이, 안내) — 실패해도 예외 대신 timeline 대체값과 안내 문구를 돌려줌."""
    st_guide = json.loads((path / "guide" / "guide.json").read_text(encoding="utf-8")) if (path / "guide" / "guide.json").exists() else {}
    url = st_guide.get("url", "")
    work = path / "guide" / "_cut_tmp"
    note = ""
    try:
        video = download_video(work, url, getattr(settings, "yt_dlp_binary", "yt-dlp"), runner)
        duration = probe_duration(video)
        segs = make_segments(detect_cut_times(video), duration)
        if not segs:
            raise RuntimeError("영상 길이를 읽지 못했어요")
        frames = extract_frames(video, segs, work / "frames")
        cuts = [{"t0": s, "t1": e, "seconds": round(e - s, 2), "screen": "", "camera": "", "action": "", "role": "",
                 "speech": speech_in(transcript, s, e), "onscreen_text": "", "text_position": "",
                 "speech_original": speech_in(transcript, s, e), "speech_ko": "", "onscreen_original": "", "onscreen_ko": ""} for s, e in segs]
        # 📦 참고용 분리 저장: 원본 · 화면만 · 소리만 · 컷 조각 · 원본 자막 · 유튜브 자막(CC)
        from app.shopping import reference as rf

        try:
            media = rf.save_media(video, path, segs, transcript, url, getattr(settings, "yt_dlp_binary", "yt-dlp"), runner)
        except Exception as exc:  # noqa: BLE001 — 참고 파일이 안 돼도 컷 분석은 계속
            media = {"files": {}, "cuts": []}
            note = f"참고 파일 저장 실패: {str(exc)[:80]}"
        for c, clip in zip(cuts, media.get("cuts") or []):
            if clip:
                c["clip"] = clip
        segments_ko: list[str] | None = None
        language = str((transcript or {}).get("language") or "")
        # 🔊 소리 구성: 컷마다 말 있음/없음 + 소리 크기 (원본 소리는 남기지 않음)
        for c in cuts:
            c["sound"] = {"speech": bool(c["speech"]), "mean_db": mean_volume(video, c["t0"], c["t1"])}
        # 🖼️ 컷별 대표 장면은 '참고용'으로 남김 (원본 영상·소리는 아래에서 지움)
        keep = path / "guide" / "frames"
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        for i, (s, e) in enumerate(segs):
            f = keep / f"cut_{i + 1:02d}.jpg"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s + (e - s) * 0.5:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=720:-2", "-q:v", "3", str(f)], capture_output=True)
            if f.exists():
                cuts[i]["frame"] = f"guide/frames/{f.name}"
        if getattr(settings, "openai_api_key", ""):
            try:
                vc = (vision_factory or VisionClient)(settings.openai_api_key, settings.openai_analysis_model)
                listing = "\n".join(f"{i + 1}. {c['t0']:.1f}~{c['t1']:.1f}초 · 말소리: {c['speech'] or '(없음)'}" for i, c in enumerate(cuts))
                tsegs = ((transcript or {}).get("segments") or [])[:80]
                seg_listing = "\n".join(f"S{i + 1}. [{float(x.get('start', 0)):.1f}~{float(x.get('end', 0)):.1f}] {str(x.get('text', ''))[:200]}"
                                         for i, x in enumerate(tsegs)) or "(없음)"
                data = vc.analyze_images(CUT_PROMPT.format(n=len(cuts), m=len(tsegs), product=(analysis.get("product") or {}).get("name_ko", "상품"),
                                                           roles=" / ".join(ROLES), cuts=listing, segments=seg_listing),
                                         [f.read_bytes() for f in frames if f and f.exists()])
                if isinstance(data, dict):
                    if isinstance(data.get("segments_ko"), list):
                        segments_ko = [str(x or "")[:300] for x in data["segments_ko"]]
                    if not language and data.get("language"):
                        language = str(data["language"])[:20]
                got = [c for c in (data.get("cuts") or []) if isinstance(c, dict)] if isinstance(data, dict) else []
                for c, g in zip(cuts, got):
                    c.update({"screen": str(g.get("screen", ""))[:200], "camera": str(g.get("camera", ""))[:80],
                              "action": str(g.get("action", ""))[:120], "role": _clean_role(g.get("role")),
                              "speech": str(g.get("speech", ""))[:160],
                              "onscreen_text": str(g.get("onscreen_text", ""))[:120],
                              "text_position": str(g.get("text_position", ""))[:20],
                              "onscreen_original": str(g.get("onscreen_original", ""))[:200],
                              "onscreen_ko": str(g.get("onscreen_ko", ""))[:200],
                              "speech_ko": str(g.get("speech_ko", ""))[:300]})
                if len(got) < len(cuts):
                    note = (note + " · " if note else "") + f"컷 {len(cuts)}개 중 {len(got)}개만 화면 설명을 받았어요"
            except Exception as exc:  # noqa: BLE001
                note = (note + " · " if note else "") + f"컷 화면 설명 실패 (컷 시간은 그대로 사용): {str(exc)[:100]}"
        try:
            info = rf.save_translations(path, media, cuts, transcript, segments_ko, language)
            if rf.is_korean(language):
                for c in cuts:  # 원본이 한국어면 번역 = 원문
                    c["speech_ko"] = c.get("speech_ko") or c.get("speech_original", "")
                    c["onscreen_ko"] = c.get("onscreen_ko") or c.get("onscreen_original", "")
            for c in cuts:
                c["has_text"] = bool(c.get("onscreen_original") or c.get("onscreen_text"))
            if not info["files"].get("original"):
                note = (note + " · " if note else "") + "참고용 원본 저장 실패"
        except Exception as exc:  # noqa: BLE001
            note = (note + " · " if note else "") + f"참고 파일 저장 일부 실패: {str(exc)[:80]}"
        return cuts, round(duration, 2), note
    except Exception as exc:  # noqa: BLE001
        cuts = cuts_from_timeline(analysis, 0)
        dur = cuts[-1]["t1"] if cuts else float(analysis.get("length_seconds") or 0)
        return cuts, dur, f"가이드 영상을 받지 못해 글 분석으로 컷을 잡았어요 ({str(exc)[:100]})"
    finally:
        shutil.rmtree(work, ignore_errors=True)  # 받은 임시 파일은 지움 (참고용 사본은 guide/reference 에)


def cuts_markdown(cuts: list[dict], length: float) -> str:
    if not cuts:
        return ""
    lines = ["", f"## 컷 구성 ({len(cuts)}컷 · {length:.0f}초) — 복제형 기획의 뼈대", "| 컷 | 시간 | 역할 | 화면 | 카메라·동작 | 말 | 화면 자막 |", "|---|---|---|---|---|---|---|"]
    for i, c in enumerate(cuts):
        lines.append(f"| {i + 1} | {c['t0']:.1f}~{c['t1']:.1f}초 | {c.get('role', '')} | {c.get('screen', '')} | "
                     f"{' · '.join(x for x in (c.get('camera'), c.get('action')) if x)} | {c.get('speech', '')} | "
                     f"{c.get('onscreen_text', '')}{' (' + c['text_position'] + ')' if c.get('text_position') else ''} |")
    if any(c.get("speech_original") or c.get("onscreen_original") for c in cuts):
        lines += ["", "## 원문 · 🇰🇷 번역 (참고용 — 결과물에 그대로 쓰지 않음)", "| 컷 | 말 원문 | 말 번역 | 화면 글자 원문 | 화면 글자 번역 |", "|---|---|---|---|---|"]
        for i, c in enumerate(cuts):
            lines.append(f"| {i + 1} | {c.get('speech_original', '')} | {c.get('speech_ko', '')} | {c.get('onscreen_original', '')} | {c.get('onscreen_ko', '')} |")
    return "\n".join(lines) + "\n"
