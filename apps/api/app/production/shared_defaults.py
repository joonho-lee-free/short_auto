"""🔁 프로젝트 사이에 이어지는 '마지막으로 저장한 설정'.

저장 위치: outputs/_shared_defaults.json
- subtitle_style : 💬 자막 스타일 (위치·글꼴·크기·색·외곽선·박스·자간 등)
- merge_style    : 🎬 전체 씬 합치기의 대제목(글자·색·크기·위치) + 위/아래 띠 (씬 선택·순서는 프로젝트마다 따로)

규칙
- 프로젝트에서 자막 스타일 / 합치기 설정을 저장하면 여기에도 같이 저장됩니다.
- 아직 직접 바꾼 적이 없는(기본값 그대로인) 프로젝트는 여기 값을 불러와 씁니다.
  → 새 프로젝트를 만들어도 지난번 설정이 그대로 이어짐
- 이미 자기 설정이 있는 프로젝트는 건드리지 않습니다.
- 이 파일이 아직 없으면 가장 최근에 수정된 다른 프로젝트의 설정을 찾아 씁니다.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Callable

SHARED_DEFAULTS_FILENAME = "_shared_defaults.json"


def shared_path(project_dir: Path) -> Path:
    return project_dir.parent / SHARED_DEFAULTS_FILENAME


def _read(project_dir: Path) -> dict:
    try:
        data = json.loads(shared_path(project_dir).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_shared(project_dir: Path, key: str):
    return _read(project_dir).get(key)


def set_shared(project_dir: Path, key: str, value) -> None:
    """원자적으로 저장 (실패해도 프로젝트 저장에는 영향 없음)."""
    try:
        path = shared_path(project_dir)
        if not path.parent.exists() or not is_project(project_dir):
            return
        data = _read(project_dir)
        data[key] = value
        fd, tmp = tempfile.mkstemp(prefix=".shared.", suffix=".tmp", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception as exc:  # noqa: BLE001
        print(f"[shared defaults] 저장 생략: {exc}")


def find_latest_from_projects(project_dir: Path, filename: str, extract: Callable[[dict], object | None]):
    """다른 프로젝트 폴더 중 가장 최근에 수정된 설정 파일에서 값을 찾음 (extract가 None이면 건너뜀)."""
    parent = project_dir.parent
    if not parent.exists():
        return None
    candidates: list[tuple[float, Path]] = []
    for child in parent.iterdir():
        if not child.is_dir() or child.resolve() == project_dir.resolve() or not is_project(child):
            continue
        f = child / filename
        if f.is_file():
            try:
                candidates.append((f.stat().st_mtime, f))
            except OSError:
                continue
    for _, f in sorted(candidates, reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            value = extract(data)
            if value is not None:
                return value
    return None


def is_project(project_dir: Path) -> bool:
    return (project_dir / "project.json").is_file()


def _has_channel(project_dir: Path) -> bool:
    try:
        return bool(json.loads((project_dir / "finish.json").read_text(encoding="utf-8")).get("channel"))
    except Exception:
        return False


def inherited(project_dir: Path, key: str, filename: str, extract: Callable[[dict], object | None]):
    """공유값 → 없으면 최근 프로젝트에서 찾아 공유값으로 저장. (프로젝트 폴더가 아니면 None)"""
    if not is_project(project_dir) or _has_channel(project_dir):  # 📺 채널 프리셋 프로젝트는 남의 설정을 이어받지 않음
        return None
    value = get_shared(project_dir, key)
    if value is not None:
        return value
    value = find_latest_from_projects(project_dir, filename, extract)
    if value is not None:
        set_shared(project_dir, key, value)
    return value
