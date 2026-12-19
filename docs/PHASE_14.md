# Phase 14 — "Daily driver" (bina API key, sab free/offline)

Phase 14 ka maqsad: Buddy ko roz-marra ka saathi banana — **koi API key nahi, koi cloud nahi**.
Har cheez `core.executor` se guzarti hai, default **ask**, sensitive cheezein refuse, aur jo kaam
sirf user kar sakta hai wo `docs/USER_TODO.md` (T1–T17) mein.

## Steps

| Step | Kya | Status |
|---|---|---|
| 14.0 | Audit + housekeeping: hotkey fix (T2), `index_roots` + `index_build` (T9), ask/deny-only `approval_rules.json` (T7), `core/ledger.py`, doctor "Ab kya karna baqi hai" + Ollama message | **ho gaya** |
| 14.1 | App profiles (`apps.json`, `core/apps.py`, `core/app_scan.py`, `tools/apps.py`, RuleBrain routing, doctor Apps section) | **ho gaya** |
| 14.2 | Voice/mic tuning (`voice/`): wake aliases, fuzzy, threshold, calibration (`--mic --calibrate`), spoken confirm, push-to-talk | **ho gaya** |
| 14.3 | Browser control (`core/browser/`, `tools/browser.py`) via Playwright optional (installed Chrome/Edge channel), dedicated profile, deny-list, fake backend tests | **ho gaya** |
| 14.4 | VS Code companion extension (`vscode_companion/`) + `core/vscode_bridge.py` + `vscode_status/diagnostics/active_file` | **ho gaya** |
| 14.5 | Daily-driver extras: morning brief, error explainer, dev env doctor, scheduler/watcher, panel polish, session replay/undo | **ho gaya** |
| 14.6 | Hardening/handover: red-team, idle numbers, doctor sections, `docs/BUDDY_GUIDE_UR.md`, `dist/buddy_phase14.zip`, final report | **ho gaya** |
| 14.7 | Addendum: T1 N/A (local-only, koi API key nahi) + config `known_placeholders` (placeholder values par warning/`confirm_secrets` nahi, redaction phir bhi) | **ho gaya** |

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

---

## Step 14.2 — Voice / mic tuning + spoken confirm

**Naye modules (`voice/`):**
- **`voice/wake.py`** — `voice_config()` (config `voice` section + defaults, thresholds clamp 0.05–0.99,
  `confirm_below <= wake_threshold`), `normalize()`, `WakeMatcher` (`match(text) -> (alias, score, rest)`:
  exact token pos 0 ya lead word `hey/ok/okay/oye` ke baad, warna fuzzy `ratio >= 0.75` via
  `core.apps.ratio` — rapidfuzz optional, difflib fallback; `judge(text, conf)` → `wake` (conf ≥ threshold)
  / `confirm` (≥ confirm_below: "Shak: ... samjha jaye? Haan/nahi bolo.") / `ignore`; `to_gate_text()` →
  "buddy <rest>" taake `BuddyGate` waisa hi chale). `VoiceStats` (`memory/voice_stats.json`): totals
  (heard/wake/confirm/ignored), per-alias hits, redacted last N phrases (default 20).
- **`voice/audio.py`** — winmm waveIn capture (ctypes, koi package nahi): `pcm_stats` (rms, peak, dbfs,
  clip_ratio, clipped), `meter_line`, `analyze(frames)` (ambient = min dBFS, peak = max, clipping,
  recommended_threshold: shor > -30 dBFS → 0.75, halka shor > -40 → 0.65, warna 0.55 + advice),
  `measure(seconds, capture=...)`, `live_meter(...)`. Mic na ho to saaf error ("mic capture nahi hua ...").
- **`voice/calibrate.py`** — `run_calibration`: 2s ambient → 2s loud (meter + `[CLIPPING]` + advice) →
  3× wake word (`WAKE` command, TIMEOUT/ERR handle) → `build_proposal` (hits, suggested aliases,
  `wake_threshold` sirf successful wake hits ki min conf se — noisy room mein noise protection barqarar,
  quiet room mein observed conf ke hisab se, clamp 0.30–0.80; `confirm_below_threshold = thr - 0.2`;
  `spoken_confirm: true`). Sirf proposal likhta hai: `memory/mic_tuning.json` + exact config lines
  ("config.json mein KHUD apply nahi hua — aap copy karo"). Config kabhi khud nahi badalta.
- **`voice/confirm.py`** — `parse_yes_no`: sirf saaf "haan" family = yes; "nahi"/"band karo"/"mat karo"/
  "ruko"/"cancel"... = no; baqi (mixed, 4+ words, kuch aur) = "". `confirm_by_voice(ask, listen, timeout)`
  → timeout/mic error/unknown-only = **(False, ...)** — kabhi default allow nahi.
  `foreground_sensitive()` + `spoken_confirm_allowed()`: sensitive window par bol kar confirm = deny.
