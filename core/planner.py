"""Phase 6: task runner — ek jumle mein kai kaam.

Brain ek list of Actions deta hai (plan), yahan wo tarteeb se chalti hai:
  - har step executor se guzarta hai (safety, confirm, audit, memory — sab wahi)
  - koi step fail ho to wahin ruk jata hai (aage kaam adhoora na chale)
  - dry-run mein sirf dikhta hai, chalta kuch nahi
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from core.executor import execute
from core.models import Action, Result

ConfirmFn = Callable[[object, dict, object], bool]


@dataclass
class Step:
    index: int
    action: Action
    result: Result


@dataclass
class PlanResult:
    steps: list[Step] = field(default_factory=list)
    stopped: bool = False
    total: int = 0

    @property
    def ok(self) -> bool:
        return all(s.result.ok for s in self.steps) and not self.stopped

    @property
    def failed(self) -> Step | None:
        for s in self.steps:
            if not s.result.ok:
                return s
        return None

    def as_result(self) -> Result:
        """UI ke liye ek hi Result: har step ki line, aur error alag."""
        lines = []
        total = self.total or len(self.steps)
        multi = total > 1
        for s in self.steps:
            if multi:
                lines.append(f"[{s.index}/{total}] {s.action.tool}")
            body = s.result.output if s.result.ok else (s.result.output or "")
            if body:
                for line in body.splitlines():
                    lines.append(f"  {line}" if multi else line)
            elif s.result.ok:
                lines.append("  [OK]" if multi else "[OK]")
        bad = self.failed
        error = ""
        if bad:
            error = bad.result.error or "step fail ho gaya"
            if multi:
                error = f"step {bad.index} ({bad.action.tool}): {error}"
                left = total - bad.index
                if self.stopped and left:
                    lines.append(f"  (yahan ruk gaya, baqi {left} step nahi chale)")
        return Result(ok=self.ok, output="\n".join(lines), error=error,
                      data={"steps": total, "ran": len(self.steps), "stopped": self.stopped})


def run_plan(actions: list[Action], confirm: ConfirmFn | None = None,
             dry_run: bool = False, stop_on_error: bool = True) -> PlanResult:
    out = PlanResult(total=len(actions))
    for i, action in enumerate(actions, 1):
        res = execute(action, confirm=confirm, dry_run=dry_run)
        out.steps.append(Step(i, action, res))
        if not res.ok:
            if stop_on_error:
                out.stopped = i < len(actions)
            else:
                continue
            break
    return out
