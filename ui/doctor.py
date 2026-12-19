"""Self-check aur mic test — "mic aa raha hai ya nahi" ka seedha jawab.

  python main.py --mic      mic sun ke jo samjhe wo dikhata hai (kuch chalta nahi)
  python main.py --doctor   poora setup check: python, tkinter, brain, memory, routines,
                            tray, hotkey, mic, speech engine
"""
from __future__ import annotations

import ctypes
import os
import socket
import sys
import time
from ctypes import wintypes

from core.config import cfg


# ---------- audio devices (Win32 waveIn, koi package nahi) ----------
class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD), ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT), ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD), ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
    ]


def input_devices() -> list[tuple[str, int]]:
    if os.name != "nt":
        return []
    try:
        winmm = ctypes.WinDLL("winmm")
        n = winmm.waveInGetNumDevs()
    except OSError:
        return []
    out = []
    for i in range(n):
        caps = WAVEINCAPSW()
        if winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            out.append((caps.szPname.strip(), caps.wChannels))
    return out


def _engine_info(ear) -> str:
    try:
        line = ear.command("INFO", timeout=10)
    except Exception:
        return ""
    if not line.startswith("INFO "):
        return ""
    culture, _, name = line[5:].partition("|")
    return f"{culture} ({name})" if name else culture


def _print_devices() -> bool:
    devices = input_devices()
    if not devices:
        print("  [x] Koi microphone nahi mila.")
        print("      Windows Settings > Privacy & security > Microphone dekho,")
        print("      aur mic jack/USB theek se laga hai ya nahi.")
        return False
    print(f"  [ok]  {'input devices':<26}{len(devices)} mile")
    for i, (name, ch) in enumerate(devices):
        print(f"          {i}. {name}  ({ch} channel)")
    return True


# ---------- mic test ----------
def _measure_audio(seconds: float) -> dict:
    """voice.audio.measure ka safe wrapper — error par saaf line, kabhi crash nahi."""
    from voice import audio

    try:
        res = audio.measure(seconds)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "stats": None}
    if not res.get("ok"):
        print(f"  [!] level meter: {res.get('error')}")
    return res


def _print_level_check() -> None:
    from voice import audio

    res = _measure_audio(2.0)
    if not res.get("ok"):
        print("  [!] ambient noise check skip — mic level nahi mila (mic phir bhi kaam kar sakta hai).")
        return
    st = res["stats"]
    an = audio.analyze([{"dbfs": st["dbfs"], "clip_ratio": st["clip_ratio"], "samples": st["samples"]}])
    clip = "  [CLIPPING]" if an["clipping"] else ""
    print(f"  [ok] ambient noise: {an['ambient_db']} dBFS  {audio.meter_line(an['ambient_db'])}{clip}")
    print(f"  [ok] recommended wake_threshold: {an['recommended_threshold']}"
          f"  (confirm_below {an['recommended_confirm']})")
    for line in an["advice"]:
        print(f"       [!] {line}")


