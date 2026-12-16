"""Step 14.2 tests: voice tuning (wake matcher, stats, audio analysis, spoken confirm, calibration)."""
from __future__ import annotations

import json
import queue
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from brain.buddy_gate import BuddyGate
from core.config import DEFAULTS, cfg
from core.models import Result, Risk
from voice import audio, calibrate, confirm, wake
from voice.wake import VoiceStats, WakeMatcher, normalize, voice_config


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        for k, sub in (("log_dir", "logs"), ("data_dir", "mem"), ("backup_dir", "bak")):
            cfg.set(k, str(self.tmp / sub))
        cfg.set("allowed_paths", [str(self.tmp)])
        cfg.set("voice", {
            "wake_aliases": ["buddy", "badi", "body", "buddi"],
            "wake_threshold": 0.55, "confirm_below_threshold": 0.35,
            "spoken_confirm": False, "push_to_talk": False,
            "stats_file": str(self.tmp / "voice_stats.json"),
            "tuning_file": str(self.tmp / "mic_tuning.json"),
            "phrase_log_size": 20, "confirm_timeout": 8.0,
        })

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class ConfigTests(Base):
    def test_defaults_in_config(self):
        self.assertIn("voice", DEFAULTS)
        self.assertEqual(DEFAULTS["voice"]["wake_threshold"], 0.55)
        self.assertIs(DEFAULTS["voice"]["spoken_confirm"], False)
        self.assertIs(DEFAULTS["voice"]["push_to_talk"], False)

    def test_voice_config_reads_cfg(self):
        vc = voice_config()
        self.assertEqual(vc["wake_aliases"], ["buddy", "badi", "body", "buddi"])
        self.assertFalse(vc["spoken_confirm"])

    def test_voice_config_clamps(self):
        cfg.set("voice", {"wake_threshold": 5, "confirm_below_threshold": 3, "phrase_log_size": 999})
        vc = voice_config()
        self.assertLessEqual(vc["wake_threshold"], 0.99)
        self.assertLessEqual(vc["confirm_below_threshold"], vc["wake_threshold"])
        self.assertEqual(vc["phrase_log_size"], 200)

    def test_voice_config_aliases_string(self):
        cfg.set("voice", {"wake_aliases": "jarvis, buddy ,, badi"})
        self.assertEqual(voice_config()["wake_aliases"], ["jarvis", "buddy", "badi"])

    def test_voice_config_empty_aliases_fallback(self):
        cfg.set("voice", {"wake_aliases": []})
        self.assertEqual(voice_config()["wake_aliases"], ["buddy"])

    def test_voice_config_garbage_types(self):
        cfg.set("voice", {"wake_threshold": "abc", "confirm_below_threshold": "x"})
        vc = voice_config()
        self.assertEqual((vc["wake_threshold"], vc["confirm_below_threshold"]), (0.55, 0.35))

    def test_normalize(self):
        self.assertEqual(normalize("  Hey, BUDDY!!  "), "hey buddy")
        self.assertEqual(normalize("badi-project"), "badi project")


class WakeMatchTests(unittest.TestCase):
    def setUp(self):
        self.m = WakeMatcher(["buddy", "badi", "body", "buddi"], 0.55, 0.35)

    def test_exact_start(self):
        self.assertEqual(self.m.match("buddy")[:2], ("buddy", 1.0))
        alias, score, rest = self.m.match("buddy projects dikhao")
        self.assertEqual((alias, rest), ("buddy", "projects dikhao"))

    def test_alias_exact(self):
        self.assertEqual(self.m.match("badi projects dikhao")[0], "badi")
        self.assertEqual(self.m.match("body")[0], "body")

    def test_lead_words(self):
        alias, score, rest = self.m.match("hey buddy projects dikhao")
        self.assertEqual((alias, score, rest), ("buddy", 1.0, "projects dikhao"))
        self.assertEqual(self.m.match("ok buddy")[0], "buddy")
        self.assertEqual(self.m.match("okay badi kholo")[0], "badi")

    def test_case_and_punctuation(self):
        self.assertEqual(self.m.match("BUDDY, projects!")[0], "buddy")
        self.assertEqual(self.m.match("buddy, projects!")[2], "projects")

    def test_fuzzy_typo(self):
        alias, score, rest = self.m.match("budd projects dikhao")
        self.assertEqual(alias, "buddy")
        self.assertLess(score, 1.0)
        self.assertEqual(rest, "projects dikhao")

    def test_no_match(self):
        self.assertEqual(self.m.match("projects dikhao"), ("", 0.0, ""))
        self.assertEqual(self.m.match(""), ("", 0.0, ""))
        self.assertEqual(self.m.match("   !!! "), ("", 0.0, ""))

    def test_alias_not_at_start_ignored(self):
        self.assertEqual(self.m.match("projects buddy dikhao")[0], "")


