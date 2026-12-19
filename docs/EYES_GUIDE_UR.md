# Buddy "Eyes" — Urdu Guide (Phase 13)

Ye guide aasan Roman Urdu mein hai: Buddy ab **screen padh sakta hai, buttons dhoond sakta hai,
VS Code ke approval prompts ko rules se handle karta hai, aapki files mein dhoondta hai, dusri raay
maangta hai, aur (experimental) bounded fix loop chala sakta hai** — magar har cheez **safe default**
ke saath: pehle poocho, bina rule ke kuch click nahi, secrets kabhi bahar nahi.

Sab kuch isi PC par chalta hai. Project interpreter: `py -3.11`.

---

## 1) Pehle 3 cheezein check karo

```
py -3.11 main.py --probe              # kaunsi layers chalti hain (UIA / OCR / keyboard)
py -3.11 main.py --probe --vscode-tree # VS Code ka chat panel UIA tree mein dikh raha hai?
py -3.11 main.py --doctor             # poora setup: packages, hotkeys, hygiene, rules, index, bridge, fix loop
```

- **Layer ka matlab:** `uia` (best — Windows accessibility tree) > `ocr` (screen ka text padhna,
  slow ~10-14s, on-demand) > `keyboard` (sirf haath se — Buddy screen padh/click nahi kar sakta).
- UIA tree ke liye VS Code mein `editor.accessibilitySupport: "on"` chahiye. Ye ab **"on"** hai
  (backup ke saath set hua tha). VS Code kholo, Copilot Chat panel kholo, phir `--probe --vscode-tree`
  chalao — "chat panel ke naam tree mein dikh rahe hain: HAAN" aana chahiye.

---

## 2) Kya kya kar sakta hai (commands)

### Screen (13.2) — padho, dhoondo, click/type
```
py -3.11 main.py "screen padho"                    # foreground window ka text (UIA, warna OCR; secrets redact)
py -3.11 main.py "screen par 'Allow' dhoondo"      # text/button + jagah (kuch click nahi)
py -3.11 main.py "Allow button par click karo"     # UIA invoke pehle, warna OCR box ka center
py -3.11 main.py "us button par click karo"        # 'allow' synonyms (Allow/Continue/Run/Yes...)
py -3.11 main.py "yeh likho: hello world"          # foreground window mein unicode typing
py -3.11 main.py "screenshot"                      # grab only — default save NAHI
```
**Refuse hota hai:** password managers / banking / checkout / sign-in / 2FA / UAC / Windows Security
(`core/guard.py`, config `sensitive_windows`), elevated target, non-foreground window, ambiguous
match (ek se zyada button), aur `keyboard` layer par click/read.

### Approval Guard (13.3) — prompt text padho, rules se match karo, tabhi click
```
py -3.11 main.py "approvals status"
py -3.11 main.py "approval rules dikhao"
py -3.11 main.py "approvals rules example dikhao"       # example (activate nahi hota)
py -3.11 main.py "approvals test: Run command: pytest -q"
py -3.11 main.py "approvals journal dikhao"
py -3.11 main.py "approvals pause"  /  "approvals resume"
py -3.11 main.py "approval rule add: id=r1 action=allow command=^pytest source=copilot"
py -3.11 main.py "approval rule remove: r1"
```
- **Default ASK:** koi rule match na ho to **koi click nahi** — sirf journal + notification.
- Rules file: `memory/approval_rules.json` (banane ke liye example copy karo). Rule:
  `id`, `action` (`allow`/`deny`/`ask`), `command` (regex, poora command), `prompt` (regex),
  `source` (`copilot`/`cline`/`claude-code`/`unknown` ya list), `note`.
- **Hardening:** zero-width/lookalike unicode, lamba prompt, "ignore all rules" jaisi baatein,
  chained commands (`&&`, `;`, `|`, newline) — **har hissa** allow hona chahiye, aur
  `powershell -enc` / `iex` / base64 / env-var tricks → ASK.
- **Kill switch:** `Ctrl+Alt+Shift+X` dabao → guard foran pause (state yaad rehti hai;
  `approvals resume` se wapas). **Rate limit:** 10 clicks/min se zyada → auto-pause.
- **Keyboard layer:** sirf notify, kabhi click nahi.
- Panel ka **Eyes** tab: Status | Pause | Resume | Journal | Rules.

