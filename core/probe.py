"""Eyes probe (Phase 13.0) — is PC par kaunsi layer chalti hai: UIA, OCR, keyboard.

Kuch bhi likhta ya badalta nahi: sirf check karta hai aur saaf table deta hai.
Har probe dependency-injection leta hai (fake uia / fake ocr / fake u32) taake
tests bina Windows/COM/OCR ke chal sakein.

Layers:
  uia       -> uiautomation package + COM (VS Code ka tree padhne ke liye)
  ocr       -> rapidocr_onnxruntime + Pillow (screen ka text padhne ke liye)
  keyboard  -> SendInput / keybd_event (keys bhejna, click karna)
"""
from __future__ import annotations

import ctypes
import importlib
import importlib.util
import os
import re
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from core.redact import redact

STATUS_MARK = {"ok": "[ok]", "missing": "[--]", "blocked": "[!!]", "warn": "[! ]", "skip": "[..]"}

_ACCESS_RE = re.compile(r'"editor\.accessibilitySupport"\s*:\s*"(\w+)"')


@dataclass
class Check:
    area: str
    name: str
    status: str  # ok | missing | blocked | warn | skip
    detail: str = ""

    def line(self) -> str:
        mark = STATUS_MARK.get(self.status, "[??]")
        return f"  {mark} {self.area:<8}{self.name:<28}{self.detail}"


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)
    layers: list[str] = field(default_factory=list)
    chosen: str = "none"
    notes: list[str] = field(default_factory=list)

    def area(self, name: str) -> list[Check]:
        return [c for c in self.checks if c.area == name]

    def ok(self, area: str, name: str) -> bool:
        return any(c.area == area and c.name == name and c.status == "ok" for c in self.checks)


# ---------------------------------------------------------------- helpers
def have_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _load(name: str):
    return importlib.import_module(name)


def _fg_window() -> tuple[int, str]:
    """(hwnd, title) foreground window ka — Windows par."""
    if os.name != "nt":
        return 0, ""
    try:
        from core import win32

        hwnd = win32.foreground_window()
        w = win32.describe_window(hwnd)
        return (hwnd, w.title if w else "")
    except Exception:
        return 0, ""


# ---------------------------------------------------------------- UIA
def probe_uia(has: Callable[[str], bool] = have_module, load: Callable[[str], Any] = _load,
              foreground: Callable[[], tuple[int, str]] = _fg_window) -> list[Check]:
    area = "UIA"
    if not has("uiautomation"):
        return [Check(area, "uiautomation package", "missing", "pip install uiautomation")]
    out: list[Check] = [Check(area, "uiautomation package", "ok", "mojood")]

    try:
        mod = load("uiautomation")
    except Exception as e:  # COM policy block bhi yahin pakra jata hai
        return out + [Check(area, "import / COM", "blocked", f"{type(e).__name__}: {e}")]

    hwnd, title = foreground()
    if not hwnd:
        return out + [Check(area, "foreground window", "skip", "koi active window nahi")]

    try:
        root = mod.ControlFromHandle(hwnd)
    except Exception as e:
        return out + [Check(area, "COM access", "blocked",
                            f"{type(e).__name__}: {e} (policy COM rok rahi ho sakti hai)")]
    if root is None:
        return out + [Check(area, "COM access", "blocked", "ControlFromHandle ne None diya")]

    try:
        children = list(root.GetChildren() or [])
    except Exception as e:
        return out + [Check(area, "uia tree", "blocked", f"{type(e).__name__}: {e}")]
    names = []
    for c in children[:5]:
        try:
            names.append(getattr(c, "Name", "") or getattr(c, "ControlTypeName", "?"))
        except Exception:
            continue
    out.append(Check(area, "uia tree", "ok",
                     f"'{title[:24]}' -> {len(children)} elements" + (f" ({', '.join(n[:14] for n in names[:3])})" if names else "")))

    try:
        btn = mod.ButtonControl(searchDepth=3, Name="Allow")
    except Exception as e:
        out.append(Check(area, "button by name", "blocked", f"{type(e).__name__}: {e}"))
    else:
        out.append(Check(area, "button by name", "ok" if btn else "warn",
                         "mil gaya" if btn else "is window mein 'Allow' button nahi"))
    return out


# ---------------------------------------------------------------- VS Code
def vscode_settings_paths() -> list[Path]:
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return []
    base = Path(appdata)
    return [base / "Code/User/settings.json", base / "Code - Insiders/User/settings.json"]