class WakeJudgeTests(unittest.TestCase):
    def setUp(self):
        self.m = WakeMatcher(["buddy", "badi"], 0.55, 0.35)

    def test_high_conf_wake(self):
        r = self.m.judge("buddy projects", 0.9)
        self.assertEqual((r.kind, r.alias, r.rest), ("wake", "buddy", "projects"))

    def test_threshold_boundary_wake(self):
        self.assertEqual(self.m.judge("buddy", 0.55).kind, "wake")

    def test_below_threshold_confirm(self):
        r = self.m.judge("badi", 0.42)
        self.assertEqual((r.kind, r.alias), ("confirm", "badi"))
        self.assertIn("samjha jaye", r.message)

    def test_below_confirm_threshold_ignore(self):
        r = self.m.judge("buddy", 0.2)
        self.assertEqual(r.kind, "ignore")

    def test_unknown_confidence_treated_as_high(self):
        self.assertEqual(self.m.judge("buddy", -1.0).kind, "wake")

    def test_no_alias_ignored_even_high_conf(self):
        self.assertEqual(self.m.judge("projects dikhao", 0.99).kind, "ignore")

    def test_custom_thresholds(self):
        m = WakeMatcher(["buddy"], 0.8, 0.6)
        self.assertEqual(m.judge("buddy", 0.7).kind, "confirm")
        self.assertEqual(m.judge("buddy", 0.5).kind, "ignore")

    def test_to_gate_text(self):
        r = self.m.judge("badi projects dikhao", 0.9)
        self.assertEqual(self.m.to_gate_text(r), "buddy projects dikhao")
        self.assertEqual(self.m.to_gate_text(self.m.judge("badi", 0.9)), "buddy")

    def test_gate_text_works_with_buddy_gate(self):
        r = self.m.judge("badi projects dikhao", 0.9)
        turn = BuddyGate("buddy").feed(self.m.to_gate_text(r))
        self.assertEqual((turn.kind, turn.command), ("run", "projects dikhao"))

    def test_from_config(self):
        m = WakeMatcher.from_config()
        self.assertEqual(m.wake_threshold, 0.55)
        self.assertIn("badi", m.aliases)


class VoiceStatsTests(Base):
    def test_missing_file_empty(self):
        st = VoiceStats(self.tmp / "nope.json")
        self.assertEqual(st.totals(), {"heard": 0, "wake": 0, "confirm": 0, "ignored": 0})
        self.assertEqual(st.recent(), [])
        self.assertEqual(st.hits(), {})

    def test_record_updates(self):
        st = VoiceStats()
        st.record("buddy", 0.9, "wake", "buddy", now=100)
        st.record("badi", 0.8, "wake", "badi", now=101)
        st.record("badi", 0.4, "confirm", "badi", now=102)
        st.record("xyz", 0.1, "ignored", "", now=103)
        self.assertEqual(st.totals(), {"heard": 4, "wake": 2, "confirm": 1, "ignored": 1})
        self.assertEqual(st.hits(), {"buddy": 1, "badi": 1})
        self.assertEqual(len(st.recent(2)), 2)
        self.assertEqual(st.recent(2)[-1]["kind"], "ignored")

    def test_recent_order_and_fields(self):
        st = VoiceStats()
        for i in range(3):
            st.record(f"buddy {i}", 0.5 + i / 10, "wake", "buddy", now=10 + i)
        rec = st.recent(5)
        self.assertEqual([r["text"] for r in rec], ["buddy 0", "buddy 1", "buddy 2"])
        self.assertEqual(rec[0]["at"], 10)

    def test_trim_to_log_size(self):
        cfg.set("voice", {**voice_config(), "phrase_log_size": 3})
        st = VoiceStats()
        for i in range(6):
            st.record(f"buddy {i}", 0.9, "wake", "buddy")
        self.assertEqual(len(st.recent(10)), 3)
        self.assertEqual(st.recent(10)[-1]["text"], "buddy 5")

    def test_redacts_secret_in_phrase(self):
        st = VoiceStats()
        st.record("buddy mera token=abcdef123456 hai", 0.9, "wake", "buddy")
        stored = st.recent(1)[0]["text"]
        self.assertNotIn("abcdef123456", stored)

    def test_corrupt_file_empty(self):
        Path(voice_config()["stats_file"]).write_text("{bad", encoding="utf-8")
        self.assertEqual(VoiceStats().totals()["heard"], 0)

    def test_wrong_shape_file_empty(self):
        Path(voice_config()["stats_file"]).write_text('{"aliases": [1], "phrases": "x"}', encoding="utf-8")
        st = VoiceStats()
        self.assertEqual(st.hits(), {})
        self.assertEqual(st.recent(), [])

    def test_reset(self):
        st = VoiceStats()
        st.record("buddy", 0.9, "wake", "buddy")
        st.reset()
        self.assertEqual(st.totals()["heard"], 0)

    def test_path_from_cfg(self):
        self.assertEqual(VoiceStats().path, self.tmp / "voice_stats.json")