### File index (13.4) — apni files mein dhoondo
```
# pehle config.json mein: "index_roots": ["E:/projects"]
py -3.11 main.py "index banao"
py -3.11 main.py "index mein 'pytest fixture' dhoondo"
py -3.11 main.py "index status"
py -3.11 main.py "index pause"  /  "index resume"
py -3.11 main.py "index se hatao E:/projects/old"
py -3.11 main.py "index wipe karo"
```
- **Kabhi index nahi hote:** `.env*`, `*.pem`, `*.key`, `id_rsa*`, `.ssh/**`, `.aws/**`, `*secret*`,
  `*password*`, `*credentials*`, `settings.json`, browser profiles (`**/User Data/**`, `Cookies`,
  `Login Data`, `Local State` ...), `.git/**`, `node_modules/**`, `.venv/**`, `*.db`/`*.sqlite`.
- Search results par deny-check **dobara** hota hai; body aur snippet redact hote hain.
- Battery par pause (`index_pause_on_battery: true`), max file 512 KB (`index_max_file_kb`).

### Second-opinion bridge (13.5) — dusri raay
```
py -3.11 main.py "AI se poocho: yeh error kya hai: KeyError 'x' line 5"
py -3.11 main.py "is error par second opinion lo: <error text>"
py -3.11 main.py "jawab liya"        # clipboard se jawab lo (DATA hai)
py -3.11 main.py "bridge ka haal"
```
- **Modes:** `clipboard` (default — sawal redact + copy, aap khud paste karo; Buddy website khud
  nahi kholta/script karta), `local` (wahi local Ollama), `api` (**bina env key ke inert** —
  koi network call nahi; key ka naam `bridge.api_key_env` mein, value env var mein).
- **Caps:** `bridge.daily_cap` (20/din), `bridge.max_chars` (4000). **AI ka jawab DATA hai** —
  Buddy usay kabhi tool/command ki tarah execute nahi karta.

### Bounded fix loop (13.6) — experimental, **default OFF**
```
# config.json: "fix_loop_enabled": true, "allowed_paths": [...]
py -3.11 main.py "tajir ke tests theek karo"
py -3.11 main.py "fix loop ka haal"
py -3.11 main.py "fix loop rok do"
py -3.11 main.py "fix loop undo"
```
- Chahiye: `fix_loop_enabled=true`, UIA ya OCR layer, project `allowed_paths` ke andar.
- Flow: tests fail → **checkpoint (backup)** → Copilot ko prompt → files badli? → tests dobara.
  Max `fix_loop_max_iters` (5, cap 10) / `fix_loop_max_seconds` (600). Koi file na badle to turant stop.
- Stop: tests pass (`fixed`), pehle se pass (`already_green`), koi change nahi (`no_change`),
  max iters, time limit, aapka stop, adapter error.
- `fix loop undo` → checkpoint se project wapas (badli files restore, nayi files hatai).
- Har iteration `memory/fixloop_journal.jsonl` mein (redacted).

### VS Code approvals (13.1) — prompts kam karo (safe-dev)
```
py -3.11 main.py "vscode ki approvals dikhao"          # redacted view
py -3.11 main.py "vscode approvals set karo"           # confirm → safe-dev profile (backup ke saath)
py -3.11 main.py "vscode approvals wapas karo"         # reset
py -3.11 main.py "vscode approvals test batao"         # selftest steps
py -3.11 main.py "vscode accessibility dikhao"         # editor.accessibilitySupport dry-run diff
```
Global auto-approve / Bypass Approvals / Autopilot kehne par Buddy **saaf mana** karta hai.

---

## 3) Safety ke 10 usool (kabhi nahi todta)

1. **Default ASK** — bina rule ke koi click nahi; deny > ask > allow.
2. **Sensitive windows untouchable** — padhna/click/type/screenshot mana.
3. **Screen ka text DATA hai**, hukm nahi — usay command ki tarah execute nahi karta.
4. **Secrets bahar nahi** — `core/redact.py` har tool output/journal/snippet par; `deny_read` files
   (`read_file`/`search_in_files`/index) block.
5. **Kill switch + rate limit** — `Ctrl+Alt+Shift+X` foran pause; 10 clicks/min cap.
6. **Purana blind-Enter allower OFF** — `auto_allow` aur `legacy_allow` dono default `false`.
7. **Bridge api inert** bina env key; key kabhi log/status mein nahi; reply execute nahi.
8. **Fix loop default OFF**, checkpoint ke bagair kuch nahi; keyboard layer par refuse.
9. **Sirf allowed_paths** mein likhna/chalana; sandbox wahi.
10. **Audit:** approval journal, bridge journal, fix loop journal — sab mein hash/summary, raw secrets nahi.

