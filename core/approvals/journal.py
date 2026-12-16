"""Approval journal (Phase 13.3): logs/approval_journal.jsonl — har decision/click ka record.

Prompt ka poora text kabhi save nahi hota: sirf hash + redacted summary (160 chars).
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from core.config import cfg
from core.redact import redact


def journal_path() -> Path:
    return cfg.log_dir / "approval_journal.jsonl"


def record(event: str, path: str | Path | None = None, **fields) -> dict:
    """Ek line append karo. `prompt` field hash + redacted summary ban jata hai."""
    rec: dict = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event}
    for k, v in fields.items():
        if k == "prompt":
            txt = str(v or "")
            rec["prompt_hash"] = hashlib.sha256(txt.encode("utf-8", "replace")).hexdigest()[:12]
            rec["prompt_summary"] = redact(" ".join(txt.split()))[:160]
        elif isinstance(v, str):
            rec[k] = redact(v)[:300]
        elif isinstance(v, (int, float, bool)) or v is None:
            rec[k] = v
        else:
            rec[k] = redact(json.dumps(v, ensure_ascii=False, default=str))[:300]
    p = Path(path) if path else journal_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return rec


def read(limit: int = 20, path: str | Path | None = None) -> list[dict]:
    p = Path(path) if path else journal_path()
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out: list[dict] = []
    for ln in lines[-max(0, int(limit)):]:
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def format_line(rec: dict) -> str:
    parts = [f"[{rec.get('ts', '?')}] {rec.get('event', '?')}"]
    for k in ("decision", "rule", "source", "layer", "action"):
        if rec.get(k):
            parts.append(f"{k}={rec[k]}")
    if rec.get("reason"):
        parts.append(f"— {rec['reason']}")
    if rec.get("prompt_summary"):
        parts.append(f"| {rec['prompt_summary'][:80]}")
    return " ".join(parts)


def format_tail(limit: int = 20, path: str | Path | None = None) -> str:
    recs = read(limit, path)
    if not recs:
        return "(approval journal khali hai — abhi koi prompt nahi dekha gaya)"
    return "\n".join(format_line(r) for r in recs)
