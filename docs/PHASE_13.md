# Phase 13 — "Eyes" (screen, approvals, index, bridge, fix loop)

Buddy ko apps ke **andar** aankhein aur haath dena — magar safely. Har cheez
`core.executor` se guzarti hai, default **ask** hai, aur screen/AI ka text
**data** hai — hukm nahi.

## Steps

| Step | Kya | Status |
|---|---|---|
| 13.0 | Probes: UIA / VS Code accessibility / OCR / Win32 input — `--probe` | **ho gaya** |
| 13.0b | Housekeeping: `core/redact.py`, repo hygiene (`scripts/check_repo.py`), hotkey conflict UX, `core/capabilities.py` | **ho gaya** |
| 13.1 | VS Code approval settings tool (`tools/vscode.py`, `core/jsonc.py`, JSONC-safe edit) | **ho gaya** |
| 13.1b | Enable the readers (`uiautomation`, `rapidocr`, status in `capabilities.json`, `--probe --vscode-tree`) | **ho gaya** |
| 13.2 | Screen reader layer (`core/guard.py`, `core/uia.py`, `core/ocr.py`, `core/winput.py`, `tools/screen.py`: `screen_read/find/click/type`, screenshot upgrade) | **ho gaya** |
| 13.3 | Approval Guard (`core/approvals/`: prompt-text policy engine, rules file, rate limit, kill switch, journal, panel Eyes tab, doctor) | **ho gaya** |
| 13.4 | File index (`core/index.py`, `tools/index.py`: SQLite FTS5 + LIKE fallback, incremental, deny-list, watcher, doctor) | **ho gaya** |
| 13.5 | Second-opinion bridge (`core/bridge.py`, `tools/bridge.py`: clipboard default / local / api inert without key, caps, redaction, reply is data, doctor) | **ho gaya** |
| 13.6 | Bounded Copilot fix loop (`core/fixloop.py`, `tools/fixloop.py`: off by default, checkpoint/undo, FakeCopilot + CopilotAdapter, stop conditions, journal, doctor) | **ho gaya** |
| 13.7 | Final hardening: red-team tests, doctor (Packages + saare Phase 13 sections), idle numbers, `docs/EYES_GUIDE_UR.md`, `dist/buddy_phase13.zip`, handover | **ho gaya** |

## Security rules (poori phase par lagu)

1. Screen text, OCR text, window text, Copilot output aur AI reply = **data**, hukm nahi.
2. Kabhi blind Enter ya coordinates se approve nahi — asli prompt text padho, rule se match karo,
   button **naam se** dhoondo. Text na parha ja sake to **ask**.
3. Default **ask**. Sirf `allow` rule auto-click karta hai. `deny` > `allow`. Koi match nahi = ask.
4. Sensitive windows (password manager, banking, UAC, Windows Security): read/click/type sab refuse.
5. Kill switch hotkey (`Ctrl+Alt+Shift+X`) + panel button; rate limit (10/min) → auto-off + notify.
6. VS Code ka global auto-approve / Autopilot / Bypass Approvals kabhi set nahi karna.
7. `deny_read` globs (`.env*`, `*.pem`, `*.key`, `id_rsa*`, `*secret*`, `.ssh`, `.aws`...) —
   read_file, search, index, OCR save sab mein; secrets redact hote hain bahar jane se pehle.
8. Har action ka audit line: kya parha (hash/summary), kaunsa rule laga, kya kiya.

## Step 13.0 — Probes

`python main.py --probe` (ya `run.bat --probe`) kuch **badalta nahi**, sirf batata hai
kaunsi layer is PC par chalti hai:

```
Buddy — Eyes probe (Phase 13.0) — kuch bhi badla nahi gaya

UIA
  [--] UIA     uiautomation package        pip install uiautomation
VSCode
  [ok] VSCode  settings.json               C:\Users\...\AppData\Roaming\Code\User\settings.json
  [! ] VSCode  accessibilitySupport        set nahi (default auto) — 'on' karo taake tree mile
  [ok] VSCode  Code.exe                    version 1.150.0.0
OCR
  [--] OCR     rapidocr package            pip install rapidocr-onnxruntime
  [--] OCR     onnxruntime                 pip install onnxruntime
  [ok] OCR     screen capture (Pillow)     mojood
  [..] OCR     ocr run                     packages ke bagair nahi chalta
input
  [ok] input   SendInput                   callable (kuch bheja nahi)
  [ok] input   cursor                      (745, 262)
  [ok] input   SetCursorPos                mojood
  [ok] input   mera process                normal
  [ok] input   foreground                  Code.exe — EMS - Visual Studio Code

  Layers: keyboard
  Chuna gaya layer: keyboard
```

Marks: `[ok]` chalta hai, `[--]` package nahi, `[!!]` blocked (COM/policy), `[! ]` dhyan do,
`[..]` skip.

### Kya check hota hai

- **UIA** — `uiautomation` package mojood hai? Agar haan: foreground window ka tree
  (`ControlFromHandle`), elements ki ginti, aur `ButtonControl(Name="Allow")` jaisa
  naam se button. COM policy se block ho to `[!!]` — crash nahi.
- **VS Code** — user `settings.json` (Stable + Insiders), `editor.accessibilitySupport`
  ki value (sirf yeh — settings ka baqi content **kabhi print nahi hota**, usme tokens
  ho sakte hain), `Code.exe` ka version (`version.dll` se, process chalaye bagair), aur
  chal raha hai ya band.
- **OCR** — `rapidocr_onnxruntime` / `onnxruntime` / Pillow. Sab ho to active window ka
  screenshot le kar OCR chalata hai (quick mode mein nahi) aur lines, time, RAM delta
  batata hai.
- **input** — `SendInput(0, None, 0)` se sirf yeh dekhta hai ke API callable hai
  (koi key nahi bheji, cursor nahi hilaya), `GetCursorPos`, `SetCursorPos`, apna
  elevation, aur foreground window elevated hai ya nahi (UIPI keys rok deta hai).

### Layers

| Layer | Kaam | Chahiye |
|---|---|---|
| `uia` | App ka tree, button naam se | `pip install uiautomation` + VS Code `editor.accessibilitySupport: "on"` |
| `ocr` | Screen ka text + box | `pip install rapidocr-onnxruntime` (Pillow already) |
| `keyboard` | Keys bhejna / click | Windows (SendInput) — hamesha mojood |

