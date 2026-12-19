"""Ek hi jagah secrets chhupana (Phase 13, rule 6).

Jo bhi text bahar jaye ya store ho — logs, audit, panel, OCR, index snippet,
clipboard bridge, error messages — pehle yahan se guzarta hai.

Secret ki VALUE kabhi wapas nahi hoti: sirf `[REDACTED:<kind>]` ya key ka naam.
`find_secrets()` sirf kind + line batata hai (value nahi) — repo scan isi ko use karta hai.
Config `known_placeholders` (jaise ollama, dummy, local, none, sk-xxx) wali values "placeholder"
kehlati hain: warning/confirm_secrets ki zaroorat nahi, magar redaction phir bhi chalti hai.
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
        r"""(?im)(?P<q1>["']?)\b(?P<key>[A-Za-z0-9_.\-]*(?:token|secret|password|passwd|api[_-]?key|apikey"""
        r"""|access[_-]?key|private[_-]?key|auth)[A-Za-z0-9_.\-]*)(?P=q1)(?P<sep>[ \t]*[:=][ \t]*)(?P<q2>["']?)"""
        r"""(?P<val>[^\s"',;]{6,})(?P=q2)""")),
]

_HARMLESS = re.compile(
    r"(?i)^(true|false|null|none|yes|no|\d+(\.\d+)?|\[\]|\{\}|\$\{.*\}"
    r"|return|continue|break|pass|raise|yield|await|import|from|def|class|else|elif|try|except"
    r"|finally|with|lambda|assert|del|global|nonlocal|while|for|if|not|and|or|in|is)$")
# Code/expression jaisi value secret nahi hoti (jaise `tokens = tokenize(rest)`).
_CODEY = re.compile(r"[()\[\]]|^(?:self|os|cfg|sys)\.")

# VS Code jaisi pair-shape: name = env var ka naam, value = uski value (dono string fields).
_PAIR = re.compile(
    r'("name"\s*:\s*")(?P<name>[^"\\]{1,120})("(?:\s*,\s*)?"value"\s*:\s*")(?P<val>[^"]*)(")')
_PAIR_REV = re.compile(
    r'("value"\s*:\s*")(?P<val>[^"]*)("(?:\s*,\s*)?"name"\s*:\s*")(?P<name>[^"\\]{1,120})(")')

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


DEFAULT_PLACEHOLDERS: tuple[str, ...] = ("ollama", "dummy", "local", "none", "sk-xxx")


@dataclass(frozen=True)
class SecretHit:
    """Kahan secret mila — value NAHI (woh kabhi bahar nahi jati). `name` = key/pair ka naam."""

    kind: str
    line: int
    col: int
    name: str = ""
    placeholder: bool = False


def known_placeholders() -> set[str]:
    """Config `known_placeholders` (lowercase, stripped) — in values par warning/confirm nahi."""
    try:
        from core.config import cfg

        raw = cfg.get("known_placeholders", DEFAULT_PLACEHOLDERS)
    except Exception:
        raw = DEFAULT_PLACEHOLDERS
    if raw is None:
        raw = DEFAULT_PLACEHOLDERS
    if isinstance(raw, str):
        raw = raw.split(",")
    out: set[str] = set()
    for item in raw:
        val = str(item).strip().strip("\"'").lower()
        if val:
            out.add(val)
    return out


def is_placeholder(value: str) -> bool:
    """Value `known_placeholders` mein barabar hai? (case-insensitive, quotes/space ignore)"""
    if not isinstance(value, str):
        return False
    val = value.strip().strip("\"'").lower()
    return bool(val) and val in known_placeholders()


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
        value = m.group("val")
        if not is_sensitive_key(m.group("key")) or _HARMLESS.match(value) or _CODEY.search(value):
            return text
        if value.startswith(MASK):
            return text
        q1, q2 = m.group("q1"), m.group("q2")
        return f"{q1}{m.group('key')}{q1}{m.group('sep')}{q2}{MASK}{q2}"
    return f"[REDACTED:{kind}]"


def _pairs(text: str) -> list[tuple[str, int, int]]:
    """(name, val_start, val_end) — {"name": ..., "value": ...} wali shapes."""
    out: list[tuple[str, int, int]] = []
    for m in _PAIR.finditer(text):
        out.append((m.group("name"), m.start("val"), m.end("val")))
    for m in _PAIR_REV.finditer(text):
        out.append((m.group("name"), m.start("val"), m.end("val")))
    return out


