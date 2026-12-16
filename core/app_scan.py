"""apps_scan (Phase 14.1): Start Menu shortcuts + App Paths registry + registered projects.

Read-only: sirf proposals deta hai (kuch save nahi). Save sirf tab jab user confirm kare
(tool `apps_scan(save=true)` DANGEROUS hai -> executor poochta hai). Likely-sensitive apps
`Sensitive: true` ke saath aate hain.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from core import apps
from core.apps import ACTIONS, AppProfile, AppStore, from_dict, looks_sensitive, slug_id

MAX_SCAN = 250
_SKIP_NAME = ("uninstall", "readme", "help", "website", "documentation", "release notes",
              "license", "manual", "repair", "modify", "remove")

BUILTINS: tuple[dict[str, Any], ...] = (
    {"id": "notepad", "name": "Notepad", "aliases": ["notepad", "note pad"], "launch": "notepad.exe",
     "process": ["notepad.exe"], "window_title_patterns": ["*Notepad*"], "sensitive": False},
    {"id": "calc", "name": "Calculator", "aliases": ["calc", "calculator", "kalkulator"],
     "launch": "calc.exe", "process": ["CalculatorApp.exe", "calc.exe", "ApplicationFrameHost.exe"],
     "window_title_patterns": ["*Calculator*"], "sensitive": False},
    {"id": "paint", "name": "Paint", "aliases": ["paint", "mspaint", "ms paint"], "launch": "mspaint.exe",
     "process": ["mspaint.exe"], "window_title_patterns": ["*Paint*"], "sensitive": False},
    {"id": "explorer", "name": "File Explorer", "aliases": ["explorer", "file explorer", "files"],
     "launch": "explorer.exe", "process": ["explorer.exe"], "window_title_patterns": ["*File Explorer*"],
     "sensitive": False},
    {"id": "snip", "name": "Snipping Tool", "aliases": ["snipping tool", "snip", "screenshot tool"],
     "launch": "snippingtool.exe", "process": ["SnippingTool.exe", "ScreenClippingHost.exe"],
     "window_title_patterns": ["*Snipping Tool*"], "sensitive": False},
    {"id": "cmd", "name": "Command Prompt", "aliases": ["cmd", "command prompt"], "launch": "cmd.exe",
     "process": ["cmd.exe"], "window_title_patterns": ["*Command Prompt*", "*cmd.exe*"], "sensitive": True},
    {"id": "powershell", "name": "PowerShell", "aliases": ["powershell", "pwsh", "ps"],
     "launch": "powershell.exe", "process": ["powershell.exe", "pwsh.exe"],
     "window_title_patterns": ["*PowerShell*"], "sensitive": True},
    {"id": "wt", "name": "Windows Terminal", "aliases": ["windows terminal", "terminal", "wt"],
     "launch": "wt.exe", "process": ["WindowsTerminal.exe"], "window_title_patterns": ["*Terminal*"],
     "sensitive": True},
    {"id": "regedit", "name": "Registry Editor", "aliases": ["regedit", "registry editor", "registry"],
     "launch": "regedit.exe", "process": ["regedit.exe"], "window_title_patterns": ["*Registry Editor*"],
     "sensitive": True},
    {"id": "taskmgr", "name": "Task Manager", "aliases": ["task manager", "taskmgr"], "launch": "taskmgr.exe",
     "process": ["Taskmgr.exe"], "window_title_patterns": ["*Task Manager*"], "sensitive": True},
    {"id": "control", "name": "Control Panel", "aliases": ["control panel", "control", "settings"],
     "launch": "control.exe", "process": ["SystemSettings.exe", "control.exe"],
     "window_title_patterns": ["*Control Panel*", "*Settings*"], "sensitive": True},
)


_SHORTHANDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("visual studio code", ("vscode", "vs code", "code")),
    ("google chrome", ("chrome", "browser")),
    ("microsoft edge", ("edge", "browser")),
    ("mozilla firefox", ("firefox", "browser")),
    ("windows terminal", ("terminal", "wt")),
    ("command prompt", ("cmd",)),
    ("docker desktop", ("docker",)),
    ("microsoft word", ("word",)),
    ("microsoft excel", ("excel",)),
    ("microsoft powerpoint", ("powerpoint", "ppt")),
    ("microsoft outlook", ("outlook",)),
    ("microsoft teams", ("teams",)),
    ("wps office", ("wps",)),
    ("notepad", ("notepad",)),
    ("calculator", ("calc", "kalkulator")),
    ("file explorer", ("explorer", "files")),
    ("snipping tool", ("snip",)),
    ("registry editor", ("regedit",)),
    ("task manager", ("taskmgr",)),
    ("control panel", ("control", "settings")),
    ("pwsh", ("ps",)),
    ("chrome", ("browser",)),
    ("msedge", ("edge", "microsoft edge", "browser")),
    ("code", ("vscode", "vs code")),
)


def extra_aliases(low_name: str) -> list[str]:
    """Known apps ke aam naam (Visual Studio Code -> vscode, Google Chrome -> chrome...)."""
    out: list[str] = []
    for name, extra in _SHORTHANDS:
        if name == low_name or (len(name) >= 5 and name in low_name):
            out.extend(extra)
    return list(dict.fromkeys(out))


def clean_name(raw: str) -> str:
    s = Path(raw).stem if raw.lower().endswith((".lnk", ".exe")) else raw
    s = re.sub(r"\s*-\s*shortcut\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*\((x64|x86|64-bit|32-bit)\)\s*$", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def profile_from_name(name: str, *, exe: str = "", launch: str = "", source: str = "manual",
                      sensitive: bool | None = None, source_hint: str = "") -> dict[str, Any]:
    """Ek naam/exe se naya profile dict (id, aliases, process, title pattern sab auto)."""
    clean = clean_name(name) or "app"
    pid = slug_id(clean)
    base = Path(exe).name if exe else ""
    proc = [base] if base.lower().endswith(".exe") else []
    low = clean.lower()
    aliases = list(dict.fromkeys([low, pid, pid.replace("-", " "), low.replace(" ", ""),
                                  *extra_aliases(low)]))
    sens = looks_sensitive(clean, exe, launch) if sensitive is None else sensitive
    return {"id": pid, "name": clean, "aliases": aliases, "exe": exe, "launch": exe or launch,
            "process": proc, "window_title_patterns": [f"*{clean}*"], "default_args": [],
            "working_folder": "", "sensitive": bool(sens), "allowed_actions": list(ACTIONS),
            "source_hint": source_hint or source}


def _candidates_builtin() -> list[dict[str, Any]]:
    out = []
    for b in BUILTINS:
        d = dict(b)
        d.setdefault("exe", "")
        d.setdefault("default_args", [])
        d.setdefault("working_folder", "")
        d.setdefault("allowed_actions", list(ACTIONS))
        d["source_hint"] = "builtin"
        out.append(d)
    return out


def _candidates_start_menu(dirs: list[Path], max_items: int = MAX_SCAN) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for base in dirs:
        if not base.is_dir():
            continue
        for root, subdirs, files in os.walk(base):
            depth = len(Path(root).relative_to(base).parts)
            if depth >= 3:
                subdirs[:] = []
            for f in sorted(files):
                if not f.lower().endswith(".lnk") or len(out) >= max_items:
                    continue
                low = f.lower()
                if any(w in low for w in _SKIP_NAME):
                    continue
                clean = clean_name(f)
                key = clean.lower()
                if not clean or key in seen:
                    continue
                seen.add(key)
                out.append(profile_from_name(clean, launch=str(Path(root) / f), source_hint="start_menu"))
    return out


def _candidates_app_paths(table: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name, exe in table.items():
        exe = str(exe or "").strip().strip('"')
        if not exe or not name:
            continue
        out.append(profile_from_name(name, exe=exe, source_hint="app_paths"))
    return out


def _has_vscode(cands: list[dict[str, Any]]) -> bool:
    for c in cands:
        exe = str(c.get("exe") or c.get("launch") or "").lower()
        if c.get("id") in ("vscode", "code", "visual-studio-code") or exe.endswith("code.exe"):
            return True
    return False


def _candidates_projects(project_paths: list[str], have: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Registered projects -> 'vscode' ka working_folder hint (agar vscode abhi tak nahi mila)."""
    dirs = [str(p) for p in project_paths if p and Path(p).is_dir()]
    if not dirs or _has_vscode(have):
        return []
    first = dirs[0]
    return [{"id": "vscode", "name": "Visual Studio Code", "aliases": ["vscode", "vs code", "code"],
             "exe": "", "launch": "code", "process": ["Code.exe"],
             "window_title_patterns": ["*Visual Studio Code*"], "default_args": [],
             "working_folder": first, "sensitive": False, "allowed_actions": list(ACTIONS),
             "source_hint": "project"}]