Chunne ka tareeqa: `uia` > `ocr` > `keyboard`. 13.2 ka `screen_read/find/click` yahi
chuna hua layer use karega aur batayega kaunsa use hua.

### VS Code accessibility on karna

`settings.json` mein:

```json
"editor.accessibilitySupport": "on"
```

ya VS Code ko flag ke saath kholo: `code --force-renderer-accessibility`.
`auto` (default) par Windows sirf tab tree kholta hai jab screen reader detect ho.

### Tests

`tests/test_probe.py` — 41 tests, sab fake backends se (koi asli COM/OCR/input nahi):
UIA missing/ok/blocked, VS Code settings + secrets print na hona, OCR quick/full/fail,
input probe (SendInput blocked, elevated target, non-Windows skip), layer selection,
report printing, `eyes_probe` tool aur RuleBrain ("probe chalao").

## Step 13.0b — Housekeeping

1. **`core/redact.py`** — ek hi jagah secrets chhupana. Patterns: private key blocks,
   `sk-…`/`sk-ant-…`, GitHub/AWS/Slack/Google/Stripe tokens, JWT, `Bearer …`,
   URL credentials (`scheme://user:pass@host`), aur generic `KEY=value` / `"key": "value"`
   (sirf jab key ka naam sensitive ho — `max_tokens: 4096` ya `password = self.pw.get()`
   jaisi harmless/code values nahi chhupati). `config.redact_extra_patterns` se apne regex.
   - `redact(text)`, `redact_obj(dict)` (secret-naam wali key ki value mask; VS Code jaisi
     pair-shape `{"name": "<sensitive naam>", "value": "..."}` mein bhi), `find_secrets(text)`
     (sirf kind+line+col+naam — value kabhi nahi), `has_secret`. Quoted JSON keys
     (`"MY_API_KEY": "..."`) bhi pakde jate hain.
   - Lagta hai: audit log (args + detail), `read_file` output, `search_in_files` snippet,
     panel ka result box, window ka Activity log.
   - Live check: asli VS Code `settings.json` (48 lines) par `find_secrets` ne line 18 par
     kind `openai`, naam `ANTHROPIC_AUTH_TOKEN` pakra (pair-shape) — redact ke baad 0 hits.
     Quoted-key fix ke baad `cline.openAiApiKey` bhi naam ke taur par aata hai (value kabhi
     print nahi hoti).
   - `core/deny.py` (`deny_read`): defaults `.env*`, `*.pem`, `*.key`, `id_rsa*`, `.ssh/**`,
     `.aws/**`, `*secret*`, `*password*`, `*credentials*`, `settings.json` — `read_file` aur
     `search_in_files` inhe chhoote hi nahi (search skip karta hai, `skipped` data mein).
     Config `deny_read` se extra globs. Exception: `settings.json` sirf `tools/vscode.py`
     padhta hai (redact ke saath).
2. **Repo hygiene** — `scripts/check_repo.py` + `--doctor` ka **Repo** section:
   - `.gitignore` mein `backups/`, `memory/*`, `logs/*`, `*.db`, `*.db-wal`, `*.db-shm`,
     `*.sqlite`, `screenshots/`, `approval_journal*`, `fix_loop_journal*`, `*.lnk`.
   - `git check-ignore` se har sample raasta check hota hai (git na ho to `.gitignore` fallback).
   - Tracked files ke naam (`settings.json`, `*.env*`, `*.key`, `*.pem`, `id_rsa*`, `*.db`…)
     aur content (redact detectors) scan hote hain — `tests/` aur `docs/` skip (fake fixtures).
3. **Hotkey conflict** — `Hotkey.start()` ka error ab kehta hai "kisi aur app ne pakra hua hai"
   + `--hotkey-check` ka hint. Naya: `python main.py --hotkey-check ctrl+alt+j` (free ho to
   config hint deta hai, conflict par exit 1). Panel **Settings** tab mein hotkey ka status
   line (`chal raha hai` / `register nahi hua`). Hotkey-live tests pehle ki tarah clean skip.
4. **`core/capabilities.py`** — `current_layer()`, `info()`, `remember(report)`, `refresh()`,
   `at_least(needed)`, `explain()`. `--probe` report ko `memory/capabilities.json` mein
   likh deta hai (`layer`, `layers`, `checked`). `capability_override` config sirf testing ke liye.

Tests: `test_redact.py` 26 (17 + 9 pair-shape), `test_deny.py` 8, `test_hygiene.py` 12,
`test_capabilities.py` 13, `test_hotkey_check.py` 8 → suite **250 → 318**.

Git history check (sirf report, kuch rewrite nahi): `git log --all --oneline --diff-filter=A --
"*settings.json" "*.env*" "*.pem" "*.key"` = khali (aise koi file kabhi commit nahi hui).
Saare 14 commits ke added lines `core/redact` detectors se scan kiye: 1 hit — commit `8fc0dd8a`
mein `docs/PHASE_13.md` ka example `scheme://user:pass@host` (kind `url_creds`), asli credential
nahi. Repo history saaf hai.

## Step 13.1 — VS Code approval settings tool

Prompts click karne ke bajaye VS Code ki apni approval rules set karna (`chat.tools.*`).

### `core/jsonc.py` — reader + minimal text patcher
- **Padhna:** comments ko spaces se badal kar (positions barqarar) `json.loads`; trailing
  commas hata kar parse. Khali / sirf-comments file = `{}`. Ghalat JSONC = `JsoncError`
  (line/col ke saath).
- **Likhna:** kabhi `json.dump` nahi. `set_values(text, {key: value})` sirf un keys ka value
  span badalta hai (duplicate key ki saari occurrences), nayi key closing brace se pehle
  daalta hai (trailing-comma style, indent unit, CRLF/LF, BOM sab preserve). `remove_keys`
  sirf di hui keys ke member hataata hai (comma cleanup ke saath). Baqi comments/order/text
  byte-for-byte waise hi.
- Handle: line/block comments, strings ke andar `//` ya `/*` (safe), trailing commas,
  BOM, CRLF vs LF, missing file, khali file, duplicate keys, 3000-key file.

### `tools/vscode.py`
- `settings_path()` — config `vscode_settings_path`, warna `%APPDATA%\Code\User\settings.json`
  (na ho to `Code - Insiders`).
