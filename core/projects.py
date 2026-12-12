"""Project registry: projects.json, auto-scan, health check.

Ye Phase 2 hai. Buddy ko pata hona chahiye ke is PC par kaunse projects hain,
kaise chalte hain, aur zinda hain ya nahi. Sab kuch local file mein rehta hai.
"""
from __future__ import annotations

import fnmatch
import json
import os
import socket
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from core.config import ROOT, cfg

PROJECTS_FILE = ROOT / "projects" / "projects.json"


def default_path() -> Path:
    """config.json ka 'projects_file' (tests ise badal dete hain)."""
    custom = cfg.get("projects_file")
    if custom:
        p = Path(os.path.expandvars(str(custom))).expanduser()
        return p if p.is_absolute() else ROOT / p
    return PROJECTS_FILE

# Folder dekh kar project ki qism. Pehla match jeet jata hai.
KIND_MARKERS: list[tuple[str, tuple[str, ...]]] = [
    ("flutter", ("pubspec.yaml",)),
    ("node", ("package.json",)),
    ("rust", ("Cargo.toml",)),
    ("go", ("go.mod",)),
    ("dotnet", ("*.csproj", "*.sln", "*.fsproj")),
    ("java", ("pom.xml", "build.gradle", "build.gradle.kts")),
    ("php", ("composer.json",)),
    ("ruby", ("Gemfile",)),
    ("python", ("pyproject.toml", "requirements.txt", "setup.py", "manage.py",
                "main.py", "app.py", "run.py")),
]

# Kind ke hisab se shuruaati command (agar package.json/pubspec se pata na chale).
KIND_START = {
    "flutter": "flutter run -d chrome",
    "node": "npm run dev",
    "rust": "cargo run",
    "go": "go run .",
    "dotnet": "dotnet run",
    "java": "mvn spring-boot:run",
    "php": "php -S 127.0.0.1:8000",
    "ruby": "bundle exec rails server",
    "python": "python main.py",
}

SCAN_SKIP = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".dart_tool",
    "build", "dist", ".idea", ".vscode", ".mypy_cache", ".pytest_cache", "target",
    "backups", "logs", "memory", "workspace",
}


def port_open(port: int | None) -> bool:
    if not port:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", int(port))) == 0


def detect_kind(path: Path) -> str:
    """Folder ke marker files dekh kar kind guess karo."""
    try:
        names = {p.name for p in path.iterdir() if p.is_file()}
    except OSError:
        return "unknown"
    for kind, markers in KIND_MARKERS:
        for m in markers:
            if "*" in m:
                if any(fnmatch.fnmatch(n, m) for n in names):
                    return kind
            elif m in names:
                return kind
    return "unknown"


def guess_start(path: Path, kind: str) -> str:
    """Chalane ki command: package.json / pubspec / main.py se andaza."""
    if kind == "node":
        try:
            pkg = json.loads((path / "package.json").read_text(encoding="utf-8"))
            scripts = pkg.get("scripts") or {}
            for key in ("dev", "start", "serve"):
                if key in scripts:
                    return f"npm run {key}" if key != "start" else "npm start"
        except (OSError, ValueError):
            pass
    if kind == "python":
        for candidate in ("main.py", "app.py", "run.py", "manage.py"):
            if (path / candidate).is_file():
                if candidate == "manage.py":
                    return "python manage.py runserver"
                return f"python {candidate}"
    return KIND_START.get(kind, "")


@dataclass
class Project:
    name: str
    path: str
    kind: str = "unknown"
    start: str = ""
    port: int | None = None
    url: str = ""
    notes: str = ""
    tags: list[str] = field(default_factory=list)
    added: float = field(default_factory=time.time)

    def exists(self) -> bool:
        return Path(self.path).is_dir()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})


