"""Session replay / undo (Phase 14.5).

Timeline: audit log + approval journal + fixloop journal (sab pehle se redacted/short).
Undo: jis file action ka backup recipe maujood hai (write_file / edit_file / delete_file)
usko wapas laao. Kuch khud apply nahi hota — tool MEDIUM hai, confirm human deta hai.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from core.config import cfg

FILE_TOOLS = ("write_file", "edit_file", "delete_file")


def _read_jsonl(path: Path, limit: int = 500) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for ln in lines[-max(1, int(limit)):]:
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def audit_path() -> Path:
    return cfg.log_dir / "audit.jsonl"


def audit_tail(limit: int = 20) -> list[dict[str, Any]]:
    """Audit ke aakhri records — naya pehle."""
    recs = _read_jsonl(audit_path(), limit)
    recs.reverse()
    return recs


def latest_backup(path: str) -> str:
    """Is file ka sab se naya backup (cfg.backup_dir ke andar) — warna ''."""
    idx = cfg.backup_dir / "index.jsonl"
    try:
        target = os.path.normcase(str(cfg.user_path(path)))
        root = Path(cfg.backup_dir).resolve()
    except (OSError, ValueError):
        return ""
    found = ""
    for rec in _read_jsonl(idx, 5000):
        orig = rec.get("original")
        b = rec.get("backup")
        if not orig or not b:
            continue
        if os.path.normcase(str(orig)) != target:
            continue
        bp = Path(str(b))
        try:
            if bp.is_file() and bp.resolve().is_relative_to(root):
                found = str(bp)
        except OSError:
            continue
    return found


def _rec_path(rec: dict[str, Any]) -> str:
    args = rec.get("args") or {}
    p = args.get("path") if isinstance(args, dict) else ""
    return p if isinstance(p, str) else ""


def undoable(rec: dict[str, Any]) -> bool:
    if rec.get("tool") not in FILE_TOOLS or rec.get("status") != "ok":
        return False
    p = _rec_path(rec)
    return bool(p) and bool(latest_backup(p))


def _audit_item(rec: dict[str, Any]) -> dict[str, Any]:
    tool = str(rec.get("tool") or "?")
    status = str(rec.get("status") or "?")
    detail = str(rec.get("detail") or "")
    text = f"{tool} ({status})" + (f" — {detail}" if detail else "")
    return {"ts": str(rec.get("ts") or ""), "source": "audit", "kind": "action", "tool": tool,
            "status": status, "risk": str(rec.get("risk") or ""), "text": text[:200],
            "path": _rec_path(rec), "undoable": undoable(rec)}


def _approval_items(limit: int) -> list[dict[str, Any]]:
    try:
        from core.approvals import journal
    except Exception:
        return []
    out = []
    for rec in journal.read(limit):
        ev = str(rec.get("event") or "?")
        out.append({"ts": str(rec.get("ts") or ""), "source": "approval", "kind": "approval",
                    "tool": ev, "status": str(rec.get("decision") or ev), "risk": "",
                    "text": journal.format_line(rec)[:200], "path": str(rec.get("path") or ""),
                    "undoable": False})
    return out


def _fixloop_items(limit: int) -> list[dict[str, Any]]:
    try:
        from core import fixloop
    except Exception:
        return []
    out = []
    for rec in fixloop.journal_tail(limit):
        ev = str(rec.get("event") or "?")
        parts = [f"{k}={rec[k]}" for k in ("project", "iter", "iteration", "status", "test_ok", "reason")
                 if k in rec and rec[k] not in ("", None)]
        out.append({"ts": str(rec.get("ts") or ""), "source": "fixloop", "kind": "fix", "tool": ev,
                    "status": ev, "risk": "", "text": (f"fixloop {ev} " + " ".join(parts)).strip()[:200],
                    "path": "", "undoable": False})
    return out


def timeline(limit: int = 20, include_approvals: bool = True,
             include_fixloop: bool = True) -> list[dict[str, Any]]:
    """Audit + approval journal + fixloop journal ko mila kar naya-pehle timeline."""
    n = max(1, min(int(limit), 100))
    items = [_audit_item(r) for r in audit_tail(n * 2)]
    if include_approvals:
        items += _approval_items(n)
    if include_fixloop:
        items += _fixloop_items(n)
    items.sort(key=lambda it: (it["ts"], it["source"]), reverse=True)
    return items[:n]


def timeline_text(items: list[dict[str, Any]]) -> str:
    if not items:
        return "Abhi koi session record nahi (audit/journal khali)."
    lines = [f"Session replay (aakhri {len(items)} — naya pehle):"]
    for i, it in enumerate(items, 1):
        undo = " [undo mumkin]" if it.get("undoable") else ""
        lines.append(f"{i}. [{it.get('ts') or '?'}] {it.get('source')}/{it.get('kind')}: "
                     f"{str(it.get('text') or '')[:160]}{undo}")
    lines.append("Undo: 'undo karo' ya 'aakhri file wapas lao' (sirf jahan backup hai).")
    return "\n".join(lines)


def undo_last(path: str | None = None, audit: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Sab se naya backup-wala file action wapas laao (optional: is path ka)."""
    recs = audit_tail(200) if audit is None else audit
    want = os.path.normcase(str(cfg.user_path(path))) if path else ""
    for rec in recs:
        if rec.get("tool") not in FILE_TOOLS or rec.get("status") != "ok":
            continue
        p = _rec_path(rec)
        if not p:
            continue
        if want and os.path.normcase(str(cfg.user_path(p))) != want:
            continue
        b = latest_backup(p)
        if not b:
            continue
        target = cfg.user_path(p)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(b, target)
        except OSError as e:
            return {"ok": False, "error": f"Undo nahi hua: {e}", "path": str(target), "backup": b}
        return {"ok": True, "path": str(target), "backup": b, "ts": str(rec.get("ts") or ""),
                "tool": str(rec.get("tool") or "")}
    return {"ok": False, "error": "Koi undo-ready action nahi mila (backup wali file change nahi hai)."}


def undo_text(res: dict[str, Any]) -> str:
    if not res.get("ok"):
        return f"Undo nahi hua: {res.get('error') or '?'}"
    return (f"Undo ho gaya: {res.get('path')} <- backup {res.get('backup')}\n"
            f"  (action: {res.get('tool')} @ {res.get('ts')})")
