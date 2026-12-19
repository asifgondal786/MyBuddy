# JARVIS: Phase 0-13

Brain swappable hai, hands (tools) ready hain, yaaddasht hai, local LLM hai, ek jumle
mein kai kaam chalte hain, waqt wale kaam (routines) hain, tray + global hotkey hai,
mic test + apps control hai, **control panel** — saare features ek window se — aur
**Phase 13 "Eyes" mukammal (13.0–13.7)**: `--probe` (kaunsi layer chalti hai: UIA / OCR /
keyboard), **13.1** VS Code approval settings tool (prompts kam karne ke liye, JSONC-safe
edit + backup), **13.1b** readers on (`uiautomation` + `rapidocr-onnxruntime` project
interpreter mein; OCR on-demand), **13.2** screen tools (`screen_read`, `screen_find`,
`screen_click`, `screen_type` — UIA/OCR layer, sensitive window refuse, default screenshot
save nahi), **13.3** Approval Guard (prompt text padh kar rules se match, default ASK, rate
limit, kill switch, journal, panel ka **Eyes** tab), **13.4** file index (SQLite FTS5 + LIKE
fallback, incremental, deny-list, watcher), **13.5** second-opinion bridge (clipboard / local /
api — reply DATA hai), **13.6** bounded Copilot fix loop (experimental, default OFF, checkpoint +
undo), aur **13.7** final hardening (red-team tests, doctor sections, guide, zip). Urdu guide:
[docs/EYES_GUIDE_UR.md](docs/EYES_GUIDE_UR.md). Jo kaam sirf aap kar sakte ho uska ledger:
[docs/USER_TODO.md](docs/USER_TODO.md). Poora plan: [docs/PHASE_13.md](docs/PHASE_13.md).
Core ke liye **koi pip package zaroori nahi** (sirf Python 3.10+).

## Sab se aasan shuru: Desktop ka Buddy icon
Desktop par **Buddy** ka icon (amber ring) — jab chaho double-click karo, panel khul
jayega. Icon dobara banane ke liye: `run.bat --shortcut`, ya panel ke **Settings >
Desktop icon**. Hatana ho to `run.bat --no-shortcut`.

Andar se `Buddy.bat` hi chalta hai: wo khud aisa Python dhoond leta hai jisme tkinter
ho (yahan `python` = bundled 3.13 jisme tkinter nahi), phir window bina terminal kholta hai.
Terminal wala raasta chahiye to `run.bat --doctor`.
Control panel ke 7 tabs:

| Tab | Kya karta hai |
|---|---|
| **Home** | On / Off / Lock, pichhli dafa ka recap, har tab ka shortcut |
| **Tools** | 80 tools — list se chuno, form bharo, **Chalao** (safety + confirm wahi) |
| **Projects** | registry, Start / Stop / Open folder / Health (sab) |
| **Routines** | list, "Abhi chalao", "Hatao", naya routine (roz ka waqt ya har X minute) |
| **Memory** | facts + history, nayi yaad, "Bhool jao" |
| **Voice** | **Mic test shuru** (jo suna + jo samjha, kuch chalta nahi), Doctor |
| **Settings** | hotkey, allowed paths, allow titles, brain, tray, auto_allow — save |

Neeche hamesha: **Activity** (3 lines), type karne ki jagah (Enter = chalao), aur
`Quit` / `Password badlo`.

| Home | Tools |
|---|---|
| ![Home](docs/panel-home.png) | ![Tools](docs/panel-tools.png) |

| Voice (mic test chalu) |
|---|
| ![Voice](docs/panel-voice.png) |

## Sab se pehle: mic theek hai ya nahi
```
python main.py --doctor      # poora setup: python, tkinter, brain, memory, tray, mic, engine
python main.py --mic         # bolo — jo suna aur jo samjha, dono dikhata hai
```
Ya seedha window se: **Voice** tab > **Mic test shuru** — wahi output, wahi preview.
`--mic` kuch **chalata nahi**, sirf dikhata hai:
```
  [wake] sun raha hoon...
  [wake] suna: "buddy"  (yaqeen 0.93)
  [wake] theek hai — ab kaam bolo (jaise 'projects dikhao')
  [kaam] suna: "projects dikhao"  (yaqeen 0.71)
          -> project_list
```
Agar `[x] Koi microphone nahi mila` aaye to Windows Settings > Privacy & security >
Microphone dekho. Agar engine na chale to Settings > Time & language > Speech mein
English speech install karo.

## Chalane ka tareeqa (Windows, local PC)
Buddy cloud pe nahi chalta. Vercel ya Supabase ki zaroorat nahi.
Standby pe rehta hai, aur sirf tab kaam karta hai jab tum **BUDDY** kehte (ya likhte) ho.

```
Buddy.bat                      # double-click: seedha control panel (koi terminal nahi)
Desktop ka Buddy icon          # wahi cheez, desktop se (ek dafa --shortcut se banao)
run.bat                        # console se: same window, args pass hote hain
run.bat --doctor               # setup check
run.bat --probe                # Eyes probe: UIA / OCR / keyboard layer kaun chalti hai
run.bat --hotkey-check ctrl+alt+j   # hotkey free hai? (conflict ho to doosra chuno)
python main.py                 # window (agar python mein tkinter ho)
python main.py --shortcut      # Desktop par icon banao (--no-shortcut = hatao)
python main.py --console       # terminal standby (mic + type)
python main.py --mic           # mic test (kuch chalta nahi, sirf dikhata hai)
python main.py --due           # jo routines due hain, chala kar bahar
python main.py echo salam      # ek command seedha
```

`Buddy.bat` / `run.bat` khud `py -3.11`, `py -3.14`, `py`, `python` — jo bhi tkinter
ke saath mile, chun lete hain (isi liye `python` ka version farq na pade).

Pehli dafa window password mangti hai. Unlock ke baad mic On hota hai.
**On** / **Off** se sunna band ya chalu karo. **Lock** se password wapas lagta hai.
Checkbox Windows login pe window kholta hai. `BUDDY` ke baad hi kaam chalta hai, maslan `buddy echo salam`.
Window ka **X** dabane se Buddy band nahi hota — tray mein chala jata hai (**Ctrl+Alt+B** se wapas).
Optional behtar features: `pip install -r requirements.txt` (psutil, pillow, pyperclip)

Tests: `python -m unittest discover -s tests -t .`  (1747 tests — Phase 14.7 tak)

## Secrets, repo hygiene, hotkey conflict (Phase 13.0b)
- **`core/redact.py`** — ek hi jagah secrets chhupana: tokens, `Bearer`, URL credentials,
  private key blocks, `KEY=value` / `"key": "value"` (quoted JSON keys bhi), aur VS Code
  jaisi pair-shape `{"name": "<sensitive naam>", "value": "..."}` (naam sensitive ho to value
  mask). Lagta hai audit log, `read_file`, `search_in_files`, panel output aur activity log
  par. `[REDACTED]` dikhta hai, value kabhi nahi. `find_secrets()` sirf kind + line + naam
  batata hai.
- **`core/deny.py` (`deny_read`)** — `read_file` aur `search_in_files` in files ko chhoote
  hi nahi: `.env*`, `*.pem`, `*.key`, `id_rsa*`, `.ssh/**`, `.aws/**`, `*secret*`,
  `*password*`, `*credentials*`, `settings.json`. Config `deny_read` se apne globs add karo.
  Exception: VS Code `settings.json` sirf `tools/vscode.py` padhta hai (redact ke saath).
- **`scripts/check_repo.py`** (aur `--doctor` ka **Repo** section) — check karta hai ke
  `backups/`, `memory/`, `logs/`, `*.db`, `screenshots/`, `approval_journal*` git-ignore hain,
  aur koi tracked file secret jaisi na lage. `python scripts/check_repo.py` problems par exit 1.
- **Hotkey conflict** — agar `Ctrl+Alt+B` kisi aur app ne pakra ho to doctor/panel seedha
  batate hain aur `python main.py --hotkey-check ctrl+alt+j` se naya test kar sakte ho;
  badalne ke liye `config.json` ka `"hotkey"` ya Settings tab.
- **`core/capabilities.py`** — layer (`uia` > `ocr` > `keyboard`) ek jagah; `--probe` ise
  `memory/capabilities.json` mein yaad rakhta hai, baqi steps (13.2+) yahin se poochte hain.
  `capability_override` sirf testing ke liye.

