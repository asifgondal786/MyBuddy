"""Desktop shortcut (ui/startup.py) — asli Desktop par kuch nahi likhta.

Sirf script ka text aur raaste dekhte hain. Ek test temp folder mein nakli .lnk
bana kar delete karta hai (CreateShortcut COM use nahi hota).
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.config import ROOT
from ui import startup


class TestDesktopPath(unittest.TestCase):
    def test_desktop_dir_asli_hai(self):
        d = startup.desktop_dir()
        if os.name != "nt":
            self.assertIsNone(d)
            return
        self.assertIsNotNone(d, "Windows par Desktop milna chahiye")
        self.assertTrue(Path(d).is_dir())

    def test_shortcut_path_ka_naam(self):
        p = startup.desktop_shortcut_path()
        if p is None:
            self.skipTest("Desktop nahi mila")
        self.assertEqual(p.name, "Buddy.lnk")
        self.assertEqual(p.parent, startup.desktop_dir())

    def test_known_folder_galat_guid_none(self):
        self.assertIsNone(startup._known_folder("00000000-0000-0000-0000-000000000000"))


class TestLinkScript(unittest.TestCase):
    def setUp(self):
        self.link = Path(r"C:\Users\test\Desktop\Buddy.lnk")
        self.script = startup._link_script(self.link, "Buddy test", r"E:\MYBuddy\memory\buddy.ico")

    def test_target_pythonw_hai(self):
        self.assertIn("TargetPath", self.script)
        self.assertIn(startup.pythonw_path().name, self.script)

    def test_main_py_quoted(self):
        self.assertIn('"', self.script)
        self.assertIn("main.py", self.script)

    def test_working_directory_root(self):
        self.assertIn(str(ROOT).replace("'", "''"), self.script)

    def test_icon_line(self):
        self.assertIn("IconLocation", self.script)
        self.assertIn("buddy.ico", self.script)

    def test_bina_icon_line_nahi(self):
        script = startup._link_script(self.link, "Buddy")
        self.assertNotIn("IconLocation", script)
        self.assertIn("$s.Save()", script)

    def test_quote_escape(self):
        script = startup._link_script(Path(r"C:\it's\Buddy.lnk"), "Buddy's panel")
        self.assertIn("it''s", script)
        self.assertIn("Buddy''s", script)


class TestSetDesktopShortcut(unittest.TestCase):
    def test_off_file_hata_deta_hai(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "Buddy.lnk"
            fake.write_text("x", encoding="utf-8")
            with mock.patch.object(startup, "desktop_shortcut_path", lambda: fake):
                self.assertIsNone(startup.set_desktop_shortcut(False))
            self.assertFalse(fake.exists())

    def test_desktop_na_ho_to_saaf_error(self):
        with mock.patch.object(startup, "desktop_shortcut_path", lambda: None):
            err = startup.set_desktop_shortcut(True)
        self.assertIn("Desktop", err or "")


if __name__ == "__main__":
    unittest.main()
