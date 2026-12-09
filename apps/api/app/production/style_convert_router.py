"""✨ 직접 스타일 입력 → 프롬프트 변환 / 내 스타일 저장 API."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app.production.style_convert import convert_style, delete_style, list_saved_styles, openai_asker, save_style


class StyleConvertRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description: str
    # False = AI 없이 키워드 변환만
    use_ai: bool = True


class SavedStyleRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    source_text: str = ""
    style_hint: str
    image_directive: str = ""
    video_directive: str = ""
    world_hint: str = ""


def create_style_convert_router(repo_root_provider: Callable[[], Path], settings_provider: Callable) -> APIRouter:
    router = APIRouter(tags=["style"])

    def config_dir(root: Path) -> Path:
        return root / "config"

    @router.post("/api/style/convert")
    def post_convert(req: StyleConvertRequest, settings=Depends(settings_provider)):
        asker = None
        if req.use_ai and getattr(settings, "openai_api_key", ""):
            asker = openai_asker(settings.openai_api_key, getattr(settings, "openai_analysis_model", "") or "gpt-4.1-mini")
        try:
            return convert_style(req.description, asker)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/style/saved")
    def get_saved(root: Path = Depends(repo_root_provider)):
        return {"styles": list_saved_styles(config_dir(root))}

    @router.post("/api/style/saved")
    def post_saved(req: SavedStyleRequest, root: Path = Depends(repo_root_provider)):
        try:
            entry = save_style(config_dir(root), req.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"saved": entry, "styles": list_saved_styles(config_dir(root))}

    @router.delete("/api/style/saved/{style_id}")
    def remove_saved(style_id: str, root: Path = Depends(repo_root_provider)):
        if not delete_style(config_dir(root), style_id):
            raise HTTPException(status_code=404, detail="저장된 스타일을 찾지 못했어요.")
        return {"styles": list_saved_styles(config_dir(root))}

    return router