## VS Code approvals (Phase 13.1)
Prompts click karne ke bajaye VS Code ki **apni** approval rules set karo — sirf
`chat.tools.*.autoApprove` keys, JSONC-safe patch (comments, order, CRLF, BOM waise hi),
aur har write se pehle byte-identical backup.
```
jarvis> vscode ki approvals dikhao      # approval-related keys + secrets ke NAAM (value nahi)
jarvis> vscode approvals set karo       # profile safe-dev apply (dangerous -> confirm)
jarvis> vscode approvals wapas karo     # sirf Buddy ki add/change ki hui keys wapas
jarvis> approvals test batao            # step-by-step manual selftest guide
```
Tools (Tools tab mein bhi): `vscode_settings_show` (safe), `vscode_approvals_apply`
(dry_run=true = SAFE sirf exact unified diff; dry_run=false = dangerous + confirm),
`vscode_approvals_reset` (dangerous), `vscode_approvals_selftest` (safe).
- **`safe-dev` profile** — `memory/approval_profiles.json` mein banta hai (aap edit kar sakte ho):
  allow `pytest`, `python -m pytest`, `git status|diff|log`, `flutter test|analyze`,
  `dart analyze`, `npm test`, `ruff`, `black --check`; manual/deny `git push`,
  `pip|npm|yarn|pnpm add|install|remove`, `flutter pub add|install|remove|get`, `rm|del`,
  `curl|wget ... | sh`, `sudo`, `reg|regedit`, `deploy|taskkill|shutdown`; edits
  `**/.env*`, `**/*.pem`, `**/*.key`, `.github/workflows/**` hamesha manual; URLs sirf localhost.
- **Secrets pre-flight** — settings mein secret-jaisi value ho to apply se pehle warning
  (sirf naam, value kabhi nahi), Settings Sync ka warning, aur apply ke liye confirm_secrets ko true karna hota hai.
- **Refusal** — global auto-approve / Bypass Approvals / Autopilot kabhi set nahi hote
  (profile mein daal do to bhi apply refuse; "vscode me sab auto approve kar do" -> refuse).
- **Backup / undo** — backup `backups/` mein (git-ignored), `restore_backup` byte-identical
  wapas karta hai (Buddy ke apne backup wali file allowed folders ke bahar bhi restore hoti hai).
- `memory/vscode_managed.json` yaad rakhta hai Buddy ne kaunsi keys add/change ki thin —
  reset sirf wahi chhoota hai, aapke baqi edits waise hi rehte hain.
- Note: `editor.accessibilitySupport: "on"` Buddy khud nahi badalta — woh 13.2 (UIA) ke liye
  chahiye, jab aap chuno. Dry-run diff: `vscode_accessibility_preview` ("vscode accessibility dikhao").

## Eyes (Phase 13) — pehla step: probe
`--probe` kuch **badalta nahi** — sirf batata hai is PC par kaunsi layer chalti hai:
```
python main.py --probe
```
```
UIA     [--] uiautomation package   pip install uiautomation
VSCode  [ok] settings.json          C:\Users\...\Code\User\settings.json
        [! ] accessibilitySupport   set nahi (default auto) — 'on' karo taake tree mile
        [ok] Code.exe               version 1.150.0.0
OCR     [--] rapidocr package       pip install rapidocr-onnxruntime
        [ok] screen capture (Pillow)
input   [ok] SendInput callable, cursor (745, 262), foreground Code.exe
  Layers: keyboard      Chuna gaya layer: keyboard
```
| Layer | Kaam | Chahiye |
|---|---|---|
| `uia` | app ka tree, button **naam se** | `pip install uiautomation` + VS Code `editor.accessibilitySupport: "on"` |
| `ocr` | screen ka text + box | `pip install rapidocr-onnxruntime` |
| `keyboard` | keys / click | Windows SendInput — hamesha mojood |

`--doctor` mein bhi **Eyes (Phase 13)** section aata hai. Tool `eyes_probe` (safe) aur
"probe chalao" bhi wahi karte hain. Tafseel + aage ke steps: [docs/PHASE_13.md](docs/PHASE_13.md).

### Readers (13.1b) — UIA + OCR
`py -3.11 -m pip install uiautomation rapidocr-onnxruntime` (free) is project interpreter mein
install ho gaye. `--probe` har layer ka status `memory/capabilities.json` mein yaad rakhta hai:
`works` / `blocked` / `missing` / `on-demand` (OCR slow/bhaari ho to sirf zaroorat par).
```
python main.py --probe                # layers + status
python main.py --probe --vscode-tree  # VS Code ke UIA tree mein chat panel ke naam dikhte hain?
python main.py "vscode accessibility dikhao"   # editor.accessibilitySupport "on" ka dry-run diff (likhta nahi)
```
UIA tree ke liye VS Code mein `editor.accessibilitySupport: "on"` chahiye — **ab "on" laga hua hai**
(user ke kehne par, backup ke saath; ledger **T6** done). Jo kaam sirf aap kar sakte ho:
[docs/USER_TODO.md](docs/USER_TODO.md).

### Screen tools (13.2) — padho, dhoondo, click/type
Screen ka text **data** hai, hukm nahi. Layer `core/capabilities.py` se aati hai (`uia` > `ocr` >
`keyboard`); `keyboard` layer par Buddy screen padh/click nahi kar sakta — saaf mana kar deta hai.
```
python main.py "screen padho"                     # foreground window ka text (UIA tree, warna OCR; secrets redact)
python main.py "screen par 'Allow' dhoondo"       # text/button + jagah (kuch click nahi)
python main.py "Allow button par click karo"      # UIA invoke pehle, warna OCR box ka center (foreground only)
python main.py "us button par click karo"         # 'allow' synonyms (Allow / Continue / Run / Yes ...)
python main.py "yeh likho: hello world"           # foreground window mein unicode typing (SendInput)
python main.py "screenshot"                       # sirf grab — default save NAHI (save=true par logs/screenshots)
```
- **Refuse:** sensitive windows (`core/guard.py`: password managers, banking/checkout, sign-in, UAC,
  Windows Security + config `sensitive_windows`), elevated target (UIPI), non-foreground window,
  ambiguous match (ek se zyada) — click se pehle match dobara verify hota hai.
- `screen_click` medium risk hai, `screen_type` medium; `screen_read`/`screen_find` safe.
- `screenshot` ab `window=` / `region="x,y,w,h"` / `save=` leta hai; poori screen tab refuse hoti hai
  jab foreground sensitive window ho.
- OCR slow hai (on-demand ~14s) — pehli dafa model load hota hai; capture disk par save nahi hota.

### Approval Guard (13.3) — prompt text padho, rules se match karo, tabhi click
Default **ASK** hai: koi rule match na ho to **koi click nahi** — sirf journal + notify.
```
python main.py "approvals status"                     # guard state, rules count, layer, rate limit, kill switch
python main.py "approval rules dikhao"                # loaded rules + lint warnings
python main.py "approvals rules example dikhao"       # example rules (memory/approval_rules.example.json)
python main.py "approvals test: Run command: pytest -q"   # prompt text ko rules par test karo (kuch click nahi)
python main.py "approvals journal dikhao"             # aakhri decisions (hash + redacted summary)
python main.py "approvals pause"  /  "approvals resume"
python main.py "approval rule add: id=r1 action=allow command=^pytest source=copilot"
python main.py "approval rule remove: r1"
```
- Rules file: `memory/approval_rules.json` (`approval_rules_file`), rule = `id`, `action` (`allow`/`deny`/`ask`),
  `command` (regex, poora command match), `prompt` (regex), `source` (`copilot`/`cline`/`claude-code`/`unknown`
  ya list), `note`. Galat regex load nahi hota (error doctor mein).
- **Hardening:** zero-width/unicode lookalikes strip, lamba prompt → ASK, "ignore rules" jaisi injection
  phrases → ASK, chained commands (`&&`, `;`, `|`, newline) ka **har** hissa allow hona chahiye,
  `powershell -enc` / `iex` / `Invoke-Expression` / base64 blobs → ASK.
- **Rate limit:** `approval_rate_limit` (default 10/min) cross → guard auto-pause + notify.
- **Kill switch:** `kill_switch_hotkey` (default `ctrl+alt+shift+x`) → foran pause (state file mein yaad).
- **Keyboard layer:** sirf notify, kabhi click nahi. Har decision `logs/approval_journal.jsonl` mein
  (raw prompt nahi — sirf 12-char hash + 160-char redacted summary).
