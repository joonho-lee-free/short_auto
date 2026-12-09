"""🛍️ 쇼핑 쇼츠: 캠페인·플랜·클립 짝 맞추기·마감·업로드 킷."""

import json
import shutil
import subprocess
import time
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.shopping import campaigns as cp
from app.shopping import finishing as fin
from app.shopping import guide as gd
from app.shopping import plan as pl
from app.shopping.search import enrich, search_shorts, sort_candidates

HAS_FFMPEG = shutil.which("ffmpeg") is not None

PLAN_TEXT = """스킬이 만든 플랜이에요.
```json
{
  "version": 1,
  "product": {"name": "자동 창문 청소기"},
  "videos": [
    {"index": 1, "format": "review", "title": "창문 청소 끝판왕", "thumbnail_text": "3만원 창문 혁명 / 손 안 대고",
     "script": "(창문을 보며) \\"이거 진짜 혼자 닦아요\\" ...", "cta": "궁금하면 아래에서 확인해보세요",
     "youtube_description": "자동 창문 청소기 후기", "seo_tags": ["자취템", "#살림템"], "tiktok": "틱톡 문구", "instagram": "인스타 문구"},
    {"번호": 2, "포맷": "언박싱", "제목": "택배 뜯자마자", "썸네일 문구": "개봉 1분 컷", "대사": "상자 열자마자 바로 붙였어요\\n소리도 조용해요"}
  ]
}
```"""


@pytest.fixture()
def outputs(tmp_path: Path) -> Path:
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "_shared_defaults.json").write_text(json.dumps({
        "subtitle_style": {"font": "Pretendard", "size": 64, "split_mode": "phrase"},
        "merge_style": {"title": {"lines": [{"text": "x", "color": "#ffffff", "size": 90}, {"text": "", "color": "#ffdd00", "size": 90}]}},
    }), encoding="utf-8")
    return out


def test_create_campaign_folder_and_seeded_styles(outputs: Path):
    st = cp.create_campaign(outputs, "자동 창문 청소기", now=datetime(2026, 11, 15, 0, 30))
    cid = st["campaign_id"]
    assert cid == "261115_0030_자동_창문_청소기"
    path = cp.campaign_dir(outputs, cid)
    for sub in cp.SUBDIRS:
        assert (path / sub).is_dir()
    prod = json.loads((path / "production_settings.json").read_text(encoding="utf-8"))
    assert prod["aspect_ratio"] == "9:16" and prod["subtitle_style"]["font"] == "Pretendard"
    merge = json.loads((path / "merge_settings.json").read_text(encoding="utf-8"))
    assert merge["title"]["enabled"] is True
    # 같은 분에 같은 이름이면 _2
    st2 = cp.create_campaign(outputs, "자동 창문 청소기", now=datetime(2026, 11, 15, 0, 30))
    assert st2["campaign_id"].endswith("_2")
    assert [c["campaign_id"] for c in cp.list_campaigns(outputs)][0] == st2["campaign_id"]
    # 일반 프로젝트 목록에는 안 섞임 (project.json 없음)
    assert not (outputs / "_shopping" / cid / "project.json").exists()
    with pytest.raises(ValueError):
        cp.campaign_dir(outputs, "../etc")
    trash = cp.delete_campaign(outputs, cid)
    assert (outputs / "_휴지통" / trash).is_dir()


def test_plan_parse_aliases_and_spoken_lines():
    plan = pl.parse_plan_text(PLAN_TEXT)
    v1, v2 = plan["videos"]
    assert v1["format"] == "리뷰" and v1["spoken_lines"] == ["이거 진짜 혼자 닦아요"]
    assert v1["seo_tags"] == ["#자취템", "#살림템"]
    assert v2["index"] == 2 and v2["format"] == "언박싱" and v2["thumbnail_text"] == "개봉 1분 컷"
    assert v2["spoken_lines"] == ["상자 열자마자 바로 붙였어요", "소리도 조용해요"]
    # ASMR 처럼 대사 칸이 빈 목록이면 스크립트 설명을 대사로 뽑지 않음
    asmr = pl.normalize_plan({"videos": [{"index": 5, "format": "asmr", "script": "[0-3초] 안테나 뽑는 소리", "spoken_lines": []}]})["videos"][0]
    assert asmr["format"] == "ASMR" and asmr["spoken_lines"] == []
    with pytest.raises(ValueError):
        pl.parse_plan_text("그냥 글")
    with pytest.raises(ValueError):
        pl.parse_plan_text('{"videos": []}')


def test_brief_contains_paths_and_schema(outputs: Path):
    st = cp.create_campaign(outputs, "창문 청소기")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    gd.set_guide(path, {"url": "https://youtu.be/abc", "title": "Amazon finds", "duration_seconds": 15, "view_count": 100})
    analysis = {"hook": {"type": "결과 먼저", "first_3s": "깨끗한 창문"}, "timeline": [{"t": "0-3초", "screen": "창문"}], "persuasion": "문제→해결"}
    text = pl.build_brief(path, cp.read_state(path), analysis, None, 5)
    assert str((path / "inbox").resolve()) in text and "001_리뷰.mp4" in text and '"spoken_lines"' in text
    assert "가이드형" in text and "구조만 참고" in text


def test_clip_grouping_parts(tmp_path: Path):
    assert fin.clip_index("001_리뷰.mp4") == 1 and fin.clip_index("리뷰.mp4") is None
    assert fin.part_number("001_가이드형_p2.mp4") == 2 and fin.part_number("003_x (2of3).mp4") == 2
    assert fin.part_number("002_언박싱.mp4") == 1
    assert fin._title_lines("3만원 창문 혁명 / 손 안 대고") == ["3만원 창문 혁명", "손 안 대고"]


def test_search_enrich_sort_and_trending():
    cands = enrich([
        {"video_id": "a", "view_count": 700, "upload_date": "2026-11-08T00:00:00Z", "vs_ratio": 1.0},
        {"video_id": "b", "view_count": 300, "upload_date": "2026-11-14T00:00:00Z", "vs_ratio": 9.0},
    ], today=date(2026, 11, 15))
    assert [c["views_per_day"] for c in cands] == [100, 300]
    assert [c["video_id"] for c in sort_candidates(cands, "views_per_day")] == ["b", "a"]
    assert [c["video_id"] for c in sort_candidates(cands, "views")] == ["a", "b"]

    calls = []

    class Resp:
        def __init__(self, data):
            self._d = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._d

    class Http:
        def get(self, url, params):
            calls.append((url, params))
            return Resp({"items": [{"id": "v1"}, {"id": {"videoId": "v2"}}]})

    class Cand:
        def __init__(self, vid, dur):
            self.duration_seconds = dur
            self.vid = vid

        def model_dump(self):
            return {"video_id": self.vid, "view_count": 1000, "upload_date": "2026-11-10T00:00:00Z", "duration_seconds": self.duration_seconds}

    class Client:
        api_key = "k"
        http_client = Http()

        def _hydrate(self, ids, source, req):
            return [Cand("v1", 30), Cand("v9", 200)]

    out = search_shorts(Client(), mode="trending", keyword="", region="JP", language="", days=7, max_duration=60, min_views=0, max_results=10, order="views_per_day")
    assert [c["video_id"] for c in out] == ["v1"] and out[0]["region"] == "JP"
    assert calls[0][1]["chart"] == "mostPopular" and calls[0][1]["regionCode"] == "JP"
    calls.clear()
    search_shorts(Client(), mode="keyword", keyword="amazon finds", region="US", language="", days=7, max_duration=60, min_views=0, max_results=10, order="views")
    p = calls[0][1]
    assert p["q"] == "amazon finds" and p["order"] == "viewCount" and p["relevanceLanguage"] == "en" and p["videoDuration"] == "short"
    with pytest.raises(ValueError):
        search_shorts(Client(), mode="keyword", keyword=" ", region="US", language="", days=7, max_duration=60, min_views=0, max_results=10, order="views")