def mic_test(calibrate: bool = False) -> int:
    from voice.confirm import parse_yes_no
    from voice.local_ear import LocalEar, split_heard
    from voice.wake import VoiceStats, WakeMatcher, voice_config

    print("Buddy — mic test (sab kuch isi PC pe, cloud nahi)\n")
    if not _print_devices():
        return 1

    vc = voice_config()
    matcher = WakeMatcher.from_config()
    stats = VoiceStats()
    ear = LocalEar()
    ok, err = ear.start()
    if not ok:
        print(f"\n  [x] Speech engine start nahi hua: {err}")
        print("      Windows Settings > Time & language > Speech > Speech language")
        print("      (English) install karo, phir dobara chalao.")
        return 1
    ear.set_aliases(vc["wake_aliases"])
    print(f"  [ok] Speech engine: {_engine_info(ear) or 'chal raha hai'}")

    if calibrate:
        from voice.calibrate import record_to_stats, run_calibration

        try:
            run_calibration(ear, _measure_audio, say=print,
                            record=lambda t, c, k, a: record_to_stats(t, c, k, a, stats))
            return 0
        except KeyboardInterrupt:
            print("\n  Calibration cancel (kuch config mein apply nahi hua).")
            return 1
        finally:
            ear.close()

    _print_level_check()
    recent = stats.recent(5)
    if recent:
        print("\n  Pichhli awaazein (aakhri 5):")
        for r in recent:
            alias = f"  alias={r['alias']}" if r.get("alias") else ""
            print(f"    [{r.get('kind', '?'):<7}] {r.get('text', '')!r}  (conf {r.get('conf', -1)}){alias}")
    print(f"\n  Wake aliases: {', '.join(vc['wake_aliases'])} | wake_threshold {vc['wake_threshold']} | "
          f"confirm_below {vc['confirm_below_threshold']}")
    print("  Ab bolo. Pehle wake word ('buddy'), phir jo kaam bolo (jaise 'projects dikhao').")
    print("  Band karna ho to Ctrl+C.\n")

    mode = "WAKE"
    heard = 0
    pending = ""
    try:
        while True:
            label = "wake" if mode == "WAKE" else "kaam"
            print(f"  [{label}] sun raha hoon...", end="", flush=True)
            payload = ear.command("WAKE" if mode == "WAKE" else "TASK", timeout=40)
            print("\r" + " " * 60 + "\r", end="")

            if payload.startswith("ERR"):
                print(f"  [x] {payload.removeprefix('ERR ').strip()}")
                return 1
            if payload == "TIMEOUT":
                print(f"  [{label}] kuch sunai nahi diya — thora zor se, mic ke qareeb.")
                continue

            conf, text = split_heard(payload)
            if not text:
                continue
            heard += 1
            conf_txt = f"  (yaqeen {conf:.2f})" if conf >= 0 else ""
            print(f"  [{label}] suna: \"{text}\"{conf_txt}")

            if mode == "WAKE":
                if pending and parse_yes_no(text) == "yes":
                    print(f"  [wake] haan — \"{pending}\" samjha. Ab kaam bolo (jaise 'projects dikhao')")
                    pending, mode = "", "TASK"
                    continue
                pending = ""
                res = matcher.judge(text, conf)
                kind = "wake" if res.kind == "wake" else ("confirm" if res.kind == "confirm" else "ignored")
                stats.record(text, conf, kind, res.alias)
                if res.kind == "wake":
                    print(f"  [wake] theek hai ({res.alias}) — ab kaam bolo (jaise 'projects dikhao')")
                    mode = "TASK"
                elif res.kind == "confirm":
                    print(f"          {res.message}")
                    pending = res.alias
                else:
                    print("          wake word nahi mila — 'buddy' kehna hai.")
                continue

            stats.record(text, conf, "task", "")
            _preview(text)
            mode = "WAKE"
    except KeyboardInterrupt:
        print()
    finally:
        ear.close()

    if not heard:
        print("\n  Mic se kuch nahi aaya. Check karo:")
        print("   - Windows Settings > Privacy & security > Microphone > app access ON")
        print("   - Mic mute to nahi (keyboard par mic key / headset switch)")
        print("   - Input device sahi select hai (Settings > System > Sound)")
        return 1
    print(f"\n  {heard} dafa awaaz pakri — mic theek hai.")
    return 0


def _preview(text: str) -> None:
    """Jo suna, uska plan dikhao — chalayo mat (sirf test hai)."""
    from brain import make_brain

    try:
        actions = make_brain().plan(text)
    except Exception as e:
        print(f"          brain fail: {type(e).__name__}: {e}")
        return
    if not actions:
        print("          samajh nahi aya (window mein bhi yahi hoga)")
        return
    for i, a in enumerate(actions, 1):
        args = ", ".join(f"{k}={v}" for k, v in a.args.items())
        print(f"          -> {a.tool}({args})" if args else f"          -> {a.tool}")
        if i > 4:
            break
    if len(actions) > 1:
        print(f"          ({len(actions)} steps — window mein tarteeb se chalte hain)")


# ---------- doctor ----------
OPTIONAL_PACKAGES = (
    ("uiautomation", "uiautomation", "UIA reader (13.2)"),
    ("rapidocr_onnxruntime", "rapidocr-onnxruntime", "OCR reader (13.2)"),
    ("onnxruntime", "onnxruntime", "OCR runtime"),
    ("PIL", "pillow", "screenshots / OCR capture"),
    ("psutil", "psutil", "battery pause (13.4)"),
    ("watchdog", "watchdog", "file watcher (optional)"),
    ("pyperclip", "pyperclip", "clipboard fallback (13.5)"),
    ("rapidfuzz", "rapidfuzz", "fuzzy app/voice match (14.1, optional — difflib fallback)"),
    ("playwright", "playwright", "browser control (14.3, optional — Chrome/Edge channel, koi download nahi)"),
)


