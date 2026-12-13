import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from brain.rule_brain import RuleBrain
from core import registry
from core.config import cfg
from core.models import Result
from core.routines import (
    Routine,
    RoutineStore,
    Scheduler,
    fmt_every,
    fmt_next,
    parse_at,
    run_due,
    run_routine,
)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        cfg.set("allowed_paths", [str(self.ws)])
        cfg.set("confirm_medium", False)
        cfg.set("memory_db", str(self.tmp / "buddy.db"))
        cfg.set("projects_file", str(self.tmp / "projects.json"))
        cfg.set("routines_file", str(self.tmp / "routines.json"))
        cfg.set("brain", "rule")
        registry.discover()
        self.store = RoutineStore()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestParse(Base):
    def test_parse_at(self):
        self.assertEqual(parse_at("9"), "09:00")
        self.assertEqual(parse_at("09:05"), "09:05")
        self.assertEqual(parse_at("21:30"), "21:30")
        self.assertEqual(parse_at(" 07:00 "), "07:00")

    def test_parse_at_rejects(self):
        for bad in ("", "abc", "24:00", "9:60", "9:5", "9:5:5"):
            with self.assertRaises(ValueError):
                parse_at(bad)

    def test_needs_a_schedule(self):
        with self.assertRaises(ValueError):
            Routine(name="x", command="echo hi")
        with self.assertRaises(ValueError):
            Routine(name="x", command="echo hi", every=0)

    def test_fmt_helpers(self):
        self.assertEqual(fmt_every(1800), "30 minute")
        self.assertEqual(fmt_every(7200), "2 ghante")
        self.assertEqual(fmt_every(45), "45 second")
        self.assertEqual(fmt_next(1000, now=1000), "abhi")
        self.assertEqual(fmt_next(1000 + 600, now=1000), "10m")
        self.assertEqual(fmt_next(1000 + 3600, now=1000), "1h00m")
        self.assertEqual(fmt_next(1000 + 90000, now=1000), "1d 1h")


class TestNextRun(Base):
    def test_daily_is_today_or_tomorrow(self):
        now = time.mktime((2026, 12, 13, 8, 0, 0, 0, 0, -1))
        r = Routine(name="a", command="echo hi", at="09:00")
        nxt = r.next_run(now)
        self.assertEqual(time.strftime("%H:%M", time.localtime(nxt)), "09:00")
        self.assertLess(nxt - now, 86400)

        late = time.mktime((2026, 12, 13, 10, 0, 0, 0, 0, -1))
        nxt2 = r.next_run(late)
        self.assertAlmostEqual(nxt2 - late, 23 * 3600, delta=1)

    def test_daily_does_not_repeat_after_running(self):
        r = Routine(name="a", command="echo hi", at="09:00")
        ran = time.mktime((2026, 12, 13, 9, 0, 2, 0, 0, -1))
        r.last_run = ran
        nxt = r.next_run(ran + 60)
        self.assertAlmostEqual(nxt - ran, 86400 - 2, delta=2)

    def test_every_waits_a_full_interval(self):
        now = time.time()
        r = Routine(name="a", command="echo hi", every=600)
        self.assertAlmostEqual(r.next_run(now) - now, 600, delta=1)
        self.assertFalse(r.due(now))

        r.last_run = now - 601
        self.assertTrue(r.due(now))

    def test_disabled_is_never_due(self):
        r = Routine(name="a", command="echo hi", every=60)
        r.last_run = time.time() - 999
        r.enabled = False
        self.assertFalse(r.due())


class TestStore(Base):
    def test_add_get_remove(self):
        r = self.store.add(None, "projects health", at="09:00")
        self.assertEqual(r.name, "projects-health")
        self.assertEqual(self.store.get("PROJECTS-HEALTH").name, "projects-health")
        self.assertEqual(len(self.store.all()), 1)
        self.store.remove("projects-health")
        self.assertEqual(self.store.all(), [])

    def test_duplicate_name_rejected(self):
        self.store.add("daily", "echo a", at="09:00")
        with self.assertRaises(ValueError):
            self.store.add("daily", "echo b", at="10:00")

    def test_empty_command_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add("x", "   ", at="09:00")

    def test_survives_reload(self):
        self.store.add("daily", "projects health", at="09:00")
        again = RoutineStore()
        r = again.get("daily")
        self.assertIsNotNone(r)
        self.assertEqual(r.at, "09:00")
        self.assertEqual(r.command, "projects health")

    def test_broken_json_is_ignored(self):
        Path(cfg.get("routines_file")).write_text("{not json", encoding="utf-8")
        store = RoutineStore()
        self.assertEqual(store.all(), [])

    def test_mark_records_result(self):
        self.store.add("daily", "echo hi", at="09:00")
        self.store.mark("daily", Result.success("salam"))
        r = self.store.get("daily")
        self.assertEqual(r.runs, 1)
        self.assertTrue(r.last_ok)
        self.assertGreater(r.last_run, 0)
        self.assertIn("salam", r.last_output)

    def test_list_of_dicts_is_accepted(self):
        p = Path(cfg.get("routines_file"))
        p.write_text(json.dumps({"routines": [
            {"name": "one", "command": "echo 1", "at": "09:00"},
            {"name": "bad", "command": "echo 2"},
        ]}), encoding="utf-8")
        store = RoutineStore()
        self.assertEqual([r.name for r in store.all()], ["one"])


