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
- **Kaise:** `config.json` kholo → `"auto_allow": false`; ya `python main.py --doctor` mein **Eyes** section
  ka `auto_allow / legacy_allow` line dekho (13.3 ke baad).
- **Verify:** `--doctor` mein dono `off` dikhein (13.3 ke baad; abhi `auto_allow` doctor mein nahi aata).
- **Blocks:** 13.3 Approval Guard ka safe default.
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

### T6 — `editor.accessibilitySupport: "on"` apply karo (behtar)
- **Kaam:** `python main.py "vscode accessibility dikhao"` se dry-run diff dekho, phir khud settings.json mein
  `"editor.accessibilitySupport": "on"` daalo (ya diff follow karo), VS Code restart karo, aur
  `python main.py --probe --vscode-tree` chalao.
- **Kyun zaroori:** UIA tree (chat panel ke text + button naam) aksar tab tak nahi khulta jab tak accessibility
  support "on" na ho. Buddy isay khud nahi badalta.
- **Kaise:**
  1. `python main.py "vscode accessibility dikhao"` → diff dekho (file abhi badli nahi).
  2. VS Code mein `settings.json` kholo (`Ctrl+Shift+P` → "Preferences: Open User Settings (JSON)") aur line daalo:
     `"editor.accessibilitySupport": "on"` — ya VS Code ko `code --force-renderer-accessibility` se kholo.
  3. VS Code band karke dobara kholo, Copilot Chat panel kholo.
  4. `python main.py --probe --vscode-tree` — "chat panel ke naam tree mein dikh rahe hain: HAAN" aana chahiye.
- **Verify:** `--probe --vscode-tree` ka output HAAN dikhaye (ya jo naam mile wo agent ko batao).
- **Blocks:** 13.2 ka Copilot Chat wala live UIA demo (basic `screen_read` Chrome par chal gaya, magar
  chat panel ke text/button names tab tak nahi milte jab tak accessibility "on" na ho), 13.3 ka live test,
  13.6 fix loop ka real adapter.
- **Status:** open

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
- **Kaam:** 13.4 ke baad `config.json` mein `index_roots` review karo (default: registered projects + Documents),
  phir `python main.py "index banao"` chalao.
- **Kyun zaroori:** index sirf inhi folders ka banega; secrets/deny-listed files hamesha skip hain.
- **Kaise:** `python main.py "index banao"` → `python main.py "index ka haal"` → `python main.py "files mein dhoondo <lafz>"`.
- **Verify:** `index_status` mein files count > 0, RAM chhoti; `.env`/`id_rsa`/`settings.json` search mein kabhi na aayein.
- **Blocks:** 13.5 bridge ke index snippets (optional).
- **Status:** open

### T10 — Clipboard bridge ka pehla live test (optional)
- **Kaam:** 13.5 ke baad ek dafa `ask_ai` se clipboard mode chalao, browser mein paste karke jawab copy karo,
  phir "jawab liya" bolo.
- **Kyun zaroori:** clipboard + browser flow sirf aapke haath se test hota hai (Buddy third-party chat UI ko
  script nahi karta).
- **Kaise:** `python main.py "AI se poocho: yeh error kya hai <error>"` → jo copy hua wo browser mein paste karo →
  jawab copy karo → `python main.py "jawab liya"`.
- **Verify:** Buddy clipboard se jawab dikhaye; `bridge ka haal` mein mode `clipboard`.
- **Blocks:** kuch nahi (optional).
- **Status:** open

### T11 — Real Copilot adapter (experimental) ek throw-away repo par (optional)
- **Kaam:** 13.6 ke baad `fix_loop_enabled` ko `true` karne ka faisla karo — pehle ek throw-away repo par
  real adapter try karo.
- **Kyun zaroori:** real adapter experimental hai; apne asli project par tabhi chalao jab aap satisfied ho.
- **Kaise:** ek chhota temp git repo banao jisme failing test ho, `project_add`, phir config mein
  `"fix_loop_enabled": true` aur `python main.py "fix loop <project>"`.
- **Verify:** journal mein iterations; `fix loop undo` se checkpoint wapas.
- **Blocks:** kuch nahi (optional, experimental).
- **Status:** open

## Done
(abhi kuch nahi — jo item verify ho jaye use yahan bhej diya jayega)
