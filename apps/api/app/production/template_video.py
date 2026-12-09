"""🧩 쇼츠 템플릿 — Higgsfield Marketing Studio(marketing_studio_video)로 한 편을 통째로 만들기.

① 리서치 ~ ⑤ 기획 → ⑥ 씬 대본 → ⑦ 템플릿 세팅(포맷·아바타·사진·대사) → 영상(테이크) → 대부분 바로 업로드.
추가 작업이 필요한 편만 [🎬 씬별 후작업으로] → 장면이 바뀌는 곳마다 씬으로 나눠 아래 쇼츠오토 씬 카드로
(템플릿 목소리를 씬마다 잘라 '나레이션'으로 씀 → 자막·✨ 강조 문구·🔊 효과음 · 필요한 씬만 우리 나레이션으로 교체).

project/template/state.json = {"takes": [{id, file, mode, avatar_id, resolution, duration, photos, script, scene, prompt, created_at}], "selected": id}
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path

TEMPLATE_DIR = "template"
MODEL = "marketing_studio_video"
MODES = {  # 화면 이름 → Marketing Studio mode (서버가 대소문자 정리)
    "UGC": "UGC 실사용 · 시연 · 추천 · ASMR",
    "Product Review": "내돈내산 리뷰",
    "Unboxing": "언박싱 · 하울",
    "Tutorial": "사용법 · 설치",
}
# ⑤ 기획의 포맷 → mode
FORMAT_TO_MODE = (("리뷰", "Product Review"), ("언박싱", "Unboxing"), ("하울", "Unboxing"), ("사용법", "Tutorial"), ("설치", "Tutorial"))
# Higgsfield 기본 아바타 중 한국 이름 (미리보기는 화면에서 확인)
AVATARS = [
    {"id": "bcd9e6ee-c000-48e6-9f4b-a20fc2a674f7", "name": "Minji", "gender": "female",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/eadd09d6-7b7f-4bed-9196-b2142d1e1527.webp"},
    {"id": "ed87431a-e819-4547-a846-940fe20b52f3", "name": "Hana", "gender": "female",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/8aec05e4-f69c-4529-a611-ba48684f3b7c.webp"},
    {"id": "fbed59e1-4b8d-4625-9140-ef2044e0be72", "name": "Sora", "gender": "female",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/cadc3025-4aff-4fb4-b0b9-4356be792509.webp"},
    {"id": "45a4bd6d-3ab9-4b05-b3dd-a887dc594a44", "name": "Miso", "gender": "female",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/b554025a-4880-452e-badd-6b2abb54a61d.webp"},
    {"id": "ffc8862b-0b8a-485c-88e1-f89196d3dc10", "name": "Jia", "gender": "female",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/8d5948e6-db10-46b2-b48f-9728fba0b6c4.webp"},
    {"id": "24d6d9cc-42df-43c7-bdfc-be06f317b924", "name": "Yuna", "gender": "female",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/4c6df1c6-a407-46b4-85e9-889f28f2a601.webp"},
    {"id": "48b5553f-4bad-4b87-9a39-4f0088664ed7", "name": "Joon", "gender": "male",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/06d85ea1-d1f0-4925-af08-9428c9359deb.webp"},
    {"id": "b6971dd4-55fa-4e64-b318-392b16504284", "name": "Jin", "gender": "male",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/b22101a2-fdd9-410f-a889-aaf6359b200e.webp"},
    {"id": "6c21ac3e-1f76-4a35-91a6-60f334a0fafa", "name": "Tae", "gender": "male",
     "preview": "https://cdn.higgsfield.ai/marketing_studio_avatar/8c3c75ac-8f88-44fe-a63d-0f33f64ab1a2.webp"},
]
# 미리 확인한 값 (Higgsfield 비용 확인, 2026-11): 화면에 '약'으로 표시
# ⏱️ 초당 크레딧 (Higgsfield 실제 청구: 720p 12초 = 60 → 5/초, 1080p 15초 = 195 → 13/초). 길이 12~15초 1초 단위
PER_SECOND = {"720p": 5.0, "1080p": 13.0}
DURATIONS = (12, 13, 14, 15)


def credits_for(resolution: str, duration: int) -> float | None:
    rate = PER_SECOND.get(resolution)
    return round(rate * int(duration), 2) if rate else None


COST_HINT = {(r, d): credits_for(r, d) for r in PER_SECOND for d in DURATIONS}

# ── 프롬프트 = AI:ON 쇼핑 쇼츠 팩토리 스킬 Stage 3 '행별 프롬프트' 그대로 ─────────────────────────────
# 주요 요청사항 (화면 체크칸) → 프롬프트 문장
REQUESTS = {
    "hands": ("✋ 손 위주 (얼굴 없이)", True,
              "Human presence: HANDS ONLY / partial body / off-frame. No face in frame."),
    "face": ("🙂 얼굴 리액션 1~2초만 허용", False,
             "One brief face reaction is allowed, under 2 seconds, only at the verdict moment."),
    "macro": ("🔍 작동 부위 매크로 클로즈업", True,
              "Use macro and extreme close-up on the product's working part."),
    "action": ("⚙️ 제품이 실제로 작동하는 순간 포함", True,
               "Must include the moment the product actually works (motion, mechanism, result)."),
    "beforeafter": ("↔️ 같은 앵글 비포 → 애프터", False,
                    "Show before → product working → after from the SAME fixed angle to emphasize the change."),
    "asmr": ("🎧 ASMR (말 없이 제품 소리)", False,
             "ASMR style: intimate close-up, no music, product sounds only (tape, packaging, motor, tapping)."),
}
DEFAULT_REQUESTS = [k for k, (_l, on, _t) in REQUESTS.items() if on]
# 형식별 스타일 (스킬 그대로)
STYLE = {
    "UGC": "handheld realistic UGC, natural daylight",
    "Product Review": "honest review feel, hands holding and turning the product, close-up on finish and details",
    "Unboxing": "parcel-opening excitement, hands close-up, top-down angle",
    "Tutorial": "3-step install/operation demo, hands close-up",
}
NEGATIVE = (
    "no text overlay, no captions, no subtitles, no on-screen text, no watermarks, no lower-third, no graphic typography, "
    "no brand callout banners, no third-party logos, no English speech, no English dialogue, no foreign language voiceover, "
    "no non-Korean accent, no talking head, no face-centered framing, no person dominating the frame, no full-body model "
    "posing, no influencer-style presentation shot, no woman or man presenter, no model posing with the product, no full body."
)


def tdir(project_dir: Path) -> Path:
    d = project_dir / TEMPLATE_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _state_path(project_dir: Path) -> Path:
    return tdir(project_dir) / "state.json"


def read_state(project_dir: Path) -> dict:
    try:
        st = json.loads(_state_path(project_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    st.setdefault("takes", [])
    st.setdefault("selected", None)
    st.setdefault("settings", {})
    return st


def _write_state(project_dir: Path, st: dict) -> None:
    _state_path(project_dir).write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


# ── 기본값: ⑥ 씬 대본 · ⑤ 기획 포맷 · ④ 상품 사진 ─────────────────────────────
def campaign_dir(project_dir: Path) -> Path | None:
    """이 프로젝트에 연결된 쇼핑 캠페인 폴더 (① 리서치 ~ ⑤ 기획)."""
    cid = ""
    for name in ("shopping_link.json", "shop_script.json"):
        try:
            cid = str(json.loads((project_dir / name).read_text(encoding="utf-8")).get("campaign_id") or "")
        except (OSError, ValueError, AttributeError):
            cid = ""
        if cid:
            break
    if not cid:
        return None
    try:
        from app.shopping import campaigns as cp

        d = cp.campaign_dir(project_dir.parent, cid)
        return d if d.exists() else None
    except Exception:  # noqa: BLE001
        return None


def sync_photos(project_dir: Path) -> None:
    """④ 사진 → 이 프로젝트 상품 사진(scenes/prodref_*). 템플릿은 씬 대본을 안 거치므로 여기서 직접 맞춤."""
    cdir = campaign_dir(project_dir)
    if cdir is None:
        return
    src = cdir / "product" / "images"
    if not src.exists():
        return
    from app.production.service import SCENES_DIR_NAME
    from app.shopping.studio_export import PRODUCT_REF_PREFIX

    d = project_dir / SCENES_DIR_NAME
    for f in sorted(src.iterdir()):
        if f.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        dest = d / f"{PRODUCT_REF_PREFIX}{f.name}"
        if not dest.exists() or dest.stat().st_mtime < f.stat().st_mtime:
            d.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)


def mode_for_format(fmt: str) -> str:
    for key, mode in FORMAT_TO_MODE:
        if key in str(fmt or ""):
            return mode
    return "UGC"


def set_draft(project_dir: Path, plan: dict) -> dict:
    """⑤ 기획 1편 → ⑥ 템플릿 칸 채우기 (대사·훅·형식·장면). 씬 카드는 안 만듦."""
    script = " ".join(x.strip() for x in [*(plan.get("lines") or []), str(plan.get("cta") or "")] if str(x).strip())
    draft = {"plan_index": plan.get("index"), "title": str(plan.get("title") or "").strip(), "format": str(plan.get("format") or ""),
             "mode": mode_for_format(plan.get("format") or ""), "script": script, "hook": str(plan.get("hook") or "").strip(),
             "guide": str(plan.get("guide") or "").strip()[:600], "at": datetime.now().isoformat(timespec="seconds")}
    st = read_state(project_dir)
    st["draft"] = draft
    st["settings"].pop("mode", None)  # 새 편의 형식을 따름
    _write_state(project_dir, st)
    sync_photos(project_dir)
    return draft


def default_script(project_dir: Path) -> tuple[str, str]:
    """⑥ 씬 대본에서 (대사 전체, 장면 설명). 대본이 없으면 빈 값."""
    try:
        from app.scripts.files import read_final_script_state
        from app.scripts.structured import parse_structured_script

        st = read_final_script_state(project_dir)
        scenes = parse_structured_script(st.final_script) if st else []
    except Exception:  # noqa: BLE001
        scenes = []
    lines = [s.narration.strip() for s in scenes if s.narration.strip()]
    acts = [s.character_action.strip() for s in scenes if s.character_action.strip()]
    return " ".join(lines), " → ".join(acts)


def default_mode(project_dir: Path) -> str:
    try:
        fmt = str(json.loads((project_dir / "shop_script.json").read_text(encoding="utf-8")).get("format") or "")
    except (OSError, ValueError):
        fmt = ""
    for key, mode in FORMAT_TO_MODE:
        if key in fmt:
            return mode
    return "UGC"


def product_photos(project_dir: Path) -> list[Path]:
    """④ 상품 사진 (⭐ 고른 사진 먼저, 여러 칸 사진은 뺌)."""
    from app.production.service import _product_ref_images

    return _product_ref_images(project_dir, limit=8)


def build_prompt(script: str, guide: str = "", hook: str = "", *, mode: str = "UGC", product: str = "",
                 requests: list[str] | None = None) -> str:
    """스킬 Stage 3-4 '행별 프롬프트' 형식: 씬 → 프레이밍(고정) → 인물/배경 → 음성/대사 → 제품 → 스타일 → 네거티브."""
    req = [k for k in (DEFAULT_REQUESTS if requests is None else requests) if k in REQUESTS]
    asmr = "asmr" in req
    lines = []
    scene = " ".join(x for x in (f"Opening hook (first 2 seconds): {hook.strip()}." if hook.strip() else "",
                                 guide.strip()) if x)
    if scene:
        lines.append(f"Scene (written in Korean, follow it): {scene}")
    framing = ("Framing (fixed): PRODUCT-FOCUSED shot. The product fills most of the frame. Camera stays on the product — "
               "its surface, mechanism, motion, before/after change. Human presence is minimal: hands only / partial body / "
               "over-the-shoulder / off-frame. AVOID: talking-head framing, person centered in frame, face filling the shot.")
    lines.append(framing)
    lines += [f"Request: {REQUESTS[k][2]}" for k in req]
    lines.append("Person/background (fixed): Korean person, Korean home interior (Korean apartment living room / one-room / "
                 "kitchen / veranda / window side). Korean people and Korean settings only.")
    if asmr and not script.strip():
        lines.append("Voice: no dialogue. Korean audio only (product sounds).")
    else:
        lines.append("Voice/dialogue (fixed): The character speaks KOREAN ONLY, in a natural native Korean accent.\n"
                     f'Spoken line (Korean, verbatim): "{script.strip().replace(chr(34), chr(39))}"\n'
                     "Do NOT speak English. Do NOT translate the line. Do NOT use any other language.")
    lines.append("Product: " + (f"{product.strip()}, " if product.strip() else "")
                 + "keep it EXACTLY as in the reference images (shape, color, material, printed parts, buttons).")
    lines.append(f"Style: {STYLE.get(mode, STYLE['UGC'])}" + ("; ASMR intimate close-up, no music" if asmr else "") + ".")
    lines.append(f"Negative: {NEGATIVE}")
    lines.append("Clean image only. Korean audio only. Product is the subject.")
    return "\n".join(lines)


def product_name(project_dir: Path) -> str:
    """연결된 쇼핑 캠페인의 상품 이름 (없으면 빈 값)."""
    cid = ""
    for name in ("shop_script.json", "shopping_link.json"):
        try:
            cid = str(json.loads((project_dir / name).read_text(encoding="utf-8")).get("campaign_id") or "")
        except (OSError, ValueError, AttributeError):
            cid = ""
        if cid:
            break
    if not cid:
        return ""
    try:
        from app.shopping import campaigns as cp

        st = cp.read_state(cp.campaign_dir(project_dir.parent, cid))
        return str((st.get("product") or {}).get("name") or "")
    except Exception:  # noqa: BLE001
        return ""


def _settings(req: dict) -> dict:
    """요청 정리 (화면·미리보기·생성이 같은 값을 씀)."""
    resolution = req.get("resolution") if req.get("resolution") in ("480p", "720p", "1080p") else "720p"
    try:
        duration = max(12, min(15, int(req.get("duration") or 12)))
    except (TypeError, ValueError):
        duration = 12
    requests = req.get("requests")
    requests = [k for k in requests if k in REQUESTS] if isinstance(requests, list) else list(DEFAULT_REQUESTS)
    return {"mode": req.get("mode") if req.get("mode") in MODES else "UGC", "resolution": resolution, "duration": duration,
            "script": str(req.get("script") or "").strip(), "guide": str(req.get("guide") or req.get("scene") or "").strip(),
            "hook": str(req.get("hook") or "").strip(), "product": str(req.get("product") or "").strip(),
            # ✋ 손 위주면 아바타를 보내지 않음 (아바타를 받으면 그 사람이 주인공이 됨)
            "requests": requests, "avatar_id": "" if "hands" in requests else str(req.get("avatar_id") or ""),
            "audio": req.get("audio", True) is not False}


def preview(project_dir: Path, req: dict) -> dict:
    """③ 만들기 전 확인: 실제로 보낼 프롬프트 · 설정 · 크레딧."""
    s = _settings(req)
    all_photos = {p.name for p in product_photos(project_dir)}
    photos = [n for n in (req.get("photos") or []) if n in all_photos][:3]
    avatar = next((a for a in AVATARS if a["id"] == s["avatar_id"]), None)
    return {"model": MODEL, "aspect_ratio": "9:16", "mode": s["mode"], "mode_label": MODES[s["mode"]],
            "resolution": s["resolution"], "duration": s["duration"], "audio": s["audio"],
            "credits": credits_for(s["resolution"], s["duration"]), "per_second": PER_SECOND.get(s["resolution"]), "photos": photos,
            "avatar": ("없음 (원본 구성 따라감)" if req.get("use_reference") and not req.get("ref_avatar")
                       else avatar["name"] if avatar else (s["avatar_id"] or ("없음 (✋ 손 위주라 아바타 안 씀)" if "hands" in s["requests"] else "없음"))),
            "reference": bool(req.get("use_reference")),
            "prompt": build_prompt(s["script"], s["guide"], s["hook"], mode=s["mode"], product=s["product"], requests=s["requests"])}


def state_for_ui(project_dir: Path, project_id: str) -> dict:
    sync_photos(project_dir)
    st = read_state(project_dir)
    draft = st.get("draft") or {}
    script, scene = (draft.get("script", ""), draft.get("guide", "")) if draft else default_script(project_dir)
    base = f"/api/projects/{project_id}/template/file/"
    photos = [{"name": p.name, "url": f"/api/projects/{project_id}/production/scenes/{p.name}"} for p in product_photos(project_dir)]
    takes = []
    for t in st["takes"]:
        f = tdir(project_dir) / t["file"]
        takes.append({**t, "url": base + t["file"] if f.exists() else None})
    return {
        "modes": [{"key": k, "label": v} for k, v in MODES.items()],
        "avatars": AVATARS,
        "photos": photos,
        "requests": [{"key": k, "label": l} for k, (l, _on, _t) in REQUESTS.items()],
        "draft": ({k: draft.get(k) for k in ("plan_index", "title", "format", "at")} if draft else None),
        "imported": st.get("imported"),
        "defaults": {"mode": draft.get("mode") or default_mode(project_dir), "script": script, "scene": scene, "guide": scene,
                     "hook": draft.get("hook", ""),
                     "product": product_name(project_dir), "requests": list(DEFAULT_REQUESTS), "resolution": "720p", "duration": 12,
                     "avatar_id": "", "photos": [p["name"] for p in photos[:2]]},
        "settings": st.get("settings") or {},
        "cost_hint": [{"resolution": r, "duration": d, "credits": c} for (r, d), c in COST_HINT.items()],
        "per_second": PER_SECOND,
        "durations": list(DURATIONS),
        "takes": list(reversed(takes)),
        "reference": {**(st.get("ad_reference") or {}),
                      "source_url": (f"/api/projects/{project_id}/template/reference/source" if reference_source(project_dir) else None),
                      "source_name": (reference_source(project_dir).name if reference_source(project_dir) else None),
                      "own_source": (tdir(project_dir) / "reference_source.mp4").exists()},
        "selected": st.get("selected"),
    }


# ── 생성 ────────────────────────────────────────────────────────────────────
def _cli_cmd(hf_bin: str, prompt: str, mode: str, avatar_id: str, images: list[Path], resolution: str, duration: int,
             audio: bool, avatar_json: bool, ad_reference_id: str = "") -> list[str]:
    cmd = [hf_bin, "generate", "create", MODEL, "--prompt", prompt, "--aspect-ratio", "9:16", "--mode", mode,
           "--resolution", resolution, "--duration", str(duration), "--generate-audio", "true" if audio else "false"]
    if ad_reference_id:
        cmd += ["--ad-reference-id", ad_reference_id]
    if avatar_id:
        cmd += ["--avatar-ids", json.dumps([avatar_id]) if avatar_json else avatar_id]
    for img in images:
        cmd += ["--image", str(img)]
    return cmd + ["--wait", "--json"]


# 화면 형식 → Marketing Studio mode 슬러그 (CLI는 슬러그를 받음 · 앞에서부터 시도)
MODE_SLUGS = {
    "UGC": ("ugc", "UGC"),
    "Product Review": ("product_review", "Product Review"),
    "Unboxing": ("ugc_unboxing", "unboxing", "Unboxing"),
    "Tutorial": ("ugc_how_to", "tutorial", "Tutorial"),
}
_MODE_FAIL_RE = re.compile(r"프리셋\s*유형|preset\s*type|invalid[^\n]{0,40}mode|mode[^\n]{0,40}invalid|unknown[^\n]{0,20}mode", re.IGNORECASE)


def _mode_rejected(out: str) -> bool:
    return bool(_MODE_FAIL_RE.search(out or ""))


UPLOAD_RETRIES = 3
UPLOAD_BACKOFF = (4, 8, 15)
_UPLOAD_FAIL_RE = re.compile(r"upload_url|PUT media|media bytes|upload", re.IGNORECASE)
UPLOAD_MAX_SIDE = 1600


def _upload_failed(out: str) -> bool:
    """사진 올리기(영상 생성 전) 단계의 실패인지 — 이때만 자동으로 다시 시도 (크레딧 이중 사용 방지)."""
    return bool(_UPLOAD_FAIL_RE.search(out or ""))


def _upload_ready(project_dir: Path, images: list[Path]) -> list[Path]:
    """올릴 사진을 가볍게: 긴 변 1600px 이하 JPEG (큰 PNG·WEBP에서 업로드가 끊기는 걸 줄임). 실패하면 원본."""
    out = []
    d = tdir(project_dir) / "_upload"
    for img in images:
        try:
            from PIL import Image

            d.mkdir(parents=True, exist_ok=True)
            dest = d / f"{img.stem}.jpg"
            if not dest.exists() or dest.stat().st_mtime < img.stat().st_mtime:
                with Image.open(img) as im:
                    im = im.convert("RGB")
                    im.thumbnail((UPLOAD_MAX_SIDE, UPLOAD_MAX_SIDE))
                    im.save(dest, "JPEG", quality=90)
            out.append(dest)
        except Exception:  # noqa: BLE001
            out.append(img)
    return out


def generate(project_dir: Path, req: dict, runner=None, downloader=None, sleeper=None) -> dict:
    """⑦ 템플릿으로 한 편 만들기 → template/take_NN.mp4. 반환 = 새 테이크."""
    from app.production.service import _extract_url_from_higgsfield_output, _resolve_higgsfield_bin

    s = _settings(req)
    script, mode, resolution, duration, avatar_id = s["script"], s["mode"], s["resolution"], s["duration"], s["avatar_id"]
    if not script and "asmr" not in s["requests"]:
        raise ValueError("대사가 비어 있어요 — ⑥ 씬 대본을 먼저 만들거나 대사를 적어 주세요")
    if avatar_id and avatar_id not in {a["id"] for a in AVATARS} and not re.fullmatch(r"[0-9a-f-]{36}", avatar_id):
        raise ValueError("아바타를 다시 골라 주세요")
    all_photos = {p.name: p for p in product_photos(project_dir)}
    names = [n for n in (req.get("photos") or []) if n in all_photos][:3] or list(all_photos)[:2]
    images = [all_photos[n] for n in names]
    if not images:
        raise ValueError("④ 상품 사진이 없어요 — 정면·측면 사진을 먼저 넣어 주세요")
    prompt = build_prompt(script, s["guide"], s["hook"], mode=mode, product=s["product"], requests=s["requests"])

    images = _upload_ready(project_dir, images)
    ref_id = ""
    if req.get("use_reference"):
        ref = read_state(project_dir).get("ad_reference") or {}
        if not ref.get("id") or ref.get("status") != "ready":
            raise ValueError("📼 원본 구성 레퍼런스가 아직 준비 안 됐어요 — 먼저 '원본 영상 분석해서 레퍼런스 만들기'를 눌러 주세요")
        ref_id = ref["id"]
        if not req.get("ref_avatar"):
            avatar_id = ""  # 레퍼런스 모드: 인물(아바타)을 억지로 넣지 않음 — 원본 구성 그대로
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25 * 60))
    hf = _resolve_higgsfield_bin() if runner is None else "higgsfield"
    avatar_json = False
    slugs = list(MODE_SLUGS.get(mode, (mode,)))
    slug_i = 0
    looked_up = False
    upload_tries = 0
    res = None
    while True:
        res = run(_cli_cmd(hf, prompt, slugs[slug_i], avatar_id, images, resolution, duration, s["audio"], avatar_json, ref_id))
        out = res.stderr or res.stdout or ""
        if res.returncode == 0:
            break
        if _mode_rejected(out) and slug_i + 1 < len(slugs):
            slug_i += 1  # 이 CLI가 받는 형식 이름으로 다시 (검사 단계 오류라 크레딧 안 씀)
            continue
        if _mode_rejected(out) and not looked_up:
            looked_up = True  # 마지막으로 CLI의 형식 목록(preset list marketing-studio-v2)에서 맞는 이름 찾기
            extra = [x for x in _preset_types(hf, mode, run) if x not in slugs]
            if extra:
                slugs += extra
                slug_i += 1
                continue
        if not avatar_json and avatar_id and "avatar" in out.lower() and not _upload_failed(out):
            avatar_json = True  # 배열을 JSON으로 받는 CLI 버전
            continue
        if _upload_failed(out) and upload_tries < UPLOAD_RETRIES:
            # 사진 올리기 단계에서 끊김 (HTTP 520 등) — 영상 생성 전이라 크레딧 안 씀 → 잠깐 쉬고 다시
            (sleeper or time.sleep)(UPLOAD_BACKOFF[min(upload_tries, len(UPLOAD_BACKOFF) - 1)])
            upload_tries += 1
            continue
        break
    if res.returncode != 0 and _mode_rejected(res.stderr or res.stdout or ""):
        raise RuntimeError(f"Higgsfield가 형식({MODES.get(mode, mode)})을 받지 않았어요 — 시도한 이름: {', '.join(slugs)}. "
                           "영상은 만들기 전이라 크레딧은 안 썼어요. 다른 형식으로 바꿔 보거나 이 메시지를 알려 주세요.\n"
                           f"{(res.stderr or res.stdout or '').strip()[-300:]}")
    if res.returncode != 0:
        out = (res.stderr or res.stdout or "").strip()
        if _upload_failed(out):
            raise RuntimeError("Higgsfield에 상품 사진을 올리는 중 서버 쪽 연결이 끊겼어요 (HTTP 520 등, "
                               f"{UPLOAD_RETRIES + 1}번 시도). 영상은 만들기 전이라 크레딧은 안 썼어요 — 1~2분 뒤 다시 눌러 주세요.\n{out[-300:]}")
        reason = _job_fail_reason(hf, out, run)
        if reason is not None:
            tip = ("\n· 📼 원본 구성 레퍼런스를 썼다면: 체크를 끄고 한 번 만들어 보거나, 원본을 15~60초 짧은 영상으로 바꿔 다시 분석해 보세요."
                   if ref_id else "")
            raise RuntimeError("Higgsfield 서버에서 영상 생성이 실패했어요 (실패한 작업 크레딧은 Higgsfield가 돌려줘요).\n"
                               f"이유: {reason or '서버가 이유를 알려주지 않았어요'}{tip}")
        raise RuntimeError(f"Higgsfield 템플릿 생성 실패: {out[-500:]}")
    url = _extract_url_from_higgsfield_output(res.stdout)

    st = read_state(project_dir)
    n = 1 + max([int(m.group(1)) for t in st["takes"] if (m := re.match(r"take_(\d+)", t.get("file", "")))] or [0])
    name = f"take_{n:02d}.mp4"
    out = tdir(project_dir) / name
    if downloader is not None:
        downloader(url, out)
    else:
        import httpx

        r = httpx.get(url, timeout=180.0, follow_redirects=True)
        if r.status_code != 200 or len(r.content) < 10000:
            raise RuntimeError(f"영상 다운로드 실패 (HTTP {r.status_code})")
        out.write_bytes(r.content)
    take = {"id": uuid.uuid4().hex[:8], "file": name, "mode": mode, "mode_slug": slugs[slug_i], "ad_reference_id": ref_id or None, "avatar_id": avatar_id, "resolution": resolution,
            "duration": duration, "photos": names, "script": script, "scene": s["guide"], "guide": s["guide"],
            "hook": s["hook"], "product": s["product"], "requests": s["requests"], "prompt": prompt, "source_url": url, "credits": credits_for(resolution, duration),
            "created_at": datetime.now().isoformat(timespec="seconds")}
    st["takes"].append(take)
    try:  # 💰 프로젝트 크레딧 사용 기록 (자동·쇼츠와 같은 곳)
        from app.production.pricing import record_usage_credits

        record_usage_credits(project_dir, 0, MODEL, duration, take["credits"],
                             kind="regenerate" if len(st["takes"]) > 1 else "generate", billed_duration=duration)
    except Exception as exc:  # noqa: BLE001
        print(f"[Template] 크레딧 기록 생략: {exc}")
    st["settings"] = {k: take[k] for k in ("mode", "avatar_id", "resolution", "duration", "photos", "requests", "product")}
    if not st.get("selected"):
        st["selected"] = take["id"]
    _write_state(project_dir, st)
    return take


_JOB_FAILED_RE = re.compile(r"job ([0-9a-fA-F-]{36}) ended with status", re.IGNORECASE)


def _job_fail_reason(hf: str, out: str, run) -> str | None:
    """'job … ended with status "failed"' 이면 `generate get <job> --json` 으로 실패 이유를 읽음. 그런 오류가 아니면 None."""
    m = _JOB_FAILED_RE.search(out or "")
    if not m:
        return None
    try:
        res = run([hf, "generate", "get", m.group(1), "--json"])
        data = json.loads(res.stdout or "null")
    except Exception:  # noqa: BLE001
        return ""
    found = []
    for d in _walk(data):
        for k in ("fail_reason", "fail_reason_type", "error", "error_description", "reason", "message"):
            v = d.get(k)
            if isinstance(v, str) and v.strip() and v.strip() not in found:
                found.append(v.strip())
    return " / ".join(found)[:400]


_MODE_KEYS = {"UGC": ("ugc",), "Product Review": ("review",), "Unboxing": ("unbox",), "Tutorial": ("tutorial", "how_to", "howto")}


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _preset_types(hf: str, mode: str, run) -> list[str]:
    """`hf preset list marketing-studio-v2 --json` 에서 형식에 맞는 type/slug 후보."""
    try:
        res = run([hf, "preset", "list", "marketing-studio-v2", "--json"])
        data = json.loads(res.stdout or "null")
    except Exception:  # noqa: BLE001
        return []
    keys = _MODE_KEYS.get(mode, (mode.lower(),))
    found: list[str] = []
    for d in _walk(data):
        for k in ("type", "slug", "mode", "preset_type"):
            v = d.get(k)
            if isinstance(v, str) and any(x in v.lower() for x in keys) and v not in found and "virtual" not in v.lower():
                found.append(v)
    return found[:4]


# ── 📼 원본 구성 레퍼런스 (Marketing Studio ad reference) ─────────────────────────────
_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
REF_READY = {"completed", "complete", "ready", "done", "success", "succeeded", "analyzed", "finished", "active"}
REF_WAIT_SECONDS = 15 * 60


def _out_id(stdout: str, keys=("id", "upload_id", "media_id", "ad_reference_id", "uuid")) -> str:
    try:
        data = json.loads(stdout or "null")
        for d in _walk(data):
            for k in keys:
                v = d.get(k)
                if isinstance(v, str) and _UUID_RE.fullmatch(v):
                    return v
    except ValueError:
        pass
    m = _UUID_RE.search(stdout or "")
    return m.group(0) if m else ""


def _out_status(stdout: str) -> str:
    try:
        for d in _walk(json.loads(stdout or "null")):
            v = d.get("status")
            if isinstance(v, str):
                return v.lower()
    except ValueError:
        pass
    return ""


def reference_source(project_dir: Path) -> Path | None:
    """원본 영상: 직접 올린 것(template/reference_source.mp4) 먼저, 없으면 ② 가이드에서 받은 원본(소리 포함)."""
    own = tdir(project_dir) / "reference_source.mp4"
    if own.exists():
        return own
    cdir = campaign_dir(project_dir)
    if cdir is None:
        return None
    from app.shopping.reference import REF_DIR

    d = cdir / REF_DIR
    for n in ("original.mp4", "video_only.mp4"):
        if (d / n).exists():
            return d / n
    return None


REF_MAX_SECS = 15.0


def _probe_video(path: Path) -> tuple[str, int, int, float]:
    res = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,height:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True)
    try:
        d = json.loads(res.stdout or "{}")
        st = (d.get("streams") or [{}])[0]
        return (str(st.get("codec_name") or ""), int(st.get("width") or 0), int(st.get("height") or 0),
                float((d.get("format") or {}).get("duration") or 0))
    except (ValueError, TypeError):
        return "", 0, 0, 0.0


def prepare_reference_video(project_dir: Path, src: Path, trim: bool = True) -> tuple[Path, dict]:
    """Higgsfield가 확실히 읽게: H.264 + AAC · 세로 720px 이상 · (기본) 앞 15초만.
    유튜브에서 받은 원본은 AV1·360p 인 경우가 많아 분석·생성이 실패할 수 있음."""
    codec, w, h, dur = _probe_video(src)
    out = tdir(project_dir) / "_upload" / "reference_h264.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    secs = min(dur, REF_MAX_SECS) if (trim and dur > 0) else dur
    vf = "scale=720:-2" if (w and h and w < h) else "scale=-2:720" if (w and h) else "scale=720:-2"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]
    if trim and dur > REF_MAX_SECS:
        cmd += ["-t", f"{REF_MAX_SECS:.2f}"]
    cmd += ["-vf", f"{vf},fps=30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or not out.exists():
        raise RuntimeError(f"원본 영상 변환 실패: {res.stderr[-300:]}")
    return out, {"source_codec": codec, "source_size": f"{w}x{h}", "source_secs": round(dur, 2), "used_secs": round(secs, 2),
                 "trimmed": bool(trim and dur > REF_MAX_SECS)}


def create_reference(project_dir: Path, runner=None, sleeper=None, clock=None, trim: bool = True) -> dict:
    """원본 영상 → Higgsfield에 올림 → ad reference 만들기 → 분석 끝날 때까지 기다림 (몇 분)."""
    from app.production.service import _resolve_higgsfield_bin

    src = reference_source(project_dir)
    if src is None:
        raise ValueError("원본 영상이 없어요 — ② 가이드에서 원본 영상을 받거나, 여기서 원본 영상 파일을 올려 주세요")
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10 * 60))
    hf = _resolve_higgsfield_bin() if runner is None else "higgsfield"
    wait = sleeper or time.sleep
    now = clock or time.monotonic

    def call(cmd: list[str], what: str):
        res = None
        for i in range(UPLOAD_RETRIES + 1):
            res = run(cmd)
            if res.returncode == 0:
                return res
            if i < UPLOAD_RETRIES and re.search(r"HTTP 5\d\d|upload|timeout|reset", res.stderr or res.stdout or "", re.IGNORECASE):
                wait(UPLOAD_BACKOFF[min(i, len(UPLOAD_BACKOFF) - 1)])
                continue
            break
        raise RuntimeError(f"{what} 실패: {(res.stderr or res.stdout or '').strip()[-400:]}")

    ready_src, info = prepare_reference_video(project_dir, src, trim=trim)
    up = call([hf, "upload", "create", str(ready_src), "--json"], "원본 영상 올리기")
    upload_id = _out_id(up.stdout)
    if not upload_id:
        raise RuntimeError(f"원본 영상 올리기 결과에서 ID를 못 찾았어요: {(up.stdout or '')[-300:]}")
    cr = call([hf, "marketing-studio", "ad-references", "create", "--video-input", upload_id, "--json"], "레퍼런스 만들기")
    ref_id = _out_id(cr.stdout, ("id", "ad_reference_id"))
    if not ref_id:
        raise RuntimeError(f"레퍼런스 ID를 못 찾았어요: {(cr.stdout or '')[-300:]}")
    status = _out_status(cr.stdout)
    start = now()
    while status not in REF_READY:
        if status and re.search(r"fail|error|cancel|reject", status):
            raise RuntimeError(f"Higgsfield가 원본 영상 분석에 실패했어요 (상태: {status}). 짧은 영상(15~60초)일수록 잘 돼요.")
        if now() - start > REF_WAIT_SECONDS:
            raise RuntimeError("원본 영상 분석이 15분 넘게 안 끝났어요 — 잠시 뒤 '상태 다시 확인'을 눌러 주세요")
        wait(10)
        g = run([hf, "marketing-studio", "ad-references", "get", ref_id, "--json"])
        cr = None
        status = _out_status(g.stdout) if g.returncode == 0 else ""
        if g.returncode == 0 and not status:
            status = "ready"  # 상태 칸이 없으면 만들어진 것으로 봄
    st = read_state(project_dir)
    st["ad_reference"] = {"id": ref_id, "status": "ready", "source": src.name, "upload_id": upload_id, **info,
                          "created_at": datetime.now().isoformat(timespec="seconds")}
    _write_state(project_dir, st)
    return st["ad_reference"]


def clear_reference(project_dir: Path) -> None:
    st = read_state(project_dir)
    st.pop("ad_reference", None)
    _write_state(project_dir, st)
    (tdir(project_dir) / "reference_source.mp4").unlink(missing_ok=True)


def select_take(project_dir: Path, take_id: str) -> None:
    st = read_state(project_dir)
    if not any(t["id"] == take_id for t in st["takes"]):
        raise ValueError("테이크를 찾을 수 없어요")
    st["selected"] = take_id
    _write_state(project_dir, st)


def delete_take(project_dir: Path, take_id: str) -> None:
    st = read_state(project_dir)
    t = next((t for t in st["takes"] if t["id"] == take_id), None)
    if t is None:
        raise ValueError("테이크를 찾을 수 없어요")
    (tdir(project_dir) / t["file"]).unlink(missing_ok=True)
    st["takes"] = [x for x in st["takes"] if x["id"] != take_id]
    if st.get("selected") == take_id:
        st["selected"] = st["takes"][-1]["id"] if st["takes"] else None
    _write_state(project_dir, st)


def take_file(project_dir: Path, name: str) -> Path:
    f = tdir(project_dir) / Path(name).name
    if not f.is_file():
        raise ValueError("파일이 없어요")
    return f


# ── 🎬 씬별 후작업으로: 장면 전환마다 씬 · 템플릿 목소리를 씬별 나레이션으로 ─────────────
def cut_points(video: Path, threshold: float = 0.3, min_len: float = 0.8) -> list[float]:
    """화면이 확 바뀌는 시각들 (짧은 컷은 앞 컷에 합침). 반환 = 경계 시각들 (처음 0·끝 제외)."""
    from app.production.service import _get_audio_duration

    dur = _get_audio_duration(video)
    res = subprocess.run(["ffmpeg", "-v", "info", "-i", str(video), "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    times = sorted({round(float(m.group(1)), 2) for m in re.finditer(r"pts_time:([0-9.]+)", res.stderr)})
    out: list[float] = []
    last = 0.0
    for t in times:
        if t - last >= min_len and dur - t >= min_len:
            out.append(t)
            last = t
    return out


def _transcribe_words(audio: Path, settings) -> list[dict]:
    key = getattr(settings, "openai_api_key", "") if settings is not None else ""
    if not key:
        return []
    try:
        from openai import OpenAI

        with audio.open("rb") as fh:
            r = OpenAI(api_key=key).audio.transcriptions.create(model="whisper-1", file=fh, response_format="verbose_json",
                                                                timestamp_granularities=["word"], language="ko")
        raw = r.model_dump() if hasattr(r, "model_dump") else dict(r)
        return [{"word": str(w.get("word", "")).strip(), "start": float(w.get("start", 0)), "end": float(w.get("end", 0))}
                for w in raw.get("words") or [] if str(w.get("word", "")).strip()]
    except Exception as exc:  # noqa: BLE001
        print(f"[Template] 받아쓰기 실패 — 대사 칸은 비워 둠: {exc}")
        return []


def import_take(project_dir: Path, take_id: str | None, settings=None, words: list[dict] | None = None, replace: bool = False,
                append: bool = False) -> int:
    """테이크 → 아래 쇼츠오토 씬들. 반환 = 이번에 만든 씬 수.
    append=True 면 기존 씬은 그대로 두고 뒤에 이어 붙임 (씬 8, 9, …)."""
    from app.production import service as svc
    from app.production.structured_scenes import rebuild_audio_timeline

    st = read_state(project_dir)
    tid = take_id or st.get("selected")
    take = next((t for t in st["takes"] if t["id"] == tid), None)
    if take is None:
        raise ValueError("가져올 테이크를 골라 주세요")
    video = take_file(project_dir, take["file"])
    scenes_file = project_dir / svc.VIDEO_SCENES_FILENAME
    existing = json.loads(scenes_file.read_text(encoding="utf-8") or "[]") if scenes_file.exists() else []
    if existing and not replace and not append:
        raise ValueError("이미 씬 카드가 있어요 — '🎬 새로 나누기'(기존 씬 지움) 또는 '➕ 뒤에 이어 붙이기'로 눌러 주세요")
    if not append:
        existing = []
    first_id = max((int(x.get("scene_id") or 0) for x in existing), default=0) + 1
    label = Path(take["file"]).stem  # take_02
    d = project_dir / svc.SCENES_DIR_NAME
    if replace and not append and d.exists():
        for f in d.glob("scene_*"):
            f.unlink(missing_ok=True)
    d.mkdir(parents=True, exist_ok=True)

    dur = svc._get_audio_duration(video)
    bounds = [0.0, *cut_points(video), round(dur, 3)]
    full_audio = tdir(project_dir) / "_import_audio.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(full_audio)],
                   capture_output=True)
    if words is None:
        words = _transcribe_words(full_audio, settings) if full_audio.exists() else []

    scenes = []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        sid = first_id + i
        seg = round(b - a, 3)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.3f}", "-i", str(video), "-t", f"{seg:.3f}", "-c:v", "libx264", "-preset",
                        "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                        str(d / f"scene_{sid:02d}_video.mp4")], capture_output=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{seg:.3f}", "-i", str(full_audio), "-c:a", "pcm_s16le",
                        str(d / f"scene_{sid:02d}_voice.wav")], capture_output=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(d / f"scene_{sid:02d}_video.mp4"), "-frames:v", "1",
                        str(d / f"scene_{sid:02d}_final.png")], capture_output=True)
        text = " ".join(w["word"] for w in words if a - 0.05 <= w["start"] < b - 0.05).strip()
        scenes.append({
            "scene_id": sid, "title": f"{label} · 컷 {i + 1}", "template_take": tid, "narration": text, "voice_text": text, "voice_from_video": True,
            "start": round(a, 3), "end": round(b, 3), "video_duration": seg, "target_duration": seg,
            "duration_frames": int(round(seg * svc.FPS)), "start_image_prompt": "", "character_action": "", "camera_action": "",
            "video_source": "template", "merge_ambient": False,
        })
    full_audio.unlink(missing_ok=True)
    scenes_file.write_text(json.dumps(existing + scenes, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        rebuild_audio_timeline(project_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"[Template] 나레이션 타임라인 생략: {exc}")
    st["imported"] = {"take_id": tid, "scenes": len(scenes), "first": first_id, "last": first_id + len(scenes) - 1,
                      "append": bool(append), "total": len(existing) + len(scenes), "at": datetime.now().isoformat(timespec="seconds")}
    _write_state(project_dir, st)
    return len(scenes)
