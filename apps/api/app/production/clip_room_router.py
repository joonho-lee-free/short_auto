"""✂️ 컷 작업실 API — 원본 고르기·올리기 · 구간 저장 · 🤖 글자 지우기 · 📁 폴더 열기 · ➡️ 씬 영상으로."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.projects.service import read_project


class CutRequest(BaseModel):
    source: str
    t0: float
    t1: float


class PieceRequest(BaseModel):
    t0: float
    t1: float
    erase: bool = False


class ReferenceRequest(BaseModel):
    url: str
    append: bool = False


class MergeRequest(BaseModel):
    names: list[str]


class ToSceneRequest(BaseModel):
    scene_id: int | None = None  # 없으면 새 씬


def create_clip_room_router(outputs_dir_provider: Callable[[], Path], settings_provider: Callable[[], object]) -> APIRouter:
    from app.production import clip_room as cr

    router = APIRouter(tags=["clip-room"])
    base = "/api/projects/{project_id}/clip-room"

    def pdir(outputs: Path, project_id: str) -> Path:
        try:
            read_project(outputs, project_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return outputs / project_id

    def call(project_id: str, outputs: Path, fn=None) -> dict:
        path = pdir(outputs, project_id)
        try:
            extra = fn(path) if fn else None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {**cr.state(path, project_id), **(extra if isinstance(extra, dict) else {})}

    @router.get(base)
    def get_state(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        return call(project_id, outputs)

    @router.get(base + "/cuts")
    def get_cuts(project_id: str, source: str, outputs: Path = Depends(outputs_dir_provider)):
        return call(project_id, outputs, lambda p: {"cuts": cr.cuts_of(p, source)})

    @router.post(base + "/source")
    async def upload_source(project_id: str, file: UploadFile = File(...), outputs: Path = Depends(outputs_dir_provider)):
        data = await file.read()
        if len(data) < 10000:
            raise HTTPException(status_code=400, detail="영상 파일을 올려 주세요")
        return call(project_id, outputs, lambda p: {"added": cr.add_source(p, data)})

    @router.post(base + "/cut")
    def cut(project_id: str, req: CutRequest, outputs: Path = Depends(outputs_dir_provider)):
        return call(project_id, outputs, lambda p: {"added": cr.save_cut(p, req.source, req.t0, req.t1).name})

    @router.post(base + "/clips/{name}/erase")
    def erase(project_id: str, name: str, undo: bool = False, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.text_erase import erase_text_video, restore_text_video

        return call(project_id, outputs, lambda p: restore_text_video(cr.clip(p, name)) if undo else erase_text_video(p, cr.clip(p, name)))

    @router.delete(base + "/clips/{name}")
    def delete(project_id: str, name: str, outputs: Path = Depends(outputs_dir_provider)):
        return call(project_id, outputs, lambda p: cr.delete(p, name))

    @router.post(base + "/clips/{name}/to-scene")
    def to_scene(project_id: str, name: str, req: ToSceneRequest, outputs: Path = Depends(outputs_dir_provider)):
        return call(project_id, outputs, lambda p: {"scene_id": cr.to_scene(p, name, req.scene_id)})

    @router.get(base + "/scene/{scene_id}")
    def scene_get(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        """📼 씬 N 원본 조각들 · 합본 · 화면 바뀌는 곳."""
        return cr.scene_state(pdir(outputs, project_id), project_id, scene_id)

    @router.post(base + "/scene/{scene_id}/pieces")
    def scene_add(project_id: str, scene_id: int, req: PieceRequest, outputs: Path = Depends(outputs_dir_provider)):
        call(project_id, outputs, lambda p: cr.add_piece(p, scene_id, req.t0, req.t1, req.erase))
        return cr.scene_state(outputs / project_id, project_id, scene_id)

    @router.post(base + "/scene/{scene_id}/merge")
    def scene_merge(project_id: str, scene_id: int, req: MergeRequest, outputs: Path = Depends(outputs_dir_provider)):
        call(project_id, outputs, lambda p: cr.merge_pieces(p, scene_id, req.names))
        return cr.scene_state(outputs / project_id, project_id, scene_id)

    @router.post(base + "/reference")
    def reference(project_id: str, req: ReferenceRequest, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        """🛍️ 쇼츠: 레퍼런스 영상 URL → 씬별 나누기 (append=false 면 기존 씬 지움)."""
        from app.production.service import get_production_state

        made = call(project_id, outputs, lambda p: {"made": cr.import_reference(p, req.url, settings, req.append)})["made"]
        return {"made": made, "state": get_production_state(outputs / project_id, project_id).model_dump()}

    @router.post(base + "/open-folder")
    def open_folder(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        """📁 PC에서 clips 폴더 열기 (Windows 탐색기)."""
        def run(p: Path) -> None:
            if sys.platform.startswith("win"):
                os.startfile(str(cr.cdir(p)))  # type: ignore[attr-defined]

        return call(project_id, outputs, run)

    @router.get(base + "/file/{kind}/{name}")
    def file(project_id: str, kind: str, name: str, request: Request, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.router import range_response

        path = pdir(outputs, project_id)
        try:
            f = cr.source(path, name) if kind == "src" else cr.clip(path, name)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        partial = range_response(f, "video/mp4", request.headers.get("range"))
        return partial if partial is not None else FileResponse(str(f), media_type="video/mp4", headers={"Accept-Ranges": "bytes"})

    return router
