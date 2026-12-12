import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from core import registry
from core.config import cfg
from core.executor import execute
from core.models import Action
from core.projects import ProjectRegistry, detect_kind, guess_start


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        cfg.set("allowed_paths", [str(self.ws)])
        cfg.set("projects_file", str(self.tmp / "projects.json"))
        cfg.set("confirm_medium", False)
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        registry.discover()
        self._make_tree()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_tree(self):
        node = self.ws / "node-app"
        node.mkdir()
        (node / "package.json").write_text(json.dumps({"scripts": {"dev": "vite"}}), encoding="utf-8")
        (node / "src").mkdir()
        (node / "src" / "package.json").write_text("{}", encoding="utf-8")  # project ke andar project na bane

        py = self.ws / "py-app"
        py.mkdir()
        (py / "main.py").write_text("print(1)", encoding="utf-8")

        fl = self.ws / "group" / "flutter-app"
        fl.mkdir(parents=True)
        (fl / "pubspec.yaml").write_text("name: x", encoding="utf-8")

        (self.ws / "khali").mkdir()

    def run_tool(self, tool, confirm=None, dry=False, **args):
        return execute(Action(tool, args), confirm=confirm, dry_run=dry)


class TestDetect(Base):
    def test_detect_kind(self):
        self.assertEqual(detect_kind(self.ws / "node-app"), "node")
        self.assertEqual(detect_kind(self.ws / "py-app"), "python")
        self.assertEqual(detect_kind(self.ws / "group" / "flutter-app"), "flutter")
        self.assertEqual(detect_kind(self.ws / "khali"), "unknown")

    def test_guess_start_from_package_json(self):
        self.assertEqual(guess_start(self.ws / "node-app", "node"), "npm run dev")
        self.assertEqual(guess_start(self.ws / "py-app", "python"), "python main.py")


class TestRegistry(Base):
    def test_add_get_persist(self):
        reg = ProjectRegistry()
        p = reg.add("node-app", str(self.ws / "node-app"))
        self.assertEqual(p.kind, "node")
        self.assertEqual(p.start, "npm run dev")
        self.assertTrue(Path(p.path).is_dir())

        again = ProjectRegistry()  # file se dobara padho
        self.assertIn("node-app", again.names())
        self.assertEqual(again.get("NODE-APP").name, "node-app")
        self.assertIsNotNone(again.get("node-ap"))  # thora galat naam

    def test_add_rejects_duplicate_and_missing(self):
        reg = ProjectRegistry()
        reg.add("a", str(self.ws / "py-app"))
        with self.assertRaises(ValueError):
            reg.add("a", str(self.ws / "node-app"))
        with self.assertRaises(ValueError):
            reg.add("b", str(self.tmp / "nahi-hai"))

    def test_remove(self):
        reg = ProjectRegistry()
        reg.add("a", str(self.ws / "py-app"))
        reg.remove("a")
        self.assertEqual(ProjectRegistry().names(), [])

    def test_scan_finds_projects_once(self):
        reg = ProjectRegistry()
        found = reg.scan([str(self.ws)], depth=4)
        names = sorted(p.name for p in found)
        self.assertEqual(names, ["flutter-app", "node-app", "py-app"])
        self.assertEqual(reg.scan([str(self.ws)], depth=4), [])  # dobara add nahi
        self.assertEqual(len(ProjectRegistry().names()), 3)

    def test_health_flags_missing_folder(self):
        reg = ProjectRegistry()
        reg.add("gone", str(self.ws / "khali"))
        shutil.rmtree(self.ws / "khali")
        rows = reg.health("gone")
        self.assertFalse(rows[0]["exists"])
        self.assertIn("folder missing", rows[0]["problems"])


class TestProjectTools(Base):
    def test_list_and_add(self):
        r = self.run_tool("project_list")
        self.assertTrue(r.ok)
        self.assertIn("registry mein nahi", r.output)

        r = self.run_tool("project_add", name="web", path=str(self.ws / "node-app"), port=5173)
        self.assertTrue(r.ok, r.error)
        self.assertEqual(r.data["project"]["kind"], "node")

        r = self.run_tool("project_list")
        self.assertIn("web", r.output)
        self.assertIn("port 5173", r.output)

    def test_add_bad_path(self):
        r = self.run_tool("project_add", name="x", path=str(self.tmp / "nope"))
        self.assertFalse(r.ok)

    def test_health_tool(self):
        self.run_tool("project_add", name="web", path=str(self.ws / "node-app"))
        r = self.run_tool("project_health")
        self.assertTrue(r.ok, r.error)
        self.assertIn("web", r.output)
        self.assertIn("OK", r.output)

    def test_start_stop_project(self):
        cfg.set("process_start_grace", 0.8)
        code = "import time; time.sleep(30)"
        self.run_tool("project_add", name="sleeper", path=str(self.ws / "py-app"),
                      start=f'"{sys.executable}" -c "{code}"')
        r = self.run_tool("project_start", name="sleeper")
        self.assertTrue(r.ok, r.error)
        try:
            self.assertIn("RUNNING", self.run_tool("process_status").output)
        finally:
            self.assertTrue(self.run_tool("project_stop", name="sleeper").ok)

    def test_start_without_command(self):
        self.run_tool("project_add", name="nocmd", path=str(self.ws / "khali"))
        r = self.run_tool("project_start", name="nocmd")
        self.assertFalse(r.ok)
        self.assertIn("start command set nahi", r.error)


if __name__ == "__main__":
    unittest.main()