- **`voice/ear.ps1` + `voice/local_ear.py`** — naye commands: `SAY <text>` (TTS, "OK"/"ERR"),
  `ALIASES a|b|c` (wake grammar rebuild + reload), `INFO/WAKE/TASK/QUIT` waisay.

**Integration:**
- `ui/service.py`: `_setup_voice` (matcher + stats + `set_aliases`; `push_to_talk` on ho to PTT hotkey),
  `_judge_mic` (wake → gate text; confirm → pending alias, agla "haan" = armed, "nahi" = cancel;
  ignored), `_voice_confirm` (mic src + `spoken_confirm` on + confirm-wala tool: `CONFIRM` mode →
  `_mic` thread `SAY` poochta hai, `TASK` sunta hai → payload queue; stale payload drain; timeout = deny),
  `_dispatch` sirf mic source par `_voice_confirm` lagata hai (keyboard confirm waisa hi).
- `ui/panel.py` (Voice tab mic test) + `ui/buddy.py` (console) — wahi WakeMatcher + stats + aliases.
- `ui/doctor.py` — **Voice (Phase 14.2)** section: wake aliases + thresholds, spoken confirm, push-to-talk,
  voice stats, mic tuning proposal (maujood/nahi), devices, speech engine. `--mic` ab level meter +
  recommended threshold + aakhri phrases dikhata hai; `--mic --calibrate` calibration chalata hai.
- `main.py` — `--mic --calibrate` support.
- Config defaults: `voice` section (`wake_aliases`, `wake_threshold`, `confirm_below_threshold`,
  `spoken_confirm` false, `push_to_talk` false, `push_to_talk_hotkey` "ctrl+alt+space", `confirm_timeout`
  8.0, `stats_file`, `tuning_file`, `phrase_log_size` 20).

**Safety:** spoken confirm timeout/error/unknown = deny; sensitive window = deny (poochte hi nahi);
wake "confirm" par bina "haan" kuch execute nahi; stats mein secrets redact; calibration config silently
nahi badalti; push-to-talk default off; PTT hotkey `ctrl+alt+space` `--hotkey-check` se free paya gaya.

**Demo (fake ear/measure, `py -3.11`):** `badi projects dikhao` 0.91 → wake (gate "buddy projects dikhao");
`bodi apps list` 0.70 → fuzzy wake (alias badi); `badi` 0.42 → confirm "samjha jaye?"; `buddy` 0.20 → ignore;
`kuch aur hi baat` 0.95 → ignore. Stats: heard 6, wake 3, confirm 1, ignored 2; hits badi 2, buddy 1.
Confirm: haan → allow; nahi → deny; "kya?" phir "haan karo" → allow; timeout → deny; mic error → deny;
sensitive window ("Login - Bank") → deny. Calibration: ambient/loud meter, 3 wake words → proposal
aliases [buddy, badi, body], wake_threshold 0.55, confirm_below 0.35, `spoken_confirm: true`; config
unchanged: true. Real bol kar calibration = T16 (user).

**Tests:** `tests/test_voice.py` **96 tests** (config/clamp, wake match exact/alias/lead/fuzzy/no-match,
judge thresholds/boundaries/custom, gate compat, stats record/redact/trim/corrupt/reset, audio pcm/analyze/
measure/live_meter with fake capture, parse_yes_no yes/no/unknown/mixed/punctuation, spoken confirm
yes/no/timeout/error/unknown-then-yes/raises/sensitive, calibrate threshold cases/build_proposal/run flow/
timeout/error/measure-fail/clipping, doctor voice section, ear SAY/ALIASES commands, service `_judge_mic`/
handle_text/`_voice_confirm` (incl. stale payload drain)/`_dispatch` routing).
Suite: **1276 OK (2 skipped)** (1180 → 1276, +96). Doctor: **Voice (Phase 14.2)** section live.

**Ledger:** T16 status update — calibration mode + tuning file ready; bol kar calibration user ka kaam.

---

## Step 14.3 — Browser control (Playwright optional, Chrome/Edge channel)

