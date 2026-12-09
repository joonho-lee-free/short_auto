"""🔎 상품 특징 뽑기 — 팩트만.

앱에 이미 있는 자료(② 가이드 받아쓰기 · 컷별 말·화면 글자 · 가이드 분석 · ③ 메모)에서
실제로 나온 내용만 '특징' 후보로 뽑고, 줄마다 근거를 붙임. 사용자가 3~5개 골라 저장하면
⑤ 기획이 대사에 쓸 사실은 이 특징(+메모) 안에서만 씀.

state["product"]["features"]  = 고른 특징 (문자열 목록, 기획이 참조)
state["feature_candidates"]  = 뽑은 후보 [{text, source}] (화면에서 체크해서 고름)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

MAX_FEATURES = 8
MAX_CANDIDATES = 10

RULES = """너는 쇼핑·홍보 쇼츠 기획을 돕는 팩트 체커다. 아래 [자료]에 '실제로 나온 내용'만 근거로, 대상(상품 또는 가게)의 특징을 뽑아라.
- 자료에 없는 내용, 추측, 과장(최고·1위·유일 등 자료에 없는 표현)은 절대 넣지 말 것.
- 한 줄에 특징 하나, 짧은 한국어 명사구 (8~25자). 예: "1919년 개업한 100년 노포", "대표 메뉴: 밀면·냉면·옴면".
- 같은 뜻은 하나로 합칠 것. 6~10개.
- source: 그 특징이 나온 곳을 [자료]의 표시 그대로 (예: "컷 3 말", "컷 1 화면 글자", "받아쓰기 7.6s", "메모", "가이드 분석").
- name: 자료로 확인되는 대상 이름 (모르면 "").
JSON 하나만 출력: {"name": "...", "features": [{"text": "...", "source": "..."}]}"""


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build_sources(path: Path, state: dict) -> list[str]:
    """근거 자료 줄 목록 (표시 · 내용)."""
    out: list[str] = []
    prod = state.get("product") or {}
    if str(prod.get("name") or "").strip():
        out.append(f"[상품명] {prod['name'].strip()}")
    if str(prod.get("notes") or "").strip():
        out.append(f"[메모] {prod['notes'].strip()}")
    guide = state.get("guide") or {}
    if guide.get("title"):
        out.append(f"[가이드 제목] {guide['title']}")
    tr = _read_json(path / "guide" / "transcript.json") or {}
    for s in (tr.get("segments") or [])[:60]:
        if isinstance(s, dict) and str(s.get("text") or "").strip():
            out.append(f"[받아쓰기 {float(s.get('start') or 0):.1f}s] {str(s['text']).strip()}")
    analysis = _read_json(path / "guide" / "analysis.json") or {}
    for i, c in enumerate(analysis.get("cuts") or []):
        if not isinstance(c, dict):
            continue
        if str(c.get("speech") or "").strip():
            out.append(f"[컷 {i + 1} 말] {str(c['speech']).strip()}")
        txt = str(c.get("onscreen_text") or c.get("onscreen_ko") or c.get("onscreen_original") or "").strip()
        if txt:
            out.append(f"[컷 {i + 1} 화면 글자] {txt}")
    onscreen = _read_json(path / "guide" / "reference" / "onscreen_text.json") or []
    for o in onscreen if isinstance(onscreen, list) else []:
        if isinstance(o, dict) and str(o.get("original") or "").strip():
            line = f"[컷 {o.get('cut')} 화면 글자] {str(o['original']).strip()}"
            if line not in out:
                out.append(line)
    p = analysis.get("product") or {}
    if isinstance(p, dict):
        for k in ("name", "category"):
            if p.get(k):
                out.append(f"[가이드 분석 {k}] {p[k]}")
        for sp in p.get("selling_points") or []:
            out.append(f"[가이드 분석] {sp}")
    return out


def _clean(text: str) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip("-•·").strip()
    return t[:60]


def extract(path: Path, state: dict, client) -> dict:
    """후보 뽑기 → {"name", "candidates": [{text, source}]}"""
    sources = build_sources(path, state)
    if len(sources) <= 1:
        raise ValueError("특징을 뽑을 자료가 없어요 — ② 가이드 분석을 먼저 하거나 ③ 메모에 사실을 적어 주세요")
    data = client.analyze(RULES + "\n\n[자료]\n" + "\n".join(sources))
    if not isinstance(data, dict):
        raise ValueError("특징을 읽지 못했어요")
    seen: set[str] = set()
    cands = []
    for f in data.get("features") or []:
        if isinstance(f, str):
            f = {"text": f, "source": ""}
        if not isinstance(f, dict):
            continue
        text = _clean(f.get("text"))
        key = re.sub(r"\s", "", text)
        if not text or key in seen:
            continue
        seen.add(key)
        cands.append({"text": text, "source": _clean(f.get("source"))[:30]})
    return {"name": _clean(data.get("name"))[:40], "candidates": cands[:MAX_CANDIDATES]}


def normalize_features(items) -> list[str]:
    out: list[str] = []
    for x in items or []:
        t = _clean(x)
        if t and t not in out:
            out.append(t)
    return out[:MAX_FEATURES]


def prompt_lines(state: dict) -> list[str]:
    """⑤ 기획 프롬프트에 넣을 [상품] 특징 줄."""
    feats = normalize_features((state.get("product") or {}).get("features"))
    if not feats:
        return []
    return ["- 특징(사실 — 대사·카피에 쓰는 사실은 메모와 이 특징 안에서만, 없는 사실 만들지 말 것): " + " / ".join(feats)]
