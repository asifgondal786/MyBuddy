"""Project registry tools (Phase 2): list, add, remove, scan, health, start, stop."""
from __future__ import annotations

from core import registry as tool_registry
from core.models import Result, Risk
from core.projects import Project, ProjectRegistry, port_open
from core.registry import register
from safety import policy
from tools.base import Tool, arg


def _reg() -> ProjectRegistry:
    return ProjectRegistry()


def _row(p: Project, running: bool | None = None, name_w: int = 24) -> str:
    kind = f"{p.kind:<8}"
    if p.port:
        port = f"port {p.port} {'up' if port_open(p.port) else 'down'}"
    else:
        port = "-"
    state = "" if running is None else ("RUNNING" if running else "stopped")
    return f"{p.name:<{name_w}}{kind}{port:<16}{state:<9}{p.path}".rstrip()


@register
class ProjectList(Tool):
    name = "project_list"
    description = "Registry ke saare projects (kind, port, path)."
    risk_level = Risk.SAFE
    args_schema = {"tag": arg("str", "Sirf is tag wale")}
    rest_arg = "tag"

    def run(self, tag=None):
        reg = _reg()
        items = reg.all()
        if tag:
            items = [p for p in items if tag.lower() in [t.lower() for t in p.tags]]
        if not items:
            return Result.success("Koi project registry mein nahi. 'project_scan roots=E:\\' chalao.", projects=[])
        procs = _proc_index()
        w = max(len(p.name) for p in items) + 2
        lines = [_row(p, _running(procs, p), w) for p in items]
        return Result.success("\n".join(lines), projects=[p.name for p in items])


def _proc_index() -> dict:
    from core.projects import tracked_processes

    return tracked_processes()


def _running(procs: dict, p: Project) -> bool:
    for info in procs.values():
        if str(info.get("cwd", "")).lower() == p.path.lower():
            return True
    return False


@register
class ProjectAdd(Tool):
    name = "project_add"
    description = "Naya project registry mein daalta hai (kind aur start command khud andaza lagata hai)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "name": arg("str", "Project ka naam", required=True),
        "path": arg("str", "Folder path", required=True),
        "start": arg("str", "Chalane ki command (khali chhoro to khud andaza)"),
        "port": arg("int", "Port (agar server chalna hai)"),
        "url": arg("str", "Local URL, jaise http://localhost:3000"),
        "notes": arg("str", "Yaad rakhne ki baat"),
    }

    def run(self, name, path, start=None, port=None, url="", notes=""):
        try:
            p = _reg().add(name, path, start=start or None, port=port, url=url or "", notes=notes or "")
        except ValueError as e:
            return Result.failure(str(e))
        return Result.success(f"Add ho gaya: {p.name} ({p.kind}) -> {p.path}\nStart: {p.start or '(set nahi)'}",
                              project=p.to_dict())


@register
class ProjectRemove(Tool):
    name = "project_remove"
    description = "Project ko registry se nikalta hai (files ko chhuta nahi)."
    risk_level = Risk.DANGEROUS
    args_schema = {"name": arg("str", "Project ka naam", required=True)}
    rest_arg = "name"

    def run(self, name):
        try:
            p = _reg().remove(name)
        except ValueError as e:
            return Result.failure(str(e))
        return Result.success(f"Registry se nikal diya: {p.name}. Files waise hi hain: {p.path}")


@register
class ProjectScan(Tool):
    name = "project_scan"
    description = "Folders scan kar ke naye projects registry mein add karta hai."
    risk_level = Risk.SAFE
    args_schema = {
        "roots": arg("list", "Folders (comma se alag), default config se"),
        "depth": arg("int", "Kitni gehrai tak", default=3),
        "limit": arg("int", "Zyada se zyada naye projects", default=25),
    }
    rest_arg = "roots"

    def run(self, roots=None, depth=3, limit=25):
        found = _reg().scan(roots=roots or None, depth=depth, limit=limit)
        if not found:
            return Result.success("Kuch naya nahi mila.", found=[])
        lines = [f"+ {p.name:<20} {p.kind:<8} {p.path}" for p in found]
        return Result.success(f"{len(found)} naye project mile:\n" + "\n".join(lines), found=[p.name for p in found])


@register
class ProjectHealth(Tool):
    name = "project_health"
    description = "Har project ka haal: folder, git, port, process."
    risk_level = Risk.SAFE
    args_schema = {"name": arg("str", "Sirf ek project")}
    rest_arg = "name"

    def run(self, name=None):
        try:
            rows = _reg().health(name or None)
        except ValueError as e:
            return Result.failure(str(e))
        if not rows:
            return Result.success("Koi project registry mein nahi.", health=[])
        lines = []
        w = max(len(r["name"]) for r in rows) + 2
        for r in rows:
            flag = "OK  " if not r["problems"] else "WARN"
            bits = [f"{flag} {r['name']:<{w}}", f"{r['kind']:<8}"]
            bits.append(f"port {r['port']} {'up' if r['port_open'] else 'down'}" if r["port"] else "port -")
            if r["git"]:
                bits.append(f"git {r['git']}")
            lines.append(" ".join(bits).rstrip())
            if r["problems"]:
                lines.append(f"{'':<{w + 7}}! {', '.join(r['problems'])}")
        return Result.success("\n".join(lines), health=rows)


@register
class ProjectOpen(Tool):
    name = "project_open"
    description = "Project ka folder explorer mein kholta hai."
    risk_level = Risk.SAFE
    args_schema = {"name": arg("str", "Project ka naam", required=True)}
    rest_arg = "name"

    def run(self, name):
        p = _reg().get(name)
        if not p:
            return Result.failure(f"'{name}' registry mein nahi. 'project_list' dekho.")
        return tool_registry.get("open_folder").run(path=p.path)


@register
class ProjectStart(Tool):
    name = "project_start"
    description = "Project ko uski start command se background mein chalata hai."
    risk_level = Risk.MEDIUM
    args_schema = {
        "name": arg("str", "Project ka naam", required=True),
        "port": arg("int", "Override port"),
    }
    rest_arg = "name"

    def run(self, name, port=None):
        p = _reg().get(name)
        if not p:
            return Result.failure(f"'{name}' registry mein nahi. 'project_list' dekho.")
        if not p.start:
            return Result.failure(f"'{p.name}' ki start command set nahi. 'project_add' se do.")
        why = policy.blocked_reason(p.start)
        if why:
            return Result.failure(f"BLOCKED: {why}")
        return tool_registry.get("process_start").run(
            name=p.name, command=p.start, cwd=p.path, port=port or p.port
        )


@register
class ProjectStop(Tool):
    name = "project_stop"
    description = "Project ka background process band karta hai."
    risk_level = Risk.MEDIUM
    args_schema = {"name": arg("str", "Project ka naam", required=True)}
    rest_arg = "name"

    def run(self, name):
        p = _reg().get(name)
        if not p:
            return Result.failure(f"'{name}' registry mein nahi.")
        return tool_registry.get("process_stop").run(name=p.name)
