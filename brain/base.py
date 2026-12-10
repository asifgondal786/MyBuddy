"""Brain interface: yehi swappable plug hai. Aage RuleBrain / LocalLLMBrain / CloudBrain isi ko implement karenge."""
from __future__ import annotations

from abc import ABC, abstractmethod

from core.models import Action


class Brain(ABC):
    @abstractmethod
    def decide(self, user_text: str, context: dict | None = None) -> Action | None:
        """User ka text -> Action (kaunsa tool, kaunse arguments). Samajh na aye to None."""