def _redact_pairs(text: str) -> str:
    """Pair ka `name` sensitive ho to uski `value` mask kar do (chahe value ka shape kuch bhi ho)."""

    def repl(m: re.Match) -> str:
        name = m.group("name")
        val = m.group("val")
        if not val or val.startswith(MASK) or not is_sensitive_key(name):
            return m.group(0)
        whole = m.group(0)
        vs = m.start("val") - m.start()
        ve = m.end("val") - m.start()
        return whole[:vs] + MASK + whole[ve:]

    return _PAIR_REV.sub(repl, _PAIR.sub(repl, text))


def redact(text: str) -> str:
    """Text ke andar ke saare secrets mask kar do. Non-str waisa hi wapas."""
    if not isinstance(text, str) or not text:
        return text
    out = text
    for kind, pat in _all_patterns():
        out = pat.sub(lambda m, k=kind: _replace(m, k), out)
    return _redact_pairs(out)


def _secret_value(kind: str, m: re.Match) -> str:
    """Hit ki asli value (sirf placeholder compare ke liye — kabhi bahar nahi jati)."""
    if kind == "kv":
        return m.group("val")
    if kind in ("bearer", "url_creds"):
        return m.group(2)
    return m.group(0)


def find_secrets(text: str, include_placeholders: bool = False) -> list[SecretHit]:
    """Konsi line par kaunsa secret jaisa pattern hai (value ke bagair, naam ke saath).

    Placeholder values (`known_placeholders`) default mein skip hoti hain; `include_placeholders=True`
    par woh `placeholder=True` ke saath aati hain (warning nahi, sirf report ke liye).
    """
    if not isinstance(text, str) or not text:
        return []
    hits: list[SecretHit] = []
    pairs = _pairs(text)

    def pair_for(pos: int) -> str:
        for pname, vs, ve in pairs:
            if vs <= pos < ve:
                return pname
        return ""

    for kind, pat in _all_patterns():
        for m in pat.finditer(text):
            if kind == "kv":
                value = m.group("val")
                if not is_sensitive_key(m.group("key")) or _HARMLESS.match(value) or _CODEY.search(value):
                    continue
            ph = is_placeholder(_secret_value(kind, m))
            if ph and not include_placeholders:
                continue
            start = m.start()
            line = text.count("\n", 0, start) + 1
            col = start - (text.rfind("\n", 0, start) + 1) + 1
            name = m.group("key") if kind == "kv" else pair_for(start)
            hits.append(SecretHit(kind, line, col, name, ph))

    # Sensitive naam wale pair jinki value kisi token pattern se match nahi hui.
    for pname, vs, ve in pairs:
        if not is_sensitive_key(pname) or text[vs:ve].startswith(MASK):
            continue
        if any(vs <= h_pos < ve for h_pos in _hit_offsets(text, hits)):
            continue
        ph = is_placeholder(text[vs:ve])
        if ph and not include_placeholders:
            continue
        line = text.count("\n", 0, vs) + 1
        col = vs - (text.rfind("\n", 0, vs) + 1) + 1
        hits.append(SecretHit("pair", line, col, pname, ph))

    hits.sort(key=lambda h: (h.line, h.col))
    return hits


def placeholder_names(text: str) -> list[str]:
    """Placeholder values ke sirf naam (value kabhi nahi)."""
    return sorted({h.name or h.kind for h in find_secrets(text, include_placeholders=True) if h.placeholder})


def _hit_offsets(text: str, hits: list[SecretHit]) -> list[int]:
    """Hit (line, col) ko wapas offset mein badlo — pair cover check ke liye."""
    lines = text.split("\n")
    starts = []
    acc = 0
    for ln in lines:
        starts.append(acc)
        acc += len(ln) + 1
    out = []
    for h in hits:
        if 1 <= h.line <= len(starts):
            out.append(starts[h.line - 1] + h.col - 1)
    return out


def has_secret(text: str) -> bool:
    return bool(find_secrets(text))


def _pair_dict(d: dict) -> str:
    """{"name": ..., "value": ...} shape ho to sensitive naam wale pair ka naam wapas."""
    nm = d.get("name")
    if isinstance(nm, str) and "value" in d and is_sensitive_key(nm):
        return nm
    return ""


def redact_obj(value: Any, key: str = "") -> Any:
    """dict/list ko recursively redact karo; secret-naam wali key ya sensitive pair ki value mask."""
    if key and is_sensitive_key(key):
        if value in (None, "", [], {}):
            return value
        return f"{MASK}:key"
    if isinstance(value, dict):
        out = {k: redact_obj(v, str(k)) for k, v in value.items()}
        if _pair_dict(value):
            v = value.get("value")
            if v not in (None, "", [], {}):
                out["value"] = f"{MASK}:key"
        return out
    if isinstance(value, (list, tuple)):
        return [redact_obj(v) for v in value]
    if isinstance(value, str):
        return redact(value)
    return value
