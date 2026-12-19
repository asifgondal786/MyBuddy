"""tools/vscode.py tests (Phase 13.1) — fake settings files, koi asli settings nahi chhui jati."""
import difflib
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import jsonc, registry
from core.config import ROOT, cfg
from core.models import Action
from tools import vscode as V

SETTINGS = (
    "// meri settings\n"
    "{\n"
    "  // editor\n"
    '  "editor.fontSize": 16,\n'
    '  "chat.tools.terminal.autoApprove": {\n'
    '    "git status": true\n'
    "  },\n"
    '  "my.own": "keep me"\n'
    "}\n"
)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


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
        self.p.write_text(SETTINGS, encoding="utf-8", newline="")
        cfg.set("vscode_settings_path", str(self.p))
        cfg.set("approval_profiles_file", str(self.tmp / "mem" / "approval_profiles.json"))

    def tearDown(self):
        for k, v in self.old.items():
            cfg.set(k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_tool(self, name, args=None, confirm=None, dry_run=False):
        from core.executor import execute

        return execute(Action(name, args or {}), confirm=confirm, dry_run=dry_run)

    @staticmethod
    def yes(*_a):
        return True

    @staticmethod
    def no(*_a):
        return False


class TestPaths(Base):
    def test_override_respected(self):
        self.assertEqual(V.settings_path(), self.p)

    def test_default_discovery(self):
        cfg.set("vscode_settings_path", "")
        app = self.tmp / "appdata"
        stable = app / "Code" / "User" / "settings.json"
        insiders = app / "Code - Insiders" / "User" / "settings.json"
        with mock.patch.dict(os.environ, {"APPDATA": str(app)}):
            self.assertEqual(V.settings_path(), stable)  # koi file nahi -> stable path
            insiders.parent.mkdir(parents=True)
            insiders.write_text("{}", encoding="utf-8")
            self.assertEqual(V.settings_path(), insiders)  # sirf insiders mojood
            stable.parent.mkdir(parents=True)
            stable.write_text("{}", encoding="utf-8")
            self.assertEqual(V.settings_path(), stable)  # dono -> stable
        with mock.patch.dict(os.environ, {"APPDATA": ""}):
            self.assertIsNone(V.settings_path())

    def test_read_write_crlf_bom(self):
        q = self.tmp / "x.json"
        V.write_settings(q, '\ufeff{\r\n  "a": 1\r\n}\r\n')
        self.assertEqual(q.read_bytes(), b'\xef\xbb\xbf{\r\n  "a": 1\r\n}\r\n')
        self.assertEqual(V.read_settings(q), '\ufeff{\r\n  "a": 1\r\n}\r\n')
        self.assertEqual(V.read_settings(self.tmp / "nahi.json"), "")


class TestProfiles(Base):
    def test_default_safe_dev_banta_hai(self):
        data, err = V.load_profiles()
        self.assertEqual(err, "")
        self.assertIn("safe-dev", data["profiles"])
        self.assertTrue(V.profiles_file().exists())
        self.assertEqual(V.refusals(data["profiles"]["safe-dev"]["settings"]), [])

    def test_safe_dev_allow_deny(self):
        term = V.default_profiles()["profiles"]["safe-dev"]["settings"]["chat.tools.terminal.autoApprove"]
        for pat in ("/^pytest\\b/", "/^python(\\.exe)? -m pytest\\b/", "/^git (status|diff|log)\\b/",
                    "/^flutter (test|analyze)\\b/", "/^dart analyze\\b/", "/^npm test\\b/",
                    "/^ruff\\b/", "/^black --check\\b/"):
            self.assertIs(term[pat], True, pat)
        for pat in ("/^git push\\b/", "/^(pip3?|npm|yarn|pnpm) (add|install|uninstall|remove)\\b/",
                    "/^flutter pub (add|install|remove|get)\\b/", "/^(rm|del|erase|rmdir)\\b/",
                    "/^sudo\\b/", "/^(reg|regedit|reg\\.exe)\\b/", "/^(deploy|taskkill|shutdown)\\b/"):
            self.assertIs(term[pat], False, pat)
        self.assertTrue(any("curl|wget" in k for k in term if term[k] is False))
        edits = V.default_profiles()["profiles"]["safe-dev"]["settings"]["chat.tools.edits.autoApprove"]
        self.assertEqual(edits, {"**/.env*": False, "**/*.pem": False, "**/*.key": False,
                                 ".github/workflows/**": False})

    def test_kharab_profiles_file(self):
        V.profiles_file().write_text("{bad json", encoding="utf-8")
        data, err = V.load_profiles()
        self.assertEqual(data, {})
        self.assertIn("padhi nahi gayi", err)

    def test_missing_profile(self):
        res = self.run_tool("vscode_approvals_apply", {"profile": "nahi-hai"})
        self.assertFalse(res.ok)
        self.assertIn("safe-dev", res.error)


class TestRefusals(Base):
    def test_forbidden_keys(self):
        for k in ("chat.tools.global.autoApprove", "chat.tools.autoApprove", "chat.agent.autopilot",
                  "chat.permissions.bypass", "chat.tools.allowAll"):
            out = V.refusals({k: True})
            self.assertTrue(out, k)
            self.assertIn("Refuse", out[0])

    def test_terminal_global_bool_ya_catchall_refuse(self):
        for v in (True, False, {"/.*/": True}, {"*": True}, {"/^.*$/": True}):
            self.assertTrue(V.refusals({"chat.tools.terminal.autoApprove": v}), v)
        self.assertTrue(V.refusals({"chat.tools.edits.autoApprove": {"**/*": True}}))
        self.assertTrue(V.refusals({"chat.tools.urls.autoApprove": {"*": {"approve": True}}}))

    def test_non_managed_key_refuse(self):
        self.assertTrue(V.refusals({"editor.fontSize": 20}))

    def test_wrong_shapes_refuse(self):
        for v in ("sab", {"pytest": "haan"}, {"pytest": {"approve": "yes"}}, {"pytest": {"x": True}}):
            self.assertTrue(V.refusals({"chat.tools.terminal.autoApprove": v}), v)

    def test_achhe_rules_allowed(self):
        good = {
            "chat.tools.terminal.autoApprove": {
                "pytest": True, "/^git status/": True, "git push": False,
                "/^npm test/": {"approve": True, "matchCommandLine": True}, "rm": None,
            },
            "chat.tools.edits.autoApprove": {"**/.env*": False, "src/**": True},
            "chat.tools.urls.autoApprove": {"https://localhost/**": True},
            "chat.tools.eligibleForAutoApproval": {"runInTerminal": False},
        }
        self.assertEqual(V.refusals(good), [])

    def test_tampered_profile_apply_refuse(self):
        data = V.default_profiles()
        data["profiles"]["safe-dev"]["settings"]["chat.tools.global.autoApprove"] = True
        V.profiles_file().write_text(json.dumps(data), encoding="utf-8")
        before = sha(self.p)
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False, "confirm_secrets": True}, confirm=self.yes)
        self.assertFalse(res.ok)
        self.assertIn("REFUSED", res.error)
        self.assertIn("Refuse", res.error)
        self.assertEqual(sha(self.p), before)