def vscode_exe_paths() -> list[Path]:
    local = os.environ.get("LOCALAPPDATA", "")
    pf = os.environ.get("PROGRAMFILES", "")
    pf86 = os.environ.get("PROGRAMFILES(X86)", "")
    cands = []
    for base in (local and Path(local) / "Programs", pf and Path(pf), pf86 and Path(pf86)):
        if not base:
            continue
        cands.append(base / "Microsoft VS Code/Code.exe")
        cands.append(base / "Microsoft VS Code Insiders/Code - Insiders.exe")
    return cands


def file_version(path: str | Path) -> str:
    """Code.exe ka version (version.dll, koi process nahi chalata)."""
    if os.name != "nt" or not Path(path).is_file():
        return ""
    try:
        ver = ctypes.WinDLL("version", use_last_error=True)
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        handle = wintypes.DWORD()
        size = ver.GetFileVersionInfoSizeW(str(path), ctypes.byref(handle))
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
            return ""
        ptr = ctypes.c_void_p()
        n = wintypes.UINT()
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                       ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n)) or not ptr.value:
            return ""
        raw = ctypes.string_at(ptr.value, 16)
        ms = int.from_bytes(raw[8:12], "little")
        ls = int.from_bytes(raw[12:16], "little")
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return ""


def probe_vscode(settings: list[Path] | None = None, exes: list[Path] | None = None,
                 version: Callable[[Path], str] = file_version,
                 running: Callable[[], list[str]] | None = None) -> list[Check]:
    area = "VSCode"
    out: list[Check] = []
    paths = settings if settings is not None else vscode_settings_paths()
    found = next((p for p in paths if p.is_file()), None)
    if found is None:
        out.append(Check(area, "settings.json", "missing", f"nahi mila ({len(paths)} jagah dekha)"))
    else:
        out.append(Check(area, "settings.json", "ok", str(found)))
        try:
            text = found.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            out.append(Check(area, "settings read", "blocked", str(e)))
            text = ""
        m = _ACCESS_RE.search(text)
        val = m.group(1) if m else ""
        if val == "on":
            out.append(Check(area, "accessibilitySupport", "ok", "on — tree khula hai"))
        elif val:
            out.append(Check(area, "accessibilitySupport", "warn",
                             f"{val} — 'on' karo (ya code --force-renderer-accessibility)"))
        else:
            out.append(Check(area, "accessibilitySupport", "warn",
                             "set nahi (default auto) — 'on' karo taake tree mile"))

    exe_list = exes if exes is not None else vscode_exe_paths()
    exe = next((p for p in exe_list if p.is_file()), None)
    if exe is None:
        out.append(Check(area, "Code.exe", "missing", "install nahi mila"))
    else:
        out.append(Check(area, "Code.exe", "ok", f"version {version(exe) or '?'}"))

    if running is not None:
        wins = running()
        out.append(Check(area, "chal raha hai", "ok" if wins else "skip",
                         f"{len(wins)} window" if wins else "band hai"))
    return out


def vscode_running() -> list[str]:
    try:
        from core import win32

        return [w.title for w in win32.list_windows() if w.process.lower() in ("code.exe", "code - insiders.exe")]
    except Exception:
        return []


# ---------------------------------------------------------------- OCR
def _fg_bbox() -> tuple[int, int, int, int] | None:
    if os.name != "nt":
        return None
    try:
        from core import win32

        hwnd = win32.foreground_window()
        if not hwnd:
            return None
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left < 40 or r.bottom - r.top < 40:
            return None
        return (r.left, r.top, r.right, r.bottom)
    except Exception:
        return None


def _rss_mb() -> float | None:
    try:
        import psutil  # type: ignore

        return psutil.Process().memory_info().rss / 1e6
    except Exception:
        return None


def _ocr_engine(mod):
    """rapidocr_onnxruntime: RapidOCR() -> engine(img) -> (result, elapse)."""
    return mod.RapidOCR()


def _grab_png(bbox, path: Path) -> bool:
    try:
        from PIL import ImageGrab
    except ImportError:
        return False
    try:
        img = ImageGrab.grab(bbox=bbox) if bbox else ImageGrab.grab()
        img.save(path)
        return True
    except Exception:
        return False


