"""Step 13.6 tests: bounded fix loop (temp repo, FakeCopilot, stop conditions, checkpoint/undo, tools)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import fixloop as FL
from core import registry
from core.config import cfg
from core.models import Action, Risk

KEYS = ("fix_loop_enabled", "fix_loop_max_iters", "fix_loop_max_seconds", "fix_loop_command_timeout",
        "fix_loop_test_command", "fixloop_state_file", "fixloop_journal_file", "allowed_paths",
        "backup_dir", "capability_override")

CALC_BAD = "def add(a, b):\n    return a - b\n"
CALC_STILL_BAD = "def add(a, b):\n    return a * b\n"
CALC_GOOD = "def add(a, b):\n    return a + b\n"
TEST_CALC = (
    "import unittest\n"
    "from calc import add\n\n"
    "class T(unittest.TestCase):\n"
    "    def test_add(self):\n"
    "        self.assertEqual(add(2, 3), 5)\n"
)


class Base(unittest.TestCase):
    def setUp(self):
        registry.discover()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.old = {k: cfg.get(k) for k in KEYS}
        cfg.set("fix_loop_enabled", True)
        cfg.set("fix_loop_max_iters", 5)
        cfg.set("fix_loop_max_seconds", 600)
        cfg.set("fix_loop_command_timeout", 60)
        cfg.set("fix_loop_test_command", "")
        cfg.set("fixloop_state_file", str(self.tmp / "fixloop_state.json"))
        cfg.set("fixloop_journal_file", str(self.tmp / "fixloop_journal.jsonl"))
        cfg.set("backup_dir", str(self.tmp / "bak"))
        cfg.set("allowed_paths", [str(self.tmp)])
        cfg.set("capability_override", "uia")
        self.proj = self.tmp / "proj"
        (self.proj / "tests").mkdir(parents=True)
        (self.proj / "calc.py").write_text(CALC_BAD, encoding="utf-8")
        (self.proj / "tests" / "test_calc.py").write_text(TEST_CALC, encoding="utf-8")

    def tearDown(self):
        for k, v in self.old.items():
            cfg.set(k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def journal_lines(self):
        p = Path(cfg.get("fixloop_journal_file"))
        if not p.is_file():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def run_tool(self, name, args=None, confirm=None):
        from core.executor import execute

        cb = (lambda *a: True) if confirm else None
        return execute(Action(name, args or {}), confirm=cb)

    def fix_steps(self, *steps, reply="theek kar diya"):
        return FL.FakeCopilot(self.proj, steps=list(steps), reply=reply)


class TestConfigStatus(Base):
    def test_disabled_by_default(self):
        cfg.set("fix_loop_enabled", False)
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "disabled")
        self.assertIn("fix_loop_enabled", res["error"])

    def test_status_default_off(self):
        cfg.set("fix_loop_enabled", False)
        st = FL.status()
        self.assertFalse(st["enabled"])
        self.assertTrue(st["layer_ok"])
        self.assertIn("OFF", FL.status_text())

    def test_status_text_never_run(self):
        self.assertIn("kabhi nahi chala", FL.status_text())

    def test_status_journal_tail_empty(self):
        self.assertEqual(FL.journal_tail(), [])

    def test_state_corrupt_safe(self):
        Path(cfg.get("fixloop_state_file")).write_text("{bad", encoding="utf-8")
        st = FL.load_state()
        self.assertFalse(st["active"])
        self.assertEqual(st["status"], "")


class TestPreconditions(Base):
    def test_layer_keyboard_refused(self):
        cfg.set("capability_override", "keyboard")
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "no_layer")
        self.assertIn("UIA ya OCR", res["error"])

    def test_layer_ocr_ok(self):
        cfg.set("capability_override", "ocr")
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        self.assertTrue(res["ok"], res)

    def test_missing_project(self):
        res = FL.run(self.tmp / "nope", adapter=self.fix_steps())
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "error")
        self.assertIn("Project nahi mila", res["error"])

    def test_project_outside_allowed_paths(self):
        other = self.tmp / "other"
        other.mkdir()
        cfg.set("allowed_paths", [str(other)])
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "blocked")
        self.assertIn("allowed_paths", res["error"])

    def test_no_test_command(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        (empty / "a.py").write_text("x = 1\n", encoding="utf-8")
        res = FL.run(empty, adapter=self.fix_steps())
        self.assertFalse(res["ok"])
        self.assertIn("Test command nahi mila", res["error"])

    def test_already_green(self):
        (self.proj / "calc.py").write_text(CALC_GOOD, encoding="utf-8")
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_BAD}))
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "already_green")
        self.assertEqual(res["iterations"], 0)
        self.assertFalse((Path(cfg.get("backup_dir")) / "fixloop").exists())

    def test_adapter_without_method(self):
        res = FL.run(self.proj, adapter=object())
        self.assertFalse(res["ok"])
        self.assertIn("send_prompt", res["error"])

    def test_resolve_project_by_relative(self):
        self.assertEqual(FL.resolve_project(""), None)
        self.assertEqual(FL.resolve_project(str(self.proj)), self.proj.resolve())

    def test_project_via_registry(self):
        fake = mock.Mock(path=str(self.proj))
        with mock.patch("core.projects.ProjectRegistry.get", return_value=fake):
            self.assertEqual(FL.resolve_project("tajir"), self.proj.resolve())


class TestRunFixed(Base):
    def test_fixed_first_iteration(self):
        ad = self.fix_steps({"calc.py": CALC_GOOD})
        res = FL.run(self.proj, adapter=ad)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["status"], "fixed")
        self.assertEqual(res["iterations"], 1)
        self.assertEqual(res["changed"], ["calc.py"])
        self.assertTrue(res["test_ok"])
        self.assertEqual((self.proj / "calc.py").read_text(encoding="utf-8"), CALC_GOOD)
        self.assertEqual(len(ad.prompts), 1)
        self.assertIn("proj", ad.prompts[0])
        self.assertIn("1/5", ad.prompts[0])
        self.assertIn("FAIL", ad.prompts[0].upper())

    def test_checkpoint_has_original(self):
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        cp = Path(res["checkpoint"])
        self.assertTrue(cp.is_dir())
        self.assertEqual((cp / "calc.py").read_text(encoding="utf-8"), CALC_BAD)
        self.assertTrue((cp / "tests" / "test_calc.py").is_file())

    def test_state_after_fixed(self):
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        st = FL.load_state()
        self.assertFalse(st["active"])
        self.assertEqual(st["status"], "fixed")
        self.assertEqual(st["run_id"], res["run_id"])
        self.assertEqual(st["changed"], ["calc.py"])
        self.assertTrue(st["finished_at"])
        self.assertEqual(FL.load_state()["stop_requested"], False)

    def test_journal_events(self):
        FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        ev = [r["event"] for r in self.journal_lines()]
        self.assertEqual(ev[0], "start")
        self.assertIn("iter", ev)
        self.assertEqual(ev[-1], "done")
        it = [r for r in self.journal_lines() if r["event"] == "iter"][0]
        self.assertEqual(it["iter"], 1)
        self.assertTrue(it["test_ok"])
        self.assertEqual(it["changed"], ["calc.py"])

    def test_fixed_second_iteration(self):
        ad = self.fix_steps({"calc.py": CALC_STILL_BAD}, {"calc.py": CALC_GOOD})
        res = FL.run(self.proj, adapter=ad)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["status"], "fixed")
        self.assertEqual(res["iterations"], 2)
        self.assertEqual(len(ad.prompts), 2)

    def test_new_file_created_by_copilot_counted(self):
        ad = self.fix_steps({"calc.py": CALC_GOOD, "helper.py": "X = 1\n"})
        res = FL.run(self.proj, adapter=ad)
        self.assertTrue(res["ok"])
        self.assertIn("helper.py", res["changed"])
        self.assertIn("calc.py", res["changed"])

    def test_prompt_redacts_test_output(self):
        tok = "sk-" + "ant-" + "api03-" + "W" * 40
        (self.proj / "tests" / "test_calc.py").write_text(
            TEST_CALC + f"\n# {tok}\nraise SystemExit(1)\n", encoding="utf-8")
        ad = self.fix_steps({"tests/test_calc.py": TEST_CALC, "calc.py": CALC_GOOD})
        res = FL.run(self.proj, adapter=ad)
        self.assertTrue(res["ok"], res)
        self.assertNotIn(tok, ad.prompts[0])

    def test_max_iters_capped(self):
        n = {"i": 0}

        def step(project):
            n["i"] += 1
            (project / "calc.py").write_text(CALC_STILL_BAD + f"\n# try {n['i']}\n", encoding="utf-8")

        ad = FL.FakeCopilot(self.proj, steps=[step] * 12)
        res = FL.run(self.proj, adapter=ad, max_iters=50)
        self.assertEqual(res["max_iters"], 10)
        self.assertEqual(res["status"], "max_iters")


class TestStopConditions(Base):
    def test_no_change_stops(self):
        ad = self.fix_steps({})
        res = FL.run(self.proj, adapter=ad)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "no_change")
        self.assertEqual(res["iterations"], 1)
        self.assertIn("koi file nahi badli", res["reason"])

    def test_max_iters_stops(self):
        def s1(p):
            (p / "calc.py").write_text(CALC_STILL_BAD + "\n# one\n", encoding="utf-8")

        def s2(p):
            (p / "calc.py").write_text(CALC_STILL_BAD + "\n# two\n", encoding="utf-8")

        ad = self.fix_steps(s1, s2)
        res = FL.run(self.proj, adapter=ad, max_iters=2)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "max_iters")
        self.assertEqual(res["iterations"], 2)
        self.assertEqual(len(ad.prompts), 2)

    def test_adapter_error(self):
        class Boom:
            def send_prompt(self, text):
                raise RuntimeError("copilot window gayab")

        res = FL.run(self.proj, adapter=Boom())
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "adapter_error")
        self.assertIn("copilot window gayab", res["reason"])

    def test_stop_requested_during_run(self):
        def step(project):
            (project / "calc.py").write_text(CALC_STILL_BAD, encoding="utf-8")
            FL.request_stop()

        ad = self.fix_steps(step, {"calc.py": CALC_GOOD})
        res = FL.run(self.proj, adapter=ad)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "stopped")
        self.assertEqual(res["iterations"], 1)
        self.assertEqual(len(ad.prompts), 1)

    def test_request_stop_idle(self):
        st = FL.request_stop()
        self.assertFalse(st["active"])
        self.assertTrue(FL.stop_requested())

    def test_time_limit(self):
        ticks = iter([1000.0, 1000.0, 5000.0, 5000.0, 5000.0, 5000.0])

        def clock():
            return next(ticks, 5000.0)

        ad = self.fix_steps({"calc.py": CALC_GOOD})
        res = FL.run(self.proj, adapter=ad, max_seconds=10, now_fn=clock)
        self.assertEqual(res["status"], "timeout")
        self.assertIn("Time limit", res["reason"])
        self.assertEqual(len(ad.prompts), 0)

    def test_no_change_journal_note(self):
        FL.run(self.proj, adapter=self.fix_steps({}))
        it = [r for r in self.journal_lines() if r["event"] == "iter"][0]
        self.assertEqual(it["changed"], [])
        self.assertIn("no change", it["reason"])

    def test_journal_redacts_reply(self):
        tok = "ghp_" + "F" * 36
        FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}, reply=f"token {tok} fix"))
        raw = Path(cfg.get("fixloop_journal_file")).read_text(encoding="utf-8")
        self.assertNotIn(tok, raw)


class TestCheckpointUndo(Base):
    def test_undo_restores_original_and_removes_new(self):
        ad = self.fix_steps({"calc.py": CALC_GOOD, "newfile.py": "Y = 2\n"})
        res = FL.run(self.proj, adapter=ad)
        self.assertTrue(res["ok"])
        self.assertTrue((self.proj / "newfile.py").is_file())
        u = FL.undo()
        self.assertTrue(u["ok"], u)
        self.assertEqual((self.proj / "calc.py").read_text(encoding="utf-8"), CALC_BAD)
        self.assertFalse((self.proj / "newfile.py").exists())
        self.assertGreaterEqual(u["restored"], 2)
        self.assertGreaterEqual(u["removed"], 1)
        self.assertEqual(FL.load_state()["status"], "undone")
        self.assertIn("undo", [r["event"] for r in self.journal_lines()])

    def test_undo_without_checkpoint(self):
        u = FL.undo()
        self.assertFalse(u["ok"])
        self.assertIn("checkpoint", u["error"].lower())

    def test_undo_missing_checkpoint_dir(self):
        FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        shutil.rmtree(FL.load_state()["checkpoint"])
        u = FL.undo()
        self.assertFalse(u["ok"])

    def test_undo_explicit_project_missing(self):
        res = FL.run(self.proj, adapter=self.fix_steps({"calc.py": CALC_GOOD}))
        shutil.rmtree(self.proj)
        u = FL.undo(project=str(self.proj), checkpoint=res["checkpoint"])
        self.assertFalse(u["ok"])

    def test_checkpoint_unique_dirs(self):
        a = FL.make_checkpoint(self.proj)
        b = FL.make_checkpoint(self.proj)
        self.assertNotEqual(a, b)
        self.assertTrue(a.is_dir() and b.is_dir())

    def test_checkpoint_ignores_vcs_and_deps(self):
        (self.proj / ".git").mkdir()
        (self.proj / ".git" / "config").write_text("git", encoding="utf-8")
        (self.proj / "node_modules").mkdir()
        (self.proj / "node_modules" / "x.js").write_text("dep", encoding="utf-8")
        (self.proj / "__pycache__").mkdir()
        (self.proj / "__pycache__" / "x.pyc").write_bytes(b"\x00")
        cp = FL.make_checkpoint(self.proj)
        self.assertFalse((cp / ".git").exists())
        self.assertFalse((cp / "node_modules").exists())
        self.assertFalse((cp / "__pycache__").exists())

    def test_checkpoint_skips_huge_file(self):
        (self.proj / "huge.bin").write_bytes(b"x" * (FL.MAX_COPY_BYTES + 10))
        cp = FL.make_checkpoint(self.proj)
        self.assertFalse((cp / "huge.bin").exists())

    def test_snapshot_detects_changes(self):
        s1 = FL.snapshot(self.proj)
        self.assertIn("calc.py", s1)
        (self.proj / "calc.py").write_text(CALC_GOOD, encoding="utf-8")
        (self.proj / "extra.txt").write_text("x", encoding="utf-8")
        s2 = FL.snapshot(self.proj)
        self.assertNotEqual(s1["calc.py"], s2["calc.py"])
        self.assertIn("extra.txt", s2)
        self.assertNotIn("extra.txt", s1)


class TestRunnerHelpers(Base):
    def test_split_command_windows_quotes(self):
        cmd = f'"{sys.executable}" -m unittest discover -s tests -q'
        toks = FL.split_command(cmd)
        self.assertEqual(toks[0], sys.executable)
        self.assertEqual(toks[1], "-m")
        self.assertEqual(FL.split_command(["a", "b"]), ["a", "b"])
        self.assertEqual(FL.split_command("   "), [])

    def test_default_command_unittest(self):
        cmd = FL.default_command(self.proj)
        self.assertIsInstance(cmd, list)
        self.assertEqual(cmd[1:4], ["-m", "unittest", "discover"])

    def test_default_command_pytest_ini(self):
        p2 = self.tmp / "p2"
        p2.mkdir()
        (p2 / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        cmd = FL.default_command(p2)
        self.assertIn("pytest", cmd)

    def test_default_command_pytest_file(self):
        p3 = self.tmp / "p3"
        p3.mkdir()
        (p3 / "test_x.py").write_text("x = 1\n", encoding="utf-8")
        self.assertIn("pytest", FL.default_command(p3))

    def test_default_command_config_override(self):
        cfg.set("fix_loop_test_command", "echo hi")
        self.assertEqual(FL.default_command(self.proj), "echo hi")

    def test_run_tests_ok(self):
        r = FL.run_tests(self.proj, FL.default_command(self.proj), timeout=30)
        self.assertFalse(r["ok"])
        self.assertIn("FAIL", r["output"].upper())

    def test_run_tests_bad_command(self):
        r = FL.run_tests(self.proj, [str(self.tmp / "nope.exe")], timeout=5)
        self.assertFalse(r["ok"])
        self.assertIn("test command fail", r["output"])

    def test_run_tests_timeout(self):
        r = FL.run_tests(self.proj, [sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.3)
        self.assertFalse(r["ok"])
        self.assertIn("timeout", r["output"])

    def test_build_prompt(self):
        p = FL.build_prompt(self.proj, "FAILED test_x", 2, 5)
        self.assertIn("'proj'", p)
        self.assertIn("2/5", p)
        self.assertIn("FAILED test_x", p)
        self.assertIn("secrets", p)

    def test_build_prompt_redacts(self):
        tok = "ghp_" + "G" * 36
        p = FL.build_prompt(self.proj, f"error {tok}", 1, 3)
        self.assertNotIn(tok, p)

    def test_fake_copilot_records_and_applies(self):
        ad = FL.FakeCopilot(self.proj, steps=[{"a.txt": "hello"}], reply="done")
        out = ad.send_prompt("prompt1")
        self.assertEqual(out, "done")
        self.assertEqual((self.proj / "a.txt").read_text(encoding="utf-8"), "hello")
        self.assertEqual(ad.prompts, ["prompt1"])
        self.assertEqual(ad.send_prompt("prompt2"), "done")


class TestCopilotAdapter(Base):
    def test_send_prompt_flow(self):
        calls = []

        def focus():
            calls.append("focus")
            return True, ""

        def typ(text):
            calls.append(("type", text))
            return True, ""

        def submit():
            calls.append("submit")
            return True, ""

        reads = iter(["jawab aa gaya", "jawab aa gaya"])

        def read():
            calls.append("read")
            return next(reads, "jawab aa gaya"), ""

        ad = FL.CopilotAdapter(focus_fn=focus, type_fn=typ, submit_fn=submit, read_fn=read,
                               sleep_fn=lambda s: calls.append(("sleep", s)), wait=1.0, max_wait=30.0)
        out = ad.send_prompt("hello copilot")
        self.assertEqual(out, "jawab aa gaya")
        self.assertEqual(calls[0], "focus")
        self.assertEqual(calls[1], ("type", "hello copilot"))
        self.assertEqual(calls[2], "submit")
        self.assertIn(("sleep", 1.0), calls)
        self.assertEqual(calls.count("read"), 2)

    def test_focus_failure(self):
        ad = FL.CopilotAdapter(focus_fn=lambda: (False, "window nahi"), type_fn=lambda t: (True, ""),
                               submit_fn=lambda: (True, ""), read_fn=lambda: ("x", ""),
                               sleep_fn=lambda s: None)
        with self.assertRaises(RuntimeError) as cm:
            ad.send_prompt("hi")
        self.assertIn("focus fail", str(cm.exception))

    def test_type_failure(self):
        ad = FL.CopilotAdapter(focus_fn=lambda: (True, ""), type_fn=lambda t: (False, "sensitive window"),
                               submit_fn=lambda: (True, ""), read_fn=lambda: ("x", ""),
                               sleep_fn=lambda s: None)
        with self.assertRaises(RuntimeError) as cm:
            ad.send_prompt("hi")
        self.assertIn("type fail", str(cm.exception))

    def test_submit_failure(self):
        ad = FL.CopilotAdapter(focus_fn=lambda: (True, ""), type_fn=lambda t: (True, ""),
                               submit_fn=lambda: (False, "enter fail"), read_fn=lambda: ("x", ""),
                               sleep_fn=lambda s: None)
        with self.assertRaises(RuntimeError) as cm:
            ad.send_prompt("hi")
        self.assertIn("submit fail", str(cm.exception))

    def test_read_error(self):
        ad = FL.CopilotAdapter(focus_fn=lambda: (True, ""), type_fn=lambda t: (True, ""),
                               submit_fn=lambda: (True, ""), read_fn=lambda: ("", "screen nahi"),
                               sleep_fn=lambda s: None)
        with self.assertRaises(RuntimeError) as cm:
            ad.send_prompt("hi")
        self.assertIn("read fail", str(cm.exception))

    def test_read_timeout_returns_last(self):
        reads = iter(["part1", "part1 changed"])

        def read():
            return next(reads, "last text"), ""

        ad = FL.CopilotAdapter(focus_fn=lambda: (True, ""), type_fn=lambda t: (True, ""),
                               submit_fn=lambda: (True, ""), read_fn=read, sleep_fn=lambda s: None,
                               wait=0.0, max_wait=0.0)
        self.assertEqual(ad.send_prompt("hi"), "part1")


class TestTools(Base):
    def test_fix_loop_disabled_tool(self):
        cfg.set("fix_loop_enabled", False)
        res = self.run_tool("fix_loop", {"project": str(self.proj)}, confirm=True)
        self.assertFalse(res.ok)
        self.assertIn("fix_loop_enabled", res.error)

    def test_fix_loop_risk_dangerous(self):
        cls = registry.get("fix_loop")
        self.assertEqual(cls.risk_level, Risk.DANGEROUS)

    def test_fix_loop_needs_confirm(self):
        res = self.run_tool("fix_loop", {"project": str(self.proj)})
        self.assertFalse(res.ok)

    def test_fix_loop_tool_success(self):
        fake = FL.FakeCopilot(self.proj, steps=[{"calc.py": CALC_GOOD}])
        with mock.patch.object(FL, "CopilotAdapter", return_value=fake):
            res = self.run_tool("fix_loop", {"project": str(self.proj)}, confirm=True)
        self.assertTrue(res.ok, res.error)
        self.assertIn("fixed", res.output)
        self.assertIn("Iterations: 1/", res.output)
        self.assertIn("fix loop undo", res.output)

    def test_fix_loop_tool_failure(self):
        fake = FL.FakeCopilot(self.proj, steps=[{}])
        with mock.patch.object(FL, "CopilotAdapter", return_value=fake):
            res = self.run_tool("fix_loop", {"project": str(self.proj)}, confirm=True)
        self.assertFalse(res.ok)
        self.assertIn("koi file nahi badli", res.error)

    def test_status_stop_undo_tools(self):
        fake = FL.FakeCopilot(self.proj, steps=[{"calc.py": CALC_GOOD}])
        with mock.patch.object(FL, "CopilotAdapter", return_value=fake):
            self.run_tool("fix_loop", {"project": str(self.proj)}, confirm=True)
        st = self.run_tool("fix_loop_status")
        self.assertTrue(st.ok)
        self.assertIn("fixed", st.output)
        self.assertIn("Checkpoint", st.output)
        stop = self.run_tool("fix_loop_stop")
        self.assertTrue(stop.ok)
        self.assertIn("stop", stop.output.lower())
        undo = self.run_tool("fix_loop_undo", {}, confirm=True)
        self.assertTrue(undo.ok, undo.error)
        self.assertIn("Undo ho gaya", undo.output)
        self.assertEqual((self.proj / "calc.py").read_text(encoding="utf-8"), CALC_BAD)

    def test_undo_tool_failure(self):
        res = self.run_tool("fix_loop_undo", {}, confirm=True)
        self.assertFalse(res.ok)
        self.assertIn("checkpoint", res.error.lower())

    def test_tool_count_has_fixloop(self):
        names = {t.name for t in registry.all_tools()}
        self.assertTrue({"fix_loop", "fix_loop_status", "fix_loop_stop", "fix_loop_undo"} <= names)


class TestRuleBrainFixLoop(unittest.TestCase):
    def setUp(self):
        registry.discover()
        from brain.rule_brain import RuleBrain

        self.b = RuleBrain()

    def test_phrases(self):
        cases = {
            "tajir ke tests theek karo": ("fix_loop", {"project": "tajir"}),
            "myapp ke tests theek karo": ("fix_loop", {"project": "myapp"}),
            "fix loop chalao E:/proj": ("fix_loop", {"project": "E:/proj"}),
            "fix loop rok do": ("fix_loop_stop", {}),
            "fix loop stop karo": ("fix_loop_stop", {}),
            "fix loop undo": ("fix_loop_undo", {}),
            "fix loop wapas karo": ("fix_loop_undo", {}),
            "fix loop ka haal": ("fix_loop_status", {}),
            "fix loop status": ("fix_loop_status", {}),
        }
        for text, (tool, args) in cases.items():
            a = self.b.decide(text)
            self.assertIsNotNone(a, text)
            self.assertEqual(a.tool, tool, text)
            self.assertEqual(a.args, args, text)


class TestCliConfirm(unittest.TestCase):
    def setUp(self):
        from ui import cli

        self.cli = cli
        self.tool = mock.Mock(name="fix_loop")
        self.tool.name = "fix_loop"

    def ask(self, effect):
        cm = (mock.patch("builtins.input", side_effect=effect) if isinstance(effect, BaseException)
              else mock.patch("builtins.input", return_value=effect))
        with cm:
            return self.cli.ask_confirm(self.tool, {}, Risk.DANGEROUS)

    def test_yes(self):
        self.assertTrue(self.ask("y"))
        self.assertTrue(self.ask("HAAN"))

    def test_no(self):
        self.assertFalse(self.ask("n"))
        self.assertFalse(self.ask(""))

    def test_eof_is_deny(self):
        self.assertFalse(self.ask(EOFError()))

    def test_keyboard_interrupt_is_deny(self):
        self.assertFalse(self.ask(KeyboardInterrupt()))
