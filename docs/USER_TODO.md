# USER TODO — sirf wo kaam jo aap hi kar sakte ho (Phase 13 "Eyes")

Yeh ledger har step ke saath update hota hai. Har item mein: **kaam**, **kyun**, **kaise** (copy-paste),
**kaise pata chalega ke ho gaya**, **kya block karta hai**, **priority**.

Priority: `zaroori` > `behtar` > `optional`. Jo ho jaye use "Done" mein bhej diya jata hai.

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

### T2 — Hotkey conflict (zaroori)
- **Kaam:** `Ctrl+Alt+B` kisi aur app ne pakra hua hai — naya hotkey chuno aur `config.json` mein daalo.
- **Kyun zaroori:** panel wapas laane wala hotkey aur kill-switch hotkey ka live test isi par depend karta hai.
- **Kaise:** `python main.py --hotkey-check ctrl+alt+j` (ya koi bhi free combo) → `[ok] ... free hai` aaye to
  `config.json` mein `"hotkey": "ctrl+alt+j"` daalo (ya panel ke **Settings** tab se save karo), ya jo app
  `Ctrl+Alt+B` pakre hue hai usay band karo.
- **Verify:** `python main.py --doctor` mein hotkey `[ok]`; `py -3.11 -m unittest tests.test_hotkey` mein
  2 skipped (hotkey-live) tests ab chalein.
- **Blocks:** panel hotkey, kill-switch hotkey ka live test (13.3).
- **Status:** open

### T3 — `auto_allow` false hai ya nahi (zaroori)
- **Kaam:** `config.json` mein `"auto_allow": false` confirm karo (legacy title-match + blind Enter wala allower
  tab tak band rahe jab tak 13.3 Approval Guard na aa jaye).
- **Kyun zaroori:** `auto_allow: true` ka matlab hai bina prompt padhe Enter — Phase 13 ke security model ke khilaf.
- **Kaise:** `config.json` kholo → `"auto_allow": false`; `python main.py --doctor` ke **Approvals (Phase 13.3)**
  section mein `auto_allow (legacy)` aur `legacy_allow` dono `off` dikhne chahiye.
- **Verify:** `--doctor` mein dono `off` (abhi off hain — config default false, doctor check kar leta hai).
- **Blocks:** 13.3 Approval Guard ka safe default.
- **Status:** done (13.3 ke doctor check se confirm: dono off)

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

### T6 — `editor.accessibilitySupport: "on"` apply karo (behtar) — **DONE**
- **Kaam:** `editor.accessibilitySupport` ko `"on"` karna (UIA tree ke liye).
- **Kyun zaroori:** UIA tree (chat panel ke text + button naam) aksar tab tak nahi khulta jab tak accessibility
  support "on" na ho.
- **Kya hua:** user ke kehne par Buddy ne 2026-12-16 ko apply kiya — sirf ek key badli (JSONC-safe,
  CRLF/indent preserve), byte-identical backup: `backups/20261216_165348_472300_settings.json`.
  Verify: `python main.py --probe` → `accessibilitySupport: on — tree khula hai`.
- **Baqi (user):** VS Code kholo → Copilot Chat panel kholo → `python main.py --probe --vscode-tree`
  chalao; output mein "chat panel ke naam tree mein dikh rahe hain: HAAN" aaye to confirm.
- **Status:** done (apply ho gaya; live tree check VS Code khulne par)

### T7 — Approval rules review + `approval_rules.json` banao (behtar)
- **Kaam:** 13.3 ke baad `memory/approval_rules.example.json` ko padho, apne hisab se `memory/approval_rules.json`
  banao (allow rules sirf un commands ke liye jin par aap bharosa karte ho), phir `approvals_resume` bolo.
- **Kyun zaroori:** default "ask" hai aur example rules activate nahi hote — jab tak aap rules nahi banate,
  koi auto-approval nahi hogi (yehi safe default hai).
- **Kaise:** `python main.py "approval rules dikhao"` se example dekho; file copy karke edit karo:
  `copy memory\approval_rules.example.json memory\approval_rules.json`; phir `python main.py "approvals resume"`.
- **Verify:** `python main.py "approvals test \"pytest chalao\""` (prompt text) batae kaunsa rule match hua;
  `approvals status` mein `rules loaded: N`.
- **Blocks:** 13.3 ka auto-allow behaviour (tab tak sirf notify/ask karega).
- **Status:** open

### T8 — Approval Guard ka live test (behtar)
- **Kaam:** 13.3 ke baad, T6 + T7 ke baad, Copilot se ek safe command chalwao (jaise `pytest`), phir journal dekho.
- **Kyun zaroori:** asli prompt text aur UIA/OCR reading ka pehla live check.
- **Kaise:** VS Code mein Copilot Chat → "run pytest" → `python main.py "approvals journal dikhao"`.
- **Verify:** journal mein ek line ho: decision (`allow`/`ask`/`deny`), rule id, button, layer — koi secret value nahi.
- **Blocks:** 13.6 fix loop ka live use.
- **Status:** open

### T9 — `index_roots` review + `index_build` (behtar)
- **Kaam:** `config.json` mein `"index_roots": ["E:/projects", ...]` daalo (sirf wo folders jo index karne hain),
  phir `python main.py "index banao"` aur `python main.py "index mein '<word>' dhoondo"` chalao.
- **Kyun zaroori:** default `index_roots` khali hai — jab tak aap roots na do, index khali rehta hai.
- **Kaise:**
  1. `config.json` → `"index_roots": ["E:/projects"]` (apne folders; secrets/browser/.git khud skip hote hain).
  2. `python main.py "index banao"` → "N indexed, ..." aana chahiye.
  3. `python main.py "index mein 'pytest' dhoondo"` → results (snippet redacted).
  4. `python main.py "index status"` → roots, files count, FTS5.
- **Verify:** `.env` / `id_rsa` / `settings.json` / browser profile wali files kabhi results mein na aayein;
  `--doctor` ke **Index (Phase 13.4)** section mein roots + db dikhein.
- **Blocks:** 13.4 ka live use; 13.5 bridge ka local context (agar aap chaho).
- **Status:** open (13.4 ready hai; roots aap ko set karne hain)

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
- **Status:** clipboard mode live demo ho chuka (copy + `jawab liya` + status); aap ka apna chat paste test open hai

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
- **Blocks:** kuch nahi (optional, experimental) — 13.7 final report ke baad bhi kar sakte ho.
- **Status:** open (13.6 ready; default OFF — aap on karke try karo)


## Done
(abhi kuch nahi — jo item verify ho jaye use yahan bhej diya jayega)
