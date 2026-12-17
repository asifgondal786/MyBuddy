# USER TODO — sirf wo kaam jo aap hi kar sakte ho (Phase 14)

Yeh ledger har step ke saath update hota hai. Har item mein: **kaam**, **kyun**, **kaise** (copy-paste),
**kaise pata chalega ke ho gaya**, **kya block karta hai**, **priority**.

Priority: `zaroori` > `behtar` > `optional`. Jo ho jaye use "Done" mein bhej diya jata hai.
`python main.py --doctor` ke aakhir mein **"Ab kya karna baqi hai"** section isi file se banta hai
(open items, priority order mein).

Phase 13 (13.0–13.7) aur Phase 14 (14.0–14.6) ka autonomous kaam agent karta hai; neeche **sirf wo kaam**
hain jo aap hi kar sakte ho. Ledger aakhri baar Phase 14.6 (final handover) par update hua.

## Open items

### T1 — Secrets rotate karo (zaroori)
- **Kaam:** `ANTHROPIC_AUTH_TOKEN` aur `cline.openAiApiKey` ko un ke providers par rotate karo; nayi values
  Windows **user environment variables** mein rakho (ya extension ki apni secret storage mein), aur
  `settings.json` se hatao.
- **Kyun zaroori:** abhi dono values `settings.json` mein plaintext hain (aur Settings Sync on ho to cloud
  mein bhi ja sakti hain). Rotate kiye bagair sirf file se hataana kaafi nahi.
- **Kaise:**
  1. Providers ke dashboards se purane tokens revoke karke naye banao.
  2. Windows: `setx ANTHROPIC_AUTH_TOKEN "<nayi value>"` (naya terminal kholo), phir VS Code settings mein
     `cline.openAiApiKey` ki line hatao.
  3. VS Code mein Settings Sync check karo (Settings > Turn on Settings Sync / accounts menu) — agar on hai
     to `settings.json` cloud par jati hai.
  4. `python main.py "vscode ki approvals dikhao"` chalao — secrets ki jagah "koi secret-jaisa pattern nahi mila" aana chahiye.
- **Verify:** `python main.py --doctor` ka **Repo / secrets scan** saaf, aur `vscode_settings_show` mein
  `Secrets: koi secret-jaisa pattern nahi mila`.
- **Blocks:** `safe-dev` apply bina `confirm_secrets` (T4); 13.5 bridge ka api mode (agar kabhi on karo).
- **Status:** open

### T4 — `safe-dev` approvals apply karo (behtar)
- **Kaam:** T1 ke baad `vscode approvals set karo` bolo (confirm karo), phir selftest steps follow karo.
- **Kyun zaroori:** VS Code khud tests/read-only git commands par prompt na poochhe — prompts kam, clicks zero.
- **Kaise:**
  1. `python main.py "vscode approvals set karo"` → confirm → `vscode_approvals_selftest` ke steps follow karo.
  2. VS Code mein Copilot Chat → Agent mode → bolo "run pytest" — prompt na aaye; "run git push" — prompt aaye.
  3. Wapas karna ho to `python main.py "vscode approvals wapas karo"`.
- **Verify:** `vscode_settings_show` mein `Buddy ne set ki hui keys (profile safe-dev)` dikhe; selftest ke steps pass.
- **Blocks:** prompts kam hona; 13.3 Approval Guard ka realistic test.
- **Status:** open

### T5 — Cline / Claude Code ke permission modes check karo (behtar)
- **Kaam:** Cline aur Claude Code extensions ki apni settings mein auto-approve / permission mode dekho ke koi
  "approve everything" / "auto-approve all" / "YOLO" mode ON na ho.
- **Kyun zaroori:** VS Code ki approval settings sirf Copilot ke liye hain; Cline/Claude Code apne prompts khud dikhate hain.
- **Kaise:** VS Code → Cline ka settings panel → Auto-approve section; Claude Code extension → permission mode.
  Jo non-secret setting dikhe (jaise `claudeCode.initialPermissionMode`) agent ko batao.
- **Verify:** agent ko bata do; wo `memory/approval_rules.json` (13.3) mein sources `cline` / `claude-code` ke liye rules bana sakta hai.
- **Blocks:** 13.3 ke rules ka Cline/Claude Code ke liye sahi hona.
- **Status:** open

