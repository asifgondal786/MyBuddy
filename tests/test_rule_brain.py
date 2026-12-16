import shutil
import tempfile
import unittest
from pathlib import Path

from brain import make_brain
from brain.direct_brain import DirectBrain
from brain.rule_brain import RuleBrain
from core import registry
from core.config import cfg
from core.projects import ProjectRegistry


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
        cfg.set("apps_file", str(self.tmp / "apps.json"))
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        cfg.set("brain", "rule")
        registry.discover()
        self.brain = RuleBrain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def decide(self, text):
        return self.brain.decide(text)


class TestRuleBrain(Base):
    def test_project_phrases(self):
        for text in ("projects dikhao", "list projects", "projects", "saare projects batao"):
            self.assertEqual(self.decide(text).tool, "project_list", text)
        self.assertEqual(self.decide("scan karo").tool, "project_scan")
        self.assertEqual(self.decide("health").tool, "project_health")

    def test_project_commands_use_registry(self):
        ProjectRegistry().add("demo", str(self.ws))
        self.assertEqual(self.decide("demo chalao").args, {"name": "demo"})
        self.assertEqual(self.decide("demo chalao").tool, "project_start")
        self.assertEqual(self.decide("demo band karo").tool, "project_stop")
        self.assertEqual(self.decide("demo kholo").tool, "project_open")

    def test_open_dispatch(self):
        self.assertEqual(self.decide("google.com kholo").tool, "open_url")
        self.assertEqual(self.decide("folder kholo " + str(self.ws)).tool, "open_folder")
        self.assertEqual(self.decide(str(self.ws) + " folder kholo").args["path"], str(self.ws))
        self.assertEqual(self.decide("notepad kholo").tool, "open_app")
        self.assertEqual(self.decide("notes.md padho").tool, "read_file")

    def test_file_phrases(self):
        self.assertEqual(self.decide("notes.md padho").args, {"path": "notes.md"})
        a = self.decide("likho a.txt salam duniya")
        self.assertEqual((a.tool, a.args), ("write_file", {"path": "a.txt", "content": "salam duniya"}))
        a = self.decide("dhoondo def foo in ws")
        self.assertEqual(a.args, {"pattern": "def foo", "path": "ws"})
        self.assertEqual(self.decide("ls").tool, "list_dir")

    def test_process_and_git(self):
        self.assertEqual(self.decide("processes").tool, "process_status")
        self.assertEqual(self.decide("kya chal raha hai").tool, "process_status")
        self.assertEqual(self.decide("logs web").args, {"name": "web"})
        self.assertEqual(self.decide("git status").tool, "git_status")
        self.assertEqual(self.decide("git commit pehla commit").args, {"message": "pehla commit"})

    def test_system_phrases(self):
        self.assertEqual(self.decide("haal batao").tool, "system_info")
        self.assertEqual(self.decide("screenshot").tool, "screenshot")
        self.assertEqual(self.decide("clipboard").tool, "clipboard_get")
        self.assertEqual(self.decide("copy salam").args, {"text": "salam"})

    def test_direct_syntax_still_wins(self):
        a = self.decide('write_file path=a.txt content="hi there"')
        self.assertEqual(a.args, {"path": "a.txt", "content": "hi there"})
        self.assertEqual(self.decide("echo hello world").args, {"text": "hello world"})

    def test_typo_in_tool_name(self):
        self.assertEqual(self.decide("proces_status").tool, "process_status")

    def test_polite_prefix(self):
        self.assertEqual(self.decide("please projects dikhao").tool, "project_list")

    def test_unknown_returns_none(self):
        self.assertIsNone(self.decide("kuch bhi bakwas likh do"))
        self.assertIsNone(self.decide("   "))

    def test_quoted_content_keeps_spaces(self):
        a = self.decide('likho b.txt "do space  wala"')
        self.assertEqual(a.args["content"], "do space  wala")


class TestBrainFactory(Base):
    def test_default_is_rule(self):
        self.assertIsInstance(make_brain(), RuleBrain)

    def test_switch_to_direct(self):
        cfg.set("brain", "direct")
        self.assertIsInstance(make_brain(), DirectBrain)


if __name__ == "__main__":
    unittest.main()