class AudioPureTests(unittest.TestCase):
    def test_silence(self):
        st = audio.pcm_stats(b"\x00\x00" * 800)
        self.assertEqual((st["samples"], st["peak"], st["dbfs"]), (800, 0, -90.0))
        self.assertFalse(st["clipped"])

    def test_tone_level(self):
        st = audio.pcm_stats((1000).to_bytes(2, "little", signed=True) * 400)
        self.assertEqual(st["peak"], 1000)
        self.assertAlmostEqual(st["dbfs"], -30.3, delta=0.2)
        self.assertFalse(st["clipped"])

    def test_clipping_detected(self):
        loud = (32767).to_bytes(2, "little", signed=True) * 100 + b"\x00\x00" * 100
        st = audio.pcm_stats(loud)
        self.assertTrue(st["clipped"])
        self.assertGreater(st["clip_ratio"], 0.4)

    def test_empty_and_odd_bytes(self):
        self.assertEqual(audio.pcm_stats(b"")["samples"], 0)
        self.assertEqual(audio.pcm_stats(b"\x01")["samples"], 0)

    def test_seconds(self):
        self.assertAlmostEqual(audio.pcm_stats(b"\x00\x00" * 16000)["seconds"], 1.0)

    def test_dbfs_floor(self):
        self.assertEqual(audio.dbfs(0), -90.0)
        self.assertEqual(audio.dbfs(32768), 0.0)

    def test_meter_line_bounds(self):
        self.assertTrue(audio.meter_line(0).startswith("[" + "#" * 24 + "]"))
        self.assertTrue(audio.meter_line(-90).startswith("[" + "." * 24 + "]"))
        half = audio.meter_line(-30, width=20)
        self.assertEqual(half.count("#"), 10)
        self.assertIn("dBFS", half)


class AudioAnalyzeTests(unittest.TestCase):
    def _frame(self, db, clip=0.0):
        return {"dbfs": db, "clip_ratio": clip, "samples": 100}

    def test_quiet_room(self):
        an = audio.analyze([self._frame(-55), self._frame(-20)])
        self.assertTrue(an["ok"])
        self.assertEqual(an["ambient_db"], -55)
        self.assertEqual(an["peak_db"], -20)
        self.assertEqual(an["recommended_threshold"], 0.55)
        self.assertEqual(an["advice"], [])
        self.assertFalse(an["clipping"])

    def test_light_noise(self):
        an = audio.analyze([self._frame(-36)])
        self.assertEqual(an["recommended_threshold"], 0.65)
        self.assertTrue(an["advice"])

    def test_noisy_room(self):
        an = audio.analyze([self._frame(-25), self._frame(-10)])
        self.assertEqual(an["recommended_threshold"], 0.75)
        self.assertIn("shor", an["advice"][0].lower())

    def test_low_peak_advice(self):
        an = audio.analyze([self._frame(-60), self._frame(-50)])
        self.assertTrue(any("dheemi" in a for a in an["advice"]))

    def test_clipping_advice(self):
        an = audio.analyze([self._frame(-50), self._frame(-2, 0.2)])
        self.assertTrue(an["clipping"])
        self.assertTrue(any("Clipping" in a for a in an["advice"]))

    def test_empty_frames(self):
        self.assertFalse(audio.analyze([])["ok"])
        self.assertFalse(audio.analyze([{"samples": 0}])["ok"])

    def test_recommended_confirm(self):
        an = audio.analyze([self._frame(-55)])
        self.assertEqual(an["recommended_confirm"], 0.35)


