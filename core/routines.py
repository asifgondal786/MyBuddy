"""Phase 9: routines — "har roz 9 baje projects health".

Ek routine = ek jumla (jo brain samajhta hai) + waqt. Do tarah ke waqt:
  at    "09:00"  -> roz us waqt (local time)
  every 1800     -> har 30 minute

Chalane ka raasta wahi hai jo user ka hai: brain.plan() -> run_plan(). Is liye
safety, audit aur memory routines par bhi lagte hain.

Note: routine background mein chalta hai, is liye confirmation ka koi aadmi nahi
hota. MEDIUM/DANGEROUS step bina confirm ke cancel ho jata hai — routine mein
sirf woh kaam rakho jo bina poochhe theek hain (health check, git status...).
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
from typing import Callable

from core.config import ROOT, cfg
from core.models import Result

log = logging.getLogger("jarvis.routines")

ROUTINES_FILE = ROOT / "memory" / "routines.json"


def store_path() -> Path:
    raw = cfg.get("routines_file") or "memory/routines.json"
    p = Path(os.path.expandvars(str(raw))).expanduser()
    return p if p.is_absolute() else ROOT / p


def slug(text: str, words: int = 3) -> str:
    bits = re.findall(r"[a-z0-9]+", (text or "").lower())[:words]
    return "-".join(bits) or "routine"


def parse_at(value: str) -> str:
    """'9' / '9:30' / '09:05' -> 'HH:MM'. Ghalat ho to ValueError."""
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*", str(value or ""))
    if not m:
        raise ValueError(f"Waqt samajh nahi aya: {value!r} (jaise 09:00)")
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        raise ValueError(f"Waqt ghalat hai: {value!r}")
    return f"{h:02d}:{mi:02d}"


@dataclass
class Routine:
    name: str
    command: str
    at: str | None = None          # "09:00" roz
    every: int | None = None       # seconds
    enabled: bool = True
    last_run: float = 0.0
    last_ok: bool | None = None
    last_output: str = ""
    runs: int = 0
    created: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if self.at:
            self.at = parse_at(self.at)
        if self.every is not None:
            self.every = int(self.every)
            if self.every <= 0:
                raise ValueError("'every' 0 se barha hona chahiye")
        if not self.at and not self.every:
            raise ValueError("Routine ko waqt chahiye: at='09:00' ya every=3600")

    def schedule_text(self) -> str:
        if self.at and self.every:
            return f"har {self.every}s + roz {self.at}"
        if self.at:
            return f"roz {self.at}"
        return f"har {fmt_every(self.every or 0)}"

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
        if not self.enabled:
            return False
        return self.next_run(now) <= (time.time() if now is None else now)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Routine":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})


def fmt_every(sec: int) -> str:
    sec = int(sec)
    if sec % 3600 == 0:
        return f"{sec // 3600} ghante"
    if sec % 60 == 0:
        return f"{sec // 60} minute"
    return f"{sec} second"


def fmt_next(ts: float, now: float | None = None) -> str:
    now = time.time() if now is None else now
    if ts == float("inf"):
        return "-"
    left = int(ts - now)
    if left <= 0:
        return "abhi"
    if left < 3600:
        return f"{left // 60}m"
    if left < 86400:
        return f"{left // 3600}h{(left % 3600) // 60:02d}m"
    return f"{left // 86400}d {(left % 86400) // 3600}h"


class RoutineStore:
    """memory/routines.json — insaan bhi edit kar sakta hai."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else store_path()
        self._items: dict[str, Routine] = {}
        self._stamp: tuple[int, int] | None = None
        self.load()

    def _disk_stamp(self) -> tuple[int, int] | None:
        try:
            st = self.path.stat()
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def refresh(self) -> None:
        """Doosri jagah (tool, scheduler, insaan) ne file badli ho to dobara parho.

        Ek hi process mein kai store hote hain — scheduler apna rakhta hai, tool
        har call par naya banata hai. Bina iske naya routine scheduler ko dikhta
        hi nahi jab tak app restart na ho.
        """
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
        items = raw.get("routines") if isinstance(raw, dict) else None
        if isinstance(items, list):
            items = {r.get("name", ""): r for r in items if isinstance(r, dict)}
        for name, d in (items or {}).items():
            if not isinstance(d, dict):
                continue
            d.setdefault("name", name)
            try:
                self._items[str(name)] = Routine.from_dict(d)
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "routines": {n: r.to_dict() for n, r in sorted(self._items.items())}}
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        self._stamp = self._disk_stamp()

    def all(self) -> list[Routine]:
        self.refresh()
        return sorted(self._items.values(), key=lambda r: r.name.lower())

    def get(self, name: str) -> Routine | None:
        if not name:
            return None
        self.refresh()
        low = name.strip().lower()
        for key, r in self._items.items():
            if key.lower() == low:
                return r
        return None

    def add(self, name: str | None, command: str, at: str | None = None,
            every: int | None = None) -> Routine:
        self.refresh()
        command = (command or "").strip()
        if not command:
            raise ValueError("Routine ka command khali hai")
        name = (name or "").strip() or slug(command)
        if name in self._items:
            raise ValueError(f"'{name}' routine pehle se hai (routine_remove se hatao)")
        r = Routine(name=name, command=command, at=at, every=every)
        self._items[name] = r
        self.save()
        return r

    def update(self, name: str, command: str | None = None, at: str | None = None,
               every: int | None = None, enabled: bool | None = None) -> Routine:
        """Phase 14.5: routine edit — command/schedule/enabled badlo (at/every None = schedule na chhero)."""
        r = self.get(name)
        if not r:
            raise ValueError(f"'{name}' routine nahi mila")
        if command is not None:
            cmd = command.strip()
            if not cmd:
                raise ValueError("Routine ka command khali nahi ho sakta")
            r.command = cmd
        if at is not None or every is not None:
            at_s = (at or "").strip()
            ev = int(every) if every not in (None, 0) else None
            if at_s:
                r.at = parse_at(at_s)
                r.every = ev
            elif ev is not None and ev > 0:
                r.at = None
                r.every = ev
            else:
                raise ValueError("Routine ko waqt chahiye: at='09:00' ya every=3600")
        if enabled is not None:
            r.enabled = bool(enabled)
        self.save()
        return r

    def remove(self, name: str) -> Routine:
        r = self.get(name)
        if not r:
            raise ValueError(f"'{name}' routine nahi mila")
        del self._items[r.name]
        self.save()
        return r

    def mark(self, name: str, result: Result) -> Routine:
        r = self.get(name) or self._items[name]
        r.last_run = time.time()
        r.last_ok = result.ok
        r.last_output = (result.output or result.error or "")[:500]
        r.runs += 1
        self.save()
        return r

    def due(self, now: float | None = None) -> list[Routine]:
        return [r for r in self.all() if r.due(now)]