def test_guide_transcribe_deletes_audio_and_analyze_fills_product(outputs: Path):
    st = cp.create_campaign(outputs, "새 상품")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    gd.set_guide(path, gd.manual_guide("https://www.tiktok.com/@a/video/1", "틱톡 영상"))
    assert cp.read_state(path)["guide"]["source"] == "tiktok"

    def extractor(d: Path, url: str, binary: str) -> Path:
        p = d / "reference_audio.wav"
        p.write_bytes(b"RIFF")
        return p

    class T:
        def __init__(self, *a):
            pass

        def transcribe(self, p):
            return {"text": "this cleans itself", "language": "english", "segments": [{"start": 0, "end": 2.5, "text": "this cleans itself"}]}

    class A:
        def __init__(self, *a):
            pass

        def analyze(self, prompt):
            assert "this cleans itself" in prompt
            return {"product": {"name_ko": "자동 창문 청소기", "name_en": "window cleaning robot", "coupang_query": "창문 청소 로봇"}, "hook": {"type": "결과 먼저"}}

    settings = SimpleNamespace(yt_dlp_binary="yt-dlp", openai_api_key="k", openai_transcription_model="w", openai_analysis_model="m")
    data = gd.transcribe_guide(path, settings, extractor, T)
    assert data["segments"][0]["text"] == "this cleans itself"
    assert not list((path / "guide").glob("reference_audio.*"))  # 음성 파일은 남기지 않음
    gd.analyze_guide(path, settings, A)
    prod = cp.read_state(path)["product"]
    assert prod["keyword"] == "창문 청소 로봇" and prod["keyword_en"] == "window cleaning robot" and prod["name"] == "자동 창문 청소기"
    assert "자동 창문 청소기" in (path / "guide" / "analysis.md").read_text(encoding="utf-8")
    st2 = cp.read_state(path)
    assert st2["name"] == "자동 창문 청소기" and set(st2["product_auto"]) == {"name", "keyword", "keyword_en"}
    # 분석이 지은 목록 이름은 다음 분석(다른 상품)에서 다시 바뀜, 직접 바꾸면 고정
    class A3:
        def __init__(self, *a):
            pass

        def analyze(self, prompt):
            return {"product": {"name_ko": "휴대용 순간 온수기", "coupang_query": "휴대용 온수기"}}

    gd.analyze_guide(path, settings, A3)
    assert cp.read_state(path)["name"] == "휴대용 순간 온수기"
    cp.rename_campaign(outputs, st["campaign_id"], "내 온수기")
    gd.analyze_guide(path, settings, A3)
    assert cp.read_state(path)["name"] == "내 온수기"

    # 직접 이름을 지어 만든 상품 + 링크 추정값(auto) → 분석이 더 정확한 값으로 바꿈, 직접 고친 칸은 그대로
    c2 = cp.create_campaign(outputs, "라디오")
    p2 = cp.campaign_dir(outputs, c2["campaign_id"])
    gd.set_guide(p2, gd.manual_guide("https://www.tiktok.com/@a/video/2", "영상"))
    cp.update_state(p2, lambda s: (s["product"].update({"keyword": "실링기"}), cp.mark_product_fields(s, ["keyword"], auto=True)))
    cp.update_state(p2, lambda s: (s["product"].update({"keyword_en": "my own"}), cp.mark_product_fields(s, ["keyword_en"], auto=False)))
    class A2:
        def __init__(self, *a):
            pass

        def analyze(self, prompt):
            return {"product": {"name_ko": "자동 창문 청소기", "name_en": "window cleaning robot", "coupang_query": "창문 청소 로봇"}}

    gd.analyze_guide(p2, settings, A2)
    st3 = cp.read_state(p2)
    assert st3["product"]["name"] == "자동 창문 청소기" and st3["product"]["keyword"] == "창문 청소 로봇"
    assert st3["product"]["keyword_en"] == "my own" and st3["product_edited"] == ["keyword_en"]
    assert st3["name"] == "라디오"  # 직접 지은 목록 이름은 그대로
    assert st3["product_check"] is None  # 링크·가격이 없으면 경고 없음

    # 예전 상품(스피커)의 쿠팡 링크·가격이 남은 채 다른 상품 가이드로 분석 → 확인 요청
    c3 = cp.create_campaign(outputs, "새 상품")
    p3 = cp.campaign_dir(outputs, c3["campaign_id"])
    cp.update_state(p3, lambda s: s["product"].update({"name": "블루투스 스피커 시계", "coupang_url": "https://coupang.com/vp/products/1", "price": "23640"}))
    gd.set_guide(p3, gd.manual_guide("https://youtu.be/x", "다이소 주방"))
    gd.analyze_guide(p3, settings, A2)
    st4 = cp.read_state(p3)
    assert st4["product"]["name"] == "자동 창문 청소기"
    assert st4["product_check"] == {"old_name": "블루투스 스피커 시계", "new_name": "자동 창문 청소기"}


def _make_clip(path: Path, seconds: float, audio: bool = True, size: str = "720x1280") -> None:
    args = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30:duration={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-shortest"]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, capture_output=True, check=True)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg 필요")
def test_review_finish_and_upload_kit(outputs: Path):
    st = cp.create_campaign(outputs, "자동 창문 청소기")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    pl.write_plan(path, pl.parse_plan_text(PLAN_TEXT))
    cp.update_state(path, lambda s: s["product"].update({"partners_url": "https://link.coupang.com/a/xyz"}))
    _make_clip(path / "inbox" / "001_리뷰.mp4", 3.0)
    _make_clip(path / "inbox" / "002_언박싱_p1.mp4", 2.0, audio=False, size="1080x1920")
    _make_clip(path / "inbox" / "002_언박싱_p2.mp4", 2.0)
    _make_clip(path / "inbox" / "리뷰_번호없음.mp4", 1.0)

    data = fin.list_videos(path)
    assert data["unmatched"] == ["리뷰_번호없음.mp4"]
    v2 = data["videos"][1]
    assert [p["name"] for p in v2["parts"]] == ["002_언박싱_p1.mp4", "002_언박싱_p2.mp4"] and v2["duration"] == pytest.approx(4.0, abs=0.2)

    fin.set_review(path, 1, "ok")
    fin.set_review(path, 2, "ok")
    assert fin.default_finish_targets(path) == [1, 2]
    settings = SimpleNamespace(openai_api_key="", openai_transcription_model="w")
    # 1번은 대제목을 합치기로 골랐고(✓ 완성 + 대제목), 2번은 기본(안 넣음)
    cp.update_state(path, lambda st: st["results"].setdefault("1", {}).update({"title_choice": True}))
    queued = fin.queue_finish(path, [1, 2], settings, None)
    assert queued == [1, 2]
    deadline = time.time() + 120
    while time.time() < deadline:
        res = cp.read_state(path)["results"]
        if all(res.get(k, {}).get("status") in ("done", "error") for k in ("1", "2")):
            break
        time.sleep(0.5)
    res = cp.read_state(path)["results"]
    assert res["1"]["status"] == "done", res["1"].get("error")
    assert res["2"]["status"] == "done", res["2"].get("error")
    assert res["1"]["subtitles"] >= 1 and res["1"]["title"] and res["1"]["cta"]
    assert res["2"]["title"] is False  # 대제목 안 넣음이 기본
    out1 = path / res["1"]["file"]
    assert out1.name == "001_3만원_창문_혁명_손_안_대고.mp4"
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(out1)],
                                      capture_output=True, text=True).stdout)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1080, 1920) and any(s["codec_type"] == "audio" for s in probe["streams"])
    assert fin.probe(path / res["2"]["file"])[0] == pytest.approx(4.0, abs=0.3)
    kit = (path / res["1"]["kit"]).read_text(encoding="utf-8")
    assert "https://link.coupang.com/a/xyz" in kit and fin.PARTNERS_NOTICE in kit and "합성된 콘텐츠" in kit
    assert "■ 고정 댓글" in kit and res["1"]["loop"] is True  # 기본 = 무한 루프 마감
    csv_text = (path / "final" / "업로드목록.csv").read_text(encoding="utf-8-sig")
    assert "001" in csv_text and "002" in csv_text
    # 이미 마감됐으면 다시 고르지 않음, 클립이 바뀌면 stale
    assert fin.default_finish_targets(path) == []
    time.sleep(1.1)
    _make_clip(path / "inbox" / "001_리뷰.mp4", 3.5)
    assert fin.list_videos(path)["videos"][0]["result"].get("stale") is True
    assert fin.default_finish_targets(path) == [1]