class ProjectRegistry:
    """projects.json ka wrapper. Har operation file par foran save karta hai."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else default_path()
        self._items: dict[str, Project] = {}
        self.load()

    # ---------- storage ----------
    def load(self) -> None:
        self._items = {}
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            return
        if isinstance(raw, list):  # purana format
            raw = {"projects": {p.get("name", ""): p for p in raw if isinstance(p, dict)}}
        items = raw.get("projects") or {}
        if isinstance(items, list):
            items = {p.get("name", ""): p for p in items if isinstance(p, dict)}
        for name, d in items.items():
            if not isinstance(d, dict):
                continue
            d.setdefault("name", name)
            try:
                self._items[str(name)] = Project.from_dict(d)
            except TypeError:
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "projects": {n: p.to_dict() for n, p in sorted(self._items.items())}}
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---------- read ----------
    def all(self) -> list[Project]:
        return sorted(self._items.values(), key=lambda p: p.name.lower())

    def names(self) -> list[str]:
        return [p.name for p in self.all()]

    def get(self, name: str) -> Project | None:
        if not name:
            return None
        low = name.strip().lower()
        for key, p in self._items.items():
            if key.lower() == low:
                return p
        # thora sa galat likha ho to bhi mil jaye
        import difflib

        close = difflib.get_close_matches(low, [k.lower() for k in self._items], n=1, cutoff=0.7)
        return self._items.get(close[0]) if close else None

    # ---------- write ----------
    def add(self, name: str, path: str, kind: str | None = None, start: str | None = None,
            port: int | None = None, url: str = "", notes: str = "", tags: list[str] | None = None) -> Project:
        name = (name or "").strip()
        if not name:
            raise ValueError("Project ka naam khali hai")
        if name in self._items:
            raise ValueError(f"'{name}' pehle se registry mein hai")
        p = Path(os.path.expandvars(path)).expanduser()
        if not p.is_absolute():
            p = cfg.workdir / p
        p = p.resolve()
        if not p.is_dir():
            raise ValueError(f"Folder nahi mila: {p}")
        kind = kind or detect_kind(p)
        proj = Project(
            name=name, path=str(p), kind=kind,
            start=(start if start is not None else guess_start(p, kind)),
            port=port, url=url, notes=notes, tags=list(tags or []),
        )
        self._items[name] = proj
        self.save()
        return proj

    def update(self, name: str, **fields) -> Project:
        proj = self.get(name)
        if not proj:
            raise ValueError(f"'{name}' registry mein nahi")
        for k, v in fields.items():
            if v is not None and hasattr(proj, k):
                setattr(proj, k, v)
        self.save()
        return proj

    def remove(self, name: str) -> Project:
        proj = self.get(name)
        if not proj:
            raise ValueError(f"'{name}' registry mein nahi")
        del self._items[proj.name]
        self.save()
        return proj

    # ---------- scan ----------
    def scan(self, roots: list[str] | None = None, depth: int = 3, limit: int = 50) -> list[Project]:
        """Roots ke andar project folders dhoondo. Sirf naye add hote hain."""
        if not roots:
            roots = list(cfg.get("project_scan_roots") or []) or [str(cfg.workdir)]
        known = {os.path.normcase(p.path) for p in self.all()}
        found: list[Project] = []
        for root in roots:
            base = Path(os.path.expandvars(root)).expanduser()
            if not base.is_absolute():
                base = ROOT / base
            base = base.resolve()
            if not base.is_dir():
                continue
            for dirpath, dirnames, _files in os.walk(base):
                here = Path(dirpath)
                level = len(here.relative_to(base).parts)
                dirnames[:] = sorted(d for d in dirnames if d not in SCAN_SKIP and not d.startswith("."))
                if level > 0 and detect_kind(here) != "unknown":
                    if os.path.normcase(str(here)) in known:
                        dirnames[:] = []
                        continue
                    name = self._free_name(here.name)
                    proj = Project(name=name, path=str(here), kind=detect_kind(here))
                    proj.start = guess_start(here, proj.kind)
                    self._items[name] = proj
                    known.add(os.path.normcase(str(here)))
                    found.append(proj)
                    dirnames[:] = []  # project ke andar dobara na jao
                    if len(found) >= limit:
                        break
                if level >= depth:
                    dirnames[:] = []
            if len(found) >= limit:
                break
        if found:
            self.save()
        return found

    def _free_name(self, base: str) -> str:
        name = base or "project"
        if name not in self._items:
            return name
        i = 2
        while f"{name}-{i}" in self._items:
            i += 1
        return f"{name}-{i}"

    # ---------- health ----------
    def health(self, name: str | None = None) -> list[dict]:
        targets = [self.get(name)] if name else self.all()
        if name and not targets[0]:
            raise ValueError(f"'{name}' registry mein nahi")
        procs = tracked_processes()
        rows = []
        for p in targets:
            assert p is not None
            exists = p.exists()
            row = {
                "name": p.name,
                "path": p.path,
                "kind": p.kind,
                "exists": exists,
                "port": p.port,
                "port_open": port_open(p.port),
                "running": None,
                "git": "",
                "problems": [],
            }
            if not exists:
                row["problems"].append("folder missing")
            for info in procs.values():
                if os.path.normcase(info.get("cwd", "")) == os.path.normcase(p.path):
                    row["running"] = bool(info.get("pid"))
                    break
            if exists:
                row["git"] = _git_summary(Path(p.path))
            if p.port and not row["port_open"]:
                row["problems"].append(f"port {p.port} band")
            rows.append(row)
        return rows


def tracked_processes() -> dict:
    """memory/processes.json se chalte hue processes (process tools ka state)."""
    try:
        return json.loads((cfg.data_dir / "processes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _git_summary(path: Path) -> str:
    """'main +3' jaisa chhota sa git haal. Git na ho to khali."""
    if not (path / ".git").exists():
        return ""
    try:
        branch = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain"],
            capture_output=True, text=True, timeout=5,
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return ""
    return f"{branch or '?'} +{len(dirty)}" if dirty else (branch or "")


def registry() -> ProjectRegistry:
    return ProjectRegistry()
