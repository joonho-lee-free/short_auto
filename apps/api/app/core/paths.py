from __future__ import annotations

from pathlib import Path


def find_repo_root(start: Path | None = None) -> Path:
    current = (start or Path(__file__)).resolve()
    for candidate in [current, *current.parents]:
        # 모노레포 루트 식별을 위해 package.json과 pnpm-workspace.yaml(또는 apps 디렉터리)을 확인
        if (candidate / "package.json").exists() and (
            (candidate / "pnpm-workspace.yaml").exists() or (candidate / "apps").exists()
        ):
            return candidate
    raise RuntimeError("Could not find repository root")


def existing_project_dir(outputs_dir: Path, project_id: str) -> Path:
    """프로젝트가 있는지 확인하고 폴더 경로를 돌려줌 (없으면 read_project 의 예외 그대로)."""
    from app.projects.service import read_project

    read_project(outputs_dir, project_id)
    return outputs_dir / project_id


def project_dir_or_404(outputs_dir: Path, project_id: str) -> Path:
    """existing_project_dir 와 같지만, 프로젝트를 못 읽으면 HTTP 404."""
    from fastapi import HTTPException

    try:
        return existing_project_dir(outputs_dir, project_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def scenes_dir(project_dir: Path) -> Path:
    """프로젝트의 씬 파일 폴더."""
    from app.production.service import SCENES_DIR_NAME

    return project_dir / SCENES_DIR_NAME