def test_regen_request_and_checks(outputs: Path):
    st = cp.create_campaign(outputs, "x")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    pl.write_plan(path, pl.parse_plan_text(PLAN_TEXT))
    assert fin.regen_request_text(path) == ""
    fin.set_review(path, 2, "reject", "영어로 말함")
    fin.set_review(path, 1, "fix")
    text = fin.regen_request_text(path)
    assert "002번 (언박싱) 다시 생성: 영어로 말함" in text and "상자 열자마자" in text and "001번" in text
    with pytest.raises(ValueError):
        fin.set_review(path, 1, "maybe")
    assert fin.subtitle_span({"speech_start": 0.5, "speech_end": 9.0}, 12.0) == (0.5, 9.15)
    assert fin.subtitle_span(None, 10.0) == (0.3, 9.6)


def test_clean_coupang_url_and_untrusted_transcript(outputs: Path):
    u = "coupang.com/vp/products/8059305636?itemId=22634008744&vendorItemId=89675279396&sourceType=srp_product_ads&clickEventId=e1&q=%EB%B8%94"
    assert pl.clean_coupang_url(u) == "https://www.coupang.com/vp/products/8059305636?itemId=22634008744&vendorItemId=89675279396"
    assert pl.clean_coupang_url("https://link.coupang.com/a/xyz") == "https://link.coupang.com/a/xyz"
    st = cp.create_campaign(outputs, "라디오")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    tamil = {"text": "குசுவை வரட்றடைனேன்", "language": "tamil", "segments": []}
    assert "குசுவை" not in pl.build_brief(path, cp.read_state(path), None, tamil, 5)
    assert "hello there" in pl.build_brief(path, cp.read_state(path), None, {"text": "hello there", "language": "english"}, 5)


# ---------------------------------------------------------------------------
# 앱 안 기획·생성 (가짜 Higgsfield / 가짜 GPT / 가짜 TTS)
# ---------------------------------------------------------------------------
from app.production.pricing import PricingConfig
from app.shopping import generator as gen
from app.shopping import planner
from app.shopping import tasks as tk


def _cfg():
    return PricingConfig.model_validate({"models": {
        "grok_video_v15_lite": {"durations": {"5": 5}},
        "veo3_1_lite": {"durations": {"4": None, "6": None, "8": 10}},
        "kling_o3_flf": {"durations": {"5": 7, "10": 12}},
        "seedance_2_5": {"durations": {"15": None}},
    }})


def test_segment_plan_and_estimate():
    cfg = _cfg()
    assert gen.segment_plan("grok_video_v15_lite", cfg) == [5, 5, 5]
    assert gen.segment_plan("kling_o3_flf", cfg) == [15]  # 15초 한 번에
    assert gen.segment_plan("seedance_2_5", cfg) == [15]
    # 확인된 가격 (영상 + 시작 장면 이미지 2)
    e = gen.estimate("grok_video_v15_lite", 3, cfg)
    assert e["per_video"] == 17 and e["total"] == 51 and not e["unknown"]
    assert gen.estimate("kling_o3_flf", 2, cfg)["per_video"] == 20.75
    assert gen.estimate("veo3_1_lite", 1, cfg)["per_video"] == 26
    assert gen.estimate("seedance_2_5", 1, cfg)["per_video"] == 107
    assert gen.DEFAULT_MODEL == "kling_o3_flf"
    assert [m["id"] for m in gen.models_with_estimates(3, cfg)][0] == "kling_o3_flf"  # 기본 = Kling O3 Standard
    # 요금표에만 있는 모델은 요금표 값
    assert gen.segment_credits("minimax_h3", 5, PricingConfig.model_validate({"models": {"minimax_h3": {"durations": {"5": 10}}}})) == 10
    # 장면 3개를 조각 2개에 나눠 담기
    s = gen._shots_for_segments([{"image": "a", "motion": "m1"}, {"motion": "m2"}, {"motion": "m3"}], 2)
    assert len(s) == 2 and "m1" in s[0]["motion"] and "m3" in s[1]["motion"]


def test_distribute_formats():
    assert planner.distribute_formats(5, True, ["시연", "추천"]) == ["가이드형", "시연", "추천", "리뷰", "언박싱"]
    assert planner.distribute_formats(3, False, None) == ["시연", "추천", "리뷰"]
    assert planner.distribute_formats(7, False, None)[5:] == ["시연", "추천"]


def test_make_plan_with_fake_gpt(outputs: Path):
    st = cp.create_campaign(outputs, "라디오")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    gd.set_guide(path, {"url": "https://youtu.be/x", "title": "g"})
    (path / "guide" / "analysis.json").write_text(json.dumps({"hook": {"type": "결과 먼저"}, "recommended_formats": ["ASMR"]}), encoding="utf-8")
    prompts = []

    class A:
        def __init__(self, *a):
            pass

        def analyze(self, prompt):
            prompts.append(prompt)
            return {"videos": [{"index": 9, "format": "x", "title": f"t{i}", "thumbnail_text": "a / b", "spoken_lines": ["대사"],
                                "shots": [{"image": "i", "motion": "m", "sound": "s"}] * 3} for i in range(5)]}

    plan = planner.make_plan(path, SimpleNamespace(openai_api_key="k", openai_analysis_model="m"), A, 3)
    assert [v["format"] for v in plan["videos"]] == ["가이드형", "ASMR", "시연"]
    assert [v["index"] for v in plan["videos"]] == [1, 2, 3]
    assert plan["videos"][1]["spoken_lines"] == []  # ASMR 은 대사 없음
    assert plan["videos"][0]["shots"][0]["motion"] == "m"
    assert "지어내지 말 것" in prompts[0] and "가이드형" in prompts[0]
    assert "반드시 3개" in prompts[0]

    # AI 가 3편 요청에 1편만 돌려줌 → 빠진 편은 한 편씩 다시 요청해서 3편 채움
    calls = []

    class Lazy:
        def __init__(self, *a):
            pass

        def analyze(self, prompt):
            calls.append(prompt)
            import re as _re
            first = int(_re.search(r"- index (\d+):", prompt).group(1))
            return {"videos": [{"index": first, "title": f"t{first}", "thumbnail_text": "a / b", "spoken_lines": ["대사"]}]}

    plan2 = planner.make_plan(path, SimpleNamespace(openai_api_key="k", openai_analysis_model="m"), Lazy, 3)
    assert [v["index"] for v in plan2["videos"]] == [1, 2, 3] and [v["title"] for v in plan2["videos"]] == ["t1", "t2", "t3"]
    assert len(calls) == 3  # 3편 한 번 + 빠진 2·3번 한 편씩

    class Empty:
        def __init__(self, *a):
            pass

        def analyze(self, prompt):
            return {"videos": []}

    with pytest.raises(ValueError):
        planner.make_plan(path, SimpleNamespace(openai_api_key="k", openai_analysis_model="m"), Empty, 3)