### T7 — `approval_rules.json` review karo + apni marzi se allow rules add karo (behtar)
- **Kaam:** agent ne 14.0 mein `memory/approval_rules.json` bana di hai — sirf **deny** aur **ask** rules,
  `"default": "ask"`, koi allow rule nahi. Aap ise padho; jo commands aap khud allow karna chahte ho un ke
  liye `allow` rules add karo, phir `approvals resume` bolo.
- **Kyun zaroori:** default "ask" hai — jab tak koi allow rule nahi, koi auto-approval nahi hogi (yehi safe default hai).
  Explicit `ask` rule ka matlab: agar kal aap allow rule add karo aur wo bhi match kare, to bhi poocha jayega.
- **Kaise:**
  1. `python main.py "approvals rules dikhao"` ya `memory/approval_rules.json` kholo.
  2. `allow` rules sirf un commands ke liye add karo jin par aap bharosa karte ho (example: `memory/approval_rules.example.json`
     mein `allow-pytest`, `allow-git-read`). Broad pattern (jaise `.*` ya `^git`) engine khud reject karega.
  3. `python main.py "approvals resume"` (guard pause se chalu karna ho to).
- **Verify:** `python main.py "approvals status"` mein `rules loaded: N`, koi rule error nahi;
  `python main.py "approvals test \"pytest chalao\""` bataye kaunsa rule match hua.
- **Blocks:** 13.3 ka auto-allow behaviour (tab tak sirf notify/ask karega).
- **Status:** open (14.0: ask/deny-only file + `"default": "ask"` ready; allow rules aap ke haath mein)

### T8 — Approval Guard ka live test (behtar)
- **Kaam:** T12 + T7 ke baad, Copilot se ek safe command chalwao (jaise `pytest`), phir journal dekho.
- **Kyun zaroori:** asli prompt text aur UIA/OCR reading ka pehla live check.
- **Kaise:** VS Code mein Copilot Chat → "run pytest" → `python main.py "approvals journal dikhao"`.
- **Verify:** journal mein ek line ho: decision (`allow`/`ask`/`deny`), rule id, button, layer — koi secret value nahi.
- **Blocks:** 13.6 fix loop ka live use.
- **Status:** open

### T9 — `index_roots` review karo (behtar)
- **Kaam:** 14.0 mein agent ne `config.json` ke `index_roots` mein sirf aap ke **registered projects**
  (`memory/projects.json` ke 8 paths) daale aur `index_build` chala diya. Ab aap check karo ke koi folder
  chhoot gaya ya koi nahi chahiye.
- **Kyun zaroori:** index sirf in roots par banta hai — galat/zyada root se waqt aur privacy dono par asar.
- **Kaise:**
  1. `python main.py "index status"` → roots, files count, FTS5, size dekho.
  2. `config.json` → `"index_roots": [...]` — kam/zyada karna ho to edit karo (`secrets`, `.git`, `node_modules`,
     browser profile, `*.db` khud skip hote hain).
  3. Roots badle to `python main.py "index banao"` dobara chalao.
  4. `python main.py "index mein 'pytest' dhoondo"` → results (snippet redacted).
- **Verify:** `.env` / `id_rsa` / `settings.json` / browser profile wali files kabhi results mein na aayein;
  `--doctor` ke **Index (Phase 13.4)** section mein roots + db dikhein.
- **Blocks:** 13.4 ka live use; 13.5 bridge ka local context (agar aap chaho).
- **Status:** open (14.0: roots set + index build ho gaya — counts Step 14.0 report mein; aap sirf review karo)

### T10 — Clipboard bridge live test (behtar)
- **Kaam:** `python main.py "AI se poocho: <apna sawal>"` chalao → clipboard par redacted sawal copy hoga;
  apne chat (Copilot Chat / Claude / ChatGPT) mein paste karo; jawab copy karke `python main.py "jawab liya"`
  bolo; `python main.py "bridge ka haal"` se check karo.
