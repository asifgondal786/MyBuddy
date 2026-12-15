"""Global hotkey — Win32 RegisterHotKey, koi package nahi.

RegisterHotKey poore system par kaam karta hai: Buddy window minimize ho, chhupi
ho, ya focus kisi aur app par ho — "Ctrl+Alt+B" dabate hi callback chalta hai.

Har hotkey apne thread mein rehta hai kyunki Windows hotkey ka message usi thread
ke queue mein aata hai jisne register kiya ho.

Key naam (parse/pretty) core/keys.py mein hain — send_keys bhi wahi use karta hai.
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

from core.keys import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, MOD_WIN
from core.keys import parse, pretty, vk

__all__ = [
    "MOD_ALT", "MOD_CONTROL", "MOD_NOREPEAT", "MOD_SHIFT", "MOD_WIN",
    "Hotkey", "parse", "pretty", "vk",
]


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
                "Kisi aur app ne isay pakra hua hai — config.json mein 'hotkey' badlo "
                "(ya try karo: python main.py --hotkey-check ctrl+alt+j)."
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
