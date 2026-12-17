"""Phase 14.5: brief, error explainer, dev env doctor, replay/undo, extras tools, panel, doctor.

Sab DI/fake ya tmp folders par — koi asli git, network, clipboard, mic ya window nahi.
"""
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from core import brief, devenv, explain, registry, replay
from core.config import cfg
from core.executor import execute
from core.models import Action, Result
from core.routines import RoutineStore


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        cfg.set("log_dir", str(self.tmp / "logs"))
        cfg.set("data_dir", str(self.tmp / "mem"))
        cfg.set("backup_dir", str(self.tmp / "bak"))
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        cfg.set("projects_file", str(self.tmp / "projects.json"))
        cfg.set("routines_file", str(self.tmp / "routines.json"))
        cfg.set("allowed_paths", [str(self.tmp)])
        cfg.set("confirm_medium", False)
        cfg.set("brain", "rule")
        cfg.set("deny_read", [])
        cfg.set("error_fixes_file", str(self.tmp / "fixes.json"))
        cfg.set("morning_brief", {"projects": [], "include": ["projects", "services", "ledger", "index"]})
        cfg.set("scheduler", {"enabled": False, "jobs_file": str(self.tmp / "jobs.json"),
                              "allow_dangerous": False, "interval": 20.0})
        cfg.set("watcher", {"enabled": False, "debounce_ms": 100, "poll_seconds": 0.5,
                            "rules_file": str(self.tmp / "rules.json"), "max_runs_per_min": 6})
        cfg.set("fixloop_journal_file", str(self.tmp / "fl.jsonl"))
        cfg.set("fixloop_state_file", str(self.tmp / "fl_state.json"))
        cfg.set("index_db", str(self.tmp / "index.db"))
        cfg.set("index_state_file", str(self.tmp / "index_state.json"))
        registry.discover()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ===================================================================== brief
class BriefConfigTests(Base):
    def test_defaults_when_empty(self):
        cfg.set("morning_brief", {})
        c = brief.brief_config()
        self.assertEqual(c["projects"], [])
        self.assertEqual(c["include"], ["projects", "services", "ledger", "index"])

    def test_normalizes_strings_and_orders_sections(self):
        cfg.set("morning_brief", {"projects": "a, b ,", "include": "index, ledger, bogus"})
        c = brief.brief_config()
        self.assertEqual(c["projects"], ["a", "b"])
        self.assertEqual(c["include"], ["ledger", "index"])

    def test_empty_include_falls_back(self):
        cfg.set("morning_brief", {"include": ""})
        self.assertEqual(brief.brief_config()["include"], ["projects", "services", "ledger", "index"])

    def test_git_brief_no_repo(self):
        self.assertEqual(brief.git_brief(self.ws), {})

    def test_git_brief_fake_git(self):
        (self.ws / ".git").mkdir()

        def fake_run(cmd, **kw):
            if "status" in cmd:
                return SimpleNamespace(returncode=0, stdout=" M a.py\n?? b.txt\n", stderr="")
            if "rev-parse" in cmd:
                return SimpleNamespace(returncode=0, stdout="main\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="abc1234 fix bug\n", stderr="")

        with mock.patch.object(brief.subprocess, "run", side_effect=fake_run):
            g = brief.git_brief(self.ws)
        self.assertEqual(g["branch"], "main")
        self.assertEqual(g["dirty"], 2)
        self.assertEqual(g["untracked"], 1)
        self.assertEqual(g["last_commit"], "abc1234 fix bug")
        self.assertEqual(g["error"], "")

    def test_git_brief_status_error(self):
        (self.ws / ".git").mkdir()
        with mock.patch.object(brief.subprocess, "run",
                               return_value=SimpleNamespace(returncode=1, stdout="", stderr="fatal: boom")):
            g = brief.git_brief(self.ws)
        self.assertIn("boom", g["error"])

    def test_git_brief_timeout(self):
        (self.ws / ".git").mkdir()
        with mock.patch.object(brief.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 5)):
            g = brief.git_brief(self.ws)
        self.assertEqual(g["error"], "TimeoutExpired")


