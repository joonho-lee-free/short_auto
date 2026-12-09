"""📦 가이드 참고용 분리 저장 + 번역 + 🧽 글자 지우기."""

import json
import subprocess
from pathlib import Path

from app.shopping import reference as rf


def _video(p: Path, secs: float = 4.0) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=360x640:d={secs}:r=24", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                   check=True, capture_output=True)
    return p


def test_save_media_and_translations(tmp_path: Path):
    camp = tmp_path / "camp"
    (camp / "guide").mkdir(parents=True)
    v = _video(tmp_path / "g.mp4")
    tr = {"language": "english", "segments": [{"start": 0.2, "end": 1.5, "text": "This changed my morning"},
                                              {"start": 2.0, "end": 3.5, "text": "Only 3 seconds"}]}
    calls = []

    def runner(cmd):  # 유튜브 자막(CC) 받기 흉내
        calls.append(cmd)
        out = Path(cmd[cmd.index("-o") + 1])
        out.with_name("cc.en.srt").write_text("1\n00:00:00,200 --> 00:00:01,500\nThis changed my morning\n", encoding="utf-8")
        return 0, "", ""

    media = rf.save_media(v, camp, [(0.0, 2.0), (2.0, 4.0)], tr, "https://youtu.be/x", "yt-dlp", runner)
    ref = camp / "guide" / "reference"
    for name in ("original.mp4", "video_only.mp4", "audio.m4a", "subtitles_original.srt", "cuts/cut_01.mp4", "cuts/cut_02.mp4", "cc.en.srt"):
        assert (ref / name).exists(), name
    assert media["cuts"] == ["guide/reference/cuts/cut_01.mp4", "guide/reference/cuts/cut_02.mp4"]
    assert "--skip-download" in calls[0] and media["files"]["cc"] == ["guide/reference/cc.en.srt"]
    # 화면만 = 소리 없음, 소리만 = 영상 없음
    probe = lambda f, s: subprocess.run(["ffprobe", "-v", "error", "-select_streams", s, "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(f)],
                                        capture_output=True, text=True).stdout.strip()
    assert probe(ref / "video_only.mp4", "a") == "" and probe(ref / "audio.m4a", "v") == ""

    cuts = [{"t0": 0.0, "t1": 2.0, "onscreen_original": "3 SECONDS!", "onscreen_ko": "단 3초!", "text_position": "상단"},
            {"t0": 2.0, "t1": 4.0, "onscreen_original": "", "onscreen_ko": ""}]
    info = rf.save_translations(camp, media, cuts, tr, ["이게 제 아침을 바꿨어요", "단 3초면 돼요"], "english")
    ko = (ref / "subtitles_ko.srt").read_text(encoding="utf-8")
    assert "00:00:00,200 --> 00:00:01,500\n이게 제 아침을 바꿨어요" in ko and "단 3초면 돼요" in ko
    on = json.loads((ref / "onscreen_text.json").read_text(encoding="utf-8"))
    assert on[0] == {"cut": 1, "t0": 0.0, "t1": 2.0, "original": "3 SECONDS!", "ko": "단 3초!", "position": "상단"}
    assert info["translated"] and not info["korean"] and rf.read_reference(camp)["files"]["subtitles_ko"].endswith("subtitles_ko.srt")
    # 한국어 원본이면 번역 자막은 안 만듦
    info2 = rf.save_translations(camp, media, cuts, tr, ["x", "y"], "korean")
    assert info2["korean"] and "subtitles_ko" not in info2["files"]
    rf.delete_reference(camp)
    assert not ref.exists()


def test_erase_text_image_uses_original_as_reference(tmp_path: Path, monkeypatch):
    from app.production import service as svc
    from app.production import text_erase as te

    src = tmp_path / "scene_01_guide.jpg"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=360x640", "-frames:v", "1", str(src)], check=True)
    seen = {}

    def fake_gen(**kw):
        seen.update(kw)
        return "https://x/img.png"

    class R:
        status_code = 200
        content = src.read_bytes() * 3

    monkeypatch.setattr(svc, "_run_higgsfield_generate", fake_gen)
    import httpx

    monkeypatch.setattr(httpx, "get", lambda *a, **k: R(), raising=False)
    out = te.erase_text_image(src, tmp_path / "scene_01_guide_clean.png")
    assert out.exists() and seen["reference_images"] == [src] and seen["aspect_ratio"] == "9:16"
    assert "remove ALL overlaid text" in seen["prompt"] and "Keep EVERYTHING else identical" in seen["prompt"]


def test_frame_edit_mode(tmp_path: Path, monkeypatch):
    """✂️ 원본 프레임 편집: 1초 샘플 → 고르기 → 편집(상품 그대로) → 시작 이미지로."""
    from app.production import frame_edit as fe
    from app.production import service as svc
    from app.production.service import get_production_state

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "title": "훅", "narration": "x", "start": 0, "end": 3,
                                                          "target_duration": 3, "duration_frames": 72, "start_image_prompt": "", "background": "20대 자취 원룸 작은 주방"}],
                                                        ensure_ascii=False), encoding="utf-8")
    _video(sd / "scene_01_guide.mp4", 2.9)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(sd / "scene_01_guide.mp4"), "-frames:v", "1", str(sd / "scene_01_guide.jpg")], check=True)
    items = fe.sample_frames(proj, 1)
    assert [it["t"] for it in items][:3] == [0.0, 1.0, 2.0] and all((sd / it["name"]).exists() for it in items)
    assert fe.sample_frames(proj, 1) == items  # 다시 부르면 그대로 (캐시)
    fe.pick_frame(proj, 1, items[2]["name"])
    assert (sd / "scene_01_guide_sel.jpg").exists() and (sd / "scene_01_ref.png").exists()
    assert fe.source_frame(proj, 1) == sd / "scene_01_guide_sel.jpg"
    seen = {}

    def fake_gen(**kw):
        seen.update(kw)
        return "https://x/e.png"

    class R:
        status_code = 200
        content = (sd / "scene_01_ref.png").read_bytes()

    import httpx

    monkeypatch.setattr(svc, "_run_higgsfield_generate", fake_gen)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R(), raising=False)
    inst = fe.default_instruction({"background": "20대 자취 원룸 작은 주방"})
    assert "원본 그대로" in inst and "20대 자취 원룸 작은 주방" in inst and "손과 팔은 다른 사람" in inst
    fe.edit_frame(proj, 1, inst)
    assert seen["reference_images"] == [sd / "scene_01_guide_sel.jpg"] and "KEEP THE PRODUCT EXACTLY" in seen["prompt"] and inst in seen["prompt"]
    st = get_production_state(proj, "p").video_scenes[0]
    assert st.frame_edit_url.endswith("scene_01_frame_edit.png") and st.guide_sel_url and "20대 자취 원룸" in st.frame_edit_default
    (sd / "scene_01_video.mp4").write_bytes(b"old")
    fe.use_frame_edit(proj, 1)
    assert (sd / "scene_01_start.png").exists() and not (sd / "scene_01_video.mp4").exists()
    fe.pick_frame(proj, 1, None)  # 원래 대표 장면으로
    assert not (sd / "scene_01_guide_sel.jpg").exists() and fe.source_frame(proj, 1) == sd / "scene_01_guide.jpg"