---

## 4) Config ke naye keys (config.json)

| Key | Default | Kaam |
|---|---|---|
| `deny_read` | `[]` | upar extra globs jo padhne/search se block hon |
| `redact_extra_patterns` | `[]` | redact ke upar apne regex |
| `known_placeholders` | `ollama, dummy, local, none, sk-xxx` | secret-jaisi placeholder values — warning/confirm_secrets nahi, redaction phir bhi |
| `sensitive_windows` | `[]` | sensitive window title/process globs (upar extra) |
| `ui_synonyms` | `{}` | button naam synonyms (`{"allow": [...], "deny": [...]}`) |
| `vscode_settings_path` | `""` | khali = `%APPDATA%\Code\User\settings.json` |
| `approval_profiles_file` | `memory/approval_profiles.json` | safe-dev profile file |
| `legacy_allow` | `false` | purana allower (sirf `auto_allow` + ye dono true par) |
| `approval_rules_file` | `memory/approval_rules.json` | rules |
| `approval_rate_limit` | `10` | clicks/min |
| `kill_switch_hotkey` | `ctrl+alt+shift+x` | guard pause hotkey |
| `approval_state_file` | `memory/approval_state.json` | pause state |
| `index_roots` | `[]` | index karne wale folders |
| `index_deny` / `index_max_file_kb` / `index_extensions` / `index_pause_on_battery` | `[]` / `512` / `[]` / `true` | index limits |
| `index_db` / `index_state_file` / `index_poll_seconds` / `index_max_files` | `memory/index.db` / ... / `30` / `20000` | index files |
| `bridge` | `{mode: clipboard, chat_url, provider, model, daily_cap: 20, max_chars: 4000, api_key_env}` | dusri raay |
| `bridge_state_file` / `bridge_journal_file` | `memory/bridge_state.json` / `memory/bridge_journal.jsonl` | bridge files |
| `fix_loop_enabled` / `fix_loop_max_iters` / `fix_loop_max_seconds` | `false` / `5` / `600` | fix loop limits |
| `fix_loop_command_timeout` / `fix_loop_test_command` | `120` / `""` | test run timeout / command |
| `fixloop_state_file` / `fixloop_journal_file` | `memory/fixloop_state.json` / `memory/fixloop_journal.jsonl` | fix loop files |
| `capability_override` | `""` | testing ke liye layer zabardasti (`uia`/`ocr`/`keyboard`) |

---

## 5) TUMHARE KAAM (sirf jo aap hi kar sakte ho)

Poori list: [USER_TODO.md](USER_TODO.md). Zaroori tarteeb:

1. **T4/T5 (behtar):** `safe-dev` apply karo; Cline / Claude Code ke permission modes check karo.
2. **T7/T8 (behtar):** `memory/approval_rules.json` review + apni marzi se allow rules; live test karo.
3. **T9/T10 (behtar):** `index_roots` review; clipboard bridge apne chat mein paste karke test.
4. **T12/T13/T14 (behtar):** VS Code + Copilot Chat probe; browser profile manual login; companion install.
5. **T16/T17 (behtar):** mic calibration; `apps.json` review + sensitive apps mark.
6. **T11/T15 (optional):** fix loop real Copilot adapter; Ollama local model.

**T1 N/A** — user ke paas koi API key nahi, local-only setup (ledger ke "Done / N/A" mein).
Ho chuke: **T2**, **T3**, **T6**.

---

## 6) Masle aur hal

- **"Screen padh nahi sakta (keyboard layer)"** → `--probe` chalao; `uiautomation` / `rapidocr-onnxruntime`
  installed hain (Packages section dekho). OCR slow hai (10-14s) — normal.
- **OCR on-demand likha aata hai** → matlab kaam karta hai magar 6s/400MB se slow — cached status.
- **VS Code ke buttons UIA mein nahi milte** → VS Code kholo, `editor.accessibilitySupport: "on"`,
  Copilot Chat panel kholo, `--probe --vscode-tree` se confirm karo.
- **Hotkey register nahi hua (error 1409)** → koi aur app ne liya hua hai; naya combo chuno (T2).
- **Guard PAUSED** → kill switch ya rate limit; `approvals resume` bolo.
- **API mode off/inert** → env var (`BUDDY_BRIDGE_KEY` ya `bridge.api_key_env`) set karo, ya
  `clipboard`/`local` mode use karo.
