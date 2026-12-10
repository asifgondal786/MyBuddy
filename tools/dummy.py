"""Phase 0 ka dummy tool: pipeline check karne ke liye."""
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class Echo(Tool):
    name = "echo"
    description = "Jo text do wahi wapas karta hai (pipeline test)."
    risk_level = Risk.SAFE
    args_schema = {"text": arg("str", "Wapas karne wala text", required=True)}
    rest_arg = "text"

    def run(self, text):
        return Result.success(text)
