"""Approval Guard tools (Phase 13.3): status, rules, pause/resume, test, journal."""
from __future__ import annotations

import json

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


def _state():
    from core.approvals import state

    return state


@register
class ApprovalsStatus(Tool):
    name = "approvals_status"
    description = "Approval Guard ka haal: paused?, rules loaded, lint, legacy_allow, rate limit, kill switch, layer."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core.approvals import status, status_text

        st = status()
        return Result.success(status_text(), **st)


@register
class ApprovalsRulesShow(Tool):
    name = "approvals_rules_show"
    description = "Approval rules dikhao (active file + lint). example=true par example rules dikhao (activate nahi hote)."
    risk_level = Risk.SAFE
    args_schema = {"example": arg("bool", "Example rules dikhao (memory/approval_rules.example.json)", default=False)}

    def run(self, example=False):
        from core.approvals import rules

        if example:
            data = rules.example_dict()
            n = len(data.get("rules", []))
            return Result.success(
                f"Example rules ({n}) — yeh ACTIVATE nahi hote. Copy karke {rules.DEFAULT_RULES_FILE} banao.\n"
                + json.dumps(data, indent=2, ensure_ascii=False), path=str(rules.example_path()), rules=n)
        rl, errs = rules.load_rules()
        warns = rules.lint_rules(rl)
        p = rules.rules_path()
        if not p.exists():
            return Result.success(
                f"Koi rules file nahi ({p}) — default ASK, koi auto-click nahi.\n"
                f"Example dekhne ke liye: approvals_rules_show example=true", rules=0, errors=[], lint=[])
        lines = [f"Rules: {len(rl)} loaded — {p}"]
        for r in rl:
            src = ",".join(r.source) if r.source else "any"
            parts = [f"{r.id} [{r.action}]"]
            if r.command:
                parts.append(f"command=/{r.command}/")
            if r.prompt:
                parts.append(f"prompt=/{r.prompt}/")
            parts.append(f"source={src}")
            if not r.enabled:
                parts.append("DISABLED")
            if r.note:
                parts.append(f"— {r.note}")
            lines.append("  " + " ".join(parts))
        if errs:
            lines.append(f"Errors ({len(errs)}): " + " | ".join(errs[:5]))
        if warns:
            lines.append(f"Lint ({len(warns)}): " + " | ".join(warns[:5]))
        return Result.success("\n".join(lines), rules=[r.to_dict() for r in rl], errors=errs, lint=warns)


@register
class ApprovalsRuleAdd(Tool):
    name = "approvals_rule_add"
    description = ("Approval rule add karo (id, action allow/deny, command/prompt regex, optional source). "
                   "Allow rule broad ho to refuse. Allow rule = DANGEROUS (confirm).")
    risk_level = Risk.DANGEROUS
    args_schema = {
        "id": arg("str", "Rule ka id (1-48 chars)", required=True),
        "action": arg("str", "'allow' ya 'deny'", required=True),
        "command": arg("str", "Command regex (jaise ^pytest\\b)", default=""),
        "prompt": arg("str", "Prompt text regex (optional)", default=""),
        "source": arg("str", "copilot / cline / claude-code / unknown (comma list; khali = any)", default=""),
        "note": arg("str", "Chhota note", default=""),
    }

    def risk_for(self, args):
        return Risk.DANGEROUS if str(args.get("action", "")).strip().lower() == "allow" else Risk.MEDIUM

    def run(self, id, action, command="", prompt="", source="", note=""):
        from core.approvals import rules

        src = [s.strip() for s in str(source).split(",") if s.strip()] if source else []
        rule = {"id": id, "action": action, "command": command or "", "prompt": prompt or "",
                "source": src, "note": note or "", "enabled": True}
        try:
            r = rules.add_rule(rule)
        except ValueError as e:
            return Result.failure(f"Rule add nahi hua: {e}")
        return Result.success(f"Rule add ho gaya: {r.id} [{r.action}] — {rules.rules_path()}", rule=r.to_dict())


@register
class ApprovalsRuleRemove(Tool):
    name = "approvals_rule_remove"
    description = "Approval rule id se hatao."
    risk_level = Risk.MEDIUM
    args_schema = {"id": arg("str", "Rule ka id", required=True)}
    rest_arg = "id"

    def run(self, id):
        from core.approvals import rules

        try:
            ok = rules.remove_rule(id)
        except ValueError as e:
            return Result.failure(f"Rule remove nahi hua: {e}")
        if not ok:
            return Result.failure(f"Rule '{id}' nahi mila.")
        return Result.success(f"Rule hata diya: {id}")


@register
class ApprovalsPause(Tool):
    name = "approvals_pause"
    description = "Approval Guard pause karo — koi auto-click nahi jab tak resume na karo."
    risk_level = Risk.SAFE
    args_schema = {"reason": arg("str", "Waja (optional)", default="user")}

    def run(self, reason="user"):
        from core.approvals import journal

        st = _state().pause(reason or "user", auto=False)
        journal.record("pause", reason=reason or "user", decision="pause", action="none")
        return Result.success(f"Approval Guard PAUSED — {st.get('reason')}. Koi click nahi hoga.", paused=True)


@register
class ApprovalsResume(Tool):
    name = "approvals_resume"
    description = "Approval Guard wapas chalu karo (paused / rate-limit auto-off ke baad)."
    risk_level = Risk.MEDIUM
    args_schema = {}

    def run(self):
        from core.approvals import journal

        _state().resume()
        journal.record("resume", decision="resume", action="none")
        return Result.success("Approval Guard chalu — rules ke mutabiq (default ask).", paused=False)


@register
class ApprovalsTest(Tool):
    name = "approvals_test"
    description = ("Prompt text ko rules par test karo (kuch click nahi): decision, rule, command, parts, signals. "
                   "Asli prompt text paste karo — jaise Copilot ka 'Run this command? pytest -q'.")
    risk_level = Risk.SAFE
    args_schema = {
        "text": arg("str", "Prompt text", required=True),
        "source": arg("str", "copilot / cline / claude-code / unknown", default="unknown"),
    }
    rest_arg = "text"

    def run(self, text, source="unknown"):
        from core.approvals import rules

        rl, errs = rules.load_rules()
        d = rules.evaluate(rl, text, source or "unknown")
        lines = [f"Decision: {d.action.upper()}" + (f" (rule {d.rule_id})" if d.rule_id else ""),
                 f"Reason: {d.reason}",
                 f"Command: {d.command or '(koi command nahi mili)'}",
                 f"Source: {d.source}",
                 f"Signals: {', '.join(d.signals) if d.signals else 'koi nahi'}"]
        for part, act, rid in d.parts:
            lines.append(f"  part {part!r} -> {act}" + (f" ({rid})" if rid else ""))
        if errs:
            lines.append(f"Rule errors: {len(errs)} — {errs[0]}")
        return Result.success("\n".join(lines), **d.as_dict())


@register
class ApprovalsJournal(Tool):
    name = "approvals_journal"
    description = "Approval Guard ka journal (last N entries): decision, rule, action — secrets redacted."
    risk_level = Risk.SAFE
    args_schema = {"limit": arg("int", "Kitni entries", default=20)}

    def run(self, limit=20):
        from core.approvals import journal

        recs = journal.read(int(limit))
        return Result.success(journal.format_tail(int(limit)), entries=recs, count=len(recs))
