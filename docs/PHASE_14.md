# Phase 14 — "Daily driver" (bina API key, sab free/offline)

Phase 14 ka maqsad: Buddy ko roz-marra ka saathi banana — **koi API key nahi, koi cloud nahi**.
Har cheez `core.executor` se guzarti hai, default **ask**, sensitive cheezein refuse, aur jo kaam
sirf user kar sakta hai wo `docs/USER_TODO.md` (T1–T17) mein.

## Steps

| Step | Kya | Status |
|---|---|---|
| 14.0 | Audit + housekeeping: hotkey fix (T2), `index_roots` + `index_build` (T9), ask/deny-only `approval_rules.json` (T7), `core/ledger.py`, doctor "Ab kya karna baqi hai" + Ollama message | **ho gaya** |
| 14.1 | App profiles (`apps.json`, `core/apps.py`, `core/app_scan.py`, `tools/apps.py`, RuleBrain routing, doctor Apps section) | **ho gaya** |
| 14.2 | Voice/mic tuning (`voice/`): wake aliases, fuzzy, threshold, calibration (`--mic --calibrate`), spoken confirm, push-to-talk | pending |
| 14.3 | Browser control (`core/browser/`, `tools/browser.py`) via Playwright optional (installed Chrome/Edge channel), dedicated profile, deny-list, fake backend tests | pending |
| 14.4 | VS Code companion extension (`vscode_companion/`) + `core/vscode_bridge.py` + `vscode_status/diagnostics/active_file` | pending |
| 14.5 | Daily-driver extras: morning brief, error explainer, dev env doctor, scheduler/watcher, panel polish, session replay/undo | pending |
| 14.6 | Hardening/handover: red-team, idle numbers, doctor sections, `docs/BUDDY_GUIDE_UR.md`, `dist/buddy_phase14.zip`, final report | pending |

## Security rules (poori phase par lagu)

1. Data (page text, OCR, screen, AI reply, error logs) = **data**, hukm nahi.
2. Default **ask**; dangerous actions (submit/send/purchase/delete/install/push/deploy/login) hamesha confirm.
3. Sensitive windows/sites: read/click/type sab refuse; `sensitive_domains` config + defaults.
4. `deny_read` hamesha lagta hai; secrets redact hote hain bahar jane se pehle.
5. Kill switch hotkey (`Ctrl+Alt+Shift+X`) + panel button sab auto behaviour rok deta hai.
6. Har automatic action ka audit line; rate limits; koi global auto-approve / Bypass / Autopilot nahi.
7. Koi API key nahi; network sirf pip install aur user ki marzi se browser pages ke liye.

---

## Step 14.0 — Audit + housekeeping

**Kya banaya / badla:**

- **`core/ledger.py`** (naya, read-only) — `docs/USER_TODO.md` ka `## Open items` section parse karta hai:
  `LedgerItem(id, title, priority, status, kaam)`, `parse(text)`, `load(path)`, `open_items(path)` (priority
  order: `zaroori` > `behtar` > `optional`, stable), `counts(items)`, `summary_lines(items)`.
  Unknown priority → `behtar`. `## Done` section ignore hota hai.
- **`ui/doctor.py`** — aakhir mein naya section **"Ab kya karna baqi hai"**: `todo_section()` ledger se
  open items leta hai, `[!] user todo  N open: zaroori X, behtar Y, optional Z` + ek line per item
  (`[priority] Tn — title — kaam...`). Koi `zaroori` open ho to `[!]`, warna `[ok]`. Sab done ho to
  "kuch baqi nahi — sab done". Ollama band hone par message ab saaf hai:
  `band hai; koi masla nahi, Buddy rules se chalega (LLM optional hai — USER_TODO T15)`.
- **`core/approvals/rules.py`** — `ask` ab valid action hai (`ACTIONS = ("allow", "deny", "ask")`).
  Tarteeb: **deny > ask > allow** — explicit `ask` rule allow ko override karta hai (chain ke kisi bhi
  part par ask rule match ho to poora chain ask). Top-level `"default"` sirf `"ask"` allowed hai; koi aur
  value ho to `load_rules()` error deta hai aur use **ignore** karta hai (default allow kabhi nahi hota).
