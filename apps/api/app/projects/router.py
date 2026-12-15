from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.projects.service import (
    list_channel_presets,
    create_project,
    list_projects,
    read_project,
    delete_project,
    rename_all_project_folders,
    rename_project_folder,
    update_project_kind,
    update_project_title,
)


MAX_PROJECT_ID_ATTEMPTS = 1440


class CreateProjectRequest(BaseModel):
    project_title: str = "untitled"
    kind: str = "auto"  # auto | template | shop
    channel: str = ""  # 📺 채널 프리셋 (예: 부산아입니꺼)
    case_template: str = ""  # 🧩 제작사례 템플릿 (shop_intro | remix | photo_motion) → case/spec.json 준비


class UpdateProjectKindRequest(BaseModel):
    kind: str


class UpdateProjectRequest(BaseModel):
    project_title: str


def timestamp_id(offset_minutes: int = 0) -> str:
    return (datetime.now() + timedelta(minutes=offset_minutes)).strftime("%y%m%d_%H%M")


def _project_response(project):
    return {"project": project.model_dump()}


def _raise_project_error(exc: Exception) -> None:
    if isinstance(exc, FileNotFoundError):
        raise HTTPException(status_code=404, detail="Project not found") from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    raise exc


def create_projects_router(outputs_dir_provider: Callable[[], Path]) -> APIRouter:
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    def outputs_dir() -> Path:
        return outputs_dir_provider()

    @router.get("")
    def get_projects(outputs: Path = Depends(outputs_dir)):
        return {"projects": [project.model_dump() for project in list_projects(outputs)]}

    @router.post("")
    def post_project(payload: CreateProjectRequest, outputs: Path = Depends(outputs_dir)):
        for offset in range(MAX_PROJECT_ID_ATTEMPTS):
            try:
                project = create_project(outputs, payload.project_title, timestamp_id(offset), kind=payload.kind, channel=payload.channel, case_template=payload.case_template)
                return _project_response(project)
            except FileExistsError:
                continue
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise HTTPException(status_code=409, detail="Could not allocate a unique project_id")

    @router.get("/channels")
    def get_channels():
        return {"channels": list_channel_presets()}

    @router.get("/{project_id}/preview/{name}")
    def get_preview(project_id: str, name: str, outputs: Path = Depends(outputs_dir)):
        """🏆 제작사례 씬 썸네일 (프로젝트 폴더 scenes_preview 안 jpg)."""
        from fastapi.responses import FileResponse
        from app.core.paths import project_dir_or_404
        f = project_dir_or_404(outputs, project_id) / "scenes_preview" / name
        if not re.fullmatch(r"[\w\-]+\.jpg", name) or not f.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(f, media_type="image/jpeg")

    @router.post("/rename-folders")
    def post_rename_all(outputs: Path = Depends(outputs_dir)):
        """📁 모든 프로젝트 폴더 이름을 프로젝트명으로 정리 (YYMMDD_HHMM_프로젝트명)."""
        result = rename_all_project_folders(outputs)
        result["projects"] = [project.model_dump() for project in list_projects(outputs)]
        return result

    @router.post("/{project_id}/rename-folder")
    def post_rename_folder(project_id: str, outputs: Path = Depends(outputs_dir)):
        """📁 이 프로젝트 폴더 이름을 지금 프로젝트명에 맞춤."""
        try:
            project, old_id = rename_project_folder(outputs, project_id)
        except (FileNotFoundError, ValueError) as exc:
            _raise_project_error(exc)
        return {"project": project.model_dump(), "old_project_id": old_id}

    @router.get("/{project_id}")
    def get_project(project_id: str, outputs: Path = Depends(outputs_dir)):
        try:
            project = read_project(outputs, project_id)
        except (FileNotFoundError, ValueError) as exc:
            _raise_project_error(exc)
        return _project_response(project)

    @router.delete("/{project_id}")
    def remove_project(project_id: str, outputs: Path = Depends(outputs_dir)):
        """🗑️ 프로젝트 삭제 (폴더는 outputs/_휴지통 으로 이동)."""
        try:
            moved_to = delete_project(outputs, project_id)
        except (FileNotFoundError, ValueError) as exc:
            _raise_project_error(exc)
        return {"deleted": project_id, "moved_to": moved_to, "projects": [p.model_dump() for p in list_projects(outputs)]}

    @router.patch("/{project_id}/kind")
    def patch_project_kind(project_id: str, payload: UpdateProjectKindRequest, outputs: Path = Depends(outputs_dir)):
        """프로젝트 대분류 바꾸기 (자동 / 수동 / 쇼츠)."""
        try:
            project = update_project_kind(outputs, project_id, payload.kind)
            if payload.kind in ("shop", "template"):
                # 🛍️ 쇼츠로 바꾸면 쇼핑 캠페인(① 리서치 ~ ⑩ 씬으로)을 같은 이름으로 연결
                from app.shopping.studio_export import link_project_to_campaign

                link_project_to_campaign(outputs, project_id)
                project = read_project(outputs, project_id)
        except (FileNotFoundError, ValueError) as exc:
            _raise_project_error(exc)
        return _project_response(project)

    @router.patch("/{project_id}")
    def patch_project(
        project_id: str,
        payload: UpdateProjectRequest,
        outputs: Path = Depends(outputs_dir),
    ):
        try:
            project = update_project_title(outputs, project_id, payload.project_title)
        except (FileNotFoundError, ValueError) as exc:
            _raise_project_error(exc)
        return _project_response(project)

    return router
