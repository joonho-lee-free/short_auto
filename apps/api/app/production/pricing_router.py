"""💳 크레딧 요금표 / 프로젝트 크레딧 사용 기록 / 씬별 영상 모델·길이 지정 API."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app.core.settings import AppSettings
from app.production.pricing import (
    PricingUpdateRequest,
    load_pricing,
    summarize_usage,
    update_pricing,
)
from app.projects.service import read_project


class SceneVideoSettingsRequest(BaseModel):
    """씬 카드에서 이 씬의 영상 모델/길이/이미지 비율만 바꿀 때. None인 항목은 그대로 둡니다."""

    model_config = ConfigDict(extra="ignore")

    # "" = 프로젝트 기본 모델로 되돌림
    video_model: str | None = None
    video_duration: float | None = None
    # "" = 전체 기본 비율로 되돌림
    image_aspect: Literal["", "9:16", "1:1"] | None = None


def create_pricing_router(
    repo_root_provider: Callable[[], Path],
    outputs_dir_provider: Callable[[], Path],
    settings_provider: Callable[[], AppSettings],
) -> APIRouter:
    router = APIRouter(tags=["pricing"])

    def project_dir(outputs_dir: Path, project_id: str) -> Path:
        read_project(outputs_dir, project_id)
        return outputs_dir / project_id

    @router.get("/api/pricing")
    def get_pricing(root: Path = Depends(repo_root_provider)):
        return load_pricing(root).model_dump()

    @router.put("/api/pricing")
    def put_pricing(req: PricingUpdateRequest, root: Path = Depends(repo_root_provider)):
        try:
            return update_pricing(root, req).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/projects/{project_id}/production/credits")
    def get_project_credits(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        try:
            path = project_dir(outputs, project_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return summarize_usage(path).model_dump()

    @router.put("/api/projects/{project_id}/production/scenes/{scene_id}/video-settings")
    def put_scene_video_settings(
        project_id: str,
        scene_id: int,
        req: SceneVideoSettingsRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        from app.production.service import get_production_state
        from app.production.structured_scenes import (
            _read_video_scenes,
            _write_video_scenes,
            update_scene_structure,
        )

        try:
            path = project_dir(outputs, project_id)
            if req.video_model is not None or req.image_aspect is not None:
                scenes = _read_video_scenes(path)
                target = next((sc for sc in scenes if int(sc.get("scene_id", 0)) == scene_id), None)
                if target is None:
                    raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")
                if req.video_model is not None:
                    target["video_model"] = req.video_model.strip() or None
                if req.image_aspect is not None:
                    target["image_aspect"] = req.image_aspect or None
                _write_video_scenes(path, scenes)
            if req.video_duration is not None:
                if req.video_duration <= 0:
                    raise ValueError("영상 길이는 0보다 커야 합니다.")
                # 길이 변경은 기존 씬 수정 로직(타임라인 재계산 포함)을 그대로 사용
                update_scene_structure(path, scene_id, settings, video_duration=req.video_duration)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    return router
