"""🖼️ 이미지로 움직이기 (무료) API — 씬별 만들기 · 화면 고르기(🖼️ 이미지 무빙 / 🎬 영상) · 영상 없는 씬 일괄."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app.projects.service import read_project


class StillMotionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    motion: str = "zoom_in"
    strength: str = "normal"
    focus: str = "center"
    use: bool = True


class VideoChoiceRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    choice: str  # motion | video


class AutoMotionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prev: str = ""  # 바로 앞 씬 움직임 (겹치지 않게)
    index: int = 0
    strength: str = "normal"  # 🐢 weak / normal / 🐇 strong (전체 속도)


class StillMotionBulkRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    strength: str = "normal"


def create_still_motion_router(outputs_dir_provider: Callable[[], Path], settings_provider: Callable[[], object]) -> APIRouter:
    router = APIRouter(tags=["still-motion"])
    base = "/api/projects/{project_id}/production"

    def pdir(outputs: Path, project_id: str) -> Path:
        try:
            read_project(outputs, project_id)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=404, detail=str(exc) or "프로젝트를 찾을 수 없어요") from exc
        return outputs / project_id

    def state(path: Path, project_id: str) -> dict:
        from app.production.service import get_production_state

        return get_production_state(path, project_id).model_dump()

    def run(fn):
        try:
            return fn()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=str(exc) or exc.__class__.__name__) from exc

    @router.get(base + "/still-motions")
    def still_motion_options():
        from app.production.still_motion import MOTIONS, STRENGTH

        return {"motions": [{"key": k, "label": v} for k, v in MOTIONS.items()], "strengths": list(STRENGTH)}

    @router.post(base + "/scenes/{scene_id}/still-motion")
    def make_still_motion(project_id: str, scene_id: int, body: StillMotionRequest, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.still_motion import make

        path = pdir(outputs, project_id)
        run(lambda: make(path, scene_id, body.motion, body.strength, body.use, body.focus))
        return state(path, project_id)

    @router.post(base + "/scenes/{scene_id}/still-motion-auto")
    def auto_still_motion(project_id: str, scene_id: int, body: AutoMotionRequest, outputs: Path = Depends(outputs_dir_provider),
                          settings=Depends(settings_provider)):
        """🖼️ 전체 씬 이미지로 움직이기 — 씬 하나씩 (화면에서 씬 순서대로 부름)."""
        from app.production.still_motion import auto_scene

        path = pdir(outputs, project_id)
        return {"result": run(lambda: auto_scene(path, scene_id, settings, body.prev, body.index, body.strength)), "state": state(path, project_id)}

    @router.put(base + "/scenes/{scene_id}/video-choice")
    def set_video_choice(project_id: str, scene_id: int, body: VideoChoiceRequest, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.still_motion import choose

        path = pdir(outputs, project_id)
        run(lambda: choose(path, scene_id, body.choice))
        return state(path, project_id)

    @router.post(base + "/still-motion-missing")
    def make_missing_motions(project_id: str, body: StillMotionBulkRequest, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.still_motion import make_missing

        path = pdir(outputs, project_id)
        done = run(lambda: make_missing(path, body.strength))
        return {**state(path, project_id), "still_motion_done": done}

    return router
