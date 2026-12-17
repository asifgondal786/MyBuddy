"""Session replay / undo tools (Phase 14.5): replay (SAFE), undo_action (MEDIUM)."""
from __future__ import annotations

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class Replay(Tool):
    name = "replay"
    description = ("Session replay: audit log + approval journal + fix loop journal ki timeline (naya pehle). "
                   "Batata hai kahan undo mumkin hai. Read-only.")
    risk_level = Risk.SAFE
    args_schema = {"limit": arg("int", "Kitne items (1-100, default 15)", default=15)}

    def run(self, limit=15):
        from core import replay

        items = replay.timeline(int(limit or 15))
        return Result.success(replay.timeline_text(items),
                              items=[{k: it.get(k) for k in ("ts", "source", "kind", "text", "undoable")}
                                     for it in items],
                              count=len(items))


@register
class UndoAction(Tool):
    name = "undo_action"
    description = ("Aakhri backup-wale file action ko wapas lao (write_file/edit_file/delete_file ka backup "
                   "restore). Path diya ho to usi file ka. Confirm leta hai.")
    risk_level = Risk.MEDIUM
    args_schema = {"path": arg("str", "Sirf is file ka undo (khali = sab se naya)", default="")}

    def run(self, path=""):
        from core import replay

        res = replay.undo_last(str(path or "").strip() or None)
        if not res.get("ok"):
            return Result.failure(res.get("error") or "Undo nahi hua")
        return Result.success(replay.undo_text(res), path=res.get("path", ""),
                              backup=res.get("backup", ""), ts=res.get("ts", ""),
                              action_tool=res.get("tool", ""))
