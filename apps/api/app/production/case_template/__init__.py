"""🏆 제작사례 템플릿: 원본 자료 + spec.json 한 장 → 오늘 제작사례와 같은 퀄리티의 쇼츠.

종류(templates/*.json): shop_intro 가게 소개형 · (이어서) remix 원본 재구성형 · photo_motion 사진→움직임형 · ppt_motion 기관 소개형
사용: python -m app.production.case_template <프로젝트 폴더> init <종류> | preview | render
"""

import shutil as _shutil
from pathlib import Path as _Path

TEMPLATES = _Path(__file__).parent / "templates"


def init_spec(proj: _Path, kind: str) -> _Path:
    """템플릿 spec 을 <프로젝트>/case/spec.json 으로 꺼내고 원본 칸(case/src/)을 만듦."""
    src = TEMPLATES / f"{kind}.json"
    if not kind.isidentifier() or not src.is_file():
        raise ValueError(f"없는 템플릿이에요: {kind}")
    dst = proj / "case" / "spec.json"
    if dst.exists():
        raise FileExistsError(f"이미 있어요: {dst}")
    (dst.parent / "src").mkdir(parents=True, exist_ok=True)
    _shutil.copy(src, dst)
    return dst
