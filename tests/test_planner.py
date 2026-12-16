import shutil
import tempfile
import unittest
from pathlib import Path

from brain.llm_brain import HybridBrain, LLMBrain
from brain.rule_brain import RuleBrain
from core import registry
from core.config import cfg
from core.models import Action
from core.planner import run_plan
from core.projects import ProjectRegistry


class FakeTransport:
    def __init__(self, reply=""):
        self.reply = reply
        self.calls = []

    def chat(self, messages):
        self.calls.append(messages)
        return self.reply


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        (self.ws / "notes.md").write_text("salam", encoding="utf-8")
        cfg.set("allowed_paths", [str(self.ws)])
        cfg.set("projects_file", str(self.tmp / "projects.json"))
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        cfg.set("confirm_medium", False)
        registry.discover()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestRunPlan(Base):
    def test_all_steps_run(self):
        pr = run_plan([Action("echo", {"text": "a"}), Action("echo", {"text": "b"})])
        self.assertTrue(pr.ok)
        self.assertEqual([s.result.output for s in pr.steps], ["a", "b"])
        self.assertFalse(pr.stopped)

    def test_stops_on_failure(self):
        pr = run_plan([Action("read_file", {"path": "nahi.txt"}), Action("echo", {"text": "b"})])
        self.assertFalse(pr.ok)
        self.assertTrue(pr.stopped)
        self.assertEqual(len(pr.steps), 1)  # doosra step chala hi nahi

    def test_continue_on_failure(self):
        pr = run_plan([Action("read_file", {"path": "nahi.txt"}), Action("echo", {"text": "b"})],
                      stop_on_error=False)
        self.assertFalse(pr.ok)
        self.assertFalse(pr.stopped)
        self.assertEqual(len(pr.steps), 2)
        self.assertEqual(pr.steps[1].result.output, "b")

    def test_dry_run_touches_nothing(self):
        pr = run_plan([Action("write_file", {"path": "x.txt", "content": "hi"})], dry_run=True)
        self.assertTrue(pr.ok)
        self.assertFalse((self.ws / "x.txt").exists())

    def test_confirm_called_per_step(self):
        seen = []

        def confirm(tool, args, risk):
            seen.append(tool.name)
            return True

        (self.ws / "a.txt").write_text("x", encoding="utf-8")
        (self.ws / "b.txt").write_text("y", encoding="utf-8")
        pr = run_plan([Action("delete_file", {"path": "a.txt"}),
                       Action("delete_file", {"path": "b.txt"})], confirm=confirm)
        self.assertTrue(pr.ok, pr.as_result().error)
        self.assertEqual(seen, ["delete_file", "delete_file"])

    def test_format_numbering(self):
        pr = run_plan([Action("echo", {"text": "a"}), Action("echo", {"text": "b"})])
        out = pr.as_result().output
        self.assertIn("[1/2] echo", out)
        self.assertIn("[2/2] echo", out)

    def test_format_single_step_has_no_number(self):
        pr = run_plan([Action("echo", {"text": "a"})])
        self.assertEqual(pr.as_result().output, "a")

    def test_failure_message_names_step(self):
        pr = run_plan([Action("echo", {"text": "a"}), Action("read_file", {"path": "nahi.txt"}),
                       Action("echo", {"text": "c"})])
        res = pr.as_result()
        self.assertIn("step 2 (read_file)", res.error)
        self.assertIn("baqi 1 step", res.output)


