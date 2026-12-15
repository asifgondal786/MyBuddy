"""Ek hi jagah secrets chhupana (Phase 13, rule 6).

Jo bhi text bahar jaye ya store ho — logs, audit, panel, OCR, index snippet,
clipboard bridge, error messages — pehle yahan se guzarta hai.

Secret ki VALUE kabhi wapas nahi hoti: sirf `[REDACTED:<kind>]` ya key ka naam.
`find_secrets()` sirf kind + line batata hai (value nahi) — repo scan isi ko use karta hai.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

MASK = "[REDACTED]"

# (kind, regex, replacement) — tarteeb ahem hai: private key pehle, phir tokens.
_TOKENS: list[tuple[str, re.Pattern]] = [
    ("private_key", re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----")),
    ("anthropic", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{8,}")),
    ("openai", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{16,}")),
    ("github", re.compile(
        r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("aws", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("google", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}")),
    ("stripe", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}")),
    ("bearer", re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]{12,}")),
    ("url_creds", re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://[^/\s:@]+):([^/\s@]+)@")),
    ("kv", re.compile(
        r"""(?im)\b([A-Za-z0-9_.\-]*(?:token|secret|password|passwd|api[_-]?key|apikey"""
        r"""|access[_-]?key|private[_-]?key|auth)[A-Za-z0-9_.\-]*)(\s*[:=]\s*)(["']?)"""
        r"""([^\s"',;]{6,})\3""")),
]

_HARMLESS = re.compile(r"(?i)^(true|false|null|none|yes|no|\d+(\.\d+)?|\[\]|\{\}|\$\{.*\})$")
# Code/expression jaisi value secret nahi hoti (jaise `tokens = tokenize(rest)`).
_CODEY = re.compile(r"[()\[\]]|^(?:self|os|cfg|sys)\.")

_SENSITIVE_SUB = (
    "apikey", "secret", "password", "passwd", "passphrase", "credential",
    "privatekey", "accesskey", "authtoken", "bearer", "cookie", "sessionid",
    "connectionstring", "authorization",
)
_BENIGN = {
    "maxtokens", "numtokens", "tokencount", "totaltokens", "prompttokens",
    "completiontokens", "tokenlimit", "tokenbudget", "author", "authors",
    "authority", "authored",
}


@dataclass(frozen=True)
class SecretHit:
    """Kahan secret mila — value NAHI (woh kabhi bahar nahi jati)."""

    kind: str
    line: int
    col: int


def _extra() -> tuple[re.Pattern, ...]:
    """config `redact_extra_patterns` se extra regex (optional)."""
    try:
        from core.config import cfg

        raw = cfg.get("redact_extra_patterns") or []
    except Exception:
        return ()
    return _compile_extra(tuple(str(x) for x in raw if str(x).strip()))


@lru_cache(maxsize=8)
def _compile_extra(patterns: tuple[str, ...]) -> tuple[re.Pattern, ...]:
    out = []
    for p in patterns:
        try:
            out.append(re.compile(p))
        except re.error:
            continue  # ghalat regex chupchap ignore
    return tuple(out)


def _all_patterns() -> list[tuple[str, re.Pattern]]:
    return list(_TOKENS) + [("extra", p) for p in _extra()]


def is_sensitive_key(name: str) -> bool:
    """Key ka naam secret jaisa hai? (value ko mask karna chahiye)"""
    if not name:
        return False
    raw = str(name)
    flat = re.sub(r"[^a-z0-9]", "", raw.lower())
    if flat in _BENIGN:
        return False
    if any(s in flat for s in _SENSITIVE_SUB):
        return True
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw).lower()
    parts = [p for p in re.split(r"[^a-z0-9]+", spaced) if p]
    return any(p in ("token", "auth", "pwd", "jwt") for p in parts)


def _replace(m: re.Match, kind: str) -> str:
    text = m.group(0)
    if kind == "url_creds":
        return f"{m.group(1)}:{MASK}@"
    if kind == "bearer":
        return f"{m.group(1)} {MASK}"
    if kind == "kv":
        value = m.group(4)
        if not is_sensitive_key(m.group(1)) or _HARMLESS.match(value) or _CODEY.search(value):
            return text
        if value.startswith(MASK):
            return text
        q = m.group(3)
        return f"{m.group(1)}{m.group(2)}{q}{MASK}{q}"
    return f"[REDACTED:{kind}]"


def redact(text: str) -> str:
    """Text ke andar ke saare secrets mask kar do. Non-str waisa hi wapas."""
    if not isinstance(text, str) or not text:
        return text
    out = text
    for kind, pat in _all_patterns():
        out = pat.sub(lambda m, k=kind: _replace(m, k), out)
    return out


def find_secrets(text: str) -> list[SecretHit]:
    """Konsi line par kaunsa secret jaisa pattern hai (value ke bagair)."""
    if not isinstance(text, str) or not text:
        return []
    hits: list[SecretHit] = []
    for kind, pat in _all_patterns():
        for m in pat.finditer(text):
            if kind == "kv":
                value = m.group(4)
                if not is_sensitive_key(m.group(1)) or _HARMLESS.match(value) or _CODEY.search(value):
                    continue
            start = m.start()
            line = text.count("\n", 0, start) + 1
            col = start - (text.rfind("\n", 0, start) + 1) + 1
            hits.append(SecretHit(kind, line, col))
    hits.sort(key=lambda h: (h.line, h.col))
    return hits


def has_secret(text: str) -> bool:
    return bool(find_secrets(text))


def redact_obj(value: Any, key: str = "") -> Any:
    """dict/list ko recursively redact karo; secret-naam wali key ki value mask."""
    if key and is_sensitive_key(key):
        if value in (None, "", [], {}):
            return value
        return f"{MASK}:key"
    if isinstance(value, dict):
        return {k: redact_obj(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_obj(v) for v in value]
    if isinstance(value, str):
        return redact(value)
    return value
