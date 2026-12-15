"""🏆 제작사례 템플릿: 원본 자료 + spec.json 한 장 → 오늘 제작사례와 같은 퀄리티의 쇼츠.

번호·이름은 catalog.json (번호_형식_핵심키워드, 예: 04_숏_가게소개 = 4번, 2026-12-15 대표). 틀(templates/*.json): shop_intro 가게 소개형 · (이어서) remix 원본 재구성형 · photo_motion 사진→움직임형 · ppt_motion 기관 소개형
사용: python -m app.production.case_template <프로젝트 폴더> init <번호|종류> | preview | render
"""

import json as _json
import re as _re
import shutil as _shutil
from pathlib import Path as _Path

TEMPLATES = _Path(__file__).parent / "templates"
CATALOG = _Path(__file__).parent / "catalog.json"


def catalog() -> list[dict]:
    """🧩 제작템플릿 목록 (catalog.json) + 이름 code = 번호_형식_핵심키워드 (예: 01_숏_관광홍보)."""
    items = _json.loads(CATALOG.read_text("utf-8"))["items"]
    return [{**t, "code": f"{t['no']:02d}_{t['form']}_{t['key']}"} for t in items]


def resolve(key: str) -> dict:
    """'09' · '9번' · '04_숏_가게소개' · 'shop_intro' 어느 것이든 → 그 템플릿 (자동 조립 틀 engine 이 있어야 함)."""
    key = str(key).strip()
    num = _re.fullmatch(r"(?:템플릿\s*)?0*(\d+)\s*번?", key) or _re.match(r"0*(\d+)_", key) or _re.search(r"_0*(\d+)$", key)  # 새 이름(앞 번호)·예전 이름(뒤 번호)
    for t in catalog():
        if (num and t["no"] == int(num[1])) or key in (t["code"], t["engine"]):
            if not t["engine"]:
                raise ValueError(f"{t['code']} {t['title']} 은 아직 자동 템플릿이 없어요 (제작사례만 있음)")
            return t
    raise ValueError(f"없는 템플릿이에요: {key}")


def init_spec(proj: _Path, key: str) -> _Path:
    """템플릿 spec 을 <프로젝트>/case/spec.json 으로 꺼내고 원본 칸(case/src/)을 만듦. key 는 번호·이름·engine 모두 됨."""
    src = TEMPLATES / f"{resolve(key)['engine']}.json"
    dst = proj / "case" / "spec.json"
    if dst.exists():
        raise FileExistsError(f"이미 있어요: {dst}")
    (dst.parent / "src").mkdir(parents=True, exist_ok=True)
    _shutil.copy(src, dst)
    return dst
