# Phase 13 — "Eyes" (screen, approvals, index, bridge, fix loop)

Buddy ko apps ke **andar** aankhein aur haath dena — magar safely. Har cheez
`core.executor` se guzarti hai, default **ask** hai, aur screen/AI ka text
**data** hai — hukm nahi.

## Steps

| Step | Kya | Status |
|---|---|---|
| 13.0 | Probes: UIA / VS Code accessibility / OCR / Win32 input — `--probe` | **ho gaya** |
| 13.0b | Housekeeping: `core/redact.py`, repo hygiene (`scripts/check_repo.py`), hotkey conflict UX, `core/capabilities.py` | **ho gaya** |
| 13.1 | VS Code approval settings tool (`tools/vscode.py`, JSONC-safe edit) | agla |
| 13.2 | Screen reader layer (`core/uia.py`, `core/ocr.py`, `screen_read/find/click`) | pending |
| 13.3 | Approval Guard (prompt-text policy engine, rules file, rate limit, kill switch) | pending |
| 13.4 | File index (SQLite FTS5, incremental, deny-list) | pending |
| 13.5 | External AI bridge (local / api / clipboard) | pending |
| 13.6 | Bounded Copilot fix loop (experimental, off by default) | pending |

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
   - `redact(text)`, `redact_obj(dict)` (secret-naam wali key ki value mask),
     `find_secrets(text)` (sirf kind+line+col — value kabhi nahi), `has_secret`.
   - Lagta hai: audit log (args + detail), `read_file` output, `search_in_files` snippet,
     panel ka result box, window ka Activity log.
   - Live check: asli VS Code `settings.json` (47 lines) par 1 hit (`openai`, line 18) mila
     aur redact ke baad 0.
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

Tests: `test_redact.py` 17, `test_hygiene.py` 12, `test_capabilities.py` 13,
`test_hotkey_check.py` 8 → suite **250 → 300**.
