"""core/capabilities.py — layer (uia > ocr > keyboard) ek hi jagah se."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import capabilities as C
from core.config import cfg
from core.probe import Check, Report


def fake_report(layers=("keyboard",), chosen="keyboard"):
    return Report(checks=[Check("input", "SendInput", "ok")], layers=list(layers), chosen=chosen)


class CapCase(unittest.TestCase):
    def setUp(self):
        C.reset_cache()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "capabilities.json"
        self._ov = cfg.get("capability_override")

    def tearDown(self):
        cfg.set("capability_override", self._ov)
        C.reset_cache()
        self.tmp.cleanup()


class TestRememberAndLoad(CapCase):
    def test_remember_file_likhta_hai(self):
        info = C.remember(fake_report(), self.path)
        self.assertEqual(info["layer"], "keyboard")
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["layer"], "keyboard")
        self.assertEqual(data["layers"], ["keyboard"])
        self.assertIn("checked", data)

    def test_load_file_padhta_hai(self):
        C.remember(fake_report(("uia", "keyboard"), "uia"), self.path)
        C.reset_cache()
        data = C.load(self.path)
        self.assertEqual(data["layer"], "uia")

    def test_load_galat_file_none(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertIsNone(C.load(self.path))
        self.path.write_text('{"layer": "magic"}', encoding="utf-8")
        self.assertIsNone(C.load(self.path))

    def test_load_file_nahi_to_none(self):
        self.assertIsNone(C.load(Path(self.tmp.name) / "nahi.json"))


class TestCurrentLayer(CapCase):
    def test_cache_se_layer(self):
        C.remember(fake_report(), self.path)
        self.assertEqual(C.current_layer(self.path), "keyboard")

    def test_detect_probe_call_karta_hai(self):
        with mock.patch("core.probe.run_probe", lambda quick=True: fake_report(("ocr",), "ocr")):
            info = C.detect(quick=True, path=self.path)
        self.assertEqual(info["layer"], "ocr")
        self.assertEqual(C.current_layer(self.path), "ocr")

    def test_info_probe_dobara_nahi_chalta(self):
        C.remember(fake_report(), self.path)
        with mock.patch("core.probe.run_probe", side_effect=AssertionError("probe dobara chala")):
            info = C.info(self.path)
        self.assertEqual(info["layer"], "keyboard")


class TestOverride(CapCase):
    def test_override_jeet_jata_hai(self):
        C.remember(fake_report(("keyboard",), "keyboard"), self.path)
        cfg.set("capability_override", "ocr")
        info = C.info(self.path)
        self.assertEqual(info["layer"], "ocr")
        self.assertEqual(info["detected"], "keyboard")
        self.assertEqual(info["override"], "ocr")
        self.assertEqual(C.current_layer(self.path), "ocr")

    def test_ghalat_override_ignore(self):
        C.remember(fake_report(), self.path)
        cfg.set("capability_override", "magic")
        self.assertEqual(C.override(), "")
        self.assertEqual(C.current_layer(self.path), "keyboard")

    def test_khali_override(self):
        cfg.set("capability_override", "")
        self.assertEqual(C.override(), "")


class TestAtLeast(CapCase):
    def test_ranking(self):
        self.assertTrue(C.at_least("keyboard", "keyboard"))
        self.assertTrue(C.at_least("ocr", "uia"))
        self.assertFalse(C.at_least("uia", "ocr"))
        self.assertTrue(C.at_least("none", "keyboard"))
        self.assertFalse(C.at_least("keyboard", "none"))

    def test_default_current_layer_use_hoti_hai(self):
        C.remember(fake_report(("ocr",), "ocr"), self.path)
        with mock.patch.object(C, "current_layer", lambda path=None: "ocr"):
            self.assertTrue(C.at_least("ocr"))
            self.assertFalse(C.at_least("uia"))


class TestExplain(unittest.TestCase):
    def test_har_layer_ka_jumla(self):
        self.assertIn("UIA", C.explain("uia"))
        self.assertIn("OCR", C.explain("ocr"))
        self.assertIn("keyboard", C.explain("keyboard"))
        self.assertIn("nahi", C.explain("none"))


if __name__ == "__main__":
    unittest.main()
