"""Listening on/off. Mic audio stays on this machine."""
from __future__ import annotations

import queue
import threading

from brain.buddy_gate import BuddyGate
from core import registry
from core.allower import AllowWatcher
from core.approvals import ApprovalWatcher, KillSwitch
from core.config import cfg
from core.logger import setup_logging
from core.memory import safe_memory
from core.models import Result
from core.routines import Scheduler
from ui.cli import HELP, run_once
from voice.local_ear import LocalEar


def _tool_command(command: str) -> str:
    name, sep, rest = command.strip().partition(" ")
    return name.lower() + (sep + rest if sep else "")


def _result_text(res: Result) -> str:
    if res.ok:
        return res.output if res.output else "[OK]"
    lines = []
    if res.output:
        lines.append(res.output)
    lines.append(f"[ERR] {res.error}")
    return "\n".join(lines)


class BuddyService:
    def __init__(self) -> None:
        setup_logging()
        registry.discover()
        self.gate = BuddyGate("buddy")
        self.listening = False
        self.mic_ok = False
        self.dry = False
        self._ear: LocalEar | None = None
        self._modes: queue.Queue[str] = queue.Queue()
        self._inbox: queue.Queue[str] = queue.Queue()
        self._routines: queue.Queue[str] = queue.Queue()
        self._scheduler: Scheduler | None = None
        self._jobs = None
        self._watcher = None
        self._allower: AllowWatcher | None = None
        self._guard: ApprovalWatcher | None = None
        self._kill: KillSwitch | None = None
        self._index = None
        self._gen = 0
        # Phase 14.2: wake matcher, voice stats, push-to-talk, spoken confirm
        self._wake = None
        self._stats = None
        self._ptt = None
        self._wake_text: str | None = None
        self._pending_wake: dict | None = None
        self._pending_q = ""
        self._confirm_q: queue.Queue[str] = queue.Queue()

    def status(self) -> str:
        if not self.listening:
            return "Off"
        if self.gate.armed:
            return "Kaam sun raha hoon"
        if self.mic_ok:
            return "Standby — BUDDY kaho"
        return "On — mic nahi, type karo"

    def recap(self, limit: int = 3) -> list[str]:
        mem = safe_memory()
        if not mem:
            return []
        try:
            return mem.recap(limit)
        except Exception:
            return []

    def start(self) -> str:
        self.stop()
        self.listening = True
        self.gate.armed = False
        self._start_scheduler()
        self._start_jobs()
        self._start_watcher()
        self._start_allower()
        self._start_index()
        ear = LocalEar()
        ok, err = ear.start()
        self._ear = ear
        self.mic_ok = ok
        if not ok:
            ear.close()
            self._ear = None
            return err or "Mic start nahi hua"
        self._setup_voice(ear)
        self._gen += 1
        gen = self._gen
        threading.Thread(target=self._mic, args=(gen, ear), daemon=True).start()
        self._modes.put("WAKE")
        return ""

    def _setup_voice(self, ear: LocalEar) -> None:
        """Phase 14.2: wake aliases engine ko do, matcher/stats banao, push-to-talk laga do."""
        try:
            from voice.wake import VoiceStats, WakeMatcher, voice_config

            vc = voice_config()
            self._wake = WakeMatcher(vc["wake_aliases"], vc["wake_threshold"], vc["confirm_below_threshold"])
            self._stats = VoiceStats()
            ear.set_aliases(vc["wake_aliases"])
        except Exception as e:
            self._routines.put(f"Voice tuning setup fail: {type(e).__name__}: {e}")
        self._start_ptt()

    def _start_ptt(self) -> None:
        """Push-to-talk fallback: hotkey dabao -> wake word ke bagair agla phrase kaam."""
        try:
            from voice.wake import voice_config

            vc = voice_config()
            if not vc.get("push_to_talk") or not vc.get("push_to_talk_hotkey"):
                return
            from ui.hotkey import Hotkey

            self._ptt = Hotkey(str(vc["push_to_talk_hotkey"]), on_press=self._ptt_done)
            err = self._ptt.start()
            if err:
                self._ptt = None
                self._routines.put(f"Push-to-talk hotkey nahi laga: {err}")
        except Exception as e:
            self._ptt = None
            self._routines.put(f"Push-to-talk start nahi hua: {e}")

    def _stop_ptt(self) -> None:
        if self._ptt is not None:
            try:
                self._ptt.stop()
            except Exception:
                pass
            self._ptt = None

    def _ptt_done(self) -> None:
        """Hotkey ke thread se — sirf flags/queues chhoo."""
        if not self.listening:
            return
        self.gate.armed = True
        self._pending_wake = None
        self._modes.put("TASK")
        self._inbox.put("Push-to-talk: kaam bolo.")

    def stop(self) -> None:
        self.listening = False
        self.mic_ok = False
        self.gate.armed = False
        self._gen += 1
        self._stop_scheduler()
        self._stop_jobs()
        self._stop_watcher()
        self._stop_allower()
        self._stop_index()
        self._stop_ptt()
        self._pending_wake = None
        self._pending_q = ""
        self._drain(self._modes)
        self._modes.put("QUIT")
        ear = self._ear
        self._ear = None
        if ear:
            ear.close()
        self._drain(self._inbox)

    # ---------- Phase 9: routines ----------
    def _start_scheduler(self) -> None:
        """Routines mic se azad hain: mic fail ho to bhi waqt par chalte rahen."""
        if self._scheduler:
            return
        try:
            self._scheduler = Scheduler.from_config(on_result=self._routine_done)
            self._scheduler.start()
        except (OSError, ValueError, TypeError) as e:
            self._scheduler = None
            self._routines.put(f"Scheduler start nahi hua: {e}")

    def _stop_scheduler(self) -> None:
        if self._scheduler:
            self._scheduler.stop()
            self._scheduler = None

    # ---------- Phase 14.5: scheduler jobs + file watcher (dono default OFF) ----------
    def _start_jobs(self) -> None:
        if self._jobs:
            return
        try:
            from core import jobs

            if not jobs.scheduler_config()["enabled"]:
                return
            self._jobs = jobs.JobScheduler.from_config(on_result=self._job_done)
            self._jobs.start()
        except (OSError, ValueError, TypeError) as e:
            self._jobs = None
            self._routines.put(f"Job scheduler start nahi hua: {e}")

    def _stop_jobs(self) -> None:
        if self._jobs:
            self._jobs.stop()
            self._jobs = None

    def _job_done(self, job, result) -> None:
        self._routines.put(f"Job {job.id}: {'ok' if result.ok else 'ERR'}")
        body = (result.output if result.ok else (result.error or result.output)) or ""
        for line in body.splitlines()[:4]:
            self._routines.put("  " + line)

    def _start_watcher(self) -> None:
        if self._watcher:
            return
        try:
            from core import watcher

            if not watcher.watcher_config()["enabled"]:
                return
            self._watcher = watcher.Watcher(on_run=self._watch_done)
            self._watcher.start()
        except (OSError, ValueError, TypeError) as e:
            self._watcher = None
            self._routines.put(f"Watcher start nahi hua: {e}")

    def _stop_watcher(self) -> None:
        if self._watcher:
            try:
                self._watcher.stop()
            except Exception:
                pass
            self._watcher = None

    def _watch_done(self, rule, result) -> None:
        self._routines.put(f"Watch {rule.id}: {'ok' if result.ok else 'ERR'}")
        body = (result.output if result.ok else (result.error or result.output)) or ""
        for line in body.splitlines()[:4]:
            self._routines.put("  " + line)

    def _routine_done(self, routine, result) -> None:
        """Scheduler ke thread se aata hai — sirf queue mein daalo, Tk ko chhoo na."""
        self._routines.put(f"Routine {routine.name}: {'ok' if result.ok else 'ERR'}")
        body = (result.output if result.ok else (result.error or result.output)) or ""
        for line in body.splitlines()[:4]:
            self._routines.put("  " + line)

    def drain_routines(self) -> list[str]:
        return self._drain(self._routines)

    # ---------- Phase 11/13.3: allow dialogs ----------
    def _start_allower(self) -> None:
        """13.3 Approval Guard hamesha chalta hai (default ask). Purana allower sirf
        auto_allow + legacy_allow dono true hon to (default dono false)."""
        self._start_guard()
        if not (cfg.get("auto_allow") and cfg.get("legacy_allow")):
            return
        try:
            self._allower = AllowWatcher.from_config(on_action=self._allow_done)
            self._allower.start()
        except (OSError, ValueError, TypeError) as e:
            self._allower = None
            self._routines.put(f"Allow watcher start nahi hua: {e}")

    def _stop_allower(self) -> None:
        if self._allower:
            self._allower.stop()
            self._allower = None
        self._stop_guard()

    def _start_guard(self) -> None:
        if self._guard:
            return
        try:
            self._guard = ApprovalWatcher.from_config(on_notify=self._guard_event)
            self._guard.start()
        except (OSError, ValueError, TypeError) as e:
            self._guard = None
            self._routines.put(f"Approval Guard start nahi hua: {e}")
            return
        try:
            self._kill = KillSwitch(on_kill=self._kill_done)
            err = self._kill.start()
            if err:
                self._routines.put(f"Kill switch hotkey nahi laga: {err}")
        except Exception as e:
            self._kill = None
            self._routines.put(f"Kill switch start nahi hua: {e}")

    def _stop_guard(self) -> None:
        if self._kill:
            self._kill.stop()
            self._kill = None
        if self._guard:
            self._guard.stop()
            self._guard = None

    def _start_index(self) -> None:
        """13.4: index watcher sirf tab jab index_roots set hon (warna kuch nahi)."""
        try:
            from core import index

            if not index.roots_from_config():
                return
            self._index = index.IndexWatcher.from_config()
            self._index.start()
        except Exception as e:
            self._index = None
            self._routines.put(f"Index watcher start nahi hua: {e}")

    def _stop_index(self) -> None:
        if self._index:
            try:
                self._index.stop()
            except Exception:
                pass
            self._index = None

    def _guard_event(self, msg: str) -> None:
        """Approval Guard ke thread se — sirf queue mein daalo."""
        self._routines.put(msg)

    def _kill_done(self, _rec) -> None:
        self._routines.put("Approval Guard PAUSED — kill switch dabaya. `approvals resume` se wapas chalu karo.")

    def _allow_done(self, window, keys) -> None:
        self._routines.put(f"Allow kiya: {window.title}  ({window.process})  [{keys}]")

    def poke_mode(self) -> None:
        if self.listening and self.mic_ok:
            self._modes.put("TASK" if self.gate.armed else "WAKE")

    def drain_mic(self) -> list[str]:
        return self._drain(self._inbox)

    def handle_text(self, text: str, src: str = "kb", confirm=None, conf: float = -1.0) -> list[str]:
        if not self.listening:
            return ["Buddy off hai. On karo."]
        gate_text = text
        if src == "mic" and not self.gate.armed:
            judged = self._judge_mic(text, conf)
            if judged is not None:
                return judged
            gate_text = self._wake_text or text
            self._wake_text = None
        turn = self.gate.feed(gate_text)
        if turn.kind == "exit":
            self.stop()
            return ["Listening off."]
        if turn.kind == "ignore":
            if src == "kb" and text.strip() and turn.note:
                return [turn.note]
            return []
        if turn.kind == "listen":
            return [turn.note or "Haan. Kaam bolo."]
        if turn.kind == "cancel":
            return [turn.note or "Theek hai. Standby pe hoon."]
        if turn.kind != "run":
            return []
        command = _tool_command(turn.command)
        lines = [self._dispatch(command, confirm, src)]
        lines.append("Standby. BUDDY kaho.")
        return lines

    def _judge_mic(self, text: str, conf: float) -> list[str] | None:
        """Wake matcher (aliases + threshold + 'did you mean?'). None = normal gate chalao."""
        from voice.confirm import parse_yes_no
        from voice.wake import WakeMatcher

        matcher = self._wake or WakeMatcher.from_config()
        stats = self._stats
        if self._pending_wake:
            alias = str(self._pending_wake.get("alias", ""))
            self._pending_wake = None
            verdict = parse_yes_no(text)
            if verdict == "yes":
                self.gate.armed = True
                if stats:
                    stats.record(text, conf, "wake", alias)
                return ["Haan. Kaam bolo."]
            if stats:
                stats.record(text, conf, "ignored", "")
            return ["Theek hai — cancel. Standby. BUDDY kaho."]
        res = matcher.judge(text, conf)
        if res.kind == "wake":
            if stats:
                stats.record(text, conf, "wake", res.alias)
            self._wake_text = matcher.to_gate_text(res)
            return None
        if res.kind == "confirm":
            self._pending_wake = {"alias": res.alias, "text": text}
            if stats:
                stats.record(text, conf, "confirm", res.alias)
            return [res.message]
        if stats:
            stats.record(text, conf, "ignored", res.alias)
        return []

    def _voice_confirm(self, tool, args, risk) -> bool:
        """Spoken confirm (Phase 14.2): 'haan' = allow; timeout/error/sensitive window = DENY."""
        from voice.confirm import foreground_sensitive, parse_yes_no
        from voice.local_ear import split_heard
        from voice.wake import voice_config

        vc = voice_config()
        if foreground_sensitive():
            return False  # sensitive window: kabhi nahi poochte
        if not self.mic_ok or self._ear is None:
            return False
        self._pending_q = f"{tool.name} chalana hai. Haan ya nahi?"
        self._drain(self._confirm_q)
        self._modes.put("CONFIRM")
        try:
            payload = self._confirm_q.get(timeout=float(vc.get("confirm_timeout", 8.0)) + 4.0)
        except queue.Empty:
            payload = ""
        self.poke_mode()
        text, conf, allowed = "", -1.0, False
        if payload and payload != "TIMEOUT" and not payload.startswith("ERR"):
            conf, text = split_heard(payload) if payload.startswith("HEARD ") else (-1.0, payload)
            allowed = parse_yes_no(text) == "yes"
        if self._stats:
            try:
                self._stats.record(text or "(khamoshi)", conf, "confirm" if allowed else "ignored", "")
            except Exception:
                pass
        return allowed

    def _dispatch(self, command: str, confirm, src: str = "kb") -> str:
        low = command.lower()
        if low == "help":
            return HELP
        if low == "tools":
            rows = [
                f"{t.name:<18} [{t.risk_level.value:<9}] {t.description}"
                for t in registry.all_tools()
            ]
            return "\n".join(rows)
        if low == "projects":
            return _result_text(run_once("project_list", confirm=confirm, source=src))
        if low in ("routines", "routine"):
            return _result_text(run_once("routine_list", confirm=confirm, source=src))
        if low.startswith("help "):
            tool = registry.get(command.split(None, 1)[1].lower())
            return tool.usage() if tool else "Aisa tool nahi."
        if low.startswith("dryrun"):
            self.dry = low.endswith("on")
            return f"Dry-run {'ON' if self.dry else 'OFF'}"
        eff = confirm
        if src == "mic" and confirm is not None:
            try:
                from voice.wake import voice_config

                if voice_config().get("spoken_confirm"):
                    eff = self._voice_confirm
            except Exception:
                pass
        return _result_text(run_once(command, dry_run=self.dry, confirm=eff, source=src))

    def _mic(self, gen: int, ear: LocalEar) -> None:
        while gen == self._gen:
            try:
                mode = self._modes.get(timeout=0.5)
            except queue.Empty:
                continue
            if mode == "QUIT" or gen != self._gen:
                break
            if mode == "CONFIRM":
                q, self._pending_q = self._pending_q, ""
                if q:
                    try:
                        ear.command("SAY " + q, timeout=15)
                    except Exception:
                        pass
                try:
                    from voice.wake import voice_config

                    wait = int(float(voice_config().get("confirm_timeout", 8.0)) + 2)
                except Exception:
                    wait = 10
                self._confirm_q.put(ear.command("TASK", timeout=wait))
                continue
            msg = ear.command(mode)
            if gen == self._gen and self.listening:
                self._inbox.put(msg)

    @staticmethod
    def _drain(q: queue.Queue) -> list:
        items = []
        while True:
            try:
                items.append(q.get_nowait())
            except queue.Empty:
                break
        return items
