"""Approval prompt ka source (Phase 13.3): copilot | cline | claude-code | unknown.

VS Code ke andar Copilot, Cline aur Claude Code teeno chal sakte hain — title/process se
jitna pakda ja sake utna; baqi `unknown` (rules `source` se filter kar sakte hain; T5).
"""
from __future__ import annotations

SOURCES = ("copilot", "cline", "claude-code", "unknown")


def _from_app_profile(title: str, process: str) -> str:
    """Window kis app profile ki hai (Phase 14.1) — profile ka naam/id/source_hint se source."""
    try:
        from core import apps

        prof = apps.app_for_window(title or "", process or "")
    except Exception:
        return ""
    if prof is None:
        return ""
    hint = f"{prof.id} {prof.name} {prof.source_hint}".lower()
    if "claude" in hint:
        return "claude-code"
    if "cline" in hint:
        return "cline"
    if "copilot" in hint:
        return "copilot"
    return ""


def detect_source(title: str = "", process: str = "") -> str:
    t = (title or "").lower()
    p = (process or "").lower()
    if "claude" in t or "claude" in p:
        return "claude-code"
    if "cline" in t or "cline" in p:
        return "cline"
    if "copilot" in t or "copilot" in p:
        return "copilot"
    return _from_app_profile(title, process) or "unknown"


def normalize_sources(raw) -> tuple[str, ...]:
    """Config/rule se source list -> tuple (khali = any). Galat naam par ValueError."""
    if raw in (None, "", "any", "*"):
        return ()
    items = raw if isinstance(raw, (list, tuple)) else str(raw).split(",")
    out = []
    for it in items:
        s = str(it).strip().lower()
        if not s or s == "any":
            continue
        if s not in SOURCES:
            raise ValueError(f"source '{s}' nahi jaanta (allowed: {', '.join(SOURCES)})")
        out.append(s)
    return tuple(dict.fromkeys(out))
