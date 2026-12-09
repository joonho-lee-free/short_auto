import subprocess
from pathlib import Path

from app.production import merge_compose as mc


def _settings(**blink):
    return mc.normalize_settings({"title": {"enabled": True, "lines": [{"text": "전 재산이 든 가방을"}, {"text": "불길에 던질 수 밖에"}],
                                            "mode": "all", "fade": True, "blink": {"enabled": True, **blink}}})


def _dialogues(ass: str) -> list[str]:
    return [l for l in ass.splitlines() if l.startswith("Dialogue:")]


def test_blink_defaults_off_and_normalized():
    s = mc.normalize_settings({})
    assert s["title"]["blink"]["enabled"] is False
    s = mc.normalize_settings({"title": {"blink": {"enabled": True, "style": "x", "speed": "zz", "lines": 3, "seconds": 999}}})
    assert s["title"]["blink"] == {"enabled": True, "style": "onoff", "seconds": 60, "lines": "all", "speed": "normal", "color": "#ffe14d"}


def test_onoff_first_3s_then_steady(tmp_path: Path):
    ass = mc.title_ass(_settings(style="onoff", seconds=3, speed="normal", lines="2"), tmp_path, 1080, 1920, 10.0)
    d = _dialogues(ass)
    line1 = [x for x in d if "전 재산이" in x]
    line2 = [x for x in d if "불길에" in x]
    assert len(line1) == 1  # 1줄은 깜빡이지 않음
    assert len(line2) == 5 + 1  # 0.6초 간격으로 3초 = 켜짐 5번 + 그 뒤 그대로
    assert line2[-1].split(",")[1] == "0:00:03.00" and line2[-1].split(",")[2] == "0:00:10.00"


def test_pulse_and_color_single_event_with_transforms(tmp_path: Path):
    for style in ("pulse", "color"):
        ass = mc.title_ass(_settings(style=style, seconds=0), tmp_path, 1080, 1920, 4.0)
        d = _dialogues(ass)
        assert len(d) == 2 and all("\\t(" in x for x in d)


def test_blink_renders_with_ffmpeg(tmp_path: Path):
    ass = mc.title_ass(_settings(style="onoff", seconds=2), tmp_path, 360, 640, 3.0)
    (tmp_path / "t.ass").write_text(ass, encoding="utf-8")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=360x640:d=3:r=24", "-vf", "ass=t.ass",
                        "-frames:v", "30", "out.mp4"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
