"""🎞️ 03 PPT 모션그래픽 만들기: <프로젝트>/slides.json → final.mp4 (가로 1920×1080).

틀 = apps/remotion/src/PptMotion.tsx. 제작사례(공공 입찰 샘플)와 같은 방식: 실제 자료를 폰·화면 틀에, 나레이션(1.4배) + 배경음악 + 자막.
slides.json 장면의 media = [{"src": 영상·사진 경로(프로젝트 또는 short_auto 기준), "from": 시작초, "dur": 길이초}] — 영상은 잘라서 소리 없이.
사용: python -m app.production.ppt_motion <프로젝트 폴더>
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from app.core.media import probe_duration

ROOT = Path(__file__).resolve().parents[4]
REMOTION = ROOT / "apps" / "remotion"
FONTS = [("Pretendard", w, f"Pretendard-{n}.otf") for w, n in ((600, "SemiBold"), (700, "Bold"), (800, "ExtraBold"), (900, "Black"))]


def _ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def _src(proj: Path, p: str) -> Path:
    for base in (proj, ROOT):
        if (base / p).exists():
            return base / p
    raise FileNotFoundError(f"자료가 없어요: {p}")


def _media(proj: Path, build: Path, m: dict, wide: bool) -> Path:
    """영상은 from~dur 구간만 잘라 작게(소리 없음), 사진은 그대로."""
    src = _src(proj, m["src"])
    if src.suffix.lower() not in (".mp4", ".mov", ".webm"):
        return src
    key = hashlib.sha1(f"{src}|{m.get('from', 0)}|{m.get('dur', 6)}|{wide}".encode()).hexdigest()[:10]
    out = build / f"m_{key}.mp4"
    if not out.exists():
        scale = "1280:720" if wide else "540:960"
        _ff("-ss", str(m.get("from", 0)), "-t", str(m.get("dur", 6)), "-i", str(src), "-an",
            "-vf", f"scale={scale}:force_original_aspect_ratio=increase,crop={scale},fps=30", "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", str(out))
    return out


def make(proj: Path) -> Path:
    from app.core.settings import load_settings
    from app.production.structured_scenes import _TtsSession

    spec = json.loads((proj / "slides.json").read_text("utf-8"))
    build = proj / "_build"; build.mkdir(exist_ok=True)
    v = spec.get("voice", {}); voice, speed = v.get("voice", "ash"), float(v.get("speed", 1.4))
    ses = None; assets = []; t = 0.0; nar_in = []
    for i, s in enumerate(spec["slides"]):
        names = []
        for k, m in enumerate(s.get("media", [])):  # 실제 자료 → public 이름
            wide = s["type"] in ("media", "dual") and k == 0
            p = _media(proj, build, m, wide)
            name = f"s{i + 1:02d}_{k}{p.suffix}"; assets.append({"path": str(p), "name": name}); names.append(name)
        s["media"] = names
        if s.get("nar"):  # 나레이션 (같은 문장·목소리면 다시 안 만듦)
            key = hashlib.sha1(f"{s['nar']}|{voice}|{speed}".encode()).hexdigest()[:8]
            wav = proj / "tts" / f"{i + 1:02d}_{key}.wav"
            if not wav.exists():
                if ses is None:
                    ses = _TtsSession(load_settings(ROOT), None); ses.engine = v.get("engine", "openai")
                ses.synthesize(s["nar"], wav, voice=voice, speed=speed)
            d = probe_duration(wav); s["narSec"] = round(d, 2)
            s["sec"] = round(max(s.get("min", 3.5), d + (1.6 if s["type"] == "end" else 0.9)), 2)
            nar_in.append((wav, t + 0.35))
        t += s["sec"]
    props = {"compositionId": "PptMotion", "label": spec.get("label", ""), "slides": spec["slides"], "assets": assets,
             "fontsDir": str(ROOT / "fonts"), "fontFaces": [{"family": f, "weight": w, "file": n} for f, w, n in FONTS]}
    (build / "props.json").write_text(json.dumps(props, ensure_ascii=False), "utf-8")
    video = build / "video.mp4"
    if "--mix" not in sys.argv:  # --mix = 소리만 다시
        subprocess.run(["node", "render.mjs", f"--props={build / 'props.json'}", f"--output={video}"], cwd=REMOTION, check=True)
    shutil.rmtree(build / "_remotion_public", ignore_errors=True)
    # 소리: 나레이션 + 배경음악(제작사례처럼 처음부터 끝까지 깔림, 말할 땐 작게)
    ins, fc = [], []
    for k, (wav, at) in enumerate(nar_in):
        ins += ["-i", str(wav)]; ms = int(at * 1000); fc.append(f"[{k + 1}:a]adelay={ms}|{ms}[n{k}]")
    n = len(nar_in)
    fc.append("".join(f"[n{k}]" for k in range(n)) + f"amix=inputs={n}:normalize=0,apad=whole_dur={t:.2f},asplit[nar][key]")
    bgm = _src(proj, spec.get("bgm", "assets/bgm/selfmade_upbeat.mp3"))
    ins += ["-stream_loop", "-1", "-i", str(bgm)]
    fc.append(f"[{n + 1}:a]atrim=0:{t:.2f},volume={spec.get('bgm_volume', 0.22)},afade=t=in:d=1,afade=t=out:st={max(0, t - 2):.2f}:d=2[bg]")
    fc.append("[bg][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[duck]")
    fc.append("[nar][duck]amix=inputs=2:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[o]")
    final = proj / "final.mp4"
    _ff("-i", str(video), *ins, "-filter_complex", ";".join(fc), "-map", "0:v", "-map", "[o]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-ac", "2", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(final))
    return final


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(make(Path(sys.argv[1]).resolve()))
