import json
from pathlib import Path

import pytest

from app.projects.service import (
    create_project,
    list_projects,
    read_project,
    save_project,
    update_project_step,
    delete_project,
    folder_slug,
    rename_all_project_folders,
    rename_project_folder,
    update_project_title,
)


def test_create_project_uses_timestamp_folder(tmp_path: Path):
    project = create_project(tmp_path, project_title="테스트 쇼츠", now="261011_2130")

    # 폴더 이름 = 시각 + 프로젝트명 (공백은 _)
    assert project.project_id == "261011_2130_테스트_쇼츠"
    assert project.project_title == "테스트 쇼츠"
    assert project.display_name == "261011_테스트 쇼츠"
    assert (tmp_path / "261011_2130_테스트_쇼츠" / "project.json").exists()


def test_list_projects_sorts_newest_first(tmp_path: Path):
    create_project(tmp_path, project_title="첫번째", now="261011_2130")
    create_project(tmp_path, project_title="두번째", now="261011_2140")

    projects = list_projects(tmp_path)

    assert [project.project_id for project in projects] == ["261011_2140_두번째", "261011_2130_첫번째"]


def test_update_project_title_updates_display_name(tmp_path: Path):
    create_project(tmp_path, project_title="초기", now="261011_2130")

    # 제목만 바꾸면 폴더는 그대로 (입력 중 실시간 저장 때문에), 폴더는 [폴더 이름 정리]로 맞춤
    updated = update_project_title(tmp_path, "261011_2130_초기", "새제목")

    assert updated.project_title == "새제목"
    assert updated.display_name == "261011_새제목"
    assert read_project(tmp_path, "261011_2130_초기").display_name == "261011_새제목"


@pytest.mark.parametrize(
    "project_id",
    [
        "../261011_2130",
        "261011_2130/extra",
        "261011_213",
        "2610112130",
        "261011_21300",
        "261011_2460",
        "261332_2130",
        "261011_21ab",
        "261011_..",
    ],
)
def test_rejects_invalid_project_ids_for_read_and_update(tmp_path: Path, project_id: str):
    with pytest.raises(ValueError):
        read_project(tmp_path, project_id)

    with pytest.raises(ValueError):
        update_project_title(tmp_path, project_id, "새제목")


@pytest.mark.parametrize(
    "project_id",
    [
        "../261011_2130",
        "261011_2130/extra",
        "261011_213",
        "2610112130",
        "261011_21300",
        "261011_2460",
        "261332_2130",
        "261011_21ab",
        "261011_..",
    ],
)
def test_rejects_invalid_project_ids_for_create(tmp_path: Path, project_id: str):
    with pytest.raises(ValueError):
        create_project(tmp_path, project_title="테스트", now=project_id)


def test_list_projects_skips_malformed_project_json(tmp_path: Path):
    create_project(tmp_path, project_title="정상", now="261011_2130")
    malformed_project = tmp_path / "261011_2140"
    malformed_project.mkdir()
    (malformed_project / "project.json").write_text("{not json", encoding="utf-8")

    projects = list_projects(tmp_path)

    assert [project.project_id for project in projects] == ["261011_2130_정상"]


def test_list_projects_skips_project_json_with_invalid_project_id(tmp_path: Path):
    create_project(tmp_path, project_title="정상", now="261011_2130")
    create_project(tmp_path, project_title="비정상", now="261011_2140")
    project_json = tmp_path / "261011_2140_비정상" / "project.json"
    data = json.loads(project_json.read_text(encoding="utf-8"))
    data["project_id"] = "../261011_2140"
    project_json.write_text(json.dumps(data), encoding="utf-8")

    projects = list_projects(tmp_path)

    assert [project.project_id for project in projects] == ["261011_2130_정상"]


def test_blank_title_becomes_untitled_display_name(tmp_path: Path):
    project = create_project(tmp_path, project_title="   ", now="261011_2130")

    assert project.project_title == "untitled"
    assert project.display_name == "261011_untitled"


def test_duplicate_project_creation_does_not_overwrite(tmp_path: Path):
    original = create_project(tmp_path, project_title="원본", now="261011_2130")

    with pytest.raises(FileExistsError):
        create_project(tmp_path, project_title="덮어쓰기", now="261011_2130")

    assert read_project(tmp_path, "261011_2130_원본").project_title == original.project_title


def test_update_project_step_rejects_missing_step_status(tmp_path: Path):
    project = create_project(tmp_path, project_title="레퍼런스", now="261011_2130")
    project.step_statuses = [
        status for status in project.step_statuses if status.name != "STT"
    ]
    save_project(tmp_path, project)

    with pytest.raises(ValueError, match="Step status not found"):
        update_project_step(tmp_path, "261011_2130_레퍼런스", "STT", "running", "Ready")

    restored = read_project(tmp_path, "261011_2130_레퍼런스")
    assert restored.current_step == "Reference"


def test_folder_slug_and_rename(tmp_path: Path):
    assert folder_slug("니체: 초인의 말 / 1편?") == "니체_초인의_말_1편"
    assert folder_slug("untitled") == ""
    assert folder_slug("   ") == ""
    assert len(folder_slug("가" * 100)) == 40

    # 예전 방식(숫자만) 폴더 → 프로젝트명으로 정리
    old = create_project(tmp_path, project_title="untitled", now="261112_0835")
    assert old.project_id == "261112_0835"
    (tmp_path / "261112_0835" / "video_scenes.json").write_text("[]", encoding="utf-8")
    update_project_title(tmp_path, "261112_0835", "니체")
    project, old_id = rename_project_folder(tmp_path, "261112_0835")
    assert (old_id, project.project_id) == ("261112_0835", "261112_0835_니체")
    assert not (tmp_path / "261112_0835").exists()
    assert (tmp_path / "261112_0835_니체" / "video_scenes.json").exists()
    assert read_project(tmp_path, "261112_0835_니체").project_id == "261112_0835_니체"
    # 이미 맞으면 그대로
    assert rename_project_folder(tmp_path, "261112_0835_니체")[0].project_id == "261112_0835_니체"


def test_rename_blocked_while_job_running(tmp_path: Path):
    project = create_project(tmp_path, project_title="untitled", now="261112_1403")
    project.project_title = "심리"
    project.job_history = [{"job_id": "x", "state": "running"}]
    save_project(tmp_path, project)
    with pytest.raises(ValueError, match="작업이 진행 중"):
        rename_project_folder(tmp_path, "261112_1403")
    result = rename_all_project_folders(tmp_path)
    assert result["renamed"] == [] and result["failed"][0]["old"] == "261112_1403"


def test_delete_project_moves_to_trash(tmp_path: Path):
    create_project(tmp_path, project_title="지울것", now="261113_0922")
    create_project(tmp_path, project_title="남길것", now="261113_0930")
    moved = Path(delete_project(tmp_path, "261113_0922_지울것"))
    assert moved.parent.name == "_휴지통" and (moved / "project.json").exists()
    assert [p.project_id for p in list_projects(tmp_path)] == ["261113_0930_남길것"]
    with pytest.raises(FileNotFoundError):
        read_project(tmp_path, "261113_0922_지울것")
