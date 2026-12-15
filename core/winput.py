"""Win32 SendInput (Phase 13.2): mouse click + unicode text typing — sirf Windows, pure ctypes.

Refuse: non-Windows, target elevated & Buddy normal, sensitive window. Click ke baad cursor
wapas apni jagah. Naye features `keybd_event` wala purana `send_combo` use nahi karte.
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from typing import Any

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_RETURN = 0x0D


class InputError(RuntimeError):
    """Input bhejne ki ijazat nahi / API fail."""


class _Key(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _InputUnion(ctypes.Union):
    _fields_ = [("ki", _Key), ("mi", _Mouse)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


def build_key_events(text: str) -> list[tuple[str, int, int, int]]:
    """Unicode text -> [("key", vk, scan, flags)] — Enter newline ke liye, baqi KEYEVENTF_UNICODE."""
    events: list[tuple[str, int, int, int]] = []
    for ch in text:
        if ch == "\r":
            continue
        if ch == "\n":
            events.append(("key", VK_RETURN, 0, 0))
            events.append(("key", VK_RETURN, 0, KEYEVENTF_KEYUP))
            continue
        code = ord(ch)
        events.append(("key", 0, code, KEYEVENTF_UNICODE))
        events.append(("key", 0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    return events


def build_click_events() -> list[tuple[str, int, int, int]]:
    return [("mouse", 0, 0, MOUSEEVENTF_LEFTDOWN), ("mouse", 0, 0, MOUSEEVENTF_LEFTUP)]


class WinApi:
    """Asli user32 wrapper (sirf Windows)."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise InputError("SendInput sirf Windows par chalta hai")
        self.u32 = ctypes.WinDLL("user32", use_last_error=True)

    def get_cursor(self) -> tuple[int, int]:
        pt = wintypes.POINT()
        if not self.u32.GetCursorPos(ctypes.byref(pt)):
            raise InputError("GetCursorPos fail")
        return int(pt.x), int(pt.y)

    def set_cursor(self, x: int, y: int) -> bool:
        return bool(self.u32.SetCursorPos(int(x), int(y)))

    def send(self, events) -> int:
        n = len(events)
        if not n:
            return 0
        arr = (_Input * n)()
        for i, (kind, vk, scan, flags) in enumerate(events):
            if kind == "mouse":
                arr[i].type = INPUT_MOUSE
                arr[i].u.mi = _Mouse(0, 0, 0, flags, 0, None)
            else:
                arr[i].type = INPUT_KEYBOARD
                arr[i].u.ki = _Key(vk, scan, flags, 0, None)
        sent = self.u32.SendInput(n, arr, ctypes.sizeof(_Input))
        if sent != n:
            raise InputError(f"SendInput ne {sent}/{n} events bheje (UIPI block?)")
        return int(sent)


def _api(api: Any = None) -> Any:
    return api if api is not None else WinApi()


def type_text(text: str, api: Any = None, delay: float = 0.01) -> tuple[bool, str]:
    """Unicode text foreground window mein. Fake api ho to ek hi send call (tests)."""
    if not text:
        return False, "text khali hai"
    events = build_key_events(text)
    try:
        a = _api(api)
        if api is not None or delay <= 0:
            a.send(events)
        else:
            for i in range(0, len(events), 2):  # 2 events = ek character (human-like delay)
                a.send(events[i:i + 2])
                time.sleep(delay)
    except InputError as e:
        return False, str(e)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    return True, ""


def click(x: int, y: int, api: Any = None, restore: bool = True, delay: float = 0.02) -> tuple[bool, str]:
    """(x, y) par left click; cursor pehle ki jagah wapas."""
    try:
        a = _api(api)
        old = a.get_cursor() if restore else None
        if not a.set_cursor(x, y):
            return False, f"cursor ({x}, {y}) par set nahi hua"
        if api is None:
            time.sleep(delay)
        a.send(build_click_events())
        if old is not None:
            if api is None:
                time.sleep(delay)
            a.set_cursor(*old)
    except InputError as e:
        return False, str(e)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    return True, ""


def target_block(hwnd: int, my_pid: int | None = None) -> str:
    """Is window par click/type kar sakte hain? (khali = haan, warna waja)."""
    if os.name != "nt":
        return "sirf Windows par"
    try:
        from core import guard, win32
        from core.probe import is_elevated
    except Exception:
        return ""
    w = win32.describe_window(hwnd)
    if w is None:
        return "window nahi mila"
    why = guard.sensitive_reason(w.title, w.process)
    if why:
        return f"sensitive window ({why}) — click/type refuse"
    me = is_elevated(my_pid if my_pid is not None else os.getpid())
    tgt = is_elevated(w.pid) if w.pid else None
    if tgt and not me:
        return f"target ({w.process or '?'}) elevated hai aur Buddy normal — UIPI keys nahi bhejne dega"
    return ""