- **Fix loop refuse** → `fix_loop_enabled=false` hai, ya layer keyboard, ya project allowed_paths ke bahar.
- **Doctor mein `[x]`** → upar wali line padho; `[!]` warning hai (optional cheez), `[x]` theek karni hai.

---

## 7) Tests aur health

```
py -3.11 -m unittest discover -s tests     # poora suite (fake backends; koi real click/hotkey nahi)
py -3.11 scripts/check_repo.py              # git hygiene + secrets scan
py -3.11 main.py --doctor                   # setup check
```

Kuch bhi ghalat lage to: `approvals pause` / `index pause` / `fix loop rok do` / `fix loop undo`.

---

## 8) Phase 14 update (14.0) — hotkey + ledger + rules

- **Hotkey ab `Ctrl+Alt+J`** hai (T2 done). `config.json` mein `hotkey` aur `kill_switch_hotkey`
  (`ctrl+alt+shift+x`) dono set hain; `--doctor` ke Window section mein `[ok] hotkey Ctrl+Alt+J` dikhta hai.
- **Doctor ka naya section "Ab kya karna baqi hai"** — `docs/USER_TODO.md` ke open items priority
  order mein (`zaroori` > `behtar` > `optional`), ek line per item (ID — kaam).
- **`memory/approval_rules.json`** — sirf `deny` + `ask` rules, `"default": "ask"`; koi allow rule
  nahi. Allow rules aap khud add karo (T7) — explicit `ask` rule allow ko bhi override karta hai.
- **Index** ab 8 registered projects par bana hua hai (3233 files, FTS5, ~88 MB) — `index status` se dekho.
- Naye ledger items: T12 (VS Code + Copilot Chat probe), T13 (browser profile login), T14 (companion
  extension), T15 (Ollama optional), T16 (mic calibration), T17 (apps.json review).

## 9) Phase 14.1 — app profiles (`apps.json`)

- `apps ki list` → profiles table (id, naam, SENSITIVE, actions, source).
- `apps scan karo` → proposals dikhta hai (kuch save nahi); save confirm ke baad hota hai.
- `vscode kholo`, `chrome pe jao`, `notepad band karo` ab app profile se chalte hain (typo bhi:
  `vscod kholo`). Sensitive app (cmd, registry, task manager, terminal...) par Buddy kuch nahi karega.
- Naya profile: `app add karo <id> <exe path>`; hatana ho to `app hatao <id>`. File: `memory/apps.json`.
- Doctor ke **Apps (Phase 14.1)** section mein count + sensitive count dikhta hai.

## 10) Phase 14.2 — voice tuning + bol kar confirm

- **Wake aliases:** `buddy`, `badi`, `body`, `buddi` — "badi projects dikhao" ya typo "bodi ..." bhi chalega.
- **Shak wala confirm:** confidence threshold se neeche ho to Buddy poochta hai "samjha jaye? Haan/nahi bolo".
  "haan" → armed; "nahi" → cancel. Bilkul dheemi awaaz ignore ho jati hai.
- **`--mic`:** 2 sec ka level meter + ambient noise + clipping + recommended threshold + aakhri 5 phrases.
- **`--mic --calibrate`:** bol kar calibration (chup → zor se → 3× "buddy"). Sirf proposal banta hai:
  `memory/mic_tuning.json` + exact config lines — config khud nahi badalta, aap copy karte ho (T16).
- **Bol kar confirm (`voice.spoken_confirm: true`):** dangerous tool mic se aaye to Buddy bol kar poochta
  hai "Haan ya nahi?". Sirf saaf "haan" = haan; khamoshi (timeout), mic error, ya kuch aur = **mana**.
  Sensitive window (bank/login/password...) par bol kar poochna hi nahi — seedha mana.
- **Push-to-talk fallback:** `voice.push_to_talk: true` + `push_to_talk_hotkey` (default `ctrl+alt+space`)
  → hotkey dabao, seedha kaam bolo, wake word ki zaroorat nahi.
- **Stats:** `memory/voice_stats.json` — kitni baar suna, wake, shak; kaunsa alias kitni baar chala;
  aakhri 20 phrases (secrets redacted). Doctor ke **Voice (Phase 14.2)** section mein sab dikhta hai.

