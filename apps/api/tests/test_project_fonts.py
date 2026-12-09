import shutil
import subprocess
from pathlib import Path

import pytest

from app.production import subtitle_style as ss

needs_fonts = pytest.mark.skipif(ss.project_fonts_dir() is None, reason="프로젝트 fonts 폴더 필요")
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 필요")


@needs_fonts
def test_project_fonts_listed_with_korean():
    faces = {f["family"]: f for f in ss.project_font_faces()}
    for fam in ("Pretendard", "Pretendard ExtraBold", "Pretendard Black", "MaruBuri Bold", "Hi Melody"):
        assert fam in faces and faces[fam]["korean"], fam
    assert faces["Pretendard ExtraBold"]["weight"] == 800
    # 글자 폭 계산(줄 나누기)도 프로젝트 폰트를 씀
    assert "hi melody" in ss._font_index()


@needs_fonts
def test_ass_filter_uses_relative_fontsdir(tmp_path: Path):
    f = ss.ass_filter("sub.ass", tmp_path)
    assert f.startswith("ass=sub.ass:fontsdir=") and ":" not in f.split("fontsdir=")[1]


def _render(tmp: Path, font: str, vf_ass: str) -> bytes:
    style = ss.normalize_subtitle_style({"font": font, "size": 90})
    ass = ss.ass_header(style, 540, 960, name="Sub")
    ass.append(f"Dialogue: 0,0:00:00.00,0:00:05.00,Sub,,0,0,0,,{ss.ass_text(style, '가나다 한글 자막', 540, 960)}")
    (tmp / "sub.ass").write_text("\n".join(ass), encoding="utf-8")
    out = tmp / "o.png"
    r = subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=gray:s=540x960", "-vf", vf_ass, "-frames:v", "1", str(out)],
        capture_output=True, text=True, cwd=str(tmp),
    )
    assert r.returncode == 0, r.stderr[-400:]
    return out.read_bytes()


@needs_fonts
@needs_ffmpeg
def test_ffmpeg_draws_with_project_font(tmp_path: Path):
    with_dir = _render(tmp_path, "Hi Melody", ss.ass_filter("sub.ass", tmp_path))
    without = _render(tmp_path, "Hi Melody", "ass=sub.ass")  # 폰트 폴더 없이 → 다른 글꼴로 대체
    assert with_dir != without
    a = _render(tmp_path, "Pretendard Black", ss.ass_filter("sub.ass", tmp_path))
    b = _render(tmp_path, "MaruBuri Bold", ss.ass_filter("sub.ass", tmp_path))
    assert a != b


def test_letter_spacing_can_go_tighter():
    assert ss.normalize_subtitle_style({"letter_spacing": -400})["letter_spacing"] == -400
    assert ss.normalize_subtitle_style({"letter_spacing": -900})["letter_spacing"] == -500
