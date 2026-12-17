"""Dev environment doctor (Phase 14.5): versions, PATH, venvs, ports, disk, env names, VS Code extensions.

Sirf report deta hai aur suggestions — kuch bhi apply/install/change nahi karta.
Secrets: env vars ke sirf NAAM (values kabhi nahi), VS Code extensions ke sirf naam.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from core.config import ROOT, cfg

TOOLS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("python", ()),
    ("pip", ()),
    ("flutter", ("flutter", "--version")),
    ("dart", ("dart", "--version")),
    ("node", ("node", "--version")),
    ("npm", ("npm", "--version")),
    ("git", ("git", "--version")),
    ("java", ("java", "-version")),
    ("code", ("code", "--version")),
)
INSTALL_HINT = {
    "flutter": "flutter.dev se install karke PATH mein add karo",
    "dart": "Flutter ke saath aata hai (ya dart.dev)",
    "node": "nodejs.org se LTS install karo",
    "npm": "Node ke saath aata hai",
    "git": "git-scm.com se install karo",
    "java": "JDK 17+ install karo (adoptium.net)",
    "code": "VS Code install karo (code.visualstudio.com)",
    "python": "python.org se Python 3.11+ install karo",
    "pip": "python -m ensurepip chalao",
}
ENV_NAME_RX = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
ENV_FILES = (".env.example", ".env.sample", ".env.template", ".env.dist")
IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".dart_tool", "build", "dist"}
MAX_LISTEN = 30
MAX_EXTS = 80
LOW_DISK_GB = 5.0


def _first_line(text: str) -> str:
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s:
            return s[:90]
    return ""


def _default_runner(cmd: list[str], timeout: float = 6.0) -> tuple[int, str]:
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return int(cp.returncode), ((cp.stdout or "") + "\n" + (cp.stderr or "")).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return -1, f"{type(e).__name__}: {e}"


def tool_versions(runner: Callable[..., tuple[int, str]] | None = None) -> dict[str, dict[str, Any]]:
    """Har tool: found?, version (pehli line), path. Runner injectable (tests)."""
    run = runner or _default_runner
    out: dict[str, dict[str, Any]] = {}
    for name, cmd in TOOLS:
        if name == "python":
            argv, path = [sys.executable, "--version"], sys.executable
        elif name == "pip":
            argv, path = [sys.executable, "-m", "pip", "--version"], sys.executable
        else:
            exe = shutil.which(cmd[0])
            argv, path = (list(cmd), exe) if exe else (list(cmd), "")
        if not path:
            out[name] = {"found": False, "version": "", "path": ""}
            continue
        rc, text = run(argv)
        if rc < 0:  # runner exception (stub toota hua / permission) — tool maujood nahi
            out[name] = {"found": False, "version": "", "path": path or ""}
            continue
        out[name] = {"found": True, "version": _first_line(text) if rc == 0 or text else "", "path": path or ""}
    return out


def path_report(env_path: str | None = None) -> dict[str, Any]:
    """PATH entries: missing dirs, duplicates, khali entries."""
    raw = os.environ.get("PATH", "") if env_path is None else env_path
    entries = [e.strip().strip('"') for e in str(raw).split(os.pathsep)]
    nonempty = [e for e in entries if e]
    missing = [e for e in nonempty if not os.path.isdir(e)]
    seen: set[str] = set()
    dupes: list[str] = []
    for e in nonempty:
        key = os.path.normcase(e.rstrip("\\/"))
        if key in seen and e not in dupes:
            dupes.append(e)
        seen.add(key)
    issues = []
    if len(nonempty) != len(entries):
        issues.append(f"PATH mein {len(entries) - len(nonempty)} khali entry")
    if missing:
        issues.append(f"{len(missing)} PATH folder maujood nahi")
    if dupes:
        issues.append(f"{len(dupes)} duplicate PATH entry")
    if not nonempty:
        issues.append("PATH khali hai")
    return {"count": len(nonempty), "missing": missing[:8], "duplicates": dupes[:8], "issues": issues}


def _project_paths(projects: list[str] | None = None) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    if projects is not None:
        for item in projects:
            p = Path(item)
            out.append((p.name or str(item), p))
        return out
    try:
        from core.projects import registry

        for proj in registry().all():
            out.append((proj.name, Path(proj.path)))
    except Exception:
        pass
    return out


def venv_report(projects: list[str] | None = None, env: dict | None = None) -> dict[str, Any]:
    """Active venv + projects mein .venv/venv/env folders."""
    e = os.environ if env is None else env
    active = sys.prefix != sys.base_prefix
    found = []
    for name, p in _project_paths(projects):
        for sub in (".venv", "venv", "env"):
            cand = p / sub
            if (cand / "pyvenv.cfg").is_file():
                found.append({"project": name, "path": str(cand), "python": str(cand / "Scripts" / "python.exe")
                              if os.name == "nt" else str(cand / "bin" / "python")})
                break
    issues = []
    if not active:
        issues.append("venv active nahi hai — project ka .venv activate karo")
    for f in found:
        if not Path(f["python"]).is_file():
            issues.append(f"{f['project']}: venv ka python nahi mila ({f['path']})")
    return {"active": active, "prefix": sys.prefix, "virtual_env": str(e.get("VIRTUAL_ENV") or ""),
            "found": found, "issues": issues}


def ports_report(psutil_mod: Any = None, tracked: dict | None = None,
                 alive_fn: Callable[[Any], bool] | None = None) -> dict[str, Any]:
    """Listening TCP ports (psutil optional) + Buddy ke tracked processes."""
    mod = psutil_mod
    if mod is None:
        try:
            import psutil as mod  # type: ignore[no-redef]
        except ImportError:
            mod = None
    listening: list[dict[str, Any]] = []
    available = False
    if mod is not None:
        try:
            for c in mod.net_connections(kind="tcp"):
                if str(getattr(c, "status", "")).upper() != "LISTEN" or not getattr(c, "laddr", None):
                    continue
                pid = getattr(c, "pid", None) or 0
                name = ""
                try:
                    name = mod.Process(pid).name() if pid else ""
                except Exception:
                    name = ""
                if any(x["port"] == int(c.laddr.port) and x["pid"] == int(pid) for x in listening):
                    continue
                listening.append({"port": int(c.laddr.port), "pid": int(pid), "name": name or "?"})
            listening.sort(key=lambda x: x["port"])
            listening = listening[:MAX_LISTEN]
            available = True
        except Exception:
            listening, available = [], False
    if tracked is None:
        try:
            from tools.process import _load

            tracked = _load()
        except Exception:
            tracked = {}
    tr = []
    for name, info in (tracked or {}).items():
        if not isinstance(info, dict):
            continue
        alive = bool(alive_fn(info.get("pid"))) if alive_fn else False
        tr.append({"name": str(name), "pid": int(info.get("pid") or 0), "port": info.get("port"),
                   "alive": alive})
    return {"available": available, "listening": listening, "tracked": tr}


def disk_report(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else ROOT
    try:
        du = shutil.disk_usage(str(p))
    except OSError as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    total_gb = round(du.total / 1024 ** 3, 1)
    free_gb = round(du.free / 1024 ** 3, 1)
    used_pct = round((du.used / du.total) * 100, 1) if du.total else 0.0
    return {"ok": True, "path": str(p), "total_gb": total_gb, "free_gb": free_gb, "used_pct": used_pct,
            "low": free_gb < LOW_DISK_GB or used_pct >= 90.0}


def _env_names(p: Path) -> list[str]:
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    names = []
    for line in text.splitlines()[:500]:
        if line.lstrip().startswith("#"):
            continue
        m = ENV_NAME_RX.match(line)
        if m and m.group(1) not in names:
            names.append(m.group(1))
    return names


def env_names_report(projects: list[str] | None = None, env: dict | None = None) -> dict[str, Any]:
    """Projects ke .env.example se zaroori env vars ke NAAM; jo os.environ mein nahi hain wo missing."""
    e = os.environ if env is None else env
    checked, missing, required = [], {}, 0
    for name, p in _project_paths(projects):
        if not p.is_dir():
            continue
        for fn in ENV_FILES:
            f = p / fn
            if not f.is_file():
                continue
            names = _env_names(f)
            if names:
                checked.append(name)
                required += len(names)
                miss = [n for n in names if n not in e]
                if miss:
                    missing[name] = miss
            break
    return {"checked": checked, "required": required, "missing": missing,
            "missing_count": sum(len(v) for v in missing.values())}


def vscode_extensions_report(home: str | Path | None = None) -> dict[str, Any]:
    """~/.vscode/extensions ke folder names (sirf naam, version/platform hata kar)."""
    base = (Path(home) / ".vscode" / "extensions") if home else (
        Path(os.path.expanduser("~")) / ".vscode" / "extensions")
    names: list[str] = []
    if base.is_dir():
        try:
            for entry in sorted(base.iterdir()):
                if not entry.is_dir():
                    continue
                nm = re.sub(r"-\d+\.\d+\.\d+.*$", "", entry.name)
                if nm and nm not in names:
                    names.append(nm)
        except OSError:
            names = []
    return {"dir": str(base), "found": base.is_dir(), "names": names[:MAX_EXTS], "count": len(names)}


def suggestions(rep: dict[str, Any]) -> list[str]:
    out: list[str] = []
    tools = rep.get("tools") or {}
    for name, info in tools.items():
        if not info.get("found"):
            out.append(f"{name} nahi mila — {INSTALL_HINT.get(name, 'PATH mein add karo')}.")
    for issue in (rep.get("path") or {}).get("issues") or []:
        out.append(f"PATH: {issue} — clean karo.")
    for issue in (rep.get("venv") or {}).get("issues") or []:
        out.append(f"venv: {issue}.")
    disk = rep.get("disk") or {}
    if disk.get("ok") and disk.get("low"):
        out.append(f"Disk space kam hai: {disk.get('free_gb')} GB free ({disk.get('used_pct')}% used).")
    envr = rep.get("env") or {}
    if envr.get("missing_count"):
        for proj, names in (envr.get("missing") or {}).items():
            out.append(f"{proj}: {len(names)} env var missing ({', '.join(names[:6])}) — .env mein naam add karo "
                       "(values Buddy ko mat bhejo).")
    ports = rep.get("ports") or {}
    for t in ports.get("tracked") or []:
        if t.get("alive"):
            out.append(f"Port/service chal raha hai: {t['name']} (PID {t['pid']}"
                       + (f", :{t['port']}" if t.get("port") else "") + ").")
    if not ports.get("available"):
        out.append("psutil optional nahi hai — listening ports list adhoori hai (`pip install psutil`).")
    return out


def dev_env_report(sections: list[str] | None = None, *, runner=None, env_path=None,
                   projects=None, env=None, disk_path=None, psutil_mod=None, tracked=None,
                   alive_fn=None, home=None, tools: bool = True) -> dict[str, Any]:
    """Poora report. Tests DI se fake dete hain (koi asli tool/network nahi)."""
    want = [s.strip().lower() for s in (sections or []) if str(s).strip()]
    all_secs = ("tools", "path", "venv", "ports", "disk", "env", "extensions")
    want = want or list(all_secs)
    rep: dict[str, Any] = {"ok": True, "sections": [s for s in all_secs if s in want]}
    if "tools" in want and tools:
        rep["tools"] = tool_versions(runner)
    if "path" in want:
        rep["path"] = path_report(env_path)
    if "venv" in want:
        rep["venv"] = venv_report(projects, env)
    if "ports" in want:
        rep["ports"] = ports_report(psutil_mod, tracked, alive_fn)
    if "disk" in want:
        rep["disk"] = disk_report(disk_path)
    if "env" in want:
        rep["env"] = env_names_report(projects, env)
    if "extensions" in want:
        rep["extensions"] = vscode_extensions_report(home)
    rep["suggestions"] = suggestions(rep)
    return rep


def report_text(rep: dict[str, Any]) -> str:
    """Roman Urdu output lines (sections ke hisab se)."""
    lines: list[str] = ["Dev environment doctor (sirf report — kuch apply nahi hota)"]
    secs = rep.get("sections") or []
    tools = rep.get("tools")
    if tools:
        lines.append("Tools:")
        for name, info in tools.items():
            lines.append(f"  - {name:<7} " + (f"{info['version']}" if info.get("found") else "NAHI MILA"))
    if "path" in secs and rep.get("path"):
        p = rep["path"]
        lines.append(f"PATH: {p['count']} entries" + (" — " + "; ".join(p["issues"]) if p["issues"] else " — theek"))
        for m in p["missing"]:
            lines.append(f"  missing: {m}")
        for d in p["duplicates"]:
            lines.append(f"  duplicate: {d}")
    if "venv" in secs and rep.get("venv"):
        v = rep["venv"]
        lines.append(f"Venv: {'active' if v['active'] else 'active NAHI'}"
                     + (f" ({v['virtual_env']})" if v.get("virtual_env") else "")
                     + f" | projects mein {len(v['found'])} venv mile")
        for f in v["found"]:
            lines.append(f"  - {f['project']}: {f['path']}")
    if "ports" in secs and rep.get("ports"):
        pr = rep["ports"]
        lines.append(f"Ports: listening {len(pr['listening'])}"
                     + ("" if pr["available"] else " (psutil optional nahi — sirf tracked)") +
                     f" | Buddy tracked: {sum(1 for t in pr['tracked'] if t['alive'])} chal rahe")
        for c in pr["listening"][:12]:
            lines.append(f"  :{c['port']:<6} PID {c['pid']:<6} {c['name']}")
        for t in pr["tracked"]:
            if t["alive"]:
                lines.append(f"  tracked: {t['name']} PID {t['pid']}" + (f" :{t['port']}" if t.get("port") else ""))
    if "disk" in secs and rep.get("disk"):
        d = rep["disk"]
        if d.get("ok"):
            lines.append(f"Disk: {d['free_gb']} GB free / {d['total_gb']} GB ({d['used_pct']}% used)"
                         + ("  [!] KAM" if d.get("low") else ""))
        else:
            lines.append(f"Disk: check nahi hua — {d.get('error')}")
    if "env" in secs and rep.get("env"):
        e = rep["env"]
        lines.append(f"Env names: {len(e['checked'])} project(s) ke .env.example check kiye, "
                     f"{e['required']} naam, {e['missing_count']} missing (sirf naam)")
        for proj, names in (e.get("missing") or {}).items():
            lines.append(f"  - {proj}: {', '.join(names[:10])}")
    if "extensions" in secs and rep.get("extensions"):
        x = rep["extensions"]
        lines.append(f"VS Code extensions: {x['count']} mile (sirf naam)"
                     + ("" if x["found"] else f" — folder nahi mila: {x['dir']}"))
        if x["names"]:
            lines.append("  " + ", ".join(x["names"][:12]) + (" ..." if x["count"] > 12 else ""))
    sug = rep.get("suggestions") or []
    if sug:
        lines.append("Suggestions (kuch khud apply nahi hoga):")
        for s in sug[:12]:
            lines.append(f"  - {s}")
    else:
        lines.append("Suggestions: sab theek lag raha hai.")
    return "\n".join(lines)
