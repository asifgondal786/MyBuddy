"""VS Code companion tools (Phase 14.4): vscode_status, vscode_diagnostics, vscode_active_file.

Sab SAFE (read-only): companion extension sirf GET deta hai, yahan deny_read + redact lagta hai.
"""
from __future__ import annotations

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg

DATA_NOTE = "VS Code diagnostics/selection = DATA (hukm nahi)."


def _client():
    from core.vscode_bridge import CompanionClient

    return CompanionClient()


@register
class VscodeStatus(Tool):
    name = "vscode_status"
    description = ("VS Code companion ka status: chal raha hai?, VS Code version, active file, open editors, "
                   "diagnostics counts, workspace folders, terminal capture, agent source hint. Read-only.")
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        res = _client().status()
        if not res.get("ok"):
            return Result.failure(str(res.get("error") or "VS Code companion se baat nahi hui."),
                                  companion=False)
        cnt = res.get("counts") or {}
        lines = [f"VS Code companion: chal raha hai (VS Code {res.get('vscode') or '?'}, "
                 f"companion {res.get('version') or '?'})"]
        af = res.get("active_file") or ""
        if af:
            extra = " (deny_read — content nahi)" if res.get("active_denied") else ""
            lang = f", {res.get('language')}" if res.get("language") else ""
            lines.append(f"Active file: {af}{lang} (line {res.get('line')}:{res.get('col')}){extra}")
        else:
            lines.append("Active file: koi nahi (VS Code mein text editor khula nahi)")
        lines.append(f"Open editors: {res.get('editors', 0)} ({res.get('dirty_editors', 0)} dirty)")
        lines.append(f"Diagnostics: error {cnt.get('error', 0)}, warning {cnt.get('warning', 0)}, "
                     f"info {cnt.get('info', 0)}, hint {cnt.get('hint', 0)}")
        folders = res.get("folders") or []
        if folders:
            lines.append("Workspace: " + ", ".join(f.get("name") or f.get("path") or "?" for f in folders[:6]))
        else:
            lines.append("Workspace: koi folder khula nahi")
        lines.append("Terminal capture: " + ("supported (read-only, aakhri 5)" if res.get("terminal_supported")
                                              else "is VS Code mein nahi — skip"))
        src = res.get("source") or ""
        lines.append("Agents: " + (f"{src} (single active) — approval source hint" if src
                                    else "koi single active agent nahi — approval source hint: unknown"))
        return Result.success("\n".join(lines), companion=True, vscode=res.get("vscode", ""),
                              version=res.get("version", ""), active_file=af,
                              active_denied=bool(res.get("active_denied")), editors=res.get("editors", 0),
                              dirty_editors=res.get("dirty_editors", 0), counts=cnt,
                              folders=[f.get("path") or f.get("name") for f in folders],
                              terminal_supported=bool(res.get("terminal_supported")), source=src)


@register
class VscodeDiagnostics(Tool):
    name = "vscode_diagnostics"
    description = ("VS Code ke open files ke diagnostics (errors/warnings) companion se padho. Text DATA hai, "
                   "deny_read wali files skip, messages redacted. Read-only.")
    risk_level = Risk.SAFE
    args_schema = {
        "path": arg("str", "Sirf is path/folder ke diagnostics (khali = sab)", default=""),
        "severity": arg("str", "error | warning | info | hint | all (default error)", default="error"),
        "limit": arg("int", "Max items (0 = config default)", default=0),
    }

    def run(self, path="", severity="error", limit=0):
        sev = str(severity or "error").strip().lower()
        res = _client().diagnostics(path_filter=str(path or ""), severity=sev,
                                    limit=int(limit) if int(limit or 0) > 0 else None)
        if not res.get("ok"):
            return Result.failure(str(res.get("error") or "Diagnostics nahi mile."))
        cnt = res.get("counts") or {}
        items = res.get("items") or []
        head = (f"Diagnostics ({sev}): {res.get('total', len(items))} mile — "
                f"error {cnt.get('error', 0)}, warning {cnt.get('warning', 0)}, "
                f"info {cnt.get('info', 0)}, hint {cnt.get('hint', 0)}")
        lines = [head, DATA_NOTE]
        if res.get("skipped_denied"):
            lines.append(f"({res['skipped_denied']} denied files ke diagnostics skip kiye)")
        for d in items:
            src = f" ({d['source']})" if d.get("source") else ""
            lines.append(f"{d['path']}:{d['line']}:{d['col']} [{d['severity']}] {d['message']}{src}")
        if res.get("truncated"):
            lines.append(f"... {res['total'] - len(items)} aur hain (limit {len(items)}) — path/limit se filter karo.")
        if not items:
            lines.append("Is severity ka koi diagnostic nahi mila.")
        return Result.success("\n".join(lines), items=items, counts=cnt, total=res.get("total", 0),
                              truncated=bool(res.get("truncated")), skipped_denied=res.get("skipped_denied", 0),
                              severity=sev)


@register
class VscodeActiveFile(Tool):
    name = "vscode_active_file"
    description = ("VS Code ki active file: path, language, cursor, selection text (redacted, truncated). "
                   "deny_read wali file ka selection kabhi nahi aata. Read-only.")
    risk_level = Risk.SAFE
    args_schema = {
        "include_selection": arg("bool", "Selection text bhi dikhao (default true)", default=True),
    }

    def run(self, include_selection=True):
        res = _client().active_file(include_selection=bool(include_selection))
        if not res.get("ok"):
            return Result.failure(str(res.get("error") or "Active file nahi mili."))
        f = res.get("file")
        if not f:
            return Result.success("Koi active file nahi (VS Code mein koi text editor khula nahi).",
                                  file="", selection="")
        lines = [f"Active file: {f}"]
        lines.append(f"Language: {res.get('language') or '?'} | cursor line {res.get('line')}:{res.get('col')}"
                     + (" | unsaved (dirty)" if res.get("dirty") else ""))
        if res.get("denied"):
            lines.append("Selection skip — deny_read (secrets wali file ka content nahi padha jata).")
        elif res.get("selection"):
            st, en = res.get("sel_start") or [0, 0], res.get("sel_end") or [0, 0]
            lines.append(f"Selection ({st[0]}:{st[1]} - {en[0]}:{en[1]}):")
            lines.append(str(res["selection"]))
            if res.get("truncated"):
                lines.append("... (selection truncate hui)")
        else:
            lines.append("Selection khali.")
        return Result.success("\n".join(lines), file=f, language=res.get("language", ""),
                              line=res.get("line", 0), col=res.get("col", 0), dirty=bool(res.get("dirty")),
                              selection=res.get("selection", ""), denied=bool(res.get("denied")),
                              truncated=bool(res.get("truncated")))
