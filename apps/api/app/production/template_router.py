"""🧩 쇼츠 템플릿 API — ⑦ 템플릿 세팅·생성 · 테이크 고르기 · 🎬 씬별 후작업으로 가져오기."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from app.projects.service import read_project


class TemplateGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mode: str = "UGC"
    avatar_id: str = ""
    photos: list[str] = []
    script: str = ""
    scene: str = ""
    guide: str = ""
    product: str = ""
    requests: list[str] | None = None
    hook: str = ""
    resolution: str = "720p"
    duration: int = 12
    audio: bool = True
    use_reference: bool = False  # 📼 원본 구성 레퍼런스(ad reference)로 만들기
    ref_avatar: bool = False     # 레퍼런스 모드에서도 아바타 넣기 (기본: 안 넣음)


class TemplateDraftRequest(BaseModel):
    index: int | None = None
    title: str = ""
    format: str = ""
    lines: list[str] = []
    cta: str = ""
    hook: str = ""
    guide: str = ""


class TemplateReferenceRequest(BaseModel):
    trim: bool = True  # 앞 15초만 (만드는 영상이 12~15초라서)


class TemplateTakeRequest(BaseModel):
    take_id: str | None = None
    replace: bool = False
    append: bool = False  # ➕ 기존 씬 뒤에 이어 붙이기


def create_template_router(outputs_dir_provider: Callable[[], Path], settings_provider: Callable[[], object]) -> APIRouter:
    router = APIRouter(tags=["template"])
    base = "/api/projects/{project_id}/template"

    def pdir(outputs: Path, project_id: str) -> Path:
        try:
            read_project(outputs, project_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return outputs / project_id

    def ui(path: Path, project_id: str) -> dict:
        from app.production.template_video import state_for_ui

        return state_for_ui(path, project_id)

    def call(project_id: str, outputs: Path, fn) -> dict:
        path = pdir(outputs, project_id)
        try:
            fn(path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return ui(path, project_id)

    @router.get(base)
    def template_state(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        return ui(pdir(outputs, project_id), project_id)

    @router.post(base + "/generate")
    def template_generate(project_id: str, body: TemplateGenerateRequest, outputs: Path = Depends(outputs_dir_provider)):
        """⑦ 템플릿으로 한 편 만들기 (몇 분 걸림 · 크레딧 사용)."""
        from app.production.template_video import generate

        return call(project_id, outputs, lambda p: generate(p, body.model_dump()))

    @router.post(base + "/draft")
    def template_draft(project_id: str, body: TemplateDraftRequest, outputs: Path = Depends(outputs_dir_provider)):
        """⑤ 기획 1편 → ⑥ 템플릿 칸 채우기."""
        from app.production.template_video import set_draft

        return call(project_id, outputs, lambda p: set_draft(p, body.model_dump()))

    @router.post(base + "/preview")
    def template_preview(project_id: str, body: TemplateGenerateRequest, outputs: Path = Depends(outputs_dir_provider)):
        """③ 만들기 전 확인 — 실제로 보낼 프롬프트·설정·크레딧 (크레딧 안 씀)."""
        from app.production.template_video import preview

        return preview(pdir(outputs, project_id), body.model_dump())

    @router.post(base + "/reference")
    def template_reference(project_id: str, body: TemplateReferenceRequest | None = None, outputs: Path = Depends(outputs_dir_provider)):
        """📼 원본 영상 → (H.264·720p·앞 15초로 변환) → Higgsfield 분석 → 원본 구성 레퍼런스 (몇 분 걸림)."""
        from app.production.template_video import create_reference

        trim = True if body is None else body.trim
        return call(project_id, outputs, lambda p: create_reference(p, trim=trim))

    @router.post(base + "/reference/upload")
    async def template_reference_upload(project_id: str, file: UploadFile = File(...), outputs: Path = Depends(outputs_dir_provider)):
        """원본 영상을 직접 올리기 (② 가이드 원본 대신)."""
        from app.production.template_video import clear_reference, tdir

        path = pdir(outputs, project_id)
        data = await file.read()
        if not (file.filename or "").lower().endswith((".mp4", ".mov", ".m4v", ".webm")) or len(data) < 10000:
            raise HTTPException(status_code=400, detail="mp4·mov·webm 영상 파일을 올려 주세요")
        if len(data) > 300 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="영상이 너무 커요 (300MB 이하)")
        clear_reference(path)
        (tdir(path) / "reference_source.mp4").write_bytes(data)
        return ui(path, project_id)

    @router.delete(base + "/reference")
    def template_reference_clear(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.template_video import clear_reference

        return call(project_id, outputs, clear_reference)

    @router.get(base + "/reference/source")
    def template_reference_source(project_id: str, request: Request, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.router import range_response
        from app.production.template_video import reference_source

        f = reference_source(pdir(outputs, project_id))
        if f is None:
            raise HTTPException(status_code=404, detail="원본 영상이 없어요")
        partial = range_response(f, "video/mp4", request.headers.get("range"))
        return partial if partial is not None else FileResponse(str(f), media_type="video/mp4", headers={"Accept-Ranges": "bytes"})

    @router.post(base + "/select")
    def template_select(project_id: str, body: TemplateTakeRequest, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.template_video import select_take

        return call(project_id, outputs, lambda p: select_take(p, body.take_id or ""))

    @router.delete(base + "/takes/{take_id}")
    def template_delete(project_id: str, take_id: str, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.template_video import delete_take

        return call(project_id, outputs, lambda p: delete_take(p, take_id))

    @router.post(base + "/import")
    def template_import(project_id: str, body: TemplateTakeRequest, outputs: Path = Depends(outputs_dir_provider),
                        settings=Depends(settings_provider)):
        """🎬 씬별 후작업으로: 장면 전환마다 씬 · 템플릿 목소리를 씬별 나레이션으로 · 받아쓰기로 자막."""
        from app.production.template_video import import_take

        return call(project_id, outputs, lambda p: import_take(p, body.take_id, settings=settings, replace=body.replace, append=body.append))

    @router.get(base + "/file/{name}")
    def template_file(project_id: str, name: str, request: Request, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.router import range_response
        from app.production.template_video import take_file

        try:
            f = take_file(pdir(outputs, project_id), name)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        partial = range_response(f, "video/mp4", request.headers.get("range"))
        return partial if partial is not None else FileResponse(str(f), media_type="video/mp4", headers={"Accept-Ranges": "bytes"})

    return router
