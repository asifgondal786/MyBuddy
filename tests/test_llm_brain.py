import shutil
import tempfile
import unittest
from pathlib import Path

from brain import make_brain
from brain.llm_brain import HybridBrain, LLMBrain, OllamaTransport, tool_catalog
from brain.rule_brain import RuleBrain
from core import registry
from core.config import cfg


class FakeTransport:
    """Ollama ki jagah: jo bolo wahi wapas."""

    def __init__(self, reply="", error=None):
        self.reply = reply
        self.error = error
        self.calls = []

    def chat(self, messages):
        self.calls.append(messages)
        if self.error:
            raise self.error
        return self.reply


class FakeMemory:
    def recall(self, query="", limit=20):
        return [{"key": "tajir-port", "value": "3000"}]

    def recent(self, limit=10, only_actions=False):
        return [{"tool": "project_start", "ok": 1}]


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
        registry.discover()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def brain(self, reply, memory=None):
        return LLMBrain(transport=FakeTransport(reply), memory_fn=memory or (lambda: None))


class TestParse(Base):
    def test_tool_json(self):
        b = self.brain("")
        a = b.parse('{"tool": "project_start", "args": {"name": "tajir"}}', "tajir chalao")
        self.assertEqual((a.tool, a.args), ("project_start", {"name": "tajir"}))

    def test_fenced_json(self):
        b = self.brain("")
        a = b.parse('```json\n{"tool": "echo", "args": {"text": "hi"}}\n```')
        self.assertEqual(a.tool, "echo")

    def test_say(self):
        b = self.brain("")
        a = b.parse('{"say": "Main Buddy hoon."}')
        self.assertEqual((a.tool, a.args), ("say", {"text": "Main Buddy hoon."}))

    def test_junk(self):
        b = self.brain("")
        for raw in ("", "bakwas", "[]", '{"tool": "nope"}', '{"tool": "say", "args": {}}', "{oops"):
            self.assertIsNone(b.parse(raw), raw)

    def test_invented_path_dropped(self):
        b = self.brain("")
        a = b.parse('{"tool": "list_dir", "args": {"path": "E:\\\\home\\\\user\\\\Workspace"}}',
                    "workspace mein kya hai")
        self.assertNotIn("path", a.args)

    def test_real_path_kept(self):
        b = self.brain("")
        a = b.parse('{"tool": "list_dir", "args": {"path": "%s"}}' % str(self.ws).replace("\\", "\\\\"),
                    "ye folder dikhao")
        self.assertIn("path", a.args)

    def test_path_from_user_text_kept(self):
        b = self.brain("")
        a = b.parse('{"tool": "list_dir", "args": {"path": "E:\\\\Tajir"}}', "E:\\Tajir dikhao")
        self.assertEqual(a.args["path"], "E:\\Tajir")


class TestPrompt(Base):
    def test_catalog_lists_tools_without_say(self):
        cat = tool_catalog()
        self.assertIn("project_start", cat)
        self.assertIn("remember", cat)
        self.assertNotIn("- say(", cat)
        self.assertLess(len(cat), 3600)  # chhote models ka context chhota hota hai (114 tools, ~830 tokens)

    def test_memory_context_in_prompt(self):
        b = self.brain("", memory=lambda: FakeMemory())
        prompt = b.build_messages("kuch bhi")[0]["content"]
        self.assertIn("tajir-port = 3000", prompt)
        self.assertIn("project_start", prompt)
        self.assertIn("Yaadein", prompt)

    def test_prompt_without_memory(self):
        b = self.brain("", memory=lambda: None)
        prompt = b.build_messages("kuch bhi")[0]["content"]
        self.assertNotIn("Yaadein", prompt)


class TestDecide(Base):
    def test_decide_uses_reply(self):
        b = self.brain('{"tool": "echo", "args": {"text": "hi"}}')
        self.assertEqual(b.decide("kuch ajeeb").tool, "echo")

    def test_transport_failure_returns_none(self):
        b = self.brain("", )
        b.transport = FakeTransport(error=OSError("connection refused"))
        self.assertIsNone(b.decide("kuch"))
        self.assertIn("OSError", b.last_error)

    def test_empty_text(self):
        b = self.brain('{"say": "x"}')
        self.assertIsNone(b.decide("   "))
        self.assertEqual(b.transport.calls, [])


class TestHybrid(Base):
    def test_rule_hit_skips_llm(self):
        llm = LLMBrain(transport=FakeTransport('{"say": "llm"}'), memory_fn=lambda: None)
        h = HybridBrain(rule=RuleBrain(), llm=llm)
        self.assertEqual(h.decide("projects dikhao").tool, "project_list")
        self.assertEqual(llm.transport.calls, [])

    def test_rule_miss_falls_to_llm(self):
        llm = LLMBrain(transport=FakeTransport('{"tool": "echo", "args": {"text": "ok"}}'),
                       memory_fn=lambda: None)
        h = HybridBrain(rule=RuleBrain(), llm=llm)
        self.assertEqual(h.decide("kuch ajeeb sa jumla").tool, "echo")
        self.assertEqual(len(llm.transport.calls), 1)

    def test_both_miss(self):
        llm = LLMBrain(transport=FakeTransport("bakwas"), memory_fn=lambda: None)
        self.assertIsNone(HybridBrain(rule=RuleBrain(), llm=llm).decide("kuch ajeeb sa jumla"))


class TestFactory(Base):
    def test_kinds(self):
        cfg.set("brain", "hybrid")
        self.assertIsInstance(make_brain(), HybridBrain)
        cfg.set("brain", "llm")
        self.assertIsInstance(make_brain(), LLMBrain)
        cfg.set("brain", "rule")
        self.assertIsInstance(make_brain(), RuleBrain)

    def test_unknown_falls_back_to_rule(self):
        cfg.set("brain", "bakwas")
        self.assertIsInstance(make_brain(), RuleBrain)


class TestTransportConfig(Base):
    def test_from_config(self):
        cfg.set("llm", {"host": "http://127.0.0.1:11434/", "model": "smollm3", "timeout": 5, "num_ctx": 2048})
        t = OllamaTransport.from_config()
        self.assertEqual(t.host, "http://127.0.0.1:11434")
        self.assertEqual(t.model, "smollm3")
        self.assertEqual(t.num_ctx, 2048)


if __name__ == "__main__":
    unittest.main()
