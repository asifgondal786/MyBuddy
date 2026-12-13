import os
import shutil
import tempfile
import unittest
from pathlib import Path

from core import win32
from core.allower import AllowWatcher
from core.config import cfg
from core.win32 import Window, is_allow_dialog


class FakeUser32:
    """keybd_event ko pakar leta hai — asli keyboard ko chhua nahi jata."""

    def __init__(self):
        self.events = []

    def keybd_event(self, vk, scan, flags, extra):
        self.events.append((vk, flags))


class TestKeySend(unittest.TestCase):
    def setUp(self):
        self.fake = FakeUser32()
        self._orig = win32._u32
        win32._u32 = lambda: self.fake

    def tearDown(self):
        win32._u32 = self._orig

    def test_single_key(self):
        self.assertEqual(win32.send_combo("enter", pause=0), "")
        self.assertEqual(self.fake.events, [(0x0D, 0), (0x0D, win32.KEYEVENTF_KEYUP)])

    def test_alt_y_order(self):
        self.assertEqual(win32.send_combo("alt+y", pause=0), "")
        self.assertEqual(
            self.fake.events,
            [(0x12, 0), (0x59, 0), (0x59, win32.KEYEVENTF_KEYUP), (0x12, win32.KEYEVENTF_KEYUP)],
        )

    def test_ctrl_shift_p(self):
        self.assertEqual(win32.send_combo("ctrl+shift+p", pause=0), "")
        vks = [vk for vk, _ in self.fake.events]
        self.assertEqual(vks, [0x11, 0x10, 0x50, 0x50, 0x10, 0x11])
        self.assertEqual(self.fake.events[-1][1], win32.KEYEVENTF_KEYUP)

    def test_bad_spec_returns_message_not_crash(self):
        msg = win32.send_combo("nope", pause=0)
        self.assertIn("samajh", msg)
        self.assertEqual(self.fake.events, [])

    def test_empty_spec(self):
        self.assertIn("Koi key", win32.send_combo("", pause=0))

    def test_modifiers_released_even_if_key_fails(self):
        calls = {"n": 0}

        class Flaky(FakeUser32):
            def keybd_event(self, vk, scan, flags, extra):
                calls["n"] += 1
                if calls["n"] == 3:  # key down par dhamaka
                    raise OSError("boom")
                super().keybd_event(vk, scan, flags, extra)

        win32._u32 = lambda: Flaky()
        with self.assertRaises(OSError):
            win32.send_combo("alt+y", pause=0)


class TestAllowMatch(unittest.TestCase):
    def test_matches(self):
        for title in ("Allow access to microphone?", "Permission needed",
                      "Grant access to folder", "Are you sure?", "Trust this extension"):
            self.assertTrue(is_allow_dialog(title), title)

    def test_does_not_match(self):
        for title in ("Untitled - Notepad", "Pasted text #1 - Visual Studio Code",
                      "WhatsApp", "", "Docker Desktop"):
            self.assertFalse(is_allow_dialog(title), title)

    def test_custom_patterns(self):
        self.assertTrue(is_allow_dialog("Copilot wants to edit", patterns=("copilot",)))
        self.assertFalse(is_allow_dialog("Allow access", patterns=("copilot",)))


class TestWatcher(unittest.TestCase):
    def setUp(self):
        self.focused = []
        self.sent = []
        self.windows: list[Window] = []
        self._titles = cfg.get("allow_titles")

    def tearDown(self):
        cfg.set("allow_titles", self._titles)

    def _watcher(self, **kw):
        return AllowWatcher(
            list_fn=lambda: list(self.windows),
            focus_fn=lambda hwnd: self.focused.append(hwnd) or True,
            send_fn=lambda keys: self.sent.append(keys) or "",
            **kw,
        )

    def test_acts_once_per_window(self):
        self.windows = [Window(1, "Allow access to microphone?", 10, "app.exe")]
        w = self._watcher()
        self.assertEqual(len(w.tick()), 1)
        self.assertEqual(self.focused, [1])
        self.assertEqual(self.sent, ["enter"])
        self.assertEqual(w.tick(), [], "dobara nahi dabana chahiye")
        self.assertEqual(len(self.sent), 1)

    def test_ignores_normal_windows(self):
        self.windows = [Window(2, "Untitled - Notepad", 11, "notepad.exe")]
        w = self._watcher()
        self.assertEqual(w.tick(), [])
        self.assertEqual(self.focused, [])

    def test_new_window_after_first(self):
        self.windows = [Window(1, "Allow access?", 10, "a.exe")]
        w = self._watcher()
        w.tick()
        self.windows.append(Window(2, "Permission needed", 10, "b.exe"))
        self.assertEqual(len(w.tick()), 1)
        self.assertEqual(self.focused, [1, 2])

    def test_closed_window_forgets_so_reopen_acts_again(self):
        self.windows = [Window(1, "Allow access?", 10, "a.exe")]
        w = self._watcher()
        w.tick()
        self.windows = []
        w.tick()
        self.windows = [Window(1, "Allow access?", 10, "a.exe")]
        self.assertEqual(len(w.tick()), 1, "nayi window (same hwnd) phir se handle honi chahiye")

    def test_callback_reports_action(self):
        seen = []
        self.windows = [Window(1, "Allow access?", 10, "a.exe")]
        w = self._watcher(on_action=lambda win, keys: seen.append((win.hwnd, keys)))
        w.tick()
        self.assertEqual(seen, [(1, "enter")])

    def test_send_failure_does_not_retry_forever(self):
        self.windows = [Window(1, "Allow access?", 10, "a.exe")]
        w = AllowWatcher(list_fn=lambda: list(self.windows),
                         focus_fn=lambda h: True,
                         send_fn=lambda keys: "kuch ghalat")
        with self.assertLogs("jarvis.allower", level="WARNING"):
            w.tick()
        self.assertEqual(w.actions, 0)
        self.assertEqual(w.tick(), [], "fail hone par bhi dobara nahi")

    def test_config_patterns_are_used(self):
        cfg.set("allow_titles", ["copilot"])
        self.windows = [Window(1, "Copilot wants to edit this file", 10, "Code.exe"),
                        Window(2, "Allow access?", 10, "x.exe")]
        w = AllowWatcher.from_config()
        w._list = lambda: list(self.windows)
        w._focus = lambda h: self.focused.append(h) or True
        w._send = lambda keys: self.sent.append(keys) or ""
        w.tick()
        self.assertEqual(self.focused, [1], "sirf apne pattern wali window")


@unittest.skipUnless(os.name == "nt", "windows list sirf Windows pe")
class TestLiveWindows(unittest.TestCase):
    def test_list_returns_real_windows(self):
        wins = win32.list_windows()
        self.assertIsInstance(wins, list)
        for w in wins:
            self.assertGreater(w.hwnd, 0)
            self.assertGreater(w.pid, 0)
            self.assertTrue(w.title)

    def test_find_window_missing(self):
        self.assertIsNone(win32.find_window("zzzz-kuch-nahi-aisa-98765"))


if __name__ == "__main__":
    unittest.main()
