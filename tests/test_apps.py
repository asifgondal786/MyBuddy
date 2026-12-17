"""Step 14.1 tests: app profiles (core/apps.py, core/app_scan.py, tools/apps.py, RuleBrain)."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from brain.rule_brain import RuleBrain
from core import app_scan, apps, registry
from core.apps import AppProfile, AppStore, from_dict
from core.config import cfg
from core.executor import execute
from core.models import Action, Result, Risk


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        cfg.set("allowed_paths", [str(self.tmp)])
        cfg.set("projects_file", str(self.tmp / "projects.json"))
        cfg.set("apps_file", str(self.tmp / "apps.json"))
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        registry.discover()
        self.store = AppStore()
        self.store.add({"id": "vscode", "name": "Visual Studio Code", "aliases": ["vscode", "vs code", "code"],
                        "exe": "C:\\Apps\\Code.exe", "launch": "code", "process": ["Code.exe"],
                        "window_title_patterns": ["*Visual Studio Code*"]})
        self.store.add({"id": "chrome", "name": "Google Chrome", "aliases": ["chrome", "browser"],
                        "exe": "C:\\Apps\\chrome.exe", "process": ["chrome.exe"],
                        "window_title_patterns": ["*Google Chrome*"]})
        self.store.add({"id": "notepad", "name": "Notepad", "launch": "notepad.exe",
                        "process": ["notepad.exe"], "window_title_patterns": ["*Notepad*"]})
        self.store.add({"id": "keepass", "name": "KeePass", "aliases": ["keepass", "password manager"],
                        "exe": "C:\\Apps\\KeePass.exe", "process": ["KeePass.exe"],
                        "window_title_patterns": ["*KeePass*"], "sensitive": True, "allowed_actions": []})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class ProfileModelTests(unittest.TestCase):
    def test_validate_bad(self):
        cases = [
            ("x", "object"),
            ({"id": "ok"}, "exe ya launch"),
            ({"id": "ok", "launch": "x", "allowed_actions": ["fly"]}, "fly"),
            ({"id": "ok", "launch": "x", "aliases": 5}, "aliases"),
        ]
        for d, want in cases:
            errs = apps.validate_profile(d)
            self.assertTrue(errs, d)
            self.assertTrue(any(want in e for e in errs), f"{d} -> {errs}")

    def test_validate_ok(self):
        self.assertEqual(apps.validate_profile({"id": "vscode", "exe": "C:\\Code.exe"}), [])
        self.assertEqual(apps.validate_profile({"id": "a.b-c_1", "launch": "code", "allowed_actions": ["open"]}), [])

    def test_from_dict_defaults(self):
        p = from_dict({"id": "x", "launch": "x.exe"})
        self.assertEqual(p.allowed_actions, list(apps.ACTIONS))
        self.assertFalse(p.sensitive)
        self.assertEqual(p.source_hint, "manual")
        self.assertEqual(p.aliases, [])

    def test_from_dict_filters_bad_actions(self):
        p = from_dict({"id": "x", "launch": "x.exe", "allowed_actions": ["open", "fly", "close"]})
        self.assertEqual(p.allowed_actions, ["open", "close"])

    def test_to_dict_roundtrip(self):
        p = from_dict({"id": "x", "name": "X", "launch": "x.exe", "aliases": "a, b", "sensitive": True})
        self.assertEqual(from_dict(p.to_dict()), p)

    def test_str_list_forms(self):
        self.assertEqual(apps._str_list("a, b ,, c"), ["a", "b", "c"])
        self.assertEqual(apps._str_list(["x", " y ", ""]), ["x", "y"])
        self.assertEqual(apps._str_list(None), [])

    def test_slug_id(self):
        self.assertEqual(apps.slug_id("Visual Studio Code"), "visual-studio-code")
        self.assertEqual(apps.slug_id("  !!! "), "app")
        self.assertLessEqual(len(apps.slug_id("x" * 80)), 32)


class SensitiveHeuristicTests(unittest.TestCase):
    def test_known_sensitive(self):
        for name in ("KeePass", "Bitwarden", "Windows Security", "Command Prompt", "cmd.exe",
                     "Registry Editor", "Task Manager", "Windows Terminal", "PayPal", "MetaMask"):
            self.assertTrue(apps.looks_sensitive(name), name)

    def test_known_normal(self):
        for name in ("Visual Studio Code", "Google Chrome", "Notepad", "Calculator", "Paint", "Firefox"):
            self.assertEqual(apps.looks_sensitive(name), "", name)

    def test_returns_reason(self):
        self.assertEqual(apps.looks_sensitive("KeePass 2"), "keepass")


class StoreTests(Base):
    def test_missing_file_empty(self):
        self.assertEqual(AppStore(self.tmp / "nope.json").load(), ({}, []))

    def test_load_roundtrip(self):
        profiles, errs = self.store.load()
        self.assertEqual(errs, [])
        self.assertEqual(sorted(profiles), ["chrome", "keepass", "notepad", "vscode"])
        self.assertTrue(profiles["keepass"].sensitive)

    def test_bad_json(self):
        p = self.tmp / "bad.json"
        p.write_text("{bad", encoding="utf-8")
        profiles, errs = AppStore(p).load()
        self.assertEqual(profiles, {})
        self.assertTrue(errs)

    def test_wrong_shape(self):
        p = self.tmp / "bad2.json"
        p.write_text(json.dumps({"apps": [1, 2]}), encoding="utf-8")
        profiles, errs = AppStore(p).load()
        self.assertEqual(profiles, {})
        self.assertTrue(errs)

    def test_invalid_item_skipped_with_error(self):
        p = self.tmp / "mix.json"
        p.write_text(json.dumps({"apps": {"good": {"launch": "x.exe"}, "bad": {"id": "bad"}}}), encoding="utf-8")
        profiles, errs = AppStore(p).load()
        self.assertIn("good", profiles)
        self.assertNotIn("bad", profiles)
        self.assertTrue(any("bad" in e for e in errs))

    def test_add_duplicate_raises(self):
        with self.assertRaises(ValueError):
            self.store.add({"id": "vscode", "exe": "C:\\Other.exe"})

    def test_add_invalid_raises(self):
        with self.assertRaises(ValueError):
            self.store.add({"id": "bad id!", "exe": "x.exe"})

    def test_add_auto_sensitive(self):
        p = self.store.add({"id": "cmd", "name": "Command Prompt", "launch": "cmd.exe"})
        self.assertTrue(p.sensitive)
        p2 = self.store.add({"id": "calc", "name": "Calculator", "launch": "calc.exe"})
        self.assertFalse(p2.sensitive)

    def test_add_explicit_sensitive_false(self):
        p = self.store.add({"id": "banktool", "launch": "x.exe", "sensitive": False})
        self.assertFalse(p.sensitive)

    def test_remove(self):
        self.assertTrue(self.store.remove("notepad"))
        self.assertFalse(self.store.remove("notepad"))
        self.assertNotIn("notepad", self.store.load()[0])

    def test_remove_bad_file_raises(self):
        p = self.tmp / "broken.json"
        p.write_text("{bad", encoding="utf-8")
        with self.assertRaises(ValueError):
            AppStore(p).remove("x")

    def test_saved_file_shape(self):
        doc = json.loads((self.tmp / "apps.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["version"], 1)
        self.assertIn("vscode", doc["apps"])
        self.assertEqual(doc["apps"]["vscode"]["process"], ["Code.exe"])


class ResolveTests(Base):
    def setUp(self):
        super().setUp()
        self.profiles, _ = self.store.load()

    def test_exact_id(self):
        p, info = apps.resolve("vscode", self.profiles)
        self.assertEqual((p.id, info["reason"]), ("vscode", "exact"))

    def test_alias_and_case(self):
        for q in ("VS Code", "CODE", "code", "  vs   code "):
            p, info = apps.resolve(q, self.profiles)
            self.assertEqual(p.id, "vscode", q)

    def test_exe_stem_alias(self):
        p, _ = apps.resolve("chrome", self.profiles)
        self.assertEqual(p.id, "chrome")

    def test_fuzzy_typos(self):
        for q, want in (("vscod", "vscode"), ("vscdoe", "vscode"), ("chrom", "chrome"),
                        ("notepd", "notepad"), ("keepas", "keepass")):
            p, info = apps.resolve(q, self.profiles)
            self.assertIsNotNone(p, q)
            self.assertEqual(p.id, want, q)
            self.assertEqual(info["reason"], "fuzzy")

    def test_unknown_with_suggestions(self):
        p, info = apps.resolve("xyzzy", self.profiles)
        self.assertIsNone(p)
        self.assertEqual(info["reason"], "unknown")
        self.assertTrue(info["has_profiles"])

    def test_empty_query(self):
        p, info = apps.resolve("  ", self.profiles)
        self.assertIsNone(p)
        self.assertEqual(info["reason"], "empty")

    def test_no_profiles(self):
        p, info = apps.resolve("vscode", {})
        self.assertIsNone(p)
        self.assertFalse(info["has_profiles"])

    def test_ambiguous(self):
        profs = {"alpha": from_dict({"id": "alpha", "launch": "a.exe"}),
                 "alphb": from_dict({"id": "alphb", "launch": "b.exe"})}
        p, info = apps.resolve("alphc", profs)
        self.assertIsNone(p)
        self.assertEqual(info["reason"], "ambiguous")
        self.assertEqual(len(info["suggestions"]), 2)

    def test_ratio_fallback_without_rapidfuzz(self):
        self.assertEqual(apps.ratio("abc", "abc"), 1.0)
        with mock.patch.dict(sys.modules, {"rapidfuzz": None, "rapidfuzz.fuzz": None}):
            self.assertAlmostEqual(apps.ratio("abc", "abd"), 0.666, places=2)
            p, _ = apps.resolve("vscod", self.profiles)
            self.assertEqual(p.id, "vscode")

    def test_unknown_message_variants(self):
        self.assertIn("Kaunsi app?", apps.unknown_message("x", {"reason": "ambiguous", "suggestions": ["a", "b"]}))
        self.assertIn("apps_scan", apps.unknown_message("x", {"has_profiles": True, "suggestions": ["a"]}))
        self.assertIn("apps.json khali", apps.unknown_message("x", {"has_profiles": False}))

    def test_store_resolve_uses_cfg_path(self):
        p, _ = self.store.resolve("notepad")
        self.assertEqual(p.id, "notepad")


class WindowAndActionTests(Base):
    def setUp(self):
        super().setUp()
        self.profiles, _ = self.store.load()
        self.vs = self.profiles["vscode"]
        self.kp = self.profiles["keepass"]

    def test_window_matches_process(self):
        self.assertTrue(apps.window_matches(self.vs, "main.py - Visual Studio Code", "code.exe"))
        self.assertFalse(apps.window_matches(self.vs, "Inbox", "chrome.exe"))

    def test_window_matches_title_pattern(self):
        self.assertTrue(apps.window_matches(self.vs, "anything - Visual Studio Code", ""))

    def test_app_for_window(self):
        self.assertEqual(apps.app_for_window("Settings - Notepad", "notepad.exe", self.profiles).id, "notepad")
        self.assertIsNone(apps.app_for_window("Inbox", "outlook.exe", self.profiles))

    def test_find_windows_order(self):
        wins = [{"hwnd": 2, "title": "x - Visual Studio Code", "process": "Code.exe"},
                {"hwnd": 1, "title": "Inbox", "process": "chrome.exe"},
                {"hwnd": 3, "title": "y - Visual Studio Code", "process": "Code.exe"}]
        got = apps.find_windows(self.vs, wins)
        self.assertEqual([w["hwnd"] for w in got], [2, 3])

    def test_check_action_sensitive_all(self):
        for act in apps.ACTIONS:
            why = apps.check_action(self.kp, act)
            self.assertIn("Sensitive", why, act)

    def test_check_action_allowed_subset(self):
        prof = from_dict({"id": "x", "launch": "x.exe", "allowed_actions": ["open", "focus"]})
        self.assertEqual(apps.check_action(prof, "open"), "")
        self.assertIn("allowed nahi", apps.check_action(prof, "close"))

    def test_check_action_unknown_action(self):
        self.assertIn("nahi jaanta", apps.check_action(self.vs, "fly"))

    def test_launch_uses_di_launcher_and_args(self):
        seen = {}
        prof = from_dict({"id": "x", "launch": "x.exe", "default_args": ["--a"]})

        def fake_launcher(p, args):
            seen["id"], seen["args"] = p.id, args
            return {"ok": True, "method": "fake", "error": ""}

        res = apps.launch_profile(prof, ["--b"], launcher=fake_launcher)
        self.assertTrue(res["ok"])
        self.assertEqual(seen, {"id": "x", "args": ["--a", "--b"]})

    def test_launch_missing_target(self):
        prof = from_dict({"id": "x"})
        res = apps.launch_profile(prof)
        self.assertFalse(res["ok"])
        self.assertIn("exe/launch", res["error"])

    def test_launch_real_failure_is_caught(self):
        prof = from_dict({"id": "x", "exe": str(self.tmp / "no_such_app.exe")})
        res = apps.launch_profile(prof)
        self.assertFalse(res["ok"])
        self.assertTrue(res["error"])


class ScanTests(Base):
    def _fake_start(self):
        base = self.tmp / "StartMenu"
        (base / "Programs").mkdir(parents=True)
        (base / "Programs" / "Google Chrome.lnk").write_bytes(b"x")
        (base / "Programs" / "KeePass 2.lnk").write_bytes(b"x")
        (base / "Programs" / "Uninstall Foo.lnk").write_bytes(b"x")
        (base / "Programs" / "Readme.txt").write_text("x", encoding="utf-8")
        sub = base / "Programs" / "VS Code"
        sub.mkdir()
        (sub / "Visual Studio Code - Shortcut.lnk").write_bytes(b"x")
        deep = sub / "a" / "b" / "c"
        deep.mkdir(parents=True)
        (deep / "Too Deep.lnk").write_bytes(b"x")
        return [base]

    def test_clean_name(self):
        self.assertEqual(app_scan.clean_name("Visual Studio Code - Shortcut.lnk"), "Visual Studio Code")
        self.assertEqual(app_scan.clean_name("App (x64).lnk"), "App")
        self.assertEqual(app_scan.clean_name("  My   App  "), "My App")

    def test_profile_from_name(self):
        d = app_scan.profile_from_name("Google Chrome", exe="C:\\x\\chrome.exe", source_hint="app_paths")
        self.assertEqual(d["id"], "google-chrome")
        self.assertEqual(d["process"], ["chrome.exe"])
        self.assertIn("google chrome", d["aliases"])
        self.assertFalse(d["sensitive"])
        self.assertEqual(d["window_title_patterns"], ["*Google Chrome*"])
        self.assertEqual(d["source_hint"], "app_paths")

    def test_profile_from_name_sensitive_auto(self):
        self.assertTrue(app_scan.profile_from_name("KeePass 2", launch="k.exe")["sensitive"])
        self.assertTrue(app_scan.profile_from_name("cmd", exe="C:\\Windows\\cmd.exe")["sensitive"])

    def test_scan_merges_sources(self):
        props = app_scan.scan(start_dirs=self._fake_start(), app_paths={"Chrome": "C:\\x\\chrome.exe"},
                              projects=[str(self.tmp)], known={})
        ids = {c["id"]: c for c in props}
        self.assertIn("google-chrome", ids)
        self.assertIn("keepass-2", ids)
        self.assertIn("notepad", ids)  # builtin
        self.assertIn("visual-studio-code", ids)  # start menu
        # App Paths ka chrome.exe usi Google Chrome profile mein merge ho jata hai
        self.assertNotIn("chrome", ids)
        self.assertTrue(ids["google-chrome"]["exe"].lower().endswith("chrome.exe"))
        self.assertIn("chrome", ids["google-chrome"]["aliases"])
        # start menu mein VS Code mil gaya -> project hint nahi aata
        self.assertFalse(any(c["source_hint"] == "project" for c in props))

    def test_scan_project_hint_when_no_vscode(self):
        props = app_scan.scan(start_dirs=[], app_paths={}, projects=[str(self.tmp)], known={})
        ids = {c["id"]: c for c in props}
        self.assertIn("vscode", ids)
        self.assertEqual(ids["vscode"]["working_folder"], str(self.tmp))
        self.assertEqual(ids["vscode"]["source_hint"], "project")

    def test_scan_skips_junk_and_deep(self):
        props = app_scan.scan(start_dirs=self._fake_start(), known={})
        names = {c["name"].lower() for c in props}
        self.assertFalse(any("uninstall" in n for n in names))
        self.assertNotIn("too deep", names)

    def test_scan_marks_sensitive(self):
        props = app_scan.scan(start_dirs=self._fake_start(), known={})
        by = {c["id"]: c for c in props}
        self.assertTrue(by["keepass-2"]["sensitive"])
        self.assertIn("keepass", by["keepass-2"]["sensitive_reason"])
        self.assertFalse(by["google-chrome"]["sensitive"])
        self.assertEqual(by["google-chrome"]["sensitive_reason"], "")

    def test_scan_known_flags(self):
        known, _ = self.store.load()
        props = app_scan.scan(start_dirs=self._fake_start(), known=known)
        by = {c["id"]: c for c in props}
        self.assertTrue(by["notepad"]["known"])  # id match
        self.assertFalse(by["keepass-2"]["known"])

    def test_scan_no_builtin(self):
        props = app_scan.scan(include_builtin=False, known={})
        self.assertEqual(props, [])

    def test_shorthand_aliases(self):
        d = app_scan.profile_from_name("Visual Studio Code", launch="code")
        self.assertIn("vscode", d["aliases"])
        self.assertIn("vs code", d["aliases"])
        self.assertIn("code", d["aliases"])
        d2 = app_scan.profile_from_name("Google Chrome", exe="C:\\chrome.exe")
        self.assertIn("chrome", d2["aliases"])
        self.assertIn("browser", d2["aliases"])
        self.assertNotIn("vscode", app_scan.profile_from_name("KeePass 2", launch="k.exe")["aliases"])
        self.assertEqual(app_scan.extra_aliases("microsoft edge"), ["edge", "browser"])

    def test_scanned_vscode_resolves_from_vscode(self):
        props = app_scan.scan(start_dirs=self._fake_start(), known={})
        profs = {c["id"]: from_dict({k: v for k, v in c.items() if k not in ("known", "sensitive_reason")})
                 for c in props}
        p, info = apps.resolve("vscode", profs)
        self.assertEqual((p.id, info["reason"]), ("visual-studio-code", "alias"))

    def test_scan_dedupe_same_lnk_name(self):
        d1 = self._fake_start()
        d2 = self.tmp / "StartMenu2"
        d2.mkdir()
        (d2 / "Google Chrome.lnk").write_bytes(b"x")
        props = app_scan.scan(start_dirs=[*d1, d2], known={})
        self.assertEqual(sum(1 for c in props if c["id"] == "google-chrome"), 1)

    def test_scan_no_project_hint_when_vscode_known(self):
        props = app_scan.scan(app_paths={"Microsoft Visual Studio Code": "C:\\x\\Code.exe"},
                              projects=[str(self.tmp)], known={})
        self.assertFalse(any(c["source_hint"] == "project" for c in props))
        vs = [c for c in props if c["source_hint"] == "app_paths"]
        self.assertEqual(len(vs), 1)
        self.assertTrue(vs[0]["exe"].endswith("Code.exe"))

    def test_save_proposals_adds_only_new(self):
        props = app_scan.scan(start_dirs=self._fake_start(), known=self.store.load()[0])
        added, skipped = app_scan.save_proposals(props)
        self.assertIn("google-chrome", added)
        self.assertIn("keepass-2", added)
        self.assertIn("notepad", skipped)  # known
        profiles, errs = self.store.load()
        self.assertEqual(errs, [])
        self.assertTrue(profiles["keepass-2"].sensitive)
        self.assertIn("google-chrome", profiles)

    def test_save_proposals_skips_invalid(self):
        added, skipped = app_scan.save_proposals([{"id": "bad id!", "name": "x", "known": False}])
        self.assertEqual(added, [])
        self.assertEqual(len(skipped), 1)

    def test_save_proposals_bad_store_raises(self):
        (self.tmp / "apps.json").write_text("{bad", encoding="utf-8")
        with self.assertRaises(ValueError):
            app_scan.save_proposals([{"id": "x", "launch": "x.exe"}])

    def test_format_proposal_flags(self):
        line = app_scan.format_proposal({"id": "kp", "name": "KeePass", "source_hint": "start_menu",
                                         "launch": "kp.exe", "known": False, "sensitive": True,
                                         "sensitive_reason": "keepass"})
        self.assertIn("SENSITIVE:keepass", line)
        self.assertIn("kp.exe", line)

    def test_scan_all_wiring_with_fakes(self):
        dirs = self._fake_start()
        with mock.patch.object(app_scan, "_start_menu_dirs", return_value=dirs), \
                mock.patch.object(app_scan, "_read_app_paths", return_value={"Chrome": "C:\\x\\chrome.exe"}), \
                mock.patch.object(app_scan, "_read_projects", return_value=[]):
            got = app_scan.scan_all(self.store, max_items=100)
        by = {c["id"]: c for c in got}
        self.assertIn("google-chrome", by)
        self.assertTrue(by["google-chrome"]["exe"].lower().endswith("chrome.exe"))
        self.assertFalse(by["google-chrome"]["known"])
        self.assertTrue(by["notepad"]["known"])
        self.assertTrue(by["keepass-2"]["sensitive"])

    def test_scan_all_real_readers_do_not_crash(self):
        with mock.patch.object(app_scan, "_start_menu_dirs", return_value=[]), \
                mock.patch.object(app_scan, "_read_app_paths", return_value={}), \
                mock.patch.object(app_scan, "_read_projects", return_value=[]):
            got = app_scan.scan_all(self.store, max_items=50)
        self.assertTrue(any(c["id"] == "notepad" for c in got))
        self.assertTrue(all("known" in c for c in got))


class ToolTests(Base):
    def _call(self, tool, confirm=False, **args):
        cb = (lambda *a: True) if confirm else None
        return execute(Action(tool, args), confirm=cb)

    def test_tools_registered(self):
        names = {t.name for t in registry.all_tools()}
        for n in ("apps_list", "apps_scan", "app_profile_add", "app_profile_remove", "app_open",
                  "app_focus", "app_close", "app_type", "app_click"):
            self.assertIn(n, names)

    def test_apps_list(self):
        r = self._call("apps_list")
        self.assertTrue(r.ok)
        self.assertIn("vscode", r.output)
        self.assertIn("SENSITIVE", r.output)
        self.assertEqual(sorted(r.data["apps"]), ["chrome", "keepass", "notepad", "vscode"])

    def test_apps_list_filter(self):
        r = self._call("apps_list", filter="note")
        self.assertIn("notepad", r.output)
        self.assertNotIn("chrome", r.output)

    def test_apps_list_empty(self):
        cfg.set("apps_file", str(self.tmp / "empty.json"))
        r = self._call("apps_list")
        self.assertTrue(r.ok)
        self.assertIn("apps scan", r.output)

    def test_profile_add_and_remove(self):
        r = self._call("app_profile_add", id="calc", name="Calculator", launch="calc.exe")
        self.assertTrue(r.ok, r.error)
        self.assertFalse(r.data["sensitive"])
        self.assertTrue(self._call("apps_list", filter="calc").ok)
        r2 = self._call("app_profile_remove", id="calc")
        self.assertTrue(r2.ok)
        self.assertIn("nahi mili", self._call("app_profile_remove", id="calc").error)

    def test_profile_add_duplicate_and_invalid(self):
        r = self._call("app_profile_add", id="vscode", exe="C:\\Other.exe")
        self.assertFalse(r.ok)
        self.assertIn("pehle se", r.error)
        r2 = self._call("app_profile_add", id="bad id!", exe="x.exe")
        self.assertFalse(r2.ok)

    def test_profile_add_auto_sensitive(self):
        r = self._call("app_profile_add", id="cmd", name="Command Prompt", launch="cmd.exe")
        self.assertTrue(r.data["sensitive"])

    def test_open_unknown_asks(self):
        r = self._call("app_open", app="xyzzy")
        self.assertFalse(r.ok)
        self.assertIn("kaunsi app?", r.error.lower())
        self.assertTrue(r.data.get("unknown"))
        self.assertTrue(r.data.get("suggestions"))

    def test_open_typo_resolves(self):
        with mock.patch("tools.apps.launch_profile", return_value={"ok": True, "method": "fake", "error": ""}):
            r = self._call("app_open", app="vscod")
        self.assertTrue(r.ok, r.error)
        self.assertEqual(r.data["app"], "vscode")

    def test_open_sensitive_refused(self):
        with mock.patch("tools.apps.launch_profile") as lp:
            r = self._call("app_open", app="keepass")
        self.assertFalse(r.ok)
        self.assertIn("Sensitive", r.error)
        lp.assert_not_called()

    def test_open_launch_failure(self):
        with mock.patch("tools.apps.launch_profile", return_value={"ok": False, "method": "", "error": "boom"}):
            r = self._call("app_open", app="notepad")
        self.assertFalse(r.ok)
        self.assertIn("boom", r.error)

    def test_open_action_not_allowed(self):
        self.store.add({"id": "locked", "launch": "l.exe", "allowed_actions": ["focus"]})
        r = self._call("app_open", app="locked")
        self.assertFalse(r.ok)
        self.assertIn("allowed nahi", r.error)

    def test_focus_no_window(self):
        with mock.patch("tools.apps._wins", return_value=[]):
            r = self._call("app_focus", app="vscode")
        self.assertFalse(r.ok)
        self.assertIn("khuli nahi", r.error)

    def test_focus_success(self):
        wins = [{"hwnd": 10, "title": "main.py - Visual Studio Code", "process": "Code.exe", "pid": 1}]
        with mock.patch("tools.apps._wins", return_value=wins), \
                mock.patch("core.win32.foreground_window", return_value=99), \
                mock.patch("core.win32.focus_window", return_value=True) as fw:
            r = self._call("app_focus", app="vscode")
        self.assertTrue(r.ok, r.error)
        self.assertIn("Saamne aa gayi", r.output)
        fw.assert_called_once_with(10)

    def test_focus_already_foreground(self):
        wins = [{"hwnd": 10, "title": "x - Visual Studio Code", "process": "Code.exe", "pid": 1}]
        with mock.patch("tools.apps._wins", return_value=wins), \
                mock.patch("core.win32.foreground_window", return_value=10):
            r = self._call("app_focus", app="vscode")
        self.assertTrue(r.ok)
        self.assertIn("Pehle se saamne", r.output)

    def test_focus_sensitive_profile_refused(self):
        r = self._call("app_focus", app="keepass")
        self.assertFalse(r.ok)
        self.assertIn("Sensitive", r.error)

    def test_focus_sensitive_window_refused(self):
        wins = [{"hwnd": 5, "title": "Login - Chrome", "process": "chrome.exe", "pid": 1}]
        with mock.patch("tools.apps._wins", return_value=wins), \
                mock.patch("core.win32.focus_window") as fw:
            r = self._call("app_focus", app="chrome")
        self.assertFalse(r.ok)
        self.assertIn("Sensitive window", r.error)
        fw.assert_not_called()

    def test_focus_focus_fails(self):
        wins = [{"hwnd": 10, "title": "x - Visual Studio Code", "process": "Code.exe", "pid": 1}]
        with mock.patch("tools.apps._wins", return_value=wins), \
                mock.patch("core.win32.foreground_window", return_value=99), \
                mock.patch("core.win32.focus_window", return_value=False):
            r = self._call("app_focus", app="vscode")
        self.assertFalse(r.ok)

    def test_close_needs_confirm(self):
        with mock.patch("tools.apps.win32.close_window") as cw:
            r = execute(Action("app_close", {"app": "notepad"}), confirm=None)
        self.assertFalse(r.ok)
        self.assertIn("Confirmation nahi mili", r.error)
        cw.assert_not_called()

    def test_close_success_with_confirm(self):
        wins = [{"hwnd": 3, "title": "notes - Notepad", "process": "notepad.exe", "pid": 1}]
        with mock.patch("tools.apps._wins", return_value=wins), \
                mock.patch("core.win32.close_window", return_value=True) as cw:
            r = self._call("app_close", confirm=True, app="notepad")
        self.assertTrue(r.ok, r.error)
        self.assertIn("unsaved", r.output)
        cw.assert_called_once_with(3)

    def test_close_no_window(self):
        with mock.patch("tools.apps._wins", return_value=[]):
            r = self._call("app_close", confirm=True, app="notepad")
        self.assertFalse(r.ok)

    def test_close_sensitive_refused(self):
        with mock.patch("tools.apps.win32.close_window") as cw:
            r = self._call("app_close", confirm=True, app="keepass")
        self.assertFalse(r.ok)
        self.assertIn("Sensitive", r.error)
        cw.assert_not_called()

    def test_type_delegates_to_screen_type(self):
        wins = [{"hwnd": 10, "title": "x - Notepad", "process": "notepad.exe", "pid": 1}]
        fake = Result.success("Type kar diya: 5 characters", chars=5, window="x - Notepad", process="notepad.exe")
        with mock.patch("tools.apps._wins", return_value=wins), \
                mock.patch("core.win32.foreground_window", return_value=10), \
                mock.patch("tools.screen.ScreenType.run", return_value=fake) as st:
            r = self._call("app_type", app="notepad", text="hello")
        self.assertTrue(r.ok, r.error)
        self.assertIn("[notepad]", r.output)
        st.assert_called_once_with(text="hello", window="")

    def test_type_sensitive_refused(self):
        with mock.patch("tools.screen.ScreenType.run") as st:
            r = self._call("app_type", app="keepass", text="secret")
        self.assertFalse(r.ok)
        self.assertIn("Sensitive", r.error)
        st.assert_not_called()

    def test_type_action_not_allowed(self):
        self.store.add({"id": "viewer", "launch": "v.exe", "process": ["viewer.exe"],
                        "allowed_actions": ["open", "focus"]})
        r = self._call("app_type", app="viewer", text="hi")
        self.assertFalse(r.ok)
        self.assertIn("allowed nahi", r.error)

    def test_click_requires_name_or_text(self):
        r = self._call("app_click", app="notepad")
        self.assertFalse(r.ok)
        self.assertIn("name ya text", r.error)

    def test_click_delegates_to_screen_click(self):
        wins = [{"hwnd": 10, "title": "x - Notepad", "process": "notepad.exe", "pid": 1}]
        fake = Result.success("Click ho gaya: 'Save' (uia)", method="uia", target="Save")
        with mock.patch("tools.apps._wins", return_value=wins), \
                mock.patch("core.win32.foreground_window", return_value=10), \
                mock.patch("tools.screen.ScreenClick.run", return_value=fake) as sc:
            r = self._call("app_click", app="notepad", name="Save")
        self.assertTrue(r.ok, r.error)
        self.assertIn("[notepad]", r.output)
        sc.assert_called_once_with(name="Save", text="", window="", exact=False)

    def test_click_sensitive_refused(self):
        with mock.patch("tools.screen.ScreenClick.run") as sc:
            r = self._call("app_click", app="keepass", name="OK")
        self.assertFalse(r.ok)
        sc.assert_not_called()

    def test_scan_tool_read_only_no_confirm(self):
        props = app_scan.scan(start_dirs=[], known={})
        with mock.patch("core.app_scan.scan_all", return_value=props):
            r = execute(Action("apps_scan", {"save": False}), confirm=None)
        self.assertTrue(r.ok, r.error)
        self.assertIn("kuch save nahi hua", r.output)
        self.assertFalse(r.data["saved"])

    def test_scan_tool_save_needs_confirm_and_saves(self):
        props = [{"id": "foo", "name": "Foo", "exe": "", "launch": "foo.exe", "process": ["foo.exe"],
                  "window_title_patterns": ["*Foo*"], "default_args": [], "working_folder": "",
                  "sensitive": False, "allowed_actions": list(apps.ACTIONS), "source_hint": "start_menu",
                  "known": False, "sensitive_reason": ""}]
        with mock.patch("core.app_scan.scan_all", return_value=props):
            r0 = execute(Action("apps_scan", {"save": True}), confirm=None)
            self.assertFalse(r0.ok)
            self.assertIn("Confirmation nahi mili", r0.error)
            r = execute(Action("apps_scan", {"save": True}), confirm=lambda *a: True)
        self.assertTrue(r.ok, r.error)
        self.assertIn("foo", r.data["added"])
        self.assertIn("foo", self.store.load()[0])

    def test_scan_tool_risk_for(self):
        tool = registry.get("apps_scan")
        self.assertEqual(tool.risk_for({"save": False}), Risk.SAFE)
        self.assertEqual(tool.risk_for({"save": True}), Risk.DANGEROUS)

    def test_scan_tool_empty(self):
        with mock.patch("core.app_scan.scan_all", return_value=[]):
            r = execute(Action("apps_scan", {}), confirm=None)
        self.assertFalse(r.ok)


class BrainRoutingTests(Base):
    def setUp(self):
        super().setUp()
        self.brain = RuleBrain()

    def test_kholo_routes_to_app_open(self):
        a = self.brain.decide("vscode kholo")
        self.assertEqual((a.tool, a.args), ("app_open", {"app": "vscode"}))
        self.assertEqual(self.brain.decide("chrome kholo").tool, "app_open")
        self.assertEqual(self.brain.decide("vscod kholo").args["app"], "vscode")

    def test_focus_routes(self):
        a = self.brain.decide("chrome pe jao")
        self.assertEqual((a.tool, a.args), ("app_focus", {"app": "chrome"}))
        self.assertEqual(self.brain.decide("vscode saamne lao").tool, "app_focus")
        self.assertEqual(self.brain.decide("switch to chrome").tool, "app_focus")

    def test_close_routes(self):
        a = self.brain.decide("notepad band karo")
        self.assertEqual((a.tool, a.args), ("app_close", {"app": "notepad"}))
        self.assertEqual(self.brain.decide("close karo chrome").tool, "app_close")

    def test_unknown_with_profiles_goes_to_app_open(self):
        a = self.brain.decide("xyzzy kholo")
        self.assertEqual((a.tool, a.args), ("app_open", {"app": "xyzzy"}))

    def test_list_scan_add_remove(self):
        for text in ("apps ki list", "apps list", "apps dikhao", "app profiles"):
            self.assertEqual(self.brain.decide(text).tool, "apps_list", text)
        self.assertEqual(self.brain.decide("apps scan karo").tool, "apps_scan")
        self.assertEqual(self.brain.decide("apps scan").tool, "apps_scan")
        a = self.brain.decide("app add karo foo C:\\Apps\\foo.exe")
        self.assertEqual((a.tool, a.args["id"], a.args["exe"]), ("app_profile_add", "foo", "C:\\Apps\\foo.exe"))
        a2 = self.brain.decide("app add karo bar notepad")
        self.assertEqual(a2.args["launch"], "notepad")
        self.assertNotIn("exe", a2.args)
        a2b = self.brain.decide("app add karo baz notepad.exe")
        self.assertEqual(a2b.args["exe"], "notepad.exe")
        a3 = self.brain.decide("app hatao foo")
        self.assertEqual((a3.tool, a3.args), ("app_profile_remove", {"id": "foo"}))

    def test_app_type_and_click_routes(self):
        a = self.brain.decide("vscode me type karo salam")
        self.assertEqual((a.tool, a.args), ("app_type", {"app": "vscode", "text": "salam"}))
        a2 = self.brain.decide("vscode me Save par click karo")
        self.assertEqual((a2.tool, a2.args), ("app_click", {"app": "vscode", "name": "Save"}))

    def test_without_profiles_legacy_routes(self):
        cfg.set("apps_file", str(self.tmp / "none.json"))
        self.assertEqual(self.brain.decide("notepad kholo").tool, "open_app")
        self.assertEqual(self.brain.decide("vscode pe jao").tool, "window_focus")
        self.assertEqual(self.brain.decide("notepad band karo").tool, "process_stop")


class DoctorAppsTests(Base):
    def test_section_with_profiles(self):
        from ui import doctor

        rows = doctor.apps_section()
        self.assertEqual(rows[0][0], True)
        self.assertIn("4 profiles", rows[0][2])
        self.assertIn("1 sensitive", rows[0][2])

    def test_section_empty(self):
        from ui import doctor

        cfg.set("apps_file", str(self.tmp / "none.json"))
        rows = doctor.apps_section()
        self.assertIsNone(rows[0][0])
        self.assertIn("apps scan", rows[0][2])

    def test_section_bad_file(self):
        from ui import doctor

        (self.tmp / "bad.json").write_text("{bad", encoding="utf-8")
        cfg.set("apps_file", str(self.tmp / "bad.json"))
        rows = doctor.apps_section()
        self.assertIs(rows[0][0], False)


class ApprovalsSourceTests(Base):
    def test_source_from_app_profile(self):
        from core.approvals import sources

        self.store.add({"id": "github-copilot", "name": "GitHub Copilot", "exe": "C:\\Apps\\Copilot.exe",
                        "process": ["Copilot.exe"], "window_title_patterns": ["*Copilot Chat*"]})
        self.assertEqual(sources.detect_source("Chat", "Copilot.exe"), "copilot")

    def test_default_vscode_profile_stays_unknown(self):
        from core.approvals import sources

        with mock.patch.object(sources, "_companion_source", return_value=""):
            self.assertEqual(sources.detect_source("Code - main.py", "Code.exe"), "unknown")


if __name__ == "__main__":
    unittest.main()