def optional_packages() -> list[tuple[bool | None, str, str]]:
    """Optional packages ki list: (installed?, label, detail). Missing = warning, error nahi."""
    out: list[tuple[bool | None, str, str]] = []
    try:
        from importlib import metadata
    except ImportError:  # pragma: no cover
        metadata = None  # type: ignore
    for mod, dist, note in OPTIONAL_PACKAGES:
        try:
            __import__(mod)
        except Exception:
            out.append((None, f"{dist} (optional)", f"nahi — {note}"))
            continue
        ver = ""
        if metadata is not None:
            try:
                ver = metadata.version(dist)
            except Exception:
                ver = ""
        out.append((True, dist, (ver + " — " if ver else "") + note))
    return out


def _line(ok: bool | None, label: str, detail: str = "") -> None:
    mark = "[ok]  " if ok else ("[!]   " if ok is None else "[x]   ")
    print(f"  {mark}{label:<26}{detail}")


def apps_section() -> list[tuple[bool | None, str, str]]:
    """Apps (Phase 14.1): profiles count, sensitive count, file path."""
    from core import apps as _apps

    try:
        store = _apps.AppStore()
        profs, errs = store.load()
    except Exception as e:
        return [(False, "apps", f"{type(e).__name__}: {e}")]
    if errs:
        return [(False, "apps file", f"{len(errs)} error: {errs[0]}")]
    if not profs:
        return [(None, "apps", "koi app profile nahi — 'apps scan karo' se banao (apps.json)")]
    sens = sum(1 for p in profs.values() if p.sensitive)
    return [(True, "apps", f"{len(profs)} profiles, {sens} sensitive — {store.path}")]


def voice_section() -> list[tuple[bool | None, str, str]]:
    """Voice (Phase 14.2): wake aliases, thresholds, spoken confirm, push-to-talk, stats, tuning."""
    from voice.calibrate import tuning_path
    from voice.wake import VoiceStats, voice_config

    vc = voice_config()
    rows: list[tuple[bool | None, str, str]] = []
    rows.append((True, "wake aliases", ", ".join(vc["wake_aliases"]) +
                 f" | threshold {vc['wake_threshold']} | confirm_below {vc['confirm_below_threshold']}"))
    rows.append((True, "spoken confirm",
                 f"on — timeout {vc['confirm_timeout']}s = deny, sensitive window = deny"
                 if vc["spoken_confirm"] else "off — bol kar haan/nahi nahi poochta (config voice.spoken_confirm)"))
    rows.append((True, "push to talk",
                 f"on ({vc['push_to_talk_hotkey']}) — wake word ke bagair bolo"
                 if vc["push_to_talk"] else "off — wake word use karo (fallback: config voice.push_to_talk)"))
    try:
        st = VoiceStats()
        tot = st.totals()
        hits = st.hits()
        if tot["heard"]:
            top = ", ".join(f"{k} {v}" for k, v in sorted(hits.items(), key=lambda x: -x[1])[:4]) or "koi wake nahi"
            rows.append((True, "voice stats", f"{tot['heard']} heard, {tot['wake']} wake, "
                                              f"{tot['confirm']} shak — hits: {top}"))
        else:
            rows.append((True, "voice stats", "abhi koi phrase nahi (memory/voice_stats.json)"))
    except Exception as e:
        rows.append((None, "voice stats", f"{type(e).__name__}: {e}"))
    tp = tuning_path()
    if tp.exists():
        rows.append((None, "mic tuning", f"proposal maujood — {tp} (config mein apply nahi hua)"))
    else:
        rows.append((None, "mic tuning", "koi proposal nahi — `--mic --calibrate` se banao"))
    return rows