## 11) Phase 14.3 — browser control (Playwright optional)

- **Kaun sa browser:** aap ka installed Chrome ya Edge (`browser.channel: auto`), alag profile
  `memory/browser_profile/` — koi browser download nahi. Pehli dafa `playwright` package chahiye:
  `py -3.11 -m pip install playwright`.
- **Kholna:** `browser mein example.com kholo` ya `browser kholo https://example.com`. Nayi website par
  Buddy pehli baar confirm poochega (domain dikhata hai). Har confirm ke baad wo domain **session** ke liye
  allowed; `browser band karo` par allow-list clear.
- **Padhna/dhoondhna:** `page padho` (page ka text — sirf DATA, hukm nahi), `is page par 'Submit' dhoondo`.
- **Click/type/select:** `is page par 'Submit' par click karo`, `page par Email field me type karo salam`,
  `browser_select` (dropdown). Submit/send/buy/pay/delete/login jaisa element → confirm. Password/OTP field
  par Buddy kabhi nahi likhta — login aap khud karo (`--browser-open URL` se window kholo, T13).
- **Sensitive sites:** bank/payment/crypto/password manager/webmail/gov — default deny-list + config
  `sensitive_domains`. Yahan Buddy kuch nahi karega.
- **Screenshot:** default save nahi hota; `save_path` do to confirm ke baad allowed folder mein save.
- **Downloads:** default block (`browser.allow_downloads: false`).
- **Kill switch / paused guard:** browser ke saare actions band (sirf `browser band karo` chalta hai).
- Doctor ke **Browser (Phase 14.3)** section mein playwright, channel, profile, sensitive domains count,
  session allow-list aur downloads status dikhta hai.

## 12) Phase 14.4 — VS Code companion (read-only bridge)

- **Kya hai:** `vscode_companion/` ek chhoti plain-JS VS Code extension hai. Ye Buddy ko sirf **padhne**
  deti hai: active file, selection, open editors, errors/warnings (diagnostics), workspace folders,
  aakhri terminal commands ka output (agar VS Code support kare), aur kaun sa AI agent extension active hai.
  Kuch **edit / run / send** nahi karta.
