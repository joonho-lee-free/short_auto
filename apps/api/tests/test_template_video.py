"""🧩 쇼츠 템플릿: ⑦ 생성(CLI 명령) · 테이크 · 🎬 씬별 후작업으로 가져오기."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.production import template_video as tv


def _proj(tmp_path: Path) -> Path:
    proj = tmp_path / "p"
    sd = proj / "scenes"
    sd.mkdir(parents=True)
    for n in ("prodref_front.png", "prodref_side.png"):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=200x200:d=0.1", "-frames:v", "1", str(sd / n)], check=True)
    (proj / "shop_script.json").write_text(json.dumps({"format": "내돈내산 리뷰"}, ensure_ascii=False), encoding="utf-8")
    return proj


def _take_video(p: Path) -> Path:
    """0~2초 빨강, 2~4초 다른 화면 (장면 전환 1번) + 소리"""
    a, b = p.with_name("a.mp4"), p.with_name("b.mp4")
    for src, f in (("color=c=red:s=360x640:d=2:r=24", a), ("testsrc2=s=360x640:d=2:r=24", b)):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src, "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", str(f)], check=True)
    lst = p.with_name("l.txt")
    lst.write_text(f"file '{a}'\nfile '{b}'\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(p)], check=True)
    return p


def test_generate_builds_cli_and_saves_take(tmp_path: Path):
    proj = _proj(tmp_path)
    ui = tv.state_for_ui(proj, "p")
    assert ui["defaults"]["mode"] == "Product Review" and len(ui["defaults"]["photos"]) == 2 and ui["avatars"][0]["name"] == "Minji"
    calls = []
    take_src = _take_video(tmp_path / "src.mp4")

    def runner(cmd):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps({"url": "https://cdn.x/v.mp4"}), stderr="")

    take = tv.generate(proj, {"script": "창문 \"혼자\" 닦아요", "scene": "버튼 → 닦음", "mode": "UGC", "avatar_id": tv.AVATARS[0]["id"], "requests": [],
                              "resolution": "720p", "duration": 12}, runner=runner, downloader=lambda url, out: out.write_bytes(take_src.read_bytes()))
    cmd = calls[0]
    assert cmd[3] == "marketing_studio_video" and cmd[cmd.index("--mode") + 1] == "ugc"
    assert cmd[cmd.index("--aspect-ratio") + 1] == "9:16" and cmd[cmd.index("--duration") + 1] == "12"
    assert cmd[cmd.index("--avatar-ids") + 1] == tv.AVATARS[0]["id"] and cmd.count("--image") == 2
    prompt = cmd[cmd.index("--prompt") + 1]
    assert "KOREAN ONLY" in prompt and "창문 '혼자' 닦아요" in prompt and "버튼 → 닦음" in prompt
    assert take["file"] == "take_01.mp4" and take["credits"] == 60 and (proj / "template" / "take_01.mp4").exists()
    st = tv.state_for_ui(proj, "p")
    assert st["selected"] == take["id"] and st["takes"][0]["url"].endswith("take_01.mp4")
    with pytest.raises(ValueError):
        tv.generate(proj, {"script": ""}, runner=runner)


def test_avatar_json_retry(tmp_path: Path):
    proj = _proj(tmp_path)
    calls = []

    def runner(cmd):
        calls.append(cmd)
        if len(calls) == 1:
            return SimpleNamespace(returncode=2, stdout="", stderr="invalid value for avatar_ids: expected array")
        return SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/v.mp4"}', stderr="")

    tv.generate(proj, {"script": "안녕", "avatar_id": tv.AVATARS[1]["id"], "requests": []}, runner=runner, downloader=lambda u, o: o.write_bytes(b"x" * 20000))
    assert calls[1][calls[1].index("--avatar-ids") + 1] == json.dumps([tv.AVATARS[1]["id"]])


def test_import_take_splits_scenes_with_template_voice(tmp_path: Path):
    from app.production.structured_scenes import build_scene_preview, voice_pad

    proj = _proj(tmp_path)
    take_src = _take_video(tmp_path / "src.mp4")
    tv.generate(proj, {"script": "x"}, runner=lambda c: SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/v.mp4"}', stderr=""),
                downloader=lambda u, o: o.write_bytes(take_src.read_bytes()))
    words = [{"word": "창문", "start": 0.2, "end": 0.6}, {"word": "닦기", "start": 0.7, "end": 1.2},
             {"word": "이제", "start": 2.3, "end": 2.6}, {"word": "끝!", "start": 2.7, "end": 3.1}]
    n = tv.import_take(proj, None, words=words)
    assert n == 2
    scenes = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))
    assert [s["narration"] for s in scenes] == ["창문 닦기", "이제 끝!"]
    assert all(s["voice_from_video"] and voice_pad(s) == 0 for s in scenes)
    assert abs(scenes[0]["target_duration"] - 2.0) < 0.15  # 여백 없이 컷 길이 그대로
    sd = proj / "scenes"
    assert (sd / "scene_01_voice.wav").exists() and (sd / "scene_02_video.mp4").exists()
    prev = build_scene_preview(proj, 1)
    from app.production.service import _get_audio_duration

    assert abs(_get_audio_duration(prev) - _get_audio_duration(sd / "scene_01_voice.wav")) < 0.15
    with pytest.raises(ValueError):
        tv.import_take(proj, None, words=words)  # 이미 씬이 있으면 replace 필요
    assert tv.import_take(proj, None, words=words, replace=True) == 2
    # ➕ 뒤에 이어 붙이기: 씬 3, 4 로 붙고 기존 씬 1, 2 는 그대로
    assert tv.import_take(proj, None, words=words, append=True) == 2
    scenes = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))
    assert [s["scene_id"] for s in scenes] == [1, 2, 3, 4] and scenes[2]["title"] == "take_01 · 컷 1"
    assert (sd / "scene_01_video.mp4").exists() and (sd / "scene_04_video.mp4").exists() and (sd / "scene_04_final.png").exists()
    assert tv.read_state(proj)["imported"]["first"] == 3 and tv.read_state(proj)["imported"]["total"] == 4


def test_prompt_follows_skill_and_requests(tmp_path):
    from app.production.template_video import build_prompt

    p = build_prompt("이거 진짜 물건이에요", "창가에 붙이자 혼자 닦음", "", mode="Tutorial", product="창문 청소 로봇",
                     requests=["hands", "action"])
    assert 'Spoken line (Korean, verbatim): "이거 진짜 물건이에요"' in p
    assert "HANDS ONLY" in p and "actually works" in p and "macro" not in p.split("Request:")[-1].lower().split("\n")[0]
    assert "창문 청소 로봇" in p and "3-step install" in p
    assert "no on-screen text" in p and "Korean audio only" in p
    assert p.index("Scene") < p.index("Framing") < p.index("Person/background") < p.index("Voice") < p.index("Product:") < p.index("Style") < p.index("Negative")


def test_preview_reports_cost(tmp_path):
    from app.production.template_video import preview

    out = preview(tmp_path, {"mode": "UGC", "resolution": "720p", "duration": 12, "script": "안녕", "avatar_id": "bcd9e6ee-c000-48e6-9f4b-a20fc2a674f7", "requests": []})
    assert out["credits"] == 60 and out["aspect_ratio"] == "9:16" and out["avatar"] == "Minji"
    hands = preview(tmp_path, {"script": "안녕", "avatar_id": "bcd9e6ee-c000-48e6-9f4b-a20fc2a674f7"})  # 기본 = ✋ 손 위주 → 아바타 안 보냄
    assert hands["avatar"].startswith("없음")
    assert "HANDS ONLY" in hands["prompt"]  # 기본 요청사항: 손 위주


def test_upload_520_retries_then_succeeds_and_shrinks_photos(tmp_path: Path):
    proj = _proj(tmp_path)
    calls, sleeps = [], []

    def runner(cmd):
        calls.append(cmd)
        if len(calls) <= 2:
            return SimpleNamespace(returncode=1, stdout="", stderr="Error: Higgsfield API error (HTTP 520). failed to PUT media bytes to upload_url: 520")
        return SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/v.mp4"}', stderr="")

    tv.generate(proj, {"script": "안녕", "avatar_id": tv.AVATARS[0]["id"]}, runner=runner,
                downloader=lambda u, o: o.write_bytes(b"x" * 20000), sleeper=sleeps.append)
    assert len(calls) == 3 and sleeps == [4, 8]
    imgs = [calls[-1][i + 1] for i, a in enumerate(calls[-1]) if a == "--image"]
    assert all(x.endswith(".jpg") and "_upload" in x for x in imgs)


def test_upload_failure_gives_clear_message_without_endless_retry(tmp_path: Path):
    proj = _proj(tmp_path)
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return SimpleNamespace(returncode=1, stdout="", stderr="failed to PUT media bytes to upload_url: 520")

    with pytest.raises(RuntimeError, match="크레딧은 안 썼어요"):
        tv.generate(proj, {"script": "안녕"}, runner=runner, sleeper=lambda s: None)
    assert len(calls) == tv.UPLOAD_RETRIES + 1


def test_generation_error_is_not_retried(tmp_path: Path):
    proj = _proj(tmp_path)
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return SimpleNamespace(returncode=1, stdout="", stderr="Higgsfield API error (HTTP 500): generation failed")

    with pytest.raises(RuntimeError, match="템플릿 생성 실패"):
        tv.generate(proj, {"script": "안녕"}, runner=runner, sleeper=lambda s: None)
    assert len(calls) == 1


def test_mode_slug_fallback_on_invalid_preset_type(tmp_path: Path):
    proj = _proj(tmp_path)
    calls = []

    def runner(cmd):
        if "preset" in cmd:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"items": [{"type": "ugc_how_to_v2"}, {"type": "hyper_motion"}]}), stderr="")
        calls.append(cmd[cmd.index("--mode") + 1])
        if cmd[cmd.index("--mode") + 1] != "tutorial":
            return SimpleNamespace(returncode=1, stdout="", stderr="Error: 유효하지 않은 Marketing Studio 프리셋 유형이에요")
        return SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/v.mp4"}', stderr="")

    take = tv.generate(proj, {"script": "안녕", "mode": "Tutorial"}, runner=runner, downloader=lambda u, o: o.write_bytes(b"x" * 20000))
    assert calls == ["ugc_how_to", "tutorial"] and take["mode_slug"] == "tutorial"

    seen = []

    def runner2(cmd):
        if "preset" in cmd:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"items": [{"type": "ugc_how_to_v2"}, {"type": "hyper_motion"}]}), stderr="")
        seen.append(cmd[cmd.index("--mode") + 1])
        if seen[-1] != "ugc_how_to_v2":
            return SimpleNamespace(returncode=1, stdout="", stderr="Unknown preset type")
        return SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/v.mp4"}', stderr="")

    take = tv.generate(proj, {"script": "안녕", "mode": "Tutorial"}, runner=runner2, downloader=lambda u, o: o.write_bytes(b"x" * 20000))
    assert seen == ["ugc_how_to", "tutorial", "Tutorial", "ugc_how_to_v2"] and take["mode_slug"] == "ugc_how_to_v2"

    with pytest.raises(RuntimeError, match="크레딧은 안 썼어요"):
        tv.generate(proj, {"script": "안녕", "mode": "UGC"},
                    runner=lambda c: SimpleNamespace(returncode=1, stdout="", stderr="유효하지 않은 Marketing Studio 프리셋 유형이에요"))


def test_ad_reference_create_poll_and_generate(tmp_path: Path):
    proj = _proj(tmp_path)
    src = _take_video(tmp_path / "orig.mp4")
    (proj / "template").mkdir(exist_ok=True)
    (proj / "template" / "reference_source.mp4").write_bytes(src.read_bytes())
    ref_id = "11111111-2222-3333-4444-555555555555"
    calls, polls = [], []

    def runner(cmd):
        calls.append(cmd)
        if cmd[1:3] == ["upload", "create"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"id": "99999999-2222-3333-4444-555555555555"}), stderr="")
        if cmd[1:4] == ["marketing-studio", "ad-references", "create"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"id": ref_id, "status": "processing"}), stderr="")
        if cmd[1:4] == ["marketing-studio", "ad-references", "get"]:
            polls.append(1)
            return SimpleNamespace(returncode=0, stdout=json.dumps({"id": ref_id, "status": "completed" if len(polls) >= 2 else "processing"}), stderr="")
        return SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/v.mp4"}', stderr="")

    ref = tv.create_reference(proj, runner=runner, sleeper=lambda s: None)
    assert ref["id"] == ref_id and ref["status"] == "ready" and len(polls) == 2
    up = calls[0][3]
    assert up.endswith("reference_h264.mp4")
    codec, w, h, dur = tv._probe_video(Path(up))
    assert codec == "h264" and w == 720 and h == 1280 and ref["source_secs"] > 3.9
    assert calls[1][calls[1].index("--video-input") + 1] == "99999999-2222-3333-4444-555555555555"
    ui = tv.state_for_ui(proj, "p")
    assert ui["reference"]["id"] == ref_id and ui["reference"]["own_source"]

    take = tv.generate(proj, {"script": "안녕", "use_reference": True, "avatar_id": tv.AVATARS[0]["id"]}, runner=runner,
                       downloader=lambda u, o: o.write_bytes(b"x" * 20000))
    gen = calls[-1]
    assert gen[gen.index("--ad-reference-id") + 1] == ref_id and "--avatar-ids" not in gen  # 레퍼런스 모드: 아바타 안 넣음
    assert take["ad_reference_id"] == ref_id

    tv.clear_reference(proj)
    with pytest.raises(ValueError):
        tv.generate(proj, {"script": "안녕", "use_reference": True}, runner=runner)


def test_failed_job_shows_reason(tmp_path: Path):
    proj = _proj(tmp_path)

    def runner(cmd):
        if cmd[1:3] == ["generate", "get"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"id": cmd[3], "status": "failed", "fail_reason": "NSFW content detected"}), stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr='Error: job a01bbc46-fba9-4f56-8b2c-87245e53ea74 ended with status "failed"')

    with pytest.raises(RuntimeError, match="NSFW content detected"):
        tv.generate(proj, {"script": "안녕"}, runner=runner, sleeper=lambda s: None)


def test_plan_draft_fills_template_and_syncs_photos(tmp_path: Path):
    from app.shopping.campaigns import SHOPPING_DIR_NAME, STATE_FILENAME

    outputs = tmp_path / "outputs"
    proj = outputs / "p1"
    proj.mkdir(parents=True)
    cdir = outputs / SHOPPING_DIR_NAME / "261117_1019_test"
    (cdir / "product" / "images").mkdir(parents=True)
    (cdir / STATE_FILENAME).write_text("{}", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=200x200:d=0.1", "-frames:v", "1",
                    str(cdir / "product" / "images" / "front.png")], check=True)
    (proj / "shopping_link.json").write_text(json.dumps({"campaign_id": cdir.name, "home": True}), encoding="utf-8")

    d = tv.set_draft(proj, {"index": 3, "title": "결로 끝", "format": "꿀템 추천", "lines": ["신혼인데 창틀에 물이", "이거 붙이면 끝"],
                            "cta": "궁금하면 아래에서 확인해보세요", "hook": "창틀 물 뚝뚝", "guide": "젖은 창틀 → 시트 붙임"})
    assert d["mode"] == "UGC" and d["script"].endswith("확인해보세요")
    ui = tv.state_for_ui(proj, "p1")
    assert ui["defaults"]["script"].startswith("신혼인데") and ui["defaults"]["hook"] == "창틀 물 뚝뚝"
    assert ui["draft"]["plan_index"] == 3
    assert [p["name"] for p in ui["photos"]] == ["prodref_front.png"]


def test_per_second_credits_and_usage_record(tmp_path: Path):
    from app.production.pricing import summarize_usage

    assert tv.credits_for("720p", 13) == 65 and tv.credits_for("1080p", 15) == 195 and tv.credits_for("720p", 12) == 60
    assert tv.preview(tmp_path, {"resolution": "1080p", "duration": 14, "script": "안녕"})["credits"] == 182
    proj = _proj(tmp_path)
    tv.generate(proj, {"script": "안녕", "resolution": "720p", "duration": 14},
                runner=lambda c: SimpleNamespace(returncode=0, stdout='{"url": "https://cdn.x/v.mp4"}', stderr=""),
                downloader=lambda u, o: o.write_bytes(b"x" * 20000))
    s = summarize_usage(proj)
    assert s.total_credits == 70 and s.entries[0].model == "marketing_studio_video" and s.entries[0].billed_duration == 14