- **Kyun zaroori:** 13.5 bridge ka pehla asli istemal — redaction + clipboard + reply-as-data.
- **Kaise:**
  1. `python main.py "AI se poocho: yeh error kya hai: KeyError 'x' line 5"` → "Clipboard mein copy ho gaya".
  2. Chat mein paste karo (Buddy website khud nahi kholta/script karta).
  3. Jawab copy karo → `python main.py "jawab liya"` → jawab DATA note ke saath dikhega.
  4. `python main.py "bridge ka haal"` → Today usage + Last reply.
- **Verify:** journal (`memory/bridge_journal.jsonl`) mein raw prompt nahi, sirf hash + summary; `bridge_status`
  mein mode clipboard ready.
- **Blocks:** 13.6 fix loop ka second opinion (optional); api mode agar kabhi on karna ho to env var
  `BUDDY_BRIDGE_KEY` (ya config `bridge.api_key_env`) khud set karo — Buddy key kabhi store nahi karta.
- **Status:** open (clipboard mode live demo ho chuka — copy + `jawab liya` + status; aap ka apna chat paste test baqi)

### T11 — Fix loop real Copilot adapter (throw-away repo par) (optional)
- **Kaam:** ek throw-away test repo banao (ya `E:/Tajir` jaisa chhota project), `config.json` mein
  `"fix_loop_enabled": true` + `"allowed_paths"` mein wo repo add karo, VS Code kholo (Copilot Chat panel
  saamne, `editor.accessibilitySupport` "on" — T6 ho chuka), phir `python main.py "<project> ke tests theek karo"`
  → confirm.
- **Kyun zaroori:** `CopilotAdapter` (focus → type prompt → Enter → screen read) sirf asli VS Code +
  Copilot Chat ke saath test hota hai; tests `FakeCopilot` se hote hain. Fix loop experimental hai.
- **Kaise:**
  1. Throw-away repo (asli kaam wala repo nahi): 1 failing test + chhoti si ghalat file.
  2. `config.json`: `"fix_loop_enabled": true`, `"allowed_paths"` mein repo path.
  3. VS Code mein repo + Copilot Chat kholo; `python main.py --probe` se layer `uia`/`ocr` confirm karo.
  4. `python main.py "<repo path> ke tests theek karo"` → confirm → `python main.py "fix loop ka haal"`.
  5. Kuch ghalat ho to `python main.py "fix loop rok do"` ya `python main.py "fix loop undo"`.
- **Verify:** `memory/fixloop_journal.jsonl` mein start/iter/done lines; `fix_loop_undo` ke baad repo
  pehle jaisa; `--doctor` ke **Fix loop (Phase 13.6)** section mein state + checkpoint.
- **Blocks:** kuch nahi (optional, experimental).
- **Status:** open (13.6 ready; default OFF — aap on karke try karo)

### T12 — VS Code kholo + Copilot Chat + `--probe --vscode-tree` (behtar)
- **Kaam:** VS Code kholo, Copilot Chat panel kholo (side panel mein dikh raha ho), phir chalao:
  `py -3.11 main.py --probe --vscode-tree`.
- **Kyun zaroori:** `editor.accessibilitySupport: "on"` (T6) ki live tasdeeq; is ke bagair 13.6 fix loop
  aur 14.4 companion diagnostics ka live test adhoora hai.
- **Kaise:**
  1. VS Code kholo → Copilot Chat panel visible karo (View > Open Chat / Ctrl+Alt+I).
  2. Terminal mein: `cd E:\MYBuddy` phir `py -3.11 main.py --probe --vscode-tree`.
  3. Output mein Copilot Chat panel ki lines dhoondo — "HAAN" (tree khula hai) aana chahiye.
- **Verify:** probe output mein `accessibilitySupport: on — tree khula hai` aur Copilot Chat ke controls
  tree mein nazar aayein.
- **Blocks:** T11 (fix loop live), T14 ka live diagnostics check.
- **Status:** open (14.0: T6 ho chuka; VS Code band tha jab probe chala — aap VS Code khol kar dobara chalao)

### T13 — Automation browser profile mein ek dafa manually login karo (behtar)
- **Kaam:** 14.3 ka dedicated browser profile (`memory/browser_profile/`, git-ignored) pehli dafa khali hota
  hai. Jis site par Buddy ko kaam karna ho (jaise apna dashboard/portal), us par ek dafa **khud** login karo.
