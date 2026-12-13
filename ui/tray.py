"""Taskbar tray icon — Win32 Shell_NotifyIcon se, koi pip package nahi.

Window band karne par Buddy chalta rehta hai (tray mein), aur tray ke menu se
wapas khul jata hai. Sab kuch apne thread mein: Tk sirf main thread se chalta hai,
is liye tray ke callbacks `post()` ke zariye wahan bheje jate hain.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
from ctypes import wintypes

from ui.icon import ensure_icon

log = logging.getLogger("jarvis.tray")

WM_DESTROY = 0x0002
WM_NULL = 0x0000
WM_QUIT = 0x0012
WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1

WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
NIIF_INFO = 0x1

MF_STRING, MF_SEPARATOR = 0x0, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD = 0x0002, 0x0100
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
IDI_APPLICATION = 32512

WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_byte * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class Tray:
    """items: [(label, callback)] — ("-", None) separator. post(fn) main thread par le jata hai."""

    def __init__(self, items=None, post=None, tip: str = "Buddy — Ctrl+Alt+B se jagao",
                 on_left_click=None) -> None:
        self.items = list(items or [])
        self.post = post or (lambda fn: fn())
        self.tip = tip
        self.on_left_click = on_left_click
        self.error = ""
        self.alive = False
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._hwnd = 0
        self._tid = 0
        self._icon = 0
        self._nid: NOTIFYICONDATAW | None = None
        self._class = f"BuddyTrayWnd{os.getpid()}"
        self._proc_ref = None  # WNDPROC ko zinda rakhna zaroori hai

    # ---------- public ----------
    def start(self) -> str:
        self.error = ""
        if os.name != "nt":
            self.error = "Tray sirf Windows pe"
            return self.error
        if self._thread and self._thread.is_alive():
            return ""
        self._ready.clear()
        self._thread = threading.Thread(target=self._loop, name="buddy-tray", daemon=True)
        self._thread.start()
        self._ready.wait(3.0)
        return self.error

    def stop(self) -> None:
        if not self._tid:
            return
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            u32.PostThreadMessageW.argtypes = [
                wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
            ]
            # WM_QUIT -> GetMessageW 0 deta hai, loop khud band ho jata hai.
            u32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        except OSError:
            pass

    def notify(self, title: str, text: str) -> bool:
        """Chhota balloon message. Fail ho to chup chaap False."""
        if not (self.alive and self._nid):
            return False
        try:
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
            shell32.Shell_NotifyIconW.restype = wintypes.BOOL
            nid = self._nid
            nid.uFlags = NIF_INFO
            nid.szInfo = text[:255]
            nid.szInfoTitle = title[:63]
            nid.dwInfoFlags = NIIF_INFO
            return bool(shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))
        except OSError:
            return False

    # ---------- thread ----------
    def _loop(self) -> None:
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        except OSError as e:
            self.error = f"Win32 load nahi hua: {e}"
            self._ready.set()
            return

        self._bind(u32, k32, shell32)
        hinst = k32.GetModuleHandleW(None)
        self._tid = int(k32.GetCurrentThreadId())

        self._proc_ref = WNDPROC(self._wndproc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc_ref
        wc.hInstance = hinst
        wc.lpszClassName = self._class
        if not u32.RegisterClassW(ctypes.byref(wc)):
            self.error = f"Tray window class register nahi hui (error {ctypes.get_last_error()})"
            self._ready.set()
            return

        hwnd = u32.CreateWindowExW(
            0, self._class, "BuddyTray", 0, 0, 0, 0, 0, None, None, hinst, None
        )
        if not hwnd:
            self.error = f"Tray window nahi bani (error {ctypes.get_last_error()})"
            u32.UnregisterClassW(self._class, hinst)
            self._ready.set()
            return
        self._hwnd = hwnd
        self._icon = self._load_icon(u32)

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._icon
        nid.szTip = self.tip[:127]
        if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
            self.error = "Tray icon taskbar mein nahi laga (Shell_NotifyIcon fail)"
            u32.DestroyWindow(hwnd)
            u32.UnregisterClassW(self._class, hinst)
            self._ready.set()
            return

        self._nid = nid
        self.alive = True
        log.info("Tray icon laga")
        self._ready.set()

        msg = wintypes.MSG()
        try:
            while True:
                got = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if got <= 0:
                    break
                u32.TranslateMessage(ctypes.byref(msg))
                u32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self.alive = False
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self._nid = None
            if self._icon:
                u32.DestroyIcon(self._icon)
                self._icon = 0
            u32.DestroyWindow(hwnd)
            u32.UnregisterClassW(self._class, hinst)
            self._hwnd = 0
            self._tid = 0

    @staticmethod
    def _bind(u32, k32, shell32) -> None:
        u32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        u32.RegisterClassW.restype = wintypes.ATOM
        u32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        u32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        u32.CreateWindowExW.restype = wintypes.HWND
        u32.DefWindowProcW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]
        u32.DefWindowProcW.restype = ctypes.c_ssize_t
        u32.DestroyWindow.argtypes = [wintypes.HWND]
        u32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT
        ]
        u32.GetMessageW.restype = wintypes.BOOL
        u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u32.DispatchMessageW.restype = ctypes.c_ssize_t
        u32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        u32.LoadImageW.restype = wintypes.HANDLE
        u32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
        u32.LoadIconW.restype = wintypes.HICON
        u32.DestroyIcon.argtypes = [wintypes.HICON]
        u32.CreatePopupMenu.restype = wintypes.HMENU
        u32.AppendMenuW.argtypes = [
            wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR
        ]
        u32.TrackPopupMenu.argtypes = [
            wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, wintypes.HWND, wintypes.LPVOID,
        ]
        u32.TrackPopupMenu.restype = wintypes.UINT
        u32.DestroyMenu.argtypes = [wintypes.HMENU]
        u32.SetForegroundWindow.argtypes = [wintypes.HWND]
        u32.PostMessageW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]
        u32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL
        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k32.GetModuleHandleW.restype = wintypes.HMODULE
        k32.GetCurrentThreadId.restype = wintypes.DWORD

    def _load_icon(self, u32) -> int:
        path = ensure_icon()
        if path:
            icon = u32.LoadImageW(None, str(path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
            if icon:
                return icon
            log.warning("Buddy icon load nahi hua: %s", path)
        return int(u32.LoadIconW(None, ctypes.c_wchar_p(IDI_APPLICATION)) or 0)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        try:
            if msg == WM_TRAYICON:
                event = int(lparam) & 0xFFFF
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    if self.on_left_click:
                        self.post(self.on_left_click)
                    return 0
                if event == WM_RBUTTONUP:
                    self._menu(u32, hwnd)
                    return 0
            if msg == WM_DESTROY:
                u32.PostQuitMessage(0)
                return 0
        except Exception:  # wndproc se exception bahar nikalna khatarnak hai
            log.exception("Tray wndproc fail")
            return 0
        u32.DefWindowProcW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]
        u32.DefWindowProcW.restype = ctypes.c_ssize_t
        return u32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _menu(self, u32, hwnd) -> None:
        menu = u32.CreatePopupMenu()
        if not menu:
            return
        try:
            for i, (label, _fn) in enumerate(self.items):
                if label == "-":
                    u32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                else:
                    u32.AppendMenuW(menu, MF_STRING, i + 1, label)
            pt = wintypes.POINT()
            u32.GetCursorPos(ctypes.byref(pt))
            u32.SetForegroundWindow(hwnd)  # warna menu khud band ho jata hai
            cmd = u32.TrackPopupMenu(
                menu, TPM_RIGHTBUTTON | TPM_RETURNCMD, pt.x, pt.y, 0, hwnd, None
            )
            u32.PostMessageW(hwnd, WM_NULL, 0, 0)
            if cmd and 1 <= cmd <= len(self.items):
                _label, fn = self.items[cmd - 1]
                if fn:
                    self.post(fn)
        finally:
            u32.DestroyMenu(menu)
