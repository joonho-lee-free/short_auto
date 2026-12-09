"""🔤 프로젝트 폰트 폴더(short_auto/fonts) 목록 · 파일 (화면 미리보기가 영상과 같은 글꼴로 보이게)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.production.subtitle_style import project_font_faces, project_fonts_dir

_MEDIA = {".ttf": "font/ttf", ".otf": "font/otf", ".ttc": "font/collection"}


def create_fonts_router() -> APIRouter:
    router = APIRouter(prefix="/api/fonts", tags=["fonts"])

    @router.get("")
    def list_fonts():
        d = project_fonts_dir()
        return {
            "fonts_dir": str(d) if d else None,
            "faces": [{**f, "url": f"/api/fonts/file/{f['file']}"} for f in project_font_faces()],
        }

    @router.get("/file/{name}")
    def font_file(name: str):
        d = project_fonts_dir()
        if d is None or "/" in name or "\\" in name or name.startswith("."):
            raise HTTPException(status_code=404, detail="폰트를 찾지 못했어요.")
        path = d / name
        if not path.is_file() or path.suffix.lower() not in _MEDIA:
            raise HTTPException(status_code=404, detail="폰트를 찾지 못했어요.")
        return FileResponse(path, media_type=_MEDIA[path.suffix.lower()], headers={"Cache-Control": "max-age=86400"})

    return router