class TestRuleBrainPlan(Base):
    def setUp(self):
        super().setUp()
        ProjectRegistry().add("demo", str(self.ws))
        self.brain = RuleBrain()

    def test_split_on_aur(self):
        actions = self.brain.plan("git status aur git diff")
        self.assertEqual([a.tool for a in actions], ["git_status", "git_diff"])

    def test_split_on_phir_and_semicolon(self):
        self.assertEqual([a.tool for a in self.brain.plan("projects dikhao phir history")],
                         ["project_list", "history"])
        self.assertEqual([a.tool for a in self.brain.plan("memory; history")],
                         ["memory_stats", "history"])

    def test_split_on_then(self):
        self.assertEqual([a.tool for a in self.brain.plan("projects dikhao then memory")],
                         ["project_list", "memory_stats"])

    def test_project_start_then_browser(self):
        actions = self.brain.plan("demo chalao aur browser mein localhost:3000 kholo")
        self.assertEqual([a.tool for a in actions], ["project_start", "browser_open"])
        self.assertEqual(actions[1].args, {"url": "localhost:3000"})

    def test_single_part_still_one_action(self):
        self.assertEqual([a.tool for a in self.brain.plan("projects dikhao")], ["project_list"])

    def test_unknown_returns_empty(self):
        self.assertEqual(self.brain.plan("kuch bhi bakwas"), [])

    def test_partial_understanding_falls_back_to_whole_line(self):
        # "echo a and b": "and" split karega, magar "b" samajh nahi aye
        # -> poora jumla seedha tool syntax ki tarah chalta hai
        actions = self.brain.plan("echo a and b")
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].args, {"text": "a and b"})


class TestLLMPlan(Base):
    def brain(self, reply):
        return LLMBrain(transport=FakeTransport(reply), memory_fn=lambda: None)

    def test_plan_json(self):
        b = self.brain('{"plan": [{"tool": "echo", "args": {"text": "a"}},'
                       ' {"tool": "history", "args": {}}]}')
        self.assertEqual([a.tool for a in b.plan("kuch")], ["echo", "history"])

    def test_single_tool_json_becomes_one_step(self):
        b = self.brain('{"tool": "echo", "args": {"text": "a"}}')
        self.assertEqual([a.tool for a in b.plan("kuch")], ["echo"])

    def test_bad_step_drops_whole_plan(self):
        b = self.brain('{"plan": [{"tool": "echo", "args": {"text": "a"}}, {"tool": "nope"}]}')
        self.assertEqual(b.plan("kuch"), [])

    def test_decide_is_first_step(self):
        b = self.brain('{"plan": [{"tool": "echo", "args": {"text": "a"}}, {"tool": "history"}]}')
        self.assertEqual(b.decide("kuch").tool, "echo")


class TestHybridPlan(Base):
    def test_multi_step_does_not_call_llm(self):
        llm = LLMBrain(transport=FakeTransport('{"say": "llm"}'), memory_fn=lambda: None)
        h = HybridBrain(rule=RuleBrain(), llm=llm)
        self.assertEqual([a.tool for a in h.plan("git status aur git diff")],
                         ["git_status", "git_diff"])
        self.assertEqual(llm.transport.calls, [])

    def test_falls_to_llm_plan(self):
        llm = LLMBrain(transport=FakeTransport('{"plan": [{"tool": "echo", "args": {"text": "x"}}]}'),
                       memory_fn=lambda: None)
        h = HybridBrain(rule=RuleBrain(), llm=llm)
        self.assertEqual([a.tool for a in h.plan("kuch ajeeb sa jumla")], ["echo"])
        self.assertEqual(len(llm.transport.calls), 1)


class TestRunOnce(Base):
    def test_multi_step_through_cli(self):
        from ui.cli import run_once

        res = run_once("projects dikhao aur memory", confirm=lambda *a: True)
        self.assertTrue(res.ok, res.error)
        self.assertIn("[1/2] project_list", res.output)
        self.assertIn("[2/2] memory_stats", res.output)
        self.assertEqual(res.data["steps"], 2)

    def test_single_command_output_unchanged(self):
        from ui.cli import run_once

        res = run_once("echo salam", confirm=lambda *a: True)
        self.assertTrue(res.ok)
        self.assertEqual(res.output, "salam")

    def test_unknown_still_errors(self):
        from ui.cli import run_once

        res = run_once("bakwas bakwas bakwas", confirm=lambda *a: True)
        self.assertFalse(res.ok)
        self.assertIn("Samajh nahi aya", res.error)


if __name__ == "__main__":
    unittest.main()
