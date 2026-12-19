"""Repo hygiene (scripts/check_repo.py) — secrets aur runtime files git mein na jayein."""
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import redact as R
from scripts import check_repo as C

DEMO = [("demo", re.compile(r"DEMO-\d{4}"))]


class TestGitignore(unittest.TestCase):
    def test_zaroori_patterns_mojood(self):
        text = (C.ROOT / ".gitignore").read_text(encoding="utf-8")
        for pat in ("backups/", "memory/*", "logs/*", "*.db", "screenshots/", "approval_journal*"):
            self.assertIn(pat, text, pat)

    def test_runtime_raaste_ignore_hain(self):
        self.assertEqual(C.ignore_problems(), [])

    def test_fallback_patterns(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".gitignore").write_text("backups/\n*.db\n", encoding="utf-8")
            self.assertTrue(C._ignored_by_patterns(root, "backups/x"))
            self.assertTrue(C._ignored_by_patterns(root, "workspace/a.db"))
            self.assertFalse(C._ignored_by_patterns(root, "src/main.py"))


class TestSecretNames(unittest.TestCase):
    def test_secret_naam_wali_files(self):
        files = ["config/settings.json", "certs/server.pem", "deploy/.env.local",
                 "keys/id_rsa", "src/app.py", "README.md"]
        bad = C.secret_name_problems(files)
        self.assertEqual(len(bad), 4)
        self.assertTrue(any("settings.json" in b for b in bad))

    def test_saaf_files(self):
        self.assertEqual(C.secret_name_problems(["src/app.py", "README.md", "tests/test_a.py"]), [])

    def test_asli_repo_mein_koi_secret_file_tracked_nahi(self):
        files = C.tracked_files()
        if not files:
            self.skipTest("git available nahi")
        self.assertEqual(C.secret_name_problems(files), [])


class TestSecretContent(unittest.TestCase):
    def test_content_mein_secret_mila(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "notes.txt").write_text("line1\ncode DEMO-1234 hai\n", encoding="utf-8")
            with mock.patch.object(R, "_TOKENS", DEMO):
                warns = C.secret_content_warnings(["notes.txt"], root)
        self.assertEqual(len(warns), 1)
        self.assertIn("notes.txt", warns[0])
        self.assertIn("demo", warns[0])

    def test_saaf_content(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "notes.txt").write_text("kuch bhi nahi", encoding="utf-8")
            with mock.patch.object(R, "_TOKENS", DEMO):
                warns = C.secret_content_warnings(["notes.txt"], root)
        self.assertEqual(warns, [])

    def test_tests_folder_skip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p = root / "tests"
            p.mkdir()
            (p / "test_x.py").write_text("DEMO-1234", encoding="utf-8")
            with mock.patch.object(R, "_TOKENS", DEMO):
                warns = C.secret_content_warnings(["tests/test_x.py"], root)
        self.assertEqual(warns, [])

    def test_placeholder_par_warning_nahi(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "notes.txt").write_text("api_key=ollama\n", encoding="utf-8")
            warns = C.secret_content_warnings(["notes.txt"], root)
        self.assertEqual(warns, [])

    def test_asli_secret_par_warning(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "notes.txt").write_text("api_key=REALVALUE123\n", encoding="utf-8")
            warns = C.secret_content_warnings(["notes.txt"], root)
        self.assertEqual(len(warns), 1)
        self.assertIn("kv", warns[0])

    def test_binary_aur_badi_file_skip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.png").write_bytes(b"DEMO-1234")
            (root / "big.log").write_text("DEMO-1234" * 100, encoding="utf-8")
            with mock.patch.object(R, "_TOKENS", DEMO):
                warns = C.secret_content_warnings(["a.png", "big.log"], root)
        # png skip; big.log 900 bytes < 512KB limit so scanned
        self.assertEqual([w.split(":")[0] for w in warns], ["big.log"])


class TestRepoCheck(unittest.TestCase):
    def test_asli_repo_saaf(self):
        rep = C.check()
        if rep.tracked == 0:
            self.skipTest("git available nahi")
        self.assertEqual(rep.problems, [])
        self.assertEqual(rep.warnings, [])
        self.assertTrue(rep.ok)

    def test_report_ok_property(self):
        self.assertTrue(C.RepoReport().ok)
        self.assertFalse(C.RepoReport(problems=["x"]).ok)


if __name__ == "__main__":
    unittest.main()
