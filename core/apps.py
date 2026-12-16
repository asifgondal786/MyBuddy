"""App profiles (Phase 14.1): apps.json — kaunsi app, kaise khulti hai, kaunsi window, sensitive ya nahi.

Per app: id, name, aliases, exe, launch, process, window_title_patterns, default_args,
working_folder, sensitive, allowed_actions, source_hint. Sensitive app par koi action nahi.
Fuzzy alias matching: rapidfuzz (optional) -> difflib fallback.
"""
from __future__ import annotations

import difflib
import fnmatch
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from core.config import ROOT, cfg

DEFAULT_APPS_FILE = "memory/apps.json"
ACTIONS = ("open", "focus", "close", "type", "click")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,31}$")
_THRESHOLD = 0.78

_SENSITIVE_WORDS = (
    "bank", "paypal", "password", "passcode", "keepass", "1password", "bitwarden", "lastpass",
    "dashlane", "enpass", "nordpass", "proton pass", "authenticator", "2fa", "wallet", "crypto",
    "coinbase", "binance", "metamask", "credential", "keychain", "windows security",
    "user account control", "logonui", "consent.exe", "regedit", "registry editor",
    "task manager", "taskmgr", "control panel", "windows terminal", "powershell", "pwsh",
    "command prompt", "cmd.exe", "group policy", "gpedit", "computer management", "mmc.exe",
    "disk management", "event viewer", "services.msc", "settings",
)


@dataclass
class AppProfile:
    id: str
    name: str = ""
    aliases: list[str] = field(default_factory=list)
    exe: str = ""
    launch: str = ""
    process: list[str] = field(default_factory=list)
    window_title_patterns: list[str] = field(default_factory=list)
    default_args: list[str] = field(default_factory=list)
    working_folder: str = ""
    sensitive: bool = False
    allowed_actions: list[str] = field(default_factory=lambda: list(ACTIONS))
    source_hint: str = "manual"

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "aliases": list(self.aliases), "exe": self.exe,
                "launch": self.launch, "process": list(self.process),
                "window_title_patterns": list(self.window_title_patterns),
                "default_args": list(self.default_args), "working_folder": self.working_folder,
                "sensitive": bool(self.sensitive), "allowed_actions": list(self.allowed_actions),
                "source_hint": self.source_hint}


def _str_list(v: Any) -> list[str]:
    if v in (None, ""):
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return []


def from_dict(d: dict[str, Any]) -> AppProfile:
    acts = _str_list(d.get("allowed_actions")) or list(ACTIONS)
    return AppProfile(
        id=str(d.get("id") or "").strip().lower(), name=str(d.get("name") or "").strip(),
        aliases=_str_list(d.get("aliases")), exe=str(d.get("exe") or "").strip(),
        launch=str(d.get("launch") or "").strip(), process=_str_list(d.get("process")),
        window_title_patterns=_str_list(d.get("window_title_patterns")),
        default_args=_str_list(d.get("default_args")), working_folder=str(d.get("working_folder") or "").strip(),
        sensitive=bool(d.get("sensitive", False)),
        allowed_actions=[a for a in acts if a in ACTIONS], source_hint=str(d.get("source_hint") or "manual"),
    )


def apps_path(path: str | Path | None = None) -> Path:
    raw = str(path or cfg.get("apps_file") or DEFAULT_APPS_FILE)
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def slug_id(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:32] or "app"


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def looks_sensitive(*texts: str) -> str:
    """Likely-sensitive app? Match hua lafz wapas (khali = nahi)."""
    low = " ".join(norm(t) for t in texts if t)
    for w in _SENSITIVE_WORDS:
        if w in low:
            return w
    return ""


def validate_profile(d: Any) -> list[str]:
    errs: list[str] = []
    if not isinstance(d, dict):
        return ["profile ek object hona chahiye"]
    pid = str(d.get("id") or "").strip().lower()
    if not _ID_RE.match(pid):
        errs.append("id chahiye (1-32 chars: a-z, 0-9, _ . -)")
    if not str(d.get("exe") or "").strip() and not str(d.get("launch") or "").strip():
        errs.append("exe ya launch mein se ek zaroori hai")
    acts = d.get("allowed_actions")
    if acts is not None:
        for a in _str_list(acts):
            if a not in ACTIONS:
                errs.append(f"allowed_actions mein '{a}' nahi jaanta (allowed: {', '.join(ACTIONS)})")
    for k in ("aliases", "process", "window_title_patterns", "default_args"):
        if d.get(k) is not None and not isinstance(d.get(k), (str, list, tuple)):
            errs.append(f"{k} list ya comma-string hona chahiye")
    return errs


