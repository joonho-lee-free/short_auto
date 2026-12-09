"""영상 AI 모델별 크레딧 요금표 + 프로젝트별 크레딧 사용 기록.

- 요금표: <repo>/config/model_pricing.json (없으면 기본값 사용, 화면에서 수정 시 파일 생성)
  {
    "updated_at": "2026-11-12",
    "unit": "크레딧",
    "balance": 120,                       # 남은 크레딧 (직접 입력, 없으면 null)
    "models": {
      "grok_video_v15_lite": {"durations": {"5": 5}},   # 길이(초) -> 크레딧 (모르면 null)
      ...
    }
  }
  각 모델의 durations 키 = 그 모델로 실제 생성 가능한 길이(초).
  영상 생성 시 요청 길이는 이 목록 중 가장 가까운 길이로 맞춰집니다.

- 사용 기록: outputs/<project>/credit_usage.json
  영상 생성이 성공할 때마다 1건 기록 (일반 생성 / 피드백 재생성 구분).
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

PRICING_FILENAME = "model_pricing.json"
CREDIT_USAGE_FILENAME = "credit_usage.json"

_lock = threading.Lock()


class ModelPricing(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # 길이(초, 문자열 키) -> 크레딧 (모르면 None)
    durations: dict[str, float | None] = Field(default_factory=dict)
    note: str = ""


class PricingConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    updated_at: str = ""
    unit: str = "크레딧"
    balance: float | None = None
    models: dict[str, ModelPricing] = Field(default_factory=dict)
    # 파일에서 읽었는지(False면 기본값)
    is_default: bool = False


class PricingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    updated_at: str | None = None
    unit: str | None = None
    # balance를 비우려면 clear_balance=True
    balance: float | None = None
    clear_balance: bool = False
    models: dict[str, ModelPricing] | None = None


class CreditUsageEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    at: str
    scene_id: int
    model: str
    requested_duration: float
    billed_duration: int
    credits: float | None = None
    kind: str = "generate"  # "generate" | "regenerate"


class CreditUsageSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    entries: list[CreditUsageEntry] = Field(default_factory=list)
    total_credits: float = 0.0
    # 요금이 미설정이라 합계에서 빠진 건수
    unknown_count: int = 0
    generate_count: int = 0
    regenerate_count: int = 0
    regenerate_credits: float = 0.0
    # 씬별 합계 {scene_id: credits}
    per_scene: dict[str, float] = Field(default_factory=dict)
    per_scene_count: dict[str, int] = Field(default_factory=dict)


# 기본 요금표: 길이 목록은 기존 코드의 모델별 제약(Kling 5/10, Veo 4/6/8, Seedance·Minimax·Grok 5)과 동일.
# 크레딧은 확인된 값만 넣고 나머지는 None(미설정) — 화면의 [요금표 편집]에서 채워 주세요.
DEFAULT_PRICING: dict[str, Any] = {
    "updated_at": "",
    "unit": "크레딧",
    "balance": None,
    "models": {
        "kling_o3_flf": {"durations": {"5": None, "10": None}},
        "minimax_h3": {"durations": {"5": 10}},
        "grok_video_v15_lite": {"durations": {"5": 5}},
        "veo3_1": {"durations": {"4": None, "6": None, "8": None}},
        # Veo 3.1 Lite (힉스필드 CLI id: veo3_1_lite) — 8초 10크레딧은 사용자 확인 값, 나머지는 요금표 편집에서 채워 주세요
        "veo3_1_lite": {"durations": {"4": None, "6": None, "8": 10}},
        "seedance_2_0": {"durations": {"5": None}},
        # Seedance 2.5: 15초를 한 번에 (쇼핑 쇼츠 · AI가 직접 말함). 크레딧은 요금표 편집에서 채워 주세요
        "seedance_2_5": {"durations": {"15": None}},
        # 아래 모델은 길이 제약이 코드에 정해져 있지 않아 화면 선택지(4/5/6/8/10초)를 그대로 둠
        "wan3_0": {"durations": {"4": None, "5": None, "6": None, "8": None, "10": None}},
        "flux_3_video": {"durations": {"4": None, "5": None, "6": None, "8": None, "10": None}},
        "hf_mult_motion_control": {"durations": {"4": None, "5": None, "6": None, "8": None, "10": None}},
        "gemini_omni": {"durations": {"4": None, "5": None, "6": None, "8": None, "10": None}},
    },
}

# 요금표에 없는 모델의 길이 규칙 (기존 _run_higgsfield_generate 규칙과 동일)
_FALLBACK_RULES: list[tuple[str, list[int]]] = [
    ("seedance", [5]),
    ("kling", [5, 10]),
    ("minimax", [5]),
    ("grok", [5]),
    ("veo", [4, 6, 8]),
]


def pricing_path(repo_root: Path) -> Path:
    return repo_root / "config" / PRICING_FILENAME


def _default_config() -> PricingConfig:
    cfg = PricingConfig.model_validate(DEFAULT_PRICING)
    cfg.is_default = True
    return cfg


def load_pricing(repo_root: Path) -> PricingConfig:
    path = pricing_path(repo_root)
    if not path.exists():
        return _default_config()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        cfg = PricingConfig.model_validate(raw)
    except Exception:
        return _default_config()
    # 파일에 없는 기본 모델은 기본값으로 채워서 보여줌
    for mid, mp in _default_config().models.items():
        cfg.models.setdefault(mid, mp)
    cfg.is_default = False
    return cfg


def save_pricing(repo_root: Path, cfg: PricingConfig) -> PricingConfig:
    path = pricing_path(repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = cfg.model_dump(exclude={"is_default"})
    with _lock:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    cfg.is_default = False
    return cfg


def update_pricing(repo_root: Path, req: PricingUpdateRequest) -> PricingConfig:
    cfg = load_pricing(repo_root)
    if req.updated_at is not None:
        cfg.updated_at = req.updated_at.strip()
    if req.unit is not None and req.unit.strip():
        cfg.unit = req.unit.strip()
    if req.clear_balance:
        cfg.balance = None
    elif req.balance is not None:
        if req.balance < 0:
            raise ValueError("남은 크레딧은 0 이상이어야 합니다.")
        cfg.balance = req.balance
    if req.models is not None:
        cleaned: dict[str, ModelPricing] = {}
        for mid, mp in req.models.items():
            durs: dict[str, float | None] = {}
            for k, v in mp.durations.items():
                try:
                    sec = int(float(k))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{mid}: 길이 '{k}'는 숫자(초)여야 합니다.") from exc
                if sec <= 0 or sec > 60:
                    raise ValueError(f"{mid}: 길이는 1~60초 사이여야 합니다.")
                if v is not None and v < 0:
                    raise ValueError(f"{mid}: 크레딧은 0 이상이어야 합니다.")
                durs[str(sec)] = v
            if not durs:
                raise ValueError(f"{mid}: 생성 가능한 길이를 1개 이상 남겨 주세요.")
            cleaned[mid] = ModelPricing(durations=dict(sorted(durs.items(), key=lambda kv: int(kv[0]))), note=mp.note)
        cfg.models = cleaned
    if not cfg.updated_at:
        cfg.updated_at = datetime.now().strftime("%Y-%m-%d")
    return save_pricing(repo_root, cfg)


# 🔒 크레딧 잠금: 이 모델은 항상 이 크레딧 이하로만 만듦 (길이를 그 크레딧짜리로 강제 고정)
CREDIT_LOCKS: dict[str, float] = {"veo3_1_lite": 10}
# 요금표에 값이 없을 때 쓰는 잠금 길이
_LOCK_DEFAULT_DURATION: dict[str, int] = {"veo3_1_lite": 8}


class CreditLockError(ValueError):
    pass


def locked_duration(model: str, cfg: PricingConfig | None) -> int | None:
    """크레딧 잠금 모델이면 잠금 크레딧 이하에서 가장 긴 길이. 잠금 모델이 아니면 None.

    요금표 길이가 전부 잠금 크레딧보다 비싸면 CreditLockError."""
    cap = CREDIT_LOCKS.get(model)
    if cap is None:
        return None
    mp = cfg.models.get(model) if cfg is not None else None
    priced = {int(k): v for k, v in (mp.durations.items() if mp else []) if v is not None}
    ok = [d for d, c in priced.items() if c <= cap]
    if ok:
        return max(ok)
    if priced:
        cheapest = min(priced.items(), key=lambda kv: kv[1])
        raise CreditLockError(
            f"{model}은 {cap:g}크레딧으로 잠겨 있는데, 요금표상 가장 싼 길이도 {cheapest[0]}초 {cheapest[1]:g}크레딧이에요. "
            "요금표를 확인하거나 다른 모델을 골라 주세요."
        )
    return _LOCK_DEFAULT_DURATION.get(model, 8)


# ⏱️ 1초 단위로 길이를 받는 모델: (최소, 최대) 초 — Higgsfield 모델 정보로 확인 (2026-11-15)
#   Kling 3.0 Omni Frames 3~15초 · Grok Imagine 1.5 Lite 1~15초 · Grok 1.5 2~15초 · Grok Video 1~15초
EXACT_DURATION_MODELS: dict[str, tuple[int, int]] = {
    "kling_o3_flf": (3, 15),
    "grok_video_v15_lite": (1, 15),
    "grok_video_v15": (2, 15),
    "grok_video": (1, 15),
}
# 1초당 크레딧 (Higgsfield 조회값). 요금표에 그 길이 값이 없을 때 씀 (요금표에 값이 있으면 그걸로 1초당 값을 계산)
PER_SECOND_CREDITS: dict[str, float] = {"kling_o3_flf": 1.25, "grok_video_v15_lite": 1.0}


def exact_range(model: str) -> tuple[int, int] | None:
    return EXACT_DURATION_MODELS.get(model)


def allowed_durations(model: str, cfg: PricingConfig | None) -> list[int]:
    """모델로 생성 가능한 길이(초) 목록. 요금표 우선, 없으면 기존 규칙, 그래도 없으면 None(제한 없음)을 뜻하는 [].

    크레딧 잠금 모델은 잠금 길이 하나만."""
    rng = exact_range(model)
    if rng:
        return list(range(rng[0], rng[1] + 1))
    if model in CREDIT_LOCKS:
        try:
            return [locked_duration(model, cfg) or 8]
        except CreditLockError:
            return [_LOCK_DEFAULT_DURATION.get(model, 8)]
    if cfg is not None:
        mp = cfg.models.get(model)
        if mp and mp.durations:
            return sorted(int(k) for k in mp.durations)
    for key, durs in _FALLBACK_RULES:
        if key in model:
            return list(durs)
    return []


def snap_duration(model: str, duration: float, cfg: PricingConfig | None) -> int:
    """요청 길이를 모델이 지원하는 가장 가까운 길이로 맞춤 (동률이면 긴 쪽)."""
    req = max(1, int(round(float(duration or 0) or 5)))
    rng = exact_range(model)
    if rng:
        return max(rng[0], min(rng[1], req))
    allowed = allowed_durations(model, cfg)
    if not allowed:
        return req
    return min(allowed, key=lambda d: (abs(d - req), -d))


def credits_for(model: str, duration: float, cfg: PricingConfig | None) -> tuple[int, float | None]:
    """(실제 생성 길이, 크레딧 또는 None)."""
    billed = snap_duration(model, duration, cfg)
    mp = cfg.models.get(model) if cfg is not None else None
    if mp and mp.durations.get(str(billed)) is not None:
        return billed, mp.durations.get(str(billed))
    if exact_range(model):
        # 1초 단위 모델: 요금표에 적힌 길이들로 1초당 값을 계산, 없으면 조회값
        known = [(int(k), float(v)) for k, v in (mp.durations.items() if mp else []) if v is not None and str(k).isdigit() and int(k) > 0]
        rate = sum(v for _, v in known) / sum(k for k, _ in known) if known else PER_SECOND_CREDITS.get(model)
        return billed, (round(rate * billed, 2) if rate else None)
    return billed, None


# ---------------- 사용 기록 ----------------

def usage_path(project_dir: Path) -> Path:
    return project_dir / CREDIT_USAGE_FILENAME


def read_usage(project_dir: Path) -> list[CreditUsageEntry]:
    path = usage_path(project_dir)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [CreditUsageEntry.model_validate(x) for x in raw if isinstance(x, dict)]
    except Exception:
        return []


def record_usage(
    project_dir: Path,
    repo_root: Path,
    scene_id: int,
    model: str,
    duration: float,
    kind: str = "generate",
) -> CreditUsageEntry:
    cfg = load_pricing(repo_root)
    billed, credits = credits_for(model, duration, cfg)
    entry = CreditUsageEntry(
        at=datetime.now().isoformat(timespec="seconds"),
        scene_id=scene_id,
        model=model,
        requested_duration=float(duration or 0),
        billed_duration=billed,
        credits=credits,
        kind=kind if kind in ("generate", "regenerate") else "generate",
    )
    with _lock:
        entries = read_usage(project_dir)
        entries.append(entry)
        usage_path(project_dir).write_text(
            json.dumps([e.model_dump() for e in entries], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return entry


def record_usage_credits(project_dir: Path, scene_id: int, model: str, duration: float, credits: float | None,
                         kind: str = "generate", billed_duration: int | None = None) -> CreditUsageEntry:
    """크레딧을 이미 아는 생성(🧩 템플릿 등)을 그대로 기록."""
    entry = CreditUsageEntry(
        at=datetime.now().isoformat(timespec="seconds"), scene_id=scene_id, model=model,
        requested_duration=float(duration or 0), billed_duration=int(billed_duration or round(float(duration or 0))),
        credits=credits, kind=kind if kind in ("generate", "regenerate") else "generate",
    )
    with _lock:
        entries = read_usage(project_dir)
        entries.append(entry)
        usage_path(project_dir).write_text(json.dumps([e.model_dump() for e in entries], ensure_ascii=False, indent=2), encoding="utf-8")
    return entry


def summarize_usage(project_dir: Path) -> CreditUsageSummary:
    entries = read_usage(project_dir)
    s = CreditUsageSummary(entries=entries)
    for e in entries:
        key = str(e.scene_id)
        s.per_scene_count[key] = s.per_scene_count.get(key, 0) + 1
        if e.kind == "regenerate":
            s.regenerate_count += 1
        else:
            s.generate_count += 1
        if e.credits is None:
            s.unknown_count += 1
            continue
        s.total_credits += e.credits
        s.per_scene[key] = s.per_scene.get(key, 0.0) + e.credits
        if e.kind == "regenerate":
            s.regenerate_credits += e.credits
    return s