def test_task_runner_progress(outputs: Path):
    st = cp.create_campaign(outputs, "x")
    path = cp.campaign_dir(outputs, st["campaign_id"])

    def work(prog):
        prog.step(0, "하나")
        prog.step(1, "둘")
        return "끝"

    assert tk.start_task(path, "demo", ["a", "b"], work)
    for _ in range(100):
        t = cp.read_state(path)["tasks"]["demo"]
        if t["status"] != "running":
            break
        time.sleep(0.05)
    assert t["status"] == "done" and t["message"] == "끝" and all(s["status"] == "done" for s in t["steps"])

    def boom(prog):
        prog.step(0)
        raise RuntimeError("터짐")

    tk.start_task(path, "bad", ["a"], boom)
    for _ in range(100):
        t = cp.read_state(path)["tasks"]["bad"]
        if t["status"] != "running":
            break
        time.sleep(0.05)
    assert t["status"] == "error" and "터짐" in t["error"] and t["steps"][0]["status"] == "error"


class FakeDeps(gen.Deps):
    def __init__(self, tmp: Path):
        self.calls = []
        self.tmp = tmp

    def generate(self, job_type, prompt, **kw):
        self.calls.append((job_type, prompt, kw))
        return f"fake://{job_type}/{len(self.calls)}/{kw.get('duration', 0)}"

    def download(self, url, dest):
        _, kind, n, dur = url.split("/")[-4:] if url.count("/") >= 4 else ("", "", "", "")
        if "nano_banana" in url:
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=orange:s=720x1280", "-frames:v", "1", str(dest)], capture_output=True, check=True)
        else:
            d = int(url.rsplit("/", 1)[1]) or 5
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"testsrc2=size=720x1280:rate=30:duration={d}",
                            "-f", "lavfi", "-i", f"sine=frequency=300:duration={d}", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest)],
                           capture_output=True, check=True)

    def tts(self, settings, project_dir, text, out_wav):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=800:duration=3", str(out_wav)], capture_output=True, check=True)
        return 3.0


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg 필요")
def test_generate_one_grok_tts_and_asmr(outputs: Path, monkeypatch):
    monkeypatch.setattr("app.production.pricing.load_pricing", lambda root: _cfg())
    st = cp.create_campaign(outputs, "라디오")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    for n in ("a.jpg", "b.jpg"):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=brown:s=400x400", "-frames:v", "1", str(path / "product" / "images" / n)], capture_output=True, check=True)
    pl.write_plan(path, pl.normalize_plan({"videos": [
        {"index": 1, "format": "시연", "spoken_lines": ["노브 돌리면 라디오"], "shots": [{"image": "desk", "motion": "turn knob", "sound": "click"}] * 3},
        {"index": 2, "format": "ASMR", "spoken_lines": [], "shots": [{"image": "macro", "motion": "dial", "sound": "static"}] * 3},
    ]}))
    (path / "inbox" / "001_예전.mp4").write_bytes(b"old")
    deps = FakeDeps(path)
    out = gen.generate_one(path, 1, "grok_video_v15_lite", SimpleNamespace(), deps)
    assert out["segments"] == [5, 5, 5] and out["credits"] == 17
    kinds = [c[0] for c in deps.calls]
    assert kinds == ["nano_banana_pro", "grok_video_v15_lite", "grok_video_v15_lite", "grok_video_v15_lite"]
    # 시작 장면은 상품 사진을 레퍼런스로, 2·3번째 조각은 앞 조각 마지막 장면에서 시작
    assert len(deps.calls[0][2]["reference_images"]) == 2
    assert deps.calls[1][2]["start_image"].name == "start.png" and deps.calls[2][2]["start_image"].name == "seg_1_last.png"
    assert "No speech" in deps.calls[1][1] and "No text" in deps.calls[1][1]
    # 무한 루프: 마지막 조각은 첫 화면 구도로 돌아오게 (Grok 은 끝 장면 지정 불가 → 프롬프트로만)
    assert "returning to the same framing" in deps.calls[3][1] and "end_image" not in deps.calls[3][2]
    assert "returning to the same framing" not in deps.calls[1][1]
    dest = path / "inbox" / "001_시연.mp4"
    assert dest.exists() and not (path / "inbox" / "001_예전.mp4").exists()
    assert (path / "gen" / "001" / "replaced" / "001_예전.mp4").exists()
    assert fin.probe(dest)[0] == pytest.approx(15.0, abs=0.3) and fin.probe(dest)[1]
    chk = cp.read_state(path)["results"]["1"]["check"]
    assert chk["speech_start"] == 0.4 and chk["speech_end"] == 3.4  # 자막 시간 = 앱 음성 구간
    assert chk["parts_sig"] == fin.parts_sig([dest])
    # ASMR: TTS 없이 모델 소리 그대로, 🔧 사유가 프롬프트에 반영
    deps2 = FakeDeps(path)
    gen.generate_one(path, 2, "grok_video_v15_lite", SimpleNamespace(), deps2, fix={"reasons": ["product"], "note": "다이얼 모양"})
    assert "Keep the product EXACTLY" in deps2.calls[0][1] and "다이얼 모양" in deps2.calls[1][1]
    assert "speech_start" not in cp.read_state(path)["results"]["2"]["check"]
    # 마감할 때 앱 음성 구간에 맞춰 자막 (받아쓰기 없이)
    fin.set_review(path, 1, "ok")
    fin.queue_finish(path, [1], SimpleNamespace(openai_api_key="", openai_transcription_model="w"), None)
    for _ in range(240):
        r = cp.read_state(path)["results"]["1"]
        if r.get("status") in ("done", "error"):
            break
        time.sleep(0.5)
    assert r["status"] == "done", r.get("error")


def test_native_speech_prompt_and_queue_visible(outputs: Path):
    p = gen.video_prompt("라디오", {"motion": "m"}, "이거 진짜 예뻐요", True)
    assert 'Spoken line (Korean, verbatim): "이거 진짜 예뻐요"' in p and "KOREAN ONLY" in p
    st = {"gen": {"1": {"status": "running"}}}
    assert gen.visible_gen(st, "nope")["1"]["status"] == "error"