class TestApplyFlow(Base):
    def test_dry_run_exact_diff_aur_kuch_nahi_badalta(self):
        before = sha(self.p)
        res = self.run_tool("vscode_approvals_apply", {"dry_run": True})
        self.assertTrue(res.ok)
        self.assertIn("[dry-run]", res.output)
        self.assertEqual(sorted(res.data["changed"]), sorted([
            "chat.tools.terminal.autoApprove", "chat.tools.edits.autoApprove", "chat.tools.urls.autoApprove"]))
        self.assertEqual(sha(self.p), before)
        self.assertFalse((self.tmp / "bak").exists() and any((self.tmp / "bak").glob("*.json")))
        # asli apply ke baad jo file bani, uska exact unified diff dry-run mein hona chahiye
        self.run_tool("vscode_approvals_apply", {"dry_run": False, "confirm_secrets": True}, confirm=self.yes)
        new = V.read_settings(self.p)
        exp = "".join(difflib.unified_diff(SETTINGS.splitlines(keepends=True), new.splitlines(keepends=True),
                                           fromfile="a/settings.json", tofile="b/settings.json", n=0))
        self.assertIn(exp.rstrip("\n"), res.output)
        self.assertIn('+    "/^pytest', res.output)
        self.assertIn('-    "git status": true', res.output)

    def test_confirm_na_mile_to_cancel(self):
        before = sha(self.p)
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.no)
        self.assertFalse(res.ok)
        self.assertIn("Confirmation nahi mili", res.error)
        self.assertEqual(sha(self.p), before)

    def test_apply_comments_bache_backup_byte_identical(self):
        before_sha = sha(self.p)
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        self.assertTrue(res.ok, res.error)
        new = V.read_settings(self.p)
        for c in ("// meri settings", "  // editor\n", '"editor.fontSize": 16', '"my.own": "keep me"'):
            self.assertIn(c, new)
        data = jsonc.parse(new)
        self.assertEqual(data["chat.tools.terminal.autoApprove"],
                         V.default_profiles()["profiles"]["safe-dev"]["settings"]["chat.tools.terminal.autoApprove"])
        self.assertIn("chat.tools.edits.autoApprove", data)
        self.assertIn("chat.tools.urls.autoApprove", data)
        b = Path(res.data["backup"])
        self.assertTrue(b.is_file())
        self.assertEqual(sha(b), before_sha)  # byte-identical backup
        idx = (self.tmp / "bak" / "index.jsonl").read_text(encoding="utf-8")
        self.assertIn(str(self.p).replace("\\", "\\\\"), idx)
        self.assertIn(str(b).replace("\\", "\\\\"), idx)
        mgr = json.loads((self.tmp / "mem" / "vscode_managed.json").read_text(encoding="utf-8"))
        self.assertTrue(mgr["entries"]["chat.tools.terminal.autoApprove"]["existed"])
        self.assertEqual(mgr["entries"]["chat.tools.terminal.autoApprove"]["old"], {"git status": True})
        self.assertFalse(mgr["entries"]["chat.tools.edits.autoApprove"]["existed"])

    def test_backups_git_ignored(self):
        from scripts import check_repo

        self.assertTrue(check_repo._ignored_by_patterns(ROOT, "backups/20261215_000000_000000_settings.json"))
        self.assertIn(check_repo._ignored_by_git(ROOT, "backups/20261215_settings.json"), (True, None))

    def test_restore_backup_byte_identical(self):
        before_sha = sha(self.p)
        self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        self.assertNotEqual(sha(self.p), before_sha)
        res = self.run_tool("restore_backup", {"path": str(self.p)})
        self.assertTrue(res.ok, res.error)
        self.assertEqual(sha(self.p), before_sha)

    def test_dobara_apply_no_change(self):
        self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        self.assertTrue(res.ok)
        self.assertIn("Koi change nahi", res.output)

    def test_crlf_bom_trailing_comma_preserved(self):
        src = '\ufeff// top\r\n{\r\n  "a": 1,\r\n  "b": [1, 2,],\r\n}\r\n'
        self.p.write_bytes(src.encode("utf-8"))
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        self.assertTrue(res.ok, res.error)
        new = V.read_settings(self.p)
        self.assertTrue(new.startswith("\ufeff// top\r\n{"))
        self.assertEqual(new.count("\r\n"), new.count("\n"))
        self.assertNotIn("\n\n", new.replace("\r\n", ""))
        self.assertIn('  "a": 1,\r\n', new)
        self.assertIn('  "b": [1, 2,],\r\n', new)
        data = jsonc.parse(new)
        self.assertEqual(data["a"], 1)
        self.assertIn("chat.tools.terminal.autoApprove", data)

    def test_nayi_file_banti_hai(self):
        q = self.tmp / "naya" / "settings.json"
        cfg.set("vscode_settings_path", str(q))
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        self.assertTrue(res.ok, res.error)
        self.assertTrue(q.is_file())
        self.assertIsNone(res.data["backup"])
        self.assertIn("chat.tools.terminal.autoApprove", jsonc.parse(V.read_settings(q)))


