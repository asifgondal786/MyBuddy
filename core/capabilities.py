"""Capability layers (Phase 13): uia > ocr > keyboard — ek hi jagah se.

Baaki saare steps (13.2 screen, 13.3 approvals, 13.6 fix loop) yahin se poochte hain
"abhi kaunsi layer hai?". Cache memory/capabilities.json mein rehta hai; `--probe`
ise taaza karta hai. `capability_override` (config) sirf testing ke liye hai.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from core.config import ROOT, cfg

LAYERS = ("uia", "ocr", "keyboard")
_RANK = {"none": 0, "keyboard": 1, "ocr": 2, "uia": 3}
_FILE = ROOT / "memory" / "capabilities.json"
# OCR itna slow/bhaari ho to "on-demand only" (13.1b)
OCR_SLOW_SEC = 6.0
OCR_SLOW_MB = 400.0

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


def _ocr_slow(detail: str) -> bool:
    """'12 lines, 7.4s, RAM +450MB' -> slow/bhaari?"""
    m = re.search(r"([\d.]+)s", detail or "")
    sec = float(m.group(1)) if m else 0.0
    r = re.search(r"RAM \+(\d+)MB", detail or "")
    mb = float(r.group(1)) if r else 0.0
    return sec > OCR_SLOW_SEC or mb > OCR_SLOW_MB


def layer_status(report) -> dict[str, dict[str, str]]:
    """Har layer ka status: works | blocked | missing | on-demand | unknown + waja (13.1b)."""
    checks = list(getattr(report, "checks", []) or [])
    by = {(c.area, c.name): c for c in checks}
    out: dict[str, dict[str, str]] = {}

    pkg = by.get(("UIA", "uiautomation package"))
    tree = by.get(("UIA", "uia tree"))
    if pkg is not None and pkg.status == "missing":
        out["uia"] = {"status": "missing", "reason": pkg.detail or "pip install uiautomation"}
    elif tree is not None and tree.status == "ok":
        out["uia"] = {"status": "works", "reason": tree.detail}
    else:
        bad = next((c for c in checks if c.area == "UIA" and c.status in ("blocked", "missing", "warn", "skip")), None)
        status = bad.status if bad is not None and bad.status == "blocked" else "unknown"
        out["uia"] = {"status": status, "reason": (bad.detail if bad else "koi active window nahi / pata nahi")}

    opkg = by.get(("OCR", "rapidocr package"))
    run = by.get(("OCR", "ocr run"))
    if opkg is not None and opkg.status == "missing":
        out["ocr"] = {"status": "missing", "reason": opkg.detail or "pip install rapidocr-onnxruntime"}
    elif run is not None and run.status == "ok":
        slow = _ocr_slow(run.detail)
        out["ocr"] = {"status": "on-demand" if slow else "works", "reason": run.detail}
    elif run is not None and run.status == "blocked":
        out["ocr"] = {"status": "blocked", "reason": run.detail}
    else:
        out["ocr"] = {"status": "unknown", "reason": (run.detail if run else "packages ke bagair nahi chalta")}

    send = by.get(("input", "SendInput"))
    out["keyboard"] = {"status": "works" if send is not None and send.status == "ok" else "blocked",
                       "reason": (send.detail if send else "Windows only")}
    return out


def remember(report, path: str | Path | None = None) -> dict:
    """Probe ke Report se cache + file bhar do (probe dobara chalaye bagair)."""
    global _cache
    info = {
        "layer": getattr(report, "chosen", "none") or "none",
        "layers": list(getattr(report, "layers", []) or []),
        "status": layer_status(report),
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


def state(layer: str, path: str | Path | None = None) -> dict[str, str]:
    """Ek layer ka {"status", "reason"} — cache se (purani file mein status na ho to unknown)."""
    st = info(path).get("status")
    if isinstance(st, dict) and isinstance(st.get(layer), dict):
        return {"status": str(st[layer].get("status", "unknown")), "reason": str(st[layer].get("reason", ""))}
    return {"status": "unknown", "reason": "probe dobara chalao (--probe)"}


def blocked(layer: str, path: str | Path | None = None) -> bool:
    """Layer missing/blocked hai? (phir usay dobara try mat karo — 13.1b)"""
    return state(layer, path).get("status") in ("blocked", "missing")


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