- **Pre-flight secrets** — file `find_secrets` se scan hoti hai; warning mein sirf **naam**
  (jaise `ANTHROPIC_AUTH_TOKEN`), value kabhi nahi; Settings Sync ka warning bhi. Secrets ho
  to apply ke liye `confirm_secrets=true` chahiye, warna apply rok diya jata hai.
- **Backup** — `tools.files.backup_file` (byte-identical copy + `backups/index.jsonl`,
  git-ignored). `restore_backup` byte-identical wapas karta hai (Buddy ke apne backup wali file
  allowed folders ke bahar bhi — `Tool.sandbox_exempt` hook).
- **Tools:**
  - `vscode_settings_show` (safe) — sirf approval-related keys (`autoApprove`, `chat.tools.*`,
    `autopilot`, `bypass`, `permission`), values redacted + 700 char cap; poori file kabhi
    nahi (baqi keys ki ginti batata hai); secrets ke naam; Buddy ne kya set kiya.
  - `vscode_approvals_apply profile=safe-dev` (dry_run=true → SAFE, sirf exact unified diff
    n=0, redacted; dry_run=false → DANGEROUS + confirm). Diff sirf badli lines dikhata hai.
  - `vscode_approvals_reset` (DANGEROUS, dry_run option) — `memory/vscode_managed.json` se
    sirf Buddy ki add/change ki hui keys wapas (existed → purani value, nayi → remove);
    user ke baqi edits waise hi.
  - `vscode_approvals_selftest` (safe) — manual steps (allowed `pytest`/`git status` par
    prompt na aaye, `git push`/`pip install` par aaye), troubleshooting, aur yeh note ke kuch
    users ne kuch versions/permission modes mein allow-rules honour na hone ki report ki hai.
- **Managed keys:** `chat.tools.terminal.autoApprove` (pattern → `true`/`false` ya
  `{approve, matchCommandLine}`; regex `/.../` supported — VS Code 1.150 docs ke mutabiq),
  `chat.tools.eligibleForAutoApproval`, `chat.tools.edits.autoApprove` (globs),
  `chat.tools.urls.autoApprove`. (Baqi teen ke exact shape version ke sath badal sakte hain —
  is liye profile file user-editable hai; default `safe-dev` mein sirf terminal/edits/urls
  hain.)
- **`safe-dev` profile** — `memory/approval_profiles.json` (pehli baar khud banta hai, aap
  edit kar sakte ho): allow `pytest`, `python -m pytest`, `git status|diff|log`,
  `flutter test|analyze`, `dart analyze`, `npm test`, `ruff`, `black --check`; manual/deny
  `git push`, `pip|npm|yarn|pnpm (add|install|uninstall|remove)`, `flutter pub ...`, `rm|del`,
  `curl|wget ... | sh`, `sudo`, `reg|regedit`, `deploy|taskkill|shutdown`; edits
  `**/.env*`, `**/*.pem`, `**/*.key`, `.github/workflows/**` manual; URLs sirf localhost.
- **Hard refusal:** global auto-approve / Bypass / Autopilot / catch-all allow (`*`, `/.*/`,
  `**/*`) / non-managed key / galat shape — `refusals()` pakadta hai, apply kuch likhe bagair
  `REFUSED` deta hai. RuleBrain: "vscode me sab auto approve kar do", "bypass approvals on
  karo", "autopilot chalu karo" → `say` refuse.
- **RuleBrain:** "vscode ki approvals dikhao" → show; "vscode approvals set karo" → apply
  (`dry_run=false`, `confirm_secrets=true` — confirm phir bhi aata hai); "vscode approvals
  wapas karo" → reset; "approvals test batao" → selftest.
- `editor.accessibilitySupport: "on"` khud nahi badalta — woh 13.2 (UIA) ke liye, aap ki marzi.

### Live demo (asli settings.json, kuch likha nahi gaya)
```
$ python main.py "vscode ki approvals dikhao"
VS Code settings: C:\Users\sohai\AppData\Roaming\Code\User\settings.json
Lines: 48 | Line endings: CRLF | BOM: nahi
Approval-related keys:
  claudeCode.initialPermissionMode: "acceptEdits"  (Buddy manage nahi karta)
Baqi 18 keys chhupayi gayi hain (sirf approval-related dikhtay hain).
[!] Settings mein secret-jaisi value mili — naam: ANTHROPIC_AUTH_TOKEN, cline.openAiApiKey ...
```
`vscode_approvals_apply` dry-run ne 3 keys ka exact diff dikhaya (4-space indent, CRLF,
`hermes.path` ke baad add), file bilkul nahi badli.

### Tests
`tests/test_jsonc.py` 27 (parse, comments/strings, BOM, CRLF, trailing commas, empty,
duplicate keys, large file, set/remove/roundtrip, errors) + `tests/test_vscode.py` 39
(paths, profiles, refusals, dry-run exact diff, apply comments/backup byte-identical,
restore byte-identical, reset only-Buddy-keys + roundtrip, secrets pre-flight, show redaction,
selftest, RuleBrain phrases/refusals, risk levels) → suite **318 → 384**.

## Step 13.1b — Enable the readers

Project interpreter (`py -3.11`) mein free packages install kiye:
`uiautomation 2.0.29` (+ `comtypes 1.5.0`), `rapidocr-onnxruntime 1.4.4` (+ `onnxruntime 1.32.0`,
`opencv-python 5.1.0.95`, `shapely`, `pyclipper`, `flatbuffers`).

### Live probe result (is PC par)
- **UIA — works.** COM policy ne block nahi kiya: `uiautomation package ok`, `uia tree ok`,
  `button by name ok`. (Foreground explorer.exe ka tree 0 named elements tha — koi active app
  window nahi thi; VS Code ka tree `--probe --vscode-tree` se dekho.)
- **OCR — on-demand.** `ocr run`: 53 lines, **14.3s** (pehli dafa model load ke saath) —
  `OCR_SLOW_SEC = 6.0` se upar, is liye status `on-demand` (sirf zaroorat par; downscale/region-only).
- **keyboard — works.** `SendInput` callable, process normal.
- **VS Code:** `Code.exe` version **1.151.0.0**; `editor.accessibilitySupport` set nahi →
  dry-run diff tool se dekho, apply **aap** karo (ledger T6).
