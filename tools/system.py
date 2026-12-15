"""System tools: system_info, open_app/url/folder, clipboard, screenshot."""
import os
import platform
import shutil
import shlex
import subprocess
import sys
import time
import webbrowser
from urllib.parse import urlparse

from core.config import cfg
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

IS_WIN = os.name == "nt"


@register
class SystemInfo(Tool):
    name = "system_info"
    description = "CPU, RAM, disk, battery aur top processes (psutil ho to zyada detail)."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        lines = [f"OS: {platform.system()} {platform.release()}", f"Python: {sys.version.split()[0]}",
                 f"CPU cores: {os.cpu_count()}"]
        anchor = os.path.abspath(os.sep)
        du = shutil.disk_usage(anchor)
        lines.append(f"Disk {anchor}: {du.free / 1e9:.1f} GB free / {du.total / 1e9:.1f} GB")
        if psutil:
            lines.append(f"CPU use: {psutil.cpu_percent(interval=0.3)}%")
            vm = psutil.virtual_memory()
            lines.append(f"RAM: {vm.used / 1e9:.1f} / {vm.total / 1e9:.1f} GB ({vm.percent}%)")
            try:
                b = psutil.sensors_battery()
                if b:
                    lines.append(f"Battery: {b.percent:.0f}% ({'charging' if b.power_plugged else 'on battery'})")
            except Exception:
                pass
            procs = []
            for p in psutil.process_iter(["name", "memory_info"]):
                try:
                    procs.append((p.info["memory_info"].rss, p.info["name"]))
                except Exception:
                    continue
            procs.sort(reverse=True)
            lines.append("Top RAM processes: " + ", ".join(f"{n} ({m / 1e6:.0f}MB)" for m, n in procs[:5]))
        else:
            lines.append("(psutil install karo: CPU/RAM/battery/process info ke liye)")
        return Result.success("\n".join(lines))


def _open_path(target: str) -> None:
    if IS_WIN:
        os.startfile(target)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@register
class OpenApp(Tool):
    name = "open_app"
    description = "Koi app/exe kholta hai, jaise notepad, code, chrome."
    risk_level = Risk.MEDIUM
    args_schema = {
        "app": arg("str", "App ka naam ya path", required=True),
        "args": arg("str", "Optional arguments"),
    }
    command_args = ("app", "args")

    def run(self, app, args=None):
        extra = shlex.split(args, posix=not IS_WIN) if args else []
        try:
            if IS_WIN and not extra:
                os.startfile(app)  # type: ignore[attr-defined]
            else:
                subprocess.Popen([app, *extra])
        except (OSError, FileNotFoundError) as e:
            return Result.failure(f"App nahi khul saki: {e}")
        return Result.success(f"Khol diya: {app} {args or ''}".strip())


@register
class OpenUrl(Tool):
    name = "open_url"
    description = "URL default browser mein kholta hai."
    risk_level = Risk.SAFE
    args_schema = {"url": arg("str", "http/https URL", required=True)}
    rest_arg = "url"

    def run(self, url):
        if "://" not in url:
            url = "https://" + url
        if urlparse(url).scheme not in ("http", "https"):
            return Result.failure("Sirf http/https URLs allowed hain.")
        ok = webbrowser.open(url)
        return Result.success(f"Browser mein khola: {url}") if ok else Result.failure("Browser nahi khul saka.")


@register
class OpenFolder(Tool):
    name = "open_folder"
    description = "Folder file explorer mein kholta hai."
    risk_level = Risk.SAFE
    args_schema = {"path": arg("str", "Folder path", default=".")}
    rest_arg = "path"

    def run(self, path):
        p = cfg.user_path(path)
        if not p.is_dir():
            return Result.failure(f"Folder nahi mila: {p}")
        try:
            _open_path(str(p))
        except OSError as e:
            return Result.failure(str(e))
        return Result.success(f"Khola: {p}")


