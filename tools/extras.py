"""Daily-driver extras tools (Phase 14.5): morning_brief, explain_error, record_fix, dev_env.

Sab SAFE (read-only report / memory note). Koi cheez khud apply nahi hoti.
"""
from __future__ import annotations

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class MorningBrief(Tool):
    name = "morning_brief"
    description = ("Subah ka brief: per project uncommitted git changes, last failing tests, chal rahe "
                   "services, open ledger items, index status. Read-only.")
    risk_level = Risk.SAFE
    args_schema = {
        "include": arg("str", "Sections comma se: projects,services,ledger,index (khali = config)", default=""),
    }

    def run(self, include=""):
        from core import brief

        data = brief.morning_brief()
        secs = [s.strip().lower() for s in str(include or "").split(",") if s.strip()]
        if secs:
            want = [s for s in brief.SECTIONS if s in secs]
            if not want:
                return Result.failure("Koi sahi section nahi — allowed: " + ", ".join(brief.SECTIONS))
            data["include"] = want
            if "projects" not in want:
                data["projects"] = []
            if "services" not in want:
                data["services"] = []
            if "failing" not in want and "projects" not in want:
                data["failing"] = []
            if "ledger" not in want:
                data["ledger"] = {}
            if "index" not in want:
                data["index"] = {}
        return Result.success(brief.brief_text(data), include=data.get("include", []),
                              projects=len(data.get("projects") or []),
                              services=len(data.get("services") or []),
                              failing=len(data.get("failing") or []),
                              ledger_open=(data.get("ledger") or {}).get("open", 0),
                              generated=data.get("generated", ""))


@register
class ExplainError(Tool):
    name = "explain_error"
    description = ("Error text (clipboard / VS Code diagnostics / fix loop / routine / seedha text) ka matlab "
                   "pattern se batao + shayad file:line + pehle seekhi hui fix / milta-julta pichhla kaam. "
                   "Offline; chaho to clipboard bridge ko hand-off (ask_ai=true).")
    risk_level = Risk.SAFE
    args_schema = {
        "text": arg("str", "Error text (khali = source se lo)", default=""),
        "source": arg("str", "auto | clipboard | diagnostics | fixloop | routines | text", default="auto"),
        "ask_ai": arg("bool", "Clipboard bridge ko hand-off karo (agar configured)", default=False),
        "use_index": arg("bool", "Index se milti-julti files dhoondo", default=True),
    }

    def run(self, text="", source="auto", ask_ai=False, use_index=True):
        from core import explain

        src = str(source or "auto").strip().lower()
        if src not in ("auto", "clipboard", "diagnostics", "vscode", "fixloop", "routines", "text"):
            return Result.failure("source galat — allowed: auto, clipboard, diagnostics, fixloop, routines, text")
        res = explain.explain_from(source=src, text=str(text or ""), ask_ai=bool(ask_ai),
                                    use_index=bool(use_index))
        if not res.get("ok"):
            return Result.failure(res.get("error") or "Error samajh nahi aaya")
        data = {k: res[k] for k in ("source", "error_head", "pattern", "hint", "location", "fix_key",
                                    "learned", "history", "index") if k in res}
        if "bridge" in res:
            data["bridge"] = res["bridge"]
        return Result.success(explain.explain_text(res), **data)


@register
class RecordFix(Tool):
    name = "record_fix"
    description = ("'Yeh fix hua' — error ka fix yaad rakho (redacted). Wahi/milta-julta error dobara aaye to "
                   "explain_error yeh fix dikhayega. error_text khali ho to aakhri samjhaya error use hota hai.")
    risk_level = Risk.SAFE
    args_schema = {
        "error_text": arg("str", "Error text (khali = aakhri explain kiya hua error)", default=""),
        "fix": arg("str", "Kya karke fix hua", required=True),
        "source": arg("str", "user | fixloop | routine", default="user"),
    }

    def run(self, error_text="", fix="", source="user"):
        from core import explain

        res = explain.record_fix(str(error_text or ""), str(fix or ""), source=str(source or "user"))
        if not res.get("ok"):
            return Result.failure(res.get("error") or "Fix save nahi hua")
        state = "update" if res.get("updated") else "naya"
        return Result.success(
            f"Fix yaad rakh liya ({state}): pattern {res.get('pattern')} | key {res.get('key')} | "
            f"total {res.get('total')}\n  Agli baar yeh error aaye to yeh fix dikhega.",
            key=res.get("key", ""), pattern=res.get("pattern", ""), updated=bool(res.get("updated")),
            total=res.get("total", 0))


@register
class DevEnvDoctor(Tool):
    name = "dev_env"
    description = ("Dev environment doctor: Python/Flutter/Node/Git/Java versions, PATH problems, venvs, "
                   "ports (owner ke saath), disk space, missing env var NAMES only, VS Code extension names only. "
                   "Sirf report + suggestions — kuch apply nahi hota.")
    risk_level = Risk.SAFE
    args_schema = {
        "sections": arg("str", "Comma se: tools,path,venv,ports,disk,env,extensions (khali = sab)", default=""),
        "tools": arg("bool", "Version checks chalao (slow ho sakta hai)", default=True),
    }

    def run(self, sections="", tools=True):
        from core import devenv

        secs = [s.strip().lower() for s in str(sections or "").split(",") if s.strip()]
        bad = [s for s in secs if s not in ("tools", "path", "venv", "ports", "disk", "env", "extensions")]
        if bad:
            return Result.failure("Sections galat: " + ", ".join(bad) +
                                  " — allowed: tools, path, venv, ports, disk, env, extensions")
        rep = devenv.dev_env_report(secs or None, tools=bool(tools))
        return Result.success(devenv.report_text(rep), sections=rep.get("sections", []),
                              suggestions=rep.get("suggestions", []))
