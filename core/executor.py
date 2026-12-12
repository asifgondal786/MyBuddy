"""Executor: Action -> validate -> safety -> (confirm) -> run -> audit -> Result."""
from __future__ import annotations

import logging
import time
from typing import Callable

from core import registry
from core.logger import audit
from core.memory import safe_memory
from core.models import Action, Result, Risk
from safety import policy

log = logging.getLogger("jarvis.executor")

ConfirmFn = Callable[[object, dict, Risk], bool]


def _remember(tool_name: str, args: dict, ok: bool, output: str = "", ms: int = 0, note: str = "") -> None:
    """Phase 5: har action yaaddasht mein. DB fail ho to action na ruke."""
    try:
        mem = safe_memory()
        if mem:
            mem.log_action(tool_name, args, ok=ok, output=output, ms=ms, note=note)
    except Exception:  # pragma: no cover
        log.exception("Memory mein action likha nahi gaya")


def execute(action: Action, confirm: ConfirmFn | None = None, dry_run: bool = False) -> Result:
    tool = registry.get(action.tool)
    if tool is None:
        return Result.failure(f"Unknown tool: {action.tool}. 'tools' likh kar list dekho.")

    try:
        args = tool.validate(action.args)
    except ValueError as e:
        return Result.failure(str(e))

    risk = tool.risk_for(args)
    decision = policy.decide(tool, args, risk)

    if not decision.allowed:
        audit(tool.name, args, risk.value, "blocked", decision.reason)
        _remember(tool.name, args, False, decision.reason, note="blocked")
        return Result.failure(f"BLOCKED: {decision.reason}")

    if dry_run:
        audit(tool.name, args, risk.value, "dry-run")
        _remember(tool.name, args, True, "dry-run", note="dry-run")
        msg = f"[dry-run] {tool.name} {args} | risk={risk.value} | confirm={'haan' if decision.needs_confirm else 'nahi'}"
        return Result.success(msg, dry_run=True, risk=risk.value)

    if decision.needs_confirm:
        approved = bool(confirm(tool, args, risk)) if confirm else False
        if not approved:
            audit(tool.name, args, risk.value, "denied")
            _remember(tool.name, args, False, "confirmation nahi mili", note="denied")
            return Result.failure("Confirmation nahi mili, action cancel.")

    t0 = time.time()
    try:
        result = tool.run(**args)
        if not isinstance(result, Result):
            result = Result.success(str(result))
    except Exception as e:  # tool crash ho to daemon na girey
        log.exception("Tool %s crashed", tool.name)
        result = Result.failure(f"{type(e).__name__}: {e}")
    ms = int((time.time() - t0) * 1000)
    audit(tool.name, args, risk.value, "ok" if result.ok else "error", result.error or result.output[:200], ms)
    _remember(tool.name, args, result.ok, result.error or result.output[:500], ms)
    return result