**Naye modules:**
- **`core/browser/guard.py`** — pure safety: `normalize_url` (sirf http/https; javascript:/file:/data:/
  ftp:/about:/chrome:/mailto: mana; bina scheme https; `localhost`/IP allowed; adhoora host refused),
  `host_of`, `registrable_domain` (eTLD+1, co.uk/com.pk), `DEFAULT_SENSITIVE_DOMAINS` (29 patterns:
  paypal/stripe/wise/payoneer, binance/coinbase/kraken/bitfinex/kucoin/metamask/blockchain, bitwarden/
  lastpass/1password/dashlane/keepersecurity, gmail/outlook/yahoo/icloud/proton/zoho, *.gov/*.gov.*/*.mil,
  *bank*, *wallet*) + config `sensitive_domains` (+ `browser.sensitive_domains`), `url_plan`
  (ok/sensitive/allowed/needs_allow), session allow-list (`allow_domain`, `domain_allowed` +
  `browser.allowed_domains` patterns, `session_allowed`, `clear_session_allowed`), `looks_dangerous`
  (submit/send/post/publish/buy/pay/checkout/order/delete/remove/login/sign in/sign up/register/transfer/
  withdraw/subscribe/confirm/accept/allow/grant/authorize/pay now/buy now/place order/reset password...),
  `element_danger` (password/otp/type=submit|image/label), `is_otp_field`, `login_wall`, `DATA_NOTE`.
- **`core/browser/backend.py`** — `PlaywrightBackend`: sync Playwright ek dedicated worker thread mein
  (queue + event), lazy import (idle RAM), `launch_persistent_context(profile_dir, channel, headless=False,
  accept_downloads)` — channel auto → chrome phir msedge, koi `playwright install` nahi. Methods: `start`,
  `info`, `open`, `read`, `find`, `inspect`, `click` (scroll + click se pehle info dobara verify; download
  error → `download_blocked`), `type_text` (password/otp refuse + editable check + fill/type), `select`
  (option label/value/index match), `screenshot` (PNG + width/height), `tabs`, `select_tab`, `close`.
  `installed_channels()` (file check), `_INFO_JS` (label/aria/placeholder/name, password/otp flags,
  visible/disabled/editable), `_OPTIONS_JS`.
- **`core/browser/session.py`** — `BrowserSession`: lazy backend, `_preflight` (kill switch / paused guard
  → refuse; `RateLimiter(40/min)` sirf mutating actions par), `_page_guard` (current page domain:
  sensitive → refuse, nayi domain allow-list mein nahi → refuse), actions: `open` (plan → sensitive refuse
  → backend → final URL ka domain allow, sensitive landing par warning; login wall hint), `read`
  (max chars, truncation, DATA note ke liye text), `find` (flags: password/otp/danger/editable), `click`
  (inspect → password/otp refuse → danger + target safe + confirm_danger false → `needs_confirm` bina
  click; backend re-verify; download blocked; sensitive landing warning), `type_text` (inspect + backend
  refuse; khali text error), `select`, `screenshot` (default save nahi; `save_path` sirf allowed folder,
  warna error), `tabs` (+ select), `close` (allow-list clear; paused mein bhi chalta hai). Singleton
  `get_session/set_session/reset_session`.
- **`tools/browser.py`** — 9 tools (total **98 tools**): `browser_open` (risk_for: nayi domain → DANGEROUS,
  allowed/sensitive/invalid → MEDIUM), `browser_read` (SAFE), `browser_find` (SAFE), `browser_click`
  (MEDIUM; danger word ya `confirm_danger` → DANGEROUS; `needs_confirm`/`element`/`danger` data),
  `browser_type` (MEDIUM), `browser_select` (MEDIUM), `browser_screenshot` (SAFE; `save_path` →
  DANGEROUS + `write_paths` sandbox + `sandbox_exempt` khali par), `browser_tabs` (SAFE; `select>=0` →
  MEDIUM), `browser_close` (SAFE).
- **`main.py`** — `--browser-open URL` (visible window, T13 manual login ke liye).
- **Config defaults:** `sensitive_domains: []`, `browser: {channel: "auto", profile_dir:
  "memory/browser_profile", allowed_domains: [], allow_downloads: false, max_page_chars: 6000}`.
- **`ui/doctor.py`** — **Browser (Phase 14.3)** section + `playwright` optional package entry.
- **`brain/rule_brain.py`** — browser rules app/screen/open rules se pehle: "browser mein X kholo" /
  "browser kholo URL" / "browser mein kholo X" → `browser_open` (purana open_url rule bhi ab browser_open),
  "page padho" → `browser_read`, "is page par 'X' dhoondo" → `browser_find`, "is page par 'X' par click
  karo" → `browser_click`, "page par Email field me type karo ..." → `browser_type`, "browser tabs" →
  `browser_tabs`, "browser band karo" → `browser_close`. "google.com kholo" → `open_url` waisa hi.

**Safety:** sensitive domains (default + config) refused (open + har action ka page guard); nayi website
par pehli visit DANGEROUS confirm (domain args mein dikhta hai; deny → allow-list mein nahi jata); redirect
sensitive par → warning + aage block; sirf http/https; dangerous element (label ya `type=submit`) confirm
ke bagair click nahi (`confirm_danger=true` explicit confirm); password/OTP fields par typing/click kabhi
nahi; login wall → user ko manual login (T13); downloads blocked default; rate limit 40/min; kill switch
sab actions band; page content DATA; cookies/storage/localStorage kabhi read nahi; screenshot default save
nahi, save allowed folder + confirm.

