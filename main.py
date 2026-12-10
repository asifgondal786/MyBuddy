"""Jarvis entry point.

  python main.py                      -> interactive CLI
  python main.py echo hello           -> ek command chalao aur bahar
  python main.py --dry-run run_command dir
"""
import sys

from core import registry
from core.logger import setup_logging
from ui.cli import repl, run_once, show


def main(argv: list[str]) -> int:
    dry = False
    if argv and argv[0] == "--dry-run":
        dry, argv = True, argv[1:]
    if not argv:
        repl()
        return 0
    setup_logging()
    registry.discover()
    res = run_once(" ".join(argv), dry_run=dry)
    show(res)
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
