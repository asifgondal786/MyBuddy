"""Step 13.2 core tests: guard (sensitive windows), uia (tree/find/invoke), winput (events/click/type), ocr."""
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from core import guard, ocr, uia, win32, winput
from core.config import cfg


class FNode:
    def __init__(self, name="", ctype="PaneControl", kids=(), enabled=True, rect=(0, 0, 10, 10)):
        self.Name = name
        self.ControlTypeName = ctype
        self.IsEnabled = enabled
        self.BoundingRectangle = SimpleNamespace(left=rect[0], top=rect[1], right=rect[2], bottom=rect[3])
        self._kids = list(kids)

    def GetChildren(self):
        return list(self._kids)


class FMod:
    def __init__(self, root):
        self.root = root
        self.calls = 0

    def ControlFromHandle(self, hwnd):
        self.calls += 1
        if isinstance(self.root, Exception):
            raise self.root
        return self.root


class TestGuard(unittest.TestCase):
    def test_sensitive_titles(self):
        for t in ("KeePass Password Manager", "1Password", "Sign in - Google", "Windows Security",
                  "User Account Control", "PayPal Checkout", "Bitwarden", "Login - bank"):
            self.assertTrue(guard.is_sensitive(t, "chrome.exe"), t)

    def test_normal_titles(self):
        for t, p in (("Code - main.py", "Code.exe"), ("Untitled - Notepad", "notepad.exe"), ("", "")):
            self.assertFalse(guard.is_sensitive(t, p), t)

    def test_process_match(self):
        self.assertTrue(guard.is_sensitive("Untitled", "KeePassXC.exe"))
        self.assertTrue(guard.is_sensitive("Prompt", "consent.exe"))

    def test_extra_config_globs(self):
        old = cfg.get("sensitive_windows")
        try:
            cfg.set("sensitive_windows", ["*myvault*", "*secretapp*"])
            self.assertIn("*myvault*", guard.patterns())
            self.assertEqual(guard.sensitive_reason("MyVault - open", "app.exe"), "*myvault*")
            self.assertTrue(guard.is_sensitive("x", "SecretApp.exe"))
        finally:
            cfg.set("sensitive_windows", old)

    def test_check_window_direct(self):
        self.assertEqual(guard.check_window(title="PayPal Checkout", process="chrome.exe"), "*paypal*")
        self.assertEqual(guard.check_window(title="Notepad", process="notepad.exe"), "")

    def test_check_window_hwnd_uses_describe(self):
        w = win32.Window(1, "KeePass", 2, "KeePass.exe")
        with mock.patch.object(win32, "describe_window", return_value=w):
            self.assertTrue(guard.check_window(hwnd=1))

    def test_check_window_hwnd_unknown(self):
        with mock.patch.object(win32, "describe_window", return_value=None):
            self.assertEqual(guard.check_window(hwnd=1), "")