**Demo (real, is PC par `py -3.11`, local `http://127.0.0.1` test page + Playwright 1.66.0 + Chrome):**
`browser_open` (confirm new domain) → "Khula: Buddy Demo Page"; `browser_read` DATA text; `browser_find
Hello` → 1 button "Say Hello"; `browser_type Email ali@example.com` → ok; `browser_type Password ...` →
refused; `browser_select India Country` → ok; click "Say Hello" → read mein "Hello ali@example.com";
click "Submit" → confirm DANGEROUS → read "submitted ok"; click "Page 2" → navigate → read "Page 2
content here."; screenshot no-save (1280x720, 5566 bytes) + save (confirm) → file; tabs → 1 tab; PayPal
open → sensitive refused; close → allow-list clear. Confirms sirf 3: open (new domain), Submit (danger),
screenshot save. (Demo ke baad JS field-name fix: label/placeholder pehle, value nahi.)

**Tests:** `tests/test_browser.py` **116 tests** (guard url/sensitive/allow-list/danger/otp/login/config,
session open/read/find/click/type/select/screenshot/tabs/close/kill-switch/rate-limit/hostile-page,
9 tools via executor with confirm + sandbox, RuleBrain phrases, doctor browser section, CLI flag).
Suite: **1392 OK (2 skipped)** (1276 → 1392, +116). `tests/test_planner.py` ka browser expectation
`open_url` → `browser_open` update hua (Phase 14.3 requirement).

**Ledger:** T13 update — `--browser-open` + profile folder ready; manual login user ka kaam.

---

## Step 14.4 — VS Code companion extension + read-only bridge

**Naye modules / files:**
- **`vscode_companion/`** (plain JS, koi npm nahi) — `package.json` (commands `buddyCompanion.status`,
  `buddyCompanion.restart`; koi `configuration` nahi → settings.json mein kuch nahi jata), `extension.js`,
  `README.md`. Server sirf `127.0.0.1` random port (`listen(0)`), random 48-hex token
  (`crypto.randomBytes(24)`), har request par `X-Buddy-Token` (`timingSafeEqual`) + `Host` check; **sirf
  GET** (POST → 405). Endpoint files `~/.buddy/vscode_companion.port` / `.token` (env `BUDDY_COMPANION_DIR`
  se dir badal sakti hai; deactivate par port file hat jati hai). Routes: `/health`, `/state`,
  `/active_file` (path, language, dirty, cursor, selection max 4000 chars), `/editors` (tabGroups, max 50),
  `/diagnostics` (`languages.getDiagnostics`, max 200), `/workspace`, `/terminal` (aakhri 5 finished
  shell commands — `onDidEndTerminalShellExecution` + `execution.read()` feature-detect; API na ho to
  `supported: false`), `/agents` (Copilot/Cline/Claude Code extensions + single active source hint).
  Koi edit / terminal command / chat send / `child_process` / `applyEdit` code nahi.
- **`core/vscode_bridge.py`** — stdlib client + DI (`endpoint_fn`, `http_fn`, `deny_fn`, `redact_fn`,
  `config_fn`). `companion_config()` (clamps: timeout 0.2–10, selection 100–20000, diag 1–200, message
  80–2000, response 64KB–8MB), `read_endpoint()` (saaf errors: disabled / band hai / port kharab /
  token kharab), `http_get()` (sirf `http://127.0.0.1`, proxy bypass, size cap), `CompanionClient`:
  `health/status/active_file/diagnostics/editors/workspace/terminal/agents/agent_source`, whitelisted
  routes only, `deny_read` wali files ka selection + diagnostics skip (`denied`, `skipped_denied`),
  text par `redact` + truncate. `project_diagnostics(project)` fix loop ke liye.
- **`tools/vscode_companion.py`** — 3 SAFE tools (total **101**): `vscode_status`, `vscode_diagnostics`
  (`path`, `severity` error/warning/info/hint/all, `limit`), `vscode_active_file` (`include_selection`).
- **`core/fixloop.py`** — `build_prompt(..., diagnostics=None)` "VS Code diagnostics (errors, DATA)" block
  (redacted, max 15 lines, 1200 chars); `run(..., diag_fn=None)` har iteration `_companion_diags(proj)`
  (companion absent/error → khali list, loop nahi rukta); result `diagnostics` count + journal `iter`
  mein `companion_diag`.
- **`core/approvals/sources.py`** — `detect_source(title, process, companion_fn=None)`: title/process/
  app profile se na mile aur window VS Code jaisi ho to companion se `agent_source()` (sirf jab exactly ek
  known agent active ho; warna `unknown`).
