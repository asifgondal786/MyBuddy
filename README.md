# JARVIS: Phase 0 + 1 Starter

Brain swappable hai, hands (tools) ready hain. Core ke liye **koi pip package zaroori nahi** (sirf Python 3.10+).

## Chalane ka tareeqa (Windows)
```
cd jarvis
python main.py                 # interactive CLI
python main.py echo salam      # ek command chalao
python main.py --dry-run run_command git push
run.bat                        # venv bana kar chalata hai
```
Optional behtar features: `pip install -r requirements.txt` (psutil, pillow, pyperclip)

Tests: `python -m unittest discover -s tests -t .`  (23 tests)

## CLI example
```
jarvis> tools
jarvis> help process_start
jarvis> write_file path=hello.txt content="salam"
jarvis> read_file hello.txt
jarvis> process_start name=web command="python -m http.server 8000" port=8000
jarvis> process_status
jarvis> process_logs web
jarvis> process_stop web
jarvis> git_status path=E:\Tajir
```

## Tools (Phase 1)
| Risk | Tools |
|---|---|
| safe | echo, read_file, list_dir, search_in_files, process_status, process_logs, git_status, git_diff, system_info, open_url, open_folder, clipboard_get |
| medium | run_command, write_file, edit_file, restore_backup, process_start, process_stop, git_commit, open_app, clipboard_set, screenshot |
| dangerous | delete_file, git_push (aur run_command/process_start agar command mein push/install/rm/deploy wagera ho) |

## Safety (shuru se built-in)
- **Sandbox:** write/commands sirf `config.json` ke `allowed_paths` ke andar. **Apne project folders yahan add karo:**
  ```json
  { "allowed_paths": ["workspace", "E:\\Tajir"] }
  ```
- **Blocklist:** `rm -rf`, `format`, `del /s`, registry edits, shutdown, `curl | sh` wagera kabhi nahi chalenge.
- **Dangerous** par hamesha confirmation; medium par `"confirm_medium": true` se.
- **Backups:** edit/overwrite/delete se pehle `backups/` mein copy; `restore_backup path=...` se undo.
- **Audit log:** `logs/audit.jsonl`. **Dry-run:** `dryrun on` ya `--dry-run`.

## Naya tool add karna
`plugins/` mein ek `.py` file banao (dekho `plugins/example_plugin.py`). Restart par load hoga.
```python
@register
class MyTool(Tool):
    name = "my_tool"; description = "..."; risk_level = Risk.SAFE
    args_schema = {"x": arg("str", "desc", required=True)}
    def run(self, x): return Result.success(x)
```

## Brain ko badalna
`brain/base.py` mein `Brain.decide(text, context) -> Action`. Abhi `DirectBrain` hai (`tool key=value`).
Phase 3: `rule_brain.py` (rapidfuzz, Roman Urdu patterns), Phase 8: `llm_brain.py` (Ollama/API). Executor, tools, safety wahi rahenge.

## Structure
```
core/    models, config, logger, registry, executor
brain/   base.py, direct_brain.py   (rule_brain / llm_brain baad mein)
tools/   shell, files, process, git, system, dummy
safety/  policy.py
projects/ projects.json (Phase 2)   memory/ (state, Phase 5 SQLite)
ui/      cli.py   voice/ (Phase 7)  plugins/  tests/
```

## Agla kaam
Phase 2 (Project Registry: `projects.json`, auto-scan, health check) aur Phase 3 (RuleBrain).
