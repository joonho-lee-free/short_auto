from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from app.scripts.models import FinalScriptState, ScriptCandidate, ScriptsState


SCRIPT_CANDIDATES_FILE = "candidates.json"
SELECTED_SCRIPT_CANDIDATE_FILE = "selected_script_candidate.json"
FINAL_SCRIPT_FILE = "final_script.md"
FINAL_SCRIPT_STATE_FILE = "final_script_state.json"
# 최종 대본이 바뀔 때마다 직전 대본을 보관 (되돌리기용)
FINAL_SCRIPT_HISTORY_DIR = "final_script_history"
FINAL_SCRIPT_HISTORY_LIMIT = 30
SCRIPT_OUTPUT_FILES = [
    SCRIPT_CANDIDATES_FILE,
    SELECTED_SCRIPT_CANDIDATE_FILE,
    FINAL_SCRIPT_FILE,
    FINAL_SCRIPT_STATE_FILE,
]


def _write_text(path: Path, payload: str) -> None:
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(payload)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def _write_json(path: Path, payload: object) -> None:
    _write_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def write_script_candidates(project_dir: Path, candidates: list[ScriptCandidate]) -> None:
    _write_json(project_dir / SCRIPT_CANDIDATES_FILE, [item.model_dump() for item in candidates])


def read_script_candidates(project_dir: Path) -> list[ScriptCandidate]:
    path = project_dir / SCRIPT_CANDIDATES_FILE
    if not path.exists():
        return []
    return [
        ScriptCandidate.model_validate(item)
        for item in json.loads(path.read_text(encoding="utf-8"))
    ]


def write_selected_script_candidate(project_dir: Path, candidate: ScriptCandidate) -> None:
    _write_json(project_dir / SELECTED_SCRIPT_CANDIDATE_FILE, candidate.model_dump())


def read_selected_script_candidate(project_dir: Path) -> ScriptCandidate | None:
    path = project_dir / SELECTED_SCRIPT_CANDIDATE_FILE
    if not path.exists():
        return None
    return ScriptCandidate.model_validate_json(path.read_text(encoding="utf-8"))


def _history_dir(project_dir: Path) -> Path:
    return project_dir / FINAL_SCRIPT_HISTORY_DIR


def list_final_script_history(project_dir: Path) -> list[Path]:
    d = _history_dir(project_dir)
    if not d.exists():
        return []
    return sorted(d.glob("*.json"))


def _backup_current_final_script(project_dir: Path, new_script: str) -> None:
    current = project_dir / FINAL_SCRIPT_STATE_FILE
    if not current.exists():
        return
    try:
        old = json.loads(current.read_text(encoding="utf-8"))
    except Exception:
        return
    if str(old.get("final_script", "")).strip() == new_script.strip():
        return  # 내용이 같으면 보관하지 않음
    import time

    d = _history_dir(project_dir)
    d.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
    _write_json(d / f"{stamp}.json", old)
    for extra in list_final_script_history(project_dir)[:-FINAL_SCRIPT_HISTORY_LIMIT]:
        try:
            extra.unlink()
        except Exception:
            pass


def restore_previous_final_script(project_dir: Path) -> FinalScriptState:
    """가장 최근에 보관된 대본으로 되돌립니다 (보관본은 사용 후 삭제)."""
    history = list_final_script_history(project_dir)
    if not history:
        raise ValueError("되돌릴 이전 대본이 없습니다.")
    latest = history[-1]
    state = FinalScriptState.model_validate_json(latest.read_text(encoding="utf-8"))
    write_final_script_state(project_dir, state, keep_history=False)
    latest.unlink()
    return state


def write_final_script_state(project_dir: Path, state: FinalScriptState, keep_history: bool = True) -> None:
    if keep_history:
        _backup_current_final_script(project_dir, state.final_script)
    script = state.final_script.strip() + "\n"
    # The JSON state is canonical for app reads; the markdown file is a user-facing export.
    # Write the export first and the canonical state last so interrupted writes do not expose
    # a new final script through the app without its validation metadata.
    payloads = [
        (project_dir / FINAL_SCRIPT_FILE, script),
        (
            project_dir / FINAL_SCRIPT_STATE_FILE,
            json.dumps(state.model_dump(), ensure_ascii=False, indent=2),
        ),
    ]
    temp_paths: list[tuple[Path, Path]] = []
    try:
        for target_path, payload in payloads:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=project_dir,
                prefix=f".{target_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(payload)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            temp_paths.append((temp_path, target_path))
        for temp_path, target_path in temp_paths:
            os.replace(temp_path, target_path)
    finally:
        for temp_path, _ in temp_paths:
            if temp_path.exists():
                temp_path.unlink()


def read_final_script_state(project_dir: Path) -> FinalScriptState | None:
    path = project_dir / FINAL_SCRIPT_STATE_FILE
    if not path.exists():
        return None
    return FinalScriptState.model_validate_json(path.read_text(encoding="utf-8"))


def read_script_state(project_dir: Path) -> ScriptsState:
    final_state = read_final_script_state(project_dir)
    return ScriptsState(
        candidates=read_script_candidates(project_dir),
        selected_candidate=read_selected_script_candidate(project_dir),
        final_script=final_state.final_script if final_state else None,
        feedback=final_state.feedback if final_state else "",
        tts_validation=final_state.tts_validation if final_state else None,
        final_title=final_state.title if final_state else "",
        final_source=final_state.selected_candidate_id if final_state else "",
        history_count=len(list_final_script_history(project_dir)),
    )


def clear_script_outputs(project_dir: Path) -> None:
    for filename in SCRIPT_OUTPUT_FILES:
        path = project_dir / filename
        if path.exists():
            path.unlink()
