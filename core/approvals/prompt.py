"""Approval prompt reader (Phase 13.3): window ka prompt text + buttons + source.

UIA layer: tree ke Text/Document/Edit controls = prompt text, Button controls = buttons.
OCR layer: window rect par OCR (slow, on-demand). Keyboard layer: kuch padha nahi ja sakta
-> readable=False (guard sirf notify karega, click kabhi nahi).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.approvals.sanitize import digest  # noqa: F401  (re-export)
from core.approvals.sources import detect_source

MAX_TEXT = 4000
_BUTTON_TYPES = ("ButtonControl", "SplitButtonControl", "MenuItemControl")
_TEXT_TYPES = ("TextControl", "DocumentControl", "EditControl")


@dataclass
class Prompt:
    text: str = ""
    layer: str = "keyboard"
    source: str = "unknown"
    window: str = ""
    process: str = ""
    hwnd: int = 0
    buttons: list[str] = field(default_factory=list)
    readable: bool = False
    reason: str = ""


def _ocr_ok() -> bool:
    try:
        from core import capabilities

        return not capabilities.blocked("ocr")
    except Exception:
        return False


def _read_ocr(p: Prompt) -> Prompt:
    from core import ocr, win32

    rect = win32.window_rect(p.hwnd)
    if not rect:
        p.reason = "window ka rect nahi mila"
        return p
    try:
        lines = ocr.read_bbox(rect)
    except Exception as e:
        p.reason = f"OCR fail: {type(e).__name__}: {e}"
        return p
    p.layer = "ocr"
    p.text = ocr.lines_text(lines, MAX_TEXT)
    p.buttons = []
    if p.text.strip():
        p.readable = True
        p.reason = ""
    else:
        p.reason = "OCR mein koi text nahi mila"
    return p


def read_prompt(win, layer: str | None = None) -> Prompt:
    """Window se prompt text padho. Sensitive / keyboard layer / fail -> readable=False."""
    from core import capabilities, guard, uia

    hwnd = int(getattr(win, "hwnd", 0) or 0)
    title = str(getattr(win, "title", "") or "")
    process = str(getattr(win, "process", "") or "")
    p = Prompt(window=title, process=process, hwnd=hwnd, source=detect_source(title, process))
    why = guard.sensitive_reason(title, process)
    if why:
        p.reason = f"sensitive window ({why}) — padhna mana"
        return p
    layer = layer or capabilities.current_layer()
    p.layer = layer
    if layer not in ("uia", "ocr"):
        p.reason = "keyboard layer — screen padh nahi sakta (sirf notify)"
        return p
    if layer == "ocr":
        return _read_ocr(p)
    try:
        ctls = uia.list_controls(hwnd)
    except uia.UiaError as e:
        if not _ocr_ok():
            p.reason = f"UIA fail: {e}"
            return p
        return _read_ocr(p)
    texts = [c.name for c in ctls if c.ctype in _TEXT_TYPES]
    p.buttons = [c.name for c in ctls if c.ctype in _BUTTON_TYPES]
    p.text = "\n".join(texts)[:MAX_TEXT]
    if p.text.strip():
        p.readable = True
        p.reason = ""
        return p
    if _ocr_ok():
        return _read_ocr(p)
    p.reason = "UIA tree mein koi text nahi mila"
    return p