def probe_ocr(has: Callable[[str], bool] = have_module, load: Callable[[str], Any] = _load,
              engine_fn: Callable[[Any], Any] = _ocr_engine, bbox: Callable[[], Any] = _fg_bbox,
              grab: Callable[[Any, Path], bool] = _grab_png, rss: Callable[[], float | None] = _rss_mb,
              quick: bool = False, tmp_dir: Path | None = None) -> list[Check]:
    area = "OCR"
    out: list[Check] = []
    pkg = next((n for n in ("rapidocr_onnxruntime", "rapidocr") if has(n)), "")
    if not pkg:
        out.append(Check(area, "rapidocr package", "missing", "pip install rapidocr-onnxruntime"))
    else:
        out.append(Check(area, "rapidocr package", "ok", pkg))
    if not has("onnxruntime"):
        out.append(Check(area, "onnxruntime", "missing", "pip install onnxruntime"))
    else:
        out.append(Check(area, "onnxruntime", "ok", "mojood"))
    if not has("PIL"):
        out.append(Check(area, "screen capture (Pillow)", "missing", "pip install pillow"))
    else:
        out.append(Check(area, "screen capture (Pillow)", "ok", "mojood"))

    if not pkg or not has("onnxruntime") or not has("PIL"):
        out.append(Check(area, "ocr run", "skip", "packages ke bagair nahi chalta"))
        return out
    if quick:
        out.append(Check(area, "ocr run", "skip", "quick mode — chala kar nahi dekha"))
        return out

    import tempfile

    t0 = time.time()
    before = rss()
    try:
        mod = load(pkg)
        eng = engine_fn(mod)
        with tempfile.TemporaryDirectory(dir=str(tmp_dir) if tmp_dir else None) as td:
            shot = Path(td) / "probe.png"
            if not grab(bbox(), shot):
                return out + [Check(area, "ocr run", "blocked", "screenshot nahi liya ja saka")]
            res, _elapse = eng(str(shot))
        lines = [r[1] for r in (res or []) if len(r) > 1]
    except Exception as e:
        return out + [Check(area, "ocr run", "blocked", f"{type(e).__name__}: {e}")]
    dt = time.time() - t0
    after = rss()
    mem = ""
    if before is not None and after is not None:
        mem = f", RAM +{max(0.0, after - before):.0f}MB"
    out.append(Check(area, "ocr run", "ok", f"{len(lines)} lines, {dt:.1f}s{mem}"))
    return out


# ---------------------------------------------------------------- input
def is_elevated(pid: int) -> bool | None:
    """Process admin (elevated) hai ya nahi. Pata na chale to None."""
    if os.name != "nt" or not pid:
        return None
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            tok = wintypes.HANDLE()
            if not adv.OpenProcessToken(wintypes.HANDLE(h), 0x0008, ctypes.byref(tok)):
                return None
            try:
                elev = wintypes.DWORD()
                size = wintypes.DWORD()
                if not adv.GetTokenInformation(tok, 20, ctypes.byref(elev), ctypes.sizeof(elev), ctypes.byref(size)):
                    return None
                return bool(elev.value)
            finally:
                k32.CloseHandle(tok)
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None


def _u32():
    return ctypes.WinDLL("user32", use_last_error=True)


def probe_input(u32: Any = None, fg_info: Callable[[], Any] | None = None,
                elevated: Callable[[int], bool | None] = is_elevated,
                my_pid: int | None = None) -> list[Check]:
    area = "input"
    if os.name != "nt":
        return [Check(area, "Win32 input", "skip", "sirf Windows par")]
    u = u32 or _u32()
    out: list[Check] = []

    # SendInput(0, None, 0) -> 0 + ERROR_INVALID_PARAMETER: API callable hai, koi key nahi bheji.
    try:
        u.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
        u.SendInput.restype = wintypes.UINT
        u.SendInput(0, None, 0)
        out.append(Check(area, "SendInput", "ok", "callable (kuch bheja nahi)"))
    except Exception as e:
        out.append(Check(area, "SendInput", "blocked", f"{type(e).__name__}: {e}"))

    try:
        pt = wintypes.POINT()
        ok = u.GetCursorPos(ctypes.byref(pt))
        out.append(Check(area, "cursor", "ok" if ok else "warn",
                         f"({pt.x}, {pt.y})" if ok else "GetCursorPos fail"))
        has_set = hasattr(u, "SetCursorPos")
        out.append(Check(area, "SetCursorPos", "ok" if has_set else "missing",
                         "mojood" if has_set else "nahi mila"))
    except Exception as e:
        out.append(Check(area, "cursor", "blocked", f"{type(e).__name__}: {e}"))

    me = elevated(my_pid if my_pid is not None else os.getpid())
    out.append(Check(area, "mera process", "ok" if me is not None else "skip",
                     ("elevated (admin)" if me else "normal") if me is not None else "pata nahi chala"))

    info = fg_info() if fg_info is not None else _fg_window_info()
    if info is None:
        out.append(Check(area, "foreground", "skip", "koi active window nahi"))
    else:
        hwnd, title, pid, proc = info
        target = elevated(pid) if pid else None
        if target:
            out.append(Check(area, "foreground", "warn",
                             f"{proc or title[:20]} elevated hai — UIPI keys nahi bhejne dega"))
        else:
            out.append(Check(area, "foreground", "ok", f"{proc or '?'} — {title[:28]}"))
    return out