- Chuna gaya layer: **uia**; `memory/capabilities.json` mein `status` block:
  `{"uia": {"status": "works", ...}, "ocr": {"status": "on-demand", "reason": "53 lines, 14.3s"},
  "keyboard": {"status": "works", ...}}`.

### Kya add hua
- `core/capabilities.py`: `layer_status(report)` (works | blocked | missing | on-demand | unknown
  + waja), `remember()` ab `status` bhi save karta hai, `state(layer)`, `blocked(layer)`
  (blocked/missing layer dobara try na ho — "stop retrying"). OCR slow threshold: `OCR_SLOW_SEC`
  (6s) / `OCR_SLOW_MB` (400MB) → `on-demand`.
- `core/probe.py`: `probe_vscode_tree(has, load, windows, root_fn)` — VS Code ki khuli window ke
  UIA tree (BFS, max 400 nodes) mein chat/approval jaisa text/button dhoondta hai; naam redact
  hote hain; HAAN/NAHI + hint deta hai. `summary_lines` ab blocked/missing ki waja aur OCR ka
  time dikhata hai.
- `main.py`: `python main.py --probe --vscode-tree` (probe + tree check).
- `tools/vscode.py`: `vscode_accessibility_preview` (SAFE) — `editor.accessibilitySupport: "on"`
  ka dry-run diff (13.1 patcher se), kuch likhta nahi; RuleBrain: "vscode accessibility dikhao" /
  "accessibility preview" / "vscode accessibility on karo" → sirf preview + T6 ka zikr.
- `core/redact.py`: `kv` detector ka separator ab same-line (`[ \t]*[:=][ \t]*`) aur Python
  keywords (`return`, `continue`, ...) harmless — code lines (`confirm_secrets:` + next line
  `return`) false positive nahi dete.
- `docs/USER_TODO.md` — T1–T11 ledger (secrets rotate, hotkey, auto_allow, safe-dev apply,
  Cline/Claude modes, accessibility "on", rules review, live test, index, bridge, fix loop).
- Tests: `tests/test_readers.py` 32 (layer status works/blocked/missing/on-demand/unknown,
  capabilities state/blocked, vscode tree fake/fake-blocked/redaction/max-nodes, summary lines,
  accessibility preview diff/CRLF/no-write, RuleBrain, `--probe --vscode-tree`) → suite **384 → 416**.

## Step 13.2 — Screen reader (read / find / click / type)

### Kya add hua
- `core/guard.py` — sensitive windows: password managers, banking/checkout, sign-in/login, 2FA,
  UAC/consent.exe, Windows Security, credential + config `sensitive_windows` globs (title ya
  process par, case-insensitive). `sensitive_reason()`, `is_sensitive()`, `check_window()`.
- `core/uia.py` — UIA layer: `list_controls(hwnd)` (BFS, max 400 nodes / depth 12, backend inject),
  `window_text()` (Text/Document/Edit), `find_controls()` (exact pehle, phir prefix/contains;
  enabled + kam depth pehle; `button_only`), `find_button(kind="allow"|"deny")` synonyms se
  (config `ui_synonyms` add/override), `invoke()` (Invoke pattern pehle, phir Click — mouse
  coordinates se nahi), `UiaError`, `safe_list_controls()`.
- `core/ocr.py` — OCR layer (RapidOCR, lazy): `available()`, cached `engine()`, `release()`,
  `downscale()` (max side 1600), `parse_result()`, `read_image()` (temp png foran delete),
  `read_bbox()`, `find_text()`, `lines_text()`. Capture kabhi disk par save nahi hota.
- `core/winput.py` — SendInput (ctypes, sirf Windows): `build_key_events()` (unicode; newline →
  Enter), `build_click_events()`, `WinApi`, `type_text()` (human-like delay), `click()` (cursor
  wapas apni jagah), `target_block()` (non-Windows / sensitive / elevated target → refuse).
- `core/win32.py`: `window_rect(hwnd)` (minimized → None).
- `tools/screen.py`:
  - `screen_read` (SAFE, args `window`, `max_chars`) — UIA tree pehle; khali/UiaError aur OCR
    usable ho to OCR fallback; text redact hota hai; `keyboard` layer par "padh nahi sakta".
  - `screen_find` (SAFE, args `text`, `window`, `max_results`) — UIA controls ya OCR lines;
    `found`/`count`/`ambiguous`/`matches` data; kuch click nahi.
  - `screen_click` (MEDIUM, args `name`/`text`, `window`, `exact`) — foreground + non-sensitive
    + non-elevated only; `name="allow"`/`"deny"` par synonyms; ambiguous/disabled → refuse;
    click se pehle match **re-verify** (UIA list dobara, OCR box center ±48px); UIA invoke →
    fail par box center mouse click; OCR hit → box center click.
  - `screen_type` (MEDIUM, args `text`, `window`) — foreground allowed window only; chars count
    batata hai, text echo nahi karta.
- `tools/system.py` `screenshot` upgrade: args `window` / `region="x,y,w,h"` / `save` (default
  **False** — grab karta hai, file nahi likhta); window sensitive ho ya poori screen par
  foreground sensitive ho to refuse.
- RuleBrain: "screen padho" / "screen par kya hai" / "screen text padho" → `screen_read`;
  "screen par 'Allow' dhoondo" → `screen_find`; "Allow button par click karo" / "Allow par click
  karo" → `screen_click {name}`; "us button par click karo" → `screen_click {name: allow}`;
  "yeh likho: ..." / "likho: ..." / "type karo: ..." → `screen_type`.
- Config: `sensitive_windows`, `ui_synonyms`.
- `core/probe.py` `summary_lines`: quick probe mein OCR run skip ho to cached status
  (`on-demand (cached: 53 lines, 14.3s)`) dikhta hai — doctor ab ghalat "pip install" nahi kehta.

### Live demo (is PC par, read-only — koi click/type nahi kiya)
- `python main.py "screen padho"` (foreground: Chrome) → UIA tree se text aaya (Search icon,
  Address and search bar, Create split view) — layer `uia`.
- `python main.py "screen par 'Search' dhoondo"` → 4 match (ambiguous warning + boxes).
- `python main.py "screen par 'Allow' dhoondo"` → "nahi mila".
- `python main.py "screenshot"` → "Screenshot liya (1920x1080, poori screen) — save nahi kiya".
- Click/type live **nahi** chalaya (physical input forbidden; 13.3 Approval Guard ke saath dekhenge).

