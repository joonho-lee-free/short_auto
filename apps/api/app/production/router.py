from __future__ import annotations

from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from app.core.settings import AppSettings
from app.jobs.service import append_job, update_job_state
from app.production.models import (
    ApplyAllScenesRequest,
    CharacterFromSceneRequest,
    CharacterGenerateRequest,
    CharacterUploadRequest,
    FeedbackRegenerateRequest,
    ProductionSettingsRequest,
    ProductionState,
    RenderShortsRequest,
    SaveStudioScenesRequest,
    StudioAutoPromptRequest,
    StudioBulkStyleRequest,
    StudioSplitScriptRequest,
    SupportingCharacterCreateRequest,
    SupportingCharacterRegenerateRequest,
    SupportingCharacterUpdateRequest,
    UpdateScenePromptsRequest,
    UpdateSceneStructureRequest,
    InsertLibrarySceneRequest,
    InsertSceneRequest,
    SubtitleSampleRequest,
    UploadSceneImageRequest,
    VoiceSampleRequest,
)
from app.production.project_settings import write_production_settings
from app.production.structured_scenes import (
    apply_production_settings_to_all_scenes,
    build_scene_preview,
    delete_uploaded_opening,
    generate_scene_voice,
    generate_voice_sample,
    merge_all_scenes,
    add_to_library,
    clear_scene_clip_mode,
    delete_from_library,
    insert_library_scene,
    insert_scene,
    library_dir,
    list_library,
    save_scene_clip,
    render_subtitle_sample,
    save_uploaded_scene_image,
    update_scene_structure,
)
from app.production.characters import (
    CHARACTERS_DIR_NAME,
    create_supporting_character,
    delete_supporting_character,
    regenerate_supporting_character,
    update_supporting_character,
)
from app.production.service import (
    CHARACTER_REF_FILENAME,
    CONCEPT_KIT_FILENAME,
    RAW_STT_FILENAME,
    SCENE_DATA_FILENAME,
    SCENES_DIR_NAME,
    TTS_AUDIO_FILENAME,
    VIDEO_SCENES_FILENAME,
    align_subtitles_and_scenes_for_project,
    apply_bulk_style_to_studio_scenes,
    delete_character_reference,
    generate_character_reference_image,
    generate_concept_kit_and_video_scenes,
    generate_scene_image_for_project,
    generate_scene_video_for_project,
    generate_studio_scene_prompt_from_narration,
    generate_tts_for_project,
    get_production_state,
    pass_continuity_frame_to_next_scene,
    refine_and_regenerate_scene,
    save_character_reference_image,
    save_studio_scenes_for_project,
    set_character_reference_from_scene,
    split_raw_script_into_studio_scenes,
    update_scene_prompts_for_project,
)
from app.production.renderer import render_final_shorts, render_studio_shorts
from app.projects.service import read_project, save_project




def range_response(file_path: Path, media_type: str, range_header: str | None) -> Response | None:
    """브라우저 영상 플레이어가 진행 바를 옮길 때 보내는 'Range: bytes=a-b' 요청에 206 으로 그 부분만 돌려줌."""
    if not range_header or not range_header.startswith("bytes="):
        return None
    size = file_path.stat().st_size
    try:
        first = range_header[6:].split(",")[0].strip()
        a, b = first.split("-", 1)
        if a == "":
            start, end = max(0, size - int(b)), size - 1
        else:
            start, end = int(a), (int(b) if b else size - 1)
    except ValueError:
        return None
    end = min(end, size - 1)
    if start > end or start >= size:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    with file_path.open("rb") as f:
        f.seek(start)
        data = f.read(end - start + 1)
    return Response(content=data, status_code=206, media_type=media_type, headers={
        "Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes", "Content-Length": str(len(data)),
        "Cache-Control": "no-cache, no-store, must-revalidate"})


def _tts_name(path: Path) -> str:
    """전체 나레이션 파일 이름 (예: output_1.4x.wav)."""
    from app.production.project_settings import tts_audio_path

    return tts_audio_path(path).name