class TestSecrets(Base):
    def _with_secret(self):
        src = ('{\n'
               '  "chat.tools.terminal.autoApprove": {\n'
               '    "MY_API_KEY": "plainvalue"\n'
               '  },\n'
               '  "editor.fontSize": 16\n'
               '}\n')
        self.p.write_text(src, encoding="utf-8", newline="")
        return src

    def test_dry_run_warning_naam_ke_saath_value_nahi(self):
        self._with_secret()
        res = self.run_tool("vscode_approvals_apply", {"dry_run": True})
        self.assertTrue(res.ok)
        self.assertIn("MY_API_KEY", res.output)
        self.assertIn("Settings Sync", res.output)
        self.assertNotIn("plainvalue", res.output)
        self.assertIn("[REDACTED]", res.output)

    def test_secret_ho_to_confirm_secrets_chahiye(self):
        self._with_secret()
        before = sha(self.p)
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        self.assertFalse(res.ok)
        self.assertIn("MY_API_KEY", res.error)
        self.assertNotIn("plainvalue", res.error)
        self.assertIn("confirm_secrets=true", res.error)
        self.assertEqual(sha(self.p), before)

    def test_confirm_secrets_ke_saath_apply(self):
        self._with_secret()
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False, "confirm_secrets": True}, confirm=self.yes)
        self.assertTrue(res.ok, res.error)
        self.assertIn("MY_API_KEY", res.output)
        self.assertNotIn("plainvalue", res.output)
        new = V.read_settings(self.p)
        data = jsonc.parse(new)
        self.assertIn("chat.tools.edits.autoApprove", data)
        self.assertEqual(data["editor.fontSize"], 16)  # baqi file waise hi

    def _with_placeholder(self):
        src = ('{\n'
               '  "chat.tools.terminal.autoApprove": {\n'
               '    "MY_API_KEY": "ollama"\n'
               '  },\n'
               '  "editor.fontSize": 16\n'
               '}\n')
        self.p.write_text(src, encoding="utf-8", newline="")
        return src

    def test_placeholder_par_confirm_secrets_nahi_chahiye(self):
        self._with_placeholder()
        res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        self.assertTrue(res.ok, res.error)
        self.assertIn("MY_API_KEY", res.output)
        self.assertIn("Placeholder", res.output)
        self.assertNotIn("ollama", res.output)
        data = jsonc.parse(V.read_settings(self.p))
        self.assertIn("chat.tools.edits.autoApprove", data)

    def test_placeholder_dry_run_warning_nahi(self):
        self._with_placeholder()
        res = self.run_tool("vscode_approvals_apply", {"dry_run": True})
        self.assertTrue(res.ok, res.error)
        self.assertNotIn("[!] Settings mein secret-jaisi value mili", res.output)
        self.assertIn("Placeholder values", res.output)
        self.assertNotIn("ollama", res.output)

    def test_placeholder_show_note_value_nahi(self):
        self._with_placeholder()
        res = self.run_tool("vscode_settings_show")
        self.assertTrue(res.ok, res.error)
        self.assertIn("MY_API_KEY", res.output)
        self.assertIn("placeholder", res.output)
        self.assertNotIn("ollama", res.output)

    def test_placeholder_custom_config_off_par_confirm_chahiye(self):
        old = cfg.get("known_placeholders")
        try:
            cfg.set("known_placeholders", [])
            self._with_placeholder()
            before = sha(self.p)
            res = self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
            self.assertFalse(res.ok)
            self.assertIn("confirm_secrets=true", res.error)
            self.assertNotIn("ollama", res.error)
            self.assertEqual(sha(self.p), before)
        finally:
            cfg.set("known_placeholders", old)

    def test_show_secret_naam_dikhata_value_nahi(self):
        self.p.write_text('{\n  "some.env": [{"name": "MY_API_KEY", "value": "plainvalue"}],\n'
                          '  "chat.tools.terminal.autoApprove": {"pytest": true}\n}\n', encoding="utf-8")
        res = self.run_tool("vscode_settings_show")
        self.assertTrue(res.ok, res.error)
        self.assertIn("MY_API_KEY", res.output)
        self.assertNotIn("plainvalue", res.output)
        self.assertNotIn("some.env", res.output)