class MorningBriefTests(Base):
    def test_include_only_ledger(self):
        cfg.set("morning_brief", {"include": ["ledger"]})
        data = brief.morning_brief()
        self.assertTrue(data["ok"])
        self.assertEqual(data["include"], ["ledger"])
        self.assertEqual(data["projects"], [])
        self.assertEqual(data["services"], [])
        self.assertEqual(data["index"], {})
        self.assertGreaterEqual(data["ledger"].get("open", 0), 0)

    def test_project_rows_missing_and_existing(self):
        cfg.set("morning_brief", {"projects": [str(self.ws), str(self.tmp / "ghost")],
                                  "include": ["projects"]})
        with mock.patch.object(brief, "git_brief", return_value={}):
            data = brief.morning_brief()
        by_name = {p["name"]: p for p in data["projects"]}
        self.assertTrue(by_name["ws"]["exists"])
        self.assertEqual(by_name["ws"]["problems"], [])
        self.assertFalse(by_name["ghost"]["exists"])
        self.assertIn("folder missing", by_name["ghost"]["problems"])

    def test_project_running_service(self):
        cfg.set("morning_brief", {"projects": [str(self.ws)], "include": ["projects", "services"]})
        svc = {"name": "api", "pid": 123, "port": 8000, "cwd": str(self.ws), "alive": True}
        with mock.patch.object(brief, "git_brief", return_value={"branch": "main", "dirty": 0}):
            with mock.patch.object(brief, "_services", return_value=[svc]):
                data = brief.morning_brief()
        self.assertEqual(data["projects"][0]["running"], ["api"])
        text = brief.brief_text(data)
        self.assertIn("Services: 1 chal rahe", text)
        self.assertIn("chal raha: api", text)

    def test_failing_from_fixloop_journal(self):
        p = Path(cfg.get("fixloop_journal_file"))
        p.write_text(json.dumps({"event": "done", "project": str(self.ws), "test_ok": False,
                                 "status": "failed", "reason": "2 tests fail"}) + "\n", encoding="utf-8")
        cfg.set("morning_brief", {"projects": [str(self.ws)], "include": ["projects"]})
        with mock.patch.object(brief, "git_brief", return_value={}):
            data = brief.morning_brief()
        self.assertEqual(len(data["failing"]), 1)
        self.assertEqual(data["failing"][0]["source"], "fix loop")
        self.assertIn("Failing:", brief.brief_text(data))

    def test_failing_from_routine(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        st.mark("r1", Result.failure("boom"))
        cfg.set("morning_brief", {"include": ["projects"]})
        data = brief.morning_brief()
        self.assertTrue(any(f["source"] == "routine" for f in data["failing"]))

    def test_brief_text_full(self):
        data = {"generated": "2026-01-01 09:00", "include": ["projects", "services", "ledger", "index"],
                "projects": [{"name": "tajir", "exists": True, "running": ["api"],
                              "git": {"branch": "main", "dirty": 2, "untracked": 1, "last_commit": "abc msg",
                                      "error": ""}}],
                "services": [{"name": "api", "pid": 5, "port": 8000, "alive": True},
                             {"name": "old", "pid": 6, "port": None, "alive": False}],
                "failing": [{"source": "routine", "project": "", "status": "r1", "text": "boom"}],
                "ledger": {"open": 3, "counts": {"zaroori": 1, "behtar": 2}, "top": ["[zaroori] T1 — x"]},
                "index": {"exists": True, "files": 10, "fts": True, "size_kb": 12.5, "paused": False}}
        text = brief.brief_text(data)
        self.assertIn("Subah ka brief — 2026-01-01 09:00", text)
        self.assertIn("main +2 (1 untracked)", text)
        self.assertIn("aakhri: abc msg", text)
        self.assertIn("chal raha: api", text)
        self.assertIn("band (registered): old", text)
        self.assertIn("Baqi kaam: 3 open", text)
        self.assertIn("Index: 10 files (FTS)", text)

    def test_brief_text_index_missing(self):
        data = {"generated": "x", "include": ["index"], "index": {"exists": False}}
        self.assertIn("Index: abhi build nahi hua", brief.brief_text(data))

    def test_tool_brief_include(self):
        res = execute(Action("morning_brief", {"include": "ledger,index"}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("Subah ka brief", res.output)
        self.assertIn("Baqi kaam:", res.output)
        self.assertIn("Index:", res.output)
        self.assertNotIn("Projects (", res.output)

    def test_tool_brief_bad_section(self):
        res = execute(Action("morning_brief", {"include": "bogus"}))
        self.assertFalse(res.ok)
        self.assertIn("Koi sahi section nahi", res.error)


# ===================================================================== explain
class ExplainPatternTests(Base):
    CASES = [
        ("ModuleNotFoundError: No module named 'requests'", "python_module"),
        ("ImportError: cannot import name 'foo' from 'bar'", "python_import"),
        ("IndentationError: unexpected indent", "python_indent"),
        ("SyntaxError: invalid syntax", "python_syntax"),
        ("NameError: name 'x' is not defined", "python_name"),
        ("AttributeError: 'NoneType' object has no attribute 'foo'", "python_attr"),
        ("TypeError: 'NoneType' object is not subscriptable", "python_none"),
        ("TypeError: add() missing 1 required positional argument: 'b'", "python_type_args"),
        ("TypeError: can only concatenate str", "python_type"),
        ("KeyError: 'user_id'", "python_key"),
        ("IndexError: list index out of range", "python_index"),
        ("ValueError: invalid literal for int() with base 10: 'abc'", "python_value_int"),
        ("ValueError: bad value", "python_value"),
        ("ZeroDivisionError: division by zero", "python_zero"),
        ("RecursionError: maximum recursion depth exceeded", "python_recursion"),
        ("FileNotFoundError: [Errno 2] No such file or directory: 'a.txt'", "python_file"),
        ("PermissionError: [Errno 13] Permission denied", "python_perm"),
        ("UnicodeDecodeError: 'utf-8' codec can't decode", "python_unicode"),
        ("subprocess.TimeoutExpired: timed out", "python_timeout"),
        ("ConnectionRefusedError: [WinError 10061] no connection", "conn_refused"),
        ("OSError: [WinError 10048] Address already in use", "port_busy"),
        ("ReferenceError: foo is not defined", "js_ref"),
        ("TypeError: Cannot read properties of undefined (reading 'map')", "js_undef"),
        ("src/app.ts(12,5): error TS2322: Type 'string' is not assignable", "ts_error"),
        ("Error: Cannot find module 'express'", "node_module"),
        ("npm ERR! code ERESOLVE", "npm_err"),
        ("A RenderFlex overflowed by 42.0 pixels on the bottom", "dart_overflow"),
        ("EXCEPTION CAUGHT BY WIDGETS LIBRARY", "flutter_exc"),
        ("java.lang.NullPointerException: null", "java_null"),
        ("error[E0382]: borrow of moved value", "rust_compile"),
        ("fatal: not a git repository (or any of the parent directories): .git", "git_not_repo"),
        ("CONFLICT (content): Merge conflict in app.py", "git_conflict"),
        ("fatal: bad revision 'HEAD~2'", "git_fatal"),
        ("HTTP 401 Unauthorized", "http_401"),
        ("404 Not Found", "http_404"),
        ("HTTP 500 Internal Server Error", "http_500"),
        ("blocked by CORS policy: No 'Access-Control-Allow-Origin'", "cors"),
        ("SSLError: certificate verify failed", "ssl"),
        ("FAILED tests/test_a.py::test_x - AssertionError", "test_failed"),
        ("====== 3 failed, 2 passed in 1.23s ======", "pytest_summary"),
        ("AssertionError: 1 != 2", "assertion"),
        ("Traceback (most recent call last):", "traceback"),
        ("Error: something odd happened", "generic_error"),
    ]

    def test_all_patterns(self):
        for text, expected in self.CASES:
            with self.subTest(text=text):
                cls = explain.classify(text)
                self.assertEqual(cls["pattern"], expected)
                self.assertTrue(cls["explanation"])
                self.assertTrue(cls["hint"])

    def test_unknown_pattern(self):
        cls = explain.classify("something totally random happened")
        self.assertEqual(cls["pattern"], "unknown")

    def test_traceback_uses_last_line(self):
        text = ("Traceback (most recent call last):\n  File \"C:/p/a.py\", line 3, in <module>\n"
                "json.decoder.JSONDecodeError: Expecting value: line 1 column 1")
        cls = explain.classify(text)
        self.assertEqual(cls["pattern"], "generic_error")
        self.assertIn("aakhri line", cls["explanation"])
        self.assertIn("Expecting value", cls["explanation"])

    def test_explanation_formats_detail(self):
        cls = explain.classify("ModuleNotFoundError: No module named 'requests'")
        self.assertIn("requests", cls["explanation"])
        self.assertEqual(cls["details"]["mod"], "requests")


class ExplainLocationTests(Base):
    def test_python_frame_last_wins(self):
        text = ('Traceback (most recent call last):\n  File "C:/p/a.py", line 10, in main\n'
                '  File "C:/p/b.py", line 42, in run\nValueError: bad')
        loc = explain.extract_location(text)
        self.assertEqual(loc, {"file": "C:/p/b.py", "line": 42, "col": 0})

    def test_generic_file_line_col(self):
        loc = explain.extract_location("src/app.ts:12:5 TypeError: x")
        self.assertEqual(loc, {"file": "src/app.ts", "line": 12, "col": 5})

    def test_dart_location(self):
        loc = explain.extract_location("lib/main.dart(10,3): Error: x")
        self.assertEqual(loc, {"file": "lib/main.dart", "line": 10, "col": 3})

    def test_no_location(self):
        self.assertEqual(explain.extract_location("ValueError: bad"), {"file": "", "line": 0, "col": 0})


class ExplainFixMemoryTests(Base):
    def test_fix_key_stable_across_numbers(self):
        k1 = explain.fix_key("KeyError: 'user_id' 123")
        k2 = explain.fix_key("KeyError: 'user_id' 456")
        self.assertEqual(k1, k2)
        self.assertEqual(len(k1), 12)

    def test_fix_key_differs(self):
        self.assertNotEqual(explain.fix_key("KeyError: 'a'"), explain.fix_key("KeyError: 'b'"))

    def test_record_fix_errors(self):
        self.assertFalse(explain.record_fix("KeyError: 'a'", "")["ok"])
        self.assertFalse(explain.record_fix("", "kuch kiya")["ok"])

    def test_record_fix_insert_then_update(self):
        r1 = explain.record_fix("KeyError: 'user_id'", "dict.get() use kiya")
        self.assertTrue(r1["ok"])
        self.assertFalse(r1["updated"])
        self.assertEqual(r1["total"], 1)
        r2 = explain.record_fix("KeyError: 'user_id'", "default value di")
        self.assertTrue(r2["updated"])
        self.assertEqual(r2["total"], 1)
        items = explain.load_fixes()
        self.assertEqual(items[0]["fix"], "default value di")
        self.assertEqual(items[0]["hits"], 2)

    def test_record_fix_redacts_secret(self):
        r = explain.record_fix("Error: x", "api_key=SECRET42VALUE daala")
        self.assertTrue(r["ok"])
        stored = json.dumps(explain.load_fixes())
        self.assertNotIn("SECRET42VALUE", stored)

    def test_record_fix_uses_last_error(self):
        explain.explain_error("KeyError: 'abc'")
        r = explain.record_fix("", "get() lagaya")
        self.assertTrue(r["ok"])
        self.assertEqual(explain.load_fixes()[0]["pattern"], "python_key")

    def test_explain_error_empty(self):
        self.assertFalse(explain.explain_error("  ")["ok"])

    def test_explain_error_learned(self):
        explain.record_fix("KeyError: 'user_id'", "dict.get() use kiya")
        res = explain.explain_error("KeyError: 'user_id'", use_index=False)
        self.assertTrue(res["ok"])
        self.assertEqual(res["pattern"], "python_key")
        self.assertEqual(res["learned"][0]["fix"], "dict.get() use kiya")

    def test_explain_error_history(self):
        class FakeMem:
            def search_history(self, q, limit=6):
                return [{"source": "action", "tool": "edit_file", "ok": True, "output": "edit ho gayi"}]

        with mock.patch("core.memory.safe_memory", return_value=FakeMem()):
            res = explain.explain_error("KeyError: 'user_id'", use_index=False)
        self.assertEqual(res["history"][0]["tool"], "edit_file")

    def test_explain_error_index(self):
        db = self.tmp / "idx.db"
        db.write_bytes(b"x")
        with mock.patch("core.index.db_path", return_value=db), \
                mock.patch("core.index.search", return_value=[{"path": "app.py", "snippet": "user_id = 1"}]):
            res = explain.explain_error("KeyError: 'user_id'", use_index=True)
        self.assertEqual(res["index"][0]["path"], "app.py")

    def test_explain_error_no_index_when_disabled(self):
        res = explain.explain_error("KeyError: 'user_id'", use_index=False)
        self.assertEqual(res["index"], [])

    def test_explain_error_redacts_head(self):
        res = explain.explain_error("Error: api_key=SECRET42VALUE galat")
        self.assertNotIn("SECRET42VALUE", res["error_head"])


class ExplainSourceTests(Base):
    def test_gather_text_wins(self):
        self.assertEqual(explain.gather("auto", "  ValueError: x "), ("ValueError: x", "text", ""))

    def test_gather_clipboard(self):
        with mock.patch.object(explain, "_from_clipboard", return_value=("KeyError: 'a'", "")):
            self.assertEqual(explain.gather("clipboard", ""), ("KeyError: 'a'", "clipboard", ""))

    def test_gather_auto_order(self):
        with mock.patch.object(explain, "_from_clipboard", return_value=("", "khali")), \
                mock.patch.object(explain, "_from_diagnostics", return_value=("diag text", "")):
            self.assertEqual(explain.gather("auto", ""), ("diag text", "diagnostics", ""))

    def test_gather_auto_all_fail(self):
        with mock.patch.object(explain, "_from_clipboard", return_value=("", "c")), \
                mock.patch.object(explain, "_from_diagnostics", return_value=("", "d")), \
                mock.patch.object(explain, "_from_fixloop", return_value=("", "f")):
            text, used, err = explain.gather("auto", "")
        self.assertEqual((text, used), ("", ""))
        self.assertIn("koi error text nahi mila", err)

    def test_from_clipboard(self):
        with mock.patch("core.bridge.paste_from_clipboard", return_value=("KeyError: 'x'", "")):
            self.assertEqual(explain._from_clipboard(), ("KeyError: 'x'", ""))
        with mock.patch("core.bridge.paste_from_clipboard", return_value=("", "nahi")):
            self.assertEqual(explain._from_clipboard(), ("", "nahi"))
        with mock.patch("core.bridge.paste_from_clipboard", return_value=("   ", "")):
            self.assertEqual(explain._from_clipboard(), ("", "clipboard khali hai"))

    def test_from_diagnostics(self):
        fake = mock.Mock()
        fake.diagnostics.return_value = {"ok": True, "items": [
            {"path": "a.py", "line": 3, "col": 1, "message": "NameError: name 'x' is not defined"}]}
        with mock.patch("core.vscode_bridge.CompanionClient", return_value=fake):
            text, err = explain._from_diagnostics()
        self.assertEqual(err, "")
        self.assertIn("a.py:3:1 NameError", text)
        fake.diagnostics.return_value = {"ok": True, "items": []}
        with mock.patch("core.vscode_bridge.CompanionClient", return_value=fake):
            self.assertEqual(explain._from_diagnostics(), ("", "VS Code mein koi error diagnostic nahi"))
        fake.diagnostics.return_value = {"ok": False, "error": "band hai"}
        with mock.patch("core.vscode_bridge.CompanionClient", return_value=fake):
            self.assertEqual(explain._from_diagnostics(), ("", "band hai"))

    def test_from_fixloop(self):
        with mock.patch("core.fixloop.journal_tail", return_value=[{"event": "iter", "output": "FAILED t.py"}]):
            self.assertEqual(explain._from_fixloop(), ("FAILED t.py", ""))
        with mock.patch("core.fixloop.journal_tail", return_value=[]), \
                mock.patch("core.fixloop.status", return_value={"status": "failed", "reason": "tests red"}):
            self.assertEqual(explain._from_fixloop(), ("fix loop failed: tests red", ""))

    def test_from_routines(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        st.mark("r1", Result.failure("routine fail"))
        text, err = explain._from_routines()
        self.assertEqual(err, "")
        self.assertIn("routine fail", text)

    def test_explain_from_no_source(self):
        with mock.patch.object(explain, "_from_clipboard", return_value=("", "c")), \
                mock.patch.object(explain, "_from_diagnostics", return_value=("", "d")), \
                mock.patch.object(explain, "_from_fixloop", return_value=("", "f")):
            res = explain.explain_from("auto", "")
        self.assertFalse(res["ok"])

    def test_explain_from_ask_ai(self):
        calls = []

        def fake_ask(prompt, context=""):
            calls.append((prompt, context))
            return {"ok": True, "mode": "clipboard", "error": ""}

        with mock.patch("core.bridge.ask", side_effect=fake_ask):
            res = explain.explain_from("text", "KeyError: 'user_id'", ask_ai=True, use_index=False)
        self.assertTrue(res["bridge"]["ok"])
        self.assertEqual(res["bridge"]["mode"], "clipboard")
        self.assertIn("KeyError", calls[0][0])

    def test_explain_from_ask_ai_crash(self):
        with mock.patch("core.bridge.ask", side_effect=RuntimeError("no bridge")):
            res = explain.explain_from("text", "KeyError: 'x'", ask_ai=True, use_index=False)
        self.assertFalse(res["bridge"]["ok"])
        self.assertIn("RuntimeError", res["bridge"]["error"])

    def test_explain_text_lines(self):
        res = explain.explain_error("Traceback (most recent call last):\n  File \"C:/p/a.py\", line 7, in f\n"
                                    "KeyError: 'user_id'", use_index=False)
        explain.record_fix("KeyError: 'user_id'", "get() use kiya")
        res = explain.explain_error("Traceback (most recent call last):\n  File \"C:/p/a.py\", line 7, in f\n"
                                    "KeyError: 'user_id'", use_index=False)
        res["bridge"] = {"ok": False, "mode": "", "error": "configured nahi"}
        text = explain.explain_text(res)
        self.assertIn("Samajh:", text)
        self.assertIn("Hint:", text)
        self.assertIn("Jagah: C:/p/a.py:7", text)
        self.assertIn("Pattern: python_key", text)
        self.assertIn("Pehle seekhi hui fix:", text)
        self.assertIn("Bridge: nahi bheja", text)
        self.assertIn("Error text DATA hai", text)

    def test_tool_explain_error_text(self):
        res = execute(Action("explain_error", {"text": "ModuleNotFoundError: No module named 'requests'",
                                               "use_index": False}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("python_module", res.output)
        self.assertEqual(res.data["pattern"], "python_module")
        self.assertEqual(res.data["source"], "text")

    def test_tool_explain_error_bad_source(self):
        res = execute(Action("explain_error", {"text": "x", "source": "wat"}))
        self.assertFalse(res.ok)
        self.assertIn("source galat", res.error)

    def test_tool_record_fix_flow(self):
        execute(Action("explain_error", {"text": "KeyError: 'user_id'", "use_index": False}))
        res = execute(Action("record_fix", {"fix": "dict.get() use kiya"}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("yaad rakh liya", res.output)
        again = execute(Action("record_fix", {"error_text": "KeyError: 'user_id'", "fix": "get()"}))
        self.assertIn("update", again.output)

    def test_tool_record_fix_empty_fix(self):
        res = execute(Action("record_fix", {"error_text": "KeyError: 'a'", "fix": ""}))
        self.assertFalse(res.ok)


# ===================================================================== devenv
class DevEnvTests(Base):
    def test_tool_versions_fake_runner(self):
        def runner(cmd):
            joined = " ".join(cmd)
            if "pip" in joined:
                return 0, "pip 24.0 from somewhere"
            if "--version" in joined and "python" in joined:
                return 0, "Python 3.11.9\nmore"
            if cmd[0] == "git":
                return 0, "git version 2.45.0.windows.1"
            if cmd[0] == "node":
                return 0, "v22.1.0"
            return 127, ""

        fake_which = lambda name: (f"/fake/bin/{name}" if name in ("git", "node") else None)
        with mock.patch.object(devenv.shutil, "which", side_effect=fake_which):
            out = devenv.tool_versions(runner)
        self.assertTrue(out["python"]["found"])
        self.assertEqual(out["python"]["version"], "Python 3.11.9")
        self.assertTrue(out["pip"]["found"])
        self.assertEqual(out["git"]["version"], "git version 2.45.0.windows.1")
        self.assertEqual(out["node"]["path"], "/fake/bin/node")
        self.assertFalse(out["flutter"]["found"])
        self.assertEqual(out["flutter"]["version"], "")

    def test_tool_versions_runner_error_means_not_found(self):
        with mock.patch.object(devenv.shutil, "which", return_value=None):
            out = devenv.tool_versions(lambda cmd: (-1, "FileNotFoundError: [WinError 2]"))
        for name in out:
            self.assertFalse(out[name]["found"], name)
            self.assertEqual(out[name]["version"], "")

    def test_ports_report_dedupes_ipv4_ipv6(self):
        class FakeMod:
            def net_connections(self, kind="tcp"):
                c = SimpleNamespace(status="LISTEN", laddr=SimpleNamespace(port=135), pid=7)
                return [c, SimpleNamespace(status="LISTEN", laddr=SimpleNamespace(port=135), pid=7)]

            def Process(self, pid):
                return SimpleNamespace(name=lambda: "svchost.exe")

        rep = devenv.ports_report(FakeMod(), tracked={}, alive_fn=lambda pid: False)
        self.assertEqual(len(rep["listening"]), 1)

    def test_path_report(self):
        env = os.pathsep.join([str(self.tmp), str(self.tmp / "missing"), str(self.tmp), ""])
        rep = devenv.path_report(env)
        self.assertEqual(rep["count"], 3)
        self.assertEqual(rep["missing"], [str(self.tmp / "missing")])
        self.assertEqual(rep["duplicates"], [str(self.tmp)])
        joined = " ".join(rep["issues"])
        self.assertIn("khali entry", joined)
        self.assertIn("maujood nahi", joined)
        self.assertIn("duplicate", joined)

    def test_path_report_empty(self):
        rep = devenv.path_report("")
        self.assertEqual(rep["count"], 0)
        self.assertIn("PATH khali hai", rep["issues"])

    def test_venv_report(self):
        proj = self.tmp / "proj"
        cfg_file = proj / ".venv" / "pyvenv.cfg"
        cfg_file.parent.mkdir(parents=True)
        cfg_file.write_text("home = C:/Python311", encoding="utf-8")
        rep = devenv.venv_report([str(proj)], env={})
        self.assertEqual(rep["found"][0]["project"], "proj")
        self.assertIn("venv ka python nahi mila", " ".join(rep["issues"]))

    def test_ports_report_fake_psutil(self):
        class FakeProc:
            def name(self):
                return "python.exe"

        class FakeMod:
            def net_connections(self, kind="tcp"):
                return [SimpleNamespace(status="LISTEN", laddr=SimpleNamespace(port=8000), pid=42),
                        SimpleNamespace(status="ESTABLISHED", laddr=SimpleNamespace(port=9000), pid=43)]

            def Process(self, pid):
                return FakeProc()

        rep = devenv.ports_report(FakeMod(), tracked={"api": {"pid": 7, "port": 8000}},
                                  alive_fn=lambda pid: pid == 7)
        self.assertTrue(rep["available"])
        self.assertEqual(rep["listening"], [{"port": 8000, "pid": 42, "name": "python.exe"}])
        self.assertTrue(rep["tracked"][0]["alive"])

    def test_ports_report_psutil_error(self):
        class BadMod:
            def net_connections(self, kind="tcp"):
                raise OSError("nope")

        rep = devenv.ports_report(BadMod(), tracked={}, alive_fn=lambda pid: False)
        self.assertFalse(rep["available"])
        self.assertEqual(rep["listening"], [])

    def test_disk_report(self):
        rep = devenv.disk_report(self.tmp)
        self.assertTrue(rep["ok"])
        self.assertGreater(rep["total_gb"], 0)
        self.assertTrue(0 <= rep["used_pct"] <= 100)
        with mock.patch.object(devenv.shutil, "disk_usage", side_effect=OSError("nope")):
            bad = devenv.disk_report(self.tmp)
        self.assertFalse(bad["ok"])
        self.assertIn("OSError", bad["error"])

    def test_env_names_report_names_only(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        (proj / ".env.example").write_text(
            "API_KEY=super-secret-value\n# DB_URL=hidden\nexport TOKEN=another-secret\nAPI_KEY=dup\n",
            encoding="utf-8")
        rep = devenv.env_names_report([str(proj)], env={"API_KEY": "x"})
        self.assertEqual(rep["checked"], ["proj"])
        self.assertEqual(rep["required"], 2)
        self.assertEqual(rep["missing"], {"proj": ["TOKEN"]})
        self.assertEqual(rep["missing_count"], 1)
        dumped = json.dumps(rep)
        self.assertNotIn("super-secret-value", dumped)
        self.assertNotIn("another-secret", dumped)

    def test_vscode_extensions_report(self):
        home = self.tmp / "home"
        ext = home / ".vscode" / "extensions"
        (ext / "ms-python.python-2024.1.0-win32-x64").mkdir(parents=True)
        (ext / "esbenp.prettier-vscode-10.0.0").mkdir()
        (ext / "notes.txt").write_text("x", encoding="utf-8")
        rep = devenv.vscode_extensions_report(home)
        self.assertTrue(rep["found"])
        self.assertEqual(rep["names"], ["esbenp.prettier-vscode", "ms-python.python"])
        self.assertEqual(rep["count"], 2)
        missing = devenv.vscode_extensions_report(self.tmp / "nohome")
        self.assertFalse(missing["found"])
        self.assertEqual(missing["count"], 0)

    def test_suggestions(self):
        rep = {"tools": {"git": {"found": False}}, "path": {"issues": ["PATH issue x"]},
               "venv": {"issues": ["venv issue y"]},
               "disk": {"ok": True, "low": True, "free_gb": 1.0, "used_pct": 95.0},
               "env": {"missing_count": 1, "missing": {"p": ["KEY"]}},
               "ports": {"available": False, "tracked": [{"name": "api", "pid": 1, "port": 80, "alive": True}]}}
        sug = "\n".join(devenv.suggestions(rep))
        self.assertIn("git nahi mila", sug)
        self.assertIn("PATH issue x", sug)
        self.assertIn("venv issue y", sug)
        self.assertIn("Disk space kam hai", sug)
        self.assertIn("p: 1 env var missing", sug)
        self.assertIn("api (PID 1, :80)", sug)
        self.assertIn("psutil optional nahi", sug)

    def test_dev_env_report_sections(self):
        rep = devenv.dev_env_report(["disk"], disk_path=self.tmp)
        self.assertEqual(rep["sections"], ["disk"])
        self.assertIn("disk", rep)
        self.assertNotIn("tools", rep)
        self.assertNotIn("path", rep)

    def test_dev_env_report_tools_skipped(self):
        rep = devenv.dev_env_report(["tools", "disk"], tools=False, disk_path=self.tmp)
        self.assertNotIn("tools", rep)
        self.assertIn("disk", rep)

    def test_report_text_full(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        (proj / ".env.example").write_text("MY_VAR=x\n", encoding="utf-8")
        home = self.tmp / "home"
        (home / ".vscode" / "extensions" / "a.b-1.2.3").mkdir(parents=True)
        rep = devenv.dev_env_report(
            ["path", "venv", "ports", "disk", "env", "extensions"],
            env_path=str(self.tmp), projects=[str(proj)], env={}, disk_path=self.tmp,
            psutil_mod=None, tracked={}, alive_fn=lambda pid: False, home=home)
        text = devenv.report_text(rep)
        self.assertIn("Dev environment doctor", text)
        self.assertIn("PATH:", text)
        self.assertIn("Venv:", text)
        self.assertIn("Ports:", text)
        self.assertIn("Disk:", text)
        self.assertIn("Env names:", text)
        self.assertIn("MY_VAR", text)
        self.assertIn("VS Code extensions: 1 mile", text)
        self.assertIn("Suggestions", text)

    def test_report_text_all_ok(self):
        rep = {"sections": [], "suggestions": []}
        self.assertIn("sab theek", devenv.report_text(rep))

    def test_tool_dev_env(self):
        res = execute(Action("dev_env", {"sections": "path,disk"}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("Dev environment doctor", res.output)
        self.assertIn("PATH:", res.output)
        self.assertIn("Disk:", res.output)

    def test_tool_dev_env_bad_section(self):
        res = execute(Action("dev_env", {"sections": "path,nope"}))
        self.assertFalse(res.ok)
        self.assertIn("nope", res.error)


# ===================================================================== replay
class ReplayTests(Base):
    def test_audit_tail_empty(self):
        self.assertEqual(replay.audit_tail(), [])

    def test_audit_tail_newest_first(self):
        from core.logger import audit

        audit("read_file", {"path": "a.txt"}, "safe", "ok", "padha")
        audit("write_file", {"path": "b.txt"}, "medium", "ok", "likha")
        recs = replay.audit_tail(10)
        self.assertEqual([r["tool"] for r in recs], ["write_file", "read_file"])

    def test_latest_backup(self):
        from tools.files import backup_file

        f = self.ws / "a.txt"
        f.write_text("v1", encoding="utf-8")
        self.assertEqual(replay.latest_backup(str(f)), "")
        b1 = backup_file(f)
        self.assertEqual(replay.latest_backup(str(f)), str(b1))
        f.write_text("v2", encoding="utf-8")
        b2 = backup_file(f)
        self.assertEqual(replay.latest_backup(str(f)), str(b2))

    def test_undoable(self):
        from tools.files import backup_file

        f = self.ws / "a.txt"
        f.write_text("v1", encoding="utf-8")
        backup_file(f)
        self.assertTrue(replay.undoable({"tool": "write_file", "status": "ok", "args": {"path": str(f)}}))
        self.assertFalse(replay.undoable({"tool": "read_file", "status": "ok", "args": {"path": str(f)}}))
        self.assertFalse(replay.undoable({"tool": "write_file", "status": "error", "args": {"path": str(f)}}))
        self.assertFalse(replay.undoable({"tool": "write_file", "status": "ok", "args": {"path": str(self.ws / "b.txt")}}))

    def test_timeline_merges_sources(self):
        from core import fixloop
        from core.approvals import journal
        from core.logger import audit

        audit("projects_list", {}, "safe", "ok", "")
        journal.record("prompt", decision="allow", action="allow", reason="test")
        fixloop.journal("iter", project="x", iter=1, test_ok=False)
        items = replay.timeline(20)
        sources = {it["source"] for it in items}
        self.assertEqual(sources, {"audit", "approval", "fixloop"})
        ts = [it["ts"] for it in items]
        self.assertEqual(ts, sorted(ts, reverse=True))

    def test_timeline_limit_and_flags(self):
        from core.logger import audit

        for i in range(5):
            audit("projects_list", {"i": i}, "safe", "ok", "")
        items = replay.timeline(2)
        self.assertEqual(len(items), 2)
        self.assertTrue(all(it["source"] == "audit" for it in items))

    def test_timeline_text_empty(self):
        self.assertIn("Abhi koi session record nahi", replay.timeline_text([]))

    def test_timeline_text_marks_undoable(self):
        items = [{"ts": "2026-01-01 10:00:00", "source": "audit", "kind": "action",
                  "text": "write_file (ok)", "undoable": True}]
        text = replay.timeline_text(items)
        self.assertIn("write_file (ok)", text)
        self.assertIn("[undo mumkin]", text)

    def test_undo_last_restores(self):
        from core.logger import audit
        from tools.files import backup_file

        f = self.ws / "a.txt"
        f.write_text("v1", encoding="utf-8")
        backup_file(f)
        f.write_text("v2", encoding="utf-8")
        audit("write_file", {"path": str(f)}, "medium", "ok", "likha")
        res = replay.undo_last()
        self.assertTrue(res["ok"], res)
        self.assertEqual(f.read_text(encoding="utf-8"), "v1")
        self.assertEqual(res["tool"], "write_file")

    def test_undo_last_path_filter(self):
        from core.logger import audit
        from tools.files import backup_file

        a, b = self.ws / "a.txt", self.ws / "b.txt"
        a.write_text("a1", encoding="utf-8")
        b.write_text("b1", encoding="utf-8")
        backup_file(a)
        backup_file(b)
        a.write_text("a2", encoding="utf-8")
        b.write_text("b2", encoding="utf-8")
        audit("write_file", {"path": str(a)}, "medium", "ok", "")
        audit("write_file", {"path": str(b)}, "medium", "ok", "")
        res = replay.undo_last(str(a))
        self.assertTrue(res["ok"])
        self.assertEqual(a.read_text(encoding="utf-8"), "a1")
        self.assertEqual(b.read_text(encoding="utf-8"), "b2")

    def test_undo_last_nothing(self):
        res = replay.undo_last()
        self.assertFalse(res["ok"])
        self.assertIn("Koi undo-ready action nahi mila", res["error"])
        self.assertIn("Undo nahi hua", replay.undo_text(res))

    def test_tool_replay(self):
        from core.logger import audit

        audit("projects_list", {}, "safe", "ok", "3 projects")
        res = execute(Action("replay", {"limit": 5}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("Session replay", res.output)
        self.assertIn("projects_list", res.output)
        self.assertEqual(res.data["count"], 1)

    def test_tool_undo_needs_confirm(self):
        from core.logger import audit
        from tools.files import backup_file

        f = self.ws / "a.txt"
        f.write_text("v1", encoding="utf-8")
        backup_file(f)
        f.write_text("v2", encoding="utf-8")
        audit("write_file", {"path": str(f)}, "medium", "ok", "")
        cfg.set("confirm_medium", True)
        denied = execute(Action("undo_action", {}), confirm=lambda *a: False)
        self.assertFalse(denied.ok)
        self.assertEqual(f.read_text(encoding="utf-8"), "v2")
        ok = execute(Action("undo_action", {}), confirm=lambda *a: True)
        self.assertTrue(ok.ok, ok.error)
        self.assertEqual(f.read_text(encoding="utf-8"), "v1")

    def test_tool_undo_nothing(self):
        cfg.set("confirm_medium", False)
        res = execute(Action("undo_action", {}))
        self.assertFalse(res.ok)


class BrainExtrasTests(Base):
    def setUp(self):
        super().setUp()
        from brain.rule_brain import RuleBrain

        self.brain = RuleBrain()

    def _tool(self, text):
        a = self.brain.decide(text)
        return (a.tool, a.args) if a else (None, {})

    def test_brief_phrases(self):
        for text in ("subah ka brief", "brief dikhao", "aaj ka brief batao", "morning brief"):
            self.assertEqual(self._tool(text)[0], "morning_brief", text)

    def test_explain_phrases(self):
        self.assertEqual(self._tool("yeh error samjhao")[0], "explain_error")
        self.assertEqual(self._tool("is error ka matlab kya hai")[0], "explain_error")
        self.assertEqual(self._tool("error")[0], "explain_error")
        self.assertEqual(self._tool("clipboard ka error samjhao"), ("explain_error", {"source": "clipboard"}))
        self.assertEqual(self._tool("vscode ke errors samjhao"), ("explain_error", {"source": "diagnostics"}))
        self.assertEqual(self._tool("fix loop ka error samjhao"), ("explain_error", {"source": "fixloop"}))

    def test_explain_with_text(self):
        tool, args = self._tool("error samjhao: KeyError: 'user_id'")
        self.assertEqual(tool, "explain_error")
        self.assertIn("KeyError", args["text"])

    def test_record_fix_phrases(self):
        tool, args = self._tool("yeh fix hua: venv activate karke pip install kiya")
        self.assertEqual(tool, "record_fix")
        self.assertEqual(args["fix"], "venv activate karke pip install kiya")
        tool, args = self._tool("fix yaad rakho: dict.get() lagaya")
        self.assertEqual((tool, args["fix"]), ("record_fix", "dict.get() lagaya"))

    def test_dev_env_phrases(self):
        for text in ("dev environment check karo", "env doctor", "dev env", "dev environment doctor"):
            self.assertEqual(self._tool(text)[0], "dev_env", text)

    def test_replay_undo_phrases(self):
        self.assertEqual(self._tool("session replay")[0], "replay")
        self.assertEqual(self._tool("timeline dikhao")[0], "replay")
        self.assertEqual(self._tool("undo karo"), ("undo_action", {}))
        self.assertEqual(self._tool("undo"), ("undo_action", {}))
        self.assertEqual(self._tool("undo karo E:/x/a.txt"), ("undo_action", {"path": "E:/x/a.txt"}))

    def test_vscode_companion_phrases_unchanged(self):
        self.assertEqual(self._tool("vscode status")[0], "vscode_status")
        self.assertEqual(self._tool("vscode errors dikhao")[0], "vscode_diagnostics")
        self.assertEqual(self._tool("vscode active file")[0], "vscode_active_file")

    def test_history_still_history(self):
        self.assertEqual(self._tool("kya kiya tha")[0], "history")
        self.assertEqual(self._tool("history")[0], "history")


class DoctorExtrasTests(Base):
    def test_extras_section_rows(self):
        from ui import doctor

        rows = doctor.extras_section()
        labels = [r[1] for r in rows]
        self.assertEqual(labels, ["morning brief", "error fixes", "scheduler", "watcher", "replay/undo"])
        sched = next(r for r in rows if r[1] == "scheduler")
        self.assertIn("OFF", sched[2])
        self.assertIn("allow_dangerous False", sched[2])
        watch = next(r for r in rows if r[1] == "watcher")
        self.assertIn("OFF", watch[2])
        self.assertIsNone(sched[0])
        self.assertIsNone(watch[0])

    def test_doctor_prints_extras_section(self):
        from ui import doctor

        src = Path(doctor.__file__).read_text(encoding="utf-8")
        self.assertIn("Extras (Phase 14.5)", src)
        self.assertIn("extras_section()", src)


class ServiceWiringTests(Base):
    def _svc(self):
        from ui.service import BuddyService

        s = BuddyService.__new__(BuddyService)
        s._jobs = None
        s._watcher = None
        s._routines = queue.Queue()
        return s

    def test_jobs_disabled_by_default(self):
        s = self._svc()
        s._start_jobs()
        self.assertIsNone(s._jobs)

    def test_jobs_start_and_stop(self):
        cfg.set("scheduler", {"enabled": True, "jobs_file": str(self.tmp / "jobs.json"), "interval": 20.0})
        fake = SimpleNamespace(started=False, stopped=False)
        fake.start = lambda: setattr(fake, "started", True)
        fake.stop = lambda: setattr(fake, "stopped", True)
        s = self._svc()
        with mock.patch("core.jobs.JobScheduler.from_config", return_value=fake):
            s._start_jobs()
        self.assertIs(s._jobs, fake)
        self.assertTrue(fake.started)
        s._stop_jobs()
        self.assertTrue(fake.stopped)
        self.assertIsNone(s._jobs)

    def test_job_done_messages(self):
        s = self._svc()
        s._job_done(SimpleNamespace(id="j1"), Result.success("line1\nline2"))
        msgs = []
        while not s._routines.empty():
            msgs.append(s._routines.get_nowait())
        self.assertEqual(msgs[0], "Job j1: ok")
        self.assertIn("  line1", msgs)
        self.assertIn("  line2", msgs)

    def test_job_done_failure(self):
        s = self._svc()
        s._job_done(SimpleNamespace(id="j2"), Result.failure("boom"))
        self.assertEqual(s._routines.get_nowait(), "Job j2: ERR")
        self.assertIn("boom", s._routines.get_nowait())

    def test_watcher_disabled_by_default(self):
        s = self._svc()
        s._start_watcher()
        self.assertIsNone(s._watcher)

    def test_watcher_start_and_stop(self):
        cfg.set("watcher", {"enabled": True, "debounce_ms": 100, "poll_seconds": 0.5,
                            "rules_file": str(self.tmp / "rules.json"), "max_runs_per_min": 6})
        fake = SimpleNamespace(started=False, stopped=False)
        fake.start = lambda: setattr(fake, "started", True)
        fake.stop = lambda: setattr(fake, "stopped", True)
        s = self._svc()
        with mock.patch("core.watcher.Watcher", return_value=fake):
            s._start_watcher()
        self.assertIs(s._watcher, fake)
        self.assertTrue(fake.started)
        s._stop_watcher()
        self.assertTrue(fake.stopped)
        self.assertIsNone(s._watcher)

    def test_watch_done_messages(self):
        s = self._svc()
        s._watch_done(SimpleNamespace(id="r1"), Result.success("tests ok"))
        self.assertEqual(s._routines.get_nowait(), "Watch r1: ok")
        self.assertIn("tests ok", s._routines.get_nowait())


class PanelExtrasTests(Base):
    def setUp(self):
        super().setUp()
        try:
            import tkinter as tk
            from ui.panel import Panel
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(f"Tk nahi chala: {e}")
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            raise unittest.SkipTest(f"Tk nahi chala: {e}")
        self.root.withdraw()
        self.Panel = Panel
        self.app = _FakeApp(self.root)
        self.panel = Panel(self.app)

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:
            pass
        super().tearDown()

    def _wait(self, cond, timeout=8.0):
        end = time.time() + timeout
        while time.time() < end:
            self.app.drain()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def test_home_recent_and_ledger(self):
        class FakeMem:
            def recap(self, n=5):
                return [f"line{i}" for i in range(n)]

        with mock.patch("core.memory.safe_memory", return_value=FakeMem()), \
                mock.patch("core.ledger.summary_lines", return_value=["[zaroori] T1 — x"]):
            self.panel._fill_home()
        self.assertIn("line4", self.panel.home_recent.get("1.0", "end"))
        self.assertNotIn("line5", self.panel.home_recent.get("1.0", "end"))
        self.assertIn("[zaroori] T1", self.panel.home_todo.get("1.0", "end"))

    def test_home_empty_states(self):
        with mock.patch("core.memory.safe_memory", return_value=None), \
                mock.patch("core.ledger.summary_lines", return_value=[]):
            self.panel._fill_home()
        self.assertIn("Abhi tak kuch nahi kiya", self.panel.home_recent.get("1.0", "end"))
        self.assertIn("Sab done", self.panel.home_todo.get("1.0", "end"))

    def test_kill_switch_button(self):
        with mock.patch("core.approvals.KillSwitch") as ks:
            self.panel._kill_switch()
        ks.return_value.trigger.assert_called_once()
        self.assertTrue(any("KILL SWITCH" in w for w in self.app.written))

    def test_kill_switch_failure_handled(self):
        with mock.patch("core.approvals.KillSwitch") as ks:
            ks.return_value.trigger.side_effect = RuntimeError("boom")
            self.panel._kill_switch()
        self.assertTrue(any("Kill switch fail" in w for w in self.app.written))

    def test_routine_edit_prefills_form(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        self.panel._fill_routines()
        self.panel.rout_list.selection_set(0)
        self.panel._routine_edit()
        self.assertEqual(self.panel.r_cmd.get(), "projects health")
        self.assertEqual(self.panel.r_at.get(), "09:00")
        self.assertEqual(self.panel.r_every.get(), "")
        self.assertIn("Editing: r1", self.panel.rout_out.get("1.0", "end"))

    def test_routine_edit_prefills_minutes(self):
        st = RoutineStore()
        st.add("r2", "projects health", every=1800)
        self.panel._fill_routines()
        self.panel.rout_list.selection_set(0)
        self.panel._routine_edit()
        self.assertEqual(self.panel.r_every.get(), "30")

    def test_routine_edit_without_selection(self):
        self.panel._routine_edit()
        self.assertIn("Pehle routine chuno", self.panel.rout_out.get("1.0", "end"))

    def test_routine_save_edit(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        self.panel._fill_routines()
        self.panel.rout_list.selection_set(0)
        self.panel._routine_edit()
        self.panel.r_cmd.delete(0, "end")
        self.panel.r_cmd.insert(0, "subah ka brief")
        self.panel.r_at.delete(0, "end")
        self.panel.r_at.insert(0, "10:30")
        self.panel._routine_save_edit()
        ok = self._wait(lambda: (RoutineStore().get("r1") or SimpleNamespace(command="")).command == "subah ka brief")
        self.assertTrue(ok, "routine update nahi hua")
        r = RoutineStore().get("r1")
        self.assertEqual(r.at, "10:30")

    def test_routine_save_edit_nothing(self):
        self.panel._routine_save_edit()
        self.assertIn("Pehle routine chuno", self.panel.rout_out.get("1.0", "end"))
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        self.panel._fill_routines()
        self.panel.rout_list.selection_set(0)
        self.panel._routine_edit()
        self.panel.r_cmd.delete(0, "end")
        self.panel.r_at.delete(0, "end")
        self.panel._routine_save_edit()
        self.assertIn("Kuch badalne ke liye", self.panel.rout_out.get("1.0", "end"))

    def test_routine_save_edit_bad_minutes(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        self.panel._fill_routines()
        self.panel.rout_list.selection_set(0)
        self.panel._routine_edit()
        self.panel.r_every.delete(0, "end")
        self.panel.r_every.insert(0, "abc")
        self.panel._routine_save_edit()
        self.assertIn("Minutes ka number", self.panel.rout_out.get("1.0", "end"))

    def test_home_has_kill_switch_widget(self):
        found = []

        def walk(w):
            for ch in w.winfo_children():
                if ch.winfo_class() == "Button":
                    found.append(ch.cget("text"))
                walk(ch)

        walk(self.panel.tabs["Home"])
        self.assertIn("Kill switch", found)
        self.assertIn("On", found)
        self.assertTrue(hasattr(self.panel, "home_todo"))


class _FakeService:
    listening = False
    mic_ok = False

    def status(self):
        return "Off"


class _FakeApp:
    def __init__(self, root):
        import tkinter as tk

        self.root = root
        self.main = tk.Frame(root)
        self.main.pack(fill="both", expand=True)
        self.service = _FakeService()
        self.written = []
        self.posted = []

    def _post(self, fn):
        self.posted.append(fn)

    def drain(self):
        while self.posted:
            self.posted.pop(0)()

    def _confirm(self, tool, args, risk):
        return True

    def _write(self, text):
        self.written.append(text)

    def _hint_text(self):
        return "Ctrl+Alt+B"

    def turn_on(self):
        self.written.append("on")

    def turn_off(self):
        self.written.append("off")

    def lock_again(self):
        self.written.append("lock")


if __name__ == "__main__":
    unittest.main()