def test_shots_split_edit_clip_stitch_motion(tmp_path: Path, monkeypatch):
    """🎞️ 씬 안의 샷: 나누기 → 샷별 편집·시작 이미지·클립 → 이어 붙여 씬 영상 (씬 개수 그대로)."""
    from app.production import service as svc
    from app.production import shots as sh
    from app.production.service import get_production_state

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([
        {"scene_id": 1, "title": "훅", "narration": "x", "start": 0, "end": 4, "target_duration": 4.0, "duration_frames": 96, "start_image_prompt": ""},
        {"scene_id": 2, "title": "시연", "narration": "", "start": 4, "end": 7, "target_duration": 3.0, "duration_frames": 72, "start_image_prompt": ""},
    ], ensure_ascii=False), encoding="utf-8")
    _video(sd / "scene_01_guide.mp4", 2.9)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(sd / "scene_01_guide.mp4"), "-frames:v", "1", str(sd / "scene_01_guide.jpg")], check=True)

    from app.production.frame_edit import sample_frames

    names = [it["name"] for it in sample_frames(proj, 1)]  # 0초 · 1초 · 2초 · 끝(2.75초)
    s = sh.toggle_sample(proj, 1, names[0])
    assert s == [] and json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]["guide_sel"] == names[0]  # 1장 = 구도 참고만
    s = sh.toggle_sample(proj, 1, names[3])  # 2.75초 (끝 장면) — 고른 순서와 상관없이 시간 순
    s = sh.toggle_sample(proj, 1, names[1])
    assert [(x["t0"], x["t1"], x["frame"]) for x in s] == [(0.0, 1.0, names[0]), (1.0, 2.75, names[1]), (2.75, 2.9, names[3])]
    import pytest

    secs = sh.allotted_seconds(json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0])
    assert abs(sum(secs) - 4.0) < 0.01 and secs[0] == pytest.approx(4.0 * 1.0 / 2.9, abs=0.01)
    assert "배경과 주변 환경" in sh.shot_edit_default({"background": "주방"}) and "동작" in sh.shot_edit_default({})

    gen = []

    def fake_gen(**kw):
        gen.append(kw)
        return "https://x/" + ("v.mp4" if kw.get("start_image") else "e.png")

    vid = _video(tmp_path / "clip.mp4", 2.0)

    class R:
        def __init__(self, url):
            self.status_code = 200
            self.content = vid.read_bytes() if url.endswith(".mp4") else (sd / "scene_01_guide.jpg").read_bytes() * 3

    import httpx

    monkeypatch.setattr(svc, "_run_higgsfield_generate", fake_gen)
    monkeypatch.setattr(httpx, "get", lambda url, *a, **k: R(url), raising=False)
    for k in (1, 2, 3):
        with pytest.raises(ValueError):
            sh.generate_shot_video(proj, 1, k, "grok_video_v15_lite")  # 시작 이미지 먼저
        sh.edit_shot(proj, 1, k, "배경만 바꾸기")
        sh.use_edit(proj, 1, k)
        sh.update_shot(proj, 1, k, prompt=f"hand action {k}")
        sh.generate_shot_video(proj, 1, k, "grok_video_v15_lite")
    vids = [g for g in gen if g.get("start_image")]
    assert [g["duration"] for g in vids] == [2, 3, 1] and vids[0]["prompt"].startswith("hand action 1") and vids[0]["exact_duration"] is True
    video = sd / "scene_01_video.mp4"
    assert not video.exists()  # 샷 합치기는 버튼으로
    sh.stitch(proj, 1)
    assert video.exists() and abs(sh._duration(video) - 4.0) < 0.15  # 샷 3개 → 씬 길이(4초) 하나로
    # 🎬 Kling 시작+끝 장면: 샷 1 끝 = 샷 2 시작 이미지, 마지막 샷은 원본 끝 장면 편집이 있어야
    gen.clear()
    sh.generate_shot_video(proj, 1, 1)
    assert gen[-1]["job_type"] == "kling_o3_flf" and gen[-1]["end_image"] == sd / "scene_01_shot2_start.png" and gen[-1]["duration"] == 3
    assert "first frame to the last frame" in gen[-1]["prompt"] and "no morphing" in gen[-1]["prompt"]
    sh.generate_shot_video(proj, 1, 3)
    assert gen[-1]["end_image"] is None
    sh.make_end_frame(proj, 1, 3, "배경만")  # 후보 → ▶ 끝 이미지로 보내기
    assert (sd / "scene_01_shot3_endedit.png").exists() and not (sd / "scene_01_shot3_end.png").exists()
    assert gen[-1]["reference_images"][1] == sd / "scene_01_shot3_start.png"  # 시작 이미지에 맞춰 편집
    sh.use_end_edit(proj, 1, 3)
    assert (sd / "scene_01_shot3_end.png").exists() and not (sd / "scene_01_shot3_video.mp4").exists()
    sh.generate_shot_video(proj, 1, 3)
    assert gen[-1]["end_image"] == sd / "scene_01_shot3_end.png"
    sh.stitch(proj, 1)  # 3초 클립을 샷 길이(1.4초 등)에 맞게 빠르게 → 전체는 그대로 씬 길이
    assert abs(sh._duration(video) - 4.0) < 0.15
    # 샷 빼기(가운데) → 남은 샷의 파일은 새 번호로 따라감
    sh.toggle_sample(proj, 1, names[1])
    got = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]["shots"]
    assert [x["frame"] for x in got] == [names[0], names[3]] and got[1]["prompt"] == "hand action 3" and (sd / "scene_01_shot2_video.mp4").exists()
    sh.toggle_sample(proj, 1, names[1])  # 다시 넣기
    sh.update_shot(proj, 1, 2, prompt="hand action 2")
    st = get_production_state(proj, "p")
    assert len(st.video_scenes) == 2 and len(st.video_scenes[0].shots) == 3  # 씬 개수 그대로
    assert st.video_scenes[0].shots[2]["video_url"].endswith("scene_01_shot3_video.mp4") and st.video_scenes[0].shots[1]["video_url"] is None
    assert "배경과 주변 환경" in (st.video_scenes[0].shot_edit_default or "")

    # 샷 2·3 합치기 → 2개, 다시 합치면 샷 해제
    sh.merge_next(proj, 1, 2)
    assert len(json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]["shots"]) == 2
    assert not (sd / "scene_01_shot3_video.mp4").exists()
    sh.merge_next(proj, 1, 1)
    assert "shots" not in json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]

    class FakeVision:
        def __init__(self, *a):
            pass

        def analyze_images(self, prompt, images):
            assert len(images) >= 3 and "시간 순서" in prompt
            return {"motion_ko": "손이 병을 꽂는다. 카메라 고정.", "motion_en": "A hand inserts the bottle. Camera static."}

    class S:
        openai_api_key = "k"
        openai_analysis_model = "m"

    out = sh.describe_motion(proj, 1, None, S(), vision_factory=FakeVision)
    sc = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]
    assert out["motion_ko"].startswith("손이") and sc["video_prompt"] == "A hand inserts the bottle. Camera static."
    sh.restore_prompt(proj, 1, None)  # ↺ 원위치
    sc = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]
    assert sc.get("video_prompt", "") == "" and "motion_ko" not in sc


