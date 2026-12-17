"""Phase 14.5: scheduler jobs + file watcher (core/jobs.py, core/watcher.py, tools/automation.py).

Sab fake/DI se — koi asli background thread ka intezar nahi, koi asli file change nahi.
"""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from brain.rule_brain import RuleBrain
from core import jobs, registry, watcher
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


class SchedulerConfigTests(Base):
    def test_defaults(self):
        cfg.set("scheduler", {})
        c = jobs.scheduler_config()
        self.assertFalse(c["enabled"])
        self.assertFalse(c["allow_dangerous"])
        self.assertEqual(c["interval"], 20.0)

    def test_interval_clamped(self):
        cfg.set("scheduler", {"enabled": True, "interval": 1})
        self.assertEqual(jobs.scheduler_config()["interval"], 5.0)
        cfg.set("scheduler", {"interval": 9999})
        self.assertEqual(jobs.scheduler_config()["interval"], 300.0)
        cfg.set("scheduler", {"interval": "abc"})
        self.assertEqual(jobs.scheduler_config()["interval"], 20.0)

    def test_jobs_path_absolute_and_relative(self):
        cfg.set("scheduler", {"jobs_file": str(self.tmp / "x.json")})
        self.assertEqual(jobs.jobs_path(), self.tmp / "x.json")
        cfg.set("scheduler", {"jobs_file": "memory/jobs.json"})
        self.assertEqual(jobs.jobs_path().name, "jobs.json")
        self.assertTrue(jobs.jobs_path().is_absolute())


class ClassifyTests(Base):
    def test_empty_command(self):
        self.assertFalse(jobs.classify("")["ok"])
        self.assertFalse(jobs.classify("   ")["ok"])

    def test_unknown_command(self):
        res = jobs.classify("xyzzy plugh frobnicate")
        self.assertFalse(res["ok"])
        self.assertIn("Samajh nahi aya", res["error"])

    def test_safe_command(self):
        res = jobs.classify("projects health")
        self.assertTrue(res["ok"])
        self.assertFalse(res["risky"])
        self.assertEqual(res["tools"], ["project_health"])
        self.assertEqual(res["actions"][0]["risk"], "safe")

    def test_brief_is_safe(self):
        res = jobs.classify("subah ka brief")
        self.assertTrue(res["ok"])
        self.assertFalse(res["risky"])
        self.assertIn("morning_brief", res["tools"])

    def test_risky_command(self):
        res = jobs.classify(f"delete_file {self.ws / 'a.txt'}")
        self.assertTrue(res["ok"])
        self.assertTrue(res["risky"])
        self.assertIn("delete_file", res["tools"])


