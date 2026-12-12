"""Brain interface: yehi swappable plug hai.

`decide()` ek action deta hai, `plan()` ek se zyada (Phase 6: ek jumle mein kai kaam).
Purane brains sirf `decide()` likhte hain — `plan()` khud hi ek action ka plan bana deta hai.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from core.models import Action


class Brain(ABC):
    @abstractmethod
    def decide(self, user_text: str, context: dict | None = None) -> Action | None:
        """User ka text -> Action (kaunsa tool, kaunse arguments). Samajh na aye to None."""

    def plan(self, user_text: str, context: dict | None = None) -> list[Action]:
        """Text -> tarteeb se chalne wale actions. Kuch samajh na aye to khali list."""
        action = self.decide(user_text, context)
        return [action] if action else []