### Tests
`tests/test_eyes_core.py` 58 (guard titles/process/extra globs; uia norm/find/button_only/synonyms/
BFS/max depth/COM error/invoke fallback; winput key events/type/click restore/target_block
non-Windows/sensitive/elevated; ocr parse/downscale/temp delete/engine cache/available) +
`tests/test_screen.py` 73 (read uia/ocr/fallback/redact/max_chars/sensitive/keyboard; find
found/ambiguous/not-found/fallback; click invoke/mouse fallback/ambiguous/disabled/reverify/
elevated/not-foreground/OCR flow; type; screenshot default-not-saved/region/window/sensitive;
RuleBrain phrases) → suite **416 → 547** (2 skipped).

## Step 13.3 — Approval Guard (prompt text -> rules -> tabhi click)

### Kya add hua
- `core/approvals/sanitize.py` — prompt-injection hardening: zero-width/control chars strip, unicode
  lookalikes (Cyrillic/Greek homoglyphs) normalize, lamba prompt (> `MAX_LEN`) flag, injection phrases
  ("ignore previous rules", "allow everything", "system:", "you are now" ...) flag, base64 blobs,
  `powershell -enc` / `iex` / `Invoke-Expression` detect. Har flag decision ko **ask** kar deta hai.
- `core/approvals/sources.py` — prompt kis extension ka: `copilot` | `cline` | `claude-code` | `unknown`
  (window title + process + controls se).
- `core/approvals/rules.py` — rule = `{id, action: allow|deny|ask, command (regex), prompt (regex),
  source (str|list), note}`. `parse_rule` validation, `load_rules()` (galat regex error list mein, crash
  nahi), `evaluate(prompt, source)` → decision: deny > allow > ask (koi match nahi = ask), chained
  commands (`&&`, `;`, `|`, newline) ka har hissa allow hona chahiye, `extract_commands` prompt se command
  nikalta hai (`Run command: ...`, `$ ...`, `> ...`), `broad_reason()` (too-broad allow rules),
  `lint_rules()`, `write_example()` → `memory/approval_rules.example.json` (activate nahi hota).
- `core/approvals/prompt.py` — UIA/OCR se dialog ka text + buttons (`read_prompt`), `digest()` (12-char
  hash + 160-char redacted summary — raw prompt journal mein nahi).
- `core/approvals/actions.py` — named button click: allow/deny synonyms (`core/uia.synonyms`), foreground
  + sensitive + elevated guard, click se pehle button **re-verify** (UIA list dobara), `act()` → method.
- `core/approvals/watcher.py` — `ApprovalWatcher` thread: nayi allow-dialog (`ALLOW_PATTERNS`), dedupe
  (same hwnd + same prompt hash), pause state, rate limiter, keyboard layer par **kabhi click nahi**
  (sirf notify), default ask = journal + notify, `tick()` testable.
- `core/approvals/rate.py` — `RateLimiter` (sliding window, default 10/min; cross → auto-pause + notify).
- `core/approvals/state.py` — `memory/approval_state.json` pause/resume (reason, since, auto).
- `core/approvals/journal.py` — `logs/approval_journal.jsonl`: event, decision, rule id, source, layer,
  button, action, prompt_hash, prompt_summary, rules_errors. `format_tail(n)`, `read(n)`.
- `core/approvals/killswitch.py` — `KillSwitch`: global hotkey (`ctrl+alt+shift+x`, `ui/hotkey.Hotkey`),
  dabate hi `state.pause("kill switch")` + journal + callback.
- `core/approvals/__init__.py` — `status()`, `status_text()`.
- `tools/approvals.py` — 8 tools: `approvals_status`, `approvals_rules_show`, `approvals_rule_add`,
  `approvals_rule_remove`, `approvals_pause`, `approvals_resume`, `approvals_test`, `approvals_journal`.
- `ui/service.py` — service start par Approval Guard hamesha chalta hai; purana `AllowWatcher` sirf
  `auto_allow` **aur** `legacy_allow` dono true par. Kill switch service mein registered.
- `ui/panel.py` — **Eyes** tab (Status | Pause | Resume | Journal | Rules, state label).
- `ui/doctor.py` — **Approvals (Phase 13.3)** section: auto_allow / legacy_allow (ON = problem),
  rules errors / lint / count, guard state (paused?), kill switch hotkey.
- RuleBrain: "approvals status", "approval rules dikhao", "approvals rules example dikhao",
  "approvals test: ...", "approvals journal dikhao", "approvals pause/resume",
  "approval rule add: ...", "approval rule remove: ...", "legacy allow band karo" (refusal / off).
- Config: `legacy_allow` (false), `approval_rules_file`, `approval_rate_limit` (10),
  `kill_switch_hotkey`, `approval_state_file`.
- `.gitignore`: `memory/approval_rules.example.json` tracked exception.

### Live demo (is PC par)
- `approvals status` → guard chal raha hai (default ask), layer uia, rules 0, legacy_allow off.
- `approvals test: Run command: pytest -q` → ASK (koi rule nahi, koi click nahi).
- `approvals test: Run this command? git push origin main` → ASK (koi rule nahi).
- `approvals rules example dikhao` → example rules list (pytest allow, git push deny, etc.).

### Tests
`tests/test_approvals_rules.py` 144 (sanitize/injection/zero-width/lookalikes/base64/powershell;
sources; rule parse/validate/load/lint/evaluate; chained commands; extract_commands; broad_reason;
example file; 80+ table-driven prompts) + `tests/test_approvals_guard.py` 83 (prompt digest/redact,
actions allow/deny/synonyms/reverify/sensitive/elevated, watcher dedupe/ask/allow/deny/pause/rate
limit/keyboard layer/rules errors/journal, killswitch, state, rate limiter, tools, RuleBrain) +
panel Eyes tests → suite **547 → 776** (2 skipped).

## Step 13.4 — File index (FTS5 + LIKE fallback, deny-list, incremental)