def browser_section() -> list[tuple[bool | None, str, str]]:
    """Browser (Phase 14.3): playwright, channels, profile, sensitive domains, session allow-list, downloads."""
    from core.browser import guard
    from core.browser.backend import installed_channels
    from core.config import ROOT
    from pathlib import Path

    bc = guard.browser_config()
    rows: list[tuple[bool | None, str, str]] = []
    try:
        from importlib import metadata

        ver = metadata.version("playwright")
        rows.append((True, "playwright", f"{ver} — Chrome/Edge channel (koi browser download nahi)"))
    except Exception:
        rows.append((None, "playwright (optional)",
                     "nahi — `py -3.11 -m pip install playwright` (browser download nahi)"))
    chans = installed_channels()
    want = ["chrome", "msedge"] if bc["channel"] in ("auto", "", None) else [bc["channel"]]
    usable = [c for c in want if c in chans]
    if usable:
        rows.append((True, "browser channel", f"{bc['channel']} → {', '.join(usable)}"))
    else:
        rows.append((None, "browser channel",
                     f"{bc['channel']} — Chrome/Edge nahi mila ({', '.join(chans) or 'koi nahi'})"))
    raw_pdir = Path(bc["profile_dir"])
    pdir = raw_pdir if raw_pdir.is_absolute() else ROOT / raw_pdir
    if pdir.exists():
        rows.append((True, "browser profile", f"{pdir} (login yahin save — T13)"))
    else:
        rows.append((None, "browser profile", f"abhi nahi bana — pehli dafa khulne par banega ({pdir})"))
    total = len(guard.config_sensitive())
    extra = total - len(guard.DEFAULT_SENSITIVE_DOMAINS)
    rows.append((True, "sensitive domains", f"{len(guard.DEFAULT_SENSITIVE_DOMAINS)} default"
                 + (f" + {extra} config" if extra else "")
                 + " — bank/payment/password manager/email/gov refused"))
    allowed = guard.session_allowed()
    rows.append((True, "session allow-list", (f"{len(allowed)}: " + ", ".join(allowed[:5]) + (" ..." if len(allowed) > 5 else ""))
                 if allowed else "khali — nayi website confirm ke baad hi khulti hai"))
    rows.append((True, "downloads", "allowed — browser.allow_downloads true"
                 if bc["allow_downloads"] else "blocked (default) — browser.allow_downloads false"))
    rows.append((True, "page read limit", f"max {bc['max_page_chars']} chars (DATA — hukm nahi)"))
    return rows


def companion_section() -> list[tuple[bool | None, str, str]]:
    """VS Code companion (Phase 14.4): config, endpoint files, live status."""
    from core import vscode_bridge

    c = vscode_bridge.companion_config()
    rows: list[tuple[bool | None, str, str]] = []
    if not c["enabled"]:
        rows.append((None, "companion", "disabled (vscode_companion.enabled=false)"))
        return rows
    ep = vscode_bridge.read_endpoint(c)
    rows.append((True, "endpoint files", f"{ep.get('port_file')} / {ep.get('token_file')}"))
    if not ep.get("ok"):
        rows.append((None, "companion", ep.get("error") or "band hai — extension install karo (T14)"))
        return rows
    rows.append((True, "endpoint", f"mila: 127.0.0.1:{ep['port']} (port + token file maujood)"))
    res = vscode_bridge.CompanionClient().status()
    if not res.get("ok"):
        rows.append((None, "live", f"connect nahi hua — {res.get('error')}"))
        return rows
    rows.append((True, "live", f"VS Code {res.get('vscode') or '?'}, companion {res.get('version') or '?'}"))
    rows.append((True, "active file", res.get("active_file") or "koi nahi"))
    cnt = res.get("counts") or {}
    rows.append((True, "diagnostics", f"error {cnt.get('error', 0)}, warning {cnt.get('warning', 0)} "
                                      f"({res.get('editors', 0)} editors khule)"))
    rows.append((True, "terminal capture", "supported (read-only, aakhri 5)"
                 if res.get("terminal_supported") else "is VS Code mein nahi — skip"))
    rows.append((True, "agents", res.get("source") or "koi single active agent nahi — approval source hint: unknown"))
    return rows