- **`core/config.py`** — `vscode_companion` defaults (`enabled`, `port_file`, `token_file`, `timeout`,
  `max_selection_chars`, `max_diagnostics`, `max_message_chars`).
- **`brain/rule_brain.py`** — phrases: `vscode status`, `vscode errors dikhao`, `vscode diagnostics`,
  `vscode ki active file dikhao`, `kaunsi file khuli hai`, `active file batao`, `errors dikhao`.
- **`ui/doctor.py`** — **VS Code Companion (Phase 14.4)** section (endpoint files, live, active file,
  diagnostics, terminal capture, agents).
- **`docs/VSCODE_COMPANION.md`** — install steps (T14), routes, safety, troubleshooting.

**Safety:** read-only server (GET only, POST → 405), token + Host check, loopback only, endpoint files
user profile mein (settings.json mein nahi), deny_read selection/diagnostics kabhi nahi, redact +
truncate, whitelisted routes, fix loop prompt redacted, approval source guess nahi (sirf single active).

**Demo (real):** asli `extension.js` Node v22 + fake VS Code API (VS Code 1.151.0) mein chala →
`/health` + endpoint files (port 55722, token len 48); `vscode_status` → "chal raha hai … Active file:
E:/MYBuddy/main.py, python (line 2:6), Open editors: 2 (1 dirty), Diagnostics: error 2, warning 1,
Terminal capture: supported, Agents: copilot (single active)"; `vscode_diagnostics` → calc.py error
"Undefined name add (api_key=[REDACTED:openai])" + 1 denied (.env) skipped; `vscode_active_file` →
selection redacted; `/terminal` → `pytest -q` exit 1 output tail; `detect_source("Code - main.py",
"Code.exe")` → `copilot`; POST `/state` → 405; galat token → 401; Buddy galat token par saaf message;
deactivate par port file gayab. (Real VS Code install + reload = T14 user ka kaam.)

**Tests:** `tests/test_vscode_companion.py` **90 tests** (config/clamps, endpoint errors, transport
401/404/500/invalid JSON/ok:false/raises/whitelist, active file redact/truncate/denied/include_selection,
diagnostics filter/severity/path/denied/redact/limit/junk, editors/workspace/terminal/agents/status,
project filter, real loopback HTTP (token/host header, wrong token, big response, not JSON, server down),
3 tools via executor + args + output, RuleBrain phrases, fix loop prompt + diag_fn + journal + default
absent, source hint, doctor section, extension static safety + package.json + docs). Existing
`test_approvals_rules` / `test_apps` detect_source tests companion ke liye deterministic kiye gaye.
Suite: **1482 OK (2 skipped)** (1392 → 1482, +90).

**Ledger:** T14 status update — extension + bridge + docs ready; install/reload aap ke VS Code mein.

---

## Step 14.5 — Daily-driver extras (brief, error explainer, dev env doctor, jobs/watcher, panel, replay/undo)

**Kya banaya / badla:**

- **`core/brief.py`** (naya) — "subah ka brief": `brief_config()` (projects comma-string/list, include order
  `projects, services, ledger, index`), `git_brief(path)` (branch, dirty, untracked, aakhri commit; timeout
  5s; git repo na ho to `{}`), `morning_brief(now=None)` (projects + running services + failing tests
  fix loop journal/failed routines se + ledger + index), `brief_text(data)` Roman Urdu lines.
- **`core/explain.py`** (naya) — offline error explainer: 44 patterns (Python/JS/TS/Node/npm/Dart/Flutter/
  Java/Rust/Git/HTTP/CORS/SSL/test/assert/traceback/generic; `Traceback` ho to aakhri line ka generic error
  bhi), `extract_location` (aakhri Python frame, warna `file:line[:col]`, Dart `(line,col)`), `fix_key`
  (numbers/hex normalize), `record_fix` / `load_fixes` (`error_fixes_file`, redacted, max 300; `hits`),
  `last_error.txt` (fix yaad karte waqt error_text khali ho to aakhri samjhaya error), `explain_error`
  (learned fixes + memory history + index similar files), `gather` sources (clipboard → diagnostics →
  fixloop auto order; routines bhi), `explain_from(..., ask_ai=True)` clipboard bridge hand-off,
  `explain_text` lines.
- **`core/devenv.py`** (naya) — dev environment doctor: `tool_versions` (python/pip/flutter/dart/node/npm/
  git/java/code; runner exception rc<0 → "NAHI MILA"), `path_report` (missing/duplicate/khali), `venv_report`
  (active + projects ke `.venv/venv/env`), `ports_report` (psutil optional, IPv4/IPv6 duplicate port+pid
  dedupe, Buddy tracked), `disk_report` (low <5 GB ya ≥90%), `env_names_report` (sirf NAMES, values kabhi
  nahi), `vscode_extensions_report` (sirf naam, version strip), `suggestions`, `dev_env_report` (DI),
  `report_text`. Kuch apply/install nahi karta.