def test_loop_and_callouts(outputs: Path):
    # 끝 장면 지정 가능 모델
    assert gen.supports_end_frame("kling_o3_flf") and gen.supports_end_frame("seedance_2_5") and not gen.supports_end_frame("grok_video_v15_lite")
    # CTA: 루프면 중간, 아니면 마지막
    assert fin.cta_window(15.0, 3.0, False) == (12.0, 15.0)
    st, en = fin.cta_window(15.0, 3.0, True)
    assert st == pytest.approx(6.75) and en == pytest.approx(9.75)
    times = fin.callout_times(3, 15.0)
    assert len(times) == 3 and times[0][0] == 0.8 and all(b - a <= 1.8 + 1e-6 for a, b in times) and times[-1][1] < 15.0
    # 기획: 포인트 자막 정리·편집, 루프 규칙이 프롬프트에
    v = pl.normalize_video({"index": 1, "callouts": ["#FM·AM·SW", "LED 손전등", "USB 충전", "넷째"]}, 1)
    assert v["callouts"] == ["FM·AM·SW", "LED 손전등", "USB 충전"]
    c = cp.create_campaign(outputs, "라디오")
    path = cp.campaign_dir(outputs, c["campaign_id"])
    pl.write_plan(path, pl.normalize_plan({"videos": [{"index": 1, "format": "시연", "thumbnail_text": "캠핑 / 필수템", "spoken_lines": ["이거 하나면 돼요"],
                                                        "callouts": ["블루투스"]}]}))
    pl.update_video(path, 1, {"callouts": "FM·AM·SW, LED 손전등"})
    assert pl.read_plan(path)["videos"][0]["callouts"] == ["FM·AM·SW", "LED 손전등"]
    from app.shopping import planner

    state = cp.read_state(path)
    assert "반쪽 문장" in planner.build_prompt(state, None, ["시연"], 1)
    cp.update_state(path, lambda s: s["template"].update({"loop": False}))
    assert "반쪽 문장" not in planner.build_prompt(cp.read_state(path), None, ["시연"], 1)
    assert '"callouts"' in planner.build_prompt(cp.read_state(path), None, ["시연"], 1)
    if not HAS_FFMPEG:
        return
    # 실제 마감: 루프 + 포인트 자막
    cp.update_state(path, lambda s: s["template"].update({"loop": True}))
    _make_clip(path / "inbox" / "001_시연.mp4", 4.0)
    fin.set_review(path, 1, "ok")
    fin.queue_finish(path, [1], SimpleNamespace(openai_api_key="", openai_transcription_model="w"), None)
    for _ in range(240):
        r = cp.read_state(path)["results"].get("1", {})
        if r.get("status") in ("done", "error"):
            break
        time.sleep(0.5)
    assert r["status"] == "done", r.get("error")
    assert r["callouts"] == 2 and r["loop"] is True
    assert fin.probe(path / r["file"])[0] == pytest.approx(4.0, abs=0.3)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg 필요")
def test_kling_default_one_take_loop_and_model_migration(outputs: Path, monkeypatch):
    monkeypatch.setattr("app.production.pricing.load_pricing", lambda root: _cfg())
    st = cp.create_campaign(outputs, "라디오")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    assert cp.read_state(path)["gen_settings"]["model"] == "kling_o3_flf"
    # 예전에 저장된 Grok 기본값(직접 고른 게 아님) → 새 기본 Kling 으로 따라감
    cp.update_state(path, lambda s: s["gen_settings"].update({"model": "grok_video_v15_lite", "model_chosen": False}))
    assert cp.read_state(path)["gen_settings"]["model"] == "kling_o3_flf"
    # 직접 고른 모델은 유지
    cp.update_state(path, lambda s: s["gen_settings"].update({"model": "grok_video_v15_lite", "model_chosen": True}))
    assert cp.read_state(path)["gen_settings"]["model"] == "grok_video_v15_lite"

    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=brown:s=400x400", "-frames:v", "1", str(path / "product" / "images" / "a.jpg")], capture_output=True, check=True)
    pl.write_plan(path, pl.normalize_plan({"videos": [
        {"index": 1, "format": "시연", "spoken_lines": ["노브 돌리면 라디오"], "shots": [{"image": "desk", "motion": "turn knob", "sound": "click"}] * 3}]}))
    deps = FakeDeps(path)
    out = gen.generate_one(path, 1, "kling_o3_flf", SimpleNamespace(), deps)
    assert out["segments"] == [15] and out["credits"] == 20.75
    assert [c[0] for c in deps.calls] == ["nano_banana_pro", "kling_o3_flf"]
    kw = deps.calls[1][2]
    # 15초 그대로(요금표로 자르지 않음) + 무한 루프 끝 장면 = 첫 장면
    assert kw["duration"] == 15 and kw["exact_duration"] is True
    assert kw["start_image"].name == "start.png" and kw["end_image"].name == "start.png"
    assert fin.probe(path / "inbox" / "001_시연.mp4")[0] == pytest.approx(15.0, abs=0.3)


def test_link_lookup_tiktok_youtube_and_failure():
    from app.shopping import lookup as lk

    info = {"id": "7301", "webpage_url": "https://www.tiktok.com/@a/video/7301", "title": "This mini sealer is genius #amazonfinds",
            "uploader": "finds", "thumbnail": "https://t/x.jpg", "upload_date": "20261110", "duration": 21.4,
            "view_count": 2000000, "channel_follower_count": 50000, "description": "Mini heat sealer for chip bags", "tags": ["sealer"]}
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return 0, json.dumps(info), ""

    class FakeGPT:
        def __init__(self):
            self.prompts = []

        def analyze(self, prompt):
            self.prompts.append(prompt)
            return {"products": [{"name_ko": "미니 비닐 실링기", "keyword_ko": "미니 실링기", "keyword_en": "mini heat sealer", "confidence": 0.9},
                                 {"name_ko": ""}], "note": ""}

    gpt = FakeGPT()
    settings = SimpleNamespace(youtube_api_key="", openai_api_key="k", openai_analysis_model="m", yt_dlp_binary="yt-dlp")
    out = lk.lookup("www.tiktok.com/@a/video/7301", settings, None, lambda k, m: gpt, runner=runner)
    c = out["candidate"]
    assert calls[0][:3] == ["yt-dlp", "-J", "--skip-download"] and calls[0][-1].startswith("https://")
    assert c["source"] == "tiktok" and c["upload_date"] == "2026-11-10" and c["duration_seconds"] == 21 and c["vs_ratio"] == 40.0
    assert c["views_per_day"] > 0 and "Mini heat sealer" in gpt.prompts[0]
    assert out["products"] == [{"name_ko": "미니 비닐 실링기", "keyword_ko": "미니 실링기", "keyword_en": "mini heat sealer", "confidence": 0.9}]
    # 가이드로 저장할 때 출처·설명이 남음
    g = gd.guide_from_candidate(c)
    assert g["source"] == "tiktok" and g["description"].startswith("Mini")

    # 유튜브: API 숫자 + yt-dlp 설명
    class FakeYT:
        def get_direct(self, url):
            return SimpleNamespace(model_dump=lambda: {"video_id": "abc", "url": url, "title": "Kitchen gadgets", "channel_id": "c", "channel_name": "ch",
                                                       "thumbnail_url": "t", "upload_date": "2026-11-01T00:00:00Z", "duration_seconds": 30,
                                                       "view_count": 900000, "subscriber_count": 30000, "source_type": "direct"})
    s2 = SimpleNamespace(youtube_api_key="y", openai_api_key="", openai_analysis_model="m", yt_dlp_binary="yt-dlp")
    out2 = lk.lookup("https://youtu.be/abc", s2, lambda k: FakeYT(), None, runner=runner)
    assert out2["candidate"]["view_count"] == 900000 and out2["candidate"]["vs_ratio"] == 30.0
    assert out2["candidate"]["description"] == "Mini heat sealer for chip bags"
    assert any("OpenAI" in w for w in out2["warnings"]) and out2["products"] == []

    # 못 읽는 릴스: 최소 정보 + 안내
    out3 = lk.lookup("https://www.instagram.com/reel/xyz", settings, None, lambda k, m: gpt, runner=lambda cmd: (1, "", "login required"))
    assert out3["candidate"]["source"] == "instagram" and out3["products"] == [] and "로그인" in out3["warnings"][0]
    with pytest.raises(ValueError):
        lk.lookup("그냥 글자", settings, None, None, runner=runner)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg 필요")
