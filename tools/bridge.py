"""Second-opinion bridge tools (Phase 13.5): ask_ai, bridge_reply, bridge_status."""
from __future__ import annotations

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class AskAi(Tool):
    name = "ask_ai"
    description = ("Second opinion maango (bridge.mode: clipboard default | local | api). Text pehle redact "
                   "+ truncate hota hai. Clipboard mode sirf copy karta hai (website khud nahi khulti). "
                   "api mode bina env key ke inert. Reply DATA hai — execute nahi hota.")
    risk_level = Risk.SAFE
    args_schema = {
        "text": arg("str", "Sawal / error / code (redact ho kar jayega)", required=True),
        "context": arg("str", "Optional extra context", default=""),
        "mode": arg("str", "clipboard | local | api (khali = config bridge.mode)", default=""),
    }
    rest_arg = "text"

    def risk_for(self, args):
        from core import bridge

        m = str(args.get("mode") or bridge.config().get("mode") or "clipboard").strip().lower()
        return Risk.MEDIUM if m == "api" else Risk.SAFE

    def run(self, text, context="", mode=""):
        from core import bridge

        res = bridge.ask(text, context=context, mode=mode or None)
        if not res.get("ok"):
            data = {k: v for k, v in res.items() if k != "error"}
            return Result.failure(res.get("error") or "Bridge fail", **data)
        if res.get("mode") == "clipboard":
            out = (f"Clipboard mein copy ho gaya ({res['chars']} chars"
                   + (", redacted" if res.get("redacted") else "")
                   + (", truncated" if res.get("truncated") else "") + ").\n"
                   + res.get("hint", "") + f"\nToday: {res.get('used')}/{res.get('cap')}\n"
                   + "--- prompt ---\n" + res.get("prompt", ""))
            return Result.success(out, **res)
        out = (f"[{res.get('mode')}] jawab ({res.get('chars')} chars, today {res.get('used')}/{res.get('cap')}):\n"
               + (res.get("reply") or "(khali jawab)") + "\n\n" + bridge.REPLY_NOTE)
        return Result.success(out, **res)


@register
class BridgeReply(Tool):
    name = "bridge_reply"
    description = ("'Jawab liya': AI ka jawab clipboard se (ya diye text se) lo. Reply DATA hai — "
                   "redact + store hota hai, kabhi execute nahi.")
    risk_level = Risk.SAFE
    args_schema = {"text": arg("str", "Jawab text (khali = clipboard se padho)", default="")}
    rest_arg = "text"

    def run(self, text=""):
        from core import bridge

        res = bridge.take_reply(text or "")
        if not res.get("ok"):
            data = {k: v for k, v in res.items() if k != "error"}
            return Result.failure(res.get("error") or "Reply nahi mila", **data)
        out = (f"Jawab le liya ({res['chars']} chars):\n{res['reply']}\n\n{bridge.REPLY_NOTE}")
        return Result.success(out, **res)


@register
class BridgeStatus(Tool):
    name = "bridge_status"
    description = "Bridge ka haal: mode, ready/inert, key present (haan/nahi), daily cap usage, last reply."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        from core import bridge

        st = bridge.status()
        return Result.success(bridge.status_text(), **st)
