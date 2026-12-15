"""core/redact.py ke tests — sirf synthetic pattern se (koi credential literal nahi)."""
import re
import unittest
from unittest import mock

from core import redact as R
from core.redact import MASK, find_secrets, has_secret, is_sensitive_key, redact, redact_obj

DEMO = [("demo", re.compile(r"DEMO-\d{4}"))]


class TestPipeline(unittest.TestCase):
    def test_mask_kind_ke_saath(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            self.assertEqual(redact("x DEMO-1234 y"), "x [REDACTED:demo] y")

    def test_find_secrets_line(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            hits = find_secrets("line1\nline2 DEMO-1234\n")
        self.assertEqual((hits[0].kind, hits[0].line), ("demo", 2))
        self.assertNotIn("1234", repr(hits))

    def test_has_secret(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            self.assertTrue(has_secret("x DEMO-1234"))
            self.assertFalse(has_secret("kuch bhi nahi"))

    def test_idempotent(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            once = redact("a DEMO-1234 b")
            self.assertEqual(redact(once), once)

    def test_plain_text_waisa_hi(self):
        self.assertEqual(redact("Buddy local PC par chalta hai."), "Buddy local PC par chalta hai.")

    def test_empty_aur_non_string(self):
        self.assertEqual(redact(""), "")
        self.assertIsNone(redact(None))
        self.assertEqual(redact(42), 42)

    def test_obj_string_value_redact(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            out = redact_obj({"note": "dekho DEMO-1234 yahan"})
        self.assertIn("[REDACTED:demo]", out["note"])

    def test_obj_khali_aur_plain(self):
        self.assertEqual(redact_obj({"n": 5, "ok": True, "none": None}),
                         {"n": 5, "ok": True, "none": None})

    def test_max_tokens_number_mask_nahi(self):
        self.assertEqual(redact('"max_tokens": 4096'), '"max_tokens": 4096')

    def test_provider_kinds_mojood_hain(self):
        kinds = {k for k, _ in R._TOKENS}
        for k in ("private_key", "anthropic", "openai", "github", "aws", "slack",
                  "google", "stripe", "jwt", "bearer", "url_creds", "kv"):
            self.assertIn(k, kinds)


class TestSensitiveKeys(unittest.TestCase):
    def test_sensitive_naam(self):
        for k in ("password", "db_password", "apiKey", "openAiApiKey", "authToken",
                  "MY_AUTH_TOKEN", "clientSecret", "access_key", "Authorization"):
            self.assertTrue(is_sensitive_key(k), k)

    def test_benign_naam(self):
        for k in ("max_tokens", "token_count", "author", "username", "enabled", "", "value"):
            self.assertFalse(is_sensitive_key(k), k)

    def test_obj_secret_key_mask(self):
        out = redact_obj({"user": "sohai", "db_password": "x", "nested": {"authToken": "y"}})
        self.assertEqual(out["user"], "sohai")
        self.assertEqual(out["db_password"], MASK + ":key")
        self.assertEqual(out["nested"]["authToken"], MASK + ":key")

    def test_khali_value_waise_hi(self):
        self.assertEqual(redact_obj({"password": ""}), {"password": ""})


class TestWiring(unittest.TestCase):
    """Redaction asli outputs mein lagti hai: audit, read_file, search_in_files."""

    def setUp(self):
        import shutil
        import tempfile
        from pathlib import Path

        from core.config import cfg
        from core import registry

        self.shutil = shutil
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
        from core.config import cfg

        for k, v in self.old.items():
            cfg.set(k, v)
        self.shutil.rmtree(self.tmp, ignore_errors=True)

    def test_audit_redact_ho_kar_likha_jata_hai(self):
        from core.executor import execute
        from core.models import Action

        with mock.patch.object(R, "_TOKENS", DEMO):
            execute(Action("echo", {"text": "code DEMO-1234 hai"}))
        line = (self.tmp / "logs" / "audit.jsonl").read_text(encoding="utf-8").splitlines()[-1]
        self.assertNotIn("DEMO-1234", line)
        self.assertIn("[REDACTED:demo]", line)

    def test_read_file_redact_karta_hai(self):
        from core.executor import execute
        from core.models import Action

        f = self.ws / "notes.txt"
        f.write_text("line1\ncode DEMO-1234 hai\n", encoding="utf-8")
        with mock.patch.object(R, "_TOKENS", DEMO):
            res = execute(Action("read_file", {"path": str(f)}))
        self.assertTrue(res.ok)
        self.assertNotIn("DEMO-1234", res.output)
        self.assertIn("[REDACTED:demo]", res.output)
        self.assertTrue(res.data.get("redacted"))

    def test_search_in_files_snippet_redact(self):
        from core.executor import execute
        from core.models import Action

        (self.ws / "a.txt").write_text("hello DEMO-1234 world\n", encoding="utf-8")
        with mock.patch.object(R, "_TOKENS", DEMO):
            res = execute(Action("search_in_files", {"pattern": "hello", "path": str(self.ws)}))
        self.assertNotIn("DEMO-1234", res.output)
        self.assertIn("[REDACTED:demo]", res.output)


if __name__ == "__main__":
    unittest.main()
