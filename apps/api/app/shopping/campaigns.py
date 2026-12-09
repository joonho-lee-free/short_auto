"""🛍️ 쇼핑 쇼츠 캠페인 = 상품 1개 = 허브 폴더 1개.

outputs/_shopping/<YYMMDD_HHMM_상품명>/
  shopping.json            캠페인 정보 (가이드·상품·검토·마감 결과)
  guide/                   가이드(레퍼런스) 링크·받아쓰기·분석  ※ 영상/음성 파일은 남기지 않음
  product/images/          상품 이미지
  plan/campaign.json       Claude 스킬이 만든 플랜 (영상별 카피 7종 + 대사)
  inbox/                   스킬이 만든 클립 (001_리뷰.mp4, 001_리뷰_p2.mp4 …)
  final/                   마감된 mp4 + 업로드 킷 + 업로드목록.csv
  production_settings.json 자막 스타일 (일반 프로젝트에서 마지막으로 저장한 것으로 시작)
  merge_settings.json      대제목·위/아래 띠 (일반 프로젝트에서 마지막으로 저장한 것으로 시작)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

SHOPPING_DIR_NAME = "_shopping"
STATE_FILENAME = "shopping.json"
SUBDIRS = ("guide", "product/images", "plan", "inbox", "final")
_CAMPAIGN_ID_RE = re.compile(r"^\d{6}_\d{4}(_[\w\-]+)?$", re.UNICODE)
_LOCK = threading.RLock()

DEFAULT_TEMPLATE: dict = {
    "subtitles": True,  # 대사를 짧게 끊기 자막으로
    "title": False,  # (예전 값) 대제목은 이제 편마다 ✓ 완성 때 고름 → results[번호].title_choice
    "title_mode": "all",  # all = 영상 내내, first = 처음 N초
    "title_seconds": 3.0,
    "top_band": True,  # 대제목 뒤 반투명 띠
    "bottom_band": True,  # 자막 뒤 반투명 띠
    "cta": True,  # 마지막 N초 CTA 문구
    "cta_text": "궁금하면 아래에서 확인해보세요",
    "cta_seconds": 3.0,
    "stt_timing": True,  # 영상 속 말소리 구간을 받아써서 자막 시간을 맞춤 (OpenAI 키 필요)
    # 무한 루프: 끝 → 처음이 이어지게 (끝 페이드 없음 + 마지막 0.35초에 첫 화면이 스며듦, CTA 는 중간에 짧게)
    "loop": True,
    "callouts": True,  # 화면 중앙 포인트 자막 (핵심 스펙 2~3개, 크고 짧게)
}

DEFAULT_STATE: dict = {
    "campaign_id": "",
    "name": "",
    "created_at": "",
    "updated_at": "",
    "guide": None,
    "product": {
        "name": "",
        "keyword": "",
        "keyword_en": "",
        "coupang_url": "",
        "partners_url": "",
        "price": "",
        "notes": "",
        "features": [],  # 🔎 고른 특징 (⑤ 기획이 대사에 쓸 사실)
    },
    "reviews": {},
    "results": {},
    "template": DEFAULT_TEMPLATE,
    "tasks": {},  # 가이드 분석·기획 진행 상황
    "gen": {},  # 영상 번호별 생성 진행 상황
    # 상품 칸 출처: product_edited = 직접 고친 칸(분석이 안 건드림), product_auto = 분석·링크로 자동으로 채운 칸
    "product_edited": [],
    "product_auto": [],
    "product_check": None,  # 분석한 상품이 예전 상품과 다를 때 {old_name, new_name} → 링크·가격 확인 요청
    # 생성 설정: 모델(기본 Kling O3 Standard — 15초 한 번에·루프 끝 장면), 레퍼런스로 쓸 상품 사진(비우면 앞 3장)
    # model_chosen = 사용자가 직접 고른 모델인지 (아니면 기본 모델이 바뀔 때 따라감)
    # plan_mode: replicate = 🧬 가이드 컷 구조 그대로(기본), diverse = 🎲 리뷰·시연·ASMR 등 포맷 섞기
    "gen_settings": {"model": "kling_o3_flf", "ref_images": [], "count": 3, "model_chosen": False, "plan_mode": "replicate"},
}


AUTO_PRODUCT_FIELDS = ("name", "keyword", "keyword_en")


def mark_product_fields(st: dict, keys, auto: bool) -> None:
    """상품 칸이 직접 쓴 값인지, 자동으로 채운 값인지 기록."""
    edited = [k for k in st.get("product_edited") or [] if isinstance(k, str)]
    autos = [k for k in st.get("product_auto") or [] if isinstance(k, str)]
    for k in keys:
        if k not in AUTO_PRODUCT_FIELDS:
            continue
        if auto:
            if k not in edited and k not in autos:
                autos.append(k)
        else:
            if k not in edited:
                edited.append(k)
            autos = [x for x in autos if x != k]
    st["product_edited"], st["product_auto"] = edited, autos


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def shopping_root(outputs_dir: Path) -> Path:
    return outputs_dir / SHOPPING_DIR_NAME


def folder_slug(name: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", (name or "").strip(), flags=re.UNICODE)
    slug = re.sub(r"_+", "_", slug).strip("_-")
    return slug[:40].rstrip("_-")


def campaign_dir(outputs_dir: Path, campaign_id: str) -> Path:
    if not _CAMPAIGN_ID_RE.fullmatch(campaign_id or ""):
        raise ValueError("잘못된 캠페인 이름이에요")
    root = shopping_root(outputs_dir).resolve()
    path = (root / campaign_id).resolve()
    path.relative_to(root)
    if not (path / STATE_FILENAME).is_file():
        raise FileNotFoundError(campaign_id)
    return path


def safe_child(base: Path, rel: str) -> Path:
    """캠페인 폴더 안의 파일만 (../ 로 빠져나가기 금지)."""
    target = (base / rel).resolve()
    target.relative_to(base.resolve())
    return target


def _merge_defaults(data: dict) -> dict:
    out = json.loads(json.dumps(DEFAULT_STATE))
    for k, v in (data or {}).items():
        if k in ("product", "template", "gen_settings") and isinstance(v, dict):
            out[k].update(v)
        else:
            out[k] = v
    for k in ("product_edited", "product_auto"):
        if not isinstance(out.get(k), list):
            out[k] = []
    for k in ("reviews", "results", "tasks", "gen"):
        if not isinstance(out.get(k), dict):
            out[k] = {}
    if not out["gen_settings"].get("model_chosen"):
        out["gen_settings"]["model"] = DEFAULT_STATE["gen_settings"]["model"]
    return out


def read_state(path: Path) -> dict:
    with _LOCK:
        try:
            data = json.loads((path / STATE_FILENAME).read_text(encoding="utf-8"))
        except Exception:
            data = {}
        return _merge_defaults(data if isinstance(data, dict) else {})


def write_state(path: Path, state: dict) -> dict:
    with _LOCK:
        state = _merge_defaults(state)
        state["updated_at"] = now_iso()
        fd, tmp = tempfile.mkstemp(prefix=".shopping.", suffix=".tmp", dir=str(path))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path / STATE_FILENAME)
        return state


def update_state(path: Path, fn) -> dict:
    """읽기 → 고치기 → 쓰기를 한 번에 (마감 작업이 동시에 결과를 써도 안전)."""
    with _LOCK:
        state = read_state(path)
        fn(state)
        return write_state(path, state)


def _seed_styles(outputs_dir: Path, path: Path) -> None:
    """일반 프로젝트에서 마지막으로 저장한 자막 스타일·대제목/띠 설정으로 시작 (9:16 고정)."""
    shared: dict = {}
    try:
        shared = json.loads((outputs_dir / "_shared_defaults.json").read_text(encoding="utf-8"))
    except Exception:
        shared = {}
    prod = {"aspect_ratio": "9:16"}
    if isinstance(shared.get("subtitle_style"), dict):
        prod["subtitle_style"] = shared["subtitle_style"]
    (path / "production_settings.json").write_text(json.dumps(prod, ensure_ascii=False, indent=2), encoding="utf-8")
    merge = shared.get("merge_style") if isinstance(shared.get("merge_style"), dict) else {}
    merge = json.loads(json.dumps(merge))
    merge.setdefault("title", {})
    merge["title"]["enabled"] = True
    (path / "merge_settings.json").write_text(json.dumps(merge, ensure_ascii=False, indent=2), encoding="utf-8")


def create_campaign(outputs_dir: Path, name: str, now: datetime | None = None) -> dict:
    name = (name or "").strip() or "새 상품"
    root = shopping_root(outputs_dir)
    root.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%y%m%d_%H%M")
    slug = folder_slug(name)
    base = f"{stamp}_{slug}" if slug else stamp
    cid = base
    n = 2
    while (root / cid).exists():
        cid = f"{base}_{n}"
        n += 1
    path = root / cid
    for sub in SUBDIRS:
        (path / sub).mkdir(parents=True, exist_ok=True)
    _seed_styles(outputs_dir, path)
    state = json.loads(json.dumps(DEFAULT_STATE))
    state.update({"campaign_id": cid, "name": name, "created_at": now_iso()})
    state["product"]["name"] = name
    return write_state(path, state)


def list_campaigns(outputs_dir: Path) -> list[dict]:
    root = shopping_root(outputs_dir)
    if not root.exists():
        return []
    out: list[dict] = []
    for child in root.iterdir():
        if not child.is_dir() or not (child / STATE_FILENAME).is_file():
            continue
        st = read_state(child)
        from app.shopping.plan import read_plan

        plan = read_plan(child)
        results = st.get("results", {})
        out.append({
            "campaign_id": child.name,
            "name": st.get("name") or child.name,
            "updated_at": st.get("updated_at", ""),
            "has_guide": bool(st.get("guide")),
            "plan_count": len(plan.get("videos", [])) if plan else 0,
            "clip_count": len([p for p in (child / "inbox").glob("*") if p.suffix.lower() in (".mp4", ".mov", ".webm")]),
            "ok_count": sum(1 for r in st.get("reviews", {}).values() if r.get("status") == "ok"),
            "done_count": sum(1 for r in results.values() if r.get("status") == "done"),
        })
    out.sort(key=lambda c: c["campaign_id"], reverse=True)
    return out


def delete_campaign(outputs_dir: Path, campaign_id: str) -> str:
    """휴지통(outputs/_휴지통)으로 옮김."""
    path = campaign_dir(outputs_dir, campaign_id)
    trash = outputs_dir / "_휴지통"
    trash.mkdir(parents=True, exist_ok=True)
    dest = trash / f"쇼핑_{campaign_id}"
    n = 2
    while dest.exists():
        dest = trash / f"쇼핑_{campaign_id}_{n}"
        n += 1
    shutil.move(str(path), str(dest))
    return dest.name


def rename_campaign(outputs_dir: Path, campaign_id: str, name: str) -> dict:
    path = campaign_dir(outputs_dir, campaign_id)

    def fn(st: dict) -> None:
        st["name"] = (name or "").strip() or st["name"]
        st["name_auto"] = False  # 직접 지은 이름 → 분석이 안 바꿈

    return update_state(path, fn)
