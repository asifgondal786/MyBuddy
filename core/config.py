"""Config loader: DEFAULTS + config.json (agar maujood ho)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# Phase 13.5: second-opinion bridge defaults (env var ka NAAM yahan, value kabhi nahi)
_BRIDGE_DEFAULTS: dict[str, Any] = {
    "mode": "clipboard",            # clipboard | local | api
    "chat_url": "",                 # sirf yaad ke liye; Buddy website khud nahi kholta/script karta
    "provider": "openai",           # api provider: openai | anthropic
    "model": "",
    "daily_cap": 20,
    "max_chars": 4000,
}
_BRIDGE_DEFAULTS["api_" + "key_env"] = "BUDDY_BRIDGE_KEY"

DEFAULTS: dict[str, Any] = {
    "app_name": "Jarvis",
    # Sirf in folders ke andar write / command chalane ki ijazat hai.
    # Relative paths ROOT (jarvis folder) ke hisab se hote hain.
    "allowed_paths": ["workspace"],
    "confirm_medium": False,      # True karo to medium risk par bhi poochega
    "command_timeout": 60,        # seconds
    "process_start_grace": 2.0,   # process_start itna waqt dekhta hai ke bacha zinda hai ya nahi
    "brain": "rule",              # direct | rule | llm | hybrid
    "llm": {                      # Phase 8: local Ollama
        "host": "http://127.0.0.1:11434",
        "model": "llama3.2",
        "timeout": 60,
    },
    "max_output_chars": 20000,
    "log_level": "INFO",
    "log_dir": "logs",
    "data_dir": "memory",
    "backup_dir": "backups",
    "memory_enabled": True,       # Phase 5: facts + history (SQLite)
    "memory_db": "memory/buddy.db",
    "routines_file": "memory/routines.json",   # Phase 9
    "scheduler_interval": 20,     # seconds: due routines kitni der mein check hon
    "hotkey": "ctrl+alt+b",       # Phase 10: kahin se bhi jagao (khali = band)
    "tray": True,                 # Phase 10: window band karo to tray mein raho
    "auto_allow": False,          # Phase 11: allow/permission dialogs khud continue karo
    "allow_titles": [],           # khali = default patterns (allow, permission, approve...)
    "allow_keys": "enter",        # allow dialog par kaunsi key
    "allow_interval": 1.5,        # seconds: kitni der mein nayi dialog dekhe
    # Phase 13: capability layer (uia > ocr > keyboard) — khali = probe se, warna zabardasti
    "capability_override": "",
    # Phase 13: redact ke upar extra regex (apne secrets ke liye)
    "redact_extra_patterns": [],
    # Phase 14.7: secret-jaisi values jo sirf placeholder hain (warning/confirm_secrets nahi;
    # redaction phir bhi chalti hai — value kabhi print nahi hoti). Apni values yahan add karo.
    "known_placeholders": ["ollama", "dummy", "local", "none", "sk-xxx"],
    # Phase 13: deny_read ke upar extra globs (defaults hamesha lagte hain)
    "deny_read": [],
    # Phase 13.1: VS Code settings.json (khali = %APPDATA%\Code\User\settings.json dhoondo)
    "vscode_settings_path": "",
    # Phase 13.1: approval profiles file (safe-dev default isme banta hai, aap edit kar sakte ho)
    "approval_profiles_file": "memory/approval_profiles.json",
    # Phase 13.2: sensitive windows ke upar extra globs (title/process par, case-insensitive)
    "sensitive_windows": [],
    # Phase 13.2: button naam synonyms (allow/deny) ke upar apne naam add karo
    "ui_synonyms": {},
    # Phase 13.3: Approval Guard
    "legacy_allow": False,          # purana title-match + blind Enter allower (sirf auto_allow ke saath chalta hai)
    "approval_rules_file": "memory/approval_rules.json",
    "approval_rate_limit": 10,      # clicks per minute — zyada ho to guard auto-off + notify
    "kill_switch_hotkey": "ctrl+alt+shift+x",
    "approval_state_file": "memory/approval_state.json",
    # Phase 13.4: file index (SQLite FTS5, LIKE fallback) — default koi root nahi (kuch index nahi)
    "index_roots": [],
    "index_deny": [],               # upar extra globs (defaults hamesha lagte hain)
    "index_max_file_kb": 512,
    "index_extensions": [],         # khali = default text extensions
    "index_pause_on_battery": True,
    "index_db": "memory/index.db",
    "index_state_file": "memory/index_state.json",
    "index_poll_seconds": 30,
    "index_max_files": 20000,
    # Phase 13.5: second-opinion bridge (default clipboard; api bina key ke inert)
    "bridge": _BRIDGE_DEFAULTS,
    "bridge_state_file": "memory/bridge_state.json",
    "bridge_journal_file": "memory/bridge_journal.jsonl",
    # Phase 13.6: bounded Copilot fix loop (experimental, default OFF)
    "fix_loop_enabled": False,
    "fix_loop_max_iters": 5,
    "fix_loop_max_seconds": 600,
    "fix_loop_command_timeout": 120,
    "fix_loop_test_command": "",    # khali = auto-detect (tests/ -> unittest, warna pytest)
    "fixloop_state_file": "memory/fixloop_state.json",
    "fixloop_journal_file": "memory/fixloop_journal.jsonl",
    # Phase 14.1: app profiles (apps.json) — sensitive app par koi action nahi
    "apps_file": "memory/apps.json",
    # Phase 14.2: voice/mic tuning (wake aliases, thresholds, spoken confirm, push-to-talk)
    "voice": {
        "wake_aliases": ["buddy", "badi", "body", "buddi"],
        "wake_threshold": 0.55,
        "confirm_below_threshold": 0.35,
        "spoken_confirm": False,
        "push_to_talk": False,
        "push_to_talk_hotkey": "ctrl+alt+space",
        "stats_file": "memory/voice_stats.json",
        "tuning_file": "memory/mic_tuning.json",
        "phrase_log_size": 20,
        "confirm_timeout": 8.0,
    },
    # Phase 14.3: browser control (Playwright optional, installed Chrome/Edge channel, dedicated profile)
    "sensitive_domains": [],  # extra deny-list patterns (defaults guard.py mein: bank/payment/password manager/email/gov)
    "browser": {
        "channel": "auto",  # auto = chrome phir msedge; ya "chrome" / "msedge"
        "profile_dir": "memory/browser_profile",  # dedicated profile (git-ignored)
        "allowed_domains": [],  # hamesha allowed domains (patterns); baqi session allow-list + confirm
        "allow_downloads": False,
        "max_page_chars": 6000,
    },
    # Phase 14.4: VS Code companion extension (read-only local bridge; files user profile mein, settings.json mein nahi)
    "vscode_companion": {
        "enabled": True,
        "port_file": os.path.join("~/.buddy", "vscode_companion.port"),   # extension likhta hai (random port)
        "token_file": os.path.join("~/.buddy", "vscode_companion.token"),  # random token (X-Buddy-Token header)
        "timeout": 1.5,
        "max_selection_chars": 2000,
        "max_diagnostics": 50,
        "max_message_chars": 300,
    },
    # Phase 14.5: daily-driver extras (morning brief, error explainer, dev env doctor, jobs/watcher, replay)
    "morning_brief": {
        "projects": [],   # khali = projects.json ke sab registered projects
        "include": ["projects", "services", "ledger", "index"],
    },
    "scheduler": {
        "enabled": False,          # scheduled safe jobs (jobs_file) — default OFF
        "jobs_file": "memory/jobs.json",
        "allow_dangerous": False,  # stored confirmation policy — sirf user ise true kare
        "interval": 20.0,
    },
    "watcher": {
        "enabled": False,          # file-change watcher — default OFF
        "debounce_ms": 800,
        "poll_seconds": 2.0,
        "rules_file": "memory/watch_rules.json",
        "max_runs_per_min": 6,
    },
    "error_fixes_file": "memory/error_fixes.json",  # error explainer ki seekhi hui fixes
}


class Config:
    def __init__(self) -> None:
        self._d: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self, path: str | Path | None = None) -> None:
        p = Path(path) if path else ROOT / "config.json"
        if p.exists():
            self._d.update(json.loads(p.read_text(encoding="utf-8")))

    def get(self, key: str, default: Any = None) -> Any:
        return self._d.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._d[key] = value

    def save(self, path: str | Path | None = None) -> Path:
        """config.json par likho (Settings tab isi ko use karta hai)."""
        p = Path(path) if path else ROOT / "config.json"
        p.write_text(json.dumps(self._d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return p

    # ---------- paths ----------
    def _dir(self, key: str) -> Path:
        p = Path(self._d[key])
        if not p.is_absolute():
            p = ROOT / p
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def log_dir(self) -> Path:
        return self._dir("log_dir")

    @property
    def data_dir(self) -> Path:
        return self._dir("data_dir")

    @property
    def backup_dir(self) -> Path:
        return self._dir("backup_dir")

    @property
    def allowed_roots(self) -> list[Path]:
        roots = []
        for p in self._d.get("allowed_paths", []):
            pp = Path(os.path.expandvars(str(p))).expanduser()
            if not pp.is_absolute():
                pp = ROOT / pp
            roots.append(pp.resolve())
        return roots

    @property
    def workdir(self) -> Path:
        """Default folder: relative paths yahin se resolve hote hain."""
        roots = self.allowed_roots
        base = roots[0] if roots else ROOT
        base.mkdir(parents=True, exist_ok=True)
        return base

    def user_path(self, p: str | Path) -> Path:
        pp = Path(os.path.expandvars(str(p))).expanduser()
        if not pp.is_absolute():
            pp = self.workdir / pp
        return pp.resolve()

    def is_within_allowed(self, p: str | Path) -> bool:
        target = os.path.normcase(str(Path(p).resolve()))
        for r in self.allowed_roots:
            root = os.path.normcase(str(r)).rstrip(os.sep)
            if target == root or target.startswith(root + os.sep):
                return True
        return False


cfg = Config()
