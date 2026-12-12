"""say: sirf baat karna, koi kaam nahi.

LLMBrain isay tab use karta hai jab user ka sawal kisi tool ka kaam nahi
(jaise "tum kaun ho"). Is se jawab bhi baqi tools ki tarah executor/audit
se guzarta hai — ek hi raasta, ek hi history.
"""
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class Say(Tool):
    name = "say"
    description = "Sirf jawab deta hai, koi action nahi."
    risk_level = Risk.SAFE
    args_schema = {"text": arg("str", "Jawab", required=True)}
    rest_arg = "text"

    def run(self, text):
        return Result.success(text)