def _fg_window_info():
    if os.name != "nt":
        return None
    try:
        from core import win32

        w = win32.describe_window(win32.foreground_window())
        return (w.hwnd, w.title, w.pid, w.process) if w else None
    except Exception:
        return None


# ---------------------------------------------------------------- report
def pick_layers(checks: list[Check]) -> list[str]:
    ok = {(c.area, c.name) for c in checks if c.status == "ok"}
    layers = []
    if ("UIA", "uia tree") in ok:
        layers.append("uia")
    if ("OCR", "ocr run") in ok:
        layers.append("ocr")
    if ("input", "SendInput") in ok:
        layers.append("keyboard")
    return layers


def _notes(checks: list[Check]) -> list[str]:
    notes: list[str] = []
    st = {(c.area, c.name): c.status for c in checks}
    if st.get(("UIA", "uia tree")) != "ok":
        notes.append("UIA ke liye: pip install uiautomation (phir VS Code mein editor.accessibilitySupport = \"on\")")
    if st.get(("OCR", "ocr run")) != "ok":
        notes.append("Screen ka text padhne ke liye: pip install rapidocr-onnxruntime")
    for c in checks:
        if c.area == "VSCode" and c.name == "accessibilitySupport" and c.status == "warn":
            notes.append("VS Code: settings.json mein \"editor.accessibilitySupport\": \"on\" daalo, ya `code --force-renderer-accessibility` se kholo")
            break
    return notes


def _safe(fn, area: str, **kw) -> list[Check]:
    try:
        return fn(**kw)
    except Exception as e:  # ek probe toote to baqi na rukein
        return [Check(area, "probe", "blocked", f"{type(e).__name__}: {e}")]


def run_probe(quick: bool = False, **over: Callable) -> Report:
    """Saare probes chalao. `over` se koi bhi probe fn replace ho sakta hai (tests)."""
    checks: list[Check] = []
    checks += _safe(over.get("uia", probe_uia), "UIA")
    checks += _safe(over.get("vscode", probe_vscode), "VSCode")
    checks += _safe(over.get("ocr", probe_ocr), "OCR", quick=quick)
    checks += _safe(over.get("input", probe_input), "input")
    layers = pick_layers(checks)
    chosen = next((l for l in ("uia", "ocr", "keyboard") if l in layers), "none")
    return Report(checks=checks, layers=layers, chosen=chosen, notes=_notes(checks))


def print_report(report: Report, out: Callable[[str], Any] = print) -> None:
    out("Buddy — Eyes probe (Phase 13.0) — kuch bhi badla nahi gaya\n")
    area = ""
    for c in report.checks:
        if c.area != area:
            area = c.area
            out(f"\n{area}")
        out(c.line())
    out("")
    out("  Layers: " + (", ".join(report.layers) if report.layers else "koi nahi"))
    out(f"  Chuna gaya layer: {report.chosen}")
    if report.notes:
        out("\n  Aage kya karo:")
        for n in report.notes:
            out("   - " + n)
    out("")