class AudioMeasureTests(unittest.TestCase):
    def test_measure_ok(self):
        pcm = (1000).to_bytes(2, "little", signed=True) * 800
        res = audio.measure(1.0, capture=lambda s, r, d: (pcm, ""))
        self.assertTrue(res["ok"])
        self.assertEqual(res["stats"]["samples"], 800)

    def test_measure_error(self):
        res = audio.measure(1.0, capture=lambda s, r, d: (b"", "koi mic nahi"))
        self.assertFalse(res["ok"])
        self.assertIn("mic", res["error"])

    def test_measure_empty_pcm(self):
        res = audio.measure(1.0, capture=lambda s, r, d: (b"", ""))
        self.assertFalse(res["ok"])
        self.assertIn("audio nahi", res["error"])

    def test_measure_capture_raises(self):
        def boom(*a):
            raise OSError("driver")

        res = audio.measure(1.0, capture=boom)
        self.assertFalse(res["ok"])
        self.assertIn("OSError", res["error"])

    def test_live_meter(self):
        lines: list[str] = []
        pcm = (500).to_bytes(2, "little", signed=True) * 100
        res = audio.live_meter(0.6, capture=lambda s, r, d: (pcm, ""), out=lines.append)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["frames"]), 3)
        self.assertEqual(len(lines), 3)
        self.assertTrue(all("dBFS" in ln for ln in lines))

    def test_live_meter_error(self):
        res = audio.live_meter(0.4, capture=lambda s, r, d: (b"", "mic band"), out=lambda s: None)
        self.assertFalse(res["ok"])
        self.assertIn("mic band", res["error"])

    def test_live_meter_capture_raises(self):
        def boom(*a):
            raise RuntimeError("x")

        res = audio.live_meter(0.2, capture=boom, out=lambda s: None)
        self.assertFalse(res["ok"])


class ParseYesNoTests(unittest.TestCase):
    def test_yes_words(self):
        for w in ("haan", "han", "haan ji", "yes", "Yeah", "bilkul", "theek hai", "karo", "ok", "ji haan", "haan karo"):
            self.assertEqual(confirm.parse_yes_no(w), "yes", w)

    def test_no_words(self):
        for w in ("nahi", "nahin", "na", "no", "cancel", "ruko", "mat karo", "rehne do", "band karo", "stop"):
            self.assertEqual(confirm.parse_yes_no(w), "no", w)

    def test_unknown_and_mixed(self):
        for w in ("", "   ", "kya", "haan nahi", "maybe", "projects dikhao", "1 2 3 4"):
            self.assertEqual(confirm.parse_yes_no(w), "", w)

    def test_punctuation(self):
        self.assertEqual(confirm.parse_yes_no("Haan!"), "yes")
        self.assertEqual(confirm.parse_yes_no("nahi."), "no")