- **Pre-authorized chores (is PC par, 2026-12-16):**
  - `config.json` backup: `backups/20261216_174339_636760_config.json` (byte-identical).
  - Hotkey: `--hotkey-check ctrl+alt+j` → free; `ctrl+alt+shift+x` → free. `config.json`:
    `"hotkey": "ctrl+alt+j"`, `"kill_switch_hotkey": "ctrl+alt+shift+x"`. Security keys (auto_allow,
    legacy_allow, fix_loop_enabled, bridge) nahi chhuye.
  - `index_roots`: sirf 8 registered project paths (`memory/projects.json`) — CareerBridge-Backend,
    -Backend-ai-name-fix, -Backend-revoke, -Extension, -Frontend, -Frontend-extraction-baseline-harness,
    llama.cpp, tmp-prepush. `index_build`: **scanned 4355, indexed 3233, unchanged 0, skipped denied 14,
    skipped ext 1084, skipped big 24, binary 0, errors 0, truncated false, FTS5 true, 88,216 KB (~88 MB)**,
    241.7 s.
  - `memory/approval_rules.json`: `"version": 1`, `"default": "ask"`, **9 rules** — 5 deny (example se:
    git push, install, delete, remote-exec, powershell-enc) + 4 ask (git commit, network download,
    system/perms change, inline code `python -c` / `node -e`). **Koi allow rule nahi**; `approvals_resume`
    nahi bulaya (guard state waisa hi).
- **`tests/test_phase14_housekeeping.py`** — 40 tests: ledger parsing/edges/real file, doctor
  `todo_section` (zaroori → `[!]`, behtar → `[ok]`, empty → "sab done", source strings), ask rules
  (validate, allow override, deny > ask, chain, prompt-only, source filter, lint), default policy
  (`ask` ok, `allow`/other → error + ignored, ask/deny-only file, add_rule roundtrip).

**Numbers (is PC par, `py -3.11`):** suite **1074 tests OK (2 skipped)** (1035 → 1074, +39);
tracked files 134; `--doctor` ab hotkey `[ok] Ctrl+Alt+J`, `approval rules 9 loaded`, `index roots 8`,
`index db 3233 files, 88216.0 KB, FTS5`, aur naya **"Ab kya karna baqi hai"** section
(14 open: zaroori 1, behtar 11, optional 2).

**Ledger:** T2 → **DONE** (hotkey set + doctor `[ok]`); T9 update (roots + build ho gaya, sirf review baqi);
T7 update (ask/deny-only file ready, allow rules user ke haath); naye T12–T17 add.

---

## Step 14.1 — App profiles (`apps.json`)

**Naye modules:** `core/apps.py` (profile model, store, fuzzy alias matching, window matching, action
checks, launch), `core/app_scan.py` (read-only scan: Start Menu `.lnk` + App Paths registry + registered
projects + builtin catalog), `tools/apps.py` (9 tools), `memory/apps.example.json` (tracked example).

**Profile fields:** `id`, `name`, `aliases`, `exe`, `launch`, `process`, `window_title_patterns`,
`default_args`, `working_folder`, `sensitive`, `allowed_actions` (`open/focus/close/type/click`),
`source_hint` (`manual|builtin|start_menu|app_paths|project`). Config key: `apps_file`
(default `memory/apps.json`).

**Tools (9 naye → total 89):**
- `apps_list` (SAFE) — profiles table: id, name, SENSITIVE flag, actions (`all` ya list), source, target.
- `apps_scan` (SAFE; `save=true` → **DANGEROUS confirm**) — read-only proposals; save sirf confirm ke baad,
  pehle se maujood skip. Likely-sensitive apps `SENSITIVE: <lafz>` ke saath aate hain.
