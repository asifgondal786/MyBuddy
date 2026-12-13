"""Buddy entry point. Local PC only.

  python main.py                      -> window: password, on/off, Windows startup
  python main.py --console            -> terminal standby
  python main.py --cli                -> purana seedha tool CLI
  python main.py --due                -> jo routines due hain, chala kar bahar
  python main.py echo hello           -> ek command chalao aur bahar
  python main.py --dry-run run_command dir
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


def main(argv: list[str]) -> int:
    dry = False
    if argv and argv[0] == "--dry-run":
        dry, argv = True, argv[1:]
    if not argv:
        try:
            from ui.window import BuddyApp
        except ImportError as e:  # tkinter na ho to CLI se kaam chalao
            print(f"Window nahi khul sakti ({e}). Terminal standby shuru kar raha hoon.")
            session()
            return 0
        BuddyApp().run()
        return 0
    if argv == ["--console"]:
        session()
        return 0
    if argv == ["--cli"]:
        repl()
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