- Panel: **Eyes** tab (Status | Pause | Resume | Journal | Rules). Doctor: **Approvals (Phase 13.3)**
  section (auto_allow, legacy_allow, rules lint, guard state, kill switch hotkey).
- `legacy_allow` default `false` — purana blind-Enter allower sirf `auto_allow` + `legacy_allow` dono true
  par chalta hai. Example rules file activate nahi hota jab tak copy na karo.

### File index (13.4) — apni files mein dhoondo (FTS5, secrets kabhi nahi)
Default koi root nahi — jab tak `config.json` mein `index_roots` na daalo, kuch index nahi hota.
```
python main.py "index banao"                      # index_roots scan (incremental; nayi/badli files hi)
python main.py "index mein 'pytest fixture' dhoondo"   # FTS5 search (LIKE fallback), redacted snippet
python main.py "index status"                     # db size, files, roots, FTS5?, paused?, battery?
python main.py "index pause" / "index resume"
python main.py "index se hatao E:/proj/old"       # sirf index se (disk se nahi)
python main.py "index wipe karo"                  # poora DB delete (disk safe)
```
- **Kabhi index nahi hote:** `core/deny.py` (`.env*`, `*.pem`, `*.key`, `id_rsa*`, `.ssh/**`, `.aws/**`,
  `*secret*`, `*password*`, `*credentials*`, `settings.json`), browser profiles (`**/User Data/**`,
  `AppData/Local/Google/**`, `AppData/Roaming/Mozilla/**`, `Cookies`, `Login Data`, `Web Data`,
  `Local State` ...), `.git/**`, `node_modules/**`, `.venv/**`, `*.db`/`*.sqlite`. Config `index_deny`
  se extra globs. Search results par deny-check **dobara** hota hai.
- **Limits:** `index_max_file_kb` (512), `index_extensions` (khali = default text list, warna sirf wahi),
  `index_max_files` (20000), binary (null byte) skip, symlink dirs follow nahi (loop safe),
  body + snippet `core/redact.py` se redact.
- **Watcher:** service chalu ho to har `index_poll_seconds` (30) incremental pass; `index_pause_on_battery`
  (true) par battery par pause; `index_pause`/`index_resume` state `memory/index_state.json` mein.
- **SQLite:** `memory/index.db` — `files` table + `files_fts` (FTS5 `unicode61`); FTS5 na ho to LIKE fallback.
- Doctor: **Index (Phase 13.4)** section. Panel: koi tab nahi (tools + RuleBrain se chalta hai).

### Second-opinion bridge (13.5) — dusri raay (clipboard / local / api)
Sawal pehle **redact + truncate** (`bridge.max_chars`) hota hai. Reply **DATA** hai — Buddy kabhi khud
execute nahi karta. Chat website ko script **nahi** karta, browser khud nahi kholta.
```
python main.py "AI se poocho: yeh error kya hai: KeyError 'x' line 5"   # clipboard par copy (default)
python main.py "is error par second opinion lo: <error text>"            # wahi clipboard flow
python main.py "jawab liya"                                              # clipboard se reply lo (DATA)
python main.py "bridge ka haal"                                          # mode, ready/inert, cap usage
```
- Modes (`config.json` → `bridge.mode`): `clipboard` (default — copy only, aap paste karo), `local`
  (wahi local Ollama, kuch bahar nahi), `api` (**inert** jab tak `bridge.api_key_env` wala env var set
  na ho — koi network call nahi). Providers: `openai` / `anthropic`, `bridge.model` zaroori.
- Caps: `bridge.daily_cap` (default 20/din), `bridge.max_chars` (4000). Journal
  `memory/bridge_journal.jsonl` mein sirf hash + redacted summary.
- Tools: `ask_ai` (SAFE; api mode par MEDIUM), `bridge_reply` (SAFE), `bridge_status` (SAFE).
- Doctor: **Bridge (Phase 13.5)** section. Panel: koi tab nahi.

### Bounded fix loop (13.6) — experimental, **default OFF**
`config.json` mein `"fix_loop_enabled": true` (default `false`) + UIA/OCR layer + project
`allowed_paths` ke andar. Loop: tests fail → checkpoint (backup) → Copilot ko prompt → files badli? →
tests dobara — max `fix_loop_max_iters` (5, cap 10) / `fix_loop_max_seconds` (600) tak. Koi file na
badle to turant rukta hai. Har iteration `memory/fixloop_journal.jsonl` mein (redacted).
```
python main.py "tajir ke tests theek karo"     # project = path ya projects.json ka naam (confirm leta hai)
python main.py "fix loop ka haal"              # enabled?, layer, state, project, checkpoint
python main.py "fix loop rok do"               # current iteration ke baad stop
python main.py "fix loop undo"                 # checkpoint se project wapas (restore + nayi files hatao)
```
- **Refuse:** `fix_loop_enabled=false`, layer `keyboard` (UIA/OCR chahiye), project allowed_paths ke bahar,
  test command na mile.
- **Stop conditions:** tests pass (`fixed`), pehle se pass (`already_green`), koi file nahi badli
  (`no_change`), `max_iters`, time limit (`timeout`), user stop (`stopped`), adapter error.
- **Adapters:** `FakeCopilot` (tests) aur `CopilotAdapter` (experimental real: VS Code focus → type
  prompt → Enter → screen read, injectable steps). Real adapter live test ledger **T11** mein hai.
- Tools: `fix_loop` (DANGEROUS, confirm), `fix_loop_status` (SAFE), `fix_loop_stop` (SAFE),
  `fix_loop_undo` (MEDIUM). Doctor: **Fix loop (Phase 13.6)** section.
- CLI confirm ab non-interactive / Ctrl+C par default **deny** karta hai (crash nahi).

### Phase 14 (bina API key) — 14.0 housekeeping
Phase 14 ka poora record: [docs/PHASE_14.md](docs/PHASE_14.md). Step 14.0 mein:
- **Hotkey fix (T2 done):** `config.json` mein `"hotkey": "ctrl+alt+j"` aur `"kill_switch_hotkey":
  "ctrl+alt+shift+x"` (dono `--hotkey-check` se free nikle; backup `backups/` mein). Doctor ab
  `[ok] hotkey Ctrl+Alt+J` dikhata hai.
- **Index live (T9):** `index_roots` mein sirf 8 registered project paths; `index_build` →
  4355 scanned, 3233 indexed, 14 denied skip, FTS5, ~88 MB.
- **Approval rules (T7):** `memory/approval_rules.json` = `"default": "ask"` + 5 deny + 4 ask rules,
  **koi allow rule nahi**; engine mein naya `ask` action (deny > ask > allow) aur `default` sirf `ask`.
- **`core/ledger.py`** — `docs/USER_TODO.md` ka `## Open items` parse karta hai (priority order).
- **Doctor** ke aakhir mein **"Ab kya karna baqi hai"** section: open ledger items ek-ek line par
  (`[behtar] T4 — ...`), aur Ollama band hone par saaf message (rules se chalega, LLM optional T15).

### App profiles (Phase 14.1) — `apps.json`
- **`core/apps.py`** — app profile model + `AppStore` (`memory/apps.json`, config `apps_file`): `id`,
  `aliases`, `exe`/`launch`, `process`, `window_title_patterns`, `default_args`, `working_folder`,
  `sensitive`, `allowed_actions`, `source_hint`. Fuzzy alias matching: rapidfuzz (optional) → difflib.
- **`core/app_scan.py`** — read-only scan: Start Menu shortcuts + App Paths registry + registered projects
  + builtin catalog; likely-sensitive apps (`SENSITIVE: <lafz>`) auto-mark; save sirf confirm ke baad.
- **Tools:** `apps_list`, `apps_scan` (save=true → confirm), `app_profile_add`, `app_profile_remove`,
  `app_open`, `app_focus`, `app_close` (DANGEROUS → confirm), `app_type`, `app_click` (13.2 ke
  `ScreenType`/`ScreenClick` reuse). Sensitive app par koi action nahi; unknown app → "kaunsi app?" + suggestions.
- **Phrases:** `vscode kholo` / `vscod kholo` (typo) → `app_open`; `chrome pe jao` → `app_focus`;
  `notepad band karo` → `app_close`; `apps ki list`; `apps scan karo`; `app add karo <id> <path>`;
  `vscode me type karo ...`; `vscode me Save par click karo`.
