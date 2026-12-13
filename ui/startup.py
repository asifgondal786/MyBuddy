"""Windows login pe Buddy window kholne ka shortcut."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from core.config import ROOT

_OFF = ROOT / "memory" / "startup.off"


def shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup/Buddy.lnk"


def pythonw_path() -> Path:
    exe = Path(sys.executable)
    windowed = exe.with_name("pythonw.exe")
    return windowed if windowed.exists() else exe


def startup_enabled() -> bool:
    return shortcut_path().exists()


def set_startup(enabled: bool) -> str | None:
    link = shortcut_path()
    _OFF.parent.mkdir(parents=True, exist_ok=True)
    if not enabled:
        link.unlink(missing_ok=True)
        _OFF.write_text("off", encoding="utf-8")
        return None
    if _OFF.exists():
        _OFF.unlink()
    if not os.environ.get("APPDATA"):
        return "APPDATA missing"
    main = ROOT / "main.py"
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('"
        + _ps(link)
        + "')\n"
        "$s.TargetPath = '" + _ps(pythonw_path()) + "'\n"
        "$s.Arguments = '\"" + _ps(main) + "\"'\n"
        "$s.WorkingDirectory = '" + _ps(ROOT) + "'\n"
        "$s.WindowStyle = 1\n"
        "$s.Description = 'Buddy local assistant'\n"
        "$s.Save()\n"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not link.exists():
        detail = (result.stderr or result.stdout or "shortcut nahi bana").strip()
        return detail
    return None


def ensure_startup_default() -> str | None:
    """Pehli dafa shortcut banao. User ne off kiya ho to dobara mat banao."""
    try:
        if _OFF.exists() or shortcut_path().exists():
            return None
        return set_startup(True)
    except OSError as e:  # powershell na mile to window phir bhi khule
        return f"Startup shortcut nahi bana: {e}"


def _ps(path: Path | str) -> str:
    return str(path).replace("'", "''")
