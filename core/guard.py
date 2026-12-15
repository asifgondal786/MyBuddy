"""Sensitive windows (Phase 13, rule 4): inhe padhna / screenshot / click / type sab mana hai.

Password managers, banking/payment pages, browser credential pages, UAC/credential prompts,
Windows Security — plus config `sensitive_windows` globs (title ya process par, case-insensitive).
"""
from __future__ import annotations

import fnmatch

DEFAULT_SENSITIVE: tuple[str, ...] = (
    "*keepass*", "*1password*", "*bitwarden*", "*lastpass*", "*dashlane*", "*enpass*",
    "*nordpass*", "*proton pass*", "*password manager*", "*password*", "*passwords*",
    "*user account control*", "*windows security*", "*credential*", "*consent.exe*",
    "*logonui*", "*bank*", "*paypal*", "*checkout*", "*sign in*", "*login*",
    "*2fa*", "*authenticator*",
)


def _extra() -> tuple[str, ...]:
    try:
        from core.config import cfg

        raw = cfg.get("sensitive_windows") or []
    except Exception:
        return ()
    if isinstance(raw, str):
        raw = [raw]
    return tuple(str(x).strip().lower() for x in raw if str(x).strip())


def patterns() -> tuple[str, ...]:
    return DEFAULT_SENSITIVE + _extra()


def sensitive_reason(title: str = "", process: str = "") -> str:
    """Match karne wala glob wapas (khali = sensitive nahi)."""
    t = (title or "").lower()
    p = (process or "").lower()
    for pat in patterns():
        if fnmatch.fnmatch(t, pat) or fnmatch.fnmatch(p, pat):
            return pat
    return ""


def is_sensitive(title: str = "", process: str = "") -> bool:
    return bool(sensitive_reason(title, process))


def check_window(hwnd: int | None = None, title: str = "", process: str = "") -> str:
    """hwnd se title/process le kar check karo (title/process diye hon to wahi)."""
    if hwnd and not title and not process:
        try:
            from core import win32

            w = win32.describe_window(hwnd)
            if w:
                title, process = w.title, w.process
        except Exception:
            pass
    return sensitive_reason(title, process)