class AppStore:
    """apps.json reader/writer. Missing file = khali store (koi error nahi)."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = apps_path(path)

    def load(self) -> tuple[dict[str, AppProfile], list[str]]:
        if not self.path.exists():
            return {}, []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return {}, [f"apps file padhi nahi gayi: {e}"]
        if not isinstance(data, dict):
            return {}, ["apps file ka format galat hai"]
        raw = data.get("apps", data)
        if not isinstance(raw, dict):
            return {}, ["apps file ka format galat hai ({'apps': {...}} chahiye)"]
        out: dict[str, AppProfile] = {}
        errs: list[str] = []
        for key, d in raw.items():
            if not isinstance(d, dict):
                errs.append(f"app {key}: object nahi hai")
                continue
            item = dict(d)
            item.setdefault("id", key)
            bad = validate_profile(item)
            if bad:
                errs.extend(f"app {key}: {e}" for e in bad)
                continue
            prof = from_dict(item)
            out[prof.id] = prof
        return out, errs

    def save(self, profiles: dict[str, AppProfile]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        doc = {"version": 1, "apps": {pid: p.to_dict() for pid, p in profiles.items()}}
        fd, tmp = tempfile.mkstemp(prefix="buddy_apps_", suffix=".json", dir=str(self.path.parent))
        try:
            with open(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
            Path(tmp).replace(self.path)
        except Exception:
            try:
                Path(tmp).unlink()
            except OSError:
                pass
            raise
        return self.path

    def add(self, profile: dict[str, Any]) -> AppProfile:
        item = dict(profile)
        item["id"] = str(item.get("id") or "").strip().lower()
        item["aliases"] = _str_list(item.get("aliases")) or [item["id"]]
        item["process"] = _str_list(item.get("process"))
        item["window_title_patterns"] = _str_list(item.get("window_title_patterns"))
        item["default_args"] = _str_list(item.get("default_args"))
        if item.get("sensitive") is None:
            item["sensitive"] = bool(looks_sensitive(item["id"], item.get("name", ""),
                                                     str(item.get("exe", "")), str(item.get("launch", ""))))
        bad = validate_profile(item)
        if bad:
            raise ValueError("; ".join(bad))
        profiles, errs = self.load()
        if errs:
            raise ValueError("; ".join(errs))
        if item["id"] in profiles:
            raise ValueError(f"app '{item['id']}' pehle se hai (pehle remove karo)")
        prof = from_dict(item)
        profiles[prof.id] = prof
        self.save(profiles)
        return prof

    def remove(self, app_id: str) -> bool:
        profiles, errs = self.load()
        if errs:
            raise ValueError("; ".join(errs))
        pid = str(app_id or "").strip().lower()
        if pid not in profiles:
            return False
        del profiles[pid]
        self.save(profiles)
        return True

    def resolve(self, name: str, threshold: float = _THRESHOLD) -> tuple[AppProfile | None, dict[str, Any]]:
        profiles, _ = self.load()
        return resolve(name, profiles, threshold=threshold)


# ---------------------------------------------------------------- fuzzy matching
def ratio(a: str, b: str) -> float:
    """0..1 — rapidfuzz (optional) ya difflib fallback."""
    if a == b:
        return 1.0
    try:
        from rapidfuzz.fuzz import ratio as _rf_ratio  # type: ignore

        return float(_rf_ratio(a, b)) / 100.0
    except Exception:
        return difflib.SequenceMatcher(None, a, b).ratio()


def alias_keys(p: AppProfile) -> set[str]:
    keys = {norm(p.id), norm(p.name), norm(p.id.replace("-", " ")), norm(p.id.replace("-", ""))}
    for a in p.aliases:
        keys.add(norm(a))
        keys.add(norm(a.replace("-", " ")))
        keys.add(norm(a.replace(" ", "")))
    for exe in [p.exe, p.launch, *p.process]:
        if exe:
            stem = Path(exe).stem.lower()
            keys.add(stem)
            keys.add(stem + ".exe")
    keys.update(norm(x) for x in p.process if x)
    return {k for k in keys if k}


def resolve(name: str, profiles: dict[str, AppProfile], threshold: float = _THRESHOLD
            ) -> tuple[AppProfile | None, dict[str, Any]]:
    """Naam/alias/typo -> profile. Unknown par suggestions (slot filling 'kaunsi app?')."""
    q = norm(name)
    info: dict[str, Any] = {"reason": "unknown", "suggestions": [], "has_profiles": bool(profiles)}
    if not q:
        info["reason"] = "empty"
        return None, info
    if q in profiles:
        return profiles[q], {**info, "reason": "exact", "score": 1.0}
    q_slug = q.replace(" ", "")
    for p in profiles.values():
        if q in alias_keys(p) or q_slug in alias_keys(p):
            return p, {**info, "reason": "alias", "score": 1.0}
    scored: list[tuple[float, AppProfile]] = []
    for p in profiles.values():
        best = max((ratio(q, k) for k in alias_keys(p)), default=0.0)
        scored.append((best, p))
    scored.sort(key=lambda x: (-x[0], x[1].id))
    if scored and scored[0][0] >= threshold:
        top = scored[0]
        if len(scored) > 1 and scored[1][0] >= threshold and abs(top[0] - scored[1][0]) < 0.02:
            info["suggestions"] = [p.id for _, p in scored[:3]]
            info["reason"] = "ambiguous"
            return None, info
        return top[1], {**info, "reason": "fuzzy", "score": round(top[0], 3)}
    info["suggestions"] = [p.id for _, p in scored[:3] if _ > 0.4] or [p.id for _, p in scored[:3]]
    return None, info


def unknown_message(query: str, info: dict[str, Any]) -> str:
    sug = info.get("suggestions") or []
    if info.get("reason") == "ambiguous":
        head = f"Kaunsi app? '{query}' se ek se zyada milti hain:"
    elif info.get("has_profiles"):
        head = f"'{query}' naam ki app profile nahi mili — kaunsi app? (apps_scan chalao ya app add karo)"
    else:
        head = "Abhi koi app profile nahi (apps.json khali) — pehle 'apps scan karo' chalao."
    return head + ((" Options: " + ", ".join(sug)) if sug else "")


# ---------------------------------------------------------------- windows / actions
def window_matches(profile: AppProfile, title: str = "", process: str = "") -> bool:
    t, p = (title or "").lower(), (process or "").lower()
    if p and any(p == x.lower() or p == Path(x).name.lower() for x in profile.process):
        return True
    return any(fnmatch.fnmatch(t, pat.lower()) for pat in profile.window_title_patterns if pat)


def app_for_window(title: str, process: str, profiles: dict[str, AppProfile] | None = None) -> AppProfile | None:
    """Window kis app profile ki hai (process ya title pattern se)."""
    if profiles is None:
        try:
            profiles, _ = AppStore().load()
        except Exception:
            return None
    for p in profiles.values():
        if window_matches(p, title, process):
            return p
    return None


def find_windows(profile: AppProfile, wins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """wins: [{'hwnd','title','process'}] -> is profile ki windows (upar wali pehle)."""
    return [w for w in wins if window_matches(profile, str(w.get("title", "")), str(w.get("process", "")))]


def check_action(profile: AppProfile, action: str) -> str:
    """'' = theek; warna refusal/error message."""
    if action not in ACTIONS:
        return f"Action '{action}' nahi jaanta (allowed: {', '.join(ACTIONS)})"
    if profile.sensitive:
        return f"Sensitive app ({profile.id}): {profile.name or profile.id} — Buddy is par kuch nahi karega."
    if action not in profile.allowed_actions:
        return f"App '{profile.id}' par '{action}' allowed nahi (allowed: {', '.join(profile.allowed_actions) or 'koi nahi'})."
    return ""


def launch_profile(profile: AppProfile, extra_args: list[str] | None = None,
                   launcher: Callable[[AppProfile, list[str]], dict[str, Any]] | None = None) -> dict[str, Any]:
    """App launch karo (DI launcher tests ke liye). -> {'ok','method','error'}"""
    cmd_args = list(profile.default_args) + list(extra_args or [])
    if launcher is not None:
        return launcher(profile, cmd_args)
    target = profile.exe or profile.launch
    if not target:
        return {"ok": False, "method": "", "error": "profile mein exe/launch nahi"}
    cwd = profile.working_folder or None
    try:
        if os.name == "nt" and not cmd_args and (
                target.lower().endswith((".lnk", ".exe")) or os.path.sep not in target):
            os.startfile(target)  # type: ignore[attr-defined]
            return {"ok": True, "method": "startfile", "error": ""}
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([target, *cmd_args], cwd=cwd, creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "method": "popen", "error": ""}
    except (OSError, FileNotFoundError, ValueError) as e:
        return {"ok": False, "method": "", "error": str(e)}