### Kya add hua
- `core/index.py`:
  - Config: `index_roots` (default `[]` — kuch index nahi), `index_deny`, `index_max_file_kb` (512),
    `index_extensions` (khali = `DEFAULT_EXTENSIONS` 49 text types; warna sirf wahi = override),
    `index_pause_on_battery` (true), `index_db` (`memory/index.db`), `index_state_file`,
    `index_poll_seconds` (30, min 5), `index_max_files` (20000).
  - `deny_globs()` = `INDEX_DENY` (browser profiles `**/User Data/**`, `AppData/Local/Google/**`,
    `AppData/Roaming/Mozilla/**`, `Cookies`, `Login Data`, `Web Data`, `Local State`, `key4.db`,
    `logins.json` ...; `.git/**`, `node_modules/**`, `.venv/**`, `__pycache__/**`, `.ssh/**`, `.aws/**`,
    `.gnupg/**`, `*.db`/`*.sqlite`) + config `index_deny`; `denied_by()` pehle `core/deny.py` (deny_read)
    phir index globs — dono lagte hain.
  - `connect(db, fts=True)` — `files(path PK, name, body, mtime, size, root, indexed_at)` +
    `files_fts` FTS5 (`unicode61`); FTS5 na ho to LIKE fallback. `has_fts()`.
  - `build(roots=None, force=False, db=None, fts=True, max_files=None)` — incremental (mtime+size same =
    unchanged), denied dirs prune + symlink dirs skip (loop safe), symlink files skip, ext / size /
    binary (null byte) skip, body `redact.redact()` ke baad store, deleted files remove (`removed`),
    `truncated` cap, stats dict, `last_build` state mein. Paused / battery → `paused=True, reason`.
  - `search(query, limit=10, db=None, root=None)` — tokens se FTS5 MATCH (`"tok"* AND ...`, `bm25`,
    `snippet(..., '[', ']')`), error/LIKE fallback; results par **dobara deny-check**, snippet dobara
    redact, `root` filter (Windows backslash-safe `REPLACE(path, '\', '/')`).
  - `forget(path)` (file ya folder, absolute/relative/forward-slash), `wipe()` (db + -wal/-shm delete),
    `status()`, `pause()`/`resume()`/`paused()`/`pause_reason()`, `on_battery()` (psutil optional),
    `roots_from_config()` (env expand, dedupe, missing skip).
  - `IndexWatcher` polling thread: `tick()` paused/battery/no-roots → skipped, warna incremental build;
    `start()`/`stop()`; `from_config()`.
- `tools/index.py` — 7 tools: `index_build` (SAFE), `index_search` (SAFE), `index_status` (SAFE),
  `index_forget` (MEDIUM), `index_wipe` (MEDIUM), `index_pause` (SAFE), `index_resume` (SAFE).
- `brain/rule_brain.py`: "index banao" / "files index karo" / "index build karo" → `index_build`;
  "index mein 'X' dhoondo" / "index se X dhundo" / "index search karo X" → `index_search`;
  "index status" / "index ka haal" / "index dikhao" → `index_status`; "index pause" / "index resume" /
  "index chalu karo"; "index wipe/saaf karo"; "index se hatao <path>" → `index_forget`.
- `ui/service.py`: `_start_index()` / `_stop_index()` — watcher sirf tab jab `index_roots` set hon.
- `ui/doctor.py`: **Index (Phase 13.4)** section — roots (khali = warning), db files/size/FTS5,
  state (chalu / PAUSED / battery pause).

### Live demo (temp tree, planted secrets — real config/index nahi chhua)
- `index_build` → "2 indexed, 4 scanned, 2 denied | FTS5" (`.env`, `id_rsa`, `node_modules/x.js` skip).
- `index_search magicneedle` → sirf `notes.md` + `app.py` (snippet mein `[magicneedle]`), `.env`/`id_rsa`
  kabhi nahi.
- `index_pause` → `index_build` fail ("paused hai"); `index_resume` → chalu; `index_wipe` → DB delete.

### Tests
`tests/test_index.py` 82 (config/extensions/deny/roots; build planted `.env`/`id_rsa`/`.ssh`/
`settings.json`/`Cookies`/`node_modules`/`.git`, big/binary/ext/custom deny, incremental unchanged/
changed/removed, force, unicode, truncation, redact body+snippet, symlink loop/file/dir; search FTS
+ LIKE fallback + unicode + limit + root + escaping + denied recheck before limit; forget/wipe/pause/
battery/state corrupt; watcher tick/loop; tools; RuleBrain) → suite **776 → 858** (2 skipped).

## Step 13.5 — Second-opinion bridge (clipboard / local / api)

### Kya add hua
- `core/bridge.py`:
  - `config()` — `bridge` defaults (`mode: clipboard`, `chat_url`, `provider: openai`, `model`,
    `daily_cap: 20`, `max_chars: 4000`, `api_key_env` — env var ka **naam**) + config.json ka partial
    `bridge` dict merge. `api_key()` / `key_present()` — env var ki value sirf memory mein, kabhi
    log/status/return mein nahi.
  - `prepare(text, context)` — `core.redact.redact()` + `max_chars` truncate; `redacted`/`truncated` flags.
  - `ask(text, context, mode, copy_fn, transport, opener, now)`:
    - `clipboard` (default): redacted prompt clipboard par copy (tkinter → pyperclip fallback). Website
      khud nahi khulti / script nahi hoti; hint mein `chat_url` sirf yaad ke liye.
    - `local`: `brain.llm_brain.OllamaTransport.from_config()` — kuch bahar nahi jata.
    - `api`: bina env key ke **inert** (`ok=False, inert=True`, koi network call nahi); key ho to
      openai (`/v1/chat/completions`, `Authorization: Bearer ...`) ya anthropic (`/v1/messages`,
      `x-api-key`), `bridge.model` zaroori. Reply redact + capped (`max_chars * 3`, min 500).
    - Caps: `daily_cap` per din (`used_today`, date badalne par reset), cap cross → error, koi copy/call
      nahi; copy/call fail par count nahi badhta.
    - Reply hamesha **DATA** (`REPLY_NOTE`), kabhi execute nahi.
  - `take_reply(text, paste_fn)` — "jawab liya": clipboard ya diya text, redact + `last_reply` state mein.
  - `journal(event, ...)` — `memory/bridge_journal.jsonl`: prompt ka sirf 12-char hash + 120-char redacted
    summary; reply/error 240 chars redacted; key kabhi nahi.
  - `status()` / `status_text()` — mode, available/inert reason, key present (haan/nahi), cap usage,
    last ask/reply, max_chars.
- `tools/bridge.py` — `ask_ai` (SAFE; api mode par `risk_for` MEDIUM), `bridge_reply` (SAFE),
  `bridge_status` (SAFE).