- **Kyun zaroori:** Buddy aap ki taraf se login/credentials/OTP kabhi nahi bharega (password/OTP fields par
  typing hard-block hai). Login aap ka kaam hai — us ke baad hi Buddy us session mein kaam kar sakta hai.
- **Kaise:**
  1. `py -3.11 main.py --browser-open https://<site>` → visible browser window khulega (automation profile).
  2. Us window mein manually login karo (2FA bhi aap khud).
  3. Window band karo — session profile mein save rehta hai.
  4. `python main.py "browser mein https://<site> kholo"` → agar site `allowed_domains` mein nahi to Buddy
     pehli baar poochega; confirm karo.
- **Verify:** `python main.py "browser tabs dikhao"` ya `browser_open` ke baad page title login ke bajaye
  asli page dikhaye; `--doctor` ke **Browser (Phase 14.3)** section mein profile dir + channel dikhe.
- **Blocks:** 14.3 ka kisi login-wali site par live use (bina login ke Buddy "login wall" par ruk jayega).
- **Status:** open (14.3 ka browser + `--browser-open` + profile folder ready; manual login aap hi kar sakte ho)

### T14 — VS Code companion extension install + reload (behtar)
- **Kaam:** `vscode_companion/` folder wali chhoti read-only extension VS Code mein install karo aur window
  reload karo.
- **Kyun zaroori:** is ke bagair Buddy ko VS Code se sirf UIA/OCR se info milti hai; companion se active
  file, selection, diagnostics (errors/warnings) aur open editors seedha aur tez milte hain (14.4).
- **Kaise:**
  1. `py -3.11 main.py "vscode companion status"` chalao — agar "connected" hai to kaam ho chuka.
  2. Nahi to `vscode_companion/` folder ko `%USERPROFILE%\.vscode\extensions\buddy-companion-0.1.0` par
     copy karo (ya `vscode_companion/` ke andar `README.md` ke steps follow karo).
  3. VS Code mein `Ctrl+Shift+P` → `Developer: Reload Window`.
  4. Status bar mein "Buddy" dikhna chahiye; Buddy side port/token file khud padh leta hai.
- **Verify:** `python main.py "vscode status"` → "chal raha hai" + VS Code version; `vscode_active_file`
  current file ka naam bataye; `vscode_diagnostics` errors/warnings count dikhaye; `--doctor` ke
  **VS Code Companion (Phase 14.4)** section mein "live" dikhe.
- **Blocks:** 14.4 ka live diagnostics (aur 13.6 fix loop ka preferred diagnostics source + approval
  source hint).
- **Status:** open (14.4 extension `vscode_companion/` + bridge + `docs/VSCODE_COMPANION.md` ready;
  install + Reload Window sirf aap ke VS Code mein ho sakta hai)

### T15 — Ollama + chhota local model (optional)
- **Kaam:** agar aap chahte ho ke Buddy kabhi kabhi local LLM se bhi samjhe (hybrid brain), to Ollama install
  karo aur ek chhota model pull karo.
- **Kyun optional:** Buddy ka poora Phase 14 kaam **bina LLM, bina API key** chalta hai (RuleBrain + tools).
  Ollama band ho to doctor sirf `[!] ollama ... band hai; koi masla nahi` dikhata hai.
- **Kaise:**
  1. https://ollama.com se Ollama install karo (free, local).
  2. Terminal: `ollama pull qwen2.5-coder:1.5b` (ya koi chhota model jo aap ke PC par theek chale).
  3. `config.json` ke `llm.model` mein wahi naam daalo (host `http://127.0.0.1:11434` rehne do).
  4. `python main.py --doctor` → `[ok] ollama ...`.
- **Verify:** doctor mein ollama `[ok]`; `python main.py "tum kaun ho"` par LLM jawab de.
- **Blocks:** kuch nahi (sirf behtar samajh; bina iske bhi sab tools chalte hain).
- **Status:** open (optional)

