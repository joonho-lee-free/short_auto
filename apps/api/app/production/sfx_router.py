"""🔊 효과음 API — 내 효과음 폴더(outputs/_sfx) 목록·듣기·올리기 + 씬별 효과음 저장·단어 시각 재기."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from app.projects.service import read_project


class SceneSfxRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[dict] = []


def create_sfx_router(outputs_dir_provider: Callable[[], Path], settings_provider: Callable[[], object]) -> APIRouter:
    router = APIRouter(tags=["sfx"])

    @router.get("/api/sfx")
    def sfx_list(outputs: Path = Depends(outputs_dir_provider)):
        from app.production.sfx import library_dir, list_library

        return {"dir": str(library_dir(outputs).resolve()), "items": list_library(outputs)}

    @router.get("/api/sfx/file")
    def sfx_file(name: str, request: Request, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.router import range_response
        from app.production.sfx import library_file

        try:
            f = library_file(outputs, name)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        media = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".aac": "audio/aac", ".ogg": "audio/ogg",
                 ".flac": "audio/flac"}.get(f.suffix.lower(), "application/octet-stream")
        partial = range_response(f, media, request.headers.get("range"))
        return partial if partial is not None else FileResponse(str(f), media_type=media, headers={"Accept-Ranges": "bytes"})

    @router.post("/api/sfx/upload")
    async def sfx_upload(file: UploadFile = File(...), outputs: Path = Depends(outputs_dir_provider)):
        from app.production.sfx import list_library, save_upload

        try:
            name = save_upload(outputs, file.filename or "", await file.read())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"name": name, "items": list_library(outputs)}

    def pdir(outputs: Path, project_id: str) -> Path:
        try:
            read_project(outputs, project_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return outputs / project_id

    def scene_edit(path: Path, scene_id: int, fn) -> None:
        from app.production.service import VIDEO_SCENES_FILENAME

        f = path / VIDEO_SCENES_FILENAME
        scenes = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
        sc = next((s for s in scenes if int(s.get("scene_id", 0)) == scene_id), None)
        if sc is None:
            raise HTTPException(status_code=404, detail="씬을 찾을 수 없어요")
        fn(sc)
        f.write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    def state(path: Path, project_id: str) -> dict:
        from app.production.service import get_production_state

        return get_production_state(path, project_id).model_dump()

    @router.put("/api/projects/{project_id}/production/scenes/{scene_id}/sfx")
    def scene_sfx_save(project_id: str, scene_id: int, body: SceneSfxRequest, outputs: Path = Depends(outputs_dir_provider)):
        """씬 효과음 목록 저장 (최대 5개). 저장하면 합친 결과가 '다시 합치기 필요'가 됨."""
        from app.production.sfx import normalize_items

        path = pdir(outputs, project_id)

        def apply(sc: dict) -> None:
            items = normalize_items(body.items, str(sc.get("narration") or ""))
            if items:
                sc["sfx"] = items
            else:
                sc.pop("sfx", None)

        scene_edit(path, scene_id, apply)
        return state(path, project_id)

    @router.post("/api/projects/{project_id}/production/scenes/{scene_id}/sfx/measure")
    def scene_sfx_measure(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider),
                          settings=Depends(settings_provider)):
        """성우 음성을 받아쓰기해서 단어별 시각을 잼 (음성 하나에 한 번, 아주 적은 비용). 못 하면 글자 수로 추정."""
        from app.production.sfx import measure_words
        from app.production.structured_scenes import voice_path

        path = pdir(outputs, project_id)
        vp = voice_path(path, scene_id)
        if not vp.exists():
            raise HTTPException(status_code=400, detail="이 씬의 나레이션 음성이 아직 없어요")
        if not getattr(settings, "openai_api_key", ""):
            raise HTTPException(status_code=400, detail="OpenAI 키가 없어 단어 시각을 못 재요 — 글자 수 비율로 추정한 시각을 써요")
        if measure_words(path, scene_id, vp, settings) is None:
            raise HTTPException(status_code=502, detail="받아쓰기에 실패했어요 — 글자 수 비율로 추정한 시각을 써요")
        return state(path, project_id)

    return router