def _alias_set(c: dict[str, Any]) -> set[str]:
    low = str(c.get("name") or "").lower()
    items = [c.get("id", ""), low, low.replace(" ", ""), *(c.get("aliases") or [])]
    return {str(x).strip().lower() for x in items if str(x).strip()}


def _merge_into(old: dict[str, Any], c: dict[str, Any]) -> None:
    """Naya candidate purane profile mein milao (exe/launch/process khaali ho to bharo)."""
    if not old.get("exe") and c.get("exe"):
        old["exe"] = c["exe"]
        old["launch"] = c.get("launch") or c["exe"]
        old["source_hint"] = c.get("source_hint", old.get("source_hint", ""))
    if not old.get("process") and c.get("process"):
        old["process"] = list(c["process"])
    old["aliases"] = list(dict.fromkeys([*old.get("aliases", []), *c.get("aliases", [])]))


def _dedupe(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Same id / same exe / same app (2+ shared aliases, jaise VS Code lnk + code.exe) ek hi dafa."""
    out: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    by_key: dict[str, str] = {}
    for c in cands:
        pid = str(c.get("id") or slug_id(c.get("name", "")))
        c = {**c, "id": pid}
        key = (str(c.get("exe") or c.get("launch") or "")).lower()
        if key and key in by_key:
            _merge_into(by_id[by_key[key]], c)
            continue
        if pid in by_id:
            _merge_into(by_id[pid], c)
            continue
        aset = _alias_set(c)
        twin = None
        for old in out:
            shared = aset & _alias_set(old)
            if len(shared) >= 2 and len(aset) >= 2:
                twin = old
                break
        if twin is not None:
            _merge_into(twin, c)
            if key:
                by_key[key] = twin["id"]
            continue
        by_id[pid] = c
        if key:
            by_key[key] = pid
        out.append(c)
    return out


def scan(*, start_dirs: list[Path] | None = None, app_paths: dict[str, str] | None = None,
         projects: list[str] | None = None, known: dict[str, AppProfile] | None = None,
         include_builtin: bool = True) -> list[dict[str, Any]]:
    """Read-only proposals: [profile dict + 'known' + 'sensitive_reason']."""
    known = known or {}
    known_keys = {str(p.exe or p.launch).lower() for p in known.values() if (p.exe or p.launch)}
    cands: list[dict[str, Any]] = []
    if include_builtin:
        cands.extend(_candidates_builtin())
    cands.extend(_candidates_start_menu([Path(d) for d in (start_dirs or [])]))
    cands.extend(_candidates_app_paths(app_paths or {}))
    cands.extend(_candidates_projects(list(projects or []), cands))
    return _finalize(cands, known, known_keys)


def _finalize(cands: list[dict[str, Any]], known: dict[str, AppProfile],
              known_keys: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in _dedupe(cands):
        key = str(c.get("exe") or c.get("launch") or "").lower()
        reason = looks_sensitive(c.get("name", ""), c.get("exe", ""), c.get("launch", ""))
        if reason and not c.get("sensitive"):
            c["sensitive"] = True
        c = from_dict(c).to_dict()
        c["known"] = c["id"] in known or (bool(key) and key in known_keys)
        c["sensitive_reason"] = reason if c["sensitive"] else ""
        out.append(c)
    return out


def _start_menu_dirs() -> list[Path]:
    dirs: list[Path] = []
    for env in ("APPDATA", "PROGRAMDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return [d for d in dirs if d.is_dir()]


def _read_app_paths() -> dict[str, str]:
    if os.name != "nt":
        return {}
    out: dict[str, str] = {}
    try:
        import winreg  # type: ignore
    except Exception:
        return out
    sub = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            root = winreg.OpenKey(hive, sub)
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, name) as k:
                        val, _ = winreg.QueryValueEx(k, "")
                    out.setdefault(clean_name(name), str(val))
                except OSError:
                    continue
    return out


def _read_projects() -> list[str]:
    try:
        from core.projects import ProjectRegistry

        return [str(p.path) for p in ProjectRegistry().all()]
    except Exception:
        return []


def scan_all(store: AppStore | None = None, max_items: int = MAX_SCAN) -> list[dict[str, Any]]:
    """Asli environment (Start Menu + App Paths + projects + builtins) se proposals."""
    store = store or AppStore()
    known, _ = store.load()
    dirs = _start_menu_dirs()
    cands: list[dict[str, Any]] = list(_candidates_builtin())
    cands.extend(_candidates_start_menu(dirs, max_items=max_items))
    cands.extend(_candidates_app_paths(_read_app_paths()))
    cands.extend(_candidates_projects(_read_projects(), cands))
    known_keys = {str(p.exe or p.launch).lower() for p in known.values() if (p.exe or p.launch)}
    return _finalize(cands, known, known_keys)[:max_items]


def save_proposals(proposals: list[dict[str, Any]], store: AppStore | None = None
                   ) -> tuple[list[str], list[str]]:
    """Naye proposals save karo (known skip). -> (added ids, skipped ids)."""
    store = store or AppStore()
    profiles, errs = store.load()
    if errs:
        raise ValueError("; ".join(errs))
    added: list[str] = []
    skipped: list[str] = []
    for c in proposals:
        pid = str(c.get("id") or "").strip().lower()
        if c.get("known") or pid in profiles:
            skipped.append(pid or "?")
            continue
        clean = {k: v for k, v in c.items() if k not in ("known", "sensitive_reason")}
        try:
            prof = from_dict(clean)
            if apps.validate_profile(prof.to_dict()):
                skipped.append(pid or "?")
                continue
        except Exception:
            skipped.append(pid or "?")
            continue
        profiles[prof.id] = prof
        added.append(prof.id)
    if added:
        store.save(profiles)
    return added, skipped


def format_proposal(c: dict[str, Any]) -> str:
    flags = []
    if c.get("known"):
        flags.append("saved")
    if c.get("sensitive"):
        flags.append("SENSITIVE" + (f":{c['sensitive_reason']}" if c.get("sensitive_reason") else ""))
    tail = ("  [" + ", ".join(flags) + "]") if flags else ""
    src = str(c.get("source_hint") or "?")
    return f"{c['id']:<22}{c.get('name', ''):<26}{src:<10}{c.get('exe') or c.get('launch') or '-'}{tail}"


__all__ = ["BUILTINS", "clean_name", "profile_from_name", "scan", "scan_all", "save_proposals",
           "format_proposal"]