class SpokenConfirmTests(unittest.TestCase):
    def _run(self, payloads, timeout=8.0, ask_ok=True):
        clock = {"t": 0.0}
        asked: list[str] = []

        def ask(q):
            if not ask_ok:
                raise RuntimeError("tts fail")
            asked.append(q)

        def listen(sec):
            clock["t"] += 1.0
            if not payloads:
                return "TIMEOUT"
            p = payloads.pop(0)
            if isinstance(p, Exception):
                raise p
            return p

        ok, why = confirm.confirm_by_voice(ask, listen, timeout=timeout, clock=lambda: clock["t"])
        return ok, why, asked

    def test_yes(self):
        ok, why, asked = self._run(["HEARD 0.9\thaan"])
        self.assertTrue(ok)
        self.assertIn("haan", why)
        self.assertEqual(asked[0], "Haan ya nahi?")

    def test_no(self):
        ok, why, _ = self._run(["HEARD 0.9\tnahi"])
        self.assertFalse(ok)
        self.assertIn("nahi", why)

    def test_timeout_is_deny(self):
        ok, why, _ = self._run(["TIMEOUT", "TIMEOUT", "TIMEOUT"], timeout=3.0)
        self.assertFalse(ok)
        self.assertIn("timeout", why)

    def test_mic_error_is_deny(self):
        ok, why, _ = self._run(["ERR ear hung"])
        self.assertFalse(ok)
        self.assertIn("mic error", why)

    def test_unknown_then_yes(self):
        ok, why, asked = self._run(["HEARD 0.8\tprojects dikhao", "HEARD 0.9\thaan"])
        self.assertTrue(ok)
        self.assertGreaterEqual(len(asked), 2)

    def test_garbage_only_is_deny(self):
        ok, why, _ = self._run(["HEARD 0.8\tkya haal hai"] * 3, timeout=3.0)
        self.assertFalse(ok)
        self.assertIn("timeout", why)

    def test_listen_raises_deny(self):
        ok, why, _ = self._run([RuntimeError("boom")])
        self.assertFalse(ok)
        self.assertIn("mic error", why)

    def test_ask_raises_deny(self):
        ok, why, _ = self._run(["HEARD 0.9\thaan"], ask_ok=False)
        self.assertFalse(ok)
        self.assertIn("bol nahi saka", why)

    def test_sensitive_window_denies(self):
        ok, why = confirm.spoken_confirm_allowed("Login - Chrome", "chrome.exe")
        self.assertFalse(ok)
        self.assertIn("sensitive window", why)
        ok2, why2 = confirm.spoken_confirm_allowed("main.py - Visual Studio Code", "Code.exe")
        self.assertTrue(ok2)
        self.assertEqual(why2, "")

    def test_foreground_sensitive(self):
        from core import win32

        fake = mock.Mock(hwnd=1, title="KeePass", process="KeePass.exe")
        with mock.patch.object(win32, "foreground_window", return_value=1), \
                mock.patch.object(win32, "describe_window", return_value=fake):
            self.assertIn("keepass", confirm.foreground_sensitive())
        with mock.patch.object(win32, "foreground_window", return_value=0):
            self.assertEqual(confirm.foreground_sensitive(), "")