class TestShow(Base):
    def test_sirf_approval_keys(self):
        res = self.run_tool("vscode_settings_show")
        self.assertTrue(res.ok, res.error)
        self.assertIn("chat.tools.terminal.autoApprove", res.output)
        self.assertIn('"git status": true', res.output)
        self.assertNotIn("editor.fontSize", res.output)
        self.assertNotIn("my.own", res.output)
        self.assertIn("Baqi 2 keys chhupayi gayi hain", res.output)
        self.assertIn("kuch set nahi kiya", res.output)

    def test_value_redact_hoti_hai(self):
        self.p.write_text('{\n  "chat.tools.terminal.autoApprove": {"MY_API_KEY": "plainvalue"}\n}\n',
                          encoding="utf-8")
        res = self.run_tool("vscode_settings_show")
        self.assertTrue(res.ok)
        self.assertIn("MY_API_KEY", res.output)
        self.assertNotIn("plainvalue", res.output)
        self.assertIn("[REDACTED]", res.output)

    def test_apply_ke_baad_managed_dikhta_hai(self):
        self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        res = self.run_tool("vscode_settings_show")
        self.assertIn("Buddy ne set ki hui keys (profile safe-dev)", res.output)

    def test_file_missing(self):
        self.p.unlink()
        res = self.run_tool("vscode_settings_show")
        self.assertFalse(res.ok)
        self.assertIn("nahi mili", res.error)

    def test_kharab_jsonc(self):
        self.p.write_text('{"a": ', encoding="utf-8")
        res = self.run_tool("vscode_settings_show")
        self.assertFalse(res.ok)
        self.assertIn("parse nahi hua", res.error)


