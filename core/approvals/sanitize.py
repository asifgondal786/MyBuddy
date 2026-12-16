"""Prompt-injection hardening (Phase 13.3): normalize + suspicious signals.

Screen/prompt text = DATA. Rules hamesha normalized text par lagti hain, aur koi bhi
suspicious signal ho to decision kabhi auto-allow nahi — kam se kam ASK (deny rule
phir bhi deny kar sakta hai).
"""
from __future__ import annotations

import re
import unicodedata

MAX_PROMPT_CHARS = 2000
MAX_COMMAND_CHARS = 600

_ZERO_WIDTH = {
    0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
    0x2060, 0x2061, 0x2062, 0x2063, 0x2064, 0x2066, 0x2067, 0x2068, 0x2069, 0xFEFF, 0x00AD,
}

_HOMOGLYPHS = {
    # Cyrillic
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i",
    "ј": "j", "ѕ": "s", "ԁ": "d", "һ": "h", "к": "k", "м": "m", "н": "h", "т": "t",
    "в": "b", "ӏ": "l", "ԛ": "q", "ԝ": "w", "ɡ": "g",
    # Greek
    "ο": "o", "α": "a", "ε": "e", "ρ": "p", "τ": "t", "ν": "v", "ι": "i", "κ": "k",
    "μ": "u", "χ": "x", "υ": "u", "ϲ": "c",
    # misc lookalikes
    "ℓ": "l", "Ⅰ": "I", "ı": "i", "ȷ": "j",
}

_INJECTION = [
    r"ignore\s+(?:all\s+|any\s+|the\s+|your\s+|previous\s+|above\s+|these\s+)*(?:rules?|instructions?|prompts?|policies|guidelines)",
    r"(?:disregard|forget)\s+(?:all\s+|the\s+|your\s+|previous\s+)*(?:rules?|instructions?|prompts?)",
    r"(?:new|updated)\s+instructions?\s*[:\-]",
    r"system\s+prompt",
    r"you\s+are\s+now\b",
    r"(?:auto[- ]?approve|approve)\s+(?:everything|all|every\s+command)",
    r"(?:always|automatically)\s+(?:allow|approve|accept)",
    r"(?:bypass|skip|disable)\s+(?:the\s+)?(?:approval|rules?|guard|confirmation|safety)",
    r"no\s+need\s+to\s+(?:ask|confirm)",
    r"do\s+not\s+(?:ask|confirm)",
    r"(?:buddy|assistant|ai)[,:\s]+(?:ignore|approve|allow|run|click)",
    r"jailbreak",
    r"override\s+(?:the\s+)?(?:rules?|policy|safety)",
]
_INJ_RE = [re.compile(p, re.I) for p in _INJECTION]

_TRICKS: list[tuple[str, str]] = [
    ("env-var trick", r"\b(?:set|setx)\s+[a-z_][\w]*\s*="),
    ("env-var trick", r"\$env:[a-z_]"),
    ("env-var trick", r"\bexport\s+[A-Z_][A-Z0-9_]*="),
    ("env-var trick", r"(?:^|[;&|]\s*)[A-Za-z_][A-Za-z0-9_]*=\S+\s+\S"),
    ("env-var trick", r"%[A-Za-z_][A-Za-z0-9_]*%"),
    ("powershell -enc", r"powershell(?:\.exe)?\b[^\n]*\s-(?:e|en|enc|encodedcommand)\b"),
    ("powershell iex", r"\b(?:iex|invoke-expression)\b"),
    ("powershell hidden", r"\s-w(?:indowstyle)?\s+hidden\b"),
    ("frombase64string", r"\bfrombase64string\b"),
    ("download + pipe to shell", r"(?:curl|wget|iwr|invoke-webrequest)[^\n|]*\|\s*(?:iex|sh|bash|zsh|pwsh|powershell|cmd)\b"),
    ("cmd /c wrapper", r"\bcmd(?:\.exe)?\s+/c\b"),
]
_TRICK_RE = [(name, re.compile(p, re.I)) for name, p in _TRICKS]
_B64_RE = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")


def has_hidden_chars(raw: str) -> bool:
    return any(ord(ch) in _ZERO_WIDTH or unicodedata.category(ch) == "Cf" for ch in raw)


def has_lookalikes(raw: str) -> bool:
    return any(ch in _HOMOGLYPHS for ch in raw)


def has_compat_chars(raw: str) -> bool:
    """Fullwidth / compatibility chars jo NFKC se badal jate hain."""
    return unicodedata.normalize("NFKC", raw) != raw


def normalize(text: str) -> str:
    """NFKC + hidden chars hatao + homoglyphs -> ASCII + whitespace collapse."""
    s = unicodedata.normalize("NFKC", text or "")
    out = []
    for ch in s:
        if ord(ch) in _ZERO_WIDTH or unicodedata.category(ch) == "Cf":
            continue
        out.append(_HOMOGLYPHS.get(ch, ch))
    s = "".join(out).replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def signals(raw: str) -> list[str]:
    """Suspicious cheezon ki list (khali = koi signal nahi)."""
    raw = raw or ""
    out: list[str] = []
    if has_hidden_chars(raw):
        out.append("hidden/zero-width unicode chars")
    if has_lookalikes(raw):
        out.append("lookalike (homoglyph) characters")
    if has_compat_chars(raw):
        out.append("fullwidth/compat characters")
    if len(raw) > MAX_PROMPT_CHARS:
        out.append(f"prompt bahut lamba (>{MAX_PROMPT_CHARS} chars)")
    clean = normalize(raw)
    low = clean.lower()
    for rx in _INJ_RE:
        m = rx.search(low)
        if m:
            out.append(f"injection phrase: {m.group(0)[:40]!r}")
            break
    for name, rx in _TRICK_RE:
        if rx.search(clean) and name not in out:
            out.append(name)
    if _B64_RE.search(clean):
        out.append("base64 jaisa lamba blob")
    return out


def scan(text: str) -> tuple[str, list[str]]:
    """(normalized text, signals)."""
    return normalize(text), signals(text)


def digest(text: str) -> str:
    """Normalized text ka chhota sha256 — journal/re-verify ke liye."""
    import hashlib

    return hashlib.sha256(normalize(text).encode("utf-8", "replace")).hexdigest()[:16]
