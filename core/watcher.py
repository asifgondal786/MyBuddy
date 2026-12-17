"""File watcher (Phase 14.5): 'file badle to tests chalao' — debounced, project-scoped, safe-only.

Default OFF (`watcher.enabled: false`). Watchdog optional (installed ho to events, warna polling).
Har rule ek project + pattern + safe command hai. Debounce ke baad hi chalta hai; dangerous/risky
command add hi nahi hota (jobs.classify) aur run ke waqt dobara check hota hai. Kill switch /
paused guard ho to kuch nahi chalta. Koi file modify nahi karta — sirf command chalata hai.
"""
from __future__ import annotations

import fnmatch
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
from core.models import Result

log = logging.getLogger("jarvis.watcher")

DEFAULTS: dict[str, Any] = {"enabled": False, "debounce_ms": 800, "poll_seconds": 2.0,
                            "rules_file": "memory/watch_rules.json", "max_runs_per_min": 6}
IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".dart_tool", "build",
               "dist", ".idea", ".mypy_cache", "coverage", ".next", "target", ".pytest_cache"}
IGNORE_SUFFIXES = (".pyc", ".pyo", ".log", ".tmp", ".swp", ".swo", ".lock", ".db", ".sqlite", ".png",
                   ".jpg", ".jpeg", ".gif", ".zip", ".exe", ".dll", ".so", ".class", ".jar", ".map")
MAX_FILES = 3000
MAX_PATTERNS = 8


def watcher_config() -> dict[str, Any]:
    c = dict(DEFAULTS)
    raw = cfg.get("watcher")
    if isinstance(raw, dict):
        c.update({k: v for k, v in raw.items() if k in DEFAULTS})
    c["enabled"] = bool(c.get("enabled", False))
    for key, lo, hi, default in (("debounce_ms", 50, 10000, 800), ("poll_seconds", 0.5, 60.0, 2.0),
                                 ("max_runs_per_min", 1, 60, 6)):
        try:
            c[key] = float(c.get(key)) if key != "max_runs_per_min" else int(c.get(key))
        except (TypeError, ValueError):
            c[key] = default
        c[key] = max(lo, min(hi, c[key]))
    c["rules_file"] = str(c.get("rules_file") or DEFAULTS["rules_file"]).strip() or DEFAULTS["rules_file"]
    return c


def rules_path() -> Path:
    raw = watcher_config()["rules_file"]
    p = Path(os.path.expandvars(raw)).expanduser()
    return p if p.is_absolute() else ROOT / p


def _patterns(raw: str) -> list[str]:
    pats = [p.strip() for p in re.split(r"[,\s]+", str(raw or "").strip()) if p.strip()]
    return pats[:MAX_PATTERNS] or ["*"]


def ignored_path(path: str | Path) -> bool:
    p = Path(path)
    if any(part.lower() in IGNORE_DIRS for part in p.parts):
        return True
    name = p.name.lower()
    return name.startswith("~$") or name.endswith(IGNORE_SUFFIXES)


def _norm(p: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def matches(rule: "WatchRule", path: str | Path) -> bool:
    """Path is rule ke project ke andar hai, ignore nahi, aur pattern match karta hai?"""
    if ignored_path(path):
        return False
    proj = _norm(rule.project)
    full = _norm(path)
    if not (full == proj or full.startswith(proj + os.sep)):
        return False
    rel = os.path.relpath(full, proj).replace("\\", "/")
    base = os.path.basename(full)
    for pat in _patterns(rule.pattern):
        if pat in ("*", "**", "**/*"):
            return True
        if fnmatch.fnmatch(rel.lower(), pat.lower()) or fnmatch.fnmatch(base.lower(), pat.lower()):
            return True
    return False


@dataclass
class WatchRule:
    id: str
    project: str
    command: str
    pattern: str = "*"
    debounce_ms: int = 0          # 0 = watcher.debounce_ms
    enabled: bool = True
    created: float = field(default_factory=time.time)
    last_run: float = 0.0
    last_ok: bool | None = None
    last_output: str = ""
    runs: int = 0

    def __post_init__(self) -> None:
        self.pattern = " ".join(_patterns(self.pattern))
        self.debounce_ms = int(self.debounce_ms or 0)
        if self.debounce_ms and not (50 <= self.debounce_ms <= 60000):
            raise ValueError("debounce_ms 50 se 60000 ke darmiyan ho")

    def debounce_seconds(self) -> float:
        ms = self.debounce_ms or watcher_config()["debounce_ms"]
        return float(ms) / 1000.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "WatchRule":
        known = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})


def _slug(text: str, words: int = 3) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", (text or "").lower())[:words]) or "watch"


def resolve_project(project: str) -> Path | None:
    """Registered project ka naam ya folder path -> Path (maujood ho to)."""
    raw = str(project or "").strip().strip('"')
    if not raw:
        return None
    p = Path(os.path.expandvars(raw)).expanduser()
    if not p.is_absolute():
        p = ROOT / p
    if p.is_dir():
        return p.resolve()
    try:
        from core.projects import registry

        proj = registry().get(raw)
        if proj and Path(proj.path).is_dir():
            return Path(proj.path).resolve()
    except Exception:
        pass
    return None