### T16 — Live mic calibration (bol kar) (behtar)
- **Kaam:** 14.2 ka calibration mode chalao aur dikhaye gaye phrases bol kar apni mic ka ambient noise,
  input level, clipping aur wake-word aliases calibrate karao.
- **Kyun zaroori:** `--mic` ke numbers aap ke kamre/mic ke hisab se hote hain; calibration ke bagair wake
  word kabhi miss ya baar baar trigger ho sakta hai.
- **Kaise:**
  1. `py -3.11 main.py --mic --calibrate` chalao.
  2. Chup raho (ambient noise), phir normal awaaz mein "buddy" / "badi" / "body" bolo, phir zor se bolo (clipping).
  3. Aakhir mein `memory/mic_tuning.json` (proposal) banta hai — us mein suggested config lines hongi.
     Buddy khud config nahi badalta; aap lines copy karke `config.json` ke `voice` section mein daalo.
- **Verify:** `python main.py --doctor` ke **Voice (Phase 14.2)** section mein thresholds + wake aliases dikhein;
  `python main.py --mic` mein wake word pehchan mein aaye.
- **Blocks:** voice wake-word ka behtareen tuning (bina calibration bhi default thresholds se chalta hai).
- **Status:** open (14.2 calibration + tuning file ready; bol kar calibration aap hi kar sakte ho)

### T17 — `apps.json` proposals review karo + sensitive apps mark karo (behtar)
- **Kaam:** 14.1 mein agent ne registered projects se app profiles propose kiye honge. `python main.py "apps
  ki list"` chalao aur `memory/apps.json` (config `apps_file`) review karo; jo apps sensitive hain (banking,
  password manager, email, settings, terminal admin...) un par `"sensitive": true` mark karo, aur apni
  marzi se apps add/remove karo.
- **Kyun zaroori:** `sensitive: true` wali app par Buddy koi type/click/close nahi karega (open/focus bhi
  policy ke hisab se). Galat mark na ho to privacy risk; zaroori app mark na ho to Buddy ruk jayega.
- **Kaise:**
  1. `python main.py "apps ki list"` → har app ka id, aliases, sensitive flag dekho.
  2. `python main.py "app add karo <naam> <exe path>"` ya `app_profile_remove` se adjust karo.
  3. `memory/apps.json` seedha edit karke `"sensitive": true` set karo (file JSON hai).
  4. `python main.py --doctor` ke **Apps (Phase 14.1)** section mein count/sensitive check karo.
- **Verify:** `python main.py "notepad band karo"` jaisa command sensitive app par refuse ho; non-sensitive
  app (jaise Notepad) open/focus ho.
- **Blocks:** 14.1 ka live app control (bina profile ke Buddy poochta hai "kaunsi app?").
- **Status:** open (14.1: `memory/apps.json` mein 125 profiles save ho gaye — 19 sensitive auto-mark; aap review karo aur apni sensitive apps mark karo)

## Done

### T2 — Hotkey conflict — **DONE**
- **Kya hua:** 14.0 mein `--hotkey-check ctrl+alt+j` → free; `config.json` mein `"hotkey": "ctrl+alt+j"`
  aur `"kill_switch_hotkey": "ctrl+alt+shift+x"` (dono free) likh diye gaye. `config.json` ka backup
  `backups/` mein hai. Doctor mein hotkey `[ok]` aata hai.
- **Baqi (user):** panel chalu karke `Ctrl+Alt+J` dabao — panel wapas aana chahiye (live test aap ke desktop par).

### T3 — `auto_allow` / `legacy_allow` off confirm — **DONE**
- **Kya hua:** `config.json` defaults aur doctor dono confirm karte hain: `auto_allow (legacy) off`,
  `legacy_allow off`. Purana blind-Enter allower sirf `auto_allow` + `legacy_allow` dono true par chalta hai.

### T6 — `editor.accessibilitySupport: "on"` — **DONE**
- **Kya hua:** 2026-12-16 ko apply hua (sirf ek key, JSONC-safe, CRLF/indent preserve); byte-identical backup:
  `backups/20261216_165348_472300_settings.json`. Verify: `--probe` → `accessibilitySupport: on — tree khula hai`.
- **Baqi (user):** T12 (VS Code kholo + Copilot Chat + `--probe --vscode-tree`).