- **Doctor:** naya **Apps (Phase 14.1)** section (profiles, sensitive count, path).
- Is PC par: **125 profiles, 19 sensitive**; Notepad real open/focus/close test ho chuka.

### Voice tuning + spoken confirm (Phase 14.2) — `voice/`
- **`voice/wake.py`** — `WakeMatcher`: wake aliases (`buddy`, `badi`, `body`, `buddi`), exact + fuzzy
  (rapidfuzz optional → difflib), lead words (`hey/ok/okay`), `judge(text, conf)` → `wake` / `confirm`
  ("Shak: ... samjha jaye? Haan/nahi bolo.") / `ignore`; `VoiceStats` (`memory/voice_stats.json`,
  redacted last 20 phrases + per-alias hits). Config: `voice` section (aliases, thresholds, confirm timeout).
- **`voice/audio.py`** — mic level measure (winmm, no extra package): RMS/peak/dBFS, clipping detection,
  meter line, ambient vs loud analysis → recommended threshold + advice (dheemi awaaz / shor / clipping).
- **`voice/calibrate.py`** — `--mic --calibrate`: bol kar ambient + loud + 3× wake word; likhta hai sirf
  proposal `memory/mic_tuning.json` + exact config lines (config khud **nahi** badalta).
- **`voice/confirm.py`** — spoken confirm: sirf saaf "haan" = allow; "nahi", khamoshi (timeout), mic error,
  kuch aur = **deny**; sensitive window par bol kar poochna hi nahi (deny).
- **`--mic` extended** — 2 sec ambient/level meter, recommended threshold, clipping, aakhri 5 phrases,
  aliases/thresholds, phir wake word loop (fuzzy + "did you mean" confirm).
- **Push-to-talk fallback** — config `voice.push_to_talk: true` + `push_to_talk_hotkey` (default
  `ctrl+alt+space`, is PC par free) → hotkey dabao, seedha kaam bolo (wake word nahi chahiye).
- **Doctor:** **Voice (Phase 14.2)** section (aliases, thresholds, spoken confirm, push-to-talk, stats,
  mic tuning proposal, devices, speech engine).
- Is PC par real bol kar calibration aap ka kaam hai (T16); tests fake audio/ear se.

### Browser control (Phase 14.3) — `core/browser/`, `tools/browser.py`
- **Playwright optional** (`py -3.11 -m pip install playwright` — sirf Python package, **koi browser download
  nahi**): system ka Chrome/Edge `channel` se (`browser.channel: auto` → chrome phir msedge), dedicated
  profile `memory/browser_profile/` (git-ignored; login yahin save — T13). Visible window, worker thread.
- **9 tools:** `browser_open url`, `browser_read` (DATA note, max chars), `browser_find text|role`,
  `browser_click target` (element re-verify; `confirm_danger`), `browser_type target text` (password/OTP
  hard-block), `browser_select option target`, `browser_screenshot` (default save NAHI; `save_path` →
  confirm + allowed folder), `browser_tabs` (list; `select=N` switch), `browser_close` (allow-list clear).
- **Safety:** `sensitive_domains` deny-list (29 defaults: bank/payment/crypto/password manager/webmail/gov
  + config extra) → refused; **per-session domain allow-list** — nayi website par pehli visit `browser_open`
  DANGEROUS confirm (domain dikhata hai), config `browser.allowed_domains` hamesha allowed; har action se
  pehle current page domain check (redirect/navigation par nayi/sensitive site → block/warning); sirf
  http/https (javascript:/file:/data: mana); dangerous labels (submit/send/post/buy/pay/delete/login/
  transfer/confirm...) ya `type=submit` element → DANGEROUS confirm ya `confirm_danger=true`; password/OTP
  fields par typing/click kabhi nahi; login wall → "aap khud login karo (T13)"; downloads blocked by
  default (`browser.allow_downloads` false); rate limit 40/min; kill switch/paused guard sab actions band
  (sirf `browser_close` chalta hai); page content = DATA (hukm nahi); cookies/storage kabhi read nahi.
- **CLI:** `py -3.11 main.py --browser-open URL` (T13 manual login ke liye visible window).
- **Phrases:** `browser mein example.com kholo` / `browser kholo https://...` → `browser_open`;
  `page padho` → `browser_read`; `is page par 'Submit' dhoondo` → `browser_find`; `is page par 'Submit'
  par click karo` → `browser_click`; `page par Email field me type karo ...` → `browser_type`;
  `browser tabs` → `browser_tabs`; `browser band karo` → `browser_close`.
- **Doctor:** **Browser (Phase 14.3)** section (playwright, channel, profile, sensitive domains count,
  session allow-list, downloads, read limit).
- Real demo (is PC par, local test page): open → read → find → type Email → password refused → select →
  click "Say Hello" → read reflects email → click "Submit" (confirm) → link navigation → screenshot
  (no-save + saved) → tabs → PayPal refused → close (allow-list clear). Tests fake backend se.

### VS Code companion (Phase 14.4) — `vscode_companion/`, `core/vscode_bridge.py`
- **Extension (plain JS, koi npm nahi):** `vscode_companion/` (`package.json`, `extension.js`, `README.md`)
  — read-only local server sirf `127.0.0.1` par random port, har request par random token
  (`X-Buddy-Token`), `Host` check. Port/token **settings.json mein nahi** — user profile ke
  `~/.buddy/vscode_companion.port` / `.token` files mein (env `BUDDY_COMPANION_DIR` se badal sakta hai).
  Koi POST route / edit / command / send **nahi**.
- **Routes (GET only):** `/health`, `/state`, `/active_file` (path, language, dirty, cursor, selection),
  `/editors`, `/diagnostics` (`vscode.languages.getDiagnostics`), `/workspace`, `/terminal` (aakhri 5
  shell commands ka output tail — VS Code 1.151 ke stable shell-integration API se, warna `supported:false`),
  `/agents` (installed/active Copilot/Cline/Claude Code + single active source hint).
- **Buddy client (`core/vscode_bridge.py`):** stdlib + DI; sirf whitelisted routes; loopback proxy bypass;
  response size cap; `deny_read` respected (denied file ka selection/diagnostics **kabhi nahi**), text par
  `redact` + truncate.
- **3 tools (total 101):** `vscode_status`, `vscode_diagnostics` (`path`, `severity`, `limit`),
  `vscode_active_file` (`include_selection`) — sab SAFE.
- **Phrases:** `vscode status`, `vscode errors dikhao`, `vscode diagnostics`, `vscode ki active file dikhao`,
  `kaunsi file khuli hai`, `active file batao`, `errors dikhao`.
- **Fix loop hook (13.6):** har iteration companion se project ki error diagnostics leta hai (preferred
  source) → prompt mein "VS Code diagnostics (errors, DATA)" (redacted, max 15); companion band ho to
  khali list — loop waisa hi chalta hai. Result `diagnostics` count + journal `companion_diag`.
- **Approval source hint:** `detect_source()` VS Code window par companion se source leta hai jab exactly
  ek known agent extension active ho (warna `unknown` — guess nahi).
- **Doctor:** **VS Code Companion (Phase 14.4)** section (endpoint files, live status, active file,
  diagnostics, terminal capture, agents).
