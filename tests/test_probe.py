"""Eyes probe (Phase 13.0) — sab kuch fake backends se, asli COM/OCR/input nahi.

Har probe dependency-injection leta hai, is liye Windows/COM/UIA/OCR ke bagair
bhi tests chalte hain (aur chalte hain to machine par kuch nahi hota).
"""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from core import probe
from core.models import Action
from core.probe import Check, Report


def status(checks, name, area=None):
    for c in checks:
        if c.name == name and (area is None or c.area == area):
            return c.status
    return None


def detail(checks, name):
    for c in checks:
        if c.name == name:
            return c.detail
    return ""


# ---------------------------------------------------------------- fakes
class FakeEl:
    def __init__(self, name):
        self.Name = name
        self.ControlTypeName = "ButtonControl"


class FakeRoot:
    def __init__(self, kids=()):
        self._kids = list(kids)

    def GetChildren(self):
        return list(self._kids)


class FakeUia:
    def __init__(self, root=None, button=None, fail=None):
        self.root = root
        self.button = button
        self.fail = fail

    def ControlFromHandle(self, hwnd):
        if self.fail == "handle":
            raise OSError("COM blocked")
        return self.root

    def ButtonControl(self, **kw):
        if self.fail == "button":
            raise RuntimeError("search fail")
        return self.button


def fake_u32(send_ok=True, cursor=True, set_pos=True):
    class Api:
        """Function jaisa object jis par argtypes set ho sakta hai (ctypes jaisa)."""

        def __init__(self, fn):
            self._fn = fn
            self.argtypes = None
            self.restype = None

        def __call__(self, *a, **k):
            return self._fn(*a, **k)

    def _send(n, p, size):
        if not send_ok:
            raise OSError("SendInput blocked")
        return 0

    def _cursor(ref):
        if not cursor:
            return 0
        ref._obj.x = 12
        ref._obj.y = 34
        return 1

    class U32:
        SendInput = Api(_send)
        GetCursorPos = Api(_cursor)
        SetCursorPos = object()

    if not set_pos:
        del U32.SetCursorPos
    return U32()


class TestProbeUia(unittest.TestCase):
    def test_package_nahi_to_missing(self):
        checks = probe.probe_uia(has=lambda n: False)
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].status, "missing")
        self.assertIn("pip install uiautomation", checks[0].detail)

    def test_tree_aur_button_mil_gaya(self):
        root = FakeRoot([FakeEl("Chat"), FakeEl("Allow")])
        mod = FakeUia(root=root, button=object())
        checks = probe.probe_uia(has=lambda n: True, load=lambda n: mod,
                                 foreground=lambda: (99, "Buddy - VS Code"))
        self.assertEqual(status(checks, "uia tree"), "ok")
        self.assertIn("2 elements", detail(checks, "uia tree"))
        self.assertEqual(status(checks, "button by name"), "ok")

    def test_button_nahi_mila_to_warn(self):
        mod = FakeUia(root=FakeRoot([FakeEl("x")]), button=None)
        checks = probe.probe_uia(has=lambda n: True, load=lambda n: mod,
                                 foreground=lambda: (99, "VS Code"))
        self.assertEqual(status(checks, "button by name"), "warn")

    def test_import_com_blocked(self):
        def boom(name):
            raise OSError("CoInitialize policy blocked")

        checks = probe.probe_uia(has=lambda n: True, load=boom, foreground=lambda: (1, "x"))
        self.assertEqual(status(checks, "import / COM"), "blocked")
        self.assertIn("OSError", detail(checks, "import / COM"))

    def test_control_from_handle_raise_blocked(self):
        mod = FakeUia(fail="handle")
        checks = probe.probe_uia(has=lambda n: True, load=lambda n: mod,
                                 foreground=lambda: (99, "VS Code"))
        self.assertEqual(status(checks, "COM access"), "blocked")

    def test_control_from_handle_none_blocked(self):
        mod = FakeUia(root=None)
        checks = probe.probe_uia(has=lambda n: True, load=lambda n: mod,
                                 foreground=lambda: (99, "VS Code"))
        self.assertEqual(status(checks, "COM access"), "blocked")

    def test_children_fail_blocked(self):
        class BadRoot:
            def GetChildren(self):
                raise RuntimeError("tree fail")

        mod = FakeUia(root=BadRoot())
        checks = probe.probe_uia(has=lambda n: True, load=lambda n: mod,
                                 foreground=lambda: (99, "VS Code"))
        self.assertEqual(status(checks, "uia tree"), "blocked")

    def test_button_search_fail_blocked(self):
        mod = FakeUia(root=FakeRoot([]), fail="button")
        checks = probe.probe_uia(has=lambda n: True, load=lambda n: mod,
                                 foreground=lambda: (99, "VS Code"))
        self.assertEqual(status(checks, "button by name"), "blocked")

    def test_foreground_nahi_to_skip(self):
        mod = FakeUia(root=FakeRoot([]))
        checks = probe.probe_uia(has=lambda n: True, load=lambda n: mod,
                                 foreground=lambda: (0, ""))
        self.assertEqual(status(checks, "foreground window"), "skip")


