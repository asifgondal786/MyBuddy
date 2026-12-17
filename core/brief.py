"""Morning brief (Phase 14.5): 'subah ka brief' — ek nazar mein din ka haal.

Per project: uncommitted git changes, last failing tests (fix loop / routines), running services;
saath mein open ledger items aur index status. Sab read-only; koi command nahi chalata.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from core.config import ROOT, cfg
from core.redact import redact

DEFAULTS: dict[str, Any] = {"projects": [], "include": ["projects", "services", "ledger", "index"]}
SECTIONS = ("projects", "services", "ledger", "index")
MAX_PROJECTS = 12
GIT_TIMEOUT = 5.0


def brief_config() -> dict[str, Any]:
    c = dict(DEFAULTS)
    raw = cfg.get("morning_brief")
    if isinstance(raw, dict):
        c.update({k: v for k, v in raw.items() if k in DEFAULTS})
    projs = c.get("projects")
    if isinstance(projs, str):
        projs = [x.strip() for x in projs.split(",") if x.strip()]
    c["projects"] = [str(x).strip() for x in projs if str(x).strip()] if isinstance(projs, (list, tuple)) else []
    inc = c.get("include")
    if isinstance(inc, str):
        inc = [x.strip() for x in inc.split(",") if x.strip()]
    if not isinstance(inc, (list, tuple)) or not inc:
        inc = list(DEFAULTS["include"])
    want = [str(x).strip().lower() for x in inc]
    c["include"] = [s for s in SECTIONS if s in want]
    return c


def git_brief(path: Path) -> dict[str, Any]:
    """{branch, dirty, untracked, last_commit, error}. Git repo na ho to {}."""
    if not (path / ".git").exists():
        return {}
    out: dict[str, Any] = {"branch": "", "dirty": 0, "untracked": 0, "last_commit": "", "error": ""}
    try:
        st = subprocess.run(["git", "-C", str(path), "status", "--porcelain"],
                            capture_output=True, text=True, timeout=GIT_TIMEOUT, errors="replace")
        if st.returncode != 0:
            out["error"] = redact((st.stderr or "git status fail").strip())[:160]
            return out
        lines = [ln for ln in (st.stdout or "").splitlines() if ln.strip()]
        out["dirty"] = len(lines)
        out["untracked"] = sum(1 for ln in lines if ln.startswith("??"))
        br = subprocess.run(["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"],
                            capture_output=True, text=True, timeout=GIT_TIMEOUT, errors="replace")
        out["branch"] = (br.stdout or "").strip()
        lg = subprocess.run(["git", "-C", str(path), "log", "-1", "--format=%h %s"],
                            capture_output=True, text=True, timeout=GIT_TIMEOUT, errors="replace")
        out["last_commit"] = redact((lg.stdout or "").strip())[:120]
    except (OSError, subprocess.SubprocessError) as e:
        out["error"] = type(e).__name__
    return out


def _project_list(c: dict[str, Any]) -> list[tuple[str, Path, Any]]:
    """[(name, path, project_or_None)] — config ke projects (naam ya path) warna registry."""
    out: list[tuple[str, Path, Any]] = []
    reg = None
    try:
        from core.projects import registry as project_registry

        reg = project_registry()
    except Exception:
        reg = None
    if c["projects"]:
        for item in c["projects"][:MAX_PROJECTS]:
            proj = reg.get(item) if reg else None
            if proj is not None:
                out.append((proj.name, Path(proj.path), proj))
            else:
                p = Path(os.path.expandvars(item)).expanduser()
                if not p.is_absolute():
                    p = ROOT / p
                out.append((p.name or item, p, None))
        return out
    if reg is not None:
        try:
            for proj in reg.all()[:MAX_PROJECTS]:
                out.append((proj.name, Path(proj.path), proj))
        except Exception:
            pass
    return out


def _alive(pid: Any) -> bool:
    try:
        from tools.process import pid_alive

        return bool(pid_alive(int(pid)))
    except Exception:
        return False


def _services() -> list[dict[str, Any]]:
    try:
        from tools.process import _load

        raw = _load()
    except Exception:
        return []
    out = []
    for name, info in (raw or {}).items():
        if not isinstance(info, dict):
            continue
        out.append({"name": str(name), "pid": int(info.get("pid") or 0),
                    "port": info.get("port"), "cwd": str(info.get("cwd") or ""),
                    "alive": _alive(info.get("pid"))})
    return out


def _failing(projects: list[tuple[str, Path, Any]]) -> list[dict[str, Any]]:
    """Fix loop journal + failed routines se pata chala hua fail hona."""
    out: list[dict[str, Any]] = []
    try:
        from core import fixloop

        for ev in reversed(fixloop.journal_tail(30)):
            if ev.get("event") != "done":
                continue
            if ev.get("test_ok", True):
                continue
            proj = str(ev.get("project") or "")
            name = next((n for n, p, _ in projects if os.path.normcase(str(p)) == os.path.normcase(proj)),
                        Path(proj).name if proj else "")
            out.append({"source": "fix loop", "project": name, "status": str(ev.get("status") or ""),
                        "text": str(ev.get("reason") or "tests fail")})
            break
    except Exception:
        pass
    try:
        from core.routines import RoutineStore

        for r in RoutineStore().all():
            if r.last_ok is False:
                out.append({"source": "routine", "project": "", "status": r.name,
                            "text": f"{r.command} — fail ({r.last_output[:80]})"})
    except Exception:
        pass
    return out


def _ledger() -> dict[str, Any]:
    try:
        from core import ledger

        items = ledger.open_items()
        return {"open": len(items), "counts": ledger.counts(items),
                "top": ledger.summary_lines(items)[:5]}
    except Exception as e:
        return {"open": 0, "counts": {}, "top": [], "error": f"{type(e).__name__}: {e}"}


def _index() -> dict[str, Any]:
    try:
        from core import index

        st = index.status()
        return {"files": st.get("files", 0), "fts": bool(st.get("fts")), "size_kb": st.get("size_kb", 0.0),
                "paused": bool(st.get("paused")), "exists": bool(st.get("exists")),
                "last_build": st.get("last_build") or {}}
    except Exception as e:
        return {"files": 0, "exists": False, "error": f"{type(e).__name__}: {e}"}


def morning_brief(now: float | None = None) -> dict[str, Any]:
    """Poora brief ek dict mein (text ke liye `brief_text`)."""
    c = brief_config()
    now = time.time() if now is None else now
    include = c["include"]
    data: dict[str, Any] = {"ok": True, "generated": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
                            "include": include, "projects": [], "services": [], "failing": [],
                            "ledger": {}, "index": {}}
    if "projects" in include or "services" in include:
        projs = _project_list(c)
        services = _services() if "services" in include else []
        data["services"] = services
        if "projects" in include:
            for name, path, proj in projs:
                exists = path.is_dir()
                row: dict[str, Any] = {"name": name, "path": str(path), "exists": exists, "git": {},
                                       "running": [], "port": getattr(proj, "port", None) if proj else None,
                                       "problems": []}
                if not exists:
                    row["problems"].append("folder missing")
                else:
                    row["git"] = git_brief(path)
                    if row["git"].get("error"):
                        row["problems"].append("git error")
                for s in services:
                    if s["alive"] and s["cwd"] and os.path.normcase(s["cwd"]) == os.path.normcase(str(path)):
                        row["running"].append(s["name"])
                data["projects"].append(row)
        data["failing"] = _failing(projs)
    if "ledger" in include:
        data["ledger"] = _ledger()
    if "index" in include:
        data["index"] = _index()
    return data


def brief_text(data: dict[str, Any]) -> str:
    """Roman Urdu summary lines (panel/CLI ke liye)."""
    lines = [f"Subah ka brief — {data.get('generated', '')}"]
    projs = data.get("projects") or []
    if "projects" in (data.get("include") or []):
        lines.append(f"Projects ({len(projs)}):")
        if not projs:
            lines.append("  (koi registered project nahi — 'projects scan karo')")
        for p in projs:
            g = p.get("git") or {}
            bits = []
            if not p.get("exists"):
                bits.append("folder missing")
            else:
                if g and not g.get("error"):
                    dirty = g.get("dirty", 0)
                    unt = g.get("untracked", 0)
                    gs = g.get("branch") or "?"
                    if dirty:
                        gs += f" +{dirty}" + (f" ({unt} untracked)" if unt else "")
                    bits.append(gs)
                    if g.get("last_commit"):
                        bits.append("aakhri: " + g["last_commit"])
                elif g.get("error"):
                    bits.append("git error: " + str(g["error"])[:60])
            if p.get("running"):
                bits.append("chal raha: " + ", ".join(p["running"]))
            lines.append(f"  - {p['name']}: " + (" | ".join(bits) if bits else "saaf"))
    svcs = data.get("services") or []
    if "services" in (data.get("include") or []):
        alive = [s for s in svcs if s.get("alive")]
        dead = [s for s in svcs if not s.get("alive")]
        lines.append(f"Services: {len(alive)} chal rahe" + (
            " (" + ", ".join(f"{s['name']} PID {s['pid']}" + (f" :{s['port']}" if s.get("port") else "")
                             for s in alive[:6]) + ")" if alive else ""))
        if dead:
            lines.append("  band (registered): " + ", ".join(s["name"] for s in dead[:6]))
    fails = data.get("failing") or []
    if fails:
        lines.append("Failing:")
        for f in fails[:5]:
            lines.append(f"  - [{f['source']}] {f['project'] or f['status']}: {f['text']}")
    led = data.get("ledger") or {}
    if "ledger" in (data.get("include") or []):
        cnt = led.get("counts") or {}
        lines.append(f"Baqi kaam: {led.get('open', 0)} open"
                     + (f" (zaroori {cnt.get('zaroori', 0)}, behtar {cnt.get('behtar', 0)}, "
                        f"optional {cnt.get('optional', 0)})" if cnt else ""))
        for ln in (led.get("top") or [])[:3]:
            lines.append("  " + ln)
    idx = data.get("index") or {}
    if "index" in (data.get("include") or []):
        if idx.get("exists"):
            lb = idx.get("last_build") or {}
            lines.append(f"Index: {idx.get('files', 0)} files ({'FTS' if idx.get('fts') else 'LIKE'}) — "
                         f"{idx.get('size_kb', 0)} KB" + (" — PAUSED" if idx.get("paused") else "")
                         + (f" — last build {lb.get('finished') or lb.get('at') or ''}" if lb else ""))
        else:
            lines.append("Index: abhi build nahi hua — 'index build karo'")
    return "\n".join(lines)
