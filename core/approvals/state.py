"""Approval Guard ka pause/kill state — memory/approval_state.json (Phase 13.3)."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from core.config import ROOT, cfg

_LOCK = threading.Lock()


def state_path() -> Path:
    raw = str(cfg.get("approval_state_file") or "memory/approval_state.json")
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def load_state(path: str | Path | None = None) -> dict:
    p = Path(path) if path else state_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"paused": False, "reason": "", "since": "", "auto": False}
    if not isinstance(data, dict):
        return {"paused": False, "reason": "", "since": "", "auto": False}
    return {"paused": bool(data.get("paused")), "reason": str(data.get("reason", "")),
            "since": str(data.get("since", "")), "auto": bool(data.get("auto"))}


def save_state(data: dict, path: str | Path | None = None) -> dict:
    p = Path(path) if path else state_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass
    return data


def is_paused(path: str | Path | None = None) -> bool:
    with _LOCK:
        return bool(load_state(path).get("paused"))


def pause(reason: str = "", auto: bool = False, path: str | Path | None = None) -> dict:
    """Guard band karo (kill switch / rate limit / user)."""
    with _LOCK:
        cur = load_state(path)
        if cur.get("paused"):
            return cur
        return save_state({"paused": True, "reason": str(reason or "paused"), "since": _now(),
                           "auto": bool(auto)}, path)


def resume(path: str | Path | None = None) -> dict:
    with _LOCK:
        return save_state({"paused": False, "reason": "", "since": "", "auto": False}, path)