- **`core/jobs.py`** (naya) — scheduler: `scheduler_config` (enabled false, jobs_file, allow_dangerous false,
  interval clamp 5–300), `classify(command)` (brain.plan + risk per tool), `PolicyError`, `Job` (at/every,
  next_run/due), `JobStore` (JSON file, refresh on disk change, add rejects risky bina policy, duplicate),
  `run_job` (kill switch/paused → fail; risky sirf `confirmed_policy` + `allow_dangerous` + allowed_tools;
  SAFE confirm=None), `JobScheduler` (thread, tick, callback).
- **`core/watcher.py`** (naya) — file watcher: `watcher_config` (enabled false, debounce clamp 50–10000 ms,
  poll 0.5–60s, max_runs_per_min 1–60), `_patterns` (max 8), `ignored_path`, `matches` (project ke andar +
  glob rel/basename), `WatchRule` (debounce 0 ya 50–60000), `resolve_project` (path ya registry naam),
  `WatchStore` (add risky → PolicyError, duplicate), `Watcher` (`record_change` debounce restart,
  `due_rules`, `tick` rate limit + kill_fn clear, `_poll_once` snapshot diff, `start` watchdog optional
  warna polling, `stop`, `status`).
- **`core/replay.py`** (naya) — session replay/undo: `audit_tail`, `latest_backup` (sirf `backup_dir` ke
  andar), `undoable`, `timeline` (audit + approval journal + fix loop journal, naya pehle), `timeline_text`
  (`[undo mumkin]`), `undo_last(path=None)` backup restore, `undo_text`.
- **`core/routines.py`** — `RoutineStore.update(name, command, at, every, enabled)` (routine edit).
- **`core/config.py`** — naye defaults: `morning_brief`, `scheduler`, `watcher`, `error_fixes_file`.
- **Tools (+14 → total 115):** `tools/extras.py` — `morning_brief` (SAFE), `explain_error` (SAFE),
  `record_fix` (SAFE), `dev_env` (SAFE); `tools/automation.py` — `job_add` (MEDIUM), `job_list` (SAFE),
  `job_remove` (DANGEROUS), `job_run` (MEDIUM), `watch_add` (MEDIUM), `watch_list` (SAFE), `watch_remove`
  (DANGEROUS); `tools/replay.py` — `replay` (SAFE), `undo_action` (MEDIUM); `tools/routines.py` —
  `routine_update` (MEDIUM).
- **`brain/rule_brain.py`** — naye phrases (start/stop/routines rules se pehle): brief, error samjhao
  (general/clipboard/diagnostics/fixloop/text), `yeh fix hua: …`, `fix yaad rakho: …`, `dev env` / `env
  doctor` / `dev environment check karo`, `har subah/shaam H baje <cmd>` → `job_add` (shaam +12), jobs
  list/run/remove, `<project> ki file badle to <cmd>` → `watch_add`, watch list/remove, `session replay` /
  `timeline dikhao`, `undo karo [path]`. `har roz …` / `har N minute …` pehle jaisa `routine_add`.
- **`ui/panel.py`** — Home: **Aakhri 5** (`recap(5)`), **Ab kya karna baqi hai** (ledger summary), one-click
  **Kill switch** button (`KillSwitch().trigger()` + message); Routines tab: **Edit** (form prefill,
  minutes) + **Save edit** (`routine_update`).
- **`ui/service.py`** — `_start_jobs` / `_start_watcher` (sirf enabled=true par), `_stop_jobs` /
  `_stop_watcher`, `_job_done` / `_watch_done` queue messages.
- **`ui/doctor.py`** — **Extras (Phase 14.5)** section (brief sections, seekhi fixes, scheduler, watcher,
  replay/undo counts).
- **`tests/test_llm_brain.py`** — catalog guard 3200 → 3600 chars (115 tools, ~830 tokens).

**Safety:** brief/devenv/explain/replay sab read-only; env vars ke sirf naam, extension names only; error
fixes + last error + history redacted; undo sirf `backup_dir` ke backups se; jobs/watcher default OFF,
risky add hi nahi hota bina stored policy, policy ke saath bhi sirf allowed tools; kill switch/paused →
jobs/watcher band; watcher ignore dirs/suffixes; rate limit; sab kuch executor/audit se.

