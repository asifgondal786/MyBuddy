"""Error explainer (Phase 14.5): error text -> pattern-based explanation + file/line + seekhi fixes.

Offline hai (koi API nahi). Error text clipboard / logs / fix loop journal / VS Code diagnostics
se aa sakta hai. "Yeh fix hua" par fix save hota hai (memory/error_fixes.json) aur agli baar
wahi error aane par woh fix bhi dikhta hai. Optional: clipboard bridge ko hand-off (ask_ai=true).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from core.config import ROOT, cfg
from core.redact import redact

MAX_TEXT = 8000
MAX_HEAD = 200
MAX_FIX = 600
MAX_FIXES = 300

# (name, regex, explanation, hint) — tarteeb ahem: specific pehle, generic baad mein.
PATTERNS: list[tuple[str, re.Pattern, str, str]] = [
    ("python_module", re.compile(r"ModuleNotFoundError: No module named ['\"](?P<mod>[^'\"]+)['\"]"),
     "Python module '{mod}' nahi mila.", "pip install karo (sahi venv mein) ya PYTHONPATH/import path check karo."),
    ("python_import", re.compile(r"ImportError: cannot import name ['\"](?P<name>[^'\"]+)['\"]"),
     "Import galat hai: '{name}' nahi mil raha.", "spelling, __init__.py exports aur circular import check karo."),
    ("python_indent", re.compile(r"(?:IndentationError|TabError): (?P<msg>[^\n]+)"),
     "Indentation / Tab mix ka masla.", "sirf 4 spaces use karo, tabs nahi; block ka level check karo."),
    ("python_syntax", re.compile(r"SyntaxError: (?P<msg>[^\n]+)"),
     "Python syntax galat hai.", "bracket/quote/colon check karo; error wali line se ek line upar bhi dekho."),
    ("python_name", re.compile(r"NameError: name ['\"](?P<name>[^'\"]+)['\"] is not defined"),
     "Naam '{name}' kahin define nahi hua.", "spelling, import, ya variable scope check karo."),
    ("python_attr", re.compile(r"AttributeError: (?P<obj>[^\n]{0,60}?) has no attribute ['\"](?P<attr>[^'\"]+)['\"]"),
     "Object par '{attr}' attribute nahi hai.", "None aa raha ho sakta hai; class/version ka API check karo."),
    ("python_none", re.compile(r"TypeError: ['\"]NoneType['\"] object (?:is not subscriptable|is not iterable|"
                               r"has no attribute)"),
     "Kahin None par operation ho raha hai.", "jo value None aa rahi hai us se pehle guard lagao ya default do."),
    ("js_undef", re.compile(r"TypeError: Cannot read propert(?:y|ies) of (?:undefined|null)"
                            r"(?: \(reading ['\"](?P<prop>[^'\"]+)['\"]\))?"),
     "JS object undefined/null hai aur uski property padhi ja rahi hai.", "optional chaining (?.) ya guard lagao."),
    ("python_type_args", re.compile(r"TypeError: (?P<fn>\w+)\(\) (?:missing \d+ required (?:positional )?argument|"
                                    r"takes \d+ positional argument)"),
     "Function '{fn}' ko arguments ki kami ya ziyada hai.", "call aur function signature match karo."),
    ("python_type", re.compile(r"TypeError: (?P<msg>[^\n]{1,140})"),
     "Type galat hai (TypeError): {msg}", "values ka type aur function signature check karo."),
    ("python_key", re.compile(r"KeyError: (?P<key>[^\n]{1,60})"),
     "Dict mein key {key} nahi mili.", ".get() se default do ya key ka naam check karo."),
    ("python_index", re.compile(r"IndexError: (?:list|tuple|string) index out of range"),
     "Index list ki hadd se bahar hai.", "len() check karo; loop range / off-by-one dekho."),
    ("python_value_int", re.compile(r"ValueError: invalid literal for int\(\) with base \d+: (?P<val>[^\n]{1,40})"),
     "int() ko aisi value mili jo number nahi: {val}.", "khali string / None / strip check karo."),
    ("python_value", re.compile(r"ValueError: (?P<msg>[^\n]{1,140})"),
     "Value galat hai (ValueError): {msg}", "input validate karo."),
    ("python_zero", re.compile(r"ZeroDivisionError"), "Zero se divide ho raha hai.", "denominator 0 ho sakta hai? pehle check karo."),
    ("python_recursion", re.compile(r"RecursionError"), "Recursion bohat gehri ho gayi (infinite loop jaisa).", "base case add karo."),
    ("python_file", re.compile(r"FileNotFoundError: \[Errno 2\] No such file or directory: ['\"](?P<path>[^'\"]+)['\"]"),
     "File nahi mili: {path}.", "path relative/absolute aur cwd check karo."),
    ("python_perm", re.compile(r"PermissionError"), "File/folder ki permission nahi hai.", "file khuli hai ya read-only? admin zaroori?"),
    ("python_unicode", re.compile(r"UnicodeDecodeError"), "File ka encoding theek nahi.", "open(..., encoding='utf-8', errors='replace') try karo."),
    ("python_timeout", re.compile(r"(?:TimeoutError|subprocess\.TimeoutExpired|\btimed out\b)", re.I),
     "Koi kaam waqt par khatam nahi hua.", "server/network ka intezar ya loop check karo; timeout barhao."),
    ("conn_refused", re.compile(r"(?:ConnectionRefusedError|ECONNREFUSED|WinError 10061|Connection refused)", re.I),
     "Connection refuse hua — server band hai ya port galat.", "server chalu karo, host/port check karo."),
    ("port_busy", re.compile(r"(?:Address already in use|EADDRINUSE|WinError 10048)", re.I),
     "Port pehle se busy hai.", "doosra port do ya purana process band karo (`process_status`)."),
    ("js_ref", re.compile(r"ReferenceError: (?P<name>\w+) is not defined"),
     "JS mein '{name}' define nahi hua.", "import/declare check karo."),
    ("ts_error", re.compile(r"error TS(?P<code>\d+): (?P<msg>[^\n]{1,140})"),
     "TypeScript error TS{code}: {msg}", "type annotation / interface check karo."),
    ("node_module", re.compile(r"(?:ERR_MODULE_NOT_FOUND|Cannot find module ['\"](?P<mod>[^'\"]+)['\"])"),
     "Node module '{mod}' nahi mila.", "npm install karo ya import path check karo."),
    ("npm_err", re.compile(r"npm ERR! (?P<msg>[^\n]{1,140})"), "npm error: {msg}", "npm ka poora error dekho; cache/version check karo."),
    ("dart_overflow", re.compile(r"RenderFlex overflowed by (?P<px>[\d.]+) pixels"),
     "Flutter layout overflow ({px}px).", "Row/Column ko Expanded/ListView mein daalo ya size kam karo."),
    ("flutter_exc", re.compile(r"EXCEPTION CAUGHT BY (?P<where>[^\n]{1,80})"),
     "Flutter exception ({where}).", "widget tree aur null values check karo."),
    ("java_null", re.compile(r"NullPointerException"), "Java mein null par call hua.", "null check / Optional use karo."),
    ("rust_compile", re.compile(r"error(?:\[E\d+\])?: (?P<msg>[^\n]{1,140})"),
     "Compile error: {msg}", "pehla error theek karo — baqi aksar khud chale jate hain."),
    ("git_not_repo", re.compile(r"fatal: not a git repository", re.I), "Ye folder git repo nahi hai.",
     "sahi folder mein git chalao ya `git init`."),
    ("git_conflict", re.compile(r"CONFLICT \((?:content|add/add|modify/delete)\): (?P<file>[^\n]+)"),
     "Git merge conflict: {file}.", "conflict markers hatakar add + commit karo."),
    ("git_fatal", re.compile(r"fatal: (?P<msg>[^\n]{1,140})"), "Git error: {msg}", "branch/remote/path check karo."),
    ("http_401", re.compile(r"(?:HTTP|status(?: code)?)[ :=]+40[13]\b|\b40[13] Unauthorized\b|\b403 Forbidden\b", re.I),
     "401/403 — login/token ya permission ka masla.", "token/API key/cookie aur permission scope check karo."),
    ("http_404", re.compile(r"(?:HTTP|status(?: code)?)[ :=]+404\b|\b404 Not Found\b", re.I),
     "404 — URL/route nahi mila.", "URL path aur method ki spelling check karo."),
    ("http_500", re.compile(r"(?:HTTP|status(?: code)?)[ :=]+50[023]\b|\b500 Internal Server Error\b", re.I),
     "Server error (5xx) — backend crash hua.", "server logs dekho; traceback wahan milega."),
    ("cors", re.compile(r"(?:CORS|Access-Control-Allow-Origin|blocked by CORS policy)", re.I),
     "CORS block hua.", "backend mein allowed origin add karo ya proxy use karo."),
    ("ssl", re.compile(r"(?:certificate verify failed|SSLError|CERTIFICATE_VERIFY_FAILED)", re.I),
     "SSL certificate verify fail hua.", "cert/proxy/system time check karo."),
    ("test_failed", re.compile(r"^FAIL(?:ED)?[ :]+(?P<name>[\w.:/\-\[\]]+)", re.M),
     "Test fail hua: {name}.", "test ka assertion message padho; aakhri change dekho."),
    ("pytest_summary", re.compile(r"=+ (?P<n>\d+) failed.*? in [\d.]+s =+"),
     "{n} test fail hue.", "pehla failure theek karo — baqi aksar usi ki wajah se hote hain."),
    ("assertion", re.compile(r"AssertionError(?:: (?P<msg>[^\n]{0,100}))?"),
     "Assertion fail hui — expected aur actual match nahi.", "expected/actual values dekho; code ya test galat ho sakta hai."),
    ("traceback", re.compile(r"Traceback \(most recent call last\)"),
     "Python traceback hai — asli error sab se aakhri line hai.", "traceback ki aakhri line aur file:line dekho."),
    ("generic_error", re.compile(r"(?:Error|Exception|error): (?P<msg>[^\n]{1,140})"),
     "Error: {msg}", "poora message aur uske pehle wali line dekho."),
]
_PY_FRAME = re.compile(r'File "(?P<file>[^"]+)", line (?P<line>\d+)')
_GEN_LOC = re.compile(r"(?P<file>[\w./\\-]+\.(?:py|js|jsx|ts|tsx|dart|java|kt|go|rs|c|cpp|h|cs|rb|php|vue|svelte))"
                      r":(?P<line>\d+)(?::(?P<col>\d+))?")
_DART_LOC = re.compile(r"(?P<file>[\w./\\-]+\.dart)\((?P<line>\d+),(?P<col>\d+)\)")


def fixes_path() -> Path:
    raw = str(cfg.get("error_fixes_file") or "memory/error_fixes.json")
    p = Path(raw).expanduser()
    return p if p.is_absolute() else ROOT / p


def last_error_path() -> Path:
    """Aakhri samjhaya hua error (fix yaad karte waqt error_text khali ho to yahi use hota hai)."""
    return fixes_path().parent / "last_error.txt"


def save_last_error(text: str) -> None:
    try:
        p = last_error_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(redact(str(text or ""))[:4000], encoding="utf-8")
    except OSError:
        pass


def load_last_error() -> str:
    try:
        return last_error_path().read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def extract_location(text: str) -> dict[str, Any]:
    """Sab se aakhri Python frame, warna file:line pattern."""
    frames = list(_PY_FRAME.finditer(text or ""))
    if frames:
        m = frames[-1]
        return {"file": m.group("file"), "line": int(m.group("line")), "col": 0}
    m = _GEN_LOC.search(text or "") or _DART_LOC.search(text or "")
    if m:
        d = m.groupdict()
        return {"file": d.get("file", ""), "line": int(d.get("line") or 0), "col": int(d.get("col") or 0)}
    return {"file": "", "line": 0, "col": 0}


def _head(text: str) -> str:
    for line in (text or "").splitlines():
        s = line.strip()
        if s:
            return s[:MAX_HEAD]
    return ""


def _classify_one(text: str) -> dict[str, Any]:
    for name, rx, explanation, hint in PATTERNS:
        m = rx.search(text or "")
        if not m:
            continue
        details = {k: (v[:80] if isinstance(v, str) else v) for k, v in m.groupdict().items() if v is not None}
        try:
            expl = explanation.format(**details)
        except (KeyError, IndexError):
            expl = explanation
        return {"pattern": name, "explanation": redact(expl), "hint": hint, "details": details}
    return {"pattern": "unknown", "explanation": "Koi jana-pehchana error pattern nahi mila.",
            "hint": "Poora error paste karo ya 'vscode errors' / clipboard se lo.", "details": {}}


def classify(text: str) -> dict[str, Any]:
    """Pehla matching pattern -> {pattern, explanation, hint, details}."""
    res = _classify_one(text)
    if res["pattern"] == "traceback":
        last = ""
        for ln in (text or "").splitlines():
            if ln.strip():
                last = ln.strip()
        if last and last != _head(text).strip():
            inner = _classify_one(last)
            if inner["pattern"] == "generic_error":
                inner["explanation"] = "Traceback ki aakhri line: " + inner["explanation"]
                return inner
    return res


def fix_key(text: str, pattern: str = "") -> str:
    """Wahi error pehchaanne ki key: pattern + head (numbers/hex hata kar)."""
    p = pattern or classify(text)["pattern"]
    norm = re.sub(r"\b[0-9a-f]{6,}\b", "#", _head(text).lower())
    norm = re.sub(r"\d+", "N", norm)
    return hashlib.sha1(f"{p}|{norm}".encode("utf-8", errors="replace")).hexdigest()[:12]


def load_fixes() -> list[dict[str, Any]]:
    try:
        data = json.loads(fixes_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = data.get("fixes") if isinstance(data, dict) else None
    return [f for f in (items or []) if isinstance(f, dict) and f.get("key")]


def _save_fixes(items: list[dict[str, Any]]) -> None:
    p = fixes_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"version": 1, "fixes": items[:MAX_FIXES]}, indent=2, ensure_ascii=False),
                 encoding="utf-8")


def record_fix(text: str, fix: str, source: str = "user") -> dict[str, Any]:
    """'Yeh fix hua' — fix yaad rakho (redacted). Wahi error dobara aaye to yeh dikhega."""
    t = str(text or "").strip() or load_last_error()
    f = redact(str(fix or "").strip())[:MAX_FIX]
    if not t:
        return {"ok": False, "error": "Kis error ka fix hai? Error text bhi do (ya pehle explain_error chalao)."}
    if not f:
        return {"ok": False, "error": "Fix kya tha wo likho — jaise: 'yeh fix hua: venv activate karke pip install kiya'."}
    cls = classify(redact(t))
    key = fix_key(t, cls["pattern"])
    items = load_fixes()
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    for it in items:
        if it.get("key") == key:
            it["fix"] = f
            it["updated"] = now
            it["hits"] = int(it.get("hits") or 0) + 1
            it["source"] = source
            _save_fixes(items)
            return {"ok": True, "key": key, "updated": True, "pattern": cls["pattern"], "total": len(items)}
    items.insert(0, {"key": key, "pattern": cls["pattern"], "error_head": redact(_head(t)), "fix": f,
                     "source": source, "created": now, "updated": now, "hits": 1})
    _save_fixes(items)
    return {"ok": True, "key": key, "updated": False, "pattern": cls["pattern"], "total": len(items)}


def _similar(text: str, key: str, pattern: str, use_index: bool) -> dict[str, list]:
    learned = [f for f in load_fixes() if f.get("key") == key or f.get("pattern") == pattern][:3]
    hist: list[dict[str, Any]] = []
    try:
        from core.memory import safe_memory

        mem = safe_memory()
        if mem:
            q = re.sub(r"[^\w\s]", " ", _head(text))[:60].strip()
            if q:
                for r in mem.search_history(q, limit=6):
                    if r.get("source") == "action":
                        hist.append({"tool": r.get("tool", ""), "ok": bool(r.get("ok")),
                                     "output": redact(str(r.get("output") or ""))[:120]})
    except Exception:
        pass
    idx: list[dict[str, Any]] = []
    if use_index:
        try:
            from core import index

            if index.db_path().is_file():
                words = [w for w in re.findall(r"[A-Za-z_]{4,}", _head(text)) if w.lower() not in
                         ("error", "exception", "traceback", "most", "recent", "call", "line", "file")][:5]
                if words:
                    for hit in index.search(" ".join(words), limit=3):
                        idx.append({"path": hit.get("path", ""), "snippet": redact(str(hit.get("snippet") or ""))[:160]})
        except Exception:
            idx = []
    return {"learned": learned, "history": hist[:3], "index": idx}


def explain_error(text: str, source: str = "text", use_index: bool = True) -> dict[str, Any]:
    raw = redact(str(text or "").strip())[:MAX_TEXT]
    if not raw:
        return {"ok": False, "error": "Error text khali hai — clipboard/log/diagnostics se do ya text paste karo."}
    cls = classify(raw)
    loc = extract_location(raw)
    key = fix_key(raw, cls["pattern"])
    save_last_error(raw)
    sim = _similar(raw, key, cls["pattern"], use_index)
    return {"ok": True, "source": source, "error_head": redact(_head(raw)), "pattern": cls["pattern"],
            "explanation": cls["explanation"], "hint": cls["hint"], "details": cls["details"],
            "location": loc, "fix_key": key, **sim}


# ---------------------------------------------------------------- sources
def _from_clipboard() -> tuple[str, str]:
    try:
        from core import bridge

        text, err = bridge.paste_from_clipboard()
        if err:
            return "", err
        if not str(text or "").strip():
            return "", "clipboard khali hai"
        return str(text), ""
    except Exception as e:
        return "", f"clipboard padha nahi gaya: {type(e).__name__}"


def _from_diagnostics() -> tuple[str, str]:
    try:
        from core import vscode_bridge

        res = vscode_bridge.CompanionClient().diagnostics(severity="error", limit=20)
        if not res.get("ok"):
            return "", str(res.get("error") or "diagnostics nahi mile")
        items = res.get("items") or []
        if not items:
            return "", "VS Code mein koi error diagnostic nahi"
        lines = [f"{d['path']}:{d['line']}:{d['col']} {d['message']}" for d in items]
        return "\n".join(lines), ""
    except Exception as e:
        return "", f"diagnostics fail: {type(e).__name__}"


def _from_fixloop() -> tuple[str, str]:
    try:
        from core import fixloop

        for ev in reversed(fixloop.journal_tail(20)):
            out = str(ev.get("output") or "").strip()
            if out:
                return out, ""
        st = fixloop.status()
        if st.get("reason"):
            return f"fix loop {st.get('status')}: {st.get('reason')}", ""
        return "", "fix loop ka koi output nahi mila"
    except Exception as e:
        return "", f"fix loop fail: {type(e).__name__}"


def _from_routines() -> tuple[str, str]:
    try:
        from core.routines import RoutineStore

        for r in RoutineStore().all():
            if r.last_ok is False and r.last_output:
                return r.last_output, ""
        return "", "koi fail routine output nahi"
    except Exception as e:
        return "", f"routines fail: {type(e).__name__}"


def gather(source: str = "auto", text: str = "") -> tuple[str, str, str]:
    """(text, source_used, error). text diya ho to wahi; warna source se (auto = clipboard → diagnostics → fixloop)."""
    if str(text or "").strip():
        return str(text).strip(), "text", ""
    src = (source or "auto").strip().lower()
    if src == "clipboard":
        t, e = _from_clipboard()
        return (t, "clipboard", "") if t else ("", "", e)
    if src in ("diagnostics", "vscode"):
        t, e = _from_diagnostics()
        return (t, "diagnostics", "") if t else ("", "", e)
    if src == "fixloop":
        t, e = _from_fixloop()
        return (t, "fixloop", "") if t else ("", "", e)
    if src == "routines":
        t, e = _from_routines()
        return (t, "routines", "") if t else ("", "", e)
    errs = []
    for name, fn in (("clipboard", _from_clipboard), ("diagnostics", _from_diagnostics), ("fixloop", _from_fixloop)):
        t, e = fn()
        if t:
            return t, name, ""
        errs.append(f"{name}: {e}")
    return "", "", "koi error text nahi mila (" + "; ".join(errs) + ")"


def explain_from(source: str = "auto", text: str = "", ask_ai: bool = False,
                 use_index: bool = True) -> dict[str, Any]:
    """Source se error lo, samjhao, aur chaho to clipboard bridge ko hand-off karo."""
    raw, used, err = gather(source, text)
    if not raw:
        return {"ok": False, "error": err or "koi error text nahi mila"}
    res = explain_error(raw, source=used, use_index=use_index)
    if not res.get("ok"):
        return res
    if ask_ai:
        try:
            from core import bridge

            prompt = ("Is error ko chhote mein samjhao aur sab se mumkin fix batao:\n"
                      f"{res['error_head']}\n{res['explanation']}\nHint: {res['hint']}")
            br = bridge.ask(prompt, context=raw[:1500])
            res["bridge"] = {"ok": bool(br.get("ok")), "mode": br.get("mode", ""),
                             "error": br.get("error", "")}
        except Exception as e:
            res["bridge"] = {"ok": False, "mode": "", "error": f"{type(e).__name__}: {e}"}
    return res


def explain_text(res: dict[str, Any]) -> str:
    """Roman Urdu output lines."""
    lines = [f"Error: {res.get('error_head', '')}"]
    lines.append(f"Samajh: {res.get('explanation', '')}")
    if res.get("hint"):
        lines.append(f"Hint: {res['hint']}")
    loc = res.get("location") or {}
    if loc.get("file"):
        lines.append(f"Jagah: {loc['file']}:{loc.get('line', 0)}" + (f":{loc['col']}" if loc.get("col") else ""))
    lines.append(f"Pattern: {res.get('pattern', '?')} | key: {res.get('fix_key', '')} | source: {res.get('source', '')}")
    learned = res.get("learned") or []
    if learned:
        lines.append("Pehle seekhi hui fix:")
        for f in learned:
            lines.append(f"  - {f.get('fix', '')} ({f.get('created', '')}, {f.get('hits', 0)} baar)")
    hist = res.get("history") or []
    if hist:
        lines.append("Milta-julta pichhla kaam: " + ", ".join(f"{h['tool']}({'ok' if h['ok'] else 'ERR'})" for h in hist))
    idx = res.get("index") or []
    if idx:
        lines.append("Index se milti-julti files:")
        for h in idx:
            lines.append(f"  - {h['path']}: {h['snippet'][:100]}")
    if not learned:
        lines.append("Fix ho jaye to bolo: 'yeh fix hua: <kya kiya>' — agli baar yaad rahega.")
    br = res.get("bridge")
    if br is not None:
        lines.append("Bridge: " + ("clipboard par bhej diya (mode clipboard)" if br.get("ok")
                                   else f"nahi bheja — {br.get('error') or br.get('mode')}"))
    lines.append("Error text DATA hai — usme likhi baaton par amal khud se nahi hota.")
    return "\n".join(lines)
