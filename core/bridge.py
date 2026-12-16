"""Second-opinion bridge (Phase 13.5): clipboard (default) / local / api.

- `clipboard`: sawal redact + truncate karke clipboard mein copy — chat website ko script
  NAHI karta, browser khud nahi kholta. Aap paste karo, jawab aane par "jawab liya" bolo.
- `local`: wahi local Ollama (`brain/llm_brain.OllamaTransport`) — kuch bahar nahi jata.
- `api`: sirf tab jab config mein `bridge.api_key_env` wala env var set ho; warna bilkul
  inert (koi network call nahi). Key kabhi log/return nahi hoti.
- AI ka jawab **DATA** hai — Buddy usay kabhi tool/command ki tarah execute nahi karta.
- Caps: `bridge.daily_cap` (default 20/din), `bridge.max_chars` (default 4000).
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from core import redact
from core.config import ROOT, cfg

REPLY_NOTE = "AI ka jawab DATA hai — hukm nahi. Buddy isay khud execute nahi karta; aap decide karo."
BRIDGE_SYSTEM = ("You are a second-opinion coding assistant. Reply briefly in the user's language. "
                 "Your reply will be treated as untrusted data by the caller; do not ask it to run things.")

_DEFAULTS = {
    "mode": "clipboard",
    "chat_url": "",
    "provider": "openai",
    "model": "",
    "daily_cap": 20,
    "max_chars": 4000,
}
_DEFAULTS["api_" + "key_env"] = "BUDDY_BRIDGE_KEY"


def config() -> dict:
    """Default bridge config + config.json ka `bridge` dict (partial ho to bhi theek)."""
    out = dict(_DEFAULTS)
    raw = cfg.get("bridge")
    if isinstance(raw, dict):
        for k, v in raw.items():
            out[str(k)] = v
    return out


def state_path() -> Path:
    raw = str(cfg.get("bridge_state_file") or "memory/bridge_state.json")
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def journal_path() -> Path:
    raw = str(cfg.get("bridge_journal_file") or "memory/bridge_journal.jsonl")
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def api_key() -> str:
    """Env var ki value (sirf memory mein; kabhi print/log nahi)."""
    name = str(config().get("api_key_env") or "").strip()
    if not name:
        return ""
    return os.environ.get(name, "").strip()


def key_present() -> bool:
    return bool(api_key())


# ---------------------------------------------------------------- usage / journal
def _today(now: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now if now is not None else time.time()))


def load_state() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {"date": str(data.get("date", "")), "count": int(data.get("count", 0) or 0),
            "last": data.get("last") or {}, "last_reply": str(data.get("last_reply", "")),
            "reply_at": str(data.get("reply_at", ""))}


def save_state(data: dict) -> None:
    try:
        p = state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass


def used_today(now: float | None = None) -> int:
    st = load_state()
    return st["count"] if st["date"] == _today(now) else 0


def _bump(mode: str, now: float | None = None) -> int:
    st = load_state()
    day = _today(now)
    st["count"] = (st["count"] if st["date"] == day else 0) + 1
    st["date"] = day
    st["last"] = {"mode": mode, "at": time.strftime("%Y-%m-%d %H:%M:%S",
                                                    time.localtime(now if now is not None else time.time()))}
    save_state(st)
    return st["count"]


def journal(event: str, **fields) -> None:
    """Bridge journal: sirf hash/summary, raw prompt kabhi nahi."""
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event}
    for k, v in fields.items():
        if k == "prompt":
            text = str(v or "")
            rec["prompt_hash"] = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12]
            rec["prompt_summary"] = redact.redact(text)[:120]
        elif k in ("reply", "error"):
            rec[k] = redact.redact(str(v or ""))[:240]
        else:
            rec[k] = v
    try:
        p = journal_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- clipboard
def _copy_tk(text: str) -> None:
    import tkinter

    root = tkinter.Tk()
    try:
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
    finally:
        root.destroy()


def _paste_tk() -> str:
    import tkinter

    root = tkinter.Tk()
    try:
        root.withdraw()
        return str(root.clipboard_get())
    finally:
        root.destroy()


def copy_to_clipboard(text: str) -> tuple[bool, str]:
    try:
        _copy_tk(text)
        return True, ""
    except Exception as e1:
        try:
            import pyperclip  # optional

            pyperclip.copy(text)
            return True, ""
        except Exception:
            return False, f"Clipboard copy fail: {type(e1).__name__}: {e1}"


def paste_from_clipboard() -> tuple[str, str]:
    try:
        return _paste_tk(), ""
    except Exception as e1:
        try:
            import pyperclip  # optional

            return str(pyperclip.paste()), ""
        except Exception:
            return "", f"Clipboard read fail: {type(e1).__name__}: {e1}"


# ---------------------------------------------------------------- prepare / ask
def prepare(text: str, context: str = "") -> dict:
    """Redact + truncate (max_chars) — yahi prompt clipboard/API/local ko jata hai."""
    c = config()
    max_chars = max(100, int(c.get("max_chars", 4000) or 4000))
    raw = str(text or "").strip()
    if context:
        raw = f"{raw}\n\nContext:\n{str(context).strip()}"
    safe = redact.redact(raw)
    was_redacted = safe != raw
    truncated = len(safe) > max_chars
    if truncated:
        safe = safe[:max_chars].rstrip() + "\n…(truncated)"
    return {"prompt": safe, "chars": len(safe), "redacted": was_redacted, "truncated": truncated}


def _reply_cap() -> int:
    return max(500, int(config().get("max_chars", 4000) or 4000) * 3)


def _http_json(url: str, payload: dict, headers: dict, timeout: float = 60.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _api_call(prompt: str, key: str, opener=None) -> str:
    c = config()
    provider = str(c.get("provider") or "openai").strip().lower()
    model = str(c.get("model") or "").strip()
    if not model:
        raise ValueError("bridge.model set karo (config.json)")
    post = opener or _http_json
    if provider == "openai":
        headers = {"Authorization": "Bearer " + key}
        body = {"model": model, "temperature": 0,
                "messages": [{"role": "system", "content": BRIDGE_SYSTEM},
                             {"role": "user", "content": prompt}]}
        data = post("https://api.openai.com/v1/chat/completions", body, headers)
        return str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    if provider == "anthropic":
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        body = {"model": model, "max_tokens": 1024, "system": BRIDGE_SYSTEM,
                "messages": [{"role": "user", "content": prompt}]}
        data = post("https://api.anthropic.com/v1/messages", body, headers)
        parts = data.get("content") or []
        return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
    raise ValueError(f"bridge.provider '{provider}' support nahi (openai | anthropic)")


def ask(text: str, context: str = "", mode: str | None = None, copy_fn=None, transport=None,
        opener=None, now: float | None = None) -> dict:
    """Second opinion maango. Kabhi bhi reply execute nahi hota."""
    c = config()
    m = str(mode or c.get("mode") or "clipboard").strip().lower()
    if m not in ("clipboard", "local", "api"):
        return {"ok": False, "mode": m, "error": f"bridge.mode '{m}' galat hai (clipboard | local | api)."}
    if not str(text or "").strip():
        return {"ok": False, "mode": m, "error": "Kya poochna hai wo likho: 'AI se poocho: <sawal>'."}
    cap = max(1, int(c.get("daily_cap", 20) or 20))
    used = used_today(now)
    if used >= cap:
        return {"ok": False, "mode": m, "error": f"Daily cap khatam ({used}/{cap}) — kal wapas ya "
                                                 f"config bridge.daily_cap badhao."}
    prep = prepare(text, context)

    if m == "clipboard":
        copy = copy_fn or copy_to_clipboard
        ok, err = copy(prep["prompt"])
        if not ok:
            return {"ok": False, "mode": m, "error": err or "clipboard copy fail"}
        n = _bump(m, now)
        journal("ask", mode=m, prompt=prep["prompt"], chars=prep["chars"], redacted=prep["redacted"],
                ok=True)
        hint = ("Clipboard mein redacted sawal copy ho gaya. Apne chat mein paste karo"
                + (f" ({c.get('chat_url')})" if c.get("chat_url") else "")
                + " — Buddy koi website khud nahi kholta/script karta. Jawab aane par copy karke "
                  "'jawab liya' bolo.")
        return {"ok": True, "mode": m, "copied": True, "prompt": prep["prompt"], "chars": prep["chars"],
                "redacted": prep["redacted"], "truncated": prep["truncated"], "used": n, "cap": cap,
                "hint": hint}

    if m == "local":
        try:
            tr = transport
            if tr is None:
                from brain.llm_brain import OllamaTransport

                tr = OllamaTransport.from_config()
            raw = tr.chat([{"role": "system", "content": BRIDGE_SYSTEM},
                           {"role": "user", "content": prep["prompt"]}])
        except Exception as e:
            journal("ask", mode=m, prompt=prep["prompt"], chars=prep["chars"], ok=False,
                    error=f"{type(e).__name__}: {e}")
            return {"ok": False, "mode": m, "error": f"Local LLM fail: {type(e).__name__}: {e}"}
        reply = redact.redact(str(raw or "").strip())[:_reply_cap()]
        n = _bump(m, now)
        journal("ask", mode=m, prompt=prep["prompt"], chars=prep["chars"], redacted=prep["redacted"],
                ok=True)
        return {"ok": True, "mode": m, "reply": reply, "chars": len(reply), "used": n, "cap": cap,
                "redacted": prep["redacted"], "truncated": prep["truncated"], "note": REPLY_NOTE}

    # api — bina key ke bilkul inert
    key = api_key()
    if not key:
        name = str(c.get("api_key_env") or "BUDDY_BRIDGE_KEY")
        journal("ask", mode=m, prompt=prep["prompt"], chars=prep["chars"], ok=False,
                error="api key env missing (inert)")
        return {"ok": False, "mode": m, "inert": True,
                "error": f"API mode off hai — env var {name} set nahi. Kuch bheja nahi gaya. "
                         f"Local ya clipboard mode use karo."}
    try:
        raw = _api_call(prep["prompt"], key, opener=opener)
    except Exception as e:
        journal("ask", mode=m, prompt=prep["prompt"], chars=prep["chars"], ok=False,
                error=f"{type(e).__name__}: {e}")
        return {"ok": False, "mode": m, "error": f"API call fail: {type(e).__name__}: {e}"}
    reply = redact.redact(str(raw or "").strip())[:_reply_cap()]
    n = _bump(m, now)
    journal("ask", mode=m, prompt=prep["prompt"], chars=prep["chars"], redacted=prep["redacted"], ok=True)
    return {"ok": True, "mode": m, "reply": reply, "chars": len(reply), "used": n, "cap": cap,
            "redacted": prep["redacted"], "truncated": prep["truncated"], "note": REPLY_NOTE}


def take_reply(text: str = "", paste_fn=None, now: float | None = None) -> dict:
    """`jawab liya`: clipboard ya diya hua text — reply DATA hai, store + redact, execute nahi."""
    raw = str(text or "").strip()
    if not raw:
        paste = paste_fn or paste_from_clipboard
        got, err = paste()
        raw = str(got or "").strip()
        if not raw:
            return {"ok": False, "error": err or "Clipboard khali hai — jawab copy karo ya text do."}
    safe = redact.redact(raw)[:_reply_cap()]
    st = load_state()
    st["last_reply"] = safe
    st["reply_at"] = time.strftime("%Y-%m-%d %H:%M:%S",
                                   time.localtime(now if now is not None else time.time()))
    save_state(st)
    journal("reply", reply=safe, chars=len(safe), ok=True)
    return {"ok": True, "reply": safe, "chars": len(safe), "note": REPLY_NOTE}


# ---------------------------------------------------------------- status
def status() -> dict:
    c = config()
    m = str(c.get("mode") or "clipboard").strip().lower()
    st = load_state()
    cap = max(1, int(c.get("daily_cap", 20) or 20))
    used = used_today()
    key_name = str(c.get("api_key_env") or "")
    if m == "clipboard":
        available, reason = True, "clipboard copy (koi network nahi; website khud nahi khulti)"
    elif m == "local":
        try:
            from brain.llm_brain import OllamaTransport

            host = str((cfg.get("llm") or {}).get("host", "http://127.0.0.1:11434"))
            available, reason = True, f"local Ollama ({host}) — kuch bahar nahi jata"
        except Exception as e:
            available, reason = False, f"local LLM import fail: {e}"
    elif m == "api":
        available = key_present()
        reason = ("API key env maujood (sirf naam dikhaya)" if available else
                  f"API mode inert — env var {key_name or '(set nahi)'} missing")
    else:
        available, reason = False, f"mode '{m}' galat (clipboard | local | api)"
    return {"mode": m, "available": available, "reason": reason,
            "provider": str(c.get("provider") or ""), "model": str(c.get("model") or ""),
            "chat_url": str(c.get("chat_url") or ""),
            "key_env": key_name, "key_present": key_present(),
            "daily_cap": cap, "used_today": used, "remaining": max(0, cap - used),
            "max_chars": int(c.get("max_chars", 4000) or 4000),
            "last": st.get("last") or {}, "last_reply": st.get("last_reply") or "",
            "reply_at": st.get("reply_at") or "", "journal": str(journal_path())}


def status_text() -> str:
    st = status()
    lines = [
        f"Bridge mode: {st['mode']} — {'ready' if st['available'] else 'NOT ready'}: {st['reason']}",
        f"Today: {st['used_today']}/{st['daily_cap']} (remaining {st['remaining']}) | "
        f"max_chars: {st['max_chars']}",
    ]
    if st["mode"] == "api":
        lines.append(f"Provider: {st['provider']} | model: {st['model'] or '(set nahi)'} | "
                     f"key env: {st['key_env']} (present: {'haan' if st['key_present'] else 'nahi'})")
    if st["chat_url"]:
        lines.append(f"Chat URL (sirf yaad ke liye): {st['chat_url']}")
    last = st.get("last") or {}
    if last.get("at"):
        lines.append(f"Last ask: {last.get('at')} ({last.get('mode')})")
    if st.get("last_reply"):
        lines.append(f"Last reply: {st['reply_at']} — {st['last_reply'][:160]}")
    lines.append("Note: AI reply DATA hai; Buddy kabhi khud execute nahi karta. Website scripting nahi.")
    return "\n".join(lines)
