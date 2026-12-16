# Phase 14 — "Daily driver" (bina API key, sab free/offline)

Phase 14 ka maqsad: Buddy ko roz-marra ka saathi banana — **koi API key nahi, koi cloud nahi**.
Har cheez `core.executor` se guzarti hai, default **ask**, sensitive cheezein refuse, aur jo kaam
sirf user kar sakta hai wo `docs/USER_TODO.md` (T1–T17) mein.

## Steps

| Step | Kya | Status |
|---|---|---|
| 14.0 | Audit + housekeeping: hotkey fix (T2), `index_roots` + `index_build` (T9), ask/deny-only `approval_rules.json` (T7), `core/ledger.py`, doctor "Ab kya karna baqi hai" + Ollama message | **ho gaya** |
| 14.1 | App profiles (`apps.json`, `core/apps.py`, `tools/apps.py`) | pending |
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
