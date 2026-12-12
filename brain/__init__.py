"""Brain factory: config.json ka 'brain' key batata hai kaunsa dimagh chale.

  direct -- sirf `tool key=value`
  rule   -- sirf intent patterns (default, deterministic)
  llm    -- sirf Ollama
  hybrid -- pehle rule, phir llm (sab se behtar tajurba)
"""
from __future__ import annotations

from core.config import cfg

KINDS = ("direct", "rule", "llm", "hybrid")

_CACHE: dict[str, object] = {}


def make_brain():
    """Kind ke hisab se ek hi brain dobara use hota hai (LLM ka cooldown bacha rahe)."""
    kind = str(cfg.get("brain", "rule") or "rule").lower()
    if kind not in KINDS:
        kind = "rule"
    brain = _CACHE.get(kind)
    if brain is None:
        brain = _CACHE[kind] = _build(kind)
    return brain


def _build(kind: str):
    if kind == "direct":
        from brain.direct_brain import DirectBrain

        return DirectBrain()
    if kind == "llm":
        from brain.llm_brain import LLMBrain

        return LLMBrain()
    if kind == "hybrid":
        from brain.llm_brain import HybridBrain

        return HybridBrain()
    from brain.rule_brain import RuleBrain

    return RuleBrain()


def reset():
    """Config badalne ke baad (tests / brain switch) cache khali karo."""
    _CACHE.clear()
