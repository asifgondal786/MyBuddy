"""Safety layer: risk levels, blocklist, sandboxed paths, confirmation rules."""
from __future__ import annotations

import re
from dataclasses import dataclass

from core.config import cfg
from core.models import Risk

# Kabhi nahi chalega (confirm se bhi nahi)
BLOCKLIST = [
    r"\brm\s+(-\w*\s+)*-\w*r\w*f|\brm\s+(-\w*\s+)*-\w*f\w*r",
    r"\brm\s+-rf?\s+(/|~|\*)",
    r"\bformat\s+[a-z]:",
    r"\bdel\s+(/\w+\s+)*/[sfq]\b",
    r"\b(rd|rmdir)\s+(/\w+\s+)*/s\b",
    r"\breg(\.exe)?\s+(add|delete|import|load)\b",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r"\bdiskpart\b",
    r"\bbcdedit\b",
    r"\bshutdown\b",
    r":\(\)\s*\{",
    r">\s*/dev/sd",
    r"\bRemove-Item\b.*-Recurse",
    r"\bchmod\s+-R\s+777\s+/",
    r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(sh|bash|zsh|powershell|pwsh)\b",
]

# Chal sakta hai lekin hamesha confirmation chahiye
DANGEROUS_HINTS = [
    r"\bgit\s+push\b",
    r"\bgit\s+reset\s+--hard\b",
    r"\bgit\s+clean\b",
    r"\bpip3?\s+(install|uninstall)\b",
    r"\bnpm\s+(install|i|uninstall|publish)\b",
    r"\byarn\s+(add|remove|publish)\b",
    r"\bflutter\s+pub\s+(add|remove)\b",
    r"\bdeploy\b",
    r"\brm\b",
    r"\bdel\b",
    r"\bmv\b",
    r"\bmove\b",
    r"\bsudo\b",
    r"\bkill(all)?\b",
    r"\btaskkill\b",
    r"\bchmod\b|\bchown\b",
]


def blocked_reason(command: str) -> str | None:
    for pat in BLOCKLIST:
        if re.search(pat, command, re.IGNORECASE):
            return f"Command blocklist se match hua ({pat})"
    return None


def command_risk(command: str, base: Risk = Risk.MEDIUM) -> Risk:
    for pat in DANGEROUS_HINTS:
        if re.search(pat, command, re.IGNORECASE):
            return Risk.DANGEROUS
    return base


@dataclass
class Decision:
    allowed: bool
    needs_confirm: bool = False
    reason: str = ""


def decide(tool, args: dict, risk: Risk) -> Decision:
    # 1) Blocklist
    for key in tool.command_args:
        cmd = args.get(key)
        if cmd:
            why = blocked_reason(str(cmd))
            if why:
                return Decision(False, reason=why)

    # 2) Sandbox: write paths sirf allowed folders ke andar
    for key in tool.write_paths:
        val = args.get(key)
        if val is None:
            continue
        p = cfg.user_path(val)
        if tool.sandbox_exempt(args):
            continue
        if not cfg.is_within_allowed(p):
            roots = ", ".join(str(r) for r in cfg.allowed_roots) or "(koi nahi)"
            return Decision(False, reason=f"Path allowed folders ke bahar hai: {p}. Allowed: {roots}")

    # 3) Confirmation
    needs = risk == Risk.DANGEROUS or (risk == Risk.MEDIUM and bool(cfg.get("confirm_medium")))
    return Decision(True, needs_confirm=needs)
