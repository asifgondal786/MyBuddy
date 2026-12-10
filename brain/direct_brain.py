"""DirectBrain: Phase 0-1 ka placeholder. 'tool_name key=value' ya 'tool_name {json}' parse karta hai.

Phase 3 mein isay RuleBrain (intent patterns + fuzzy matching) se badal dena; baqi project same rahega.
"""
from __future__ import annotations

import json
import os
import shlex

from brain.base import Brain
from core import registry
from core.models import Action


def _unquote(s: str) -> str:
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1]
    return s


class DirectBrain(Brain):
    def decide(self, user_text: str, context: dict | None = None) -> Action | None:
        text = user_text.strip()
        if not text:
            return None
        name, _, rest = text.partition(" ")
        rest = rest.strip()
        tool = registry.get(name)

        if rest.startswith("{"):
            return Action(name, json.loads(rest))
        if not tool:
            return Action(name, {})

        try:
            tokens = shlex.split(rest, posix=(os.name != "nt")) if rest else []
        except ValueError:
            tokens = rest.split()
        args: dict = {}
        positional: list[str] = []
        for t in tokens:
            key, eq, val = t.partition("=")
            if eq and key in tool.args_schema:
                args[key] = _unquote(val)
            else:
                positional.append(_unquote(t))

        if positional:
            if tool.rest_arg and tool.rest_arg not in args:
                raw_mode = not args  # koi key=value nahi to poori line ko as-is lo
                args[tool.rest_arg] = rest if raw_mode else " ".join(positional)
            else:
                free = [k for k in tool.args_schema if k not in args]
                for k, v in zip(free, positional):
                    args[k] = v
        return Action(name, args)
