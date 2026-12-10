"""Simple interactive CLI."""
from __future__ import annotations

import json

from brain.direct_brain import DirectBrain
from core import registry
from core.executor import execute
from core.logger import setup_logging
from core.models import Result, Risk

HELP = """Commands:
  tools                 saare tools ki list
  help <tool>           tool ka usage
  dryrun on|off         pehle bataye, chalaye nahi
  exit                  bahar
Tool chalane ke tareeqe:
  echo hello
  read_file README.md
  run_command dir
  write_file path=a.txt content="hello"
  process_start name=web command="python -m http.server 8000" port=8000
  git_status {"path": "."}
"""


def ask_confirm(tool, args: dict, risk: Risk) -> bool:
    print(f"\n[!] {risk.value.upper()} action: {tool.name} {args}")
    return input("    Allow? [y/N]: ").strip().lower() in ("y", "yes", "haan", "han")


def show(res: Result) -> None:
    if res.ok:
        print(res.output if res.output else "[OK]")
    else:
        if res.output:
            print(res.output)
        print(f"[ERR] {res.error}")


def run_once(text: str, dry_run: bool = False, confirm=ask_confirm) -> Result:
    try:
        action = DirectBrain().decide(text)
    except ValueError as e:
        return Result.failure(f"Samajh nahi aya: {e}")
    if action is None:
        return Result.failure("Khali command.")
    return execute(action, confirm=confirm, dry_run=dry_run)


def repl() -> None:
    setup_logging()
    registry.discover()
    dry = False
    print("Jarvis (Phase 0-1). 'help' likho. 'exit' se bahar.")
    while True:
        try:
            line = input("jarvis> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        low = line.lower()
        if low in ("exit", "quit", "q"):
            break
        if low == "help":
            print(HELP)
        elif low == "tools":
            for t in registry.all_tools():
                print(f"  {t.name:<18} [{t.risk_level.value:<9}] {t.description}")
        elif low.startswith("help "):
            t = registry.get(line.split(None, 1)[1])
            print(t.usage() if t else "Aisa tool nahi.")
        elif low.startswith("dryrun"):
            dry = low.endswith("on")
            print(f"Dry-run {'ON' if dry else 'OFF'}")
        else:
            show(run_once(line, dry_run=dry))