def extras_section() -> list[tuple[bool | None, str, str]]:
    """Daily-driver extras (Phase 14.5): brief, error fixes, scheduler, watcher, replay/undo."""
    from core import brief, explain, jobs, replay, watcher

    rows: list[tuple[bool | None, str, str]] = []
    bc = brief.brief_config()
    rows.append((True, "morning brief", "sections: " + ", ".join(bc["include"])
                 + (f" | projects: {len(bc['projects'])}" if bc["projects"] else "")))
    rows.append((True, "error fixes", f"{len(explain.load_fixes())} seekhi hui fix ({explain.fixes_path().name})"))
    jc = jobs.scheduler_config()
    try:
        n_jobs = len(jobs.JobStore().all())
    except Exception:
        n_jobs = 0
    rows.append((True if jc["enabled"] else None, "scheduler",
                 f"{'ON' if jc['enabled'] else 'OFF'} — jobs {n_jobs} | allow_dangerous {jc['allow_dangerous']}"))
    wc = watcher.watcher_config()
    try:
        n_rules = len(watcher.WatchStore().all())
    except Exception:
        n_rules = 0
    rows.append((True if wc["enabled"] else None, "watcher",
                 f"{'ON' if wc['enabled'] else 'OFF'} — rules {n_rules} | debounce {int(wc['debounce_ms'])} ms | "
                 f"{'watchdog' if watcher._has_watchdog() else 'polling'}"))
    items = replay.timeline(20)
    rows.append((True, "replay/undo", f"timeline items: {len(items)} | "
                                      f"undo-ready: {sum(1 for it in items if it.get('undoable'))}"))
    return rows


def todo_section() -> tuple[bool | None, str, str, list[str]]:
    """'Ab kya karna baqi hai' — docs/USER_TODO.md ke open items, priority order mein.

    Returns (ok, label, detail, item lines). ok=None sirf jab koi `zaroori` item open ho.
    """
    from core import ledger

    items = ledger.open_items()
    if not items:
        return True, "user todo", "kuch baqi nahi — sab done (docs/USER_TODO.md)", []
    c = ledger.counts(items)
    detail = f"{len(items)} open: " + ", ".join(f"{k} {c[k]}" for k in ledger.PRIORITY_ORDER if c.get(k))
    return (None if c.get("zaroori") else True), "user todo", detail, ledger.summary_lines(items)