def test_motion_text_edit_translates_and_restores(tmp_path: Path):
    from app.production import shots as sh

    proj = tmp_path / "p"
    (proj / "scenes").mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "narration": "", "video_prompt": "old en"}]), encoding="utf-8")

    class FV:
        def __init__(self, *a):
            pass

        def analyze_images(self, prompt, images):
            assert images == [] and "손이 그릇에" in prompt
            return {"en": "A hand pours food into the bowl."}

    class S:
        openai_api_key = "k"
        openai_analysis_model = "m"

    assert sh.set_motion_text(proj, 1, None, "손이 그릇에 음식을 털어 넣는다.", S(), vision_factory=FV) == "A hand pours food into the bowl."
    sc = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]
    assert sc["motion_ko"].startswith("손이") and sc["video_prompt"] == "A hand pours food into the bowl."
    sh.restore_prompt(proj, 1, None)
    assert json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]["video_prompt"] == "old en"

    class Broken(FV):
        def analyze_images(self, prompt, images):
            raise RuntimeError("no key")

    assert sh.set_motion_text(proj, 1, None, "한국어 그대로", S(), vision_factory=Broken) == "한국어 그대로"


def test_capture_shot_start_and_end(tmp_path: Path, monkeypatch):
    """📸 원본 영상에서 멈춘 순간 → 샷 시작 / 샷 끝 (다음 샷 시작과 다르게) → 끝 장면 편집 → Kling 끝 프레임."""
    import pytest

    from app.production import service as svc
    from app.production import shots as sh
    from app.production.frame_edit import sample_frames
    from app.production.service import get_production_state

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([
        {"scene_id": 1, "title": "훅", "narration": "x", "start": 0, "end": 4, "target_duration": 4.0, "duration_frames": 96, "start_image_prompt": ""},
    ], ensure_ascii=False), encoding="utf-8")
    _video(sd / "scene_01_guide.mp4", 2.9)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(sd / "scene_01_guide.mp4"), "-frames:v", "1", str(sd / "scene_01_guide.jpg")], check=True)

    s = sh.capture_start(proj, 1, 0.3)
    assert s == []  # 1장 = 구도 참고
    s = sh.capture_start(proj, 1, 1.45)
    assert [(x["t0"], x["t1"]) for x in s] == [(0.3, 1.45), (1.45, 2.9)]
    assert any(it["t"] == 1.45 and it.get("custom") for it in sample_frames(proj, 1))
    s = sh.capture_start(proj, 1, 1.6, k=2)  # 샷 2 시작 옮기기
    assert [(x["t0"], x["t1"]) for x in s] == [(0.3, 1.6), (1.6, 2.9)]
    with pytest.raises(ValueError):
        sh.set_shot_end(proj, 1, 1, 2.0)  # 다음 샷 시작보다 뒤
    s = sh.set_shot_end(proj, 1, 1, 1.0)
    assert s[0]["end_t"] == 1.0 and (sd / "scene_01_shot1_endsrc.jpg").exists()
    w = sh.allotted_seconds(json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0])
    assert w[0] == pytest.approx(4.0 * 0.7 / (0.7 + 1.3), abs=0.01)  # 끝 지점 기준 길이
    st = get_production_state(proj, "p")
    assert st.video_scenes[0].shots[0]["end_src_url"].endswith("scene_01_shot1_endsrc.jpg")

    gen = []
    vid = _video(tmp_path / "clip.mp4", 2.0)

    class R:
        def __init__(self, url):
            self.status_code = 200
            self.content = vid.read_bytes() if url.endswith(".mp4") else (sd / "scene_01_guide.jpg").read_bytes() * 3

    import httpx

    monkeypatch.setattr(svc, "_run_higgsfield_generate", lambda **kw: (gen.append(kw), "https://x/" + ("v.mp4" if kw.get("start_image") else "e.png"))[1])
    monkeypatch.setattr(httpx, "get", lambda url, *a, **k: R(url), raising=False)
    for k in (1, 2):
        sh.edit_shot(proj, 1, k, "배경만")
        sh.use_edit(proj, 1, k)
    sh.generate_shot_video(proj, 1, 1)
    assert gen[-1]["end_image"] is None  # 끝을 따로 정했는데 아직 편집 전 → 샷 2 시작으로 잘못 잇지 않음
    sh.make_end_frame(proj, 1, 1, "배경만")
    assert gen[-1]["reference_images"] == [sd / "scene_01_shot1_endsrc.jpg", sd / "scene_01_shot1_start.png"]
    sh.use_end_edit(proj, 1, 1)
    sh.generate_shot_video(proj, 1, 1)
    assert gen[-1]["end_image"] == sd / "scene_01_shot1_end.png"
    s = sh.set_shot_end(proj, 1, 1, 1.6)  # 다음 샷 시작과 같음 → 끝 지정 해제
    assert "end_t" not in s[0] and not (sd / "scene_01_shot1_end.png").exists()
    sh.generate_shot_video(proj, 1, 1)
    assert gen[-1]["end_image"] == sd / "scene_01_shot2_start.png"
    with pytest.raises(ValueError):
        sh.make_end_frame(proj, 1, 1, "x")  # 이어지는 샷은 다음 샷 시작 이미지가 끝