class TestProbeVscode(unittest.TestCase):
    def _settings(self, tmp, text):
        p = Path(tmp) / "settings.json"
        p.write_text(text, encoding="utf-8")
        return [p]

    def test_settings_nahi_mila(self):
        checks = probe.probe_vscode(settings=[], exes=[], running=lambda: [])
        self.assertEqual(status(checks, "settings.json"), "missing")
        self.assertEqual(status(checks, "Code.exe"), "missing")

    def test_accessibility_on(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._settings(td, '{\n  "editor.accessibilitySupport": "on"\n}\n')
            checks = probe.probe_vscode(settings=paths, exes=[], running=lambda: [])
        self.assertEqual(status(checks, "accessibilitySupport"), "ok")

    def test_accessibility_auto_warn(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._settings(td, '{"editor.accessibilitySupport": "auto"}')
            checks = probe.probe_vscode(settings=paths, exes=[], running=lambda: [])
        self.assertEqual(status(checks, "accessibilitySupport"), "warn")
        self.assertIn("auto", detail(checks, "accessibilitySupport"))

    def test_accessibility_set_nahi(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._settings(td, '{"editor.fontSize": 14}')
            checks = probe.probe_vscode(settings=paths, exes=[], running=lambda: [])
        self.assertEqual(status(checks, "accessibilitySupport"), "warn")
        self.assertIn("set nahi", detail(checks, "accessibilitySupport"))

    def test_secret_settings_print_nahi_hote(self):
        """Settings ke andar koi token ho to probe usay detail mein nahi likhta."""
        with tempfile.TemporaryDirectory() as td:
            paths = self._settings(
                td, '{"some.apiKey": "sk-SECRET123", "editor.accessibilitySupport": "on"}')
            checks = probe.probe_vscode(settings=paths, exes=[], running=lambda: [])
        joined = "\n".join(c.detail for c in checks)
        self.assertNotIn("SECRET123", joined)

    def test_exe_version_aata_hai(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "Code.exe"
            exe.write_bytes(b"MZ")
            checks = probe.probe_vscode(settings=[], exes=[exe], version=lambda p: "1.150.0.0",
                                        running=lambda: [])
        self.assertEqual(status(checks, "Code.exe"), "ok")
        self.assertIn("1.150.0.0", detail(checks, "Code.exe"))

    def test_chal_raha_hai_to_ok(self):
        checks = probe.probe_vscode(settings=[], exes=[], running=lambda: ["a", "b"])
        self.assertEqual(status(checks, "chal raha hai"), "ok")
        self.assertIn("2", detail(checks, "chal raha hai"))

    def test_band_hai_to_skip(self):
        checks = probe.probe_vscode(settings=[], exes=[], running=lambda: [])
        self.assertEqual(status(checks, "chal raha hai"), "skip")


class TestProbeOcr(unittest.TestCase):
    def _has(self, *yes):
        return lambda name: name in yes

    def test_packages_nahi(self):
        checks = probe.probe_ocr(has=self._has("PIL"))
        self.assertEqual(status(checks, "rapidocr package"), "missing")
        self.assertEqual(status(checks, "ocr run"), "skip")

    def test_quick_mode_chala_kar_nahi_dekhta(self):
        checks = probe.probe_ocr(has=self._has("rapidocr_onnxruntime", "onnxruntime", "PIL"), quick=True)
        self.assertEqual(status(checks, "ocr run"), "skip")
        self.assertIn("quick", detail(checks, "ocr run"))

    def test_ocr_chal_gaya(self):
        calls = {}

        class Mod:
            pass

        def engine(mod):
            calls["engine"] = True

            def run(path):
                calls["path"] = path
                return ([[[0, 0, 1, 1], "salam"], [[0, 2, 1, 3], "buddy"]], 0.2)

            return run

        checks = probe.probe_ocr(
            has=self._has("rapidocr_onnxruntime", "onnxruntime", "PIL"),
            load=lambda n: Mod(), engine_fn=engine,
            bbox=lambda: (0, 0, 100, 100), grab=lambda b, p: p.write_bytes(b"x") or True,
            rss=lambda: 100.0,
        )
        self.assertEqual(status(checks, "ocr run"), "ok")
        self.assertIn("2 lines", detail(checks, "ocr run"))
        self.assertIn("RAM +0MB", detail(checks, "ocr run"))
        self.assertTrue(calls.get("engine"))

    def test_ocr_engine_fail_blocked(self):
        def engine(mod):
            raise RuntimeError("onnx fail")

        checks = probe.probe_ocr(
            has=self._has("rapidocr_onnxruntime", "onnxruntime", "PIL"),
            load=lambda n: object(), engine_fn=engine,
            bbox=lambda: None, grab=lambda b, p: True, rss=lambda: None,
        )
        self.assertEqual(status(checks, "ocr run"), "blocked")
        self.assertIn("onnx fail", detail(checks, "ocr run"))

    def test_screenshot_fail_blocked(self):
        checks = probe.probe_ocr(
            has=self._has("rapidocr_onnxruntime", "onnxruntime", "PIL"),
            load=lambda n: object(), engine_fn=lambda m: (lambda p: ([], 0)),
            bbox=lambda: None, grab=lambda b, p: False, rss=lambda: None,
        )
        self.assertEqual(status(checks, "ocr run"), "blocked")
        self.assertIn("screenshot", detail(checks, "ocr run"))


class TestProbeInput(unittest.TestCase):
    def test_non_windows_skip(self):
        with mock.patch.object(probe, "os", types.SimpleNamespace(name="posix")):
            checks = probe.probe_input(u32=fake_u32())
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].status, "skip")

    def test_sab_ok(self):
        checks = probe.probe_input(u32=fake_u32(), fg_info=lambda: (1, "Buddy", 42, "python.exe"),
                                   elevated=lambda pid: False, my_pid=7)
        self.assertEqual(status(checks, "SendInput"), "ok")
        self.assertEqual(status(checks, "cursor"), "ok")
        self.assertEqual(status(checks, "SetCursorPos"), "ok")
        self.assertEqual(status(checks, "foreground"), "ok")
        self.assertIn("python.exe", detail(checks, "foreground"))

    def test_send_input_blocked(self):
        checks = probe.probe_input(u32=fake_u32(send_ok=False),
                                   fg_info=lambda: None, elevated=lambda pid: None)
        self.assertEqual(status(checks, "SendInput"), "blocked")

    def test_foreground_elevated_warn(self):
        checks = probe.probe_input(u32=fake_u32(), fg_info=lambda: (1, "Admin", 42, "admin.exe"),
                                   elevated=lambda pid: True, my_pid=7)
        self.assertEqual(status(checks, "foreground"), "warn")
        self.assertIn("UIPI", detail(checks, "foreground"))

    def test_foreground_nahi_skip(self):
        checks = probe.probe_input(u32=fake_u32(), fg_info=lambda: None, elevated=lambda pid: None)
        self.assertEqual(status(checks, "foreground"), "skip")

    def test_mera_process_elevated(self):
        checks = probe.probe_input(u32=fake_u32(), fg_info=lambda: None,
                                   elevated=lambda pid: pid == 7, my_pid=7)
        self.assertEqual(status(checks, "mera process"), "ok")
        self.assertIn("elevated", detail(checks, "mera process"))


class TestLayers(unittest.TestCase):
    def _c(self, area, name, st="ok"):
        return Check(area, name, st)

    def test_uia_sab_se_pehle(self):
        checks = [self._c("UIA", "uia tree"), self._c("OCR", "ocr run"), self._c("input", "SendInput")]
        self.assertEqual(probe.pick_layers(checks), ["uia", "ocr", "keyboard"])

    def test_sirf_keyboard(self):
        checks = [self._c("UIA", "uia tree", "missing"), self._c("OCR", "ocr run", "skip"),
                  self._c("input", "SendInput")]
        self.assertEqual(probe.pick_layers(checks), ["keyboard"])

    def test_kuch_nahi(self):
        self.assertEqual(probe.pick_layers([self._c("UIA", "uia tree", "blocked")]), [])

    def test_run_probe_overrides(self):
        def uia():
            return [Check("UIA", "uia tree", "ok", "fake")]

        def ocr(quick=False):
            return [Check("OCR", "ocr run", "skip", f"quick={quick}")]

        def inp():
            return [Check("input", "SendInput", "ok")]

        def vs():
            return [Check("VSCode", "settings.json", "ok", "fake")]

        rep = probe.run_probe(uia=uia, vscode=vs, ocr=ocr, input=inp)
        self.assertEqual(rep.chosen, "uia")
        self.assertEqual(rep.layers, ["uia", "keyboard"])

    def test_run_probe_quick_flag_aage_jata_hai(self):
        seen = {}

        def ocr(quick=False):
            seen["quick"] = quick
            return []

        probe.run_probe(uia=lambda: [], vscode=lambda: [], ocr=ocr, input=lambda: [], quick=True)
        self.assertTrue(seen["quick"])

    def test_ek_probe_phate_to_baqi_chalte_hain(self):
        def boom():
            raise RuntimeError("boom")

        rep = probe.run_probe(uia=boom, vscode=lambda: [Check("VSCode", "x", "ok")],
                              ocr=lambda quick=False: [], input=lambda: [Check("input", "SendInput", "ok")])
        self.assertEqual(rep.chosen, "keyboard")
        self.assertTrue(any(c.status == "blocked" and "boom" in c.detail for c in rep.checks))

    def test_notes_mein_install_hints(self):
        rep = Report(checks=[Check("UIA", "uiautomation package", "missing"),
                             Check("OCR", "ocr run", "skip")])
        notes = probe._notes(rep.checks)
        self.assertTrue(any("uiautomation" in n for n in notes))
        self.assertTrue(any("rapidocr" in n for n in notes))


class TestOutput(unittest.TestCase):
    def test_print_report_table(self):
        rep = probe.run_probe(uia=lambda: [Check("UIA", "uia tree", "blocked", "COM")],
                              vscode=lambda: [], ocr=lambda quick=False: [],
                              input=lambda: [Check("input", "SendInput", "ok", "callable")])
        lines = []
        probe.print_report(rep, out=lines.append)
        text = "\n".join(lines)
        self.assertIn("Eyes probe", text)
        self.assertIn("[!!] UIA", text)
        self.assertIn("Chuna gaya layer: keyboard", text)

    def test_khali_report_bhi_print_hota_hai(self):
        lines = []
        probe.print_report(Report(), out=lines.append)
        self.assertTrue(any("koi nahi" in ln for ln in lines))

    def test_summary_lines(self):
        rep = Report(layers=["keyboard"], chosen="keyboard",
                     checks=[Check("VSCode", "accessibilitySupport", "warn", "auto")])
        rows = probe.summary_lines(rep)
        by = {label: ok for ok, label, _ in rows}
        self.assertTrue(by["keyboard (SendInput)"])
        self.assertIsNone(by["UIA (app tree)"])
        self.assertIsNone(by["VS Code accessibility"])
        self.assertTrue(by["chuna gaya layer"])

    def test_check_line_align(self):
        line = Check("UIA", "uia tree", "ok", "4 elements").line()
        self.assertTrue(line.startswith("  [ok] UIA"))
        self.assertIn("4 elements", line)


class TestToolAndBrain(unittest.TestCase):
    def test_tool_registered_aur_chalta_hai(self):
        from core import registry

        tool = registry.get("eyes_probe")
        self.assertIsNotNone(tool)
        fake = Report(checks=[Check("input", "SendInput", "ok", "callable")],
                      layers=["keyboard"], chosen="keyboard")
        with mock.patch.object(probe, "run_probe", lambda quick=False: fake):
            res = tool.run(quick=True)
        self.assertTrue(res.ok)
        self.assertIn("Eyes probe", res.output)
        self.assertEqual(res.data.get("layer"), "keyboard")

    def test_rule_brain_probe_chalao(self):
        from brain.rule_brain import RuleBrain

        for phrase in ("probe chalao", "eyes probe", "eyes check karo"):
            act = RuleBrain().plan(phrase)[0]
            self.assertEqual(act.tool, "eyes_probe", phrase)


if __name__ == "__main__":
    unittest.main()