class TestRun(Base):
    def test_routine_runs_through_brain(self):
        r = self.store.add("echo-test", "echo salam", every=60)
        res = run_routine(r)
        self.assertTrue(res.ok, res.error)
        self.assertIn("salam", res.output)

    def test_unreadable_command_fails_cleanly(self):
        r = self.store.add("junk", "zzz qqq xxx", every=60)
        res = run_routine(r)
        self.assertFalse(res.ok)

    def test_dangerous_step_is_cancelled_without_a_human(self):
        """Background mein poochhne wala koi nahi — dangerous step nahi chalna chahiye."""
        target = self.ws / "important.txt"
        target.write_text("mat mitana", encoding="utf-8")
        r = self.store.add("danger", f'delete_file path="{target}"', every=60)
        res = run_routine(r)
        self.assertFalse(res.ok)
        self.assertTrue(target.exists(), "routine ne bina poochhe file delete kar di")

    def test_run_due_only_runs_due_ones(self):
        now = time.time()
        due = self.store.add("due", "echo abhi", every=60)
        due.last_run = now - 120
        later = self.store.add("later", "echo baad", every=3600)
        later.last_run = now
        self.store.save()

        ran = run_due(now=now, store=self.store)
        self.assertEqual([r.name for r, _ in ran], ["due"])
        self.assertEqual(self.store.get("due").runs, 1)
        self.assertEqual(self.store.get("later").runs, 0)

    def test_second_store_sees_a_routine_added_elsewhere(self):
        """Scheduler apna store rakhta hai — naya routine usay bhi dikhna chahiye."""
        self.store.add("daily", "echo hi", at="09:00")
        other = RoutineStore()
        self.assertEqual([r.name for r in other.all()], ["daily"])
        self.store.remove("daily")
        self.assertEqual(other.all(), [])

    def test_scheduler_tick_calls_back(self):
        now = time.time()
        r = self.store.add("due", "echo abhi", every=60)
        r.last_run = now - 120
        self.store.save()

        seen = []
        sched = Scheduler(on_result=lambda r, res: seen.append((r.name, res.ok)), store=self.store)
        ran = sched.tick(now=now)
        self.assertEqual(len(ran), 1)
        self.assertEqual(seen, [("due", True)])

    def test_scheduler_callback_error_does_not_break_tick(self):
        now = time.time()
        r = self.store.add("due", "echo abhi", every=60)
        r.last_run = now - 120
        self.store.save()

        def boom(r, res):
            raise RuntimeError("boom")

        sched = Scheduler(on_result=boom, store=self.store)
        with self.assertLogs("jarvis.routines", level="ERROR"):
            self.assertEqual(len(sched.tick(now=now)), 1)


class TestPhrases(Base):
    def setUp(self):
        super().setUp()
        self.brain = RuleBrain()

    def decide(self, text):
        a = self.brain.decide(text)
        self.assertIsNotNone(a, text)
        return a

    def test_daily_phrase(self):
        a = self.decide("har roz 9 baje projects health")
        self.assertEqual(a.tool, "routine_add")
        self.assertEqual(a.args["at"], "09:00")
        self.assertEqual(a.args["command"], "projects health")

    def test_daily_with_minutes(self):
        a = self.decide("har roz 9:30 baje git status")
        self.assertEqual(a.args["at"], "09:30")

    def test_every_minutes(self):
        a = self.decide("har 30 minute projects health")
        self.assertEqual(a.args["every"], 1800)

    def test_every_hours(self):
        a = self.decide("har 2 ghante memory")
        self.assertEqual(a.args["every"], 7200)

    def test_list_phrase(self):
        self.assertEqual(self.decide("routines dikhao").tool, "routine_list")
        self.assertEqual(self.decide("routine list").tool, "routine_list")

    def test_run_and_remove_phrases(self):
        self.assertEqual(self.decide("routine chalao health").args["name"], "health")
        self.assertEqual(self.decide("routine hatao health").tool, "routine_remove")

    def test_plain_health_is_not_a_routine(self):
        self.assertEqual(self.decide("projects health").tool, "project_health")

    def test_end_to_end_phrase_creates_routine(self):
        from ui.cli import run_once

        res = run_once("har roz 9 baje projects health")
        self.assertTrue(res.ok, res.error)
        self.assertIsNotNone(RoutineStore().get("projects-health"))


if __name__ == "__main__":
    unittest.main()
