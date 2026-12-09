"""🔊 씬별 효과음 — '내 효과음 폴더'(outputs/_sfx)의 파일을 대사 속 단어에 붙여 씬 합치기 때 섞음.

씬 데이터: scene["sfx"] = [{id, file, char, text, occ, edge, offset, volume}]
  - char/text : 나레이션에서 고른 글자 위치·글자 (예: "딱")  occ = 같은 글자가 여러 번이면 몇 번째인지
  - edge      : "start"(그 단어가 시작될 때) | "end"(끝날 때)
  - offset    : 앞뒤 미세 조정 (초, -2~2)
  - volume    : 크기 % (0~200, 기본 70)
시각 = 성우 음성에서 그 글자가 나오는 순간 — 받아쓰기(단어별 시각)로 재고, 못 재면 글자 수 비율로 추정.
효과음이 '초'가 아니라 '단어'에 붙어 있어서 목소리·속도를 바꿔 음성을 다시 만들어도 따라감.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path

SFX_DIR_NAME = "_sfx"
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
MAX_PER_SCENE = 5
DEFAULT_VOLUME = 70
WORDS_SUFFIX = "voice_words.json"


# ── 효과음 폴더 ──────────────────────────────────────────────────────────────
def library_dir(outputs: Path) -> Path:
    d = outputs / SFX_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def _duration(path: Path) -> float:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def list_library(outputs: Path) -> list[dict]:
    """폴더 안 효과음 (하위 폴더도 — 이름은 '폴더/파일.mp3'). 길이는 캐시."""
    d = library_dir(outputs)
    cache_f = d / ".durations.json"
    try:
        cache = json.loads(cache_f.read_text(encoding="utf-8")) if cache_f.exists() else {}
    except ValueError:
        cache = {}
    out, changed = [], False
    for f in sorted(d.rglob("*"), key=lambda p: str(p.relative_to(d)).lower()):
        if not f.is_file() or f.suffix.lower() not in AUDIO_EXT or f.name.startswith("."):
            continue
        rel = f.relative_to(d).as_posix()
        key = f"{rel}|{f.stat().st_size}|{int(f.stat().st_mtime)}"
        if key not in cache:
            cache[key] = round(_duration(f), 2)
            changed = True
        out.append({"name": rel, "duration": cache[key]})
    if changed:
        try:
            cache_f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return out


def library_file(outputs: Path, name: str) -> Path:
    d = library_dir(outputs).resolve()
    f = (d / str(name or "")).resolve()
    if d not in f.parents or not f.is_file() or f.suffix.lower() not in AUDIO_EXT:
        raise ValueError(f"효과음 파일을 찾을 수 없어요: {name}")
    return f


def save_upload(outputs: Path, filename: str, data: bytes) -> str:
    name = Path(str(filename or "")).name
    stem, ext = Path(name).stem.strip() or "sfx", Path(name).suffix.lower()
    if ext not in AUDIO_EXT:
        raise ValueError("mp3 · wav · m4a · aac · ogg · flac 파일만 올릴 수 있어요")
    if len(data) < 200:
        raise ValueError("빈 파일이에요")
    stem = re.sub(r'[\\/:*?"<>|]+', "_", stem)[:60]
    d = library_dir(outputs)
    f = d / f"{stem}{ext}"
    n = 2
    while f.exists():
        f = d / f"{stem}_{n}{ext}"
        n += 1
    f.write_bytes(data)
    return f.name


# ── 씬 데이터 정리 ───────────────────────────────────────────────────────────
def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, x))


def normalize_items(raw, narration: str) -> list[dict]:
    items = []
    for it in (raw or [])[:MAX_PER_SCENE]:
        if not isinstance(it, dict):
            continue
        file = str(it.get("file") or "").strip()
        text = str(it.get("text") or "")
        if not file or not text.strip():
            continue
        char = int(_num(it.get("char"), 0, 100000, 0))
        occ = _occurrence(narration, text, char) if narration[char:char + len(text)] == text else int(_num(it.get("occ"), 0, 999, 0))
        items.append({
            "id": str(it.get("id") or uuid.uuid4().hex[:8])[:16],
            "file": file,
            "char": char,
            "text": text[:40],
            "occ": occ,
            "edge": "end" if it.get("edge") == "end" else "start",
            "offset": round(_num(it.get("offset"), -2.0, 2.0, 0.0), 2),
            "volume": int(_num(it.get("volume"), 0, 200, DEFAULT_VOLUME)),
        })
    return items


def _occurrence(text: str, sub: str, char: int) -> int:
    """text 안에서 char 위치의 sub 가 몇 번째 등장인지 (0부터)."""
    n, i = 0, text.find(sub)
    while i != -1 and i < char:
        n += 1
        i = text.find(sub, i + 1)
    return n


def locate(narration: str, item: dict) -> int | None:
    """대사가 고쳐졌어도 고른 글자를 다시 찾음: 같은 자리 → 같은 순번 → 첫 등장. 없으면 None."""
    text, char = item.get("text") or "", int(item.get("char") or 0)
    if not text:
        return None
    if narration[char:char + len(text)] == text:
        return char
    hits, i = [], narration.find(text)
    while i != -1:
        hits.append(i)
        i = narration.find(text, i + 1)
    if not hits:
        return None
    occ = int(item.get("occ") or 0)
    return hits[occ] if occ < len(hits) else hits[0]


# ── 단어 시각 ───────────────────────────────────────────────────────────────
_SKIP = re.compile(r"[\s\.,!?~·…\-—\"'“”‘’()\[\]{}:;]")


def _letters(text: str) -> tuple[str, list[int]]:
    """공백·문장부호를 뺀 글자들과, 각 글자의 원래 위치."""
    chars, pos = [], []
    for i, ch in enumerate(text):
        if not _SKIP.match(ch):
            chars.append(ch)
            pos.append(i)
    return "".join(chars), pos


def voice_key(voice: Path) -> str:
    st = voice.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def words_path(project_dir: Path, scene_id: int) -> Path:
    from app.production.service import SCENES_DIR_NAME

    return project_dir / SCENES_DIR_NAME / f"scene_{scene_id:02d}_{WORDS_SUFFIX}"


def cached_words(project_dir: Path, scene_id: int, voice: Path) -> list[dict] | None:
    f = words_path(project_dir, scene_id)
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except ValueError:
        return None
    if data and data.get("key") == voice_key(voice):
        return data.get("words") or []
    return None


def measure_words(project_dir: Path, scene_id: int, voice: Path, settings, transcription_client_factory=None) -> list[dict] | None:
    """성우 음성을 받아쓰기해서 단어별 시작·끝 시각 (음성 한 번에 한 번만, 캐시). 못 하면 None."""
    got = cached_words(project_dir, scene_id, voice)
    if got is not None:
        return got
    key = getattr(settings, "openai_api_key", "") if settings is not None else ""
    if not key:
        return None
    try:
        if transcription_client_factory is not None:
            raw = transcription_client_factory(key, "whisper-1").transcribe_words(voice)
        else:
            from openai import OpenAI

            with voice.open("rb") as fh:
                res = OpenAI(api_key=key).audio.transcriptions.create(model="whisper-1", file=fh, response_format="verbose_json",
                                                                       timestamp_granularities=["word"], language="ko")
            raw = res.model_dump() if hasattr(res, "model_dump") else dict(res)
        words = [{"word": str(w.get("word", "")), "start": float(w.get("start", 0)), "end": float(w.get("end", 0))}
                 for w in (raw.get("words") or []) if isinstance(w, dict) and str(w.get("word", "")).strip()]
    except Exception as exc:  # noqa: BLE001
        print(f"[SFX] 단어 시각 받아쓰기 실패 → 글자 수로 추정: {exc}")
        return None
    words_path(project_dir, scene_id).write_text(json.dumps({"key": voice_key(voice), "words": words}, ensure_ascii=False), encoding="utf-8")
    return words


def char_time(text: str, char_index: int, voice_dur: float, words: list[dict] | None, edge: str = "start") -> tuple[float, str]:
    """대사의 char_index 글자가 음성에서 나오는 시각. (시각, 'measured'|'estimated')"""
    letters, pos = _letters(text)
    if not letters:
        return 0.0, "estimated"
    # 고른 글자 → '공백 뺀 글자' 순번
    li = next((k for k, p in enumerate(pos) if p >= char_index), len(pos) - 1)
    if words:
        wl, owner = [], []  # 받아쓴 글자들과 그 글자가 속한 단어 번호
        for wi, w in enumerate(words):
            s, _ = _letters(w["word"])
            wl.extend(s)
            owner.extend([wi] * len(s))
        if wl:
            sm = difflib.SequenceMatcher(None, letters, "".join(wl), autojunk=False)
            mapped = None
            for a, b, size in sm.get_matching_blocks():
                if a <= li < a + size:
                    mapped = b + (li - a)
                    break
            if mapped is None:  # 정확히 안 맞는 글자 → 가장 가까운 맞은 글자
                best = None
                for a, b, size in sm.get_matching_blocks():
                    if size == 0:
                        continue
                    for k in (a, a + size - 1):
                        d = abs(k - li)
                        if best is None or d < best[0]:
                            best = (d, b + (k - a))
                mapped = best[1] if best and best[0] <= 3 else None
            if mapped is not None:
                wi = owner[mapped]
                w = words[wi]
                first = owner.index(wi)
                n = owner.count(wi)
                span = max(0.0, w["end"] - w["start"])
                frac = (mapped - first + (1 if edge == "end" else 0)) / max(1, n)
                return round(w["start"] + span * frac, 3), "measured"
    frac = (li + (1 if edge == "end" else 0)) / len(letters)
    return round(voice_dur * frac, 3), "estimated"


def resolve(project_dir: Path, scene: dict, voice_dur: float | None = None, words: list[dict] | None = None,
            measure: bool = False, settings=None, transcription_client_factory=None) -> list[dict]:
    """씬 효과음마다 실제 시각: [{id, file, t, at, method, status, volume}]. status = ok | missing(단어 없음) | no_voice | no_file"""
    from app.production.structured_scenes import voice_path

    sid = int(scene.get("scene_id", 0))
    items = scene.get("sfx") or []
    if not items:
        return []
    narration = str(scene.get("narration") or "")
    vp = voice_path(project_dir, sid)
    has_voice = vp.exists()
    if has_voice and voice_dur is None:
        voice_dur = _duration(vp)
    if has_voice and words is None:
        words = measure_words(project_dir, sid, vp, settings, transcription_client_factory) if measure else cached_words(project_dir, sid, vp)
    out = []
    for it in items:
        row = {"id": it.get("id"), "file": it.get("file"), "volume": int(it.get("volume", DEFAULT_VOLUME)), "t": None, "at": None,
               "method": None, "status": "ok"}
        pos = locate(narration, it)
        if pos is None:
            row["status"] = "missing"
        elif not has_voice:
            row["status"] = "no_voice"
            row["at"] = pos
        else:
            idx = pos + (len(it.get("text") or "") - 1 if it.get("edge") == "end" else 0)
            t, method = char_time(narration, idx, voice_dur or 0.0, words, "end" if it.get("edge") == "end" else "start")
            row["at"] = pos
            row["t"] = round(max(0.0, t + float(it.get("offset") or 0.0)), 2)
            row["method"] = method
        out.append(row)
    return out


def sfx_sig(outputs: Path, resolved: list[dict]) -> str:
    """미리보기를 다시 합쳐야 하는지 판단용 — 효과음·시각·크기·파일이 바뀌면 달라짐."""
    parts = []
    for r in resolved:
        if r.get("status") != "ok" or r.get("t") is None:
            continue
        try:
            f = library_file(outputs, r["file"])
            fk = f"{f.stat().st_size}:{int(f.stat().st_mtime)}"
        except ValueError:
            fk = "x"
        parts.append(f"{r['file']}|{fk}|{r['t']:.2f}|{r['volume']}")
    if not parts:
        return ""
    return hashlib.md5("\n".join(parts).encode("utf-8")).hexdigest()[:12]


def mix_into(video_in: Path, video_out: Path, outputs: Path, resolved: list[dict], total: float) -> int:
    """합친 씬 mp4 에 효과음을 섞어 video_out 으로 (화면은 그대로 복사). 섞은 개수 반환 (0이면 파일 안 만듦)."""
    usable = []
    for r in resolved:
        if r.get("status") != "ok" or r.get("t") is None or float(r["t"]) >= total - 0.05:
            continue
        try:
            usable.append((library_file(outputs, r["file"]), float(r["t"]), int(r.get("volume", DEFAULT_VOLUME))))
        except ValueError:
            continue
    if not usable:
        return 0
    args = ["ffmpeg", "-y", "-v", "error", "-i", str(video_in)]
    for f, _, _ in usable:
        args += ["-i", str(f)]
    chains, labels = [], []
    for i, (_, t, vol) in enumerate(usable, start=1):
        ms = int(round(t * 1000))
        chains.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,volume={vol / 100:.2f},adelay={ms}|{ms}[s{i}]")
        labels.append(f"[s{i}]")
    base = "[0:a]aresample=44100,aformat=channel_layouts=stereo[b]"

    def run(normalize: bool) -> bool:
        if normalize:
            mix = f"[b]{''.join(labels)}amix=inputs={len(usable) + 1}:duration=first:dropout_transition=0:normalize=0[a]"
        else:  # 오래된 FFmpeg: normalize 옵션 없음 → 나눠진 만큼 다시 키움
            mix = f"[b]{''.join(labels)}amix=inputs={len(usable) + 1}:duration=first:dropout_transition=0,volume={len(usable) + 1}[a]"
        fc = ";".join([base, *chains, mix])
        res = subprocess.run([*args, "-filter_complex", fc, "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                              "-t", f"{total:.3f}", str(video_out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            print(f"[SFX] 섞기 실패: {res.stderr[-300:]}")
        return res.returncode == 0 and video_out.exists()

    if run(True) or run(False):
        return len(usable)
    return 0


def apply_to_clip(project_dir: Path, outputs: Path, scene: dict, clip: Path, total: float, settings=None) -> tuple[int, str]:
    """씬 미리보기(clip)에 효과음을 섞어 덮어씀. (섞은 개수, sig)"""
    resolved = resolve(project_dir, scene, measure=True, settings=settings)
    sig = sfx_sig(outputs, resolved)
    if not sig:
        return 0, ""
    tmp = clip.with_name(clip.stem + "_sfx_tmp.mp4")
    n = mix_into(clip, tmp, outputs, resolved, total)
    if n:
        shutil.move(str(tmp), str(clip))
        return n, sig
    tmp.unlink(missing_ok=True)
    return 0, ""
