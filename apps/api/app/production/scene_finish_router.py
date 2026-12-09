"""🎬 씬 마무리 API: 씬 자막 직접 수정 · 씬 최종 클립(영상 + 음성 + 자막) 만들기."""

from __future__ import annotations

from pathlib import Path
from typing import Callable
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from app.production.scene_clips import VARIANTS, build_scene_clip, clip_path, clips_status, normalize_variant
from app.projects.service import read_project


class SceneSubtitlesRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # 자막 화면 목록 (각 항목 = 한 화면, 줄바꿈 \n). None 또는 빈 목록 = 자동 나누기로 되돌림
    cues: list[str] | None = None
    # 저장 후 이 씬 미리보기(최종 클립)를 바로 다시 만들지
    rebuild_preview: bool = True


class MergeOptionsRequest(BaseModel):
    """씬 카드 [합치기] 체크박스. None인 항목은 그대로."""

    model_config = ConfigDict(extra="ignore")

    voice: bool | None = None
    subtitles: bool | None = None
    # 🌊 영상 원래 소리 섞기
    ambient: bool | None = None
    # 저장 후 바로 다시 합칠지
    rebuild: bool = False


class SubtitleFxRequest(BaseModel):
    """🎬 이 씬만 자막 효과. 빈 값(None/"") = 전체 설정 따름."""

    model_config = ConfigDict(extra="ignore")

    animation: str | None = None
    highlight_color: str | None = None
    auto_highlight: bool | None = None
    rebuild: bool = False


class AllClipsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    variants: list[str] = ["full"]
    # 비우면 전체 씬
    scene_ids: list[int] | None = None