def test_replicate_cuts_analysis_plan_generate_finish(outputs: Path, monkeypatch, tmp_path: Path):
    from app.shopping import cuts as ct

    monkeypatch.setattr("app.production.pricing.load_pricing", lambda root: _cfg())
    st = cp.create_campaign(outputs, "온수기")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    gd.set_guide(path, {"url": "https://youtu.be/abc", "title": "hit"})
    # 1) 컷 분석: 3컷(2.5/3/4초) 영상을 '받은' 것처럼 → 컷 경계 감지 + 그림 분석(가짜) → 영상·프레임 삭제
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=360x640:d=2.5", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=3",
                    "-f", "lavfi", "-i", "color=c=green:s=360x640:d=4", "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1[v]", "-map", "[v]", "-r", "30", str(src)],
                   check=True, capture_output=True)

    def runner(cmd):
        out = Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4"))
        shutil.copy2(src, out)
        return 0, "", ""

    class FakeVision:
        def __init__(self, *a):
            pass

        def analyze_images(self, prompt, images):
            assert len(images) == 3 and "정확히 3개" in prompt
            return {"cuts": [{"screen": "손으로 제품 가리킴", "camera": "와이드", "action": "가리킴", "role": "훅", "speech": "놀람"},
                             {"screen": "물 붓기", "camera": "클로즈업", "action": "붓기", "role": "시연", "speech": ""},
                             {"screen": "가방에 넣기", "camera": "고정", "action": "넣기", "role": "혜택", "speech": "휴대"}]}

    settings = SimpleNamespace(yt_dlp_binary="yt-dlp", openai_api_key="k", openai_analysis_model="m")
    cuts, length, note = ct.analyze_cuts(path, settings, {"segments": [{"start": 0.2, "end": 2.0, "text": "wow"}]}, {"product": {"name_ko": "온수기"}},
                                         vision_factory=FakeVision, runner=runner)
    assert [round(c["seconds"], 1) for c in cuts] == [2.5, 3.0, 4.0] and length == pytest.approx(9.5, abs=0.1) and note == ""
    assert cuts[0]["role"] == "훅" and cuts[1]["speech"] == "" and cuts[0]["t0"] == 0.0
    assert not (path / "guide" / "_cut_tmp").exists()  # 받은 임시 파일은 지움
    # 📦 참고용 분리 저장: 원본 · 화면만 · 컷 조각 · 원본 자막 (+ reference.json)
    ref = path / "guide" / "reference"
    assert (ref / "original.mp4").exists() and (ref / "video_only.mp4").exists() and (ref / "subtitles_original.srt").exists()
    assert cuts[0]["clip"] == "guide/reference/cuts/cut_01.mp4" and (path / cuts[2]["clip"]).exists()
    assert cuts[0]["speech_original"] == "wow" and json.loads((ref / "reference.json").read_text(encoding="utf-8"))["files"]["original"]
    gd.save_cuts(path, cuts, length)
    assert "컷 구성 (3컷" in (path / "guide" / "analysis.md").read_text(encoding="utf-8")

    # 2) 복제형 기획: 컷 수·길이·역할은 가이드 그대로, 말 없는 컷은 대사 비움, 편마다 다른 상황
    prompts = []

    class GPT:
        def __init__(self, *a):
            pass

        def analyze(self, prompt):
            prompts.append(prompt)
            return {"title": "t", "thumbnail_text": "3초 온수 / 휴대용", "callouts": ["3초 가열"],
                    "cuts": [{"line": "이거 보세요\\n진짜 빨라요", "image": "wide", "motion": "point"},
                             {"line": "말하면 안 되는 컷", "image": "pour", "motion": "pour"},
                             {"line": "가방에 쏙 들어가서 매일 들고 다니는 게 바로", "image": "bag", "motion": "bag"}]}

    plan = planner.make_plan(path, settings, GPT, 2)
    v1, v2 = plan["videos"]
    assert plan["mode"] == "replicate" and v1["format"] == "복제형" and len(v1["cuts"]) == 3
    assert [c["seconds"] for c in v1["cuts"]] == pytest.approx([2.5, 3.0, 4.0], abs=0.05) and v1["cuts"][1]["line"] == "" and v1["cuts"][0]["line"] == "이거 보세요 진짜 빨라요"
    assert v1["spoken_lines"] == ["이거 보세요 진짜 빨라요", "가방에 쏙 들어가서 매일 들고 다니는 게 바로"]
    assert "컷 1 · 2.5초" in prompts[0] and "컷 2 · 3.0초" in prompts[0] and "반쪽 문장" in prompts[0] and "1/2편" in prompts[0] and "2/2편" in prompts[1]
    assert "이미 쓴 첫 대사" in prompts[1]
    # 컷별 대사 고치기
    pl.update_video(path, 1, {"cut_lines": ["새 첫 대사", None, "끝 대사"]})
    assert pl.read_plan(path)["videos"][0]["spoken_lines"] == ["새 첫 대사", "끝 대사"]

    # 3) 컷별 생성: Kling 은 컷 길이 그대로(3초 미만은 3초로 만들고 잘라 씀) + 마지막 컷 끝 = 첫 장면 + 컷별 음성
    est = gen.estimate_cuts("kling_o3_flf", pl.read_plan(path)["videos"][0]["cuts"], 2)
    assert est["segments"] == [3, 3, 4] and est["per_video"] == 3 * 2 + 10 * 1.25 and est["total"] == 37.0
    assert gen.estimate_cuts("veo3_1_lite", v1["cuts"], 1)["unsupported"] is True
    for n in ("a.jpg",):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=white:s=400x400", "-frames:v", "1", str(path / "product" / "images" / n)], capture_output=True, check=True)
    deps = FakeDeps(path)
    out = gen.generate_one(path, 1, "kling_o3_flf", SimpleNamespace(), deps)
    kinds = [c[0] for c in deps.calls]
    assert kinds == ["nano_banana_pro", "kling_o3_flf"] * 3 and out["cuts"] == 3 and out["credits"] == 18.5
    vids = [c for c in deps.calls if c[0] == "kling_o3_flf"]
    assert [c[2]["duration"] for c in vids] == [3, 3, 4] and all(c[2]["exact_duration"] for c in vids)
    assert vids[2][2]["end_image"].name == "cut_1_start.png" and "end_image" not in vids[0][2]
    names = sorted(p.name for p in (path / "inbox").glob("001_*"))
    assert names == ["001_복제형_p1.mp4", "001_복제형_p2.mp4", "001_복제형_p3.mp4"]
    # 컷1: 대사 3초 → 2.5초 컷이 3.45초로 늘어남, 컷2: 말 없음 → 3초로 만든 걸 3.0초, 컷3: 4초
    lens = [fin.probe(path / "inbox" / n)[0] for n in names]
    assert lens[0] == pytest.approx(3.45, abs=0.15) and lens[1] == pytest.approx(3.0, abs=0.15) and lens[2] == pytest.approx(4.0, abs=0.15)
    chk = cp.read_state(path)["results"]["1"]["check"]
    assert [c["text"] for c in chk["cues"]] == ["새 첫 대사", "끝 대사"] and chk["cues"][1]["start"] == pytest.approx(lens[0] + lens[1] + 0.15, abs=0.15)
    work = path / "gen" / "001"
    assert all((work / f"cut_{k}.mp4").exists() and (work / f"cut_{k}_start.png").exists() for k in (1, 2, 3))  # ⑨ 씬에서 씀
    assert (work / "cut_1_voice.wav").exists() and not (work / "cut_2_voice.wav").exists() and (work / "preview.mp4").exists()
    lv = fin.list_videos(path)["videos"][0]
    assert len(lv["parts"]) == 3 and lv["preview"] == "gen/001/preview.mp4" and lv["callouts"] == ["3초 가열"] and len(lv["cuts"]) == 3
    # 4) 마감: 컷별 음성 구간에 자막
    fin.set_review(path, 1, "ok")
    fin.queue_finish(path, [1], SimpleNamespace(openai_api_key="", openai_transcription_model="w"), None)
    for _ in range(240):
        r = cp.read_state(path)["results"]["1"]
        if r.get("status") in ("done", "error"):
            break
        time.sleep(0.5)
    assert r["status"] == "done", r.get("error")
    assert r["subtitles"] >= 2 and fin.probe(path / r["file"])[0] == pytest.approx(sum(lens), abs=0.3)
    # 5) ⑨ 다듬기: short_auto 프로젝트로 → 클립 1~3 = 씬 1~3, 나레이션·음성·시작 장면·지문, 대제목은 채워 두고 꺼 둠
    from datetime import datetime as _dt
    from app.shopping.studio_export import export_to_project

    info = export_to_project(path, outputs, 1, now=_dt(2026, 11, 15, 4, 0))
    proj = outputs / info["project_id"]
    assert info["project_id"].startswith("261115_0400") and info["scenes"] == 3 and (proj / "project.json").exists()
    scenes = json.loads((proj / "video_scenes.json").read_text(encoding="utf-8"))
    assert [s["narration"] for s in scenes] == ["새 첫 대사", "", "끝 대사"]
    assert all((proj / "scenes" / f"scene_{i:02d}_video.mp4").exists() and (proj / "scenes" / f"scene_{i:02d}_start.png").exists() for i in (1, 2, 3))
    assert (proj / "scenes" / "scene_01_voice.wav").exists() and not (proj / "scenes" / "scene_02_voice.wav").exists()
    assert scenes[0]["voice_sig"] and scenes[0]["character_action"] == "wide" and scenes[2]["camera_action"] == "bag"
    # 🎙️ 씬 길이 = 나레이션 + 여백 (말 없는 씬 2는 클립 길이)
    exp = [float(s["voice_duration"]) + 0.35 if s.get("voice_duration") else float(s["target_duration"]) for s in scenes]
    assert scenes[0]["end"] == pytest.approx(exp[0], abs=0.05) and scenes[2]["end"] == pytest.approx(sum(exp), abs=0.1)
    assert scenes[0]["target_duration"] <= lens[0] + 0.2
    script = (proj / "final_script.md").read_text(encoding="utf-8")
    assert script.count("씬 ") >= 3 and "새 첫 대사" in script
    merge = json.loads((proj / "merge_settings.json").read_text(encoding="utf-8"))
    assert merge["title"]["enabled"] is False and [ln["text"] for ln in merge["title"]["lines"]] == ["3초 온수", "휴대용"]
    assert fin.list_videos(path)["videos"][0]["studio"]["project_id"] == info["project_id"]
    from app.production.service import get_production_state

    ps = get_production_state(proj, info["project_id"])  # 스튜디오가 읽는 상태가 그대로 열리는지
    assert len(ps.video_scenes) == 3 and ps.video_scenes[0].narration == "새 첫 대사"
    # 같은 분에 한 번 더 → 다음 분 이름으로
    assert export_to_project(path, outputs, 1, now=_dt(2026, 11, 15, 4, 0))["project_id"].startswith("261115_0401")

    # 6) 🧬 기획 → 프로젝트 (영상 만들기 전): 씬마다 원본 대표 장면(참고) · 제품 행동 · 카메라 · 배경 · 원본 자막 참고
    assert all((path / c["frame"]).exists() for c in cuts)  # 컷 대표 장면은 참고용으로 남음
    assert "sound" in cuts[0] and cuts[0]["sound"]["speech"] is True
    plan_now = pl.read_plan(path)
    plan_now["videos"][0]["cuts"][0].update({"action_ko": "손가락이 버튼을 누름", "camera_ko": "탑다운 클로즈업", "background_ko": "원룸 책상", "screen_text": "3초 온수"})
    pl.write_plan(path, plan_now)
    from app.shopping.studio_export import export_plan_to_project

    pinfo = export_plan_to_project(path, outputs, 1, settings=None, now=_dt(2026, 11, 15, 5, 0))
    pp = outputs / pinfo["project_id"]
    assert pinfo["mode"] == "plan" and pinfo["scenes"] == 3
    ps_raw = json.loads((pp / "video_scenes.json").read_text(encoding="utf-8"))
    s1 = ps_raw[0]
    assert s1["character_action"] == "손가락이 버튼을 누름" and s1["camera_action"] == "탑다운 클로즈업" and s1["background"] == "원룸 책상"
    assert s1["guide_text"]["ours"] == "3초 온수" and s1["guide_text"]["role"] == "훅" and s1["ref_role"] == "composition"
    assert s1["video_duration"] == pytest.approx(2.53, abs=0.05) and s1["narration"] == "새 첫 대사" and s1["use_protagonist"] is False
    assert all((pp / "scenes" / f"scene_{i:02d}_guide.jpg").exists() and (pp / "scenes" / f"scene_{i:02d}_ref.png").exists() for i in (1, 2, 3))
    assert (pp / "scenes" / "prodref_a.jpg").exists() and not (pp / "scenes" / "scene_01_video.mp4").exists()
    ps2 = get_production_state(pp, pinfo["project_id"])
    v1 = ps2.video_scenes[0]
    assert v1.guide_clip_url and v1.guide_clip_url.endswith("scene_01_guide.mp4") and v1.guide_text["speech_original"] == "wow"
    assert v1.guide_frame_url.endswith("scene_01_guide.jpg") and v1.ref_role == "composition" and v1.background == "원룸 책상" and v1.skip is False

    # 시작 이미지: 참고 이미지(구도) + 상품 사진 + '공간·손은 새로' 지시
    from app.production import service as psvc

    seen = {}

    def fake_run(**kw):
        seen.update(kw)
        raise RuntimeError("stop")

    monkeypatch.setattr(psvc, "_run_higgsfield_generate", fake_run)
    with pytest.raises(RuntimeError):
        psvc.generate_scene_image_for_project(pp, 1, SimpleNamespace(openai_api_key=""), model_name="nano_banana_pro")
    refs = [Path(x).name for x in seen["reference_images"]]
    assert refs[0] == "scene_01_ref.png" and "prodref_a.jpg" in refs
    assert seen["prompt"].startswith("Reference image 1 is a LAYOUT GUIDE ONLY") and "Background: 원룸 책상" in seen["prompt"] and "NOT a collage" in seen["prompt"]
    assert "protagonist" not in seen["prompt"]
    # Kling: 씬 길이에 맞춰 1초 단위 (3~15초), 다른 모델은 요금표대로
    assert psvc.exact_clip_seconds("kling_o3_flf", 3.6) == 4 and psvc.exact_clip_seconds("kling_o3_flf", 1.2) == 3
    assert psvc.exact_clip_seconds("kling_o3_flf", 22) == 15 and psvc.exact_clip_seconds("grok_video_v15_lite", 3.6) == 4 and psvc.exact_clip_seconds("veo3_1_lite", 3.6) is None

    # 📝 기획 1편 → SHORTS_AUTO 씬 대본 (최종 대본 섹션) → [씬 일괄 적용] 뒤 원본 컷 정보 붙이기
    from app.projects.service import create_project as _cp, read_project as _rp
    from app.scripts.files import read_script_state
    from app.production.structured_scenes import load_structured_scenes
    from app.shopping.studio_export import attach_shop_meta, plan_to_script

    home = _cp(outputs, "주방", "261115_1700", kind="shop")
    sinfo = plan_to_script(path, outputs, 1, project_id=home.project_id)
    hp = outputs / home.project_id
    assert sinfo == {**sinfo, "project_id": home.project_id, "mode": "script", "scenes": 3}
    st_script = read_script_state(hp).final_script or ""
    assert "새 첫 대사" in st_script and "손가락이 버튼을 누름" in st_script and "원룸 책상" in st_script
    assert not (hp / "video_scenes.json").exists()  # 씬 카드는 아직 (대본 보고 고친 뒤 일괄 적용)
    assert _rp(outputs, home.project_id).generated_files["final_script"] == "final_script.md"
    built = [{"scene_id": s.scene_number, "narration": s.narration, "title": s.title} for s in load_structured_scenes(hp)]
    assert len(built) == 3
    (hp / "video_scenes.json").write_text(json.dumps(built, ensure_ascii=False), encoding="utf-8")
    assert attach_shop_meta(hp) == 3
    got = json.loads((hp / "video_scenes.json").read_text(encoding="utf-8"))
    assert got[0]["guide_text"]["ours"] == "3초 온수" and got[0]["background"] == "원룸 책상" and got[0]["use_protagonist"] is False
    assert got[0]["emphasis"]["text"] == "3초 온수" and got[0]["ref_role"] == "composition"
    assert (hp / "scenes" / "scene_01_guide.jpg").exists() and (hp / "scenes" / "scene_01_guide.mp4").exists() and (hp / "scenes" / "prodref_a.jpg").exists()
    # 새 쇼츠 프로젝트로
    other = plan_to_script(path, outputs, 1, new_project=True)
    assert other["project_id"] != home.project_id and _rp(outputs, other["project_id"]).kind == "shop"


