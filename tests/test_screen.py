"""Step 13.2 tool tests: screen_read/find/click/type, screenshot upgrade, RuleBrain phrases (fake backends)."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from brain.rule_brain import RuleBrain
from core import ocr, registry, uia, win32, winput
from core.config import cfg
from core.models import Risk
from core.win32 import Window
from tools import screen, system

_MISSING = object()


class FPat:
    def __init__(self, log):
        self.log = log

    def Invoke(self):
        self.log.append("invoke")


class FRaw:
    def __init__(self, invoke=True, click=False, log=None):
        self.log = log if log is not None else []
        self._invoke = invoke
        self._click = click

    def GetInvokePattern(self):
        if not self._invoke:
            raise RuntimeError("no pattern")
        return FPat(self.log)

    def Click(self, simulateMove=False):
        if not self._click:
            raise RuntimeError("no click")
        self.log.append("click")


def ctl(name, ctype="ButtonControl", enabled=True, rect=(10, 20, 110, 60), raw=None, depth=1):
    return uia.Control(name, ctype, enabled, rect, depth, raw)


def line(text, box=(100, 100, 160, 130), conf=0.9):
    return ocr.OcrLine(text, box, conf)


class Base(unittest.TestCase):
    def setUp(self):
        registry.discover()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        old_log = cfg.get("log_dir")
        cfg.set("log_dir", str(self.tmp / "logs"))
        self.addCleanup(lambda: cfg.set("log_dir", old_log))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.win = Window(1234, "Code - main.py", 4321, "Code.exe")
        self.patch(win32, "foreground_window", return_value=1234)
        self.patch(win32, "describe_window", side_effect=self._describe)
        self.patch(win32, "find_window", side_effect=self._find)
        self.patch(win32, "window_rect", return_value=(0, 0, 1000, 600))
        self.patch(winput, "target_block", return_value="")
        self.patch(screen, "_layer", return_value="uia")
        self.patch(screen, "_ocr_usable", return_value=True)
        self.patch(screen, "_click", return_value=(True, ""))
        self.patch(winput, "type_text", return_value=(True, ""))

    def patch(self, obj, name, new=_MISSING, **kw):
        p = mock.patch.object(obj, name, **kw) if new is _MISSING else mock.patch.object(obj, name, new)
        p.start()
        self.addCleanup(p.stop)
        return p

    def _describe(self, hwnd):
        return self.win if hwnd else None

    def _find(self, match):
        m = (match or "").lower()
        return self.win if m and m != "nope" else None


class TestScreenRead(Base):
    def test_non_windows(self):
        self.patch(screen, "IS_WIN", False)
        res = screen.ScreenRead().run()
        self.assertFalse(res.ok)
        self.assertIn("Windows", res.error)

    def test_window_not_found(self):
        res = screen.ScreenRead().run(window="Nope")
        self.assertIn("Window nahi mili", res.error)

    def test_no_foreground(self):
        self.patch(win32, "foreground_window", return_value=0)
        res = screen.ScreenRead().run()
        self.assertIn("foreground", res.error)

    def test_sensitive_refused(self):
        self.win = Window(1234, "KeePass Password Manager", 4321, "KeePass.exe")
        res = screen.ScreenRead().run()
        self.assertFalse(res.ok)
        self.assertIn("Sensitive window", res.error)

    def test_keyboard_layer(self):
        self.patch(screen, "_layer", return_value="keyboard")
        res = screen.ScreenRead().run()
        self.assertFalse(res.ok)
        self.assertIn("keyboard layer", res.error)

    def test_uia_ok(self):
        self.patch(uia, "window_text", return_value="Hello\nWorld")
        res = screen.ScreenRead().run()
        self.assertTrue(res.ok)
        self.assertEqual(res.output, "Hello\nWorld")
        self.assertEqual(res.data["layer"], "uia")
        self.assertEqual(res.data["window"], "Code - main.py")

    def test_uia_redacts_secrets(self):
        tok = "ghp_" + "a" * 36
        self.patch(uia, "window_text", return_value="token " + tok)
        res = screen.ScreenRead().run()
        self.assertIn("[REDACTED", res.output)
        self.assertNotIn(tok, res.output)

    def test_uia_empty_falls_back_to_ocr(self):
        self.patch(uia, "window_text", return_value="   ")
        self.patch(ocr, "read_bbox", return_value=[line("Hello screen")])
        res = screen.ScreenRead().run()
        self.assertTrue(res.ok)
        self.assertEqual(res.data["layer"], "ocr")
        self.assertIn("uia tree khali", res.data["fallback"])
        self.assertIn("Hello screen", res.output)

    def test_uia_error_falls_back_to_ocr(self):
        self.patch(uia, "window_text", side_effect=uia.UiaError("COM blocked"))
        self.patch(ocr, "read_bbox", return_value=[line("OCR text")])
        res = screen.ScreenRead().run()
        self.assertTrue(res.ok)
        self.assertEqual(res.data["layer"], "ocr")
        self.assertIn("COM blocked", res.data["fallback"])

    def test_uia_error_no_ocr(self):
        self.patch(uia, "window_text", side_effect=uia.UiaError("COM blocked"))
        self.patch(screen, "_ocr_usable", return_value=False)
        res = screen.ScreenRead().run()
        self.assertFalse(res.ok)
        self.assertIn("UIA fail", res.error)

    def test_ocr_layer(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", return_value=[line("Hello screen"), line("Second")])
        res = screen.ScreenRead().run()
        self.assertTrue(res.ok)
        self.assertEqual(res.data["layer"], "ocr")
        self.assertEqual(res.data["lines"], 2)
        self.assertIn("Hello screen\nSecond", res.output)

    def test_ocr_error(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", side_effect=ocr.OcrError("rapidocr nahi"))
        res = screen.ScreenRead().run()
        self.assertFalse(res.ok)
        self.assertIn("rapidocr nahi", res.error)

    def test_ocr_empty(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", return_value=[])
        res = screen.ScreenRead().run()
        self.assertTrue(res.ok)
        self.assertIn("koi text nahi mila", res.output)

    def test_rect_missing(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(win32, "window_rect", return_value=None)
        res = screen.ScreenRead().run()
        self.assertIn("rect nahi mila", res.error)

    def test_max_chars(self):
        self.patch(uia, "window_text", return_value="x" * 100)
        res = screen.ScreenRead().run(max_chars=10)
        self.assertEqual(len(res.output), 10)

    def test_explicit_window(self):
        self.patch(uia, "window_text", return_value="ok")
        with mock.patch.object(win32, "find_window", return_value=self.win) as m:
            res = screen.ScreenRead().run(window="code")
        m.assert_called_once_with("code")
        self.assertTrue(res.ok)


class TestScreenFind(Base):
    def test_empty_text(self):
        self.assertIn("khali", screen.ScreenFind().run(text="  ").error)

    def test_keyboard_layer(self):
        self.patch(screen, "_layer", return_value="none")
        self.assertIn("keyboard layer", screen.ScreenFind().run(text="Allow").error)

    def test_sensitive_refused(self):
        self.win = Window(1234, "Sign in - Google", 4321, "chrome.exe")
        self.assertIn("Sensitive window", screen.ScreenFind().run(text="Allow").error)

    def test_uia_single(self):
        self.patch(uia, "safe_list_controls", return_value=([ctl("Allow")], ""))
        res = screen.ScreenFind().run(text="Allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["count"], 1)
        self.assertFalse(res.data["ambiguous"])
        self.assertEqual(res.data["matches"][0]["name"], "Allow")
        self.assertIn("1 match mila", res.output)

    def test_uia_multiple_ambiguous(self):
        self.patch(uia, "safe_list_controls", return_value=([ctl("Allow"), ctl("Allow once", depth=2)], ""))
        res = screen.ScreenFind().run(text="Allow")
        self.assertTrue(res.ok)
        self.assertTrue(res.data["ambiguous"])
        self.assertEqual(res.data["count"], 2)
        self.assertIn("ambiguous", res.output)

    def test_uia_none_falls_back_to_ocr(self):
        self.patch(uia, "safe_list_controls", return_value=([], ""))
        self.patch(ocr, "read_bbox", return_value=[line("Allow", (10, 10, 60, 30))])
        res = screen.ScreenFind().run(text="Allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["layer"], "ocr")
        self.assertIn("uia tree mein nahi mila", res.data["fallback"])
        self.assertEqual(res.data["matches"][0]["center"], (35, 20))

    def test_uia_none_no_ocr(self):
        self.patch(uia, "safe_list_controls", return_value=([], ""))
        self.patch(screen, "_ocr_usable", return_value=False)
        res = screen.ScreenFind().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertFalse(res.data["found"])
        self.assertIn("nahi mila", res.error)

    def test_uia_error_ocr_fallback(self):
        self.patch(uia, "safe_list_controls", return_value=([], "COM blocked"))
        self.patch(ocr, "read_bbox", return_value=[line("Allow")])
        res = screen.ScreenFind().run(text="Allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["fallback"], "COM blocked")

    def test_uia_error_no_ocr(self):
        self.patch(uia, "safe_list_controls", return_value=([], "COM blocked"))
        self.patch(screen, "_ocr_usable", return_value=False)
        res = screen.ScreenFind().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertIn("UIA fail", res.error)

    def test_ocr_layer_found_and_ambiguous(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", return_value=[line("Allow", (0, 0, 20, 20)),
                                                   line("Allow once", (0, 30, 20, 50)), line("Deny")])
        res = screen.ScreenFind().run(text="Allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["count"], 2)
        self.assertTrue(res.data["ambiguous"])

    def test_ocr_not_found(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", return_value=[line("Deny")])
        res = screen.ScreenFind().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertFalse(res.data["found"])

    def test_max_results(self):
        self.patch(uia, "safe_list_controls",
                   return_value=([ctl("Allow"), ctl("Allow once"), ctl("Allow all")], ""))
        res = screen.ScreenFind().run(text="Allow", max_results=2)
        self.assertEqual(res.data["count"], 3)
        self.assertEqual(len(res.data["matches"]), 2)


class TestScreenClick(Base):
    def test_no_target(self):
        self.assertIn("name ya text", screen.ScreenClick().run().error)

    def test_non_windows(self):
        self.patch(screen, "IS_WIN", False)
        self.assertIn("Windows", screen.ScreenClick().run(name="Allow").error)

    def test_keyboard_layer(self):
        self.patch(screen, "_layer", return_value="keyboard")
        res = screen.ScreenClick().run(name="Allow")
        self.assertFalse(res.ok)
        self.assertIn("haath se dabao", res.error)

    def test_sensitive_refused(self):
        self.win = Window(1234, "1Password", 4321, "1Password.exe")
        self.assertIn("Sensitive window", screen.ScreenClick().run(name="Allow").error)

    def test_not_foreground(self):
        self.patch(win32, "foreground_window", return_value=999)
        res = screen.ScreenClick().run(name="Allow")
        self.assertIn("foreground mein nahi hai", res.error)

    def test_elevated_refused(self):
        self.patch(winput, "target_block", return_value="target elevated hai")
        res = screen.ScreenClick().run(name="Allow")
        self.assertIn("Click refuse", res.error)

    def test_uia_invoke_success(self):
        log = []
        c = ctl("Allow", raw=FRaw(invoke=True, log=log))
        self.patch(uia, "safe_list_controls", return_value=([c], ""))
        res = screen.ScreenClick().run(name="Allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["method"], "uia-invoke")
        self.assertEqual(res.data["target"], "Allow")
        self.assertEqual(log, ["invoke"])

    def test_uia_mouse_fallback(self):
        c = ctl("Allow", raw=FRaw(invoke=False, click=False))
        self.patch(uia, "safe_list_controls", return_value=([c], ""))
        res = screen.ScreenClick().run(name="Allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["method"], "mouse")
        self.assertEqual(res.data["point"], [60, 40])
        screen._click.assert_called_once_with(60, 40)

    def test_uia_mouse_fallback_no_rect(self):
        c = ctl("Allow", rect=(0, 0, 0, 0), raw=FRaw(invoke=False, click=False))
        self.patch(uia, "safe_list_controls", return_value=([c], ""))
        res = screen.ScreenClick().run(name="Allow")
        self.assertFalse(res.ok)
        self.assertIn("box nahi mila", res.error)

    def test_uia_ambiguous_refused(self):
        log = []
        a, b = ctl("Allow", raw=FRaw(log=log)), ctl("Allow", depth=2, raw=FRaw(log=log))
        self.patch(uia, "safe_list_controls", return_value=([a, b], ""))
        res = screen.ScreenClick().run(name="Allow")
        self.assertFalse(res.ok)
        self.assertTrue(res.data["ambiguous"])
        self.assertIn("Ambiguous", res.error)
        self.assertEqual(log, [])
        screen._click.assert_not_called()

    def test_uia_disabled_refused(self):
        log = []
        c = ctl("Allow", enabled=False, raw=FRaw(log=log))
        self.patch(uia, "safe_list_controls", return_value=([c], ""))
        res = screen.ScreenClick().run(name="Allow")
        self.assertFalse(res.ok)
        self.assertIn("disabled", res.error)
        self.assertEqual(log, [])

    def test_uia_reverify_gone(self):
        log = []
        c = ctl("Allow", raw=FRaw(log=log))
        self.patch(uia, "safe_list_controls", side_effect=[([c], ""), ([], "")])
        res = screen.ScreenClick().run(name="Allow")
        self.assertFalse(res.ok)
        self.assertIn("gayab", res.error)
        self.assertEqual(log, [])

    def test_uia_not_found_no_ocr(self):
        self.patch(uia, "safe_list_controls", return_value=([], ""))
        self.patch(screen, "_ocr_usable", return_value=False)
        res = screen.ScreenClick().run(name="Allow")
        self.assertFalse(res.ok)
        self.assertIn("nahi mila", res.error)

    def test_uia_allow_synonyms(self):
        log = []
        c = ctl("Continue", raw=FRaw(invoke=True, log=log))
        self.patch(uia, "safe_list_controls", return_value=([c], ""))
        res = screen.ScreenClick().run(name="allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["target"], "Continue")

    def test_uia_text_matches_non_button(self):
        log = []
        c = ctl("Run tests", ctype="TextControl", raw=FRaw(invoke=True, log=log))
        self.patch(uia, "safe_list_controls", return_value=([c], ""))
        res = screen.ScreenClick().run(text="Run tests")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["method"], "uia-invoke")

    def test_uia_not_found_ocr_fallback(self):
        self.patch(uia, "safe_list_controls", return_value=([], ""))
        self.patch(ocr, "read_bbox", side_effect=[[line("Allow", (100, 100, 160, 130))],
                                                  [line("Allow", (102, 101, 162, 131))]])
        res = screen.ScreenClick().run(text="Allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["method"], "ocr-click")
        self.assertEqual(res.data["point"], [132, 116])
        screen._click.assert_called_once_with(132, 116)

    def test_ocr_click_success(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", side_effect=[[line("Allow")], [line("Allow")]])
        res = screen.ScreenClick().run(name="allow")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["method"], "ocr-click")
        screen._click.assert_called_once_with(130, 115)

    def test_ocr_ambiguous(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", return_value=[line("Allow"), line("Allow", (100, 200, 160, 230))])
        res = screen.ScreenClick().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertTrue(res.data["ambiguous"])
        screen._click.assert_not_called()

    def test_ocr_not_found(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", return_value=[line("Deny")])
        res = screen.ScreenClick().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertIn("nahi mila", res.error)

    def test_ocr_reverify_gone(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", side_effect=[[line("Allow")], [line("Deny")]])
        res = screen.ScreenClick().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertIn("gayab", res.error)
        screen._click.assert_not_called()

    def test_ocr_reverify_shifted(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", side_effect=[[line("Allow", (100, 100, 160, 130))],
                                                  [line("Allow", (400, 400, 460, 430))]])
        res = screen.ScreenClick().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertIn("gayab", res.error)

    def test_ocr_click_fail(self):
        self.patch(screen, "_layer", return_value="ocr")
        self.patch(ocr, "read_bbox", side_effect=[[line("Allow")], [line("Allow")]])
        self.patch(screen, "_click", return_value=(False, "SendInput blocked"))
        res = screen.ScreenClick().run(text="Allow")
        self.assertFalse(res.ok)
        self.assertIn("SendInput blocked", res.error)


class TestScreenType(Base):
    def test_non_windows(self):
        self.patch(screen, "IS_WIN", False)
        self.assertIn("Windows", screen.ScreenType().run(text="hi").error)

    def test_empty(self):
        self.assertIn("khali", screen.ScreenType().run(text="").error)

    def test_sensitive(self):
        self.win = Window(1234, "Bitwarden", 4321, "Bitwarden.exe")
        self.assertIn("Sensitive window", screen.ScreenType().run(text="hi").error)

    def test_not_foreground(self):
        self.patch(win32, "foreground_window", return_value=999)
        self.assertIn("foreground mein nahi hai", screen.ScreenType().run(text="hi").error)

    def test_elevated(self):
        self.patch(winput, "target_block", return_value="target elevated hai")
        self.assertIn("Type refuse", screen.ScreenType().run(text="hi").error)

    def test_success(self):
        res = screen.ScreenType().run(text="hello")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["chars"], 5)
        winput.type_text.assert_called_once_with("hello")

    def test_type_fail(self):
        self.patch(winput, "type_text", return_value=(False, "SendInput blocked"))
        res = screen.ScreenType().run(text="hello")
        self.assertFalse(res.ok)
        self.assertIn("SendInput blocked", res.error)


class FShot:
    def __init__(self, size=(800, 600)):
        self.size = size
        self.saved = []

    def save(self, path):
        self.saved.append(str(path))
        Path(path).write_bytes(b"PNG")


class TestScreenshot(Base):
    def setUp(self):
        super().setUp()
        self.shot = FShot()
        self.grabs = []

        def grab(bbox=None):
            self.grabs.append(bbox)
            return self.shot

        self.patch(system, "_grab", side_effect=grab)

    def test_bad_region(self):
        self.assertIn("format", system.Screenshot().run(region="1,2,3").error)

    def test_region_zero(self):
        self.assertIn("width/height", system.Screenshot().run(region="1,2,0,5").error)

    def test_default_not_saved(self):
        res = system.Screenshot().run()
        self.assertTrue(res.ok)
        self.assertFalse(res.data["saved"])
        self.assertIn("save nahi kiya", res.output)
        self.assertEqual(self.shot.saved, [])

    def test_region_grab(self):
        res = system.Screenshot().run(region="10,20,300,200")
        self.assertTrue(res.ok)
        self.assertEqual(self.grabs, [(10, 20, 310, 220)])
        self.assertEqual(res.data["size"], [800, 600])

    def test_window_grab(self):
        res = system.Screenshot().run(window="code")
        self.assertTrue(res.ok)
        self.assertEqual(self.grabs, [(0, 0, 1000, 600)])
        self.assertIn("window", res.output)

    def test_window_sensitive(self):
        self.win = Window(1234, "KeePass Password Manager", 4321, "KeePass.exe")
        res = system.Screenshot().run(window="code")
        self.assertFalse(res.ok)
        self.assertIn("Sensitive window", res.error)
        self.assertEqual(self.grabs, [])

    def test_window_not_found(self):
        self.assertIn("Window nahi mili", system.Screenshot().run(window="Nope").error)

    def test_window_rect_missing(self):
        self.patch(win32, "window_rect", return_value=None)
        self.assertIn("rect nahi mila", system.Screenshot().run(window="code").error)

    def test_fullscreen_sensitive_foreground(self):
        self.win = Window(1234, "PayPal Checkout", 4321, "chrome.exe")
        res = system.Screenshot().run()
        self.assertFalse(res.ok)
        self.assertIn("screenshot refuse", res.error)
        self.assertEqual(self.grabs, [])

    def test_save_true(self):
        res = system.Screenshot().run(save=True)
        self.assertTrue(res.ok)
        self.assertTrue(res.data["saved"])
        self.assertTrue(Path(res.data["path"]).exists())
        self.assertEqual(len(self.shot.saved), 1)

    def test_risks(self):
        self.assertEqual(registry.get("screen_read").risk_level, Risk.SAFE)
        self.assertEqual(registry.get("screen_find").risk_level, Risk.SAFE)
        self.assertEqual(registry.get("screen_click").risk_level, Risk.MEDIUM)
        self.assertEqual(registry.get("screen_type").risk_level, Risk.MEDIUM)
        self.assertEqual(registry.get("screenshot").risk_level, Risk.MEDIUM)


class TestRuleBrainScreen(unittest.TestCase):
    def setUp(self):
        registry.discover()
        self.brain = RuleBrain()

    def d(self, text):
        return self.brain.decide(text)

    def test_read_phrases(self):
        for t in ("screen padho", "screen par kya hai", "screen read karo", "screen text padho", "puri screen padho"):
            a = self.d(t)
            self.assertIsNotNone(a, t)
            self.assertEqual(a.tool, "screen_read", t)

    def test_find_phrases(self):
        for t in ("screen par 'Allow' dhoondo", "screen par Allow dhoondo", "screen me 'Run' find karo"):
            a = self.d(t)
            self.assertEqual(a.tool, "screen_find", t)
            self.assertIn(a.args["text"], ("Allow", "Run"), t)

    def test_click_phrases(self):
        a = self.d("Allow button par click karo")
        self.assertEqual((a.tool, a.args["name"]), ("screen_click", "Allow"))
        a = self.d("us button par click karo")
        self.assertEqual((a.tool, a.args["name"]), ("screen_click", "allow"))
        a = self.d("Run par click karo")
        self.assertEqual((a.tool, a.args["name"]), ("screen_click", "Run"))

    def test_type_phrases(self):
        a = self.d("yeh likho: hello world")
        self.assertEqual((a.tool, a.args["text"]), ("screen_type", "hello world"))
        a = self.d("likho: 'salam dost'")
        self.assertEqual((a.tool, a.args["text"]), ("screen_type", "salam dost"))
        a = self.d("type karo: test 123")
        self.assertEqual((a.tool, a.args["text"]), ("screen_type", "test 123"))

    def test_existing_rules_untouched(self):
        self.assertEqual(self.d("screenshot").tool, "screenshot")
        self.assertEqual(self.d("notes.md padho").tool, "read_file")


if __name__ == "__main__":
    unittest.main()
