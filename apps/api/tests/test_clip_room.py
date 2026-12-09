"""✂️ 컷 작업실: 원본 올리기 → 구간 저장 → 글자 지우기/되돌리기 → 씬으로."""

import subprocess
from pathlib import Path
from types import SimpleNamespace

from app.production import clip_room as cr


def _video(p: Path, secs: int = 4) -> bytes:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=360x640:d={secs}:r=24", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={secs}", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True)
    return p.read_bytes()


def test_clip_room_flow(tmp_path: Path, monkeypatch):
    from app.production import text_erase
    from app.production.structured_scenes import _read_video_scenes, build_scene_preview

    proj = tmp_path / "p"
    proj.mkdir()
    src = cr.add_source(proj, _video(tmp_path / "s.mp4"))
    a = cr.save_cut(proj, src, 0.5, 2.0)
    b = cr.save_cut(proj, src, 2.0, 3.5)
    assert [f.name for f in cr.clips(proj)] == ["컷01.mp4", "컷02.mp4"] and a.name == "컷01.mp4" and b.exists()

    real_run = subprocess.run

    def fake_run(cmd, **kw):
        if cmd[1:3] == ["generate", "create"]:
            return SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/e.mp4"}', stderr="")
        return real_run(cmd, **kw)

    monkeypatch.setattr(text_erase.subprocess, "run", fake_run)
    monkeypatch.setattr("app.production.service._resolve_higgsfield_bin", lambda: "hf")
    import httpx

    monkeypatch.setattr(httpx, "get", lambda *x, **k: SimpleNamespace(status_code=200, content=_video(tmp_path / "e.mp4", 2)), raising=False)
    before = a.read_bytes()
    text_erase.erase_text_video(proj, a)
    st = cr.state(proj, "p")
    assert st["clips"][0]["erased"] and len(st["clips"]) == 2  # 백업(_orig)은 목록에 안 나옴
    text_erase.restore_text_video(a)
    assert a.read_bytes() == before

    assert cr.to_scene(proj, "컷01.mp4", None) == 1 and cr.to_scene(proj, "컷02.mp4", None) == 2
    assert cr.to_scene(proj, "컷02.mp4", 1) == 1
    scenes = _read_video_scenes(proj)
    assert [s["title"] for s in scenes] == ["컷01", "컷02"]
    assert (proj / "scenes" / "scene_02_video.mp4").exists()
    assert build_scene_preview(proj, 2).exists()
    cr.delete(proj, "컷01.mp4")
    assert [f.name for f in cr.clips(proj)] == ["컷02.mp4"]



def test_scene_pieces_merge_send(tmp_path: Path, monkeypatch):
    from app.production.structured_scenes import _write_video_scenes

    proj = tmp_path / "p"
    (proj / "scenes").mkdir(parents=True)
    _video(proj / "scenes" / "scene_01_guide.mp4")
    _write_video_scenes(proj, [{"scene_id": 1, "title": "a", "narration": "", "video_duration": 3, "target_duration": 3}])
    monkeypatch.setattr("app.production.text_erase.erase_text_video", lambda p, f: f.with_name(f"{f.stem}_orig.mp4").write_bytes(f.read_bytes()))
    assert cr.add_piece(proj, 1, 0.5, 1.5, erase=True) == "씬01-1.mp4"
    assert cr.add_piece(proj, 1, 2.0, 3.0, erase=False) == "씬01-2.mp4"
    st = cr.scene_state(proj, "p", 1)
    assert [x["name"] for x in st["pieces"]] == ["씬01-1.mp4", "씬01-2.mp4"] and st["pieces"][0]["erased"] and st["merged"] is None
    assert cr.merge_pieces(proj, 1, ["씬01-1.mp4", "씬01-2.mp4"]) == "씬01_합본.mp4"
    assert abs(cr.scene_state(proj, "p", 1)["merged"]["secs"] - 2.0) < 0.2
    assert cr.to_scene(proj, "씬01_합본.mp4", 1) == 1 and (proj / "scenes" / "scene_01_video.mp4").exists()
    assert cr.to_scene(proj, "씬01-2.mp4", 1) == 1  # 조각 하나만 바로 보내기
    assert cr.clips(proj) == []  # 조각·합본은 컷 작업실 목록에 안 섞임


def test_import_reference(tmp_path: Path):
    from app.production.structured_scenes import _read_video_scenes

    proj = tmp_path / "p"
    proj.mkdir()
    src = tmp_path / "ref.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=red:s=360x640:d=2:r=24", "-f", "lavfi", "-i", "color=blue:s=360x640:d=2:r=24",
                    "-f", "lavfi", "-i", "sine=d=4", "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-map", "2:a", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)

    def fake_dl(work, url, binary):
        work.mkdir(parents=True, exist_ok=True)
        (work / "guide_video.mp4").write_bytes(src.read_bytes())
        return work / "guide_video.mp4"

    assert cr.import_reference(proj, "https://x.com/v", None, downloader=fake_dl) == 2
    sc = _read_video_scenes(proj)
    assert [s["scene_id"] for s in sc] == [1, 2] and sc[0]["narration"] == ""
    assert (proj / "scenes" / "scene_02_guide.mp4").exists() and (proj / "scenes" / "scene_02_video.mp4").exists()
    assert cr.import_reference(proj, "https://x.com/v", None, append=True, downloader=fake_dl) == 2
    assert [s["scene_id"] for s in _read_video_scenes(proj)] == [1, 2, 3, 4]
    assert cr.import_reference(proj, "https://x.com/v", None, downloader=fake_dl) == 2  # 새로: 기존 씬 지움
    assert [s["scene_id"] for s in _read_video_scenes(proj)] == [1, 2] and not (proj / "scenes" / "scene_03_video.mp4").exists()
    assert [s.name for s in cr.sources(proj)][:1] == ["레퍼런스01.mp4"]