class TestReset(Base):
    def test_reset_sirf_buddy_ki_keys_wapas(self):
        self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        # user khud kuch edit karta hai
        t = V.read_settings(self.p).replace('"my.own": "keep me",\n',
                                            '"my.own": "badla",\n  "user.new": 1,\n')
        self.assertIn("user.new", t)
        V.write_settings(self.p, t)
        pre_reset_sha = sha(self.p)
        dry = self.run_tool("vscode_approvals_reset", {"dry_run": True})
        self.assertTrue(dry.ok, dry.error)
        self.assertIn("[dry-run]", dry.output)
        self.assertEqual(sha(self.p), pre_reset_sha)
        res = self.run_tool("vscode_approvals_reset", {}, confirm=self.yes)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(sha(Path(res.data["backup"])), pre_reset_sha)
        new = V.read_settings(self.p)
        data = jsonc.parse(new)
        self.assertNotIn("chat.tools.edits.autoApprove", data)
        self.assertNotIn("chat.tools.urls.autoApprove", data)
        self.assertEqual(data["chat.tools.terminal.autoApprove"], {"git status": True})
        self.assertEqual(data["user.new"], 1)
        self.assertEqual(data["my.own"], "badla")
        self.assertIn("// meri settings", new)
        self.assertFalse((self.tmp / "mem" / "vscode_managed.json").exists())

    def test_apply_reset_roundtrip_exact(self):
        self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        res = self.run_tool("vscode_approvals_reset", {}, confirm=self.yes)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(V.read_settings(self.p), SETTINGS)

    def test_kuch_managed_nahi(self):
        res = self.run_tool("vscode_approvals_reset", {}, confirm=self.yes)
        self.assertFalse(res.ok)
        self.assertIn("khali hai", res.error)

    def test_doosri_file_ka_managed_record(self):
        self.run_tool("vscode_approvals_apply", {"dry_run": False}, confirm=self.yes)
        q = self.tmp / "other.json"
        q.write_text("{}\n", encoding="utf-8")
        cfg.set("vscode_settings_path", str(q))
        res = self.run_tool("vscode_approvals_reset", {}, confirm=self.yes)
        self.assertFalse(res.ok)
        self.assertIn("doosri file", res.error)
        self.assertEqual(q.read_text(encoding="utf-8"), "{}\n")