class CalibrateTests(Base):
    def _fake_measure(self, db=-50.0, clip=0.0, ok=True):
        calls = []

        def fn(seconds):
            calls.append(seconds)
            if not ok:
                return {"ok": False, "error": "no mic", "stats": None}
            return {"ok": True, "error": "", "stats": {"samples": 1600, "dbfs": db, "clip_ratio": clip,
                                                        "rms": 10, "peak": 100}}

        fn.calls = calls
        return fn

    def test_suggest_threshold_cases(self):
        quiet = {"recommended_threshold": 0.55}
        noisy = {"recommended_threshold": 0.75}
        self.assertEqual(calibrate.suggest_threshold(quiet, []), 0.55)
        self.assertEqual(calibrate.suggest_threshold(quiet, [0.9, 0.8]), 0.55)
        self.assertEqual(calibrate.suggest_threshold(quiet, [0.5]), 0.38)
        self.assertEqual(calibrate.suggest_threshold(noisy, [0.9]), 0.78)
        self.assertEqual(calibrate.suggest_threshold(noisy, [0.5]), 0.75)
        self.assertEqual(calibrate.suggest_threshold(quiet, [0.2]), 0.3)

    def test_build_proposal(self):
        an = audio.analyze([{"dbfs": -55, "clip_ratio": 0, "samples": 10}, {"dbfs": -20, "clip_ratio": 0, "samples": 10}])
        heard = [{"text": "buddy", "conf": 0.9, "kind": "wake", "alias": "buddy"},
                 {"text": "badi", "conf": 0.7, "kind": "wake", "alias": "badi"},
                 {"text": "buddy", "conf": 0.45, "kind": "confirm", "alias": "buddy"}]
        pr = calibrate.build_proposal(an, heard, ["buddy"])
        self.assertEqual(pr["hits"], {"buddy": 1, "badi": 1})
        sug = pr["suggested"]
        self.assertEqual(sug["wake_aliases"], ["buddy", "badi"])
        self.assertEqual(sug["wake_threshold"], 0.55)
        self.assertEqual(sug["confirm_below_threshold"], 0.35)
        self.assertIs(sug["spoken_confirm"], True)
        self.assertEqual(pr["config_lines"], {"voice": sug})
        self.assertEqual(json.loads(calibrate.config_text(pr)), {"voice": sug})

    def test_build_proposal_no_heard(self):
        an = audio.analyze([{"dbfs": -30, "clip_ratio": 0, "samples": 10}])
        pr = calibrate.build_proposal(an, [], ["buddy", "badi"])
        self.assertEqual(pr["suggested"]["wake_aliases"], ["buddy", "badi"])
        self.assertEqual(pr["suggested"]["wake_threshold"], 0.65)

    def test_run_calibration_writes_proposal(self):
        ear = mock.Mock()
        ear.command.side_effect = ["HEARD 0.92\tbuddy", "HEARD 0.81\tbadi", "HEARD 0.88\tbuddy"]
        lines: list[str] = []
        recs: list[tuple] = []
        pr = calibrate.run_calibration(
            ear, self._fake_measure(-55), say=lines.append,
            record=lambda t, c, k, a: recs.append((t, c, k, a)), timeout=5)
        p = Path(voice_config()["tuning_file"])
        self.assertTrue(p.exists())
        saved = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(saved["suggested"], pr["suggested"])
        self.assertEqual(len(recs), 3)
        self.assertEqual(ear.command.call_count, 3)
        self.assertTrue(any("Proposal" in ln for ln in lines))
        self.assertEqual(pr["written_to"], str(p))
        # config khud nahi badla
        self.assertFalse(voice_config()["spoken_confirm"])

    def test_run_calibration_timeout_and_error(self):
        ear = mock.Mock()
        ear.command.side_effect = ["TIMEOUT", "ERR ear hung"]
        lines: list[str] = []
        pr = calibrate.run_calibration(ear, self._fake_measure(-55), say=lines.append,
                                       write=False, timeout=1)
        self.assertNotIn("written_to", pr)
        self.assertFalse(Path(voice_config()["tuning_file"]).exists())
        self.assertEqual(ear.command.call_count, 2)
        self.assertTrue(any("timeout" in ln for ln in lines))
        self.assertTrue(any("error" in ln.lower() for ln in lines))

    def test_run_calibration_measure_failure(self):
        ear = mock.Mock()
        ear.command.side_effect = ["HEARD 0.9\tbuddy", "HEARD 0.9\tbuddy", "HEARD 0.9\tbuddy"]
        lines: list[str] = []
        pr = calibrate.run_calibration(ear, self._fake_measure(ok=False), say=lines.append, write=False)
        self.assertTrue(any("level measure nahi hua" in ln for ln in lines))
        self.assertEqual(pr["suggested"]["wake_aliases"], ["buddy"])

    def test_run_calibration_clipping_line(self):
        ear = mock.Mock()
        ear.command.side_effect = ["HEARD 0.9\tbuddy"] * 3
        lines: list[str] = []
        calibrate.run_calibration(ear, self._fake_measure(-50, clip=0.2), say=lines.append, write=False)
        self.assertTrue(any("CLIPPING" in ln for ln in lines))

    def test_record_to_stats_helper(self):
        st = VoiceStats()
        calibrate.record_to_stats("buddy", 0.9, "wake", "buddy", st)
        self.assertEqual(st.totals()["wake"], 1)

    def test_tuning_path_from_cfg(self):
        self.assertEqual(calibrate.tuning_path(), self.tmp / "mic_tuning.json")


class DoctorVoiceSectionTests(Base):
    def test_default_rows(self):
        from ui import doctor

        rows = doctor.voice_section()
        text = "\n".join(f"{lab}: {det}" for _, lab, det in rows)
        self.assertIn("buddy, badi, body, buddi", text)
        self.assertIn("threshold 0.55", text)
        self.assertIn("off", text)
        self.assertIn("koi proposal nahi", text)

    def test_rows_reflect_config_and_files(self):
        from ui import doctor

        cfg.set("voice", {**voice_config(), "spoken_confirm": True, "push_to_talk": True})
        st = VoiceStats()
        st.record("buddy", 0.9, "wake", "buddy")
        Path(voice_config()["tuning_file"]).write_text("{}", encoding="utf-8")
        rows = doctor.voice_section()
        text = "\n".join(f"{lab}: {det}" for _, lab, det in rows)
        self.assertIn("on — timeout", text)
        self.assertIn("push_to_talk_hotkey", text.replace("ctrl+alt+space", "push_to_talk_hotkey"))
        self.assertIn("1 heard, 1 wake", text)
        self.assertIn("proposal maujood", text)


