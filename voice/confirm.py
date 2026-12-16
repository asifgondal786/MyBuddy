"""Spoken confirmation (Phase 14.2): "haan" / "nahi" — timeout = DENY, sensitive window = DENY.

Dangerous/confirm-wala action voice se aaye to bol kar poocho. Sirf saaf "haan" hi yes hai;
kuch aur, khamoshi, ya mic error = mana. Sensitive window (core/guard.py) par kabhi nahi poochte.
"""
from __future__ import annotations

import time
from typing import Callable

from voice.local_ear import split_heard

YES_WORDS = {"haan", "han", "ha", "haa", "haanji", "yes", "yeah", "yep", "yup", "bilkul",
             "theek", "theek hai", "karo", "kar do", "ok", "okay", "sure", "ji", "ji haan", "allow"}
NO_WORDS = {"nahi", "nahin", "na", "no", "nope", "cancel", "ruko", "ruk", "mat", "mat karo",
            "rehne do", "chhodo", "chodo", "band", "stop", "deny", "mana"}


def parse_yes_no(text: str) -> str:
    """'yes' | 'no' | '' — sirf saaf jawab; baqi sab empty (deny ki taraf)."""
    low = " ".join("".join(ch if ch.isalnum() or ch.isspace() else " " for ch in (text or "").lower()).split())
    if not low:
        return ""
    if low in YES_WORDS:
        return "yes"
    if low in NO_WORDS:
        return "no"
    words = low.split()
    if len(words) <= 3:
        if words[0] in ("haan", "han", "yes", "yeah", "haa") and not any(w in NO_WORDS for w in words):
            return "yes"
        if words[0] in ("nahi", "nahin", "no", "na", "mat", "cancel", "band", "chup", "ruko", "ruk",
                        "chhodo", "chodo", "stop", "rehne", "deny", "mana"):
            return "no"
    return ""


def confirm_by_voice(ask_fn: Callable[[str], None], listen_fn: Callable[[float], str],
                     timeout: float = 8.0, clock: Callable[[], float] = time.monotonic) -> tuple[bool, str]:
    """(allowed, reason). Timeout/mic error/ghalat jawab = (False, ...). Kabhi default allow nahi."""
    deadline = clock() + max(1.0, float(timeout))
    try:
        ask_fn("Haan ya nahi?")
    except Exception:
        return False, "bol nahi saka — deny"
    while clock() < deadline:
        left = max(0.5, deadline - clock())
        try:
            payload = listen_fn(left)
        except Exception as e:
            return False, f"mic error ({type(e).__name__}) — deny"
        if not payload:
            continue
        if payload == "TIMEOUT":
            continue
        if payload.startswith("ERR"):
            return False, f"mic error — deny"
        conf, text = split_heard(payload) if payload.startswith("HEARD ") else (-1.0, payload)
        verdict = parse_yes_no(text)
        if verdict == "yes":
            return True, f"haan (\"{text[:30]}\")"
        if verdict == "no":
            return False, f"nahi (\"{text[:30]}\")"
        try:
            ask_fn("Haan ya nahi?")
        except Exception:
            return False, "bol nahi saka — deny"
    return False, "timeout — deny"


def foreground_sensitive() -> str:
    """Abhi foreground window sensitive hai? Match hua pattern ya '' (DI-friendly)."""
    try:
        from core import guard, win32

        hwnd = win32.foreground_window()
        if not hwnd:
            return ""
        w = win32.describe_window(hwnd)
        if w is None:
            return ""
        return guard.sensitive_reason(w.title, w.process)
    except Exception:
        return ""


def spoken_confirm_allowed(title: str = "", process: str = "") -> tuple[bool, str]:
    """Sensitive window par bol kar confirm karna mana hai (chup rehna = deny)."""
    from core import guard

    why = guard.sensitive_reason(title, process) if (title or process) else foreground_sensitive()
    if why:
        return False, f"sensitive window ({why}) — spoken confirm skip, deny"
    return True, ""
