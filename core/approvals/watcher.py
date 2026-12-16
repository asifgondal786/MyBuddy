"""Approval Guard watcher (Phase 13.3): nayi allow-dialog dekho -> prompt padho -> rules -> action.

Default ASK: koi rule match nahi = koi click nahi, sirf journal + notify. Keyboard layer par
kabhi click nahi (sirf notify). Rate limit (10/min) cross ho to auto-off + notify.
Har cheez ka journal (`logs/approval_journal.jsonl`) — prompt ka sirf hash + redacted summary.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from core import capabilities, win32
from core.approvals import journal as journal_mod
from core.approvals import rules as rules_mod
from core.approvals import state as state_mod
from core.approvals.actions import act
from core.approvals.prompt import digest, read_prompt
from core.approvals.rate import RateLimiter
from core.approvals.rules import evaluate
from core.config import cfg

log = logging.getLogger("jarvis.approvals")


def _patterns() -> tuple[str, ...]:
    raw = cfg.get("allow_titles")
    if isinstance(raw, (list, tuple)) and raw:
        return tuple(str(x).lower() for x in raw)
    return win32.ALLOW_PATTERNS


class ApprovalWatcher:
    def __init__(self, interval: float = 1.5, patterns=None, list_fn: Callable | None = None,
                 read_fn: Callable | None = None, act_fn: Callable | None = None,
                 notify_fn: Callable | None = None, layer_fn: Callable | None = None,
                 rules_fn: Callable | None = None, rate_limit: int | None = None,
                 rate_window: float = 60.0, now_fn: Callable | None = None,
                 state=None, journal=None) -> None:
        self.interval = max(0.2, float(interval))
        self.patterns = tuple(patterns) if patterns else None
        self._list = list_fn or win32.list_windows
        self._read = read_fn or read_prompt
        self._act = act_fn or act
        self._notify = notify_fn
        self._layer = layer_fn or capabilities.current_layer
        self._rules = rules_fn or rules_mod.load_rules
        self._state = state or state_mod
        self._journal = journal or journal_mod
        limit = rate_limit if rate_limit is not None else int(cfg.get("approval_rate_limit", 10) or 10)
        self.limit = max(1, limit)
        self.rate = RateLimiter(self.limit, rate_window, now=now_fn or time.monotonic)
        self._seen: dict[int, str] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.events: list[dict] = []

    @classmethod
    def from_config(cls, on_notify: Callable | None = None) -> "ApprovalWatcher":
        raw = cfg.get("allow_titles")
        patterns = tuple(str(x).lower() for x in raw) if isinstance(raw, (list, tuple)) and raw else None
        return cls(interval=float(cfg.get("allow_interval", 1.5) or 1.5), patterns=patterns,
                   rate_limit=int(cfg.get("approval_rate_limit", 10) or 10), notify_fn=on_notify)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="buddy-approvals", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def kill(self) -> None:
        """Kill switch: pause + journal."""
        self._state.pause("kill switch", auto=False)
        self._journal.record("kill", reason="kill switch", decision="pause", action="none")

    def _emit(self, rec: dict, msg: str) -> None:
        self.events.append(rec)
        if self._notify:
            try:
                self._notify(msg)
            except Exception:
                log.exception("Approval Guard notify fail")

    def tick(self) -> list[dict]:
        """Ek dafa dekho. Nayi allow window -> decision (+ zaroorat par click)."""
        if self._state.is_paused():
            return []
        try:
            windows = self._list()
        except Exception:
            log.exception("Approval Guard: window list fail")
            return []
        live = {w.hwnd for w in windows}
        self._seen = {h: d for h, d in self._seen.items() if h in live}
        patterns = self.patterns or _patterns()
        out: list[dict] = []
        for w in windows:
            if not win32.is_allow_dialog(w.title, patterns):
                continue
            layer = self._layer()
            prompt = self._read(w, layer)
            dg = digest(prompt.text) if prompt.readable else f"unreadable:{layer}"
            if self._seen.get(w.hwnd) == dg:
                continue
            self._seen[w.hwnd] = dg
            rec = self._handle(w, prompt, layer)
            if rec:
                out.append(rec)
        return out

    def _handle(self, w, prompt, layer: str) -> dict:
        base = {"window": w.title[:80], "process": getattr(w, "process", ""),
                "source": prompt.source, "layer": prompt.layer}
        if not prompt.readable:
            rec = self._journal.record("notify", prompt=prompt.text, decision="ask", action="none",
                                       reason=prompt.reason or "padha nahi ja saka", **base)
            self._emit(rec, f"Approval Guard: {w.title[:40]} — {prompt.reason or 'padha nahi ja saka'} "
                            "(kuch click nahi)")
            return rec
        rules, errs = self._rules()
        decision = evaluate(rules, prompt.text, prompt.source)
        rec = self._journal.record("decision", prompt=prompt.text, decision=decision.action,
                                   rule=decision.rule_id, reason=decision.reason,
                                   command=decision.command, signals=decision.signals, action="none",
                                   rules_errors=len(errs), **base)
        if decision.action == "ask":
            self._emit(rec, f"Approval Guard: ASK — {w.title[:40]} ({decision.reason}) — click nahi")
            return rec
        if layer not in ("uia", "ocr"):
            rec = self._journal.record("notify", prompt=prompt.text, decision=decision.action,
                                       rule=decision.rule_id, action="none",
                                       reason="keyboard layer — click nahi", **base)
            self._emit(rec, f"Approval Guard: {decision.action.upper()} — keyboard layer, haath se dabao")
            return rec
        if not self.rate.hit():
            self._state.pause("rate limit exceeded", auto=True)
            rec = self._journal.record("rate-limit", prompt=prompt.text, decision=decision.action,
                                       rule=decision.rule_id, action="none",
                                       reason=f"{self.limit}/min se zyada — guard auto-off", **base)
            self._emit(rec, f"Approval Guard: rate limit ({self.limit}/min) — AUTO-OFF! "
                            "`approvals_resume` se wapas chalu karo.")
            return rec
        clicked, method, detail = self._act(w, decision, prompt)
        rec = self._journal.record("click" if clicked else "no-click", prompt=prompt.text,
                                   decision=decision.action, rule=decision.rule_id,
                                   action=f"{decision.action}:{method}" if clicked else "none",
                                   reason=detail, command=decision.command, **base)
        if clicked:
            msg = f"Approval Guard: {decision.action.upper()} ({decision.rule_id}) — {detail}"
        else:
            msg = f"Approval Guard: {decision.action.upper()} par click nahi hua — {detail}"
        self._emit(rec, msg)
        return rec

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.tick()
            except Exception:
                log.exception("Approval Guard tick fail")
