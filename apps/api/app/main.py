from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.paths import find_repo_root
from app.core.settings import load_settings
from app.jobs.router import create_jobs_router
from app.projects.router import create_projects_router
from app.references.audio import extract_reference_audio
from app.references.openai_clients import OpenAIAnalysisClient, OpenAITranscriptionClient
from app.references.router import create_references_router
from app.production.router import create_production_router
from app.production.pricing_router import create_pricing_router
from app.production.subtitle_export_router import create_subtitle_export_router
from app.production.scene_finish_router import create_scene_finish_router
from app.production.shop_scene_router import create_shop_scene_router
from app.production.sfx_router import create_sfx_router
from app.production.still_motion_router import create_still_motion_router
from app.production.clip_room_router import create_clip_room_router
from app.production.template_router import create_template_router
from app.production.style_convert_router import create_style_convert_router
from app.production.fonts_router import create_fonts_router
from app.references.youtube import YouTubeClient
from app.scripts.router import create_scripts_router
from app.shopping.router import create_shopping_router


def create_app(
    repo_root: Path | None = None,
    youtube_client_factory=YouTubeClient,
    audio_extractor=extract_reference_audio,
    transcription_client_factory=OpenAITranscriptionClient,
    analysis_client_factory=OpenAIAnalysisClient,
) -> FastAPI:
    root = repo_root or find_repo_root()
    settings = load_settings(root)
    outputs_dir = root / settings.output_dir
    outputs_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(title="Shorts Auto API")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def outputs_dir_provider() -> Path:
        return outputs_dir

    def settings_provider():
        return settings

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/version")
    def api_version():
        from app.version import API_VERSION

        return {"api_version": API_VERSION}

    @app.get("/api/settings/status")
    def settings_status():
        return {
            "openai_api_key": bool(settings.openai_api_key),
            "youtube_api_key": bool(settings.youtube_api_key),
            "higgsfield_api_key": bool(settings.higgsfield_api_key),
            "qwen3_tts_base_url": settings.qwen3_tts_base_url,
            "reference_voice_path": settings.reference_voice_path,
            "reference_voice_text": bool(settings.reference_voice_text),
            "bgm_path": settings.bgm_path,
            "bgm_volume": settings.bgm_volume,
            "output_dir": settings.output_dir,
        }

    app.include_router(create_projects_router(outputs_dir_provider))
    app.include_router(create_jobs_router(outputs_dir_provider))
    app.include_router(
        create_references_router(
            outputs_dir_provider,
            settings_provider,
            youtube_client_factory,
            audio_extractor,
            transcription_client_factory,
            analysis_client_factory,
        )
    )
    app.include_router(create_scripts_router(outputs_dir_provider, settings_provider, analysis_client_factory))
    app.include_router(create_production_router(outputs_dir_provider, settings_provider))

    def repo_root_provider() -> Path:
        return root

    app.include_router(create_pricing_router(repo_root_provider, outputs_dir_provider, settings_provider))
    app.include_router(create_subtitle_export_router(outputs_dir_provider))
    app.include_router(create_scene_finish_router(outputs_dir_provider, settings_provider))
    app.include_router(create_shop_scene_router(outputs_dir_provider, settings_provider))
    app.include_router(create_sfx_router(outputs_dir_provider, settings_provider))
    app.include_router(create_still_motion_router(outputs_dir_provider, settings_provider))
    app.include_router(create_clip_room_router(outputs_dir_provider, settings_provider))
    app.include_router(create_template_router(outputs_dir_provider, settings_provider))
    app.include_router(create_style_convert_router(repo_root_provider, settings_provider))
    app.include_router(create_fonts_router())
    app.include_router(
        create_shopping_router(
            outputs_dir_provider,
            settings_provider,
            youtube_client_factory,
            audio_extractor,
            transcription_client_factory,
            analysis_client_factory,
        )
    )
    # 📝 블로그 자동화 (독립 모듈 short_auto/blog_auto)
    import sys
    sys.path.insert(0, str(root))
    from blog_auto.router import create_blog_router
    app.include_router(create_blog_router())
    from app.schedule import create_schedule_router
    app.include_router(create_schedule_router(root, outputs_dir))
    from app.firms import create_firms_router  # 🥊 경쟁사 체급 (직원 수·장비)
    app.include_router(create_firms_router(root))
    from app.sales import create_sales_router  # 🎯 영업 대상 (전수조사 부서 카드)
    app.include_router(create_sales_router(root))
    from app.markets import create_markets_router  # 🏪 상인회(부산 전통시장)
    app.include_router(create_markets_router(root))
    from app.channels import create_channels_router  # 📊 채널 현황
    app.include_router(create_channels_router(root))
    return app


app = create_app()
