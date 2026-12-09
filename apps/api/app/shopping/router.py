"""🛍️ 쇼핑 쇼츠 API (/api/shopping/...)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app.shopping import campaigns as cp
from app.shopping import finishing as fin
from app.shopping import guide as gd
from app.shopping import plan as pl
from app.shopping import generator as gen
from app.shopping import tasks as tk

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_UPLOAD = 400 * 1024 * 1024


class CreateCampaign(BaseModel):
    name: str = Field(default="", max_length=80)
    with_project: bool = False  # 🛍️ 새 프로젝트 → 쇼츠: 쇼츠 프로젝트도 같이 만듦
    kind: str = "shop"  # 같이 만드는 프로젝트 분류: shop(🛍️ 쇼츠) | template(🧩 쇼츠 템플릿)


class RenameCampaign(BaseModel):
    name: str = Field(max_length=80)


class SearchRequest(BaseModel):
    mode: str = "keyword"  # keyword | trending
    keyword: str = Field(default="", max_length=200)
    region: str = "US"
    language: str = ""
    days: int = Field(default=7, ge=1, le=90)
    max_duration: int = Field(default=60, ge=5, le=180)
    min_views: int = Field(default=0, ge=0)
    max_results: int = Field(default=25, ge=1, le=50)
    order: str = "views_per_day"  # views_per_day | views | ratio


class ApproveRequest(BaseModel):
    title: bool = False  # 대제목(썸네일 문구 2줄)을 영상 위에 합칠지


class LookupRequest(BaseModel):
    url: str = Field(min_length=4, max_length=1000)


class GuideRequest(BaseModel):
    candidate: Optional[dict] = None
    url: str = Field(default="", max_length=600)
    title: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=1000)


class ProductPatch(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    keyword: Optional[str] = Field(default=None, max_length=120)
    keyword_en: Optional[str] = Field(default=None, max_length=120)
    coupang_url: Optional[str] = Field(default=None, max_length=1000)
    partners_url: Optional[str] = Field(default=None, max_length=1000)
    price: Optional[str] = Field(default=None, max_length=60)
    notes: Optional[str] = Field(default=None, max_length=2000)
    auto: bool = False  # True = 앱이 추정해서 넣은 값 (가이드 분석이 더 정확한 값으로 바꿔도 됨)


class FeaturesPatch(BaseModel):
    features: list[str] = Field(default_factory=list, max_length=20)


class PlanImport(BaseModel):
    text: str = Field(max_length=400_000)


class VideoPatch(BaseModel):
    title: Optional[str] = None
    thumbnail_text: Optional[str] = None
    cta: Optional[str] = None
    spoken_lines: Optional[str | list[str]] = None
    youtube_description: Optional[str] = None
    seo_tags: Optional[str | list[str]] = None
    tiktok: Optional[str] = None
    instagram: Optional[str] = None
    format: Optional[str] = None
    callouts: Optional[str | list[str]] = None
    cut_lines: Optional[list[Optional[str]]] = None


class ReviewRequest(BaseModel):
    status: str
    note: str = Field(default="", max_length=500)


class FinishRequest(BaseModel):
    indexes: Optional[list[int]] = None  # 비우면 ✓ 고른 것 전부 (이미 마감된 건 건너뜀)


class CheckRequest(BaseModel):
    indexes: Optional[list[int]] = None


class PlanGenerateRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=30)


class GenSettings(BaseModel):
    model: Optional[str] = None
    plan_mode: Optional[str] = Field(default=None, pattern="^(replicate|diverse)$")
    ref_images: Optional[list[str]] = None
    count: Optional[int] = Field(default=None, ge=1, le=30)


class GenerateRequest(BaseModel):
    indexes: list[int]
    model: Optional[str] = None


class PlanToScriptBody(BaseModel):
    """📝 ⑤ 기획 1편 → 씬 대본: 넣을 프로젝트 (없으면 캠페인의 쇼츠 프로젝트 또는 새로)."""
    project_id: str | None = None
    new_project: bool = False


class FixRequest(BaseModel):
    reasons: list[str] = []  # product | english | scene | text
    note: str = Field(default="", max_length=500)
    model: Optional[str] = None


def create_shopping_router(outputs_dir_provider, settings_provider, youtube_client_factory, audio_extractor,
                           transcription_client_factory, analysis_client_factory) -> APIRouter:
    router = APIRouter(prefix="/api/shopping", tags=["shopping"])

    def cdir(outputs: Path, campaign_id: str) -> Path:
        try:
            return cp.campaign_dir(outputs, campaign_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="캠페인을 찾을 수 없어요") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def full(path: Path) -> dict:
        state = cp.read_state(path)
        state["tasks"] = tk.visible_tasks(state, path.name)
        state["gen"] = gen.visible_gen(state, path.name)
        images = sorted(p.name for p in (path / "product" / "images").glob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
        return {
            **state,
            "campaign_id": path.name,
            "folder": str(path.resolve()),
            "inbox_folder": str((path / "inbox").resolve()),
            "images": images,
            "transcript": gd.read_transcript(path),
            "analysis": gd.read_analysis(path),
            "analysis_markdown": (path / "guide" / "analysis.md").read_text(encoding="utf-8") if (path / "guide" / "analysis.md").exists() else None,
            "plan": pl.read_plan(path),
            "reference": _read_reference(path),
        }

    def _read_reference(path: Path) -> dict | None:
        from app.shopping.reference import read_reference

        return read_reference(path)

    def err(exc: Exception) -> HTTPException:
        return HTTPException(status_code=400, detail=str(exc) or exc.__class__.__name__)

    # ----- 캠페인 -----
    @router.get("/campaigns")
    def list_campaigns(outputs: Path = Depends(outputs_dir_provider)):
        return {"campaigns": cp.list_campaigns(outputs)}

    @router.post("/campaigns")
    def create_campaign(body: CreateCampaign, outputs: Path = Depends(outputs_dir_provider)):
        st = cp.create_campaign(outputs, body.name)
        if body.with_project:
            from app.shopping.studio_export import create_home_project

            create_home_project(outputs, cdir(outputs, st["campaign_id"]), st["name"], kind=body.kind)
        return full(cdir(outputs, st["campaign_id"]))

    @router.post("/campaigns/{campaign_id}/plan/videos/{index}/script")
    def plan_to_script_ep(campaign_id: str, index: int, body: PlanToScriptBody, outputs: Path = Depends(outputs_dir_provider)):
        """📝 ⑤ 기획 1편 → SHORTS_AUTO 씬 대본 (최종 대본 섹션). 씬 카드는 [씬 일괄 적용하기] 때."""
        from app.shopping.studio_export import plan_to_script

        path = cdir(outputs, campaign_id)
        try:
            info = plan_to_script(path, outputs, index, project_id=body.project_id, new_project=body.new_project)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"script": info, **fin.list_videos(path)}

    @router.post("/campaigns/{campaign_id}/project")
    def make_home_project(campaign_id: str, outputs: Path = Depends(outputs_dir_provider)):
        """예전에 만든 캠페인 → 같은 이름의 🛍️ 쇼츠 프로젝트 만들기 (이미 있으면 그대로)."""
        from app.shopping.studio_export import create_home_project

        path = cdir(outputs, campaign_id)
        st = cp.read_state(path)
        pid = st.get("project_id")
        if not pid or not (outputs / pid / "project.json").is_file():
            create_home_project(outputs, path, st.get("name") or campaign_id)
        return full(path)

    @router.get("/campaigns/{campaign_id}")
    def get_campaign(campaign_id: str, outputs: Path = Depends(outputs_dir_provider)):
        return full(cdir(outputs, campaign_id))

    @router.put("/campaigns/{campaign_id}/name")
    def rename(campaign_id: str, body: RenameCampaign, outputs: Path = Depends(outputs_dir_provider)):
        cp.rename_campaign(outputs, campaign_id, body.name)
        return full(cdir(outputs, campaign_id))

    @router.delete("/campaigns/{campaign_id}")
    def delete(campaign_id: str, outputs: Path = Depends(outputs_dir_provider)):
        cdir(outputs, campaign_id)
        return {"trash": cp.delete_campaign(outputs, campaign_id)}

    @router.post("/campaigns/{campaign_id}/open-folder")
    def open_folder(campaign_id: str, sub: str = "", outputs: Path = Depends(outputs_dir_provider)):
        """PC 탐색기로 폴더 열기 (서버가 내 PC 에서 돌 때만)."""
        path = cdir(outputs, campaign_id)
        target = cp.safe_child(path, sub) if sub else path
        target.mkdir(parents=True, exist_ok=True)
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(target))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target)])
        except Exception as exc:  # noqa: BLE001
            raise err(exc) from exc
        return {"opened": str(target)}

    @router.get("/campaigns/{campaign_id}/file")
    def get_file(campaign_id: str, path: str, outputs: Path = Depends(outputs_dir_provider)):
        base = cdir(outputs, campaign_id)
        try:
            target = cp.safe_child(base, path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="잘못된 경로") from exc
        if not target.is_file():
            raise HTTPException(status_code=404, detail="파일이 없어요")
        return FileResponse(str(target))

    # ----- ① 해외 리서치 · ② 가이드 분석 -----
    @router.get("/search/options")
    def search_options():
        from app.shopping.search import REGIONS, SUGGESTED_KEYWORDS

        return {"regions": [{"code": k, "name": v[0], "language": v[1]} for k, v in REGIONS.items()], "keywords": SUGGESTED_KEYWORDS}

    @router.post("/search")
    def search(body: SearchRequest, settings=Depends(settings_provider)):
        from app.shopping.search import search_shorts

        try:
            client = youtube_client_factory(settings.youtube_api_key)
            return {"candidates": search_shorts(client, **body.model_dump())}
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if "quota" in msg.lower() or "403" in msg:
                msg = "유튜브 API 사용량(하루 한도)을 넘었거나 키 권한 문제예요. 내일 다시 시도하거나 키를 확인해 주세요. " + msg[:200]
            raise HTTPException(status_code=400, detail=msg) from exc

    @router.post("/lookup")
    def lookup_link(body: LookupRequest, settings=Depends(settings_provider)):
        """🔗 링크로 찾기: URL → 영상 정보 + 상품 추정 (영상은 받지 않음)."""
        from app.shopping.lookup import lookup

        try:
            return lookup(body.url, settings, youtube_client_factory, analysis_client_factory)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/campaigns/{campaign_id}/guide")
    def save_guide(campaign_id: str, body: GuideRequest, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        path = cdir(outputs, campaign_id)
        try:
            if body.candidate:
                guide = gd.guide_from_candidate(body.candidate)
            else:
                url = body.url.strip()
                if re.search(r"(youtube\.com|youtu\.be)/", url) and settings.youtube_api_key:
                    client = youtube_client_factory(settings.youtube_api_key)
                    c = client.get_direct(url).model_dump()
                    from app.shopping.search import enrich

                    guide = gd.guide_from_candidate(enrich([c])[0])
                    if body.note:
                        guide["note"] = body.note
                else:
                    guide = gd.manual_guide(url, body.title, body.note)
            gd.set_guide(path, guide)
        except Exception as exc:  # noqa: BLE001
            raise err(exc) from exc
        start_guide_auto(path, settings)
        return full(path)

    def start_guide_auto(path: Path, settings) -> bool:
        """가이드 저장 → 받아쓰기 → 구조·상품 분석 을 자동으로 이어서."""
        guide = cp.read_state(path).get("guide") or {}
        can_stt = bool(re.search(r"(youtube\.com|youtu\.be)/", guide.get("url", ""))) and bool(settings.openai_api_key)

        def work(prog) -> str:
            notes = []
            prog.step(0, "영상 속 말을 받아쓰는 중")
            if can_stt:
                try:
                    gd.transcribe_guide(path, settings, audio_extractor, transcription_client_factory)
                except Exception as exc:  # noqa: BLE001 — 받아쓰기 실패해도 분석은 진행
                    notes.append(f"받아쓰기 건너뜀 ({str(exc)[:80]})")
            else:
                notes.append("받아쓰기 건너뜀 (유튜브 링크가 아니거나 OpenAI 키 없음)")
            prog.step(1, "구조·상품 분석 중")
            if not settings.openai_api_key:
                raise RuntimeError("OpenAI 키가 없어 분석할 수 없어요 (설정 → OpenAI API Key)")
            analysis = gd.analyze_guide(path, settings, analysis_client_factory)
            prog.step(2, "컷 나누는 중 (컷별 화면 분석 · 원본/화면/소리/자막 참고용 분리 저장 · 한국어 번역)")
            from app.shopping.cuts import analyze_cuts

            cuts, length, cut_note = analyze_cuts(path, settings, gd.read_transcript(path), analysis)
            gd.save_cuts(path, cuts, length)
            if cut_note:
                notes.append(cut_note)
            done = f"분석 완료 — {len(cuts)}컷 · {length:.0f}초 구조, 상품명·쿠팡 검색어를 채웠어요" if cuts else "분석 완료 — 상품명·쿠팡 검색어를 채웠어요 (컷은 못 나눴어요)"
            return done + (f" · {'; '.join(notes)}" if notes else "")

        return tk.start_task(path, "guide", ["받아쓰기", "구조·상품 분석", "컷 나누기"], work)

    @router.post("/campaigns/{campaign_id}/guide/auto")
    def guide_auto(campaign_id: str, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        path = cdir(outputs, campaign_id)
        if not cp.read_state(path).get("guide"):
            raise HTTPException(status_code=400, detail="가이드 영상을 먼저 저장해 주세요")
        start_guide_auto(path, settings)
        return full(path)

    @router.delete("/campaigns/{campaign_id}/guide/reference")
    def delete_guide_reference(campaign_id: str, outputs: Path = Depends(outputs_dir_provider)):
        """📦 참고 파일(원본·화면만·소리만·컷 조각·자막) 지우기 — 컷 분석·번역 글자는 그대로."""
        from app.shopping.reference import delete_reference

        path = cdir(outputs, campaign_id)
        delete_reference(path)
        return full(path)

    @router.post("/campaigns/{campaign_id}/guide/transcribe")
    def transcribe(campaign_id: str, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        path = cdir(outputs, campaign_id)
        try:
            gd.transcribe_guide(path, settings, audio_extractor, transcription_client_factory)
        except Exception as exc:  # noqa: BLE001
            raise err(exc) from exc
        return full(path)

    @router.post("/campaigns/{campaign_id}/guide/analyze")
    def analyze(campaign_id: str, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        path = cdir(outputs, campaign_id)
        try:
            gd.analyze_guide(path, settings, analysis_client_factory)
        except Exception as exc:  # noqa: BLE001
            raise err(exc) from exc
        return full(path)

    # ----- ③ 상품 · ④ 사진 -----
    @router.put("/campaigns/{campaign_id}/product")
    def save_product(campaign_id: str, body: ProductPatch, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        auto = body.auto
        patch = {k: v.strip() for k, v in body.model_dump(exclude={"auto"}).items() if v is not None}
        if patch.get("coupang_url"):
            patch["coupang_url"] = pl.clean_coupang_url(patch["coupang_url"])

        def fn(st: dict) -> None:
            st["product"].update(patch)
            cp.mark_product_fields(st, patch.keys(), auto=auto)
            if not auto:
                st["product_check"] = None  # 직접 확인·수정했으면 경고 끔

        cp.update_state(path, fn)
        return full(path)

    @router.post("/campaigns/{campaign_id}/product/features/extract")
    def extract_features(campaign_id: str, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        """🔎 특징 뽑기 — 가이드 받아쓰기·화면 글자·분석·메모에 실제로 나온 사실만 후보로."""
        from app.shopping import features as ft

        path = cdir(outputs, campaign_id)
        if not settings.openai_api_key:
            raise HTTPException(status_code=400, detail="OpenAI 키가 없어 특징을 뽑을 수 없어요 (설정 → OpenAI API Key)")
        try:
            client = analysis_client_factory(settings.openai_api_key, settings.openai_analysis_model)
            res = ft.extract(path, cp.read_state(path), client)
        except Exception as exc:  # noqa: BLE001
            raise err(exc) from exc

        def fn(st: dict) -> None:
            st["feature_candidates"] = res["candidates"]
            st["feature_name"] = res["name"]

        cp.update_state(path, fn)
        return full(path)

    @router.put("/campaigns/{campaign_id}/product/features")
    def save_features(campaign_id: str, body: FeaturesPatch, outputs: Path = Depends(outputs_dir_provider)):
        """고른 특징 저장 (⑤ 기획이 참조)."""
        from app.shopping import features as ft

        path = cdir(outputs, campaign_id)

        def fn(st: dict) -> None:
            st["product"]["features"] = ft.normalize_features(body.features)

        cp.update_state(path, fn)
        return full(path)

    @router.post("/campaigns/{campaign_id}/product/images")
    async def upload_images(campaign_id: str, files: list[UploadFile] = File(...), outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        d = path / "product" / "images"
        d.mkdir(parents=True, exist_ok=True)
        for f in files:
            ext = Path(f.filename or "").suffix.lower()
            if ext not in IMAGE_EXTS:
                raise HTTPException(status_code=400, detail=f"이미지(png/jpg/webp)만 올릴 수 있어요: {f.filename}")
            name = cp.folder_slug(Path(f.filename or "image").stem) or "image"
            dest = d / f"{name}{ext}"
            n = 2
            while dest.exists():
                dest = d / f"{name}_{n}{ext}"
                n += 1
            dest.write_bytes(await f.read())
        return full(path)

    @router.delete("/campaigns/{campaign_id}/product/images/{name}")
    def delete_image(campaign_id: str, name: str, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        target = cp.safe_child(path, f"product/images/{name}")
        target.unlink(missing_ok=True)
        return full(path)

    # ----- ⑤ 기획 -----
    @router.get("/campaigns/{campaign_id}/brief", response_class=PlainTextResponse)
    def brief(campaign_id: str, count: int = 5, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        return pl.build_brief(path, cp.read_state(path), gd.read_analysis(path), gd.read_transcript(path), max(1, min(100, count)))

    @router.post("/campaigns/{campaign_id}/plan")
    def import_plan(campaign_id: str, body: PlanImport, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        try:
            pl.write_plan(path, pl.parse_plan_text(body.text))
        except ValueError as exc:
            raise err(exc) from exc
        return full(path)

    @router.post("/campaigns/{campaign_id}/plan/reload")
    def reload_plan(campaign_id: str, outputs: Path = Depends(outputs_dir_provider)):
        """스킬이 plan/campaign.json 파일로 바로 저장했을 때 다시 읽어서 정리."""
        path = cdir(outputs, campaign_id)
        f = path / pl.PLAN_FILE
        if not f.exists():
            raise HTTPException(status_code=404, detail="plan/campaign.json 파일이 아직 없어요")
        try:
            pl.write_plan(path, pl.parse_plan_text(f.read_text(encoding="utf-8")))
        except ValueError as exc:
            raise err(exc) from exc
        return full(path)

    @router.put("/campaigns/{campaign_id}/plan/videos/{index}")
    def patch_video(campaign_id: str, index: int, body: VideoPatch, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        try:
            pl.update_video(path, index, body.model_dump())
        except ValueError as exc:
            raise err(exc) from exc
        return fin.list_videos(path)

    # ----- ⑦ 검토·마감 -----
    @router.get("/campaigns/{campaign_id}/videos")
    def videos(campaign_id: str, outputs: Path = Depends(outputs_dir_provider)):
        return fin.list_videos(cdir(outputs, campaign_id))

    @router.post("/campaigns/{campaign_id}/inbox")
    async def upload_clips(campaign_id: str, files: list[UploadFile] = File(...), outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        d = path / "inbox"
        d.mkdir(parents=True, exist_ok=True)
        for f in files:
            name = Path(f.filename or "").name
            if Path(name).suffix.lower() not in fin.VIDEO_EXTS:
                raise HTTPException(status_code=400, detail=f"영상(mp4/mov/webm)만 올릴 수 있어요: {name}")
            dest = d / name
            with dest.open("wb") as out:
                total = 0
                while chunk := await f.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_UPLOAD:
                        out.close()
                        dest.unlink(missing_ok=True)
                        raise HTTPException(status_code=400, detail=f"파일이 너무 커요: {name}")
                    out.write(chunk)
        return fin.list_videos(path)

    @router.put("/campaigns/{campaign_id}/videos/{index}/review")
    def review(campaign_id: str, index: int, body: ReviewRequest, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        try:
            fin.set_review(path, index, body.status, body.note)
        except ValueError as exc:
            raise err(exc) from exc
        return fin.list_videos(path)

    @router.get("/campaigns/{campaign_id}/regen-request", response_class=PlainTextResponse)
    def regen_request(campaign_id: str, outputs: Path = Depends(outputs_dir_provider)):
        return fin.regen_request_text(cdir(outputs, campaign_id))

    @router.put("/campaigns/{campaign_id}/template")
    def save_template(campaign_id: str, body: dict, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        allowed = set(cp.DEFAULT_TEMPLATE)

        def fn(st: dict) -> None:
            for k, v in body.items():
                if k in allowed:
                    st["template"][k] = v

        cp.update_state(path, fn)
        return fin.list_videos(path)

    @router.post("/campaigns/{campaign_id}/check")
    def check(campaign_id: str, body: CheckRequest, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        path = cdir(outputs, campaign_id)
        try:
            fin.check_all(path, settings, transcription_client_factory, body.indexes)
        except Exception as exc:  # noqa: BLE001
            raise err(exc) from exc
        return fin.list_videos(path)

    @router.post("/campaigns/{campaign_id}/finish")
    def finish(campaign_id: str, body: FinishRequest, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        path = cdir(outputs, campaign_id)
        if shutil.which("ffmpeg") is None:
            raise HTTPException(status_code=400, detail="ffmpeg 를 찾을 수 없어요")
        targets = body.indexes if body.indexes else fin.default_finish_targets(path)
        queued = fin.queue_finish(path, targets, settings, transcription_client_factory)
        return {"queued": queued, **fin.list_videos(path)}

    # ----- 📝 앱 안 기획 -----
    @router.post("/campaigns/{campaign_id}/plan/generate")
    def plan_generate(campaign_id: str, body: PlanGenerateRequest, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        from app.shopping import planner

        path = cdir(outputs, campaign_id)
        if not settings.openai_api_key:
            raise HTTPException(status_code=400, detail="OpenAI 키가 없어 기획할 수 없어요 (설정 → OpenAI API Key)")

        def fn(st: dict) -> None:
            st["gen_settings"]["count"] = body.count

        cp.update_state(path, fn)

        def work(prog) -> str:
            prog.step(0, "상품 정보와 가이드 분석을 정리하는 중")
            st = cp.read_state(path)
            a = gd.read_analysis(path)
            fm = planner.distribute_formats(body.count, bool(st.get("guide") and a), (a or {}).get("recommended_formats"))
            prog.step(1, "포맷 배분: " + " · ".join(f"{i + 1:03d} {f}" for i, f in enumerate(fm)))
            plan = planner.make_plan(path, settings, analysis_client_factory, body.count, prog)
            return planner.summary_line(plan)

        if not tk.start_task(path, "plan", planner.plan_steps(), work):
            raise HTTPException(status_code=409, detail="이미 기획 중이에요")
        return full(path)

    # ----- 🎬 앱 안 생성 -----
    def pricing_cfg():
        from app.core.paths import find_repo_root
        from app.production.pricing import load_pricing

        try:
            return load_pricing(find_repo_root())
        except Exception:
            return None

    @router.get("/campaigns/{campaign_id}/gen/models")
    def gen_models(campaign_id: str, count: int = 3, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        st = cp.read_state(path)
        plan = pl.read_plan(path) or {"videos": []}
        cuts = next((v["cuts"] for v in plan.get("videos", []) if v.get("cuts")), None)  # 복제형: 컷 길이로 계산
        return {"models": gen.models_with_estimates(max(1, min(30, count)), pricing_cfg(), cuts),
                "cuts": len(cuts or []), "length": round(sum(float(c["seconds"]) for c in cuts), 1) if cuts else None,
                "default": gen.DEFAULT_MODEL, "settings": st["gen_settings"], "image_model": gen.IMAGE_MODEL}

    @router.put("/campaigns/{campaign_id}/gen/settings")
    def gen_settings(campaign_id: str, body: GenSettings, outputs: Path = Depends(outputs_dir_provider)):
        path = cdir(outputs, campaign_id)
        patch = {k: v for k, v in body.model_dump().items() if v is not None}
        if "model" in patch:
            patch["model_chosen"] = True

        def fn(st: dict) -> None:
            st["gen_settings"].update(patch)

        cp.update_state(path, fn)
        return full(path)

    @router.post("/campaigns/{campaign_id}/generate")
    def generate(campaign_id: str, body: GenerateRequest, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        path = cdir(outputs, campaign_id)
        st = cp.read_state(path)
        model = body.model or st["gen_settings"].get("model") or gen.DEFAULT_MODEL
        plan = pl.read_plan(path) or {"videos": []}
        known = {int(v["index"]) for v in plan.get("videos", [])}
        idx = [i for i in body.indexes if i in known]
        if not idx:
            raise HTTPException(status_code=400, detail="생성할 영상을 골라 주세요 (기획을 먼저 만들어야 해요)")
        if not gen.ref_images(path, st):
            raise HTTPException(status_code=400, detail="상품 사진을 먼저 올려 주세요 (④ 상품 사진)")
        if any(v.get("cuts") for v in plan["videos"] if int(v["index"]) in idx) and not gen.model_info(model).get("cut"):
            raise HTTPException(status_code=400, detail=f"{gen.model_info(model).get('label', model)} 은(는) 컷 길이를 맞출 수 없어서 복제형에 못 써요. Kling 이나 Grok 으로 골라 주세요.")
        queued = gen.queue_generate(path, idx, model, settings)
        return {"queued": queued, **fin.list_videos(path), "campaign": full(path)}

    @router.post("/campaigns/{campaign_id}/plan/videos/{index}/project")
    def plan_to_project(campaign_id: str, index: int, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        """🧬 기획 → short_auto 프로젝트 (영상 만들기 전). 씬마다 참고 이미지·카메라·제품 행동·배경·나레이션·원본 자막 참고."""
        from app.shopping.studio_export import export_plan_to_project

        path = cdir(outputs, campaign_id)
        try:
            info = export_plan_to_project(path, outputs, index, settings=settings)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"studio": info, **fin.list_videos(path)}

    @router.post("/campaigns/{campaign_id}/videos/{index}/studio")
    def to_studio(campaign_id: str, index: int, outputs: Path = Depends(outputs_dir_provider)):
        """⑨ 다듬기: 이 편을 short_auto 프로젝트로 (클립 1 → 씬 1 …)."""
        from app.shopping.studio_export import export_to_project

        path = cdir(outputs, campaign_id)
        try:
            info = export_to_project(path, outputs, index)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"studio": info, **fin.list_videos(path)}

    @router.post("/campaigns/{campaign_id}/videos/{index}/approve")
    def approve(campaign_id: str, index: int, body: ApproveRequest | None = None, outputs: Path = Depends(outputs_dir_provider),
                settings=Depends(settings_provider)):
        """✓ 완성: OK 표시 + 바로 마감 대기열로. 대제목을 합칠지는 여기서 고름 (기본 안 넣음)."""
        path = cdir(outputs, campaign_id)
        title = bool(body.title) if body else False

        def choose(st: dict) -> None:
            st["results"].setdefault(str(index), {})["title_choice"] = title

        cp.update_state(path, choose)
        fin.set_review(path, index, "ok")
        if shutil.which("ffmpeg") is None:
            raise HTTPException(status_code=400, detail="ffmpeg 를 찾을 수 없어요")
        fin.queue_finish(path, [index], settings, transcription_client_factory)
        return fin.list_videos(path)

    @router.post("/campaigns/{campaign_id}/videos/{index}/fix")
    def fix(campaign_id: str, index: int, body: FixRequest, outputs: Path = Depends(outputs_dir_provider), settings=Depends(settings_provider)):
        """🔧 수정 → 다시 생성 (사유를 프롬프트에 반영, 같은 번호로 교체)."""
        path = cdir(outputs, campaign_id)
        labels = {"product": "제품 모양 이상", "english": "영어 대사", "scene": "장면 어색", "text": "글자 나옴"}
        note = ", ".join(labels.get(r, r) for r in body.reasons) + (f" / {body.note}" if body.note else "")
        fin.set_review(path, index, "fix", note)
        st = cp.read_state(path)
        model = body.model or (st["gen"].get(str(index)) or {}).get("model") or st["gen_settings"].get("model") or gen.DEFAULT_MODEL
        gen.queue_generate(path, [index], model, settings, fix={"reasons": body.reasons, "note": body.note})
        return fin.list_videos(path)

    return router