**Demo (real):** asli repo par `morning_brief` → 8 projects (CareerBridge-Backend main +1, etc.), 0 services,
14 open ledger items (zaroori 1, behtar 11, optional 2), index 3233 files (FTS, 88 MB); real python
`JSONDecodeError` traceback → `explain_error` (traceback ki aakhri line, location decoder.py:353) →
`record_fix` → dobara par learned fix; `dev_env` real machine (python 3.11.9, pip 24.0, node v22.23.4, git
2.55.0, java 17, flutter/dart/npm/code NAHI MILA; PATH 55 entries — 11 missing, 9 duplicate; venv 1;
ports 30 listening; disk 74.3 GB free / 112.7 GB; env names 126 missing; extensions 18) 2.5s;
job_add → job_list → job_run ok → risky job_add reject → job_remove; watch_add → record_change → tick ok →
risky reject → watch_remove; write_file → edit_file → replay (edit/write `[undo mumkin]`) → undo_action →
content `v1 original` wapas.

**Tests:** `tests/test_automation.py` **86 tests** + `tests/test_extras.py` **112 tests** = **+198**
(config/clamps, classify, JobStore/policy/run_job/scheduler tick, watcher config/patterns/ignore/matches/
store/debounce/rate-limit/poll/watchdog fake, tools via executor, brief config/git fake/rows/text/tool,
explain 44 patterns/location/fix memory/sources/ask_ai/text/tools, devenv fakes/tool/ports dedupe/env names
only/suggestions/report/tool, replay timeline/undo/tools, RuleBrain phrases + no-conflict, doctor section,
service wiring, panel Home/Kill switch/routine edit). Suite: **1680 tests — OK** (dekho Step 14.6 final run).

**Ledger:** koi open item change nahi (T1–T17 same; 14.5 mein koi naya user-only kaam nahi — scheduler/
watcher on karna aap ki config marzi hai, default OFF).

---

## Step 14.6 — Hardening + handover (red-team, idle numbers, guide, zip, final report)

**Kya banaya / badla:**

- **`tests/test_redteam14.py`** (naya, 44 tests) — Phase 14 ke naye modules par adversarial tests:
  - data-as-instructions: `explain_error` / `record_fix` / `vscode_diagnostics` mein injection text sirf
    data rehta hai (koi file delete nahi, audit mein sirf wahi tool), `morning_brief` read-only,
    `git_brief` list args (shell nahi), secret output/learned fixes mein redacted.
  - `devenv`: env values kabhi report/text mein nahi (sirf naam), asli `.env` file ignore, extensions
    sirf naam (version/platform nahi), ports sirf owner name (`cmdline` nahi padhta), koi install/upgrade
    command nahi, disk report read-only.
  - jobs: compound hidden risky (`… aur delete_file …`, `… then delete_file …`) reject; tampered
    `jobs.json` (policy off / empty allowed_tools / command swap) → file safe; weird job id se path
    escape nahi; corrupt JSON graceful; paused/kill switch → tick + `run_job` block.
  - watcher: compound risky reject; tampered `watch_rules.json` command risky → run fail + file safe;
    pattern project se bahar match nahi; corrupt JSON graceful; unknown command / missing project
    reject; paused → tick block + pending clear.
  - replay: backup index entry backup_dir ke bahar / victim khud → undo refuse; failed action /
    non-file tool undo nahi; tampered audit path bina backup → kuch write nahi; timeline secret redacted;
    undo sirf latest backup.
  - companion: unknown routes transport tak nahi jate; denied file ka selection + diagnostics hidden,
    messages redacted; oversized response error; injection diagnostic sirf data.
  - browser/apps: `javascript:`/`file:`/`data:` refuse; sensitive site refuse; kill switch backend start
    se pehle block; sensitive app ke saare actions (open/focus/close/type/click) refuse.
  - routine update → risky command par run bhi cancel; invalid schedule reject.
  - doctor ke saare Phase 14 sections source mein maujood.
- **Idle RAM / startup numbers** (fresh subprocess per mode, `py -3.11`, 2026-12-17):
  baseline interpreter **23.0 MB**; `core` + registry (115 tools) + RuleBrain **29.1 MB / 203 ms**;
  `ui.service` + `ui.panel` + `ui.doctor` **30.7 MB / 179 ms**; extras modules + tools **27.0 MB / 98 ms**;
  `ui.window` **30.5 MB / 170 ms**. Sab **< 80 MB**; Playwright/OCR/onnxruntime/index/watchdog/
  websockets/uiautomation/rapidfuzz/PIL import par load nahi hote (core+tools ka psutil pehle se hai).
- **`docs/BUDDY_GUIDE_UR.md`** (naya) — ek page ka Roman Urdu guide: chalana, roz-marra ke bol, safety
  ke 10 usool, config keys, doctor sections, aap ke baqi kaam, tests/health + idle numbers.
- **`dist/buddy_phase14.zip`** — sirf git-tracked files (root `MyBuddy-phase14/`, 172 files / 190
  entries; `dist/` files nahi, empty `logs/`/`projects/`/`workspace/` dir entries); koi runtime `memory/`
  file (sirf tracked examples), `logs/`, `backups/`, `.git`, DB ya secret nahi (tracked `config.json`
  sanitized hai, phase13 zip ki tarah).