def summary_lines(report: Report) -> list[tuple[bool | None, str, str]]:
    """Doctor ke liye: (ok?, label, detail) ki chhoti list."""
    have = {l: (l in report.layers) for l in ("uia", "ocr", "keyboard")}
    label = {"uia": "UIA (app tree)", "ocr": "OCR (screen text)", "keyboard": "keyboard (SendInput)"}
    hint = {"uia": "pip install uiautomation", "ocr": "pip install rapidocr-onnxruntime",
            "keyboard": "Windows only"}
    rows: list[tuple[bool | None, str, str]] = []
    area_of = {"uia": "UIA", "ocr": "OCR", "keyboard": "input"}
    cached: dict = {}
    try:  # quick probe mein OCR run skip hota hai — cached status (13.1b) dikha do
        from core import capabilities as _cap

        cached = (_cap.load() or {}).get("status") or {}
    except Exception:
        cached = {}
    for l in ("uia", "ocr", "keyboard"):
        if have[l]:
            extra = ""
            if l == "ocr":
                run = next((c for c in report.checks if c.area == "OCR" and c.name == "ocr run"), None)
                extra = f" ({run.detail})" if run else ""
            rows.append((True, label[l], "chalti hai" + extra))
        else:
            bad = next((c for c in report.checks if c.area == area_of[l] and c.status in ("blocked", "missing")), None)
            cst = cached.get(l) if isinstance(cached, dict) else None
            if bad is not None:
                rows.append((None, label[l], f"{bad.status}: {bad.detail}"))
            elif l == "ocr" and isinstance(cst, dict) and cst.get("status") in ("works", "on-demand"):
                rows.append((None, label[l], f"{cst['status']} (cached: {cst.get('reason', '')}) — `--probe` se taaza karo"))
            else:
                rows.append((None, label[l], hint[l]))
    for c in report.checks:
        if c.area == "VSCode" and c.name == "accessibilitySupport":
            rows.append((True if c.status == "ok" else None, "VS Code accessibility", c.detail))
    rows.append((report.chosen != "none", "chuna gaya layer", report.chosen))
    return rows


# ---------------------------------------------------------------- VS Code tree (13.1b)
_TREE_KEYWORDS = ("chat", "copilot", "allow", "approve", "run", "accept", "reject", "keep", "undo",
                  "claude", "cline", "agent", "ask", "edit", "terminal", "continue")


def _walk_tree(root, max_nodes: int = 400, max_depth: int = 12) -> list[tuple[str, str]]:
    """BFS: (name, control_type) — uiautomation controls ke GetChildren se."""
    out: list[tuple[str, str]] = []
    queue: list[tuple[Any, int]] = [(root, 0)]
    while queue and len(out) < max_nodes:
        node, depth = queue.pop(0)
        try:
            name = str(getattr(node, "Name", "") or "")
            ctype = str(getattr(node, "ControlTypeName", "") or type(node).__name__)
        except Exception:
            continue
        if name:
            out.append((name, ctype))
        if depth >= max_depth:
            continue
        try:
            kids = list(node.GetChildren() or [])
        except Exception:
            kids = []
        queue.extend((k, depth + 1) for k in kids)
    return out


def _code_windows() -> list[tuple[int, str]]:
    try:
        from core import win32

        return [(w.hwnd, w.title) for w in win32.list_windows()
                if w.process.lower() in ("code.exe", "code - insiders.exe")]
    except Exception:
        return []


def probe_vscode_tree(has: Callable[[str], bool] = have_module, load: Callable[[str], Any] = _load,
                      windows: Callable[[], list[tuple[int, str]]] | None = None,
                      root_fn: Callable[[int], Any] | None = None, max_nodes: int = 400) -> list[str]:
    """VS Code ki khuli window ke UIA tree mein chat panel ke text/button dikhte hain? (sirf report)"""
    if not has("uiautomation"):
        return ["UIA package nahi (pip install uiautomation) — tree nahi padha ja sakta."]
    try:
        mod = load("uiautomation")
    except Exception as e:
        return [f"UIA load nahi hua (blocked): {type(e).__name__}: {e}"]
    wins = (windows or _code_windows)()
    if not wins:
        return ["VS Code ki koi window khuli nahi — VS Code kholo, Copilot Chat panel kholo, phir dobara."]
    get_root = root_fn or (lambda hwnd: mod.ControlFromHandle(hwnd))
    lines: list[str] = []
    for hwnd, title in wins[:3]:
        try:
            nodes = _walk_tree(get_root(hwnd), max_nodes=max_nodes)
        except Exception as e:
            lines.append(f"'{title[:40]}': tree nahi mila — {type(e).__name__}: {e}")
            continue
        names = [redact(n) for n, _ in nodes]
        hits = sorted({n[:60] for n in names if any(k in n.lower() for k in _TREE_KEYWORDS)})
        lines.append(f"'{title[:40]}': {len(nodes)} named elements")
        if hits:
            lines.append("  chat/approval jaisa text: " + "; ".join(hits[:8]) + (" …" if len(hits) > 8 else ""))
            lines.append("  chat panel ke naam tree mein dikh rahe hain: HAAN")
        else:
            lines.append("  chat/approval jaisa koi naam nahi mila — editor.accessibilitySupport \"on\" karo, "
                         "VS Code restart karo, phir dobara.")
    return lines
