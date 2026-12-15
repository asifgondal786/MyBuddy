"""deny_read tests: secrets wali files read_file / search_in_files se bahar nahi aatin."""
import shutil
import tempfile
import unittest
from pathlib import Path

from core import deny
from core.config import cfg


class TestDenyGlobs(unittest.TestCase):
    def test_default_block(self):
        for p in (".env", ".env.local", "C:/proj/.env.production", "certs/server.pem",
                  "private.key", "id_rsa", "id_rsa.pub", "C:/Users/x/.ssh/config",
                  "C:/Users/x/.aws/credentials", "my_secret.txt", "db_password.txt",
                  "credentials.json", "C:/Users/x/AppData/Roaming/Code/User/settings.json"):
            self.assertTrue(deny.is_denied(p), p)

    def test_default_allow(self):
        for p in ("notes.txt", "README.md", "environment.py", "keyboard.py",
                  "C:/proj/src/main.py", "monkey.txt"):
            self.assertFalse(deny.is_denied(p), p)

    def test_denied_by_glob_naam(self):
        self.assertEqual(deny.denied_by("C:/proj/.env"), ".env*")
        self.assertIn("ssh", deny.denied_by("C:/Users/x/.ssh/config"))
        self.assertEqual(deny.denied_by("notes.txt"), "")

    def test_config_extra_globs(self):
        old = cfg.get("deny_read")
        try:
            cfg.set("deny_read", ["*.vault"])
            self.assertTrue(deny.is_denied("C:/proj/app.vault"))
            self.assertEqual(deny.denied_by("app.vault"), "*.vault")
            self.assertTrue(deny.is_denied(".env"))  # defaults bhi lagte hain
        finally:
            cfg.set("deny_read", old)


class TestDenyWiring(unittest.TestCase):
    def setUp(self):
        from core import registry

        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.old = {k: cfg.get(k) for k in
                    ("log_dir", "data_dir", "backup_dir", "allowed_paths", "memory_db")}
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        cfg.set("allowed_paths", [str(self.ws)])
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        registry.discover()

    def tearDown(self):
        for k, v in self.old.items():
            cfg.set(k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_env_read_file_block(self):
        from core.executor import execute
        from core.models import Action

        env = self.ws / ".env"
        env.write_text("APP_MODE=plain\n", encoding="utf-8")
        res = execute(Action("read_file", {"path": str(env)}))
        self.assertFalse(res.ok)
        self.assertNotIn("plain", res.output + res.error)
        self.assertIn("deny_read", res.error)
        self.assertIn(".env*", res.error)

    def test_settings_json_read_file_block(self):
        from core.executor import execute
        from core.models import Action

        s = self.ws / "settings.json"
        s.write_text('{"x": 1}', encoding="utf-8")
        res = execute(Action("read_file", {"path": str(s)}))
        self.assertFalse(res.ok)
        self.assertIn("settings.json", res.error)

    def test_normal_file_ok(self):
        from core.executor import execute
        from core.models import Action

        f = self.ws / "notes.txt"
        f.write_text("hello buddy\n", encoding="utf-8")
        res = execute(Action("read_file", {"path": str(f)}))
        self.assertTrue(res.ok)
        self.assertIn("hello buddy", res.output)

    def test_search_skip_env(self):
        from core.executor import execute
        from core.models import Action

        (self.ws / ".env").write_text("MARKERZZZ=1\n", encoding="utf-8")
        (self.ws / "id_rsa").write_text("MARKERZZZ key\n", encoding="utf-8")
        (self.ws / "a.txt").write_text("MARKERZZZ ok\n", encoding="utf-8")
        res = execute(Action("search_in_files", {"pattern": "MARKERZZZ", "path": str(self.ws)}))
        self.assertTrue(res.ok)
        self.assertIn("a.txt", res.output)
        self.assertNotIn(".env", res.output)
        self.assertNotIn("id_rsa", res.output)
        self.assertEqual(res.data.get("skipped"), 2)


if __name__ == "__main__":
    unittest.main()