class JobStoreTests(Base):
    def test_add_requires_schedule(self):
        with self.assertRaises(ValueError):
            jobs.JobStore().add("projects health")

    def test_add_empty_command(self):
        with self.assertRaises(ValueError):
            jobs.JobStore().add("", at="09:00")

    def test_add_safe_at(self):
        j = jobs.JobStore().add("projects health", at="09:00")
        self.assertEqual(j.id, "projects-health")
        self.assertEqual(j.at, "09:00")
        self.assertEqual(j.schedule_text(), "roz 09:00")
        self.assertFalse(j.confirmed_policy)

    def test_add_safe_every(self):
        j = jobs.JobStore().add("subah ka brief", every=3600)
        self.assertEqual(j.every, 3600)
        self.assertIn("ghante", j.schedule_text())

    def test_add_custom_name(self):
        j = jobs.JobStore().add("projects health", name="HealthCheck", at="07:30")
        self.assertEqual(j.id, "healthcheck")
        self.assertEqual(j.at, "07:30")

    def test_duplicate_rejected(self):
        st = jobs.JobStore()
        st.add("projects health", at="09:00")
        with self.assertRaises(ValueError):
            st.add("projects health", at="10:00")

    def test_risky_rejected_without_policy(self):
        with self.assertRaises(jobs.PolicyError) as ctx:
            jobs.JobStore().add(f"delete_file {self.ws / 'a.txt'}", at="09:00")
        self.assertIn("stored confirmation policy", str(ctx.exception))

    def test_risky_allowed_with_policy(self):
        cfg.set("scheduler", {"enabled": False, "jobs_file": str(self.tmp / "jobs.json"),
                              "allow_dangerous": True})
        j = jobs.JobStore().add(f"delete_file {self.ws / 'a.txt'}", at="09:00")
        self.assertTrue(j.confirmed_policy)
        self.assertEqual(j.allowed_tools, ["delete_file"])

    def test_persist_and_reload(self):
        jobs.JobStore().add("projects health", at="09:00")
        other = jobs.JobStore()
        self.assertEqual([j.id for j in other.all()], ["projects-health"])

    def test_refresh_sees_external_add(self):
        a, b = jobs.JobStore(), jobs.JobStore()
        b.add("projects health", at="09:00")
        self.assertEqual([j.id for j in a.all()], ["projects-health"])

    def test_remove(self):
        st = jobs.JobStore()
        st.add("projects health", at="09:00")
        j = st.remove("projects-health")
        self.assertEqual(j.id, "projects-health")
        self.assertEqual(st.all(), [])
        with self.assertRaises(ValueError):
            st.remove("nope")

    def test_mark(self):
        st = jobs.JobStore()
        st.add("projects health", at="09:00")
        j = st.mark("projects-health", Result.success("sab theek"))
        self.assertTrue(j.last_ok)
        self.assertEqual(j.runs, 1)
        self.assertGreater(j.last_run, 0)
        self.assertIn("sab theek", j.last_output)

    def test_next_run_at_is_future(self):
        j = jobs.Job( id="x", command="projects health", at="09:00")
        now = 1_700_000_000.0
        nxt = j.next_run(now)
        self.assertGreater(nxt, now)
        self.assertEqual(nxt - now <= 86400, True)

    def test_due_every(self):
        j = jobs.Job(id="x", command="projects health", every=60)
        self.assertFalse(j.due(now=1_700_000_000.0))
        j.last_run = 1_700_000_000.0
        self.assertTrue(j.due(now=1_700_000_061.0))
        j.enabled = False
        self.assertFalse(j.due(now=1_700_000_061.0))

    def test_store_due(self):
        st = jobs.JobStore()
        st.add("projects health", every=60)
        self.assertEqual(st.due(now=100.0), [])
        st.mark("projects-health", Result.success("ok"))
        j = st.get("projects-health")
        self.assertEqual(st.due(now=j.last_run + 61), [j])


class RunJobTests(Base):
    def test_kill_switch_blocks(self):
        j = jobs.Job(id="x", command="projects health", at="09:00")
        with mock.patch.object(jobs, "kill_active", return_value=True):
            res = jobs.run_job(j)
        self.assertFalse(res.ok)
        self.assertIn("Kill switch", res.error)

    def test_safe_job_runs(self):
        j = jobs.Job(id="x", command="projects health", at="09:00")
        with mock.patch.object(jobs, "kill_active", return_value=False):
            res = jobs.run_job(j)
        self.assertTrue(res.ok, res.error)

    def test_risky_without_policy_fails(self):
        f = self.ws / "a.txt"
        f.write_text("hi", encoding="utf-8")
        j = jobs.Job(id="d", command=f"delete_file {f}", at="09:00", confirmed_policy=False)
        with mock.patch.object(jobs, "kill_active", return_value=False):
            res = jobs.run_job(j)
        self.assertFalse(res.ok)
        self.assertIn("Risky kaam", res.error)
        self.assertTrue(f.exists())

    def test_risky_policy_off_fails(self):
        f = self.ws / "a.txt"
        f.write_text("hi", encoding="utf-8")
        j = jobs.Job(id="d", command=f"delete_file {f}", at="09:00", confirmed_policy=True,
                     allowed_tools=["delete_file"])
        with mock.patch.object(jobs, "kill_active", return_value=False):
            res = jobs.run_job(j)
        self.assertFalse(res.ok)
        self.assertTrue(f.exists())

    def test_risky_with_policy_runs_only_allowed_tools(self):
        cfg.set("scheduler", {"enabled": False, "jobs_file": str(self.tmp / "jobs.json"),
                              "allow_dangerous": True})
        f = self.ws / "a.txt"
        f.write_text("hi", encoding="utf-8")
        j = jobs.Job(id="d", command=f"delete_file {f}", at="09:00", confirmed_policy=True,
                     allowed_tools=["delete_file"])
        with mock.patch.object(jobs, "kill_active", return_value=False):
            res = jobs.run_job(j)
        self.assertTrue(res.ok, res.error)
        self.assertFalse(f.exists())

    def test_risky_tool_not_in_allowed_list_cancelled(self):
        cfg.set("scheduler", {"enabled": False, "jobs_file": str(self.tmp / "jobs.json"),
                              "allow_dangerous": True})
        f = self.ws / "a.txt"
        f.write_text("hi", encoding="utf-8")
        j = jobs.Job(id="d", command=f"delete_file {f}", at="09:00", confirmed_policy=True,
                     allowed_tools=["read_file"])
        with mock.patch.object(jobs, "kill_active", return_value=False):
            res = jobs.run_job(j)
        self.assertFalse(res.ok)
        self.assertTrue(f.exists())


