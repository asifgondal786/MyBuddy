"""Simple interactive CLI."""
from __future__ import annotations

import json

from brain import make_brain
from core import registry
from core.logger import setup_logging
from core.memory import safe_memory
from core.models import Result, Risk
from core.planner import run_plan

HELP = """Commands:
  tools                 saare tools ki list
  projects              registry ke projects
  help <tool>           tool ka usage
  dryrun on|off         pehle bataye, chalaye nahi
  exit                  bahar
Seedha tool:
  echo hello
  read_file README.md
  write_file path=a.txt content="hello"
  project_start name=tajir
Yaaddasht (Phase 5):
  yaad rakho tajir-port = 3000
  yaad rakho mera naam Ali hai
  yaad hai tajir
  bhool jao tajir-port
  history
  memory
Aam bol chaal (RuleBrain):
  projects dikhao
  tajir chalao            (registry ka project)
  tajir band karo
  folder kholo E:\\Tajir
  google.com kholo
  notepad kholo
  server logs web
  git status
  haal batao
Ek jumle mein kai kaam (Phase 6):
  tajir chalao aur browser mein localhost:3000 kholo
  git status aur git diff
  projects dikhao phir history
Routines — waqt wale kaam (Phase 9):
  har roz 9 baje projects health
  har 30 minute memory
  routines dikhao
  routine chalao projects-health
  routine hatao projects-health
"""


def ask_confirm(tool, args: dict, risk: Risk) -> bool:
    print(f"\n[!] {risk.value.upper()} action: {tool.name} {args}")
    try:
        answer = input("    Allow? [y/N]: ")
    except (EOFError, KeyboardInterrupt):  # non-interactive / Ctrl+C = mana (default deny)
        print()
        return False
    return answer.strip().lower() in ("y", "yes", "haan", "han")


def show(res: Result) -> None:
    if res.ok:
        print(res.output if res.output else "[OK]")
    else:
        if res.output:
            print(res.output)
        print(f"[ERR] {res.error}")


def meta_text(line: str) -> str | None:
    """help / tools / projects — ye tool nahi hain, seedha text wapas."""
    low = line.strip().lower()
    if low == "help":
        return HELP
    if low == "tools":
        return "\n".join(
            f"  {t.name:<18} [{t.risk_level.value:<9}] {t.description}" for t in registry.all_tools()
        )
    if low == "projects":
        res = run_once("project_list")
        return res.output if res.ok else f"[ERR] {res.error}"
    if low in ("routines", "routine"):
        res = run_once("routine_list")
        return res.output if res.ok else f"[ERR] {res.error}"
    return None


def run_once(text: str, dry_run: bool = False, confirm=ask_confirm, source: str = "cli") -> Result:
    if text.strip():
        mem = safe_memory()
        if mem:
            mem.log_turn(text, source)
    try:
        actions = make_brain().plan(text)
    except ValueError as e:
        return Result.failure(f"Samajh nahi aya: {e}")
    if not actions:
        return Result.failure("Samajh nahi aya. 'help' dekho ya seedha tool ka naam likho.")
    return run_plan(actions, confirm=confirm, dry_run=dry_run).as_result()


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
        elif low == "projects":
            show(run_once("project_list"))
        elif low.startswith("help "):
            t = registry.get(line.split(None, 1)[1])
            print(t.usage() if t else "Aisa tool nahi.")
        elif low.startswith("dryrun"):
            dry = low.endswith("on")
            print(f"Dry-run {'ON' if dry else 'OFF'}")
        else:
            show(run_once(line, dry_run=dry))
