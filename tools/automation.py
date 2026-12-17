"""Scheduler + file watcher tools (Phase 14.5): job_add/list/remove/run, watch_add/list/remove.

Jobs/watcher default OFF (config `scheduler.enabled`, `watcher.enabled`). Risky kaam
bina stored confirmation policy ke add nahi hota (PolicyError -> saaf failure).
"""
from __future__ import annotations

import time

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class JobAdd(Tool):
    name = "job_add"
    description = ("Scheduler job: safe kaam roz ek waqt (at=HH:MM) ya har kuch der baad (every=seconds). "
                   "Risky kaam bina stored confirmation policy ke schedule nahi hota.")
    risk_level = Risk.MEDIUM
    args_schema = {
        "command": arg("str", "Kya karna hai (aam bol chaal mein, jaise 'projects health')", required=True),
        "name": arg("str", "Job id (khali = command se ban jayega)", default=""),
        "at": arg("str", "Roz kis waqt, jaise 09:00", default=""),
        "every": arg("int", "Har kitne second baad (jaise 3600)", default=0),
        "project": arg("str", "Project (optional, sirf yaad ke liye)", default=""),
    }

    def run(self, command, name="", at="", every=0, project=""):
        from core import jobs

        try:
            j = jobs.JobStore().add(command, name=name or None, at=at or None,
                                    every=int(every) if int(every or 0) > 0 else None,
                                    project=project or "")
        except (jobs.PolicyError, ValueError) as e:
            return Result.failure(str(e))
        cfgd = jobs.scheduler_config()
        note = "" if cfgd["enabled"] else (
            "\nNote: scheduler.enabled=false hai — auto chalane ke liye config mein on karo; "
            f"abhi 'job chalao {j.id}' se manual chalao.")
        return Result.success(f"Job ban gaya: {j.id} — {j.schedule_text()}\n  {j.command}{note}",
                              job=j.to_dict())


@register
class JobList(Tool):
    name = "job_list"
    description = "Scheduled jobs ki list: schedule, agla/pichhla run, scheduler on/off."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core import jobs
        from core.routines import fmt_next

        cfgd = jobs.scheduler_config()
        items = jobs.JobStore().all()
        head = (f"Scheduler: {'ON' if cfgd['enabled'] else 'OFF'} | "
                f"allow_dangerous: {cfgd['allow_dangerous']} | jobs: {len(items)}")
        if not items:
            return Result.success(head + "\nKoi job nahi. Jaise: 'har subah 9 baje subah ka brief'.", jobs=[])
        now = time.time()
        lines = [head]
        for j in items:
            last = "-" if not j.last_run else time.strftime("%d %b %H:%M", time.localtime(j.last_run))
            ok = "" if j.last_ok is None else (" ok" if j.last_ok else " ERR")
            lines.append(f"{j.id:<18}{'on ' if j.enabled else 'off'} {j.schedule_text():<16} "
                         f"agla {fmt_next(j.next_run(now), now):<7} pichhla {last}{ok}  → {j.command}")
        return Result.success("\n".join(lines), jobs=[j.id for j in items])


@register
class JobRemove(Tool):
    name = "job_remove"
    description = "Scheduled job hatao (id se)."
    risk_level = Risk.DANGEROUS
    args_schema = {"id": arg("str", "Job id", required=True)}

    def run(self, id):
        from core import jobs

        try:
            j = jobs.JobStore().remove(str(id or ""))
        except ValueError as e:
            return Result.failure(str(e))
        return Result.success(f"Job hata diya: {j.id} ({j.command})", removed=j.id)


@register
class JobRun(Tool):
    name = "job_run"
    description = "Scheduled job abhi chalao (kill switch/paused ho to nahi chalegi; risky steps policy se)."
    risk_level = Risk.MEDIUM
    args_schema = {"id": arg("str", "Job id", required=True)}

    def run(self, id):
        from core import jobs

        store = jobs.JobStore()
        job = store.get(str(id or ""))
        if not job:
            return Result.failure(f"'{id}' job nahi mila — 'jobs dikhao' se list dekho.")
        res = jobs.run_job(job)
        store.mark(job.id, res)
        if not res.ok:
            return Result.failure(res.error or "Job fail hui", output=res.output)
        return Result.success(f"Job {job.id} chal gaya:\n{res.output}".strip(), job=job.id)


@register
class WatchAdd(Tool):
    name = "watch_add"
    description = ("File-change watch rule: project ki file badle to safe command chalao (debounced). "
                   "Risky kaam file-change par automatically nahi chalta. project khali = current workdir.")
    risk_level = Risk.MEDIUM
    args_schema = {
        "command": arg("str", "Kya chalana hai (safe, jaise 'tests chalao')", required=True),
        "project": arg("str", "Project ka naam ya folder path (khali = current workdir)", default=""),
        "pattern": arg("str", "Files pattern comma se (jaise *.py,tests/**; khali = sab)", default="*"),
        "debounce_ms": arg("int", "Debounce ms (0 = config watcher.debounce_ms)", default=0),
        "name": arg("str", "Rule id (khali = project + command se)", default=""),
    }

    def run(self, command, project="", pattern="*", debounce_ms=0, name=""):
        from core import jobs, watcher
        from core.config import cfg

        proj = str(project or "").strip() or str(cfg.workdir)
        try:
            r = watcher.WatchStore().add(proj, command, pattern=pattern or "*",
                                         debounce_ms=int(debounce_ms or 0), name=name or None)
        except (jobs.PolicyError, ValueError) as e:
            return Result.failure(str(e))
        cfgd = watcher.watcher_config()
        note = "" if cfgd["enabled"] else (
            "\nNote: watcher.enabled=false hai — config mein on karo tab hi file changes par chalega.")
        return Result.success(f"Watch rule ban gaya: {r.id} — {r.project}\n  pattern: {r.pattern} | "
                              f"debounce {int(r.debounce_seconds() * 1000)} ms | {r.command}{note}",
                              rule=r.to_dict())


@register
class WatchList(Tool):
    name = "watch_list"
    description = "Watch rules + watcher ka haal (on/off, debounce, rate limit)."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core import watcher

        cfgd = watcher.watcher_config()
        rules = watcher.WatchStore().all()
        head = (f"Watcher: {'ON' if cfgd['enabled'] else 'OFF'} | debounce {cfgd['debounce_ms']} ms | "
                f"max {cfgd['max_runs_per_min']}/min | rules: {len(rules)}")
        if not rules:
            return Result.success(head + "\nKoi watch rule nahi. Jaise: 'tajir ki file badle to tests chalao'.",
                                  rules=[])
        lines = [head]
        for r in rules:
            last = "-" if not r.last_ok else ("ok" if r.last_ok else "ERR")
            lines.append(f"{r.id:<18}{'on ' if r.enabled else 'off'} {r.pattern:<14} runs {r.runs:<3} "
                         f"last {last:<3} → {r.command}  [{r.project}]")
        return Result.success("\n".join(lines), rules=[r.id for r in rules])


@register
class WatchRemove(Tool):
    name = "watch_remove"
    description = "Watch rule hatao (id se)."
    risk_level = Risk.DANGEROUS
    args_schema = {"id": arg("str", "Watch rule id", required=True)}

    def run(self, id):
        from core import watcher

        try:
            r = watcher.WatchStore().remove(str(id or ""))
        except ValueError as e:
            return Result.failure(str(e))
        return Result.success(f"Watch rule hata diya: {r.id} ({r.command})", removed=r.id)
