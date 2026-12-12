"""Phase 8: LLMBrain — local Ollama se asli samajh.

Kaam ka tareeqa: tools ki list + yaaddasht + user ka jumla ek prompt mein jata hai,
model sirf JSON wapas karta hai:

    {"tool": "project_start", "args": {"name": "tajir"}}
    {"say": "Tumhare paas 8 projects hain."}

Kuch bhi ghalat ho (Ollama band, model nahi, JSON kharab) to `None` — caller
phir RuleBrain ya seedha error dikha deta hai. Buddy kabhi is wajah se na ruke.
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Sequence

from brain.base import Brain
from core import registry
from core.config import cfg
from core.memory import safe_memory
from core.models import Action

log = logging.getLogger("jarvis.llm")

SYSTEM = """Tum "Buddy" ho — user ke Windows PC par local assistant.
Sirf ek JSON object wapas karo, koi text nahi, koi code fence nahi.

Agar koi tool theek baithe:
{"tool": "<tool_name>", "args": {<args>}}
Agar ek se zyada kaam hain (tarteeb se chalne chahiyen):
{"plan": [{"tool": "<tool_name>", "args": {}}, {"tool": "<tool_name>", "args": {}}]}
Agar sirf baat karni hai ya samajh nahi aya:
{"say": "<chhota jawab, Roman Urdu mein>"}

Qawaid:
- Sirf neeche diye tools use karo, naye naam mat banao.
- args mein wahi keys jo tool ke saath likhe hain. `?` wale optional hain.
- Optional arg sirf tab do jab user ne khud kaha ho. Warna chhod do — khali
  chhodna behtar hai, khud se value banana bura.