def test_delete_sample(tmp_path: Path):
    """🗑 샘플·캡쳐 장면 지우기 — 샷으로 쓰던 장면이면 샷에서 빠지고, 다시 생기지 않음."""
    from app.production import shots as sh
    from app.production.frame_edit import sample_frames

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "title": "a", "narration": "x", "target_duration": 3.0}]), encoding="utf-8")
    _video(sd / "scene_01_guide.mp4", 2.9)
    names = [it["name"] for it in sample_frames(proj, 1)]
    sh.capture_start(proj, 1, 0.5)
    sh.capture_start(proj, 1, 1.5)
    cap = [it["name"] for it in sample_frames(proj, 1) if it.get("custom")]
    sh.capture_start(proj, 1, 2.2)
    assert len(json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]["shots"]) == 3
    sh.delete_sample(proj, 1, cap[1])  # 샷 2 장면 지우기 → 샷 2개
    shots = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))[0]["shots"]
    assert len(shots) == 2 and cap[1] not in [s["frame"] for s in shots] and not (sd / cap[1]).exists()
    sh.delete_sample(proj, 1, names[0])  # 안 쓰는 1초 샘플
    left = [it["name"] for it in sample_frames(proj, 1)]
    assert names[0] not in left and cap[1] not in left and names[1] in left