class JobSchedulerTests(Base):
    def test_from_config_interval(self):
        cfg.set("scheduler", {"interval": 1})
        s = jobs.JobScheduler.from_config()
        self.assertEqual(s.interval, 5.0)

    def test_tick_runs_due_and_marks(self):
        st = jobs.JobStore()
        st.add("projects health", every=60)
        st.mark("projects-health", Result.success("ok"))
        j = st.get("projects-health")
        seen = []
        sched = jobs.JobScheduler(on_result=lambda jb, r: seen.append((jb.id, r.ok)), store=st)
        with mock.patch.object(jobs, "kill_active", return_value=False), \
                mock.patch.object(jobs, "run_job", return_value=Result.success("done")) as rj:
            ran = sched.tick(now=j.last_run + 61)
        self.assertEqual(len(ran), 1)
        self.assertEqual(seen, [("projects-health", True)])
        self.assertEqual(rj.call_count, 1)
        self.assertEqual(st.get("projects-health").runs, 2)

    def test_tick_kill_blocks(self):
        st = jobs.JobStore()
        st.add("projects health", every=60)
        st.mark("projects-health", Result.success("ok"))
        j = st.get("projects-health")
        sched = jobs.JobScheduler(store=st)
        with mock.patch.object(jobs, "kill_active", return_value=True), \
                mock.patch.object(jobs, "run_job") as rj:
            ran = sched.tick(now=j.last_run + 61)
        self.assertEqual(ran, [])
        self.assertEqual(rj.call_count, 0)

    def test_callback_error_does_not_break_tick(self):
        st = jobs.JobStore()
        st.add("projects health", every=60)
        st.mark("projects-health", Result.success("ok"))
        j = st.get("projects-health")

        def boom(jb, r):
            raise RuntimeError("cb")

        sched = jobs.JobScheduler(on_result=boom, store=st)
        with mock.patch.object(jobs, "kill_active", return_value=False), \
                mock.patch.object(jobs, "run_job", return_value=Result.success("done")):
            ran = sched.tick(now=j.last_run + 61)
        self.assertEqual(len(ran), 1)

    def test_start_stop_thread(self):
        sched = jobs.JobScheduler(interval=5.0, store=jobs.JobStore())
        sched.start()
        self.assertTrue(sched._thread.is_alive())
        sched.stop()
        sched._thread.join(timeout=2.0)
        self.assertFalse(sched._thread.is_alive())