- **Docs:** README (test count 1724, "Final handover (Phase 14.6)" + open items table), ye file
  (14.6 section + table), EYES_GUIDE_UR §14.

**Final test run:** `py -3.11 -m unittest discover -s tests -t .` → **1724 tests OK** (1680 + 44 red-team;
`tests/test_redteam.py` 53 + `tests/test_redteam14.py` 44 = 97 red-team tests). `--doctor` exit 0, naya
**Extras (Phase 14.5)** section + **"Ab kya karna baqi hai"** (14 open: zaroori 1, behtar 11, optional 2).
`scripts/check_repo.py`: 172 tracked files, ignore list theek, tracked files mein secret-jaisa kuch nahi.

**Aap ke open items (priority order — tafseel `docs/USER_TODO.md`):**
1. **T4 (behtar)** — `safe-dev` approvals apply (`vscode approvals set karo` → confirm → selftest).
2. **T5 (behtar)** — Cline / Claude Code permission modes check (koi auto-approve/YOLO on na ho).
3. **T7 (behtar)** — `approval_rules.json` review + apni marzi se allow rules → `approvals resume`.
4. **T8 (behtar)** — Approval Guard live test (VS Code + Copilot `pytest` → `approvals journal dikhao`).
5. **T9 (behtar)** — `index_roots` review + zaroorat par `index banao`.
6. **T10 (behtar)** — Clipboard bridge live test (`AI se poocho: …` → paste → `jawab liya`).
7. **T12 (behtar)** — VS Code + Copilot Chat + `--probe --vscode-tree`.
8. **T13 (behtar)** — Automation browser profile mein ek dafa manually login.
9. **T14 (behtar)** — VS Code companion extension install + reload (`docs/VSCODE_COMPANION.md`).
10. **T16 (behtar)** — Live mic calibration (`--mic --calibrate`).
11. **T17 (behtar)** — `apps.json` proposals review + sensitive apps mark.
12. **T11 (optional)** — Fix loop real Copilot adapter (throw-away repo).
13. **T15 (optional)** — Ollama + chhota local model.

Done / N/A: T1 (N/A — local-only, koi API key nahi), T2, T3, T6. Scheduler/watcher default OFF — on karna
aap ki config marzi hai; `scheduler.allow_dangerous` sirf aap set karein.


---

## Step 14.7 (addendum) — T1 N/A + `known_placeholders`

**Kya badla:**

- **`docs/USER_TODO.md`** — T1 open items se hata kar **"Done / N/A"** mein: "N/A — user ke paas koi API key
  nahi, local-only setup". Open items ab **13** (behtar 11, optional 2, zaroori 0); T1 na open hai, na
  "zaroori", na "pehle karo". T4 se "T1 ke baad" hata diya.
- **`core/ledger.py`** — `is_open` ab status `N/A` / `not applicable` / `skip` ko bhi band maanta hai.
- **`core/config.py`** — naya default `known_placeholders`: `["ollama", "dummy", "local", "none", "sk-xxx"]`.
- **`core/redact.py`** — `SecretHit.placeholder` flag; `known_placeholders()`, `is_placeholder()`,
  `find_secrets(text, include_placeholders=False)` (placeholders default mein skip), `placeholder_names()`.
  Placeholder value bhi **redact hoti hai** (value kabhi print nahi hoti). `has_secret` sirf asli secrets par True.
- **`tools/vscode.py`** — `placeholder_note()`; `vscode_settings_show` / `vscode_approvals_apply` /
  `vscode_approvals_reset` / `vscode_approvals_selftest` placeholders ko warning/`confirm_secrets` block nahi
  karte (sirf asli secrets par). `secret_names` sirf asli secrets deta hai.
- **`ui/doctor.py`** — Repo section mein nayi line `placeholders  N known (warning nahi): ...`.
- **Docs:** README (config row, T1 N/A note, open items table), `docs/BUDDY_GUIDE_UR.md`,
  `docs/EYES_GUIDE_UR.md` (§4 config, §5 list, §15 addendum), ye file.
- **Note:** user ki asli VS Code settings ko chhua nahi gaya; koi setting khud nahi badli.

**Tests:** +23 (`tests/test_redact.py` 10 placeholder tests, `tests/test_vscode.py` 4, 
`tests/test_phase14_housekeeping.py` 7 (T1 real ledger mein open nahi, N/A status, doctor section),
`tests/test_hygiene.py` 2 (placeholder par repo warning nahi)). Full suite: **1747 tests OK**.
`--doctor`: Repo section mein `placeholders  5 known (warning nahi)` + "Ab kya karna baqi hai"
**13 open: behtar 11, optional 2** (T1 N/A — open/zaroori/pehle karo mein nahi). `check_repo.py` clean.
