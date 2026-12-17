# Buddy Companion (VS Code extension, Phase 14.4)

Chhota **read-only** local bridge jo Buddy (JARVIS) ko VS Code ki sirf padhi ja sakne wali
cheezein deta hai: active file path, selection text, open editors, diagnostics
(`vscode.languages.getDiagnostics`), workspace folders, terminal shell-integration output
(agar installed VS Code ka stable API support kare), aur installed/active agent extensions
(Copilot / Cline / Claude Code — approval source hint).

**Kabhi nahi karta:** file edit, terminal command, chat send, koi POST route. Server sirf
`127.0.0.1` par random port par sunta hai, har request par random token (`X-Buddy-Token`)
check karta hai, aur `Host` header `127.0.0.1:<port>` hona zaroori hai.

## Install (ek dafa — T14)

1. VS Code band karo.
2. Is folder ko copy karo:
   `%USERPROFILE%\.vscode\extensions\buddy-local.buddy-companion-0.1.0\`
   (folder ke andar `package.json`, `extension.js`, `README.md` hon).
3. VS Code kholo → Command Palette (`Ctrl+Shift+P`) → **Developer: Reload Window**.
4. Command Palette → **Buddy Companion: Status dikhao** — "Buddy Companion chal raha hai:
   127.0.0.1:<port>" dikhna chahiye.
5. Buddy check: `python main.py --doctor` → **VS Code Companion (Phase 14.4)** section.

Koi npm install / compile nahi — plain JavaScript hai.

## Endpoint files (settings.json mein kuch nahi jata)

- `%USERPROFILE%\.buddy\vscode_companion.port` — port number
- `%USERPROFILE%\.buddy\vscode_companion.token` — random token (hex)

Folder `BUDDY_COMPANION_DIR` env var se badla ja sakta hai; Buddy config
`vscode_companion.port_file` / `token_file` wahi path batate hain. Ye files repo ke bahar hain,
git mein kabhi nahi jati. VS Code band/extension disable hone par port file hat jati hai.

## Routes (sab GET, token zaroori)

| Route | Kya deta hai |
|---|---|
| `/health` | name, version, VS Code version, pid, terminal capture supported? |
| `/state` | sab kuch ek saath (active file, editors, folders, diagnostics counts, agents) |
| `/active_file` | active file path, language, dirty, cursor line/col, selection text (max 4000 chars) |
| `/editors` | open text editors (path, active, dirty, pinned, group) — max 50 |
| `/diagnostics` | `getDiagnostics()` se errors/warnings/info/hint — max 200 |
| `/workspace` | workspace folders (name, path) |
| `/terminal` | aakhri 5 finished shell commands ka output tail (max 4000 chars) — sirf tab jab stable API ho |
| `/agents` | installed/active agent extensions + single active source hint (`copilot`/`cline`/`claude-code`/khali) |

## Buddy side safety

Buddy (`core/vscode_bridge.py`) har path ko `deny_read` se check karta hai (`.env`, keys,
secrets wali files ka selection/diagnostics kabhi nahi aate) aur selection/diagnostics text
par `redact` lagata hai. Tools: `vscode_status`, `vscode_diagnostics`, `vscode_active_file`
(sab SAFE — kuch badalte nahi). Fix loop (13.6) in diagnostics ko prompt mein preferred
source ki tarah use karta hai, aur approval source detection VS Code window par companion se
single active agent ka hint leta hai.

## Terminal capture note

VS Code 1.151 mein shell integration API stable hai (`onDidEndTerminalShellExecution`,
`execution.read()`), isliye extension feature-detect karke aakhri 5 commands ka output tail
rakhta hai. Agar API na mile to `/health` mein `terminal_supported: false` aata hai aur
`/terminal` khali list deta hai — koi error nahi.
