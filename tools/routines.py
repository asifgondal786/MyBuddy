"""Phase 9 routine tools: list, add, remove, run."""
from __future__ import annotations

import time

from core.models import Result, Risk
from core.registry import register
from core.routines import RoutineStore, fmt_next, run_due, run_routine
from tools.base import Tool, arg


def _store() -> RoutineStore:
    return RoutineStore()


@register
class RoutineList(Tool):
    name = "routine_list"
    description = "Routines (waqt wale kaam) ki list: kab chala, agla kab."
    risk_level = Risk.SAFE
    args_schema = {"all": arg("bool", "Band wale bhi dikhao", default=False)}

    def run(self, all=False):
        items = _store().all()
        if not all:
            items = [r for r in items if r.enabled]
        if not items:
            return Result.success("Koi routine nahi. Jaise: 'har roz 9 baje projects health'.", routines=[])
        now = time.time()
        lines = []
        for r in items:
            state = "on " if r.enabled else "off"
            last = "-" if not r.last_run else time.strftime("%d %b %H:%M", time.localtime(r.last_run))
            ok = "" if r.last_ok is None else (" ok" if r.last_ok else " ERR")
            lines.append(
                f"{r.name:<18}{state} {r.schedule_text():<16} agla {fmt_next(r.next_run(now), now):<7}"
                f" pichhla {last}{ok}  → {r.command}"
            )
        return Result.success("\n".join(lines), routines=[r.name for r in items])


@register
class RoutineAdd(Tool):
    name = "routine_add"
    description = "Naya routine: roz ek waqt par, ya har kuch der baad."
    risk_level = Risk.MEDIUM
    args_schema = {
        "command": arg("str", "Kya karna hai (aam bol chaal mein)", required=True),
        "name": arg("str", "Naam (khali chhoro to command se ban jayega)"),
        "at": arg("str", "Roz kis waqt, jaise 09:00"),
        "every": arg("int", "Har kitne second baad (jaise 1800 = 30 minute)"),
    }

    def run(self, command, name=None, at=None, every=None):
        try:
            r = _store().add(name, command, at=at or None, every=every or None)
        except ValueError as e:
            return Result.failure(str(e))
        return Result.success(f"Routine ban gaya: {r.name} — {r.schedule_text()}\n  {r.command}",
                              routine=r.to_dict())


@register
class RoutineUpdate(Tool):
    name = "routine_update"
    description = ("Routine edit: command badlo, ya waqt (at HH:MM / every seconds) badlo. "
                   "Jo field khali chhoro wo wahi rehta hai.")
    risk_level = Risk.MEDIUM
    args_schema = {
        "name": arg("str", "Routine ka naam", required=True),
        "command": arg("str", "Naya command (khali = na badlo)", default=""),
        "at": arg("str", "Naya roz ka waqt HH:MM (khali = na badlo)", default=""),
        "every": arg("int", "Naya har kitne second baad (0 = na badlo)", default=0),
    }

    def run(self, name, command="", at="", every=0):
        kw: dict = {}
        if str(command or "").strip():
            kw["command"] = str(command)
        if str(at or "").strip() or int(every or 0) > 0:
            kw["at"] = str(at or "").strip() or None
            kw["every"] = int(every) if int(every or 0) > 0 else None
        if not kw:
            return Result.failure("Kuch badalne ke liye naya command ya waqt do.")
        try:
            r = _store().update(name, **kw)
        except ValueError as e:
            return Result.failure(str(e))
        return Result.success(f"Routine update ho gaya: {r.name} — {r.schedule_text()}\n  {r.command}",
                              routine=r.to_dict())


@register
class RoutineRemove(Tool):
    name = "routine_remove"
    description = "Routine delete karta hai."
    risk_level = Risk.DANGEROUS
    args_schema = {"name": arg("str", "Routine ka naam", required=True)}
    rest_arg = "name"

    def run(self, name):
        try:
            r = _store().remove(name)
        except ValueError as e:
            return Result.failure(str(e))
        return Result.success(f"Routine hata diya: {r.name}")


@register
class RoutineRun(Tool):
    name = "routine_run"
    description = "Routine abhi chalao (name do), ya jo due hain sab (all=true)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "name": arg("str", "Routine ka naam"),
        "all": arg("bool", "Jo bhi due hain sab chalao", default=False),
    }
    rest_arg = "name"

    def run(self, name=None, all=False):
        store = _store()
        if all or not name:
            ran = run_due(store=store)
            if not ran:
                return Result.success("Koi routine due nahi hai.")
            lines = [f"{r.name}: {'ok' if res.ok else 'ERR'}" for r, res in ran]
            ok = all(res.ok for _, res in ran)
            return Result(ok=ok, output="\n".join(lines), error="" if ok else "kuch routine fail hue",
                          data={"ran": [r.name for r, _ in ran]})

        routine = store.get(name)
        if not routine:
            return Result.failure(f"'{name}' routine nahi mila. 'routine_list' dekho.")
        result = run_routine(routine)
        store.mark(routine.name, result)
        return result