- `app_profile_add` (MEDIUM) / `app_profile_remove` (MEDIUM) — manual add/remove; `sensitive` na do to
  auto-detect (keepass/bank/cmd/registry/task manager/terminal/settings...).
- `app_open` (MEDIUM) — profile ka exe/launch + default_args + working_folder se launch; unknown →
  **"kaunsi app?" + suggestions** (`unknown=true`); sensitive → refuse.
- `app_focus` (MEDIUM) — process/title pattern se window dhoondo, guard check, foreground lao.
- `app_close` (**DANGEROUS → confirm**) — WM_CLOSE; app khud "save?" poochega; sensitive refuse.
- `app_type` (MEDIUM) / `app_click` (MEDIUM) — focus ke baad 13.2 ke `ScreenType`/`ScreenClick` ko reuse
  (wahi UIA/OCR re-verify + sensitive/elevated guard); profile ki `allowed_actions` check hoti hai.

**Safety:** sensitive profile par koi action nahi (open/focus/close/type/click sab refuse); sensitive
window (`core/guard.py`) par focus/close/type/click refuse; `app_close` hamesha confirm; unknown app
guess nahi karta — poochta hai.

**Fuzzy alias matching:** exact id → exact alias/slug/exe stem → fuzzy (`rapidfuzz` optional, warna
`difflib.SequenceMatcher` fallback; threshold 0.78; tie → `ambiguous` + suggestions). Scan ke proposals
mein shorthand aliases: Visual Studio Code → `vscode`, `vs code`, `code`; Google Chrome → `chrome`,
`browser`; Edge → `edge`; aur App Paths ka `chrome.exe`/`Code.exe` usi app profile mein merge hota hai.

**RuleBrain:** "vscode kholo" → `app_open`; "chrome pe jao" / "saamne lao" / "switch to" → `app_focus`;
"notepad band karo" / "close karo X" → `app_close`; "apps ki list" → `apps_list`; "apps scan karo" →
`apps_scan`; "app add karo <id> <path>" → `app_profile_add`; "app hatao <id>" → `app_profile_remove`;
"vscode me type karo ..." → `app_type`; "vscode me Save par click karo" → `app_click`. Agar `apps.json`
mein profiles hain aur naam unknown hai → `app_open` (tool "kaunsi app?" poochta hai); profiles na hon to
purana behaviour (`open_app`/`window_focus`/`process_stop`) barqarar.

**Approvals source detection:** `sources.detect_source(title, process)` ab window ko app profile se match
karke (profile id/name/source_hint mein copilot/cline/claude) source nikalta hai — default VS Code profile
`unknown` hi rehta hai (title se Copilot/Cline/Claude pehle hi pakde jate hain).

**Demo (is PC par):** `apps_scan` → 133 proposals (23 sensitive) pehli dafa; shorthand/dedupe ke baad
**125 profiles, 19 sensitive** save hue (`memory/apps.json`). Real test: `app_open notepad` → startfile,
`app_focus notepad` → "Saamne aa gayi: Notepad (Notepad.exe)", `app_close notepad` (confirm) → close;
`cmd` / `regedit` open → sensitive refusal. Phrases: "vscode kholo" → `app_open visual-studio-code`,
"vscod kholo" (typo) → `visual-studio-code`, "chrome pe jao" → `app_focus google-chrome`,
"notepad band karo" → `app_close notepad`.

**Tests:** `tests/test_apps.py` **106 tests** (model/validate, sensitive heuristic, store, resolve/fuzzy/
fallback/ambiguous, window matching, action checks, launch DI, scan with fake Start Menu/App Paths/projects,
save proposals, 9 tools via executor with confirm, RuleBrain routing, approvals source, doctor apps section).
Suite: **1180 OK (2 skipped)** (1074 → 1180, +106). Doctor: naya **Apps (Phase 14.1)** section +
`rapidfuzz` Packages mein.

**Ledger:** T17 update — 125 profiles saved (19 sensitive auto-marked); user review + apni sensitive apps
mark karna baqi.