class LocalEarCmdTests(unittest.TestCase):
    def _ear(self, replies):
        from voice.local_ear import LocalEar

        ear = LocalEar()
        seen: list[str] = []

        def fake(cmd, timeout=25):
            seen.append(cmd)
            return replies.pop(0) if replies else "OK"

        ear.command = fake  # type: ignore[method-assign]
        return ear, seen

    def test_say_ok(self):
        ear, seen = self._ear(["OK"])
        self.assertEqual(ear.say("Haan ya nahi?"), (True, ""))
        self.assertEqual(seen, ["SAY Haan ya nahi?"])

    def test_say_empty_noop(self):
        ear, seen = self._ear([])
        self.assertEqual(ear.say("   "), (True, ""))
        self.assertEqual(seen, [])

    def test_say_error(self):
        ear, _ = self._ear(["ERR tts fail"])
        ok, err = ear.say("hi")
        self.assertFalse(ok)
        self.assertIn("tts fail", err)

    def test_set_aliases(self):
        ear, seen = self._ear(["OK"])
        self.assertEqual(ear.set_aliases(["buddy", "badi"]), (True, ""))
        self.assertEqual(seen, ["ALIASES buddy|badi"])

    def test_set_aliases_sanitizes_and_empty(self):
        ear, seen = self._ear(["OK"])
        ear.set_aliases(["a|b", "  ", "c"])
        self.assertEqual(seen, ["ALIASES a b|c"])
        self.assertFalse(ear.set_aliases([])[0])
        self.assertEqual(len(seen), 1)


class FakeService:
    """BuddyService ke voice parts bina Tk/ear ke."""

    def _make(self, voice_over=None, confirm_payload=None):
        from ui.service import BuddyService

        if voice_over:
            cfg.set("voice", {**voice_config(), **voice_over})
        svc = object.__new__(BuddyService)
        svc.gate = BuddyGate("buddy")
        svc.listening = True
        svc.mic_ok = False
        svc.dry = False
        svc._ear = None
        svc._modes = queue.Queue()
        svc._inbox = queue.Queue()
        svc._routines = queue.Queue()
        svc._confirm_q = queue.Queue()
        svc._wake = WakeMatcher.from_config()
        svc._stats = VoiceStats()
        svc._wake_text = None
        svc._pending_wake = None
        svc._pending_q = ""
        svc._ptt = None
        svc._gen = 0
        return svc