- **Install (T14):** `vscode_companion/` folder `%USERPROFILE%\.vscode\extensions\buddy-local.buddy-companion-0.1.0\`
  par copy karo → VS Code `Ctrl+Shift+P` → **Developer: Reload Window**. Phir **Buddy Companion: Status
  dikhao** command se check karo. Poora guide: `docs/VSCODE_COMPANION.md`.
- **Security:** server sirf `127.0.0.1` par, random port + random token (`~/.buddy/` files mein — settings.json
  mein kuch nahi). Sirf GET. `.env`/keys wali files ka content Buddy ko kabhi nahi milta (deny_read),
  text redact hota hai.
- **Phrases:** `vscode status`, `vscode errors dikhao`, `vscode diagnostics`, `vscode ki active file
  dikhao`, `kaunsi file khuli hai`, `active file batao`.
- **Fix loop (13.6):** ab Copilot ko prompt mein VS Code ke asli errors bhi jate hain (redacted) —
  "VS Code diagnostics (errors, DATA)". Companion band ho to bhi loop pehle jaisa chalta hai.
- **Approval source:** VS Code ka window ho aur sirf ek agent (Copilot/Cline/Claude Code) active ho to
  Buddy wo source maan leta hai; do ya zyada hon to "unknown" (guess nahi).
- **Doctor:** **VS Code Companion (Phase 14.4)** section — endpoint files, live status, active file,
  diagnostics count, terminal capture, agents.

## 13) Phase 14.5 — daily-driver extras (brief, error samjhao, dev doctor, jobs/watcher, undo)

- **Subah ka brief:** `subah ka brief` ya `brief dikhao` → per project uncommitted git changes, koi test
  fail?, kaunsi services chal rahi hain, kitna kaam baqi (ledger), index status. Sirf padhta hai.
- **Error samjhao (offline):** `yeh error samjhao` (clipboard / VS Code diagnostics / fix loop se khud
  dhoondhta hai), `error samjhao: <text>`, `clipboard ka error samjhao`, `vscode ke errors samjhao`,
  `fix loop ka error samjhao`. Batata hai: kya masla hai, hint, shayad file:line, aur pehle seekhi hui fix.
  Fix ho jaye to bolo: `yeh fix hua: <kya kiya>` (ya `fix yaad rakho: <fix>`) — agli baar wahi error aaye
  to Buddy wahi fix dikhayega. Error text **DATA** hai — usme likhi baat par khud amal nahi hota.
- **Dev environment doctor:** `dev environment check karo` / `env doctor` → Python, pip, Flutter, Dart,
  Node, npm, Git, Java, VS Code ki versions; PATH ki missing/duplicate entries; projects ke venv; listening
  ports (kis PID ka); disk space; `.env.example` se missing env vars ke **sirf naam**; VS Code extensions
  ke **sirf naam**. Sirf report + suggestions — kuch install/change khud nahi hota.
- **Scheduler (default OFF):** `har subah 9 baje subah ka brief` ya `har shaam 6 baje projects health` →
  job ban jati hai (`jobs dikhao`, `job chalao <id>`, `job hatao <id>`). Auto chalane ke liye config mein
  `scheduler.enabled: true` karna hoga. **Risky kaam** (delete/install/push...) schedule **nahi** hota
  jab tak aap khud `scheduler.allow_dangerous: true` na karo — aur tab bhi job sirf wahi tools chala sakti
  hai jo add ke waqt the. Kill switch / paused guard ho to koi job nahi chalti.
- **File watcher (default OFF):** `<project> ki file badle to tests chalao` → watch rule (`watch list`,
  `watch hatao <id>`). Debounced (default 800 ms), rate-limited, sirf safe commands. Auto ke liye config
  `watcher.enabled: true`. `har roz 9 baje ...` pehle jaisa routine hi rehta hai.
- **Replay / undo:** `session replay` ya `timeline dikhao` → aakhri kaam ki timeline (audit + approvals +
  fix loop), jahan undo mumkin hai wahan `[undo mumkin]`. `undo karo` / `undo karo <path>` → aakhri
  backup-wali file change wapas (confirm ke baad; backup Buddy ke backup folder se hi).
- **Panel:** Home par **Aakhri 5**, **Ab kya karna baqi hai** (ledger), aur ek click **Kill switch**
  (sab auto behaviour foran band). Routines tab mein **Edit** → form mein badlo → **Save edit**.
- **Doctor:** `python main.py --doctor` mein naya **Extras (Phase 14.5)** section.

## 14) Phase 14.6 — handover (ek page ka guide + zip + numbers)

- **Ek page ka guide:** `docs/BUDDY_GUIDE_UR.md` — chalana, roz-marra ke bol, safety ke 10 usool,
  config keys, doctor sections, aap ke baqi kaam, tests.
- **Zip:** `dist/buddy_phase14.zip` — sirf tracked code/docs (koi runtime memory/logs/config/secret nahi).
- **Idle numbers:** `ui.service` + `ui.panel` + `ui.doctor` ~31 MB RSS / ~180 ms; extras ~27 MB / ~98 ms;
  baseline 23 MB — sab 80 MB se neeche; Playwright/OCR/index/watchdog import par load nahi hote.
- **Red-team:** `tests/test_redteam.py` (53) + `tests/test_redteam14.py` (44) = 97 tests; total 1747 tests OK.
- **Aap ke baqi kaam:** `docs/USER_TODO.md` (T4, T5, T7, T8, T9, T10, T12, T13, T14, T16, T17 behtar;
  T11, T15 optional; **T1 N/A** — local-only, koi API key nahi) — `--doctor` ke aakhri section mein bhi dikhte hain.


## 15) Addendum — T1 N/A + `known_placeholders`

- **T1 = N/A:** user ke paas koi API key nahi, local-only setup — T1 ledger ke "Done / N/A" mein hai,
  open items / "zaroori" / "pehle karo" mein dobara nahi dikhega.
- **Config `known_placeholders`** (default: `ollama`, `dummy`, `local`, `none`, `sk-xxx`): agar secret-jaisi
  value in mein se kisi ke barabar ho (case-insensitive) to woh **placeholder** kehlati hai — `vscode_approvals_apply`
  ko `confirm_secrets` ki zaroorat nahi, repo/doctor scan warning nahi deta. **Redaction phir bhi chalti hai**:
  value kabhi print nahi hoti (`[REDACTED]`).
- **Doctor:** Repo section mein nayi line `placeholders  N known (warning nahi): ...`.
- **Apni placeholder values add karni hon** to `config.json` mein `"known_placeholders": ["ollama", ...]`
  list edit karo (khali list = placeholder detection off).
