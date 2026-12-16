"""Bounded Copilot fix loop tools (Phase 13.6): fix_loop, fix_loop_status, fix_loop_stop, fix_loop_undo."""
from __future__ import annotations

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class FixLoop(Tool):
    name = "fix_loop"
    description = ("Bounded fix loop (experimental, default OFF — fix_loop_enabled=true chahiye; UIA/OCR layer "
                   "bhi). Tests fail -> checkpoint -> Copilot ko prompt -> files badli? -> tests dobara. "
                   "Max iters/time par ruk jata hai; har iteration journal mein. Confirm leta hai.")
    risk_level = Risk.DANGEROUS
    args_schema = {
        "project": arg("str", "Project ka path ya projects.json ka naam (jaise tajir)", required=True),
        "command": arg("str", "Test command (khali = auto-detect)", default=""),
        "max_iters": arg("int", "Max iterations (khali/0 = config fix_loop_max_iters)", default=0),
    }
    rest_arg = "project"

    def run(self, project, command="", max_iters=0):
        from core import fixloop

        res = fixloop.run(project, command=command or None, max_iters=int(max_iters) or None)
        if not res.get("ok"):
            data = {k: v for k, v in res.items() if k != "error"}
            data.pop("output", None)
            return Result.failure(res.get("error") or res.get("reason") or "Fix loop fail", **data)
        lines = [f"Fix loop: {res['status']} — {res.get('reason', '')}",
                 f"Iterations: {res.get('iterations')}/{res.get('max_iters')} | changed: {len(res.get('changed') or [])}"]
        if res.get("changed"):
            lines.append("Changed: " + ", ".join(res["changed"][:10]))
        if res.get("checkpoint"):
            lines.append(f"Checkpoint: {res['checkpoint']} (wapas: `fix loop undo`)")
        if res.get("output"):
            lines.append("Test output (tail):\n" + str(res["output"])[-600:])
        data = {k: v for k, v in res.items() if k != "output"}
        return Result.success("\n".join(lines), **data)


@register
class FixLoopStatus(Tool):
    name = "fix_loop_status"
    description = "Fix loop ka haal: enabled?, layer, state, project, checkpoint, changed files, limits."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core import fixloop

        st = fixloop.status()
        return Result.success(fixloop.status_text(), **st)


@register
class FixLoopStop(Tool):
    name = "fix_loop_stop"
    description = "Chal rahe fix loop ko rukwao — current iteration ke baad loop stop ho jayega."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core import fixloop

        st = fixloop.request_stop()
        msg = ("Stop request bhej diya — current iteration ke baad ruk jayega." if st.get("active")
               else "Abhi koi fix loop chal nahi raha; stop flag set kar diya (agli baar kaam nahi karega jab tak naya run na ho).")
        return Result.success(msg, active=bool(st.get("active")), stop_requested=True)


@register
class FixLoopUndo(Tool):
    name = "fix_loop_undo"
    description = ("Aakhri fix loop ke checkpoint se project wapas lao — badli files restore, nayi files hatao. "
                   "Confirm leta hai.")
    risk_level = Risk.MEDIUM
    args_schema = {}

    def run(self):
        from core import fixloop

        res = fixloop.undo()
        if not res.get("ok"):
            data = {k: v for k, v in res.items() if k != "error"}
            return Result.failure(res.get("error") or "Undo fail", **data)
        return Result.success(
            f"Undo ho gaya: {res['restored']} files restore, {res['removed']} nayi files hatai "
            f"({res['checkpoint']}).", **res)
