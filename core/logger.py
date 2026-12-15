"""Logging + audit log (har action file mein likha jata hai)."""
from __future__ import annotations

import getpass
import json
import logging
import time
from logging.handlers import RotatingFileHandler
from typing import Any

from core.config import cfg

_configured = False


def setup_logging() -> logging.Logger:
    global _configured
    log = logging.getLogger("jarvis")
    if _configured:
        return log
    log.setLevel(getattr(logging, str(cfg.get("log_level", "INFO")).upper(), logging.INFO))
    fh = RotatingFileHandler(cfg.log_dir / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(fh)
    _configured = True
    return log


def _shorten(v: Any, n: int = 300) -> Any:
    if isinstance(v, str) and len(v) > n:
        return v[:n] + f"...(+{len(v) - n} chars)"
    return v


def audit(tool: str, args: dict, risk: str, status: str, detail: str = "", ms: int = 0) -> None:
    """Audit log: kya, kab, kisne chalaya. logs/audit.jsonl mein JSON lines.

    Phase 13: args/detail redact ho kar likhe jate hain (token/password kabhi log mein nahi).
    """
    from core.redact import redact, redact_obj

    rec = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "user": getpass.getuser(),
        "tool": tool,
        "args": {k: _shorten(redact_obj(v, str(k))) for k, v in args.items()},
        "risk": risk,
        "status": status,
        "detail": _shorten(redact(detail), 500),
        "ms": ms,
    }
    with open(cfg.log_dir / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
