"""Approval Guard rate limiter (Phase 13.3): 10 clicks/min default — zyada ho to auto-off."""
from __future__ import annotations

import time
from typing import Callable


class RateLimiter:
    def __init__(self, limit: int = 10, window: float = 60.0, now: Callable[[], float] | None = None) -> None:
        self.limit = max(1, int(limit))
        self.window = float(window)
        self._now = now or time.monotonic
        self._hits: list[float] = []

    def _prune(self, t: float) -> None:
        self._hits = [x for x in self._hits if t - x < self.window]

    def count(self) -> int:
        self._prune(self._now())
        return len(self._hits)

    def hit(self) -> bool:
        """True = ijazat (count badha); False = limit khatam."""
        t = self._now()
        self._prune(t)
        if len(self._hits) >= self.limit:
            return False
        self._hits.append(t)
        return True

    def reset(self) -> None:
        self._hits.clear()