class WatchConfigTests(Base):
    def test_defaults(self):
        cfg.set("watcher", {})
        c = watcher.watcher_config()
        self.assertFalse(c["enabled"])
        self.assertEqual(c["debounce_ms"], 800)
        self.assertEqual(c["poll_seconds"], 2.0)
        self.assertEqual(c["max_runs_per_min"], 6)

    def test_clamps(self):
        cfg.set("watcher", {"debounce_ms": 1, "poll_seconds": 0.01, "max_runs_per_min": 999})
        c = watcher.watcher_config()
        self.assertEqual(c["debounce_ms"], 50)
        self.assertEqual(c["poll_seconds"], 0.5)
        self.assertEqual(c["max_runs_per_min"], 60)

    def test_bad_values_fall_back(self):
        cfg.set("watcher", {"debounce_ms": "x", "poll_seconds": None, "max_runs_per_min": "y"})
        c = watcher.watcher_config()
        self.assertEqual(c["debounce_ms"], 800)
        self.assertEqual(c["poll_seconds"], 2.0)
        self.assertEqual(c["max_runs_per_min"], 6)

    def test_patterns(self):
        self.assertEqual(watcher._patterns(""), ["*"])
        self.assertEqual(watcher._patterns("*.py, tests/**"), ["*.py", "tests/**"])
        self.assertEqual(len(watcher._patterns(" ".join(f"p{i}" for i in range(20)))), 8)

    def test_ignored_path(self):
        self.assertTrue(watcher.ignored_path(self.ws / ".git" / "HEAD"))
        self.assertTrue(watcher.ignored_path(self.ws / "node_modules" / "a.js"))
        self.assertTrue(watcher.ignored_path(self.ws / "__pycache__" / "a.pyc"))
        self.assertTrue(watcher.ignored_path(self.ws / "x.pyc"))
        self.assertTrue(watcher.ignored_path(self.ws / "~$doc.docx"))
        self.assertTrue(watcher.ignored_path(self.ws / "app.log"))
        self.assertFalse(watcher.ignored_path(self.ws / "src" / "main.py"))

    def test_rule_normalizes(self):
        r = watcher.WatchRule(id="r", project=str(self.ws), command="projects health",
                              pattern=" *.py , *.txt ")
        self.assertEqual(r.pattern, "*.py *.txt")

    def test_rule_debounce_validation(self):
        with self.assertRaises(ValueError):
            watcher.WatchRule(id="r", project=str(self.ws), command="x", debounce_ms=10)
        r = watcher.WatchRule(id="r", project=str(self.ws), command="x")
        self.assertAlmostEqual(r.debounce_seconds(), 0.1, places=3)
        r2 = watcher.WatchRule(id="r", project=str(self.ws), command="x", debounce_ms=500)
        self.assertEqual(r2.debounce_seconds(), 0.5)


class WatchMatchTests(Base):
    def _rule(self, pattern="*.py"):
        return watcher.WatchRule(id="r", project=str(self.ws), command="projects health", pattern=pattern)

    def test_matches_inside(self):
        self.assertTrue(watcher.matches(self._rule(), self.ws / "a.py"))
        self.assertTrue(watcher.matches(self._rule(), self.ws / "src" / "deep" / "a.py"))

    def test_not_matching_other_pattern(self):
        self.assertFalse(watcher.matches(self._rule(), self.ws / "a.txt"))

    def test_not_matching_outside_project(self):
        other = self.tmp / "other" / "a.py"
        other.parent.mkdir()
        self.assertFalse(watcher.matches(self._rule(), other))

    def test_ignored_not_matched(self):
        self.assertFalse(watcher.matches(self._rule(), self.ws / ".git" / "x.py"))

    def test_glob_star_matches_all(self):
        r = self._rule("*")
        self.assertTrue(watcher.matches(r, self.ws / "a.txt"))
        self.assertTrue(watcher.matches(r, self.ws / "sub" / "a.bin"))

    def test_pattern_on_rel_path(self):
        r = self._rule("tests/**")
        self.assertTrue(watcher.matches(r, self.ws / "tests" / "t.py"))
        self.assertFalse(watcher.matches(r, self.ws / "src" / "t.py"))


class WatchStoreTests(Base):
    def test_resolve_project_path(self):
        self.assertEqual(watcher.resolve_project(str(self.ws)), self.ws.resolve())
        self.assertIsNone(watcher.resolve_project(str(self.tmp / "nope")))

    def test_add_safe(self):
        r = watcher.WatchStore().add(str(self.ws), "projects health", pattern="*.py")
        self.assertEqual(r.command, "projects health")
        self.assertEqual(r.project, str(self.ws.resolve()))
        self.assertEqual(r.pattern, "*.py")
        self.assertEqual(r.debounce_seconds(), 0.1)

    def test_add_unknown_project(self):
        with self.assertRaises(ValueError):
            watcher.WatchStore().add(str(self.tmp / "nope"), "projects health")

    def test_add_empty_command(self):
        with self.assertRaises(ValueError):
            watcher.WatchStore().add(str(self.ws), "  ")

    def test_add_unknown_command(self):
        with self.assertRaises(ValueError):
            watcher.WatchStore().add(str(self.ws), "xyzzy plugh")

    def test_add_risky_rejected(self):
        with self.assertRaises(jobs.PolicyError):
            watcher.WatchStore().add(str(self.ws), f"delete_file {self.ws / 'a.txt'}")
        self.assertEqual(watcher.WatchStore().all(), [])

    def test_duplicate_rejected(self):
        st = watcher.WatchStore()
        st.add(str(self.ws), "projects health", name="r1")
        with self.assertRaises(ValueError):
            st.add(str(self.ws), "subah ka brief", name="r1")

    def test_persist_remove_mark(self):
        st = watcher.WatchStore()
        st.add(str(self.ws), "projects health", name="r1")
        self.assertEqual([r.id for r in watcher.WatchStore().all()], ["r1"])
        r = st.mark("r1", Result.failure("fail"))
        self.assertFalse(r.last_ok)
        self.assertEqual(r.runs, 1)
        st.remove("r1")
        self.assertEqual(watcher.WatchStore().all(), [])
        with self.assertRaises(ValueError):
            st.remove("r1")


