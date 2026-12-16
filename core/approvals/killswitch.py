"""Kill switch (Phase 13.3): global hotkey (default Ctrl+Alt+Shift+X) -> guard foran pause."""
from __future__ import annotations

from core.config import cfg


class KillSwitch:
    def __init__(self, on_kill=None, hotkey: str | None = None, register=None) -> None:
        raw = cfg.get("kill_switch_hotkey") if hotkey is None else hotkey
        self.hotkey = str(raw or "").strip()
        self.on_kill = on_kill
        self._register = register  # tests: fn(spec, callback)
        self._hk = None
        self.error = ""
        self.triggered = 0

    def start(self) -> str:
        """Hotkey register karo. Khali = theek, warna error text."""
        self.error = ""
        if not self.hotkey:
            return ""
        if self._register is not None:
            try:
                self._register(self.hotkey, self.trigger)
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
            return self.error
        try:
            from ui.hotkey import Hotkey

            self._hk = Hotkey(self.hotkey, on_press=self.trigger)
            self.error = self._hk.start()
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        return self.error

    def stop(self) -> None:
        if self._hk is not None:
            try:
                self._hk.stop()
            except Exception:
                pass
            self._hk = None

    def trigger(self) -> None:
        """Kill switch dabaya: guard foran pause + journal + callback."""
        from core.approvals import journal, state

        self.triggered += 1
        state.pause("kill switch", auto=False)
        rec = journal.record("kill", reason="kill switch hotkey", hotkey=self.hotkey,
                             decision="pause", action="none")
        if self.on_kill:
            try:
                self.on_kill(rec)
            except Exception:
                pass
