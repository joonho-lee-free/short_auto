import subprocess
from pathlib import Path

from app.production import merge_compose as mc
from app.production import structured_scenes as ss


def _clip(p: Path, color: str, secs: float) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=180x320:d={secs}:r=24",
                    "-f", "lavfi", "-i", f"sine=frequency=300:duration={secs}", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(p)], check=True)
    return p


def _dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def test_normalize_and_names():
    s = mc.normalize_settings({"transition": {"type": "auto", "seconds": 9}})
    assert s["transition"] == {"type": "auto", "seconds": 1.0}
    assert mc.transition_names(s, 3) == ["fade", "zoomin", "slideleft"]
    assert mc.transition_names(mc.normalize_settings({}), 3) == []
    assert mc.normalize_settings({"transition": {"type": "bogus"}})["transition"]["type"] == "none"
    assert mc.transition_sig(mc.normalize_settings({})) == ""


def test_join_with_and_without_transition(tmp_path: Path):
    clips = [_clip(tmp_path / f"{i}.mp4", c, 2.0) for i, c in enumerate(("red", "green", "blue"))]
    secs = [_dur(c) for c in clips]
    out = tmp_path / "plain.mp4"
    assert ss._join_clips(clips, secs, out, mc.normalize_settings({})) == 0
    assert abs(_dur(out) - sum(secs)) < 0.2
    for kind in ("fade", "dissolve", "flash", "whip", "slide_up", "circle", "zoom", "auto"):
        out = tmp_path / f"{kind}.mp4"
        d = ss._join_clips(clips, secs, out, mc.normalize_settings({"transition": {"type": kind, "seconds": 0.4}}))
        assert d == 0.4 or (kind == "zoom" and d == 0)  # 오래된 ffmpeg 엔 zoomin 이 없을 수 있음
        assert abs(_dur(out) - (sum(secs) - 2 * d)) < 0.25, kind