def run_routine(routine: Routine, confirm: Callable | None = None,
                dry_run: bool = False) -> Result:
    """Routine ka command brain+planner se chalao (wahi raasta jo user ka hai)."""
    from brain import make_brain
    from core.memory import safe_memory
    from core.planner import run_plan

    mem = safe_memory()
    if mem:
        try:
            mem.log_turn(f"[routine:{routine.name}] {routine.command}", "routine")
        except Exception:
            pass

    try:
        actions = make_brain().plan(routine.command)
    except Exception as e:  # brain fail ho to routine na mare
        log.exception("Routine %s: brain fail", routine.name)
        return Result.failure(f"Brain fail: {type(e).__name__}: {e}")

    if not actions:
        return Result.failure(f"Samajh nahi aya: {routine.command}")
    return run_plan(actions, confirm=confirm, dry_run=dry_run).as_result()


def run_due(confirm: Callable | None = None, now: float | None = None,
            store: RoutineStore | None = None) -> list[tuple[Routine, Result]]:
    """Jo routines due hain, ek dafa chalao (CLI --due / scheduler)."""
    store = store or RoutineStore()
    out = []
    for routine in store.due(now):
        result = run_routine(routine, confirm=confirm)
        store.mark(routine.name, result)
        out.append((routine, result))
        log.info("Routine %s chala: %s", routine.name, "ok" if result.ok else "fail")
    return out


class Scheduler:
    """Background thread: har `interval` second due routines chalao."""

    def __init__(self, on_result: Callable[[Routine, Result], None] | None = None,
                 interval: float = 20.0, store: RoutineStore | None = None,
                 confirm: Callable | None = None) -> None:
        self.on_result = on_result
        self.interval = max(5.0, float(interval))
        self.store = store or RoutineStore()
        self.confirm = confirm
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="buddy-scheduler", daemon=True)
        self._thread.start()

    @classmethod
    def from_config(cls, on_result: Callable[[Routine, Result], None] | None = None,
                    confirm: Callable | None = None) -> "Scheduler":
        try:
            interval = float(cfg.get("scheduler_interval", 20) or 20)
        except (TypeError, ValueError):
            interval = 20.0
        return cls(on_result=on_result, interval=interval, confirm=confirm)

    def stop(self) -> None:
        self._stop.set()

    def tick(self, now: float | None = None) -> list[tuple[Routine, Result]]:
        """Ek dafa due routines chalao (thread ke bagair bhi test ho sakta hai)."""
        ran = run_due(confirm=self.confirm, now=now, store=self.store)
        if self.on_result:
            for routine, result in ran:
                try:
                    self.on_result(routine, result)
                except Exception:  # callback kharab ho to scheduler na mare
                    log.exception("Scheduler callback fail")
        return ran

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.tick()
            except Exception:
                log.exception("Scheduler tick fail")