def _clip_get() -> str:
    try:
        import pyperclip  # type: ignore
        return pyperclip.paste()
    except ImportError:
        pass
    if IS_WIN:
        cmd = ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"]
    elif sys.platform == "darwin":
        cmd = ["pbpaste"]
    elif shutil.which("wl-paste"):
        cmd = ["wl-paste"]
    else:
        cmd = ["xclip", "-selection", "clipboard", "-o"]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def _clip_set(text: str) -> None:
    try:
        import pyperclip  # type: ignore
        pyperclip.copy(text)
        return
    except ImportError:
        pass
    if IS_WIN:
        cmd = ["clip"]
    elif sys.platform == "darwin":
        cmd = ["pbcopy"]
    elif shutil.which("wl-copy"):
        cmd = ["wl-copy"]
    else:
        cmd = ["xclip", "-selection", "clipboard"]
    subprocess.run(cmd, input=text.encode("utf-16le" if IS_WIN else "utf-8"), check=True)


@register
class ClipboardGet(Tool):
    name = "clipboard_get"
    description = "Clipboard ka text padhta hai."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        try:
            return Result.success(_clip_get())
        except Exception as e:
            return Result.failure(f"Clipboard nahi pada ja saka: {e}. (pip install pyperclip)")


@register
class ClipboardSet(Tool):
    name = "clipboard_set"
    description = "Clipboard mein text rakhta hai."
    risk_level = Risk.MEDIUM
    args_schema = {"text": arg("str", "Text", required=True)}
    rest_arg = "text"

    def run(self, text):
        try:
            _clip_set(text)
        except Exception as e:
            return Result.failure(f"Clipboard set nahi hua: {e}. (pip install pyperclip)")
        return Result.success("Clipboard mein rakh diya.")


def _grab(bbox=None):
    """Pillow ImageGrab (tests mein patch hota hai)."""
    from PIL import ImageGrab

    return ImageGrab.grab(bbox=bbox) if bbox else ImageGrab.grab()


@register
class Screenshot(Tool):
    name = "screenshot"
    description = ("Screen/window/region ka screenshot (Pillow). Default save NAHI hota; save=true par "
                   "logs/screenshots mein. Sensitive window refuse.")
    risk_level = Risk.MEDIUM
    args_schema = {
        "window": arg("str", "Window ka title/process (khali = poori screen)", default=""),
        "region": arg("str", "x,y,w,h (khali = poori screen)", default=""),
        "save": arg("bool", "File par save karo (default nahi)", default=False),
    }

    def run(self, window="", region="", save=False):
        bbox = None
        label = "poori screen"
        if window:
            from tools.screen import _guard, resolve_window

            win, err = resolve_window(window)
            if err:
                return Result.failure(err)
            bad = _guard(win)
            if bad:
                return Result.failure(bad)
            from core import win32

            bbox = win32.window_rect(win["hwnd"])
            if not bbox:
                return Result.failure("Window ka rect nahi mila (minimized?)")
            label = f"window {win['title'][:40]!r}"
        elif region:
            parts = [p.strip() for p in str(region).split(",")]
            try:
                x, y, w, h = (int(float(p)) for p in parts)
            except Exception:
                return Result.failure("region 'x,y,w,h' format mein do (jaise 0,0,800,600)")
            if w <= 0 or h <= 0:
                return Result.failure("region ki width/height > 0 honi chahiye")
            bbox = (x, y, x + w, y + h)
            label = f"region {w}x{h} @ {x},{y}"
        else:
            try:  # poori screen: foreground sensitive ho to refuse
                from core import guard, win32

                fg = win32.foreground_window()
                w = win32.describe_window(fg) if fg else None
                why = guard.sensitive_reason(w.title, w.process) if w else ""
                if why:
                    return Result.failure(f"Foreground sensitive window ({why}) — screenshot refuse.")
            except Exception:
                pass
        try:
            img = _grab(bbox)
        except ImportError:
            return Result.failure("Pillow install karo: pip install pillow")
        except Exception as e:
            return Result.failure(f"Screenshot fail: {type(e).__name__}: {e}")
        size = tuple(getattr(img, "size", (0, 0)))
        if not save:
            return Result.success(
                f"Screenshot liya ({size[0]}x{size[1]}, {label}) — save nahi kiya "
                "(save=true karo to logs/screenshots mein jayega).",
                size=list(size), bbox=list(bbox) if bbox else None, saved=False)
        d = cfg.log_dir / "screenshots"
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"shot_{time.strftime('%Y%m%d_%H%M%S')}.png"
        try:
            img.save(f)
        except Exception as e:
            return Result.failure(f"Screenshot save fail: {e}")
        return Result.success(f"Saved: {f}", path=str(f), size=list(size), saved=True)