def create_scene_finish_router(outputs_dir_provider: Callable[[], Path], settings_provider: Callable[[], object] | None = None) -> APIRouter:
    router = APIRouter(tags=["scene-finish"])
    scene_base = "/api/projects/{project_id}/production/scenes/{scene_id}"

    def project_dir(outputs_dir: Path, project_id: str) -> Path:
        try:
            read_project(outputs_dir, project_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return outputs_dir / project_id

    def find_scene(path: Path, scene_id: int) -> dict:
        from app.production.structured_scenes import _read_video_scenes

        sc = next((s for s in _read_video_scenes(path) if int(s.get("scene_id", 0)) == scene_id), None)
        if sc is None:
            raise HTTPException(status_code=404, detail=f"Scene {scene_id}를 찾을 수 없습니다.")
        return sc

    def clip_info(path: Path, project_id: str, scene_id: int) -> dict:
        """버전별 저장된 클립 정보 {variant: {...}}"""
        url_base = f"/api/projects/{quote(project_id)}/production/scenes/{scene_id}/final-clip"
        return clips_status(path, scene_id, url_base)

    @router.get(scene_base + "/subtitles")
    def get_scene_subtitles(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.scene_subtitles import describe_scene_subtitles

        path = project_dir(outputs, project_id)
        data = describe_scene_subtitles(path, find_scene(path, scene_id))
        data["final_clips"] = clip_info(path, project_id, scene_id)
        return data

    @router.put(scene_base + "/subtitles")
    def put_scene_subtitles(
        project_id: str,
        scene_id: int,
        req: SceneSubtitlesRequest,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        from app.production.scene_subtitles import describe_scene_subtitles
        from app.production.structured_scenes import _read_video_scenes, _write_video_scenes, build_scene_preview

        path = project_dir(outputs, project_id)
        scenes = _read_video_scenes(path)
        target = next((s for s in scenes if int(s.get("scene_id", 0)) == scene_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Scene {scene_id}를 찾을 수 없습니다.")
        cues = [str(c).replace("\r", "").strip() for c in (req.cues or []) if str(c).strip()]
        if cues:
            if len(cues) > 40:
                raise HTTPException(status_code=400, detail="자막 화면은 씬당 40개까지 가능합니다.")
            target["subtitle_cues"] = cues
            target["subtitle_cues_narration"] = str(target.get("narration", ""))
        else:
            target.pop("subtitle_cues", None)
            target.pop("subtitle_cues_narration", None)
        _write_video_scenes(path, scenes)

        warning = ""
        video = path / "scenes" / f"scene_{scene_id:02d}_video.mp4"
        if req.rebuild_preview and video.exists() and video.stat().st_size > 1000:
            try:
                build_scene_preview(path, scene_id)
            except Exception as exc:
                warning = f"자막은 저장했지만 미리보기를 다시 만들지 못했어요: {exc}"
        data = describe_scene_subtitles(path, find_scene(path, scene_id))
        data["final_clips"] = clip_info(path, project_id, scene_id)
        data["warning"] = warning
        return data

    @router.post(scene_base + "/final-clip")
    def make_final_clip(project_id: str, scene_id: int, variant: str = "full", outputs: Path = Depends(outputs_dir_provider)):
        """이 씬 클립을 버전별로 저장 (full=영상+나레이션+자막 / voice=영상+나레이션 / subs=영상+자막 / clean=영상만)."""
        path = project_dir(outputs, project_id)
        find_scene(path, scene_id)
        try:
            result = build_scene_clip(path, scene_id, normalize_variant(variant))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc) or exc.__class__.__name__) from exc
        return {"result": result, "final_clips": clip_info(path, project_id, scene_id)}

    @router.get(scene_base + "/final-clip")
    def download_final_clip(project_id: str, scene_id: int, variant: str = "full", outputs: Path = Depends(outputs_dir_provider)):
        path = project_dir(outputs, project_id)
        try:
            clip = clip_path(path, scene_id, variant)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not clip.exists():
            raise HTTPException(status_code=404, detail="아직 이 버전의 클립이 없어요.")
        return FileResponse(path=str(clip), media_type="video/mp4", filename=clip.name)

    @router.put(scene_base + "/merge-options")
    def put_merge_options(project_id: str, scene_id: int, req: MergeOptionsRequest, outputs: Path = Depends(outputs_dir_provider)):
        """🎞️ 합치기에 성우 / 자막을 넣을지. 완성 영상 씬에서 성우·자막을 켜면 [화면만 교체] 모드로 바뀜."""
        from app.production.service import get_production_state
        from app.production.structured_scenes import _read_video_scenes, _write_video_scenes, build_scene_preview

        path = project_dir(outputs, project_id)
        scenes = _read_video_scenes(path)
        target = next((s for s in scenes if int(s.get("scene_id", 0)) == scene_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Scene {scene_id}를 찾을 수 없습니다.")
        if req.voice is not None:
            target["merge_voice"] = bool(req.voice)
        if req.subtitles is not None:
            target["merge_subtitles"] = bool(req.subtitles)
        if req.ambient is not None:
            target["merge_ambient"] = bool(req.ambient)
            target["ambient_choice"] = True  # 직접 고른 값 (기본은 원래 소리 뺌)
        turned_on = bool(req.voice) or bool(req.subtitles)
        if target.get("clip_mode") == "finished" and turned_on:
            # 완성 영상(영상 소리 그대로)에 성우/자막을 입히려면 화면만 교체 모드여야 함
            target["clip_mode"] = "video"
        _write_video_scenes(path, scenes)
        if req.rebuild:
            try:
                build_scene_preview(path, scene_id)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"설정은 저장했지만 다시 합치지 못했어요: {exc}") from exc
        return get_production_state(path, project_id).model_dump()

    @router.put(scene_base + "/subtitle-fx")
    def put_subtitle_fx(project_id: str, scene_id: int, req: SubtitleFxRequest, outputs: Path = Depends(outputs_dir_provider)):
        """🎬 이 씬만 자막 등장 효과·강조 색 다르게 (다른 씬은 전체 자막 설정 그대로)."""
        from app.production.service import get_production_state
        from app.production.structured_scenes import _read_video_scenes, _write_video_scenes, build_scene_preview, preview_path
        from app.production.subtitle_style import normalize_scene_fx

        path = project_dir(outputs, project_id)
        scenes = _read_video_scenes(path)
        target = next((s for s in scenes if int(s.get("scene_id", 0)) == scene_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Scene {scene_id}를 찾을 수 없습니다.")
        fx = normalize_scene_fx(req.model_dump(exclude={"rebuild"}))
        if fx:
            target["subtitle_fx"] = fx
        else:
            target.pop("subtitle_fx", None)
        _write_video_scenes(path, scenes)
        if req.rebuild and preview_path(path, scene_id).exists():
            try:
                build_scene_preview(path, scene_id)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"설정은 저장했지만 다시 합치지 못했어요: {exc}") from exc
        return get_production_state(path, project_id).model_dump()

    @router.delete(scene_base)
    def delete_scene_endpoint(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        """🗑️ 씬 삭제 (대본·씬 카드에서 빠지고, 뒤 씬 번호가 당겨짐. 지운 씬 에셋은 scenes/_removed_last/ 에 보관)."""
        from app.production.service import get_production_state
        from app.production.structured_scenes import delete_scene

        path = project_dir(outputs, project_id)
        find_scene(path, scene_id)
        if settings_provider is None:
            raise HTTPException(status_code=500, detail="settings provider missing")
        try:
            delete_scene(path, settings_provider(), scene_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc) or exc.__class__.__name__) from exc
        return get_production_state(path, project_id).model_dump()

    # ------------------------------------------------------------------
    # 🎬 전체 합치기 설정: 씬 선택·순서 / 대제목 / 위·아래 띠
    # ------------------------------------------------------------------
    merge_base = "/api/projects/{project_id}/production/merge-settings"

    def _subtitle_pos(path: Path, width: int, height: int) -> dict:
        try:
            from app.production.subtitle_style import effective_offset_pct, read_subtitle_style

            st = read_subtitle_style(path)
            return {
                "position": st.get("position", "bottom"),
                "offset_pct": round(effective_offset_pct(st, width, height), 1),
                "auto": st.get("offset_pct") is None,
                "custom_xy": st.get("pos_x") is not None,
            }
        except Exception:
            return {}

    def merge_settings_payload(path: Path, project_id: str) -> dict:
        from app.production.merge_compose import band_boxes_pct, merge_plan, read_settings, title_layout
        from app.production.project_settings import get_frame_size

        settings = read_settings(path)
        width, height = get_frame_size(path)
        try:
            lay = title_layout(settings, path, width, height)
        except Exception:
            lay = []
        preview = path / "scenes" / "merge_title_preview.png"
        return {
            "settings": settings,
            "plan": merge_plan(path, settings),
            "title_shrunk": [ln["text"] for ln in lay if ln.get("shrunk")],
            "band_boxes": band_boxes_pct(settings, path, width, height),
            "subtitle_pos": _subtitle_pos(path, width, height),
            "preview_url": (
                f"/api/projects/{quote(project_id)}/production/merge-settings/preview.png" if preview.exists() else None
            ),
            "preview_mtime": preview.stat().st_mtime if preview.exists() else None,
        }

    @router.get(merge_base)
    def get_merge_settings(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        path = project_dir(outputs, project_id)
        return merge_settings_payload(path, project_id)

    @router.put(merge_base)
    def put_merge_settings(project_id: str, body: dict, outputs: Path = Depends(outputs_dir_provider)):
        """설정 저장. body = {order?, excluded?, title?, top_band?, bottom_band?} (보낸 항목만 바뀜)."""
        from app.production.merge_compose import read_settings, write_settings
        from app.production.service import get_production_state

        path = project_dir(outputs, project_id)
        current = read_settings(path)
        for key in ("order", "excluded", "title", "top_band", "bottom_band"):
            if key in body:
                if isinstance(current.get(key), dict) and isinstance(body[key], dict):
                    merged = dict(current[key])
                    merged.update(body[key])
                    current[key] = merged
                else:
                    current[key] = body[key]
        write_settings(path, current)
        data = merge_settings_payload(path, project_id)
        data["state"] = get_production_state(path, project_id).model_dump()
        return data

    @router.post(merge_base + "/preview")
    def make_merge_preview(project_id: str, body: dict | None = None, outputs: Path = Depends(outputs_dir_provider)):
        """첫 번째 고른 씬 화면에 대제목·위아래 띠·자막 예시를 얹은 미리보기 이미지.
        body 로 지금 화면의 설정(title / top_band / bottom_band)을 같이 보내면 먼저 저장한 뒤 그립니다 (저장 순서 꼬임 방지)."""
        from app.production.merge_compose import read_settings, render_overlay_preview, write_settings

        path = project_dir(outputs, project_id)
        if body:
            current = read_settings(path)
            for key in ("title", "top_band", "bottom_band"):
                if isinstance(body.get(key), dict):
                    merged = dict(current[key])
                    merged.update(body[key])
                    current[key] = merged
            write_settings(path, current)
        try:
            render_overlay_preview(path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc
        return merge_settings_payload(path, project_id)

    @router.get(merge_base + "/preview.png")
    def get_merge_preview(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        path = project_dir(outputs, project_id) / "scenes" / "merge_title_preview.png"
        if not path.exists():
            raise HTTPException(status_code=404, detail="미리보기가 없어요.")
        return FileResponse(path=str(path), media_type="image/png")

    @router.post("/api/projects/{project_id}/production/final-clips")
    def make_all_clips(project_id: str, req: AllClipsRequest, outputs: Path = Depends(outputs_dir_provider)):
        """전체(또는 고른) 씬을 고른 버전들로 한 번에 저장. 실패한 씬은 건너뛰고 이유를 알려줍니다."""
        from app.production.structured_scenes import _read_video_scenes

        path = project_dir(outputs, project_id)
        try:
            variants = list(dict.fromkeys(normalize_variant(v) for v in (req.variants or ["full"])))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        ids = [int(sc.get("scene_id", 0)) for sc in _read_video_scenes(path)]
        if req.scene_ids:
            wanted = set(req.scene_ids)
            ids = [i for i in ids if i in wanted]
        if not ids:
            raise HTTPException(status_code=400, detail="씬이 없습니다.")
        done: list[dict] = []
        failed: list[dict] = []
        for sid in ids:
            for v in variants:
                try:
                    r = build_scene_clip(path, sid, v)
                    done.append({"scene_id": sid, "variant": v, "path": r["path"], "subtitle_error": r.get("subtitle_error", "")})
                except Exception as exc:
                    failed.append({"scene_id": sid, "variant": v, "error": str(exc) or exc.__class__.__name__})
        return {
            "saved_dir": str(path / "final_clips"),
            "done": done,
            "failed": failed,
            "labels": {k: v["label"] for k, v in VARIANTS.items()},
        }

    return router
