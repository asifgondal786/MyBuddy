"""Local Buddy session: asleep until the wake word, then one task."""
from __future__ import annotations

import queue
import threading

from brain.buddy_gate import BuddyGate
from core import registry
from core.logger import setup_logging
from core.memory import safe_memory
from core.routines import Scheduler
from ui.cli import HELP, run_once, show
from voice.local_ear import LocalEar, split_heard
from voice.wake import VoiceStats, WakeMatcher, voice_config


def _tool_command(command: str) -> str:
    name, sep, rest = command.strip().partition(" ")
    return name.lower() + (sep + rest if sep else "")


def _meta(line: str, dry: dict) -> bool:
    low = line.lower()
    if low == "help":
        print(HELP)
        return True
    if low == "tools":
        for t in registry.all_tools():
            print(f"  {t.name:<18} [{t.risk_level.value:<9}] {t.description}")
        return True
    if low == "projects":
        show(run_once("project_list"))
        return True
    if low in ("routines", "routine"):
        show(run_once("routine_list"))
        return True
    if low.startswith("help "):
        tool = registry.get(line.split(None, 1)[1].lower())
        print(tool.usage() if tool else "Aisa tool nahi.")
        return True
    if low.startswith("dryrun"):
        dry["on"] = low.endswith("on")
        print(f"Dry-run {'ON' if dry['on'] else 'OFF'}")
        return True
    return False


def session() -> None:
    setup_logging()
    registry.discover()
    gate = BuddyGate("buddy")
    dry = {"on": False}
    events: queue.Queue[tuple[str, str]] = queue.Queue()
    modes: queue.Queue[str] = queue.Queue()
    stop = threading.Event()
    ear = LocalEar()
    voice_ok, voice_err = ear.start()
    matcher = WakeMatcher.from_config()
    stats = VoiceStats()
    if voice_ok:
        ear.set_aliases(voice_config()["wake_aliases"])

    print("Buddy is local PC pe standby hai. Cloud use nahi hota.")
    print("Active tab hota hai jab tum BUDDY kehte ho, phir jo kaam doge wo karta hai.")
    print("Type: buddy echo salam    |    sirf buddy, phir agla line kaam    |    exit")
    if voice_ok:
        print("Mic on hai (Windows speech, isi machine pe).")
    else:
        print(f"Mic off: {voice_err}. Type se chalta rahega.")

    mem = safe_memory()
    if mem:
        recap = mem.recap(3)
        if recap:
            print("Pichhli dafa:")
            for line in recap:
                print(f"  {line}")

    def keyboard() -> None:
        while not stop.is_set():
            try:
                line = input("buddy> ")
            except (EOFError, KeyboardInterrupt):
                events.put(("kb", "exit"))
                return
            events.put(("kb", line))

    threading.Thread(target=keyboard, daemon=True).start()

    def microphone() -> None:
        while not stop.is_set():
            mode = modes.get()
            if mode == "QUIT":
                ear.close()
                return
            events.put(("mic", ear.command(mode)))

    if voice_ok:
        threading.Thread(target=microphone, daemon=True).start()
        modes.put("WAKE")

    # Phase 9: routines waqt par chalein. Mic se azad, is liye voice fail ho to bhi.
    def routine_done(routine, result) -> None:
        body = (result.output if result.ok else (result.error or result.output)) or ""
        lines = [f"Routine {routine.name}: {'ok' if result.ok else 'ERR'}"]
        lines += [f"  {line}" for line in body.splitlines()[:4]]
        events.put(("routine", "\n".join(lines)))

    scheduler = Scheduler.from_config(on_result=routine_done)
    scheduler.start()

    try:
        while True:
            src, payload = events.get()
            if src == "routine":
                print(payload)
                continue
            if src == "mic":
                if payload == "TIMEOUT":
                    if voice_ok:
                        modes.put("TASK" if gate.armed else "WAKE")
                    continue
                if payload.startswith("ERR"):
                    print(payload.removeprefix("ERR ").strip() or "Mic band ho gaya.")
                    voice_ok = False
                    ear.close()
                    continue
                if not payload.startswith("HEARD "):
                    continue
                conf, text = split_heard(payload)
                print(f"  (suna) {text}" + (f"   [shak {conf:.2f}]" if 0 <= conf < 0.5 else ""))
                if not gate.armed:
                    res = matcher.judge(text, conf)
                    kind = "wake" if res.kind == "wake" else ("confirm" if res.kind == "confirm" else "ignored")
                    try:
                        stats.record(text, conf, kind, res.alias)
                    except Exception:
                        pass
                    if res.kind == "wake":
                        text = matcher.to_gate_text(res)
                    else:
                        if res.kind == "confirm":
                            print(f"  {res.message}")
                        if voice_ok:
                            modes.put("WAKE")
                        continue
            else:
                text = payload

            turn = gate.feed(text)
            if turn.kind == "exit":
                break
            if turn.kind == "ignore":
                if src == "kb" and text.strip() and turn.note:
                    print(turn.note)
            elif turn.kind == "listen":
                print(turn.note)
            elif turn.kind == "cancel":
                print(turn.note)
            elif turn.kind == "run":
                command = _tool_command(turn.command)
                if not _meta(command, dry):
                    show(run_once(command, dry_run=dry["on"], source=src))
                print("Standby. BUDDY kaho.")

            if src == "mic" and voice_ok:
                modes.put("TASK" if gate.armed else "WAKE")
    finally:
        stop.set()
        scheduler.stop()
        modes.put("QUIT")
        ear.close()
        print("Buddy band.")
