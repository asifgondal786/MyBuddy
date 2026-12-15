"""Step 13.1b tests: layer status (works/blocked/missing/on-demand), VS Code tree probe, accessibility preview."""
import hashlib
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import capabilities as C
from core import probe as P
from core import redact as R
from core import registry
from core.config import cfg
from core.models import Action
from core.probe import Check, Report

DEMO = [("demo", re.compile(r"DEMO-\d{4}"))]


def rep(checks, layers=(), chosen="none"):
    return Report(checks=list(checks), layers=list(layers), chosen=chosen)


class N:
    """Fake uiautomation control."""

    def __init__(self, name="", ctype="PaneControl", kids=()):
        self.Name = name
        self.ControlTypeName = ctype
        self._kids = list(kids)

    def GetChildren(self):
        return list(self._kids)


class TestLayerStatus(unittest.TestCase):
    def test_uia_works(self):
        st = C.layer_status(rep([Check("UIA", "uiautomation package", "ok", "mojood"),
                                 Check("UIA", "uia tree", "ok", "'Code' -> 12 elements")]))
        self.assertEqual(st["uia"]["status"], "works")
        self.assertIn("12 elements", st["uia"]["reason"])

    def test_uia_missing(self):
        st = C.layer_status(rep([Check("UIA", "uiautomation package", "missing", "pip install uiautomation")]))
        self.assertEqual(st["uia"], {"status": "missing", "reason": "pip install uiautomation"})

    def test_uia_blocked(self):
        st = C.layer_status(rep([Check("UIA", "uiautomation package", "ok", "mojood"),
                                 Check("UIA", "COM access", "blocked", "ComError: policy COM rok rahi hai")]))
        self.assertEqual(st["uia"]["status"], "blocked")
        self.assertIn("policy", st["uia"]["reason"])

    def test_uia_no_foreground(self):
        st = C.layer_status(rep([Check("UIA", "uiautomation package", "ok", "mojood"),
                                 Check("UIA", "foreground window", "skip", "koi active window nahi")]))
        self.assertEqual(st["uia"]["status"], "unknown")

    def test_ocr_missing(self):
        st = C.layer_status(rep([Check("OCR", "rapidocr package", "missing", "pip install rapidocr-onnxruntime")]))
        self.assertEqual(st["ocr"]["status"], "missing")

    def test_ocr_works_fast(self):
        st = C.layer_status(rep([Check("OCR", "rapidocr package", "ok", "rapidocr_onnxruntime"),
                                 Check("OCR", "ocr run", "ok", "12 lines, 2.4s, RAM +180MB")]))
        self.assertEqual(st["ocr"]["status"], "works")
        self.assertIn("2.4s", st["ocr"]["reason"])

    def test_ocr_slow_time_on_demand(self):
        st = C.layer_status(rep([Check("OCR", "rapidocr package", "ok", "x"),
                                 Check("OCR", "ocr run", "ok", "12 lines, 9.1s, RAM +100MB")]))
        self.assertEqual(st["ocr"]["status"], "on-demand")

    def test_ocr_slow_ram_on_demand(self):
        st = C.layer_status(rep([Check("OCR", "rapidocr package", "ok", "x"),
                                 Check("OCR", "ocr run", "ok", "12 lines, 1.2s, RAM +520MB")]))
        self.assertEqual(st["ocr"]["status"], "on-demand")

    def test_ocr_blocked_and_unknown(self):
        st = C.layer_status(rep([Check("OCR", "rapidocr package", "ok", "x"),
                                 Check("OCR", "ocr run", "blocked", "screenshot nahi liya")]))
        self.assertEqual(st["ocr"]["status"], "blocked")
        st = C.layer_status(rep([Check("OCR", "rapidocr package", "ok", "x"),
                                 Check("OCR", "ocr run", "skip", "quick mode")]))
        self.assertEqual(st["ocr"]["status"], "unknown")

    def test_keyboard(self):
        self.assertEqual(C.layer_status(rep([Check("input", "SendInput", "ok", "callable")]))["keyboard"]["status"], "works")
        self.assertEqual(C.layer_status(rep([Check("input", "SendInput", "blocked", "x")]))["keyboard"]["status"], "blocked")

    def test_ocr_slow_thresholds(self):
        self.assertFalse(C._ocr_slow("1 lines, 5.9s, RAM +399MB"))
        self.assertTrue(C._ocr_slow("1 lines, 6.1s, RAM +1MB"))
        self.assertTrue(C._ocr_slow("1 lines, 0.1s, RAM +401MB"))
        self.assertFalse(C._ocr_slow(""))


