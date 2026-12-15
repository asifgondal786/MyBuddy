"""Win32 window control — koi package nahi, sirf ctypes.

Buddy isi se "meri saari apps" ko dekhta hai: kaunsi window khuli hai, kis app ki
hai, usay saamne laana, aur usme keys bhejna (jaise Allow dialog par Enter).
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass

from core.keys import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, parse

SW_RESTORE = 9
WM_CLOSE = 0x0010
KEYEVENTF_KEYUP = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
VK_MENU = 0x12

# Allow/permission dialogs ke default title patterns.
ALLOW_PATTERNS = (
    "allow", "permission", "approve", "grant access", "trust", "confirm",
    "continue?", "are you sure", "sign in", "authorize",
)


@dataclass
class Window:
    hwnd: int
    title: str
    pid: int
    process: str

    def line(self) -> str:
        return f"{self.title[:60]:<62}{self.process or '?':<20}{self.pid}"


def _u32():
    return ctypes.WinDLL("user32", use_last_error=True)


def _k32():
    return ctypes.WinDLL("kernel32", use_last_error=True)


def _process_name(pid: int) -> str:
    k32 = _k32()
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(size.value)
        if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return ""
        return os.path.basename(buf.value)
    finally:
        k32.CloseHandle(h)


def list_windows(match: str = "", include_empty: bool = False) -> list[Window]:
    """Z-order ke hisab se upar wali windows pehle."""
    if os.name != "nt":
        return []
    u32 = _u32()
    out: list[Window] = []
    own = os.getpid()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _l):
        if not u32.IsWindowVisible(hwnd):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        if n == 0 and not include_empty:
            return True
        title = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, title, n + 1)
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own and not include_empty:
            return True  # apni hi window
        text = title.value.strip()
        if match and match.lower() not in text.lower():
            return True
        out.append(Window(int(hwnd), text, int(pid.value), _process_name(int(pid.value))))
        return True

    u32.EnumWindows(cb, 0)
    return out


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) — minimized/off-screen par None (Phase 13.2)."""
    if os.name != "nt" or not hwnd:
        return None
    try:
        r = wintypes.RECT()
        if not _u32().GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        left, top, right, bottom = int(r.left), int(r.top), int(r.right), int(r.bottom)
    except Exception:
        return None
    if right - left <= 0 or bottom - top <= 0 or left < -10000 or top < -10000:
        return None  # minimized window
    return left, top, right, bottom


def foreground_window() -> int:
    if os.name != "nt":
        return 0
    return int(_u32().GetForegroundWindow() or 0)


def describe_window(hwnd: int) -> Window | None:
    """Ek hwnd ki title/pid/process — kisi bhi window ke liye (visible ho ya na ho)."""
    if os.name != "nt" or not hwnd:
        return None
    u32 = _u32()
    n = u32.GetWindowTextLengthW(hwnd)
    title = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(hwnd, title, n + 1)
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return Window(int(hwnd), title.value.strip(), int(pid.value), _process_name(int(pid.value)))


def find_window(match: str) -> Window | None:
    """Title ya process naam se sab se upar wali window."""
    if not match:
        return None
    needle = match.strip().lower()
    wins = list_windows()
    for w in wins:  # pehle title
        if needle in w.title.lower():
            return w
    for w in wins:  # phir app ka naam
        if needle in w.process.lower():
            return w
    return None


def focus_window(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    u32 = _u32()
    u32.ShowWindow(hwnd, SW_RESTORE)
    if u32.SetForegroundWindow(hwnd):
        return True
    # Windows foreground lock: ek ALT dabana ijazat de deta hai.
    u32.keybd_event(VK_MENU, 0, 0, 0)
    u32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.05)
    return bool(u32.SetForegroundWindow(hwnd))


def close_window(hwnd: int) -> bool:
    """WM_CLOSE — app ko mauqa milta hai ke "save karna hai?" poochh le."""
    if os.name != "nt" or not hwnd:
        return False
    u32 = _u32()
    u32.PostMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    ]
    return bool(u32.PostMessageW(hwnd, WM_CLOSE, 0, 0))


def send_combo(spec: str, pause: float = 0.02) -> str:
    """'enter' / 'alt+y' / 'ctrl+shift+p' -> foreground window par bhejo."""
    if os.name != "nt":
        return "send_keys sirf Windows pe"
    try:
        mods, key = parse(spec)
    except ValueError as e:
        return str(e)
    if not key:
        return "Koi key nahi di (jaise enter, alt+y, ctrl+s)"
    u32 = _u32()
    order = [MOD_CONTROL, MOD_ALT, MOD_SHIFT, MOD_WIN]
    vk_mods = {MOD_CONTROL: 0x11, MOD_ALT: 0x12, MOD_SHIFT: 0x10, MOD_WIN: 0x5B}
    pressed = [vk_mods[m] for m in order if mods & m]
    try:
        for vk in pressed:
            u32.keybd_event(vk, 0, 0, 0)
            time.sleep(pause)
        u32.keybd_event(key, 0, 0, 0)
        time.sleep(pause)
        u32.keybd_event(key, 0, KEYEVENTF_KEYUP, 0)
    finally:
        for vk in reversed(pressed):
            time.sleep(pause)
            u32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    return ""


def is_allow_dialog(title: str, patterns=ALLOW_PATTERNS) -> bool:
    low = (title or "").lower()
    return bool(low) and any(p in low for p in patterns)


def find_allow_dialog(patterns=ALLOW_PATTERNS) -> Window | None:
    """Sab se upar wali window jo allow/permission jaisi lage."""
    for w in list_windows():
        if is_allow_dialog(w.title, patterns):
            return w
    return None
