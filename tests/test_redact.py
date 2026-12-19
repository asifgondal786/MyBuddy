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


class TestPairShape(unittest.TestCase):
    """VS Code jaisi pair-shape: {"name": "<sensitive naam>", "value": "..."}."""

    def test_pair_string_redact(self):
        s = '{"name": "ANTHROPIC_AUTH_TOKEN", "value": "dummy-not-real"}'
        out = redact(s)
        self.assertNotIn("dummy-not-real", out)
        self.assertIn(MASK, out)
        self.assertIn("ANTHROPIC_AUTH_TOKEN", out)  # naam rehta hai, value nahi

    def test_pair_reverse_order(self):
        s = '{"value": "plainvalue", "name": "db_password"}'
        self.assertNotIn("plainvalue", redact(s))

    def test_pair_non_sensitive_untouched(self):
        s = '{"name": "editor.fontSize", "value": "14"}'
        self.assertEqual(redact(s), s)

    def test_pair_empty_value_untouched(self):
        s = '{"name": "api_key", "value": ""}'
        self.assertEqual(redact(s), s)

    def test_pair_find_secrets_kind_line_name(self):
        text = '{\n  "env": {\n    {"name": "ANTHROPIC_AUTH_TOKEN", "value": "dummy-not-real"}\n  }\n}'
        hits = find_secrets(text)
        self.assertTrue(any(h.kind == "pair" and h.line == 3 and h.name == "ANTHROPIC_AUTH_TOKEN"
                            for h in hits), hits)
        self.assertNotIn("dummy-not-real", repr(hits))

    def test_pair_token_kind_no_duplicate(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            hits = find_secrets('{"name": "MY_TOKEN", "value": "DEMO-1234"}')
        self.assertEqual([(h.kind, h.name) for h in hits], [("demo", "MY_TOKEN")])

    def test_pair_token_value_redacted(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            out = redact('{"name": "MY_TOKEN", "value": "DEMO-1234"}')
        self.assertNotIn("DEMO-1234", out)
        self.assertIn(MASK, out)

    def test_pair_obj_dict(self):
        out = redact_obj({"name": "ANTHROPIC_AUTH_TOKEN", "value": "dummy-not-real"})
        self.assertEqual(out["name"], "ANTHROPIC_AUTH_TOKEN")
        self.assertEqual(out["value"], MASK + ":key")

    def test_pair_obj_non_sensitive(self):
        d = {"name": "editor.tabSize", "value": "4"}
        self.assertEqual(redact_obj(d), d)

    def test_pair_obj_nested_list(self):
        out = redact_obj({"env": [{"name": "api_key", "value": "zzz"}]})
        self.assertEqual(out["env"][0]["value"], MASK + ":key")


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


class PlaceholderTests(unittest.TestCase):
    """known_placeholders: placeholder value par warning nahi, redaction phir bhi."""

    def setUp(self):
        from core.config import cfg

        self.cfg = cfg
        self.old = cfg.get("known_placeholders")

    def tearDown(self):
        self.cfg.set("known_placeholders", self.old)

    def test_default_list_mein_examples(self):
        for w in ("ollama", "dummy", "local", "none", "sk-xxx"):
            self.assertIn(w, R.DEFAULT_PLACEHOLDERS)

    def test_is_placeholder_normalize(self):
        for v in ("ollama", "OLLAMA", "  ollama  ", '"sk-xxx"', "none", "local", "dummy"):
            self.assertTrue(R.is_placeholder(v), v)
        for v in ("ollama123", "real-secret", "", "  ", None, "sk-ant-xxxxxxxxxxxx"):
            self.assertFalse(R.is_placeholder(v), v)

    def test_kv_placeholder_find_secrets_skip(self):
        text = "api_key=ollama"
        self.assertEqual(find_secrets(text), [])
        self.assertFalse(has_secret(text))
        hits = find_secrets(text, include_placeholders=True)
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0].placeholder)
        self.assertEqual((hits[0].kind, hits[0].name), ("kv", "api_key"))

    def test_placeholder_bhi_redact_hoti_hai(self):
        out = redact("api_key=ollama")
        self.assertNotIn("ollama", out)
        self.assertIn(MASK, out)
        obj = redact_obj({"db_password": "ollama"})
        self.assertEqual(obj["db_password"], MASK + ":key")

    def test_token_pattern_placeholder(self):
        with mock.patch.object(R, "_TOKENS", DEMO):
            self.cfg.set("known_placeholders", ["DEMO-1234"])
            self.assertEqual(find_secrets("x DEMO-1234"), [])
            hits = find_secrets("x DEMO-1234", include_placeholders=True)
            self.assertEqual([(h.kind, h.placeholder) for h in hits], [("demo", True)])
            out = redact("x DEMO-1234")
            self.assertNotIn("1234", out)
            self.assertIn("[REDACTED:demo]", out)

    def test_pair_placeholder(self):
        text = '{"name": "MY_TOKEN", "value": "ollama"}'
        self.assertEqual(find_secrets(text), [])
        hits = find_secrets(text, include_placeholders=True)
        self.assertEqual([(h.kind, h.name, h.placeholder) for h in hits], [("pair", "MY_TOKEN", True)])
        out = redact(text)
        self.assertNotIn("ollama", out)
        self.assertIn(MASK, out)
        self.assertEqual(R.placeholder_names(text), ["MY_TOKEN"])

    def test_custom_config_aur_comma_string(self):
        self.cfg.set("known_placeholders", "foo-bar, my-placeholder")
        self.assertTrue(R.is_placeholder("FOO-BAR"))
        self.assertFalse(R.is_placeholder("ollama"))
        self.assertEqual(find_secrets("api_key=foo-bar"), [])
        self.assertTrue(has_secret("api_key=ollama"))
        self.assertEqual(R.known_placeholders(), {"foo-bar", "my-placeholder"})

    def test_khali_list_placeholder_off(self):
        self.cfg.set("known_placeholders", [])
        self.assertFalse(R.is_placeholder("ollama"))
        self.assertTrue(has_secret("api_key=ollama"))

    def test_real_secret_placeholder_nahi(self):
        hits = find_secrets("api_key=REALVALUE123")
        self.assertEqual(len(hits), 1)
        self.assertFalse(hits[0].placeholder)
        self.assertEqual(R.placeholder_names("api_key=REALVALUE123"), [])

    def test_repr_mein_value_nahi(self):
        hits = find_secrets("api_key=ollama", include_placeholders=True)
        self.assertNotIn("ollama", repr(hits))


if __name__ == "__main__":
    unittest.main()
