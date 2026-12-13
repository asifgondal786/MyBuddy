"""Windows login pe Buddy window kholne ka shortcut, aur Desktop ka icon."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import uuid
from ctypes import wintypes
from pathlib import Path

from core.config import ROOT

_OFF = ROOT / "memory" / "startup.off"

# {B4BFCC3A-DB2C-424C-B029-7FE99A87C641} = Desktop (shell ki asli jagah)
_FOLDERID_DESKTOP = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"


def shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup/Buddy.lnk"


def desktop_shortcut_path() -> Path | None:
    folder = desktop_dir()
    return folder / "Buddy.lnk" if folder else None


def desktop_dir() -> Path | None:
    """Asli Desktop — OneDrive wala bhi. Andaza nahi, shell se poochhte hain."""
    try:
        found = _known_folder(_FOLDERID_DESKTOP)
    except OSError:
        found = None
    if found and Path(found).is_dir():
        return Path(found)
    for base in (os.environ.get("OneDrive"), os.environ.get("USERPROFILE")):
        if base and (Path(base) / "Desktop").is_dir():
            return Path(base) / "Desktop"
    return None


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
    return _make_link(link, "Buddy local assistant")


def set_desktop_shortcut(enabled: bool = True) -> str | None:
    """Desktop par Buddy ka icon — jab chaho wahin se kholo."""
    link = desktop_shortcut_path()
    if link is None:
        return "Desktop folder nahi mila"
    if not enabled:
        try:
            link.unlink(missing_ok=True)
        except OSError as e:
            return f"Icon nahi hata: {e}"
        return None
    try:
        return _make_link(link, "Buddy — local assistant (control panel)")
    except OSError as e:
        return f"Desktop icon nahi bana: {e}"


def _make_link(link: Path, description: str) -> str | None:
    """pythonw main.py ka .lnk — Buddy ke amber icon ke saath."""
    icon = ""
    try:
        from ui.icon import ensure_icon

        made = ensure_icon()
        icon = str(made) if made else ""
    except Exception:  # icon na bane to bhi shortcut chalega
        icon = ""
    script = _link_script(link, description, icon)
    link.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not link.exists():
        detail = (result.stderr or result.stdout or "shortcut nahi bana").strip()
        return detail
    return None


def _link_script(link: Path, description: str, icon: str = "") -> str:
    """WScript.Shell ke liye chhota PowerShell script (test isi ko dekhta hai)."""
    main = ROOT / "main.py"
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('"
        + _ps(link)
        + "')\n"
        "$s.TargetPath = '" + _ps(pythonw_path()) + "'\n"
        "$s.Arguments = '\"" + _ps(main) + "\"'\n"
        "$s.WorkingDirectory = '" + _ps(ROOT) + "'\n"
        "$s.WindowStyle = 1\n"
        "$s.Description = '" + _ps(description) + "'\n"
    )
    if icon:
        script += "$s.IconLocation = '" + _ps(icon) + ",0'\n"
    return script + "$s.Save()\n"


def ensure_startup_default() -> str | None:
    """Pehli dafa shortcut banao. User ne off kiya ho to dobara mat banao."""
    try:
        if _OFF.exists() or shortcut_path().exists():
            return None
        return set_startup(True)
    except OSError as e:  # powershell na mile to window phir bhi khule
        return f"Startup shortcut nahi bana: {e}"


def _known_folder(folder_id: str) -> str | None:
    """SHGetKnownFolderPath — OneDrive/redirect wala asli raasta."""
    if os.name != "nt":
        return None

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    u = uuid.UUID(folder_id)
    g = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    out = ctypes.c_wchar_p()
    hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out))
    if hr != 0 or not out.value:
        return None
    try:
        return str(out.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(out)


def _ps(path: Path | str) -> str:
    return str(path).replace("'", "''")
