"""Buddy entry point. Local PC only — ek hi command, sab kuch yahan se.

Window (default) ek control panel hai: Home, Tools, Projects, Routines, Memory,
Voice, Settings — 53 tools form se chalte hain, terminal ki zaroorat nahi.
Desktop se kholna ho to "Buddy.bat" par double-click karo.

  python main.py                      -> control panel (password, On/Off, tray, hotkey)
  python main.py --console            -> terminal standby (mic + type)
  python main.py --mic                -> mic test: level meter + bolo, jo samjha wo dikhata hai
  python main.py --mic --calibrate    -> bol kar calibration; proposal memory/mic_tuning.json (config khud nahi badalta)
  python main.py --browser-open URL   -> controlled browser (Chrome/Edge) mein URL kholo (visible window; login T13)
  python main.py --doctor             -> poora setup check (mic, brain, tray, memory)
  python main.py --probe              -> Eyes probe: UIA / OCR / keyboard layer kaun chalti hai
  python main.py --probe --vscode-tree-> probe + VS Code ke UIA tree mein chat panel ke naam dikhte hain?
  python main.py --hotkey-check SPEC  -> hotkey free hai? (jaise ctrl+alt+j)
  python main.py --shortcut           -> Desktop par Buddy ka icon banao
  python main.py --no-shortcut        -> Desktop icon hata do
  python main.py --due                -> jo routines due hain, chala kar bahar
  python main.py --cli                -> seedha tool CLI (purana)
  python main.py "projects dikhao"    -> ek command chalao aur bahar
  python main.py --dry-run "tajir chalao"
"""
import sys

from core import registry
from core.logger import setup_logging
from ui.buddy import session
from ui.cli import meta_text, repl, run_once, show


def run_due_now() -> int:
    """Phase 9: Windows Task Scheduler se bhi isay chala sakte ho."""
    from core.routines import run_due

    ran = run_due()
    if not ran:
        print("Koi routine due nahi hai.")
        return 0
    ok_all = True
    for routine, result in ran:
        print(f"[{'ok ' if result.ok else 'ERR'}] {routine.name}: {routine.command}")
        body = result.output if result.ok else (result.error or result.output)
        for line in (body or "").splitlines():
            print(f"  {line}")
        ok_all = ok_all and result.ok
    return 0 if ok_all else 1


def open_window() -> int:
    try:
        from ui.window import BuddyApp
    except ImportError as e:  # tkinter na ho to terminal se kaam chalao
        import sys as _sys

        print(f"Window nahi khul sakti ({e}).")
        print(f"Ye Python tkinter ke bagair hai: {_sys.executable}")
        print("Tkinter wala Python try karo — jaise:  py -3.11 main.py")
        print("Abhi terminal standby shuru kar raha hoon.\n")
        session()
        return 0
    BuddyApp().run()
    return 0


def hotkey_check(spec: str | None = None) -> int:
    """`--hotkey-check ctrl+alt+j` — ye hotkey free hai ya kisi aur app ne pakra hua hai."""
    from core.config import cfg
    from ui.hotkey import Hotkey, pretty

    spec = (spec if spec is not None else str(cfg.get("hotkey") or "")).strip()
    if not spec:
        print("Hotkey khali hai (band). Jaise: python main.py --hotkey-check ctrl+alt+j")
        return 0
    try:
        hk = Hotkey(spec)
    except ValueError as e:
        print(f"[x] Ghalat hotkey: {e}")
        return 2
    err = hk.start()
    hk.stop()
    if err:
        print(f"[x] {pretty(spec)} — {err}")
        print("    Doosra try karo: python main.py --hotkey-check ctrl+alt+j")
        return 1
    current = str(cfg.get("hotkey") or "")
    print(f"[ok] {pretty(spec)} free hai.")
    if spec.lower() != current.lower():
        print(f"     config.json mein \"hotkey\": \"{spec}\" set karo (ya Settings tab se).")
    return 0


def main(argv: list[str]) -> int:
    dry = False
    if argv and argv[0] == "--dry-run":
        dry, argv = True, argv[1:]

    if not argv:
        return open_window()
    if argv[0] in ("--help", "-h"):
        print(__doc__.strip())
        return 0
    if argv == ["--console"]:
        session()
        return 0
    if argv == ["--cli"]:
        repl()
        return 0
    if argv and argv[0] == "--mic":
        from ui.doctor import mic_test

        setup_logging()
        registry.discover()
        return mic_test(calibrate="--calibrate" in argv[1:])
    if argv and argv[0] == "--browser-open":
        if len(argv) < 2:
            print("URL do: py -3.11 main.py --browser-open https://example.com")
            return 2
        from core.executor import execute
        from core.models import Action

        setup_logging()
        registry.discover()
        res = execute(Action("browser_open", {"url": argv[1]}), confirm=lambda t, a, r: True)
        show(res)
        return 0 if res.ok else 1
    if argv == ["--doctor"]:
        from ui.doctor import doctor

        setup_logging()
        registry.discover()
        return doctor()
    if argv and argv[0] == "--probe":
        from core.capabilities import remember
        from core.probe import print_report, probe_vscode_tree, run_probe

        tree = "--vscode-tree" in argv[1:]
        setup_logging()
        report = run_probe()
        print_report(report)
        if tree:
            print("VS Code tree check (chat panel ke text/button UIA tree mein dikhte hain?):")
            for line in probe_vscode_tree():
                print("  " + line)
            print("")
        remember(report)
        print("  Layer yaad kar liya: memory/capabilities.json\n")
        return 0 if report.chosen != "none" else 1
    if argv and argv[0] == "--hotkey-check":
        return hotkey_check(argv[1] if len(argv) > 1 else None)
    if argv and argv[0] in ("--shortcut", "--no-shortcut"):
        from ui.startup import desktop_shortcut_path, set_desktop_shortcut

        on = argv[0] == "--shortcut"
        err = set_desktop_shortcut(on)
        if err:
            print(f"Desktop icon: {err}")
            return 1
        link = desktop_shortcut_path()
        print(f"Desktop icon taiyar: {link}" if on else f"Desktop icon hata diya: {link}")
        return 0

    setup_logging()
    registry.discover()
    if argv == ["--due"]:
        return run_due_now()
    text = " ".join(argv)
    meta = meta_text(text)
    if meta is not None:
        print(meta)
        return 0
    res = run_once(text, dry_run=dry)
    show(res)
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
