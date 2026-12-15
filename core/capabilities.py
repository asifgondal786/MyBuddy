"""Capability layers (Phase 13): uia > ocr > keyboard — ek hi jagah se.

Baaki saare steps (13.2 screen, 13.3 approvals, 13.6 fix loop) yahin se poochte hain
"abhi kaunsi layer hai?". Cache memory/capabilities.json mein rehta hai; `--probe`
ise taaza karta hai. `capability_override` (config) sirf testing ke liye hai.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from core.config import ROOT, cfg

LAYERS = ("uia", "ocr", "keyboard")
_RANK = {"none": 0, "keyboard": 1, "ocr": 2, "uia": 3}
_FILE = ROOT / "memory" / "capabilities.json"

_cache: dict | None = None


def _path(path: str | Path | None = None) -> Path:
    return Path(path) if path else _FILE


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def override() -> str:
    """Config se zabardasti layer (sirf testing) — warna khali."""
    raw = str(cfg.get("capability_override") or "").strip().lower()
    return raw if raw in LAYERS else ""


def reset_cache() -> None:
    global _cache
    _cache = None


def remember(report, path: str | Path | None = None) -> dict:
    """Probe ke Report se cache + file bhar do (probe dobara chalaye bagair)."""
    global _cache
    info = {
        "layer": getattr(report, "chosen", "none") or "none",
        "layers": list(getattr(report, "layers", []) or []),
        "checked": _now(),
    }
    _cache = info
    _write(info, path)
    return info


def detect(quick: bool = True, path: str | Path | None = None) -> dict:
    """Abhi probe chala kar layer nikalo (cache + file dono update)."""
    from core.probe import run_probe

    return remember(run_probe(quick=quick), path)


def refresh(quick: bool = True, path: str | Path | None = None) -> dict:
    """`--probe` ke baad: probe dobara chalaye bagair layer yaad kar lo."""
    return detect(quick=quick, path=path)


def load(path: str | Path | None = None) -> dict | None:
    try:
        data = json.loads(_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("layer") not in (*LAYERS, "none"):
        return None
    return data


def _write(info: dict, path: str | Path | None = None) -> None:
    try:
        p = _path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass  # file na bane to bhi layer memory mein hai


def info(path: str | Path | None = None) -> dict:
    """{"layer", "layers", "checked", "detected"?, "override"} — cache se ya detect."""
    global _cache
    if _cache is None:
        _cache = load(path)
    if _cache is None:
        _cache = detect()
    out = dict(_cache)
    ov = override()
    out["override"] = ov
    if ov:
        out["detected"] = out.get("layer", "none")
        out["layer"] = ov
    return out


def current_layer(path: str | Path | None = None) -> str:
    return str(info(path).get("layer") or "none")


def at_least(needed: str, layer: str | None = None) -> bool:
    """Kya current layer `needed` jitni achi hai? (uia > ocr > keyboard)"""
    have = layer if layer is not None else current_layer()
    return _RANK.get(have, 0) >= _RANK.get(needed, 0)


def explain(layer: str | None = None) -> str:
    """Roman Urdu mein ek line — UI/log ke liye."""
    have = layer if layer is not None else current_layer()
    return {
        "uia": "UIA layer: app ka tree padh sakta hoon (screen text + button naam).",
        "ocr": "OCR layer: screen ka text padh sakta hoon, button box se click.",
        "keyboard": "Sirf keyboard layer: screen padh nahi sakta — approval khud nahi karunga.",
        "none": "Koi layer nahi mili — sirf typing chalegi.",
    }.get(have, f"Layer: {have}")
