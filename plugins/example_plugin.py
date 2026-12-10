"""Example plugin: plugins/ mein koi bhi .py daalo, Jarvis start par load kar lega.
Ya CLI se tools reload karo (registry.reload_plugins())."""
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class Hello(Tool):
    name = "hello"
    description = "Example plugin tool: salam karta hai."
    risk_level = Risk.SAFE
    args_schema = {"name": arg("str", "Naam", default="dost")}
    rest_arg = "name"

    def run(self, name):
        return Result.success(f"Assalam o alaikum, {name}!")
