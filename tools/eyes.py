"""Eyes tools (Phase 13): abhi sirf probe — baqi 13.2+ mein screen_read/find/click."""
from __future__ import annotations

import io

from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


@register
class EyesProbe(Tool):
    name = "eyes_probe"
    description = "Eyes probe: UIA / OCR / keyboard layer is PC par chalti hai ya nahi (kuch badalta nahi)."
    risk_level = Risk.SAFE
    args_schema = {"quick": arg("bool", "Sirf packages dekho, OCR chala kar test na karo", default=False)}

    def run(self, quick=False):
        from core.probe import print_report, run_probe

        report = run_probe(quick=bool(quick))
        buf = io.StringIO()
        print_report(report, out=lambda line="": buf.write(str(line) + "\n"))
        return Result.success(buf.getvalue().rstrip(), layer=report.chosen, layers=report.layers)
