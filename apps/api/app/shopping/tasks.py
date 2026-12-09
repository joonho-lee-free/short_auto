"""⏳ 쇼핑 쇼츠 백그라운드 작업 + 단계별 진행 상황 (화면에서 대본 생성처럼 단계가 보이게).

shopping.json → tasks[<이름>] = {
  status: running | done | error,
  steps: [{label, status: pending|running|done|error}],
  message, error, started_at, finished_at
}
"""

from __future__ import annotations

import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from app.shopping.campaigns import now_iso, update_state

_EXEC = ThreadPoolExecutor(max_workers=3, thread_name_prefix="shopping-task")
_ACTIVE: set[tuple[str, str]] = set()
_LOCK = threading.Lock()


def is_active(campaign_id: str, key: str) -> bool:
    with _LOCK:
        return (campaign_id, key) in _ACTIVE


class Progress:
    def __init__(self, path: Path, key: str, labels: list[str]):
        self.path = path
        self.key = key
        self.labels = list(labels)

    def _set(self, fn) -> None:
        def wrap(st: dict) -> None:
            t = st.setdefault("tasks", {}).setdefault(self.key, {})
            fn(t)

        update_state(self.path, wrap)

    def step(self, i: int, message: str = "") -> None:
        def fn(t: dict) -> None:
            for k, s in enumerate(t.get("steps", [])):
                if k < i and s["status"] != "error":
                    s["status"] = "done"
                elif k == i:
                    s["status"] = "running"
            t["message"] = message

        self._set(fn)

    def message(self, message: str) -> None:
        self._set(lambda t: t.__setitem__("message", message))

    def add_step(self, label: str) -> int:
        idx = {"v": 0}

        def fn(t: dict) -> None:
            t.setdefault("steps", []).append({"label": label, "status": "pending"})
            idx["v"] = len(t["steps"]) - 1

        self._set(fn)
        return idx["v"]


def start_task(path: Path, key: str, labels: list[str], fn: Callable[[Progress], str | None]) -> bool:
    """이미 같은 작업이 돌고 있으면 False."""
    cid = path.name
    with _LOCK:
        if (cid, key) in _ACTIVE:
            return False
        _ACTIVE.add((cid, key))

    def init(st: dict) -> None:
        st.setdefault("tasks", {})[key] = {
            "status": "running",
            "steps": [{"label": lb, "status": "pending"} for lb in labels],
            "message": "",
            "error": "",
            "started_at": now_iso(),
            "finished_at": "",
        }

    update_state(path, init)
    prog = Progress(path, key, labels)

    def run() -> None:
        try:
            msg = fn(prog) or ""

            def done(st: dict) -> None:
                t = st["tasks"][key]
                for s in t["steps"]:
                    if s["status"] in ("pending", "running"):
                        s["status"] = "done"
                t.update({"status": "done", "message": msg, "finished_at": now_iso()})

            update_state(path, done)
        except Exception as exc:  # noqa: BLE001
            err = str(exc) or exc.__class__.__name__
            print(f"[shopping task {key}] {err}\n{traceback.format_exc()}")

            def failed(st: dict) -> None:
                t = st["tasks"][key]
                for s in t["steps"]:
                    if s["status"] == "running":
                        s["status"] = "error"
                t.update({"status": "error", "error": err[-600:], "finished_at": now_iso()})

            update_state(path, failed)
        finally:
            with _LOCK:
                _ACTIVE.discard((cid, key))

    _EXEC.submit(run)
    return True


def visible_tasks(state: dict, campaign_id: str) -> dict:
    """서버가 다시 시작돼 멈춘 작업은 '중단됨'으로 보여줌."""
    out = {}
    for key, t in (state.get("tasks") or {}).items():
        t = dict(t)
        if t.get("status") == "running" and not is_active(campaign_id, key):
            t["status"] = "error"
            t["error"] = "서버가 다시 시작돼서 중단됐어요. 다시 눌러 주세요."
        out[key] = t
    return out
