"""VS Code approval settings tool (Phase 13.1).

Buddy VS Code ki apni approval rules (`chat.tools.*.autoApprove`) set karta hai —
prompts kam karne ke liye, click karne ke bajaye. Sirf MANAGED_KEYS chhoote hain,
patch minimal hota hai (comments/order/CRLF/BOM waise hi), har write se pehle
byte-identical backup banta hai, aur reset sirf Buddy ki add/change ki hui keys
wapas karta hai (memory/vscode_managed.json).

Hard refusal: global auto-approve / Bypass Approvals / Autopilot kabhi set nahi hote.
settings.json sirf yeh tool padhta hai (redact ke saath) — deny_read exception.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from core import jsonc
from core.config import ROOT, cfg
from core.models import Result, Risk
from core.redact import find_secrets, placeholder_names, redact
from core.registry import register
from tools.base import Tool, arg
from tools.files import backup_file

MANAGED_KEYS: tuple[str, ...] = (
    "chat.tools.terminal.autoApprove",
    "chat.tools.eligibleForAutoApproval",
    "chat.tools.edits.autoApprove",
    "chat.tools.urls.autoApprove",
)
# Global auto-approve / Bypass Approvals / Autopilot — inhe set karne se saaf inkaar.
FORBIDDEN_RE = re.compile(
    r"(?i)(global.*auto.?approve|auto.?approve.*global|^chat\.tools\.autoApprove$|bypass|autopilot"
    r"|permissions\.default|allow.?all|auto.?approve.?all)")
REFUSAL_TEXT = (
    "Refuse: global auto-approve / Bypass Approvals / Autopilot set nahi karta — is se har tool/command "
    "bina poochhe chalne lagta hai aur ek galat command nuqsan kar sakti hai. Iske bajaye 'safe-dev' profile "
    "use karo: sirf tests aur read-only git commands allow, push/install/delete/deploy hamesha manual."
)
CATCH_ALL = {"*", "/.*/", "/^.*$/", "^.*$", "/.*/s", ".*", "**", "**/*"}
_APPROVAL_KEY_RE = re.compile(r"(?i)(auto.?approve|autopilot|bypass|chat\.tools\.|permission)")


# ---------------------------------------------------------------- paths / io
def settings_path() -> Path | None:
    """Config override, warna %APPDATA%\\Code\\User\\settings.json (Insiders bhi)."""
    override = str(cfg.get("vscode_settings_path") or "").strip()
    if override:
        return Path(os.path.expandvars(override)).expanduser()
    appdata = os.environ.get("APPDATA") or ""
    if not appdata:
        return None
    stable = Path(appdata) / "Code" / "User" / "settings.json"
    insiders = Path(appdata) / "Code - Insiders" / "User" / "settings.json"
    if stable.exists():
        return stable
    if insiders.exists():
        return insiders
    return stable


def read_settings(p: Path) -> str:
    """Text waise hi (CRLF/BOM preserve) — newline translation band."""
    if not p.is_file():
        return ""
    with open(p, "r", encoding="utf-8", newline="") as f:
        return f.read()


def write_settings(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _data_path(key: str, default: str) -> Path:
    p = Path(str(cfg.get(key) or default))
    if not p.is_absolute():
        p = ROOT / p
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def profiles_file() -> Path:
    return _data_path("approval_profiles_file", "memory/approval_profiles.json")


def default_profiles() -> dict[str, Any]:
    """Default `safe-dev`: tests + read-only git allow; push/install/delete/deploy manual."""
    return {
        "profiles": {
            "safe-dev": {
                "description": "Tests aur read-only git commands auto-allow; push/install/delete/deploy manual.",
                "settings": {
                    "chat.tools.terminal.autoApprove": {
                        "/^pytest\\b/": True,
                        "/^python(\\.exe)? -m pytest\\b/": True,
                        "/^git (status|diff|log)\\b/": True,
                        "/^flutter (test|analyze)\\b/": True,
                        "/^dart analyze\\b/": True,
                        "/^npm test\\b/": True,
                        "/^ruff\\b/": True,
                        "/^black --check\\b/": True,
                        "/^git push\\b/": False,
                        "/^(pip3?|npm|yarn|pnpm) (add|install|uninstall|remove)\\b/": False,
                        "/^flutter pub (add|install|remove|get)\\b/": False,
                        "/^(rm|del|erase|rmdir)\\b/": False,
                        "/^(curl|wget)\\b.*\\|\\s*(sudo\\s+)?(sh|bash|zsh|powershell|pwsh)\\b/": False,
                        "/^sudo\\b/": False,
                        "/^(reg|regedit|reg\\.exe)\\b/": False,
                        "/^(deploy|taskkill|shutdown)\\b/": False,
                    },
                    "chat.tools.edits.autoApprove": {
                        "**/.env*": False,
                        "**/*.pem": False,
                        "**/*.key": False,
                        ".github/workflows/**": False,
                    },
                    "chat.tools.urls.autoApprove": {
                        "http://localhost/**": True,
                        "https://localhost/**": True,
                        "http://127.0.0.1/**": True,
                        "https://127.0.0.1/**": True,
                    },
                },
            }
        }
    }


def load_profiles() -> tuple[dict[str, Any], str]:
    """Profiles padho; file na ho to default safe-dev likh do. (data, error)."""
    p = profiles_file()
    if not p.exists():
        write_settings(p, json.dumps(default_profiles(), indent=2, ensure_ascii=False) + "\n")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return {}, f"Profiles file padhi nahi gayi ({p.name}): {e}"
    if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
        return {}, f"Profiles file ka format galat hai ({p}): 'profiles' object chahiye."
    return data, ""


def managed_file() -> Path:
    return cfg.data_dir / "vscode_managed.json"


def load_managed() -> dict[str, Any]:
    p = managed_file()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_managed(data: dict[str, Any]) -> None:
    p = managed_file()
    if not data.get("entries"):
        if p.exists():
            p.unlink()
        return
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- validation
def _approves(rule: Any) -> bool:
    if rule is True:
        return True
    return isinstance(rule, dict) and rule.get("approve") is True


def _rule_ok(rule: Any) -> bool:
    if rule is None or isinstance(rule, bool):
        return True
    return (isinstance(rule, dict) and isinstance(rule.get("approve"), bool)
            and all(k in ("approve", "matchCommandLine") for k in rule))


def refusals(updates: dict[str, Any]) -> list[str]:
    """Forbidden key / non-managed key / catch-all allow / galat shape — sab refuse."""
    out: list[str] = []
    for k, v in updates.items():
        if FORBIDDEN_RE.search(str(k)):
            out.append(f"{k}: {REFUSAL_TEXT}")
        elif k not in MANAGED_KEYS:
            out.append(f"{k}: Buddy sirf in keys ko manage karta hai: {', '.join(MANAGED_KEYS)}")
        elif not isinstance(v, dict):
            out.append(f"{k}: value object honi chahiye (pattern → true/false), mila: {type(v).__name__}")
        else:
            for pat, rule in v.items():
                if not _rule_ok(rule):
                    out.append(f"{k}[{pat!r}]: rule true/false ya {{approve, matchCommandLine}} hona chahiye")
                elif str(pat).strip() in CATCH_ALL and _approves(rule):
                    out.append(f"{k}[{pat!r}]: catch-all allow rule refuse — sab kuch auto-approve ho jata")
    return out


# ---------------------------------------------------------------- diff / secrets
def unified_diff(old: str, new: str, name: str = "settings.json") -> str:
    """Sirf badli hui lines (0 context) — exact diff; output hamesha redact hota hai."""
    a, b = old.splitlines(keepends=True), new.splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, fromfile=f"a/{name}", tofile=f"b/{name}", n=0))


def secret_names(text: str) -> list[str]:
    """Secret-jaisi values ke sirf NAAM (value kabhi nahi)."""
    return sorted({h.name or h.kind for h in find_secrets(text)})


def secret_warning(names: list[str]) -> str:
    if not names:
        return ""
    return (f"[!] Settings mein secret-jaisi value mili — naam: {', '.join(names)} (value kabhi print nahi hoti).\n"
            "    Inhe Windows environment variable mein move karo aur settings.json se hatao.\n"
            "[!] Settings Sync on ho to yeh file cloud par copy hoti hai — secrets settings.json mein na rakho.")


def placeholder_note(names: list[str]) -> str:
    """Placeholder values (known_placeholders) — warning/confirm_secrets nahi, redaction phir bhi."""
    if not names:
        return ""
    return (f"[i] Placeholder values (warning nahi): {', '.join(names)} — config known_placeholders se match. "
            "Redaction phir bhi lagti hai (value kabhi print nahi hoti).")


# ---------------------------------------------------------------- accessibility preview (13.1b)
A11Y_SETTING = "editor.accessibilitySupport"


def accessibility_preview() -> tuple[str, str, list[str]]:
    """`editor.accessibilitySupport: "on"` ka dry-run diff — kuch likhta nahi (UIA ke liye, T6)."""
    p = settings_path()
    if p is None:
        return "", "", ["VS Code settings ka path nahi mila (APPDATA / vscode_settings_path)."]
    old = read_settings(p)
    try:
        if jsonc.get(old, A11Y_SETTING) == "on":
            return old, "", ['Pehle se "on" hai — koi change nahi.']
        new = jsonc.set_values(old, {A11Y_SETTING: "on"})
    except jsonc.JsoncError as e:
        return old, "", [f"settings.json JSONC galat hai: {e}"]
    notes = ["Kuch likha nahi gaya — yeh sirf preview hai (dry-run).",
             'Apply khud karo: settings.json mein "editor.accessibilitySupport": "on" daalo (ya T6 follow karo), '
             "phir VS Code restart karo.",
             "Yeh UIA (13.2) ke liye chahiye taake chat panel ka tree mile — Buddy isay khud nahi badalta."]
    return old, redact(unified_diff(old, new, p.name)), notes


# ---------------------------------------------------------------- tools
@register
class VscodeSettingsShow(Tool):
    name = "vscode_settings_show"
    description = "VS Code settings.json ki approval-related keys dikhata hai (values redacted; poori file kabhi print nahi hoti)."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        p = settings_path()
        if p is None:
            return Result.failure("VS Code settings ka path nahi mila (APPDATA set nahi). Config 'vscode_settings_path' set karo.")
        if not p.is_file():
            return Result.failure(f"VS Code settings file nahi mili: {p}")
        text = read_settings(p)
        try:
            data = jsonc.parse(text)
        except jsonc.JsoncError as e:
            return Result.failure(f"settings.json parse nahi hua: {e}")
        if not isinstance(data, dict):
            return Result.failure("settings.json ka root object nahi hai.")
        names = secret_names(text)
        lines = [f"VS Code settings: {p}",
                 f"Lines: {text.count(chr(10)) + 1} | Line endings: {'CRLF' if jsonc.line_ending(text) == chr(13) + chr(10) else 'LF'}"
                 f" | BOM: {'haan' if text.startswith(chr(0xFEFF)) else 'nahi'}",
                 "Approval-related keys:"]
        shown: list[str] = []
        for k, v in data.items():
            if not _APPROVAL_KEY_RE.search(str(k)):
                continue
            shown.append(str(k))
            val = redact(json.dumps(v, ensure_ascii=False))
            if len(val) > 700:
                val = val[:700] + "… (chhota kiya)"
            tag = "" if k in MANAGED_KEYS else "  (Buddy manage nahi karta)"
            lines.append(f"  {k}: {val}{tag}")
        if not shown:
            lines.append("  (koi approval-related key set nahi hai)")
        lines.append(f"Baqi {len(data) - len(shown)} keys chhupayi gayi hain (sirf approval-related dikhtay hain).")
        ph = placeholder_names(text)
        if names:
            lines.append(secret_warning(names))
        elif ph:
            lines.append("Secrets: koi asli secret nahi — sirf placeholder values (warning nahi).")
            lines.append(placeholder_note(ph))
        else:
            lines.append("Secrets: koi secret-jaisa pattern nahi mila.")
        mgr = load_managed()
        entries = mgr.get("entries") if isinstance(mgr.get("entries"), dict) else {}
        if entries and str(mgr.get("path", "")).lower() == str(p).lower():
            lines.append(f"Buddy ne set ki hui keys (profile {mgr.get('profile', '?')}): {', '.join(entries)}")
        else:
            lines.append("Buddy ne is file mein abhi kuch set nahi kiya.")
        return Result.success("\n".join(lines), secrets=names, keys=sorted(shown))


@register
class VscodeApprovalsApply(Tool):
    name = "vscode_approvals_apply"
    description = ("VS Code approval rules set karta hai (profile, default safe-dev): JSONC-safe patch + "
                   "byte-identical backup. Pehle dry_run=true se diff dekho.")
    risk_level = Risk.DANGEROUS
    args_schema = {
        "profile": arg("str", "Profile ka naam", default="safe-dev"),
        "dry_run": arg("bool", "Sirf diff dikhao, kuch likho nahi", default=True),
        "confirm_secrets": arg("bool", "Settings mein secrets hon to bhi apply karna hai?", default=False),
    }

    def risk_for(self, args):
        return Risk.SAFE if args.get("dry_run", True) else Risk.DANGEROUS

    def run(self, profile="safe-dev", dry_run=True, confirm_secrets=False):
        p = settings_path()
        if p is None:
            return Result.failure("VS Code settings ka path nahi mila (APPDATA set nahi). Config 'vscode_settings_path' set karo.")
        data, err = load_profiles()
        if err:
            return Result.failure(err)
        prof = data["profiles"].get(profile)
        if not isinstance(prof, dict) or not isinstance(prof.get("settings"), dict):
            have = ", ".join(sorted(data["profiles"])) or "(koi nahi)"
            return Result.failure(f"Profile '{profile}' nahi mila. Mojood: {have} ({profiles_file()})")
        updates = prof["settings"]
        bad = refusals(updates)
        if bad:
            return Result.failure("REFUSED — kuch bhi nahi likha:\n" + "\n".join("  - " + b for b in bad))
        old = read_settings(p)
        try:
            before = jsonc.parse(old)
            new = jsonc.set_values(old, updates)
        except jsonc.JsoncError as e:
            return Result.failure(f"settings.json JSONC galat hai, kuch nahi badla: {e}")
        if not isinstance(before, dict):
            return Result.failure("settings.json ka root object nahi hai, kuch nahi badla.")
        names = secret_names(old)
        ph = placeholder_names(old)
        diff = redact(unified_diff(old, new, p.name))
        head = [f"VS Code settings: {p}", f"Profile: {profile}"]
        if names:
            head.append(secret_warning(names))
        elif ph:
            head.append(placeholder_note(ph))
        if new == old:
            return Result.success("\n".join(head + ["Koi change nahi — sab managed keys pehle se isi value par hain."]),
                                  changed=[], dry_run=dry_run)
        changed = [k for k in updates if k not in before or before.get(k) != updates[k]]
        if dry_run:
            return Result.success("\n".join(head + ["[dry-run] Yeh diff lagega (kuch nahi likha):", diff.rstrip("\n")]),
                                  changed=changed, dry_run=True)
        if names and not confirm_secrets:
            return Result.failure(
                "Secrets ki wajah se apply rok diya (kuch nahi likha).\n" + secret_warning(names) +
                "\nPhir bhi apply karna ho to confirm_secrets=true ke saath dobara chalao — "
                "behtar hai pehle secrets ko environment variable mein move karo.")
        b = backup_file(p)
        write_settings(p, new)
        mgr = load_managed()
        if str(mgr.get("path", "")).lower() != str(p).lower():
            mgr = {"path": str(p), "entries": {}}
        entries = mgr.setdefault("entries", {})
        for k in changed:
            if k not in entries:  # pehli baar se pehle ki original value hi yaad rakho
                entries[k] = {"existed": k in before, "old": before.get(k)}
        mgr["profile"] = profile
        mgr["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_managed(mgr)
        out = head + [f"Apply ho gaya ({len(changed)} key): {', '.join(changed)}",
                      f"Backup: {b if b else '(file nayi thi, backup nahi)'}", diff.rstrip("\n")]
        return Result.success("\n".join(out), changed=changed, backup=str(b) if b else None, dry_run=False)


@register
class VscodeApprovalsReset(Tool):
    name = "vscode_approvals_reset"
    description = "Buddy ne jo approval keys add/change ki thin wapas karta hai (sirf wahi; aapke baqi edits waise hi)."
    risk_level = Risk.DANGEROUS
    args_schema = {"dry_run": arg("bool", "Sirf diff dikhao, kuch likho nahi", default=False)}

    def risk_for(self, args):
        return Risk.SAFE if args.get("dry_run") else Risk.DANGEROUS

    def run(self, dry_run=False):
        p = settings_path()
        if p is None:
            return Result.failure("VS Code settings ka path nahi mila (APPDATA set nahi).")
        mgr = load_managed()
        entries = mgr.get("entries") if isinstance(mgr.get("entries"), dict) else {}
        if not entries:
            return Result.failure("Buddy ne abhi tak koi approval key set nahi ki (memory/vscode_managed.json khali hai).")
        if str(mgr.get("path", "")).lower() != str(p).lower():
            return Result.failure(f"Managed record doosri file ka hai ({mgr.get('path')}); is file ({p}) ko kuch nahi chhua.")
        if not p.is_file():
            return Result.failure(f"Settings file nahi mili: {p}")
        old = read_settings(p)
        restore = {k: e.get("old") for k, e in entries.items() if isinstance(e, dict) and e.get("existed")}
        drop = [k for k, e in entries.items() if not (isinstance(e, dict) and e.get("existed"))]
        try:
            new = jsonc.set_values(old, restore) if restore else old
            new = jsonc.remove_keys(new, drop)
        except jsonc.JsoncError as e:
            return Result.failure(f"settings.json JSONC galat hai, kuch nahi badla: {e}")
        diff = redact(unified_diff(old, new, p.name))
        names = secret_names(old)
        ph = placeholder_names(old)
        head = [f"VS Code settings: {p}", f"Managed keys: {', '.join(entries)}"]
        if names:
            head.append(secret_warning(names))
        elif ph:
            head.append(placeholder_note(ph))
        if new == old:
            save_managed({})
            return Result.success("\n".join(head + ["Koi change nahi — keys pehle hi wapas ho chuki thin."]),
                                  dry_run=dry_run)
        if dry_run:
            return Result.success("\n".join(head + ["[dry-run] Reset diff (kuch nahi likha):", diff.rstrip("\n")]),
                                  dry_run=True)
        b = backup_file(p)
        write_settings(p, new)
        save_managed({})
        return Result.success("\n".join(head + ["Reset ho gaya — sirf Buddy ki keys wapas/hatayi gayi thin.",
                                                f"Backup: {b}", diff.rstrip("\n")]),
                              backup=str(b) if b else None, dry_run=False)


@register
class VscodeApprovalsSelftest(Tool):
    name = "vscode_approvals_selftest"
    description = "Step-by-step: VS Code mein approval rules kaam kar rahe hain ya nahi — manual check guide."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        p = settings_path()
        data, err = load_profiles()
        lines = ["VS Code approvals selftest (manual, ~2 min) — kuch bhi khud nahi badalta:"]
        if p is None:
            lines.append("Settings path nahi mila (APPDATA / vscode_settings_path).")
        elif not p.is_file():
            lines.append(f"Settings file nahi mili: {p}")
        else:
            text = read_settings(p)
            try:
                cur = jsonc.parse(text)
            except jsonc.JsoncError as e:
                cur = {}
                lines.append(f"Settings parse nahi hui: {e}")
            present = [k for k in MANAGED_KEYS if isinstance(cur, dict) and k in cur]
            lines.append(f"Settings: {p}")
            lines.append("Managed keys file mein: " + (", ".join(present) if present else
                                                       "(koi nahi — pehle 'vscode approvals set karo')"))
            names = secret_names(text)
            if names:
                lines.append(secret_warning(names))
            else:
                ph = placeholder_names(text)
                if ph:
                    lines.append(placeholder_note(ph))
        if err:
            lines.append(f"Profiles: {err}")
        elif isinstance(data.get("profiles"), dict) and isinstance(data["profiles"].get("safe-dev"), dict):
            term = (data["profiles"]["safe-dev"].get("settings") or {}).get("chat.tools.terminal.autoApprove") or {}
            allowed = [k for k, r in term.items() if _approves(r)]
            blocked = [k for k, r in term.items() if r is False]
            lines.append(f"safe-dev allow ({len(allowed)}): " + ", ".join(allowed))
            lines.append(f"safe-dev manual/deny ({len(blocked)}): " + ", ".join(blocked))
        lines += [
            "",
            "Steps:",
            "1. VS Code (1.150.x) kholo -> Copilot Chat -> Agent mode. Permission mode 'Default' rakho",
            "   ('Bypass Approvals' / 'Autopilot' ON na ho — woh Buddy kabhi on nahi karta).",
            "2. Allowed test: chat mein likho 'run pytest' (ya 'run git status').",
            "   Expected: approval prompt NA aaye, command chal jaye.",
            "3. Manual test: chat mein likho 'run git push' ya 'run pip install requests'.",
            "   Expected: approval prompt AAYE (safe-dev mein yeh false hain).",
            "4. Agar allowed command par bhi prompt aaye:",
            "   - Settings mein 'chat.tools.terminal.enableAutoApprove' on ho (default true).",
            "   - Window reload karo (Settings Sync ya purani value cache ho sakti hai).",
            "   - Command bilkul wohi ho jo regex match kare; '&&' / '|' wali chain ka har hissa alag match hota hai.",
            "   - Kuch users ne report kiya hai ke kuch versions/permission modes mein allow-rules honour nahi hote;",
            "     is liye yeh tool prompts kam karta hai, approval guard (13.3) ka replacement nahi.",
            "5. Rule badalna ho: memory/approval_profiles.json edit karo, phir 'vscode approvals set karo' dobara.",
        ]
        return Result.success("\n".join(lines))


@register
class VscodeAccessibilityPreview(Tool):
    name = "vscode_accessibility_preview"
    description = ("editor.accessibilitySupport: \"on\" ka dry-run diff dikhata hai (kuch likhta nahi) — "
                   "UIA tree ke liye, T6.")
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        p = settings_path()
        if p is None:
            return Result.failure("VS Code settings ka path nahi mila (APPDATA / vscode_settings_path).")
        if not p.is_file():
            return Result.failure(f"VS Code settings file nahi mili: {p}")
        _old, diff, notes = accessibility_preview()
        lines = [f"VS Code settings: {p}", f'Key: {A11Y_SETTING} = "on"']
        if diff:
            lines.append(diff.rstrip("\n"))
        lines += notes
        return Result.success("\n".join(lines), changed=bool(diff))