class ServiceVoiceTests(Base):
    def test_wake_alias_normalized_for_gate(self):
        svc = FakeService()._make()
        self.assertIsNone(svc._judge_mic("badi projects dikhao", 0.9))
        self.assertEqual(svc._wake_text, "buddy projects dikhao")
        self.assertEqual(svc._stats.totals()["wake"], 1)

    def test_confirm_did_you_mean_yes(self):
        svc = FakeService()._make()
        lines = svc._judge_mic("badi", 0.42)
        self.assertTrue(lines and "samjha jaye" in lines[0])
        self.assertIsNotNone(svc._pending_wake)
        out = svc.handle_text("haan", src="mic", conf=0.9)
        self.assertEqual(out, ["Haan. Kaam bolo."])
        self.assertTrue(svc.gate.armed)
        self.assertIsNone(svc._pending_wake)

    def test_confirm_did_you_mean_no(self):
        svc = FakeService()._make()
        svc._judge_mic("badi", 0.42)
        out = svc.handle_text("nahi", src="mic", conf=0.9)
        self.assertIn("cancel", out[0].lower())
        self.assertFalse(svc.gate.armed)

    def test_low_conf_ignored(self):
        svc = FakeService()._make()
        self.assertEqual(svc._judge_mic("buddy", 0.2), [])
        self.assertEqual(svc._stats.totals()["ignored"], 1)

    def test_wake_then_dispatch_uses_gate_text(self):
        svc = FakeService()._make()
        with mock.patch("ui.service.run_once", return_value=Result.success("ok")) as ro:
            out = svc.handle_text("badi echo salam", src="mic", conf=0.9)
        self.assertTrue(any("ok" in ln for ln in out))
        ro.assert_called_once()
        self.assertEqual(ro.call_args[0][0], "echo salam")

    def test_keyboard_path_skips_matcher(self):
        svc = FakeService()._make()
        with mock.patch("ui.service.run_once", return_value=Result.success("ok")):
            out = svc.handle_text("buddy echo hi", src="kb")
        self.assertTrue(out)
        self.assertEqual(svc._stats.totals()["heard"], 0)

    def test_voice_confirm_sensitive_window_denies(self):
        svc = FakeService()._make({"spoken_confirm": True})
        svc.mic_ok = True
        svc._ear = mock.Mock()
        tool = mock.Mock(name="t")
        tool.name = "git_push"
        with mock.patch("voice.confirm.foreground_sensitive", return_value="*login*"):
            self.assertFalse(svc._voice_confirm(tool, {}, Risk.DANGEROUS))
        self.assertTrue(svc._modes.empty())

    def test_voice_confirm_no_mic_denies(self):
        svc = FakeService()._make({"spoken_confirm": True})
        tool = mock.Mock()
        tool.name = "git_push"
        with mock.patch("voice.confirm.foreground_sensitive", return_value=""):
            self.assertFalse(svc._voice_confirm(tool, {}, Risk.DANGEROUS))

    def test_voice_confirm_yes_and_no(self):
        tool = mock.Mock()
        tool.name = "git_push"
        with mock.patch("voice.confirm.foreground_sensitive", return_value=""):
            for payload, want in (("HEARD 0.9\thaan", True), ("HEARD 0.9\tnahi", False),
                                  ("", False), ("TIMEOUT", False), ("ERR x", False)):
                svc = FakeService()._make({"spoken_confirm": True})
                svc.mic_ok = True
                svc._ear = mock.Mock()
                # mic thread payload "CONFIRM" mode put hone ke BAAD deta hai
                real_put = svc._modes.put

                def put(mode, _p=payload, _real=real_put, _svc=svc):
                    _real(mode)
                    if mode == "CONFIRM":
                        _svc._confirm_q.put(_p)

                svc._modes.put = put
                got = svc._voice_confirm(tool, {}, Risk.DANGEROUS)
                self.assertEqual(got, want, payload)
                self.assertEqual(svc._modes.get_nowait(), "CONFIRM")

    def test_voice_confirm_drains_stale_payload(self):
        tool = mock.Mock()
        tool.name = "git_push"
        svc = FakeService()._make({"spoken_confirm": True})
        svc.mic_ok = True
        svc._ear = mock.Mock()
        svc._confirm_q.put("HEARD 0.9\thaan")  # purana "haan" abhi ka jawab nahi ban sakta
        real_put = svc._modes.put

        def put(mode):
            real_put(mode)
            if mode == "CONFIRM":
                svc._confirm_q.put("HEARD 0.9\tnahi")

        svc._modes.put = put
        with mock.patch("voice.confirm.foreground_sensitive", return_value=""):
            self.assertFalse(svc._voice_confirm(tool, {}, Risk.DANGEROUS))

    def test_dispatch_uses_voice_confirm_for_mic_when_enabled(self):
        svc = FakeService()._make({"spoken_confirm": True})
        sentinel = object()
        with mock.patch("ui.service.run_once", return_value=Result.success("ok")) as ro:
            svc._dispatch("git status", sentinel, src="mic")
            self.assertEqual(ro.call_args.kwargs["confirm"], svc._voice_confirm)
            svc._dispatch("git status", sentinel, src="kb")
            self.assertIs(ro.call_args.kwargs["confirm"], sentinel)

    def test_dispatch_keeps_confirm_when_spoken_off(self):
        svc = FakeService()._make({"spoken_confirm": False})
        sentinel = object()
        with mock.patch("ui.service.run_once", return_value=Result.success("ok")) as ro:
            svc._dispatch("git status", sentinel, src="mic")
            self.assertIs(ro.call_args.kwargs["confirm"], sentinel)


if __name__ == "__main__":
    unittest.main()
