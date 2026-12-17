"""VS Code companion bridge (Phase 14.4) — read-only stdlib client for vscode_companion/.

Companion extension 127.0.0.1 par random port + random token (dono user profile ki files
mein) par sirf GET deta hai. Yahan har cheez safe: deny_read wali files ka selection /
diagnostics kabhi nahi aate, text par redact + truncate lagta hai, sirf whitelisted routes
call hote hain. Koi POST / command / edit method hi nahi hai.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from core import deny
from core.config import cfg
from core.redact import redact as _redact_text

DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "port_file": os.path.join("~/.buddy", "vscode_companion.port"),
    "token_file": os.path.join("~/.buddy", "vscode_companion.token"),
    "timeout": 1.5,
    "max_selection_chars": 2000,
    "max_diagnostics": 50,
    "max_message_chars": 300,
    "max_response_bytes": 1048576,
}
ALLOWED_PATHS = ("/health", "/state", "/active_file", "/editors", "/diagnostics",
                 "/workspace", "/terminal", "/agents")
SEVERITIES = ("error", "warning", "info", "hint")
AGENT_SOURCES = ("copilot", "cline", "claude-code")
MAX_DIAG = 200
_NOT_RUNNING = ("companion band hai — VS Code mein Buddy Companion extension install/enable karo "
                "(docs/VSCODE_COMPANION.md, T14)")
_CONNECT_FAIL = "companion se connect nahi hua (VS Code band hai ya extension nahi chal raha)"


def companion_config() -> dict[str, Any]:
    """Config `vscode_companion` + defaults; values clamp hoti hain."""
    c = dict(DEFAULTS)
    raw = cfg.get("vscode_companion")
    if isinstance(raw, dict):
        c.update({k: v for k, v in raw.items() if k in DEFAULTS})
    c["enabled"] = bool(c.get("enabled", True))
    for k in ("port_file", "token_file"):
        v = str(c.get(k) or "").strip()
        c[k] = v or DEFAULTS[k]
    c["timeout"] = round(min(10.0, max(0.2, _num(c.get("timeout"), 1.5))), 2)
    c["max_selection_chars"] = int(min(20000, max(100, _num(c.get("max_selection_chars"), 2000))))
    c["max_diagnostics"] = int(min(MAX_DIAG, max(1, _num(c.get("max_diagnostics"), 50))))
    c["max_message_chars"] = int(min(2000, max(80, _num(c.get("max_message_chars"), 300))))
    c["max_response_bytes"] = int(min(8 * 1024 * 1024, max(65536, _num(c.get("max_response_bytes"), 1048576))))
    return c


def _num(v: Any, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(default)


def _expand(p: str | Path) -> Path:
    return Path(os.path.expandvars(str(p))).expanduser()


def read_endpoint(cfgd: dict[str, Any] | None = None) -> dict[str, Any]:
    """Port + token files padho. `{ok, port, token, port_file, token_file, error}`."""
    c = cfgd or companion_config()
    pf, tf = _expand(c["port_file"]), _expand(c["token_file"])
    out: dict[str, Any] = {"ok": False, "port": 0, "token": "", "port_file": str(pf),
                           "token_file": str(tf), "error": ""}
    if not c["enabled"]:
        out["error"] = "VS Code companion disabled hai (vscode_companion.enabled=false)"
        return out
    if not pf.is_file():
        out["error"] = _NOT_RUNNING
        return out
    try:
        raw = pf.read_text(encoding="utf-8", errors="replace").strip()
        port = int(raw)
    except (OSError, ValueError):
        out["error"] = f"port file kharab hai ({pf}) — VS Code mein 'Buddy Companion: Restart' chalao"
        return out
    if not (1 <= port <= 65535):
        out["error"] = f"port file mein galat port ({port}) — extension restart karo"
        return out
    if not tf.is_file():
        out["error"] = f"token file nahi mili ({tf}) — VS Code mein 'Buddy Companion: Restart' chalao"
        return out
    try:
        tok = tf.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as e:
        out["error"] = f"token file padhi nahi gayi: {e}"
        return out
    if len(tok) < 16 or any(ch.isspace() for ch in tok):
        out["error"] = f"token file kharab hai ({tf}) — extension restart karo"
        return out
    out.update({"ok": True, "port": port, "token": tok})
    return out


def http_get(port: int, token: str, path: str, timeout: float = 1.5,
             max_bytes: int = 1048576) -> tuple[int, str, str]:
    """(status, body, error). Sirf http://127.0.0.1 — proxy bypass, body size cap."""
    if not isinstance(port, int) or not (1 <= port <= 65535):
        return 0, "", "port galat hai"
    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(url, headers={"X-Buddy-Token": token, "Accept": "application/json"},
                                 method="GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                return int(resp.status), "", "companion ka jawab bohat bara hai"
            return int(resp.status), raw.decode("utf-8", errors="replace"), ""
    except urllib.error.HTTPError as e:
        return int(e.code), "", ""
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        return 0, "", _CONNECT_FAIL


def _clean_path(p: Any) -> str:
    return str(p or "").strip()


class CompanionClient:
    """DI-friendly read-only client. Sab methods dict wapas karte hain (`ok` key ke saath)."""

    def __init__(self, endpoint_fn: Callable[[], dict] | None = None,
                 http_fn: Callable[..., tuple[int, str, str]] | None = None,
                 deny_fn: Callable[[str], bool] | None = None,
                 redact_fn: Callable[[str], str] | None = None,
                 config_fn: Callable[[], dict] | None = None) -> None:
        self.endpoint_fn = endpoint_fn or read_endpoint
        self.http_fn = http_fn or http_get
        self.deny_fn = deny_fn or deny.is_denied
        self.redact_fn = redact_fn or _redact_text
        self.config_fn = config_fn or companion_config

    # ------------------------------------------------------------ transport
    def _get(self, path: str) -> dict[str, Any]:
        if path not in ALLOWED_PATHS:
            return {"ok": False, "error": f"route allowed nahi: {path}"}
        c = self.config_fn()
        if not c.get("enabled", True):
            return {"ok": False, "error": "VS Code companion disabled hai (vscode_companion.enabled=false)"}
        ep = self.endpoint_fn()
        if not ep.get("ok"):
            return {"ok": False, "error": ep.get("error") or _NOT_RUNNING}
        try:
            status, text, err = self.http_fn(int(ep["port"]), str(ep["token"]), path,
                                             float(c["timeout"]), int(c["max_response_bytes"]))
        except Exception as e:  # client kabhi tool ko na giraye
            return {"ok": False, "error": f"companion request fail: {type(e).__name__}: {e}"}
        if err:
            return {"ok": False, "error": err}
        if status == 401:
            return {"ok": False, "error": "token galat — VS Code mein 'Buddy Companion: Restart' chalao"}
        if status == 404:
            return {"ok": False, "error": "endpoint nahi mila — companion extension purana version hai"}
        if status != 200:
            return {"ok": False, "error": f"companion error (HTTP {status})"}
        try:
            body = json.loads(text)
        except (ValueError, TypeError):
            return {"ok": False, "error": "companion ka jawab JSON nahi tha"}
        if not isinstance(body, dict):
            return {"ok": False, "error": "companion ka jawab object nahi tha"}
        if body.get("ok") is False:
            return {"ok": False, "error": str(body.get("error") or "companion ne error diya")}
        return {"ok": True, "data": body}

    # ------------------------------------------------------------ helpers
    def _clean_active(self, af: Any, include_selection: bool, max_sel: int) -> dict[str, Any]:
        if not isinstance(af, dict) or not af.get("path"):
            return {"file": None}
        path = _clean_path(af.get("path"))
        denied = bool(self.deny_fn(path))
        sel = af.get("selection") if isinstance(af.get("selection"), dict) else {}
        raw = str(sel.get("text") or "")
        out: dict[str, Any] = {
            "file": path, "language": str(af.get("language") or ""), "dirty": bool(af.get("dirty")),
            "line": int(af.get("line") or 0), "col": int(af.get("col") or 0),
            "denied": denied, "selection": "", "selection_empty": bool(sel.get("empty", not raw)),
            "truncated": False,
        }
        st, en = sel.get("start") or {}, sel.get("end") or {}
        out["sel_start"] = [int(st.get("line") or 0), int(st.get("col") or 0)]
        out["sel_end"] = [int(en.get("line") or 0), int(en.get("col") or 0)]
        if denied:
            out["selection_note"] = "deny_read — is file ka content/selection nahi padha jata"
            return out
        if include_selection and raw:
            clean = self.redact_fn(raw)
            out["truncated"] = len(clean) > max_sel
            out["selection"] = clean[:max_sel]
        return out

    def _clean_diag(self, d: Any, max_msg: int) -> dict[str, Any] | None:
        if not isinstance(d, dict) or not d.get("path"):
            return None
        sev = str(d.get("severity") or "").lower()
        msg = self.redact_fn(str(d.get("message") or ""))
        return {
            "path": _clean_path(d.get("path")), "severity": sev if sev in SEVERITIES else "info",
            "line": int(d.get("line") or 0), "col": int(d.get("col") or 0),
            "message": msg[:max_msg], "source": str(d.get("source") or ""),
            "code": str(d.get("code") or ""),
        }

    # ------------------------------------------------------------ methods
    def health(self) -> dict[str, Any]:
        res = self._get("/health")
        if not res["ok"]:
            return res
        d = res["data"]
        return {"ok": True, "version": str(d.get("version") or ""), "vscode": str(d.get("vscode") or ""),
                "pid": int(d.get("pid") or 0), "terminal_supported": bool(d.get("terminal_supported"))}

    def active_file(self, include_selection: bool = True) -> dict[str, Any]:
        res = self._get("/active_file")
        if not res["ok"]:
            return res
        c = self.config_fn()
        out = self._clean_active(res["data"].get("active_file"), bool(include_selection),
                                 int(c["max_selection_chars"]))
        return {"ok": True, **out}

    def diagnostics(self, path_filter: str = "", severity: str = "error",
                    limit: int | None = None) -> dict[str, Any]:
        sev = (severity or "error").strip().lower()
        if sev not in SEVERITIES + ("all",):
            return {"ok": False, "error": f"severity '{severity}' galat — allowed: error, warning, info, hint, all"}
        res = self._get("/diagnostics")
        if not res["ok"]:
            return res
        c = self.config_fn()
        raw = res["data"].get("diagnostics")
        items: list[dict[str, Any]] = []
        counts = {k: 0 for k in SEVERITIES}
        skipped = 0
        flt = str(path_filter or "").strip().replace("\\", "/").lower()
        for d in (raw if isinstance(raw, list) else []):
            item = self._clean_diag(d, int(c["max_message_chars"]))
            if item is None:
                continue
            if self.deny_fn(item["path"]):
                skipped += 1
                continue
            if flt and flt not in item["path"].replace("\\", "/").lower():
                continue
            counts[item["severity"]] += 1
            if sev == "all" or item["severity"] == sev:
                items.append(item)
        total = len(items)
        lim = int(limit) if limit else int(c["max_diagnostics"])
        lim = max(1, min(MAX_DIAG, lim))
        return {"ok": True, "items": items[:lim], "counts": counts, "total": total,
                "truncated": total > lim, "skipped_denied": skipped, "severity": sev}

    def editors(self) -> dict[str, Any]:
        res = self._get("/editors")
        if not res["ok"]:
            return res
        out = []
        for e in (res["data"].get("editors") or []):
            if not isinstance(e, dict) or not e.get("path"):
                continue
            p = _clean_path(e.get("path"))
            out.append({"path": p, "active": bool(e.get("active")), "dirty": bool(e.get("dirty")),
                        "pinned": bool(e.get("pinned")), "denied": bool(self.deny_fn(p))})
        return {"ok": True, "editors": out}

    def workspace(self) -> dict[str, Any]:
        res = self._get("/workspace")
        if not res["ok"]:
            return res
        out = [{"name": str(f.get("name") or ""), "path": _clean_path(f.get("path"))}
               for f in (res["data"].get("folders") or []) if isinstance(f, dict)]
        return {"ok": True, "folders": out}

    def terminal(self) -> dict[str, Any]:
        res = self._get("/terminal")
        if not res["ok"]:
            return res
        d = res["data"]
        items = []
        for it in (d.get("items") or []):
            if not isinstance(it, dict):
                continue
            items.append({"command": self.redact_fn(str(it.get("command") or ""))[:300],
                          "exit_code": it.get("exit_code"),
                          "output_tail": self.redact_fn(str(it.get("output_tail") or ""))[-2000:]})
        return {"ok": True, "supported": bool(d.get("supported")), "items": items}

    def agents(self) -> dict[str, Any]:
        res = self._get("/agents")
        if not res["ok"]:
            return res
        d = res["data"]
        found = []
        for a in (d.get("agents") or []):
            if isinstance(a, dict) and a.get("id"):
                found.append({"id": str(a.get("id")), "name": str(a.get("name") or ""),
                              "active": bool(a.get("active")), "source": str(a.get("source") or "")})
        src = str(d.get("source") or "")
        return {"ok": True, "agents": found, "source": src if src in AGENT_SOURCES else ""}

    def agent_source(self) -> str:
        """Single active known agent ka source, warna "" (ambiguous = guess nahi)."""
        res = self.agents()
        return str(res.get("source") or "") if res.get("ok") else ""

    def status(self) -> dict[str, Any]:
        res = self._get("/state")
        if not res["ok"]:
            return res
        c = self.config_fn()
        d = res["data"]
        af = self._clean_active(d.get("active_file"), False, int(c["max_selection_chars"]))
        eds = [e for e in (d.get("editors") or []) if isinstance(e, dict) and e.get("path")]
        raw_counts = d.get("diagnostics_counts") if isinstance(d.get("diagnostics_counts"), dict) else {}
        counts = {k: int(raw_counts.get(k) or 0) for k in SEVERITIES}
        folders = [{"name": str(f.get("name") or ""), "path": _clean_path(f.get("path"))}
                   for f in (d.get("folders") or []) if isinstance(f, dict)]
        src = str(d.get("source") or "")
        return {"ok": True, "version": str(d.get("version") or ""), "vscode": str(d.get("vscode") or ""),
                "active_file": af.get("file") or "", "active_denied": bool(af.get("denied")),
                "language": af.get("language", ""), "line": af.get("line", 0), "col": af.get("col", 0),
                "editors": len(eds), "dirty_editors": sum(1 for e in eds if e.get("dirty")),
                "counts": counts, "diagnostics_total": int(d.get("diagnostics_total") or 0),
                "folders": folders, "terminal_supported": bool(d.get("terminal_supported")),
                "source": src if src in AGENT_SOURCES else ""}


def project_diagnostics(project: str | Path, limit: int = 15,
                        client: CompanionClient | None = None) -> dict[str, Any]:
    """Fix loop (13.6) ke liye: is project ke andar wali error diagnostics (redacted)."""
    c = client or CompanionClient()
    res = c.diagnostics(severity="error", limit=MAX_DIAG)
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error") or "diagnostics nahi mile", "items": []}
    try:
        root = str(Path(project).resolve()).replace("\\", "/").lower().rstrip("/")
    except OSError:
        root = str(project).replace("\\", "/").lower().rstrip("/")
    items = []
    for d in res["items"]:
        p = str(d.get("path") or "").replace("\\", "/").lower()
        if p == root or p.startswith(root + "/"):
            items.append(d)
            if len(items) >= max(1, int(limit)):
                break
    return {"ok": True, "items": items}
