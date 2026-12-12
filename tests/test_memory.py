import shutil
import tempfile
import unittest
from pathlib import Path

from brain.rule_brain import RuleBrain
from core import registry
from core.config import cfg
from core.executor import execute
from core.memory import Memory
from core.models import Action


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        cfg.set("allowed_paths", [str(self.ws)])
        cfg.set("projects_file", str(self.tmp / "projects.json"))
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        cfg.set("memory_enabled", True)
        registry.discover()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_tool(self, tool, confirm=None, dry=False, **args):
        return execute(Action(tool, args), confirm=confirm, dry_run=dry)

    def mem(self):
        return Memory(self.tmp / "buddy.db")


class TestFacts(Base):
    def test_remember_recall_forget(self):
        m = self.mem()
        key, created = m.remember("tajir-port", "3000", "project")
        self.assertEqual(key, "tajir-port")
        self.assertTrue(created)

        rows = m.recall("tajir")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["value"], "3000")
        self.assertEqual(rows[0]["tag"], "project")

        self.assertTrue(m.forget("tajir-port"))
        self.assertEqual(m.recall(), [])
        self.assertFalse(m.forget("tajir-port"))

    def test_update_keeps_created(self):
        m = self.mem()
        m.remember("k", "1")
        first = m.recall("k")[0]["created"]
        key, created = m.remember("k", "2")
        self.assertFalse(created)
        row = m.recall("k")[0]
        self.assertEqual(row["value"], "2")
        self.assertEqual(row["created"], first)

    def test_recall_empty_query_returns_all(self):
        m = self.mem()
        m.remember("a", "1")
        m.remember("b", "2")
        self.assertEqual(len(m.recall()), 2)

    def test_persists_across_handles(self):
        self.mem().remember("x", "y")
        self.assertEqual(self.mem().recall("x")[0]["value"], "y")

    def test_empty_value_rejected(self):
        with self.assertRaises(ValueError):
            self.mem().remember("k", "   ")


class TestHistory(Base):
    def test_log_and_recent(self):
        m = self.mem()
        m.log_turn("buddy echo salam", "kb")
        m.log_action("echo", {"text": "salam"}, True, "salam", 5)
        rows = m.recent(10)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["tool"], "echo")  # naya pehle

    def test_search_history(self):
        m = self.mem()
        m.log_action("write_file", {"path": "a.txt"}, True, "likh di")
        self.assertEqual(len(m.search_history("a.txt")), 1)
        self.assertEqual(len(m.search_history("zzz")), 0)

    def test_stats(self):
        m = self.mem()
        m.remember("a", "1")
        m.log_action("echo", {}, True)
        s = m.stats()
        self.assertEqual((s["facts"], s["history"]), (1, 1))
        self.assertIsNotNone(s["since"])

    def test_recap_lines(self):
        m = self.mem()
        m.log_action("echo", {}, True)
        m.log_action("read_file", {}, False)
        lines = m.recap(2)
        self.assertEqual(len(lines), 2)
        self.assertIn("echo", lines[0])
        self.assertIn("err", lines[1])


class TestExecutorLogging(Base):
    def test_action_lands_in_history(self):
        self.run_tool("echo", text="salam")
        rows = self.mem().recent(5, only_actions=True)
        self.assertEqual(rows[0]["tool"], "echo")
        self.assertEqual(rows[0]["ok"], 1)

    def test_failure_lands_in_history(self):
        self.run_tool("read_file", path="nahi.txt")
        self.assertEqual(self.mem().recent(5, only_actions=True)[0]["ok"], 0)

    def test_blocked_lands_in_history(self):
        self.run_tool("run_command", confirm=lambda *a: True, command="rm -rf /")
        row = self.mem().recent(5, only_actions=True)[0]
        self.assertEqual(row["tool"], "run_command")
        self.assertEqual(row["ok"], 0)
        self.assertIn("blocked", row["text"])


class TestMemoryTools(Base):
    def test_remember_and_recall_tools(self):
        r = self.run_tool("remember", key="tajir-port", value="3000")
        self.assertTrue(r.ok, r.error)
        self.assertIn("Yaad rakh liya", r.output)

        r = self.run_tool("remember", key="tajir-port", value="4000")
        self.assertIn("Update", r.output)

        r = self.run_tool("recall", query="tajir")
        self.assertTrue(r.ok)
        self.assertIn("4000", r.output)

    def test_forget_tool(self):
        self.run_tool("remember", key="k", value="v")
        self.assertTrue(self.run_tool("forget", key="k").ok)
        self.assertFalse(self.run_tool("forget", key="k").ok)

    def test_history_tool(self):
        self.run_tool("echo", text="x")
        r = self.run_tool("history", limit=5)
        self.assertTrue(r.ok, r.error)
        self.assertIn("echo", r.output)

    def test_memory_stats_tool(self):
        self.run_tool("remember", key="k", value="v")
        r = self.run_tool("memory_stats")
        self.assertTrue(r.ok, r.error)
        self.assertIn("Yaadein", r.output)

    def test_memory_off_is_graceful(self):
        cfg.set("memory_enabled", False)
        r = self.run_tool("recall")
        self.assertFalse(r.ok)
        self.assertIn("Memory off", r.error)
        # tools phir bhi chalne chahiyen
        self.assertTrue(self.run_tool("echo", text="x").ok)


class TestMemoryPhrases(Base):
    def test_phrases(self):
        b = RuleBrain()
        self.assertEqual(b.decide("yaad rakho tajir-port = 3000").args,
                         {"key": "tajir-port", "value": "3000"})
        self.assertEqual(b.decide("remember project=MyBuddy").args,
                         {"key": "project", "value": "MyBuddy"})
        a = b.decide("yaad rakho mera naam Ali hai")
        self.assertEqual(a.tool, "remember")
        self.assertEqual(a.args["value"], "mera naam Ali hai")
        self.assertEqual(b.decide("yaad hai tajir").args, {"query": "tajir"})
        self.assertEqual(b.decide("kya yaad hai").tool, "recall")
        self.assertEqual(b.decide("bhool jao tajir-port").args, {"key": "tajir-port"})
        self.assertEqual(b.decide("history").tool, "history")
        self.assertEqual(b.decide("kya kiya tha").tool, "history")
        self.assertEqual(b.decide("memory").tool, "memory_stats")

    def test_end_to_end(self):
        from ui.cli import run_once

        run_once("yaad rakho tajir-port = 3000", confirm=lambda *a: True)
        out = run_once("yaad hai tajir", confirm=lambda *a: True)
        self.assertTrue(out.ok)
        self.assertIn("3000", out.output)


if __name__ == "__main__":
    unittest.main()
