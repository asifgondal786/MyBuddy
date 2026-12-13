"""Global hotkey — Win32 RegisterHotKey, koi package nahi.

RegisterHotKey poore system par kaam karta hai: Buddy window minimize ho, chhupi
ho, ya focus kisi aur app par ho — "Ctrl+Alt+B" dabate hi callback chalta hai.

Har hotkey apne thread mein rehta hai kyunki Windows hotkey ka message usi thread
ke queue mein aata hai jisne register kiya ho.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
from ctypes import wintypes

log = logging.getLogger("jarvis.hotkey")

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_NAMED = {
    "space": 0x20, "tab": 0x09, "enter": 0x0D, "return": 0x0D,
    "esc": 0x1B, "escape": 0x1B, "insert": 0x2D, "delete": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}


def _vk(key: str) -> int:
    if len(key) == 1 and key.isalnum():
        return ord(key.upper())
    if key in _NAMED:
        return _NAMED[key]
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return 0x70 + int(key[1:]) - 1
    raise ValueError(f"Key samajh nahi aya: {key!r}")


def parse(spec: str) -> tuple[int, int]:
    """'ctrl+alt+b' -> (modifiers, virtual key). Khali spec -> (0, 0) = band."""
    spec = (spec or "").strip().lower()
    if not spec:
        return 0, 0
    mods = 0
    key = ""
    for part in spec.replace(" ", "").split("+"):
        if not part:
            raise ValueError(f"Hotkey ghalat hai: {spec!r}")
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part in ("win", "windows", "super"):
            mods |= MOD_WIN
        elif key:
            raise ValueError(f"Hotkey mein ek hi asli key ho sakti hai: {spec!r}")
        else:
            key = part
    if not key:
        raise ValueError("Hotkey mein ek asli key chahiye, jaise ctrl+alt+b")
    return mods, _vk(key)


def pretty(spec: str) -> str:
    """'ctrl+alt+b' -> 'Ctrl+Alt+B' (status line ke liye)."""
    mods = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift",
            "win": "Win", "windows": "Win", "super": "Win"}
    names = {"esc": "Esc", "escape": "Esc", "enter": "Enter", "return": "Enter",
             "pageup": "PgUp", "pagedown": "PgDn", "space": "Space", "tab": "Tab"}
    bits = []
    for part in (spec or "").replace(" ", "").split("+"):
        if not part:
            continue
        low = part.lower()
        bits.append(mods.get(low) or names.get(low) or part.upper())
    return "+".join(bits)


class Hotkey:
    def __init__(self, spec: str = "ctrl+alt+b", on_press=None) -> None:
        self.spec = spec
        self.mods, self.vk = parse(spec)
        self.on_press = on_press
        self.error = ""
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._ready = threading.Event()

    @property
    def enabled(self) -> bool:
        return bool(self.vk)

    def start(self) -> str:
        """Callback chalu karo. Khali string = theek, warna error text."""
        self.error = ""
        if not self.vk:
            return ""
        if os.name != "nt":
            self.error = "Global hotkey sirf Windows pe chalta hai"
            return self.error
        if self._thread and self._thread.is_alive():
            return ""
        self._ready.clear()
        self._thread = threading.Thread(target=self._loop, name="buddy-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)
        return self.error

    def stop(self) -> None:
        if not self._tid:
            return
        self._post_thread_message(WM_QUIT)

    def press(self) -> bool:
        """Test/hotkey simulate: asli message queue mein WM_HOTKEY daal do."""
        return self._post_thread_message(WM_HOTKEY)

    def _post_thread_message(self, message: int) -> bool:
        """PostThreadMessageW user32 mein hai (kernel32 mein nahi)."""
        if not self._tid:
            return False
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            u32.PostThreadMessageW.argtypes = [
                wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
            ]
            u32.PostThreadMessageW.restype = wintypes.BOOL
            return bool(u32.PostThreadMessageW(self._tid, message, 1, 0))
        except OSError:
            return False

    def _fire(self) -> None:
        if not self.on_press:
            return
        try:
            self.on_press()
        except Exception:  # callback kharab ho to hotkey thread na mare
            log.exception("Hotkey callback fail")

    def _loop(self) -> None:
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        except OSError as e:
            self.error = f"Win32 load nahi hua: {e}"
            self._ready.set()
            return

        u32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u32.RegisterHotKey.restype = wintypes.BOOL
        u32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT
        ]
        u32.GetMessageW.restype = wintypes.BOOL
        k32.GetCurrentThreadId.restype = wintypes.DWORD

        hk_id = 1
        self._tid = int(k32.GetCurrentThreadId())
        if not u32.RegisterHotKey(None, hk_id, self.mods | MOD_NOREPEAT, self.vk):
            code = ctypes.get_last_error()
            self.error = (
                f"{pretty(self.spec)} register nahi hua (error {code}). "
                "Koi doosra app isay pakre hue hai? config.json mein 'hotkey' badal do."
            )
            self._tid = 0
            self._ready.set()
            return
        log.info("Hotkey chalu: %s", pretty(self.spec))
        self._ready.set()

        msg = wintypes.MSG()
        try:
            while True:
                got = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if got <= 0:  # 0 = WM_QUIT, -1 = error
                    break
                if msg.message == WM_HOTKEY:
                    self._fire()
        finally:
            u32.UnregisterHotKey(None, hk_id)
            self._tid = 0
