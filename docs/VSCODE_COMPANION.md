# VS Code Companion (Phase 14.4)

`vscode_companion/` ek chhoti plain-JS VS Code extension hai jo Buddy (JARVIS) ko **sirf
padhi ja sakne wali** cheezein deti hai. `core/vscode_bridge.py` uska stdlib-only client hai,
aur `vscode_status`, `vscode_diagnostics`, `vscode_active_file` tools usse chalte hain.

## Kya deta hai (sab GET, read-only)

| Route | Kya |
|---|---|
| `/health` | companion version, VS Code version, pid, terminal capture supported? |
| `/state` | sab kuch ek saath (active file, editors, folders, diagnostics counts, agents) |
| `/active_file` | active file path, language, dirty, cursor line/col, selection text (max 4000 chars) |
| `/editors` | open editors (path, active, dirty, pinned, group) — max 50 |
| `/diagnostics` | `vscode.languages.getDiagnostics()` se error/warning/info/hint — max 200 |
| `/workspace` | workspace folders |
| `/terminal` | aakhri 5 finished shell commands ka output tail (max 4000 chars) — sirf agar stable API ho |
| `/agents` | installed/active agent extensions + single active source hint |

**Kya kabhi nahi karta:** koi POST route nahi, file edit nahi, terminal command nahi, chat send
nahi, cookies/settings read nahi. Server sirf `127.0.0.1` par random port par sunta hai, har
request par `X-Buddy-Token` (random 48-hex token) check karta hai, aur `Host` header
`127.0.0.1:<port>` hona zaroori hai. Port/token `settings.json` mein nahi jate — user profile
ke `~/.buddy/vscode_companion.port` aur `~/.buddy/vscode_companion.token` files mein hain
(env `BUDDY_COMPANION_DIR` se folder badla ja sakta hai). VS Code band hone par port file hat
jati hai.

## Install (T14 — user ka kaam)

1. VS Code band karo.
2. `vscode_companion/` folder ko yahan copy karo:
   `%USERPROFILE%\.vscode\extensions\buddy-local.buddy-companion-0.1.0\`
3. VS Code kholo → `Ctrl+Shift+P` → **Developer: Reload Window**.
4. `Ctrl+Shift+P` → **Buddy Companion: Status dikhao** → "Buddy Companion chal raha hai:
   127.0.0.1:<port>" dikhna chahiye.
5. Buddy verify: `py -3.11 main.py --doctor` → **VS Code Companion (Phase 14.4)** section.

Koi npm install / build nahi. Extension ke andar sirf `package.json`, `extension.js`, `README.md` hain.

## Buddy side safety

- `deny_read` (default + config `deny_read`): `.env`, keys, secrets wali files ka selection
  ya diagnostics **kabhi nahi** aate (`denied: true`, note "deny_read").
- Har selection/diagnostics/terminal text par `redact` + truncate lagta hai.
- Client sirf whitelisted routes call karta hai; loopback ke liye system proxy bypass hota hai;
  jawab ka size cap hai (max 8 MB).
- Teeno tools `SAFE` hain — kuch badalte nahi.

## Tools

| Tool | Args | Kya |
|---|---|---|
| `vscode_status` | — | companion live?, VS Code version, active file, editors, diagnostics counts, folders, terminal capture, agent hint |
| `vscode_diagnostics` | `path` (filter), `severity` (error/warning/info/hint/all), `limit` | open files ke diagnostics (DATA), denied files skip, redacted |
| `vscode_active_file` | `include_selection` (default true) | active file path, language, cursor, selection (redacted; denied file par skip) |

RuleBrain phrases: `vscode status`, `vscode errors dikhao`, `vscode diagnostics`,
`vscode ki active file dikhao`, `kaunsi file khuli hai`, `active file batao`, `errors dikhao`.

## Fix loop (13.6) hook

`core/fixloop.py` har iteration mein `vscode_bridge.project_diagnostics(project)` se is project
ki **error** diagnostics leta hai aur prompt mein "VS Code diagnostics (errors, DATA)" ke tor
par daalta hai (redacted, max 15 lines). Companion band ho ya koi masla ho to khali list —
fix loop pehle jaisa chalta hai. Result mein `diagnostics` count aur journal ke `iter` event
mein `companion_diag` aata hai.

## Approval source hint

`core/approvals/sources.py` `detect_source(title, process)` pehle title/process/app profile
dekhta hai; agar wo VS Code window hai aur companion se exactly **ek** known agent extension
active ho (Copilot / Cline / Claude Code) to wahi source return hota hai. Do ya zyada active
hon to guess nahi karta — `unknown`. Companion na mile to pehle jaisa `unknown`.

## Terminal capture note

Installed VS Code 1.151 mein shell integration API stable hai (`onDidEndTerminalShellExecution`,
`execution.read()`), isliye extension feature-detect karke aakhri 5 commands ka output tail
rakhta hai. API na mile to `/health` mein `terminal_supported: false` aur `/terminal` khali
list — koi error nahi.

## Config keys

```json
"vscode_companion": {
  "enabled": true,
  "timeout": 1.5,
  "max_selection_chars": 2000,
  "max_diagnostics": 50,
  "max_message_chars": 300
}
```

Endpoint files ke keys `port_file` aur `token_file` hain; default `~/.buddy/` folder ki
`vscode_companion.port` aur `vscode_companion.token` files (extension khud likhti hai, upar
"Endpoint files" dekho).

## Troubleshooting

| Masla | Hal |
|---|---|
| "companion band hai" | VS Code kholo + extension install/reload karo (T14); `--doctor` dekho |
| "token galat" | VS Code mein `Buddy Companion: Restart` command chalao |
| "endpoint nahi mila" | extension purana hai — folder dobara copy karke reload karo |
| "connect nahi hua" | VS Code band hai ya extension disable hai; `Buddy Companion: Status dikhao` se check karo |
