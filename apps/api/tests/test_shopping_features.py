import json
from pathlib import Path

from app.shopping import campaigns as cp
from app.shopping import features as ft
from app.shopping import planner


class FakeClient:
    def __init__(self, data):
        self.data, self.prompt = data, ""

    def analyze(self, prompt):
        self.prompt = prompt
        return self.data


def _campaign(tmp_path: Path) -> Path:
    c = cp.create_campaign(tmp_path, "냉면")
    path = cp.campaign_dir(tmp_path, c["campaign_id"])
    (path / "guide").mkdir(parents=True, exist_ok=True)
    (path / "guide" / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 0.0, "end": 3.3, "text": "부산 최초 밀면집에 다녀왔습니다"},
        {"start": 6.7, "end": 8.9, "text": "블루리본 여러 차례 받을 만큼 인정된 맛집"}]}, ensure_ascii=False), encoding="utf-8")
    (path / "guide" / "analysis.json").write_text(json.dumps({"cuts": [{"seconds": 3.3, "speech": "100년 이상 된 노포", "onscreen_text": "Since1919 내호냉면"}],
                                                               "product": {"name": "내호냉면", "selling_points": ["깊은 육수"]}}, ensure_ascii=False), encoding="utf-8")
    return path


def test_extract_uses_only_app_sources_and_dedups(tmp_path: Path):
    path = _campaign(tmp_path)
    client = FakeClient({"name": "내호냉면", "features": [
        {"text": "부산 최초 밀면집", "source": "받아쓰기 0.0s"}, {"text": "부산 최초  밀면집", "source": "컷 1 말"},
        {"text": "1919년 개업한 노포", "source": "컷 1 화면 글자"}, "블루리본 여러 차례 선정"]})
    res = ft.extract(path, cp.read_state(path), client)
    assert [c["text"] for c in res["candidates"]] == ["부산 최초 밀면집", "1919년 개업한 노포", "블루리본 여러 차례 선정"]
    assert "[받아쓰기 0.0s] 부산 최초 밀면집에 다녀왔습니다" in client.prompt and "[컷 1 화면 글자] Since1919 내호냉면" in client.prompt
    assert res["name"] == "내호냉면"


def test_selected_features_go_into_both_plan_prompts(tmp_path: Path):
    path = _campaign(tmp_path)

    def fn(st):
        st["product"]["name"] = "내호냉면"
        st["product"]["features"] = ft.normalize_features(["1919년 개업한 100년 노포", "부산 최초 밀면집", "부산 최초 밀면집", " "])

    cp.update_state(path, fn)
    st = cp.read_state(path)
    assert st["product"]["features"] == ["1919년 개업한 100년 노포", "부산 최초 밀면집"]
    p1 = planner.build_prompt(st, None, ["내돈내산 리뷰"], 1)
    p2 = planner.build_replicate_prompt(st, {"cuts": []}, [{"seconds": 3.0, "role": "훅", "speech": "x"}], 1, 1, [])
    for p in (p1, p2):
        assert "- 특징(사실" in p and "1919년 개업한 100년 노포 / 부산 최초 밀면집" in p


def test_no_sources_raises(tmp_path: Path):
    c = cp.create_campaign(tmp_path, "빈")
    path = cp.campaign_dir(tmp_path, c["campaign_id"])
    try:
        ft.extract(path, cp.read_state(path), FakeClient({}))
        raise AssertionError("should fail")
    except ValueError as e:
        assert "자료가 없어요" in str(e)
