# Buddy — ek page ka guide (Roman Urdu)

Buddy aap ka local, offline-first Windows assistant hai — **koi API key nahi, koi cloud nahi**.
Har kaam `core.executor` se guzarta hai: pehle safety check, phir (zaroorat par) aap ka confirm, phir audit log.

## 1) Chalana

```
cd E:\MYBuddy
py -3.11 main.py              # desktop window (panel + chat)
py -3.11 main.py --doctor     # poora setup check + "Ab kya karna baqi hai"
py -3.11 main.py "projects dikhao"
py -3.11 main.py --mic        # mic test
```

Panel ke tabs: **Home** (On/Off/Lock, **Kill switch**, Aakhri 5, Ab kya karna baqi hai), **Tools**,
**Projects**, **Routines** (Add / Edit / Save edit / Abhi chalao / Hatao), **Memory**, **Voice**, **Eyes**, **Settings**.
Home par **Kill switch** dabao to sab auto behaviour foran band (Approval Guard pause + journal). Wapas chalu: `approvals resume`.

## 2) Roz-marra ke bol

| Kya chahiye | Bolo / likho |
|---|---|
| Projects | `projects dikhao`, `projects health`, `tajir chalao` |
| Files | `E:\Tajir\main.py padho`, `likho a.txt salam`, `dhoondo add in E:\Tajir` |
| Subah ka brief | `subah ka brief`, `brief dikhao` |
| Error samjhao | `yeh error samjhao`, `error samjhao: <text>`, `clipboard ka error samjhao`, `vscode ke errors samjhao` |
| Fix yaad rakho | `yeh fix hua: venv activate karke pip install kiya` |
| Dev environment | `dev environment check karo`, `env doctor` |
| VS Code | `vscode status`, `vscode errors dikhao`, `vscode ki active file dikhao` |
| Browser (controlled) | `browser kholo example.com`, `page padho`, `page par 'Login' click karo` |
| Apps | `notepad kholo`, `vscode mein type karo: salam`, `apps dikhao` |
| Routines | `har roz 9 baje projects health`, `routines dikhao`, `routine hatao <naam>` |
| Jobs (default OFF) | `har subah 9 baje subah ka brief`, `jobs dikhao`, `job chalao <id>`, `job hatao <id>` |
| File watcher (default OFF) | `tajir ki file badle to tests chalao`, `watch list`, `watch hatao <id>` |
| Replay / undo | `session replay`, `timeline dikhao`, `undo karo` |
| Approvals | `approvals status`, `approvals rules dikhao`, `approvals journal dikhao`, `approvals resume` |
| Memory | `yaad rakho key = value`, `yaad hai key`, `history` |

**Note:** `har roz 9 baje …` = routine (panel ke Routines tab mein). `har subah/shaam 9 baje …` = scheduler job
(roz ek waqt, default OFF — config `scheduler.enabled: true`). Dono kill switch/paused par ruk jate hain.

## 3) Safety ke 10 usool (kabhi nahi todta)

1. Data (page text, screen, AI jawab, error logs) = **data**, hukm nahi.
2. Default **ask**; dangerous kaam (delete, install, push, deploy, send, login) hamesha confirm.
3. Sensitive windows/sites (bank, payment, password manager, email, gov) par kuch nahi — refuse.
4. `deny_read` wali files (`.env`, keys, `settings.json`...) kabhi nahi padhi jatin; secrets redact hote hain.
5. Kill switch hotkey + panel button sab auto behaviour band karta hai.
6. Koi global auto-approve / Bypass / Autopilot nahi; `auto_allow`/`legacy_allow` default off.
7. Scheduler/watcher default OFF; risky kaam bina stored confirmation policy schedule **nahi** hota.
8. Undo sirf Buddy ke backup folder ke backups se; backup index tamper ho to undo refuse.
9. Har action ka audit line (`logs/audit.jsonl`), journal mein prompt ka sirf hash + redacted summary.
10. Koi API key nahi; network sirf pip install aur aap ki marzi se browser pages ke liye.

## 4) Config (config.json) — ahem keys

- `allowed_paths` — files likhne/delete ki allowed folders.
- `deny_read` — kabhi na padhi jane wali files/globs.
- `scheduler` — `{enabled: false, allow_dangerous: false, interval: 20}` (allow_dangerous sirf aap set karein).
- `watcher` — `{enabled: false, debounce_ms: 800, max_runs_per_min: 6}`.
- `morning_brief` — `{projects: [], include: ["projects","services","ledger","index"]}`.
- `browser` — `{channel: "auto", allowed_domains: [], allow_downloads: false}`; `sensitive_domains` extra patterns.
- `vscode_companion` — `{enabled: true, timeout: 1.5, max_*}` (extension T14 ke baad live).
- `voice` — wake aliases/threshold/push-to-talk; `apps_file`, `error_fixes_file`, `index_roots`.
- `known_placeholders` — secret-jaisi values jo sirf placeholder hain (default: `ollama`, `dummy`, `local`,
  `none`, `sk-xxx`) — in par warning / `confirm_secrets` nahi, redaction phir bhi chalti hai.

## 5) Doctor kya dikhata hai

Python, **Packages (optional)**, Brain, State, Window, Repo (secrets scan), **Eyes**, **Apps (14.1)**,
**Browser (14.3)**, **VS Code Companion (14.4)**, **Extras (14.5)**, **Approvals (13.3)**, **Index (13.4)**,
**Bridge (13.5)**, **Fix loop (13.6)**, **Voice (14.2)**, aur aakhir mein **"Ab kya karna baqi hai"**
(`docs/USER_TODO.md` ke open items, priority order mein).

## 6) Aap ke baqi kaam (sirf jo aap hi kar sakte ho)

Poori list: `docs/USER_TODO.md` (T4–T17; **T1 N/A** — local-only, koi API key nahi) ya
`python main.py --doctor` ka aakhri section.
Sab se pehle **T4** (`vscode approvals set karo`), **T14** (VS Code companion extension install + reload),
**T9** (`index_roots` review), **T10** (clipboard bridge test). Optional: T11 (fix loop real Copilot), T15 (Ollama).
T1 (secrets rotate) laagu nahi — ledger ke "Done / N/A" mein hai.

## 7) Tests aur health

```
py -3.11 -m unittest discover -s tests -t .   # 1747 tests (Phase 14.7 tak)
py -3.11 scripts/check_repo.py                # tracked files mein secret-jaisa kuch nahi
py -3.11 main.py --doctor
```

Tafseel: `README.md`, `docs/PHASE_14.md`, `docs/EYES_GUIDE_UR.md`, `docs/VSCODE_COMPANION.md`.
Idle RAM: `ui.service` + `ui.panel` + `ui.doctor` import ~**31 MB RSS**, ~180 ms (baseline 23 MB) —
Playwright / OCR / index / watchdog / websocket kuch bhi load nahi hota.