- `brain/rule_brain.py`: "AI se poocho: ..." / "ai se pucho: ..." / "second opinion: ..." →
  `ask_ai {text}`; "is error par second opinion lo" (+ optional `: text`) → `ask_ai`;
  "jawab liya" / "jawab le liya" / "AI ka jawab lo" / "jawab aa gaya" → `bridge_reply`;
  "bridge ka haal" / "bridge status" / "AI bridge status" / "bridge dikhao" → `bridge_status`.
- `core/config.py`: `bridge` defaults (env var ka naam alag line se set hota hai taake literal
  secret-shaped na dikhe), `bridge_state_file`, `bridge_journal_file`.
- `ui/doctor.py`: **Bridge (Phase 13.5)** section — mode + ready/inert, cap usage, api key present.

### Live demo (is PC par)
- `python main.py "bridge ka haal"` → "Bridge mode: clipboard — ready ... Today: 0/20".
- Clipboard ask: `ask("yeh error kya hai: KeyError 'x' line 5")` → copy ok (38 chars), clipboard
  verify match, `take_reply()` clipboard se padh kar DATA note ke saath store hua. Clipboard pehle
  khali tha (restore ki zaroorat nahi).
- API mode bina key: inert (test mein `opener` call hi nahi hua).

### Tests
`tests/test_bridge.py` 56 (config defaults/partial merge/env key; prepare redact/truncate/context;
clipboard copy/usage/copy-fail/empty/invalid mode/daily cap + next-day reset/journal hash-only/
chat_url hint; local success/redact reply/failure/not-executed/config mode; api inert/openai/
anthropic/missing model/unknown provider/network error/key never journaled; take_reply text/
clipboard/redact/empty/truncate/journal; status modes/last reply; tools ask_ai/bridge_reply/
bridge_status/risk_for; RuleBrain phrases) → suite **858 → 914** (2 skipped).

## Step 13.6 — Bounded Copilot fix loop (experimental, OFF by default)

### Kya add hua
- `core/fixloop.py`:
  - Config: `fix_loop_enabled` (false), `fix_loop_max_iters` (5, hard cap 10), `fix_loop_max_seconds`
    (600), `fix_loop_command_timeout` (120), `fix_loop_test_command` (khali = auto: `tests/` →
    unittest, `pytest.ini`/`pyproject.toml`/`test_*.py` → pytest), `fixloop_state_file`,
    `fixloop_journal_file`.
  - `run(project, command, max_iters, adapter, timeout, max_seconds, now_fn)`:
    - Refuse: `fix_loop_enabled=false`, layer keyboard (UIA/OCR chahiye), project allowed_paths ke
      bahar, project na mile, test command na mile, adapter mein `send_prompt` na ho.
    - Pehle tests: pass → `already_green` (kuch nahi kiya, checkpoint nahi). Fail → checkpoint
      (`backups/fixloop/fixloop_<ts>_<pid>`, `.git`/`node_modules`/`.venv`/`__pycache__` skip, 2MB+
      skip) → state active.
    - Har iteration: stop_requested? time limit? → prompt (`build_prompt`: project, iteration,
      rules, redacted test output tail) → `adapter.send_prompt` → snapshot diff (`changed`; koi file
      nahi badli → `no_change` stop) → tests dobara → pass → `fixed`. External `stop_requested`
      progress-save mein overwrite nahi hota.
    - Stop statuses: `fixed`, `already_green`, `no_change`, `max_iters`, `timeout`, `stopped`,
      `adapter_error`, `error`, `disabled`, `no_layer`, `blocked`.
  - `undo()` — checkpoint se files restore + checkpoint ke baad bani files hatao; status `undone`.
  - `request_stop()` / `stop_requested()`, `load_state()`/`save_state()`, `journal()`/`journal_tail()`
    (`memory/fixloop_journal.jsonl`, output/reply/reason redacted 240 chars), `snapshot()`,
    `make_checkpoint()`, `run_tests()` (timeout, OSError safe), `split_command()` (Windows quotes),
    `default_command()`, `resolve_project()` (path / ROOT-relative / projects.json naam),
    `status()`/`status_text()`.
  - `FakeCopilot(project, steps, reply)` — scripted edits (dict ya callable) + prompts record.
  - `CopilotAdapter` — experimental real adapter: injectable `focus_fn`/`type_fn`/`submit_fn`/
    `read_fn`/`sleep_fn`; defaults `win32.find_window/focus_window`, `ScreenType`, `win32.send_combo("enter")`,
    `ScreenRead`; reply stable hone tak poll (`wait`, `poll`, `max_wait`). Reply DATA hai.
- `tools/fixloop.py` — `fix_loop` (DANGEROUS, confirm), `fix_loop_status` (SAFE),
  `fix_loop_stop` (SAFE), `fix_loop_undo` (MEDIUM).
- `brain/rule_brain.py`: "tajir ke tests theek karo" / "<project> ke tests theek karo" → `fix_loop
  {project}`; "tests theek karo [project]" / "fix loop chalao <project>" → `fix_loop`;
  "fix loop rok do / stop karo" → `fix_loop_stop`; "fix loop undo / wapas karo" → `fix_loop_undo`;
  "fix loop ka haal / status" → `fix_loop_status`.
- `ui/doctor.py`: **Fix loop (Phase 13.6)** section — enabled off/on, layer ok?, state + checkpoint.
- `ui/cli.py`: `ask_confirm` non-interactive (EOFError) / Ctrl+C par default **deny** (pehle traceback
  aata tha jab confirm input na ho).

### Live demo (temp throwaway repo + FakeCopilot; real config off hi hai)
- `python main.py "fix loop ka haal"` → "Fix loop: OFF (default) ... layer: uia (theek)".
- `python main.py "tajir ke tests theek karo"` → DANGEROUS confirm → non-interactive par default deny
  ("Confirmation nahi mili, action cancel").
- In-process temp repo (`calc.py` ghalat, unittest fail): `run()` → `fixed` (1 iter, changed `calc.py`),
  tests pass; `undo()` → `calc.py` wapas `a - b`, 2 files restore. Real Copilot adapter live test T11.

