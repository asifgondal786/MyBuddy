import os
import struct
import time
import unittest

from ui.hotkey import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, Hotkey, parse, pretty
from ui.icon import build_ico, ensure_icon


class TestParse(unittest.TestCase):
    def test_letters(self):
        self.assertEqual(parse("ctrl+alt+b"), (MOD_CONTROL | MOD_ALT, 0x42))

    def test_case_and_spaces_do_not_matter(self):
        self.assertEqual(parse("CTRL + ALT + B"), (MOD_CONTROL | MOD_ALT, 0x42))

    def test_all_modifiers(self):
        mods, vk = parse("ctrl+alt+shift+win+s")
        self.assertEqual(mods, MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_WIN)
        self.assertEqual(vk, 0x53)

    def test_function_keys(self):
        self.assertEqual(parse("f9")[1], 0x78)
        self.assertEqual(parse("f1")[1], 0x70)
        self.assertEqual(parse("f24")[1], 0x87)

    def test_named_keys(self):
        self.assertEqual(parse("ctrl+space")[1], 0x20)
        self.assertEqual(parse("ctrl+esc")[1], 0x1B)

    def test_digits(self):
        self.assertEqual(parse("ctrl+alt+1")[1], 0x31)

    def test_empty_means_disabled(self):
        self.assertEqual(parse(""), (0, 0))
        self.assertEqual(parse("   "), (0, 0))
        self.assertFalse(Hotkey("").enabled)

    def test_bad_specs(self):
        for bad in ("ctrl+", "b+c", "ctrl+alt+nope", "f25", "+"):
            with self.assertRaises(ValueError, msg=bad):
                parse(bad)

    def test_pretty(self):
        self.assertEqual(pretty("ctrl+alt+b"), "Ctrl+Alt+B")
        self.assertEqual(pretty("ctrl+space"), "Ctrl+Space")
        self.assertEqual(pretty(""), "")


class TestIcon(unittest.TestCase):
    def test_ico_header(self):
        data = build_ico()
        reserved, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual((reserved, kind, count), (0, 1, 1))
        width, height, _colors, _res, planes, bits, size, offset = struct.unpack(
            "<BBBBHHII", data[6:22]
        )
        self.assertEqual((width, height, planes, bits, offset), (32, 32, 1, 32, 22))
        self.assertEqual(size, len(data) - 22)

    def test_icon_has_transparent_corners_and_amber_ring(self):
        data = build_ico()
        pixels = data[22 + 40:]  # BITMAPINFOHEADER ke baad BGRA
        self.assertEqual(pixels[3], 0, "corner transparent hona chahiye")
        middle_row = (16 * 32 + 1) * 4  # beech ki row, kinare wala pixel
        b, g, r, a = pixels[middle_row:middle_row + 4]
        self.assertEqual(a, 255)
        self.assertGreater(r, b, "ring amber (laal-peela) hona chahiye")

    def test_ensure_icon_writes_file(self):
        path = ensure_icon()
        self.assertIsNotNone(path)
        self.assertTrue(path.exists())
        self.assertEqual(path.read_bytes()[:6], b"\x00\x00\x01\x00\x01\x00")
        self.assertEqual(path, ensure_icon(), "dobara likhna nahi chahiye")


@unittest.skipUnless(os.name == "nt", "hotkey sirf Windows pe")
class TestHotkeyLive(unittest.TestCase):
    def test_disabled_spec_starts_nothing(self):
        hk = Hotkey("")
        self.assertEqual(hk.start(), "")
        self.assertIsNone(hk._thread)

    def test_register_and_fire(self):
        fired = []
        hk = Hotkey("ctrl+alt+b", on_press=lambda: fired.append(1))
        err = hk.start()
        if err:
            self.skipTest(f"hotkey is waqt available nahi: {err}")
        try:
            self.assertTrue(hk.press())
            for _ in range(20):
                if fired:
                    break
                time.sleep(0.05)
            self.assertEqual(fired, [1])
        finally:
            hk.stop()
            time.sleep(0.2)
        self.assertFalse(hk._thread.is_alive())

    def test_callback_error_does_not_kill_thread(self):
        calls = []

        def boom():
            calls.append(1)
            raise RuntimeError("boom")

        hk = Hotkey("ctrl+alt+b", on_press=boom)
        err = hk.start()
        if err:
            self.skipTest(f"hotkey is waqt available nahi: {err}")
        try:
            with self.assertLogs("jarvis.hotkey", level="ERROR") as cm:
                hk.press()
                for _ in range(40):
                    if cm.records:  # record aane ka intezar — warna log with-block ke baad chala jata hai
                        break
                    time.sleep(0.05)
            self.assertEqual(calls, [1])
            self.assertTrue(cm.records, "callback ka error log hona chahiye")
            self.assertTrue(hk._thread.is_alive(), "callback fail hone ke baad bhi thread zinda ho")
        finally:
            hk.stop()
            time.sleep(0.2)


if __name__ == "__main__":
    unittest.main()