class WatcherEngineTests(Base):
    def setUp(self):
        super().setUp()
        self.store = watcher.WatchStore()
        self.rule = self.store.add(str(self.ws), "projects health", pattern="*.py", name="r1")

    def test_record_change_matches(self):
        w = watcher.Watcher(store=self.store, kill_fn=lambda: False)
        self.assertEqual(w.record_change(self.ws / "a.py", now=100.0), ["r1"])
        self.assertEqual(w.record_change(self.ws / "a.txt", now=100.0), [])

    def test_debounce_restarts(self):
        w = watcher.Watcher(store=self.store, kill_fn=lambda: False)
        w.record_change(self.ws / "a.py", now=100.0)
        w.record_change(self.ws / "a.py", now=100.05)
        self.assertEqual(w.due_rules(now=100.12), [])
        self.assertEqual([r.id for r in w.due_rules(now=100.2)], ["r1"])

    def test_due_rules_clears_pending(self):
        w = watcher.Watcher(store=self.store, kill_fn=lambda: False)
        w.record_change(self.ws / "a.py", now=100.0)
        self.assertEqual(len(w.due_rules(now=100.2)), 1)
        self.assertEqual(w.due_rules(now=100.2), [])

    def test_tick_runs_once_after_debounce(self):
        seen = []
        w = watcher.Watcher(on_run=lambda r, res: seen.append((r.id, res.ok)), store=self.store,
                            kill_fn=lambda: False)
        w.record_change(self.ws / "a.py", now=100.0)
        self.assertEqual(w.tick(now=100.05), [])
        ran = w.tick(now=100.2)
        self.assertEqual(len(ran), 1)
        self.assertTrue(ran[0][1].ok, ran[0][1].error)
        self.assertEqual(seen, [("r1", True)])
        self.assertEqual(self.store.get("r1").runs, 1)
        self.assertEqual(w.tick(now=100.2), [])

    def test_kill_switch_clears_pending(self):
        w = watcher.Watcher(store=self.store, kill_fn=lambda: True)
        w.record_change(self.ws / "a.py", now=100.0)
        self.assertEqual(w.tick(now=100.5), [])
        self.assertEqual(w._pending, {})
        self.assertEqual(self.store.get("r1").runs, 0)

    def test_rate_limit(self):
        self.store.add(str(self.ws), "subah ka brief", pattern="*.py", name="r2")
        cfg.set("watcher", {"enabled": False, "debounce_ms": 100, "poll_seconds": 0.5,
                            "rules_file": str(self.tmp / "rules.json"), "max_runs_per_min": 1})
        w = watcher.Watcher(store=self.store, kill_fn=lambda: False)
        w.record_change(self.ws / "a.py", now=100.0)
        ran = w.tick(now=100.2)
        self.assertEqual(len(ran), 1)

    def test_poll_once_detects_change(self):
        snaps = iter([{str(self.ws / "a.py"): 1}, {str(self.ws / "a.py"): 2}])
        w = watcher.Watcher(store=self.store, kill_fn=lambda: False, scan_fn=lambda proj, rule: next(snaps))
        self.assertEqual(w._poll_once(now=100.0), [])
        self.assertEqual(w._poll_once(now=100.0), ["r1"])
        self.assertIn("r1", w._pending)

    def test_start_false_when_disabled(self):
        w = watcher.Watcher(store=self.store, kill_fn=lambda: False)
        self.assertFalse(w.start())
        self.assertFalse(w.running)

    def test_start_stop_with_fake_watchdog(self):
        cfg.set("watcher", {"enabled": True, "debounce_ms": 100, "poll_seconds": 0.5,
                            "rules_file": str(self.tmp / "rules.json"), "max_runs_per_min": 6})

        class FakeHandler:
            def __init__(self):
                self.scheduled, self.started, self.stopped = [], False, False

            def schedule(self, project):
                self.scheduled.append(project)

            def start(self):
                self.started = True

            def stop(self):
                self.stopped = True

            def join(self, timeout=None):
                return None

        handler = FakeHandler()
        w = watcher.Watcher(store=self.store, kill_fn=lambda: False,
                            watchdog_factory=lambda cb: handler, scan_fn=lambda p, r: {})
        self.assertTrue(w.start())
        self.assertEqual(handler.scheduled, [str(self.ws.resolve())])
        self.assertTrue(handler.started)
        st = w.status()
        self.assertTrue(st["running"])
        self.assertTrue(st["watchdog"])
        self.assertEqual(st["rules"], 1)
        w.stop()
        self.assertTrue(handler.stopped)
        self.assertFalse(w.running)

    def test_status_disabled(self):
        st = watcher.Watcher(store=self.store, kill_fn=lambda: False).status()
        self.assertFalse(st["enabled"])
        self.assertFalse(st["running"])
        self.assertEqual(st["enabled_rules"], 1)


