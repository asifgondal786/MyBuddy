"""Scheduled safe jobs (Phase 14.5): 'scheduler' — safe kaam waqt par, kill switch aware.

Dangerous/medium kaam schedule nahi hota jab tak stored confirmation policy na ho
(config `scheduler.allow_dangerous: true`, sirf user set karta hai). Us case mein bhi job
sirf wahi tools chala sakta hai jo add ke waqt record hue the, aur har run audit hota hai.
Kill switch / paused guard (approvals state) ho to koi job nahi chalti.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from core.config import ROOT, cfg
from core.models import Result, Risk
from core.routines import fmt_every, fmt_next, parse_at

log = logging.getLogger("jarvis.jobs")

DEFAULTS: dict[str, Any] = {"enabled": False, "jobs_file": "memory/jobs.json", "allow_dangerous": False,
                            "interval": 20.0}


class PolicyError(ValueError):
    """Risky kaam bina stored confirmation policy ke schedule karne par."""


def scheduler_config() -> dict[str, Any]:
    c = dict(DEFAULTS)
    raw = cfg.get("scheduler")
    if isinstance(raw, dict):
        c.update({k: v for k, v in raw.items() if k in DEFAULTS})
    c["enabled"] = bool(c.get("enabled", False))
    c["allow_dangerous"] = bool(c.get("allow_dangerous", False))
    c["jobs_file"] = str(c.get("jobs_file") or DEFAULTS["jobs_file"]).strip() or DEFAULTS["jobs_file"]
    try:
        c["interval"] = float(min(300.0, max(5.0, float(c.get("interval", 20.0)))))
    except (TypeError, ValueError):
        c["interval"] = 20.0
    return c


def jobs_path() -> Path:
    raw = scheduler_config()["jobs_file"]
    p = Path(os.path.expandvars(raw)).expanduser()
    return p if p.is_absolute() else ROOT / p


def kill_active() -> bool:
    """Kill switch / paused guard active hai? (approvals state paused) -> jobs/watcher ruk jate hain."""
    try:
        from core.approvals import state

        return bool(state.is_paused())
    except Exception:
        return False


def classify(command: str) -> dict[str, Any]:
    """Command ka plan banao aur har step ka risk nikalo: {ok, tools, risky, actions, error}."""
    from brain import make_brain
    from core import registry

    cmd = str(command or "").strip()
    if not cmd:
        return {"ok": False, "tools": [], "risky": False, "actions": [], "error": "Command khali hai."}
    try:
        actions = make_brain().plan(cmd)
    except Exception as e:
        return {"ok": False, "tools": [], "risky": False, "actions": [],
                "error": f"Brain fail: {type(e).__name__}: {e}"}
    if not actions:
        return {"ok": False, "tools": [], "risky": False, "actions": [],
                "error": f"Samajh nahi aya: {cmd}"}
    tools: list[str] = []
    risky = False
    out = []
    for a in actions:
        tool = registry.get(a.tool)
        if tool is None:
            risk = Risk.MEDIUM
        else:
            try:
                risk = tool.risk_for(dict(a.args or {}))
            except Exception:
                risk = Risk.MEDIUM
        if risk != Risk.SAFE:
            risky = True
        tools.append(a.tool)
        out.append({"tool": a.tool, "args": dict(a.args or {}), "risk": risk.value})
    return {"ok": True, "tools": tools, "risky": risky, "actions": out, "error": ""}


@dataclass
class Job:
    id: str
    command: str
    at: str | None = None
    every: int | None = None
    project: str = ""
    enabled: bool = True
    confirmed_policy: bool = False
    allowed_tools: list[str] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    last_run: float = 0.0
    last_ok: bool | None = None
    last_output: str = ""
    runs: int = 0

    def __post_init__(self) -> None:
        if self.at:
            self.at = parse_at(self.at)
        if self.every is not None:
            self.every = int(self.every)
            if self.every <= 0:
                raise ValueError("'every' 0 se barha hona chahiye")
        if not self.at and not self.every:
            raise ValueError("Job ko waqt chahiye: at='09:00' ya every=3600")

    def schedule_text(self) -> str:
        if self.at and self.every:
            return f"har {self.every}s + roz {self.at}"
        return f"roz {self.at}" if self.at else f"har {fmt_every(self.every or 0)}"

    def next_run(self, now: float | None = None) -> float:
        now = time.time() if now is None else now
        base = max(now, self.last_run or 0)
        if self.at:
            h, m = (int(x) for x in self.at.split(":"))
            t = time.localtime(base)
            cand = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))
            if cand <= base:
                cand += 86400
            return cand
        return (self.last_run or now) + (self.every or 0)

    def due(self, now: float | None = None) -> bool:
        return bool(self.enabled) and self.next_run(now) <= (time.time() if now is None else now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Job":
        known = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})


def _slug(text: str, words: int = 3) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", (text or "").lower())[:words]) or "job"


class JobStore:
    """memory/jobs.json — insaan bhi edit kar sakta hai."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else jobs_path()
        self._items: dict[str, Job] = {}
        self._stamp: tuple[int, int] | None = None
        self.load()

    def _disk_stamp(self) -> tuple[int, int] | None:
        try:
            st = self.path.stat()
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def refresh(self) -> None:
        if self._disk_stamp() != self._stamp:
            self.load()

    def load(self) -> None:
        self._items = {}
        self._stamp = self._disk_stamp()
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            return
        items = raw.get("jobs") if isinstance(raw, dict) else None
        if isinstance(items, list):
            items = {str(j.get("id", "")): j for j in items if isinstance(j, dict)}
        for jid, d in (items or {}).items():
            if not isinstance(d, dict):
                continue
            d.setdefault("id", jid)
            try:
                self._items[str(jid)] = Job.from_dict(d)
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "jobs": {k: j.to_dict() for k, j in sorted(self._items.items())}}
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        self._stamp = self._disk_stamp()

    def all(self) -> list[Job]:
        self.refresh()
        return sorted(self._items.values(), key=lambda j: j.id.lower())

    def get(self, jid: str) -> Job | None:
        self.refresh()
        return self._items.get((jid or "").strip().lower()) or self._items.get(jid or "")

    def add(self, command: str, name: str | None = None, at: str | None = None,
            every: int | None = None, project: str = "") -> Job:
        self.refresh()
        command = (command or "").strip()
        if not command:
            raise ValueError("Job ka command khali hai")
        jid = ((name or "").strip() or _slug(command)).lower()
        if jid in self._items:
            raise ValueError(f"'{jid}' job pehle se hai (job_remove se hatao)")
        cls = classify(command)
        if not cls["ok"]:
            raise ValueError(cls["error"])
        allow = scheduler_config()["allow_dangerous"]
        if cls["risky"] and not allow:
            raise PolicyError(
                f"Risky kaam ({', '.join(cls['tools'])}) bina stored confirmation policy ke schedule nahi hota. "
                "Safe kaam do (jaise 'projects health', 'tests chalao', 'subah ka brief') ya khud confirm karke "
                "chalao. Stored policy config scheduler.allow_dangerous=true hai (sirf aap set karo).")
        job = Job(id=jid, command=command, at=at or None, every=every or None, project=str(project or ""),
                  confirmed_policy=bool(cls["risky"] and allow),
                  allowed_tools=list(cls["tools"]) if cls["risky"] else [])
        self._items[jid] = job
        self.save()
        return job

    def remove(self, jid: str) -> Job:
        j = self.get(jid)
        if not j:
            raise ValueError(f"'{jid}' job nahi mila")
        del self._items[j.id]
        self.save()
        return j

    def mark(self, jid: str, result: Result) -> Job:
        j = self.get(jid) or self._items[jid]
        j.last_run = time.time()
        j.last_ok = result.ok
        j.last_output = (result.output or result.error or "")[:500]
        j.runs += 1
        self.save()
        return j

    def due(self, now: float | None = None) -> list[Job]:
        return [j for j in self.all() if j.due(now)]