- **Install (T14 — user):** `vscode_companion/` ko `%USERPROFILE%\.vscode\extensions\buddy-local.buddy-companion-0.1.0\`
  copy karo → VS Code `Developer: Reload Window` → `Buddy Companion: Status dikhao`. Details:
  `docs/VSCODE_COMPANION.md`.
- Demo (real): asli `extension.js` Node + fake VS Code API mein chala → Buddy bridge real HTTP par
  `/state`, `/diagnostics` (secret redacted, `.env` diagnostics skip), `/terminal`, `/agents` → approval
  source `copilot`; POST → 405, galat token → 401; deactivate par port file hat gayi. Tests fake http +
  loopback server se.

### Daily-driver extras (Phase 14.5) — brief, error explainer, dev env doctor, jobs/watcher, replay/undo
- **Morning brief (`core/brief.py` → `morning_brief` tool, SAFE):** "subah ka brief" — per project
  uncommitted git changes (branch, dirty/untracked, aakhri commit), last failing tests (fix loop journal +
  failed routines), chal rahe services (tracked processes), open ledger items, index status. Sections
  config `morning_brief.include` ya arg `include` se. Read-only — koi command nahi chalata.
- **Error explainer (`core/explain.py` → `explain_error`, `record_fix`; SAFE):** error text (clipboard /
  VS Code diagnostics / fix loop journal / routine output / seedha text) → pattern-based explanation +
  hint + file:line (aakhri Python frame ya `file:line:col`) + milti-julti files (index) + pichhla kaam
  (memory). "yeh fix hua: …" (`record_fix`) fix ko `memory/error_fixes.json` mein redact karke yaad rakhta
  hai; agli baar wahi error aaye to fix dikhta hai. Optional clipboard bridge hand-off (`ask_ai=true`).
  Poora offline; error text DATA hai.
- **Dev environment doctor (`core/devenv.py` → `dev_env` tool, SAFE):** Python/pip/Flutter/Dart/Node/npm/
  Git/Java/VS Code versions, PATH problems (missing/duplicate/khali), projects ke venvs, listening ports
  with owner (psutil optional) + Buddy tracked processes, disk space, `.env.example` se missing env var
  **sirf naam** (values kabhi nahi), VS Code extensions **sirf naam**. Sirf report + suggestions — kuch
  apply/install nahi.
- **Scheduler (`core/jobs.py` → `job_add`, `job_list`, `job_remove`, `job_run`):** safe kaam roz ek waqt
  (`at=HH:MM`) ya har kuch der baad (`every=seconds`). Default OFF (`scheduler.enabled: false`). Risky kaam
  bina stored confirmation policy (`scheduler.allow_dangerous`, sirf user set kare) add hi nahi hota —
  `PolicyError` saaf message ke saath; policy ho to bhi job sirf add ke waqt record hue tools chala sakti
  hai. Kill switch / paused guard ho to koi job nahi chalti; har run audit hota hai.
- **File watcher (`core/watcher.py` → `watch_add`, `watch_list`, `watch_remove`):** "tajir ki file badle to
  tests chalao" — project-scoped, pattern (`*.py,tests/**`), debounced (`watcher.debounce_ms`, default
  800 ms), rate-limited (`max_runs_per_min`), watchdog optional (warna polling). Sirf safe commands add
  hote hain; risky reject. Default OFF (`watcher.enabled: false`). Kill switch/paused → kuch nahi.
- **Replay / undo (`core/replay.py` → `replay`, `undo_action`):** timeline = audit log + approval journal
  + fix loop journal (naya pehle), `[undo mumkin]` flag; `undo_action` (MEDIUM, confirm) aakhri backup-wale
  file action (`write_file`/`edit_file`/`delete_file`) ka backup wapas laata hai (backup sirf
  `backup_dir` ke andar se).
- **Panel polish (`ui/panel.py`):** Home par **Aakhri 5** (recent actions), **Ab kya karna baqi hai**
  (ledger), one-click **Kill switch** (guard foran pause + journal); Routines tab mein **Edit** + **Save
  edit** (`routine_update` tool, MEDIUM).
- **Service wiring (`ui/service.py`):** `JobScheduler` sirf `scheduler.enabled=true` par, `Watcher` sirf
  `watcher.enabled=true` par start hote hain; stop par band; results panel queue mein.
- **Phrases:** `subah ka brief`, `brief dikhao`, `yeh error samjhao`, `is error ka matlab kya hai`,
  `clipboard ka error samjhao`, `vscode ke errors samjhao`, `fix loop ka error samjhao`,
  `error samjhao: <text>`, `yeh fix hua: <kya kiya>`, `fix yaad rakho: <fix>`, `dev environment check karo`,
  `env doctor`, `har subah 9 baje <safe kaam>` (job), `jobs dikhao`, `job chalao X`, `job hatao X`,
  `<project> ki file badle to <safe kaam>`, `watch list`, `watch hatao X`, `session replay`,
  `timeline dikhao`, `undo karo [path]`. (`har roz 9 baje …` pehle jaisa `routine_add` hi rehta hai.)
- **Doctor:** **Extras (Phase 14.5)** section — brief sections, seekhi hui fixes, scheduler (on/off, jobs,
  allow_dangerous), watcher (on/off, rules, debounce, watchdog/polling), replay/undo counts.
- **Tools total 115** (101 + 14: `morning_brief`, `explain_error`, `record_fix`, `dev_env`, `job_add`,
  `job_list`, `job_remove`, `job_run`, `watch_add`, `watch_list`, `watch_remove`, `replay`, `undo_action`,
  `routine_update`).
- Demo (real): asli repo par brief (8 projects, 14 open ledger items, index 3233 files); real python
  traceback → explain + record_fix → dobara par learned fix; dev_env real machine (python 3.11.9, node
  v22.23.4, git 2.55.0, java 17, flutter/dart/npm/code missing; PATH 55 entries, 11 missing, 9 duplicate;
  venv 1; ports 30 listening; disk 74.3 GB free; env names 126; extensions 18); job_add → job_run →
  risky job_add reject → job_remove; watch_add → record_change → tick ok → risky reject → watch_remove;
  write_file → edit_file → replay `[undo mumkin]` → undo_action → content wapas. Tests fake/DI se.

## Apps control + Allow dialogs (Phase 11)
Buddy tumhari khuli apps dekhta hai, kisi ko saamne laata hai, aur usme keys bhej sakta hai.
```
jarvis> windows dikhao                  # kaunsi windows khuli hain (title, app, PID)
jarvis> vscode pe jao                   # us window ko saamne lao
jarvis> chrome focus karo
jarvis> enter dabao                     # jo window saamne hai, usme Enter
jarvis> allow kar do                    # Allow/Permission dialog dhoond kar haan
jarvis> window band karo notepad
```
`allow kar do` sab se upar wali window dhoondta hai jiska title allow/permission jaisa ho,
usay saamne laata hai, aur `Enter` bhej deta hai. Dialog na mile to bata deta hai ke abhi
saamne kya hai.

**Khud-ba-khud (opt-in).** `"auto_allow": true` karne par ek thread har 1.5 second dekhta hai
ke koi nayi allow window aayi; aayi to ek dafa haan kar deta hai (har window par sirf ek dafa).
```json
"auto_allow": true,
"allow_titles": ["allow", "permission", "approve", "copilot"],
"allow_keys": "enter",
"allow_interval": 1.5
```
- **Default band hai** — permission dialogs aksar install/delete/access ke liye hote hain,
  bina dekhe haan kehna theek nahi. `allow_titles` se tay karo kis title par haan ho.
- Jo kiya, wo history/audit mein jata hai aur window ke log mein dikhta hai.
- `window_close` dangerous hai (app se "save karna hai?" poochh sakta hai), baqi medium.

## Tray + global hotkey (Phase 10)
Window **band karne se Buddy band nahi hota** — tray mein chala jata hai. Wapas laane ke
do tareeqe: tray icon par click, ya **Ctrl+Alt+B** (poore system par, kisi bhi app ke upar).
```
tray menu:  Kholo | On | Off | Lock | Quit
```
- Hotkey dabate hi window saamne aati hai, aur agar Buddy off hai to On ho jata hai.
- Poora band karna ho to tray se **Quit** (ya window ka Quit button).
- Dono cheezein **Win32 API se seedha** hain (`RegisterHotKey`, `Shell_NotifyIcon`) — koi
  pip package nahi. Tray icon khud banta hai: `memory/buddy.ico` (amber ring, PIL ki zaroorat nahi).
- Hotkey badalna: `config.json` mein `"hotkey": "ctrl+shift+space"`. Khali `""` = hotkey band.
  Tray nahi chahiye to `"tray": false` (phir window band karna hi quit hoga).
- Hotkey pehle se kisi aur app ne pakra ho to window log mein saaf likh deti hai —
  Buddy phir bhi chalta rehta hai, sirf hotkey kaam nahi karega.
- Do dafa Buddy khologe to doosri copy ka hotkey register nahi hoga (pehli wali ka rahega).

## Routines — waqt wale kaam (Phase 9)
Ek routine = ek jumla (jo brain samajhta hai) + waqt. `memory/routines.json` mein rehta hai,
insaan bhi edit kar sakta hai.
```
jarvis> har roz 9 baje projects health
jarvis> har 30 minute memory
jarvis> har 2 ghante git status
jarvis> routines dikhao
jarvis> routine chalao projects-health
jarvis> routine hatao projects-health
```
```
projects-health   on  roz 09:00        agla 12h23m  pichhla 13 Dec 20:33 ok  → projects health
```
- Chalane ka raasta wahi hai jo tumhara hai: `brain.plan()` → `run_plan()`. Is liye safety,
  audit aur memory routines par bhi lagte hain.
- **Routine background mein chalta hai — poochhne wala koi nahi.** DANGEROUS step bina
  confirm ke cancel ho jata hai (aur MEDIUM tab jab `confirm_medium: true` ho). Is liye
  routine mein woh kaam rakho jo bina poochhe theek hain: health check, `git status`, `memory`.
- Roz wala routine chhoot jaye (PC band tha) to wo **agli subah** chalega, foran nahi.
  `every` wala routine (har 30 minute) chhoot jaye to app khulte hi ek dafa chal jata hai.
- Scheduler window ke **On** ke saath chalta hai (mic se azad — mic fail ho to bhi routines chalte
  hain), console session mein khud chalta hai, aur `python main.py --due` Windows Task Scheduler
  se bhi laga sakte ho (har 15 minute par, jo due ho wo chal jayega).
- `scheduler_interval` (default 20s) batata hai due routines kitni der mein check hon.
- Ek hi waqt par do jagah se chalne ka khatra nahi: `RoutineStore` file ka mtime dekhta hai,
  is liye window khuli ho aur tum CLI se routine add karo to scheduler ko bhi dikh jata hai.

## Ek jumle mein kai kaam (Phase 6)
Brain `plan()` deta hai — tarteeb se chalne wale actions. Jumla `aur` / `phir` /
`uske baad` / `then` / `,` / `;` par tootta hai.
```
jarvis> projects dikhao aur history limit=5
jarvis> demo chalao aur browser mein localhost:3000 kholo
jarvis> git status phir git diff
```
```
[1/2] project_start
  'demo' start ho gaya, PID 14872. Logs: ...\demo.log
[2/2] open_url
  Browser mein khola: localhost:3000
```
Qawaid:
- Har step executor se guzarta hai — safety, confirm, audit, memory sab wahi.
- **Pehla fail hua step wahin rok deta hai**; baqi steps nahi chalte
  (`core/planner.py` ka `stop_on_error=False` se sab chala sakte ho).
- Koi hissa samajh na aye to poora jumla ek hi action samjha jata hai — is liye
  `run_command echo a and b` tootta nahi.
- `--dry-run` poora plan dikhata hai, chalata kuch nahi.

## Local LLM (Phase 8)
`brain: "hybrid"` — pehle rules (tez, pakka), aur jab rules na pahunchein to local Ollama.
Model ko tools ki list + yaaddasht di jati hai, wo sirf JSON wapas karta hai:
`{"tool": "...", "args": {...}}` ya `{"say": "..."}`.
```
ollama serve                      # alag terminal
ollama pull smollm3:3b            # jo model chahiye
```
```json
"brain": "hybrid",
"llm": { "host": "http://127.0.0.1:11434", "model": "smollm3-3b-q4km", "timeout": 120, "num_ctx": 4096 }
```
- `brain`: `direct` | `rule` | `llm` | `hybrid`
- Ollama band ho, model na ho, ya JSON kharab ho — `decide()` `None` deta hai aur
  Buddy pehle jaisa chalta rehta hai. Band port par 30s ka cooldown, taake har
  command 2s zaya na kare.
- Chhote models ka context chhota hota hai (smollm3 ka 1024) — is liye prompt mein
  tools sirf naam + args ke saath jate hain, poore description nahi. `num_ctx` barha do.
- Model jo path khud bana de (jaise `E:\home\user\Workspace`) wo hata diya jata hai:
  agar path user ne likha nahi aur disk par mojood bhi nahi, arg drop ho jata hai.

## Yaaddasht (Phase 5)
`memory/buddy.db` (SQLite, stdlib). Do cheezein: **facts** aur **history**.
Har action khud ba khud history mein jata hai — kaunsa tool, kab, ok/error, kitne ms.
```
jarvis> yaad rakho tajir-port = 3000
jarvis> yaad rakho mera naam Ali hai
jarvis> yaad hai tajir              # search
jarvis> kya yaad hai                # sab
jarvis> bhool jao tajir-port
jarvis> history                     # pichhle kaam
jarvis> history tajir               # filter
jarvis> memory                      # facts/history count, DB path
```
Startup par Buddy khud batata hai ke pichhli dafa kya hua (`recap`).
Seedha tool bhi: `remember key=x value=y`, `recall query=tajir`, `forget key=x`, `memory_stats`.

## Aam bol chaal (RuleBrain, Phase 3)
Tool ka poora naam yaad rakhna zaroori nahi. Roman Urdu / English dono chalte hain:
```
jarvis> projects dikhao
jarvis> scan karo
jarvis> health
jarvis> CareerBridge-Frontend chalao      # registry ka project
jarvis> CareerBridge-Frontend band karo
jarvis> folder kholo E:\Tajir
jarvis> google.com kholo
jarvis> notepad kholo
jarvis> notes.md padho
jarvis> likho a.txt salam duniya
jarvis> dhoondo def foo in workspace
jarvis> logs web
jarvis> haal batao
jarvis> please projects dikhao            # "please/zara" wagera ignore ho jate hain
```
Seedha tool syntax bhi chalta hai (`write_file path=a.txt content="hi"`), aur tool ke naam
mein chhoti typo bhi pakar li jati hai (`proces_status` -> `process_status`).

## Projects (Phase 2)
`projects/projects.json` mein har project: naam, path, kind, start command, port, url, notes.
Kind aur start command khud andaza lag jate hain (`package.json` scripts, `pubspec.yaml`, `main.py`...).
```
jarvis> project_scan roots=E:\ depth=2        # naye projects dhoond kar add karo
jarvis> project_add name=tajir path=E:\Tajir port=3000
jarvis> project_list
jarvis> project_health                        # folder, git, port, process
jarvis> project_start name=tajir              # process_start ko reuse karta hai
jarvis> project_stop name=tajir
jarvis> project_remove name=tajir             # sirf registry se, files safe
```
Scan root `config.json` ke `project_scan_roots` mein bhi set kar sakte ho.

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

## Tools (Phase 1 + 2 + 5 + 9)
| Risk | Tools |
|---|---|
| safe | echo, read_file, list_dir, search_in_files, process_status, process_logs, git_status, git_diff, system_info, open_url, open_folder, clipboard_get, project_list, project_scan, project_health, project_open, remember, recall, history, memory_stats, **routine_list** |
| medium | run_command, write_file, edit_file, restore_backup, process_start, process_stop, git_commit, open_app, clipboard_set, screenshot, project_add, project_start, project_stop, forget, **routine_add, routine_run** |
| dangerous | delete_file, git_push, project_remove, **routine_remove** (aur run_command/process_start agar command mein push/install/rm/deploy wagera ho) |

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
`brain/base.py` mein `Brain.decide(text, context) -> Action`. Chaar brains:
- `direct_brain.py` — `tool key=value` (Phase 0/1)
- `rule_brain.py` — Roman Urdu + English intents, fuzzy tool naam (Phase 3)
- `llm_brain.py` — Ollama se JSON action, plus `HybridBrain` (Phase 8)
- `chat.py` tool — `say`, LLM ke jawab ke liye

`config.json` ka `"brain"` chunta hai. Executor, tools, safety wahi rahenge.

RuleBrain mein naya pattern: `brain/rule_brain.py` ke `RULES` list mein `(regex, handler)` daalo.

## Structure
```
core/    models, config, logger, registry, executor, projects (2), memory (5), planner (6),
         routines (9), keys (10), win32 (11), allower (11), probe (13.0),
         redact (13.0b), capabilities (13.0b), deny (13.0b), jsonc (13.1),
         guard (13.2), uia (13.2), ocr (13.2), winput (13.2), approvals/ (13.3), index (13.4),
         bridge (13.5), fixloop (13.6)
brain/   base.py, direct_brain.py, rule_brain.py, llm_brain.py, buddy_gate.py
tools/   shell, files, process, git, system, projects, memory, chat, routines, windows,
         eyes (13.0), vscode (13.1), screen (13.2), approvals (13.3), index (13.4), bridge (13.5),
         fixloop (13.6), dummy
scripts/ check_repo.py (13.0b)
safety/  policy.py
ui/      window, panel (12), cli, service, buddy, auth, startup, tray (10), hotkey (10),
         icon (10), doctor (11)
voice/   ear.ps1 (Windows Speech), local_ear.py
projects/ projects.json   memory/ (state + buddy.db + routines.json + buddy.ico)   plugins/   tests/
```

## Config (config.json)
| Key | Kaam |
|---|---|
| `allowed_paths` | in folders ke andar hi write/command |
| `project_scan_roots` | `project_scan` inhe dhoondta hai |
| `projects_file` | registry ki jagah (default `memory/projects.json`) |
| `process_start_grace` | process_start kitni der dekhe ke bacha zinda hai (default 2.0s) |
| `memory_enabled` | Phase 5 yaaddasht on/off |
| `memory_db` | SQLite file (default `memory/buddy.db`) |
| `routines_file` | routines ki jagah (default `memory/routines.json`) |
| `scheduler_interval` | due routines kitni der mein check hon (default 20s) |
| `hotkey` | global hotkey, jaise `ctrl+alt+b` (khali = band) |
| `tray` | `true` = window band karo to tray mein raho |
| `auto_allow` | allow/permission dialogs khud continue karo (default `false`) |
| `allow_titles` | kis title par haan (khali = default patterns) |
| `allow_keys` | allow dialog par key (default `enter`) |
| `brain` | `direct` / `rule` / `llm` / `hybrid` |
| `llm` | host, model, timeout, num_ctx (Phase 8) |
| `confirm_medium` | medium risk par bhi poocho |
| `capability_override` | (13.0b) layer zabardasti: `uia`/`ocr`/`keyboard` — sirf testing, khali = probe se |
| `redact_extra_patterns` | (13.0b) apne secrets ke liye extra regex list (redact ke upar) |
| `known_placeholders` | (14.7) secret-jaisi values jo sirf placeholder hain — default `ollama`, `dummy`, `local`, `none`, `sk-xxx`; in par warning / `confirm_secrets` nahi, redaction phir bhi chalti hai (value kabhi print nahi hoti) |
| `deny_read` | (13.0b) deny_read ke upar extra globs (defaults hamesha lagte hain) |
| `vscode_settings_path` | (13.1) VS Code settings.json ka path (khali = `%APPDATA%\Code\User\settings.json`, Insiders bhi) |
| `approval_profiles_file` | (13.1) approval profiles ki file (default `memory/approval_profiles.json`) |
| `sensitive_windows` | (13.2) sensitive windows ke upar extra globs (title/process par) |
| `ui_synonyms` | (13.2) button naam synonyms (`{"allow": [...], "deny": [...]}`) ke upar apne naam |
| `legacy_allow` | (13.3) purana blind-Enter allower — default `false` (sirf `auto_allow` ke saath) |
| `approval_rules_file` | (13.3) rules JSON (default `memory/approval_rules.json`) |
| `approval_rate_limit` | (13.3) guard ke clicks per minute (default 10; cross → auto-pause) |
| `kill_switch_hotkey` | (13.3) guard pause karne wala global hotkey (default `ctrl+alt+shift+x`) |
| `approval_state_file` | (13.3) pause/resume state (default `memory/approval_state.json`) |
| `index_roots` | (13.4) jin folders ko index karna hai (default `[]` — kuch index nahi) |
| `index_deny` | (13.4) index deny-list ke upar extra globs |
| `index_max_file_kb` | (13.4) is se badi file skip (default 512) |
| `index_extensions` | (13.4) khali = default text extensions; warna sirf wahi |
| `index_pause_on_battery` | (13.4) battery par index pause (default `true`) |
| `index_db` | (13.4) index DB path (default `memory/index.db`) |
| `index_state_file` | (13.4) pause/last-build state (default `memory/index_state.json`) |
| `index_poll_seconds` | (13.4) watcher polling interval (default 30, min 5) |
| `index_max_files` | (13.4) ek build mein max files (default 20000) |
| `bridge` | (13.5) `{mode: clipboard\|local\|api, chat_url, provider, model, daily_cap: 20, max_chars: 4000, api_key_env}` — env var ka **naam**, value kabhi config mein nahi |
| `bridge_state_file` | (13.5) usage/last reply state (default `memory/bridge_state.json`) |
| `bridge_journal_file` | (13.5) bridge journal (default `memory/bridge_journal.jsonl`) |
| `fix_loop_enabled` | (13.6) bounded Copilot fix loop — default `false` (experimental) |
| `fix_loop_max_iters` | (13.6) max iterations (default 5, hard cap 10) |
| `fix_loop_max_seconds` | (13.6) time limit (default 600) |
| `fix_loop_command_timeout` | (13.6) ek test run ka timeout (default 120) |
| `fix_loop_test_command` | (13.6) khali = auto-detect (`tests/` → unittest, warna pytest) |
| `fixloop_state_file` | (13.6) state (default `memory/fixloop_state.json`) |
| `fixloop_journal_file` | (13.6) journal (default `memory/fixloop_journal.jsonl`) |
| `apps_file` | (14.1) app profiles JSON (default `memory/apps.json`; example `memory/apps.example.json`) |
| `voice` | (14.2) `{wake_aliases: [buddy, badi, body, buddi], wake_threshold: 0.55, confirm_below_threshold: 0.35, spoken_confirm: false, push_to_talk: false, push_to_talk_hotkey: "ctrl+alt+space", confirm_timeout: 8.0, stats_file, tuning_file, phrase_log_size: 20}` |
| `sensitive_domains` | (14.3) extra sensitive-domain patterns (defaults `core/browser/guard.py`: bank/payment/crypto/password manager/webmail/gov) |
| `browser` | (14.3) `{channel: "auto"\|"chrome"\|"msedge", profile_dir: "memory/browser_profile", allowed_domains: [], allow_downloads: false, max_page_chars: 6000}` |
| `vscode_companion` | (14.4) `{enabled: true, timeout: 1.5, max_selection_chars: 2000, max_diagnostics: 50, max_message_chars: 300}` + endpoint files `~/.buddy/vscode_companion.port` / `~/.buddy/vscode_companion.token` (config keys `port_file`, `token_file`) |
| `morning_brief` | (14.5) `{projects: [], include: ["projects", "services", "ledger", "index"]}` |
| `scheduler` | (14.5) `{enabled: false, jobs_file: "memory/jobs.json", allow_dangerous: false, interval: 20.0}` — risky jobs ke liye `allow_dangerous: true` sirf user set kare |
| `watcher` | (14.5) `{enabled: false, debounce_ms: 800, poll_seconds: 2.0, rules_file: "memory/watch_rules.json", max_runs_per_min: 6}` |
| `error_fixes_file` | (14.5) seekhi hui error fixes JSON (default `memory/error_fixes.json`; `last_error.txt` usi folder mein) |

## Final handover (Phase 13.7)

**Phase 13 "Eyes" mukammal** — 13.0 se 13.7 tak sab steps ho gaye. Urdu guide (Roman):
[docs/EYES_GUIDE_UR.md](docs/EYES_GUIDE_UR.md). Tafseel + red-team notes:
[docs/PHASE_13.md](docs/PHASE_13.md). Aapke bache hue kaam: [docs/USER_TODO.md](docs/USER_TODO.md).

**Doctor (`py -3.11 main.py --doctor`)** ab dikhata hai: Python, **Packages (optional)**,
Brain, State, Window (tray + hotkey), Repo (git hygiene + secrets scan), **Eyes** (layers),
**Approvals** (auto_allow, legacy_allow, rules lint, guard state, kill switch hotkey),
**Index** (roots, db, FTS5/LIKE, state), **Bridge** (mode, ready/inert, cap usage, key present),
**Fix loop** (enabled, layer, state + checkpoint), Voice.
Is PC par abhi doctor ke 2 `[x]`: **hotkey Ctrl+Alt+B** kisi aur app ne pakra hua hai (T2) —
aur `[!]` warnings: ollama band (rules se chalega), OCR on-demand (cached), index roots khali (T9).

**Idle numbers (is PC par, `py -3.11`, measured 2026-12-16):** baseline interpreter RSS ~23 MB;
`core` + 80 tools + RuleBrain import ~**250 ms / 28 MB RSS**; `ui.service` + `ui.panel` + `ui.doctor`
import ~**295 ms / 32 MB RSS**; `--doctor` poora ~**5.7 s** (probe + speech engine ke saath).
Koi background watcher import par start nahi hota — sirf service/panel chalne par (aur index
watcher sirf jab `index_roots` set hon).

**Red-team (13.7):** `tests/test_redteam.py` 53 tests — adversarial approval prompts (injection,
zero-width/lookalike, chained commands, encoded/powershell/iex/base64/env tricks, multi-line
"Run command:"), sensitive windows, elevated target, deny_read, index planted secrets + stale
rows, bridge inert/redaction/cap, fix loop refuse/no-execute/undo, VS Code refusal + dry-run +
tampered profile. Red-team ne 3 asli gaps pakre aur fix hue: (1) multi-line prompt ki doosri
"Run command:" line ab extract hoti hai (pehle chhup jati thi), (2) broad allow rules ka lint
(`broad_reason`) ab lagta hai, (3) "global auto approve karo" / "bypass approvals karo" jaise
refusal phrases ab bina "vscode" prefix ke bhi refuse hote hain.

**Dist:** `dist/buddy_phase13.zip` — sirf git-tracked files (code, tests, docs, example rules);
koi `memory/` runtime file, `logs/`, `backups/`, `config.json`, `.git`, DB ya secret nahi.

**Aapke open items:** current list [docs/USER_TODO.md](docs/USER_TODO.md) mein hai (T1 **N/A** —
local-only, koi API key nahi; open: T4, T5, T7, T8, T9, T10, T11, T12, T13, T14, T15, T16, T17).
Ho chuke: T2, T3, T6. Har item ka copy-paste steps ledger mein hai.

## Final handover (Phase 14.6)

**Phase 14 "Daily driver" mukammal (bina API key, sab free/offline)** — 14.0 se 14.6 tak sab steps ho gaye.
Ek page ka Roman Urdu guide: [docs/BUDDY_GUIDE_UR.md](docs/BUDDY_GUIDE_UR.md). Tafseel:
[docs/PHASE_14.md](docs/PHASE_14.md) · Eyes/voice/browser/companion guide:
[docs/EYES_GUIDE_UR.md](docs/EYES_GUIDE_UR.md) · VS Code companion: [docs/VSCODE_COMPANION.md](docs/VSCODE_COMPANION.md).

**Kya bana (14.0–14.5):** ledger + doctor todo + rules (14.0); app profiles (14.1); voice tuning +
push-to-talk (14.2); controlled browser via Playwright optional (14.3); VS Code companion read-only
extension + 3 tools (14.4); morning brief, offline error explainer + seekhi fixes, dev environment
doctor, scheduler jobs + file watcher (default OFF, risky policy gate), panel polish (Aakhri 5, Kill
switch, ledger, routine Edit), session replay/undo (14.5). Tools total **115**; tests **1747**.

**Doctor (`py -3.11 main.py --doctor`)** sections: Python, **Packages (optional)**, Brain, State,
Window, Repo (secrets scan), **Eyes (Phase 13)**, **Apps (Phase 14.1)**, **Browser (Phase 14.3)**,
**VS Code Companion (Phase 14.4)**, **Extras (Phase 14.5)**, **Approvals (Phase 13.3)**, **Index
(Phase 13.4)**, **Bridge (Phase 13.5)**, **Fix loop (Phase 13.6)**, **Voice (Phase 14.2)**, aur
aakhir mein **"Ab kya karna baqi hai"** (ledger se open items).

**Idle numbers (is PC par, `py -3.11`, measured 2026-12-17):** baseline interpreter **23.0 MB** RSS;
`core` + registry (115 tools) + RuleBrain **29.1 MB / ~203 ms**; `ui.service` + `ui.panel` + `ui.doctor`
**30.7 MB / ~179 ms**; extras modules (brief/explain/devenv/jobs/watcher/replay + tools) **27.0 MB /
~98 ms**; `ui.window` **30.5 MB / ~170 ms** — sab **80 MB se neeche**. Playwright, OCR/onnxruntime,
index, watchdog, websockets, uiautomation, rapidfuzz, PIL import par **load nahi hote** (sirf core+tools
psutil import karta hai — pehle se, process tracking ke liye). Koi background watcher import par start
nahi hota; jobs/watcher sirf config enabled=true + service start par.

**Red-team (14.6):** `tests/test_redteam14.py` **44 tests** (Phase 13.7 ke 53 ke upar) — data-as-
instructions (explain/record_fix/diagnostics/brief), git_brief no-shell list args, devenv env values
kabhi nahi (sirf naam, `.env` file ignore, extensions sirf naam, ports sirf owner name, koi install nahi),
compound hidden risky job/watch reject, tampered jobs.json / watch_rules.json (policy off, empty
allowed_tools, command swap) → file safe, corrupt JSON graceful, paused/kill switch jobs+watcher+run_job
block, watcher pattern project se bahar nahi, replay backup abuse (index entry backup_dir ke bahar /
victim khud backup) refuse, failed/non-file actions undo nahi, timeline secret redaction, companion
unknown routes transport tak nahi jate, denied file selection/diagnostics hidden + redacted, oversized
response error, browser bad schemes/sensitive/kill switch backend start se pehle, sensitive app ke saare
actions refuse, routine update → risky run bhi cancel, doctor ke saare Phase 14 sections.

**Dist:** `dist/buddy_phase14.zip` — sirf git-tracked files (code, tests, docs, examples, sanitized
`config.json`; root `MyBuddy-phase14/`); koi runtime `memory/` file (sirf tracked examples), `logs/`,
`backups/`, `.git`, DB ya secret nahi.

**Aapke open items (priority order — poori tafseel [docs/USER_TODO.md](docs/USER_TODO.md) aur
`--doctor` ke aakhri section mein):**

| Priority | ID | Kaam (short) | Kaise (short) |
|---|---|---|---|
| behtar | **T4** | `safe-dev` approvals apply karo | `python main.py "vscode approvals set karo"` → confirm → selftest steps |
| behtar | **T5** | Cline / Claude Code permission modes check karo | un ki settings mein auto-approve / YOLO mode off confirm karo |
| behtar | **T7** | `approval_rules.json` review + apni marzi se allow rules | `approvals rules dikhao` → `allow` rules sirf bharosemand commands ke liye → `approvals resume` |
| behtar | **T8** | Approval Guard ka live test | VS Code + Copilot se `pytest` chalwao → `approvals journal dikhao` |
| behtar | **T9** | `index_roots` review karo | `index status` → `config.json` roots check → `index banao` |
| behtar | **T10** | Clipboard bridge live test | `AI se poocho: <sawal>` → chat mein paste → `jawab liya` → `bridge ka haal` |
| behtar | **T12** | VS Code kholo + Copilot Chat + `--probe --vscode-tree` | VS Code mein Copilot Chat panel kholo, phir `python main.py --probe --vscode-tree` |
| behtar | **T13** | Automation browser profile mein ek dafa manually login | `python main.py --browser-open <site>` → khud login karo (Buddy password nahi daalta) |
| behtar | **T14** | VS Code companion extension install + reload | `vscode_companion/` ko `%USERPROFILE%\.vscode\extensions\buddy-local.buddy-companion-0.1.0\` copy → Reload Window → `vscode status` |
| behtar | **T16** | Live mic calibration (bol kar) | `python main.py --mic --calibrate` → bolo → confirm |
| behtar | **T17** | `apps.json` proposals review + sensitive apps mark | `apps ki list` → `memory/apps.json` mein `"sensitive": true` mark karo |
| optional | **T11** | Fix loop real Copilot adapter (throw-away repo) | throw-away repo + `fix_loop_enabled: true` + Copilot Chat → `<project> ke tests theek karo` |
| optional | **T15** | Ollama + chhota local model | Ollama install + model pull → `config.json` mein model set |

Ho chuke: **T2** (hotkey), **T3** (auto_allow/legacy_allow off), **T6** (accessibility on).
**T1 = N/A** — user ke paas koi API key nahi, local-only setup; ledger ke "Done / N/A" mein hai aur
open / "zaroori" / "pehle karo" mein dobara nahi dikhega. `known_placeholders` config (default:
`ollama`, `dummy`, `local`, `none`, `sk-xxx`) wali secret-jaisi values placeholder kehlati hain —
warning / `confirm_secrets` ki zaroorat nahi, magar redaction phir bhi chalti hai (value kabhi print
nahi hoti).
Scheduler/watcher default OFF hain — on karna aap ki config marzi hai (`scheduler.enabled` /
`watcher.enabled`); risky jobs ke liye `scheduler.allow_dangerous: true` sirf aap set karein.
