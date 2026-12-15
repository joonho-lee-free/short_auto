"""🏷️ 씬별 모션 카드 (장소 📍 · 인물 👤 · 슬로건 ✨) — 전체 씬 합치기 마지막에 Remotion 으로 얹음.

scene["card"] = {"type": "place" | "person" | "slogan", "title": "광복로 트리축제", "sub": "중구 광복로 · ~1/31"}
rank = 🏆 순위판: {"type": "rank", "title": "해운대가야밀면", "sub": "1"} → 순위 카드가 있으면 영상 처음부터 왼쪽에 1~N 순위판,
       그 씬이 시작될 때 sub 순위 칸에 title 이 채워져 끝까지 남음 (위 제목은 합치기 설정의 대제목으로)
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

CARD_TYPES = ("place", "person", "slogan", "quote", "rank")  # quote = 📖 책 속 한 문장 + 작은 출처 · rank = 🏆 순위판
_FONTS = [("Pretendard", 700, "Pretendard-Bold.otf"), ("Pretendard", 800, "Pretendard-ExtraBold.otf"), ("Pretendard", 900, "Pretendard-Black.otf")]


def normalize_card(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    kind = raw.get("type") if raw.get("type") in CARD_TYPES else "place"
    title = " ".join(str(raw.get("title") or "").split())[: {"slogan": 14, "quote": 60}.get(kind, 24)]
    return {"type": kind, "title": title, "sub": " ".join(str(raw.get("sub") or "").split())[:40]}


def card_events(scenes: list[dict], clip_seconds: list[float]) -> list[dict]:
    """합치는 순서의 씬들과 각 클립 길이(전환으로 겹친 만큼 뺀 값) → [{type,title,sub,t0,t1}]."""
    out, t = [], 0.0
    for sc, secs in zip(scenes, clip_seconds):
        c = normalize_card(sc.get("card"))
        if c["title"] and secs > 0:
            out.append({**c, "t0": round(t, 3), "t1": round(t + secs, 3)})
        t += max(0.0, secs)
    for e in out:  # 🏆 순위판은 마지막 씬 끝까지
        if e["type"] == "rank":
            e["t1"] = round(t, 3)
    return out


def cards_sig(scenes: list[dict]) -> str:
    items = [normalize_card(sc.get("card")) for sc in scenes]
    return json.dumps(items, sort_keys=True, ensure_ascii=False) if any(c["title"] for c in items) else ""


def apply_cards(project_dir: Path, src: Path, dst: Path, duration: float, events: list[dict]) -> bool:
    """합친 영상 위에 모션 카드를 얹어 dst 로. 카드가 없으면 False."""
    if not events:
        return False
    from app.production.project_settings import get_frame_size

    repo = Path(__file__).resolve().parents[4]
    width, height = get_frame_size(project_dir)
    props = {
        "compositionId": "CardsOverlay", "videoSrc": str(src.resolve()), "cards": events,
        "durationInFrames": max(24, round(duration * 24)), "width": width, "height": height,
        "fontsDir": str(repo / "fonts"), "fontFaces": [{"family": f, "weight": w, "file": n} for f, w, n in _FONTS if (repo / "fonts" / n).exists()],
    }
    # 한글 폴더 안에서 번들하면 Remotion(node)이 죽음 → 임시 폴더(영문 경로)에 props·스테이징
    work = Path(tempfile.mkdtemp(prefix="cards_"))
    props_file = work / "props.json"
    props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
    res = subprocess.run(
        ["node", str(repo / "apps" / "remotion" / "render.mjs"), f"--props={props_file}", f"--output={dst.resolve()}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(repo),
    )
    shutil.rmtree(work, ignore_errors=True)
    if res.returncode != 0 or not dst.exists():
        raise RuntimeError(f"모션 카드 넣기 실패: {(res.stderr or res.stdout)[-600:]}")
    return True