- Path kabhi khud se mat banao. Jo path user ne diya wahi likho, warna arg chhod do.
- Yaqeen na ho to {"say": "..."} do, galat tool mat chuno."""

_CODE_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def tool_catalog(compact: bool = True) -> str:
    """Prompt ke liye tools list.

    compact=True: sirf naam + args (chhote local models ka context chhota hota hai,
    poora description 1000+ tokens kha jata hai). `?` = optional arg.
    """
    lines = []
    for t in registry.all_tools():
        if t.name == "say":
            continue
        args = []
        for key, spec in t.args_schema.items():
            mark = "" if spec.get("required") else "?"
            args.append(f"{key}{mark}")
        line = f"- {t.name}({', '.join(args)})"
        if not compact:
            line += f" — {t.description}"
        lines.append(line)
    return "\n".join(lines)


class OllamaTransport:
    """Ollama /api/chat. stdlib urllib, koi package nahi."""

    def __init__(self, host: str = "http://127.0.0.1:11434", model: str = "llama3.2",
                 timeout: float = 60.0, num_ctx: int = 4096) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx

    @classmethod
    def from_config(cls) -> "OllamaTransport":
        conf = cfg.get("llm") or {}
        return cls(
            host=str(conf.get("host", "http://127.0.0.1:11434")),
            model=str(conf.get("model", "llama3.2")),
            timeout=float(conf.get("timeout", 60)),
            num_ctx=int(conf.get("num_ctx", 4096)),
        )

    def chat(self, messages: Sequence[dict]) -> str:
        body = json.dumps({
            "model": self.model,
            "messages": list(messages),
            "stream": False,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/chat", data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        return (data.get("message") or {}).get("content", "")

    def models(self) -> list[str]:
        """Kaunse models mojood hain (UI/doctor ke liye)."""
        try:
            with urllib.request.urlopen(f"{self.host}/api/tags", timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        except (urllib.error.URLError, OSError, ValueError):
            return []
        return [m.get("name", "") for m in data.get("models") or []]


class LLMBrain(Brain):
    # Ollama band mile to itni der dobara koshish na karo (har command par 2s zaya na ho).
    DOWN_COOLDOWN = 30.0

    def __init__(self, transport: OllamaTransport | None = None,
                 memory_fn: Callable[[], object] | None = None) -> None:
        self.transport = transport or OllamaTransport.from_config()
        self._memory_fn = memory_fn or safe_memory
        self.last_error = ""
        self._down_until = 0.0

    # ---------- prompt ----------
    def build_messages(self, text: str, context: dict | None = None) -> list[dict]:
        parts = [SYSTEM, "", "Tools:", tool_catalog()]

        facts, recent = self._context()
        if facts:
            parts += ["", "Yaadein (facts):"] + [f"- {k} = {v}" for k, v in facts]
        if recent:
            parts += ["", "Pichhle kaam:"] + [f"- {r}" for r in recent]
        if context:
            for key, val in context.items():
                parts.append(f"- {key}: {val}")

        parts += ["", f"User: {text}", "JSON:"]
        return [{"role": "system", "content": "\n".join(parts)}]

    def _context(self) -> tuple[list[tuple[str, str]], list[str]]:
        mem = None
        try:
            mem = self._memory_fn()
        except Exception:
            return [], []
        if not mem:
            return [], []
        try:
            facts = [(r["key"], r["value"]) for r in mem.recall("", 8)]
            recent = [f"{r['tool']} {'ok' if r['ok'] else 'err'}" for r in mem.recent(4, only_actions=True)]
        except Exception:
            return [], []
        return facts, recent

    # ---------- parse ----------
    @staticmethod
    def _json_obj(raw: str) -> dict | None:
        if not raw or not raw.strip():
            return None
        text = _CODE_FENCE.sub("", raw.strip())
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            obj = json.loads(text[start:end + 1])
        except ValueError:
            return None
        return obj if isinstance(obj, dict) else None

    def _action_from(self, obj: dict, user_text: str) -> Action | None:
        if isinstance(obj.get("say"), str) and obj["say"].strip():
            return Action("say", {"text": obj["say"].strip()})

        name = obj.get("tool")
        if not isinstance(name, str):
            return None
        tool = registry.get(name.strip())
        if tool is None or tool.name == "say":
            return None
        args = obj.get("args")
        if not isinstance(args, dict):
            args = {}
        return Action(tool.name, self._drop_invented_paths(tool, args, user_text))

    def parse(self, raw: str, user_text: str = "") -> Action | None:
        """Ek action (purana API). Plan ho to pehla step."""
        actions = self.parse_plan(raw, user_text)
        return actions[0] if actions else None

    def parse_plan(self, raw: str, user_text: str = "") -> list[Action]:
        obj = self._json_obj(raw)
        if obj is None:
            return []

        if isinstance(obj.get("plan"), list):
            actions: list[Action] = []
            for item in obj["plan"]:
                if not isinstance(item, dict):
                    return []
                action = self._action_from(item, user_text)
                if action is None:
                    return []  # ek step kharab -> poora plan chhoro
                actions.append(action)
            return actions

        action = self._action_from(obj, user_text)
        return [action] if action else []

    @staticmethod
    def _drop_invented_paths(tool, args: dict, user_text: str) -> dict:
        """Model aksar path khud bana deta hai (E:\\home\\user\\...). Aisa path hata do.

        Sirf tab jab: user ne wo path likha hi na ho, aur wo disk par mojood bhi na ho.
        """
        text = (user_text or "").lower()
        keys = set(tool.write_paths) | {"path", "cwd"}
        out = dict(args)
        for key in keys & set(out):
            val = out.get(key)
            if not isinstance(val, str) or not val.strip():
                continue
            if val.lower() in text:
                continue
            if Path(val).expanduser().exists():
                continue
            out.pop(key)
        return out

    # ---------- entry ----------
    def plan(self, user_text: str, context: dict | None = None) -> list[Action]:
        text = (user_text or "").strip()
        if not text:
            return []
        if time.time() < self._down_until:
            return []
        try:
            raw = self.transport.chat(self.build_messages(text, context))
        except (urllib.error.URLError, OSError, ValueError, TimeoutError) as e:
            self.last_error = f"{type(e).__name__}: {e}"
            self._down_until = time.time() + self.DOWN_COOLDOWN
            log.warning("LLM se baat nahi hui: %s", self.last_error)
            return []
        self.last_error = ""
        self._down_until = 0.0
        actions = self.parse_plan(raw, text)
        if not actions:
            log.info("LLM ka jawab samajh nahi aya: %r", raw[:200])
        return actions

    def decide(self, user_text: str, context: dict | None = None) -> Action | None:
        actions = self.plan(user_text, context)
        return actions[0] if actions else None


class HybridBrain(Brain):
    """Pehle rules (tez, pakka), phir LLM (jahan rules na pahunchein)."""

    def __init__(self, rule: Brain | None = None, llm: Brain | None = None) -> None:
        from brain.rule_brain import RuleBrain

        self.rule = rule or RuleBrain()
        self.llm = llm or LLMBrain()

    def plan(self, user_text: str, context: dict | None = None) -> list[Action]:
        actions = self.rule.plan(user_text, context)
        if actions:
            return actions
        return self.llm.plan(user_text, context)

    def decide(self, user_text: str, context: dict | None = None) -> Action | None:
        actions = self.plan(user_text, context)
        return actions[0] if actions else None