class TestSelftestAndBrain(Base):
    def test_selftest_steps(self):
        res = self.run_tool("vscode_approvals_selftest")
        self.assertTrue(res.ok)
        for bit in ("pytest", "git push", "Bypass Approvals", "Autopilot", "users ne report",
                    "safe-dev", str(self.p), "Managed keys file mein"):
            self.assertIn(bit, res.output)

    def test_selftest_secret_warning(self):
        self.p.write_text('{\n  "env": [{"name": "MY_API_KEY", "value": "plainvalue"}]\n}\n', encoding="utf-8")
        res = self.run_tool("vscode_approvals_selftest")
        self.assertIn("MY_API_KEY", res.output)
        self.assertNotIn("plainvalue", res.output)

    def test_rule_brain_phrases(self):
        from brain.rule_brain import RuleBrain

        b = RuleBrain()
        cases = {
            "vscode ki approvals dikhao": ("vscode_settings_show", {}),
            "vscode approvals set karo": ("vscode_approvals_apply",
                                          {"profile": "safe-dev", "dry_run": False, "confirm_secrets": True}),
            "vscode approvals wapas karo": ("vscode_approvals_reset", {}),
            "vscode approvals reset karo": ("vscode_approvals_reset", {}),
            "approvals test batao": ("vscode_approvals_selftest", {}),
            "vscode approvals test batao": ("vscode_approvals_selftest", {}),
        }
        for text, (tool, args) in cases.items():
            act = b.decide(text)
            self.assertIsNotNone(act, text)
            self.assertEqual((act.tool, act.args), (tool, args), text)

    def test_rule_brain_refusals(self):
        from brain.rule_brain import RuleBrain

        b = RuleBrain()
        for text in ("vscode me sab auto approve kar do", "vscode me bypass approvals on karo",
                     "autopilot chalu karo", "vscode autopilot on karo"):
            act = b.decide(text)
            self.assertIsNotNone(act, text)
            self.assertEqual(act.tool, "say", text)
            self.assertIn("Refuse", act.args["text"], text)

    def test_risk_for(self):
        self.assertEqual(registry.get("vscode_approvals_apply").risk_for({"dry_run": True}), V.Risk.SAFE)
        self.assertEqual(registry.get("vscode_approvals_apply").risk_for({"dry_run": False}), V.Risk.DANGEROUS)
        self.assertEqual(registry.get("vscode_approvals_reset").risk_for({"dry_run": True}), V.Risk.SAFE)
        self.assertEqual(registry.get("vscode_approvals_reset").risk_for({"dry_run": False}), V.Risk.DANGEROUS)
        self.assertEqual(registry.get("vscode_settings_show").risk_level, V.Risk.SAFE)


if __name__ == "__main__":
    unittest.main()
