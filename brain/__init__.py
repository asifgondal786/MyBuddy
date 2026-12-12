"""Brain factory: config.json ka 'brain' key batata hai kaunsa dimagh chale."""
from __future__ import annotations

from core.config import cfg


def make_brain():
    """'rule' (default) ya 'direct'."""
    kind = str(cfg.get("brain", "rule") or "rule").lower()
    if kind == "direct":
        from brain.direct_brain import DirectBrain

        return DirectBrain()
    from brain.rule_brain import RuleBrain

    return RuleBrain()
