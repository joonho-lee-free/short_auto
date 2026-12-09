"""✨ 씬별 화면 강조 문구: 합치기 때 씬마다 그 씬이 나오는 동안만 입힘."""

import subprocess
from pathlib import Path

from app.production import merge_compose as mc


def test_emphasis_events_follow_scene_times():
    scenes = [{"scene_id": 1, "emphasis": {"text": "3초 만에 끝", "pos": "top"}},
              {"scene_id": 2},
              {"scene_id": 3, "emphasis": {"text": "  이 가격 실화?\n진짜  ", "pos": "weird", "color": "red", "size": 999}}]
    ev = mc.emphasis_events(scenes, [2.5, 3.0, 4.0])
    assert [(e["text"], e["t0"], e["t1"]) for e in ev] == [("3초 만에 끝", 0.0, 2.5), ("이 가격 실화?\n진짜", 5.5, 9.5)]
    assert ev[1]["pos"] == "middle" and ev[1]["color"] == mc.EMPHASIS_DEFAULT["color"] and ev[1]["size"] == 160
    assert mc.emphasis_sig([{"scene_id": 2}]) == ""
    assert mc.emphasis_sig(scenes) != mc.emphasis_sig(scenes[:2])


def test_emphasis_burned_only_during_its_scene(tmp_path: Path):
    src = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=360x640:d=4:r=24",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(src)], check=True)
    ev = mc.emphasis_events([{"emphasis": {"text": "강조", "pos": "middle", "color": "#ffffff", "size": 150}}, {}], [2.0, 2.0])
    dst = tmp_path / "out.mp4"
    assert mc.apply_title_overlay(tmp_path, src, dst, 4.0, emphasis=ev) is True

    def bright(t: float) -> int:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(dst), "-frames:v", "1", "-vf", "format=gray",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        return sum(raw) // max(1, len(raw))

    assert bright(1.0) > bright(3.0)  # 씬 1 동안만 글자가 보임
    assert mc.apply_title_overlay(tmp_path, src, tmp_path / "none.mp4", 4.0, emphasis=[]) is False


def test_project_kind_create_infer_and_change(tmp_path: Path):
    from app.projects.service import create_project, list_projects, read_project, update_project_kind

    a = create_project(tmp_path, "자동", "261115_1000")
    m = create_project(tmp_path, "템플릿", "261115_1001", kind="template")
    assert (a.kind, m.kind) == ("auto", "template")
    # 분류가 없던 예전 프로젝트: 쇼핑에서 넘어온 흔적(shopping_link.json)이 있으면 shop
    import json

    old = create_project(tmp_path, "예전쇼핑", "261115_1002")
    pj = tmp_path / old.project_id / "project.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    data.pop("kind")
    pj.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert read_project(tmp_path, old.project_id).kind == "auto"
    (tmp_path / old.project_id / "shopping_link.json").write_text("{}", encoding="utf-8")
    assert {p.project_id: p.kind for p in list_projects(tmp_path)}[old.project_id] == "shop"
    assert update_project_kind(tmp_path, a.project_id, "template").kind == "template"
    assert read_project(tmp_path, a.project_id).kind == "template"
    import pytest

    with pytest.raises(ValueError):
        update_project_kind(tmp_path, a.project_id, "weird")
    with pytest.raises(ValueError):
        update_project_kind(tmp_path, a.project_id, "manual")  # 수동은 없어짐
    # 예전 수동 프로젝트 → 자동으로 열림
    data = json.loads((tmp_path / m.project_id / "project.json").read_text(encoding="utf-8"))
    data["kind"] = "manual"
    (tmp_path / m.project_id / "project.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert read_project(tmp_path, m.project_id).kind == "auto"


def test_template_campaign_projects_stay_template(tmp_path: Path):
    """🧩 쇼츠 템플릿: 캠페인과 같이 만든 프로젝트가 template, 그 캠페인에서 새로 만드는 편도 template."""
    from app.projects.service import read_project
    from app.shopping import campaigns as cp
    from app.shopping import studio_export as se

    st = cp.create_campaign(tmp_path, "창문 로봇")
    path = cp.campaign_dir(tmp_path, st["campaign_id"])
    pid = se.create_home_project(tmp_path, path, "창문 로봇", kind="template")
    assert read_project(tmp_path, pid).kind == "template"
    assert se._campaign_kind(tmp_path, cp.read_state(path) if hasattr(cp, "read_state") else se.read_state(path)) == "template"


def test_shop_new_project_creates_linked_home_project(tmp_path: Path):
    from app.projects.service import list_projects
    from app.shopping import campaigns as cp
    from app.shopping import studio_export as se

    st = cp.create_campaign(tmp_path, "휴대용 온수기")
    path = cp.campaign_dir(tmp_path, st["campaign_id"])
    pid = se.create_home_project(tmp_path, path, "휴대용 온수기")
    p = {x.project_id: x for x in list_projects(tmp_path)}[pid]
    assert p.kind == "shop" and p.campaign_id == st["campaign_id"]
    state = cp.read_state(path)
    assert state["project_id"] == pid
    assert se._home_project_if_free(tmp_path, state) == pid  # 비어 있으면 ⑩ 첫 씬 보내기에 씀
    state["results"] = {"1": {"studio": {"project_id": pid}}}
    assert se._home_project_if_free(tmp_path, state) is None  # 이미 쓰였으면 새 프로젝트


def test_grok_and_kling_exact_seconds_and_credits():
    from app.production.pricing import PricingConfig, credits_for, snap_duration
    from app.production.service import exact_clip_seconds

    assert exact_clip_seconds("grok_video_v15_lite", 6.9) == 7  # 6.9초 씬 → 7초 클립 (5초로 만들고 늘리지 않음)
    assert exact_clip_seconds("grok_video_v15_lite", 0.6) == 1 and exact_clip_seconds("kling_o3_flf", 1.2) == 3
    assert exact_clip_seconds("veo3_1_lite", 6.9) is None  # 4/6/8초 모델은 그대로 요금표 길이
    cfg = PricingConfig.model_validate({"models": {"grok_video_v15_lite": {"durations": {"5": 5}}, "kling_o3_flf": {"durations": {"5": None, "10": None}}}})
    assert snap_duration("grok_video_v15_lite", 7, cfg) == 7 and credits_for("grok_video_v15_lite", 7, cfg) == (7, 7.0)
    assert credits_for("kling_o3_flf", 7, cfg) == (7, 8.75)
    assert snap_duration("grok_video_v15_lite", 40, cfg) == 15


def test_switch_existing_project_to_shop_links_new_campaign(tmp_path: Path):
    from app.projects.service import create_project, read_project, update_project_kind
    from app.shopping import campaigns as cp
    from app.shopping.studio_export import link_project_to_campaign

    p = create_project(tmp_path, "주방", "261115_1658")  # 실수로 '자동'으로 만든 프로젝트
    update_project_kind(tmp_path, p.project_id, "shop")
    cid = link_project_to_campaign(tmp_path, p.project_id)
    got = read_project(tmp_path, p.project_id)
    assert got.kind == "shop" and got.campaign_id == cid
    assert cp.read_state(cp.campaign_dir(tmp_path, cid))["project_id"] == p.project_id
    assert link_project_to_campaign(tmp_path, p.project_id) == cid  # 다시 바꿔도 캠페인을 또 만들지 않음