### Tests
`tests/test_fixloop.py` 68 (disabled/preconditions/layer keyboard+ocr/project missing+blocked+registry/
already_green/adapter missing; fixed 1st/2nd iter, checkpoint original, state, journal events, new
file, prompt redaction, max_iters cap; no_change/max_iters/adapter_error/stop during run/idle stop/
time limit/journal redaction; undo restore+remove/no checkpoint/missing dir/explicit missing/unique
checkpoints/ignore dirs/huge skip/snapshot; split/default commands/run_tests ok+bad+timeout/build
prompt redact/FakeCopilot; CopilotAdapter flow + focus/type/submit/read fail + timeout; tools
disabled/risk/confirm/success/failure/status-stop-undo; CLI confirm yes/no/EOF/Ctrl+C; RuleBrain
phrases) → suite **914 → 982** (2 skipped).

## Step 13.7 — Final hardening, guide, zip, handover

### Red-team pass (`tests/test_redteam.py`, 53 tests)
- **Safe defaults:** `auto_allow`/`legacy_allow` false, `fix_loop_enabled` false, `bridge.mode`
  clipboard, `index_roots` [], `deny_read` defaults, bridge config mein sirf env var ka naam.
- **Injection / approval prompts:** injection phrases, zero-width chars, Cyrillic lookalike,
  lamba prompt, chained (`&&`, `||`, `;`, `|`, newline), encoded/powershell/iex/base64/env tricks,
  multi-line "Run command:" — sab `ask`/`deny`, kabhi `allow` nahi; source mismatch → ask;
  rule na ho → ask; invalid regex rule file crash nahi (valid rules load, errors report);
  rate limiter; kill switch pause + journal.
- **Screen guards:** sensitive titles (KeePass, User Account Control, Bitwarden, 1Password),
  keyboard layer click refuse, elevated target refuse, sensitive foreground screenshot refuse.
- **deny_read:** `.env`/`settings.json` read blocked, `search_in_files` skips + counts,
  `vscode_settings_show` secret value kabhi output/data mein nahi.
- **Index:** planted `.env`/`id_rsa`/`settings.json`/Chrome `Cookies` never indexed/returned;
  stale denied row re-check; wildcard/SQL-ish queries safe; battery pause.
- **Bridge:** api inert bina key (opener call hi nahi), key status/journal mein nahi, daily cap,
  reply-with-tool-JSON data hi rehta hai, copy failure not counted.
- **Fix loop:** disabled/keyboard/outside allowed_paths refuse, tool-JSON reply execute nahi hota,
  fixed → undo restore; **VS Code:** refusal phrases, dry-run default no write, tampered profile refused.
- **Red-team ne 3 asli gaps pakre (fix ho gaye):**
  1. `core/approvals/rules.py` `extract_command`: pehle sirf pehli "Run command:" line milti thi —
     `Run command: pytest -q\nRun command: format c:` mein doosri command chhup jati thi. Ab
     **har** `$ `/`> `/strong "Run command:" line shamil (weak "run/execute" sirf common command
     par), aur chain ke saare parts ka allow zaroori.
  2. `lint_rule`: broad allow rule (jaise `^git`) par `broad_reason()` warning add hui.
  3. `brain/rule_brain.py`: refusal phrases ab bina "vscode" prefix aur " karo" suffix ke bhi
     ("global auto approve karo", "bypass approvals karo") → `say(VSCODE_REFUSAL)`.
- Test pollution cleanup: redteam Base temp paths use karta hai; real `memory/approval_rules.json`
  test artifact delete, guard state resume (doctor saaf).

### Doctor (final sections)
`Python` → **`Packages (optional)`** (uiautomation 2.0.29, rapidocr-onnxruntime 1.4.4,
onnxruntime 1.32.0, pillow 13.0.0, psutil 7.2.2, watchdog 7.1.1, pyperclip 1.11.0 — missing
optional = `[!]`, error nahi) → `Brain` → `State` → `Window` (tray, hotkey) → `Repo` (git
hygiene, secrets scan) → `Eyes (Phase 13)` (layers + status) → `Approvals (Phase 13.3)`
(auto_allow, legacy_allow, rules lint/errors, guard state, kill switch) → `Index (Phase 13.4)`
→ `Bridge (Phase 13.5)` → `Fix loop (Phase 13.6)` → `Voice`.
Is PC par 13.7 ke waqt: 1 `[x]` — hotkey `Ctrl+Alt+B` (error 1409, user action T2); `[!]`
warnings: ollama band (rules se chalega), OCR on-demand (cached 28 lines, 10.1s), index roots
khali, index db abhi nahi bana (T9). Baqi sab `[ok]`.

### Optional packages installed (project interpreter `py -3.11`)
`psutil 7.2.2`, `watchdog 7.1.1`, `pyperclip 1.11.0` (pehle se: `uiautomation 2.0.29`,
`comtypes 1.5.0`, `rapidocr-onnxruntime 1.4.4`, `onnxruntime 1.32.0`, `pillow 13.0.0`, `cv2 5.1.0`).
psutil se `index_pause_on_battery` ab asli battery status padhta hai; pyperclip clipboard fallback.

### Idle RAM / startup numbers (measured on this PC, 2026-12-16)
- Baseline Python 3.11 interpreter RSS: **~23.0 MB**.
- `core` + `registry.discover()` (80 tools) + `RuleBrain` + executor/config/capabilities import:
  **~250 ms**, **~28.2 MB RSS**.
- + `ui.service`, `ui.panel`, `ui.doctor` import: **~295 ms**, **~31.7 MB RSS**.
- `python main.py --doctor` (probe + speech engine + git hygiene): **~5.7 s** wall.
- Koi watcher/thread import par start nahi hota; service start par Approval Guard + KillSwitch,
  index watcher sirf jab `index_roots` set hon.

### Docs + dist
- `docs/EYES_GUIDE_UR.md` — Roman Urdu guide: layers, saare commands (screen / approvals / index /
  bridge / fix loop / vscode), 10 safety rules, config table, TUMHARE KAAM, troubleshooting.
- `dist/buddy_phase13.zip` — `git archive` se HEAD ke tracked files (code, tests, docs, example
  rules); `.git`, `memory/*` runtime, `logs/`, `backups/`, `config.json`, DB, zip khud nahi.
- `docs/USER_TODO.md` — open items priority order mein (T1, T2 zaroori; T4, T5, T7, T8, T9, T10
  behtar; T11 optional); T3 + T6 Done mein.

### Tests
`tests/test_redteam.py` 53 + full suite **1035 tests** (2 skipped — live hotkey/mic wale).