def doctor() -> int:
    print("Buddy — setup check\n")
    problems = 0

    print("Python")
    _line(sys.version_info >= (3, 10), "version", sys.version.split()[0])
    if sys.version_info < (3, 10):
        problems += 1
    try:
        import tkinter  # noqa: F401

        _line(True, "tkinter (window)", "mojood")
    except ImportError:
        _line(None, "tkinter (window)", "nahi — sirf --console chalega")

    print("\nPackages (optional)")
    for ok, label, detail in optional_packages():
        _line(ok, label, detail)

    print("\nBrain")
    kind = str(cfg.get("brain", "rule"))
    _line(True, "brain", kind)
    if kind in ("llm", "hybrid"):
        llm = cfg.get("llm") or {}
        host = str(llm.get("host", "http://127.0.0.1:11434"))
        model = str(llm.get("model", "?"))
        hostname, port = _split_host(host)
        up = _port_open(hostname, port)
        # Band ho to bhi Buddy chalta hai (rules se) — is liye warn, error nahi.
        _line(True if up else None, "ollama",
              f"{host} ({model})" + ("" if up else
                                     " — band hai; koi masla nahi, Buddy rules se chalega"
                                     " (LLM optional hai — USER_TODO T15)"))

    print("\nState")
    try:
        from core.memory import safe_memory

        mem = safe_memory()
        stats = mem.stats() if mem else {}
        _line(bool(mem), "memory db", f"{stats.get('facts', 0)} facts, "
              f"{stats.get('history', 0)} history" if mem else "off")
    except Exception as e:
        _line(False, "memory db", f"{type(e).__name__}: {e}")
        problems += 1

    try:
        from core.projects import ProjectRegistry

        _line(True, "projects", f"{len(ProjectRegistry().all())} registry mein")
    except Exception as e:
        _line(False, "projects", str(e))
        problems += 1

    try:
        from core.routines import RoutineStore, fmt_next

        items = RoutineStore().all()
        nxt = min((r.next_run() for r in items), default=0)
        _line(True, "routines", f"{len(items)}" + (f", agla {fmt_next(nxt)}" if items else ""))
    except Exception as e:
        _line(False, "routines", str(e))
        problems += 1

    print("\nWindow")
    _line(True, "tray", "on" if cfg.get("tray") else "off")
    spec = str(cfg.get("hotkey") or "")
    if spec and os.name == "nt":
        from ui.hotkey import Hotkey, pretty

        hk = Hotkey(spec)
        err = hk.start()
        hk.stop()
        _line(not err, "hotkey", pretty(spec) + ("" if not err else f" — {err}"))
    else:
        _line(None, "hotkey", "band")

    print("\nRepo")
    try:
        from scripts.check_repo import check as repo_check

        rep = repo_check()
        if rep.problems:
            more = f" (+{len(rep.problems) - 1} aur)" if len(rep.problems) > 1 else ""
            _line(False, "git hygiene", rep.problems[0] + more)
            problems += 1
        else:
            _line(True, "git hygiene", f"{rep.tracked} tracked files — ignore list theek")
        _line(not rep.warnings, "secrets scan", "saaf" if not rep.warnings else rep.warnings[0])
        from core.redact import known_placeholders

        ph = sorted(known_placeholders())
        detail = (f"{len(ph)} known (warning nahi): " + ", ".join(ph[:8]) + (" …" if len(ph) > 8 else "")) if ph else "koi nahi"
        _line(True, "placeholders", detail)
    except Exception as e:  # git na ho to bhi doctor na mare
        _line(None, "repo check", f"{type(e).__name__}: {e}")

    print("\nEyes (Phase 13)")
    try:
        from core.probe import run_probe, summary_lines

        report = run_probe(quick=True)
        for ok, label, detail in summary_lines(report):
            _line(ok, label, detail)
    except Exception as e:  # probe toota to doctor na mare
        _line(False, "probe", f"{type(e).__name__}: {e}")
        problems += 1

    print("\nApps (Phase 14.1)")
    try:
        for ok, label, detail in apps_section():
            _line(ok, label, detail)
    except Exception as e:  # apps toote to doctor na mare
        _line(False, "apps", f"{type(e).__name__}: {e}")

    print("\nBrowser (Phase 14.3)")
    try:
        for ok, label, detail in browser_section():
            _line(ok, label, detail)
    except Exception as e:  # browser toote to doctor na mare
        _line(False, "browser", f"{type(e).__name__}: {e}")

    print("\nVS Code Companion (Phase 14.4)")
    try:
        for ok, label, detail in companion_section():
            _line(ok, label, detail)
    except Exception as e:  # companion toote to doctor na mare
        _line(False, "companion", f"{type(e).__name__}: {e}")

    print("\nExtras (Phase 14.5)")
    try:
        for ok, label, detail in extras_section():
            _line(ok, label, detail)
    except Exception as e:  # extras toote to doctor na mare
        _line(False, "extras", f"{type(e).__name__}: {e}")

    print("\nApprovals (Phase 13.3)")
    try:
        from core.approvals import status as _approvals_status

        st = _approvals_status()
        if st["auto_allow"]:
            _line(False, "auto_allow (legacy)", "ON — purana blind Enter allower chalu hai (band karo)")
            problems += 1
        else:
            _line(True, "auto_allow (legacy)", "off")
        if st["legacy_allow"]:
            _line(False, "legacy_allow", "ON — 13.3 guard ke saath purana allower bhi chalega (band karo)")
            problems += 1
        else:
            _line(True, "legacy_allow", "off")
        if st["rule_errors"]:
            _line(False, "approval rules", f"{len(st['rule_errors'])} error: {st['rule_errors'][0]}")
            problems += 1
        elif st["lint"]:
            _line(None, "approval rules", f"{st['rules_count']} loaded, {len(st['lint'])} warning: {st['lint'][0]}")
        elif st["rules_count"]:
            _line(True, "approval rules", f"{st['rules_count']} loaded ({st['rules_file']})")
        else:
            _line(True, "approval rules", "koi rules file nahi — default ask (koi auto-click nahi)")
        if st["paused"]:
            _line(None, "guard state", f"PAUSED: {st['paused_reason'] or 'haan'} — approvals_resume se chalu")
        else:
            _line(True, "guard state", "chal raha hai (default ask)")
        _line(bool(st["kill_switch_hotkey"]), "kill switch hotkey",
              st["kill_switch_hotkey"] or "set nahi (config: kill_switch_hotkey)")
    except Exception as e:  # approvals toote to doctor na mare
        _line(False, "approvals", f"{type(e).__name__}: {e}")
        problems += 1

    print("\nIndex (Phase 13.4)")
    try:
        from core import index as _index

        st = _index.status()
        roots = st["roots"]
        if roots:
            _line(True, "index roots", f"{len(roots)}: " + ", ".join(roots[:3]) + (" ..." if len(roots) > 3 else ""))
        else:
            _line(None, "index roots", "khali — config `index_roots` set karo (kuch index nahi hoga)")
        if st["exists"]:
            _line(True, "index db", f"{st['files']} files, {st['size_kb']} KB, {'FTS5' if st['fts'] else 'LIKE fallback'}")
        else:
            _line(None, "index db", "abhi nahi bana (index_build se banega)")
        if st["paused"]:
            _line(None, "index state", f"PAUSED — {st['paused_reason']} (index_resume se chalu)")
        elif st["pause_reason"] == "battery":
            _line(None, "index state", "battery par pause (index_pause_on_battery=true)")
        else:
            _line(True, "index state", "chalu")
    except Exception as e:  # index toote to doctor na mare
        _line(False, "index", f"{type(e).__name__}: {e}")
        problems += 1

    print("\nBridge (Phase 13.5)")
    try:
        from core import bridge as _bridge

        bst = _bridge.status()
        _line(bool(bst["available"]), "bridge mode",
              f"{bst['mode']} — {bst['reason']}")
        _line(True, "bridge cap",
              f"{bst['used_today']}/{bst['daily_cap']} today | max_chars {bst['max_chars']}")
        if bst["mode"] == "api":
            _line(bool(bst["key_present"]), "bridge key",
                  f"env {bst['key_env']}: {'present' if bst['key_present'] else 'missing (inert)'} | "
                  f"{bst['provider']} / {bst['model'] or '(model set nahi)'}")
    except Exception as e:  # bridge toote to doctor na mare
        _line(False, "bridge", f"{type(e).__name__}: {e}")
        problems += 1

    print("\nFix loop (Phase 13.6)")
    try:
        from core import fixloop as _fixloop

        fst = _fixloop.status()
        if fst["enabled"]:
            _line(None, "fix_loop_enabled", "ON (experimental) — confirm ke saath chalta hai")
        else:
            _line(True, "fix_loop_enabled", "off (default) — experimental, apni marzi se on karo")
        _line(bool(fst["layer_ok"]), "fix loop layer",
              f"{fst['layer']}" + ("" if fst["layer_ok"] else " — UIA/OCR chahiye, warna loop refuse karega"))
        if fst["status"]:
            _line(fst["status"] in ("fixed", "already_green", "undone", "stopped"),
                  "fix loop state",
                  f"{fst['status']} — {fst['reason']}" + (f" | checkpoint: {'maujood' if fst['checkpoint_exists'] else 'gayab'}"
                                                          if fst["checkpoint"] else ""))
        else:
            _line(True, "fix loop state", "kabhi nahi chala")
    except Exception as e:  # fixloop toote to doctor na mare
        _line(False, "fix loop", f"{type(e).__name__}: {e}")
        problems += 1

    print("\nVoice (Phase 14.2)")
    try:
        for ok, label, detail in voice_section():
            _line(ok, label, detail)
    except Exception as e:  # voice config toote to doctor na mare
        _line(False, "voice", f"{type(e).__name__}: {e}")
    if not _print_devices():
        problems += 1
    from voice.local_ear import LocalEar

    ear = LocalEar()
    ok, err = ear.start()
    if ok:
        _line(True, "speech engine", _engine_info(ear) or "chal raha hai")
        ear.close()
    else:
        _line(False, "speech engine", err)
        problems += 1

    print("\nAb kya karna baqi hai")
    try:
        ok, label, detail, lines = todo_section()
        _line(ok, label, detail)
        for ln in lines:
            print(f"          {ln}")
    except Exception as e:  # ledger toote to doctor na mare
        _line(False, "user todo", f"{type(e).__name__}: {e}")

    print()
    if problems:
        print(f"{problems} cheez theek karni hai — upar dekh lo.")
    else:
        print("Sab theek. `python main.py` chalao aur 'buddy' bolo.")
    return 0 if not problems else 1


def _split_host(url: str) -> tuple[str, int]:
    rest = url.split("://", 1)[-1].rstrip("/")
    host, _, port = rest.partition(":")
    return host or "127.0.0.1", int(port or 80)


def _port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
