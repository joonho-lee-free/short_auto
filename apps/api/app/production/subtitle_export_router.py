"""📝 캡컷용 자막 파일(SRT/TXT) 추출 API."""

from __future__ import annotations

from pathlib import Path
from typing import Callable
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from app.production.subtitle_export import EXPORT_FILENAMES, export_subtitles
from app.projects.service import read_project


class SubtitleExportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    timeline: str = "auto"  # auto | merged | final
    keep_line_breaks: bool = True


def create_subtitle_export_router(outputs_dir_provider: Callable[[], Path]) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{project_id}/production/subtitles", tags=["subtitles"])

    def project_dir(outputs_dir: Path, project_id: str) -> Path:
        try:
            read_project(outputs_dir, project_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return outputs_dir / project_id

    @router.post("/export")
    def export_endpoint(project_id: str, req: SubtitleExportRequest, outputs: Path = Depends(outputs_dir_provider)):
        path = project_dir(outputs, project_id)
        try:
            info = export_subtitles(path, timeline=req.timeline, keep_line_breaks=req.keep_line_breaks)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        base = f"/api/projects/{quote(project_id)}/production/subtitles"
        info["urls"] = {name: f"{base}/{name}" for name in info["files"]}
        return info

    @router.get("/{filename}")
    def download_endpoint(project_id: str, filename: str, outputs: Path = Depends(outputs_dir_provider)):
        if filename not in EXPORT_FILENAMES:
            raise HTTPException(status_code=404, detail="Unknown subtitle file")
        file_path = project_dir(outputs, project_id) / filename
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="자막 파일이 아직 없습니다. 먼저 추출해 주세요.")
        media = "application/x-subrip" if filename.endswith(".srt") else "text/plain"
        return FileResponse(path=str(file_path), media_type=media, filename=filename)

    return router
