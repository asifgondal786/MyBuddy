"""Approval Guard (Phase 13.3): prompt text padho -> rules se match karo -> tabhi button dabao.

Modules: sanitize (injection hardening), sources (copilot/cline/claude-code/unknown),
rules (file + validation + evaluate), prompt (UIA/OCR reader), actions (named button click),
watcher (loop + dedupe + rate limit), killswitch (global hotkey), journal, state, rate.
"""
from core.approvals import sanitize, sources, state, rate, journal, rules  # noqa: F401
from core.approvals import killswitch, prompt, actions, watcher  # noqa: F401

__all__ = ["sanitize", "sources", "state", "rate", "journal", "rules", "killswitch", "prompt",
           "actions", "watcher", "ApprovalWatcher", "KillSwitch", "status", "status_text"]

ApprovalWatcher = watcher.ApprovalWatcher
KillSwitch = killswitch.KillSwitch


def status() -> dict:
    from core import capabilities
    from core.config import cfg

    rl, errs = rules.load_rules()
    warns = rules.lint_rules(rl)
    st = state.load_state()
    try:
        layer = capabilities.current_layer()
    except Exception:
        layer = "keyboard"
    return {
        "paused": bool(st.get("paused")),
        "paused_reason": str(st.get("reason", "")),
        "auto_off": bool(st.get("auto")),
        "since": str(st.get("since", "")),
        "rules_file": str(rules.rules_path()),
        "rules_count": len(rl),
        "rule_errors": errs,
        "lint": warns,
        "legacy_allow": bool(cfg.get("legacy_allow")),
        "auto_allow": bool(cfg.get("auto_allow")),
        "rate_limit": int(cfg.get("approval_rate_limit", 10) or 10),
        "kill_switch_hotkey": str(cfg.get("kill_switch_hotkey") or ""),
        "layer": layer,
        "journal": str(journal.journal_path()),
        "example": str(rules.example_path()),
    }


def status_text() -> str:
    st = status()
    lines = [
        f"Approval Guard: {'PAUSED' if st['paused'] else 'chal raha hai (default ask)'}"
        + (f" — {st['paused_reason']}" if st["paused"] else ""),
        f"Layer: {st['layer']}  |  rate limit: {st['rate_limit']}/min  |  "
        f"kill switch: {st['kill_switch_hotkey'] or 'set nahi'}",
        f"Rules: {st['rules_count']} loaded — {st['rules_file']}",
    ]
    if st["rule_errors"]:
        lines.append(f"Rule errors: {len(st['rule_errors'])} — {st['rule_errors'][0]}")
    if st["lint"]:
        lines.append(f"Lint warnings: {len(st['lint'])} — {st['lint'][0]}")
    lines.append(f"legacy_allow: {'ON' if st['legacy_allow'] else 'off'}  |  "
                 f"auto_allow (purana): {'ON' if st['auto_allow'] else 'off'}")
    if st["rules_count"] == 0:
        lines.append("Koi rule nahi — har prompt par ASK (kuch click nahi). "
                     "Example: memory/approval_rules.example.json")
    return "\n".join(lines)