class TestUia(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(uia.norm("  &Allow  "), "allow")
        self.assertEqual(uia.norm("Run Command..."), "run command")
        self.assertEqual(uia.norm("Allow\u2026"), "allow")
        self.assertEqual(uia.norm(""), "")

    def test_find_exact_preferred(self):
        a = uia.Control("Allow", "ButtonControl", True, depth=4)
        b = uia.Control("Allow all edits", "ButtonControl", True, depth=1)
        hits = uia.find_controls([a, b], ["allow"])
        self.assertEqual([h.name for h in hits], ["Allow", "Allow all edits"])

    def test_find_enabled_shallow_first(self):
        d = uia.Control("Allow", "ButtonControl", False, depth=0)
        e = uia.Control("Allow", "ButtonControl", True, depth=2)
        hits = uia.find_controls([d, e], ["allow"], exact=True)
        self.assertEqual([h.enabled for h in hits], [True, False])

    def test_find_button_only_filters(self):
        t = uia.Control("Allow", "TextControl", True)
        b = uia.Control("Allow", "ButtonControl", True)
        hits = uia.find_controls([t, b], ["allow"], button_only=True)
        self.assertEqual([h.ctype for h in hits], ["ButtonControl"])

    def test_find_long_contains_rejected(self):
        c = uia.Control("click continue with something very very very long text here", "ButtonControl")
        self.assertEqual(uia.find_controls([c], ["continue"]), [])

    def test_find_prefix(self):
        c = uia.Control("Allow once (this session)", "ButtonControl")
        self.assertEqual(len(uia.find_controls([c], ["allow"])), 1)

    def test_synonyms_default_and_config(self):
        self.assertIn("allow", uia.synonyms("allow"))
        self.assertIn("deny", uia.synonyms("deny"))
        old = cfg.get("ui_synonyms")
        try:
            cfg.set("ui_synonyms", {"allow": ["Hamesha Allow"]})
            self.assertEqual(uia.synonyms("allow")[0], "hamesha allow")
        finally:
            cfg.set("ui_synonyms", old)

    def test_find_button_kind_deny(self):
        c = [uia.Control("Reject", "ButtonControl"), uia.Control("Allow", "ButtonControl")]
        hits = uia.find_button(0, kind="deny", controls=c)
        self.assertEqual([h.name for h in hits], ["Reject"])

    def test_list_controls_bfs(self):
        root = FNode("Code", "WindowControl", kids=[
            FNode("Allow", "ButtonControl", rect=(1, 2, 3, 4)),
            FNode("", "PaneControl", kids=[FNode("Run", "ButtonControl", enabled=False)]),
        ])
        ctls = uia.list_controls(123, mod=FMod(root))
        self.assertEqual([c.name for c in ctls], ["Code", "Allow", "Run"])
        self.assertEqual(ctls[1].rect, (1, 2, 3, 4))
        self.assertFalse(ctls[2].enabled)
        self.assertEqual(ctls[2].depth, 2)

    def test_list_controls_max_depth(self):
        root = FNode("Root", kids=[FNode("Child", kids=[FNode("Grand")])])
        names = [c.name for c in uia.list_controls(1, max_depth=1, mod=FMod(root))]
        self.assertEqual(names, ["Root", "Child"])

    def test_list_controls_max_nodes(self):
        root = FNode("Root", kids=[FNode(f"N{i}") for i in range(10)])
        self.assertEqual(len(uia.list_controls(1, max_nodes=4, mod=FMod(root))), 4)

    def test_list_controls_empty_hwnd(self):
        self.assertEqual(uia.list_controls(0, mod=FMod(FNode("X"))), [])

    def test_list_controls_com_error(self):
        with self.assertRaises(uia.UiaError):
            uia.list_controls(1, mod=FMod(RuntimeError("COM blocked")))

    def test_list_controls_none_root(self):
        with self.assertRaises(uia.UiaError):
            uia.list_controls(1, mod=FMod(None))

    def test_safe_list_controls(self):
        ctls, err = uia.safe_list_controls(1, mod=FMod(RuntimeError("COM blocked")))
        self.assertEqual(ctls, [])
        self.assertIn("COM blocked", err)

    def test_load_backend_missing(self):
        with mock.patch.dict(sys.modules, {"uiautomation": None}):
            with self.assertRaises(uia.UiaError) as cm:
                uia.load_backend()
        self.assertIn("pip install uiautomation", str(cm.exception))

    def test_window_text_filters_types(self):
        root = FNode("Root", kids=[
            FNode("Hello", "TextControl"), FNode("Allow", "ButtonControl"),
            FNode("world", "EditControl"), FNode("doc", "DocumentControl"),
        ])
        self.assertEqual(uia.window_text(1, mod=FMod(root)), "Hello\nworld\ndoc")

    def test_window_text_truncates(self):
        root = FNode("Root", kids=[FNode("A" * 50, "TextControl"), FNode("B" * 50, "TextControl")])
        self.assertLessEqual(len(uia.window_text(1, max_chars=60, mod=FMod(root))), 60)

    def test_invoke_prefers_invoke_pattern(self):
        log = []

        class Pat:
            def Invoke(self):
                log.append("invoke")

        raw = SimpleNamespace(GetInvokePattern=lambda: Pat(), Click=lambda **k: log.append("click"))
        ok, method = uia.invoke(uia.Control("Allow", raw=raw))
        self.assertTrue(ok)
        self.assertEqual(method, "uia-invoke")
        self.assertEqual(log, ["invoke"])

    def test_invoke_falls_back_to_click(self):
        log = []

        def boom():
            raise RuntimeError("no pattern")

        raw = SimpleNamespace(GetInvokePattern=boom, Click=lambda **k: log.append("click"))
        ok, method = uia.invoke(uia.Control("Allow", raw=raw))
        self.assertTrue(ok)
        self.assertEqual(method, "uia-click")
        self.assertEqual(log, ["click"])

    def test_invoke_fails(self):
        ok, err = uia.invoke(uia.Control("Allow", raw=SimpleNamespace(
            GetInvokePattern=lambda: (_ for _ in ()).throw(RuntimeError("x")),
            Click=lambda **k: (_ for _ in ()).throw(RuntimeError("no click")))))
        self.assertFalse(ok)
        self.assertIn("no click", err)

    def test_invoke_no_raw(self):
        self.assertEqual(uia.invoke(uia.Control("Allow")), (False, "control ka raw handle nahi"))


class FakeApi:
    def __init__(self, fail_send=False, fail_set=False):
        self.cursor = (5, 6)
        self.sets = []
        self.sent = []
        self.fail_send = fail_send
        self.fail_set = fail_set

    def get_cursor(self):
        return self.cursor

    def set_cursor(self, x, y):
        if self.fail_set:
            return False
        self.sets.append((x, y))
        self.cursor = (x, y)
        return True

    def send(self, events):
        if self.fail_send:
            raise winput.InputError("SendInput blocked")
        self.sent.append(list(events))
        return len(events)


class TestWinput(unittest.TestCase):
    def test_key_events_unicode(self):
        ev = winput.build_key_events("ab")
        self.assertEqual(ev, [("key", 0, ord("a"), 4), ("key", 0, ord("a"), 6),
                              ("key", 0, ord("b"), 4), ("key", 0, ord("b"), 6)])

    def test_key_events_newline(self):
        ev = winput.build_key_events("a\nb")
        self.assertIn(("key", winput.VK_RETURN, 0, 0), ev)
        self.assertIn(("key", winput.VK_RETURN, 0, winput.KEYEVENTF_KEYUP), ev)
        self.assertEqual(len(ev), 6)

    def test_key_events_cr_skipped(self):
        self.assertEqual(winput.build_key_events("a\r\n"), winput.build_key_events("a\n"))

    def test_click_events(self):
        self.assertEqual(winput.build_click_events(),
                         [("mouse", 0, 0, winput.MOUSEEVENTF_LEFTDOWN), ("mouse", 0, 0, winput.MOUSEEVENTF_LEFTUP)])

    def test_type_empty(self):
        self.assertEqual(winput.type_text("", api=FakeApi()), (False, "text khali hai"))

    def test_type_text_fake_api(self):
        api = FakeApi()
        self.assertEqual(winput.type_text("hi", api=api), (True, ""))
        self.assertEqual(len(api.sent), 1)
        self.assertEqual(len(api.sent[0]), 4)

    def test_type_text_send_blocked(self):
        ok, err = winput.type_text("hi", api=FakeApi(fail_send=True))
        self.assertFalse(ok)
        self.assertIn("blocked", err)

    def test_click_restores_cursor(self):
        api = FakeApi()
        self.assertEqual(winput.click(100, 200, api=api), (True, ""))
        self.assertEqual(api.sets, [(100, 200), (5, 6)])
        self.assertEqual(api.sent, [winput.build_click_events()])

    def test_click_no_restore(self):
        api = FakeApi()
        winput.click(100, 200, api=api, restore=False)
        self.assertEqual(api.sets, [(100, 200)])

    def test_click_set_fails(self):
        ok, err = winput.click(100, 200, api=FakeApi(fail_set=True))
        self.assertFalse(ok)
        self.assertIn("cursor", err)

    def test_winapi_non_windows(self):
        with mock.patch.object(winput.os, "name", "posix"):
            with self.assertRaises(winput.InputError):
                winput.WinApi()

    def test_target_block_non_windows(self):
        with mock.patch.object(winput.os, "name", "posix"):
            self.assertEqual(winput.target_block(1), "sirf Windows par")

    def test_target_block_window_missing(self):
        with mock.patch.object(win32, "describe_window", return_value=None):
            self.assertEqual(winput.target_block(1), "window nahi mila")

    def test_target_block_sensitive(self):
        w = win32.Window(1, "KeePass Password Manager", 2, "KeePass.exe")
        with mock.patch.object(win32, "describe_window", return_value=w):
            self.assertIn("sensitive window", winput.target_block(1))

    def test_target_block_elevated(self):
        w = win32.Window(1, "Code - main.py", 4321, "Code.exe")
        with mock.patch.object(win32, "describe_window", return_value=w), \
                mock.patch("core.probe.is_elevated", side_effect=lambda pid: pid == 4321):
            self.assertIn("elevated", winput.target_block(1, my_pid=999))

    def test_target_block_ok(self):
        w = win32.Window(1, "Code - main.py", 4321, "Code.exe")
        with mock.patch.object(win32, "describe_window", return_value=w), \
                mock.patch("core.probe.is_elevated", return_value=False):
            self.assertEqual(winput.target_block(1), "")


class FImg:
    def __init__(self, w, h):
        self.size = (w, h)
        self.saved = []

    def resize(self, size):
        return FImg(*size)

    def save(self, path):
        self.saved.append(path)
        Path(path).write_bytes(b"x")


class FEng:
    def __init__(self, res=None, err=None):
        self.res = res or []
        self.err = err
        self.paths = []
        self.existed = None

    def __call__(self, path):
        self.paths.append(path)
        self.existed = os.path.exists(path)
        if self.err:
            raise self.err
        return self.res, 0.05


class TestOcr(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_parse_result_scales_and_sorts(self):
        res = [[[[10, 20], [110, 20], [110, 50], [10, 50]], "Hello", 0.9],
               [[[0, 100], [50, 100], [50, 130], [0, 130]], "Neeche", 0.8]]
        lines = ocr.parse_result(res, scale=0.5)
        self.assertEqual(lines[0].text, "Hello")
        self.assertEqual(lines[0].box, (20, 40, 220, 100))
        self.assertEqual(lines[1].text, "Neeche")

    def test_parse_result_filters_low_conf_and_blank(self):
        res = [[[[0, 0], [10, 0], [10, 10], [0, 10]], "Low", 0.1],
               [[[0, 0], [10, 0], [10, 10], [0, 10]], "   ", 0.9],
               [[[0, 0], [10, 0], [10, 10], [0, 10]], "Ok", 0.7], "garbage"]
        lines = ocr.parse_result(res)
        self.assertEqual([ln.text for ln in lines], ["Ok"])

    def test_line_center(self):
        self.assertEqual(ocr.OcrLine("x", (10, 20, 30, 40)).center(), (20, 30))

    def test_downscale_small(self):
        img = FImg(800, 600)
        out, scale = ocr.downscale(img, 1600)
        self.assertIs(out, img)
        self.assertEqual(scale, 1.0)

    def test_downscale_big(self):
        out, scale = ocr.downscale(FImg(3200, 1600), 1600)
        self.assertEqual(out.size, (1600, 800))
        self.assertEqual(scale, 0.5)

    def test_read_image_temp_deleted(self):
        eng = FEng([[[[0, 0], [10, 0], [10, 10], [0, 10]], "Hi", 0.9]])
        lines = ocr.read_image(FImg(100, 50), eng=eng, tmp_dir=str(self.tmp))
        self.assertEqual(lines[0].text, "Hi")
        self.assertTrue(eng.existed)
        self.assertFalse(os.path.exists(eng.paths[0]))
        self.assertTrue(eng.paths[0].startswith(str(self.tmp)))

    def test_read_image_engine_error_deletes_temp(self):
        eng = FEng(err=RuntimeError("boom"))
        with self.assertRaises(ocr.OcrError):
            ocr.read_image(FImg(100, 50), eng=eng, tmp_dir=str(self.tmp))
        self.assertFalse(os.path.exists(eng.paths[0]))

    def test_read_bbox_uses_grab(self):
        seen = []
        eng = FEng()
        ocr.read_bbox((1, 2, 3, 4), grab=lambda b: seen.append(b) or FImg(10, 10), eng=eng)
        self.assertEqual(seen, [(1, 2, 3, 4)])

    def test_find_text(self):
        lines = [ocr.OcrLine("Allow", (0, 0, 10, 10)), ocr.OcrLine("Run command", (0, 20, 10, 30))]
        self.assertEqual(len(ocr.find_text(lines, "allow")), 1)
        self.assertEqual(len(ocr.find_text(lines, "RUN")), 1)
        self.assertEqual(ocr.find_text(lines, ""), [])
        self.assertEqual(ocr.find_text(lines, "zzz"), [])

    def test_lines_text_truncates(self):
        lines = [ocr.OcrLine("a" * 10, (0, 0, 1, 1)), ocr.OcrLine("b" * 10, (0, 0, 1, 1))]
        self.assertEqual(ocr.lines_text(lines, 15), ("a" * 10 + "\n" + "b" * 10)[:15])

    def test_available_missing(self):
        with mock.patch.dict(sys.modules, {"rapidocr_onnxruntime": None, "rapidocr": None}):
            ok, info = ocr.available()
        self.assertFalse(ok)
        self.assertIn("pip install", info)

    def test_engine_cached_and_released(self):
        obj = object()
        fake_mod = types.SimpleNamespace(RapidOCR=lambda: obj)
        old = ocr._engine
        try:
            ocr._engine = None
            with mock.patch.object(ocr, "available", return_value=(True, "fake_ocr_mod")), \
                    mock.patch.dict(sys.modules, {"fake_ocr_mod": fake_mod}):
                self.assertIs(ocr.engine(), obj)
                self.assertIs(ocr.engine(), obj)
                ocr.release()
                self.assertIsNone(ocr._engine)
        finally:
            ocr._engine = old

    def test_engine_not_available(self):
        old = ocr._engine
        try:
            ocr._engine = None
            with mock.patch.object(ocr, "available", return_value=(False, "pip install rapidocr-onnxruntime")):
                with self.assertRaises(ocr.OcrError):
                    ocr.engine()
        finally:
            ocr._engine = old


if __name__ == "__main__":
    unittest.main()
