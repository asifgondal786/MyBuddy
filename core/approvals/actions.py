"""Approval action (Phase 13.3): rule ke mutabiq Allow/Deny button **naam se** dabao.

Kabhi blind Enter nahi. Sirf foreground, non-sensitive, non-elevated window; click se pehle
prompt dobara padh kar hash match hota hai. Keyboard layer ho to click nahi.
"""
from __future__ import annotations

import os

IS_WIN = os.name == "nt"
_NEAR = 48


def _near(a, b) -> bool:
    return abs(a[0] - b[0]) <= _NEAR and abs(a[1] - b[1]) <= _NEAR


def _mouse_click(x: int, y: int):
    from core import winput

    return winput.click(x, y)


def _center(rect) -> tuple[int, int]:
    left, top, right, bottom = rect
    return ((left + right) // 2, (top + bottom) // 2)


def _uia_click(hwnd: int, action: str):
    from core import uia

    ctls, err = uia.safe_list_controls(hwnd)
    if err:
        return False, "", f"UIA fail: {err}"
    hits = uia.find_button(hwnd, kind=action, controls=ctls)
    if not hits:
        return False, "", f"{action} button nahi mila — click nahi"
    if len(hits) > 1:
        syn = {uia.norm(s) for s in uia.synonyms(action)}
        exact = [h for h in hits if uia.norm(h.name) in syn]
        if len(exact) != 1:
            return False, "", f"ambiguous: {len(hits)} button match — click nahi"
        hits = exact
    ctl = hits[0]
    if not ctl.enabled:
        return False, "", f"button {ctl.name!r} disabled hai — click nahi"
    ok, method = uia.invoke(ctl)
    if ok:
        return True, method, f"button {ctl.name!r}"
    if ctl.rect and ctl.rect != (0, 0, 0, 0):
        x, y = _center(ctl.rect)
        cok, cerr = _mouse_click(x, y)
        if cok:
            return True, "mouse", f"button {ctl.name!r} @ {x},{y}"
        return False, "", f"click fail: {cerr}"
    return False, "", f"invoke fail ({method}) aur box nahi mila"


def _ocr_click(hwnd: int, action: str):
    from core import ocr, uia, win32

    rect = win32.window_rect(hwnd)
    if not rect:
        return False, "", "window rect nahi mila"
    try:
        lines = ocr.read_bbox(rect)
    except Exception as e:
        return False, "", f"OCR fail: {e}"
    syn = [uia.norm(s) for s in uia.synonyms(action)]
    hits = [ln for ln in lines if uia.norm(ln.text) in syn]
    if not hits:
        return False, "", f"{action} button nahi mila — click nahi"
    if len(hits) > 1:
        return False, "", f"ambiguous: {len(hits)} OCR button match — click nahi"
    hit = hits[0]
    try:
        again_lines = ocr.read_bbox(rect)
    except Exception as e:
        return False, "", f"OCR re-verify fail: {e}"
    again = [ln for ln in again_lines if uia.norm(ln.text) == uia.norm(hit.text) and _near(ln.center(), hit.center())]
    if not again:
        return False, "", "button gayab ho gaya (screen badal gaya) — click nahi"
    x, y = again[0].center()
    ok, err = _mouse_click(x, y)
    if not ok:
        return False, "", f"click fail: {err}"
    return True, "ocr-click", f"button {hit.text!r} @ {x},{y}"


def act(win, decision, prompt) -> tuple[bool, str, str]:
    """(clicked, method, detail). Sirf allow/deny par; ask par kabhi click nahi."""
    action = str(getattr(decision, "action", "") or "").lower()
    if action not in ("allow", "deny"):
        return False, "", f"decision '{action or '?'}' — click nahi"
    if not IS_WIN:
        return False, "", "click sirf Windows par"
    hwnd = int(getattr(win, "hwnd", 0) or 0)
    layer = str(getattr(prompt, "layer", "keyboard") or "keyboard")
    if layer not in ("uia", "ocr"):
        return False, "", "keyboard layer — click nahi (sirf notify)"
    from core import guard, win32, winput
    from core.approvals import prompt as prompt_mod

    w = win32.describe_window(hwnd) or win
    title = str(getattr(w, "title", "") or "")
    process = str(getattr(w, "process", "") or "")
    why = guard.sensitive_reason(title, process)
    if why:
        return False, "", f"sensitive window ({why}) — click refuse"
    if hwnd != win32.foreground_window():
        return False, "", "window foreground mein nahi hai — click nahi"
    block = winput.target_block(hwnd)
    if block:
        return False, "", f"refuse: {block}"
    fresh = prompt_mod.read_prompt(win, layer)
    if not fresh.readable or prompt_mod.digest(fresh.text) != prompt_mod.digest(getattr(prompt, "text", "")):
        return False, "", "prompt badal gaya / ab nahi padha ja raha — click nahi"
    if layer == "uia":
        return _uia_click(hwnd, action)
    return _ocr_click(hwnd, action)
