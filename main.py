"""Buddy entry point. Local PC only.

  python main.py                      -> window: password, on/off, Windows startup
  python main.py --console            -> terminal standby
  python main.py --cli                -> purana seedha tool CLI
  python main.py echo hello           -> ek command chalao aur bahar
  python main.py --dry-run run_command dir
"""
import sys

from core import registry
from core.logger import setup_logging
from ui.buddy import session
from ui.cli import meta_text, repl, run_once, show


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