def run_job(job: Job, confirm: Callable | None = None) -> Result:
    """Job chalao: brain.plan -> run_plan. Kill switch ho to kuch nahi. Risky steps sirf stored policy se."""
    from brain import make_brain
    from core.planner import run_plan

    if kill_active():
        return Result.failure("Kill switch / paused — job nahi chalegi. `approvals resume` ke baad wapas.")
    cls = classify(job.command)
    if not cls["ok"]:
        return Result.failure(cls["error"])
    if cls["risky"]:
        if not (job.confirmed_policy and scheduler_config()["allow_dangerous"]):
            return Result.failure("Risky kaam — stored confirmation policy nahi hai, job nahi chali.")
        allowed = set(job.allowed_tools or [])

        def cb(tool, args, risk):
            return tool.name in allowed

    else:
        cb = confirm
    actions = make_brain().plan(job.command)
    return run_plan(actions, confirm=cb).as_result()


class JobScheduler:
    """Background thread: due safe jobs chalao. Kill switch/paused ho to skip."""

    def __init__(self, on_result: Callable[[Job, Result], None] | None = None, interval: float = 20.0,
                 store: JobStore | None = None, confirm: Callable | None = None) -> None:
        self.on_result = on_result
        self.interval = max(5.0, float(interval))
        self.store = store or JobStore()
        self.confirm = confirm
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="buddy-jobs", daemon=True)
        self._thread.start()

    @classmethod
    def from_config(cls, on_result: Callable[[Job, Result], None] | None = None,
                    confirm: Callable | None = None) -> "JobScheduler":
        return cls(on_result=on_result, interval=scheduler_config()["interval"], confirm=confirm)

    def stop(self) -> None:
        self._stop.set()

    def tick(self, now: float | None = None) -> list[tuple[Job, Result]]:
        if kill_active():
            return []
        ran: list[tuple[Job, Result]] = []
        for job in self.store.due(now):
            res = run_job(job, confirm=self.confirm)
            self.store.mark(job.id, res)
            ran.append((job, res))
            if self.on_result:
                try:
                    self.on_result(job, res)
                except Exception:
                    log.exception("Job callback fail")
        return ran

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                if not scheduler_config()["enabled"]:
                    continue
                self.tick()
            except Exception:
                log.exception("Job scheduler tick fail")