def _three_panel(dest: Path) -> None:
    """AI 가 만든 '3칸 콜라주' 흉내: 서로 다른 장면 3개를 위아래로 쌓은 9:16 이미지."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=720x426:d=1", "-f", "lavfi", "-i", "color=c=0x6b4a2b:s=720x427",
                    "-f", "lavfi", "-i", "mandelbrot=s=720x427", "-filter_complex", "[0:v][1:v][2:v]vstack=inputs=3", "-frames:v", "1", str(dest)],
                   capture_output=True, check=True)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg 필요")
def test_start_image_collage_retry_and_ref_filter(outputs: Path, monkeypatch, tmp_path: Path):
    from app.shopping.collage import is_collage

    # 감지: 3칸 콜라주 ↔ 한 장짜리 (흰 배경 제품 사진 포함)
    col = tmp_path / "col.png"
    _three_panel(col)
    single = tmp_path / "single.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "mandelbrot=s=720x1280", "-frames:v", "1", str(single)], check=True, capture_output=True)
    product_on_white = tmp_path / "white.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=600x600", "-vf", "drawbox=x=150:y=40:w=230:h=520:color=0xdddddd:t=fill,"
                    "drawbox=x=420:y=380:w=90:h=90:color=0xcccccc:t=fill", "-frames:v", "1", str(product_on_white)], check=True, capture_output=True)
    assert is_collage(col) and not is_collage(single) and not is_collage(product_on_white)

    # 시작 장면 프롬프트: 첫 장면만 + 콜라주 금지
    p = gen.image_prompt("온수기", {"image": "wide living room Then pouring water Then display close-up"})
    assert "pouring water" not in p and "NOT a collage" in p

    monkeypatch.setattr("app.production.pricing.load_pricing", lambda root: _cfg())
    st = cp.create_campaign(outputs, "온수기")
    path = cp.campaign_dir(outputs, st["campaign_id"])
    shutil.copy2(col, path / "product" / "images" / "a_detail.png")  # 상세 페이지 콜라주
    shutil.copy2(single, path / "product" / "images" / "b.png")
    # ⭐ 안 골랐으면 콜라주 사진은 참고 사진에서 빠짐
    assert [x.name for x in gen.ref_images(path, cp.read_state(path))] == ["b.png"]
    pl.write_plan(path, pl.normalize_plan({"videos": [{"index": 1, "format": "시연", "spoken_lines": ["대사"],
                                                        "shots": [{"image": "living room", "motion": "push"}, {"image": "kitchen", "motion": "pour"}]}]}))

    class CollageOnce(FakeDeps):
        n = 0

        def download(self, url, dest):
            if "nano_banana" in url and CollageOnce.n == 0:
                CollageOnce.n += 1
                _three_panel(dest)
                return
            super().download(url, dest)

    deps = CollageOnce(path)
    out = gen.generate_one(path, 1, "kling_o3_flf", SimpleNamespace(), deps)
    imgs = [c for c in deps.calls if c[0] == "nano_banana_pro"]
    assert len(imgs) == 2 and "previous attempt came out as several stacked panels" in imgs[1][1]
    assert imgs[0][1].startswith("living room.") and " Then " not in imgs[0][1]  # 15초 한 번에라도 시작 장면 글은 첫 장면만
    assert out["credits"] == 18.75 + 4  # 이미지 2번
    assert not is_collage(path / "gen" / "001" / "start.png")

    class AlwaysCollage(FakeDeps):
        def download(self, url, dest):
            if "nano_banana" in url:
                _three_panel(dest)
                return
            super().download(url, dest)

    with pytest.raises(RuntimeError, match="여러 칸"):
        gen.generate_one(path, 1, "kling_o3_flf", SimpleNamespace(), AlwaysCollage(path))


def test_upload_posts_per_sns():
    state = {"product": {"partners_url": "https://link.coupang.com/a/xyz"}}
    video = {"index": 1, "title": "3초 온수 / 휴대용", "cta": "궁금하면 아래에서 확인", "youtube_description": "캠핑 갈 때 좋아요.",
             "seo_tags": ["#온수기", "휴대용 온수기", "#온수기"], "tiktok": "이거 3초면 끝 [틱톡_링크안내]", "instagram": "출장 필수템 #출장템 [인스타_링크안내]"}
    posts = {p["id"]: p for p in fin.upload_posts(state, video)}
    assert list(posts) == ["youtube", "instagram", "facebook", "tiktok"]
    yt = {f["label"]: f["value"] for f in posts["youtube"]["fields"]}
    assert yt["제목"] == "3초 온수 휴대용 #shorts" and "https://link.coupang.com/a/xyz" in yt["설명"] and fin.PARTNERS_NOTICE in yt["설명"]
    assert yt["태그 (태그 칸에 붙여넣기)"] == "온수기, 휴대용온수기"  # # 빼고·중복 제거
    ig = posts["instagram"]["fields"][0]["value"]
    assert "[인스타_링크안내]" not in ig and "프로필 링크" in ig and "link.coupang" not in ig and "#출장템" in ig and "#온수기" not in ig  # 이미 해시태그 있으면 안 붙임
    tt = posts["tiktok"]["fields"][0]["value"]
    assert "[틱톡_링크안내]" not in tt and "#온수기 #휴대용온수기" in tt and fin.PARTNERS_NOTICE in tt
    fb = posts["facebook"]["fields"][0]["value"]
    assert "https://link.coupang.com/a/xyz" in fb and "프로필 링크" not in fb
