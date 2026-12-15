"""`--hotkey-check` aur panel ka hotkey status (Phase 13.0b).

Asli hotkey register nahi hota — Hotkey ka fake use hota hai.
"""
import contextlib
import io
import unittest
from unittest import mock

import main as M
from core.config import cfg


class FakeHotkey:
    instances = []
    err = ""
    raise_value = None

    def __init__(self, spec="", on_press=None):
        self.spec = spec
        self.started = False
        self.stopped = False
        if FakeHotkey.raise_value is not None:
            raise FakeHotkey.raise_value
        FakeHotkey.instances.append(self)

    def start(self):
        self.started = True
        return FakeHotkey.err

    def stop(self):
        self.stopped = True


def run_check(spec):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = M.hotkey_check(spec)
    return code, buf.getvalue()


class TestHotkeyCheck(unittest.TestCase):
    def setUp(self):
        FakeHotkey.instances = []
        FakeHotkey.err = ""
        FakeHotkey.raise_value = None
        self._hotkey = cfg.get("hotkey")
        p = mock.patch("ui.hotkey.Hotkey", FakeHotkey)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(cfg.set, "hotkey", self._hotkey)

    def test_khali_spec(self):
        code, out = run_check("")
        self.assertEqual(code, 0)
        self.assertIn("khali", out)

    def test_ghalat_spec(self):
        FakeHotkey.raise_value = ValueError("Ek asli key chahiye")
        code, out = run_check("ctrl+")
        self.assertEqual(code, 2)
        self.assertIn("Ghalat hotkey", out)

    def test_free_hotkey(self):
        cfg.set("hotkey", "ctrl+alt+b")
        code, out = run_check("ctrl+alt+j")
        self.assertEqual(code, 0)
        self.assertIn("free hai", out)
        self.assertIn('"hotkey": "ctrl+alt+j"', out)  # config hint
        hk = FakeHotkey.instances[-1]
        self.assertTrue(hk.started and hk.stopped)

    def test_wahi_hotkey_jo_config_mein_hai(self):
        cfg.set("hotkey", "ctrl+alt+b")
        code, out = run_check("ctrl+alt+b")
        self.assertEqual(code, 0)
        self.assertNotIn("config.json mein", out)

    def test_conflict(self):
        FakeHotkey.err = "Ctrl+Alt+B register nahi hua (error 1409). Kisi aur app ne isay pakra hua hai."
        code, out = run_check("ctrl+alt+b")
        self.assertEqual(code, 1)
        self.assertIn("pakra hua hai", out)
        self.assertIn("--hotkey-check", out)

    def test_main_route(self):
        with mock.patch.object(M, "hotkey_check", lambda spec: 7):
            self.assertEqual(M.main(["--hotkey-check", "ctrl+alt+j"]), 7)

    def test_main_route_arg(self):
        seen = {}
        with mock.patch.object(M, "hotkey_check", lambda spec: seen.setdefault("spec", spec) and 0):
            M.main(["--hotkey-check", "ctrl+alt+j"])
        self.assertEqual(seen.get("spec"), "ctrl+alt+j")


class TestPanelHotkeyState(unittest.TestCase):
    def test_panel_settings_hotkey_label(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"Tk nahi chala: {e}")
        root.withdraw()
        from tests.test_panel import FakeApp
        from ui.panel import Panel

        app = FakeApp(root)
        with mock.patch.object(Panel, "_fill_projects", lambda self: None), \
             mock.patch.object(Panel, "_fill_routines", lambda self: None), \
             mock.patch.object(Panel, "_fill_memory", lambda self: None):
            panel = Panel(app)
        # FakeApp ke paas _hotkey_spec nahi -> "band"
        self.assertIn("band", panel.hotkey_state.cget("text"))

        app._hotkey_spec = "ctrl+alt+b"
        app._hotkey = None
        panel._fill_hotkey_state()
        text = panel.hotkey_state.cget("text")
        self.assertIn("Ctrl+Alt+B", text)
        self.assertIn("pakra hua hai", text)
        self.assertIn("--hotkey-check", text)

        app._hotkey = object()
        panel._fill_hotkey_state()
        self.assertIn("chal raha hai", panel.hotkey_state.cget("text"))
        root.destroy()


if __name__ == "__main__":
    unittest.main()