def test_shot_link_next_and_cut(tmp_path: Path, monkeypatch):
    """🔗 이어짐(끝 = 다음 샷 시작) ↔ ✂️ 컷(끝은 따로, 안 고르면 끝 없이) + 원본 장면 전환이면 자동 컷."""
    from app.production import service as svc
    from app.production import shots as sh
    from app.production.service import get_production_state

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([
        {"scene_id": 1, "title": "a", "narration": "x", "start": 0, "end": 4, "target_duration": 4.0, "duration_frames": 96, "start_image_prompt": ""},
    ]), encoding="utf-8")
    # 0~1.5초 = 화면 A, 1.5초~ = 완전히 다른 화면 B (장면 전환)
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=360x640:d=1.5:r=24", "-pix_fmt", "yuv420p", str(a)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=1.5:r=24", "-pix_fmt", "yuv420p", str(b)], check=True)
    lst = tmp_path / "l.txt"
    lst.write_text(f"file '{a}'\nfile '{b}'\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(sd / "scene_01_guide.mp4")], check=True)
    sh.capture_start(proj, 1, 0.2)
    sh.capture_start(proj, 1, 0.8)
    s = sh.capture_start(proj, 1, 2.0)
    assert [x["link"] for x in s[:-1]] == ["next", "cut"]  # 샷 2(0.8~2.0) 안에 장면 전환 → 컷
    st = get_production_state(proj, "p")
    assert [x["link"] for x in st.video_scenes[0].shots] == ["next", "cut", "last"]

    gen = []
    vid = _video(tmp_path / "clip.mp4", 2.0)
    png = tmp_path / "e.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=0.1", "-frames:v", "1", str(png)], check=True)

    class R:
        def __init__(self, url):
            self.status_code = 200
            self.content = vid.read_bytes() if url.endswith(".mp4") else png.read_bytes()

    import httpx

    monkeypatch.setattr(svc, "_run_higgsfield_generate", lambda **kw: (gen.append(kw), "https://x/" + ("v.mp4" if kw.get("start_image") else "e.png"))[1])
    monkeypatch.setattr(httpx, "get", lambda url, *a, **k: R(url), raising=False)
    for k in (1, 2, 3):
        sh.edit_shot(proj, 1, k, "배경만")
        sh.use_edit(proj, 1, k)
    sh.generate_shot_video(proj, 1, 2)
    assert gen[-1]["end_image"] is None  # ✂️ 컷 + 끝 안 고름 → 끝 없이 (샷 3 시작으로 잇지 않음)
    sh.generate_shot_video(proj, 1, 1)
    assert gen[-1]["end_image"] == sd / "scene_01_shot2_start.png"  # 🔗 이어짐
    sh.set_link(proj, 1, 1, "cut")
    assert not (sd / "scene_01_shot1_video.mp4").exists()
    sh.generate_shot_video(proj, 1, 1)
    assert gen[-1]["end_image"] is None
    sh.set_shot_end(proj, 1, 2, 1.4)  # 컷 샷의 끝 고르기 → 편집 → 보내기
    sh.make_end_frame(proj, 1, 2, "배경만")
    sh.use_end_edit(proj, 1, 2)
    sh.generate_shot_video(proj, 1, 2)
    assert gen[-1]["end_image"] == sd / "scene_01_shot2_end.png"
    s = sh.set_link(proj, 1, 2, "next")  # 다시 이어짐 → 따로 고른 끝은 지움
    assert "end_t" not in s[1] and not (sd / "scene_01_shot2_end.png").exists()
    # 샷 2 시작을 바꾸면 이어진 샷 1 클립도 새로 (끝 = 샷 2 시작)
    sh.set_link(proj, 1, 1, "next")
    sh.generate_shot_video(proj, 1, 1)
    assert (sd / "scene_01_shot1_video.mp4").exists()
    sh.use_edit(proj, 1, 2)
    assert not (sd / "scene_01_shot1_video.mp4").exists()