class AutomationToolTests(Base):
    def test_job_add_and_list(self):
        res = execute(Action("job_add", {"command": "projects health", "at": "09:00"}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("Job ban gaya", res.output)
        self.assertIn("scheduler.enabled=false", res.output)
        listed = execute(Action("job_list", {}))
        self.assertTrue(listed.ok)
        self.assertIn("projects-health", listed.output)
        self.assertIn("Scheduler: OFF", listed.output)

    def test_job_add_risky_fails_cleanly(self):
        res = execute(Action("job_add", {"command": f"delete_file {self.ws / 'a.txt'}", "at": "09:00"}))
        self.assertFalse(res.ok)
        self.assertIn("stored confirmation policy", res.error)

    def test_job_add_without_schedule_fails(self):
        res = execute(Action("job_add", {"command": "projects health"}))
        self.assertFalse(res.ok)

    def test_job_list_empty(self):
        res = execute(Action("job_list", {}))
        self.assertTrue(res.ok)
        self.assertIn("Koi job nahi", res.output)

    def test_job_run_unknown(self):
        res = execute(Action("job_run", {"id": "nope"}))
        self.assertFalse(res.ok)
        self.assertIn("nahi mila", res.error)

    def test_job_run_safe(self):
        execute(Action("job_add", {"command": "projects health", "every": 3600}))
        with mock.patch.object(jobs, "kill_active", return_value=False):
            res = execute(Action("job_run", {"id": "projects-health"}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("chal gaya", res.output)

    def test_job_remove_needs_confirm(self):
        execute(Action("job_add", {"command": "projects health", "at": "09:00"}))
        cfg.set("confirm_medium", True)
        denied = execute(Action("job_remove", {"id": "projects-health"}), confirm=lambda *a: False)
        self.assertFalse(denied.ok)
        self.assertEqual(len(jobs.JobStore().all()), 1)
        ok = execute(Action("job_remove", {"id": "projects-health"}), confirm=lambda *a: True)
        self.assertTrue(ok.ok, ok.error)
        self.assertEqual(jobs.JobStore().all(), [])

    def test_watch_add_list_remove(self):
        res = execute(Action("watch_add", {"command": "projects health", "project": str(self.ws),
                                           "pattern": "*.py", "name": "r1"}))
        self.assertTrue(res.ok, res.error)
        self.assertIn("Watch rule ban gaya", res.output)
        listed = execute(Action("watch_list", {}))
        self.assertIn("r1", listed.output)
        self.assertIn("Watcher: OFF", listed.output)
        cfg.set("confirm_medium", True)
        denied = execute(Action("watch_remove", {"id": "r1"}), confirm=lambda *a: False)
        self.assertFalse(denied.ok)
        ok = execute(Action("watch_remove", {"id": "r1"}), confirm=lambda *a: True)
        self.assertTrue(ok.ok, ok.error)
        self.assertEqual(watcher.WatchStore().all(), [])

    def test_watch_add_risky_fails_cleanly(self):
        res = execute(Action("watch_add", {"command": f"delete_file {self.ws / 'a.txt'}",
                                           "project": str(self.ws)}))
        self.assertFalse(res.ok)
        self.assertIn("Risky kaam", res.error)

    def test_watch_list_empty(self):
        res = execute(Action("watch_list", {}))
        self.assertTrue(res.ok)
        self.assertIn("Koi watch rule nahi", res.output)


class BrainAutomationTests(Base):
    def setUp(self):
        super().setUp()
        self.brain = RuleBrain()

    def _tool(self, text):
        a = self.brain.decide(text)
        return (a.tool, a.args) if a else (None, {})

    def test_job_phrases(self):
        self.assertEqual(self._tool("har subah 9 baje subah ka brief"),
                         ("job_add", {"command": "subah ka brief", "at": "09:00"}))
        self.assertEqual(self._tool("har shaam 6 baje projects health"),
                         ("job_add", {"command": "projects health", "at": "18:00"}))
        self.assertEqual(self._tool("jobs dikhao")[0], "job_list")
        self.assertEqual(self._tool("job list")[0], "job_list")
        self.assertEqual(self._tool("job chalao subah-brief"),
                         ("job_run", {"id": "subah-brief"}))
        self.assertEqual(self._tool("job hatao subah-brief"),
                         ("job_remove", {"id": "subah-brief"}))

    def test_watch_phrases(self):
        self.assertEqual(self._tool("tajir ki file badle to tests chalao"),
                         ("watch_add", {"project": "tajir", "command": "tests chalao"}))
        self.assertEqual(self._tool("file badle to subah ka brief"),
                         ("watch_add", {"project": "", "command": "subah ka brief"}))
        self.assertEqual(self._tool("watch list")[0], "watch_list")
        self.assertEqual(self._tool("watch hatao tajir-tests"),
                         ("watch_remove", {"id": "tajir-tests"}))

    def test_routines_still_win(self):
        a = self.brain.decide("har roz 9 baje projects health")
        self.assertEqual((a.tool, a.args.get("at")), ("routine_add", "09:00"))
        a = self.brain.decide("har 30 minute projects health")
        self.assertEqual((a.tool, a.args.get("every")), ("routine_add", 1800))

    def test_other_routes_unchanged(self):
        self.assertIn(self._tool("vscode kholo")[0], ("app_open", "open_app"))
        self.assertEqual(self._tool("history")[0], "history")
        self.assertEqual(self._tool("projects health")[0], "project_health")

    def test_plan_two_actions(self):
        acts = self.brain.plan("subah ka brief aur dev env check karo")
        self.assertEqual([a.tool for a in acts], ["morning_brief", "dev_env"])


class RoutineUpdateTests(Base):
    def test_update_command_only(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        r = st.update("r1", command="subah ka brief")
        self.assertEqual(r.command, "subah ka brief")
        self.assertEqual(r.at, "09:00")

    def test_update_schedule(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        r = st.update("r1", at="10:30")
        self.assertEqual(r.at, "10:30")
        self.assertIsNone(r.every)
        r = st.update("r1", every=600)
        self.assertEqual(r.every, 600)
        self.assertIsNone(r.at)

    def test_update_errors(self):
        st = RoutineStore()
        st.add("r1", "projects health", at="09:00")
        with self.assertRaises(ValueError):
            st.update("nope", command="x")
        with self.assertRaises(ValueError):
            st.update("r1", command="   ")
        with self.assertRaises(ValueError):
            st.update("r1", at="25:00")

    def test_tool_update(self):
        execute(Action("routine_add", {"command": "projects health", "at": "09:00", "name": "r1"}))
        res = execute(Action("routine_update", {"name": "r1", "command": "subah ka brief",
                                                "at": "10:00"}))
        self.assertTrue(res.ok, res.error)
        r = RoutineStore().get("r1")
        self.assertEqual((r.command, r.at), ("subah ka brief", "10:00"))

    def test_tool_update_nothing_to_change(self):
        execute(Action("routine_add", {"command": "projects health", "at": "09:00", "name": "r1"}))
        res = execute(Action("routine_update", {"name": "r1"}))
        self.assertFalse(res.ok)
        self.assertIn("Kuch badalne", res.error)

    def test_tool_update_missing(self):
        res = execute(Action("routine_update", {"name": "nope", "command": "x"}))
        self.assertFalse(res.ok)


if __name__ == "__main__":
    unittest.main()
