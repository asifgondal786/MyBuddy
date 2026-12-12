"""Standby until the user addresses Buddy. Nothing else starts a task."""
from __future__ import annotations

import re
from dataclasses import dataclass

_PUNCT = re.compile(r"[^a-z0-9\s]")
_CANCEL = {"bas", "cancel", "rehne de", "chup", "sleep", "ruk ja", "ruk"}
_EXIT = {"exit", "quit", "q"}
_LEAD = {"hey", "ok", "okay"}


def _norm_word(word: str) -> str:
    return _PUNCT.sub("", word.lower())


@dataclass
class Turn:
    kind: str  # ignore | listen | run | cancel | exit
    command: str = ""
    note: str = ""


class BuddyGate:
    """Armed only after a wake word, and only for the next task."""

    def __init__(self, wake: str = "buddy") -> None:
        self.wake = _norm_word(wake) or "buddy"
        self.armed = False

    def feed(self, text: str) -> Turn:
        words = text.strip().split()
        norms = [_norm_word(w) for w in words]
        norms = [w for w in norms if w]
        low = " ".join(norms)
        if low in _EXIT:
            self.armed = False
            return Turn("exit")
        if not low:
            return Turn("ignore")

        if self.armed:
            self.armed = False
            if low in _CANCEL or low == self.wake:
                return Turn("cancel", note="Theek hai. Standby pe hoon.")
            return Turn("run", command=text.strip())

        rest = self._after_wake(words)
        if rest is None:
            return Turn("ignore", note="Standby. Sirf BUDDY sun raha hoon.")
        if not rest.strip():
            self.armed = True
            return Turn("listen", note="Haan. Kaam bolo.")
        return Turn("run", command=rest.strip())

    def _after_wake(self, words: list[str]) -> str | None:
        norms = [_norm_word(w) for w in words]
        if not norms or not norms[0]:
            return None
        if norms[0] in _LEAD and len(norms) > 1 and norms[1] == self.wake:
            return " ".join(words[2:])
        if norms[0] == self.wake:
            return " ".join(words[1:])
        return None
