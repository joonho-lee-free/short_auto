"""🛍️ 쇼핑 쇼츠(벤치마킹)에서 넘어온 씬: 참고 이미지 바꾸기 · 배경 · 만들기/건너뛰기.

참고 이미지 = scenes/scene_XX_ref.png (기존 '씬 예제 이미지' 자리를 같이 씀)
  - guide   : 원본 대표 장면(scene_XX_guide.jpg) → '구도 참고' (공간·손·소품은 새로)
  - product : 상품 사진(scenes/prodref_*) → '상품 모양 참고'
  - upload  : 직접 올린 사진 → '구도 참고'
결과물(시작 이미지·영상)에는 참고 이미지가 그대로 들어가지 않고, 시작 이미지를 새로 만들 때 참고만 함.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.projects.service import read_project
from app.production.text_erase import erase_text_image


class SceneReferenceRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source: str = Field(pattern="^(guide|guide_clean|product|upload)$")
    name: str | None = None  # product: 상품 사진 파일 이름 (prodref_ 빼고)
    data_url: str | None = None  # upload: data:image/...;base64,...


class PickFrameRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None  # 1초 샘플 파일 이름 (비우면 원래 대표 장면)


class FrameEditRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    instruction: str = Field(default="", max_length=1200)


class ShotSplitRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    t: float


class ShotToggleRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str


class ShotCaptureRequest(BaseModel):
    """📸 원본 컷 영상에서 멈춘 순간(t초)을 — mode: add(새 샷) · start(샷 k 시작) · end(샷 k 끝) · end_clear(끝 지정 해제)"""

    t: float = 0.0
    mode: str = "add"
    shot: int | None = None


class DensifyRequest(BaseModel):
    step: float = 0.5  # 0.5 · 0.25초 간격


class ShotLinkRequest(BaseModel):
    """🔗 이어짐(next) / ✂️ 컷(cut)"""

    link: str = "next"


class ShotUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    frame: str | None = None
    prompt: str | None = Field(default=None, max_length=1500)


class ShotVideoRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model: str = "kling_o3_flf"  # 시작 + 끝 장면


class MotionTextRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    shot: int | None = None
    text: str = Field(default="", max_length=600)


class MotionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    shot: int | None = None


class GuideVideoRequest(BaseModel):
    """📼 원본 컷 → 씬 영상: 글자 처리 방식과 네모들(0~1 비율)"""

    model_config = ConfigDict(extra="ignore")

    mode: str = "cover"
    boxes: list[list[float]] = []
    color: str = "#000000"
    opacity: float = 0.85


class ShopSceneFieldsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    background: str | None = Field(default=None, max_length=400)
    skip: bool | None = None
    emphasis: dict | None = None  # ✨ {text, pos, color, size}
    card: dict | None = None  # 🏷️ {type, title, sub}


def _ffmpeg_png(src: Path, dest: Path) -> None:
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-frames:v", "1", str(dest)], capture_output=True)
    if res.returncode != 0 or not dest.exists():
        raise HTTPException(status_code=400, detail="이미지를 읽지 못했어요")


def create_shop_scene_router(outputs_dir_provider: Callable[[], Path], settings_provider: Callable[[], object]) -> APIRouter:
    router = APIRouter(tags=["shop-scene"])
    base = "/api/projects/{project_id}/production"

    def pdir(outputs: Path, project_id: str) -> Path:
        try:
            read_project(outputs, project_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return outputs / project_id

    def scenes_dir(path: Path) -> Path:
        from app.production.service import SCENES_DIR_NAME

        return path / SCENES_DIR_NAME

    def edit_scene(path: Path, scene_id: int, fn) -> None:
        from app.production.service import VIDEO_SCENES_FILENAME

        f = path / VIDEO_SCENES_FILENAME
        scenes = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
        sc = next((s for s in scenes if int(s.get("scene_id", 0)) == scene_id), None)
        if sc is None:
            raise HTTPException(status_code=404, detail=f"Scene {scene_id}를 찾을 수 없습니다.")
        fn(sc)
        f.write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    def state(path: Path, project_id: str) -> dict:
        from app.production.service import get_production_state

        return get_production_state(path, project_id).model_dump()

    @router.get(base + "/product-refs")
    def product_refs(project_id: str, outputs: Path = Depends(outputs_dir_provider)):
        """이 프로젝트에 복사해 둔 상품 사진 (참고 이미지로 고를 수 있음)."""
        from app.production.service import PRODUCT_REF_PREFIX

        path = pdir(outputs, project_id)
        d = scenes_dir(path)
        items = []
        for f in sorted(d.glob(f"{PRODUCT_REF_PREFIX}*")):
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                items.append({"name": f.name[len(PRODUCT_REF_PREFIX):],
                              "url": f"/api/projects/{quote(project_id)}/production/scenes/{quote(f.name)}"})
        return {"items": items}

    @router.post(base + "/scenes/{scene_id}/shop-reference")
    def set_reference(project_id: str, scene_id: int, body: SceneReferenceRequest, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.service import PRODUCT_REF_PREFIX

        path = pdir(outputs, project_id)
        d = scenes_dir(path)
        d.mkdir(parents=True, exist_ok=True)
        dest = d / f"scene_{scene_id:02d}_ref.png"
        if body.source in ("guide", "guide_clean"):
            src = d / (f"scene_{scene_id:02d}_guide.jpg" if body.source == "guide" else f"scene_{scene_id:02d}_guide_clean.png")
            if not src.exists():
                raise HTTPException(status_code=400, detail="이 씬에는 그 장면이 없어요")
            _ffmpeg_png(src, dest)
            role, source = "composition", body.source
        elif body.source == "product":
            name = Path(body.name or "").name
            src = d / f"{PRODUCT_REF_PREFIX}{name}"
            if not name or not src.exists():
                raise HTTPException(status_code=400, detail="상품 사진을 찾을 수 없어요")
            _ffmpeg_png(src, dest)
            role, source = "product", f"product:{name}"
        else:
            m = re.match(r"^data:image/[\w.+-]+;base64,(.+)$", body.data_url or "", re.S)
            if not m:
                raise HTTPException(status_code=400, detail="이미지 파일을 올려 주세요")
            tmp = d / f"scene_{scene_id:02d}_ref_upload.tmp"
            tmp.write_bytes(base64.b64decode(m.group(1)))
            try:
                _ffmpeg_png(tmp, dest)
            finally:
                tmp.unlink(missing_ok=True)
            role, source = "composition", "upload"
        edit_scene(path, scene_id, lambda sc: sc.update({"ref_role": role, "ref_source": source}))
        return state(path, project_id)

    @router.post(base + "/scenes/{scene_id}/erase-text")
    def erase_text(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        """🧽 원본 대표 장면에서 자막·글자만 AI로 지움 (선택) → 글자 지운 장면을 참고 이미지로.
        원본 캡처(scene_XX_guide.jpg)는 그대로 남김. 이미지 1장 생성 크레딧(약 2)이 들어요."""
        path = pdir(outputs, project_id)
        d = scenes_dir(path)
        from app.production.frame_edit import source_frame

        src = source_frame(path, scene_id)  # 1초 샘플에서 고른 장면이 있으면 그것
        if src is None:
            raise HTTPException(status_code=400, detail="이 씬에는 원본 대표 장면이 없어요")
        clean = d / f"scene_{scene_id:02d}_guide_clean.png"
        try:
            erase_text_image(src, clean)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"글자 지우기 실패: {str(exc)[:200]}") from exc
        _ffmpeg_png(clean, d / f"scene_{scene_id:02d}_ref.png")
        edit_scene(path, scene_id, lambda sc: sc.update({"ref_role": "composition", "ref_source": "guide_clean"}))
        return state(path, project_id)

    # ✂️ 원본 프레임 편집 모드 -------------------------------------------------
    @router.get(base + "/scenes/{scene_id}/guide-samples")
    def guide_samples(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        """원본 컷 조각에서 1초마다 한 장."""
        from app.production.frame_edit import sample_frames

        path = pdir(outputs, project_id)
        items = sample_frames(path, scene_id)
        return {"items": [{**it, "url": f"/api/projects/{quote(project_id)}/production/scenes/{quote(it['name'])}"} for it in items]}

    @router.post(base + "/scenes/{scene_id}/guide-samples/dense")
    def guide_samples_dense(project_id: str, scene_id: int, body: DensifyRequest, outputs: Path = Depends(outputs_dir_provider)):
        """🔍 더 촘촘히 캡쳐 (0.5 · 0.25초 간격) → 샘플 목록."""
        from app.production.shots import densify

        path = pdir(outputs, project_id)
        try:
            items = densify(path, scene_id, body.step)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"items": [{**it, "url": f"/api/projects/{quote(project_id)}/production/scenes/{quote(it['name'])}"} for it in items]}

    @router.get(base + "/scenes/{scene_id}/shots/{k}/motion-frames")
    def shots_motion_frames(project_id: str, scene_id: int, k: int, outputs: Path = Depends(outputs_dir_provider)):
        """🎞 동작 줄: 샷 시작~끝 사이 고르게 캡쳐한 장면들."""
        from app.production.shots import motion_frames

        path = pdir(outputs, project_id)
        try:
            items = motion_frames(path, scene_id, k)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"items": [{**it, "url": f"/api/projects/{quote(project_id)}/production/scenes/{quote(it['name'])}"} for it in items]}

    @router.post(base + "/scenes/{scene_id}/guide-pick")
    def guide_pick(project_id: str, scene_id: int, body: PickFrameRequest, outputs: Path = Depends(outputs_dir_provider)):
        """고른 1초 샘플을 '원본 대표 장면(구도 참고)' 자리에 (비우면 원래 대표 장면)."""
        from app.production.frame_edit import pick_frame

        path = pdir(outputs, project_id)
        try:
            pick_frame(path, scene_id, body.name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        source = "guide_sel" if body.name else "guide"
        edit_scene(path, scene_id, lambda sc: sc.update({"ref_role": "composition", "ref_source": source, "guide_sel": body.name or None}))
        return state(path, project_id)

    @router.post(base + "/scenes/{scene_id}/frame-edit")
    def frame_edit(project_id: str, scene_id: int, body: FrameEditRequest, outputs: Path = Depends(outputs_dir_provider)):
        """✂️ 고른 원본 장면을 편집 (상품·구도 그대로, 글자 지우기 + 배경·소품·손 바꾸기) → 후보. 이미지 1장 크레딧."""
        from app.production.frame_edit import edit_frame, now_iso

        path = pdir(outputs, project_id)
        try:
            edit_frame(path, scene_id, body.instruction)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"원본 프레임 편집 실패: {str(exc)[:200]}") from exc
        edit_scene(path, scene_id, lambda sc: sc.update({"frame_edit": {"instruction": body.instruction.strip(), "at": now_iso()}}))
        return state(path, project_id)

    @router.post(base + "/scenes/{scene_id}/frame-edit/use")
    def frame_edit_use(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        """편집 결과를 이 씬의 시작 이미지로."""
        from app.production.frame_edit import use_frame_edit

        path = pdir(outputs, project_id)
        try:
            use_frame_edit(path, scene_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        edit_scene(path, scene_id, lambda sc: sc.update({"start_source": "frame_edit"}))
        return state(path, project_id)

    @router.delete(base + "/scenes/{scene_id}/frame-edit")
    def frame_edit_discard(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        from app.production.frame_edit import discard_frame_edit

        path = pdir(outputs, project_id)
        discard_frame_edit(path, scene_id)
        return state(path, project_id)

    # 🎞️ 씬 안의 샷 ----------------------------------------------------------
    def shot_call(project_id: str, outputs: Path, fn):
        path = pdir(outputs, project_id)
        try:
            fn(path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)[:300]) from exc
        return state(path, project_id)

    @router.post(base + "/scenes/{scene_id}/shots/split")
    def shots_split(project_id: str, scene_id: int, body: ShotSplitRequest, outputs: Path = Depends(outputs_dir_provider)):
        """원본 컷의 t초에서 샷 나누기 (씬 개수는 그대로)."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.split(p, scene_id, body.t))

    @router.post(base + "/scenes/{scene_id}/shots/toggle")
    def shots_toggle(project_id: str, scene_id: int, body: ShotToggleRequest, outputs: Path = Depends(outputs_dir_provider)):
        """1초 샘플을 누르면 샷으로 넣거나 뺌 (시간 순으로 샷 1·2·3 …, 1장이면 구도 참고만)."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.toggle_sample(p, scene_id, body.name))

    @router.put(base + "/scenes/{scene_id}/motion-text")
    def motion_text(project_id: str, scene_id: int, body: MotionTextRequest, outputs: Path = Depends(outputs_dir_provider),
                    settings=Depends(settings_provider)):
        """✏️ 한국어 움직임 설명 직접 고치기 → 영어 영상 지시로 번역해 넣음."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.set_motion_text(p, scene_id, body.shot, body.text, settings))

    @router.post(base + "/scenes/{scene_id}/prompt-restore")
    def prompt_restore(project_id: str, scene_id: int, body: MotionRequest, outputs: Path = Depends(outputs_dir_provider)):
        """↺ 원위치: 🪄 원본 동작으로 채우기 전의 영상 지시로."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.restore_prompt(p, scene_id, body.shot))

    @router.post(base + "/scenes/{scene_id}/shots/capture")
    def shots_capture(project_id: str, scene_id: int, body: ShotCaptureRequest, outputs: Path = Depends(outputs_dir_provider)):
        from app.production import shots

        def do(p: Path):
            if body.mode in ("end", "end_clear"):
                if not body.shot:
                    raise ValueError("어느 샷의 끝인지 골라 주세요")
                return shots.set_shot_end(p, scene_id, body.shot, None if body.mode == "end_clear" else body.t)
            return shots.capture_start(p, scene_id, body.t, body.shot if body.mode == "start" else None)

        return shot_call(project_id, outputs, do)

    @router.post(base + "/scenes/{scene_id}/guide-video")
    def guide_video_make(project_id: str, scene_id: int, body: GuideVideoRequest, outputs: Path = Depends(outputs_dir_provider)):
        """📼 원본 컷 → 글자 처리(가리기·흐리게·지우기) → 이 씬의 영상."""
        from app.production import guide_video

        return shot_call(project_id, outputs, lambda p: guide_video.apply(p, scene_id, body.model_dump()))

    @router.delete(base + "/scenes/{scene_id}/guide-video")
    def guide_video_clear(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        from app.production import guide_video

        return shot_call(project_id, outputs, lambda p: guide_video.clear(p, scene_id))

    @router.post(base + "/scenes/{scene_id}/guide-samples/delete")
    def guide_sample_delete(project_id: str, scene_id: int, body: PickFrameRequest, outputs: Path = Depends(outputs_dir_provider)):
        """🗑 1초 샘플 · 📸 캡쳐 장면 지우기 (샷·구도 참고로 쓰는 중이면 먼저 뺌). body.name = 지울 파일 이름."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.delete_sample(p, scene_id, body.name or ""))

    @router.post(base + "/scenes/{scene_id}/shots/{k}/merge-next")
    def shots_merge(project_id: str, scene_id: int, k: int, outputs: Path = Depends(outputs_dir_provider)):
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.merge_next(p, scene_id, k))

    @router.delete(base + "/scenes/{scene_id}/shots")
    def shots_clear(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.clear(p, scene_id))

    @router.put(base + "/scenes/{scene_id}/shots/{k}")
    def shots_update(project_id: str, scene_id: int, k: int, body: ShotUpdateRequest, outputs: Path = Depends(outputs_dir_provider)):
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.update_shot(p, scene_id, k, frame=body.frame, prompt=body.prompt))

    @router.post(base + "/scenes/{scene_id}/shots/{k}/edit")
    def shots_edit(project_id: str, scene_id: int, k: int, body: FrameEditRequest, outputs: Path = Depends(outputs_dir_provider)):
        """✂️ 이 샷 장면을 원본 프레임 편집 (상품·구도 그대로). 이미지 1장 크레딧."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.edit_shot(p, scene_id, k, body.instruction))

    @router.post(base + "/scenes/{scene_id}/shots/{k}/use-edit")
    def shots_use_edit(project_id: str, scene_id: int, k: int, outputs: Path = Depends(outputs_dir_provider)):
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.use_edit(p, scene_id, k))

    @router.post(base + "/scenes/{scene_id}/shots/{k}/video")
    def shots_video(project_id: str, scene_id: int, k: int, body: ShotVideoRequest, outputs: Path = Depends(outputs_dir_provider)):
        """🎬 샷 클립 (그 샷 길이에 맞춰). 샷 클립이 다 생기면 자동으로 씬 영상으로 이어 붙임."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.generate_shot_video(p, scene_id, k, body.model))

    @router.post(base + "/scenes/{scene_id}/shots/{k}/end-frame")
    def shots_end_frame(project_id: str, scene_id: int, k: int, body: FrameEditRequest, outputs: Path = Depends(outputs_dir_provider)):
        """✂️ 마지막 샷의 끝 장면 = 원본 끝 장면 편집 (글씨 지우고 배경만). 이미지 1장 크레딧."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.make_end_frame(p, scene_id, k, body.instruction))

    @router.post(base + "/scenes/{scene_id}/shots/{k}/end-use")
    def shots_end_use(project_id: str, scene_id: int, k: int, outputs: Path = Depends(outputs_dir_provider)):
        """▶ 끝 장면 편집 결과를 이 샷 클립의 끝 프레임으로."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.use_end_edit(p, scene_id, k))

    @router.put(base + "/scenes/{scene_id}/shots/{k}/link")
    def shots_link(project_id: str, scene_id: int, k: int, body: ShotLinkRequest, outputs: Path = Depends(outputs_dir_provider)):
        """🔗 다음 샷과 이어짐 ↔ ✂️ 컷."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.set_link(p, scene_id, k, body.link))

    @router.post(base + "/scenes/{scene_id}/shots/stitch")
    def shots_stitch(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        """🔗 샷 클립들을 이어 붙여 씬 영상으로 (다시 하기)."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.stitch(p, scene_id))

    @router.post(base + "/scenes/{scene_id}/motion")
    def describe_motion_ep(project_id: str, scene_id: int, body: MotionRequest, outputs: Path = Depends(outputs_dir_provider),
                           settings=Depends(settings_provider)):
        """🪄 원본 동작을 시간 순서로 받아 적어 영상 지시문 기본값으로 (shot 이 없으면 씬 전체)."""
        from app.production import shots

        return shot_call(project_id, outputs, lambda p: shots.describe_motion(p, scene_id, body.shot, settings))

    @router.delete(base + "/scenes/{scene_id}/shop-reference")
    def clear_reference(project_id: str, scene_id: int, outputs: Path = Depends(outputs_dir_provider)):
        path = pdir(outputs, project_id)
        (scenes_dir(path) / f"scene_{scene_id:02d}_ref.png").unlink(missing_ok=True)
        edit_scene(path, scene_id, lambda sc: (sc.pop("ref_role", None), sc.pop("ref_source", None)))
        return state(path, project_id)

    @router.put(base + "/scenes/{scene_id}/shop-fields")
    def set_fields(project_id: str, scene_id: int, body: ShopSceneFieldsRequest, outputs: Path = Depends(outputs_dir_provider)):
        path = pdir(outputs, project_id)

        def fn(sc: dict) -> None:
            if body.background is not None:
                sc["background"] = body.background.strip()
            if body.skip is not None:
                sc["skip"] = bool(body.skip)
            if body.emphasis is not None:
                from app.production.merge_compose import normalize_emphasis

                e = normalize_emphasis(body.emphasis)
                if e["text"]:
                    sc["emphasis"] = e
                else:
                    sc.pop("emphasis", None)
            if body.card is not None:
                from app.production.motion_cards import normalize_card

                c = normalize_card(body.card)
                if c["title"]:
                    sc["card"] = c
                else:
                    sc.pop("card", None)

        edit_scene(path, scene_id, fn)
        return state(path, project_id)

    return router