def create_production_router(
    outputs_dir_provider: Callable[[], Path],
    settings_provider: Callable[[], AppSettings],
) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{project_id}/production", tags=["production"])

    def project_dir(outputs_dir: Path, project_id: str) -> Path:
        read_project(outputs_dir, project_id)
        return outputs_dir / project_id

    def fail_job(outputs_dir: Path, project_id: str, job_id: str | None, message: str) -> None:
        if job_id is None:
            return
        update_job_state(outputs_dir, project_id, job_id, "failed", message, error_message=message)

    @router.get("", response_model=ProductionState)
    def get_state(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        try:
            path = project_dir(outputs, project_id)
            return get_production_state(path, project_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc

    @router.get("/audio")
    def get_audio(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        try:
            path = project_dir(outputs, project_id)
            from app.production.project_settings import tts_audio_path

            audio_path = tts_audio_path(path)
            if not audio_path.exists():
                raise HTTPException(status_code=404, detail="TTS audio not found")
            return FileResponse(path=str(audio_path), media_type="audio/wav", filename=audio_path.name)
        except HTTPException:
            raise
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc

    @router.post("/tts")
    def generate_tts(
        project_id: str,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        job_id: str | None = None
        try:
            path = project_dir(outputs, project_id)
            job = append_job(
                outputs,
                project_id,
                "production_tts",
                "Generate TTS audio",
                input_paths=["final_script.md"],
                provider="qwen3_tts",
                command="generate_voice_clone",
            )
            job_id = job.job_id
            update_job_state(outputs, project_id, job.job_id, "running", "Generating TTS voice with Qwen3-TTS")

            generate_tts_for_project(path, settings)

            update_job_state(outputs, project_id, job.job_id, "running", "Transcribing and aligning scenes")
            align_subtitles_and_scenes_for_project(path, settings)

            project = read_project(outputs, project_id)
            from app.production.project_settings import tts_audio_path

            project.generated_files["tts_audio"] = tts_audio_path(path).name
            project.generated_files["raw_stt"] = RAW_STT_FILENAME
            project.generated_files["scene_data"] = SCENE_DATA_FILENAME
            for status in project.step_statuses:
                if status.name == "Production":
                    status.state = "succeeded"
                    status.message = "TTS and scene alignment complete."
                elif status.name == "Render":
                    status.state = "waiting"
                    status.message = "Ready for visual concept & Remotion rendering."
            save_project(outputs, project)

            update_job_state(
                outputs,
                project_id,
                job.job_id,
                "succeeded",
                "TTS audio and scene data generated successfully",
                output_paths=[_tts_name(path), RAW_STT_FILENAME, SCENE_DATA_FILENAME],
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            fail_job(outputs, project_id, job_id, message)
            raise HTTPException(status_code=400, detail=message) from exc

    @router.post("/align")
    def align_scenes(
        project_id: str,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        job_id: str | None = None
        try:
            path = project_dir(outputs, project_id)
            job = append_job(
                outputs,
                project_id,
                "production_align",
                "Align subtitles and split scenes",
                input_paths=[_tts_name(path), "final_script.md"],
                provider="openai",
                command="whisper-1",
            )
            job_id = job.job_id
            update_job_state(outputs, project_id, job.job_id, "running", "Transcribing and aligning scenes")

            align_subtitles_and_scenes_for_project(path, settings)

            project = read_project(outputs, project_id)
            project.generated_files["raw_stt"] = RAW_STT_FILENAME
            project.generated_files["scene_data"] = SCENE_DATA_FILENAME
            for status in project.step_statuses:
                if status.name == "Production":
                    status.state = "succeeded"
                    status.message = "TTS and scene alignment complete."
                elif status.name == "Render":
                    status.state = "waiting"
                    status.message = "Ready for visual concept & Remotion rendering."
            save_project(outputs, project)

            update_job_state(
                outputs,
                project_id,
                job.job_id,
                "succeeded",
                "Subtitles and scene data aligned successfully",
                output_paths=[RAW_STT_FILENAME, SCENE_DATA_FILENAME],
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            fail_job(outputs, project_id, job_id, message)
            raise HTTPException(status_code=400, detail=message) from exc

    @router.get("/scenes/{filename}")
    def get_scene_image(project_id: str, filename: str, request: Request, outputs: Path = Depends(outputs_dir_provider)):
        try:
            path = project_dir(outputs, project_id)
            file_path = path / SCENES_DIR_NAME / filename
            if not file_path.exists():
                raise HTTPException(status_code=404, detail="Scene asset not found")
            if filename.endswith(".mp4"):
                media_type = "video/mp4"
            elif filename.endswith(".wav"):
                media_type = "audio/wav"
            else:
                media_type = "image/png"
            partial = range_response(file_path, media_type, request.headers.get("range"))
            if partial is not None:
                return partial  # 🎚️ 영상 진행 바로 장면 옮기기 (구간 요청)
            return FileResponse(
                path=str(file_path),
                media_type=media_type,
                headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Accept-Ranges": "bytes"}
            )
        except HTTPException:
            raise
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc

    @router.get("/character-ref")
    def get_character_ref_image(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        try:
            path = project_dir(outputs, project_id)
            file_path = path / CHARACTER_REF_FILENAME
            if not file_path.exists():
                raise HTTPException(status_code=404, detail="Character reference image not found")
            return FileResponse(
                path=str(file_path),
                media_type="image/png",
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
        except HTTPException:
            raise
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc

    @router.post("/character-ref/upload")
    def upload_character_ref(
        project_id: str,
        req: CharacterUploadRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            save_character_reference_image(
                project_dir=path,
                data_url=req.data_url,
                description=req.description,
                settings=settings,
                scene_id=req.scene_id,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/character-ref/generate")
    def generate_character_ref(
        project_id: str,
        req: CharacterGenerateRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            generate_character_reference_image(
                project_dir=path,
                prompt=req.prompt,
                model_name=req.model,
                style_hint=req.style_hint,
                settings=settings,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # 🎭 조연 캐릭터 (추가 / 이미지 다시 만들기 / 수정 / 삭제)
    # ------------------------------------------------------------------
    @router.get("/characters/{char_id}/image")
    def get_supporting_character_image(project_id: str, char_id: str, outputs: Path = Depends(outputs_dir_provider)):
        try:
            path = project_dir(outputs, project_id)
            if not char_id.isalnum():
                raise HTTPException(status_code=400, detail="Invalid character id")
            file_path = path / CHARACTERS_DIR_NAME / f"char_{char_id}.png"
            if not file_path.exists():
                raise HTTPException(status_code=404, detail="Character image not found")
            return FileResponse(
                path=str(file_path),
                media_type="image/png",
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
        except HTTPException:
            raise
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc

    @router.post("/characters")
    def create_supporting_character_endpoint(
        project_id: str,
        req: SupportingCharacterCreateRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            create_supporting_character(
                path,
                req.name,
                req.description,
                settings,
                model_name=req.model,
                style_hint=req.style_hint,
                data_url=req.data_url,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/characters/{char_id}/regenerate")
    def regenerate_supporting_character_endpoint(
        project_id: str,
        char_id: str,
        req: SupportingCharacterRegenerateRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            regenerate_supporting_character(
                path,
                char_id,
                settings,
                description=req.description,
                model_name=req.model,
                style_hint=req.style_hint,
                data_url=req.data_url,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.put("/characters/{char_id}")
    def update_supporting_character_endpoint(
        project_id: str,
        char_id: str,
        req: SupportingCharacterUpdateRequest,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            update_supporting_character(path, char_id, name=req.name, description=req.description, dna=req.dna)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.delete("/characters/{char_id}")
    def delete_supporting_character_endpoint(
        project_id: str,
        char_id: str,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            delete_supporting_character(path, char_id)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/character-ref/from-scene")
    def set_character_ref_from_scene(
        project_id: str,
        req: CharacterFromSceneRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            set_character_reference_from_scene(
                project_dir=path,
                scene_id=req.scene_id,
                description=req.description,
                settings=settings,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/character-ref")
    def delete_character_ref(
        project_id: str,
        scene_id: int | None = None,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            delete_character_reference(project_dir=path, scene_id=scene_id)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/concepts")
    def generate_concepts(
        project_id: str,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        job_id: str | None = None
        try:
            path = project_dir(outputs, project_id)
            job = append_job(
                outputs,
                project_id,
                "production_concepts",
                "Generate visual concept kit and continuous video scenes",
                input_paths=["final_script.md", SCENE_DATA_FILENAME],
                provider="openai",
                command="generate_concepts",
            )
            job_id = job.job_id
            update_job_state(outputs, project_id, job.job_id, "running", "Designing concept kit and continuity video scenes")

            generate_concept_kit_and_video_scenes(path, settings)

            project = read_project(outputs, project_id)
            project.generated_files["concept_kit"] = CONCEPT_KIT_FILENAME
            project.generated_files["video_scenes"] = VIDEO_SCENES_FILENAME
            save_project(outputs, project)

            update_job_state(
                outputs,
                project_id,
                job.job_id,
                "succeeded",
                "Concept kit and continuous video scenes created",
                output_paths=[CONCEPT_KIT_FILENAME, VIDEO_SCENES_FILENAME],
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            fail_job(outputs, project_id, job_id, message)
            raise HTTPException(status_code=400, detail=message) from exc

    @router.post("/scenes/{scene_id}/image")
    def generate_scene_image(
        project_id: str,
        scene_id: int,
        model: str = "nano_banana_pro",
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            generate_scene_image_for_project(path, scene_id, settings, model_name=model)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/scenes/images")
    def generate_all_scene_images(
        project_id: str,
        model: str = "nano_banana_pro",
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            state = get_production_state(path, project_id)
            for sc in state.video_scenes:
                if not sc.is_locked and not sc.skip:  # ⏭️ 건너뛰기 씬은 만들지 않음
                    generate_scene_image_for_project(path, sc.scene_id, settings, model_name=model)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/scenes/{scene_id}/video")
    def generate_scene_video(
        project_id: str,
        scene_id: int,
        model: str = "grok_video_v15_lite",
        duration: int = 5,
        multi_shots: bool = False,
        match_prev_frame: bool = True,
        include_voiceover: bool = False,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            generate_scene_video_for_project(
                path,
                scene_id,
                settings,
                model_name=model,
                duration=duration,
                multi_shots=multi_shots,
                match_prev_frame=match_prev_frame,
                include_voiceover=include_voiceover,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/scenes/{scene_id}/feedback-regenerate")
    def feedback_regenerate_scene(
        project_id: str,
        scene_id: int,
        req: FeedbackRegenerateRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            refine_and_regenerate_scene(
                path,
                scene_id,
                feedback=req.feedback,
                target=req.target,
                settings=settings,
                model_name=req.model,
                duration=req.duration,
                multi_shots=req.multi_shots,
                match_prev_frame=req.match_prev_frame,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/scenes/{scene_id}/prompts")
    def update_scene_prompts(
        project_id: str,
        scene_id: int,
        req: UpdateScenePromptsRequest,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            update_scene_prompts_for_project(
                path,
                scene_id,
                start_image_prompt=req.start_image_prompt,
                video_prompt=req.video_prompt,
                narration=req.narration,
                target_duration=req.target_duration,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/studio/scenes")
    def save_studio_scenes(
        project_id: str,
        req: SaveStudioScenesRequest,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            save_studio_scenes_for_project(path, [sc.model_dump() for sc in req.scenes])
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/studio/scenes/{scene_id}/auto-prompt")
    def studio_auto_prompt(
        project_id: str,
        scene_id: int,
        req: StudioAutoPromptRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            generate_studio_scene_prompt_from_narration(
                project_dir=path,
                scene_id=scene_id,
                narration=req.narration,
                target_duration=req.target_duration,
                include_voiceover=req.include_voiceover,
                style_hint=req.style_hint,
                settings=settings,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/studio/split-script")
    def studio_split_script(
        project_id: str,
        req: StudioSplitScriptRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            split_raw_script_into_studio_scenes(
                project_dir=path,
                raw_script=req.raw_script,
                default_duration=req.default_duration,
                include_voiceover=req.include_voiceover,
                generate_ai_prompts=req.generate_ai_prompts,
                settings=settings,
                style_hint=req.style_hint,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/studio/apply-style")
    def studio_apply_style(
        project_id: str,
        req: StudioBulkStyleRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            apply_bulk_style_to_studio_scenes(
                project_dir=path,
                style_hint=req.style_hint,
                include_voiceover=req.include_voiceover,
                settings=settings,
                style_id=req.style_id,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/settings")
    def update_production_settings(
        project_id: str,
        req: ProductionSettingsRequest,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """프로젝트 화면비(9:16 / 16:9)와 기본 비주얼 스타일 저장."""
        try:
            path = project_dir(outputs, project_id)
            write_production_settings(
                path,
                aspect_ratio=req.aspect_ratio,
                default_style_id=req.default_style_id,
                default_style_hint=req.default_style_hint,
                image_model=req.image_model,
                video_model=req.video_model,
                image_global_prompt=req.image_global_prompt,
                video_global_prompt=req.video_global_prompt,
                world_setting=req.world_setting,
                image_style_directive=req.image_style_directive,
                video_style_directive=req.video_style_directive,
                style_directive_enabled=req.style_directive_enabled,
                tts_engine=req.tts_engine,
                tts_voice=req.tts_voice,
                tts_instructions=req.tts_instructions,
                subtitle_style=req.subtitle_style,
                tts_speed=req.tts_speed,
                voice_roles=req.voice_roles,
                ambient_volume=req.ambient_volume,
                image_aspect=req.image_aspect,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/settings/sources")
    def settings_sources(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        """📥 제작 설정을 불러올 수 있는 다른 프로젝트 목록."""
        from app.production.project_settings import list_settings_sources

        try:
            return {"sources": list_settings_sources(project_dir(outputs, project_id))}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc

    @router.post("/settings/load-last")
    def load_last_settings(
        project_id: str,
        source_project_id: str | None = None,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """📥 다른 프로젝트의 제작 설정을 이 프로젝트에 불러옴 (source_project_id 없으면 마지막으로 직접 저장한 설정)."""
        from app.production.project_settings import load_last_production_settings

        try:
            path = project_dir(outputs, project_id)
            if not load_last_production_settings(path, source_project_id):
                raise HTTPException(status_code=404, detail="불러올 지난 제작 설정이 없어요. 다른 프로젝트에서 설정을 한 번 저장해 주세요.")
            if source_project_id:
                # 🎬 전체 씬 합치기 설정(대제목·띠·전환 효과)도 같은 프로젝트에서 함께
                from app.production.merge_compose import copy_style_from

                try:
                    copy_style_from(path, path.parent / source_project_id)
                except Exception as exc:  # noqa: BLE001
                    print(f"[Load settings] 합치기 설정 복사 실패: {exc}")
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found") from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/apply-all")
    def apply_all_scenes_endpoint(
        project_id: str,
        req: ApplyAllScenesRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        """스타일 · 주인공 · 화면비 · 이미지/비디오 모델을 전체 씬에 일괄 적용하고 프롬프트를 다시 만듭니다."""
        try:
            path = project_dir(outputs, project_id)
            apply_production_settings_to_all_scenes(
                path,
                settings,
                style_id=req.style_id,
                style_hint=req.style_hint,
                aspect_ratio=req.aspect_ratio,
                image_model=req.image_model,
                video_model=req.video_model,
                image_global_prompt=req.image_global_prompt,
                video_global_prompt=req.video_global_prompt,
                world_setting=req.world_setting,
                image_style_directive=req.image_style_directive,
                video_style_directive=req.video_style_directive,
                style_directive_enabled=req.style_directive_enabled,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/scenes/{scene_id}/voice")
    def generate_scene_voice_endpoint(
        project_id: str,
        scene_id: int,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        """이 씬 나레이션만 성우 음성으로 만듭니다 (영상이 있으면 미리보기도 갱신)."""
        try:
            path = project_dir(outputs, project_id)
            generate_scene_voice(path, scene_id, settings)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/subtitle-sample")
    def subtitle_sample_endpoint(
        project_id: str,
        req: SubtitleSampleRequest,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """현재 자막 스타일로 실제 합치기와 같은 방식(FFmpeg)으로 샘플 화면 한 장을 만듭니다."""
        try:
            path = project_dir(outputs, project_id)
            name = render_subtitle_sample(path, text=req.text, scene_id=req.scene_id)
            return {"url": f"/api/projects/{project_id}/production/scenes/{name}"}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/scenes/insert")
    def insert_scene_endpoint(
        project_id: str,
        req: InsertSceneRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        """➕ 새 씬 추가 (after_scene_id 다음, 없으면 맨 끝). 최종 대본에도 반영됩니다."""
        try:
            path = project_dir(outputs, project_id)
            insert_scene(
                path, settings, after_scene_id=req.after_scene_id, title=req.title, duration=req.duration,
                narration=req.narration, character_action=req.character_action, camera_action=req.camera_action,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/scenes/{scene_id}/upload-video")
    async def upload_scene_video_endpoint(
        project_id: str,
        scene_id: int,
        file: UploadFile = File(...),
        finished: bool = Form(True),
        save_to_library: bool = Form(False),
        library_name: str = Form(""),
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """📤 이 씬 영상을 내 영상으로 교체 (finished=True면 소리 포함 완성 영상 그대로 사용)."""
        path = project_dir(outputs, project_id)
        tmp = path / SCENES_DIR_NAME / f"_incoming_{scene_id:02d}{Path(file.filename or 'clip.mp4').suffix or '.mp4'}"
        try:
            tmp.parent.mkdir(parents=True, exist_ok=True)
            with tmp.open("wb") as fh:
                while chunk := await file.read(1024 * 1024):
                    fh.write(chunk)
            name = library_name.strip() or Path(file.filename or "").stem
            save_scene_clip(path, scene_id, tmp, finished=finished, clip_name=name if finished else "")
            if save_to_library:
                add_to_library(outputs, tmp, name)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc
        finally:
            if tmp.exists():
                tmp.unlink()

    @router.delete("/scenes/{scene_id}/clip-mode")
    def clear_clip_mode_endpoint(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        """완성 영상 표시 해제 (영상은 유지, 합칠 때 나레이션·자막을 다시 입힘)."""
        try:
            path = project_dir(outputs, project_id)
            clear_scene_clip_mode(path, scene_id)
            return get_production_state(path, project_id).model_dump()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.get("/library")
    def list_library_endpoint(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        """📚 자주 쓰는 씬 목록 (모든 프로젝트 공용)."""
        return {"items": list_library(outputs)}

    @router.get("/library/{filename}")
    def library_file_endpoint(project_id: str, filename: str, outputs: Path = Depends(outputs_dir_provider)):
        import re as _re

        if not _re.fullmatch(r"[0-9a-f]{6,32}\.(mp4|jpg)", filename):
            raise HTTPException(status_code=404, detail="Not found")
        f = library_dir(outputs) / filename
        if not f.exists():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(path=str(f), media_type="video/mp4" if filename.endswith(".mp4") else "image/jpeg")

    @router.post("/library")
    async def add_library_endpoint(
        project_id: str,
        file: UploadFile = File(...),
        name: str = Form(""),
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """📚 영상을 자주 쓰는 씬으로 등록 (구독·좋아요 엔딩 등)."""
        lib = library_dir(outputs)
        tmp = lib / f"_incoming{Path(file.filename or 'clip.mp4').suffix or '.mp4'}"
        try:
            with tmp.open("wb") as fh:
                while chunk := await file.read(1024 * 1024):
                    fh.write(chunk)
            add_to_library(outputs, tmp, name.strip() or Path(file.filename or "").stem)
            return {"items": list_library(outputs)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc
        finally:
            if tmp.exists():
                tmp.unlink()

    @router.delete("/library/{lid}")
    def delete_library_endpoint(project_id: str, lid: str, outputs: Path = Depends(outputs_dir_provider)):
        try:
            delete_from_library(outputs, lid)
            return {"items": list_library(outputs)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/library/{lid}/insert")
    def insert_library_endpoint(
        project_id: str,
        lid: str,
        req: InsertLibrarySceneRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        """📚 자주 쓰는 씬을 이 프로젝트에 새 씬으로 넣기 (완성 영상 그대로)."""
        try:
            path = project_dir(outputs, project_id)
            insert_library_scene(path, outputs, settings, lid, req.after_scene_id)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/merge-all")
    def merge_all_scenes_endpoint(
        project_id: str,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """씬 1 ~ 마지막 씬 (영상 + 성우 + 자막)을 순서대로 이어 붙여 mp4 한 개로 만듭니다."""
        try:
            path = project_dir(outputs, project_id)
            merge_all_scenes(path)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/voice-sample")
    def voice_sample_endpoint(
        project_id: str,
        req: VoiceSampleRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        """선택한 성우 목소리 + 톤 지시문으로 짧은 샘플 음성을 만듭니다."""
        try:
            path = project_dir(outputs, project_id)
            name = generate_voice_sample(path, settings, voice=req.voice, instructions=req.instructions, text=req.text, speed=req.speed)
            return {"url": f"/api/projects/{project_id}/production/scenes/{name}"}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/scenes/{scene_id}/upload-image")
    def upload_scene_image_endpoint(
        project_id: str,
        scene_id: int,
        req: UploadSceneImageRequest,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """오프닝 이미지 / 시작 이미지를 직접 올린 파일로 바꿉니다."""
        try:
            path = project_dir(outputs, project_id)
            save_uploaded_scene_image(path, scene_id, req.kind, req.data_url)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.delete("/scenes/{scene_id}/opening")
    def delete_scene_opening_endpoint(
        project_id: str,
        scene_id: int,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """직접 올린 오프닝 이미지를 지웁니다 (다시 시작 이미지/앞 씬 매칭 사용)."""
        try:
            path = project_dir(outputs, project_id)
            delete_uploaded_opening(path, scene_id)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/scenes/{scene_id}/preview")
    def build_scene_preview_endpoint(
        project_id: str,
        scene_id: int,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        """씬 영상 + 나레이션 음성 + 자막으로 완성 미리보기를 다시 만듭니다."""
        try:
            path = project_dir(outputs, project_id)
            build_scene_preview(path, scene_id)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/scenes/split-image-video")
    def split_image_video_endpoint(
        project_id: str,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        """🔀 전체 씬 이미지/영상 나누기: 이미지칸의 이어지는 동작·사건을 영상칸으로 옮기고 바뀐 씬 프롬프트만 다시 만듦."""
        try:
            from app.production.structured_scenes import split_image_video_for_scenes

            path = project_dir(outputs, project_id)
            info = split_image_video_for_scenes(path, settings)
            return {"state": get_production_state(path, project_id).model_dump(), "split": info}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.put("/scenes/{scene_id}/structure")
    def update_scene_structure_endpoint(
        project_id: str,
        scene_id: int,
        req: UpdateSceneStructureRequest,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        """씬 카드의 제목/영상 길이/나레이션/주인공 행동/카메라/스타일 수정.

        나레이션이 바뀌면 이 씬 음성만 다시 만들고, 행동·카메라·스타일이 바뀌면 이 씬 프롬프트만 다시 만듭니다.
        """
        try:
            path = project_dir(outputs, project_id)
            update_scene_structure(
                path,
                scene_id,
                settings,
                title=req.title,
                video_duration=req.video_duration,
                narration=req.narration,
                character_action=req.character_action,
                camera_action=req.camera_action,
                style_id=req.style_id,
                style_hint=req.style_hint,
                character_ids=req.character_ids,
                auto_characters=req.auto_characters,
                use_protagonist=req.use_protagonist,
                tts_voice=req.tts_voice,
                rebuild_prompts=req.rebuild_prompts,
                rebuild_voice=req.rebuild_voice,
                voice_role=req.voice_role,
                voice_speed=req.voice_speed,
                keep_subtitles=req.keep_subtitles,
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__) from exc

    @router.post("/studio/render")
    def render_studio(
        project_id: str,
        req: RenderShortsRequest | None = None,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        job_id = None
        try:
            path = project_dir(outputs, project_id)
            title = req.title.strip() if req and req.title and req.title.strip() else None
            if not title:
                try:
                    project = read_project(outputs, project_id)
                    if project.project_title and project.project_title.strip() and project.project_title.strip() != "untitled":
                        title = project.project_title.strip()
                except Exception:
                    pass
            job = append_job(
                outputs,
                project_id,
                "production_studio_render",
                "Render Studio shorts video with Veo voiceover and subtitles",
                input_paths=["video_scenes.json"],
                provider="ffmpeg",
                command="render_studio_shorts",
            )
            job_id = job.job_id
            update_job_state(outputs, project_id, job.job_id, "running", "Rendering Studio 9:16 shorts video with Veo audio & subtitles")

            render_studio_shorts(path, settings, title=title)

            project = read_project(outputs, project_id)
            project.generated_files["final_video"] = "final.mp4"
            save_project(outputs, project)

            update_job_state(
                outputs,
                project_id,
                job.job_id,
                "succeeded",
                "Studio shorts video rendered successfully",
                output_paths=["final.mp4"],
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            fail_job(outputs, project_id, job_id, message)
            raise HTTPException(status_code=400, detail=message) from exc

    @router.post("/scenes/{scene_id}/pass-next")
    def pass_continuity(
        project_id: str,
        scene_id: int,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            pass_continuity_frame_to_next_scene(path, scene_id)
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/render")
    def render_shorts(
        project_id: str,
        req: RenderShortsRequest | None = None,
        outputs: Path = Depends(outputs_dir_provider),
        settings: AppSettings = Depends(settings_provider),
    ):
        job_id = None
        try:
            path = project_dir(outputs, project_id)
            title = req.title.strip() if req and req.title and req.title.strip() else None
            if not title:
                try:
                    project = read_project(outputs, project_id)
                    if project.project_title and project.project_title.strip() and project.project_title.strip() != "untitled":
                        title = project.project_title.strip()
                except Exception:
                    pass
            job = append_job(
                outputs,
                project_id,
                "production_render",
                "Render final shorts video with speed sync and subtitles",
                input_paths=["video_scenes.json", _tts_name(path), "scene_data.json"],
                provider="ffmpeg",
                command="render_final_shorts",
            )
            job_id = job.job_id
            update_job_state(outputs, project_id, job.job_id, "running", "Rendering 9:16 shorts video with subtitles and BGM")

            render_final_shorts(path, settings, title=title)

            project = read_project(outputs, project_id)
            project.generated_files["final_video"] = "final.mp4"
            save_project(outputs, project)

            update_job_state(
                outputs,
                project_id,
                job.job_id,
                "succeeded",
                "Final shorts video rendered successfully",
                output_paths=["final.mp4"],
            )
            return get_production_state(path, project_id).model_dump()
        except HTTPException:
            raise
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            fail_job(outputs, project_id, job_id, message)
            raise HTTPException(status_code=400, detail=message) from exc

    @router.get("/final-video")
    def get_final_video(
        project_id: str,
        outputs: Path = Depends(outputs_dir_provider),
    ):
        try:
            path = project_dir(outputs, project_id)
            final_p = path / "final.mp4"
            if not final_p.exists():
                raise HTTPException(status_code=404, detail="final.mp4 영상이 아직 생성되지 않았습니다.")
            return FileResponse(path=str(final_p), media_type="video/mp4", filename=f"{project_id}_final.mp4")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router

