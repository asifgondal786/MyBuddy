"""deny_read: secrets wali files tools se nahi padhi jaati (Phase 13, rule 6).

`read_file` aur `search_in_files` pehle yahan poochte hain. Jo glob match kare,
woh file na padhi jaati hai na search hoti hai — content bahar kabhi nahi jata.

Exception: VS Code `settings.json` sirf `tools/vscode.py` padhta hai (apna
redacted reader use karta hai) — wahan se value mask ho kar hi bahar aati hai.
"""
from __future__ import annotations

import fnmatch
from pathlib import Path

# Basic defaults (user ne maange hue) + settings.json (sirf vscode tool ke liye).
DEFAULT_DENY_READ: tuple[str, ...] = (
    ".env*",
    "*.pem",
    "*.key",
    "id_rsa*",
    ".ssh/**",
    ".aws/**",
    "*secret*",
    "*password*",
    "*credentials*",
    "settings.json",
)


def _extra() -> tuple[str, ...]:
    """config `deny_read` se extra globs (optional, defaults ke upar)."""
    try:
        from core.config import cfg

        raw = cfg.get("deny_read") or []
    except Exception:
        return ()
    if isinstance(raw, str):
        raw = [raw]
    return tuple(str(x).strip() for x in raw if str(x).strip())


def globs() -> tuple[str, ...]:
    return DEFAULT_DENY_READ + _extra()


def _norm(p: str | Path) -> str:
    return str(p).replace("\\", "/").lower()


def _match_one(parts: list[str], pat: str) -> bool:
    pat = _norm(pat).strip("/")
    if not pat or not parts:
        return False
    if "/" not in pat:
        return fnmatch.fnmatchcase(parts[-1], pat)
    # Path-glob (jaise `.ssh/**`): kisi bhi segment se shuru ho kar poora tail match ho.
    for i in range(len(parts)):
        if fnmatch.fnmatchcase("/".join(parts[i:]), pat):
            return True
    return False


def denied_by(path: str | Path) -> str:
    """Path ko block karne wala glob wapas karta hai (khali string = allowed)."""
    parts = [x for x in _norm(path).split("/") if x]
    for pat in globs():
        if _match_one(parts, pat):
            return pat
    return ""


def is_denied(path: str | Path) -> bool:
    return bool(denied_by(path))


def reason(path: str | Path) -> str:
    """User-facing waja (glob ke saath, content ke bagair)."""
    hit = denied_by(path)
    if not hit:
        return ""
    return f"deny_read ({hit}): secrets wali file — padhne/search karne se block hai"