class TestCapabilitiesState(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.p = self.tmp / "capabilities.json"
        C.reset_cache()

    def tearDown(self):
        C.reset_cache()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _report(self):
        return rep([Check("UIA", "uiautomation package", "ok", "mojood"),
                    Check("UIA", "uia tree", "ok", "'Code' -> 5 elements"),
                    Check("OCR", "rapidocr package", "missing", "pip install rapidocr-onnxruntime"),
                    Check("input", "SendInput", "ok", "callable")],
                   layers=["uia", "keyboard"], chosen="uia")

    def test_remember_saves_status(self):
        info = C.remember(self._report(), path=self.p)
        self.assertEqual(info["layer"], "uia")
        self.assertEqual(info["status"]["uia"]["status"], "works")
        self.assertEqual(info["status"]["ocr"]["status"], "missing")
        saved = __import__("json").loads(self.p.read_text(encoding="utf-8"))
        self.assertEqual(saved["status"]["keyboard"]["status"], "works")

    def test_state_and_blocked(self):
        C.remember(self._report(), path=self.p)
        C.reset_cache()
        self.assertEqual(C.state("uia", path=self.p)["status"], "works")
        self.assertFalse(C.blocked("uia", path=self.p))
        self.assertTrue(C.blocked("ocr", path=self.p))
        self.assertEqual(C.current_layer(path=self.p), "uia")

    def test_purani_file_status_unknown(self):
        self.p.write_text('{"layer": "keyboard", "layers": ["keyboard"], "checked": "x"}', encoding="utf-8")
        C.reset_cache()
        self.assertEqual(C.state("uia", path=self.p)["status"], "unknown")
        self.assertFalse(C.blocked("uia", path=self.p))


class TestVscodeTree(unittest.TestCase):
    def test_package_missing(self):
        out = P.probe_vscode_tree(has=lambda n: False)
        self.assertIn("uiautomation", out[0])

    def test_load_blocked(self):
        def bad(_n):
            raise RuntimeError("COM policy blocked")

        out = P.probe_vscode_tree(has=lambda n: True, load=bad)
        self.assertIn("blocked", out[0])
        self.assertIn("COM policy blocked", out[0])

    def test_no_window(self):
        out = P.probe_vscode_tree(has=lambda n: True, load=lambda n: object(), windows=lambda: [])
        self.assertIn("khuli nahi", out[0])

    def test_chat_names_visible(self):
        root = N("root", "WindowControl", [
            N("Copilot Chat", "TextControl"),
            N("Allow", "ButtonControl"),
            N("Run", "ButtonControl"),
            N("Explorer", "TreeControl"),
        ])
        out = P.probe_vscode_tree(has=lambda n: True, load=lambda n: object(),
                                  windows=lambda: [(7, "app - Visual Studio Code")],
                                  root_fn=lambda h: root)
        text = "\n".join(out)
        self.assertIn("5 named elements", text)
        self.assertIn("Copilot Chat", text)
        self.assertIn("Allow", text)
        self.assertIn("dikh rahe hain: HAAN", text)

    def test_no_chat_names(self):
        root = N("root", "WindowControl", [N("Explorer", "TreeControl"), N("src", "TreeItemControl")])
        out = "\n".join(P.probe_vscode_tree(has=lambda n: True, load=lambda n: object(),
                                            windows=lambda: [(7, "app - Visual Studio Code")],
                                            root_fn=lambda h: root))
        self.assertNotIn("HAAN", out)
        self.assertIn("accessibilitySupport", out)

    def test_tree_error(self):
        def bad_root(_h):
            raise OSError("no com")

        out = "\n".join(P.probe_vscode_tree(has=lambda n: True, load=lambda n: object(),
                                            windows=lambda: [(7, "Code")], root_fn=bad_root))
        self.assertIn("tree nahi mila", out)

    def test_names_redacted(self):
        root = N("root", "WindowControl", [N("Run DEMO-1234 now", "ButtonControl")])
        with mock.patch.object(R, "_TOKENS", DEMO):
            out = "\n".join(P.probe_vscode_tree(has=lambda n: True, load=lambda n: object(),
                                                windows=lambda: [(7, "Code")], root_fn=lambda h: root))
        self.assertNotIn("DEMO-1234", out)
        self.assertIn("[REDACTED:demo]", out)

    def test_max_nodes(self):
        root = N("root", "WindowControl", [N(f"item {i}", "TreeItemControl") for i in range(200)])
        nodes = P._walk_tree(root, max_nodes=10)
        self.assertLessEqual(len(nodes), 10)


class TestSummaryLines(unittest.TestCase):
    def test_blocked_reason_dikhta_hai(self):
        r = rep([Check("UIA", "uiautomation package", "ok", "mojood"),
                 Check("UIA", "COM access", "blocked", "ComError: policy"),
                 Check("OCR", "rapidocr package", "missing", "pip install rapidocr-onnxruntime"),
                 Check("input", "SendInput", "ok", "callable")], layers=["keyboard"], chosen="keyboard")
        rows = {label: detail for _ok, label, detail in P.summary_lines(r)}
        self.assertIn("blocked: ComError: policy", rows["UIA (app tree)"])
        self.assertIn("missing", rows["OCR (screen text)"])
        self.assertEqual(rows["chuna gaya layer"], "keyboard")

    def test_ocr_time_detail(self):
        r = rep([Check("UIA", "uiautomation package", "missing", "x"),
                 Check("OCR", "rapidocr package", "ok", "rapidocr_onnxruntime"),
                 Check("OCR", "ocr run", "ok", "9 lines, 1.8s, RAM +90MB"),
                 Check("input", "SendInput", "ok", "callable")], layers=["ocr", "keyboard"], chosen="ocr")
        rows = {label: detail for _ok, label, detail in P.summary_lines(r)}
        self.assertIn("1.8s", rows["OCR (screen text)"])


class Base(unittest.TestCase):
    def setUp(self):
        registry.discover()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.old = {k: cfg.get(k) for k in
                    ("log_dir", "data_dir", "backup_dir", "allowed_paths", "memory_db",
                     "vscode_settings_path", "approval_profiles_file")}
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        ws = self.tmp / "ws"
        ws.mkdir()
        cfg.set("allowed_paths", [str(ws)])
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        self.p = self.tmp / "settings.json"
        cfg.set("vscode_settings_path", str(self.p))
        cfg.set("approval_profiles_file", str(self.tmp / "mem" / "approval_profiles.json"))

    def tearDown(self):
        for k, v in self.old.items():
            cfg.set(k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()


class TestAccessibilityPreview(Base):
    def test_nayi_key_diff_file_unchanged(self):
        from core.executor import execute

        self.p.write_text('// meri settings\n{\n  "editor.fontSize": 16\n}\n', encoding="utf-8", newline="")
        before = self.sha(self.p)
        res = execute(Action("vscode_accessibility_preview", {}))
        self.assertTrue(res.ok, res.error)
        self.assertIn('+  "editor.accessibilitySupport": "on"', res.output)
        self.assertIn('"editor.fontSize": 16,', res.output)
        self.assertIn("Kuch likha nahi gaya", res.output)
        self.assertIn("T6", res.output)
        self.assertTrue(res.data["changed"])
        self.assertEqual(self.sha(self.p), before)

    def test_auto_se_on_update(self):
        self.p.write_text('{\n  "editor.accessibilitySupport": "auto",\n  "a": 1\n}\n', encoding="utf-8", newline="")
        res = self._tool()
        self.assertIn('-  "editor.accessibilitySupport": "auto",', res.output)
        self.assertIn('+  "editor.accessibilitySupport": "on",', res.output)
        self.assertNotIn('"a": 1', res.output)  # n=0 diff: sirf badli line

    def test_pehle_se_on(self):
        self.p.write_text('{\n  "editor.accessibilitySupport": "on"\n}\n', encoding="utf-8", newline="")
        res = self._tool()
        self.assertTrue(res.ok)
        self.assertIn("koi change nahi", res.output)
        self.assertFalse(res.data["changed"])

    def test_crlf(self):
        self.p.write_bytes(b'{\r\n  "editor.fontSize": 16\r\n}\r\n')
        res = self._tool()
        self.assertIn('\r\n+  "editor.accessibilitySupport": "on"\r\n', res.output)

    def test_file_missing(self):
        res = self._tool()
        self.assertFalse(res.ok)
        self.assertIn("nahi mili", res.error)

    def _tool(self):
        from core.executor import execute

        return execute(Action("vscode_accessibility_preview", {}))

    def test_rule_brain(self):
        from brain.rule_brain import RuleBrain

        b = RuleBrain()
        for text in ("vscode accessibility dikhao", "accessibility preview", "vscode accessibility on karo"):
            act = b.decide(text)
            self.assertIsNotNone(act, text)
            self.assertEqual(act.tool, "vscode_accessibility_preview", text)


class TestMainProbeFlags(unittest.TestCase):
    def test_vscode_tree_flag(self):
        import contextlib
        import io
        import main

        r = rep([Check("input", "SendInput", "ok", "callable")], layers=["keyboard"], chosen="keyboard")
        with mock.patch("core.probe.run_probe", return_value=r), \
                mock.patch("core.probe.probe_vscode_tree", return_value=["VS Code tree: test line"]) as m, \
                mock.patch("core.capabilities.remember") as rem, \
                mock.patch("core.logger.setup_logging"), contextlib.redirect_stdout(io.StringIO()):
            rc = main.main(["--probe", "--vscode-tree"])
        self.assertEqual(rc, 0)
        m.assert_called_once()
        rem.assert_called_once()

    def test_plain_probe_tree_nahi_chalta(self):
        import contextlib
        import io
        import main

        r = rep([Check("input", "SendInput", "ok", "callable")], layers=["keyboard"], chosen="keyboard")
        with mock.patch("core.probe.run_probe", return_value=r), \
                mock.patch("core.probe.probe_vscode_tree") as m, \
                mock.patch("core.capabilities.remember"), \
                mock.patch("core.logger.setup_logging"), contextlib.redirect_stdout(io.StringIO()):
            rc = main.main(["--probe"])
        self.assertEqual(rc, 0)
        m.assert_not_called()


if __name__ == "__main__":
    unittest.main()