def test_densify_samples(tmp_path: Path):
    """🔍 더 촘촘히: 0.5초 간격 캡쳐가 샘플 줄에 끼워짐 (같은 시각은 한 번만)."""
    from app.production import shots as sh
    from app.production.frame_edit import sample_frames

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "title": "a", "narration": "x", "target_duration": 3.0}]), encoding="utf-8")
    _video(sd / "scene_01_guide.mp4", 2.9)
    base = len(sample_frames(proj, 1))
    items = sh.densify(proj, 1, 0.5)
    ts = [it["t"] for it in items]
    assert 0.5 in ts and 1.5 in ts and ts == sorted(ts) and len(ts) == len(set(ts)) and len(items) > base


def test_motion_frames_and_short_end(tmp_path: Path):
    """🎞 동작 줄 = 샷 시작~끝 사이 캡쳐 · 끝은 시작보다 0.1초 이상 뒤면 됨."""
    import pytest

    from app.production import shots as sh

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "title": "a", "narration": "x", "target_duration": 3.0}]), encoding="utf-8")
    _video(sd / "scene_01_guide.mp4", 2.9)
    sh.capture_start(proj, 1, 0.0)
    sh.capture_start(proj, 1, 2.2)
    with pytest.raises(ValueError):
        sh.set_shot_end(proj, 1, 1, 0.05)
    s = sh.set_shot_end(proj, 1, 1, 0.14)
    assert s[0]["end_t"] == 0.14
    s = sh.set_shot_end(proj, 1, 1, 0.8)
    m = sh.motion_frames(proj, 1, 1)
    assert [x["t"] for x in m] == [0.0, 0.2, 0.4, 0.6, 0.8] and all((sd / x["name"]).exists() for x in m)
    assert sh.motion_frames(proj, 1, 1) == m  # 캐시
    m2 = sh.motion_frames(proj, 1, 2)
    assert m2[0]["t"] == 2.2 and m2[-1]["t"] <= 2.9


def test_end_just_before_next_start_stays_cut(tmp_path: Path):
    """다음 샷 시작(1.41) 바로 앞 장면(1.38)을 끝으로 놓으면 '이어짐'이 아니라 그 장면이 끝 (✂️ 컷)."""
    from app.production import shots as sh

    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    (proj / "video_scenes.json").write_text(json.dumps([{"scene_id": 1, "title": "a", "narration": "x", "target_duration": 3.0}]), encoding="utf-8")
    _video(sd / "scene_01_guide.mp4", 2.9)
    sh.capture_start(proj, 1, 0.69)
    sh.capture_start(proj, 1, 1.41)
    s = sh.set_shot_end(proj, 1, 1, 1.38)
    assert s[0]["end_t"] == 1.38 and s[0]["link"] == "cut"
    s = sh.set_shot_end(proj, 1, 1, 1.41)
    assert "end_t" not in s[0] and s[0]["link"] == "next"
