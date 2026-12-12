"""Phase 5 memory tools: remember, recall, forget, history, memory_stats."""
from __future__ import annotations

import time

from core.memory import memory, safe_memory
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


def _fmt_ts(ts: float) -> str:
    return time.strftime("%d %b %H:%M", time.localtime(ts)) if ts else "-"


@register
class Remember(Tool):
    name = "remember"
    description = "Baat yaad rakhta hai (key + value, dobara likho to update ho jata hai)."
    risk_level = Risk.SAFE
    args_schema = {
        "key": arg("str", "Chhota naam, jaise tajir-port", required=True),
        "value": arg("str", "Jo yaad rakhna hai", required=True),
        "tag": arg("str", "Group, jaise project ya personal"),
    }

    def run(self, key, value, tag=""):
        try:
            key, created = memory().remember(key, value, tag or "")
        except (ValueError, RuntimeError) as e:
            return Result.failure(str(e))
        return Result.success(f"{'Yaad rakh liya' if created else 'Update kar diya'}: {key} = {value}",
                              key=key, created=created)


@register
class Recall(Tool):
    name = "recall"
    description = "Yaad rakhi hui baatein dhoondta hai (khali chhoro to sab)."
    risk_level = Risk.SAFE
    args_schema = {
        "query": arg("str", "Kya dhoondna hai"),
        "limit": arg("int", "Zyada se zyada", default=20),
    }
    rest_arg = "query"

    def run(self, query=None, limit=20):
        mem = safe_memory()
        if not mem:
            return Result.failure("Memory off hai.")
        rows = mem.recall(query or "", limit)
        if not rows:
            return Result.success("Kuch yaad nahi hai is bare mein." if query else "Abhi kuch yaad nahi hai.",
                                  facts=[])
        lines = []
        for r in rows:
            tag = f" [{r['tag']}]" if r["tag"] else ""
            lines.append(f"{r['key']:<20}{r['value']}{tag}   ({_fmt_ts(r['updated'])})")
        return Result.success("\n".join(lines), facts=rows)


@register
class Forget(Tool):
    name = "forget"
    description = "Ek yaad delete karta hai."
    risk_level = Risk.MEDIUM
    args_schema = {"key": arg("str", "Yaad ka key", required=True)}
    rest_arg = "key"

    def run(self, key):
        mem = safe_memory()
        if not mem:
            return Result.failure("Memory off hai.")
        if not mem.forget(key):
            return Result.failure(f"'{key}' yaad mein nahi mila. 'recall' se list dekho.")
        return Result.success(f"Bhula diya: {key}")


@register
class History(Tool):
    name = "history"
    description = "Pichhle kaam: kaunsa tool, kab, kya hua (query se filter bhi)."
    risk_level = Risk.SAFE
    args_schema = {
        "query": arg("str", "Text/tool se filter"),
        "limit": arg("int", "Kitne", default=15),
        "actions_only": arg("bool", "Sirf tools, command lines nahi", default=False),
    }
    rest_arg = "query"

    def run(self, query=None, limit=15, actions_only=False):
        mem = safe_memory()
        if not mem:
            return Result.failure("Memory off hai.")
        rows = mem.search_history(query, limit) if query else mem.recent(limit, only_actions=actions_only)
        if not rows:
            return Result.success("History khali hai.", history=[])
        lines = []
        for r in reversed(rows):
            what = r["tool"] or "(command)"
            if r["source"] == "action":
                flag = "ok " if r["ok"] else "ERR"
                extra = f"{r['ms']}ms" if r["ms"] else ""
                lines.append(f"{_fmt_ts(r['ts'])}  {flag} {what:<16} {_short(r['args'])} {extra}".rstrip())
            else:
                lines.append(f"{_fmt_ts(r['ts'])}  --  [{r['source']}] {_short(r['text'], 70)}")
        return Result.success("\n".join(lines), history=rows)


def _short(text: str, limit: int = 55) -> str:
    text = (text or "").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


@register
class MemoryStats(Tool):
    name = "memory_stats"
    description = "Yaaddasht ka haal: kitni yaadein, kitne actions, DB kahan."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        mem = safe_memory()
        if not mem:
            return Result.failure("Memory off hai (config: memory_enabled).")
        s = mem.stats()
        lines = [
            f"Yaadein (facts): {s['facts']}",
            f"History rows:    {s['history']}",
            f"Shuru:           {_fmt_ts(s['since'])}" if s["since"] else "Shuru:           -",
            f"DB:              {s['db']} ({s['size_kb']} KB)",
        ]
        return Result.success("\n".join(lines), **s)
