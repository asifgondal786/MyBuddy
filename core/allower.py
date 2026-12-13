"""Allow/permission dialogs ko khud continue karna (Phase 11).

Opt-in hai (`"auto_allow": true`). Ye thread har `interval` second dekhta hai ke
koi nayi window aayi jo allow/permission jaisi lage; agar aayi to usay saamne
laa kar `keys` (default Enter) bhej deta hai — bas ek dafa per window.

Kyun opt-in: permission dialogs aksar kuch install/delete/access ke liye hote
hain. Bina dekhe "haan" kehna theek nahi, is liye default band hai aur
`allow_titles` se control hota hai ke kis title par haan kaha jaye.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from core import win32
from core.config import cfg

log = logging.getLogger("jarvis.allower")


class AllowWatcher:
    def __init__(self, patterns=None, keys: str = "enter", interval: float = 1.5,
                 list_fn: Callable | None = None, focus_fn: Callable | None = None,
                 send_fn: Callable | None = None, on_action: Callable | None = None) -> None:
        self.patterns = tuple(patterns) if patterns else win32.ALLOW_PATTERNS
        self.keys = keys or "enter"
        self.interval = max(0.5, float(interval))
        self._list = list_fn or win32.list_windows
        self._focus = focus_fn or win32.focus_window
        self._send = send_fn or win32.send_combo
        self.on_action = on_action
        self.seen: set[int] = set()
        self.actions = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @classmethod
    def from_config(cls, on_action: Callable | None = None) -> "AllowWatcher":
        raw = cfg.get("allow_titles")
        patterns = tuple(str(x).lower() for x in raw) if isinstance(raw, (list, tuple)) and raw else None
        return cls(patterns=patterns, keys=str(cfg.get("allow_keys") or "enter"),
                   interval=float(cfg.get("allow_interval", 1.5) or 1.5), on_action=on_action)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="buddy-allow", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def tick(self) -> list:
        """Ek dafa dekho. Jo nayi allow window mili, us par haan kar do."""
        try:
            windows = self._list()
        except Exception:
            log.exception("Allow watcher: window list fail")
            return []

        live = {w.hwnd for w in windows}
        self.seen &= live  # band ho gayi windows yaad se nikal do

        acted = []
        for w in windows:
            if w.hwnd in self.seen:
                continue
            if not win32.is_allow_dialog(w.title, self.patterns):
                continue
            self.seen.add(w.hwnd)  # ek dafa, chahe focus fail ho jaye
            try:
                self._focus(w.hwnd)
                err = self._send(self.keys)
            except Exception:
                log.exception("Allow watcher: %s par key fail", w.title)
                continue
            if err:
                log.warning("Allow watcher: %s", err)
                continue
            self.actions += 1
            log.info("Allow kiya: %s (%s)", w.title, w.process)
            acted.append(w)
            if self.on_action:
                try:
                    self.on_action(w, self.keys)
                except Exception:
                    log.exception("Allow watcher callback fail")
        return acted

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.tick()
            except Exception:
                log.exception("Allow watcher tick fail")
