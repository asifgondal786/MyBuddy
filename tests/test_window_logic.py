import tempfile
import unittest
from pathlib import Path

from ui.auth import check_password, has_password, set_password
from ui.service import BuddyService


class TestAuth(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "auth.json"

    def test_set_and_check(self):
        self.assertFalse(has_password(self.path))
        set_password("buddy-pass", self.path)
        self.assertTrue(has_password(self.path))
        self.assertTrue(check_password("buddy-pass", self.path))
        self.assertFalse(check_password("wrong", self.path))

    def test_short_password_rejected(self):
        with self.assertRaises(ValueError):
            set_password("ab", self.path)


class TestServiceText(unittest.TestCase):
    def setUp(self):
        self.service = BuddyService()

    def test_off_ignores_speech(self):
        lines = self.service.handle_text("buddy echo salam")
        self.assertEqual(lines, ["Buddy off hai. On karo."])
        self.assertFalse(self.service.listening)

    def test_on_runs_after_wake(self):
        self.service.listening = True
        lines = self.service.handle_text("buddy echo salam")
        self.assertIn("salam", lines)
        self.assertFalse(self.service.gate.armed)

    def test_plain_text_does_not_run(self):
        self.service.listening = True
        lines = self.service.handle_text("echo salam")
        self.assertTrue(lines)
        self.assertNotIn("salam", lines)
