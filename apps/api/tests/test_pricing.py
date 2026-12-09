import json
from pathlib import Path

import pytest

from app.production.pricing import (
    PricingUpdateRequest,
    ModelPricing,
    credits_for,
    load_pricing,
    record_usage,
    snap_duration,
    summarize_usage,
    update_pricing,
)


def test_default_pricing_keeps_existing_duration_rules(tmp_path: Path):
    cfg = load_pricing(tmp_path)
    assert cfg.is_default is True
    # Kling O3 · Grok 은 1초 단위 (Kling 3~15, Grok Lite 1~15), Veo 4/6/8
    assert snap_duration("kling_o3_flf", 8, cfg) == 8
    assert snap_duration("kling_o3_flf", 2, cfg) == 3
    assert snap_duration("grok_video_v15_lite", 7, cfg) == 7
    assert snap_duration("veo3_1", 8, cfg) == 8
    assert snap_duration("veo3_1", 5, cfg) == 6
    assert snap_duration("veo3_1", 3, cfg) == 4
    # Veo 3.1 Lite: 4/6/8초, 8초 10크레딧
    assert snap_duration("veo3_1_lite", 7, cfg) == 8
    assert credits_for("veo3_1_lite", 8, cfg) == (8, 10)
    assert snap_duration("grok_video_v15_lite", 8, cfg) == 8 and credits_for("grok_video_v15_lite", 8, cfg) == (8, 8.0)
    # 요금표에 없는 모델은 요청 길이 그대로
    assert snap_duration("unknown_model", 7, cfg) == 7
    assert credits_for("grok_video_v15_lite", 5, cfg) == (5, 5)
    assert credits_for("veo3_1", 8, cfg) == (8, None)


def test_update_pricing_writes_file_and_changes_durations(tmp_path: Path):
    req = PricingUpdateRequest(
        balance=120,
        models={
            "grok_video_v15_lite": ModelPricing(durations={"5": 5, "8": 5}),
            "veo3_1": ModelPricing(durations={"8": 40, "4": 20}),
        },
    )
    cfg = update_pricing(tmp_path, req)
    path = tmp_path / "config" / "model_pricing.json"
    assert path.exists()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["balance"] == 120
    assert list(saved["models"]["veo3_1"]["durations"].keys()) == ["4", "8"]
    assert cfg.updated_at  # 기준일 자동 기입

    cfg2 = load_pricing(tmp_path)
    assert snap_duration("grok_video_v15_lite", 8, cfg2) == 8
    assert credits_for("veo3_1", 7, cfg2) == (8, 40)

    cleared = update_pricing(tmp_path, PricingUpdateRequest(clear_balance=True))
    assert cleared.balance is None


def test_update_pricing_rejects_bad_values(tmp_path: Path):
    with pytest.raises(ValueError):
        update_pricing(tmp_path, PricingUpdateRequest(models={"veo3_1": ModelPricing(durations={"abc": 1})}))
    with pytest.raises(ValueError):
        update_pricing(tmp_path, PricingUpdateRequest(models={"veo3_1": ModelPricing(durations={"8": -1})}))
    with pytest.raises(ValueError):
        update_pricing(tmp_path, PricingUpdateRequest(models={"veo3_1": ModelPricing(durations={})}))
    with pytest.raises(ValueError):
        update_pricing(tmp_path, PricingUpdateRequest(balance=-5))


def test_record_and_summarize_usage(tmp_path: Path):
    project_dir = tmp_path / "outputs" / "p1"
    project_dir.mkdir(parents=True)
    update_pricing(
        tmp_path,
        PricingUpdateRequest(models={"veo3_1": ModelPricing(durations={"8": 40}), "grok_video_v15_lite": ModelPricing(durations={"5": 5})}),
    )
    record_usage(project_dir, tmp_path, 1, "veo3_1", 8)
    record_usage(project_dir, tmp_path, 2, "grok_video_v15_lite", 5)
    record_usage(project_dir, tmp_path, 1, "veo3_1", 8, kind="regenerate")
    record_usage(project_dir, tmp_path, 3, "minimax_h3_unknown", 5)  # 요금 미설정

    s = summarize_usage(project_dir)
    assert len(s.entries) == 4
    assert s.total_credits == 85
    assert s.regenerate_count == 1
    assert s.regenerate_credits == 40
    assert s.generate_count == 3
    assert s.unknown_count == 1
    assert s.per_scene["1"] == 80
    assert s.per_scene_count["1"] == 2


def test_pricing_api_and_scene_video_settings(tmp_path: Path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.projects.service import create_project

    client = TestClient(create_app(repo_root=tmp_path))

    resp = client.get("/api/pricing")
    assert resp.status_code == 200
    assert "veo3_1" in resp.json()["models"]

    resp = client.put("/api/pricing", json={"balance": 50, "models": {"veo3_1": {"durations": {"8": 40}}}})
    assert resp.status_code == 200
    assert resp.json()["balance"] == 50

    resp = client.put("/api/pricing", json={"models": {"veo3_1": {"durations": {"x": 1}}}})
    assert resp.status_code == 400

    outputs_dir = tmp_path / "outputs"
    project = create_project(outputs_dir, project_title="크레딧 테스트", now="261112_0900")
    proj_dir = outputs_dir / project.project_id
    scene = {
        "scene_id": 1,
        "target_duration": 5.0,
        "start": 0.0,
        "end": 5.0,
        "duration_frames": 150,
        "narration": "테스트",
        "start_image_prompt": "p",
    }
    (proj_dir / "video_scenes.json").write_text(json.dumps([scene], ensure_ascii=False), encoding="utf-8")

    resp = client.put(
        f"/api/projects/{project.project_id}/production/scenes/1/video-settings",
        json={"video_model": "veo3_1"},
    )
    assert resp.status_code == 200, resp.text
    saved = json.loads((proj_dir / "video_scenes.json").read_text(encoding="utf-8"))
    assert saved[0]["video_model"] == "veo3_1"

    resp = client.put(
        f"/api/projects/{project.project_id}/production/scenes/1/video-settings",
        json={"video_model": ""},
    )
    assert resp.status_code == 200
    saved = json.loads((proj_dir / "video_scenes.json").read_text(encoding="utf-8"))
    assert saved[0]["video_model"] is None

    resp = client.get(f"/api/projects/{project.project_id}/production/credits")
    assert resp.status_code == 200
    assert resp.json()["total_credits"] == 0


def test_veo_lite_credit_lock():
    from app.production.pricing import CreditLockError, ModelPricing, _default_config, allowed_durations, locked_duration

    cfg = _default_config()
    # 기본: 8초 10크레딧 → 어떤 길이를 요청해도 8초 10크레딧
    assert allowed_durations("veo3_1_lite", cfg) == [8]
    assert snap_duration("veo3_1_lite", 4, cfg) == 8
    assert credits_for("veo3_1_lite", 4, cfg) == (8, 10)
    # 요금표에서 6초=10, 8초=14 로 바꾸면 10크레딧짜리 6초로 고정
    cfg.models["veo3_1_lite"] = ModelPricing(durations={"4": 7, "6": 10, "8": 14})
    assert locked_duration("veo3_1_lite", cfg) == 6
    assert credits_for("veo3_1_lite", 8, cfg) == (6, 10)
    # 전부 10크레딧 초과면 생성 막음
    cfg.models["veo3_1_lite"] = ModelPricing(durations={"8": 20})
    with pytest.raises(CreditLockError):
        locked_duration("veo3_1_lite", cfg)
    # 다른 모델은 영향 없음
    assert locked_duration("veo3_1", cfg) is None