class WatchStore:
    """memory/watch_rules.json — insaan bhi edit kar sakta hai."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else rules_path()
        self._items: dict[str, WatchRule] = {}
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
        items = raw.get("rules") if isinstance(raw, dict) else None
        if isinstance(items, list):
            items = {str(r.get("id", "")): r for r in items if isinstance(r, dict)}
        for rid, d in (items or {}).items():
            if not isinstance(d, dict):
                continue
            d.setdefault("id", rid)
            try:
                self._items[str(rid)] = WatchRule.from_dict(d)
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "rules": {k: r.to_dict() for k, r in sorted(self._items.items())}}
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        self._stamp = self._disk_stamp()

    def all(self) -> list[WatchRule]:
        self.refresh()
        return sorted(self._items.values(), key=lambda r: r.id.lower())

    def get(self, rid: str) -> WatchRule | None:
        self.refresh()
        return self._items.get((rid or "").strip().lower()) or self._items.get(rid or "")

    def add(self, project: str, command: str, pattern: str = "*", debounce_ms: int = 0,
            name: str | None = None) -> WatchRule:
        from core import jobs

        self.refresh()
        path = resolve_project(project)
        if path is None:
            raise ValueError(f"Project nahi mila: {project!r} — registered project ka naam ya folder path do.")
        command = (command or "").strip()
        if not command:
            raise ValueError("Watch rule ka command khali hai")
        cls = jobs.classify(command)
        if not cls["ok"]:
            raise ValueError(cls["error"])
        if cls["risky"]:
            raise jobs.PolicyError(
                f"Risky kaam ({', '.join(cls['tools'])}) file-change par automatically nahi chalta. "
                "Safe kaam do (jaise 'tests chalao', 'projects health', 'subah ka brief').")
        rid = ((name or "").strip() or _slug(f"{path.name} {command}")).lower()
        if rid in self._items:
            raise ValueError(f"'{rid}' watch rule pehle se hai (watch_remove se hatao)")
        rule = WatchRule(id=rid, project=str(path), command=command, pattern=pattern or "*",
                         debounce_ms=int(debounce_ms or 0))
        self._items[rid] = rule
        self.save()
        return rule

    def remove(self, rid: str) -> WatchRule:
        r = self.get(rid)
        if not r:
            raise ValueError(f"'{rid}' watch rule nahi mila")
        del self._items[r.id]
        self.save()
        return r

    def mark(self, rid: str, result: Result) -> WatchRule:
        r = self.get(rid) or self._items[rid]
        r.last_run = time.time()
        r.last_ok = result.ok
        r.last_output = (result.output or result.error or "")[:400]
        r.runs += 1
        self.save()
        return r


def _has_watchdog() -> bool:
    try:
        import watchdog.observers  # noqa: F401

        return True
    except Exception:
        return False


def _default_kill() -> bool:
    from core import jobs

    return jobs.kill_active()


def scan_snapshot(project: str, rule: WatchRule | None = None) -> dict[str, int]:
    """{path: mtime_ns} — project ke andar matching files (ignore dirs skip, cap MAX_FILES)."""
    out: dict[str, int] = {}
    root = Path(project)
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in IGNORE_DIRS]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            if rule is not None and not matches(rule, full):
                continue
            try:
                out[_norm(full)] = os.stat(full).st_mtime_ns
            except OSError:
                continue
            if len(out) >= MAX_FILES:
                return out
    return out


class Watcher:
    """Debounce + run engine. `record_change`/`tick` pure hain (tests), `start` background mein chalata hai."""

    def __init__(self, on_run: Callable[[WatchRule, Result], None] | None = None,
                 store: WatchStore | None = None, kill_fn: Callable[[], bool] | None = None,
                 now_fn: Callable[[], float] | None = None, scan_fn: Callable | None = None,
                 watchdog_factory: Callable | None = None) -> None:
        self.on_run = on_run
        self.store = store or WatchStore()
        self.kill_fn = kill_fn or _default_kill
        self.now_fn = now_fn or time.time
        self.scan_fn = scan_fn or scan_snapshot
        self.watchdog_factory = watchdog_factory
        self._pending: dict[str, float] = {}
        self._runs: list[float] = []
        self._snapshots: dict[str, dict[str, int]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._observer: Any = None
        self.last_error = ""
        self.running = False

    # ------------------------------------------------------------ pure logic
    def record_change(self, path: str | Path, now: float | None = None) -> list[str]:
        """File badli — matching enabled rules ke liye debounce timer (re)start karo."""
        t = self.now_fn() if now is None else float(now)
        touched: list[str] = []
        for rule in self.store.all():
            if rule.enabled and matches(rule, path):
                self._pending[rule.id] = max(t, self._pending.get(rule.id, 0.0))
                touched.append(rule.id)
        return touched

    def due_rules(self, now: float | None = None) -> list[WatchRule]:
        """Jin rules ka debounce poora ho gaya."""
        t = self.now_fn() if now is None else float(now)
        out: list[WatchRule] = []
        for rid, last in list(self._pending.items()):
            rule = self.store.get(rid)
            if rule is None or not rule.enabled:
                self._pending.pop(rid, None)
                continue
            if t - last >= rule.debounce_seconds():
                self._pending.pop(rid, None)
                out.append(rule)
        return out

    def _run_rule(self, rule: WatchRule) -> Result:
        from brain import make_brain
        from core import jobs
        from core.planner import run_plan

        cls = jobs.classify(rule.command)
        if not cls["ok"]:
            return Result.failure(cls["error"])
        if cls["risky"]:
            return Result.failure("Risky kaam watcher mein automatically nahi chalta.")
        actions = make_brain().plan(rule.command)
        return run_plan(actions, confirm=None).as_result()

    def tick(self, now: float | None = None) -> list[tuple[WatchRule, Result]]:
        """Debounce poora hone par rules chalao. Kill switch ho to kuch nahi (pending saaf)."""
        t = self.now_fn() if now is None else float(now)
        if self.kill_fn():
            self._pending.clear()
            return []
        cfgd = watcher_config()
        self._runs = [x for x in self._runs if t - x < 60.0]
        ran: list[tuple[WatchRule, Result]] = []
        for rule in self.due_rules(t):
            if len(self._runs) >= int(cfgd["max_runs_per_min"]):
                break
            res = self._run_rule(rule)
            self._runs.append(t)
            self.store.mark(rule.id, res)
            ran.append((rule, res))
            if self.on_run:
                try:
                    self.on_run(rule, res)
                except Exception:
                    log.exception("Watcher callback fail")
        return ran

    # ------------------------------------------------------------ polling / watchdog
    def _poll_once(self, now: float | None = None) -> list[str]:
        """Snapshot compare: nayi badli files par record_change."""
        touched: list[str] = []
        for rule in self.store.all():
            if not rule.enabled:
                continue
            snap = self.scan_fn(rule.project, rule)
            prev = self._snapshots.get(rule.id)
            self._snapshots[rule.id] = snap
            if prev is None:
                continue
            for path, mtime in snap.items():
                if prev.get(path) != mtime:
                    touched.extend(self.record_change(path, now))
        return touched

    def start(self) -> bool:
        """Config enabled ho to background watcher chalao. Warna False."""
        cfgd = watcher_config()
        if not cfgd["enabled"]:
            return False
        if self.running:
            return True
        self._stop.clear()
        self.running = True
        self.last_error = ""
        self._snapshots = {}
        self._pending = {}
        for rule in self.store.all():
            if rule.enabled:
                self._snapshots[rule.id] = self.scan_fn(rule.project, rule)
        use_wd = self.watchdog_factory is not None or _has_watchdog()
        if use_wd:
            try:
                self._start_watchdog()
            except Exception as e:  # watchdog fail ho to polling par gir jao
                self.last_error = f"watchdog fail: {type(e).__name__}: {e}"
                self._observer = None
        self._thread = threading.Thread(target=self._loop, name="buddy-watcher", daemon=True)
        self._thread.start()
        return True

    def _start_watchdog(self) -> None:
        if self.watchdog_factory is not None:
            handler = self.watchdog_factory(self._on_fs_event)
            for project in sorted({r.project for r in self.store.all() if r.enabled}):
                handler.schedule(project)
            handler.start()
            self._observer = handler
            return
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer

        watcher = self

        class _H(FileSystemEventHandler):
            def on_modified(self, event):
                if not getattr(event, "is_directory", False):
                    watcher._on_fs_event(str(getattr(event, "src_path", "")))

            def on_created(self, event):
                self.on_modified(event)

        obs = Observer()
        for project in sorted({r.project for r in self.store.all() if r.enabled}):
            obs.schedule(_H(), project, recursive=True)
        obs.daemon = True
        obs.start()
        self._observer = obs

    def _on_fs_event(self, path: str) -> None:
        if path:
            self.record_change(path)

    def _loop(self) -> None:
        cfgd = watcher_config()
        poll = float(cfgd["poll_seconds"])
        while not self._stop.wait(min(0.5, poll)):
            try:
                if not watcher_config()["enabled"]:
                    continue
                if self._observer is None:
                    self._poll_once()
                self.tick()
            except Exception:
                self.last_error = "watcher loop error"
                log.exception("Watcher tick fail")

    def stop(self) -> None:
        self._stop.set()
        obs = self._observer
        self._observer = None
        if obs is not None:
            try:
                obs.stop()
            except Exception:
                pass
            try:
                obs.join(timeout=1.0)
            except Exception:
                pass
        th = self._thread
        self._thread = None
        if th is not None and th.is_alive():
            th.join(timeout=1.5)
        self.running = False

    def status(self) -> dict[str, Any]:
        rules = self.store.all()
        return {"enabled": watcher_config()["enabled"], "running": self.running,
                "watchdog": self.watchdog_factory is not None or _has_watchdog(),
                "rules": len(rules), "enabled_rules": sum(1 for r in rules if r.enabled),
                "pending": len(self._pending), "kill": bool(self.kill_fn()),
                "debounce_ms": watcher_config()["debounce_ms"], "last_error": self.last_error}
